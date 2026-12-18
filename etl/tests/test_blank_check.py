"""The Blank Check wiki's list of films covered, against a fake wiki API (no network). The page
below is written for the tests in the shape of the real one: a sortable table with rowspans, an
episode cell linking to the episode page, and <sub> notes under some titles. Its films are
fictional."""

from __future__ import annotations

import json
from datetime import date

import httpx
import polars as pl
import pytest

from boffo_etl import paths
from boffo_etl.fetch import FetchDisabledError, Fetcher
from boffo_etl.match import TITLE_SCHEMA
from boffo_etl.sources import blank_check as bc

PAGE = """<div class="mw-parser-output"><p>The podcast has covered <i>many</i> films.</p>
<h2><span class="mw-headline" id="All_Films">All Films</span></h2>
<table class="wikitable sortable article-table">
<tbody><tr style="color:black"><th>Title</th><th>Episode #</th><th>Series</th><th>Year</th><th>Rating</th><th>Length</th></tr>
<tr><td>Test Picture One</td><td><a href="/wiki/Test_Picture_One" title="Test Picture One">101</a></td>
<td rowspan="2"><a href="/wiki/Test_Miniseries">Test Miniseries</a></td><td>1990</td><td>PG</td><td>1:40</td></tr>
<tr><td data-sort-value="Second Picture, The">The Second Picture</td><td data-sort-value="999040"><a href="/wiki/The_Second_Picture_Commentary">SF040</a></td>
<td>1991</td><td>R</td><td>2:01</td></tr>
<tr><td>Second Pic<br /><sub><i>See <a href="#second">The Second Picture</a></i></sub></td><td></td><td></td><td></td><td></td><td></td></tr>
<tr><td>Test Road Picture 2<br /><sub>(The Highway Test)</sub></td><td><a href="/wiki/Test_Road_Picture_2">102</a></td>
<td><a href="/wiki/Test_Miniseries">Test Miniseries</a></td><td>1992</td><td>R</td><td>1:35</td></tr>
<tr><td>A Test Episode<br /><sub>(Test Anthology)</sub></td><td><a href="/wiki/Test_Anthology">SF041</a></td>
<td rowspan="2"><a href="/wiki/Test_Commentaries">Test Commentaries</a></td><td>1985</td><td>TV-MA</td><td>0:30</td></tr>
<tr><td>A Test Short</td><td><a href="/wiki/Test_Shorts">SF042</a></td><td>1993</td><td>NR</td><td>0:12</td></tr>
<tr><td>Test Saga: The Return</td><td><a href="/wiki/Test_Saga_(Part_1)">201</a> <a href="/wiki/Test_Saga_(Part_2)">202</a></td>
<td>Test Saga Pod</td><td>2003-2005</td><td>NR</td><td>2:00</td></tr>
<tr><td>Test Secret Picture</td><td><a href="/wiki/Talking_the_Walk_(Episode)">TTW001</a></td>
<td>Talking the Walk</td><td>2015</td><td>PG</td><td>2:03</td></tr>
<tr><td>Test Picture Three</td><td><a href="/wiki/Test_Picture_Three">103</a></td>
<td>Test Miniseries</td><td>1994</td><td>PG-13</td><td>1:50</td></tr>
<tr><td>Test Pictures Four</td><td><a href="/wiki/Test_Pictures_Four">104</a></td>
<td>Test Miniseries</td><td>1996</td><td>PG-13</td><td>1:50</td></tr>
</tbody></table></div>"""


def answer(revid: int = 7) -> dict:
    return {"parse": {"title": bc.PAGE, "pageid": 1, "revid": revid, "text": PAGE}}


def test_parse_list_reads_every_episode_row():
    rows = bc.parse_list(PAGE)
    assert [(r["wiki_title"], r["episode"], r["feed"], r["series"], r["year"]) for r in rows] == [
        ("Test Picture One", "101", "main", "Test Miniseries", 1990),
        ("The Second Picture", "SF040", "patreon", "Test Miniseries", 1991),  # the series cell spans two rows
        ("Test Road Picture 2", "102", "main", "Test Miniseries", 1992),
        ("A Test Episode", "SF041", "patreon", "Test Commentaries", 1985),
        ("A Test Short", "SF042", "patreon", "Test Commentaries", 1993),
        ("Test Saga: The Return", "201", "main", "Test Saga Pod", 2003),  # the first of two parts
        ("Test Secret Picture", "TTW001", "other", "Talking the Walk", 2015),
        ("Test Picture Three", "103", "main", "Test Miniseries", 1994),
        ("Test Pictures Four", "104", "main", "Test Miniseries", 1996),
    ]
    one, second, road, episode, short, saga, _, _, _ = rows
    assert (one["page"], one["rating"], one["runtime_minutes"], one["episode_no"]) == ("Test Picture One", "PG", 100, 101)
    assert (second["page"], second["episode_no"]) == ("The Second Picture Commentary", 40)
    assert (road["note"], episode["note"], one["note"]) == ("The Highway Test", "Test Anthology", None)
    assert (short["runtime_minutes"], saga["page"]) == (12, "Test Saga (Part 1)")


def test_parse_list_needs_the_table():
    with pytest.raises(ValueError):
        bc.parse_list("<p>No table here</p>")


def titles(*rows: tuple) -> pl.DataFrame:
    keys = ("title_id", "wikidata_qid", "title", "year")
    return pl.DataFrame([dict(zip(keys, r)) for r in rows], schema={k: TITLE_SCHEMA[k] for k in keys})


TITLES = titles(
    ("t_one", "Q1", "Test Picture One", 1990),
    ("t_second", "Q2", "Second Picture", 1991),  # the chart dropped "The"
    ("t_highway", "Q3", "The Highway Test", 1992),  # charted under the note's title
    ("t_three", "Q4", "Picture Three (Test)", 1995),  # Wikidata's label matches; a year later
    ("t_four", "Q5", "Test Picture Four", 1996),  # one letter off
    ("t_episode", "Q6", "A Test Episode", 1985),  # a film of the same name as the TV episode
    ("t_old", "Q7", "Test Secret Picture", 1975),  # same title, 40 years earlier
)
FILMS = pl.DataFrame([{"qid": "Q4", "label": "Test Picture Three", "aliases": ["TPT"]}],
                     schema={"qid": pl.String, "label": pl.String, "aliases": pl.List(pl.String)})


def test_match_rows_by_title_and_year():
    got = {r["episode"]: (r["title_id"], r["match_method"]) for r in bc.match_rows(bc.parse_list(PAGE), TITLES, FILMS)}
    assert got == {
        "101": ("t_one", "title_year"),
        "SF040": ("t_second", "title_year"),
        "102": ("t_highway", "note_title"),
        "SF041": (None, "tv"),
        "SF042": (None, "short"),
        "201": (None, "unmatched"),
        "TTW001": (None, "unmatched"),
        "103": ("t_three", "title_year"),
        "104": ("t_four", "fuzzy"),
    }


def test_numbers_must_agree_for_a_fuzzy_match():
    films = titles(("t_two", None, "Test Picture Two", 1990))
    row = {"wiki_title": "Test Picture One", "year": 1990, "rating": "PG", "runtime_minutes": 90}
    assert bc.match_rows([row], films, None)[0]["match_method"] == "unmatched"


def wiki_row(title: str, year: int) -> dict:
    return {"wiki_title": title, "year": year, "rating": "R", "runtime_minutes": 100}


def test_a_film_that_opened_here_years_later_matches_by_its_first_release():
    films = pl.DataFrame(
        [{"qid": "Q10", "label": "Test Old Boy", "aliases": [],
          "dates": [{"date": date(2005, 3, 25), "year": 2005, "precision": 11, "place": "Q30"},
                    {"date": date(2003, 11, 21), "year": 2003, "precision": 11, "place": "Q884"}]},
         {"qid": "Q11", "label": "Test Puppet", "aliases": [],
          "dates": [{"date": date(2019, 12, 19), "year": 2019, "precision": 11, "place": "Q38"}]}],
        schema={"qid": pl.String, "label": pl.String, "aliases": pl.List(pl.String),
                "dates": pl.List(pl.Struct({"date": pl.Date, "year": pl.Int32, "precision": pl.Int8, "place": pl.String}))})
    ts = titles(("t_oldboy", "Q10", "Test Old Boy", 2005), ("t_remake", None, "Test Old Boy", 2013),
                ("t_puppet", "Q11", "Test Puppet", 2020))
    out = bc.match_rows([wiki_row("Test Old Boy", 2003), wiki_row("Test Puppet", 2022)], ts, films)
    assert [(r["title_id"], r["match_method"]) for r in out] == [("t_oldboy", "title_year"), (None, "unmatched")]
    # without Wikidata's dates, two years apart is too far
    assert bc.match_rows([wiki_row("Test Old Boy", 2003)], ts, None)[0]["match_method"] == "unmatched"


def test_a_year_tag_and_a_trailing_1_are_dropped():
    ts = titles(("t_star", None, "A Test Star", 2018), ("t_star_old", None, "A Test Star", 1976),
                ("t_hotel", None, "Test Hotel", 2012), ("t_hotel2", None, "Test Hotel 2", 2015))
    out = bc.match_rows([wiki_row("A Test Star (2018)", 2018), wiki_row("A Test Star (1976)", 1976),
                         wiki_row("Test Hotel 1", 2012)], ts, None)
    assert [r["title_id"] for r in out] == ["t_star", "t_star_old", "t_hotel"]


def test_a_title_after_one_films_colon_matches():
    ts = titles(("t_moon", None, "The Test Saga: New Test Moon", 2009),
                ("t_dawn", None, "The Test Saga: Test Dawn Part 1", 2011),
                ("t_a", None, "Test A: The Return", 2003), ("t_b", None, "Test B: The Return", 2003))
    out = bc.match_rows([wiki_row("New Test Moon", 2009), wiki_row("Test Dawn — Part 1", 2011),
                         wiki_row("The Return", 2003), wiki_row("New Test Moon", 2015)], ts, None)
    assert [(r["title_id"], r["match_method"]) for r in out] == [
        ("t_moon", "subtitle"), ("t_dawn", "subtitle"),
        (None, "unmatched"),  # two films' subtitles: no telling which
        (None, "unmatched"),  # years apart
    ]


class FakeWiki:
    def __init__(self):
        self.calls = 0
        self.fail = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == bc.HOST and request.url.params["page"] == bc.PAGE
        assert not request.url.fragment  # the week tag is never sent
        self.calls += 1
        if self.fail:
            return httpx.Response(404)
        return httpx.Response(200, json=answer(revid=self.calls))


@pytest.fixture
def wiki(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    fake = FakeWiki()
    site = paths.site_data()
    site.mkdir(parents=True)
    TITLES.with_columns(pl.lit(None, pl.Date).alias("release_date")).write_parquet(site / "titles.parquet")
    paths.data_build().mkdir(parents=True)
    FILMS.write_parquet(paths.data_build() / "wikidata_films.parquet")  # Wikidata's labels and aliases
    return fake, Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)


WEEK1 = date(2026, 12, 4)
WEEK2 = date(2026, 12, 11)


def test_run_writes_the_table_and_report(wiki):
    fake, fetcher = wiki
    [out] = bc.run(fetcher, WEEK1)
    df = pl.read_parquet(out)
    assert df.schema == pl.Schema(bc.SCHEMA) and df.height == 9
    report = json.loads((paths.data_build() / bc.REPORT).read_text(encoding="utf-8"))
    assert (report["week"], report["this_week"], report["revid"], report["films_matched"]) == ("2026-W49", True, 1, 5)
    assert report["feeds"] == {"main": 5, "patreon": 3, "other": 1}
    assert report["unmatched_since_1982_examples"] == ["Test Saga: The Return (2003), 201", "Test Secret Picture (2015), TTW001"]
    bc.run(fetcher, WEEK1)
    assert fake.calls == 1  # cached for the week


def test_a_new_week_asks_again_and_drops_the_old_answer(wiki):
    fake, fetcher = wiki
    bc.run(fetcher, WEEK1)
    bc.run(fetcher, WEEK2)
    assert fake.calls == 2
    assert [c.tag for c in bc.cached_answers()] == ["2026-W50"]


def test_a_failed_week_uses_the_last_answer_and_says_so(wiki):
    fake, fetcher = wiki
    bc.run(fetcher, WEEK1)
    fake.fail = True
    bc.run(fetcher, WEEK2)
    report = json.loads((paths.data_build() / bc.REPORT).read_text(encoding="utf-8"))
    assert (report["week"], report["this_week"]) == ("2026-W49", False)
    assert "404" in report["stale_reason"]


def test_nothing_cached_and_offline_is_fetch_disabled(repo):
    site = paths.site_data()
    site.mkdir(parents=True)
    TITLES.write_parquet(site / "titles.parquet")
    with pytest.raises(FetchDisabledError):
        bc.run(Fetcher(), WEEK1)
