"""Final totals from archived Box Office Mojo pages (the finals step), against a fake Wayback Machine
(no network). The pages are synthetic (``bom_html``), shaped like the real ones; the films and figures
are invented."""

from __future__ import annotations

import json
import time
from datetime import date

import httpx
import polars as pl
import pytest

from bom_html import old_yearly_page, release_daily_page, release_grosses
from fake_archive import FakeArchive
from boffo_etl import archives, fetch_status, paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.sources import daily
from boffo_etl.sources import finals as fi

TODAY = date(2026, 12, 5)

ROWS_1992 = [
    {"rank": 1, "id": "testgenie", "title": "Test Genie", "gross": 217_000_000},
    {"rank": 2, "id": "TestBodyguard", "title": "The Test Bodyguard", "gross": 121_900_000, "studio": "WB"},
]
ROWS_1992_P2 = [{"rank": 101, "id": "testsmall", "title": "Test Small Picture", "gross": 1_250_000}]
ROWS_1990 = [{"rank": 1, "id": "testalone", "title": "Test Home Alone", "gross": 285_000_000}]
REDIRECT = "<html><head><title>Box Office Mojo</title></head><body><h1>Domestic Box Office For 1990</h1></body></html>"


def grosses_page(domestic: int, end: date | None) -> str:
    return release_daily_page("Test Return", [], grosses=release_grosses(domestic, 600_000, date(2022, 8, 12), end))


def weekend_parts(build) -> None:
    """The weekend step's releases and snapshots (2017 on): what tells the step which release pages to read."""
    rel = [("bom:rl100", "rl100", 2_016_990, date(2022, 9, 4)), ("bom:rl200", "rl200", 5_000_000, date(2023, 1, 8)),
           ("bom:rl300", "rl300", 400_000, date(2023, 3, 5))]  # under daily.MIN_GROSS: the daily step skips it
    pl.DataFrame([{"release_id": r, "source_key": k} for r, k, _, _ in rel]).write_parquet(
        build / "bom_weekend_releases.parquet")
    pl.DataFrame([{"release_id": r, "total_gross": t, "weekend_end": d} for r, _, t, d in rel]).write_parquet(
        build / "bom_weekend_snapshots.parquet")


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    build = paths.data_build()
    build.mkdir(parents=True, exist_ok=True)
    weekend_parts(build)
    fake = FakeArchive()
    fake.add_wayback(fi.yearly_url(1992, 1), "20190921000000", old_yearly_page(1992, ROWS_1992, pages=2))
    fake.add_wayback(fi.yearly_url(1992, 1), "20171001000000", old_yearly_page(1992, ROWS_1992[:1], pages=2))
    fake.add_wayback(fi.yearly_url(1992, 1), "20200301000000", REDIRECT)  # after the old site moved: not asked for
    fake.add_wayback(fi.yearly_url(1992, 2), "20180401000000", old_yearly_page(1992, ROWS_1992_P2, page=2, pages=2))
    # 1990's newest capture before the move is already the redirect: the next newest is read.
    fake.add_wayback(fi.yearly_url(1990, 1), "20191009000000", REDIRECT)
    fake.add_wayback(fi.yearly_url(1990, 1), "20190924000000", old_yearly_page(1990, ROWS_1990, close=True))
    # The E.T.-like 2022 run: captured mid-run, then after Box Office Mojo closed it.
    rl100 = daily.RELEASE_URL.format(rl="rl100")
    fake.add_wayback(rl100, "20220817000000", grosses_page(1_200_000, None))
    fake.add_wayback(rl100, "20250912000000", grosses_page(2_234_590, date(2022, 9, 1)))
    fake.add_wayback(daily.RELEASE_URL.format(rl="rl200"), "20230301000000", grosses_page(5_100_000, None))
    fetcher = Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)
    return fake, fetcher


def cache_as_daily_does(fetcher: Fetcher, rl: str) -> None:
    """The daily step's reads of a release page: the weekend step's CDX answer and the newest capture."""
    caps = archives.parse_wayback_cdx(fetcher.fetch(archives.wayback_cdx_url(daily.RELEASE_URL.format(rl=rl)),
                                                    suffix=".json").read_bytes())
    newest = max(caps, key=lambda c: c.timestamp)
    fetcher.fetch(archives.wayback_raw_url(newest), suffix=".html")


# --- parsers -----------------------------------------------------------------------------------------

def test_parse_yearly_reads_each_film_s_total_and_the_page_count():
    page = fi.parse_yearly(old_yearly_page(1992, ROWS_1992, pages=4), 1992)
    assert page == {"pages": 4, "rows": [
        {"key": "testgenie", "title": "Test Genie", "gross": 217_000_000, "studio": "Uni.", "open": "6/11"},
        {"key": "TestBodyguard", "title": "The Test Bodyguard", "gross": 121_900_000, "studio": "WB", "open": "6/11"}]}
    # A later page, with a Close column (2010's chart has one): the same rows. (Only the first page's
    # count is used: a later one doesn't link to itself.) An Open that isn't a day reads as none.
    assert fi.parse_yearly(old_yearly_page(2010, [{**ROWS_1992_P2[0], "open": "7/11"}, {
        "rank": 102, "id": "testnodate", "title": "Test No Date", "gross": 5_000, "open": "-"}],
        page=3, pages=3, close=True), 2010)["rows"] == [
        {"key": "testsmall", "title": "Test Small Picture", "gross": 1_250_000, "studio": "Uni.", "open": "7/11"},
        {"key": "testnodate", "title": "Test No Date", "gross": 5_000, "studio": "Uni.", "open": None}]
    assert fi.open_date("7/11", 1997) == date(1997, 7, 11)
    assert fi.open_date("2/30", 1997) is None and fi.open_date(None, 1997) is None
    assert fi.page_count(old_yearly_page(2010, ROWS_1992_P2, pages=6), 2010) == 6
    assert fi.page_count(old_yearly_page(2010, ROWS_1992_P2), 2010) == 1


def test_parse_yearly_refuses_another_page():
    with pytest.raises(fi.NotAPage, match="1990 domestic"):
        fi.parse_yearly(REDIRECT, 1990)
    with pytest.raises(fi.NotAPage):  # the right chart for another year
        fi.parse_yearly(old_yearly_page(1991, ROWS_1990), 1990)


def test_parse_release_gross_reads_the_domestic_box_and_the_run_s_dates():
    assert fi.parse_release_gross(grosses_page(2_234_590, date(2022, 9, 1))) == (
        2_234_590, date(2022, 8, 12), date(2022, 9, 1))
    assert fi.parse_release_gross(grosses_page(1_200_000, None)) == (1_200_000, date(2022, 8, 12), None)
    no_domestic = release_daily_page("Abroad", [], grosses=release_grosses(None, 600_000, date(2022, 8, 12), None))
    with pytest.raises(fi.NotAPage):  # the International figure isn't the Domestic one
        fi.parse_release_gross(no_domestic)
    with pytest.raises(fi.NotAPage):
        fi.parse_release_gross(release_daily_page("Bare", []))


# --- the step ----------------------------------------------------------------------------------------

def test_run_reads_every_page_of_the_yearly_charts_and_the_release_pages_daily_cached(setup):
    fake, fetcher = setup
    cache_as_daily_does(fetcher, "rl100")  # rl200 isn't read by the daily step yet
    fi.run(fetcher, today=TODAY, log=lambda *a: None)
    table = pl.read_parquet(paths.data_build() / fi.TABLE)
    rows = {r["source_key"]: r for r in table.to_dicts()}
    assert set(rows) == {"testgenie", "TestBodyguard", "testsmall", "testalone", "rl100"}
    assert (rows["testgenie"]["final_gross"], rows["testgenie"]["captured"], rows["testgenie"]["chart_page"]) == (
        217_000_000, date(2019, 9, 21), 1)
    assert rows["testgenie"]["capture_url"] == ("https://web.archive.org/web/20190921000000/"
                                                "http://www.boxofficemojo.com/yearly/chart/?yr=1992&p=.htm")
    assert (rows["testsmall"]["chart_year"], rows["testsmall"]["chart_page"]) == (1992, 2)
    assert rows["testalone"]["captured"] == date(2019, 9, 24)
    assert (rows["rl100"]["page"], rows["rl100"]["final_gross"], rows["rl100"]["run_end"], rows["rl100"]["captured"]) \
        == ("release_page", 2_234_590, date(2022, 9, 1), date(2025, 9, 12))
    report = json.loads((paths.data_build() / fi.REPORT).read_text())
    assert report["complete"] and report["release_pages"] == 2 and report["release_pages_read"] == 1
    status = {p["page"]: p["status"] for p in report["pages"]}
    assert (status["1992 p1"], status["1992 p2"], status["1990 p1"], status["1985 p1"]) == (
        "ok", "ok", "ok", "no_capture")
    assert "1992 p3" not in status
    # The release pages are only read from the cache; nothing after the old site moved is asked for.
    assert not any("rl200" in u and "/web/" in u for u in fake.requests)
    assert all("to=20191010" in u for u in fake.requests if "/cdx/" in u and "yearly" in u)

    # Old captures never change: a second run fetches nothing.
    before = len(fake.requests)
    fi.run(fetcher, today=TODAY, log=lambda *a: None)
    assert len(fake.requests) == before


def test_out_of_time_leaves_the_rest_for_the_next_pass(setup):
    fake, fetcher = setup
    fi.run(fetcher, today=TODAY, deadline=time.monotonic() - 1, log=lambda *a: None)
    report = json.loads((paths.data_build() / fi.REPORT).read_text())
    assert not report["complete"] and report["stopped"] == "time budget" and report["first_unfetched"] == "1980 p1"
    assert not fake.requests
    assert any(r.startswith(f"finals: {len(report['pages'])} yearly chart pages not read yet for final totals, "
                            "first 1980 p1 (time budget)") for r in fetch_status.unfinished())


def test_without_releases_nothing_is_read(setup):
    fake, fetcher = setup
    for part in paths.data_build().glob("*_releases.parquet"):
        part.unlink()
    assert fi.run(fetcher, today=TODAY, log=lambda *a: None) == []
    assert not fake.requests and not (paths.data_build() / fi.REPORT).exists()


def test_offline_with_nothing_cached_is_skipped(setup, monkeypatch):
    _, fetcher = setup
    monkeypatch.delenv("BOFFO_FETCH")
    with pytest.raises(FetchDisabledError):
        fi.run(fetcher, today=TODAY, log=lambda *a: None)


# --- applying ----------------------------------------------------------------------------------------

CHART_URL = "https://web.archive.org/web/20190921000000/http://www.boxofficemojo.com/yearly/chart/?yr=1992&p=.htm"


def chart_row(key: str, gross: int, *, captured: date = date(2019, 9, 21), page: int = 1) -> dict:
    return {"source_key": key, "page": fi.YEARLY, "title": key, "final_gross": gross, "run_end": None,
            "captured": captured, "capture_url": CHART_URL, "chart_year": 1992, "chart_page": page}


def page_row(key: str, gross: int, captured: date, end: date | None) -> dict:
    return {"source_key": key, "page": fi.RELEASE_PAGE, "title": None, "final_gross": gross, "run_end": end,
            "captured": captured, "capture_url": f"https://web.archive.org/web/{captured:%Y%m%d}000000/x",
            "chart_year": None, "chart_page": None}


def test_apply_takes_a_figure_only_past_the_charts_and_after_the_run():
    releases = pl.DataFrame([
        # release_id, source_key, title, cited final total
        ("legacy:testgenie", "testgenie", "Test Genie", None),
        ("legacy:testpage2", "testpage2", "Test Page Two", None),
        ("legacy:testsame", "testsame", "Test Same", None),
        ("legacy:testbelow", "testbelow", "Test Below", None),
        ("legacy:testcited", "testcited", "Test Cited", 9_000),
        ("legacy:dup", "dup", "Dup", None), ("bom:dup", "dup", "Dup", None),
        ("legacy:testnochart", "testnochart", "Test No Chart", None),
        ("bom:rl100", "rl100", "Test Return", None),
        ("bom:rl200", "rl200", "Test Running", None),
    ], schema={"release_id": pl.String, "source_key": pl.String, "title": pl.String, "final_gross": pl.Int64},
        orient="row").with_columns(pl.when(pl.col("final_gross").is_not_null()).then(pl.lit("cited"))
                                   .otherwise(None).cast(pl.String).alias("final_source"))
    charted = pl.DataFrame([
        ("legacy:testgenie", 198_505_184, date(1993, 4, 11)), ("legacy:testpage2", 1_000, date(1992, 10, 4)),
        ("legacy:testsame", 5_000, date(1992, 10, 4)), ("legacy:testbelow", 5_000, date(1992, 10, 4)),
        ("legacy:testcited", 8_000, date(1992, 10, 4)), ("legacy:dup", 1, date(1992, 10, 4)),
        ("bom:dup", 1, date(2020, 1, 5)), ("legacy:testnochart", None, date(1992, 10, 4)),
        ("bom:rl100", 2_016_990, date(2022, 9, 4)), ("bom:rl200", 5_000_000, date(2023, 1, 8)),
    ], schema={"release_id": pl.String, "gross": pl.Int64, "last": pl.Date}, orient="row")
    built = pl.DataFrame([
        chart_row("TestGenie", 217_350_219), chart_row("testpage2", 1_250, page=2), chart_row("testsame", 5_000),
        chart_row("testbelow", 4_950), chart_row("testcited", 9_500), chart_row("dup", 2),
        chart_row("testnochart", 7), chart_row("testnotours", 3),
        # Closed on 1 Sep 2022: a capture eight days on has the final total, under RUN_OVER after the last chart.
        page_row("rl100", 2_234_590, date(2022, 9, 9), date(2022, 9, 1)),
        # Still running when captured, seven weeks after its last chart: not a final total yet.
        page_row("rl200", 5_100_000, date(2023, 3, 1), None),
    ], schema=fi.SCHEMA)
    out, report = fi.apply(releases, built, charted)
    got = {r["release_id"]: (r["final_gross"], r["final_source"]) for r in out.to_dicts()}
    assert got["legacy:testgenie"] == (217_350_219, "Box Office Mojo, 1992 domestic grosses (yearly chart), Wayback "
                                                    f"Machine capture of 21 Sep 2019 ({CHART_URL})")
    assert got["legacy:testpage2"][1].startswith("Box Office Mojo, 1992 domestic grosses (yearly chart, page 2), ")
    assert got["bom:rl100"] == (2_234_590, "Box Office Mojo, release page rl100, Wayback Machine capture of 9 Sep 2022 "
                                           "(https://web.archive.org/web/20220909000000/x)")
    assert got["legacy:testcited"] == (9_000, "cited")
    for rid in ("legacy:testsame", "legacy:testbelow", "legacy:dup", "bom:dup", "legacy:testnochart", "bom:rl200"):
        assert got[rid] == (None, None), rid
    assert {k: v for k, v in report.items() if k != "below_examples"} == {
        "read": 10, "applied": 3, "uncharted": 0, "same": 1, "below": 1, "mid_run": 1, "cited": 1, "ambiguous": 1,
        "no_charted_total": 1, "no_release": 1, "over_charted": 18_845_035 + 250 + 217_600}
    assert [(b["release_id"], b["final"], b["charted"]) for b in report["below_examples"]] == [
        ("legacy:testbelow", 4_950, 5_000)]


def test_apply_without_the_step_changes_nothing():
    releases = pl.DataFrame({"release_id": ["legacy:x"], "source_key": ["x"], "title": ["X"],
                             "final_gross": [None], "final_source": [None]},
                            schema={"release_id": pl.String, "source_key": pl.String, "title": pl.String,
                                    "final_gross": pl.Int64, "final_source": pl.String})
    charted = pl.DataFrame({"release_id": ["legacy:x"], "gross": [5], "last": [date(1990, 1, 7)]})
    out, report = fi.apply(releases, None, charted)
    assert out.equals(releases) and report == {"read": 0}


def test_apply_finds_a_legacy_id_read_another_way():
    """The yearly chart links Elizabeth (1998) as ``elizabeth`` plus a no-break space; stat695data
    keeps it URL-escaped, ``elizabeth%A0``."""
    releases = pl.DataFrame({"release_id": ["legacy:testqueen%A0"], "source_key": ["testqueen%A0"],
                             "title": ["Test Queen"], "final_gross": [None], "final_source": [None]},
                            schema={"release_id": pl.String, "source_key": pl.String, "title": pl.String,
                                    "final_gross": pl.Int64, "final_source": pl.String})
    charted = pl.DataFrame({"release_id": ["legacy:testqueen%A0"], "gross": [29_000_000], "last": [date(1999, 3, 7)]})
    built = pl.DataFrame([chart_row("testqueen\xa0", 30_082_699)], schema=fi.SCHEMA)
    out, report = fi.apply(releases, built, charted)
    assert out["final_gross"].to_list() == [30_082_699] and report["applied"] == 1


def chart_film(key: str, title: str, gross: int, opened: date | None, year: int = 1997, studio: str = "Mira.") -> dict:
    return {**chart_row(key, gross), "title": title, "chart_year": year, "distributor": studio, "open_date": opened}


REL_SCHEMA = {"release_id": pl.String, "title_id": pl.String, "label": pl.String, "release_date": pl.Date,
              "source_key": pl.String, "source": pl.String, "title": pl.String, "distributor": pl.String,
              "genres": pl.String, "mpaa": pl.String, "first_weekend": pl.Date, "last_weekend": pl.Date,
              "weekends": pl.Int32, "is_rerelease": pl.Boolean, "rerelease_reason": pl.String,
              "parent_release_id": pl.String, "group_source": pl.String}


def test_films_on_no_weekend_chart_become_releases_with_the_chart_s_total():
    """Shall We Dance? (1997) is on the 1997 yearly chart at $9,499,091 and on none of the weekend
    charts: Box Office Mojo had no weekend figures for it."""
    ours = pl.DataFrame({"release_id": ["legacy:testqueen%A0"], "source_key": ["testqueen%A0"]})
    built = pl.DataFrame([
        chart_film("testdance97", "Test Dance?", 9_499_091, date(1997, 7, 11)),
        chart_film("testqueen\xa0", "Test Queen", 30_082_699, date(1998, 11, 6), 1998),  # ours already
        chart_film("testwindow83", "Test Window (Re-issue) (1983)", 9_084_420, date(1983, 10, 7), 1983, "Uni."),
        chart_film("testold", "Test Old", 7_000, date(1981, 3, 1), 1981),  # closed before our charts begin
        chart_film("testnodate", "Test No Date", 5_000, None),
    ], schema=fi.SCHEMA)
    out, report = fi.uncharted_releases(built, ours, REL_SCHEMA, opens={})
    assert report == {"added": 2, "cited_open_date": 0, "before_1982": 1, "no_open_date": 1,
                      "no_open_date_examples": ["1997 testnodate 'Test No Date'"]}
    got = {r["release_id"]: r for r in out.to_dicts()}
    dance, window = got["yearly_chart:testdance97"], got["yearly_chart:testwindow83"]
    assert (dance["title_id"], dance["title"], dance["release_date"], dance["distributor"], dance["source"],
            dance["first_weekend"], dance["weekends"], dance["is_rerelease"]) == (
        "bb_yearly_testdance97", "Test Dance?", date(1997, 7, 11), "Mira.", fi.UNCHARTED, None, 0, False)
    assert (window["is_rerelease"], window["label"], window["rerelease_reason"]) == (True, "1983 Re-issue", "title_keyword")

    # apply gives it the chart's figure, with nothing charted to compare.
    rels = out.with_columns(pl.lit(None, dtype=pl.Int64).alias("final_gross"),
                            pl.lit(None, dtype=pl.String).alias("final_source"))
    charted = pl.DataFrame(schema={"release_id": pl.String, "gross": pl.Int64, "last": pl.Date})
    applied, rep = fi.apply(rels, built, charted, opens={})
    assert dict(zip(applied["release_id"], applied["final_gross"])) == {
        "yearly_chart:testdance97": 9_499_091, "yearly_chart:testwindow83": 9_084_420}
    assert rep["uncharted"] == 2 and rep["over_charted"] == 0
    assert fi.uncharted_releases(None, ours, REL_SCHEMA)[1] == {"added": 0}


def test_a_cited_opening_day_dates_a_film_whose_chart_row_gives_none():
    """Withnail and I's row on the 1987 yearly chart has no Open, and its film page says only "1987":
    a cited row of uncharted_open_dates.csv gives the day, and its citation joins final_source."""
    ours = pl.DataFrame({"release_id": ["legacy:testother"], "source_key": ["testother"]})
    built = pl.DataFrame([chart_film("testnail", "Test Nail", 1_544_889, None, 1987),
                          chart_film("testnodate", "Test No Date", 5_000, None)], schema=fi.SCHEMA)
    opens = {"testnail": {"source_key": "testnail", "open_date": date(1987, 6, 19),
                          "source": "Test Catalog, Test Nail", "source_url": "https://example.org/testnail"}}
    out, report = fi.uncharted_releases(built, ours, REL_SCHEMA, opens=opens)
    assert (report["added"], report["cited_open_date"], report["no_open_date"]) == (1, 1, 1)
    assert out.select("release_id", "release_date").rows() == [("yearly_chart:testnail", date(1987, 6, 19))]
    rels = out.with_columns(pl.lit(None, dtype=pl.Int64).alias("final_gross"),
                            pl.lit(None, dtype=pl.String).alias("final_source"))
    charted = pl.DataFrame(schema={"release_id": pl.String, "gross": pl.Int64, "last": pl.Date})
    applied, _ = fi.apply(rels, built, charted, opens=opens)
    source = applied["final_source"][0]
    assert source.startswith("Box Office Mojo, 1987 domestic grosses (yearly chart)")
    assert source.endswith("; opening day 19 Jun 1987: Test Catalog, Test Nail (https://example.org/testnail)")


def test_open_dates_reads_the_manual_csv(tmp_path):
    (tmp_path / fi.OPEN_DATES).write_text(
        "source_key,title,open_date,source,source_url,notes\n"
        "TestNail,Test Nail,1987-06-19,Test Catalog,https://example.org/testnail,\n", encoding="utf-8")
    got = fi.open_dates(tmp_path)
    assert list(got) == ["testnail"] and got["testnail"]["open_date"] == date(1987, 6, 19)
