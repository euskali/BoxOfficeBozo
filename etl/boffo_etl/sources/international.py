"""International (overseas) grosses, for the film pages' overseas timeline, from the old Box Office
Mojo site's film pages archived in the Wayback Machine.

Box Office Mojo's old site (before October 2019, ``OLD_SITE_END``) gave each film a Foreign tab,
``/movies/?page=intl&id=<legacy id>.htm``: a table of every overseas market with its distributor,
release date, opening weekend, total gross and the date that total was last reported ("As Of", or
"Final"), under a FOREIGN TOTAL row. The FOREIGN TOTAL row linked to the film's overseas weekend
breakdown, ``/movies/?page=intl&country=00&id=<legacy id>.htm``: the same market table (country,
release date, total only) and, below it, every overseas weekend of the run (one table a year): the
weekend's dates (linking to that weekend's overseas chart, ``/intl/weekend/?yr=2009&wk=51``), the
film's rank on it, the weekend gross, the number of territories it played in, the gross to date and
the week number. That is the film's overseas run, as of any weekend.

The Foreign tab is archived for about 10,000 films (a count of the CDX listings in Dec 2026); the
weekend breakdown for fewer (Avatar's 20 times, The Dark Knight's 6, Spider-Man's 3). This step reads both, when archived, for each release with a legacy id:

* stat695data's releases (1982-2016), whose ``source_key`` is the legacy id;
* the weekend step's releases (2017 on) that the worldwide step matched to a row of the old site's
  yearly worldwide chart, which links the film's legacy id (``worldwide.parquet``'s ``mojo_key``).

The new site (2019 on) has no such pages archived in numbers: its per-market release pages are
rarely captured, so films that opened after the old site moved have no overseas timeline here. Their
lifetime grosses by country come from its title pages (``intl_titles.py``, which adds to the markets table).

Two CDX queries per first character of the legacy id list every film's Foreign tab and weekend
breakdown at once (``...movies/?id=s*`` and ``...movies/?country=00&id=s*``, filtered to
``page=intl``: the index keys a URL by its query sorted), about 72 queries. The newest
capture of each page is read (the next one if it isn't readable), and only captures from after the
release's first weekend. Old captures don't change, so each CDX answer and page is fetched once; a
page is cached reduced to what's read (bump ``PARSE_VERSION`` when the parsers change).
Releases are read biggest first under this step's own time budget (``OWN_MINUTES``, or
``BOFFO_INTL_MINUTES`` where set: ``deploy.yml``'s daily scheduled run gives it most of the job, since
at about 13 s a request a 45-minute budget reads only about 115 releases); what's left waits for the
next build. Like the weekend step's release pages, it's a backfill, a batch a build, so
``fetch_status`` doesn't ask for another pass for it: the site is complete without it. Box Office
Mojo itself is never fetched.

Flagged, not fixed: Box Office Mojo's overseas gross to date sometimes goes down from one weekend to
the next (The Dark Knight's, by $2.45 million in November 2008, as a market's estimate was revised).
``checks.py`` lists those runs; the site shows the figures as the page gave them.

Writes, in ``site/public/data/``, ``intl_markets.parquet`` (one row per release per market, with the
FOREIGN TOTAL row as market ``00``) and ``intl_weekends.parquet`` (one row per release per overseas
weekend), and, in ``data/build/``, ``intl_releases.csv`` (each release's status) and
``intl_report.json``.
"""

from __future__ import annotations

import csv
import json
import os
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import polars as pl

from .. import archives, htmltables, paths
from ..archives import Capture
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import stat695
from .bom_pages import _MONTHS, NotAChart, parse_int

MARKETS_TABLE = "intl_markets.parquet"
WEEKENDS_TABLE = "intl_weekends.parquet"
REPORT = "intl_report.json"
RELEASES_CSV = "intl_releases.csv"

TOTAL = "00"  # Box Office Mojo's country code for the FOREIGN TOTAL row and the overseas weekend page
OLD_SITE_END = "20191010"  # the old site's URLs redirect to the new site after this
# With the filters, every film's Foreign tab, and every film's weekend page. The CDX index keys a URL
# by its query sorted, so the weekend pages (country=00&id=…) need a query of their own.
OLD_INTL_PREFIXES = {None: "boxofficemojo.com/movies/?id={c}*", TOTAL: "boxofficemojo.com/movies/?country=00&id={c}*"}
OLD_INTL_FILTERS = ("original:.*page=intl.*", "!original:.*[?&](sort|order)=.*")
MIN_GROSS = 1_000_000  # the releases read: a total of this much or more on our weekend charts
PARSE_VERSION = 1  # bump when the parsers change, so cached captures are read again
CAPTURES_TRIED = 2  # captures read for one page, newest first, until one is readable
OWN_MINUTES = 45  # this step's own time budget a build (the first full read is a few thousand requests)
MINUTES_FLAG = "BOFFO_INTL_MINUTES"  # overrides OWN_MINUTES (the scheduled builds give it more)
LOG_EVERY = 250
EXAMPLES = 20

MARKETS_SCHEMA = {
    "release_id": pl.String,
    "country_code": pl.String,  # Box Office Mojo's code ("UK", "DE"); "00" for the FOREIGN TOTAL row
    "country": pl.String,  # as the page names it ("United Kingdom", "Russia - CIS")
    "distributor": pl.String,  # the market's distributor as the Foreign tab abbreviates it (NULL on the weekend page)
    "release_date": pl.Date,  # NULL when the page gives none, or only a year ("1993")
    "opening": pl.Int64,  # opening weekend gross (NULL where the page has "-" or "n/a")
    "total": pl.Int64,  # total gross reported for the market
    "as_of": pl.Date,  # when that total was last reported (NULL when "Final" or "N/A")
    "is_final": pl.Boolean,  # the page marked the total "Final"
    "page": pl.String,  # "foreign_tab", "weekend_page" or "title_page" (intl_titles.py): the page the row was read from
    "capture_url": pl.String,  # the page as archived (Wayback view URL)
}
WEEKENDS_SCHEMA = {
    "release_id": pl.String,
    "weekend_start": pl.Date,  # the overseas weekend's first day (a Friday, mostly)
    "weekend_end": pl.Date,  # and its last
    "week": pl.Int32,  # Box Office Mojo's week number of the overseas run (1 is the opening)
    "rank": pl.Int32,  # the film's rank on that weekend's overseas chart (NULL where "-")
    "weekend_gross": pl.Int64,
    "territories": pl.Int32,  # territories it played in that weekend
    "to_date": pl.Int64,  # overseas gross to date after the weekend, as the page gave it
    "capture_url": pl.String,
}
RELEASE_COLUMNS = ("release_id", "title", "legacy_id", "first_weekend", "total_gross", "status", "markets",
                   "weekends", "foreign_total", "last_to_date", "tab_url", "weekend_url", "notes")

# Release statuses.
OK = "ok"  # read: its markets (and weekends, if archived) are in the tables
NO_CAPTURE = "no_capture"  # neither page archived before the old site moved
NO_PAGE = "no_page"  # archived, but no capture is a readable page
NOT_FETCHED = "not_fetched"  # out of time: the next pass reads it
ERROR = "error"  # the archive failed (busy or down): the next pass tries again
NOT_CACHED = "not_cached"  # offline and not in data/raw
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)


# --- pages -----------------------------------------------------------------------------------------

@dataclass
class Market:
    country_code: str | None
    country: str
    distributor: str | None = None
    release_date: date | None = None
    opening: int | None = None
    total: int | None = None
    as_of: date | None = None
    is_final: bool = False


@dataclass
class Weekend:
    start: date
    end: date
    week: int | None
    rank: int | None
    gross: int | None
    territories: int | None
    to_date: int | None


_MDY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")
_RANGE = re.compile(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})\s*[-–—]\s*(?:([A-Za-z]{3,9})\.?\s+)?(\d{1,2})")
_COUNTRY = re.compile(r"[?&](?:amp;)?country=([A-Za-z0-9]+)")


def us_date(text: str) -> date | None:
    """'12/17/09' or '12/17/2009' -> a date; '1993', 'N/A', '-' -> None. Two-digit years are 19xx from
    '31' on (the old site's pages are from before 2020)."""
    m = _MDY.match((text or "").strip())
    if not m:
        return None
    month, day, year = int(m[1]), int(m[2]), int(m[3])
    if year < 100:
        year += 2000 if year <= 30 else 1900
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _country_code(cell: htmltables.Cell) -> str | None:
    for href, _text in cell.links:
        m = _COUNTRY.search(href)
        if m:
            return m[1].upper()
    return None


_MARKET_COLUMNS = {"country": ("country",), "distributor": ("dist",), "release_date": ("release date",),
                   "opening": ("opening",), "total": ("total gross",), "as_of": ("as of",)}


def _market_columns(header: list[htmltables.Cell]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for i, c in enumerate(header):
        label = c.text.lower()
        for key, prefixes in _MARKET_COLUMNS.items():
            if key not in cols and any(label.startswith(p) for p in prefixes):
                cols[key] = i
    return cols


def parse_markets(page: htmltables.Page) -> list[Market]:
    """The market table of a Foreign tab or weekend page: FOREIGN TOTAL first (code "00"), then each
    country. NotAChart when the page has none."""
    for table in page.tables:
        rows = [r for r in table.rows if r.cells]
        if not rows:
            continue
        cols = _market_columns(rows[0].cells)
        if not {"country", "total"} <= set(cols) or "weekend breakdown" not in rows[0].cells[cols["country"]].text:
            continue
        out: list[Market] = []
        seen: set[str] = set()
        for r in rows[1:]:
            cells = r.cells
            if len(cells) <= max(cols.values()):
                continue
            name = cells[cols["country"]].text
            if not name or name in seen:
                continue
            seen.add(name)
            code = _country_code(cells[cols["country"]])
            if name.upper() == "FOREIGN TOTAL":
                name, code = "Foreign total", TOTAL

            def text(key: str) -> str:
                return cells[cols[key]].text if key in cols else ""

            as_of = text("as_of")
            out.append(Market(
                country_code=code, country=name,
                distributor=None if text("distributor") in ("", "-") else text("distributor"),
                release_date=us_date(text("release_date")),
                opening=parse_int(text("opening")), total=parse_int(text("total")),
                as_of=us_date(as_of), is_final=as_of.strip().lower() == "final"))
        return out
    raise NotAChart("no market table (not a Foreign tab)")


def weekend_dates(text: str, href: str) -> tuple[date, date] | None:
    """'Dec. 18–20' linking '/intl/weekend/?yr=2009&wk=51' -> (2009-12-18, 2009-12-20). The link's
    year is the weekend's chart year: a week 1 that starts in December began the year before."""
    m = _RANGE.search(text or "")
    q = dict(parse_qsl(urlsplit(href).query))
    if not m or not q.get("yr", "").isdigit():
        return None
    m1 = _MONTHS.get(m[1].lower())
    m2 = _MONTHS.get(m[3].lower()) if m[3] else m1
    if m1 is None or m2 is None:
        return None
    year, week = int(q["yr"]), int(q["wk"]) if q.get("wk", "").isdigit() else None
    if m1 == 12 and week is not None and week <= 2:
        year -= 1
    elif m1 == 1 and week is not None and week >= 52:
        year += 1
    try:
        start = date(year, m1, int(m[2]))
        end = date(year + (1 if m2 < m1 else 0), m2, int(m[4]))
    except ValueError:
        return None
    return (start, end) if timedelta(0) <= end - start <= timedelta(days=6) else None


def parse_weekends(page: htmltables.Page) -> list[Weekend]:
    """The overseas weekends on a film's weekend page (country 00), oldest first. Each year's
    weekends are a table of their own: date, rank, weekend gross, % change, territories, change,
    average, gross to date, week. Rows whose date links to another country's chart are left out."""
    out: dict[date, Weekend] = {}
    for table in page.tables:
        rows = [r for r in table.rows if r.cells]
        if not rows or not rows[0].cells[0].text.lower().startswith("date"):
            continue
        for r in rows[1:]:
            cells = r.cells
            if len(cells) < 9 or not cells[0].links:
                continue
            href = cells[0].links[0][0]
            if "/intl/weekend/" not in href:
                continue
            dates = weekend_dates(cells[0].text, href)
            if dates is None:
                continue
            out.setdefault(dates[0], Weekend(
                start=dates[0], end=dates[1], week=parse_int(cells[8].text), rank=parse_int(cells[1].text),
                gross=parse_int(cells[2].text), territories=parse_int(cells[4].text), to_date=parse_int(cells[7].text)))
    return [out[d] for d in sorted(out)]


def parse_tab(html: str) -> list[Market]:
    """A Foreign tab's markets."""
    return parse_markets(htmltables.parse(html))


def parse_weekend_page(html: str) -> tuple[list[Market], list[Weekend]]:
    """A weekend page's markets and overseas weekends."""
    page = htmltables.parse(html)
    return parse_markets(page), parse_weekends(page)


def _date(d) -> str | None:
    return d.isoformat() if d else None


def _undate(s) -> date | None:
    return date.fromisoformat(s) if s else None


def reduce_tab(body: bytes) -> bytes:
    """What's cached for a Foreign tab capture: its markets, or why it isn't one."""
    try:
        markets = parse_tab(archives.decode_html(body))
    except NotAChart as exc:
        return json.dumps({"ok": False, "error": str(exc)[:300]}).encode("utf-8")
    return json.dumps({"ok": True, "markets": [_market_json(m) for m in markets]}, ensure_ascii=False).encode("utf-8")


def reduce_weekend_page(body: bytes) -> bytes:
    """What's cached for a weekend page capture: its markets and weekends, or why it isn't one."""
    try:
        markets, weekends = parse_weekend_page(archives.decode_html(body))
    except NotAChart as exc:
        return json.dumps({"ok": False, "error": str(exc)[:300]}).encode("utf-8")
    return json.dumps({"ok": True, "markets": [_market_json(m) for m in markets],
                       "weekends": [{"start": _date(w.start), "end": _date(w.end), "week": w.week, "rank": w.rank,
                                     "gross": w.gross, "territories": w.territories, "to_date": w.to_date}
                                    for w in weekends]}, ensure_ascii=False).encode("utf-8")


def _market_json(m: Market) -> dict:
    return {"code": m.country_code, "country": m.country, "distributor": m.distributor,
            "release_date": _date(m.release_date), "opening": m.opening, "total": m.total,
            "as_of": _date(m.as_of), "final": m.is_final}


def _market_from(d: dict) -> Market:
    return Market(country_code=d["code"], country=d["country"], distributor=d["distributor"],
                  release_date=_undate(d["release_date"]), opening=d["opening"], total=d["total"],
                  as_of=_undate(d["as_of"]), is_final=d["final"])


def _weekend_from(d: dict) -> Weekend:
    return Weekend(start=date.fromisoformat(d["start"]), end=date.fromisoformat(d["end"]), week=d["week"],
                   rank=d["rank"], gross=d["gross"], territories=d["territories"], to_date=d["to_date"])


# --- what to read ----------------------------------------------------------------------------------

@dataclass
class Target:
    release_id: str
    title: str | None
    legacy_id: str
    first_weekend: date
    total_gross: int
    status: str = NOT_FETCHED
    markets: list[Market] = field(default_factory=list)
    weekends: list[Weekend] = field(default_factory=list)
    markets_page: str | None = None  # "foreign_tab" or "weekend_page"
    tab_url: str | None = None
    weekend_url: str | None = None
    notes: list[str] = field(default_factory=list)


def targets(releases: pl.DataFrame, snapshots: pl.DataFrame, worldwide: pl.DataFrame | None = None) -> list[Target]:
    """The releases to read, biggest first: those with a legacy id (stat695data's releases, and the
    later ones the worldwide step matched to the old site's yearly worldwide chart) that grossed
    MIN_GROSS or more on our charts. A legacy id is read for one release only (its biggest)."""
    totals = snapshots.group_by("release_id").agg(
        pl.col("total_gross").max().alias("total"), pl.col("weekend_end").min().alias("first"))
    rel = releases.select("release_id", "title", "source_key", "source").join(totals, on="release_id", how="inner")
    legacy: dict[str, str] = {}
    for r in rel.filter(pl.col("source") == stat695.SOURCE).iter_rows(named=True):
        key = (r["source_key"] or "").strip().lower()
        if key and not key.startswith("rl"):
            legacy[r["release_id"]] = key
    if worldwide is not None and worldwide.height:
        ww = worldwide.filter((pl.col("chart") == "year") & pl.col("release_id").is_not_null()
                              & pl.col("mojo_key").is_not_null()
                              & ~pl.col("mojo_key").str.contains(r"^(gr|tt)\d"))
        for r in ww.iter_rows(named=True):
            legacy.setdefault(r["release_id"], r["mojo_key"].strip().lower())
    rel = rel.filter(pl.col("release_id").is_in(list(legacy)) & (pl.col("total") >= MIN_GROSS)) \
        .sort(["total", "release_id"], descending=[True, False])
    out, seen = [], set()
    for r in rel.iter_rows(named=True):
        key = legacy[r["release_id"]]
        if key in seen:
            continue
        seen.add(key)
        out.append(Target(r["release_id"], r["title"], key, r["first"], int(r["total"])))
    return out


def page_key(original: str) -> tuple[str, str | None] | None:
    """(legacy id, None) for an archived Foreign tab URL, (legacy id, "00") for a weekend page,
    else None (another country's page, a sorted view, another tab)."""
    q = dict(parse_qsl(urlsplit(original).query, keep_blank_values=True))
    if q.get("page") != "intl" or set(q) - {"page", "id", "country", "p"}:
        return None
    country = q.get("country") or None
    if country not in (None, TOTAL):
        return None
    film = q.get("id", "").lower()
    return (film.removesuffix(".htm"), country) if film.endswith(".htm") and len(film) > 4 else None


# --- reading the archive ---------------------------------------------------------------------------

class OutOfTime(Exception):
    pass


def _ts(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


@dataclass
class Reader:
    fetcher: Fetcher
    deadline: float
    pages: dict[tuple[str, str | None], dict[str, list[Capture]]] = field(default_factory=dict)
    failed: dict[tuple[str, str | None], FetchError] = field(default_factory=dict)  # failed: not again this run
    cdx_queries: int = 0

    def get(self, url: str, **kwargs) -> Path:
        cached = self.fetcher.is_cached(url)
        if not cached and time.monotonic() > self.deadline:
            raise OutOfTime
        if not cached and "/cdx/" in url:
            self.cdx_queries += 1
        return self.fetcher.fetch(url, **kwargs)

    def captures(self, key: str, country: str | None) -> list[Capture]:
        """Every capture of a film's Foreign tab (country None) or weekend page ("00"), from the CDX
        answer for its id's first character."""
        q = (key[0], country)
        if q in self.failed:
            raise self.failed[q]
        if q not in self.pages:
            url = archives.wayback_cdx_url(OLD_INTL_PREFIXES[country].format(c=key[0]), to=OLD_SITE_END,
                                           filters=OLD_INTL_FILTERS)
            found: dict[str, list[Capture]] = defaultdict(list)
            try:
                caps = archives.parse_wayback_cdx(
                    self.get(url, suffix=".json", validate=archives.validate_wayback_cdx).read_bytes())
            except FetchError as exc:
                if not isinstance(exc, FetchDisabledError):
                    self.failed[q] = exc
                raise
            for cap in caps:
                k = page_key(cap.original)
                if k is not None and k[1] == country:
                    found[k[0]].append(cap)
            self.pages[q] = dict(found)
        return self.pages[q].get(key, [])

    def read(self, url: str, reduce) -> dict:
        return json.loads(self.get(url, suffix=".json", reduce=reduce).read_bytes())


def _candidates(caps: list[Capture], t: Target) -> list[Capture]:
    seen: set[str] = set()
    out = []
    for c in sorted(caps, key=lambda c: (c.timestamp, c.original), reverse=True):
        if c.status not in (None, 200) or not c.is_html or c.ts14 in seen or c.timestamp < _ts(t.first_weekend):
            continue
        seen.add(c.ts14)
        out.append(c)
    return out


def _read_page(reader: Reader, t: Target, caps: list[Capture], reduce, what: str
               ) -> tuple[tuple[dict, Capture] | None, bool]:
    """The newest readable capture's cached reading, or None (t.notes say why), and whether the
    archive was too busy to serve a capture. Raises OutOfTime and FetchDisabledError."""
    busy = False
    for c in _candidates(caps, t)[:CAPTURES_TRIED]:
        try:
            doc = reader.read(f"{archives.wayback_raw_url(c)}#parse{PARSE_VERSION}", reduce)
        except (OutOfTime, FetchDisabledError):
            raise
        except FetchError as exc:  # out of retries (busy or down), or a 404: on to the next
            busy = busy or exc.transient
            t.notes.append(f"{what} {c.ts14}: {exc}"[:200])
            continue
        if doc.get("ok"):
            return (doc, c), busy
        t.notes.append(f"{what} {c.ts14}: {doc.get('error')}"[:200])
    return None, busy


def read_release(reader: Reader, t: Target) -> None:
    """Read one release's markets and overseas weekends; sets t.status. Raises OutOfTime (nothing
    kept) and FetchError (the CDX answer couldn't be had)."""
    tab_caps = reader.captures(t.legacy_id, None)
    wk_caps = reader.captures(t.legacy_id, TOTAL)
    if not _candidates(tab_caps, t) and not _candidates(wk_caps, t):
        t.status = NO_CAPTURE
        return
    tab, busy_tab = _read_page(reader, t, tab_caps, reduce_tab, "tab")
    wk, busy_wk = _read_page(reader, t, wk_caps, reduce_weekend_page, "weekends")
    if tab:
        t.markets = [_market_from(m) for m in tab[0]["markets"]]
        t.markets_page, t.tab_url = "foreign_tab", archives.wayback_view_url(tab[1])
    if wk:
        t.weekends = [_weekend_from(w) for w in wk[0]["weekends"]]
        t.weekend_url = archives.wayback_view_url(wk[1])
        if not t.markets:
            t.markets = [_market_from(m) for m in wk[0]["markets"]]
            t.markets_page = "weekend_page"
    if busy_tab or busy_wk:
        # A page the archive was too busy to serve: read the release again next pass, whole.
        t.status, t.markets, t.weekends = ERROR, [], []
    elif t.markets or t.weekends:
        t.status = OK
    else:
        t.status = NO_PAGE


# --- the step --------------------------------------------------------------------------------------

def own_minutes() -> float:
    """This step's time budget: BOFFO_INTL_MINUTES if it's a number above 0, else OWN_MINUTES. The
    build's own deadline (BOFFO_BUILD_MINUTES) still bounds it."""
    try:
        minutes = float(os.environ.get(MINUTES_FLAG, ""))
    except ValueError:
        return OWN_MINUTES
    return minutes if minutes > 0 else OWN_MINUTES


def run(fetcher: Fetcher | None = None, deadline: float | None = None, log=print) -> list[Path]:
    """Build step, after the releases, snapshots and worldwide tables are published: read each
    release's overseas markets and weekends (fetching what's missing), write the tables and reports."""
    fetcher = fetcher or default_fetcher
    started = time.monotonic()
    own = started + own_minutes() * 60
    deadline = own if deadline is None else min(own, deadline)
    site = paths.site_data()
    if not (site / "releases.parquet").is_file() or not (site / "snapshots.parquet").is_file():
        return []
    ww_path = site / "worldwide.parquet"
    todo = targets(pl.read_parquet(site / "releases.parquet"), pl.read_parquet(site / "snapshots.parquet"),
                   pl.read_parquet(ww_path) if ww_path.is_file() else None)
    reader = Reader(fetcher, deadline)
    requests_before = fetcher.network_requests
    stopped = None
    for i, t in enumerate(todo, 1):
        try:
            read_release(reader, t)
        except OutOfTime:
            stopped, t.status, t.markets, t.weekends = "time budget", NOT_FETCHED, [], []
        except FetchDisabledError:
            t.status, t.markets, t.weekends = NOT_CACHED, [], []
        except FetchError as exc:  # the CDX answer couldn't be read: busy, down, or an outage page
            t.status, t.markets, t.weekends = ERROR, [], []
            t.notes.append(f"CDX: {exc}"[:200])
        if i % LOG_EVERY == 0 or i == len(todo):
            log(f"  intl: {i}/{len(todo)} releases, {dict(Counter(x.status for x in todo[:i]))}, "
                f"{fetcher.network_requests - requests_before} requests, {(time.monotonic() - started) / 60:.1f} min")
    if todo and all(t.status == NOT_CACHED for t in todo):
        raise FetchDisabledError("no archived Foreign tab is cached in data/raw/ (data is fetched in CI)")

    markets = pl.DataFrame([{"release_id": t.release_id, "country_code": m.country_code, "country": m.country,
                             "distributor": m.distributor, "release_date": m.release_date, "opening": m.opening,
                             "total": m.total, "as_of": m.as_of, "is_final": m.is_final, "page": t.markets_page,
                             "capture_url": t.tab_url if t.markets_page == "foreign_tab" else t.weekend_url}
                            for t in todo for m in t.markets], schema=MARKETS_SCHEMA).sort("release_id")
    weekends = pl.DataFrame([{"release_id": t.release_id, "weekend_start": w.start, "weekend_end": w.end,
                              "week": w.week, "rank": w.rank, "weekend_gross": w.gross, "territories": w.territories,
                              "to_date": w.to_date, "capture_url": t.weekend_url}
                             for t in todo for w in t.weekends], schema=WEEKENDS_SCHEMA).sort("release_id", "weekend_start")
    out_markets, out_weekends = site / MARKETS_TABLE, site / WEEKENDS_TABLE
    markets.write_parquet(out_markets)
    weekends.write_parquet(out_weekends)
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    write_releases(todo, build_dir / RELEASES_CSV)
    report = make_report(todo, stopped=stopped, cdx_queries=reader.cdx_queries,
                         requests=fetcher.network_requests - requests_before,
                         minutes=(time.monotonic() - started) / 60)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    log(f"  intl: {report['read']} of {report['releases']} releases read ({report['with_weekends']} with overseas "
        f"weekends) {report['statuses']}; {report['cdx_queries']} CDX queries, {report['requests']} requests in "
        f"{report['minutes']} min" + (f"; stopped: {stopped}" if stopped else ""))
    return [out_markets, out_weekends]


def _foreign_total(t: Target) -> int | None:
    return next((m.total for m in t.markets if m.country_code == TOTAL), None)


def write_releases(todo: list[Target], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(RELEASE_COLUMNS)
        for t in todo:
            last = t.weekends[-1].to_date if t.weekends else None
            total = _foreign_total(t)
            w.writerow([t.release_id, t.title or "", t.legacy_id, t.first_weekend.isoformat(), t.total_gross,
                        t.status, sum(1 for m in t.markets if m.country_code != TOTAL), len(t.weekends),
                        "" if total is None else total, "" if last is None else last, t.tab_url or "",
                        t.weekend_url or "", " | ".join(t.notes)])


def make_report(todo: list[Target], *, stopped: str | None, cdx_queries: int, requests: int, minutes: float) -> dict:
    statuses = Counter(t.status for t in todo)
    by_year: dict[int, Counter] = defaultdict(Counter)
    for t in todo:
        by_year[t.first_weekend.year][t.status if t.status != OK else ("weekends" if t.weekends else "markets")] += 1
    missing = [t for t in todo if t.status in (NO_CAPTURE, NO_PAGE)]
    return {
        "releases": len(todo),
        "read": statuses.get(OK, 0),
        "with_weekends": sum(1 for t in todo if t.weekends),
        "statuses": dict(statuses),
        "markets": sum(len(t.markets) for t in todo),
        "weekends": sum(len(t.weekends) for t in todo),
        "missing_examples": [{"release_id": t.release_id, "title": t.title, "legacy_id": t.legacy_id,
                              "status": t.status, "total_gross": t.total_gross} for t in missing[:EXAMPLES]],
        "by_year": {str(y): dict(c) for y, c in sorted(by_year.items())},
        "first_unfetched": next((t.release_id for t in todo if t.status in RETRY), None),
        "unfetched": sum(1 for t in todo if t.status in RETRY),
        # Complete: nothing left that another pass could fetch (pages never archived don't count).
        "complete": not any(t.status in RETRY for t in todo),
        "stopped": stopped,
        "cdx_queries": cdx_queries,
        "requests": requests,
        "minutes": round(minutes, 1),
    }
