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
| **Agents** — `deck-narrative`, `deck-designer`, `brand-audit`, `design-crit`, `blind-crit`, `motion-director`, `motion-crit` | Judgment-bearing stages; briefs in `{PLUGIN}/roles/` (and `source-extract` for sources at intake) | Each runs as a fresh agent with its brief — how on this agent, `imprimatur next` says (`how:`). Each reports once; continue the same agent only for revisions |
| **Skills** — `deck-review`, `pdf-export`, `pptx-export`, `html-export`, `svg-reconstruct`, `design-system-forge` | Script-driven capabilities at `{PLUGIN}/skills/<name>/` | Read the SKILL.md and run its scripts |
| **Scripts** — `{PLUGIN}/scripts/` | named at each phase | Run them; hooks run some for you (`references/hooks.md`) |

Escalation triggers and failure playbooks: `references/escalation-and-errors.md` — read it
when a sub-skill errors or raises a concern, a loop stalls, or a hook goes quiet (no `STATIC`
verdict after an edit where the agent runs hooks: the hook is broken — say so), never
at pre-flight. At every handoff: check what came back (expected
paths exist, fields present, slide numbers 1–N) before passing it on; an unclear input is
fixed (clarify or push back), never retried blind; a mechanical failure is retried once, then
escalated with the error and what was tried.

## Where things are

- **`{PLUGIN}`** — this plugin's directory (contains `pipeline.json` and `scripts/_paths.py`).
- **`{PACK}`** — the active design-system pack: the deck's own `deck-state.json` →
  `design_system` (set at 4a) first (full order: `references/state-tracking.md`);
  `ds_config.py --header --deck-dir {DECK}` names the deck's pack.
- **`{DECK}`** — the deck folder the user chose at intake (never the plugin folder).

```bash
python3 {PLUGIN}/scripts/ds_config.py --header   # PLUGIN=… · PACK=… · DECK=… · DS_NAME=…
```

**Open every role's prompt, and every message that continues a role, with the header
block** (it makes `DECK` unambiguous; where the agent runs imprimatur's hooks, the role-start
hook `agent_header.py` adds it too). Prompts carry **paths only** (brief, outline, plan, slide numbers), never
pasted HTML or briefs, and stay **≤ 3 KB**.

**The brand lives in one folder.** Every brand value (tokens, palette, fonts, type scale,
footer, templates, logo) belongs to `{PACK}`'s `design-system.json` (`pack_brief.py` prints
the essentials); nothing in this skill, the agents, scripts or hooks hardcodes one.

Set at intake and carried in `deck-brief.md`: `references/taste-dials.md` (density +
variance) and `references/anti-slop-tells.md` (named generic-deck tells).

## Three invariants

1. **One slide per tool call, by an agent, never by you.** Slide HTML is created only via
   `new_slide.py` (one slide per invocation) and edited only by file edits, inside a
   `deck-designer` agent. Never generate slide HTML yourself; never let a script write
   several slides (`block_batch_slide_write.py` blocks it).
2. **No tool result over 100 KB in any context.** Never read a PDF/DOCX/PPTX/VTT (the
   `source-extract` role extracts to `Input/source-notes.md`); never read a pack template
   (`new_slide.py` copies it; `block_large_template_read.py` blocks the 827 KB ones); never
   screenshot slides to re-verify what a script or agent already measured. Read through the
   scripts: slide bodies → `slide_body.py`, pack values → `pack_brief.py`, decisions →
   `log_slide.py --locked` / `--summary`.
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
  3. Narrative               AGENT deck-narrative → narrative-outline.md
  4a. Design plan            YOU: template + accent per slide → design-decisions.md; plan_check.py
  4b. Design                 AGENTS deck-designer × ⌈N/5⌉, parallel; static check per write,
                             one batch qa.py per chunk, stop-gated; then whole-deck qa.py
  5. Audit                   AGENTS brand-audit ∥ design-crit ∥ blind-crit (renders only)
  6. Revision                one merged batch → designer; script re-checks; ≤ 2 rounds
  7. Assembly                assemble_deck.py → index.html + deck-metadata.json
  8. Preview                 http.server + one whole-deck qa.py --json
  9. Visual review           SKILL deck-review: harness → annotations → refine → accept
  10. Export                 SKILL pdf-export / pptx-export / html-export; gated on zero open comments
```

---

## Pre-flight

`python3 {PLUGIN}/scripts/ds_config.py` (pack name, root, canvas, active rules) — a pack that does not load is the only true
blocker. `{PLUGIN}/bin/imprimatur doctor` says whether the install is ready.

**The loop.** `{PLUGIN}/bin/imprimatur next --deck-dir {DECK}` names the step that is due —
who does it, the role's brief, how to run it on this agent, inputs, outputs, the check to run
after it, and the section below that holds the judgment — from the deck folder and
`deck-state.json` alone, and never moves past a failed check. Run it, do the step, run the
check it names, run it again: at the start, on resume, after every step and whenever in doubt.
The sections below carry what `next` cannot decide for you (the intake questions, merging the
three reports, fix routing, escalation). At intake record once how roles run here: `--set-runner subagents` (each role a fresh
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
  `{DECK}/Input/source-notes.md` (facts with citations, ≤ 6 KB) and `{DECK}/Input/source-tables.md`
  (the tables, copied as tables, ≤ 6 KB, naming any it left out). You never read the sources.
- **Taste dials**: density from audience, variance from outcome (defaults in
  `references/phase-1-intake.md`); state them in one line and invite a change.
- **Deck idea**: propose the idea, its anchor (the specific fact about this client or
  situation it depends on) and the swap test (`references/phase-1-intake.md` § The deck
  idea) in the intake summary; `plan_check.py` refuses the plan at 4a without all three.
- **Write `deck-brief.md`** (from `templates/deck-brief-template.md`, incl. § Idea and the
  `Motion:` and `Domain:` lines), an empty `design-decisions.md` and `deck-state.json` → `"motion"`
  (phase-1-intake § Write the two files). A motion *no* keeps §7b free: nothing downstream
  mentions motion again.
- **Fast-track** only when internal AND variance `low` AND ≤ 7 slides: one approval for
  intake + skeleton; §9 may skip the harness **only** with `"review": { "fast_track": true }`
  in `deck-state.json`. Gates never shrink.

## 2 · Structure planning

Detail + default skeletons: `references/phase-2-3-structure-narrative.md`. Produce a
slide-by-slide list of titles/messages (±1 of target length, every must-have, the VARIANCE
dial's breathers and visual slides planned in). Ask for confirmation; lock on approval
(`imprimatur next --deck-dir {DECK} --record skeleton-approved`).
Lock at every phase boundary: a brief change after 4a ripples through the plan, the chunks
and the audits.

## 3 · Narrative

Spawn `deck-narrative` once with the header block + paths (`deck-brief.md`,
`source-notes.md`, the skeleton). **It writes `{DECK}/narrative-outline.md` itself** —
outline + one SLIDE BRIEF per slide with a `Visual:` line. Before 4a, check the visual count
against the dial (phase-2-3 § Phase 3; short → push back to narrative), then the titles-only read:
`narrative_brief.py --deck-dir {DECK} --titles` — the titles alone, in order, must tell the
story; a label or a gap goes back to narrative. You do not edit briefs.

## 4 · Design coordination

Detail and the spawn prompt: `references/phase-4-design.md`.

**4a · Design plan — before any slide** (steps: phase-4-design § 4a). You lock template +
accent for every slide in `design-decisions.md` (`pack_inventory.py`,
`references/content-shape-map.md`) → `plan_check.py --deck-dir {DECK}` until PASS → seed
`deck-state.json` with one `pending` entry per slide **and `"design_system": "{PACK}"`**
(every hook and script resolves the pack from it; `references/state-tracking.md`). **Client deck with a co-brand
lockup?** Copy the client's logo into `{DECK}/assets/` and declare it once in the same file
(`"cobrand"`, before any slide exists; `references/phase-4-design.md` 4a step 3):
`new_slide.py` places it on every copy and `qa.py` FAILs a slide whose lockup is broken.
Never paste a logo into a slide or ask a designer to.

**4b · Archive stale slides.** `NN-*.html` not in `deck-state.json` → tell the user once,
move to `{DECK}/_archive/<date>/`.

**4c · Spawn every chunk at once.** Chunks are **always ≤ 5 slides**. One fresh
`deck-designer` per chunk, all at once in the background, each prompt
≤ 3 KB (phase-4-design § 4c template). Its per-slide loop and batch `qa.py` are in its
brief; its report is refused while any of its slides fails (`check chunk`, and the role-stop
hook where hooks run).

**4d · Verify from files, not reports.** When all chunks land: `log_slide.py --summary` (the
whole file, once) + the `deck-state.json` vs disk diff + whole-deck `qa.py --json`, in the
form `references/phase-4-design.md` § 4d gives. A row a report claims but the file lacks →
that chunk is not done; its agent fixes the log. Any FAIL → revision before the audits.

**Revisions:** `references/phase-4-design.md` § Revision routing (the owning chunk agent if
alive, else a fresh spawn). Never let one agent live across chunks.

**Done when:** plan locked + `plan_check.py` PASS · stale files archived · all chunks
reported · `--summary` shows every slide `written` and matches disk · whole-deck `qa.py` clean.

## 5 · Audit management

Detail: `references/phase-5-6-audit-revision.md`. The mechanical half already ran at §4 —
nobody re-runs it per slide; an exception only the **owner** accepts goes on record in
`{DECK}/waivers.json` (phase-5-6 § Waivers), never as a silent edit. The judgment half is three read-only agents **spawned in the
same turn**, in the background, header block + paths, ≤ 3 KB each:

- **`brand-audit`** — one `qa.py --deck-dir {DECK} --json` (FAILs are audit FAILs), the
  judgment rows no script settles, and any content check you name (e.g. every number
  traceable to `source-notes.md`). One table ≤ 40 lines.
- **`design-crit`** — ten frameworks + named tells, ≤ 3 lines per slide, and the deck-level
  verdict from `plan_check.py` output.
- **`blind-crit`** — renders only: first `blind_crit.py render --deck-dir {DECK}` (exit 1 =
  RECAPTURE, never spawn on bad renders), then one instance per ≤ 14 PNGs: paste the paths
  `render` printed (never a folder) and nothing else. Save its report to `{DECK}/blind/r1/report.md`, run `blind_crit.py
  verdict`, mark readings that miss the brief's claim with `--mismatch` (phase-5-6 § The
  blind pass). The verdict word is the script's — report it verbatim, never soften it.

The audits are read-only, and the engine checks it: run `{PLUGIN}/bin/imprimatur check audits
--deck-dir {DECK} --begin` before the spawns and `… check audits --deck-dir {DECK}` when the
reports are in (FAIL = a slide changed while they ran with no `revised` log row for it; a slide
you routed to a designer in between and that was logged is reported as routed, not as an audit
role's write). Save the brand-audit and design-crit reports verbatim to `{DECK}/audits/<role>.md`
first: the check also FAILs a report that states an owner decision the deck folder does not hold
(`owner_claims.py`: `waivers.json`, `skeleton.approved`, `review.accepted`). An agent with no subagents runs the three audits itself and adds `--not-isolated`: the blind pass then counts, labelled.

**Done when:** all three reports in (blind-crit's as the `blind_crit.py verdict` word) · every
slide PASS or routed · deck-level verdict PASS or resolved · `check audits` PASS.

## 6 · Revision loops

Merge the three reports into **one** fix list (phase-5-6 § Merge: brand-audit FAILs and
blind-crit `revise` slides always — only the user can waive a blind finding, on record in
`waivers.json` (`blind.major` / `blind.mismatch`; phase-5-6 § A blind finding the evidence
contradicts); design-crit `REVISE`
rows you accept, a decline recorded in `design-decisions.md` § Deviations; deck-level swaps
re-locked + `plan_check.py`). Who applies each fix and how it is re-checked:
**`references/fix-routing.md`** (one designer pass; script re-checks; an auditor messaged only
for a judgment finding whose fix changed layout, never re-spawned; blind-crit re-checks as a
fresh instance, and partial never recomputes to pass).

**Max 2 revision rounds per deck stage; max 2 cycles per slide.** A third → escalate. The
earlier triggers, at any phase (escalation-and-errors § Escalation triggers): density
overflow → narrative cuts, splits or appendixes, never smaller type · the same issue fails
twice → the explicit fix, applied once, re-checked once · feedback contradicts the brief →
narrative decides · auditors disagree → the brief, then the user · a sub-skill's concern →
the user immediately, never overridden. To the user: summarise, 2–3 options, implement once.

**Done when:** every slide `approved` in `deck-state.json`; nothing `pending`/`written`/`revised`.

## 7 · Deck assembly

`python3 {PLUGIN}/scripts/assemble_deck.py --deck-dir {DECK}` writes `index.html` and
`deck-metadata.json` from `deck-brief.md` + `deck-state.json`, and makes the folder play
with no network (`vendor/`; exit 2 = no Tailwind CLI, nothing written — see "Offline by
default" in `references/deck-assembly.md`); read `slide_count` back against the files on disk. Never let a designer build the viewer. Adding/removing a slide
later touches file + state + numbering + re-assembly + `qa.py` — checklist in
`references/phase-7-8-assembly-preview.md`; folder layout in `references/deck-assembly.md`.

## 7b · Choreography — only if `deck-state.json` → `motion.enabled`

Detail and every rule: `references/motion.md` § Orchestrator duties. A deck that said **no** at §1 skips this section entirely — do not
mention motion again. Otherwise, once, after assembly and after the audits are clear (motion
must never mask a static defect):

```bash
python3 {PLUGIN}/scripts/choreograph.py --deck-dir {DECK}            # reads structure, injects spec + runtime (exit 2: a slide could not be read as itself — it names what did not load; fix that and re-run, nothing was planned)
python3 {PLUGIN}/scripts/choreograph.py --deck-dir {DECK} --summary  # ≤ 3 KB: one line per slide
python3 {PLUGIN}/scripts/motion_harness.py {DECK}                      # every element, every frame, vs the resting slide — must exit 0
```

The harness is the gate: a finding names the element and the moment (MOVES AFTER LANDING, LANDS
AT THE END, BEFORE ITS CONNECTOR, MIXED DIRECTION …) and writes a contact sheet under `{DECK}/motion/harness/`.
A finding on an auto slide is an engine or override matter (`data-motion`, a slide override); a
finding on a `SCENE=` slide goes back to the motion director in one message with the
harness lines. Never ship a motion deck with findings open.

The script reads each slide's structure and derives the construction order itself (eyebrow
→ title → cards staggered → numbers count → the brief's `Emphasis:` last); you read the
summary and override only when a line is wrong (`references/motion.md` § Overrides). Never
hand-write a motion spec yourself. **If the deck has slides with `Visual: bespoke | pipeline |
chart`, spawn `motion-director` once** (header block + `DECK` + the list of those slides,
≤ 2 KB): it writes `motion/director.json` — story-driven scenes for exactly those slides — and
reports one line per scene; then re-run `choreograph.py --deck-dir {DECK}` so the scenes merge
in. Plain template slides keep the auto plan. §8's `qa.py` now also proves the
end state equals the static slide pixel-for-pixel; a later body edit makes that slide's spec
STALE (`qa.py` FAIL) → re-run with `--files <touched>`. PDF/PPTX are unaffected either way.

## 8 · HTML preview

`qa.py --deck-dir {DECK} --json` once (one browser launch) + `python3 -m http.server 8934
--directory "{DECK}/"` → hand over `http://localhost:8934/index.html` with the summary line.
**If the deck has motion, spawn `motion-crit` once here** (read-only, in the background;
its fixes and re-check: `references/motion.md` § Orchestrator duties). No screenshots of your
own. **Do not ask "does this look good?"** — that belongs to §9 (what to say instead:
phase-7-8).

## 9 · Visual review & refine

Detail, every step and what clears the gate: `references/phase-9-review.md`; procedure:
`{PLUGIN}/skills/deck-review/SKILL.md`.

1. `build_review.py --deck-dir "{DECK}" --title "<Title>"` (served, never `--no-serve`); hand
   over the page; **set `"review": { "offered": true }` in `deck-state.json` the moment you do.**
2. When the user is done: `fact_record.py --deck-dir "{DECK}" --before`, `apply_edits.py
   --deck-dir "{DECK}"`, then route the round as **one batch** by **`references/fix-routing.md`**:
   up to 3 text-only fixes are your own edits; everything else is one designer pass carrying
   the whole numbered list. You never rebuild a slide yourself. Mark each item `resolved`
   (note) or `declined` (reason).
3. Regenerate, re-review, until **zero open comments** and explicit acceptance;
   `apply_edits.py --check` and `fact_record.py --deck-dir "{DECK}" --check` must exit 0.

**Clears the gate** (phase-9 § What clears the gate): harness offered + zero open + "go
ahead", or offered and declined with "looks good" — never an acceptance at the §8 preview.
Record the acceptance on the user's word: `imprimatur next --deck-dir {DECK} --record accepted`.

## 10 · Export — PDF, PPTX, HTML

Detail, commands, spawn prompt: `references/phase-10-export.md`. Gate: review on record (`review.offered` /
`review.fast_track`), zero open annotations, `apply_edits.py --check` clean, every slide
`approved`, a whole-deck `qa.py --deck-dir` pass on the files as they are now (and on a motion
deck a `motion_harness.py` pass), explicit acceptance. The engine enforces it: every exporter
runs the door at entry (`{PLUGIN}/bin/imprimatur check export --deck-dir {DECK}` runs the same
door on its own; `{PLUGIN}/bin/imprimatur export pdf|pptx|html --deck-dir {DECK}` runs an exporter and its
verify in one command), and `export_gate.py` runs it before the command; reaching it unclear means
the workflow already went wrong. **Ask the format** (PDF = fidelity reference; PPTX = editable; HTML = one
offline file that keeps the transitions and motion; both PDF and PPTX when in doubt). Then
**one fresh agent (no role brief) runs the export and its verify** in the background; you
receive one report, and a verify FAIL is not a delivered file. An exporter *bug* is plugin
work for a separate session. Record `deck-metadata.json →
exports`. Register in the user's deck index **only if they keep one**, and read the write back.

---

## State management

Keep the in-chat slide tracker and write `deck-state.json` at every phase boundary; re-sync
from the file, never from a report (schema, resume protocol: `references/state-tracking.md`). A folder with
`deck-state.json` + `deck-brief.md` is a **resume**, never a new intake (state-tracking § 3).
**One deck version per session:** a v2, a rebuild or a return after a break continues in a
fresh session on the same folder — say so. At 4d and 8 write a one-line `next_action` and
suggest compacting the session's context if it has grown past the audits.

## Testing

`TESTING-GUIDE.md`: end-to-end and performance scenarios.