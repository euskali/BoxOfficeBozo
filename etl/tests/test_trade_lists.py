from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date

import polars as pl
import pytest

from boffo_etl import paths, trade_lists
from boffo_etl.manual import load_manual
from boffo_etl.sources import wikidata as wd

from conftest import REAL_REPO_ROOT
from test_match import film

FILMS = [
    film("Q1", "Seven Brides for Seven Brothers", 1954, tt="tt0000001", sitelinks=40),
    film("Q2", "The Bachelor and the Bobby-Soxer", 1947, tt="tt0000002", sitelinks=30),
    film("Q3", "Snow White and the Seven Dwarfs", 1937, tt="tt0000003", sitelinks=90, aliases=["Snow White (1937)"]),
    film("Q4", "Snow White", 1902, tt="tt0000004", sitelinks=2),  # far too early
    film("Q5", "The Snows of Kilimanjaro", 1952, tt="tt0000005", sitelinks=35),
    film("Q6", "Duel in the Sun", 1946, tt="tt0000006", sitelinks=40),  # premiered a year before Variety's 1947
    film("Q7", "The Paleface", 1948, tt="tt0000007", sitelinks=25),  # Variety printed 1945
    film("Q8", "Adventure", 1945, tt="tt0000008", sitelinks=30),
    film("Q9", "Adventure", 1946, tt="tt0000009", sitelinks=3),  # a lesser film of the same name
    film("Q10", "Twin Title", 1950, tt="tt0000010", sitelinks=5),
    film("Q11", "Twin Title", 1950, tt="tt0000011", sitelinks=5),  # a tie: neither
    film("Q12", "Picture 2", 1950, tt="tt0000012", sitelinks=5),  # a different number from Picture 3
    film("Q13", "Ben-Hur: A Tale of the Christ", 1925, tt="tt0000013", sitelinks=50,
         other=date(1926, 1, 8)),
    film("Q14", "Bambi", 1942, tt="tt0000014", sitelinks=80),
    film("Q15", "Ben-Hur", 1959, tt="tt0000015", sitelinks=90),
]
TITLES = pl.DataFrame(
    [
        {"title_id": "tt0000001", "wikidata_qid": "Q1", "title": "Seven Brides for Seven Brothers", "year": 1954},
        {"title_id": "bb_only_charts", "wikidata_qid": None, "title": "Only in Our Charts", "year": 1981},
    ],
    schema={"title_id": pl.String, "wikidata_qid": pl.String, "title": pl.String, "year": pl.Int32},
)


def wikidata_films() -> pl.DataFrame:
    return wd.merge_items([{**f, "dates": list(f["dates"])} for f in FILMS])


def row(title, year, rank=1):
    return {"publication": "Variety", "list_date": None, "list_title": "All-Time Top Grossers", "rank": rank,
            "title": title, "company": "M-G", "year": year, "amount_usd": 4_000_000, "is_rental": True,
            "source": "Cite", "source_url": "https://example.org", "notes": None}


@pytest.mark.parametrize("printed,title", [
    ("Seven Brides for 7 Bros.", "Seven Brides for Seven Brothers"),
    ("Bachelor and Bobbysoxer", "The Bachelor and the Bobby-Soxer"),
    ("How to Marry Millionaire", "How to Marry a Millionaire"),
    ("Weekend at Waldorf", "Week-End at the Waldorf"),
    ("30 Seconds Over Tokyo", "Thirty Seconds Over Tokyo"),
    ("Razor's Edge", "The Razor's Edge"),
])
def test_printed_titles_squash_to_the_film_title(printed, title):
    assert trade_lists.squash(printed) == trade_lists.squash(title)


def test_squash_keeps_the_words_that_matter():
    assert trade_lists.squash("Picture 2") != trade_lists.squash("Picture 3")
    assert trade_lists.squash("Snow White") != trade_lists.squash("Snow White and the Seven Dwarfs")


def matched(rows):
    out = trade_lists.match_rows(rows, wikidata_films(), TITLES)
    return [(r["title"], r["title_id"], r["wikidata_qid"], r["match_method"]) for r in out]


def test_rows_match_films_by_title_and_year():
    assert matched([
        row("Seven Brides for 7 Bros.", 1954),
        row("Bachelor and Bobbysoxer", 1947),
        row("Duel In the Sun", 1947),
        row("Adventure", 1946),
    ]) == [
        ("Seven Brides for 7 Bros.", "tt0000001", "Q1", "title_year"),
        ("Bachelor and Bobbysoxer", "tt0000002", "Q2", "title_year"),
        ("Duel In the Sun", "tt0000006", "Q6", "title_year"),
        ("Adventure", "tt0000008", "Q8", "title_year"),  # the better-known of the two
    ]


def test_a_cut_title_and_a_misprint_match():
    assert matched([row("Snow White", 1937), row("Snows of Kilmanjaro", 1952), row("Ben Hur", 1926)]) == [
        ("Snow White", "tt0000003", "Q3", "short_title"),
        ("Snows of Kilmanjaro", "tt0000005", "Q5", "fuzzy"),
        ("Ben Hur", "tt0000013", "Q13", "short_title"),
    ]


def test_nothing_is_guessed():
    assert matched([
        row("Paleface", 1945),  # the film is from 1948: too far from the printed year
        row("Twin Title", 1950),  # a tie
        row("Picture 3", 1950),  # not Picture 2
        row("Nothing Like It", 1950),
        row("Seven Brides for 7 Bros.", None),
    ]) == [
        ("Paleface", None, None, "unmatched"),
        ("Twin Title", None, None, "unmatched"),
        ("Picture 3", None, None, "unmatched"),
        ("Nothing Like It", None, None, "unmatched"),
        ("Seven Brides for 7 Bros.", None, None, "unmatched"),
    ]


def test_published_titles_match_without_wikidata():
    out = trade_lists.match_rows([row("Only in Our Charts", 1981), row("Seven Brides for 7 Bros.", 1954)], None, TITLES)
    assert [(r["title_id"], r["match_method"]) for r in out] == [
        ("bb_only_charts", "title_year"), ("tt0000001", "title_year")]


def test_a_reissue_printed_with_its_own_year_takes_the_film_of_the_same_title():
    # Variety printed Bambi's 1957 reissue as 1957 (5 Jan 1966, p. 36, scan in data/manual): too far
    # from the film's 1942 to match by year, so it takes the film its other rows matched
    assert matched([row("Bambi", 1942), row("Bambi", 1957), row("Bambi", None)]) == [
        ("Bambi", "tt0000014", "Q14", "title_year"),
        ("Bambi", "tt0000014", "Q14", "same_title"),
        ("Bambi", "tt0000014", "Q14", "same_title"),
    ]


def test_same_title_never_reaches_back_to_a_later_film():
    # a 1926 Ben-Hur row can't take the 1959 film, and a title matched to two films takes neither
    assert matched([row("Ben-Hur", 1959), row("Ben-Hur", 1926)])[1][1:] == ("tt0000013", "Q13", "short_title")
    assert matched([row("Ben-Hur", 1959), row("Ben-Hur", 1920)])[1][1:] == (None, None, "unmatched")
    assert matched([row("Twin Title", 1950), row("Twin Title", 1950)])[0][3] == "unmatched"


def test_film_key_follows_the_film_else_the_printed_title():
    out = trade_lists.match_rows([row("Bambi", 1942), row("Bambi", 1957), row("The Nothing Like It", 1950),
                                  row("Nothing Like It", 1951), row("Only in Our Charts", 1981)],
                                 wikidata_films(), TITLES)
    assert [r["film_key"] for r in out] == ["Q14", "Q14", "it like nothing", "it like nothing", "bb_only_charts"]


def test_a_title_turned_around_takes_the_film_of_the_same_words():
    # Variety, 8 Jan 1958, p. 6 (scan in data/manual) printed "80 Days Around the World"; later
    # lists print "Around the World in 80 Days"
    films = [film("Q20", "Around the World in 80 Days", 1956, tt="tt0000020", sitelinks=60)]
    out = trade_lists.match_rows([row("Around the World in 80 Days", 1957), row("80 Days Around the World", 1957),
                                  row("Best Years Our Lives", 1947), row("Best Years of Our Lives", 1947)],
                                 wd.merge_items([{**f, "dates": list(f["dates"])} for f in films]), TITLES)
    assert [(r["title_id"], r["match_method"], r["film_key"]) for r in out] == [
        ("tt0000020", "title_year", "Q20"), ("tt0000020", "same_title", "Q20"),
        (None, "unmatched", "best lives our years"), (None, "unmatched", "best lives our years")]
    assert trade_lists.word_key("Samson & Delilah") == trade_lists.word_key("Samson and Delilah")
    assert trade_lists.word_key("Picture 2") != trade_lists.word_key("Picture 3")


def link(title, year, same_as_title, same_as_year):
    return {"publication": "Variety", "title": title, "year": year, "same_as_title": same_as_title,
            "same_as_year": same_as_year, "source": "Cite", "source_url": "https://example.org", "notes": "As printed."}


def linked(rows, links):
    out = trade_lists.match_rows(rows, wikidata_films(), TITLES, links)
    return [(r["title"], r["title_id"], r["match_method"], r["film_key"]) for r in out]


def test_a_title_linked_to_another_printing_takes_that_printings_film():
    # Variety printed The Paleface as 1945 on its 1951-71 lists and as 1948 on its 1950 and
    # 1972-80 ones (Variety, 5 Jan 1972, p. 46, scan in data/manual): too far from 1948 to match
    # by year, so trade_list_titles.csv links the two
    assert linked([row("Paleface", 1945), row("The Paleface", 1948), row("Paleface", 1945)],
                  [link("Paleface", 1945, "The Paleface", 1948)]) == [
        ("Paleface", "tt0000007", "same_as", "Q7"),
        ("The Paleface", "tt0000007", "title_year", "Q7"),
        ("Paleface", "tt0000007", "same_as", "Q7"),
    ]


def test_a_linked_title_moves_to_the_film_of_the_other_printing():
    # a printing matched to another film (Variety's 1980 "Airport (1979)" is Airport 1975, not
    # Airport) takes the film of the printing it's linked to
    assert linked([row("Bambi", 1942), row("Adventure", 1945)], [link("Adventure", 1945, "Bambi", 1942)]) == [
        ("Bambi", "tt0000014", "title_year", "Q14"),
        ("Adventure", "tt0000014", "same_as", "Q14"),
    ]


def test_linked_titles_are_one_film_when_only_one_way_is_matched_or_neither():
    assert linked([row("Nothing Like It", 1950), row("Seven Brides for 7 Bros.", 1954)],
                  [link("Seven Brides for 7 Bros.", 1954, "Nothing Like It", 1950)]) == [
        ("Nothing Like It", "tt0000001", "same_as", "Q1"),
        ("Seven Brides for 7 Bros.", "tt0000001", "same_as", "Q1"),  # printed the linked way
    ]
    assert linked([row("Nothin Like This", 1951), row("Nothing Like It", 1950)],
                  [link("Nothin Like This", 1951, "Nothing Like It", 1950)]) == [
        ("Nothin Like This", None, "same_as", "it like nothing"),
        ("Nothing Like It", None, "unmatched", "it like nothing"),
    ]


def test_linked_titles_matched_to_two_films_are_left_apart_and_reported():
    rows = [row("Nothing Like It", 1950), row("Bambi", 1942), row("Adventure", 1945)]
    links = [link("Bambi", 1942, "Nothing Like It", 1950), link("Adventure", 1945, "Nothing Like It", 1950)]
    out = trade_lists.match_rows(rows, wikidata_films(), TITLES, links)
    assert [(r["title_id"], r["film_key"]) for r in out] == [
        (None, "it like nothing"), ("tt0000014", "Q14"), ("tt0000008", "Q8")]
    report = trade_lists._report(out, TITLES, 0)
    assert report["link_conflicts"] == ["Adventure (1945) -> tt0000008", "Bambi (1942) -> tt0000014",
                                        "Nothing Like It (1950) -> None"]


def test_a_link_must_name_titles_the_lists_print():
    rows = [row("Paleface", 1945), row("The Paleface", 1948)]
    assert trade_lists.missing_links(rows, [link("Paleface", 1945, "The Paleface", 1948)]) == []
    assert trade_lists.missing_links(rows, [link("Paleface", 1946, "The Paleface", 1949)]) == [
        "Variety Paleface (1946)", "Variety The Paleface (1949)"]


def test_the_real_links_name_titles_the_lists_print():
    manual = REAL_REPO_ROOT / "data" / "manual"
    rows, links = load_manual(trade_lists.CSV, manual), load_manual(trade_lists.LINKS, manual)
    assert links and trade_lists.missing_links(rows, links) == []
    # every printing of a linked film counts as one film, whatever Wikidata matches
    out = trade_lists.match_rows(rows, None, TITLES, links)
    keys = defaultdict(set)
    for r in out:
        if r.get("key_title"):
            keys[r["key_title"]].add(r["film_key"])
    assert keys and all(len(k) == 1 for k in keys.values())


def test_every_method_is_described():
    out = trade_lists.match_rows([row("Snow White", 1937), row("Snows of Kilmanjaro", 1952), row("x", 1950),
                                  row("Duel in the Sun", 1947), row("Duel in the Sun", 1980), row("Snowy", 1937)],
                                 wikidata_films(), TITLES, [link("Snowy", 1937, "Snow White", 1937)])
    assert {r["match_method"] for r in out} == set(trade_lists.METHODS)


def test_run_publishes_the_lists(repo):
    manual = paths.data_manual() / trade_lists.CSV
    header = manual.read_text(encoding="utf-8")
    with manual.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Variety", "1955-01-05", "All-Time Top Grossers", 1, "Seven Brides for 7 Bros.", "M-G", 1954,
                    5_600_000, "true", "false", "Variety, 5 Jan 1955, p. 59", "https://example.org/59", ""])
        w.writerow(["Variety", "1955-01-05", "All-Time Top Grossers", 2, "Nothing Like It", "Par", 1950,
                    4_000_000, "true", "false", "Variety, 5 Jan 1955, p. 63", "https://example.org/63", "As printed."])
    assert header.startswith("publication,")
    paths.site_data().mkdir(parents=True)
    TITLES.with_columns(pl.lit(None, pl.Date).alias("release_date")).write_parquet(paths.site_data() / "titles.parquet")
    paths.data_build().mkdir(parents=True)
    wikidata_films().write_parquet(paths.data_build() / "wikidata_films.parquet")

    [out] = trade_lists.run()
    df = pl.read_parquet(out)
    assert dict(df.schema) == trade_lists.SCHEMA
    assert df.select("rank", "title", "title_id", "match_method", "is_rental", "whole_list", "notes").rows() == [
        (1, "Seven Brides for 7 Bros.", "tt0000001", "title_year", True, False, None),
        (2, "Nothing Like It", None, "unmatched", True, False, "As printed."),
    ]
    assert str(df["list_date"][0]) == "1955-01-05"
    report = json.loads((paths.data_build() / trade_lists.REPORT).read_text(encoding="utf-8"))
    assert report["match_methods"] == {"title_year": 1, "unmatched": 1}
    assert report["on_the_site"] == 1
    assert report["unmatched"] == ["Variety 1955-01-05 #2: Nothing Like It (1950)"]


def test_the_real_list_reads():
    rows = load_manual(trade_lists.CSV, REAL_REPO_ROOT / "data" / "manual")
    assert rows and all(trade_lists.squash(r["title"]) for r in rows)
    out = trade_lists.match_rows(rows, None, TITLES)  # no Wikidata here: just that it runs
    assert len(out) == len(rows)
