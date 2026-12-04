import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { EpisodeMark } from '../components/BcMark'
import { FilmLink, num, str } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { EstimateMark } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { FEED_NAMES, type Episode, type Feed } from '../lib/blankCheck'
import { FIRST_DAY, parseDay, today } from '../lib/dates'
import { count, longDay, money, pctChange, shortDay } from '../lib/format'
import { afterFirstSentence, BLANK, blankTitle, firstSentence } from '../lib/sentence'
import { blankCheckMarks, film, game, GAME_TOP } from '../queries'

/** The hints, in the order the game gives them: the vaguest first. */
const HINTS = ['Genre', 'Distributor', 'Studio', 'Tagline', 'Story', 'Directed by', 'Starring'] as const
type Hint = (typeof HINTS)[number]
type Hide = (s: string) => string

/** A film's taglines, one at a time: "1 of 3 ›" swaps the next one in where the first was. */
function Taglines({ lines, hide }: { lines: string[]; hide: Hide }) {
  const [i, setI] = useState(0)
  const n = lines.length
  return (
    <>
      <q>{hide(lines[i] ?? '')}</q>
      {n > 1 && (
        <>
          {' '}
          <button
            type="button"
            className="link-button text-small whitespace-nowrap"
            onClick={() => setI((i + 1) % n)}
            aria-label={`Tagline ${i + 1} of ${n}. Show the next one`}
          >
            {i + 1} of {n} ›
          </button>
        </>
      )}
    </>
  )
}

/** The first sentence of the plot, and the rest behind "more". */
function Story({ text, hide }: { text: string; hide: Hide }) {
  const [open, setOpen] = useState(false)
  const rest = afterFirstSentence(text)
  return (
    <>
      {hide(firstSentence(text))}
      {rest &&
        (open ? (
          <> {hide(rest)}</>
        ) : (
          <>
            {' '}
            <button type="button" className="link-button text-small" onClick={() => setOpen(true)} aria-label="Show the rest of the story">
              more
            </button>
          </>
        ))}
    </>
  )
}

function hintValues(r: Row, hide: Hide): Record<Hint, ReactNode | null> {
  const taglines = [str(r.tagline), ...(Array.isArray(r.other_taglines) ? (r.other_taglines as unknown[]) : [])].filter(
    (t): t is string => typeof t === 'string' && t.length > 0,
  )
  const overview = str(r.overview)
  const text = (v: unknown) => (str(v) ? hide(str(v)!) : null)
  return {
    Genre: str(r.genres),
    Distributor: str(r.distributor),
    Studio: text(r.studios),
    Tagline: taglines.length ? <Taglines lines={taglines} hide={hide} /> : null,
    Story: overview ? <Story text={overview} hide={hide} /> : null,
    'Directed by': str(r.directors),
    Starring: str(r.starring),
  }
}

/** One place on the chart: its numbers, then the hints, in a box. */
function Place({ r, play, lastWeek }: { r: Row; play: boolean; lastWeek: boolean }) {
  const [shown, setShown] = useState(false)
  const [hints, setHints] = useState(1)
  const title = str(r.title) ?? str(r.charted_title) ?? '?'
  const charted = str(r.charted_title)
  const year = num(r.year)
  const hidden = play && !shown
  const hide: Hide = (s) => (hidden ? blankTitle(charted ? blankTitle(s, charted) : s, title) : s)
  const values = hintValues(r, hide)
  const available = HINTS.filter((h) => values[h] !== null)
  const visible = hidden ? available.slice(0, hints) : available
  const rank = num(r.rank)
  const weeks = num(r.weeks)
  const theaters = num(r.theaters)
  const total = num(r.total_gross)
  const gross = num(r.weekend_gross)
  const lastRank = num(r.last_rank)
  const lastGross = num(r.last_weekend_gross)
  const change = pctChange(gross, lastGross)
  const isFilm = r.is_film === true
  return (
    <section className={`box mb-3${isFilm && !hidden ? ' game-film' : ''}`} aria-label={`Number ${rank ?? '?'}`}>
      <h3 className="bar game-bar m-0 text-body">
        {rank ?? '–'}.{' '}
        {hidden ? (
          <span aria-label="Title hidden">{BLANK}</span>
        ) : str(r.title_id) ? (
          <FilmLink id={r.title_id} title={title} />
        ) : (
          title
        )}
        {!hidden && year !== null && ` (${year})`}
        {weeks === 1 && (
          <>
            {' '}
            <span className="badge-new">NEW!</span>
          </>
        )}
      </h3>
      <table className="grid-table facts w-full">
        <tbody>
          <tr>
            <th scope="row" className="w-28">
              Weekend
            </th>
            <td>
              {gross === null ? '–' : money(gross)}
              <EstimateMark estimate={r.is_estimate} />
              {change && ` (${change})`}
              {theaters !== null && ` at ${count(theaters)} theaters`}
              {weeks !== null && weeks > 1 && `, week ${weeks}`}
              {weeks !== null && weeks > 1 && total !== null && `, ${money(total)} so far`}
            </td>
          </tr>
          {weeks !== null && weeks > 1 && (
            <tr>
              <th scope="row">Last week</th>
              <td>
                {lastRank !== null
                  ? `#${lastRank}${lastGross !== null ? ` with ${money(lastGross)}` : ''}`
                  : lastWeek
                    ? 'not on the chart'
                    : 'no chart that week'}
              </td>
            </tr>
          )}
          {visible.map((h) => (
            <tr key={h}>
              <th scope="row">{h}</th>
              <td>{values[h]}</td>
            </tr>
          ))}
          {available.length === 0 && (
            <tr>
              <th scope="row">Hints</th>
              <td className="text-muted">none for this film yet</td>
            </tr>
          )}
        </tbody>
      </table>
      {hidden && (
        <p className="m-0 p-2">
          {hints < available.length && (
            <>
              <button type="button" className="btn-bevel" onClick={() => setHints(hints + 1)}>
                [ Another hint ]
              </button>{' '}
            </>
          )}
          <button type="button" className="btn-bevel" onClick={() => setShown(true)}>
            [ Show the title ]
          </button>
        </p>
      )}
      {isFilm && !hidden && <p className="m-0 px-2 py-1 text-small font-bold">The film this game is for.</p>}
    </section>
  )
}

/** Days since 1970 of a 'YYYY-MM-DD' day. */
function dayNumber(day: string): number {
  return Date.parse(`${day}T00:00:00Z`) / 86_400_000
}

function episodeOf(r: Row): Episode {
  return {
    episode: String(r.episode),
    episodeNo: num(r.episode_no),
    feed: (str(r.feed) ?? 'other') as Feed,
    series: str(r.series),
    page: str(r.page),
  }
}

export default function Game() {
  const { titleId = null } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const dateId = useId()
  const asked = parseDay(params.get('date'))
  // with no film, the latest weekend unless a date was asked for
  const onDate = asked ?? (titleId ? null : today())
  const play = params.get('play') === '1'
  const filmQ = useQuery(titleId ? film({ titleId }) : null)
  const gameQ = useQuery(game({ titleId, onDate }))
  const marksQ = useQuery(titleId ? blankCheckMarks() : null)
  const f = filmQ.rows?.[0]
  const rows = gameQ.rows
  const first = rows?.[0]
  const weekend = str(first?.weekend_end)
  const opening = str(first?.opening_weekend)
  const prev = str(first?.prev_weekend_end)
  const next = str(first?.next_weekend_end)
  const filmName = f ? `${String(f.title)}${num(f.year) !== null ? ` (${num(f.year)})` : ''}` : null
  const episodes = (marksQ.rows ?? []).filter((r) => r.title_id === titleId).map(episodeOf)
  const top = (rows ?? []).filter((r) => (num(r.rank) ?? Infinity) <= GAME_TOP)
  const below = (rows ?? []).filter((r) => (num(r.rank) ?? Infinity) > GAME_TOP)
  const error = filmQ.error ?? gameQ.error
  const notFound = titleId !== null && filmQ.rows !== undefined && !f
  const isOpening = weekend !== null && weekend === opening
  // the chart before is "last week" when it ended within 10 days (as on the weekend chart page)
  const lastWeek = weekend !== null && prev !== null && dayNumber(weekend) - dayNumber(prev) <= 10
  const ready = rows !== undefined && (titleId === null || f !== undefined)
  const base = titleId ? `/game/${encodeURIComponent(titleId)}` : '/game'

  function at(date: string | null): string {
    const p = new URLSearchParams()
    if (date) p.set('date', date)
    if (play) p.set('play', '1')
    const q = p.toString()
    return q ? `${base}?${q}` : base
  }
  function setPlay(on: boolean) {
    const p = new URLSearchParams(params)
    if (on) p.set('play', '1')
    else p.delete('play')
    setParams(p, { replace: true })
  }
  function go(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const v = new FormData(e.currentTarget).get('date')
    if (typeof v === 'string' && v) navigate(at(v))
  }
  const choice = (on: boolean, label: string) =>
    play === on ? (
      <b aria-current="true" className="current-choice">
        {label}
      </b>
    ) : (
      <button type="button" className="link-button" onClick={() => setPlay(on)}>
        {label}
      </button>
    )

  const heading = filmName
    ? `Box Office Game: ${filmName}`
    : !titleId && weekend
      ? `Box Office Game: ${shortDay(weekend)}`
      : 'Box Office Game'

  return (
    <>
      <PageHead
        section="Box Office Game"
        crumbs={[
          { label: 'Blank Check', to: '/blankcheck' },
          ...(f ? [{ label: String(f.title), to: `/film/${encodeURIComponent(titleId!)}` }] : []),
          { label: 'Box Office Game' },
        ]}
        title={heading}
        docTitlePending={titleId !== null && !f && !notFound && !error}
      >
        <p>
          {titleId
            ? 'The top ten films on the weekend this one opened, with hints for each. Name them in order.'
            : 'The top ten films on any weekend since 1982, with hints for each. Name them in order.'}{' '}
          Hide the titles to play along, then ask for hints one at a time.
        </p>
      </PageHead>

      {episodes.length > 0 && (
        <p>
          <b>On Blank Check:</b>{' '}
          {episodes.map((e, i) => (
            <span key={`${e.feed}${e.episode}`}>
              {i > 0 && '; '}
              <EpisodeMark e={e} />
              {e.series && ` ${e.series}`} ({FEED_NAMES[e.feed]})
            </span>
          ))}
        </p>
      )}

      {error && <ErrorBox error={error} />}
      {notFound && (
        <p>
          We have no film with the ID <code>{titleId}</code>. The <Link to="/blankcheck">Blank Check list</Link> has a
          game for each film we could match.
        </p>
      )}

      {!notFound && !error && (
        <div className="box controls mb-3 p-2">
          <p className="m-0">
            <span className="font-bold">Titles:</span> {choice(false, 'Show')}
            <span aria-hidden="true"> | </span>
            {choice(true, 'Hide (play along)')}
          </p>
          <form onSubmit={go} className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2">
            <span>
              <label htmlFor={dateId} className="mr-1 font-bold">
                Weekend:
              </label>
              <input
                id={dateId}
                key={weekend ?? onDate ?? ''}
                type="date"
                name="date"
                defaultValue={weekend ?? onDate ?? str(f?.release_date) ?? ''}
                min={FIRST_DAY}
                max={today()}
                required
              />{' '}
              <button type="submit" className="btn-bevel">
                [ Go ]
              </button>
            </span>
            {weekend && (
              <span className="steps">
                {prev ? <Link to={at(prev)}>‹ Weekend before</Link> : <span className="text-muted">‹ Weekend before</span>}
                <span aria-hidden="true"> | </span>
                {next ? <Link to={at(next)}>Weekend after ›</Link> : <span className="text-muted">Weekend after ›</span>}
                {opening && !isOpening && (
                  <>
                    <span aria-hidden="true"> | </span>
                    <Link to={at(null)}>Its opening weekend</Link>
                  </>
                )}
              </span>
            )}
          </form>
        </div>
      )}

      {!ready && !error && !notFound && <LoadingBox what="the game" minHeight={600} />}

      {ready && rows.length === 0 && (
        <p>
          {f && (num(f.year) ?? Infinity) < 1982
            ? `${String(f.title)} opened before our weekend charts start in January 1982, so it has no opening weekend game. `
            : f
              ? `${String(f.title)} has no opening weekend in our charts. `
              : `There are no charts before the weekend of ${longDay('1982-01-03')}. `}
          Pick a weekend above to play that one.
        </p>
      )}

      {ready && rows.length > 0 && weekend && (
        <>
          <h2 className="sub-bar">
            Weekend ending {longDay(weekend)}
            {isOpening && ', its opening weekend'}
            {gameQ.stale && <span className="font-normal"> (updating…)</span>}
          </h2>
          {top.map((r) => (
            <Place key={`${weekend}|${String(r.release_id)}|${play}`} r={r} play={play} lastWeek={lastWeek} />
          ))}
          {below.length > 0 && (
            <>
              <h2 className="sub-bar">And where it placed</h2>
              {below.map((r) => (
                <Place key={`${weekend}|${String(r.release_id)}|${play}`} r={r} play={play} lastWeek={lastWeek} />
              ))}
            </>
          )}
          <p className="text-small">
            The numbers are the weekend chart&rsquo;s (<Link to={`/weekend?date=${weekend}`}>see all of it</Link>).
            Genres are Box Office Mojo&rsquo;s where the chart has them, else TMDB&rsquo;s. Directors and cast come
            from Wikidata, billed as on Wikipedia. Studios, taglines and stories come from TMDB. This website uses
            TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.
          </p>
        </>
      )}
    </>
  )
}
