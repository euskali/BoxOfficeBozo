"""Throwaway probe (removed before the PR): the yearly-chart films with no Open, and their old film pages' Release Date."""
import re, time, html
from boffo_etl import archives
from boffo_etl.fetch import Fetcher, FetchError
from boffo_etl.sources import finals

f = Fetcher()
deadline = time.monotonic() + 10**6
rows = {}
for year in range(1982, finals.OLD_LAST + 1):
    n, page = 1, 1
    while page <= n:
        res = finals.read_yearly(f, year, page, deadline)
        if res["status"] == finals.OK:
            for r in res["rows"]:
                if r.get("open") is None:
                    rows.setdefault(r["key"].strip().lower(), (year, r))
            if page == 1:
                n = res["pages"]
        page += 1
print(f"NOOPEN {len(rows)}", flush=True)
for k, (year, r) in sorted(rows.items(), key=lambda x: x[1][0]):
    print(f"ROW\t{year}\t{r['key']}\t{r['title']}\t{r['gross']}\t{r.get('studio')}", flush=True)
for k, (year, r) in sorted(rows.items(), key=lambda x: x[1][0]):
    url = f"http://www.boxofficemojo.com/movies/?id={r['key'].strip()}.htm"
    try:
        caps = archives.parse_wayback_cdx(f.fetch(archives.wayback_cdx_url(url, to="20191010"), suffix=".json").read_bytes())
    except FetchError as e:
        print(f"PAGE\t{r['key']}\tCDXERR {e}", flush=True); continue
    caps = sorted((c for c in caps if c.status in (None, 200) and c.is_html), key=lambda c: c.timestamp, reverse=True)
    if not caps:
        print(f"PAGE\t{r['key']}\tNOCAPTURE", flush=True); continue
    for c in caps[:2]:
        try:
            text = archives.decode_html(f.fetch(archives.wayback_raw_url(c), suffix=".html").read_bytes())
        except FetchError as e:
            print(f"PAGE\t{r['key']}\t{c.ts14}\tERR {e}", flush=True); continue
        i = text.find("Release Date")
        snip = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text[i:i+250])).split()) if i >= 0 else "NO LABEL"
        t = re.search(r"<title>(.*?)</title>", text, re.S | re.I)
        print(f"PAGE\t{r['key']}\t{archives.wayback_view_url(c)}\t{t[1].strip() if t else ''}\t{snip}", flush=True)
        if i >= 0:
            break
