import { Link } from 'react-router'
import { BaselineMark, FlagLegend } from '../components/Flags'
import { FilmLink, hasBaseline, MeasureHeader, num } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import RankChange from '../components/RankChange'
import TableBox from '../components/TableBox'
import YearFilter, { parseYear } from '../components/YearFilter'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import RentalsTable from '../components/RentalsTable'
import RentalsSwitch, { rentalsOut } from '../components/RentalsSwitch'
import { useQuery } from '../db/useQuery'
import { addYears, FIRST_DAY, FIRST_LIST_DAY } from '../lib/dates'
import { count, longDay, MEASURE_LONG, measureValue, money, shortDay } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { leaderboard, rentalsLeaderboard } from '../queries'

const PAGE_SIZE = 100

export default function Leaderboard() {
  const { params, measure, cpiBasis, link } = useView()
  const { asOf, latest, error: latestError } = useAsOf(FIRST_LIST_DAY)
  // before 1982 the list is film rentals from Variety's all-time lists, ranked apart from gross
  const early = asOf !== undefined && asOf < FIRST_DAY
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const fromYear = parseYear(params.get('from'))
  const toYear = parseYear(params.get('to'))
  const hl = params.get('hl')
  const out = rentalsOut(params)
  const cpi = useCpiDollars(cpiBasis, asOf, !early)
  const compareTo = asOf ? addYears(asOf, -1) : null
  const offset = (page - 1) * PAGE_SIZE
  // two queries, so neither table ever shows the other's rows while the new ones load
  const gross = useQuery(
    asOf && !early ? leaderboard({ asOf, measure, limit: PAGE_SIZE, offset, fromYear, toYear, compareTo, rentalsOut: out }) : null,
  )
  const rentals = useQuery(
    asOf && early ? rentalsLeaderboard({ asOf, limit: PAGE_SIZE, offset, fromYear, toYear, compareTo }) : null,
  )
  const q = early ? rentals : gross
  const rows = q.rows
  const error = q.error ?? latestError
  const total = num(rows?.[0]?.matching) ?? 0
  const leftOut = num(rows?.[0]?.rentals_left_out) ?? 0
  const years =
    fromYear !== null || toYear !== null
      ? ` released ${fromYear !== null && toYear !== null ? `${fromYear}–${toYear}` : fromYear !== null ? `${fromYear} or later` : `${toYear} or earlier`}`
      : ''

  return (
    <>
      <PageHead section="All-Time Leaderboard" crumbs={[{ label: 'Leaderboard' }]} title="All-time domestic box office, as of any date">
        <p>
          The top films of all time in US and Canadian theaters at a particular date. You can rank them by
          gross, by gross adjusted for inflation, or by estimated tickets sold. Before 1982 they&rsquo;re ranked by
          film rentals, from <Link to="/lists">Variety&rsquo;s all-time lists</Link>. See also{' '}
          <Link to="/champions">every film that was #1</Link> and when it took over.
        </p>
      </PageHead>

      {asOf && latest ? (
        <ViewControls asOf={asOf} latest={latest} min={FIRST_LIST_DAY} cpi={cpi}>
          {!early && <RentalsSwitch out={out} />}
          <YearFilter fromYear={fromYear} toYear={toYear} />
        </ViewControls>
      ) : (
        !error && <ControlsSlot height={160} />
      )}

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what="the leaderboard" minHeight={600} />}

      {rows && asOf && early && (
        <>
          <h2 className="sub-bar">
            Top films by film rentals{years}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          <p>
            <b>Before 1982 this list is film rentals, not box office gross.</b> Rentals are what the theaters paid the
            distributors: their share of the ticket sales, not the ticket sales. They come from Variety&rsquo;s
            all-time lists, printed each January. A film keeps its figure from the last list it was on; the last
            column says which list that was. From {longDay(FIRST_DAY)}, the list ranks box office gross from the
            weekend charts.
          </p>
          {rows.length === 0 ? (
            <p>
              {years
                ? 'No films match those years on this date.'
                : `Variety’s first all-time list we have is from ${longDay(FIRST_LIST_DAY)}.`}
            </p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <RentalsTable
                rows={rows}
                caption={`All-time list by film rentals${years} as of ${longDay(asOf)}`}
                compareTo={compareTo}
                hl={hl}
              />
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <FlagLegend listed />
            </>
          )}
          <pre className="notes">{`DATA NOTES
==========
* Before 1982: Variety's January all-time lists,
  1949 to 1980, each typed in whole down to
  $4,000,000 in rentals. A film missing from a
  list, or whose figure there is too faint to
  read (some of 1950's), keeps its figure from
  an older list.
* A film's figure goes up on the date of the
  first list that shows its re-issue money, and
  down when a list prints a lower one.
* "vs" compares each film's rank with its rank on
  the same date a year earlier. NEW = on no list
  by then.`}</pre>
        </>
      )}

      {rows && asOf && !early && (
        <>
          <h2 className="sub-bar">
            Top {measure === 'admissions' ? 'films by tickets sold' : 'grossing films'}
            {years}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {out && rows.length > 0 && (
            <p>
              {leftOut === 0 ? (
                'No film on this list has a total that includes film rentals from before 1982, so none are left out.'
              ) : (
                <>
                  Leaving out {count(leftOut)} {leftOut === 1 ? 'film whose total includes' : 'films whose totals include'}{' '}
                  film rentals from before 1982. Rentals are the share of the ticket money that went to the distributor,
                  so those totals run low next to gross.{' '}
                  <Link to={link({ rentals: null, page: null })}>Count them</Link> to put them back.
                </>
              )}
            </p>
          )}
          {rows.length === 0 ? (
            <p>No films match{years ? ' those years' : ''} on this date.</p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <TableBox label="Leaderboard">
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    All-time leaderboard{years} as of {longDay(asOf)}, ranked by {MEASURE_LONG[measure]}
                    {out ? ', leaving out totals that include film rentals' : ''}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        Rank
                      </th>
                      <th scope="col">
                        vs {compareTo ? shortDay(compareTo) : ''}
                      </th>
                      <th scope="col">Title</th>
                      <th scope="col" className="num">
                        Year
                      </th>
                      <MeasureHeader m="nominal" current={measure} href={link({ m: 'nominal', page: null })} />
                      <MeasureHeader m="cpi" current={measure} href={link({ m: 'cpi', page: null })} label={`CPI-adj. (${cpi.label})`} />
                      <MeasureHeader m="admissions" current={measure} href={link({ m: 'admissions', page: null })} />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={String(r.title_id)} className={r.title_id === hl ? 'hl' : undefined}>
                        <th scope="row" className="num">
                          {num(r.rank)}
                        </th>
                        <td>
                          <RankChange rank={num(r.rank) ?? 0} prev={num(r.prev_rank)} />
                        </td>
                        <td>
                          <FilmLink id={r.title_id} title={r.title} />
                          <BaselineMark baseline={r.baseline} rental={r.baseline_is_rental} />
                        </td>
                        <td className="num">{num(r.year)}</td>
                        <td className={measure === 'nominal' ? 'num sorted' : 'num'}>
                          {num(r.cume_nominal) === null ? '–' : money(num(r.cume_nominal)!)}
                        </td>
                        <td className={measure === 'cpi' ? 'num sorted' : 'num'}>
                          {measureValue('cpi', num(r.cume_cpi), cpi.factor)}
                        </td>
                        <td className={measure === 'admissions' ? 'num sorted' : 'num'}>
                          {num(r.cume_admissions) === null ? '–' : count(num(r.cume_admissions)!)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableBox>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <FlagLegend baseline={hasBaseline(rows, false)} rental={hasBaseline(rows, true)} />
            </>
          )}
          <pre className="notes">{`DATA NOTES
==========
* "vs" compares each film's rank with its rank on
  the same date a year earlier, in the same list.
  NEW = not on the list then.
* CPI-adjusted dollars deflate each weekend's gross
  by that month's CPI-U (BLS), then show it in
  ${cpi.label}.
* Tickets are estimated: each weekend's gross
  divided by that year's average ticket price (some
  years interpolated).
* Charts start in 1982. Films released earlier
  count only from then, unless we have a sourced
  pre-1982 total (marked). Before 1982 the list
  is film rentals (pick an earlier date).
* Some of those pre-1982 totals are film rentals
  from Variety (marked ‡), not gross. "Leave them
  out" ranks the rest without them.`}</pre>
        </>
      )}
    </>
  )
}
