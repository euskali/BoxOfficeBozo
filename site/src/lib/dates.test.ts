import { describe, expect, it } from 'vitest'
import { weekendDays } from './dates'
import { dayLabel, weekday } from './format'

describe('weekend days', () => {
  it('run from the Friday through the chart’s last day', () => {
    expect(weekendDays('2002-05-05')).toEqual(['2002-05-03', '2002-05-04', '2002-05-05']) // a Sunday
    expect(weekendDays('2019-05-27')).toEqual(['2019-05-24', '2019-05-25', '2019-05-26', '2019-05-27']) // Memorial Day
    expect(weekendDays('2016-01-01')).toEqual(['2016-01-01']) // a chart ending on a Friday
    expect(weekendDays('2020-01-02')).toEqual(['2019-12-27', '2019-12-28', '2019-12-29', '2019-12-30', '2019-12-31', '2020-01-01', '2020-01-02'])
  })

  it('name each day without its year', () => {
    expect(weekday('2002-05-03')).toBe('Fri')
    expect(dayLabel('2002-05-03')).toBe('Fri May 3')
    expect(dayLabel('2019-12-29')).toBe('Sun Dec 29')
  })
})
