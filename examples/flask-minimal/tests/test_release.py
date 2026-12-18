"""Release test: where does it break? Six areas from the attack-tests skill, one scenario per test, named
by area. EXPECTED is in each docstring. The findings table (SCENARIO -> EXPECTED -> ACTUAL -> RISK -> TEST)
is in README.md."""
import sqlite3

import pytest

import app as appmod
from conftest import add_expense, add_user, client_for, csrf, login, signed_in, upload

TRACE = ("Traceback", "sqlite3.", "Internal Server Error", "File \"")


def clean(r):
    body = r.get_data(as_text=True)
    return not any(t in body for t in TRACE)


def count(app):
    with sqlite3.connect(app.config["DATABASE"]) as con:
        return con.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]


# 1. Empty states ---------------------------------------------------------------------------------------

def test_empty_fresh_install_every_page_works_for_each_role(app):
    """EXPECTED: with zero data, every page loads for member and admin, and says what to do next."""
    member, _ = signed_in(app, "m@example.test")
    admin, _ = signed_in(app, "admin@example.test", role="admin", ip="10.0.0.9")
    r = member.get("/expenses")
    assert r.status_code == 200 and "No expenses yet" in r.get_data(as_text=True)
    assert "Total: <strong>0.00</strong>" in r.get_data(as_text=True)
    assert admin.get("/admin").status_code == 200
    assert admin.get("/expenses").status_code == 200


def test_empty_download_with_no_rows_is_a_header_only_file(app):
    """EXPECTED: exporting nothing gives a valid CSV with just the header, not an error."""
    c, _ = signed_in(app)
    r = c.get("/expenses.csv")
    assert r.status_code == 200 and r.get_data(as_text=True).strip() == "description,amount,spent_on"


def test_empty_search_with_no_match_says_so(app):
    """EXPECTED: a search that finds nothing says 'No expenses match', not 'No expenses yet'."""
    c, _ = signed_in(app)
    add_expense(c, description="Taxi")
    assert "No expenses match" in c.get("/expenses", query_string={"q": "hotel"}).get_data(as_text=True)


def test_empty_deleted_record_is_404_not_500(app):
    """EXPECTED: deleting a record that is already gone is a plain 404 page."""
    c, _ = signed_in(app)
    r = c.post("/expenses/12345/delete", data={"csrf_token": csrf(c)})
    assert r.status_code == 404 and clean(r) and "does not exist" in r.get_data(as_text=True)


def test_empty_upload_with_header_only_adds_nothing_and_says_so(app):
    """EXPECTED: a CSV with only the header row is accepted and reports 0 added."""
    c, _ = signed_in(app)
    r = upload(c, b"description,amount,spent_on\n")
    assert r.status_code == 200 and "Added 0 expense(s)" in r.get_data(as_text=True)


# 2. Invalid input --------------------------------------------------------------------------------------

def test_invalid_huge_text_is_refused_with_a_message(app):
    """EXPECTED: 100,000 characters in a text field is refused with a message, nothing saved, no crash."""
    c, _ = signed_in(app)
    r = add_expense(c, description="x" * 100_000)
    assert r.status_code == 400 and clean(r) and "1 to 200 characters" in r.get_data(as_text=True)
    assert count(app) == 0


@pytest.mark.parametrize("qs", ["q=" + "a" * 10_000, "q=%00", "q=%ff%fe", "page=-1", "q[]=1&q=2", "from=abc"])
def test_invalid_odd_query_strings_do_not_break_the_list(app, qs):
    """EXPECTED: odd or oversized query strings still show the list page."""
    c, _ = signed_in(app)
    r = c.get("/expenses?" + qs)
    assert r.status_code == 200 and clean(r)


@pytest.mark.parametrize("content", [b"", b"just some words", b"amount,description\n1,x\n",
                                     b"description,amount,spent_on\n\"unclosed,1,2024-01-01\n"])
def test_invalid_upload_shapes_get_a_plain_answer(app, content):
    """EXPECTED: empty, headerless, wrong-header or broken-quote files: a plain message, no crash."""
    c, _ = signed_in(app)
    r = upload(c, content)
    assert r.status_code in (200, 400) and clean(r)
    assert count(app) == 0


def test_invalid_email_or_short_password_for_a_new_person(app):
    """EXPECTED: admin adding a person with a bad email or 5-character password is refused, list still shown."""
    admin, _ = signed_in(app, "admin@example.test", role="admin")
    for email, pw in (("not-an-email", "p" * 12), ("ok@example.test", "short")):
        r = admin.post("/admin/users", data={"csrf_token": csrf(admin), "email": email, "password": pw,
                                             "role": "member"})
        assert r.status_code == 400 and "admin@example.test" in r.get_data(as_text=True)


# 3. Interrupted flows ----------------------------------------------------------------------------------

def test_interrupted_upload_that_breaks_half_way_saves_nothing(app, monkeypatch):
    """EXPECTED: if the database fails after some rows went in, the whole upload is rolled back."""
    def broken(db, user_id, digest):
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(appmod, "record_upload", broken)
    app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)
    c, _ = signed_in(app)
    r = upload(c, b"description,amount,spent_on\nA,1,2024-01-01\nB,2,2024-01-02\n")
    assert r.status_code == 503 and clean(r) and "Nothing was saved" in r.get_data(as_text=True)
    assert count(app) == 0


def test_interrupted_sign_in_expired_mid_form_goes_to_login_and_saves_nothing(app):
    """EXPECTED: the session ends while a form is open; Save goes to the login page, nothing is saved."""
    c, uid = signed_in(app)
    token = csrf(c)
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.execute("UPDATE sessions SET created = '2000-01-01T00:00:00+00:00'")
    r = c.post("/expenses", data={"csrf_token": token, "description": "x", "amount": "1", "spent_on": "2024-01-01"})
    assert r.status_code == 303 and r.headers["Location"].startswith("/login")
    assert count(app) == 0


def test_interrupted_abandoned_login_leaves_nothing_behind(app):
    """EXPECTED: opening the login page and leaving creates no session or account."""
    c = client_for(app)
    c.get("/login")
    with sqlite3.connect(app.config["DATABASE"]) as con:
        assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


# 4. Repeated actions -----------------------------------------------------------------------------------

def test_repeated_save_button_twice_saves_once(app):
    """EXPECTED: the same form sent twice (double click, two tabs) is saved once."""
    c, _ = signed_in(app)
    form = {"csrf_token": csrf(c), "description": "Taxi", "amount": "9", "spent_on": "2024-01-01", "form_id": "abc"}
    assert c.post("/expenses", data=form).status_code == 303
    assert c.post("/expenses", data=form).status_code == 303
    assert count(app) == 1


def test_repeated_refresh_after_save_is_a_redirect(app):
    """EXPECTED: every save answers with a redirect (POST -> redirect -> GET), so F5 cannot resend it."""
    c, _ = signed_in(app)
    r = add_expense(c)
    assert r.status_code == 303 and r.headers["Location"].startswith("/expenses")


def test_repeated_switch_off_twice_is_harmless(app):
    """EXPECTED: switching a person off twice leaves them off, no error."""
    admin, _ = signed_in(app, "admin@example.test", role="admin")
    uid = add_user(app, "m@example.test")
    for _ in range(2):
        assert admin.post(f"/admin/users/{uid}/active", data={"csrf_token": csrf(admin), "active": "0"}).status_code == 303


def test_repeated_add_same_person_twice_gives_a_message(app):
    """EXPECTED: adding an email that already exists says so (409), no crash."""
    admin, _ = signed_in(app, "admin@example.test", role="admin")
    form = {"email": "m@example.test", "password": "p" * 12, "role": "member"}
    admin.post("/admin/users", data={**form, "csrf_token": csrf(admin)})
    r = admin.post("/admin/users", data={**form, "csrf_token": csrf(admin)})
    assert r.status_code == 409 and "already has an account" in r.get_data(as_text=True)


def test_repeated_logout_twice_is_harmless(app):
    """EXPECTED: a second Log out (back button, second tab) lands on the login page."""
    c, _ = signed_in(app)
    token = csrf(c)
    assert c.post("/logout", data={"csrf_token": token}).status_code == 303
    r = c.post("/logout", data={"csrf_token": token})
    assert r.status_code == 303 and r.headers["Location"].startswith("/login")


# 5. Stale states ---------------------------------------------------------------------------------------

def test_stale_admin_demoted_while_page_open_is_refused_next_click(app):
    """EXPECTED: role is read on every request, so a demoted admin's next admin action is refused."""
    admin, uid = signed_in(app, "admin@example.test", role="admin")
    token = csrf(admin)
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.execute("UPDATE users SET role = 'member' WHERE id = ?", (uid,))
    r = admin.post("/admin/users", data={"csrf_token": token, "email": "x@example.test", "password": "p" * 12,
                                         "role": "member"})
    assert r.status_code == 403


def test_stale_record_deleted_in_another_tab(app):
    """EXPECTED: deleting a row already deleted in another tab gives a plain 404."""
    c, uid = signed_in(app)
    add_expense(c)
    with sqlite3.connect(app.config["DATABASE"]) as con:
        eid = con.execute("SELECT id FROM expenses").fetchone()[0]
    token = csrf(c)
    assert c.post(f"/expenses/{eid}/delete", data={"csrf_token": token}).status_code == 303
    r = c.post(f"/expenses/{eid}/delete", data={"csrf_token": token})
    assert r.status_code == 404 and clean(r)


def test_stale_switched_off_while_mid_form(app):
    """EXPECTED: a person switched off while filling a form is sent to login; nothing saved."""
    c, uid = signed_in(app)
    token = csrf(c)
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.execute("UPDATE users SET active = 0 WHERE id = ?", (uid,))
    r = c.post("/expenses", data={"csrf_token": token, "description": "x", "amount": "1", "spent_on": "2024-01-01"})
    assert r.status_code == 303 and count(app) == 0


def test_stale_switched_off_person_cannot_sign_back_in(app):
    """EXPECTED: correct password, switched-off account: refused with the same message as a wrong password."""
    add_user(app, "gone@example.test", active=0)
    r = login(client_for(app), "gone@example.test")
    assert r.status_code == 401 and "do not match an active account" in r.get_data(as_text=True)


# 6. Broken dependencies --------------------------------------------------------------------------------

def test_broken_database_locked_gives_a_plain_page(app):
    """EXPECTED: another process holds the write lock during a save: 503 page that says nothing was saved."""
    c, _ = signed_in(app)
    token = csrf(c)
    app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False, DB_TIMEOUT=0.2)
    blocker = sqlite3.connect(app.config["DATABASE"], isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")              # a real lock, the way a backup or a second app would hold it
    try:
        r = c.post("/expenses", data={"csrf_token": token, "description": "x", "amount": "1",
                                      "spent_on": "2024-01-01"})
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert r.status_code == 503 and clean(r) and "Nothing was saved" in r.get_data(as_text=True)
    assert count(app) == 0


def test_broken_unexpected_crash_shows_a_plain_page(app):
    """EXPECTED: any unexpected error gives a plain 500 page, never a stack trace."""
    app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)

    @app.get("/explode")
    def explode():
        raise KeyError("internal detail")

    c, _ = signed_in(app)
    r = c.get("/explode")
    assert r.status_code == 500 and clean(r) and "internal detail" not in r.get_data(as_text=True)


def test_broken_upload_in_another_encoding_gets_a_message(app):
    """EXPECTED: a CSV saved in Latin-1 / UTF-16 (common from spreadsheet apps) is refused with a message."""
    c, _ = signed_in(app)
    r = upload(c, "description,amount,spent_on\ncafé,1,2024-01-01\n".encode("utf-16"))
    assert r.status_code == 400 and clean(r) and "not a text CSV" in r.get_data(as_text=True)
    r = upload(c, "description,amount,spent_on\ncafé,1,2024-01-01\n".encode("latin-1"))
    assert r.status_code == 400 and clean(r)
