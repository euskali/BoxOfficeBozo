// @vitest-environment node
// A day's chart and a film's day-by-day run (day_chart.sql, film_days.sql) in DuckDB-WASM (Node
// build) on testdata/daily_fixture.sql, the same fixture etl/tests/test_queries.py runs in Python
// duckdb. Expected values: that file's header.
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type { DuckDBConnection } from '@duckdb/duckdb-wasm/blocking'
import { toRows, type Row } from '../db/rows'
import { dayChart, filmDays, type Query } from './index'

const here = path.dirname(fileURLToPath(import.meta.url))
const require = createRequire(import.meta.url)

let conn: DuckDBConnection

beforeAll(async () => {
  const duckdb = await import('@duckdb/duckdb-wasm/blocking')
  const dist = path.dirname(require.resolve('@duckdb/duckdb-wasm/dist/duckdb-node-blocking.cjs'))
  const bundles = {
    mvp: { mainModule: path.join(dist, 'duckdb-mvp.wasm'), mainWorker: path.join(dist, 'duckdb-node-mvp.worker.cjs') },
    eh: { mainModule: path.join(dist, 'duckdb-eh.wasm'), mainWorker: path.join(dist, 'duckdb-node-eh.worker.cjs') },
  }
  const db = await duckdb.createDuckDB(bundles, new duckdb.VoidLogger(), duckdb.NODE_RUNTIME)
  await db.instantiate(() => {})
  conn = db.connect()
  conn.query(readFileSync(path.join(here, 'testdata', 'daily_fixture.sql'), 'utf8'))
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

const chart = (rows: Row[]) => rows.map((r) => [r.rank, r.title_id, r.gross, r.last_rank, r.yd_gross, r.lw_gross])

describe('a day chart', () => {
  it("ranks a day's grosses, with the day before and the same day a week before", () => {
    const rows = run(dayChart({ onDate: '2003-05-02' }))
    expect(chart(rows)).toEqual([
      [1, 'day_alpha', 20e6, null, null, null],
      [2, 'day_bravo', 5e6, 1, 1.5e6, 10e6],
      [2, 'day_charlie', 5e6, null, null, null],
    ])
    expect(rows[0]).toMatchObject({
      day: '2003-05-02',
      prev_day: '2003-05-01',
      next_day: '2003-05-03',
      first_day: '2003-04-25',
      last_day: '2010-08-28',
      day_num: 1,
      studio_id: 'fictional-pictures',
      holiday: null,
    })
    // charlie's Saturday has no figure: it's off that chart and isn't its Sunday's day before
    expect(chart(run(dayChart({ onDate: '2003-05-03' })))).toEqual([
      [1, 'day_alpha', 25e6, 1, 20e6, null],
      [2, 'day_bravo', 6e6, 2, 5e6, 12e6],
    ])
    const sunday = run(dayChart({ onDate: '2003-05-04' }))
    expect(chart(sunday)).toEqual([
      [1, 'day_alpha', 15e6, 1, 25e6, null],
      [2, 'day_charlie', 1e6, null, null, null],
    ])
    expect(sunday.map((r) => [r.is_estimate, r.holiday])).toEqual([
      [true, 'Test Day Off'],
      [null, 'Test Day Off'],
    ])
  })

  it('snaps to a day with figures', () => {
    expect(run(dayChart({ onDate: '2003-05-10' })).map((r) => [r.day, r.next_day])).toEqual([
      ['2003-05-04', '2010-08-27'],
      ['2003-05-04', '2010-08-27'],
    ])
    expect(run(dayChart({ onDate: '1999-01-01' })).map((r) => [r.day, r.title_id, r.prev_day])).toEqual([['2003-04-25', 'day_bravo', null]])
    expect(run(dayChart({ onDate: '2026-01-01' }))).toMatchObject([
      { day: '2010-08-28', title: 'Test Day Charlie', charted_title: 'Test Day Charlie Again', label: '2010 Re-release', next_day: null },
    ])
  })
})

describe('the latest full day', () => {
  it('opens on it with no date, and names it on every chart', () => {
    const rows = run(dayChart({ onDate: null }))
    expect(chart(rows)).toEqual([
      [1, 'day_charlie', 5e5, null, null, null],
      [2, 'day_delta', 2e5, null, null, null],
    ])
    expect(rows[0]).toMatchObject({ day: '2010-08-27', next_day: '2010-08-28', last_day: '2010-08-28', full_day: '2010-08-27' })
    expect(run(dayChart({ onDate: '2026-01-01' }))).toMatchObject([{ day: '2010-08-28', full_day: '2010-08-27' }])
    expect(run(dayChart({ onDate: '2003-05-02' }))[0]).toMatchObject({ full_day: '2010-08-27' })
  })
})

describe("a film's day-by-day run", () => {
  it("lists every release's days, with the day before and a week before", () => {
    expect(run(filmDays({ titleId: 'day_charlie' })).map((r) => [r.day, r.label, r.day_num, r.gross, r.yd_gross, r.lw_gross, r.to_date])).toEqual([
      ['2003-05-02', null, 1, 5e6, null, null, 5e6],
      ['2003-05-04', null, 3, 1e6, null, null, 7e6],
      ['2010-08-27', '2010 Re-release', 1, 5e5, null, null, 5e5],
      ['2010-08-28', '2010 Re-release', 2, 6e5, 5e5, null, 1.1e6],
    ])
    const bravo = run(filmDays({ titleId: 'day_bravo' }))
    expect(bravo).toHaveLength(9)
    expect(bravo.find((r) => r.day === '2003-05-02')).toMatchObject({ yd_gross: 1.5e6, lw_gross: 10e6, theaters: 3100 })
    expect(run(filmDays({ titleId: 'no_such_film' }))).toEqual([])
  })
})
