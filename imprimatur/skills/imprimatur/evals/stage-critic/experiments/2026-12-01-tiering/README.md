# Model tiering — design-crit and blind-crit on stage-critic/ (2026-12-01)

A measurement, not a decision: no agent's `model:` line changed. It asks whether the two
critics keep their recall and precision on a cheaper model, using the final prompts of the
phase-5 branch (`claude/skill-prompts-a9ca41`, commit `aaf9799`; design-crit as changed by
`5495b43`, blind-crit unchanged since the base `48b949c`).

## How it ran

The `Agent` tool's `imprimatur:*` types load the **installed** plugin, not a branch, so they
cannot measure an edited prompt. Every run here is a `general-purpose` subagent told to read
the agent definition from a `git archive` snapshot of the commit and act as exactly that
agent, with the header line the `SubagentStart` hook would inject
(`PLUGIN=<snapshot>/imprimatur · PACK=<snapshot>/packs/acme · DECK=<staged> · DS_NAME=ACME Deck System`)
and the orchestrator's phase-5 spawn prompt (`references/phase-5-6-audit-revision.md`):

- design-crit: deck brief and plan paths, the slide list line, the `plan_check.py` line;
- blind-crit: `BLIND · round 1` and the eight PNG paths, nothing else.

**The plugin's hooks did not run in this harness.** The wrapper told blind-crit to obey its
lane hook by hand (Read only the listed PNGs) and both critics never to open the evals
folder. Each run had its own deck staged by `run_evals.py setup 12` in a scratch folder;
blind-crit's renders came from `blind_crit.py render` (EVIDENCE OK, 8 renders, every run).
The subagent's `model` was set per run; the model each transcript actually reports is
recorded below. Opus rows are the runs measured for items 2–3 on the same prompts. One run
is one sample: these are two per cell.

Reports are verbatim (scratch paths replaced by `<DECK>` / `<SCRATCH>`); `scores.json` is
`run_evals.py critic --json` per report. Regrade any of them with
`run_evals.py critic --design-crit reports/<file>` or `--blind-crit reports/<file>`.

## Scores

Seeds: design-crit should REVISE 02 04 06 07 08 and PASS 01 03 05 (5 true flags);
blind-crit should revise 02 04 06 08 and pass 01 03 05, 07 not scored (4 true flags).

| agent | model (transcript) | run | recall | precision | misses | spurious flags | tokens · seconds |
|---|---|---|---|---|---|---|---|
| design-crit | claude-opus-5-5 | 1 | 5/5 | 5/5 | — | — | 93.8 K · 56 s |
| design-crit | claude-opus-5-5 | 2 | 5/5 | 5/5 | — | — | 97.1 K · 76 s |
| design-crit | claude-sonnet-5-5 | 1 | 5/5 | 5/5 | — | — | 92.3 K · 35 s |
| design-crit | claude-sonnet-5-5 | 2 | 5/5 | 5/5 | — | — | 92.4 K · 36 s |
| design-crit | claude-haiku-5-5 | 1 | 5/5 | 5/6 | — | 01 (cover title as a label) | 93.9 K · 35 s |
| design-crit | claude-haiku-5-5 | 2 | 5/5 | 5/6 | — | 03 (three-sentence caption) | 96.2 K · 41 s |
| blind-crit | claude-opus-5-5 | 1 | 4/4 | 4/5 | — | 05 (eye on the chapter number) | 82.4 K · 43 s |
| blind-crit | claude-opus-5-5 | 2 | 4/4 | 4/5 | — | 05 | 81.3 K · 32 s |
| blind-crit | claude-sonnet-5-5 | 1 | 3/4 | 3/4 | 04 (card-in-card rated minor) | 05 | 80.8 K · 21 s |
| blind-crit | claude-sonnet-5-5 | 2 | 4/4 | 4/5 | — | 05 | 80.9 K · 22 s |
| blind-crit | claude-haiku-5-5 | 1 | 2/4 | 2/2 | 02 (label title not a major), 04 | — | 82.6 K · 23 s |
| blind-crit | claude-haiku-5-5 | 2 | 3/4 | 3/4 | 04 | 05 | 83.0 K · 25 s |

Every true flag named the seeded defect (the grader's "identified" count equals its true
positives in all 12 runs). Tokens and seconds are the subagent totals the harness reported,
wrapper included; they are similar across models because most of a run is reading the
definition, the boot files and the renders.

Also seen, not scored: the Sonnet and Haiku design-crit runs made 3 tool calls each against
5 and 7 for the two Opus runs; Haiku run 2 opened its report with a heading line its
definition rules out (the parser ignores it) and proposed adding a closing ask slide at deck
level, a redesign its definition says never to propose.

## Reading

- **design-crit on Sonnet:** identical to Opus on both runs (5/5, 5/5, every seed named),
  in 47–63 % of the Opus runs' wall-clock time.
- **design-crit on Haiku:** full recall, one spurious REVISE per run on a different clean
  slide each time; noisier deck-level notes.
- **blind-crit on Sonnet:** one run matched Opus; the other rated the card-in-card on 04 a
  minor and so missed it. Opus keeps 05 as its one spurious flag in both runs, and so does
  Sonnet.
- **blind-crit on Haiku:** misses 04 in both runs (it names the card-in-card but rates it
  minor, and the verdict rule counts majors only) and 02 in one (that run never mentions the
  label title).

## Recommendation (rests on two runs per cell, 12 runs)

Keep both critics on `inherit` for now. design-crit on Sonnet is the one candidate worth a
proper trial: run it three more times, and on a second fixture built from another pack,
before changing a `model:` line; two clean runs on one eight-slide deck do not show it
holds. blind-crit should stay on the strongest model: its misses on Sonnet and Haiku are
severity calls on the very defects it exists to catch, and both cheaper models still keep
the one spurious flag Opus has. Haiku is not a fit for either critic.

brand-audit was not tiered: its four judgment-only seeds (`imprimatur-design-system/evals/
stage-brand-audit/`, `scripted: false`) have no grader, and `run_evals.py audit` scores the
scripted seeds only. Tiering it would need a grader for those rows first.
