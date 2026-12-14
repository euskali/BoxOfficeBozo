"""Phase 3: the trade papers' weekly #1s before the weekend charts, matched to films.

``data/manual/weekly_number_ones.csv`` holds one row per issue of Variety from 1946 to April
1964 (the Media History Digital Library's scans; Variety's later issues are lent only to readers
with print disabilities): the film its National Boxoffice Survey put first that week, with the
title and company as the survey prints them, and the issue's page. This step publishes them as
``site/public/data/weekly_ones.parquet`` with the Wikidata film each row is matched to.

The survey ranked films by what they took at first-run theatres in the key cities Variety
covered (some 22 to 25 of them), not by a national gross, and it printed no total to rank by, so
the rows carry no figure: only the place, as Variety gave it.

Titles are matched the way the all-time lists' are (``trade_lists.match_row``), against films
published from two years before the issue's year to one after: Variety's survey shortens titles
the same way. A title the tiers leave unmatched takes the film that a row of the all-time lists
with the same words (``trade_lists.word_key``) is matched to (``same_title``), which covers
re-issues (Gone With the Wind, back in 1961), and else the film an earlier or later week's row
with the same words and company is matched to (``same_run``).

Writes ``site/public/data/weekly_ones.parquet`` and ``data/build/weekly_ones_report.json``.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import polars as pl

from . import paths, trade_lists
from .manual import load_manual

CSV = "weekly_number_ones.csv"
REPORT = "weekly_ones_report.json"

SCHEMA = {
    "publication": pl.String,
    "issue_date": pl.Date,
    "chart_title": pl.String,
    "title": pl.String,  # as the survey prints it; NULL for a week whose survey named no #1
    "company": pl.String,  # as printed: "M-G", "20th", "Par"
    "headline": pl.String,  # the title as the survey's headline shortens it ("Exodus", "101 D's")
    "page": pl.Int32,
    "source": pl.String,
    "source_url": pl.String,
    "notes": pl.String,
    "title_id": pl.String,
    "wikidata_qid": pl.String,
    "match_method": pl.String,
    "film_key": pl.String,  # one film from week to week: wikidata_qid, else title_id, else word_key(title)
}
METHODS = {
    **{k: v for k, v in trade_lists.METHODS.items() if k in ("title_year", "short_title", "fuzzy", "unmatched")},
    "same_title": "the same words as a row of the all-time lists matched to one film (a re-issue)",
    "same_run": "the same words and company as another week's row matched to one film",
}


def match_rows(rows: list[dict], films: pl.DataFrame | None, titles: pl.DataFrame,
               list_rows: pl.DataFrame | None = None) -> list[dict]:
    index = trade_lists.Index(trade_lists.load_films(films, titles))
    by_words: dict[str, set[tuple[str, str | None]]] = {}
    if list_rows is not None:
        for r in list_rows.filter(pl.col("title_id").is_not_null()).iter_rows(named=True):
            by_words.setdefault(trade_lists.word_key(r["title"]), set()).add((r["title_id"], r["wikidata_qid"]))
    out = []
    for r in rows:
        film, method = (None, "unmatched")
        if r.get("title"):
            film, method = trade_lists.match_row({**r, "year": r["issue_date"].year}, index)
        out.append({**r, "title_id": film.title_id if film else None,
                    "wikidata_qid": film.qid if film else None,
                    "match_method": method if r.get("title") else None})
    for r in out:
        if r["title"] and r["title_id"] is None:
            found = by_words.get(trade_lists.word_key(r["title"]), set())
            if len(found) == 1:
                (r["title_id"], r["wikidata_qid"]), = found
                r["match_method"] = "same_title"
    runs: dict[tuple[str, str], set[tuple[str, str | None]]] = {}
    for r in out:
        if r["title_id"]:
            runs.setdefault((trade_lists.word_key(r["title"]), r["company"] or ""), set()).add(
                (r["title_id"], r["wikidata_qid"]))
    for r in out:
        if r["title"] and r["title_id"] is None:
            found = runs.get((trade_lists.word_key(r["title"]), r["company"] or ""), set())
            if len(found) == 1:
                (r["title_id"], r["wikidata_qid"]), = found
                r["match_method"] = "same_run"
    for r in out:
        r["film_key"] = (r["wikidata_qid"] or r["title_id"] or trade_lists.word_key(r["title"]) or None
                         if r["title"] else None)
    return out


def _report(rows: list[dict], titles: pl.DataFrame) -> dict:
    published = set(titles["title_id"].to_list())
    charted = [r for r in rows if r["title"]]
    return {
        "rows": len(rows),
        "no_number_one": [str(r["issue_date"]) for r in rows if not r["title"]],
        "first": str(min(r["issue_date"] for r in rows)),
        "last": str(max(r["issue_date"] for r in rows)),
        "films": len({r["film_key"] for r in charted}),
        "match_methods": dict(Counter(r["match_method"] for r in charted)),
        "on_the_site": sum(1 for r in charted if r["title_id"] in published),
        "unmatched": sorted({f"{r['title']} ({r['company'] or '?'}), {r['issue_date']}" for r in charted
                             if r["match_method"] == "unmatched"}),
        "matches": sorted({f"{r['title']} ({r['company'] or '?'}) -> {r['title_id']} {r['wikidata_qid'] or ''} "
                           f"[{r['match_method']}]" for r in charted if r["title_id"]}),
    }


def run() -> list[Path]:
    """Build step, after trade_lists: write weekly_ones.parquet (nothing when the CSV has no rows:
    the site does without the table)."""
    site_dir, build_dir = paths.site_data(), paths.data_build()
    rows = load_manual(CSV)
    if not rows:
        print(f"  weekly_ones: {CSV} has no rows, nothing to publish")
        return []
    titles = pl.read_parquet(site_dir / "titles.parquet", columns=["title_id", "wikidata_qid", "title", "year"])
    films_path = build_dir / "wikidata_films.parquet"
    films = pl.read_parquet(films_path) if films_path.is_file() else None
    lists_path = site_dir / "trade_lists.parquet"
    list_rows = pl.read_parquet(lists_path) if lists_path.is_file() else None
    matched = match_rows(rows, films, titles, list_rows)
    out = site_dir / "weekly_ones.parquet"
    pl.DataFrame([{k: r.get(k) for k in SCHEMA} for r in matched], schema=SCHEMA).write_parquet(out)
    report = _report(matched, titles)
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"  weekly_ones: {report['rows']} issues {report['first']} to {report['last']} "
          f"({len(report["no_number_one"])} naming no #1), {report['films']} films; methods "
          f"{report['match_methods']}; {report['on_the_site']} rows with a page on the site; unmatched: "
          f"{'; '.join(report['unmatched'][:40]) or 'none'}")
    return [out]
