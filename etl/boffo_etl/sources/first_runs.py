"""First runs of pre-1982 films that came back to the charts, from Box Office Mojo's title pages
archived in the Wayback Machine.

A film that opened before 1982, when our weekend charts begin, and came back to them counts only its
runs since then, unless something holds what it made before: a cited baseline
(``data/manual/pre1982_baseline.csv``), or its original release carried into the charts or filed with
a late run (the film page's ``later_runs_only``; ``checks.py`` lists the films). Box Office Mojo's new
site (2019 on) has a page for each film, ``/title/tt…/``, whose By Release table gives each release
group's domestic gross. For some old films its Original Release row has the first run's figure (a 1979
comedy's $19M), for most it has none ("–"). Box Office Mojo itself is never fetched.

For each such film this step reads the newest capture of its title page (the next ones if that isn't
readable) and takes the Original Release row's Domestic figure when:

* the page's Earliest Release Date is a domestic one before 1982, so the original release is the
  film's first US run, not a later US premiere grouped with a release abroad; and
* the row's rollout begins before 1982; and
* the film opened in a year with an average ticket price (``data/manual/ticket_prices.csv``, from
  1948): cume prices a baseline at the film's year, and with no ticket price it couldn't count the
  film's admissions. An earlier film's figure is reported, not used.

A figure that a cited row in ``data/manual/first_run_exclusions.csv`` says isn't the film's first run
(Vertigo's $158,085 for 1958) is left out too, as long as the page still gives that figure.

``apply`` puts each figure on its title as a baseline (``pre1982_baseline_gross``, gross, not rentals,
with ``baseline_source`` naming the page and capture), which cume counts from 1982-01-01 as it does the
cited ones. A cited baseline wins: such a film isn't read.

Old captures don't change, so each CDX answer and page is fetched once; a page is cached reduced to
what's read (bump ``PARSE_VERSION`` when the parser changes). The first read is about 360 requests,
most charted films first; what's left past this step's time budget (``OWN_MINUTES``) waits for the
next pass (``fetch_status``).

Writes ``data/build/first_runs.parquet`` (one row per film read) and ``first_runs_report.json``.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from .. import archives, cume, htmltables, paths
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from ..manual import load_manual

TABLE = "first_runs.parquet"
REPORT = "first_runs_report.json"

TITLE_URL = "https://www.boxofficemojo.com/title/{tt}/"
CHARTS_BEGIN = date(1982, 1, 1)
ORIGINAL = "Original Release"
CAPTURES_TRIED = 3  # the newest captures tried for a page before giving up on it
PARSE_VERSION = 1  # bump when the parser changes, so cached captures are read again
OWN_MINUTES = 45  # this step's own time budget a build
EXAMPLES = 20

SCHEMA = {
    "title_id": pl.String,
    "title": pl.String,
    "status": pl.String,
    "domestic": pl.Int64,  # the Original Release row's domestic gross (when the page gives one)
    "rollout_start": pl.Date,  # ...and the first day of its rollout
    "earliest": pl.Date,  # the page's Earliest Release Date
    "earliest_market": pl.String,  # ...and its market ("Domestic")
    "captured": pl.Date,
    "capture_url": pl.String,  # the page as archived (Wayback view URL)
    "error": pl.String,
}

# Film statuses.
FOUND = "found"  # a figure for the first run: applied as a baseline
NO_FIGURE = "no_figure"  # the Original Release row has no domestic gross
NO_ORIGINAL = "no_original"  # the page has no Original Release row (or no By Release table)
NOT_FIRST_US_RUN = "not_first_us_run"  # the page's earliest release, or the row's rollout, isn't a US one before 1982
BEFORE_TICKET_PRICES = "before_ticket_prices"  # a figure, but the film opened before the first ticket price
EXCLUDED = "excluded"  # a figure that a cited row in first_run_exclusions.csv says isn't the first run
NO_CAPTURE = "no_capture"  # the title page was never archived
UNREADABLE = "unreadable"  # archived, but no capture tried is the title page
NOT_FETCHED = "not_fetched"  # out of time: the next pass reads it
ERROR = "error"  # the archive failed (busy or down): the next pass tries again
NOT_CACHED = "not_cached"  # offline and not in data/raw
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)


class NotAPage(ValueError):
    """The capture isn't a title page (a redirect or an error page, say)."""


class OutOfTime(Exception):
    pass


# --- the title page ----------------------------------------------------------------------------------

_MONEY = re.compile(r"^\$([\d,]+)$")
_DAY = re.compile(r"([A-Z][a-z]+)\.? (\d{1,2})(?:, (\d{4}))?")
_YEAR = re.compile(r"\b(\d{4})\b")
_EARLIEST = re.compile(r"<span>\s*Earliest Release Date\s*</span>\s*<span>(.*?)</span>", re.S)
_MARKET = re.compile(r"\(([^()]+)\)\s*$")


def _date(month: str, day: str, year: int) -> date | None:
    for fmt in ("%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(f"{month} {day} {year}", fmt).date()
        except ValueError:
            continue
    return None


def rollout_start(text: str) -> date | None:
    """The first day of a rollout as the By Release table gives it: "April 7, 1974-May 14, 2026",
    "May 2-4, 2025" or "June 15-March 27, 2002" (a start with no year is in the end's year, or the
    year before when it comes later in the year than the end). None when there's no date."""
    left, _, right = htmltables.squash(text).replace("\u2013", "-").partition("-")
    m = _DAY.match(left.strip())
    if m is None:
        return None
    if m[3]:
        return _date(m[1], m[2], int(m[3]))
    year = _YEAR.search(right)
    if year is None:
        return None
    start = _date(m[1], m[2], int(year[1]))
    end = _DAY.search(right)
    if start and end and end[3]:
        last = _date(end[1], end[2], int(end[3]))
        if last and start > last:
            start = start.replace(year=start.year - 1)
    return start


def money(text: str) -> int | None:
    m = _MONEY.match(text.strip())
    return int(m[1].replace(",", "")) if m else None


def parse_title_page(html: str) -> dict:
    """A title page's Earliest Release Date (and its market) and its By Release rows:
    {"earliest", "earliest_market", "rows": [{"group", "start", "domestic"}]}, dates as ISO strings."""
    page = htmltables.parse(html)
    if not page.title.endswith("Box Office Mojo") or not any(tag == "h1" for tag, _ in page.headings):
        raise NotAPage(f"not a title page (title {page.title!r})")
    earliest = market = None
    m = _EARLIEST.search(html)
    if m:
        text = htmltables.squash(re.sub(r"<[^>]+>", " ", m[1]))
        d = _DAY.match(text)
        earliest = _date(d[1], d[2], int(d[3])) if d and d[3] else None
        mk = _MARKET.search(text)
        market = mk[1].strip() if mk else None
    rows = []
    for table in page.tables:
        head = table.rows[0].cells if table.rows else []
        names = [c.text for c in head]
        if not names or names[0] != "Release Group" or "Rollout" not in names or "Domestic" not in names:
            continue
        at_roll, at_dom = names.index("Rollout"), names.index("Domestic")
        for r in table.rows[1:]:
            cells = r.cells
            if len(cells) <= max(at_roll, at_dom):
                continue
            start = rollout_start(cells[at_roll].text)
            rows.append({"group": cells[0].text, "start": start.isoformat() if start else None,
                         "domestic": money(cells[at_dom].text)})
        break
    return {"earliest": earliest.isoformat() if earliest else None, "earliest_market": market, "rows": rows}


def first_run(doc: dict) -> tuple[str, dict]:
    """What a read title page gives the film: its status and the Original Release row's figures."""
    original = next((r for r in doc["rows"] if r["group"] == ORIGINAL), None)
    if original is None:
        return NO_ORIGINAL, {}
    found = {"domestic": original["domestic"],
             "rollout_start": date.fromisoformat(original["start"]) if original["start"] else None}
    if original["domestic"] is None:
        return NO_FIGURE, found
    earliest = date.fromisoformat(doc["earliest"]) if doc.get("earliest") else None
    if (earliest is None or earliest >= CHARTS_BEGIN or doc.get("earliest_market") != "Domestic"
            or found["rollout_start"] is None or found["rollout_start"] >= CHARTS_BEGIN):
        return NOT_FIRST_US_RUN, found
    return FOUND, found


def reduce(body: bytes) -> bytes:
    """What gets cached for a capture: what's read from it, or why it isn't a title page."""
    try:
        doc = {"ok": True, **parse_title_page(archives.decode_html(body))}
    except NotAPage as exc:
        doc = {"ok": False, "error": str(exc)[:300]}
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def read_title(fetcher: Fetcher, tt: str, deadline: float) -> dict:
    """The newest readable capture of a film's title page: {"status", "doc", "captured", "capture_url",
    "error"}. Past the deadline only what's cached is read; else OutOfTime."""
    def get(url: str, **kwargs) -> bytes:
        if time.monotonic() > deadline and not fetcher.is_cached(url):
            raise OutOfTime
        return fetcher.fetch(url, **kwargs).read_bytes()

    cdx = archives.wayback_cdx_url(TITLE_URL.format(tt=tt))
    captures = sorted((c for c in archives.parse_wayback_cdx(get(cdx, suffix=".json",
                                                                 validate=archives.validate_wayback_cdx))
                       if c.status in (None, 200) and c.is_html), key=lambda c: c.timestamp, reverse=True)
    if not captures:
        return {"status": NO_CAPTURE}
    notes, busy = [], False
    for c in captures[:CAPTURES_TRIED]:
        try:
            body = get(f"{archives.wayback_raw_url(c)}#firstrun{PARSE_VERSION}", suffix=".json", reduce=reduce)
        except FetchDisabledError:
            raise
        except FetchError as exc:  # busy or down (another pass may get it), or a 404: on to the next
            busy = busy or exc.transient
            notes.append(f"{c.ts14}: {exc}"[:200])
            continue
        doc = json.loads(body)
        if doc.get("ok"):
            return {"status": None, "doc": doc, "captured": c.timestamp.date(), "capture_url": archives.wayback_view_url(c)}
        notes.append(f"{c.ts14}: {doc.get('error')}")
    return {"status": ERROR if busy else UNREADABLE, "error": "; ".join(notes)[:500]}


# --- which films -------------------------------------------------------------------------------------

def targets(titles: pl.DataFrame, releases: pl.DataFrame,
            late: dict[str, date] | None = None) -> list[tuple[str, str]]:
    """(title_id, title) of the films whose totals leave out their runs before 1982, as film.sql's
    ``later_runs_only`` finds them: opened before 1982, no baseline, no release dated within a year
    of the film's own date, and no late run (``late``: release -> its opening, ``cume.late_runs``)
    that opened before 1982, whose first chart holds the money since then (cume dates it 1 Jan 1982,
    where film.sql sees it). IMDb ids only (Box Office Mojo's title pages are keyed by them); the most
    charted first."""
    early = [rid for rid, on in (late or {}).items() if on < CHARTS_BEGIN]
    runs = releases.group_by("title_id").agg(pl.col("release_date").min().alias("earliest"),
                                             pl.col("weekends").sum().alias("weekends"),
                                             pl.col("release_id").is_in(early).any().alias("early_late_run"))
    opened = pl.coalesce("release_date", pl.date(pl.col("year"), 1, 1))
    latest_original = pl.coalesce("release_date", pl.date(pl.col("year"), 12, 31)) + timedelta(days=365)
    t = (titles.join(runs, on="title_id", how="inner")
         .filter(pl.col("title_id").str.starts_with("tt") & pl.col("pre1982_baseline_gross").is_null()
                 & (opened < CHARTS_BEGIN)
                 & ~(pl.col("earliest") <= latest_original).fill_null(False)
                 & ~pl.col("early_late_run"))
         .sort(["weekends", "title_id"], descending=[True, False], nulls_last=True))
    return [(tid, title) for tid, title in t.select("title_id", "title").iter_rows()]


def first_priced_year() -> int | None:
    """The first year with an average ticket price: cume can't count admissions before it."""
    return min((int(r["year"]) for r in load_manual("ticket_prices.csv", paths.data_manual())), default=None)


# --- the step ----------------------------------------------------------------------------------------

def run(fetcher: Fetcher | None = None, deadline: float | None = None, today: date | None = None,
        log=print) -> list[Path]:
    """Build step, after the titles are published and before cume: read the title pages of the films
    whose first runs are missing (fetching what's missing), write the figures and the report, and put
    the figures on titles.parquet as baselines. Returns titles.parquet when it was written again."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    titles_path, releases_path = paths.site_data() / "titles.parquet", paths.site_data() / "releases.parquet"
    if not titles_path.is_file() or not releases_path.is_file():
        return []
    titles, releases = pl.read_parquet(titles_path), pl.read_parquet(releases_path)
    snapshots_path = paths.site_data() / "snapshots.parquet"
    late: dict[str, date] = {}
    if snapshots_path.is_file():
        wanted = [c for c in ("release_id", "weekend_end", "weeks", "total_gross")
                  if c in pl.read_parquet_schema(snapshots_path)]
        late = cume.late_runs(pl.read_parquet(snapshots_path, columns=wanted), releases)
    films = targets(titles, releases, late)
    first_priced = first_priced_year()
    exclusions = {str(r["title_id"]): r for r in load_manual("first_run_exclusions.csv", paths.data_manual())}
    year = dict(zip(titles["title_id"].to_list(), titles["year"].to_list()))
    started = time.monotonic()
    own = started + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    requests_before = fetcher.network_requests
    stopped = None
    rows: list[dict] = []
    for tid, title in films:
        row = {"title_id": tid, "title": title}
        try:
            res = read_title(fetcher, tid, deadline)
        except OutOfTime:
            stopped, res = "time budget", {"status": NOT_FETCHED}
        except FetchDisabledError:
            res = {"status": NOT_CACHED}
        except FetchError as exc:  # the CDX answer couldn't be had: busy, down, or an outage page
            res = {"status": ERROR, "error": str(exc)[:300]}
        if res["status"] is None:
            doc = res["doc"]
            status, found = first_run(doc)
            if status == FOUND and tid in exclusions and exclusions[tid]["domestic_gross_usd"] == found["domestic"]:
                status = EXCLUDED
            elif status == FOUND and first_priced is not None and (year.get(tid) or 0) < first_priced:
                status = BEFORE_TICKET_PRICES
            row.update(found, status=status, captured=res["captured"], capture_url=res["capture_url"],
                       earliest=date.fromisoformat(doc["earliest"]) if doc.get("earliest") else None,
                       earliest_market=doc.get("earliest_market"))
        else:
            row.update(status=res["status"], error=res.get("error"))
        rows.append(row)
    status = Counter(r["status"] for r in rows)
    log(f"  first_runs: {len(films)} films {dict(status)}, {fetcher.network_requests - requests_before} requests, "
        f"{(time.monotonic() - started) / 60:.1f} min" + (f"; stopped: {stopped}" if stopped else ""))
    if films and status[NOT_CACHED] == len(films):
        raise FetchDisabledError("no archived title page is cached in data/raw/ (data is fetched in CI)")

    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    table = pl.DataFrame(rows, schema=SCHEMA)
    table.write_parquet(build_dir / TABLE)
    found = table.filter(pl.col("status") == FOUND)
    report = {
        "as_of": today.isoformat(),
        "films": len(films), "status": dict(status),
        "found": found.height, "found_gross": int(found["domestic"].sum() or 0),
        "found_examples": [{"title_id": r["title_id"], "title": r["title"], "domestic": r["domestic"],
                            "start": r["rollout_start"]} for r in found.sort("domestic", descending=True)
                           .head(EXAMPLES).iter_rows(named=True)],
        "not_first_us_run_examples": [
            {"title_id": r["title_id"], "title": r["title"], "domestic": r["domestic"], "start": r["rollout_start"],
             "earliest": r["earliest"], "earliest_market": r["earliest_market"]}
            for r in table.filter(pl.col("status") == NOT_FIRST_US_RUN).head(EXAMPLES).iter_rows(named=True)],
        "first_priced_year": first_priced,
        "before_ticket_prices": [
            {"title_id": r["title_id"], "title": r["title"], "year": year.get(r["title_id"]), "domestic": r["domestic"]}
            for r in table.filter(pl.col("status") == BEFORE_TICKET_PRICES).iter_rows(named=True)],
        "excluded": [{"title_id": r["title_id"], "title": r["title"], "domestic": r["domestic"],
                      "reason": exclusions[r["title_id"]]["reason"]}
                     for r in table.filter(pl.col("status") == EXCLUDED).iter_rows(named=True)],
        # Rows that left nothing out: the film wasn't read, or its page no longer gives that figure.
        "exclusions_unused": sorted(set(exclusions) - set(table.filter(pl.col("status") == EXCLUDED)["title_id"])),
        "unreadable_examples": [{"title_id": r["title_id"], "error": r["error"]}
                                for r in table.filter(pl.col("status") == UNREADABLE).head(EXAMPLES).iter_rows(named=True)],
        "first_unfetched": next((r["title_id"] for r in rows if r["status"] in RETRY), None),
        # Complete: no title page left that another pass could fetch (pages never archived don't count).
        "complete": not any(r["status"] in RETRY for r in rows),
        "stopped": stopped,
        "requests": fetcher.network_requests - requests_before,
        "minutes": round((time.monotonic() - started) / 60, 1),
    }
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    if not found.height:
        return []
    apply(titles, found).write_parquet(titles_path)
    return [titles_path]


# --- publishing --------------------------------------------------------------------------------------

def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def source_text(f: dict) -> str:
    """Where a figure is from, for ``baseline_source``: the page, the capture's date and its URL."""
    return (f"Box Office Mojo, title page for {f['title']}, its Original Release row (domestic), Wayback Machine "
            f"capture of {_day(f['captured'])} ({f['capture_url']})")


def apply(titles: pl.DataFrame, found: pl.DataFrame) -> pl.DataFrame:
    """Put each figure on its title as a baseline (gross, not rentals), where the title has none."""
    gross = {r["title_id"]: float(r["domestic"]) for r in found.iter_rows(named=True)}
    source = {r["title_id"]: source_text(r) for r in found.iter_rows(named=True)}
    has = pl.col("pre1982_baseline_gross").is_not_null()
    new_gross = pl.col("title_id").replace_strict(gross, default=None, return_dtype=pl.Float64)
    return titles.with_columns(
        pl.when(has).then("pre1982_baseline_gross").otherwise(new_gross).alias("pre1982_baseline_gross"),
        pl.when(has | new_gross.is_null()).then("baseline_is_rental").otherwise(pl.lit(False))
        .alias("baseline_is_rental"),
        pl.when(has).then("baseline_source")
        .otherwise(pl.col("title_id").replace_strict(source, default=None, return_dtype=pl.String))
        .alias("baseline_source"))
