"""genres.py: Box Office Mojo's genre text split into single genres (synthetic titles)."""

from __future__ import annotations

import polars as pl

from boffo_etl import genres


def test_split_reads_both_sites_forms():
    # The new site's lists, with spaces or middle dots.
    assert genres.split("Action Adventure Sci-Fi") == ["Action", "Adventure", "Sci-Fi"]
    assert genres.split("Horror · Mystery · Thriller") == ["Horror", "Mystery", "Thriller"]
    # The old site's classes: a word before the genre can name one too, and some words name none.
    assert genres.split("Sci-Fi Action") == ["Sci-Fi", "Action"]
    assert genres.split("Romantic Comedy") == ["Romance", "Comedy"]
    assert genres.split("Comedy / Drama") == ["Comedy", "Drama"]
    assert genres.split("Sports Drama") == ["Sport", "Drama"]
    assert genres.split("Historical Epic") == ["History"]
    assert genres.split("Period Drama") == ["Drama"]
    assert genres.split("Foreign / Action") == ["Action"]
    assert genres.split("Unknown") == genres.split("Foreign") == genres.split("IMAX") == []
    assert genres.split(None) == genres.split("") == []
    assert genres.split("Drama Drama") == ["Drama"]


def test_genre_ids_are_url_safe():
    assert genres.genre_id("Sci-Fi") == "sci-fi"
    assert genres.genre_id("Comedy") == "comedy"


def test_build_links_each_film_to_its_genres():
    titles = pl.DataFrame({
        "title_id": ["tt1", "tt2", "tt3", "tt4"],
        "genres": ["Romantic Comedy", "Comedy · Romance", "Unknown", None],
    })
    table, links, report = genres.build(titles)
    assert table.to_dicts() == [{"genre_id": "comedy", "name": "Comedy"}, {"genre_id": "romance", "name": "Romance"}]
    assert links.rows() == [("tt1", "comedy"), ("tt1", "romance"), ("tt2", "comedy"), ("tt2", "romance")]
    assert list(table.schema) == list(genres.SCHEMA) and list(links.schema) == list(genres.TITLE_GENRES_SCHEMA)
    assert (report["films"], report["films_with_genre_text"], report["films_with_genre"]) == (4, 3, 2)
    assert report["films_by_genre"] == {"Comedy": 2, "Romance": 2}
    assert report["words_not_genres"] == {"Unknown": 1}
    assert report["unknown_genres"] == {}
    assert genres.build(pl.DataFrame({"title_id": ["tt1"], "genres": ["Kaiju Action"]}))[2]["unknown_genres"] == {
        "Kaiju": 1}
