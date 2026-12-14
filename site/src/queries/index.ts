// The site's SQL lives in plain .sql files so the browser (DuckDB-WASM) and the Python tests
// (etl/boffo_etl/queries.py) run the same text. Parameters are positional ($1, $2, ...), in the
// order each file's header documents; these builders and the Python wrappers keep that order.
import blankCheckFilmsSql from './blank_check_films.sql?raw'
import blankCheckMarksSql from './blank_check_marks.sql?raw'
import browseFilmsSql from './browse_films.sql?raw'
import championsSql from './champions.sql?raw'
import checksMissingWeekendsSql from './checks_missing_weekends.sql?raw'
import checksSummarySql from './checks_summary.sql?raw'
import checksTotalsBackwardSql from './checks_totals_backward.sql?raw'
import checksUnmatchedSql from './checks_unmatched.sql?raw'
import companyFilmsSql from './company_films.sql?raw'
import companySql from './company.sql?raw'
import companyTotalsSql from './company_totals.sql?raw'
import cpiFactorSql from './cpi_factor.sql?raw'
import dayChartSql from './day_chart.sql?raw'
import filmCompaniesSql from './film_companies.sql?raw'
import filmGenresSql from './film_genres.sql?raw'
import filmCreditsSql from './film_credits.sql?raw'
import filmDaysSql from './film_days.sql?raw'
import filmIntlMarketsSql from './film_intl_markets.sql?raw'
import filmIntlWeekendsSql from './film_intl_weekends.sql?raw'
import filmFranchisesSql from './film_franchises.sql?raw'
import filmRecordsSql from './film_records.sql?raw'
import theaterGapsSql from './theater_gaps.sql?raw'
import filmRankTimelineSql from './film_rank_timeline.sql?raw'
import filmRentalStepsSql from './film_rental_steps.sql?raw'
import filmRentalTimelineSql from './film_rental_timeline.sql?raw'
import filmReleasesSql from './film_releases.sql?raw'
import filmSql from './film.sql?raw'
import filmTradeListsSql from './film_trade_lists.sql?raw'
import filmWeekendsSql from './film_weekends.sql?raw'
import filmWeeklyOnesSql from './film_weekly_ones.sql?raw'
import filmographySql from './filmography.sql?raw'
import franchiseFilmsSql from './franchise_films.sql?raw'
import franchiseSql from './franchise.sql?raw'
import franchiseTotalsSql from './franchise_totals.sql?raw'
import gameSql from './game.sql?raw'
import genreFilmsSql from './genre_films.sql?raw'
import genreSql from './genre.sql?raw'
import genreTotalsSql from './genre_totals.sql?raw'
import latestDateSql from './latest_date.sql?raw'
import leaderboardSql from './leaderboard.sql?raw'
import listChampionsSql from './list_champions.sql?raw'
import personSql from './person.sql?raw'
import personTotalsSql from './person_totals.sql?raw'
import recordEntriesSql from './record_entries.sql?raw'
import recordsSql from './records.sql?raw'
import rentalsLeaderboardSql from './rentals_leaderboard.sql?raw'
import searchIndexSql from './search_index.sql?raw'
import searchSql from './search.sql?raw'
import showdownSql from './showdown.sql?raw'
import studioReleasesSql from './studio_releases.sql?raw'
import studioSql from './studio.sql?raw'
import studioTotalsSql from './studio_totals.sql?raw'
import tradeListSql from './trade_list.sql?raw'
import tradeListsSql from './trade_lists.sql?raw'
import weekendChartSql from './weekend_chart.sql?raw'
import weeklyOnesSql from './weekly_ones.sql?raw'
import weeklyOnesYearsSql from './weekly_ones_years.sql?raw'
import worldwideAlltimeSql from './worldwide_alltime.sql?raw'
import worldwideFilmSql from './worldwide_film.sql?raw'
import worldwideYearSql from './worldwide_year.sql?raw'
import worldwideYearsSql from './worldwide_years.sql?raw'
import optionalTables from './optional_tables.json'

export type Measure = 'nominal' | 'cpi' | 'admissions'
export type Role = 'director' | 'actor'
export type Param = string | number | boolean | null

/** The Parquet tables the site loads (public/data/<name>.parquet), under these names. */
export const TABLES = [
  'titles',
  'releases',
  'snapshots',
  'title_cume',
  'credits',
  'people',
  'cpi',
  'blank_check',
  'film_info',
  'worldwide',
  'trade_lists',
  'release_cume',
  'studios',
  'companies',
  'title_companies',
  'genres',
  'title_genres',
  'franchises',
  'title_franchises',
  'ticket_prices',
  'daily',
  'weekly_ones',
  'intl_markets',
  'intl_weekends',
] as const
export type TableName = (typeof TABLES)[number]

/**
 * Tables a build may not have published (the Blank Check wiki, TMDB, the archived worldwide charts, the
 * production companies, the franchises or the daily grosses couldn't be read yet, or the data predates them):
 * when the manifest doesn't list one, it's created empty with these columns (optional_tables.json).
 */
export const OPTIONAL_TABLES: Partial<Record<TableName, string>> = optionalTables.tables

/** Tables built in the browser from loaded ones, by running a .sql file once. */
export const DERIVED = {
  search_index: { sql: searchIndexSql, from: ['titles', 'title_cume', 'people', 'credits'] as TableName[] },
  record_entries: { sql: recordEntriesSql, from: ['titles', 'releases', 'snapshots', 'daily', 'cpi', 'ticket_prices'] as TableName[] },
} as const
export type DerivedName = keyof typeof DERIVED

export interface Query {
  name: string
  sql: string
  params: Param[]
  /** What the query reads, so the site loads only those tables first. */
  tables: readonly (TableName | DerivedName)[]
}

export const MEASURES: readonly Measure[] = ['nominal', 'cpi', 'admissions']
/**
 * The actor rollup rule (person_totals.sql): an actor counts for the films whose Wikipedia
 * Starring list names them, and for a film with no Starring list, its top FALLBACK_BILLED billed.
 */
export const FALLBACK_BILLED = 10

/** A date as the queries take it: 'YYYY-MM-DD'. */
export type Day = string

export function leaderboard(o: {
  asOf: Day
  measure: Measure
  limit?: number
  offset?: number
  fromYear?: number | null
  toYear?: number | null
  titleId?: string | null
  compareTo?: Day | null
  /** Leave out the films whose totals include pre-1982 film rentals (the ‡ films). */
  rentalsOut?: boolean
}): Query {
  return {
    name: 'leaderboard',
    sql: leaderboardSql,
    params: [
      o.asOf,
      o.measure,
      o.limit ?? 100,
      o.offset ?? 0,
      o.fromYear ?? null,
      o.toYear ?? null,
      o.titleId ?? null,
      o.compareTo ?? null,
      o.rentalsOut ?? false,
    ],
    tables: ['title_cume', 'titles'],
  }
}

/**
 * The all-time quiz's answers: the leaderboard's top `size` on a date (leaderboard.sql), and a few
 * rows past it, so films tied for the last place come too (lib/quiz.ts answersOf keeps the ranks
 * within `size`).
 */
export function quizAnswers(o: { asOf: Day; measure: Measure; size: number }): Query {
  return leaderboard({ asOf: o.asOf, measure: o.measure, limit: o.size + QUIZ_TIE_ROOM })
}

/** How many rows past the quiz's last place quizAnswers reads, for ties. */
export const QUIZ_TIE_ROOM = 10

/** A film's all-time rank on a date (leaderboard.sql, one title), for a quiz guess that missed. */
export function quizGuessRank(o: { asOf: Day; measure: Measure; titleId: string }): Query {
  return leaderboard({ asOf: o.asOf, measure: o.measure, titleId: o.titleId, limit: 1 })
}

/** Every film that was #1 all time by a measure, and when it took over (champions.sql). */
export function champions(o: { measure: Measure; fromYear?: number | null; toYear?: number | null }): Query {
  return {
    name: 'champions',
    sql: championsSql,
    params: [o.measure, o.fromYear ?? null, o.toYear ?? null],
    tables: ['title_cume', 'titles'],
  }
}

export function latestDate(): Query {
  return { name: 'latest_date', sql: latestDateSql, params: [], tables: ['title_cume'] }
}

/** Several films' running totals week by week from their first chart (showdown.sql). */
export function showdown(o: { titleIds: readonly string[]; measure: Measure }): Query {
  return { name: 'showdown', sql: showdownSql, params: [o.titleIds.join(','), o.measure], tables: ['title_cume', 'titles'] }
}

export function filmRankTimeline(o: { titleId: string; measure: Measure }): Query {
  return {
    name: 'film_rank_timeline',
    sql: filmRankTimelineSql,
    params: [o.titleId, o.measure],
    tables: ['title_cume'],
  }
}

export function personTotals(o: {
  asOf: Day
  role: Role
  measure: Measure
  fallbackBilled?: number
  limit?: number
  offset?: number
  personId?: string | null
}): Query {
  return {
    name: 'person_totals',
    sql: personTotalsSql,
    params: [o.asOf, o.role, o.measure, o.fallbackBilled ?? FALLBACK_BILLED, o.limit ?? 100, o.offset ?? 0, o.personId ?? null],
    tables: ['title_cume', 'titles', 'credits', 'people'],
  }
}

/** One person's rank and career total among everyone in that role (person_totals.sql, filtered). */
export function personRank(o: { personId: string; asOf: Day; role: Role; measure: Measure; fallbackBilled?: number }): Query {
  return personTotals({ ...o, limit: 1, offset: 0 })
}

/** Studios ranked by their releases' totals on a date (studio_totals.sql). */
export function studioTotals(o: {
  asOf: Day
  measure: Measure
  limit?: number
  offset?: number
  studioId?: string | null
}): Query {
  return {
    name: 'studio_totals',
    sql: studioTotalsSql,
    params: [o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0, o.studioId ?? null],
    tables: ['release_cume', 'releases', 'studios'],
  }
}

/** One studio's rank and total among all studios (studio_totals.sql, filtered). */
export function studioRank(o: { studioId: string; asOf: Day; measure: Measure }): Query {
  return studioTotals({ ...o, limit: 1, offset: 0 })
}

/** A studio and the distributor names it charted under (studio.sql). */
export function studio(o: { studioId: string }): Query {
  return { name: 'studio', sql: studioSql, params: [o.studioId], tables: ['studios', 'releases'] }
}

/** A studio's releases with their totals on a date, biggest first (studio_releases.sql). */
export function studioReleases(o: { studioId: string; asOf: Day; measure: Measure; limit?: number; offset?: number }): Query {
  return {
    name: 'studio_releases',
    sql: studioReleasesSql,
    params: [o.studioId, o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0],
    tables: ['release_cume', 'releases', 'studios', 'titles'],
  }
}

/** Production companies ranked by their films' totals on a date (company_totals.sql). */
export function companyTotals(o: {
  asOf: Day
  measure: Measure
  limit?: number
  offset?: number
  companyId?: string | null
}): Query {
  return {
    name: 'company_totals',
    sql: companyTotalsSql,
    params: [o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0, o.companyId ?? null],
    tables: ['title_cume', 'titles', 'title_companies', 'companies'],
  }
}

/** One production company's rank and total among all of them (company_totals.sql, filtered). */
export function companyRank(o: { companyId: string; asOf: Day; measure: Measure }): Query {
  return companyTotals({ ...o, limit: 1, offset: 0 })
}

/** A production company and how many films it's credited on, then its namesakes (company.sql). */
export function company(o: { companyId: string }): Query {
  return { name: 'company', sql: companySql, params: [o.companyId], tables: ['companies', 'title_companies', 'titles'] }
}

/** A production company's films with their totals on a date, biggest first (company_films.sql). */
export function companyFilms(o: { companyId: string; asOf: Day; measure: Measure; limit?: number; offset?: number }): Query {
  return {
    name: 'company_films',
    sql: companyFilmsSql,
    params: [o.companyId, o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0],
    tables: ['title_cume', 'titles', 'title_companies'],
  }
}

/** Genres ranked by their films' totals on a date (genre_totals.sql). */
export function genreTotals(o: {
  asOf: Day
  measure: Measure
  limit?: number
  offset?: number
  genreId?: string | null
}): Query {
  return {
    name: 'genre_totals',
    sql: genreTotalsSql,
    params: [o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0, o.genreId ?? null],
    tables: ['title_cume', 'titles', 'title_genres', 'genres'],
  }
}

/** One genre's rank and total among all of them (genre_totals.sql, filtered). */
export function genreRank(o: { genreId: string; asOf: Day; measure: Measure }): Query {
  return genreTotals({ ...o, limit: 1, offset: 0 })
}

/** A genre and how many films have it (genre.sql). */
export function genre(o: { genreId: string }): Query {
  return { name: 'genre', sql: genreSql, params: [o.genreId], tables: ['genres', 'title_genres', 'titles'] }
}

/** A genre's films with their totals on a date, biggest first (genre_films.sql). */
export function genreFilms(o: { genreId: string; asOf: Day; measure: Measure; limit?: number; offset?: number }): Query {
  return {
    name: 'genre_films',
    sql: genreFilmsSql,
    params: [o.genreId, o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0],
    tables: ['title_cume', 'titles', 'title_genres'],
  }
}

/** Franchises ranked by their films' totals on a date, once two have opened (franchise_totals.sql). */
export function franchiseTotals(o: {
  asOf: Day
  measure: Measure
  limit?: number
  offset?: number
  franchiseId?: string | null
}): Query {
  return {
    name: 'franchise_totals',
    sql: franchiseTotalsSql,
    params: [o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0, o.franchiseId ?? null],
    tables: ['title_cume', 'titles', 'title_franchises', 'franchises'],
  }
}

/** One franchise's rank and total among all of them (franchise_totals.sql, filtered). */
export function franchiseRank(o: { franchiseId: string; asOf: Day; measure: Measure }): Query {
  return franchiseTotals({ ...o, limit: 1, offset: 0 })
}

/** A franchise and how many films are in it, then its namesakes (franchise.sql). */
export function franchise(o: { franchiseId: string }): Query {
  return {
    name: 'franchise',
    sql: franchiseSql,
    params: [o.franchiseId],
    tables: ['franchises', 'title_franchises', 'titles'],
  }
}

/** A franchise's films with their totals on a date, biggest first (franchise_films.sql). */
export function franchiseFilms(o: {
  franchiseId: string
  asOf: Day
  measure: Measure
  limit?: number
  offset?: number
}): Query {
  return {
    name: 'franchise_films',
    sql: franchiseFilmsSql,
    params: [o.franchiseId, o.asOf, o.measure, o.limit ?? 100, o.offset ?? 0],
    tables: ['title_cume', 'titles', 'title_franchises'],
  }
}

export function weekendChart(o: { onDate: Day }): Query {
  return {
    name: 'weekend_chart',
    sql: weekendChartSql,
    params: [o.onDate],
    tables: ['snapshots', 'releases', 'titles', 'studios'],
  }
}

/**
 * One day's chart from the daily grosses, biggest first (day_chart.sql): a day with no figures snaps
 * back to the latest one before it, a date before the first forward to the first. No date (null) is
 * the latest full day: the days after it have fewer films until their pages are archived again.
 */
export function dayChart(o: { onDate: Day | null }): Query {
  return {
    name: 'day_chart',
    sql: dayChartSql,
    params: [o.onDate ?? null],
    tables: ['daily', 'releases', 'titles', 'studios'],
  }
}

/** A film's daily grosses, every release that has them, oldest first (film_days.sql). */
export function filmDays(o: { titleId: string }): Query {
  return { name: 'film_days', sql: filmDaysSql, params: [o.titleId], tables: ['daily', 'releases'] }
}

// Overseas grosses, from the old Box Office Mojo site's Foreign tabs as the Wayback Machine archived them.

/** A film's overseas run, weekend by weekend, every release that has one, oldest first (film_intl_weekends.sql). */
export function filmIntlWeekends(o: { titleId: string }): Query {
  return { name: 'film_intl_weekends', sql: filmIntlWeekendsSql, params: [o.titleId], tables: ['intl_weekends', 'releases'] }
}

/** A film's overseas markets: each release's Foreign total, then its markets, biggest first (film_intl_markets.sql). */
export function filmIntlMarkets(o: { titleId: string }): Query {
  return { name: 'film_intl_markets', sql: filmIntlMarketsSql, params: [o.titleId], tables: ['intl_markets', 'releases'] }
}

/** Multiply a cume_cpi value (1982-84 dollars) by the result's factor for dollars of onDate's month. */
export function cpiFactor(o: { onDate: Day }): Query {
  return { name: 'cpi_factor', sql: cpiFactorSql, params: [o.onDate], tables: ['cpi'] }
}

export function film(o: { titleId: string }): Query {
  return { name: 'film', sql: filmSql, params: [o.titleId], tables: ['titles', 'title_cume', 'releases', 'studios'] }
}

export function filmCredits(o: { titleId: string }): Query {
  return { name: 'film_credits', sql: filmCreditsSql, params: [o.titleId], tables: ['credits', 'people'] }
}

/** A film's production companies (film_companies.sql). */
export function filmCompanies(o: { titleId: string }): Query {
  return {
    name: 'film_companies',
    sql: filmCompaniesSql,
    params: [o.titleId],
    tables: ['title_companies', 'companies', 'titles'],
  }
}

/** A film's genres (film_genres.sql). */
export function filmGenres(o: { titleId: string }): Query {
  return { name: 'film_genres', sql: filmGenresSql, params: [o.titleId], tables: ['title_genres', 'genres'] }
}

/** The franchises a film is in, the biggest first (film_franchises.sql). */
export function filmFranchises(o: { titleId: string }): Query {
  return {
    name: 'film_franchises',
    sql: filmFranchisesSql,
    params: [o.titleId],
    tables: ['title_franchises', 'franchises', 'titles'],
  }
}

export function filmReleases(o: { titleId: string }): Query {
  return {
    name: 'film_releases',
    sql: filmReleasesSql,
    params: [o.titleId],
    tables: ['releases', 'snapshots', 'studios'],
  }
}

export function filmWeekends(o: { titleId: string }): Query {
  return { name: 'film_weekends', sql: filmWeekendsSql, params: [o.titleId], tables: ['snapshots', 'releases'] }
}

export function person(o: { personId: string }): Query {
  return { name: 'person', sql: personSql, params: [o.personId], tables: ['people', 'credits'] }
}

export function filmography(o: { personId: string; asOf: Day; measure: Measure; fallbackBilled?: number }): Query {
  return {
    name: 'filmography',
    sql: filmographySql,
    params: [o.personId, o.asOf, o.measure, o.fallbackBilled ?? FALLBACK_BILLED],
    tables: ['credits', 'titles', 'title_cume'],
  }
}

export function browseFilms(o: { letter: string; limit?: number; offset?: number }): Query {
  return {
    name: 'browse_films',
    sql: browseFilmsSql,
    params: [o.letter, o.limit ?? 100, o.offset ?? 0],
    tables: ['titles', 'title_cume'],
  }
}

export function search(o: { text: string; limit?: number }): Query {
  return { name: 'search', sql: searchSql, params: [o.text, o.limit ?? 8], tables: ['search_index'] }
}

// The Data checks page (/about/checks).

export function checksSummary(): Query {
  return { name: 'checks_summary', sql: checksSummarySql, params: [], tables: ['snapshots', 'releases'] }
}

export function checksMissingWeekends(): Query {
  return { name: 'checks_missing_weekends', sql: checksMissingWeekendsSql, params: [], tables: ['snapshots'] }
}

export function checksTotalsBackward(): Query {
  return {
    name: 'checks_totals_backward',
    sql: checksTotalsBackwardSql,
    params: [],
    tables: ['snapshots', 'releases', 'titles'],
  }
}

export function checksUnmatched(o: { limit?: number } = {}): Query {
  return {
    name: 'checks_unmatched',
    sql: checksUnmatchedSql,
    params: [o.limit ?? 100],
    tables: ['releases', 'snapshots'],
  }
}

// Blank Check mode and the Box Office Game.

/** Every episode on the Blank Check wiki's list, with the film it matched and its opening weekend. */
export function blankCheckFilms(): Query {
  return {
    name: 'blank_check_films',
    sql: blankCheckFilmsSql,
    params: [],
    tables: ['blank_check', 'titles', 'releases', 'snapshots', 'title_cume'],
  }
}

/** The covered films' episodes, for marking them in Blank Check mode. */
export function blankCheckMarks(): Query {
  return { name: 'blank_check_marks', sql: blankCheckMarksSql, params: [], tables: ['blank_check'] }
}

/**
 * The Box Office Game: the top of a film's opening weekend chart (or of the weekend on or before
 * onDate). With no film, the weekend on or before onDate.
 */
export function game(o: { titleId: string | null; onDate?: Day | null; topN?: number }): Query {
  return {
    name: 'game',
    sql: gameSql,
    params: [o.titleId, o.onDate ?? null, o.topN ?? GAME_TOP],
    tables: ['snapshots', 'releases', 'titles', 'credits', 'people', 'film_info'],
  }
}

/** The game names the top ten. */
export const GAME_TOP = 10

// Worldwide grosses, from Box Office Mojo's worldwide charts as the Wayback Machine archived them.

/** A film's worldwide rows: the lifetime chart's first, then each yearly chart it's on. */
export function worldwideFilm(o: { titleId: string }): Query {
  return { name: 'worldwide_film', sql: worldwideFilmSql, params: [o.titleId], tables: ['worldwide'] }
}

/** The years that have a worldwide chart, newest first. */
export function worldwideYears(): Query {
  return { name: 'worldwide_years', sql: worldwideYearsSql, params: [], tables: ['worldwide'] }
}

/** One year's worldwide chart, biggest first. */
export function worldwideYear(o: { year: number; limit?: number; offset?: number }): Query {
  return {
    name: 'worldwide_year',
    sql: worldwideYearSql,
    params: [o.year, o.limit ?? WORLDWIDE_PAGE, o.offset ?? 0],
    tables: ['worldwide', 'titles'],
  }
}

/** Worldwide, all time: the lifetime chart's figure, else the sum of a film's yearly charts. */
export function worldwideAlltime(o: { limit?: number; offset?: number } = {}): Query {
  return {
    name: 'worldwide_alltime',
    sql: worldwideAlltimeSql,
    params: [o.limit ?? WORLDWIDE_PAGE, o.offset ?? 0],
    tables: ['worldwide', 'titles'],
  }
}

/** Films a page on /worldwide. */
export const WORLDWIDE_PAGE = 100


// Phase 3: the trade papers' all-time lists, as printed.

/** The all-time lists we've typed in, newest first, with their size and how many films have a page here. */
export function tradeLists(): Query {
  return { name: 'trade_lists', sql: tradeListsSql, params: [], tables: ['trade_lists', 'titles'] }
}

/** One paper's all-time list of one date, by rank, with the films that have a page here. */
export function tradeList(o: { publication: string; listDate: Day }): Query {
  return {
    name: 'trade_list',
    sql: tradeListSql,
    params: [o.publication, o.listDate],
    tables: ['trade_lists', 'titles'],
  }
}

/** The all-time lists a film is on, oldest first, with its rank and figure. */
export function filmTradeLists(titleId: string): Query {
  return { name: 'film_trade_lists', sql: filmTradeListsSql, params: [titleId], tables: ['trade_lists'] }
}

/** The years of the trade papers' weekly #1s before 1982, oldest first (weekly_ones_years.sql). */
export function weeklyOnesYears(): Query {
  return { name: 'weekly_ones_years', sql: weeklyOnesYearsSql, params: [], tables: ['weekly_ones'] }
}

/** One year of weekly #1s, oldest issue first (weekly_ones.sql). */
export function weeklyOnes(year: number): Query {
  return { name: 'weekly_ones', sql: weeklyOnesSql, params: [year], tables: ['weekly_ones', 'titles'] }
}

/** The weeks a film was #1 in the trade papers' weekly surveys (film_weekly_ones.sql). */
export function filmWeeklyOnes(titleId: string): Query {
  return { name: 'film_weekly_ones', sql: filmWeeklyOnesSql, params: [titleId], tables: ['weekly_ones'] }
}

/** The #1 of each trade paper all-time list, oldest first, numbered into runs (list_champions.sql). */
export function listChampions(): Query {
  return { name: 'list_champions', sql: listChampionsSql, params: [], tables: ['trade_lists', 'titles'] }
}

/**
 * Before 1982: every film on the trade papers' lists of film rentals, ranked by its latest figure on
 * a date (rentals_leaderboard.sql). Rentals, never mixed with leaderboard()'s grosses.
 */
export function rentalsLeaderboard(o: {
  asOf: Day
  limit?: number
  offset?: number
  fromYear?: number | null
  toYear?: number | null
  titleId?: string | null
  compareTo?: Day | null
}): Query {
  return {
    name: 'rentals_leaderboard',
    sql: rentalsLeaderboardSql,
    params: [o.asOf, o.limit ?? 100, o.offset ?? 0, o.fromYear ?? null, o.toYear ?? null, o.titleId ?? null, o.compareTo ?? null],
    tables: ['trade_lists', 'titles'],
  }
}

/** A film's all-time rank by film rentals on each list's date before 1982, where it changes. */
export function filmRentalTimeline(titleId: string): Query {
  return { name: 'film_rental_timeline', sql: filmRentalTimelineSql, params: [titleId], tables: ['trade_lists'] }
}

/** How a film's rentals grew before 1982: each list that prints a new figure for it. */
export function filmRentalSteps(titleId: string): Query {
  return { name: 'film_rental_steps', sql: filmRentalStepsSql, params: [titleId], tables: ['trade_lists'] }
}

/** A record chart's key in record_entries.sql. */
export type RecordChart =
  | 'opening'
  | 'weekend'
  | 'widest_opening'
  | 'widest'
  | 'opening_avg'
  | 'weekend_avg'
  | 'second_drop'
  | 'fastest'
  | 'slowest'
  | 'opening_day'
  | 'opening_week'
  | 'single_day'
  | 'day_of_week'
  | 'fastest_days'

/** One record chart as it stood on a date, ranked (records.sql). */
export function records(o: {
  asOf: Day
  measure: Measure
  chart: RecordChart
  opt?: string | null
  mpaa?: string | null
  month?: number | null
  season?: string | null
  limit?: number
  offset?: number
  titleId?: string | null
}): Query {
  return {
    name: 'records',
    sql: recordsSql,
    params: [
      o.asOf,
      o.measure,
      o.chart,
      o.opt ?? null,
      o.mpaa ?? null,
      o.month ?? null,
      o.season ?? null,
      o.limit ?? 100,
      o.offset ?? 0,
      o.titleId ?? null,
    ],
    tables: ['record_entries', 'titles', 'releases'],
  }
}

/** A film's places on every record chart on a date (film_records.sql). */
export function filmRecords(o: { titleId: string; asOf: Day; measure: Measure }): Query {
  return {
    name: 'film_records',
    sql: filmRecordsSql,
    params: [o.titleId, o.asOf, o.measure],
    tables: ['record_entries', 'releases'],
  }
}

/** How many 1982-2016 weekends the theater record charts leave out, the first and the last (theater_gaps.sql). */
export function theaterGaps(): Query {
  return { name: 'theater_gaps', sql: theaterGapsSql, params: [], tables: ['snapshots'] }
}
