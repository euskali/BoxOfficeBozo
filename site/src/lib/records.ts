import type { Measure, RecordChart } from '../queries'
import { count, measureValue } from './format'

/**
 * The record charts (record_entries.sql): the kinds of chart on a Box Office Mojo release's
 * Rankings tab that weekend charts can answer. Their names, options and splits, for the
 * /records page and each film's time machine.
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
/** The first weekend whose chart has every theater count (record_entries.sql: stat695data's charts don't). */
export const THEATERS_FROM = '2017-01-08'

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
  /** It reads theater counts, so it starts in 2017. */
  theaters: boolean
}

const MILESTONES = Array.from({ length: 17 }, (_, i) => String(100 + i * 50))

export const CHARTS: ChartDef[] = [
  { key: 'opening', name: 'Opening weekends', splits: ['mpaa', 'month', 'season'], money: true, theaters: false },
  {
    key: 'weekend',
    name: 'Biggest weekends by week',
    opts: Array.from({ length: 11 }, (_, i) => ({ value: String(i + 2), label: nth(i + 2) })),
    money: true,
    theaters: false,
  },
  { key: 'fastest', name: 'Fastest to', opts: MILESTONES.map((m) => ({ value: m, label: milestone(m) })), money: false, theaters: false },
  { key: 'slowest', name: 'Slowest to', opts: MILESTONES.map((m) => ({ value: m, label: milestone(m) })), money: false, theaters: false },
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
    case 'opening': {
      if (p.split === 'month' && p.splitValue) return `Biggest ${MONTH_NAMES[Number(p.splitValue) - 1] ?? ''} opening weekends`
      if (p.split === 'season' && p.splitValue) return `Biggest ${p.splitValue} opening weekends`
      return `Biggest opening weekends${rated}`
    }
    case 'weekend':
      return `Biggest ${nth(Number(p.opt))} weekends`
    case 'fastest':
      return `Fastest to $${p.opt} million`
    case 'slowest':
      return `Slowest to $${p.opt} million`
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
      return 'Took'
    case 'opening_avg':
    case 'weekend_avg':
      return measure === 'admissions' ? 'Tickets a theater' : 'Per theater'
    default:
      return measure === 'nominal' ? 'Gross' : measure === 'cpi' ? 'Adjusted gross' : 'Est. tickets'
  }
}
