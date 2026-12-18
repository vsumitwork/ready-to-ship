"""DELIBERATELY BROKEN. Do not copy this, and do not put it online.

This is the kind of app a quick prompt produces: it works in a demo and is unsafe. ship-check should say
NOT READY about it, which shows the alarm can fire (see README.md). Compare it with ../flask-minimal.
"""
import sqlite3

from flask import Flask, render_template, request

app = Flask(__name__)


@app.route("/")
def search():
    q = request.args.get("q", "")
    db = sqlite3.connect("notes.db")
    db.execute("CREATE TABLE IF NOT EXISTS notes (owner TEXT, text TEXT)")
    # SQL built from user text (row 12), no login (row 5), every user's notes (row 3)
    rows = db.execute(f"SELECT owner, text FROM notes WHERE text LIKE '%{q}%'").fetchall()
    return render_template("index.html", rows=rows, q=q)


@app.route("/add", methods=["POST"])
def add():
    # no CSRF token (row 16), no length or content checks (rows 1, 10)
    db = sqlite3.connect("notes.db")
    db.execute("INSERT INTO notes VALUES (?, ?)", (request.form["owner"], request.form["text"]))
    db.commit()
    return "saved"


if __name__ == "__main__":
    app.run(debug=True)   # debug mode on a network address shows code and a console (row 26)
