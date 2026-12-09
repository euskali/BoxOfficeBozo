"""Daily grosses, read from archived film pages on a fake Wayback Machine (no network). The pages
are synthetic (``bom_html``); the films and figures are invented."""

from __future__ import annotations

import csv
import json
import time
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import polars as pl
import pytest

from bom_html import (old_daily_calendar_page, old_daily_chart_page, old_daily_empty_page, old_weekend_page,
                      release_daily_page)
from fake_archive import FakeArchive
from boffo_etl import archives, checks, fetch_status, paths
from boffo_etl.fetch import MAX_ATTEMPTS, FetchDisabledError, Fetcher
from boffo_etl.sources import daily
from boffo_etl.sources.bom_pages import NotAChart

OLD = "http://www.boxofficemojo.com/movies/?page=daily&id={key}.htm"
REL = "https://www.boxofficemojo.com/release/{rl}/"
TODAY = date(2026, 12, 8)


def run_of(first: date, grosses: list[int], *, theaters: int = 3_000, start_total: int = 0) -> list[dict]:
    """Consecutive days from ``first``, with each day's gross to date."""
    out, total = [], start_total
    for i, g in enumerate(grosses):
        total += g
        out.append({"day": first + timedelta(days=i), "gross": g, "theaters": theaters, "to_date": total,
                    "rank": 1 + i % 3})
    return out


# --- parsers ---------------------------------------------------------------------------------------

def test_reads_a_release_pages_daily_table():
    days = run_of(date(2017, 12, 22), [40_000_000, 30_000_000, 25_000_000, 20_000_000])
    days[3] |= {"label": "Christmas Day", "est": True}
    rows = daily.parse_release_daily(release_daily_page("Test Saga", days))
    assert [(r.day, r.gross, r.theaters, r.to_date, r.day_num, r.rank, r.is_estimate, r.label) for r in rows] == [
        (date(2017, 12, 22), 40_000_000, 3_000, 40_000_000, 1, 1, False, None),
        (date(2017, 12, 23), 30_000_000, 3_000, 70_000_000, 2, 2, False, None),
        (date(2017, 12, 24), 25_000_000, 3_000, 95_000_000, 3, 3, False, None),
        (date(2017, 12, 25), 20_000_000, 3_000, 115_000_000, 4, 1, True, "Christmas Day"),
    ]
    with pytest.raises(NotAChart):
        daily.parse_release_daily("<html><body><p>Page not found</p></body></html>")


@pytest.mark.parametrize("links", [True, False])
def test_reads_an_old_daily_tab_as_a_calendar(links):
    # Friday April 30 to Monday May 3, 2004: two months, a Sunday with the weekend's figures too,
    # and the legend in Thursday's cell.
    days = run_of(date(2004, 4, 30), [9_000_000, 12_000_000, 8_000_000, 2_500_000], theaters=2_750)
    days[2] |= {"weekend": 29_000_000, "wk_rank": 1}
    html = old_daily_calendar_page("testcal", "Test Calendar", days, links=links)
    rows = daily.parse_old_daily(html)
    assert [(r.day, r.gross, r.theaters, r.to_date, r.day_num, r.rank) for r in rows] == [
        (date(2004, 4, 30), 9_000_000, 2_750, 9_000_000, 1, 1),
        (date(2004, 5, 1), 12_000_000, 2_750, 21_000_000, 2, 2),
        (date(2004, 5, 2), 8_000_000, 2_750, 29_000_000, 3, 3),
        (date(2004, 5, 3), 2_500_000, 2_750, 31_500_000, 4, 1),
    ]


def test_reads_an_old_daily_tab_as_a_chart():
    days = run_of(date(2003, 8, 29), [5_000_000, 6_000_000, 4_000_000], theaters=1_800)
    rows = daily.parse_old_daily(old_daily_chart_page("testchart", "Test Chart", days))
    assert [(r.day, r.gross, r.theaters, r.to_date, r.day_num, r.rank) for r in rows] == [
        (date(2003, 8, 29), 5_000_000, 1_800, 5_000_000, 1, 1),
        (date(2003, 8, 30), 6_000_000, 1_800, 11_000_000, 2, 2),
        (date(2003, 8, 31), 4_000_000, 1_800, 15_000_000, 3, 3),
    ]


def test_an_empty_daily_tab_lists_no_days_and_another_page_is_not_one():
    assert daily.parse_old_daily(old_daily_empty_page("testempty", "Test Empty")) == []
    with pytest.raises(NotAChart):
        daily.parse_old_daily(old_weekend_page("May 2-4, 2003", []))


def test_cleaning_keeps_one_row_a_day_with_a_gross():
    r = daily.DayRow
    rows = daily.clean([r(date(2004, 5, 2), 3), r(date(2004, 5, 1), 2), r(date(2004, 5, 2), 9),
                        r(date(2004, 5, 3), None)])
    assert [(x.day, x.gross) for x in rows] == [(date(2004, 5, 1), 2), (date(2004, 5, 2), 3)]


def test_own_run_keeps_the_runs_that_overlap_the_releases_weekend_charts():
    r = daily.DayRow
    first = [r(date(2001, 5, 16) + timedelta(days=i), 1) for i in range(200)]  # to Dec 1 2001
    encore = [r(date(2024, 12, 27), 1), r(date(2024, 12, 28), 1), r(date(2024, 12, 29), 1)]
    kept = daily.own_run(first + encore, date(2024, 12, 29), date(2024, 12, 29))
    assert kept == encore
    # A run starting a week before its first weekend chart (and gaps under RUN_GAP) is one run.
    run = [r(date(2005, 3, 1), 1), r(date(2005, 4, 15), 1), r(date(2005, 6, 1), 1)]
    assert daily.own_run(run, date(2005, 3, 6), date(2005, 3, 13)) == run
    assert daily.own_run(first, date(2015, 10, 25), date(2015, 11, 1)) == []


def test_old_daily_keys():
    k = daily.old_daily_key
    assert k("http://www.boxofficemojo.com:80/movies/?page=daily&id=testspider.htm") == "testspider"
    assert k("http://boxofficemojo.com/movies/?id=TestSpider.htm&page=daily&view=chart&p=.htm") == "testspider"
    assert k("http://www.boxofficemojo.com/movies/?page=daily&view=calendar&id=testspider.htm") == "testspider"
    assert k("http://www.boxofficemojo.com/movies/?page=daily&id=testspider.htm&sort=date") is None
    assert k("http://www.boxofficemojo.com/movies/?page=daily&view=graph&id=testspider.htm") is None
    assert k("http://www.boxofficemojo.com/movies/?page=main&id=testspider.htm") is None
    assert k("http://www.boxofficemojo.com/movies/?page=daily&id=.htm") is None


# --- the step --------------------------------------------------------------------------------------

def release(rid: str, title: str, key: str, source: str, rl: str | None = None) -> dict:
    return {"release_id": rid, "title": title, "source_key": key, "source": source, "bom_release_id": rl}


def weekends(rid: str, first: date, totals: list[int]) -> list[dict]:
    return [{"release_id": rid, "weekend_end": first + timedelta(weeks=i), "total_gross": t}
            for i, t in enumerate(totals)]


RELEASES = [
    release("legacy:testspider", "Test Spider", "testspider", "stat695"),
    release("legacy:testchart", "Test Chart", "testchart", "stat695"),
    release("legacy:testcal", "Test Calendar", "TestCal", "stat695"),
    release("legacy:testempty", "Test Empty", "testempty", "stat695"),
    release("legacy:testnone", "Test None", "testnone", "stat695"),
    release("legacy:testold", "Test Old", "testold", "stat695"),  # opened before 2002
    release("legacy:testsmall", "Test Small", "testsmall", "stat695"),  # under $1M
    release("bom:rl001", "Test Saga", "rl001", "bom_weekend", "rl001"),
    release("bom:rl002", "Test Late", "rl002", "bom_weekend", "rl002"),  # captured mid-run
    release("bom:rl003", "Test Lost", "rl003", "bom_weekend", "rl003"),  # never archived
    release("bom:rl004", "Test Broken", "rl004", "bom_weekend", "rl004"),  # archived, not a daily page
    release("bom:oldkey", "Test Oldkey", "testoldkey", "bom_weekend"),  # a 2019 old-site chart's id
]
SNAPS = (weekends("legacy:testspider", date(2002, 5, 5), [114_000_000, 200_000_000])
         + weekends("legacy:testchart", date(2003, 8, 31), [15_000_000])
         + weekends("legacy:testcal", date(2004, 5, 2), [29_000_000, 40_000_000])
         + weekends("legacy:testempty", date(2005, 3, 6), [3_000_000])
         + weekends("legacy:testnone", date(2006, 3, 5), [2_000_000])
         + weekends("legacy:testold", date(2001, 5, 6), [90_000_000])
         + weekends("legacy:testsmall", date(2005, 3, 6), [500_000])
         + weekends("bom:rl001", date(2017, 12, 24), [95_000_000, 160_000_000])
         + weekends("bom:rl002", date(2025, 11, 16), [20_000_000, 30_000_000, 34_000_000, 36_000_000])
         + weekends("bom:rl003", date(2018, 3, 4), [1_500_000])
         + weekends("bom:rl004", date(2018, 4, 1), [1_200_000])
         + weekends("bom:oldkey", date(2019, 6, 2), [4_000_000]))

SPIDER = run_of(date(2002, 5, 3), [39_000_000, 45_000_000, 30_000_000, 10_000_000, 9_000_000, 8_000_000, 7_000_000,
                                   20_000_000, 22_000_000, 11_000_000])  # to Sunday May 12, its last weekend
SAGA = run_of(date(2017, 12, 22), [40_000_000, 30_000_000, 25_000_000, 20_000_000, 10_000_000, 9_000_000,
                                   8_000_000, 6_000_000, 6_000_000, 6_000_000])  # to Dec 31, its last weekend
LATE = run_of(date(2025, 11, 14), [8_000_000, 7_000_000, 5_000_000] + [1_000_000] * 21)  # to Dec 7


def archive() -> FakeArchive:
    fa = FakeArchive()
    fa.add_wayback(OLD.format(key="testspider"), "20030601000000",
                   old_daily_calendar_page("testspider", "Test Spider", SPIDER, links=False))
    fa.add_wayback(OLD.format(key="testspider"), "20190815000000",
                   old_daily_calendar_page("testspider", "Test Spider", SPIDER))
    # Never read: a sorted view (the CDX filter drops it), another tab, and a capture from before
    # the film opened.
    fa.add_wayback(OLD.format(key="testspider") + "&sort=date", "20191001000000", "<html>sorted</html>")
    fa.add_wayback("http://www.boxofficemojo.com/movies/?page=main&id=testspider.htm", "20191002000000",
                   "<html>summary</html>")
    fa.add_wayback(OLD.format(key="testcal"), "20020101000000", old_daily_empty_page("testcal", "Test Calendar"))
    fa.add_wayback(OLD.format(key="testchart") + "&view=chart", "20040101000000",
                   old_daily_chart_page("testchart", "Test Chart", run_of(date(2003, 8, 29), [5_000_000, 6_000_000,
                                                                                            4_000_000])))
    # testcal: archived in mixed case, and its newest capture is an outage page: the next one is read.
    fa.add_wayback(OLD.format(key="TestCal"), "20040601000000", old_daily_calendar_page(
        "TestCal", "Test Calendar", run_of(date(2004, 4, 30), [9_000_000, 12_000_000, 8_000_000, 2_500_000] + [
            1_000_000] * 7)))
    fa.add_wayback(OLD.format(key="testcal"), "20040701000000", "<html><body>Down for maintenance</body></html>")
    fa.add_wayback(OLD.format(key="testempty"), "20060101000000", old_daily_empty_page("testempty", "Test Empty"))
    fa.add_wayback(OLD.format(key="testold"), "20030101000000", old_daily_calendar_page(
        "testold", "Test Old", run_of(date(2001, 5, 4), [10_000_000])))
    # After the old site moved: never asked for.
    fa.add_wayback(OLD.format(key="testoldkey"), "20200101000000", old_daily_calendar_page(
        "testoldkey", "Test Oldkey", run_of(date(2019, 5, 31), [1_000_000])))

    fa.add_wayback(REL.format(rl="rl001"), "20190301000000", release_daily_page("Test Saga", SAGA))
    fa.add_wayback(REL.format(rl="rl002"), "20251120000000", release_daily_page("Test Late", LATE[:6]))
    fa.add_wayback(REL.format(rl="rl004"), "20190101000000", "<html><body><p>Page not found</p></body></html>")
    return fa


def capture_after_the_run(fa: FakeArchive, fetcher: Fetcher) -> None:
    """rl002's release page as the weekend step found it mid-run (its CDX answer cached with only
    the mid-run capture), and the capture the archive made after the run ended."""
    fetcher.fetch(archives.wayback_cdx_url(REL.format(rl="rl002")), suffix=".json")
    fa.add_wayback(REL.format(rl="rl002"), "20260105000000", release_daily_page("Test Late", LATE))
    fa.requests.clear()


def fetcher_for(fa: FakeArchive) -> Fetcher:
    return Fetcher(httpx.Client(transport=httpx.MockTransport(fa)), min_interval=0, sleep=lambda s: None)


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(RELEASES).write_parquet(site / "releases.parquet")
    pl.DataFrame(SNAPS, schema={"release_id": pl.String, "weekend_end": pl.Date, "total_gross": pl.Int64}) \
        .write_parquet(site / "snapshots.parquet")
    fa = archive()
    return fa, fetcher_for(fa)


def releases_csv() -> dict[str, dict]:
    with (paths.data_build() / daily.RELEASES_CSV).open(newline="", encoding="utf-8") as fh:
        return {r["release_id"]: r for r in csv.DictReader(fh)}


def cdx_requests(fa: FakeArchive) -> list[dict]:
    return [parse_qs(urlsplit(u).query) for u in fa.requests if "/cdx/" in u]


def test_targets_are_the_2002_on_releases_of_1m_or_more_biggest_first(setup):
    site = paths.site_data()
    got = daily.targets(pl.read_parquet(site / "releases.parquet"), pl.read_parquet(site / "snapshots.parquet"))
    assert [(t.release_id, t.page, t.source_key) for t in got] == [
        ("legacy:testspider", "old_daily", "testspider"),
        ("bom:rl001", "release_page", "rl001"),
        ("legacy:testcal", "old_daily", "testcal"),
        ("bom:rl002", "release_page", "rl002"),
        ("legacy:testchart", "old_daily", "testchart"),
        ("bom:oldkey", "old_daily", "testoldkey"),
        ("legacy:testempty", "old_daily", "testempty"),
        ("legacy:testnone", "old_daily", "testnone"),
        ("bom:rl003", "release_page", "rl003"),
        ("bom:rl004", "release_page", "rl004"),
    ]
    assert (got[0].first_weekend, got[0].last_weekend, got[0].total_gross) == (
        date(2002, 5, 5), date(2002, 5, 12), 200_000_000)


def test_reads_each_releases_daily_run(setup, monkeypatch):
    fa, fetcher = setup
    capture_after_the_run(fa, fetcher)
    assert daily.run(fetcher, today=TODAY, log=lambda *a: None) == [paths.site_data() / daily.TABLE]

    table = pl.read_parquet(paths.site_data() / daily.TABLE)
    assert dict(table.schema) == daily.SCHEMA
    by = {rid: g.sort("day") for (rid,), g in table.group_by("release_id")}
    assert set(by) == {"legacy:testspider", "legacy:testchart", "legacy:testcal", "bom:rl001", "bom:rl002"}
    spider = by["legacy:testspider"]
    assert spider["gross"].to_list() == [d["gross"] for d in SPIDER]
    assert spider.row(0, named=True) | {"capture_url": None} == {
        "release_id": "legacy:testspider", "day": date(2002, 5, 3), "day_num": 1, "gross": 39_000_000,
        "theaters": 3_000, "to_date": 39_000_000, "rank": 1, "is_estimate": None, "label": None,
        "source": "old_daily", "capture_url": None}
    # The newest capture (2019, the calendar with links to each day's chart).
    assert spider["capture_url"][0] == "https://web.archive.org/web/20190815000000/" + OLD.format(key="testspider")
    assert by["legacy:testchart"]["day"].to_list() == [date(2003, 8, 29), date(2003, 8, 30), date(2003, 8, 31)]
    assert by["legacy:testchart"]["capture_url"][0].endswith("&view=chart")
    assert by["legacy:testcal"].height == 11  # the older capture: the newest is an outage page
    assert by["legacy:testcal"]["capture_url"][0].startswith("https://web.archive.org/web/20040601000000/")
    assert by["bom:rl001"]["source"].unique().to_list() == ["release_page"]
    assert by["bom:rl001"]["to_date"].to_list()[-1] == 160_000_000
    late = by["bom:rl002"]  # the capture found by asking again, after its run
    assert late.height == 24 and late["day"].max() == date(2025, 12, 7)
    assert late["capture_url"][0].startswith("https://web.archive.org/web/20260105000000/")

    rel = releases_csv()
    assert {k: r["status"] for k, r in rel.items()} == {
        "legacy:testspider": "ok", "bom:rl001": "ok", "legacy:testcal": "ok", "bom:rl002": "ok",
        "legacy:testchart": "ok", "bom:oldkey": "no_capture", "legacy:testempty": "no_data",
        "legacy:testnone": "no_capture", "bom:rl003": "no_capture", "bom:rl004": "no_page"}
    assert rel["legacy:testchart"]["complete"] == "true"
    assert (rel["legacy:testspider"]["days"], rel["legacy:testspider"]["last_to_date"]) == ("10", "201000000")
    assert "Down for maintenance" not in rel["legacy:testcal"]["notes"]
    assert "20040701000000: " in rel["legacy:testcal"]["notes"]

    # One CDX query for every film id starting with "t" (with the Daily-tab filters, up to when the
    # old site moved), one for each release page not already looked up by the weekend step, and one
    # more each for the two whose newest capture is from before their run ended. The sorted view,
    # the Summary tab, the capture from before the film opened, the old page captured after the
    # move and the mid-run capture are never read.
    cdx = cdx_requests(fa)
    old = [q for q in cdx if q["url"][0].endswith("*")]
    assert [q["url"][0] for q in old] == ["boxofficemojo.com/movies/?id=t*"]
    assert old[0]["filter"] == ["statuscode:200", *daily.OLD_DAILY_FILTERS] and old[0]["to"] == ["20191010"]
    rel_cdx = [q for q in cdx if not q["url"][0].endswith("*")]
    assert sorted((q["url"][0], q.get("from", [""])[0], q.get("to", [""])[0]) for q in rel_cdx) == [
        (REL.format(rl="rl001"), "", ""), (REL.format(rl="rl002"), "20251208", "202612"), (REL.format(rl="rl003"), "", ""),
        (REL.format(rl="rl003"), "20180305", "202612"), (REL.format(rl="rl004"), "", "")]
    pages = [u for u in fa.requests if "id_/" in u]
    assert not any("sort=" in u or "page=main" in u or "/20020101" in u or "testold" in u for u in pages)
    assert not any("20251120" in u for u in pages)

    report = json.loads((paths.data_build() / daily.REPORT).read_text(encoding="utf-8"))
    assert (report["releases"], report["read"], report["days"], report["incomplete"]) == (10, 5, 10 + 10 + 11 + 24 + 3, 0)
    assert report["statuses"] == {"ok": 5, "no_capture": 3, "no_data": 1, "no_page": 1}
    assert report["complete"] is True and report["stopped"] is None and report["first_unfetched"] is None
    assert (report["cdx_queries"], report["reasks"]) == (6, 2)
    assert report["by_year"]["2002"] == {"ok": 1}
    assert not any(r.startswith("daily") for r in fetch_status.unfinished())

    # Run again offline: everything comes from the cache, and the same table.
    monkeypatch.delenv("BOFFO_FETCH")
    before = len(fa.requests)
    daily.run(fetcher_for(fa), today=TODAY, log=lambda *a: None)
    assert len(fa.requests) == before
    assert pl.read_parquet(paths.site_data() / daily.TABLE).equals(table)


def test_a_page_listing_another_run_keeps_only_the_releases_own(setup, capsys):
    """Test Encore's original 2001 release charted again in Dec 2024 (a release from 2002 on, to the
    weekend charts): its release page lists the whole run from 2001. Test Reissue is a 2015 re-release
    whose old Daily tab lists only the original 1989 run."""
    fa, fetcher = setup
    site = paths.site_data()
    rels = RELEASES + [release("bom:rl005", "Test Encore", "rl005", "bom_weekend", "rl005"),
                       release("legacy:testreissue", "Test Reissue", "testreissue", "stat695")]
    snaps = (SNAPS + weekends("bom:rl005", date(2024, 12, 29), [268_000_000])
             + weekends("legacy:testreissue", date(2015, 10, 25), [1_100_000]))
    pl.DataFrame(rels).write_parquet(site / "releases.parquet")
    pl.DataFrame(snaps, schema={"release_id": pl.String, "weekend_end": pl.Date, "total_gross": pl.Int64}) \
        .write_parquet(site / "snapshots.parquet")
    first = run_of(date(2001, 5, 18), [40_000_000] + [1_000_000] * 199)  # to Dec 3 2001
    encore = run_of(date(2024, 12, 27), [200_000, 250_000, 230_000], start_total=first[-1]["to_date"])
    for i, d in enumerate(encore):
        d["num"] = 8_625 + i
    fa.add_wayback(REL.format(rl="rl005"), "20250201000000", release_daily_page("Test Encore", first + encore))
    fa.add_wayback(OLD.format(key="testreissue"), "20160101000000", old_daily_calendar_page(
        "testreissue", "Test Reissue", run_of(date(1989, 11, 22), [7_000_000, 6_000_000])))
    capture_after_the_run(fa, fetcher)
    daily.run(fetcher, today=TODAY, log=lambda *a: None)

    table = pl.read_parquet(site / daily.TABLE)
    got = table.filter(pl.col("release_id") == "bom:rl005").sort("day")
    assert got["day"].to_list() == [date(2024, 12, 27), date(2024, 12, 28), date(2024, 12, 29)]
    assert table.filter(pl.col("release_id") == "legacy:testreissue").height == 0
    assert table["day"].min() == date(2002, 5, 3)
    rel = releases_csv()
    assert (rel["bom:rl005"]["status"], rel["bom:rl005"]["complete"]) == ("ok", "true")
    assert "200 days of another run left out, 2001-05-18 to 2001-12-03" in rel["bom:rl005"]["notes"]
    assert rel["legacy:testreissue"]["status"] == "other_run"
    assert "only another run's days, 1989-11-22 to 1989-11-23" in rel["legacy:testreissue"]["notes"]

    report = json.loads((paths.data_build() / daily.REPORT).read_text(encoding="utf-8"))
    assert report["statuses"]["other_run"] == 1 and report["trimmed"] == 1
    text = "\n".join(str(i) for i in checks.check_daily_report())
    assert "{'no_capture': 3, 'no_data': 1, 'no_page': 1, 'other_run': 1}" in text
    assert ("1 releases' pages also list the days of another run of the film, left out (each release keeps the "
            "run that overlaps its weekend charts), e.g. Test Encore: 200 days from 2001-05-18 to 2001-12-03, "
            "kept from 2024-12-27") in text


def test_checks_flag_runs_that_start_early_and_days_under_two_releases(repo, capsys):
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    rows = [{"release_id": rid, "day": d, "day_num": n, "gross": 1_000_000, "theaters": 100,
             "to_date": n * 1_000_000, "rank": 1, "is_estimate": None, "label": None, "source": "release_page",
             "capture_url": None}
            for rid, d, n in [("bom:a", date(2016, 12, 16), 1), ("bom:a", date(2016, 12, 17), 2),
                              ("legacy:a", date(2016, 12, 16), 1), ("legacy:a", date(2016, 12, 17), 2)]]
    pl.DataFrame(rows, schema=daily.SCHEMA).write_parquet(site / "daily.parquet")
    pl.DataFrame({"release_id": ["bom:a", "legacy:a"], "title_id": ["tt0000001", "tt0000001"]}) \
        .write_parquet(site / "releases.parquet")
    pl.DataFrame({"release_id": ["bom:a", "legacy:a"], "weekend_end": [date(2017, 1, 8), date(2016, 12, 18)],
                  "weekend_gross": [None, None], "total_gross": [2_000_000, 2_000_000]},
                 schema={"release_id": pl.String, "weekend_end": pl.Date, "weekend_gross": pl.Int64,
                         "total_gross": pl.Int64}).write_parquet(site / "snapshots.parquet")
    text = "\n".join(str(i) for i in checks.check_daily())
    assert ("1 releases' daily runs start more than 14 days before their first weekend chart (another run's "
            "days?), e.g. bom:a from 2016-12-16, first weekend 2017-01-08") in text
    assert ("1 films have days under two releases or more (2 days: one run read twice?), "
            "e.g. tt0000001 2016-12-16: bom:a legacy:a") in text


def test_a_page_captured_mid_run_is_kept_and_flagged(setup):
    fa, fetcher = setup  # and never captured again
    daily.run(fetcher, today=TODAY, log=lambda *a: None)
    rel = releases_csv()["bom:rl002"]
    assert (rel["status"], rel["days"], rel["complete"], rel["last_day"]) == ("ok", "6", "false", "2025-11-19")
    assert "captured before the run ended" in rel["notes"]
    report = json.loads((paths.data_build() / daily.REPORT).read_text(encoding="utf-8"))
    assert report["incomplete"] == 1 and report["incomplete_examples"][0]["release_id"] == "bom:rl002"


def test_asking_again_waits_while_the_run_is_recent(setup):
    fa, fetcher = setup
    daily.run(fetcher, today=date(2025, 12, 10), log=lambda *a: None)  # two days after its last weekend
    rel_cdx = [q for q in cdx_requests(fa) if q["url"][0] == REL.format(rl="rl002")]
    assert len(rel_cdx) == 1 and "from" not in rel_cdx[0]
    assert releases_csv()["bom:rl002"]["complete"] == "false"


def test_out_of_time_leaves_the_rest_for_the_next_pass(setup):
    fa, fetcher = setup
    daily.run(fetcher, deadline=time.monotonic() - 1, today=TODAY, log=lambda *a: None)
    assert pl.read_parquet(paths.site_data() / daily.TABLE).height == 0
    report = json.loads((paths.data_build() / daily.REPORT).read_text(encoding="utf-8"))
    assert report["statuses"] == {"not_fetched": 10}
    assert report["complete"] is False and report["stopped"] == "time budget"
    assert report["first_unfetched"] == "legacy:testspider"
    assert fa.requests == []
    assert [r for r in fetch_status.unfinished() if r.startswith("daily")] == [
        "daily: 10 releases not read yet for daily grosses {'not_fetched': 10}, first legacy:testspider "
        "(time budget)"]


def test_a_busy_archive_is_retried_next_pass(setup):
    fa, fetcher = setup
    fa.fail.append("id%3Dt%2A")  # the CDX query for the old site's "t" films
    daily.run(fetcher, today=TODAY, log=lambda *a: None)
    statuses = {k: r["status"] for k, r in releases_csv().items()}
    assert statuses["legacy:testspider"] == "error" and statuses["bom:rl001"] == "ok"
    assert sum("id%3Dt%2A" in u for u in fa.requests) == MAX_ATTEMPTS  # once a run, not once a film
    report = json.loads((paths.data_build() / daily.REPORT).read_text(encoding="utf-8"))
    assert report["complete"] is False


def test_offline_with_nothing_cached_is_skipped(setup, monkeypatch):
    fa, _ = setup
    monkeypatch.delenv("BOFFO_FETCH")
    with pytest.raises(FetchDisabledError):
        daily.run(fetcher_for(fa), today=TODAY, log=lambda *a: None)
    assert not (paths.site_data() / daily.TABLE).exists()


def test_no_releases_table_means_nothing_to_do(repo):
    assert daily.run(fetcher_for(FakeArchive()), today=TODAY, log=lambda *a: None) == []


def test_checks_flag_releases_without_daily_figures(setup, capsys):
    fa, fetcher = setup
    daily.run(fetcher, today=date(2025, 12, 10), log=lambda *a: None)
    issues = checks.check_daily_report()
    text = "\n".join(str(i) for i in issues)
    assert all(i.severity == "warning" for i in issues)
    assert ("5 releases of 2002 on have no archived daily figures {'no_capture': 3, 'no_data': 1, 'no_page': 1}, "
            "so the daily charts leave them out, e.g. Test Oldkey (no_capture, $4,000,000)") in text
    assert "1 releases' daily runs stop before their last weekend" in text and "Test Late to 2025-11-19" in text
    assert "not read yet" not in text
    assert "daily: 5 of 10 releases of 2002 on read (40 days, 1 captured before their run ended)" in capsys.readouterr().out
