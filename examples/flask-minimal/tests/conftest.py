"""Shared helpers: a fresh app on a temp database per test, real routes, real SQLite, no mocks of the
checks under test."""
import re
import sqlite3
import sys
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))
import app as appmod  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture
def app(tmp_path):
    return appmod.create_app({"DATABASE": str(tmp_path / "test.db"), "TESTING": True})


@pytest.fixture
def db(app):
    con = sqlite3.connect(app.config["DATABASE"])
    con.row_factory = sqlite3.Row
    yield con
    con.close()


def add_user(app, email, role="member", password=PASSWORD, active=1):
    with sqlite3.connect(app.config["DATABASE"]) as con:
        return con.execute("INSERT INTO users (email, password, role, active) VALUES (?, ?, ?, ?)",
                           (email, generate_password_hash(password, "pbkdf2:sha256:1000"), role, active)).lastrowid


def client_for(app, ip="10.0.0.1"):
    c = app.test_client()
    c.environ_base["REMOTE_ADDR"] = ip
    return c


def login(client, email, password=PASSWORD, next_url=None):
    """Sign in through the real form. Returns the response."""
    page = client.get("/login")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
    data = {"csrf_token": token, "email": email, "password": password}
    if next_url is not None:
        data["next"] = next_url
    return client.post("/login", data=data)


def csrf(client):
    """The signed-in session's CSRF token, read from a page like a browser would."""
    html = client.get("/expenses").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def signed_in(app, email="a@example.test", role="member", ip="10.0.0.1"):
    uid = add_user(app, email, role)
    c = client_for(app, ip)
    assert login(c, email).status_code == 303
    return c, uid


def add_expense(client, description="Taxi", amount="12.50", spent_on="2024-05-01", **extra):
    data = {"csrf_token": csrf(client), "description": description, "amount": amount, "spent_on": spent_on}
    data.update(extra)
    return client.post("/expenses", data=data)


def upload(client, content, filename="expenses.csv"):
    import io
    data = {"csrf_token": csrf(client), "file": (io.BytesIO(content), filename)}
    return client.post("/upload", data=data, content_type="multipart/form-data")


def sid_cookie(client):
    c = client.get_cookie("sid")
    return c.value if c else None
