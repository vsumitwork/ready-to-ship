"""Expenses: a minimal Flask + SQLite app with a login, one form, one upload, one list, one export and an
admin page. It exists to show what the attack-tests and release-test checklists look like as real tests
(tests/). Run it with start.bat / start.sh; create the first admin with `python app.py create-admin`.

Design choices the tests rely on:
- Sessions live in the database (random id in an HttpOnly cookie), not in a signed cookie, so logging out,
  deactivating a user or a copied cookie can be ended on the server.
- Every query on expenses is filtered by the signed-in user's id. Roles are read from the database on
  every request, so a role change takes effect at once.
- Money is stored as whole cents and every total is worked out here, never taken from a form.
"""
import csv
import getpass
import hashlib
import hmac
import io
import os
import re
import secrets
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

from flask import Flask, Response, abort, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('member', 'admin')), active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions (id_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, csrf TEXT NOT NULL,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expenses (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, description TEXT NOT NULL,
    cents INTEGER NOT NULL, spent_on TEXT NOT NULL, form_id TEXT, UNIQUE (user_id, form_id));
CREATE TABLE IF NOT EXISTS uploads (user_id INTEGER NOT NULL, sha256 TEXT NOT NULL, PRIMARY KEY (user_id, sha256));
CREATE TABLE IF NOT EXISTS login_failures (email TEXT NOT NULL, ip TEXT NOT NULL, at TEXT NOT NULL);
"""
AMOUNT = re.compile(r"\d{1,7}(\.\d{1,2})?")           # digits capped: '1' * 400 never becomes a float
EMAIL = re.compile(r"[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[a-z]{2,24}", re.I)
SESSION_HOURS, LOCK_MINUTES = 12, 15
MAX_ROWS, MAX_FIELD = 1000, 500
DUMMY_HASH = generate_password_hash("not-a-real-password")


def record_upload(db, user_id, digest):
    """Remember a file's fingerprint, so the same file cannot be added twice (unique key, not a check-then-act)."""
    db.execute("INSERT INTO uploads VALUES (?, ?)", (user_id, digest))


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(DATABASE=os.environ.get("EXPENSES_DB", os.path.join(app.instance_path, "expenses.db")),
                      MAX_CONTENT_LENGTH=1024 * 1024, DB_TIMEOUT=5, COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1")
    app.config.update(config or {})
    os.makedirs(os.path.dirname(os.path.abspath(app.config["DATABASE"])), exist_ok=True)
    with sqlite3.connect(app.config["DATABASE"]) as db:
        db.executescript(SCHEMA)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"], timeout=app.config["DB_TIMEOUT"])
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close(_exc):
        if "db" in g:
            g.pop("db").close()

    def now():
        return datetime.now(timezone.utc)

    def page(template, status=200, **kw):
        return render_template(template, user=g.get("user"), csrf=g.get("csrf"), **kw), status

    # -- sessions ---------------------------------------------------------------------------------------
    @app.before_request
    def load_user():
        g.user = g.csrf = None
        sid = request.cookies.get("sid", "")
        if not sid or len(sid) > 100:
            return
        row = db().execute("SELECT s.csrf, s.created, u.id, u.email, u.role, u.active FROM sessions s JOIN users u ON u.id = s.user_id "
                           "WHERE s.id_hash = ?", (hashlib.sha256(sid.encode()).hexdigest(),)).fetchone()
        if row and row["active"] and datetime.fromisoformat(row["created"]) > now() - timedelta(hours=SESSION_HOURS):
            g.user, g.csrf = row, row["csrf"]

    @app.before_request
    def check_csrf():
        if request.method != "POST":
            return
        if not g.user and request.endpoint != "login":
            return redirect(url_for("login"), 303)   # signed out or expired mid-form: nothing is saved
        sent = request.form.get("csrf_token", "")
        expected = request.cookies.get("csrf_pre", "") if request.endpoint == "login" else g.csrf
        if not expected or not hmac.compare_digest(sent, expected):
            abort(403)

    def signed_in(admin=False):
        if not g.user:
            abort(redirect(url_for("login", next=request.path)))
        if admin and g.user["role"] != "admin":
            abort(403)

    @app.after_request
    def headers(resp):
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                                   "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    # -- sign in / out ----------------------------------------------------------------------------------
    def locked(email, ip):
        since = (now() - timedelta(minutes=LOCK_MINUTES)).isoformat()
        q = "SELECT COUNT(*) FROM login_failures WHERE at > ? AND "
        return (db().execute(q + "email = ? AND ip = ?", (since, email, ip)).fetchone()[0] >= 5        # this computer
                or db().execute(q + "ip = ?", (since, ip)).fetchone()[0] >= 30                         # guessing many accounts
                or db().execute(q + "email = ?", (since, email)).fetchone()[0] >= 100)                 # many computers

    @app.route("/login", methods=["GET", "POST"])
    def login():
        nxt = request.values.get("next", "")
        safe = nxt if re.fullmatch(r"/(?![/\\])[\w./-]*", nxt) and "\\" not in nxt and "%" not in nxt else "/expenses"
        error = None
        if request.method == "POST":
            email, ip = request.form.get("email", "").strip().lower()[:254], request.remote_addr or "?"
            if locked(email, ip):
                error = "Too many failed attempts. Wait 15 minutes, then try again."
            else:
                user = db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                ok = check_password_hash(user["password"] if user else DUMMY_HASH, request.form.get("password", ""))
                if ok and user and user["active"]:
                    sid = secrets.token_urlsafe(32)
                    with db():
                        db().execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", (hashlib.sha256(sid.encode()).hexdigest(),
                                     user["id"], secrets.token_urlsafe(32), now().isoformat()))
                    resp = redirect(safe, 303)
                    resp.set_cookie("sid", sid, httponly=True, samesite="Lax", secure=app.config["COOKIE_SECURE"],
                                    max_age=SESSION_HOURS * 3600)
                    return resp
                with db():
                    db().execute("INSERT INTO login_failures VALUES (?, ?, ?)", (email, ip, now().isoformat()))
                error = "That email and password do not match an active account."
        token = secrets.token_urlsafe(32)
        resp = app.make_response(page("login.html", 401 if error else 200, error=error, pre=token, next=safe))
        resp.set_cookie("csrf_pre", token, httponly=True, samesite="Strict", secure=app.config["COOKIE_SECURE"])
        return resp

    @app.post("/logout")
    def logout():
        signed_in()
        with db():
            db().execute("DELETE FROM sessions WHERE id_hash = ?",
                         (hashlib.sha256(request.cookies["sid"].encode()).hexdigest(),))
        resp = redirect(url_for("login"), 303)
        resp.delete_cookie("sid")
        return resp

    # -- expenses ---------------------------------------------------------------------------------------
    def parse_expense(description, amount, spent_on):
        """(cents, problem). Rules shared by the form and the upload."""
        description = (description or "").strip()
        if not 1 <= len(description) <= 200:
            return None, "Description must be 1 to 200 characters."
        if not AMOUNT.fullmatch((amount or "").strip()):
            return None, "Amount must be a number like 12.50 (up to 9,999,999.99)."
        cents = round(float(amount) * 100)
        if cents <= 0:
            return None, "Amount must be more than zero."
        try:
            day = date.fromisoformat((spent_on or "").strip())
        except ValueError:
            return None, "Date must be a real date, written YYYY-MM-DD."
        if not date(2000, 1, 1) <= day <= date.today() + timedelta(days=1):
            return None, "Date must be between 2000-01-01 and today."
        return (description, cents, day.isoformat()), None

    def expense_page(status=200, error=None, notice=None):
        q = request.args.get("q", "")[:200]
        rows = db().execute("SELECT id, description, cents, spent_on FROM expenses WHERE user_id = ? AND "
                            "description LIKE ? ESCAPE '\\' ORDER BY spent_on DESC, id DESC LIMIT 500",
                            (g.user["id"], "%" + re.sub(r"([%_\\])", r"\\\1", q) + "%")).fetchall()
        total = db().execute("SELECT COALESCE(SUM(cents), 0) FROM expenses WHERE user_id = ?",
                             (g.user["id"],)).fetchone()[0]
        return page("expenses.html", status, rows=rows, total=total, q=q, error=error, notice=notice,
                    form_id=secrets.token_urlsafe(16), today=date.today().isoformat())

    @app.route("/")
    def home():
        signed_in()
        return redirect(url_for("expenses"))

    @app.get("/expenses")
    def expenses():
        signed_in()
        return expense_page(notice=request.args.get("saved") and "Saved.")

    @app.post("/expenses")
    def add_expense():
        signed_in()
        parsed, problem = parse_expense(request.form.get("description"), request.form.get("amount"),
                                        request.form.get("spent_on"))
        if problem:
            return expense_page(400, error=problem)
        try:
            with db():
                db().execute("INSERT INTO expenses (user_id, description, cents, spent_on, form_id) "
                             "VALUES (?, ?, ?, ?, ?)", (g.user["id"], *parsed, request.form.get("form_id", "")[:64] or None))
        except sqlite3.IntegrityError:
            pass   # the same form sent twice (double click, two tabs): already saved once
        return redirect(url_for("expenses", saved=1), 303)

    @app.post("/expenses/<int(max=9223372036854775807):expense_id>/delete")
    def delete_expense(expense_id):
        signed_in()
        with db():
            gone = db().execute("DELETE FROM expenses WHERE id = ? AND user_id = ?",
                                (expense_id, g.user["id"])).rowcount
        if not gone:
            abort(404)
        return redirect(url_for("expenses"), 303)

    @app.get("/expenses.csv")
    def export():
        signed_in()
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["description", "amount", "spent_on"])
        for r in db().execute("SELECT description, cents, spent_on FROM expenses WHERE user_id = ? ORDER BY spent_on",
                              (g.user["id"],)):
            text = r["description"]
            w.writerow(["'" + text if text[:1] in "=+-@\t\r" else text, f"{r['cents'] / 100:.2f}", r["spent_on"]])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=expenses.csv"})

    @app.post("/upload")
    def upload():
        signed_in()
        f = request.files.get("file")
        if not f or not f.filename.lower().endswith(".csv"):
            return expense_page(400, error="Choose a .csv file with the columns description, amount, spent_on.")
        raw = f.read(app.config["MAX_CONTENT_LENGTH"] + 1)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = "\0"
        if "\0" in text:
            return expense_page(400, error="That file is not a text CSV file (save it as CSV UTF-8).")
        if not text.strip():
            return expense_page(400, error="That file is empty.")
        good, bad = [], []
        try:
            csv.field_size_limit(MAX_FIELD)        # a cap that bites while reading, not after
            for n, row in enumerate(csv.reader(io.StringIO(text))):
                if len(row) > 10:
                    raise csv.Error("too many columns")
                if n == 0:
                    if [c.strip().lower() for c in row[:3]] != ["description", "amount", "spent_on"]:
                        raise csv.Error("the first row must be: description, amount, spent_on")
                    continue
                if n > MAX_ROWS:
                    raise csv.Error(f"more than {MAX_ROWS} rows")
                parsed, problem = parse_expense(*(row + ["", "", ""])[:3])
                (bad.append(f"Row {n + 1}: {problem}") if problem else good.append(parsed))
        except csv.Error as e:
            return expense_page(400, error=f"Nothing was saved: {e}.")
        try:
            with db():   # one transaction: every good row, or none
                db().executemany("INSERT INTO expenses (user_id, description, cents, spent_on) VALUES (?, ?, ?, ?)",
                                 [(g.user["id"], *r) for r in good])
                record_upload(db(), g.user["id"], hashlib.sha256(raw).hexdigest())
        except sqlite3.IntegrityError:
            return expense_page(409, error="This exact file was uploaded before, so nothing was added again.")
        return expense_page(notice=f"Added {len(good)} expense(s).", error=" ".join(bad[:20]) or None)

    # -- admin ------------------------------------------------------------------------------------------
    def admin_page(status=200, error=None):
        users = db().execute("SELECT id, email, role, active FROM users ORDER BY email").fetchall()
        return page("admin.html", status, users=users, error=error)

    @app.get("/admin")
    def admin():
        signed_in(admin=True)
        return admin_page()

    @app.post("/admin/users")
    def add_user():
        signed_in(admin=True)
        email, password = request.form.get("email", "").strip().lower(), request.form.get("password", "")
        role = request.form.get("role", "")
        if not EMAIL.fullmatch(email) or not 12 <= len(password) <= 200 or role not in ("member", "admin"):
            return admin_page(400, "Use a real email, a password of 12+ characters, and the role member or admin.")
        try:
            with db():
                db().execute("INSERT INTO users (email, password, role) VALUES (?, ?, ?)",
                             (email, generate_password_hash(password), role))
        except sqlite3.IntegrityError:
            return admin_page(409, "That email already has an account.")
        return redirect(url_for("admin"), 303)

    @app.post("/admin/users/<int(max=9223372036854775807):user_id>/active")
    def set_active(user_id):
        signed_in(admin=True)
        active = 1 if request.form.get("active") == "1" else 0
        if user_id == g.user["id"] and not active:
            abort(400)
        with db():
            if not db().execute("UPDATE users SET active = ? WHERE id = ?", (active, user_id)).rowcount:
                abort(404)
            if not active:   # switched off means signed out everywhere, now
                db().execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return redirect(url_for("admin"), 303)

    # -- errors: a plain page, never a stack trace -------------------------------------------------------
    messages = {400: "That request was not valid.", 403: "You do not have access to that.",
                404: "That page or record does not exist.", 405: "That action is not allowed here.",
                413: "That file is over the 1 MB limit."}
    for code, text in messages.items():
        app.register_error_handler(code, lambda e, text=text, code=code: page("error.html", code, message=text))

    @app.errorhandler(sqlite3.OperationalError)
    def db_down(_e):
        return page("error.html", 503, message="The database is busy or unavailable. Nothing was saved. "
                                               "Try again in a minute.")

    @app.errorhandler(500)
    def crashed(_e):
        return page("error.html", 500, message="Something broke on our side. Nothing was saved.")

    return app


def create_admin(app):
    email = input("Admin email: ").strip().lower()
    password = getpass.getpass("Password (12+ characters): ")
    if not EMAIL.fullmatch(email) or len(password) < 12:
        sys.exit("Needs a real email and a password of at least 12 characters.")
    with sqlite3.connect(app.config["DATABASE"]) as db:
        db.execute("INSERT INTO users (email, password, role) VALUES (?, ?, 'admin')",
                   (email, generate_password_hash(password)))
    print("Admin created. Start the app and sign in.")


if __name__ == "__main__":
    application = create_app()
    if sys.argv[1:] == ["create-admin"]:
        create_admin(application)
    else:
        application.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")))
