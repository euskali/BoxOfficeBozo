"""Full names for the distributors Box Office Mojo's old site abbreviated on its charts ("BV", "Uni.", "TriS").

The 1982-2016 charts (stat695) give each release's distributor as the old site's charts printed
it. The old site's page for a film spelled it out ("Distributor: Buena Vista"), so for each
abbreviation this step reads, in the Wayback Machine, the old page of the biggest film that
charted under it: ``/movies/?id=<legacy id>.htm``, the id stat695 keys releases by. Box Office Mojo
itself is never fetched.

Only captures from before the old site moved (``OLD_SITE_END``) are asked for, the newest
``CAPTURES_TRIED`` of them. A film whose page was never archived, or whose captures don't name a
distributor, passes to the next biggest film, up to ``FILMS_TRIED``; original releases come
before re-issues, whose pages are archived less often. Old captures don't change, so each one is
fetched once: it is cached reduced to its ``<title>`` and the text from its "Distributor:" label
on (``EXCERPT`` characters), and parsed when read, so fixing the parser needs no refetch.

Abbreviations are read biggest first under this step's own time budget (``OWN_MINUTES``); what's
left waits for the next pass (``fetch_status``). An abbreviation with no name found stays as charted.

Writes ``data/build/distributor_names.parquet`` (each abbreviation, its full name, the page read
and its capture), which ``build.publish_tables`` applies to the releases, and
``data/build/distributors_report.json``.
"""

from __future__ import annotations

import html
import json
import re
import time
from collections import Counter
from pathlib import Path

import polars as pl

from .. import archives, paths
from ..fetch import Fetcher, FetchDisabledError, FetchError, default_fetcher
from . import bom_weekend, stat695

REPORT = "distributors_report.json"
NAMES = "distributor_names.parquet"
OLD_SITE_END = "20191010"  # the old site's URLs redirect to the new site after this
FILM_URL = "http://www.boxofficemojo.com/movies/?id={key}.htm"
FILMS_TRIED = 3  # films whose pages are tried for one abbreviation
CAPTURES_TRIED = 2  # captures tried for one film's page, newest first
EXCERPT = 600  # characters cached from the "Distributor:" label on
EXCERPT_VERSION = 1  # bump when what's cached changes, so captures are fetched again
OWN_MINUTES = 150  # this step's own time budget a build (the first full read is about 2,000 requests, ~3 hours)
LOG_TOP = 40  # abbreviations whose names the build log lists

SCHEMA = {
    "charted": pl.String,  # as the old site's charts printed it: "BV"
    "name": pl.String,  # as the film's page spelled it out: "Buena Vista"
    "source_key": pl.String,  # the legacy id of the film whose page was read
    "page_title": pl.String,  # that page's <title>
    "captured": pl.Date,
    "capture_url": pl.String,
}

OK, NO_PAGE, NOT_FETCHED, ERROR, NOT_CACHED = "ok", "no_page", "not_fetched", "error", "not_cached"
RETRY = (NOT_FETCHED, ERROR, NOT_CACHED)  # another pass may still read these


# --- pages ---------------------------------------------------------------------------------------

_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_LABEL = re.compile(r"Distributor:", re.I)
# The label's value runs to the end of its table cell (or a line break, or the next label).
_VALUE = re.compile(r"Distributor:\s*(.*?)(?:</td>|</tr>|<br\s*/?>|Release Date:|$)", re.I | re.S)
_NONE = {"n/a", "na", "none", "unknown", "-", "--"}


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]*$", "", text)  # a tag cut off at the excerpt's end
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text)).split())


def reduce_page(body: bytes) -> bytes:
    """What gets cached for a capture: its <title> and the excerpt from its "Distributor:" label
    (null when it has none: a redirect, an error page, a page about something else)."""
    text = archives.decode_html(body)
    title = _TITLE.search(text)
    label = _LABEL.search(text)
    doc = {"title": _clean(title[1])[:200] if title else None,
           "excerpt": text[label.start(): label.start() + EXCERPT] if label else None}
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def parse_name(excerpt: str | None) -> str | None:
    """The distributor a cached excerpt names: "Distributor: <b><a href=...>Buena Vista</a></b>"."""
    m = _VALUE.match(excerpt or "")
    if not m:
        return None
    name = _clean(m[1])
    if not name or name.lower() in _NONE or len(name) > 80:
        return None
    return name


def plausible(charted: str, name: str) -> bool:
    """Whether the abbreviation's letters appear in the name, in order ("TriS" in "TriStar",
    "WB (NL)" in "Warner Bros. (New Line)"). Not every right name passes ("LGF", Lions Gate Films,
    may be printed "Lionsgate"), so a miss is flagged for a look, never dropped."""
    rest = iter(name.lower())
    return all(ch in rest for ch in charted.lower() if ch.isalnum())


# --- what to read --------------------------------------------------------------------------------

def _part(name: str) -> pl.DataFrame | None:
    path = paths.data_build() / name
    return pl.read_parquet(path) if path.is_file() else None


def abbreviations(releases: pl.DataFrame, snapshots: pl.DataFrame) -> list[dict]:
    """Each distributor as the old site's charts printed it, biggest total gross first, with the
    legacy ids of its films to try: originals before re-issues, then biggest first."""
    gross = snapshots.group_by("release_id").agg(pl.col("total_gross").max().alias("gross"))
    old = (releases.filter(pl.col("distributor").is_not_null() & pl.col("source_key").is_not_null()
                           & ~pl.col("source_key").str.starts_with("rl"))
           .join(gross, on="release_id", how="left")
           .with_columns(pl.col("gross").fill_null(0), pl.col("is_rerelease").fill_null(False)))
    out = []
    for charted, films in old.sort(["is_rerelease", "gross", "source_key"], descending=[False, True, False]) \
            .group_by("distributor", maintain_order=True):
        out.append({"charted": charted[0], "gross": int(films["gross"].sum()),
                    "keys": films["source_key"].unique(maintain_order=True).to_list()})
    return sorted(out, key=lambda a: (-a["gross"], a["charted"]))


# --- fetching ------------------------------------------------------------------------------------

class OutOfTime(Exception):
    pass


def read_name(fetcher: Fetcher, keys: list[str], deadline: float) -> dict:
    """The first full name the films' archived pages give, with the page it came from.
    Past the deadline only what's cached is read; anything else raises OutOfTime."""
    def get(url: str, **kwargs) -> bytes:
        if time.monotonic() > deadline and not fetcher.is_cached(url):
            raise OutOfTime
        return fetcher.fetch(url, **kwargs).read_bytes()

    notes, busy = [], False
    for key in keys[:FILMS_TRIED]:
        try:
            cdx = get(archives.wayback_cdx_url(FILM_URL.format(key=key), to=OLD_SITE_END), suffix=".json",
                      validate=archives.validate_wayback_cdx)
        except FetchDisabledError:
            raise
        except FetchError as exc:
            busy = busy or exc.transient
            notes.append(f"{key}: {exc}"[:200])
            continue
        captures = sorted((c for c in archives.parse_wayback_cdx(cdx) if c.status in (None, 200) and c.is_html),
                          key=lambda c: c.timestamp, reverse=True)
        if not captures:
            notes.append(f"{key}: never archived")
        for c in captures[:CAPTURES_TRIED]:
            try:
                body = get(f"{archives.wayback_raw_url(c)}#excerpt{EXCERPT_VERSION}", suffix=".json",
                           reduce=reduce_page)
            except FetchDisabledError:
                raise
            except FetchError as exc:
                # Out of retries (the archive busy or down): another pass may get it. Anything else
                # (a 404, a redirect off the allowlist) won't change, so on to the next capture.
                busy = busy or exc.transient
                notes.append(f"{key} {c.ts14}: {exc}"[:200])
                continue
            doc = json.loads(body)
            name = parse_name(doc.get("excerpt"))
            if name:
                return {"status": OK, "name": name, "source_key": key, "page_title": doc.get("title"),
                        "captured": c.timestamp.date(), "capture_url": archives.wayback_view_url(c)}
            notes.append(f"{key} {c.ts14}: no distributor on the page ({doc.get('title')!r})"[:200])
    return {"status": ERROR if busy else NO_PAGE, "error": "; ".join(notes)[:500]}


# --- the step ------------------------------------------------------------------------------------

def run(fetcher: Fetcher | None = None, deadline: float | None = None) -> list[Path]:
    """Build step, before the releases are published: read a full name for every abbreviation
    (fetching what's missing), write distributor_names.parquet and the report."""
    fetcher = fetcher or default_fetcher
    own = time.monotonic() + OWN_MINUTES * 60
    deadline = own if deadline is None else min(own, deadline)
    parts = [(_part(f"{s}_releases.parquet"), _part(f"{s}_snapshots.parquet"))
             for s in (stat695.SOURCE, bom_weekend.SOURCE)]
    parts = [(r, s) for r, s in parts if r is not None and s is not None]
    if not parts:
        return []
    found = abbreviations(pl.concat([r for r, _ in parts], how="diagonal_relaxed"),
                          pl.concat([s for _, s in parts], how="diagonal_relaxed"))
    rows, report_names, stopped = [], [], None
    for a in found:
        try:
            res = read_name(fetcher, a["keys"], deadline)
        except OutOfTime:
            stopped = "time budget"
            res = {"status": NOT_FETCHED}
        except FetchDisabledError:
            res = {"status": NOT_CACHED}
        if res["status"] == OK:
            rows.append({"charted": a["charted"], **{k: res[k] for k in SCHEMA if k != "charted"}})
        report_names.append({"charted": a["charted"], "gross": a["gross"], "status": res["status"],
                             "name": res.get("name"), "error": res.get("error")})
    if not rows and all(n["status"] == NOT_CACHED for n in report_names):
        raise FetchDisabledError("no old film page is cached in data/raw/ (data is fetched in CI)")

    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    out = build_dir / NAMES
    pl.DataFrame(rows, schema=SCHEMA).write_parquet(out)
    status = Counter(n["status"] for n in report_names)
    total = sum(n["gross"] for n in report_names) or 1
    named = sum(n["gross"] for n in report_names if n["status"] == OK)
    doubtful = [{"charted": n["charted"], "name": n["name"]} for n in report_names
                if n["status"] == OK and not plausible(n["charted"], n["name"])]
    report = {
        "abbreviations": len(report_names), "named": status.get(OK, 0), "status": dict(status),
        "named_gross_share": round(named / total, 6), "stopped": stopped,
        # Complete: nothing left that another pass could fetch (films never archived don't count).
        "complete": not any(n["status"] in RETRY for n in report_names),
        "doubtful": doubtful, "names": report_names,
    }
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    top = ", ".join(f"{n['charted']} = {n['name'] or '?'}" for n in report_names[:LOG_TOP])
    print(f"  distributors: full names for {status.get(OK, 0)} of {len(report_names)} abbreviations "
          f"({named / total:.2%} of their gross; {', '.join(f'{n} {s}' for s, n in sorted(status.items()))})"
          + (f"; stopped: {stopped}" if stopped else "") + f"; {len(doubtful)} to look at; top: {top}")
    return [out]


def names_table(path: Path | None = None) -> pl.DataFrame | None:
    """The abbreviations with full names, as the last run of this step wrote them (None if it hasn't)."""
    path = path or paths.data_build() / NAMES
    return pl.read_parquet(path) if path.is_file() else None


def apply(df: pl.DataFrame, names: pl.DataFrame | None, column: str = "distributor",
          charted: str | None = "distributor_charted") -> pl.DataFrame:
    """Spell out ``column``'s abbreviations; with ``charted``, keep the name as charted in that column."""
    if charted:
        df = df.with_columns(pl.col(column).alias(charted))
    if names is None or not names.height:
        return df
    return df.with_columns(pl.col(column).replace(dict(zip(names["charted"], names["name"]))))
