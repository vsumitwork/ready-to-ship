---
name: design-polish
description: The 17 design-polish rules to apply before publishing any frontend - website, web app, dashboard, landing page or HTML page - with an offline checker for the 13 mechanical ones. Use when building or changing anything people will look at in a browser, when the user says "ship it", "make it look finished", "it looks vibe-coded", "polish" or "best UI", or before a page is shared or goes live. Pairs with unslop-anything (which finds AI-template looks) if installed; this one finds the small finish details.
---

# Design polish

Every frontend gets this before anyone else sees it, without being asked. The ideas come from Charles Liu's (@charles.unemployed)
reel "17 Design Polish Tips to Give Claude (before you publish)". The wording, the checker and its tests here
are our own version of that list.

## Run the checker (offline, about 1 second, starts nothing)

The script is in this skill's `scripts/` folder (with a manual install: `~/.claude/skills/design-polish/scripts/`).

```bash
python <this skill's folder>/scripts/polish_check.py [--internal] <templates folder> <static folder>
```

- `--internal` for pages behind a login that are never shared as links (skips the preview-card rule). Pages
  marked `noindex` are skipped for that rule automatically.
- Exit 0 clean, 2 findings. `[fix]` = do it; `[minor]` = do it unless your design system says otherwise.
- **Your brand / design system wins** wherever it conflicts with this list.
- For a project with tests: copy `polish_check.py` into the project (for example `tools/polish_check.py`) and
  add a test that runs it on the pages and expects no findings, plus one proving it still catches a broken page.
  The example app's `tests/test_polish.py` in this plugin's repository is the template.
- Self-test of the checker: `python -m pytest` from the repository root (each of the 13 rules fires on a page
  built to break it, and stays quiet on a clean page).

## The 17 rules

Checked by the script (rule id in brackets):

| # | Rule | What to do |
|---|---|---|
| 2 | Meta tags + preview image (`meta-preview`) | Public pages: `description`, `og:title`, `og:image` (1200x630), `twitter:card`. A shared link otherwise shows a bare URL |
| 3 | 24 fps or more (`layout-animation`) | Animate `transform` and `opacity` only, never width/height/top/left/margin |
| 4 | All shades the same hue (`mixed-greys`) | Every grey in one hue family (all cool or all warm); pure #888 next to slate greys is a giveaway |
| 5 | Buttons on one line (`button-wrap`) | `white-space: nowrap` on buttons; shorten the label rather than wrap it |
| 6 | Eased gradients (`linear-gradient`) | No two-stop linear gradients between two colours: add eased in-between stops so no band shows |
| 7 | Slashed zeros in code (`slashed-zero`) | `code, pre, kbd { font-variant-numeric: slashed-zero; }` (0 vs O in IDs, keys, numbers) |
| 9 | Highlights stick out (`highlight-padding`) | `mark { padding-inline: .15em; margin-inline: -.15em; box-decoration-break: clone; }` |
| 11 | Keep the focus ring (`focus-ring`) | Never `outline: none` without a visible `:focus-visible` replacement |
| 12 | Nothing scrolls sideways (`sideways-scroll`) | No `100vw` widths, no fixed widths without `max-width`; check at 375 px wide in a browser |
| 13 | No thin small text (`thin-small-text`) | Weight 400+ below 14 px |
| 15 | Full screens in svh (`use-svh`) | `min-height: 100vh; min-height: 100svh;` (dvh for sticky panels) so mobile pages do not jump |
| 16 | Tint shadows on colour (`black-shadow`) | A shadow on a coloured surface uses a darker shade of that colour, not black |
| 17 | Hang the quote marks (`hang-quotes`) | `blockquote { hanging-punctuation: first; }` + a negative `text-indent` fallback |

Judgement (look at the page; the script cannot see these):

| # | Rule | What to check |
|---|---|---|
| 1 | Fewer alignment lines | Elements share as few left edges as possible; line things up to the same edges instead of many near-misses |
| 8 | Fade overlaps as a group | When overlapping elements fade, fade their shared parent, so the overlap does not show through |
| 10 | Use the design system | Colours, spacing, radii and type come from the project's tokens / brand sheet, not new one-off values |
| 14 | Urgency in words | Errors, warnings and deadlines say so in words (and an icon), never by red alone (colour-blind users) |

Also check in a real browser at phone width (375 px) and at desktop width: no sideways scroll, Tab shows a focus ring
on every control, and nothing jumps when the mobile address bar hides.

## Limits

The checker reads CSS files and `<style>` blocks. It does not run the page, so it can't see styles set by
JavaScript, utility classes (Tailwind and similar) or computed layout. A clean run means "none of the 13
patterns found", not "the page is polished".
