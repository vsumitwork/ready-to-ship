<p align="center">
  <img src="assets/logo.svg" width="180" alt="Ready to Ship logo: a small boat whose sail is a green shield with a check mark, on a starry night sea">
</p>

<h1 align="center">Ready to Ship</h1>

<p align="center"><em>Dedicated to every app that worked perfectly in the demo.</em></p>

<p align="center">
  <strong>Claude says it's done. Ship Check says what's missing.</strong><br>
  Three skills for Claude Code that find where your app breaks, what can be hacked and what still looks
  unfinished, before anyone else finds it for you.
</p>

<p align="center">
  <a href="https://github.com/vsumitwork/ready-to-ship/actions/workflows/test.yml"><img alt="self-test" src="https://github.com/vsumitwork/ready-to-ship/actions/workflows/test.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="license MIT" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3776ab">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-d97757">
  <img alt="attack checklist: 35 rows" src="https://img.shields.io/badge/attack%20checklist-35%20rows-f87171">
  <img alt="no dependencies" src="https://img.shields.io/badge/dependencies-none-4ade80">
</p>

```
/plugin marketplace add vsumitwork/ready-to-ship
/plugin install ship-check@ready-to-ship
```

<p align="center">Then tell Claude: <strong>"is this ready to ship?"</strong> Or say nothing: it checks without being asked.</p>

<p align="center">
  <img src="assets/demo.svg" width="860" alt="ship-check says NOT READY on a quickly built app (no security tests, no release tests, 8 design problems, no start script), then READY on the example app after its 114 tests pass">
</p>

## What it checks

| | Area | The question |
|---|---|---|
| 🛡️ | **Security** | Does it have attack tests? A 35-row checklist: XSS, IDOR, CSRF, SSRF, open redirects, session theft, upload bombs, password guessing, run-up bills and more. Each attack becomes a test that passes only when the attack *fails* |
| 💥 | **Release** | Where does it break? Empty states, invalid input, interrupted flows, double clicks, stale pages, a database that's down |
| 🎨 | **Design** | Do the pages pass 13 mechanical polish rules? Focus rings, sideways scroll, `100vh` on phones, mixed greys, thin small text, black shadows on colour |
| 🔑 | **Hygiene** | Are secrets or databases in git, now *or in history*? Key-shaped strings in the code? A token in the remote URL? |
| 📦 | **Package** | Is there a README and a one-click start for the next person? |

It's a plain Python script: seconds to run, no extra agents, nothing sent anywhere. **It only says READY after
your tests have actually run and passed**, because a test file that exists is not a test that passes.

## Install

**As a plugin:** the two lines at the top, typed into Claude Code.

**Or copy the skills** into your own skills folder:

```bash
git clone https://github.com/vsumitwork/ready-to-ship
cp -r ready-to-ship/skills/* ~/.claude/skills/                        # macOS / Linux
# Windows PowerShell:  Copy-Item -Recurse ready-to-ship\skills\* $HOME\.claude\skills\
```

Needs Python 3.9 or newer and git. The scripts use only the Python standard library.

## Use it

Tell Claude "ship it", "is it ready?" or "can this be hacked?". Or don't say anything: the skills ask to be used
whenever Claude builds something with a login, form, upload, API, database or paid API key. You can also run the
check yourself:

```bash
python <skills folder>/ship-check/ship_check.py <your project> --run-tests
```

| Flag | Meaning |
|---|---|
| `--run-tests` | Also run the project's own suites (pytest, `npm test`, `go test`). **Without it the best verdict is "LOOKS READY, NOT VERIFIED"**, because a test file that exists is not a test that passes |
| `--internal` | Pages behind a login, never shared as links: skip the link-preview-card rule |
| `--json` | Machine-readable output. Exit code 0 = ready, 2 = something missing or to fix |

## The three skills

| Skill | What it is |
|---|---|
| **ship-check** | The one command above. It holds no rules itself: it runs the checkers and names the skill that fixes each gap |
| **attack-tests** | The 35-row attack checklist (XSS, IDOR, privilege escalation, CSRF, SSRF, session hijack, open redirect, upload bombs, password lockout, bill run-ups, timing leaks and more), a test-client table per stack, and the **release test**: 6 areas, with findings reported as SCENARIO -> EXPECTED -> ACTUAL -> RISK -> TEST and P0/P1/P2 |
| **design-polish** | 17 finish rules for any frontend, with an offline checker for the 13 mechanical ones |

**Stacks it recognises as "serves HTTP":** Flask, FastAPI/Starlette, Django, aiohttp/Tornado, Express, Fastify, Koa,
Hono, NestJS, Next.js (route handlers, API routes, server actions), SvelteKit, Remix, Cloudflare Workers,
Deno/Supabase functions, Go (net/http, Gin, Echo, Fiber) and Apps Script web apps. Words like `password` or
`session` don't count on their own, because every script that logs in somewhere contains them, and an alarm
that always fires is not an alarm.

## Watch it work, and watch it fail

- [`examples/flask-minimal/`](examples/flask-minimal/) is a small Flask + SQLite app (login, form, upload, list,
  export, admin) with **114 tests written from the checklists**: all 35 attack rows, all 6 release areas and the
  polish rules. Copy its test files as your starting point. Writing them found two real bugs in the app; its
  README lists both. To check the tests themselves, the app was broken on purpose in 20 different ways, and the
  suite went red every time.
- [`examples/flask-minimal-broken/`](examples/flask-minimal-broken/) is the kind of app a quick prompt produces.
  ship-check says **NOT READY**: no attack tests, no release tests, design problems and no start script. A safety check you have only ever seen pass proves nothing, so
  run this one first.

## Cost

| | Time | Agents |
|---|---|---|
| ship-check without tests | about 5 seconds | none: a plain script |
| ship-check `--run-tests` | your suite's time (example app: about 10 s; a real 250-test Flask app: about 2 min) | none |
| Writing the three suites for a new small app, starting from the example | roughly 30 to 60 minutes, once | your normal session |
| A full multi-agent security audit (optional, below) | most of a working session | 34, measured on one medium-sized app |

These skills are the cheap default. For something public-facing with real customer data or payments, also
consider a full audit with Cloudflare's [`security-audit`](https://github.com/cloudflare/security-audit-skill)
skill. Rows 27-35 of the checklist are what that kind of audit found after the first 26 rows had already passed.

## Works with (optional, not included)

- [`unslop-anything`](https://github.com/erkamyaman/unslop-anything) (MIT) finds AI-template looks in UI. If it's
  installed next to these skills (or `UNSLOP_DETECT` points to its `detect.js`) and Node is available, ship-check
  runs it too. If not, ship-check says it skipped that check and carries on.
- Cloudflare [`security-audit`](https://github.com/cloudflare/security-audit-skill) (MIT): the deep audit above.

Both are linked here, not copied. Install them from their own repositories.

## What it does not do

- **A clean scan is not a clean bill of health.** ship-check checks that the safety work exists and passes. It
  doesn't attack a running app, and it doesn't read your logic looking for new kinds of holes. Your tests do
  that, and they are only as good as what they try.
- It doesn't probe anything live and sends nothing over the network.
- The design checker reads CSS files and `<style>` blocks. It can't see styles set by JavaScript, utility classes
  (Tailwind and similar) or computed layout.
- It doesn't check "before it goes live" steps such as what your host actually publishes, scheduled CI jobs,
  public vs private, or where personal data ends up. The ship-check skill lists them for Claude to walk through
  with you.

## Self-tests

```bash
pip install -r requirements-dev.txt
python -m pytest                     # 40 tests: every ship-check alarm and every polish rule is made to fire
```

CI runs them on Linux, Windows and macOS for every push. There's no scheduled job.

## Credits

This was put together from other people's ideas and tools. Each one is credited for what it actually contributed.
The checklists are our own wording, and the code and tests are our own; nothing below is copied into this repository.

| Who | What they gave this project |
|---|---|
| **Nick** ([@ai.with.ni](https://www.instagram.com/ai.with.ni/)), "How I can hack your vibe-coded app" ([video](https://www.instagram.com/reel/DhAVxmdSWy_/)) | The first 15 attacks, which became the core of the 35-row checklist |
| **Will** ([@aibro.md](https://www.instagram.com/aibro.md/)), "18 security holes in vibe-coded apps" ([video](https://www.instagram.com/reel/DhCNTeaS4_g/)) | 18 more holes, merged into the same checklist |
| **Charles Liu** ([@charles.unemployed](https://www.instagram.com/charles.unemployed/)), "17 Design Polish Tips to Give Claude (before you publish)" ([video](https://www.instagram.com/reel/Dg2mDu4Rx75/)) | The 17 design-polish rules. The checker for 13 of them is ours |
| The **"Brutal Release Test"** post (author unknown to us: [open an issue](https://github.com/vsumitwork/ready-to-ship/issues) and we will add your name) | The release test: its 6 areas, the SCENARIO -> EXPECTED -> ACTUAL -> RISK -> TEST format, P0/P1/P2, and "find where it breaks, label what you couldn't verify" |
| **Cloudflare**, [security-audit skill](https://github.com/cloudflare/security-audit-skill) (MIT) | Checklist rows 27-35: what its full audit found on a real app after rows 1-26 had passed |
| **erkamyaman**, [unslop-anything](https://github.com/erkamyaman/unslop-anything) (MIT) | The optional template-look check that ship-check runs if you have it installed. Linked, not included |
| [Flask](https://flask.palletsprojects.com/) (BSD-3-Clause) | The example app is built on it |
| Anthropic's [Claude Code](https://claude.com/claude-code) | Written and tested together with Claude (see the commit trailers) |

If you made one of these and would like the credit worded differently, or removed, open an issue.

## License

MIT. See [LICENSE](LICENSE). This is provided as is: issues and pull requests are welcome, but there's no promise
of support.
