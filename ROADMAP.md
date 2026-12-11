# BoxOfficeBozo — Roadmap

**What it is:** a free, non-commercial hobby site that brings back what old Box Office Mojo did well, plus one feature it never had:
**"time machine" rankings** — pick any film and any date and see exactly where it stood on every cumulative list *at that moment*
(domestic, inflation-adjusted, admissions), plus career totals and rankings for directors and actors as of that date.

Inspired by the Blank Check with Griffin & David crowd who miss the old Mojo charts.

**Ground rules**
- Hobby, no revenue, public repo. The site itself is members-only: a Discord login (`docs/ACCESS_PLAN.md`). Only sources whose terms allow a public site: archives, Wikidata (CC0), and public-domain BLS data. The IMDb datasets are out because their terms forbid republishing them as a database. See `docs/DATA_SOURCES.md` and `DATA_NOTICE.md`.
- Static site behind a small login Worker on Cloudflare's free plan: no server or database to pay for or maintain. Data ships as Parquet files and is queried in the browser with DuckDB-WASM. No accounts are created or stored; Discord does the login.
- Data is fetched and built in GitHub Actions, never committed, and published only with the site.
- Every number carries its source and quality flag (actual / estimate / rental / baseline).

---

## Next up (December 2026)
The MVP (Phase 1) is done and live. Next:
- **Phase 3, Variety lists on the site:** Variety's January all-time lists, 1949 to 1980, are on the Old all-time lists page (`/lists`, Dec 2026), each typed in whole as printed, titles matched to Wikidata films, rentals explained and kept apart from grosses. Each list's #1 is on Every #1 (`/champions`), with the rentals drawn dashed on the record chart. Before 1982 the leaderboard and film pages rank by those rentals (Dec 2026), so the classics' re-releases step up on the lists' dates. The lists past their top ten went in a year at a time, newest first (Dec 2026): 1980 back to 1956 from World Radio History's scans (955, 879, 806, 739, 688, 653, 612, 576, 547, 511, 469, 438, 402, 367, 338, 291, 291, 264, 246, 226, 211, 196, 183, 168 and 150 films), and 1954 back to 1949 from the Media History Digital Library's (106, 95, 88, 78, 70 and 64 films; eleven of 1950's figures are too faint to read and left blank), so with 1955 every list is whole. Titles Variety printed two ways (Gig and Gigi, Paleface as 1945 and 1948) are linked in `trade_list_titles.csv`, citing a list for each, so the 29 films that were ranked twice or more before 1982 count once (Dec 2026).
- **Blank Check mode (Dec 2026):** marks for every film the podcast covered (the Blank Check wiki's list), a list at `/blankcheck`, and a Box Office Game page for each covered film's opening weekend (the top ten, with hints and the change from last week) (`/game/:titleId`, or any weekend at `/game`). Every film page with an opening weekend in our charts links to its game, in the mode or not. The game shows every title and hint; the play-along mode that hid them was taken out (Dec 2026) and may come back. Its taglines, plot summaries and studios come from TMDB (Dec 2026), with TMDB's logo and notice on the About page and under each game.
- **Studios (Dec 2026):** the old charts' distributor abbreviations are spelled out as the old site's own film pages had them (BV is Buena Vista), read from the Wayback Machine (`sources/distributors.py`). Distributor totals as of any date (`/studios`, and a page for each studio at `/studio/:id`) count one company across renames (Buena Vista and Walt Disney Studios Motion Pictures) but not across mergers, each grouping a cited row in `data/manual/distributor_groups.csv`. The old charts' "Paramount (DreamWorks)" releases count for the distributor, and Sony's Columbia names (Columbia, Sony / Columbia, Sony Pictures Releasing, Sony Pictures Entertainment, Columbia Pictures) count as one. A studio's total adds up what its releases made on our charts (`release_cume.parquet`), so not a pre-1982 baseline. Production companies come from Wikidata (P272, read through QLever with the monthly credits): `/studios?show=production` ranks them as of any date, each has a page at `/company/:qid`, and film pages list them. A film counts in full for each of its production companies, and its whole total counts, as on the all-time chart.
- **Genres (Dec 2026):** genre totals as of any date (`/genres`, and a page for each genre at `/genre/:id`), and film pages link their genres. Genres are Box Office Mojo's (`titles.genres`), split into single genres (`genres.py`): the old site's one class a film for 1982–2016 ("Sci-Fi Action" counts for Sci-Fi and Action, "Romantic Comedy" for Romance and Comedy) and the new site's list for films since 2017, so newer films count for more genres. Unknown, Foreign, IMAX, Period and Epic aren't genres. A film counts in full for each of its genres, and its whole total counts, as on the all-time chart. Wikidata's genres (P136) were the other choice: 300 and more, finer and less even ("superhero film", "romantic comedy" and "romantic comedy film" both, no animation).
- **Record charts (Dec 2026):** the weekend kinds of chart on a Box Office Mojo release's Rankings tab, as of any date (`/records`): opening weekends (all, by rating, by month, by season), the biggest 2nd to 12th weekends, fastest and slowest to $100M–$900M (counted in weekends), widest openings and releases, theater averages, and the smallest second-weekend drops. Each film page lists its place on every one as of the date picked, linked to the chart. The daily kinds (Dec 2026): opening days (all, by rating, by month, by season), opening weeks, single days, days of the week and fastest to $100M–$900M in days, from daily grosses for the films from 2002 on that grossed $1M or more. Each film's daily run is read from its Box Office Mojo page in the Wayback Machine: the release page from 2017, the old site's Daily tab before (`sources/daily.py`, biggest first, about 3,000 pages over the first deploy's passes). stat695data has no theater count of 1,000 or more, so the build reads those from the same Box Office Mojo weekend charts archived in the Wayback Machine (1982–2016), and the theater charts leave out any weekend whose counts it couldn't fill. Ratings come from Box Office Mojo's pages and, where those have none (most films since 2017), from Wikidata's MPA rating (P1657, Dec 2026); the rating charts say how many films on the date still have none.
- **Franchises (Dec 2026):** totals for film series and franchises as of any date (`/franchises`, a page for each at `/franchise/:qid`, and a Franchises row on film pages). They come from Wikidata through QLever with the monthly credits: the series a film is part of (P179) or its media franchise (P8345), and everything those belong to in turn. Wikimedia lists aren't franchises, nor are the items in `data/manual/franchise_exclusions.csv` (a studio's catalogue, like Disney's animated features, and the MCU's phases and sagas), each a cited row. Items with the same films are one franchise, and a same-named item whose films are all in another's is folded into it (the Star Wars film series into the Star Wars franchise). A film counts in full for each franchise it's in, its whole total as on the all-time chart, and a franchise is ranked from its second film on.
- **`PULL_TOKEN`:** set the Worker secret so `make pull-data` can copy the live tables for local work.
- **Look:** keep it plain and real (`docs/DESIGN.md`). New pictures come only from real period clipart, with the source noted in `site/src/assets/icons/README.md`.

## Phase 0 — Foundations ✅ (this commit)
- Repo, roadmap, MVP plan, data source inventory, CLAUDE.md for Claude Code.

## Phase 1 — MVP: Domestic time machine, 1982 → present
Detailed task list: `docs/MVP_PLAN.md`.
- Weekend-chart snapshots 1982–2016 from an existing scraped dataset (Purdue stat695data, MIT).
- 2017 → present weekend charts from archived Box Office Mojo pages only (Wayback Machine first, Common Crawl as fallback). Box Office Mojo is never fetched live.
- Pre-1982 baseline: hand-curated lifetime grosses for the biggest older films, so all-time lists as of 1985 still include Star Wars, Jaws, etc.
- Film identity via Wikidata (legacy Mojo IDs P1237, IMDb IDs P345), with re-releases grouped under one title.
- Credits from Wikidata (CC0) → director and actor rollups.
- Three measures: nominal $, CPI-adjusted $, and estimated admissions (ticket-price-adjusted, old-Mojo style).
- Static site: film page with a rank-over-time chart and a date picker, an all-time leaderboard as of any date, person pages, and a weekend chart for any weekend.
- Look and feel: late-90s movie fan site (old GameFAQs / eeggs / Movie Mistakes era) built with Tailwind v4. Dense tables, a sign out front, royal blue bars and pill buttons (the Midway look), Verdana, but fast, responsive and accessible. See `docs/DESIGN.md`.
- Built by GitHub Actions and deployed to Cloudflare (GitHub Pages until December 2026).

## Phase 2 — Keep it current
- Weekly scheduled run of the deploy workflow (Monday) picks up the latest archived weekend, rebuilds Parquet, and redeploys. In place since M3, early, because it also keeps the Actions download cache from expiring.
- ✅ Data-quality dashboard: unmatched titles, gaps in weekends, totals that went backward. The Data checks page (`/about/checks`, Dec 2026) works them out in the browser from the published tables with shared SQL (`site/src/queries/checks_*.sql`), so it is always as current as the last build.
- ✅ Manual override files reviewed through PRs. `data/manual/*.csv` go through PRs like the code, and CI's `checks.py` rejects rows without a real source.

## Phase 3 — Deep history (pre-1982)
- Transcribe Variety / Boxoffice annual "all-time champs" and year-end lists from the Media History Digital Library (Lantern), Boxoffice back issues on the Internet Archive, and Variety anniversary issues.
  - Pilot done (Dec 2026): MHDL's terms allow it, and Variety's All-Time Top Grossers of 5 Jan 1955 (124 films, rentals) is in `data/manual/trade_alltime_lists.csv`, checked against the scan and validated by `manual.py`. On the site since Dec 2026: the `/lists` page shows it as printed, with its titles matched to Wikidata films, and each film's page says where it stood.
  - Then (Dec 2026) the top ten of every other January list from 1949 to 1980: 1949–54 from MHDL, 1956–80 from World Radio History's scans of the anniversary issues. Their #1s give Every #1 its history before 1982.
- Clearly separate **rentals** from **grosses**, with a toggle and an explainer.
- ✅ Re-release history for the classics (Dec 2026): before 1982 the leaderboard and film pages go back to January 1949 and rank films by the rentals Variety's January lists printed (marked ‡, never mixed with grosses; no inflation or tickets then). A film keeps its last printed figure, so Gone with the Wind's total steps up on the first list that shows a re-issue's money (Jan 10 1962, Jan 3 1968, Jan 8 1969...), and down where a list prints less. Snow White and the other Disney classics are typed in from below the top ten of every list from 1956 to 1980 for this, each row cited to its page. Film pages show how the total grew, list by list, and draw the rank chart's pre-1982 stretch dashed. From 1982 the weekend charts carry the re-releases (Star Wars SE, E.T. 1985 and 2002).
- ✅ Final totals past the last chart (Dec 2026): a run that went on after its last weekend chart ends at Box Office Mojo's final total, read from the old site's yearly domestic charts (1980–2016) and the new site's release pages, archived, or from a cited row (E.T.'s four runs). The rest counts on the weekend after the last chart, marked f on the film page.
- Variety National Boxoffice Survey #1s (pre-1982) as "weekly #1" history.

## Phase 4 — Worldwide and finer grain
- Lifetime worldwide totals as a separate, clearly approximate list.
  - Live (Dec 2026): `/worldwide` reads Box Office Mojo's worldwide charts from the Wayback Machine (yearly from 1989, lifetime top 400). The old site's rows match our releases by Box Office Mojo's film id, the new site's by title, year and domestic gross, the lifetime chart's by IMDb id. All time uses the lifetime figure where there is one, else the sum of the yearly charts. Film pages show a Worldwide row.
- International timelines where data exists (mostly 2000s+).
- Daily granularity for the modern era (opening day, single-day and opening-week records, fastest to $X in days, as of a date).
  - Live (Dec 2026): the record charts (`/records`) have the daily kinds beside the weekend ones, from daily grosses for the films from 2002 on that grossed $1M or more (Box Office Mojo's daily figures are complete from 2002). A day's chart (`/day?date=`, `day_chart.sql`) ranks every film with a gross that day, with the day before and the same day a week before. With no date it opens on the latest full day: the days after it have fewer films until their pages are archived again (a day is full with two thirds as many films as the busiest day of the four weeks before it). The weekend charts from 2002 link to their days, and the daily record charts' dates to the day. Film pages have a "Day by day" table of each release's run (`film_days.sql`).

## Phase 5 — Fun stuff
- "Showdowns": overlay any films' cumulative curves, by days in release or by calendar date.
  - Live (Dec 2026): `/showdown` sets up to five films' running totals side by side by weeks from their first weekend chart (first year or every run, any measure), with a milestone table and the week each reached $100M, $200M and so on.
  - By calendar date (Dec 2026): "Line up by: Date" (`?by=date`) puts the same lines on the calendar, for films out at the same time, with each film's total on every weekend one of them charted and the date each reached $100M and so on.
- Milestone history: who held #1 all-time, and when it changed hands (a "succession of champions" timeline).
  - Live (Dec 2026): `/champions` lists every all-time #1 by any measure and release years, the date it took over, the film it passed and how long it stayed on top (`champions.sql`, checked against the leaderboard's #1 on every date). A chart above the table draws the record over time, each film's stretch on top in its own colour and named (Dec 2026).
- Studio, franchise and genre rollups as of a date.
  - Live (Dec 2026): distributors and production companies at `/studios`, genres at `/genres` (Box Office Mojo's, one genre at a time), franchises at `/franchises`.
- Box Office Game–style quiz mode, e.g. "guess the top 5 all-time on July 4, 1993".
  - Live (Dec 2026): `/quiz` asks for the all-time top 5 or top 10 on a date (picked, or a random Sunday), by any measure. Films are named with the site's film search in any order: a right one drops into its place in the table, a wrong one says where that film stood on the date ("was 11th", "wasn't out yet"). One wrong guess is allowed per place, the years are shown as a hint that can be hidden, and the end shows the whole list with what you got. The answers are the leaderboard's (`leaderboard.sql` through `quizAnswers`, ties at the last place included), and the URL holds the date, measure and size, so a game can be shared. Linked from the home directory (the microphone) and the sidebar.
- ✅ Shareable permalinks for any view (film + date + measure). Every page keeps its view in its address: date, measure, dollars of, filters, paging and the rest. A page opened with no date writes in the weekend it shows (the latest), and `/lists` the list it shows, so a copied address shows the same thing after the next update (Dec 2026). Two things stay out on purpose: Blank Check mode is the reader's own setting (`?bc=1` shares it), and the home page's weekend from years ago is counted back from today.

---

## Non-goals (for now)
- Ads, accounts, paywalls.
- Republishing other sites' charts wholesale. We publish *derived* rankings and credit sources.
- Real-time daily estimates.
