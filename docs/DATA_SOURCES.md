# Data Sources

Status key: ✅ use in MVP · 🔜 later phase · 📚 reference/manual · ⛔ not used (terms)

BoxOfficeBozo is a **non-commercial hobby project** with a **public repo**. The repo holds code, docs, and cited manual CSVs only. Everything fetched or derived is built in CI and published only inside the deployed site, which is members-only (a Discord login, `docs/ACCESS_PLAN.md`). If any of that changes, revisit this file and `DATA_NOTICE.md` first.

## Core (MVP)

| Source | What | Coverage | Terms | Status |
|---|---|---|---|---|
| **Purdue `stat695data` (`mojo.rda`)**, github.com/schloerke/stat695data, pinned to commit `7a8d5bb7bae4` (2017-04-13) | Box Office Mojo weekend charts scraped Mar 23, 2017: rank, weekend gross, theaters, **cumulative total gross**, release date, genre, MPAA, legacy Mojo id (21 columns) | 1982–2016, 116,663 rows, 13,499 releases | MIT covers the R package code. The figures themselves were scraped from Box Office Mojo | ✅ |
| **Wayback Machine** (CDX API) | Archived Box Office Mojo weekend chart pages (`/weekend/YYYYWnn/`, plus old-style chart URLs) and release pages (for IMDb `tt` ids) | 2017 → present | Internet Archive terms. No published rate limit; ~15 req/min is the unofficial ceiling, and we stay at ≤12/min. Prefix/wildcard CDX queries on this site are refused (HTTP 503), so we ask one exact URL per weekend | ✅ |
| **Common Crawl** (index.commoncrawl.org + WARC byte ranges) | The same Box Office Mojo pages, as a fallback for weekends Wayback lacks | ~2013 → present | Common Crawl terms: crawled content "may be subject to separate terms" of its owners. Don't overload the index server (it often times out; we cap index queries per run) | ✅ |
| **Wikidata** (CC0) | Films, English labels, IMDb ID (P345), legacy Box Office Mojo film ID (P1237), directors (P57), cast (P161) and voice actors (P725) with the P1545 ordinal when present, people's names and IMDb IDs, publication date (P577), genre (P136), duration (P2047) | ~14.3k films carry P1237, nearly all with P345 too; ~337k film items have P345 and P577 (Nov 2026) | CC0, no attribution required (we credit anyway). Queried through **QLever** (`qlever.dev`, the University of Freiburg's public SPARQL endpoint over the full Wikidata graph), one request at a time, ≥5 s apart, with our User-Agent; it stops queries at 30 s. The Wikidata Query Service (60 s timeout) couldn't answer a year of films in time, so it isn't used. One snapshot per month (about 120 queries), cached in `data/raw/`. Credits come from the **Wikidata API** (`www.wikidata.org/w/api.php`, `wbgetentities`, 50 films a request), the only source of statement order, and of each film's English Wikipedia article (its `enwiki` sitelink); only the credit statements and the article title are cached. About 324 requests a month, ≥5 s apart | ✅ |
| **Wikipedia** (CC BY-SA 4.0) | Billing order: the "Starring" field of each film article's `{{Infobox film}}`, which lists the stars in the film's billing order (Psycho: Anthony Perkins, Vera Miles, John Gavin, Martin Balsam, John McIntire, Janet Leigh). Only the order is used: the names are matched to the Wikidata cast, and the matched actors are billed first, ahead of Wikidata's P1545 ordinals and statement order | Every film whose Wikidata item links an English article; in a Dec 2026 sample of 67 big films, all had a Starring field, and 537 of its 567 names matched one of the film's first 30 Wikidata cast members | Text CC BY-SA 4.0, Wikimedia Terms of Use; we publish no text, only billing positions, and credit Wikipedia. Read from the **Wikipedia API** (`en.wikipedia.org/w/api.php`, `action=query`, the lead section of 50 articles a request), one request at a time, ≥5 s apart, with our User-Agent, once a month with the credits; only the Starring field is cached. About 340 requests a month | ✅ |
| **BLS CPI-U** (`CUUR0000SA0`) | Monthly CPI, U.S. city average, not seasonally adjusted | 1913 → present | Public domain; cite BLS. Read from the **BLS Public Data API v1** (`api.bls.gov`, no key; up to 10 years a request, POST only, 25 requests a day): twelve ten-year windows the first time, then the current window once a week | ✅ |
| **Average ticket price history** | Annual US average ticket price | 1948, 1954, 1958, 1963, 1967, 1969, 1971, 1974–2019 and 2022 sourced (Nov 2026); other years interpolated or carried forward at build time, flagged | Facts with citations, in a manual CSV (sources below) | ✅ (manual CSV) |

## Not used, and why

| Source | Why not | Status |
|---|---|---|
| **Box Office Mojo (live site)** | IMDb's Conditions of Use ban "data mining, robots, screen scraping", and Box Office Mojo is an IMDb company. `fetch.py` blocks `boxofficemojo.com` | ⛔ |
| **IMDb non-commercial datasets** | The data "must not be altered/republished/resold/repurposed to create any kind of online/offline database of movie information", which is what a public site does. Blocked in `fetch.py`. IMDb IDs come from Wikidata P345 instead | ⛔ |
| **FRED** (CPIAUCSL) | FRED's terms bar scraping, extraction, and caching of FRED content, and its API needs a key. We use the same BLS data from BLS directly | ⛔ |
| **The Numbers / OpusData** | Licensed. The site reserves scraping and redistribution, "commercial or otherwise", to licensees. Blocked in `fetch.py` | ⛔ |
| **IMDb + Box Office Mojo on AWS Data Exchange** | Enterprise contract | ⛔ |
| **Rentrak** (formerly Comscore Movies; sold to Advaya Capital in May 2026) | Industry source of truth, studio-only | ⛔ |

## Ticket price sources (for `data/manual/ticket_prices.csv`)
Cite each row to one of these, with the table and page. Don't transcribe Box Office Mojo's own table; go to its primary sources.
- **NATO (now Cinema United)**, "Annual Average U.S. Ticket Price": the old `natoonline.org/data/ticket-price/` page now redirects to cinemaunited.org and 404s (Nov 2026). The CSV cites its Wayback Machine capture of 18 Jan 2021, which lists 1948, 1954, 1958, 1963, 1967, 1971 and every year 1974–2019 (and 1969 in a note). Its footnote: figures before 1989 are based on the CPI-W index, later ones on NATO's survey.
- **The Cinema Foundation** (NATO's research arm), *State of the Cinema Industry*, March 2023: $10.53 for 2022, and no figures for 2020 or 2021. Cited through Fortune's report of it (10 Mar 2023). Cinema United's later reports (through the Dec 2025 "Strength of Theatrical Exhibition" update) give no annual average, so 2023 on carries 2022's price forward until a sourced figure is found.
- **Historical Statistics of the United States, Millennial Edition**, Table Dh388–391, "Motion picture attendance, box office receipts, and admission prices: 1922–1998" (Cambridge University Press).
- **Period trade sources on Lantern** (lantern.mediahist.org), e.g. *Evidence Study No. 25 of the Motion Picture Industry* (1935) for 1929–1934, and *Film Daily Year Book* volumes.
- Known gaps: before 1948, the years between NATO's early rows (1949–53, 1955–57, 1959–62, 1964–66, 1968, 1970, 1972–73), 2020–21, and 2023 on. Leave them out of the CSV and let the build interpolate or carry forward (flagged) until they're found. Pre-1982 baselines of films released before 1948 need the earlier years to have admissions.

## Helpful extras (check terms before using any)

| Source | What | Notes | Status |
|---|---|---|---|
| **heike/classdata `mojo`** (R pkg, GitHub) | Mojo weekend charts scraped Sep 2018 | 2013–2018, about 31.7k rows. Could cross-check 2017–2018. Check its license first | 🔜 |
| **Wayback Machine, old Mojo** | `boxofficemojo.com/people/…`, `/alltime/adjusted.htm`, `/movies/?id=…` (archived) | Cited by hand for pre-1982 baselines and admissions estimates (see below). Person rollups could be validated against `/people/` pages later | ✅ (manual CSV) |
| **R `boxoffice` package** (CRAN) | Daily scraper for Mojo / The Numbers | Reference implementation only. Its live-scraping approach is not allowed here | 📚 |
| **TMDB API** | Lifetime worldwide revenue, budget, posters | Free non-commercial with attribution; 6-month cache limit. Re-check the terms for a public site | 🔜 |
| **Wikidata** (P2142 box office) | Lifetime grosses with qualifiers | CC0, inconsistent coverage | 🔜 |
| **Wikipedia "box office number-one films in the US" lists** | Weekly #1 film, 1948→present (pre-1982 = Variety National Boxoffice Survey) | CC BY-SA text; facts free. Great for pre-1982 #1 history | 🔜 |

## Pre-1982 / deep history (Phase 3)

| Source | What | Notes |
|---|---|---|
| **Media History Digital Library / Lantern**, lantern.mediahist.org | Scanned Variety, Film Daily, Boxoffice, Motion Picture Herald, etc. Variety from 1906 to April 1964 (718 volumes) | ✅ terms checked Dec 2026 (see below). OCR text; full volumes downloadable via Internet Archive. In use for `trade_alltime_lists.csv` |
| **Boxoffice magazine back issues** (Internet Archive, Online Books Page) | Weekly trade issues and the annual *Boxoffice Barometer* | Free scans |
| **Variety anniversary editions**, worldradiohistory.com | Annual issues with the all-time rental champs list | Free scans |
| **Books** 📚 | Finler, *The Hollywood Story* (2003) and *All-Time Box-Office Hits* (1985); Steinberg, *Reel Facts* (1982); Sackett, *Hollywood Reporter Book of Box Office Hits* (1996); *Art Murphy's Box Office Register* (annual from 1984) | Library / Internet Archive lending. Extract figures manually with page citations |

**Big caveat for old data:** until the 1970s–80s, trades reported **distributor rentals**, not box office grosses. Store them with `is_rental=true` and never mix them silently with grosses.

### Trade-paper all-time lists (for `trade_alltime_lists.csv`, Phase 3 pilot, Dec 2026)
- **Terms (Media History Digital Library):** its Rights and Reuse page (mediahist.org/about/rights.php) says everything is free to view and download and, in most cases, to reuse without asking. About 98% of the collection is public domain: MHDL checked the copyright renewals, and the trade papers from before 1964 weren't renewed. It asks that the files not be rehosted and for the credit line "Courtesy of the Media History Digital Library". We publish figures with citations and keep no scans. Its Data Access page (mediahist.org/about/data.php) allows scripted JSON requests up to 10 a second, but nothing here is fetched by the build: the lists are typed in by hand, so the fetch allowlist doesn't change.
- **Method:** find the list with Lantern's full-text search (`lantern.mediahist.org/catalog.json?q=...`), then type it in, reading each title, company, year and figure off the scan. Lantern's OCR (`/catalog/<page id>/raw.json`) is a useful cross-check, but it splits the titles from the figures, misreads digits and drops rank numbers, so the scan is the source. Copy everything as printed, misprints included, and say what's wrong in `notes`. Cite the issue, its page, and the Lantern page URL (`https://lantern.mediahist.org/catalog/<page id>`). `manual.py` checks that each list runs from rank 1 with no gaps and that no figure is bigger than the one above it.
- **What the lists are:** Variety's all-time list ran once a year in its anniversary issue, the first issue of January. The 5 Jan 1955 list (*All-Time Top Grossers*, pp. 59 and 63) is the one transcribed so far: 124 films with $4,000,000 or more. Its column says "All-Time Gross", but the note above it says these are **domestic rentals** (U.S. and Canada), so every row is `is_rental=true`. It also says the list covers films that "have grossed, or promise to gross" that much: the figures for the year's newest films are Variety's projections of their full run. The year is Variety's, usually the year of general release, which can differ from the premiere (Duel in the Sun, 1947).
- **Other years on MHDL:** the January volumes from 1949 to 1964 hold the list under several names (*All-Time Top Grossers*, *The New All-Time B.O. Champs* in 1958, *All-Time Grossers* in 1962). Lantern's search found it for 1949, 1950, 1955, 1958, 1959 and 1962; the other years need a look at the scans. After April 1964, Variety isn't on MHDL.

### Baseline sources in use (for `pre1982_baseline.csv` and `admissions_estimates.csv`)
- **Box Office Mojo release summaries, archived** (`/movies/?page=releases&id=…` on the Wayback Machine): one row per release with its date and gross. A film's pre-1982 baseline is the row (or rows) dated before 1982 when the next listed release is in 1982 or later, so the rows cover every earlier run. Cite the capture URL and quote the rows in `notes`. Gone with the Wind's 1939 row, for one, covers every run before the 1989 re-issue.
- **Box Office Mojo film summaries, archived** (`/movies/?id=…`), for a film whose page lists no re-release and links to no release summary: its domestic total gross is every run it had, all before 1982. Use a capture from before any later run our charts carry (The Sound of Music and Superman: May 2017, before their 2018 runs).
- **Which films (Dec 2026):** the pre-1982 films on Box Office Mojo's all-time domestic chart down to about $37M, and those on its top 300 in estimated tickets, 145 more besides the first two. The chart's archived pages come from different capture dates, so a film near a page edge can fall between two pages: sweep more than one capture of each page. Left out, and why:
  - Films our charts already carry from before 1982: 1981 releases still showing in January 1982 (Raiders of the Lost Ark, On Golden Pond, Reds, Time Bandits and others), and late runs that start at the lifetime total (Jaws, The Muppet Movie). A run first charted decades after its release, with the old total (Psycho's and Rear Window's on the 2024-12-29 chart), is a late run: `cume.py` counts the baseline as covering its earlier money. A run that started in 1981 on a baseline film is a carry-in: Cinderella's baseline adds its 1981 re-issue's money up to its first charted weekend, and `cume.py` counts that much as covered.
  - The Rocky Horror Picture Show (its total runs through decades of midnight shows; the page can't split it), Song of the South (only its 1980 re-issue has a figure), West Side Story (no archived release summary).
- **Box Office Mojo's all-time chart in estimated tickets, archived** (`/alltime/adjusted.htm?adjust_yr=1&p=.htm`, the chart's "Est. Tckts" adjuster; captured often from 2005 to 2018): lifetime estimated admissions per film, as of the capture date. Every baseline film on the 22 Dec 2018 capture has its row in `admissions_estimates.csv`, so the build prices its pre-1982 money by its tickets, not all at the release year (see `cume.py`). A baseline film released before 1948 needs one: ticket prices start in 1948. Copy the figure as printed; the build subtracts what our charts count up to the capture date.
- **Re-issues** (`title_groups.csv`): a release summary links each re-issue to its page id. Where our charts carry one as a title of its own (Snow White's 1983, 1987 and 1993 re-issues, Gone with the Wind's 1998), a row joins it to the film and cites the summary; a row with a label also marks a run the build took for the original (Apocalypse Now Redux, which dated the film 2001).
- Grosses only, never rentals, from these pages. Rentals from the trades need `is_rental=true`.

## Etiquette for anything fetched
- Fetch **only in CI** (`BOFFO_FETCH=1` in the data build, `.github/workflows/build-data.yml`). Locally the ETL is offline.
- Cache everything in `data/raw/` (persisted with `actions/cache`) and never re-fetch what's cached.
- At least 5 s between requests to one host, and a User-Agent that names the project and repo URL. Back off on 429/503 and honor `Retry-After`.
- Archives only for Box Office Mojo pages. Never the live site.
- Credit sources on the About page, in the footer, and in `DATA_NOTICE.md`.
