import { beforeEach, describe, expect, it } from 'vitest'
import {
  allowedMisses,
  answersOf,
  loadPlayed,
  missNote,
  NEW_GAME,
  parseSize,
  progressLine,
  quizHref,
  randomSunday,
  savePlayed,
  scoreLine,
  standing,
  storageKey,
  withGuess,
  type Guess,
  type Played,
} from './quiz'

const g = (id: string, year: number | null = 1990): Guess => ({ id, title: `Film ${id}`, year })
const played = (ids: string[], gaveUp = false): Played => ({ guesses: ids.map((id) => g(id)), gaveUp, hideYears: false })

describe('the quiz URL', () => {
  it('reads the size, top 5 unless top 10 is asked for', () => {
    expect(parseSize('10')).toBe(10)
    expect(parseSize('5')).toBe(5)
    expect(parseSize(null)).toBe(5)
    expect(parseSize('7')).toBe(5)
  })

  it('always holds the date, and the measure and size when they are not the defaults', () => {
    expect(quizHref({ date: '1993-07-04' })).toBe('/quiz?date=1993-07-04')
    expect(quizHref({ date: '1993-07-04', measure: 'nominal', size: 5 })).toBe('/quiz?date=1993-07-04')
    expect(quizHref({ date: '1993-07-04', measure: 'admissions', size: 10 })).toBe('/quiz?date=1993-07-04&m=admissions&n=10')
  })
})

describe('randomSunday', () => {
  it('picks a Sunday from the first on or after the start to the last on or before the end', () => {
    // 1982-01-01 is a Friday: the first Sunday is the 3rd. 1993-07-07 is a Wednesday.
    expect(randomSunday('1982-01-01', '1993-07-07', () => 0)).toBe('1982-01-03')
    expect(randomSunday('1982-01-01', '1993-07-07', () => 0.999999)).toBe('1993-07-04')
    expect(randomSunday('1993-07-04', '1993-07-04', () => 0.5)).toBe('1993-07-04')
    for (const r of [0.1, 0.37, 0.5, 0.81]) {
      const day = randomSunday('1982-01-01', '2026-11-29', () => r)
      expect(new Date(`${day}T00:00:00Z`).getUTCDay()).toBe(0)
      expect(day >= '1982-01-03' && day <= '2026-11-29').toBe(true)
    }
  })

  it('gives the end when the range holds no Sunday', () => {
    expect(randomSunday('1993-07-05', '1993-07-07', () => 0.5)).toBe('1993-07-07')
  })
})

describe('answersOf', () => {
  it('keeps the rows ranked within the size, so a tie for the last place counts every film in it', () => {
    const rows = [
      { title_id: 'a', rank: 1 },
      { title_id: 'b', rank: 2 },
      { title_id: 'c', rank: 2 },
      { title_id: 'd', rank: 4 },
    ]
    expect(answersOf(rows, 2).map((r) => r.title_id)).toEqual(['a', 'b', 'c'])
    expect(answersOf(rows, 5).map((r) => r.title_id)).toEqual(['a', 'b', 'c', 'd'])
  })
})

describe('standing', () => {
  const answers = ['a', 'b', 'c']

  it('counts the answers found and the wrong guesses left', () => {
    const s = standing(answers, played(['a', 'x', 'c', 'y']), allowedMisses(5))
    expect([...s.found]).toEqual(['a', 'c'])
    expect(s.misses.map((m) => m.id)).toEqual(['x', 'y'])
    expect(s.left).toBe(3)
    expect([s.complete, s.over]).toEqual([false, false])
    expect(progressLine(s, 3)).toBe('Found 2 of 3. 3 wrong guesses left.')
  })

  it('is over once every answer is found, the wrong guesses run out, or the player gives up', () => {
    const won = standing(answers, played(['c', 'b', 'a']), 5)
    expect([won.complete, won.over]).toEqual([true, true])
    expect(scoreLine(won, 3, false)).toBe('You named all 3 with no wrong guesses.')

    const lost = standing(answers, played(['a', 'v', 'w', 'x', 'y', 'z']), 5)
    expect([lost.complete, lost.over, lost.left]).toEqual([false, true, 0])
    expect(scoreLine(lost, 3, false)).toBe('You named 1 of 3 with 5 wrong guesses.')

    const quit = standing(answers, played(['b', 'x'], true), 5)
    expect(quit.over).toBe(true)
    expect(scoreLine(quit, 3, true)).toBe('You named 1 of 3 and gave up.')

    const one = standing(answers, played(['a', 'b', 'x', 'c']), 5)
    expect(scoreLine(one, 3, false)).toBe('You named all 3 with 1 wrong guess.')
    expect(progressLine(standing(answers, played(['v', 'w', 'x', 'y']), 5), 3)).toBe('Found 0 of 3. 1 wrong guess left.')
  })

  it('takes each film once', () => {
    const p = withGuess(withGuess(NEW_GAME, g('a')), g('x'))
    expect(withGuess(p, g('a'))).toBe(p)
    expect(withGuess(p, g('x'))).toBe(p)
    expect(withGuess(p, g('b')).guesses.map((x) => x.id)).toEqual(['a', 'x', 'b'])
  })
})

describe('missNote', () => {
  it("says where a wrong guess stood, or that it wasn't out yet", () => {
    expect(missNote(11, 1993, '1993-07-04')).toBe('was 11th on that date')
    expect(missNote(null, 1997, '1993-07-04')).toBe("wasn't out yet")
    expect(missNote(null, 1993, '1993-07-04')).toBe('had no total here by then')
    expect(missNote(null, null, '1993-07-04')).toBe('had no total here by then')
  })
})

describe('the game in session storage', () => {
  beforeEach(() => sessionStorage.clear())

  it('keeps a game per date, measure and size, and forgets an empty one', () => {
    const key = storageKey('1993-07-04', 'nominal', 5)
    expect(key).not.toBe(storageKey('1993-07-04', 'cpi', 5))
    expect(loadPlayed(key)).toEqual(NEW_GAME)
    const p: Played = { guesses: [g('a'), g('b', null)], gaveUp: true, hideYears: true }
    savePlayed(key, p)
    expect(loadPlayed(key)).toEqual(p)
    savePlayed(key, NEW_GAME)
    expect(sessionStorage.getItem(key)).toBeNull()
  })

  it('starts afresh from anything it cannot read', () => {
    const key = storageKey('1993-07-04', 'nominal', 5)
    sessionStorage.setItem(key, '{not json')
    expect(loadPlayed(key)).toEqual(NEW_GAME)
    sessionStorage.setItem(key, JSON.stringify({ guesses: [g('a'), { id: 3 }, null], gaveUp: 'yes' }))
    expect(loadPlayed(key)).toEqual({ guesses: [g('a')], gaveUp: false, hideYears: false })
  })
})
