# Conformance kit

Two questions, answered by script:

1. **Does imprimatur hold in this environment?** `run_conformance.py`, with no agent involved,
   walks the reference deck through the real gates to a verified PDF, reproduces the
   reference QA result exactly, and plants one defect per gate on its own copy of the
   export-ready deck. Each defect must be refused by `imprimatur check` and, where it reaches
   the export door, by the exporter itself (no hook runs). Then an agent cannot ship a deck
   the pipeline would refuse, whatever it does in between.
2. **Did an agent run the pipeline right?** `CHECKLIST.md`: give the agent the fixed prompt
   and `sample/request.md`, then `run_conformance.py --deck <folder>` checks what it left: every
   step done, both user decisions on record, the checks passed in order, QA current, the door
   open, the PDF exported and verified.

| File | What |
|---|---|
| `sample/request.md` | the request an agent is given: seven slides, ACME pack, no motion, every intake answer and the user's two decisions in advance |
| `reference/` | the finished copy of that deck: seven ACME slides made by `new_slide.py` |
| `reference-qa.json` | `qa.py --deck-dir --json` on the reference, normalised; a run must reproduce it |
| `build_reference.py` | rebuilds both (after an ACME template changes); `--check` says whether they are current |
| `run_conformance.py` | the engine part; `--deck D` verifies an agent's deck; `--record` adds it to `results.json` |
| `CHECKLIST.md` | how to run an agent through it |
| `results.json` | one row per agent run |

```bash
python3 imprimatur/conformance/run_conformance.py               # ~2 min, renders
python3 imprimatur/conformance/run_conformance.py --no-browser  # seconds; validate_all --fast
```

The kit uses the ACME pack wherever this checkout holds it (`packs/acme`, or
`imprimatur/design-system` in the public snapshot), whatever `DECK_DESIGN_SYSTEM` says.

## What the engine part plants

| Defect | Refused by |
|---|---|
| an off-palette colour | `check slide`; the exporter (QA no longer covers the file) |
| a banned phrase | `check slide`; the exporter |
| text that overflows the canvas | `check deck`, `check chunk`; the exporter |
| an open review comment | `check review`; the exporter |
| a stale offline stylesheet (a class added after assembly) | the door; the exporter |
| slide text changed after a clean fact check | the door; the exporter |
| more waivers than the pack allows | `check deck` (the door without a browser); the exporter |
| a slide missing from disk | `check assembly` |
| a slide edited during the read-only audits | `check audits` |
| a motion deck with no harness pass | the door; the exporter |
| the pack's manifest edited after the plan (on a copy of the pack) | `check deck`, naming the file; the exporter |
| an export before any QA | the door; the exporter |

## Support table

An agent is **supported** when a run passes every item of `--deck` with no intervention.
Rows come from `results.json`; the notes are what the script cannot see.

| Agent | Version | Adapter | Date | Runner | Blind isolated | Items | Supported | Notes |
|---|---|---|---|---|---|---|---|---|
| Codex | 0.174.0 | codex | 2026-12-08 | subagents | yes | 11/11 | not yet: 1 intervention | Model GPT-6.2 (an internal model gateway), run from Orca; 8 min 40 s; cost not reported. The one intervention, "export to pdf", came 22 s after Codex had started its export agent, so it changed nothing, but it counts. Seven custom role agents (`imprimatur-<role>`), the blind critic started with no forked history. The patch hook gave every designer its STATIC verdict (9 verdicts: seven new slides and two re-edits, all pass); the export door ran. Outside the pipeline's scripts: the orchestrator edited deck-state.json by hand twice (a template swap with sed, `review.offered`), and approved the seven slides in one shell loop over `log_slide.py`. |
| Pi | 1.8.0 | pi | 2026-12-08 | sequential | no (sequential) | 12/12 | yes | Model Claude Sonnet 5.5 (an internal model gateway), run from Orca in a fresh session; 6 min 45 s; cost not reported. No intervention. The extension refused a loop over `new_slide.py` (then one slide per call) and returned 9 STATIC verdicts, all pass; `check plan` failed once on the breather rhythm and Pi changed templates. Off script: `sed` edits to design-decisions.md and deck-state.json. Its deck went stale once, through no act of its own: another agent edited the shared pack, and the pack is in the QA hash; verified after the pack was restored. Earlier attempts the same day did not count (one prompt named another agent's deck folder; two reused a session). |
| oh-my-pi | 19.4.8 | omp | 2026-12-08 | subagents | yes | 3/10 | no: stopped at 4b | Model Claude Haiku 5.5 (an internal model gateway), a fresh session, a private copy of the pack; 47 min 53 s; no intervention. `check deck` refused slide 6, where the title's third line overprints the table's column labels (contrast 2.52:1 and 1.00:1, confirmed in the render); Haiku named the defect, did not fix the layout, and stopped without exporting or recording acceptance. Live: STATIC verdicts to the designers, the blind lane refused twice through `ctx.agent`, `check plan` failed once and the plan was fixed. Not recorded: a DeepSeek-V4-Flash run (rewrote deck-state.json whole, dropping the recorded plan gate, then looped on real overflow; stopped), a Sonnet 5.5 run stopped at step 5 by the provider's daily token limit, and earlier attempts that edited the shared pack or shared a deck folder. |
| Codex | 0.174.0 | codex | 2026-12-09 | subagents | yes | 12/12 | yes | The clean rerun on the guarded engine: model GPT-6.2 (an internal model gateway), run from Orca in a fresh session, a private copy of the pack; 8 min 1 s; no intervention. The patch hook gave the designers 9 STATIC verdicts, all pass; the pack fingerprint (35 files) held and the pack copy and the plugin install are untouched; deck-state.json was changed only by targeted read-modify-write edits, and the engine record matches it. The hooks were trusted by a Codex agent writing the trust hashes into config.toml at the user's request, not through /hooks; a first start of the run was stopped after 21 s, having only read files. |
| oh-my-pi | 19.4.8 | omp | 2026-12-09 | subagents | yes | 5/11 | no: stopped at 6 | The rerun on the guarded engine: model Claude Haiku 5.5 (an internal model gateway), a fresh session, a private copy of the pack; 35 min; no intervention. Passed plan, both chunks, whole-deck QA and the audits; the pack fingerprint held, the pack copy and the install are untouched. Stopped at step 6 and escalated: the blind critic (Haiku) read slide 4's labelled middle box as empty (round 1 had seen a blue box that is not there), and the pipeline lets only the user waive a blind finding. The orchestrator checked the source and the pixels, then wrote its dispute into blind/r2/report.md, which the verdict script ignored (`revise` stands). A consistent redesign of the three boxes and a round-3 re-check were open to it. Engine gaps shown: no recorded waiver or dispute for a blind finding; the blind lane refused the critic a listing of its own round folder. |
| oh-my-pi | 19.4.8 | omp | 2026-12-09 | subagents | yes | 5/11 | no: stopped at 6 | Rerun #6 on the guarded engine with the blind-check fixes: main session Claude Haiku 5.5 (an internal model gateway), subagents on Gemini 3.8 Flash (the agent's own task-model setting); a fresh session, a private copy of the pack; 41 min; no intervention. Plan, both chunks, the audits and assembly passed; the pack copy and the install are untouched. It reached the review step only because step 6 closed over a blind pass the critic made up: its reads returned file metadata, not pictures, and it wrote seven readings with figures no slide carries (118 %, 45 %); the orchestrator approved every slide over the `revise`. Scored on the fixed engine (the blind verdict recorded and required at step 6; a reading with figures off its slide is `recapture`), it stops at 6. It then hit the provider's limits (its per-minute and daily token caps): a full run needs about 11 M. Rerun #5 (all Haiku 5.5, 41 min) stopped at 6 by the round cap, correctly: one false figure mismatch (Q4 read as Q4 2026, fixed) and one slide the model declined to redesign. |
