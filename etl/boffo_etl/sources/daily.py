"""Daily grosses, for the daily record charts, from Box Office Mojo pages archived in the Wayback Machine.

Box Office Mojo's daily figures are complete from 2002: before that only some distributors reported
them (a 2001 daily chart lists two of that weekend's top ten). So this step reads the releases that
opened in 2002 or later (``DAILY_FROM``) and grossed ``MIN_GROSS`` or more, one archived page per
release with its whole daily run:

* stat695data's releases (2002-2016): the old site's Daily tab of a film's page,
  ``/movies/?page=daily&id=<legacy id>.htm`` (or its ``&view=chart`` form), captured before the old
  site moved (``OLD_SITE_END``). One CDX query per first character of the legacy id lists every
  film's Daily tab at once (``...movies/?id=s*`` filtered to ``page=daily``), about 36 queries for
  3,000 films. The tab is a calendar (one cell a day: rank, gross, change, theaters / average, gross
  to date / day number) or, in its chart view, a table; both are read.
* The weekend step's releases (2017 on): the new site's release page, ``/release/rl…/``, whose main
  table is the domestic daily run (date, rank, daily gross, theaters, gross to date, day number,
  estimated). The weekend step already looks these pages up for IMDb ids (the same CDX URL and
  capture, so they come from the cache). A release whose newest capture is from before its last
  weekend on our charts was captured mid-run: the archive is asked again for captures since then,
  once a month (``REASK_PER_RUN`` a build at most).

A page lists the days of the whole Box Office Mojo release, which can be more than the release
read: an old film's original release that charted again (Shrek's, on a weekend chart in December
2024) has a release page listing its days from 2001 on. So the days are split into runs at gaps of
``RUN_GAP`` or more, and only the runs that overlap the release's own weekend charts are kept; a
page with no such run is ``other_run``.

Box Office Mojo itself is never fetched. Old captures don't change, so each CDX answer and page is
fetched once. Releases are read biggest first under this step's own time budget (``OWN_MINUTES``);
what's left waits for the next pass (``fetch_status``).

Writes ``site/public/data/daily.parquet`` (one row per release per day, with the capture it was read
from) and, in ``data/build/``, ``daily_releases.csv`` (each release's status, for the checks) and
``daily_report.json``. A page captured before its run ended gives the days up to then: such a
release is listed as not ``complete``.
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
from urllib.parse import parse_qsl, urlsplit

import polars as pl

from .. import archives, htmltables, paths
from ..archives import Capture
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import stat695
from .bom_pages import _MONTHS, NotAChart, parse_int

TABLE = "daily.parquet"
REPORT = "daily_report.json"
RELEASES_CSV = "daily_releases.csv"

DAILY_FROM = date(2002, 1, 1)  # Box Office Mojo's daily figures are complete from here
MIN_GROSS = 1_000_000  # the releases read: a total of this much or more on our weekend charts
OLD_SITE_END = "20191010"  # the old site's URLs redirect to the new site after this
OLD_DAILY_PREFIX = "boxofficemojo.com/movies/?id={c}*"  # with the filters, every film's Daily tab
OLD_DAILY_FILTERS = ("original:.*page=daily.*", "!original:.*[?&](sort|order)=.*")
OLD_DAILY_URL = "http://www.boxofficemojo.com/movies/?page=daily&id={key}.htm"
RELEASE_URL = "https://www.boxofficemojo.com/release/{rl}/"  # as bom_weekend.RELEASE_URL: one cache entry
CAPTURES_TRIED = 2  # captures read for one release, newest first, until one is a daily page
AFTER_RUN = timedelta(days=8)  # a capture this long after the release's last weekend has its whole run
RUN_GAP = timedelta(days=60)  # days this far apart are two runs of a film (a page can list both)
RUN_SLACK = timedelta(days=10)  # a run this close to the release's weekend charts is the release's own
REASK_PER_RUN = 150  # CDX lookups a build for newer captures of releases captured mid-run
OWN_MINUTES = 240  # this step's own time budget a build (the first full read is about 3,000 requests)
LOG_EVERY = 250
EXAMPLES = 20

SCHEMA = {
    "release_id": pl.String,
    "day": pl.Date,
    "day_num": pl.Int32,  # Box Office Mojo's day number: 1 is the opening day
    "gross": pl.Int64,  # that day's gross
    "theaters": pl.Int32,
    "to_date": pl.Int64,  # the release's gross to date after that day
    "rank": pl.Int32,  # its rank on that day's chart
    "is_estimate": pl.Boolean,  # the new site's "Estimated" flag (the old site's pages have none)
    "label": pl.String,  # the new site's note on the day ("Christmas Day")
    "source": pl.String,  # "release_page" (new site) or "old_daily" (old site's Daily tab)
    "capture_url": pl.String,  # the page as archived (Wayback view URL)
}
RELEASE_COLUMNS = ("release_id", "title", "source_key", "page", "first_weekend", "last_weekend", "total_gross",
                   "status", "days", "first_day", "last_day", "last_to_date", "complete", "capture_url", "notes")

# Release statuses.
OK = "ok"  # read: its days are in the table
NO_DATA = "no_data"  # its Daily tab is archived but lists no days
NO_CAPTURE = "no_capture"  # never archived (before the old site moved, for an old page)
NO_PAGE = "no_page"  # archived, but no capture is a readable daily page
OTHER_RUN = "other_run"  # its page lists only the days of another run of the film, none of this one's
NOT_FETCHED = "not_fetched"  # out of time: the next pass reads it
ERROR = "error"  # the archive failed (busy or down): the next pass tries again
NOT_CACHED = "not_cached"  # offline and not in data/raw
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)  # another pass may still read these


# --- pages -----------------------------------------------------------------------------------------

@dataclass
class DayRow:
    day: date
    gross: int | None
    theaters: int | None = None
    to_date: int | None = None
    day_num: int | None = None
    rank: int | None = None
    is_estimate: bool | None = None
    label: str | None = None


_ISO_DAY = re.compile(r"/date/(\d{4})-(\d{2})-(\d{2})")
_US_DAY = re.compile(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),\s+(\d{4})")
_SORTDATE = re.compile(r"sortdate=(\d{4})-(\d{2})-(\d{2})")


def _us_day(text: str) -> date | None:
    """'Dec 15, 2017', 'Aug. 6, 1999', 'Sept. 3, 2002' -> a date."""
    m = _US_DAY.search(text or "")
    if not m or m[1].lower() not in _MONTHS:
        return None
    try:
        return date(int(m[3]), _MONTHS[m[1].lower()], int(m[2]))
    except ValueError:
        return None


def _bool(text: str) -> bool | None:
    t = (text or "").strip().lower()
    return True if t == "true" else False if t == "false" else None


def _columns(header: list[htmltables.Cell], wanted: dict[str, tuple[str, ...]]) -> dict[str, int]:
    """Column index of each wanted field, by its header's title attribute or text (colspans expanded)."""
    labels: list[str] = []
    for c in header:
        label = (c.titles[0] if c.titles else c.text).strip().lower()
        labels += [label] * c.colspan
    out: dict[str, int] = {}
    for name, options in wanted.items():
        for opt in options:
            hit = next((i for i, lab in enumerate(labels) if lab == opt.lower()), None)
            if hit is None:
                hit = next((i for i, lab in enumerate(labels) if lab.startswith(opt.lower())), None)
            if hit is not None:
                out[name] = hit
                break
    return out


RELEASE_COLUMNS_WANTED = {
    "date": ("Date",),
    "rank": ("Rank",),
    "gross": ("Daily Gross", "Daily"),
    "theaters": ("Number of Theaters", "Theaters"),
    "to_date": ("Gross To Date", "To Date"),
    "day_num": ("Day",),
    "is_estimate": ("Estimated",),
}


def parse_release_daily(html: str) -> list[DayRow]:
    """The daily run on a new-site release page (``/release/rl…/``): its table with a Daily and a
    To Date column. Raises NotAChart when there's no such table (an error page, say)."""
    page = htmltables.parse(html)
    for table in page.tables:
        rows = [r for r in table.rows if r.cells]
        if not rows or not all(c.tag == "th" for c in rows[0].cells):
            continue
        cols = _columns(rows[0].cells, RELEASE_COLUMNS_WANTED)
        if not {"date", "gross", "to_date"} <= set(cols):
            continue
        out: list[DayRow] = []
        for r in rows[1:]:
            cells = r.cells
            if len(cells) <= max(cols.values()):
                continue
            dcell = cells[cols["date"]]
            m = next((m for href, _ in dcell.links if (m := _ISO_DAY.search(href))), None)
            day = date(int(m[1]), int(m[2]), int(m[3])) if m else _us_day(dcell.text)
            if day is None:
                continue

            def val(name: str) -> int | None:
                return parse_int(cells[cols[name]].text) if name in cols else None

            out.append(DayRow(day=day, gross=val("gross"), theaters=val("theaters"), to_date=val("to_date"),
                              day_num=val("day_num"), rank=val("rank"),
                              is_estimate=_bool(cells[cols["is_estimate"]].text) if "is_estimate" in cols else None,
                              label=dcell.secondary or None))
        return out
    raise NotAChart("no daily table on the release page")


OLD_CHART_WANTED = {
    "date": ("Date",),
    "rank": ("Rank",),
    "gross": ("Gross",),
    "theaters": ("Theaters",),
    "to_date": ("Gross-to-Date",),
    "day_num": ("Day #",),
}
_MONTH_HEAD = re.compile(r"<b>\s*([A-Za-z]{3,9})\s+(\d{4})\s*</b>", re.I)
_CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_TO_DATE = re.compile(r"\$([\d,]+)\s*/\s*(\d+)")
_THEATERS = re.compile(r"(?<![\d,$])([\d,]+)\s*/\s*\$[\d,]+")
_DAILY_FONT = re.compile(r"<font[^>]*color=\"?#000080\"?[^>]*>\s*\$([\d,]+)", re.I)
_RANK_FONT = re.compile(r"<font[^>]*color=\"?#008000\"?[^>]*>\s*(\d+)", re.I)
_MONEY = re.compile(r"\$([\d,]+)")
_LEAD_INT = re.compile(r"^\s*(\d{1,2})\b")


def _text(fragment: str) -> str:
    return htmltables.squash(_TAG.sub(" ", fragment).replace("&nbsp;", " ").replace("&#160;", " "))


def _num(s: str | None) -> int | None:
    return int(s.replace(",", "")) if s else None


def parse_old_daily(html: str) -> list[DayRow]:
    """The days on an old-site film page's Daily tab, in its chart view (a table) or its calendar
    view (a month at a time, one cell a day). An empty list when the tab lists no days (Box Office
    Mojo had no daily figures for the film); NotAChart when the page isn't a Daily tab at all."""
    if not re.search(r"page=daily|DAILY BREAKDOWN|CALENDAR VIEW", html, re.I):
        raise NotAChart("not a Daily tab")
    page = htmltables.parse(html)
    for table in page.tables:
        rows = [r for r in table.rows if r.cells]
        for i, r in enumerate(rows[:3]):
            cols = _columns(r.cells, OLD_CHART_WANTED)
            if {"date", "gross", "to_date"} <= set(cols):
                out = []
                for d in rows[i + 1:]:
                    cells = d.cells
                    if len(cells) <= max(cols.values()):
                        continue
                    day = _us_day(cells[cols["date"]].text)
                    if day is None:
                        continue
                    out.append(DayRow(day=day, gross=parse_int(cells[cols["gross"]].text),
                                      theaters=parse_int(cells[cols["theaters"]].text) if "theaters" in cols else None,
                                      to_date=parse_int(cells[cols["to_date"]].text),
                                      day_num=parse_int(cells[cols["day_num"]].text) if "day_num" in cols else None,
                                      rank=parse_int(cells[cols["rank"]].text) if "rank" in cols else None))
                return out
    return _parse_calendar(html)


def _parse_calendar(html: str) -> list[DayRow]:
    heads = [(m.start(), m.end(), _MONTHS.get(m[1].lower()), int(m[2])) for m in _MONTH_HEAD.finditer(html)]
    heads = [h for h in heads if h[2] is not None]
    out: list[DayRow] = []
    for i, (_, end, month, year) in enumerate(heads):
        stop = heads[i + 1][0] if i + 1 < len(heads) else len(html)
        for m in _CELL.finditer(html, end, stop):
            cell = m[1]
            text = _text(cell)
            to_dates = _TO_DATE.findall(text)
            if not to_dates:
                continue  # an empty day, or the legend
            sd = _SORTDATE.search(cell)
            if sd:
                day = date(int(sd[1]), int(sd[2]), int(sd[3]))
            else:
                lead = _LEAD_INT.match(text)
                if not lead:
                    continue
                try:
                    day = date(year, month, int(lead[1]))
                except ValueError:
                    continue
            gross = _DAILY_FONT.search(cell) or _MONEY.search(text)
            theaters = _THEATERS.search(text)
            rank = _RANK_FONT.search(cell)
            out.append(DayRow(day=day, gross=_num(gross[1]), theaters=_num(theaters[1]) if theaters else None,
                              to_date=_num(to_dates[-1][0]), day_num=int(to_dates[-1][1]),
                              rank=int(rank[1]) if rank else None))
    return out


def clean(rows: list[DayRow]) -> list[DayRow]:
    """One row a day (the first a page lists), in date order, and only days with a gross."""
    seen: set[date] = set()
    out = []
    for r in sorted(rows, key=lambda r: r.day):
        if r.day in seen or r.gross is None:
            continue
        seen.add(r.day)
        out.append(r)
    return out


def own_run(rows: list[DayRow], first_weekend: date, last_weekend: date) -> list[DayRow]:
    """The days of the release's own run, from rows in date order: the page's days split into runs
    at gaps of RUN_GAP or more, keeping the runs that overlap the release's weekend charts (its first
    to its last, give or take RUN_SLACK)."""
    runs: list[list[DayRow]] = []
    for r in rows:
        if runs and r.day - runs[-1][-1].day < RUN_GAP:
            runs[-1].append(r)
        else:
            runs.append([r])
    lo, hi = first_weekend - RUN_SLACK, last_weekend + RUN_SLACK
    return [r for run in runs if run[-1].day >= lo and run[0].day <= hi for r in run]


# --- what to read ----------------------------------------------------------------------------------

@dataclass
class Target:
    release_id: str
    title: str | None
    source_key: str
    page: str  # "release_page" or "old_daily"
    first_weekend: date
    last_weekend: date
    total_gross: int
    status: str = NOT_FETCHED
    rows: list[DayRow] = field(default_factory=list)
    capture_url: str | None = None
    notes: list[str] = field(default_factory=list)
    left_out: list[date] = field(default_factory=list)  # days of the film's other runs on its page

    @property
    def complete(self) -> bool:
        return bool(self.rows) and self.rows[-1].day >= self.last_weekend


def targets(releases: pl.DataFrame, snapshots: pl.DataFrame) -> list[Target]:
    """The releases to read, biggest first: opened in DAILY_FROM or later (their first weekend chart),
    grossed MIN_GROSS or more. stat695data's releases are read from the old site's Daily tab by their
    legacy id; the rest from the new site's release page by their rl id."""
    totals = snapshots.group_by("release_id").agg(
        pl.col("total_gross").max().alias("total"), pl.col("weekend_end").min().alias("first"),
        pl.col("weekend_end").max().alias("last"))
    rel = releases.select("release_id", "title", "source_key", "source", "bom_release_id").join(
        totals, on="release_id", how="inner")
    rel = rel.filter((pl.col("first") >= DAILY_FROM) & (pl.col("total") >= MIN_GROSS)) \
        .sort(["total", "release_id"], descending=[True, False])
    out = []
    for r in rel.iter_rows(named=True):
        key = (r["source_key"] or "").strip()
        rl = r["bom_release_id"] if (r["bom_release_id"] or "").startswith("rl") else key if key.startswith("rl") else None
        if r["source"] == stat695.SOURCE or not rl:
            if not key or key.startswith("rl"):
                continue
            page, key = "old_daily", key.lower()
        else:
            page, key = "release_page", rl
        out.append(Target(r["release_id"], r["title"], key, page, r["first"], r["last"], int(r["total"])))
    return out


# --- reading the archive ---------------------------------------------------------------------------

class OutOfTime(Exception):
    pass


def old_daily_key(original: str) -> str | None:
    """The legacy id of an archived Daily tab URL in a form worth reading (the plain tab, or its
    chart or calendar view), else None (a sorted view, another tab)."""
    q = dict(parse_qsl(urlsplit(original).query, keep_blank_values=True))
    if q.get("page") != "daily" or set(q) - {"page", "id", "view", "p"}:
        return None
    if q.get("view", "") not in ("", "chart", "calendar"):
        return None
    film = q.get("id", "").lower()
    return film.removesuffix(".htm") or None if film.endswith(".htm") else None


def reask_cdx_url(rl: str, last_weekend: date, month: date) -> str:
    """The CDX query asking again, in ``month``, for a release page's captures since its last weekend
    (once a month for a release captured mid-run; the finals step reads the answers cached)."""
    start = (last_weekend + timedelta(days=1)).strftime("%Y%m%d")
    return archives.wayback_cdx_url(RELEASE_URL.format(rl=rl), start=start, to=month.strftime("%Y%m"))


def _ts(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


@dataclass
class Reader:
    fetcher: Fetcher
    deadline: float
    today: date
    old: dict[str, dict[str, list[Capture]]] = field(default_factory=dict)
    old_failed: dict[str, FetchError] = field(default_factory=dict)  # a letter's query failed: not again this run
    cdx_queries: int = 0
    reasks: int = 0

    def get(self, url: str, **kwargs) -> Path:
        cached = self.fetcher.is_cached(url)
        if not cached and time.monotonic() > self.deadline:
            raise OutOfTime
        if not cached and "/cdx/" in url:
            self.cdx_queries += 1
        return self.fetcher.fetch(url, **kwargs)

    def cdx(self, url: str) -> list[Capture]:
        return archives.parse_wayback_cdx(self.get(url, suffix=".json", validate=archives.validate_wayback_cdx)
                                          .read_bytes())

    def old_captures(self, key: str) -> list[Capture]:
        """Every capture of a film's Daily tab, from the CDX answer for its id's first character."""
        c = key[0]
        if c in self.old_failed:
            raise self.old_failed[c]
        if c not in self.old:
            url = archives.wayback_cdx_url(OLD_DAILY_PREFIX.format(c=c), to=OLD_SITE_END, filters=OLD_DAILY_FILTERS)
            found: dict[str, list[Capture]] = defaultdict(list)
            try:
                caps = self.cdx(url)
            except FetchError as exc:
                if not isinstance(exc, FetchDisabledError):
                    self.old_failed[c] = exc
                raise
            for cap in caps:
                k = old_daily_key(cap.original)
                if k is not None:
                    found[k].append(cap)
            self.old[c] = dict(found)
        return self.old[c].get(key, [])

    def release_captures(self, t: Target) -> list[Capture]:
        """A release page's captures (the weekend step's own CDX answer), and, when the newest is
        from before the release's last weekend was over, any captured since (asked again monthly)."""
        target = RELEASE_URL.format(rl=t.source_key)
        caps = self.cdx(archives.wayback_cdx_url(target))
        done = _ts(t.last_weekend + AFTER_RUN)
        if (not caps or max(c.timestamp for c in caps) < done) and _ts(self.today) > done:
            url = reask_cdx_url(t.source_key, t.last_weekend, self.today)
            if self.fetcher.is_cached(url) or self.reasks < REASK_PER_RUN:
                self.reasks += 0 if self.fetcher.is_cached(url) else 1
                caps = caps + self.cdx(url)
            else:
                t.notes.append("captured mid-run; asking for newer captures waits for another build")
        return caps

    def page(self, c: Capture) -> str:
        return archives.decode_html(self.get(archives.wayback_raw_url(c), suffix=".html").read_bytes())


def read_release(reader: Reader, t: Target) -> None:
    """Read one release's days from its newest readable capture; sets t.status. Raises OutOfTime
    (nothing kept) and FetchError (the CDX answer couldn't be had)."""
    caps = reader.release_captures(t) if t.page == "release_page" else reader.old_captures(t.source_key)
    seen: set[str] = set()
    cands = []
    for c in sorted(caps, key=lambda c: (c.timestamp, c.original), reverse=True):
        if c.status not in (None, 200) or not c.is_html or c.ts14 in seen:
            continue
        if t.page == "old_daily" and c.timestamp < _ts(t.first_weekend):
            continue  # from before the film opened
        seen.add(c.ts14)
        cands.append(c)
    if not cands:
        t.status = NO_CAPTURE
        return
    parse = parse_release_daily if t.page == "release_page" else parse_old_daily
    busy = empty = other = False
    for c in cands[:CAPTURES_TRIED]:
        try:
            rows = clean(parse(reader.page(c)))
        except (OutOfTime, FetchDisabledError):
            raise
        except NotAChart as exc:
            t.notes.append(f"{c.ts14}: {exc}"[:200])
            continue
        except FetchError as exc:  # out of retries (busy or down), or a 404: on to the next
            busy = busy or exc.transient
            t.notes.append(f"{c.ts14}: {exc}"[:200])
            continue
        if not rows:
            empty = True
            t.notes.append(f"{c.ts14}: no days listed")
            continue
        own = own_run(rows, t.first_weekend, t.last_weekend)
        if not own:
            other = True
            t.notes.append(f"{c.ts14}: only another run's days, {rows[0].day} to {rows[-1].day}")
            continue
        t.rows, t.capture_url, t.status = own, archives.wayback_view_url(c), OK
        kept = {r.day for r in own}
        t.left_out = [r.day for r in rows if r.day not in kept]
        if t.left_out:
            t.notes.append(f"{c.ts14}: {len(t.left_out)} days of another run left out, "
                           f"{t.left_out[0]} to {t.left_out[-1]}")
        if not t.complete:
            t.notes.append(f"{c.ts14}: captured before the run ended (last day {rows[-1].day})")
        return
    t.status = ERROR if busy else OTHER_RUN if other else NO_DATA if empty else NO_PAGE


# --- the step --------------------------------------------------------------------------------------

def run(fetcher: Fetcher | None = None, deadline: float | None = None, today: date | None = None,
        log=print) -> list[Path]:
    """Build step, after the releases and snapshots are published: read each release's daily run
    (fetching what's missing), write daily.parquet and the reports."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    started = time.monotonic()
    own = started + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    site = paths.site_data()
    if not (site / "releases.parquet").is_file() or not (site / "snapshots.parquet").is_file():
        return []
    todo = targets(pl.read_parquet(site / "releases.parquet"), pl.read_parquet(site / "snapshots.parquet"))
    reader = Reader(fetcher, deadline, today)
    requests_before = fetcher.network_requests
    stopped = None
    for i, t in enumerate(todo, 1):
        try:
            read_release(reader, t)
        except OutOfTime:
            stopped, t.status, t.rows = "time budget", NOT_FETCHED, []
        except FetchDisabledError:
            t.status, t.rows = NOT_CACHED, []
        except FetchError as exc:  # the CDX answer couldn't be read: busy, down, or an outage page
            t.status, t.rows = ERROR, []
            t.notes.append(f"CDX: {exc}"[:200])
        if i % LOG_EVERY == 0 or i == len(todo):
            log(f"  daily: {i}/{len(todo)} releases, {dict(Counter(x.status for x in todo[:i]))}, "
                f"{fetcher.network_requests - requests_before} requests, {(time.monotonic() - started) / 60:.1f} min")
    if todo and all(t.status == NOT_CACHED for t in todo):
        raise FetchDisabledError("no archived daily page is cached in data/raw/ (data is fetched in CI)")

    table = pl.DataFrame([{"release_id": t.release_id, "day": r.day, "day_num": r.day_num, "gross": r.gross,
                           "theaters": r.theaters, "to_date": r.to_date, "rank": r.rank, "is_estimate": r.is_estimate,
                           "label": r.label, "source": t.page, "capture_url": t.capture_url}
                          for t in todo for r in t.rows], schema=SCHEMA).sort("release_id", "day")
    out = site / TABLE
    table.write_parquet(out)
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    write_releases(todo, build_dir / RELEASES_CSV)
    report = make_report(todo, table, stopped=stopped, cdx_queries=reader.cdx_queries, reasks=reader.reasks,
                         requests=fetcher.network_requests - requests_before,
                         minutes=(time.monotonic() - started) / 60)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    log(f"  daily: {report['read']} of {report['releases']} releases read ({report['days']} days, "
        f"{report['incomplete']} captured before their run ended) {report['statuses']}; "
        f"{report['cdx_queries']} CDX queries, {report['requests']} requests in {report['minutes']} min"
        + (f"; stopped: {stopped}" if stopped else ""))
    return [out]


def write_releases(todo: list[Target], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(RELEASE_COLUMNS)
        for t in todo:
            last = t.rows[-1] if t.rows else None
            w.writerow([t.release_id, t.title or "", t.source_key, t.page, t.first_weekend.isoformat(),
                        t.last_weekend.isoformat(), t.total_gross, t.status, len(t.rows),
                        t.rows[0].day.isoformat() if t.rows else "", last.day.isoformat() if last else "",
                        "" if last is None or last.to_date is None else last.to_date,
                        "true" if t.complete else "false", t.capture_url or "", " | ".join(t.notes)])


def make_report(todo: list[Target], table: pl.DataFrame, *, stopped: str | None, cdx_queries: int, reasks: int,
                requests: int, minutes: float) -> dict:
    statuses = Counter(t.status for t in todo)
    by_year: dict[int, Counter] = defaultdict(Counter)
    for t in todo:
        by_year[t.first_weekend.year][t.status] += 1
    missing = [t for t in todo if t.status in (NO_CAPTURE, NO_PAGE, NO_DATA, OTHER_RUN)]
    incomplete = [t for t in todo if t.status == OK and not t.complete]
    trimmed = [t for t in todo if t.status == OK and t.left_out]
    return {
        "releases": len(todo),
        "read": statuses.get(OK, 0),
        "statuses": dict(statuses),
        "days": table.height,
        "incomplete": len(incomplete),
        "incomplete_examples": [{"release_id": t.release_id, "title": t.title, "last_day": t.rows[-1].day,
                                 "last_weekend": t.last_weekend, "capture_url": t.capture_url}
                                for t in incomplete[:EXAMPLES]],
        "trimmed": len(trimmed),
        "trimmed_examples": [{"release_id": t.release_id, "title": t.title, "days": len(t.left_out),
                              "first_left_out": t.left_out[0], "last_left_out": t.left_out[-1],
                              "first_day": t.rows[0].day} for t in trimmed[:EXAMPLES]],
        "missing_examples": [{"release_id": t.release_id, "title": t.title, "status": t.status,
                              "total_gross": t.total_gross} for t in missing[:EXAMPLES]],
        "by_year": {str(y): dict(c) for y, c in sorted(by_year.items())},
        "first_unfetched": next((t.release_id for t in todo if t.status in RETRY), None),
        # Complete: nothing left that another pass could fetch (pages never archived don't count).
        "complete": not any(t.status in RETRY for t in todo),
        "stopped": stopped,
        "cdx_queries": cdx_queries,
        "reasks": reasks,
        "requests": requests,
        "minutes": round(minutes, 1),
    }
