"""Archived film pages for the releases whose running total goes backward on our weekend charts.

A total that goes down is sometimes a misprint on Box Office Mojo's chart, and a page about the film
can show the right figure (``data/manual/snapshot_corrections.csv`` cites it). This step only fetches
those pages, so they can be read from the raw-download cache afterwards; it changes no table:

* stat695data's releases (1982-2016): the old site's Weekly tab of the film's page,
  ``/movies/?page=weekly&id=<legacy id>.htm``, which gives its gross to date each Thursday. One CDX
  query per first character of the legacy id lists every film's tab, as the daily step does.
* The weekend step's releases (2017 on): the new site's release page, whose daily table gives the
  gross to date each day. The daily step reads these only for films of $1 million or more.

Box Office Mojo itself is never fetched. Old captures don't change, so each answer and page is
fetched once. Optional, under its own time budget (``OWN_MINUTES``).
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from urllib.parse import parse_qsl, urlsplit

import polars as pl

from .. import archives, paths
from ..archives import Capture
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import daily, stat695

WEEKLY_FILTERS = ("original:.*page=weekly.*", "!original:.*[?&](sort|order)=.*")
CAPTURES_READ = 2  # captures fetched for one film, newest first
OWN_MINUTES = 40


def backward(snapshots: pl.DataFrame) -> list[str]:
    """The releases whose total_gross is lower on some chart than on the one before it."""
    t = (snapshots.filter(pl.col("total_gross").is_not_null()).sort("release_id", "weekend_end")
         .with_columns(pl.col("total_gross").shift(1).over("release_id").alias("prev")))
    return t.filter(pl.col("total_gross") < pl.col("prev"))["release_id"].unique().sort().to_list()


def weekly_key(original: str) -> str | None:
    """The legacy id of an archived Weekly tab URL, else None."""
    q = dict(parse_qsl(urlsplit(original).query, keep_blank_values=True))
    if q.get("page") != "weekly" or set(q) - {"page", "id", "p"}:
        return None
    film = q.get("id", "").lower()
    return film.removesuffix(".htm") or None if film.endswith(".htm") else None


def weekly_cdx_url(letter: str) -> str:
    return archives.wayback_cdx_url(daily.OLD_DAILY_PREFIX.format(c=letter), to=daily.OLD_SITE_END,
                                    filters=WEEKLY_FILTERS)


def newest(captures: list[Capture]) -> list[Capture]:
    by_ts = {c.ts14: c for c in captures if c.status in (None, 200) and c.is_html}
    return [by_ts[ts] for ts in sorted(by_ts, reverse=True)][:CAPTURES_READ]


def run(fetcher: Fetcher | None = None, deadline: float | None = None, log=print) -> None:
    """Build step, after the snapshots are published: fetch the pages into data/raw/."""
    fetcher = fetcher or default_fetcher
    own = time.monotonic() + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    site = paths.site_data()
    rids = backward(pl.read_parquet(site / "snapshots.parquet"))
    rels = {r["release_id"]: r for r in pl.read_parquet(site / "releases.parquet").iter_rows(named=True)}
    before = fetcher.network_requests
    status: Counter = Counter()
    letters: dict[str, dict[str, list[Capture]] | None] = {}

    def cdx(url: str) -> list[Capture]:
        return archives.parse_wayback_cdx(
            fetcher.fetch(url, suffix=".json", validate=archives.validate_wayback_cdx).read_bytes())

    def weekly_captures(key: str) -> list[Capture] | None:
        """A film's Weekly tab captures; None when its letter's list couldn't be had this build."""
        if key[0] not in letters:
            letters[key[0]] = None
            found = defaultdict(list)
            for c in cdx(weekly_cdx_url(key[0])):
                if k := weekly_key(c.original):
                    found[k].append(c)
            letters[key[0]] = found
        got = letters[key[0]]
        return None if got is None else got.get(key, [])

    for rid in rids:
        r = rels[rid]
        key = (r["source_key"] or "").strip().lower()
        if time.monotonic() > deadline:
            status["out of time"] += 1
            continue
        try:
            if r["source"] == stat695.SOURCE:
                caps = weekly_captures(key)
            else:
                rl = r["bom_release_id"] or key
                caps = cdx(archives.wayback_cdx_url(daily.RELEASE_URL.format(rl=rl))) if rl.startswith("rl") else []
            if caps is None:
                status["error"] += 1
                continue
            pages = newest(caps)
            for c in pages:
                fetcher.fetch(archives.wayback_raw_url(c), suffix=".html")
            status["fetched" if pages else "never archived"] += 1
        except FetchDisabledError:
            raise
        except FetchError as exc:  # busy or down: the next build tries again
            status["error"] += 1
            log(f"  totals_pages: {rid}: {exc}"[:200])
    log(f"  totals_pages: {len(rids)} releases with a total that goes down: {dict(status)}, "
        f"{fetcher.network_requests - before} requests")
