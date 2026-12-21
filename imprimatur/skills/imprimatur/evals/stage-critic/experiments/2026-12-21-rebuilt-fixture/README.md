# The critics on the rebuilt fixture (2026-12-21)

A measurement, not a decision: no agent's `model:` line changed. The 2026-12-20 tiering run
(`../2026-12-20-tiering/`) found that the fixture's clean look-alikes 01, 03 and 05 were bare
templates, so under the ambition row every critic rejected them and precision measured leniency on
ambition, not judgment. The fixture was then rebuilt (01, 03 and 05 each carry one bespoke SVG;
`ambition_score.py` labels all three bespoke). This run asks whether precision means something
again, and whether the gap between the two models on blind crit survives.

## How it ran

As on 2026-12-20: each run is a `general-purpose` subagent with its model set, told to act as
exactly `<snapshot>/imprimatur/agents/<role>.md` (engine snapshot: `git archive` of
`claude/plan-leftovers` at ff3414b). Each run had its own deck staged by `run_evals.py setup 12`
(ACME pack). Blind crit got `BLIND · round 1` and the eight PNGs from `blind_crit.py render`, read
nothing else and ran no command; design crit got the phase-5 spawn lines (header, brief and plan
paths, slide list, `PASS check plan`). The plugin's hooks did not run. Reports are verbatim from each
run's hand-back; `scores.json` is `run_evals.py critic --json` per report. **One run per model per
critic** (four runs), so a difference of one slide is not a finding.

## Scores

Seeds as before: design crit should REVISE 02 04 06 07 08 and PASS 01 03 05; blind crit should
revise 02 04 06 08 and pass 01 03 05 (07 not scored).

| agent | model | recall | precision | spurious | identified | ambition 01–08 | tokens · s |
|---|---|---|---|---|---|---|---|
| design-crit | Opus 5.5 | 5/5 | 5/5 | — | 5/5 | 7 5 7 5 7 5 6 5 | 95.7 K · 158 |
| design-crit | Sonnet 5.5 | 5/5 | 5/5 | — | 5/5 | 7 5 7 5 7 5 6 5 | 90.0 K · 86 |
| blind-crit | Opus 5.5 | 4/4 | 4/5 | 05 | 3/4 (06: right verdict, other reason) | 7 5 7 5 6 5 6 5 | 76.8 K · 35 |
| blind-crit | Sonnet 5.5 | 4/4 | 4/5 | 05 | 4/4 | 7 5 7 5 6 5 6 6 | 76.6 K · 30 |

Tokens and seconds are the subagent totals the harness reported, wrapper included.

## Reading

- **Precision measures judgment again.** With 01, 03 and 05 drawn, design crit on both models
  passed all three and named every seed for the right reason: 5/5 on every count, the same ambition
  score on every slide. On 2026-12-20, with the bare look-alikes, both scored 5/8.
- **design crit on Sonnet: identical to Opus, again**, in 54 % of the Opus wall time. With the
  earlier runs that is six of six Sonnet runs matching Opus.
- **blind crit: the two models agree on this fixture.** Both caught all four seeds, both passed 01
  and 03 at ambition 7, and both rejected 05 for the same reason: the divider's large "02" is
  the first thing the eye lands on, and the 12-of-140 grid that carries the point is small. That is
  arguably a real defect of the rebuilt 05 (design crit saw it too, as a minor), not a model
  error; the ground truth calls 05 clean, so it counts as spurious here.
- **The Sonnet leniency of 2026-12-20 did not reproduce.** Then, Sonnet scored the bare 03 and the
  cover at 7 where Opus gave 6. Now 01 and 03 are drawn and both models give 7, and on the bare seeds
  (02 04 06 08) Sonnet scored 5 5 5 6, Opus 5 5 5 5. The fixture no longer has a bare slide that
  should pass, so it can no longer show the leniency the earlier run measured; one run each is
  also too few to call the models equal on blind crit.

## Recommendation

No change: the README keeps design crit on Sonnet (now six of six) and blind crit on Opus (the
owner's strict bar, and the one measurement that separated the models). To settle blind crit, the
fixture needs a bare-template look-alike that should be rejected on ambition alone beside a drawn
one that should pass, and three runs per model. Separately, decide whether 05's dominant "02" is a
defect the fixture should own (then mark it in `ground-truth.json`) or the clean look-alike should
lose it.
