from __future__ import annotations

import json
from datetime import date, timedelta

import polars as pl
import pytest

from boffo_etl import checks
from boffo_etl.build import PUBLISHED_SNAPSHOT_SCHEMA
from boffo_etl.sources.stat695 import RELEASE_SCHEMA, SNAPSHOT_SCHEMA


def test_clean_repo_exits_zero(repo, capsys):
    assert checks.main([]) == 0
    assert "no built tables yet (data is built in CI)" in capsys.readouterr().out


def test_invalid_manual_csv_exits_one(repo, capsys):
    (repo / "data" / "manual" / "ticket_prices.csv").write_text(
        "year,avg_price_usd,source,source_url,notes\n1990,4.2,TODO,,\n", encoding="utf-8"
    )
    assert checks.main([]) == 1
    assert "placeholder" in capsys.readouterr().out


def test_lists_parquet_row_counts(repo, capsys):
    out = repo / "data" / "build"
    out.mkdir(parents=True)
    pl.DataFrame({"a": [1, 2, 3]}).write_parquet(out / "t.parquet")
    assert checks.main([]) == 0
    assert "t.parquet: 3 rows" in capsys.readouterr().out


# --- snapshots / releases ----------------------------------------------------

SUN = date(1990, 1, 7)  # a Sunday


def snap(week: int, release: str, rank: int, total: int, weekend: int = 100, end: date | None = None) -> dict:
    return {
        "weekend_end": end or SUN + timedelta(weeks=week), "release_id": f"legacy:{release}",
        "title_id": f"bb_{release}", "rank": rank, "weekend_gross": weekend, "theaters": 10,
        "total_gross": total, "weeks": week + 1, "source": "stat695", "capture_url": None, "is_estimate": False,
        "theaters_capture_url": None,
    }


def write_tables(repo, snaps: list[dict], releases: list[str] | None = None) -> None:
    site = repo / "site" / "public" / "data"
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(snaps, schema=PUBLISHED_SNAPSHOT_SCHEMA).write_parquet(site / "snapshots.parquet")
    ids = releases if releases is not None else sorted({s["release_id"].split(":")[1] for s in snaps})
    pl.DataFrame(
        [{"release_id": f"legacy:{r}", "title_id": f"bb_{r}", "source_key": r, "source": "stat695",
          "is_rerelease": False, "group_source": "auto"} for r in ids],
        schema=RELEASE_SCHEMA,
    ).write_parquet(site / "releases.parquet")


def run(capsys) -> tuple[int, str]:
    code = checks.main([])
    return code, capsys.readouterr().out


CLEAN = [snap(0, "a", 1, 100), snap(0, "b", 2, 50, weekend=50), snap(1, "a", 1, 200), snap(1, "b", 2, 80, weekend=30)]


def test_clean_snapshots_pass(repo, capsys):
    write_tables(repo, CLEAN)
    code, out = run(capsys)
    assert code == 0, out
    assert "snapshots: 2 weekends from 1990-01-07 to 1990-01-14, 0 missing" in out
    assert "0 error(s), 0 warning(s)" in out


def test_duplicate_ranks_are_errors(repo, capsys):
    write_tables(repo, CLEAN + [snap(1, "c", 2, 10, weekend=10)])
    code, out = run(capsys)
    assert code == 1
    assert "1 weekends have duplicate ranks" in out and "1990-01-14 rank 2: legacy:b, legacy:c" in out


def test_duplicate_keys_are_errors(repo, capsys):
    write_tables(repo, CLEAN + [snap(1, "a", 3, 200)])
    code, out = run(capsys)
    assert code == 1 and "(weekend_end, release_id) pairs appear more than once" in out


def test_decreasing_totals_are_warnings(repo, capsys):
    write_tables(repo, CLEAN + [snap(2, "a", 1, 150)])
    code, out = run(capsys)
    assert code == 0
    assert "total_gross goes down 1 times in 1 releases (flagged, not fixed)" in out
    assert "legacy:a 1990-01-21: 200 -> 150" in out


def test_total_below_weekend_warns(repo, capsys):
    write_tables(repo, [snap(0, "a", 1, 50, weekend=100)])
    code, out = run(capsys)
    assert code == 0 and "total_gross below weekend_gross" in out


def test_gaps_and_non_sunday_weekends(repo, capsys):
    rows = [
        snap(0, "a", 1, 100),
        snap(3, "a", 1, 300),  # weeks 1 and 2 missing
        snap(0, "b", 1, 100, end=SUN + timedelta(weeks=4, days=1)),  # holiday Monday counts for its Sunday
        snap(0, "b", 1, 200, end=SUN + timedelta(weeks=5)),
    ]
    write_tables(repo, rows)
    code, out = run(capsys)
    assert code == 1  # M2 accept: a missing weekend needs a gap-report reason
    assert "2 weekends are missing without a gap-report reason" in out
    assert "weekend ending 1990-01-14 (no entry); weekend ending 1990-01-21 (no entry)" in out
    assert "1 weekends don't end on a Sunday, e.g. 1990-02-05 (Monday)" in out


def write_bom(repo, weekends: list[tuple], **report) -> None:
    build = repo / "data" / "build"
    build.mkdir(parents=True, exist_ok=True)
    lines = ["code,weekend_end,status,archive,style,capture_url,rows,unkeyed_rows,overlap,notes"]
    lines += [f"{c},{d},{st},,,,0,0,{'true' if ov else 'false'},{note}" for c, d, st, ov, note in weekends]
    (build / "bom_weekend_weekends.csv").write_text("".join(x + chr(10) for x in lines), encoding="utf-8")
    main = [w for w in weekends if not w[3]]
    base = {"weekends": len(main), "first_weekend": main[0][0], "latest_weekend": main[-1][0],
            "latest_weekend_end": weekends[-1][1], "as_of": "1990-02-20", "statuses": {}, "archives": {},
            "styles": {}, "snapshot_rows": 0, "estimate_rows": 0, "links": {}, "release_pages": {},
            "unlinked_carryovers": [], "link_conflicts": [], "unkeyed_rows": 0}
    (build / "bom_weekend_report.json").write_text(json.dumps({**base, **report}), encoding="utf-8")


def test_gap_report_explains_missing_weekends(repo, capsys):
    write_tables(repo, [snap(0, "a", 1, 100), snap(2, "a", 1, 300)])
    write_bom(repo, [("1990W02", "1990-01-14", "ok", False, ""), ("1990W03", "1990-01-21", "ok", False, ""),
                     ("1990W04", "1990-01-28", "no_capture", False, ""),
                     ("1990W05", "1990-02-04", "empty_chart", False, "")],
              latest_weekend_end="1990-02-04")
    code, out = run(capsys)
    assert "1 weekends are missing without a gap-report reason, e.g. weekend ending 1990-01-14 (ok)" in out
    assert "no capture in either archive (Wayback Machine, Common Crawl): e.g. 1990W04 (ending 1990-01-28)" in out
    assert "archived chart lists no films: e.g. 1990W05 (ending 1990-02-04)" in out
    assert code == 1


def test_gap_report_covers_through_the_latest_weekend(repo, capsys):
    write_tables(repo, [snap(w, "a", 1, 100 * (w + 1)) for w in range(3)])
    write_bom(repo, [("1990W02", "1990-01-14", "ok", False, ""), ("1990W03", "1990-01-21", "ok", False, ""),
                     ("1990W04", "1990-01-28", "no_capture", False, "")])
    code, out = run(capsys)
    assert code == 0, out
    assert "(latest completed weekend 1990-01-28), 1 missing" in out


def test_bom_report_errors_and_warnings(repo, capsys):
    write_tables(repo, [snap(w, "a", 1, 100 * (w + 1)) for w in range(4)])
    write_bom(repo, [("1989W52", "1989-12-31", "no_capture", True, ""),
                     ("1990W02", "1990-01-14", "error", False, "wayback lookup failed: HTTP 503"),
                     ("1990W03", "1990-01-21", "pending", False, "fetch time budget used up"),
                     ("1990W04", "1990-01-28", "unchecked", False, "")],
              unlinked_carryovers=[{"bom_release_id": "rl1", "title": "Holdover", "weeks": 3, "total_gross": 9}],
              link_conflicts=["rl2: tied between legacy:x and legacy:y"])
    code, out = run(capsys)
    assert code == 1
    assert "1 weekends: archive lookup failed (retried next run), e.g. 1990W02 (wayback lookup failed" in out
    assert "1 weekends: not fetched yet" in out and "1 weekends: not in the Wayback Machine" in out
    assert "1 stat695 weekends couldn't be re-read for stitching" in out
    assert "1 films charting on 1990W02 were already in release" in out and "rl1 'Holdover' (week 3)" in out
    assert "1 stitching conflicts left unlinked" in out


def test_release_integrity_errors(repo, capsys):
    write_tables(repo, CLEAN, releases=["a", "a", "BAD"])
    code, out = run(capsys)
    assert code == 1
    assert "1 release_ids appear more than once" in out
    assert "invalid title_id" in out and "bb_BAD" in out
    assert "snapshot release_ids are missing from releases, e.g. legacy:b" in out


def test_title_grouping_two_first_releases_warns(repo, capsys):
    write_tables(repo, CLEAN)
    site = repo / "site" / "public" / "data"
    base = {"source_key": "x", "group_source": "auto"}
    pl.DataFrame([
        {**base, "release_id": "legacy:a", "title_id": "bb_a", "title": "Space Saga", "source": "stat695",
         "is_rerelease": False, "first_weekend": SUN},
        {**base, "release_id": "legacy:b", "title_id": "bb_b", "title": "Holdover", "source": "stat695",
         "is_rerelease": False, "first_weekend": SUN},
        # Joined to "Space Saga" as if it were the same film, but it's a first release.
        {**base, "release_id": "bom:rl1", "title_id": "bb_a", "title": "Space Saga II", "source": "bom_weekend",
         "is_rerelease": False, "first_weekend": SUN + timedelta(weeks=60)},
        # A labelled re-release in a title's group is expected.
        {**base, "release_id": "bom:rl2", "title_id": "bb_b", "title": "Holdover", "source": "bom_weekend",
         "is_rerelease": True, "first_weekend": SUN + timedelta(weeks=70)},
    ], schema=RELEASE_SCHEMA).write_parquet(site / "releases.parquet")
    code, out = run(capsys)
    assert code == 0, out
    assert ("1 title_ids group more than one first release (check the grouping or the match), biggest first, "
            "e.g. bb_a: Space Saga (legacy:a); Space Saga II (bom:rl1)") in out
    assert "0 error(s), 1 warning(s)" in out


def test_title_dated_long_after_its_first_run_warns(repo, capsys):
    from boffo_etl.match import TITLE_SCHEMA

    write_tables(repo, CLEAN)
    site = repo / "site" / "public" / "data"
    pl.DataFrame([
        {"release_id": "legacy:a", "title_id": "bb_a", "source_key": "a", "source": "stat695", "is_rerelease": True,
         "group_source": "auto", "first_weekend": SUN},
        {"release_id": "legacy:b", "title_id": "bb_b", "source_key": "b", "source": "stat695", "is_rerelease": False,
         "group_source": "auto", "first_weekend": SUN},
    ], schema=RELEASE_SCHEMA).write_parquet(site / "releases.parquet")
    pl.DataFrame([
        # dated by a new cut eleven years after its re-issue charted
        {"title_id": "bb_a", "title": "Old Film Redux", "year": 2001},
        # dated the year after its first run: a limited run before the wide release, allowed
        {"title_id": "bb_b", "title": "Late Opener", "year": 1991},
    ], schema=TITLE_SCHEMA).write_parquet(site / "titles.parquet")
    code, out = run(capsys)
    assert code == 0, out
    assert ("1 titles are dated more than a year after their first run here, "
            "e.g. bb_a Old Film Redux (2001): first charted 1990-01-07") in out



def test_film_from_before_1982_counting_only_later_runs_warns(repo, capsys):
    from boffo_etl.match import TITLE_SCHEMA

    write_tables(repo, CLEAN)
    site = repo / "site" / "public" / "data"
    rel = {"source": "stat695", "group_source": "auto", "first_weekend": SUN}
    pl.DataFrame([
        # a 1971 film whose only run here is a 1990 re-issue
        {"release_id": "legacy:a", "title_id": "bb_a", "source_key": "a", "is_rerelease": True,
         "release_date": date(1990, 1, 5), **rel},
        # a 1981 film whose run carried into the charts: its first chart has its earlier money
        {"release_id": "legacy:b", "title_id": "bb_b", "source_key": "b", "is_rerelease": False,
         "release_date": date(1981, 12, 4), **rel},
        # a 1975 film with a baseline
        {"release_id": "legacy:c", "title_id": "bb_c", "source_key": "c", "is_rerelease": True,
         "release_date": date(1990, 1, 5), **rel},
        # a 1950 film whose re-issue of December 1981 carried in: that holds only the re-issue's money
        {"release_id": "legacy:d", "title_id": "bb_d", "source_key": "d", "is_rerelease": True,
         "release_date": date(1981, 12, 18), **rel},
        # a 1975 film whose one undated late run goes back to 1975 by its weeks counter: cume dated
        # its lifetime total 1 Jan 1982, so its total has its first run
        {"release_id": "legacy:e", "title_id": "bb_e", "source_key": "e", "is_rerelease": False,
         "release_date": None, **rel},
    ], schema=RELEASE_SCHEMA).write_parquet(site / "releases.parquet")
    pl.DataFrame([
        {"title_id": "bb_a", "title": "Old Revival", "year": 1971, "release_date": date(1971, 7, 16)},
        {"title_id": "bb_b", "title": "Carried In", "year": 1981, "release_date": date(1981, 12, 4)},
        {"title_id": "bb_c", "title": "Old Hit", "year": 1975, "pre1982_baseline_gross": 1e8},
        {"title_id": "bb_d", "title": "Old Reissue", "year": 1950, "release_date": date(1950, 2, 15)},
        {"title_id": "bb_e", "title": "Old Late Run", "year": 1975, "release_date": date(1975, 6, 20)},
    ], schema=TITLE_SCHEMA).write_parquet(site / "titles.parquet")
    from boffo_etl.cume import CUME_SCHEMA
    pl.DataFrame([("bb_a", SUN, 100, None, None, False), ("bb_b", SUN, 50, None, None, False),
                  ("bb_e", date(1982, 1, 1), 900, None, None, False), ("bb_e", SUN, 905, None, None, False)],
                 schema=CUME_SCHEMA, orient="row").write_parquet(site / "title_cume.parquet")
    code, out = run(capsys)
    assert code == 0, out
    assert ("2 films that opened before 1982 count only their runs since then (no baseline, and no "
            "original run carried in), e.g. bb_a Old Revival (1971): back in 1990; bb_d Old Reissue (1950): "
            "back in 1990") in out

def report(**kw) -> dict:
    base = {
        "source_rows": 10, "source_releases": 3, "documented_rows": 10, "documented_releases": 3,
        "snapshot_rows": 8, "exact_duplicates_dropped": 1, "unkeyed_rows": 1,
        "unkeyed_examples": [{"_row": 4, "movie_id": "x", "weekend_end": None}],
        "duplicate_chart_labels": [{"chart": "1989W53", "same_as": "1990W01", "rows": 1}],
        "releases": 3, "weekends": 2, "weekend_min": "1990-01-07", "weekend_max": "1990-01-14",
        "nonintegral_values": {}, "nulls": {}, "releases_missing_release_date": 0,
        "releases_with_varying": {}, "rereleases": {}, "manual_groups_applied": 0,
    }
    base.update(kw)
    return base


def write_report(repo, r: dict) -> None:
    build = repo / "data" / "build"
    build.mkdir(parents=True, exist_ok=True)
    (build / "stat695_report.json").write_text(json.dumps(r), encoding="utf-8")


def test_report_flags_source_anomalies(repo, capsys):
    write_report(repo, report())
    code, out = run(capsys)
    assert code == 0
    assert "1 source rows exactly repeat another row" in out and "1989W53 repeats 1990W01" in out
    assert "1 source rows have no end_date or movie_id" in out


@pytest.mark.parametrize("kw, message", [
    ({"snapshot_rows": 9}, "row counts don't reconcile"),
])
def test_report_reconciliation_errors(repo, capsys, kw, message):
    write_report(repo, report(**kw))
    code, out = run(capsys)
    assert code == 1 and message in out


def test_report_documented_counts_warn(repo, capsys):
    write_report(repo, report(documented_rows=11))
    code, out = run(capsys)
    assert code == 0 and "its docs say 11" in out


def test_report_row_count_must_match_parquet(repo, capsys):
    write_report(repo, report())
    pl.DataFrame({"a": [1, 2]}).write_parquet(repo / "data" / "build" / "stat695_snapshots.parquet")
    code, out = run(capsys)
    assert code == 1 and "stat695_snapshots.parquet has 2 rows, the report says 8" in out


def test_report_warns_on_encoding_fallback(repo, capsys):
    write_report(repo, report(unmarked_string_encoding="WINDOWS-1252"))
    code, out = run(capsys)
    assert code == 0 and "read as WINDOWS-1252" in out


# --- M3: matching ------------------------------------------------------------------

def match_report(**kw) -> dict:
    base = {
        "films_loaded": 100, "releases": 3, "titles": 2, "gross_total": 100, "gross_matched_tt": 98,
        "matched_share": 0.98, "matched_target": 0.97, "top_releases": 1000, "top_unmatched": [],
        "by_method": {"p1237": {"releases": 2, "gross": 98, "share": 0.98},
                      "unmatched": {"releases": 1, "gross": 2, "share": 0.02}},
        "ambiguous_count": 0, "ambiguous": [], "notes": {},
    }
    base.update(kw)
    return base


def write_build_json(repo, name: str, data: dict) -> None:
    build = repo / "data" / "build"
    build.mkdir(parents=True, exist_ok=True)
    (build / name).write_text(json.dumps(data), encoding="utf-8")


def test_match_report_meeting_the_targets_passes(repo, capsys):
    write_build_json(repo, "match_report.json", match_report())
    code, out = run(capsys)
    assert code == 0, out
    assert "match: 3 releases -> 2 titles, 98.00% of gross matched to an IMDb id; p1237 2 (98.0% of gross)" in out


@pytest.mark.parametrize("kw, message", [
    ({"matched_share": 0.9}, "only 90.00% of nominal gross is matched to an IMDb id (accept: at least 97%)"),
    ({"top_unmatched": [{"release_id": "legacy:x", "title": "X", "gross": 5, "method": "unmatched"}]},
     "1 of the top 1000 releases by gross have no IMDb id"),
    ({"films_loaded": 0}, "no Wikidata snapshot was loaded"),
    ({"final_totals": {"applied": 0, "unapplied": [{"source_key": "et", "title_id": "tt0083866", "title": "E.T.",
                                                    "problem": "no release has this source_key"}]}},
     "the final total for et 'E.T.' (release_final_totals.csv) isn't applied: no release has this source_key"),
])
def test_match_report_errors(repo, capsys, kw, message):
    write_build_json(repo, "match_report.json", match_report(**kw))
    code, out = run(capsys)
    assert code == 1 and message in out


def test_archived_final_totals_are_summed_up_and_those_below_the_charts_warn(repo, capsys):
    archived = {"read": 4, "applied": 1, "over_charted": 18_845_035, "same": 1, "below": 1, "mid_run": 0, "cited": 1,
                "ambiguous": 0, "no_charted_total": 0, "no_release": 0,
                "below_examples": [{"release_id": "legacy:x", "title": "X", "final": 40, "charted": 50,
                                    "source": "Box Office Mojo, 1998 domestic grosses (yearly chart)"}]}
    write_build_json(repo, "match_report.json",
                     match_report(final_totals={"applied": 0, "unapplied": [], "archived": archived}))
    code, out = run(capsys)
    assert code == 0, out
    assert ("match: final totals read from archived pages (the finals step): 4 read, 1 applied, $18,845,035 over "
            "those releases' highest charted totals; 1 the same as the charts, 1 below them") in out
    assert ("1 final totals read from archived pages are below the release's highest charted total, so they aren't "
            "used, e.g. legacy:x 'X' $40 against $50 charted (Box Office Mojo, 1998 domestic grosses (yearly chart))"
            ) in out


def test_the_finals_report_is_summed_up_and_unread_pages_warn(repo, capsys):
    write_build_json(repo, "finals_report.json", {
        "yearly_pages": 3, "page_status": {"ok": 1, "unreadable": 1, "not_fetched": 1}, "yearly_rows": 100,
        "release_pages": 10, "release_pages_read": 9, "requests": 4, "minutes": 0.5, "stopped": "time budget",
        "first_unfetched": "1983 p1",
        "pages": [{"page": "1982 p1", "status": "ok"}, {"page": "1982 p2", "status": "unreadable",
                                                       "error": "20190921000000: not the chart"},
                  {"page": "1983 p1", "status": "not_fetched"}]})
    code, out = run(capsys)
    assert code == 0, out
    for message in ("finals: 3 yearly chart pages {'ok': 1, 'unreadable': 1, 'not_fetched': 1}, 100 films; 9 of 10 "
                    "release pages (2017 on) read from the daily step's cache",
                    "1 yearly chart pages are archived but no capture tried is the chart, so their films keep their "
                    "last charted totals, e.g. 1982 p2 (20190921000000: not the chart)",
                    "1 yearly chart pages not read yet for final totals, first 1983 p1 (time budget)"):
        assert message in out, message


def test_match_and_wikidata_notes_warn(repo, capsys):
    write_build_json(repo, "match_report.json", match_report(
        notes={"group_conflicts": {"count": 1, "examples": ["group bb_x: a -> tt1, b -> tt2"]}}))
    write_build_json(repo, "wikidata_report.json", {
        "snapshot": "2026-10", "endpoint": "https://qlever.dev/api/wikidata", "items": 5, "items_with_tt": 4,
        "bom_ids": 3, "items_with_bom_id": 3, "stale_reason": "HTTP 503",
        "bom_ids_on_several_items": ["dup: Q1, Q2"], "release_page_tt_lookup": {"asked": 1, "found": 0, "error": None}})
    code, out = run(capsys)
    assert code == 0, out
    assert "1 groups whose releases matched different titles" in out
    assert "so 2026-10's was used (HTTP 503)" in out and "dup: Q1, Q2" in out


def write_titles(repo, rows: list[dict]) -> None:
    from boffo_etl.match import TITLE_SCHEMA

    pl.DataFrame(rows, schema=TITLE_SCHEMA).write_parquet(repo / "site" / "public" / "data" / "titles.parquet")


def test_titles_cover_every_release(repo, capsys):
    write_tables(repo, CLEAN)
    write_titles(repo, [{"title_id": "bb_a"}, {"title_id": "bb_b"}])
    code, out = run(capsys)
    assert code == 0, out
    write_titles(repo, [{"title_id": "bb_a"}, {"title_id": "tt0000001"}, {"title_id": "tt0000001"},
                        {"title_id": "bb_c", "pre1982_baseline_gross": 1.0}])
    code, out = run(capsys)
    assert code == 1
    assert "1 title_ids appear more than once, e.g. tt0000001" in out
    assert "1 release title_ids are missing from titles, e.g. bb_b" in out
    assert "1 titles have neither a release nor a baseline, e.g. tt0000001" in out
    assert "titles with an IMDb id have no Wikidata item" in out


# --- M4: credits -------------------------------------------------------------------

def credits_report(**kw) -> dict:
    r = {"month": "2026-11", "month_complete": True, "fetch": {"planned": 2, "done": 2, "stopped": None},
         "films": 2, "films_with_statements": 2, "films_from_older_month": 0, "films_without_statements": 0,
         "films_without_statements_examples": [], "items_missing_on_wikidata": [], "voice_cast_films": 1,
         "credits": 6, "director_credits": 2, "actor_credits": 4,
         "billing_source": {"p1545": 0, "statement_order": 4}, "people": 5, "people_with_imdb_id": 2,
         "people_without_name": 0, "people_without_name_examples": [], "top_billed": 4,
         "films_with_director": 2, "films_with_director_share": 1.0, "films_with_top_billed_cast": 1,
         "films_with_top_billed_cast_share": 0.5, "top_titles": 1000, "top_without_director": [],
         "top_without_statements": 0}
    return {**r, **kw}


def write_credits(repo, credits: list[tuple], people: list[tuple]) -> None:
    from boffo_etl.sources.credits import CREDITS_SCHEMA, PEOPLE_SCHEMA

    site = repo / "site" / "public" / "data"
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(credits, schema=CREDITS_SCHEMA, orient="row").write_parquet(site / "credits.parquet")
    pl.DataFrame(people, schema=PEOPLE_SCHEMA, orient="row").write_parquet(site / "people.parquet")


GOOD_CREDITS = [("tt0000001", "Q1", "director", None, None), ("tt0000001", "Q2", "actor", 1, "statement_order"),
                ("tt0000001", "Q3", "actor", 2, "p1545")]
GOOD_PEOPLE = [("Q1", "nm0000229", "Steven Spielberg"), ("Q2", None, "A"), ("Q3", None, "B")]


def test_clean_credits_pass(repo, capsys):
    write_build_json(repo, "credits_report.json", credits_report())
    write_credits(repo, GOOD_CREDITS, GOOD_PEOPLE)
    code, out = run(capsys)
    assert code == 0, out
    assert "credits: month 2026-11: statements for 2 of 2 films; 6 credits (2 director, 4 actor" in out
    assert "100.0% of films have a director, 50.0% at least 4 cast; 1 films have a voice cast" in out


def test_credit_integrity_errors(repo, capsys):
    write_credits(repo, [*GOOD_CREDITS, ("tt0000001", "Q2", "actor", 1, "statement_order"),
                         ("tt0000001", "Q4", "director", 3, None), ("tt0000001", "Q5", "actor", 7, "guess"),
                         ("tt0000001", "Q6", "producer", None, None)],
                  [*GOOD_PEOPLE, ("Q4", "tt1", "D"), ("Q4", None, "D"), ("Q5", None, "E")])
    write_titles(repo, [{"title_id": "tt0000002"}])
    code, out = run(capsys)
    assert code == 1
    for message in ("1 credits appear more than once, e.g. tt0000001 Q2 actor", "unknown roles: ['producer']",
                    "2 credits have a billing that doesn't fit their role",
                    "1 films' billing isn't 1..n, e.g. tt0000001",
                    "1 credited title_ids are not in titles, e.g. tt0000001",
                    "1 credited people are missing, e.g. Q6", "1 person_ids appear more than once, e.g. Q4",
                    "people have malformed ids, e.g. Q4 tt1"):
        assert message in out, message


def test_credit_coverage_warnings(repo, capsys):
    write_build_json(repo, "credits_report.json", credits_report(
        month_complete=False, fetch={"planned": 9, "done": 3, "stopped": "time budget"},
        films_without_statements=6, top_without_statements=1,
        films_without_statements_examples=[{"title_id": "tt0000009", "title": "Late", "gross": 5}],
        top_without_director=[{"title_id": "tt0000005", "title": "No Director", "gross": 1_000_000}],
        people_without_name=1, people_without_name_examples=["Q77"]))
    code, out = run(capsys)
    assert code == 0, out
    assert "(incomplete)" in out
    assert "6 films have no Wikidata statements fetched yet (1 of the top 1000; fetch time budget)" in out
    assert "1 of the top 1000 films by gross have no director on Wikidata (P57), e.g. tt0000005 'No Director'" in out
    assert "1 credited people have no English or mul label, e.g. Q77" in out


def test_ratings_report_and_sources(repo, capsys):
    ratings = {"films_asked": 2, "films_asked_this_month": 2, "films_rated": 1, "by_rating": {"PG": 1},
               "films_disagreeing": 1,
               "films_disagreeing_examples": [{"title_id": "tt0000002", "title": "Two Cuts", "gross": 5,
                                               "ratings": ["PG-13", "R"]}],
               "titles": {"titles_filled": 1, "titles_still_without": 3, "charts_and_wikidata_differ": 0,
                          "differ_examples": []}}
    write_build_json(repo, "credits_report.json", credits_report(ratings=ratings))
    (repo / "site" / "public" / "data").mkdir(parents=True, exist_ok=True)
    write_titles(repo, [{"title_id": "tt0000001", "mpaa": "PG", "mpaa_source": "wikidata"}])
    code, out = run(capsys)
    assert code == 0, out
    assert ("MPA ratings on Wikidata: 1 films (2 of 2 asked this month); filled 1 titles the charts' data left "
            "unrated, 3 still without; Box Office Mojo and Wikidata differ on 0") in out
    assert "1 films' MPA ratings on Wikidata disagree (P1657), so they have none from it, e.g. tt0000002 "            "'Two Cuts': PG-13, R" in out
    write_titles(repo, [{"title_id": "tt0000001", "mpaa": "PG", "mpaa_source": None},
                        {"title_id": "tt0000003", "mpaa": None, "mpaa_source": "bom"},
                        {"title_id": "tt0000004", "mpaa": "R", "mpaa_source": "imdb"}])
    code, out = run(capsys)
    assert code == 1
    assert "3 titles' mpaa_source doesn't fit their rating" in out


def write_companies(repo, links: list[tuple], companies: list[tuple]) -> None:
    from boffo_etl.sources.credits import COMPANIES_SCHEMA, TITLE_COMPANIES_SCHEMA

    site = repo / "site" / "public" / "data"
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(links, schema=TITLE_COMPANIES_SCHEMA, orient="row").write_parquet(site / "title_companies.parquet")
    pl.DataFrame(companies, schema=COMPANIES_SCHEMA, orient="row").write_parquet(site / "companies.parquet")


def test_clean_companies_pass(repo, capsys):
    companies = {"films_asked": 2, "films_asked_this_month": 2, "films_with_company": 1, "links": 2, "companies": 2,
                 "companies_without_name": 0, "companies_without_name_examples": []}
    write_build_json(repo, "credits_report.json", credits_report(companies=companies))
    write_credits(repo, GOOD_CREDITS, GOOD_PEOPLE)
    write_companies(repo, [("tt0000001", "Q10"), ("tt0000001", "Q11")], [("Q10", "Pixar"), ("Q11", "Lucasfilm")])
    write_titles(repo, [{"title_id": "tt0000001"}])
    code, out = run(capsys)
    assert code == 0, out
    assert "production companies: 2 for 1 films, 2 companies; 2 of 2 films asked this month" in out


def test_company_integrity_errors_and_warnings(repo, capsys):
    companies = {"films_asked": 2, "films_asked_this_month": 1, "films_with_company": 1, "links": 3, "companies": 3,
                 "companies_without_name": 1, "companies_without_name_examples": ["Q12"]}
    write_build_json(repo, "credits_report.json", credits_report(companies=companies))
    write_companies(repo, [("tt0000001", "Q10"), ("tt0000001", "Q10"), ("tt0000002", "Q13")],
                    [("Q10", "Pixar"), ("Q10", "Pixar"), ("Q12", None), ("x", "Bad")])
    write_titles(repo, [{"title_id": "tt0000001"}])
    code, out = run(capsys)
    assert code == 1
    for message in ("1 production companies appear more than once on a film, e.g. tt0000001 Q10",
                    "1 title_ids are not in titles, e.g. tt0000002", "1 production companies are missing, e.g. Q13",
                    "2 company_ids are malformed or repeated", "1 production companies have no English or mul label, e.g. Q12"):
        assert message in out, message


def test_genres_built_from_the_titles_pass(repo, capsys):
    from boffo_etl import genres

    write_tables(repo, CLEAN)
    write_titles(repo, [{"title_id": "bb_a", "genres": "Romantic Comedy"}, {"title_id": "bb_b", "genres": "Unknown"}])
    genres.run()
    code, out = run(capsys)
    assert code == 0, out
    assert "genres: 2 genres, 2 for 1 of 2 films (2 have Box Office Mojo genre text); not genres: Unknown 1" in out


def test_genre_integrity_errors_and_warnings(repo, capsys):
    from boffo_etl import genres

    write_tables(repo, CLEAN)
    write_titles(repo, [{"title_id": "bb_a", "genres": "Comedy Kaiju"}, {"title_id": "bb_b"}])
    genres.run()
    site = repo / "site" / "public" / "data"
    pl.DataFrame([("bb_a", "comedy"), ("bb_a", "comedy"), ("bb_c", "western")], schema=genres.TITLE_GENRES_SCHEMA,
                 orient="row").write_parquet(site / "title_genres.parquet")
    pl.DataFrame([("comedy", "Comedy"), ("kaiju", None)], schema=genres.SCHEMA,
                 orient="row").write_parquet(site / "genres.parquet")
    code, out = run(capsys)
    assert code == 1
    for message in ("1 genres aren't ones Box Office Mojo uses (add them to genres.KNOWN, or to NOT_GENRES if they "
                    "aren't genres), e.g. 'Kaiju' (1 films)", "1 genres appear more than once on a film, e.g. bb_a comedy",
                    "1 title_ids are not in titles, e.g. bb_c", "1 genres are missing, e.g. western",
                    "1 genres have no id or name, or repeat, e.g. kaiju"):
        assert message in out, message


def write_franchises(repo, links: list[tuple], franchises: list[tuple]) -> None:
    from boffo_etl.sources.credits import FRANCHISES_SCHEMA, TITLE_FRANCHISES_SCHEMA

    site = repo / "site" / "public" / "data"
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(links, schema=TITLE_FRANCHISES_SCHEMA, orient="row").write_parquet(site / "title_franchises.parquet")
    pl.DataFrame(franchises, schema=FRANCHISES_SCHEMA, orient="row").write_parquet(site / "franchises.parquet")


def franchises_report(**kw) -> dict:
    r = {"films_asked": 2, "films_asked_this_month": 2, "films_in_a_franchise": 2, "links": 2, "franchises": 1,
         "franchises_without_name": 0, "franchises_without_name_examples": [], "lists_dropped": 1,
         "lists_dropped_examples": ["BBC's 100 Greatest Films (Q26705935)"], "excluded": 2, "exclusions_not_found": [],
         "too_few_films": 3, "folded": 1, "folded_examples": ["Star Wars (Q22092344) into Star Wars (Q462)"]}
    return {**r, **kw}


def test_clean_franchises_pass(repo, capsys):
    write_build_json(repo, "credits_report.json", credits_report(franchises=franchises_report()))
    write_credits(repo, GOOD_CREDITS, GOOD_PEOPLE)
    write_franchises(repo, [("tt0000001", "Q462"), ("tt0000002", "Q462")], [("Q462", "Star Wars", "Q22092344")])
    write_titles(repo, [{"title_id": "tt0000001"}, {"title_id": "tt0000002"}])
    code, out = run(capsys)
    assert code == 0, out
    assert ("franchises: 1 over 2 films (2 links; 2 of 2 films asked this month); 1 Wikimedia lists and 2 excluded "
            "items left out, 1 namesakes folded in, 3 series with one film here") in out


def test_franchise_integrity_errors_and_warnings(repo, capsys):
    write_build_json(repo, "credits_report.json", credits_report(franchises=franchises_report(
        franchises_without_name=1, franchises_without_name_examples=["Q12"], exclusions_not_found=["Q56070713"])))
    write_franchises(repo, [("tt0000001", "Q10"), ("tt0000001", "Q10"), ("tt0000002", "Q13"), ("tt0000001", "Q14"),
                            ("tt0000003", "Q14")],
                     [("Q10", "Saga", None), ("Q10", "Saga", None), ("Q12", None, None), ("Q14", "Trilogy", None)])
    write_titles(repo, [{"title_id": "tt0000001"}, {"title_id": "tt0000003"}])
    code, out = run(capsys)
    assert code == 1
    for message in ("1 franchises appear more than once on a film, e.g. tt0000001 Q10",
                    "1 franchises have fewer than two films, e.g. Q13",
                    "1 title_ids are not in titles, e.g. tt0000002", "1 franchises are missing, e.g. Q13",
                    "1 franchises have no films, e.g. Q12", "1 franchise_ids are malformed or repeated, e.g. Q10",
                    "1 franchises have no English or mul label, e.g. Q12",
                    "1 excluded items are no longer above any film, so their rows may go, e.g. Q56070713"):
        assert message in out, message


# --- M5 ---------------------------------------------------------------------------

def write_m5(repo, *, cpi_rows=None, tickets=None, cume_rows=None, report=None, cpi_report=None) -> None:
    """The M5 tables and reports for CLEAN, built by cume.build unless given."""
    from boffo_etl import cume

    write_tables(repo, CLEAN)
    write_titles(repo, [{"title_id": "bb_a"}, {"title_id": "bb_b"}])
    site, build_dir = repo / "site/public/data", repo / "data/build"
    build_dir.mkdir(parents=True, exist_ok=True)
    months = [date(1913 + i // 12, i % 12 + 1, 1) for i in range((1990 - 1913) * 12 + 2)]
    cpi = pl.DataFrame({"month": months, "cpi": [100.0] * len(months), "is_interpolated": [False] * len(months)},
                       schema=cume.cpi_source.SCHEMA)
    b = cume.build(pl.read_parquet(site / "snapshots.parquet"), pl.read_parquet(site / "releases.parquet"),
                   pl.read_parquet(site / "titles.parquet"), cpi,
                   [{"year": 1989, "avg_price_usd": 4.0, "source": "NATO table", "source_url": ""}])
    (pl.DataFrame(cpi_rows, schema=cume.cpi_source.SCHEMA, orient="row") if cpi_rows is not None else b.cpi) \
        .write_parquet(site / "cpi.parquet")
    (pl.DataFrame(tickets, schema=cume.TICKET_SCHEMA, orient="row") if tickets is not None else b.tickets) \
        .write_parquet(site / "ticket_prices.parquet")
    (pl.DataFrame(cume_rows, schema=cume.CUME_SCHEMA, orient="row") if cume_rows is not None else b.cume) \
        .write_parquet(site / "title_cume.parquet")
    (build_dir / "cume_report.json").write_text(json.dumps(b.report | (report or {}), default=str))
    cr = {"series": "CUUR0000SA0", "base": "1982-84=100", "built_on": "1990-03-20", "months": len(months),
          "first_month": "1913-01-01", "latest_month": "1990-02-01", "latest_cpi": 100.0, "windows": 8,
          "fetched": [], "fetch": {"stopped": None}, "stale_windows": [], "pruned_cache_entries": 0,
          "network_requests": 0}
    (build_dir / "cpi_report.json").write_text(json.dumps(cr | (cpi_report or {})))


def test_clean_m5_tables_pass(repo, capsys):
    write_m5(repo)
    code, out = run(capsys)
    assert code == 0, out
    assert "cpi: BLS CUUR0000SA0 (1982-84=100) 1913-01-01 to 1990-02-01" in out
    assert "title_cume: 2 titles, 4 rows" in out
    assert "ticket prices for 1990-1990 are estimated from the last sourced year by CPI-U" in out  # 1989 x CPI


def test_m5_table_errors(repo, capsys):
    write_m5(repo, cpi_rows=[(date(1913, 1, 1), 9.8, False), (date(1913, 3, 1), 0.0, False),
                             (date(1913, 3, 1), 9.9, None)],
             tickets=[(1989, 4.0, "NATO table", False), (1990, 4.0, "NATO table", True), (1992, 4.1, "x", False)],
             cume_rows=[("bb_a", SUN, 100, 100.0, 25.0, False), ("bb_a", SUN, 100, 100.0, 25.0, False),
                        ("bb_x", SUN, -5, -5.0, -1.0, False)])
    code, out = run(capsys)
    assert code == 1
    for message in ("1 months appear more than once", "1 months are missing between 1913-01-01 and 1913-03-01",
                    "2 months have no positive index or no is_interpolated flag", "years 1989-1992 aren't each there once (3 rows)",
                    "1 years' is_interpolated doesn't match their source",
                    "1 (title_id, as_of) pairs appear more than once, e.g. bb_a 1990-01-07",
                    "1 title_ids are not in titles, e.g. bb_x", "1 charted titles have no rows, e.g. bb_b",
                    "final totals add up to $95, not the releases' latest (or cited final) totals plus baselines "
                    "less what late runs repeat ($280)", "1 rows have a negative total, e.g. bb_x 1990-01-07 -5"):
        assert message in out, message


def test_m6_admissions_estimates_are_listed_and_failures_are_errors(repo, capsys):
    ok = {"title_id": "tt0076759", "title": "Star Wars", "published": 178_119_600, "as_of": "2018-12-22",
          "charted_admissions": 35_372_170, "baseline_admissions": 142_747_430, "gross_per_admission": 2.152,
          "cpi_year": 1977, "baseline_gross": 307_263_857}
    write_m5(repo, report={"admissions_estimates": [ok]})
    code, out = run(capsys)
    assert code == 0, out
    assert "Star Wars 142,747,430 before 1982 ($2.15 a ticket, 1977 CPI)" in out
    bad = {"title_id": "tt1", "title": "Some Film", "published": 5, "as_of": "2018-12-22",
           "problem": "the title has no pre-1982 baseline"}
    write_m5(repo, report={"admissions_estimates": [ok, bad]})
    code, out = run(capsys)
    assert code == 1
    assert "the admissions estimate for tt1 'Some Film' (admissions_estimates.csv) can't price its baseline: " \
           "the title has no pre-1982 baseline" in out


def test_m5_report_warnings(repo, capsys):
    write_m5(repo, report={"ticket_years_interpolated": [2020, 2021], "ticket_years_carried_forward": [1990],
                           "deltas_after_latest_cpi": 2,
                           "gross_after_latest_cpi": 1500, "titles_without_admissions": 1,
                           "titles_without_admissions_examples": ["tt0031381"], "releases_without_totals": 1,
                           "releases_without_totals_examples": [{"release_id": "legacy:venom", "title": "Venom"}],
                           "overlaps": [{"release_id": "bom:rl1", "title": "Jaws", "kind": "late_run",
                                         "opened": "1975-06-22", "excess": 254, "covered": 0}]},
             cpi_report={"stale_windows": ["1983-1992 (1990-W10)"], "fetch": {"stopped": "fetching disabled"},
                         "built_on": "1990-06-30",
                         "interpolated_months": [{"month": "1989-10", "cpi": 99.5, "note": "Data unavailable"}]})
    code, out = run(capsys)
    assert code == 0, out
    for message in ("CPI answers from an earlier week are used for 1983-1992 (1990-W10) (this week's request: "
                    "fetching disabled)", "the latest CPI month is 1990-02, 149 days before the build",
                    "BLS published no index for 1 months, interpolated between the months around them and flagged "
                    "is_interpolated, e.g. 1989-10 (Data unavailable): 99.5",
                    "ticket prices for 1990-1990 are carried forward",
                    "2 years' ticket prices are interpolated between sourced years (no figure found yet): 2020, 2021",
                    "2 weekly changes ($1,500) are after the latest CPI month (1990-02)",
                    "1 late runs or carry-ins brought earlier money", "bom:rl1 'Jaws': $254 from 1975-06-22",
                    "1 titles have no admissions (a year with no ticket price), e.g. tt0031381",
                    "1 releases charted without a total gross on any weekend, so they add nothing to their "
                    "titles' totals, e.g. legacy:venom 'Venom'"):
        assert message in out, message


def test_cited_final_totals_are_listed_and_one_the_charts_reach_warns(repo, capsys):
    """The report claims after-chart money the title_cume table doesn't hold, so the totals don't add up."""
    write_m5(repo, report={"after_chart_total": 6_291_117, "after_chart": [
        {"release_id": "legacy:et", "title_id": "tt0083866", "title": "E.T.", "final": 359_197_037,
         "last_weekend": "1983-06-05", "last_total": 352_905_920, "added": 6_291_117, "added_on": "1983-06-12"},
        {"release_id": "legacy:x", "title_id": "tt1", "title": "X", "final": 50, "last_weekend": "1990-01-07",
         "last_total": 50, "problem": "its last charted total is the same"}]})
    code, out = run(capsys)
    assert code == 1, out
    for message in ("final totals past the last chart (cited, and read from archived pages): $6,291,117 over 1 "
                    "releases, biggest first, e.g. legacy:et 'E.T.' $6,291,117 on 1983-06-12",
                    "the final total for legacy:x 'X' ($50) adds nothing: its last charted total is the same",
                    "final totals add up to $280, not the releases' latest (or cited final) totals plus baselines "
                    "less what late runs repeat ($6,291,397)"):
        assert message in out, message


# --- daily grosses -----------------------------------------------------------

FRI = date(2002, 5, 3)  # a Friday


def day_row(release: str, offset: int, num: int | None, gross: int, to_date: int) -> dict:
    return {"release_id": f"legacy:{release}", "day": FRI + timedelta(days=offset), "day_num": num, "gross": gross,
            "theaters": 10, "to_date": to_date, "rank": 1, "is_estimate": None, "label": None, "source": "old_daily",
            "capture_url": "https://web.archive.org/web/2003/x"}


def write_daily(repo, rows: list[dict]) -> None:
    from boffo_etl.sources.daily import SCHEMA

    site = repo / "site" / "public" / "data"
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows, schema=SCHEMA).write_parquet(site / "daily.parquet")


# Friday to Monday: the weekend's three days add up to its chart's 60.
DAILY = [day_row("a", 0, 1, 10, 10), day_row("a", 1, 2, 20, 30), day_row("a", 2, 3, 30, 60), day_row("a", 3, 4, 5, 65)]


def test_clean_daily_grosses_pass(repo, capsys):
    write_tables(repo, [snap(0, "a", 1, 60, weekend=60, end=FRI + timedelta(days=2))])
    write_daily(repo, DAILY)
    code, out = run(capsys)
    assert code == 0, out
    assert ("daily: 4 days of 1 releases from 2002-05-03 to 2002-05-06; 1 weekends with every day checked against "
            "the weekend charts, 0 differ by 3% or more") in out
    assert "0 error(s), 0 warning(s)" in out


def test_daily_anomalies_are_flagged(repo, capsys):
    write_tables(repo, [snap(0, "a", 1, 60, weekend=70, end=FRI + timedelta(days=2)),
                        # A holiday weekend's chart ends on the Monday: Friday to Monday add up.
                        snap(0, "b", 1, 65, weekend=65, end=FRI + timedelta(days=3)),
                        # Not every day of the weekend is there: not checked.
                        snap(0, "c", 2, 50, weekend=50, end=FRI + timedelta(days=2))])
    write_daily(repo, DAILY + [
        day_row("b", 0, 1, 10, 10), day_row("b", 1, 2, 20, 30), day_row("b", 2, 4, 30, 60),  # day 3 then 4
        day_row("b", 3, 5, 5, 55),  # to date goes down
        day_row("c", 0, 2, 10, 20), day_row("c", 2, 4, 30, 50),  # starts on day 2, and Saturday is missing
    ])
    code, out = run(capsys)
    assert code == 0, out
    assert "1 releases have days missing from their daily run (1 days in 1 gaps)" in out
    assert "legacy:c between 2002-05-03 and 2002-05-05 (1 days)" in out
    assert "day numbers skip 1 times in 1 releases, e.g. legacy:b 2002-05-05: day 2 then 4" in out
    assert "1 releases' daily runs don't start on day 1" in out and "legacy:c starts 2002-05-03 (day 2)" in out
    assert "gross to date goes down 1 times in 1 releases" in out and "legacy:b 2002-05-06: 60 -> 55" in out
    assert "1 of 2 weekends' days don't add up to the weekend chart's gross" in out
    assert "legacy:a 2002-05-05: days 60, chart 70" in out

    write_daily(repo, DAILY + [day_row("a", 0, 1, 10, 10)])
    code, out = run(capsys)
    assert code == 1 and "1 (release_id, day) pairs appear more than once, e.g. legacy:a on 2002-05-03 x2" in out


def test_daily_runs_that_start_weeks_before_the_release_opened_are_flagged(repo, capsys):
    """A run's days may start weeks before its first weekend chart when that chart's week number says
    it opened then (a limited or event opening); not when the chart is its first week."""
    end = FRI + timedelta(days=30)  # Sunday 2 June 2002, four weeks after FRI's weekend
    write_tables(repo, [snap(0, "e", 1, 100, weekend=10, end=end),  # week 1: it opened that weekend
                        snap(4, "f", 2, 90, weekend=10, end=end)])  # week 5: back to FRI's weekend
    write_daily(repo, [day_row("e", 0, 1, 10, 10), day_row("f", 0, 1, 10, 10)])
    code, out = run(capsys)
    assert code == 0, out
    assert ("1 releases' daily runs start more than 14 days before the release opened (another run's days?), "
            "e.g. legacy:e from 2002-05-03, first weekend 2002-06-02 (week 1)") in out
    assert "legacy:f from" not in out


def test_trade_lists_flags(repo, capsys):
    from boffo_etl.trade_lists import SCHEMA

    def row(day, rank, title, amount, title_id=None, key=None, notes=None):
        return {"publication": "Variety", "list_date": date.fromisoformat(day), "list_title": "Champs",
                "rank": rank, "title": title, "company": "M-G", "year": 1939, "amount_usd": amount,
                "is_rental": True, "whole_list": False, "source": "Cite", "source_url": None, "notes": notes,
                "title_id": title_id, "wikidata_qid": None, "match_method": "title_year" if title_id else "unmatched",
                "film_key": key or title_id or title.lower()}
    big = "tt0000001"
    rows = [row("1960-01-06", 1, "Big Film", 50_000_000, big), row("1961-01-04", 1, "Big Film", 45_000_000, big),
            row("1961-01-04", 2, "Old Picture", 9_000_000), row("1962-01-10", 1, "Big Film", 45_000_000, big),
            row("1962-01-10", None, "Big Film Again", 45_000_000, big)]
    # the paper's own slip, noted: neither on one list twice nor lower than the list before
    two = "tt0000002"
    rows += [row("1961-01-04", 3, "Two Film", 25_000_000, two),
             row("1962-01-10", 2, "Two Film", 30_000_000, two, notes="Printed twice on this list: also at $20,000,000."),
             row("1962-01-10", 3, "Two Film", 20_000_000, two, notes="Printed twice on this list: also at $30,000,000.")]
    (repo / "site" / "public" / "data").mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows, schema=SCHEMA).write_parquet(repo / "site" / "public" / "data" / "trade_lists.parquet")
    write_titles(repo, [{"title_id": big, "wikidata_qid": "Q1", "title": "Big Film",
                         "pre1982_baseline_gross": 40_000_000.0, "baseline_is_rental": False}])
    (repo / "data" / "build").mkdir(parents=True, exist_ok=True)
    (repo / "data" / "build" / "trade_lists_report.json").write_text(
        json.dumps({"link_conflicts": ["Big Film Again (1939) -> tt0000001", "Old Picture (1939) -> tt0000009"]}),
        encoding="utf-8")
    code, out = run(capsys)
    assert code == 0, out
    for message in ("trade_lists: 8 rows on 3 lists (1 from below the typed-in top), 3 films; 2 films' rentals "
                    "change from list to list",
                    "1 printed titles match no film", "Old Picture (1939, 1 lists)",
                    "1 films are on one list twice (a match to check), e.g. Variety 1962-01-10: Big Film",
                    "1 figures are lower than the film's on the list before",
                    "1 films' rentals on a list are bigger than their pre-1982 baseline gross",
                    "Big Film: $50,000,000 rentals, $40,000,000 gross",
                    "2 titles linked in trade_list_titles.csv are matched to two films, so they still count apart: "
                    "Big Film Again (1939) -> tt0000001; Old Picture (1939) -> tt0000009"):
        assert message in out, message


def test_first_runs_report_lists_the_figures_and_what_was_left_out(repo, capsys):
    build = repo / "data" / "build"
    build.mkdir(parents=True)
    (build / "first_runs_report.json").write_text(json.dumps({
        "films": 4, "status": {"found": 1, "not_first_us_run": 1, "unreadable": 1, "not_fetched": 1},
        "found": 1, "found_gross": 3_210_000, "requests": 6, "minutes": 0.5, "stopped": "time budget",
        "first_unfetched": "tt0000009",
        "found_examples": [{"title_id": "tt0000001", "title": "Test Wiretap", "domestic": 3_210_000, "start": "1974-04-05"}],
        "not_first_us_run_examples": [{"title_id": "tt0000003", "title": "Test Import", "domestic": 410_000,
                                       "start": "1960-03-04", "earliest": "2005-06-03", "earliest_market": "Domestic"}],
        "unreadable_examples": [{"title_id": "tt0000007", "error": "20250101000000: not a title page"}],
        "excluded": [{"title_id": "tt0000010", "title": "Test Spiral", "domestic": 158_000, "reason": "Far too small"}],
        "exclusions_unused": ["tt0000011"],
        "first_priced_year": 1948,
        "before_ticket_prices": [{"title_id": "tt0000009", "title": "Test Newsreel", "year": 1946, "domestic": 900_000}],
    }), encoding="utf-8")
    code, out = run(capsys)
    assert code == 0, out
    assert "1 first runs found ($3,210,000), put on the films as baselines" in out
    assert "biggest: Test Wiretap $3,210,000 (1974-04-05)" in out
    assert ("1 title pages give an Original Release figure that isn't a US run before 1982 (left out), "
            "e.g. tt0000003 Test Import: $410,000 from 1960-03-04, earliest 2005-06-03 (Domestic)") in out
    assert "1 title pages are archived but no capture tried is the title page, e.g. tt0000007" in out
    assert "left out (first_run_exclusions.csv): Test Spiral $158,000: Far too small" in out
    # Pages still to read may be the ones a row names: no warning about unused rows until they're read.
    assert "rows left nothing out" not in out
    assert ("1 first runs left out: the films opened before 1948, the first year with an average ticket price, "
            "so their admissions can't be counted, e.g. tt0000009 Test Newsreel (1946): $900,000") in out
    assert "1 title pages not read yet for pre-1982 first runs, first tt0000009 (time budget)" in out


def test_snapshot_corrections_report(repo, capsys):
    applied = {"release_id": "bom:rl1", "weekend_end": "2017-04-16", "title": "The Salesman",
               "charted": 3402067, "corrected": 2402067}
    write_build_json(repo, "snapshot_corrections_report.json", {"rows": 1, "applied": [applied], "unapplied": []})
    code, out = run(capsys)
    assert code == 0, out
    assert "snapshot corrections: 1 of 1 cited chart totals applied: bom:rl1 2017-04-16 3,402,067 -> 2,402,067" in out
    write_build_json(repo, "snapshot_corrections_report.json", {"rows": 1, "applied": [], "unapplied": [
        {**applied, "problem": "the chart gives 500, not 3,402,067"}]})
    code, out = run(capsys)
    assert code == 1
    assert ("the correction for bom:rl1 2017-04-16 'The Salesman' (snapshot_corrections.csv) isn't applied: "
            "the chart gives 500, not 3,402,067") in out
