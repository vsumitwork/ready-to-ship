# Expenses: the example app

A small Flask + SQLite app (about 350 lines in `app.py`, most of them comments and error messages) with the four things that make an app worth
attacking: a **login**, a **form**, an **upload** and a **list**, plus a CSV export and an admin page.

Its job is to show what the checklists look like as real, runnable tests. Copy its test files into your own app,
then change them to fit it.

| File | What it shows |
|---|---|
| `tests/test_attacks.py` | All 35 rows of the attack checklist, one numbered test each (`test_03_...` = row 3) |
| `tests/test_release.py` | The release test: 6 areas, one scenario per test, EXPECTED in the docstring |
| `tests/test_polish.py` | Pages pass design-polish, and the checker still catches a broken page |
| `tools/polish_check.py` | A copy of the design-polish checker, so the test runs without the skill installed |

## Start it

| | Windows | macOS / Linux |
|---|---|---|
| Make the first admin | `start.bat create-admin` | `./start.sh create-admin` |
| Run the app | double-click `start.bat` | `./start.sh` |
| Run the tests | `start.bat test` | `./start.sh test` |

The first run creates a `.venv` and installs Flask (about a minute). The app runs only on your own computer
at http://127.0.0.1:5000. It has no sign-up page: the admin adds people on the **Team** page.

```
ship_check.py examples/flask-minimal --run-tests   ->   READY: nothing missing.
```

## Tests: 114, about 8 seconds

- **Attack tests (79 cases from 37 test functions):** every checklist row from 1 to 35. Rows this app can't have (paid APIs, URL fetching,
  webhooks, AI) are tested as "does not exist", so adding one of those later makes that test fail.
- **Release tests (32 cases from 24 test functions):** empty states 5, invalid input 4, interrupted flows 3,
  repeated actions 5, stale states 4, broken dependencies 3.
- **Polish tests (3).**

**The tests were checked by breaking the app on purpose.** 20 separate breaks (deleting someone else's
record, unescaped output, no lockout, no CSRF check, logout leaving the session alive, an open redirect,
no dummy hash, a half-saved upload, a default login, and others) each turned the suite red, and the
suite went green again once each fix was put back. A test that has never failed proves nothing.

### What writing the tests found

Two real problems turned up while these tests were being written. Both are fixed, and both are still tested:

| Row | Found | Fix |
|---|---|---|
| 34 | `/expenses/<40-digit id>/delete` crashed with a 500 error (SQLite integer overflow) | the route only matches ids within SQLite's range, so anything longer is a plain 404 |
| Release: stale | A sign-in that expired while a form was open showed a bare "403 Forbidden" | a POST without a valid session now goes to the login page, and nothing is saved |

## Release test findings

SCENARIO -> EXPECTED -> ACTUAL -> RISK -> TEST. **P0** blocks release, **P1** fix before release,
**P2** accepted, with the reason.

| # | Scenario | Expected | Actual | Risk | Test |
|---|---|---|---|---|---|
| 1 | Upload breaks half way (disk error after some rows went in) | Nothing saved, plain message | Rolled back, 503 "Nothing was saved" | none | `test_interrupted_upload_that_breaks_half_way_saves_nothing` |
| 2 | Database locked by another process during a save | Plain page, nothing saved | Waits 5 s, then 503 "Nothing was saved" | none | `test_broken_database_locked_gives_a_plain_page` |
| 3 | CSV saved as UTF-16 or Latin-1 by a spreadsheet app | Clear message | 400 "not a text CSV file (save it as CSV UTF-8)" | P2: a Latin-1 file has to be saved again as UTF-8; accepted because guessing encodings silently corrupts names | `test_broken_upload_in_another_encoding_gets_a_message` |
| 4 | The same expense genuinely bought twice, typed in from two separate forms | Both saved | Both saved: only the *same* form sent twice is ignored | none | `test_repeated_save_button_twice_saves_once` |
| 5 | Same CSV uploaded twice on purpose (for example, a corrected copy with identical bytes) | Refused | 409 "uploaded before" | P2: change one byte to upload again; accepted because accidental double uploads are far more common | `test_09_same_save_or_same_file_twice_counts_once` |
| 6 | Power cut during a save | Nothing half-written | SQLite transactions are all-or-nothing | P2: **not verified by a test** (a power cut can't be simulated here) | none |
| 7 | Two app processes behind a load balancer | Login lockout still works | Lockout counts live in the database, so they are shared | P2: **not verified**; this example runs as a single process | none |

## What it does not do

It's a teaching example, not a product: there are no password resets, email, HTTPS set-up or backups.
Before you put something like it on the internet, serve it over HTTPS, set `COOKIE_SECURE=1`, and run
`ship_check.py --run-tests` again.
