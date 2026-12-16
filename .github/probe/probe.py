"""Throwaway probe (removed before the PR): AFI Catalog pages (Wayback captures) for the 36 films' US release dates."""
import html, re
from urllib.parse import urlencode
from boffo_etl import archives
from boffo_etl.fetch import Fetcher, FetchError

SLUGS = {"exposed": "EXPOSED", "eddiemaconsrun": "EDDIE-MACON", "enigma83": "ENIGMA", "overthebrooklynbridge": "OVER-THE-BROOKLYN",
 "letoiledunord": "ETOILE-DU-NORD", "wickedlady": "WICKED-LADY", "massappeal": "MASS-APPEAL", "escape2000": "ESCAPE-2000",
 "escape2000b": "TURKEY-SHOOT", "givemyregardstobroadst": "GIVE-MY-REGARDS", "goodwife": "GOOD-WIFE", "menage": "MENAGE",
 "cop": "COP", "withnailandi": "WITHNAIL", "anna87": "ANNA", "outing": "OUTING", "maninlove": "MAN-IN-LOVE",
 "nowheretohide": "NOWHERE-TO-HIDE", "permanentrecord": "PERMANENT-RECORD", "kiss": "KISS", "platoonleader": "PLATOON-LEADER",
 "lostangels": "LOST-ANGELS", "boost": "BOOST", "cage": "CAGE", "mysterytrain": "MYSTERY-TRAIN", "littlethief": "LITTLE-THIEF",
 "lalectrice": "LECTRICE", "warparty": "WAR-PARTY", "overexposed": "OVEREXPOSED", "intothesun": "INTO-THE-SUN",
 "lovers": "LOVERS", "sankofa": "SANKOFA", "gofish": "GO-FISH", "bhajionthebeach": "BHAJI", "suture": "SUTURE",
 "littleindianbigcity": "LITTLE-INDIAN"}
f = Fetcher()
for key, slug in SLUGS.items():
    q = urlencode([("url", "catalog.afi.com/Film/"), ("matchType", "prefix"), ("output", "json"),
                   ("fl", "timestamp,original,statuscode,mimetype,length"), ("filter", "statuscode:200"),
                   ("filter", f"original:(?i).*/film/[0-9]+-{slug}(-[0-9]{{4}})?([?#].*)?$"), ("collapse", "urlkey"), ("limit", "40")])
    try:
        caps = archives.parse_wayback_cdx(f.fetch(f"{archives.WAYBACK_CDX}?{q}", suffix=".json").read_bytes())
    except FetchError as e:
        print(f"AFI\t{key}\tCDXERR {str(e)[:200]}", flush=True); continue
    if not caps:
        print(f"AFI\t{key}\tNONE", flush=True); continue
    seen = set()
    for c in caps:
        m = re.search(r"/film/(\d+)-", c.original, re.I)
        if not m or m[1] in seen:
            continue
        seen.add(m[1])
        if len(seen) > 6:
            break
        try:
            text = archives.decode_html(f.fetch(archives.wayback_raw_url(c), suffix=".html").read_bytes())
        except FetchError as e:
            print(f"AFI\t{key}\t{c.original}\tERR {str(e)[:150]}", flush=True); continue
        t = re.search(r"<title>(.*?)</title>", text, re.S | re.I)
        plain = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text)).split())
        bits = [plain[max(0, m.start() - 20): m.start() + 160] for m in re.finditer(r"Release Date|Premiere Information|Year:|Released", plain)][:4]
        print(f"AFI\t{key}\t{archives.wayback_view_url(c)}\t{(t[1].strip() if t else '')[:80]}\t{' || '.join(bits)}", flush=True)
