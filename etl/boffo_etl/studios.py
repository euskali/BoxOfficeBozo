"""Studios: the companies that released the films, for the distributor totals (``/studios``).

A release's distributor is the name Box Office Mojo printed for it (the old site's abbreviations
spelled out by the distributors step). One company can chart under several names, and those
count together:

* a rename: Buena Vista became Walt Disney Studios Motion Pictures in 2007, Twentieth Century
  Fox became 20th Century Studios in 2020;
* the old charts' short form of a name ("Universal" for Universal Pictures);
* the old charts' "Distributor (Label)" form, a distributor releasing another company's film:
  "Paramount (DreamWorks)" counts for Paramount, which released it;
* Sony's distributor, which the new site names three ways (Sony Pictures Releasing, Sony
  Pictures Entertainment, Columbia Pictures), counts as one with the old charts' Columbia and
  "Sony / Columbia".

Different companies stay apart, even after one buys the other: 20th Century Studios doesn't join
Disney in 2019, TriStar stays apart from Columbia.

``data/manual/distributor_groups.csv`` lists each name that counts toward another studio, with
its source. Names that differ only in capitals and punctuation ("Neon" and "NEON") are one
studio without a row: the spelling with the most releases names it. Every other name is a studio
of its own.

Writes ``site/public/data/studios.parquet``, one row per distributor name on the releases: the
studio it counts toward (a URL-safe id and its name) and, for a grouped name, the row's source.
``release_cume.parquet`` (cume.py) has each release's running totals, which studio_totals.sql adds
up. And ``data/build/studios_report.json``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import polars as pl

from . import paths
from .manual import load_manual

GROUPS = "distributor_groups.csv"
REPORT = "studios_report.json"
SAME_NAME = "The same name, written differently"  # the source a respelled name gets
SCHEMA = {
    "distributor": pl.String,  # as the releases have it: "Buena Vista"
    "studio_id": pl.String,  # the studio it counts toward, for URLs: "walt-disney-studios-motion-pictures"
    "studio": pl.String,  # "Walt Disney Studios Motion Pictures"
    "source": pl.String,  # for a grouped name, distributor_groups.csv's source
    "source_url": pl.String,
}


def slug(name: str) -> str:
    """A studio's id: its name in lower-case ASCII letters and digits, the rest dashes."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "studio"


def build(releases: pl.DataFrame, groups: list[dict]) -> tuple[pl.DataFrame, dict]:
    """The studios table, and what the report says about it."""
    counts = Counter(releases["distributor"].drop_nulls().to_list())
    names = sorted(counts)
    grouped = {str(g["name"]): g for g in groups}
    studio_of = {n: str(grouped[n]["studio"]) if n in grouped else n for n in names}
    # Studios whose names make the same id are one: the spelling with the most releases names it.
    weight: Counter[str] = Counter()
    for n in names:
        weight[studio_of[n]] += counts[n]
    spellings: dict[str, list[str]] = defaultdict(list)
    for studio in set(studio_of.values()):
        spellings[slug(studio)].append(studio)
    canon = {studio: min(same, key=lambda x: (-weight[x], x)) for same in spellings.values() for studio in same}

    def source(n: str) -> tuple[str | None, str | None]:
        if n in grouped:
            return grouped[n]["source"], grouped[n]["source_url"]
        return (SAME_NAME, None) if canon[n] != n else (None, None)

    rows = [{"distributor": n, "studio_id": slug(canon[studio_of[n]]), "studio": canon[studio_of[n]],
             "source": source(n)[0], "source_url": source(n)[1]} for n in names]
    table = pl.DataFrame(rows, schema=SCHEMA)
    members: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        members[row["studio"]].append(row["distributor"])
    unused = sorted(n for n in grouped if n not in studio_of)
    report = {
        "names": len(names),
        "studios": len(members),
        "grouped_names": sum(n in grouped for n in names),
        # Rows whose name no release has: a misspelling, or a name the data no longer has.
        "unused_groups": [{"name": n, "studio": grouped[n]["studio"]} for n in unused],
        # Studios named two ways that differ only in capitals and punctuation, counted as one.
        "respelled": [{"studio": canon[same[0]], "spellings": sorted(same)}
                      for same in sorted(spellings.values(), key=lambda x: canon[x[0]]) if len(same) > 1],
        "groups": [{"studio": st, "names": sorted(ns)}
                   for st, ns in sorted(members.items(), key=lambda x: (-len(x[1]), x[0])) if len(ns) > 1],
    }
    return table, report


def run() -> list[Path]:
    """Build step, after the releases are published: write studios.parquet and the report."""
    path = paths.site_data() / "releases.parquet"
    if not path.is_file():
        print("  studios: releases aren't built, so there are no distributors to group")
        return []
    table, report = build(pl.read_parquet(path, columns=["distributor"]), load_manual(GROUPS, paths.data_manual()))
    out = paths.site_data() / "studios.parquet"
    table.write_parquet(out)
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"  studios: {report['studios']} studios from {report['names']} distributor names "
          f"({report['grouped_names']} grouped by {GROUPS}); {len(report['unused_groups'])} rows match no name")
    return [out]
