"""M6: the site's ranking SQL, run from Python against the same Parquet.

The queries live in ``site/src/queries/*.sql`` and the browser runs the identical text in
DuckDB-WASM. Both sides pass parameters by position (``$1``, ``$2``...), in the order each file's
header documents; ``site/src/queries/index.ts`` mirrors these wrappers. The Python duckdb
package is pinned to the engine the pinned DuckDB-WASM bundles (``engine.json``), and tests
check that both report the same ``SELECT version()``.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb

# The code checkout's queries, not BOFFO_REPO_ROOT's: that may point at a data-only directory.
SQL_DIR = Path(__file__).resolve().parents[2] / "site" / "src" / "queries"
TABLES = ("titles", "releases", "snapshots", "title_cume", "credits", "people", "cpi", "blank_check",
          "film_info", "worldwide", "trade_lists", "release_cume", "studios", "companies", "title_companies",
          "genres", "title_genres", "franchises", "title_franchises", "ticket_prices", "daily", "weekly_ones",
          "intl_markets", "intl_weekends")
MEASURES = ("nominal", "cpi", "admissions")
# The actor rollup rule (person_totals.sql): the films whose Wikipedia Starring list names the actor,
# and for a film with no Starring list, its top FALLBACK_BILLED billed.
FALLBACK_BILLED = 10


def sql(name: str) -> str:
    return (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")


def engine() -> dict:
    """The pinned DuckDB-WASM version and the engine version it bundles."""
    return json.loads((SQL_DIR / "engine.json").read_text(encoding="utf-8"))


def optional_tables() -> dict[str, str]:
    """Tables a build may not have published yet: name -> the CREATE TABLE for an empty one."""
    return json.loads((SQL_DIR / "optional_tables.json").read_text(encoding="utf-8"))["tables"]


def connect(data_dir: Path, tables: tuple[str, ...] = TABLES) -> duckdb.DuckDBPyConnection:
    """An in-memory connection with a view per Parquet table, named as the queries expect. An
    optional table (optional_tables.json) that isn't there is created empty, as the site does."""
    con = duckdb.connect()
    optional = optional_tables()
    for name in tables:
        file = Path(data_dir) / f"{name}.parquet"
        if name in optional and not file.is_file():
            con.execute(optional[name])
            continue
        path = file.as_posix().replace("'", "''")
        con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{path}')")
    return con


def run(con: duckdb.DuckDBPyConnection, name: str, params: list) -> list[dict]:
    cur = con.execute(sql(name), params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _day(d: date | str) -> str:
    return d.isoformat() if isinstance(d, date) else d


def _maybe_day(d: date | str | None) -> str | None:
    return None if d is None else _day(d)


def leaderboard(con, as_of: date | str, measure: str, limit: int = 100, offset: int = 0,
                from_year: int | None = None, to_year: int | None = None,
                title_id: str | None = None, compare_to: date | str | None = None,
                rentals_out: bool = False) -> list[dict]:
    return run(con, "leaderboard", [_day(as_of), measure, limit, offset, from_year, to_year, title_id,
                                    _maybe_day(compare_to), rentals_out])


def champions(con, measure: str, from_year: int | None = None, to_year: int | None = None) -> list[dict]:
    return run(con, "champions", [measure, from_year, to_year])


def latest_date(con) -> date | None:
    return run(con, "latest_date", [])[0]["as_of"]


def showdown(con, title_ids: list[str], measure: str) -> list[dict]:
    return run(con, "showdown", [",".join(title_ids), measure])


def film_rank_timeline(con, title_id: str, measure: str) -> list[dict]:
    return run(con, "film_rank_timeline", [title_id, measure])


def person_totals(con, as_of: date | str, role: str, measure: str, fallback_billed: int = FALLBACK_BILLED,
                  limit: int = 100, offset: int = 0, person_id: str | None = None) -> list[dict]:
    return run(con, "person_totals", [_day(as_of), role, measure, fallback_billed, limit, offset, person_id])


def person_rank(con, person_id: str, as_of: date | str, role: str, measure: str,
                fallback_billed: int = FALLBACK_BILLED) -> dict | None:
    rows = person_totals(con, as_of, role, measure, fallback_billed, limit=1, person_id=person_id)
    return rows[0] if rows else None


def studio_totals(con, as_of: date | str, measure: str, limit: int = 100, offset: int = 0,
                  studio_id: str | None = None) -> list[dict]:
    return run(con, "studio_totals", [_day(as_of), measure, limit, offset, studio_id])


def studio_rank(con, studio_id: str, as_of: date | str, measure: str) -> dict | None:
    rows = studio_totals(con, as_of, measure, limit=1, studio_id=studio_id)
    return rows[0] if rows else None


def studio(con, studio_id: str) -> list[dict]:
    return run(con, "studio", [studio_id])


def studio_releases(con, studio_id: str, as_of: date | str, measure: str, limit: int = 100,
                    offset: int = 0) -> list[dict]:
    return run(con, "studio_releases", [studio_id, _day(as_of), measure, limit, offset])


def company_totals(con, as_of: date | str, measure: str, limit: int = 100, offset: int = 0,
                   company_id: str | None = None) -> list[dict]:
    return run(con, "company_totals", [_day(as_of), measure, limit, offset, company_id])


def company_rank(con, company_id: str, as_of: date | str, measure: str) -> dict | None:
    rows = company_totals(con, as_of, measure, limit=1, company_id=company_id)
    return rows[0] if rows else None


def company(con, company_id: str) -> list[dict]:
    """The company, then its namesakes (company.sql)."""
    return run(con, "company", [company_id])


def company_films(con, company_id: str, as_of: date | str, measure: str, limit: int = 100,
                  offset: int = 0) -> list[dict]:
    return run(con, "company_films", [company_id, _day(as_of), measure, limit, offset])


def film_companies(con, title_id: str) -> list[dict]:
    return run(con, "film_companies", [title_id])


def genre_totals(con, as_of: date | str, measure: str, limit: int = 100, offset: int = 0,
                 genre_id: str | None = None) -> list[dict]:
    return run(con, "genre_totals", [_day(as_of), measure, limit, offset, genre_id])


def genre_rank(con, genre_id: str, as_of: date | str, measure: str) -> dict | None:
    rows = genre_totals(con, as_of, measure, limit=1, genre_id=genre_id)
    return rows[0] if rows else None


def genre(con, genre_id: str) -> dict | None:
    rows = run(con, "genre", [genre_id])
    return rows[0] if rows else None


def genre_films(con, genre_id: str, as_of: date | str, measure: str, limit: int = 100,
                offset: int = 0) -> list[dict]:
    return run(con, "genre_films", [genre_id, _day(as_of), measure, limit, offset])


def film_genres(con, title_id: str) -> list[dict]:
    return run(con, "film_genres", [title_id])


def franchise_totals(con, as_of: date | str, measure: str, limit: int = 100, offset: int = 0,
                     franchise_id: str | None = None) -> list[dict]:
    return run(con, "franchise_totals", [_day(as_of), measure, limit, offset, franchise_id])


def franchise_rank(con, franchise_id: str, as_of: date | str, measure: str) -> dict | None:
    rows = franchise_totals(con, as_of, measure, limit=1, franchise_id=franchise_id)
    return rows[0] if rows else None


def franchise(con, franchise_id: str) -> list[dict]:
    """The franchise, then its namesakes (franchise.sql)."""
    return run(con, "franchise", [franchise_id])


def franchise_films(con, franchise_id: str, as_of: date | str, measure: str, limit: int = 100,
                    offset: int = 0) -> list[dict]:
    return run(con, "franchise_films", [franchise_id, _day(as_of), measure, limit, offset])


def film_franchises(con, title_id: str) -> list[dict]:
    return run(con, "film_franchises", [title_id])


def weekend_chart(con, on_date: date | str) -> list[dict]:
    return run(con, "weekend_chart", [_day(on_date)])


def day_chart(con, on_date: date | str | None) -> list[dict]:
    """One day's chart from the daily grosses, biggest first (day_chart.sql); None for the latest full day."""
    return run(con, "day_chart", [_maybe_day(on_date)])


def film_days(con, title_id: str) -> list[dict]:
    """A film's daily grosses, every release that has them, oldest first (film_days.sql)."""
    return run(con, "film_days", [title_id])


def film_intl_weekends(con, title_id: str) -> list[dict]:
    """A film's overseas run, weekend by weekend, every release that has one (film_intl_weekends.sql)."""
    return run(con, "film_intl_weekends", [title_id])


def film_intl_markets(con, title_id: str) -> list[dict]:
    """A film's overseas markets, each release's Foreign total first (film_intl_markets.sql)."""
    return run(con, "film_intl_markets", [title_id])


def cpi_factor(con, on_date: date | str) -> dict | None:
    rows = run(con, "cpi_factor", [_day(on_date)])
    return rows[0] if rows else None


# M7: the site's pages. Not ranking SQL, but shared the same way so both engines check it.

def film(con, title_id: str) -> dict | None:
    rows = run(con, "film", [title_id])
    return rows[0] if rows else None


def film_credits(con, title_id: str) -> list[dict]:
    return run(con, "film_credits", [title_id])


def film_releases(con, title_id: str) -> list[dict]:
    return run(con, "film_releases", [title_id])


def film_weekends(con, title_id: str) -> list[dict]:
    return run(con, "film_weekends", [title_id])


def person(con, person_id: str) -> dict | None:
    rows = run(con, "person", [person_id])
    return rows[0] if rows else None


def filmography(con, person_id: str, as_of: date | str, measure: str,
                fallback_billed: int = FALLBACK_BILLED) -> list[dict]:
    return run(con, "filmography", [person_id, _day(as_of), measure, fallback_billed])


def browse_films(con, letter: str, limit: int = 100, offset: int = 0) -> list[dict]:
    return run(con, "browse_films", [letter, limit, offset])


def build_search_index(con) -> None:
    """CREATE the search_index table search() reads (the browser builds it once, the same way)."""
    con.execute(sql("search_index"))


def search(con, text: str, limit: int = 8) -> list[dict]:
    return run(con, "search", [text, limit])


# --- record charts (Box Office Mojo's kinds of chart that weekend charts can answer) ----------

def build_record_entries(con) -> None:
    """CREATE the record_entries table records() and film_records() read (the browser builds it
    once, the same way)."""
    con.execute(sql("record_entries"))


def records(con, as_of: date | str, measure: str, chart: str, opt: str | None = None,
            mpaa: str | None = None, month: int | None = None, season: str | None = None,
            limit: int = 100, offset: int = 0, title_id: str | None = None) -> list[dict]:
    return run(con, "records", [_day(as_of), measure, chart, opt, mpaa, month, season, limit, offset, title_id])


def film_records(con, title_id: str, as_of: date | str, measure: str) -> list[dict]:
    return run(con, "film_records", [title_id, _day(as_of), measure])


def theater_gaps(con) -> dict:
    return run(con, "theater_gaps", [])[0]


# --- the Data checks page (/about/checks) ---------------------------------------------------

def checks_summary(con) -> dict:
    return run(con, "checks_summary", [])[0]


def checks_missing_weekends(con) -> list[dict]:
    return run(con, "checks_missing_weekends", [])


def checks_totals_backward(con) -> list[dict]:
    return run(con, "checks_totals_backward", [])


def checks_unmatched(con, limit: int = 100) -> list[dict]:
    return run(con, "checks_unmatched", [limit])


# --- Blank Check mode and the Box Office Game -----------------------------------------------

def blank_check_films(con) -> list[dict]:
    return run(con, "blank_check_films", [])


def blank_check_marks(con) -> list[dict]:
    return run(con, "blank_check_marks", [])


GAME_TOP = 10  # the Box Office Game names the top ten (site/src/queries/index.ts GAME_TOP)


def game(con, title_id: str | None, on_date: date | str | None = None, top_n: int = GAME_TOP) -> list[dict]:
    return run(con, "game", [title_id, _maybe_day(on_date), top_n])


# --- worldwide grosses (archived Box Office Mojo worldwide charts) -------------------------------

def worldwide_film(con, title_id: str) -> list[dict]:
    return run(con, "worldwide_film", [title_id])


def worldwide_years(con) -> list[dict]:
    return run(con, "worldwide_years", [])


def worldwide_year(con, year: int, limit: int = 100, offset: int = 0) -> list[dict]:
    return run(con, "worldwide_year", [year, limit, offset])


def worldwide_alltime(con, limit: int = 100, offset: int = 0) -> list[dict]:
    return run(con, "worldwide_alltime", [limit, offset])


# --- Phase 3: the trade papers' all-time lists ------------------------------------------------

def trade_lists(con) -> list[dict]:
    return run(con, "trade_lists", [])


def trade_list(con, publication: str, list_date: date | str) -> list[dict]:
    return run(con, "trade_list", [publication, str(list_date)])


def film_trade_lists(con, title_id: str) -> list[dict]:
    return run(con, "film_trade_lists", [title_id])


def weekly_ones_years(con) -> list[dict]:
    return run(con, "weekly_ones_years", [])


def weekly_ones(con, year: int) -> list[dict]:
    return run(con, "weekly_ones", [year])


def film_weekly_ones(con, title_id: str) -> list[dict]:
    return run(con, "film_weekly_ones", [title_id])


def list_champions(con) -> list[dict]:
    return run(con, "list_champions", [])


def rentals_leaderboard(con, as_of: date | str, limit: int = 100, offset: int = 0,
                        from_year: int | None = None, to_year: int | None = None,
                        title_id: str | None = None, compare_to: date | str | None = None) -> list[dict]:
    return run(con, "rentals_leaderboard", [_day(as_of), limit, offset, from_year, to_year, title_id,
                                            _maybe_day(compare_to)])


def film_rental_timeline(con, title_id: str) -> list[dict]:
    return run(con, "film_rental_timeline", [title_id])


def film_rental_steps(con, title_id: str) -> list[dict]:
    return run(con, "film_rental_steps", [title_id])
