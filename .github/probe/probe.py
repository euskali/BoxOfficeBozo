"""Throwaway probe (removed before the PR): review texts, and the New York Times film reviews by day."""
import html, re
from datetime import date, timedelta
from urllib.parse import urlencode
from boffo_etl import archives
from boffo_etl.fetch import Fetcher, FetchError

f = Fetcher()
DUMP = [
 ("withnailandi", "https://www.nytimes.com/1987/03/27/movies/withnail-and-i-a-comedy.html", "Withnail"),
 ("gofish", "https://www.nytimes.com/1994/06/10/movies/review-film-girl-meets-girl-laughter-included.html", "Go Fish"),
 ("bhajionthebeach", "https://www.latimes.com/archives/la-xpm-1994-06-22-ca-7049-story.html", "Bhaji"),
 ("sankofa", "https://www.latimes.com/archives/la-xpm-1995-05-12-ca-65304-story.html", "Sankofa"),
 ("overexposed", "https://www.latimes.com/archives/la-xpm-1990-05-14-ca-80-story.html", "Overexposed"),
 ("littleindianbigcity", "https://www.washingtonpost.com/archive/lifestyle/1996/04/02/little-indian-big-mistake/be40c0e7-fbb7-42ba-aa35-8481c485f29a/", "Indian"),
 ("anna87", "https://www.latimes.com/archives/la-xpm-1987-11-13-ca-13942-story.html", "Anna"),
 ("outing", "https://www.latimes.com/archives/la-xpm-1987-09-16-ca-5302-story.html", "Outing"),
 ("warparty", "catalog.afi.com/Catalog/moviedetails/58348", "Release Date"),
 ("20012014", "https://www.boxofficemojo.com/title/tt0062622/", "2014"),
]
def newest(url):
    caps = archives.parse_wayback_cdx(f.fetch(archives.wayback_cdx_url(url), suffix=".json").read_bytes())
    caps = sorted((c for c in caps if c.status in (None, 200)), key=lambda c: c.timestamp, reverse=True)
    return caps[0] if caps else None
def plain(c):
    text = archives.decode_html(f.fetch(archives.wayback_raw_url(c), suffix=".html").read_bytes())
    return " ".join(html.unescape(re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]*>", " ", text, flags=re.S | re.I)).split())
for key, url, word in DUMP:
    try:
        c = newest(url)
        if c is None:
            print(f"DUMP\t{key}\tNOCAPTURE", flush=True); continue
        p = plain(c)
        hits = [p[max(0, m.start() - 250): m.start() + 250] for m in re.finditer(r"(?i)open|theat|cinema|release|today|friday", p)]
        print(f"DUMP\t{key}\t{archives.wayback_view_url(c)}\t{len(p)} chars\t{' || '.join(hits[:8])[:4000]}", flush=True)
    except FetchError as e:
        print(f"DUMP\t{key}\tERR {str(e)[:150]}", flush=True)

def days(y0, m0, d0, y1, m1, d1, weekdays=None):
    d = date(y0, m0, d0)
    while d <= date(y1, m1, d1):
        if weekdays is None or d.weekday() in weekdays:
            yield d
        d += timedelta(days=1)
SCAN = []
SCAN += list(days(1996, 3, 20, 1996, 3, 23))   # Little Indian, Big City
SCAN += list(days(1994, 3, 16, 1994, 3, 19))   # Suture
SCAN += list(days(1992, 3, 1, 1992, 3, 31))    # Lovers
SCAN += list(days(1987, 6, 17, 1987, 6, 20))   # Withnail and I (Wikidata: 19 Jun 1987)
SCAN += list(days(1987, 7, 15, 1987, 7, 18))   # Nowhere to Hide
SCAN += list(days(1984, 3, 1, 1984, 3, 3))     # Over the Brooklyn Bridge
SCAN += list(days(1984, 10, 1, 1984, 10, 31))  # Give My Regards to Broad St. (Box Office Mojo: October 1984)
SCAN += list(days(1983, 10, 1, 1983, 10, 31))  # Escape 2000 (October 1983)
SCAN += list(days(1994, 9, 1, 1994, 9, 30, {2, 4}))  # Bhaji on the Beach (BOM: September 1994)
SCAN += list(days(1993, 5, 1, 1993, 5, 31, {2, 4}))  # Sankofa (BOM: May 1993)
for yr in (1983, 1986, 1987, 1988, 1989):        # the rest: Wednesdays and Fridays
    SCAN += list(days(yr, 1, 1, yr, 12, 31, {2, 4}))
done = set()
for d in SCAN:
    if d in done:
        continue
    done.add(d)
    prefix = f"nytimes.com/{d:%Y/%m/%d}/movies/"
    q = urlencode([("url", prefix), ("matchType", "prefix"), ("output", "json"), ("fl", "original"),
                   ("filter", "statuscode:200"), ("collapse", "urlkey"), ("limit", "200")])
    try:
        rows = f.fetch(f"{archives.WAYBACK_CDX}?{q}", suffix=".json").read_bytes()
        import json
        got = json.loads(rows or b"[]")
        slugs = sorted({re.sub(r"^.*/movies/", "", r[0]).split("?")[0] for r in got[1:]})
        print(f"DAY\t{d}\t{' '.join(slugs)}", flush=True)
    except (FetchError, ValueError) as e:
        print(f"DAY\t{d}\tERR {str(e)[:80]}", flush=True)
