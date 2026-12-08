"""Genres: Box Office Mojo's, one genre at a time, for the genre totals (``/genres``).

``titles.genres`` is Box Office Mojo's genre for the film, in one of two forms:

* the old site's one class per film (stat695data, films charted 1982-2016): "Comedy",
  "Sci-Fi Action", "Romantic Comedy", "Comedy / Drama", "Foreign / Action";
* the new site's list from a release page (films since 2017, and older films re-released since):
  "Action Adventure Sci-Fi", or "Horror · Mystery · Thriller".

Both are split into single genres. In the old classes a word before the genre can name a genre
too, so it counts as that genre: Romantic as Romance, Sports as Sport, Historical as History
("Romantic Comedy" is Romance and Comedy, as the new site would list it). Words that aren't a
genre count for nothing: Unknown, Foreign (a film not in English), IMAX (a format), Period and
Epic. A film counts for each genre it gets. A word that is none of these and no genre in
``KNOWN`` still counts as a genre, and ``checks.py`` warns about it.

Writes ``site/public/data/genres.parquet`` (each genre: an id for URLs and its name),
``title_genres.parquet`` (each film's genres) and ``data/build/genres_report.json``.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import polars as pl

from . import paths

REPORT = "genres_report.json"
SCHEMA = {"genre_id": pl.String, "name": pl.String}  # "sci-fi", "Sci-Fi"
TITLE_GENRES_SCHEMA = {"title_id": pl.String, "genre_id": pl.String}
# The old classes' words that name a genre in another form.
AS_GENRE = {"Romantic": "Romance", "Sports": "Sport", "Historical": "History"}
# Words in the old classes that aren't a genre.
NOT_GENRES = frozenset({"Unknown", "Foreign", "IMAX", "Period", "Epic"})
# The genres both sites use (the new site's are IMDb's list), so checks.py can flag anything else.
KNOWN = frozenset({
    "Action", "Adventure", "Animation", "Biography", "Comedy", "Concert", "Crime", "Documentary", "Drama",
    "Family", "Fantasy", "Film-Noir", "History", "Horror", "Music", "Musical", "Mystery", "News", "Romance",
    "Sci-Fi", "Short", "Sport", "Thriller", "War", "Western",
})
_SPLIT = re.compile(r"\s*[·/]\s*|\s+")


def split(genres: str | None) -> list[str]:
    """Box Office Mojo's genre text -> its genres, in order, once each."""
    out: list[str] = []
    for word in _SPLIT.split((genres or "").strip()):
        if not word or word in NOT_GENRES:
            continue
        name = AS_GENRE.get(word, word)
        if name not in out:
            out.append(name)
    return out


def genre_id(name: str) -> str:
    """A genre's id for URLs: its name in lower case, other characters as dashes ("sci-fi")."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def build(titles: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame, dict]:
    """titles (title_id, genres) -> genres, title_genres and a report."""
    links: list[dict] = []
    names: dict[str, str] = {}
    dropped: Counter[str] = Counter()
    for r in titles.select("title_id", "genres").iter_rows(named=True):
        for word in _SPLIT.split((r["genres"] or "").strip()):
            if word in NOT_GENRES:
                dropped[word] += 1
        for name in split(r["genres"]):
            gid = genre_id(name)
            names.setdefault(gid, name)
            links.append({"title_id": r["title_id"], "genre_id": gid})
    title_genres = (pl.DataFrame(links, schema=TITLE_GENRES_SCHEMA).unique()
                    .sort("title_id", "genre_id"))
    genres = pl.DataFrame([{"genre_id": g, "name": n} for g, n in sorted(names.items())], schema=SCHEMA)
    films = Counter(title_genres["genre_id"].to_list())
    report = {
        "films": titles.height,
        "films_with_genre_text": int(titles["genres"].is_not_null().sum()),
        "films_with_genre": int(title_genres["title_id"].n_unique()),
        "genres": genres.height,
        "links": title_genres.height,
        "films_by_genre": {names[g]: n for g, n in films.most_common()},
        "words_not_genres": dict(dropped.most_common()),
        "unknown_genres": {names[g]: n for g, n in films.most_common() if names[g] not in KNOWN},
    }
    return genres, title_genres, report


def run() -> list[Path]:
    """Build step, after the titles are final: write genres.parquet, title_genres.parquet and the report."""
    path = paths.site_data() / "titles.parquet"
    if not path.is_file():
        print("  genres: titles aren't built, so there are no genres")
        return []
    genres, title_genres, report = build(pl.read_parquet(path, columns=["title_id", "genres"]))
    out = [paths.site_data() / "genres.parquet", paths.site_data() / "title_genres.parquet"]
    genres.write_parquet(out[0])
    title_genres.write_parquet(out[1])
    build_dir = paths.data_build()
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / REPORT).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"  genres: {report['genres']} genres, {report['links']} for {report['films_with_genre']} of "
          f"{report['films']} films")
    return out
