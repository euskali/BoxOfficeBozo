"""Phase 3: the trade papers' all-time lists on the site, matched to films.

``data/manual/trade_alltime_lists.csv`` holds the lists as printed: Variety's January all-time
lists from 1949 to 1980, typed in from scans (the Media History Digital Library's and World
Radio History's). The 1955 and 1978 to 1980 lists are typed in whole; the others only their top ten and
any tied with the tenth (``whole_list`` false), enough to follow the all-time #1, and from 1956
on the Disney classics from further down (no rank), so their re-issues show. This step publishes them
as ``site/public/data/trade_lists.parquet``, one row per film per list, with the Wikidata film
each row is matched to, so the site can show a list and link the films it has, and rank films
by their figures before 1982 (rentals_leaderboard.sql).

Variety printed its titles the way headlines are written: articles and short words dropped
("How to Marry Millionaire", "Three Coins in Fountain"), long titles cut ("Snow White",
"Four Horsemen"), numbers and words swapped ("Seven Brides for 7 Bros."), and now and then a
misprint ("Snows of Kilmanjaro"). Each title is compared with every Wikidata film (its English
label and aliases, from ``wikidata_films.parquet``) and every published title, in a squashed
form: ``match.norm``, then "a", "an" and "the" dropped, numbers under 100 spelled out, "bros"
read as "brothers", and the spaces taken out. Evidence, strongest first (``match_method``):

1. ``title_year``: the same squashed title.
2. ``short_title``: the printed title's words begin the film's ("Snow White" for Snow White
   and the Seven Dwarfs).
3. ``fuzzy``: a near-identical squashed title (rapidfuzz ratio of at least ``FUZZY_MIN``, same
   numbers), for misprints.

Only films published from ``YEARS_BEFORE`` years before the printed year to ``YEARS_AFTER``
after count: Variety's year is usually the year of general release, which can be a year or two
after the premiere (Duel in the Sun, 1946 premiere, printed as 1947). Of several films, the one
with the most Wikidata sitelinks wins (these were the biggest hits of their day); a tie stays
``unmatched``. A row whose printed year is far from the film's (The Paleface, printed as 1945)
stays unmatched too: the notes say so, and nothing is guessed.

4. ``same_title``: a row the three tiers leave unmatched whose printed title has the same words
   (``word_key``: in any order, give or take "in", "of", "and") as rows on other lists that are
   matched, all to one film, published no later than ``YEARS_AFTER`` after this row's printed
   year. Some lists print a re-issue's year instead of the film's (Bambi, 1942, as 1949) or no
   year at all, and one turns a title around ("80 Days Around the World", 1958).

``film_key`` says which rows are one film from list to list: the matched Wikidata film, else
the matched page here, else the printed title's ``word_key`` ("Lady and Tramp" and "The Lady
and the Tramp" are one, and so are "Best Years Our Lives" and "Best Years of Our Lives").

The rows keep their figures as printed, with ``is_rental`` (every list so far is rentals): the
site shows them as rentals and never ranks them with grosses.

Writes ``site/public/data/trade_lists.parquet`` and ``data/build/trade_lists_report.json``.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl
from rapidfuzz import fuzz

from . import match, paths
from .manual import load_manual

CSV = "trade_alltime_lists.csv"
REPORT = "trade_lists_report.json"
FUZZY_MIN = 90
YEARS_BEFORE = 2
YEARS_AFTER = 1

SCHEMA = {
    "publication": pl.String,
    "list_date": pl.Date,
    "list_title": pl.String,
    "rank": pl.Int32,
    "title": pl.String,  # as printed
    "company": pl.String,  # as printed: "M-G", "20th", "Par"
    "year": pl.Int32,  # as printed
    "amount_usd": pl.Int64,
    "is_rental": pl.Boolean,
    "whole_list": pl.Boolean,  # false: only the top of the list is typed in
    "source": pl.String,
    "source_url": pl.String,
    "notes": pl.String,
    "title_id": pl.String,  # the matched film's tt id (or bb_ id); NULL when unmatched
    "wikidata_qid": pl.String,
    "match_method": pl.String,
    "film_key": pl.String,  # one film from list to list: wikidata_qid, else title_id, else word_key(title)
}
METHODS = {
    "title_year": "the same title, give or take the words Variety dropped, published near the printed year",
    "short_title": "the printed title begins the film's, published near the printed year",
    "fuzzy": f"a near-identical title (ratio >= {FUZZY_MIN}), same numbers, published near the printed year",
    "same_title": "no film near the printed year, but the same words as the titles of rows matched to one film "
                  "on other lists",
    "unmatched": "no film found, or a tie between films",
}

_STOP = {"a", "an", "the"}
_WORDS = {"bros": "brothers"}
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
         "fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def _spell(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens - 2] + (_ONES[ones] if ones else "")


def words(title: str | None) -> list[str]:
    """The title's words, as compared: normalized, articles dropped, small numbers spelled out."""
    out = []
    for w in match.norm(title).split():
        w = _WORDS.get(w, w)
        if w.isdigit() and int(w) < 100:
            w = _spell(int(w))
        if w not in _STOP:
            out.append(w)
    return out


def squash(title: str | None) -> str:
    """The title as compared, with no spaces: "The Bachelor and the Bobby-Soxer" and Variety's
    "Bachelor and Bobbysoxer" are both "bachelorandbobbysoxer"."""
    return "".join(words(title))


_LINKS = {"in", "of", "and"}


def word_key(title: str | None) -> str:
    """The title's words in any order, give or take "in", "of" and "and", for telling the same
    film printed two ways on different lists: "Around the World in 80 Days" and "80 Days Around
    the World" are both "around days eighty world"."""
    return " ".join(sorted({w for w in words(title) if w not in _LINKS}))


@dataclass
class Film:
    title_id: str
    qid: str | None
    sitelinks: int
    years: set[int] = field(default_factory=set)
    names: list[tuple[str, ...]] = field(default_factory=list)  # each name's words


def load_films(films: pl.DataFrame | None, titles: pl.DataFrame) -> list[Film]:
    """Every Wikidata film (label and aliases, every year it was published) and every published
    title (its own title and year), one entry per title_id."""
    by_id: dict[str, Film] = {}

    def add(title_id: str, qid: str | None, sitelinks: int, years, names) -> None:
        f = by_id.setdefault(title_id, Film(title_id, qid, sitelinks))
        f.qid = f.qid or qid
        f.sitelinks = max(f.sitelinks, sitelinks)
        f.years.update(y for y in years if y is not None)
        for n in names:
            w = tuple(words(n))
            if w and w not in f.names:
                f.names.append(w)

    if films is not None:
        for r in films.select("qid", "tt", "label", "aliases", "sitelinks", "dates").iter_rows(named=True):
            add(r["tt"] or f"bb_{r['qid'].lower()}", r["qid"], r["sitelinks"] or 0,
                [d["year"] for d in r["dates"] or []], [r["label"], *(r["aliases"] or [])])
    for r in titles.select("title_id", "wikidata_qid", "title", "year").iter_rows(named=True):
        add(r["title_id"], r["wikidata_qid"], 0, [r["year"]], [r["title"]])
    return list(by_id.values())


class Index:
    """The films' names by year published, for the years a printed year can mean."""

    def __init__(self, films: list[Film]) -> None:
        self.by_year: dict[int, list[tuple[tuple[str, ...], str, Film]]] = defaultdict(list)
        self.flat: dict[tuple[int, str], list[Film]] = defaultdict(list)
        for f in films:
            for y in f.years:
                for n in f.names:
                    self.by_year[y].append((n, "".join(n), f))
                    self.flat[(y, "".join(n))].append(f)

    def years(self, year: int) -> range:
        return range(year - YEARS_BEFORE, year + YEARS_AFTER + 1)


def _best(found: list[Film]) -> Film | None:
    """The film with the most sitelinks; None on a tie."""
    unique = {f.title_id: f for f in found}
    ranked = sorted(unique.values(), key=lambda f: (-f.sitelinks, f.title_id))
    if not ranked or (len(ranked) > 1 and ranked[1].sitelinks == ranked[0].sitelinks):
        return None
    return ranked[0]


def match_row(row: dict, index: Index) -> tuple[Film | None, str]:
    printed = tuple(words(row["title"]))
    if not printed or row.get("year") is None:
        return None, "unmatched"
    flat = "".join(printed)
    years = index.years(row["year"])
    tiers = (
        ("title_year", lambda: [f for y in years for f in index.flat.get((y, flat), [])]),
        ("short_title", lambda: [f for y in years for n, _, f in index.by_year.get(y, [])
                                 if len(n) > len(printed) and n[:len(printed)] == printed]),
    )
    for method, found in tiers:
        films = found()
        if films:
            best = _best(films)
            return best, method if best else "unmatched"
    nums = match.numbers(" ".join(printed))
    scored: dict[str, tuple[float, Film]] = {}
    for y in years:
        for n, name, f in index.by_year.get(y, []):
            score = fuzz.ratio(flat, name, score_cutoff=FUZZY_MIN)
            if score and match.numbers(" ".join(n)) == nums and score > scored.get(f.title_id, (0.0,))[0]:
                scored[f.title_id] = (score, f)
    if scored:
        top = max(s for s, _ in scored.values())
        best = _best([f for s, f in scored.values() if s == top])
        return best, "fuzzy" if best else "unmatched"
    return None, "unmatched"


def match_rows(rows: list[dict], films: pl.DataFrame | None, titles: pl.DataFrame) -> list[dict]:
    loaded = load_films(films, titles)
    index = Index(loaded)
    out = []
    for r in rows:
        film, method = match_row(r, index)
        out.append({**r, "title_id": film.title_id if film else None,
                    "wikidata_qid": film.qid if film else None, "match_method": method})
    _same_title(out, {f.title_id: f for f in loaded})
    for r in out:
        r["film_key"] = r["wikidata_qid"] or r["title_id"] or word_key(r["title"]) or None
    return out


def _same_title(rows: list[dict], films: dict[str, Film]) -> None:
    """Match the rows left unmatched whose printed title has the same words as rows matched to one
    film, published by a year after their printed year (any year, when none is printed)."""
    by_title: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r["title_id"]:
            by_title[word_key(r["title"])].add(r["title_id"])
    for r in rows:
        found = by_title.get(word_key(r["title"]), set())
        if r["title_id"] or len(found) != 1:
            continue
        film = films[next(iter(found))]
        if r.get("year") is None or (film.years and min(film.years) <= r["year"] + YEARS_AFTER):
            r.update(title_id=film.title_id, wikidata_qid=film.qid, match_method="same_title")


def _place(r: dict) -> str:
    return f"#{r['rank']}" if r["rank"] is not None else "(below the top)"


def _report(rows: list[dict], titles: pl.DataFrame, films_loaded: int) -> dict:
    published = set(titles["title_id"].to_list())
    lists = Counter(f"{r['publication']} {r['list_date']}" for r in rows)
    unmatched = [r for r in rows if r["match_method"] == "unmatched"]
    return {
        "rows": len(rows),
        "lists": dict(lists),
        "wikidata_films": films_loaded,
        "match_methods": dict(Counter(r["match_method"] for r in rows)),
        "on_the_site": sum(1 for r in rows if r["title_id"] in published),
        "unmatched": [f"{r['publication']} {r['list_date']} {_place(r)}: {r['title']} ({r['year']})"
                      for r in unmatched],
        "matches": [f"{_place(r)} {r['title']} ({r['year']}) -> {r['title_id']} {r['wikidata_qid'] or ''} "
                    f"[{r['match_method']}]" for r in rows if r["title_id"]],
    }


def run() -> list[Path]:
    """Build step, after the titles are published: write trade_lists.parquet (nothing when the CSV
    has no rows: the site does without the table)."""
    site_dir, build_dir = paths.site_data(), paths.data_build()
    rows = load_manual(CSV)
    if not rows:
        print(f"  trade_lists: {CSV} has no rows, nothing to publish")
        return []
    titles = pl.read_parquet(site_dir / "titles.parquet", columns=["title_id", "wikidata_qid", "title", "year"])
    films_path = build_dir / "wikidata_films.parquet"
    films = pl.read_parquet(films_path) if films_path.is_file() else None
    matched = match_rows(rows, films, titles)
    out = site_dir / "trade_lists.parquet"
    pl.DataFrame([{k: r.get(k) for k in SCHEMA} for r in matched], schema=SCHEMA).write_parquet(out)
    report = _report(matched, titles, films.height if films is not None else 0)
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"  trade_lists: {report['rows']} rows in {len(report['lists'])} list(s), matched against "
          f"{report['wikidata_films']} Wikidata films; methods {report['match_methods']}; "
          f"{report['on_the_site']} with a page on the site; unmatched: "
          f"{'; '.join(report['unmatched'][:40]) or 'none'}")
    return [out]
