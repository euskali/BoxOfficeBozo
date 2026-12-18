# CLAUDE.md — BoxOfficeBozo

Hobby, non-commercial site: historical domestic box office rankings **as of any date**, with a late-90s fan-site look (Midway: a sign out front and four primaries) built with modern Tailwind.

## Read first
- `ROADMAP.md`: phases
- `docs/MVP_PLAN.md`: **the build plan; work milestone by milestone, in order**
- `docs/DATA_SOURCES.md`: sources, terms, fetch etiquette
- `DATA_NOTICE.md`: the public statement of each source's terms, the disclaimer, and the takedown contact
- `docs/DESIGN.md`: visual direction (web 1.0 aesthetic, modern usability)

## Stack
- ETL: Python 3.12, `uv` (project in `etl/`), polars, duckdb, pyreadr, httpx, rapidfuzz, pytest. Package `etl/boffo_etl`, tests in `etl/tests/`.
- Site: Vite + React + TypeScript + Tailwind v4 + DuckDB-WASM + uPlot + react-router. Static files behind a small login Worker. `make site-build` runs `vite build` into `site/dist`, then `site/scripts/package-worker.ts` copies it to `site/dist-worker/` with the `.wasm` engine files gzipped (Cloudflare's limit is 25 MiB a file).
- CI: GitHub Actions. `ci.yml` runs on PRs (guard, pytest, vitest, `checks.py`, site build). `deploy.yml` runs on push to `main` and every day (the daily run also keeps the raw-download cache from expiring, and gives the overseas backfill most of its job): data passes (`build-data.yml`) fetch, build the Parquet and the site, and the pass that finishes deploys it to Cloudflare with `wrangler deploy` (the `production` environment holds the API token). No Actions artifact carries the site. A pass that runs out of time with fetching left (`boffo_etl.fetch_status`, as after a cold cache) saves the cache and hands over to the next, up to three; `workflow_dispatch` with `cold_start` rehearses that from an empty cache of its own.
- Live at https://boxofficebozo.com, **members only** (`docs/ACCESS_PLAN.md`). A Cloudflare Worker (`site/worker/`, `site/wrangler.toml`) runs before every request and serves `site/dist-worker/` only to visitors who log in with Discord and are in one server; `www` and plain http redirect to `https://boxofficebozo.com`. Single-page-application mode serves the app for any path that isn't a file. Its secrets live only in Cloudflare; `site/.dev.vars` holds local test values for `wrangler dev`. GitHub Pages is off; its domain-verification TXT record stays.
- DNS is on Cloudflare. The apex and `www` are Worker custom domains (Cloudflare manages their records, proxied); every other record is DNS only, never proxied. Internal names (`boffo_etl`, `BOFFO_*` env vars, the local folder) predate the BoxOfficeBozo rename and are intentional.
- Data ships to the site as Parquet in `site/public/data/`. It is **built in CI, gitignored, and published only inside the deployed site.**
- The site loads DuckDB-WASM and each table only when a page needs them (`site/src/db/store.ts`), after the page's own text has painted. Everything it loads is served by the site itself, including DuckDB's Parquet extension (`site/scripts/duckdb-extensions.mjs` fetches the official build at build time and checks the SHA-256 pinned in `site/src/queries/engine.json`): visitors' browsers never call a third-party server.

## Data sources (and what's banned)
- Allowed: Purdue stat695data (GitHub), Wayback Machine and Common Crawl captures of Box Office Mojo pages, Wikidata (CC0, queried through QLever at qlever.dev; the Wikidata API's `wbgetentities` for credits in statement order) for titles, IMDb IDs (P345), directors, cast, production companies (P272), franchises (P179 part of the series and P8345 media franchise, with `data/manual/franchise_exclusions.csv` for items that aren't franchises) and MPA ratings (P1657, where Box Office Mojo's data has none), English Wikipedia (CC BY-SA, through its API at en.wikipedia.org) for billing order only (each film article's infobox Starring list; no text is published), BLS CPI-U from the BLS Public Data API v1 (not FRED: its terms bar caching). For Blank Check mode: the Blank Check wiki on Fandom (CC BY-SA, its MediaWiki API at blank-check.fandom.com, once a week) for the episode list, and the TMDB API (api.themoviedb.org, with the `TMDB_API_TOKEN` secret; non-commercial, logo and notice required, nothing cached past 6 months) for Box Office Game taglines, plot summaries and studios. Average ticket prices are cited rows in `data/manual/ticket_prices.csv` (NATO's archived table, the Cinema Foundation for 2022).
- **Never fetch boxofficemojo.com, imdb.com, or the-numbers.com live.** There's no live backend and there never will be. `boffo_etl/fetch.py` hard-blocks those hosts (and every redirect hop). Don't loosen that.
- **Don't use the IMDb non-commercial datasets.** Their terms forbid republishing them as an online database of movie information. IMDb IDs are fine as identifiers when they come from Wikidata P345.

## Rules
- **Fetching happens in CI, not locally.** The ETL is offline by default. A cache miss raises `FetchDisabledError` unless `BOFFO_FETCH=1`, which only the build step of `build-data.yml` sets. Raw downloads are cached in `data/raw/` and persisted between CI runs with `actions/cache`.
- Never fetch a URL that's already cached in `data/raw/`. Wait at least 5 s between requests to one host and send the project User-Agent (both built into `fetch.py`).
- **Never commit scraped or derived data.** `data/raw/`, `data/build/`, `site/public/data/`, `*.parquet`, and `*.rda` are gitignored. `make guard` (run in CI) fails if any are tracked.
- `data/manual/*.csv` are hand-curated and committed. **Every row needs a real, citable source** (publication + date + page, or a stable URL) in `source`/`source_url`. Never make up figures, round to "about right", or fill gaps by hand. Interpolation happens at build time and is flagged. `checks.py` rejects empty and placeholder sources.
- Don't silently "fix" data. Flag anomalies (decreasing cumulative totals, duplicate ranks, gaps) in `checks.py` output, and fix them via `data/manual/` overrides that cite a source.
- Rentals ≠ grosses. Keep `is_rental` / `is_estimate` / `baseline` flags all the way to the UI.
- Ranking SQL lives in `site/src/queries/*.sql` and is executed by both the browser and the Python tests. One source of truth.
- Golden tests in M6 must cite where the expected fact comes from.
- No made-up numbers anywhere on the site, including placeholder or demo tables.
- Follow `docs/DESIGN.md` (the Midway look, light only): square boxes and round pills, Verdana, royal blue outlines and hard shadows, dense zebra tables, underlined blue links, Palatino only on the sign and the h1, WCAG AA contrast, no blinking or auto-motion.
- Adding a new data source means updating `docs/DATA_SOURCES.md`, `DATA_NOTICE.md`, the fetch allowlist, and the site credits together.

## Commands
- `make setup`: `uv sync --locked` and `npm ci`
- `make etl`: build all Parquet (offline locally; fetches only in CI)
- `make check`: data-quality report
- `make test`: pytest and vitest
- `make site-dev` / `make site-build`
- `make sample-data`: fictional tables in `site/public/data/` for working on the site (marked `"sample": true`; the site shows a banner, data tests skip, `make check` fails). `make pull-data`: copy the real published tables from the live site instead (needs `BOFFO_PULL_TOKEN`, the Worker's `PULL_TOKEN`).
- `make guard`: fail if data files are tracked by git
- On Windows without `make`, run the underlying commands from the `Makefile` (e.g. `uv --directory etl run pytest`, `cd site && npm test`).

## Done means
Each milestone's **Accept** criteria in `docs/MVP_PLAN.md` pass. Note progress by ticking the milestone checklist in `README.md`.
