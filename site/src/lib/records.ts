import type { Measure, RecordChart } from '../queries'
import { count, measureValue } from './format'

/**
 * The record charts (record_entries.sql): the kinds of chart on a Box Office Mojo release's
 * Rankings tab, from the weekend charts and (2002 on) the daily grosses. Their names, options and
 * splits, for the /records page and each film's time machine.
 */

export const RATINGS = ['G', 'PG', 'PG-13', 'R', 'NC-17'] as const
export const SEASONS = ['winter', 'spring', 'summer', 'fall', 'holiday'] as const
export const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
] as const

/** The least theaters a theater average counts from (record_entries.sql). */
export const WIDE = 600

export type Split = 'all' | 'mpaa' | 'month' | 'season'

export interface ChartDef {
  key: RecordChart
  /** Its name in the list of charts. */
  name: string
  /** Its options (record_entries.opt), first the default, and each one's short label. */
  opts?: { value: string; label: string }[]
  /** The ways it splits: by rating, month or season. */
  splits?: Split[]
  /** Its figure is dollars, so it follows the measure. */
  money: boolean
  /** It reads theater counts, so it leaves out any weekend we don't have every count for (theater_gaps.sql). */
  theaters: boolean
  /** It's from the daily grosses (2002 on), not the weekend charts: its date is a day. */
  daily?: boolean
}

const MILESTONES = Array.from({ length: 17 }, (_, i) => String(100 + i * 50))

/** The day_of_week chart's options (record_entries.opt), Friday first as a week at the movies runs. */
export const WEEKDAYS = [
  { value: 'fri', label: 'Friday' },
  { value: 'sat', label: 'Saturday' },
  { value: 'sun', label: 'Sunday' },
  { value: 'mon', label: 'Monday' },
  { value: 'tue', label: 'Tuesday' },
  { value: 'wed', label: 'Wednesday' },
  { value: 'thu', label: 'Thursday' },
] as const

export const CHARTS: ChartDef[] = [
  { key: 'opening', name: 'Opening weekends', splits: ['mpaa', 'month', 'season'], money: true, theaters: false },
  { key: 'opening_day', name: 'Opening days', splits: ['mpaa', 'month', 'season'], money: true, theaters: false, daily: true },
  { key: 'opening_week', name: 'Opening weeks', money: true, theaters: false, daily: true },
  {
    key: 'weekend',
    name: 'Biggest weekends by week',
    opts: Array.from({ length: 11 }, (_, i) => ({ value: String(i + 2), label: nth(i + 2) })),
    money: true,
    theaters: false,
  },
  { key: 'single_day', name: 'Single days', money: true, theaters: false, daily: true },
  {
    key: 'day_of_week',
    name: 'Days of the week',
    opts: WEEKDAYS.map((d) => ({ value: d.value, label: d.label.slice(0, 3) })),
    money: true,
    theaters: false,
    daily: true,
  },
  { key: 'fastest', name: 'Fastest to (weekends)', opts: MILESTONES.map((m) => ({ value: m, label: milestone(m) })), money: false, theaters: false },
  {
    key: 'fastest_days',
    name: 'Fastest to (days)',
    opts: MILESTONES.map((m) => ({ value: m, label: milestone(m) })),
    money: false,
    theaters: false,
    daily: true,
  },
  { key: 'slowest', name: 'Slowest to (weekends)', opts: MILESTONES.map((m) => ({ value: m, label: milestone(m) })), money: false, theaters: false },
  { key: 'widest_opening', name: 'Widest openings', splits: ['mpaa'], money: false, theaters: true },
  { key: 'widest', name: 'Widest releases', splits: ['mpaa'], money: false, theaters: true },
  { key: 'opening_avg', name: `Opening theater averages (${WIDE}+ theaters)`, money: true, theaters: true },
  { key: 'weekend_avg', name: `Weekend theater averages (${WIDE}+ theaters)`, money: true, theaters: true },
  {
    key: 'second_drop',
    name: 'Smallest second-weekend drops',
    opts: [
      { value: '600', label: '600+ theaters' },
      { value: '2500', label: '2,500+' },
      { value: '3000', label: '3,000+' },
    ],
    money: false,
    theaters: true,
  },
]

export function chartDef(key: string | null): ChartDef | undefined {
  return CHARTS.find((c) => c.key === key)
}

/** The charts that count to a milestone: their figure is weekends or days, their date the day it was reached. */
export function isMilestone(chart: RecordChart): boolean {
  return chart === 'fastest' || chart === 'slowest' || chart === 'fastest_days'
}

/**
 * The weekend chart a day belongs to, for a link (/weekend?date=): a Friday or Saturday goes to
 * that Sunday; any other day stays, since the weekend page shows the last weekend on or before it.
 */
export function weekendOf(day: string): string {
  const d = new Date(`${day}T00:00:00Z`)
  const dow = d.getUTCDay()
  if (dow !== 5 && dow !== 6) return day
  d.setUTCDate(d.getUTCDate() + 7 - dow)
  return d.toISOString().slice(0, 10)
}

function nth(n: number): string {
  return n === 2 ? '2nd' : n === 3 ? '3rd' : `${n}th`
}

/** "$100M" for '100'. */
function milestone(millions: string): string {
  return `$${millions}M`
}

export function seasonName(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** One chart's place: which chart, option and split. */
export interface ChartPick {
  chart: RecordChart
  opt: string | null
  split: Split
  /** The rating, month ('7') or season. */
  splitValue: string | null
}

/** A chart's title: "Biggest July opening weekends", "Fastest to $100 million". */
export function chartTitle(p: ChartPick): string {
  const rated = p.split === 'mpaa' && p.splitValue ? `, rated ${p.splitValue}` : ''
  switch (p.chart) {
    case 'opening':
    case 'opening_day': {
      const what = p.chart === 'opening' ? 'opening weekends' : 'opening days'
      if (p.split === 'month' && p.splitValue) return `Biggest ${MONTH_NAMES[Number(p.splitValue) - 1] ?? ''} ${what}`
      if (p.split === 'season' && p.splitValue) return `Biggest ${p.splitValue} ${what}`
      return `Biggest ${what}${rated}`
    }
    case 'opening_week':
      return 'Biggest opening weeks'
    case 'weekend':
      return `Biggest ${nth(Number(p.opt))} weekends`
    case 'single_day':
      return 'Biggest single days'
    case 'day_of_week':
      return `Biggest ${WEEKDAYS.find((d) => d.value === p.opt)?.label ?? 'day'}s`
    case 'fastest':
      return `Fastest to $${p.opt} million (weekends)`
    case 'fastest_days':
      return `Fastest to $${p.opt} million (days)`
    case 'slowest':
      return `Slowest to $${p.opt} million (weekends)`
    case 'widest_opening':
      return `Widest openings${rated}`
    case 'widest':
      return `Widest releases${rated}`
    case 'opening_avg':
      return `Best opening theater averages (${WIDE}+ theaters)`
    case 'weekend_avg':
      return `Best weekend theater averages (${WIDE}+ theaters)`
    case 'second_drop':
      return `Smallest second-weekend drops (opened in ${Number(p.opt).toLocaleString('en-US')}+ theaters)`
  }
}

/** The /records query string for a chart, with any other parameters (date, measure, hl, page). */
export function chartQuery(p: ChartPick, extra: Record<string, string | number | null> = {}): Record<string, string | number | null> {
  return {
    chart: p.chart,
    opt: p.opt,
    mpaa: p.split === 'mpaa' ? p.splitValue : null,
    month: p.split === 'month' ? p.splitValue : null,
    season: p.split === 'season' ? p.splitValue : null,
    ...extra,
  }
}

/** The figure an entry ranks by, for display: dollars in the measure, theaters, a percent or weekends. */
export function figure(chart: RecordChart, value: number | null, measure: Measure, cpiFactor: number | null): string {
  if (value === null) return '–'
  switch (chart) {
    case 'widest_opening':
    case 'widest':
      return count(value)
    case 'second_drop': {
      const p = value * 100
      return `${p > 0 ? '+' : ''}${p.toFixed(1)}%`
    }
    case 'fastest':
    case 'slowest':
      return `${value} weekend${value === 1 ? '' : 's'}`
    case 'fastest_days':
      return `${value} day${value === 1 ? '' : 's'}`
    default:
      return measureValue(measure, value, cpiFactor)
  }
}

/** The figure column's heading. */
export function figureHeading(chart: RecordChart, measure: Measure): string {
  switch (chart) {
    case 'widest_opening':
    case 'widest':
      return 'Theaters'
    case 'second_drop':
      return 'Change'
    case 'fastest':
    case 'slowest':
    case 'fastest_days':
      return 'Took'
    case 'opening_avg':
    case 'weekend_avg':
      return measure === 'admissions' ? 'Tickets a theater' : 'Per theater'
    default:
      return measure === 'nominal' ? 'Gross' : measure === 'cpi' ? 'Adjusted gross' : 'Est. tickets'
  }
}
