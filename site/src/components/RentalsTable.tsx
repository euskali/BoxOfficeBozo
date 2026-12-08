import { Link } from 'react-router'
import type { Row } from '../db/rows'
import { money, shortDay } from '../lib/format'
import { listHref } from '../pages/Lists'
import { FilmLink, num, str } from './Cells'
import { RentalMark } from './Flags'
import RankChange from './RankChange'
import TableBox from './TableBox'

/** The list a film's figure is from, linked: "Jan 10 1962" (Variety's), else with the paper's name. */
export function ListLink({ publication, listDate }: { publication: unknown; listDate: unknown }) {
  const paper = String(publication)
  const day = String(listDate)
  return (
    <Link to={listHref(paper, day)} aria-label={`${paper}, ${shortDay(day)}`}>
      {paper === 'Variety' ? shortDay(day) : `${paper}, ${shortDay(day)}`}
    </Link>
  )
}

/**
 * The all-time list before 1982, by film rentals (rentals_leaderboard.sql): rank, title (linked
 * when the film has a page here), year, rentals and the list the figure is from. `compareTo`
 * adds the "vs" column; `me` bolds that film's row (a film page), `hl` highlights one.
 */
export default function RentalsTable({
  rows,
  caption,
  compareTo,
  me,
  hl,
}: {
  rows: Row[]
  caption: string
  compareTo?: string | null
  me?: string
  hl?: string | null
}) {
  return (
    <TableBox label={caption}>
      <table className="grid-table w-full">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" className="num">
              Rank
            </th>
            {compareTo !== undefined && <th scope="col">vs {compareTo ? shortDay(compareTo) : ''}</th>}
            <th scope="col">Title</th>
            <th scope="col" className="num">
              Year
            </th>
            <th scope="col" className="num" aria-sort="descending">
              Rentals <span aria-hidden="true">▼</span>
            </th>
            <th scope="col">Variety&rsquo;s list</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const id = str(r.title_id)
            const mine = me !== undefined && id === me
            return (
              <tr
                key={String(r.film_key)}
                className={mine || (hl && id === hl) ? 'hl' : undefined}
                aria-current={mine ? 'true' : undefined}
              >
                <th scope="row" className="num">
                  {num(r.rank)}
                </th>
                {compareTo !== undefined && (
                  <td>
                    <RankChange rank={num(r.rank) ?? 0} prev={num(r.prev_rank)} />
                  </td>
                )}
                <td>
                  {mine ? <b>{String(r.title)}</b> : id ? <FilmLink id={id} title={r.title} /> : String(r.title)}
                  <RentalMark />
                </td>
                <td className="num">{num(r.year) ?? ''}</td>
                <td className="num sorted">{money(num(r.amount_usd) ?? 0)}</td>
                <td className="whitespace-nowrap">
                  <ListLink publication={r.publication} listDate={r.list_date} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}
