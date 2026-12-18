"""M5: CPI dollars, admissions and title_cume, on small synthetic tables."""

from __future__ import annotations

import json
from datetime import date, timedelta

import polars as pl
import pytest

from boffo_etl import cume
from boffo_etl.fetch import FetchDisabledError

D = date


def snaps(rows: list[tuple]) -> pl.DataFrame:
    """(release_id, title_id, weekend_end, total_gross, weekend_gross, weeks)."""
    return pl.DataFrame(rows, schema={"release_id": pl.String, "title_id": pl.String, "weekend_end": pl.Date,
                                      "total_gross": pl.Int64, "weekend_gross": pl.Int64, "weeks": pl.Int32},
                        orient="row")


def titles(rows: list[tuple] = ()) -> pl.DataFrame:
    """(title_id, year, pre1982_baseline_gross, baseline_is_rental)."""
    return pl.DataFrame(list(rows), schema={"title_id": pl.String, "year": pl.Int32,
                                            "pre1982_baseline_gross": pl.Float64, "baseline_is_rental": pl.Boolean},
                        orient="row")


def releases(s: pl.DataFrame) -> pl.DataFrame:
    return s.select("release_id", pl.col("title_id").alias("title")).unique()


def cpi(values: dict[date, float], interpolated: set[date] = frozenset()) -> pl.DataFrame:
    return pl.DataFrame({"month": list(values), "cpi": list(values.values()),
                         "is_interpolated": [m in interpolated for m in values]}, schema=cume.cpi_source.SCHEMA)


def tickets(prices: dict[int, float]) -> list[dict]:
    return [{"year": y, "avg_price_usd": p, "source": "Test source", "source_url": ""} for y, p in prices.items()]


def flat_cpi(first: date, last: date, v: float = 100.0) -> dict[date, float]:
    out, m = {}, first
    while m <= last:
        out[m] = v
        m = D(m.year + m.month // 12, m.month % 12 + 1, 1)
    return out


def built(s, t=None, c=None, p=None):
    t = titles() if t is None else t
    c = flat_cpi(D(1913, 1, 1), D(2026, 10, 1)) if c is None else c
    p = {y: 10.0 for y in range(1948, 2027)} if p is None else p
    return cume.build(s, releases(s), t, cpi(c), tickets(p))


def rows(b, title_id: str) -> list[tuple]:
    return b.cume.filter(pl.col("title_id") == title_id).select(
        "as_of", "cume_nominal", "cume_cpi", "cume_admissions").rows()


def release_rows(b, release_id: str) -> list[tuple]:
    return b.releases.filter(pl.col("release_id") == release_id).select(
        "as_of", "cume_nominal", "cume_cpi", "cume_admissions").rows()


def test_delta_deflation_three_weekends_by_hand():
    """The M5 accept example. One release over three weekends that cross a month and a year:

    weekend      total      delta    CPI    ticket   delta in 1982-84 $          admissions
    1990-12-23   1,000,000  1,000,000  125.0  $4.00   1,000,000 x 100/125 = 800,000   250,000
    1990-12-30   1,800,000    800,000  125.0  $4.00     800,000 x 100/125 = 640,000   200,000
    1991-01-06   2,100,000    300,000  128.0  $5.00     300,000 x 100/128 = 234,375    60,000

    so cume_cpi = 800,000, 1,440,000, 1,674,375 and cume_admissions = 250,000, 450,000, 510,000.
    """
    s = snaps([("r1", "tt1", D(1990, 12, 23), 1_000_000, 1_000_000, 1),
               ("r1", "tt1", D(1990, 12, 30), 1_800_000, 800_000, 2),
               ("r1", "tt1", D(1991, 1, 6), 2_100_000, 300_000, 3)])
    b = built(s, c={D(1990, 12, 1): 125.0, D(1991, 1, 1): 128.0}, p={1990: 4.0, 1991: 5.0})
    assert rows(b, "tt1") == [(D(1990, 12, 23), 1_000_000, 800_000.0, 250_000.0),
                              (D(1990, 12, 30), 1_800_000, 1_440_000.0, 450_000.0),
                              (D(1991, 1, 6), 2_100_000, 1_674_375.0, 510_000.0)]
    assert b.cume["baseline"].to_list() == [False] * 3


def test_releases_of_a_title_add_up_and_unchanged_weekends_are_dropped():
    s = snaps([("orig", "tt1", D(1990, 6, 3), 100, 100, 1), ("orig", "tt1", D(1990, 6, 10), 150, 50, 2),
               ("orig", "tt1", D(1990, 6, 17), 150, 0, 3),  # no change
               ("rr", "tt1", D(1997, 6, 1), 30, 30, 1), ("rr", "tt1", D(1997, 6, 8), 40, 10, 2),
               ("other", "tt2", D(1990, 6, 10), 7, 7, 1)])
    b = built(s)
    assert [r[:2] for r in rows(b, "tt1")] == [(D(1990, 6, 3), 100), (D(1990, 6, 10), 150),
                                               (D(1997, 6, 1), 180), (D(1997, 6, 8), 190)]
    assert rows(b, "tt2") == [(D(1990, 6, 10), 7, 7.0, 0.7)]
    assert b.report["final_nominal"] == b.report["release_last_totals"] == 197
    # Release by release, for the studio totals: the same money, each release on its own.
    assert [r[:2] for r in release_rows(b, "orig")] == [(D(1990, 6, 3), 100), (D(1990, 6, 10), 150)]
    assert release_rows(b, "rr") == [(D(1997, 6, 1), 30, 30.0, 3.0), (D(1997, 6, 8), 40, 40.0, 4.0)]
    assert b.releases.schema == pl.Schema(cume.RELEASE_CUME_SCHEMA)
    assert (b.report["releases"], b.report["release_final_nominal"]) == (3, 197)


def test_a_total_that_goes_down_is_kept_as_charted():
    s = snaps([("r", "tt1", D(2023, 5, 21), 4_000, 4_000, 1), ("r", "tt1", D(2023, 5, 28), 28, 28, 2),
               ("r", "tt1", D(2023, 6, 4), 4_100, 72, 3)])
    b = built(s)
    assert [r[1] for r in rows(b, "tt1")] == [4_000, 28, 4_100]
    assert b.report["negative_deltas"] == 1


def test_a_late_run_counts_only_what_earlier_releases_dont_hold():
    """Box Office Mojo lists a late run under the original release with the lifetime total."""
    s = snaps([("first", "tt1", D(1985, 7, 7), 150, 150, 1), ("first", "tt1", D(1985, 7, 14), 200, 50, 2),
               # opened 1985-07-07 by its weeks counter; 230 to date, 5 of it this weekend
               ("late", "tt1", D(2024, 12, 29), 230, 5, 2061)])
    b = built(s)
    assert [r[:2] for r in rows(b, "tt1")] == [(D(1985, 7, 7), 150 + 25), (D(1985, 7, 14), 225), (D(2024, 12, 29), 230)]
    o = b.report["overlaps"][0]
    assert (o["release_id"], o["kind"], o["opened"], o["covered"], o["excess"]) == \
        ("late", "late_run", "1985-07-07", 200, 25)
    r = b.report
    assert r["final_nominal"] == r["release_last_totals"] + r["baseline_total"] - r["covered"] == 230
    # The late run's release counts only what it earned on its own chart: its earlier money
    # belongs to no release (another distributor may have earned it).
    assert [x[:2] for x in release_rows(b, "late")] == [(D(2024, 12, 29), 5)]
    assert r["release_final_nominal"] == 200 + 5


def test_a_late_run_alone_counts_its_whole_total_from_its_opening():
    s = snaps([("imax", "tt9", D(1999, 1, 3), 11_000, 40, 78)])
    opened = D(1999, 1, 3) - timedelta(weeks=77)
    b = built(s, c={**flat_cpi(D(1997, 1, 1), D(1999, 12, 1)), opened.replace(day=1): 50.0})
    assert rows(b, "tt9") == [(opened, 10_960, 21_920.0, 1_096.0), (D(1999, 1, 3), 11_000, 21_960.0, 1_100.0)]


def test_older_money_of_a_late_run_is_dated_1982_and_priced_at_its_opening():
    s = snaps([("jaws", "tt1", D(2024, 12, 29), 260_000, 700, 2585)])
    opened = D(2024, 12, 29) - timedelta(weeks=2584)
    assert opened.year == 1975
    b = built(s, c={**flat_cpi(D(1982, 1, 1), D(2026, 10, 1)), opened.replace(day=1): 50.0}, p={1975: 2.0, 2024: 10.0})
    assert rows(b, "tt1") == [(D(1982, 1, 1), 259_300, 518_600.0, 129_650.0),
                              (D(2024, 12, 29), 260_000, 519_300.0, 129_720.0)]


def dated(s: pl.DataFrame, release_dates: dict[str, date]) -> pl.DataFrame:
    return releases(s).with_columns(
        pl.col("release_id").replace_strict(release_dates, default=None, return_dtype=pl.Date).alias("release_date"))


# Psycho on the 2024-12-29 chart: dated 1960-06-16, no weeks counter, its 1960 $32M plus that weekend.
PSYCHO = [("psycho", "tt1", D(2024, 12, 29), 32_181_230, 181_230, None)]


def test_a_run_dated_long_before_its_first_chart_is_a_late_run_without_a_weeks_counter():
    s = snaps(PSYCHO)
    c = {**flat_cpi(D(1982, 1, 1), D(2026, 10, 1)), D(1960, 6, 1): 50.0}
    b = cume.build(s, dated(s, {"psycho": D(1960, 6, 16)}), titles(), cpi(c), tickets({1960: 1.0, 2024: 10.0}))
    assert rows(b, "tt1") == [(D(1982, 1, 1), 32_000_000, 64_000_000.0, 32_000_000.0),
                              (D(2024, 12, 29), 32_181_230, 64_181_230.0, 32_018_123.0)]
    o = b.report["overlaps"][0]
    assert (o["kind"], o["opened"], o["covered"], o["excess"]) == ("late_run", "1960-06-16", 0, 32_000_000)


def test_a_baseline_covers_a_dated_late_runs_earlier_money():
    s = snaps(PSYCHO)
    t = titles([("tt1", 1960, 32_000_000.0, False)])
    b = cume.build(s, dated(s, {"psycho": D(1960, 6, 16)}), t, cpi(flat_cpi(D(1913, 1, 1), D(2026, 10, 1))),
                   tickets({1960: 1.0, 2024: 10.0}))
    assert [r[:2] for r in rows(b, "tt1")] == [(D(1982, 1, 1), 32_000_000), (D(2024, 12, 29), 32_181_230)]
    o = b.report["overlaps"][0]
    assert (o["kind"], o["covered"], o["excess"]) == ("late_run", 32_000_000, 0)
    assert b.report["final_nominal"] == 32_181_230


def test_a_release_date_within_a_year_of_the_first_chart_changes_nothing():
    s = snaps([("r", "tt1", D(2019, 3, 10), 900, 300, None)])  # charted from its second weekend
    b = cume.build(s, dated(s, {"r": D(2019, 3, 1)}), titles(), cpi(flat_cpi(D(1913, 1, 1), D(2026, 10, 1))),
                   tickets({2019: 10.0}))
    assert [r[:2] for r in rows(b, "tt1")] == [(D(2019, 3, 10), 900)]
    assert b.report["overlaps"] == []


def finals(s: pl.DataFrame, final_gross: dict[str, int]) -> pl.DataFrame:
    return releases(s).with_columns(
        pl.col("release_id").replace_strict(final_gross, default=None, return_dtype=pl.Int64).alias("final_gross"))


def test_a_cited_final_total_counts_on_the_weekend_after_the_last_chart():
    """E.T.'s 1982 run charts to June 1983; Box Office Mojo's final total for it is higher."""
    s = snaps([("et", "tt1", D(1983, 5, 29), 900, 100, 51), ("et", "tt1", D(1983, 6, 5), 1_000, 100, 52),
               ("et85", "tt1", D(1985, 7, 21), 300, 300, 1)])
    c = {**flat_cpi(D(1982, 1, 1), D(1986, 12, 1)), D(1983, 6, 1): 50.0}
    b = cume.build(s, finals(s, {"et": 1_060, "et85": 400}), titles(), cpi(c),
                   tickets({1983: 10.0, 1984: 10.0, 1985: 20.0}))
    # 60 more for the first run on 12 Jun 1983, priced at June 1983 (CPI 50, $10 tickets); the
    # re-issue's 100 more on 28 Jul 1985.
    assert rows(b, "tt1") == [(D(1983, 5, 29), 900, 900.0, 90.0), (D(1983, 6, 5), 1_000, 1_100.0, 100.0),
                              (D(1983, 6, 12), 1_060, 1_220.0, 106.0), (D(1985, 7, 21), 1_360, 1_520.0, 121.0),
                              (D(1985, 7, 28), 1_460, 1_620.0, 126.0)]
    assert [r[:2] for r in release_rows(b, "et")] == [(D(1983, 5, 29), 900), (D(1983, 6, 5), 1_000),
                                                      (D(1983, 6, 12), 1_060)]
    r = b.report
    assert [(a["release_id"], a["added"], a["added_on"]) for a in r["after_chart"]] == \
        [("et", 60, "1983-06-12"), ("et85", 100, "1985-07-28")]
    assert r["after_chart_total"] == 160
    assert r["final_nominal"] == r["release_last_totals"] + r["baseline_total"] - r["covered"] + 160 == 1_460
    assert r["release_final_nominal"] == 1_460


def test_a_final_total_the_charts_already_reach_adds_nothing_and_is_reported():
    s = snaps([("r", "tt1", D(1990, 6, 3), 500, 500, 1), ("q", "tt2", D(1990, 6, 3), 700, 700, 1)])
    b = cume.build(s, finals(s, {"r": 500, "q": 650}), titles(), cpi(flat_cpi(D(1913, 1, 1), D(2026, 10, 1))),
                   tickets({1990: 4.0}))
    assert [r[:2] for r in rows(b, "tt1")] == [(D(1990, 6, 3), 500)]
    assert [r[:2] for r in rows(b, "tt2")] == [(D(1990, 6, 3), 700)]
    assert [(a["release_id"], a["problem"]) for a in b.report["after_chart"]] == \
        [("q", "its last charted total is $50 more"), ("r", "its last charted total is the same")]
    assert b.report["after_chart_total"] == 0


def test_a_late_run_after_a_topped_up_release_doesnt_count_that_money_twice():
    """A later release that starts at the lifetime total repeats the first run's final total."""
    s = snaps([("first", "tt1", D(1985, 7, 14), 200, 50, 2),
               ("late", "tt1", D(2024, 12, 29), 260, 5, 2061)])  # opened 1985-07-07: 255 before it
    b = cume.build(s, finals(s, {"first": 240}), titles(), cpi(flat_cpi(D(1913, 1, 1), D(2026, 10, 1))),
                   tickets({y: 10.0 for y in range(1948, 2027)}))
    o = b.report["overlaps"][0]
    assert (o["release_id"], o["covered"], o["excess"]) == ("late", 240, 15)
    assert [r[:2] for r in rows(b, "tt1")] == [(D(1985, 7, 7), 15), (D(1985, 7, 14), 215), (D(1985, 7, 21), 255),
                                               (D(2024, 12, 29), 260)]


def test_a_baseline_is_priced_at_its_release_year():
    t = titles([("tt0076759", 1977, 1_000_000.0, False)])
    c = {**flat_cpi(D(1982, 1, 1), D(2026, 10, 1)), **{D(1977, m, 1): 60.0 + m for m in range(1, 13)}}  # 1977 avg 66.5
    b = built(snaps([]), t, c, {1977: 2.5, 1982: 3.0})
    assert rows(b, "tt0076759") == [(D(1982, 1, 1), 1_000_000, round(1_000_000 * 100 / 66.5, 2), 400_000.0)]
    assert b.cume["baseline"].to_list() == [True]
    assert b.report["baselines"] == 1 and b.report["baseline_total"] == 1_000_000


def estimate(title_id: str, admissions: int, on: date) -> dict:
    return {"title": title_id, "title_id": title_id, "admissions": admissions, "as_of": on, "source": "Test source"}


# Ticket prices 1948 $0.40, 1958 $0.60 (so 1951 $0.46, 1952 $0.48), 1968 $1.00, 1998 $5.00 (carried on).
REISSUE_PRICES = {1948: 0.40, 1958: 0.60, 1968: 1.00, 1998: 5.00}


def test_a_published_estimate_prices_a_baseline_by_its_tickets():
    """A 1939 film with $940,000 before 1982 and a 1998 re-issue that charted $500,000 ($5.00 a
    ticket: 100,000 admissions), estimated at 2,100,000 lifetime admissions on 2018-12-22:

    baseline admissions = 2,100,000 - 100,000 = 2,000,000, so $0.47 a ticket. The first year from
    1939 whose ticket price reaches $0.47 is 1952 ($0.48), so the baseline is deflated by 1952's
    CPI (26.5): 940,000 x 100 / 26.5. A 2019 re-release, after the estimate, adds on top.
    """
    c = {**flat_cpi(D(1913, 1, 1), D(2026, 10, 1)), **{D(1952, m, 1): 26.5 for m in range(1, 13)}}
    s = snaps([("r98", "tt1", D(1998, 6, 28), 500_000, 500_000, 1),
               ("r19", "tt1", D(2019, 3, 3), 100_000, 100_000, 1)])
    t = titles([("tt1", 1939, 940_000.0, False)])
    b = cume.build(s, releases(s), t, cpi(c), tickets(REISSUE_PRICES), [estimate("tt1", 2_100_000, D(2018, 12, 22))])
    assert rows(b, "tt1") == [(D(1982, 1, 1), 940_000, round(940_000 * 100 / 26.5, 2), 2_000_000.0),
                              (D(1998, 6, 28), 1_440_000, round(940_000 * 100 / 26.5 + 500_000, 2), 2_100_000.0),
                              (D(2019, 3, 3), 1_540_000, round(940_000 * 100 / 26.5 + 600_000, 2), 2_120_000.0)]
    [e] = b.report["admissions_estimates"]
    assert (e["charted_admissions"], e["baseline_admissions"], e["gross_per_admission"], e["cpi_year"]) == (
        100_000, 2_000_000, 0.47, 1952)
    assert "problem" not in e


def test_an_estimate_above_every_pre_1982_price_uses_1981():
    t = titles([("tt1", 1939, 10_000_000.0, False)])
    b = cume.build(snaps([]), releases(snaps([])), t, cpi(flat_cpi(D(1913, 1, 1), D(2026, 10, 1))),
                   tickets(REISSUE_PRICES), [estimate("tt1", 1_000_000, D(2018, 12, 22))])
    assert b.report["admissions_estimates"][0]["cpi_year"] == 1981  # $10 a ticket: more than any year to 1981
    assert rows(b, "tt1")[0][3] == 1_000_000.0


def test_an_estimate_that_cant_apply_is_reported_and_left_out():
    s = snaps([("r", "tt1", D(1998, 6, 28), 5_000_000, 5_000_000, 1)])  # 1,000,000 admissions already
    t = titles([("tt1", 1977, 2_000_000.0, False), ("tt2", 1990, None, None)])
    b = cume.build(s, releases(s), t, cpi(flat_cpi(D(1913, 1, 1), D(2026, 10, 1))), tickets({1977: 2.0, 1998: 5.0}),
                   [estimate("tt1", 900_000, D(2018, 12, 22)), estimate("tt2", 5, D(2018, 12, 22))])
    by_id = {e["title_id"]: e for e in b.report["admissions_estimates"]}
    assert "already count 1,000,000" in by_id["tt1"]["problem"]
    assert by_id["tt2"]["problem"] == "the title has no pre-1982 baseline"
    assert rows(b, "tt1")[0][3] == 1_000_000.0  # release-year pricing: $2,000,000 at 1977's $2.00


def test_a_baseline_titles_1982_carry_in_isnt_counted_twice():
    """A film still showing in January 1982: its 1981 earnings are in the baseline."""
    t = titles([("tt1", 1981, 400.0, False)])
    s = snaps([("raiders", "tt1", D(1982, 1, 3), 500, 20, 30), ("raiders", "tt1", D(1982, 1, 10), 515, 15, 31)])
    b = built(s, t)
    assert [r[:2] for r in rows(b, "tt1")] == [(D(1982, 1, 1), 400 + 80), (D(1982, 1, 3), 500), (D(1982, 1, 10), 515)]
    o = b.report["overlaps"][0]
    assert (o["kind"], o["covered"], o["excess"]) == ("carry_in", 400, 80)
    assert b.report["final_nominal"] == 515 and b.cume["baseline"].all()
    assert [x[:2] for x in release_rows(b, "raiders")] == [(D(1982, 1, 3), 20), (D(1982, 1, 10), 35)]


def test_months_after_the_latest_cpi_use_the_latest_index():
    s = snaps([("r", "tt1", D(2026, 10, 4), 100, 100, 1), ("r", "tt1", D(2026, 11, 15), 300, 200, 2)])
    b = built(s, c={D(2026, 9, 1): 300.0, D(2026, 10, 1): 400.0})
    assert [r[2] for r in rows(b, "tt1")] == [25.0, 75.0]
    assert b.report["latest_cpi_month"] == "2026-10-01"
    assert (b.report["deltas_after_latest_cpi"], b.report["gross_after_latest_cpi"]) == (1, 200)


def test_a_year_with_no_ticket_price_leaves_admissions_null_from_then_on():
    t = titles([("tt0031381", 1939, 200.0, False)])
    b = built(snaps([("r", "tt0031381", D(1998, 3, 1), 50, 50, 1)]), t)
    assert [r[3] for r in rows(b, "tt0031381")] == [None, None]
    assert b.report["titles_without_admissions"] == 1


def test_ticket_prices_interpolate_gaps_and_carry_the_last_year_forward():
    t = cume.ticket_prices(tickets({1971: 1.65, 1974: 1.89, 1975: 2.03}), 2027)
    assert t["year"].to_list() == list(range(1971, 2028))
    assert t.filter(pl.col("year") == 1972).row(0) == (1972, pytest.approx(1.73), "interpolated between 1971 and 1974", True)
    assert t.filter(pl.col("year") == 1974).row(0) == (1974, 1.89, "Test source", False)
    assert t.filter(pl.col("year") == 2027).row(0) == (2027, 2.03, "carried forward from 1975", True)
    assert cume.ticket_prices([], 2026).height == 0


def test_ticket_prices_after_the_last_sourced_year_follow_cpi():
    """1975 is the last sourced year, at $2.03 with CPI averaging 50 that year. 1976 averages 55
    (two months, 50 and 60): $2.03 x 55 / 50 = $2.23. 1977 has no CPI, so it carries 1975 forward."""
    c = cpi({**flat_cpi(D(1975, 1, 1), D(1975, 12, 1), 50.0), D(1976, 1, 1): 50.0, D(1976, 2, 1): 60.0})
    t = cume.ticket_prices(tickets({1974: 1.89, 1975: 2.03}), 1977, c)
    assert t.filter(pl.col("year") == 1976).row(0) == (1976, 2.23, "estimated from 1975 by CPI-U", True)
    assert t.filter(pl.col("year") == 1977).row(0) == (1977, 2.03, "carried forward from 1975", True)
    assert t.filter(pl.col("year") == 1975).row(0) == (1975, 2.03, "Test source", False)


def test_the_real_ticket_price_csv_is_sourced_and_covers_1982_on(repo):
    from boffo_etl.manual import load_manual
    from conftest import REAL_REPO_ROOT

    rows_ = load_manual("ticket_prices.csv", REAL_REPO_ROOT / "data/manual")
    t = cume.ticket_prices(rows_, 2026)
    reported = set(t.filter(~pl.col("is_interpolated"))["year"].to_list())
    assert set(range(1974, 2020)) <= reported and 2022 in reported
    assert t.filter(pl.col("year") == 2021).row(0)[2] == "interpolated between 2019 and 2022"


def _site(repo, s: pl.DataFrame, t: pl.DataFrame):
    site = repo / "site/public/data"
    site.mkdir(parents=True)
    s.write_parquet(site / "snapshots.parquet")
    releases(s).write_parquet(site / "releases.parquet")
    t.write_parquet(site / "titles.parquet")
    return site


def test_run_writes_four_tables_and_a_report(repo):
    s = snaps([("r1", "tt1", D(1990, 12, 23), 1_000, 1_000, 1)])
    site = _site(repo, s, titles([("tt1", 1990, None, None)]))
    (repo / "data/build").mkdir(parents=True)
    cpi(flat_cpi(D(1990, 1, 1), D(1990, 12, 1))).write_parquet(repo / "data/build/cpi.parquet")
    (repo / "data/manual/ticket_prices.csv").write_text(
        "year,avg_price_usd,source,source_url,notes\n1990,4.22,NATO table,,\n", encoding="utf-8")
    out = cume.run(D(2026, 11, 22))
    assert [p.name for p in out] == ["cpi.parquet", "ticket_prices.parquet", "title_cume.parquet",
                                     "release_cume.parquet"]
    assert all(p.parent == site for p in out)
    tc = pl.read_parquet(site / "title_cume.parquet")
    assert tc.schema == pl.Schema(cume.CUME_SCHEMA) and tc.height == 1
    rc = pl.read_parquet(site / "release_cume.parquet")
    assert rc.schema == pl.Schema(cume.RELEASE_CUME_SCHEMA) and rc.rows() == [("r1", D(1990, 12, 23), 1_000, 1_000.0,
                                                                              pytest.approx(1_000 / 4.22, abs=0.05))]
    report = json.loads((repo / "data/build" / cume.REPORT).read_text())
    assert report["titles"] == 1 and report["built_on"] == "2026-11-22"


def test_run_needs_the_cpi_table(repo):
    _site(repo, snaps([("r1", "tt1", D(1990, 12, 23), 1_000, 1_000, 1)]), titles([("tt1", 1990, None, None)]))
    with pytest.raises(FetchDisabledError, match="cpi.parquet is missing"):
        cume.run()


def test_run_without_built_tables_does_nothing(repo):
    assert cume.run() == []


def test_weekends_in_an_interpolated_cpi_month_are_counted():
    s = snaps([("r", "tt1", D(2025, 9, 28), 100, 100, 1), ("r", "tt1", D(2025, 10, 5), 300, 200, 2)])
    c = {D(2025, 9, 1): 100.0, D(2025, 10, 1): 200.0, D(2025, 11, 1): 300.0}
    b = cume.build(s, releases(s), titles(), cpi(c, {D(2025, 10, 1)}), tickets({2025: 10.0}))
    assert [r[2] for r in rows(b, "tt1")] == [100.0, 200.0]
    assert (b.report["deltas_at_interpolated_cpi"], b.report["gross_at_interpolated_cpi"]) == (1, 200)


def test_a_release_with_no_weekend_chart_counts_in_no_ranking():
    """A film only on the old yearly chart has a total but nothing to say when it came in."""
    releases = pl.DataFrame({"release_id": ["legacy:x", "yearly_chart:y"], "final_gross": [500, 900],
                             "source": ["stat695", "yearly_chart"]})
    assert cume.final_totals(releases) == {"legacy:x": 500}
