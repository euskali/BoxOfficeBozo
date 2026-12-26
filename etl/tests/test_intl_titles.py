"""Lifetime overseas grosses by country from the new site's archived title pages (the intl_titles
step), against a fake Wayback Machine (no network). The pages are synthetic (``bom_html``), in the two
layouts the real ones have; the films and figures are invented."""

from __future__ import annotations

import json
import time
from datetime import date

import httpx
import polars as pl
import pytest

from bom_html import title_page_abroad
from fake_archive import FakeArchive
from boffo_etl import checks, fetch_status, paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.sources import international as intl
from boffo_etl.sources import intl_titles as it
from boffo_etl.sources.first_runs import TITLE_URL, NotAPage

TODAY = date(2026, 12, 26)
REGIONS = {
    "Domestic": [{"area": "Domestic", "date": "Jul 21, 2023", "opening": 2_000_000, "gross": 5_000_000}],
    "Europe, Middle East, and Africa": [
        {"area": "United Kingdom", "date": "Jul 21, 2023", "opening": 700_000, "gross": 3_000_000},
        {"area": "Germany", "date": "2023", "gross": 1_000_000},
        {"area": "Italy", "date": "Aug 23, 2023", "gross": None}],
    "China": [{"area": "China", "date": "Aug 30, 2023", "opening": 900_000, "gross": 2_000_000}],
}
ATOM = title_page_abroad("Test Atom", 2023, 6_100_000, REGIONS)
SPACE = title_page_abroad("Test Space", 2014, 4_000_000, {
    "Domestic": [{"area": "Domestic", "gross": 5_000_000}],
    "APAC": [{"area": "South Korea", "gross": 3_000_000}, {"area": "Russia/CIS", "gross": 1_500_000}],
}, lifetime=True)
HOME = title_page_abroad("Test Home", 2021, None, {"Domestic": REGIONS["Domestic"]})
REDIRECT = "<html><head><title>IMDb</title></head><body><p>Moved</p></body></html>"


def test_reads_the_markets_of_a_film_released_once():
    assert [(m.country_code, m.country, m.release_date, m.opening, m.total) for m in it.parse_title_page(ATOM)] == [
        ("00", "Foreign total", None, None, 6_100_000),
        (None, "United Kingdom", date(2023, 7, 21), 700_000, 3_000_000),
        (None, "Germany", None, None, 1_000_000),
        (None, "China", date(2023, 8, 30), 900_000, 2_000_000)]


def test_reads_the_lifetime_markets_of_a_film_released_more_than_once():
    # Not the By Release table's figures, nor Domestic.
    assert [(m.country_code, m.country, m.release_date, m.opening, m.total) for m in it.parse_title_page(SPACE)] == [
        ("00", "Foreign total", None, None, 4_000_000), (None, "South Korea", None, None, 3_000_000),
        (None, "Russia/CIS", None, None, 1_500_000)]


def test_an_area_listed_twice_is_added_up():
    page = title_page_abroad("Test Twice", 2023, 5, {"Asia Pacific": [
        {"area": "Japan", "date": "Mar 29, 2024", "opening": 1, "gross": 2},
        {"area": "Japan", "date": "Jul 21, 2023", "opening": 2, "gross": 3}]})
    m = it.parse_title_page(page)[1]
    assert (m.country, m.release_date, m.opening, m.total) == ("Japan", date(2023, 7, 21), 2, 5)


def test_a_page_with_no_overseas_gross_and_a_page_that_is_not_one():
    assert it.parse_title_page(HOME) == []
    with pytest.raises(NotAPage):
        it.parse_title_page(REDIRECT)
    with pytest.raises(NotAPage):  # a layout this doesn't know: never read as "no overseas gross"
        it.parse_title_page("<title>Test - Box Office Mojo</title><h1>Test</h1>")


# --- the step ----------------------------------------------------------------------------------------

# release, title id, title, weekends' first day, total
FILMS = [
    ("r_atom", "tt0000001", "Test Atom", date(2023, 7, 23), 5_000_000),
    ("r_space", "tt0000002", "Test Space", date(2014, 11, 9), 180_000_000),  # older: read after the newer ones
    ("r_space2", "tt0000002", "Test Space", date(2024, 12, 8), 15_000_000),
    ("r_home", "tt0000003", "Test Home", date(2021, 3, 7), 4_000_000),
    ("r_tab", "tt0000004", "Test Tab", date(2010, 3, 7), 90_000_000),  # has a Foreign tab
    ("r_tab2", "tt0000004", "Test Tab", date(2022, 3, 7), 2_000_000),  # ...so neither is its later release read
    ("r_none", "tt0000005", "Test None", date(2022, 3, 6), 3_000_000),  # archived only before it opened
    ("r_broken", "tt0000006", "Test Broken", date(2022, 4, 3), 2_000_000),
    ("r_small", "tt0000007", "Test Small", date(2022, 4, 3), 900_000),
    ("r_noid", "x123", "Test No Id", date(2022, 4, 3), 9_000_000),
    ("r_new", "tt0000008", "Test New", date(2026, 11, 8), 7_000_000),
]


def archive() -> FakeArchive:
    fa = FakeArchive()

    def add(n: int, ts: str, html: str) -> None:
        fa.add_wayback(TITLE_URL.format(tt=f"tt000000{n}"), ts, html)
    add(1, "20230901000000", ATOM.replace("6,100,000", "4,000,000"))
    add(1, "20250103000000", ATOM)
    add(1, "20250601000000", REDIRECT)  # the newest isn't readable: the next one is read
    add(2, "20251212000000", SPACE)
    add(3, "20240101000000", HOME)
    add(4, "20240101000000", ATOM)
    add(5, "20210101000000", ATOM)
    add(6, "20230101000000", REDIRECT)
    add(8, "20261120000000", ATOM.replace("6,100,000", "9,000,000"))
    return fa


def fetcher_for(fa: FakeArchive) -> Fetcher:
    return Fetcher(httpx.Client(transport=httpx.MockTransport(fa)), min_interval=0, sleep=lambda s: None)


TAB = {"release_id": "r_tab", "country_code": "00", "country": "Foreign total", "total": 1, "is_final": True,
       "page": "foreign_tab", "capture_url": "https://web.archive.org/web/1/tab"}


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame([{"release_id": r, "title_id": t, "title": n} for r, t, n, _, _ in FILMS]) \
        .write_parquet(site / "releases.parquet")
    pl.DataFrame([{"release_id": r, "weekend_end": d, "total_gross": g} for r, _, _, d, g in FILMS]) \
        .write_parquet(site / "snapshots.parquet")
    pl.DataFrame([TAB], schema=intl.MARKETS_SCHEMA).write_parquet(site / intl.MARKETS_TABLE)
    fa = archive()
    return fa, fetcher_for(fa)


def run(fetcher, today=TODAY, **kw):
    return it.run(fetcher, today=today, log=lambda *a: None, **kw)


def markets() -> pl.DataFrame:
    return pl.read_parquet(paths.site_data() / intl.MARKETS_TABLE)


def report() -> dict:
    return json.loads((paths.data_build() / it.REPORT).read_text(encoding="utf-8"))


def test_targets_are_the_films_without_a_foreign_tab_newer_first(setup):
    site = paths.site_data()
    films = it.targets(pl.read_parquet(site / "releases.parquet"), pl.read_parquet(site / "snapshots.parquet"), markets())
    assert [f.release_id for f in films] == ["r_new", "r_atom", "r_home", "r_none", "r_broken", "r_space"]
    assert (films[-1].first_weekend, films[-1].total_gross) == (date(2014, 11, 9), 180_000_000)


def test_adds_the_missing_films_markets_and_keeps_the_foreign_tabs(setup, monkeypatch):
    fa, fetcher = setup
    before = markets()
    assert run(fetcher) == [paths.site_data() / intl.MARKETS_TABLE]
    got = markets()
    assert dict(got.schema) == intl.MARKETS_SCHEMA
    assert got.filter(pl.col("release_id") == "r_tab").equals(before)
    assert set(got["release_id"]) == {"r_tab", "r_atom", "r_space", "r_new"}
    atom = got.filter(pl.col("release_id") == "r_atom")
    assert atom["total"].to_list() == [6_100_000, 3_000_000, 1_000_000, 2_000_000]
    assert atom["as_of"].unique().to_list() == [date(2025, 1, 3)] and atom["page"].unique().to_list() == ["title_page"]
    assert atom["capture_url"][0] == "https://web.archive.org/web/20250103000000/https://www.boxofficemojo.com/title/tt0000001/"
    r = report()
    assert r["statuses"] == {"ok": 3, "no_overseas": 1, "no_capture": 1, "no_page": 1} and r["unfetched"] == 0
    assert [o["title_id"] for o in r["over_total"]] == ["tt0000002"]  # 4.5M of markets against 4M
    issues = checks.check_intl_titles_report()
    assert [i.severity for i in issues] == ["warning", "warning"]
    assert "Test Broken (tt0000006)" in issues[0].message and "Test Space (tt0000002)" in issues[1].message

    # Again, offline: the same table (its own rows aren't taken for Foreign tabs), from the cache.
    fa.requests.clear()
    monkeypatch.delenv("BOFFO_FETCH")
    run(fetcher_for(fa))
    assert fa.requests == [] and markets().equals(got)


def test_a_recent_film_is_looked_up_again_each_month_and_keeps_its_last_figures_until_then(setup):
    fa, fetcher = setup
    run(fetcher)
    fa.add_wayback(TITLE_URL.format(tt="tt0000008"), "20270110000000", ATOM.replace("6,100,000", "12,000,000"))
    fa.requests.clear()
    january = date(2027, 1, 15)

    def total():
        return markets().filter((pl.col("release_id") == "r_new") & (pl.col("country_code") == "00"))["total"].to_list()
    run(fetcher, january, deadline=time.monotonic() - 1)  # no time: December's stands
    assert fa.requests == [] and total() == [9_000_000] and report()["unfetched"] == 0
    fa.fail.append("tt0000008")  # the archive is down: December's stands
    run(fetcher_for(fa), january)
    assert total() == [9_000_000]
    fa.fail.clear()
    fa.requests.clear()
    run(fetcher_for(fa), january)
    assert total() == [12_000_000]
    assert len(fa.requests) == 2 and all("tt0000008" in u for u in fa.requests)  # only the recent film


def test_out_of_time_or_a_busy_archive_leaves_films_for_the_next_build(setup):
    fa, fetcher = setup
    run(fetcher, deadline=time.monotonic() - 1)
    assert report()["statuses"] == {"not_fetched": 6} and fa.requests == [] and markets().height == 1
    assert not any("intl" in x for x in fetch_status.unfinished())  # a backfill: no extra pass
    fa.fail.append("id_/https://www.boxofficemojo.com/title/tt0000002")
    run(fetcher)
    r = report()
    assert r["statuses"]["error"] == 1 and r["first_unfetched"] == "tt0000002"


def test_offline_with_nothing_cached_leaves_the_table_alone(setup, monkeypatch):
    fa, _ = setup
    monkeypatch.delenv("BOFFO_FETCH")
    with pytest.raises(FetchDisabledError):
        run(fetcher_for(fa))
    assert markets().height == 1
