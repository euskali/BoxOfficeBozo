// @vitest-environment node
// The record charts' SQL in DuckDB-WASM (Node build) on testdata/records_fixture.sql, the same
// fixture etl/tests/test_queries.py runs in Python duckdb. Expected values: that file's header.
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type { DuckDBConnection } from '@duckdb/duckdb-wasm/blocking'
import { toRows, type Row } from '../db/rows'
import { DERIVED, filmRecords, records, theaterGaps, type Query } from './index'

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
  conn.query(readFileSync(path.join(here, 'testdata', 'records_fixture.sql'), 'utf8'))
  conn.query(DERIVED.record_entries.sql)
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

const chart = (rows: Row[]) => rows.map((r) => [r.title_id, r.rank, Math.round(Number(r.value) * 100) / 100])

describe('record charts', () => {
  it('rank opening weekends on a date, in each measure', () => {
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening' })))).toEqual([
      ['rec_big', 1, 150e6],
      ['rec_wide', 2, 40e6],
      ['rec_old', 3, 20e6],
    ])
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'cpi', chart: 'opening', limit: 1 })))).toEqual([['rec_big', 1, 60e6]])
    expect(chart(run(records({ asOf: '2019-07-10', measure: 'admissions', chart: 'opening' })))).toEqual([
      ['rec_big', 1, 15e6],
      ['rec_old', 2, 5e6],
    ])
    expect(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening', mpaa: 'R' })).map((r) => [r.title_id, r.unrated])).toEqual([
      ['rec_big', 0],
    ])
    expect(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening', month: 5 })).map((r) => r.title_id)).toEqual(['rec_old'])
  })

  it('give the widest release as of the date, and theater charts only from weekends with every count', () => {
    // rec_old's 1,850 on 1985-05-27 was read from the archived chart; its 900 on 1985-06-02 is left
    // out with that weekend, where another row's count is still missing
    expect(chart(run(records({ asOf: '2019-07-10', measure: 'nominal', chart: 'widest' })))).toEqual([
      ['rec_big', 1, 4000],
      ['rec_old', 2, 1850],
    ])
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'widest' })))).toEqual([
      ['rec_wide', 1, 4300],
      ['rec_big', 2, 4100],
      ['rec_old', 3, 1850],
    ])
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening_avg' })))).toEqual([
      ['rec_big', 1, 37500],
      ['rec_old', 2, 10810.81],
      ['rec_wide', 3, 9523.81],
    ])
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'second_drop', opt: '3000' })))).toEqual([
      ['rec_wide', 1, -0.25],
      ['rec_big', 2, -0.6],
    ])
    // rel_back's one chart (weekend 1,773) starts past $100M: it doesn't say when it got there
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'slowest', opt: '100' })))).toEqual([
      ['rec_wide', 1, 2],
      ['rec_big', 2, 1],
    ])
  })

  it('rank the daily charts: opening days and weeks, single days, days of the week, days to a milestone', () => {
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening_day' })))).toEqual([
      ['rec_big', 1, 60e6],
      ['rec_wide', 2, 16e6],
    ])
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'cpi', chart: 'opening_day', limit: 1 })))).toEqual([['rec_big', 1, 24e6]])
    expect(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening_day', mpaa: 'R' })).map((r) => r.title_id)).toEqual(['rec_big'])
    const week = run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'opening_week' }))
    expect(week.map((r) => [r.title_id, r.weekend_end, r.weeks, r.value])).toEqual([['rec_big', '2019-07-11', 7, 190e6]])
    const days = run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'single_day' }))
    expect(days).toHaveLength(14)
    expect(chart(days.slice(6, 10))).toEqual([
      ['rec_wide', 7, 16e6],
      ['rec_big', 8, 14e6],
      ['rec_wide', 8, 14e6],
      ['rec_big', 10, 11e6],
    ])
    expect(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'day_of_week', opt: 'fri' })).map((r) => [r.title_id, r.weekend_end])).toEqual([
      ['rec_big', '2019-07-05'],
      ['rec_big', '2019-07-12'],
      ['rec_wide', '2019-07-12'],
    ])
    expect(chart(run(records({ asOf: '2019-07-21', measure: 'nominal', chart: 'fastest_days', opt: '200' })))).toEqual([['rec_big', 1, 8]])
    expect(run(records({ asOf: '2019-07-10', measure: 'nominal', chart: 'opening_week' }))).toEqual([])
  })

  it('count the weekends the theater charts leave out', () => {
    expect(run(theaterGaps())).toEqual([{ weekends: 1, first_weekend: '1985-06-02', last_weekend: '1985-06-02' }])
  })

  it("list a film's places, best first", () => {
    const rows = run(filmRecords({ titleId: 'rec_big', asOf: '2019-07-21', measure: 'nominal' }))
    expect(rows).toHaveLength(42)
    expect(rows.filter((r) => r.rank !== 1).map((r) => `${String(r.chart)} ${String(r.opt)}`)).toEqual([
      'second_drop 600',
      'second_drop 2500',
      'second_drop 3000',
      'slowest 100',
      'widest null',
      'widest_opening null',
    ])
    expect(rows.find((r) => r.chart === 'opening' && r.split === 'month')).toMatchObject({ split_value: '7', rank: 1, entries: 2 })
    expect(rows.find((r) => r.chart === 'opening_day' && r.split === 'season')).toMatchObject({ split_value: 'summer', rank: 1, entries: 2 })
  })
})
