from __future__ import annotations

from pathlib import Path

import pytest

from boffo_etl.manual import SCHEMAS, load_manual, validate_manual_dir

from conftest import REAL_REPO_ROOT


def errors(issues):
    return [i for i in issues if i.severity == "error"]


def test_committed_manual_dir_is_valid():
    issues = validate_manual_dir(REAL_REPO_ROOT / "data" / "manual")
    assert errors(issues) == []


def test_committed_manual_csvs_have_exact_headers():
    for name, schema in SCHEMAS.items():
        lines = (REAL_REPO_ROOT / "data" / "manual" / name).read_text(encoding="utf-8").splitlines()
        assert lines[0] == ",".join(schema.columns), name


def write(repo: Path, name: str, *rows: str, header: str | None = None) -> None:
    head = header if header is not None else ",".join(SCHEMAS[name].columns)
    (repo / "data" / "manual" / name).write_text("\n".join([head, *rows]) + "\n", encoding="utf-8")


def test_clean_repo_ok(repo):
    assert validate_manual_dir(repo / "data" / "manual") == []


GOOD_TP = "1990,4.23,Some Published Table,https://example.org/t,"


def test_valid_ticket_row(repo):
    write(repo, "ticket_prices.csv", GOOD_TP)
    assert validate_manual_dir(repo / "data" / "manual") == []
    assert load_manual("ticket_prices.csv", repo / "data" / "manual")[0]["year"] == 1990


@pytest.mark.parametrize("src", ["", "   ", "TODO", "tbd", "N/A", "?", "-", "Made Up", "see TODO later", "fixme: x"])
def test_bad_source(repo, src):
    write(repo, "ticket_prices.csv", f'1990,4.23,"{src}",,')
    assert errors(validate_manual_dir(repo / "data" / "manual"))


def test_bad_header(repo):
    write(repo, "ticket_prices.csv", header="year,price,source,source_url,notes")
    es = errors(validate_manual_dir(repo / "data" / "manual"))
    assert es and "header" in es[0].message


def test_duplicate_key(repo):
    write(repo, "ticket_prices.csv", GOOD_TP, GOOD_TP)
    es = errors(validate_manual_dir(repo / "data" / "manual"))
    assert len(es) == 1 and "duplicate" in es[0].message and es[0].line == 3


@pytest.mark.parametrize("url", ["ftp://x.org", "www.example.org", "example.org/a"])
def test_non_http_source_url(repo, url):
    write(repo, "ticket_prices.csv", f"1990,4.23,Cite,{url},")
    assert errors(validate_manual_dir(repo / "data" / "manual"))


@pytest.mark.parametrize("row", ["1899,4,Cite,,", "2101,4,Cite,,", "1990,0,Cite,,", "1990,-1,Cite,,", "abc,1,Cite,,"])
def test_ticket_ranges(repo, row):
    write(repo, "ticket_prices.csv", row)
    assert errors(validate_manual_dir(repo / "data" / "manual"))


def test_baseline_rules(repo):
    good = "Some Film,1977,Q123,tt0000123,1000000,1981-12-31,false,Cite,https://example.org,"
    write(repo, "pre1982_baseline.csv", good)
    assert validate_manual_dir(repo / "data" / "manual") == []
    for bad in [
        good.replace(",1977,", ",1982,"),
        good.replace("1981-12-31", "1982-01-01"),
        good.replace(",false,", ",maybe,"),
        good.replace("Q123", "123"),
        good.replace("tt0000123", "tt12"),
        good.replace(",1000000,", ",0,"),
    ]:
        write(repo, "pre1982_baseline.csv", bad)
        assert errors(validate_manual_dir(repo / "data" / "manual")), bad


def test_baseline_pk_falls_back_to_title_year(repo):
    row = "Some Film,1977,,,1000000,1981-12-31,true,Cite,,"
    write(repo, "pre1982_baseline.csv", row, row)
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(repo / "data" / "manual")))


def test_admissions_estimate_rules(repo):
    good = "Some Film,tt0000123,178119600,2018-12-22,Cite,https://example.org,"
    write(repo, "admissions_estimates.csv", good)
    assert validate_manual_dir(repo / "data" / "manual") == []
    row = load_manual("admissions_estimates.csv", repo / "data" / "manual")[0]
    assert (row["admissions"], str(row["as_of"])) == (178119600, "2018-12-22")
    for bad in [
        good.replace(",178119600,", ",0,"),
        good.replace(",178119600,", ",1.5e8,"),
        good.replace("2018-12-22", "22 Dec 2018"),
        good.replace("tt0000123", "bb_some_film"),
        good.replace(",Cite,", ",TODO,"),
    ]:
        write(repo, "admissions_estimates.csv", bad)
        assert errors(validate_manual_dir(repo / "data" / "manual")), bad
    write(repo, "admissions_estimates.csv", good, good)
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(repo / "data" / "manual")))


def test_id_override_and_groups(repo):
    write(repo, "id_overrides.csv", "ongoldenpond,tt0082846,,,Cite,,", "x,bb_foo_1,,,Cite,,")
    write(repo, "title_groups.csv", "k1,tt1234567,Label,Cite,,")
    assert validate_manual_dir(repo / "data" / "manual") == []
    write(repo, "id_overrides.csv", "k,BB_foo,,,Cite,,")
    assert errors(validate_manual_dir(repo / "data" / "manual"))


def test_distributor_group_rules(repo):
    manual = repo / "data" / "manual"
    write(repo, "distributor_groups.csv", "Buena Vista,Walt Disney Studios Motion Pictures,A trade report,https://example.org,",
          "Fox,20th Century Studios,A capture,,")
    assert validate_manual_dir(manual) == []
    assert [r["studio"] for r in load_manual("distributor_groups.csv", manual)] == [
        "Walt Disney Studios Motion Pictures", "20th Century Studios"]
    for bad in ("Fox,Fox,Cite,,",  # a name and its own studio
                "Fox,20th Century Studios,,,",  # no source
                "Fox,20th Century Studios,TODO,,"):
        write(repo, "distributor_groups.csv", bad)
        assert errors(validate_manual_dir(manual)), bad
    # Each row points straight at its studio, never through another grouped name.
    write(repo, "distributor_groups.csv", "Fox,Twentieth Century Fox,Cite,,",
          "Twentieth Century Fox,20th Century Studios,Cite,,")
    assert [e.line for e in errors(validate_manual_dir(manual))] == [2]
    write(repo, "distributor_groups.csv", "Fox,20th Century Studios,Cite,,", "Fox,Fox Searchlight,Cite,,")
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(manual)))


LIST = "Variety,1955-01-05,All-Time Top Grossers"


def alltime(rank: int, amount: int, year: str = "1950", rental: str = "true", title: str = "",
            whole: str = "true") -> str:
    return f"{LIST},{rank},{title or f'Film {rank}'},M-G,{year},{amount},{rental},{whole},Cite,https://example.org,"


def test_alltime_list_rules(repo):
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(2, 9000000), alltime(3, 4000000, year=""))
    assert validate_manual_dir(repo / "data" / "manual") == []
    rows = load_manual("trade_alltime_lists.csv", repo / "data" / "manual")
    assert [(r["rank"], r["amount_usd"], r["year"], r["is_rental"], r["whole_list"]) for r in rows] == [
        (1, 9000000, 1950, True, True), (2, 9000000, 1950, True, True), (3, 4000000, None, True, True)]
    assert str(rows[0]["list_date"]) == "1955-01-05"
    for bad in [
        alltime(1, 0),
        alltime(1, 4500000).replace(",4500000,", ",4.5e6,"),
        alltime(0, 9000000),
        alltime(1, 9000000, year="1956"),  # a year after the list's date
        alltime(1, 9000000, rental="maybe"),
        alltime(1, 9000000, whole=""),  # whole_list is required
        alltime(1, 9000000).replace("1955-01-05", "Jan 5 1955"),
        alltime(1, 9000000).replace(",Cite,", ",TODO,"),
        alltime(1, 9000000).replace(",https://example.org,", ",,"),  # source_url is required
    ]:
        write(repo, "trade_alltime_lists.csv", bad)
        assert errors(validate_manual_dir(repo / "data" / "manual")), bad
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(1, 8000000))
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(repo / "data" / "manual")))


def test_alltime_list_runs_from_rank_1_biggest_first(repo):
    path = repo / "data" / "manual"
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(3, 8000000))
    assert [(e.line, "rank 3 where rank 2 should be" in e.message) for e in errors(validate_manual_dir(path))] == [(3, True)]
    write(repo, "trade_alltime_lists.csv", alltime(2, 9000000))
    assert errors(validate_manual_dir(path))
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(2, 9500000))
    es = errors(validate_manual_dir(path))
    assert len(es) == 1 and es[0].line == 3 and "bigger than the figure above it (9000000)" in es[0].message
    # The paper's own slip stays where it was printed when the notes say so.
    out_of_order = alltime(2, 9500000) + "Printed out of order: Film 1 above it has a smaller figure."
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), out_of_order, alltime(3, 8000000))
    assert validate_manual_dir(path) == []
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(2, 9500000) + "Out of order?")
    assert errors(validate_manual_dir(path))
    # Two lists in one file are checked apart.
    other = alltime(1, 2000000).replace("1955-01-05", "1956-01-04")
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(2, 8000000), other)
    assert validate_manual_dir(path) == []
    # A figure the scan doesn't give as one number is left blank, and the notes say why; the
    # figures around it are still checked against each other.
    blank = alltime(2, 0).replace(",0,true,", ",,true,")
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), blank, alltime(3, 8000000))
    assert any("notes must say why" in e.message for e in errors(validate_manual_dir(path)))
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), blank + "Printed as a range.", alltime(3, 8000000))
    assert validate_manual_dir(path) == []
    assert [r["amount_usd"] for r in load_manual("trade_alltime_lists.csv", path)] == [9000000, None, 8000000]
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), blank + "Printed as a range.", alltime(3, 9500000))
    assert any("bigger than the figure above it (9000000)" in e.message for e in errors(validate_manual_dir(path)))
    # A list is typed in whole or only its top: it says so the same way on every row.
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000, whole="false"), alltime(2, 8000000, whole="false"))
    assert validate_manual_dir(path) == []
    write(repo, "trade_alltime_lists.csv", alltime(1, 9000000), alltime(2, 8000000, whole="false"))
    es = errors(validate_manual_dir(path))
    assert len(es) == 1 and "whole_list must be the same" in es[0].message



def further_down(amount: int | str, title: str, whole: str = "false") -> str:
    return f"{LIST},,{title},Disney,1937,{amount},true,{whole},Cite,https://example.org,"


def test_alltime_list_rows_from_below_the_top(repo):
    """Films typed in from below the typed-in top of a list (the Disney classics' re-releases)
    have no rank, a figure no bigger than the top's last, and come only with a top."""
    path = repo / "data" / "manual"
    top = [alltime(1, 9000000, whole="false"), alltime(2, 8000000, whole="false")]
    write(repo, "trade_alltime_lists.csv", *top, further_down(7000000, "Snow White"),
          further_down(8000000, "Bambi"))
    assert validate_manual_dir(path) == []
    rows = load_manual("trade_alltime_lists.csv", path)
    assert [(r["rank"], r["title"], r["amount_usd"]) for r in rows][2:] == [
        (None, "Snow White", 7000000), (None, "Bambi", 8000000)]
    write(repo, "trade_alltime_lists.csv", *top, further_down(8500000, "Snow White"))
    es = errors(validate_manual_dir(path))
    assert len(es) == 1 and es[0].line == 4 and "bigger than rank 2's (8000000)" in es[0].message
    for bad in [
        further_down("", "Snow White") + "No figure.",  # a row from further down needs a figure
        further_down(7000000, "Snow White", whole="true"),  # and can't be on a list typed in whole
    ]:
        write(repo, "trade_alltime_lists.csv", *top, bad)
        assert errors(validate_manual_dir(path)), bad
    write(repo, "trade_alltime_lists.csv", further_down(7000000, "Snow White"))
    assert any("no ranked rows" in e.message for e in errors(validate_manual_dir(path)))
    # the same title twice from further down on one list is a duplicate
    write(repo, "trade_alltime_lists.csv", *top, further_down(7000000, "Snow White"),
          further_down(6000000, "SNOW WHITE"))
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(path)))

def test_committed_alltime_lists_are_complete():
    """The pilot's list: Variety, 5 Jan 1955, All-Time Top Grossers, pp. 59 and 63.

    124 films, $4,000,000 and over in domestic rentals, from Gone With the Wind's $33,500,000
    (rank 1, p. 59) down to Sabrina's $4,000,000 (rank 124, p. 63).
    """
    rows = load_manual("trade_alltime_lists.csv", REAL_REPO_ROOT / "data" / "manual")
    variety = [r for r in rows if (r["publication"], str(r["list_date"])) == ("Variety", "1955-01-05")]
    assert [r["rank"] for r in variety] == list(range(1, 125))
    assert all(r["is_rental"] and r["whole_list"] and r["amount_usd"] >= 4000000 for r in variety)
    assert (variety[0]["title"], variety[0]["amount_usd"]) == ("Gone With the Wind", 33500000)
    assert (variety[-1]["title"], variety[-1]["amount_usd"]) == ("Sabrina", 4000000)
    assert {r["source_url"] for r in variety if r["rank"] <= 61} == {
        "https://lantern.mediahist.org/catalog/variety197-1955-01-05_0058"}
    assert {r["source_url"] for r in variety if r["rank"] > 61} == {
        "https://lantern.mediahist.org/catalog/variety197-1955-01-05_0062"}


def test_trade_list_title_links(repo):
    path = repo / "data" / "manual"
    good = 'Variety,Paleface,1945,The Paleface,1948,"Variety, 5 Jan 1972, p. 46",https://example.org/46,Printed as 1945.'
    write(repo, "trade_list_titles.csv", good)
    assert validate_manual_dir(path) == []
    [r] = load_manual("trade_list_titles.csv", path)
    assert (r["title"], r["year"], r["same_as_title"], r["same_as_year"]) == ("Paleface", 1945, "The Paleface", 1948)
    for bad in ('Variety,Paleface,1945,Paleface,1945,"Variety, 5 Jan 1972, p. 46",https://example.org/46,Itself.',
                'Variety,Paleface,19x5,The Paleface,1948,"Variety, 5 Jan 1972, p. 46",https://example.org/46,Year.',
                'Variety,Paleface,1945,The Paleface,1948,"Variety, 5 Jan 1972, p. 46",https://example.org/46,'):
        write(repo, "trade_list_titles.csv", bad)
        assert errors(validate_manual_dir(path)), bad
    # a link points straight at the way the film is printed, never at another link
    chain = 'Variety,The Paleface,1948,Paleface,1950,"Variety, 5 Jan 1972, p. 46",https://example.org/46,Chain.'
    write(repo, "trade_list_titles.csv", good, chain)
    assert any("itself linked" in e.message for e in errors(validate_manual_dir(path)))


def test_unknown_csv_is_warning(repo):
    (repo / "data" / "manual" / "extra.csv").write_text("a,b\n", encoding="utf-8")
    issues = validate_manual_dir(repo / "data" / "manual")
    assert [i.severity for i in issues] == ["warning"]


def test_release_final_totals_rows(repo):
    path = repo / "data" / "manual"
    good = "et,tt0083866,E.T.,359197037,Box Office Mojo release summary,https://example.org/et,"
    write(repo, "release_final_totals.csv", good)
    assert validate_manual_dir(path) == []
    assert load_manual("release_final_totals.csv", path)[0]["final_gross_usd"] == 359197037
    for bad in ("et,tt0083866,E.T.,359197037.5,Cite,https://example.org/et,",  # a whole number of dollars
                "et,tt0083866,E.T.,0,Cite,https://example.org/et,",
                "et,Q11621,E.T.,359197037,Cite,https://example.org/et,",  # a title_id, not a QID
                "et,tt0083866,E.T.,359197037,Cite,,",  # needs a link to the page
                "et,tt0083866,E.T.,359197037,TODO,https://example.org/et,"):
        write(repo, "release_final_totals.csv", bad)
        assert errors(validate_manual_dir(path)), bad
    write(repo, "release_final_totals.csv", good, good)
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(path)))


def test_first_run_exclusions_rows(repo):
    path = repo / "data" / "manual"
    good = "tt0000010,Test Spiral,158085,Far too small for its first run,Cite the page,https://example.org/spiral,"
    write(repo, "first_run_exclusions.csv", good)
    assert validate_manual_dir(path) == []
    assert load_manual("first_run_exclusions.csv", path)[0]["domestic_gross_usd"] == 158085
    for bad in ("tt0000010,Test Spiral,158085.5,Too small,Cite,https://example.org/spiral,",  # whole dollars
                "Q42,Test Spiral,158085,Too small,Cite,https://example.org/spiral,",  # an IMDb id
                "tt0000010,Test Spiral,158085,,Cite,https://example.org/spiral,",  # says why
                "tt0000010,Test Spiral,158085,Too small,Cite,,",  # links the page
                "tt0000010,Test Spiral,158085,Too small,TODO,https://example.org/spiral,"):
        write(repo, "first_run_exclusions.csv", bad)
        assert errors(validate_manual_dir(path)), bad


def week(issue: str, title: str = "Test Film", page: str = "3", notes: str = "") -> str:
    return f'Variety,{issue},National Boxoffice Survey,{title},Fict,No. 1,{page},"Variety, {issue}, p. {page}",https://example.org/{issue},{notes}'


def test_weekly_number_ones_rows(repo):
    path = repo / "data" / "manual"
    write(repo, "weekly_number_ones.csv", week("1950-01-04"), week("1950-01-11", title="", notes="No #1 named."))
    assert validate_manual_dir(path) == []
    rows = load_manual("weekly_number_ones.csv", path)
    assert [(str(r["issue_date"]), r["title"], r["page"]) for r in rows] == [
        ("1950-01-04", "Test Film", 3), ("1950-01-11", None, 3)]
    for bad in (week("1982-01-06"), week("1950-01-04", page=""), week("1950-01-04", page="0"),
                week("1950-01-04", title=""), week("1950-13-04")):
        write(repo, "weekly_number_ones.csv", bad)
        assert errors(validate_manual_dir(path)), bad


def test_weekly_number_ones_gap_is_a_warning(repo):
    path = repo / "data" / "manual"
    write(repo, "weekly_number_ones.csv", week("1950-01-04"), week("1950-01-18"), week("1951-01-03"))
    issues = validate_manual_dir(path)
    assert errors(issues) == []
    assert [(i.severity, i.message) for i in issues] == [
        ("warning", "Variety: 14 days since the issue of 1950-01-04 (a week not read yet)")]


def test_snapshot_corrections_rows(repo):
    path = repo / "data" / "manual"
    good = "bom:rl2625537537,2017-04-16,The Salesman,3402067,2402067,Box Office Mojo release page,https://example.org/s,"
    write(repo, "snapshot_corrections.csv", good)
    assert validate_manual_dir(path) == []
    row = load_manual("snapshot_corrections.csv", path)[0]
    assert (row["weekend_end"].isoformat(), row["total_gross_usd"]) == ("2017-04-16", 2402067)
    for bad in ("rl2625537537,2017-04-16,The Salesman,3402067,2402067,Cite,https://example.org/s,",  # no prefix
                "bom:rl2625537537,2017-4-16,The Salesman,3402067,2402067,Cite,https://example.org/s,",
                "bom:rl2625537537,2017-04-16,The Salesman,3402067,2402067.5,Cite,https://example.org/s,",
                "bom:rl2625537537,2017-04-16,The Salesman,2402067,2402067,Cite,https://example.org/s,",  # no change
                "bom:rl2625537537,2017-04-16,The Salesman,3402067,2402067,Cite,,",  # needs a link
                "bom:rl2625537537,2017-04-16,The Salesman,3402067,2402067,TODO,https://example.org/s,"):
        write(repo, "snapshot_corrections.csv", bad)
        assert errors(validate_manual_dir(path)), bad
    write(repo, "snapshot_corrections.csv", good, good)
    assert any("duplicate" in e.message for e in errors(validate_manual_dir(path)))
