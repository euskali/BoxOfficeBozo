/** How many cells the loading box's text progress bar has. */
export const BAR_CELLS = 24

/**
 * A progress bar drawn in text, like an FTP or DOS download: `[######..........]  42%`. The
 * percentage is padded to three places so the line keeps its width as it fills.
 */
export function textBar(pct: number): string {
  const p = Math.max(0, Math.min(100, Math.floor(pct)))
  const filled = Math.round((p / 100) * BAR_CELLS)
  return `[${'#'.repeat(filled)}${'.'.repeat(BAR_CELLS - filled)}] ${String(p).padStart(3)}%`
}
