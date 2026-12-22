"""Schemas, loader and validator for the hand-curated CSVs in data/manual/.

Every row needs a real, citable ``source``. Placeholder values are rejected.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Literal

from . import paths

PLACEHOLDER_SOURCES = frozenset(
    {
        "todo", "tbd", "tba", "unknown", "n/a", "na", "none", "null", "?", "-",
        "source", "citation needed", "xxx", "fixme", "guess", "made up", "placeholder",
    }
)
PLACEHOLDER_SUBSTRINGS = ("todo", "fixme")

QID_RE = re.compile(r"^Q\d+$")
TT_RE = re.compile(r"^tt\d{7,}$")
TITLE_ID_RE = re.compile(r"^(tt\d{7,}|bb_[a-z0-9_]+)$")


@dataclass(frozen=True)
class Issue:
    severity: Literal["error", "warning"]
    file: str
    line: int  # 1-based line number in the file; 0 when not row-specific
    message: str

    def __str__(self) -> str:
        loc = f"{self.file}:{self.line}" if self.line else self.file
        return f"{self.severity.upper():7} {loc}: {self.message}"


Row = dict[str, str]
Checker = Callable[[Row], str | None]
# Checks the file's valid rows together: (line, row) pairs in, (line, message) errors out.
FileChecker = Callable[[list[tuple[int, Row]]], list[tuple[int, str]]]


@dataclass(frozen=True)
class Schema:
    filename: str
    columns: tuple[str, ...]
    required: tuple[str, ...]
    types: dict[str, str]  # column -> informal type name (documentation + loader)
    primary_key: Callable[[Row], tuple]
    primary_key_desc: str
    row_checks: tuple[Checker, ...] = field(default_factory=tuple)
    file_checks: tuple[FileChecker, ...] = field(default_factory=tuple)
    # Same shape, but what they find is flagged as a warning (a gap to fill), not an error.
    file_warnings: tuple[FileChecker, ...] = field(default_factory=tuple)


# --- cell-level helpers --------------------------------------------------

def _int_in(row: Row, col: str, lo: int | None = None, hi: int | None = None) -> str | None:
    raw = row[col].strip()
    try:
        val = int(raw)
    except ValueError:
        return f"{col} must be an integer, got {raw!r}"
    if lo is not None and val < lo:
        return f"{col} must be >= {lo}, got {val}"
    if hi is not None and val > hi:
        return f"{col} must be <= {hi}, got {val}"
    return None


def _pos_float(row: Row, col: str) -> str | None:
    raw = row[col].strip()
    try:
        val = float(raw)
    except ValueError:
        return f"{col} must be a number, got {raw!r}"
    if not val > 0 or val == float("inf"):
        return f"{col} must be a finite number > 0, got {raw!r}"
    return None


def _check_source(row: Row) -> str | None:
    raw = row["source"].strip()
    low = raw.lower()
    if not raw:
        return "source is required (a real, citable source)"
    if low in PLACEHOLDER_SOURCES or any(s in low for s in PLACEHOLDER_SUBSTRINGS):
        return f"source {raw!r} is a placeholder; cite a real source"
    return None


def _check_source_url(row: Row) -> str | None:
    raw = row.get("source_url", "").strip()
    if raw and not raw.lower().startswith(("http://", "https://")):
        return f"source_url must start with http:// or https://, got {raw!r}"
    return None


def _pattern(col: str, rx: re.Pattern[str], optional: bool = True) -> Checker:
    def check(row: Row) -> str | None:
        raw = row.get(col, "").strip()
        if not raw:
            return None if optional else f"{col} is required"
        if not rx.match(raw):
            return f"{col} {raw!r} does not match {rx.pattern}"
        return None

    return check


RELEASE_ID_RE = re.compile(r"^(legacy|bom):\S+$")


def _snapshot_correction_row(row: Row) -> str | None:
    if not RELEASE_ID_RE.match(row["release_id"].strip()):
        return f"release_id {row['release_id'].strip()!r} does not match {RELEASE_ID_RE.pattern}"
    raw = row["weekend_end"].strip()
    try:
        date.fromisoformat(raw)
    except ValueError:
        return f"weekend_end must be an ISO date (YYYY-MM-DD), got {raw!r}"
    err = _int_in(row, "charted_total_usd", 0, None) or _int_in(row, "total_gross_usd", 0, None)
    if err:
        return err
    if int(row["charted_total_usd"]) == int(row["total_gross_usd"]):
        return "total_gross_usd is the same as charted_total_usd: nothing to correct"
    return None


def _ticket_row(row: Row) -> str | None:
    return _int_in(row, "year", 1900, 2100) or _pos_float(row, "avg_price_usd")


def _baseline_row(row: Row) -> str | None:
    err = _int_in(row, "release_year", None, 1981) or _pos_float(row, "gross_usd")
    if err:
        return err
    raw = row["as_of"].strip()
    try:
        d = date.fromisoformat(raw)
    except ValueError:
        return f"as_of must be an ISO date (YYYY-MM-DD), got {raw!r}"
    if d > date(1981, 12, 31):
        return f"as_of must be <= 1981-12-31, got {raw}"
    rental = row["is_rental"].strip()
    if rental not in ("true", "false"):
        return f"is_rental must be 'true' or 'false', got {rental!r}"
    return None


def _estimate_row(row: Row) -> str | None:
    err = _int_in(row, "admissions", 1, None)
    if err:
        return err
    raw = row["as_of"].strip()
    try:
        date.fromisoformat(raw)
    except ValueError:
        return f"as_of must be an ISO date (YYYY-MM-DD), got {raw!r}"
    return None


def _alltime_row(row: Row) -> str | None:
    raw = row["list_date"].strip()
    try:
        listed = date.fromisoformat(raw)
    except ValueError:
        return f"list_date must be an ISO date (YYYY-MM-DD), got {raw!r}"
    if row["rank"].strip():
        err = _int_in(row, "rank", 1, None)
    elif row["whole_list"].strip() != "false" or not row["amount_usd"].strip():
        # A film typed in from further down a list whose top only is typed in (whole_list false)
        # has no rank here: the rows above it aren't all typed in. It needs its figure.
        err = "rank is blank: only a row from below the typed-in top of a list (whole_list false) with a figure"
    else:
        err = None
    if not err and row["amount_usd"].strip():
        err = _int_in(row, "amount_usd", 1, None)
    elif not err and not row["notes"].strip():
        # A figure the scan doesn't give as one number (a range, a broken digit) is left blank,
        # never guessed, and the notes say what is printed.
        err = "amount_usd is blank: the notes must say why (what the list prints instead)"
    if not err and row["year"].strip():
        err = _int_in(row, "year", 1890, listed.year)
    if err:
        return err
    for col in ("is_rental", "whole_list"):
        flag = row[col].strip()
        if flag not in ("true", "false"):
            return f"{col} must be 'true' or 'false', got {flag!r}"
    return None


# Notes that begin so mark a figure the paper printed above a smaller one (_alltime_lists).
OUT_OF_ORDER = "Printed out of order"


def _alltime_lists(rows: list[tuple[int, Row]]) -> list[tuple[int, str]]:
    """Each list's typed-in top is ranked from 1 with no gaps, biggest figure first (blank figures
    aside), and every row of a list says the same thing about being typed in whole (whole_list) or
    only its top. Rows from further down (no rank) can't have a bigger figure than the top's last.

    A rank out of place or a figure bigger than the one above it is almost always a
    transcription slip, so it is an error: check the scan and fix the row. Now and then the paper
    itself printed a figure above a smaller one (Variety's 1980 list has Showboat's $5,533,000
    under The Heartbreak Kid's $5,530,460): the row stays where it was printed, and its notes
    begin with OUT_OF_ORDER and say which figure above it is smaller.
    """
    lists: dict[tuple[str, str, str], list[tuple[int, int | None, int, str]]] = {}
    below: dict[tuple[str, str, str], list[tuple[int, int, str]]] = {}
    whole: dict[tuple[str, str, str], set[str]] = {}
    for line, row in rows:
        key = (row["publication"].strip(), row["list_date"].strip(), row["list_title"].strip())
        amount = int(row["amount_usd"]) if row["amount_usd"].strip() else None
        if row["rank"].strip():
            lists.setdefault(key, []).append((int(row["rank"]), amount, line, row["notes"].strip()))
        elif amount is not None:
            below.setdefault(key, []).append((amount, line, row["title"].strip()))
        whole.setdefault(key, set()).add(row["whole_list"].strip())
    out: list[tuple[int, str]] = []
    for key in below.keys() - lists.keys():
        out.append((below[key][0][1], f"{key[0]} {key[1]} {key[2]!r}: rows from below the top of a list "
                                      "with no ranked rows"))
    for (pub, listed, title), entries in lists.items():
        entries.sort(key=lambda e: (e[0], e[2]))
        if len(whole[(pub, listed, title)]) > 1:
            out.append((entries[0][2], f"{pub} {listed} {title!r}: whole_list must be the same "
                                       "on every row of a list"))
        for want, (rank, _, line, _) in enumerate(entries, start=1):
            if rank != want:
                out.append((line, f"{pub} {listed} {title!r}: rank {rank} where rank {want} should be"))
                break
        figures = [entry for entry in entries if entry[1] is not None]
        for (_, above, _, _), (rank, amount, line, notes) in zip(figures, figures[1:]):
            if amount > above and not notes.startswith(OUT_OF_ORDER):
                out.append((line, f"{pub} {listed} {title!r}: rank {rank}'s amount_usd {amount} "
                                  f"is bigger than the figure above it ({above})"))
        if figures:
            last_rank, last = figures[-1][:2]
            for amount, line, film in below.get((pub, listed, title), []):
                if amount > last:
                    out.append((line, f"{pub} {listed} {title!r}: {film!r}, from below the top, has "
                                      f"amount_usd {amount}, bigger than rank {last_rank}'s ({last})"))
    return out


def _title_link_row(row: Row) -> str | None:
    for col in ("year", "same_as_year"):
        if row[col].strip():
            err = _int_in(row, col, 1890, None)
            if err:
                return err
    if (row["title"].strip(), row["year"].strip()) == (row["same_as_title"].strip(), row["same_as_year"].strip()):
        return "title and year are the same as same_as_title and same_as_year: a title can't stand for itself"
    return None


def _title_links(rows: list[tuple[int, Row]]) -> list[tuple[int, str]]:
    """A title is the same film as a title the lists print, never as another linked title: every
    row points straight at the form its film is known by, as distributor_groups.csv does."""
    linked = {(row["publication"].strip(), row["title"].strip(), row["year"].strip()): line for line, row in rows}
    out = []
    for line, row in rows:
        target = (row["publication"].strip(), row["same_as_title"].strip(), row["same_as_year"].strip())
        if target in linked:
            out.append((line, f"{target[1]!r} ({target[2] or 'no year'}) is itself linked to another title "
                              f"(line {linked[target]}): point this row at that title"))
    return out


def _group_row(row: Row) -> str | None:
    if row["name"].strip() == row["studio"].strip():
        return "name and studio are the same: a name counts toward its own studio without a row"
    return None


def _distributor_groups(rows: list[tuple[int, Row]]) -> list[tuple[int, str]]:
    """A studio isn't itself a name grouped into another studio: every row points straight at
    the studio its name counts toward, never through another row."""
    grouped = {row["name"].strip(): line for line, row in rows}
    return [(line, f"studio {row['studio'].strip()!r} is itself grouped into another studio (line "
                   f"{grouped[row['studio'].strip()]}): point this row at that studio")
            for line, row in rows if row["studio"].strip() in grouped]


def _baseline_pk(row: Row) -> tuple:
    qid = row.get("wikidata_qid", "").strip()
    if qid:
        return ("qid", qid)
    return ("title", row.get("title", "").strip().lower(), row.get("release_year", "").strip())


def _weekly_row(row: Row) -> str | None:
    raw = row["issue_date"].strip()
    try:
        issued = date.fromisoformat(raw)
    except ValueError:
        return f"issue_date must be an ISO date (YYYY-MM-DD), got {raw!r}"
    if issued > date(1981, 12, 31):
        return f"issue_date must be <= 1981-12-31 (the weekend charts take over in 1982), got {raw}"
    if not row["page"].strip():
        return "page is required: the page of the issue the survey is printed on"
    return _int_in(row, "page", 1, None)


def _uncharted_open_row(row: Row) -> str | None:
    raw = row["open_date"].strip()
    try:
        opened = date.fromisoformat(raw)
    except ValueError:
        return f"open_date must be an ISO date (YYYY-MM-DD), got {raw!r}"
    if not date(1980, 1, 1) <= opened <= date(2017, 12, 31):
        return f"open_date must be in 1980-2017 (the old site's yearly charts), got {raw}"
    return None


def _weekly_issues(rows: list[tuple[int, Row]]) -> list[tuple[int, str]]:
    """One #1 per issue of a paper, and issues a week apart give or take a day: Variety came out
    every Wednesday, so a gap of more than a week means a survey hasn't been read yet (a week whose
    survey named no #1 is a row too, with no title, and notes that say so)."""
    out: list[tuple[int, str]] = []
    by_paper: dict[str, list[tuple[date, int]]] = {}
    for line, row in rows:
        by_paper.setdefault(row["publication"].strip(), []).append((date.fromisoformat(row["issue_date"].strip()), line))
    for pub, issues in by_paper.items():
        issues.sort()
        for (a, _), (b, line) in zip(issues, issues[1:]):
            if (b - a).days > 8 and a.year == b.year:
                out.append((line, f"{pub}: {(b - a).days} days since the issue of {a} (a week not read yet)"))
    return out


SCHEMAS: dict[str, Schema] = {
    s.filename: s
    for s in (
        Schema(
            "ticket_prices.csv",
            ("year", "avg_price_usd", "source", "source_url", "notes"),
            ("year", "avg_price_usd", "source"),
            {"year": "int", "avg_price_usd": "float", "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["year"].strip(),),
            "year",
            (_ticket_row, _check_source, _check_source_url),
        ),
        Schema(
            "pre1982_baseline.csv",
            ("title", "release_year", "wikidata_qid", "title_id", "gross_usd", "as_of",
             "is_rental", "source", "source_url", "notes"),
            ("title", "release_year", "gross_usd", "as_of", "is_rental", "source"),
            {"title": "str", "release_year": "int", "wikidata_qid": "str", "title_id": "str",
             "gross_usd": "float", "as_of": "date", "is_rental": "bool", "source": "str",
             "source_url": "str", "notes": "str"},
            _baseline_pk,
            "wikidata_qid if present, else (title, release_year)",
            (
                _baseline_row,
                _pattern("wikidata_qid", QID_RE),
                _pattern("title_id", TT_RE),
                _check_source,
                _check_source_url,
            ),
        ),
        Schema(
            # A published estimate of a baseline film's lifetime domestic admissions (tickets
            # sold) as of a date. cume.py prices the film's pre-1982 baseline with it.
            "admissions_estimates.csv",
            ("title", "title_id", "admissions", "as_of", "source", "source_url", "notes"),
            ("title", "title_id", "admissions", "as_of", "source"),
            {"title": "str", "title_id": "str", "admissions": "int", "as_of": "date",
             "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["title_id"].strip(),),
            "title_id",
            (
                _estimate_row,
                _pattern("title_id", TT_RE, optional=False),
                _check_source,
                _check_source_url,
            ),
        ),
        Schema(
            "id_overrides.csv",
            ("source_key", "title_id", "wikidata_qid", "release_label", "source", "source_url", "notes"),
            ("source_key", "title_id", "source"),
            {c: "str" for c in ("source_key", "title_id", "wikidata_qid", "release_label",
                                "source", "source_url", "notes")},
            lambda r: (r["source_key"].strip(),),
            "source_key",
            (
                _pattern("title_id", TITLE_ID_RE, optional=False),
                _pattern("wikidata_qid", QID_RE),
                _check_source,
                _check_source_url,
            ),
        ),
        Schema(
            # All-time lists from the trade papers (Variety's All-Time Top Grossers and the
            # like), one row per film per list, as printed: title, company and year as the
            # list gives them, and its figure (rentals when is_rental, which period lists
            # almost always are). whole_list is false when only the top of a list is typed in
            # (its first ten, and any tied with the tenth); such a list can also have films typed
            # in from further down, with no rank (the Disney classics, for their re-release
            # history). Phase 3: boffo_etl/trade_lists.py publishes them for the site.
            "trade_alltime_lists.csv",
            ("publication", "list_date", "list_title", "rank", "title", "company", "year",
             "amount_usd", "is_rental", "whole_list", "source", "source_url", "notes"),
            ("publication", "list_date", "list_title", "title", "is_rental",
             "whole_list", "source", "source_url"),
            {"publication": "str", "list_date": "date", "list_title": "str", "rank": "int",
             "title": "str", "company": "str", "year": "int", "amount_usd": "int",
             "is_rental": "bool", "whole_list": "bool", "source": "str", "source_url": "str",
             "notes": "str"},
            lambda r: (r["publication"].strip(), r["list_date"].strip(), r["list_title"].strip(),
                       r["rank"].strip() or r["title"].strip().lower()),
            "(publication, list_date, list_title, rank), or the title for a row with no rank",
            (_alltime_row, _check_source, _check_source_url),
            (_alltime_lists,),
        ),
        Schema(
            # The trade papers' weekly #1 before the weekend charts (Variety's National Boxoffice
            # Survey from 1946), one row per issue: the film the survey's headline puts first,
            # its title and company as the survey's text prints them, the issue and its page.
            # A week whose own issue has no survey, but whose #1 a later issue's survey names ("champ
            # last week"), cites that later issue and its page, with no headline, and notes that say so.
            # A week whose survey named no #1 has a row with no title, and notes that say so; a week
            # not read yet has no row, and the gap is flagged as a warning. Phase 3:
            # boffo_etl/weekly_ones.py publishes them for the site.
            "weekly_number_ones.csv",
            ("publication", "issue_date", "chart_title", "title", "company", "headline", "page",
             "source", "source_url", "notes"),
            ("publication", "issue_date", "chart_title", "page", "source", "source_url"),
            {"publication": "str", "issue_date": "date", "chart_title": "str", "title": "str", "company": "str",
             "headline": "str", "page": "int", "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["publication"].strip(), r["issue_date"].strip()),
            "(publication, issue_date)",
            (_weekly_row, _check_source, _check_source_url,
             lambda r: None if r["title"].strip() or r["notes"].strip()
             else "title is blank: the notes must say why (the survey named no #1)"),
            file_warnings=(_weekly_issues,),
        ),
        Schema(
            # A title as an all-time list prints it (a misprint, a short form, a wrong year) that
            # is the same film as a title other lists print (publication, title and year exactly
            # as each is printed in trade_alltime_lists.csv). trade_lists.py counts the rows
            # printed one way as the film the rows printed the other way are matched to, so the
            # film isn't ranked twice before 1982. source is a list that prints the film the other
            # way; notes say what each list prints.
            "trade_list_titles.csv",
            ("publication", "title", "year", "same_as_title", "same_as_year", "source", "source_url", "notes"),
            ("publication", "title", "same_as_title", "source", "source_url", "notes"),
            {"publication": "str", "title": "str", "year": "int", "same_as_title": "str", "same_as_year": "int",
             "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["publication"].strip(), r["title"].strip(), r["year"].strip()),
            "(publication, title, year)",
            (_title_link_row, _check_source, _check_source_url),
            (_title_links,),
        ),
        Schema(
            # A worldwide chart row (boffo_etl/sources/worldwide.py) that is one of our releases
            # though the matching can't tell: a title worded another way and figures too far apart
            # (Demon Slayer: Kimetsu no Yaiba - The Movie: Mugen Train is our Demon Slayer: Mugen
            # Train). chart_year and mojo_key name the row (its yearly chart and the key the chart
            # links it by: the old site's film id or the new site's release group); source_key
            # is the release's (its legacy or rl id). source is the chart; notes say why they're
            # the same release.
            "worldwide_links.csv",
            ("chart_year", "mojo_key", "chart_title", "source_key", "title", "source", "source_url", "notes"),
            ("chart_year", "mojo_key", "chart_title", "source_key", "source", "source_url", "notes"),
            {"chart_year": "int", "mojo_key": "str", "chart_title": "str", "source_key": "str", "title": "str",
             "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["chart_year"].strip(), r["mojo_key"].strip()),
            "(chart_year, mojo_key)",
            (lambda r: _int_in(r, "chart_year", 1989, None), _check_source, _check_source_url),
        ),
        Schema(
            # Distributor names that count toward another studio's total (boffo_etl/studios.py):
            # one company across its renames ("Buena Vista" is Walt Disney Studios Motion
            # Pictures), the old charts' short forms ("Universal") and their "Distributor (Label)"
            # releases ("Paramount (DreamWorks)" is Paramount's). name is spelled as the releases
            # have it; a name with no row is a studio of its own.
            "distributor_groups.csv",
            ("name", "studio", "source", "source_url", "notes"),
            ("name", "studio", "source"),
            {c: "str" for c in ("name", "studio", "source", "source_url", "notes")},
            lambda r: (r["name"].strip(),),
            "name",
            (_group_row, _check_source, _check_source_url),
            (_distributor_groups,),
        ),
        Schema(
            # Wikidata items that films point at as their series (P179) or media franchise
            # (P8345) but that aren't a franchise here (boffo_etl/sources/credits.py,
            # franchise_groups): a studio's whole catalogue, a period, the MCU's phases and sagas.
            # The films still count for any franchise above the item.
            "franchise_exclusions.csv",
            ("franchise_id", "name", "reason", "source", "source_url", "notes"),
            ("franchise_id", "name", "reason", "source", "source_url"),
            {c: "str" for c in ("franchise_id", "name", "reason", "source", "source_url", "notes")},
            lambda r: (r["franchise_id"].strip(),),
            "franchise_id",
            (_pattern("franchise_id", QID_RE, optional=False), _check_source, _check_source_url),
        ),
        Schema(
            # A release's final domestic gross where the weekend charts stop short of it (Box
            # Office Mojo's release summary counts what a run earned after its last chart). One
            # row per release, by its source_key (legacy id or rl id); title_id must be the title
            # the release is matched to. match.py puts it on the release (final_gross); cume.py
            # adds what the charts don't hold on the weekend after the release's last chart.
            "release_final_totals.csv",
            ("source_key", "title_id", "title", "final_gross_usd", "source", "source_url", "notes"),
            ("source_key", "title_id", "title", "final_gross_usd", "source", "source_url"),
            {"source_key": "str", "title_id": "str", "title": "str", "final_gross_usd": "int",
             "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["source_key"].strip(),),
            "source_key",
            (
                lambda r: _int_in(r, "final_gross_usd", 1, None),
                _pattern("title_id", TITLE_ID_RE, optional=False),
                _check_source,
                _check_source_url,
            ),
        ),
        Schema(
            # A weekend chart row whose total gross the archived chart misprints (The Salesman's
            # $3,402,067 on Box Office Mojo's 2017W15 chart, a million over its run's $2,402,067).
            # One row per chart row, by release_id and weekend_end, with the total as the chart
            # gives it (charted_total_usd) and the cited figure (total_gross_usd). build.py puts the
            # cited figure on the row only while the chart still gives charted_total_usd, and
            # lists it for make check either way.
            "snapshot_corrections.csv",
            ("release_id", "weekend_end", "title", "charted_total_usd", "total_gross_usd", "source", "source_url",
             "notes"),
            ("release_id", "weekend_end", "title", "charted_total_usd", "total_gross_usd", "source", "source_url"),
            {"release_id": "str", "weekend_end": "date", "title": "str", "charted_total_usd": "int",
             "total_gross_usd": "int", "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["release_id"].strip(), r["weekend_end"].strip()),
            "release_id, weekend_end",
            (_snapshot_correction_row, _check_source, _check_source_url),
        ),
        Schema(
            # The US opening day of a film on Box Office Mojo's old yearly charts that never
            # reached a weekend chart, where the chart's Open column is blank (and the film's own
            # page gives only a year or a month). One row per film, by its legacy id (source_key);
            # finals.uncharted_releases dates the film's release by it, and the citation joins the
            # release's final_source. Cite where the date is printed (a catalog entry, a review).
            "uncharted_open_dates.csv",
            ("source_key", "title", "open_date", "source", "source_url", "notes"),
            ("source_key", "title", "open_date", "source", "source_url"),
            {"source_key": "str", "title": "str", "open_date": "date", "source": "str", "source_url": "str",
             "notes": "str"},
            lambda r: (r["source_key"].strip().lower(),),
            "source_key",
            (_uncharted_open_row, _check_source, _check_source_url),
        ),
        Schema(
            # A first run the first_runs step reads off a film's Box Office Mojo title page
            # (sources/first_runs.py) but that isn't the film's first run: the page's Original
            # Release figure is far too small for it, say. One row per film, with the figure as
            # the page gives it: the step leaves that figure out, and only while the page gives it.
            "first_run_exclusions.csv",
            ("title_id", "title", "domestic_gross_usd", "reason", "source", "source_url", "notes"),
            ("title_id", "title", "domestic_gross_usd", "reason", "source", "source_url"),
            {"title_id": "str", "title": "str", "domestic_gross_usd": "int", "reason": "str",
             "source": "str", "source_url": "str", "notes": "str"},
            lambda r: (r["title_id"].strip(),),
            "title_id",
            (
                lambda r: _int_in(r, "domestic_gross_usd", 1, None),
                _pattern("title_id", TT_RE, optional=False),
                _check_source,
                _check_source_url,
            ),
        ),
        Schema(
            "title_groups.csv",
            ("source_key", "title_id", "release_label", "source", "source_url", "notes"),
            ("source_key", "title_id", "source"),
            {c: "str" for c in ("source_key", "title_id", "release_label", "source",
                                "source_url", "notes")},
            lambda r: (r["source_key"].strip(),),
            "source_key",
            (
                _pattern("title_id", TITLE_ID_RE, optional=False),
                _check_source,
                _check_source_url,
            ),
        ),
    )
}


def _convert(schema: Schema, row: Row) -> dict[str, object]:
    out: dict[str, object] = {}
    for col in schema.columns:
        raw = row[col].strip()
        kind = schema.types[col]
        if raw == "":
            out[col] = None
        elif kind == "int":
            out[col] = int(raw)
        elif kind == "float":
            out[col] = float(raw)
        elif kind == "date":
            out[col] = date.fromisoformat(raw)
        elif kind == "bool":
            out[col] = raw == "true"
        else:
            out[col] = raw
    return out


def _read_rows(path: Path) -> tuple[list[str] | None, list[tuple[int, Row]]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        rows: list[tuple[int, Row]] = []
        if header is None:
            return None, rows
        for rec in reader:
            if not rec or all(not c.strip() for c in rec):
                continue
            line = reader.line_num
            if len(rec) != len(header):
                rows.append((line, {"__bad_width__": str(len(rec))}))
                continue
            rows.append((line, dict(zip(header, rec))))
        return header, rows


def validate_file(path: Path) -> list[Issue]:
    schema = SCHEMAS[path.name]
    name = path.name
    issues: list[Issue] = []
    try:
        header, rows = _read_rows(path)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return [Issue("error", name, 0, f"cannot read file: {exc}")]
    if header is None:
        return [Issue("error", name, 0, f"file is empty; expected header {','.join(schema.columns)}")]
    if tuple(header) != schema.columns:
        return [Issue("error", name, 1,
                      f"header must be exactly {','.join(schema.columns)}; got {','.join(header)}")]
    seen: dict[tuple, int] = {}
    valid: list[tuple[int, Row]] = []
    for line, row in rows:
        if "__bad_width__" in row:
            issues.append(Issue("error", name, line,
                                f"expected {len(schema.columns)} columns, got {row['__bad_width__']}"))
            continue
        missing = [c for c in schema.required if not row[c].strip()]
        for col in missing:
            issues.append(Issue("error", name, line, f"{col} is required"))
        row_ok = not missing
        if row_ok:
            for check in schema.row_checks:
                msg = check(row)
                if msg:
                    issues.append(Issue("error", name, line, msg))
                    row_ok = False
        if row_ok:
            key = schema.primary_key(row)
            if key in seen:
                issues.append(Issue("error", name, line,
                                    f"duplicate primary key ({schema.primary_key_desc}): {key} "
                                    f"(first seen on line {seen[key]})"))
            else:
                seen[key] = line
                valid.append((line, row))
    for file_check in schema.file_checks:
        issues.extend(Issue("error", name, line, msg) for line, msg in file_check(valid))
    for file_warning in schema.file_warnings:
        issues.extend(Issue("warning", name, line, msg) for line, msg in file_warning(valid))
    return issues


def validate_manual_dir(path: Path | str | None = None) -> list[Issue]:
    directory = Path(path) if path is not None else paths.data_manual()
    issues: list[Issue] = []
    if not directory.is_dir():
        return [Issue("error", str(directory), 0, "manual data directory does not exist")]
    for name in SCHEMAS:
        if not (directory / name).is_file():
            issues.append(Issue("error", name, 0, "required manual CSV is missing"))
    for p in sorted(directory.glob("*.csv")):
        if p.name in SCHEMAS:
            issues.extend(validate_file(p))
        else:
            issues.append(Issue("warning", p.name, 0, "unknown CSV file in data/manual/ (no schema)"))
    return issues


def load_manual(name: str, path: Path | str | None = None) -> list[dict[str, object]]:
    """Load a validated manual CSV as typed dicts. Raises ValueError if invalid."""
    directory = Path(path) if path is not None else paths.data_manual()
    file = directory / name
    errors = [i for i in validate_file(file) if i.severity == "error"]
    if errors:
        raise ValueError("; ".join(str(e) for e in errors))
    schema = SCHEMAS[name]
    _, rows = _read_rows(file)
    return [_convert(schema, r) for _, r in rows]
