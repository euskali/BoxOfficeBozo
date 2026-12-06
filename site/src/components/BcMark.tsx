import { episodeLabel, FEED_NAMES, useEpisodes, wikiUrl, type Episode } from '../lib/blankCheck'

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

/** In Blank Check mode, the marks of a film the podcast covered: one per episode. */
export default function BcMark({ titleId }: { titleId: unknown }) {
  const episodes = useEpisodes(titleId)
  if (!episodes) return null
  return (
    <span className="bc-marks">
      {episodes.map((e) => (
        <EpisodeMark key={`${e.feed}${e.episode}`} e={e} />
      ))}
    </span>
  )
}
