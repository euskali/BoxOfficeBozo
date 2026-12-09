/**
 * The members-only gate (docs/ACCESS_PLAN.md). Cloudflare runs this (through ./index.ts) before every request
 * (`run_worker_first`); it serves the built site from the static assets only to visitors who
 * have shown, through Discord, that they're in one server. The Worker stores nothing about anyone:
 * the session cookie holds only its expiry time and a signature. (Cloudflare keeps its usual traffic
 * records, about a week of which its dashboard shows; the login page says so.)
 *
 *   /auth/login      the "members only" page, with a Log in with Discord link
 *   /auth/start      sets a short-lived login cookie (state, PKCE verifier, where to go next)
 *                    and sends the visitor to Discord
 *   /auth/callback   checks the answer, asks Discord whether the visitor is in the server,
 *                    and sets the session cookie
 *   /auth/logout     clears the session cookie
 *
 * http and www.<domain> redirect to https://<domain> first, so a login always happens on the one
 * origin Discord knows (cookies and the OAuth redirect address belong to a single host, and the
 * cookies are Secure).
 */

export interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> }
  DISCORD_CLIENT_ID: string
  DISCORD_CLIENT_SECRET: string
  DISCORD_GUILD_ID: string
  /** Only members with this role get in. Unset or empty: any member. */
  DISCORD_ROLE_ID?: string
  /** Signs the cookies. Changing it logs everyone out. */
  SESSION_KEY: string
  /** Lets `make pull-data` read /data/* with `Authorization: Bearer <token>`. Unset: off. */
  PULL_TOKEN?: string
  /** How long a login lasts before Discord is asked again. Default 7. */
  SESSION_DAYS?: string
}

interface Ctx {
  waitUntil(promise: Promise<unknown>): void
}

export const SESSION_COOKIE = 'bozo_session'
export const LOGIN_COOKIE = 'bozo_login'
const LOGIN_MINUTES = 10
const DISCORD = 'https://discord.com'
export const AUTHORIZE_URL = `${DISCORD}/oauth2/authorize`
export const TOKEN_URL = `${DISCORD}/api/oauth2/token`
export const REVOKE_URL = `${DISCORD}/api/oauth2/token/revoke`
export const memberUrl = (guild: string) => `${DISCORD}/api/v10/users/@me/guilds/${guild}/member`
const SCOPE = 'guilds.members.read'

/** Paths anyone may load: the login page shows the favicon and the clown. Everything else needs a session. */
const PUBLIC_ASSETS = new Set(['/favicon.ico', '/img/clown.gif'])
/** Files whose names change when their content does, so browsers may keep them for good. */
const HASHED = /^\/(assets|duckdb-extensions)\//
/** Where a missing file must be a 404, not the app's page (single-page-application mode). */
const FILE_DIRS = /^\/(assets|duckdb-extensions|data|img)\//

const IMMUTABLE = 'private, max-age=31536000, immutable'
const REVALIDATE = 'private, no-cache'
const NO_STORE = 'no-store'

export default {
  async fetch(request: Request, env: Env, ctx: Ctx): Promise<Response> {
    try {
      return await handle(request, env, ctx)
    } catch (err) {
      console.error('gate error', err instanceof Error ? err.message : String(err))
      return page(500, 'Something went wrong', '<p>The site hit an error. Please try again in a minute.</p>')
    }
  },
}

/** `wrangler dev` serves these over plain http; they keep it. */
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

/** Where to send a request that isn't on https://<bare domain>, or null if it already is. */
export function canonical(url: URL): string | null {
  const to = new URL(url)
  if (to.hostname.startsWith('www.')) to.hostname = to.hostname.slice(4)
  if (to.protocol === 'http:' && !LOCAL_HOSTS.has(to.hostname)) to.protocol = 'https:'
  return to.href === url.href ? null : to.href
}

async function handle(request: Request, env: Env, ctx: Ctx): Promise<Response> {
  const url = new URL(request.url)
  const path = url.pathname

  const home = canonical(url)
  if (home) return new Response(null, { status: 301, headers: { Location: home, 'Cache-Control': NO_STORE } })
  if (path === '/robots.txt') {
    return new Response('User-agent: *\nDisallow: /\n', { headers: plain('text/plain; charset=utf-8', NO_STORE) })
  }
  // Until every setting is in place (the first deploy comes before the secrets), nothing opens.
  if (!isConfigured(env)) {
    return page(503, 'Not open yet', '<p>The site is being set up. Please come back soon.</p>')
  }
  if (path === '/auth/login') return loginPage(url)
  if (path === '/auth/start') return start(url, env)
  if (path === '/auth/callback') return callback(request, url, env, ctx)
  if (path === '/auth/logout') return logout()
  if (PUBLIC_ASSETS.has(path)) return serveAsset(request, url, env)

  if (env.PULL_TOKEN && path.startsWith('/data/')) {
    const auth = request.headers.get('Authorization') ?? ''
    if (auth.startsWith('Bearer ') && timingSafeEqual(auth.slice(7), env.PULL_TOKEN)) {
      return serveAsset(request, url, env)
    }
  }

  const session = await readSession(request, env)
  if (session === 'valid') return serveAsset(request, url, env)

  if (isPageLoad(request)) {
    const next = safeNext(path + url.search)
    // A visitor whose login ran out has authorized before: go straight back through Discord.
    const to = session === 'expired' ? `/auth/start?next=${enc(next)}&silent=1` : `/auth/login?next=${enc(next)}`
    return redirect(to)
  }
  return new Response('Members only: log in at /auth/login\n', {
    status: 401,
    headers: plain('text/plain; charset=utf-8', NO_STORE),
  })
}

// ---------------------------------------------------------------------------------------------
// Static assets

async function serveAsset(request: Request, url: URL, env: Env): Promise<Response> {
  const path = url.pathname
  if (path.endsWith('.wasm')) return serveWasm(request, url, env)

  const res = await env.ASSETS.fetch(request)
  // single-page-application mode answers a missing file with the app's page; a script or a
  // table asking for a file that isn't there should get a 404 instead.
  if (FILE_DIRS.test(path) && isHtml(res)) return notFound()

  const out = new Response(res.body, res)
  out.headers.set('Cache-Control', res.ok || res.status === 304 ? cacheFor(url) : NO_STORE)
  out.headers.set('X-Robots-Tag', 'noindex, nofollow')
  return out
}

/**
 * The DuckDB engine files are bigger than Cloudflare's 25 MiB limit for one asset, so the build
 * ships every .wasm gzipped (scripts/package-worker.ts). They go out as stored, labelled as
 * gzip, and the browser unpacks them.
 */
async function serveWasm(request: Request, url: URL, env: Env): Promise<Response> {
  const gz = new URL(url)
  gz.pathname = `${url.pathname}.gz`
  gz.search = ''
  const res = await env.ASSETS.fetch(new Request(gz.toString(), { method: request.method, headers: request.headers }))
  const headers = new Headers({
    'Content-Type': 'application/wasm',
    'Cache-Control': cacheFor(url),
    'X-Robots-Tag': 'noindex, nofollow',
  })
  const etag = res.headers.get('ETag')
  if (etag) headers.set('ETag', etag)
  if (res.status === 304) return new Response(null, { status: 304, headers })
  if (!res.ok || isHtml(res)) return notFound()
  headers.set('Content-Encoding', 'gzip')
  // encodeBody "manual": send the stored bytes as they are, without compressing them again.
  const init = { status: 200, headers, encodeBody: 'manual' } as ResponseInit
  return new Response(request.method === 'HEAD' ? null : res.body, init)
}

/** Decided by the path alone, so a 304 gets the same rule as the file it stands for. */
export function cacheFor(url: URL): string {
  const path = url.pathname
  if (HASHED.test(path)) return IMMUTABLE
  // Tables are requested as /data/<name>.parquet?v=<hash of its content>.
  if (path.startsWith('/data/') && path.endsWith('.parquet') && url.searchParams.has('v')) return IMMUTABLE
  const last = path.slice(path.lastIndexOf('/') + 1)
  const ext = last.includes('.') ? last.slice(last.lastIndexOf('.')) : ''
  // Pages (the app's routes, .html) and data files without a hash are checked every time.
  if (ext === '' || ext === '.html' || ext === '.json' || ext === '.parquet') return REVALIDATE
  return 'private, max-age=3600'
}

function isHtml(res: Response): boolean {
  return (res.headers.get('Content-Type') ?? '').startsWith('text/html')
}

function notFound(): Response {
  return new Response('Not found\n', { status: 404, headers: plain('text/plain; charset=utf-8', NO_STORE) })
}

// ---------------------------------------------------------------------------------------------
// Login

function loginPage(url: URL): Response {
  const next = safeNext(url.searchParams.get('next'))
  return page(
    200,
    'Members only',
    `<p>BoxOfficeBozo is open to the members of our Discord server.</p>
<p><a class="button" href="/auth/start?next=${enc(next)}">[ Log in with Discord ]</a></p>
<p class="small">The site asks Discord one thing: whether you're in the server. It doesn't get your
email or your other servers, and the site keeps nothing about you. Cloudflare, which hosts it, keeps
its usual traffic records: your IP address, your browser, and which pages you load when. The site's
owner can see about a week of them. Your login lasts a few days, then Discord is asked again.</p>`,
  )
}

async function start(url: URL, env: Env): Promise<Response> {
  const next = safeNext(url.searchParams.get('next'))
  const silent = url.searchParams.get('silent') === '1'
  const state = randomToken()
  const verifier = randomToken()
  const login: LoginState = { state, verifier, next, silent, exp: now() + LOGIN_MINUTES * 60 }

  const to = new URL(AUTHORIZE_URL)
  to.searchParams.set('response_type', 'code')
  to.searchParams.set('client_id', env.DISCORD_CLIENT_ID)
  to.searchParams.set('scope', SCOPE)
  to.searchParams.set('redirect_uri', redirectUri(url))
  to.searchParams.set('state', state)
  to.searchParams.set('code_challenge', await sha256Base64Url(verifier))
  to.searchParams.set('code_challenge_method', 'S256')
  if (silent) to.searchParams.set('prompt', 'none')

  const res = redirect(to.toString())
  res.headers.append(
    'Set-Cookie',
    cookie(LOGIN_COOKIE, await sign(env, 'login', b64url(utf8(JSON.stringify(login)))), {
      path: '/auth',
      maxAge: LOGIN_MINUTES * 60,
    }),
  )
  return res
}

interface LoginState {
  state: string
  verifier: string
  next: string
  silent: boolean
  exp: number
}

type Member = { roles?: string[]; pending?: boolean }

async function callback(request: Request, url: URL, env: Env, ctx: Ctx): Promise<Response> {
  const login = await readLogin(request, env)
  // No login cookie (or it ran out): start over from the members-only page.
  if (!login) return redirect('/auth/login')

  const state = url.searchParams.get('state') ?? ''
  if (!timingSafeEqual(state, login.state)) {
    return withCleared(page(400, 'Login failed', `<p>That login link didn't match. ${retry(login.next)}</p>`))
  }

  const error = url.searchParams.get('error')
  if (error) {
    // prompt=none can't skip the consent screen for this visitor: ask with it.
    if (login.silent) return withCleared(redirect(`/auth/start?next=${enc(login.next)}`))
    return withCleared(page(403, 'Login cancelled', `<p>Discord didn't log you in. ${retry(login.next)}</p>`))
  }

  const code = url.searchParams.get('code')
  if (!code) return withCleared(page(400, 'Login failed', `<p>Discord's answer had no login code. ${retry(login.next)}</p>`))

  const tokenRes = await fetch(TOKEN_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', Accept: 'application/json' },
    body: new URLSearchParams({
      grant_type: 'authorization_code',
      code,
      redirect_uri: redirectUri(url),
      code_verifier: login.verifier,
      client_id: env.DISCORD_CLIENT_ID,
      client_secret: env.DISCORD_CLIENT_SECRET,
    }),
  })
  if (!tokenRes.ok) {
    console.error('token exchange failed', tokenRes.status)
    return withCleared(discordTrouble(login.next))
  }
  const token = ((await tokenRes.json()) as { access_token?: string }).access_token
  if (!token) return withCleared(discordTrouble(login.next))

  const memberRes = await fetch(memberUrl(env.DISCORD_GUILD_ID), {
    headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
  })
  // The token isn't needed again.
  ctx.waitUntil(revoke(token, env))

  if (memberRes.status === 429 || memberRes.status >= 500) {
    console.error('member check failed', memberRes.status)
    return withCleared(discordTrouble(login.next))
  }
  // Discord doesn't document its answer for someone outside the server, so anything but a 200
  // counts as "not a member".
  const member: Member | null = memberRes.ok ? ((await memberRes.json()) as Member) : null
  if (!isAllowed(member, env)) return withCleared(notMember(Boolean(member && env.DISCORD_ROLE_ID?.trim())))

  const days = sessionDays(env)
  const res = redirect(login.next)
  res.headers.append(
    'Set-Cookie',
    cookie(SESSION_COOKIE, await sign(env, 'session', String(now() + days * 86400)), {
      path: '/',
      maxAge: SESSION_COOKIE_DAYS * 86400,
    }),
  )
  return withCleared(res)
}

/**
 * The session cookie outlives the session it carries, so a visitor whose login has run out can
 * be sent back through Discord without the consent screen.
 */
const SESSION_COOKIE_DAYS = 400

function isAllowed(member: Member | null, env: Env): boolean {
  if (!member || member.pending) return false // pending: hasn't passed the server's screening
  const role = env.DISCORD_ROLE_ID?.trim()
  return !role || (member.roles ?? []).includes(role)
}

async function revoke(token: string, env: Env): Promise<void> {
  try {
    await fetch(REVOKE_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        token,
        token_type_hint: 'access_token',
        client_id: env.DISCORD_CLIENT_ID,
        client_secret: env.DISCORD_CLIENT_SECRET,
      }),
    })
  } catch {
    // It expires on its own; nothing else to do.
  }
}

function logout(): Response {
  const res = page(
    200,
    'Logged out',
    `<p>You're logged out of BoxOfficeBozo.</p><p><a href="/auth/login">Log in again</a></p>`,
  )
  res.headers.append('Set-Cookie', cookie(SESSION_COOKIE, '', { path: '/', maxAge: 0 }))
  return res
}

function notMember(missingRole: boolean): Response {
  const why = missingRole
    ? "this account is in our server but doesn't have the role this site is open to"
    : "this account isn't a member of our server"
  return page(
    403,
    'Members only',
    `<p>Discord says ${why}, so the site stays closed to it.</p>
<p class="small">If you're in the server with a different Discord account, log out of Discord in this
browser, then <a href="/auth/login">log in again</a>.</p>`,
  )
}

function discordTrouble(next: string): Response {
  return page(502, "Discord didn't answer", `<p>The login couldn't reach Discord just now. ${retry(next)}</p>`)
}

function retry(next: string): string {
  return `<a href="/auth/start?next=${enc(next)}">Try again</a>.`
}

function withCleared(res: Response): Response {
  res.headers.append('Set-Cookie', cookie(LOGIN_COOKIE, '', { path: '/auth', maxAge: 0 }))
  return res
}

function redirectUri(url: URL): string {
  return `${url.origin}/auth/callback`
}

function isConfigured(env: Env): boolean {
  return [env.DISCORD_CLIENT_ID, env.DISCORD_CLIENT_SECRET, env.DISCORD_GUILD_ID, env.SESSION_KEY].every(
    (v) => typeof v === 'string' && v.trim() !== '',
  )
}

function sessionDays(env: Env): number {
  const d = Number(env.SESSION_DAYS ?? '7')
  return Number.isFinite(d) && d > 0 ? d : 7
}

/**
 * Only paths on this site, never another host, and never back into the login itself. The text is
 * read the way a browser reads a Location header: browsers drop tabs and newlines and treat a
 * backslash as a slash, so "/\t/evil.example" is "//evil.example" to them. What comes back is the
 * parsed path, query and fragment, already percent-encoded.
 */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith('/')) return '/'
  let url: URL
  try {
    url = new URL(next, NEXT_BASE)
  } catch {
    return '/'
  }
  if (url.origin !== NEXT_BASE) return '/'
  const path = url.pathname + url.search + url.hash
  return path.startsWith('/auth/') ? '/' : path
}

const NEXT_BASE = 'https://next.invalid'

function isPageLoad(request: Request): boolean {
  if (request.method !== 'GET' && request.method !== 'HEAD') return false
  const mode = request.headers.get('Sec-Fetch-Mode')
  if (mode) return mode === 'navigate'
  return (request.headers.get('Accept') ?? '').includes('text/html')
}

// ---------------------------------------------------------------------------------------------
// Cookies and signatures

async function readSession(request: Request, env: Env): Promise<'valid' | 'expired' | 'none'> {
  const value = await verify(env, 'session', getCookie(request, SESSION_COOKIE))
  if (value === null) return 'none'
  const exp = Number(value)
  if (!Number.isFinite(exp)) return 'none'
  return exp > now() ? 'valid' : 'expired'
}

async function readLogin(request: Request, env: Env): Promise<LoginState | null> {
  const value = await verify(env, 'login', getCookie(request, LOGIN_COOKIE))
  if (value === null) return null
  try {
    const login = JSON.parse(fromUtf8(fromB64url(value))) as LoginState
    return login.exp > now() ? { ...login, next: safeNext(login.next) } : null
  } catch {
    return null
  }
}

/** `<value>.<signature>`; the purpose is signed too, so one cookie can't stand in for the other. */
export async function sign(env: Env, purpose: string, value: string): Promise<string> {
  const key = await hmacKey(env.SESSION_KEY)
  const sig = await crypto.subtle.sign('HMAC', key, utf8(`${purpose}|${value}`) as BufferSource)
  return `${value}.${b64url(new Uint8Array(sig))}`
}

async function verify(env: Env, purpose: string, signed: string | null): Promise<string | null> {
  if (!signed) return null
  const dot = signed.lastIndexOf('.')
  if (dot <= 0) return null
  const value = signed.slice(0, dot)
  const encoded = signed.slice(dot + 1)
  let sig: Uint8Array
  try {
    sig = fromB64url(encoded)
  } catch {
    return null
  }
  // Only the exact text sign() writes. Base64 has spare bits in its last character, so other
  // spellings can decode to the same bytes; refusing them keeps each signature to one form.
  if (b64url(sig) !== encoded) return null
  const key = await hmacKey(env.SESSION_KEY)
  const ok = await crypto.subtle.verify('HMAC', key, sig as BufferSource, utf8(`${purpose}|${value}`) as BufferSource)
  return ok ? value : null
}

let cachedKey: { secret: string; key: Promise<CryptoKey> } | undefined
function hmacKey(secret: string): Promise<CryptoKey> {
  if (!secret) throw new Error('SESSION_KEY is not set')
  if (cachedKey?.secret !== secret) {
    const key = crypto.subtle.importKey('raw', utf8(secret) as BufferSource, { name: 'HMAC', hash: 'SHA-256' }, false, [
      'sign',
      'verify',
    ])
    cachedKey = { secret, key }
  }
  return cachedKey.key
}

function getCookie(request: Request, name: string): string | null {
  const header = request.headers.get('Cookie')
  if (!header) return null
  for (const part of header.split(';')) {
    const eq = part.indexOf('=')
    if (eq > 0 && part.slice(0, eq).trim() === name) return part.slice(eq + 1).trim()
  }
  return null
}

function cookie(name: string, value: string, opts: { path: string; maxAge: number }): string {
  return `${name}=${value}; Path=${opts.path}; Max-Age=${opts.maxAge}; HttpOnly; Secure; SameSite=Lax`
}

function timingSafeEqual(a: string, b: string): boolean {
  const x = utf8(a)
  const y = utf8(b)
  let diff = x.length ^ y.length
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0)
  return diff === 0
}

function randomToken(): string {
  return b64url(crypto.getRandomValues(new Uint8Array(32)))
}

async function sha256Base64Url(text: string): Promise<string> {
  return b64url(new Uint8Array(await crypto.subtle.digest('SHA-256', utf8(text) as BufferSource)))
}

const utf8 = (s: string) => new TextEncoder().encode(s)
const fromUtf8 = (b: Uint8Array) => new TextDecoder().decode(b)
const now = () => Math.floor(Date.now() / 1000)
const enc = encodeURIComponent

function b64url(bytes: Uint8Array): string {
  let s = ''
  for (const b of bytes) s += String.fromCharCode(b)
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function fromB64url(s: string): Uint8Array {
  const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(bin, (c) => c.charCodeAt(0))
}

// ---------------------------------------------------------------------------------------------
// Responses

function redirect(to: string): Response {
  return new Response(null, { status: 302, headers: { Location: to, 'Cache-Control': NO_STORE } })
}

function plain(type: string, cache: string): Headers {
  return new Headers({ 'Content-Type': type, 'Cache-Control': cache, 'X-Robots-Tag': 'noindex, nofollow' })
}

/** The sign's letters in blue, yellow, red and green in turn, the nose on a red turn (as in Layout.tsx). */
const SIGN_COLOURS = ['blue', 'yellow', 'red', 'green']
const SIGN_NAME = [...'BoxOfficeB', 'nose', ...'zo']
  .map((ch, i) => (ch === 'nose' ? '<span class="nose">o</span>' : `<span class="s-${SIGN_COLOURS[i % 4]}">${ch}</span>`))
  .join('')

/** The gate's own pages, in the site's look (docs/DESIGN.md), with nothing loaded from elsewhere. */
function page(status: number, title: string, body: string): Response {
  const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>${title} - BoxOfficeBozo</title>
<link rel="icon" href="/favicon.ico" sizes="32x32">
<style>
:root { --ink: #000000; --muted: #555555; --link: #0000cc; --visited: #551a8b; --red: #dd0000; --yellow: #ffdd00; --blue: #0033cc; --green: #008833; }
html { background: #ffffff; color: var(--ink); color-scheme: light; }
body { margin: 0 auto; max-width: 980px; padding: 0 8px 24px; font: 13px/1.45 Verdana, Tahoma, Geneva, sans-serif; }
*, *::before, *::after { box-sizing: border-box; }
.sign { margin-top: 8px; text-align: center; color: var(--blue); border: 2px solid var(--blue); box-shadow: 3px 3px 0 var(--blue); padding: 38px 16px 22px;
  background:
    repeating-linear-gradient(90deg, var(--red) 0 16px, var(--yellow) 16px 32px) 0 0 / 100% 18px no-repeat,
    radial-gradient(circle at 8px 0, var(--red) 0 8px, transparent 8.5px) 0 18px / 32px 9px repeat-x,
    radial-gradient(circle at 24px 0, var(--yellow) 0 8px, transparent 8.5px) 0 18px / 32px 9px repeat-x,
    radial-gradient(circle at 8px 50%, var(--blue) 0 2.5px, transparent 3px) 0 calc(100% - 5px) / 32px 8px repeat-x,
    radial-gradient(circle at 24px 50%, var(--green) 0 2.5px, transparent 3px) 0 calc(100% - 5px) / 32px 8px repeat-x,
    #ffffff; }
.row { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 4px 32px; }
.clown { flex: none; image-rendering: pixelated; }
.mark { font: bold 40px/1.1 "Palatino Linotype", Palatino, "Book Antiqua", "URW Palladio L", P052, Georgia, serif; letter-spacing: 1px; font-variant-ligatures: none; }
.mark [class^="s-"] { text-shadow: -1px -1px 0 var(--ink), 0 -1px 0 var(--ink), 1px -1px 0 var(--ink), -1px 0 0 var(--ink), 1px 0 0 var(--ink), -1px 1px 0 var(--ink), 0 1px 0 var(--ink), 1px 1px 0 var(--ink), 2px 2px 0 var(--ink); }
.s-blue { color: var(--blue); } .s-yellow { color: var(--yellow); } .s-red { color: var(--red); } .s-green { color: var(--green); }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.nose { display: inline-block; margin: 0 0.04em; width: 0.6em; height: 0.6em; overflow: hidden; color: transparent; border: 2px solid var(--ink); border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffffff 0 0.07em, transparent 0.08em), var(--red); }
.small { font-size: 11px; color: var(--muted); }
.box { margin: 16px auto 0; border: 2px solid var(--blue); box-shadow: 3px 3px 0 var(--blue); max-width: 560px; text-align: left; }
h1 { margin: 0; background: var(--blue); color: #ffffff; font-size: 13px; padding: 2px 6px; font-variant: small-caps; letter-spacing: 0.04em; border-bottom: 2px solid var(--blue); }
.box > div { padding: 4px 12px; }
a { color: var(--link); text-decoration: underline; }
a:visited { color: var(--visited); }
a.button, a.button:visited { display: inline-block; color: var(--ink); background: var(--yellow); border: 2px solid var(--blue); border-radius: 999px; box-shadow: 2px 2px 0 var(--blue); padding: 3px 14px; font-weight: bold; text-decoration: none; }
a.button:hover { text-decoration: underline; }
a.button:active { box-shadow: none; transform: translate(2px, 2px); }
:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
@media (max-width: 380px) { .mark { font-size: 32px; } .row { column-gap: 12px; } }
</style>
</head>
<body>
<header class="sign row"><div class="mark"><span class="sr">BoxOfficeBozo</span><span aria-hidden="true">${SIGN_NAME}</span></div><img class="clown" src="/img/clown.gif" alt="" width="57" height="49"></header>
<main class="box"><h1>&raquo; ${title}</h1><div>${body}</div></main>
</body>
</html>
`
  return new Response(html, {
    status,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': NO_STORE,
      'X-Robots-Tag': 'noindex, nofollow',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
      'Referrer-Policy': 'same-origin',
    },
  })
}
