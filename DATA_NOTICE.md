# Data Notice

BoxOfficeBozo is a free, non-commercial hobby project, open to the members of one Discord server. This notice says where the site's data comes from, what terms each source sets, and how to ask for something to be removed or corrected.

## Not affiliated
BoxOfficeBozo is an independent fan project. It is **not affiliated with, endorsed by, or sponsored by** IMDb.com, Inc., Box Office Mojo, IMDbPro, Amazon, The Numbers / Nash Information Services, the Internet Archive, Common Crawl, the Wikimedia Foundation, Wikidata or Wikipedia, the University of Freiburg or QLever, the U.S. Bureau of Labor Statistics, Cinema United (formerly NATO) or the Cinema Foundation, Fortune, Purdue University, Variety or Penske Media, the Media History Digital Library or the University of Wisconsin–Madison, World Radio History, the American Film Institute, Turner Classic Movies, The New York Times, TMDB (The Movie Database) or TiVo, Fandom, the Blank Check with Griffin & David podcast, its hosts or its wiki, or any film studio or distributor.

Box Office Mojo and IMDb are trademarks of IMDb.com, Inc. Other trademarks belong to their owners. Film titles and people's names are used only to identify the films and people they refer to.

## What this repository contains
- Code (GPL-3.0) and documentation.
- `data/manual/*.csv`: hand-curated facts. Each row cites a published source.
- **No scraped or derived data.** Raw downloads and built data files are produced in GitHub Actions and published only as part of the website, behind its members-only login. CI fails if such files are ever committed.

## Sources and their terms
These are all the sources the data build uses. The site's About page and footer list the same ones, and a test (`etl/tests/test_sources.py`) checks that this notice, the site and the build agree.

### Box office figures, 1982–2016: Purdue STAT 695 dataset
- **What:** weekend chart figures (rank, weekend gross, theater count, cumulative gross, release date, genre, rating) from the `stat695data` R package by Barret Schloerke (https://github.com/schloerke/stat695data). It was compiled from Box Office Mojo on March 23, 2017.
- **Terms:** the package is released under the MIT license. That license covers the package. The underlying figures come from Box Office Mojo.
- **Our use:** we publish facts (numbers, dates, ranks) and our own calculations from them. We don't reproduce Box Office Mojo's pages, text, or design.

### Box office figures, 2017–present: archived Box Office Mojo pages
- **What:** weekend chart figures read from archived copies of Box Office Mojo pages held by the Internet Archive's Wayback Machine (https://web.archive.org) and Common Crawl (https://commoncrawl.org). Each figure records the archive capture it came from.
- **Theater counts, 1982–2016:** the `stat695data` charts have no theater count of 1,000 or more. The build reads those counts from the Wayback Machine's copies of the same Box Office Mojo weekend charts, matching each film by its Box Office Mojo id or its gross, and records the capture each count came from.
- **Daily grosses, 2002 on:** each film's day-by-day domestic grosses (films that grossed $1 million or more), read from the Wayback Machine's copies of its Box Office Mojo page: the release page on the current site, or the film's Daily tab on the old one. Each film's days record the capture they came from. They make the daily record charts: opening days and weeks, single days, days of the week and days to a milestone.
- **Final totals:** a run often went on after its last weekend chart. Its final domestic gross comes from the Wayback Machine's copies of Box Office Mojo's yearly domestic charts (the old site, 1980–2016) or its release pages (2017 on), and the build counts what it adds over the last chart on the weekend after it, since no source says when it came in. Each figure records the capture it came from, and the film's page shows it under its releases.
- **Overseas:** each film's overseas grosses by country (distributor, release date, opening weekend, total) and, where it was saved, its overseas run weekend by weekend, read from the Wayback Machine's copies of the film's Foreign tab on the old Box Office Mojo site (captures from before it moved in October 2019). A film with no archived Foreign tab, and every film that opened after the move, has its lifetime gross in each country instead, up to the day of the capture, from copies of its page on the current site. Each row records the capture it came from. They show on the film pages.
- **Worldwide:** worldwide, domestic and international grosses from archived copies of Box Office Mojo's yearly worldwide charts (1989 on) and the top 400 of its lifetime worldwide chart, from the Wayback Machine. Each row records its capture. The old site's charts (1989–2018) gave millions to one decimal, and the site shows them that way.
- **Genres:** each film's genres are Box Office Mojo's, from `stat695data` for films up to 2016 and from the archived release pages for newer films. The genre totals count a film for each genre its Box Office Mojo genre names ("Sci-Fi Action" for both Sci-Fi and Action).
- **Distributors:** Box Office Mojo's old charts abbreviated the distributor ("BV", "TriS"). The site spells each one out as the old site's own film pages did ("Buena Vista", "TriStar"), read from the Wayback Machine's copy of one film's page per abbreviation. The build records the capture each name came from. The studio totals count some names together (the old charts' "Universal" with the new site's "Universal Pictures"), each grouping citing an archived Box Office Mojo page that credits a film charted under one name to the other.
- **We never fetch boxofficemojo.com or imdb.com directly.** IMDb's Conditions of Use (https://www.imdb.com/conditions) prohibit robots and scraping on its sites, and our fetcher blocks those hosts.
- **Terms:** Internet Archive Terms of Use (https://archive.org/about/terms.php). Common Crawl Terms of Use (https://commoncrawl.org/terms-of-use), which note that crawled content may be subject to its owners' own terms. Rights in the original pages stay with their owners.
- **Our use:** the same as above, facts and our own calculations only.

### Films, credits, production companies, and franchises: Wikidata
- **What:** film titles, release dates, genres, directors, cast, production companies, franchises, MPA ratings (for films whose Box Office Mojo pages give none), and identifiers. IMDb IDs (Wikidata property P345) are used only as identifiers and links.
- **How:** we query Wikidata through QLever (https://qlever.dev), a public SPARQL endpoint run by the University of Freiburg, once a month. Each release is matched to a Wikidata film by Wikidata's own Box Office Mojo and IMDb ID statements, or by title and year. Directors and cast are read from the Wikidata API (https://www.wikidata.org/w/api.php) once a month, in the order they appear on Wikidata, which we use as billing order unless a statement gives its own position. People's names and IMDb IDs come from QLever, and so do each film's production companies (Wikidata property P272) and their names, its MPA rating (P1657), and the series and franchises it belongs to (P179 and P8345, and the ones those belong to) and their names, once a month.
- **Terms:** Wikidata's structured data is released under CC0 1.0 (https://www.wikidata.org/wiki/Wikidata:Licensing). Attribution isn't required, but we credit Wikidata and its contributors.
- We do **not** use the IMDb non-commercial datasets. Their terms don't allow republishing them as an online database of movie information.

### Billing order: Wikipedia
- **What:** who a film's stars are, and the order they're billed in. Each film's English Wikipedia article (the one its Wikidata item links to) lists its stars in the infobox's "Starring" field, in the order of the film's billing. We read that field and use its names and their order; the names are matched to the cast we have from Wikidata. Actors the field doesn't name follow in Wikidata's order. An actor's career total counts the films whose Starring field names them.
- **How:** we read the articles' lead sections from the Wikipedia API (https://en.wikipedia.org/w/api.php) once a month, one request at a time, with our User-Agent. Only the Starring field is kept.
- **Terms:** Wikipedia's text is available under the Creative Commons Attribution-ShareAlike 4.0 License (https://creativecommons.org/licenses/by-sa/4.0/), and use of the site is subject to the Wikimedia Foundation's Terms of Use (https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use). Billing order credit: Wikipedia contributors.
- **Our use:** we publish only the resulting order (an actor's billing position, and whether the Starring field named them), not Wikipedia's text.

### Blank Check episodes: the Blank Check wiki
- **What:** the films covered on the Blank Check with Griffin & David podcast, from the "List of Films Covered on the Podcast" page of the Blank Check wiki (https://blank-check.fandom.com), a fan wiki hosted by Fandom: each film's title and year, and its episode's number, feed (main or Patreon) and series. Blank Check mode marks those films across the site and links each mark to the episode's page on the wiki. The Box Office Game pages are built from our own weekend charts.
- **How:** we read that one page once a week through the wiki's MediaWiki API (https://blank-check.fandom.com/api.php), with our User-Agent. If it can't be read, the last copy we have stands in.
- **Terms:** the wiki's community content is available under CC BY-SA (https://www.fandom.com/licensing), and use of Fandom is subject to its Terms of Use (https://www.fandom.com/terms-of-use). Credit: Blank Check wiki contributors.
- **Our use:** we publish the episode facts (numbers, feeds, series names) with links to the wiki, not the wiki's text.

### Box Office Game hints: TMDB
- **What:** for the films in each Box Office Game (the top ten of a covered film's opening weekend), their tagline and any other English taglines, plot summary, production companies, and genres, from TMDB (The Movie Database, https://www.themoviedb.org). We find each film's TMDB ID through Wikidata (property P4947) or, failing that, TMDB's lookup by IMDb ID.
- **How:** we read the TMDB API (https://api.themoviedb.org) with the project's own API key, at most one request every 5 seconds. Each answer is fetched again after five months and deleted after six, since TMDB's terms allow caching for no longer than 6 months.
- **Terms:** TMDB API Terms of Use (https://www.themoviedb.org/api-terms-of-use): non-commercial use, with TMDB's logo and its notice. This website uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.
- **Our use:** the taglines, summaries and studios appear only as hints in the Box Office Game, credited to TMDB.

### Inflation: U.S. Bureau of Labor Statistics
- **What:** Consumer Price Index for All Urban Consumers (CPI-U), U.S. city average, all items, not seasonally adjusted (series CUUR0000SA0).
- **How:** we read the series from the BLS Public Data API (https://api.bls.gov) once a week.
- **Terms:** BLS data is in the public domain (https://www.bls.gov/opub/copyright-information.htm). Source: U.S. Bureau of Labor Statistics. BLS has not reviewed or endorsed our inflation-adjusted figures.

### Average ticket prices and pre-1982 totals: hand-curated
- **What:** annual average US ticket prices and lifetime totals for major pre-1982 films, transcribed from published sources. Each row in `data/manual/` cites its source (publication with date and page, or a URL).
- **Ticket prices:** the National Association of Theatre Owners' (NATO, now Cinema United) table of annual average U.S. ticket prices, as archived by the Wayback Machine, and the Cinema Foundation's *State of the Cinema Industry* report (March 2023) for 2022, cited through Fortune's report of it (https://fortune.com/2023/03/10/pandemic-2000-movie-screens-closed/). These are published facts; we don't reproduce the publications.
- Years without a sourced ticket price are interpolated between sourced years by the build, and years after the last one are estimated from it by the Consumer Price Index (CPI-U, from BLS); both are flagged on the site.
- **Pre-1982 totals:** grosses from Box Office Mojo's film release summaries and film summary pages, and lifetime estimated admissions from its all-time chart of estimated tickets, as archived by the Wayback Machine. The release summaries also tell us which re-issues belong to which film, and a run's final total where the weekly charts stop before the run ended (E.T.'s 1982 and 1985 runs, for one): the rest counts from the weekend after its last chart, and the film's page says so. We use the figures only, cited to the archived page; we don't reproduce the pages. For an older film that came back to our charts with no such total, the build reads the Original Release row of its Box Office Mojo title page, archived, and uses the domestic figure when the page dates that release in the US before 1982 and the film opened in 1948 or later (the first year with an average ticket price to count its tickets by); the film's page cites the capture. A film with neither can take Variety's figure for its rentals as its baseline, from Variety's all-time list or its list of the year the film came out (see below), marked as rentals. A film with none of these counts only its runs since 1982, and its page says so. Totals that include a pre-1982 baseline are flagged on the site.

### Pre-1982 all-time lists: Variety, via the Media History Digital Library
- **What:** Variety's list of the all-time top-grossing films from its anniversary issue of January 5, 1955: rank, title, distributor, year, and figure for 124 films, and the same for its whole lists of January 5, 1949 (64 films), January 18, 1950 (70 films), January 17, 1951 (78 films), January 9, 1952 (88 films), January 21, 1953 (95 films) and January 13, 1954 (106 films). The figures are distributor rentals (the distributors' share of U.S. and Canadian box office), not box office grosses, and every row is marked as a rental. They're typed in by hand in `data/manual/trade_alltime_lists.csv`, each row citing the issue, the page, and the scan. The site shows the lists as printed on its Old all-time lists page (`/lists`), with each row's citation, a film's place on them on the film's page, and each list's #1 on the Every #1 page (`/champions`). Each title is matched to a Wikidata film by the build, so the films we have pages for can be linked; the figures are never mixed with grosses. Before 1982, when our weekend charts begin, the leaderboard and the film pages rank films by these rentals on their own, marked as rentals.
- **How:** read on Lantern (https://lantern.mediahist.org), the Media History Digital Library's search site, and in the same scans at the Internet Archive, which holds them. A few weeks of Variety's weekly survey (September 1959 to February 1960, which the library doesn't hold) are read from the Internet Archive's own scans of the same issues. The data build fetches nothing from either.
- **Terms:** the Media History Digital Library's Rights and Reuse page (https://mediahist.org/about/rights.php) says its collections are free to view, download, and in most cases reuse, and that the trade papers it holds from before 1964 are in the public domain because their copyrights weren't renewed. It asks that its files not be rehosted (we keep none) and for the credit line below.
- **Credit:** Courtesy of the Media History Digital Library.
- **Our use:** we publish the figures with their citations. We don't reproduce the scans or Variety's text.
- **Weekly #1s:** from the same scans, the film Variety's weekly *National Boxoffice Survey* named #1 in each issue from April 1946 to April 1964, with its distributor, the headline's few words for it, and the page, typed in by hand in `data/manual/weekly_number_ones.csv`, each row citing the issue, page and scan. They're shown on the site's Weekly #1s page (`/number-ones`) and on film pages. The survey printed no national figure, so there are none here.

### Pre-1982 all-time lists: Variety, via World Radio History
- **What:** Variety's all-time list from its January anniversary issue of each year from 1956 to 1980, with rank, title, distributor, year, and figure as printed: the whole lists of January 4, 1956 (150 films), January 9, 1957 (168 films), January 8, 1958 (183 films), January 7, 1959 (196 films), January 6, 1960 (211 films), January 4, 1961 (226 films), January 10, 1962 (246 films), January 9, 1963 (264 films), January 8, 1964 (291 films), January 6, 1965 (291 films), January 5, 1966 (338 films), January 4, 1967 (367 films), January 3, 1968 (402 films), January 8, 1969 (438 films), January 7, 1970 (469 films), January 6, 1971 (511 films), January 5, 1972 (547 films), January 3, 1973 (576 films), January 9, 1974 (612 films), January 8, 1975 (653 films), January 7, 1976 (688 films), January 5, 1977 (739 films), January 4, 1978 (806 films), January 3, 1979 (879 films) and January 9, 1980 (955 films). The figures are distributor rentals (U.S. and Canada), not box office grosses, and every row is marked as a rental. They're typed in by hand in `data/manual/trade_alltime_lists.csv`, each row citing the issue, the page, and the scan, and shown on the site the same way as the Media History Digital Library's lists above. From the same scans, and from the Media History Digital Library's, we also take single figures from Variety's lists of each year's big films (Top Grossers of 1950, 1952 and 1958, 1954 Boxoffice Champs, Big Rental Pictures of 1962 to 1965, Big Rental Films of 1968 to 1978): the rentals of an older film that came back to our charts with no other figure for its first run, as its pre-1982 baseline, cited to the issue, page and scan.
- **How:** read in the scans of the issues at World Radio History (https://www.worldradiohistory.com/), a free online library of old broadcasting and entertainment trade papers. The data build fetches nothing from it.
- **Terms:** its notices page (https://www.worldradiohistory.com/Site-Notices.htm) says the site works like a library and asks that its contents not be resold or redistributed. We do neither: we keep none of its files, and each row links to the scan it was read from. Variety's issues from 1964 on may still be under copyright. What we publish from them is figures, which are facts: the top of each all-time list, and single films' figures from the yearly lists.
- **Our use:** we publish the figures with their citations. We don't reproduce the scans or Variety's text.

### Studio renames: Variety
- **What:** the fact that a studio changed its name (Twentieth Century Fox to 20th Century Studios, Lions Gate to Lionsgate), so the studio totals count both names as one company. Each rename is a row in `data/manual/distributor_groups.csv` citing the article, its date, and the Wayback Machine's copy of it where there is one. The other rows there cite archived Box Office Mojo pages (see above).
- **How:** read in the Wayback Machine's copies of Variety's news articles, or on variety.com for one the Wayback Machine doesn't have. The data build fetches nothing from Variety.
- **Our use:** we publish only which names count together, with the citation. We don't reproduce Variety's text.

### Opening days of films with no weekend chart: the AFI Catalog, Turner Classic Movies and newspaper reviews
- **What:** the US opening day of a film on Box Office Mojo's old yearly charts that never reached a weekend chart, where the chart gives no opening day and the film's own page gives only a year or a month (36 films, 1982–2014). Each is a row in `data/manual/uncharted_open_dates.csv` citing where the date is printed: the American Film Institute's AFI Catalog of Feature Films entry for the film (its Release Date and Premiere Information), Turner Classic Movies' page for the film (its "Released in United States" notes), or The New York Times' review of it on the day it opened ("opens today at..."), read in the Wayback Machine's copy of the page. The film's page shows the date with the citation.
- **How:** read by hand in the Wayback Machine's copies. The data build fetches nothing from the AFI, Turner Classic Movies or the newspaper.
- **Our use:** we publish only the date, with the citation. We don't reproduce the catalog entries, the film pages or the reviews.

## Our own calculations
Inflation-adjusted dollars, estimated admissions, all-time ranks "as of" a date, and career totals are BoxOfficeBozo's own calculations from the sources above. They're estimates, they may contain errors, and they are not official figures from any source. The site's About page explains the method.

## No warranty
The data is provided as is, without warranty of any kind, for entertainment and research.

## Takedown and correction requests
If you hold rights in material used here and want it removed, or you've spotted an error:
- Open an issue with the **Takedown or correction request** template: https://github.com/euskali/BoxOfficeBozo/issues/new?template=takedown.md
- Or contact the maintainer through their GitHub profile: https://github.com/euskali

We respond promptly. Accepted takedowns are removed from the repository and from the next site build, and the material is excluded from future builds. Formal copyright notices can also go to GitHub under its DMCA Takedown Policy (https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy).

## Code license
The code is GPL-3.0. That license doesn't cover third-party data, which keeps its sources' terms.
