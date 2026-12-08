from __future__ import annotations

import json
import re
import time
from datetime import date
from urllib.parse import parse_qs, urlsplit

import httpx
import polars as pl
import pytest

from boffo_etl import paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.sources import credits as cr
from boffo_etl.sources import wikidata as wd

NOV, DEC = date(2026, 11, 21), date(2026, 12, 7)
E = "http://www.wikidata.org/entity/"
LATER = float("inf")


def claim(prop, qid=None, *, rank="normal", ordinal=None, snaktype="value"):
    c = {"mainsnak": {"snaktype": snaktype, "property": prop}, "type": "statement", "rank": rank,
         "references": [{"snaks": {"P143": [{"snaktype": "value", "property": "P143"}]}}]}
    if snaktype == "value":
        c["mainsnak"]["datavalue"] = {"type": "wikibase-entityid",
                                      "value": {"entity-type": "item", "numeric-id": int(qid[1:]), "id": qid}}
    if ordinal is not None:
        c["qualifiers"] = {"P1545": [{"snaktype": "value", "property": "P1545",
                                      "datavalue": {"type": "string", "value": ordinal}}]}
    return c


def entity(qid, directors=(), cast=(), voices=()):
    claims = {"P31": [claim("P31", "Q11424")], "P345": [{"mainsnak": {"snaktype": "value", "property": "P345",
                                                                   "datavalue": {"type": "string", "value": "tt1"}}}]}
    for prop, items in (("P57", directors), ("P161", cast), ("P725", voices)):
        if items:
            claims[prop] = [i if isinstance(i, dict) else claim(prop, i) for i in items]
    return {"type": "item", "id": qid, "claims": claims}


def infobox(starring: str) -> str:
    """An article's lead section, with its infobox's Starring field."""
    return ("{{Short description|film}}\n{{Infobox film\n| name = X\n| director = [[Someone]]\n"
            f"| starring = {starring}\n| music = [[Someone Else]]\n}}}}\n'''''X''''' is a film.<ref>A.</ref>")


class FakeWikidata:
    """The Wikidata API (wbgetentities), QLever's people, companies and ratings queries and the
    Wikipedia API, in memory."""

    def __init__(self) -> None:
        self.entities: dict[str, dict] = {}
        self.persons: dict[str, dict] = {}  # person -> {"en": ..., "mul": ..., "nm": ...}
        self.articles: dict[str, str] = {}  # film -> its English Wikipedia article
        self.leads: dict[str, str] = {}  # article -> its lead section's wikitext
        self.moved: dict[str, str] = {}  # article -> the article it redirects to
        self.produced: dict[str, list[tuple[str, str]]] = {}  # film -> its P272 statements: (company, rank)
        self.companies: dict[str, dict] = {}  # company -> {"en": ..., "mul": ...}
        self.rated: dict[str, list[tuple[str, str]]] = {}  # film -> its P1657 statements: (rating item, rank)
        self.requests: list[tuple[str, tuple[str, ...]]] = []
        self.down: set[str] = set()

    def film(self, qid, article=None, starring=None, **kw) -> None:
        self.entities[qid] = entity(qid, **kw)
        if article:
            self.articles[qid] = article
            self.leads[self.moved.get(article, article)] = infobox(starring) if starring is not None else "A film."

    def person(self, qid, en=None, *, mul=None, nm=None) -> None:
        self.persons[qid] = {"en": en, "mul": mul, "nm": nm}

    def company(self, qid, en=None, *, mul=None) -> None:
        self.companies[qid] = {"en": en, "mul": mul}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        host, query = urlsplit(url).hostname, parse_qs(urlsplit(url).query)
        if host in self.down:
            return httpx.Response(503, text="down")
        if host == "www.wikidata.org":
            ids = query["ids"][0].split("|")
            self.requests.append(("claims", tuple(ids)))
            ents = {i: dict(self.entities.get(i, {"id": i, "missing": ""})) for i in ids}
            if "sitelinks" in query["props"][0].split("|"):  # sitefilter=enwiki: only that sitelink, if any
                for i, e in ents.items():
                    if "missing" not in e:
                        e["sitelinks"] = {"enwiki": {"site": "enwiki", "title": self.articles[i], "badges": []}} \
                            if i in self.articles else {}
            return httpx.Response(200, json={"entities": ents, "success": 1, "requestid": query["requestid"][0]})
        if host == "en.wikipedia.org":
            titles = query["titles"][0].split("|")
            self.requests.append(("wikipedia", tuple(titles)))
            pages, redirects = [], []
            for t in titles:
                final = self.moved.get(t, t)
                if final != t:
                    redirects.append({"from": t, "to": final})
                pages.append({"pageid": 1, "ns": 0, "title": final, "revisions": [
                    {"slots": {"main": {"contentmodel": "wikitext", "content": self.leads[final]}}}]}
                    if final in self.leads else {"ns": 0, "title": final, "missing": True})
            q = {"pages": pages, **({"redirects": redirects} if redirects else {})}
            return httpx.Response(200, json={"batchcomplete": True, "requestid": query["requestid"][0], "query": q})
        assert host == "qlever.dev"
        text = query["query"][0]
        films = re.findall(r"wd:(Q\d+)", cr.VALUES_RE.search(text)[1])
        if "(companies " in text.splitlines()[0]:
            return self._companies(films)
        if "(ratings " in text.splitlines()[0]:
            return self._ratings(films)
        self.requests.append(("people", tuple(films)))
        credited = {c["mainsnak"]["datavalue"]["value"]["id"] for f in films for p in cr.PROPS
                    for c in self.entities.get(f, {}).get("claims", {}).get(p, [])
                    if c["mainsnak"]["snaktype"] == "value"}
        rows = []
        for qid in sorted(credited & set(self.persons)):
            p = self.persons[qid]
            row = {"person": {"type": "uri", "value": E + qid},
                   "imdbs": {"type": "literal", "value": p["nm"] or ""}}
            if p["en"]:
                row["labelEn"] = {"type": "literal", "value": p["en"]}
            if p["mul"]:
                row["labelMul"] = {"type": "literal", "value": p["mul"]}
            rows.append(row)
        return httpx.Response(200, json={"head": {"vars": ["person"]}, "results": {"bindings": rows}},
                              headers={"content-type": "application/sparql-results+json"})

    def _companies(self, films: list[str]) -> httpx.Response:
        self.requests.append(("companies", tuple(films)))
        rows = []
        for f in films:
            for qid, rank in self.produced.get(f, []):
                if rank == "deprecated":
                    continue
                c = self.companies.get(qid, {})
                row = {"film": {"type": "uri", "value": E + f}, "company": {"type": "uri", "value": E + qid}}
                if c.get("en"):
                    row["labelEn"] = {"type": "literal", "value": c["en"]}
                if c.get("mul"):
                    row["labelMul"] = {"type": "literal", "value": c["mul"]}
                rows.append(row)
        return httpx.Response(200, json={"head": {"vars": ["film", "company"]}, "results": {"bindings": rows}},
                              headers={"content-type": "application/sparql-results+json"})

    def _ratings(self, films: list[str]) -> httpx.Response:
        self.requests.append(("ratings", tuple(films)))
        rows = [{"film": {"type": "uri", "value": E + f}, "rating": {"type": "uri", "value": E + qid},
                 "rank": {"type": "uri", "value": f"http://wikiba.se/ontology#{rank.title()}Rank"}}
                for f in films for qid, rank in self.rated.get(f, []) if rank != "deprecated"]
        return httpx.Response(200, json={"head": {"vars": ["film", "rating", "rank"]}, "results": {"bindings": rows}},
                              headers={"content-type": "application/sparql-results+json"})

    def fetcher(self) -> Fetcher:
        return Fetcher(httpx.Client(transport=httpx.MockTransport(self)), min_interval=0, sleep=lambda s: None)


@pytest.fixture
def fake(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    monkeypatch.setattr(cr, "CLAIMS_BATCH", 2)
    monkeypatch.setattr(cr, "PEOPLE_BATCH", 3)
    monkeypatch.setattr(cr, "COMPANIES_BATCH", 3)
    monkeypatch.setattr(cr, "RATINGS_BATCH", 3)
    monkeypatch.setattr(cr, "WIKIPEDIA_BATCH", 2)
    f = FakeWikidata()
    # Jaws: one director, cast in statement order; its sitelink is an old title that redirects.
    f.moved["Jaws (1975 film)"] = "Jaws (film)"
    f.film("Q189505", directors=["Q8877"], cast=["Q216569", "Q313727", "Q181799"], article="Jaws (1975 film)",
           starring="[[Roy Scheider]]<br />[[Robert Shaw (actor)|Robert Shaw]]<br />[[Richard Dreyfuss]]")
    # Toy Story: the cast is all voice actors (P725), with one stray P161 of unknown value. (No
    # article here, so its billing stays in statement order.)
    f.film("Q171048", directors=["Q269214"], cast=[claim("P161", snaktype="somevalue")],
           voices=["Q2263", "Q208408", "Q269890", "Q311068", "Q276181"])
    # Force Awakens: P1545 ordinals on the first three statements put them in their own order; the
    # Starring list names them and Adam Driver, and Daisy Ridley, who isn't in the cast here.
    f.film("Q6074", directors=["Q188137"],
           cast=[claim("P161", "Q108941", ordinal="3"), claim("P161", "Q81328", ordinal="1"),
                 claim("P161", "Q210447", ordinal="2"), "Q4678990",
                 claim("P161", "Q9999", rank="deprecated"), "Q4678990"],
           article="Star Wars: The Force Awakens",
           starring="{{Plainlist|\n* [[Harrison Ford]]\n* [[Mark Hamill]]\n* [[Carrie Fisher]]\n* [[Adam Driver]]\n"
                    "* [[Daisy Ridley]]\n}}")
    # Forrest Gump: an article without a film infobox (so no Starring list).
    f.film("Q134773", directors=["Q187364"], cast=["Q2263", "Q180272"], article="Forrest Gump", starring=None)
    for qid, name, nm in (("Q8877", "Steven Spielberg", "nm0000229"), ("Q2263", "Tom Hanks", "nm0000158"),
                          ("Q216569", "Roy Scheider", None), ("Q313727", "Robert Shaw", None),
                          ("Q181799", "Richard Dreyfuss", None), ("Q269214", "John Lasseter", "nm0005124"),
                          ("Q208408", "Tim Allen", None), ("Q269890", "Don Rickles", None),
                          ("Q311068", "Jim Varney", None), ("Q276181", "Wallace Shawn", None),
                          ("Q188137", "J. J. Abrams", None), ("Q108941", "Carrie Fisher", None),
                          ("Q81328", "Harrison Ford", None), ("Q210447", "Mark Hamill", None),
                          ("Q4678990", "Adam Driver", None), ("Q187364", "Robert Zemeckis", None),
                          ("Q180272", "Robin Wright", None)):
        f.person(qid, name, nm=nm)
    # Production companies (P272): Force Awakens has a deprecated one, Forrest Gump none here, and
    # Toy Story's second has only a mul label.
    f.produced = {"Q6074": [("Q242446", "normal"), ("Q4840735", "normal"), ("Q7777", "deprecated")],
                  "Q189505": [("Q168383", "preferred")],
                  "Q171048": [("Q127552", "normal"), ("Q191224", "normal")]}
    for qid, en, mul in (("Q242446", "Lucasfilm", None), ("Q4840735", "Bad Robot", None),
                         ("Q7777", "Deprecated Films", None), ("Q168383", "Universal Pictures", None),
                         ("Q127552", "Pixar", None), ("Q191224", None, "Walt Disney Pictures")):
        f.company(qid, en, mul=mul)
    # MPA ratings (P1657): Force Awakens has a deprecated R, Forrest Gump a preferred PG-13 over a
    # normal R, Jaws a value that isn't an MPA rating, and Toy Story two that disagree.
    PG, PG13, R, G = "Q18665334", "Q18665339", "Q18665344", "Q18665330"
    f.rated = {"Q6074": [(PG13, "normal"), (R, "deprecated")], "Q134773": [(R, "normal"), (PG13, "preferred")],
               "Q189505": [(PG, "normal"), ("Q43229", "normal")], "Q171048": [(G, "normal"), (PG, "normal")]}
    return f


FILMS = [cr.Film("tt2488496", "Q6074", "Star Wars: The Force Awakens", 936_662_225),
         cr.Film("tt0109830", "Q134773", "Forrest Gump", 330_252_182),
         cr.Film("tt0073195", "Q189505", "Jaws", 260_000_000),
         cr.Film("tt0114709", "Q171048", "Toy Story", 191_796_233)]


def _credits(result, title_id, role="actor"):
    return result.credits.filter((pl.col("title_id") == title_id) & (pl.col("role") == role)) \
        .sort("billing", nulls_last=True).select("person_id", "billing", "billing_source").rows()


# --- requests and answers ----------------------------------------------------------

def test_requests_carry_the_month_and_their_films():
    url = cr.claims_url(["Q189505", "Q171048"], "2026-11")
    assert url.startswith("https://www.wikidata.org/w/api.php?action=wbgetentities&format=json"
                          "&props=claims%7Csitelinks&sitefilter=enwiki&ids=")
    assert cr.parse_request(url) == ("claims", "2026-11", ("Q189505", "Q171048"))
    # Claims cached before the article title was asked for are legacy.
    legacy = url.replace("props=claims%7Csitelinks&sitefilter=enwiki", "props=claims")
    assert cr.parse_request(legacy) == ("claims-legacy", "2026-11", ("Q189505", "Q171048"))
    wiki = cr.wikipedia_url(["Jaws (film)", "Toy Story"], "2026-11")
    assert wiki.startswith("https://en.wikipedia.org/w/api.php?action=query&format=json&formatversion=2"
                           "&prop=revisions&rvprop=content&rvslots=main&rvsection=0&redirects=1&titles=Jaws+%28film%29%7C")
    assert cr.parse_request(wiki) == ("wikipedia", "2026-11", ("Jaws (film)", "Toy Story"))
    with pytest.raises(ValueError):
        cr.wikipedia_url(["A|B"], "2026-11")
    people = cr.people_url(["Q189505", "Q171048"], "2026-11")
    q = parse_qs(urlsplit(people).query)["query"][0]
    assert q.startswith("# BoxOfficeBozo Wikidata credits 2026-11 (people Q189505+1)\nPREFIX wd:")
    assert "VALUES ?film { wd:Q189505 wd:Q171048 }" in q
    assert cr.parse_request(people) == ("people", "2026-11", ("Q189505", "Q171048"))
    companies = cr.companies_url(["Q189505", "Q171048"], "2026-11")
    q = parse_qs(urlsplit(companies).query)["query"][0]
    assert q.startswith("# BoxOfficeBozo Wikidata credits 2026-11 (companies Q189505+1)\nPREFIX wd:")
    assert "?film p:P272 ?st . ?st ps:P272 ?company" in q and "VALUES ?film { wd:Q189505 wd:Q171048 }" in q
    assert cr.parse_request(companies) == ("companies", "2026-11", ("Q189505", "Q171048"))
    assert cr.claims_url(["Q1"], "2026-12") != cr.claims_url(["Q1"], "2026-11")
    assert cr.parse_request(wd.snapshot_pages("2026-11")[0].url) is None  # M3's own queries aren't ours
    with pytest.raises(ValueError):
        cr.claims_url(["tt0073195"], "2026-11")


def test_reduce_keeps_the_credit_statements_in_order():
    raw = {"entities": {
        "Q6074": entity("Q6074", directors=["Q188137"],
                        cast=[claim("P161", "Q108941", ordinal="3"), claim("P161", snaktype="somevalue"),
                              claim("P161", "Q9999", rank="deprecated")]),
        "Q1": {"id": "Q1", "missing": ""},
        "Q500": {**entity("Q501", directors=["Q8877"]), "redirects": {"from": "Q500", "to": "Q501"}, "sitelinks": {}},
    }, "success": 1}
    raw["entities"]["Q6074"]["sitelinks"] = {"enwiki": {"site": "enwiki", "title": "Star Wars: The Force Awakens"}}
    body = json.dumps(raw).encode()
    cr.validate_claims(body)
    reduced = json.loads(cr.reduce_claims(body))["entities"]
    assert reduced["Q6074"] == {"id": "Q6074", "P57": [["Q188137", "normal", None]],
                                "P161": [["Q108941", "normal", "3"], [None, "normal", None], ["Q9999", "deprecated", None]],
                                "P725": [], "enwiki": "Star Wars: The Force Awakens"}
    assert reduced["Q1"]["missing"] is True and "enwiki" not in reduced["Q1"]
    assert reduced["Q500"]["id"] == "Q501" and reduced["Q500"]["P57"] == [["Q8877", "normal", None]]
    assert reduced["Q500"]["enwiki"] is None  # asked for, and it has no article
    assert len(cr.reduce_claims(body)) < len(body) / 2


@pytest.mark.parametrize("body", [b"<html>busy</html>", b'{"error": {"code": "maxlag"}}', b'{"success": 1}'])
def test_unusable_api_answers_are_refused(body):
    with pytest.raises(ValueError):
        cr.validate_claims(body)


def test_billing_rules():
    rec = {"P57": [["Q1", "normal", None], ["Q1", "normal", None], [None, "normal", None]],
           "P161": [["Q10", "normal", None], ["Q11", "normal", "2"], ["Q12", "deprecated", "1"], ["Q13", "normal", "x"],
                    ["Q14", "preferred", "1"]],
           "P725": [["Q20", "normal", None]]}
    rows = cr.film_credits("tt1", rec)
    assert [(r["person_id"], r["role"], r["billing"], r["billing_source"]) for r in rows] == [
        ("Q1", "director", None, None),
        ("Q14", "actor", 1, "p1545"), ("Q11", "actor", 2, "p1545"),
        ("Q10", "actor", 3, "statement_order"), ("Q13", "actor", 4, "statement_order"),
        ("Q20", "actor", 5, "statement_order")]
    # The longer of the cast and voice lists leads: an animated film's voices, then its live action.
    voiced = cr.film_credits("tt2", {"P161": [["Q30", "normal", None]],
                                     "P725": [["Q31", "normal", None], ["Q30", "normal", None], ["Q32", "normal", None]]})
    assert [(r["person_id"], r["billing"]) for r in voiced] == [("Q31", 1), ("Q30", 2), ("Q32", 3)]


# --- Wikipedia's Starring lists ------------------------------------------------------

# Psycho's lead section (Wikipedia, Dec 2026), abridged: its infobox bills the cast as the poster did.
PSYCHO = """{{Short description|1960 film by Alfred Hitchcock}}
{{Infobox film
| name = Psycho
| image = Psycho (1960).jpg
| director = [[Alfred Hitchcock]]
| starring = <!-- Credits per the poster only. -->{{Plainlist|
* [[Anthony Perkins]]
* [[Vera Miles]]
* [[John Gavin]]
* [[Martin Balsam]]
* [[John McIntire]]
* [[Janet Leigh]]{{efn|Billed last: "and Janet Leigh as Marion Crane".}}
}}
| music = [[Bernard Herrmann]]
| budget = $806,947<ref>{{cite book |title=Hitchcock |page=3}}</ref>
}}
'''''Psycho''''' is a 1960 American horror film."""


def test_the_starring_field_is_read_from_the_film_infobox():
    field = cr.infobox_field(PSYCHO, "starring")
    assert field.startswith("{{Plainlist|\n* [[Anthony Perkins]]") and "music" not in field
    assert cr.infobox_field(PSYCHO, "music") == "[[Bernard Herrmann]]"
    assert cr.infobox_field(PSYCHO, "budget") == "$806,947"  # without its reference
    assert cr.infobox_field(PSYCHO, "cinematography") is None
    assert cr.infobox_field("{{Infobox person\n| starring = [[A]]\n}}", "starring") is None
    assert cr.infobox_field("No infobox here.", "starring") is None
    assert cr.infobox_field("{{Infobox film|starring=|music=X}}", "starring") == ""


@pytest.mark.parametrize("field, names", [
    (cr.infobox_field(PSYCHO, "starring"), ["Anthony Perkins", "Vera Miles", "John Gavin", "Martin Balsam",
                                           "John McIntire", "Janet Leigh"]),
    ("{{ubl|[[Tom Hanks]]|[[Tim Allen]]|Niketa Calame}}", ["Tom Hanks", "Tim Allen", "Niketa Calame"]),
    ("[[Roy Scheider]]<br />[[Robert Shaw (actor)|Robert Shaw]]<br>[[Richard Dreyfuss]]",
     ["Roy Scheider", "Robert Shaw", "Richard Dreyfuss"]),
    ("[[Dee Wallace]], [[Peter Coyote]] and [[Henry Thomas]]", ["Dee Wallace", "Peter Coyote", "Henry Thomas"]),
    ("{{plainlist|\n* [[Matthew Broderick]] {{small|(voice)}}\n* {{nowrap|[[James Earl Jones]]}}\n"
     "* See [[#Cast|below]]\n* [[File:X.jpg]]\n* [[WP:MCUFILMCAST|order]]\n}}", ["Matthew Broderick", "James Earl Jones"]),
    ("", []),
    (None, []),
])
def test_starring_names_are_read_in_order(field, names):
    assert [shown for _, shown in cr.starring_names(field)] == names


def test_a_starring_link_keeps_its_article_title_and_shown_name():
    assert cr.starring_names("{{Plainlist|\n* [[Beyoncé|Beyoncé Knowles-Carter]]\n* [[Robert Shaw (actor)]]\n}}") == [
        ("Beyoncé", "Beyoncé Knowles-Carter"), ("Robert Shaw", "Robert Shaw")]


def test_names_match_without_accents_case_or_punctuation():
    names = {"Q1": "Zoë Saldaña", "Q2": "Robert Downey Jr.", "Q3": "Beyoncé", "Q4": "Sam Worthington",
             "Q5": "Sam Worthington", "Q6": None}
    starring = [("Sam Worthington", "Sam Worthington"), ("Zoe Saldana", "Zoe Saldana"),
                ("Robert Downey, Jr.", "Robert Downey, Jr."), ("Beyoncé", "Beyoncé Knowles-Carter"),
                ("Sigourney Weaver", "Sigourney Weaver"), ("Zoe Saldana", "Zoe Saldana")]
    # Of two actors with one name, the higher billed (earlier in ``actors``) is taken; a name in the
    # list twice counts once.
    assert cr.match_starring(starring, ["Q5", "Q4", "Q2", "Q1", "Q3", "Q6"], names) == (
        ["Q5", "Q1", "Q2", "Q3"], ["Sigourney Weaver"])


def test_the_starring_list_bills_first_then_ordinals_then_statement_order():
    # Psycho's cast as Wikidata orders its statements (Dec 2026), where the stars come after the
    # supporting cast. Abridged, with an ordinal on Jeanette Nolan's (it has none) to show the rules' order.
    gavin, balsam, mcintire, perkins, leigh, miles, nolan = "Q145627", "Q312107", "Q1277934", "Q193146", \
        "Q205314", "Q237864", "Q442980"
    rec = {"P57": [["Q7374", "normal", None]],
           "P161": [[gavin, "normal", None], [balsam, "normal", None], [nolan, "normal", "1"],
                    [perkins, "normal", None], [leigh, "normal", None], [miles, "normal", None]]}
    names = {gavin: "John Gavin", balsam: "Martin Balsam", mcintire: "John McIntire", perkins: "Anthony Perkins",
             leigh: "Janet Leigh", miles: "Vera Miles", nolan: "Jeanette Nolan"}
    unmatched: list[str] = []
    rows = cr.film_credits("tt0054215", rec, cr.starring_names(cr.infobox_field(PSYCHO, "starring")), names, unmatched)
    assert [(r["person_id"], r["billing"], r["billing_source"]) for r in rows if r["role"] == "actor"] == [
        (perkins, 1, "wikipedia"), (miles, 2, "wikipedia"), (gavin, 3, "wikipedia"), (balsam, 4, "wikipedia"),
        (leigh, 5, "wikipedia"), (nolan, 6, "p1545")]
    assert unmatched == ["John McIntire"]  # not in this cast
    # Without a list, the old rules stand.
    assert [r["person_id"] for r in cr.film_credits("tt0054215", rec) if r["role"] == "actor"] == [
        nolan, gavin, balsam, perkins, leigh, miles]


def test_reduce_keeps_each_pages_starring_field_and_the_redirects():
    raw = {"batchcomplete": True, "requestid": "BoxOfficeBozo-credits-2026-12", "query": {
        "normalized": [{"fromencoded": False, "from": "jaws (film)", "to": "Jaws (film)"}],
        "redirects": [{"from": "Jaws (1975 film)", "to": "Jaws (film)"}],
        "pages": [{"pageid": 1, "ns": 0, "title": "Psycho (1960 film)", "revisions": [
                      {"slots": {"main": {"contentmodel": "wikitext", "content": PSYCHO}}}]},
                  {"pageid": 2, "ns": 0, "title": "Jaws (film)", "revisions": [
                      {"slots": {"main": {"contentmodel": "wikitext", "content": "No infobox."}}}]},
                  {"ns": 0, "title": "Gone", "missing": True}]}}
    body = json.dumps(raw).encode()
    cr.validate_wikipedia(body)
    reduced = json.loads(cr.reduce_wikipedia(body))
    assert reduced == {"redirects": {"jaws (film)": "Jaws (film)", "Jaws (1975 film)": "Jaws (film)"},
                       "pages": {"Psycho (1960 film)": cr.infobox_field(PSYCHO, "starring"), "Jaws (film)": None,
                                 "Gone": None}}
    assert len(cr.reduce_wikipedia(body)) < len(body) / 2


@pytest.mark.parametrize("body", [
    b"<html>busy</html>", b'{"error": {"code": "ratelimited"}}', b'{"batchcomplete": true}',
    b'{"continue": {"rvcontinue": "1|2"}, "query": {"pages": []}}'])
def test_unusable_wikipedia_answers_are_refused(body):
    with pytest.raises(ValueError):
        cr.validate_wikipedia(body)


# --- the step --------------------------------------------------------------------

def test_fetches_biggest_films_first_and_builds_the_tables(fake):
    res = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    # Each batch's Starring lists right after its claims, which name the articles.
    assert fake.requests == [("claims", ("Q6074", "Q134773")), ("people", ("Q6074", "Q134773", "Q189505")),
                             ("companies", ("Q6074", "Q134773", "Q189505")),
                             ("ratings", ("Q6074", "Q134773", "Q189505")),
                             ("wikipedia", ("Star Wars: The Force Awakens", "Forrest Gump")),
                             ("claims", ("Q189505", "Q171048")), ("wikipedia", ("Jaws (1975 film)",)),
                             ("people", ("Q171048",)), ("companies", ("Q171048",)), ("ratings", ("Q171048",))]
    assert _credits(res, "tt2488496") == [("Q81328", 1, "wikipedia"), ("Q210447", 2, "wikipedia"),
                                          ("Q108941", 3, "wikipedia"), ("Q4678990", 4, "wikipedia")]
    assert _credits(res, "tt0073195") == [("Q216569", 1, "wikipedia"), ("Q313727", 2, "wikipedia"),
                                          ("Q181799", 3, "wikipedia")]  # through the redirect
    assert _credits(res, "tt0114709")[0] == ("Q2263", 1, "statement_order")  # no article
    assert _credits(res, "tt0109830")[0] == ("Q2263", 1, "statement_order")  # no Starring list
    assert _credits(res, "tt0073195", "director") == [("Q8877", None, None)]
    people = {r["person_id"]: r for r in res.people.to_dicts()}
    assert people["Q8877"] == {"person_id": "Q8877", "imdb_id": "nm0000229", "name": "Steven Spielberg"}
    assert set(people) == set(res.credits["person_id"])
    r = res.report
    assert (r["month"], r["month_complete"], r["films_with_statements"], r["films_from_older_month"]) == (
        "2026-11", True, 4, 0)
    assert r["voice_cast_films"] == 1 and r["films_with_director_share"] == 1.0
    assert r["films_with_top_billed_cast"] == 2  # Jaws has three cast here, Forrest Gump two
    assert r["billing_source"] == {"wikipedia": 7, "p1545": 0, "statement_order": 7}
    assert r["wikipedia"] == {"films_with_article": 3, "films_with_starring": 2, "starring_names": 8,
                              "starring_unmatched": 1,
                              "starring_unmatched_examples": ["Star Wars: The Force Awakens: Daisy Ridley"],
                              "films_pending": 0, "films_billed_from_starring": 2}
    assert r["fetch"] == {"planned": 10, "done": 10, "stopped": None}
    # Only the credit statements and Starring fields are cached, and the meta files say so.
    for host in ("www.wikidata.org", "en.wikipedia.org"):
        metas = list((paths.data_raw() / "http" / host).glob("*.meta.json"))
        assert len(metas) == 2 and all(json.loads(m.read_text())["reduced"] for m in metas)


def test_same_month_reruns_use_the_cache_and_new_films_get_their_own_requests(fake):
    cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    fake.requests.clear()
    again = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    assert fake.requests == [] and again.report["network_requests"] == 0
    fake.film("Q167726", directors=["Q8877"], cast=["Q51506"])
    more = [*FILMS[:2], cr.Film("tt0107290", "Q167726", "Jurassic Park", 357_067_947), *FILMS[2:]]
    res = cr.ingest(fake.fetcher(), more, NOV, LATER, log=lambda *a: None)
    assert fake.requests == [("claims", ("Q167726",)), ("people", ("Q167726",)), ("companies", ("Q167726",)),
                             ("ratings", ("Q167726",))]
    assert _credits(res, "tt0107290", "director") == [("Q8877", None, None)]


def test_an_unfinished_month_falls_back_to_the_last_and_prunes_it_once_complete(fake):
    cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    fake.requests.clear()
    # December, with the time budget already spent: November's answers stand in.
    stale = cr.ingest(fake.fetcher(), FILMS, DEC, time.monotonic() - 1, log=lambda *a: None)
    assert fake.requests == []
    assert stale.report["month_complete"] is False and stale.report["films_from_older_month"] == 4
    assert stale.report["fetch"]["stopped"] == "time budget" and stale.credits.height > 0
    assert {e.stamp for e in cr.cached_entries()} == {"2026-11"}
    fresh = cr.ingest(fake.fetcher(), FILMS, DEC, LATER, log=lambda *a: None)
    assert fresh.report["month_complete"] is True and fresh.report["pruned_cache_entries"] == 10
    assert {e.stamp for e in cr.cached_entries()} == {"2026-12"}
    assert fresh.credits.equals(stale.credits) and fresh.title_companies.equals(stale.title_companies)
    assert fresh.ratings == stale.ratings != {}


def test_claims_cached_before_articles_stand_in_until_this_months_are_fetched(fake, monkeypatch):
    current_url = cr.claims_url

    def legacy_url(qids, stamp):  # the request before it asked for the article
        return current_url(qids, stamp).replace("props=claims%7Csitelinks&sitefilter=enwiki", "props=claims")

    monkeypatch.setattr(cr, "claims_url", legacy_url)
    old = cr.ingest(fake.fetcher(), FILMS, DEC, LATER, log=lambda *a: None)
    assert {e.kind for e in cr.cached_entries()} == {"claims-legacy", "people", "companies", "ratings"}
    assert old.report["month_complete"] is False and old.report["wikipedia"]["films_pending"] == 4
    assert _credits(old, "tt2488496")[0] == ("Q81328", 1, "p1545")
    monkeypatch.setattr(cr, "claims_url", current_url)
    fake.requests.clear()
    stale = cr.ingest(fake.fetcher(), FILMS, DEC, time.monotonic() - 1, log=lambda *a: None)
    assert fake.requests == [] and stale.credits.equals(old.credits)  # the legacy claims stand in
    new = cr.ingest(fake.fetcher(), FILMS, DEC, LATER, log=lambda *a: None)
    assert [k for k, _ in fake.requests] == ["claims", "wikipedia", "claims", "wikipedia"]
    assert new.report["month_complete"] is True and new.report["pruned_cache_entries"] == 2
    assert {e.kind for e in cr.cached_entries()} == {"claims", "people", "companies", "ratings", "wikipedia"}
    assert _credits(new, "tt2488496")[0] == ("Q81328", 1, "wikipedia")


def test_a_failing_host_stops_fetching_but_what_is_cached_is_published(fake):
    fake.down.add("qlever.dev")
    res = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    assert res.report["fetch"]["stopped"].startswith("error: ")
    assert res.report["films_with_statements"] == 2 and res.report["films_without_statements"] == 2
    assert res.people["name"].is_null().all()  # no names yet; the next run fetches them
    assert res.report["people_without_name"] == res.people.height
    assert res.title_companies.height == 0 and res.report["companies"]["films_asked"] == 0
    assert res.ratings == {} and res.report["ratings"]["films_asked"] == 0


def test_without_the_starring_lists_the_month_is_unfinished_and_billing_falls_back(fake):
    fake.down.add("en.wikipedia.org")
    res = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    assert res.report["fetch"]["stopped"].startswith("error: ")
    assert res.report["month_complete"] is False and res.report["wikipedia"]["films_pending"] == 4
    assert _credits(res, "tt2488496")[0] == ("Q81328", 1, "p1545")
    fake.down.clear()
    again = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    assert again.report["month_complete"] is True
    assert _credits(again, "tt2488496")[0] == ("Q81328", 1, "wikipedia")


def test_offline_with_nothing_cached_skips_the_step(repo):
    with pytest.raises(FetchDisabledError):
        cr.ingest(FakeWikidata().fetcher(), FILMS, NOV, LATER, log=lambda *a: None)


def test_names_fall_back_to_mul_and_skip_bare_ids(fake):
    fake.person("Q216569", None, mul="Roy Scheider")
    fake.person("Q313727", "Q313727", mul="Robert Shaw")
    fake.person("Q181799", "Q181799")
    res = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    names = dict(res.people.select("person_id", "name").rows())
    assert (names["Q216569"], names["Q313727"], names["Q181799"]) == ("Roy Scheider", "Robert Shaw", None)


def test_m3_snapshot_pruning_leaves_credits_alone(fake):
    cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    assert wd.prune_snapshots(set()) == 0
    assert len(cr.cached_entries()) == 10


def test_run_reads_the_matched_titles_and_writes_the_tables(fake):
    site = paths.site_data()
    site.mkdir(parents=True)
    pl.DataFrame({"title_id": ["tt0073195", "tt0114709", "bb_x"], "wikidata_qid": ["Q189505", "Q171048", None],
                  "title": ["Jaws", "Toy Story", "Unmatched"], "pre1982_baseline_gross": [None, None, None]},
                 schema_overrides={"pre1982_baseline_gross": pl.Int64}).write_parquet(site / "titles.parquet")
    pl.DataFrame({"release_id": ["a", "b", "c"], "title_id": ["tt0073195", "tt0114709", "bb_x"]}).write_parquet(
        site / "releases.parquet")
    pl.DataFrame({"release_id": ["a", "a", "b", "c"], "total_gross": [100, 260, 191, 5]}).write_parquet(
        site / "snapshots.parquet")
    assert [f.title_id for f in cr.matched_films(site)] == ["tt0073195", "tt0114709"]
    out = cr.run(fake.fetcher(), today=NOV, deadline=LATER)
    assert [p.name for p in out] == ["people.parquet", "credits.parquet", "companies.parquet",
                                     "title_companies.parquet"]
    assert pl.read_parquet(site / "credits.parquet").schema == pl.Schema(cr.CREDITS_SCHEMA)
    assert pl.read_parquet(site / "people.parquet").schema == pl.Schema(cr.PEOPLE_SCHEMA)
    assert pl.read_parquet(site / "companies.parquet").schema == pl.Schema(cr.COMPANIES_SCHEMA)
    assert pl.read_parquet(site / "title_companies.parquet").rows() == [
        ("tt0073195", "Q168383"), ("tt0114709", "Q127552"), ("tt0114709", "Q191224")]
    report = json.loads((paths.data_build() / "credits_report.json").read_text())
    assert report["films"] == 2 and report["top_without_director"] == []


def test_production_companies_come_with_their_names(fake):
    res = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    assert res.title_companies.rows() == [("tt0073195", "Q168383"), ("tt0114709", "Q127552"),
                                          ("tt0114709", "Q191224"), ("tt2488496", "Q242446"),
                                          ("tt2488496", "Q4840735")]  # not the deprecated one
    assert res.companies.rows() == [("Q127552", "Pixar"), ("Q168383", "Universal Pictures"),
                                    ("Q191224", "Walt Disney Pictures"), ("Q242446", "Lucasfilm"),
                                    ("Q4840735", "Bad Robot")]  # Disney by its mul label
    assert res.report["companies"] == {"films_asked": 4, "films_asked_this_month": 4, "films_with_company": 3,
                                       "links": 5, "companies": 5, "companies_without_name": 0,
                                       "companies_without_name_examples": []}


def test_a_newer_months_companies_replace_the_older(fake):
    cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    fake.produced["Q171048"] = [("Q127552", "normal")]  # Disney taken off Toy Story
    fake.produced["Q134773"] = [("Q3041294", "normal")]  # a company with no label
    fake.company("Q3041294")
    res = cr.ingest(fake.fetcher(), FILMS, DEC, LATER, log=lambda *a: None)
    assert res.title_companies.filter(pl.col("title_id") == "tt0114709")["company_id"].to_list() == ["Q127552"]
    assert res.companies.filter(pl.col("company_id") == "Q3041294").rows() == [("Q3041294", None)]
    assert res.report["companies"]["companies_without_name"] == 1


def test_mpa_ratings_take_preferred_statements_and_skip_disagreements(fake):
    res = cr.ingest(fake.fetcher(), FILMS, NOV, LATER, log=lambda *a: None)
    # Force Awakens without its deprecated R, Forrest Gump by its preferred statement, Jaws without
    # the value that isn't a rating, and Toy Story's two ratings disagree.
    assert res.ratings == {"tt2488496": "PG-13", "tt0109830": "PG-13", "tt0073195": "PG"}
    r = res.report["ratings"]
    assert (r["films_asked"], r["films_asked_this_month"], r["films_rated"]) == (4, 4, 3)
    assert r["by_rating"]["PG-13"] == 2 and r["by_rating"]["PG"] == 1 and r["by_rating"]["R"] == 0
    assert r["films_disagreeing"] == 1
    assert r["films_disagreeing_examples"] == [{"title_id": "tt0114709", "title": "Toy Story", "gross": 191_796_233,
                                                "ratings": ["G", "PG"]}]
    fake.rated["Q171048"] = [("Q18665330", "normal")]  # settled by next month
    assert cr.ingest(fake.fetcher(), FILMS, DEC, LATER, log=lambda *a: None).ratings["tt0114709"] == "G"


def test_wikidata_ratings_fill_only_titles_the_charts_left_unrated():
    titles = pl.DataFrame({"title_id": ["a", "b", "c", "d", "e"], "title": list("ABCDE"),
                           "mpaa": [None, "Not Yet Rated", "R", "Unrated", None],
                           "mpaa_source": [None, "bom", "bom", "bom", None]})
    out, report = cr.fill_ratings(titles, {"a": "PG-13", "b": "R", "c": "PG-13", "d": "PG"})
    assert out.select("title_id", "mpaa", "mpaa_source").rows() == [
        ("a", "PG-13", "wikidata"), ("b", "R", "wikidata"), ("c", "R", "bom"), ("d", "Unrated", "bom"),
        ("e", None, None)]  # Box Office Mojo's own ratings stand, "Unrated" too
    assert report == {"titles_filled": 2, "titles_still_without": 1, "charts_and_wikidata_differ": 2,
                      "differ_examples": [{"title_id": "c", "title": "C", "charts": "R", "wikidata": "PG-13"},
                                          {"title_id": "d", "title": "D", "charts": "Unrated", "wikidata": "PG"}]}
    # A later run takes this month's ratings: a rating taken off Wikidata goes.
    again, _ = cr.fill_ratings(out, {"b": "R"})
    assert again.filter(pl.col("title_id") == "a").select("mpaa", "mpaa_source").rows() == [(None, None)]
    assert again.filter(pl.col("title_id") == "b").select("mpaa", "mpaa_source").rows() == [("R", "wikidata")]
    # Titles from before mpaa_source: every rating there is Box Office Mojo's.
    old, _ = cr.fill_ratings(titles.drop("mpaa_source"), {"a": "G"})
    assert old["mpaa_source"].to_list() == ["wikidata", "bom", "bom", "bom", None]


def test_run_fills_the_ratings_into_the_titles(fake):
    site = paths.site_data()
    site.mkdir(parents=True)
    pl.DataFrame({"title_id": ["tt0073195", "tt0114709", "tt0109830"], "wikidata_qid": ["Q189505", "Q171048", "Q134773"],
                  "title": ["Jaws", "Toy Story", "Forrest Gump"], "mpaa": [None, None, "PG-13"],
                  "mpaa_source": [None, None, "bom"], "pre1982_baseline_gross": [None, None, None]},
                 schema_overrides={"pre1982_baseline_gross": pl.Int64}).write_parquet(site / "titles.parquet")
    pl.DataFrame({"release_id": ["a", "b", "c"], "title_id": ["tt0073195", "tt0114709", "tt0109830"]}).write_parquet(
        site / "releases.parquet")
    pl.DataFrame({"release_id": ["a", "b", "c"], "total_gross": [260, 191, 330]}).write_parquet(
        site / "snapshots.parquet")
    out = cr.run(fake.fetcher(), today=NOV, deadline=LATER)
    assert out[-1].name == "titles.parquet"
    assert pl.read_parquet(site / "titles.parquet").select("title_id", "mpaa", "mpaa_source").rows() == [
        ("tt0073195", "PG", "wikidata"), ("tt0114709", None, None), ("tt0109830", "PG-13", "bom")]
    report = json.loads((paths.data_build() / "credits_report.json").read_text())
    assert report["ratings"]["titles"]["titles_filled"] == 1
