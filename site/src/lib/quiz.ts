// The all-time quiz (/quiz): name the top films of all time as they stood on a date. The answers
// are the leaderboard's (quizAnswers in queries/index.ts runs leaderboard.sql); this file keeps
// the game's rules, so they can be tested apart from the page.
import type { Row } from '../db/rows'
import type { Day, Measure } from '../queries'
import { addDays, sundayOnOrBefore } from './dates'
import { ordinal } from './format'

/** How many places a quiz asks for (?n=). */
export const QUIZ_SIZES = [5, 10] as const
export type QuizSize = (typeof QUIZ_SIZES)[number]
export const DEFAULT_SIZE: QuizSize = 5

export function parseSize(s: string | null): QuizSize {
  const n = Number(s)
  return (QUIZ_SIZES as readonly number[]).includes(n) ? (n as QuizSize) : DEFAULT_SIZE
}

/** Wrong guesses allowed: one for each place. */
export function allowedMisses(size: number): number {
  return size
}

/** The quiz's URL. The date is always in it, so a game can be shared. */
export function quizHref(o: { date: Day; measure?: Measure; size?: number }): string {
  const p = new URLSearchParams({ date: o.date })
  if (o.measure && o.measure !== 'nominal') p.set('m', o.measure)
  if (o.size && o.size !== DEFAULT_SIZE) p.set('n', String(o.size))
  return `/quiz?${p.toString()}`
}

function dayNumber(day: Day): number {
  return Date.parse(`${day}T00:00:00Z`) / 86_400_000
}

/**
 * A Sunday (charts end on Sundays) picked at random from the first on or after `first` to the
 * last on or before `last`. `rand` gives a number in [0, 1), as Math.random does.
 */
export function randomSunday(first: Day, last: Day, rand: () => number = Math.random): Day {
  const start = sundayOnOrBefore(addDays(first, 6))
  const end = sundayOnOrBefore(last)
  if (end < start) return last
  const weeks = Math.round((dayNumber(end) - dayNumber(start)) / 7)
  return addDays(start, 7 * Math.min(weeks, Math.floor(rand() * (weeks + 1))))
}

/**
 * The films to name: the leaderboard's rows ranked within the top `size`. Films tied for a place
 * share its rank (RANK()), so a tie at the last place can make more than `size`, and a date with
 * few totals fewer.
 */
export function answersOf(rows: readonly Row[], size: number): Row[] {
  return rows.filter((r) => typeof r.rank === 'number' && r.rank <= size)
}

/** A film the player named, as the search box found it. */
export interface Guess {
  id: string
  title: string
  year: number | null
}

/** What a player has done in one game (one date, measure and size). */
export interface Played {
  guesses: Guess[]
  gaveUp: boolean
  hideYears: boolean
}

export const NEW_GAME: Played = { guesses: [], gaveUp: false, hideYears: false }

/** Where a game stands. */
export interface Standing {
  /** The answers named so far, by title_id. */
  found: Set<string>
  /** Guesses that aren't answers, in the order made. */
  misses: Guess[]
  /** Wrong guesses left. */
  left: number
  /** Every answer named. */
  complete: boolean
  /** Nothing more to guess: every answer named, the wrong guesses used up, or given up. */
  over: boolean
}

export function standing(answerIds: readonly string[], played: Played, allowed: number): Standing {
  const answers = new Set(answerIds)
  const found = new Set(played.guesses.filter((g) => answers.has(g.id)).map((g) => g.id))
  const misses = played.guesses.filter((g) => !answers.has(g.id))
  const left = Math.max(0, allowed - misses.length)
  const complete = found.size === answers.size
  return { found, misses, left, complete, over: complete || left === 0 || played.gaveUp }
}

function wrongGuesses(n: number): string {
  return n === 0 ? 'no wrong guesses' : `${n} wrong guess${n === 1 ? '' : 'es'}`
}

/** "Found 2 of 5. 3 wrong guesses left." while playing. */
export function progressLine(s: Standing, total: number): string {
  return `Found ${s.found.size} of ${total}. ${s.left} wrong guess${s.left === 1 ? '' : 'es'} left.`
}

/** "You named 3 of 5 with 4 wrong guesses." at the end. */
export function scoreLine(s: Standing, total: number, gaveUp: boolean): string {
  if (s.complete) return `You named all ${total} with ${wrongGuesses(s.misses.length)}.`
  return `You named ${s.found.size} of ${total}${gaveUp ? ' and gave up' : ` with ${wrongGuesses(s.misses.length)}`}.`
}

/**
 * Where a wrong guess stood on the quiz's date: its all-time rank (leaderboard.sql), else why it
 * has none.
 */
export function missNote(rank: number | null, year: number | null, date: Day): string {
  if (rank !== null) return `was ${ordinal(rank)} on that date`
  if (year !== null && year > Number(date.slice(0, 4))) return "wasn't out yet"
  return 'had no total here by then'
}

/** The game with a guess added; unchanged if that film was guessed already. */
export function withGuess(played: Played, guess: Guess): Played {
  if (played.guesses.some((g) => g.id === guess.id)) return played
  return { ...played, guesses: [...played.guesses, guess] }
}

// A game is kept in the tab's session storage, so leaving to look at a film and coming back
// doesn't lose it. Nothing is stored past the tab.

const STORE_PREFIX = 'boxofficebozo:quiz:'

export function storageKey(date: Day, measure: Measure, size: number): string {
  return `${STORE_PREFIX}${date}|${measure}|${size}`
}

function isGuess(v: unknown): v is Guess {
  if (typeof v !== 'object' || v === null) return false
  const g = v as Record<string, unknown>
  return typeof g.id === 'string' && typeof g.title === 'string' && (g.year === null || typeof g.year === 'number')
}

export function loadPlayed(key: string): Played {
  try {
    const v = JSON.parse(sessionStorage.getItem(key) ?? 'null') as Record<string, unknown> | null
    if (!v || !Array.isArray(v.guesses)) return NEW_GAME
    return { guesses: v.guesses.filter(isGuess), gaveUp: v.gaveUp === true, hideYears: v.hideYears === true }
  } catch {
    return NEW_GAME
  }
}

export function savePlayed(key: string, played: Played): void {
  try {
    if (played.guesses.length === 0 && !played.gaveUp && !played.hideYears) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, JSON.stringify(played))
  } catch {
    // storage full or blocked: the game still works, it just isn't kept
  }
}
