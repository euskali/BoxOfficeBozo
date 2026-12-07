"""The studio totals' grouping (boffo_etl/studios.py), on small synthetic tables."""

from __future__ import annotations

import json

import polars as pl

from boffo_etl import studios

GROUPS = [
    {"name": "Buena Vista", "studio": "Walt Disney Studios Motion Pictures", "source": "A trade report",
     "source_url": "https://example.org/bv", "notes": None},
    {"name": "Fox", "studio": "20th Century Studios", "source": "A capture", "source_url": None, "notes": None},
    {"name": "Twentieth Century Fox", "studio": "20th Century Studios", "source": "A rename report",
     "source_url": None, "notes": None},
    {"name": "Gone Pictures", "studio": "Nobody", "source": "A misspelt row", "source_url": None, "notes": None},
]


def releases(*names: str | None) -> pl.DataFrame:
    return pl.DataFrame({"distributor": list(names)}, schema={"distributor": pl.String})


def test_each_name_counts_toward_its_studio_and_the_rest_stand_alone():
    rel = releases("Buena Vista", "Walt Disney Studios Motion Pictures", "Fox", "Twentieth Century Fox",
                   "Fox", "A24", None)
    table, report = studios.build(rel, GROUPS)
    assert table.schema == pl.Schema(studios.SCHEMA)
    assert table.select("distributor", "studio_id", "studio").rows() == [
        ("A24", "a24", "A24"),
        ("Buena Vista", "walt-disney-studios-motion-pictures", "Walt Disney Studios Motion Pictures"),
        ("Fox", "20th-century-studios", "20th Century Studios"),
        ("Twentieth Century Fox", "20th-century-studios", "20th Century Studios"),
        ("Walt Disney Studios Motion Pictures", "walt-disney-studios-motion-pictures",
         "Walt Disney Studios Motion Pictures"),
    ]
    # A grouped name carries its row's source; a studio's own name has none.
    sources = dict(zip(table["distributor"], table["source"]))
    assert (sources["Buena Vista"], sources["Walt Disney Studios Motion Pictures"]) == ("A trade report", None)
    assert (report["names"], report["studios"], report["grouped_names"]) == (5, 3, 3)
    assert report["unused_groups"] == [{"name": "Gone Pictures", "studio": "Nobody"}]
    assert report["groups"] == [
        {"studio": "20th Century Studios", "names": ["Fox", "Twentieth Century Fox"]},
        {"studio": "Walt Disney Studios Motion Pictures",
         "names": ["Buena Vista", "Walt Disney Studios Motion Pictures"]}]


def test_ids_are_url_safe():
    assert studios.slug("Sony / Columbia") == "sony-columbia"
    assert studios.slug("Open Road Films (II)") == "open-road-films-ii"
    assert studios.slug("Pathé") == "pathe"
    assert studios.slug("???") == "studio"


def test_names_that_differ_only_in_capitals_and_punctuation_are_one_studio():
    table, report = studios.build(releases("NEON", "Neon", "Neon", "Warner Bros.", "Warner Bros"), [])
    assert table.select("distributor", "studio_id", "studio", "source").rows() == [
        ("NEON", "neon", "Neon", studios.SAME_NAME),  # the spelling with the most releases names it
        ("Neon", "neon", "Neon", None),
        ("Warner Bros", "warner-bros", "Warner Bros", None),  # a tie goes to the first in order
        ("Warner Bros.", "warner-bros", "Warner Bros", studios.SAME_NAME),
    ]
    assert report["respelled"] == [{"studio": "Neon", "spellings": ["NEON", "Neon"]},
                                   {"studio": "Warner Bros", "spellings": ["Warner Bros", "Warner Bros."]}]
    assert report["studios"] == 2


def test_run_writes_the_table_and_a_report(repo):
    site = repo / "site/public/data"
    site.mkdir(parents=True)
    releases("Buena Vista", "Paramount").write_parquet(site / "releases.parquet")
    (repo / "data/manual/distributor_groups.csv").write_text(
        "name,studio,source,source_url,notes\n"
        "Buena Vista,Walt Disney Studios Motion Pictures,A trade report,https://example.org/bv,\n", encoding="utf-8")
    out = studios.run()
    assert out == [site / "studios.parquet"]
    assert pl.read_parquet(out[0])["studio_id"].to_list() == ["walt-disney-studios-motion-pictures", "paramount"]
    report = json.loads((repo / "data/build" / studios.REPORT).read_text(encoding="utf-8"))
    assert (report["studios"], report["grouped_names"], report["unused_groups"]) == (2, 1, [])


def test_run_without_releases_does_nothing(repo):
    assert studios.run() == []
