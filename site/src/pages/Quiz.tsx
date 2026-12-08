import { Fragment, useEffect, useId, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { FilmLink, hasBaseline, num } from '../components/Cells'
import ErrorBox from '../components/ErrorBox'
import { BaselineMark, FlagLegend } from '../components/Flags'
import LoadingBox from '../components/LoadingBox'
import PageHead from '../components/PageHead'
import SearchBox from '../components/SearchBox'
import TableBox from '../components/TableBox'
import { ControlsSlot } from '../components/ViewControls'
import type { Row } from '../db/rows'
import { useQuery } from '../db/useQuery'
import { clampDay, FIRST_DAY, parseDay } from '../lib/dates'
import { longDay, MEASURE_LONG, MEASURE_NAMES, measureValue, ordinal, shortDay } from '../lib/format'
import {
  allowedMisses,
  answersOf,
  DEFAULT_SIZE,
  loadPlayed,
  missNote,
  NEW_GAME,
  parseSize,
  quizHref,
  progressLine,
  QUIZ_SIZES,
  randomSunday,
  savePlayed,
  scoreLine,
  standing,
  storageKey,
  withGuess,
  type Guess,
  type Played,
  type QuizSize,
} from '../lib/quiz'
import { useCpiDollars, useLatestDate, useView, type CpiDollars } from '../lib/view'
import { MEASURES, quizAnswers, quizGuessRank, type Day, type Measure } from '../queries'

const SIZE_WORDS: Record<QuizSize, string> = { 5: 'five', 10: 'ten' }
const GUESS_WORDS = { button: '[ Guess ]', help: 'Arrow keys pick a match and Enter guesses it.' }

/** The date, a random one, the measure and how many places. */
function QuizControls({ asOf, latest, size }: { asOf: Day; latest: Day; size: QuizSize }) {
  const { link, measure } = useView()
  const navigate = useNavigate()
  const dateId = useId()

  function go(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const day = parseDay(String(new FormData(e.currentTarget).get('date') ?? ''))
    if (day) navigate(quizHref({ date: clampDay(day, FIRST_DAY, latest), measure, size }))
  }

  return (
    <div className="box controls mb-3 p-2">
      <form onSubmit={go} className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span>
          <label htmlFor={dateId} className="mr-1 font-bold">
            Date:
          </label>
          <input id={dateId} key={asOf} type="date" name="date" defaultValue={asOf} min={FIRST_DAY} max={latest} required />{' '}
          <button type="submit" className="btn-bevel">
            [ Go ]
          </button>
        </span>
        <button type="button" className="btn-bevel" onClick={() => navigate(quizHref({ date: randomSunday(FIRST_DAY, latest), measure, size }))}>
          [ Random date ]
        </button>
      </form>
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
      <nav aria-label="How many" className="mt-1">
        <span className="font-bold">How many:</span>{' '}
        {QUIZ_SIZES.map((n, i) => (
          <Fragment key={n}>
            {i > 0 && <span aria-hidden="true"> | </span>}
            {n === size ? (
              <b aria-current="true" className="current-choice">
                Top {n}
              </b>
            ) : (
              <Link to={link({ n: n === DEFAULT_SIZE ? null : n })}>Top {n}</Link>
            )}
          </Fragment>
        ))}
      </nav>
    </div>
  )
}

/** A place not named yet. */
function Unknown() {
  return (
    <>
      <span aria-hidden="true">?</span>
      <span className="sr-only">not named yet</span>
    </>
  )
}

/** A wrong guess and where it stood on the date (leaderboard.sql for that one film). */
function Miss({ guess, asOf, measure }: { guess: Guess; asOf: Day; measure: Measure }) {
  const q = useQuery(quizGuessRank({ asOf, measure, titleId: guess.id }))
  const note = q.rows ? missNote(num(q.rows[0]?.all_time_rank), guess.year, asOf) : q.error ? null : '…'
  return (
    <li>
      <FilmLink id={guess.id} title={guess.title} marks={false} />
      {guess.year !== null && ` (${guess.year})`}
      {note && ` ${note}`}
    </li>
  )
}

/** One game: a date, a measure and a size. Remounted (by key) when any of them changes. */
function Game({
  asOf,
  measure,
  size,
  answers,
  cpi,
  latest,
}: {
  asOf: Day
  measure: Measure
  size: QuizSize
  answers: Row[]
  cpi: CpiDollars
  latest: Day
}) {
  const key = storageKey(asOf, measure, size)
  const [played, setPlayed] = useState<Played>(() => loadPlayed(key))
  const [said, setSaid] = useState('')
  const [nextDate] = useState(() => randomSunday(FIRST_DAY, latest))
  useEffect(() => savePlayed(key, played), [key, played])

  const total = answers.length
  const s = standing(
    answers.map((r) => String(r.title_id)),
    played,
    allowedMisses(size),
  )
  const shown = answers.filter((r) => s.over || s.found.has(String(r.title_id)))
  const valueHead = measure === 'nominal' ? 'Total gross' : measure === 'cpi' ? `CPI-adj. (${cpi.label})` : 'Est. tickets'
  const board = `/leaderboard?date=${asOf}${measure === 'nominal' ? '' : `&m=${measure}`}`

  function guess(hit: Row) {
    const g: Guess = { id: String(hit.id), title: String(hit.name), year: num(hit.year) }
    if (played.guesses.some((x) => x.id === g.id)) {
      setSaid(`You already named ${g.title}.`)
      return
    }
    const row = answers.find((r) => r.title_id === g.id)
    const rank = num(row?.rank)
    setPlayed((p) => withGuess(p, g))
    setSaid(rank !== null ? `${g.title} was ${ordinal(rank)}.` : `${g.title} isn't in the top ${size}.`)
  }

  return (
    <>
      <h2 className="sub-bar">
        Top {size} {measure === 'admissions' ? 'films by tickets sold' : 'grossing films'} as of {longDay(asOf)}
      </h2>
      {total !== size && (
        <p>
          {total < size
            ? `Only ${total === 1 ? 'one film has' : `${total} films have`} a total on this date.`
            : `Films tie for a place, so there are ${total} to name.`}
        </p>
      )}
      <TableBox label="The answers">
        <table className="grid-table w-full">
          <caption className="sr-only">
            The all-time top {size} as of {longDay(asOf)}, by {MEASURE_LONG[measure]}
          </caption>
          <thead>
            <tr>
              <th scope="col" className="num">
                Rank
              </th>
              <th scope="col" className="w-1/2">
                Title
              </th>
              <th scope="col" className="num">
                Year
              </th>
              <th scope="col" className="num">
                {valueHead}
              </th>
              {s.over && <th scope="col">You</th>}
            </tr>
          </thead>
          <tbody>
            {answers.map((r) => {
              const id = String(r.title_id)
              const got = s.found.has(id)
              return (
                <tr key={id} className={s.over && got ? 'hl' : undefined}>
                  <th scope="row" className="num">
                    {num(r.rank)}
                  </th>
                  {s.over || got ? (
                    <>
                      <td>
                        <FilmLink id={r.title_id} title={r.title} />
                        <BaselineMark baseline={r.baseline} rental={r.baseline_is_rental} />
                      </td>
                      <td className="num">{num(r.year)}</td>
                      <td className="num">{measureValue(measure, num(r.value), cpi.factor)}</td>
                    </>
                  ) : (
                    <>
                      <td className="text-muted">
                        <Unknown />
                      </td>
                      <td className="num text-muted">{played.hideYears ? <Unknown /> : num(r.year)}</td>
                      <td className="num text-muted">
                        <Unknown />
                      </td>
                    </>
                  )}
                  {s.over && <td>{got ? 'Got it' : 'Missed'}</td>}
                </tr>
              )
            })}
          </tbody>
        </table>
      </TableBox>

      {s.over ? (
        <p role="status">
          <b>{scoreLine(s, total, played.gaveUp)}</b>
        </p>
      ) : (
        <>
          <p className="mb-2">
            <b>{progressLine(s, total)}</b>
          </p>
          <div className="box mb-3 p-2">
            <SearchBox label="Your guess" onPick={guess} pickWords={GUESS_WORDS} carefulPick />
            <p role="status" className="mb-0 mt-1">
              {said}
            </p>
          </div>
        </>
      )}

      {s.misses.length > 0 && (
        <>
          <p className="mb-1 font-bold">Not in the top {size}:</p>
          <ul className="dot-list mb-3">
            {s.misses.map((g) => (
              <Miss key={g.id} guess={g} asOf={asOf} measure={measure} />
            ))}
          </ul>
        </>
      )}

      {s.over ? (
        <p>
          <Link to={board}>The whole leaderboard for {longDay(asOf)} &raquo;</Link>
          <br />
          <Link to={quizHref({ date: nextDate, measure, size })}>Another date &raquo;</Link>
          <br />
          <button
            type="button"
            className="link-button"
            onClick={() => {
              setPlayed({ ...NEW_GAME, hideYears: played.hideYears })
              setSaid('')
            }}
          >
            Play this date again
          </button>
        </p>
      ) : (
        <p>
          <button type="button" className="link-button" onClick={() => setPlayed((p) => ({ ...p, hideYears: !p.hideYears }))}>
            {played.hideYears ? 'Show the years' : 'Hide the years'}
          </button>
          <span aria-hidden="true"> | </span>
          <button type="button" className="link-button" onClick={() => setPlayed((p) => ({ ...p, gaveUp: true }))}>
            Give up and show the answers
          </button>
        </p>
      )}

      <FlagLegend baseline={hasBaseline(shown, false)} rental={hasBaseline(shown, true)} />
      <p className="text-small">
        The answers are the all-time leaderboard for {shortDay(asOf)}, ranked by {MEASURE_LONG[measure]}. Our charts
        start in 1982, so a film released earlier counts only from then unless we have a sourced total from before
        (marked).
      </p>
    </>
  )
}

export default function Quiz() {
  const { params, date, measure } = useView()
  const navigate = useNavigate()
  const { latest, error: latestError } = useLatestDate()
  const size = parseSize(params.get('n'))
  const asOf = date && latest ? clampDay(date, FIRST_DAY, latest) : null
  const cpi = useCpiDollars('today', asOf ?? undefined, measure === 'cpi')
  const q = useQuery(asOf ? quizAnswers({ asOf, measure, size }) : null)
  const error = q.error ?? latestError
  const ready = asOf !== null && q.rows !== undefined && !q.stale

  // With no date, pick one at random and put it in the URL, so the game can be shared. A date
  // outside the charts is moved inside them.
  useEffect(() => {
    if (!latest) return
    if (!date) navigate(quizHref({ date: randomSunday(FIRST_DAY, latest), measure, size }), { replace: true })
    else if (asOf && asOf !== date) navigate(quizHref({ date: asOf, measure, size }), { replace: true })
    // navigate is new on each render; only the URL's date, the measure, the size and the data's range matter
  }, [date, asOf, latest, measure, size])

  return (
    <>
      <PageHead
        section="All-Time Quiz"
        crumbs={[{ label: 'Quiz' }]}
        title={`Name the all-time top ${size}`}
        docTitle={asOf ? `All-time quiz: ${shortDay(asOf)}` : 'All-time quiz'}
      >
        <p>
          Name the {SIZE_WORDS[size]} biggest films of all time as they stood on a date. The answers are the{' '}
          <Link to="/leaderboard">all-time leaderboard</Link> for that day.
        </p>
      </PageHead>

      {asOf && latest ? <QuizControls asOf={asOf} latest={latest} size={size} /> : !error && <ControlsSlot height={110} />}

      {error && <ErrorBox error={error} />}
      {!ready && !error && <LoadingBox what="the quiz" minHeight={400} />}

      {ready && latest && q.rows!.length === 0 && <p>No films have a total on this date. Our charts start in 1982.</p>}
      {ready && latest && q.rows!.length > 0 && (
        <Game
          key={storageKey(asOf, measure, size)}
          asOf={asOf}
          measure={measure}
          size={size}
          answers={answersOf(q.rows!, size)}
          cpi={cpi}
          latest={latest}
        />
      )}
    </>
  )
}
