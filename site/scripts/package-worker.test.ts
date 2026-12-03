// @vitest-environment node
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { gunzipSync } from 'node:zlib'
import { afterEach, describe, expect, it } from 'vitest'
import { MAX_FILE_BYTES, MAX_FILES, packageSite } from './package-worker.ts'

const dirs: string[] = []
afterEach(() => {
  for (const d of dirs.splice(0)) rmSync(d, { recursive: true, force: true })
})

function site(files: Record<string, string | Buffer>): { src: string; dest: string } {
  const root = mkdtempSync(join(tmpdir(), 'package-worker-'))
  dirs.push(root)
  const src = join(root, 'dist')
  for (const [rel, body] of Object.entries(files)) {
    mkdirSync(dirname(join(src, rel)), { recursive: true })
    writeFileSync(join(src, rel), body)
  }
  return { src, dest: join(root, 'dist-worker') }
}

describe('packageSite', () => {
  it('leaves out what only GitHub Pages needs and gzips the engine', () => {
    const wasm = Buffer.alloc(100_000, 7)
    const { src, dest } = site({
      'index.html': '<html>',
      '404.html': '<html>',
      '.nojekyll': '',
      'about.html': '<html>',
      'film/tt0073195.html': '<html>',
      'person/Q8877.html': '<html>',
      'assets/index-abc.js': 'js',
      'assets/duckdb-eh-abc.wasm': wasm,
      'duckdb-extensions/v1/wasm_eh/parquet.duckdb_extension.wasm': wasm,
      'data/titles.parquet': 'PAR1',
      'img/film/poster.svg': '<svg/>', // only top-level film/ is left out
    })
    const r = packageSite(src, dest)
    for (const kept of ['index.html', 'about.html', 'assets/index-abc.js', 'data/titles.parquet', 'img/film/poster.svg']) {
      expect(existsSync(join(dest, kept)), kept).toBe(true)
    }
    for (const gone of ['404.html', '.nojekyll', 'film', 'person', 'assets/duckdb-eh-abc.wasm']) {
      expect(existsSync(join(dest, gone)), gone).toBe(false)
    }
    expect(gunzipSync(readFileSync(join(dest, 'assets/duckdb-eh-abc.wasm.gz')))).toEqual(wasm)
    expect(r.gzipped.map((g) => g.path).sort()).toEqual([
      'assets/duckdb-eh-abc.wasm.gz',
      'duckdb-extensions/v1/wasm_eh/parquet.duckdb_extension.wasm.gz',
    ])
    expect(r.files).toBe(7)
  })

  it('starts from an empty output folder', () => {
    const { src, dest } = site({ 'index.html': '<html>' })
    mkdirSync(dest, { recursive: true })
    writeFileSync(join(dest, 'stale.txt'), 'old')
    packageSite(src, dest)
    expect(existsSync(join(dest, 'stale.txt'))).toBe(false)
  })

  it('fails when a file is over the size limit or there are too many files', () => {
    const { src, dest } = site({ 'index.html': '<html>', 'data/big.parquet': Buffer.alloc(2_000, 1), 'a.txt': 'a' })
    expect(() => packageSite(src, dest, { maxFileBytes: 1_000, maxFiles: 100 })).toThrow(/data\/big\.parquet/)
    expect(() => packageSite(src, dest, { maxFileBytes: 10_000, maxFiles: 2 })).toThrow(/3 files, more than 2/)
  })

  it('uses the Workers free plan limits', () => {
    expect(MAX_FILE_BYTES).toBe(26_214_400)
    expect(MAX_FILES).toBe(20_000)
  })
})
