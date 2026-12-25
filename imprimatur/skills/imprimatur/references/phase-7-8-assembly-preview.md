# Phases 7–8 — Assembly and HTML preview (detail)

## Phase 7 — assembly is one command

`imprimatur run 7` assembles and checks: `index.html` (the viewer, its `slides` array from
`deck-state.json`) and `deck-metadata.json` (title, client, engagement, slide_count,
deck_path, `dials`, `deck_brief`, timestamps — from `deck-brief.md` + `deck-state.json`), then
`check assembly` (viewer, metadata and slides agree on the count). Field reference and folder
layout: `deck-assembly.md`. The designer never builds the viewer; a stray `index.html` from an
older run is overwritten.

The same run makes the folder offline (`vendor/tailwind.css`, GSAP, any CDN library a slide
names) and prints one `offline:` line; a failure with no Tailwind CLI means nothing was
written, and a `WARNING: … NOT fully offline` names what still needs the network
(`deck-assembly.md`, "Offline by default"). On a motion deck `imprimatur run` without a step
goes straight on into 7b and 8.

### Adding or removing a slide later (review feedback, scope cut)

Every item, every time:

1. Add (a designer's new slide) or archive (`_archive/<date>/`) the `NN-slug.html` file;
   update `deck-state.json` (`imprimatur log` for an added slide; remove the entry for an
   archived one).
2. If numbering shifted, renumber the affected files and their footer page numbers (a
   re-created slide takes its page number; an edit on the footer otherwise).
3. `imprimatur run 7` — it regenerates the `slides` array and `slide_count`.
4. `imprimatur qa --files <touched> --json`; at export, the PDF page count must equal `slide_count`.
5. Motion deck: `imprimatur choreograph --files <touched>` — a body edit leaves that slide's
   spec STALE and QA fails it until re-choreographed (`motion.md`).

## Phase 7b — choreography (only when `motion.enabled`)

`imprimatur run 7b`, after assembly and after §5–6 are clear: the auto plan (one browser
launch: an insert-only block in each slide's `<head>`, spec + `motion/motion.js`, and
`motion/motion.json`; a slide whose parts the designer labelled plays the scene a script makes
from them), its summary (one line per slide), then — once the motion director has handed its
scenes in — the plan again with them merged, the motion gate
(`check motion`: the slides, every cut, determinism) and the contact sheet. While the director
is due, the run stops after the summary and says so. A scene that is late does not hold the deck:
where the script made one from the labels, `imprimatur run 7b --late` goes on with that. The runtime is a no-op under the browser
automation, so §8's QA, the PDF and the PPTX see the static slide; QA also fails any slide whose
animated end state is not pixel-identical to it. Full reference: `motion.md`. A deck without
the §1 opt-in never reaches this section.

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
- **The script by default, the director where something moves.** A labelled slide (`data-part`,
  `data-beat`) has its scene already. One `motion-director` spawn writes the scenes no label can
  say: the slides on the thesis's `Moves:` line, usually three or four, and of the slides that
  carry the point through a visual or an order (a chart, a diagram, a map, a timeline, a KPI row, a
  table, a process) those nobody labelled. `imprimatur next` lists them at 7b (never a
  cover, divider, breather or closing); when it lists none, nothing is spawned. It does not wait for the deck to have opted into
  cinematic motion: the calm language gets story-driven scenes too, in its own ease. Title-only
  slides keep the auto plan.
- **Review sees the whole story.** The contact sheet `run 7b` writes,
  `{DECK}/scratch/contact.png` (every slide's filmstrip on one page), goes to the owner with
  the review page at §9. You do not open it: the main session reads no image in a deck folder.

## Phase 8 — preview is a server and one summary, not a re-verification

`imprimatur run 8` (one browser launch, the whole deck), then
`imprimatur preview --deck-dir "<deck>"` in the background → the URL it prints
(`http://localhost:8934/index.html`, or the next free port). It stops by itself once the
acceptance is on record; so does the review page's server. A server left running keeps an
unattended session open: one deck's waited 88 minutes after its export. Prefer HTTP over `file://` so relative `@font-face` paths behave as they will at export. The scaler
fits the fixed 1920×1080 canvas to any window via `transform: scale(r)`; the layout never
re-flows, so what the user sees is what the PDF will contain.

Hand over the URL with the QA summary line (N slides, all PASS / which FAIL). Do **not**
screenshot slides yourself to re-verify them — the designer rendered the bespoke ones,
design-crit reviewed the bodies, and QA measured geometry; eighteen orchestrator screenshots
on a real deck added minutes and found nothing new. A QA FAIL here is a revision
(`phase-5-6-audit-revision.md`), not a preview problem.

Things the user may notice that no script measures — say so if you see them in the one
look you take at the served index: fonts falling back to a system family (compare a bold
heading; the family label is `typography.familyLabel` in the pack manifest), gradient text
showing blue-rectangle artifacts (fonts 404: that slide's fonts were not localised — a
designer re-creates it), a broken image.

**Hand the preview over as a look-ahead, not an approval request.** Do not ask "does this
look good?" here — that question belongs to §9, after the harness is offered. Say: *"The
preview is up — next I'll open the review page so you can mark up anything you want changed."*
An acceptance given at the preview is feedback on the preview, not the review gate.

**Done when:** `imprimatur run 7` PASS (and `run 7b` on a motion deck) · `imprimatur run 8`
PASS · preview served · no sign-off question asked.
