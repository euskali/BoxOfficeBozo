"""Golden tests for the daily record charts: the ranking SQL on the real built daily grosses.

PR CI has no data, so these skip there; the CI data build (build-data.yml) sets BOFFO_REQUIRE_DATA=1
and runs them before every deploy. A film the daily step hasn't read yet (another pass reads it:
data/build/daily_releases.csv) is skipped; one it read must match. Each expected fact cites where
it comes from (read Dec 2026), and a figure is checked to the $0.1 million the source rounds to:

- Spider-Man opened on Friday 3 May 2002 with a record opening day of $39.4 million and had
  $114.8 million by Sunday 5 May, the fastest film to $100 million (Harry Potter and the
  Sorcerer's Stone and The Phantom Menace had taken five days): HISTORY.com, "Spider-Man becomes
  first movie to top $100 million in opening weekend"
  (https://www.history.com/this-day-in-history/may-5/spider-man-is-first-movie-to-top-100-million-in-opening-weekend).
  Screen Daily, "Spider-Man 2 smashes opening day records", 2 Jul 2004, gives the same $39.4m
  (https://www.screendaily.com/spider-man-2-smashes-opening-day-records/4019289.article).
- Star Wars: The Force Awakens had the "biggest Friday, opening, and single day ($119.1 million)"
  on Friday 18 Dec 2015: The Walt Disney Company, "Star Wars: The Force Awakens Crosses $1 Billion
  at Light Speed", 28 Dec 2015
  (https://thewaltdisneycompany.com/news/star-wars-the-force-awakens-crosses-1-billion-at-light-speed/).
- Avengers: Endgame opened on Friday 26 Apr 2019 "on a record $157.5m for new single day and
  Friday marks": Screen Daily, "'Avengers: Endgame' smashes North American opening weekend record
  on $357m (update)", 28 Apr 2019
  (https://www.screendaily.com/box-office/avengers-endgame-smashes-north-american-opening-weekend-record-on-357m-update/5138841.article).
"""

from __future__ import annotations

import csv
from datetime import date

import duckdb
import pytest

from boffo_etl import paths, queries
from boffo_etl.sources import daily
from test_data_m3 import _require

SPIDER_MAN, TFA, ENDGAME = "tt0145487", "tt2488496", "tt4154796"


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    for name in queries.TABLES:
        path = _require(paths.site_data() / f"{name}.parquet").as_posix().replace("'", "''")
        c.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet('{path}')")
    queries.build_record_entries(c)
    yield c
    c.close()


@pytest.fixture(scope="module")
def statuses() -> dict[str, str]:
    """The daily step's status for each release (daily_releases.csv)."""
    with _require(paths.data_build() / daily.RELEASES_CSV).open(newline="", encoding="utf-8") as fh:
        return {r["release_id"]: r["status"] for r in csv.DictReader(fh)}


def first_run(con, statuses: dict[str, str], title_id: str) -> str:
    """The film's first release, skipping the test while the daily step hasn't read it yet."""
    [(release_id,)] = con.execute("SELECT release_id FROM releases WHERE title_id = ? AND NOT is_rerelease "
                                  "ORDER BY first_weekend LIMIT 1", [title_id]).fetchall()
    status = statuses.get(release_id)
    if status in daily.RETRY:
        pytest.skip(f"{release_id}'s daily grosses aren't read yet ({status}): another pass reads them")
    assert status == daily.OK, f"{release_id}: {status}"
    return release_id


def top(con, as_of: date, chart: str, opt: str | None = None) -> dict:
    return queries.records(con, as_of, "nominal", chart, opt, limit=1)[0]


def millions(value: float) -> float:
    return round(value / 1e6, 1)


def test_spider_man_sets_the_opening_day_mark_and_is_fastest_to_100m(con, statuses):
    first_run(con, statuses, SPIDER_MAN)
    day1 = top(con, date(2002, 5, 3), "opening_day")
    assert (day1["title_id"], day1["weekend_end"], millions(day1["value"])) == (SPIDER_MAN, date(2002, 5, 3), 39.4)
    [fastest] = queries.records(con, date(2002, 5, 5), "nominal", "fastest_days", "100", title_id=SPIDER_MAN)
    assert (fastest["value"], fastest["weekend_end"]) == (3, date(2002, 5, 5))


def test_spider_man_tops_its_opening_days_chart_and_its_run_reaches_114_8m_by_sunday(con, statuses):
    """The day chart (day_chart.sql) and the film's day-by-day run (film_days.sql): Spider-Man's
    record $39.4 million opening day on Friday 3 May 2002, and $114.8 million by Sunday 5 May
    (HISTORY.com, cited above)."""
    release_id = first_run(con, statuses, SPIDER_MAN)
    best = queries.day_chart(con, date(2002, 5, 3))[0]
    assert (best["title_id"], best["release_id"], best["day"], best["rank"], best["day_num"], millions(best["gross"])) == (
        SPIDER_MAN, release_id, date(2002, 5, 3), 1, 1, 39.4)
    run = {r["day"]: r for r in queries.film_days(con, SPIDER_MAN) if r["release_id"] == release_id}
    friday, sunday = run[date(2002, 5, 3)], run[date(2002, 5, 5)]
    assert (friday["day_num"], millions(friday["gross"]), friday["yd_gross"]) == (1, 39.4, None)
    assert (sunday["day_num"], millions(sunday["to_date"])) == (3, 114.8)


def test_the_force_awakens_has_the_biggest_friday_opening_and_single_day_of_2015(con, statuses):
    first_run(con, statuses, TFA)
    for chart, opt in (("opening_day", None), ("single_day", None), ("day_of_week", "fri")):
        best = top(con, date(2015, 12, 18), chart, opt)
        assert (best["title_id"], best["weekend_end"], millions(best["value"])) == (TFA, date(2015, 12, 18), 119.1), chart


def test_endgame_sets_new_single_day_and_friday_marks(con, statuses):
    first_run(con, statuses, ENDGAME)
    for chart, opt in (("opening_day", None), ("single_day", None), ("day_of_week", "fri")):
        best = top(con, date(2019, 4, 26), chart, opt)
        assert (best["title_id"], best["weekend_end"], millions(best["value"])) == (ENDGAME, date(2019, 4, 26), 157.5), chart
        before = top(con, date(2019, 4, 25), chart, opt)
        assert before["value"] < best["value"], chart  # a new mark: bigger than any day before it


def test_the_daily_charts_start_in_2002(con):
    """The daily grosses are of releases that opened in 2002 or later (daily.DAILY_FROM), so every
    daily chart is empty on the last day of 2001. An old release that charted again later (Shrek's
    original release, on a weekend chart in Dec 2024) has a page listing its whole run from 2001:
    only the days of its later run count."""
    for chart, opt in (("opening_day", None), ("opening_week", None), ("single_day", None),
                       ("day_of_week", "fri"), ("fastest_days", "100")):
        assert queries.records(con, date(2001, 12, 31), "nominal", chart, opt, limit=5) == [], chart
