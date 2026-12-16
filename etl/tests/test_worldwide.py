"""Worldwide grosses from archived Box Office Mojo worldwide charts, against a fake Wayback Machine
(no network). The pages are synthetic (``bom_html``), shaped like the real ones; the films and
figures are invented."""

from __future__ import annotations

import json
import time
from datetime import date, timedelta

import httpx
import polars as pl
import pytest

from bom_html import lifetime_worldwide_page, new_weekend_page, new_worldwide_page, old_worldwide_page
from fake_archive import FakeArchive, canonical
from boffo_etl import fetch_status, paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.sources import worldwide as ww

TODAY = date(2026, 12, 5)
OLD_1993 = ww.OLD_URL.format(year=1993)
NEW_2024 = ww.NEW_URL.format(year=2024)

OLD_ROWS = [
    {"rank": 1, "id": "testdino", "title": "Test Dinosaur Picture", "studio": "Uni.", "ww": 914_700_000,
     "dom": 357_100_000, "os": 557_600_000},
    {"rank": 2, "id": "testnanny", "title": "Test Nanny", "studio": "Fox", "ww": 441_300_000, "dom": 219_200_000,
     "os": 222_100_000},
    {"rank": 3, "id": "testimport", "title": "Test Import", "studio": "Mira.", "ww": 4_400, "dom": None, "os": 4_400},
]
NEW_ROWS = [
    {"rank": 1, "gr": "gr111", "title": "Test Sequel 2", "ww": 1_698_863_816, "dom": 652_980_194,
     "intl": 1_045_883_622},
    {"rank": 2, "gr": "gr222", "title": "X-Test: Dark Phoenix", "ww": 252_442_974, "dom": 65_845_974,
     "intl": 186_597_000},
    {"rank": 3, "gr": "gr333", "title": "Test Space Picture 2024 Re-release", "ww": 30_000_000, "dom": 15_207_563,
     "intl": 14_792_437},
    {"rank": 4, "gr": "gr444", "title": "Test Abroad Hit", "ww": 20_000_000, "dom": None, "intl": 20_000_000},
    {"rank": 5, "gr": "gr555", "title": "Test Small Picture", "ww": 2_000_000, "dom": 1_983_648, "intl": 16_352},
]
LIFETIME_ROWS = [
    {"rank": 1, "tt": "tt0000001", "title": "Test Sequel 2", "ww": 1_700_000_000, "dom": 653_000_000,
     "intl": 1_047_000_000, "year": 2024},
    {"rank": 2, "tt": "tt0000999", "title": "Test Never Here", "ww": 900_000_000, "dom": 5_000_000,
     "intl": 895_000_000, "year": 2023},
]


def published(site, extra: list[tuple] = (), weeks: dict[str, list[tuple[date, int]]] | None = None) -> None:
    """Our releases, their charted totals and titles: what the worldwide step matches against. A
    release's one weekend is two days after it opened unless ``weeks`` gives its (Sunday, total)s."""
    rel = [
        # release_id, title_id, source_key, title, label, release_date, gross
        ("legacy:testdino", "tt0000010", "testdino", "Test Dinosaur Picture", None, date(1993, 6, 11), 357_067_947),
        ("legacy:testnanny", "tt0000011", "testnanny", "Test Nanny", None, date(1993, 11, 24), 219_195_243),
        ("bom:rl1", "tt0000001", "rl1", "Test Sequel 2", None, date(2024, 6, 14), 652_980_194),
        ("bom:rl2", "tt0000002", "rl2", "Dark Phoenix", None, date(2024, 6, 7), 65_845_974),
        ("bom:rl3", "tt0000003", "rl3", "Test Space Picture", None, date(2014, 11, 7), 188_020_017),
        ("bom:rl4", "tt0000003", "rl4", "Test Space Picture", "2024 Re-release", date(2024, 9, 27), 12_085_180),
        ("bom:rl5", "tt0000005", "rl5", "Test Small Picture", None, date(2024, 12, 25), 1_812_328),
        ("bom:rl6", "tt0000006", "rl6", "Test Small Picture", None, date(2024, 3, 1), 400_000),  # another film
        *extra,
    ]
    pl.DataFrame(
        [{"release_id": r[0], "title_id": r[1], "source_key": r[2], "title": r[3], "label": r[4], "release_date": r[5],
          "first_weekend": r[5]} for r in rel]
    ).write_parquet(site / "releases.parquet")
    weeks = weeks or {}
    pl.DataFrame([{"release_id": r[0], "weekend_end": day, "total_gross": total}
                  for r in rel for day, total in weeks.get(r[0], [(r[5] + timedelta(days=2), r[6])])]
                 ).write_parquet(site / "snapshots.parquet")
    titles = sorted({r[1] for r in rel})
    pl.DataFrame({"title_id": titles}).write_parquet(site / "titles.parquet")


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    published(site)
    fake = FakeArchive()
    # The newest 1993 capture is the new site's domestic page the old URL redirected to in 2020;
    # CDX is asked only for captures before the old site moved, so the 2019 one is read.
    fake.add_wayback(OLD_1993, "20190915000000", old_worldwide_page(1993, OLD_ROWS))
    fake.add_wayback(OLD_1993, "20190701000000", old_worldwide_page(1993, OLD_ROWS[:1]))
    fake.add_wayback(OLD_1993, "20200725000000", "<html><h1>Domestic Box Office For 1993</h1></html>")
    fake.add_wayback(NEW_2024, "20261115000000", new_worldwide_page(2024, NEW_ROWS))
    fake.add_wayback(ww.lifetime_url(0), "20261115000000", lifetime_worldwide_page(LIFETIME_ROWS))
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    return fake, fetcher


def test_money():
    assert ww.old_money("$1,067.0") == 1_067_000_000
    assert ww.old_money("$983.8") == 983_800_000
    assert ww.old_money("$4.4k") == 4_400
    assert ww.old_money("$0.5") == 500_000
    assert ww.old_money("n/a") is None
    assert ww.new_money("$2,799,439,100") == 2_799_439_100
    assert ww.new_money("-") is None


def test_parse_old():
    rows = ww.parse_old(old_worldwide_page(1993, OLD_ROWS), 1993)
    assert [(r["rank"], r["mojo_key"], r["studio"]) for r in rows] == [
        (1, "testdino", "Uni."), (2, "testnanny", "Fox"), (3, "testimport", "Mira.")]
    assert rows[0]["worldwide"] == 914_700_000 and rows[0]["international"] == 557_600_000
    assert rows[2]["domestic"] is None and rows[2]["worldwide"] == 4_400


def test_parse_old_refuses_another_page():
    with pytest.raises(ww.NotAChart, match="1993 worldwide"):
        ww.parse_old("<html><h1>Domestic Box Office For 1993</h1></html>", 1993)
    with pytest.raises(ww.NotAChart):  # the right page for another year
        ww.parse_old(old_worldwide_page(1994, OLD_ROWS), 1993)


def test_parse_new():
    rows = ww.parse_new(new_worldwide_page(2024, NEW_ROWS), 2024)
    assert [r["mojo_key"] for r in rows] == ["gr111", "gr222", "gr333", "gr444", "gr555"]
    assert rows[0]["worldwide"] == 1_698_863_816 and rows[0]["domestic"] == 652_980_194
    assert rows[3]["domestic"] is None and rows[3]["international"] == 20_000_000


def test_parse_new_refuses_the_domestic_chart():
    page = new_weekend_page(2024, 1, "January 5-7, 2024", [{"rank": 1, "rl": "rl1", "title": "X", "gross": 1, "total": 1}])
    with pytest.raises(ww.NotAChart):
        ww.parse_new(page, 2024)


def test_parse_lifetime_worldwide_only():
    rows = ww.parse_lifetime(lifetime_worldwide_page(LIFETIME_ROWS))
    assert [(r["mojo_key"], r["year"], r["worldwide"]) for r in rows] == [
        ("tt0000001", 2024, 1_700_000_000), ("tt0000999", 2023, 900_000_000)]
    with pytest.raises(ww.NotAChart, match="worldwide"):
        ww.parse_lifetime(lifetime_worldwide_page(LIFETIME_ROWS, area="Domestic"))


def test_run_reads_matches_and_writes(setup):
    fake, fetcher = setup
    [out] = ww.run(fetcher, TODAY)
    df = pl.read_parquet(out)
    by_key = {r["mojo_key"]: r for r in df.iter_rows(named=True)}

    # Old site: the newest capture from before the move, matched by its film id, rounded.
    dino = by_key["testdino"]
    assert (dino["chart"], dino["chart_year"], dino["title_id"], dino["match_method"]) == (
        "year", 1993, "tt0000010", "legacy_id")
    assert dino["is_rounded"] and dino["captured"] == date(2019, 9, 15)
    assert dino["capture_url"] == f"https://web.archive.org/web/20190915000000/{OLD_1993}"
    assert by_key["testimport"]["match_method"] == "unmatched"

    # New site: by title, year and domestic gross.
    assert (by_key["gr111"]["title_id"], by_key["gr111"]["match_method"]) == ("tt0000001", "title_gross")
    assert (by_key["gr222"]["title_id"], by_key["gr222"]["match_method"]) == ("tt0000002", "contained_gross")
    # A re-release: the title with its label, our charted total short of the final one.
    assert (by_key["gr333"]["release_id"], by_key["gr333"]["match_method"]) == ("bom:rl4", "title_gross")
    # Never opened in the US.
    assert by_key["gr444"]["match_method"] == "unmatched"
    # Two films of that name: the gross picks the right one.
    assert by_key["gr555"]["release_id"] == "bom:rl5"
    assert not by_key["gr111"]["is_rounded"]

    # Lifetime: by IMDb id, the film's own year.
    assert (by_key["tt0000001"]["chart"], by_key["tt0000001"]["chart_year"]) == ("lifetime", 2024)
    assert by_key["tt0000999"]["title_id"] is None

    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    assert report["complete"] is True
    assert report["page_status"]["ok"] == 3
    # Unmatched rows: the ones that never opened in the US are only counted; the rest are listed.
    assert report["unmatched_no_domestic"] == 2
    assert [(m["mojo_key"], m["domestic"]) for m in report["unmatched_with_domestic"]] == [("tt0000999", 5_000_000)]
    assert not [r for r in fetch_status.unfinished(paths.data_build()) if r.startswith("worldwide")]

    # A second run in the same month reads everything from the cache.
    n = len(fake.requests)
    ww.run(fetcher, TODAY)
    assert len(fake.requests) == n
    # Next month the new site's captures are looked up again; the old site's never are.
    ww.run(fetcher, date(2027, 1, 4))
    asked = fake.requests[n:]
    assert any("year%2Fworld%2F2027" in u or "year/world/2027" in u for u in asked)
    assert not any("yr%3D1993" in u or "yr=1993" in u for u in asked)


def test_unreadable_capture_is_skipped_and_not_fetched_again(setup):
    fake, fetcher = setup
    bad = ww.NEW_URL.format(year=2023)
    fake.add_wayback(bad, "20261101000000", "<html><h1>Robot check</h1></html>")
    fake.add_wayback(bad, "20261001000000", new_worldwide_page(2023, NEW_ROWS[:1]))
    ww.run(fetcher, TODAY)
    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    page = next(p for p in report["pages"] if p["page"] == "new 2023")
    assert (page["status"], page["captured"]) == ("ok", "2026-10-01")
    n = len(fake.requests)
    ww.run(fetcher, TODAY)
    assert len(fake.requests) == n  # the robot check was cached as unreadable


def test_time_budget(setup):
    _, fetcher = setup
    ww.run(fetcher, TODAY, deadline=time.monotonic() - 1)
    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    assert report["stopped"] == "time budget" and report["complete"] is False
    reasons = [r for r in fetch_status.unfinished(paths.data_build()) if r.startswith("worldwide")]
    assert reasons and "time budget" in reasons[0]


def test_nothing_cached_offline(repo):
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    published(site)
    with pytest.raises(FetchDisabledError):
        ww.run(Fetcher(), TODAY)


def test_a_capture_that_cant_be_fetched_is_passed_over(setup):
    fake, fetcher = setup
    gone, busy = ww.NEW_URL.format(year=2022), ww.NEW_URL.format(year=2021)
    # 2022: the newest capture is a 404, the next one is read.
    fake.wayback.setdefault(canonical(gone), []).append(("20261110000000", gone))
    fake.add_wayback(gone, "20261001000000", new_worldwide_page(2022, NEW_ROWS[:1]))
    # 2021: one capture the archive is too busy to serve, one 404: another pass may do better.
    fake.add_wayback(busy, "20261110000000", new_worldwide_page(2021, NEW_ROWS[:1]))
    fake.wayback.setdefault(canonical(busy), []).append(("20261001000000", busy))
    fake.fail.append(f"/web/20261110000000id_/{busy}")
    ww.run(fetcher, TODAY)
    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    status = {p["page"]: (p["status"], p["captured"]) for p in report["pages"]}
    assert status["new 2022"] == ("ok", "2026-10-01")
    assert status["new 2021"][0] == "error" and report["complete"] is False
    # Once the archive answers, the next pass reads it.
    fake.fail.clear()
    ww.run(fetcher, TODAY)
    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    assert report["complete"] is True


def test_cached_pages_are_read_after_the_deadline(setup):
    _, fetcher = setup
    ww.run(fetcher, TODAY)
    first = pl.read_parquet(paths.site_data() / "worldwide.parquet")
    ww.run(fetcher, TODAY, deadline=time.monotonic() - 1)
    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    assert report["complete"] is True and report["stopped"] is None
    assert pl.read_parquet(paths.site_data() / "worldwide.parquet").height == first.height


def test_a_film_on_both_lifetime_pages_keeps_its_newer_row(setup):
    fake, fetcher = setup
    fake.add_wayback(ww.lifetime_url(1), "20250601000000", lifetime_worldwide_page(
        [{**LIFETIME_ROWS[0], "rank": 201, "ww": 900_000_000}]))
    [out] = ww.run(fetcher, TODAY)
    rows = pl.read_parquet(out).filter(pl.col("mojo_key") == "tt0000001").rows(named=True)
    assert [(r["chart"], r["rank"], r["captured"]) for r in rows if r["chart"] == "lifetime"] == [
        ("lifetime", 1, date(2026, 11, 15))]


def test_old_site_rows_match_new_site_releases_by_title(repo, monkeypatch):
    """From 2017 our releases are keyed by the new site's ids, so the old site's 2018 chart is
    matched by title, allowing for its rounding to $0.1 million."""
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    published(site, extra=[("bom:rl7", "tt0000007", "rl7", "Test Late Picture", None, date(2018, 5, 4), 64_960_000)])
    fake = FakeArchive()
    url = ww.OLD_URL.format(year=2018)
    fake.add_wayback(url, "20190915000000", old_worldwide_page(2018, [
        {"rank": 1, "id": "testlate", "title": "Test Late Picture (2018)", "studio": "Uni.", "ww": 100_000_000,
         "dom": 65_000_000, "os": 35_000_000}]))
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    [out] = ww.run(fetcher, TODAY)
    row = pl.read_parquet(out).row(0, named=True)
    assert (row["release_id"], row["match_method"], row["is_rounded"]) == ("bom:rl7", "title_gross", True)


def test_a_film_still_running_matches_its_total_on_the_capture_day(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    runner = ("bom:rl8", "tt0000008", "rl8", "Test Long Runner", None, date(2025, 6, 6), 0)
    published(site, extra=[runner], weeks={"bom:rl8": [(date(2025, 6, 8), 20_000_000), (date(2025, 6, 29), 49_000_000),
                                                       (date(2025, 8, 31), 80_000_000)]})
    fake = FakeArchive()
    url = ww.NEW_URL.format(year=2025)
    fake.add_wayback(url, "20250701000000", new_worldwide_page(2025, [
        {"rank": 1, "gr": "gr888", "title": "Test Long Runner", "ww": 90_000_000, "dom": 50_000_000,
         "intl": 40_000_000}]))
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    [out] = ww.run(fetcher, date(2025, 7, 15))
    row = pl.read_parquet(out).row(0, named=True)
    assert (row["release_id"], row["match_method"]) == ("bom:rl8", "title_gross")


def _releases(rows: list[tuple]) -> pl.DataFrame:
    """(release_id, title, label, year, total): one weekend each, on New Year's Day of its year."""
    return pl.DataFrame([{"release_id": r[0], "title_id": f"tt{r[0]}", "source_key": r[0], "title": r[1],
                          "label": r[2], "year": r[3], "days": [date(r[3], 1, 1)], "totals": [r[4]]} for r in rows])


def _chart_row(title: str, year: int, dom: int) -> dict:
    return {"title": title, "chart_year": year, "domestic": dom, "is_rounded": False, "captured": date(2026, 12, 1),
            "match_method": "unmatched", "release_id": None, "title_id": None}


def test_looser_tiers_take_only_a_single_candidate():
    releases = _releases([
        ("1", "Test Heist: Episode Two - The Vault", None, 2017, 620_178_595),
        ("2", "Test Far Away Hit", None, 2026, 214_534),  # opened here two years after the chart's year
        ("3", "Test Cartoon 0: The Movie", None, 2022, 29_693_448),
        ("4", "Afraid", None, 2024, 6_724_102),
        ("5", "Test Dog Movie", "2021 Re-release", 2021, 850_000),
        ("6", "Test Twin", None, 2019, 20_000), ("7", "Test Twin", None, 2020, 25_000),
        ("8", "Test Small Picture", None, 2015, 101_542),
        ("9", "Test Claimed", None, 2018, 15_000),
    ])
    rows = [
        _chart_row("Test Heist: The Vault", 2017, 620_200_000),  # same figure, title shares its words
        _chart_row("Test Far Away Hit", 2024, 214_534),
        _chart_row("Test Cartoon 0", 2021, 34_542_754),  # the start of ours; we caught most of its run
        _chart_row("Beau Is Afraid", 2023, 8_176_562),  # ours is only the end of it: no
        _chart_row("Test Dog Movie", 2020, 2_188_425),  # ours is a re-release, this isn't: no
        _chart_row("Test Twin", 2019, 60_000),  # two of that name: no
        _chart_row("Ghost Train: The New Movie", 2015, 101_000),  # same figure, another title: no
        _chart_row("Test Claimed", 2018, 40_000),  # another row's release: no
    ]
    ww.match_titles(rows, releases, taken={"9"})
    assert [(r["release_id"], r["match_method"]) for r in rows] == [
        ("1", "same_gross"), ("2", "only_title"), ("3", "only_title"), (None, "unmatched"), (None, "unmatched"),
        (None, "unmatched"), (None, "unmatched"), (None, "unmatched")]


def test_a_hand_link_matches_a_row_the_rules_cant(repo, monkeypatch):
    """worldwide_links.csv names a chart row by its year and key and the release it is; a link to
    a row or release that isn't there is reported, not applied."""
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    published(site, extra=[("bom:rl9", "tt0000009", "rl9", "Test Train", None, date(2025, 4, 25), 47_700_000)])
    (paths.data_manual() / ww.LINKS).write_text(
        "chart_year,mojo_key,chart_title,source_key,title,source,source_url,notes\n"
        "2024,gr999,Test Anime: The Movie: Test Train,rl9,Test Train,Test chart,https://example.org/,Same film\n"
        "2024,gr000,Not On The Chart,rl9,Test Train,Test chart,https://example.org/,No such row\n",
        encoding="utf-8")
    fake = FakeArchive()
    fake.add_wayback(NEW_2024, "20261115000000", new_worldwide_page(2024, [
        {"rank": 1, "gr": "gr999", "title": "Test Anime: The Movie: Test Train", "ww": 90_000_000, "dom": 49_505_008,
         "intl": 40_494_992}]))
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    [out] = ww.run(fetcher, TODAY)
    row = pl.read_parquet(out).row(0, named=True)
    assert (row["release_id"], row["title_id"], row["match_method"]) == ("bom:rl9", "tt0000009", "manual_link")
    report = json.loads((paths.data_build() / ww.REPORT).read_text())
    assert report["links_unused"] == ["2024 gr000 (Not On The Chart -> rl9)"]


def test_a_legacy_id_read_another_way_still_matches():
    """stat695data keeps some legacy ids URL-escaped or with the ".HTM" on (Elizabeth's
    ``elizabeth%A0``), where the old chart's link gives them plainly: the same film."""
    releases = _releases([("testqueen%A0", "Test Queen", None, 1998, 30_000_000),
                          ("TESTSCORE2929.HTM", "Test Score 29-29", None, 2008, 260_000),
                          ("testtwin", "Test Twin", None, 2001, 5), ("TestTwin", "Test Twin", None, 2002, 6)])
    titles = pl.DataFrame({"title_id": releases["title_id"]})
    rows = [{**_chart_row(t, y, d), "site": "old", "chart": ww.YEAR, "mojo_key": k} for k, t, y, d in (
        ("testqueen\xa0", "Test Queen", 1998, 30_082_699), ("TESTSCORE2929", "Test Score 29-29", 2008, 268_431),
        ("TESTTWIN", "Some Other Picture", 2001, 999_999))]  # two of ours read that way: no
    ww.match_rows(rows, releases, titles)
    assert [(r["release_id"], r["match_method"]) for r in rows] == [
        ("testqueen%A0", "legacy_id"), ("TESTSCORE2929.HTM", "legacy_id"), (None, "unmatched")]


def test_near_misses_list_the_likeliest_releases():
    releases = _releases([
        ("1", "Test Opera: La Test", None, 2018, 1_333_159),
        ("2", "Test Opera: La Test", None, 2010, 900_000),  # too many years off
        ("3", "Something Else Entirely", None, 2018, 1_900_000),
    ]).with_columns(pl.lit(None, pl.Int64).alias("final_gross"))
    missed = [{"title": "MET Test Opera: La Test", "year": 2018}]
    ww.near_misses(missed, releases)
    assert [(n["source_key"], n["total"]) for n in missed[0]["near"]] == [("1", 1_333_159)]
