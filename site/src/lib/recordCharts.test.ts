import { describe, expect, it } from 'vitest'
import { CHARTS, chartTitle, figure, isMilestone, weekendOf } from './records'

describe('record chart helpers', () => {
  it("link a day to its weekend's chart", () => {
    expect(weekendOf('2002-05-03')).toBe('2002-05-05') // a Friday
    expect(weekendOf('2002-05-04')).toBe('2002-05-05') // a Saturday
    expect(weekendOf('2002-05-05')).toBe('2002-05-05') // the Sunday itself
    expect(weekendOf('2002-05-07')).toBe('2002-05-07') // a Tuesday: the weekend page goes back to the last one
    expect(weekendOf('2019-12-27')).toBe('2019-12-29') // across a month end
  })

  it('name the daily charts', () => {
    expect(chartTitle({ chart: 'opening_day', opt: null, split: 'all', splitValue: null })).toBe('Biggest opening days')
    expect(chartTitle({ chart: 'opening_day', opt: null, split: 'month', splitValue: '5' })).toBe('Biggest May opening days')
    expect(chartTitle({ chart: 'opening_day', opt: null, split: 'mpaa', splitValue: 'PG' })).toBe('Biggest opening days, rated PG')
    expect(chartTitle({ chart: 'day_of_week', opt: 'sat', split: 'all', splitValue: null })).toBe('Biggest Saturdays')
    expect(chartTitle({ chart: 'fastest_days', opt: '100', split: 'all', splitValue: null })).toBe('Fastest to $100 million (days)')
    expect(chartTitle({ chart: 'fastest', opt: '100', split: 'all', splitValue: null })).toBe('Fastest to $100 million (weekends)')
    expect(figure('fastest_days', 1, 'nominal', null)).toBe('1 day')
    expect(figure('fastest_days', 3, 'nominal', null)).toBe('3 days')
    expect(isMilestone('fastest_days') && !isMilestone('single_day')).toBe(true)
    expect(CHARTS.filter((c) => c.daily).map((c) => c.key)).toEqual(['opening_day', 'opening_week', 'single_day', 'day_of_week', 'fastest_days'])
  })
})
