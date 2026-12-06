"""Full names for the old site's distributor abbreviations, read from archived film pages on a fake
Wayback Machine (no network). The pages are synthetic (``bom_html``); the films and figures are
invented."""

from __future__ import annotations

import json
import time
from datetime import date

import httpx
import polars as pl
import pytest

from bom_html import old_film_page
from fake_archive import FakeArchive, canonical
from boffo_etl import build, fetch_status, paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.sources import distributors as dist
from boffo_etl.sources import stat695


def film(key: str) -> str:
    return dist.FILM_URL.format(key=key)


# release_id, source_key, distributor, is_rerelease, biggest total
RELEASES = [
    ("legacy:testduck", "testduck", "BV", False, 200_000_000),
    ("legacy:testduck09", "testduck09", "BV", True, 300_000_000),  # a re-issue: tried after the originals
    ("legacy:testcar", "testcar", "TriS", False, 150_000_000),
    ("legacy:testhunter", "testhunter", "Orion", False, 90_000_000),
    ("legacy:testhunter2", "testhunter2", "Orion", False, 40_000_000),
    ("legacy:testgames", "testgames", "LGF", False, 30_000_000),
    ("legacy:testtiny", "testtiny", "Tiny", False, 1_000),
    ("legacy:testnone", "testnone", None, False, 5_000),
]


def write_parts(build_dir, rows=RELEASES, new_site=True) -> None:
    rel = [{"release_id": r[0], "source_key": r[1], "source": "stat695", "distributor": r[2], "is_rerelease": r[3]}
           for r in rows]
    snaps = [{"release_id": r[0], "weekend_end": date(1985, 5, 26), "total_gross": r[4]} for r in rows]
    pl.DataFrame(rel).write_parquet(build_dir / "stat695_releases.parquet")
    pl.DataFrame(snaps).write_parquet(build_dir / "stat695_snapshots.parquet")
    if new_site:  # new-site releases carry full names already: nothing to read for them
        pl.DataFrame([{"release_id": "bom:rl1", "source_key": "rl1", "source": "bom_weekend",
                       "distributor": "Walt Disney Studios Motion Pictures", "is_rerelease": False}]
                     ).write_parquet(build_dir / "bom_weekend_releases.parquet")
        pl.DataFrame([{"release_id": "bom:rl1", "weekend_end": date(2024, 6, 16), "total_gross": 9_000_000}]
                     ).write_parquet(build_dir / "bom_weekend_snapshots.parquet")


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    write_parts(build_dir)
    fake = FakeArchive()
    fake.add_wayback(film("testduck"), "20150301000000", old_film_page("Test Duck", "Buena Vista",
                                                                         studio_key="buenavista"))
    fake.add_wayback(film("testduck09"), "20150301000000", old_film_page("Test Duck (Re-issue)", "Buena Vista"))
    # TriS: the newest capture before the move is an error page, the next one names it; the 2020
    # capture (the new site the old URL redirected to) is never asked for.
    fake.add_wayback(film("testcar"), "20200101000000", "<html><title>Box Office Mojo</title>Distributor: Wrong</html>")
    fake.add_wayback(film("testcar"), "20190601000000", "<html><title>Box Office Mojo</title>Movie not found</html>")
    fake.add_wayback(film("testcar"), "20120601000000", old_film_page("Test Car", "TriStar"))
    # Orion: the biggest film was never archived, the next one was.
    fake.add_wayback(film("testhunter2"), "20100101000000", old_film_page("Test Hunter 2", "Orion"))
    fake.add_wayback(film("testgames"), "20140101000000", old_film_page("Test Games", "Lionsgate"))
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    return fake, fetcher


def test_parse_name():
    assert dist.parse_name('Distributor: <b><a href="/studio/chart/?studio=bv.htm">Buena Vista</a></b></td><td>') \
        == "Buena Vista"
    assert dist.parse_name("Distributor: <b>Warner Bros. (New Line)</b><br>Release Date: x") == "Warner Bros. (New Line)"
    assert dist.parse_name("Distributor: <b>Sony / Columbia</b>") == "Sony / Columbia"
    assert dist.parse_name("Distributor: <b>Paramount &amp; DreamWorks</b></td>") == "Paramount & DreamWorks"
    assert dist.parse_name('Distributor: <b><a href="/studio/chart/?stu') is None  # cut off before the name
    assert dist.parse_name("Distributor: <b>N/A</b></td>") is None
    assert dist.parse_name(None) is None


def test_reduce_page_keeps_the_title_and_the_label_on():
    doc = json.loads(dist.reduce_page(old_film_page("Test Car", "TriStar").encode("utf-8")))
    assert doc["title"] == "Test Car - Box Office Mojo"
    assert doc["excerpt"].startswith("Distributor:") and len(doc["excerpt"]) <= dist.EXCERPT
    assert dist.parse_name(doc["excerpt"]) == "TriStar"
    assert json.loads(dist.reduce_page(b"<html><title>Gone</title></html>")) == {"title": "Gone", "excerpt": None}


def test_plausible():
    assert dist.plausible("TriS", "TriStar") and dist.plausible("WB (NL)", "Warner Bros. (New Line)")
    assert dist.plausible("BV", "Buena Vista") and dist.plausible("Fox", "20th Century Fox")
    assert not dist.plausible("LGF", "Lionsgate")


def test_run_spells_out_each_abbreviation(setup):
    fake, fetcher = setup
    [out] = dist.run(fetcher)
    names = {r["charted"]: r for r in pl.read_parquet(out).to_dicts()}
    assert {k: v["name"] for k, v in names.items()} == {
        "BV": "Buena Vista", "TriS": "TriStar", "Orion": "Orion", "LGF": "Lionsgate"}
    # The original release's page, though the re-issue grossed more; TriS from the older capture.
    assert (names["BV"]["source_key"], names["BV"]["page_title"]) == ("testduck", "Test Duck - Box Office Mojo")
    assert (names["TriS"]["captured"], names["TriS"]["capture_url"]) == (
        date(2012, 6, 1), f"https://web.archive.org/web/20120601000000/{film('testcar')}")
    assert names["Orion"]["source_key"] == "testhunter2"
    assert not any("20200101000000" in u for u in fake.requests)
    assert not any(canonical(film("testduck09")) in canonical(u) for u in fake.requests if "/web/" in u)
    report = json.loads((paths.data_build() / dist.REPORT).read_text(encoding="utf-8"))
    assert (report["abbreviations"], report["named"], report["complete"]) == (5, 4, True)
    assert [n["charted"] for n in report["names"]] == ["BV", "TriS", "Orion", "LGF", "Tiny"]  # biggest first
    assert report["names"][-1]["status"] == "no_page" and "never archived" in report["names"][-1]["error"]
    assert report["doubtful"] == [{"charted": "LGF", "name": "Lionsgate"}]
    assert not [r for r in fetch_status.unfinished(paths.data_build()) if r.startswith("distributors")]


def test_each_capture_is_fetched_once(setup):
    fake, fetcher = setup
    dist.run(fetcher)
    n = len(fake.requests)
    dist.run(fetcher)
    assert len(fake.requests) == n


def test_time_budget(setup):
    _, fetcher = setup
    dist.run(fetcher, deadline=time.monotonic() - 1)
    report = json.loads((paths.data_build() / dist.REPORT).read_text(encoding="utf-8"))
    assert report["stopped"] == "time budget" and report["complete"] is False
    assert pl.read_parquet(paths.data_build() / dist.NAMES).height == 0
    [reason] = [r for r in fetch_status.unfinished(paths.data_build()) if r.startswith("distributors")]
    assert reason == "distributors: 5 abbreviations not spelled out yet, first BV (time budget)"


def test_a_busy_archive_leaves_the_name_for_another_pass(setup):
    fake, fetcher = setup
    fake.fail.append(f"/web/20120601000000id_/{film('testcar')}")
    dist.run(fetcher)
    report = json.loads((paths.data_build() / dist.REPORT).read_text(encoding="utf-8"))
    assert next(n for n in report["names"] if n["charted"] == "TriS")["status"] == "error"
    assert report["complete"] is False
    fake.fail.clear()
    dist.run(fetcher)
    assert json.loads((paths.data_build() / dist.REPORT).read_text(encoding="utf-8"))["complete"] is True


def test_nothing_cached_offline(repo):
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    write_parts(build_dir)
    with pytest.raises(FetchDisabledError):
        dist.run(Fetcher())


def test_no_charts_built_nothing_to_do(repo):
    assert dist.run(Fetcher()) == []


def test_publishing_spells_out_the_releases_and_keeps_the_charted_name(setup):
    _, fetcher = setup
    dist.run(fetcher)
    blank = {k: None for k in stat695.RELEASE_SCHEMA}
    rel = pl.DataFrame([{**blank, "release_id": r[0], "source_key": r[1], "source": "stat695", "distributor": r[2],
                         "first_weekend": date(1985, 5, 26)} for r in RELEASES]
                       + [{**blank, "release_id": "bom:rl1", "source_key": "rl1", "source": "bom_weekend",
                           "distributor": "Walt Disney Studios Motion Pictures", "first_weekend": date(2024, 6, 16)}],
                       schema=stat695.RELEASE_SCHEMA)
    snaps = pl.DataFrame({"release_id": ["legacy:testduck"], "weekend_end": [date(1985, 5, 26)]})
    out = build.assemble_releases(rel, snaps, None, dist.names_table())
    got = {r["release_id"]: (r["distributor"], r["distributor_charted"]) for r in out.to_dicts()}
    assert got["legacy:testduck"] == ("Buena Vista", "BV")
    assert got["legacy:testcar"] == ("TriStar", "TriS")
    assert got["legacy:testtiny"] == ("Tiny", "Tiny")  # no page named it: as charted
    assert got["legacy:testnone"] == (None, None)
    assert got["bom:rl1"] == ("Walt Disney Studios Motion Pictures",) * 2
    assert build.assemble_releases(rel, snaps, None).filter(pl.col("release_id") == "legacy:testduck") \
        .select("distributor", "distributor_charted").row(0) == ("BV", "BV")


def test_the_worldwide_charts_studio_column_too(setup):
    _, fetcher = setup
    dist.run(fetcher)
    df = pl.DataFrame({"studio": ["BV", "Tiny", None]})
    assert dist.apply(df, dist.names_table(), column="studio", charted=None)["studio"].to_list() == [
        "Buena Vista", "Tiny", None]
