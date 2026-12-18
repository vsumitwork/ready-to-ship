"""ship-check self-test. Every alarm is made to fire on a project built to trip it, and stays quiet on the
example app. Run from the repo root: python -m pytest   (needs git and Flask; Flask only for the READY test)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "ship-check" / "ship_check.py"
sys.path.insert(0, str(SCRIPT.parent))
import ship_check  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.test", "-c", "init.defaultBranch=main",
                    "-c", "core.autocrlf=false", *args], cwd=repo, check=True, capture_output=True)


def repo_from(tmp_path, example=None, commit=False):
    dest = tmp_path / "project"
    if example:
        shutil.copytree(ROOT / "examples" / example, dest,
                        ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "instance", "*.db"))
    else:
        dest.mkdir()
    git(dest, "init", "-q")
    git(dest, "add", "-A")
    if commit:
        git(dest, "commit", "-qm", "first")
    return dest


def check(path, *flags):
    out = subprocess.run([sys.executable, str(SCRIPT), str(path), "--json", *flags], capture_output=True, text=True,
                         encoding="utf-8", timeout=600)
    result = json.loads(out.stdout)
    result["exit"] = out.returncode
    result["status"] = {(r["area"], r["status"]) for r in result["rows"]}
    result["text"] = "\n".join(f"{r['area']} {r['status']} {r['message']}" for r in result["rows"])
    return result


def make_app(repo, extra_files=None):
    """A minimal Flask project with a README and a start script, so only the planted problem shows."""
    files = {"app.py": "from flask import Flask\napp = Flask(__name__)\n", "README.md": "# app\n",
             "start.sh": "python app.py\n", ".gitignore": "__pycache__/\n"}
    files.update(extra_files or {})
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")


# -- the example app is READY, the broken one is NOT ----------------------------------------------------

def test_example_app_is_ready_with_tests_run(tmp_path):
    pytest.importorskip("flask")
    r = check(repo_from(tmp_path, "flask-minimal"), "--run-tests")
    assert r["verdict"].startswith("READY"), r["text"]
    assert r["exit"] == 0
    assert ("security", "OK") in r["status"] and ("release", "OK") in r["status"] and ("tests", "OK") in r["status"]
    assert "passed" in r["text"]


def test_example_app_without_running_tests_is_not_called_ready(tmp_path):
    """A test file that exists is not a test that passes: without --run-tests the verdict must say so."""
    r = check(repo_from(tmp_path, "flask-minimal"))
    assert r["verdict"].startswith("LOOKS READY, NOT VERIFIED"), r["verdict"]
    assert "NOT RUN" in r["text"]


def test_broken_example_is_not_ready(tmp_path):
    r = check(repo_from(tmp_path, "flask-minimal-broken"))
    assert r["exit"] == 2 and r["verdict"].startswith("NOT READY")
    for expected in [("security", "MISSING"), ("release", "MISSING"), ("design", "FIX"), ("package", "MISSING")]:
        assert expected in r["status"], (expected, r["text"])
    assert "focus-ring" in r["text"] and "use-svh" in r["text"]


def test_failing_suite_is_a_fix(tmp_path):
    repo = repo_from(tmp_path)
    make_app(repo, {"tests/test_attacks.py": "def test_01_x():\n    assert False\n",
                    "tests/test_release.py": "def test_empty_x():\n    pass\n"})
    git(repo, "add", "-A")
    r = check(repo, "--run-tests")
    assert ("tests", "FIX") in r["status"] and ("security", "FIX") in r["status"], r["text"]
    assert r["exit"] == 2


def test_empty_test_file_does_not_count(tmp_path):
    repo = repo_from(tmp_path)
    make_app(repo, {"tests/test_attacks.py": "# TODO\n"})
    git(repo, "add", "-A")
    r = check(repo)
    assert ("security", "MISSING") in r["status"] and "holds no test functions" in r["text"]


def test_checklist_row_coverage_is_counted(tmp_path):
    repo = repo_from(tmp_path)
    make_app(repo, {"tests/test_attacks.py": "def test_01_xss():\n    pass\n\ndef test_03_idor():\n    pass\n",
                    "tests/test_release.py": "def test_empty_state():\n    pass\n"})
    git(repo, "add", "-A")
    r = check(repo)
    assert "covers 2 of 35 checklist rows" in r["text"] and "rows 2, 4, 5" in r["text"]
    assert "invalid, interrupted, repeated, stale, broken" in r["text"]


# -- hygiene alarms ----------------------------------------------------------------------------------

def test_tracked_env_and_token_in_remote_are_fix(tmp_path):
    """The two leaks the handoff names: a committed .env, and a token pasted into the remote URL."""
    repo = repo_from(tmp_path)
    make_app(repo, {".env": "API_KEY=not-a-real-key\n"})
    git(repo, "add", "-A")
    git(repo, "remote", "add", "origin", "https://ghp_" + "a" * 36 + "@github.com/someone/app.git")
    r = check(repo)
    assert r["exit"] == 2
    assert "tracked in git and probably secret or data: .env" in r["text"]
    assert "token or password is written into the git remote URL" in r["text"]


def test_env_that_is_not_ignored_is_fix(tmp_path):
    repo = repo_from(tmp_path)
    make_app(repo)
    git(repo, "add", "-A")
    (repo / ".env").write_text("API_KEY=x\n")
    (repo / "local.db").write_text("x")
    r = check(repo)
    assert "next `git add .` commits them: .env, local.db" in r["text"]


def test_env_example_is_allowed(tmp_path):
    repo = repo_from(tmp_path)
    make_app(repo, {".env.example": "API_KEY=\n"})
    git(repo, "add", "-A")
    assert ("hygiene", "OK") in check(repo)["status"]


def test_secret_deleted_but_still_in_history_is_fix(tmp_path):
    repo = repo_from(tmp_path)
    make_app(repo, {"config/prod.key": "secret\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "oops")
    git(repo, "rm", "-q", "config/prod.key")
    git(repo, "commit", "-qm", "remove key")
    r = check(repo)
    assert "still in git history" in r["text"] and "config/prod.key" in r["text"]


def test_key_shaped_string_in_code_is_fix_and_never_printed(tmp_path):
    repo = repo_from(tmp_path)
    fake = "AKIA" + "QWERTYUIOPASDFGH"            # built at run time so this file never holds a key shape
    make_app(repo, {"settings.py": f'AWS_KEY = "{fake}"\n'})
    git(repo, "add", "-A")
    r = check(repo)
    assert "shaped like a real key" in r["text"] and "settings.py:1" in r["text"]
    assert fake not in r["text"]


def test_not_a_git_repo_is_missing(tmp_path):
    make_app(tmp_path)
    r = check(tmp_path)
    assert ("hygiene", "MISSING") in r["status"] and "not a git repository" in r["text"]


def test_project_inside_a_bigger_repo_uses_its_gitignore(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text(".env\n")
    sub = tmp_path / "apps" / "one"
    sub.mkdir(parents=True)
    make_app(sub)
    (sub / ".gitignore").unlink()
    git(tmp_path, "add", "-A")
    assert ("hygiene", "OK") in check(sub)["status"]


# -- server detection: the stacks people actually ship ------------------------------------------------

@pytest.mark.parametrize("path,code,label", [
    ("app/api/users/route.ts", "export async function GET(req: Request) {\n  return Response.json([])\n}\n", "Next.js route handler"),
    ("pages/api/hello.js", "export default function handler(req, res) { res.json({}) }\n", "Next.js API route"),
    ("app/actions.ts", "'use server'\nexport async function save() {}\n", "Server action"),
    ("site/urls.py", "from django.urls import path\nurlpatterns = [path('', views.home)]\n", "Django"),
    ("main.py", "from fastapi import FastAPI\napp = FastAPI()\n", "FastAPI / Starlette"),
    ("server.mjs", "import express from 'express'\nconst app = express()\n", "Express / Fastify / Koa / Hono / NestJS"),
    ("src/index.ts", "import { Hono } from 'hono'\nconst app = new Hono()\n", "Express / Fastify / Koa / Hono / NestJS"),
    ("src/routes/api/+server.ts", "export async function POST({ request }) { return new Response() }\n", "SvelteKit endpoint / action"),
    ("worker.js", "export default { async fetch(request, env) { return new Response('x') } }\n", "Cloudflare Worker"),
    ("supabase/functions/x/index.ts", "Deno.serve(async (req) => new Response('x'))\n", "Deno / Supabase function"),
    ("main.go", "package main\nfunc main() { http.HandleFunc(\"/\", h) }\n", "Go HTTP server"),
    ("Code.gs", "function doPost(e) { return ContentService.createTextOutput('x') }\n", "Apps Script web app"),
])
def test_server_detection(tmp_path, path, code, label):
    f = tmp_path / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(code)
    assert ship_check.find_server(tmp_path) == (label, path)


@pytest.mark.parametrize("path,code", [
    ("scrape.py", "import requests\nsession = requests.Session()\nsession.post(url, data={'password': pw})\n"),
    ("cli.js", "const password = process.env.PASSWORD\nconsole.log('login')\n"),
    ("node_modules/express/index.js", "const app = require('express')()\n"),
    ("src/lib/route.ts", "export const config = {}\n"),
])
def test_loose_words_are_not_a_server(tmp_path, path, code):
    """Words like password / session / login are in every script that signs in somewhere; they are not a server."""
    f = tmp_path / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(code)
    assert ship_check.find_server(tmp_path) is None


def test_tests_found_in_js_layouts(tmp_path):
    make_app(tmp_path, {"src/__tests__/security.test.ts": "test('01 xss', () => {})\nit('03 idor', () => {})\n",
                        "src/lib/security.ts": "export const x = 1\n"})
    found, n, _ = ship_check.test_files(tmp_path, r"attack|security|pentest")
    assert found == ["src/__tests__/security.test.ts"] and n == 2


# -- packaging and the sibling-skill lookup -------------------------------------------------------------

def test_start_script_kinds(tmp_path):
    assert not ship_check.has_start(tmp_path)
    (tmp_path / "package.json").write_text('{"scripts": {"dev": "next dev"}}')
    assert ship_check.has_start(tmp_path)
    (tmp_path / "package.json").unlink()
    (tmp_path / "compose.yaml").write_text("services: {}\n")
    assert ship_check.has_start(tmp_path)


def test_design_polish_is_found_next_to_ship_check_without_home_install(tmp_path, monkeypatch):
    """A plugin install puts the skills in a cache folder, not ~/.claude/skills: the lookup must not need HOME."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert ship_check.skill_dir("design-polish") == ROOT / "skills" / "design-polish"


def test_example_carries_an_identical_copy_of_the_checker():
    """examples/flask-minimal/tools/polish_check.py must not drift from the skill's checker."""
    a = (ROOT / "skills" / "design-polish" / "scripts" / "polish_check.py").read_bytes().replace(b"\r\n", b"\n")
    b = (ROOT / "examples" / "flask-minimal" / "tools" / "polish_check.py").read_bytes().replace(b"\r\n", b"\n")
    assert a == b


def test_usage_error_exit_code(tmp_path):
    assert ship_check.main([str(tmp_path / "does-not-exist")]) == 1
