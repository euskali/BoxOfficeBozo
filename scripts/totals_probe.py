"""Temporary: list suspect running totals beside the archived pages already in the raw cache. Offline."""
import json
import sys
import time
from collections import defaultdict
from datetime import date, timedelta

import polars as pl

from boffo_etl import archives, build, paths
from boffo_etl.fetch import FetchError, default_fetcher
from boffo_etl.sources import bom_weekend, daily, distributors, finals, stat695, theaters, wikidata

for d in (paths.data_build(), paths.site_data()):
    d.mkdir(parents=True, exist_ok=True)
for n, f in (("stat695", stat695.run), ("bom_weekend", lambda: bom_weekend.run(today=date(2026, 12, 21))), ("wikidata", wikidata.run),
             ("distributors", distributors.run), ("finals", finals.run)):
    try:
        f()
    except FetchError as exc:
        print("PROBE step", n, "skipped", exc)
finals.EXAMPLES = 10_000
build.publish_tables()
site, bd = paths.site_data(), paths.data_build()
print("PROBE files", sorted(p.name for p in bd.iterdir()))
rep = json.loads((bd / "match_report.json").read_text())
below = rep["final_totals"]["archived"]["below_examples"]
snaps = pl.read_parquet(site / "snapshots.parquet").sort("release_id", "weekend_end")
rels = {r["release_id"]: r for r in pl.read_parquet(site / "releases.parquet").iter_rows(named=True)}
by = defaultdict(list)
for r in snaps.iter_rows(named=True):
    if r["total_gross"] is not None:
        by[r["release_id"]].append(r)

want = defaultdict(set)  # weekend_end -> release ids to look up again
for b in below:
    rs = by[b["release_id"]]
    m = max(rs, key=lambda r: r["total_gross"])
    print("PROBE FINAL", json.dumps({**b, "first": str(rs[0]["weekend_end"]), "last": str(rs[-1]["weekend_end"]),
                                     "max_on": str(m["weekend_end"]), "n": len(rs)}, ensure_ascii=False))
    for r in rs[-6:]:
        print("PROBE   chart", b["release_id"], r["weekend_end"], r["weeks"], r["weekend_gross"], r["total_gross"], r["capture_url"] or "")
        want[r["weekend_end"]].add(b["release_id"])
    want[m["weekend_end"]].add(b["release_id"])
drops = set()
for rid, rs in by.items():
    for i in range(1, len(rs)):
        if rs[i]["total_gross"] < rs[i - 1]["total_gross"]:
            drops.add(rid)
            for r in rs[max(0, i - 2):i + 2]:
                want[r["weekend_end"]].add(rid)

if sys.argv[1] == "charts":
    # The old charts again, as archived.
    charts = pl.read_parquet(bd / theaters.CHARTS)
    stat = pl.read_parquet(bd / "stat695_snapshots.parquet")
    srel = pl.read_parquet(bd / "stat695_releases.parquet")
    rd = theaters.Reader(default_fetcher, time.monotonic() + 9999)
    for wk in theaters.weekends_to_read(stat, srel, charts):
        ids = want.get(wk.weekend_end)
        if not ids:
            continue
        seen = 0
        for form in theaters.FORMS:
            for y, w in wk.labels:
                try:
                    cands = theaters.candidates(rd.captures(form, y, w), wk.weekend_end)
                except FetchError:
                    continue
                for c in cands[:2]:
                    try:
                        page = rd.page(c)
                    except (FetchError, theaters.NotAChart):
                        continue
                    if page.end is None or theaters.sunday_of(page.end) != theaters.sunday_of(wk.weekend_end):
                        continue
                    m = theaters.match_rows(wk.rows, page.rows)
                    for rid in sorted(ids & set(m)):
                        s = next(r for r in wk.rows if r["release_id"] == rid)
                        row = m[rid][0]
                        seen += 1
                        print("PROBE OLDCHART", rid, wk.weekend_end, "stat", s["weekend_gross"], s["total_gross"], "chart",
                              row.weekend_gross, row.total_gross, "SAME" if row.total_gross == s["total_gross"] else "DIFF",
                              archives.wayback_view_url(c))
        if not seen:
            print("PROBE OLDCHART none", wk.weekend_end, sorted(ids))

if sys.argv[1] == "pages":
    # Release pages (2017 on), every cached capture.
    dr = daily.Reader(default_fetcher, time.monotonic() + 9999, date.today())
    for rid in sorted(drops | {b["release_id"] for b in below}):
        r = rels[rid]
        rl = r["bom_release_id"] or ""
        if not rl.startswith("rl"):
            continue
        rs = by[rid]
        t = daily.Target(rid, r["title"], rl, "release_page", rs[0]["weekend_end"], rs[-1]["weekend_end"], 0)
        try:
            caps = dr.release_captures(t)
        except FetchError as exc:
            print("PROBE PAGE", rid, "no cdx", type(exc).__name__)
            continue
        n = 0
        for c in sorted({c.ts14: c for c in caps}.values(), key=lambda c: c.timestamp, reverse=True)[:4]:
            try:
                html = dr.page(c)
                rows = {x.day: x for x in daily.clean(daily.parse_release_daily(html))}
            except FetchError:
                continue
            except daily.NotAChart as exc:
                print("PROBE PAGE", rid, c.ts14, exc)
                rows = {}
            n += 1
            print("PROBE PAGE", rid, r["title"], archives.wayback_view_url(c), len(rows), "days")
            for i, s in enumerate(rs):
                d = rows.get(s["weekend_end"])
                prev = rs[i - 1]["total_gross"] if i else None
                if d and (d.to_date != s["total_gross"] or (prev and s["total_gross"] < prev)):
                    print("PROBE   day", rid, s["weekend_end"], "chart", s["weekend_gross"], s["total_gross"], "est" if s["is_estimate"] else "act",
                          "page", d.gross, d.to_date, s["capture_url"])
            for s in rs:  # around each drop, the page's days
                i = rs.index(s)
                if i and s["total_gross"] < rs[i - 1]["total_gross"]:
                    lo, hi = s["weekend_end"] - timedelta(days=8), s["weekend_end"] + timedelta(days=7)
                    print("PROBE   run", rid, s["weekend_end"], " ".join(f"{d:%m-%d}:{x.gross}/{x.to_date}" for d, x in sorted(rows.items()) if lo <= d <= hi))
        if not n:
            print("PROBE PAGE", rid, "none cached of", len(caps))
print("PROBE DONE")
