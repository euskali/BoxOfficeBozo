import { Fragment, lazy, Suspense, useMemo } from 'react'
import { Link, useNavigate } from 'react-router'
import { FilmLink } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { BaselineMark, FlagLegend } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import SearchBox from '../components/SearchBox'
import TableBox from '../components/TableBox'
import { useQuery } from '../db/useQuery'
import { MEASURE_NAMES, measureValue, shortDay } from '../lib/format'
import {
  chartDays,
  COLORS,
  dayReaching,
  FIRST_YEAR,
  MAX_FILMS,
  MILESTONE_WEEKS,
  parseIds,
  parseLineUp,
  short,
  SHOWDOWN_EXAMPLES,
  showdownHref,
  thresholds,
  toRuns,
  upTo,
  valueAt,
  valueOn,
  weekReaching,
  type LineUp,
  type Run,
} from '../lib/showdown'
import { useCpiDollars, useView } from '../lib/view'
import { MEASURES, showdown, type Measure } from '../queries'

const ShowdownChart = lazy(() => import('../components/ShowdownChart'))

function Swatch({ i }: { i: number }) {
  return (
    <span
      aria-hidden="true"
      className="mr-1 inline-block h-[0.8em] w-[0.8em] border border-black align-baseline"
      style={{ background: COLORS[i % COLORS.length] }}
    />
  )
}

function value(measure: Measure, v: number | null): string {
  // Values are already converted to display units, so CPI dollars need no factor here.
  return measureValue(measure === 'cpi' ? 'nominal' : measure, v, null)
}

/** The films' names as column heads, each with its colour. */
function FilmHeads({ runs }: { runs: Run[] }) {
  return (
    <>
      {runs.map((r, i) => (
        <th key={r.id} scope="col" className="num">
          <Swatch i={i} />
          {r.title}
        </th>
      ))}
    </>
  )
}

/**
 * By calendar date: each film's total on every date one of them charted (from all its runs, so a
 * date past a film's first year still shows its real total), and the date each reached an amount.
 */
function DateTables({ runs, all, measure, unit }: { runs: Run[]; all: Run[]; measure: Measure; unit: string }) {
  const days = chartDays(runs)
  const whole = runs.map((r) => all.find((a) => a.id === r.id) ?? r)
  const biggest = Math.max(...runs.map((r) => r.points[r.points.length - 1]!.value))
  const marks = thresholds(measure, biggest)
  return (
    <>
      <h2 className="sub-bar">Running totals by date ({unit})</h2>
      <TableBox label="Running totals by date" maxHeight={480}>
        <table className="grid-table w-full">
          <caption className="sr-only">Each film&rsquo;s running total on each date one of them charted</caption>
          <thead>
            <tr>
              <th scope="col">Weekend</th>
              <FilmHeads runs={runs} />
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d}>
                <th scope="row" className="whitespace-nowrap">
                  <Link to={`/weekend?date=${d}`}>{shortDay(d)}</Link>
                </th>
                {whole.map((r) => (
                  <td key={r.id} className="num">
                    {value(measure, valueOn(r.points, d))}
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <th scope="row">Total, every run</th>
              {whole.map((r) => (
                <td key={r.id} className="num">
                  <b>{value(measure, r.points[r.points.length - 1]!.value)}</b>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </TableBox>
      {marks.length > 0 && (
        <>
          <h2 className="sub-bar">Date reached</h2>
          <TableBox label="Date reached">
            <table className="grid-table w-full">
              <caption className="sr-only">The weekend each film&rsquo;s running total reached each amount</caption>
              <thead>
                <tr>
                  <th scope="col">Amount</th>
                  <FilmHeads runs={runs} />
                </tr>
              </thead>
              <tbody>
                {marks.map((m) => {
                  const reached = runs.map((r) => dayReaching(r.points, m))
                  const first = reached.filter((d): d is string => d !== null).sort()[0]
                  return (
                    <tr key={m}>
                      <th scope="row">{short(measure, m)}</th>
                      {reached.map((d, i) => (
                        <td key={runs[i]!.id} className="num whitespace-nowrap">
                          {d === null ? '–' : d === first && runs.length > 1 ? <b>{shortDay(d)}</b> : shortDay(d)}
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </TableBox>
        </>
      )}
    </>
  )
}

function Tables({ runs, all, measure, unit }: { runs: Run[]; all: Run[]; measure: Measure; unit: string }) {
  const longest = Math.max(...runs.map((r) => r.points[r.points.length - 1]!.week))
  const weeks = MILESTONE_WEEKS.filter((w) => w <= longest)
  const biggest = Math.max(...runs.map((r) => r.points[r.points.length - 1]!.value))
  const marks = thresholds(measure, biggest)
  const head = (
    <tr>
      <th scope="col">Week</th>
      <FilmHeads runs={runs} />
    </tr>
  )
  return (
    <>
      <h2 className="sub-bar">Running totals ({unit})</h2>
      <TableBox label="Running totals">
        <table className="grid-table w-full">
          <caption className="sr-only">Each film&rsquo;s running total by week from its first weekend chart</caption>
          <thead>{head}</thead>
          <tbody>
            {weeks.map((w) => (
              <tr key={w}>
                <th scope="row">{w === 1 ? 'Week 1 (opening)' : `Week ${w}`}</th>
                {runs.map((r) => (
                  <td key={r.id} className="num">
                    {r.points[0]!.week > w ? '–' : value(measure, valueAt(r.points, w))}
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <th scope="row">Total, every run</th>
              {all.map((r) => (
                <td key={r.id} className="num">
                  <b>{value(measure, r.points[r.points.length - 1]!.value)}</b>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </TableBox>
      {marks.length > 0 && (
        <>
          <h2 className="sub-bar">Weeks to reach</h2>
          <TableBox label="Weeks to reach">
            <table className="grid-table w-full">
              <caption className="sr-only">The week each film&rsquo;s running total reached each amount</caption>
              <thead>
                <tr>
                  <th scope="col">Amount</th>
                  <FilmHeads runs={runs} />
                </tr>
              </thead>
              <tbody>
                {marks.map((m) => {
                  const reached = runs.map((r) => weekReaching(r.points, m))
                  const first = Math.min(...reached.filter((w): w is number => w !== null))
                  return (
                    <tr key={m}>
                      <th scope="row">{short(measure, m)}</th>
                      {reached.map((w, i) => (
                        <td key={runs[i]!.id} className="num">
                          {w === null ? '–' : w === first && runs.length > 1 ? <b>week {w}</b> : `week ${w}`}
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </TableBox>
        </>
      )}
    </>
  )
}

export default function Showdown() {
  const { params, measure, link } = useView()
  const navigate = useNavigate()
  const ids = parseIds(params.get('f'))
  const every = params.get('span') === 'all'
  const by: LineUp = parseLineUp(params.get('by'))
  const cpi = useCpiDollars('today', undefined, measure === 'cpi')
  const q = useQuery(ids.length ? showdown({ titleIds: ids, measure }) : null)
  const factor = measure === 'cpi' ? cpi.factor : 1
  const all = useMemo(() => (q.rows && factor !== null ? toRuns(q.rows, factor) : null), [q.rows, factor])
  const runs = useMemo(() => (all ? (every ? all : all.map((r) => upTo(r, FIRST_YEAR))) : null), [all, every])
  const missing = all ? ids.filter((id) => !all.some((r) => r.id === id)) : []
  const shown = runs?.filter((r) => r.points.length > 0) ?? []
  const unit = measure === 'admissions' ? 'tickets' : measure === 'cpi' ? cpi.label : 'dollars of the day'
  const without = (id: string) => link({ f: ids.filter((x) => x !== id).join(',') || null })

  return (
    <>
      <PageHead section="Showdown" crumbs={[{ label: 'Showdown' }]} title="Showdown: films side by side">
        <p>
          Pick up to {MAX_FILMS} films and see how their totals grew, week by week from each one&rsquo;s first
          weekend on our charts, or date by date for films that were out at the same time.
        </p>
      </PageHead>

      <div className="box controls mb-3 p-2">
        {ids.length > 0 && (
          <div className="mb-2">
            <span className="font-bold">Films:</span>{' '}
            {ids.map((id) => {
              const run = all?.find((r) => r.id === id)
              const at = shown.findIndex((r) => r.id === id)
              return (
                <span key={id} className="mr-3 inline-block">
                  {at >= 0 && <Swatch i={at} />}
                  {run ? <FilmLink id={id} title={run.title} marks={false} /> : id}{' '}
                  <Link to={without(id)} aria-label={`Take ${run?.title ?? id} out`}>
                    [x]
                  </Link>
                </span>
              )
            })}
          </div>
        )}
        {ids.length < MAX_FILMS ? (
          <SearchBox
            label={ids.length ? 'Add a film' : 'Pick a film'}
            onPick={(hit) => navigate(link({ f: [...ids, String(hit.id)].join(',') }))}
          />
        ) : (
          <p className="m-0">That&rsquo;s {MAX_FILMS} films. Take one out to add another.</p>
        )}
        <nav aria-label="Measure" className="mt-2">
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
        <nav aria-label="Line up by" className="mt-1">
          <span className="font-bold">Line up by:</span>{' '}
          {by === 'date' ? <Link to={link({ by: null })}>Week</Link> : <b aria-current="true" className="current-choice">Week</b>}
          <span aria-hidden="true"> | </span>
          {by === 'date' ? <b aria-current="true" className="current-choice">Date</b> : <Link to={link({ by: 'date' })}>Date</Link>}
        </nav>
        <nav aria-label="Weeks" className="mt-1">
          <span className="font-bold">Weeks:</span>{' '}
          {every ? <Link to={link({ span: null })}>First year</Link> : <b aria-current="true" className="current-choice">First year</b>}
          <span aria-hidden="true"> | </span>
          {every ? <b aria-current="true" className="current-choice">Every run</b> : <Link to={link({ span: 'all' })}>Every run</Link>}
        </nav>
      </div>

      {ids.length === 0 && (
        <>
          <h2 className="sub-bar">Some to try</h2>
          <ul className="dot-list">
            {SHOWDOWN_EXAMPLES.map((e) => (
              <li key={e.label}>
                <Link to={showdownHref(e.ids)}>{e.label}</Link>
              </li>
            ))}
          </ul>
        </>
      )}

      {q.error && <ErrorBox error={q.error} />}
      {ids.length > 0 && !runs && !q.error && <LoadingBox what="the films" minHeight={400} />}
      {missing.length > 0 && (
        <p>
          {missing.length === 1 ? 'One film has' : `${missing.length} films have`} no weekend charts here ({missing.join(', ')}
          ), so {missing.length === 1 ? "it isn't" : "they aren't"} shown.
        </p>
      )}

      {runs && shown.length > 0 && (
        <>
          <h2 className="sub-bar">
            {MEASURE_NAMES[measure]}, {every ? 'every run' : `the first ${FIRST_YEAR} weeks`}
            {by === 'date' ? ', by date' : ''}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          <ul className="legend">
            {shown.map((r, i) => (
              <li key={r.id}>
                <Swatch i={i} />
                <FilmLink id={r.id} title={r.title} marks={false} />
                {r.year !== null && ` (${r.year})`}
                <BaselineMark baseline={r.baseline} rental={r.rental} />
              </li>
            ))}
          </ul>
          <Suspense fallback={<div className="chart-box" style={{ height: 310 }} />}>
            <ShowdownChart runs={shown} measure={measure} by={by} />
          </Suspense>
          {by === 'date' ? (
            <DateTables runs={shown} all={all!} measure={measure} unit={unit} />
          ) : (
            <Tables runs={shown} all={all!.filter((r) => shown.some((s) => s.id === r.id))} measure={measure} unit={unit} />
          )}
          <FlagLegend baseline={shown.some((r) => r.baseline && !r.rental)} rental={shown.some((r) => r.baseline && r.rental)} />
          <pre className="notes">{`DATA NOTES
==========
${
  by === 'date'
    ? `* By date, each film's line starts on its first
  weekend on our charts. "First year" stops each
  line 52 weeks on; the table still gives each
  film's whole total on every date.`
    : `* Week 1 is a film's first weekend on our charts,
  and weeks count on from there, so a re-release
  comes years later. "Every run" shows them.`
}
* A total changes only on weekends the film
  charted. Charts start in 1982: an older film
  starts from its total before 1982 (marked) or
  from its first run after that.
* Totals are in ${measure === 'admissions' ? 'estimated tickets sold' : unit}.`}</pre>
        </>
      )}
    </>
  )
}
