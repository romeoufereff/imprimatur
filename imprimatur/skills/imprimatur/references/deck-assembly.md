# Deck Assembly Guide

How to assemble the final deck from approved slides, including folder structure, HTML viewer template, and metadata.

---

## Step 1: Organize Slide Files

Create a deck folder with sequential numbering:

```
deck/
├── 01-cover.html
├── 02-big-idea.html
├── 03-problem.html
├── 04-solution.html
├── 05-architecture.html
├── 06-proof.html
├── 07-risks.html
├── 08-next-steps.html
├── fonts/              ← Deck-local font copies (populated by new_slide.py per slide; slides reference fonts/<file>)
├── Input/source-notes.md ← Extracted source facts (the source-extract role at intake), if sources were given
├── Input/source-tables.md ← The source's tables, copied as tables (same role), if the sources had any
├── deck-brief.md        ← Written by orchestrator at intake (dials, anti-refs, voice)
├── design-decisions.md  ← Design plan (orchestrator, 4a) + per-slide log (log_slide.py)
├── narrative-outline.md ← Outline + SLIDE BRIEFs, written by deck-narrative
├── deck-state.json      ← Progress + the slide list of record (references/state-tracking.md)
├── _archive/<date>/     ← Stale NN-*.html moved here before designers are spawned
├── scratch/<agent>/     ← Throwaway renders an agent looks at (`qa.py --render`, `motion_strip.py`, `render.py --out`): one folder per agent instance, `scratch/<role>-<chunk or slide id>/` (`brand-audit-03-05`, `design-crit-01-12`, `deck-designer-03-05`, `motion-crit-01-12`, `motion-director-07`, `review`: parallel instances of one role overwrote each other in a shared folder), never a fixed path outside the deck that a parallel auditor or a second deck overwrites. No script reads it
├── index.html          ← Written by scripts/assemble_deck.py (viewer template lives inside the script)
├── motion/             ← ONLY when deck-state `motion.enabled` and the pack has a motion block: viewer.js (+ motion.js, motion.json after §7b)
├── vendor/             ← Written by scripts/assemble_deck.py: tailwind.css (the deck's compiled utilities), GSAP for a motion deck, any npm file a slide loaded from a CDN — see "Offline by default"
├── deck-metadata.json  ← Written by scripts/assemble_deck.py (fields below)
├── slide-review.html   ← Generated at §9 by deck-review (click-to-comment harness)
└── annotations.json    ← Exported by the user from the harness; refined against, then review-clean
```

`slide-review.html` and `annotations.json` appear during the §9 Visual Review & Refine step
(see deck-review), not at assembly. PDF export is gated on `annotations.json` having zero `open`
comments.

`deck-brief.md` is created at intake (before narrative), not at assembly — just confirm
it's present in the folder here. It's the per-deck source of truth every sub-skill reads;
see `templates/deck-brief-template.md`.

**Naming convention:**
- Prefix: 2-digit slide number (01, 02, ... 99)
- Separator: hyphen (-)
- Suffix: descriptive slide title in kebab-case (lowercase, hyphens)
- Extension: .html

**Example:** `03-problem-statement.html`, `05-technical-architecture.html`

---

## Step 2: Create index.html

**You do not do this by hand:** `python3 {PLUGIN}/scripts/assemble_deck.py --deck-dir D`
writes `index.html` — the viewer template is embedded in the script (`INDEX_TEMPLATE`) —
with the `slides` array taken from `deck-state.json`, and `deck-metadata.json` (Step 3) in
the same call. A viewer that misbehaves is fixed by re-running the script, never by editing
the file.

The index.html file provides:
- Slide viewer (displays HTML slides in an iframe)
- Navigation buttons (prev/next)
- Slide counter (current / total)
- Keyboard shortcuts (arrow keys to navigate; `N` opens the presenter view: a second window with
  the slide on stage, the next one, the slide's speaker notes and timers, driven by the keys of
  either window. The notes are read from the slides when the script runs, so re-assemble after
  editing them)

When the deck opted into motion at §1 (`deck-state.json` → `motion.enabled: true`) **and** the
pack declares a `motion` block, the script writes the two-stage motion viewer instead and
copies `motion/viewer.js` beside it: the same controls, plus a transition between slides
(`crossfade` / `push` / `zoom-through` from the pack, overridable per deck), `→` advancing
build-in steps before the slide, `S` toggling motion (persisted), `F` fullscreen,
`index.html?static=1` forcing the static deck. A deck without the opt-in gets the plain viewer
byte-for-byte — motion costs a static deck nothing. `deck-metadata.json` records which one
was written (`motion.enabled`).

Verify after assembly: open it in a browser — all slides load, prev/next work, the counter
shows the right total, arrow keys navigate.

---

## Offline by default

The same call makes the folder play with no network, because a deck is presented in rooms
whose network nobody checked. Nothing in the pack is edited; the change is made in the
deck's copies of the slides and it is reversible byte for byte.

| A slide used to fetch | The deck now carries | How the slide points at it |
|---|---|---|
| the Tailwind Play CDN runtime | `vendor/tailwind.css`: every slide's utilities, compiled once with the Tailwind CLI 3.4.17 (the version the CDN serves) from the slides' own inline config | the CDN tag and the config stay in the head as inert `type="text/plain"` scripts; a `<link data-offline="tailwind">` is the last thing in the head, where the runtime put its `<style>` |
| GSAP, from the motion block | `vendor/gsap.min.js`, `MotionPathPlugin.min.js` (3.14.2, motion decks only) | `data-gsap="vendor/gsap.min.js"`, written by `choreograph.py` whenever the file is there |
| a library on `cdn.jsdelivr.net/npm` (a chart library) | `vendor/<pkg>@<range>/…` with the package's licence | `src="vendor/…"`, the original URL kept in `data-cdn-src` |

- **`--cdn`** builds the old network-dependent deck and turns an offline one back. Use it only
  when the user asks for it.
- **No Tailwind CLI** (no Node.js, or no network for the one-time install into
  `~/.cache/imprimatur`): the script exits 2 and writes nothing. It never hands back a CDN deck
  that looks like an offline one. Install Node.js, or tell the user and re-run with `--cdn`.
- **A URL the script cannot fetch** (an image on someone's server) stays, is printed as a
  warning and recorded in `deck-metadata.json` → `offline.remote`; `offline.complete` is then
  `false`. Bring the file into `assets/` and re-run.
- **The stylesheet is a build product.** A class added to a slide after assembly is not in it.
  `qa.py` rebuilds it on its own before it renders, so a revision round that ends in `qa.py`
  leaves the folder current; the export gate blocks an export from a stale folder;
  `assemble_deck.py --check-offline` says which it is without writing. After a hand edit with
  no `qa.py` run, re-run `assemble_deck.py` (then `choreograph.py` for a motion deck). Both are
  idempotent: a second run changes no byte.
- **Proof:** `python3 {PLUGIN}/scripts/verify_offline_deck.py --deck-dir D` opens every slide
  and the viewer with the network blocked and fails on a request that leaves the folder, a
  console error, a slide more than 1.0 mean absolute difference (0–255, the html-export
  threshold) from its CDN twin, motion that fell back to static, or a cut that did not
  animate. It needs the network once, for the twin; `--no-reference` skips the pixel
  comparison and says so.
- An existing CDN deck is converted in place by the same two commands.

---

## Step 3: Create Metadata File

Create `deck-metadata.json` to track deck info for the render step:

```json
{
  "title": "SAP BW Modernization: From Batch to Real-Time",
  "client": "PharmaCore Inc.",
  "engagement": "Data Platform Modernization",
  "project_id": "ENG-2026-001",
  "audience": "executive",
  "deck_type": "pitch",
  "slide_count": 8,
  "deck_path": "/path/to/deck/",
  "deck_url": "file:///path/to/deck/index.html",
  "deck_brief": "deck-brief.md",
  "dials": { "density": "sparse", "variance": "high" },
  "created_at": "2026-05-21T10:30:00Z",
  "completed_at": "2026-05-21T15:30:00Z",
  "version": "1.0",
  "status": "ready_for_render"
}
```

**Required fields:**
- `title`: Deck title from cover slide
- `client`: Client name (from brief)
- `engagement`: Engagement/project name (from brief)
- `slide_count`: Total slides in deck
- `deck_path`: Full path to deck folder
- `status`: Set to "ready_for_render"

**Optional fields:**
- `exports`: written at §10 — `{ "pdf": "<file>", "pptx": "<file>" }`, whichever the user chose
- `project_id`: Engagement ID (from brief context)
- `audience`: Target audience type
- `deck_type`: Pitch / status-update / capability-brief / etc.
- `version`: Version number if tracking revisions
- `created_at` / `completed_at`: Timestamps for tracking

---

## Assembly Checklist

- [ ] All N slide HTML files present in deck folder (01-, 02-, ... NN-)
- [ ] `deck-brief.md` present in deck folder (written at intake)
- [ ] Slide filenames use kebab-case naming (lowercase, hyphens)
- [ ] index.html created with correct `slides` array
- [ ] Tested index.html in browser (all slides load, nav works, keyboard works)
- [ ] deck-metadata.json created with required fields
- [ ] Metadata title matches deck title
- [ ] Metadata slide_count matches actual slide count
- [ ] All filepaths are absolute (not relative) in metadata
- [ ] Ready for §8 HTML preview

---

## Troubleshooting

**Problem:** Index.html opens but slides don't load

**Solution:** Check slide filenames match the `slides` array exactly (case-sensitive, no spaces, correct extension)

**Problem:** Navigation buttons don't work

**Solution:** Check browser console for JavaScript errors. Verify slides array is properly formatted JSON.

**Problem:** Keyboard navigation doesn't work

**Solution:** Make sure index.html window has focus (click on the slide first). Some browsers require this.

**Problem:** Slide counter shows wrong total

**Solution:** Count items in `slides` array — must match actual slide files in folder.

---

## Next Steps

Once assembly is complete and tested, move to §8 HTML preview with:
- Full path to deck folder
- Metadata JSON object
- Expected output format (PDF, PPTX, HTML, etc.)

See SKILL.md section 8 (RENDER HANDOFF) for handoff format.
