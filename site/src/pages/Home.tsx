import { Fragment } from 'react'
import { Link } from 'react-router'
import { FilmLink, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { BaselineMark, FlagLegend } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import { useTitle } from '../components/PageHead'
import SearchBox from '../components/SearchBox'
import SectionBar from '../components/SectionBar'
import TableBox from '../components/TableBox'
import { useQuery } from '../db/useQuery'
import { addYears, sundayOnOrBefore, today } from '../lib/dates'
import { longDay, money } from '../lib/format'
import { NOTICE_URL, REPO_URL } from '../lib/links'
import { SHOWDOWN_EXAMPLES, showdownHref } from '../lib/showdown'
import { useLatestDate, useView } from '../lib/view'
import { leaderboard, weekendChart } from '../queries'
import { listHref } from './Lists'
import cameraPic from '../assets/clipart/camera.gif'
import clapperPic from '../assets/clipart/clapper.gif'
import clapperOpenPic from '../assets/clipart/clapper-open.gif'
import clockPic from '../assets/clipart/clock.gif'
import directorPic from '../assets/clipart/director.gif'
import globePic from '../assets/clipart/globe.gif'
import infoPic from '../assets/clipart/info.gif'
import micPic from '../assets/clipart/mic.gif'
import projectorPic from '../assets/clipart/projector.gif'
import questionPic from '../assets/clipart/question.gif'
import ribbonPic from '../assets/clipart/ribbon.gif'
import trophyPic from '../assets/clipart/trophy.gif'

const YEARS_AGO = [10, 20, 30, 40] as const
const DEFAULT_AGO = 30
const TOP = 10

function TopTen() {
  const { latest, error: latestError } = useLatestDate()
  const q = useQuery(latest ? leaderboard({ asOf: latest, measure: 'nominal', limit: TOP }) : null)
  const error = q.error ?? latestError
  if (error) return <ErrorBox error={error} />
  if (!q.rows || !latest) return <LoadingBox what="the all-time top 10" minHeight={330} />
  const then = (years: number) => `/leaderboard?date=${addYears(latest, -years)}`
  return (
    <>
      <TableBox label="All-time top 10">
        <table className="grid-table w-full">
          <caption>All-time top {TOP} as of {longDay(latest)}, by box office gross</caption>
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
                Total gross
              </th>
            </tr>
          </thead>
          <tbody>
            {q.rows.map((r) => (
              <tr key={String(r.title_id)}>
                <th scope="row" className="num">
                  {num(r.rank)}
                </th>
                <td>
                  <FilmLink id={r.title_id} title={r.title} />
                  <BaselineMark baseline={r.baseline} rental={r.baseline_is_rental} />
                </td>
                <td className="num">{num(r.year)}</td>
                <td className="num">{money(num(r.value) ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
      <FlagLegend baseline={q.rows.some((r) => r.baseline === true && r.baseline_is_rental !== true)} rental={q.rows.some((r) => r.baseline_is_rental === true && r.baseline === true)} />
      <p>
        <Link to="/leaderboard">Full leaderboard »</Link> · <Link to="/leaderboard?m=cpi">Adjusted for inflation »</Link> ·{' '}
        <Link to="/leaderboard?m=admissions">By tickets sold »</Link>
        <br />
        The same list as it stood in{' '}
        {[10, 20, 30, 40].map((y, i) => (
          <Fragment key={y}>
            {i > 0 && ', '}
            <Link to={then(y)}>{Number(latest.slice(0, 4)) - y}</Link>
          </Fragment>
        ))}
        .
      </p>
    </>
  )
}

function ThisWeekend() {
  const { params, link } = useView()
  const asked = Number(params.get('ago'))
  const ago = (YEARS_AGO as readonly number[]).includes(asked) ? asked : DEFAULT_AGO
  const onDate = addYears(today(), -ago)
  const q = useQuery(weekendChart({ onDate }))
  const weekend = str(q.rows?.[0]?.weekend_end)
  return (
    <>
      <nav aria-label="Years ago" className="mb-2">
        <span className="font-bold">Go back:</span>{' '}
        {YEARS_AGO.map((y, i) => (
          <Fragment key={y}>
            {i > 0 && <span aria-hidden="true"> | </span>}
            {y === ago ? (
              <b aria-current="true" className="current-choice">
                {y} years
              </b>
            ) : (
              <Link to={link({ ago: y === DEFAULT_AGO ? null : y })} preventScrollReset>
                {y} years
              </Link>
            )}
          </Fragment>
        ))}
      </nav>
      {q.error && <ErrorBox error={q.error} />}
      {!q.rows && !q.error && <LoadingBox what="the weekend chart" minHeight={330} />}
      {q.rows && weekend && (
        <>
          <TableBox label="This weekend in history">
            <table className="grid-table w-full">
              <caption>Weekend ending {longDay(weekend)}</caption>
              <thead>
                <tr>
                  <th scope="col" className="num">
                    Rank
                  </th>
                  <th scope="col">Title</th>
                  <th scope="col" className="num">
                    Weekend gross
                  </th>
                  <th scope="col" className="num">
                    Total gross
                  </th>
                </tr>
              </thead>
              <tbody>
                {q.rows.slice(0, TOP).map((r) => (
                  <tr key={String(r.release_id)}>
                    <th scope="row" className="num">
                      {num(r.rank) ?? '–'}
                    </th>
                    <td>
                      {str(r.title_id) ? <FilmLink id={r.title_id} title={str(r.charted_title) ?? r.title} /> : str(r.charted_title)}
                      {num(r.weeks) === 1 && num(r.last_rank) === null && <span className="badge-new ml-1">NEW!</span>}
                    </td>
                    <td className="num">{num(r.weekend_gross) === null ? '–' : money(num(r.weekend_gross)!)}</td>
                    <td className="num">{num(r.total_gross) === null ? '–' : money(num(r.total_gross)!)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
          <p>
            <Link to={`/weekend?date=${weekend}`}>The whole chart for that weekend »</Link>
          </p>
        </>
      )}
    </>
  )
}

interface DirLink {
  label: string
  /** A view on this site... */
  to?: string
  /** ...or a page elsewhere. */
  href?: string
  /** Words for screen readers after the label. */
  more?: string
}

function DirAnchor({ link, className }: { link: DirLink; className?: string }) {
  const text = (
    <>
      {link.label}
      {link.more && <span className="sr-only"> {link.more}</span>}
    </>
  )
  return link.to ? (
    <Link to={link.to} className={className}>
      {text}
    </Link>
  ) : (
    <a href={link.href} className={className}>
      {text}
    </a>
  )
}

/** A clipart picture from a 90s disc, its source and size in assets/icons/README.md. */
interface DirPic {
  src: string
  width: number
  height: number
}

const PICS = {
  trophy: { src: trophyPic, width: 27, height: 52 },
  clapper: { src: clapperPic, width: 81, height: 49 },
  director: { src: directorPic, width: 72, height: 52 },
  projector: { src: projectorPic, width: 75, height: 51 },
  clock: { src: clockPic, width: 85, height: 48 },
  info: { src: infoPic, width: 49, height: 52 },
  ribbon: { src: ribbonPic, width: 30, height: 52 },
  clapperOpen: { src: clapperOpenPic, width: 54, height: 52 },
  globe: { src: globePic, width: 42, height: 52 },
  mic: { src: micPic, width: 25, height: 52 },
  camera: { src: cameraPic, width: 80, height: 52 },
  question: { src: questionPic, width: 53, height: 52 },
} satisfies Record<string, DirPic>

/**
 * A web-guide index of the site: a clipart picture, a bold link to the section and a line of
 * links straight into it. Every link goes to a real view.
 */
function Directory() {
  const now = today()
  const ago = (years: number) => sundayOnOrBefore(addYears(now, -years))
  const entries: { pic: DirPic; main: DirLink; sub: DirLink[] }[] = [
    {
      pic: PICS.trophy,
      main: { to: '/leaderboard', label: 'All-time leaderboard' },
      sub: [
        { to: '/leaderboard', label: 'Nominal $' },
        { to: '/leaderboard?m=cpi', label: 'CPI-adjusted $' },
        { to: '/leaderboard?m=admissions', label: 'Est. tickets' },
      ],
    },
    {
      pic: PICS.ribbon,
      main: { to: '/champions', label: 'Every all-time #1' },
      sub: [
        { to: '/champions', label: 'Nominal $' },
        { to: '/champions?m=cpi', label: 'CPI-adjusted $' },
        { to: '/champions?m=admissions', label: 'Est. tickets' },
      ],
    },
    {
      pic: PICS.clapper,
      main: { to: '/films', label: 'Films A to Z' },
      sub: ['#', 'A', 'B', 'C', 'D', 'E', 'F', 'G'].map((l) => ({
        to: `/films?letter=${encodeURIComponent(l)}`,
        label: l,
        more: l === '#' ? '(numbers and symbols)' : undefined,
      })),
    },
    {
      pic: PICS.clapperOpen,
      main: { to: '/showdown', label: 'Showdown' },
      sub: SHOWDOWN_EXAMPLES.slice(1, 3).map((e) => ({ to: showdownHref(e.ids), label: e.label })),
    },
    {
      pic: PICS.director,
      main: { to: '/people', label: 'People' },
      sub: [
        { to: '/people', label: 'Top directors' },
        { to: '/people?role=actor', label: 'Top actors' },
      ],
    },
    {
      pic: PICS.projector,
      main: { to: '/weekend', label: 'Weekend charts' },
      sub: [
        { to: '/weekend', label: 'Latest' },
        { to: `/weekend?date=${ago(10)}`, label: '10 years ago' },
        { to: `/weekend?date=${ago(30)}`, label: '30 years ago' },
      ],
    },
    {
      pic: PICS.globe,
      main: { to: '/worldwide', label: 'Worldwide box office' },
      sub: [
        { to: '/worldwide', label: 'All time' },
        ...[1, 10, 20].map((y) => {
          const year = Number(now.slice(0, 4)) - y
          return { to: `/worldwide?year=${year}`, label: String(year), more: '(that year worldwide)' }
        }),
      ],
    },
    {
      pic: PICS.clock,
      main: { to: `/leaderboard?date=${ago(40)}`, label: 'Old leaderboards' },
      sub: [40, 30, 20, 10].map((y) => ({
        to: `/leaderboard?date=${ago(y)}`,
        label: ago(y).slice(0, 4),
        more: '(the leaderboard then)',
      })),
    },
    {
      pic: PICS.camera,
      main: { to: '/lists', label: 'Old all-time lists' },
      sub: [{ to: listHref('Variety', '1955-01-05', false), label: 'Variety, Jan 5 1955' }],
    },
    {
      pic: PICS.mic,
      main: { to: '/blankcheck', label: 'Films covered on Blank Check' },
      sub: [
        { to: '/blankcheck?feed=main', label: 'Main feed' },
        { to: '/blankcheck?feed=patreon', label: 'Patreon' },
      ],
    },
    {
      pic: PICS.question,
      main: { to: '/game', label: 'The Box Office Game' },
      sub: [
        { to: '/game?play=1', label: 'Latest weekend' },
        { to: `/game?date=${ago(10)}&play=1`, label: '10 years ago' },
        { to: `/game?date=${ago(30)}&play=1`, label: '30 years ago' },
      ],
    },
    {
      pic: PICS.info,
      main: { to: '/about', label: 'About the data' },
      sub: [
        { to: '/about', label: 'Data notes' },
        { to: '/about/checks', label: 'Data checks' },
        { href: NOTICE_URL, label: 'Data Notice' },
        { href: REPO_URL, label: 'GitHub repo' },
      ],
    },
  ]
  return (
    <nav aria-label="Directory">
      <ul className="directory">
        {entries.map((e) => (
          <li key={e.main.label}>
            <span className="dir-pic">
              <img src={e.pic.src} width={e.pic.width} height={e.pic.height} alt="" />
            </span>
            <div>
              <DirAnchor link={e.main} className="dir-main" />
              <span className="dir-sub">
                {e.sub.map((s, i) =>
                  i < e.sub.length - 1 ? (
                    <Fragment key={s.label}>
                      <DirAnchor link={s} />
                      {', '}
                    </Fragment>
                  ) : (
                    <span key={s.label} className="whitespace-nowrap">
                      <DirAnchor link={s} />
                      &hellip;
                    </span>
                  ),
                )}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </nav>
  )
}

export default function Home() {
  useTitle(null)
  return (
    <>
      <SectionBar>Home</SectionBar>
      <h1>Welcome to BoxOfficeBozo</h1>
      <p>
        This site shows the all-time box office lists the way they looked on any date since 1982. Pick a
        date and rank the films by gross, by gross adjusted for inflation, or by tickets sold. Every film
        has a page that shows how it moved up the list, and directors and actors have career totals for
        any date too.
      </p>
      <hr />
      <div className="box mb-3 p-2">
        <SearchBox size="big" />
      </div>
      <Directory />

      <SectionBar>The all-time top 10 today</SectionBar>
      <TopTen />

      <SectionBar>This weekend in history</SectionBar>
      <ThisWeekend />
    </>
  )
}
