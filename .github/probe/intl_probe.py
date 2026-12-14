"""One-off probe (remove after Phase 4's parser is written): what Box Office Mojo's archived
international pages look like and how many the Wayback Machine has.

Fetches through boffo_etl.fetch (allowlist, 5 s spacing, project User-Agent), Wayback only, about
30 requests. Writes a structural dump (headings, table headers and first rows with their links, a
stretch of page text) to the file named on the command line. Nothing is committed or published:
the workflow prints the dump as run annotations for the developer to read, and the cache is thrown
away with the runner.
"""

from __future__ import annotations

import json
import re
import sys
from urllib.parse import urlencode

from boffo_etl import archives, htmltables
from boffo_etl.fetch import Fetcher

F = Fetcher()
OUT: list[str] = []
BOM = "https://www.boxofficemojo.com"


def say(*parts) -> None:
    OUT.append(" ".join(str(p) for p in parts))


def cdx(target: str, *, to: str | None = None, extra: list[tuple[str, str]] = (), limit: int | None = None):
    params = [("url", target), ("output", "json"), ("fl", "timestamp,original,statuscode,mimetype"),
              ("filter", "statuscode:200"), *extra]
    if to:
        params.append(("to", to))
    if limit:
        params.append(("limit", str(limit)))
    url = f"https://web.archive.org/cdx/search/cdx?{urlencode(params)}"
    try:
        body = F.fetch(url, suffix=".json").read_bytes()
    except Exception as exc:  # noqa: BLE001 - a probe reports and goes on
        say("CDX FAIL", target, repr(exc)[:300])
        return []
    return archives.parse_wayback_cdx(body)


def newest(target: str, to: str | None = None):
    caps = [c for c in cdx(target, to=to) if c.is_html]
    say(f"\n### CDX {target} to={to}: {len(caps)} captures;",
        "years:", sorted({c.timestamp.year for c in caps}),
        "dates:", [c.ts14[:8] for c in caps][-12:])
    return caps[-1] if caps else None


def dump(c, label: str, max_rows: int = 6, text_chars: int = 2500, min_rows: int = 0) -> str | None:
    if c is None:
        return None
    try:
        body = F.fetch(archives.wayback_raw_url(c), suffix=".html").read_bytes()
    except Exception as exc:  # noqa: BLE001
        say("PAGE FAIL", label, repr(exc)[:300])
        return None
    html = archives.decode_html(body)
    page = htmltables.parse(html)
    say(f"\n## PAGE {label} {archives.wayback_view_url(c)} ({len(html)} chars)")
    say("title:", page.title)
    say("headings:", page.headings[:30])
    for i, t in enumerate(page.tables):
        if len(t.rows) < min_rows:
            continue
        say(f"-- table {i} depth={t.depth} class={sorted(t.classes)} rows={len(t.rows)}")
        for r in t.rows[:max_rows] + (t.rows[-1:] if len(t.rows) > max_rows else []):
            say("   |", " | ".join(f"{c.tag}:{c.text}" + (f" <{c.links[0][0]}>" if c.links else "")
                                for c in r.cells))
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    text = htmltables.squash(re.sub(r"(?s)<[^>]+>", " ", text))
    if text_chars:
        say("text:", text[:text_chars])
    return html


def links(html: str | None, pattern: str) -> list[str]:
    return list(dict.fromkeys(re.findall(pattern, html or "")))


def main(out_path: str) -> None:
    # Old site: a film's Foreign tab, its FOREIGN TOTAL weekend page and one country's page.
    for legacy in ("avatar", "darkknight", "spiderman", "batmanbegins", "blackpanther", "jurassicpark",
                   "titanic"):
        target = f"www.boxofficemojo.com/movies/?page=intl&id={legacy}.htm"
        html = dump(newest(target, to="20191010"), f"old intl {legacy}",
                    max_rows=200 if legacy == "avatar" else 4, text_chars=0, min_rows=3)
        if legacy in ("darkknight", "spiderman", "avatar"):
            for cc in ("00", "UK"):
                path = f"www.boxofficemojo.com/movies/?page=intl&country={cc}&id={legacy}.htm"
                dump(newest(path, to="20191010"), f"old country {cc} {legacy}",
                     max_rows=200 if legacy == "darkknight" else 5, text_chars=0, min_rows=3)

    # How many old Foreign tabs are archived, by first character of the legacy id.
    total = 0
    for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
        caps = cdx(f"www.boxofficemojo.com/movies/?id={ch}*", to="20191010",
                   extra=[("filter", "original:.*page=intl.*"), ("collapse", "urlkey")],
                   limit=50000)
        ids = {re.sub(r".*id=([^&]+?)\.htm.*", r"\1", c.original) for c in caps
               if "country=" not in c.original}
        total += len(ids)
        say(f"old Foreign tabs {ch}: {len(caps)} urls, {len(ids)} film ids")
    say("old Foreign tabs total film ids:", total)

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(OUT))
    print(json.dumps({"lines": len(OUT), "requests": F.network_requests}))


if __name__ == "__main__":
    main(sys.argv[1])
