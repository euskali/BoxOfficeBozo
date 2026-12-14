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


def dump(c, label: str, max_rows: int = 6, text_chars: int = 2500) -> str | None:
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
        say(f"-- table {i} depth={t.depth} class={sorted(t.classes)} rows={len(t.rows)}")
        for r in t.rows[:max_rows]:
            say("   |", " | ".join(f"{c.tag}:{c.text}" + (f" <{c.links[0][0]}>" if c.links else "")
                                for c in r.cells))
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    text = htmltables.squash(re.sub(r"(?s)<[^>]+>", " ", text))
    say("text:", text[:text_chars])
    return html


def links(html: str | None, pattern: str) -> list[str]:
    return list(dict.fromkeys(re.findall(pattern, html or "")))


def main(out_path: str) -> None:
    # New site: title page -> release group -> a foreign market's release page.
    for tt in ("tt0499549", "tt0468569", "tt4154796"):
        html = dump(newest(f"www.boxofficemojo.com/title/{tt}/"), f"title {tt}", max_rows=40)
        groups = links(html, r'href="(/releasegroup/gr\d+/)')
        rls = links(html, r'href="(/release/rl\d+/)')
        say("releasegroup links:", groups[:10], "release links:", len(rls), rls[:60])
        if tt != "tt0499549":
            continue
        g_html = dump(newest(f"www.boxofficemojo.com{groups[0]}"), f"group {groups[0]}", max_rows=60) if groups else None
        g_rls = links(g_html, r'href="(/release/rl\d+/)')
        say("group release links:", len(g_rls), g_rls[:80])
        for rl in g_rls[1:4]:  # the first is usually Domestic
            c = newest(f"www.boxofficemojo.com{rl}")
            dump(c, f"release {rl}", max_rows=8)
        for rl in g_rls[4:40]:
            newest(f"www.boxofficemojo.com{rl}")  # just how many captures

    # Old site: a film's Foreign tab and one country's page.
    for legacy in ("avatar", "darkknight", "titanic", "spiderman", "harrypotter"):
        target = f"www.boxofficemojo.com/movies/?page=intl&id={legacy}.htm"
        html = dump(newest(target, to="20191010"), f"old intl {legacy}", max_rows=70)
        country = links(html, r'href="(/movies/\?page=intl&(?:amp;)?country=[^"]+)"')
        say("country links:", len(country), country[:10])
        if legacy == "avatar" and country:
            path = country[0].replace("&amp;", "&")
            dump(newest(f"www.boxofficemojo.com{path}", to="20191010"), f"old country {path}", max_rows=25)

    # How many old Foreign tabs are archived: legacy ids starting with "a" (one CDX query).
    caps = cdx("www.boxofficemojo.com/movies/?id=a*", to="20191010",
               extra=[("filter", "original:.*page=intl.*"), ("collapse", "urlkey")], limit=20000)
    ids = {re.sub(r".*id=([^&]+?)\.htm.*", r"\1", c.original) for c in caps}
    say(f"\n### old Foreign tabs, ids starting with a: {len(caps)} urls, {len(ids)} ids;",
        sorted(ids)[:40])

    # New site's international weekend charts (one country) and old site's intl weekend charts.
    for target in ("www.boxofficemojo.com/weekend/2019W10/?area=GB",
                   "www.boxofficemojo.com/intl/uk/?yr=2009&wk=51&p=.htm",
                   "www.boxofficemojo.com/intl/?page=&country=UK&wk=2009W51&id=_fAVATAR"):
        newest(target)

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(OUT))
    print(json.dumps({"lines": len(OUT), "requests": F.network_requests}))


if __name__ == "__main__":
    main(sys.argv[1])
