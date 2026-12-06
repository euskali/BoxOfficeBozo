import { Link } from 'react-router'
import { episodeLabel, FEED_NAMES, useEpisodes, useHasGame, wikiUrl, type Episode } from '../lib/blankCheck'

/** One episode's mark: a pill linking to its page on the Blank Check wiki. */
export function EpisodeMark({ e }: { e: Episode }) {
  const what = `Blank Check ${episodeLabel(e)}${e.series ? `, ${e.series}` : ''} (${FEED_NAMES[e.feed]})`
  const text = e.feed === 'main' ? `BC ${e.episode.replace(/^0+(?=\d)/, '')}` : e.episode
  const cls = `bc-mark bc-${e.feed}`
  return e.page ? (
    <a className={cls} href={wikiUrl(e.page)} title={what} aria-label={what}>
      {text}
    </a>
  ) : (
    <span className={cls} title={what} aria-label={what}>
      {text}
    </span>
  )
}

/** A button to a film's Box Office Game. */
export function GameButton({ titleId, title }: { titleId: string; title: unknown }) {
  return (
    <Link className="bc-game" to={`/game/${encodeURIComponent(titleId)}`} aria-label={`Box Office Game for ${String(title ?? titleId)}`}>
      Game
    </Link>
  )
}

/**
 * In Blank Check mode, the marks of a film the podcast covered: one per episode, then a button
 * to its Box Office Game if it has one.
 */
export default function BcMark({ titleId, title }: { titleId: unknown; title?: unknown }) {
  const episodes = useEpisodes(titleId)
  const hasGame = useHasGame(titleId)
  if (!episodes) return null
  return (
    <span className="bc-marks">
      {episodes.map((e) => (
        <EpisodeMark key={`${e.feed}${e.episode}`} e={e} />
      ))}
      {hasGame && <GameButton titleId={String(titleId)} title={title} />}
    </span>
  )
}
