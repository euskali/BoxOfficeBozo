import { Fragment, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { getManifest } from '../db/store'
import { BlankCheckProvider, setBlankCheckMode, useBlankCheckMode } from '../lib/blankCheck'
import { formatRetroDate } from '../lib/formatRetroDate'
import { NOTICE_URL, REPO_URL } from '../lib/links'
import { SOURCES } from '../sources'
import SearchBox from './SearchBox'

/** The six sections, in nav order. The order sets each section's colour (`t1` to `t6`) and icon. */
export const NAV = [
  { to: '/', label: 'Home', end: true, tile: 't1', icon: 'home' },
  { to: '/films', label: 'Films', tile: 't2', icon: 'film' },
  { to: '/leaderboard', label: 'Leaderboard', tile: 't3', icon: 'trophy' },
  { to: '/people', label: 'People', tile: 't4', icon: 'people' },
  { to: '/weekend', label: 'Weekend Charts', tile: 't5', icon: 'cash' },
  { to: '/about', label: 'About', tile: 't6', icon: 'about' },
] as const

const BROWSE = [
  { to: '/leaderboard', label: 'All-time leaderboard' },
  { to: '/champions', label: 'Every all-time #1' },
  { to: '/leaderboard?m=cpi', label: 'Adjusted for inflation' },
  { to: '/leaderboard?m=admissions', label: 'By tickets sold' },
  { to: '/worldwide', label: 'Worldwide, all time' },
  { to: '/people', label: 'Top directors' },
  { to: '/people?role=actor', label: 'Top actors' },
  { to: '/weekend', label: 'Latest weekend chart' },
  { to: '/showdown', label: 'Showdown: films side by side' },
  { to: '/films', label: 'Films A to Z' },
  { to: '/lists', label: "Variety's all-time list, 1955" },
]

/** Newest first; the newest carries the NEW! badge. */
const NEWS = [
  {
    date: 'Dec 5 2026',
    text: "In Blank Check mode, each film the podcast covered that opened in our charts has a little question mark after its episode marks. It goes straight to that film's Box Office Game, which now shows all the titles and hints.",
  },
  {
    date: 'Dec 5 2026',
    text: "Top actors count every star now, not just the first four billed. A film counts for everyone its Starring list on Wikipedia names, so big ensemble films count for their whole billed cast. A film with no list counts for its top 10.",
  },
  {
    date: 'Dec 5 2026',
    text: "Old all-time lists. Variety printed one every January. Its list from 1955 is up, typed in from the old issue: 124 films, with what they had earned in rentals.",
  },
  {
    date: 'Dec 5 2026',
    text: 'Showdown. Put up to five films side by side and see how their totals grew week by week, with the week each one reached $100M, $200M and so on.',
  },
  {
    date: 'Dec 5 2026',
    text: 'New page: every film that was #1 all time, and the day the next one passed it. It works by inflation and by tickets too, and for films from any years.',
  },
  {
    date: 'Dec 5 2026',
    text: "Worldwide grosses. There is a worldwide list, all time and by year since 1989, from Box Office Mojo's worldwide charts in the Wayback Machine. Film pages show it too.",
  },
  {
    date: 'Dec 4 2026',
    text: 'Blank Check mode. Turn it on in the box at the side and every film the podcast covered gets its episode number, main feed or Patreon. There is a Box Office Game page for each of them too.',
  },
  { date: 'Dec 4 2026', text: 'The loading boxes count up in text now, like a download in DOS.' },
  { date: 'Dec 4 2026', text: 'The buttons and the hit counter at the bottom of the page are gone.' },
  { date: 'Dec 4 2026', text: 'The name on the sign is in Palatino now, one colour a letter. So are the page titles.' },
  { date: 'Dec 4 2026', text: 'A new clown on the sign, from the same clipart disc, coloured in MS Paint.' },
  {
    date: 'Dec 4 2026',
    text: 'Real 90s art. The globe, the film strip and the page are the old public domain icons from NCSA Mosaic. The clown on the sign, the trophy, the people, the bag of cash and the pictures on the home page come from two clipart discs from the 90s.',
  },
  {
    date: 'Dec 3 2026',
    text: "New Data checks page under About. It lists weekends with no chart, running totals that went down, and releases we couldn't match to a film.",
  },
  {
    date: 'Dec 3 2026',
    text: 'Top billing is fixed. Psycho now starts with Anthony Perkins, and The Hunger Games with Jennifer Lawrence. Billing comes from the Starring lists on Wikipedia.',
  },
  {
    date: 'Dec 3 2026',
    text: 'Older films are on the lists now. The Sound of Music, The Exorcist, Snow White and about 140 more hits from before 1982 count, along with their re-issues.',
  },
  { date: 'Dec 3 2026', text: 'New look. There is a sign out front and the buttons are brighter. The numbers did not change.' },
  { date: 'Nov 25 2026', text: 'The About page has data notes now. They say where the numbers come from and what is still rough.' },
  { date: 'Nov 24 2026', text: 'The site is up. Leaderboards, film and people pages, and weekend charts for any date since 1982.' },
  { date: 'Nov 5 2026', text: 'Site scaffolded. Hello 1999!' },
]

/** The Blank Check mode switch, with the mode's own pages. */
function BlankCheckBox() {
  const on = useBlankCheckMode()
  const choice = (value: boolean, label: string) =>
    on === value ? (
      <b aria-current="true" className="current-choice">
        {label}
      </b>
    ) : (
      <button type="button" className="link-button" onClick={() => setBlankCheckMode(value)}>
        {label}
      </button>
    )
  return (
    <section className="box" aria-labelledby="side-bc">
      <h2 id="side-bc" className="bar m-0 text-body">
        Blank Check mode
      </h2>
      <div className="p-2">
        <p className="m-0">
          <span className="font-bold">Mode:</span> {choice(true, 'On')}
          <span aria-hidden="true"> | </span>
          {choice(false, 'Off')}
        </p>
        <p className="side-note">
          Films the podcast covered get their episode:{' '}
          <span className="bc-mark bc-main">BC 130</span> on the main feed,{' '}
          <span className="bc-mark bc-patreon">SF072</span> on Patreon.
        </p>
        <ul className="dot-list">
          <li>
            <Link to="/blankcheck">Films covered on Blank Check</Link>
          </li>
          <li>
            <Link to="/game">The Box Office Game, any weekend</Link>
          </li>
        </ul>
      </div>
    </section>
  )
}

function Sidebar({ search }: { search: boolean }) {
  return (
    <aside aria-label="Sidebar" className="side">
      {search && (
        <section className="box" aria-labelledby="side-search">
          <h2 id="side-search" className="bar m-0 text-body">
            Search
          </h2>
          <div className="p-2">
            <SearchBox />
          </div>
        </section>
      )}

      <BlankCheckBox />

      <section className="promo" aria-labelledby="side-browse">
        <h2 id="side-browse" className="promo-head">
          Inside BoxOfficeBozo!
        </h2>
        <div className="promo-body">
          <ul className="dot-list">
            {BROWSE.map((b) => (
              <li key={b.to}>
                <Link to={b.to}>{b.label}</Link>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="promo" aria-labelledby="side-news">
        <h2 id="side-news" className="promo-head">
          Site News
        </h2>
        <div className="promo-body">
          <ul className="side-news">
            {NEWS.map((n, i) => (
              <li key={n.text}>
                <b>{n.date}:</b> {i === 0 && <span className="badge-new">NEW!</span>} {n.text}
              </li>
            ))}
          </ul>
        </div>
      </section>
    </aside>
  )
}

/** A loud box when public/data holds `make sample-data` output instead of real data. */
function SampleBanner() {
  const [sample, setSample] = useState(false)
  useEffect(() => {
    let live = true
    getManifest().then((m) => live && setSample(m?.sample === true))
    return () => {
      live = false
    }
  }, [])
  if (!sample) return null
  return (
    <p className="sample-banner" role="note">
      <b>SAMPLE DATA:</b> these are fictional films with made-up numbers, from <code>make sample-data</code>, for
      local development only. Nothing here is real box office data.
    </p>
  )
}

/** "/" jumps to the search box from anywhere (unless you're typing in a field). */
function useSlashToSearch(): void {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return
      const t = e.target as HTMLElement | null
      if (t && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))) return
      const box = document.querySelector<HTMLInputElement>('input[data-site-search]')
      if (box) {
        e.preventDefault()
        box.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
}

/**
 * The sign's letters take blue, yellow, red and green in turn. The nose falls on a red turn, so the
 * letters either side of it are never red. The login page (worker/gate.ts) spells it the same way.
 */
const SIGN_COLOURS = ['blue', 'yellow', 'red', 'green'] as const
const SIGN_LETTERS = [...'BoxOfficeB', 'nose', ...'zo']

/**
 * The sign out front: the name and a clown, on a white tent under a striped awning, the first o of
 * Bozo a red nose. The clown is a public file because the login page shows it too.
 */
function Marquee() {
  return (
    <header className="marquee">
      <div className="marquee-plate marquee-row">
        <div className="marquee-name">
          <span className="sr-only">BoxOfficeBozo</span>
          <span aria-hidden="true">
            {SIGN_LETTERS.map((ch, i) =>
              ch === 'nose' ? (
                <span key={i} className="nose">
                  o
                </span>
              ) : (
                <span key={i} className={`sign-${SIGN_COLOURS[i % 4]}`}>
                  {ch}
                </span>
              ),
            )}
          </span>
        </div>
        <img className="marquee-clown" src={`${import.meta.env.BASE_URL}img/clown.gif`} alt="" width={57} height={49} />
      </div>
    </header>
  )
}

export default function Layout() {
  const { pathname } = useLocation()
  useSlashToSearch()
  return (
    <div className="page">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-10 focus:bg-page focus:p-2"
      >
        Skip to content
      </a>

      <Marquee />

      <nav aria-label="Main" className="tile-nav">
        <ul>
          {NAV.map((item) => (
            <li key={item.to}>
              <NavLink to={item.to} end={'end' in item ? item.end : undefined} className={`tile ${item.tile}`}>
                <span className={`ico ico-${item.icon}`} aria-hidden="true" />
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <div className="ribbon">
        <Link to="/films">Films</Link>
        <span>Pick any date since 1982</span>
        <Link to="/people">People</Link>
      </div>

      <BlankCheckProvider>
        <div className="cols">
          {/* The sidebar comes after main, so it drops under the content on a phone. */}
          <main id="content" tabIndex={-1}>
            <SampleBanner />
            <Outlet />
          </main>
          <Sidebar search={pathname !== '/'} />
        </div>
      </BlankCheckProvider>

      <footer className="footer">
        <p>Last updated: {formatRetroDate(new Date(__BUILD_DATE__))}</p>
        <p data-testid="footer-credits">
          Data:{' '}
          {SOURCES.map((s, i) => (
            <Fragment key={s.id}>
              {i > 0 && ' · '}
              <a href={s.url}>{s.label}</a>
              {s.footer_note && ` (${s.footer_note})`}
            </Fragment>
          ))}
          . Not affiliated with IMDb, Box Office Mojo, or The Numbers.
        </p>
        <p>
          <a href={NOTICE_URL}>Data Notice</a> | <a href={REPO_URL}>GitHub repo</a>
        </p>
      </footer>
    </div>
  )
}
