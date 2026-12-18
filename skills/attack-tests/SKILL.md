---
name: attack-tests
description: Write attack tests for any web app, tool, API, bot or dashboard, so it is safe before anyone else can reach it - a 35-row checklist where each attack becomes a test that passes only when the attack FAILS - plus the release test (where it breaks - empty states, invalid input, interrupted flows, repeated actions, stale states, broken dependencies). Use when building or shipping anything with a login, a form, an upload, an API, a database, a paid API key or user data; when the user says "ship it", "I'm sharing this", "it's going live", "security", "can it be hacked", "attack tests", "release test" or "where does it break"; or when a security article lists new tricks to check.
---

# Attack tests

Every app with a login, form, upload, API, database or paid key gets these while it is being built, not
because someone remembered to ask. The checklist started from two short videos on hacking vibe-coded apps
(Nick, @ai.with.ni, "How I can hack your vibe-coded app", 15 tricks; Will, @aibro.md, "18 security holes in
vibe-coded apps"), then grew with what real security passes found in an app that already "looked secure"
(rows 27-35 come from a run of Cloudflare's security-audit skill). The rows and wording are our own.

**Reference implementation:** `examples/flask-minimal/` in this plugin's repository: a small Flask + SQLite app
with `tests/test_attacks.py` (one numbered test per row, all 35), `tests/test_release.py` (the release test below)
and a README findings table. Copy its shape: one test per attack, the row number in the test name
(`test_03_idor_...`, or `it("03 idor ...")` in JavaScript), so `ship-check` can count which rows are covered.

## How to write them

1. **A test passes when the attack fails.** Do the attack for real against the app: its test client, real routes,
   a real database in a temp folder. Do not mock the check under test.
2. **Make each new test fail once on purpose:** remove the fix, see it go red, put it back. A test that has never
   failed proves nothing.
3. Skip an attack only when the thing it needs does not exist (no AI, no webhooks, no payments), and write
   that as a test too (for example "no webhook route exists"), so adding one later trips it.
4. Prefer walking the app to listing URLs: iterate the router (`app.url_map`, Express's router stack, the
   Next.js `app/` folder) so a route added next month is covered without anyone remembering.
5. Fix what fails, then put the count and the list of real fixes in the README.

## Test clients by stack

| Stack | Drive the real app with | Walk every route with |
|---|---|---|
| Flask | `app.test_client()` (set `client.environ_base["REMOTE_ADDR"]` per test for IP rules) | `app.url_map.iter_rules()` |
| FastAPI / Starlette | `fastapi.testclient.TestClient(app)` | `app.routes` |
| Django | `django.test.Client` | `get_resolver().url_patterns` |
| Express / Fastify / Koa / Hono | `supertest(app)`; Hono / Fastify: `app.request()` / `app.inject()` | the router stack, or a list kept next to the tests and checked against it |
| Next.js / SvelteKit / Remix | run the dev or built server in the test setup and use `fetch`; or call the route handler with a `Request` | glob `app/**/route.ts`, `pages/api/**`, `src/routes/**/+server.ts` |
| Cloudflare Workers | `unstable_dev` / `SELF.fetch` in the Workers Vitest pool | the router table |

## The checklist

| # | Attack | Test that proves it fails |
|---|---|---|
| 1 | Script in a name / any text field (XSS) | Save `<script>` + `<img onerror>` in every text field, open every page that shows it: escaped. CSP header has no `unsafe-inline` for scripts |
| 2 | Formula in an exported cell | Text starting `= + - @` is defused in every Excel/CSV export |
| 3 | Change the ID in the URL (IDOR) | User A opens/edits/deletes User B's records by number: refused or 404 |
| 4 | Type /admin, call admin APIs | Every admin page and action refused for each lower role, checked on the server |
| 5 | Signed out | Walk EVERY route signed out (GET + POST): login page or refusal, no data in the body |
| 6 | Make myself admin | Sign-up/setup cannot pick a role; setup closes after the first admin; no role can raise its own role, add an admin or reset an admin's password |
| 7 | Mass assignment | Post extra fields (`role`, `owner_id`, `created_by`, `price`, `is_admin`): ignored |
| 8 | Edit the price / amount | Anything money-like is worked out on the server, never trusted from the form |
| 9 | Do it 100 times | Same coupon/upload/record cannot be applied twice (double click, two tabs); limits cannot be dodged |
| 10 | Impossible numbers | -1, 0, `1e9999`, NaN, huge, out-of-range, impossible dates: refused, not coerced |
| 11 | Guess the password / code | Lockout per account AND per IP; passwords hashed (never plain, never fast hashes) |
| 12 | SQL injection / read the whole table | SQL typed into every filter, search and sort does nothing; DB file not downloadable |
| 13 | Secrets in git / in the browser | `.env`, keys, DBs never tracked (check all of history); no key or secret in any page or JS |
| 14 | File uploads | Only the real file type (check content, not extension); size cap; zip bomb, XML bomb, row cap |
| 15 | Run up the bill | Every paid API (LLM, SEO data, maps, email, SMS) has a per-person daily cap and no repeat-call loophole |
| 16 | CSRF | Every state-changing request needs a token; logout is POST |
| 17 | SSRF | Any "fetch this URL" feature refuses localhost, private ranges, 169.254.169.254, AND is pinned to the vetted IP at connect time (DNS rebinding) |
| 18 | Misconfigured CORS | A request with `Origin: https://evil.test` gets no `Access-Control-Allow-Origin` (unless a CORS allow-list is a real requirement) |
| 19 | Remote code execution | Scan the source: no `eval`/`exec`/`pickle`/`yaml.load`/`shell=True`/`os.system`/template-from-user-text |
| 20 | Session hijacking | A copied cookie dies at Log out and at password change; cookie HttpOnly + SameSite (+ Secure on https). Signed-cookie frameworks (Flask, Express cookie-session) need a server-side session record for this - Flask's default does NOT |
| 21 | Authentication bypass | Forged, edited, wrongly-signed and old-format cookies refused; switched-off users out at once |
| 22 | Open redirect | `next=` / `back=` cannot send anyone to another site (`//evil`, `/\evil`, `%5c`, `/%2f`) |
| 23 | Public storage | Uploads, backups, config, `.git`, source files never served (try `../` and encoded forms) |
| 24 | Unverified webhooks | Every webhook checks the sender's signature; replays refused |
| 25 | Prompt injection / AI permissions | If there is an LLM: user text cannot change its instructions, reach other users' data, or call tools beyond what that user may do; cap its spend (15) |
| 26 | Errors and headers | Error pages show no code or stack; `X-Frame-Options`/`frame-ancestors`, `nosniff`, `Cache-Control: no-store` on private pages; app listens on 127.0.0.1 unless it must not |

### What a full audit found that rows 1-26 missed

A full multi-agent security audit was run once on a real Flask app after its 79 checklist tests passed. It found
18 more issues: 0 high and 5 medium. Their **shapes** repeat in every app, so they are rows now, and the full audit does not need
re-running for each app:

| # | Attack | Test that proves it fails |
|---|---|---|
| 27 | Side door around a limit | A view/download/rate limit applies on EVERY page that shows the protected data, not just the main list: forms with a picker, suggestions, search-as-you-type, previews, "add" pages. Grep every query on the protected table and check each one counts |
| 28 | Lock out a victim | A per-account lockout keyed only on the account lets a stranger lock anyone out (Admin too). Key it on account + IP, with a much higher per-account ceiling across all IPs |
| 29 | Parse before the cap | Upload/body caps apply WHILE reading, not after: columns, rows, nesting, decompressed size. A 1 MB header row of commas took 4.5 min and GBs before a 60k-row cap fired |
| 30 | Demo or default logins | Any published/demo/default account stops working by itself once real data exists, not only when someone remembers to run a clean-up |
| 31 | Switched off, switched on | Deactivating a user deletes their server-side sessions, so re-activating later does not revive an old (copied) cookie. Same for role removal if roles live in the session |
| 32 | Check-then-act on caps | A cap checked before a slow call and recorded after it can be passed by parallel requests (about one per server thread). Fix with a lock or a reservation when the cap guards money; otherwise document it |
| 33 | Account enumeration by timing | Unknown accounts run the same password-hash work (dummy hash) |
| 34 | Long-number overflow | A digit string with no length limit becomes `inf` in a float (`'1'*400`): cap the digits, not just the format |
| 35 | One bad item stops the batch | Background/batch jobs (link checkers, importers, mailers) catch per-item errors so one odd input cannot stop the run |

## The release test

Security is one half; the other is "where does it break". This section follows the "Brutal Release Test" post
(author unknown to us): its six areas, its finding format and its P0/P1/P2 scale. Before shipping, write tests in six areas, one scenario
per test, the area in the test name (`test_empty_...`, `test_invalid_...`) and EXPECTED in the docstring:

1. **Empty states** - fresh install, zero data, every page and every empty download per role; deleted records -> 404, not 500.
2. **Invalid input** - wrong formats, out of range, huge text (100k characters), odd query strings (`page=-1`, `from=abc`).
3. **Interrupted flows** - abandoned multi-step flows, a save that breaks half way (all-or-nothing transaction), external API timeouts.
4. **Repeated actions** - every save button twice, two clicks at the same instant (unique constraint + friendly message), F5 after save (POST -> redirect).
5. **Stale states** - role changed / record or option switched off while a page is open; sign-in expired on an open form.
6. **Broken dependencies** - database locked, external API down, backup folder unwritable, one bad item in a batch: a plain page that says nothing was saved, never a stack trace or a bare "Internal Server Error".

Report each finding as **SCENARIO -> EXPECTED -> ACTUAL -> RISK -> TEST** with **P0** block release /
**P1** fix before release / **P2** accept with a reason, in the README. Run what can run; label what could not
be verified (a power cut, an offline browser) instead of implying it passed.

## The deep audit: not by default

A full multi-agent security audit (for example Cloudflare's `security-audit` skill, MIT,
github.com/cloudflare/security-audit-skill) is far deeper than this checklist and far more expensive: one full
run on a medium-sized Flask app took 34 agents and most of a working session. Rows 27-35 are its lessons, so the
default for every app is this checklist + the release test. Offer the full audit (in one line, with the cost)
for something public-facing with real customer data or payments. Its review of a single change uses 1 agent
and is cheap.

## Check that the alarms work

`ship-check` (the companion skill) reports whether these suites exist, which rows are numbered, and whether they
pass. Before trusting it on your own projects, watch it fail once: run it on `examples/flask-minimal-broken/`.
