"""Design polish: the pages pass the mechanical design-polish rules, and the checker still catches a broken
page (so a passing run means something). tools/polish_check.py is a copy of the design-polish skill's
checker, kept in the project so this test runs anywhere."""
import sys

from conftest import APP_DIR

sys.path.insert(0, str(APP_DIR / "tools"))
import polish_check  # noqa: E402

PAGES = [APP_DIR / "templates", APP_DIR / "static"]


def test_pages_pass_design_polish():
    found = polish_check.check(PAGES)
    assert found == [], "\n".join(f"{x['file']}:{x['line']} {x['rule']} {x['message']}" for x in found)


def test_checker_still_catches_a_broken_page(tmp_path):
    bad = tmp_path / "bad.css"
    bad.write_text("a:focus { outline: none; }\n.full { height: 100vh; }\n")
    assert {"focus-ring", "use-svh"} <= {x["rule"] for x in polish_check.check([bad])}


def test_no_template_uses_inline_script_or_style():
    """The CSP allows scripts and styles from our own files only; an inline one would be silently blocked."""
    for page in (APP_DIR / "templates").glob("*.html"):
        html = page.read_text(encoding="utf-8")
        assert "<script" not in html and " style=" not in html and "<style" not in html, page.name
