// @vitest-environment node
// A film's overseas run and markets (film_intl_weekends.sql, film_intl_markets.sql) in DuckDB-WASM
// (Node build) on testdata/intl_fixture.sql, the same fixture etl/tests/test_queries.py runs in
// Python duckdb. Expected values: that file's header.
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type { DuckDBConnection } from '@duckdb/duckdb-wasm/blocking'
import { toRows, type Row } from '../db/rows'
import { filmIntlMarkets, filmIntlWeekends, type Query } from './index'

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
  conn.query(readFileSync(path.join(here, 'testdata', 'intl_fixture.sql'), 'utf8'))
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

describe("a film's overseas run", () => {
  it('lists every overseas weekend with the weekend before, re-releases after', () => {
    const rows = run(filmIntlWeekends({ titleId: 'abroad_alpha' }))
    expect(rows.map((r) => [r.weekend_start, r.label, r.week, r.rank, r.weekend_gross, r.lw_gross, r.territories, r.to_date])).toEqual([
      ['2009-12-18', null, 1, 1, 100e6, null, 40, 100e6],
      ['2009-12-25', null, 2, 1, 80e6, 100e6, 60, 250e6],
      ['2010-01-01', null, 3, 2, 60e6, 80e6, 61, 240e6],
      ['2010-01-15', null, 5, null, 10e6, null, 5, 260e6],
      ['2012-08-24', '2012 Re-release', 1, 9, 5e6, null, 3, 20e6],
    ])
    expect(rows[0]).toMatchObject({ weekend_end: '2009-12-20', capture_url: 'https://web.archive.org/web/1/example.invalid/alpha-wk' })
    expect(run(filmIntlWeekends({ titleId: 'abroad_bravo' }))).toEqual([])
  })
})

describe("a film's overseas markets", () => {
  it("lists each release's Foreign total, then its markets biggest first", () => {
    const rows = run(filmIntlMarkets({ titleId: 'abroad_alpha' }))
    expect(rows.map((r) => [r.label, r.country_code, r.distributor, r.opening, r.total, r.as_of, r.is_final])).toEqual([
      [null, '00', null, 100e6, 300e6, '2010-03-01', false],
      [null, 'UK', 'Fox', 40e6, 120e6, null, true],
      [null, 'FR', 'Fox', 30e6, 90e6, '2010-02-01', false],
      [null, 'JP', 'Fox', null, null, null, false],
      ['2012 Re-release', '00', null, null, 20e6, null, false],
      ['2012 Re-release', 'DE', null, null, 20e6, null, false],
    ])
    expect(run(filmIntlMarkets({ titleId: 'abroad_bravo' }))).toEqual([])
  })
  it("lists a title page's total first, though its markets have no country code", () => {
    const rows = run(filmIntlMarkets({ titleId: 'abroad_charlie' }))
    expect(rows.map((r) => [r.country, r.opening, r.total, r.as_of, r.page])).toEqual([
      ['Foreign total', null, 70e6, '2025-01-03', 'title_page'],
      ['Spain', 10e6, 40e6, '2025-01-03', 'title_page'],
      ['Peru', null, 30e6, '2025-01-03', 'title_page'],
    ])
  })
})
