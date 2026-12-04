import { describe, expect, it } from 'vitest'
import { afterFirstSentence, BLANK, blankTitle, firstSentence } from './sentence'

describe('firstSentence', () => {
  it('stops at the first full stop before a capital', () => {
    expect(firstSentence('A clerk finds a map. Then things get worse.')).toBe('A clerk finds a map.')
    expect(firstSentence('  One sentence only  ')).toBe('One sentence only')
    expect(firstSentence('Who is it? Nobody knows.')).toBe('Who is it?')
  })

  it('reads past titles, initials and abbreviations', () => {
    expect(firstSentence('Dr. Vale and Mr. Pike chase J. R. Doe across the U.S. border. It goes badly.')).toBe(
      'Dr. Vale and Mr. Pike chase J. R. Doe across the U.S. border.',
    )
  })

  it('keeps a closing quote with its sentence', () => {
    expect(firstSentence('She says "Run." He runs.')).toBe('She says "Run."')
  })

  it('leaves the rest for afterFirstSentence', () => {
    expect(afterFirstSentence('A clerk finds a map. Then things get worse. Much worse.')).toBe('Then things get worse. Much worse.')
    expect(afterFirstSentence('Just this.')).toBe('')
  })
})

describe('blankTitle', () => {
  it('blanks the title wherever it appears, in any case', () => {
    expect(blankTitle('Night Train leaves at nine; night train arrives at ten.', 'Night Train')).toBe(
      `${BLANK} leaves at nine; ${BLANK} arrives at ten.`,
    )
  })

  it('blanks the part before a colon and the title without its article', () => {
    expect(blankTitle('The Lantern Men return in Lantern Men: Part Two.', 'The Lantern Men: Part Two')).toBe(
      `${BLANK} return in ${BLANK}.`,
    )
  })

  it('leaves short words and other words alone', () => {
    expect(blankTitle('It is up to them.', 'Up')).toBe(`It is ${BLANK} to them.`)
    expect(blankTitle('Upstairs, it waits.', 'Up')).toBe('Upstairs, it waits.')
    expect(blankTitle('A man and a plan.', 'A Man')).toBe(`${BLANK} and a plan.`)
  })
})
