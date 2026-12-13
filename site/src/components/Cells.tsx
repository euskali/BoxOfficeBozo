import { Link } from 'react-router'
import type { Row } from '../db/rows'
import { MEASURE_NAMES } from '../lib/format'
import type { Measure } from '../queries'
import BcMark from './BcMark'

/**
 * A film link: "Titanic" (the year goes in its own column or after it). In Blank Check mode a film
 * the podcast covered gets its episode marks after the link, unless `marks` is false.
 */
export function FilmLink({ id, title, marks = true }: { id: unknown; title: unknown; marks?: boolean }) {
  return (
    <>
      <Link to={`/film/${encodeURIComponent(String(id))}`}>{String(title ?? id)}</Link>
      {marks && <BcMark titleId={id} />}
    </>
  )
}

export function PersonLink({ id, name }: { id: unknown; name: unknown }) {
  return <Link to={`/person/${encodeURIComponent(String(id))}`}>{String(name ?? id)}</Link>
}

/** The years of a company's films here: "1941–2022", or one year. */
export function companyYears(r: Row): string | null {
  const a = num(r.first_year)
  const b = num(r.last_year)
  if (a === null || b === null) return null
  return a === b ? String(a) : `${a}–${b}`
}

/**
 * What tells a production company from another with the same name (Wikidata has two "Warner Bros.
 * Pictures"): the years of its films here, or its Wikidata ID when those match too. Null for a
 * name no other company has.
 */
export function companyNote(r: Row): string | null {
  if (r.shared_name !== true) return null
  const years = companyYears(r)
  return r.same_years === true || !years ? `Wikidata ${String(r.company_id)}` : `films ${years}`
}

/** A production company, linked to its page (named by its Wikidata ID when it has no name). */
export function CompanyLink({ id, name, note }: { id: unknown; name: unknown; note?: string | null }) {
  return (
    <>
      <Link to={`/company/${encodeURIComponent(String(id))}`}>{String(name ?? id)}</Link>
      {note && <span className="text-muted"> ({note})</span>}
    </>
  )
}

/** A genre, linked to its page. */
export function GenreLink({ id, name }: { id: unknown; name: unknown }) {
  return <Link to={`/genre/${encodeURIComponent(String(id))}`}>{String(name ?? id)}</Link>
}

/**
 * What tells a franchise from another with the same name: the years of its films here, or its
 * Wikidata ID when those match too. Null for a name no other franchise has.
 */
export function franchiseNote(r: Row): string | null {
  if (r.shared_name !== true) return null
  const years = companyYears(r)
  return r.same_years === true || !years ? `Wikidata ${String(r.franchise_id)}` : `films ${years}`
}

/** A franchise, linked to its page (named by its Wikidata ID when it has no name). */
export function FranchiseLink({ id, name, note }: { id: unknown; name: unknown; note?: string | null }) {
  return (
    <>
      <Link to={`/franchise/${encodeURIComponent(String(id))}`}>{String(name ?? id)}</Link>
      {note && <span className="text-muted"> ({note})</span>}
    </>
  )
}

/** A distributor as charted, linked to the studio it counts toward (plain text without one). */
export function StudioLink({ id, name }: { id: unknown; name: unknown }) {
  if (name === null || name === undefined) return <>–</>
  if (id === null || id === undefined) return <>{String(name)}</>
  return <Link to={`/studio/${encodeURIComponent(String(id))}`}>{String(name)}</Link>
}

/**
 * A column header that sorts the list by a measure: the current one shows ▼ and aria-sort, the
 * others link to it.
 */
export function MeasureHeader({
  m,
  current,
  href,
  label,
}: {
  m: Measure
  current: Measure
  href: string
  label?: string
}) {
  const text = label ?? MEASURE_NAMES[m]
  return (
    <th scope="col" className="num" aria-sort={m === current ? 'descending' : undefined}>
      {m === current ? (
        <>
          {text} <span aria-hidden="true">▼</span>
        </>
      ) : (
        <Link to={href} className="th-link">
          {text}
        </Link>
      )}
    </th>
  )
}

export const num = (v: unknown): number | null => (typeof v === 'number' ? v : null)
export const str = (v: unknown): string | null => (typeof v === 'string' ? v : null)

/**
 * A film's rows split by release (release_id), in the order of each release's first row, for a table
 * that names each release in a row above its rows (ReleaseRow) instead of a column repeating it.
 */
export function byRelease(rows: Row[]): { id: string; label: string; rows: Row[] }[] {
  const groups = new Map<string, { id: string; label: string; rows: Row[] }>()
  for (const r of rows) {
    const id = String(r.release_id)
    let g = groups.get(id)
    if (!g) groups.set(id, (g = { id, label: str(r.label) ?? 'Original release', rows: [] }))
    g.rows.push(r)
  }
  return [...groups.values()]
}

/** The row naming a release above its rows (byRelease), across all `columns`. */
export function ReleaseRow({ label, columns }: { label: string; columns: number }) {
  return (
    <tr className="group-row">
      <th scope="rowgroup" colSpan={columns}>
        {label}
      </th>
    </tr>
  )
}

/** True when any row has a baseline flag (of the given kind), for the table's legend. */
export function hasBaseline(rows: Row[], rental: boolean): boolean {
  return rows.some((r) => r.baseline === true && (r.baseline_is_rental === true) === rental)
}
