from __future__ import annotations

from datetime import date, datetime

import polars as pl

from boffo_etl import weekly_ones
from boffo_etl.manual import load_manual

from conftest import REAL_REPO_ROOT
from test_trade_lists import TITLES, wikidata_films


def week(issue: date, title: str | None, company: str | None = "M-G") -> dict:
    return {"publication": "Variety", "issue_date": issue, "chart_title": "National Boxoffice Survey",
            "title": title, "company": company, "headline": None, "page": 3, "source": "Cite",
            "source_url": "https://example.org", "notes": None if title else "No #1 named."}


def matched(rows, list_rows=None):
    out = weekly_ones.match_rows(rows, wikidata_films(), TITLES, list_rows)
    return [(r["title"], r["title_id"], r["match_method"], r["film_key"]) for r in out]


def test_weeks_match_films_released_around_the_issue():
    assert matched([
        week(date(1954, 8, 25), "7 Brides For 7 Brothers"),
        week(date(1952, 11, 5), "Snows of Kilimanjaro", "20th"),
        week(date(1947, 1, 22), None, None),
    ]) == [
        ("7 Brides For 7 Brothers", "tt0000001", "title_year", "Q1"),
        ("Snows of Kilimanjaro", "tt0000005", "title_year", "Q5"),
        (None, None, None, None),
    ]


def test_a_reissue_takes_the_film_an_all_time_list_row_of_the_same_words_is_matched_to():
    lists = pl.DataFrame([{"title": "Snow White", "title_id": "tt0000003", "wikidata_qid": "Q3"}])
    assert matched([week(date(1958, 3, 5), "Snow White", "BV")], lists) == [
        ("Snow White", "tt0000003", "same_title", "Q3")]


def test_an_unmatched_week_takes_the_film_of_the_same_run():
    # the same words and company as a matched week; a lone unmatched title keys on its words
    assert matched([
        week(date(1959, 12, 2), "Ben-Hur"),
        week(date(1962, 1, 3), "Ben-Hur"),
        week(date(1950, 1, 4), "Nothing Like It", "Par"),
    ]) == [
        ("Ben-Hur", "tt0000015", "title_year", "Q15"),
        ("Ben-Hur", "tt0000015", "same_run", "Q15"),
        ("Nothing Like It", None, "unmatched", "it like nothing"),
    ]


def test_committed_weeks_are_wednesdays_one_row_each():
    rows = load_manual(weekly_ones.CSV, REAL_REPO_ROOT / "data" / "manual")
    assert rows
    assert all(r["issue_date"].weekday() == 2 for r in rows)
    for r in rows:
        if r["source_url"].startswith("https://archive.org/details/sim_variety_"):
            # MHDL holds no volumes for Sep 1959 to Feb 1960; those weeks cite the Internet Archive's scans
            assert "1959-09-01" <= r["issue_date"].isoformat() <= "1960-02-29"
            assert "Internet Archive scan" in r["source"]
        else:
            assert r["source_url"].startswith("https://lantern.mediahist.org/catalog/variety")
    assert all(r["title"] or r["notes"] for r in rows)
    for r in rows:  # a week known from a later issue's survey cites that issue, and the notes say so
        day, month, year = r["source"].split(", ")[1].split()
        cited = datetime.strptime(f"{day} {month[:3]} {year}", "%d %b %Y").date()
        assert cited == r["issue_date"] or (0 < (cited - r["issue_date"]).days <= 21
                                            and r["notes"] and "cited here" in r["notes"])
