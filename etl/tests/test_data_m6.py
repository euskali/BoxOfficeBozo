"""M6 golden tests: the ranking SQL (site/src/queries) on the real built tables.

PR CI has no data, so these skip there; the CI data build (build-data.yml) sets BOFFO_REQUIRE_DATA=1
and runs them before every deploy. Each expected fact cites where it comes from (read Nov 2026):

- Star Wars is the domestic #1 when E.T. opens (11 Jun 1982) on its pre-1982 baseline: Box Office
  Mojo's release summary gives its 1977 release, every run before the 1982 re-issue, $307,263,857
  (data/manual/pre1982_baseline.csv). E.T. passed it during its first run, by 19 Jan 1983:
  StarWars.com's "Celebrating E.T." (posted 19 Jan 2013) says Variety ran George Lucas's full-page
  ad congratulating Spielberg on it thirty years earlier that day
  (https://www.starwars.com/news/celebrating-e-t).
- Titanic passed Star Wars' $461M domestic record on Saturday 14 Mar 1998: The Spokesman-Review,
  "The Really Big Show", 15 Mar 1998
  (https://www.spokesman.com/stories/1998/mar/15/the-really-big-show/). So it leads on the chart of
  the weekend ending 15 Mar 1998.
- Avatar reached $601.1M on Tuesday 2 Feb 2010, just past Titanic's $600.8M: Associated Press,
  Los Angeles, 3 Feb 2010 (https://6abc.com/archive/7249521/). First weekend chart after: 7 Feb.
- The Force Awakens passed Avatar's $760.5M late on Wednesday 6 Jan 2016, at an estimated $764.4M:
  BuzzFeed News, 7 Jan 2016
  (https://www.buzzfeednews.com/article/adambvary/the-force-awakens-avatar-box-office). First
  weekend chart after: 10 Jan.
- On admissions, Gone with the Wind is #1: Box Office Mojo's all-time chart in estimated tickets,
  Wayback capture of 22 Dec 2018, ranks it first with 202,044,600, ahead of Star Wars' 178,119,600
  (https://web.archive.org/web/20181222025445/https://www.boxofficemojo.com/alltime/adjusted.htm?adjust_yr=1&p=.htm;
  data/manual/admissions_estimates.csv). Its lead is the baseline's, so it holds from 1982 on.
- E.T.'s runs before its 2002 re-release add up to $399,804,539, and every run through 2002 to
  $435,110,554: Box Office Mojo's release summary, Wayback capture of 13 Aug 2018, lists the
  06/11/1982 release at $359,197,037, the 07/19/1985 re-issue at $40,607,502 and the 03/22/2002
  20th Anniversary release at $35,306,015, with a lifetime gross of $435,110,554
  (https://web.archive.org/web/20180813005344/https://www.boxofficemojo.com/movies/?page=releases&id=et.htm;
  data/manual/release_final_totals.csv). The weekend charts stop short of each run's end, so the
  rest counts on the weekend after each run's last chart (12 Jun 1983, 25 Aug 1985, 19 May 2002).
  Its 2022 re-release ended at $2,234,590: Box Office Mojo's release page, Wayback capture of 12 Sep
  2025, Release Date Aug 12, 2022 - Sep 1, 2022
  (https://web.archive.org/web/20250912222200/https://www.boxofficemojo.com/release/rl2882765569/;
  data/manual/release_final_totals.csv). So every run through 2022 adds up to $437,345,144.
- Runs that went on after their last weekend chart end at the old site's yearly domestic charts'
  totals, which the build reads itself (sources/finals.py): Aladdin at $217,350,219 on the 1992
  chart, Wayback capture of 21 Sep 2019
  (https://web.archive.org/web/20190921074720/https://www.boxofficemojo.com/yearly/chart/?yr=1992&p=.htm),
  and Home Alone at $285,761,243 on the 1990 chart, Wayback capture of 24 Sep 2019
  (https://web.archive.org/web/20190924020614/https://www.boxofficemojo.com/yearly/chart/?yr=1990&p=.htm).

Before 1982 the all-time list is film rentals, from Variety's January all-time lists
(data/manual/trade_alltime_lists.csv, each row linked to its scan; read Dec 2026):

- Gone with the Wind: $22,000,000 on 5 Jan 1949 (p. 47), $26,000,000 on 18 Jan 1950 (p. 18) and
  $33,500,000 on 5 Jan 1955 (p. 59). On 4 Jan 1961 (p. 49) it is 2nd, behind The Ten Commandments'
  $34,200,000; after its 1961 re-issue it is 1st again on 10 Jan 1962 (p. 13), with $41,200,000.
  9 Jan 1974 (p. 23) prints $77,900,000 and 8 Jan 1975 (p. 26) a lower $70,179,000.
- Snow White and the Seven Dwarfs: $7,650,000 on 10 Jan 1962 (p. 13), $10,300,000 on 9 Jan 1963
  (p. 13, where it is 23rd), $26,500,000 on 5 Jan 1977 (p. 16).
- Bambi: $8,800,000 on 8 Jan 1975 (p. 28), $16,800,000 on 7 Jan 1976 (p. 20).
"""

from __future__ import annotations

from datetime import date

import duckdb
import pytest

from boffo_etl import paths, queries
from test_data_m3 import _require

STAR_WARS, ET, GWTW = "tt0076759", "tt0083866", "tt0031381"
ALADDIN, HOME_ALONE = "tt0103639", "tt0099785"
SNOW_WHITE, BAMBI = "tt0029583", "tt0034492"
TITANIC, AVATAR, TFA = "tt0120338", "tt0499549", "tt2488496"
ESTIMATES = {GWTW: 202_044_600, STAR_WARS: 178_119_600}  # Box Office Mojo, 22 Dec 2018
ESTIMATED_ON = date(2018, 12, 22)


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    for name in queries.TABLES:
        path = _require(paths.site_data() / f"{name}.parquet").as_posix().replace("'", "''")
        c.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet('{path}')")
    yield c
    c.close()


def leader(con, day: date, measure: str = "nominal") -> str:
    return queries.leaderboard(con, day, measure, limit=1)[0]["title_id"]


def first_number_one(con, title_id: str, measure: str = "nominal") -> date:
    return min(r["as_of"] for r in queries.film_rank_timeline(con, title_id, measure) if r["rank"] == 1)


def test_star_wars_leads_until_et_passes_it_in_its_first_run(con):
    assert leader(con, date(1982, 1, 1)) == STAR_WARS
    assert leader(con, date(1982, 6, 6)) == STAR_WARS  # the weekend before E.T. opened
    passed = first_number_one(con, ET)
    assert date(1982, 6, 13) <= passed <= date(1983, 1, 19)
    before = [r for r in queries.film_rank_timeline(con, STAR_WARS, "nominal") if r["as_of"] < passed]
    assert {r["rank"] for r in before} == {1}


def test_titanic_becomes_number_one_on_the_weekend_of_14_march_1998(con):
    assert leader(con, date(1998, 3, 8)) == STAR_WARS
    assert first_number_one(con, TITANIC) == date(1998, 3, 15)


def test_avatar_passes_titanic_in_early_february_2010(con):
    assert leader(con, date(2010, 1, 31)) == TITANIC
    assert first_number_one(con, AVATAR) == date(2010, 2, 7)


def test_the_force_awakens_passes_avatar_in_january_2016(con):
    assert leader(con, date(2016, 1, 3)) == AVATAR
    assert first_number_one(con, TFA) == date(2016, 1, 10)


def test_gone_with_the_wind_leads_on_admissions_throughout(con):
    steps = queries.film_rank_timeline(con, GWTW, "admissions")
    assert steps[0]["as_of"] == date(1982, 1, 1)
    assert {r["rank"] for r in steps} == {1}
    assert leader(con, date(2026, 11, 22), "admissions") == GWTW


@pytest.mark.parametrize("title_id", list(ESTIMATES))
def test_a_baseline_films_admissions_match_the_published_estimate(con, title_id):
    """Its baseline admissions are the estimate less what the charts count by then (cume.py)."""
    [row] = queries.leaderboard(con, ESTIMATED_ON, "admissions", title_id=title_id)
    assert row["value"] == pytest.approx(ESTIMATES[title_id], abs=1)
    assert row["baseline"] is True and row["baseline_is_rental"] is False


@pytest.mark.parametrize("title_id", [STAR_WARS, ET, TITANIC])
@pytest.mark.parametrize("measure", queries.MEASURES)
def test_the_timeline_agrees_with_the_leaderboard(con, title_id, measure):
    steps = queries.film_rank_timeline(con, title_id, measure)
    for step in steps[:: max(1, len(steps) // 12)]:
        [row] = queries.leaderboard(con, step["as_of"], measure, title_id=title_id)
        assert (row["all_time_rank"], row["value"]) == (step["rank"], step["value"]), step["as_of"]


def total_on(con, day: date, title_id: str) -> int:
    [row] = queries.leaderboard(con, day, "nominal", title_id=title_id)
    return row["value"]


def test_e_t_s_total_before_its_2002_re_release_is_box_office_mojos(con):
    assert total_on(con, date(2002, 3, 21), ET) == 359_197_037 + 40_607_502 == 399_804_539
    assert total_on(con, date(1983, 6, 12), ET) == 359_197_037  # the weekend after its first run's last chart
    assert total_on(con, date(1985, 8, 25), ET) == 399_804_539
    assert total_on(con, date(2022, 8, 11), ET) == 435_110_554  # every run through 2002
    finals = {r["release_date"]: r["final_gross"] for r in queries.film_releases(con, ET)}
    assert finals[date(1982, 6, 11)] == 359_197_037 and finals[date(1985, 7, 19)] == 40_607_502


def test_e_t_s_2022_run_ends_at_box_office_mojos_final_total(con):
    finals = {r["release_id"]: r["final_gross"] for r in queries.film_releases(con, ET)}
    assert finals["bom:rl2882765569"] == 2_234_590
    assert total_on(con, date(2022, 12, 31), ET) == 435_110_554 + 2_234_590 == 437_345_144


@pytest.mark.parametrize("title_id, release_id, year, final", [
    (ALADDIN, "legacy:aladdin", 1992, 217_350_219),
    (HOME_ALONE, "legacy:homealone", 1990, 285_761_243),
])
def test_runs_past_their_last_chart_end_at_the_yearly_charts_totals(con, title_id, release_id, year, final):
    [r] = [r for r in queries.film_releases(con, title_id) if r["release_id"].lower() == release_id]
    assert r["final_gross"] == final and r["total_gross"] < final
    assert r["final_source"].startswith(f"Box Office Mojo, {year} domestic grosses (yearly chart), Wayback Machine "
                                        "capture of ")


# --- before 1982: film rentals on Variety's all-time lists ------------------------------------

def rentals_on(con, day: date, title_id: str) -> tuple[int, int]:
    [row] = queries.rentals_leaderboard(con, day, title_id=title_id)
    return row["all_time_rank"], row["amount_usd"]


def test_gone_with_the_winds_rentals_step_up_on_the_lists_dates(con):
    steps = [(r["list_date"], r["amount_usd"]) for r in queries.film_rental_steps(con, GWTW)]
    assert steps[:3] == [(date(1949, 1, 5), 22_000_000), (date(1950, 1, 18), 26_000_000),
                         (date(1955, 1, 5), 33_500_000)]
    assert (date(1962, 1, 10), 41_200_000) in steps
    assert queries.rentals_leaderboard(con, date(1948, 12, 31), title_id=GWTW) == []
    assert rentals_on(con, date(1955, 1, 4), GWTW) == (1, 26_000_000)
    assert rentals_on(con, date(1955, 6, 1), GWTW) == (1, 33_500_000)
    assert rentals_on(con, date(1961, 6, 1), GWTW) == (2, 33_500_000)
    assert rentals_on(con, date(1962, 6, 1), GWTW) == (1, 41_200_000)
    # a lower figure counts from its list's date, as printed
    lower = next(r for r in queries.film_rental_steps(con, GWTW) if r["list_date"] == date(1975, 1, 8))
    assert (lower["amount_usd"], lower["change"]) == (70_179_000, 70_179_000 - 77_900_000)


def test_the_disney_classics_step_up_on_their_re_releases(con):
    snow = {r["list_date"]: r for r in queries.film_rental_steps(con, SNOW_WHITE)}
    assert snow[date(1963, 1, 9)]["amount_usd"] == 10_300_000
    assert snow[date(1963, 1, 9)]["list_rank"] == 23 and snow[date(1963, 1, 9)]["change"] == 10_300_000 - 7_650_000
    assert snow[date(1977, 1, 5)]["amount_usd"] == 26_500_000
    assert rentals_on(con, date(1976, 12, 31), BAMBI)[1] == 16_800_000
    assert rentals_on(con, date(1975, 12, 31), BAMBI)[1] == 8_800_000
    timeline = queries.film_rental_timeline(con, BAMBI)
    assert timeline[0]["as_of"] == date(1963, 1, 9)


@pytest.mark.parametrize("title_id", [GWTW, SNOW_WHITE])
def test_the_rentals_timeline_agrees_with_the_rentals_leaderboard(con, title_id):
    for step in queries.film_rental_timeline(con, title_id):
        assert rentals_on(con, step["as_of"], title_id) == (step["rank"], step["value"]), step["as_of"]
