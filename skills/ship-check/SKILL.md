---
name: ship-check
description: One command that says whether an app, tool, website, dashboard, API or bot is ready to ship, and lists what is missing - security attack tests, the release test (where it breaks), design polish, secrets in git, a README and a one-click start. Use when building anything other people will use or see; when the user says "ship it", "is it ready", "check everything", "make it secure", "can it be hacked", "I'm sharing this", "it's going live" or "before I deploy"; and after any change to something with a login, form, upload, API, database or paid API key. Run it without being asked - the point is that nobody has to remember.
---

# Ship check

One entry point. It holds no rules itself: it runs the checkers and names the skill that fixes each gap.

| Area | Rule | Fixed with |
|---|---|---|
| security | Anything that serves pages or an API has attack tests | `attack-tests` skill (35-row checklist) |
| release | ...and release tests: empty states, invalid input, interrupted flows, repeated actions, stale states, broken dependencies | `attack-tests` skill, section "The release test" |
| design | Pages pass the mechanical design-polish rules (and show no template looks, if `unslop-anything` is installed) | `design-polish` skill |
| hygiene | A git repo with a `.gitignore`; no `.env` / database / key file tracked now **or in history**; no key-shaped string in tracked code; no token in the remote URL | move secrets to `.env`, rotate anything that leaked |
| package | A README, and a one-click start: `start.bat` (Windows), `start.sh` / Makefile, `npm start`, or docker compose | write them for the next person |
| tests | With `--run-tests`: the project's suites ran and passed (pytest, `npm test`, `go test`) | |

## Run it

The script sits next to this file. When the skill loads, Claude Code shows this folder as the skill's base
directory. With a manual install it is `~/.claude/skills/ship-check/`.

```bash
python <this skill's folder>/ship_check.py <project folder> --run-tests
```

- `--run-tests` runs the project's own suites. **Without it the best verdict is "LOOKS READY, NOT VERIFIED"**,
  never READY: a test file that exists is not a test that passes.
- `--internal` for pages behind a login that are never shared as links (skips the link-preview-card rule).
  A page marked `noindex` is treated the same way automatically.
- `--json` for machine-readable output. Exit 0 = READY or LOOKS READY, 2 = something MISSING or to FIX.
- Python 3.9+, standard library only. Reads files and runs offline checkers; starts no server, sends nothing.

What it detects as "serves HTTP": Flask, FastAPI/Starlette, Django, aiohttp/Tornado, Express/Fastify/Koa/Hono/NestJS,
Node `http.createServer`, Next.js route handlers / API routes / server actions, SvelteKit endpoints, Remix actions,
Cloudflare Workers, Deno/Supabase functions, Go `net/http`/Gin/Echo/Fiber, and Apps Script web apps. Loose words such
as `password` or `session` deliberately do **not** count: every script that logs in somewhere has them, and an
alarm that always fires is not an alarm.

## How to use it

1. **While building** anything with a login, form, upload, API, database or paid key: run it as soon as the
   first page works, and write the missing suites then, not at the end. The example app in this plugin's
   repository (`examples/flask-minimal/tests/`) shows all three suites; copy their shape.
2. **Every new test must fail once on purpose.** Remove the fix, see it go red, put the fix back. A test that has
   never failed proves nothing.
3. **Before saying "done":** run with `--run-tests`, fix every FIX, write every MISSING, and tell the user the
   real test count. If something cannot be verified (needs the app live, a paid key, a phone), say so plainly
   instead of implying it passed.
4. **After any later change** to such a project: `--run-tests` again. It takes minutes, with no extra agents.
5. **Read the NOTE lines too.** They say which of the 35 checklist rows have no numbered test yet, and which
   release areas have no test named for them.

## Before it goes live (not checked by the script)

- Check what will actually be published, not the plan: list the pushed tree
  (`git ls-tree -r --name-only HEAD` or the host's file list) and look for `.env`, keys, databases, exports.
- CI workflow files with a schedule start running the moment they are pushed: read them first.
- Public or private repository: decide it out loud.
- Personal data: does it collect emails or leads, and where do they end up?
- If real people will use it at once, run a small load test and read the error count first.

## What this is not

A clean ship-check is not a clean bill of health. It checks that the safety work **exists and passes**; it does
not probe a running app or read your logic for new kinds of holes. For something public-facing with real customer
data or payments, also consider a full security audit such as Cloudflare's `security-audit` skill
(github.com/cloudflare/security-audit-skill). It is much deeper and much more expensive: a full run on one
medium-sized Flask app used 34 agents and most of a working session. These checklists carry the lessons of
such an audit (attack-tests rows 27-35), so they are the cheap default.

## Measured cost

Checks without tests: about 5 seconds. With `--run-tests`: as long as your suite takes. The example app's 114
tests take about 10 seconds; a real 250-test Flask app took about 2 minutes. Writing the three suites for a new
small app with the example as a template: roughly 30 to 60 minutes, once.
