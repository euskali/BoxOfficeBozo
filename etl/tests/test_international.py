"""Overseas grosses, read from the old site's archived Foreign tabs and overseas weekend pages on a
fake Wayback Machine (no network). The pages are synthetic (``bom_html``); the films and figures are
invented."""

from __future__ import annotations

import csv
import json
import time
from datetime import date, timedelta

import httpx
import polars as pl
import pytest

from bom_html import old_intl_tab, old_intl_weekends
from fake_archive import FakeArchive
from boffo_etl import checks, fetch_status, htmltables, paths
from boffo_etl.fetch import MAX_ATTEMPTS, FetchDisabledError, Fetcher
from boffo_etl.sources import international as intl
from boffo_etl.sources.bom_pages import NotAChart

TAB = "http://www.boxofficemojo.com/movies/?page=intl&id={key}.htm"
WKND = "http://www.boxofficemojo.com/movies/?page=intl&country=00&id={key}.htm"

MARKETS = [
    {"code": "00", "dist": "-", "date": "12/16/09", "opening": "$41,300,000", "pct": "8.8%",
     "total": "$469,700,000", "as_of": "3/30/10"},
    {"code": "AR", "country": "Argentina", "dist": "WB", "date": "12/17/09", "opening": "$1,032,069",
     "pct": "18.8%", "total": "$5,480,477", "as_of": "Final"},
    {"code": "UK", "country": "United Kingdom", "dist": "Fox", "date": "1/1/10", "opening": "-", "pct": "-",
     "total": "$89,066,002", "as_of": "N/A"},
    {"code": "XX", "country": "Old Market", "dist": "-", "date": "1993", "opening": "n/a", "pct": "-",
     "total": "$1,000", "as_of": "9/8/13"},
]


def wk(text, yr, wk_, rank, gross, terr, to_date, week, **kw):
    return {"text": text, "yr": yr, "wk": wk_, "rank": rank, "gross": gross, "chg": "-", "terr": terr,
            "tchg": "-", "avg": "$1", "to_date": to_date, "week": week, **kw}


WEEKENDS = [
    wk("Dec. 18–20", 2009, 51, "1", "$164,545,565", "64", "$164,545,565", "1"),
    wk("Dec. 25–27", 2009, 52, "1", "$151,964,038", "107", "$410,864,537", "2"),
    wk("Jan. 1–3", 2010, 1, "1", "$136,300,000", "108", "$673,000,000", "3"),
    wk("Jan. 8–10", 2010, 2, "-", "$150,500,000", "110", "$660,000,000", "4"),  # goes down: flagged
    wk("Dec. 31–Jan. 2", 2010, 53, "273", "$5,924", "2", "$700,630,331", "55"),
]


# --- parsers ---------------------------------------------------------------------------------------

def test_reads_a_foreign_tabs_markets():
    got = intl.parse_tab(old_intl_tab("testspider", "Test Spider", MARKETS))
    assert [(m.country_code, m.country, m.distributor, m.release_date, m.opening, m.total, m.as_of, m.is_final)
            for m in got] == [
        ("00", "Foreign total", None, date(2009, 12, 16), 41_300_000, 469_700_000, date(2010, 3, 30), False),
        ("AR", "Argentina", "WB", date(2009, 12, 17), 1_032_069, 5_480_477, None, True),
        ("UK", "United Kingdom", "Fox", date(2010, 1, 1), None, 89_066_002, None, False),
        ("XX", "Old Market", None, None, None, 1_000, date(2013, 9, 8), False),
    ]
    with pytest.raises(NotAChart):
        intl.parse_tab("<html><body><p>Page not found</p></body></html>")


def test_reads_an_overseas_weekend_page():
    markets, weekends = intl.parse_weekend_page(old_intl_weekends("testspider", "Test Spider", MARKETS, WEEKENDS))
    assert [(m.country_code, m.distributor, m.opening, m.total) for m in markets][:2] == [
        ("00", None, None, 469_700_000), ("AR", None, None, 5_480_477)]
    assert [(w.start, w.end, w.week, w.rank, w.gross, w.territories, w.to_date) for w in weekends] == [
        (date(2009, 12, 18), date(2009, 12, 20), 1, 1, 164_545_565, 64, 164_545_565),
        (date(2009, 12, 25), date(2009, 12, 27), 2, 1, 151_964_038, 107, 410_864_537),
        (date(2010, 1, 1), date(2010, 1, 3), 3, 1, 136_300_000, 108, 673_000_000),
        (date(2010, 1, 8), date(2010, 1, 10), 4, None, 150_500_000, 110, 660_000_000),
        (date(2010, 12, 31), date(2011, 1, 2), 55, 273, 5_924, 2, 700_630_331),
    ]


def test_a_country_page_is_not_the_overseas_run():
    # One country's weekend page has the same layout, its dates linking that country's chart.
    page = htmltables.parse(old_intl_weekends("testspider", "Test Spider", MARKETS, WEEKENDS, chart="/intl/uk/"))
    assert intl.parse_weekends(page) == []


@pytest.mark.parametrize("text,href,expected", [
    ("Dec. 18–20", "/intl/weekend/?yr=2009&wk=51&p=new", (date(2009, 12, 18), date(2009, 12, 20))),
    ("Sept. 5–7", "/intl/weekend/?yr=2008&wk=36&p=new", (date(2008, 9, 5), date(2008, 9, 7))),
    ("Jan. 30–Feb. 1", "/intl/weekend/?yr=2009&wk=5&p=new", (date(2009, 1, 30), date(2009, 2, 1))),
    ("Dec. 31–Jan. 2", "/intl/weekend/?yr=2010&wk=53&p=new", (date(2010, 12, 31), date(2011, 1, 2))),
    ("Dec. 30–Jan. 1", "/intl/weekend/?yr=2012&wk=1&p=new", (date(2011, 12, 30), date(2012, 1, 1))),
    ("Dec. 18–20", "/intl/weekend/?p=new", None),
    ("Dec. 1–20", "/intl/weekend/?yr=2009&wk=49", None),
])
def test_weekend_dates(text, href, expected):
    assert intl.weekend_dates(text, href) == expected


@pytest.mark.parametrize("text,expected", [
    ("12/17/09", date(2009, 12, 17)), ("6/6/02", date(2002, 6, 6)), ("11/26/97", date(1997, 11, 26)),
    ("1/1/2010", date(2010, 1, 1)), ("1993", None), ("N/A", None), ("-", None), ("13/40/09", None),
])
def test_us_date(text, expected):
    assert intl.us_date(text) == expected


def test_page_keys():
    k = intl.page_key
    assert k("http://www.boxofficemojo.com:80/movies/?page=intl&id=TestSpider.htm") == ("testspider", None)
    assert k("http://www.boxofficemojo.com/movies/?id=testspider.htm&page=intl&p=.htm") == ("testspider", None)
    assert k("http://www.boxofficemojo.com/movies/?page=intl&country=00&id=testspider.htm") == ("testspider", "00")
    assert k("http://www.boxofficemojo.com/movies/?page=intl&country=UK&id=testspider.htm") is None
    assert k("http://www.boxofficemojo.com/movies/?page=intl&id=testspider.htm&sort=country") is None
    assert k("http://www.boxofficemojo.com/movies/?page=daily&id=testspider.htm") is None
    assert k("http://www.boxofficemojo.com/movies/?page=intl&id=.htm") is None


# --- the step --------------------------------------------------------------------------------------

def release(rid: str, title: str, key: str, source: str) -> dict:
    return {"release_id": rid, "title": title, "source_key": key, "source": source}


def weekends(rid: str, first: date, totals: list[int]) -> list[dict]:
    return [{"release_id": rid, "weekend_end": first + timedelta(weeks=i), "total_gross": t}
            for i, t in enumerate(totals)]


RELEASES = [
    release("legacy:testspider", "Test Spider", "TestSpider", "stat695"),  # both pages
    release("legacy:testtab", "Test Tab", "testtab", "stat695"),  # Foreign tab only
    release("legacy:testwk", "Test Weekends", "testwk", "stat695"),  # weekend page only
    release("legacy:testnone", "Test None", "testnone", "stat695"),  # never archived
    release("legacy:testbroken", "Test Broken", "testbroken", "stat695"),  # archived, unreadable
    release("legacy:testsmall", "Test Small", "testsmall", "stat695"),  # under $1M
    release("legacy:testspider2", "Test Spider", "testspider", "stat695"),  # same id, smaller: not read again
    release("bom:rl001", "Test Late", "rl001", "bom_weekend"),  # a 2018 film the worldwide step matched
    release("bom:rl002", "Test New", "rl002", "bom_weekend"),  # no legacy id
]
SNAPS = (weekends("legacy:testspider", date(2009, 12, 20), [77_000_000, 200_000_000])
         + weekends("legacy:testtab", date(2005, 3, 6), [30_000_000])
         + weekends("legacy:testwk", date(2008, 7, 20), [50_000_000])
         + weekends("legacy:testnone", date(2006, 3, 5), [2_000_000])
         + weekends("legacy:testbroken", date(2006, 3, 5), [1_500_000])
         + weekends("legacy:testsmall", date(2005, 3, 6), [500_000])
         + weekends("legacy:testspider2", date(2012, 3, 4), [10_000_000])
         + weekends("bom:rl001", date(2018, 2, 18), [100_000_000])
         + weekends("bom:rl002", date(2018, 3, 4), [60_000_000]))
WORLDWIDE = [
    {"chart": "year", "release_id": "bom:rl001", "mojo_key": "testlate"},
    {"chart": "year", "release_id": "bom:rl002", "mojo_key": "gr123456"},  # new site: not a legacy id
    {"chart": "lifetime", "release_id": None, "mojo_key": "tt0000001"},
]


def archive() -> FakeArchive:
    fa = FakeArchive()
    fa.add_wayback(TAB.format(key="TestSpider"), "20100101000000", old_intl_tab("TestSpider", "Test Spider", MARKETS[:2]))
    fa.add_wayback(TAB.format(key="testspider"), "20190401000000", old_intl_tab("testspider", "Test Spider", MARKETS))
    fa.add_wayback(WKND.format(key="testspider"), "20180522000000",
                   old_intl_weekends("testspider", "Test Spider", MARKETS, WEEKENDS))
    # Never read: a sorted view (the CDX filter drops it), one country's page, another tab, a
    # capture from before the film opened.
    fa.add_wayback(TAB.format(key="testspider") + "&sort=country", "20190501000000", "<html>sorted</html>")
    fa.add_wayback("http://www.boxofficemojo.com/movies/?page=intl&country=UK&id=testspider.htm", "20190502000000",
                   "<html>uk</html>")
    fa.add_wayback("http://www.boxofficemojo.com/movies/?page=daily&id=testspider.htm", "20190503000000",
                   "<html>daily</html>")
    fa.add_wayback(TAB.format(key="testtab"), "20040101000000", old_intl_tab("testtab", "Test Tab", MARKETS))
    # testtab: the newest capture is an outage page, the next one is read.
    fa.add_wayback(TAB.format(key="testtab"), "20070101000000", old_intl_tab("testtab", "Test Tab", MARKETS[:2]))
    fa.add_wayback(TAB.format(key="testtab"), "20080101000000", "<html><body>Down for maintenance</body></html>")
    fa.add_wayback(WKND.format(key="testwk"), "20120101000000",
                   old_intl_weekends("testwk", "Test Weekends", MARKETS[:2], WEEKENDS[:2]))
    fa.add_wayback(TAB.format(key="testbroken"), "20100101000000", "<html><body>Not found</body></html>")
    fa.add_wayback(TAB.format(key="testlate"), "20190301000000", old_intl_tab("testlate", "Test Late", MARKETS[:2]))
    # After the old site moved: never asked for.
    fa.add_wayback(TAB.format(key="testnone"), "20200101000000", old_intl_tab("testnone", "Test None", MARKETS))
    return fa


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
    pl.DataFrame(WORLDWIDE, schema={"chart": pl.String, "release_id": pl.String, "mojo_key": pl.String}) \
        .write_parquet(site / "worldwide.parquet")
    fa = archive()
    return fa, fetcher_for(fa)


def releases_csv() -> dict[str, dict]:
    with (paths.data_build() / intl.RELEASES_CSV).open(newline="", encoding="utf-8") as fh:
        return {r["release_id"]: r for r in csv.DictReader(fh)}


def report() -> dict:
    return json.loads((paths.data_build() / intl.REPORT).read_text(encoding="utf-8"))


def test_targets_are_the_releases_with_a_legacy_id_biggest_first(setup):
    site = paths.site_data()
    got = intl.targets(pl.read_parquet(site / "releases.parquet"), pl.read_parquet(site / "snapshots.parquet"),
                       pl.read_parquet(site / "worldwide.parquet"))
    assert [(t.release_id, t.legacy_id) for t in got] == [
        ("legacy:testspider", "testspider"), ("bom:rl001", "testlate"), ("legacy:testwk", "testwk"),
        ("legacy:testtab", "testtab"), ("legacy:testnone", "testnone"), ("legacy:testbroken", "testbroken"),
    ]
    assert (got[0].first_weekend, got[0].total_gross) == (date(2009, 12, 20), 200_000_000)


def test_reads_each_releases_markets_and_weekends(setup, monkeypatch):
    fa, fetcher = setup
    assert intl.run(fetcher, log=lambda *a: None) == [paths.site_data() / intl.MARKETS_TABLE,
                                                       paths.site_data() / intl.WEEKENDS_TABLE]
    markets = pl.read_parquet(paths.site_data() / intl.MARKETS_TABLE)
    weekends_ = pl.read_parquet(paths.site_data() / intl.WEEKENDS_TABLE)
    assert dict(markets.schema) == intl.MARKETS_SCHEMA and dict(weekends_.schema) == intl.WEEKENDS_SCHEMA

    by = {rid: g for (rid,), g in markets.group_by("release_id")}
    assert set(by) == {"legacy:testspider", "legacy:testtab", "legacy:testwk", "bom:rl001"}
    spider = by["legacy:testspider"]
    assert spider["country_code"].to_list() == ["00", "AR", "UK", "XX"]  # from the Foreign tab
    assert spider["page"].unique().to_list() == ["foreign_tab"]
    assert spider["capture_url"][0] == ("https://web.archive.org/web/20190401000000/"
                                        "http://www.boxofficemojo.com/movies/?page=intl&id=testspider.htm")
    assert by["legacy:testtab"]["country_code"].to_list() == ["00", "AR"]  # the capture before the outage page
    wk_only = by["legacy:testwk"]
    assert wk_only["page"].unique().to_list() == ["weekend_page"] and wk_only["distributor"].null_count() == 2

    run = weekends_.filter(pl.col("release_id") == "legacy:testspider").sort("weekend_start")
    assert run["to_date"].to_list() == [164_545_565, 410_864_537, 673_000_000, 660_000_000, 700_630_331]
    assert run.row(0, named=True) == {
        "release_id": "legacy:testspider", "weekend_start": date(2009, 12, 18), "weekend_end": date(2009, 12, 20),
        "week": 1, "rank": 1, "weekend_gross": 164_545_565, "territories": 64, "to_date": 164_545_565,
        "capture_url": "https://web.archive.org/web/20180522000000/"
                       "http://www.boxofficemojo.com/movies/?page=intl&country=00&id=testspider.htm"}
    assert weekends_.filter(pl.col("release_id") == "legacy:testwk").height == 2

    rows = releases_csv()
    assert {k: r["status"] for k, r in rows.items()} == {
        "legacy:testspider": "ok", "bom:rl001": "ok", "legacy:testwk": "ok", "legacy:testtab": "ok",
        "legacy:testnone": "no_capture", "legacy:testbroken": "no_page"}
    assert rows["legacy:testspider"]["foreign_total"] == "469700000"
    assert rows["legacy:testspider"]["last_to_date"] == "700630331"
    r = report()
    assert (r["releases"], r["read"], r["with_weekends"], r["complete"]) == (6, 4, 2, True)
    assert r["cdx_queries"] == 2  # the Foreign tabs and weekend pages of every film whose id starts with "t"
    assert not any(x.startswith("intl") for x in fetch_status.unfinished())

    # A second run reads everything from the cache, and offline too.
    fa.requests.clear()
    monkeypatch.delenv("BOFFO_FETCH")
    intl.run(fetcher_for(fa), log=lambda *a: None)
    assert fa.requests == []
    assert pl.read_parquet(paths.site_data() / intl.MARKETS_TABLE).equals(markets)


def test_out_of_time_leaves_the_rest_for_the_next_pass(setup):
    fa, fetcher = setup
    intl.run(fetcher, deadline=time.monotonic() - 1, log=lambda *a: None)
    assert pl.read_parquet(paths.site_data() / intl.MARKETS_TABLE).height == 0
    r = report()
    assert r["statuses"] == {"not_fetched": 6}
    assert r["complete"] is False and r["stopped"] == "time budget"
    assert fa.requests == []
    # A backfill, a batch a build: what's left doesn't ask for another pass.
    assert not any(x.startswith("intl") for x in fetch_status.unfinished())


def test_a_busy_archive_is_retried_next_pass(setup):
    fa, fetcher = setup
    fa.fail.append("country=00&id=testspider")  # the weekend page's capture
    intl.run(fetcher, log=lambda *a: None)
    statuses = {k: r["status"] for k, r in releases_csv().items()}
    assert statuses["legacy:testspider"] == "error" and statuses["legacy:testtab"] == "ok"
    assert report()["complete"] is False
    assert pl.read_parquet(paths.site_data() / intl.MARKETS_TABLE).filter(
        pl.col("release_id") == "legacy:testspider").height == 0  # nothing half-read is published
    assert sum("country=00&id=testspider" in u for u in fa.requests) == MAX_ATTEMPTS


def test_offline_with_nothing_cached_is_skipped(setup, monkeypatch):
    fa, _ = setup
    monkeypatch.delenv("BOFFO_FETCH")
    with pytest.raises(FetchDisabledError):
        intl.run(fetcher_for(fa), log=lambda *a: None)
    assert not (paths.site_data() / intl.MARKETS_TABLE).exists()


def test_no_releases_table_means_nothing_to_do(repo):
    assert intl.run(fetcher_for(FakeArchive()), log=lambda *a: None) == []


def test_checks_flag_overseas_totals_that_go_down(setup, capsys):
    fa, fetcher = setup
    intl.run(fetcher, log=lambda *a: None)
    issues = checks.check_intl()
    assert [i.severity for i in issues] == ["warning"]
    assert "1 release's overseas gross to date goes down" in issues[0].message
    assert "Test Spider" in issues[0].message and "2010-01-10" in issues[0].message
    issues = checks.check_intl_report()
    assert [i.severity for i in issues] == ["warning"]
    assert "1 release's archived Foreign tabs aren't readable" in issues[0].message
    assert "Test Broken (testbroken)" in issues[0].message
    assert "intl: 4 of 6 releases read" in capsys.readouterr().out


def test_the_time_budget_can_be_set(monkeypatch):
    monkeypatch.delenv(intl.MINUTES_FLAG, raising=False)
    assert intl.own_minutes() == intl.OWN_MINUTES
    monkeypatch.setenv(intl.MINUTES_FLAG, "240")
    assert intl.own_minutes() == 240
    for bad in ("", "0", "-5", "soon"):
        monkeypatch.setenv(intl.MINUTES_FLAG, bad)
        assert intl.own_minutes() == intl.OWN_MINUTES
