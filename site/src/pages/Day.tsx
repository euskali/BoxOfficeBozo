import { useId, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { FilmLink, num, str, StudioLink } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { EstimateMark, FlagLegend } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import TableBox from '../components/TableBox'
import { useQuery } from '../db/useQuery'
import { DAILY_SOURCES } from '../lib/daily'
import { addDays, FIRST_DAILY_DAY, parseDay, today } from '../lib/dates'
import { count, longDay, money, pctChange, shortDay } from '../lib/format'
import { weekendOf } from '../lib/records'
import { usePinned, useView } from '../lib/view'
import { dayChart } from '../queries'

/** One day's chart: every film with a daily gross that day, biggest first (day_chart.sql). */
export default function Day() {
  const { params } = useView()
  const navigate = useNavigate()
  const dateId = useId()
  const asked = parseDay(params.get('date'))
  // no date: the latest full day (day_chart.sql), not the thin days after it
  const q = useQuery(dayChart({ onDate: asked }))
  const rows = q.rows
  const first = rows?.[0]
  const day = str(first?.day)
  const prev = str(first?.prev_day)
  const next = str(first?.next_day)
  const firstDay = str(first?.first_day)
  const lastDay = str(first?.last_day)
  const fullDay = str(first?.full_day)
  const thinAfter = day && fullDay && lastDay && fullDay < lastDay && day >= fullDay
  const holiday = str(first?.holiday)
  const weekAgo = day ? addDays(day, -7) : null
  const sources = [...new Set((rows ?? []).map((r) => str(r.source)).filter((s): s is string => s !== null))]
  // the address names the day shown (the latest full day, when no date was given), so it can be shared
  usePinned(day && !q.stale && day !== asked ? { date: day } : null)

  function go(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const v = new FormData(e.currentTarget).get('date')
    if (typeof v === 'string' && v) navigate(`/day?date=${v}`)
  }

  return (
    <>
      <PageHead
        section="Weekend Charts"
        crumbs={[{ label: 'Weekend Charts', to: '/weekend' }, ...(day ? [{ label: day.slice(0, 4) }, { label: longDay(day) }] : [{ label: 'Daily charts' }])]}
        title={day ? `Daily box office: ${longDay(day)}` : 'Daily box office charts'}
        docTitle={day ? `Box office on ${shortDay(day)}` : 'Daily charts'}
      >
        <p>
          The chart for any day from 2002 on. Pick a date and you get every film we have a gross for that day,
          biggest first.
        </p>
      </PageHead>

      <div className="box controls mb-3 p-2">
        <form onSubmit={go} className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span>
            <label htmlFor={dateId} className="mr-1 font-bold">
              Date:
            </label>
            <input
              id={dateId}
              key={day ?? asked ?? ''}
              type="date"
              name="date"
              defaultValue={day ?? asked ?? ''}
              min={FIRST_DAILY_DAY}
              max={today()}
              required
            />{' '}
            <button type="submit" className="btn-bevel">
              [ Go ]
            </button>
          </span>
          {day && (
            <span>
              {prev ? <Link to={`/day?date=${prev}`}>‹ Previous day</Link> : <span className="text-muted">‹ Previous day</span>}
              <span aria-hidden="true"> | </span>
              {next ? <Link to={`/day?date=${next}`}>Next day ›</Link> : <span className="text-muted">Next day ›</span>}
              <span aria-hidden="true"> | </span>
              {weekAgo && firstDay && weekAgo >= firstDay ? (
                <Link to={`/day?date=${weekAgo}`}>A week earlier</Link>
              ) : (
                <span className="text-muted">A week earlier</span>
              )}
              <span aria-hidden="true"> | </span>
              <Link to={`/weekend?date=${weekendOf(day)}`}>The weekend</Link>
              <span aria-hidden="true"> | </span>
              <Link to="/day">Latest</Link>
            </span>
          )}
        </form>
      </div>

      {q.error && <ErrorBox error={q.error} />}
      {!rows && !q.error && <LoadingBox what="the daily chart" minHeight={600} />}
      {rows && rows.length === 0 && <p>We don&rsquo;t have any daily grosses yet.</p>}

      {rows && day && rows.length > 0 && (
        <>
          <h2 className="sub-bar">
            {longDay(day)}
            {holiday && <span className="font-normal"> ({holiday})</span>}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {thinAfter &&
            (day === fullDay ? (
              <p className="text-small">
                This is the latest full day. The days after it, up to{' '}
                <Link to={`/day?date=${lastDay}`}>{shortDay(lastDay)}</Link>, have fewer films so far: most films&rsquo;
                pages haven&rsquo;t been archived since.
              </p>
            ) : (
              <p className="text-small">
                This day has fewer films so far: most films&rsquo; pages haven&rsquo;t been archived since{' '}
                <Link to={`/day?date=${fullDay}`}>{shortDay(fullDay)}</Link>, the latest full day.
              </p>
            ))}
          <TableBox label="Daily chart">
            <table className="grid-table w-full">
              <caption className="sr-only">Daily box office chart for {longDay(day)}</caption>
              <thead>
                <tr>
                  <th scope="col" className="num">
                    <abbr title="Today">TD</abbr>
                  </th>
                  <th scope="col" className="num">
                    <abbr title="Yesterday">YD</abbr>
                  </th>
                  <th scope="col">Title</th>
                  <th scope="col">Studio</th>
                  <th scope="col" className="num">
                    Daily gross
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
                  <th scope="col" className="num">
                    Day
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const isNew = num(r.day_num) === 1 && num(r.last_rank) === null
                  const charted = str(r.charted_title)
                  return (
                    <tr key={String(r.release_id)}>
                      <th scope="row" className="num">
                        {num(r.rank) ?? '–'}
                      </th>
                      <td className="num">{isNew ? <span className="badge-new">NEW!</span> : (num(r.last_rank) ?? '–')}</td>
                      <td>{str(r.title_id) ? <FilmLink id={r.title_id} title={charted ?? r.title} /> : (charted ?? '–')}</td>
                      <td>
                        <StudioLink id={r.studio_id} name={r.distributor} />
                      </td>
                      <td className="num">
                        {num(r.gross) === null ? '–' : money(num(r.gross)!)}
                        <EstimateMark estimate={r.is_estimate} />
                      </td>
                      <td className="num">{pctChange(num(r.gross), num(r.yd_gross)) ?? '–'}</td>
                      <td className="num">{pctChange(num(r.gross), num(r.lw_gross)) ?? '–'}</td>
                      <td className="num">{num(r.theaters) === null ? '–' : count(num(r.theaters)!)}</td>
                      <td className="num">{num(r.to_date) === null ? '–' : money(num(r.to_date)!)}</td>
                      <td className="num">{num(r.day_num) ?? '–'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </TableBox>
          <FlagLegend dayEstimate={rows.some((r) => r.is_estimate === true)} />
          <p className="text-small">
            Source: each film&rsquo;s daily grosses from {sources.map((s) => DAILY_SOURCES[s] ?? s).join(' or ')},
            archived in the Wayback Machine. We have them for films that opened in 2002 or later and grossed $1
            million or more, so smaller films and films still playing from 2001 aren&rsquo;t here, and the ranks are
            among the films we have. A film whose page was saved before its run ended stops on the day it was saved.
            &ldquo;± YD&rdquo; compares with the film&rsquo;s gross the day before, &ldquo;± LW&rdquo; with the same
            day a week before.
          </p>
        </>
      )}
    </>
  )
}
