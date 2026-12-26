"""``make sample-data``: a small fictional dataset in site/public/data, for working on the site.

The ETL can't fetch locally, so without this a fresh clone has no data to run the site on. The
films, people and numbers here are made up (every title starts with "Sample:", every name is
a placeholder) and the manifest says ``"sample": true``: the site shows a banner, the data
tests skip, and ``make check`` fails, so sample data can't pass for the real thing. It is never
deployed: the CI data build makes the real tables from scratch. ``make pull-data`` copies the
real published tables instead.

Run with ``python -m boffo_etl.sample [--force]``. It won't overwrite real data without --force.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, datetime, timedelta, timezone

import polars as pl

from . import genres, paths, studios
from .build import RELEASES_OUT_SCHEMA, _table_entry
from .cume import CUME_SCHEMA, RELEASE_CUME_SCHEMA, TICKET_SCHEMA
from .match import TITLE_SCHEMA
from .sources.blank_check import SCHEMA as BLANK_CHECK_SCHEMA
from .sources.cpi import SCHEMA as CPI_SCHEMA
from .sources.credits import (COMPANIES_SCHEMA, CREDITS_SCHEMA, FRANCHISES_SCHEMA, PEOPLE_SCHEMA,
                              TITLE_COMPANIES_SCHEMA, TITLE_FRANCHISES_SCHEMA)
from .sources.daily import DAILY_FROM, MIN_GROSS
from .sources.daily import SCHEMA as DAILY_SCHEMA
from .sources.international import MARKETS_SCHEMA as INTL_MARKETS_SCHEMA
from .sources.international import WEEKENDS_SCHEMA as INTL_WEEKENDS_SCHEMA
from .sources.stat695 import SNAPSHOT_SCHEMA
from .sources.tmdb import SCHEMA as FILM_INFO_SCHEMA
from .sources.worldwide import SCHEMA as WORLDWIDE_SCHEMA
from .trade_lists import SCHEMA as TRADE_LISTS_SCHEMA
from .weekly_ones import SCHEMA as WEEKLY_ONES_SCHEMA

SEED = 1999
FIRST_SUNDAY = date(1982, 1, 3)
LAST_SUNDAY = date(2026, 11, 22)
BASELINE_DAY = date(1982, 1, 1)
FILMS = 260
RERELEASES = 12
DIRECTORS = 40
ACTORS = 120
SOURCE = "sample"
NOTE = "SAMPLE DATA: made up for local development (make sample-data)"

WORDS_A = ["Midnight", "Return of the", "Revenge of the", "Attack of the", "The Last", "Beyond the",
           "Curse of the", "Escape from the", "Night of the", "Rise of the", "Secret of the", "The Big"]
WORDS_B = ["Placeholder", "Lorem", "Ipsum", "Fixture", "Test Pattern", "Mock-Up", "Stand-In",
           "Dummy Text", "Prototype", "Rough Cut", "Understudy", "Stub"]
FIRST = ["Alex", "Sam", "Jo", "Robin", "Casey", "Dana", "Jesse", "Morgan", "Riley", "Taylor", "Quinn", "Avery"]
LAST = ["Lorem", "Ipsum", "Dolor", "Placeholder", "Testcase", "Mockwell", "Stubbs", "Fixture", "Sandbox",
        "Draft", "Example", "Specimen"]
STUDIOS = ["Sample Pictures", "Fictional Films", "Imaginary Studios", "Placeholder Bros."]
COMPANIES = ["Sample Productions", "Placeholder Entertainment", "Lorem Ipsum Films", "Mock-Up Media",
             "Stand-In Studios"]
# One genre a film in the old site's style, or two in the new site's ("Action · Comedy"), as titles.genres has them.
GENRES = ["Action", "Comedy", "Drama", "Horror", "Family", "Sci-Fi", "Romantic Comedy", "Action · Sci-Fi"]
# Franchises and their films: a long one, a trilogy inside a bigger one, and a later namesake of
# the first (Wikidata has such namesakes; the site tells them apart by their years).
FRANCHISES = [("The Placeholder Saga", range(3, 130, 18)), ("Lorem Ipsum Trilogy", (40, 47, 55)),
              ("Mock-Up Universe", (40, 47, 55, 61, 70, 90, 115)), ("The Placeholder Saga", (190, 204, 231))]
COVERED = 24  # sample films "covered" by a sample podcast feed, for Blank Check mode
SERIES = ["Sample Miniseries One", "Sample Miniseries Two", "Sample Commentaries"]
RATINGS = ["G", "PG", "PG-13", "R"]


class SampleExistsError(Exception):
    """site/public/data holds real data; pass --force to replace it."""


def is_sample_data() -> bool:
    """True when site/public/data/manifest.json is `make sample-data` output."""
    manifest = paths.site_data() / "manifest.json"
    if not manifest.is_file():
        return False
    try:
        return json.loads(manifest.read_text(encoding="utf-8")).get("sample") is True
    except (OSError, ValueError):
        return False


def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield date(y, m, 1)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _tables(rng: random.Random) -> dict[str, pl.DataFrame]:
    cpi = {m: round(94.0 * 1.028 ** ((m.year - 1982) + (m.month - 1) / 12), 3)
           for m in _months(date(1982, 1, 1), LAST_SUNDAY)}
    prices = {y: round(2.9 * 1.03 ** (y - 1982), 2) for y in range(1982, LAST_SUNDAY.year + 1)}

    people = [{"person_id": f"sample_d{i:03d}", "imdb_id": None,
               "name": f"{FIRST[i % len(FIRST)]} {LAST[(i * 5) % len(LAST)]} (director)"} for i in range(DIRECTORS)]
    people += [{"person_id": f"sample_a{i:03d}", "imdb_id": None,
                "name": f"{FIRST[(i * 7) % len(FIRST)]} {LAST[i % len(LAST)]} {i // len(LAST) + 1}"} for i in range(ACTORS)]

    titles, releases, credits, runs = [], [], [], []
    # Two films from before 1982 with sourced-looking (but made-up) baselines: one gross, one rentals.
    for n, (name, year, gross, rental) in enumerate([("Sample: Gone with the Placeholder", 1950, 150_000_000, False),
                                                     ("Sample: Rental Days", 1965, 40_000_000, True)]):
        tid = f"sample_old{n}"
        titles.append({"title_id": tid, "wikidata_qid": None, "title": name, "year": year, "release_date": None,
                       "distributor": STUDIOS[n], "genres": "Drama", "mpaa": "G", "mpaa_source": "bom",
                       "pre1982_baseline_gross": float(gross), "baseline_is_rental": rental, "baseline_source": NOTE})
        credits.append({"title_id": tid, "person_id": people[n]["person_id"], "role": "director", "billing": None,
                        "billing_source": None})
    for i in range(FILMS):
        tid = f"sample_{i:03d}"
        year = 1982 + i * (LAST_SUNDAY.year - 1982 + 1) // FILMS
        opened = date(year, 1, 1) + timedelta(days=rng.randrange(0, 330 if year == LAST_SUNDAY.year else 360))
        opened += timedelta(days=(4 - opened.weekday()) % 7)  # a Friday
        title = f"Sample: {rng.choice(WORDS_A)} {rng.choice(WORDS_B)}" + (f" {rng.choice(['II', 'III', 'Returns'])}" if i % 9 == 4 else "")
        studio = rng.choice(STUDIOS)
        titles.append({"title_id": tid, "wikidata_qid": None, "title": title, "year": year, "release_date": opened,
                       "distributor": studio, "genres": rng.choice(GENRES), "mpaa": rng.choice(RATINGS),
                       "mpaa_source": "bom", "pre1982_baseline_gross": None, "baseline_is_rental": None, "baseline_source": None})
        directors = rng.sample(range(DIRECTORS), 2 if i % 11 == 0 else 1)
        for d in directors:
            credits.append({"title_id": tid, "person_id": people[d]["person_id"], "role": "director", "billing": None,
                            "billing_source": None})
        for billing, a in enumerate(rng.sample(range(ACTORS), 6), start=1):
            credits.append({"title_id": tid, "person_id": people[DIRECTORS + a]["person_id"], "role": "actor",
                            "billing": billing, "billing_source": "statement_order"})
        runs.append((tid, f"sample:{tid}", None, title, studio, opened, rng.randint(4, 30),
                     min(150e6, rng.lognormvariate(15.8, 1.0)), rng.uniform(0.55, 0.8)))
    for i in rng.sample(range(FILMS), RERELEASES):
        tid, _, _, title, studio, opened, *_ = runs[i]
        again = opened + timedelta(days=7 * rng.randint(260, 1500))
        if again <= LAST_SUNDAY - timedelta(days=60):
            runs.append((tid, f"sample:{tid}:re", "Sample re-release", f"{title} (Re-release)", studio, again,
                         rng.randint(3, 6), rng.uniform(1e6, 8e6), rng.uniform(0.5, 0.7)))

    snapshots = []
    for tid, rid, label, title, studio, opened, weeks, first, decay in runs:
        sunday = opened + timedelta(days=(6 - opened.weekday()) % 7)
        total, theaters = 0, rng.randint(800, 4000)
        weekends = 0
        for w in range(weeks):
            day = sunday + timedelta(days=7 * w)
            if day > LAST_SUNDAY:
                break
            gross = int(first * decay ** w)
            total += gross
            weekends += 1
            snapshots.append({"weekend_end": day, "release_id": rid, "title_id": tid, "rank": None,
                              "weekend_gross": gross, "theaters": max(50, int(theaters * decay ** (w / 2))),
                              "total_gross": total, "weeks": w + 1, "source": SOURCE, "capture_url": None,
                              "is_estimate": False})
        if weekends:
            releases.append({"release_id": rid, "title_id": tid, "label": label, "release_date": opened,
                             "source_key": rid, "source": SOURCE, "title": title, "distributor": studio,
                             "genres": None, "mpaa": None, "first_weekend": sunday,
                             "last_weekend": sunday + timedelta(days=7 * (weekends - 1)), "weekends": weekends,
                             "is_rerelease": label is not None, "rerelease_reason": "sample" if label else None,
                             "parent_release_id": f"sample:{tid}" if label else None, "group_source": "auto",
                             "bom_release_id": None, "distributor_charted": studio, "match_method": SOURCE})

    # Daily grosses for the runs from 2002 on of $1M or more: each weekend split Friday 38%, Saturday
    # 36%, Sunday 26% (so its days add up to it), and the four weekdays after it 9%, 7%, 6% and 6%.
    split = (0.38, 0.36, 0.26, 0.09, 0.07, 0.06, 0.06)
    by_release: dict[str, list[dict]] = {}
    for s in snapshots:
        by_release.setdefault(s["release_id"], []).append(s)
    days = []
    for rid, weekends in by_release.items():
        if weekends[0]["weekend_end"] < DAILY_FROM or weekends[-1]["total_gross"] < MIN_GROSS:
            continue
        to_date = 0
        for s in weekends:
            for k, share in enumerate(split):
                gross = int(s["weekend_gross"] * share)
                to_date += gross
                days.append({"release_id": rid, "day": s["weekend_end"] + timedelta(days=k - 2),
                             "day_num": (s["weeks"] - 1) * 7 + k + 1, "gross": gross, "theaters": s["theaters"],
                             "to_date": to_date, "rank": None, "is_estimate": False, "label": None,
                             "source": SOURCE, "capture_url": None})

    snaps = (pl.DataFrame(snapshots, schema=SNAPSHOT_SCHEMA)
             .with_columns(pl.col("weekend_gross").rank("ordinal", descending=True).over("weekend_end")
                           .cast(pl.Int32).alias("rank"),
                           pl.lit(None, pl.String).alias("theaters_capture_url"))
             .sort("weekend_end", "rank"))

    # title_cume: each charted weekend's gross priced at its month's CPI and its year's ticket price.
    cume_rows = []
    baselines = {t["title_id"]: t for t in titles if t["pre1982_baseline_gross"] is not None}
    for t in baselines.values():
        g = t["pre1982_baseline_gross"]
        cume_rows.append({"title_id": t["title_id"], "as_of": BASELINE_DAY, "nominal": g,
                          "cpi": g * 100 / cpi[date(1982, 1, 1)], "admissions": g / prices[1982], "baseline": True})
    for r in snaps.iter_rows(named=True):
        g, day = r["weekend_gross"], r["weekend_end"]
        cume_rows.append({"title_id": r["title_id"], "as_of": day, "nominal": g,
                          "cpi": g * 100 / cpi[day.replace(day=1)],
                          "admissions": g / prices[day.year], "baseline": r["title_id"] in baselines})
    cume = (pl.DataFrame(cume_rows)
            .group_by("title_id", "as_of").agg(pl.col("nominal").sum(), pl.col("cpi").sum(),
                                               pl.col("admissions").sum(), pl.col("baseline").first())
            .sort("title_id", "as_of")
            .select("title_id", "as_of",
                    pl.col("nominal").cum_sum().over("title_id").cast(pl.Int64).alias("cume_nominal"),
                    pl.col("cpi").cum_sum().over("title_id").alias("cume_cpi"),
                    pl.col("admissions").cum_sum().over("title_id").alias("cume_admissions"),
                    "baseline")
            .sort("as_of", "title_id"))
    # release_cume: the same, release by release (a sample film has no baseline or earlier money).
    by_release = (snaps.sort("release_id", "weekend_end")
                  .with_columns(cpi_g=pl.struct("weekend_gross", "weekend_end").map_elements(
                                    lambda x: x["weekend_gross"] * 100 / cpi[x["weekend_end"].replace(day=1)],
                                    return_dtype=pl.Float64),
                                adm_g=pl.struct("weekend_gross", "weekend_end").map_elements(
                                    lambda x: x["weekend_gross"] / prices[x["weekend_end"].year],
                                    return_dtype=pl.Float64))
                  .select("release_id", pl.col("weekend_end").alias("as_of"),
                          pl.col("weekend_gross").cum_sum().over("release_id").alias("cume_nominal"),
                          pl.col("cpi_g").cum_sum().over("release_id").alias("cume_cpi"),
                          pl.col("adm_g").cum_sum().over("release_id").alias("cume_admissions")))

    # Blank Check mode: made-up episodes of made-up series, every few films, main feed and Patreon.
    covered = []
    for n, i in enumerate(range(3, FILMS, FILMS // COVERED)):
        t = titles[2 + i]
        patreon = n % 4 == 3
        covered.append({"title_id": t["title_id"], "wiki_title": t["title"], "note": None, "year": t["year"],
                        "episode": f"SF{n + 1:03d}" if patreon else f"{n + 1:03d}", "episode_no": n + 1,
                        "feed": "patreon" if patreon else "main", "series": SERIES[2 if patreon else n % 2],
                        "page": t["title"], "rating": t["mpaa"], "runtime_minutes": 100, "match_method": "sample"})
    covered.append({**covered[1], "episode": "SF099", "episode_no": 99, "feed": "patreon", "series": SERIES[2]})
    # TMDB hints for every sample film: placeholder lines, some with a second and third tagline.
    info = [{"title_id": t["title_id"], "tmdb_id": None,
             "tagline": f"A sample tagline for {t['title'].removeprefix('Sample: ')}.",
             "other_taglines": [f"Another sample tagline, number {k}." for k in range(1, 1 + (n % 3))] if n % 4 == 0 else [],
             "overview": "A sample plot line that a real film would have here. A second sentence follows it.",
             "studios": f"{STUDIOS[n % len(STUDIOS)]}, Sample Studio Two", "genres": None, "fetched": None}
            for n, t in enumerate(titles) if t["title_id"].startswith("sample_") and n % 7 != 6]

    # Worldwide: every sample release from 1989 on is on its year's chart with a made-up international
    # gross on top (the old site's years rounded to $0.1 million), the five biggest films are on the
    # lifetime chart too, and one film on a yearly chart never opened here.
    dom = dict(snaps.group_by("release_id").agg(pl.col("total_gross").max()).iter_rows())
    world = []
    for r in releases:
        year = r["release_date"].year
        if year < 1989:
            continue
        d = dom[r["release_id"]]
        i = int(d * rng.uniform(0.3, 2.0))
        old = year <= 2018
        rnd = (lambda v: int(round(v, -5))) if old else (lambda v: v)
        world.append({"chart": "year", "chart_year": year, "title": r["title"], "studio": r["distributor"] if old else None,
                      "mojo_key": r["release_id"], "title_id": r["title_id"], "release_id": r["release_id"],
                      "worldwide": rnd(d + i), "domestic": rnd(d), "international": rnd(i), "is_rounded": old,
                      "captured": date(2019, 9, 15) if old else LAST_SUNDAY, "capture_url": None,
                      "match_method": "sample"})
    world.append({**world[-1], "title": "Sample: Overseas Only", "studio": None, "mojo_key": "sample_abroad",
                  "title_id": None, "release_id": None, "domestic": None, "match_method": "unmatched"})
    world[-1]["worldwide"] = world[-1]["international"] = 90_000_000
    sums: dict[str, list] = {}
    for w in world:
        if w["title_id"]:
            s = sums.setdefault(w["title_id"], [w, 0, 0])
            s[1] += w["worldwide"]
            s[2] += w["domestic"] or 0
    for w, total, d in sorted(sums.values(), key=lambda s: -s[1])[:5]:
        world.append({**w, "chart": "lifetime", "mojo_key": w["title_id"], "release_id": None, "studio": None,
                      "worldwide": int(total * 1.02), "domestic": d, "international": int(total * 1.02) - d,
                      "is_rounded": False, "captured": LAST_SUNDAY, "match_method": "imdb_id"})
    worldwide = (pl.DataFrame(world)
                 .with_columns(pl.col("worldwide").rank("ordinal", descending=True).over("chart", "chart_year")
                               .cast(pl.Int32).alias("rank"))
                 .select(list(WORLDWIDE_SCHEMA)).cast(WORLDWIDE_SCHEMA))

    # Overseas: the twelve biggest sample releases of 1995-2018 have a Foreign total split over six made-up
    # markets, and an overseas run of eight weekends from their opening (its own generator, so the
    # tables above don't change).
    irng = random.Random(SEED + 1)
    markets, abroad = [], []
    old_releases = [r for r in releases if 1995 <= r["release_date"].year <= 2018]
    for r in sorted(old_releases, key=lambda r: -dom[r["release_id"]])[:12]:
        rid, opened = r["release_id"], r["first_weekend"] - timedelta(days=2)
        shares = [irng.uniform(0.5, 2.0) for _ in range(6)]
        total = int(dom[rid] * irng.uniform(0.5, 1.5))
        parts = [int(total * x / sum(shares)) for x in shares]
        url = "https://web.archive.org/web/2019/sample.invalid/" + rid
        markets.append({"release_id": rid, "country_code": "00", "country": "Foreign total", "distributor": None,
                        "release_date": opened, "opening": int(total * 0.25), "total": sum(parts), "as_of": None,
                        "is_final": True, "page": "foreign_tab", "capture_url": url})
        for k, part in enumerate(parts):
            markets.append({"release_id": rid, "country_code": f"S{k}", "country": f"Sample Land {k + 1}",
                            "distributor": STUDIOS[k % len(STUDIOS)][:4], "release_date": opened + timedelta(days=7 * (k % 3)),
                            "opening": int(part * 0.3), "total": part, "as_of": None, "is_final": True,
                            "page": "foreign_tab", "capture_url": url})
        to_date, weights = 0, [0.5 ** k for k in range(8)]
        for k, w in enumerate(weights):
            gross = int(sum(parts) * w / sum(weights))
            to_date += gross
            abroad.append({"release_id": rid, "weekend_start": opened + timedelta(weeks=k),
                           "weekend_end": opened + timedelta(weeks=k, days=2), "week": k + 1, "rank": k + 1,
                           "weekend_gross": gross, "territories": 30 - 3 * k, "to_date": to_date, "capture_url": url})

    # The three biggest since 2020 have lifetime totals by market, as from a title page: the third with no
    # opening days, as for a film released more than once.
    for n, r in enumerate(sorted((r for r in releases if r["release_date"].year >= 2020),
                                 key=lambda r: -dom[r["release_id"]])[:3]):
        parts = [int(dom[r["release_id"]] * irng.uniform(0.05, 0.4)) for _ in range(6)]
        for k, part in enumerate([sum(parts), *parts]):
            dated = k > 0 and n < 2
            markets.append({"release_id": r["release_id"], "country_code": "00" if k == 0 else None,
                            "country": "Foreign total" if k == 0 else f"Sample Land {k}", "distributor": None,
                            "release_date": r["release_date"] if dated else None,
                            "opening": int(part * 0.3) if dated else None, "total": part,
                            "as_of": r["release_date"] + timedelta(days=200), "is_final": False, "page": "title_page",
                            "capture_url": "https://web.archive.org/web/2025/sample.invalid/" + r["release_id"]})

    # A made-up trade paper's all-time list of rentals: made-up old pictures, and two sample films.
    sample_ids = [t for t in titles if t["title_id"].startswith("sample_")][:2]
    trade = [{"publication": "Sample Weekly", "list_date": date(1981, 1, 7), "list_title": "All-Time Sample Grossers",
              "rank": k + 1, "title": f"Sample: Old Picture {k + 1}", "company": STUDIOS[k % len(STUDIOS)][:4],
              "year": 1940 + 3 * k, "amount_usd": 20_000_000 - 1_500_000 * k, "is_rental": True,
              "whole_list": True, "source": NOTE, "source_url": None, "notes": None, "title_id": None, "wikidata_qid": None,
              "match_method": "unmatched"} for k in range(10)]
    for row, t in zip(trade[3:5], sample_ids):
        row.update(title=t["title"], year=t["year"], title_id=t["title_id"], match_method="sample")
    for row in trade:
        row["film_key"] = row["title_id"] or row["title"].lower()

    # A made-up trade paper's weekly #1s for a few weeks of 1981: an old picture, then a sample film twice.
    picks = [None, "Sample: Old Picture 1", sample_ids[0] if sample_ids else None, sample_ids[0] if sample_ids else None]
    weeks = []
    for k, pick in enumerate(picks):
        t = pick if isinstance(pick, dict) else None
        title = t["title"] if t else pick
        weeks.append({"publication": "Sample Weekly", "issue_date": date(1981, 1, 7) + timedelta(weeks=k),
                      "chart_title": "Sample Survey", "title": title, "company": "Samp" if title else None,
                      "headline": "Sample No. 1" if title else None, "page": 3, "source": NOTE, "source_url": None,
                      "notes": None if title else "Sample: no #1 named.", "title_id": t["title_id"] if t else None,
                      "wikidata_qid": None, "match_method": ("sample" if t else "unmatched") if title else None,
                      "film_key": (t["title_id"] if t else title.lower()) if title else None})

    return {
        "blank_check": pl.DataFrame(covered, schema=BLANK_CHECK_SCHEMA),
        "worldwide": worldwide,
        "trade_lists": pl.DataFrame(trade, schema=TRADE_LISTS_SCHEMA),
        "weekly_ones": pl.DataFrame(weeks, schema=WEEKLY_ONES_SCHEMA),
        "film_info": pl.DataFrame(info, schema=FILM_INFO_SCHEMA),
        "snapshots": snaps,
        "daily": pl.DataFrame(days, schema=DAILY_SCHEMA).sort("release_id", "day"),
        "intl_markets": pl.DataFrame(markets, schema=INTL_MARKETS_SCHEMA),
        "intl_weekends": pl.DataFrame(abroad, schema=INTL_WEEKENDS_SCHEMA),
        "releases": pl.DataFrame(releases, schema=RELEASES_OUT_SCHEMA),
        "titles": pl.DataFrame(titles, schema=TITLE_SCHEMA),
        "people": pl.DataFrame(people, schema=PEOPLE_SCHEMA),
        "credits": pl.DataFrame(credits, schema=CREDITS_SCHEMA),
        # Production companies: one for every sample film, and a second for every fourth. The last
        # shares the first one's name and makes some later films (Wikidata has such namesakes).
        "companies": pl.DataFrame([{"company_id": f"sample_c{k}", "name": n} for k, n in enumerate(COMPANIES)]
                                  + [{"company_id": f"sample_c{len(COMPANIES)}", "name": COMPANIES[0]}],
                                  schema=COMPANIES_SCHEMA),
        "title_companies": pl.DataFrame(
            [{"title_id": f"sample_{i:03d}", "company_id": f"sample_c{k}"} for i in range(FILMS)
             for k in sorted({i % len(COMPANIES), *([(i * 3 + 1) % len(COMPANIES)] if i % 4 == 0 else [])})]
            + [{"title_id": f"sample_{i:03d}", "company_id": f"sample_c{len(COMPANIES)}"} for i in range(150, FILMS, 10)],
            schema=TITLE_COMPANIES_SCHEMA),
        "franchises": pl.DataFrame([{"franchise_id": f"sample_f{k}", "name": n, "also": None}
                                    for k, (n, _) in enumerate(FRANCHISES)], schema=FRANCHISES_SCHEMA),
        "title_franchises": pl.DataFrame([{"title_id": f"sample_{i:03d}", "franchise_id": f"sample_f{k}"}
                                          for k, (_, films) in enumerate(FRANCHISES) for i in films],
                                         schema=TITLE_FRANCHISES_SCHEMA),
        "cpi": pl.DataFrame([{"month": m, "cpi": v, "is_interpolated": False} for m, v in cpi.items()], schema=CPI_SCHEMA),
        "ticket_prices": pl.DataFrame([{"year": y, "avg_price": p, "source": NOTE, "is_interpolated": False}
                                       for y, p in prices.items()], schema=TICKET_SCHEMA),
        "title_cume": cume.select(list(CUME_SCHEMA)).cast(CUME_SCHEMA),
        "release_cume": by_release.cast(RELEASE_CUME_SCHEMA),
        # Every sample distributor is a studio of its own.
        "studios": studios.build(pl.DataFrame(releases, schema=RELEASES_OUT_SCHEMA), [])[0],
        # Each film's genres, split from its titles.genres as the build does.
        **dict(zip(("genres", "title_genres"), genres.build(pl.DataFrame(titles, schema=TITLE_SCHEMA))[:2])),
    }


def write(force: bool = False) -> list[dict]:
    """Writes the sample tables and a manifest marked sample into site/public/data."""
    out = paths.site_data()
    manifest = out / "manifest.json"
    if manifest.is_file() and not is_sample_data() and not force:
        raise SampleExistsError(f"{manifest} is real data; run with --force to replace it with sample data")
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, df in _tables(random.Random(SEED)).items():
        path = out / f"{name}.parquet"
        df.write_parquet(path)
        entries.append(_table_entry(path))
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": None,
        "sample": True,
        "tables": entries,
    }, indent=2) + "\n", encoding="utf-8")
    return entries


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        entries = write(force="--force" in args)
    except SampleExistsError as exc:
        print(f"sample-data: {exc}", file=sys.stderr)
        return 1
    for e in entries:
        print(f"sample-data: wrote {e['file']} ({e['rows']} rows)")
    print("sample-data: fictional films and made-up numbers, for local development only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
