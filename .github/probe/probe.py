"""Throwaway probe (removed before the PR): archived reviews and catalog entries for the US opening days."""
import html, re, sys
from urllib.parse import urlencode
from boffo_etl import archives
from boffo_etl.fetch import Fetcher, FetchError

EXACT = [
 ("eddiemaconsrun", "https://catalog.afi.com/Film/57940-EDDIE-MACONSRUN"),
 ("warparty", "https://catalog.afi.com/Film/58348-WAR-PARTY"),
 ("kiss", "catalog.afi.com/Catalog/MovieDetails/58817"),
 ("kiss", "https://www.nytimes.com/1988/10/14/movies/review-film-oral-fixation-in-the-extreme.html"),
 ("outing", "catalog.afi.com/Catalog/MovieDetails/57693"),
 ("outing", "https://www.latimes.com/archives/la-xpm-1987-09-16-ca-5302-story.html"),
 ("enigma83", "https://www.nytimes.com/1983/01/28/movies/enigma-with-martin-sheen.html"),
 ("enigma83", "http://www.tcm.com/tcmdb/title/74123/Enigma/"),
 ("withnailandi", "https://www.nytimes.com/1987/03/27/movies/withnail-and-i-a-comedy.html"),
 ("littlethief", "https://www.nytimes.com/1989/08/25/movies/review-film-a-woman-in-rebellion-and-the-life-she-hates.html"),
 ("gofish", "https://www.nytimes.com/1994/06/10/movies/review-film-girl-meets-girl-laughter-included.html"),
 ("sankofa", "https://www.nytimes.com/1994/04/08/movies/review-film-reliving-a-past-of-slavery.html"),
 ("sankofa", "https://www.latimes.com/archives/la-xpm-1995-05-12-ca-65304-story.html"),
 ("bhajionthebeach", "https://www.latimes.com/archives/la-xpm-1994-06-22-ca-7049-story.html"),
 ("bhajionthebeach", "https://www.nytimes.com/1994/03/19/movies/review-film-festival-cultures-and-sexes-clashing-in-england.html"),
 ("overexposed", "https://www.latimes.com/archives/la-xpm-1990-05-14-ca-80-story.html"),
 ("overexposed", "http://www.tcm.com/tcmdb/title/86055/Overexposed/"),
 ("boost", "https://www.tcm.com/tcmdb/title/69359/the-boost"),
 ("littleindianbigcity", "https://www.washingtonpost.com/archive/lifestyle/1996/04/02/little-indian-big-mistake/be40c0e7-fbb7-42ba-aa35-8481c485f29a/"),
 ("anna87", "https://www.latimes.com/archives/la-xpm-1987-11-13-ca-13942-story.html"),
]
# (key, CDX prefix, regex on the original URL)
PREFIX = [
 ("wickedlady", "catalog.afi.com/Film/5", r".*WICKED-LADY.*"),
 ("overthebrooklynbridge", "catalog.afi.com/Film/5", r".*BROOKLYN-BRIDGE.*"),
 ("escape2000", "catalog.afi.com/Film/5", r".*(ESCAPE-2000|TURKEY-SHOOT).*"),
 ("givemyregardstobroadst", "catalog.afi.com/Film/5", r".*REGARDS.*"),
 ("nowheretohide", "catalog.afi.com/Film/5", r".*NOWHERE-TO-HIDE.*"),
 ("boost", "catalog.afi.com/Film/5", r".*-BOOST.*"),
 ("cage", "catalog.afi.com/Film/5", r".*/5[0-9]+-CAGE([?#].*)?$"),
 ("overexposed", "catalog.afi.com/Film/5", r".*OVEREXPOSED.*"),
 ("suture", "catalog.afi.com/Film/6", r".*SUTURE.*"),
 ("gofish", "catalog.afi.com/Film/6", r".*GO-FISH.*"),
 ("sankofa", "catalog.afi.com/Film/6", r".*SANKOFA.*"),
 ("withnailandi", "catalog.afi.com/Film/5", r".*WITHNAIL.*"),
 ("givemyregardstobroadst", "nytimes.com/1984/10/", r".*/movies/.*"),
 ("wickedlady", "nytimes.com/1983/", r".*/movies/.*wicked.*"),
 ("overthebrooklynbridge", "nytimes.com/1984/", r".*/movies/.*brooklyn.*"),
 ("letoiledunord", "nytimes.com/198", r".*/movies/.*etoile.*"),
 ("menage", "nytimes.com/198", r".*/movies/.*menage.*"),
 ("maninlove", "nytimes.com/198", r".*/movies/.*man-in-love.*"),
 ("lalectrice", "nytimes.com/1989/", r".*/movies/.*lectrice.*"),
 ("lovers", "nytimes.com/1992/", r".*/movies/.*lovers.*"),
 ("suture", "nytimes.com/1994/", r".*/movies/.*suture.*"),
 ("goodwife", "nytimes.com/198", r".*/movies/.*good-wife.*"),
 ("nowheretohide", "nytimes.com/1987/", r".*/movies/.*nowhere.*"),
 ("cage", "nytimes.com/1989/", r".*/movies/.*cage.*"),
 ("escape2000", "nytimes.com/198", r".*/movies/.*escape-2000.*"),
]
WORDS = r"(?i)opens today|opening today|opens tomorrow|opened (yesterday|today|friday)|Release Date|Premiere Information|is at the|at the [A-Z][\w'.]+ (Theater|Cinema)|theaters? (today|Friday)"
f = Fetcher()

def show(key, c):
    try:
        text = archives.decode_html(f.fetch(archives.wayback_raw_url(c), suffix=".html").read_bytes())
    except FetchError as e:
        print(f"GOT\t{key}\t{c.original}\tERR {str(e)[:150]}", flush=True); return
    plain = " ".join(html.unescape(re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]*>", " ", text, flags=re.S | re.I)).split())
    t = re.search(r"<title>(.*?)</title>", text, re.S | re.I)
    bits = [plain[max(0, m.start() - 160): m.start() + 200] for m in re.finditer(WORDS, plain)][:5]
    print(f"GOT\t{key}\t{archives.wayback_view_url(c)}\t{(t[1].strip() if t else '')[:90]}\t{' || '.join(bits)}", flush=True)

def newest(caps):
    caps = [c for c in caps if c.status in (None, 200)]
    return sorted(caps, key=lambda c: c.timestamp, reverse=True)

for key, url in EXACT:
    try:
        caps = newest(archives.parse_wayback_cdx(f.fetch(archives.wayback_cdx_url(url), suffix=".json").read_bytes()))
    except FetchError as e:
        print(f"GOT\t{key}\t{url}\tCDXERR {str(e)[:120]}", flush=True); continue
    if not caps:
        print(f"GOT\t{key}\t{url}\tNOCAPTURE", flush=True); continue
    show(key, caps[0])

for key, prefix, rx in PREFIX:
    q = urlencode([("url", prefix), ("matchType", "prefix"), ("output", "json"),
                   ("fl", "timestamp,original,statuscode,mimetype,length"), ("filter", "statuscode:200"),
                   ("filter", f"original:(?i){rx}"), ("collapse", "urlkey"), ("limit", "15")])
    try:
        caps = archives.parse_wayback_cdx(f.fetch(f"{archives.WAYBACK_CDX}?{q}", suffix=".json").read_bytes())
    except FetchError as e:
        print(f"PFX\t{key}\t{prefix}\tCDXERR {str(e)[:100]}", flush=True); continue
    print(f"PFX\t{key}\t{prefix}\t{[c.original for c in caps]}", flush=True)
    for c in caps[:4]:
        show(key, c)
