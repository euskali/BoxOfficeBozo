import { describe, expect, it } from 'vitest'
import { listReigns, listSpan, toListRuns, toReigns } from './champions'

describe('toReigns', () => {
  it("gives each #1 its total the day it took over, then its own totals until the next took over", () => {
    const champions = [
      { took_over: '1990-01-07', until: '1991-01-13', title_id: 'a', title: 'A', value: 300 },
      { took_over: '1991-01-13', until: null, title_id: 'b', title: 'B', value: 400 },
    ]
    const totals = [
      { title_id: 'a', as_of: '1989-12-31', value: 280 },
      { title_id: 'a', as_of: '1990-01-14', value: 320 },
      { title_id: 'a', as_of: '1991-01-13', value: 390 },
      { title_id: 'b', as_of: '1991-01-20', value: 450 },
      { title_id: 'b', as_of: '1991-01-27', value: null },
      { title_id: 'b', as_of: '1991-01-06', value: 350 },
    ]
    expect(toReigns(champions, totals, 2)).toEqual([
      {
        id: 'a',
        title: 'A',
        from: '1990-01-07',
        until: '1991-01-13',
        points: [
          { day: '1990-01-07', value: 600 },
          { day: '1990-01-14', value: 640 },
        ],
      },
      { id: 'b', title: 'B', from: '1991-01-13', until: null, points: [{ day: '1991-01-13', value: 800 }, { day: '1991-01-20', value: 900 }] },
    ])
  })

  it('leaves out a #1 with no total', () => {
    expect(toReigns([{ took_over: '1990-01-07', until: null, title_id: 'a', title: 'A', value: null }], [])).toEqual([])
  })
})

describe('toListRuns', () => {
  const rows = [
    { publication: 'Variety', list_date: '1949-01-05', run: 1, title: 'Gone with the Wind', year: 1939, amount_usd: 22, is_rental: true, title_id: null, film_title: null, film_year: null, passed: null, passed_id: null },
    { publication: 'Variety', list_date: '1950-01-18', run: 1, title: 'Gone With the Wind', year: 1939, amount_usd: 26, is_rental: true, title_id: null, film_title: null, film_year: null, passed: null, passed_id: null },
    { publication: 'Variety', list_date: '1961-01-04', run: 2, title: 'Ten Commandments', year: 1957, amount_usd: 34, is_rental: true, title_id: 'tt1', film_title: 'The Ten Commandments', film_year: 1956, passed: 'Gone With the Wind', passed_id: null },
    { publication: 'Variety', list_date: '1962-01-10', run: 3, title: 'Gone With the Wind', year: 1939, amount_usd: null, is_rental: true, title_id: null, film_title: null, film_year: null, passed: 'Ten Commandments', passed_id: 'tt1' },
  ]

  it('runs the lists one film topped together, with its figure on each', () => {
    const runs = toListRuns(rows)
    expect(runs.map((r) => [r.first, r.last, r.lists, r.id, r.title, r.year, r.amount, r.passed, r.passedId])).toEqual([
      ['1949-01-05', '1950-01-18', 2, null, 'Gone with the Wind', 1939, 22, null, null],
      ['1961-01-04', '1961-01-04', 1, 'tt1', 'The Ten Commandments', 1956, 34, 'Gone With the Wind', null],
      ['1962-01-10', '1962-01-10', 1, null, 'Gone With the Wind', 1939, null, 'Ten Commandments', 'tt1'],
    ])
    expect(runs[0]!.points).toEqual([
      { day: '1949-01-05', value: 22 },
      { day: '1950-01-18', value: 26 },
    ])
    expect(runs.map(listSpan)).toEqual(['1949 to 1950 (2 lists)', '1961 (1 list)', '1962 (1 list)'])
  })

  it('makes reigns for the chart that hold until the next run, the last until the weekend charts', () => {
    const reigns = listReigns(toListRuns(rows.slice(0, 3)), '1982-01-01')
    expect(reigns.map((r) => [r.id, r.from, r.until, r.rental, r.held])).toEqual([
      ['list:Gone with the Wind', '1949-01-05', '1961-01-04', true, "#1 on Variety's lists, 1949 to 1950 (2 lists)"],
      ['tt1', '1961-01-04', '1982-01-01', true, "#1 on Variety's lists, 1961 (1 list)"],
    ])
    // a run with no figure has nothing to draw
    expect(listReigns(toListRuns(rows.slice(3)), null)).toEqual([])
  })
})
