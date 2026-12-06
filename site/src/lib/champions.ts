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
