// @vitest-environment node
// The shared site SQL, run in DuckDB-WASM (Node build) on the same synthetic fixture that
// etl/tests/test_queries.py runs in Python duckdb. Expected values: testdata/fixture.sql's header.
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type { DuckDBBindings, DuckDBConnection } from '@duckdb/duckdb-wasm/blocking'
import { toRows, type Row } from '../db/rows'
import engine from './engine.json'
import pkg from '../../package.json'
import {
  blankCheckFilms,
  blankCheckMarks,
  browseFilms,
  champions,
  checksMissingWeekends,
  checksSummary,
  checksTotalsBackward,
  checksUnmatched,
  company,
  companyFilms,
  companyRank,
  companyTotals,
  cpiFactor,
  DERIVED,
  film,
  filmCompanies,
  filmCredits,
  filmFranchises,
  filmGenres,
  filmography,
  filmRankTimeline,
  filmReleases,
  filmRentalSteps,
  filmRentalTimeline,
  filmTradeLists,
  filmWeekends,
  filmWeeklyOnes,
  franchise,
  franchiseFilms,
  franchiseRank,
  franchiseTotals,
  game,
  genre,
  genreFilms,
  genreRank,
  genreTotals,
  latestDate,
  leaderboard,
  MEASURES,
  person,
  personRank,
  personTotals,
  QUIZ_TIE_ROOM,
  quizAnswers,
  quizGuessRank,
  rentalsLeaderboard,
  search,
  listChampions,
  studio,
  studioRank,
  studioReleases,
  studioTotals,
  tradeList,
  tradeLists,
  weekendChart,
  weeklyOnes,
  weeklyOnesYears,
  worldwideAlltime,
  worldwideFilm,
  worldwideYear,
  worldwideYears,
  type Measure,
  type Query,
} from './index'
import { answersOf } from '../lib/quiz'

const here = path.dirname(fileURLToPath(import.meta.url))
const require = createRequire(import.meta.url)

let db: DuckDBBindings
let conn: DuckDBConnection

beforeAll(async () => {
  const duckdb = await import('@duckdb/duckdb-wasm/blocking')
  const dist = path.dirname(require.resolve('@duckdb/duckdb-wasm/dist/duckdb-node-blocking.cjs'))
  const bundles = {
    mvp: { mainModule: path.join(dist, 'duckdb-mvp.wasm'), mainWorker: path.join(dist, 'duckdb-node-mvp.worker.cjs') },
    eh: { mainModule: path.join(dist, 'duckdb-eh.wasm'), mainWorker: path.join(dist, 'duckdb-node-eh.worker.cjs') },
  }
  db = await duckdb.createDuckDB(bundles, new duckdb.VoidLogger(), duckdb.NODE_RUNTIME)
  await db.instantiate(() => {})
  conn = db.connect()
  conn.query(readFileSync(path.join(here, 'testdata', 'fixture.sql'), 'utf8'))
}, 60_000)

afterAll(() => {
  conn?.close()
})

function run(q: Query): Row[] {
  const stmt = conn.prepare(q.sql)
  try {
    return toRows(stmt.query(...q.params))
  } finally {
    stmt.close()
  }
}

const pick = (rows: Row[], ...keys: string[]) => rows.map((r) => keys.map((k) => r[k]))

describe('engine', () => {
  it('is the version engine.json pins, for the duckdb-wasm package.json pins', () => {
    expect(pkg.dependencies['@duckdb/duckdb-wasm']).toBe(engine['duckdb-wasm'])
    expect(toRows(conn.query('SELECT version() AS v'))[0]?.v).toBe(engine.engine)
  })
})

describe('champions', () => {
  it("lists each film that was the leaderboard's #1 and when it took over", () => {
    expect(pick(run(champions({ measure: 'nominal' })), 'took_over', 'title_id', 'value', 'until', 'passed_id')).toEqual([
      ['1982-01-01', 'test_echo', 250, '1990-01-14', null],
      ['1990-01-14', 'test_alpha', 300, '1991-01-13', 'test_echo'],
      ['1991-01-13', 'test_bravo', 400, '1995-06-04', 'test_alpha'],
      ['1995-06-04', 'test_delta', 1000, null, 'test_bravo'],
    ])
    // foxtrot's CPI total goes missing on 1993-01-10, and there's no #1 until delta
    expect(pick(run(champions({ measure: 'cpi', fromYear: 1993 })), 'took_over', 'title_id', 'until')).toEqual([
      ['1993-01-03', 'test_foxtrot', '1993-01-10'],
      ['1995-06-04', 'test_delta', null],
    ])
  })
})

describe('leaderboard', () => {
  it('ranks each title by its latest total on or before the date', () => {
    expect(pick(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal' })), 'title_id', 'rank', 'value')).toEqual([
      ['test_delta', 1, 1000],
      ['test_bravo', 2, 400],
      ['test_alpha', 3, 300],
      ['test_charlie', 3, 300],
      ['test_echo', 5, 250],
      ['test_foxtrot', 6, 120],
    ])
    // foxtrot's latest row is unpriced, so it has no CPI value from then on (arg_max_null, not arg_max)
    expect(run(leaderboard({ asOf: '1993-01-10', measure: 'cpi', titleId: 'test_foxtrot' }))).toEqual([])
    expect(run(leaderboard({ asOf: '1981-12-31', measure: 'nominal' }))).toEqual([])
  })

  it('filters, pages and keeps all-time ranks', () => {
    expect(pick(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', fromYear: 1991 })), 'title_id', 'rank', 'all_time_rank')).toEqual([
      ['test_delta', 1, 1],
      ['test_bravo', 2, 2],
      ['test_charlie', 3, 3],
      ['test_foxtrot', 4, 6],
    ])
    const one = run(leaderboard({ asOf: '1991-01-13', measure: 'nominal', titleId: 'test_charlie' }))
    expect(pick(one, 'rank', 'all_time_rank', 'matching', 'last_change')).toEqual([[1, 2, 1, '1991-01-13']])
    const page = run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', limit: 2, offset: 2 }))
    expect(pick(page, 'title_id', 'matching')).toEqual([
      ['test_alpha', 6],
      ['test_charlie', 6],
    ])
  })

  it('keeps the baseline flags and rejects an unknown measure', () => {
    const echo = run(leaderboard({ asOf: '1995-06-04', measure: 'admissions' }))[1]
    expect([echo?.title_id, echo?.value, echo?.baseline, echo?.baseline_is_rental]).toEqual(['test_echo', 200, true, true])
    expect(() => run(leaderboard({ asOf: '1995-06-04', measure: 'gross' as never }))).toThrow(/unknown measure/)
  })

  it('leaves out the films whose totals include film rentals, from every rank, and counts them', () => {
    // echo's total is a pre-1982 rentals baseline: out, the films below it move up, in "vs" too
    const out = run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', compareTo: '1991-01-13', rentalsOut: true }))
    expect(pick(out, 'title_id', 'rank', 'all_time_rank', 'prev_rank', 'matching', 'rentals_left_out')).toEqual([
      ['test_delta', 1, 1, null, 5, 1],
      ['test_bravo', 2, 2, 1, 5, 1],
      ['test_alpha', 3, 3, 2, 5, 1],
      ['test_charlie', 3, 3, 2, 5, 1],
      ['test_foxtrot', 5, 5, null, 5, 1],
    ])
    // the count is of the films the year filters would have shown; counted in, nothing is left out
    expect(pick(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', fromYear: 1991, rentalsOut: true })), 'rentals_left_out')[0]).toEqual([0])
    expect(new Set(pick(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal' })), 'rentals_left_out').flat())).toEqual(new Set([0]))
    expect(run(leaderboard({ asOf: '1982-01-01', measure: 'nominal', rentalsOut: true }))).toEqual([])
    expect(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', titleId: 'test_echo', rentalsOut: true }))).toEqual([])
  })
})

describe('the all-time quiz', () => {
  const answers = (asOf: string, size: number, measure: Measure = 'nominal') =>
    answersOf(run(quizAnswers({ asOf, measure, size })), size).map((r) => [r.title_id, r.rank])

  it("asks for the leaderboard's top places on the date, every film tied for the last one included", () => {
    expect(quizAnswers({ asOf: '1995-06-04', measure: 'cpi', size: 5 })).toEqual(
      leaderboard({ asOf: '1995-06-04', measure: 'cpi', limit: 5 + QUIZ_TIE_ROOM }),
    )
    expect(answers('1995-06-04', 5)).toEqual([
      ['test_delta', 1],
      ['test_bravo', 2],
      ['test_alpha', 3],
      ['test_charlie', 3],
      ['test_echo', 5],
    ])
    // alpha and charlie tie for 2nd, so a top 2 has three films; an early date has fewer
    expect(answers('1991-01-13', 2)).toEqual([
      ['test_bravo', 1],
      ['test_alpha', 2],
      ['test_charlie', 2],
    ])
    expect(answers('1990-01-07', 5)).toEqual([
      ['test_echo', 1],
      ['test_alpha', 2],
    ])
    expect(answers('1995-06-04', 2, 'admissions')).toEqual([
      ['test_delta', 1],
      ['test_echo', 2],
    ])
  })

  it("gives a wrong guess's all-time rank on the date, or nothing before its first total", () => {
    expect(pick(run(quizGuessRank({ asOf: '1995-06-04', measure: 'nominal', titleId: 'test_foxtrot' })), 'all_time_rank')).toEqual([[6]])
    expect(run(quizGuessRank({ asOf: '1991-01-13', measure: 'nominal', titleId: 'test_delta' }))).toEqual([])
  })
})

describe('film_rank_timeline', () => {
  it('steps wherever the rank or the value changes', () => {
    expect(pick(run(filmRankTimeline({ titleId: 'test_alpha', measure: 'nominal' })), 'as_of', 'rank', 'value')).toEqual([
      ['1990-01-07', 2, 100],
      ['1990-01-14', 1, 300],
      ['1991-01-13', 2, 300],
      ['1995-06-04', 3, 300],
    ])
    expect(pick(run(filmRankTimeline({ titleId: 'test_foxtrot', measure: 'cpi' })), 'as_of', 'rank', 'value')).toEqual([
      ['1993-01-03', 5, 90],
      ['1993-01-10', null, null],
    ])
  })

  it('agrees with the leaderboard on every date, in every measure', () => {
    const days = toRows(conn.query('SELECT DISTINCT as_of FROM title_cume ORDER BY 1')).map((r) => String(r.as_of))
    for (const measure of MEASURES) {
      for (const titleId of ['test_alpha', 'test_bravo', 'test_charlie', 'test_delta', 'test_echo', 'test_foxtrot']) {
        const steps = run(filmRankTimeline({ titleId, measure }))
        for (const day of days) {
          const board = run(leaderboard({ asOf: day, measure, titleId }))[0]
          const step = steps.filter((s) => String(s.as_of) <= day).at(-1)
          expect(step?.rank ?? null, `${titleId} ${measure} ${day}`).toBe(board?.all_time_rank ?? null)
        }
      }
    }
  })
})

describe('person_totals', () => {
  it('sums every director, and each actor’s films from Starring lists or the top billed', () => {
    expect(pick(run(personTotals({ asOf: '1995-06-04', role: 'director', measure: 'nominal' })), 'person_id', 'rank', 'value', 'titles')).toEqual([
      ['P1', 1, 1600, 3],
      ['P2', 2, 1400, 2],
      ['P3', 3, 250, 1],
    ])
    expect(pick(run(personTotals({ asOf: '1995-06-04', role: 'actor', measure: 'nominal' })), 'person_id', 'value')).toEqual([
      ['P10', 1300],
      ['P11', 700],
      ['P12', 550],
    ])
    // Charlie has no Starring list, so its top N billed count: P12 is 3rd
    expect(pick(run(personTotals({ asOf: '1995-06-04', role: 'actor', measure: 'nominal', fallbackBilled: 2 })), 'person_id', 'value')).toEqual([
      ['P10', 1300],
      ['P11', 700],
      ['P12', 250],
    ])
  })

  it('gives one person their rank among all peers', () => {
    const r = run(personRank({ personId: 'P12', asOf: '1995-06-04', role: 'actor', measure: 'nominal' }))
    expect(pick(r, 'rank', 'value', 'titles', 'peers', 'name')).toEqual([[3, 550, 2, 3, 'Test Actor Twelve']])
  })
})

describe('weekend_chart and cpi_factor', () => {
  it('snaps to the weekend before and shows last week’s rank', () => {
    expect(pick(run(weekendChart({ onDate: '1991-01-16' })), 'weekend_end', 'title_id', 'rank', 'last_rank')).toEqual([
      ['1991-01-13', 'test_charlie', 1, 2],
      ['1991-01-13', 'test_bravo', 2, 1],
    ])
    expect(run(weekendChart({ onDate: '1989-12-31' }))).toEqual([])
  })

  it('converts 1982-84 dollars to a month’s dollars', () => {
    expect(pick(run(cpiFactor({ onDate: '2000-01-01' })), 'month', 'factor', 'is_interpolated')).toEqual([['1995-06-01', 1.525, true]])
  })

  it('gives last week’s gross and the charts either side', () => {
    const rows = run(weekendChart({ onDate: '1991-01-16' }))
    expect(pick(rows, 'title_id', 'weekend_gross', 'last_weekend_gross', 'prev_weekend_end', 'next_weekend_end')).toEqual([
      ['test_charlie', 250, 50, '1991-01-06', '1995-06-04'],
      ['test_bravo', 200, 200, '1991-01-06', '1995-06-04'],
    ])
    expect(pick(run(weekendChart({ onDate: '1995-06-04' })), 'last_rank', 'last_weekend_gross', 'prev_weekend_end', 'next_weekend_end')).toEqual([
      [null, null, '1991-01-13', null],
    ])
  })
})

describe('leaderboard compared with an earlier date', () => {
  it('ranks the earlier date within the same year filters', () => {
    expect(pick(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', compareTo: '1991-01-13' })), 'title_id', 'rank', 'prev_rank')).toEqual([
      ['test_delta', 1, null],
      ['test_bravo', 2, 1],
      ['test_alpha', 3, 2],
      ['test_charlie', 3, 2],
      ['test_echo', 5, 4],
      ['test_foxtrot', 6, null],
    ])
    expect(
      pick(run(leaderboard({ asOf: '1995-06-04', measure: 'nominal', fromYear: 1991, compareTo: '1991-01-13' })), 'title_id', 'prev_rank'),
    ).toEqual([
      ['test_delta', null],
      ['test_bravo', 1],
      ['test_charlie', 2],
      ['test_foxtrot', null],
    ])
    expect(run(latestDate())).toEqual([{ as_of: '1995-06-04' }])
  })
})

describe('film pages', () => {
  it('gives the titles row with its latest totals', () => {
    const alpha = run(film({ titleId: 'test_alpha' }))
    expect(pick(alpha, 'title', 'year', 'release_date', 'distributor', 'first_as_of', 'last_as_of', 'cume_nominal', 'cume_cpi', 'cume_admissions', 'releases', 'weekends')).toEqual([
      ['Test Film Alpha', 1990, '1990-01-05', 'Fictional Pictures', '1990-01-07', '1990-01-14', 300, 450, 150, 1, 2],
    ])
    expect(pick(run(film({ titleId: 'test_foxtrot' })), 'cume_nominal', 'cume_cpi', 'cume_admissions', 'releases')).toEqual([[120, null, null, null]])
    expect(pick(run(film({ titleId: 'test_echo' })), 'baseline', 'baseline_is_rental', 'pre1982_baseline_gross')).toEqual([[true, true, 250]])
    expect(pick(run(film({ titleId: 'test_golf' })), 'title', 'cume_nominal')).toEqual([['The Golf Picture', null]])
    expect(run(film({ titleId: 'no_such_title' }))).toEqual([])
  })

  it("says when a film's total leaves out its runs before 1982", () => {
    // as etl/tests/test_queries.py: Kilo (1971) came back only in 2021; Lima's December 1981 run
    // carried into 1982; Mike (1950) has only a re-issue carried in from December 1981; November
    // (1975) charted one weekend in 2024 on an undated late run, its lifetime total dated 1 Jan 1982.
    // Added for this test alone, then rolled back.
    conn.query('BEGIN TRANSACTION')
    try {
      conn.query(`
        INSERT INTO titles VALUES
          ('test_kilo', NULL, 'Test Film Kilo', 1971, DATE '1971-07-16', NULL, NULL, NULL, NULL, NULL, NULL),
          ('test_lima', NULL, 'Test Film Lima', 1981, DATE '1981-12-04', NULL, NULL, NULL, NULL, NULL, NULL),
          ('test_mike', NULL, 'Test Film Mike', 1950, DATE '1950-02-15', NULL, NULL, NULL, NULL, NULL, NULL),
          ('test_november', NULL, 'Test Film November', 1975, DATE '1975-06-20', NULL, NULL, NULL, NULL, NULL, NULL);
        INSERT INTO releases VALUES
          ('rel_kilo', 'test_kilo', '2021 Re-release', DATE '2021-03-05', 'Test Film Kilo', NULL,
           DATE '2021-03-07', DATE '2021-03-14', 2, true, 'bom_weekend', 'release_page', NULL, NULL),
          ('rel_lima', 'test_lima', NULL, DATE '1981-12-04', 'Test Film Lima', NULL,
           DATE '1982-01-03', DATE '1982-01-10', 2, false, 'stat695', 'p1237', NULL, NULL),
          ('rel_mike', 'test_mike', 'Re-issue', DATE '1981-12-18', 'Test Film Mike', NULL,
           DATE '1982-01-03', DATE '1982-01-10', 2, true, 'stat695', 'p1237', NULL, NULL),
          ('rel_november', 'test_november', NULL, NULL, 'Test Film November', NULL,
           DATE '2024-12-29', DATE '2024-12-29', 1, false, 'bom_weekend', 'release_page', NULL, NULL);
        INSERT INTO title_cume VALUES
          ('test_november', DATE '1982-01-01', 900, 2000.0, 700.0, false),
          ('test_november', DATE '2024-12-29', 905, 2001.0, 700.5, false);`)
      const flag = (id: string) => run(film({ titleId: id }))[0]?.later_runs_only
      expect(
        ['test_kilo', 'test_lima', 'test_mike', 'test_november', 'test_echo', 'test_alpha', 'test_golf'].map(flag),
      ).toEqual([true, false, true, false, null, false, null])
    } finally {
      conn.query('ROLLBACK')
    }
  })

  it('gives the opening weekend its Box Office Game plays, if it has one', () => {
    const opening = (id: string) => run(film({ titleId: id }))[0]?.opening_weekend
    expect(opening('test_alpha')).toBe('1990-01-07')
    expect(opening('test_charlie')).toBe('1991-01-06')
    expect(opening('test_delta')).toBeNull() // only a re-release charted
    expect(opening('test_golf')).toBeNull() // never charted
  })

  it('gives the last chart of its first run, for the time machine', () => {
    const end = (id: string) => run(film({ titleId: id }))[0]?.first_run_end
    expect(end('test_alpha')).toBe('1990-01-14')
    expect(end('test_charlie')).toBe('1991-01-13')
    expect(end('test_delta')).toBeNull() // only a re-release charted
    expect(end('test_golf')).toBeNull() // never charted
  })

  it('lists credits, releases and weekends', () => {
    expect(pick(run(filmCredits({ titleId: 'test_charlie' })), 'role', 'billing', 'person_id')).toEqual([
      ['director', null, 'P1'],
      ['actor', 3, 'P12'],
      ['actor', null, 'P13'],
    ])
    expect(pick(run(filmReleases({ titleId: 'test_delta' })), 'release_id', 'label', 'weekends', 'is_rerelease', 'total_gross', 'final_gross', 'final_source')).toEqual([
      ['rel_delta', 'Special Edition', 1, true, 1000, 1200, 'Test release summary'],
    ])
    expect(pick(run(filmReleases({ titleId: 'test_bravo' })), 'release_id', 'final_gross')).toEqual([['rel_bravo', null]])
    expect(pick(run(filmWeekends({ titleId: 'test_bravo' })), 'weekend_end', 'rank', 'weekend_gross', 'last_weekend_gross', 'total_gross')).toEqual([
      ['1991-01-06', 1, 200, null, 200],
      ['1991-01-13', 2, 200, 200, 400],
    ])
  })
})

describe('person pages', () => {
  it('counts credits by role', () => {
    expect(run(person({ personId: 'P1' }))).toEqual([{ person_id: 'P1', name: 'Test Director One', imdb_id: null, directed: 3, acted: 0 }])
    expect(run(person({ personId: 'P99' }))).toEqual([])
  })

  it('values each film on the date and marks the credits that count', () => {
    const rows = run(filmography({ personId: 'P10', asOf: '1995-06-04', measure: 'nominal' }))
    expect(pick(rows, 'title_id', 'billing', 'counted', 'value', 'all_time_rank')).toEqual([
      ['test_alpha', 1, true, 300, 3],
      ['test_bravo', 5, false, 400, 2],
      ['test_delta', 6, true, 1000, 1],
    ])
    expect(pick(run(filmography({ personId: 'P12', asOf: '1995-06-04', measure: 'cpi' })), 'title_id', 'value', 'all_time_rank', 'baseline', 'baseline_is_rental')).toEqual([
      ['test_echo', 600, 2, true, true],
      ['test_charlie', 270, 5, false, null],
    ])
  })
})

describe('browse and search', () => {
  it('files films by first letter past a leading article', () => {
    expect(pick(run(browseFilms({ letter: 'T', limit: 2, offset: 1 })), 'title_id', 'gross', 'matching')).toEqual([
      ['test_bravo', 400, 6],
      ['test_charlie', 300, 6],
    ])
    expect(pick(run(browseFilms({ letter: 'g' })), 'title')).toEqual([['The Golf Picture']])
    expect(pick(run(browseFilms({ letter: '#' })), 'title_id')).toEqual([['test_hotel']])
  })

  it('finds films and people by word start', () => {
    conn.query(DERIVED.search_index.sql)
    const hits = (text: string, limit?: number) => pick(run(search({ text, limit })), 'kind', 'id', 'match')
    expect(hits('alpha')).toEqual([['film', 'test_alpha', 2]])
    expect(hits('golf picture')).toEqual([['film', 'test_golf', 0]])
    expect(hits('test', 3)).toEqual([
      ['film', 'test_delta', 1],
      ['film', 'test_bravo', 1],
      ['film', 'test_alpha', 1],
      ['person', 'P10', 1],
      ['person', 'P1', 1],
      ['person', 'P11', 1],
    ])
    expect(hits('Test-Film  ALPHA!')).toEqual([['film', 'test_alpha', 0]])
    expect(hits('testdirector')).toEqual([
      ['person', 'P1', 3],
      ['person', 'P2', 3],
      ['person', 'P3', 3],
    ])
    expect(hits('...')).toEqual([])
  })
})

describe('data checks', () => {
  it('counts coverage and problems', () => {
    expect(run(checksSummary())).toEqual([
      {
        first_weekend: '1990-01-07',
        latest_weekend: '1995-06-04',
        weekends: 5,
        missing_weekends: 278,
        estimate_weekends: 1,
        backward_rows: 1,
        backward_releases: 1,
        unmatched_releases: 1,
        unmatched_gross: 55,
        all_gross: 2055,
      },
    ])
  })

  it('lists missing weekends as runs, totals that went down, and unmatched releases', () => {
    expect(pick(run(checksMissingWeekends()), 'first_sunday', 'last_sunday', 'weekends')).toEqual([
      ['1990-01-21', '1990-12-30', 50],
      ['1991-01-20', '1995-05-28', 228],
    ])
    expect(
      pick(run(checksTotalsBackward()), 'weekend_end', 'title_id', 'title', 'prev_weekend_end', 'prev_total', 'total_gross', 'drop'),
    ).toEqual([['1990-01-14', 'bb_india', 'Unmatched India Picture', '1990-01-07', 60, 55, 5]])
    expect(pick(run(checksUnmatched()), 'title_id', 'title', 'first_weekend', 'weekends', 'gross')).toEqual([
      ['bb_india', 'Unmatched India Picture', '1990-01-07', 2, 55],
    ])
    expect(run(checksUnmatched({ limit: 0 }))).toEqual([])
  })
})

describe('Blank Check mode and the Box Office Game', () => {
  it('lists every episode with its film and opening weekend', () => {
    const rows = run(blankCheckFilms())
    expect(pick(rows, 'episode', 'title_id')).toEqual([
      ['101', 'test_alpha'],
      ['102', 'test_charlie'],
      ['103', 'test_delta'],
      ['SF025', null],
      ['SF050', 'test_charlie'],
    ])
    expect(pick(rows, 'opening_weekend', 'opening_rank', 'opening_gross', 'cume_nominal')[0]).toEqual(['1990-01-07', 1, 100, 300])
    expect(rows[2]?.opening_weekend).toBeNull() // a re-release only
    expect(pick(rows, 'episode_share').flat()).toEqual([101 / 103, 102 / 103, 1, 0.5, 1])
  })

  it('marks matched episodes, the main feed first', () => {
    expect(pick(run(blankCheckMarks()), 'title_id', 'episode', 'feed')).toEqual([
      ['test_alpha', '101', 'main'],
      ['test_charlie', '102', 'main'],
      ['test_charlie', 'SF050', 'patreon'],
      ['test_delta', '103', 'main'],
    ])
  })

  it('plays a film’s opening weekend with hints, taglines as a list', () => {
    const rows = run(game({ titleId: 'test_charlie' }))
    expect(pick(rows, 'rank', 'title_id', 'is_film', 'weekend_end', 'opening_weekend')).toEqual([
      [1, 'test_bravo', false, '1991-01-06', '1991-01-06'],
      [2, 'test_charlie', true, '1991-01-06', '1991-01-06'],
    ])
    expect(pick(rows, 'tagline', 'other_taglines', 'studios', 'genres', 'starring')).toEqual([
      ['A test tagline.', ['Another test tagline.'], 'Test Studio One, Test Studio Two', 'Drama', ['Test Actor Eleven']],
      [null, [], null, 'Comedy', ['Test Actor Twelve']],
    ])
    expect(pick(run(game({ titleId: 'test_charlie', topN: 1 })), 'rank', 'is_film')).toEqual([
      [1, false],
      [2, true],
    ])
  })

  it('needs an opening or a date, and plays any weekend without a film', () => {
    expect(run(game({ titleId: 'test_delta' }))).toEqual([])
    expect(run(game({ titleId: null }))).toEqual([])
    const any = run(game({ titleId: null, onDate: '1991-01-13' }))
    expect(pick(any, 'title_id', 'is_film', 'opening_weekend', 'last_rank', 'last_weekend_gross')).toEqual([
      ['test_charlie', false, null, 2, 50],
      ['test_bravo', false, null, 1, 200],
    ])
  })
})

describe('worldwide grosses', () => {
  it('gives a film its lifetime row first, then each yearly chart', () => {
    expect(pick(run(worldwideFilm({ titleId: 'test_delta' })), 'chart', 'chart_year', 'worldwide')).toEqual([
      ['lifetime', 1995, 5000],
      ['year', 1995, 4500],
    ])
    expect(pick(run(worldwideFilm({ titleId: 'test_alpha' })), 'chart_year', 'is_rounded')).toEqual([
      [1990, true],
      [1997, false],
    ])
  })

  it('lists the years, newest first', () => {
    expect(pick(run(worldwideYears()), 'year', 'films', 'matched')).toEqual([
      [1997, 1, 1],
      [1995, 1, 1],
      [1991, 2, 2],
      [1990, 2, 1],
    ])
  })

  it('ranks a year, unmatched films too', () => {
    expect(pick(run(worldwideYear({ year: 1990 })), 'rank', 'title_id', 'worldwide', 'domestic', 'total')).toEqual([
      [1, 'test_alpha', 900, 300, 2],
      [2, null, 100, null, 2],
    ])
  })

  it('ranks all time from the lifetime chart, else the yearly sum', () => {
    expect(pick(run(worldwideAlltime()), 'rank', 'title_id', 'worldwide', 'basis', 'charts')).toEqual([
      [1, 'test_delta', 5000, 'lifetime', 1],
      [2, null, 3000, 'lifetime', 1],
      [3, 'test_alpha', 1100, 'yearly', 2],
      [4, 'test_bravo', 1000, 'yearly', 1],
      [5, 'test_charlie', 450, 'yearly', 1],
    ])
    expect(pick(run(worldwideAlltime({ limit: 2, offset: 2 })), 'rank')).toEqual([[3], [4]])
  })
})

describe('trade papers’ all-time lists', () => {
  it('lists them newest first, with how many films have a page here', () => {
    expect(
      pick(
        run(tradeLists()),
        'list_date',
        'list_title',
        'films',
        'further_down',
        'on_site',
        'smallest',
        'all_rentals',
        'whole_list',
      ),
    ).toEqual([
      ['1980-01-02', 'All-Time Test Grossers', 3, 0, 1, 100, true, true],
      ['1970-01-07', 'All-Time Test Champs', 1, 1, 1, 120, true, false],
      ['1965-01-06', 'All-Time Test Champs', 1, 1, 0, 110, true, false],
      ['1960-01-06', 'All-Time Test Champs', 1, 1, 0, 90, true, false],
    ])
  })

  it('shows one list as printed, linking only films with a page', () => {
    const rows = run(tradeList({ publication: 'Test Weekly', listDate: '1980-01-02' }))
    expect(pick(rows, 'rank', 'title', 'amount_usd', 'title_id', 'film_title', 'notes')).toEqual([
      [1, 'Test Film Echo', 200, 'test_echo', 'Test Film Echo', null],
      [2, 'Old Test Picture', 150, null, null, null],
      [3, 'Test Film Kilo', 100, null, null, 'Year as printed.'],
    ])
    expect(run(tradeList({ publication: 'Test Weekly', listDate: '1980-01-03' }))).toEqual([])
    expect(pick(run(tradeList({ publication: 'Test Weekly', listDate: '1970-01-07' })), 'rank', 'title')).toEqual([
      [1, 'Test Film Echo'],
      [null, 'Test Film Kilo'],
    ])
  })

  it('numbers the lists’ #1s into runs, with the film each new #1 passed', () => {
    expect(pick(run(listChampions()), 'list_date', 'run', 'title', 'title_id', 'passed')).toEqual([
      ['1960-01-06', 1, 'Old Test Picture', null, null],
      ['1965-01-06', 1, 'The Old Test Picture', null, null],
      ['1970-01-07', 2, 'Test Film Echo', 'test_echo', 'The Old Test Picture'],
      ['1980-01-02', 2, 'Test Film Echo', 'test_echo', null],
    ])
  })

  it('counts the weekly #1 years, and breaks a run at a week with no #1', () => {
    expect(pick(run(weeklyOnesYears()), 'year', 'issues', 'films', 'no_number_one')).toEqual([
      [1975, 4, 1, 1],
      [1976, 1, 1, 0],
    ])
    expect(pick(run(weeklyOnes(1975)), 'issue_date', 'title_id', 'run_week')).toEqual([
      ['1975-01-01', 'test_echo', 1],
      ['1975-01-08', 'test_echo', 2],
      ['1975-01-15', null, null],
      ['1975-01-22', 'test_echo', 1],
    ])
    expect(pick(run(filmWeeklyOnes('test_echo')), 'issue_date', 'page')).toEqual([
      ['1975-01-01', 3],
      ['1975-01-08', 5],
      ['1975-01-22', 3],
    ])
  })

  it('finds the lists a film is on, oldest first', () => {
    expect(pick(run(filmTradeLists('test_echo')), 'list_date', 'rank', 'amount_usd', 'films', 'whole_list')).toEqual([
      ['1970-01-07', 1, 120, 1, false],
      ['1980-01-02', 1, 200, 3, true],
    ])
    expect(run(filmTradeLists('test_alpha'))).toEqual([])
    expect(pick(run(filmTradeLists('tt0000099')), 'rank', 'amount_usd', 'films')).toEqual([
      [null, 50, 1],
      [null, 50, 1],
      [null, 45, 1],
      [3, 100, 3],
    ])
  })
})

describe('re-release history before 1982 (film rentals)', () => {
  it('ranks each film by its figure on the latest list on or before the date', () => {
    const board = (asOf: string) =>
      pick(run(rentalsLeaderboard({ asOf })), 'rank', 'film_key', 'title_id', 'title', 'amount_usd', 'list_rank')
    expect(board('1960-01-05')).toEqual([])
    expect(board('1970-06-01')).toEqual([
      [1, 'test_echo', 'test_echo', 'Test Film Echo', 120, 1],
      [2, 'oldtestpicture', null, 'The Old Test Picture', 110, 1],
      [3, 'Q99', null, 'Test Film Kilo', 45, null],
    ])
  })

  it('compares with an earlier date, filters by year and film, and pages', () => {
    const rows = run(rentalsLeaderboard({ asOf: '1970-06-01', compareTo: '1966-01-01', fromYear: 1955 }))
    expect(pick(rows, 'rank', 'all_time_rank', 'film_key', 'prev_rank', 'matching')).toEqual([
      [1, 1, 'test_echo', null, 2],
      [2, 3, 'Q99', 1, 2],
    ])
    expect(pick(run(rentalsLeaderboard({ asOf: '1970-06-01', titleId: 'tt0000099' })), 'all_time_rank')).toEqual([
      [3],
    ])
    expect(pick(run(rentalsLeaderboard({ asOf: '1970-06-01', limit: 1, offset: 1 })), 'film_key')).toEqual([
      ['oldtestpicture'],
    ])
  })

  it('gives a film’s rank and figure on each list date where either changes', () => {
    expect(pick(run(filmRentalTimeline('tt0000099')), 'as_of', 'rank', 'value')).toEqual([
      ['1960-01-06', 2, 50],
      ['1970-01-07', 3, 45],
      ['1980-01-02', 3, 100],
    ])
  })

  it('gives one row for each list that prints a new figure', () => {
    expect(
      pick(run(filmRentalSteps('tt0000099')), 'list_date', 'list_rank', 'amount_usd', 'change', 'repeats', 'same_until'),
    ).toEqual([
      ['1960-01-06', null, 50, null, 1, '1965-01-06'],
      ['1970-01-07', null, 45, -5, 0, null],
      ['1980-01-02', 3, 100, 55, 0, null],
    ])
  })
})

describe('production companies', () => {
  it('adds up each company’s films on a date, a co-production for each company', () => {
    const board = (asOf: string, measure: 'nominal' | 'cpi' | 'admissions' = 'nominal') =>
      pick(run(companyTotals({ asOf, measure })), 'rank', 'company_id', 'name', 'value', 'films', 'peers')
    expect(board('1981-12-31')).toEqual([])
    expect(board('1991-01-13')).toEqual([
      [1, 'C1', 'Test Productions One', 700, 2, 2],
      [2, 'C2', 'Test Productions Two', 650, 2, 2],
    ])
    expect(board('1995-06-04')).toEqual([
      [1, 'C2', 'Test Productions Two', 1650, 3, 3],
      [2, 'C1', 'Test Productions One', 700, 2, 3],
      [3, 'C3', null, 120, 1, 3],
    ])
    expect(board('1995-06-04', 'cpi').map((r) => r[3])).toEqual([1660, 810])
    expect(pick(run(companyRank({ companyId: 'C1', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'peers')).toEqual([[2, 3]])
  })

  it('gives a company, its films on a date, and a film’s companies', () => {
    expect(pick(run(company({ companyId: 'C1' })), 'company_id', 'films', 'first_year', 'last_year', 'shared_name', 'same_years')).toEqual([
      ['C1', 3, 1990, 1996, true, false],
      ['C5', 1, 1996, 1996, true, true],
      ['C6', 1, 1996, 1996, true, true],
    ])
    expect(run(company({ companyId: 'C9' }))).toEqual([])
    expect(
      pick(run(companyFilms({ companyId: 'C2', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'title_id', 'value', 'baseline', 'matching'),
    ).toEqual([
      [1, 'test_delta', 1000, false, 3],
      [2, 'test_bravo', 400, false, 3],
      [3, 'test_echo', 250, true, 3],
    ])
    expect(pick(run(filmCompanies({ titleId: 'test_bravo' })), 'company_id', 'name')).toEqual([
      ['C1', 'Test Productions One'],
      ['C2', 'Test Productions Two'],
    ])
    expect(run(filmCompanies({ titleId: 'test_charlie' }))).toEqual([])
    expect(pick(run(filmCompanies({ titleId: 'test_golf' })), 'company_id', 'first_year', 'last_year', 'same_years')).toEqual([
      ['C1', 1990, 1996, false],
      ['C5', 1996, 1996, true],
      ['C6', 1996, 1996, true],
    ])
    expect(pick(run(companyTotals({ asOf: '1995-06-04', measure: 'nominal' })), 'company_id', 'shared_name').map((r) => r.join(':'))).toEqual([
      'C2:true',
      'C1:true',
      'C3:false',
    ])
  })
})

describe('genres', () => {
  it('adds up each genre’s films on a date, a film for each of its genres', () => {
    const board = (asOf: string, measure: 'nominal' | 'cpi' | 'admissions' = 'nominal') =>
      pick(run(genreTotals({ asOf, measure })), 'rank', 'genre_id', 'name', 'value', 'films', 'peers')
    expect(board('1981-12-31')).toEqual([])
    expect(board('1991-01-13')).toEqual([
      [1, 'G1', 'Test Comedy', 700, 2, 2],
      [2, 'G2', 'Test Drama', 650, 2, 2],
    ])
    expect(board('1995-06-04')).toEqual([
      [1, 'G2', 'Test Drama', 1650, 3, 3],
      [2, 'G1', 'Test Comedy', 700, 2, 3],
      [3, 'G3', null, 120, 1, 3],
    ])
    expect(board('1995-06-04', 'cpi').map((r) => r[3])).toEqual([1660, 810])
    expect(pick(run(genreRank({ genreId: 'G1', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'peers')).toEqual([[2, 3]])
  })

  it('gives a genre, its films on a date, and a film’s genres', () => {
    expect(pick(run(genre({ genreId: 'G4' })), 'genre_id', 'name', 'films', 'first_year', 'last_year')).toEqual([
      ['G4', 'Test Western', 1, 1996, 1996],
    ])
    expect(run(genre({ genreId: 'G9' }))).toEqual([])
    expect(
      pick(run(genreFilms({ genreId: 'G2', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'title_id', 'value', 'baseline', 'matching'),
    ).toEqual([
      [1, 'test_delta', 1000, false, 3],
      [2, 'test_bravo', 400, false, 3],
      [3, 'test_echo', 250, true, 3],
    ])
    expect(pick(run(filmGenres({ titleId: 'test_bravo' })), 'genre_id', 'name')).toEqual([
      ['G1', 'Test Comedy'],
      ['G2', 'Test Drama'],
    ])
    expect(run(filmGenres({ titleId: 'test_charlie' }))).toEqual([])
  })
})

describe('franchises', () => {
  it('ranks a franchise once two of its films have a total, a film in full for each franchise', () => {
    const board = (asOf: string, measure: 'nominal' | 'cpi' | 'admissions' = 'nominal') =>
      pick(run(franchiseTotals({ asOf, measure })), 'rank', 'franchise_id', 'name', 'value', 'films', 'peers')
    expect(board('1982-01-01')).toEqual([])
    expect(board('1990-01-07')).toEqual([[1, 'F1', 'Test Saga', 350, 2, 1]])
    expect(board('1995-06-04')).toEqual([
      [1, 'F1', 'Test Saga', 1550, 3, 3],
      [2, 'F2', 'Test Duology', 700, 2, 3],
      [3, 'F4', null, 420, 2, 3],
    ])
    expect(board('1995-06-04', 'cpi').map((r) => r[1])).toEqual(['F1', 'F2'])
    expect(pick(run(franchiseRank({ franchiseId: 'F2', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'peers')).toEqual([[2, 3]])
  })

  it('gives a franchise, its films on a date, and a film’s franchises', () => {
    expect(
      pick(run(franchise({ franchiseId: 'F1' })), 'franchise_id', 'also', 'films', 'first_year', 'last_year', 'shared_name', 'same_years'),
    ).toEqual([
      ['F1', 'F9', 3, 1975, 1995, true, false],
      ['F3', null, 2, 1996, 1997, true, true],
      ['F5', null, 2, 1996, 1997, true, true],
    ])
    expect(run(franchise({ franchiseId: 'F9' }))).toEqual([])
    expect(
      pick(run(franchiseFilms({ franchiseId: 'F1', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'title_id', 'value', 'baseline', 'matching'),
    ).toEqual([
      [1, 'test_delta', 1000, false, 3],
      [2, 'test_alpha', 300, false, 3],
      [3, 'test_echo', 250, true, 3],
    ])
    expect(pick(run(filmFranchises({ titleId: 'test_alpha' })), 'franchise_id', 'name', 'films')).toEqual([
      ['F1', 'Test Saga', 3],
      ['F2', 'Test Duology', 2],
    ])
    expect(run(filmFranchises({ titleId: 'bb_india' }))).toEqual([])
  })
})

describe('studios', () => {
  it('adds up each studio’s releases on a date, a grouped name toward its studio', () => {
    const board = (asOf: string, measure: 'nominal' | 'cpi' | 'admissions' = 'nominal') =>
      pick(run(studioTotals({ asOf, measure })), 'rank', 'studio_id', 'value', 'films', 'peers')
    expect(board('1989-12-31')).toEqual([])
    expect(board('1990-01-07')).toEqual([
      [1, 'fictional-pictures', 100, 1, 2],
      [2, 'imaginary-films', 60, 1, 2],
    ])
    expect(board('1995-06-04')).toEqual([
      [1, 'imaginary-films', 1455, 3, 2],
      [2, 'fictional-pictures', 600, 2, 2],
    ])
    expect(board('1995-06-04', 'cpi').map((r) => r[2])).toEqual([1142.5, 720])
    expect(board('1995-06-04', 'admissions').map((r) => r[2])).toEqual([437.5, 270])
    expect(pick(run(studioRank({ studioId: 'imaginary-films', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'names', 'peers')).toEqual([
      [1, 2, 2],
    ])
  })

  it('lists a studio’s names with their sources, and its releases on a date', () => {
    expect(pick(run(studio({ studioId: 'imaginary-films' })), 'distributor', 'releases', 'first_weekend', 'source')).toEqual([
      ['Nowhere Films', 1, '1990-01-07', 'A fictional citation, p. 3'],
      ['Imaginary Films', 2, '1991-01-06', null],
    ])
    expect(
      pick(run(studioReleases({ studioId: 'imaginary-films', asOf: '1995-06-04', measure: 'nominal' })), 'rank', 'release_id', 'title', 'value', 'matching'),
    ).toEqual([
      [1, 'rel_delta', 'Test Film Delta', 1000, 3],
      [2, 'rel_bravo', 'Test Film Bravo', 400, 3],
      [3, 'rel_india', 'Unmatched India Picture', 55, 3],
    ])
  })
})
