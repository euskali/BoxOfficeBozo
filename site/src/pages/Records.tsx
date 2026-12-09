import { Fragment, type ReactNode } from 'react'
import { Link } from 'react-router'
import { FilmLink, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { EstimateMark, FlagLegend, HolidayMark } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import Pager from '../components/Pager'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot } from '../components/ViewControls'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { count, longDay, money, shortDay } from '../lib/format'
import {
  CHARTS,
  chartDef,
  chartQuery,
  chartTitle,
  figure,
  figureHeading,
  isMilestone,
  MONTH_NAMES,
  RATINGS,
  seasonName,
  SEASONS,
  WIDE,
  type ChartPick,
  type Split,
} from '../lib/records'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { records, theaterGaps } from '../queries'

const PAGE_SIZE = 100

/** The chart the URL asks for (?chart=&opt=&mpaa=&month=&season=), or the opening weekends. */
function usePick(params: URLSearchParams): ChartPick {
  const def = chartDef(params.get('chart')) ?? CHARTS[0]!
  const optParam = params.get('opt')
  const opt = def.opts ? (def.opts.find((o) => o.value === optParam) ?? def.opts[0]!).value : null
  const splits = def.splits ?? []
  const mpaa = params.get('mpaa')
  const month = params.get('month')
  const season = params.get('season')
  if (splits.includes('mpaa') && mpaa && (RATINGS as readonly string[]).includes(mpaa)) {
    return { chart: def.key, opt, split: 'mpaa', splitValue: mpaa }
  }
  if (splits.includes('month') && month && /^([1-9]|1[0-2])$/.test(month)) {
    return { chart: def.key, opt, split: 'month', splitValue: month }
  }
  if (splits.includes('season') && season && (SEASONS as readonly string[]).includes(season)) {
    return { chart: def.key, opt, split: 'season', splitValue: season }
  }
  return { chart: def.key, opt, split: 'all', splitValue: null }
}

/** A choice in the list of charts: a link, or bold when it's the chart shown. */
function Choice({ pick, current, link, children }: { pick: ChartPick; current: ChartPick; link: (c: Record<string, string | number | null>) => string; children: ReactNode }) {
  const here =
    pick.chart === current.chart && pick.opt === current.opt && pick.split === current.split && pick.splitValue === current.splitValue
  return here ? (
    <b aria-current="true" className="current-choice">
      {children}
    </b>
  ) : (
    <Link to={link(chartQuery(pick, { hl: null, page: null }))}>{children}</Link>
  )
}

function Choices({ items }: { items: ReactNode[] }) {
  return (
    <>
      {items.map((item, i) => (
        <Fragment key={i}>
          {i > 0 && <span aria-hidden="true"> | </span>}
          {item}
        </Fragment>
      ))}
    </>
  )
}

/** Every chart, its options and splits, as a table of links (like a 90s site's index). */
function ChartList({ current, link }: { current: ChartPick; link: (c: Record<string, string | number | null>) => string }) {
  const splitLine = (chart: ChartPick['chart'], split: Split, values: readonly string[], label: (v: string) => string) =>
    values.map((v) => (
      <Choice key={v} pick={{ chart, opt: null, split, splitValue: v }} current={current} link={link}>
        {label(v)}
      </Choice>
    ))
  return (
    <TableBox label="Record charts">
      <table className="grid-table facts w-full">
        <caption className="sr-only">The record charts</caption>
        <tbody>
          {CHARTS.map((c) => {
            const all = { chart: c.key, opt: c.opts?.[0]?.value ?? null, split: 'all' as Split, splitValue: null }
            return (
              <tr key={c.key}>
                <th scope="row">{c.opts ? c.name : <Choice pick={all} current={current} link={link}>{c.name}</Choice>}</th>
                <td>
                  {c.opts && (
                    <Choices
                      items={c.opts.map((o) => (
                        <Choice key={o.value} pick={{ ...all, opt: o.value }} current={current} link={link}>
                          {o.label}
                        </Choice>
                      ))}
                    />
                  )}
                  {c.splits?.includes('mpaa') && (
                    <span className="block">
                      Rated: <Choices items={splitLine(c.key, 'mpaa', RATINGS, (v) => v)} />
                    </span>
                  )}
                  {c.splits?.includes('month') && (
                    <span className="block">
                      Month: <Choices items={splitLine(c.key, 'month', MONTH_NAMES.map((_, i) => String(i + 1)), (v) => MONTH_NAMES[Number(v) - 1]!.slice(0, 3))} />
                    </span>
                  )}
                  {c.splits?.includes('season') && (
                    <span className="block">
                      Season: <Choices items={splitLine(c.key, 'season', SEASONS, seasonName)} />
                    </span>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}

/** The release beside the film's title, when it's a re-release or charted under another name. */
function releaseNote(r: Row): string | null {
  const label = str(r.label)
  if (label) return label
  const named = str(r.release_title)
  return named && named !== str(r.title) ? `as "${named}"` : null
}

export default function Records() {
  const { params, measure, cpiBasis, link } = useView()
  const { asOf, latest, error: latestError } = useAsOf()
  const pick = usePick(params)
  const def = chartDef(pick.chart)!
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const hl = params.get('hl')
  const cpi = useCpiDollars(cpiBasis, asOf, def.money)
  const q = useQuery(
    asOf
      ? records({
          asOf,
          measure,
          chart: pick.chart,
          opt: pick.opt,
          mpaa: pick.split === 'mpaa' ? pick.splitValue : null,
          month: pick.split === 'month' ? Number(pick.splitValue) : null,
          season: pick.split === 'season' ? pick.splitValue : null,
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
        })
      : null,
  )
  const gaps = useQuery(def.theaters ? theaterGaps() : null).rows?.[0]
  const gapWeekends = num(gaps?.weekends) ?? 0
  const rows = q.rows
  const error = q.error ?? latestError
  const total = num(rows?.[0]?.matching) ?? 0
  const unrated = num(rows?.[0]?.unrated) ?? 0
  const title = chartTitle(pick)
  const milestone = isMilestone(pick.chart)
  const perDay = pick.chart === 'single_day' || pick.chart === 'day_of_week'
  const showGross = !def.money || pick.chart === 'opening_avg' || pick.chart === 'weekend_avg'
  const showTheaters = pick.chart !== 'widest' && pick.chart !== 'widest_opening'

  return (
    <>
      <PageHead section="Record charts" crumbs={[{ label: 'Leaderboard', to: '/leaderboard' }, { label: 'Record charts' }]} title="Record charts, as of any date">
        <p>
          Opening weekends and opening days, the biggest weekends and single days, the widest releases and more.
          Pick a date to see each chart as it stood then. The daily charts start in 2002, when Box Office
          Mojo&rsquo;s daily grosses do.
        </p>
      </PageHead>

      {asOf && latest ? <ViewControls asOf={asOf} latest={latest} cpi={def.money ? cpi : undefined} measures={def.money} /> : !error && <ControlsSlot height={def.money ? 104 : 76} />}

      <ChartList current={pick} link={link} />

      {error && <ErrorBox error={error} />}
      {!rows && !error && <LoadingBox what="the chart" minHeight={600} />}

      {rows && asOf && (
        <>
          <h2 className="sub-bar">
            {title}, as of {longDay(asOf)}
            {q.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {unrated > 0 && (
            <p className="text-small">
              {count(unrated)} release{unrated === 1 ? '' : 's'} on the full chart {unrated === 1 ? 'has' : 'have'} no rating in our
              data, so {unrated === 1 ? "it isn't" : "they aren't"} counted here.
            </p>
          )}
          {rows.length === 0 ? (
            <p>
              Nothing on this chart yet on this date.{' '}
              {def.daily ? 'Our daily grosses start in 2002.' : 'Our weekend charts start in 1982.'}
            </p>
          ) : (
            <>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <TableBox label={title}>
                <table className="grid-table w-full">
                  <caption className="sr-only">
                    {title}, as of {longDay(asOf)}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        Rank
                      </th>
                      <th scope="col">Title</th>
                      <th scope="col">{milestone ? 'Got there' : pick.chart === 'widest' ? 'Widest on' : def.daily ? 'Day' : 'Weekend'}</th>
                      <th scope="col" className="num">
                        {figureHeading(pick.chart, measure)}
                      </th>
                      {showGross && (
                        <th scope="col" className="num">
                          {milestone ? 'Total then' : 'Weekend gross'}
                        </th>
                      )}
                      {showTheaters && (
                        <th scope="col" className="num">
                          Theaters
                        </th>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => {
                      const note = releaseNote(r)
                      const day = str(r.weekend_end)
                      return (
                        <tr key={`${String(r.release_id)}:${day ?? ''}`} className={r.title_id === hl ? 'hl' : undefined}>
                          <th scope="row" className="num">
                            {num(r.rank)}
                          </th>
                          <td>
                            <FilmLink id={r.title_id} title={r.title} />
                            {num(r.year) !== null && <span className="text-muted"> ({num(r.year)})</span>}
                            {note && <span className="text-muted"> {note}</span>}
                          </td>
                          <td className="whitespace-nowrap">
                            {day && <Link to={`/${def.daily ? 'day' : 'weekend'}?date=${day}`}>{shortDay(day)}</Link>}
                            {num(r.weeks) !== null && !def.daily && pick.chart !== 'opening' && pick.chart !== 'opening_avg' && (
                              <span className="text-muted"> (wk {num(r.weeks)})</span>
                            )}
                            {num(r.weeks) !== null && perDay && <span className="text-muted"> (day {num(r.weeks)})</span>}
                          </td>
                          <td className="num sorted whitespace-nowrap">
                            {figure(pick.chart, num(r.value), measure, cpi.factor)}
                            {def.money && <HolidayMark holiday={r.long_weekend} />}
                            {def.money && <EstimateMark estimate={r.is_estimate} />}
                          </td>
                          {showGross && (
                            <td className="num">
                              {milestone
                                ? num(r.total_gross) === null
                                  ? '–'
                                  : money(num(r.total_gross)!)
                                : num(r.weekend_gross) === null
                                  ? '–'
                                  : money(num(r.weekend_gross)!)}
                              {!def.money && !milestone && <EstimateMark estimate={r.is_estimate} />}
                            </td>
                          )}
                          {showTheaters && <td className="num">{num(r.theaters) === null ? '–' : count(num(r.theaters)!)}</td>}
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </TableBox>
              <Pager page={page} pageSize={PAGE_SIZE} total={total} href={(p) => link({ page: p === 1 ? null : p })} />
              <FlagLegend
                holiday={def.money && rows.some((r) => r.long_weekend === true)}
                estimate={!def.daily && rows.some((r) => r.is_estimate === true)}
                dayEstimate={def.daily && rows.some((r) => r.is_estimate === true)}
              />
            </>
          )}
          <pre className="notes">{`DATA NOTES
==========${
            def.daily
              ? `
* Worked out from Box Office Mojo's daily
  grosses, ${
                  perDay
                    ? `one row per day of $1 million or
  more.`
                    : `one row per release. A re-release
  is its own row.`
                }${
                  perDay
                    ? ' A re-release is its own row.'
                    : ''
                }
* Daily grosses start in 2002 and cover films
  that grossed $1 million or more. We read each
  film's run from its Box Office Mojo page in
  the Wayback Machine.
* A day counts once it's in, so each chart only
  has what had happened by the date shown.`
              : `
* Worked out from the weekend charts, one row
  per release. A re-release is its own row.
* A release counts once its weekend is in, so
  each chart only has what had happened by the
  date shown.`
          }
* Ties share a rank.${
            def.money
              ? `
* CPI-adjusted dollars deflate each ${def.daily ? 'day' : 'weekend'}'s gross
  by that month's CPI-U (BLS). Tickets divide it
  by that year's average ticket price.`
              : ''
          }${
            pick.chart === 'opening_week'
              ? `
* An opening week is days 1 to 7. A film whose
  run is missing one of them is left out.`
              : ''
          }${
            pick.chart === 'fastest_days'
              ? `
* Counted in days: the first day whose gross
  to date had reached the mark. Day 1 is the
  opening day. A run whose days here start
  past the mark is left out.`
              : milestone
                ? `
* Counted in weekends: the first weekend chart
  whose running total had reached the mark. A
  release whose charts here start past the mark
  (an old film back for one weekend) is left out.
  Fastest to (days) counts days, as Box Office
  Mojo does, for films from 2002 on.`
                : ''
          }${
            def.theaters
              ? `
* The Purdue dataset (1982 to 2016) leaves out
  every theater count of 1,000 or more. We read
  those from the same Box Office Mojo charts in
  the Wayback Machine.${
                  gapWeekends > 0
                    ? `
* ${
                        gapWeekends === 1
                          ? `The weekend of ${shortDay(str(gaps?.first_weekend)!)} is left out: we
  don't have every theater count for it.`
                          : `${count(gapWeekends)} weekends from ${shortDay(str(gaps?.first_weekend)!)} to ${shortDay(str(gaps?.last_weekend)!)}
  are left out: we don't have every theater
  count for them.`
                      }`
                    : ''
                }${
                  pick.chart === 'second_drop'
                    ? `
* The drop is from opening weekend to the next.
  Scales go by opening-weekend theaters. Holiday
  weekends counted over four days are left out.`
                    : pick.chart === 'opening_avg' || pick.chart === 'weekend_avg'
                      ? `
* Only weekends in ${WIDE} theaters or more.`
                      : ''
                }`
              : ''
          }${
            pick.split === 'mpaa'
              ? `
* Ratings come from the archived Box Office
  Mojo pages, or from Wikidata where those
  have none. Some films still have no rating
  in our data, small releases most of all.`
              : pick.split === 'season'
                ? `
* Seasons split the year as Box Office Mojo
  does: winter from the first Friday after New
  Year's Day, spring from the first Friday in
  March, summer from the first Friday in May
  through Labor Day weekend, fall from the day
  after, and holiday from the first Friday in
  November into New Year's week.`
                : ''
          }`}</pre>
        </>
      )}
    </>
  )
}
