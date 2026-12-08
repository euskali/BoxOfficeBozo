"""M4: directors, cast, production companies, franchises and MPA ratings of the matched films, from Wikidata
(CC0), the cast billed in the order of their Wikipedia articles' Starring lists.

For every title with a Wikidata item (``titles.parquet``), highest-grossing first:

* **Statements**, from the Wikidata API's ``wbgetentities`` (www.wikidata.org),
  50 items a request: director (P57), cast member (P161) and voice actor
  (P725), in statement order, with any series-ordinal (P1545) qualifier, and
  the film's English Wikipedia article (its ``enwiki`` sitelink).
  Animated films list their cast as voice actors (Toy Story has no P161).
  RDF, and so SPARQL, has no statement order, so this can't come from QLever.
  The API sends every claim of each film (about 90 kB a film), so only those
  three properties and the article title are kept in the raw cache.
* **People**, from QLever, 200 films a query: the English label (else
  ``mul``) and IMDb person id (P345) of everyone in those statements.
* **Production companies**, from QLever, 200 films a query: each film's
  production company (P272) statements that aren't deprecated, with the
  company's English label (else ``mul``). They need no order, so they come
  from QLever, not the API.
* **Franchises**, from QLever, 200 films a query: each film's series (P179) and
  media franchise (P8345) statements that aren't deprecated, and every series
  or franchise those belong to in turn (the same two properties, any depth),
  with English (else ``mul``) labels and whether the item is a Wikimedia list.
  ``franchise_groups`` turns them into franchises: see there.
* **MPA ratings**, from QLever, 200 films a query: each film's MPA film rating
  (P1657) statements that aren't deprecated. A film's rating is its preferred
  statements' if it has any, else its normal ones', when they all name the same
  rating; films whose statements disagree (a re-rating, an extended cut) are
  reported and left without one. They fill ``titles.mpaa`` only where the
  weekend charts' own data (Box Office Mojo's) had no rating, and
  ``titles.mpaa_source`` says which source each rating came from.
* **Starring lists**, from the English Wikipedia API (en.wikipedia.org), 50
  articles a request: the ``starring`` field of each article's
  ``{{Infobox film}}``, which lists the stars in the film's billing (poster)
  order. Only that field is kept in the raw cache.

Requests carry the month (``requestid`` for the APIs, a marker comment for
QLever), so credits refresh monthly. A run fetches what this month's cache
lacks until its time budget runs out or a request fails; a film not fetched
yet this month uses its newest older answer. Once this month covers every
film, older months' answers are deleted from the raw cache. (Claims cached
before the article title was asked for are *legacy*: they stand in until
this month's are fetched, then go.)

Billing: a film's cast is its longer list of P161 and P725 statements, then
anyone only in the other. Wikidata's statement order is only the order
editors added the cast in (Psycho's lists Anthony Perkins 12th), so the
actors named in the film's Wikipedia Starring list come first, in that
list's order, matched to the cast by name. Then come actors with a P1545
ordinal, in ordinal order, then the rest in statement order; ``billing`` is
the position (1 is top billed) and ``billing_source`` says which rule placed
the actor. Deprecated statements and unknown values are skipped. A Starring
name that matches no cast member is left out (it has no Wikidata item here).
Directors have no billing.

Writes ``people.parquet``, ``credits.parquet``, ``companies.parquet``, ``title_companies.parquet``,
``franchises.parquet`` and ``title_franchises.parquet`` to ``site/public/data/``, fills ratings into ``titles.parquet``
there, and writes ``credits_report.json`` to ``data/build/``.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import polars as pl

from .. import paths
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import wikidata as wd

API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
CLAIMS_BATCH = 50  # wbgetentities' limit without bot rights
PEOPLE_BATCH = 200  # films a QLever people query: ~8 s and a ~4 kB URL for the 200 biggest (Nov 2026)
WIKIPEDIA_BATCH = 50  # titles a query without bot rights: ~0.5 MB of lead sections for 50 big films (Dec 2026)
COMPANIES_BATCH = 200  # films a QLever companies query: a ~4 kB URL, like the people query's
RATINGS_BATCH = 200  # films a QLever ratings query, the same
FRANCHISES_BATCH = 200  # films a QLever franchises query, the same
CLAIMS, LEGACY_CLAIMS, PEOPLE, COMPANIES, RATINGS, FRANCHISES, WIKIPEDIA = (
    "claims", "claims-legacy", "people", "companies", "ratings", "franchises", "wikipedia")
QLEVER_KINDS = (PEOPLE, COMPANIES, RATINGS, FRANCHISES)
# A batch's claims come first: they name its articles.
KIND_ORDER = {CLAIMS: 0, PEOPLE: 1, COMPANIES: 2, RATINGS: 3, FRANCHISES: 4, WIKIPEDIA: 5}
DIRECTOR, ACTOR = "director", "actor"
PROPS = ("P57", "P161", "P725")
ORDINAL = "P1545"
SITE = "enwiki"
STARRING = "starring"
BILLED_BY = ("wikipedia", "p1545", "statement_order")  # billing_source values, in the order they rank
TOP_BILLED = 4  # coverage check: the share of films with at least this many cast members (M4)
TOP_TITLES = 1000
ENV_MINUTES = "BOFFO_CREDITS_MINUTES"
DEFAULT_MINUTES = 60.0  # a full month's refresh took ~40 min (Nov 2026) before the Wikipedia requests
REQUEST_ID = "BoxOfficeBozo-credits-{stamp}"
REQUEST_ID_RE = re.compile(r"^BoxOfficeBozo-credits-(?P<stamp>\d{4}-\d{2})$")
MARKER = "# BoxOfficeBozo Wikidata credits {stamp} ({what})"  # not wikidata.MARKER_RE: M3's pruning skips it
MARKER_RE = re.compile(r"^# BoxOfficeBozo Wikidata credits (?P<stamp>\d{4}-\d{2}) \((?P<what>[a-z]+) ")
VALUES_RE = re.compile(r"VALUES \?film \{([^}]*)\}")
QID_RE = re.compile(r"^Q\d+$")
NM_RE = re.compile(r"^nm\d{7,}$")
ENTITY = "http://www.wikidata.org/entity/"

PEOPLE_QUERY = """SELECT ?person (GROUP_CONCAT(DISTINCT ?en; separator="|") AS ?labelEn)
  (GROUP_CONCAT(DISTINCT ?mul; separator="|") AS ?labelMul)
  (GROUP_CONCAT(DISTINCT ?nm; separator="|") AS ?imdbs)
WHERE {{
  {{ SELECT DISTINCT ?person WHERE {{
    VALUES ?film {{ {values} }}
    ?film p:P57|p:P161|p:P725 ?st . ?st ps:P57|ps:P161|ps:P725 ?person .
    FILTER(STRSTARTS(STR(?person), "http://www.wikidata.org/entity/Q")) }} }}
  OPTIONAL {{ ?person wdt:P345 ?nm . FILTER(STRSTARTS(?nm, "nm")) }}
  OPTIONAL {{ ?person rdfs:label ?en . FILTER(LANG(?en) = "en") }}
  OPTIONAL {{ ?person rdfs:label ?mul . FILTER(LANG(?mul) = "mul") }}
}}
GROUP BY ?person"""

COMPANIES_QUERY = """SELECT ?film ?company (GROUP_CONCAT(DISTINCT ?en; separator="|") AS ?labelEn)
  (GROUP_CONCAT(DISTINCT ?mul; separator="|") AS ?labelMul)
WHERE {{
  VALUES ?film {{ {values} }}
  ?film p:P272 ?st . ?st ps:P272 ?company . ?st wikibase:rank ?rank .
  FILTER(?rank != wikibase:DeprecatedRank)
  FILTER(STRSTARTS(STR(?company), "http://www.wikidata.org/entity/Q"))
  OPTIONAL {{ ?company rdfs:label ?en . FILTER(LANG(?en) = "en") }}
  OPTIONAL {{ ?company rdfs:label ?mul . FILTER(LANG(?mul) = "mul") }}
}}
GROUP BY ?film ?company"""

RATINGS_QUERY = """SELECT ?film ?rating ?rank WHERE {{
  VALUES ?film {{ {values} }}
  ?film p:P1657 ?st . ?st ps:P1657 ?rating . ?st wikibase:rank ?rank .
  FILTER(?rank != wikibase:DeprecatedRank)
}}"""
# Wikidata's items for the MPA's ratings (P1657 values, checked on QLever Dec 2026: these nine
# are on 7,000 films; any other value is ignored). X, GP, M and M/PG are the old ratings.
MPA_RATINGS = {"Q18665330": "G", "Q18665334": "PG", "Q18665339": "PG-13", "Q18665344": "R", "Q18665349": "NC-17",
               "Q47274658": "X", "Q29841078": "GP", "Q29841070": "M", "Q50321114": "M/PG"}
# A film's series and franchises, and theirs, to any depth: Avengers: Endgame is in the Avengers
# series, which is in the Marvel Cinematic Universe. Only the film's own statements are ranked
# (deprecated ones skipped); the series' own links are their best-ranked (wdt:).
FRANCHISES_QUERY = """SELECT ?film ?franchise (GROUP_CONCAT(DISTINCT ?en; separator="|") AS ?labelEn)
  (GROUP_CONCAT(DISTINCT ?mul; separator="|") AS ?labelMul) (MAX(?l) AS ?list)
WHERE {{
  VALUES ?film {{ {values} }}
  {{ ?film p:P179 ?st . ?st ps:P179 ?s . }} UNION {{ ?film p:P8345 ?st . ?st ps:P8345 ?s . }}
  ?st wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank)
  ?s (wdt:P179|wdt:P8345)* ?franchise .
  FILTER(STRSTARTS(STR(?franchise), "http://www.wikidata.org/entity/Q"))
  OPTIONAL {{ ?franchise rdfs:label ?en . FILTER(LANG(?en) = "en") }}
  OPTIONAL {{ ?franchise rdfs:label ?mul . FILTER(LANG(?mul) = "mul") }}
  OPTIONAL {{ ?franchise wdt:P31 wd:Q13406463 . BIND(1 AS ?l) }}
}}
GROUP BY ?film ?franchise"""
# Wikidata's "Wikimedia list article": a series statement pointing at one ("list of Pixar films",
# "BBC's 100 Greatest Films of the 21st Century") puts a film on a list, not in a franchise.
LIST_ITEM = "Q13406463"
MIN_FRANCHISE_FILMS = 2  # a franchise needs two films here: one film is just that film
PREFERRED = "http://wikiba.se/ontology#PreferredRank"
# titles.mpaa values that aren't a rating, so Wikidata's may fill them.
NO_RATING = ["Unknown", "Not Yet Rated"]
FROM_CHARTS, FROM_WIKIDATA = "bom", "wikidata"  # titles.mpaa_source

CREDITS_SCHEMA = {"title_id": pl.String, "person_id": pl.String, "role": pl.String, "billing": pl.Int32,
                  "billing_source": pl.String}
PEOPLE_SCHEMA = {"person_id": pl.String, "imdb_id": pl.String, "name": pl.String}
COMPANIES_SCHEMA = {"company_id": pl.String, "name": pl.String}
TITLE_COMPANIES_SCHEMA = {"title_id": pl.String, "company_id": pl.String}
# also: the other Wikidata items folded into this franchise (franchise_groups), space-separated.
FRANCHISES_SCHEMA = {"franchise_id": pl.String, "name": pl.String, "also": pl.String}
TITLE_FRANCHISES_SCHEMA = {"title_id": pl.String, "franchise_id": pl.String}


# --- requests ------------------------------------------------------------------

def _check_qids(qids: list[str]) -> None:
    bad = [q for q in qids if not QID_RE.match(q)]
    if bad or not qids:
        raise ValueError(f"not Wikidata item ids: {bad[:3] or 'none given'}")


def claims_url(qids: list[str], stamp: str) -> str:
    _check_qids(qids)
    return API + "?" + urlencode({"action": "wbgetentities", "format": "json", "props": "claims|sitelinks",
                                  "sitefilter": SITE, "ids": "|".join(qids),
                                  "requestid": REQUEST_ID.format(stamp=stamp)})


def wikipedia_url(titles: list[str], stamp: str) -> str:
    """The lead sections (where the infobox is) of up to WIKIPEDIA_BATCH English Wikipedia articles."""
    if not titles or any(not t.strip() or "|" in t for t in titles):
        raise ValueError(f"not Wikipedia article titles: {titles[:3] or 'none given'}")
    return WIKIPEDIA_API + "?" + urlencode({
        "action": "query", "format": "json", "formatversion": "2", "prop": "revisions", "rvprop": "content",
        "rvslots": "main", "rvsection": "0", "redirects": "1", "titles": "|".join(titles),
        "requestid": REQUEST_ID.format(stamp=stamp)})


def _film_query(kind: str, template: str, qids: list[str], stamp: str) -> str:
    _check_qids(qids)
    marker = MARKER.format(stamp=stamp, what=f"{kind} {qids[0]}+{len(qids) - 1}")
    prefixes = wd.PREFIXES + "PREFIX ps: <http://www.wikidata.org/prop/statement/>\n"
    return marker + "\n" + prefixes + template.format(values=" ".join(f"wd:{q}" for q in qids))


def people_query(qids: list[str], stamp: str) -> str:
    return _film_query(PEOPLE, PEOPLE_QUERY, qids, stamp)


def people_url(qids: list[str], stamp: str) -> str:
    return wd.query_url(people_query(qids, stamp))


def companies_query(qids: list[str], stamp: str) -> str:
    return _film_query(COMPANIES, COMPANIES_QUERY, qids, stamp)


def companies_url(qids: list[str], stamp: str) -> str:
    return wd.query_url(companies_query(qids, stamp))


def ratings_query(qids: list[str], stamp: str) -> str:
    return _film_query(RATINGS, RATINGS_QUERY, qids, stamp)


def ratings_url(qids: list[str], stamp: str) -> str:
    return wd.query_url(ratings_query(qids, stamp))


def franchises_query(qids: list[str], stamp: str) -> str:
    return _film_query(FRANCHISES, FRANCHISES_QUERY, qids, stamp)


def franchises_url(qids: list[str], stamp: str) -> str:
    return wd.query_url(franchises_query(qids, stamp))


def parse_request(url: str) -> tuple[str, str, tuple[str, ...]] | None:
    """(kind, month, film ids) of one of our cached credits requests, else None. A Wikipedia
    request's are article titles, not film ids."""
    query = parse_qs(urlsplit(url).query)
    if url.startswith(API + "?"):
        m = REQUEST_ID_RE.match(query.get("requestid", [""])[0])
        if not m or query.get("action") != ["wbgetentities"]:
            return None
        kind = CLAIMS if "sitelinks" in query.get("props", [""])[0].split("|") else LEGACY_CLAIMS
        return kind, m["stamp"], tuple(query.get("ids", [""])[0].split("|"))
    if url.startswith(WIKIPEDIA_API + "?"):
        m = REQUEST_ID_RE.match(query.get("requestid", [""])[0])
        if not m or query.get("action") != ["query"]:
            return None
        return WIKIPEDIA, m["stamp"], tuple(query.get("titles", [""])[0].split("|"))
    if url.startswith(wd.ENDPOINT + "?"):
        text = query.get("query", [""])[0]
        m, values = MARKER_RE.match(text), VALUES_RE.search(text)
        if not m or not values or m["what"] not in QLEVER_KINDS:
            return None
        return m["what"], m["stamp"], tuple(re.findall(r"wd:(Q\d+)", values[1]))
    return None


# --- the API's answer --------------------------------------------------------

def _api_doc(body: bytes) -> dict:
    try:
        doc = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"not JSON: {exc}") from exc
    if not isinstance(doc, dict) or "error" in doc or not isinstance(doc.get("entities"), dict):
        raise ValueError(f"not a wbgetentities answer: {str(doc.get('error') if isinstance(doc, dict) else doc)[:200]}")
    return doc


def validate_claims(body: bytes) -> None:
    _api_doc(body)


def _statement(claim: dict) -> list:
    """[value item id or None, rank, P1545 ordinal or None], in the claim's own order."""
    snak = claim.get("mainsnak") or {}
    value = (snak.get("datavalue") or {}).get("value") if snak.get("snaktype") == "value" else None
    qid = value.get("id") if isinstance(value, dict) else None
    ordinals = [(q.get("datavalue") or {}).get("value") for q in (claim.get("qualifiers") or {}).get(ORDINAL, [])
                if q.get("snaktype") == "value"]
    return [qid, claim.get("rank", "normal"), next((o for o in ordinals if isinstance(o, str)), None)]


def reduce_claims(body: bytes) -> bytes:
    """Keep each entity's P57, P161 and P725 statements (in order) and its English Wikipedia
    article title (``enwiki``, None when it has none); drop every other claim."""
    out: dict[str, dict] = {}
    for key, ent in _api_doc(body)["entities"].items():
        rec: dict = {"id": ent.get("id") or key}
        if "missing" in ent:
            rec["missing"] = True
        claims = ent.get("claims") or {}
        for prop in PROPS:
            rec[prop] = [_statement(c) for c in claims.get(prop, [])]
        if isinstance(ent.get("sitelinks"), dict):
            rec[SITE] = (ent["sitelinks"].get(SITE) or {}).get("title")
        out[key] = rec
        source = (ent.get("redirects") or {}).get("from")
        if source:
            out.setdefault(source, rec)
    return json.dumps({"entities": out}, separators=(",", ":"), sort_keys=True).encode("utf-8")


def load_claims(path: Path) -> dict[str, dict]:
    body = path.read_bytes()
    doc = json.loads(body.decode("utf-8"))
    if any("claims" in e for e in doc.get("entities", {}).values()):  # an unreduced answer
        doc = json.loads(reduce_claims(body).decode("utf-8"))
    return doc["entities"]


def parse_people(rows: list[dict[str, str]]) -> dict[str, dict]:
    """QLever rows -> person id -> {person_id, imdb_id, name}. English label, else mul; a bare
    item id isn't a name (QLever can return one as an English label: see wikidata.py)."""
    out = {}
    for r in rows:
        item = r.get("person", "")
        if not item.startswith(ENTITY + "Q"):
            continue
        qid = item.removeprefix(ENTITY)
        labels = [v for key in ("labelEn", "labelMul") for v in sorted(_split(r.get(key))) if not QID_RE.match(v)]
        nms = sorted(n for n in _split(r.get("imdbs")) if NM_RE.match(n))
        out[qid] = {"person_id": qid, "imdb_id": nms[0] if nms else None, "name": labels[0] if labels else None}
    return out


def parse_companies(rows: list[dict[str, str]]) -> tuple[dict[str, list[str]], dict[str, str | None]]:
    """QLever rows -> (film id -> its production companies, company id -> name). English label,
    else mul, as for people."""
    films: dict[str, list[str]] = {}
    names: dict[str, str | None] = {}
    for r in rows:
        film, company = r.get("film", ""), r.get("company", "")
        if not film.startswith(ENTITY + "Q") or not company.startswith(ENTITY + "Q"):
            continue
        fid, cid = film.removeprefix(ENTITY), company.removeprefix(ENTITY)
        if not QID_RE.match(fid) or not QID_RE.match(cid):
            continue
        labels = [v for key in ("labelEn", "labelMul") for v in sorted(_split(r.get(key))) if not QID_RE.match(v)]
        films.setdefault(fid, [])
        if cid not in films[fid]:
            films[fid].append(cid)
        if names.get(cid) is None:
            names[cid] = labels[0] if labels else None
    return films, names


def parse_franchises(rows: list[dict[str, str]]
                     ) -> tuple[dict[str, list[str]], dict[str, str | None], set[str]]:
    """QLever rows -> (film id -> its series and franchises, every level up; item id -> name;
    the items that are Wikimedia lists). Names as for people: English label, else mul."""
    films: dict[str, list[str]] = {}
    names: dict[str, str | None] = {}
    lists: set[str] = set()
    for r in rows:
        film, item = r.get("film", ""), r.get("franchise", "")
        if not film.startswith(ENTITY + "Q") or not item.startswith(ENTITY + "Q"):
            continue
        fid, iid = film.removeprefix(ENTITY), item.removeprefix(ENTITY)
        if not QID_RE.match(fid) or not QID_RE.match(iid):
            continue
        labels = [v for key in ("labelEn", "labelMul") for v in sorted(_split(r.get(key))) if not QID_RE.match(v)]
        films.setdefault(fid, [])
        if iid not in films[fid]:
            films[fid].append(iid)
        if names.get(iid) is None:
            names[iid] = labels[0] if labels else None
        if (r.get("list") or "").strip() not in ("", "0"):
            lists.add(iid)
    return films, names, lists


def parse_ratings(rows: list[dict[str, str]]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """QLever rows -> (film id -> its MPA rating, film id -> the ratings its statements disagree
    on). Preferred statements outrank normal ones; values that aren't an MPA rating are ignored."""
    best: dict[str, tuple[bool, set[str]]] = {}
    for r in rows:
        film, rating = r.get("film", ""), r.get("rating", "")
        code = MPA_RATINGS.get(rating.removeprefix(ENTITY)) if rating.startswith(ENTITY) else None
        fid = film.removeprefix(ENTITY)
        if not film.startswith(ENTITY) or not QID_RE.match(fid) or code is None:
            continue
        preferred = r.get("rank") == PREFERRED
        had = best.get(fid)
        if had is None or preferred > had[0]:
            best[fid] = (preferred, {code})
        elif preferred == had[0]:
            had[1].add(code)
    ratings = {f: next(iter(codes)) for f, (_, codes) in best.items() if len(codes) == 1}
    conflicts = {f: sorted(codes) for f, (_, codes) in best.items() if len(codes) > 1}
    return ratings, conflicts


def _split(value: str | None) -> list[str]:
    return [v for v in (value or "").split("|") if v]


# --- Wikipedia's answer ----------------------------------------------------------

COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
REF_RE = re.compile(r"<ref\b[^>]*/\s*>|<ref\b[^>]*>.*?</ref\s*>", re.S | re.I)
INFOBOX_RE = re.compile(r"\{\{\s*infobox[ _]+film\s*(?=[|}\n<])", re.I)
LINK_RE = re.compile(r"\[\[([^\[\]]*)\]\]")
SENTINEL_RE = re.compile(r"\x00(\d+)\x00")
BR_RE = re.compile(r"<br\s*/?\s*>", re.I)
TAG_RE = re.compile(r"<[^>]*>")
# What separates names in a Starring field: list templates' pipes and braces, line breaks, bullets.
NAME_SPLIT_RE = re.compile(r"(\{\{)|\}\}|\||\n|\*|•|,|;|\band\b", re.I)
NAMESPACE_RE = re.compile(r"^\s*(file|image|category|wikipedia|wp|help|template|special|portal|draft|user|"
                          r"wikt|wiktionary|mos)\s*:", re.I)
DISAMBIGUATION_RE = re.compile(r"\s*\([^()]*\)\s*$")
# Footnote templates, dropped whole: their text isn't a name.
FOOTNOTES = ("efn", "efn-ua", "efn-lr", "refn", "sfn", "sfnp", "cn", "citation needed", "r", "ref label", "note label")


def _wikipedia_doc(body: bytes) -> dict:
    try:
        doc = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"not JSON: {exc}") from exc
    if not isinstance(doc, dict) or "error" in doc or not isinstance((doc.get("query") or {}).get("pages"), list):
        raise ValueError(f"not a Wikipedia query answer: {str(doc.get('error') if isinstance(doc, dict) else doc)[:200]}")
    if "continue" in doc:  # some pages came without their text: ask for fewer titles a request
        raise ValueError(f"the answer is incomplete (continue: {str(doc['continue'])[:100]})")
    return doc


def validate_wikipedia(body: bytes) -> None:
    _wikipedia_doc(body)


def reduce_wikipedia(body: bytes) -> bytes:
    """Keep each page's infobox Starring field (its wikitext; None when the page or field is
    missing) and the answer's title normalizations and redirects; drop the rest of the text."""
    query = _wikipedia_doc(body)["query"]
    redirects = {r["from"]: r["to"] for key in ("normalized", "redirects") for r in query.get(key) or []
                 if isinstance(r, dict) and r.get("from") and r.get("to")}
    pages: dict[str, str | None] = {}
    for page in query["pages"]:
        title = page.get("title") if isinstance(page, dict) else None
        if not title:
            continue
        revisions = page.get("revisions") or [{}]
        text = (((revisions[0].get("slots") or {}).get("main") or {}).get("content")) if revisions else None
        pages[title] = infobox_field(text, STARRING) if isinstance(text, str) else None
    return json.dumps({"redirects": redirects, "pages": pages}, separators=(",", ":"), sort_keys=True,
                      ensure_ascii=False).encode("utf-8")


def load_wikipedia(path: Path) -> dict:
    """A cached Wikipedia answer: {"redirects": {from: to}, "pages": {title: Starring wikitext or None}}."""
    body = path.read_bytes()
    doc = json.loads(body.decode("utf-8"))
    if "query" in doc:  # an unreduced answer
        doc = json.loads(reduce_wikipedia(body).decode("utf-8"))
    return doc


def infobox_field(wikitext: str, name: str) -> str | None:
    """The value of the ``name`` field of the page's first ``{{Infobox film}}``, without comments
    or references; None when there is no such infobox or field."""
    text = REF_RE.sub("", COMMENT_RE.sub("", wikitext))
    m = INFOBOX_RE.search(text)
    if not m:
        return None
    fields: list[str] = []
    field: list[str] = []
    depth, i = 0, m.end()
    while i < len(text):
        pair = text[i:i + 2]
        if pair in ("{{", "[["):
            depth += 1
            field.append(pair)
            i += 2
        elif pair in ("}}", "]]") and depth > 0:
            depth -= 1
            field.append(pair)
            i += 2
        elif pair == "}}":  # the infobox's own end
            break
        elif text[i] == "|" and depth == 0:
            fields.append("".join(field))
            field = []
            i += 1
        else:
            field.append(text[i])
            i += 1
    fields.append("".join(field))
    for f in fields:
        key, eq, value = f.partition("=")
        if eq and key.strip().lower() == name:
            return value.strip()
    return None


def _drop_templates(text: str, names: tuple[str, ...]) -> str:
    """``text`` without the templates named (with everything inside them)."""
    out: list[str] = []
    i = 0
    while i < len(text):
        if text.startswith("{{", i):
            m = re.match(r"\{\{\s*([^|{}]*?)\s*(?:\||\}\})", text[i:])
            if m and m[1].lower() in names:
                depth, j = 0, i
                while j < len(text):
                    if text.startswith("{{", j):
                        depth, j = depth + 1, j + 2
                    elif text.startswith("}}", j):
                        depth, j = depth - 1, j + 2
                        if depth == 0:
                            break
                    else:
                        j += 1
                i = j
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _link_name(inner: str) -> tuple[str, str] | None:
    """(article title without its disambiguation, shown text) of a wikilink to a person's article."""
    target, _, shown = inner.partition("|")
    target = target.split("#", 1)[0].replace("_", " ").strip()
    if not target or target.startswith(":") or NAMESPACE_RE.match(target):
        return None
    target = DISAMBIGUATION_RE.sub("", target).strip()
    shown = TAG_RE.sub("", shown).strip(" '\"") or target
    return target, shown


def _plain_name(text: str) -> str | None:
    name = text.strip(" '\"\t.")
    if not 2 <= len(name) <= 60 or name[0] in "([" or not any(ch.isalpha() for ch in name) or set(name) & set("={}"):
        return None
    return name


def starring_names(value: str | None) -> list[tuple[str, str]]:
    """The names in a Starring field, in order: (linked article title or the name, shown name).
    Handles the usual forms: ``{{Plainlist|* [[A]] * [[B]]}}``, ``{{ubl|[[A]]|B}}``, ``[[A]]<br />[[B]]``."""
    if not value:
        return []
    text = html.unescape(_drop_templates(value, FOOTNOTES))
    links: list[str] = []

    def keep(m: re.Match) -> str:
        links.append(m[1])
        return f"\x00{len(links) - 1}\x00"

    text = TAG_RE.sub("", BR_RE.sub("\n", LINK_RE.sub(keep, text)))
    out: list[tuple[str, str]] = []
    template_name = False  # the next piece is a template's name ("Plainlist"), not a person's
    for piece in NAME_SPLIT_RE.split(text):
        if piece == "{{":
            template_name = True
            continue
        if piece is None or not piece.strip():
            continue
        is_name_of_template, template_name = template_name, False
        ids = [int(k) for k in SENTINEL_RE.findall(piece)]
        if ids:
            out += [n for n in (_link_name(links[k]) for k in ids) if n]
        elif not is_name_of_template and (name := _plain_name(piece)):
            out.append((name, name))
    return out


def name_key(name: str | None) -> str:
    """A name reduced to its letters and digits, without accents or case: "Zoë Saldaña" and
    "Zoe Saldana", "Robert Downey Jr." and "Robert Downey, Jr." match."""
    folded = unicodedata.normalize("NFKD", name or "")
    return "".join(ch for ch in folded if ch.isalnum() and not unicodedata.combining(ch)).casefold()


def match_starring(starring: list[tuple[str, str]], actors: list[str], names: dict[str, str | None]
                   ) -> tuple[list[str], list[str]]:
    """The film's actors named in its Starring list, in that list's order, and the list's names
    that match none of them. A name matches an actor whose label has the same ``name_key`` as the
    shown name or the linked article's title; ``actors`` is in billing order, so of two actors
    with the same name the higher-billed one is taken."""
    index: dict[str, str] = {}
    for qid in actors:
        key = name_key(names.get(qid))
        if key:
            index.setdefault(key, qid)
    order: list[str] = []
    unmatched: list[str] = []
    for title, shown in starring:
        qid = next((index[k] for k in (name_key(shown), name_key(title)) if k in index), None)
        if qid is None:
            unmatched.append(shown)
        elif qid not in order:
            order.append(qid)
    return order, unmatched


# --- credits -------------------------------------------------------------------

def _ordinal(value: str | None) -> int | None:
    try:
        n = int((value or "").strip())
    except ValueError:
        return None
    return n if n >= 0 else None


def _usable(statements: list) -> list:
    return [s for s in statements if s[0] and QID_RE.match(s[0]) and s[1] != "deprecated"]


def film_credits(title_id: str, rec: dict, starring: list[tuple[str, str]] | None = None,
                 names: dict[str, str | None] | None = None, unmatched: list[str] | None = None) -> list[dict]:
    """One film's credit rows: directors, then actors in billing order. ``starring`` is the
    film's Wikipedia Starring list (``starring_names``), matched to the cast by ``names``
    (person -> label); its names that match no actor are added to ``unmatched``."""
    rows = []
    directors: list[str] = []
    for qid, _, _ in _usable(rec.get("P57", [])):
        if qid not in directors:
            directors.append(qid)
            rows.append({"title_id": title_id, "person_id": qid, "role": DIRECTOR, "billing": None,
                         "billing_source": None})
    cast, voices = _usable(rec.get("P161", [])), _usable(rec.get("P725", []))
    first, second = (voices, cast) if len(voices) > len(cast) else (cast, voices)
    actors: dict[str, int | None] = {}  # person -> ordinal, in statement order
    for qid, _, ordinal in first + second:
        if qid not in actors:
            actors[qid] = _ordinal(ordinal)
        elif actors[qid] is None:
            actors[qid] = _ordinal(ordinal)
    ranked = [qid for _, (qid, _) in sorted(enumerate(actors.items()),
                                             key=lambda x: (x[1][1] is None, x[1][1] or 0, x[0]))]
    stars, missed = match_starring(starring or [], ranked, names or {})
    if unmatched is not None:
        unmatched += missed
    starred = set(stars)
    for billing, qid in enumerate(stars + [q for q in ranked if q not in starred], 1):
        source = BILLED_BY[0] if qid in starred else BILLED_BY[1] if actors[qid] is not None else BILLED_BY[2]
        rows.append({"title_id": title_id, "person_id": qid, "role": ACTOR, "billing": billing,
                     "billing_source": source})
    return rows


# --- the cache -----------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    kind: str  # CLAIMS, LEGACY_CLAIMS, PEOPLE, COMPANIES, RATINGS, FRANCHISES or WIKIPEDIA
    stamp: str
    qids: tuple[str, ...]  # film ids; article titles for WIKIPEDIA
    path: Path


def cached_entries() -> list[Entry]:
    """Every complete credits answer in the raw cache, oldest month first."""
    out = []
    for url in (API, wd.ENDPOINT, WIKIPEDIA_API):
        directory = paths.data_raw() / "http" / (urlsplit(url).hostname or "")
        if not directory.is_dir():
            continue
        for meta in sorted(directory.glob("*.meta.json")):
            try:
                request = json.loads(meta.read_text(encoding="utf-8")).get("url", "")
            except (OSError, json.JSONDecodeError):
                continue
            parsed = parse_request(request)
            body = meta.with_name(meta.name.removesuffix(".meta.json"))
            if parsed and body.is_file():  # the body is written last: it marks a complete entry
                out.append(Entry(*parsed, body))
    return sorted(out, key=lambda e: (e.stamp, e.kind, str(e.path)))


def _covered(entries: list[Entry], kind: str, stamp: str) -> set[str]:
    return {q for e in entries if e.kind == kind and e.stamp == stamp for q in e.qids}


def _articles(path: Path, qids) -> dict[str, str | None]:
    """Film -> its English Wikipedia article (None when it has none), from a claims answer."""
    recs = load_claims(path)
    return {q: recs[q].get(SITE) for q in qids if q in recs}


def month_articles(entries: list[Entry], stamp: str) -> dict[str, str | None]:
    """Film -> article, for the films this month's claims have answered."""
    out: dict[str, str | None] = {}
    for e in entries:
        if e.kind == CLAIMS and e.stamp == stamp:
            out.update(_articles(e.path, e.qids))
    return out


def _wikipedia_pending(qids, articles: dict[str, str | None], pages: set[str]) -> list[str]:
    """Films whose Starring list this month still lacks: their claims aren't fetched yet, or name an
    article not fetched yet. A film with no article needs nothing."""
    return [q for q in qids if q not in articles or (articles[q] and articles[q] not in pages)]


def fetch_month(fetcher: Fetcher, qids: list[str], stamp: str, deadline: float, log=print) -> dict:
    """Fetch what this month's cache lacks, biggest films first, until the deadline or an error."""
    entries = cached_entries()
    position = {q: i for i, q in enumerate(qids)}
    articles = month_articles(entries, stamp)
    pages = _covered(entries, WIKIPEDIA, stamp)
    plan = []
    for kind, size in ((CLAIMS, CLAIMS_BATCH), (PEOPLE, PEOPLE_BATCH), (COMPANIES, COMPANIES_BATCH),
                       (RATINGS, RATINGS_BATCH), (FRANCHISES, FRANCHISES_BATCH), (WIKIPEDIA, WIKIPEDIA_BATCH)):
        if kind == WIKIPEDIA:
            need = _wikipedia_pending(qids, articles, pages)
        else:
            have = _covered(entries, kind, stamp)
            need = [q for q in qids if q not in have]
        plan += [(position[need[i]], kind, need[i:i + size]) for i in range(0, len(need), size)]
    plan.sort(key=lambda p: (p[0], KIND_ORDER[p[1]]))  # a batch's claims first: they name its articles
    stats = {"planned": len(plan), "done": 0, "stopped": None}
    for _, kind, batch in plan:
        if kind == WIKIPEDIA:
            # The articles this batch's claims name, now that they're fetched. A film whose claims
            # another batch fetches later is left for the next run.
            titles = list(dict.fromkeys(t for q in batch if (t := articles.get(q)) and t not in pages))
            if not titles:
                stats["planned"] -= 1
                continue
        if time.monotonic() >= deadline:
            stats["stopped"] = "time budget"
            break
        try:
            if kind == CLAIMS:
                path = fetcher.fetch(claims_url(batch, stamp), suffix=".json", validate=validate_claims,
                                     reduce=reduce_claims)
                articles.update(_articles(path, batch))
            elif kind == PEOPLE:
                fetcher.fetch(people_url(batch, stamp), suffix=".json", validate=wd.validate_sparql)
            elif kind == COMPANIES:
                fetcher.fetch(companies_url(batch, stamp), suffix=".json", validate=wd.validate_sparql)
            elif kind == RATINGS:
                fetcher.fetch(ratings_url(batch, stamp), suffix=".json", validate=wd.validate_sparql)
            elif kind == FRANCHISES:
                fetcher.fetch(franchises_url(batch, stamp), suffix=".json", validate=wd.validate_sparql)
            else:
                fetcher.fetch(wikipedia_url(titles, stamp), suffix=".json", validate=validate_wikipedia,
                              reduce=reduce_wikipedia)
                pages.update(titles)
        except FetchDisabledError:
            stats["stopped"] = "fetching disabled"
            break
        except FetchError as exc:
            stats["stopped"] = f"error: {exc}"[:300]
            log(f"  credits: stopped fetching after {stats['done']} of {len(plan)} requests ({exc})")
            break
        stats["done"] += 1
        if stats["done"] % 25 == 0:
            log(f"  credits: {stats['done']}/{len(plan)} requests, {fetcher.network_requests} sent")
    return stats


def prune(entries: list[Entry], keep_stamp: str) -> int:
    """Delete cached credits answers from months other than ``keep_stamp``, and legacy claims."""
    removed = 0
    for e in entries:
        if e.stamp != keep_stamp or e.kind == LEGACY_CLAIMS:
            e.path.with_name(e.path.name + ".meta.json").unlink(missing_ok=True)
            e.path.unlink(missing_ok=True)
            removed += 1
    return removed


# --- the build step --------------------------------------------------------------

@dataclass(frozen=True)
class Film:
    title_id: str
    qid: str
    title: str | None
    gross: int


@dataclass
class Credits:
    people: pl.DataFrame
    credits: pl.DataFrame
    companies: pl.DataFrame
    title_companies: pl.DataFrame
    ratings: dict[str, str]  # title id -> its MPA rating on Wikidata
    report: dict
    franchises: pl.DataFrame
    title_franchises: pl.DataFrame


def ingest(fetcher: Fetcher, films: list[Film], today: date, deadline: float, log=print,
           exclusions: dict[str, str] | None = None) -> Credits:
    """``films`` biggest first; ``exclusions``: franchise item -> why it isn't one
    (data/manual/franchise_exclusions.csv). Raises FetchDisabledError when offline with nothing cached."""
    stamp = wd.stamp_of(today)
    wanted = list(dict.fromkeys(f.qid for f in films))
    stats = fetch_month(fetcher, wanted, stamp, deadline, log)

    entries = cached_entries()
    wanted_set = set(wanted)
    claims: dict[str, tuple[str, dict]] = {}
    people: dict[str, dict] = {}
    pages: dict[str, str | None] = {}  # article -> its Starring field
    redirects: dict[str, str] = {}
    film_companies: dict[str, list[str]] = {}  # film -> its production companies, from its newest answer
    company_names: dict[str, str | None] = {}
    film_ratings: dict[str, str | None] = {}  # film -> its MPA rating, from its newest answer
    rating_conflicts: dict[str, list[str]] = {}
    film_franchises: dict[str, list[str]] = {}  # film -> its series and franchises, from its newest answer
    franchise_names: dict[str, str | None] = {}
    list_items: set[str] = set()
    # Oldest month first, and a month's legacy claims before its own: the newest answer wins.
    for e in sorted(entries, key=lambda e: (e.stamp, e.kind == CLAIMS)):
        if e.kind in (CLAIMS, LEGACY_CLAIMS) and wanted_set.intersection(e.qids):
            for key, rec in load_claims(e.path).items():
                if key in wanted_set:
                    claims[key] = (e.stamp, rec)
        elif e.kind == PEOPLE and wanted_set.intersection(e.qids):
            people.update(parse_people(wd.parse_sparql_json(e.path.read_bytes())))
        elif e.kind == COMPANIES and wanted_set.intersection(e.qids):
            by_film, names_here = parse_companies(wd.parse_sparql_json(e.path.read_bytes()))
            for q in e.qids:  # a film the answer has no rows for has no production company
                film_companies[q] = by_film.get(q, [])
            company_names.update({c: n for c, n in names_here.items() if n is not None or c not in company_names})
        elif e.kind == RATINGS and wanted_set.intersection(e.qids):
            rated, conflicts = parse_ratings(wd.parse_sparql_json(e.path.read_bytes()))
            for q in e.qids:  # a film the answer has no rows for has no rating on Wikidata
                film_ratings[q] = rated.get(q)
                if q in conflicts:
                    rating_conflicts[q] = conflicts[q]
                else:
                    rating_conflicts.pop(q, None)
        elif e.kind == FRANCHISES and wanted_set.intersection(e.qids):
            in_series, names_here, lists_here = parse_franchises(wd.parse_sparql_json(e.path.read_bytes()))
            for q in e.qids:  # a film the answer has no rows for is in no series
                film_franchises[q] = in_series.get(q, [])
            franchise_names.update({i: n for i, n in names_here.items() if n is not None or i not in franchise_names})
            list_items |= lists_here
        elif e.kind == WIKIPEDIA:
            doc = load_wikipedia(e.path)
            redirects.update(doc["redirects"])
            pages.update(doc["pages"])
    if not claims and stats["stopped"] == "fetching disabled":
        raise FetchDisabledError("Wikidata credits are not cached in data/raw/ (they are fetched in CI)")

    current = set.intersection(*(_covered(entries, k, stamp) for k in (CLAIMS, PEOPLE, COMPANIES, RATINGS,
                                                                       FRANCHISES)))
    pending = _wikipedia_pending(wanted, month_articles(entries, stamp), _covered(entries, WIKIPEDIA, stamp))
    complete = wanted_set <= current and not pending
    pruned = prune(entries, stamp) if complete else 0

    names = {q: p.get("name") for q, p in people.items()}
    rows: list[dict] = []
    no_data, missing_items, stale, voice_films = [], [], 0, 0
    wiki = {"films_with_article": 0, "films_with_starring": 0, "starring_names": 0, "starring_unmatched": 0,
            "starring_unmatched_examples": []}
    for f in films:
        got = claims.get(f.qid)
        if got is None:
            no_data.append(f)
            continue
        month, rec = got
        stale += month != stamp
        if rec.get("missing"):
            missing_items.append(f)
            continue
        voice_films += len(_usable(rec.get("P725", []))) > len(_usable(rec.get("P161", [])))
        starring = starring_names(_starring_field(rec.get(SITE), pages, redirects))
        wiki["films_with_article"] += bool(rec.get(SITE))
        wiki["films_with_starring"] += bool(starring)
        wiki["starring_names"] += len(starring)
        unmatched: list[str] = []
        rows.extend(film_credits(f.title_id, rec, starring, names, unmatched))
        wiki["starring_unmatched"] += len(unmatched)
        room = 30 - len(wiki["starring_unmatched_examples"])
        wiki["starring_unmatched_examples"] += [f"{f.title}: {n}" for n in unmatched[:max(room, 0)]]
    credits = (pl.DataFrame(rows, schema=CREDITS_SCHEMA)
               .sort("title_id", "role", "billing", "person_id", nulls_last=True))
    person_ids = sorted(set(credits["person_id"].to_list()))
    people_df = pl.DataFrame([people.get(p) or {"person_id": p, "imdb_id": None, "name": None} for p in person_ids],
                             schema=PEOPLE_SCHEMA)
    report = _report(films, credits, people_df, stamp, today, stats, complete, stale, no_data, missing_items,
                     voice_films, pruned, fetcher)
    report["wikipedia"] = {**wiki, "films_pending": len(pending), "films_billed_from_starring": int(
        credits.filter(pl.col("billing_source") == BILLED_BY[0])["title_id"].n_unique())}
    companies_df, title_companies = _companies(films, film_companies, company_names)
    covered = _covered(entries, COMPANIES, stamp)
    report["companies"] = {
        "films_asked": sum(f.qid in film_companies for f in films),
        "films_asked_this_month": sum(f.qid in covered for f in films),
        "films_with_company": int(title_companies["title_id"].n_unique()),
        "links": title_companies.height,
        "companies": companies_df.height,
        "companies_without_name": int(companies_df["name"].is_null().sum()),
        "companies_without_name_examples": companies_df.filter(pl.col("name").is_null())["company_id"].head(20).to_list(),
    }
    ratings = {f.title_id: r for f in films if (r := film_ratings.get(f.qid))}
    report["ratings"] = {
        "films_asked": sum(f.qid in film_ratings for f in films),
        "films_asked_this_month": sum(f.qid in _covered(entries, RATINGS, stamp) for f in films),
        "films_rated": len(ratings),
        "by_rating": {code: sum(r == code for r in ratings.values()) for code in dict.fromkeys(MPA_RATINGS.values())},
        "films_disagreeing": sum(f.qid in rating_conflicts for f in films),
        "films_disagreeing_examples": [{**_titles_line(f), "ratings": rating_conflicts[f.qid]}
                                       for f in films if f.qid in rating_conflicts][:20],
    }
    franchises_df, title_franchises, grouping = franchise_groups(
        films, film_franchises, franchise_names, list_items, exclusions or {})
    report["franchises"] = {
        "films_asked": sum(f.qid in film_franchises for f in films),
        "films_asked_this_month": sum(f.qid in _covered(entries, FRANCHISES, stamp) for f in films),
        "films_in_a_franchise": int(title_franchises["title_id"].n_unique()),
        "links": title_franchises.height,
        "franchises": franchises_df.height,
        "franchises_without_name": int(franchises_df["name"].is_null().sum()),
        "franchises_without_name_examples": franchises_df.filter(pl.col("name").is_null())["franchise_id"].head(20).to_list(),
        **grouping,
    }
    return Credits(people_df, credits, companies_df, title_companies, ratings, report, franchises_df, title_franchises)


def fill_ratings(titles: pl.DataFrame, ratings: dict[str, str]) -> tuple[pl.DataFrame, dict]:
    """Wikidata's MPA ratings into the titles the weekend charts' data gave none (``mpaa`` empty,
    "Unknown" or "Not Yet Rated"), with ``mpaa_source`` saying where each title's rating is from.
    A rating filled before is filled afresh from ``ratings`` (the "Unknown" it replaced isn't kept)."""
    if "mpaa_source" not in titles.columns:
        titles = titles.with_columns(pl.when(pl.col("mpaa").is_not_null()).then(pl.lit(FROM_CHARTS))
                                     .otherwise(None).alias("mpaa_source"))
    charted = (pl.when(pl.col("mpaa_source") == FROM_WIKIDATA).then(None).otherwise(pl.col("mpaa")))
    source = pl.when(pl.col("mpaa_source") == FROM_WIKIDATA).then(None).otherwise(pl.col("mpaa_source"))
    wiki = pl.col("title_id").replace_strict(ratings, default=None, return_dtype=pl.String)
    gap = charted.is_null() | charted.is_in(NO_RATING)
    out = titles.with_columns(
        pl.when(gap & wiki.is_not_null()).then(wiki).otherwise(charted).alias("mpaa"),
        pl.when(gap & wiki.is_not_null()).then(pl.lit(FROM_WIKIDATA)).otherwise(source).alias("mpaa_source"),
        charted.alias("_charted"), wiki.alias("_wiki"))
    differ = out.filter(pl.col("_charted").is_not_null() & ~pl.col("_charted").is_in(NO_RATING)
                        & pl.col("_wiki").is_not_null() & (pl.col("_charted") != pl.col("_wiki")))
    report = {
        "titles_filled": int((out["mpaa_source"] == FROM_WIKIDATA).sum()),
        "titles_still_without": int((out["mpaa"].is_null() | out["mpaa"].is_in(NO_RATING)).sum()),
        "charts_and_wikidata_differ": differ.height,
        "differ_examples": [{"title_id": r["title_id"], "title": r["title"], "charts": r["_charted"],
                             "wikidata": r["_wiki"]} for r in differ.head(20).to_dicts()],
    }
    return out.drop("_charted", "_wiki"), report


def _companies(films: list[Film], film_companies: dict[str, list[str]], names: dict[str, str | None]
               ) -> tuple[pl.DataFrame, pl.DataFrame]:
    """companies.parquet (every company credited on a film here) and title_companies.parquet."""
    links = [{"title_id": f.title_id, "company_id": c} for f in films for c in film_companies.get(f.qid, [])]
    title_companies = (pl.DataFrame(links, schema=TITLE_COMPANIES_SCHEMA).unique()
                       .sort("title_id", "company_id"))
    ids = sorted(set(title_companies["company_id"].to_list()))
    companies = pl.DataFrame([{"company_id": c, "name": names.get(c)} for c in ids], schema=COMPANIES_SCHEMA)
    return companies, title_companies


def franchise_groups(films: list[Film], film_franchises: dict[str, list[str]], names: dict[str, str | None],
                     lists: set[str], exclusions: dict[str, str]) -> tuple[pl.DataFrame, pl.DataFrame, dict]:
    """franchises.parquet and title_franchises.parquet from each film's series and franchises (every
    level up, so Avengers: Endgame counts for the Avengers and for the Marvel Cinematic Universe):

    1. Wikimedia lists and the items in data/manual/franchise_exclusions.csv (a studio's catalogue,
       the MCU's phases) aren't franchises. The films still count for whatever is above them.
    2. A franchise needs MIN_FRANCHISE_FILMS films here.
    3. Of two items with the same name, one whose films are all in the other's is the same franchise
       (the Star Wars film series and the Star Wars franchise): it's folded into the bigger one.
    4. Items with exactly the same films are one franchise (Batman in film and Batman), named and
       identified by the one with the shortest name, then the lowest QID.

    Also returns the report's counts and examples of each rule."""
    members: dict[str, set[str]] = {}
    for f in films:
        for item in film_franchises.get(f.qid, []):
            members.setdefault(item, set()).add(f.title_id)
    dropped_lists = sorted(i for i in members if i in lists)
    excluded = sorted(i for i in members if i in exclusions)
    kept = {i: t for i, t in members.items()
            if i not in lists and i not in exclusions and len(t) >= MIN_FRANCHISE_FILMS}

    def qnum(i: str) -> int:
        return int(i[1:])

    # 3: same name, films all in a bigger namesake's.
    into: dict[str, str] = {}
    by_name: dict[str, list[str]] = {}
    for i in kept:
        if names.get(i):
            by_name.setdefault(str(names[i]).casefold(), []).append(i)
    for same in by_name.values():
        same.sort(key=lambda i: (-len(kept[i]), qnum(i)))
        for k, small in enumerate(same):
            host = next((big for big in same[:k] if big not in into and kept[small] <= kept[big]), None)
            if host is not None:
                into[small] = host
    # 4: the same films.
    by_films: dict[frozenset[str], list[str]] = {}
    for i in kept:
        if i not in into:
            by_films.setdefault(frozenset(kept[i]), []).append(i)
    rows, links = [], []
    for titles, items in by_films.items():
        items.sort(key=lambda i: (names.get(i) is None, len(names.get(i) or ""), qnum(i)))
        head, rest = items[0], items[1:]
        for i in rest:
            into[i] = head
        also = sorted([i for i, h in into.items() if h == head or h in rest], key=qnum)
        rows.append({"franchise_id": head, "name": names.get(head), "also": " ".join(also) or None})
        links += [{"title_id": t, "franchise_id": head} for t in titles]
    franchises = pl.DataFrame(rows, schema=FRANCHISES_SCHEMA).sort("franchise_id")
    title_franchises = pl.DataFrame(links, schema=TITLE_FRANCHISES_SCHEMA).unique().sort("title_id", "franchise_id")
    label = lambda i: f"{names.get(i) or i} ({i})"  # noqa: E731
    report = {
        "lists_dropped": len(dropped_lists),
        "lists_dropped_examples": [label(i) for i in dropped_lists[:20]],
        "excluded": len(excluded),
        "exclusions_not_found": sorted(set(exclusions) - set(members), key=qnum),
        "too_few_films": sum(1 for i, t in members.items()
                             if i not in lists and i not in exclusions and len(t) < MIN_FRANCHISE_FILMS),
        "folded": len(into),
        "folded_examples": [f"{label(i)} into {label(h)}" for i, h in sorted(into.items(), key=lambda x: qnum(x[0]))][:30],
    }
    return franchises, title_franchises, report


def _starring_field(title: str | None, pages: dict[str, str | None], redirects: dict[str, str]) -> str | None:
    """The cached Starring field of an article, following the answer's title normalization and redirects."""
    for _ in range(5):
        if not title or title in pages:
            break
        title = redirects.get(title)
    return pages.get(title) if title else None


def _titles_line(f: Film) -> dict:
    return {"title_id": f.title_id, "title": f.title, "gross": f.gross}


def _report(films, credits, people, stamp, today, stats, complete, stale, no_data, missing_items, voice_films,
            pruned, fetcher) -> dict:
    per_title = credits.group_by("title_id").agg(
        (pl.col("role") == DIRECTOR).sum().alias("directors"), (pl.col("role") == ACTOR).sum().alias("actors"))
    directors = set(per_title.filter(pl.col("directors") > 0)["title_id"].to_list())
    full_cast = set(per_title.filter(pl.col("actors") >= TOP_BILLED)["title_id"].to_list())
    fetched = {f.title_id for f in films} - {f.title_id for f in no_data}
    top = films[:TOP_TITLES]
    n = len(films) or 1
    return {
        "as_of": today.isoformat(),
        "month": stamp,
        "month_complete": complete,
        "fetch": stats,
        "network_requests": fetcher.network_requests,
        "films": len(films),
        "films_with_statements": len(fetched),
        "films_from_older_month": stale,
        "films_without_statements": len(no_data),
        "films_without_statements_examples": [_titles_line(f) for f in no_data[:20]],
        "items_missing_on_wikidata": [_titles_line(f) for f in missing_items[:50]],
        "voice_cast_films": voice_films,
        "credits": credits.height,
        "director_credits": int((credits["role"] == DIRECTOR).sum()),
        "actor_credits": int((credits["role"] == ACTOR).sum()),
        "billing_source": {k: int((credits["billing_source"] == k).sum()) for k in BILLED_BY},
        "people": people.height,
        "people_with_imdb_id": int(people["imdb_id"].is_not_null().sum()),
        "people_without_name": int(people["name"].is_null().sum()),
        "people_without_name_examples": people.filter(pl.col("name").is_null())["person_id"].head(20).to_list(),
        "top_billed": TOP_BILLED,
        "films_with_director": len(directors),
        "films_with_director_share": len(directors) / n,
        "films_with_top_billed_cast": len(full_cast),
        "films_with_top_billed_cast_share": len(full_cast) / n,
        "top_titles": TOP_TITLES,
        "top_without_director": [_titles_line(f) for f in top if f.title_id in fetched and f.title_id not in directors],
        "top_without_statements": len([f for f in top if f.title_id not in fetched]),
        "pruned_cache_entries": pruned,
    }


def matched_films(site_dir: Path) -> list[Film]:
    """Titles with a Wikidata item, biggest total gross first (every release's latest total, plus
    any pre-1982 baseline)."""
    titles = pl.read_parquet(site_dir / "titles.parquet")
    gross = (pl.read_parquet(site_dir / "snapshots.parquet", columns=["release_id", "total_gross"])
             .group_by("release_id").agg(pl.col("total_gross").max())
             .join(pl.read_parquet(site_dir / "releases.parquet", columns=["release_id", "title_id"]), on="release_id")
             .group_by("title_id").agg(pl.col("total_gross").sum().alias("gross")))
    rows = (titles.join(gross, on="title_id", how="left")
            .with_columns((pl.col("gross").fill_null(0) + pl.col("pre1982_baseline_gross").fill_null(0)).alias("gross"))
            .filter(pl.col("wikidata_qid").is_not_null())
            .sort(["gross", "title_id"], descending=[True, False]))
    return [Film(r["title_id"], r["wikidata_qid"], r["title"], int(r["gross"] or 0)) for r in rows.to_dicts()]


def _env_minutes() -> float:
    try:
        return float(os.environ.get(ENV_MINUTES, DEFAULT_MINUTES))
    except ValueError:
        return DEFAULT_MINUTES


def exclusions_from_manual() -> dict[str, str]:
    """data/manual/franchise_exclusions.csv: franchise item -> why it isn't a franchise."""
    from ..manual import load_manual
    return {str(r["franchise_id"]): str(r["reason"]) for r in load_manual("franchise_exclusions.csv")}


def run(fetcher: Fetcher | None = None, today: date | None = None, deadline: float | None = None) -> list[Path]:
    """Build step, after matching: write people.parquet, credits.parquet, companies.parquet,
    title_companies.parquet, franchises.parquet and title_franchises.parquet, and fill Wikidata's
    ratings into titles.parquet. ``deadline``
    (time.monotonic()) caps this step's own budget, so the whole build fits its job."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    site_dir, build_dir = paths.site_data(), paths.data_build()
    films = matched_films(site_dir)
    if not films:
        print("  credits: no titles are matched to Wikidata items, so there are no credits to build")
        return []
    own = time.monotonic() + _env_minutes() * 60
    result = ingest(fetcher, films, today, min(own, deadline) if deadline is not None else own,
                    exclusions=exclusions_from_manual())
    out = [site_dir / "people.parquet", site_dir / "credits.parquet", site_dir / "companies.parquet",
           site_dir / "title_companies.parquet", site_dir / "franchises.parquet",
           site_dir / "title_franchises.parquet"]
    result.people.write_parquet(out[0])
    result.credits.write_parquet(out[1])
    result.companies.write_parquet(out[2])
    result.title_companies.write_parquet(out[3])
    result.franchises.write_parquet(out[4])
    result.title_franchises.write_parquet(out[5])
    titles = pl.read_parquet(site_dir / "titles.parquet")
    if "mpaa" in titles.columns:
        filled, result.report["ratings"]["titles"] = fill_ratings(titles, result.ratings)
        filled.write_parquet(site_dir / "titles.parquet")
        out.append(site_dir / "titles.parquet")
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "credits_report.json").write_text(json.dumps(result.report, indent=2) + "\n", encoding="utf-8")
    r = result.report
    print(f"  credits: month {r['month']}{'' if r['month_complete'] else ' (incomplete)'}: statements for "
          f"{r['films_with_statements']} of {r['films']} films ({r['films_from_older_month']} from an older month); "
          f"{r['credits']} credits, {r['people']} people; {r['films_with_director_share']:.1%} of films have a "
          f"director, {r['films_with_top_billed_cast_share']:.1%} at least {TOP_BILLED} cast; "
          f"{len(r['top_without_director'])} of the top {TOP_TITLES} have no director; "
          f"billed from a Wikipedia Starring list: {r['wikipedia']['films_billed_from_starring']} films "
          f"({r['wikipedia']['starring_unmatched']} of {r['wikipedia']['starring_names']} names matched no cast "
          f"member; {r['wikipedia']['films_pending']} films' lists not fetched this month); "
          f"production companies for {r['companies']['films_with_company']} films "
          f"({r['companies']['companies']} companies, {r['companies']['films_asked_this_month']} films asked "
          f"this month); {r['franchises']['franchises']} franchises over {r['franchises']['films_in_a_franchise']} "
          f"films ({r['franchises']['films_asked_this_month']} films asked this month); "
          f"MPA ratings for {r['ratings']['films_rated']} films"
          + (f", {r['ratings']['titles']['titles_filled']} filling a title's missing rating"
             if "titles" in r["ratings"] else "")
          + f"; {r['network_requests']} requests; fetch {r['fetch']}")
    return out
