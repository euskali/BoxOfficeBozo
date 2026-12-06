import type { Row } from '../db/rows'

export interface ReignPoint {
  day: string
  value: number
}

/** One film's time as the all-time #1. */
export interface Reign {
  id: string
  title: string
  /** The day it became #1. */
  from: string
  /** The day the next one took over (or no film had a total); null while it's still #1. */
  until: string | null
  /** Its total the day it took over, then on each day the total changed while it was #1, in display units. */
  points: ReignPoint[]
  /** From a trade paper's lists of rentals, before the weekend charts: drawn dashed. */
  rental?: boolean
  /** What the chart's tooltip says about its time on top, when it isn't from one day to another. */
  held?: string
}

/** One film's run at the top of a trade paper's all-time lists (list_champions.sql). */
export interface ListRun {
  publication: string
  /** The first and last list it topped in a row, and how many lists that is. */
  first: string
  last: string
  lists: number
  /** Its page here, if it has one, and its title and year (the site's, else as printed). */
  id: string | null
  title: string
  year: number | null
  /** Its figure on the first list it topped (rentals when rental); null when the list gives none. */
  amount: number | null
  rental: boolean
  /** The #1 of the list before, as printed, and its page here. */
  passed: string | null
  passedId: string | null
  /** Its figure on each list it topped. */
  points: ReignPoint[]
}

/** list_champions.sql rows, one per list, as one run per film at the top. */
export function toListRuns(rows: Row[]): ListRun[] {
  const out: ListRun[] = []
  let key: string | null = null
  for (const r of rows) {
    const k = `${String(r.publication)}|${String(r.run)}`
    const day = String(r.list_date)
    const amount = typeof r.amount_usd === 'number' ? r.amount_usd : null
    const last = out[out.length - 1]
    if (last && k === key) {
      last.last = day
      last.lists += 1
      last.rental &&= r.is_rental === true
      if (amount !== null) last.points.push({ day, value: amount })
      continue
    }
    key = k
    const id = typeof r.title_id === 'string' ? r.title_id : null
    out.push({
      publication: String(r.publication),
      first: day,
      last: day,
      lists: 1,
      id,
      title: String((id ? r.film_title : null) ?? r.title),
      year: typeof r.film_year === 'number' ? r.film_year : typeof r.year === 'number' ? r.year : null,
      amount,
      rental: r.is_rental === true,
      passed: typeof r.passed === 'string' ? r.passed : null,
      passedId: typeof r.passed_id === 'string' ? r.passed_id : null,
      points: amount === null ? [] : [{ day, value: amount }],
    })
  }
  return out
}

const yearOf = (day: string) => day.slice(0, 4)

/** "1949 to 1960 (12 lists)", "1961 (1 list)": the years of the lists a run topped. */
export function listSpan(run: ListRun): string {
  const years = run.first === run.last ? yearOf(run.first) : `${yearOf(run.first)} to ${yearOf(run.last)}`
  return `${years} (${run.lists} list${run.lists === 1 ? '' : 's'})`
}

/**
 * The runs as reigns for the record chart, ahead of the weekend charts' reigns: each holds until
 * the next run's first list, and the last until `next` (the first weekend chart's #1), if given.
 */
export function listReigns(runs: ListRun[], next: string | null): Reign[] {
  return runs
    .filter((r) => r.points.length > 0)
    .map((r, i, all) => ({
      id: r.id ?? `list:${r.title}`,
      title: r.title,
      from: r.first,
      until: all[i + 1]?.first ?? (next && next > r.last ? next : r.last),
      points: r.points,
      rental: r.rental,
      held: `#1 on ${r.publication}'s lists, ${listSpan(r)}`,
    }))
}

/**
 * champions.sql rows, with the champions' own totals from showdown.sql, as one reign each: the
 * total it took over with, then every later total until the next one took over. Values are
 * multiplied by `factor` (for CPI dollars).
 */
export function toReigns(champions: Row[], totals: Row[], factor = 1): Reign[] {
  const byId = new Map<string, Row[]>()
  for (const r of totals) {
    const id = String(r.title_id)
    const list = byId.get(id) ?? []
    list.push(r)
    byId.set(id, list)
  }
  const out: Reign[] = []
  for (const c of champions) {
    if (typeof c.value !== 'number') continue
    const id = String(c.title_id)
    const from = String(c.took_over)
    const until = typeof c.until === 'string' ? c.until : null
    const points: ReignPoint[] = [{ day: from, value: c.value * factor }]
    const later = (byId.get(id) ?? [])
      .filter((r) => typeof r.value === 'number' && String(r.as_of) > from && (until === null || String(r.as_of) < until))
      .sort((a, b) => String(a.as_of).localeCompare(String(b.as_of)))
    for (const r of later) points.push({ day: String(r.as_of), value: (r.value as number) * factor })
    out.push({ id, title: String(c.title ?? id), from, until, points })
  }
  return out
}
