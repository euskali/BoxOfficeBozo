"""Final domestic totals of runs that went on after their last weekend chart, from Box Office Mojo
pages archived in the Wayback Machine.

A release's total on its last weekend chart is short of its final gross when the run went on after
it: the weekdays after its last weekend always count, and a film leaves the chart (the top 50 or so)
weeks or months before it closes. E.T.'s 1982 run charts to $352,905,920 in June 1983 and ended at
$359,197,037. Box Office Mojo itself is never fetched. Two kinds of page give the final figures:

* **The old site's yearly domestic chart**, 1980 to 2016 (``/yearly/chart/?yr=1992&p=.htm``, then
  ``?page=2&view=releasedate&view2=domestic&yr=1992&p=.htm`` and on, 100 films a page): every film
  that opened that year, linking ``/movies/?id=<legacy id>.htm`` (stat695data's ids, our releases'
  ``source_key``), with its total gross as of the day the page was made ("Data as of: Today"). The
  first page's links give the number of pages. Only captures from before the old site moved
  (``OLD_SITE_END``) are asked for, newest first, and a page is cached reduced to its rows, like the
  worldwide step's (bump ``PARSE_VERSION`` when the parser changes). Old captures never change, so
  each page is fetched once; the first full read, about 170 pages, fits in this step's own time
  budget (``OWN_MINUTES``), and what's left waits for the next pass (``fetch_status``). 1980 and
  1981 are read for the films that opened then and were still on the charts in 1982, when ours begin.
* **The new site's release page** (``/release/rl…/``), 2017 on: its Grosses box gives the
  release's Domestic gross, and its Release Date the run's dates ("Aug 12, 2022 - Sep 1, 2022"; no
  end date while Box Office Mojo counts it as running). This step fetches none of them: the daily
  step reads them (the newest capture, asked again monthly for a release captured mid-run), and
  this step reads the captures it cached, so a page the daily step reads for the first time counts
  from the next build.

``apply`` puts a figure on its release (``final_gross``, ``final_source``) when the release's key
names one release, the release has no cited final total (``data/manual/release_final_totals.csv``
wins), the capture is from at least ``RUN_OVER`` after the release's last weekend chart or after the
run's end date on a release page, and the figure is more than the release's highest charted total.
A figure below it is counted and listed for ``make check``, not used.

Writes ``data/build/final_totals.parquet`` (one row per release key read) and ``finals_report.json``.
"""

from __future__ import annotations

import html as htmllib
import json
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import polars as pl

from .. import archives, htmltables, paths
from ..manual import load_manual
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import daily
from .bom_pages import legacy_key
from .stat695 import provisional_title_ids, split_title

TABLE = "final_totals.parquet"
REPORT = "finals_report.json"

OLD_FIRST, OLD_LAST = 1980, 2016  # our weekend charts begin in 1982; the new site's release pages from 2017
OLD_SITE_END = "20191010"  # the old site's URLs redirect to the new site after this
CAPTURES_TRIED = 3  # the newest captures tried for a page before giving up on it
PARSE_VERSION = 2  # bump when the parsers change, so cached captures are read again
OWN_MINUTES = 90  # this step's own time budget a build (the first full read is about 340 requests)
RUN_OVER = timedelta(days=90)  # a capture this long after a release's last weekend chart has its final total
EXAMPLES = 20

YEARLY_URL = "http://www.boxofficemojo.com/yearly/chart/?yr={year}&p=.htm"
YEARLY_PAGE_URL = "http://www.boxofficemojo.com/yearly/chart/?page={page}&view=releasedate&view2=domestic&yr={year}&p=.htm"

YEARLY, RELEASE_PAGE = "yearly_chart", "release_page"
SCHEMA = {
    "source_key": pl.String,  # the legacy id as the chart links it, or the release page's rl id
    "page": pl.String,  # "yearly_chart" or "release_page"
    "title": pl.String,  # as the chart has it (null on a release page)
    "final_gross": pl.Int64,
    "run_end": pl.Date,  # the release page's end date for the run (null when it gives none, and on a chart)
    "captured": pl.Date,
    "capture_url": pl.String,  # the page as archived (Wayback view URL)
    "chart_year": pl.Int32,  # the yearly chart's year
    "chart_page": pl.Int32,  # ...and its page
    "distributor": pl.String,  # the yearly chart's Studio, abbreviated as the old site did ("Mira."; null on a release page)
    "open_date": pl.Date,  # the yearly chart's Open (month and day) in its year (null on a release page)
}

# Page statuses.
OK = "ok"
NO_CAPTURE = "no_capture"  # never archived before the old site moved
UNREADABLE = "unreadable"  # archived, but no capture tried is the chart
NOT_FETCHED = "not_fetched"  # out of time: the next pass reads it
ERROR = "error"  # the archive failed (busy or down): the next pass tries again
NOT_CACHED = "not_cached"  # offline and not in data/raw
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)


class NotAPage(ValueError):
    """The capture isn't the expected page (a redirect or an error page, say)."""


class OutOfTime(Exception):
    pass


# --- the old site's yearly domestic chart ------------------------------------------------------------

_MONEY = re.compile(r"^\$[\d,]+$")
_LEGACY_RE = re.compile(r"/movies/\?id=(?P<id>[^&#]+?)\.htm", re.I)
_HREF = re.compile(r"""href\s*=\s*["']([^"']*yearly/chart/\?[^"']*)["']""", re.I)
PAGER_KEYS = {"page", "view", "view2", "yr", "p"}


_MONTH_DAY = re.compile(r"^\d{1,2}/\d{1,2}$")


def open_date(text: str | None, year: int) -> date | None:
    """The yearly chart's Open column ("7/11") as a date in the chart's year (it lists the films that
    opened that year); None when it gives none or no real day."""
    if not text or not _MONTH_DAY.match(text):
        return None
    month, day = (int(x) for x in text.split("/"))
    try:
        return date(year, month, day)
    except ValueError:
        return None


def money(text: str) -> int | None:
    text = text.strip()
    return int(text[1:].replace(",", "")) if _MONEY.match(text) else None


def yearly_url(year: int, page: int) -> str:
    return YEARLY_URL.format(year=year) if page == 1 else YEARLY_PAGE_URL.format(year=year, page=page)


def _int(text: str) -> int | None:
    text = text.strip().replace(",", "")
    return int(text) if text.isdigit() else None


def page_count(html: str, year: int) -> int:
    """How many pages the year's chart has: the highest page its own pager links to (at least 1)."""
    pages = [1]
    for href in _HREF.findall(html):
        q = dict(parse_qsl(urlsplit(htmllib.unescape(href)).query, keep_blank_values=True))
        if set(q) <= PAGER_KEYS and q.get("yr") == str(year) and (q.get("page") or "").isdigit():
            pages.append(int(q["page"]))
    return max(pages)


def parse_yearly(html: str, year: int) -> dict:
    """One page of the old site's yearly domestic chart: Rank, Movie Title, Studio, Total Gross /
    Theaters, Opening / Theaters, Open (and Close). Returns {"rows": [...], "pages": n}."""
    page = htmltables.parse(html)
    h1 = next((text for tag, text in page.headings if tag == "h1"), "")
    if f"{year} domestic grosses" not in h1.lower():
        raise NotAPage(f"not the old site's {year} domestic chart (h1 {h1!r}, title {page.title!r})")
    rows = []
    for table in page.tables:
        head = next((r for r in table.rows if r.cells and r.cells[0].text.lower() == "rank"), None)
        if head is None:
            continue
        col = 0
        total_at = open_at = None
        for c in head.cells:
            if c.text.lower().startswith("total gross"):
                total_at = col
            elif c.text.strip().lower() == "open":
                open_at = col
            col += c.colspan
        if total_at is None:
            continue
        for r in table.rows:
            cells = r.cells
            if len(cells) <= total_at or _int(cells[0].text) is None:
                continue
            key = next((m["id"] for href, _ in cells[1].links if (m := _LEGACY_RE.search(href))), None)
            gross = money(cells[total_at].text)
            opened = cells[open_at].text.strip() if open_at is not None and len(cells) > open_at else ""
            if key and gross:
                rows.append({"key": key, "title": cells[1].text, "gross": gross,
                             "studio": cells[2].text.strip() or None if len(cells) > 2 else None,
                             "open": opened if _MONTH_DAY.match(opened) else None})
        if rows:
            break
    if not rows:
        raise NotAPage(f"the old site's {year} domestic chart has no rows")
    return {"rows": rows, "pages": page_count(html, year)}


def reducer(year: int):
    """What gets cached for a capture: its rows and page count, or why it isn't the chart."""
    def reduce(body: bytes) -> bytes:
        try:
            doc = {"ok": True, **parse_yearly(archives.decode_html(body), year)}
        except NotAPage as exc:
            doc = {"ok": False, "error": str(exc)[:300]}
        return json.dumps(doc, ensure_ascii=False).encode("utf-8")
    return reduce


def read_yearly(fetcher: Fetcher, year: int, page: int, deadline: float) -> dict:
    """The newest readable capture of one chart page: {"status", "rows", "pages", "captured",
    "capture_url", "error"}. Past the deadline only what's cached is read; else OutOfTime."""
    def get(url: str, **kwargs) -> bytes:
        if time.monotonic() > deadline and not fetcher.is_cached(url):
            raise OutOfTime
        return fetcher.fetch(url, **kwargs).read_bytes()

    cdx = archives.wayback_cdx_url(yearly_url(year, page), to=OLD_SITE_END)
    captures = sorted((c for c in archives.parse_wayback_cdx(get(cdx, suffix=".json",
                                                                 validate=archives.validate_wayback_cdx))
                       if c.status in (None, 200) and c.is_html), key=lambda c: c.timestamp, reverse=True)
    if not captures:
        return {"status": NO_CAPTURE, "rows": []}
    notes, busy = [], False
    for c in captures[:CAPTURES_TRIED]:
        try:
            body = get(f"{archives.wayback_raw_url(c)}#parse{PARSE_VERSION}", suffix=".json", reduce=reducer(year))
        except FetchDisabledError:
            raise
        except FetchError as exc:  # busy or down (another pass may get it), or a 404: on to the next
            busy = busy or exc.transient
            notes.append(f"{c.ts14}: {exc}"[:200])
            continue
        doc = json.loads(body)
        if doc.get("ok"):
            return {"status": OK, "rows": doc["rows"], "pages": doc["pages"],
                    "captured": c.timestamp.date().isoformat(), "capture_url": archives.wayback_view_url(c)}
        notes.append(f"{c.ts14}: {doc.get('error')}")
    return {"status": ERROR if busy else UNREADABLE, "rows": [], "error": "; ".join(notes)[:500]}


# --- the new site's release page ---------------------------------------------------------------------

_SUMMARY = "mojo-performance-summary-table"
_DOMESTIC = re.compile(r">\s*Domestic\b(?:(?!International|</div>).)*?<span class=\"money\">\$([\d,]+)</span>",
                       re.S)
_RUN = re.compile(r"<span>\s*Release Date\s*</span>\s*<span>(.*?)</span>", re.S)
_DAY = re.compile(r"/date/(\d{4}-\d{2}-\d{2})/")


def parse_release_gross(html: str) -> tuple[int, date | None, date | None]:
    """A release page's Domestic gross, and its run's first and last dates (the last is None while
    Box Office Mojo counts it as running)."""
    at = html.find(_SUMMARY)
    m = _DOMESTIC.search(html, at) if at >= 0 else None
    if m is None:
        raise NotAPage("no Domestic gross in the page's Grosses box")
    run = _RUN.search(html)
    days = [date.fromisoformat(d) for d in _DAY.findall(run[1])] if run else []
    return (int(m[1].replace(",", "")), days[0] if days else None, days[1] if len(days) > 1 else None)


def release_targets(releases: pl.DataFrame, snapshots: pl.DataFrame) -> list[tuple[str, date]]:
    """The release pages the daily step reads: (rl id, last weekend on our charts), from the weekend
    step's releases of ``daily.MIN_GROSS`` or more."""
    span = snapshots.group_by("release_id").agg(pl.col("total_gross").max().alias("total"),
                                               pl.col("weekend_end").max().alias("last"))
    rel = (releases.select("release_id", "source_key").join(span, on="release_id", how="inner")
           .filter(pl.col("source_key").str.starts_with("rl") & (pl.col("total") >= daily.MIN_GROSS))
           .sort("source_key"))
    return [(k, last) for k, last in rel.select("source_key", "last").iter_rows()]


def read_release_page(fetcher: Fetcher, rl: str, last_weekend: date, today: date) -> dict | None:
    """The newest capture of a release page that the daily step cached, read; None if there's none.
    Its captures: the weekend step's CDX answer, and the daily step's monthly asks since the release's
    last weekend (this month's and last month's), where cached."""
    previous = today.replace(day=1) - timedelta(days=1)
    urls = [archives.wayback_cdx_url(daily.RELEASE_URL.format(rl=rl))] + \
        [daily.reask_cdx_url(rl, last_weekend, m) for m in (today, previous)]
    caps = []
    for url in urls:
        if fetcher.is_cached(url):
            caps += archives.parse_wayback_cdx(fetcher.fetch(url, suffix=".json").read_bytes())
    # The daily step reads the newest of these (or the next, if that one fails): look no further.
    newest: list = []
    for c in sorted(caps, key=lambda c: c.timestamp, reverse=True):
        if c.status in (None, 200) and c.is_html and c.ts14 not in {n.ts14 for n in newest}:
            newest.append(c)
    for c in newest[:CAPTURES_TRIED]:
        raw = archives.wayback_raw_url(c)
        if not fetcher.is_cached(raw):
            continue
        try:
            gross, _, end = parse_release_gross(archives.decode_html(fetcher.fetch(raw, suffix=".html").read_bytes()))
        except NotAPage:
            continue
        return {"source_key": rl, "page": RELEASE_PAGE, "title": None, "final_gross": gross, "run_end": end,
                "captured": c.timestamp.date(), "capture_url": archives.wayback_view_url(c),
                "chart_year": None, "chart_page": None, "distributor": None, "open_date": None}
    return None


# --- the step ----------------------------------------------------------------------------------------

def _part(name: str) -> pl.DataFrame | None:
    path = paths.data_build() / name
    return pl.read_parquet(path) if path.is_file() else None


def run(fetcher: Fetcher | None = None, deadline: float | None = None, today: date | None = None,
        log=print) -> list[Path]:
    """Build step, before the releases are published: read the old yearly charts (fetching what's
    missing) and the release pages the daily step cached, write the figures and the report."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    if not any((paths.data_build() / f"{src}_releases.parquet").is_file() for src in ("stat695", "bom_weekend")):
        return []  # no releases to give final totals to: nothing to read
    started = time.monotonic()
    own = started + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    requests_before = fetcher.network_requests
    stopped = None
    pages: list[dict] = []
    found: dict[str, dict] = {}  # legacy id (lower case) -> its row from the newest capture

    def keep(row: dict) -> None:
        k = row["source_key"].lower()
        old = found.get(k)
        if old is None or (row["captured"], row["final_gross"]) > (old["captured"], old["final_gross"]):
            found[k] = row

    for year in range(OLD_FIRST, OLD_LAST + 1):
        n, page = 1, 1
        while page <= n:
            try:
                res = read_yearly(fetcher, year, page, deadline)
            except OutOfTime:
                stopped, res = "time budget", {"status": NOT_FETCHED, "rows": []}
            except FetchDisabledError:
                res = {"status": NOT_CACHED, "rows": []}
            except FetchError as exc:  # the CDX answer couldn't be had: busy, down, or an outage page
                res = {"status": ERROR, "rows": [], "error": str(exc)[:300]}
            pages.append({"page": f"{year} p{page}", "status": res["status"], "rows": len(res["rows"]),
                          "captured": res.get("captured"), "error": res.get("error")})
            if res["status"] == OK:
                captured = date.fromisoformat(res["captured"])
                for r in res["rows"]:
                    keep({"source_key": r["key"], "page": YEARLY, "title": r["title"], "final_gross": r["gross"],
                          "run_end": None, "captured": captured, "capture_url": res["capture_url"],
                          "chart_year": year, "chart_page": page, "distributor": r.get("studio"),
                          "open_date": open_date(r.get("open"), year)})
                if page == 1:
                    n = res["pages"]
            page += 1
    log(f"  finals: {len(pages)} yearly chart pages {dict(Counter(p['status'] for p in pages))}, "
        f"{len(found)} films, {fetcher.network_requests - requests_before} requests, "
        f"{(time.monotonic() - started) / 60:.1f} min" + (f"; stopped: {stopped}" if stopped else ""))

    releases, snapshots = _part("bom_weekend_releases.parquet"), _part("bom_weekend_snapshots.parquet")
    targets = release_targets(releases, snapshots) if releases is not None and snapshots is not None else []
    read = 0
    for rl, last in targets:
        row = read_release_page(fetcher, rl, last, today)
        if row is not None:
            read += 1
            found[rl.lower()] = row
    log(f"  finals: {read} of {len(targets)} release pages (2017 on) cached by the daily step, read")

    if all(p["status"] == NOT_CACHED for p in pages) and not read:
        raise FetchDisabledError("no archived yearly chart or release page is cached in data/raw/ "
                                 "(data is fetched in CI)")
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    table = pl.DataFrame(list(found.values()), schema=SCHEMA).sort("page", "source_key")
    out = build_dir / TABLE
    table.write_parquet(out)
    status = Counter(p["status"] for p in pages)
    report = {
        "as_of": today.isoformat(),
        "yearly_pages": len(pages), "page_status": dict(status), "pages": pages,
        "yearly_rows": table.filter(pl.col("page") == YEARLY).height,
        "release_pages": len(targets), "release_pages_read": read,
        "first_unfetched": next((p["page"] for p in pages if p["status"] in RETRY), None),
        # Complete: no chart page left that another pass could fetch (pages never archived don't
        # count, and release pages are the daily step's to fetch).
        "complete": not any(p["status"] in RETRY for p in pages),
        "stopped": stopped,
        "requests": fetcher.network_requests - requests_before,
        "minutes": round((time.monotonic() - started) / 60, 1),
    }
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return [out]


# --- publishing --------------------------------------------------------------------------------------

def table(build_dir: Path | None = None) -> pl.DataFrame | None:
    """The figures the last run of this step read (None if it hasn't run)."""
    path = (build_dir or paths.data_build()) / TABLE
    return pl.read_parquet(path) if path.is_file() else None


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def source_text(f: dict) -> str:
    """Where a figure is from, for ``final_source``: the page, the capture's date and its URL."""
    if f["page"] == YEARLY:
        where = f"{f['chart_year']} domestic grosses (yearly chart" + \
            (f", page {f['chart_page']})" if f["chart_page"] and f["chart_page"] > 1 else ")")
    else:
        where = f"release page {f['source_key']}"
    return f"Box Office Mojo, {where}, Wayback Machine capture of {_day(f['captured'])} ({f['capture_url']})"


UNCHARTED = "yearly_chart"  # releases.source of a film on the yearly chart and on no weekend chart
FIRST_UNCHARTED_YEAR = 1982  # our weekend charts begin then: films that closed before it aren't ours
OPEN_DATES = "uncharted_open_dates.csv"  # cited opening days for the films whose chart row gives none


def open_dates(manual_dir: Path | str | None = None) -> dict[str, dict]:
    """The cited opening days (``data/manual/uncharted_open_dates.csv``), by legacy id ({} with no file)."""
    if not (Path(manual_dir) if manual_dir is not None else paths.data_manual()).joinpath(OPEN_DATES).is_file():
        return {}
    return {legacy_key(r["source_key"]): r for r in load_manual(OPEN_DATES, manual_dir)}


def open_citation(row: dict) -> str:
    """The opening day's citation, as it joins a release's ``final_source``."""
    return f"opening day {_day(row['open_date'])}: {row['source']} ({row['source_url']})"


def uncharted_releases(built: pl.DataFrame | None, releases: pl.DataFrame,
                       release_schema: dict, opens: dict[str, dict] | None = None) -> tuple[pl.DataFrame, dict]:
    """A release for each film on the old site's yearly charts (1982 on) that never reached our
    weekend charts: Box Office Mojo had no weekend figures for it (its weekend charts before 1999
    list only 15 to 30 films, and its film pages for Shall We Dance? and Kansas City say "No weekend
    data available"). Its title, distributor (as abbreviated) and opening day (the chart's Open, in
    the chart's year) come from the chart; ``apply`` gives it the chart's total as ``final_gross``.
    It has no snapshots, so it counts in no ranking (``cume`` leaves it out), but it has a film page
    and the worldwide step can match it. Where the chart's Open is blank (the film's own page gives
    only a year or a month), a cited row of ``data/manual/uncharted_open_dates.csv`` gives the day
    (``opens``, by legacy id; read from there when None). A row with no opening day is listed, not added.

    ``releases``: every source's releases, to leave out the films already there (by legacy id, in
    ``bom_pages.legacy_key``'s form). Returns the releases (``release_schema``) and a report."""
    empty = pl.DataFrame(schema=release_schema)
    if built is None or not built.height or "open_date" not in built.columns:
        return empty, {"added": 0}
    opens = open_dates() if opens is None else opens
    have = {legacy_key(k) for k in releases["source_key"].drop_nulls().to_list()}
    rows, no_date, early, cited = [], [], 0, 0
    seen: set[str] = set()
    yearly = built.filter(pl.col("page") == YEARLY).sort("chart_year", "source_key")
    for f in yearly.iter_rows(named=True):
        key = legacy_key(f["source_key"])
        if not key or key in have or key in seen:
            continue
        if f["chart_year"] < FIRST_UNCHARTED_YEAR:
            early += 1
            continue
        opened = f["open_date"]
        if opened is None and key in opens:
            opened, cited = opens[key]["open_date"], cited + 1
        if opened is None:
            no_date.append(f"{f['chart_year']} {f['source_key']} {f['title']!r}")
            continue
        seen.add(key)
        title = f["title"] or f["source_key"]
        tag = re.match(r"^(?P<rest>.*\S)\s*\((?P<year>(?:19|20)\d{2})\)\s*$", title)  # "Rear Window (Re-issue) (1983)"
        base, suffix, kind = split_title(tag["rest"] if tag else title)
        if kind != "reissue" and tag:
            base, suffix, kind = split_title(title)
        reissue = kind == "reissue"
        rows.append({
            "release_id": f"{UNCHARTED}:{f['source_key'].strip()}", "title_id": None,
            "label": (suffix if re.search(r"\b(19|20)\d{2}\b", suffix) else f"{opened.year} {suffix}")
            if reissue and suffix else None,
            "release_date": opened, "source_key": f["source_key"].strip(), "source": UNCHARTED,
            "title": f["title"], "distributor": f["distributor"], "genres": None, "mpaa": None,
            "first_weekend": None, "last_weekend": None, "weekends": 0, "is_rerelease": reissue,
            "rerelease_reason": "title_keyword" if reissue else None, "parent_release_id": None,
            "group_source": None})
    ids = provisional_title_ids([r["source_key"] for r in rows])
    for r in rows:
        r["title_id"] = "bb_yearly_" + ids[r["source_key"]].removeprefix("bb_")
    out = pl.DataFrame(rows, schema=release_schema) if rows else empty
    return out, {"added": len(rows), "cited_open_date": cited, "before_1982": early, "no_open_date": len(no_date),
                 "no_open_date_examples": no_date[:EXAMPLES]}


def apply(releases: pl.DataFrame, built: pl.DataFrame | None, charted: pl.DataFrame,
          opens: dict[str, dict] | None = None) -> tuple[pl.DataFrame, dict]:
    """Fill ``final_gross`` and ``final_source`` from this step's figures where a release has no cited
    one. ``charted``: release_id, its highest charted total (``gross``) and its last weekend (``last``).
    A film dated by ``uncharted_open_dates.csv`` (``opens``, by legacy id; read from there when None)
    has that row's citation added to its ``final_source``.
    Returns the releases and what happened to each figure, for the match report."""
    counts = Counter()
    below: list[dict] = []
    over = 0  # what the figures add over the releases' highest charted totals
    if built is None or not built.height:
        return releases, {"read": 0}
    opens = open_dates() if opens is None else opens
    by_key: dict[str, list[dict]] = {}
    cols = [c for c in ("release_id", "source_key", "title", "final_gross", "source") if c in releases.columns]
    for r in releases.select(cols).iter_rows(named=True):
        if r["source_key"]:
            by_key.setdefault(legacy_key(r["source_key"]), []).append(r)
    chart = {rid: (g, last) for rid, g, last in charted.select("release_id", "gross", "last").iter_rows()}
    gross: dict[str, int] = {}
    source: dict[str, str] = {}
    for f in built.iter_rows(named=True):
        rels = by_key.get(legacy_key(f["source_key"]), [])
        g, last = chart.get(rels[0]["release_id"], (None, None)) if len(rels) == 1 else (None, None)
        if not rels:
            counts["no_release"] += 1  # a film not on our weekend charts
        elif len(rels) > 1:
            counts["ambiguous"] += 1
        elif rels[0]["final_gross"] is not None:
            counts["cited"] += 1  # release_final_totals.csv has it
        elif g is None and rels[0].get("source") == UNCHARTED and f["page"] == YEARLY:
            counts["uncharted"] += 1  # a film with no weekend chart: the yearly chart's total is all there is
            rid = rels[0]["release_id"]
            gross[rid], source[rid] = f["final_gross"], source_text(f)
            if f["open_date"] is None and (cite := opens.get(legacy_key(f["source_key"]))):
                source[rid] += f"; {open_citation(cite)}"
        elif g is None:
            counts["no_charted_total"] += 1
        elif f["captured"] < last + RUN_OVER and not (f["run_end"] and f["run_end"] <= f["captured"]):
            counts["mid_run"] += 1
        elif f["final_gross"] == g:
            counts["same"] += 1
        elif f["final_gross"] < g:
            counts["below"] += 1
            below.append({"release_id": rels[0]["release_id"], "title": rels[0]["title"], "final": f["final_gross"],
                          "charted": g, "source": source_text(f)})
        else:
            counts["applied"] += 1
            rid = rels[0]["release_id"]
            gross[rid], source[rid] = f["final_gross"], source_text(f)
            over += f["final_gross"] - g
    out = releases.with_columns(
        pl.coalesce("final_gross", pl.col("release_id").replace_strict(gross, default=None, return_dtype=pl.Int64))
        .alias("final_gross"),
        pl.coalesce("final_source", pl.col("release_id").replace_strict(source, default=None, return_dtype=pl.String))
        .alias("final_source"))
    below.sort(key=lambda b: b["final"] - b["charted"])
    return out, {"read": built.height, **{k: counts[k] for k in (
        "applied", "uncharted", "same", "below", "mid_run", "cited", "ambiguous", "no_charted_total", "no_release")},
        "over_charted": over, "below_examples": below[:EXAMPLES]}
