"""Lifetime overseas grosses by country, for the films with no Foreign tab, from Box Office Mojo's
title pages archived in the Wayback Machine.

The old site's Foreign tabs (``international.py``) stop when that site moved in October 2019, and
were never archived for some earlier films. The new site has a page for each film, ``/title/tt…/``
(keyed by IMDb id), that gives its lifetime gross in each market. It comes in two layouts:

* a film released once: a table a region (Area, Release Date, Opening, Gross);
* a film released more than once: a By Release table, then a table a region with each area's number
  of releases and Lifetime Gross, every run together, with no dates or openings.

Both have the film's International total in the summary box. These are totals as of the day the page
was archived, not a weekend-by-weekend run.

For each film (one IMDb id) with a release of MIN_GROSS or more on our charts and no row in
``intl_markets.parquet``, this step reads the newest readable capture from after the film opened, and
adds its markets to that table: ``page`` "title_page", ``as_of`` the capture's date, on the film's
biggest release, with the International total as market ``00``. A film with a Foreign tab keeps it:
nothing is overwritten. Box Office Mojo itself is never fetched.

Films that opened after the old site moved are read first, then the older ones, biggest first, two
requests a film. Old captures don't change, so each answer and page is fetched once (a page is cached
reduced to what's read; bump ``PARSE_VERSION`` when the parser changes). A film that opened in the
last ``RECENT`` is looked up again each month, since its newest capture may be from mid-run; until
this month's answer is in, the last one stands. Like the Foreign tabs it's a backfill, a batch a
build under the same time budget (``BOFFO_INTL_MINUTES``), so ``fetch_status`` doesn't ask for
another pass for it.

Writes ``intl_markets.parquet`` again, and in ``data/build/`` ``intl_titles.csv`` (each film's
status) and ``intl_titles_report.json``.
"""

from __future__ import annotations

import csv
import json
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from .. import archives, htmltables, paths
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import first_runs
from . import international as intl
from .first_runs import NotAPage, OutOfTime, money
from .international import TOTAL, Market

REPORT = "intl_titles_report.json"
TITLES_CSV = "intl_titles.csv"
PAGE = "title_page"  # intl_markets.page of the rows this step adds

OLD_SITE_MOVED = date(2019, 10, 10)
RECENT = timedelta(days=730)  # a film this new is looked up again each month
MONTHS_BACK = 12  # past months' answers that can stand in until this month's is read
CAPTURES_TRIED = 3
PARSE_VERSION = 1
MISMATCH = 0.05  # markets adding up to this much more than the International total are reported
LOG_EVERY = 250
EXAMPLES = 20

OK = "ok"  # read: its markets are in the table
NO_OVERSEAS = "no_overseas"  # read: the page has no gross outside the US and Canada
NO_CAPTURE = "no_capture"  # never archived since the film opened
NO_PAGE = "no_page"  # archived, but no capture tried is a title page
NOT_FETCHED = "not_fetched"  # out of time: the next build reads it
ERROR = "error"  # the archive failed (busy or down): the next build tries again
NOT_CACHED = "not_cached"  # offline and not in data/raw
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)


# --- the page ----------------------------------------------------------------------------------------

_INTERNATIONAL = re.compile(r">\s*International\s*\(.*?<br\s*/?>(.*?)</div>", re.S)
_DATE = re.compile(r"^([A-Z][a-z]{2}) (\d{1,2}), (\d{4})$")


def page_date(text: str) -> date | None:
    """'Jul 21, 2023' -> a date; anything less exact ('2023', '–') -> None."""
    if not _DATE.match(text.strip()):
        return None
    try:
        return datetime.strptime(text.strip(), "%b %d, %Y").date()
    except ValueError:
        return None


def parse_title_page(html: str) -> list[Market]:
    """A title page's overseas markets: the International total first (code "00"), then each area but
    Domestic, as the page orders them. Empty when the film has no overseas gross. An area listed
    twice (two releases there) is added up, with its first release's date and opening."""
    page = htmltables.parse(html)
    if not page.title.endswith("Box Office Mojo") or not any(tag == "h1" for tag, _ in page.headings):
        raise NotAPage(f"not a title page (title {page.title!r})")
    summary = _INTERNATIONAL.search(html)
    if summary is None:
        raise NotAPage("no International figure in the summary")
    total = money(htmltables.squash(re.sub(r"<[^>]+>", " ", summary[1])))
    areas: dict[str, Market] = {}
    for table in page.tables:
        names = [c.text for c in table.rows[0].cells] if table.rows else []
        if names[:1] == ["Area"] and "Gross" in names:
            at_gross, at_date, at_open = (names.index(n) if n in names else None
                                          for n in ("Gross", "Release Date", "Opening"))
        elif "Lifetime Gross" in names and "# Releases" in names:
            at_gross, at_date, at_open = names.index("Lifetime Gross"), None, None
        else:
            continue
        for r in table.rows[1:]:
            cells = [c.text for c in r.cells]
            if len(cells) < len(names) or not cells[0] or cells[0] == "Domestic":
                continue
            gross = money(cells[at_gross])
            if gross is None:
                continue
            m = Market(country_code=None, country=cells[0], total=gross,
                       release_date=page_date(cells[at_date]) if at_date is not None else None,
                       opening=money(cells[at_open]) if at_open is not None else None)
            had = areas.get(m.country)
            if had is not None:
                first = min((had, m), key=lambda x: x.release_date or date.max)
                m = Market(country_code=None, country=m.country, total=had.total + m.total,
                           release_date=first.release_date, opening=first.opening)
            areas[m.country] = m
    out = list(areas.values())
    if total is not None:
        out.insert(0, Market(country_code=TOTAL, country="Foreign total", total=total))
    return out


def reduce(body: bytes) -> bytes:
    """What's cached for a capture: its overseas markets, or why it isn't a title page."""
    try:
        doc = {"ok": True, "markets": [intl._market_json(m) for m in parse_title_page(archives.decode_html(body))]}
    except NotAPage as exc:
        doc = {"ok": False, "error": str(exc)[:300]}
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


# --- which films -------------------------------------------------------------------------------------

@dataclass
class Film:
    title_id: str
    title: str | None
    release_id: str  # the film's biggest release, which the rows go on
    first_weekend: date  # its earliest release's first weekend chart
    total_gross: int
    status: str = NOT_FETCHED
    markets: list[Market] = field(default_factory=list)
    captured: date | None = None
    capture_url: str | None = None
    notes: list[str] = field(default_factory=list)


def targets(releases: pl.DataFrame, snapshots: pl.DataFrame, markets: pl.DataFrame) -> list[Film]:
    """The films to read: an IMDb id, a release that grossed MIN_GROSS or more on our charts, and no
    overseas market from a Foreign tab. Films that opened after the old site moved first, then the
    older ones, biggest first."""
    totals = snapshots.group_by("release_id").agg(
        pl.col("total_gross").max().alias("total"), pl.col("weekend_end").min().alias("first"))
    rel = releases.select("release_id", "title_id", "title").join(totals, on="release_id", how="inner")
    have = rel.join(markets.select("release_id").unique(), on="release_id", how="semi")["title_id"].to_list()
    rel = (rel.filter(pl.col("title_id").str.starts_with("tt") & ~pl.col("title_id").is_in(have))
           .sort(["total", "release_id"], descending=[True, False], nulls_last=True)
           .group_by("title_id", maintain_order=True)
           .agg(pl.col("release_id").first(), pl.col("title").first(), pl.col("total").first(), pl.col("first").min())
           .filter(pl.col("total") >= intl.MIN_GROSS))
    films = [Film(r["title_id"], r["title"], r["release_id"], r["first"], int(r["total"]))
             for r in rel.iter_rows(named=True)]
    return sorted(films, key=lambda f: (f.first_weekend < OLD_SITE_MOVED, -f.total_gross, f.title_id))


def cdx_urls(film: Film, today: date) -> list[str]:
    """The CDX queries that can answer for a film: the one to ask now, then those that stand in for it
    if they're cached. A recent film's query names the month, so it's asked again each month."""
    url = first_runs.TITLE_URL.format(tt=film.title_id)
    months, m = [], today.replace(day=1)
    for _ in range(MONTHS_BACK + 1):
        months.append(archives.wayback_cdx_url(url, to=m.strftime("%Y%m")))
        m = (m - timedelta(days=1)).replace(day=1)
    if today - film.first_weekend <= RECENT:
        return months
    return [archives.wayback_cdx_url(url), *months]


# --- reading the archive -----------------------------------------------------------------------------

def _read(fetcher: Fetcher, film: Film, cdx: str, deadline: float) -> None:
    """Read the film from one CDX answer; sets its status. Raises OutOfTime, FetchDisabledError, and
    FetchError when the answer couldn't be had."""
    def get(url: str, **kwargs) -> bytes:
        if time.monotonic() > deadline and not fetcher.is_cached(url, suffix=".json"):
            raise OutOfTime
        return fetcher.fetch(url, **kwargs).read_bytes()

    opened = datetime(film.first_weekend.year, film.first_weekend.month, film.first_weekend.day, tzinfo=timezone.utc)
    answer = archives.parse_wayback_cdx(get(cdx, suffix=".json", validate=archives.validate_wayback_cdx))
    captures = sorted((c for c in answer if c.status in (None, 200) and c.is_html and c.timestamp >= opened),
                      key=lambda c: c.timestamp, reverse=True)
    if not captures:
        film.status = NO_CAPTURE
        return
    busy = False
    for c in captures[:CAPTURES_TRIED]:
        try:
            doc = json.loads(get(f"{archives.wayback_raw_url(c)}#intltitle{PARSE_VERSION}", suffix=".json",
                                 reduce=reduce))
        except FetchDisabledError:
            raise
        except FetchError as exc:  # busy or down, or a 404: on to the next
            busy = busy or exc.transient
            film.notes.append(f"{c.ts14}: {exc}"[:200])
            continue
        if doc.get("ok"):
            film.markets = [intl._market_from(m) for m in doc["markets"]]
            film.captured, film.capture_url = c.timestamp.date(), archives.wayback_view_url(c)
            film.status = OK if film.markets else NO_OVERSEAS
            return
        film.notes.append(f"{c.ts14}: {doc.get('error')}"[:200])
    film.status = ERROR if busy else NO_PAGE


def read_film(fetcher: Fetcher, film: Film, deadline: float, today: date) -> None:
    """Read a film's newest title page. When this month's can't be had, the last month's cached
    answer stands; the film's status says it's still to read only when there's none."""
    problem: str | None = None
    for i, cdx in enumerate(cdx_urls(film, today)):
        if i and not fetcher.is_cached(cdx, suffix=".json"):
            continue
        try:
            _read(fetcher, film, cdx, deadline)
        except OutOfTime:
            film.status = NOT_FETCHED
        except FetchDisabledError:
            film.status = NOT_CACHED
        except FetchError as exc:
            film.status = ERROR
            film.notes.append(f"CDX: {exc}"[:200])
        if film.status not in RETRY:
            return
        problem = problem or film.status
    film.status = problem or film.status


# --- the step ----------------------------------------------------------------------------------------

def run(fetcher: Fetcher | None = None, deadline: float | None = None, today: date | None = None,
        log=print) -> list[Path]:
    """Build step, after the Foreign tabs: read the title pages of the films without one (fetching
    what's missing), add their markets to intl_markets.parquet, and write the reports."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    started = time.monotonic()
    own = started + intl.own_minutes() * 60
    deadline = own if deadline is None else min(own, deadline)
    site = paths.site_data()
    if not (site / "releases.parquet").is_file() or not (site / "snapshots.parquet").is_file():
        return []
    out = site / intl.MARKETS_TABLE
    tabs = (pl.read_parquet(out).filter(pl.col("page") != PAGE) if out.is_file()
            else pl.DataFrame(schema=intl.MARKETS_SCHEMA))
    films = targets(pl.read_parquet(site / "releases.parquet"), pl.read_parquet(site / "snapshots.parquet"), tabs)
    if not films and not out.is_file():
        return []
    requests_before = fetcher.network_requests
    for i, film in enumerate(films, 1):
        read_film(fetcher, film, deadline, today)
        if i % LOG_EVERY == 0 or i == len(films):
            log(f"  intl_titles: {i}/{len(films)} films, {dict(Counter(f.status for f in films[:i]))}, "
                f"{fetcher.network_requests - requests_before} requests, {(time.monotonic() - started) / 60:.1f} min")
    if films and all(f.status == NOT_CACHED for f in films):
        raise FetchDisabledError("no archived title page is cached in data/raw/ (data is fetched in CI)")

    rows = pl.DataFrame([{"release_id": f.release_id, "country_code": m.country_code, "country": m.country,
                          "distributor": None, "release_date": m.release_date, "opening": m.opening,
                          "total": m.total, "as_of": f.captured, "is_final": False, "page": PAGE,
                          "capture_url": f.capture_url} for f in films for m in f.markets], schema=intl.MARKETS_SCHEMA)
    pl.concat([tabs, rows]).sort("release_id", maintain_order=True).write_parquet(out)
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    write_films(films, build_dir / TITLES_CSV)
    report = make_report(films, requests=fetcher.network_requests - requests_before,
                         minutes=(time.monotonic() - started) / 60)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    log(f"  intl_titles: {report['read']} of {report['films']} films have overseas markets {report['statuses']}; "
        f"{report['requests']} requests in {report['minutes']} min")
    return [out]


def _totals(film: Film) -> tuple[int | None, int]:
    """The International total, and what the markets add up to."""
    return (next((m.total for m in film.markets if m.country_code == TOTAL), None),
            sum(m.total or 0 for m in film.markets if m.country_code != TOTAL))


def write_films(films: list[Film], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(("title_id", "title", "release_id", "first_weekend", "total_gross", "status", "markets",
                    "foreign_total", "captured", "capture_url", "notes"))
        for f in films:
            total, _ = _totals(f)
            w.writerow([f.title_id, f.title or "", f.release_id, f.first_weekend.isoformat(), f.total_gross, f.status,
                        sum(1 for m in f.markets if m.country_code != TOTAL), "" if total is None else total,
                        f.captured or "", f.capture_url or "", " | ".join(f.notes)])


def make_report(films: list[Film], *, requests: int, minutes: float) -> dict:
    by_year: dict[int, Counter] = defaultdict(Counter)
    for f in films:
        by_year[f.first_weekend.year][f.status] += 1
    over = []
    for f in films:
        total, parts = _totals(f)
        if total is not None and parts > total * (1 + MISMATCH):
            over.append({"title_id": f.title_id, "title": f.title, "foreign_total": total, "markets": parts})
    return {
        "films": len(films),
        "read": sum(1 for f in films if f.status == OK),
        "statuses": dict(Counter(f.status for f in films)),
        "markets": sum(len(f.markets) for f in films),
        "by_year": {str(y): dict(c) for y, c in sorted(by_year.items())},
        "no_page_examples": [{"title_id": f.title_id, "title": f.title}
                             for f in films if f.status == NO_PAGE][:EXAMPLES],
        "over_total": over,
        "unfetched": sum(1 for f in films if f.status in RETRY),
        "first_unfetched": next((f.title_id for f in films if f.status in RETRY), None),
        "requests": requests,
        "minutes": round(minutes, 1),
    }
