/** Words that end in a full stop without ending a sentence ("Dr. Grant", "U.S. Marshals"). */
const ABBREVIATIONS = new Set([
  'mr', 'mrs', 'ms', 'dr', 'st', 'jr', 'sr', 'vs', 'lt', 'col', 'gen', 'sgt', 'capt', 'cpt', 'prof', 'rev', 'no',
  'mt', 'ft', 'det', 'insp', 'u.s', 'u.k', 'l.a', 'd.c', 'n.y', 'a.k.a', 'e.g', 'i.e', 'etc', 'inc', 'co', 'bros',
])

/**
 * The first sentence of a plot summary: up to the first ".", "!" or "?" (with any closing quote)
 * that's followed by a space and a capital or a quote, past abbreviations and initials. The whole
 * text when it has one sentence.
 */
export function firstSentence(text: string): string {
  const t = text.trim()
  const end = /[.!?]["'”’)]*(?=\s+["'“‘(]?[A-Z0-9])/g
  for (let m = end.exec(t); m; m = end.exec(t)) {
    const before = t.slice(0, m.index)
    const word = (/(\S+)$/.exec(before)?.[1] ?? '').replace(/^["'“‘(]+/, '').toLowerCase()
    if (t[m.index] === '.' && (ABBREVIATIONS.has(word) || /^[a-z]$/.test(word))) continue
    return t.slice(0, m.index + m[0].length)
  }
  return t
}

/** The rest of the text after its first sentence ('' when there's none). */
export function afterFirstSentence(text: string): string {
  const first = firstSentence(text)
  return text.trim().slice(first.length).trim()
}

function escape(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export const BLANK = '_____'

/**
 * `text` with a film's title blanked out, for playing along: the whole title, and the part before
 * a colon ("Star Trek" of "Star Trek: Generations") or after a leading article, when it's long
 * enough to give the film away.
 */
export function blankTitle(text: string, title: string): string {
  const names = new Set<string>([title.trim()])
  const colon = (title.split(':')[0] ?? '').trim()
  if (colon.length >= 4) names.add(colon)
  for (const n of [...names]) {
    const bare = n.replace(/^(the|a|an) /i, '')
    if (bare.length >= 4) names.add(bare)
  }
  let out = text
  for (const n of [...names].sort((a, b) => b.length - a.length)) {
    out = out.replace(new RegExp(`(?<![\\w])${escape(n)}(?![\\w])`, 'gi'), BLANK)
  }
  return out
}
