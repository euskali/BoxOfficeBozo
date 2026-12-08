"""stat695data's missing theater counts, read from its weekend charts on a fake Wayback Machine (no
network). The pages are synthetic (``bom_html``); the films and figures are invented."""

from __future__ import annotations

import json
import re
import time
from datetime import date

import httpx
import polars as pl
import pytest

from bom_html import old_weekend_page
from fake_archive import FakeArchive
from boffo_etl import checks, fetch_status, paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.sources import stat695
from boffo_etl.sources import theaters as th
from boffo_etl.sources.bom_pages import ChartRow

PLAIN = "http://www.boxofficemojo.com:80/weekend/chart/?yr={y}&wknd={w:02d}&p=.htm"
VIEW = "http://www.boxofficemojo.com/weekend/chart/?view=&yr={y}&wknd={w:02d}&p=.htm"
HOLIDAY = "http://www.boxofficemojo.com/weekend/chart/?view=&yr={y}&wknd={w:02d}{x}&p=.htm"


def snap(day: str, key: str, rank: int, gross: int, theaters: int | None, total: int | None = None) -> dict:
    return {"weekend_end": date.fromisoformat(day), "release_id": f"legacy:{key}", "title_id": f"bb_{key}",
            "rank": rank, "weekend_gross": gross, "theaters": theaters, "total_gross": total or gross, "weeks": 1,
            "source": "stat695", "capture_url": None, "is_estimate": False}


SNAPS = [
    # 1985-05-26, chart 1985-21: a count to fill, one to check, one the chart lists with none, one it disagrees on.
    snap("1985-05-26", "testbig", 1, 10_000_000, None),
    snap("1985-05-26", "testmid", 2, 900_000, 812),
    snap("1985-05-26", "testsmall", 3, 5_000, None),
    snap("1985-05-26", "testoff", 4, 300_000, 400),
    # 1985-06-02, chart 1985-22: a film the chart keys by another id (matched by gross and title), and
    # one only the second capture lists.
    snap("1985-06-02", "testbig", 1, 6_000_000, None, 16_000_000),
    snap("1985-06-02", "testrenamed", 2, 2_345_678, None, 5_000_000),
    snap("1985-06-02", "testlate", 3, 1_500_000, None),
    # 1985-06-09, chart 1985-23: every count there already, so nothing is read.
    snap("1985-06-09", "testmid", 1, 700_000, 820),
    # 1985-06-16, chart 1985-24: never archived.
    snap("1985-06-16", "testbig", 1, 3_000_000, None),
    # 1985-12-31, a Tuesday, 1985-52: likewise, with the five-day chart week 52b.
    snap("1985-12-31", "testnewyear", 1, 8_000_000, None),
    # 1986-05-26, a Monday (a four-day holiday chart), 1986-21: only the view= form was archived.
    snap("1986-05-26", "testholiday", 1, 12_000_000, None),
    # 1987-05-25, a Monday, 1987-21: the week's own URL has a three-day chart with no films on it,
    # and the four-day chart is week 21a.
    snap("1987-05-25", "testmemorial", 1, 9_000_000, None),
    # 2005-03-06, 2005-10: a capture the next day (Sunday estimates) and one after the actuals.
    snap("2005-03-06", "testnew05", 1, 20_000_000, None),
    # 2005-03-13, 2005-11: a film no capture lists.
    snap("2005-03-13", "testnew05", 1, 11_000_000, None, 31_000_000),
    snap("2005-03-13", "testghost", 2, 2_000_000, None),
    # 2005-03-20, 2005-12: archived, but not a chart.
    snap("2005-03-20", "testnew05", 1, 7_000_000, None, 38_000_000),
]
CHARTS = [(1985, 21, "1985-05-26"), (1985, 22, "1985-06-02"), (1985, 23, "1985-06-09"), (1985, 24, "1985-06-16"),
          (1985, 52, "1985-12-31"), (1986, 21, "1986-05-26"), (1987, 21, "1987-05-25"), (2005, 10, "2005-03-06"),
          (2005, 11, "2005-03-13"), (2005, 12, "2005-03-20")]
TITLES = {"testbig": "Test Big", "testmid": "Test Mid", "testsmall": "Test Small", "testoff": "Test Off",
          "testrenamed": "Test Renamed", "testlate": "Test Late", "testholiday": "Test Holiday",
          "testmemorial": "Test Memorial", "testnewyear": "Test New Year", "testnew05": "Test New",
          "testghost": "Test Ghost"}


def row(rank: int, legacy: str, gross: int, theaters: int | None, title: str | None = None) -> dict:
    return {"rank": rank, "legacy": legacy, "title": title or TITLES.get(legacy, legacy), "gross": gross,
            "total": gross, "theaters": theaters, "weeks": 1}


def write_parts(build_dir) -> None:
    pl.DataFrame(SNAPS, schema=stat695.SNAPSHOT_SCHEMA).write_parquet(build_dir / "stat695_snapshots.parquet")
    pl.DataFrame([{"release_id": f"legacy:{k}", "title": t, "source_key": k, "source": "stat695"}
                  for k, t in TITLES.items()]).write_parquet(build_dir / "stat695_releases.parquet")
    pl.DataFrame([{"chart_year": y, "chart_week": w, "weekend_end": date.fromisoformat(d), "rows": 1}
                  for y, w, d in CHARTS], schema=stat695.CHARTS_SCHEMA).write_parquet(build_dir / "stat695_charts.parquet")


def archive() -> FakeArchive:
    fa = FakeArchive()
    fa.add_wayback(PLAIN.format(y=1985, w=21), "20160101000000", old_weekend_page("June 7-9, 1985", [
        row(1, "testbig", 9_000_000, 1_999)]))  # another weekend: skipped
    fa.add_wayback(PLAIN.format(y=1985, w=21), "20120101000000", old_weekend_page("May 24-26, 1985", [
        row(1, "testbig", 10_000_000, 1_532), row(2, "testmid", 900_000, 812), row(3, "testsmall", 5_000, None),
        row(4, "testoff", 300_000, 401)]))
    fa.add_wayback(PLAIN.format(y=1985, w=22), "20180101000000", old_weekend_page("May 31-June 2, 1985", [
        row(1, "testbig", 6_000_000, 1_601), row(2, "testrenamed85", 2_345_678, 1_100, "Test Renamed")]))
    fa.add_wayback(PLAIN.format(y=1985, w=22), "20040101000000", old_weekend_page("May 31-June 2, 1985", [
        row(1, "testbig", 6_000_000, 1_601), row(3, "testlate", 1_500_000, 1_050)]))
    fa.add_wayback(PLAIN.format(y=1985, w=23), "20150101000000", old_weekend_page("June 7-9, 1985", [
        row(1, "testmid", 700_000, 820)]))
    fa.add_wayback(VIEW.format(y=1986, w=21), "20170301000000", old_weekend_page("May 23-26, 1986", [
        row(1, "testholiday", 12_000_000, 2_222)]))
    fa.add_wayback(PLAIN.format(y=1987, w=21), "20050101000000", old_weekend_page("May 22-24, 1987", []))
    fa.add_wayback(HOLIDAY.format(y=1987, w=21, x="a"), "20160101000000", old_weekend_page("May 22-25, 1987", [
        row(1, "testmemorial", 9_000_000, 2_468)]))
    fa.add_wayback(PLAIN.format(y=1985, w=52), "20050101000000", old_weekend_page("December 27-29, 1985", []))
    fa.add_wayback(HOLIDAY.format(y=1985, w=52, x="b"), "20160101000000",
                   old_weekend_page("December 27-31, 1985", [row(1, "testnewyear", 8_000_000, 2_345)]))
    fa.add_wayback(PLAIN.format(y=2005, w=10), "20050307000000", old_weekend_page("March 4-6, 2005", [
        row(1, "testnew05", 19_000_000, 3_000)], estimates=True))
    fa.add_wayback(PLAIN.format(y=2005, w=10), "20050320000000", old_weekend_page("March 4-6, 2005", [
        row(1, "testnew05", 20_000_000, 3_012)]))
    fa.add_wayback(PLAIN.format(y=2005, w=11), "20150101000000", old_weekend_page("March 11-13, 2005", [
        row(1, "testnew05", 11_000_000, 3_100)]))
    fa.add_wayback(PLAIN.format(y=2005, w=12), "20150101000000",
                   "<html><head><title>Box Office Mojo</title></head><body>Down for maintenance</body></html>")
    # Not the chart: a sorted view of it is another URL, and the new site the old URL redirected to.
    fa.add_wayback("http://www.boxofficemojo.com/weekend/chart/?yr=1985&wknd=24&p=.htm&sort=gross",
                   "20150101000000", old_weekend_page("June 14-16, 1985", [row(1, "testbig", 3_000_000, 999)]))
    fa.add_wayback(PLAIN.format(y=1985, w=24), "20200101000000", old_weekend_page("June 14-16, 1985", [
        row(1, "testbig", 3_000_000, 999)]))
    return fa


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    write_parts(build_dir)
    fa = archive()
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fa)), min_interval=0, sleep=lambda s: None)
    return fa, fetcher


def weekends_csv() -> dict[str, dict]:
    import csv
    with (paths.data_build() / th.WEEKENDS).open(newline="", encoding="utf-8") as fh:
        return {r["weekend_end"]: r for r in csv.DictReader(fh)}


def test_fills_missing_counts_from_the_archived_charts(setup):
    fa, fetcher = setup
    th.run(fetcher, log=lambda *a: None)
    fills = {(str(f["weekend_end"]), f["release_id"]): f for f in
             pl.read_parquet(paths.data_build() / th.FILLS).iter_rows(named=True)}
    got = {k: (f["theaters"], f["match"]) for k, f in fills.items()}
    assert got == {
        ("1985-05-26", "legacy:testbig"): (1_532, "id"),
        ("1985-05-26", "legacy:testsmall"): (None, "id"),  # the chart lists it with no count
        ("1985-06-02", "legacy:testbig"): (1_601, "id"),
        ("1985-06-02", "legacy:testrenamed"): (1_100, "tier 0"),
        ("1985-06-02", "legacy:testlate"): (1_050, "id"),  # from the older capture
        ("1986-05-26", "legacy:testholiday"): (2_222, "id"),
        ("1985-12-31", "legacy:testnewyear"): (2_345, "id"),  # from the week's "b" chart
        ("1987-05-25", "legacy:testmemorial"): (2_468, "id"),  # from the week's "a" chart
        ("2005-03-06", "legacy:testnew05"): (3_012, "id"),  # the actuals, not the estimates
        ("2005-03-13", "legacy:testnew05"): (3_100, "id"),
    }
    assert fills[("1985-05-26", "legacy:testbig")]["capture_url"] == (
        "https://web.archive.org/web/20120101000000/" + PLAIN.format(y=1985, w=21))
    assert fills[("1985-06-02", "legacy:testlate")]["capture_url"].startswith("https://web.archive.org/web/20040101")
    assert fills[("1986-05-26", "legacy:testholiday")]["capture_url"] == (
        "https://web.archive.org/web/20170301000000/" + VIEW.format(y=1986, w=21))
    assert fills[("1987-05-25", "legacy:testmemorial")]["capture_url"] == (
        "https://web.archive.org/web/20160101000000/" + HOLIDAY.format(y=1987, w=21, x="a"))
    assert fills[("1985-12-31", "legacy:testnewyear")]["capture_url"] == (
        "https://web.archive.org/web/20160101000000/" + HOLIDAY.format(y=1985, w=52, x="b"))

    weekends = weekends_csv()
    assert {d: w["status"] for d, w in weekends.items()} == {
        "1985-05-26": "complete", "1985-06-02": "complete", "1985-06-09": "nothing_missing",
        "1985-06-16": "no_capture", "1985-12-31": "complete", "1986-05-26": "complete", "1987-05-25": "complete",
        "2005-03-06": "complete", "2005-03-13": "partial", "2005-03-20": "no_page"}
    assert (weekends["1985-05-26"]["charts"], weekends["1985-05-26"]["missing"], weekends["1985-05-26"]["filled"],
            weekends["1985-05-26"]["none_on_chart"]) == ("1985-21", "2", "1", "1")
    assert "chart covers 1985-06-07 to 1985-06-09" in weekends["1985-05-26"]["notes"]
    assert weekends["1985-06-02"]["captures_read"] == "2"
    assert "20050101000000: chart lists no films" in weekends["1987-05-25"]["notes"]
    assert weekends["1987-05-25"]["captures_read"] == "1"
    assert weekends["2005-03-13"]["unmatched"] == "1"

    # One CDX query per URL form, week and decade, and only for weekends with a count missing; the
    # view= form only where the plain one didn't finish, and the "a" week only for a weekend running
    # past Sunday that neither finished. Sunday estimates and the chart's sorted views and later
    # redirects are never read.
    cdx = [u for u in fa.requests if "/cdx/" in u]
    assert len(cdx) == 15 and len(set(cdx)) == 15
    assert not any("wknd%3D23" in u for u in cdx)
    assert sum("view%3D" in u for u in cdx) == 8  # 1985-24, 1985-52, 1986-21, 2005-11, 2005-12, 21a, 52a, 52b
    holiday = sorted(re.search(r"wknd%3D(\d\d[ab])", u)[1] for u in cdx if re.search(r"wknd%3D\d\d[ab]", u))
    assert holiday == ["21a", "52a", "52b"]  # the view= form, and "b" only after "a" didn't finish the weekend
    assert all("view%3D" in u for u in cdx if re.search(r"wknd%3D\d\d[ab]", u))
    pages = [u for u in fa.requests if "id_/" in u]
    assert not any("20050307" in u or "sort=" in u or "/20200101" in u for u in pages)

    report = json.loads((paths.data_build() / th.REPORT).read_text(encoding="utf-8"))
    assert (report["rows_missing"], report["filled"], report["none_on_chart"], report["unsettled"]) == (13, 9, 1, 3)
    assert report["complete"] is True and report["stopped"] is None
    assert report["matches"] == {"id": 9, "tier 0": 1}
    assert (report["stat695_checked"], report["disagreements"]) == (2, 1)
    assert report["disagreement_examples"][0]["release_id"] == "legacy:testoff"
    assert report["fills_under_1000"] == 0 and report["gross_differs"] == 0
    assert [(g["weekend_end"], g["status"]) for g in report["gaps"]] == [
        ("1985-06-16", "no_capture"), ("2005-03-13", "partial"), ("2005-03-20", "no_page")]
    assert report["gaps"][1]["unsettled_rows"][0]["title"] == "Test Ghost"
    assert not any(r.startswith("theaters") for r in fetch_status.unfinished())

    # Run again offline: everything comes from the cache, with nothing fetched.
    before = len(fa.requests)
    th.run(Fetcher(httpx.Client(transport=httpx.MockTransport(fa)), min_interval=0, sleep=lambda s: None),
           log=lambda *a: None)
    assert len(fa.requests) == before
    assert pl.read_parquet(paths.data_build() / th.FILLS).height == 10


def test_out_of_time_leaves_the_rest_for_the_next_pass(setup):
    fa, fetcher = setup
    th.run(fetcher, deadline=time.monotonic() - 1, log=lambda *a: None)
    assert fa.requests == []
    report = json.loads((paths.data_build() / th.REPORT).read_text(encoding="utf-8"))
    assert report["statuses"] == {"not_fetched": 9, "nothing_missing": 1}
    assert report["complete"] is False and report["stopped"] == "time budget"
    assert report["first_unfetched"] == "1985-05-26"
    assert pl.read_parquet(paths.data_build() / th.FILLS).height == 0
    assert [r for r in fetch_status.unfinished() if r.startswith("theaters")] == [
        "theaters: 9 weekend charts not read yet for theater counts, first 1985-05-26 (time budget)"]
    # The next pass, with time, reads them all.
    th.run(fetcher, log=lambda *a: None)
    report = json.loads((paths.data_build() / th.REPORT).read_text(encoding="utf-8"))
    assert report["complete"] is True and report["filled"] == 9


def test_a_busy_archive_is_tried_again_next_pass(setup):
    fa, fetcher = setup
    fa.fail.append("/cdx/")
    th.run(fetcher, log=lambda *a: None)
    report = json.loads((paths.data_build() / th.REPORT).read_text(encoding="utf-8"))
    assert report["statuses"] == {"error": 9, "nothing_missing": 1} and report["complete"] is False


def test_offline_with_nothing_cached_is_skipped(setup, monkeypatch):
    monkeypatch.delenv("BOFFO_FETCH")
    _, fetcher = setup
    with pytest.raises(FetchDisabledError):
        th.run(fetcher, log=lambda *a: None)


def test_match_rows_by_id_then_gross_and_title():
    stat = [{"release_id": "legacy:Alpha", "title": "Alpha", "weekend_gross": 100, "total_gross": 100, "rank": 1},
            {"release_id": "legacy:beta", "title": "Beta Story", "weekend_gross": 5_000_000, "total_gross": 9_000_000,
             "rank": 2},
            {"release_id": "legacy:gamma", "title": "Gamma", "weekend_gross": 7, "total_gross": 7, "rank": 3}]
    def chart_row(rank, title, key, gross, theaters, total):
        return ChartRow(rank=rank, title=title, label=None, key=key, weekend_gross=gross, theaters=theaters,
                        total_gross=total, weeks=1, distributor=None, is_new=None, is_estimate=None)

    chart = [chart_row(1, "Alpha", "alpha", 100, 1_200, 100),
             chart_row(2, "The Beta Story", "betastory", 5_000_000, 2_000, 9_000_000),
             chart_row(None, "Delta", "delta", 7, 3, 8)]  # same weekend gross as Gamma, nothing else
    got = {k: (r.key, how) for k, (r, how) in th.match_rows(stat, chart).items()}
    assert got == {"legacy:Alpha": ("alpha", "id"), "legacy:beta": ("betastory", "tier 0")}


def test_parse_label_takes_only_the_chart_itself():
    assert th.parse_label(PLAIN.format(y=1997, w=51), {"p", "wknd", "yr"}) == (1997, 51)
    assert th.parse_label(VIEW.format(y=1997, w=1), {"p", "view", "wknd", "yr"}) == (1997, 1)
    assert th.parse_label(VIEW.format(y=1997, w=1), {"p", "wknd", "yr"}) is None
    assert th.parse_label("http://www.boxofficemojo.com/weekend/chart/?view=main&yr=1997&wknd=51&p=.htm",
                          {"p", "view", "wknd", "yr"}) is None
    assert th.parse_label("http://www.boxofficemojo.com/weekend/chart/?yr=1997&wknd=x&p=.htm",
                          {"p", "wknd", "yr"}) is None
    # A holiday's own chart, week "NNa" or "NNb": only the forms that ask for that letter take it.
    assert th.parse_label(HOLIDAY.format(y=1983, w=26, x="a"), {"p", "view", "wknd", "yr"}) is None
    assert th.parse_label(HOLIDAY.format(y=1983, w=26, x="a"), {"p", "view", "wknd", "yr"}, "a") == (1983, 26)
    assert th.parse_label(HOLIDAY.format(y=1984, w=51, x="b"), {"p", "view", "wknd", "yr"}, "b") == (1984, 51)
    assert th.parse_label(HOLIDAY.format(y=1984, w=51, x="b"), {"p", "view", "wknd", "yr"}, "a") is None
    assert th.parse_label(VIEW.format(y=1983, w=26), {"p", "view", "wknd", "yr"}, "a") is None


def test_apply_fills_stat695_rows_only():
    snaps = pl.DataFrame([
        {**snap("1985-05-26", "testbig", 1, 10_000_000, None)},
        {**snap("1985-05-26", "testsmall", 3, 5_000, None)},
        {**snap("1985-05-26", "testmid", 2, 900_000, 812)},
        {**snap("1985-05-26", "testghost", 4, 2_000, None)},
        {**snap("2019-07-07", "rlwide", 1, 9_000_000, None), "release_id": "bom:rlwide", "source": "wayback"},
    ], schema=stat695.SNAPSHOT_SCHEMA)
    fills = pl.DataFrame([
        {"weekend_end": date(1985, 5, 26), "release_id": "legacy:testbig", "theaters": 1_532, "capture_url": "u1",
         "match": "id", "chart_weekend_gross": 10_000_000},
        {"weekend_end": date(1985, 5, 26), "release_id": "legacy:testsmall", "theaters": None, "capture_url": "u1",
         "match": "id", "chart_weekend_gross": 5_000},
        {"weekend_end": date(1985, 5, 26), "release_id": "legacy:testmid", "theaters": 999, "capture_url": "u1",
         "match": "id", "chart_weekend_gross": 900_000},
    ], schema=th.FILL_SCHEMA)
    out = th.apply(snaps, fills)
    assert out.columns == [*stat695.SNAPSHOT_SCHEMA, "theaters_capture_url"]
    assert [(r["release_id"], r["theaters"], r["theaters_capture_url"]) for r in out.iter_rows(named=True)] == [
        ("legacy:testbig", 1_532, "u1"), ("legacy:testsmall", None, "u1"), ("legacy:testmid", 812, None),
        ("legacy:testghost", None, None), ("bom:rlwide", None, None)]
    bare = th.apply(snaps, None)
    assert bare["theaters_capture_url"].null_count() == 5 and bare["theaters"].to_list() == snaps["theaters"].to_list()


def test_checks_flag_weekends_left_without_counts(setup, capsys):
    _, fetcher = setup
    th.run(fetcher, log=lambda *a: None)
    issues = checks.check_theaters_report()
    text = "\n".join(str(i) for i in issues)
    assert all(i.severity == "warning" for i in issues)
    assert "3 weekends of 1982-2016 still lack theater counts" in text
    assert "2005-03-13 partial (1 unsettled: Test Ghost)" in text
    assert "1 of stat695data's own theater counts differ" in text and "legacy:testoff 1985-05-26: 400 vs 401" in text
    assert "9 of 13 missing theater counts filled" in capsys.readouterr().out
