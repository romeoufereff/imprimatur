---
name: pdf-export
description: |
  Exports a folder of HTML slides to one merged, pixel-faithful PDF; use whenever the user says "export to PDF", "render the slides as PDF" or "convert the HTML deck to PDF", or when the pipeline reaches export. Renders by Playwright element screenshots, never page.pdf, so gradient text, custom fonts and wrapping survive.
compatibility: "Bash, Read, Write; python: playwright, Pillow, numpy, pypdf (or PyPDF2); playwright install chromium"
license: MIT for the pipeline logic; the design-system pack it drives carries its own terms — see LICENSE.md
metadata:
  author: Roman Iuferev
---

# PDF Export Skill

Converts HTML slide files → individual PDFs → merged single PDF.

## Quick start

```bash
python3 "{PLUGIN}/skills/pdf-export/scripts/batch_convert.py" \
  --deck-dir "/path/to/deck/" \
  --output "/path/to/output.pdf" \
  --slide-selector "#slide" \
  --glob "[0-9]*.html"
python3 "{PLUGIN}/skills/pdf-export/scripts/verify_pdf_export.py" \
  --deck-dir "/path/to/deck/" --pdf "/path/to/output.pdf"
```

The first finds the matching `.html` files in `--deck-dir` (sorted), renders each to a
temporary per-slide PDF, then merges them and cleans up the temps. The second is the
export's verify (§ Verify).

**Glob discipline:** orchestrator decks name slides `NN-slug.html`, so pass
`--glob "[0-9]*.html"`. The default `*.html` would also sweep up `index.html` (the deck
viewer) and `slide-review.html` (the review harness) as extra PDF pages. The script
skips those two filenames defensively either way, but be explicit. It does **not** read
`deck-state.json`: an orphan `NN-*.html` left on disk becomes a page, which the verify's
count check catches (archive orphans first — `imprimatur` §4b).

**Render at the native 1920×1080 viewport only.** The slide's own scaler fits the canvas
via `transform: scale()`, and the element screenshot captures the fixed 1920×1080 box —
a different viewport buys you nothing and historically (with the old resize-based scaler)
caused real text re-wrapping that made the PDF diverge from the HTML.

## Pipeline position & gate

Only after §9 is review-clean (zero open annotations + explicit user acceptance); the
orchestrator runs it in an export subagent, alongside pptx-export or html-export when the user
wants more than one format. `batch_convert.py` runs the export door at entry
(`scripts/gates.py`) and refuses while an annotation is open, when no review round is
recorded, on an unclean fact record, on a slide not approved, without a whole-deck QA pass
(and on a motion deck a motion-harness pass) on the files as they are now, on more waivers than
the pack allows, or on a copy-lint FAIL nobody waived; there is no bypass flag. `imprimatur export pdf` records the file in
`deck-metadata.json` (`"exports": {"pdf": "<file>"}`) once it verified; run the script directly
and the orchestrator records it.

## Verify

One command, PASS or FAIL (exit 0 / 1; 2 when the PDF or deck cannot be read):

```bash
python3 "{PLUGIN}/skills/pdf-export/scripts/verify_pdf_export.py" --deck-dir "<deck>" --pdf "<file>.pdf"
```

It checks, with no viewer and no platform tool:

1. **Count** — pages = the deck's slides (`deck-state.json` → `slides[]`, else the
   `[0-9]*.html` files).
2. **Size** — every page is the pack's canvas at the export's DPI:
   `points = pixels / DPI × 72` with pixels = canvas × scale and DPI = 96 × scale, so
   canvas × 0.75 pt at any scale (3840×2160 @ 192 DPI → 1440×810 pt).
3. **Not blank** — each page carries ink (the blind-crit evidence gate's rule).
4. **Each page is its slide** — the page image against the picture the export kept of that
   slide (`<deck>/scratch/pdf-export/`, with its pages.json: the PDF's sha256 and every file the
   render loaded), MAE ≤ 1.0 (the metric and bar of `verify_html_export.py` and
   `check_motion.py`; the JPEG page costs about 0.2–0.7, a wrong or stale page 10+). A page
   whose inputs changed since the export, or another PDF, is rendered fresh by the exporter's
   own `render_png()`; `--fresh-render` renders every page fresh.

`--no-render` runs 1–3 only (no browser); `--json` prints the report; `--scale` must match an
export made with a non-default `--scale`.

Nothing here needs a person. Optional, macOS only, after the scripted check: a Quick Look
thumbnail of a page to show someone (`qlmanage -t -s 1400 -o <dir> <pdf>`). It is a look, not
a check: Preview and Quick Look fit every page to the window, so size and DPI are invisible
there.

## Report

The export subagent hands back, in this shape (the orchestrator's §10 asks for exactly this):

```
PDF  <absolute path>  ·  <N> pages (deck: <N> slides)  ·  verify: PASS | FAIL — <each reason>
warnings: <none | every ⚠️ line batch_convert.py printed, and the export summary's waived findings>
```

## When to use

- User has a directory of HTML slide files and wants a PDF deck
- Slides use Tailwind CSS (CDN or local), custom @font-face, or gradient text
- Standard Playwright `page.pdf()` produced clipped text or gradient bleed artifacts

## Scripts

| Script | Purpose |
|--------|---------|
| `scripts/batch_convert.py` | Main entry point — batch render + merge |
| `scripts/pdf_renderer.py` | Single-file renderer (Playwright element screenshot); `render_png()` is the screenshot the verify reuses |
| `scripts/server.py` | Local HTTP server (fixes @font-face absolute paths + CDN) |
| `scripts/verify_pdf_export.py` | The verify: count, size, blank, each page against a fresh render |

## How it works (why it doesn't break)

Three root-cause fixes are baked into this pipeline:

1. **Fonts load correctly** — HTTP server serves from filesystem root (`/`), so
   absolute-path `@font-face` URLs like `/Users/name/fonts/Font.ttf` resolve as
   `http://127.0.0.1:PORT/Users/name/fonts/Font.ttf`. Without this, Playwright
   404s on fonts and falls back to system fonts with different metrics, causing
   text to overflow and get clipped.

2. **Screen media before load** — `page.emulate_media("screen")` is called before
   `page.goto()`. Tailwind generates utility classes based on the active media type
   at render time, so calling it after the fact doesn't fix layout.

3. **Element screenshot, not page.pdf()** — `page.pdf()` internally switches
   Chromium to print media regardless of `emulate_media()` settings. This triggers
   a re-layout that breaks text wrapping on long gradient-text headings. Instead,
   we screenshot the slide DOM element directly (in screen mode), then convert
   the PNG to a PDF page via Pillow.

## Slide selector

The selector identifies the single slide container element. Common values:

| HTML pattern | Selector |
|---|---|
| `<div id="slide">` | `#slide` (default) |
| `<div class="slide">` | `.slide` |
| `<section>` | `section` |

If the selector isn't found, the renderer falls back to a full-viewport screenshot.

## Viewport & DPI

Default viewport is `1920×1080` (16:9). `device_scale_factor=2` produces a
3840×2160 screenshot saved at 192 DPI → 20in × 11.25in in the PDF (correct
physical size for a 16:9 presentation at 96 DPI screen resolution).

Override for non-standard slides:

```bash
python3 "{PLUGIN}/skills/pdf-export/scripts/batch_convert.py" \
  --deck-dir "/path/to/deck/" \
  --output "out.pdf" \
  --viewport-width 2560 \
  --viewport-height 1440 \
  --scale 1
```

## Troubleshooting

**Blue rectangle artifact at end of gradient text**
→ Font failed to load, system font is wider, text overflows and the gradient
  background bleeds. Check that `--deck-dir` is accessible from filesystem root.

**Blank / white slides**
→ Check the slide selector. Run with `--debug` to save individual slide PNGs
  alongside the PDFs for inspection.

**Wrong page count (e.g., 22 pages for 11 slides)**
→ You're using `page.pdf()` somewhere — this skill uses element screenshots only. Or an
  orphan `NN-*.html` is on disk (the verify names the count; archive it).

**Tailwind classes not applying**
→ The Tailwind CDN must respond before screenshot. The built-in wait checks for
  `--tw-` CSS variables in injected `<style>` tags (10s timeout).

**"The PDF looks smaller / different than the HTML" (in Preview.app or any viewer)**
→ Almost certainly the viewer, not the render. macOS Preview auto-fits every page to the
  window, so declared page size / DPI changes are **invisible** — do not burn time tuning
  DPI. Settle the dispute with measurements: the verify's size and match checks, or load the
  HTML at two different viewports in Playwright and compare an element's width ÷ slide width
  ratio (must be identical), and compare the same ratio in the rendered PNG. If ratios match,
  parity is proven; if they don't, the slide's scaler is re-laying-out the DOM — see next item.

**Text wraps differently in the PDF than in the browser**
→ Symptom of the retired resize-based scaler (`s.style.width = computed px`), which
  re-layouts the slide at every viewport. The canonical scaler keeps `#slide` at a fixed
  1920×1080 and applies `transform: scale(r)`. `validate.py` fails slides carrying the
  legacy pattern.
