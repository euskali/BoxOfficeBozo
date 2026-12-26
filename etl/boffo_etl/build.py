"""Build orchestrator. Run with ``python -m boffo_etl.build``."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import polars as pl

from . import cume, genres, match, paths, studios, trade_lists, weekly_ones
from .fetch import FetchDisabledError
from .manual import load_manual, validate_manual_dir
from .sources import (blank_check, bom_weekend, cpi, credits, daily, distributors, finals, first_runs, international,
                      intl_titles, stat695, theaters, tmdb, totals_pages, wikidata, worldwide)

REQUIRE_DATA_FLAG = "BOFFO_REQUIRE_DATA"
# Fetching stops this long after the build starts (a data pass in build-data.yml times out at 330 min).
# The weekend charts and the theater counts have their own budgets inside it; the credits step
# gets what's left.
BUILD_MINUTES_FLAG = "BOFFO_BUILD_MINUTES"
DEFAULT_BUILD_MINUTES = 300.0

# Source steps: (name, milestone, callable or None if not implemented yet).
# Each step writes its per-source tables to data/build/.
STEPS: list[tuple[str, str, Callable[[], object] | None]] = [
    ("stat695", "M1", stat695.run),
    ("bom_weekend", "M2", bom_weekend.run),
    ("wikidata", "M3", wikidata.run),
    ("cpi", "M5", cpi.run),
]

# Shipped tables and the per-source parts in data/build/ they are combined from.
SNAPSHOT_SOURCES = ("stat695", "bom_weekend")
PUBLISHED = ("snapshots", "releases", "titles")

# releases.parquet as shipped: the per-source columns plus the new-site release id (rl...),
# for stat695 releases too when M2 stitched a carry-over film to one, and the distributor as
# charted (distributor itself is spelled out: "Buena Vista" for the old site's "BV").
PUBLISHED_RELEASE_SCHEMA = {**stat695.RELEASE_SCHEMA, "bom_release_id": pl.String, "distributor_charted": pl.String}
# snapshots.parquet as shipped: the per-source columns plus, for stat695data's rows, the archived
# chart their theater count was read from (the theaters step).
PUBLISHED_SNAPSHOT_SCHEMA = {**stat695.SNAPSHOT_SCHEMA, "theaters_capture_url": pl.String}
# ...plus how M3 matched each release to its title (match.METHODS), and a final total where the
# weekend charts stop short of it (data/manual/release_final_totals.csv, or the finals step's archived
# pages; null elsewhere).
RELEASES_OUT_SCHEMA = {**PUBLISHED_RELEASE_SCHEMA, "match_method": pl.String, **match.FINAL_SCHEMA}


def _table_entry(path: Path) -> dict:
    data = path.read_bytes()
    return {
        "name": path.stem,
        "file": path.name,
        "rows": pl.scan_parquet(path).select(pl.len()).collect().item(),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _put_entry(tables: list[dict], path: Path) -> None:
    """Add a table's manifest entry, or replace the one a step before wrote for the same file."""
    entry = _table_entry(path)
    at = next((i for i, t in enumerate(tables) if t["name"] == entry["name"]), None)
    if at is None:
        tables.append(entry)
    else:
        tables[at] = entry


def assemble_releases(releases: pl.DataFrame, snapshots: pl.DataFrame, links: pl.DataFrame | None,
                      names: pl.DataFrame | None = None) -> pl.DataFrame:
    """Add bom_release_id, spell out the old site's distributor abbreviations (``names``, from the
    distributors step; the name as charted stays in distributor_charted), and recount each
    release's weekends across all sources.

    A stat695 release that M2 stitched to an rl release keeps charting after
    2016, so its first/last weekend and weekend count come from every snapshot.
    """
    # Only new-site keys are rl ids; an old-style 2017-2019 page keys by legacy id.
    own = pl.when((pl.col("source") == bom_weekend.SOURCE) & pl.col("source_key").str.starts_with("rl"))         .then(pl.col("source_key"))
    out = distributors.apply(releases.with_columns(own.alias("bom_release_id")), names)
    if links is not None and links.height:
        out = out.join(links.select("release_id", pl.col("bom_release_id").alias("_linked")),
                       on="release_id", how="left").with_columns(
            pl.coalesce("bom_release_id", "_linked").alias("bom_release_id")).drop("_linked")
    spans = snapshots.group_by("release_id").agg(
        pl.col("weekend_end").min().alias("_first"), pl.col("weekend_end").max().alias("_last"),
        pl.col("weekend_end").n_unique().cast(pl.Int32).alias("_n"))
    out = (out.join(spans, on="release_id", how="left")
           .with_columns(pl.coalesce("_first", "first_weekend").alias("first_weekend"),
                         pl.coalesce("_last", "last_weekend").alias("last_weekend"),
                         pl.coalesce("_n", "weekends").alias("weekends"))
           .drop("_first", "_last", "_n"))
    return out.select(list(PUBLISHED_RELEASE_SCHEMA)).cast(PUBLISHED_RELEASE_SCHEMA).sort("first_weekend", "release_id")


SNAPSHOT_CORRECTIONS_REPORT = "snapshot_corrections_report.json"


def correct_snapshots(snapshots: pl.DataFrame, corrections: list[dict]) -> tuple[pl.DataFrame, dict]:
    """Put each cited total (``data/manual/snapshot_corrections.csv``) on its chart row, found by
    release_id and weekend_end, where the archived chart misprints the total gross. A row is applied
    only while the chart still gives the total it corrects (charted_total_usd): a chart row that's
    gone, or that now gives another figure, is left as it is and listed for ``make check``."""
    have = {(rid, we): g for rid, we, g in snapshots.select("release_id", "weekend_end", "total_gross").iter_rows()}
    fixes: dict[tuple, int] = {}
    applied, unapplied = [], []
    for c in corrections:
        key = (c["release_id"], c["weekend_end"])
        entry = {"release_id": c["release_id"], "weekend_end": str(c["weekend_end"]), "title": c["title"],
                 "charted": c["charted_total_usd"], "corrected": c["total_gross_usd"]}
        if key not in have:
            unapplied.append({**entry, "problem": "no chart row for this release on this weekend"})
        elif have[key] != c["charted_total_usd"]:
            unapplied.append({**entry, "problem": f"the chart gives {have[key]:,}, not {c['charted_total_usd']:,}"})
        else:
            fixes[key] = c["total_gross_usd"]
            applied.append(entry)
    if fixes:
        fix = pl.DataFrame({"release_id": [k[0] for k in fixes], "weekend_end": [k[1] for k in fixes],
                            "_fixed": list(fixes.values())},
                           schema={"release_id": pl.String, "weekend_end": pl.Date, "_fixed": pl.Int64})
        cols = snapshots.columns
        snapshots = (snapshots.join(fix, on=["release_id", "weekend_end"], how="left")
                     .with_columns(pl.coalesce("_fixed", "total_gross").cast(snapshots.schema["total_gross"])
                                   .alias("total_gross"))
                     .select(cols))
    return snapshots, {"rows": len(corrections), "applied": applied, "unapplied": unapplied}


def _parts(table: str) -> list[pl.DataFrame]:
    files = [paths.data_build() / f"{src}_{table}.parquet" for src in SNAPSHOT_SOURCES]
    return [pl.read_parquet(p) for p in files if p.is_file()]


def publish_tables() -> list[dict]:
    """Combine per-source parts, match releases to titles (M3), write site/public/data/<table>.parquet."""
    snaps = _parts("snapshots")
    rels = _parts("releases")
    if not snaps and not rels:
        return []
    snapshots = (pl.concat(snaps, how="diagonal_relaxed").sort("weekend_end", "rank", "release_id", nulls_last=True)
                 if snaps else pl.DataFrame(schema=stat695.SNAPSHOT_SCHEMA))
    # stat695data's missing theater counts, read from the archived charts (the theaters step), and
    # where each was read: snapshots.theaters_capture_url.
    snapshots = theaters.apply(snapshots, theaters.fills_table())
    # Chart totals the archived charts misprint, corrected from cited figures (data/manual).
    snapshots, fixed = correct_snapshots(snapshots, load_manual("snapshot_corrections.csv"))
    paths.data_build().mkdir(parents=True, exist_ok=True)
    (paths.data_build() / SNAPSHOT_CORRECTIONS_REPORT).write_text(json.dumps(fixed, indent=2) + "\n", encoding="utf-8")
    if fixed["rows"]:
        print(f"  snapshot corrections: {len(fixed['applied'])} of {fixed['rows']} cited chart totals applied"
              + "".join(f"; not applied: {u['release_id']} {u['weekend_end']} ({u['problem']})"
                        for u in fixed["unapplied"]))
    outputs: dict[str, pl.DataFrame] = {"snapshots": snapshots}
    if rels:
        links_path = paths.data_build() / "bom_weekend_links.parquet"
        links = pl.read_parquet(links_path) if links_path.is_file() else None
        combined = pl.concat(rels, how="diagonal_relaxed")
        # Films on the old yearly charts that never reached a weekend chart: film pages, no rankings.
        uncharted, report = finals.uncharted_releases(finals.table(), combined, stat695.RELEASE_SCHEMA)
        print(f"  uncharted: {report['added']} films on the yearly charts with no weekend chart added as releases"
              f" ({report.get('cited_open_date', 0)} dated by uncharted_open_dates.csv,"
              f" {report.get('before_1982', 0)} from before 1982 left out, {report.get('no_open_date', 0)} with no"
              f" opening day left out{': ' + '; '.join(report['no_open_date_examples']) if report.get('no_open_date') else ''})")
        if uncharted.height:
            combined = pl.concat([combined, uncharted], how="diagonal_relaxed")
        releases = assemble_releases(combined, snapshots, links, distributors.names_table())
        matched = match.apply(releases, snapshots)
        outputs = {"snapshots": matched.snapshots, "releases": matched.releases.select(list(RELEASES_OUT_SCHEMA)),
                   "titles": matched.titles}
    tables = []
    for name in PUBLISHED:
        if name in outputs:
            out = paths.site_data() / f"{name}.parquet"
            outputs[name].write_parquet(out)
            tables.append(_table_entry(out))
    return tables


def write_manifest(tables: list | None = None) -> None:
    manifest = {
        "schema_version": 1,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": os.environ.get("GITHUB_SHA") or None,
        "tables": tables or [],
    }
    out = paths.site_data() / "manifest.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _build_minutes() -> float:
    try:
        return float(os.environ.get(BUILD_MINUTES_FLAG, DEFAULT_BUILD_MINUTES))
    except ValueError:
        return DEFAULT_BUILD_MINUTES


def main(argv: list[str] | None = None) -> int:
    started = time.monotonic()
    for d in (paths.data_raw(), paths.data_build(), paths.site_data()):
        d.mkdir(parents=True, exist_ok=True)

    issues = validate_manual_dir(paths.data_manual())
    for issue in issues:
        print(issue)
    if any(i.severity == "error" for i in issues):
        print("build aborted: fix manual CSV errors first", file=sys.stderr)
        return 1

    fetch_on = os.environ.get("BOFFO_FETCH") == "1"
    require = os.environ.get(REQUIRE_DATA_FLAG) == "1"
    print(f"network fetching: {'ENABLED (BOFFO_FETCH=1)' if fetch_on else 'disabled (set BOFFO_FETCH=1 in CI to enable)'}")

    for name, milestone, step in STEPS:
        if step is None:
            print(f"step {name}: skipped, not implemented until {milestone}")
            continue
        print(f"step {name}: running")
        try:
            step()
        except FetchDisabledError as exc:
            if require:
                print(f"step {name}: FAILED, {REQUIRE_DATA_FLAG}=1 and {exc}", file=sys.stderr)
                return 1
            print(f"step {name}: skipped, its raw input is not cached in data/raw/ (data is fetched in CI)")

    # The old site's distributor abbreviations, spelled out from its archived film pages: before
    # publishing, which applies them. Optional: without them the releases keep the abbreviations.
    print("step distributors: running")
    try:
        distributors.run(deadline=started + _build_minutes() * 60)
    except FetchDisabledError as exc:
        print(f"step distributors: skipped, {exc}")

    # stat695data's theater counts of 1,000 or more, from the archived charts it was scraped from:
    # before publishing, which fills them in. Optional: without them those counts stay empty, and
    # the record charts leave their weekends out.
    print("step theaters: running")
    try:
        theaters.run(deadline=started + _build_minutes() * 60)
    except FetchDisabledError as exc:
        print(f"step theaters: skipped, {exc}")

    # Final totals of runs that went on after their last weekend chart, from the old site's archived
    # yearly charts and the release pages the daily step cached: before publishing, which puts them
    # on the releases. Optional: without them a release's total is its last charted one (or a cited
    # final total from data/manual).
    print("step finals: running")
    try:
        finals.run(deadline=started + _build_minutes() * 60)
    except FetchDisabledError as exc:
        print(f"step finals: skipped, {exc}")

    tables = publish_tables()
    # M4 runs on the matched titles, so after publishing them.
    if any(t["name"] == "titles" for t in tables):
        print("step credits: running")
        try:
            for p in credits.run(deadline=started + _build_minutes() * 60):
                _put_entry(tables, p)  # titles.parquet again, with Wikidata's ratings filled in
        except FetchDisabledError as exc:
            if require:
                print(f"step credits: FAILED, {REQUIRE_DATA_FLAG}=1 and {exc}", file=sys.stderr)
                return 1
            print("step credits: skipped, its raw input is not cached in data/raw/ (data is fetched in CI)")
        # The first runs of pre-1982 films that came back to the charts, from Box Office Mojo's
        # archived title pages, put on the titles as baselines: after credits (which writes
        # titles.parquet again) and before cume, which counts them. Optional: without them those
        # films count only their runs since 1982, and their pages say so.
        print("step first_runs: running")
        try:
            for p in first_runs.run(deadline=started + _build_minutes() * 60):
                _put_entry(tables, p)  # titles.parquet again, with the first runs as baselines
        except FetchDisabledError as exc:
            print(f"step first_runs: skipped, {exc}")
        # M5 prices every period's gross in CPI dollars and admissions: after matching, so the
        # title totals are final, and with the cpi step's table.
        print("step cume: running")
        try:
            tables += [_table_entry(p) for p in cume.run()]
        except FetchDisabledError as exc:
            if require:
                print(f"step cume: FAILED, {REQUIRE_DATA_FLAG}=1 and {exc}", file=sys.stderr)
                return 1
            print(f"step cume: skipped, {exc}")
        # The studio totals: each distributor name and the studio it counts toward
        # (data/manual/distributor_groups.csv). No fetching.
        print("step studios: running")
        tables += [_table_entry(p) for p in studios.run()]
        # The genre totals: Box Office Mojo's genres on the titles, one genre at a time. No fetching.
        print("step genres: running")
        tables += [_table_entry(p) for p in genres.run()]
        # Worldwide grosses from the archived worldwide charts, matched to the published titles. Like
        # Blank Check mode it's optional: the site does without the table, so it never fails the build.
        print("step worldwide: running")
        try:
            tables += [_table_entry(p) for p in worldwide.run(deadline=started + _build_minutes() * 60)]
        except FetchDisabledError as exc:
            print(f"step worldwide: skipped, {exc}")
        # Blank Check mode: the films the podcast covered, matched to the published titles. A fan
        # wiki that's down never fails the build: the site does without the table (it's optional),
        # and fetch_status asks the next pass to try again.
        print("step blank_check: running")
        try:
            tables += [_table_entry(p) for p in blank_check.run()]
        except FetchDisabledError as exc:
            print(f"step blank_check: skipped, the wiki's film list isn't cached and couldn't be fetched ({exc})")
        # Phase 3: the trade papers' all-time lists (data/manual), matched to Wikidata films. No
        # fetching: it reads the manual CSV, the published titles and the Wikidata snapshot.
        print("step trade_lists: running")
        tables += [_table_entry(p) for p in trade_lists.run()]
        # Phase 3: the trade papers' weekly #1s before 1982 (data/manual), matched the same way.
        print("step weekly_ones: running")
        tables += [_table_entry(p) for p in weekly_ones.run()]
        # The Box Office Game's hints, for the games blank_check and the chart tables give.
        # Without a TMDB token it builds from what's cached (maybe nothing), so it never fails the build.
        if any(t["name"] == "blank_check" for t in tables) and any(t["name"] == "title_cume" for t in tables):
            print("step tmdb: running")
            tables += [_table_entry(p) for p in tmdb.run(deadline=started + _build_minutes() * 60)]
    # Daily grosses (2002 on) from the archived release pages and old film pages' Daily tabs, for the
    # daily record charts. Last, under its own time budget, so a long first read never holds up the
    # rest; optional: the site does without the table.
    if any(t["name"] == "releases" for t in tables) and any(t["name"] == "snapshots" for t in tables):
        print("step daily: running")
        try:
            tables += [_table_entry(p) for p in daily.run(deadline=started + _build_minutes() * 60)]
        except FetchDisabledError as exc:
            print(f"step daily: skipped, {exc}")
        # Archived film pages for the releases whose total goes backward, fetched to be read from
        # the cache (snapshot_corrections.csv cites them). Optional, and it changes no table.
        print("step totals_pages: running")
        try:
            totals_pages.run(deadline=started + _build_minutes() * 60)
        except FetchDisabledError as exc:
            print(f"step totals_pages: skipped, {exc}")
        # Overseas grosses (markets and weekend-by-weekend runs) from the old site's archived Foreign
        # tabs, after the worldwide step (whose matches give the later films' legacy ids). A backfill
        # under its own time budget, a batch a build; optional: the site does without the tables.
        print("step intl: running")
        try:
            tables += [_table_entry(p) for p in international.run(deadline=started + _build_minutes() * 60)]
        except FetchDisabledError as exc:
            print(f"step intl: skipped, {exc}")
        # ...and lifetime overseas grosses by country from the new site's archived title pages, for the
        # films with no Foreign tab (those since October 2019, mostly): the same table, written again.
        print("step intl_titles: running")
        try:
            for p in intl_titles.run(deadline=started + _build_minutes() * 60):
                _put_entry(tables, p)
        except FetchDisabledError as exc:
            print(f"step intl_titles: skipped, {exc}")
    for t in tables:
        print(f"published {t['file']}: {t['rows']} rows")
    write_manifest(tables)
    print(f"wrote {paths.site_data() / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
