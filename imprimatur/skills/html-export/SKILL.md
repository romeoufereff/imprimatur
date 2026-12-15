---
name: html-export
description: |
  Exports an assembled deck to ONE self-contained, offline .html file; use when the user says "export to HTML", "give me a single file I can open anywhere", "send the deck with its animations" or asks for a shareable web version of the deck. The file presents exactly like index.html (transitions, motion scenes, keys, static fallback).
compatibility: "Bash, Read; python: playwright, Pillow (verification only); node + npm (Tailwind CLI is installed once into ~/.cache/imprimatur)"
license: MIT for the pipeline logic; GSAP in vendor/ keeps its own terms, see vendor/GSAP-LICENSE.md
metadata:
  author: Roman Iuferev
---

# HTML Export Skill

One `.html`, no network at view time, no sibling files.

## Quick start

```bash
python3 "{PLUGIN}/skills/html-export/scripts/export_html.py" --deck-dir "/path/to/deck/" --output "/path/to/deck.html"
python3 "{PLUGIN}/skills/html-export/scripts/verify_html_export.py" --deck-dir "/path/to/deck/" --html "/path/to/deck.html"
```

The first exports; the second is the export's verify (§ Verify).

## Pipeline position & gate

Only after §9 is review-clean, like the PDF and PPTX exports; the orchestrator runs it in an
export subagent, alongside the others when the user wants more than one format. The export
gate runs first, inside `export_html.py` itself (`scripts/gates.py`: open review comments,
review on record, fact record, every slide approved, a current whole-deck QA pass and
motion-harness pass, waivers, copy lint) and there is no bypass flag. `imprimatur export html` records the
file in `deck-metadata.json` (`"exports": {"html": "<file>"}`) once it verified; run the script
directly and the orchestrator records it.

Either `index.html` that `assemble_deck.py` writes exports: the **motion viewer** (a deck that
opted into motion on a pack with a `motion` block: `window.__DECK`, `motion/viewer.js`) and the
**plain viewer** of a static deck (one frame, Prev / Next, arrow keys). The file presents like
the `index.html` it came from; for a static deck the verify expects no transitions and no R /
End / Home keys, which that viewer does not have.

## Verify

One command, PASS or FAIL (exit 0 / 1):

```bash
python3 "{PLUGIN}/skills/html-export/scripts/verify_html_export.py" --deck-dir "<deck>" --html "<file>.html"
```

It must print PASS: zero blocked network requests, zero console errors, no file reads beyond
the page, forward and back arrow navigation with transitions observed, per-slide MAE against
the original slides ≤ 1.0 (same metric as `check_motion.py`), `?static=1` static on every
slide. Note: a slide entered through a `zoom-blur` transition can sit up to ~0.8 MAE from a
bare render; `index.html` shows the same residue, so it is the viewer's, not the export's.

`scripts/test_export_static.py` exports and verifies a scratch deck without motion the same way.
`scripts/test_export_carry.py` is the engine's own test of this export (validate_all, full run):
it builds a scratch deck with two carried pairs, exports it, verifies it and walks it with key
presses. It is the one caller of `export_html.build()` without the gate, on its own scratch deck
only; never use it to export a deck.

Nothing here needs a person; the user opening the file is a look at the deliverable, not a
check.

## Report

The export subagent hands back, in this shape (the orchestrator's §10 asks for exactly this):

```
HTML  <absolute path>  ·  <N> slides (deck: <N>), <size> KB  ·  verify: PASS | FAIL — <each reason>
warnings: <none | export_html.py's theme-mismatch warning, the worst-MAE slide, and the export summary's waived findings>
```

## How it works

- Tailwind is compiled ahead of time with the Tailwind CLI 3.4.17 (the version the Play CDN serves)
  against the slides' own inline config, into one stylesheet; no JIT runtime ships. A warning is
  printed if the pack's `tailwind.config.js` theme differs from what the slides carry.
- GSAP 3.14.2 (and MotionPathPlugin when a scene travels) comes from `vendor/`.
- The compile and the vendored GSAP are the ones `assemble_deck.py` uses to make the deck folder
  offline (`scripts/deck_offline.py`); the export reads a folder in either form. A library the
  folder already carries (`vendor/<pkg>@<range>/`, a chart library) is embedded like any asset; in
  a deck built with `--cdn` it is still a network fetch, and the export warns.
- Fonts, images and `motion.js` are embedded once as base64; the page turns them into `blob:` URLs
  at boot and every slide document (an iframe `srcdoc`) points at those.
- The viewer is the deck's own `motion/viewer.js` with one line patched (`src` becomes `srcdoc`).
  Keys, transitions, step reveals, `S`/`R`/`F`, `?static=1` are unchanged.

## Limits

First run needs network once to install the Tailwind CLI. Classes that scripts add at runtime and
that appear nowhere in the slide source are not compiled. A deck without the motion viewer
cannot be exported (§ Pipeline position & gate).
