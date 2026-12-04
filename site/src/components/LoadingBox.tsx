import { useSyncExternalStore } from 'react'
import { getProgress, subscribeProgress } from '../db/store'
import { textBar } from '../lib/textBar'

function mb(bytes: number): string {
  return (bytes / 1_000_000).toFixed(1)
}

/**
 * The 90s "Loading... please wait" box: a text progress bar in Courier, like an FTP or DOS
 * download, over everything the site is still downloading. Flat, with no shadow, so it looks
 * like a page that isn't ready yet. `minHeight` reserves the space the result will take, so
 * nothing jumps.
 */
export default function LoadingBox({ what, minHeight }: { what: string; minHeight?: number }) {
  const p = useSyncExternalStore(subscribeProgress, getProgress, getProgress)
  const pct = p.busy && p.total > 0 ? Math.min(100, Math.floor((p.done / p.total) * 100)) : 100
  // The MB line while tables are still arriving; once they're in, what's left is the engine.
  let detail = 'Working out the rankings...'
  if (p.busy) detail = p.tableDone < p.tableBytes ? `${mb(p.tableDone)} of ${mb(p.tableBytes)} MB` : 'Starting the database...'
  return (
    <div className="box loading mb-3" style={minHeight ? { minHeight } : undefined}>
      <div className="bar text-body">Loading... please wait</div>
      <div className="loading-text p-2">
        <p role="status" className="m-0">
          Loading {what}...
        </p>
        <p
          className="m-0"
          role="progressbar"
          aria-label={`Loading ${what}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={p.busy ? pct : undefined}
        >
          <span aria-hidden="true">{textBar(pct)}</span>
        </p>
        <p className="m-0">{detail}</p>
        <p className="loading-note">This may take a minute on a slow connection. It's quick after the first time.</p>
      </div>
    </div>
  )
}
