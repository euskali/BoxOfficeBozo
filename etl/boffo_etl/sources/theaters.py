"""Theater counts for stat695data's 1982-2016 weekend charts, read from the same charts as the
Wayback Machine archived them.

stat695data scraped Box Office Mojo's old weekend charts in March 2017 and read each theater count
as a plain number, so every count with a thousands comma ("2,674") came out NA: about a fifth of its
rows, every wide release among them. This step reads the charts it scraped,
``/weekend/chart/?yr=<year>&wknd=<week>&p=.htm`` (its own ``year`` and ``week``, kept in
``stat695_charts.parquet``), from the Wayback Machine, and fills those counts in. Box Office Mojo
itself is never fetched.

Finding captures: one CDX query per week number and decade lists every capture of that week's
charts for ten years at once (``...?p=.htm&wknd=51&yr=199*``: a wildcard on the archive's form of
the URL, whose query keys are sorted), about 200 queries for the 1,800 weekends instead of one
each. The ``view=`` form of the URL, the one stat695data asked for, is listed the same way for a
weekend the plain form doesn't finish. A holiday weekend that stat695data has running past Sunday
is a chart of its own on the old site, the week with a letter: ``26a`` for July 1-4, 1983 (Friday to
Monday), ``51b`` for December 21-25, 1984 (Friday to Tuesday). By 2012 the week's own URL
redirected to it, and the captures from before that are a three-day chart with no films on it.
So those weekends also look up the ``a`` and ``b`` weeks, ``view=`` form first, once the plain and
``view=`` forms of the week don't finish them. Only captures from before the old site moved
(``OLD_SITE_END``) and from 8 days after the weekend on (actuals, not Sunday estimates) count,
newest first: they're the nearest to stat695data's own scrape and in the layout the parser knows
best. Up to ``CAPTURES_TRIED`` captures a form are read, until every missing count of the weekend
is settled.

Matching: by the legacy id both carry (a chart links each film to ``/movies/?id=<id>.htm``,
stat695data's ``movie_id``); rows left over are matched by gross and title as the 2017 stitching
does (``bom_weekend.match_weekend``). A count is settled when the chart gives it, or when the
chart lists the film with no count. The page must be the same weekend (its dates end in the same
Friday-to-Sunday week; a holiday chart may run to Monday or Tuesday).

Writes ``data/build/stat695_theaters.parquet``: one row per stat695 row without a count that a
chart settled (``theaters`` null when the chart lists none), with the capture it was read from,
which ``build.publish_tables`` puts in ``snapshots.theaters`` and ``snapshots.theaters_capture_url``;
``theaters_weekends.csv``, each weekend's status for the checks.py gap report; and
``theaters_report.json`` for fetch_status. Weekends are read oldest first under this step's own
time budget (``OWN_MINUTES``); what's left waits for the next pass. Old captures don't change, so
each CDX answer and page is fetched once.
"""

from __future__ import annotations

import csv
import json
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import polars as pl

from .. import archives, paths
from ..archives import Capture
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import bom_pages, bom_weekend, stat695
from .bom_pages import ChartRow, NotAChart

REPORT = "theaters_report.json"
WEEKENDS = "theaters_weekends.csv"
FILLS = "stat695_theaters.parquet"
CHARTS = "stat695_charts.parquet"

OLD_SITE_END = "20191010"  # the old site's URLs redirect to the new site after this
# The charts' URL forms as CDX wildcards, with their query keys in the archive's sorted order, and the
# letter after the week: the plain one links on the old site used, the one stat695data asked for,
# and the same two for a holiday's own chart, week "NNa" or "NNb" (asked only for a weekend running
# past Sunday).
PLAIN = ("boxofficemojo.com/weekend/chart/?p=.htm&wknd={week:02d}{suffix}&yr={decade}*", {"p", "wknd", "yr"})
VIEW = ("boxofficemojo.com/weekend/chart/?p=.htm&view=&wknd={week:02d}{suffix}&yr={decade}*",
        {"p", "view", "wknd", "yr"})
FORMS = {
    "plain": (*PLAIN, ""),
    "view": (*VIEW, ""),
    "holiday view a": (*VIEW, "a"),
    "holiday view b": (*VIEW, "b"),
    "holiday plain a": (*PLAIN, "a"),
    "holiday plain b": (*PLAIN, "b"),
}
ACTUALS_AFTER = timedelta(days=8)  # Sunday + 8 days: the Monday after next, the weekend's actuals long out
CAPTURES_TRIED = 3  # captures read for one weekend, per URL form
OWN_MINUTES = 200  # this step's own time budget a build (the first full read is about 2,000 requests)
LOG_EVERY = 100

# Weekend statuses.
COMPLETE = "complete"  # every missing count settled
NOTHING_MISSING = "nothing_missing"  # stat695data has every count of the weekend: nothing read
PARTIAL = "partial"  # charts read, but some films weren't on them
NO_CAPTURE = "no_capture"  # never archived after the weekend, before the old site moved
NO_PAGE = "no_page"  # archived, but no capture is a readable chart of this weekend
NOT_FETCHED = "not_fetched"  # out of time: the next pass reads it
ERROR = "error"  # the archive failed (busy or down): the next pass tries again
NOT_CACHED = "not_cached"  # offline and not in data/raw
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)  # another pass may still settle these
GAPS = (PARTIAL, NO_CAPTURE, NO_PAGE)  # final: the archive doesn't have it

FILL_SCHEMA = {
    "weekend_end": pl.Date,
    "release_id": pl.String,
    "theaters": pl.Int32,  # null: the chart lists the film with no count
    "capture_url": pl.String,  # the chart as archived (Wayback view URL)
    "match": pl.String,  # "id", or "tier N" for a match by gross and title (bom_weekend._pair_tier)
    "chart_weekend_gross": pl.Int64,  # the gross the chart gives the film, beside stat695data's
}
WEEKEND_COLUMNS = ("weekend_end", "charts", "status", "missing", "filled", "none_on_chart", "unmatched",
                   "captures_read", "capture_url", "notes")
EXAMPLES = 20


# --- reading the archive -------------------------------------------------------------------------

class OutOfTime(Exception):
    pass


def chart_url(year: int, week: int) -> str:
    """The chart stat695data scraped, as old-site links gave it (for logs and the gap report)."""
    return f"http://www.boxofficemojo.com/weekend/chart/?yr={year}&wknd={week:02d}&p=.htm"


def label(year: int, week: int) -> str:
    return f"{year}-{week:02d}"


def parse_label(original: str, keys: set[str], suffix: str = "") -> tuple[int, int] | None:
    """(yr, wknd) of an archived chart URL whose query has exactly ``keys`` (a sort or a page view
    is another URL) and whose week number ends in ``suffix`` (a holiday's ``a`` or ``b`` chart), else None."""
    query = dict(parse_qsl(urlsplit(original).query, keep_blank_values=True))
    if set(query) != keys or query.get("p") != ".htm" or query.get("view", "") != "":
        return None
    week = query["wknd"]
    if suffix:
        if not week.endswith(suffix):
            return None
        week = week[:-len(suffix)]
    try:
        return int(query["yr"]), int(week)
    except ValueError:
        return None


@dataclass
class Reader:
    fetcher: Fetcher
    deadline: float
    cdx: dict[tuple[str, int, str], dict[tuple[int, int], list[Capture]]] = field(default_factory=dict)
    cdx_queries: int = 0

    def get(self, url: str, **kwargs) -> Path:
        if time.monotonic() > self.deadline and not self.fetcher.is_cached(url):
            raise OutOfTime
        return self.fetcher.fetch(url, **kwargs)

    def captures(self, form: str, year: int, week: int) -> list[Capture]:
        """Every capture of a chart in one URL form, from the CDX answer for its week and decade."""
        decade = str(year)[:3]
        key = (form, week, decade)
        if key not in self.cdx:
            pattern, keys, suffix = FORMS[form]
            url = archives.wayback_cdx_url(pattern.format(week=week, suffix=suffix, decade=decade), to=OLD_SITE_END)
            self.cdx_queries += 0 if self.fetcher.is_cached(url) else 1
            found: dict[tuple[int, int], list[Capture]] = defaultdict(list)
            for c in archives.parse_wayback_cdx(
                    self.get(url, suffix=".json", validate=archives.validate_wayback_cdx).read_bytes()):
                lab = parse_label(c.original, keys, suffix)
                if lab is not None:
                    found[lab].append(c)
            self.cdx[key] = dict(found)
        return self.cdx[key].get((year, week), [])

    def page(self, c: Capture) -> bom_pages.ChartPage:
        return bom_pages.parse_old_weekend(
            archives.decode_html(self.get(archives.wayback_raw_url(c), suffix=".html").read_bytes()))


def candidates(captures: list[Capture], weekend_end: date) -> list[Capture]:
    """Captures worth reading for a weekend, best first: actuals, newest first, one per timestamp."""
    earliest = archives.parse_ts((sunday_of(weekend_end) + ACTUALS_AFTER).strftime("%Y%m%d"))
    seen: set[str] = set()
    out = []
    for c in sorted(captures, key=lambda c: (c.timestamp, c.original), reverse=True):
        if c.timestamp < earliest or c.status not in (None, 200) or not c.is_html or c.ts14 in seen:
            continue
        seen.add(c.ts14)
        out.append(c)
    return out


def sunday_of(d: date) -> date:
    """The Sunday ending d's weekend: d itself, or the Sunday before a holiday chart's Monday or Tuesday."""
    return d - timedelta(days=(d.weekday() + 1) % 7)


# --- matching ------------------------------------------------------------------------------------

def match_rows(stat_rows: list[dict], chart_rows: list[ChartRow]) -> dict[str, tuple[ChartRow, str]]:
    """stat695 rows (release_id, title, weekend_gross, total_gross, rank) -> chart row and how,
    one to one: by legacy id, then the rest by gross and title."""
    by_key: dict[str, ChartRow] = {}
    for r in chart_rows:
        by_key.setdefault(r.key.lower(), r)
    out: dict[str, tuple[ChartRow, str]] = {}
    used: set[str] = set()
    for s in stat_rows:
        key = s["release_id"].removeprefix(stat695.RELEASE_ID_PREFIX).lower()
        if key in by_key and key not in used:
            out[s["release_id"]] = (by_key[key], "id")
            used.add(key)
    left = [s for s in stat_rows if s["release_id"] not in out]
    rest = [{"key": k, "title": r.title, "weekend_gross": r.weekend_gross, "total_gross": r.total_gross,
             "rank": r.rank} for k, r in by_key.items() if k not in used]
    if left and rest:
        for lid, key, tier in bom_weekend.match_weekend(left, rest):
            out[lid] = (by_key[key], f"tier {tier}")
    return out


# --- one weekend ---------------------------------------------------------------------------------

@dataclass
class Weekend:
    weekend_end: date
    labels: list[tuple[int, int]]
    rows: list[dict]  # every stat695 row of the weekend
    status: str = NOT_FETCHED
    fills: dict[str, dict] = field(default_factory=dict)  # release_id -> FILL_SCHEMA row
    captures_read: int = 0
    capture_urls: list[str] = field(default_factory=list)
    agree: int = 0
    disagree: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def missing(self) -> list[dict]:
        return [r for r in self.rows if r["theaters"] is None]

    @property
    def unsettled(self) -> list[dict]:
        return [r for r in self.missing if r["release_id"] not in self.fills]


def read_weekend(reader: Reader, wk: Weekend) -> None:
    """Settle a weekend's missing counts from its archived charts; sets wk.status. Raises OutOfTime
    (nothing kept for the weekend) and FetchDisabledError."""
    if not wk.missing:
        wk.status = NOTHING_MISSING
        return
    any_capture = busy = False
    runs_past_sunday = wk.weekend_end != sunday_of(wk.weekend_end)
    for form, (_, _, suffix) in FORMS.items():
        if suffix and not runs_past_sunday:
            continue
        caps = [c for y, w in wk.labels for c in reader.captures(form, y, w)]
        cands = candidates(caps, wk.weekend_end)
        any_capture = any_capture or bool(cands)
        for c in cands[:CAPTURES_TRIED]:
            try:
                page = reader.page(c)
            except (OutOfTime, FetchDisabledError):
                raise
            except NotAChart as exc:
                wk.notes.append(f"{c.ts14}: not a chart ({exc})"[:200])
                continue
            except FetchError as exc:  # out of retries (busy or down), or a 404: on to the next
                busy = busy or exc.transient
                wk.notes.append(f"{c.ts14}: {exc}"[:200])
                continue
            if page.end is None or sunday_of(page.end) != sunday_of(wk.weekend_end):
                wk.notes.append(f"{c.ts14}: chart covers {page.start} to {page.end}")
                continue
            if not page.rows:  # a holiday week's own chart from before its films moved to the lettered one
                wk.notes.append(f"{c.ts14}: chart lists no films")
                continue
            view = archives.wayback_view_url(c)
            first = wk.captures_read == 0
            wk.captures_read += 1
            wk.capture_urls.append(view)
            for rid, (row, how) in match_rows(wk.rows, page.rows).items():
                s = next(r for r in wk.rows if r["release_id"] == rid)
                if s["theaters"] is not None:
                    if first and row.theaters is not None:  # stat695data's own count, checked
                        if row.theaters == s["theaters"]:
                            wk.agree += 1
                        else:
                            wk.disagree.append({"release_id": rid, "stat695": s["theaters"], "chart": row.theaters,
                                                "capture_url": view})
                    continue
                if rid in wk.fills:
                    continue
                wk.fills[rid] = {"weekend_end": wk.weekend_end, "release_id": rid, "theaters": row.theaters,
                                 "capture_url": view, "match": how, "chart_weekend_gross": row.weekend_gross}
            if not wk.unsettled:
                wk.status = COMPLETE
                return
    if wk.captures_read:
        wk.status = PARTIAL
    elif busy:
        wk.status = ERROR
    else:
        wk.status = NO_PAGE if any_capture else NO_CAPTURE


# --- the step ------------------------------------------------------------------------------------

def _part(name: str) -> pl.DataFrame | None:
    path = paths.data_build() / name
    return pl.read_parquet(path) if path.is_file() else None


def weekends_to_read(snapshots: pl.DataFrame, releases: pl.DataFrame, charts: pl.DataFrame) -> list[Weekend]:
    """stat695data's weekends, oldest first, each with its chart labels and rows."""
    labels: dict[date, list[tuple[int, int]]] = defaultdict(list)
    for c in charts.sort("weekend_end", "rows", "chart_year", "chart_week",
                         descending=[False, True, False, False]).iter_rows(named=True):
        labels[c["weekend_end"]].append((c["chart_year"], c["chart_week"]))
    titles = releases.select("release_id", "title")
    rows = (snapshots.join(titles, on="release_id", how="left")
            .select("weekend_end", "release_id", "title", "rank", "weekend_gross", "total_gross", "theaters")
            .sort("weekend_end", "rank", "release_id", nulls_last=True))
    out = []
    for (day,), group in rows.group_by("weekend_end", maintain_order=True):
        out.append(Weekend(day, labels.get(day, []), group.to_dicts()))
    return out


def run(fetcher: Fetcher | None = None, deadline: float | None = None, log=print) -> list[Path]:
    """Build step, before the snapshots are published: settle stat695data's missing theater counts
    from archived charts (fetching what's missing), write the fills and the reports."""
    fetcher = fetcher or default_fetcher
    started = time.monotonic()
    own = started + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    snapshots, releases, charts = _part("stat695_snapshots.parquet"), _part("stat695_releases.parquet"), _part(CHARTS)
    if snapshots is None or releases is None or charts is None:
        return []
    weekends = weekends_to_read(snapshots, releases, charts)
    reader = Reader(fetcher, deadline)
    requests_before = fetcher.network_requests
    stopped = None
    for i, wk in enumerate(weekends, 1):
        if not wk.labels:
            wk.status = NO_CAPTURE
            wk.notes.append("stat695data gives no chart label for this weekend")
            continue
        try:
            read_weekend(reader, wk)
        except (OutOfTime, FetchError) as exc:
            # Nothing is kept for a weekend left unfinished: the next pass reads it again.
            wk.fills, wk.captures_read, wk.capture_urls = {}, 0, []
            if isinstance(exc, OutOfTime):
                stopped, wk.status = "time budget", NOT_FETCHED
            elif isinstance(exc, FetchDisabledError):
                wk.status = NOT_CACHED
            else:  # the CDX answer for its week couldn't be read: busy, down, or an outage page
                wk.status = ERROR
                wk.notes.append(f"CDX: {exc}"[:200])
        if i % LOG_EVERY == 0 or i == len(weekends):
            log(f"  theaters: {i}/{len(weekends)} weekends, {dict(Counter(w.status for w in weekends[:i]))}, "
                f"{fetcher.network_requests - requests_before} requests, {(time.monotonic() - started) / 60:.1f} min")
    if all(w.status in (NOT_CACHED, NOTHING_MISSING) for w in weekends) and any(w.status == NOT_CACHED for w in weekends):
        raise FetchDisabledError("no archived weekend chart is cached in data/raw/ (data is fetched in CI)")

    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    fills = pl.DataFrame([f for w in weekends for f in w.fills.values()], schema=FILL_SCHEMA) \
        .sort("weekend_end", "release_id")
    out = build_dir / FILLS
    fills.write_parquet(out)
    write_weekends(weekends, build_dir / WEEKENDS)
    report = make_report(weekends, fills, stopped=stopped, cdx_queries=reader.cdx_queries,
                         requests=fetcher.network_requests - requests_before,
                         minutes=(time.monotonic() - started) / 60)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    log(f"  theaters: {report['filled']} of {report['rows_missing']} missing counts filled "
        f"({report['none_on_chart']} listed with none, {report['unsettled']} unsettled) on "
        f"{report['weekends']} weekends {report['statuses']}; {report['stat695_checked']} of stat695data's own counts "
        f"checked, {report['disagreements']} differ; {report['cdx_queries']} CDX queries, {report['requests']} "
        f"requests in {report['minutes']} min" + (f"; stopped: {stopped}" if stopped else ""))
    return [out]


def write_weekends(weekends: list[Weekend], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(WEEKEND_COLUMNS)
        for wk in weekends:
            filled = sum(1 for f in wk.fills.values() if f["theaters"] is not None)
            w.writerow([wk.weekend_end.isoformat(), " ".join(label(y, n) for y, n in wk.labels), wk.status,
                        len(wk.missing), filled, len(wk.fills) - filled, len(wk.unsettled), wk.captures_read,
                        wk.capture_urls[0] if wk.capture_urls else "", " | ".join(wk.notes)])


def _close(a: int | None, b: int | None, tol: float = 0.02) -> bool:
    """Grosses within ``tol`` of each other (the chart may have been revised since stat695data's scrape)."""
    return a is not None and b is not None and abs(a - b) <= tol * max(a, b, 1)


def make_report(weekends: list[Weekend], fills: pl.DataFrame, *, stopped: str | None, cdx_queries: int,
                requests: int, minutes: float) -> dict:
    statuses = Counter(w.status for w in weekends)
    filled = fills.filter(pl.col("theaters").is_not_null())
    # stat695data's NA is a count with a comma: one under 1,000 here is worth a look.
    small = filled.filter(pl.col("theaters") < 1000).sort("weekend_end").head(EXAMPLES)
    gross_rows = {(w.weekend_end, r["release_id"]): r["weekend_gross"] for w in weekends for r in w.rows}
    differs = [f for f in fills.iter_rows(named=True)
               if not _close(gross_rows.get((f["weekend_end"], f["release_id"])), f["chart_weekend_gross"])]
    disagree = [{"weekend_end": w.weekend_end, **d} for w in weekends for d in w.disagree]
    gaps = [{"weekend_end": w.weekend_end, "status": w.status, "unsettled": len(w.unsettled),
             "chart": chart_url(*w.labels[0]) if w.labels else None,
             "unsettled_rows": [{"release_id": r["release_id"], "title": r["title"], "weekend_gross": r["weekend_gross"]}
                                for r in sorted(w.unsettled, key=lambda r: -(r["weekend_gross"] or 0))[:5]],
             "notes": " | ".join(w.notes)[:300]}
            for w in weekends if w.status in GAPS]
    return {
        "weekends": len(weekends),
        "statuses": dict(statuses),
        "rows_missing": sum(len(w.missing) for w in weekends),
        "filled": filled.height,
        "none_on_chart": fills.height - filled.height,
        "unsettled": sum(len(w.unsettled) for w in weekends),
        "matches": dict(Counter(fills["match"].to_list())),
        "stat695_checked": sum(w.agree + len(w.disagree) for w in weekends),
        "disagreements": len(disagree),
        "disagreement_examples": disagree[:EXAMPLES],
        "fills_under_1000": filled.filter(pl.col("theaters") < 1000).height,
        "fills_under_1000_examples": small.to_dicts(),
        "gross_differs": len(differs),
        "gross_differs_examples": differs[:EXAMPLES],
        "first_unfetched": next((w.weekend_end for w in weekends if w.status in RETRY), None),
        # Complete: nothing left that another pass could fetch (charts never archived don't count).
        "complete": not any(w.status in RETRY for w in weekends),
        "stopped": stopped,
        "gaps": gaps,
        "cdx_queries": cdx_queries,
        "requests": requests,
        "minutes": round(minutes, 1),
    }


# --- publishing ----------------------------------------------------------------------------------

def fills_table(path: Path | None = None) -> pl.DataFrame | None:
    """The counts the last run of this step settled (None if it hasn't run)."""
    path = path or paths.data_build() / FILLS
    return pl.read_parquet(path) if path.is_file() else None


def apply(snapshots: pl.DataFrame, fills: pl.DataFrame | None) -> pl.DataFrame:
    """Put the settled counts in stat695data's rows: ``theaters`` where it had none, and
    ``theaters_capture_url``, the chart they were read from (also when it lists none). Every other
    row gets a null ``theaters_capture_url``: its count is its source's own."""
    if fills is None or not fills.height:
        return snapshots.with_columns(pl.lit(None, pl.String).alias("theaters_capture_url"))
    f = fills.select("weekend_end", "release_id", pl.col("theaters").alias("_t"),
                     pl.col("capture_url").alias("_url"), pl.lit(True).alias("_settled"))
    out = snapshots.join(f, on=["weekend_end", "release_id"], how="left")
    use = (pl.col("source") == stat695.SOURCE) & pl.col("theaters").is_null() & pl.col("_settled").fill_null(False)
    return out.with_columns(
        pl.when(use).then(pl.col("_t")).otherwise(pl.col("theaters")).cast(pl.Int32).alias("theaters"),
        pl.when(use).then(pl.col("_url")).otherwise(None).cast(pl.String).alias("theaters_capture_url"),
    ).drop("_t", "_url", "_settled")
