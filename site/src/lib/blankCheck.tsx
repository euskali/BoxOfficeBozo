import { createContext, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useQuery } from '../db/useQuery'
import { blankCheckMarks } from '../queries'

/**
 * Blank Check mode: films the podcast covered (the Blank Check wiki's list, blank_check.parquet)
 * get a mark wherever they're listed, with their episode and feed. The mode is remembered in the
 * browser; a link with ?bc=1 turns it on (and ?bc=0 off), so it can be shared.
 */

export type Feed = 'main' | 'patreon' | 'other'

export interface Episode {
  episode: string
  episodeNo: number | null
  feed: Feed
  series: string | null
  page: string | null
}

const KEY = 'bozo.blankcheck'
export const WIKI = 'https://blank-check.fandom.com/wiki/'
export const FEED_NAMES: Record<Feed, string> = {
  main: 'main feed',
  patreon: 'Patreon',
  other: 'bonus feed',
}

function stored(): boolean {
  try {
    return window.localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

let mode = typeof window === 'undefined' ? false : stored()
const listeners = new Set<() => void>()

export function setBlankCheckMode(on: boolean): void {
  mode = on
  try {
    if (on) window.localStorage.setItem(KEY, '1')
    else window.localStorage.removeItem(KEY)
  } catch {
    // private mode: it lasts until the tab closes
  }
  for (const l of listeners) l()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) {
      mode = stored()
      listener()
    }
  }
  window.addEventListener('storage', onStorage)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', onStorage)
  }
}

export function useBlankCheckMode(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => mode,
    () => false,
  )
}

/** The wiki page of an episode. */
export function wikiUrl(page: string): string {
  return WIKI + encodeURIComponent(page.replace(/ /g, '_')).replace(/%2F/g, '/').replace(/%3A/g, ':')
}

/** "Ep. 130" on the main feed, "SF072" on Patreon (the wiki's own numbering). */
export function episodeLabel(e: Pick<Episode, 'episode' | 'feed'>): string {
  return e.feed === 'main' ? `Ep. ${e.episode.replace(/^0+(?=\d)/, '')}` : e.episode
}

const str = (v: unknown): string | null => (typeof v === 'string' ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' ? v : null)

const MarksContext = createContext<Map<string, Episode[]> | null>(null)

/** Loads the marks while the mode is on, and turns the mode on or off from ?bc=. */
export function BlankCheckProvider({ children }: { children: ReactNode }) {
  const on = useBlankCheckMode()
  const [params] = useSearchParams()
  const asked = params.get('bc')
  useEffect(() => {
    if (asked === '1' || asked === '0') setBlankCheckMode(asked === '1')
  }, [asked])
  const q = useQuery(on ? blankCheckMarks() : null)
  const marks = useMemo(() => {
    if (!on || !q.rows) return null
    const out = new Map<string, Episode[]>()
    for (const r of q.rows) {
      const id = str(r.title_id)
      if (!id) continue
      const feed = (str(r.feed) ?? 'other') as Feed
      const list = out.get(id) ?? []
      list.push({ episode: str(r.episode) ?? '', episodeNo: num(r.episode_no), feed, series: str(r.series), page: str(r.page) })
      out.set(id, list)
    }
    return out
  }, [on, q.rows])
  return <MarksContext.Provider value={marks}>{children}</MarksContext.Provider>
}

/** A film's Blank Check episodes, when the mode is on and it was covered; else null. */
export function useEpisodes(titleId: unknown): Episode[] | null {
  const marks = useContext(MarksContext)
  if (!marks || typeof titleId !== 'string') return null
  return marks.get(titleId) ?? null
}
