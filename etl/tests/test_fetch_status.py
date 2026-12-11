from __future__ import annotations

import csv
import json

import pytest

from boffo_etl import fetch_status, paths
from boffo_etl.sources import bom_weekend


def _weekends(build, statuses):
    with (build / fetch_status.WEEKENDS_CSV).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(bom_weekend.WEEKEND_COLUMNS)
        for i, status in enumerate(statuses, 1):
            w.writerow([f"2026W{i:02d}", "2026-01-04", status, "", "", "", 0, 0, "false", ""])


def _write(build, name, report):
    (build / name).write_text(json.dumps(report), encoding="utf-8")


@pytest.fixture
def done(repo):
    """data/build/ as a finished build leaves it."""
    build = paths.data_build()
    build.mkdir(parents=True)
    _weekends(build, ["ok", "ok", "no_capture", "empty_chart"])
    _write(build, "bom_weekend_report.json", {"statuses": {"ok": 2}})
    _write(build, "wikidata_report.json", {"snapshot": "2026-11", "stale_reason": None,
                                           "release_page_tt_lookup": {"asked": 3, "found": 1, "error": None}})
    _write(build, "cpi_report.json", {"fetch": {"stopped": None}})
    _write(build, "credits_report.json", {"month": "2026-11", "month_complete": True, "films": 10,
                                          "films_with_statements": 10, "fetch": {"stopped": None}})
    _write(build, "blank_check_report.json", {"week": "2026-W48", "this_week": True, "stale_reason": None})
    _write(build, "tmdb_report.json", {"token": True, "complete": True, "films": 10, "with_details": 10,
                                       "details_not_fetched": 0, "fetch": {"stopped": None}})
    _write(build, "worldwide_report.json", {"complete": True, "stopped": None, "pages": [
        {"page": "old 1989", "status": "ok"}, {"page": "lifetime lifetime-2", "status": "no_capture"}]})
    _write(build, "distributors_report.json", {"complete": True, "stopped": None, "names": [
        {"charted": "BV", "status": "ok"}, {"charted": "Tiny", "status": "no_page"}]})
    _write(build, "theaters_report.json", {"complete": True, "stopped": None, "first_unfetched": None,
                                           "statuses": {"complete": 3, "partial": 1, "no_capture": 1}})
    _write(build, "daily_report.json", {"complete": True, "stopped": None, "first_unfetched": None,
                                        "statuses": {"ok": 3, "no_capture": 1, "no_data": 1}})
    _write(build, "finals_report.json", {"complete": True, "stopped": None, "first_unfetched": None, "pages": [
        {"page": "1982 p1", "status": "ok"}, {"page": "1980 p1", "status": "no_capture"}]})
    _write(build, "first_runs_report.json", {"complete": True, "stopped": None, "first_unfetched": None,
                                             "status": {"found": 2, "no_figure": 3, "no_capture": 1}})
    return build


def test_a_finished_build_is_complete(done):
    assert fetch_status.unfinished() == []


def test_pending_and_failed_weekends_are_unfinished(done):
    _weekends(done, ["ok", "pending", "pending", "error", "unchecked", "no_capture"])
    [reason] = fetch_status.unfinished()
    assert reason == ("weekend charts: 4 weekends not fetched yet (1 error, 2 pending, 1 unchecked), "
                      "first 2026W02")


def test_a_credits_month_cut_short_is_unfinished(done):
    _write(done, "credits_report.json", {"month": "2026-11", "month_complete": False, "films": 10,
                                         "films_with_statements": 4, "fetch": {"stopped": "time budget"}})
    assert fetch_status.unfinished() == ["credits: month 2026-11 has statements for 4 of 10 films (time budget)"]


def test_stand_ins_and_failed_lookups_are_unfinished(done):
    _write(done, "wikidata_report.json", {"snapshot": "2026-10", "stale_reason": "HTTP 503",
                                          "release_page_tt_lookup": {"error": "timed out"}})
    _write(done, "cpi_report.json", {"fetch": {"stopped": "error: HTTP 429"}})
    assert fetch_status.unfinished() == [
        "wikidata: this month's snapshot couldn't be fetched, 2026-10 stood in (HTTP 503)",
        "wikidata: the IMDb id lookup failed (timed out)",
        "cpi: stopped fetching (error: HTTP 429)",
    ]


def test_a_stale_wiki_list_and_unfetched_hints_are_unfinished(done):
    _write(done, "blank_check_report.json", {"week": "2026-W47", "this_week": False, "stale_reason": "error: HTTP 503"})
    _write(done, "tmdb_report.json", {"token": True, "complete": False, "films": 10, "with_details": 4,
                                      "details_not_fetched": 6, "fetch": {"stopped": "time budget"}})
    assert fetch_status.unfinished() == [
        "blank_check: this week's film list couldn't be fetched, week 2026-W47 stood in (error: HTTP 503)",
        "tmdb: hints for 4 of 10 game films, 6 not fetched yet (time budget)",
    ]


def test_hints_without_a_token_leave_nothing_for_another_pass(done):
    _write(done, "tmdb_report.json", {"token": False, "complete": False, "films": 10, "with_details": 0,
                                      "details_not_fetched": 10, "fetch": {"stopped": "no TMDB_API_TOKEN"}})
    assert fetch_status.unfinished() == []


def test_a_step_that_didnt_run_is_unfinished(done):
    (done / fetch_status.WEEKENDS_CSV).unlink()
    (done / "cpi_report.json").unlink()
    assert fetch_status.unfinished() == [
        "no bom_weekend_weekends.csv: the weekend charts step didn't run",
        "no cpi_report.json: that step didn't run",
    ]


def test_main_writes_the_github_output(done, tmp_path, monkeypatch, capsys):
    out = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert fetch_status.main([]) == 0
    assert "complete, nothing left" in capsys.readouterr().out
    _weekends(done, ["pending"])
    assert fetch_status.main([]) == 0  # unfinished isn't an error
    assert "weekend charts: 1 weekend not fetched yet (1 pending), first 2026W01" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == "complete=true\ncomplete=false\n"


def test_unread_worldwide_pages_are_unfinished(done):
    _write(done, "worldwide_report.json", {"complete": False, "stopped": "time budget", "pages": [
        {"page": "old 1989", "status": "ok"}, {"page": "old 1990", "status": "not_fetched"},
        {"page": "new 2026", "status": "error"}, {"page": "lifetime lifetime-2", "status": "no_capture"}]})
    assert fetch_status.unfinished() == ["worldwide: 2 chart pages not read yet, first old 1990 (time budget)"]


def test_unread_distributor_names_are_unfinished(done):
    _write(done, "distributors_report.json", {"complete": False, "stopped": "time budget", "names": [
        {"charted": "BV", "status": "ok"}, {"charted": "TriS", "status": "not_fetched"},
        {"charted": "Tiny", "status": "no_page"}, {"charted": "Orion", "status": "error"}]})
    assert fetch_status.unfinished() == ["distributors: 2 abbreviations not spelled out yet, first TriS (time budget)"]


def test_unread_theater_charts_are_unfinished(done):
    _write(done, "theaters_report.json", {"complete": False, "stopped": "time budget", "first_unfetched": "1999-05-23",
                                          "statuses": {"complete": 900, "partial": 2, "not_fetched": 920, "error": 3}})
    assert fetch_status.unfinished() == [
        "theaters: 923 weekend charts not read yet for theater counts, first 1999-05-23 (time budget)"]


def test_unread_daily_pages_are_unfinished(done):
    _write(done, "daily_report.json", {"complete": False, "stopped": "time budget", "first_unfetched": "legacy:big",
                                       "statuses": {"ok": 900, "no_capture": 4, "not_fetched": 1200, "error": 2}})
    assert fetch_status.unfinished() == [
        "daily: 1202 releases not read yet for daily grosses {'not_fetched': 1200, 'error': 2}, first legacy:big "
        "(time budget)"]


def test_unread_yearly_charts_are_unfinished(done):
    _write(done, "finals_report.json", {"complete": False, "stopped": "time budget", "first_unfetched": "1990 p3",
                                        "pages": [{"page": "1990 p2", "status": "ok"},
                                                  {"page": "1990 p3", "status": "not_fetched"},
                                                  {"page": "1991 p1", "status": "error"}]})
    assert fetch_status.unfinished() == [
        "finals: 2 yearly chart pages not read yet for final totals, first 1990 p3 (time budget)"]
