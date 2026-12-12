"""First runs of pre-1982 films from Box Office Mojo's archived title pages (the first_runs step),
against a fake Wayback Machine (no network). The pages are synthetic (``bom_html``), shaped like the
real ones; the films and figures are invented."""

from __future__ import annotations

import json
import time
from datetime import date

import httpx
import polars as pl
import pytest

from bom_html import title_page
from fake_archive import FakeArchive
from boffo_etl import fetch_status, paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.match import TITLE_SCHEMA
from boffo_etl.sources import first_runs as fr
from boffo_etl.sources.stat695 import RELEASE_SCHEMA

TODAY = date(2026, 12, 11)

# A 1974 drama back in 2022 whose page has its first run.
WIRETAP = title_page("Test Wiretap", 1974, [
    {"group": "Original Release", "rollout": "April 5, 1974-May 14, 2026", "markets": "Domestic, APAC",
     "dom": 3_210_000, "intl": 20_000},
    {"group": "2022 Re-release", "rollout": "January 14, 2022", "dom": 98_000},
], earliest="April 5, 1974\n            (Domestic)")
# A 1975 comedy whose original release has no domestic figure.
GRAIL = title_page("Test Grail", 1975, [
    {"group": "Original Release", "rollout": "May 9, 1975", "markets": "Domestic, APAC"},
    {"group": "2001 Re-release", "rollout": "June 14-March 26, 2002", "dom": 1_700_000},
], earliest="May 9, 1975 (Domestic)")
# A 1960 import whose "original release" is its first US run, in 2005: not a first run before 1982.
IMPORT = title_page("Test Import", 1960, [
    {"group": "Original Release", "rollout": "March 4, 1960-June 30, 2005", "markets": "3 markets",
     "dom": 410_000, "intl": 5_000},
], earliest="June 3, 2005 (Domestic)")
REDIRECT = "<html><head><title>IMDb</title></head><body><p>Moved</p></body></html>"


def published(site) -> None:
    """The published titles and releases: what tells the step which films to read."""
    titles = [
        {"title_id": "tt0000001", "title": "Test Wiretap", "year": 1974, "release_date": date(1974, 4, 5)},
        {"title_id": "tt0000002", "title": "Test Grail", "year": 1975, "release_date": date(1975, 5, 9)},
        {"title_id": "tt0000003", "title": "Test Import", "year": 1960, "release_date": None},
        {"title_id": "tt0000004", "title": "Test Unarchived", "year": 1971, "release_date": date(1971, 7, 16)},
        {"title_id": "tt0000005", "title": "Test Cited", "year": 1977, "pre1982_baseline_gross": 5e7,
         "baseline_is_rental": False, "baseline_source": "A cited row"},
        {"title_id": "tt0000006", "title": "Test Carried In", "year": 1981, "release_date": date(1981, 12, 4)},
        {"title_id": "tt0000007", "title": "Test Broken Page", "year": 1968, "release_date": date(1968, 6, 1)},
        {"title_id": "tt0000008", "title": "Test New", "year": 1990, "release_date": date(1990, 1, 5)},
        {"title_id": "tt0000009", "title": "Test Newsreel", "year": 1946, "release_date": date(1946, 3, 1)},
    ]
    releases = [
        {"release_id": "r1", "title_id": "tt0000001", "release_date": date(2022, 1, 14), "weekends": 9},
        {"release_id": "r2", "title_id": "tt0000002", "release_date": date(2001, 6, 14), "weekends": 20},
        {"release_id": "r3", "title_id": "tt0000003", "release_date": date(2005, 6, 3), "weekends": 5},
        {"release_id": "r4", "title_id": "tt0000004", "release_date": date(2026, 10, 16), "weekends": 2},
        {"release_id": "r5", "title_id": "tt0000005", "release_date": date(1997, 3, 7), "weekends": 4},
        {"release_id": "r6", "title_id": "tt0000006", "release_date": date(1981, 12, 4), "weekends": 12},
        {"release_id": "r7", "title_id": "tt0000007", "release_date": date(2018, 5, 4), "weekends": 1},
        {"release_id": "r8", "title_id": "tt0000008", "release_date": date(1990, 1, 5), "weekends": 3},
        {"release_id": "r9", "title_id": "tt0000009", "release_date": date(2016, 3, 4), "weekends": 1},
    ]
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(titles, schema=TITLE_SCHEMA).write_parquet(site / "titles.parquet")
    pl.DataFrame(releases, schema=RELEASE_SCHEMA).write_parquet(site / "releases.parquet")


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    published(paths.site_data())
    (paths.data_manual() / "ticket_prices.csv").write_text(  # an invented row: only its year matters here
        "year,avg_price_usd,source,source_url,notes\n1948,0.36,Test ticket price table,,\n", encoding="utf-8")
    fake = FakeArchive()
    url = fr.TITLE_URL.format
    fake.add_wayback(url(tt="tt0000001"), "20230101000000", WIRETAP.replace("3,210,000", "3,000,000"))  # older
    fake.add_wayback(url(tt="tt0000001"), "20260810000000", WIRETAP)
    fake.add_wayback(url(tt="tt0000002"), "20250515000000", GRAIL)
    fake.add_wayback(url(tt="tt0000003"), "20240301000000", IMPORT)
    # A 1946 film with its first run's figure: before the first ticket price, so left out.
    fake.add_wayback(url(tt="tt0000009"), "20240401000000", title_page("Test Newsreel", 1946, [
        {"group": "Original Release", "rollout": "March 1, 1946-May 3, 2016", "dom": 900_000}],
        earliest="March 1, 1946 (Domestic)"))
    # The newest capture is a redirect: the next one is read.
    fake.add_wayback(url(tt="tt0000007"), "20250101000000", REDIRECT)
    fake.add_wayback(url(tt="tt0000007"), "20240101000000", REDIRECT)
    fake.add_wayback(url(tt="tt0000007"), "20230101000000", REDIRECT)
    fake.add_wayback(url(tt="tt0000007"), "20220101000000", WIRETAP)  # beyond CAPTURES_TRIED: never read
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    return fake, fetcher


# --- the page ----------------------------------------------------------------------------------------

def test_rollout_start_reads_the_first_day():
    assert fr.rollout_start("April 7, 1974-May 14, 2026") == date(1974, 4, 7)
    assert fr.rollout_start("May 2-4, 2025") == date(2025, 5, 2)
    assert fr.rollout_start("June 15-March 27, 2002") == date(2001, 6, 15)  # the year before the end's
    assert fr.rollout_start("August 9, 2024") == date(2024, 8, 9)
    assert fr.rollout_start("") is None


def test_parse_title_page_reads_the_earliest_release_and_each_release_group():
    assert fr.parse_title_page(WIRETAP) == {
        "earliest": "1974-04-05", "earliest_market": "Domestic",
        "rows": [{"group": "Original Release", "start": "1974-04-05", "domestic": 3_210_000},
                 {"group": "2022 Re-release", "start": "2022-01-14", "domestic": 98_000}]}
    assert fr.parse_title_page(GRAIL)["rows"][0] == {"group": "Original Release", "start": "1975-05-09", "domestic": None}
    with pytest.raises(fr.NotAPage):
        fr.parse_title_page(REDIRECT)


def test_first_run_takes_only_a_us_original_release_before_1982():
    assert fr.first_run(fr.parse_title_page(WIRETAP)) == (
        fr.FOUND, {"domestic": 3_210_000, "rollout_start": date(1974, 4, 5)})
    assert fr.first_run(fr.parse_title_page(GRAIL))[0] == fr.NO_FIGURE
    assert fr.first_run(fr.parse_title_page(IMPORT))[0] == fr.NOT_FIRST_US_RUN
    no_original = title_page("Test Late", 1977, [{"group": "2007 Release", "rollout": "March 30, 2007", "dom": 400_000}],
                             earliest="March 30, 2007 (Domestic)")
    assert fr.first_run(fr.parse_title_page(no_original))[0] == fr.NO_ORIGINAL
    abroad = WIRETAP.replace("(Domestic)", "(United Kingdom)")  # the page dates it by a release abroad
    assert fr.first_run(fr.parse_title_page(abroad))[0] == fr.NOT_FIRST_US_RUN


# --- the step ----------------------------------------------------------------------------------------

def test_run_reads_the_films_missing_their_first_runs_and_puts_the_figures_on_their_titles(setup):
    fake, fetcher = setup
    assert fr.run(fetcher, today=TODAY, log=lambda *a: None) == [paths.site_data() / "titles.parquet"]
    rows = {r["title_id"]: r for r in pl.read_parquet(paths.data_build() / fr.TABLE).to_dicts()}
    # Only the films that opened before 1982 with no baseline and no original run carried in.
    assert set(rows) == {"tt0000001", "tt0000002", "tt0000003", "tt0000004", "tt0000007", "tt0000009"}
    assert {t: r["status"] for t, r in rows.items()} == {
        "tt0000001": "found", "tt0000002": "no_figure", "tt0000003": "not_first_us_run",
        "tt0000004": "no_capture", "tt0000007": "unreadable", "tt0000009": "before_ticket_prices"}
    wiretap = rows["tt0000001"]  # from the newest capture
    assert (wiretap["domestic"], wiretap["rollout_start"], wiretap["captured"]) == (3_210_000, date(1974, 4, 5),
                                                                                   date(2026, 8, 10))
    assert not any("20220101000000" in u for u in fake.requests)

    titles = {r["title_id"]: r for r in pl.read_parquet(paths.site_data() / "titles.parquet").to_dicts()}
    assert (titles["tt0000001"]["pre1982_baseline_gross"], titles["tt0000001"]["baseline_is_rental"]) == (3_210_000, False)
    assert titles["tt0000001"]["baseline_source"] == (
        "Box Office Mojo, title page for Test Wiretap, its Original Release row (domestic), Wayback Machine capture "
        "of 10 Aug 2026 (https://web.archive.org/web/20260810000000/https://www.boxofficemojo.com/title/tt0000001/)")
    assert titles["tt0000005"]["baseline_source"] == "A cited row"  # a cited baseline is left alone
    assert all(titles[t]["pre1982_baseline_gross"] is None
               for t in ("tt0000002", "tt0000003", "tt0000004", "tt0000009"))

    report = json.loads((paths.data_build() / fr.REPORT).read_text())
    assert (report["films"], report["found"], report["found_gross"], report["complete"]) == (6, 1, 3_210_000, True)
    assert report["status"] == {"found": 1, "no_figure": 1, "not_first_us_run": 1, "no_capture": 1, "unreadable": 1,
                                "before_ticket_prices": 1}
    assert report["before_ticket_prices"] == [
        {"title_id": "tt0000009", "title": "Test Newsreel", "year": 1946, "domestic": 900_000}]
    assert [x["title_id"] for x in report["not_first_us_run_examples"]] == ["tt0000003"]
    assert fetch_status._first_runs(paths.data_build()) == []

    # Old captures never change: a second run fetches nothing, and finds the figure on the title already.
    before = len(fake.requests)
    assert fr.run(fetcher, today=TODAY, log=lambda *a: None) == []
    assert len(fake.requests) == before


def test_out_of_time_leaves_the_rest_for_the_next_pass(setup):
    fake, fetcher = setup
    assert fr.run(fetcher, today=TODAY, deadline=time.monotonic() - 1, log=lambda *a: None) == []
    report = json.loads((paths.data_build() / fr.REPORT).read_text())
    # the most charted first
    assert (report["complete"], report["stopped"], report["first_unfetched"]) == (False, "time budget", "tt0000002")
    assert not fake.requests
    assert fetch_status._first_runs(paths.data_build()) == [
        "first_runs: 6 title pages not read yet for pre-1982 first runs, first tt0000002 (time budget)"]


def test_without_published_titles_nothing_is_read(setup):
    fake, fetcher = setup
    (paths.site_data() / "titles.parquet").unlink()
    assert fr.run(fetcher, today=TODAY, log=lambda *a: None) == []
    assert not fake.requests and not (paths.data_build() / fr.REPORT).exists()


def test_offline_with_nothing_cached_is_skipped(setup, monkeypatch):
    _, fetcher = setup
    monkeypatch.delenv("BOFFO_FETCH")
    with pytest.raises(FetchDisabledError):
        fr.run(fetcher, today=TODAY, log=lambda *a: None)


def test_a_cited_exclusion_leaves_out_the_figure_while_the_page_gives_it(setup):
    fake, fetcher = setup
    (paths.data_manual() / "first_run_exclusions.csv").write_text(  # invented rows
        "title_id,title,domestic_gross_usd,reason,source,source_url,notes\n"
        "tt0000001,Test Wiretap,3210000,Far too small for its first run,Test page for Test Wiretap,https://example.org/wiretap,\n"
        "tt0000003,Test Import,999,The page gave another figure once,Test page for Test Import,https://example.org/import,\n", encoding="utf-8")
    assert fr.run(fetcher, today=TODAY, log=lambda *a: None) == []  # nothing found, so titles.parquet is left alone
    rows = {r["title_id"]: r["status"] for r in pl.read_parquet(paths.data_build() / fr.TABLE).to_dicts()}
    assert (rows["tt0000001"], rows["tt0000003"]) == ("excluded", "not_first_us_run")
    titles = {r["title_id"]: r for r in pl.read_parquet(paths.site_data() / "titles.parquet").to_dicts()}
    assert titles["tt0000001"]["pre1982_baseline_gross"] is None
    report = json.loads((paths.data_build() / fr.REPORT).read_text())
    assert report["excluded"] == [{"title_id": "tt0000001", "title": "Test Wiretap", "domestic": 3_210_000,
                                   "reason": "Far too small for its first run"}]
    assert report["exclusions_unused"] == ["tt0000003"]

    # A page that gives another figure than the row's: the figure is used.
    (paths.data_manual() / "first_run_exclusions.csv").write_text(
        "title_id,title,domestic_gross_usd,reason,source,source_url,notes\n"
        "tt0000001,Test Wiretap,3000000,Far too small for its first run,Test page for Test Wiretap,https://example.org/wiretap,\n", encoding="utf-8")
    fr.run(fetcher, today=TODAY, log=lambda *a: None)
    titles = {r["title_id"]: r for r in pl.read_parquet(paths.site_data() / "titles.parquet").to_dicts()}
    assert titles["tt0000001"]["pre1982_baseline_gross"] == 3_210_000
    assert json.loads((paths.data_build() / fr.REPORT).read_text())["exclusions_unused"] == ["tt0000001"]


def test_a_late_run_that_goes_back_before_1982_holds_the_first_run(setup):
    """A 1975 film whose one chart, in 2024, is on an undated release whose weeks counter goes back to
    1975: that chart's total has its first run (cume dates it 1 Jan 1982), so its page isn't read."""
    fake, fetcher = setup
    site = paths.site_data()
    pl.concat([pl.read_parquet(site / "titles.parquet"), pl.DataFrame(
        [{"title_id": "tt0000010", "title": "Test Late Run", "year": 1975, "release_date": date(1975, 6, 20)}],
        schema=TITLE_SCHEMA)]).write_parquet(site / "titles.parquet")
    pl.concat([pl.read_parquet(site / "releases.parquet"), pl.DataFrame(
        [{"release_id": "r10", "title_id": "tt0000010", "release_date": None, "weekends": 1}],
        schema=RELEASE_SCHEMA)]).write_parquet(site / "releases.parquet")
    titles, releases = pl.read_parquet(site / "titles.parquet"), pl.read_parquet(site / "releases.parquet")
    ids = lambda late: [t for t, _ in fr.targets(titles, releases, late)]  # noqa: E731
    assert "tt0000010" in ids(None)
    assert "tt0000010" not in ids({"r10": date(1975, 6, 22)})
    assert "tt0000010" in ids({"r10": date(1990, 1, 7)})  # a late run that opened in 1990 holds only its own

    sunday = date(2024, 12, 29)
    pl.DataFrame({"release_id": ["r10"], "weekend_end": [sunday],
                  "weeks": [(sunday - date(1975, 6, 22)).days // 7 + 1], "total_gross": [260_000_000]}
                 ).write_parquet(site / "snapshots.parquet")
    fr.run(fetcher, today=TODAY, log=lambda *a: None)
    read = pl.read_parquet(paths.data_build() / fr.TABLE)["title_id"].to_list()
    assert "tt0000010" not in read and "tt0000001" in read
