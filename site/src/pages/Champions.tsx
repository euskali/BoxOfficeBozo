import { Fragment, useMemo } from 'react'
import { Link } from 'react-router'
import { FilmLink, hasBaseline, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { BaselineMark, FlagLegend } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import RecordChart from '../components/RecordChart'
import TableBox from '../components/TableBox'
import YearFilter, { parseYear } from '../components/YearFilter'
import { useQuery } from '../db/useQuery'
import { listReigns, listSpan, toListRuns, toReigns, type ListRun } from '../lib/champions'
import { dayToDate, longDay, MEASURE_LONG, MEASURE_NAMES, measureValue, money, shortDay } from '../lib/format'
import { useCpiDollars, useLatestDate, useView } from '../lib/view'
import { champions, listChampions, MEASURES, showdown } from '../queries'
import { listHref } from './Lists'

/** "3 weeks", "5 months", "2 years", "12 years, 4 months": from one date to another. */
export function heldFor(from: string, to: string): string {
  const a = dayToDate(from)
  const b = dayToDate(to)
  const days = Math.round((b.getTime() - a.getTime()) / 86_400_000)
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`
  if (days < 7) return plural(days, 'day')
  if (days < 63) return plural(Math.round(days / 7), 'week')
  // To the nearest month (an average month is 30.44 days), so 52 weeks is 12 months.
  const months = Math.round(days / 30.4375)
  if (months < 24) return plural(months, 'month')
  const years = Math.floor(months / 12)
  const rest = months % 12
  return rest ? `${plural(years, 'year')}, ${plural(rest, 'month')}` : plural(years, 'year')
}

/** The #1 of each of Variety's January lists before the weekend charts, one row per film's run. */
function ListRuns({ runs }: { runs: ListRun[] }) {
  const rentals = runs.every((r) => r.rental)
  return (
    <>
      <div className="box mb-3 p-2">
        <p className="m-0">
          <b>Rentals, not grosses.</b> Variety&rsquo;s figures are what the theaters paid the distributors in the
          U.S. and Canada: their share of the ticket sales, not the ticket sales. A film&rsquo;s gross was always more,
          so the chart draws these dashed and they aren&rsquo;t ranked with the grosses.
        </p>
      </div>
      <TableBox label="Before 1982">
        <table className="grid-table w-full">
          <caption className="sr-only">The #1 film on Variety&rsquo;s all-time lists, 1949 to 1980</caption>
          <thead>
            <tr>
              <th scope="col">First #1 on</th>
              <th scope="col">Film</th>
              <th scope="col" className="num">
                Year
              </th>
              <th scope="col" className="num">
                {rentals ? 'Rentals then' : 'Figure then'}
              </th>
              <th scope="col">Passed</th>
              <th scope="col">#1 on the lists of</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r, i) => (
              <tr key={`${r.publication}|${r.first}`}>
                <td className="whitespace-nowrap">
                  <Link to={listHref(r.publication, r.first, false)}>
                    {r.publication}, {shortDay(r.first)}
                  </Link>
                </td>
                <td>{r.id ? <FilmLink id={r.id} title={r.title} /> : r.title}</td>
                <td className="num">{r.year ?? ''}</td>
                <td className="num">
                  {r.amount === null ? '–' : money(r.amount)}
                  {!rentals && r.rental && ' r'}
                </td>
                <td>
                  {r.passedId ? (
                    <FilmLink id={r.passedId} title={r.passed} />
                  ) : r.passed ? (
                    r.passed
                  ) : (
                    <span className="text-muted">{i === 0 ? 'first list here' : 'none'}</span>
                  )}
                </td>
                <td>{listSpan(r)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
      {!rentals && runs.some((r) => r.rental) && <p className="text-small">r = rentals, not gross.</p>}
    </>
  )
}

export default function Champions() {
  const { params, measure, link } = useView()
  const fromYear = parseYear(params.get('from'))
  const toYear = parseYear(params.get('to'))
  const { latest, error: latestError } = useLatestDate()
  const cpi = useCpiDollars('today', undefined, measure === 'cpi')
  const q = useQuery(champions({ measure, fromYear, toYear }))
  const rows = q.rows
  // the champions' own totals, for the chart
  const ids = useMemo(() => [...new Set((rows ?? []).map((r) => String(r.title_id)))], [rows])
  const totals = useQuery(ids.length ? showdown({ titleIds: ids, measure }) : null)
  const factor = measure === 'cpi' ? cpi.factor : 1
  const reigns = useMemo(
    () =>
      rows && !q.stale && totals.rows && !totals.stale && factor !== null ? toReigns(rows, totals.rows, factor) : null,
    [rows, q.stale, totals.rows, totals.stale, factor],
  )
  // Before 1982, from Variety's January lists: rentals, so only beside the grosses, with no years set.
  const showLists = measure === 'nominal' && fromYear === null && toYear === null
  const lq = useQuery(showLists ? listChampions() : null)
  const runs = useMemo(() => (showLists && lq.rows && !lq.stale ? toListRuns(lq.rows) : null), [showLists, lq.rows, lq.stale])
  const listsDone = !showLists || runs !== null || lq.error !== undefined
  const chartReigns = useMemo(
    () => (reigns && listsDone ? [...listReigns(runs ?? [], reigns[0]?.from ?? null), ...reigns] : null),
    [reigns, runs, listsDone],
  )
  const hasRuns = runs !== null && runs.length > 0
  const error = q.error ?? latestError
  const years =
    fromYear !== null || toYear !== null
      ? `, films released ${fromYear !== null && toYear !== null ? `${fromYear}–${toYear}` : fromYear !== null ? `${fromYear} or later` : `${toYear} or earlier`}`
      : ''
  const changes = rows ? rows.filter((r) => str(r.passed_id)).length : 0

  return (
    <>
      <PageHead
        section="All-Time Leaderboard"
        crumbs={[{ label: 'Leaderboard', to: '/leaderboard' }, { label: 'Every #1' }]}
        title="Every film that was #1 all time"
      >
        <p>
          The film at the top of the all-time list on every date since 1982, and the day the next one passed it.
          Before that, the film at the top of Variety&rsquo;s list each January. Each date links to the whole list
          as it stood that day.
        </p>
      </PageHead>

      <div className="box controls mb-3 p-2">
        <nav aria-label="Measure">
          <span className="font-bold">Measure:</span>{' '}
          {MEASURES.map((m, i) => (
            <Fragment key={m}>
              {i > 0 && <span aria-hidden="true"> | </span>}
              {m === measure ? (
                <b aria-current="true" className="current-choice">
                  {MEASURE_NAMES[m]}
                </b>
              ) : (
                <Link to={link({ m })}>{MEASURE_NAMES[m]}</Link>
              )}
            </Fragment>
          ))}
        </nav>
        <YearFilter fromYear={fromYear} toYear={toYear} />
      </div>

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what="the #1 films" minHeight={400} />}

      {rows && (
        <>
          <h2 className="sub-bar">
            #1 by {measure === 'admissions' ? 'tickets sold' : measure === 'cpi' ? 'gross adjusted for inflation' : 'gross'}
            {years}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {rows.length === 0 ? (
            <p>No films match{years ? ' those years' : ''}. Our charts start in 1982.</p>
          ) : (
            <>
              <p>
                {changes === 0
                  ? `One film has been #1 the whole time, since ${longDay(String(rows[0]!.took_over))}.`
                  : `The top spot changed hands ${changes === 1 ? 'once' : `${changes} times`} after ${longDay(String(rows[0]!.took_over))}.`}
              </p>
              {chartReigns && chartReigns.length > 0 && (
                <div className="mb-3">
                  <RecordChart reigns={chartReigns} end={latest ?? null} measure={measure} />
                </div>
              )}
              {hasRuns && (
                <>
                  <h3 className="mt-3 mb-1 font-bold">Before 1982: Variety&rsquo;s lists</h3>
                  <p>
                    Before our weekend charts, we go by Variety. Each January it printed a list of the biggest films of
                    all time. We have one from every January from 1949 to 1980; this is the film at the top of each. A
                    new #1 may have taken over any time in the year before the first list it tops.
                  </p>
                  <ListRuns runs={runs!} />
                  <h3 className="mt-3 mb-1 font-bold">1982 on: our weekend charts</h3>
                </>
              )}
              <TableBox label="Every #1">
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    Every all-time #1 by {MEASURE_LONG[measure]}{years}, and when it took over
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Took over</th>
                      <th scope="col">Film</th>
                      <th scope="col" className="num">
                        Year
                      </th>
                      <th scope="col" className="num">
                        {measure === 'admissions' ? 'Tickets then' : measure === 'cpi' ? `Total then (${cpi.label})` : 'Total then'}
                      </th>
                      <th scope="col">Passed</th>
                      <th scope="col">Stayed #1</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => {
                      const day = String(r.took_over)
                      const until = str(r.until)
                      const passed = str(r.passed_id)
                      return (
                        <tr key={`${day}|${String(r.title_id)}`} className={until === null ? 'hl' : undefined}>
                          <td className="whitespace-nowrap">
                            <Link to={`/leaderboard${link({ date: day })}`}>{shortDay(day)}</Link>
                          </td>
                          <td>
                            <FilmLink id={r.title_id} title={r.title} />
                            <BaselineMark baseline={r.baseline} rental={r.baseline_is_rental} />
                          </td>
                          <td className="num">{num(r.year)}</td>
                          <td className="num">{measureValue(measure, num(r.value), cpi.factor)}</td>
                          <td>
                            {passed ? (
                              <FilmLink id={passed} title={r.passed} />
                            ) : (
                              <span className="text-muted">{i === 0 ? 'first #1 here' : 'none'}</span>
                            )}
                          </td>
                          <td>
                            {until
                              ? heldFor(day, until)
                              : latest
                                ? `${heldFor(day, latest)} so far`
                                : 'still #1'}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </TableBox>
              <FlagLegend baseline={hasBaseline(rows, false)} rental={hasBaseline(rows, true)} />
            </>
          )}
          <pre className="notes">{`DATA NOTES
==========
* A film takes over on the weekend its total
  passes the old #1's, on our weekend charts.
* Charts start in 1982. The first #1 is the
  biggest film then, counting a sourced total
  from before 1982 where we have one (marked).
* With "Released" years set, the list starts
  empty, so the first #1s can be small films
  from the first weeks of those years.${hasRuns ? `
* Before 1982: the #1 of each of Variety's
  January all-time lists, 1949 to 1980, in
  rentals. See them all on Old all-time lists.` : showLists ? '' : `
* Variety's lists from before 1982 show
  with Gross and no years set.`}${measure === 'cpi' ? `
* CPI-adjusted totals are in ${cpi.label}.` : ''}`}</pre>
        </>
      )}
    </>
  )
}
