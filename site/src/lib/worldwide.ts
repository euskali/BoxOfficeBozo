import { money } from './format'

/** Box Office Mojo's worldwide charts start here (the old site's yearly charts). */
export const FIRST_YEAR = 1989

/**
 * A worldwide figure. The old site's charts gave millions to one decimal ("$983.8M") or thousands
 * ("$4.4k"), so those stay that way rather than look exact; the new site's are to the dollar.
 */
export function wwMoney(n: number | null, rounded: boolean): string {
  if (n === null) return '–'
  if (!rounded) return money(n)
  const fmt = (v: number) => v.toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  return n >= 1_000_000 ? `$${fmt(n / 1_000_000)}M` : `$${fmt(n / 1_000)}k`
}

/** "38.9%" of the worldwide gross, or null when either is missing. */
export function share(part: number | null, whole: number | null): string | null {
  if (part === null || whole === null || whole <= 0) return null
  return `${((100 * part) / whole).toFixed(1)}%`
}
