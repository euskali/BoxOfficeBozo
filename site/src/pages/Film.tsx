import { lazy, Suspense, useMemo, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { byRelease, CompanyLink, companyNote, FilmLink, FranchiseLink, franchiseNote, GenreLink, num, PersonLink, ReleaseRow, str, StudioLink } from '../components/Cells'
import DayRun from '../components/DayRun'
import { OverseasMarkets, OverseasOn, OverseasRun, overseasOn } from '../components/Overseas'
import ErrorBox from '../components/ErrorBox'
import { BaselineMark, EstimateMark, FinalMark, FlagLegend, HolidayMark, NoChartsMark, RentalMark } from '../components/Flags'
import RentalsTable, { ListLink } from '../components/RentalsTable'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import SectionBar from '../components/SectionBar'
import TableBox from '../components/TableBox'
import ViewControls, { ControlsSlot, type Jump } from '../components/ViewControls'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { count, longDay, MEASURE_LONG, MEASURE_NAMES, measureValue, money, ordinal, pctChange, shortDay } from '../lib/format'
import { useAsOf, useCpiDollars, useView } from '../lib/view'
import { FIRST_DAILY_DAY, FIRST_DAY, FIRST_LIST_DAY } from '../lib/dates'
import { FALLBACK_BILLED, film, filmCompanies, filmCredits, filmDays, filmFranchises, filmIntlMarkets, filmIntlWeekends, filmGenres, filmRankTimeline, filmRecords, filmReleases, filmRentalSteps, filmRentalTimeline, filmTradeLists, filmWeekends, filmWeeklyOnes, leaderboard, rentalsLeaderboard, worldwideFilm, type Day, type Measure, type RecordChart } from '../queries'
import { chartDef, chartQuery, chartTitle, figure, type Split } from '../lib/records'
import { wwMoney } from '../lib/worldwide'
import { LETTERS } from '../components/LetterBar'
import { EpisodeMark } from '../components/BcMark'
import { FEED_NAMES, useEpisodes } from '../lib/blankCheck'
import { listHref } from './Lists'
import { numberOnesHref } from './NumberOnes'
import ListRanks from '../components/ListRanks'

const RankChart = lazy(() => import('../components/RankChart'))

/** The day the old Box Office Mojo site moved: only its archived pages have overseas weekends (Overseas). */
const OLD_SITE_MOVED = '2019-10-10'

/** The actors this film counts for (the actor rollup rule): its Wikipedia Starring list, or with none, its top billed. */
function stars(actors: Row[]): Row[] {
  const listed = actors.filter((c) => c.billing_source === 'wikipedia')
  return listed.length ? listed : actors.filter((c) => (num(c.billing) ?? Infinity) <= FALLBACK_BILLED)
}

function letterOf(title: string): string {
  const sort = title.replace(/^(The|A|An) /, '').normalize('NFD').replace(/[̀-ͯ]/g, '')
  const c = sort.charAt(0).toUpperCase()
  return (LETTERS as readonly string[]).includes(c) ? c : '#'
}

/** Box Office Mojo's worldwide figures: its lifetime chart's (every run), then each yearly chart's. */
function Worldwide({ rows, title }: { rows: Row[]; title: unknown }) {
  return (
    <>
      {rows.map((r, i) => {
        const year = num(r.chart_year)
        const figure = <b>{wwMoney(num(r.worldwide), r.is_rounded === true)}</b>
        const named = str(r.title) !== String(title) ? <span className="text-muted"> as &ldquo;{str(r.title)}&rdquo;</span> : null
        return str(r.chart) === 'lifetime' ? (
          <span key={i} className="block">
            {figure} lifetime, every run <span className="text-muted">(<Link to="/worldwide">all time</Link>)</span>
          </span>
        ) : (
          <span key={i} className="block">
            {figure} on the <Link to={`/worldwide?year=${year}`}>{year} chart</Link>
            {named}
          </span>
        )
      })}
    </>
  )
}

function Facts({
  f,
  credits,
  companies,
  genres,
  franchises,
  lists,
  ones,
  cpiToday,
}: {
  f: Row
  credits: Row[] | undefined
  companies: Row[] | undefined
  genres: Row[] | undefined
  franchises: Row[] | undefined
  lists: Row[] | undefined
  ones: Row[] | undefined
  cpiToday: ReturnType<typeof useCpiDollars>
}) {
  const directors = credits?.filter((c) => c.role === 'director') ?? []
  const cast = stars(credits?.filter((c) => c.role === 'actor') ?? [])
  const qid = str(f.wikidata_qid)
  const tt = str(f.title_id)?.startsWith('tt') ? str(f.title_id) : null
  const episodes = useEpisodes(f.title_id)
  const ww = useQuery(worldwideFilm({ titleId: String(f.title_id) }))
  const rows: [string, ReactNode][] = [
    ['Released', str(f.release_date) ? longDay(str(f.release_date)!) : num(f.year)],
    ['Distributor', <StudioLink id={f.studio_id} name={f.distributor} />],
    [
      companies?.length === 1 ? 'Production company' : 'Production companies',
      companies === undefined ? '…' : companies.length ? companies.map((c, i) => <span key={String(c.company_id)}>{i > 0 && ', '}<CompanyLink id={c.company_id} name={c.name} note={companyNote(c)} /></span>) : '–',
    ],
    [
      franchises?.length === 1 ? 'Franchise' : 'Franchises',
      franchises === undefined ? '…' : franchises.length ? franchises.map((c, i) => <span key={String(c.franchise_id)}>{i > 0 && ', '}<FranchiseLink id={c.franchise_id} name={c.name} note={franchiseNote(c)} /></span>) : '–',
    ],
    [
      genres?.length && genres.length > 1 ? 'Genres' : 'Genre',
      genres === undefined ? '…' : genres.length ? genres.map((g, i) => <span key={String(g.genre_id)}>{i > 0 && ', '}<GenreLink id={g.genre_id} name={g.name} /></span>) : (str(f.genres) ?? '–'),
    ],
    ['Rating', str(f.mpaa) ?? '–'],
    [
      directors.length === 1 ? 'Director' : 'Directors',
      credits === undefined ? '…' : directors.length ? directors.map((d, i) => <span key={String(d.person_id)}>{i > 0 && ', '}<PersonLink id={d.person_id} name={d.name} /></span>) : '–',
    ],
    [
      'Starring',
      credits === undefined ? '…' : cast.length ? cast.map((d, i) => <span key={String(d.person_id)}>{i > 0 && ', '}<PersonLink id={d.person_id} name={d.name} /></span>) : '–',
    ],
    [
      'Total gross',
      num(f.cume_nominal) === null ? (
        num(f.uncharted_gross) === null ? (
          'not charted'
        ) : (
          <>
            {money(num(f.uncharted_gross)!)}
            <span className="text-muted"> (no weekend charts, so it isn&rsquo;t ranked)</span>
          </>
        )
      ) : (
        <>
          {money(num(f.cume_nominal)!)}
          <BaselineMark baseline={f.baseline} rental={f.baseline_is_rental} />
          {str(f.last_as_of) && <span className="text-muted"> through {shortDay(str(f.last_as_of)!)}</span>}
          {f.later_runs_only === true && <span className="text-muted">, its runs since 1982 only</span>}
          {num(f.uncharted_gross) !== null && (
            <span className="text-muted">
              , plus {money(num(f.uncharted_gross)!)} from a release with no weekend charts (not counted)
            </span>
          )}
        </>
      ),
    ],
    ['Adjusted for inflation', `${measureValue('cpi', num(f.cume_cpi), cpiToday.factor)} (${cpiToday.label})`],
    ['Est. tickets sold', num(f.cume_admissions) === null ? '–' : count(num(f.cume_admissions)!)],
    ['Worldwide', ww.error ? '–' : ww.rows === undefined || ww.stale ? '…' : ww.rows.length ? <Worldwide rows={ww.rows} title={f.title} /> : '–'],
    [
      'Charted',
      num(f.weekends)
        ? `${num(f.weekends)} weekend${num(f.weekends) === 1 ? '' : 's'}, ${num(f.charted_releases)} release${num(f.charted_releases) === 1 ? '' : 's'}`
        : '–',
    ],
    [
      'Links',
      <>
        {qid ? <a href={`https://www.wikidata.org/wiki/${qid}`}>Wikidata {qid}</a> : 'no Wikidata match'}
        {tt && (
          <>
            {' · '}
            <a href={`https://www.imdb.com/title/${tt}/`}>IMDb {tt}</a>
          </>
        )}
      </>,
    ],
  ]
  if (lists?.length) {
    rows.push([
      'Old all-time lists',
      lists.length > 3 ? (
        <ListRanks lists={lists} />
      ) : (
        <>
          {lists.map((l) => (
            <span key={`${String(l.publication)}|${String(l.list_date)}|${String(l.list_title)}`} className="block">
              <Link to={listHref(String(l.publication), String(l.list_date))}>
                {String(l.publication)}, {shortDay(String(l.list_date))}
              </Link>
              {num(l.rank) === null ? ': further down than the top we typed in' : `: #${num(l.rank)}`}
              {l.whole_list === false || num(l.rank) === null ? '' : ` of ${num(l.films)}`}
              {num(l.amount_usd) !== null && (
                <>
                  , {money(num(l.amount_usd)!)}
                  {l.is_rental === true ? ' in rentals (not gross)' : ''}
                </>
              )}
            </span>
          ))}
        </>
      ),
    ])
  }
  if (ones?.length) {
    const first = String(ones[0]!.issue_date)
    const last = String(ones[ones.length - 1]!.issue_date)
    rows.push([
      'Weekly #1',
      <>
        <Link to={numberOnesHref(Number(first.slice(0, 4)))}>
          {ones.length} week{ones.length === 1 ? '' : 's'} in Variety&rsquo;s survey
        </Link>
        {ones.length === 1 ? `, ${shortDay(first)}` : `, ${shortDay(first)} to ${shortDay(last)}`}
      </>,
    ])
  }
  if (episodes) {
    rows.push([
      'Blank Check',
      <>
        {episodes.map((e) => (
          <span key={`${e.feed}${e.episode}`} className="block">
            <EpisodeMark e={e} />
            {e.series && ` ${e.series}`} ({FEED_NAMES[e.feed]})
          </span>
        ))}
      </>,
    ])
  }
  const opening = str(f.opening_weekend)
  rows.push([
    'Box Office Game',
    opening ? (
      <Link to={`/game/${encodeURIComponent(String(f.title_id))}`}>The top ten the weekend it opened, {shortDay(opening)}</Link>
    ) : (
      <span className="text-muted">
        none: {(num(f.year) ?? Infinity) < 1982 ? 'it opened before our weekend charts start in 1982' : 'it has no opening weekend in our charts'}
      </span>
    ),
  ])
  return (
    <>
      <TableBox label="Film facts">
        <table className="grid-table facts">
          <caption className="sr-only">Film facts</caption>
          <tbody>
            {rows.map(([k, v]) => (
              <tr key={k}>
                <th scope="row">{k}</th>
                <td>{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
      {f.baseline === true && (
        <p className="text-small">
          <span aria-hidden="true">{f.baseline_is_rental === true ? '‡' : '†'}</span> Includes{' '}
          {num(f.pre1982_baseline_gross) !== null && <b>{money(num(f.pre1982_baseline_gross)!)}</b>}{' '}
          {f.baseline_is_rental === true ? 'in film rentals (not gross)' : 'in gross'} from before 1982, when our
          weekend charts begin. Source: {str(f.baseline_source) ?? 'see the data notes'}.
        </p>
      )}
      {f.later_runs_only === true && (
        <p className="text-small">
          It opened in {str(f.release_date)?.slice(0, 4) ?? num(f.year)}, before our weekend charts begin in 1982. We
          don&rsquo;t have a figure for what it made before then, so its total counts only its runs since 1982.
        </p>
      )}
    </>
  )
}

function Slice({ rows, titleId, measure, factor }: { rows: Row[]; titleId: string; measure: 'nominal' | 'cpi' | 'admissions'; factor: number | null }) {
  return (
    <TableBox label="Leaderboard around this film">
      <table className="grid-table w-full">
        <caption className="sr-only">The all-time list around this film, by {MEASURE_LONG[measure]}</caption>
        <thead>
          <tr>
            <th scope="col" className="num">
              Rank
            </th>
            <th scope="col">Title</th>
            <th scope="col" className="num">
              Year
            </th>
            <th scope="col" className="num">
              {MEASURE_NAMES[measure]}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const me = r.title_id === titleId
            return (
              <tr key={String(r.title_id)} className={me ? 'hl' : undefined} aria-current={me ? 'true' : undefined}>
                <th scope="row" className="num">
                  {num(r.rank)}
                </th>
                <td>
                  {me ? <b>{String(r.title)}</b> : <FilmLink id={r.title_id} title={r.title} />}
                  <BaselineMark baseline={r.baseline} rental={r.baseline_is_rental} />
                </td>
                <td className="num">{num(r.year)}</td>
                <td className="num">{measureValue(measure, num(r.value), factor)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}

/** The film's places on the record charts on the date (film_records.sql), best rank first. */
function RecordRanks({
  rows,
  titleId,
  measure,
  factor,
  link,
}: {
  rows: Row[]
  titleId: string
  measure: Measure
  factor: number | null
  link: (changes: Record<string, string | number | null>) => string
}) {
  return (
    <TableBox label="Other charts on this date" maxHeight={420}>
      <table className="grid-table w-full">
        <caption className="sr-only">The film&rsquo;s rank on each record chart on this date</caption>
        <thead>
          <tr>
            <th scope="col">Chart</th>
            <th scope="col" className="num">
              Rank
            </th>
            <th scope="col" className="num">
              Out of
            </th>
            <th scope="col" className="num">
              Its figure
            </th>
            <th scope="col">Date</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const chart = String(r.chart) as RecordChart
            const pick = { chart, opt: str(r.opt), split: String(r.split) as Split, splitValue: str(r.split_value) }
            const rank = num(r.rank) ?? 0
            const day = str(r.weekend_end)
            const def = chartDef(chart)
            const money = def?.money === true
            return (
              <tr key={`${chart}:${String(r.opt)}:${String(r.split)}:${String(r.split_value)}`}>
                <th scope="row">
                  <Link to={`/records${link(chartQuery(pick, { hl: titleId, page: rank > 100 ? Math.ceil(rank / 100) : null }))}`}>
                    {chartTitle(pick)}
                  </Link>
                  {r.is_rerelease === true && str(r.label) && <span className="text-muted"> ({str(r.label)})</span>}
                </th>
                <td className="num">
                  {(num(r.ties) ?? 0) > 0 ? (
                    <>
                      <span aria-hidden="true">T{rank}</span>
                      <span className="sr-only">
                        tied {ordinal(rank)} with {count(num(r.ties)!)} other{num(r.ties) === 1 ? '' : 's'}
                      </span>
                    </>
                  ) : (
                    rank
                  )}
                </td>
                <td className="num">{count(num(r.entries) ?? 0)}</td>
                <td className="num whitespace-nowrap">
                  {figure(chart, num(r.value), measure, factor)}
                  {money && <HolidayMark holiday={r.long_weekend} />}
                  {money && <EstimateMark estimate={r.is_estimate} />}
                </td>
                <td className="whitespace-nowrap">
                  {day ? <Link to={`/${def?.daily ? 'day' : 'weekend'}?date=${day}`}>{shortDay(day)}</Link> : '–'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}

function Weekends({ rows, highlight }: { rows: Row[]; highlight: Day | null }) {
  // each release's weekends under a row naming it, as in DayRun
  const groups = byRelease(rows)
  const multi = groups.length > 1
  return (
    <TableBox label="Weekend by weekend" maxHeight={480}>
      <table className="grid-table w-full">
        <caption className="sr-only">Every weekend chart the film appeared on</caption>
        <thead>
          <tr>
            <th scope="col">Weekend</th>
            <th scope="col" className="num">
              Rank
            </th>
            <th scope="col" className="num">
              Weekend gross
            </th>
            <th scope="col" className="num">
              Change
            </th>
            <th scope="col" className="num">
              Theaters
            </th>
            <th scope="col" className="num">
              Total gross
            </th>
            <th scope="col" className="num">
              Week
            </th>
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g.id}>
            {multi && <ReleaseRow label={g.label} columns={7} />}
            {g.rows.map((r) => {
              const day = str(r.weekend_end)!
              const here = day === highlight
              return (
                <tr key={`${day}:${String(r.release_id)}`} className={here ? 'hl' : undefined}>
                  <th scope="row">
                    <Link to={`/weekend?date=${day}`}>{shortDay(day)}</Link>
                  </th>
                  <td className="num">{num(r.rank) ?? '–'}</td>
                  <td className="num">
                    {num(r.weekend_gross) === null ? '–' : money(num(r.weekend_gross)!)}
                    <EstimateMark estimate={r.is_estimate} />
                  </td>
                  <td className="num">{pctChange(num(r.weekend_gross), num(r.last_weekend_gross)) ?? '–'}</td>
                  <td className="num">{num(r.theaters) === null ? '–' : count(num(r.theaters)!)}</td>
                  <td className="num">{num(r.total_gross) === null ? '–' : money(num(r.total_gross)!)}</td>
                  <td className="num">{num(r.weeks) ?? '–'}</td>
                </tr>
              )
            })}
          </tbody>
        ))}
      </table>
    </TableBox>
  )
}

/** What a release's final total adds after its last chart (null when it has none). */
const afterChart = (r: Row) => {
  const final = num(r.final_gross)
  const charted = num(r.total_gross)
  return final !== null && charted !== null && final > charted ? final - charted : null
}

/** A release that never reached a weekend chart: Box Office Mojo had only its total. */
const uncharted = (r: Row) => str(r.source) === 'yearly_chart'

function Releases({ rows }: { rows: Row[] }) {
  const finals = rows.filter((r) => afterChart(r) !== null)
  const unchartedRows = rows.filter(uncharted)
  return (
    <>
      <TableBox label="Releases">
        <table className="grid-table w-full">
          <caption className="sr-only">The film&rsquo;s releases</caption>
          <thead>
            <tr>
              <th scope="col">Release</th>
              <th scope="col">Opened</th>
              <th scope="col">Distributor</th>
              <th scope="col" className="num">
                Weekends
              </th>
              <th scope="col" className="num">
                Last charted total
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r.release_id)}>
                <th scope="row">
                  {str(r.label) ?? 'Original release'}
                  {str(r.title) && <span className="text-muted"> ({str(r.title)})</span>}
                </th>
                <td>{str(r.release_date) ? shortDay(str(r.release_date)!) : str(r.first_weekend) ? shortDay(str(r.first_weekend)!) : '–'}</td>
                <td>
                  <StudioLink id={r.studio_id} name={r.distributor} />
                </td>
                <td className="num">{num(r.weekends) ?? '–'}</td>
                <td className="num">
                  {uncharted(r) && num(r.final_gross) !== null ? (
                    <>
                      {money(num(r.final_gross)!)}
                      <NoChartsMark show />
                    </>
                  ) : num(r.total_gross) === null ? (
                    '–'
                  ) : (
                    money(num(r.total_gross)!)
                  )}
                  <FinalMark short={afterChart(r) !== null} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
      {unchartedRows.length > 0 && (
        <ul className="legend">
          <li>
            <span aria-hidden="true">n</span> Box Office Mojo had no weekend figures for{' '}
            {unchartedRows.length > 1 ? 'these releases' : 'this release'}, only {unchartedRows.length > 1 ? 'their totals' : 'its total'}{' '}
            on its yearly chart. No source says when the money came in, so {unchartedRows.length > 1 ? 'they count' : 'it counts'} in no
            ranking. Source: {[...new Set(unchartedRows.map((r) => str(r.final_source)))].join('; ')}.
          </li>
        </ul>
      )}
      {finals.length > 0 && (
        <ul className="legend">
          <li>
            <span aria-hidden="true">f</span>{' '}
            {finals.length > 1
              ? 'These runs went on after their last charts here. Final totals: '
              : 'This run went on after its last chart here. Final total: '}
            {finals.map((r, i) => (
              <span key={String(r.release_id)}>
                {i > 0 && ', '}
                {str(r.label) ?? 'Original release'} <b>{money(num(r.final_gross)!)}</b> ({money(afterChart(r)!)} more)
              </span>
            ))}
            . No source says when the rest came in, so the film&rsquo;s totals count it from the weekend after the
            last chart. Source: {[...new Set(finals.map((r) => str(r.final_source)))].join('; ')}.
          </li>
        </ul>
      )}
    </>
  )
}

/** "1978": a list's year. */
const yearOf = (day: unknown) => String(day).slice(0, 4)

/** What a list's figure did: "+$7,700,000", "−$7,721,000 (lower, as printed)", and how long it held. */
function stepChange(r: Row): string {
  const change = num(r.change)
  const repeats = num(r.repeats) ?? 0
  const text =
    change === null
      ? 'first list we have'
      : change < 0
        ? `−${money(-change)} (lower, as printed)`
        : `+${money(change)}`
  if (repeats === 0) return text
  const until = yearOf(r.same_until)
  return repeats === 1 ? `${text} (the same on the ${until} list)` : `${text} (the same on the next ${repeats} lists, to ${until})`
}

/** How a film's total grew before 1982 (film_rental_steps.sql): one row per list with a new figure. */
function RentalSteps({ rows }: { rows: Row[] }) {
  return (
    <TableBox label="Before 1982: Variety's January lists">
      <table className="grid-table w-full">
        <caption className="sr-only">The film&rsquo;s figure on each all-time list that printed a new one</caption>
        <thead>
          <tr>
            <th scope="col">List</th>
            <th scope="col" className="num">
              Rank
            </th>
            <th scope="col" className="num">
              Rentals
            </th>
            <th scope="col">Change</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={String(r.list_date)}>
              <th scope="row" className="whitespace-nowrap">
                <ListLink publication={r.publication} listDate={r.list_date} />
              </th>
              <td className="num">{num(r.list_rank) ?? <span className="text-muted">further down</span>}</td>
              <td className="num">
                {money(num(r.amount_usd) ?? 0)}
                <RentalMark />
              </td>
              <td>{stepChange(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  )
}

export default function Film() {
  const { titleId = '' } = useParams()
  const navigate = useNavigate()
  const { measure, cpiBasis, link } = useView()
  const filmQ = useQuery(film({ titleId }))
  const rentSteps = useQuery(filmQ.rows?.[0] ? filmRentalSteps(titleId) : null)
  // A film on Variety's all-time lists goes back to the first list (1949), ranked by film rentals
  // before 1982 and apart from gross; any other film starts with the weekend charts.
  const min = rentSteps.rows?.length === 0 ? FIRST_DAY : FIRST_LIST_DAY
  const { asOf, latest, error: latestError } = useAsOf(min)
  const early = asOf !== undefined && asOf < FIRST_DAY
  const creditsQ = useQuery(filmCredits({ titleId }))
  const companiesQ = useQuery(filmCompanies({ titleId }))
  const genresQ = useQuery(filmGenres({ titleId }))
  const franchisesQ = useQuery(filmFranchises({ titleId }))
  const f = filmQ.rows?.[0]
  const cpiToday = useCpiDollars('today', asOf)
  const cpi = useCpiDollars(cpiBasis, asOf)
  const mine = useQuery(asOf && f && !early ? leaderboard({ asOf, measure, titleId }) : null)
  const me = mine.rows?.[0]
  const rank = num(me?.all_time_rank)
  const slice = useQuery(asOf && rank && !early ? leaderboard({ asOf, measure, limit: 21, offset: Math.max(0, rank - 11) }) : null)
  const rentMine = useQuery(asOf && f && early ? rentalsLeaderboard({ asOf, titleId, limit: 1 }) : null)
  const rentMe = rentMine.rows?.[0]
  const rentRank = num(rentMe?.all_time_rank)
  const rentSlice = useQuery(
    asOf && rentRank && early ? rentalsLeaderboard({ asOf, limit: 21, offset: Math.max(0, rentRank - 11) }) : null,
  )
  const rentTimeline = useQuery(f ? filmRentalTimeline(titleId) : null)
  const firstList = str(rentSteps.rows?.[0]?.list_date)
  const timeline = useQuery(f ? filmRankTimeline({ titleId, measure }) : null)
  const weekends = useQuery(f ? filmWeekends({ titleId }) : null)
  const releases = useQuery(f ? filmReleases({ titleId }) : null)
  const lists = useQuery(f ? filmTradeLists(titleId) : null)
  const ones = useQuery(f ? filmWeeklyOnes(titleId) : null)
  // The daily grosses are of releases from 2002 on that grossed $1 million or more (film_days.sql).
  const dailyRuns = releases.rows?.filter(
    (r) => (str(r.last_weekend) ?? '') >= FIRST_DAILY_DAY && (num(r.total_gross) ?? 0) >= 1_000_000,
  ).length
  const days = useQuery(f && dailyRuns ? filmDays({ titleId }) : null)
  // Overseas weekends come from the old Box Office Mojo site's pages, which moved in October 2019: only
  // releases that opened before then can have them (film_intl_weekends.sql). Markets can be of any film.
  const abroad = releases.rows?.some((r) => (str(r.first_weekend) ?? '9999') < OLD_SITE_MOVED)
  const intlRun = useQuery(f && abroad ? filmIntlWeekends({ titleId }) : null)
  const intlMarkets = useQuery(f ? filmIntlMarkets({ titleId }) : null)
  const recordsQ = useQuery(asOf && f && !early ? filmRecords({ titleId, asOf, measure }) : null)
  const error =
    filmQ.error ?? latestError ?? mine.error ?? slice.error ?? rentMine.error ?? rentSlice.error ?? rentSteps.error ??
    rentTimeline.error ?? timeline.error ?? weekends.error ?? releases.error ?? days.error ?? intlRun.error ??
    intlMarkets.error

  // boffo_etl/route_pages.py writes the same title into each film's page file.
  const title = f ? (f.year == null ? String(f.title) : `${String(f.title)} (${String(f.year)})`) : null
  const points = useMemo(
    () => (timeline.rows ?? []).map((r) => ({ day: String(r.as_of), rank: num(r.rank) })),
    [timeline.rows],
  )
  const earlyPoints = useMemo(
    () => (rentTimeline.rows ?? []).map((r) => ({ day: String(r.as_of), rank: num(r.rank) })),
    [rentTimeline.rows],
  )
  const highlightWeekend = useMemo(() => {
    if (!asOf || !weekends.rows) return null
    let best: Day | null = null
    for (const r of weekends.rows) {
      const d = str(r.weekend_end)
      if (d && d <= asOf && (best === null || d > best)) best = d
    }
    return best
  }, [asOf, weekends.rows])
  const highlightAbroad = useMemo(
    () => (intlRun.rows ? str(overseasOn(intlRun.rows, asOf)?.weekend_end) : null),
    [asOf, intlRun.rows],
  )
  const highlightDay = useMemo(() => {
    if (!asOf || !days.rows) return null
    let best: Day | null = null
    for (const r of days.rows) {
      const d = str(r.day)
      if (d && d <= asOf && (best === null || d > best)) best = d
    }
    return best
  }, [asOf, days.rows])

  const notFound = filmQ.rows !== undefined && !f
  const firstDay = str(f?.first_as_of)
  const released = str(f?.release_date)
  const runEnd = str(f?.first_run_end)
  const jumps: Jump[] = [
    ...(released ? [{ label: 'Release date', day: released }] : []),
    ...(firstList ? [{ label: 'First on Variety’s list', day: firstList }] : []),
    ...(runEnd ? [{ label: 'End of first run', day: runEnd }] : []),
  ].sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0))
  // The controls' "Jump to" line, when there is one, makes their box a line taller.
  const jumpLine = jumps.some((j) => j.day >= min)
  const summaryReady = asOf !== undefined && (early ? rentMine.rows : mine.rows) !== undefined

  return (
    <>
      <PageHead
        section="Film"
        crumbs={[
          { label: 'Films', to: '/films' },
          ...(f ? [{ label: letterOf(String(f.title)), to: `/films?letter=${encodeURIComponent(letterOf(String(f.title)))}` }] : []),
          { label: title ?? titleId },
        ]}
        title={title ?? (notFound ? 'Film not found' : 'Film')}
        docTitle={title ?? null}
        docTitlePending={!f && !notFound && !error}
      >
        <p>
          Pick a date to see where this film stood on the all-time list on that day. The graph and the tables
          below go weekend by weekend, from the weekend charts, and for films from 2002 on, day by day.
        </p>
      </PageHead>

      {error && <ErrorBox error={error} />}
      {notFound && (
        <p>
          We have no film with the ID <code>{titleId}</code>. Try the search box, or <Link to="/films">browse films A to Z</Link>.
        </p>
      )}
      {!f && !notFound && !error && <LoadingBox what="the film" minHeight={420} />}

      {f && (
        <>
          <Facts f={f} credits={creditsQ.rows} companies={companiesQ.rows} franchises={franchisesQ.rows} genres={genresQ.rows} lists={lists.rows} ones={ones.rows} cpiToday={cpiToday} />

          <SectionBar>Time machine</SectionBar>
          {asOf && latest ? (
            <ViewControls asOf={asOf} latest={latest} min={min} cpi={cpi} jumps={jumps} />
          ) : (
            <ControlsSlot height={jumpLine ? 127 : undefined} />
          )}
          {!summaryReady && (
            <p className="summary" aria-hidden="true">
              &nbsp;
              <br />
              &nbsp;
            </p>
          )}
          {asOf && early && rentMine.rows && (
            <p className="summary">
              {rentMe && rentRank ? (
                <>
                  On <b>{longDay(asOf)}</b>, <b>{String(f.title)}</b> ranked <b>{ordinal(rentRank)}</b> of all time by
                  film rentals, with <b>{money(num(rentMe.amount_usd) ?? 0)}</b>
                  <RentalMark />, as printed in {String(rentMe.publication)}&rsquo;s list of{' '}
                  <Link to={listHref(String(rentMe.publication), String(rentMe.list_date))}>
                    {shortDay(String(rentMe.list_date))}
                  </Link>
                  . Rentals are the studio&rsquo;s share of the box office, not gross.
                </>
              ) : firstList && asOf < firstList ? (
                <>
                  On {longDay(asOf)}, {String(f.title)} wasn&rsquo;t on Variety&rsquo;s all-time list yet (the first
                  list we have it on is <Link to={link({ date: firstList })}>{shortDay(firstList)}</Link>).
                </>
              ) : (
                <>
                  Before 1982 we rank films by the film rentals on Variety&rsquo;s all-time lists, and{' '}
                  {String(f.title)} isn&rsquo;t on any we have. Our weekend charts start on {longDay(FIRST_DAY)}.
                </>
              )}
            </p>
          )}
          {early && rentSlice.rows && rentSlice.rows.length > 0 && (
            <>
              <h2 className="sub-bar">The all-time list around it</h2>
              <RentalsTable rows={rentSlice.rows} caption="The all-time list around this film, by film rentals" me={titleId} />
              <FlagLegend listed />
              <p className="text-small">
                <Link to={`/leaderboard${link({ hl: titleId, page: rentRank ? Math.ceil(rentRank / 100) : null })}`}>
                  See it on the full leaderboard »
                </Link>
              </p>
            </>
          )}
          {early && rentMine.loading && !rentSlice.rows && <LoadingBox what="the rankings" minHeight={620} />}
          {asOf && !early && mine.rows && (
            <p className="summary">
              {me && rank ? (
                <>
                  On <b>{longDay(asOf)}</b>, <b>{String(f.title)}</b> ranked <b>{ordinal(rank)}</b> of all time by{' '}
                  {MEASURE_LONG[measure]}, with <b>{measureValue(measure, num(me.value), cpi.factor)}</b>
                  {measure === 'cpi' ? ` (${cpi.label})` : measure === 'admissions' ? ' tickets' : ''}.
                </>
              ) : firstDay && asOf < firstDay ? (
                <>
                  On {longDay(asOf)}, {String(f.title)} hadn&rsquo;t reached our charts yet (its first was{' '}
                  <Link to={link({ date: firstDay })}>{shortDay(firstDay)}</Link>).
                </>
              ) : (
                <>
                  On {longDay(asOf)}, {String(f.title)} has no {MEASURE_NAMES[measure]} figure in our data.
                </>
              )}
            </p>
          )}
          {!early && slice.rows && slice.rows.length > 0 && (
            <>
              <h2 className="sub-bar">The all-time list around it</h2>
              <Slice rows={slice.rows} titleId={titleId} measure={measure} factor={cpi.factor} />
              <p className="text-small">
                <Link to={`/leaderboard${link({ hl: titleId, page: rank ? Math.ceil(rank / 100) : null })}`}>
                  See it on the full leaderboard »
                </Link>
              </p>
            </>
          )}
          {!early && (mine.loading || slice.loading || !asOf) && !slice.rows && <LoadingBox what="the rankings" minHeight={620} />}
          {!early && recordsQ.rows && recordsQ.rows.length > 0 && asOf && (
            <>
              <h2 className="sub-bar">
                Other charts on this date
                {recordsQ.stale && <span className="font-normal"> (updating…)</span>}
              </h2>
              <RecordRanks rows={recordsQ.rows} titleId={titleId} measure={measure} factor={cpi.factor} link={link} />
              <FlagLegend
                holiday={recordsQ.rows.some((r) => r.long_weekend === true && chartDef(String(r.chart))?.money === true)}
                estimate={recordsQ.rows.some((r) => r.is_estimate === true && chartDef(String(r.chart))?.money === true)}
              />
              <p className="text-small">
                Where it stood on the <Link to={`/records${link({ hl: null })}`}>record charts</Link>, worked out from the
                weekend charts and, for films from 2002 on, the daily grosses. T means tied (the fastest and slowest
                charts count whole weekends or days, so many films tie). Theater charts leave out any weekend we
                don't have every theater count for.
              </p>
            </>
          )}
          {recordsQ.error && <ErrorBox error={recordsQ.error} />}

          {rentSteps.rows && rentSteps.rows.length > 0 && (
            <>
              <SectionBar>Re-releases: how its total grew</SectionBar>
              <p>
                How the film&rsquo;s all-time total grew, from the sources we have. Before 1982 that&rsquo;s
                Variety&rsquo;s all-time list each January: film rentals, the studio&rsquo;s share of the box office. A
                re-issue&rsquo;s money shows up on the next January&rsquo;s list, so the step lands on that list&rsquo;s
                date. From 1982 it&rsquo;s box office gross from the weekend charts
                {releases.rows && releases.rows.length > 0 ? ' (see Releases below)' : ''}.
              </p>
              <h2 className="sub-bar">Before 1982: Variety&rsquo;s January lists (rentals)</h2>
              <RentalSteps rows={rentSteps.rows} />
              <FlagLegend listed />
            </>
          )}

          <SectionBar>Rank over time</SectionBar>
          {timeline.rows && rentTimeline.rows ? (
            points.length || earlyPoints.length ? (
              <figure className="m-0 mb-3">
                <Suspense fallback={<div className="chart-box" style={{ height: 262 }} />}>
                  <RankChart
                    points={points}
                    early={earlyPoints}
                    end={latest ?? (points[points.length - 1] ?? earlyPoints[earlyPoints.length - 1])!.day}
                    selected={asOf ?? (earlyPoints[0] ?? points[0])!.day}
                    onPick={(day) => navigate(link({ date: day }))}
                  />
                </Suspense>
                <figcaption className="text-small">
                  All-time rank by {MEASURE_LONG[measure]}
                  {earlyPoints.length > 0 ? ', and before 1982 by film rentals on Variety’s lists (the dashed stretch)' : ''},
                  to {latest ? shortDay(latest) : 'now'} (rank 1 at the top; the red line marks the date shown). Click
                  the chart to jump to a date.
                </figcaption>
                <details className="mt-1">
                  <summary>Rank history as a table ({earlyPoints.length + points.length} changes)</summary>
                  <TableBox label="Rank history" maxHeight={320}>
                    <table className="grid-table">
                      <caption className="sr-only">Each date the film&rsquo;s all-time rank changed</caption>
                      <thead>
                        <tr>
                          <th scope="col">From</th>
                          <th scope="col" className="num">
                            Rank
                          </th>
                          <th scope="col" className="num">
                            {earlyPoints.length ? 'Figure' : MEASURE_NAMES[measure]}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {rentTimeline.rows.map((r) => (
                          <tr key={`r${String(r.as_of)}`}>
                            <th scope="row">
                              <Link to={link({ date: String(r.as_of) })}>{shortDay(String(r.as_of))}</Link>
                            </th>
                            <td className="num">{num(r.rank) ?? '–'}</td>
                            <td className="num">
                              {money(num(r.value) ?? 0)}
                              <RentalMark />
                            </td>
                          </tr>
                        ))}
                        {timeline.rows.map((r) => (
                          <tr key={String(r.as_of)}>
                            <th scope="row">
                              <Link to={link({ date: String(r.as_of) })}>{shortDay(String(r.as_of))}</Link>
                            </th>
                            <td className="num">{num(r.rank) ?? '–'}</td>
                            <td className="num">{measureValue(measure, num(r.value), cpi.factor)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </TableBox>
                </details>
              </figure>
            ) : (
              <p>No {MEASURE_NAMES[measure]} figures for this film.</p>
            )
          ) : (
            !error && <LoadingBox what="the rank history" minHeight={340} />
          )}

          <SectionBar>Weekend by weekend</SectionBar>
          {weekends.rows ? (
            weekends.rows.length ? (
              <>
                <Weekends rows={weekends.rows} highlight={highlightWeekend} />
                <FlagLegend estimate={weekends.rows.some((r) => r.is_estimate === true)} />
              </>
            ) : (
              <p>
                This film has no weekend charts in our data{f.baseline === true ? ' (its total comes from before 1982)' : ''}.
                {num(f.uncharted_gross) !== null && ' Box Office Mojo had none for it either, only its total.'}
              </p>
            )
          ) : (
            !error && <LoadingBox what="the weekend charts" minHeight={500} />
          )}

          {dailyRuns ? (
            <>
              <SectionBar>Day by day</SectionBar>
              {days.rows ? (
                days.rows.length ? (
                  <DayRun rows={days.rows} highlight={highlightDay} />
                ) : (
                  <p>We have no daily grosses for this film. No archived copy of its Box Office Mojo page has them.</p>
                )
              ) : (
                !error && <LoadingBox what="the daily grosses" minHeight={500} />
              )}
            </>
          ) : null}

          {intlRun.rows?.length || intlMarkets.rows?.length ? (
            <>
              <SectionBar>Overseas</SectionBar>
              {intlRun.rows && intlRun.rows.length > 0 && (
                <>
                  <OverseasOn rows={intlRun.rows} asOf={asOf} />
                  <OverseasRun rows={intlRun.rows} highlight={highlightAbroad} />
                </>
              )}
              {intlMarkets.rows && intlMarkets.rows.length > 0 && <OverseasMarkets rows={intlMarkets.rows} />}
            </>
          ) : null}

          {releases.rows && releases.rows.length > 0 && (
            <>
              <SectionBar>Releases</SectionBar>
              <Releases rows={releases.rows} />
            </>
          )}
          <p className="text-small">
            <Link to={`/leaderboard${link({ hl: null })}`}>The all-time leaderboard on this date »</Link>
          </p>
        </>
      )}
    </>
  )
}
