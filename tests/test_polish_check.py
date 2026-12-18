"""design-polish checker self-test: every rule fires once on a page built to break it, and stays quiet on a
clean page. Run from the repo root: python -m pytest"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "design-polish" / "scripts"))
import polish_check as pc  # noqa: E402

BAD = """<!doctype html><html><head><title>x</title><style>
/* comment { } */
a:focus { outline: none; }
.hero { min-height: 100vh; }
.wrap { width: 100vw; }
.fixed { width: 960px; }
.tiny { font-weight: 300; font-size: 12px; }
.grow { transition: width .3s; }
.band { background: linear-gradient(#e4572e, #2e4057); }
.card { background-color: #e4572e; box-shadow: 0 2px 8px rgba(0,0,0,.3); }
.g1 { color: #6b7280; } .g2 { color: #78716c; } .g3 { color: #888888; }
button { padding: 4px; }
</style></head><body><button>Go</button><code>100</code><blockquote>"Hi"</blockquote><mark>x</mark></body></html>"""

GOOD = """<!doctype html><html><head><meta name="description" content="d"><meta property="og:title" content="t">
<meta property="og:image" content="i.png"><meta name="twitter:card" content="summary_large_image"><style>
a:focus { outline: none; } a:focus-visible { outline: 2px solid #2e4057; }
.hero { min-height: 100vh; min-height: 100svh; }
.wrap { width: 100%; } .fixed { width: 960px; max-width: 100%; }
.tiny { font-weight: 500; font-size: 12px; } .grow { transition: transform .3s; }
.band { background: linear-gradient(#e4572e, #d0563a 30%, #7a4a4f 70%, #2e4057); }
.card { background-color: #e4572e; box-shadow: 0 2px 8px rgba(120,40,10,.3); }
.g1 { color: #6b7280; } .g2 { color: #4b5563; }
button { white-space: nowrap; } code { font-variant-numeric: slashed-zero; }
blockquote { hanging-punctuation: first; } mark { padding-inline: .2em; }
</style></head><body><button>Go</button><code>100</code><blockquote>"Hi"</blockquote><mark>x</mark></body></html>"""

RULES = {"meta-preview", "focus-ring", "use-svh", "sideways-scroll", "thin-small-text", "layout-animation",
         "linear-gradient", "black-shadow", "mixed-greys", "button-wrap", "slashed-zero", "hang-quotes",
         "highlight-padding"}


def test_every_rule_fires_on_the_bad_page(tmp_path):
    f = tmp_path / "bad.html"
    f.write_text(BAD)
    got = {x["rule"] for x in pc.check([f])}
    assert got == RULES, f"missing {RULES - got}, extra {got - RULES}"
    assert not any("comment" in x["message"] for x in pc.check([f]))


def test_clean_page_is_quiet(tmp_path):
    f = tmp_path / "good.html"
    f.write_text(GOOD)
    assert pc.check([f]) == []


def test_internal_pages_skip_the_preview_card(tmp_path):
    f = tmp_path / "bad.html"
    f.write_text(BAD)
    assert "meta-preview" not in {x["rule"] for x in pc.check([f], internal=True)}


def test_noindex_pages_skip_the_preview_card(tmp_path):
    f = tmp_path / "private.html"
    f.write_text(BAD.replace("<title>", '<meta name="robots" content="noindex"><title>'))
    assert "meta-preview" not in {x["rule"] for x in pc.check([f])}


def test_project_under_a_folder_named_build_is_still_scanned(tmp_path):
    """Skip folders are matched inside the project only, not in the path above it."""
    project = tmp_path / "build" / "myapp"
    project.mkdir(parents=True)
    (project / "bad.html").write_text(BAD)
    (project / "node_modules").mkdir()
    (project / "node_modules" / "lib.css").write_text("a:focus { outline: none; }")
    found = pc.check([project])
    assert {x["rule"] for x in found} == RULES
    assert not any("node_modules" in x["file"] for x in found)


def test_command_line_exit_codes(tmp_path):
    bad, good = tmp_path / "bad.html", tmp_path / "good.html"
    bad.write_text(BAD)
    good.write_text(GOOD)
    assert pc.main([str(bad)]) == 2
    assert pc.main([str(good)]) == 0
