/**
 * Makes site/dist-worker from site/dist: the files the Cloudflare Worker serves behind the
 * members-only gate (docs/ACCESS_PLAN.md). Run after `make site-build`'s other steps.
 *
 * - Leaves out what only GitHub Pages needs: 404.html, .nojekyll, and the copy of the app's page
 *   for every film and person (film/, person/; boffo_etl.route_pages). Cloudflare's
 *   single-page-application mode serves the app for any path, and those 78,000-odd copies would
 *   pass its limit on files.
 * - Gzips every .wasm file and leaves out the original: DuckDB's engine files are bigger than
 *   Cloudflare's 25 MiB limit for one file. The Worker sends them back labelled as gzip.
 * - Fails if a file is still over that limit, or there are more files than the free plan allows.
 */
import { mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync, copyFileSync } from 'node:fs'
import { dirname, join, relative, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { constants, gzipSync } from 'node:zlib'

/** Cloudflare Workers static assets, Free plan (developers.cloudflare.com/workers/platform/limits/). */
export const MAX_FILE_BYTES = 25 * 1024 * 1024
export const MAX_FILES = 20_000

/** Top-level names only GitHub Pages needs. */
const LEAVE_OUT = new Set(['404.html', '.nojekyll', 'film', 'person'])

export interface PackageResult {
  files: number
  bytes: number
  gzipped: { path: string; from: number; to: number }[]
}

export function packageSite(
  src: string,
  dest: string,
  limits: { maxFileBytes: number; maxFiles: number } = { maxFileBytes: MAX_FILE_BYTES, maxFiles: MAX_FILES },
): PackageResult {
  rmSync(dest, { recursive: true, force: true })
  const result: PackageResult = { files: 0, bytes: 0, gzipped: [] }
  const tooBig: string[] = []

  const walk = (dir: string) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const from = join(dir, entry.name)
      const rel = relative(src, from).split(sep).join('/')
      if (dir === src && LEAVE_OUT.has(entry.name)) continue
      if (entry.isDirectory()) {
        walk(from)
        continue
      }
      let out = join(dest, rel)
      let size: number
      mkdirSync(dirname(out), { recursive: true })
      if (entry.name.endsWith('.wasm')) {
        const raw = readFileSync(from)
        const gz = gzipSync(raw, { level: constants.Z_BEST_COMPRESSION })
        out += '.gz'
        writeFileSync(out, gz)
        size = gz.length
        result.gzipped.push({ path: `${rel}.gz`, from: raw.length, to: gz.length })
      } else {
        copyFileSync(from, out)
        size = statSync(out).size
      }
      result.files += 1
      result.bytes += size
      if (size > limits.maxFileBytes) tooBig.push(`${relative(dest, out).split(sep).join('/')} (${size} bytes)`)
    }
  }
  walk(src)

  const problems: string[] = []
  if (tooBig.length) problems.push(`over ${limits.maxFileBytes} bytes: ${tooBig.join(', ')}`)
  if (result.files > limits.maxFiles) problems.push(`${result.files} files, more than ${limits.maxFiles}`)
  if (problems.length) throw new Error(`package-worker: ${problems.join('; ')}`)
  return result
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const site = join(dirname(fileURLToPath(import.meta.url)), '..')
  const src = join(site, 'dist')
  try {
    statSync(join(src, 'index.html'))
  } catch {
    console.error('package-worker: dist/index.html not found; run the site build first')
    process.exit(1)
  }
  try {
    const r = packageSite(src, join(site, 'dist-worker'))
    const mb = (n: number) => (n / 1024 / 1024).toFixed(1)
    for (const g of r.gzipped) console.log(`package-worker: ${g.path} ${mb(g.from)} MB -> ${mb(g.to)} MB`)
    console.log(`package-worker: dist-worker has ${r.files} files, ${mb(r.bytes)} MB`)
  } catch (err) {
    console.error(err instanceof Error ? err.message : err)
    process.exit(1)
  }
}
