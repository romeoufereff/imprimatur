# Phase 4 — Design coordination (detail)

Read on entering phase 4. `SKILL.md` §4 carries the procedure; this file carries the plan
step in full, the spawn prompt, the archive step, and why the constraints exist.

## 4a · The design plan — before any slide

The orchestrator, not the designer, decides accent and template for every slide, once.
Chunk agents then run in parallel without needing each other's output.

1. `python3 {PLUGIN}/scripts/pack_inventory.py --deck-dir {DECK}` — what this pack actually ships. Never name
   a template you did not see listed.
2. For each SLIDE BRIEF in `narrative-outline.md`, map `Structure:` + `Visual:` to a layout
   via `content-shape-map.md`, pick the pack template that provides it (prefer `-focal` /
   `-asymmetric` / `-compact` variants on a `high`-variance deck), and write the row into
   `design-decisions.md` (`| # | NN-slug.html | <stem> | <visual> | <focal ≤ 12 words> | planned |`).
3. Lock the accent as a `Locked choices` bullet (`- accent: <role>`) plus any cross-slide
   constraint the brief implies (icon style, chart colour mapping). If a locked choice needs
   CSS to hold across the deck — a gradient override or a token remap — write it **once**
   as `{DECK}/deck-overrides.html` (a `<style>`/`<script>` fragment); `new_slide.py` injects
   it into every slide's `<head>` at copy time and the head-identity check tolerates it.
   Never ask the designer to retype an override per slide (one real deck carried the same
   459-character block as a hand Edit on all eleven).
   **A co-brand lockup is declared, not pasted.** Copy the client's logo (PNG or SVG,
   transparent background, dark ink) into `{DECK}/assets/` and add to `deck-state.json`:
   `"cobrand": {"logo": "assets/<client>.png", "position": "left"}` (optional `"name"` for
   the alt text, optional `"sizes"` — defaults: content 22 px client mark + 24 px gap,
   cover 48 px + 40 px; the pack logo keeps the template's own height). Do it before the
   first `new_slide.py` call: every copy then carries the client mark left of the pack logo,
   centres aligned, rendered white where the template's logo is white — the designer never
   touches the logo row and no agent runs a deck-local script. Slides created before the
   declaration: `python3 {PLUGIN}/scripts/cobrand.py --deck-dir {DECK}` (idempotent).
   `qa.py` then measures every lockup (both marks present, client mark left with the
   declared gap and size, one vertical centre ±2 px, the same bottom offset as the other
   content slides, white client mark exactly when the pack logo is white) and FAILs a slide
   that breaks it. Why: on 2026-10-20 designers hand-pasted a 23 KB base64 wordmark per
   slide and truncated it twice, the deck's own helper script was denied to subagents, and
   `data-logo="ok"` exempted the lockup from every check.
4. `python3 {PLUGIN}/scripts/plan_check.py --deck-dir D` — fix every violation it prints
   (max repeats, adjacent repeat on `high`, min visual slides, breather cadence, hero moment)
   until it says PASS. A storyline fixed in advance that cannot take a breather: the owner can
   waive that one rule (`plan.cadence`, `taste-dials.md` § VARIANCE); never waive it yourself. The pack declares its breather templates (`templateRoles.breather` in
   `design-system.json`; `pack_brief.py` prints them). For a pack that does not, write the
   deck's breather stems into `deck-state.json` → `"breathers": ["<stem>", …]` (a divider,
   big-idea, big-stat or quote-shaped template of that pack); `plan_check.py` and
   `imprimatur check plan` both read it, so the gate sees the plan you checked (a
   `--breather` flag lasts one run). This replaces the designer's old "rhythm check" and design-crit's
   manual tally.
   **Rotate the breathers.** A deck with two breather slots uses two *different* breather
   templates, and a `high`-variance deck never reuses the breather the previous deck for
   the same client used. Across the first 16 decks one breather template took 7 of 9
   breather slots while two others were never picked — the pack brief now lists all of
   them so there is no excuse. The same goes for variants: `pack_brief.py` lists every
   `-focal` / `-asymmetric` / `-compact` variant beneath its base; on `high` prefer them.
5. Seed `deck-state.json` with one `pending` entry per slide (`n`, `file`, `title`,
   `template`, `visual`).

Suspect the pack lacks a component? Note it in the row's Focal cell ("confirm pack has no
map component") — the designer confirms from the anatomy doc; you do not substitute an
external asset (`phase-1-intake.md` § boundary).

## 4art · Art direction — one visual system, before any slide

The plan says which template hosts each slide; it does not say what the deck looks like. Left
there, a designer fills the template with text, and every check passes it: on 2026-12-19 an
11-slide deck on the house pack passed qa.py, brand-audit, design-crit and the blind pass as its
templates filled in, and the owner rejected it outright ("more fancy SVG, diagrams more
compelling, text slides much more visually appealing"). An art direction written once, then
eleven designers rebuilding against it, is what got it accepted. That is this step.

1. Spawn `art-director` once (the role brief: `roles/art-director.md`), header block + paths
   only: `deck-brief.md`, `narrative-outline.md`, `motion-thesis.md` (motion decks),
   `design-decisions.md`. It looks at each planned template as a render, never as HTML.
2. It writes `{DECK}/art-direction.md` (≤ 16 KB — every designer reads it whole):
   - **Visual system** — the motif (one idea every slide is drawn on, from the deck idea and the
     motion thesis's motif), the vocabulary (each recurring subject → one mark, everywhere),
     the colour roles (which pack colour means what; the decision colour keeps one meaning),
     what is forbidden (the brief's anti-references made visual);
   - **Shared drawing rules** — line weights, label sizes (≥ the pack floor), safe and visual
     area, how depth is made; exact numbers;
   - **Per slide** — one `**NN …**` entry per slide of the plan: the concept (what is drawn,
     what of the template stays and what goes), the bespoke drawing, the device a text slide
     gets (a drawn element, a type treatment, a data mark), and `Eye: A → B → C`;
   - **Constraints** — floors, the density dial, carry and echo pairs, motion hooks.
3. `imprimatur check art --deck-dir {DECK}` until PASS (the system's four parts, an entry with
   `Eye:` for every slide of the plan, the size cap). A plan change it proposes (a template that
   cannot host the concept, a moved focal point) is yours: update the plan row and re-run
   `check plan`.

The art direction stays within the pack: palette roles, type ramp, weights, gradient policy and
named rules hold on every slide; no imported icons, photos or fonts.

## 4b · Archive stale slides

List `NN-*.html` in the deck folder that are not in `deck-state.json`. If any exist (a
previous run, a renumbered deck), tell the user once and move them:
`mkdir -p "<deck>/_archive/<YYYY-MM-DD>" && mv <deck>/<stale>.html "<deck>/_archive/<YYYY-MM-DD>/"`.
`build_review.py`, `qa.py --deck-dir`, `batch_convert.py` and `html2pptx.py` take the slide
list from `deck-state.json` when present, so an orphan cannot reach the harness or the
export — on a real deck eight orphans did, and the user annotated the wrong slides.

## 4c · Chunk and spawn — all chunks at once

The chunks are the ones `imprimatur next` names at 4b, regardless of deck size: consecutive
runs of **≤ 3 slides**, and every slide whose plan row says `bespoke`, `chart` or `pipeline` a
chunk of its own (slides 1–3, 4, 5–7 …). One fresh `deck-designer` per chunk, **all spawned in
the same turn** in the background. Each prompt is ≤ 3 KB, paths only:

```
PLUGIN=<abs> · PACK=<abs> · DECK=<abs> · DS_NAME=<name>      ← python3 {PLUGIN}/scripts/ds_config.py --header --deck-dir {DECK}
Chunk: slides 5–7 of 12
Brief: <deck>/deck-brief.md
Briefs: <deck>/narrative-outline.md  (SLIDE 5 … SLIDE 7)
Plan:  <deck>/design-decisions.md   (locked — templates and accent are not yours to change)
Art:   <deck>/art-direction.md      (the visual system + SLIDE 5 … SLIDE 7's concepts: build them;
                                     the template is a starting grid, not the slide)
Do: per slide new_slide.py → one ranged Read → Edits → log_slide.py; static verdict fixed
    before moving on; then ONE `qa.py --deck-dir DECK --files <your slides> --json`, fix,
    re-run on touched files only; report = `log_slide.py --summary --slides A-B` (its own
    chunk only) + escalations.
    No per-slide prose.
```

**Stream the brand audit.** The moment a chunk reports and its `check chunk` passes, start
`brand-audit` on that chunk while the others are still designing (`phase-5-6-audit-revision.md`
§ Brand audit per chunk; `next` names the chunks still to audit). Nothing waits for it: its
report is saved to disk and merged at §6.

Never paste HTML, briefs, or the plan into the prompt; the agent reads the files. The
header is also added by the role-start hook where hooks run, but keep it in the prompt — it is
what makes `DECK` unambiguous when the hook's `cwd` holds several decks.

## 4d · Wait, then verify from the files

When every chunk agent has reported (or been blocked by the stop gate and fixed itself):

```bash
python3 {PLUGIN}/scripts/log_slide.py --deck-dir D --summary        # the designers' batch report
python3 - <<'EOF'   # deck-state vs disk, one call
import json,glob,os; D="<deck>"
s={x["file"]:x["status"] for x in json.load(open(f"{D}/deck-state.json"))["slides"]}
disk=sorted(os.path.basename(p) for p in glob.glob(f"{D}/[0-9][0-9]-*.html"))
print("missing on disk:",[f for f in s if f not in disk]); print("not in state:",[f for f in disk if f not in s]); print(s)
EOF
{PLUGIN}/bin/imprimatur check deck --deck-dir D                       # whole-deck qa.py, then ambition_score.py
```

Never trust an agent's claim that it logged a slide — the summary and the state file are
what the auditors and any resumed session will see. A row missing that a report claims →
that chunk is not done; the same agent fixes the log (a message to it) before you proceed. A
`written` slide with no file → same. Any deck-level `qa.py` FAIL → a revision before the
audits (§ Revision routing: script first, then one designer).

**Ambition.** `check deck` runs `ambition_score.py` once `art-direction.md` exists. Per slide it
measures, from the HTML and one render: the share of the slide's ink that is its own drawing
(an `<svg>`, `<canvas>` or painted box the template does not have), how much of the slide's DOM
is its template's (tag + class signatures), and for a slide with little drawing whether it has a
visual device (a drawn element ≥ 1.2 % of the canvas, a type treatment larger than its template
sets and ≥ 11 % of the canvas height, a chart the template lacks). A slide close to its template
with no drawing and no device is a **bare template**; more than a third of them FAILs the deck
(recorded as `gates.ambition`; `next` holds 4b and 6 until it passes). Calibrated on the deck
above: its rejected first pass measured 6 bare templates of 11 (FAIL), the accepted rebuild 1 of
11 (PASS). A slide the owner keeps as its template (often the cover) is waived on record
(`waivers.json`, `ambition.bare`, target `bare template`), never by a quieter threshold. The fix
for a FAIL is one designer with the bare slides' art-direction entries — never a decoration
added to pass the measure (both critics score ambition by eye, default reject under 7).

## Revision routing

First the round's mechanical fixes, by script (`fix-routing.md` § Script first). Then **one
fresh `deck-designer` per round**, whatever chunks the slides came from: the header block,
the plan path, and the round's whole numbered list, each fix with its slide, its exact line
and the finding's words. Each spawn re-pays the boot cost, and a chunk designer still alive
re-reads its whole design context on every turn of a revision, so neither a second spawn nor
a message to an old chunk agent is cheaper. Two fixes on the same region with opposite
intents are not a batch: decide between them first. Variants only when the owner asks
(`fix-routing.md`).

```
PLUGIN=<abs> · PACK=<abs> · DECK=<abs> · DS_NAME=<name>
Revision round 1 of the audits · plan: <deck>/design-decisions.md (locked)
1. 03-x.html:41 — acronym "GTS" unexplained (brand-audit) → "GTS (global trade services)"
2. 05-y.html — focal point: four equal columns (design-crit, accepted) → lead with column 1 …
Re-check: qa.py --files <touched> --json; log each slide revised; report the summary.
```

## Why it is built this way

- **One slide per Write/Edit, never a script.** On a real deck the session string-templated
  all N slides in one pass: inconsistent accent colours and an invisible bespoke SVG. The fix
  is not "broker every slide" — it is "no tool call produces more than one slide", enforced
  by `block_batch_slide_write.py` (`hooks.md`).
- **Copy-then-edit.** Retyping a template as output was 50 % of every slide's cost and the
  mechanism behind brand drift. `new_slide.py` byte-copies; `validate.py` FAILs a head that
  differs from the head of the template it names in `data-template` (additions tolerated,
  deletions/rewrites FAIL).
- **≤ 3-slide chunks, parallel; a visual slide alone.** One agent kept alive for a 23-slide
  deck peaked at 548 K context and 338 min; every session crash happened on a long-lived
  agent. Five-slide chunks still climbed from 17.5 K to 128–220 K within the chunk and took
  28–42 min each, one slide after another (four measured runs, 2026-12): every turn re-reads
  all the slides before it, so a chunk's cost grows with the square of its length and its
  time with its length. Three slides, and a bespoke, chart or pipeline slide (the long render
  loops) on its own, keep each context small and the critical path to the slowest single
  visual. More agents boot (about 30 K each), which is cheaper than the re-reads they save.
  The pre-locked plan is what makes parallelism safe: no chunk depends on another's decisions.
- **Batch QA + stop gate.** The per-write browser check ran 7 s per write and its output
  never reached the model; the static verdict now does, and the browser checks run once per
  chunk with the stop gate guaranteeing a chunk cannot report unless clean.

## Done when

- [ ] Plan locked in `design-decisions.md`, `plan_check.py` PASS, `deck-state.json` seeded
- [ ] `art-direction.md` written by the art director, `check art` PASS
- [ ] Stale slides archived (or none found)
- [ ] All chunk agents spawned in parallel with the header block, ≤ 3 KB prompts
- [ ] `log_slide.py --summary` shows every slide `written`; state matches disk
- [ ] `check deck` PASS: whole-deck `qa.py` clean and ambition PASS (or FAILs routed and re-cleared)
- [ ] Phase boundary: `{DECK}/handoff/session-5.md` written (`next --handoff`) and the user offered a
      fresh session for the audits (`state-tracking.md` § Phase boundaries)
