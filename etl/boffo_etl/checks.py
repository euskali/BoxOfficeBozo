"""Data-quality report. Run with ``python -m boffo_etl.checks``; exits 1 on any error.

Severity rule: an *error* means the pipeline produced something broken (counts
that don't reconcile, missing or duplicate keys) or an MVP accept criterion
fails. A *warning* flags an anomaly in the source data. Checks never fix data;
corrections go through cited ``data/manual/`` overrides.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from . import paths
from .manual import TITLE_ID_RE, Issue, validate_manual_dir

EXAMPLES = 5  # examples quoted per issue
GAPS_LISTED = 50  # missing weekends listed in full up to this many


def check_manual() -> list[Issue]:
    return validate_manual_dir(paths.data_manual())


def _parquet_files() -> list:
    found = []
    for directory in (paths.data_build(), paths.site_data()):
        if directory.is_dir():
            found.extend(sorted(directory.rglob("*.parquet")))
    return found


def _connect():
    import duckdb

    return duckdb.connect()  # private connection; never touch the global default one


def check_built_tables() -> list[Issue]:
    """List built Parquet tables with row counts. Absence is not an error."""
    files = _parquet_files()
    if not files:
        print("Built tables: no built tables yet (data is built in CI)")
        return []
    issues: list[Issue] = []
    con = _connect()
    print("Built tables:")
    root = paths.repo_root()
    for f in files:
        rel = f.relative_to(root).as_posix() if f.is_relative_to(root) else str(f)
        try:
            n = con.execute("SELECT count(*) FROM read_parquet(?)", [str(f)]).fetchall()[0][0]
            print(f"  {rel}: {n} rows")
        except Exception as exc:  # unreadable parquet is a real problem
            issues.append(Issue("error", rel, 0, f"cannot read parquet: {exc}"))
    con.close()
    return issues


def _view(con, name: str, path: Path) -> None:
    """CREATE VIEW over a Parquet file (views can't take prepared parameters)."""
    literal = "'" + str(path).replace("'", "''") + "'"
    con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet({literal})")


def _site_table(name: str) -> Path | None:
    p = paths.site_data() / f"{name}.parquet"
    return p if p.is_file() else None


def _examples(rows: list[tuple], fmt: Callable[[tuple], str], limit: int = EXAMPLES) -> str:
    shown = "; ".join(fmt(r) for r in rows[:limit])
    return f"e.g. {shown}" + ("; ..." if len(rows) > limit else "")


# --- M1: stat695 ingest -----------------------------------------------------

def check_stat695_report() -> list[Issue]:
    """Reconcile the stat695 row counts and surface the anomalies the ingest counted."""
    path = paths.data_build() / "stat695_report.json"
    if not path.is_file():
        return []
    name = "stat695_report.json"
    r = json.loads(path.read_text(encoding="utf-8"))
    issues: list[Issue] = []
    print(
        f"stat695 ingest: {r['source_rows']} source rows, {r['source_releases']} movie_ids -> "
        f"{r['snapshot_rows']} snapshots, {r['releases']} releases, {r['weekends']} weekends "
        f"({r['weekend_min']} to {r['weekend_max']})"
    )
    print(f"  null values in snapshots: {r['nulls']}")
    print(f"  releases with no release_date: {r['releases_missing_release_date']}")
    print(f"  releases whose title/studio/release_date varies between weeks: {r['releases_with_varying']}")
    print(f"  re-releases detected, by rule: {r['rereleases'] or 'none'}; manual groupings: {r['manual_groups_applied']}")

    accounted = r["snapshot_rows"] + r["exact_duplicates_dropped"] + r["unkeyed_rows"]
    if accounted != r["source_rows"]:
        issues.append(Issue("error", name, 0,
                            f"row counts don't reconcile: {r['snapshot_rows']} snapshots + "
                            f"{r['exact_duplicates_dropped']} duplicates + {r['unkeyed_rows']} unkeyed "
                            f"= {accounted}, but the source has {r['source_rows']} rows"))
    built = paths.data_build() / "stat695_snapshots.parquet"
    if built.is_file():
        con = _connect()
        n = con.execute("SELECT count(*) FROM read_parquet(?)", [str(built)]).fetchone()[0]
        con.close()
        if n != r["snapshot_rows"]:
            issues.append(Issue("error", name, 0,
                                f"stat695_snapshots.parquet has {n} rows, the report says {r['snapshot_rows']}"))
    if r["source_rows"] != r["documented_rows"]:
        issues.append(Issue("warning", name, 0,
                            f"mojo.rda has {r['source_rows']} rows; its docs say {r['documented_rows']}"))
    if r["source_releases"] != r["documented_releases"]:
        issues.append(Issue("warning", name, 0,
                            f"mojo.rda has {r['source_releases']} movie_ids; its docs say {r['documented_releases']}"))
    if r["unkeyed_rows"]:
        ex = "; ".join(f"row {e['_row']} ({e['movie_id']}, {e['weekend_end']})" for e in r["unkeyed_examples"][:EXAMPLES])
        issues.append(Issue("warning", name, 0,
                            f"{r['unkeyed_rows']} source rows have no end_date or movie_id and were left out, e.g. {ex}"))
    if r["exact_duplicates_dropped"]:
        labels = r["duplicate_chart_labels"]
        ex = "; ".join(f"{d['chart']} repeats {d['same_as']} ({d['rows']} rows)" for d in labels[:EXAMPLES])
        issues.append(Issue("warning", name, 0,
                            f"{r['exact_duplicates_dropped']} source rows exactly repeat another row "
                            f"(same weekend, release and figures) and were kept once: {ex}"
                            + ("; ..." if len(labels) > EXAMPLES else "")))
    if r.get("unmarked_string_encoding", "UTF-8") != "UTF-8":
        issues.append(Issue("warning", name, 0,
                            f"strings with no encoding mark weren't valid UTF-8 and were read as "
                            f"{r['unmarked_string_encoding']}; spot-check accented titles"))
    if r["nonintegral_values"]:
        issues.append(Issue("warning", name, 0,
                            f"fractional values rounded to whole numbers: {r['nonintegral_values']}"))
    return issues


# --- snapshots and releases (all sources) -----------------------------------

# --- M2: archived Box Office Mojo weekends --------------------------------------

BOM_REPORT = "bom_weekend_report.json"
BOM_WEEKENDS = "bom_weekend_weekends.csv"
GAP_REASONS = {
    "no_capture": "no capture in either archive (Wayback Machine, Common Crawl)",
    "empty_chart": "archived chart lists no films",
}
UNFINISHED = {
    "error": "archive lookup failed (retried next run)",
    "pending": "not fetched yet: the run's fetch time ran out (continues next run)",
    "unchecked": "not in the Wayback Machine, and the Common Crawl index couldn't be read",
}


def _bom_weekends() -> list[dict] | None:
    path = paths.data_build() / BOM_WEEKENDS
    if not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_bom_weekend_report() -> list[Issue]:
    path = paths.data_build() / BOM_REPORT
    weekends = _bom_weekends()
    if not path.is_file() or weekends is None:
        return []
    name = BOM_REPORT
    report = json.loads(path.read_text(encoding="utf-8"))
    issues: list[Issue] = []
    main = [w for w in weekends if w["overlap"] != "true"]
    print(f"bom_weekend: {report['weekends']} weekends {report['first_weekend']} to {report['latest_weekend']} "
          f"as of {report['as_of']}: {report['statuses']}; archives {report['archives']}, "
          f"page styles {report['styles']}; {report['snapshot_rows']} snapshots, "
          f"{report['estimate_rows']} still estimates; links {report['links']}; "
          f"release pages {report['release_pages']}")
    for status, why in UNFINISHED.items():
        rows = [w for w in main if w["status"] == status]
        if rows:
            issues.append(Issue("error", name, 0, f"{len(rows)} weekends: {why}, "
                                + _examples([(w["code"], w["notes"]) for w in rows],
                                            lambda r: f"{r[0]} ({r[1][:120]})")))
    overlap_bad = [w for w in weekends if w["overlap"] == "true" and w["status"] != "ok"]
    if overlap_bad:
        issues.append(Issue("warning", name, 0, f"{len(overlap_bad)} stat695 weekends couldn't be re-read for "
                            "stitching, " + _examples([(w["code"], w["status"]) for w in overlap_bad],
                                                      lambda r: f"{r[0]} ({r[1]})")))
    carry = report.get("unlinked_carryovers") or []
    if carry:
        issues.append(Issue("error", name, 0,
                            f"{len(carry)} films charting on {report['first_weekend']} were already in release "
                            "but aren't stitched to a stat695 release, so their total_gross restarts, "
                            + _examples([(c["bom_release_id"], c["title"], c["weeks"]) for c in carry],
                                        lambda r: f"{r[0]} {r[1]!r} (week {r[2]})")))
    if report.get("link_conflicts"):
        issues.append(Issue("warning", name, 0, f"{len(report['link_conflicts'])} stitching conflicts left unlinked, "
                            + _examples([(c,) for c in report["link_conflicts"]], lambda r: r[0])))
    if report.get("unkeyed_rows"):
        issues.append(Issue("warning", name, 0, f"{report['unkeyed_rows']} chart rows had no release link "
                            "and were skipped"))
    return issues


SNAPSHOT_COLUMNS = ("weekend_end", "release_id", "title_id", "rank", "weekend_gross", "theaters",
                    "total_gross", "weeks", "source", "capture_url", "is_estimate", "theaters_capture_url")


def check_snapshots() -> list[Issue]:
    path = _site_table("snapshots")
    if path is None:
        return []
    name = "snapshots.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "s", path)
    cols = [r[0] for r in con.execute("DESCRIBE s").fetchall()]
    missing = [c for c in SNAPSHOT_COLUMNS if c not in cols]
    if missing:
        con.close()
        return [Issue("error", name, 0, f"missing columns {missing}")]

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    n_null = rows("SELECT count(*) FROM s WHERE weekend_end IS NULL OR release_id IS NULL")[0][0]
    if n_null:
        issues.append(Issue("error", name, 0, f"{n_null} rows have no weekend_end or release_id"))

    dup_keys = rows("""
        SELECT weekend_end, release_id, count(*) FROM s
        GROUP BY ALL HAVING count(*) > 1 ORDER BY weekend_end, release_id""")
    if dup_keys:
        issues.append(Issue("error", name, 0,
                            f"{len(dup_keys)} (weekend_end, release_id) pairs appear more than once, "
                            + _examples(dup_keys, lambda r: f"{r[1]} on {r[0]} x{r[2]}")))

    dup_ranks = rows("""
        SELECT weekend_end, rank, string_agg(release_id, ', ' ORDER BY release_id) FROM s
        WHERE rank IS NOT NULL GROUP BY weekend_end, rank HAVING count(*) > 1 ORDER BY weekend_end, rank""")
    if dup_ranks:
        weekends = len({r[0] for r in dup_ranks})
        issues.append(Issue("error", name, 0,
                            f"{weekends} weekends have duplicate ranks ({len(dup_ranks)} ranks), "
                            + _examples(dup_ranks, lambda r: f"{r[0]} rank {r[1]}: {r[2]}")))

    decreasing = rows("""
        WITH t AS (
            SELECT release_id, weekend_end, total_gross,
                   lag(total_gross) OVER (PARTITION BY release_id ORDER BY weekend_end) AS prev
            FROM s WHERE total_gross IS NOT NULL)
        SELECT release_id, weekend_end, prev, total_gross FROM t
        WHERE total_gross < prev ORDER BY release_id, weekend_end""")
    if decreasing:
        n_rel = len({r[0] for r in decreasing})
        issues.append(Issue("warning", name, 0,
                            f"total_gross goes down {len(decreasing)} times in {n_rel} releases (flagged, not fixed), "
                            + _examples(decreasing, lambda r: f"{r[0]} {r[1]}: {r[2]:,} -> {r[3]:,}")))

    below = rows("""
        SELECT release_id, weekend_end, weekend_gross, total_gross FROM s
        WHERE total_gross < weekend_gross ORDER BY weekend_end, release_id""")
    if below:
        issues.append(Issue("warning", name, 0,
                            f"{len(below)} rows have total_gross below weekend_gross, "
                            + _examples(below, lambda r: f"{r[0]} {r[1]}: weekend {r[2]:,}, total {r[3]:,}")))

    not_sunday = rows("""
        SELECT weekend_end, dayname(weekend_end) FROM (SELECT DISTINCT weekend_end FROM s)
        WHERE dayofweek(weekend_end) <> 0 ORDER BY weekend_end""")
    if not_sunday:
        issues.append(Issue("warning", name, 0,
                            f"{len(not_sunday)} weekends don't end on a Sunday, "
                            + _examples(not_sunday, lambda r: f"{r[0]} ({r[1]})")))

    # Weekly coverage: every Sunday from the first chart through the latest completed weekend
    # (as of the M2 run) should have one, or be in the gap report with a reason.
    # A chart that ends on a holiday Monday counts for the Sunday before it.
    report_path = paths.data_build() / BOM_REPORT
    latest = None
    if report_path.is_file():
        latest = json.loads(report_path.read_text(encoding="utf-8")).get("latest_weekend_end")
    gaps = rows(f"""
        WITH w AS (SELECT DISTINCT CAST(weekend_end - CAST(dayofweek(weekend_end) AS INTEGER) AS DATE) AS sun FROM s),
        all_sundays AS (
            SELECT CAST(unnest(generate_series(min(sun), greatest(max(sun), {"DATE '" + latest + "'" if latest else "max(sun)"}),
                                               INTERVAL 7 DAY)) AS DATE) AS sun FROM w)
        SELECT sun FROM all_sundays WHERE sun NOT IN (SELECT sun FROM w) ORDER BY sun""")
    span = rows("SELECT min(weekend_end), max(weekend_end), count(DISTINCT weekend_end) FROM s")[0]
    print(f"snapshots: {span[2]} weekends from {span[0]} to {span[1]}"
          + (f" (latest completed weekend {latest})" if latest else "") + f", {len(gaps)} missing")
    status = {w["weekend_end"]: w for w in (_bom_weekends() or []) if w["overlap"] != "true"}
    explained: dict[str, list[tuple]] = {}
    unexplained = []
    for (sun,) in gaps:
        w = status.get(sun.isoformat())
        if w and w["status"] in GAP_REASONS:
            explained.setdefault(w["status"], []).append((sun, w["code"]))
        else:
            unexplained.append((sun, w["status"] if w else "no entry"))
    for st, items in explained.items():
        issues.append(Issue("warning", name, 0,
                            f"gap report: {len(items)} weekends have no chart, {GAP_REASONS[st]}: "
                            + _examples(items, lambda r: f"{r[1]} (ending {r[0]})", limit=GAPS_LISTED)))
    if unexplained:
        issues.append(Issue("error", name, 0,
                            f"{len(unexplained)} weekends are missing without a gap-report reason, "
                            + _examples(unexplained, lambda r: f"weekend ending {r[0]} ({r[1]})", limit=GAPS_LISTED)))
    con.close()
    return issues


def check_releases() -> list[Issue]:
    path = _site_table("releases")
    if path is None:
        return []
    name = "releases.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "r", path)
    dup = con.execute("SELECT release_id FROM r GROUP BY ALL HAVING count(*) > 1").fetchall()
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} release_ids appear more than once, "
                            + _examples(dup, lambda x: x[0])))
    bad = con.execute("SELECT release_id, title_id FROM r WHERE NOT regexp_full_match(coalesce(title_id, ''), ?)",
                      [TITLE_ID_RE.pattern.strip("^$")]).fetchall()
    if bad:
        issues.append(Issue("error", name, 0, f"{len(bad)} releases have an invalid title_id, "
                            + _examples(bad, lambda x: f"{x[0]}: {x[1]!r}")))
    cols = [r[0] for r in con.execute("DESCRIBE r").fetchall()]
    if {"is_rerelease", "first_weekend"} <= set(cols):
        # A title has one first release; the rest are re-releases. Two first releases usually
        # mean a grouping or an M3 match joined two films, or one run was charted under two ids
        # (which would count it twice). Biggest titles first.
        snaps_path = _site_table("snapshots")
        if snaps_path is not None:
            _view(con, "g_s", snaps_path)
            gross = "(SELECT release_id, max(total_gross) AS g FROM g_s GROUP BY 1)"
        else:
            gross = "(SELECT NULL::VARCHAR AS release_id, 0 AS g)"
        two_firsts = con.execute(f"""
            SELECT title_id, string_agg(title || ' (' || release_id || ')', '; ' ORDER BY first_weekend, release_id),
                   sum(coalesce(g, 0)) AS total
            FROM r LEFT JOIN {gross} USING (release_id) GROUP BY 1
            HAVING count(*) FILTER (WHERE NOT coalesce(is_rerelease, false)) > 1
            ORDER BY total DESC, 1""").fetchall()
        if two_firsts:
            issues.append(Issue("warning", name, 0,
                                f"{len(two_firsts)} title_ids group more than one first release (check the grouping "
                                "or the match), biggest first, "
                                + _examples(two_firsts, lambda x: f"{x[0]}: {x[1]}", limit=10)))
    snaps = _site_table("snapshots")
    if snaps is not None:
        _view(con, "s", snaps)
        orphans = con.execute("""
            SELECT DISTINCT s.release_id FROM s ANTI JOIN r USING (release_id) ORDER BY 1""").fetchall()
        if orphans:
            issues.append(Issue("error", name, 0, f"{len(orphans)} snapshot release_ids are missing from releases, "
                                + _examples(orphans, lambda x: x[0])))
        if "bom_release_id" in cols:
            dup_rl = con.execute("""
                SELECT bom_release_id, string_agg(release_id, ', ') FROM r WHERE bom_release_id IS NOT NULL
                GROUP BY 1 HAVING count(*) > 1 ORDER BY 1""").fetchall()
            if dup_rl:
                issues.append(Issue("error", name, 0, f"{len(dup_rl)} rl release ids belong to several releases, "
                                    + _examples(dup_rl, lambda x: f"{x[0]}: {x[1]}")))
        mismatched = con.execute("""
            SELECT DISTINCT s.release_id, s.title_id, r.title_id FROM s JOIN r USING (release_id)
            WHERE s.title_id IS DISTINCT FROM r.title_id ORDER BY 1""").fetchall()
        if mismatched:
            issues.append(Issue("error", name, 0, f"{len(mismatched)} releases have a different title_id in snapshots, "
                                + _examples(mismatched, lambda x: f"{x[0]}: {x[1]} vs {x[2]}")))
    con.close()
    return issues


# --- M3: identity matching -------------------------------------------------------

MATCH_REPORT = "match_report.json"
WIKIDATA_REPORT = "wikidata_report.json"
MATCH_NOTES = {
    "group_conflicts": "groups whose releases matched different titles (unmatched members follow the original)",
    "release_page_vs_p1237": "releases whose archived release page and Wikidata P1237 disagree (the page wins)",
    "release_page_tt_not_on_wikidata": "release-page IMDb ids with no Wikidata item (P345)",
    "p1237_on_several_items": "releases whose legacy id is on several Wikidata items (the best-known is used)",
    "p1237_version_items": "re-releases whose legacy id is on a Wikidata item with no IMDb id, a version "
                           "(matched to the film itself where possible)",
    "late_runs": "releases first charted over a year after they opened (weeks-in-release counter); "
                 "their totals can include the earlier runs",
}


def check_wikidata_report() -> list[Issue]:
    path = paths.data_build() / WIKIDATA_REPORT
    if not path.is_file():
        return []
    name = WIKIDATA_REPORT
    wd = json.loads(path.read_text(encoding="utf-8"))
    issues: list[Issue] = []
    print(f"wikidata: snapshot {wd['snapshot']} from {wd['endpoint']}: {wd['items']} items, "
          f"{wd['items_with_tt']} with an IMDb id, {wd['bom_ids']} legacy Box Office Mojo ids on "
          f"{wd['items_with_bom_id']} items; release-page tt lookup {wd['release_page_tt_lookup']}")
    if wd.get("stale_reason"):
        issues.append(Issue("warning", name, 0, f"this month's snapshot couldn't be fetched, so {wd['snapshot']}'s "
                            f"was used ({wd['stale_reason'][:200]})"))
    multi = wd.get("bom_ids_on_several_items") or []
    if multi:
        issues.append(Issue("warning", name, 0, f"{len(multi)} legacy Box Office Mojo ids (P1237) are on several "
                            "Wikidata items (worth fixing upstream), " + _examples([(e,) for e in multi], lambda x: x[0])))
    if (wd.get("release_page_tt_lookup") or {}).get("error"):
        issues.append(Issue("warning", name, 0,
                            f"the P345 lookup of release-page tt ids failed: {wd['release_page_tt_lookup']['error']}"))
    return issues


def check_match_report() -> list[Issue]:
    """Accept: >= 97% of nominal gross matched to an IMDb id, and every one of the top 1,000 releases."""
    path = paths.data_build() / MATCH_REPORT
    if not path.is_file():
        return []
    name = MATCH_REPORT
    r = json.loads(path.read_text(encoding="utf-8"))
    issues: list[Issue] = []
    methods = "; ".join(f"{k} {v['releases']} ({v['share']:.1%} of gross)" for k, v in r["by_method"].items())
    print(f"match: {r['releases']} releases -> {r['titles']} titles, {r['matched_share']:.2%} of gross matched "
          f"to an IMDb id; {methods}; {r['ambiguous_count']} ambiguous title matches left unmatched")
    if not r["films_loaded"]:
        return [Issue("error", name, 0, "no Wikidata snapshot was loaded, so nothing was matched")]
    if r["matched_share"] < r["matched_target"]:
        issues.append(Issue("error", name, 0, f"only {r['matched_share']:.2%} of nominal gross is matched to an "
                            f"IMDb id (accept: at least {r['matched_target']:.0%})"))
    if r["top_unmatched"]:
        issues.append(Issue("error", name, 0,
                            f"{len(r['top_unmatched'])} of the top {r['top_releases']} releases by gross have no "
                            "IMDb id (accept: all of them; add a cited row to data/manual/id_overrides.csv), "
                            + _examples(r["top_unmatched"], lambda x: f"{x['release_id']} {x['title']!r} "
                                        f"(${x['gross'] or 0:,}, {x['method']})", limit=GAPS_LISTED)))
    for key, why in MATCH_NOTES.items():
        note = r["notes"].get(key)
        if note and note["count"]:
            issues.append(Issue("warning", name, 0, f"{note['count']} {why}, "
                                + _examples([(e,) for e in note["examples"]], lambda x: x[0])))
    for f in r.get("final_totals", {}).get("unapplied", []):
        issues.append(Issue("error", name, 0, f"the final total for {f['source_key']} {f['title']!r} "
                            f"(release_final_totals.csv) isn't applied: {f['problem']}"))
    ar = r.get("final_totals", {}).get("archived") or {}
    if ar.get("read"):
        print(f"match: final totals read from archived pages (the finals step): {ar['read']} read, {ar['applied']} "
              f"applied, ${ar['over_charted']:,} over those releases' highest charted totals; {ar['same']} the same "
              f"as the charts, {ar['below']} below them, {ar['mid_run']} captured too soon after the last chart, "
              f"{ar['cited']} with a cited final total instead, {ar['ambiguous']} keys on several releases, "
              f"{ar['no_charted_total']} releases with no charted total, {ar['no_release']} films not on our charts")
    if ar.get("below"):
        issues.append(Issue("warning", name, 0, f"{ar['below']} final totals read from archived pages are below the "
                            "release's highest charted total, so they aren't used, "
                            + _examples(ar["below_examples"], lambda b: f"{b['release_id']} {b['title']!r} "
                                        f"${b['final']:,} against ${b['charted']:,} charted ({b['source']})")))
    return issues


def check_titles() -> list[Issue]:
    path = _site_table("titles")
    if path is None:
        return []
    name = "titles.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "t", path)
    dup = con.execute("SELECT title_id FROM t GROUP BY 1 HAVING count(*) > 1 ORDER BY 1").fetchall()
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} title_ids appear more than once, "
                            + _examples(dup, lambda x: x[0])))
    bad = con.execute("SELECT title_id FROM t WHERE NOT regexp_full_match(coalesce(title_id, ''), ?) ORDER BY 1",
                      [TITLE_ID_RE.pattern.strip("^$")]).fetchall()
    if bad:
        issues.append(Issue("error", name, 0, f"{len(bad)} invalid title_ids, " + _examples(bad, lambda x: repr(x[0]))))
    no_qid = con.execute("SELECT title_id FROM t WHERE title_id LIKE 'tt%' AND wikidata_qid IS NULL ORDER BY 1").fetchall()
    if no_qid:
        issues.append(Issue("warning", name, 0, f"{len(no_qid)} titles with an IMDb id have no Wikidata item, "
                            + _examples(no_qid, lambda x: x[0])))
    columns = {c for (c,) in con.execute("SELECT column_name FROM (DESCRIBE t)").fetchall()}
    if "mpaa_source" in columns:  # titles from before it have none
        odd = con.execute("""SELECT title_id, mpaa, mpaa_source FROM t
                             WHERE (mpaa IS NULL) <> (mpaa_source IS NULL) OR mpaa_source NOT IN ('bom', 'wikidata')
                             ORDER BY 1""").fetchall()
        if odd:
            issues.append(Issue("error", name, 0, f"{len(odd)} titles' mpaa_source doesn't fit their rating, "
                                + _examples(odd, lambda x: f"{x[0]} {x[1]!r} from {x[2]!r}")))
    rels = _site_table("releases")
    if rels is not None:
        _view(con, "r", rels)
        missing = con.execute("SELECT DISTINCT title_id FROM r ANTI JOIN t USING (title_id) ORDER BY 1").fetchall()
        if missing:
            issues.append(Issue("error", name, 0, f"{len(missing)} release title_ids are missing from titles, "
                                + _examples(missing, lambda x: x[0])))
        orphan = con.execute("""SELECT DISTINCT title_id FROM t ANTI JOIN r USING (title_id)
                                WHERE pre1982_baseline_gross IS NULL ORDER BY 1""").fetchall()
        if orphan:
            issues.append(Issue("error", name, 0, f"{len(orphan)} titles have neither a release nor a baseline, "
                                + _examples(orphan, lambda x: x[0])))
        # A film can't come out after it first charted here. A year's slack allows for a limited
        # run before the wide release; more usually means the title was dated by a later run (a
        # new cut or restoration), which puts it in the wrong years on every "released" filter.
        late = con.execute("""
            SELECT t.title_id, t.title, t.year, min(r.first_weekend) AS first
            FROM t JOIN r USING (title_id) GROUP BY ALL
            HAVING t.year > year(min(r.first_weekend)) + 1 ORDER BY 1""").fetchall()
        if late:
            issues.append(Issue("warning", name, 0, f"{len(late)} titles are dated more than a year after their "
                                "first run here, " + _examples(late, lambda x: f"{x[0]} {x[1]} ({x[2]}): first "
                                                                f"charted {x[3]}")))
        # A film that opened before 1982 and came back to the charts counts only its runs since 1982,
        # unless a baseline or its original release, dated within a year of the film (a run carried
        # into 1982, or a late run filed under the original release), holds the earlier money, or its
        # totals start on 1 Jan 1982 (an undated late run whose weeks counter goes back before 1982:
        # cume dates its earlier money then). Its film page says so (film.sql's later_runs_only); a
        # cited row in pre1982_baseline.csv adds what it made before. Most charted first, the ones
        # worth looking up.
        cume_path = _site_table("title_cume")
        if cume_path is not None:
            _view(con, "tc", cume_path)
        started = ("SELECT title_id, min(as_of) AS first_as_of FROM tc GROUP BY title_id" if cume_path is not None
                   else "SELECT NULL::VARCHAR AS title_id, NULL::DATE AS first_as_of WHERE false")
        later_only = con.execute(f"""
            WITH runs AS (
                SELECT title_id, min(release_date) AS earliest, year(min(first_weekend)) AS back,
                       sum(weekends) AS weekends
                FROM r GROUP BY title_id
            ), started AS ({started})
            SELECT t.title_id, t.title, coalesce(year(t.release_date), t.year) AS opened, runs.back
            FROM t JOIN runs USING (title_id) LEFT JOIN started USING (title_id)
            WHERE t.pre1982_baseline_gross IS NULL
              AND coalesce(t.release_date, make_date(t.year, 1, 1)) < DATE '1982-01-01'
              AND NOT coalesce(runs.earliest <= coalesce(t.release_date, make_date(t.year, 12, 31)) + INTERVAL 1 YEAR,
                               false)
              AND NOT coalesce(started.first_as_of <= DATE '1982-01-01', false)
            ORDER BY runs.weekends DESC NULLS LAST, 1""").fetchall()
        if later_only:
            issues.append(Issue("warning", name, 0, f"{len(later_only)} films that opened before 1982 count only "
                                "their runs since then (no baseline, and no original run carried in), "
                                + _examples(later_only, lambda x: f"{x[0]} {x[1]} ({x[2]}): back in {x[3]}")))
    con.close()
    return issues


# --- M4: credits and people -------------------------------------------------------
CREDITS_REPORT = "credits_report.json"


def check_credits_report() -> list[Issue]:
    """Coverage: the share of films with a director and a top-billed cast, top films with no
    director, and films whose credits weren't fetched (yet)."""
    path = paths.data_build() / CREDITS_REPORT
    if not path.is_file():
        return []
    name = CREDITS_REPORT
    r = json.loads(path.read_text(encoding="utf-8"))
    print(f"credits: month {r['month']}{'' if r['month_complete'] else ' (incomplete)'}: statements for "
          f"{r['films_with_statements']} of {r['films']} films; {r['credits']} credits "
          f"({r['director_credits']} director, {r['actor_credits']} actor; billing {r['billing_source']}), "
          f"{r['people']} people ({r['people_with_imdb_id']} with an IMDb id); "
          f"{r['films_with_director_share']:.1%} of films have a director, "
          f"{r['films_with_top_billed_cast_share']:.1%} at least {r['top_billed']} cast; "
          f"{r['voice_cast_films']} films have a voice cast")
    co = r.get("companies")  # reports from before production companies have none
    if co:
        print(f"production companies: {co['links']} for {co['films_with_company']} films, {co['companies']} "
              f"companies; {co['films_asked_this_month']} of {r['films']} films asked this month")
    ra = r.get("ratings")  # nor from before MPA ratings
    if ra:
        filled = ra.get("titles")
        print(f"MPA ratings on Wikidata: {ra['films_rated']} films ({ra['films_asked_this_month']} of {r['films']} "
              "asked this month)" + (f"; filled {filled['titles_filled']} titles the charts' data left unrated, "
                                     f"{filled['titles_still_without']} still without; Box Office Mojo and "
                                     f"Wikidata differ on {filled['charts_and_wikidata_differ']} (Box Office Mojo's "
                                     "stand)" if filled else ""))
    fr = r.get("franchises")  # nor from before franchises
    if fr:
        print(f"franchises: {fr['franchises']} over {fr['films_in_a_franchise']} films ({fr['links']} links; "
              f"{fr['films_asked_this_month']} of {r['films']} films asked this month); {fr['lists_dropped']} "
              f"Wikimedia lists and {fr['excluded']} excluded items left out, {fr['folded']} namesakes folded in, "
              f"{fr['too_few_films']} series with one film here")
    issues: list[Issue] = []
    if r["films_without_statements"]:
        issues.append(Issue("warning", name, 0, f"{r['films_without_statements']} films have no Wikidata statements "
                            f"fetched yet ({r['top_without_statements']} of the top {r['top_titles']}; fetch "
                            f"{r['fetch']['stopped'] or 'complete'}), "
                            + _examples(r["films_without_statements_examples"],
                                        lambda x: f"{x['title_id']} {x['title']!r}")))
    elif r["films_from_older_month"]:
        issues.append(Issue("warning", name, 0, f"{r['films_from_older_month']} films' credits are from an older "
                            f"month (this month's fetch: {r['fetch']['stopped'] or 'complete'})"))
    if r["top_without_director"]:
        issues.append(Issue("warning", name, 0, f"{len(r['top_without_director'])} of the top {r['top_titles']} "
                            "films by gross have no director on Wikidata (P57), "
                            + _examples(r["top_without_director"],
                                        lambda x: f"{x['title_id']} {x['title']!r} (${x['gross']:,})",
                                        limit=GAPS_LISTED)))
    if r["items_missing_on_wikidata"]:
        issues.append(Issue("warning", name, 0, f"{len(r['items_missing_on_wikidata'])} matched Wikidata items no "
                            "longer exist (deleted or merged), "
                            + _examples(r["items_missing_on_wikidata"], lambda x: f"{x['title_id']} {x['title']!r}")))
    if r["people_without_name"]:
        issues.append(Issue("warning", name, 0, f"{r['people_without_name']} credited people have no English or "
                            "mul label, " + _examples([(p,) for p in r["people_without_name_examples"]],
                                                      lambda x: x[0])))
    if ra and ra["films_disagreeing"]:
        issues.append(Issue("warning", name, 0, f"{ra['films_disagreeing']} films' MPA ratings on Wikidata "
                            "disagree (P1657), so they have none from it, "
                            + _examples(ra["films_disagreeing_examples"],
                                        lambda x: f"{x['title_id']} {x['title']!r}: {', '.join(x['ratings'])}")))
    if co and co["companies_without_name"]:
        issues.append(Issue("warning", name, 0, f"{co['companies_without_name']} production companies have no "
                            "English or mul label, " + _examples([(c,) for c in co["companies_without_name_examples"]],
                                                                 lambda x: x[0])))
    if fr and fr["franchises_without_name"]:
        issues.append(Issue("warning", name, 0, f"{fr['franchises_without_name']} franchises have no English or mul "
                            "label, " + _examples([(c,) for c in fr["franchises_without_name_examples"]],
                                                  lambda x: x[0])))
    if fr and fr["exclusions_not_found"] and r["month_complete"]:
        issues.append(Issue("warning", "franchise_exclusions.csv", 0, f"{len(fr['exclusions_not_found'])} excluded "
                            "items are no longer above any film, so their rows may go, "
                            + _examples([(c,) for c in fr["exclusions_not_found"]], lambda x: x[0])))
    return issues


def check_credits() -> list[Issue]:
    path, people = _site_table("credits"), _site_table("people")
    if path is None:
        return []
    name = "credits.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "c", path)

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    dup = rows("SELECT title_id, person_id, role FROM c GROUP BY ALL HAVING count(*) > 1 ORDER BY 1, 2")
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} credits appear more than once, "
                            + _examples(dup, lambda x: f"{x[0]} {x[1]} {x[2]}")))
    bad_role = rows("SELECT DISTINCT role FROM c WHERE role IS NULL OR role NOT IN ('director', 'actor')")
    if bad_role:
        issues.append(Issue("error", name, 0, f"unknown roles: {[r[0] for r in bad_role]}"))
    bad_billing = rows("""SELECT title_id, person_id, role, billing, billing_source FROM c
                          WHERE (role = 'director' AND (billing IS NOT NULL OR billing_source IS NOT NULL))
                             OR (role = 'actor' AND (billing IS NULL OR billing < 1
                                 OR billing_source NOT IN ('wikipedia', 'p1545', 'statement_order')))
                          ORDER BY 1, 2""")
    if bad_billing:
        issues.append(Issue("error", name, 0, f"{len(bad_billing)} credits have a billing that doesn't fit their "
                            "role, " + _examples(bad_billing, lambda x: f"{x[0]} {x[1]} {x[2]} {x[3]} {x[4]}")))
    gaps = rows("""SELECT title_id FROM c WHERE role = 'actor' GROUP BY title_id
                   HAVING count(*) <> count(DISTINCT billing) OR max(billing) <> count(*) ORDER BY 1""")
    if gaps:
        issues.append(Issue("error", name, 0, f"{len(gaps)} films' billing isn't 1..n, " + _examples(gaps, lambda x: x[0])))
    titles = _site_table("titles")
    if titles is not None:
        _view(con, "t", titles)
        orphan = rows("SELECT DISTINCT title_id FROM c ANTI JOIN t USING (title_id) ORDER BY 1")
        if orphan:
            issues.append(Issue("error", name, 0, f"{len(orphan)} credited title_ids are not in titles, "
                                + _examples(orphan, lambda x: x[0])))
    if people is None:
        issues.append(Issue("error", name, 0, "people.parquet is missing"))
    else:
        _view(con, "p", people)
        missing = rows("SELECT DISTINCT person_id FROM c ANTI JOIN p USING (person_id) ORDER BY 1")
        if missing:
            issues.append(Issue("error", "people.parquet", 0, f"{len(missing)} credited people are missing, "
                                + _examples(missing, lambda x: x[0])))
        dup_people = rows("SELECT person_id FROM p GROUP BY 1 HAVING count(*) > 1 ORDER BY 1")
        if dup_people:
            issues.append(Issue("error", "people.parquet", 0, f"{len(dup_people)} person_ids appear more than once, "
                                + _examples(dup_people, lambda x: x[0])))
        bad_ids = rows("""SELECT person_id, imdb_id FROM p WHERE NOT regexp_full_match(coalesce(person_id, ''), 'Q[0-9]+')
                          OR NOT regexp_full_match(coalesce(imdb_id, 'nm0000000'), 'nm[0-9]{7,}') ORDER BY 1""")
        if bad_ids:
            issues.append(Issue("error", "people.parquet", 0, f"{len(bad_ids)} people have malformed ids, "
                                + _examples(bad_ids, lambda x: f"{x[0]} {x[1]}")))
    con.close()
    return issues


def check_companies() -> list[Issue]:
    """Production companies (title_companies.parquet) point at films and companies that exist, once each."""
    links, companies = _site_table("title_companies"), _site_table("companies")
    if links is None:
        return []
    name = "title_companies.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "tc", links)

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    dup = rows("SELECT title_id, company_id FROM tc GROUP BY ALL HAVING count(*) > 1 ORDER BY 1, 2")
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} production companies appear more than once on a film, "
                            + _examples(dup, lambda x: f"{x[0]} {x[1]}")))
    titles = _site_table("titles")
    if titles is not None:
        _view(con, "t", titles)
        orphan = rows("SELECT DISTINCT title_id FROM tc ANTI JOIN t USING (title_id) ORDER BY 1")
        if orphan:
            issues.append(Issue("error", name, 0, f"{len(orphan)} title_ids are not in titles, "
                                + _examples(orphan, lambda x: x[0])))
    if companies is None:
        issues.append(Issue("error", name, 0, "companies.parquet is missing"))
    else:
        _view(con, "co", companies)
        missing = rows("SELECT DISTINCT company_id FROM tc ANTI JOIN co USING (company_id) ORDER BY 1")
        if missing:
            issues.append(Issue("error", "companies.parquet", 0, f"{len(missing)} production companies are missing, "
                                + _examples(missing, lambda x: x[0])))
        bad = rows("""SELECT company_id FROM co WHERE NOT regexp_full_match(coalesce(company_id, ''), 'Q[0-9]+')
                      UNION ALL SELECT company_id FROM co GROUP BY 1 HAVING count(*) > 1 ORDER BY 1""")
        if bad:
            issues.append(Issue("error", "companies.parquet", 0, f"{len(bad)} company_ids are malformed or repeated, "
                                + _examples(bad, lambda x: str(x[0]))))
    con.close()
    return issues


def check_genres() -> list[Issue]:
    """Genres (title_genres.parquet) point at films and genres that exist, once each, and every
    genre is one Box Office Mojo uses (genres.KNOWN)."""
    issues: list[Issue] = []
    r = _report(GENRES_REPORT)
    if r is not None:
        print(f"genres: {r['genres']} genres, {r['links']} for {r['films_with_genre']} of {r['films']} films "
              f"({r['films_with_genre_text']} have Box Office Mojo genre text); not genres: "
              + (", ".join(f"{w} {n}" for w, n in r["words_not_genres"].items()) or "none"))
        if r["unknown_genres"]:
            issues.append(Issue("warning", "title_genres.parquet", 0, f"{len(r['unknown_genres'])} genres aren't "
                                "ones Box Office Mojo uses (add them to genres.KNOWN, or to NOT_GENRES if they "
                                "aren't genres), " + _examples(list(r["unknown_genres"].items()),
                                                               lambda x: f"{x[0]!r} ({x[1]} films)")))
    links, genres = _site_table("title_genres"), _site_table("genres")
    if links is None:
        return issues
    name = "title_genres.parquet"
    con = _connect()
    _view(con, "tg", links)

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    dup = rows("SELECT title_id, genre_id FROM tg GROUP BY ALL HAVING count(*) > 1 ORDER BY 1, 2")
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} genres appear more than once on a film, "
                            + _examples(dup, lambda x: f"{x[0]} {x[1]}")))
    titles = _site_table("titles")
    if titles is not None:
        _view(con, "t", titles)
        orphan = rows("SELECT DISTINCT title_id FROM tg ANTI JOIN t USING (title_id) ORDER BY 1")
        if orphan:
            issues.append(Issue("error", name, 0, f"{len(orphan)} title_ids are not in titles, "
                                + _examples(orphan, lambda x: x[0])))
    if genres is None:
        issues.append(Issue("error", name, 0, "genres.parquet is missing"))
    else:
        _view(con, "g", genres)
        missing = rows("SELECT DISTINCT genre_id FROM tg ANTI JOIN g USING (genre_id) ORDER BY 1")
        if missing:
            issues.append(Issue("error", "genres.parquet", 0, f"{len(missing)} genres are missing, "
                                + _examples(missing, lambda x: x[0])))
        bad = rows("""SELECT genre_id FROM g WHERE genre_id IS NULL OR name IS NULL
                      UNION ALL SELECT genre_id FROM g GROUP BY 1 HAVING count(*) > 1 ORDER BY 1""")
        if bad:
            issues.append(Issue("error", "genres.parquet", 0, f"{len(bad)} genres have no id or name, or repeat, "
                                + _examples(bad, lambda x: str(x[0]))))
    con.close()
    return issues


def check_franchises() -> list[Issue]:
    """Franchises (title_franchises.parquet) point at films and franchises that exist, once each, and
    every franchise has at least two films."""
    links, franchises = _site_table("title_franchises"), _site_table("franchises")
    if links is None:
        return []
    name = "title_franchises.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "tf", links)

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    dup = rows("SELECT title_id, franchise_id FROM tf GROUP BY ALL HAVING count(*) > 1 ORDER BY 1, 2")
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} franchises appear more than once on a film, "
                            + _examples(dup, lambda x: f"{x[0]} {x[1]}")))
    few = rows("SELECT franchise_id, count(*) FROM tf GROUP BY 1 HAVING count(*) < 2 ORDER BY 1")
    if few:
        issues.append(Issue("error", name, 0, f"{len(few)} franchises have fewer than two films, "
                            + _examples(few, lambda x: x[0])))
    titles = _site_table("titles")
    if titles is not None:
        _view(con, "t", titles)
        orphan = rows("SELECT DISTINCT title_id FROM tf ANTI JOIN t USING (title_id) ORDER BY 1")
        if orphan:
            issues.append(Issue("error", name, 0, f"{len(orphan)} title_ids are not in titles, "
                                + _examples(orphan, lambda x: x[0])))
    if franchises is None:
        issues.append(Issue("error", name, 0, "franchises.parquet is missing"))
    else:
        _view(con, "fr", franchises)
        missing = rows("SELECT DISTINCT franchise_id FROM tf ANTI JOIN fr USING (franchise_id) ORDER BY 1")
        if missing:
            issues.append(Issue("error", "franchises.parquet", 0, f"{len(missing)} franchises are missing, "
                                + _examples(missing, lambda x: x[0])))
        unused = rows("SELECT franchise_id FROM fr ANTI JOIN tf USING (franchise_id) ORDER BY 1")
        if unused:
            issues.append(Issue("error", "franchises.parquet", 0, f"{len(unused)} franchises have no films, "
                                + _examples(unused, lambda x: x[0])))
        bad = rows("""SELECT franchise_id FROM fr WHERE NOT regexp_full_match(coalesce(franchise_id, ''), 'Q[0-9]+')
                      UNION ALL SELECT franchise_id FROM fr GROUP BY 1 HAVING count(*) > 1 ORDER BY 1""")
        if bad:
            issues.append(Issue("error", "franchises.parquet", 0, f"{len(bad)} franchise_ids are malformed or "
                                "repeated, " + _examples(bad, lambda x: str(x[0]))))
    con.close()
    return issues


# --- M5: inflation and admissions ----------------------------------------------------

CPI_REPORT = "cpi_report.json"
CUME_REPORT = "cume_report.json"
CPI_LAG_DAYS = 75  # BLS publishes a month's index in the middle of the next month


def _report(name: str) -> dict | None:
    path = paths.data_build() / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def check_cpi_report() -> list[Issue]:
    r = _report(CPI_REPORT)
    if r is None:
        return []
    print(f"cpi: BLS {r['series']} ({r['base']}) {r['first_month']} to {r['latest_month']}, {r['months']} months, "
          f"latest {r['latest_cpi']}; {len(r['fetched'])} of {r['windows']} ten-year windows fetched this run")
    issues: list[Issue] = []
    if r["stale_windows"]:
        issues.append(Issue("warning", CPI_REPORT, 0, "CPI answers from an earlier week are used for "
                            f"{', '.join(r['stale_windows'])} (this week's request: {r['fetch']['stopped']})"))
    if r.get("interpolated_months"):
        months = r["interpolated_months"]
        issues.append(Issue("warning", CPI_REPORT, 0, f"BLS published no index for {len(months)} months, "
                            "interpolated between the months around them and flagged is_interpolated, "
                            + _examples(months, lambda x: f"{x['month']} ({x['note']}): {x['cpi']}")))
    if r["latest_month"] and r.get("built_on"):
        lag = date.fromisoformat(r["built_on"]) - date.fromisoformat(r["latest_month"])
        if lag.days > CPI_LAG_DAYS:
            issues.append(Issue("warning", CPI_REPORT, 0, f"the latest CPI month is {r['latest_month'][:7]}, "
                                f"{lag.days} days before the build"))
    return issues


def check_cpi() -> list[Issue]:
    path = _site_table("cpi")
    if path is None:
        return []
    name = "cpi.parquet"
    con = _connect()
    _view(con, "c", path)
    first, last, n, distinct, bad = con.execute(
        "SELECT min(month), max(month), count(*), count(DISTINCT month), "
        "count(*) FILTER (cpi IS NULL OR cpi <= 0 OR is_interpolated IS NULL) FROM c").fetchone()
    con.close()
    if n == 0:
        return [Issue("error", name, 0, "the CPI table is empty")]
    issues: list[Issue] = []
    expected = (last.year - first.year) * 12 + last.month - first.month + 1
    if first != date(1913, 1, 1):
        issues.append(Issue("error", name, 0, f"CPI starts at {first}, not 1913-01"))
    if distinct != n:
        issues.append(Issue("error", name, 0, f"{n - distinct} months appear more than once"))
    if distinct != expected:
        issues.append(Issue("error", name, 0, f"{expected - distinct} months are missing between {first} and {last}"))
    if bad:
        issues.append(Issue("error", name, 0, f"{bad} months have no positive index or no is_interpolated flag"))
    return issues


def check_ticket_prices() -> list[Issue]:
    path = _site_table("ticket_prices")
    if path is None:
        return []
    name = "ticket_prices.parquet"
    con = _connect()
    _view(con, "t", path)
    first, last, n, distinct, bad, mislabelled = con.execute(
        """SELECT min(year), max(year), count(*), count(DISTINCT year),
                  count(*) FILTER (avg_price IS NULL OR avg_price <= 0 OR is_interpolated IS NULL),
                  count(*) FILTER (is_interpolated <> (source LIKE 'interpolated between %'
                                                       OR source LIKE 'carried forward from %'
                                                       OR source LIKE 'estimated from % by CPI-U'))
           FROM t""").fetchone()
    con.close()
    if n == 0:
        return [Issue("warning", name, 0, "no ticket prices: data/manual/ticket_prices.csv has no rows, "
                      "so there are no admissions")]
    issues: list[Issue] = []
    if distinct != n or distinct != last - first + 1:
        issues.append(Issue("error", name, 0, f"years {first}-{last} aren't each there once ({n} rows)"))
    if bad:
        issues.append(Issue("error", name, 0, f"{bad} years have no positive price or no is_interpolated flag"))
    if mislabelled:
        issues.append(Issue("error", name, 0, f"{mislabelled} years' is_interpolated doesn't match their source"))
    return issues


def check_cume_report() -> list[Issue]:
    r = _report(CUME_REPORT)
    if r is None:
        return []
    years = r["ticket_years"] or ["-", "-"]
    print(f"title_cume: {r['titles']} titles, {r['rows']} rows; CPI dollars in {r['cpi_base']} dollars through "
          f"{(r['latest_cpi_month'] or '')[:7]}; ticket prices {years[0]}-{years[1]} "
          f"({r['ticket_years_reported']} sourced years; {r['gross_share_at_estimated_price']:.1%} of gross priced at "
          f"an interpolated or estimated price); {r['late_runs']} late runs and {r['carry_ins']} carry-ins "
          f"(${r['covered']:,} already counted by the title's other releases, ${r['excess']:,} of earlier money "
          f"added); {r['baselines']} baselines ({r['baselines_rental']} rentals); "
          f"{r['negative_deltas']} weekly totals go down")
    if "releases" in r:
        print(f"release_cume: {r['releases']} releases, {r['release_rows']} rows; their charted money adds up to "
              f"${r['release_final_nominal']:,} (the titles' totals, with baselines and earlier money: "
              f"${r['final_nominal']:,})")
    issues: list[Issue] = []
    name = CUME_REPORT
    if r["ticket_years_carried_forward"]:
        y = r["ticket_years_carried_forward"]
        issues.append(Issue("warning", name, 0, f"ticket prices for {y[0]}-{y[-1]} are carried forward from the last "
                            "sourced year, so admissions for those years run high if prices rose"))
    if r.get("ticket_years_estimated_by_cpi"):
        y = r["ticket_years_estimated_by_cpi"]
        issues.append(Issue("warning", name, 0, f"ticket prices for {y[0]}-{y[-1]} are estimated from the last "
                            "sourced year by CPI-U (no published average yet)"))
    if r["ticket_years_interpolated"]:
        y = r["ticket_years_interpolated"]
        issues.append(Issue("warning", name, 0, f"{len(y)} years' ticket prices are interpolated between sourced "
                            f"years (no figure found yet): {', '.join(map(str, y))}"))
    if r["deltas_after_latest_cpi"]:
        issues.append(Issue("warning", name, 0, f"{r['deltas_after_latest_cpi']} weekly changes "
                            f"(${r['gross_after_latest_cpi']:,}) are after the latest CPI month "
                            f"({(r['latest_cpi_month'] or '')[:7]}) and use its index until BLS publishes theirs"))
    if r.get("deltas_at_interpolated_cpi"):
        issues.append(Issue("warning", name, 0, f"{r['deltas_at_interpolated_cpi']} weekly changes "
                            f"(${r['gross_at_interpolated_cpi']:,}) are priced at an interpolated CPI month"))
    added = [o for o in r["overlaps"] if o["excess"]]
    if added:
        issues.append(Issue("warning", name, 0, f"{len(added)} late runs or carry-ins brought earlier money that no "
                            "other release of the title holds (a film older than its first chart here with no "
                            "pre-1982 baseline, or one whose weekly charts stopped early); it's dated to the run's "
                            "opening, " + _examples(added, lambda o: f"{o['release_id']} {o['title']!r}: "
                                                    f"${o['excess']:,} from {o['opened']}")))
    if r["releases_without_totals"]:
        issues.append(Issue("warning", name, 0, f"{r['releases_without_totals']} releases charted without a total "
                            "gross on any weekend, so they add nothing to their titles' totals, "
                            + _examples(r["releases_without_totals_examples"],
                                        lambda x: f"{x['release_id']} {x['title']!r}")))
    for key, what in (("titles_without_admissions", "admissions (a year with no ticket price)"),
                      ("titles_without_cpi", "CPI dollars (a month with no CPI)")):
        if r[key]:
            issues.append(Issue("warning", name, 0, f"{r[key]} titles have no {what}, "
                                + _examples([(t,) for t in r[key + "_examples"]], lambda x: x[0])))
    after = r.get("after_chart", [])
    added = sorted((a for a in after if "added" in a), key=lambda a: -a["added"])
    if added:
        print(f"  final totals past the last chart (cited, and read from archived pages): ${r['after_chart_total']:,} "
              f"over {len(added)} releases, biggest first, " + _examples(added, lambda a: f"{a['release_id']} {a['title']!r} "
                                                                    f"${a['added']:,} on {a['added_on']}", limit=GAPS_LISTED))
    for a in after:
        if a.get("problem"):
            issues.append(Issue("warning", name, 0, f"the final total for {a['release_id']} {a['title']!r} "
                                f"(${a['final']:,}) adds nothing: {a['problem']}"))
    estimates = r.get("admissions_estimates", [])
    for e in estimates:
        if e.get("problem"):
            issues.append(Issue("error", name, 0, f"the admissions estimate for {e['title_id']} {e['title']!r} "
                                f"(admissions_estimates.csv) can't price its baseline: {e['problem']}"))
    applied = [e for e in estimates if not e.get("problem")]
    if applied:
        print("  baselines priced by a published admissions estimate: " + "; ".join(
            f"{e['title']} {e['baseline_admissions']:,} before 1982 (${e['gross_per_admission']:.2f} a ticket, "
            f"{e['cpi_year']} CPI)" for e in applied))
    return issues


def check_title_cume() -> list[Issue]:
    path = _site_table("title_cume")
    if path is None:
        return []
    name = "title_cume.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "c", path)

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    dup = rows("SELECT title_id, as_of FROM c GROUP BY ALL HAVING count(*) > 1 ORDER BY 1, 2")
    if dup:
        issues.append(Issue("error", name, 0, f"{len(dup)} (title_id, as_of) pairs appear more than once, "
                            + _examples(dup, lambda x: f"{x[0]} {x[1]}")))
    titles, snaps = _site_table("titles"), _site_table("snapshots")
    if titles is not None:
        _view(con, "t", titles)
        orphan = rows("SELECT DISTINCT title_id FROM c ANTI JOIN t USING (title_id) ORDER BY 1")
        if orphan:
            issues.append(Issue("error", name, 0, f"{len(orphan)} title_ids are not in titles, "
                                + _examples(orphan, lambda x: x[0])))
    if snaps is not None:
        _view(con, "s", snaps)
        missing = rows("""SELECT DISTINCT title_id FROM s WHERE total_gross IS NOT NULL
                          AND title_id NOT IN (SELECT title_id FROM c) ORDER BY 1""")
        if missing:
            issues.append(Issue("error", name, 0, f"{len(missing)} charted titles have no rows, "
                                + _examples(missing, lambda x: x[0])))
        r = _report(CUME_REPORT)
        if r is not None:
            last_totals = rows("""SELECT coalesce(sum(t), 0) FROM (SELECT arg_max(total_gross, weekend_end) AS t
                                  FROM s WHERE total_gross IS NOT NULL GROUP BY release_id)""")[0][0]
            final = rows("""SELECT coalesce(sum(n), 0) FROM (SELECT arg_max(cume_nominal, as_of) AS n
                            FROM c GROUP BY title_id)""")[0][0]
            expected = last_totals + r["baseline_total"] - r["covered"] + r.get("after_chart_total", 0)
            if final != expected:
                issues.append(Issue("error", name, 0, f"final totals add up to ${final:,}, not the releases' latest "
                                    f"(or cited final) totals plus baselines less what late runs repeat (${expected:,})"))
    neg = rows("SELECT title_id, as_of, cume_nominal FROM c WHERE cume_nominal < 0 ORDER BY 1, 2")
    if neg:
        issues.append(Issue("error", name, 0, f"{len(neg)} rows have a negative total, "
                            + _examples(neg, lambda x: f"{x[0]} {x[1]} {x[2]:,}")))
    con.close()
    return issues


BLANK_CHECK_REPORT = "blank_check_report.json"
TMDB_REPORT = "tmdb_report.json"


def check_blank_check_report() -> list[Issue]:
    """The wiki's list of films Blank Check covered: films from 1982 on that matched no title."""
    r = _report(BLANK_CHECK_REPORT)
    if r is None:
        return []
    print(f"blank_check: {r['rows']} episodes on the wiki's list (week {r['week']}, revision {r['revid']}), "
          f"feeds {r['feeds']}; {r['films_matched']} films matched; methods {r['match_methods']}")
    issues: list[Issue] = []
    if not r["this_week"]:
        issues.append(Issue("warning", BLANK_CHECK_REPORT, 0, f"this week's film list couldn't be fetched; "
                            f"week {r['week']}'s is used ({r['stale_reason']})"))
    if r["unmatched_since_1982"]:
        issues.append(Issue("warning", BLANK_CHECK_REPORT, 0, f"{r['unmatched_since_1982']} films Blank Check "
                            "covered, from 1982 on, matched no film in our charts (not every film charted), "
                            + _examples(r["unmatched_since_1982_examples"], str)))
    return issues


def check_tmdb_report() -> list[Issue]:
    """The Box Office Game's hints: how many game films have them."""
    r = _report(TMDB_REPORT)
    if r is None:
        return []
    print(f"tmdb: hints for {r['with_details']} of {r['films']} game films ({r['with_tagline']} with a tagline, "
          f"{r['with_overview']} with a plot); {r['without_tmdb_id']} with no TMDB id; "
          f"{'token set' if r['token'] else 'no TMDB token'}")
    issues: list[Issue] = []
    if r["details_not_fetched"]:
        why = r["fetch"]["stopped"] if r["token"] else "no TMDB_API_TOKEN secret, so nothing is fetched"
        issues.append(Issue("warning", TMDB_REPORT, 0, f"{r['details_not_fetched']} game films have no TMDB hints "
                            f"yet ({why})"))
    return issues


# --- Distributors' full names -----------------------------------------------------

DISTRIBUTORS_REPORT = "distributors_report.json"


def check_distributors_report() -> list[Issue]:
    """The old site's distributor abbreviations: those with no full name yet, and names to look at."""
    r = _report(DISTRIBUTORS_REPORT)
    if r is None:
        return []
    print(f"distributors: full names for {r['named']} of {r['abbreviations']} abbreviations "
          f"({r['named_gross_share']:.2%} of their gross); status {r['status']}")
    issues: list[Issue] = []
    unnamed = [(n["charted"], n["status"]) for n in r["names"] if n["status"] != "ok"]
    if unnamed:
        issues.append(Issue("warning", DISTRIBUTORS_REPORT, 0, f"{len(unnamed)} distributor abbreviations stay as "
                            "charted, no archived film page named them (yet), biggest first, "
                            + _examples(unnamed, lambda x: f"{x[0]} ({x[1]})")))
    doubtful = [(d["charted"], d["name"]) for d in r["doubtful"]]
    if doubtful:
        issues.append(Issue("warning", DISTRIBUTORS_REPORT, 0, f"{len(doubtful)} full names don't have their "
                            "abbreviation's letters in order (check it's the same company), "
                            + _examples(doubtful, lambda x: f"{x[0]} = {x[1]}", limit=20)))
    return issues


SNAPSHOT_CORRECTIONS_REPORT = "snapshot_corrections_report.json"


def check_snapshot_corrections_report() -> list[Issue]:
    """Cited chart totals (data/manual/snapshot_corrections.csv) that weren't put on their chart row."""
    r = _report(SNAPSHOT_CORRECTIONS_REPORT)
    if r is None or not r["rows"]:
        return []
    print(f"snapshot corrections: {len(r['applied'])} of {r['rows']} cited chart totals applied: "
          + "; ".join(f"{a['release_id']} {a['weekend_end']} {a['charted']:,} -> {a['corrected']:,}"
                      for a in r["applied"]))
    return [Issue("error", SNAPSHOT_CORRECTIONS_REPORT, 0,
                  f"the correction for {u['release_id']} {u['weekend_end']} {u['title']!r} "
                  f"(snapshot_corrections.csv) isn't applied: {u['problem']}") for u in r["unapplied"]]


THEATERS_REPORT = "theaters_report.json"


def check_theaters_report() -> list[Issue]:
    """stat695data's missing theater counts (1,000 or more), read from the archived charts: weekends
    not every count could be settled for (the record charts leave them out of the theater charts),
    weekends not read yet, and counts to look at."""
    r = _report(THEATERS_REPORT)
    if r is None:
        return []
    print(f"theaters: {r['filled']} of {r['rows_missing']} missing theater counts filled from archived charts "
          f"({r['none_on_chart']} listed with none, {r['unsettled']} unsettled) on {r['weekends']} weekends "
          f"{r['statuses']}; matched {r['matches']}; {r['stat695_checked']} of stat695data's own counts checked, "
          f"{r['disagreements']} differ; {r['gross_differs']} filled rows' grosses differ from the chart by 2%+")
    issues: list[Issue] = []
    gaps = r.get("gaps") or []
    if gaps:
        def fmt(g: dict) -> str:
            films = ", ".join(f"{x['title'] or x['release_id']}" for x in g["unsettled_rows"][:3])
            return f"{g['weekend_end']} {g['status']} ({g['unsettled']} unsettled: {films})"
        issues.append(Issue("warning", THEATERS_REPORT, 0, f"{len(gaps)} weekends of 1982-2016 still lack theater "
                            "counts the archived charts couldn't give, so the theater record charts leave them "
                            "out: " + _examples(gaps, fmt, limit=GAPS_LISTED)))
    left = {s: n for s, n in r["statuses"].items() if s in ("not_fetched", "error", "not_cached")}
    if left:
        issues.append(Issue("warning", THEATERS_REPORT, 0, f"{sum(left.values())} weekend charts not read yet "
                            f"for theater counts {left}, first {r.get('first_unfetched')} "
                            f"({r.get('stopped') or 'fetch errors'}); the next pass reads them"))
    if r["disagreements"]:
        issues.append(Issue("warning", THEATERS_REPORT, 0, f"{r['disagreements']} of stat695data's own theater "
                            "counts differ from the archived chart's, "
                            + _examples(r["disagreement_examples"],
                                        lambda d: f"{d['release_id']} {d['weekend_end']}: {d['stat695']} vs "
                                                  f"{d['chart']}")))
    if r["fills_under_1000"]:
        issues.append(Issue("warning", THEATERS_REPORT, 0, f"{r['fills_under_1000']} filled counts are under "
                            "1,000, where stat695data's empty count should be one with a thousands comma, "
                            + _examples(r["fills_under_1000_examples"],
                                        lambda f: f"{f['release_id']} {f['weekend_end']}: {f['theaters']}")))
    return issues


DAILY_REPORT = "daily_report.json"
DAILY_COLUMNS = ("release_id", "day", "day_num", "gross", "theaters", "to_date", "rank", "is_estimate", "label",
                 "source", "capture_url")
DAILY_WEEKEND_TOLERANCE = 0.03  # a weekend's days and its chart may differ this much (estimates, late actuals)
DAILY_EARLY_DAYS = 14  # a run starting longer than this before its release's opening is flagged


def check_daily_report() -> list[Issue]:
    """The daily grosses step: releases of 2002 on that no archived page gave daily figures for (the
    daily charts leave them out), runs whose page was captured before they ended, releases not read yet."""
    r = _report(DAILY_REPORT)
    if r is None:
        return []
    print(f"daily: {r['read']} of {r['releases']} releases of 2002 on read ({r['days']} days, {r['incomplete']} "
          f"captured before their run ended) {r['statuses']}; {r['cdx_queries']} CDX queries, "
          f"{r['requests']} requests in {r['minutes']} min")
    issues: list[Issue] = []
    missing = {s: n for s, n in r["statuses"].items() if s in ("no_capture", "no_page", "no_data", "other_run")}
    if missing:
        issues.append(Issue("warning", DAILY_REPORT, 0, f"{sum(missing.values())} releases of 2002 on have no "
                            f"archived daily figures {missing}, so the daily charts leave them out, "
                            + _examples(r["missing_examples"], lambda m: f"{m['title'] or m['release_id']} "
                                                                         f"({m['status']}, ${m['total_gross']:,})")))
    if r.get("trimmed"):
        issues.append(Issue("warning", DAILY_REPORT, 0, f"{r['trimmed']} releases' pages also list the days of "
                            "another run of the film, left out (each release keeps the run that overlaps its "
                            "weekend charts), "
                            + _examples(r["trimmed_examples"], lambda m: f"{m['title'] or m['release_id']}: "
                                        f"{m['days']} days from {m['first_left_out']} to {m['last_left_out']}, "
                                        f"kept from {m['first_day']}")))
    if r["incomplete"]:
        issues.append(Issue("warning", DAILY_REPORT, 0, f"{r['incomplete']} releases' daily runs stop before their "
                            "last weekend (the newest page was captured mid-run), "
                            + _examples(r["incomplete_examples"], lambda m: f"{m['title'] or m['release_id']} "
                                        f"to {m['last_day']}, last weekend {m['last_weekend']}")))
    left = {s: n for s, n in r["statuses"].items() if s in ("not_fetched", "error", "not_cached")}
    if left:
        issues.append(Issue("warning", DAILY_REPORT, 0, f"{sum(left.values())} releases not read yet for daily "
                            f"grosses {left}, first {r.get('first_unfetched')} ({r.get('stopped') or 'fetch errors'}); "
                            "the next pass reads them"))
    return issues


INTL_REPORT = "intl_report.json"


def check_intl_report() -> list[Issue]:
    """The overseas step (old Foreign tabs and overseas weekend pages): what was read, releases whose
    archived pages couldn't be read. Releases not read yet are a backfill, a batch a build: noted,
    not warned about."""
    r = _report(INTL_REPORT)
    if r is None:
        return []
    print(f"intl: {r['read']} of {r['releases']} releases read ({r['with_weekends']} with overseas weekends, "
          f"{r['markets']} market rows, {r['weekends']} weekends) {r['statuses']}; {r['cdx_queries']} CDX queries, "
          f"{r['requests']} requests in {r['minutes']} min"
          + (f"; {r['unfetched']} left for later builds, first {r['first_unfetched']}" if r.get("unfetched") else ""))
    issues: list[Issue] = []
    if r["statuses"].get("no_page"):
        n = r["statuses"]["no_page"]
        whose = "release's" if n == 1 else "releases'"
        issues.append(Issue("warning", INTL_REPORT, 0, f"{n} {whose} archived Foreign tabs "
                            "aren't readable (an error or outage page), so their film pages have no overseas figures, "
                            + _examples([m for m in r["missing_examples"] if m["status"] == "no_page"],
                                        lambda m: f"{m['title'] or m['release_id']} ({m['legacy_id']})")))
    return issues


INTL_TITLES_REPORT = "intl_titles_report.json"


def check_intl_titles_report() -> list[Issue]:
    """The overseas grosses from archived title pages: what was read, pages that couldn't be read, and
    films whose markets add up to more than their International total (shown as given). Films not read
    yet are a backfill, a batch a build: noted, not warned about."""
    r = _report(INTL_TITLES_REPORT)
    if r is None:
        return []
    print(f"intl_titles: {r['read']} of {r['films']} films with no Foreign tab have overseas markets from a title page "
          f"({r['markets']} market rows) {r['statuses']}; {r['requests']} requests in {r['minutes']} min"
          + (f"; {r['unfetched']} left for later builds, first {r['first_unfetched']}" if r["unfetched"] else ""))
    print(f"intl_titles by year opened: {r['by_year']}")
    issues: list[Issue] = []
    if n := r["statuses"].get("no_page"):
        issues.append(Issue("warning", INTL_TITLES_REPORT, 0, f"{n} films' archived title pages aren't readable, "
                            + _examples(r["no_page_examples"], lambda m: f"{m['title']} ({m['title_id']})")))
    if r["over_total"]:
        issues.append(Issue("warning", INTL_TITLES_REPORT, 0, f"{len(r['over_total'])} films' overseas markets add up "
                            "to over 5% more than the page's International total (shown as given), "
                            + _examples(r["over_total"], lambda m: f"{m['title']} ({m['title_id']}): "
                                                                   f"{m['markets']:,} against {m['foreign_total']:,}")))
    return issues


INTL_WEEKENDS_COLUMNS = ("release_id", "weekend_start", "weekend_end", "week", "rank", "weekend_gross",
                         "territories", "to_date", "capture_url")


def check_intl() -> list[Issue]:
    """The overseas weekends (intl_weekends.parquet). Broken keys are errors. Flagged, not fixed: an
    overseas gross to date that goes down from one weekend to the next (Box Office Mojo revised a
    market's figure); the film pages show the figures as the page gave them."""
    path = _site_table("intl_weekends")
    if path is None:
        return []
    name = "intl_weekends.parquet"
    con = _connect()
    _view(con, "w", path)
    cols = [r[0] for r in con.execute("DESCRIBE w").fetchall()]
    missing_cols = [c for c in INTL_WEEKENDS_COLUMNS if c not in cols]
    if missing_cols:
        con.close()
        return [Issue("error", name, 0, f"missing columns {missing_cols}")]
    issues: list[Issue] = []
    nulls = con.execute("SELECT count(*) FROM w WHERE release_id IS NULL OR weekend_start IS NULL").fetchall()[0][0]
    if nulls:
        issues.append(Issue("error", name, 0, f"{nulls} rows have no release_id or weekend_start"))
    dups = con.execute("SELECT release_id, weekend_start, count(*) FROM w GROUP BY ALL HAVING count(*) > 1 "
                       "ORDER BY ALL").fetchall()
    if dups:
        issues.append(Issue("error", name, 0, f"{len(dups)} (release_id, weekend_start) pairs appear more than once, "
                            + _examples(dups, lambda r: f"{r[0]} on {r[1]} x{r[2]}")))
    rel = _site_table("releases")
    if rel is not None:
        _view(con, "r", rel)
    else:
        con.execute("CREATE VIEW r AS SELECT NULL::VARCHAR AS release_id, NULL::VARCHAR AS title WHERE false")
    down = con.execute("""
        WITH s AS (
            SELECT release_id, weekend_end, to_date,
                   lag(to_date) OVER (PARTITION BY release_id ORDER BY weekend_start) AS before
            FROM w)
        SELECT coalesce(any_value(r.title), s.release_id), min(s.weekend_end), count(*)
        FROM s LEFT JOIN r USING (release_id)
        WHERE s.to_date < s.before
        GROUP BY s.release_id ORDER BY 1""").fetchall()
    if down:
        whose = "release's" if len(down) == 1 else "releases'"
        issues.append(Issue("warning", name, 0, f"{len(down)} {whose} overseas gross "
                            "to date goes down from one weekend to the next (as Box Office Mojo's page gave it; "
                            "shown as given), " + _examples(down, lambda r: f"{r[0]} first on {r[1]} "
                                                                           f"({r[2]} weekend{'' if r[2] == 1 else 's'})")))
    n, n_rel = con.execute("SELECT count(*), count(DISTINCT release_id) FROM w").fetchall()[0]
    con.close()
    print(f"intl: {n} overseas weekends of {n_rel} releases")
    return issues


FINALS_REPORT = "finals_report.json"


def check_finals_report() -> list[Issue]:
    """The finals step: the old yearly charts read for final totals, pages never readable (their films
    keep their last charted totals), pages not read yet."""
    r = _report(FINALS_REPORT)
    if r is None:
        return []
    print(f"finals: {r['yearly_pages']} yearly chart pages {r['page_status']}, {r['yearly_rows']} films; "
          f"{r['release_pages_read']} of {r['release_pages']} release pages (2017 on) read from the daily step's "
          f"cache; {r['requests']} requests in {r['minutes']} min")
    issues: list[Issue] = []
    bad = [p for p in r["pages"] if p["status"] == "unreadable"]
    if bad:
        issues.append(Issue("warning", FINALS_REPORT, 0, f"{len(bad)} yearly chart pages are archived but no capture "
                            "tried is the chart, so their films keep their last charted totals, "
                            + _examples(bad, lambda p: f"{p['page']} ({p.get('error')})")))
    left = [p for p in r["pages"] if p["status"] in ("not_fetched", "error", "not_cached")]
    if left:
        issues.append(Issue("warning", FINALS_REPORT, 0, f"{len(left)} yearly chart pages not read yet for final "
                            f"totals, first {r.get('first_unfetched')} ({r.get('stopped') or 'fetch errors'}); "
                            "the next pass reads them"))
    return issues


FIRST_RUNS_REPORT = "first_runs_report.json"


def left_to_read(r: dict) -> int:
    """The first_runs report's title pages that a later pass still has to read."""
    return sum(n for s, n in r["status"].items() if s in ("not_fetched", "error", "not_cached"))


def check_first_runs_report() -> list[Issue]:
    """The first_runs step: the title pages of pre-1982 films that came back to the charts, read for
    their first runs. Pages archived but never readable, first runs left out because the page's
    original release isn't a US one before 1982 or the film opened before the first ticket price, and
    pages not read yet."""
    r = _report(FIRST_RUNS_REPORT)
    if r is None:
        return []
    print(f"first_runs: {r['films']} pre-1982 films that came back to the charts {r['status']}; "
          f"{r['found']} first runs found (${r['found_gross']:,}), put on the films as baselines; "
          f"{r['requests']} requests in {r['minutes']} min")
    if r["found_examples"]:
        print("  biggest: " + "; ".join(f"{f['title']} ${f['domestic']:,} ({f['start']})" for f in r["found_examples"][:10]))
    issues: list[Issue] = []
    bad = r.get("unreadable_examples") or []
    if r["status"].get("unreadable"):
        issues.append(Issue("warning", FIRST_RUNS_REPORT, 0, f"{r['status']['unreadable']} title pages are archived "
                            "but no capture tried is the title page, "
                            + _examples(bad, lambda x: f"{x['title_id']} ({x['error']})")))
    odd = r.get("not_first_us_run_examples") or []
    if r["status"].get("not_first_us_run"):
        issues.append(Issue("warning", FIRST_RUNS_REPORT, 0, f"{r['status']['not_first_us_run']} title pages give an "
                            "Original Release figure that isn't a US run before 1982 (left out), "
                            + _examples(odd, lambda x: f"{x['title_id']} {x['title']}: ${x['domestic']:,} from "
                                                       f"{x['start']}, earliest {x['earliest']} ({x['earliest_market']})")))
    for x in r.get("excluded") or []:
        print(f"  left out (first_run_exclusions.csv): {x['title']} ${x['domestic']:,}: {x['reason']}")
    unused = r.get("exclusions_unused") or []
    if unused and not left_to_read(r):
        issues.append(Issue("warning", "first_run_exclusions.csv", 0, f"{len(unused)} rows left nothing out (the film "
                            "wasn't read, or its title page no longer gives that figure): " + ", ".join(unused)))
    early = r.get("before_ticket_prices") or []
    if early:
        issues.append(Issue("warning", FIRST_RUNS_REPORT, 0, f"{len(early)} first runs left out: the films opened "
                            f"before {r['first_priced_year']}, the first year with an average ticket price, so "
                            "their admissions can't be counted, "
                            + _examples(early, lambda x: f"{x['title_id']} {x['title']} ({x['year']}): ${x['domestic']:,}")))
    left = left_to_read(r)
    if left:
        issues.append(Issue("warning", FIRST_RUNS_REPORT, 0, f"{left} title pages not read yet for pre-1982 first "
                            f"runs, first {r.get('first_unfetched')} ({r.get('stopped') or 'fetch errors'}); "
                            "the next pass reads them"))
    return issues


def check_daily() -> list[Issue]:
    """The daily grosses (daily.parquet). Broken keys are errors. Flagged, not fixed: runs with days
    missing, day numbers that skip, runs that don't start on day 1 (the opening-day charts leave
    them out), grosses to date that go down, weekends whose days don't add up to the weekend
    chart's gross (Friday to the chart's last day, a holiday Monday included), runs that start
    weeks before the release opened, and a film's days under two releases. A release opened on its
    release date or on the weekend its first chart's week number counts back to (a limited or event
    opening can chart weeks later, at week 3 or 7), whichever is earlier."""
    path = _site_table("daily")
    if path is None:
        return []
    name = "daily.parquet"
    con = _connect()
    _view(con, "d", path)
    cols = [r[0] for r in con.execute("DESCRIBE d").fetchall()]
    missing_cols = [c for c in DAILY_COLUMNS if c not in cols]
    if missing_cols:
        con.close()
        return [Issue("error", name, 0, f"missing columns {missing_cols}")]

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    issues: list[Issue] = []
    n, n_rel, first, last = rows("SELECT count(*), count(DISTINCT release_id), min(day), max(day) FROM d")[0]
    nulls = rows("SELECT count(*) FROM d WHERE release_id IS NULL OR day IS NULL OR gross IS NULL")[0][0]
    if nulls:
        issues.append(Issue("error", name, 0, f"{nulls} rows have no release_id, day or gross"))
    dups = rows("SELECT release_id, day, count(*) FROM d GROUP BY ALL HAVING count(*) > 1 ORDER BY ALL")
    if dups:
        issues.append(Issue("error", name, 0, f"{len(dups)} (release_id, day) pairs appear more than once, "
                            + _examples(dups, lambda r: f"{r[0]} on {r[1]} x{r[2]}")))

    con.execute("""
        CREATE TEMP TABLE t AS SELECT release_id, day, day_num, to_date,
            lag(day) OVER w AS prev_day, lag(day_num) OVER w AS prev_num, lag(to_date) OVER w AS prev_to_date
        FROM d WINDOW w AS (PARTITION BY release_id ORDER BY day)""")
    gaps = rows("""SELECT release_id, prev_day, day, date_diff('day', prev_day, day) - 1 FROM t
                   WHERE date_diff('day', prev_day, day) > 1 ORDER BY release_id, day""")
    if gaps:
        issues.append(Issue("warning", name, 0, f"{len({g[0] for g in gaps})} releases have days missing from their "
                            f"daily run ({sum(g[3] for g in gaps)} days in {len(gaps)} gaps), "
                            + _examples(gaps, lambda r: f"{r[0]} between {r[1]} and {r[2]} ({r[3]} days)")))
    skips = rows("""SELECT release_id, day, prev_num, day_num FROM t
                    WHERE date_diff('day', prev_day, day) = 1 AND day_num <> prev_num + 1 ORDER BY release_id, day""")
    if skips:
        issues.append(Issue("warning", name, 0, f"day numbers skip {len(skips)} times in "
                            f"{len({s[0] for s in skips})} releases, "
                            + _examples(skips, lambda r: f"{r[0]} {r[1]}: day {r[2]} then {r[3]}")))
    late_start = rows("""SELECT release_id, min(day), arg_min(day_num, day) FROM d GROUP BY release_id
                         HAVING arg_min(day_num, day) IS DISTINCT FROM 1 ORDER BY release_id""")
    if late_start:
        issues.append(Issue("warning", name, 0, f"{len(late_start)} releases' daily runs don't start on day 1, so "
                            "the opening-day and opening-week charts leave them out, "
                            + _examples(late_start, lambda r: f"{r[0]} starts {r[1]} (day {r[2]})")))
    down = rows("""SELECT release_id, day, prev_to_date, to_date FROM t WHERE to_date < prev_to_date
                   ORDER BY release_id, day""")
    if down:
        issues.append(Issue("warning", name, 0, f"gross to date goes down {len(down)} times in "
                            f"{len({x[0] for x in down})} releases (flagged, not fixed), "
                            + _examples(down, lambda r: f"{r[0]} {r[1]}: {r[2]:,} -> {r[3]:,}")))

    checked = differ = 0
    rels = _site_table("releases")
    if rels is not None:
        _view(con, "r", rels)
    dated = rels is not None and "release_date" in [c[0] for c in con.execute("DESCRIBE r").fetchall()]
    snaps = _site_table("snapshots")
    if snaps is not None:
        _view(con, "s", snaps)
        # A weekend runs from its Friday to the chart's last day: Sunday, or a holiday Monday.
        sums = rows(f"""
            WITH w AS (
                SELECT release_id, weekend_end, weekend_gross,
                       weekend_end - CAST((dayofweek(weekend_end) + 2) % 7 AS INTEGER) AS fri
                FROM s WHERE weekend_gross IS NOT NULL AND release_id IN (SELECT DISTINCT release_id FROM d))
            , sums AS (
                SELECT w.release_id, w.weekend_end, w.weekend_gross, sum(d.gross) AS days
                FROM w JOIN d ON d.release_id = w.release_id AND d.day BETWEEN w.fri AND w.weekend_end
                GROUP BY w.release_id, w.weekend_end, w.weekend_gross, w.fri
                HAVING count(*) = date_diff('day', w.fri, w.weekend_end) + 1)
            SELECT release_id, weekend_end, weekend_gross, days FROM sums
            ORDER BY abs(days - weekend_gross) / greatest(weekend_gross, 1) DESC, release_id, weekend_end""")
        checked = len(sums)
        off = [x for x in sums if abs(x[3] - x[2]) > DAILY_WEEKEND_TOLERANCE * max(x[2], 1)]
        differ = len(off)
        if off:
            issues.append(Issue("warning", name, 0, f"{differ} of {checked} weekends' days don't add up to the "
                                f"weekend chart's gross (within {DAILY_WEEKEND_TOLERANCE:.0%}), "
                                + _examples(off, lambda r: f"{r[0]} {r[1]}: days {r[3]:,}, chart {r[2]:,}")))
        # The Friday of the release's first chart's weekend, less a week for each week before it.
        numbered = "weeks" in [c[0] for c in con.execute("DESCRIBE s").fetchall()]
        early = rows(f"""
            WITH f AS (SELECT release_id, min(weekend_end) AS first,
                              {"arg_min(weeks, weekend_end)" if numbered else "CAST(NULL AS INTEGER)"} AS weeks
                       FROM s WHERE release_id IS NOT NULL GROUP BY release_id),
            o AS (SELECT f.*, {"r.release_date" if dated else "CAST(NULL AS DATE)"} AS release_date,
                         CAST(f.first - CAST((dayofweek(f.first) + 2) % 7 AS INTEGER)
                              - 7 * greatest(coalesce(f.weeks, 1) - 1, 0) AS DATE) AS counted
                  FROM f {"LEFT JOIN r USING (release_id)" if dated else ""})
            SELECT d.release_id, min(d.day), any_value(o.first), any_value(o.weeks), any_value(o.release_date)
            FROM d JOIN o USING (release_id)
            GROUP BY d.release_id
            HAVING min(d.day) < least(coalesce(any_value(o.release_date), any_value(o.counted)), any_value(o.counted))
                                - INTERVAL {DAILY_EARLY_DAYS} DAY
            ORDER BY 1""")
        if early:
            issues.append(Issue("warning", name, 0, f"{len(early)} releases' daily runs start more than "
                                f"{DAILY_EARLY_DAYS} days before the release opened (another run's days?), "
                                + _examples(early, lambda r: f"{r[0]} from {r[1]}, first weekend {r[2]}"
                                            + (f" (week {r[3]})" if r[3] is not None else "")
                                            + (f", released {r[4]}" if r[4] else ""))))
    if rels is not None:
        twice = rows("""
            SELECT r.title_id, d.day, string_agg(DISTINCT d.release_id, ' ' ORDER BY d.release_id)
            FROM d JOIN r USING (release_id) WHERE r.title_id IS NOT NULL
            GROUP BY r.title_id, d.day HAVING count(DISTINCT d.release_id) > 1 ORDER BY 1, 2""")
        if twice:
            issues.append(Issue("warning", name, 0, f"{len({x[0] for x in twice})} films have days under two "
                                f"releases or more ({len(twice)} days: one run read twice?), "
                                + _examples(twice, lambda r: f"{r[0]} {r[1]}: {r[2]}")))
    print(f"daily: {n} days of {n_rel} releases from {first} to {last}; {checked} weekends with every day checked "
          f"against the weekend charts, {differ} differ by {DAILY_WEEKEND_TOLERANCE:.0%} or more")
    con.close()
    return issues


STUDIOS_REPORT = "studios_report.json"
GENRES_REPORT = "genres_report.json"


def check_studios_report() -> list[Issue]:
    """The studio totals' grouping: distributor_groups.csv rows that match no distributor name
    (misspelt, or a name the data doesn't have), and names counted as one because they differ
    only in capitals and punctuation."""
    r = _report(STUDIOS_REPORT)
    if r is None:
        return []
    print(f"studios: {r['studios']} studios from {r['names']} distributor names ({r['grouped_names']} grouped); "
          + "; ".join(f"{g['studio']} = {' + '.join(g['names'])}" for g in r["groups"][:10]))
    issues: list[Issue] = []
    if r["unused_groups"]:
        issues.append(Issue("warning", "distributor_groups.csv", 0, f"{len(r['unused_groups'])} rows name a "
                            "distributor no release has (check the spelling against releases.distributor), "
                            + _examples(r["unused_groups"], lambda g: f"{g['name']!r} for {g['studio']}")))
    if r["respelled"]:
        print(f"  {len(r['respelled'])} studios charted under names that differ only in capitals and "
              "punctuation, counted as one: " + "; ".join(" = ".join(x["spellings"]) for x in r["respelled"][:20]))
    return issues


# --- Phase 3: the trade papers' all-time lists (re-release history before 1982) -------------

def check_trade_lists() -> list[Issue]:
    """The all-time lists' rentals, which rank the films before 1982 (rentals_leaderboard.sql):
    rows matched to no film (keyed by their printed title, so the same film printed two ways
    counts twice unless data/manual/trade_list_titles.csv links the two), titles linked there
    whose rows are matched to two films, a film on one list twice (unless its notes say the paper printed it twice:
    the site counts its bigger figure there), a figure lower than the film's on an earlier list
    (kept as printed, so its total steps down), and a film whose rentals beat its pre-1982
    baseline gross (rentals are a share of the gross, so one of the two is off)."""
    path = _site_table("trade_lists")
    if path is None:
        return []
    name = "trade_lists.parquet"
    issues: list[Issue] = []
    con = _connect()
    _view(con, "l", path)

    def rows(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    [(lists, total, below, films, stepped)] = rows("""
        SELECT count(DISTINCT (publication, list_date, list_title)), count(*), count(*) - count(rank),
               count(DISTINCT film_key),
               (SELECT count(*) FROM (SELECT film_key FROM l WHERE is_rental AND amount_usd IS NOT NULL
                                      GROUP BY film_key HAVING count(DISTINCT amount_usd) > 1))
        FROM l""")
    print(f"trade_lists: {total} rows on {lists} lists ({below} from below the typed-in top), {films} films; "
          f"{stepped} films' rentals change from list to list (re-issues and corrections)")
    unmatched = rows("""SELECT title, min(year), count(*), min(list_date) FROM l WHERE title_id IS NULL
                        GROUP BY film_key, title ORDER BY 3 DESC, 1""")
    if unmatched:
        issues.append(Issue("warning", name, 0, f"{len(unmatched)} printed titles match no film, so they're "
                            "ranked by the printed title (a film printed two ways counts twice before 1982 "
                            "unless data/manual/trade_list_titles.csv links them), "
                            "most lists first, " + _examples(unmatched, lambda x: f"{x[0]} ({x[1]}, {x[2]} lists)",
                                                              limit=20)))
    report = paths.data_build() / "trade_lists_report.json"
    conflicts = json.loads(report.read_text(encoding="utf-8")).get("link_conflicts", []) if report.is_file() else []
    if conflicts:
        issues.append(Issue("warning", name, 0, f"{len(conflicts)} titles linked in trade_list_titles.csv are matched "
                            "to two films, so they still count apart: " + "; ".join(conflicts[:10])))
    twice = rows("""SELECT publication, list_date, film_key, string_agg(title, ' / ') FROM l
                    GROUP BY publication, list_date, list_title, film_key
                    HAVING count(*) > 1 AND NOT bool_and(coalesce(notes, '') LIKE 'Printed twice%')
                    ORDER BY 2""")
    if twice:
        issues.append(Issue("warning", name, 0, f"{len(twice)} films are on one list twice (a match to check), "
                            + _examples(twice, lambda x: f"{x[0]} {x[1]}: {x[3]}")))
    lower = rows("""SELECT title, list_date, before, amount_usd FROM (
                        SELECT title, list_date, amount_usd,
                               lag(amount_usd) OVER (PARTITION BY film_key ORDER BY list_date) AS before
                        FROM (SELECT * FROM l WHERE is_rental AND amount_usd IS NOT NULL
                              -- a film printed twice on one list counts its bigger figure there
                              QUALIFY row_number() OVER (PARTITION BY film_key, publication, list_date,
                                                         list_title ORDER BY amount_usd DESC) = 1))
                    WHERE amount_usd < before ORDER BY list_date, title""")
    if lower:
        issues.append(Issue("warning", name, 0, f"{len(lower)} figures are lower than the film's on the list "
                            "before (kept as printed, so the film's total steps down on that list's date), "
                            + _examples(lower, lambda x: f"{x[0]} {x[1]}: ${x[2]:,} to ${x[3]:,}", limit=20)))
    titles = _site_table("titles")
    if titles is not None:
        _view(con, "t", titles)
        over = rows("""SELECT t.title, max(l.amount_usd), CAST(t.pre1982_baseline_gross AS BIGINT) FROM l
                       JOIN t USING (title_id)
                       WHERE l.is_rental AND t.pre1982_baseline_gross IS NOT NULL AND NOT t.baseline_is_rental
                       GROUP BY t.title, t.pre1982_baseline_gross
                       HAVING max(l.amount_usd) > t.pre1982_baseline_gross ORDER BY 1""")
        if over:
            issues.append(Issue("warning", name, 0, f"{len(over)} films' rentals on a list are bigger than their "
                                "pre-1982 baseline gross (rentals are a share of the gross: check both sources), "
                                + _examples(over, lambda x: f"{x[0]}: ${x[1]:,} rentals, ${x[2]:,} gross")))
    con.close()
    return issues


# ---------------------------------------------------------------------------
# Each check is a zero-argument callable returning a list of Issue. Checks must
# flag anomalies, never silently fix them.
# ---------------------------------------------------------------------------
def check_sample_data() -> list[Issue]:
    """site/public/data must not hold `make sample-data` output (fictional films, made-up numbers)."""
    from .sample import is_sample_data

    if not is_sample_data():
        return []
    return [Issue("error", "site/public/data/manifest.json", 0,
                  "site/public/data holds sample data (make sample-data): fictional films and made-up numbers; "
                  "run make etl or make pull-data for real data")]


CHECKS: list[Callable[[], list[Issue]]] = [
    check_manual,
    check_sample_data,
    check_built_tables,
    check_stat695_report,
    check_bom_weekend_report,
    check_snapshots,
    check_releases,
    check_wikidata_report,
    check_match_report,
    check_titles,
    check_credits_report,
    check_credits,
    check_companies,
    check_genres,
    check_franchises,
    check_cpi_report,
    check_cpi,
    check_ticket_prices,
    check_cume_report,
    check_title_cume,
    check_blank_check_report,
    check_tmdb_report,
    check_distributors_report,
    check_snapshot_corrections_report,
    check_theaters_report,
    check_daily_report,
    check_daily,
    check_intl_report,
    check_intl_titles_report,
    check_intl,
    check_finals_report,
    check_first_runs_report,
    check_studios_report,
    check_trade_lists,
]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # film titles on a Windows console
        sys.stdout.reconfigure(errors="backslashreplace")
    issues: list[Issue] = []
    for check in CHECKS:
        issues.extend(check())
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    print()
    for issue in issues:
        print(issue)
    print(f"\nchecks: {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
