import { Link } from 'react-router'
import type { Row } from '../db/rows'
import { DAILY_SOURCES } from '../lib/daily'
import { count, money, pctChange, shortDay, weekday } from '../lib/format'
import type { Day } from '../queries'
import { num, str } from './Cells'
import { EstimateMark, FlagLegend } from './Flags'
import TableBox from './TableBox'

/**
 * A film's day-by-day run (film_days.sql): a row a day, each date linked to that day's chart, the
 * day shown on the page highlighted. A Release column only when two releases have days.
 */
export default function DayRun({ rows, highlight }: { rows: Row[]; highlight: Day | null }) {
  const multi = new Set(rows.map((r) => r.release_id)).size > 1
  const captures = [...new Set(rows.map((r) => str(r.capture_url)).filter((u): u is string => u !== null))]
  const sources = [...new Set(rows.map((r) => str(r.source)).filter((s): s is string => s !== null))]
  return (
    <>
      <TableBox label="Day by day" maxHeight={480}>
        <table className="grid-table w-full">
          <caption className="sr-only">Every day the film has a daily gross for</caption>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Day</th>
              {multi && <th scope="col">Release</th>}
              <th scope="col" className="num">
                <abbr title="Day of the run">#</abbr>
              </th>
              <th scope="col" className="num">
                Gross
              </th>
              <th scope="col" className="num">
                <abbr title="Change from the day before">± YD</abbr>
              </th>
              <th scope="col" className="num">
                <abbr title="Change from the same day a week before">± LW</abbr>
              </th>
              <th scope="col" className="num">
                Theaters
              </th>
              <th scope="col" className="num">
                To date
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const day = str(r.day)!
              const holiday = str(r.holiday)
              return (
                <tr key={`${day}:${String(r.release_id)}`} className={day === highlight ? 'hl' : undefined}>
                  <th scope="row" className="whitespace-nowrap">
                    <Link to={`/day?date=${day}`}>{shortDay(day)}</Link>
                  </th>
                  <td>
                    {weekday(day)}
                    {holiday && <span className="text-muted"> ({holiday})</span>}
                  </td>
                  {multi && <td>{str(r.label) ?? 'Original'}</td>}
                  <td className="num">{num(r.day_num) ?? '–'}</td>
                  <td className="num">
                    {num(r.gross) === null ? '–' : money(num(r.gross)!)}
                    <EstimateMark estimate={r.is_estimate} />
                  </td>
                  <td className="num">{pctChange(num(r.gross), num(r.yd_gross)) ?? '–'}</td>
                  <td className="num">{pctChange(num(r.gross), num(r.lw_gross)) ?? '–'}</td>
                  <td className="num">{num(r.theaters) === null ? '–' : count(num(r.theaters)!)}</td>
                  <td className="num">{num(r.to_date) === null ? '–' : money(num(r.to_date)!)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </TableBox>
      <FlagLegend dayEstimate={rows.some((r) => r.is_estimate === true)} />
      <p className="text-small">
        Source: the film&rsquo;s daily grosses from {sources.map((s) => DAILY_SOURCES[s] ?? s).join(' and ')}, archived
        in the Wayback Machine
        {captures.length > 0 && (
          <>
            {' '}
            (
            {captures.map((u, i) => (
              <span key={u}>
                {i > 0 && ', '}
                <a href={u}>capture {i + 1}</a>
              </span>
            ))}
            )
          </>
        )}
        . &ldquo;± YD&rdquo; compares with the day before, &ldquo;± LW&rdquo; with the same day a week before. A
        page saved before the run ended stops on the day it was saved.
      </p>
    </>
  )
}
