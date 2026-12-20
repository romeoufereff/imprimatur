# Phases 5–6 — Audit management and revision loops (detail)

## The two halves of compliance

**(a) Mechanical — already done by the time you get here.** Every slide write carried a
static verdict (`validate.py`: tokens, classes, floors, weights, `data-template`, head
identical to the pack base); every chunk ran one `qa.py` batch (overflow + collision on
every slide, paint on chart/pipeline/bespoke slides) and was stop-gated on it; you ran one
whole-deck `qa.py --deck-dir D --json` at 4d, which is also where contrast hard-FAILs
surface. Nothing is re-run per slide by anyone. Never hand a deck to the auditors with an
open `qa.py` FAIL.

**(b) Judgment — read-only agents** (brand-audit streamed per chunk during design, § Brand
audit per chunk; design-crit and blind-crit together at §5). Several rules have no script:
logo placement and sizing, eyebrow format, acronym expansion, contrast over gradient
backgrounds (which `check_contrast.py` defers), traceability (`trace_check.py --deck-dir D`
lists every figure, week marker and quote that `source-notes.md` and `source-tables.md` do not
hold, and tentative values shown without a label; it reports, `brand-audit` judges), and any
content check you name. That is `brand-audit`. The ten
design frameworks, the named tells and the deck-level variance verdict are `design-crit`.

## Spawn both in parallel

Both prompts ≤ 3 KB, header block first, paths only:

```
PLUGIN=… · PACK=… · DECK=… · DS_NAME=…
Deck brief: <deck>/deck-brief.md · Plan: <deck>/design-decisions.md
Slides: <deck>/deck-state.json lists them (N slides); read bodies with slide_body.py
QA: run `qa.py --deck-dir DECK --json` once and treat FAILs as audit FAILs   (brand-audit only)
Plan check: `plan_check.py --deck-dir DECK` output is your deck-level tally   (design-crit only)
Extra checks: <client-specific rules, if any>                                 (brand-audit only)
Report once, in your definition's table format.
```

in the background, both; neither modifies files, so they cannot step on each
other. Do not restate the ten frameworks or the nine checks — they are in the agent
definitions.

## Brand audit per chunk (streamed during design)

With the `subagents` runner, `brand-audit` does not wait for the whole deck. Its rows are
per slide, so it runs on each design chunk the moment that chunk's `check chunk` passes, while
the other chunks are still designing; design-crit and blind-crit still run once, on the whole
deck, at §5 (they judge the deck as a sequence). Measured: audits only started after the whole
design phase, and design-crit alone took 22 min; the brand audit now finishes in the shadow of
the slowest chunk.

1. `imprimatur check audits --deck-dir D --begin --slides A-B` (the chunk's window: only its
   slides are hashed, so other chunks writing meanwhile are not its concern).
2. Spawn `brand-audit` in the background with the prompt above plus `Chunk: slides A-B`
   (its brief § Chunk mode: `qa.py --files` on the chunk, its slides' rows only).
3. When it reports, save the report verbatim to `D/audits/brand-audit-A-B.md`, then
   `imprimatur check audits --deck-dir D --slides A-B` (the window's end).

At §5, `imprimatur next` leaves `brand-audit` out of the step once every plan chunk has a
passed window and a saved report; otherwise it runs whole-deck as before (a sequential runner
always does). The deck's own `check audits --begin` … end brackets design-crit and blind-crit,
and its end check also fails while any chunk window is still running or failed: every audit
that ran stayed read-only, which is what the gate has always meant. Merging at §6 reads the
chunk reports from disk: every FAIL row, and per acronym only its first-use row.

## The blind pass

design-crit reads the brief and the plan before it looks, so it can see the intended slide
instead of the one on screen. `blind-crit` gets the pictures only — a hook denies it every
read that is not an image or `findings.md` — and it is a separate agent, not a design-crit
mode, for that reason: its abilities (read, alone) and its lane in `orchestrator_guard.py`
key on its agent type, which a mode inside design-crit (Bash, a boot that cats the brief)
could not have.

1. **Render and gate the evidence**, in the turn you spawn the other two auditors:
   `blind_crit.py render --deck-dir D` → `D/blind/r1/NN-slug.png` at half the canvas, plus
   the evidence gate (one render per slide, the right size, not blank, no two identical, none
   older than its slide). Exit 1 = **RECAPTURE**: fix the capture; never spawn on it. On success
   it prints the PNG paths, one per line, in groups of at most 14 (one group per critic).
   `render` refuses a round that already has a report; use the next round, or `--force`.
2. **Spawn** one `blind-crit` per ≤ 14 renders, in the background, prompt =
   `BLIND · round 1` + the PNG paths **as `render` printed them: paste the paths, never a
   folder** (the critic can only read files; given a folder it sees no picture and answers
   `recapture` on every slide). Nothing else: no brief, no messages, no plan.
3. **Save** its report verbatim to `D/blind/r1/report.md` (several instances: one after the
   other) and run `blind_crit.py verdict --deck-dir D`. It prints each reading (`SAYS`) beside
   the brief's `Message:` (`BRIEF`) and flags, by itself, a reading that carries none of the
   message's figures (not on a cover, closing or divider slide, by the pack's
   `templateRoles`: their line is a title, a date or a section name). Judge the rest: a reading **matches** when it carries the message's
   claim — the same subject and the same claim, direction or number; one that names the topic
   but not the claim, or another claim, is a mismatch. Re-run with `--mismatch 3,7`. "The
   designer meant it" is not a match: the reading is the evidence.
4. **The verdict word is the script's**, by the rule in `blind_crit.py` (recapture > revise on
   any major finding or mismatch > pass; a slide whose `| ambition: N` is under 7, or missing,
   is revise too, and the run prints the deck's mean). Report it verbatim. Its `revise` slides enter the
   merged fix list below as must-fix, each mismatch with SAYS and BRIEF quoted side by side;
   only the user can waive one (§ A blind finding the evidence contradicts). Every verdict is
   recorded (`gates.blind`): step 6 is done only when the last one is `pass`, so approving
   every slide does not close a `revise`. A reading whose figures are on no part of its slide
   is `recapture`: the critic saw no picture (check that its reads return images).
5. **Re-check after the revision** with a **fresh** instance (one that saw its own verdict
   anchors on it): `blind_crit.py render --deck-dir D --round 2 --files <touched>` (it adds every
   slide with an open finding from round 1, touched or not: a re-check scores only what it
   sees), spawn
   `blind-crit` with `RECHECK`, the new PNG paths and `D/blind/r1/findings.md` (the critic's
   own findings, no brief text), save to `D/blind/r2/report.md`, run
   `blind_crit.py verdict --deck-dir D --round 2 --recheck [--mismatch …]`. Each finding is
   scored resolved / partial / unresolved (unscored = unresolved), at most three regressions
   count, and partial or unresolved never recomputes to pass. A major regression carried into
   the next round (`R<n>` in that round's `findings.md`) is scored the same way, and an ambition
   finding from the slide's new `ambition:` number (7 or more: resolved). Round 3 follows the second
   revision; still `revise` there → escalate (the two-round cap below holds).

Cost: one render per slide (~1 s) and about 1.5 K tokens per image inside the blind critic;
nothing enters your context but the verdict output.

## A blind finding the evidence contradicts

A critic reading only pictures can misread one ("the middle box is empty" on a box that holds
its label). The report stays the critic's: never write into `blind/rN/report.md` beyond what the
critic returned — the verdict script flags a report that names slide source. In order:

1. **Remove the ambiguity by design.** A misreading says what a viewer may miss too: make the
   element unmistakable (one treatment for the elements of a set, a label that reads at the
   critic's size, no near-empty shape beside full ones). It is an ordinary revision; a fresh
   critic re-checks it (step 5). Never invent content to fill a gap the brief leaves open.
2. **Record the dispute beside the report**, not in it: `blind/rN/disputes.md` — the finding's
   id, what the source and the render show (a measured fact: the label's text, a pixel sample).
3. **Only the user waives it.** On their word, a waiver goes in `{DECK}/waivers.json`:
   `{"check": "blind.major", "slide": "04", "target": "<a piece of the finding>", "reason": "…",
   "by": "owner"}` (`blind.mismatch` targets a piece of the critic's "says:" reading;
   `blind.ambition` waives a slide's ambition score under 7). The
   verdict prints it WAIVED and stops counting it; the review page and the export summary list
   it. With nobody at the keyboard and no such word on record, stop and escalate: never waive
   for the user.

## Waivers

`qa.py` includes the copy lint and line-break checks. An exception the **owner** accepts goes
on record in `{DECK}/waivers.json` (check, slide, target, reason — `scripts/waivers.py`; ≤ 5
per deck, floor checks never), never as a silent edit or an agent's own call.

## Merge into one revision batch

When the reports land, build one numbered fix list per slide: brand-audit FAILs (`{DECK}/audits/brand-audit.md`, or the chunk reports `{DECK}/audits/brand-audit-*.md`; always
fix, exact line + token), blind-crit `revise` slides (always, per § The blind pass), design-crit `REVISE` rows you accept (an `amb` score under 7 is a REVISE row, an ambition mean under 7 a deck-level one; judgment — accept the top
finding unless it contradicts the brief; document a decline in `design-decisions.md`
§ Deviations), and any deck-level finding (template swap, re-inserted breather → re-lock the
plan row and re-run `plan_check.py`). Route and re-check per **`fix-routing.md`** (the
one table for audit findings and review comments) and `phase-4-design.md` § Revision
routing, in this order:

1. **Mechanical fixes by script**, one `apply_fix.py` call for all of them (`fix-routing.md`
   § Script first). What it reverts joins step 2's list.
2. **One fresh `deck-designer`** carrying every other fix of the round, numbered, each with
   its slide, line and the finding's words. One spawn per round, never one per chunk or per
   slide, and never a message to a chunk designer still alive from §4.
3. No variants unless the owner asked for one.

## Re-check discipline

After the designer reports `revised` (the rule is `fix-routing.md`'s; this is its audit-round
reading):

- **Script-only re-check** is the default: `qa.py --deck-dir D --files <touched> --json`.
  A token swap, a reworded label, a resized element needs nothing more.
- **Judgment re-check** only when the finding was judgment-type (logo, eyebrow, focal point,
  narrative role) **and** the fix changed layout: one targeted message to the auditor
  that raised it, with `slide_body.py <slide>` output for that slide only. Never re-spawn an
  auditor for a re-check; never re-review the whole deck. The one exception is blind-crit:
  its re-check is a fresh spawn on the touched slides' new renders (§ The blind pass, 5).
- **Deck-level tally** after a template swap comes from `plan_check.py`, not a second crit.

**Max 2 revision rounds per deck stage**, and the per-slide cap of 2 cycles still holds — a
slide needing a third cycle, or the same finding failing twice, escalates
(`escalation-and-errors.md`). Approved slides are frozen unless a §9 comment touches them.

## Examples of routing

- Brand-audit: *"Subtitle contrast fails — `muted-soft` is decorative-only below 18px; use
  `muted` on line 67."* → fix as given → script re-check.
- Design-crit: *"Title reads as label ('Status Update'); assertion: 'Q2 delivery on track:
  87 % sprint completion.'"* → accept unless narrative intended a label → designer edits
  the title → script re-check (a title edit does not change layout).
- Design-crit deck-level: *"template-monotony: slides 4, 5, 6 all `02-content-bullets`."* →
  re-lock slide 5 to `02-content-bullets-focal` in the plan → `plan_check.py` → the owning
  chunk agent re-creates slide 5 with `new_slide.py --force` → script re-check.

## Why parallel auditing is safe now

The old pitfall ("brand-audit finds a colour issue → designer fixes → design-crit reviews
old HTML") described a flow where fixes were applied *between* the two audits. They are
not: both audits read the same frozen set, and fixes are applied once, afterwards. Serial
audits cost 20 min per deck for no additional coverage.

## Done when

- [ ] Both auditors spawned in the same turn with the header block; both reports in
- [ ] Blind pass: evidence gate OK, `blind-crit` report saved, `blind_crit.py verdict` word
      reported verbatim; after a revision, a fresh re-check scored every finding
- [ ] Mechanical fixes applied by `apply_fix.py` first; the rest of the merged list in one fresh designer per round (≤ 2 rounds); no variant the owner did not ask for
- [ ] Touched slides re-checked by script (judgment re-check only where warranted)
- [ ] Deck-level verdict PASS (from `plan_check.py` + design-crit's named tells) or resolved
- [ ] `deck-state.json` shows every slide `approved`; no `pending`/`written`/`revised` left
- [ ] Phase boundary: `{DECK}/handoff/session-7.md` written (`next --handoff`; declined findings are
      already in `design-decisions.md` § Deviations, so a `--note` carries only what no file
      does) and the user offered a fresh session (`state-tracking.md` § Phase boundaries)
