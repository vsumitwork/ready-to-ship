"""Attack tests: one per row of the attack-tests checklist (skills/attack-tests/SKILL.md), numbered by row.
Each test does the attack for real against the app and PASSES ONLY WHEN THE ATTACK FAILS.
A row that cannot apply here still gets a test that proves it does not apply, so adding the feature
later (a webhook, an AI call, a paid API) makes that test fail and someone writes the real one."""
import ast
import re
import sqlite3
import time
from pathlib import Path

import pytest

import app as appmod
from conftest import (APP_DIR, PASSWORD, add_expense, add_user, client_for, csrf, login, signed_in, sid_cookie,
                      upload)

SOURCE = (APP_DIR / "app.py").read_text(encoding="utf-8")
PAGES = [p.read_text(encoding="utf-8") for p in (APP_DIR / "templates").glob("*.html")] + \
        [p.read_text(encoding="utf-8") for p in (APP_DIR / "static").glob("*")]
IMPORTS = {(n.module or "") if isinstance(n, ast.ImportFrom) else a.name
           for n in ast.walk(ast.parse(SOURCE)) if isinstance(n, (ast.Import, ast.ImportFrom))
           for a in (n.names if isinstance(n, ast.Import) else [n])}
XSS = '<script>alert(1)</script><img src=x onerror=alert(1)>'


def ids(app, user_id):
    with sqlite3.connect(app.config["DATABASE"]) as con:
        return [r[0] for r in con.execute("SELECT id FROM expenses WHERE user_id = ?", (user_id,))]


def test_01_script_in_a_text_field_is_escaped(app):
    c, _ = signed_in(app)
    add_expense(c, description=XSS)
    html = c.get("/expenses").get_data(as_text=True)
    assert "<script>alert(1)" not in html and "<img src=x" not in html
    assert "&lt;script&gt;" in html
    html = c.get("/expenses", query_string={"q": XSS}).get_data(as_text=True)      # reflected in the search box too
    assert "<script>alert(1)" not in html
    csp = c.get("/expenses").headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp


def test_02_formula_in_an_exported_cell_is_defused(app):
    c, _ = signed_in(app)
    for i, text in enumerate(["=HYPERLINK(\"http://evil.test\")", "+1+1", "-2+3", "@SUM(A1)"]):
        add_expense(c, description=text, spent_on=f"2024-05-0{i + 1}")
    body = c.get("/expenses.csv").get_data(as_text=True)
    cells = [line.split(",")[0].strip('"') for line in body.splitlines()[1:]]
    assert len(cells) == 4 and all(cell.startswith("'") for cell in cells), cells


def test_03_someone_elses_record_by_id_is_refused(app):
    a, a_id = signed_in(app, "a@example.test")
    add_expense(a, description="A's secret lunch")
    b, _ = signed_in(app, "b@example.test", ip="10.0.0.2")
    target = ids(app, a_id)[0]
    assert b.post(f"/expenses/{target}/delete", data={"csrf_token": csrf(b)}).status_code == 404
    assert ids(app, a_id) == [target]
    assert "secret lunch" not in b.get("/expenses").get_data(as_text=True)
    assert "secret lunch" not in b.get("/expenses.csv").get_data(as_text=True)


def test_04_admin_pages_and_actions_refused_for_members(app):
    other = add_user(app, "other@example.test")
    c, _ = signed_in(app)
    token = csrf(c)
    assert c.get("/admin").status_code == 403
    assert c.post("/admin/users", data={"csrf_token": token, "email": "x@example.test",
                                        "password": "p" * 12, "role": "admin"}).status_code == 403
    assert c.post(f"/admin/users/{other}/active", data={"csrf_token": token, "active": "0"}).status_code == 403


def test_05_every_route_signed_out_gives_login_or_refusal(app):
    uid = add_user(app, "a@example.test")
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.execute("INSERT INTO expenses (user_id, description, cents, spent_on) VALUES (?, 'MARKER-1234', 100, "
                    "'2024-01-01')", (uid,))
    c = client_for(app)
    checked = 0
    for rule in app.url_map.iter_rules():          # walks the router: a route added later is covered too
        if rule.endpoint in ("static", "login"):
            continue
        url = re.sub(r"<(\w+:)?\w+>", "1", rule.rule)
        for method in {"GET", "POST"} & rule.methods:
            r = c.open(url, method=method)
            checked += 1
            assert r.status_code in (302, 303, 401, 403, 404, 405), (method, url, r.status_code)
            if r.status_code in (302, 303):
                assert r.headers["Location"].startswith("/login")
            assert "MARKER-1234" not in r.get_data(as_text=True), (method, url)
    assert checked >= 8


def test_06_nobody_can_make_themselves_admin(app):
    assert not [r.rule for r in app.url_map.iter_rules() if re.search(r"register|signup|sign-up|setup|role", r.rule)]
    member = add_user(app, "m@example.test")
    c = client_for(app)
    login(c, "m@example.test")
    assert c.post("/admin/users", data={"csrf_token": csrf(c), "email": "evil@example.test",
                                        "password": "p" * 12, "role": "admin"}).status_code == 403
    admin, _ = signed_in(app, "admin@example.test", role="admin", ip="10.0.0.9")
    r = admin.post("/admin/users", data={"csrf_token": csrf(admin), "email": "z@example.test",
                                         "password": "p" * 12, "role": "superuser"})
    assert r.status_code == 400
    with sqlite3.connect(app.config["DATABASE"]) as con:
        assert con.execute("SELECT role FROM users WHERE id = ?", (member,)).fetchone()[0] == "member"
        with pytest.raises(sqlite3.IntegrityError):    # the database refuses an unknown role too
            con.execute("UPDATE users SET role = 'owner' WHERE id = ?", (member,))


def test_07_extra_fields_are_ignored(app):
    a, a_id = signed_in(app)
    b_id = add_user(app, "b@example.test")
    add_expense(a, user_id=str(b_id), id="999", cents="1", role="admin", is_admin="1")
    assert len(ids(app, a_id)) == 1 and ids(app, b_id) == [] and 999 not in ids(app, a_id)
    with sqlite3.connect(app.config["DATABASE"]) as con:
        assert con.execute("SELECT cents FROM expenses").fetchone()[0] == 1250
        assert con.execute("SELECT role FROM users WHERE email = 'a@example.test'").fetchone()[0] == "member"


def test_08_totals_are_worked_out_on_the_server(app):
    c, _ = signed_in(app)
    add_expense(c, amount="10.10")
    add_expense(c, amount="20.20", total="99999", cents="1")
    html = c.get("/expenses").get_data(as_text=True)
    assert "Total: <strong>30.30</strong>" in html


def test_09_same_save_or_same_file_twice_counts_once(app):
    c, uid = signed_in(app)
    token = csrf(c)
    form = {"csrf_token": token, "description": "Hotel", "amount": "80", "spent_on": "2024-05-01", "form_id": "f-1"}
    c.post("/expenses", data=form)
    c.post("/expenses", data=form)                  # double click / second tab
    assert len(ids(app, uid)) == 1
    content = b"description,amount,spent_on\nTrain,5.00,2024-05-02\n"
    assert upload(c, content).status_code == 200
    assert upload(c, content).status_code == 409
    assert len(ids(app, uid)) == 2


@pytest.mark.parametrize("amount", ["-1", "0", "0.00", "1e9999", "NaN", "inf", "99999999", "abc", "1.234", "",
                                    "1,000", " 5 6 "])
def test_10_impossible_amounts_are_refused(app, amount):
    c, uid = signed_in(app)
    assert add_expense(c, amount=amount).status_code == 400
    assert ids(app, uid) == []


@pytest.mark.parametrize("day", ["2024-02-30", "abc", "1800-01-01", "9999-12-31", "", "2024-13-01"])
def test_10_impossible_dates_are_refused(app, day):
    c, uid = signed_in(app)
    assert add_expense(c, spent_on=day).status_code == 400
    assert ids(app, uid) == []


def test_11_password_guessing_locks_out_and_passwords_are_hashed(app, db):
    add_user(app, "a@example.test")
    c = client_for(app, "10.0.0.66")
    for _ in range(5):
        assert login(c, "a@example.test", "wrong").status_code == 401
    r = login(c, "a@example.test")                  # right password, still locked from this computer
    assert r.status_code == 401 and "Too many failed attempts" in r.get_data(as_text=True)
    stored = db.execute("SELECT password FROM users").fetchone()[0]
    assert PASSWORD not in stored and stored.startswith(("scrypt:", "pbkdf2:"))


def test_11_one_computer_cannot_guess_across_many_accounts(app):
    for i in range(31):
        add_user(app, f"u{i}@example.test")
    c = client_for(app, "10.0.0.77")
    for i in range(30):
        login(c, f"u{i}@example.test", "wrong")
    assert login(c, "u30@example.test").status_code == 401   # its first try, but this computer is locked


@pytest.mark.parametrize("q", ["' OR 1=1 --", "%", "_", "\\", "'; DROP TABLE expenses; --", "\" OR \"\"=\""])
def test_12_sql_in_the_search_does_nothing(app, q):
    a, _ = signed_in(app, "a@example.test")
    add_expense(a, description="Only mine")
    b, b_id = signed_in(app, "b@example.test", ip="10.0.0.2")
    html = b.get("/expenses", query_string={"q": q}).get_data(as_text=True)
    assert "Only mine" not in html
    with sqlite3.connect(app.config["DATABASE"]) as con:
        assert con.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 1


def test_13_no_secrets_in_code_or_pages_and_gitignore_covers_them():
    keyish = re.compile(r"AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}|-----BEGIN [A-Z ]*PRIVATE KEY")
    for text in [SOURCE, *PAGES]:
        assert not keyish.search(text)
    assert "secret_key" not in SOURCE.lower()      # no signed cookies, so there is no signing key to leak
    ignore = (APP_DIR / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", "*.db", "instance/"):
        assert pattern in ignore


def test_14_only_real_csv_files_are_accepted(app):
    c, uid = signed_in(app)
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 50
    assert upload(c, png, "photo.csv").status_code == 400                  # right name, wrong content
    assert upload(c, b"PK\x03\x04" + b"\x00" * 40, "data.csv").status_code == 400
    for name in ("data.xlsx", "data.zip", "data.csv.exe", "data"):
        assert upload(c, b"description,amount,spent_on\nA,1,2024-01-01\n", name).status_code == 400
    assert upload(c, b"x" * (1024 * 1024 + 10)).status_code == 413        # size cap
    rows = b"description,amount,spent_on\n" + b"A,1,2024-01-01\n" * 1001  # row cap
    assert upload(c, rows).status_code == 400
    assert ids(app, uid) == []


def test_15_no_paid_api_exists_to_run_up_a_bill():
    paid = {"requests", "httpx", "urllib.request", "aiohttp", "smtplib", "anthropic", "openai", "boto3", "stripe"}
    assert not IMPORTS & paid, "a paid or outbound API was added: give it a per-person daily cap and a test"


def test_16_state_changes_need_the_csrf_token(app):
    c, uid = signed_in(app)
    form = {"description": "x", "amount": "1", "spent_on": "2024-01-01"}
    assert c.post("/expenses", data=form).status_code == 403
    assert c.post("/expenses", data={**form, "csrf_token": "guess"}).status_code == 403
    assert ids(app, uid) == []
    assert c.get("/logout").status_code == 405                              # log out is POST only
    page = c.get("/login")
    assert c.post("/login", data={"email": "a@example.test", "password": PASSWORD}).status_code == 403
    assert page.status_code == 200


def test_17_no_fetch_this_url_feature_exists():
    assert not IMPORTS & {"requests", "httpx", "urllib.request", "aiohttp", "http.client", "socket"}
    assert not re.search(r"request\.(form|args|values)\.get\(\s*['\"](url|link|href|src)['\"]", SOURCE)


def test_18_no_cors_for_other_sites(app):
    c, _ = signed_in(app)
    for method in ("GET", "OPTIONS"):
        r = c.open("/expenses", method=method, headers={"Origin": "https://evil.test"})
        assert "Access-Control-Allow-Origin" not in r.headers


def test_19_no_code_execution_paths_in_the_source():
    banned = r"\beval\(|\bexec\(|\bpickle\b|yaml\.load\(|shell\s*=\s*True|os\.system\(|subprocess|" \
             r"render_template_string|__import__\("
    assert not re.search(banned, SOURCE)


def test_20_copied_cookie_dies_at_logout_and_cookie_flags_are_set(app):
    add_user(app, "a@example.test")
    c = client_for(app)
    r = login(c, "a@example.test")
    flags = r.headers["Set-Cookie"].lower()
    assert "httponly" in flags and "samesite=lax" in flags
    stolen = sid_cookie(c)
    thief = client_for(app, "10.9.9.9")
    thief.set_cookie("sid", stolen)
    assert thief.get("/expenses").status_code == 200                       # works while the owner is signed in
    c.post("/logout", data={"csrf_token": csrf(c)})
    assert thief.get("/expenses").status_code == 302                       # dead once the owner logs out


@pytest.mark.parametrize("cookie", ["", "abc", "x" * 4000, "' OR 1=1 --", "null"],
                         ids=["empty", "short", "huge", "sql", "null"])
def test_21_forged_cookies_are_refused(app, cookie):
    add_user(app, "a@example.test")
    c = client_for(app)
    c.set_cookie("sid", cookie)
    assert c.get("/expenses").status_code == 302


@pytest.mark.parametrize("target", ["//evil.test", "/\\evil.test", "/%5cevil.test", "https://evil.test",
                                    "/%2f%2fevil.test", "\\\\evil.test", "javascript:alert(1)", "/\t/evil.test"])
def test_22_next_cannot_send_anyone_to_another_site(app, target):
    add_user(app, "a@example.test")
    c = client_for(app)
    r = login(c, "a@example.test", next_url=target)
    location = r.headers["Location"]
    assert location.startswith("/") and not location.startswith(("//", "/\\")), location
    assert "evil" not in location


@pytest.mark.parametrize("path", ["/.env", "/.git/config", "/app.py", "/static/../app.py", "/static/%2e%2e/app.py",
                                  "/static/..%2fapp.py", "/instance/expenses.db", "/expenses.db", "/test.db",
                                  "/static/../instance/expenses.db", "/tests/conftest.py"])
def test_23_files_and_database_are_never_served(app, path):
    c, _ = signed_in(app)
    r = c.get(path)
    assert r.status_code == 404, (path, r.status_code)


def test_24_no_webhook_route_exists(app):
    assert not [r.rule for r in app.url_map.iter_rules() if re.search(r"hook|callback|notify|ipn", r.rule)], \
        "a webhook was added: check the sender's signature and refuse replays, with a test"


def test_25_no_ai_model_is_called():
    assert not IMPORTS & {"anthropic", "openai", "google.generativeai", "langchain", "litellm"}, \
        "an AI call was added: test prompt injection, data reach and a spend cap"


def test_26_errors_show_no_code_and_headers_are_set(app):
    app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret internals at /srv/app.py line 42")

    c, _ = signed_in(app)
    r = c.get("/boom")
    body = r.get_data(as_text=True)
    assert r.status_code == 500 and "Traceback" not in body and "secret internals" not in body
    r = c.get("/expenses")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert 'host="127.0.0.1"' in SOURCE


def test_27_every_query_on_expenses_is_limited_to_the_owner():
    """No side door: any SQL that reads or changes expenses filters by user_id (the 'limit' here is ownership)."""
    queries = [q for q in re.findall(r'"((?:SELECT|UPDATE|DELETE)[^"]*(?:"\s*"[^"]*)*)"', SOURCE)
               if re.search(r"\b(FROM|UPDATE)\s+expenses\b", q)]
    assert queries, "the scan found no queries: the regex needs updating"
    for q in queries:
        assert "user_id = ?" in q, q


def test_28_a_stranger_cannot_lock_the_real_user_out(app):
    add_user(app, "victim@example.test")
    attacker = client_for(app, "10.6.6.6")
    for _ in range(10):
        login(attacker, "victim@example.test", "wrong")
    victim = client_for(app, "10.1.1.1")
    assert login(victim, "victim@example.test").status_code == 303


def test_29_upload_caps_bite_while_reading(app):
    c, uid = signed_in(app)
    start = time.perf_counter()
    r = upload(c, b"," * (1024 * 1024 - 4096))                               # a 1 MB header row of commas
    assert r.status_code == 400 and time.perf_counter() - start < 3
    r = upload(c, b"description,amount,spent_on\n" + b"A" * 5000 + b",1,2024-01-01\n")   # one giant field
    assert r.status_code == 400
    assert ids(app, uid) == []


def test_30_no_demo_or_default_logins_exist(app, db):
    assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0     # a fresh install has nobody
    assert not re.search(r"(admin|demo|test)@|password\s*=\s*['\"]\w", SOURCE, re.I)


def test_31_switched_off_user_is_out_now_and_stays_out_when_switched_back_on(app):
    admin, _ = signed_in(app, "admin@example.test", role="admin", ip="10.0.0.9")
    member, member_id = signed_in(app, "m@example.test", ip="10.0.0.2")
    old = sid_cookie(member)
    admin.post(f"/admin/users/{member_id}/active", data={"csrf_token": csrf(admin), "active": "0"})
    assert member.get("/expenses").status_code == 302
    admin.post(f"/admin/users/{member_id}/active", data={"csrf_token": csrf(admin), "active": "1"})
    replay = client_for(app, "10.0.0.2")
    replay.set_cookie("sid", old)
    assert replay.get("/expenses").status_code == 302


def test_32_duplicate_upload_is_stopped_by_the_database_not_a_check_then_act(app, db):
    """No slow paid call exists here; the one cap (same file once) is a unique key, so parallel requests
    cannot both pass it."""
    sql = db.execute("SELECT sql FROM sqlite_master WHERE name = 'uploads'").fetchone()[0]
    assert "PRIMARY KEY (user_id, sha256)" in sql
    assert "SELECT" not in re.search(r"def record_upload.*?\n\n", SOURCE, re.S).group(0)


def test_33_unknown_accounts_do_the_same_hash_work(app, monkeypatch):
    calls = []
    real = appmod.check_password_hash
    monkeypatch.setattr(appmod, "check_password_hash", lambda h, p: calls.append(h) or real(h, p))
    add_user(app, "real@example.test")
    c = client_for(app)
    login(c, "nobody@example.test", "x")
    login(c, "real@example.test", "x")
    assert len(calls) == 2 and calls[0] == appmod.DUMMY_HASH


def test_34_long_digit_strings_are_refused_not_overflowed(app):
    c, uid = signed_in(app)
    assert add_expense(c, amount="1" * 400).status_code == 400
    assert add_expense(c, amount="9" * 8).status_code == 400
    assert c.post("/expenses/" + "9" * 40 + "/delete", data={"csrf_token": csrf(c)}).status_code == 404
    assert ids(app, uid) == []


def test_35_one_bad_row_does_not_stop_the_batch(app):
    c, uid = signed_in(app)
    content = (b"description,amount,spent_on\nLunch,10,2024-05-01\nBroken,-5,2024-05-01\n"
               b"Odd,,\nDinner,20,2024-05-02\n")
    r = upload(c, content)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and len(ids(app, uid)) == 2
    assert "Row 3" in html and "Row 4" in html
