"""Blank Check: the films the podcast *Blank Check with Griffin & David* has covered, from its fan wiki.

The Blank Check wiki (blank-check.fandom.com, text under CC BY-SA) keeps a page called "List of
Films Covered on the Podcast": one sortable table with a row per film and the columns Title,
Episode #, Series, Year, Rating and Length. The episode cell links to the episode's own page,
and its number says the feed:

* ``001`` to ``6xx``: the main feed;
* ``SF001`` and on: *Blank Check: Special Features*, the Patreon feed;
* anything else (``TTW001``, the hidden *Talking the Walk* feed): ``other``.

A film covered twice (Alien³ on the main feed and as a Patreon commentary) has two rows; a
miniseries' Series cell spans its films (``rowspan``). Rows that only point to another row ("The
Empire Strikes Back, see Star Wars Episode V") have no episode and are skipped. A multi-part
episode (Twin Peaks: The Return) links each part; the row keeps the first.

The page is read through the wiki's MediaWiki API (``action=parse``, rendered HTML), once a
week: the ISO week is a ``#fragment`` tag on the cache key, never sent. If this week's answer
can't be fetched, the newest cached one stands in and the report says so; once this week's is
cached, older ones are deleted.

Each row is matched to a title in ``titles.parquet`` by its title and year: the same normalized
title (``match.norm``) as the title's own, its Wikidata label or an alias, released within a
year of the title's chart year or of its first Wikidata publication date (the wiki gives a
film's own year, and a foreign film often opened here a year or more later: Oldboy, 2003 and
2005). The wiki's title is tried as printed, without a "(2018)" tag, and without a trailing
" 1" ("Hotel Transylvania 1"); a note in brackets under it ("Mad Max 2 (The Road Warrior)") is
tried as a title too. Else the wiki's title is the part after a colon of exactly one title's
name ("New Moon", The Twilight Saga: New Moon), or a near-identical title (rapidfuzz ratio of
at least ``FUZZY_MIN``, same numbers in it). TV episodes and shorts (a TV rating, or under ``SHORT_MINUTES``) are never matched: they
had no box office.

Writes ``site/public/data/blank_check.parquet`` and ``data/build/blank_check_report.json``.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

import polars as pl
from rapidfuzz import fuzz

from .. import htmltables, match, paths
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher

HOST = "blank-check.fandom.com"
API = f"https://{HOST}/api.php"
WIKI = f"https://{HOST}/wiki/"
PAGE = "List of Films Covered on the Podcast"
REPORT = "blank_check_report.json"
FUZZY_MIN = 92
SHORT_MINUTES = 40  # a running time under this is a short (or a TV episode)

MAIN, PATREON, OTHER = "main", "patreon", "other"
FEED_NAMES = {MAIN: "main feed", PATREON: "Patreon (Special Features)", OTHER: "other feed"}

SCHEMA = {
    "title_id": pl.String,  # NULL when no title matched (TV, shorts, before 1982, or unmatched)
    "wiki_title": pl.String,
    "note": pl.String,  # the bracketed note under the title, e.g. "Tales from the Crypt"
    "year": pl.Int32,
    "episode": pl.String,  # as the wiki prints it: "078", "SF072", "TTW001"
    "episode_no": pl.Int32,  # its number, for sorting within a feed
    "feed": pl.String,  # MAIN, PATREON or OTHER
    "series": pl.String,  # the miniseries, e.g. "Podinator: Judgment Cast"
    "page": pl.String,  # the episode's wiki page title
    "rating": pl.String,
    "runtime_minutes": pl.Int32,
    "match_method": pl.String,
}
METHODS = {
    "title_year": "same title as the film (its chart title, Wikidata label or an alias), within a year "
                  "of its chart year or first release",
    "note_title": "the bracketed note under the wiki's title is the film's title, within a year",
    "subtitle": "the wiki's title is what follows the colon in one film's title (New Moon), within a year",
    "fuzzy": f"near-identical title (ratio >= {FUZZY_MIN}), same numbers, within a year",
    "tv": "a TV episode or TV movie (TV rating): not matched",
    "short": f"a short (under {SHORT_MINUTES} minutes): not matched",
    "unmatched": "no film in our charts",
}

EPISODE_RE = re.compile(r"^(?P<prefix>[A-Z]*)(?P<no>\d+)$")
YEAR_RE = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
RUNTIME_RE = re.compile(r"^(?P<h>\d+):(?P<m>\d\d)$")
SUB_RE = re.compile(r"<sub\b[^>]*>", re.I)


# --- fetching ----------------------------------------------------------------------------------

def week_tag(today: date) -> str:
    year, week, _ = today.isocalendar()
    return f"{year}-W{week:02d}"


def page_url(tag: str) -> str:
    params = {"action": "parse", "page": PAGE, "prop": "text|revid", "format": "json", "formatversion": "2",
              "disablelimitreport": "1", "disableeditsection": "1"}
    return f"{API}?{urlencode(params)}#{tag}"


def _doc(body: bytes) -> dict:
    doc = json.loads(body)
    parse = doc.get("parse") if isinstance(doc, dict) else None
    if not isinstance(parse, dict) or not isinstance(parse.get("text"), str):
        raise ValueError(f"not a parse answer: {str(doc)[:200]}")
    return parse


def validate(body: bytes) -> None:
    parse = _doc(body)
    if "<table" not in parse["text"]:
        raise ValueError("the page has no table")


@dataclass(frozen=True)
class Cached:
    tag: str
    path: Path


def cached_answers() -> list[Cached]:
    """Every complete cached answer for the page, oldest week first."""
    directory = paths.data_raw() / "http" / HOST
    out = []
    if not directory.is_dir():
        return out
    for meta in directory.glob("*.meta.json"):
        try:
            url = json.loads(meta.read_text(encoding="utf-8")).get("url", "")
        except (OSError, json.JSONDecodeError):
            continue
        base, _, tag = url.partition("#")
        body = meta.with_name(meta.name.removesuffix(".meta.json"))
        if base == page_url("").rstrip("#") and tag and body.is_file():
            out.append(Cached(tag, body))
    return sorted(out, key=lambda c: c.tag)


def fetch_page(fetcher: Fetcher, today: date) -> tuple[Cached, str | None]:
    """This week's answer, or the newest cached one and why this week's isn't there."""
    tag = week_tag(today)
    reason = None
    try:
        return Cached(tag, fetcher.fetch(page_url(tag), suffix=".json", validate=validate)), None
    except FetchDisabledError:
        reason = "fetching disabled"
    except FetchError as exc:
        reason = f"error: {exc}"[:300]
    cached = cached_answers()
    if not cached:
        raise FetchDisabledError(f"the Blank Check wiki's film list is not cached in data/raw/ ({reason})")
    return cached[-1], reason


def prune(keep: Cached) -> int:
    removed = 0
    for c in cached_answers():
        if c.path != keep.path:
            c.path.with_name(c.path.name + ".meta.json").unlink(missing_ok=True)
            c.path.unlink(missing_ok=True)
            removed += 1
    return removed


# --- parsing -----------------------------------------------------------------------------------

def _grid(table: htmltables.Table) -> list[list[htmltables.Cell]]:
    """The table's rows with every rowspan filled in, so each row has all its columns."""
    spanning: dict[int, tuple[htmltables.Cell, int]] = {}
    grid = []
    for row in table.rows:
        cells = iter(row.cells)
        out: list[htmltables.Cell] = []
        col = 0
        while True:
            if col in spanning:
                cell, left = spanning[col]
                out.append(cell)
                if left <= 1:
                    del spanning[col]
                else:
                    spanning[col] = (cell, left - 1)
                col += 1
                continue
            cell = next(cells, None)
            if cell is None:
                break
            try:
                span = int(cell.attrs.get("rowspan", "1") or 1)
            except ValueError:
                span = 1
            if span > 1:
                spanning[col] = (cell, span - 1)
            out.append(cell)
            col += 1
        grid.append(out)
    return grid


def _main_text(cell: htmltables.Cell) -> str:
    """The cell's text without its bracketed note (the note is read as secondary text)."""
    text, note = cell.text, cell.secondary
    return text[: len(text) - len(note)].strip() if note and text.endswith(note) else text


def _note(cell: htmltables.Cell) -> str | None:
    note = cell.secondary.strip()
    if note.startswith("(") and note.endswith(")"):
        note = note[1:-1].strip()
    return note or None


def feed_of(episode: str) -> tuple[str, int | None]:
    m = EPISODE_RE.match(episode)
    if not m:
        return OTHER, None
    prefix = m["prefix"]
    return (MAIN if not prefix else PATREON if prefix == "SF" else OTHER), int(m["no"])


def _minutes(text: str) -> int | None:
    m = RUNTIME_RE.match(text.strip())
    return int(m["h"]) * 60 + int(m["m"]) if m else None


def _page_title(href: str) -> str | None:
    path = urlsplit(href).path
    if not path.startswith("/wiki/"):
        return None
    return unquote(path.removeprefix("/wiki/")).replace("_", " ")


def parse_list(html: str) -> list[dict]:
    """The rows of the page's film table, in page order. Rows without an episode are skipped."""
    # The note under a title is a <sub>; read it as "secondary" text so it stays out of the title.
    html = SUB_RE.sub(f'<sub class="{htmltables.SECONDARY_CLASS}">', html)
    page = htmltables.parse(html)
    table = next((t for t in page.tables if t.rows and [c.text for c in t.rows[0].cells][:2] == ["Title", "Episode #"]),
                 None)
    if table is None:
        raise ValueError("no table with Title and Episode # columns")
    out = []
    for cells in _grid(table)[1:]:
        if len(cells) < 6:
            continue
        title_cell, ep_cell, series_cell, year_cell, rating_cell, length_cell = cells[:6]
        links = [(h, t) for h, t in ep_cell.links if t.strip()]
        if not links:
            continue  # a "see ..." row, pointing at another
        href, episode = links[0]
        episode = episode.strip()
        feed, number = feed_of(episode)
        year = YEAR_RE.search(year_cell.text)
        out.append({
            "wiki_title": _main_text(title_cell) or None,
            "note": _note(title_cell),
            "year": int(year[0]) if year else None,
            "episode": episode,
            "episode_no": number,
            "feed": feed,
            "series": series_cell.text or None,
            "page": _page_title(href),
            "rating": rating_cell.text or None,
            "runtime_minutes": _minutes(length_cell.text),
        })
    return out


# --- matching ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Candidate:
    title_id: str
    years: tuple[int, ...]  # its chart year, and its first Wikidata publication year
    name: str  # normalized


def _first_years(films: pl.DataFrame | None) -> dict[str, int]:
    """qid -> the year of its earliest Wikidata publication date."""
    if films is None or "dates" not in films.columns:
        return {}
    out = {}
    for r in films.select("qid", "dates").to_dicts():
        years = [d["year"] for d in r["dates"] or [] if d and d.get("year") is not None]
        if years:
            out[r["qid"]] = min(years)
    return out


def _named(titles: pl.DataFrame, films: pl.DataFrame | None) -> list[tuple[str, tuple[int, ...], list[str]]]:
    """(title_id, years, names) for each title: its own title, then its Wikidata label and aliases."""
    labels: dict[str, list[str]] = {}
    if films is not None and films.height:
        for r in films.select("qid", "label", "aliases").to_dicts():
            labels[r["qid"]] = [r["label"], *(r["aliases"] or [])]
    first = _first_years(films)
    out = []
    for r in titles.select("title_id", "wikidata_qid", "title", "year").to_dicts():
        qid = r["wikidata_qid"] or ""
        years = tuple(sorted({y for y in (r["year"], first.get(qid)) if y is not None}))
        out.append((r["title_id"], years, [n for n in [r["title"], *labels.get(qid, [])] if n]))
    return out


def candidates(titles: pl.DataFrame, films: pl.DataFrame | None) -> dict[str, list[Candidate]]:
    """Normalized name -> titles called that: each title's own title, and its Wikidata label and aliases."""
    names: dict[str, list[Candidate]] = {}
    for title_id, years, raw in _named(titles, films):
        seen = set()
        for name in raw:
            n = match.base_title(name)[0]
            if n and n not in seen:
                seen.add(n)
                names.setdefault(n, []).append(Candidate(title_id, years, n))
    return names


def subtitles(titles: pl.DataFrame, films: pl.DataFrame | None) -> dict[str, list[Candidate]]:
    """What follows the colon in a name ("new moon" for "The Twilight Saga: New Moon") -> its titles."""
    out: dict[str, list[Candidate]] = {}
    for title_id, years, raw in _named(titles, films):
        seen = set()
        for name in raw:
            if ":" not in name:
                continue
            n = match.base_title(name.split(":", 1)[1])[0]
            if n and n not in seen:
                seen.add(n)
                out.setdefault(n, []).append(Candidate(title_id, years, n))
    return out


def _distance(c: Candidate, year: int) -> int | None:
    return min((abs(y - year) for y in c.years), default=None)


def _near(found: list[Candidate], year: int | None) -> list[Candidate]:
    if year is None:
        return []
    return [c for c in found if (d := _distance(c, year)) is not None and d <= 1]


def _pick(found: list[Candidate], year: int | None) -> Candidate | None:
    near = _near(found, year)
    if not near:
        return None
    return min(near, key=lambda c: (_distance(c, year), c.title_id))


def _variants(title: str | None) -> list[str]:
    """The wiki's title as printed, without a "(2018)" tag, and without a trailing " 1"."""
    out = []
    for n in (match.norm(title), match.base_title(title)[0] if title else ""):
        for v in (n, re.sub(r" 1$", "", n)):
            if v and v not in out:
                out.append(v)
    return out


def match_row(row: dict, names: dict[str, list[Candidate]], keys: list[str],
              subs: dict[str, list[Candidate]] | None = None) -> tuple[str | None, str]:
    rating = (row.get("rating") or "").upper()
    if rating.startswith("TV"):
        return None, "tv"
    if row.get("runtime_minutes") is not None and row["runtime_minutes"] < SHORT_MINUTES:
        return None, "short"
    year = row.get("year")
    for field, method in (("wiki_title", "title_year"), ("note", "note_title")):
        for n in _variants(row.get(field)):
            if c := _pick(names.get(n, []), year):
                return c.title_id, method
    if subs:
        for n in _variants(row.get("wiki_title")):
            near = {c.title_id for c in _near(subs.get(n, []), year)}
            if len(near) == 1:
                return near.pop(), "subtitle"
    n = match.norm(row.get("wiki_title"))
    if n and year is not None:
        best: tuple[float, Candidate] | None = None
        nums = match.numbers(n)
        for key in keys:
            if match.numbers(key) != nums:
                continue
            score = fuzz.ratio(n, key)
            if score >= FUZZY_MIN and (c := _pick(names[key], year)) and (best is None or score > best[0]):
                best = (score, c)
        if best:
            return best[1].title_id, "fuzzy"
    return None, "unmatched"


def match_rows(rows: list[dict], titles: pl.DataFrame, films: pl.DataFrame | None) -> list[dict]:
    names = candidates(titles, films)
    keys = sorted(names)
    subs = subtitles(titles, films)
    out = []
    for r in rows:
        title_id, method = match_row(r, names, keys, subs)
        out.append({**r, "title_id": title_id, "match_method": method})
    return out


# --- the build step ----------------------------------------------------------------------------

def _report(rows: list[dict], used: Cached, revid, stale: str | None, today: date, pruned: int) -> dict:
    methods = Counter(r["match_method"] for r in rows)
    unmatched = [r for r in rows if r["match_method"] == "unmatched" and (r["year"] or 0) >= 1982]
    return {
        "as_of": today.isoformat(),
        "week": used.tag,
        "this_week": stale is None,
        "stale_reason": stale,
        "revid": revid,
        "rows": len(rows),
        "feeds": dict(Counter(r["feed"] for r in rows)),
        "films_matched": len({r["title_id"] for r in rows if r["title_id"]}),
        "match_methods": dict(methods),
        "unmatched_since_1982": len(unmatched),
        "unmatched_since_1982_examples": [f"{r['wiki_title']} ({r['year']}), {r['episode']}" for r in unmatched],
        "pruned_cache_entries": pruned,
    }


def _read_films(path: Path) -> pl.DataFrame | None:
    if not path.is_file():
        return None
    cols = [c for c in ("qid", "label", "aliases", "dates") if c in pl.read_parquet_schema(path)]
    return pl.read_parquet(path, columns=cols)


def run(fetcher: Fetcher | None = None, today: date | None = None) -> list[Path]:
    """Build step, after matching: write blank_check.parquet. Raises FetchDisabledError when the
    page isn't cached and can't be fetched."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    site_dir, build_dir = paths.site_data(), paths.data_build()
    used, stale = fetch_page(fetcher, today)
    doc = _doc(used.path.read_bytes())
    rows = parse_list(doc["text"])
    titles = pl.read_parquet(site_dir / "titles.parquet")
    films_path = build_dir / "wikidata_films.parquet"
    films = _read_films(films_path)
    matched = match_rows(rows, titles, films)
    pruned = prune(used) if stale is None else 0
    out = site_dir / "blank_check.parquet"
    pl.DataFrame(matched, schema=SCHEMA).write_parquet(out)
    report = _report(matched, used, doc.get("revid"), stale, today, pruned)
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"  blank_check: {report['rows']} episodes from the wiki's film list (week {report['week']}"
          f"{', stale: ' + stale if stale else ''}, revision {report['revid']}): {report['feeds']}; "
          f"{report['films_matched']} films matched; methods {report['match_methods']}; "
          f"{report['unmatched_since_1982']} from 1982 on unmatched")
    for line in report["unmatched_since_1982_examples"]:
        print(f"  blank_check unmatched: {line}")
    return [out]
