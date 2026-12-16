"""Throwaway probe (removed before the PR): Wikidata's P577 dates for the 36 yearly-chart films with no Open."""
import re
import polars as pl
from boffo_etl import paths
from boffo_etl.sources import wikidata
from boffo_etl.match import norm

KEYS = {"exposed": ("Exposed", 1982), "eddiemaconsrun": ("Eddie Macon's Run", 1983), "enigma83": ("Enigma", 1983),
 "overthebrooklynbridge": ("Over the Brooklyn Bridge", 1983), "letoiledunord": ("L'Etoile du Nord", 1983),
 "wickedlady": ("The Wicked Lady", 1983), "massappeal": ("Mass Appeal", 1984), "escape2000": ("Escape 2000", 1984),
 "givemyregardstobroadst": ("Give My Regards to Broad Street", 1984), "goodwife": ("The Good Wife", 1986),
 "menage": ("Menage", 1986), "cop": ("Cop", 1987), "withnailandi": ("Withnail and I", 1987), "anna87": ("Anna", 1987),
 "outing": ("The Outing", 1987), "maninlove": ("A Man in Love", 1987), "nowheretohide": ("Nowhere to Hide", 1987),
 "permanentrecord": ("Permanent Record", 1988), "kiss": ("The Kiss", 1988), "platoonleader": ("Platoon Leader", 1988),
 "lostangels": ("Lost Angels", 1988), "boost": ("The Boost", 1988), "cage": ("Cage", 1988),
 "mysterytrain": ("Mystery Train", 1989), "littlethief": ("The Little Thief", 1989), "lalectrice": ("La Lectrice", 1989),
 "warparty": ("War Party", 1989), "overexposed": ("Overexposed", 1990), "intothesun": ("Into the Sun", 1991),
 "lovers": ("Lovers", 1992), "sankofa": ("Sankofa", 1993), "gofish": ("Go Fish", 1994),
 "bhajionthebeach": ("Bhaji on the Beach", 1994), "suture": ("Suture", 1994),
 "littleindianbigcity": ("Little Indian, Big City", 1996), "20012014": ("2001: A Space Odyssey", 2014)}

wikidata.run()
films = pl.read_parquet(paths.data_build() / "wikidata_films.parquet").to_dicts()
by_bom, by_title = {}, {}
for f in films:
    for b in f["bom_ids"] or []:
        by_bom.setdefault(b, []).append(f)
    for t in [f["label"], *(f["aliases"] or [])]:
        if t:
            by_title.setdefault(norm(t), []).append(f)
def show(tag, key, f):
    ds = "; ".join(f"{d['date'] or d['year']}/p{d['precision']}/{d['place']}" for d in f["dates"] or [])
    print(f"WD\t{key}\t{tag}\t{f['qid']}\t{f['label']}\t{f['tt']}\t{f['bom_ids']}\t{ds}", flush=True)
for key, (title, year) in KEYS.items():
    hits = by_bom.get(key, [])
    for f in hits:
        show("bom", key, f)
    for f in by_title.get(norm(title), []):
        if f in hits:
            continue
        if any(abs(d["year"] - year) <= 2 for d in f["dates"] or []):
            show("title", key, f)
    if not hits:
        print(f"WD\t{key}\tNOBOM", flush=True)
