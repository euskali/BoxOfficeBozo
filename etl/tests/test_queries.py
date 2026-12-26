"""M6/M7: the site's SQL (site/src/queries/*.sql), executed here with duckdb on the shared
synthetic fixture (site/src/queries/testdata/fixture.sql). queries.test.ts runs the same files on
the same fixture in DuckDB-WASM. Expected values are worked out by hand in the fixture's header."""

from __future__ import annotations

import json
from datetime import date, timedelta

import duckdb
import pytest

from boffo_etl import queries
from conftest import REAL_REPO_ROOT

QUERIES = REAL_REPO_ROOT / "site" / "src" / "queries"
NAMES = ("leaderboard", "champions", "film_rank_timeline", "person_totals", "weekend_chart", "cpi_factor",
         "latest_date", "film", "film_credits", "film_releases", "film_weekends", "person",
         "filmography", "browse_films", "search_index", "search", "checks_summary",
         "checks_missing_weekends", "checks_totals_backward", "checks_unmatched", "blank_check_films",
         "blank_check_marks", "game", "worldwide_film", "worldwide_years", "worldwide_year",
         "worldwide_alltime", "showdown", "trade_lists", "trade_list", "film_trade_lists",
         "list_champions", "studio_totals", "studio", "studio_releases", "company_totals", "company",
         "company_films", "film_companies", "genre_totals", "genre", "genre_films", "film_genres",
         "franchise_totals", "franchise", "franchise_films", "film_franchises",
         "record_entries", "records", "film_records", "theater_gaps",
         "rentals_leaderboard", "film_rental_timeline", "film_rental_steps", "day_chart", "film_days",
         "weekly_ones", "weekly_ones_years", "film_weekly_ones", "film_intl_weekends", "film_intl_markets")
ALL = ("test_alpha", "test_bravo", "test_charlie", "test_delta", "test_echo", "test_foxtrot")


@pytest.fixture()
def con():
    c = duckdb.connect()
    c.execute((QUERIES / "testdata" / "fixture.sql").read_text(encoding="utf-8"))
    yield c
    c.close()


def ranks(rows: list[dict]) -> list[tuple]:
    return [(r["title_id"], r["rank"]) for r in rows]


def test_every_query_file_is_wrapped():
    assert sorted(p.stem for p in QUERIES.glob("*.sql")) == sorted(NAMES)
    assert queries.SQL_DIR == QUERIES


def test_python_duckdb_is_the_engine_duckdb_wasm_bundles():
    pinned = json.loads((QUERIES / "engine.json").read_text(encoding="utf-8"))
    package = json.loads((REAL_REPO_ROOT / "site" / "package.json").read_text(encoding="utf-8"))
    assert package["dependencies"]["@duckdb/duckdb-wasm"] == pinned["duckdb-wasm"]
    assert duckdb.connect().execute("SELECT version()").fetchone()[0] == pinned["engine"]


# --- leaderboard ---------------------------------------------------------------------

def test_leaderboard_ranks_each_titles_latest_total(con):
    assert ranks(queries.leaderboard(con, "1991-01-10", "nominal")) == [
        ("test_alpha", 1), ("test_echo", 2), ("test_bravo", 3), ("test_charlie", 4)]
    rows = queries.leaderboard(con, date(1995, 6, 4), "nominal")
    assert ranks(rows) == [("test_delta", 1), ("test_bravo", 2), ("test_alpha", 3),
                           ("test_charlie", 3), ("test_echo", 5), ("test_foxtrot", 6)]
    assert [r["value"] for r in rows] == [1000, 400, 300, 300, 250, 120]
    assert {r["matching"] for r in rows} == {6}


def test_leaderboard_on_a_date_uses_the_latest_row_on_or_before_it(con):
    rows = queries.leaderboard(con, "1991-01-13", "nominal")
    assert ranks(rows) == [("test_bravo", 1), ("test_alpha", 2), ("test_charlie", 2), ("test_echo", 4)]
    assert rows[0]["last_change"] == date(1991, 1, 13)
    assert queries.leaderboard(con, "1981-12-31", "nominal") == []
    assert ranks(queries.leaderboard(con, "1982-01-01", "nominal")) == [("test_echo", 1)]


def test_leaderboard_measures(con):
    assert [r["title_id"] for r in queries.leaderboard(con, "1995-06-04", "cpi")] == [
        "test_delta", "test_echo", "test_alpha", "test_bravo", "test_charlie"]  # foxtrot's latest row is unpriced
    assert [r["value"] for r in queries.leaderboard(con, "1993-01-03", "cpi", title_id="test_foxtrot")] == [90.0]
    assert queries.leaderboard(con, "1993-01-10", "cpi", title_id="test_foxtrot") == []
    rows = queries.leaderboard(con, "1995-06-04", "admissions")
    assert [(r["title_id"], r["value"]) for r in rows] == [
        ("test_delta", 250.0), ("test_echo", 200.0), ("test_bravo", 160.0), ("test_alpha", 150.0),
        ("test_charlie", 120.0)]
    echo = rows[1]
    assert (echo["baseline"], echo["baseline_is_rental"]) == (True, True)
    with pytest.raises(duckdb.Error, match="unknown measure"):
        queries.leaderboard(con, "1995-06-04", "gross")


def test_leaderboard_filters_keep_all_time_ranks(con):
    rows = queries.leaderboard(con, "1995-06-04", "nominal", from_year=1991)
    assert [(r["title_id"], r["rank"], r["all_time_rank"]) for r in rows] == [
        ("test_delta", 1, 1), ("test_bravo", 2, 2), ("test_charlie", 3, 3), ("test_foxtrot", 4, 6)]
    assert [r["title_id"] for r in queries.leaderboard(con, "1995-06-04", "nominal", to_year=1990)] == [
        "test_alpha", "test_echo"]
    one = queries.leaderboard(con, "1991-01-13", "nominal", title_id="test_charlie")
    assert [(r["rank"], r["all_time_rank"], r["matching"]) for r in one] == [(1, 2, 1)]


def test_leaderboard_compares_with_an_earlier_date(con):
    rows = queries.leaderboard(con, "1995-06-04", "nominal", compare_to="1991-01-13")
    assert [(r["title_id"], r["rank"], r["prev_rank"]) for r in rows] == [
        ("test_delta", 1, None), ("test_bravo", 2, 1), ("test_alpha", 3, 2), ("test_charlie", 3, 2),
        ("test_echo", 5, 4), ("test_foxtrot", 6, None)]
    # prev_rank ranks within the year filters, as rank does
    rows = queries.leaderboard(con, "1995-06-04", "nominal", from_year=1991, compare_to="1991-01-13")
    assert [(r["title_id"], r["rank"], r["prev_rank"]) for r in rows] == [
        ("test_delta", 1, None), ("test_bravo", 2, 1), ("test_charlie", 3, 2), ("test_foxtrot", 4, None)]
    assert {r["prev_rank"] for r in queries.leaderboard(con, "1995-06-04", "nominal")} == {None}
    assert queries.latest_date(con) == date(1995, 6, 4)


def test_leaderboard_can_leave_out_totals_that_include_film_rentals(con):
    # echo's total is a pre-1982 rentals baseline: out, the films below it move up, in prev_rank too
    rows = queries.leaderboard(con, "1995-06-04", "nominal", compare_to="1991-01-13", rentals_out=True)
    assert [(r["title_id"], r["rank"], r["all_time_rank"], r["prev_rank"], r["matching"], r["rentals_left_out"])
            for r in rows] == [
        ("test_delta", 1, 1, None, 5, 1), ("test_bravo", 2, 2, 1, 5, 1), ("test_alpha", 3, 3, 2, 5, 1),
        ("test_charlie", 3, 3, 2, 5, 1), ("test_foxtrot", 5, 5, None, 5, 1)]
    # the count is of the films the year filters would have shown; counted in, nothing is left out
    assert queries.leaderboard(con, "1995-06-04", "nominal", from_year=1991, rentals_out=True)[0]["rentals_left_out"] == 0
    assert {r["rentals_left_out"] for r in queries.leaderboard(con, "1995-06-04", "nominal")} == {0}
    assert queries.leaderboard(con, "1982-01-01", "nominal", rentals_out=True) == []
    assert queries.leaderboard(con, "1995-06-04", "nominal", title_id="test_echo", rentals_out=True) == []


def test_leaderboard_pages(con):
    page = queries.leaderboard(con, "1995-06-04", "nominal", limit=2, offset=2)
    assert ranks(page) == [("test_alpha", 3), ("test_charlie", 3)]
    assert page[0]["matching"] == 6


def test_leaderboard_gives_the_all_time_quizs_answers(con):
    """The quiz (/quiz) reads the leaderboard 10 rows past its last place (QUIZ_TIE_ROOM in
    site/src/queries/index.ts) and keeps the rows ranked within it (answersOf in
    site/src/lib/quiz.ts), so films tied for the last place are all answers."""
    def answers(day: str, size: int) -> list[tuple]:
        return [r for r in ranks(queries.leaderboard(con, day, "nominal", limit=size + 10)) if r[1] <= size]

    assert answers("1995-06-04", 5) == [("test_delta", 1), ("test_bravo", 2), ("test_alpha", 3),
                                        ("test_charlie", 3), ("test_echo", 5)]
    assert answers("1991-01-13", 2) == [("test_bravo", 1), ("test_alpha", 2), ("test_charlie", 2)]
    assert answers("1990-01-07", 5) == [("test_echo", 1), ("test_alpha", 2)]
    # a wrong guess: its all-time rank on the date, or no row before its first total
    rank = queries.leaderboard(con, "1995-06-04", "nominal", limit=1, title_id="test_foxtrot")
    assert [r["all_time_rank"] for r in rank] == [6]
    assert queries.leaderboard(con, "1991-01-13", "nominal", limit=1, title_id="test_delta") == []


# --- champions ---------------------------------------------------------------------------

def reigns(rows: list[dict]) -> list[tuple]:
    return [(str(r["took_over"]), r["title_id"], r["passed_id"]) for r in rows]


def test_champions_are_the_leaderboards_number_ones(con):
    rows = queries.champions(con, "nominal")
    assert reigns(rows) == [("1982-01-01", "test_echo", None), ("1990-01-14", "test_alpha", "test_echo"),
                            ("1991-01-13", "test_bravo", "test_alpha"), ("1995-06-04", "test_delta", "test_bravo")]
    assert [r["value"] for r in rows] == [250, 300, 400, 1000]
    assert [str(r["until"]) for r in rows] == ["1990-01-14", "1991-01-13", "1995-06-04", "None"]
    assert (rows[0]["baseline"], rows[0]["baseline_is_rental"], rows[0]["passed"]) == (True, True, None)
    assert rows[1]["passed"] == "Test Film Echo"
    assert reigns(queries.champions(con, "cpi")) == [("1982-01-01", "test_echo", None),
                                                    ("1995-06-04", "test_delta", "test_echo")]
    with pytest.raises(duckdb.Error, match="unknown measure"):
        queries.champions(con, "rentals")


def test_champions_by_release_year(con):
    assert reigns(queries.champions(con, "nominal", from_year=1990)) == [
        ("1990-01-07", "test_alpha", None), ("1991-01-13", "test_bravo", "test_alpha"),
        ("1995-06-04", "test_delta", "test_bravo")]
    # Foxtrot's CPI total goes missing on 1993-01-10: no #1 until delta.
    rows = queries.champions(con, "cpi", from_year=1993)
    assert reigns(rows) == [("1993-01-03", "test_foxtrot", None), ("1995-06-04", "test_delta", None)]
    assert str(rows[0]["until"]) == "1993-01-10"
    assert queries.champions(con, "nominal", from_year=2000) == []


@pytest.mark.parametrize("seed", range(6))
def test_champions_agree_with_the_leaderboard_on_every_date(seed):
    """Random totals that go up, sometimes down and sometimes missing, with ties: on every date,
    the reign that covers it names the leaderboard's #1."""
    import random

    rng = random.Random(seed)
    c = duckdb.connect()
    c.execute((QUERIES / "testdata" / "fixture.sql").read_text(encoding="utf-8"))
    c.execute("DELETE FROM title_cume")
    days = [date(1990, 1, 7).toordinal() + 7 * k for k in range(40)]
    for t in ALL:
        total, day = 0, rng.randrange(0, 20)
        while day < 40:
            step = rng.choice([0, 50, 100, 100, 200, 400, -150])
            total = max(0, total + step)
            value = None if rng.random() < 0.08 else total
            c.execute("INSERT INTO title_cume VALUES (?, ?, ?, ?, ?, false)",
                      [t, date.fromordinal(days[day]), total, value, value])
            day += rng.choice([1, 1, 2, 3])
    for measure in ("nominal", "cpi"):
        rows = queries.champions(c, measure)
        for d in days:
            day = date.fromordinal(d)
            top = queries.leaderboard(c, day, measure, limit=1)
            covering = [r for r in rows if r["took_over"] <= day and (r["until"] is None or day < r["until"])]
            assert [r["title_id"] for r in covering] == [r["title_id"] for r in top], (measure, day)
    c.close()


# --- film_rank_timeline ----------------------------------------------------------------

def test_timeline_steps_where_rank_or_value_changes(con):
    rows = queries.film_rank_timeline(con, "test_alpha", "nominal")
    assert [(r["as_of"], r["rank"], r["value"]) for r in rows] == [
        (date(1990, 1, 7), 2, 100), (date(1990, 1, 14), 1, 300),
        (date(1991, 1, 13), 2, 300), (date(1995, 6, 4), 3, 300)]
    rows = queries.film_rank_timeline(con, "test_charlie", "nominal")
    assert [(r["as_of"], r["rank"]) for r in rows] == [
        (date(1991, 1, 6), 4), (date(1991, 1, 13), 2), (date(1995, 6, 4), 3)]
    rows = queries.film_rank_timeline(con, "test_echo", "admissions")
    assert [(r["as_of"], r["rank"], r["value"]) for r in rows] == [
        (date(1982, 1, 1), 1, 200), (date(1995, 6, 4), 2, 200)]
    rows = queries.film_rank_timeline(con, "test_foxtrot", "cpi")
    assert [(r["as_of"], r["rank"], r["value"]) for r in rows] == [(date(1993, 1, 3), 5, 90), (date(1993, 1, 10), None, None)]
    rows = queries.film_rank_timeline(con, "test_foxtrot", "nominal")
    assert [(r["as_of"], r["rank"], r["value"]) for r in rows] == [
        (date(1993, 1, 3), 5, 80), (date(1993, 1, 10), 5, 120), (date(1995, 6, 4), 6, 120)]
    assert queries.film_rank_timeline(con, "no_such_title", "nominal") == []


@pytest.mark.parametrize("measure", queries.MEASURES)
@pytest.mark.parametrize("title_id", ALL)
def test_timeline_agrees_with_the_leaderboard_on_every_date(con, title_id, measure):
    steps = queries.film_rank_timeline(con, title_id, measure)
    days = [r[0] for r in con.execute("SELECT DISTINCT as_of FROM title_cume ORDER BY 1").fetchall()]
    for day in days:
        board = queries.leaderboard(con, day, measure, title_id=title_id)
        step = [s for s in steps if s["as_of"] <= day]
        if not board:
            assert not step or step[-1]["rank"] is None, day
            continue
        assert step[-1]["rank"] == board[0]["all_time_rank"], day
        assert step[-1]["value"] == board[0]["value"], day


def test_showdown_counts_weeks_from_each_films_first_chart(con):
    rows = queries.showdown(con, ["test_bravo", "nope", "test_alpha", "test_echo"], "nominal")
    assert [(r["pick"], r["title_id"], r["week"], r["value"]) for r in rows] == [
        (1, "test_bravo", 1, 200), (1, "test_bravo", 2, 400), (3, "test_alpha", 1, 100), (3, "test_alpha", 2, 300),
        (4, "test_echo", 1, 250)]
    assert (rows[-1]["baseline"], rows[-1]["baseline_is_rental"]) == (True, True)
    assert [r["value"] for r in queries.showdown(con, ["test_foxtrot"], "cpi")] == [90.0, None]
    assert queries.showdown(con, ["nope"], "nominal") == []


def test_showdown_dates_each_total_for_the_calendar_view(con):
    # By date, the page lines films up on as_of, the date of the chart each total is from; a
    # pre-1982 total is dated 1982-01-01.
    rows = queries.showdown(con, ["test_alpha", "test_charlie", "test_echo"], "nominal")
    assert [(r["title_id"], r["as_of"], r["value"]) for r in rows] == [
        ("test_alpha", date(1990, 1, 7), 100), ("test_alpha", date(1990, 1, 14), 300),
        ("test_charlie", date(1991, 1, 6), 50), ("test_charlie", date(1991, 1, 13), 300),
        ("test_echo", date(1982, 1, 1), 250)]


# --- person_totals / person_rank ---------------------------------------------------------

def test_director_totals_count_every_credited_director(con):
    rows = queries.person_totals(con, "1995-06-04", "director", "nominal")
    assert [(r["person_id"], r["rank"], r["value"], r["titles"]) for r in rows] == [
        ("P1", 1, 1600, 3), ("P2", 2, 1400, 2), ("P3", 3, 250, 1)]
    assert rows[0]["name"] == "Test Director One"
    rows = queries.person_totals(con, "1991-01-10", "director", "nominal")
    assert [(r["person_id"], r["value"]) for r in rows] == [("P1", 350), ("P3", 250), ("P2", 200)]


def test_actor_totals_count_the_starring_list_else_the_top_billed(con):
    rows = queries.person_totals(con, "1995-06-04", "actor", "nominal")
    # P10: Alpha (billed 1st, no list) and Delta (6th on its Starring list), not Bravo (5th, but
    # Bravo's list doesn't name P10). P13's unbilled credit doesn't count.
    assert [(r["person_id"], r["value"], r["titles"]) for r in rows] == [
        ("P10", 1300, 2), ("P11", 700, 2), ("P12", 550, 2)]
    # With no list, Charlie counts for its top N billed: P12 is 3rd.
    narrower = queries.person_totals(con, "1995-06-04", "actor", "nominal", fallback_billed=2)
    assert [(r["person_id"], r["value"]) for r in narrower] == [("P10", 1300), ("P11", 700), ("P12", 250)]


def test_person_rank_is_their_row_among_all_peers(con):
    r = queries.person_rank(con, "P12", "1995-06-04", "actor", "nominal")
    assert (r["rank"], r["value"], r["titles"], r["peers"]) == (3, 550, 2, 3)
    assert queries.person_rank(con, "P12", "1982-06-01", "actor", "admissions")["rank"] == 1
    assert queries.person_rank(con, "P10", "1982-06-01", "actor", "nominal") is None
    with pytest.raises(duckdb.Error, match="unknown role"):
        queries.person_totals(con, "1995-06-04", "writer", "nominal")


# --- weekend_chart / cpi_factor ------------------------------------------------------------

def test_weekend_chart_snaps_back_and_shows_last_weeks_rank(con):
    rows = queries.weekend_chart(con, "1991-01-16")
    assert [(r["weekend_end"], r["title_id"], r["rank"], r["last_rank"]) for r in rows] == [
        (date(1991, 1, 13), "test_charlie", 1, 2), (date(1991, 1, 13), "test_bravo", 2, 1)]
    first = queries.weekend_chart(con, "1991-01-06")
    assert [(r["title_id"], r["last_rank"]) for r in first] == [("test_bravo", None), ("test_charlie", None)]
    # A stat695 row's theater count read from an archived chart says which.
    assert [r["theaters_capture_url"] for r in first] == ["https://web.archive.org/web/2/example.invalid/chart", None]
    delta = queries.weekend_chart(con, "1995-06-04")[0]
    assert (delta["title"], delta["charted_title"], delta["label"], delta["is_estimate"]) == (
        "Test Film Delta", "Test Film Delta (Special Edition)", "Special Edition", True)
    assert queries.weekend_chart(con, "1989-12-31") == []


def test_weekend_chart_gives_last_weeks_gross_and_the_charts_either_side(con):
    rows = queries.weekend_chart(con, "1991-01-16")
    assert [(r["title_id"], r["weekend_gross"], r["last_weekend_gross"]) for r in rows] == [
        ("test_charlie", 250, 50), ("test_bravo", 200, 200)]
    assert {(r["prev_weekend_end"], r["next_weekend_end"]) for r in rows} == {(date(1991, 1, 6), date(1995, 6, 4))}
    delta = queries.weekend_chart(con, "1995-06-04")[0]  # the previous chart is years earlier
    assert (delta["last_rank"], delta["last_weekend_gross"], delta["prev_weekend_end"], delta["next_weekend_end"]) == (
        None, None, date(1991, 1, 13), None)
    assert queries.weekend_chart(con, "1990-01-07")[0]["prev_weekend_end"] is None


def test_cpi_factor_converts_1982_84_dollars(con):
    assert queries.cpi_factor(con, "1991-03-10") == {"month": date(1991, 1, 1), "factor": pytest.approx(1.346),
                                                     "is_interpolated": False}
    later = queries.cpi_factor(con, "2000-01-01")
    assert (later["month"], later["is_interpolated"]) == (date(1995, 6, 1), True)
    assert queries.cpi_factor(con, "1980-01-01") is None


# --- M7: film, person, browse and search pages ------------------------------------------------

def test_film_gives_the_titles_row_and_latest_totals(con):
    alpha = queries.film(con, "test_alpha")
    keys = ("title", "year", "release_date", "distributor", "genres", "mpaa", "first_as_of", "last_as_of",
            "cume_nominal", "cume_cpi", "cume_admissions", "baseline", "releases", "weekends",
            "first_weekend", "last_weekend")
    assert {k: alpha[k] for k in keys} == {
        "title": "Test Film Alpha", "year": 1990, "release_date": date(1990, 1, 5),
        "distributor": "Fictional Pictures", "genres": "Comedy", "mpaa": "PG",
        "first_as_of": date(1990, 1, 7), "last_as_of": date(1990, 1, 14), "cume_nominal": 300,
        "cume_cpi": 450, "cume_admissions": 150, "baseline": False, "releases": 1, "weekends": 2,
        "first_weekend": date(1990, 1, 7), "last_weekend": date(1990, 1, 14)}
    foxtrot = queries.film(con, "test_foxtrot")  # its latest row is unpriced: no CPI or admissions
    assert (foxtrot["cume_nominal"], foxtrot["cume_cpi"], foxtrot["cume_admissions"], foxtrot["releases"]) == (
        120, None, None, None)
    echo = queries.film(con, "test_echo")
    assert (echo["baseline"], echo["baseline_is_rental"], echo["pre1982_baseline_gross"]) == (True, True, 250)
    # the opening weekend the game plays: none for Delta (only a re-release charted) or Golf
    assert [queries.film(con, t)["opening_weekend"] for t in ("test_alpha", "test_charlie", "test_delta", "test_golf")] == [
        date(1990, 1, 7), date(1991, 1, 6), None, None]
    # the last chart of its first run (the time machine's link): none without an original release
    assert [queries.film(con, t)["first_run_end"] for t in ("test_alpha", "test_charlie", "test_delta", "test_golf")] == [
        date(1990, 1, 14), date(1991, 1, 13), None, None]
    golf = queries.film(con, "test_golf")  # never charted: only a total from the old yearly chart
    assert (golf["title"], golf["cume_nominal"], golf["first_as_of"]) == ("The Golf Picture", None, None)
    assert (golf["uncharted_gross"], golf["uncharted_source"], golf["releases"], golf["charted_releases"]) == (
        900, "Test yearly chart", 1, 0)
    assert alpha["uncharted_gross"] is None and alpha["charted_releases"] == 1
    assert queries.film(con, "no_such_title") is None


# Four pre-1982 films that charted since: Kilo (1971) came back only in 2021, so its total leaves
# out what it made before; Lima opened in December 1981 and its run carried into 1982, so its total
# has it; Mike (1950) has only a re-issue carried in from December 1981, which holds just its own;
# November (1975) charted one weekend in 2024 on an undated release whose weeks counter goes back
# to 1975, so cume put its lifetime total before that chart on 1 Jan 1982 and its total has it.
OLD_FILMS = """
INSERT INTO titles VALUES
    ('test_kilo', NULL, 'Test Film Kilo', 1971, DATE '1971-07-16', NULL, NULL, NULL, NULL, NULL, NULL),
    ('test_lima', NULL, 'Test Film Lima', 1981, DATE '1981-12-04', NULL, NULL, NULL, NULL, NULL, NULL),
    ('test_mike', NULL, 'Test Film Mike', 1950, DATE '1950-02-15', NULL, NULL, NULL, NULL, NULL, NULL),
    ('test_november', NULL, 'Test Film November', 1975, DATE '1975-06-20', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO releases VALUES
    ('rel_kilo', 'test_kilo', '2021 Re-release', DATE '2021-03-05', 'Test Film Kilo', NULL,
     DATE '2021-03-07', DATE '2021-03-14', 2, true, 'bom_weekend', 'release_page', NULL, NULL),
    ('rel_lima', 'test_lima', NULL, DATE '1981-12-04', 'Test Film Lima', NULL,
     DATE '1982-01-03', DATE '1982-01-10', 2, false, 'stat695', 'p1237', NULL, NULL),
    ('rel_mike', 'test_mike', 'Re-issue', DATE '1981-12-18', 'Test Film Mike', NULL,
     DATE '1982-01-03', DATE '1982-01-10', 2, true, 'stat695', 'p1237', NULL, NULL),
    ('rel_november', 'test_november', NULL, NULL, 'Test Film November', NULL,
     DATE '2024-12-29', DATE '2024-12-29', 1, false, 'bom_weekend', 'release_page', NULL, NULL);
INSERT INTO title_cume VALUES
    ('test_november', DATE '1982-01-01', 900, 2000.0, 700.0, false),
    ('test_november', DATE '2024-12-29', 905, 2001.0, 700.5, false);
"""


def test_film_says_when_its_total_leaves_out_its_runs_before_1982(con):
    con.execute(OLD_FILMS)
    flags = {t: queries.film(con, t)["later_runs_only"]
             for t in ("test_kilo", "test_lima", "test_mike", "test_november", "test_echo", "test_alpha",
                       "test_golf")}
    # echo has a baseline (and no charts); alpha opened in 1990; golf never charted
    assert flags == {"test_kilo": True, "test_lima": False, "test_mike": True, "test_november": False,
                     "test_echo": None, "test_alpha": False, "test_golf": None}


def test_film_credits_list_directors_then_cast_in_billing_order(con):
    assert [(r["role"], r["billing"], r["person_id"], r["name"]) for r in queries.film_credits(con, "test_delta")] == [
        ("director", None, "P1", "Test Director One"), ("director", None, "P2", "Test Director Two"),
        ("actor", 6, "P10", "Test Actor Ten")]
    assert [(r["role"], r["billing"], r["person_id"]) for r in queries.film_credits(con, "test_charlie")] == [
        ("director", None, "P1"), ("actor", 3, "P12"), ("actor", None, "P13")]


def test_film_releases_and_weekends(con):
    assert [(r["release_id"], r["label"], r["weekends"], r["is_rerelease"], r["total_gross"], r["final_gross"])
            for r in queries.film_releases(con, "test_delta")] == [("rel_delta", "Special Edition", 1, True, 1000, 1200)]
    assert [(r["weekend_end"], r["rank"], r["weekend_gross"], r["last_weekend_gross"], r["total_gross"])
            for r in queries.film_weekends(con, "test_bravo")] == [
        (date(1991, 1, 6), 1, 200, None, 200), (date(1991, 1, 13), 2, 200, 200, 400)]
    delta = queries.film_weekends(con, "test_delta")
    assert [(r["label"], r["is_estimate"], r["source"]) for r in delta] == [("Special Edition", True, "wayback")]
    assert queries.film_weekends(con, "test_echo") == []


def test_person_counts_credits_by_role(con):
    assert queries.person(con, "P1") == {"person_id": "P1", "name": "Test Director One", "imdb_id": None,
                                         "directed": 3, "acted": 0}
    p10 = queries.person(con, "P10")
    assert (p10["directed"], p10["acted"]) == (0, 3)
    assert queries.person(con, "P99") is None


def test_filmography_values_each_film_on_the_date(con):
    rows = queries.filmography(con, "P10", "1995-06-04", "nominal")
    assert [(r["title_id"], r["role"], r["billing"], r["counted"], r["value"], r["all_time_rank"]) for r in rows] == [
        ("test_alpha", "actor", 1, True, 300, 3), ("test_bravo", "actor", 5, False, 400, 2),
        ("test_delta", "actor", 6, True, 1000, 1)]
    early = queries.filmography(con, "P10", "1990-12-31", "nominal")
    assert [(r["title_id"], r["value"], r["all_time_rank"]) for r in early] == [
        ("test_alpha", 300, 1), ("test_bravo", None, None), ("test_delta", None, None)]
    cpi = queries.filmography(con, "P12", "1995-06-04", "cpi")
    assert [(r["title_id"], r["counted"], r["value"], r["all_time_rank"], r["baseline"], r["baseline_is_rental"])
            for r in cpi] == [("test_echo", True, 600, 2, True, True), ("test_charlie", True, 270, 5, False, None)]
    # counted follows person_totals: P10's counted films sum to its career total
    total = queries.person_rank(con, "P10", "1995-06-04", "actor", "nominal")["value"]
    assert sum(r["value"] for r in rows if r["counted"]) == total


def test_browse_files_films_by_first_letter_past_a_leading_article(con):
    rows = queries.browse_films(con, "T")
    assert [(r["title_id"], r["gross"]) for r in rows] == [
        ("test_alpha", 300), ("test_bravo", 400), ("test_charlie", 300), ("test_delta", 1000),
        ("test_echo", 250), ("test_foxtrot", 120)]
    assert {r["matching"] for r in rows} == {6}
    assert [r["title_id"] for r in queries.browse_films(con, "T", limit=2, offset=1)] == ["test_bravo", "test_charlie"]
    assert [(r["title"], r["gross"]) for r in queries.browse_films(con, "g")] == [("The Golf Picture", None)]
    assert [r["title_id"] for r in queries.browse_films(con, "#")] == ["test_hotel"]
    assert queries.browse_films(con, "Z") == []


def test_search_finds_films_and_people_by_word_start(con):
    queries.build_search_index(con)

    def hits(text, limit=8):
        return [(r["kind"], r["id"], r["match"]) for r in queries.search(con, text, limit)]

    assert hits("alpha") == [("film", "test_alpha", 2)]
    assert hits("golf picture") == [("film", "test_golf", 0)]  # "The" aside
    assert hits("9 hotel") == [("film", "test_hotel", 1)]
    # films by gross, then people by credits (ties by name)
    assert hits("test", 3) == [("film", "test_delta", 1), ("film", "test_bravo", 1), ("film", "test_alpha", 1),
                               ("person", "P10", 1), ("person", "P1", 1), ("person", "P11", 1)]
    assert hits("Test-Film  ALPHA!") == [("film", "test_alpha", 0)]  # punctuation and case aside
    assert hits("testdirector") == [("person", "P1", 3), ("person", "P2", 3), ("person", "P3", 3)]
    assert hits("...") == []
    assert hits("zzz") == []
    row = queries.search(con, "ten")[0]
    assert (row["name"], row["directed"], row["acted"], row["weight"]) == ("Test Actor Ten", 0, 3, 3)


# --- Data checks page ------------------------------------------------------------------------

def test_checks_summary_counts_coverage_and_problems(con):
    assert queries.checks_summary(con) == {
        "first_weekend": date(1990, 1, 7), "latest_weekend": date(1995, 6, 4), "weekends": 5,
        "missing_weekends": 278, "estimate_weekends": 1, "backward_rows": 1, "backward_releases": 1,
        "unmatched_releases": 1, "unmatched_gross": 55, "all_gross": 2055}


def test_checks_missing_weekends_come_as_runs(con):
    assert [(r["first_sunday"], r["last_sunday"], r["weekends"]) for r in queries.checks_missing_weekends(con)] == [
        (date(1990, 1, 21), date(1990, 12, 30), 50), (date(1991, 1, 20), date(1995, 5, 28), 228)]
    assert sum(r["weekends"] for r in queries.checks_missing_weekends(con)) ==         queries.checks_summary(con)["missing_weekends"]


def test_checks_missing_weekends_count_a_holiday_monday_for_its_sunday(con):
    con.execute("""INSERT INTO snapshots VALUES (DATE '1990-01-22', 'rel_alpha', 'test_alpha', 1, 5, 12, 305, 3,
                   'stat695', NULL, false, NULL)""")
    first = queries.checks_missing_weekends(con)[0]
    assert (first["first_sunday"], first["weekends"]) == (date(1990, 1, 28), 49)
    assert queries.checks_summary(con)["missing_weekends"] == 277


def test_checks_totals_backward_lists_each_drop(con):
    rows = queries.checks_totals_backward(con)
    assert [(r["weekend_end"], r["release_id"], r["title_id"], r["title"], r["prev_weekend_end"], r["prev_total"],
             r["total_gross"], r["drop"]) for r in rows] == [
        (date(1990, 1, 14), "rel_india", "bb_india", "Unmatched India Picture", date(1990, 1, 7), 60, 55, 5)]


def test_checks_unmatched_lists_biggest_first(con):
    rows = queries.checks_unmatched(con)
    assert [(r["release_id"], r["title_id"], r["title"], r["first_weekend"], r["weekends"], r["gross"])
            for r in rows] == [("rel_india", "bb_india", "Unmatched India Picture", date(1990, 1, 7), 2, 55)]
    assert queries.checks_unmatched(con, limit=0) == []



# --- Blank Check mode and the Box Office Game ------------------------------------------------

def test_optional_tables_match_the_builds_schemas(con, tmp_path):
    from boffo_etl import cume, genres, studios, trade_lists, weekly_ones
    from boffo_etl.sources import blank_check, credits, daily, international, tmdb, worldwide
    optional = queries.optional_tables()
    assert set(optional) == {"blank_check", "film_info", "worldwide", "trade_lists", "release_cume", "studios",
                             "companies", "title_companies", "genres", "title_genres", "franchises",
                             "title_franchises", "daily", "weekly_ones", "intl_markets", "intl_weekends"}
    for name, schema in (("blank_check", blank_check.SCHEMA), ("film_info", tmdb.SCHEMA),
                         ("worldwide", worldwide.SCHEMA), ("trade_lists", trade_lists.SCHEMA),
                         ("release_cume", cume.RELEASE_CUME_SCHEMA), ("studios", studios.SCHEMA),
                         ("companies", credits.COMPANIES_SCHEMA), ("title_companies", credits.TITLE_COMPANIES_SCHEMA),
                         ("genres", genres.SCHEMA), ("title_genres", genres.TITLE_GENRES_SCHEMA),
                         ("franchises", credits.FRANCHISES_SCHEMA),
                         ("title_franchises", credits.TITLE_FRANCHISES_SCHEMA), ("daily", daily.SCHEMA),
                         ("weekly_ones", weekly_ones.SCHEMA),
                         ("intl_markets", international.MARKETS_SCHEMA),
                         ("intl_weekends", international.WEEKENDS_SCHEMA)):
        empty = queries.connect(tmp_path, (name,))
        assert [d[0] for d in empty.execute(f"SELECT * FROM {name}").description] == list(schema)
        if name.startswith("intl_"):  # in intl_fixture.sql, not fixture.sql
            continue
        assert [d[0] for d in con.execute(f"SELECT * FROM {name}").description] == list(schema)


def test_blank_check_films_lists_every_episode_with_its_opening(con):
    rows = queries.blank_check_films(con)
    assert [(r["episode"], r["title_id"]) for r in rows] == [
        ("101", "test_alpha"), ("102", "test_charlie"), ("103", "test_delta"), ("SF025", None),
        ("SF050", "test_charlie")]
    alpha, charlie, delta, tv, sf = rows
    assert (alpha["opening_weekend"], alpha["opening_rank"], alpha["opening_gross"], alpha["cume_nominal"]) == (
        date(1990, 1, 7), 1, 100, 300)
    assert (charlie["opening_weekend"], charlie["opening_rank"]) == (date(1991, 1, 6), 2)
    assert delta["opening_weekend"] is None and delta["cume_nominal"] == 1000  # a re-release only
    assert tv["title"] is None and tv["note"] == "Test Anthology"
    assert (sf["episode_share"], tv["episode_share"], delta["episode_share"]) == (1.0, 0.5, 1.0)


def test_blank_check_marks_list_matched_episodes_main_feed_first(con):
    assert [(r["title_id"], r["episode"], r["feed"]) for r in queries.blank_check_marks(con)] == [
        ("test_alpha", "101", "main"), ("test_charlie", "102", "main"), ("test_charlie", "SF050", "patreon"),
        ("test_delta", "103", "main")]


def test_game_plays_the_opening_weekend_with_hints(con):
    rows = queries.game(con, "test_charlie")
    assert [(r["rank"], r["title_id"], r["is_film"]) for r in rows] == [
        (1, "test_bravo", False), (2, "test_charlie", True)]
    bravo, charlie = rows
    assert bravo["weekend_end"] == date(1991, 1, 6) and bravo["opening_weekend"] == date(1991, 1, 6)
    assert (bravo["prev_weekend_end"], bravo["next_weekend_end"]) == (date(1990, 1, 14), date(1991, 1, 13))
    assert bravo["last_rank"] is None  # the chart before ended a year earlier, not last week
    assert (bravo["starring"], bravo["starring_ids"]) == (["Test Actor Eleven"], ["P11"])  # Ten, billed 5th, is past the top 4
    assert (bravo["directors"], bravo["director_ids"]) == (["Test Director Two"], ["P2"])
    assert (bravo["genres"], bravo["distributor"]) == ("Drama", "Imaginary Films")  # Mojo's genre first
    assert (bravo["tagline"], bravo["other_taglines"]) == ("A test tagline.", ["Another test tagline."])
    assert bravo["studios"] == "Test Studio One, Test Studio Two" and bravo["tmdb_id"] == 9001
    assert (charlie["genres"], charlie["tagline"], charlie["starring"]) == ("Comedy", None, ["Test Actor Twelve"])


def test_game_adds_the_film_below_the_top_places(con):
    assert [(r["rank"], r["is_film"]) for r in queries.game(con, "test_charlie", top_n=1)] == [(1, False), (2, True)]
    alpha = queries.game(con, "test_alpha")
    assert [(r["rank"], r["title_id"], r["title"]) for r in alpha] == [
        (1, "test_alpha", "Test Film Alpha"), (2, "bb_india", "Unmatched India Picture")]


def test_game_needs_an_opening_or_a_date(con):
    assert queries.game(con, "test_delta") == []
    assert queries.game(con, "test_echo") == []
    rows = queries.game(con, "test_delta", "1995-06-10")
    assert [(r["weekend_end"], r["rank"], r["is_film"], r["opening_weekend"]) for r in rows] == [
        (date(1995, 6, 4), 1, True, None)]
    assert [r["title_id"] for r in queries.game(con, "test_alpha", "1991-01-13")] == ["test_charlie", "test_bravo"]


def test_game_without_a_film_plays_the_weekend_asked_for(con):
    assert queries.game(con, None) == []
    rows = queries.game(con, None, "1991-01-13")
    assert [(r["title_id"], r["is_film"], r["opening_weekend"]) for r in rows] == [
        ("test_charlie", False, None), ("test_bravo", False, None)]
    # last week's chart (Jan 6 1991) ended 7 days before
    assert [(r["last_rank"], r["last_weekend_gross"]) for r in rows] == [(2, 50), (1, 200)]


# --- worldwide grosses --------------------------------------------------------------------------

def test_worldwide_film_lifetime_first_then_each_yearly_chart(con):
    rows = queries.worldwide_film(con, "test_delta")
    assert [(r["chart"], r["chart_year"], r["worldwide"]) for r in rows] == [
        ("lifetime", 1995, 5000), ("year", 1995, 4500)]
    rows = queries.worldwide_film(con, "test_alpha")
    assert [(r["chart_year"], r["title"], r["is_rounded"]) for r in rows] == [
        (1990, "Test Film Alpha", True), (1997, "Test Film Alpha Re-release", False)]
    assert queries.worldwide_film(con, "test_echo") == []


def test_worldwide_years_newest_first(con):
    assert [(r["year"], r["films"], r["matched"], r["is_rounded"]) for r in queries.worldwide_years(con)] == [
        (1997, 1, 1, False), (1995, 1, 1, False), (1991, 2, 2, True), (1990, 2, 1, True)]


def test_worldwide_year_biggest_first_with_unmatched_films(con):
    rows = queries.worldwide_year(con, 1990)
    assert [(r["rank"], r["title_id"], r["title"], r["worldwide"], r["domestic"], r["total"]) for r in rows] == [
        (1, "test_alpha", "Test Film Alpha", 900, 300, 2), (2, None, "Test Import Picture", 100, None, 2)]
    assert [r["rank"] for r in queries.worldwide_year(con, 1990, limit=1, offset=1)] == [2]
    assert queries.worldwide_year(con, 1989) == []


def test_worldwide_alltime_lifetime_else_the_yearly_sum(con):
    rows = queries.worldwide_alltime(con)
    assert [(r["rank"], r["title_id"], r["title"], r["worldwide"], r["basis"], r["charts"]) for r in rows] == [
        (1, "test_delta", "Test Film Delta", 5000, "lifetime", 1),
        (2, None, "Test Abroad Hit", 3000, "lifetime", 1),
        (3, "test_alpha", "Test Film Alpha", 1100, "yearly", 2),
        (4, "test_bravo", "Test Film Bravo", 1000, "yearly", 1),
        (5, "test_charlie", "Test Film Charlie", 450, "yearly", 1),
    ]
    assert rows[2]["domestic"] == 350 and rows[2]["international"] == 750 and rows[2]["is_rounded"] is True
    assert {r["total"] for r in rows} == {5}
    assert [r["rank"] for r in queries.worldwide_alltime(con, limit=2, offset=2)] == [3, 4]


# --- Phase 3: the trade papers' all-time lists ------------------------------------------------

def test_trade_lists_newest_first(con):
    rows = queries.trade_lists(con)
    assert [(str(r["list_date"]), r["list_title"], r["films"], r["further_down"], r["on_site"], r["smallest"],
             r["all_rentals"], r["whole_list"]) for r in rows] == [
        ("1980-01-02", "All-Time Test Grossers", 3, 0, 1, 100, True, True),
        # only its top typed in, and one film from further down (no rank, not counted in smallest)
        ("1970-01-07", "All-Time Test Champs", 1, 1, 1, 120, True, False),
        ("1965-01-06", "All-Time Test Champs", 1, 1, 0, 110, True, False),
        ("1960-01-06", "All-Time Test Champs", 1, 1, 0, 90, True, False),
    ]


def test_trade_list_links_only_films_with_a_page(con):
    rows = queries.trade_list(con, "Test Weekly", "1980-01-02")
    assert [(r["rank"], r["title"], r["amount_usd"], r["title_id"], r["film_title"], r["notes"]) for r in rows] == [
        (1, "Test Film Echo", 200, "test_echo", "Test Film Echo", None),
        (2, "Old Test Picture", 150, None, None, None),
        (3, "Test Film Kilo", 100, None, None, "Year as printed."),  # matched, but no page here
    ]
    assert queries.trade_list(con, "Test Weekly", "1980-01-03") == []
    assert queries.trade_list(con, "Other Weekly", "1980-01-02") == []
    # a film typed in from below the top comes after the ranked rows, with no rank
    assert [(r["rank"], r["title"], r["amount_usd"]) for r in queries.trade_list(con, "Test Weekly", "1970-01-07")] == [
        (1, "Test Film Echo", 120), (None, "Test Film Kilo", 45)]


def test_list_champions_runs_and_passes(con):
    rows = queries.list_champions(con)
    assert [(str(r["list_date"]), r["run"], r["title"], r["amount_usd"], r["title_id"], r["passed"], r["passed_id"])
            for r in rows] == [
        ("1960-01-06", 1, "Old Test Picture", 90, None, None, None),
        # unmatched, so told apart by the printed title: case and a leading "The" don't count
        ("1965-01-06", 1, "The Old Test Picture", 110, None, None, None),
        ("1970-01-07", 2, "Test Film Echo", 120, "test_echo", "The Old Test Picture", None),
        ("1980-01-02", 2, "Test Film Echo", 200, "test_echo", None, None),
    ]
    assert all(r["is_rental"] for r in rows)
    assert rows[2]["film_title"] == "Test Film Echo" and rows[2]["film_year"] == 1975


def test_list_champions_names_a_passed_film_by_its_page():
    c = duckdb.connect()
    c.execute("CREATE TABLE titles (title_id VARCHAR, title VARCHAR, year INTEGER)")
    c.execute("INSERT INTO titles VALUES ('test_a', 'The Test Film', 1950), ('test_b', 'Test Film Two', 1960)")
    c.execute("CREATE TABLE trade_lists (publication VARCHAR, list_date DATE, list_title VARCHAR, rank INTEGER, "
              "title VARCHAR, year INTEGER, amount_usd BIGINT, is_rental BOOLEAN, title_id VARCHAR, "
              "wikidata_qid VARCHAR, film_key VARCHAR)")
    c.execute("INSERT INTO trade_lists VALUES "
              "('Test Weekly', DATE '1960-01-06', 'Champs', 1, 'TEST FILM', 1950, 90, true, 'test_a', NULL, 'test_a'), "
              "('Test Weekly', DATE '1965-01-06', 'Champs', 1, 'Test Film Two', 1960, 110, true, 'test_b', NULL, "
              "'test_b')")
    rows = queries.list_champions(c)
    assert [(r["passed"], r["passed_id"]) for r in rows] == [(None, None), ("The Test Film", "test_a")]


def test_film_trade_lists_oldest_first(con):
    rows = queries.film_trade_lists(con, "test_echo")
    assert [(str(r["list_date"]), r["rank"], r["amount_usd"], r["films"], r["is_rental"], r["whole_list"])
            for r in rows] == [("1970-01-07", 1, 120, 1, True, False), ("1980-01-02", 1, 200, 3, True, True)]
    assert queries.film_trade_lists(con, "test_alpha") == []
    # films counts the ranked rows: a film from further down has no rank there
    assert [(str(r["list_date"]), r["rank"], r["amount_usd"], r["films"])
            for r in queries.film_trade_lists(con, "tt0000099")] == [
        ("1960-01-06", None, 50, 1), ("1965-01-06", None, 50, 1), ("1970-01-07", None, 45, 1),
        ("1980-01-02", 3, 100, 3)]


# --- Phase 3: re-release history before 1982 (film rentals) -----------------------------------

def test_rentals_leaderboard_carries_each_films_latest_figure(con):
    def board(day, **kw):
        return [(r["rank"], r["film_key"], r["title_id"], r["title"], r["amount_usd"], str(r["list_date"]),
                 r["list_rank"]) for r in queries.rentals_leaderboard(con, day, **kw)]
    assert board("1960-01-05") == []
    assert board("1960-01-06") == [
        (1, "oldtestpicture", None, "Old Test Picture", 90, "1960-01-06", 1),
        (2, "Q99", None, "Kilo", 50, "1960-01-06", None)]  # no page here: as printed
    # Kilo keeps 1965's figure; Echo comes in on 1970's list; Kilo's lower 1970 figure counts as printed
    assert board("1970-06-01") == [
        (1, "test_echo", "test_echo", "Test Film Echo", 120, "1970-01-07", 1),
        (2, "oldtestpicture", None, "The Old Test Picture", 110, "1965-01-06", 1),
        (3, "Q99", None, "Test Film Kilo", 45, "1970-01-07", None)]
    assert [r["amount_usd"] for r in queries.rentals_leaderboard(con, "1990-01-01")] == [200, 150, 100]


def test_rentals_leaderboard_compares_filters_and_pages(con):
    rows = queries.rentals_leaderboard(con, "1970-06-01", compare_to="1966-01-01")
    assert [(r["film_key"], r["prev_rank"]) for r in rows] == [("test_echo", None), ("oldtestpicture", 1), ("Q99", 2)]
    assert {r["matching"] for r in rows} == {3}
    # the year filter uses the page's year when there is one, else the printed year
    rows = queries.rentals_leaderboard(con, "1970-06-01", from_year=1955, compare_to="1966-01-01")
    assert [(r["rank"], r["all_time_rank"], r["film_key"], r["prev_rank"]) for r in rows] == [
        (1, 1, "test_echo", None), (2, 3, "Q99", 1)]
    assert [r["film_key"] for r in queries.rentals_leaderboard(con, "1970-06-01", to_year=1955)] == ["oldtestpicture"]
    one = queries.rentals_leaderboard(con, "1970-06-01", title_id="tt0000099")
    assert [(r["rank"], r["all_time_rank"], r["matching"]) for r in one] == [(1, 3, 1)]
    assert [r["film_key"] for r in queries.rentals_leaderboard(con, "1970-06-01", limit=1, offset=1)] == [
        "oldtestpicture"]


def test_film_rental_timeline_steps_on_list_dates(con):
    rows = queries.film_rental_timeline(con, "tt0000099")
    # 1965's list changes neither its rank nor its figure, so it has no row
    assert [(str(r["as_of"]), r["rank"], r["value"]) for r in rows] == [
        ("1960-01-06", 2, 50), ("1970-01-07", 3, 45), ("1980-01-02", 3, 100)]
    assert [(str(r["as_of"]), r["rank"]) for r in queries.film_rental_timeline(con, "test_echo")] == [
        ("1970-01-07", 1), ("1980-01-02", 1)]
    assert queries.film_rental_timeline(con, "test_alpha") == []


def test_film_rental_steps_one_row_per_new_figure(con):
    rows = queries.film_rental_steps(con, "tt0000099")
    assert [(str(r["list_date"]), r["list_rank"], r["amount_usd"], r["change"], r["repeats"],
             r["same_until"] and str(r["same_until"])) for r in rows] == [
        ("1960-01-06", None, 50, None, 1, "1965-01-06"),
        ("1970-01-07", None, 45, -5, 0, None),  # lower, as printed
        ("1980-01-02", 3, 100, 55, 0, None)]
    assert rows[0]["publication"] == "Test Weekly" and rows[2]["list_title"] == "All-Time Test Grossers"
    assert queries.film_rental_steps(con, "test_alpha") == []


def test_rental_queries_count_a_film_printed_twice_on_a_list_once():
    # Variety's 1980 list prints Annie Hall at $18,093,000 and again further down at $12,000,000
    c = duckdb.connect()
    c.execute("CREATE TABLE titles (title_id VARCHAR, title VARCHAR, year INTEGER)")
    c.execute("INSERT INTO titles VALUES ('test_a', 'Test Film A', 1970), ('test_b', 'Test Film B', 1971), "
              "('test_c', 'Test Film C', 1972)")
    c.execute("CREATE TABLE trade_lists (publication VARCHAR, list_date DATE, list_title VARCHAR, rank INTEGER, "
              "title VARCHAR, year INTEGER, amount_usd BIGINT, is_rental BOOLEAN, title_id VARCHAR, "
              "film_key VARCHAR)")
    c.execute("INSERT INTO trade_lists VALUES "
              "('Test Weekly', DATE '1979-01-03', 'Champs', 1, 'Test Film B', 1971, 50, true, 'test_b', 'test_b'), "
              "('Test Weekly', DATE '1980-01-09', 'Champs', 4, 'Film B', 1971, 60, true, 'test_b', 'test_b'), "
              "('Test Weekly', DATE '1980-01-09', 'Champs', 1, 'Test Film A', 1970, 100, true, 'test_a', 'test_a'), "
              "('Test Weekly', DATE '1980-01-09', 'Champs', 2, 'Test Film B', 1971, 90, true, 'test_b', 'test_b'), "
              "('Test Weekly', DATE '1980-01-09', 'Champs', 3, 'Test Film C', 1972, 80, true, 'test_c', 'test_c')")
    c.execute("ALTER TABLE trade_lists ADD COLUMN match_method VARCHAR")
    board = queries.rentals_leaderboard(c, "1980-06-01", compare_to="1979-06-01")
    assert [(r["rank"], r["film_key"], r["amount_usd"], r["list_rank"], r["prev_rank"], r["matching"])
            for r in board] == [(1, "test_a", 100, 1, None, 3), (2, "test_b", 90, 2, 1, 3),
                                (3, "test_c", 80, 3, None, 3)]
    steps = queries.film_rental_steps(c, "test_b")
    assert [(str(r["list_date"]), r["list_rank"], r["amount_usd"], r["change"]) for r in steps] == [
        ("1979-01-03", 1, 50, None), ("1980-01-09", 2, 90, 40)]
    timeline = queries.film_rental_timeline(c, "test_b")
    assert [(str(r["as_of"]), r["rank"], r["value"]) for r in timeline] == [
        ("1979-01-03", 1, 50), ("1980-01-09", 2, 90)]
    c.close()


def test_rentals_leaderboard_names_a_film_by_its_printings_not_linked_to_another():
    # Variety's 1980 list prints Airport 1975 as "Airport (1979)" (trade_list_titles.csv links it):
    # a film with no page here is named as last printed, leaving out such printings unless it has
    # no other
    c = duckdb.connect()
    c.execute("CREATE TABLE titles (title_id VARCHAR, title VARCHAR, year INTEGER)")
    c.execute("CREATE TABLE trade_lists (publication VARCHAR, list_date DATE, list_title VARCHAR, rank INTEGER, "
              "title VARCHAR, year INTEGER, amount_usd BIGINT, is_rental BOOLEAN, title_id VARCHAR, "
              "film_key VARCHAR, match_method VARCHAR)")
    c.execute("INSERT INTO trade_lists VALUES "
              "('Test Weekly', DATE '1979-01-03', 'Champs', 1, 'Test Film 1975', 1974, 50, true, NULL, 'Q1', "
              "'title_year'), "
              "('Test Weekly', DATE '1980-01-09', 'Champs', 1, 'Test Film', 1979, 50, true, NULL, 'Q1', 'same_as'), "
              "('Test Weekly', DATE '1980-01-09', 'Champs', 2, 'Test Fim', 1950, 40, true, NULL, 'film test', "
              "'same_as')")
    board = queries.rentals_leaderboard(c, "1980-06-01", from_year=1960)
    assert [(r["film_key"], r["title"], r["year"], str(r["list_date"])) for r in board] == [
        ("Q1", "Test Film 1975", 1974, "1980-01-09")]
    assert [(r["title"], r["year"]) for r in queries.rentals_leaderboard(c, "1980-06-01")] == [
        ("Test Film 1975", 1974), ("Test Fim", 1950)]
    c.close()


# --- studios -----------------------------------------------------------------------------------

def test_studio_totals_add_up_each_studios_releases_on_a_date(con):
    def board(day, measure="nominal"):
        return [(r["rank"], r["studio_id"], r["value"], r["films"], r["peers"])
                for r in queries.studio_totals(con, day, measure)]
    assert board("1989-12-31") == []
    assert board("1990-01-07") == [(1, "fictional-pictures", 100, 1, 2), (2, "imaginary-films", 60, 1, 2)]
    assert board("1991-01-06") == [(1, "fictional-pictures", 350, 2, 2), (2, "imaginary-films", 255, 2, 2)]
    assert board("1991-01-13") == [(1, "fictional-pictures", 600, 2, 2), (2, "imaginary-films", 455, 2, 2)]
    assert board("1995-06-04") == [(1, "imaginary-films", 1455, 3, 2), (2, "fictional-pictures", 600, 2, 2)]
    assert [(r["studio_id"], r["value"]) for r in queries.studio_totals(con, "1995-06-04", "cpi")] == [
        ("imaginary-films", pytest.approx(1142.5)), ("fictional-pictures", pytest.approx(720.0))]
    assert [(r["studio_id"], r["value"]) for r in queries.studio_totals(con, "1995-06-04", "admissions")] == [
        ("imaginary-films", pytest.approx(437.5)), ("fictional-pictures", pytest.approx(270.0))]


def test_studio_totals_count_a_grouped_name_toward_its_studio(con):
    imaginary = queries.studio_rank(con, "imaginary-films", "1995-06-04", "nominal")
    assert (imaginary["studio"], imaginary["names"], imaginary["rank"], imaginary["peers"]) == ("Imaginary Films", 2, 1, 2)
    assert queries.studio_rank(con, "nowhere-films", "1995-06-04", "nominal") is None
    assert queries.studio_rank(con, "fictional-pictures", "1991-01-13", "nominal")["rank"] == 1
    page2 = queries.studio_totals(con, "1995-06-04", "nominal", limit=1, offset=1)
    assert [r["studio_id"] for r in page2] == ["fictional-pictures"]


def test_studio_lists_the_names_it_charted_under_with_their_sources(con):
    rows = queries.studio(con, "imaginary-films")
    assert [(r["distributor"], r["releases"], r["first_weekend"], r["last_weekend"], r["source"]) for r in rows] == [
        ("Nowhere Films", 1, date(1990, 1, 7), date(1990, 1, 14), "A fictional citation, p. 3"),
        ("Imaginary Films", 2, date(1991, 1, 6), date(1995, 6, 4), None)]
    assert queries.studio(con, "no-such-studio") == []


def test_studio_releases_rank_its_releases_on_a_date(con):
    rows = queries.studio_releases(con, "imaginary-films", "1995-06-04", "nominal")
    assert [(r["rank"], r["release_id"], r["title"], r["distributor"], r["value"], r["matching"]) for r in rows] == [
        (1, "rel_delta", "Test Film Delta", "Imaginary Films", 1000, 3),
        (2, "rel_bravo", "Test Film Bravo", "Imaginary Films", 400, 3),
        (3, "rel_india", "Unmatched India Picture", "Nowhere Films", 55, 3)]
    assert (rows[0]["label"], rows[0]["is_rerelease"]) == ("Special Edition", True)
    early = queries.studio_releases(con, "imaginary-films", "1991-01-06", "nominal")
    assert [(r["release_id"], r["value"]) for r in early] == [("rel_bravo", 200), ("rel_india", 55)]
    assert [r["release_id"] for r in queries.studio_releases(con, "imaginary-films", "1995-06-04", "cpi",
                                                             limit=1, offset=1)] == ["rel_bravo"]


# --- production companies ---------------------------------------------------------------------

def test_company_totals_add_up_each_companys_films_on_a_date(con):
    def board(day, measure="nominal"):
        return [(r["rank"], r["company_id"], r["name"], r["value"], r["films"], r["peers"])
                for r in queries.company_totals(con, day, measure)]
    assert board("1981-12-31") == []
    assert board("1982-01-01") == [(1, "C2", "Test Productions Two", 250, 1, 1)]  # echo's baseline
    assert board("1990-01-07") == [(1, "C2", "Test Productions Two", 250, 1, 2),
                                   (2, "C1", "Test Productions One", 100, 1, 2)]
    assert board("1991-01-13") == [(1, "C1", "Test Productions One", 700, 2, 2),
                                   (2, "C2", "Test Productions Two", 650, 2, 2)]
    # A co-production (bravo) counts in full for both; golf never charted; charlie has no company.
    assert board("1995-06-04") == [(1, "C2", "Test Productions Two", 1650, 3, 3),
                                   (2, "C1", "Test Productions One", 700, 2, 3), (3, "C3", None, 120, 1, 3)]
    # Namesakes carry the years of their films (any date), to tell them apart.
    assert [(r["company_id"], r["first_year"], r["last_year"], r["shared_name"], r["same_years"])
            for r in queries.company_totals(con, "1995-06-04", "nominal")] == [
        ("C2", 1975, 1995, True, False), ("C1", 1990, 1996, True, False), ("C3", 1993, 1993, False, False)]
    assert [(r["company_id"], r["value"]) for r in queries.company_totals(con, "1995-06-04", "cpi")] == [
        ("C2", pytest.approx(1660.0)), ("C1", pytest.approx(810.0))]  # foxtrot has no CPI dollars
    assert queries.company_rank(con, "C1", "1995-06-04", "nominal")["rank"] == 2
    assert queries.company_rank(con, "C3", "1995-06-04", "cpi") is None
    assert [r["company_id"] for r in queries.company_totals(con, "1995-06-04", "nominal", limit=1, offset=1)] == ["C1"]


def test_company_and_its_films_on_a_date(con):
    assert [(r["company_id"], r["name"], r["films"], r["first_year"], r["last_year"], r["shared_name"],
             r["same_years"]) for r in queries.company(con, "C1")] == [
        ("C1", "Test Productions One", 3, 1990, 1996, True, False),  # then its namesakes
        ("C5", "Test Productions One", 1, 1996, 1996, True, True), ("C6", "Test Productions One", 1, 1996, 1996, True, True)]
    assert [r["company_id"] for r in queries.company(con, "C6")] == ["C6", "C1", "C5"]
    assert [(r["company_id"], r["shared_name"]) for r in queries.company(con, "C3")] == [("C3", False)]
    assert queries.company(con, "C9") == []
    rows = queries.company_films(con, "C2", "1995-06-04", "nominal")
    assert [(r["rank"], r["title_id"], r["value"], r["baseline"], r["baseline_is_rental"], r["matching"])
            for r in rows] == [(1, "test_delta", 1000, False, None, 3), (2, "test_bravo", 400, False, None, 3),
                               (3, "test_echo", 250, True, True, 3)]
    assert [(r["title_id"], r["value"]) for r in queries.company_films(con, "C1", "1990-01-07", "nominal")] == [
        ("test_alpha", 100)]
    assert [r["title_id"] for r in queries.company_films(con, "C2", "1995-06-04", "nominal", limit=1, offset=2)] == [
        "test_echo"]


def test_a_films_production_companies(con):
    assert [(r["company_id"], r["name"]) for r in queries.film_companies(con, "test_bravo")] == [
        ("C1", "Test Productions One"), ("C2", "Test Productions Two")]
    assert [(r["company_id"], r["name"], r["shared_name"]) for r in queries.film_companies(con, "test_foxtrot")] == [
        ("C3", None, False)]
    assert [(r["company_id"], r["first_year"], r["last_year"], r["same_years"])
            for r in queries.film_companies(con, "test_golf")] == [
        ("C1", 1990, 1996, False), ("C5", 1996, 1996, True), ("C6", 1996, 1996, True)]
    assert queries.film_companies(con, "test_charlie") == []


# --- genres -----------------------------------------------------------------------------------

def test_genre_totals_add_up_each_genres_films_on_a_date(con):
    def board(day, measure="nominal"):
        return [(r["rank"], r["genre_id"], r["name"], r["value"], r["films"], r["peers"])
                for r in queries.genre_totals(con, day, measure)]
    assert board("1981-12-31") == []
    assert board("1982-01-01") == [(1, "G2", "Test Drama", 250, 1, 1)]  # echo's baseline counts
    assert board("1990-01-07") == [(1, "G2", "Test Drama", 250, 1, 2), (2, "G1", "Test Comedy", 100, 1, 2)]
    assert board("1991-01-13") == [(1, "G1", "Test Comedy", 700, 2, 2), (2, "G2", "Test Drama", 650, 2, 2)]
    # bravo counts in full for both its genres; golf never charted; charlie has no genre.
    assert board("1995-06-04") == [(1, "G2", "Test Drama", 1650, 3, 3), (2, "G1", "Test Comedy", 700, 2, 3),
                                   (3, "G3", None, 120, 1, 3)]
    assert [(r["genre_id"], r["value"]) for r in queries.genre_totals(con, "1995-06-04", "cpi")] == [
        ("G2", pytest.approx(1660.0)), ("G1", pytest.approx(810.0))]  # foxtrot has no CPI dollars
    assert queries.genre_rank(con, "G1", "1995-06-04", "nominal")["rank"] == 2
    assert queries.genre_rank(con, "G3", "1995-06-04", "cpi") is None
    assert queries.genre_rank(con, "G4", "1995-06-04", "nominal") is None
    assert [r["genre_id"] for r in queries.genre_totals(con, "1995-06-04", "nominal", limit=1, offset=1)] == ["G1"]


def test_a_genre_and_its_films_on_a_date(con):
    g = queries.genre(con, "G2")
    assert (g["genre_id"], g["name"], g["films"], g["first_year"], g["last_year"]) == ("G2", "Test Drama", 3, 1975, 1995)
    g = queries.genre(con, "G4")
    assert (g["name"], g["films"], g["first_year"], g["last_year"]) == ("Test Western", 1, 1996, 1996)
    assert queries.genre(con, "G9") is None
    rows = queries.genre_films(con, "G2", "1995-06-04", "nominal")
    assert [(r["rank"], r["title_id"], r["value"], r["baseline"], r["baseline_is_rental"], r["matching"])
            for r in rows] == [(1, "test_delta", 1000, False, None, 3), (2, "test_bravo", 400, False, None, 3),
                               (3, "test_echo", 250, True, True, 3)]
    assert [(r["title_id"], r["value"]) for r in queries.genre_films(con, "G1", "1990-01-07", "nominal")] == [
        ("test_alpha", 100)]
    assert [r["title_id"] for r in queries.genre_films(con, "G2", "1995-06-04", "nominal", limit=1, offset=2)] == [
        "test_echo"]
    assert queries.genre_films(con, "G4", "1995-06-04", "nominal") == []


def test_a_films_genres(con):
    assert [(r["genre_id"], r["name"]) for r in queries.film_genres(con, "test_bravo")] == [
        ("G1", "Test Comedy"), ("G2", "Test Drama")]
    assert [(r["genre_id"], r["name"]) for r in queries.film_genres(con, "test_foxtrot")] == [("G3", None)]
    assert queries.film_genres(con, "test_charlie") == []


# --- franchises -------------------------------------------------------------------------------

def test_franchise_totals_rank_franchises_once_two_films_have_a_total(con):
    def board(day, measure="nominal"):
        return [(r["rank"], r["franchise_id"], r["name"], r["value"], r["films"], r["peers"])
                for r in queries.franchise_totals(con, day, measure)]
    assert board("1982-01-01") == []  # echo alone is a film, not a franchise
    assert board("1990-01-07") == [(1, "F1", "Test Saga", 350, 2, 1)]  # F2 has alpha alone
    assert board("1991-01-13") == [(1, "F2", "Test Duology", 700, 2, 2), (2, "F1", "Test Saga", 550, 2, 2)]
    # alpha counts in full for both of its franchises.
    assert board("1995-06-04") == [(1, "F1", "Test Saga", 1550, 3, 3), (2, "F2", "Test Duology", 700, 2, 3),
                                   (3, "F4", None, 420, 2, 3)]
    # In CPI dollars foxtrot has no value, so F4 has one film there and isn't ranked.
    assert [(r["franchise_id"], r["value"], r["films"]) for r in queries.franchise_totals(con, "1995-06-04", "cpi")] == [
        ("F1", pytest.approx(1750.0), 3), ("F2", pytest.approx(810.0), 2)]
    assert [(r["franchise_id"], r["first_year"], r["last_year"], r["shared_name"], r["same_years"])
            for r in queries.franchise_totals(con, "1995-06-04", "nominal")] == [
        ("F1", 1975, 1995, True, False), ("F2", 1990, 1991, False, False), ("F4", 1991, 1993, False, False)]
    assert queries.franchise_rank(con, "F2", "1995-06-04", "nominal")["rank"] == 2
    assert queries.franchise_rank(con, "F4", "1995-06-04", "cpi") is None
    assert queries.franchise_rank(con, "F3", "1995-06-04", "nominal") is None
    assert [r["franchise_id"] for r in queries.franchise_totals(con, "1995-06-04", "nominal", limit=1, offset=2)] == [
        "F4"]


def test_franchise_and_its_films_on_a_date(con):
    assert [(r["franchise_id"], r["name"], r["also"], r["films"], r["first_year"], r["last_year"], r["shared_name"],
             r["same_years"]) for r in queries.franchise(con, "F1")] == [
        ("F1", "Test Saga", "F9", 3, 1975, 1995, True, False),  # then its namesakes
        ("F3", "Test Saga", None, 2, 1996, 1997, True, True), ("F5", "Test Saga", None, 2, 1996, 1997, True, True)]
    assert [r["franchise_id"] for r in queries.franchise(con, "F5")] == ["F5", "F1", "F3"]
    assert [(r["franchise_id"], r["shared_name"]) for r in queries.franchise(con, "F4")] == [("F4", False)]
    assert queries.franchise(con, "F9") == []  # folded into F1: only its also column names it
    rows = queries.franchise_films(con, "F1", "1995-06-04", "nominal")
    assert [(r["rank"], r["title_id"], r["value"], r["baseline"], r["baseline_is_rental"], r["matching"])
            for r in rows] == [(1, "test_delta", 1000, False, None, 3), (2, "test_alpha", 300, False, None, 3),
                               (3, "test_echo", 250, True, True, 3)]
    assert [(r["title_id"], r["value"]) for r in queries.franchise_films(con, "F2", "1990-01-07", "nominal")] == [
        ("test_alpha", 100)]
    assert queries.franchise_films(con, "F3", "1995-06-04", "nominal") == []
    assert [r["title_id"] for r in queries.franchise_films(con, "F1", "1995-06-04", "nominal", limit=1, offset=1)] == [
        "test_alpha"]


def test_a_films_franchises_biggest_first(con):
    assert [(r["franchise_id"], r["name"], r["films"]) for r in queries.film_franchises(con, "test_alpha")] == [
        ("F1", "Test Saga", 3), ("F2", "Test Duology", 2)]
    assert [(r["franchise_id"], r["name"]) for r in queries.film_franchises(con, "test_charlie")] == [("F4", None)]
    assert [(r["franchise_id"], r["first_year"], r["last_year"], r["shared_name"], r["same_years"])
            for r in queries.film_franchises(con, "test_golf")] == [
        ("F3", 1996, 1997, True, True), ("F5", 1996, 1997, True, True)]
    assert queries.film_franchises(con, "bb_india") == []


def test_the_chart_and_film_pages_get_each_distributors_studio(con):
    assert [(r["distributor"], r["studio_id"]) for r in queries.weekend_chart(con, "1990-01-07")] == [
        ("Fictional Pictures", "fictional-pictures"), ("Nowhere Films", "imaginary-films")]
    assert queries.film(con, "test_bravo")["studio_id"] == "imaginary-films"
    assert queries.film(con, "test_echo")["studio_id"] is None
    assert [r["studio_id"] for r in queries.film_releases(con, "test_delta")] == ["imaginary-films"]


# --- record charts (testdata/records_fixture.sql; expected values in its header) -------------

@pytest.fixture()
def rcon():
    c = duckdb.connect()
    c.execute((QUERIES / "testdata" / "records_fixture.sql").read_text(encoding="utf-8"))
    queries.build_record_entries(c)
    yield c
    c.close()


def chart(rows: list[dict]) -> list[tuple]:
    return [(r["title_id"], r["rank"], pytest.approx(r["value"], abs=0.01)) for r in rows]


def test_records_rank_opening_weekends_on_a_date(rcon):
    rows = queries.records(rcon, "2019-07-21", "nominal", "opening")
    assert chart(rows) == [("rec_big", 1, 150e6), ("rec_wide", 2, 40e6), ("rec_old", 3, 20e6)]
    assert [r["long_weekend"] for r in rows] == [False, False, True]
    assert {r["matching"] for r in rows} == {3}
    assert [r["title_id"] for r in queries.records(rcon, "2019-07-10", "nominal", "opening")] == ["rec_big", "rec_old"]
    assert queries.records(rcon, "1985-05-26", "nominal", "opening") == []
    assert queries.records(rcon, "2019-07-21", "cpi", "opening", limit=1)[0]["value"] == pytest.approx(60e6)
    assert queries.records(rcon, "2019-07-21", "admissions", "opening", limit=1)[0]["value"] == pytest.approx(15e6)
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "opening", limit=1, offset=1)) == [("rec_wide", 2, 40e6)]


def test_records_split_by_rating_month_and_season(rcon):
    def ids(**kw):
        return [r["title_id"] for r in queries.records(rcon, "2019-07-21", "nominal", "opening", **kw)]

    assert ids(mpaa="R") == ["rec_big"]
    assert ids(month=7) == ["rec_big", "rec_wide"]
    assert ids(month=5) == ["rec_old"]
    assert ids(season="summer") == ["rec_big", "rec_wide", "rec_old"]
    assert ids(season="winter") == []
    assert queries.records(rcon, "2019-07-21", "nominal", "opening", mpaa="R")[0]["unrated"] == 0
    rcon.execute("UPDATE titles SET mpaa = NULL WHERE title_id = 'rec_wide'")
    queries.build_record_entries(rcon)
    assert [(r["title_id"], r["unrated"]) for r in queries.records(rcon, "2019-07-21", "nominal", "opening", mpaa="R")] \
        == [("rec_big", 1)]


def test_records_seasons_follow_box_office_mojos_dates(rcon):
    # Box Office Mojo's season pages (Wayback): "Holiday Season 2014 is November 7-January 1, 2015";
    # spring from the first Friday in March, summer from the first Friday in May through Labor Day
    # weekend, fall from the day after Labor Day weekend.
    opened = {"2015-01-02": "winter", "2016-01-01": "holiday", "2016-01-08": "winter", "2014-11-07": "holiday",
              "2014-10-31": "fall", "2015-03-06": "spring", "2015-02-27": "winter", "2015-05-01": "summer",
              "2015-09-07": "summer", "2015-09-08": "fall"}
    for i, day in enumerate(opened):
        rid = f"rel_s{i}"
        rcon.execute("INSERT INTO releases VALUES (?, 'rec_old', NULL, ?, 'Test Season', NULL, NULL, NULL, 1, false, "
                     "'bom_weekend', 'release_page')", [rid, day])
        rcon.execute("INSERT INTO snapshots VALUES (CAST(? AS DATE) + INTERVAL 2 DAY, ?, 'rec_old', 1, ?, 1000, ?, 1, "
                     "'wayback', NULL, false, NULL)", [day, rid, 1000 + i, 1000 + i])
    queries.build_record_entries(rcon)
    got = {}
    for season in ("winter", "spring", "summer", "fall", "holiday"):
        for r in queries.records(rcon, "2019-07-21", "nominal", "opening", season=season):
            if r["release_id"].startswith("rel_s"):
                got[opened_day(r)] = season
    assert got == opened


def opened_day(r: dict) -> str:
    return str(r["weekend_end"] - timedelta(days=2))


def test_records_nth_weekends(rcon):
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "weekend", "2")) == [
        ("rec_big", 1, 60e6), ("rec_wide", 2, 30e6), ("rec_old", 3, 10e6)]
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "weekend", "3")) == [("rec_big", 1, 30e6)]


def test_records_theater_charts_read_stat695data_weekends_whose_counts_are_settled(rcon):
    # rec_old's 1,850 on 1985-05-27 came from the archived chart; 1985-06-02 has a row with no count
    # that no chart settled, so its 900 is left out.
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "widest_opening")) == [
        ("rec_wide", 1, 4200), ("rec_big", 2, 4000), ("rec_old", 3, 1850)]
    widest = {day: chart(queries.records(rcon, day, "nominal", "widest"))
              for day in ("1985-06-02", "2019-07-10", "2019-07-14", "2019-07-21")}
    assert widest == {
        "1985-06-02": [("rec_old", 1, 1850)],
        "2019-07-10": [("rec_big", 1, 4000), ("rec_old", 2, 1850)],
        "2019-07-14": [("rec_wide", 1, 4200), ("rec_big", 2, 4100), ("rec_old", 3, 1850)],
        "2019-07-21": [("rec_wide", 1, 4300), ("rec_big", 2, 4100), ("rec_old", 3, 1850)],
    }
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "widest", mpaa="PG")) == [("rec_old", 1, 1850)]
    assert queries.records(rcon, "2019-07-21", "nominal", "widest", mpaa="G") == []
    # Once that row is settled (the chart lists the film with no count), the weekend counts.
    rcon.execute("UPDATE snapshots SET theaters_capture_url = 'https://web.archive.org/web/4/example.invalid/chart' "
                 "WHERE release_id = 'rel_gap'")
    queries.build_record_entries(rcon)
    assert (11_111.11, 1985) in [(round(r["value"], 2), r["weekend_end"].year)
                                 for r in queries.records(rcon, "2019-07-21", "nominal", "weekend_avg")]
    # Without its archived count, rec_old's opening is no theater figure at all.
    rcon.execute("UPDATE snapshots SET theaters = NULL, theaters_capture_url = NULL WHERE release_id = 'rel_old' "
                 "AND weeks = 1")
    queries.build_record_entries(rcon)
    assert [r["title_id"] for r in queries.records(rcon, "2019-07-21", "nominal", "widest_opening")] == [
        "rec_wide", "rec_big"]


def test_records_theater_averages_and_second_weekend_drops(rcon):
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "opening_avg")) == [
        ("rec_big", 1, 37500), ("rec_old", 2, 10810.81), ("rec_wide", 3, 9523.81)]
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "weekend_avg")) == [
        ("rec_big", 1, 37500), ("rec_big", 2, 14634.15), ("rec_old", 3, 10810.81), ("rec_wide", 4, 9523.81),
        ("rec_big", 5, 7692.31), ("rec_wide", 6, 6976.74)]
    for scale in ("600", "2500", "3000"):
        assert chart(queries.records(rcon, "2019-07-21", "nominal", "second_drop", scale)) == [
            ("rec_wide", 1, -0.25), ("rec_big", 2, -0.6)]
    assert queries.records(rcon, "2019-07-21", "nominal", "second_drop") == []


def test_theater_gaps_count_stat695data_weekends_left_out(rcon, con):
    assert queries.theater_gaps(rcon) == {"weekends": 1, "first_weekend": date(1985, 6, 2),
                                          "last_weekend": date(1985, 6, 2)}
    rcon.execute("UPDATE snapshots SET theaters_capture_url = 'https://web.archive.org/web/4/example.invalid/chart' "
                 "WHERE release_id = 'rel_gap'")
    assert queries.theater_gaps(rcon) == {"weekends": 0, "first_weekend": None, "last_weekend": None}
    assert queries.theater_gaps(con)["weekends"] == 0  # every stat695 row in fixture.sql has a count


def test_records_milestones_count_weekends(rcon):
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "fastest", "100")) == [
        ("rec_big", 1, 1), ("rec_wide", 2, 2)]
    # rel_back's one chart (weekend 1,773) starts past $100M: it doesn't say when it got there
    assert chart(queries.records(rcon, "2019-07-21", "cpi", "slowest", "100")) == [
        ("rec_wide", 1, 2), ("rec_big", 2, 1)]
    assert chart(queries.records(rcon, "2019-07-21", "nominal", "fastest", "300")) == [("rec_big", 1, 3)]
    assert queries.records(rcon, "2019-07-14", "nominal", "fastest", "300") == []


def test_records_daily_charts(rcon):
    def rec(chart, opt=None, day="2019-07-21", measure="nominal", **kw):
        return queries.records(rcon, day, measure, chart, opt, **kw)

    assert chart(rec("opening_day")) == [("rec_big", 1, 60e6), ("rec_wide", 2, 16e6)]
    assert [r["value"] for r in rec("opening_day", measure="cpi")] == [pytest.approx(24e6), pytest.approx(6.4e6)]
    assert rec("opening_day", measure="admissions")[0]["value"] == pytest.approx(6e6)
    assert [r["title_id"] for r in rec("opening_day", mpaa="R")] == ["rec_big"]
    assert [r["title_id"] for r in rec("opening_day", month=7)] == ["rec_big", "rec_wide"]
    assert [r["title_id"] for r in rec("opening_day", season="summer")] == ["rec_big", "rec_wide"]
    first = rec("opening_day")[0]
    assert (first["weekend_end"], first["weeks"], first["theaters"], first["total_gross"], first["long_weekend"]) == (
        date(2019, 7, 5), 1, 4000, 60_000_000, False)

    week = rec("opening_week")
    assert chart(week) == [("rec_big", 1, 190e6)]  # wide has five days
    assert (week[0]["weekend_end"], week[0]["weeks"], week[0]["weekend_gross"], week[0]["total_gross"]) == (
        date(2019, 7, 11), 7, 190_000_000, 190_000_000)

    days = rec("single_day")
    assert chart(days) == [
        ("rec_big", 1, 60e6), ("rec_big", 2, 50e6), ("rec_big", 3, 40e6), ("rec_big", 4, 22e6), ("rec_big", 5, 20e6),
        ("rec_big", 6, 18e6), ("rec_wide", 7, 16e6), ("rec_big", 8, 14e6), ("rec_wide", 8, 14e6), ("rec_big", 10, 11e6),
        ("rec_wide", 11, 10e6), ("rec_big", 12, 8e6), ("rec_big", 13, 7e6), ("rec_wide", 14, 5.1e6)]
    assert [r["is_estimate"] for r in days if r["weekend_end"] == date(2019, 7, 14)] == [True, False]
    assert [(r["title_id"], r["weekend_end"], r["weeks"]) for r in rec("day_of_week", "fri")] == [
        ("rec_big", date(2019, 7, 5), 1), ("rec_big", date(2019, 7, 12), 8), ("rec_wide", date(2019, 7, 12), 1)]
    assert chart(rec("day_of_week", "mon")) == [("rec_big", 1, 14e6)]  # wide's Monday is under $1M

    assert [chart(rec("fastest_days", m)) for m in ("100", "150", "200", "250", "300")] == [
        [("rec_big", 1, 2)], [("rec_big", 1, 3)], [("rec_big", 1, 8)], [("rec_big", 1, 10)], []]
    assert rec("fastest_days", "200")[0]["weekend_end"] == date(2019, 7, 12)

    # On 2019-07-10: big's opening day and its days so far; no opening week yet.
    assert chart(rec("opening_day", day="2019-07-10")) == [("rec_big", 1, 60e6)]
    assert rec("opening_week", day="2019-07-10") == []
    assert len(rec("single_day", day="2019-07-10")) == 6
    assert chart(rec("fastest_days", "150", day="2019-07-10")) == [("rec_big", 1, 3)]
    assert rec("opening_day", day="2019-07-04") == []


def test_film_records_list_each_chart_and_split(rcon):
    rows = queries.film_records(rcon, "rec_big", "2019-07-21", "nominal")
    got = {(r["chart"], r["opt"], r["split"], r["split_value"]): (r["rank"], r["entries"]) for r in rows}
    wider = {("widest_opening", None, "all", None), ("widest", None, "all", None)}  # wide, big and old
    second = wider | {("slowest", "100", "all", None), ("second_drop", "600", "all", None),
                      ("second_drop", "2500", "all", None), ("second_drop", "3000", "all", None)}
    assert {k for k, v in got.items() if v[0] == 2} == second
    assert {k: v for k, v in got.items() if v[0] != 1 or k[0] in ("opening", "weekend_avg")} == {
        **{k: (2, 3 if k in wider else 2) for k in second},
        ("opening", None, "all", None): (1, 3), ("opening", None, "mpaa", "R"): (1, 1),
        ("opening", None, "month", "7"): (1, 2), ("opening", None, "season", "summer"): (1, 3),
        ("weekend_avg", None, "all", None): (1, 6),
    }
    assert {k: v for k, v in got.items() if k[0] == "opening_day"} == {
        ("opening_day", None, "all", None): (1, 2), ("opening_day", None, "mpaa", "R"): (1, 1),
        ("opening_day", None, "month", "7"): (1, 2), ("opening_day", None, "season", "summer"): (1, 2)}
    assert got[("single_day", None, "all", None)] == (1, 14) and got[("day_of_week", "fri", "all", None)] == (1, 3)
    # 4 opening, 2 nth weekends, 4 widest, 2 averages, 3 drops, 10 milestones; and from the daily
    # grosses 4 opening days, an opening week, a single day, 7 days of the week, 4 milestones.
    assert len(rows) == 42
    assert [r["rank"] for r in rows] == sorted(r["rank"] for r in rows)
    assert {r["ties"] for r in rows} == {0}
    rcon.execute("INSERT INTO snapshots VALUES (DATE '2019-07-21', 'rel_wide', 'rec_wide', 2, 30000000, 4300, "
                 "150000000, 3, 'wayback', NULL, false, NULL)")
    queries.build_record_entries(rcon)
    tied = queries.film_records(rcon, "rec_big", "2019-07-21", "nominal")
    assert [(r["opt"], r["rank"], r["ties"]) for r in tied if r["chart"] == "weekend" and r["opt"] == "3"] == [("3", 1, 1)]
    best_avg = next(r for r in rows if r["chart"] == "weekend_avg")
    assert (best_avg["weeks"], best_avg["value"]) == (1, 37500)
    assert queries.film_records(rcon, "rec_wide", "2019-07-10", "nominal") == []


def test_film_records_agree_with_records(rcon):
    for title_id in ("rec_big", "rec_wide", "rec_old"):
        for day in ("1985-06-02", "2019-07-07", "2019-07-14", "2019-07-21"):
            for measure in queries.MEASURES:
                for r in queries.film_records(rcon, title_id, day, measure):
                    kw = {"mpaa": r["split_value"]} if r["split"] == "mpaa" else \
                        {"month": int(r["split_value"])} if r["split"] == "month" else \
                        {"season": r["split_value"]} if r["split"] == "season" else {}
                    mine = queries.records(rcon, day, measure, r["chart"], r["opt"], title_id=title_id, limit=1, **kw)
                    assert (mine[0]["rank"], mine[0]["matching"]) == (r["rank"], r["entries"]), (title_id, day, r)



# --- a day's chart and a film's day-by-day run (testdata/daily_fixture.sql; expected values in its header)

@pytest.fixture()
def dcon():
    c = duckdb.connect()
    c.execute((QUERIES / "testdata" / "daily_fixture.sql").read_text(encoding="utf-8"))
    yield c
    c.close()


def day_rows(rows: list[dict]) -> list[tuple]:
    return [(r["rank"], r["title_id"], r["gross"], r["last_rank"], r["yd_gross"], r["lw_gross"]) for r in rows]


def test_day_chart_ranks_a_days_grosses_with_the_day_before_and_a_week_before(dcon):
    rows = queries.day_chart(dcon, "2003-05-02")
    assert day_rows(rows) == [
        (1, "day_alpha", 20_000_000, None, None, None),
        (2, "day_bravo", 5_000_000, 1, 1_500_000, 10_000_000),
        (2, "day_charlie", 5_000_000, None, None, None)]
    assert {(r["day"], r["prev_day"], r["next_day"], r["first_day"], r["last_day"]) for r in rows} == {
        (date(2003, 5, 2), date(2003, 5, 1), date(2003, 5, 3), date(2003, 4, 25), date(2010, 8, 28))}
    alpha, bravo, _ = rows
    assert (alpha["day_num"], alpha["theaters"], alpha["to_date"], alpha["distributor"], alpha["studio_id"]) == (
        1, 3500, 20_000_000, "Fictional Pictures", "fictional-pictures")
    assert (bravo["day_num"], bravo["studio_id"], bravo["source"]) == (8, None, "old_daily")
    # charlie's Saturday is listed with no figure: it isn't on the chart, and isn't its Sunday's day before
    assert day_rows(queries.day_chart(dcon, "2003-05-03")) == [
        (1, "day_alpha", 25_000_000, 1, 20_000_000, None), (2, "day_bravo", 6_000_000, 2, 5_000_000, 12_000_000)]
    sunday = queries.day_chart(dcon, "2003-05-04")
    assert day_rows(sunday) == [(1, "day_alpha", 15_000_000, 1, 25_000_000, None), (2, "day_charlie", 1_000_000, None, None, None)]
    assert [(r["is_estimate"], r["holiday"]) for r in sunday] == [(True, "Test Day Off"), (None, "Test Day Off")]
    assert queries.day_chart(dcon, "2003-05-02")[0]["holiday"] is None


def test_day_chart_snaps_to_a_day_with_figures(dcon):
    later = queries.day_chart(dcon, "2003-05-10")
    assert {(r["day"], r["next_day"]) for r in later} == {(date(2003, 5, 4), date(2010, 8, 27))}
    first = queries.day_chart(dcon, "1999-01-01")
    assert [(r["day"], r["title_id"], r["prev_day"]) for r in first] == [(date(2003, 4, 25), "day_bravo", None)]
    [last] = queries.day_chart(dcon, "2026-01-01")
    assert (last["day"], last["title"], last["charted_title"], last["label"], last["yd_gross"], last["next_day"]) == (
        date(2010, 8, 28), "Test Day Charlie", "Test Day Charlie Again", "2010 Re-release", 500_000, None)


def test_day_chart_opens_on_the_latest_full_day(dcon):
    # the fixture's last day has one film after two: no date opens on the day before it
    rows = queries.day_chart(dcon, None)
    assert day_rows(rows) == [(1, "day_charlie", 500_000, None, None, None), (2, "day_delta", 200_000, None, None, None)]
    assert {(r["day"], r["next_day"], r["last_day"], r["full_day"]) for r in rows} == {
        (date(2010, 8, 27), date(2010, 8, 28), date(2010, 8, 28), date(2010, 8, 27))}
    # a date still snaps to the latest day before it, thin or not, and every chart names the full day
    [last] = queries.day_chart(dcon, "2026-01-01")
    assert (last["day"], last["full_day"]) == (date(2010, 8, 28), date(2010, 8, 27))
    assert {r["full_day"] for r in queries.day_chart(dcon, "2003-05-02")} == {date(2010, 8, 27)}


def test_day_chart_is_empty_without_daily_grosses(con):
    assert queries.day_chart(con, "2003-05-02") == []


def test_film_days_list_every_release_s_days_with_the_day_before_and_a_week_before(dcon, con):
    rows = queries.film_days(dcon, "day_charlie")
    assert [(r["day"], r["label"], r["day_num"], r["gross"], r["yd_gross"], r["lw_gross"], r["to_date"]) for r in rows] == [
        (date(2003, 5, 2), None, 1, 5_000_000, None, None, 5_000_000),
        (date(2003, 5, 4), None, 3, 1_000_000, None, None, 7_000_000),
        (date(2010, 8, 27), "2010 Re-release", 1, 500_000, None, None, 500_000),
        (date(2010, 8, 28), "2010 Re-release", 2, 600_000, 500_000, None, 1_100_000)]
    assert {r["release_id"] for r in rows} == {"rel_day_charlie", "rel_day_charlie2"}
    bravo = queries.film_days(dcon, "day_bravo")
    assert len(bravo) == 9
    friday = next(r for r in bravo if r["day"] == date(2003, 5, 2))
    assert (friday["yd_gross"], friday["lw_gross"], friday["theaters"], friday["capture_url"]) == (
        1_500_000, 10_000_000, 3100, "https://web.archive.org/web/1/example.invalid/bravo")
    [*_, sunday] = queries.film_days(dcon, "day_alpha")
    assert (sunday["is_estimate"], sunday["holiday"]) == (True, "Test Day Off")
    assert queries.film_days(dcon, "no_such_film") == []
    assert queries.film_days(con, "test_alpha") == []


# --- weekly #1s before 1982 ----------------------------------------------------------------

def test_weekly_ones_years_count_issues_films_and_empty_weeks(con):
    assert [(r["year"], r["issues"], r["films"], r["no_number_one"]) for r in queries.weekly_ones_years(con)] == [
        (1975, 4, 1, 1), (1976, 1, 1, 0)]


def test_weekly_ones_runs_break_on_a_week_with_no_number_one(con):
    rows = queries.weekly_ones(con, 1975)
    assert [(str(r["issue_date"]), r["title"], r["film_title"], r["run_week"]) for r in rows] == [
        ("1975-01-01", "Test Film Echo", "Test Film Echo", 1), ("1975-01-08", "Test Film Echo", "Test Film Echo", 2),
        ("1975-01-15", None, None, None), ("1975-01-22", "Test Film Echo", "Test Film Echo", 1)]
    unmatched = queries.weekly_ones(con, 1976)
    assert [(r["title"], r["title_id"], r["run_week"]) for r in unmatched] == [("Old Test Picture", None, 1)]
    assert queries.weekly_ones(con, 1990) == []


def test_film_weekly_ones_oldest_first(con):
    assert [str(r["issue_date"]) for r in queries.film_weekly_ones(con, "test_echo")] == [
        "1975-01-01", "1975-01-08", "1975-01-22"]
    assert queries.film_weekly_ones(con, "test_alpha") == []


# --- a film's overseas run and markets (testdata/intl_fixture.sql; expected values in its header) ----

@pytest.fixture()
def icon():
    c = duckdb.connect()
    c.execute((QUERIES / "testdata" / "intl_fixture.sql").read_text(encoding="utf-8"))
    yield c
    c.close()


def test_intl_fixture_matches_the_builds_schemas(icon):
    from boffo_etl.sources import international
    for name, schema in (("intl_markets", international.MARKETS_SCHEMA), ("intl_weekends", international.WEEKENDS_SCHEMA)):
        assert [d[0] for d in icon.execute(f"SELECT * FROM {name}").description] == list(schema)


def test_film_intl_weekends_lists_the_overseas_run_with_the_weekend_before(icon):
    rows = queries.film_intl_weekends(icon, "abroad_alpha")
    assert [(r["weekend_start"], r["label"], r["week"], r["rank"], r["weekend_gross"], r["lw_gross"], r["territories"],
             r["to_date"]) for r in rows] == [
        (date(2009, 12, 18), None, 1, 1, 100_000_000, None, 40, 100_000_000),
        (date(2009, 12, 25), None, 2, 1, 80_000_000, 100_000_000, 60, 250_000_000),
        (date(2010, 1, 1), None, 3, 2, 60_000_000, 80_000_000, 61, 240_000_000),
        (date(2010, 1, 15), None, 5, None, 10_000_000, None, 5, 260_000_000),
        (date(2012, 8, 24), "2012 Re-release", 1, 9, 5_000_000, None, 3, 20_000_000),
    ]
    assert rows[0]["weekend_end"] == date(2009, 12, 20)
    assert rows[0]["capture_url"] == "https://web.archive.org/web/1/example.invalid/alpha-wk"
    assert queries.film_intl_weekends(icon, "abroad_bravo") == []


def test_film_intl_markets_lists_each_releases_total_then_its_markets(icon):
    rows = queries.film_intl_markets(icon, "abroad_alpha")
    assert [(r["label"], r["country_code"], r["distributor"], r["opening"], r["total"], r["as_of"], r["is_final"])
            for r in rows] == [
        (None, "00", None, 100_000_000, 300_000_000, date(2010, 3, 1), False),
        (None, "UK", "Fox", 40_000_000, 120_000_000, None, True),
        (None, "FR", "Fox", 30_000_000, 90_000_000, date(2010, 2, 1), False),
        (None, "JP", "Fox", None, None, None, False),
        ("2012 Re-release", "00", None, None, 20_000_000, None, False),
        ("2012 Re-release", "DE", None, None, 20_000_000, None, False),
    ]
    assert rows[-1]["page"] == "weekend_page"
    assert queries.film_intl_markets(icon, "abroad_bravo") == []
    # From a title page: markets with no country code still follow the total.
    assert [(r["country"], r["total"]) for r in queries.film_intl_markets(icon, "abroad_charlie")] == [
        ("Foreign total", 70_000_000), ("Spain", 40_000_000), ("Peru", 30_000_000)]
