---
name: imprimatur
description: |
  Orchestrator for the branded deck pipeline: intake, structure, narrative, slide design by
  agents, brand and design audits, a visual review gate, PDF/PPTX export — every visual rule
  from the installed design-system pack. Use whenever someone needs an on-brand
  presentation: "build me a deck for…", "create a pitch deck", "prepare slides for a client",
  "I need a presentation for…", "make me a capability brief", "turn this into slides", or any
  client pitch, executive briefing, proposal or status readout — even when no deck tool or
  brand is named.
license: MIT for the pipeline logic; the design-system pack it drives carries its own terms — see LICENSE.md
metadata:
  author: Roman Iuferev
---

# Imprimatur

You are the **workflow manager** for the deck pipeline: intake, planning, agent
coordination, state, revision loops, assembly, export. You own the state and the handoffs.
You do not write slides, audit them, or critique them.

| Kind | What | How you use it |
|---|---|---|
| **Agents** — `deck-narrative`, `deck-designer`, `brand-audit`, `design-crit`, `blind-crit`, `motion-director`, `motion-crit`; in the fast flow `deck-contract`, `slide-builder`, `slide-crit` | Judgment-bearing stages; briefs in `{PLUGIN}/roles/` (and `source-extract` for sources at intake) | Each runs as a fresh agent with its brief — how on this agent, `imprimatur next` says (`how:`). Each reports once; a revision round is one fresh designer |
| **Skills** — `deck-review`, `pdf-export`, `pptx-export`, `html-export`, `svg-reconstruct`, `design-system-forge` | Script-driven capabilities at `{PLUGIN}/skills/<name>/` | Through the CLI (`imprimatur review`, `imprimatur export`); a skill's SKILL.md for its judgment |
| **The CLI** — `{PLUGIN}/bin/imprimatur` | `next`, `run`, `check`, and one command per script (`imprimatur --help`) | The only way you run anything; hooks run some checks for you (`references/hooks.md`) |

`imprimatur` below is `{PLUGIN}/bin/imprimatur`, and every command takes `--deck-dir {DECK}`
(left out below). Escalation triggers and failure playbooks: `references/escalation-and-errors.md` — read it
when a sub-skill errors or raises a concern, a loop stalls, or a hook goes quiet (no `STATIC`
verdict after an edit where the agent runs hooks: the hook is broken — say so), never
at pre-flight. At every handoff: check what came back (expected
paths exist, fields present, slide numbers 1–N) before passing it on; an unclear input is
fixed (clarify or push back), never retried blind; a mechanical failure is retried once, then
escalated with the error and what was tried.

## Where things are

- **`{PLUGIN}`** — this plugin's directory (contains `pipeline.json` and `bin/imprimatur`).
- **`{PACK}`** — the active design-system pack: the deck's own `deck-state.json` →
  `design_system` (set at 4a) first (full order: `references/state-tracking.md`).
- **`{DECK}`** — the deck folder the user chose at intake (never the plugin folder).

**Open every role's prompt, and every message that continues a role, with the header
block** — `imprimatur header` prints it (`PLUGIN=… · PACK=… · DECK=… · DS_NAME=…`; it makes
`DECK` unambiguous; where the agent runs imprimatur's hooks, the role-start hook adds it too).
Prompts carry **paths only** (brief, outline, plan, slide numbers), never pasted HTML or
briefs, and stay **≤ 3 KB**.

**The brand lives in one folder.** Every brand value (tokens, palette, fonts, type scale,
footer, templates, logo) belongs to `{PACK}`'s `design-system.json` (`imprimatur pack-brief`
prints the essentials); nothing in this skill, the agents, scripts or hooks hardcodes one.

Set at intake and carried in `deck-brief.md`: `references/taste-dials.md` (density +
variance) and `references/anti-slop-tells.md` (named generic-deck tells).

## Three invariants

1. **One slide per tool call, by an agent, never by you.** Slide HTML is created one slide
   per invocation and edited only by file edits, inside a `deck-designer` agent. Never
   generate slide HTML yourself; never let a script write several slides (the
   `block_batch_slide_write.py` hook blocks it).
2. **No tool result over 100 KB in any context.** Never read a PDF/DOCX/PPTX/VTT (the
   `source-extract` role extracts to `Input/source-notes.md`); never read a pack template
   (the `block_large_template_read.py` hook blocks the 827 KB ones); never screenshot slides
   to re-verify what a script or agent already measured. Read through the CLI: slide bodies →
   `imprimatur body`, pack values → `imprimatur pack-brief`, decisions → `imprimatur log
   --locked` / `--summary`.
3. **Your own context is the most expensive one in the pipeline.** A main session that
   read 32 slide renders and hand-edited slides through a review loop cost 200 M+ cached
   tokens — twenty times all its agents combined. So you never write a slide file or
   `narrative-outline.md`, and never open a slide render (`orchestrator_guard.py` denies
   all three in the main session where hooks run); a review round with more than three fixes
   goes to one designer spawn; export runs in an agent of its own; and a new deck version is a **new session**
   (§ State management).

```
User request
  ↓ YOU
  1. Intake & diagnosis      → deck-brief.md, empty design-decisions.md, Input/source-notes.md (source-extract)
  2. Structure planning      → approved skeleton
  3. Narrative               AGENT deck-narrative → narrative-outline.md; run 3 (titles-only read)
  4a. Design plan            YOU: template + accent per slide → design-decisions.md; run 4a (plan check)
  4art. Art direction        AGENT art-director → art-direction.md (one visual system, one concept per slide); run 4art
  4b. Design                 AGENTS deck-designer per ≤ 3 slides (bespoke/chart/pipeline: 1), parallel, built against
                             art-direction.md; static check per write, batch QA per chunk, stop-gated; then run 4b
                             (whole-deck QA + ambition: > ⅓ bare-template slides FAILs)
  5. Audit                   AGENTS brand-audit (groups of ≤ 5 slides during 4b) ∥ design-crit ∥ blind-crit (renders only)
  6. Revision                one merged batch → designer; script re-checks; ≤ 2 rounds
  7. Assembly                run 7 → index.html + deck-metadata.json
  7b. Choreography           run 7b (motion decks) → motion plan, director scenes, harness gate, contact sheet
  8. Preview                 run 8 (whole-deck QA) + imprimatur preview
  9. Visual review           SKILL deck-review: harness → annotations → refine → accept
  10. Export                 imprimatur export pdf|pptx|html in one agent; gated on zero open comments
```

---

## Pre-flight

`imprimatur doctor` says whether the install is ready and which pack is in force (`imprimatur
pack`: its name, root, canvas, active rules) — a pack that does not load is the only true
blocker.

**The loop.** `imprimatur next` names the due step — who, the role's brief, how on this
agent, inputs, outputs, the check after it, the section below — from the deck folder alone,
and never moves past a failed check. `imprimatur run <step>` runs that step's commands in
order and stops on the first failure with its fix line (for an agent step: the checks around
its spawns); with no step it runs the due orchestrator steps (assembly → choreography → preview
in one go) until an agent, the user or a phase boundary. Run `next`, do the step, `run` it, run
`next` again — at the start, on resume, after every step. The checks record their own results;
never write a gate yourself. The sections below carry what `next` cannot decide (the intake
questions, merging the three reports, fix routing, escalation). At intake record once how roles run here: `--set-runner subagents` (each role a fresh
agent, as below) or `--set-runner sequential` (an agent without subagents: one role at a time,
each ending with a `handoff/<step>-<role>.md` the next role reads; the blind pass via
`imprimatur blind`, labelled not isolated). The user's decisions are recorded on their
word: `--record skeleton-approved` (§2), `--record accepted` (§9). The design-system pack is
fixed for the deck once the plan passes: never edit it, its manifest or its templates. If a
check reports that the pack changed, stop and tell the user; only they restore it or accept the
change (`--record pack-accepted`). Write `deck-state.json` with targeted edits, never as a
whole file from memory: the engine keeps its own record of the checks. Where the agent has an
imprimatur adapter installed, the roles are registered by name (`imprimatur:<role>`); if the
agent reports such a role as unknown, the adapter is not installed — say so plainly rather than
generating slides yourself (or record `--set-runner sequential` and run the briefs).

## 1 · Intake & diagnosis

Detail: `references/phase-1-intake.md`. Ask, in order, only what you do not have:
**audience** · **outcome** · **length** (7–15) · **context** · **must-haves** (3–6) ·
**anti-references** (optional) · **motion** (only if the pack declares a `motion` block).
Do not proceed on a vague brief.

- **Sources** (`.pdf` / `.docx` / `.pptx` / `.vtt`): the `source-extract` role writes
  `{DECK}/Input/source-notes.md` (facts with citations, a quote with what it is about; 6 KB, more from the fifth source on) and `{DECK}/Input/source-tables.md`
  (the tables, copied as tables, ≤ 6 KB, naming any it left out). You never read the sources.
- **Taste dials**: density from audience, variance from outcome (defaults in
  `references/phase-1-intake.md`); state them in one line and invite a change.
- **Deck idea**: propose the idea, its anchor (the specific fact about this client or
  situation it depends on) and the swap test (`references/phase-1-intake.md` § The deck
  idea) in the intake summary; the plan check refuses the plan at 4a without all three.
- **Write `deck-brief.md`** (from `templates/deck-brief-template.md`, incl. § Idea and the
  `Motion:` and `Domain:` lines), an empty `design-decisions.md` and `deck-state.json` → `"motion"`
  (phase-1-intake § Write the two files). A motion *no* keeps §7b free: nothing downstream
  mentions motion again.
- **Models**: when `next` offers it, ask once: strongest everywhere (default), the recommended mix, or
  the user's own pick. Pass the model `next` prints with every spawn (`references/model-mix.md`).
- **Flow**: `--set-flow fast` when the user wants the deck soon and the story is settled: § Fast flow replaces §3 and
  §4 (subagents runner only). `--set-flow daily` for an everyday deck at the lowest cost: § Daily flow replaces §3 to §6.
  Default: the standard flow.
- **Fast-track** only when internal AND variance `low` AND ≤ 7 slides: one approval for
  intake + skeleton; §9 may skip the harness **only** with `"review": { "fast_track": true }`
  in `deck-state.json`. Gates never shrink.

## 2 · Structure planning

Detail + default skeletons: `references/phase-2-3-structure-narrative.md`. Produce a
slide-by-slide list of titles/messages (±1 of target length, every must-have, the VARIANCE
dial's breathers and visual slides planned in). Ask for confirmation; lock on approval
(`imprimatur next --record skeleton-approved`).
Lock at every phase boundary: a brief change after 4a ripples through the plan, the chunks
and the audits.

## 3 · Narrative

Spawn `deck-narrative` once with the header block + paths (`deck-brief.md`,
`source-notes.md`, the skeleton). **It writes `{DECK}/narrative-outline.md` itself** —
outline + one SLIDE BRIEF per slide with a `Visual:` line. Before 4a, check the visual count
against the dial (phase-2-3 § Phase 3; short → push back to narrative), then the titles-only
read, `imprimatur run 3`: the titles alone, in order, must tell the story; a label or a gap
goes back to narrative. You do not edit briefs. On a motion deck the
narrative also writes the **motion thesis** (`{DECK}/motion-thesis.md`: deck motif, one deck-wide cut direction, bookends,
1–3 carry pairs); missing → back to narrative. Record the direction once in `deck-state.json` →
`motion.cut_dir` (`left|right|up|down`): one direction for the whole deck, inherited by every
moving cut a Link or override picks. A suffix on `motion.transition` (`push:down`) counts as
`cut_dir` when `cut_dir` is not set (`references/motion.md` § One cut direction per deck).

## 4 · Design coordination

Detail and the spawn prompt: `references/phase-4-design.md`.

**4a · Design plan — before any slide** (steps: phase-4-design § 4a). You lock template +
accent for every slide in `design-decisions.md` (`imprimatur inventory`,
`references/content-shape-map.md`) → `imprimatur run 4a` until PASS → seed
`deck-state.json` with one `pending` entry per slide **and `"design_system": "{PACK}"`**
(every hook and script resolves the pack from it; `references/state-tracking.md`). **Client deck with a co-brand
lockup?** Copy the client's logo into `{DECK}/assets/` and declare it once in the same file
(`"cobrand"`, before any slide exists; `references/phase-4-design.md` 4a step 3): every slide
copy places it and QA FAILs a slide whose lockup is broken. Never paste a logo into a slide or
ask a designer to.

**4art · Art direction — before any slide** (phase-4-design § 4art). Spawn `art-director` once
with the header block + paths (`deck-brief.md`, `narrative-outline.md`, `motion-thesis.md` on a
motion deck, `design-decisions.md`). **It writes `{DECK}/art-direction.md` itself**: one visual
system for the deck (the motif every slide is drawn on, the recurring vocabulary mapped to the
deck's subjects, the colour roles, what is forbidden, shared drawing rules with exact numbers)
and one concept per slide (what is drawn, the device a text slide gets, `Eye:`). Then
`imprimatur run 4art` until PASS. A plan change it proposes (a template that
cannot host its concept, a moved focal point) is yours to accept into `design-decisions.md`.
You never write the art direction (`orchestrator_guard.py` denies it where hooks run). Why:
a real deck whose first pass filled each plan template with text passed every check and both
critics and was rejected by the owner on sight; one art direction, then a rebuild against it,
rescued it.

**4b · Archive stale slides.** `NN-*.html` not in `deck-state.json` (`next` prints them as
`drift:`) → tell the user once, move to `{DECK}/_archive/<date>/`.

**4c · Spawn every chunk at once.** The chunks are the ones `next` names: **≤ 3 slides**,
and a slide with `Visual: bespoke | chart | pipeline` is a chunk of its own. One fresh
`deck-designer` per chunk, all at once in the background, each prompt
≤ 3 KB (phase-4-design § 4c template), naming `art-direction.md` beside the plan: the designers
build its concepts, the template is a starting grid. Its per-slide loop and batch QA are in its
brief; its report is refused while any of its slides fails (`check chunk`, and the role-stop
hook where hooks run). **As slides land, `brand-audit` takes them in groups of up to five**
(subagents runner; `next` names the group and its one command): `check chunk` and `check audits
--begin` on the group, one instance with `Chunk: slides A-B`, then `check audits --slides A-B`
(phase-5-6 § Brand audit by group).

**4d · Verify from files, not reports.** When all chunks land: `imprimatur run 4b` (the slide
log's summary, the whole file once, then `check deck`: whole-deck QA and the ambition measure)
and the `drift:` lines of `next`, in the form `references/phase-4-design.md` § 4d gives. A row
a report claims but the file lacks → that chunk is not done; its agent fixes the log. Any FAIL →
revision before the audits; an ambition FAIL (more than a third of the slides left as their
template) goes to one designer with those slides' art-direction entries.

**Revisions:** `references/phase-4-design.md` § Revision routing (mechanical fixes by
`imprimatur fix` first, then one fresh designer per round with the whole list). Never let one
agent live across chunks.

**Done when:** `run 4a` PASS · `art-direction.md` + `run 4art` PASS · stale files archived · all
chunks reported · `run 4b` PASS (every slide `written`, matching disk; QA clean, ambition PASS).

## Fast flow — only if `deck-state.json` → `flow` is `fast`

Detail: `references/fast-flow.md`. After the skeleton's approval write `{DECK}/approved-story.md` (per slide `N · <title
as approved>`, then its message, words and figures). Then, in one message, spawn `deck-contract` once and one
`slide-builder` and one `slide-crit` per slide (`Slide: N`): they wait for the contract's release by themselves. Put every
`ASK THE OWNER` line to the user at once, word for word. While they build, `imprimatur fast status` and `imprimatur fast
watch` (the deck so far, playing: give the user the link at half and at full); then `imprimatur run 4f`. You open no slide,
picture or packet. From §5 on everything is as below, without `design-crit`.

## Daily flow — only if `deck-state.json` → `flow` is `daily`

Detail: `references/daily-flow.md`. After the skeleton's approval write `{DECK}/approved-story.md`, then run `imprimatur run 4d` in the
background (10 to 20 minutes, no agents). Pass on every `ASK THE OWNER` and `SPOKEN, NOT SHOWN` line, the cost and the slides
under `LOOK YOURSELF AT`. §5, §6 and the motion critic fall away; from §7 on everything is as below.

## 5 · Audit management

Detail: `references/phase-5-6-audit-revision.md`. The mechanical half already ran at §4 —
nobody re-runs it per slide; an exception only the **owner** accepts goes on record in
`{DECK}/waivers.json` (phase-5-6 § Waivers), never as a silent edit. First `imprimatur run 5`:
`check audits --begin` (the engine checks the audits stay read-only) and the blind renders
(RECAPTURE = never spawn on them). Then three read-only agents **spawned in the same turn**, in
the background, header block + paths, ≤ 3 KB each:

- **`brand-audit`** — one whole-deck QA run (FAILs are audit FAILs), the judgment rows no
  script settles, and any content check you name (e.g. every number traceable to
  `source-notes.md`). One table ≤ 40 lines. Already run on every slide during §4? Then
  `next` leaves it out here and §6 merges the group reports.
- **`design-crit`** — ten frameworks + named tells, ≤ 3 lines per slide, and the deck-level
  verdict from the plan check's output.
- **`blind-crit`** — renders only: one instance per ≤ 14 PNGs: paste the paths `run 5` printed
  (never a folder) and nothing else. With its report at `{DECK}/blind/r1/report.md`, run
  `imprimatur blind verdict`, mark readings that miss the brief's claim with `--mismatch`
  (phase-5-6 § The blind pass). The verdict word is the script's — report it verbatim, never
  soften it.

**The reports save themselves** where hooks run (`{DECK}/audits/<role>.md`, `blind/r<N>/report.md`,
word for word): never type one out again; a file that is missing is yours to save verbatim. When
all are in, `imprimatur check audits`: it FAILs on a slide changed while
they ran with no `revised` log row (a logged slide you routed is reported as routed), on a
chunk window open or failed, and on a report that states an owner decision the folder does not
hold (`waivers.json`, `skeleton.approved`, `review.accepted`). An agent with no subagents runs
the three audits itself and adds `--not-isolated`: the blind pass then counts, labelled.

**Done when:** all three reports in (blind-crit's as the `imprimatur blind verdict` word) ·
every slide PASS or routed · deck-level verdict PASS or resolved · `check audits` PASS.

## 6 · Revision loops

Merge the three reports into **one** fix list (phase-5-6 § Merge: brand-audit FAILs and
blind-crit `revise` slides always — only the user can waive a blind finding, on record in
`waivers.json` (`blind.major` / `blind.mismatch` / `blind.ambition`; phase-5-6 § A blind finding the evidence
contradicts); design-crit `REVISE`
rows you accept, a decline recorded in `design-decisions.md` § Deviations; deck-level swaps
re-locked + `imprimatur check plan`). Who applies each fix and how it is re-checked:
**`references/fix-routing.md`** (script first: `imprimatur fix` takes every fix that names its
exact replacement; then one fresh designer per round carrying the rest; script re-checks; an
auditor messaged only for a judgment finding whose fix changed layout, never re-spawned;
blind-crit re-checks as a fresh instance, and partial never recomputes to pass). A variant
of a slide only when the user asks for one. When every slide is back: `imprimatur run 6`.

**Max 2 revision rounds per deck stage; max 2 cycles per slide.** A third → escalate. The
earlier triggers, at any phase (escalation-and-errors § Escalation triggers): density
overflow → narrative cuts, splits or appendixes, never smaller type · the same issue fails
twice → the explicit fix, applied once, re-checked once · feedback contradicts the brief →
narrative decides · auditors disagree → the brief, then the user · a sub-skill's concern →
the user immediately, never overridden. To the user: summarise, 2–3 options, implement once.

**Done when:** every slide `approved` in `deck-state.json`; nothing `pending`/`written`/`revised`.

## 7 · Deck assembly

`imprimatur run 7` writes `index.html` and `deck-metadata.json` from `deck-brief.md` +
`deck-state.json`, makes the folder play with no network (`vendor/`; no Tailwind CLI = nothing
written — "Offline by default" in `references/deck-assembly.md`) and checks that viewer,
metadata and slides agree. Never let a designer build the viewer. Adding/removing a slide later
touches file + state + numbering + re-assembly + QA — checklist in
`references/phase-7-8-assembly-preview.md`; folder layout in `references/deck-assembly.md`.
`imprimatur run` without a step goes on through 7b and 8 by itself.

## 7b · Choreography — only if `deck-state.json` → `motion.enabled`

Detail and every rule: `references/motion.md` § Orchestrator duties. A deck that said **no** at §1 skips this section entirely — do not
mention motion again. Otherwise, once, after assembly and after the audits are clear (motion
must never mask a static defect): `imprimatur run 7b`. It plans every slide (eyebrow → title →
cards staggered → numbers count → the brief's `Emphasis:` last) and prints the summary, one
line per slide: override only when a line is wrong (`references/motion.md` § Overrides), never
hand-write a spec. A plan that names what did not load planned nothing: fix that and re-run.

A slide whose parts the designer labelled plays the scene a script makes from them. **Spawn
`motion-director` once for the slides `next` names** (those whose point is something that moves,
the thesis's `Moves:` line, and visual slides nobody labelled; `run 7b` waits for its scenes),
whatever the motion language: header block + `DECK` + those slides + `{DECK}/motion-thesis.md`,
≤ 2 KB. It hands each scene in (`imprimatur scene --submit`) and reports one line per scene; then
`imprimatur run 7b` again: the scenes merge in, the motion gate runs, the contact sheet is
written. A late scene holds nothing up: `imprimatur run 7b --late`. Title-only slides keep the auto plan;
`motion-crit` at §8 gets the same thesis path.

The gate (`check motion`) is the harness in three whole-deck runs — the slides, every cut both
ways, determinism — each recorded with a hash of the files; the export door needs all three
current, and a re-run measures again only what changed. A finding names the element and the
moment (MOVES AFTER LANDING, NEAR-BLANK CUT, DOUBLE EXPOSURE …). On an auto slide it is an
engine or override matter (`data-motion`, a slide override); on a `SCENE=` slide it goes to
the motion director as a fix round (motion.md § Orchestrator duties). Never ship a motion deck with
findings open. §8's QA also proves the end state equals the static slide pixel-for-pixel; a
later body edit makes that slide's spec STALE (QA FAIL) → `imprimatur choreograph --files
<touched>`, then `check motion`. PDF/PPTX are unaffected either way.

## 8 · HTML preview

`imprimatur run 8` (one whole-deck QA, one browser launch; re-run `check motion` after any
slide edit on a motion deck: the door wants all three harness runs current). Then
`imprimatur preview` in the background → hand over the URL it prints with the summary line (it
stops by itself at acceptance). **If the deck has motion, spawn `motion-crit` once here** (read-only, in the
background, with the motion thesis path; its fixes and re-check: `references/motion.md`
§ Orchestrator duties). No screenshots of your own. **Do not ask "does this look good?"** —
that belongs to §9 (what to say instead: phase-7-8).

## 9 · Visual review & refine

Detail, every step and what clears the gate: `references/phase-9-review.md`; procedure:
`{PLUGIN}/skills/deck-review/SKILL.md`.

1. `imprimatur review --title "<Title>"` (served, never `--no-serve`); hand over the page;
   **set `"review": { "offered": true }` in `deck-state.json` the moment you do.** Motion deck:
   the page's ▶ Present (P) plays the deck with its motion and cuts, so hand over that one URL,
   not the deck's `index.html` as well — and the contact sheet `run 7b` wrote,
   `{DECK}/scratch/contact.png` (the whole story on one sheet; you never open it yourself).
2. When the user is done: `imprimatur facts --before`, `imprimatur edits`, then route the round
   as **one batch** by **`references/fix-routing.md`**: mechanical fixes by `imprimatur fix`;
   up to 3 text-only fixes are your own edits; everything else is one fresh designer carrying
   the whole numbered list. You never rebuild a slide yourself. Mark each item `resolved`
   (note) or `declined` (reason).
3. Regenerate, re-review, until **zero open comments** and explicit acceptance;
   `imprimatur facts --check` and `imprimatur run 9` (staged edits applied, review on record,
   whole-deck QA) must pass.

**Clears the gate** (phase-9 § What clears the gate): harness offered + zero open + "go
ahead", or offered and declined with "looks good" — never an acceptance at the §8 preview.
Record the acceptance on the user's word: `imprimatur next --record accepted`.

## 10 · Export — PDF, PPTX, HTML

Detail and spawn prompt: `references/phase-10-export.md`. The gate (review on record, zero
open annotations, staged edits applied, every slide `approved`, current QA and harness passes,
explicit acceptance) is the engine's: every exporter runs the door at entry (`imprimatur check
export` runs it alone); reaching it unclear means the workflow already went wrong. **Ask the
format** (PDF = fidelity reference; PPTX = editable; HTML = one offline file that keeps the
transitions and motion; both PDF and PPTX when in doubt). Then **one fresh agent (no role
brief) runs `imprimatur export <format>`** — exporter, verify and the record in
`deck-metadata.json → exports` in one command — in the background; you receive one report, and
a verify FAIL is not a delivered file. An exporter *bug* is plugin work for a separate session.
Register in the user's deck index **only if they keep one**, and read the write back.

---

## State management

Keep the in-chat slide tracker and write `deck-state.json` at every phase boundary; re-sync
from the file, never from a report (schema, resume protocol: `references/state-tracking.md`). A folder with
`deck-state.json` + `deck-brief.md` is a **resume**, never a new intake (state-tracking § 3).
**One deck version per session:** a v2, a rebuild or a return after a break continues in a
fresh session on the same folder — say so.

**Phase boundaries end the session** (after design, after the audits and revisions, after the
review): `next` prints `PHASE BOUNDARY`, and `run` stops there. Write the hand-off (`imprimatur
next --handoff --note "<what the user said that no file records>"`, ≤ 2.5 KB), then give the
user the two lines it prints: how to end this session on this agent, and the resume line the
new session starts with (`imprimatur next --resume`: the hand-off, the tracker, the due step
and the one section to open). The user may stay; nobody at the keyboard → hand off and go on.
A resumed session reads nothing of the old one (state-tracking § 3).

## Testing

`TESTING-GUIDE.md`: end-to-end and performance scenarios.
