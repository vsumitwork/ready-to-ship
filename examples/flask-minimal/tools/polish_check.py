"""Design polish check: the mechanical half of the 17 design-polish rules (SKILL.md next to this folder).
Offline, standard library only, reads files, runs nothing. Usage:

    python polish_check.py [--internal] [--json] <dir or file> ...

Scans .html .htm .jinja .j2 .css .scss .jsx .tsx .vue .svelte. --internal = pages behind a login that
search engines and link previews never see (skips the meta-tag / preview-image rule). A page marked
noindex is treated the same way.
Exit 0 = clean, 2 = findings, 1 = usage error. Each finding: path:line  rule  [fix|minor]  message.
The judgement half (alignment lines, one design system, fades as a group, urgency in words) is in SKILL.md.
"""
import argparse
import colorsys
import json
import re
import sys
from pathlib import Path

EXTS = {".html", ".htm", ".jinja", ".j2", ".css", ".scss", ".jsx", ".tsx", ".vue", ".svelte"}
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "dist", "build", "__pycache__", "vendor", ".next"}

BLOCK = re.compile(r"([^{}]*)\{([^{}]*)\}", re.S)
COLOR = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\([^)]*\)|hsla?\([^)]*\)")


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def css_parts(path, text):
    """(css_text, offset) chunks: the whole file for CSS, <style> blocks for HTML-like files. Comments are
    blanked (same length, newlines kept) so line numbers stay right and a comment is never a selector."""
    def blank(css):
        return re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), css, flags=re.S)
    if path.suffix in (".css", ".scss"):
        return [(blank(text), 0)]
    return [(blank(m.group(1)), m.start(1)) for m in re.finditer(r"<style[^>]*>(.*?)</style>", text, re.S | re.I)]


def parse_color(s):
    s = s.strip().lower()
    try:
        if s.startswith("#"):
            h = s[1:]
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
            return r, g, b, 1.0
        nums = [float(x.strip().rstrip("%")) for x in re.split(r"[ ,/]+", s[s.index("(") + 1:-1]) if x.strip()]
        if s.startswith("rgb"):
            a = nums[3] if len(nums) > 3 else 1.0
            return nums[0] / 255, nums[1] / 255, nums[2] / 255, a if a <= 1 else a / 100
        if s.startswith("hsl"):
            r, g, b = colorsys.hls_to_rgb(nums[0] / 360, nums[2] / 100, nums[1] / 100)
            return r, g, b, nums[3] if len(nums) > 3 else 1.0
    except (ValueError, IndexError):
        return None
    return None


def hls(c):
    h, l, s = colorsys.rgb_to_hls(*c[:3])
    return h * 360, l, s


def px(value):
    m = re.match(r"\s*([\d.]+)\s*(px|rem|em)?", value)
    if not m:
        return None
    n = float(m.group(1))
    return n * 16 if m.group(2) in ("rem", "em") else n


def check(paths, internal=False):
    files = []
    for p in paths:
        p = Path(p)
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            # relative parts only: a project that lives under a folder called "build" is still scanned
            files += [f for f in p.rglob("*") if f.suffix.lower() in EXTS and f.is_file()
                      and not (set(f.relative_to(p).parts[:-1]) & SKIP_DIRS)]
    out = []

    def add(f, line, rule, msg, level="fix"):
        out.append({"file": str(f), "line": line, "rule": rule, "level": level, "message": msg})

    all_css, html_text, blocks = "", "", []
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        if f.suffix not in (".css", ".scss"):
            html_text += text
        for css, off in css_parts(f, text):
            all_css += css
            for m in BLOCK.finditer(css):
                blocks.append((f, line_of(text, off + m.start(2)), m.group(1).strip().split(";")[-1].strip(),
                               m.group(2), text, off + m.start(2)))
        # 2 | meta tags + preview image (public pages only)
        if not internal and re.search(r"<head[\s>]", text, re.I) and "noindex" not in text.lower():
            for need, what in (("og:image", "a preview image (og:image)"), ("og:title", "og:title"),
                               ('name="description"', "a meta description"), ("twitter:card", "twitter:card")):
                if need not in text:
                    add(f, line_of(text, text.lower().index("<head")), "meta-preview",
                        f"Shared links show no card: add {what}.")

    for f, ln, sel, body, text, pos in blocks:
        b = body.lower()
        decl = {k.strip(): v.strip() for k, v in (d.split(":", 1) for d in b.split(";") if ":" in d)}
        # 11 | keep the focus ring
        if re.search(r"outline\s*:\s*(none|0)\b", b) and ":focus-visible" not in sel and ":focus-visible" not in all_css:
            add(f, ln, "focus-ring", f"`{sel}` removes the focus outline and nothing replaces it on :focus-visible.")
        # 15 | full screens in svh, not vh (mobile address bar makes vh jump)
        for prop in ("height", "min-height", "max-height"):
            v = decl.get(prop, "")
            if re.search(r"\b\d+vh\b", v) and not re.search(r"[sdl]vh", b):
                add(f, ln, "use-svh", f"`{sel}` {prop}: {v}. Use svh (or dvh), with vh only as a fallback line.")
        # 12 | nothing scrolls sideways
        if re.search(r"(?<![-\w])(min-)?width\s*:\s*100vw", b):
            add(f, ln, "sideways-scroll", f"`{sel}` width: 100vw is wider than the page when a scrollbar shows.")
        w = decl.get("width") or decl.get("min-width")
        if w and (px(w) or 0) >= 700 and "px" in w and "max-width" not in decl:
            add(f, ln, "sideways-scroll", f"`{sel}` is fixed at {w} with no max-width: it scrolls sideways on a phone.")
        # 13 | no thin fonts on small text
        fw, fs = decl.get("font-weight", ""), decl.get("font-size", "")
        if fw in ("100", "200", "300", "lighter") and fs and (px(fs) or 99) < 14:
            add(f, ln, "thin-small-text", f"`{sel}` is weight {fw} at {fs}: too thin to read at that size.")
        # 3 | 24 fps or more: animating layout properties drops frames
        for prop in ("transition", "transition-property", "animation"):
            v = decl.get(prop, "")
            if re.search(r"\b(width|height|top|left|right|bottom|margin[\w-]*|padding[\w-]*)\b", v):
                add(f, ln, "layout-animation", f"`{sel}` animates a layout property ({v}): use transform/opacity.")
        # 6 | eased gradients, not two-stop linear ones
        for gm in re.finditer(r"linear-gradient\(([^;]*?)\)\s*(?:[,;]|$)", b):
            stops = COLOR.findall(gm.group(1))
            cols = [parse_color(c) for c in stops]
            if len(stops) == 2 and all(c and c[3] > 0.5 for c in cols) and \
                    max(abs(a - b2) for a, b2 in zip(cols[0][:3], cols[1][:3])) > 0.08:
                add(f, ln, "linear-gradient", f"`{sel}` two-stop linear gradient: add eased in-between stops "
                                              "so it has no visible band.", "minor")
        # 16 | tint shadows on coloured backgrounds
        bg = decl.get("background-color") or decl.get("background", "")
        bgc = [parse_color(c) for c in COLOR.findall(bg)]
        sh = decl.get("box-shadow", "")
        if sh and bgc and bgc[0] and hls(bgc[0])[2] > 0.25 and 0.1 < hls(bgc[0])[1] < 0.9 and \
                re.search(r"rgba?\(\s*0\s*[, ]\s*0\s*[, ]\s*0|#000\b|black", sh):
            add(f, ln, "black-shadow", f"`{sel}` has a black shadow on a coloured background: tint it with the "
                                       "background's hue.")

    # 4 | all shades the same hue (mixed grays are a common AI tell)
    greys = {}
    for c in set(COLOR.findall(all_css)):
        pc = parse_color(c)
        if pc and pc[3] > 0.5:
            h, l, s = hls(pc)
            if 0.06 < l < 0.97 and s < 0.25 and (s * min(l, 1 - l) * 2) < 0.12:
                greys[c] = (h, s)
    tinted = {c: v for c, v in greys.items() if v[1] > 0.03}
    if tinted:
        hues = sorted(v[0] for v in tinted.values())
        gaps = [(hues[(i + 1) % len(hues)] - hues[i]) % 360 for i in range(len(hues))]
        spread = 360 - max(gaps) if len(hues) > 1 else 0
        pure = [c for c, v in greys.items() if v[1] <= 0.03]
        if spread > 40 or (pure and len(tinted) >= 2):
            add(files[0] if files else "", 1, "mixed-greys",
                f"Greys of different hues ({', '.join(sorted(tinted)[:6])}"
                + (f"; pure grey {', '.join(sorted(pure)[:3])}" if pure else "") + "): give every grey one hue.")
    # 5 | buttons on one line
    if re.search(r"<button|type=[\"']?submit|class=[\"'][^\"']*\bbtn\b", html_text, re.I):
        btn_rules = [b for (_f, _l, sel, b, _t, _p) in blocks if re.search(r"\bbutton\b|\.btn\b|\.button\b", sel)]
        if not any("nowrap" in b for b in btn_rules):
            add(files[0] if files else "", 1, "button-wrap", "No button rule has `white-space: nowrap`: a long label "
                                                             "wraps onto two lines on a narrow screen.")
    # 7 | slashed zeros in code
    if re.search(r"<(code|pre|kbd)\b", html_text, re.I) and "slashed-zero" not in all_css:
        add(files[0] if files else "", 1, "slashed-zero", "Code is shown but zeros are not slashed: "
                                                          "`code, pre, kbd { font-variant-numeric: slashed-zero; }`.", "minor")
    # 17 | hang the quote marks
    if re.search(r"<blockquote\b", html_text, re.I) and "hanging-punctuation" not in all_css \
            and not re.search(r"blockquote[^{]*\{[^}]*text-indent\s*:\s*-", all_css):
        add(files[0] if files else "", 1, "hang-quotes", "Quotes are not hung: `blockquote { hanging-punctuation: "
                                                         "first; }` plus a negative text-indent fallback.", "minor")
    # 9 | highlights stick out past the text
    if re.search(r"<mark\b", html_text, re.I) and not re.search(r"mark[^{]*\{[^}]*padding", all_css):
        add(files[0] if files else "", 1, "highlight-padding", "<mark> has no padding: let the highlight stick out "
                                                               "past the letters (padding-inline + "
                                                               "box-decoration-break: clone).", "minor")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Design polish check (offline).")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--internal", action="store_true", help="pages behind a login: skip the preview-card rule")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    found = check(a.paths, a.internal)
    if a.json:
        print(json.dumps(found, indent=1))
    else:
        for x in found:
            print(f"{x['file']}:{x['line']}  {x['rule']:<18} [{x['level']}] {x['message']}")
        print(f"{len(found)} finding(s): {sum(x['level'] == 'fix' for x in found)} to fix, "
              f"{sum(x['level'] == 'minor' for x in found)} minor.")
    return 2 if found else 0


if __name__ == "__main__":
    sys.exit(main())
