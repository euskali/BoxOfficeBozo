import { describe, expect, it } from 'vitest'
import { chartDays, dayReaching, parseIds, parseLineUp, short, thresholds, toRuns, upTo, valueAt, valueOn, weekReaching, type Run } from './showdown'

describe('showdown helpers', () => {
  it('reads the films from the URL in order, without repeats, at most five', () => {
    expect(parseIds('tt1,tt2,tt1, tt3')).toEqual(['tt1', 'tt2', 'tt3'])
    expect(parseIds('a,b,c,d,e,f')).toEqual(['a', 'b', 'c', 'd', 'e'])
    expect(parseIds('<script>,tt9')).toEqual(['tt9'])
    expect(parseIds(null)).toEqual([])
  })

  it('groups rows by film and scales them', () => {
    const runs = toRuns(
      [
        { title_id: 'a', title: 'A', year: 1990, as_of: '1990-01-07', week: 1, value: 10, baseline: false, baseline_is_rental: null },
        { title_id: 'a', title: 'A', year: 1990, as_of: '1990-01-14', week: 2, value: 30, baseline: false, baseline_is_rental: null },
        { title_id: 'b', title: 'B', year: 1991, as_of: '1991-01-06', week: 1, value: null, baseline: true, baseline_is_rental: true },
      ],
      2,
    )
    expect(runs).toEqual([
      {
        id: 'a',
        title: 'A',
        year: 1990,
        baseline: false,
        rental: false,
        points: [
          { week: 1, day: '1990-01-07', value: 20 },
          { week: 2, day: '1990-01-14', value: 60 },
        ],
      },
    ])
  })

  it('reads a running total at any week, and the week it reached an amount', () => {
    const points = [
      { week: 1, day: '1990-01-07', value: 50 },
      { week: 3, day: '1990-01-21', value: 120 },
      { week: 60, day: '1991-02-24', value: 300 },
    ]
    expect([0, 1, 2, 3, 59, 60].map((w) => valueAt(points, w))).toEqual([null, 50, 50, 120, 120, 300])
    expect([100, 300, 301].map((a) => weekReaching(points, a))).toEqual([3, 60, null])
    expect(upTo({ id: 'a', title: 'A', year: null, baseline: false, rental: false, points }, 52).points).toHaveLength(2)
  })

  it('lines films up by calendar date: each total as of any date, and the date it reached an amount', () => {
    expect([parseLineUp('date'), parseLineUp(null), parseLineUp('week'), parseLineUp('junk')]).toEqual(['date', 'week', 'week', 'week'])
    const points = [
      { week: 1, day: '1993-06-13', value: 50 },
      { week: 2, day: '1993-06-20', value: 120 },
      { week: 4, day: '1993-07-04', value: 200 },
    ]
    expect(['1993-06-12', '1993-06-13', '1993-06-19', '1993-06-20', '1993-07-03', '1999-01-01'].map((d) => valueOn(points, d))).toEqual([
      null,
      50,
      50,
      120,
      120,
      200,
    ])
    expect([100, 200, 201].map((a) => dayReaching(points, a))).toEqual(['1993-06-20', '1993-07-04', null])
    const run = (id: string, days: string[]): Run => ({
      id,
      title: id,
      year: null,
      baseline: false,
      rental: false,
      points: days.map((day, i) => ({ week: i + 1, day, value: i })),
    })
    // every date either film charted, oldest first, once each
    expect(chartDays([run('a', ['1993-06-13', '1993-06-20']), run('b', ['1993-06-06', '1993-06-20', '1993-06-27'])])).toEqual([
      '1993-06-06',
      '1993-06-13',
      '1993-06-20',
      '1993-06-27',
    ])
  })

  it('picks round amounts and writes them short', () => {
    expect(thresholds('nominal', 350e6)).toEqual([100e6, 200e6, 300e6])
    expect(thresholds('admissions', 30e6)).toEqual([10e6, 25e6])
    expect([short('nominal', 1.25e9), short('nominal', 450e6), short('admissions', 38.46e6), short('nominal', 0)]).toEqual([
      '$1.25B',
      '$450M',
      '38.5M',
      '$0',
    ])
  })
})
