# Deliberately broken example

**Do not copy this app, and do not put it online.** It's here so you can watch ship-check fail.

A safety check you have only ever seen pass proves nothing. Run it on this folder and it should say
NOT READY, with a reason for each problem:

```
python skills/ship-check/ship_check.py examples/flask-minimal-broken
```

What it should report:

| Area | Why |
|---|---|
| security MISSING | serves pages (Flask) and has no attack tests |
| release MISSING | no release tests |
| design FIX | focus ring removed with nothing in its place, `100vh`, a fixed 1100 px width, a button that can wrap, no link-preview tags; with unslop-anything installed, also a placeholder used as the only label |
| package MISSING | no one-click start script |

What ship-check *cannot* see without tests: the SQL injection, the `|safe` XSS, the missing login and
CSRF check, `debug=True`. Those are what the attack tests in `../flask-minimal` exist to catch. A clean
ship-check on an app with no tests would be meaningless, which is why the missing tests are reported in
the first place.
