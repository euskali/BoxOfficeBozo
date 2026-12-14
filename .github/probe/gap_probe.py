"""One-off probe (remove before merging): films on the old site's yearly domestic charts that never
reached our weekend charts, and whether the old site's archived film pages (main page and Weekend
tab) give their weekend-by-weekend run.

Part 1 reads only the restored raw cache (stat695data and the finals step's yearly charts). Part 2
fetches through boffo_etl.fetch (allowlist, 5 s spacing, project User-Agent), Wayback only, about
80 requests. Writes a dump to the file named on the command line; the workflow prints it as
notices. Nothing is committed, published or saved to the cache.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from urllib.parse import urlencode

import polars as pl

from boffo_etl import archives, htmltables, paths
from boffo_etl.fetch import Fetcher
from boffo_etl.sources import finals, stat695

F = Fetcher()
OUT: list[str] = []


def say(*parts) -> None:
    OUT.append(" ".join(str(p) for p in parts))


def cdx(target: str, extra=(), match_prefix=False, limit=None):
    params = [("url", target), ("output", "json"), ("fl", "timestamp,original,statuscode,mimetype"),
              ("filter", "statuscode:200"), ("to", "20191010"), *extra]
    if match_prefix:
        params.append(("matchType", "prefix"))
    if limit:
        params.append(("limit", str(limit)))
    url = f"https://web.archive.org/cdx/search/cdx?{urlencode(params)}"
    try:
        return archives.parse_wayback_cdx(F.fetch(url, suffix=".json").read_bytes())
    except Exception as exc:  # noqa: BLE001
        say("CDX FAIL", target, repr(exc)[:300])
        return []


def dump(c, label: str, max_rows=60) -> None:
    try:
        html = archives.decode_html(F.fetch(archives.wayback_raw_url(c), suffix=".html").read_bytes())
    except Exception as exc:  # noqa: BLE001
        say("PAGE FAIL", label, repr(exc)[:300])
        return
    page = htmltables.parse(html)
    say(f"\n## PAGE {label} {archives.wayback_view_url(c)}")
    say("title:", page.title)
    for i, t in enumerate(page.tables):
        if len(t.rows) < 3 or t.depth < 1 and len(t.rows) > 200:
            continue
        say(f"-- table {i} depth={t.depth} rows={len(t.rows)}")
        for r in t.rows[:max_rows]:
            say("   |", " | ".join(c.text for c in r.cells)[:300])
    text = htmltables.squash(re.sub(r"(?s)<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)))
    say("text:", text[:1500])


def main(out_path: str) -> None:
    # Part 1: offline, from the restored cache.
    fetch_flag = os.environ.pop("BOFFO_FETCH", None)
    stat695.run()
    finals.run(log=say)
    if fetch_flag:
        os.environ["BOFFO_FETCH"] = fetch_flag
    rel = pl.read_parquet(paths.data_build() / "stat695_releases.parquet")
    keys = {k.lower() for k in rel["source_key"].drop_nulls()}
    ft = pl.read_parquet(paths.data_build() / finals.TABLE).filter(pl.col("page") == finals.YEARLY)
    missing = ft.filter(~pl.col("source_key").str.to_lowercase().is_in(list(keys))).sort("final_gross", descending=True)
    say(f"yearly-chart films not on stat695's charts: {missing.height}")
    say("by chart year:", dict(sorted(Counter(missing["chart_year"].to_list()).items())))
    for lo, hi in ((10_000_000, 10**12), (1_000_000, 10_000_000), (100_000, 1_000_000), (0, 100_000)):
        say(f"  gross {lo:,}-{hi:,}:", missing.filter(pl.col("final_gross").is_between(lo, hi - 1)).height)
    for r in missing.iter_rows(named=True):
        say(f"MISSING|{r['chart_year']}|{r['source_key']}|{r['final_gross']}|{r['title']}|{r['captured']}")

    # Part 2: the archived film pages of a sample.
    sample = [k for k in missing["source_key"].to_list()[:12]]
    for k in ("shallwedance", "kansascity", "strawberryandchocolate"):
        sample += [s for s in missing["source_key"].to_list() if s.lower().startswith(k) and s not in sample]
    for key in sample[:18]:
        caps = cdx(f"www.boxofficemojo.com/movies/?id={key}.htm", match_prefix=True)
        forms = Counter(re.sub(r".*\?", "", c.original) for c in caps)
        say(f"\n### {key}: {len(caps)} captures; forms {dict(forms)}")
        newest: dict[str, archives.Capture] = {}
        for c in caps:
            q = c.original.lower()
            kind = "weekend" if "page=weekend" in q else "main" if "page=" not in q else None
            if kind and c.is_html and (kind not in newest or c.timestamp > newest[kind].timestamp):
                newest[kind] = c
        for kind, c in newest.items():
            dump(c, f"{key} {kind}", max_rows=40)

    # Part 3: how many Weekend tabs are archived at all, and how many of the missing films have one.
    miss = {k.lower() for k in missing["source_key"].to_list()}
    total, hit = 0, 0
    for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
        caps = cdx(f"www.boxofficemojo.com/movies/?id={ch}*",
                   extra=[("filter", "original:.*page=weekend.*"), ("collapse", "urlkey")], limit=50000)
        ids = {re.sub(r".*id=([^&]+?)\.htm.*", r"\1", c.original).lower() for c in caps}
        total += len(ids)
        hit += len(ids & miss)
        say(f"weekend tabs {ch}: {len(ids)} ids, {len(ids & miss)} of them missing films")
    say(f"weekend tabs total: {total} ids; {hit} of {len(miss)} missing films have one")

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(OUT))
    print(json.dumps({"lines": len(OUT), "requests": F.network_requests}))


if __name__ == "__main__":
    main(sys.argv[1])
