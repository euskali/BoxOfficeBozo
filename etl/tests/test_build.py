from __future__ import annotations

import json
from datetime import datetime

import polars as pl

from boffo_etl import build
from boffo_etl.fetch import Fetcher
from boffo_etl.sources import stat695
from boffo_etl.sources.stat695 import git_blob_sha1

from test_stat695 import write_fixture_rda


def test_build_creates_dirs_and_manifest(repo, capsys):
    assert build.main([]) == 0
    for d in ("data/raw", "data/build", "site/public/data"):
        assert (repo / d).is_dir()
    m = json.loads((repo / "site/public/data/manifest.json").read_text())
    assert m["schema_version"] == 1
    assert m["tables"] == []
    assert m["git_sha"] is None
    datetime.fromisoformat(m["built_at"])
    out = capsys.readouterr().out
    assert "disabled" in out
    assert "step stat695: skipped, its raw input is not cached" in out
    assert "step bom_weekend: skipped, its raw input is not cached" in out
    assert "step wikidata: skipped, its raw input is not cached" in out
    assert "step cpi: skipped, its raw input is not cached" in out
    assert "not implemented" not in out


def test_build_fails_when_data_is_required(repo, monkeypatch, capsys):
    monkeypatch.setenv("BOFFO_REQUIRE_DATA", "1")
    assert build.main([]) == 1
    assert "FAILED" in capsys.readouterr().err


def test_build_records_git_sha_and_fetch_flag(repo, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("BOFFO_FETCH", "1")
    monkeypatch.setattr(build, "STEPS", [("stat695", "M1", lambda: None)])  # never touch the network
    assert build.main([]) == 0
    assert json.loads((repo / "site/public/data/manifest.json").read_text())["git_sha"] == "abc123"
    assert "ENABLED" in capsys.readouterr().out


def test_build_aborts_on_manual_errors(repo, capsys):
    (repo / "data/manual/ticket_prices.csv").write_text("bad,header\n", encoding="utf-8")
    assert build.main([]) == 1
    assert not (repo / "site/public/data/manifest.json").exists()


def test_full_build_from_cached_rda(repo, monkeypatch, capsys):
    """Offline build from a synthetic mojo.rda already in the raw cache."""
    directory, digest = Fetcher._stem(stat695.URL)
    directory.mkdir(parents=True)
    path = write_fixture_rda(directory / f"{digest}.rda")
    monkeypatch.setattr(stat695, "BLOB_SHA1", git_blob_sha1(path.read_bytes()))

    assert build.main([]) == 0
    out = capsys.readouterr().out
    assert "stat695: 4 source rows -> 4 snapshots" in out
    assert "published snapshots.parquet: 4 rows" in out
    # Credits (M4) run on matched titles; offline, none are matched, so there's nothing to build.
    assert "step credits: running" in out and "no titles are matched to Wikidata items" in out
    # M5 needs the cpi step's table, which offline isn't there.
    assert "step cume: skipped, data/build/cpi.parquet is missing" in out
    # The studios need only the releases: each distributor is a studio of its own here.
    assert "step studios: running" in out

    site = repo / "site/public/data"
    snaps = pl.read_parquet(site / "snapshots.parquet")
    assert snaps.height == 4 and set(snaps["source"]) == {"stat695"}
    # Offline, no archived chart is cached: the missing theater counts stay empty, unsourced.
    assert "step theaters: skipped, no archived weekend chart is cached" in out
    assert snaps.schema == pl.Schema(build.PUBLISHED_SNAPSHOT_SCHEMA)
    assert snaps["theaters"].null_count() == 2 and snaps["theaters_capture_url"].null_count() == 4
    assert pl.read_parquet(site / "releases.parquet").height == 2
    tables = {t["name"]: t for t in json.loads((site / "manifest.json").read_text())["tables"]}
    assert set(tables) == {"snapshots", "releases", "titles", "studios", "genres", "title_genres", "daily"}
    # The fixture's films opened before 2002, so there are no daily grosses to read.
    assert "daily: 0 of 0 releases read" in out and tables["daily"]["rows"] == 0
    assert tables["snapshots"]["rows"] == 4 and len(tables["snapshots"]["sha256"]) == 64
    # No Wikidata snapshot offline: every release keeps its provisional id, and says so.
    rels = pl.read_parquet(site / "releases.parquet")
    assert set(rels["match_method"]) == {"unmatched"} and all(t.startswith("bb_") for t in rels["title_id"])
    assert sorted(pl.read_parquet(site / "titles.parquet")["title_id"]) == sorted(set(rels["title_id"]))
    for f in ("stat695_snapshots.parquet", "stat695_releases.parquet", "stat695_charts.parquet",
              "stat695_report.json", "stat695_rereleases.csv",
              "match.parquet", "match_report.csv", "match_report.json"):
        assert (repo / "data/build" / f).is_file()


def test_assemble_releases_recounts_stitched_releases():
    from datetime import date

    blank = {k: None for k in stat695.RELEASE_SCHEMA}
    rel = pl.DataFrame([{**blank, **r} for r in [
        {"release_id": "legacy:a", "source": "stat695", "source_key": "a", "first_weekend": date(2016, 12, 4),
         "last_weekend": date(2017, 1, 1), "weekends": 5},
        {"release_id": "bom:rl9", "source": "bom_weekend", "source_key": "rl9", "first_weekend": date(2017, 1, 8),
         "last_weekend": date(2017, 1, 8), "weekends": 1},
        {"release_id": "legacy:gone", "source": "stat695", "source_key": "gone", "first_weekend": date(2001, 1, 7),
         "last_weekend": date(2001, 1, 7), "weekends": 1},
        {"release_id": "legacy:fresh2017", "source": "bom_weekend", "source_key": "fresh2017",
         "first_weekend": date(2017, 1, 29), "last_weekend": date(2017, 1, 29), "weekends": 1},
    ]], schema=stat695.RELEASE_SCHEMA)
    snaps = pl.DataFrame({
        "release_id": ["legacy:a"] * 3 + ["bom:rl9"],
        "weekend_end": [date(2016, 12, 4), date(2017, 1, 1), date(2017, 1, 15), date(2017, 1, 8)],
    })
    links = pl.DataFrame({"release_id": ["legacy:a"], "bom_release_id": ["rl1"]})
    out = {r["release_id"]: r for r in build.assemble_releases(rel, snaps, links).to_dicts()}
    assert set(build.assemble_releases(rel, snaps, links).columns) == set(build.PUBLISHED_RELEASE_SCHEMA)
    assert (out["legacy:a"]["bom_release_id"], out["legacy:a"]["last_weekend"], out["legacy:a"]["weekends"]) == (
        "rl1", date(2017, 1, 15), 3)
    assert out["bom:rl9"]["bom_release_id"] == "rl9"
    assert out["legacy:gone"]["bom_release_id"] is None and out["legacy:gone"]["weekends"] == 1
    assert out["legacy:fresh2017"]["bom_release_id"] is None  # an old-style page's legacy id isn't an rl id


def test_a_step_that_rewrites_a_table_replaces_its_manifest_entry(tmp_path):
    a, b = tmp_path / "titles.parquet", tmp_path / "people.parquet"
    pl.DataFrame({"x": [1]}).write_parquet(a)
    pl.DataFrame({"y": [1, 2]}).write_parquet(b)
    tables = [build._table_entry(a)]
    build._put_entry(tables, b)
    pl.DataFrame({"x": [1, 2, 3]}).write_parquet(a)
    build._put_entry(tables, a)
    assert [(t["name"], t["rows"]) for t in tables] == [("titles", 3), ("people", 2)]


def test_a_film_on_no_weekend_chart_is_published_with_its_total(repo, monkeypatch, capsys):
    """A film the finals step found on the old yearly chart but on none of the weekend charts becomes a
    release with no snapshots, its total from the chart (a film page, no ranking)."""
    from datetime import date

    from boffo_etl.sources import finals
    directory, digest = Fetcher._stem(stat695.URL)
    directory.mkdir(parents=True)
    path = write_fixture_rda(directory / f"{digest}.rda")
    monkeypatch.setattr(stat695, "BLOB_SHA1", git_blob_sha1(path.read_bytes()))
    build_dir = repo / "data/build"
    build_dir.mkdir(parents=True, exist_ok=True)
    url = "https://web.archive.org/web/20180516000000/http://www.boxofficemojo.com/yearly/chart/?yr=1997&p=.htm"
    pl.DataFrame([{"source_key": "testdance97", "page": finals.YEARLY, "title": "Test Dance?",
                   "final_gross": 9_499_091, "run_end": None, "captured": date(2018, 5, 16), "capture_url": url,
                   "chart_year": 1997, "chart_page": 2, "distributor": "Mira.", "open_date": date(1997, 7, 11)}],
                 schema=finals.SCHEMA).write_parquet(build_dir / finals.TABLE)

    assert build.main([]) == 0
    out = capsys.readouterr().out
    assert "uncharted: 1 films on the yearly charts with no weekend chart added as releases" in out
    rels = pl.read_parquet(repo / "site/public/data/releases.parquet")
    dance = rels.filter(pl.col("release_id") == "yearly_chart:testdance97").row(0, named=True)
    assert (dance["source"], dance["release_date"], dance["weekends"], dance["first_weekend"], dance["final_gross"]) \
        == ("yearly_chart", date(1997, 7, 11), 0, None, 9_499_091)
    assert dance["final_source"] == ("Box Office Mojo, 1997 domestic grosses (yearly chart, page 2), Wayback Machine "
                                     f"capture of 16 May 2018 ({url})")
    titles = pl.read_parquet(repo / "site/public/data/titles.parquet")
    row = titles.filter(pl.col("title_id") == dance["title_id"]).row(0, named=True)
    assert (row["title"], row["year"], row["release_date"]) == ("Test Dance?", 1997, date(1997, 7, 11))
    snaps = pl.read_parquet(repo / "site/public/data/snapshots.parquet")
    assert snaps.filter(pl.col("release_id") == dance["release_id"]).height == 0


def test_correct_snapshots_puts_the_cited_total_on_its_chart_row():
    from datetime import date
    snaps = pl.DataFrame({"weekend_end": [date(2017, 4, 2), date(2017, 4, 16), date(2017, 4, 16)],
                          "release_id": ["bom:rl1", "bom:rl1", "bom:rl2"],
                          "total_gross": [2348507, 3402067, 500]},
                         schema={"weekend_end": pl.Date, "release_id": pl.String, "total_gross": pl.Int64})
    fix = {"weekend_end": date(2017, 4, 16), "title": "The Salesman", "charted_total_usd": 3402067,
           "total_gross_usd": 2402067}
    out, report = build.correct_snapshots(snaps, [
        {**fix, "release_id": "bom:rl1"},
        {**fix, "release_id": "bom:rl2"},  # the chart prints another total: left as it is
        {**fix, "release_id": "bom:rl3"},  # no such chart row
    ])
    assert out.columns == snaps.columns and out.schema == snaps.schema
    assert out["total_gross"].to_list() == [2348507, 2402067, 500]
    assert [a["release_id"] for a in report["applied"]] == ["bom:rl1"]
    assert [(u["release_id"], u["problem"]) for u in report["unapplied"]] == [
        ("bom:rl2", "the chart gives 500, not 3,402,067"),
        ("bom:rl3", "no chart row for this release on this weekend")]
    same, none = build.correct_snapshots(snaps, [])
    assert same.equals(snaps) and none == {"rows": 0, "applied": [], "unapplied": []}


def test_committed_snapshot_corrections_cite_a_page():
    from conftest import REAL_REPO_ROOT
    from boffo_etl.manual import load_manual
    rows = load_manual("snapshot_corrections.csv", REAL_REPO_ROOT / "data" / "manual")
    salesman = next(r for r in rows if r["release_id"] == "bom:rl2625537537")
    assert salesman["charted_total_usd"] - salesman["total_gross_usd"] == 1_000_000
    assert "boxofficemojo.com/release/rl2625537537" in salesman["source_url"]
