import type { Row } from '../db/rows'
import type { Day, Measure } from '../queries'

/** At most this many films in one showdown. */
export const MAX_FILMS = 5

/** Some match-ups to start from (IMDb ids, as the films' pages use). */
export const SHOWDOWN_EXAMPLES: { label: string; ids: string[] }[] = [
  { label: 'Titanic vs Avatar vs Star Wars: The Force Awakens', ids: ['tt0120338', 'tt0499549', 'tt2488496'] },
  { label: 'Barbie vs Oppenheimer', ids: ['tt1517268', 'tt15398776'] },
  { label: 'E.T. vs Star Wars', ids: ['tt0083866', 'tt0076759'] },
  { label: "Marvel's The Avengers vs Avengers: Endgame", ids: ['tt0848228', 'tt4154796'] },
  { label: 'Jurassic World vs Top Gun: Maverick', ids: ['tt0369610', 'tt1745960'] },
]

/** The Showdown page for these films. */
export function showdownHref(ids: string[]): string {
  return `/showdown?f=${ids.join(',')}`
}

/** One colour per film, in pick order: the sign's primaries first, dark enough for white ground. */
export const COLORS = ['#cc0000', '#0033cc', '#007a00', '#b35900', '#660099'] as const

/** The weeks the table reports, as far as the longest run reaches. */
export const MILESTONE_WEEKS = [1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 26, 39, 52] as const

/** "First year" shows weeks 1 to 52; "every run" shows them all. */
export const FIRST_YEAR = 52

/** How the films are lined up: by weeks from each one's first chart, or by calendar date. */
export type LineUp = 'week' | 'date'

/** ?by=date lines the films up by calendar date; anything else, by week. */
export function parseLineUp(s: string | null): LineUp {
  return s === 'date' ? 'date' : 'week'
}

export interface Point {
  week: number
  /** The date of the chart the total is from (title_cume's as_of). */
  day: Day
  value: number
}

export interface Run {
  id: string
  title: string
  year: number | null
  /** The first row is a pre-1982 total, counted from 1982-01-01. */
  baseline: boolean
  rental: boolean
  /** Running totals in display units (CPI dollars already converted), oldest first. */
  points: Point[]
}

/** title_ids from ?f=, in order, without repeats or junk, at most MAX_FILMS. */
export function parseIds(s: string | null): string[] {
  const out: string[] = []
  for (const id of (s ?? '').split(',')) {
    const t = id.trim()
    if (/^[A-Za-z0-9_:.-]{1,40}$/.test(t) && !out.includes(t)) out.push(t)
  }
  return out.slice(0, MAX_FILMS)
}

/** showdown.sql rows as one run per film, values times `factor` (for CPI dollars). */
export function toRuns(rows: Row[], factor = 1): Run[] {
  const runs = new Map<string, Run>()
  for (const r of rows) {
    const id = String(r.title_id)
    let run = runs.get(id)
    if (!run) {
      run = {
        id,
        title: String(r.title ?? id),
        year: typeof r.year === 'number' ? r.year : null,
        baseline: r.baseline === true,
        rental: r.baseline_is_rental === true,
        points: [],
      }
      runs.set(id, run)
    }
    if (typeof r.value === 'number' && typeof r.week === 'number' && typeof r.as_of === 'string') {
      run.points.push({ week: r.week, day: r.as_of, value: r.value * factor })
    }
  }
  return [...runs.values()].filter((run) => run.points.length > 0)
}

/** Only the points up to `lastWeek`. */
export function upTo(run: Run, lastWeek: number): Run {
  return { ...run, points: run.points.filter((p) => p.week <= lastWeek) }
}

/** The running total after `week` (the latest point at or before it), or null before the first. */
export function valueAt(points: Point[], week: number): number | null {
  let v: number | null = null
  for (const p of points) {
    if (p.week > week) break
    v = p.value
  }
  return v
}

/** The first week the total reached `amount`, or null. */
export function weekReaching(points: Point[], amount: number): number | null {
  return points.find((p) => p.value >= amount)?.week ?? null
}

/** The running total on `day` (from the latest chart on or before it), or null before the first. */
export function valueOn(points: Point[], day: Day): number | null {
  let v: number | null = null
  for (const p of points) {
    if (p.day > day) break
    v = p.value
  }
  return v
}

/** The date of the first chart on which the total reached `amount`, or null. */
export function dayReaching(points: Point[], amount: number): Day | null {
  return points.find((p) => p.value >= amount)?.day ?? null
}

/** Every date on which any of the films' totals changed, oldest first. */
export function chartDays(runs: Run[]): Day[] {
  return [...new Set(runs.flatMap((r) => r.points.map((p) => p.day)))].sort()
}

/** Round amounts worth asking "how many weeks to reach" about, up to the biggest total. */
export function thresholds(measure: Measure, biggest: number): number[] {
  const steps =
    measure === 'admissions'
      ? [10e6, 25e6, 50e6, 75e6, 100e6, 150e6, 200e6, 250e6]
      : [100e6, 200e6, 300e6, 400e6, 500e6, 600e6, 700e6, 800e6, 900e6, 1e9, 1.5e9, 2e9, 3e9, 4e9]
  return steps.filter((s) => s <= biggest)
}

/** "$450M", "$1.2B", "38.5M" (tickets): for chart axes and thresholds. */
export function short(measure: Measure, n: number): string {
  const unit = measure === 'admissions' ? '' : '$'
  if (Math.abs(n) >= 1e9) return `${unit}${+(n / 1e9).toFixed(2)}B`
  if (Math.abs(n) >= 1e6) return `${unit}${+(n / 1e6).toFixed(1)}M`
  if (Math.abs(n) >= 1e3) return `${unit}${+(n / 1e3).toFixed(1)}K`
  return `${unit}${Math.round(n)}`
}
