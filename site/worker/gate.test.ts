// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import worker, {
  AUTHORIZE_URL,
  LOGIN_COOKIE,
  REVOKE_URL,
  SESSION_COOKIE,
  TOKEN_URL,
  cacheFor,
  canonical,
  memberUrl,
  safeNext,
  sign,
  type Env,
} from './gate'

const ORIGIN = 'https://boxofficebozo.com'
const GUILD = '111111111111111111'
const ROLE = '222222222222222222'

/** Stands in for Cloudflare's static assets in single-page-application mode. */
const FILES: Record<string, { body: string; type: string }> = {
  '/index.html': { body: '<!doctype html><title>BoxOfficeBozo</title>', type: 'text/html' },
  '/favicon.svg': { body: '<svg/>', type: 'image/svg+xml' },
  '/img/clown.gif': { body: 'GIF89a', type: 'image/gif' },
  '/assets/index-abc.js': { body: 'console.log(1)', type: 'text/javascript' },
  '/assets/duckdb-eh-abc.wasm.gz': { body: 'GZIPPED', type: 'application/gzip' },
  '/data/manifest.json': { body: '{}', type: 'application/json' },
  '/data/titles.parquet': { body: 'PAR1', type: 'application/octet-stream' },
}

function assets(): Env['ASSETS'] {
  return {
    async fetch(request: Request) {
      const path = new URL(request.url).pathname
      const file = FILES[path === '/' ? '/index.html' : path] ?? FILES['/index.html']!
      if (request.headers.get('If-None-Match') === '"etag"') return new Response(null, { status: 304 })
      return new Response(file.body, { headers: { 'Content-Type': file.type, ETag: '"etag"' } })
    },
  }
}

function env(over: Partial<Env> = {}): Env {
  return {
    ASSETS: assets(),
    DISCORD_CLIENT_ID: 'client-id',
    DISCORD_CLIENT_SECRET: 'client-secret',
    DISCORD_GUILD_ID: GUILD,
    SESSION_KEY: 'test-session-key-not-a-real-secret',
    ...over,
  }
}

const waits: Promise<unknown>[] = []
const ctx = { waitUntil: (p: Promise<unknown>) => void waits.push(p) }

function req(path: string, init: { cookie?: string; navigate?: boolean; headers?: Record<string, string> } = {}) {
  const headers = new Headers(init.headers)
  if (init.cookie) headers.set('Cookie', init.cookie)
  headers.set('Sec-Fetch-Mode', init.navigate === false ? 'cors' : 'navigate')
  return new Request(ORIGIN + path, { headers })
}

const nowSec = () => Math.floor(Date.now() / 1000)

async function sessionCookie(e: Env, expiresIn = 3600): Promise<string> {
  return `${SESSION_COOKIE}=${await sign(e, 'session', String(nowSec() + expiresIn))}`
}

const B64URL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

/** Changes the first character of a cookie's signature, which always changes its bytes. */
function changeSignature(cookie: string): string {
  const at = cookie.lastIndexOf('.') + 1
  const i = B64URL.indexOf(cookie[at]!)
  return cookie.slice(0, at) + B64URL[(i + 1) % 64] + cookie.slice(at + 1)
}

/**
 * Rewrites the signature's last character so it decodes to the same bytes: a 32-byte signature
 * leaves the last character's two lowest bits unused.
 */
function respellSignature(cookie: string): string {
  const i = B64URL.indexOf(cookie.at(-1)!)
  return cookie.slice(0, -1) + B64URL[i ^ 1]
}

/** Runs /auth/start and returns the login cookie and the state Discord would send back. */
async function startLogin(e: Env, query = 'next=%2Fleaderboard') {
  const res = await worker.fetch(req(`/auth/start?${query}`), e, ctx)
  expect(res.status).toBe(302)
  const to = new URL(res.headers.get('Location')!)
  const setCookie = res.headers.get('Set-Cookie')!
  const cookie = setCookie.split(';')[0]!
  return { to, cookie, state: to.searchParams.get('state')! }
}

type Reply = { status: number; body?: unknown }
function discord(member: Reply, token: Reply = { status: 200, body: { access_token: 'tok' } }) {
  const calls: { url: string; init?: RequestInit }[] = []
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    calls.push({ url, init })
    const reply = url === TOKEN_URL ? token : url === memberUrl(GUILD) ? member : { status: 200 }
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), { status: reply.status })
  })
  return calls
}

beforeEach(() => {
  waits.length = 0
})
afterEach(() => {
  vi.unstubAllGlobals()
})

describe('without a session', () => {
  it('sends a page load to the members-only page, keeping where it was going', async () => {
    const res = await worker.fetch(req('/film/tt0073195?d=1999-01-03'), env(), ctx)
    expect(res.status).toBe(302)
    expect(res.headers.get('Location')).toBe('/auth/login?next=%2Ffilm%2Ftt0073195%3Fd%3D1999-01-03')
  })

  it.each(['/', '/leaderboard', '/data/titles.parquet?v=abc', '/data/manifest.json', '/assets/index-abc.js',
    '/assets/duckdb-eh-abc.wasm', '/duckdb-extensions/v1/wasm_eh/parquet.duckdb_extension.wasm', '/about.html'])(
    'refuses %s to a script or download',
    async (path) => {
      const res = await worker.fetch(req(path, { navigate: false }), env(), ctx)
      expect(res.status).toBe(401)
      expect(await res.text()).not.toContain('PAR1')
    },
  )

  it('sends http and www to https://<bare domain> first, in one hop, for every path', async () => {
    const paths = ['/', '/film/tt0073195?d=1999-01-03', '/auth/login?next=%2Fpeople', '/auth/callback?code=x', '/data/titles.parquet', '/robots.txt']
    for (const from of ['https://www.boxofficebozo.com', 'http://www.boxofficebozo.com', 'http://boxofficebozo.com']) {
      for (const path of paths) {
        const res = await worker.fetch(new Request(`${from}${path}`), env(), ctx)
        expect(res.status, `${from}${path}`).toBe(301)
        expect(res.headers.get('Location')).toBe(`https://boxofficebozo.com${path}`)
        expect(await res.text()).toBe('')
      }
    }
  })

  it('leaves https on the bare domain, and wrangler dev on localhost, where they are', () => {
    expect(canonical(new URL('https://boxofficebozo.com/film/x?d=1'))).toBeNull()
    expect(canonical(new URL('http://localhost:8787/auth/login'))).toBeNull()
    expect(canonical(new URL('http://127.0.0.1:8787/'))).toBeNull()
    expect(canonical(new URL('http://[::1]:8787/'))).toBeNull()
  })

  it('falls back to the Accept header when the browser sends no Sec-Fetch-Mode', async () => {
    const page = new Request(`${ORIGIN}/people`, { headers: { Accept: 'text/html,*/*' } })
    expect((await worker.fetch(page, env(), ctx)).status).toBe(302)
    const data = new Request(`${ORIGIN}/data/titles.parquet`)
    expect((await worker.fetch(data, env(), ctx)).status).toBe(401)
  })

  it('serves robots.txt, the favicon, the clown and the members-only page', async () => {
    const robots = await worker.fetch(req('/robots.txt'), env(), ctx)
    expect(await robots.text()).toBe('User-agent: *\nDisallow: /\n')
    expect((await worker.fetch(req('/favicon.svg', { navigate: false }), env(), ctx)).status).toBe(200)
    expect((await worker.fetch(req('/img/clown.gif', { navigate: false }), env(), ctx)).status).toBe(200)
    expect((await worker.fetch(req('/img/not-public.gif', { navigate: false }), env(), ctx)).status).toBe(401)
    const login = await worker.fetch(req('/auth/login?next=%2Fpeople'), env(), ctx)
    expect(login.status).toBe(200)
    const html = await login.text()
    expect(html).toContain('href="/auth/start?next=%2Fpeople"')
    expect(html).toContain('Log in with Discord')
    expect(html).toContain('src="/img/clown.gif"')
    // The sign: the name for screen readers, then the letters in turn, the nose's neighbours not red.
    expect(html).toContain('<span class="sr">BoxOfficeBozo</span>')
    expect(html).toContain('<span class="s-blue">B</span><span class="s-yellow">o</span><span class="s-red">x</span>')
    expect(html).toContain('<span class="s-yellow">B</span><span class="nose">o</span><span class="s-green">z</span>')
    expect(login.headers.get('Content-Security-Policy')).toContain("default-src 'none'")
  })

  it('rejects a tampered or foreign session cookie', async () => {
    const e = env()
    const good = await sessionCookie(e)
    const tampered = good.replace(/=(\d+)\./, (_m, n: string) => `=${Number(n) + 99999}.`)
    const foreign = await sessionCookie(env({ SESSION_KEY: 'some-other-key' }))
    const forged = `${SESSION_COOKIE}=${await sign(e, 'login', String(nowSec() + 3600))}` // wrong purpose
    const resigned = changeSignature(good)
    const respelled = respellSignature(good) // same signature bytes, written differently
    for (const cookie of [tampered, resigned, respelled, foreign, forged, `${SESSION_COOKIE}=garbage`, `${SESSION_COOKIE}=`]) {
      const res = await worker.fetch(req('/data/titles.parquet', { cookie, navigate: false }), e, ctx)
      expect(res.status, cookie).toBe(401)
    }
  })

  it.each(['SESSION_KEY', 'DISCORD_CLIENT_SECRET', 'DISCORD_GUILD_ID', 'DISCORD_CLIENT_ID'] as const)(
    'stays closed while %s is missing, even to a signed-in visitor',
    async (name) => {
      const signedIn = await sessionCookie(env())
      for (const path of ['/', '/auth/start', '/data/titles.parquet']) {
        const res = await worker.fetch(req(path, { cookie: signedIn }), env({ [name]: '' }), ctx)
        expect(res.status, path).toBe(503)
      }
    },
  )
})

describe('with a session', () => {
  it('serves pages, files and tables', async () => {
    const e = env()
    const cookie = await sessionCookie(e)
    const home = await worker.fetch(req('/', { cookie }), e, ctx)
    expect(home.status).toBe(200)
    expect(await home.text()).toContain('<title>BoxOfficeBozo</title>')
    const table = await worker.fetch(req('/data/titles.parquet?v=abc', { cookie, navigate: false }), e, ctx)
    expect(await table.text()).toBe('PAR1')
    expect(table.headers.get('X-Robots-Tag')).toBe('noindex, nofollow')
  })

  it('serves the app for any route, but a 404 for a missing file', async () => {
    const e = env()
    const cookie = await sessionCookie(e)
    expect((await worker.fetch(req('/film/tt9999999', { cookie }), e, ctx)).status).toBe(200)
    for (const path of ['/data/nope.parquet', '/assets/nope.js', '/img/nope.svg', '/assets/nope.wasm']) {
      const res = await worker.fetch(req(path, { cookie, navigate: false }), e, ctx)
      expect(res.status, path).toBe(404)
    }
  })

  it('sends the gzipped engine as wasm, without compressing it again', async () => {
    const e = env()
    const cookie = await sessionCookie(e)
    const res = await worker.fetch(req('/assets/duckdb-eh-abc.wasm', { cookie, navigate: false }), e, ctx)
    expect(res.status).toBe(200)
    expect(res.headers.get('Content-Type')).toBe('application/wasm')
    expect(res.headers.get('Content-Encoding')).toBe('gzip')
    expect(res.headers.get('Cache-Control')).toBe('private, max-age=31536000, immutable')
    expect(await res.text()).toBe('GZIPPED')
    const again = await worker.fetch(
      req('/assets/duckdb-eh-abc.wasm', { cookie, navigate: false, headers: { 'If-None-Match': '"etag"' } }), e, ctx)
    expect(again.status).toBe(304)
  })

  it('keeps a 304 on the same caching rule as its file', async () => {
    const e = env()
    const cookie = await sessionCookie(e)
    const res = await worker.fetch(req('/', { cookie, headers: { 'If-None-Match': '"etag"' } }), e, ctx)
    expect(res.status).toBe(304)
    expect(res.headers.get('Cache-Control')).toBe('private, no-cache')
  })

  it('sends a page load whose login ran out back through Discord without the consent screen', async () => {
    const e = env()
    const res = await worker.fetch(req('/weekend', { cookie: await sessionCookie(e, -60) }), e, ctx)
    expect(res.headers.get('Location')).toBe('/auth/start?next=%2Fweekend&silent=1')
    const { to } = await startLogin(e, 'next=%2Fweekend&silent=1')
    expect(to.searchParams.get('prompt')).toBe('none')
  })
})

describe('caching', () => {
  it.each([
    ['/assets/index-abc.js', 'private, max-age=31536000, immutable'],
    ['/duckdb-extensions/v1.5.4/wasm_eh/parquet.duckdb_extension.wasm', 'private, max-age=31536000, immutable'],
    ['/data/titles.parquet?v=abc', 'private, max-age=31536000, immutable'],
    ['/data/titles.parquet', 'private, no-cache'],
    ['/data/manifest.json', 'private, no-cache'],
    ['/', 'private, no-cache'],
    ['/film/tt0073195', 'private, no-cache'],
    ['/about.html', 'private, no-cache'],
    ['/img/other.gif', 'private, max-age=3600'],
  ])('%s gets %s', (path, rule) => {
    expect(cacheFor(new URL(ORIGIN + path))).toBe(rule)
  })
})

describe('logging in', () => {
  it('asks Discord only for server membership, with state and PKCE', async () => {
    const { to, cookie } = await startLogin(env())
    expect(`${to.origin}${to.pathname}`).toBe(AUTHORIZE_URL)
    expect(to.searchParams.get('scope')).toBe('guilds.members.read')
    expect(to.searchParams.get('response_type')).toBe('code')
    expect(to.searchParams.get('client_id')).toBe('client-id')
    expect(to.searchParams.get('redirect_uri')).toBe(`${ORIGIN}/auth/callback`)
    expect(to.searchParams.get('code_challenge_method')).toBe('S256')
    expect(to.searchParams.get('code_challenge')).toMatch(/^[A-Za-z0-9_-]{43}$/)
    expect(to.searchParams.get('state')).toMatch(/^[A-Za-z0-9_-]{43}$/)
    expect(to.searchParams.has('prompt')).toBe(false)
    expect(cookie.startsWith(`${LOGIN_COOKIE}=`)).toBe(true)
  })

  it('lets a member in and sends them where they were going', async () => {
    const e = env()
    const calls = discord({ status: 200, body: { roles: [], pending: false } })
    const { cookie, state } = await startLogin(e)
    const res = await worker.fetch(req(`/auth/callback?code=abc&state=${state}`, { cookie }), e, ctx)
    expect(res.status).toBe(302)
    expect(res.headers.get('Location')).toBe('/leaderboard')
    const cookies = res.headers.getSetCookie()
    const session = cookies.find((c) => c.startsWith(`${SESSION_COOKIE}=`))!
    expect(session).toContain('HttpOnly')
    expect(session).toContain('Secure')
    expect(session).toContain('SameSite=Lax')
    expect(cookies.some((c) => c.startsWith(`${LOGIN_COOKIE}=;`))).toBe(true)

    // The token exchange carries the PKCE verifier and the secret; the token is revoked after.
    const exchange = new URLSearchParams(String(calls[0]!.init!.body))
    expect(calls[0]!.url).toBe(TOKEN_URL)
    expect(exchange.get('code')).toBe('abc')
    expect(exchange.get('code_verifier')).toMatch(/^[A-Za-z0-9_-]{43}$/)
    expect(exchange.get('client_secret')).toBe('client-secret')
    expect(exchange.get('redirect_uri')).toBe(`${ORIGIN}/auth/callback`)
    expect(calls[1]!.url).toBe(memberUrl(GUILD))
    await Promise.all(waits)
    expect(calls.some((c) => c.url === REVOKE_URL)).toBe(true)

    // The cookie it set opens the site.
    const table = await worker.fetch(
      req('/data/titles.parquet?v=abc', { cookie: session.split(';')[0], navigate: false }), e, ctx)
    expect(table.status).toBe(200)
  })

  it.each([
    ['someone outside the server', { status: 404, body: { code: 10004 } }],
    ['someone who has not passed screening', { status: 200, body: { roles: [], pending: true } }],
    ['a member without the role', { status: 200, body: { roles: ['333'] } }, ROLE],
  ])('keeps out %s', async (_who, member, role?: string) => {
    const e = env({ DISCORD_ROLE_ID: role })
    discord(member)
    const { cookie, state } = await startLogin(e)
    const res = await worker.fetch(req(`/auth/callback?code=abc&state=${state}`, { cookie }), e, ctx)
    expect(res.status).toBe(403)
    expect(res.headers.getSetCookie().some((c) => c.startsWith(`${SESSION_COOKIE}=`) && !c.includes('Max-Age=0'))).toBe(false)
  })

  it('lets in a member with the role', async () => {
    const e = env({ DISCORD_ROLE_ID: ROLE })
    discord({ status: 200, body: { roles: ['333', ROLE] } })
    const { cookie, state } = await startLogin(e)
    const res = await worker.fetch(req(`/auth/callback?code=abc&state=${state}`, { cookie }), e, ctx)
    expect(res.status).toBe(302)
  })

  it('refuses an answer whose state does not match', async () => {
    const e = env()
    const calls = discord({ status: 200, body: {} })
    const { cookie } = await startLogin(e)
    const res = await worker.fetch(req('/auth/callback?code=abc&state=wrong', { cookie }), e, ctx)
    expect(res.status).toBe(400)
    expect(calls).toHaveLength(0)
  })

  it('starts over when the login cookie is missing or tampered with', async () => {
    const e = env()
    const { cookie, state } = await startLogin(e)
    for (const c of [undefined, changeSignature(cookie), respellSignature(cookie)]) {
      const res = await worker.fetch(req(`/auth/callback?code=abc&state=${state}`, { cookie: c }), e, ctx)
      expect(res.headers.get('Location')).toBe('/auth/login')
    }
  })

  it('asks with the consent screen when the silent login is refused', async () => {
    const e = env()
    const { cookie, state } = await startLogin(e, 'next=%2Fpeople&silent=1')
    const res = await worker.fetch(req(`/auth/callback?error=consent_required&state=${state}`, { cookie }), e, ctx)
    expect(res.headers.get('Location')).toBe('/auth/start?next=%2Fpeople')
  })

  it('says so when the visitor cancels', async () => {
    const e = env()
    const { cookie, state } = await startLogin(e)
    const res = await worker.fetch(req(`/auth/callback?error=access_denied&state=${state}`, { cookie }), e, ctx)
    expect(res.status).toBe(403)
    expect(await res.text()).toContain('Try again')
  })

  it('reports trouble when Discord fails, without letting anyone in', async () => {
    const e = env()
    for (const [member, token] of [
      [{ status: 200, body: {} }, { status: 500 }],
      [{ status: 200, body: {} }, { status: 200, body: {} }],
      [{ status: 503 }, undefined],
      [{ status: 429 }, undefined],
    ] as [Reply, Reply | undefined][]) {
      discord(member, token)
      const { cookie, state } = await startLogin(e)
      const res = await worker.fetch(req(`/auth/callback?code=abc&state=${state}`, { cookie }), e, ctx)
      expect(res.status).toBe(502)
      vi.unstubAllGlobals()
    }
  })

  it('logs out', async () => {
    const res = await worker.fetch(req('/auth/logout'), env(), ctx)
    expect(res.headers.getSetCookie()).toContain(`${SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax`)
  })
})

describe('next', () => {
  it.each([
    [null, '/'],
    ['/films?q=jaws', '/films?q=jaws'],
    ['//evil.example', '/'],
    ['/\\evil.example', '/'],
    ['https://evil.example/', '/'],
    ['/auth/start', '/'],
    ['leaderboard', '/'],
    // Browsers drop tabs and newlines in a URL, so these are "//evil.example" to them.
    ['/\t/evil.example', '/'],
    ['/\t\\evil.example', '/'],
    ['/\n/evil.example', '/'],
    ['/\r\n/evil.example', '/'],
    ['/./auth/callback', '/'],
    ['/films/../auth/start', '/'],
    ['/films?q=jaws#top', '/films?q=jaws#top'],
    ['/game/tt0099685?date=1990-07-15&play=1', '/game/tt0099685?date=1990-07-15&play=1'],
  ])('%j -> %s', (next, safe) => {
    expect(safeNext(next)).toBe(safe)
  })
})

describe('the pull-data token', () => {
  it('opens /data/* only', async () => {
    const e = env({ PULL_TOKEN: 'pull-token-for-tests' })
    const auth = { Authorization: 'Bearer pull-token-for-tests' }
    const table = await worker.fetch(req('/data/titles.parquet', { navigate: false, headers: auth }), e, ctx)
    expect(await table.text()).toBe('PAR1')
    const js = await worker.fetch(req('/assets/index-abc.js', { navigate: false, headers: auth }), e, ctx)
    expect(js.status).toBe(401)
    const wrong = { Authorization: 'Bearer pull-token-for-test' }
    expect((await worker.fetch(req('/data/titles.parquet', { navigate: false, headers: wrong }), e, ctx)).status).toBe(401)
  })

  it('is off when unset', async () => {
    const auth = { Authorization: 'Bearer ' }
    const res = await worker.fetch(req('/data/titles.parquet', { navigate: false, headers: auth }), env(), ctx)
    expect(res.status).toBe(401)
  })
})
