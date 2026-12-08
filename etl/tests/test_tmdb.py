"""TMDB hints for the Box Office Game, against fake QLever and TMDB APIs (no network). The films
are the query fixture's (site/src/queries/testdata/fixture.sql); the TMDB answers are made up."""

from __future__ import annotations

import json
from datetime import date, timedelta
from urllib.parse import parse_qs

import duckdb
import httpx
import polars as pl
import pytest

from boffo_etl import paths
from boffo_etl.fetch import Fetcher
from boffo_etl.sources import tmdb

from conftest import REAL_REPO_ROOT

FIXTURE = REAL_REPO_ROOT / "site" / "src" / "queries" / "testdata" / "fixture.sql"
TOKEN = "test-token-not-real"
QIDS = {"test_alpha": "Q101", "test_bravo": "Q102", "test_charlie": "Q103"}
TTS = {"Q101": "tt0000101", "Q102": "tt0000102", "Q103": "tt0000103"}
P4947 = {"Q101": "501", "Q102": "502"}  # charlie's TMDB id is found through its IMDb id
MOVIES = {
    501: {"id": 501, "title": "Test Film Alpha", "tagline": "Alpha's tagline.", "overview": "Alpha happens.",
          "genres": [{"id": 1, "name": "Comedy"}], "production_companies": [{"name": "Test Studio"}],
          "budget": 1, "translations": {"translations": [
              {"iso_639_1": "en", "iso_3166_1": "US", "data": {"tagline": "Alpha's tagline.", "overview": ""}},
              {"iso_639_1": "en", "iso_3166_1": "GB", "data": {"tagline": "Alpha, in Britain.", "overview": ""}},
              {"iso_639_1": "en", "iso_3166_1": "AU", "data": {"tagline": "ALPHA'S TAGLINE.", "overview": ""}},
              {"iso_639_1": "fr", "iso_3166_1": "FR", "data": {"tagline": "Le slogan.", "overview": ""}}]}},
    502: {"id": 502, "title": "Test Film Bravo", "tagline": "", "overview": "  Bravo  happens. Then more. ",
          "genres": [{"name": "Drama"}, {"name": "Thriller"}],
          "production_companies": [{"name": f"Studio {i}"} for i in range(1, 6)],
          "translations": {"translations": [
              {"iso_639_1": "en", "iso_3166_1": "CA", "data": {"tagline": "Bravo, from Canada.", "overview": ""}}]}},
    503: {"id": 503, "title": "Test Film Charlie", "tagline": None, "overview": None, "genres": [],
          "production_companies": [], "translations": {"translations": []}},
}


class FakeApis:
    def __init__(self):
        self.qlever = 0
        self.tmdb: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "qlever.dev":
            self.qlever += 1
            query = parse_qs(request.url.query.decode())["query"][0]
            rows = [{"item": {"type": "uri", "value": f"http://www.wikidata.org/entity/{q}"},
                     "tmdb": {"type": "literal", "value": t}}
                    for q, t in P4947.items() if f"wd:{q}" in query]
            return httpx.Response(200, json={"head": {"vars": ["item", "tmdb"]}, "results": {"bindings": rows}})
        assert request.url.host == tmdb.HOST and not request.url.fragment
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        self.tmdb.append(request.url.path)
        if request.url.path.startswith("/3/find/"):
            assert request.url.params["external_source"] == "imdb_id"
            found = [{"id": 503}] if request.url.path.endswith("tt0000103") else []
            return httpx.Response(200, json={"movie_results": found, "tv_results": []})
        movie = MOVIES[int(request.url.path.rsplit("/", 1)[1])]
        assert request.url.params["append_to_response"] == "translations"
        return httpx.Response(200, json=movie)


@pytest.fixture
def apis(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    monkeypatch.delenv(tmdb.TOKEN_ENV, raising=False)
    site, build = paths.site_data(), paths.data_build()
    site.mkdir(parents=True)
    build.mkdir(parents=True)
    con = duckdb.connect()
    con.execute(FIXTURE.read_text(encoding="utf-8"))
    for tid, qid in QIDS.items():
        con.execute("UPDATE titles SET wikidata_qid = ? WHERE title_id = ?", [qid, tid])
    for name in ("titles", "releases", "snapshots", "title_cume", "credits", "people", "cpi", "ticket_prices",
                 "blank_check"):
        con.execute(f"COPY {name} TO '{(site / f'{name}.parquet').as_posix()}' (FORMAT parquet)")
    pl.DataFrame({"qid": list(TTS), "tt": list(TTS.values())}).write_parquet(build / "wikidata_films.parquet")
    fake = FakeApis()
    return fake, Fetcher(httpx.Client(transport=httpx.MockTransport(fake)), min_interval=0, sleep=lambda s: None)


DAY = date(2026, 12, 4)


def table() -> dict[str, dict]:
    return {r["title_id"]: r for r in pl.read_parquet(paths.site_data() / "film_info.parquet").to_dicts()}


def report() -> dict:
    return json.loads((paths.data_build() / tmdb.REPORT).read_text(encoding="utf-8"))


def test_game_films_are_each_games_top_five_newest_episodes_first(apis):
    films = tmdb.game_films(paths.site_data(), paths.data_build())
    # charlie's games (SF050, then 102) come before alpha's (101); india matched no Wikidata film
    assert [(f.title_id, f.qid, f.tt) for f in films] == [
        ("test_bravo", "Q102", "tt0000102"), ("test_charlie", "Q103", "tt0000103"),
        ("test_alpha", "Q101", "tt0000101"), ("bb_india", None, None)]


def test_without_a_token_only_wikidata_is_asked(apis):
    fake, fetcher = apis
    [out] = tmdb.run(fetcher, DAY)
    assert (fake.qlever, fake.tmdb) == (1, [])
    assert pl.read_parquet(out).schema == pl.Schema(tmdb.SCHEMA) and table() == {}
    r = report()
    assert (r["token"], r["fetch"]["stopped"], r["complete"]) == (False, "no TMDB_API_TOKEN", False)


def test_with_a_token_every_film_gets_its_hints(apis, monkeypatch):
    fake, fetcher = apis
    monkeypatch.setenv(tmdb.TOKEN_ENV, TOKEN)
    tmdb.run(fetcher, DAY)
    assert fake.tmdb == ["/3/movie/502", "/3/find/tt0000103", "/3/movie/503", "/3/movie/501"]
    got = table()
    assert set(got) == {"test_alpha", "test_bravo", "test_charlie"}
    alpha, bravo, charlie = got["test_alpha"], got["test_bravo"], got["test_charlie"]
    assert (alpha["tagline"], alpha["other_taglines"]) == ("Alpha's tagline.", ["Alpha, in Britain."])
    assert (alpha["studios"], alpha["genres"], alpha["fetched"]) == ("Test Studio", "Comedy", DAY)
    assert (bravo["tagline"], bravo["other_taglines"]) == ("Bravo, from Canada.", [])  # none of its own
    assert bravo["overview"] == "Bravo happens. Then more."
    assert bravo["studios"] == "Studio 1, Studio 2, Studio 3" and bravo["genres"] == "Drama, Thriller"
    assert (charlie["tmdb_id"], charlie["tagline"], charlie["overview"]) == (503, None, None)
    r = report()
    assert (r["complete"], r["with_details"], r["without_tmdb_id"], r["with_other_taglines"]) == (True, 3, 1, 1)
    for meta in (paths.data_raw() / "http").rglob("*.meta.json"):
        assert TOKEN not in meta.read_text(encoding="utf-8")


def test_answers_are_kept_five_months_and_never_past_six(apis, monkeypatch):
    fake, fetcher = apis
    monkeypatch.setenv(tmdb.TOKEN_ENV, TOKEN)
    tmdb.run(fetcher, DAY)
    tmdb.run(fetcher, DAY + timedelta(days=tmdb.REFRESH_DAYS))
    assert len(fake.tmdb) == 4 and fake.qlever == 1  # still fresh; the Wikidata ids are kept
    later = DAY + timedelta(days=tmdb.REFRESH_DAYS + 1)
    tmdb.run(fetcher, later)
    assert len(fake.tmdb) == 8
    assert {e.day for e in tmdb.cached_entries()} == {later}  # the older answers went
    assert {r["fetched"] for r in table().values()} == {later}
    monkeypatch.delenv(tmdb.TOKEN_ENV)
    tmdb.run(fetcher, later + timedelta(days=tmdb.MAX_DAYS + 1))
    assert tmdb.cached_entries() == [] and table() == {}


def test_a_budget_stops_the_run_and_the_report_says_so(apis, monkeypatch):
    fake, fetcher = apis
    monkeypatch.setenv(tmdb.TOKEN_ENV, TOKEN)
    tmdb.run(fetcher, DAY, deadline=0.0)
    r = report()
    assert (r["fetch"]["stopped"], r["complete"]) == ("time budget", False)
