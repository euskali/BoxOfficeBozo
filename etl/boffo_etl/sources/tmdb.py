"""Hints for the Box Office Game: taglines, a short plot, studios and genres from TMDB.

TMDB (The Movie Database, themoviedb.org) is read through its API (api.themoviedb.org, v3) with
the API Read Access Token in ``TMDB_API_TOKEN``, sent as a Bearer header and kept out of the
URL and the cache. Without a token nothing is fetched, and the build uses what's cached.

**Which films:** the top ten (``queries.GAME_TOP``) of the opening weekend of every film
Blank Check covered (``blank_check.parquet``), and the covered films themselves wherever they
placed: the rows ``game.sql`` gives for each. Newest episodes first, so a part-done run covers the latest games.

**TMDB ids:** Wikidata's TMDB movie ID (P4947), from QLever, ``ID_BATCH`` films a query. Those
answers are CC0 and kept, a query for each new set of films. A film Wikidata gives no TMDB id is
looked up by its IMDb id (Wikidata P345) through TMDB's ``/find``.

**Details:** ``/movie/{id}?append_to_response=translations``: the tagline, the overview, genres
and production companies, and the English translations (en-US, en-GB, en-AU...), whose
taglines sometimes differ: those are the film's other taglines. Only those fields are cached.

**Six months:** TMDB's API terms allow caching for at most six months. Every TMDB answer is
tagged with the day it was fetched (a ``#fragment`` on the cache key, never sent). An answer
older than ``REFRESH_DAYS`` is fetched again (the older one goes once the new one is in), and
any answer older than ``MAX_DAYS`` is deleted whether or not it was replaced, so the site never
shows TMDB content older than that.

Requests go 5 s apart like every host's, within ``BOFFO_TMDB_MINUTES`` (60 by default) and the
build's own deadline. Writes ``site/public/data/film_info.parquet`` and
``data/build/tmdb_report.json``.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import polars as pl

from .. import paths, queries
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import wikidata as wd

API = "https://api.themoviedb.org/3"
HOST = "api.themoviedb.org"
TOKEN_ENV = "TMDB_API_TOKEN"
ENV_MINUTES = "BOFFO_TMDB_MINUTES"
DEFAULT_MINUTES = 60.0
REPORT = "tmdb_report.json"
ID_BATCH = 200
REFRESH_DAYS = 150
MAX_DAYS = 180  # TMDB's API terms: cache nothing longer than six months
STUDIOS = 3  # production companies kept, in TMDB's order
MARKER = "# BoxOfficeBozo TMDB ids ({what})"
MARKER_RE = re.compile(r"^# BoxOfficeBozo TMDB ids ")
VALUES_RE = re.compile(r"VALUES \?item \{([^}]*)\}")
QID_RE = re.compile(r"^Q\d+$")
TT_RE = re.compile(r"^tt\d{7,}$")
ENGLISH = "en"

ID_QUERY = """SELECT ?item ?tmdb WHERE {{
  VALUES ?item {{ {values} }}
  ?item wdt:P4947 ?tmdb .
}}"""

SCHEMA = {
    "title_id": pl.String, "tmdb_id": pl.Int64, "tagline": pl.String, "other_taglines": pl.List(pl.String),
    "overview": pl.String, "studios": pl.String, "genres": pl.String, "fetched": pl.Date,
}


# --- requests ----------------------------------------------------------------------------------

def id_query(qids: list[str]) -> str:
    bad = [q for q in qids if not QID_RE.match(q)]
    if bad or not qids:
        raise ValueError(f"not Wikidata item ids: {bad[:5]}")
    marker = MARKER.format(what=f"{qids[0]}+{len(qids) - 1}")
    return marker + "\n" + wd.PREFIXES + ID_QUERY.format(values=" ".join(f"wd:{q}" for q in sorted(qids)))


def id_url(qids: list[str]) -> str:
    return wd.query_url(id_query(qids))


def movie_url(tmdb_id: int, day: date) -> str:
    return f"{API}/movie/{int(tmdb_id)}?append_to_response=translations#{day.isoformat()}"


def find_url(tt: str, day: date) -> str:
    if not TT_RE.match(tt):
        raise ValueError(f"not an IMDb title id: {tt!r}")
    return f"{API}/find/{tt}?external_source=imdb_id#{day.isoformat()}"


def _json(body: bytes) -> dict:
    doc = json.loads(body)
    if not isinstance(doc, dict):
        raise ValueError("not a JSON object")
    if doc.get("success") is False:
        raise ValueError(f"TMDB said: {doc.get('status_message')}")
    return doc


def validate_movie(body: bytes) -> None:
    doc = _json(body)
    if not isinstance(doc.get("id"), int):
        raise ValueError("no movie id in the answer")


def reduce_movie(body: bytes) -> bytes:
    """Keep the fields the hints use, and only the English translations."""
    doc = _json(body)
    keep = {k: doc.get(k) for k in ("id", "imdb_id", "title", "release_date", "tagline", "overview")}
    keep["genres"] = [g.get("name") for g in doc.get("genres") or [] if g.get("name")]
    keep["production_companies"] = [c.get("name") for c in doc.get("production_companies") or [] if c.get("name")]
    translations = (doc.get("translations") or {}).get("translations") or []
    keep["english"] = [{"country": t.get("iso_3166_1"), "tagline": (t.get("data") or {}).get("tagline"),
                        "overview": (t.get("data") or {}).get("overview")}
                       for t in translations if t.get("iso_639_1") == ENGLISH]
    return json.dumps(keep, ensure_ascii=False).encode("utf-8")


def validate_find(body: bytes) -> None:
    if not isinstance(_json(body).get("movie_results"), list):
        raise ValueError("no movie_results in the answer")


def reduce_find(body: bytes) -> bytes:
    doc = _json(body)
    return json.dumps({"movie_ids": [m.get("id") for m in doc.get("movie_results") or [] if m.get("id")]}).encode()


# --- the cache ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    kind: str  # "movie" or "find"
    key: str  # the TMDB id (as text) or the IMDb id
    day: date
    path: Path


def _meta_url(meta: Path) -> str:
    try:
        return json.loads(meta.read_text(encoding="utf-8")).get("url", "")
    except (OSError, json.JSONDecodeError):
        return ""


def parse_entry(url: str, path: Path) -> Entry | None:
    base, _, tag = url.partition("#")
    parts = urlsplit(base)
    if parts.hostname != HOST:
        return None
    try:
        day = date.fromisoformat(tag)
    except ValueError:
        return None
    m = re.fullmatch(r"/3/(movie|find)/([^/]+)", parts.path)
    if not m:
        return None
    return Entry(m[1], m[2], day, path)


def cached_entries() -> list[Entry]:
    directory = paths.data_raw() / "http" / HOST
    out = []
    if directory.is_dir():
        for meta in directory.glob("*.meta.json"):
            body = meta.with_name(meta.name.removesuffix(".meta.json"))
            if body.is_file() and (e := parse_entry(_meta_url(meta), body)):
                out.append(e)
    return sorted(out, key=lambda e: (e.kind, e.key, e.day))


def _delete(path: Path) -> None:
    path.with_name(path.name + ".meta.json").unlink(missing_ok=True)
    path.unlink(missing_ok=True)


def expire(today: date) -> int:
    """Delete every TMDB answer older than MAX_DAYS, and every one a newer answer replaced."""
    removed = 0
    newest: dict[tuple[str, str], Entry] = {}
    for e in cached_entries():
        if (today - e.day).days > MAX_DAYS:
            _delete(e.path)
            removed += 1
            continue
        old = newest.get((e.kind, e.key))
        if old is not None:  # entries come oldest first
            _delete(old.path)
            removed += 1
        newest[(e.kind, e.key)] = e
    return removed


def newest(kind: str) -> dict[str, Entry]:
    out: dict[str, Entry] = {}
    for e in cached_entries():
        if e.kind == kind:
            out[e.key] = e  # oldest first, so the newest wins
    return out


def id_answers() -> dict[str, int | None]:
    """Film -> its TMDB id from every cached P4947 answer (None: Wikidata has none)."""
    directory = paths.data_raw() / "http" / (urlsplit(wd.ENDPOINT).hostname or "")
    out: dict[str, int | None] = {}
    if not directory.is_dir():
        return out
    for meta in sorted(directory.glob("*.meta.json")):
        url = _meta_url(meta)
        query = (parse_qs(urlsplit(url).query).get("query") or [""])[0]
        body = meta.with_name(meta.name.removesuffix(".meta.json"))
        if not MARKER_RE.match(query) or not body.is_file():
            continue
        values = VALUES_RE.search(query)
        asked = [v.removeprefix("wd:") for v in values[1].split()] if values else []
        out.update({q: out.get(q) for q in asked})
        for row in wd.parse_sparql_json(body.read_bytes()):
            qid = row.get("item", "").rsplit("/", 1)[-1]
            try:
                out[qid] = int(row.get("tmdb", ""))
            except ValueError:
                pass
    return out


# --- which films -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Film:
    title_id: str
    qid: str | None
    tt: str | None


def game_films(site_dir: Path, build_dir: Path) -> list[Film]:
    """Every film a game needs hints for: the rows game.sql gives for each covered film, newest
    episodes first."""
    con = queries.connect(site_dir)
    covered = queries.blank_check_films(con)
    order = sorted((r for r in covered if r["opening_weekend"] is not None),
                   key=lambda r: -(r["episode_share"] or 0))
    wanted: list[str] = []
    for r in order:
        wanted += [g["title_id"] for g in queries.game(con, r["title_id"], top_n=queries.GAME_TOP) if g["title_id"]]
    wanted = list(dict.fromkeys(wanted))
    titles = {r["title_id"]: r["wikidata_qid"] for r in
              pl.read_parquet(site_dir / "titles.parquet", columns=["title_id", "wikidata_qid"]).to_dicts()}
    tts: dict[str, str] = {}
    films_path = build_dir / "wikidata_films.parquet"
    if films_path.is_file():
        tts = {r["qid"]: r["tt"] for r in pl.read_parquet(films_path, columns=["qid", "tt"]).to_dicts() if r["tt"]}
    return [Film(t, titles.get(t), tts.get(titles.get(t) or "")) for t in wanted]


# --- fetching ----------------------------------------------------------------------------------

def token() -> str | None:
    value = (os.environ.get(TOKEN_ENV) or "").strip()
    return value or None


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}", "Accept": "application/json"}


def _env_minutes() -> float:
    try:
        return float(os.environ.get(ENV_MINUTES, DEFAULT_MINUTES))
    except ValueError:
        return DEFAULT_MINUTES


def fetch_all(fetcher: Fetcher, films: list[Film], today: date, deadline: float, tok: str | None,
              log=print) -> dict:
    """Fetch what the cache lacks or holds too old: TMDB ids first, then each film's details."""
    stats = {"id_queries": 0, "finds": 0, "movies": 0, "stopped": None}
    known = id_answers()
    need_ids = [f.qid for f in films if f.qid and f.qid not in known]
    need_ids = list(dict.fromkeys(need_ids))
    try:
        for i in range(0, len(need_ids), ID_BATCH):
            if time.monotonic() >= deadline:
                stats["stopped"] = "time budget"
                return stats
            fetcher.fetch(id_url(need_ids[i:i + ID_BATCH]), suffix=".json", validate=wd.validate_sparql)
            stats["id_queries"] += 1
    except FetchDisabledError:
        stats["stopped"] = "fetching disabled"
        return stats
    except FetchError as exc:
        stats["stopped"] = f"error: {exc}"[:300]
        log(f"  tmdb: the TMDB id lookup stopped ({exc})")
        return stats
    if tok is None:
        stats["stopped"] = f"no {TOKEN_ENV}"
        return stats
    known = id_answers()
    finds, movies = newest("find"), newest("movie")

    def fresh(e: Entry | None) -> bool:
        return e is not None and (today - e.day).days <= REFRESH_DAYS

    try:
        for f in films:
            if time.monotonic() >= deadline:
                stats["stopped"] = "time budget"
                break
            tmdb_id = known.get(f.qid) if f.qid else None
            if tmdb_id is None and f.tt:
                if not fresh(finds.get(f.tt)):
                    path = fetcher.fetch(find_url(f.tt, today), suffix=".json", validate=validate_find,
                                         reduce=reduce_find, auth=_auth(tok))
                    finds[f.tt] = Entry("find", f.tt, today, path)
                    stats["finds"] += 1
                ids = json.loads(finds[f.tt].path.read_bytes()).get("movie_ids") or []
                tmdb_id = ids[0] if len(ids) == 1 else None
            if tmdb_id is None or fresh(movies.get(str(tmdb_id))):
                continue
            path = fetcher.fetch(movie_url(tmdb_id, today), suffix=".json", validate=validate_movie,
                                 reduce=reduce_movie, auth=_auth(tok))
            movies[str(tmdb_id)] = Entry("movie", str(tmdb_id), today, path)
            stats["movies"] += 1
            if stats["movies"] % 100 == 0:
                log(f"  tmdb: {stats['movies']} films fetched, {fetcher.network_requests} requests sent")
    except FetchDisabledError:
        stats["stopped"] = "fetching disabled"
    except FetchError as exc:
        stats["stopped"] = f"error: {exc}"[:300]
        log(f"  tmdb: stopped fetching ({exc})")
    return stats


# --- the table ---------------------------------------------------------------------------------

def _clean(text: str | None) -> str | None:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text or None


def info_row(title_id: str, doc: dict, fetched: date) -> dict:
    tagline = _clean(doc.get("tagline"))
    others: list[str] = []
    seen = {tagline.casefold()} if tagline else set()
    # en-US first: it's what the main fields are in; then the other English-speaking countries.
    for t in sorted(doc.get("english") or [], key=lambda t: (t.get("country") != "US", t.get("country") or "")):
        line = _clean(t.get("tagline"))
        if line and line.casefold() not in seen:
            seen.add(line.casefold())
            if tagline is None:
                tagline = line
            else:
                others.append(line)
    overview = _clean(doc.get("overview"))
    if overview is None:
        overview = next((o for t in doc.get("english") or [] if (o := _clean(t.get("overview")))), None)
    studios = [s for s in doc.get("production_companies") or [] if s][:STUDIOS]
    return {
        "title_id": title_id, "tmdb_id": doc.get("id"), "tagline": tagline, "other_taglines": others,
        "overview": overview, "studios": ", ".join(studios) or None,
        "genres": ", ".join(g for g in doc.get("genres") or [] if g) or None, "fetched": fetched,
    }


def build_table(films: list[Film], today: date) -> tuple[pl.DataFrame, dict]:
    known = id_answers()
    finds, movies = newest("find"), newest("movie")
    rows, no_id, no_details = [], 0, 0
    for f in films:
        tmdb_id = known.get(f.qid) if f.qid else None
        if tmdb_id is None and f.tt and f.tt in finds:
            ids = json.loads(finds[f.tt].path.read_bytes()).get("movie_ids") or []
            tmdb_id = ids[0] if len(ids) == 1 else None
        if tmdb_id is None:
            no_id += 1
            continue
        e = movies.get(str(tmdb_id))
        if e is None or (today - e.day).days > MAX_DAYS:
            no_details += 1
            continue
        rows.append(info_row(f.title_id, json.loads(e.path.read_bytes()), e.day))
    df = pl.DataFrame(rows, schema=SCHEMA).unique("title_id", keep="first").sort("title_id")
    counts = {"films": len(films), "with_details": df.height, "without_tmdb_id": no_id,
              "details_not_fetched": no_details,
              "with_tagline": int(df["tagline"].is_not_null().sum()),
              "with_other_taglines": int((df["other_taglines"].list.len() > 0).sum()),
              "with_overview": int(df["overview"].is_not_null().sum())}
    return df, counts


def run(fetcher: Fetcher | None = None, today: date | None = None, deadline: float | None = None) -> list[Path]:
    """Build step, after blank_check and cume: write film_info.parquet from what's cached, after
    fetching what's missing or old (with a token, in CI)."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    site_dir, build_dir = paths.site_data(), paths.data_build()
    films = game_films(site_dir, build_dir)
    own = time.monotonic() + _env_minutes() * 60
    tok = token()
    stats = fetch_all(fetcher, films, today, min(own, deadline) if deadline is not None else own, tok)
    expired = expire(today)
    df, counts = build_table(films, today)
    out = site_dir / "film_info.parquet"
    df.write_parquet(out)
    # Complete: nothing was left that this run could fetch (a run without a token never is).
    report = {"as_of": today.isoformat(), "token": tok is not None, "complete": stats["stopped"] is None,
              "fetch": stats,
              "network_requests": fetcher.network_requests, "expired_cache_entries": expired, **counts}
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"  tmdb: hints for {counts['with_details']} of {counts['films']} game films "
          f"({counts['with_tagline']} with a tagline, {counts['with_other_taglines']} with more than one, "
          f"{counts['without_tmdb_id']} with no TMDB id, {counts['details_not_fetched']} not fetched yet); "
          f"{'token set' if tok else 'no ' + TOKEN_ENV + ', nothing fetched from TMDB'}; fetch {stats}; "
          f"{expired} old cache entries deleted")
    return [out]

