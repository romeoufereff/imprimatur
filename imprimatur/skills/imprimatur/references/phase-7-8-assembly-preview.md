# Phases 7–8 — Assembly and HTML preview (detail)

## Phase 7 — assembly is one script

```bash
python3 {PLUGIN}/scripts/assemble_deck.py --deck-dir D
```

writes `index.html` (the viewer, from the template embedded in the script, `slides` array
from `deck-state.json`) and `deck-metadata.json` (title, client, engagement, slide_count,
deck_path, `dials`, `deck_brief: "deck-brief.md"`, timestamps — sourced from
`deck-brief.md` + `deck-state.json`). Field reference and folder layout:
`deck-assembly.md`. The designer never builds the viewer; if a stray `index.html` exists
from an older run, the script overwrites it.

The same call makes the folder offline (`vendor/tailwind.css`, GSAP, any CDN library a slide
names) and prints one `offline:` line; exit 2 means no Tailwind CLI and nothing written, a
`WARNING: … NOT fully offline` names what still needs the network. Details and the proof
script: `deck-assembly.md`, "Offline by default".

Read `deck-metadata.json` back: `slide_count` must equal the number of `NN-*.html` files
(the `deck_consistency.py` hook flags drift on every write of this file).

### Adding or removing a slide later (review feedback, scope cut)

Every item, every time:

1. Add (`new_slide.py`) or archive (`_archive/<date>/`) the `NN-slug.html` file; update
   `deck-state.json` (`log_slide.py` for an added slide; remove the entry for an archived one).
2. If numbering shifted, renumber the affected files and their footer page numbers
   (`new_slide.py --page N` on re-created slides; an edit on the footer otherwise).
3. Re-run `assemble_deck.py` — it regenerates the `slides` array and `slide_count`.
4. `qa.py --deck-dir D --files <touched> --json`; at export, PDF page count must equal `slide_count`.
5. If the deck has motion (`deck-state.json` → `motion.enabled`): `choreograph.py --deck-dir D
   --files <touched>` — a body edit leaves that slide's spec STALE and `qa.py` fails it until
   re-choreographed (`references/motion.md`).

## Phase 7b — choreography (only when `motion.enabled`)

```bash
python3 {PLUGIN}/scripts/choreograph.py --deck-dir D            # one browser launch, every slide
python3 {PLUGIN}/scripts/choreograph.py --deck-dir D --summary  # one line per slide
```

Runs after assembly and after §5–6 are clear. Injects an insert-only block into each slide's
`<head>` (spec + `motion/motion.js`), writes `motion/motion.json`. The runtime is a no-op under
Playwright, so §8's `qa.py`, the PDF and the PPTX see the static slide; `qa.py` additionally
fails any slide whose animated end state is not pixel-identical to it. Full reference:
`references/motion.md`. A deck without the §1 opt-in never reaches this section.

### The motion thesis, the director by default, one direction

- **The thesis comes from the narrative.** On a motion deck the narrative writes `{DECK}/motion-thesis.md`, a
  motion thesis: the deck's motif, one deck-wide cut direction, the bookends (how the deck
  opens and closes), and 1–3 carry pairs (one thing that stays on screen across a cut; the
  designers mark them `data-carry`). Check it is there before 4a; missing → back to the
  narrative, never written by you. Its path goes into the motion director's prompt and into
  `motion-crit`'s, so both judge the deck against one intent.
- **One direction.** The thesis's cut direction is the transition's suffix, recorded once in
  `deck-state.json` → `motion.transition`: `push:down`, `push-depth:up`, `whip-pan:left`
  (`left`, `right`, `up` or `down`; a transition without a suffix keeps its own default). The
  whole deck uses that one direction; a per-slide `motion.dir` override is for a slide the
  thesis itself turns, not for variety.
- **The director by default.** Every motion deck gets one `motion-director` spawn for its
  slides that carry the point through a visual or an order: a chart, a diagram, a map, a
  timeline, a KPI row, a table, a process. `imprimatur next` lists them at 7b (a `bespoke`,
  `chart` or `pipeline` visual, or a brief or template that names one of those shapes; never a
  cover, divider, breather or closing). It does not wait for the deck to have opted into
  cinematic motion: the calm language gets story-driven scenes too, in its own ease. Title-only
  slides keep the auto plan.
- **Review sees the whole story.** At §9, on a motion deck, `python3 {PLUGIN}/scripts/motion_strip.py
  --deck {DECK} --out {DECK}/scratch/contact.png` writes the deck contact sheet (every slide's
  filmstrip on one page); hand the owner its path with the review page. You do not open it:
  the main session reads no image in a deck folder.

## Phase 8 — preview is a server and one summary, not a re-verification

```bash
python3 {PLUGIN}/scripts/qa.py --deck-dir D --json     # one browser launch; the whole deck
python3 -m http.server 8934 --directory "<deck>/"      # then http://localhost:8934/index.html
```

Prefer HTTP over `file://` so relative `@font-face` paths behave as they will at export.
The scaler fits the fixed 1920×1080 canvas to any window via `transform: scale(r)`; the
layout never re-flows, so what the user sees is what the PDF will contain.

Hand over the URL with the `qa.py` summary line (N slides, all PASS / which FAIL). Do **not**
screenshot slides yourself to re-verify them — the designer rendered the bespoke ones,
design-crit reviewed the bodies, and `qa.py` measured geometry; eighteen orchestrator
screenshots on a real deck added minutes and found nothing new. If a `qa.py` FAIL appears
here, it is a revision (`phase-5-6-audit-revision.md`), not a preview problem.

Things the user may notice that no script measures — say so if you see them in the one
look you take at the served index: fonts falling back to a system family (compare a bold
heading; the family label is `typography.familyLabel` in the pack manifest), gradient text
showing blue-rectangle artifacts (fonts 404 → `new_slide.py` did not localise them — re-run
it with `--force` on that slide), a broken image.

**Hand the preview over as a look-ahead, not an approval request.** Do not ask "does this
look good?" here — that question belongs to §9, after the harness is offered. Say: *"The
preview is up — next I'll open the review page so you can mark up anything you want changed."*
An acceptance given at the preview is feedback on the preview, not the review gate.

**Done when:** `index.html` + `deck-metadata.json` written by `assemble_deck.py` and read
back · whole-deck `qa.py` PASS · preview served · no sign-off question asked.
