# MVP Plan — Domestic Time Machine (1982 → present)

This is the build plan for Claude Code. Work through the milestones **in order**, and finish each one's acceptance criteria before moving on.
Read `CLAUDE.md`, `docs/DATA_SOURCES.md`, `DATA_NOTICE.md`, and `docs/DESIGN.md` first.

## MVP definition of done
A static site on GitHub Pages where a visitor can:
1. Search for any film released domestically since 1982, or a major pre-1982 film.
2. Pick any date (weekend granularity) and see the film's **all-time domestic rank** at that date in three measures: **Nominal $**, **CPI-adjusted $**, and **Estimated admissions**.
3. See a chart of that film's all-time rank over time.
4. View the **all-time top 100 as of any date**.
5. View a **director or actor page** with their career total and rank among peers as of any date.
6. View the actual **weekend chart** for any weekend since 1982.

All of it is served as static files, with data queried client-side through DuckDB-WASM.

---

## Architecture

```
etl/                      Python 3.12 uv project
  boffo_etl/
    fetch.py              cached, polite fetcher; offline unless BOFFO_FETCH=1 (CI); hard-blocks live BOM/IMDb hosts
    manual.py             schemas + citation rules for data/manual/*.csv
    sources/
      stat695.py          1982–2016 weekend snapshots (Purdue stat695data mojo.rda)
      bom_weekend.py      2017→present weekend charts from archives only (Wayback first, Common Crawl second)
      wikidata.py         films, IMDb IDs (P345), legacy Mojo IDs (P1237); CC0, via QLever
      credits.py          directors (P57), cast (P161) and voice actors (P725) of the matched films, in statement order
                          (Wikidata API), the people's names and IMDb IDs (QLever), and the billing order of each
                          film article's Starring list (Wikipedia API); runs after match.py
      cpi.py              CPI-U monthly, BLS series CUUR0000SA0 (public domain), from the BLS Public Data API v1
    match.py              release → title matching via Wikidata + overrides; builds titles.parquet
    cume.py               M5: each period's gross in CPI dollars and admissions; builds title_cume.parquet
    queries.py            M6: runs the site's SQL (site/src/queries) from Python, for tests
    sample.py             M7: `make sample-data`, fictional tables for local site work (marked sample)
    pull_data.py          M7: `make pull-data`, copies the live site's published tables (checksums verified)
    build.py              orchestrates; writes data/build/*.parquet and site/public/data/*.parquet
    checks.py             data-quality checks (also run in CI)
    fetch_status.py       M8: after a CI build, is anything left that another data pass could fetch?
  tests/                  pytest (offline; synthetic fixtures only)
data/
  manual/                 COMMITTED hand-curated CSVs; every row cites a real source (see below)
  raw/                    gitignored downloads; persisted between CI runs with actions/cache
  build/                  gitignored intermediate outputs
site/                     Vite + React + TypeScript + Tailwind v4 + DuckDB-WASM (Vitest tests in src/)
  src/queries/            SQL shared by the browser and pytest: the M6 ranking queries (leaderboard,
                          film_rank_timeline, person_totals, weekend_chart, cpi_factor) and M7's page
                          queries (film*, person, filmography, browse_films, search_index, search,
                          latest_date); engine.json pins DuckDB and its Parquet extension
  src/db/                 store.ts loads the engine and tables on demand; useQuery.ts runs a query
  src/pages/              Home, Films, Film, Leaderboard, People, Person, Weekend, Search, About, Checks
  scripts/                duckdb-extensions.mjs (self-hosted Parquet extension), spa-fallback.mjs
  public/data/            gitignored; final Parquet built in CI, shipped only in the Pages artifact
  public/duckdb-extensions/  gitignored; DuckDB's Parquet extension, downloaded at build time (pinned SHA-256)
scripts/check-no-data.sh  `make guard`: fails if data files are tracked by git
.github/workflows/        ci.yml (PRs) · deploy.yml (push to main: data passes → deploy) · build-data.yml (one pass)
DATA_NOTICE.md            source terms, not-affiliated disclaimer, takedown contact
```

**Why static and DuckDB-WASM:** total data is small (~150k snapshot rows, ~25k titles, ~100k credits). DuckDB's `ASOF JOIN` computes "latest cumulative total on or before date D" for every film in milliseconds, in the browser. There's no server and no hosting bill.

## Data pipeline and publishing

The repo is public, so it holds **code, docs, and cited manual CSVs only**. No scraped or derived data is ever committed.

| Stage | Where it runs | Where the output lives |
|---|---|---|
| Fetch (Wayback, Common Crawl, Wikidata, BLS, stat695data) | CI only: the build step of a data pass (`build-data.yml`, called by `deploy.yml`), the one step with `BOFFO_FETCH=1` | `data/raw/`, persisted with `actions/cache` (never in git) |
| Build Parquet | CI (`make etl`) | `site/public/data/` (gitignored) |
| Test + check | PRs (`ci.yml`) and the data pass that finishes the fetch | n/a |
| Publish | That pass uploads `site/dist` as the Pages artifact. Then the `deploy` job publishes it | GitHub Pages only |

- **Locally the ETL is offline.** A cache miss raises `FetchDisabledError`. Unit tests use small synthetic fixtures, never real scraped data.
- **Raw cache:** restored by prefix `raw-v1-`. It's saved under `raw-v1-<fingerprint of the file list>` only when new files were fetched, and saved even if the build fails so a long first fetch isn't lost. GitHub evicts caches unused for 7 days or past the repo's size limit; the weekly Monday run keeps the cache in use. After an eviction the next run re-fetches politely, which takes longer than one job may run, so `deploy.yml` chains up to three passes: a pass whose fetching isn't done (`boffo_etl.fetch_status`) saves the cache and the next one continues from it. Bump the prefix to `raw-v2-` to force a clean fetch, or rehearse one without touching the shared cache: run `deploy.yml` by hand with `cold_start`, which keeps its downloads under `raw-cold-<run id>-`.
- **PR CI has no data.** Tests that need built tables skip when they're absent. The data passes run them for real (from M1, set `BOFFO_REQUIRE_DATA=1` there so a missing table fails instead of skipping).
- **`make guard`** fails CI if `*.parquet`, `*.rda`, `data/raw/`, `data/build/`, or `site/public/data/` files are tracked.

---

## Data model (Parquet tables shipped to the site)

**`titles.parquet`**: one row per *film* (re-releases grouped)
`title_id` (IMDb tconst taken from Wikidata P345, or `bb_xxxx` if unmatched) · `wikidata_qid` (nullable) · `title` (the original release as charted; Wikidata's English label when only re-releases charted) · `year` · `release_date` (original domestic; the Wikidata US P577 date when Box Office Mojo gives none) · `distributor` · `genres` · `mpaa` (the original release's) · `pre1982_baseline_gross` (nullable) · `baseline_is_rental` · `baseline_source`

**`releases.parquet`**: one row per *release* (original, 1985 re-release, special edition…)
`release_id` (`legacy:<movie_id>` for stat695 and old-style 2017–2019 pages, `bom:<rl id>` for new-site releases) · `title_id` · `label` (e.g. "1997 Special Edition", or Box Office Mojo's own "2019 re-release"; null for an original) · `release_date` · `source_key` (legacy mojo id / BOM rl id) · `source` (`stat695` | `bom_weekend`) · `title` (as charted) · `distributor` · `genres` · `mpaa` · `first_weekend` · `last_weekend` · `weekends` (both counted over every source's snapshots) · `is_rerelease` · `rerelease_reason` (which detection rule fired: see `stat695.detect_rereleases`; `bom_label` for a Box Office Mojo re-release label) · `parent_release_id` · `group_source` (`auto` | `manual`) · `bom_release_id` (the new-site `rl` id; set on a stat695 release too when M2 stitched a carry-over film to it) · `match_method` (how M3 found the title: `override`, `manual_group`, `release_page`, `p1237`, `group`, `title_year`, `fuzzy`, `rerelease_title`, `rerelease_wikidata`, or `unmatched`; see `match.py`)
- Before M3, `title_id` is a provisional `bb_` id from the root release's legacy id (or `bb_rl…` for a new-site release), so detected re-releases already share one. New-site releases whose archived release pages link the same IMDb title share one too. M3 replaces it with the matched film's `tt` id; an unmatched release keeps it.

**`snapshots.parquet`**: one row per release per weekend it charted
`weekend_end` (date, Sunday; the chart's own end date, and `checks.py` flags any that aren't Sundays) · `release_id` · `title_id` · `rank` · `weekend_gross` · `theaters` · `total_gross` (cumulative for that release) · `weeks` (weekends in release, as charted) · `source` (`stat695` | `wayback` | `commoncrawl`) · `capture_url` (the archive capture the row came from; null for stat695) · `is_estimate`

**`title_cume.parquet`**: precomputed per title per weekend where it changed (this drives the time machine)
`title_id` · `as_of` (weekend_end) · `cume_nominal` · `cume_cpi` (in constant 1982–84 dollars, CPI-U's own reference period, index 100: dollars of month M are `cume_cpi × CPI(M) / 100`) · `cume_admissions` · `baseline` (the title's totals include a pre-1982 baseline)
- `cume_nominal` = baseline + sum over releases of the latest `total_gross` ≤ as_of.
- Built from period deltas: for each release, `delta = total_gross - previous total_gross`. Each delta is deflated by the CPI of its weekend month and divided by the average ticket price of its year. Then take cumulative sums.
- Add one row per title at its first appearance. Pre-1982 baseline titles get a row at `1982-01-01` carrying the baseline.
- A late run (M3) or a baseline title's 1982 carry-in counts, on its first weekend, only that weekend's gross plus whatever of its earlier total the title's other releases and baseline don't hold. That remainder is dated to the run's opening (or 1982-01-01) and priced there. See `cume.py`.
- A release with a final total (a cited row of `release_final_totals.csv`, or the figure `sources/finals.py` reads from Box Office Mojo's archived yearly charts and release pages; on the release as `final_gross`) above its last charted total adds the difference on the weekend after its last chart, priced at that month; the release's own running total (`release_cume`) counts it too.
- A baseline with a published lifetime admissions estimate (`admissions_estimates.csv`) takes its admissions from it: the estimate less what the title's charts count up to the estimate's date. Its CPI dollars use the CPI of the first year, from its release to 1981, whose average ticket price reaches the baseline's gross per admission. Other baselines are priced at their release year.

**`people.parquet`** `person_id` (Wikidata QID) · `imdb_id` (nconst from Wikidata P345, nullable) · `name` (Wikidata English label)
**`credits.parquet`** `title_id` · `person_id` · `role` (`director` | `actor`) · `billing` (int, 1 = top billed: actors named in the film's Wikipedia Starring list first, in its order, then those with a P1545 series-ordinal qualifier, in ordinal order, then the rest in Wikidata statement order; null for directors) · `billing_source` (`wikipedia` | `p1545` | `statement_order`, where that actor's place came from; null for directors)
**`cpi.parquet`** `month` (first of the month) · `cpi` (CPI-U, 1982–84 = 100) · `is_interpolated` (a month BLS published no index for, filled between its neighbours)  **`ticket_prices.parquet`** `year` · `avg_price` · `source` (the citation; "interpolated between Y1 and Y2", "estimated from Y by CPI-U", or "carried forward from Y" where there's no CPI yet, otherwise) · `is_interpolated` (true for every year that isn't a sourced figure)

Credits and titles come from **Wikidata (CC0)**, not the IMDb datasets. IMDb's non-commercial terms say the data "must not be altered/republished/resold/repurposed to create any kind of online/offline database of movie information", which a public site would do. IMDb IDs appear only as identifiers, read from Wikidata P345.

### Committed manual CSVs (`data/manual/`)
**Every row needs a real, citable source**: a publication with its date and page, or a stable URL (an archived copy is best). No made-up, rounded-to-feel-right, or hand-interpolated figures. `boffo_etl/manual.py` enforces exact headers, types, unique keys, a non-placeholder `source`, and an http(s) `source_url` when given. `make check` fails on violations. The files start with headers only, and rows are added as they're sourced.
- `ticket_prices.csv` (`year,avg_price_usd,source,source_url,notes`): annual US average ticket price, reported years only. Prefer Cinema United (formerly NATO) figures and published statistical compendia. Don't transcribe Box Office Mojo's table. Gap years are interpolated **at build time** and flagged `is_interpolated` in `ticket_prices.parquet`. They're never written into the CSV.
- `pre1982_baseline.csv` (`title,release_year,wikidata_qid,title_id,gross_usd,as_of,is_rental,source,source_url,notes`): the ~150 highest-grossing pre-1982 films, with domestic lifetime gross *as of Dec 31, 1981* (nominal) and an `is_rental` flag. Cite a dated publication (e.g. a specific Variety issue and page). Most period figures are **rentals**, so mark them so and never convert them silently. This is what keeps all-time lists as of 1984 correct (Star Wars, Jaws, The Exorcist, Gone with the Wind, etc.). Note that later re-release grosses (e.g. Star Wars 1982 re-release) come from snapshots and add on top of the baseline. Don't double count.
- `admissions_estimates.csv` (`title,title_id,admissions,as_of,source,source_url,notes`): a published estimate of a baseline film's lifetime domestic admissions as of a date (Box Office Mojo's chart of estimated tickets, archived). It prices the baseline of a film whose pre-1982 money came from decades of re-issues, which release-year pricing would get badly wrong (Gone with the Wind at 1939's CPI: $4.6B in 2026 dollars, over twice the $2.06B its tickets give; and no ticket price before 1948 to count its admissions). Copy the figure as published; the build does the subtraction.
- `id_overrides.csv` (`source_key,title_id,wikidata_qid,release_label,source,source_url,notes`): `source_key` → `title_id` for matches the matcher gets wrong or can't make. `source` is the evidence (e.g. the Wikidata item and the archived chart page).
- `title_groups.csv` (`source_key,title_id,release_label,source,source_url,notes`): explicit re-release groupings where automatic grouping fails.
- `release_final_totals.csv` (`source_key,title_id,title,final_gross_usd,source,source_url,notes`): a release's final domestic gross where the weekend charts stop before its run ended (Box Office Mojo's release summary, archived). `source_key` is the release's legacy or rl id and `title_id` the film it's matched to; a row that matches no release, or a release of another film, is a `make check` error. The build counts the difference on the weekend after the release's last chart.
- `snapshot_corrections.csv` (`release_id,weekend_end,title,charted_total_usd,total_gross_usd,source,source_url,notes`): a weekend chart row's total gross where the archived chart misprints it (The Salesman's 2017W15 total, $1,000,000 over its release page's). `charted_total_usd` is the total as the chart prints it: the build (`build.correct_snapshots`) puts `total_gross_usd` on the row only while the chart still prints that, and `make check` fails on a row that matches no chart row or a chart that now prints something else.
- `uncharted_open_dates.csv` (`source_key,title,open_date,source,source_url,notes`): the US opening day of a film on the old yearly charts that never reached a weekend chart, where the chart gives none (the AFI Catalog's entry, the New York Times review on opening day or Turner Classic Movies' film page, archived). `source_key` is the film's legacy id; the build dates its release by it and adds the citation to the release's `final_source`.
- `distributor_groups.csv` (`name,studio,source,source_url,notes`): distributor names (as `releases.distributor` has them) that count toward another studio's total on `/studios`: one company across its renames, the old charts' short forms, their "Distributor (Label)" releases, and Sony's Columbia names. `source` shows the name and the studio are the same company (a trade report of the rename, or Box Office Mojo crediting a film charted under the name to the studio). A studio isn't itself a grouped name. Names with no row, and names that differ only in capitals and punctuation, need none. See `boffo_etl/studios.py`.
- `trade_alltime_lists.csv` (`publication,list_date,list_title,rank,title,company,year,amount_usd,is_rental,whole_list,source,source_url,notes`): Phase 3. The trade papers' all-time lists as printed (Variety's January lists, 1949–1980), one row per film per list, with `is_rental` (they're almost all rentals) and `whole_list` (false when only the top of the list is typed in; the same on every row of a list). Each list must run from rank 1 with no gaps and no figure bigger than the one above it; a blank `amount_usd` needs a note saying what the list prints instead. A row typed in from below the typed-in top (the Disney classics, for their re-release history) has a blank `rank`, a figure no bigger than the top's last, and `whole_list` false. The build (`boffo_etl/trade_lists.py`) matches each row to a Wikidata film and publishes `trade_lists.parquet` for the site's `/lists` page, and for the leaderboard and film pages before 1982, which rank each film by its figure on the latest list (`rentals_leaderboard.sql`, `film_rental_steps.sql`, `film_rental_timeline.sql`). See `docs/DATA_SOURCES.md`.
- `trade_list_titles.csv` (`publication,title,year,same_as_title,same_as_year,source,source_url,notes`): a title as an all-time list prints it (a misprint, a short form, a wrong year) that is the same film as a title other lists print, both exactly as printed in `trade_alltime_lists.csv` (the build fails if a list prints neither). The build counts the rows printed both ways as one film, so it isn't ranked twice before 1982. `source` is a list that prints the film the other way, and `notes` say what each list prints. A row points straight at the way the film is printed, never at another linked title.

---

## Milestones

### M0 — Scaffold (½ day)
- `uv` project for `etl/` (deps: polars, duckdb, pyreadr, httpx, rapidfuzz, pyarrow, pytest).
- `boffo_etl/fetch.py`: cache-first, offline unless `BOFFO_FETCH=1`, per-host ≥5 s spacing, project User-Agent, retries. It hard-blocks boxofficemojo.com / imdb.com / imdbws.com / the-numbers.com on every redirect hop and allowlists archive, Wikidata, BLS, and GitHub hosts.
- `boffo_etl/manual.py` + `checks.py`: manual CSV schemas and citation rules; empty (header-only) manual CSVs.
- `site/`: Vite + React + TS + Tailwind v4 + `@duckdb/duckdb-wasm` + uPlot + react-router + Vitest.
- `.gitignore`, `Makefile` with `setup`, `etl`, `check`, `test`, `site-dev`, `site-build`, `guard`.
- GitHub Actions: `ci.yml` (PRs: guard, pytest, vitest, `checks.py`, site build) and `deploy.yml` (push to `main`, and weekly on Monday: `data-build` job with the raw-download cache, then a `deploy` job to Pages).
- `DATA_NOTICE.md`, with a takedown issue template.
- **Accept:** `make test` passes (with placeholder tests); the site dev server shows a "Hello 1999" page in the theme from DESIGN.md; the workflows are valid and `make guard` passes.

### M1 — Ingest 1982–2016 (stat695data)
- Fetch `mojo.rda` from `https://github.com/schloerke/stat695data` (MIT, Purdue STAT 695) via `fetch.py` in CI. It's cached in `data/raw/` and never committed. Pin the commit SHA in the URL so the input is reproducible. (Pinned to `7a8d5bb`; the build also checks the file's git blob id.)
- Unit-test the parser against a tiny **synthetic** `.rda`/DataFrame fixture built in the test, not a slice of the real file.
- Read with `pyreadr`. Columns include: year, week, rank_this_week, title, studio, weekend_gross, theater_count, total_gross, week_num, movie_id (legacy Mojo id like `ongoldenpond`), start_date, end_date, release_date, genres, mpaa. 116,663 rows, 13,499 movie_ids; years 1982–2016 (verify; coverage may extend into early 2017).
- Normalize to the `snapshots` schema (weekend_end = `end_date`). Each legacy `movie_id` becomes one `release`.
- Detect re-releases: legacy ids or titles containing "re-release", "(Special Edition)", "(3D)", "(IMAX)" style suffixes, or a `release_date` far later than an earlier same-title release.
  - *Learned from the real data (Nov 2026):* Box Office Mojo reuses titles for remakes and unrelated films, and its legacy ids follow the title. A same-title match on its own was wrong in all 79 cases, and a late first chart meant late tracking, not a re-release. So only title wording and 3D/IMAX suffixes mark a re-release, and it links to an earlier release only when the distributor matches or that release is itself a re-issue. See `stat695.detect_rereleases`; fix the rest in `title_groups.csv` or through M3.
- **Accept:** snapshot count matches the source. No weekend has duplicate ranks. `total_gross` is non-decreasing per release (log and flag violations rather than fixing them silently).

### M2 — Ingest 2017 → present
- Implement `bom_weekend.py` with two **archive** backends behind one interface. There is no live backend: boxofficemojo.com is never fetched directly, and `fetch.py` blocks it.
  1. **Wayback** (default): one CDX query (prefix `boxofficemojo.com/weekend/`, `statuscode:200`) lists every capture of `/weekend/{YYYY}W{WW}/`. For each weekend, fetch the capture *closest after* the weekend's Monday + 7 days (actuals, not Sunday estimates). For 2017 to Oct 2019, also accept old-style chart URLs captured at the time.
  2. **Common Crawl** (fallback for weekends Wayback lacks): look up the same URLs in the CC index (`index.commoncrawl.org`) and read the single WARC record by byte range from `data.commoncrawl.org`.
- Politeness: `fetch.py` spaces requests ≥5 s per host (12/min), which stays under the Wayback Machine's unofficial ~15/min limit. Back off on 429/503. The first full run takes about an hour; after that, runs hit the cache.
- Record `source` (`wayback` | `commoncrawl`) and `capture_url` on every snapshot row so each number traces back to an archived page.
- Parse the weekend table: rank, release name, BOM release id (`rl…`), weekend gross, theaters, total gross, weeks, distributor. Archived release pages link to IMDb `tt` ids, so collect them from the same archives (cached) for matching.
- Stitch at the 2016/2017 boundary. Legacy `movie_id` and new `rl` ids are different keys, so carry-over films must be linked through matching (M3).
- Parser tests use hand-written **synthetic** HTML that mimics the table structure, not saved copies of real pages.
- **Accept:** every weekend from 1982W01 through the latest completed weekend exists, or is listed in the `checks.py` gap report as having no capture in either archive. Carry-over films (e.g. late-2016 releases) have continuous `total_gross`.
- *Learned from the archives (Nov 2026):*
  - Box Office Mojo numbers weekends by Friday: `2020W01` is the weekend of the year's first Friday (Jan 3–5, 2020), and years with 53 Fridays have a `W53`. Holiday weekends are charted Friday–Sunday on the new site.
  - The Wayback CDX server refuses prefix and wildcard queries on this site (HTTP 503), so M2 asks one exact URL per weekend, in time windows. Windows that have ended are cached for good. The open window is asked again daily for weekends under 60 days old, and monthly otherwise, so a page archived later still turns up. New-style pages for 2017–2019 weekends exist (the redesigned site serves every year), but they were captured from November 2019 on.
  - The Common Crawl index often times out (HTTP 504). A weekend that Wayback lacks and the index couldn't be read for is `unchecked`, not a gap.
  - Stitching doesn't wait for M3. The last four stat695 weekends are read again as new-style pages, and their rows are matched to the stat695 rows of the same weekend by equal weekend or total gross (with the title as a tiebreak). A film that was already in release when it first charted after the boundary, and that missed those weekends, links to a same-titled stat695 release when its totals carry on (`continuity`). `bom_weekend_links.parquet` records every link.
  - Release pages are read in priority order (stitched carry-overs, then by gross, down to $1M), at most `BOFFO_RELEASE_PAGES` new lookups per run, so a run stays inside the job timeout. Later runs continue from the cache. Smaller releases are left to M3's title matching.
  - The Wayback Machine answered at about 13 s per request on the first full run (1,225 requests in 270 minutes), so it took two runs: the first stopped at its time limit with 36 weekends pending, and the re-run finished from the cache.
  - A release page's synopsis can link to another film before the page's own title links (Avengers: Endgame's links to Infinity War, and Jurassic World: Rebirth's links to Dominion). The release's `tt` id comes from its "Title Summary" link, never from a link in running text. `checks.py` warns when a title groups more than one first release.
  - Box Office Mojo's own charts sometimes have a total that goes down (Death of a Unicorn's third weekend lists its weekend gross as the total). Those are archived as charted, and `checks.py` flags them.

### M3 — Identity matching (releases → Wikidata film → IMDb ID)
- `sources/wikidata.py` (CC0): use SPARQL (WDQS or QLever) to list film items that have an IMDb ID (P345) and/or a legacy Box Office Mojo film ID (P1237). Then fetch their English labels, aliases, P577 publication dates, P136 genres, and P2047 durations in batches of 50 with `wbgetentities`. All of it is cached, and the requests carry the project User-Agent per Wikimedia policy.
- `title_id` = the item's P345 `tt` id (identifier only; no IMDb dataset is used). Items without P345 get a `bb_` id.
- For new-site releases, map the archived release page's `tt` id to the Wikidata item via P345.
- For legacy releases, **first** match directly where Wikidata's P1237 equals the legacy `movie_id`. Otherwise fuzzy-match the normalized title (`rapidfuzz`) against labels and aliases, with publication year (prefer the US P577 date) within ±1 of the release year and duration/genre as tiebreakers. Strip re-release suffixes before matching.
- Write `data/build/match_report.csv` (score, candidates) and apply `data/manual/id_overrides.csv`.
- Fixing a wrong or missing Wikidata statement upstream (with a reference) beats a local override. Use an override only when that isn't possible.
- **Accept:** ≥ 97% of total nominal gross is matched to a tconst, and 100% of the top 1,000 grossing releases. Unmatched releases keep a `bb_` id and still appear on the site.
- *Learned from Wikidata (Nov 2026):*
  - The Wikidata Query Service timed out (60 s) on one year of films with labels and dates. QLever (`qlever.dev`, University of Freiburg) answers the same query in about 9 s, so M3 queries QLever only, and gets labels, aliases (`en`, then `mul`), P345, P1237, sitelinks and every non-deprecated P577 date (with precision and P291 place) in the same query. No `wbgetentities` calls are needed for M3. QLever stops queries at 30 s, and a page with OPTIONAL dates hit that, so film pages join the dates and the P1237 list uses a lighter query.
  - One snapshot a month: 120 queries (the P1237 list, films of 1890–1909, then one page per year to next year), each tagged `# BoxOfficeBozo Wikidata snapshot YYYY-MM`. A new month is new URLs, so upstream fixes and new films flow in monthly. If the month's snapshot can't be fetched, the newest complete cached one (up to a year old) is used and `checks.py` warns. Once a month's is complete, every cached answer it didn't use (older months, or this month's from an earlier version of the queries) is deleted from the raw cache.
  - 14,341 items carry P1237 (Nov 2026), in the same lower-case form stat695data uses (`titanic`, `et`, `starwars7`). 738 of the 743 legacy ids among the top 1,000 releases are on one. Box Office Mojo's legacy ids don't always mean what they look like: `starwars` is Episode I, and Episode IV is `starwars4`.
  - Title matching runs per M1/M2 group, on the group's original release, biggest first. A film already matched to another group's original release is skipped, so one film isn't claimed by two first runs. Ties within 2 points (date proximity and sitelinks included) stay unmatched and are listed in `match_report.json`.
  - Labels are collected, never sampled. Many items now carry only a `mul` label, and for some of those QLever also returns the bare item id as the English label (Q22000542, *Ready Player One*). Bare ids are dropped.
  - First real run (20 Nov 2026): 98.69% of gross matched, but 8 of the top 1,000 releases didn't. *Ready Player One* had the bare-id label. The other seven were old films on the 2024-12-29 chart (*Shrek 2*, *Jaws*, *Casper*...). They are listed under their original `rl` ids with lifetime totals, and the weeks-in-release counter runs from the first opening (2,585 weeks for *Jaws*). A release first charted over a year after the opening that counter implies is a *late run*. It's matched on that opening, and joins its first run like a re-release when that film is already claimed. 46 releases are late runs, including long IMAX runs in stat695. Their totals can include the earlier runs, so when totals are combined per title (M5's `title_cume`), a late run's total must not be added to its first run's. `checks.py` lists them. Twenty of them line up exactly with a stat695 release (same title, same opening weekend, the total carries on) and could be stitched to it in M2 instead.
  - A re-release's own legacy id can sit on a *version* item with no IMDb id (Q10382726, "Titanic 3D", has P1237 `titanic3d`). That item is used only if the re-release can't be matched to its film through its group or its title.
  - Second run (21 Nov 2026): 99.37% of gross matched and all of the top 1,000, but checking it turned up three kinds of wrong or missed match.
    - *Jaws*'s 2020 and 2022 re-releases went to *Jaws 3-D* (1983). Stripping format wording from "Jaws 3-D" gave "Jaws", and the 1975 film's late run counted from 2024, so *Jaws 3-D* was the only earlier "Jaws". Re-releases now look for an earlier release of their own exact title first, then without 3D/IMAX wording, and a late run counts from its opening.
    - *Back to the Future*'s late run ($212M) went to "Backside to the Future" (Q139766422, 1986), a fuzzy match at exactly 90. The 1985 film was claimed by its first run, so it was skipped. Now a late run whose best film already has a release waits and joins that release, and late runs are matched after original releases.
    - The late runs of *Dune*, *The Thing* and *Pride & Prejudice* stayed unmatched because each title has two earlier films. A late run now joins the release of its title that opened within a year of its own opening.

### M4 — Credits and people (Wikidata)
- Directors from P57 and cast from P161 on the matched film items. `wbgetentities` returns claims in statement order. Billing = the order of the film's Wikipedia Starring list for the actors it names, then the P1545 (series ordinal) qualifier when present, else statement order. Store `billing_source` so the UI and checks can tell them apart.
- People: `person_id` = QID, `name` = English label, `imdb_id` = the person's P345 `nm` id when present.
- Actor rollup rule (configurable; default **top 4 billed**; since Dec 2026, everyone in the film's Wikipedia Starring list, see the decisions table). Directors: all credited directors.
- `checks.py` reports the share of titles with ≥1 director and ≥4 cast, and warns on top-1,000 titles with no director.
- **Accept:** spot checks pass. Spielberg's titles include Jaws, E.T. and Jurassic Park. Tom Hanks has Toy Story and Forrest Gump, within his top 4 billed.
- *Learned from Wikidata (Nov 2026):*
  - Animated films list their cast as voice actors (P725), not cast members (P161): Toy Story, Frozen and Toy Story 3 have no P161 at all, and Shrek 2's only one has no value. A film's cast is its longer list of the two, then anyone only in the other. Tom Hanks is Toy Story's first P725 statement.
  - Statement order isn't in RDF, so QLever can't give it. `wbgetentities` (www.wikidata.org, 50 items a request) does, but it returns every claim of every film: 11 MB for the 50 biggest films, about 1.4 GB for all 16,180 matched ones. `fetch.py` can now *reduce* an answer before caching it, and only the P57, P161 and P725 statements (value, rank, P1545) are kept: 0.5% of the size. The meta file records the original's size and hash.
  - Names and IMDb person ids come from QLever, 200 films a query (about 8 s and a 4 kB URL for the 200 biggest). Statements use `p:`/`ps:`, not `wdt:`, so a film whose cast has one preferred statement still returns everyone.
  - Requests carry the month (`requestid` for the API, a `# BoxOfficeBozo Wikidata credits YYYY-MM` comment for QLever), so credits refresh monthly, like the M3 snapshot: 324 API requests and 81 queries, about 40 minutes. Films go biggest first, under a 45-minute budget (60 since Dec 2026; `BOFFO_CREDITS_MINUTES`) that also stops 300 minutes into the build (`BOFFO_BUILD_MINUTES`, the job times out at 330). A film not fetched yet this month keeps its newest older answer, and older months are deleted once the current one is complete. New films during a month get requests of their own, so cached ones stay valid.
  - P1545 ordinals are on 641 of 2,694 actor credits (24%) in a sample of 105 films (the 50 biggest, 50 at random, and the accept films), mostly recent studio films, and can disagree with statement order (The Force Awakens: Ford, Hamill, Fisher). Without them, statement order usually follows billing (Titanic, Avatar, Forrest Gump) but not always: Frozen's voice cast and Jurassic Park's cast were entered roughly alphabetically. Fixing the order upstream (adding P1545) is the remedy. `billing_source` says which applied, so M6's top-4 rule and the UI can tell.
- *Learned (Dec 2026), billing from Wikipedia:*
  - Statement order is often far from billing: Psycho's lists Anthony Perkins, Janet Leigh and Vera Miles 12th to 14th, so the film page's Starring line and the top-4 rule left them out. In the 60 biggest films, about 8 top 4s missed a star (The Hunger Games and Catching Fire without Jennifer Lawrence, Dead Man's Chest without Johnny Depp, Jurassic Park without Laura Dern, Frozen led by Paul Briggs).
  - Archived Box Office Mojo film pages list "Actors", but not in billing order (The Force Awakens: John Boyega first, Harrison Ford 8th), so they can't fix it.
  - Each film article's `{{Infobox film}}` Starring field lists the stars in billing order (Wikipedia's film style guide asks for the poster's order). In a sample of 67 big films, all had one, 537 of its 567 names matched one of the film's first 30 Wikidata cast members by name, and 31 of the 67 top 4s changed, each toward the poster billing (Top Gun: Maverick gains Miles Teller and Jon Hamm; The Last Jedi starts with Mark Hamill and Carrie Fisher).
  - So `credits.py` now asks `wbgetentities` for each film's `enwiki` sitelink too, reads the articles' lead sections from the Wikipedia API (50 a request, about 340 a month, right after each batch's claims) and caches only the Starring field. Names match the cast by their letters and digits, without accents or case (`name_key`), by the shown name or the linked article's title ("Beyoncé Knowles-Carter" links to "Beyoncé"); a name matching no cast member is reported and left out. The credits budget is 60 minutes now. Claims cached before the change are *legacy*: they stand in until the month's new ones are fetched, then go.

### M5 — Inflation and admissions
- CPI-U monthly from BLS (series `CUUR0000SA0`, U.S. city average, not seasonally adjusted, 1913 onward; public domain, cite BLS), fetched in CI into `cpi.parquet`. Use the BLS Public Data API (v1 needs no key but allows 10 years per query and 25 queries per day, so about 12 calls cover 1913 onward) or the `download.bls.gov` flat file. Don't use FRED: its terms bar scraping and caching its content.
- `ticket_prices.csv` (sourced years only) into `ticket_prices.parquet`. Linearly interpolate gap years at build time and set `is_interpolated=true` with `source` naming the two bracketing rows.
- Build `title_cume` with three measures (see the data model). Store `cume_cpi` in constant base-month dollars. The site rescales to "dollars of the selected date" or "today's dollars" with a toggle.
- Baseline films: CPI and admissions from their release year (approximation; flag `baseline=true`).
- **Accept:** unit tests cover delta deflation on a hand-computed 3-weekend example. Admissions for a known film are within ±5% of a published estimate (document which one).
- *Learned (Nov 2026):*
  - BLS's v1 API answers a year range only to a POST (a GET returns the last three years), so `fetch.py` can POST now: the body is part of the cache key, and a `#fragment` on the URL tags the key without being sent. The series is asked in ten-year windows from 1913 (12 requests the first time). A window is final once December's index is surely out (two years old, or one year old and past February) and is cached for good; the current window is asked again each ISO week, and older answers to it are deleted. If a week's request fails, the newest cached answer is used and `checks.py` warns.
  - BLS has no index for October 2025 ("Data unavailable due to the 2025 lapse in appropriations"; its answer gives "-"), which left 632 `title_cume` rows without CPI dollars on the first deploy. A month without an index is now interpolated between the months around it (324.461 between September's 324.800 and November's 324.122) and flagged `is_interpolated` in `cpi.parquet`, and `checks.py` warns.
  - `cume_cpi` is kept in CPI-U's own reference-period dollars (1982–84 = 100) rather than a chosen base month, so it doesn't change when a new month is published. Weekends after the latest published month use the latest index (`checks.py` counts them).
  - Ticket prices: NATO's table (archived Jan 2021) gives 1974–2019 and seven earlier years; the Cinema Foundation gives $10.53 for 2022 and says there were no figures for 2020–21. Nothing later is published as an annual average yet, so 2023 on carries 2022 forward, which overstates admissions for those years a little if prices kept rising. 12.9% of charted gross is priced at an interpolated or carried-forward price.
  - The 46 late runs repeat $1.90B that the titles' other releases already hold; counting them in full would have nearly doubled Shrek 2, Shrek, The Grinch and Kung Fu Panda. They add $452M of earlier money no other release holds, mostly films older than 1982 with no baseline yet (Jaws $254M from 1975, The Muppet Movie $65M from 1979) and long IMAX runs first charted a year or more in. Pre-1982 baselines will cover the old ones.
  - Seven releases charted with weekend grosses but never a total (Venom and Personal Best in 1982, say). They add nothing, and `checks.py` lists them.
  - Accept: Box Office Mojo's inflation-adjusted chart, archived 14 Jun 2018, adjusts to a $9.16 ticket. Its admissions (adjusted gross ÷ $9.16) against ours as of 2018-06-10: Titanic 135.55M vs 135.83M (+0.2%), Avatar 97.31M vs 97.79M (+0.5%), The Force Awakens 108.12M vs 109.91M (+1.7%). E.T. comes out 5.6% low because the 1982–83 weekly charts stop before its run ended ($419.5M of $435.1M), so it isn't used. `test_data_m5.py` checks these in every deploy.

### M6 — Ranking engine (shared SQL)
- Put the queries in `site/src/queries/*.sql` and run the identical SQL in Python tests against the same Parquet.
- Pin Python `duckdb` to the same engine version that `@duckdb/duckdb-wasm` bundles, and add a test that compares `SELECT version()` (pinned in `site/package.json`). In M0 they differ: wasm 1.33.1-dev57 bundles a 1.4/1.5-era engine, while Python resolved duckdb 2.0.
  - `leaderboard(as_of, measure, limit, offset, filters)`: each title's latest `title_cume` row ≤ as_of, rank with `RANK()`.
  - `film_rank_timeline(title_id, measure)`: the film's rank at every weekend since release. Precompute per title at build time if it's too slow client-side, stored as `rank_timeline/{title_id}.parquet` or one partitioned file.
  - `person_totals(as_of, role, measure)` and `person_rank`.
  - `weekend_chart(weekend_end)`.
- Golden tests need built data, so they skip in PR CI and run in the `data-build` job before every deploy.
- **Golden tests** (verify each against a cited source before locking in, and fix the data if one fails):
  - Domestic nominal #1 all-time switches from Star Wars to E.T. during E.T.'s 1982–83 run.
  - Titanic becomes #1 domestic nominal in spring 1998.
  - Avatar passes Titanic domestic nominal in early 2010.
  - Star Wars: The Force Awakens becomes #1 domestic nominal in January 2016.
  - On the admissions measure, Gone with the Wind stays #1 throughout (requires the baseline).
- **Accept:** golden tests pass. The leaderboard for any date returns in < 300 ms in the browser on a mid-range laptop.
- *Learned (Nov 2026):*
  - The pinned `@duckdb/duckdb-wasm` 1.33.1-dev57.0 (npm's `latest`) bundles engine v1.5.4, so Python `duckdb` is pinned to 1.5.4. `site/src/queries/engine.json` records the pair; `queries.test.ts` checks the wasm's `SELECT version()` and `test_queries.py` checks Python's. Both suites run every query on one synthetic fixture (`site/src/queries/testdata/fixture.sql`) with the same expected values.
  - Parameters are positional (`$1`, `$2`...), the one style both clients bind; each file's header lists them, `index.ts` and `queries.py` keep the order. Dates go in as `'YYYY-MM-DD'` and are cast in SQL.
  - "Latest row on or before the date" is an `arg_max_null` aggregate, not an ASOF JOIN: the same rows, about five times faster in DuckDB-WASM (15–20 ms against 95 ms for 18.5k titles), and `arg_max_null` keeps a NULL latest value NULL where plain `arg_max` would fall back to an older one.
  - `film_rank_timeline` runs in SQL, no precompute needed: every title's cume is a run of constant segments, each overlap of another title's higher segment with one of the film's adds +1/−1 rank events, and a running sum gives the rank on each change date. 200–380 ms per film in the browser, about 80 ms in Python, at most about 1,000 steps (a film ranked about 18,000th).
  - Timing in the in-app browser (Chromium, this PC, live data loaded into memory): the leaderboard took 13–205 ms over 21 date/measure pairs, median 45 ms; the slowest was the first call after loading. Career totals 96–191 ms, a weekend chart 38 ms. Loading DuckDB-WASM took 2.4 s and the seven tables 1.3 s. DuckDB-WASM runs single-threaded, but this desktop CPU is probably faster than a mid-range laptop's.
  - Golden tests (`test_data_m6.py`, each citing its source): with Star Wars' baseline ($307,263,857, its 1977 release row in Box Office Mojo's release summary, covering every run before the 1982 re-issue), E.T. passes it on the weekend of 16 Jan 1983, before Lucas's Variety ad of 19 Jan 1983; Titanic leads from 15 Mar 1998 (it passed Star Wars on Saturday 14 Mar), Avatar from 7 Feb 2010 (2 Feb), The Force Awakens from 10 Jan 2016 (6 Jan). Gone with the Wind leads on admissions at every date from 1982.
  - Box Office Mojo's estimated tickets (22 Dec 2018) give Gone with the Wind 202,044,600 and Star Wars 178,119,600. Our charts count 35.4M of Star Wars' (its 1982 re-issue and 1997 Special Edition), leaving 142.7M before 1982 ($2.15 a ticket, priced at 1977's CPI). Gone with the Wind's $189.5M before 1982 comes to $0.94 a ticket, which prices it at 1964's CPI: about $2.06B in October 2026 dollars, where 1939 prices would have given $4.6B.
  - Still open in Nov 2026: only those two baselines were sourced, of the ~150 the plan wants, so leaderboards before the late 1980s missed most older films (Jaws and The Muppet Movie appear through their late runs). Many re-issues of pre-1982 films were unmatched: charted titles like "Snow White and the Seven Dwarfs (Re-issue) (1987)" have a year tag after the re-issue wording, so neither M1's re-release rule nor M3's title matching strips it (Gone with the Wind's 1998 re-issue too). And a late run that became its title's only release gives the title its chart year (Jaws shows 2024).
- *Learned (Dec 2026), pre-1982 totals:*
  - 147 baselines now, all from archived Box Office Mojo pages: release summaries, or the film's summary page when it lists no re-release. The films: the pre-1982 ones on Mojo's all-time domestic chart down to about $37M and on its top 300 in estimated tickets. The chart's archived pages date from 2016 to 2019, so a film near a page edge could fall between two pages (Airport, Moonraker and The China Syndrome did); sweeping several captures of each page closed the gaps. `docs/DATA_SOURCES.md` lists what was left out and why. Every baseline film on the estimated-tickets chart (22 Dec 2018) has its estimate, 85 in all, so the 1985 list in tickets reads Gone with the Wind, Star Wars, The Sound of Music, The Ten Commandments, Jaws.
  - 24 `title_groups.csv` rows join re-issues to their films, each citing the release summary that links the re-issue's page id (Snow White's three, Gone with the Wind's 1998, Bambi's, Pinocchio's and so on), and mark Apocalypse Now Redux as a re-release so the film is dated 1979, not 2001.
  - Before writing the rows, a rehearsal rebuilt `title_cume` from the published tables plus the new CSVs and ran the data tests on it: no film ends above the lifetime its cited page gives (nothing counted twice), and the golden tests hold.
  - A run that first charts over a year after its release date, with no weeks counter, is now a late run too (`cume.late_runs`; matching still goes by the weeks counter alone). Psycho's and Rear Window's 2024 runs start at their 1960 and 1954 totals: their money had been dated 2024 and priced at 2024 prices (Psycho: 3.1M tickets), and now baselines cover it (42.7M). Four small films that first charted over a year after release (Flying Monsters' $5.0M the biggest) have that earlier money dated to their release; no total changed.
  - Still open: The Aristocats' 1987 re-issue and some 30 smaller re-issues still stand alone.

### M7 — Site (per DESIGN.md)
- Pages: Home, Film, Leaderboard, Person, Weekend Chart, About/Data Notes.
- URL state for everything (`/film/tt0120338?date=1998-04-05&m=admissions`) so views are shareable.
- Search: client-side over titles and people (a small prebuilt index JSON, or DuckDB `ILIKE`), keyboard-first.
- Loading: lazy-load DuckDB-WASM and Parquet. Show a 90s-style "Loading… please wait" box with a progress bar.
- Accessibility: WCAG AA contrast, real tables with `<th scope>`, focus styles, `prefers-reduced-motion`.
- Local development data: the ETL can't fetch locally, so add `make sample-data`. It writes a small synthetic dataset (obviously fictional titles, never deployed) into `site/public/data/`. Optionally add `make pull-data` to copy the Parquet already published on the deployed site.
- **Accept:** Lighthouse scores ≥ 90 for Performance and Accessibility. All six key screens work on mobile and desktop.
- *Learned (Nov 2026):*
  - Routes: `/` · `/films?letter=T` · `/film/<title_id>` · `/leaderboard` · `/people?role=actor` · `/person/<qid>` · `/weekend` · `/search?q=` · `/about`. Ranking pages share `?date=YYYY-MM-DD` (absent: the latest weekend; the form snaps to the Sunday before), `&m=cpi|admissions` (absent: nominal) and `&cpi=then` (CPI dollars of the chosen date; absent: today's, the latest CPI month). The leaderboard adds `&from=&to=` (release years), `&page=` and `&hl=<title_id>`.
  - Each page renders its heading and intro paragraph straight away; `src/db/store.ts` loads the engine and only the tables a query lists (`Query.tables` in `src/queries/index.ts`), shows the "Loading… please wait" progress box meanwhile, and keeps them in memory for the next page. Downloads start only after the first contentful paint: started earlier, Lighthouse's simulated LCP counted the 8 MB engine and the tables against the welcome text (LCP 31 s, Performance 74). Started after, Performance is 99.
  - DuckDB-WASM loads `read_parquet` as an extension at runtime, and by default from extensions.duckdb.org, so every visitor's browser called a third party (M6's timings included it). The site now serves the official builds itself: `scripts/duckdb-extensions.mjs` downloads them at build time and checks the SHA-256s pinned in `engine.json`, and `src/db/duckdb.ts` sets `custom_extension_repository` to the site.
  - New shared SQL for the pages: `film`, `film_credits`, `film_releases`, `film_weekends`, `person`, `filmography`, `browse_films`, `latest_date`, `search_index` and `search`. `leaderboard` takes a `compare_to` date for "rank change vs 1 year earlier", and `weekend_chart` gives last week's gross and the charts either side. Both suites test them on the fixture, and the page tests (`App.test.tsx`) render the real pages on it through DuckDB-WASM's Node build.
  - Search normalises names (case, accents, punctuation) into a `search_index` table built once in the browser: doing it on every keystroke took about 150 ms in Python duckdb, against about 30 ms with the index.
  - About 18% of stat695 rows have no theater count (Titanic's first run among them), and none it has is 1,000 or more: the R parse lost every count with a comma. The tables show a dash where nothing fills it.
  - *Theater counts, Dec 2026:* `sources/theaters.py` fills them from the old site's weekend charts (`/weekend/chart/?yr=YYYY&wknd=NN&p=.htm`; stat695's `year`/`week` are those parameters) archived in the Wayback Machine. A prefix query on the site is refused, but a wildcard on the end of the sorted query string works (`boxofficemojo.com/weekend/chart/?p=.htm&wknd=51&yr=199*`), so one CDX query lists a week's captures for a decade, about 210 queries in all (and the same for the `&view=` form, asked only where the plain one doesn't finish a weekend). Each weekend reads up to three captures per form, newest first, from 8 days after the weekend (actuals), whose chart ends in the same week. Rows match by legacy id (`legacy:<movie_id>` against the chart's `/movies/?id=` link), then by gross and title as in M2. A row is settled once its chart gives its count or lists it without one; the published snapshots carry `theaters_capture_url` for those. Captures from 2002–2005 label the title column differently and list only the top 12. The step has a 200-minute budget per pass inside the build's deadline; leftovers go to `fetch_status`, so a cold start takes about two passes. `theaters_report.json` and `theaters_weekends.csv` (one row per weekend, with its status) record what each pass did, and `checks.py` warns about every weekend still unsettled.
  - *First full run (Dec 8 2026, PR #69):* three passes of about 930 requests each (13–15 s apiece) filled 18,354 of 20,153 missing counts (all but one by legacy id), and 1,648 weekends came out complete. 2 of the 85,667 stat695 counts the charts also list differ. 79 weekends were left unsettled, and the 50 the check listed were all holiday weekends that stat695 runs to a Monday or Tuesday. On the old site a holiday's own chart is week `NNa` (`?view=&yr=1983&wknd=26a&p=.htm`, July 1–4, 1983). From about 2012 the week's own URL redirected there (302s, which a CDX query for 200s leaves out), and the captures from before that are a three-day chart with no films. So a weekend running past Sunday now also asks for the `a` week (`?p=.htm&view=&wknd=26a&yr=198*`, then without `view=`), and a chart with no films no longer counts as read.
  - *Holiday charts, Dec 8 2026 (PR #71):* that run filled all but four of the holiday weekends (20,100 of 20,153 counts, 1,814 weekends complete). The four were Christmas and New Year's 1984 and 1990, which run Friday to Tuesday. Their charts are week `NNb` (`?view=&yr=1984&wknd=51b&p=.htm`, December 21–25, 1984: the same grosses as stat695), so a weekend running past Sunday now asks for the `b` week too, after the `a` week.
  - The record charts' theater charts (widest, averages, second-weekend drops) read a stat695 weekend once every row on it is settled (`record_entries.sql`); `theater_gaps.sql` counts the weekends left out, and the Records page's notes say how many.
  - `make sample-data` writes 262 fictional films ("Sample: …") with the real schemas and `"sample": true` in the manifest: the site shows a banner, the data tests skip, and `make check` fails. `make pull-data` copies the live site's tables, checked against its manifest's SHA-256s.
  - Lighthouse on a local production build (`vite preview`; default mobile throttling and the desktop preset) for Home, Film, Leaderboard, Person, Weekend and About: Performance 98–100 and Accessibility 100 in all twelve runs. Getting there took fixed-height placeholders for the controls and loading boxes (CLS had been 0.45 on the desktop Film page) and 24 px touch targets. On a 375 px phone no page scrolls sideways; wide tables scroll inside their own box.
  - On the live site Lighthouse then refused every page but Home (`ERRORED_DOCUMENT_REQUEST`): GitHub Pages has no rewrites, so deep links were answered by `404.html` with status 404. The app still drew them, but crawlers and link previews saw a 404 too. GitHub Pages does serve `/about` from `about.html`, so `make site-build` now runs `boffo_etl.route_pages`, which writes a copy of `index.html` for each fixed route and for every film and person in the shipped tables (`film/<title_id>.html`, `person/<qid>.html`, about 78,000 files of 0.7 KB), each with that page's `<title>`. Unknown IDs still get the real 404.
  - Live after that fix (boxofficebozo.com, same six screens): Performance 93–100 and Accessibility 100 in all twelve runs, the mobile runs at 93–94 (LCP 2.5–2.8 s under Lighthouse's mobile throttling). Writing the page files adds 4 s to the CI site build and 2.8 MB to the Pages artifact (29.8 MB).

### M8 — Data notes and launch
- About page in monospace FAQ style: sources and licenses (mirroring `DATA_NOTICE.md`), what "domestic" means (US + Canada), estimates vs actuals, the baseline approach, CPI vs admissions, re-release grouping, known gaps, and how to request a takedown or correction.
- Footer credits: Purdue stat695data, Internet Archive Wayback Machine, Common Crawl, Wikidata (CC0), BLS, plus the not-affiliated line.
- GitHub Pages deploys from M0 on, at the custom domain https://boxofficebozo.com (Cloudflare DNS, records set to DNS only; the `SITE_BASE_PATH` repo variable is `/`).
- **Accept:** from an empty Actions cache, `deploy.yml` runs end to end (`data-build` → `deploy`) and the deployed site works. A fresh clone passes `make setup && make test && make site-build`. `DATA_NOTICE.md` and the About page list exactly the sources the build uses.
- *Learned (Nov 2026):*
  - One registry, `site/src/sources.json`, lists the seven sources. The About FAQ and the footer credits are generated from it, and `test_sources.py` holds `DATA_NOTICE.md`'s source sections, the fetch allowlist's hosts and every manual CSV citation to it, so a source can't be added in one place only.
  - A fresh Windows clone with no data: `make setup`, then `make test` (377 passed with 59 data tests skipped; 33 vitest) and `make site-build` (the six fixed route pages; no film or person pages without tables).
  - The data build is now `build-data.yml`, called by `deploy.yml` as up to three chained passes. With the warm cache (the merge of PR #23, run 45690306032), pass 1 fetched for 47 minutes (the release-page budget), `fetch_status` reported it complete, passes 2 and 3 were skipped, and the site deployed.
  - Cold-start rehearsal (run 45698637006, `cold_start`, its own `raw-cold-45698637006-` cache), Nov 25–26, 7 h 25 min end to end. Pass 1 (5 h 0 min) spent its 270-minute weekend budget on 356 of the 516 weekends since 2017 (1,097 requests), then Wikidata (13 min), BLS (1 min) and credits until the time budget (8,750 of 15,014 films). `fetch_status` listed the 160 weekends and the credits, so pass 1 saved the cache and skipped the tests, checks and site build. Pass 2 (2 h 24 min) fetched the remaining weekends (85 min), release pages until their 45-minute budget, and every credit, then passed the tests (436) and checks (0 errors) and deployed. Pass 3 was skipped.
  - A build from an empty cache has hardly any Box Office Mojo release pages. They're a backfill of at most 45 minutes a run: the warm cache holds 1,528 of the 1,962 eligible, while the rehearsal looked up 108, so about 18 more runs at that pace would restore them. Its site matched 2.5% of gross through release pages instead of 26%, and 24% by title and year instead of 1%. It still matched 99.40% of gross to an IMDb id (warm: 99.57%) and all of the top 1,000 releases. The raw cache was 29 MB after pass 2, against the warm cache's 43 MB.
  - The rehearsal's site showed Jaws and The Muppet Movie as 2024 films, with 11 more titles dated by the year a late run first charted here: only release pages carried those runs' dates. `build_titles` now dates an original with no date of its own by the opening its weeks counter implies, as matching and `cume` already did, or by Wikidata's US date when that's within a year of it. `test_data_m3` checks Jaws (1975) and The Muppet Movie (1979).

---

## Explicitly out of MVP
Worldwide/international, daily grosses, pre-1982 week-by-week history, studio/franchise/genre rollups, quiz mode. See `ROADMAP.md`.

## Open decisions (defaults chosen; change anytime)
| Decision | Default |
|---|---|
| Re-releases | Grouped into the title's lifetime total (Mojo convention); release-level view available on the film page |
| Actor credit rule | Everyone the film's Wikipedia Starring list names, however many (Dec 2026: ensemble films like The Avengers bill their stars in an order that says little, so a top 4 cut people who starred). A film with no Starring list counts for its top 10 billed (Wikidata P1545 ordinal, then statement order). It was the top 4 billed until then |
| Credits source | Wikidata (CC0); IMDb datasets not used (their terms forbid republishing as a database) |
| Takedown contact | GitHub issue using the "Takedown or correction request" template |
| Weekend estimates vs actuals | Prefer actuals; store an `is_estimate` flag |
| Date granularity | Weekend (Sunday end date); the date picker snaps to the nearest prior weekend |
| CPI display | "Today's dollars" default, toggle to "dollars of selected date" |
