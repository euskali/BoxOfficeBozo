"""Worldwide grosses from Box Office Mojo's worldwide charts, as the Wayback Machine archived them.

Box Office Mojo itself is never fetched. Three kinds of page are read:

* **The old site's yearly worldwide chart**, 1989 to 2018
  (``/yearly/chart/?view2=worldwide&yr=1993&p=.htm``): every film it tracked that year, with its
  rank, title (linking ``/movies/?id=<legacy id>.htm``, the ids stat695 uses), studio, and
  worldwide, domestic and overseas grosses in millions of dollars to one decimal ("$983.8"), in
  thousands ("$4.4k"), or "n/a". The old site moved in October 2019 and these URLs redirect to
  the new one after that, so only captures from before ``OLD_SITE_END`` are asked for.
* **The new site's yearly worldwide chart**, 2019 on (``/year/world/2019/``): the year's top 200
  release groups (``/releasegroup/gr…/``) with worldwide, domestic and international grosses to
  the dollar, "-" where there's none. The new site has these pages back to 1977, but before 1999
  most films have no international figure on them (6 of 1993's top 50 do), so the old site's
  charts are read through 2018.
* **The new site's lifetime worldwide chart** (``/chart/ww_top_lifetime_gross/?area=XWW``), every
  run of a film counted, with its IMDb id and year: the first ``LIFETIME_PAGES`` pages of 200.
  The later pages are rarely archived (in Dec 2026 the newest capture of 401-600 was from July
  2024), so the list would mix dates.

The newest capture of each page is read. The new site's pages change as films keep earning, so
their capture lookups carry the month as a ``#tag`` (never sent) and are asked again each month;
the old site's captures don't change. A page is cached reduced to the rows read from it, and a
capture that isn't the expected chart (a redirect, an error page) is cached as unreadable, so it
isn't fetched again, and the next newest is tried, as it is when a capture can't be fetched at
all (a 404). Only a capture the Wayback Machine was too busy to serve leaves the page for another
pass. The cached captures carry ``PARSE_VERSION`` in their ``#tag``: bump it when the parsers
change, so captures cached as unreadable are read again.

A page that appears twice on the lifetime chart's two pages (captured on different days, a film
mid-run can be on both) keeps its row from the newer capture.

Matching to the published titles:

* old site: the legacy id is a release's ``source_key``, which gives its title;
* lifetime chart: the IMDb id is the ``title_id``;
* new site yearly, and the old site's rows whose legacy id isn't one of ours (from 2017 our
  releases come from the new site, keyed by its ``rl`` ids): matched to a release by its title
  (the release's own, or with its re-release label), its year (within one) and its domestic gross.
  Our figure is the release's highest total on the weekend chart by the day the chart was
  captured, which a small film leaves before its run ends, so for the same title it may be short
  of the chart's (down to ``MIN_SHARE``); when one title only contains the other, or nearly
  matches it, the grosses must agree within ``CLOSE``. The old site's rounding (to $0.1 million,
  or $0.1 thousand) is allowed for. Two looser tiers come last, each taking a match only when
  exactly one release fits and no other chart row has it: the same figure (within ``SAME``) under
  a title that shares most of its words (Ocean's 8 and Ocean's Eight), and the same title (or one
  the start of the other) within ``WIDE_YEARS`` and any share of the gross, since the chart's year
  is the film's first anywhere and the weekend chart may have caught only a weekend of it. A row
  with no domestic gross never opened in the US: nothing to match.

Writes ``site/public/data/worldwide.parquet`` (one row per chart row) and
``data/build/worldwide_report.json``.
"""

from __future__ import annotations

import json
import re
import time
from bisect import bisect_right
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import polars as pl
from rapidfuzz import fuzz

from .. import archives, htmltables, match, paths
from ..manual import load_manual
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import distributors
from .bom_pages import legacy_key

REPORT = "worldwide_report.json"
LINKS = "worldwide_links.csv"
OLD_FIRST, OLD_LAST = 1989, 2018
NEW_FIRST = 2019
OLD_SITE_END = "20191010"  # the old site's URLs redirect to the new site after this
LIFETIME_PAGES = 2  # 200 films a page: the top 400
CAPTURES_TRIED = 3  # the newest captures tried for a page before giving up on it
PARSE_VERSION = 1  # bump when the parsers change, so cached captures are read again
OWN_MINUTES = 30  # this step's own time budget a build (the first full read is about 90 requests)
MIN_SHARE = 0.5  # our last charted total must be at least this share of the chart's domestic gross
CLOSE = 0.02  # ...and no more than this over it; within this either way when the titles differ
FUZZY_MIN = 92
SAME = 0.005  # same_gross: our total within this of the chart's domestic gross...
SAME_TITLE_MIN = 80  # ...and the titles share at least this much (rapidfuzz token_set_ratio)
WIDE_YEARS = 2  # only_title: the years searched either side of the chart's

OLD_URL = "http://www.boxofficemojo.com/yearly/chart/?view2=worldwide&yr={year}&p=.htm"
NEW_URL = "https://www.boxofficemojo.com/year/world/{year}/"
LIFETIME_URL = "https://www.boxofficemojo.com/chart/ww_top_lifetime_gross/?area=XWW"

YEAR, LIFETIME = "year", "lifetime"
SCHEMA = {
    "chart": pl.String,  # "year" (a yearly chart) or "lifetime"
    "chart_year": pl.Int32,  # the yearly chart's year; on the lifetime chart, the film's year
    "rank": pl.Int32,
    "title": pl.String,  # as the chart has it
    "studio": pl.String,  # the old site's studio column, spelled out like the releases' ("Buena Vista"
                          # for "BV") where the distributors step found the name; NULL on the new site
    "mojo_key": pl.String,  # legacy id (old site), release group gr… (new yearly) or IMDb tt… (lifetime)
    "title_id": pl.String,  # NULL when no title matched
    "release_id": pl.String,  # yearly charts, when matched to a release
    "worldwide": pl.Int64,
    "domestic": pl.Int64,
    "international": pl.Int64,
    "is_rounded": pl.Boolean,  # the old site's figures: rounded to $0.1 million (or $0.1 thousand)
    "captured": pl.Date,
    "capture_url": pl.String,
    "match_method": pl.String,
}
METHODS = {
    "legacy_id": "the old site's film id is one of our releases",
    "imdb_id": "the IMDb id is one of our titles",
    "title_gross": "same title (or title and re-release label), year within one, our last charted total "
                   "between half of its domestic gross and 2% over it",
    "contained_gross": "one title is the other with more words (Dark Phoenix, X-Men: Dark Phoenix), "
                       "year within one, domestic gross within 2%",
    "fuzzy_gross": "near-identical title, year within one, domestic gross within 2%",
    "same_gross": "the only release, year within one, whose total is within 0.5% of the domestic gross, "
                  "with a title sharing words with the chart's (Ocean's 8, Ocean's Eight)",
    "only_title": "the only release of the same title (or one inside the other, same numbers), year within "
                  "two, our last charted total no more than 2% over the domestic gross",
    "manual_link": "linked by hand (data/manual/worldwide_links.csv): the same release under a title "
                   "worded another way",
    "unmatched": "no title matched (often a film that never opened in the US)",
}


class NotAChart(ValueError):
    """The capture isn't the expected worldwide chart (a redirect or an error page, say)."""


# --- pages ---------------------------------------------------------------------------------------

def month_tag(today: date) -> str:
    return f"{today.year}-{today.month:02d}"


def lifetime_url(page: int) -> str:
    return LIFETIME_URL if page == 0 else f"{LIFETIME_URL}&offset={page * 200}"


def pages(today: date) -> list[dict]:
    """Every page to read: kind, year (or lifetime page), target URL, and the CDX window and tag."""
    out = [{"kind": "old", "key": str(y), "year": y, "url": OLD_URL.format(year=y), "to": OLD_SITE_END,
            "tag": None} for y in range(OLD_FIRST, OLD_LAST + 1)]
    tag = month_tag(today)
    out += [{"kind": "new", "key": str(y), "year": y, "url": NEW_URL.format(year=y), "to": None, "tag": tag}
            for y in range(NEW_FIRST, today.year + 1)]
    out += [{"kind": "lifetime", "key": f"lifetime-{p + 1}", "year": None, "url": lifetime_url(p), "to": None,
             "tag": tag} for p in range(LIFETIME_PAGES)]
    return out


# --- values --------------------------------------------------------------------------------------

_OLD_MONEY = re.compile(r"^\$(?P<n>[\d,]*\.?\d+)(?P<k>k)?$")
_NEW_MONEY = re.compile(r"^\$[\d,]+$")
_LEGACY_RE = re.compile(r"/movies/\?id=(?P<id>[^&#]+?)\.htm", re.I)
_GROUP_RE = re.compile(r"/releasegroup/(?P<id>gr\d+)")
_TT_RE = re.compile(r"/title/(?P<id>tt\d+)")


def old_money(text: str) -> int | None:
    """'$1,067.0' is millions, '$4.4k' thousands, 'n/a' none."""
    m = _OLD_MONEY.match(text.strip())
    if not m:
        return None
    try:
        n = Decimal(m["n"].replace(",", ""))
    except InvalidOperation:
        return None
    return int(n * (1_000 if m["k"] else 1_000_000))


def new_money(text: str) -> int | None:
    text = text.strip()
    return int(text[1:].replace(",", "")) if _NEW_MONEY.match(text) else None


def _int(text: str) -> int | None:
    text = text.strip().replace(",", "")
    return int(text) if text.isdigit() else None


def _link(cell: htmltables.Cell, pattern: re.Pattern) -> str | None:
    for href, _ in cell.links:
        m = pattern.search(href)
        if m:
            return m["id"]
    return None


def _h1(page: htmltables.Page) -> str:
    return next((text for tag, text in page.headings if tag == "h1"), "")


# --- parsers -------------------------------------------------------------------------------------

def parse_old(html: str, year: int) -> list[dict]:
    """The old site's yearly worldwide chart: Rank, Title, Studio, Worldwide, Domestic / %, Overseas / %."""
    page = htmltables.parse(html)
    if f"{year} worldwide grosses" not in _h1(page).lower():
        raise NotAChart(f"not the old site's {year} worldwide chart (h1 {_h1(page)!r}, title {page.title!r})")
    rows = []
    for table in page.tables:
        head = next((r for r in table.rows if r.cells and r.cells[0].text.lower() == "rank"), None)
        names = [c.text.lower() for c in head.cells] if head else []
        if len(names) < 6 or names[3] != "worldwide" or not names[4].startswith("domestic") \
                or not names[5].startswith("overseas"):
            continue
        for r in table.rows:
            cells = r.cells
            if len(cells) < 8 or _int(cells[0].text) is None:
                continue
            rows.append({"rank": _int(cells[0].text), "title": cells[1].text,
                         "mojo_key": _link(cells[1], _LEGACY_RE), "studio": cells[2].text or None,
                         "worldwide": old_money(cells[3].text), "domestic": old_money(cells[4].text),
                         "international": old_money(cells[6].text), "year": year})
        if rows:
            break
    if not rows:
        raise NotAChart(f"the old site's {year} worldwide chart has no rows")
    return rows


def _body_table(page: htmltables.Page) -> tuple[htmltables.Table, dict[str, int]] | None:
    for table in page.tables:
        if "mojo-body-table" not in table.classes or not table.rows:
            continue
        head = table.rows[0]
        index: dict[str, int] = {}
        for i, c in enumerate(head.cells):
            name = c.text.lower()
            if name == "%":  # the share after Domestic, then after International
                name = "domestic %" if "domestic %" not in index else "international %"
            index.setdefault(name, i)
        return table, index
    return None


def parse_new(html: str, year: int) -> list[dict]:
    """The new site's yearly worldwide chart: Rank, Release Group, Worldwide, Domestic, %, International, %."""
    page = htmltables.parse(html)
    if _h1(page).strip().lower() != f"{year} worldwide box office":
        raise NotAChart(f"not the new site's {year} worldwide chart (h1 {_h1(page)!r})")
    found = _body_table(page)
    need = ("rank", "release group", "worldwide", "domestic", "international")
    if found is None or any(n not in found[1] for n in need):
        raise NotAChart(f"the {year} worldwide chart has no table with {', '.join(need)}")
    table, ix = found
    rows = []
    for r in table.rows[1:]:
        cells = r.cells
        if len(cells) <= max(ix[n] for n in need) or _int(cells[ix["rank"]].text) is None:
            continue
        group = cells[ix["release group"]]
        rows.append({"rank": _int(cells[ix["rank"]].text), "title": group.text, "mojo_key": _link(group, _GROUP_RE),
                     "studio": None, "worldwide": new_money(cells[ix["worldwide"]].text),
                     "domestic": new_money(cells[ix["domestic"]].text),
                     "international": new_money(cells[ix["international"]].text), "year": year})
    if not rows:
        raise NotAChart(f"the {year} worldwide chart has no rows")
    return rows


def parse_lifetime(html: str) -> list[dict]:
    """The new site's top lifetime grosses, worldwide: Rank, Title, Worldwide/Domestic/Foreign Lifetime Gross, Year."""
    page = htmltables.parse(html)
    if _h1(page).strip().lower() != "top lifetime grosses":
        raise NotAChart(f"not the top lifetime grosses chart (h1 {_h1(page)!r})")
    found = _body_table(page)
    need = ("rank", "title", "worldwide lifetime gross", "domestic lifetime gross", "foreign lifetime gross", "year")
    if found is None or any(n not in found[1] for n in need):
        raise NotAChart("the lifetime chart isn't the worldwide one (no Worldwide Lifetime Gross column)")
    table, ix = found
    rows = []
    for r in table.rows[1:]:
        cells = r.cells
        if len(cells) <= max(ix[n] for n in need) or _int(cells[ix["rank"]].text) is None:
            continue
        title = cells[ix["title"]]
        rows.append({"rank": _int(cells[ix["rank"]].text), "title": title.text, "mojo_key": _link(title, _TT_RE),
                     "studio": None, "worldwide": new_money(cells[ix["worldwide lifetime gross"]].text),
                     "domestic": new_money(cells[ix["domestic lifetime gross"]].text),
                     "international": new_money(cells[ix["foreign lifetime gross"]].text),
                     "year": _int(cells[ix["year"]].text)})
    if not rows:
        raise NotAChart("the lifetime chart has no rows")
    return rows


def reducer(kind: str, year: int | None):
    """What gets cached for a capture: its rows, or why it isn't the chart (so it's skipped next time)."""
    def reduce(body: bytes) -> bytes:
        html = archives.decode_html(body)
        try:
            rows = (parse_old(html, year) if kind == "old" else parse_new(html, year) if kind == "new"
                    else parse_lifetime(html))
        except NotAChart as exc:
            return json.dumps({"ok": False, "error": str(exc)[:300]}).encode("utf-8")
        return json.dumps({"ok": True, "rows": rows}, ensure_ascii=False).encode("utf-8")
    return reduce


# --- fetching ------------------------------------------------------------------------------------

class OutOfTime(Exception):
    pass


def read_page(fetcher: Fetcher, page: dict, deadline: float) -> dict:
    """The newest readable capture's rows: {"status", "rows", "captured", "capture_url", "error"}.
    Past the deadline only what's cached is read; anything else raises OutOfTime."""
    def get(url: str, **kwargs) -> bytes:
        if time.monotonic() > deadline and not fetcher.is_cached(url):
            raise OutOfTime
        return fetcher.fetch(url, **kwargs).read_bytes()

    cdx = archives.wayback_cdx_url(page["url"], to=page["to"]) + (f"#{page['tag']}" if page["tag"] else "")
    captures = archives.parse_wayback_cdx(get(cdx, suffix=".json", validate=archives.validate_wayback_cdx))
    captures = sorted((c for c in captures if c.status in (None, 200) and c.is_html),
                      key=lambda c: c.timestamp, reverse=True)
    if not captures:
        return {"status": "no_capture", "rows": []}
    notes, busy = [], False
    for c in captures[:CAPTURES_TRIED]:
        try:
            body = get(f"{archives.wayback_raw_url(c)}#parse{PARSE_VERSION}", suffix=".json",
                       reduce=reducer(page["kind"], page["year"]))
        except FetchDisabledError:
            raise
        except FetchError as exc:
            # Out of retries (the archive busy or down): another pass may get it. Anything else
            # (a 404, a redirect off the allowlist) won't change, so on to the next capture.
            busy = busy or exc.transient
            notes.append(f"{c.ts14}: {exc}"[:200])
            continue
        doc = json.loads(body)
        if doc.get("ok"):
            return {"status": "ok", "rows": doc["rows"], "captured": c.timestamp.date().isoformat(),
                    "capture_url": archives.wayback_view_url(c)}
        notes.append(f"{c.ts14}: {doc.get('error')}")
    return {"status": "error" if busy else "unreadable", "rows": [], "error": "; ".join(notes)[:500]}


# --- matching ------------------------------------------------------------------------------------

def release_frame(site_dir: Path) -> pl.DataFrame:
    """Each release with its title, year, re-release label, and its weekends on our charts with
    its highest total by each (``days`` and ``totals``, oldest first), and its ``final_gross``
    where it has one (a film on no weekend chart has only that)."""
    releases = pl.read_parquet(site_dir / "releases.parquet")
    weekly = (pl.scan_parquet(site_dir / "snapshots.parquet")
              .filter(pl.col("total_gross").is_not_null())
              .group_by("release_id")
              .agg(pl.col("weekend_end").sort_by("weekend_end").alias("days"),
                   pl.col("total_gross").sort_by("weekend_end").cum_max().alias("totals"))
              .collect())
    year = pl.coalesce(pl.col("release_date"), pl.col("first_weekend")).dt.year()
    final = pl.col("final_gross") if "final_gross" in releases.columns else pl.lit(None, pl.Int64).alias("final_gross")
    return (releases.join(weekly, on="release_id", how="left")
            .select("release_id", "title_id", "source_key", "title", "label", year.alias("year"), "days", "totals",
                    final))


def _gross_at(c: dict, day: date) -> int | None:
    """A release's highest total on our charts on or before ``day``."""
    i = bisect_right(c["days"], day) - 1
    return c["totals"][i] if i >= 0 else None


def _slack(row: dict) -> int:
    """How far the old site's rounding can put a domestic figure off: half its last digit. A whole
    tenth of a million may be "$0.9" (millions) or "$900.0k", so it gets the wider allowance."""
    if not row["is_rounded"]:
        return 0
    return 50_000 if row["domestic"] % 100_000 == 0 else 50


def _close(a: int | None, b: int | None, tol: float, slack: int = 0) -> bool:
    return a is not None and b is not None and b > 0 and abs(a - b) <= tol * b + slack


def _under(ours: int | None, theirs: int, slack: int = 0, share: float = MIN_SHARE) -> bool:
    """Our total is the last one a release had on the weekend chart, so it can fall short of the
    final domestic gross (a small film drops off the chart early), but never by much more than half
    (``share``)."""
    return ours is not None and ours > 0 and theirs * share - slack <= ours <= theirs * (1 + CLOSE) + slack


def _contains(a: str, b: str) -> bool:
    short, long = sorted((a, b), key=len)
    return len(short) >= 4 and f" {short} " in f" {long} "


_TITLE_YEAR = re.compile(r"\s*\((?:19|20)\d\d\)\s*$")  # "Alice in Wonderland (2010)"


def _starts(a: str, b: str) -> bool:
    """One title is the other with more words after it (Jujutsu Kaisen 0: The Movie)."""
    short, long = sorted((a, b), key=len)
    return len(short) >= 4 and f"{long} ".startswith(f"{short} ")


_RERELEASE = re.compile(r"anniversary|re-?release|re-?issue", re.I)


def match_titles(rows: list[dict], releases: pl.DataFrame, taken: set[str] | None = None) -> None:
    """Match yearly chart rows to releases by title, year and domestic gross, in place. The last,
    looser tiers pass over releases in ``taken`` (another chart row's), and add theirs to it."""
    taken = set() if taken is None else taken
    by_year: dict[int, list[dict]] = {}
    for r in releases.filter(pl.col("year").is_not_null() & pl.col("days").is_not_null()).iter_rows(named=True):
        names = {match.norm(r["title"])}
        if r["label"]:
            names.add(match.norm(f"{r['title']} {r['label']}"))
        by_year.setdefault(r["year"], []).append({**r, "names": names})
    for row in rows:
        dom = row["domestic"]
        if dom is None:
            continue
        slack = _slack(row)
        day = row["captured"]
        name = match.norm(_TITLE_YEAR.sub("", row["title"]))
        nums = match.numbers(name)
        year = row["chart_year"]
        rerelease = bool(_RERELEASE.search(row["title"]))
        near = [c for y in (year - 1, year, year + 1) for c in by_year.get(y, [])]
        tiers = (
            ("title_gross", lambda c: name in c["names"] and _under(_gross_at(c, day), dom, slack)),
            ("contained_gross", lambda c: _close(_gross_at(c, day), dom, CLOSE, slack) and any(
                _contains(name, n) and match.numbers(n) == nums for n in c["names"])),
            ("fuzzy_gross", lambda c: _close(_gross_at(c, day), dom, CLOSE, slack) and any(
                fuzz.ratio(name, n) >= FUZZY_MIN and match.numbers(n) == nums for n in c["names"])),
        )
        for method, ok in tiers:
            found = [c for c in near if ok(c)]
            if found:
                best = min(found, key=lambda c: abs(_gross_at(c, day) - dom))
                row.update(release_id=best["release_id"], title_id=best["title_id"], match_method=method)
                break
        else:
            # Last, two looser tiers that take only a single candidate.
            wide = [c for y in range(year - WIDE_YEARS, year + WIDE_YEARS + 1) for c in by_year.get(y, [])]
            loose = (
                # The same figure, with a title that differs more than a spelling would (Ocean's 8,
                # Ocean's Eight; Star Wars: The Last Jedi, Star Wars: Episode VIII - The Last Jedi).
                ("same_gross", near, lambda c: _close(_gross_at(c, day), dom, SAME, slack) and any(
                    fuzz.token_set_ratio(name, n) >= SAME_TITLE_MIN for n in c["names"])),
                # The same title (or one the start of the other, with the same numbers) and the only
                # one, within two years: the chart's year is the film's first anywhere, and a film
                # often opens here a year or two later. Our total may be far under the chart's when
                # the weekend chart only caught a weekend or two, never over it. A re-release only
                # for a re-release (Scoob!'s 2020 run isn't its 2021 re-release).
                ("only_title", wide, lambda c: _under(_gross_at(c, day), dom, slack, share=0)
                    and bool(c["label"]) == rerelease and any(
                        (n == name or _starts(name, n)) and match.numbers(n) == nums for n in c["names"])),
            )
            for method, pool, ok in loose:
                found = [c for c in pool if c["release_id"] not in taken and ok(c)]
                if len(found) == 1:
                    row.update(release_id=found[0]["release_id"], title_id=found[0]["title_id"], match_method=method)
                    taken.add(found[0]["release_id"])
                    break


def match_rows(rows: list[dict], releases: pl.DataFrame, titles: pl.DataFrame,
               links: list[dict] = ()) -> list[str]:
    """Fill title_id, release_id and match_method on every row, in place. Returns the links
    (worldwide_links.csv) that matched nothing: no such chart row, or no such release."""
    by_key = {k: (rid, tid) for k, rid, tid in releases.select("source_key", "release_id", "title_id").iter_rows()
              if k}
    # The same legacy id read another way (stat695data's ``elizabeth%A0`` is the chart's ``elizabeth``):
    # compared in one form, where that form names one release.
    loose: dict[str, list[tuple[str, str]]] = {}
    for k, v in by_key.items():
        loose.setdefault(legacy_key(k), []).append(v)
    one_loose = {k: vs[0] for k, vs in loose.items() if len(vs) == 1}
    linked = {(link["chart_year"], link["mojo_key"]): link for link in links}
    used = set()
    known = set(titles["title_id"].to_list())
    for row in rows:
        row.update(title_id=None, release_id=None, match_method="unmatched")
        link = linked.get((row["chart_year"], row["mojo_key"])) if row["chart"] == YEAR else None
        found = by_key.get(row["mojo_key"]) or one_loose.get(legacy_key(row["mojo_key"]))
        if row["site"] == "old" and found:
            rid, tid = found
            row.update(release_id=rid, title_id=tid, match_method="legacy_id")
        elif link and link["source_key"] in by_key:
            rid, tid = by_key[link["source_key"]]
            row.update(release_id=rid, title_id=tid, match_method="manual_link")
            used.add((row["chart_year"], row["mojo_key"]))
        elif row["chart"] == LIFETIME and row["mojo_key"] in known:
            row.update(title_id=row["mojo_key"], match_method="imdb_id")
    yearly = [r for r in rows if r["chart"] == YEAR]
    pending = [r for r in yearly if r["match_method"] == "unmatched"]
    match_titles(pending, releases, {r["release_id"] for r in yearly if r["release_id"]})
    return [f"{k[0]} {k[1]} ({link['chart_title']} -> {link['source_key']})"
            for k, link in linked.items() if k not in used]


def newest_lifetime_rows(rows: list[dict]) -> list[dict]:
    """The lifetime chart's two pages are captured on different days, so a film mid-run can be on
    both: keep its row from the newer capture (the better rank on a tie)."""
    best: dict[str, dict] = {}
    for r in rows:
        if r["chart"] == LIFETIME:
            k = r["mojo_key"] or r["title"]
            b = best.get(k)
            if b is None or (r["captured"], -(r["rank"] or 0)) > (b["captured"], -(b["rank"] or 0)):
                best[k] = r
    keep = {id(r) for r in best.values()}
    return [r for r in rows if r["chart"] != LIFETIME or id(r) in keep]


# --- the step ------------------------------------------------------------------------------------

def unmatched_rows(rows: list[dict]) -> list[dict]:
    """The unmatched rows that had a domestic gross (a row with none never opened in the US, so
    there is nothing to match), for the report and the build log: biggest domestic gross first."""
    out = [{"chart": r["chart"], "year": r["chart_year"], "rank": r["rank"], "title": r["title"],
            "mojo_key": r["mojo_key"], "domestic": r["domestic"], "site": r["site"]}
           for r in rows if r["match_method"] == "unmatched" and r["domestic"]]
    return sorted(out, key=lambda r: (-r["domestic"], r["chart"], r["year"] or 0, r["title"]))


NEAR_MIN = 70  # how alike a title must be (token-set ratio) to be listed as a near miss
NEAR_YEARS = 3


def near_misses(missed: list[dict], releases: pl.DataFrame, limit: int = 3) -> None:
    """For each unmatched row in ``missed``, list (in place, as ``near``) our releases whose title
    is most like its own, year within three, charted or not: for a person to decide whether one
    is the same release and link it in worldwide_links.csv."""
    cands = []
    for r in releases.iter_rows(named=True):
        names = {match.norm(r["title"])}
        if r["label"]:
            names.add(match.norm(f"{r['title']} {r['label']}"))
        cands.append({**r, "names": names})
    for m in missed:
        name = match.norm(_TITLE_YEAR.sub("", m["title"]))
        year = m["year"]
        scored = []
        for c in cands:
            if year is not None and c["year"] is not None and abs(c["year"] - year) > NEAR_YEARS:
                continue
            score = max(fuzz.token_set_ratio(name, n) for n in c["names"])
            if score >= NEAR_MIN:
                total = c["totals"][-1] if c["totals"] else c.get("final_gross")
                scored.append((score, c["source_key"], c["title"], c["label"], c["year"], total))
        scored.sort(key=lambda s: (-s[0], s[1] or ""))
        m["near"] = [{"score": round(s[0]), "source_key": s[1], "title": s[2], "label": s[3], "year": s[4],
                      "total": s[5]} for s in scored[:limit]]


def build_rows(results: list[tuple[dict, dict]]) -> list[dict]:
    out = []
    for page, res in results:
        for r in res["rows"]:
            out.append({
                "chart": LIFETIME if page["kind"] == "lifetime" else YEAR,
                "chart_year": r["year"], "rank": r["rank"], "title": r["title"], "studio": r.get("studio"),
                "mojo_key": r["mojo_key"], "worldwide": r["worldwide"], "domestic": r["domestic"],
                "international": r["international"], "is_rounded": page["kind"] == "old",
                "captured": date.fromisoformat(res["captured"]), "capture_url": res["capture_url"],
                "site": "old" if page["kind"] == "old" else "new",
            })
    return out


def run(fetcher: Fetcher | None = None, today: date | None = None, deadline: float | None = None) -> list[Path]:
    """Build step, after the titles are published: read every chart page (fetching what's missing),
    match its rows to our titles, write worldwide.parquet."""
    fetcher = fetcher or default_fetcher
    today = today or datetime.now(timezone.utc).date()
    own = time.monotonic() + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    site_dir, build_dir = paths.site_data(), paths.data_build()
    results: list[tuple[dict, dict]] = []
    report_pages = []
    stopped = None
    for page in pages(today):
        # Past the deadline, pages already cached are still read.
        try:
            res = read_page(fetcher, page, deadline)
        except OutOfTime:
            stopped = "time budget"
            res = {"status": "not_fetched", "rows": []}
        except FetchDisabledError:
            res = {"status": "not_cached", "rows": []}
        except FetchError as exc:
            res = {"status": "error", "rows": [], "error": str(exc)[:300]}
        results.append((page, res))
        report_pages.append({"page": f"{page['kind']} {page['key']}", "status": res["status"], "rows": len(res["rows"]),
                             "captured": res.get("captured"), "error": res.get("error")})
    rows = newest_lifetime_rows(build_rows([(p, r) for p, r in results if r["status"] == "ok"]))
    if not rows and all(r["status"] == "not_cached" for _, r in results):
        raise FetchDisabledError("no worldwide chart is cached in data/raw/ (data is fetched in CI)")
    releases = release_frame(site_dir)
    titles = pl.read_parquet(site_dir / "titles.parquet", columns=["title_id"])
    unused = match_rows(rows, releases, titles, load_manual(LINKS))
    df = pl.DataFrame([{k: r.get(k) for k in SCHEMA} for r in rows], schema=SCHEMA)
    df = distributors.apply(df, distributors.names_table(), column="studio", charted=None)
    out = site_dir / "worldwide.parquet"
    df.write_parquet(out)

    status = Counter(p["status"] for p in report_pages)
    methods = Counter(r["match_method"] for r in rows)
    retry = ("not_fetched", "error", "not_cached")
    missed = unmatched_rows(rows)
    near_misses(missed, releases)
    report = {
        "as_of": today.isoformat(), "rows": len(rows), "pages": report_pages, "page_status": dict(status),
        "match_methods": dict(methods), "stopped": stopped,
        "links_unused": unused,
        "unmatched_no_domestic": methods.get("unmatched", 0) - len(missed),
        "unmatched_with_domestic": missed,
        # Complete: nothing left that another pass could fetch (pages never archived don't count).
        "complete": not any(p["status"] in retry for p in report_pages),
    }
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    matched = sum(n for m, n in methods.items() if m != "unmatched")
    print(f"  worldwide: {len(rows)} chart rows from {status.get('ok', 0)} of {len(report_pages)} pages "
          f"({', '.join(f'{n} {s}' for s, n in sorted(status.items()))}); {matched} matched to a title "
          f"({', '.join(f'{m} {n}' for m, n in sorted(methods.items()))})"
          + (f"; stopped: {stopped}" if stopped else ""))
    if unused:
        print(f"  worldwide: {len(unused)} of {LINKS}'s links matched nothing: {'; '.join(unused)}")
    if methods.get("unmatched"):
        print(f"  worldwide unmatched: {methods['unmatched'] - len(missed)} with no domestic gross; "
              f"{len(missed)} with one (chart, year, rank, key, domestic, title):")
        for m in missed:
            print(f"    {m['chart']} {m['year']} #{m['rank']} {m['mojo_key']} ${m['domestic']:,} {m['title']}")
            for n in m["near"]:
                total = f"${n['total']:,}" if n["total"] is not None else "no total"
                print(f"      near ({n['score']}): {n['source_key']} {n['title']}"
                      + (f" [{n['label']}]" if n["label"] else "") + f" ({n['year']}) {total}")
    return [out]
