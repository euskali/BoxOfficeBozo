# Members-only access plan (Discord)

**Goal:** only members of one Discord server (optionally, only those with one role) can load any part of boxofficebozo.com: pages, data tables, and the database engine. Everyone else gets a "members only" page with a **Log in with Discord** button. The site stores nothing about who logs in, and it costs nothing to run.

Status: steps 1 to 4 done; the cutover (PR 2) went live on December 3, 2026. Step 5 is checked except for the first unattended Monday run (December 7). Work through the steps in order; each ends in something checkable.

## Why the hosting has to change
- **GitHub Pages can't restrict access.** Privately published Pages sites need GitHub Enterprise Cloud, and even then they only admit members of the GitHub organization, not Discord members.
- **A gate in front of GitHub Pages would leak.** If Cloudflare proxied the domain and checked logins, GitHub would still serve the whole site to anyone who connects to GitHub's Pages servers directly and asks for boxofficebozo.com.
- **The deploy leaks too.** Each deploy uploads the built site, every data table included, as an Actions artifact that `actions/upload-pages-artifact` keeps for 1 day. In a public repository any signed-in GitHub user can download it.

So the site moves to Cloudflare: a **Worker with static assets** serves the same built files, and the Worker runs first on every request to check the login. The data stays static Parquet queried in the browser; the Worker only checks logins.

## How a visit works
1. Every request runs the Worker first.
2. **Public paths** (no login needed): `/auth/login`, `/auth/callback`, `/auth/logout`, `/favicon.ico`, `/img/clown.gif`, and `/robots.txt` (which disallows everything).
3. **Signed in** (a valid session cookie): the Worker hands the request to the static assets and marks the response `Cache-Control: private`, so no shared cache keeps a copy.
4. **Not signed in:** a page load is redirected to `/auth/login?next=<path>`, the "members only" page. Any other request (a data table, a script, the engine) gets a bare `401`.
5. **`/auth/login`:**
   - Sets a short-lived signed cookie holding a random `state`, a PKCE verifier and the `next` path, for 10 minutes.
   - Redirects to `https://discord.com/oauth2/authorize` with the one scope `guilds.members.read`. That scope covers the membership check, so the site never asks for the user's email or server list.
   - A visitor whose session cookie has expired gets `prompt=none`, so Discord sends them straight back without the consent screen. If Discord answers with an error instead, they get the consent screen.
6. **`/auth/callback`:**
   - Checks `state` against the cookie.
   - Trades the code for an access token at `https://discord.com/api/oauth2/token`, with the client secret and the PKCE verifier. Discord supports PKCE with S256, but its docs don't say it can be combined with a client secret. If step 3 shows it can't, the login uses `state` and the secret alone.
   - Asks Discord for the user's membership in the one server (`GET /users/@me/guilds/{guild}/member`), which also lists their roles.
   - Treats any answer other than 200 as "not a member", because Discord doesn't document its answer for non-members. It also treats `pending: true` the same way: a member who hasn't passed the server's membership screening yet.
   - Revokes the Discord token, since nothing else needs it.
   - Sends members back to `next` (same-site paths only) with a session cookie. Non-members get the "members only" page, with a note that their Discord account isn't in the server.
7. **Session cookie:** `bozo_session`, an expiry time signed with HMAC-SHA256 (Web Crypto). It is `HttpOnly; Secure; SameSite=Lax; Path=/`. No user ID, name, or anything else about the person is kept, in the cookie or anywhere else. Changing the signing key logs everyone out.
   - The cookie stays in the browser after the login inside it runs out, for up to 400 days, the longest a browser keeps one. That's how the Worker tells a returning member from a new visitor, and sends the member through Discord without the consent screen.
8. **`/auth/logout`:** clears the cookie.
9. **Not set up yet:** until the client ID, client secret, server ID and signing key are all set, every path except `robots.txt` answers 503 "not open yet". The first deploy can come before the secrets without opening anything.

The pages are `/auth/login` (the "members only" page) and `/auth/start` (sets the login cookie and goes to Discord). They follow `docs/DESIGN.md` (the Midway sign and box, Verdana, a yellow pill button) and are served by the Worker itself, so they work without the gated assets.

## The free plan's request limit, and caching
- **The limit:** because the Worker runs before every file, every request counts against the Workers free plan's 100,000 requests a day, which reset at midnight UTC. Past that, visitors get `429` errors until the reset. Nothing is charged; the free plan has no overage billing.
- **What a visit costs:** a first visit is about 25 requests, so the limit is roughly 4,000 first visits a day.
- **Caching so repeat visits cost almost nothing:**
  - Files whose names carry a content hash (`/assets/*`, the DuckDB extension, and `/data/*.parquet?v=<hash>`) are sent with `Cache-Control: private, max-age=31536000, immutable`. A returning member's browser reuses them without asking again, and a new build changes their names.
  - Only the page itself and `manifest.json` are checked every time.
- **If the site outgrows it:** Workers Paid ($5 a month) includes 10 million requests a month.

## Build changes
- **No more route pages.** `boffo_etl.route_pages` writes a copy of `index.html` for every film and person so that GitHub Pages answers 200 for deep links: 78,448 of the build's 78,486 files. That is far over the Workers free plan's limit on files per deployment, and it isn't needed there: with `not_found_handling = "single-page-application"`, Cloudflare serves the app for any path that isn't a file. `route_pages.py`, `spa-fallback.mjs` (the `404.html` copy) and their tests are removed; the build drops to about 40 files. Link previews for crawlers lose their per-page titles, which a members-only site can't offer anyway. In that mode a missing file also comes back as the app's page with 200, so the Worker turns an HTML answer for a path under `/data/`, `/assets/` or `/duckdb-extensions/` into a plain 404.
- **Compressed engine files.** DuckDB's two engine files are 35.9 MB (`duckdb-eh`) and 41.3 MB (`duckdb-mvp`), over the 25 MiB limit for one asset. A post-build script gzips them (about 8 MB each) and deletes the originals. The Worker answers a request for `/assets/<name>.wasm` with the `.wasm.gz` asset, labelled `Content-Type: application/wasm` and `Content-Encoding: gzip` and passed through as-is, so the browser unpacks it. If that turns out not to work, the fallback is a Cloudflare R2 bucket for the two engine files, served through the same Worker.
- **A build check** fails if any file in `site/dist` is over 25 MiB or the file count passes the plan's limit.
- `make site-dev` is unchanged: the local dev server has no login.

## Deploy changes
- **Deploy from the build job itself.** The pass that finishes (or the last pass) deploys as its final step, with Cloudflare's documented action `cloudflare/wrangler-action@v4`, instead of uploading an artifact for a separate deploy job. No Actions artifact holds the built site any more.
- The deploy step pins wrangler's version (4.170.0), so each deploy uses a known one without adding it to `npm ci`.
- Until the `CLOUDFLARE_ACCOUNT_ID` repository variable exists, the step is skipped, so merging PR 1 changes nothing live.
- The Cloudflare API token reaches only the deploy step. It sits in a `production` environment limited to `main`, and it has only the "Edit Cloudflare Workers" permission on this one account.
- Deploys still happen only on push to `main`, the daily schedule (Monday until Dec 2026), and by hand; PR CI never deploys.
- The `deploy` job and its Pages permissions are removed from `deploy.yml`.
- `workers.dev` and preview URLs are turned off in `wrangler.toml`. They have to be turned off there: a change made only in the dashboard is undone by the next deploy. Cloudflare's per-deployment URLs can't be turned off, but they reach the same Worker, which checks the login before anything else.

## `make pull-data`
It copies the live tables, so it needs a way past the login. The Worker accepts `Authorization: Bearer <PULL_TOKEN>` on `/data/*` only. `pull_data.py` sends `BOFFO_PULL_TOKEN` from the environment, and explains where to get it when it's missing.

## Configuration and secrets
| Name | Where | Secret | Set by |
|---|---|---|---|
| `DISCORD_CLIENT_ID` | `wrangler.toml` vars (`1577836955042062436`) | no: it's in every login link | committed |
| `SESSION_DAYS` | `wrangler.toml` vars (`7`) | no | committed |
| `DISCORD_GUILD_ID` | Worker secret | kept out of the repo, so the public repo doesn't name the server | you, in the Cloudflare dashboard |
| `DISCORD_ROLE_ID` (optional) | Worker secret | same | you |
| `DISCORD_CLIENT_SECRET` | Worker secret | yes | you |
| `SESSION_KEY` (32 random bytes) | Worker secret | yes | you |
| `PULL_TOKEN` | Worker secret, and your local environment | yes | you |
| `CLOUDFLARE_API_TOKEN` | GitHub secret in the `production` environment | yes | you, from Cloudflare's "Edit Cloudflare Workers" token template |
| `CLOUDFLARE_ACCOUNT_ID` | GitHub variable | no | you |

Secrets are typed into Cloudflare's and GitHub's own settings pages, never into a chat or a file in the repo. Worker secrets persist across deploys.

## Domain and DNS
- Today the apex records point at GitHub Pages, DNS only, and the CLAUDE.md rule says Cloudflare records are never proxied.
- After the move, `boxofficebozo.com` and `www` are **Worker custom domains**. Before anything else the Worker sends `www` and plain http to `https://boxofficebozo.com`, in one hop, so logins happen on the one address Discord knows and the `Secure` cookies stick. Cloudflare creates their records itself, pointing at the Worker, so their traffic goes through Cloudflare. The GitHub Pages records for those names are deleted first: Cloudflare refuses a custom domain on a name with a CNAME record, and its docs don't cover A records. Other records stay DNS only, and so does the rule for them.
- GitHub Pages is turned off in the repository settings. The GitHub domain-verification TXT record stays, so nobody else can claim the domain on GitHub Pages.
- The Wayback Machine holds one capture of the site, the home page on 2026-11-06, from before any data shipped. No data file is archived there.

## Steps
1. **Your setup (no code).**
   - Create a Discord application in the Discord Developer Portal (done 2026-12-02: "BoxOfficeBozo"). Under OAuth2, add the redirect URIs `https://boxofficebozo.com/auth/callback` and `https://beta.boxofficebozo.com/auth/callback`, and leave "Public Client" off. No bot is needed.
   - Create the Cloudflare API token and note the account ID.
   - Decide the open questions below.
2. **PR 1: the Worker and the build, on a test domain.**
   - Add the Worker (`site/worker/`), `wrangler.toml`, the engine compression, the file checks, and the deploy step. Remove the route pages.
   - Deploy to `beta.boxofficebozo.com` only, while GitHub Pages keeps serving the public site.
   - Worker unit tests (vitest) cover:
     - each auth path;
     - tampered, expired, and wrong-key cookies;
     - a bad `state`;
     - non-members, and members without the role;
     - the `next` redirect refusing other sites;
     - the bearer token reaching only `/data/*`;
     - the engine response headers;
     - every gated path refused without a cookie.
3. **Check on the test domain.**
   - You log in with Discord in the browser pane; your Discord password is yours to type.
   - Checked with curl and in the browser: without a cookie, every kind of path is refused (`/`, `/film/<id>`, `/data/*.parquet`, `/assets/*.wasm`, `/duckdb-extensions/...`). With one, every page works. Load size is unchanged, the console has no errors, and a repeat visit loads the hashed files from the browser cache.
   - Cloudflare's metrics show the Worker within the free plan's 10 ms of CPU time per request. Sending the engine through untouched (`encodeBody: "manual"`) should keep it there.
   - Whether PKCE works alongside the client secret, and what `prompt=none` does for someone who has never authorized.
4. **PR 2: cutover.**
   - Delete the GitHub Pages DNS records, attach the apex and `www` to the Worker, remove the test domain, and turn off GitHub Pages.
   - Remove the Pages deploy job and the artifact upload.
   - Update `CLAUDE.md` (hosting, deploy, DNS rule), `README.md`, `ROADMAP.md`, `DATA_NOTICE.md`, the About page's "how it's built" text, and `docs/DATA_SOURCES.md`'s note on where data is published.
   - The site is down for the few minutes between deleting the old records and attaching the domain.
5. **Check live.**
   - Every path refuses a visitor without a session.
   - GitHub's Pages servers no longer answer for the domain.
   - The next Monday run deploys by itself.

## Learned
- **PR 1, checked locally with `wrangler dev` (4.170.0) and the real built site (Dec 2026):**
  - **Main module exports:** the Workers runtime refuses a main module that exports anything besides handlers. Unit tests in Node can't catch that, so `worker/index.ts` re-exports only the default from `worker/gate.ts`, and a test checks it.
  - **Files and sizes:** the packaged site is 30 files and 27.3 MB.
  - **Engine files:** the gzipped engines are 7.7 MB (`duckdb-eh`, from 34.3 MB) and 8.8 MB (`duckdb-mvp`, from 39.4 MB). Served through the Worker with `Content-Encoding: gzip`, the eh engine unpacks to exactly its 35,913,747 bytes.
  - **Without a session:** page loads redirect to the login page, and files get 401.
  - **With a test session:** the Jaws page and the leaderboard run with no console errors.
  - **Repeat visits:** the browser reuses every hashed file and table without a request. Only `manifest.json` is checked again, with a 304.

- **Step 3, checked on beta.boxofficebozo.com (Dec 2026):**
  - **Refusals:** without a session, page loads go to the login page and every file (tables, engine, extension, scripts) gets 401.
  - **Login:** works end to end with a real member account. Discord accepts PKCE (S256) together with the client secret.
  - **With a session:** the pages run with no console errors; the engine arrives as `application/wasm` with `Content-Encoding: gzip`, and a repeat visit loads the hashed files from the browser cache.
  - **CPU time:** Cloudflare's metrics show a P99 of about 1.3 ms per request, far under the free plan's 10 ms.
  - **A third-party script:** the zone had Cloudflare's Real User Monitoring (Web Analytics) on, which injects `beacon.min.js` from `static.cloudflareinsights.com` into every proxied HTML page. That breaks the rule that visitors' browsers never call a third-party server, so it's turned off (Speed > Real user monitoring > Disable). Check it stays off after the cutover.
  - **HTML caching:** Cloudflare's edge sends HTML with `Cache-Control: no-cache, no-store, must-revalidate` and no ETag, whatever the Worker set. Pages are small, so it only costs a re-download.
  - **A flaky test:** a tampered-cookie test failed one run in 16, because a base64url signature's last character has two unused bits. The Worker now accepts only the exact spelling it wrote (PR #26).

- **Steps 4 and 5, the cutover (Dec 3 2026):**
  - **Order:**
    1. Deleted the nine GitHub Pages records (four A, four AAAA, the `www` CNAME). The TXT verification record stays.
    2. Attached the apex and `www` to the Worker in the dashboard (Workers > boxofficebozo > Domains). The site was down for the minute or two in between.
    3. Merged PR #28. Its `wrangler deploy` took over both domains from `wrangler.toml` and dropped `beta`, which now has no DNS records.
    4. Unpublished GitHub Pages and removed its custom domain.
  - **Stale DNS:** for a while after, a local DNS cache still handed out GitHub's addresses, which answered with GitHub's 404. Cloudflare's and Google's resolvers had the new records at once.
  - **Refusals, with curl against the live site:** without a session, page loads of `/`, `/film/<id>`, `/leaderboard?date=...`, `/data/*` and `/assets/*` redirect to `/auth/login?next=...`; the same paths fetched as files get 401. `robots.txt` (`Disallow: /`) and the login page answer 200.
  - **www:** every path gets a 301 to the same path and query on the bare domain.
  - **GitHub:** asked directly (`curl --resolve boxofficebozo.com:443:185.199.108.153`), GitHub's Pages servers return 404 for the domain, and `euskali.github.io/BoxOfficeBozo/` is 404 too.
  - **RUM:** no `beacon.min.js` on the live pages. Real User Monitoring stayed off.
  - **Plain http:** the zone doesn't force https ("Always Use HTTPS" is off), so `http://` requests reached the Worker. An http login would have sent Discord an `http://` callback, which isn't registered, and the `Secure` cookies don't stick on http. The Worker now redirects http to https itself, with `www` in the same hop (PR #29). `wrangler dev` on localhost keeps http.
  - **Login on the bare domain:** works end to end with a real member account. Discord asks a member to authorize again on the new address, even after authorizing on beta. With the session, the Jaws page and the leaderboard (as of Jan 7 1990, CPI-adjusted) load their tables with every request answered 200 by the site itself, no console errors, and nothing fetched from another server.

## Accept
- Without a valid session, every path on boxofficebozo.com redirects to the login page or returns 401, including the data tables and the engine files. Worker tests check it, and so does curl against the live site.
- A member of the server (with the role, if one is set) can log in with Discord and use every page. A non-member gets the "members only" page.
- GitHub Pages is off, and no Actions artifact contains the built site.
- The Monday run deploys to Cloudflare unattended.
- The site stores nothing about who logs in.
- A fresh clone passes `make setup && make test && make site-build`.

## Project rules this changes
- **ROADMAP ground rules:**
  - "public repo" stays, but the site is members-only.
  - "Static site: there's no server" becomes static files behind a small login Worker.
  - The non-goal "accounts" still holds: no accounts are created or stored; Discord does the login.
- **CLAUDE.md:** hosting, deploy, and the DNS-only rule for the two Worker domains.
- **Public Actions logs:** they stay public. They show counts and a few examples from the data checks (release IDs, titles, numbers). Making the repository private would hide them. GitHub Free includes 2,000 Actions minutes a month for private repositories, and a normal Monday run takes about 50.

## Open questions (defaults chosen; change anytime)
1. **Who gets in:** any member of the server, or only one role? Default: any member.
2. **How long a login lasts** before Discord is asked again. Default: 7 days. Someone who leaves the server keeps access until then. The re-check is a quick redirect if they're still signed in to Discord.
3. **Naming the server:** default is to keep the server and role IDs as Cloudflare secrets, out of the public repo.
4. **Discord link previews:** when a member pastes a link, Discord's preview shows only "BoxOfficeBozo: members only". Film names in previews could come later.
5. **Repository visibility:** default is to keep it public.
