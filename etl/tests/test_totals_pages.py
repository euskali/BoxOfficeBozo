"""The pages fetched for releases whose running total goes backward (all titles and figures made up)."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import polars as pl
import pytest

from boffo_etl import paths
from boffo_etl.fetch import Fetcher, FetchDisabledError
from boffo_etl.sources import totals_pages
from fake_archive import FakeArchive

WEEKLY = "http://www.boxofficemojo.com/movies/?page=weekly&id={key}.htm"
REL = "https://www.boxofficemojo.com/release/{rl}/"


def rows(rid: str, totals: list[int | None]) -> list[dict]:
    return [{"release_id": rid, "weekend_end": date(2003, 5, 4) + timedelta(weeks=i), "total_gross": t}
            for i, t in enumerate(totals)]


@pytest.fixture
def setup(repo, monkeypatch):
    monkeypatch.setenv("BOFFO_FETCH", "1")
    site = paths.site_data()
    site.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        rows("legacy:testdrop", [100, 90, 120]) + rows("legacy:testfine", [100, None, 120])
        + rows("legacy:testlost", [100, 90]) + rows("bom:rl001", [100, 90]),
        schema={"release_id": pl.String, "weekend_end": pl.Date, "total_gross": pl.Int64},
    ).write_parquet(site / "snapshots.parquet")
    pl.DataFrame([
        {"release_id": f"legacy:{k}", "source_key": k, "source": "stat695", "bom_release_id": None}
        for k in ("testdrop", "testfine", "testlost")
    ] + [{"release_id": "bom:rl001", "source_key": "rl001", "source": "bom_weekend", "bom_release_id": "rl001"}],
        schema={c: pl.String for c in ("release_id", "source_key", "source", "bom_release_id")},
    ).write_parquet(site / "releases.parquet")
    fa = FakeArchive()
    for ts in ("20050101000000", "20120101000000", "20190101000000"):
        fa.add_wayback(WEEKLY.format(key="testdrop"), ts, f"<html>weekly {ts}</html>")
    fa.add_wayback(WEEKLY.format(key="testfine"), "20190101000000", "<html>weekly</html>")
    fa.add_wayback(REL.format(rl="rl001"), "20210101000000", "<html>release</html>")
    return fa, Fetcher(httpx.Client(transport=httpx.MockTransport(fa)), min_interval=0, sleep=lambda s: None)


def test_fetches_the_newest_pages_of_releases_that_go_backward_once(setup, capsys):
    fa, fetcher = setup
    totals_pages.run(fetcher)
    pages = [u for u in fa.requests if "/cdx/" not in u]
    assert len(pages) == 3
    assert any("20190101000000" in u and "testdrop" in u for u in pages)
    assert any("20120101000000" in u and "testdrop" in u for u in pages)
    assert any("rl001" in u for u in pages)
    assert "'fetched': 2" in (out := capsys.readouterr().out) and "'never archived': 1" in out
    fa.requests.clear()
    totals_pages.run(fetcher)
    assert fa.requests == []


def test_offline_it_is_skipped(setup, monkeypatch):
    _, fetcher = setup
    monkeypatch.delenv("BOFFO_FETCH")
    with pytest.raises(FetchDisabledError):
        totals_pages.run(fetcher)


def test_weekly_tab_keys():
    assert totals_pages.weekly_key(WEEKLY.format(key="TestDrop")) == "testdrop"
    assert totals_pages.weekly_key("http://www.boxofficemojo.com/movies/?page=daily&id=x.htm") is None
    assert totals_pages.weekly_key(WEEKLY.format(key="x") + "&sort=date") is None
    assert "page%3Dweekly" in totals_pages.weekly_cdx_url("t")  # the filter reaches the query
