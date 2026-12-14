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
  { to: '/records', label: 'Record charts' },
  { to: '/leaderboard?m=cpi', label: 'Adjusted for inflation' },
  { to: '/leaderboard?m=admissions', label: 'By tickets sold' },
  { to: '/worldwide', label: 'Worldwide all time' },
  { to: '/people', label: 'Top directors' },
  { to: '/people?role=actor', label: 'Top actors' },
  { to: '/studios', label: 'Top studios' },
  { to: '/studios?show=production', label: 'Top production companies' },
  { to: '/genres', label: 'Top genres' },
  { to: '/franchises', label: 'Top franchises' },
  { to: '/weekend', label: 'Latest weekend chart' },
  { to: '/showdown', label: 'Showdown: films side by side' },
  { to: '/quiz', label: 'Quiz: name the all-time top 5' },
  { to: '/films', label: 'Films A to Z' },
  { to: '/lists', label: "Variety's all-time lists, 1949–80" },
  { to: '/number-ones', label: "Variety's weekly #1s, 1946–64" },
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
            <Link to="/game">The Box Office Game</Link>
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
          <p className="side-news">COMING SOON</p>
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
          . Not affiliated with IMDb, Box Office Mojo, The Numbers, or the Blank Check podcast.
        </p>
        <p>
          <a href={NOTICE_URL}>Data Notice</a> | <a href={REPO_URL}>GitHub repo</a>
        </p>
      </footer>
    </div>
  )
}
