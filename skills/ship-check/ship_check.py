"""ship-check: one command that says whether a project is ready to ship, and lists what is missing.

    python ship_check.py <project folder> [--run-tests] [--internal] [--json]

It reads files and runs only offline checkers (design-polish, unslop-anything if installed, git).
It starts no server and sends nothing over the network.

  --run-tests  also runs the project's own test suites (pytest / npm test / go test) and reports the
               result. Without it the verdict can be "LOOKS READY, NOT VERIFIED", never "READY":
               a test file that exists is not a test that passes.
  --internal   pages behind a login that are never shared as links (skips the link-preview-card rule).
  --json       machine-readable output.

Exit 0 = READY (or LOOKS READY when tests were not run), 2 = something MISSING or to FIX, 1 = usage error.
Python standard library only.

Areas:
  security  serves HTTP? then attack tests must exist (attack-tests skill, 35-row checklist)
  release   serves HTTP? then release tests must exist (attack-tests skill, 6 areas)
  design    has pages? then design-polish is clean, and unslop-anything if it is installed
  hygiene   git repo, .gitignore, no secrets / databases tracked now OR in history, no keys in code,
            no token in the remote URL
  package   a README and a one-click start (start.bat / start.sh / Makefile / npm start / compose)
  tests     with --run-tests: the suites ran and passed
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKIP = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache", "dist", "build", ".next",
        ".nuxt", ".svelte-kit", "out", "coverage", "vendor", "site-packages", "data", "backups", "uploads",
        ".cache", ".turbo", ".vercel", ".wrangler"}
CODE = {".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".jsx", ".tsx", ".gs", ".go"}
PAGES = {".html", ".htm", ".jinja", ".j2", ".css", ".scss", ".jsx", ".tsx", ".vue", ".svelte"}
CHECKLIST_ROWS = 35
RELEASE_AREAS = {"empty": r"empty|fresh|zero", "invalid": r"invalid|huge|bad_input|odd",
                 "interrupted": r"interrupt|abandon|half|timeout", "repeated": r"repeat|twice|double|refresh",
                 "stale": r"stale|while_open|mid_form|expired", "broken": r"broken|down|locked|unwritable|fail"}

# Only real server code counts. Loose words ("password", "session", "auth") match every script that logs
# in somewhere, and an alarm that always fires is not an alarm.
# (label, code pattern, path pattern or None)
SERVERS = [
    ("Flask", r"\bfrom\s+flask\s+import|\bimport\s+flask\b|\bFlask\s*\(\s*__name__", None),
    ("FastAPI / Starlette", r"\bFastAPI\s*\(|\bStarlette\s*\(|\bfrom\s+fastapi\s+import", None),
    ("Django", r"^\s*urlpatterns\s*=", None),
    ("Python web route", r"@(app|bp|router|api)\.(route|get|post|put|patch|delete)\s*\(", None),
    ("aiohttp / Tornado / http.server", r"\bweb\.Application\s*\(|tornado\.web\.Application|"
                                        r"\b(ThreadingHTTPServer|HTTPServer)\s*\(", None),
    ("Express / Fastify / Koa / Hono / NestJS",
     r"""(require\s*\(\s*|from\s+)['"](express|fastify|koa|hono|@hono/[\w-]+|@nestjs/(core|common))['"]""", None),
    ("Node http server", r"\bhttps?\.createServer\s*\(", None),
    ("Next.js route handler", r"^\s*export\s+(async\s+)?(function\s+|const\s+)(GET|POST|PUT|PATCH|DELETE)\b",
     r"(^|/)route\.(js|ts|mjs)$"),
    ("Next.js API route", r"export\s+default", r"(^|/)pages/api/"),
    ("Server action", r"""^\s*['"]use server['"]""", None),
    ("SvelteKit endpoint / action", r"export\s+(const|async\s+function|function)\s+(GET|POST|PUT|PATCH|DELETE|actions)\b",
     r"(^|/)\+(server|page\.server)\.(js|ts)$"),
    ("Remix / React Router action", r"^\s*export\s+(async\s+function|const)\s+action\b", None),
    ("Cloudflare Worker", r"\basync\s+fetch\s*\(\s*(request|req)\b", None),
    ("Deno / Supabase function", r"\bDeno\.serve\s*\(", None),
    ("Apps Script web app", r"\bfunction\s+do(Get|Post)\s*\(", None),
    ("Go HTTP server", r"\bhttp\.(HandleFunc|ListenAndServe)\s*\(|\bgin\.(Default|New)\s*\(\)|\becho\.New\s*\(\)|"
                       r"\bfiber\.New\s*\(", None),
]
SERVERS = [(label, re.compile(code, re.M), re.compile(path) if path else None) for label, code, path in SERVERS]

TESTISH = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]*$|_test\.\w+$|\.(test|spec)\.\w+$", re.I)
TEST_FN = re.compile(r"^\s*(?:async\s+)?def\s+test_|^\s*(?:it|test)(?:\.\w+)?\s*\(|^func\s+Test\w*\s*\(|"
                     r"(?<![\w.])check\s*\(", re.M)
RISKY = re.compile(r"(^|/)(\.env(\..*)?|cookies\.json|credentials\.json|service[-_]account.*\.json|id_rsa|id_ed25519|"
                   r".*\.(db|sqlite3?|key|pem|p12|pfx|keystore)|.*leads.*\.(csv|xlsx)|rootkey.*|scraped_.*)$", re.I)
ENV_OK = re.compile(r"\.env\.(example|sample|template|dist)$", re.I)
# Shapes of real keys. Only path:line is ever printed, never the value.
KEYS = (r"AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|gh[ousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,}|"
        r"sk-ant-[A-Za-z0-9_-]{30,}|sk-(proj-)?[A-Za-z0-9_-]{40,}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{20,}|"
        r"sk_live_[0-9A-Za-z]{24,}|-----BEGIN ([A-Z]+ )?PRIVATE KEY-----")


def skill_dir(name):
    """A sibling skill: the same plugin or skills folder first, then ~/.claude/skills."""
    for base in (HERE.parent, Path.home() / ".claude" / "skills"):
        if (base / name).is_dir():
            return base / name
    return None


def rel(root, f):
    return f.relative_to(root).as_posix()


def files(root, exts):
    for f in root.rglob("*"):
        if f.suffix.lower() in exts and f.is_file() and not ({p.lower() for p in f.relative_to(root).parts[:-1]} & SKIP):
            yield f


def read(f):
    try:
        return f.read_text("utf-8", errors="ignore")
    except OSError:
        return ""


def find_server(root):
    for f in files(root, CODE):
        r, text = rel(root, f), None
        for label, code, path in SERVERS:
            if path and not path.search(r):
                continue
            text = read(f) if text is None else text
            if code.search(text):
                return label, r
    return None


def test_files(root, name_pattern):
    found, n, text = [], 0, ""
    for f in files(root, CODE):
        r = rel(root, f)
        if TESTISH.search(r) and re.search(name_pattern, f.name, re.I):
            t = read(f)
            found.append(r)
            n += len(TEST_FN.findall(t))
            text += t + "\n"
    return found, n, text


def page_dirs(root):
    """Folders holding the pages, de-duplicated to the top-most."""
    dirs = sorted({f.parent for f in files(root, PAGES) if not TESTISH.search(rel(root, f))}, key=lambda p: len(p.parts))
    out = []
    for d in dirs:
        if not any(d == o or o in d.parents for o in out):
            out.append(d)
    return out


def summary(found, key):
    """'focus-ring (index.html:8), meta-preview x4 (index.html:3)': each rule once, with a count and its first place."""
    seen = {}
    for x in found:
        seen.setdefault(x[key], []).append(f"{Path(x['file']).name}:{x['line']}")
    return ", ".join(f"{rule}{f' x{len(at)}' if len(at) > 1 else ''} ({at[0]})" for rule, at in list(seen.items())[:6])


def git(root, *args):
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def project_python(root):
    for v in (".venv", "venv", "env"):
        for exe in ("Scripts/python.exe", "bin/python"):
            if (root / v / exe).is_file():
                return str(root / v / exe)
    return sys.executable


def runners(root):
    """(label, command) for each test suite the project has."""
    out = []
    if any(TESTISH.search(rel(root, f)) for f in files(root, {".py"})):
        out.append(("pytest", [project_python(root), "-m", "pytest", "-q", "-p", "no:cacheprovider"]))
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            script = (json.loads(read(pkg)).get("scripts") or {}).get("test", "")
        except ValueError:
            script = ""
        if script and "no test specified" not in script:
            out.append(("npm test", [shutil.which("npm") or "npm", "test", "--silent"]))
    if (root / "go.mod").is_file():
        out.append(("go test", [shutil.which("go") or "go", "test", "./..."]))
    return out


def run(root, internal=False, run_tests=False):
    rows = []   # (area, status, message); status OK / MISSING / FIX / NOTE

    def row(area, status, msg):
        rows.append((area, status, msg))

    # exposure
    server, pages = find_server(root), page_dirs(root)
    if server:
        row("exposure", "NOTE", f"serves pages or an API: {server[0]} ({server[1]})")
    elif pages:
        row("exposure", "NOTE", "static pages only (no server code found)")
    else:
        row("exposure", "NOTE", "no server and no pages found: security, release and design do not apply")

    # tests first, so the security / release rows can say whether they actually passed
    results = []
    if run_tests:
        for label, cmd in runners(root):
            try:
                r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=1800)
                last = (r.stdout.strip() or r.stderr.strip() or "no output").splitlines()[-1]
                results.append((label, r.returncode == 0, last))
            except (OSError, subprocess.TimeoutExpired) as e:
                results.append((label, None, f"could not run: {e.__class__.__name__}"))
    passed = bool(results) and all(ok for _l, ok, _m in results)

    # security + release
    unverified = False
    for area, pat, skill in (("security", r"attack|security|pentest", "the attack-tests skill (35-row checklist)"),
                             ("release", r"release", "the attack-tests skill, section 'The release test'")):
        found, n, text = test_files(root, pat)
        if found and n == 0:
            row(area, "MISSING", f"{', '.join(found)} holds no test functions")
        elif found:
            where = ", ".join(found)
            if passed:
                row(area, "OK", f"{n} test functions in {where}; the suite passed")
            elif results:
                row(area, "FIX", f"{n} test functions in {where}, but the suite did not pass (see 'tests')")
            else:
                unverified = True
                row(area, "NOTE", f"{n} test functions in {where}, NOT RUN (add --run-tests)")
            if area == "security":
                nums = {int(x) for x in re.findall(r"(?:def\s+test_|(?:it|test)\s*\(\s*['\"`])(?:a|row_?|#)?0?(\d{1,2})[_ :.-]",
                                                   text, re.I) if 1 <= int(x) <= CHECKLIST_ROWS}
                if not nums:
                    row(area, "NOTE", "tests are not numbered by checklist row (test_03_idor_...), so coverage "
                                      "of the 35 rows cannot be counted")
                elif len(nums) < CHECKLIST_ROWS:
                    gap = sorted(set(range(1, CHECKLIST_ROWS + 1)) - nums)
                    row(area, "NOTE", f"covers {len(nums)} of {CHECKLIST_ROWS} checklist rows; no test for rows "
                                      f"{', '.join(map(str, gap))} (one that does not apply gets a test proving it)")
            else:
                names = " ".join(a or b for a, b in
                                 re.findall(r"def\s+(test_\w+)|(?:it|test)\s*\(\s*['\"`]([^'\"`]+)", text)).lower()
                missing = [a for a, p in RELEASE_AREAS.items() if not re.search(p, names)]
                if missing:
                    row(area, "NOTE", f"no test named for these release areas: {', '.join(missing)}")
        elif server:
            row(area, "MISSING", f"no {area} tests. Write them with {skill}")

    # design
    if pages:
        polish = skill_dir("design-polish")
        if polish and (polish / "scripts" / "polish_check.py").is_file():
            sys.path.insert(0, str(polish / "scripts"))
            import polish_check
            found = polish_check.check(pages, internal)
            fix = [x for x in found if x["level"] == "fix"]
            if fix:
                row("design", "FIX", f"design-polish: {len(fix)} to fix: {summary(fix, 'rule')}")
            else:
                row("design", "OK", f"design-polish clean ({len(found)} minor)" if found else "design-polish clean")
        else:
            row("design", "MISSING", "design-polish skill not found next to ship-check or in ~/.claude/skills")
        unslop = os.environ.get("UNSLOP_DETECT") or (skill_dir("unslop-anything") or Path("-")) / "scripts" / "detect.js"
        if Path(unslop).is_file() and shutil.which("node"):
            r = subprocess.run(["node", str(unslop), "--platform", "web", "--json", *map(str, pages)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            try:
                found = json.loads(r.stdout or "")["findings"]
                bad = [x for x in found if x["severity"] in ("critical", "noticeable")]
                if bad:
                    row("design", "FIX", f"unslop: {len(bad)} noticeable: {summary(bad, 'rule')}")
                else:
                    row("design", "OK", f"unslop: 0 noticeable ({len(found)} taste notes; your design system wins)")
            except (ValueError, KeyError):
                row("design", "NOTE", "unslop-anything gave no readable result")
        else:
            row("design", "NOTE", "unslop-anything not installed (optional): template-look check skipped")
        if server and not test_files(root, r"polish")[0]:
            row("design", "NOTE", "no polish test yet, so a later change can undo the fixes (see the example "
                                  "app's tests/test_polish.py)")

    # hygiene
    top = git(root, "rev-parse", "--show-toplevel")
    if top is None:
        row("hygiene", "MISSING", "not a git repository: no history to roll back to, and secrets cannot be checked")
    else:
        bad = False
        if not (root / ".gitignore").exists() and not (Path(top.strip()) / ".gitignore").exists():
            row("hygiene", "MISSING", "no .gitignore (write it BEFORE the first commit)")
            bad = True
        tracked = (git(root, "ls-files") or "").splitlines()
        risky = [p for p in tracked if RISKY.search(p) and not ENV_OK.search(p)]
        if risky:
            row("hygiene", "FIX", f"tracked in git and probably secret or data: {', '.join(risky[:6])}")
            bad = True
        loose = [p for p in (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
                 if RISKY.search(p) and not ENV_OK.search(p)]
        if loose:
            row("hygiene", "FIX", f"not ignored, so the next `git add .` commits them: {', '.join(loose[:6])}")
            bad = True
        history = {p for p in (git(root, "log", "--all", "--name-only", "--pretty=format:", "--", ".") or "").splitlines()
                   if p and RISKY.search(p) and not ENV_OK.search(p)}
        gone = sorted(history - set(_toplevel_paths(root, risky)))
        if gone:
            row("hygiene", "FIX", f"deleted now but still in git history, readable by anyone with the repo: "
                                  f"{', '.join(gone[:6])}. Rotate the secret, then rewrite history or start fresh")
            bad = True
        hits = git(root, "grep", "-nIE", KEYS)
        if hits:
            where = sorted({":".join(h.split(":", 2)[:2]) for h in hits.splitlines() if h})
            row("hygiene", "FIX", f"something shaped like a real key is in tracked code: {', '.join(where[:6])} "
                                  "(move it to .env and rotate it)")
            bad = True
        if re.search(r"ghp_|github_pat_|gh[ousr]_|://[^/\s:@]+:[^/\s@]+@", git(root, "remote", "-v") or ""):
            row("hygiene", "FIX", "a token or password is written into the git remote URL")
            bad = True
        if not bad:
            row("hygiene", "OK", "no secrets or databases tracked, now or in history")

    # package
    if not (root / "README.md").exists():
        row("package", "MISSING", "no README.md for the next person (how to start it, what it needs)")
    if (server or pages) and not has_start(root):
        row("package", "MISSING", "no one-click start: start.bat (Windows), start.sh / Makefile, npm start, "
                                  "or docker compose")

    # tests
    if run_tests:
        if not results:
            row("tests", "NOTE", "no test suite found to run")
        for label, ok, last in results:
            row("tests", "OK" if ok else ("NOTE" if ok is None else "FIX"), f"{label}: {last}")

    todo = sum(s in ("MISSING", "FIX") for _a, s, _m in rows)
    if todo:
        verdict = f"NOT READY: {todo} item(s) above."
    elif unverified or (not run_tests and runners(root)):
        verdict = "LOOKS READY, NOT VERIFIED: the tests were not run. Re-run with --run-tests."
    else:
        verdict = "READY: nothing missing."
    return rows, verdict


def _toplevel_paths(root, tracked):
    """`git log` prints paths from the repo top; `ls-files` prints them from `root`. Bring both to the top."""
    prefix = (git(root, "rev-parse", "--show-prefix") or "").strip()
    return [prefix + p for p in tracked]


def has_start(root):
    names = [p.name.lower() for p in root.iterdir() if p.is_file()]
    if any(n.endswith((".bat", ".cmd", ".ps1", ".sh")) or n in ("makefile", "justfile", "procfile") or
           re.fullmatch(r"(docker-)?compose\.ya?ml", n) for n in names):
        return True
    try:
        scripts = json.loads(read(root / "package.json")).get("scripts") or {}
        return any(k in scripts for k in ("start", "dev", "serve"))
    except (ValueError, OSError):
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Is this project ready to ship?")
    ap.add_argument("project", nargs="?", default=".")
    ap.add_argument("--internal", action="store_true", help="pages behind a login: skip the link-preview-card rule")
    ap.add_argument("--run-tests", action="store_true", help="also run the project's test suites")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"Not a folder: {root}")
        return 1
    rows, verdict = run(root, a.internal, a.run_tests)
    if a.json:
        print(json.dumps({"project": str(root), "verdict": verdict,
                          "rows": [dict(zip(("area", "status", "message"), r)) for r in rows]}, indent=1))
    else:
        print(f"ship-check: {root.name}")
        for area, status, msg in rows:
            print(f"  {status:<8}{area:<10}{msg}")
        print(f"  {verdict}")
    return 2 if verdict.startswith("NOT READY") else 0


if __name__ == "__main__":
    sys.exit(main())
