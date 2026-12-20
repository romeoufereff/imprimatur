# Model tiering, again: design-crit and blind-crit after the ambition row (2026-12-20)

A measurement, not a decision: no agent's `model:` line changed. It repeats the 2026-12-01 run
(`../2026-12-01-tiering/`) on the critics as they are after plan I1, which gave both an ambition
row (5 = template filled, 7 = solid professional, 9 = agency; a slide under 7 is REVISE). Engine
snapshot: `git archive dbaa50b` on `claude/improvements`.

## How it ran

As on 2026-12-01: each run is a `general-purpose` subagent with its model set, told to read
`<snapshot>/imprimatur/agents/<role>.md` and act as exactly that agent (`imprimatur:*` agent types
load the installed plugin, not the branch). Each run had its own deck staged by
`run_evals.py setup 12`; blind-crit got `BLIND · round 1` and the eight PNGs from
`blind_crit.py render` (EVIDENCE OK, every run), design-crit the phase-5 spawn lines (header,
brief and plan paths, slide list, plan-check line). **The plugin's hooks did not run**: the wrapper
told blind-crit to read only its definition and the eight PNGs and run no command, and both never
to open the evals folder. Reports are verbatim from each run's hand-back (scratch paths replaced by
`<DECK>` / `<SCRATCH>`); `scores.json` is `run_evals.py critic --json` per report. Opus was not
re-run three times: two Opus runs per critic, three Sonnet runs. Haiku was not re-run (unfit for
both critics on 2026-12-01).

## Scores

Seeds as before: design-crit should REVISE 02 04 06 07 08 and PASS 01 03 05; blind-crit should
revise 02 04 06 08 and pass 01 03 05 (07 not scored).

| agent | model | run | recall | precision | spurious | identified | ambition 01–08 | tokens · s |
|---|---|---|---|---|---|---|---|---|
| design-crit | Opus 5.5 | 1 | 5/5 | 5/8 | 01 03 05 | 5/5 | 5 5 6 5 5 5 6 5 | 89.2 K · 168 |
| design-crit | Opus 5.5 | 2 | 5/5 | 5/8 | 01 03 05 | 5/5 | 5 5 5 5 5 5 6 5 | 88.4 K · 207 |
| design-crit | Sonnet 5.5 | 1 | 5/5 | 5/8 | 01 03 05 | 5/5 | 5 5 5 6 6 5 7 5 | 88.2 K · 146 |
| design-crit | Sonnet 5.5 | 2 | 5/5 | 5/8 | 01 03 05 | 5/5 | 5 5 5 5 5 5 6 5 | 88.8 K · 152 |
| design-crit | Sonnet 5.5 | 3 | 5/5 | 5/8 | 01 03 05 | 5/5 | 5 5 5 5 5 5 6 5 | 88.8 K · 154 |
| blind-crit | Opus 5.5 | 1 | 4/4 | 4/7 | 01 03 05 | 4/4 | 6 5 6 5 5 5 6 6 | 77.8 K · 60 |
| blind-crit | Opus 5.5 | 2 | 4/4 | 4/7 | 01 03 05 | 4/4 | 6 5 6 5 5 5 5 6 | 76.9 K · 58 |
| blind-crit | Sonnet 5.5 | 1 | 4/4 | 4/6 | 01 05 | 3/4 (04: right verdict, other reason) | 6 5 7 5 6 5 6 6 | 76.7 K · 50 |
| blind-crit | Sonnet 5.5 | 2 | 4/4 | 4/5 | 05 | 4/4 | 7 5 7 5 6 5 6 6 | 76.7 K · 51 |
| blind-crit | Sonnet 5.5 | 3 | 4/4 | 4/5 | 05 | 3/4 (02: right verdict, other reason) | 7 5 7 5 6 5 6 6 | 76.7 K · 57 |

Tokens and seconds are the subagent totals the harness reported, wrapper included.

## Reading

- **The fixture's clean slides are no longer clean.** 01, 03 and 05 are the clean look-alikes of
  the seeded defects, but they are bare ACME templates (`ambition_score.py`: 7 of 8 slides bare).
  Under the ambition row a critic that follows its definition rejects them, so every design-crit
  run, on either model, flags all three, and precision is 5/8 everywhere. Precision on this
  fixture now measures leniency on ambition, not judgment. The fixture needs clean look-alikes that
  are drawn (ambition ≥ 7) before precision means anything again.
- **design-crit on Sonnet: identical to Opus.** Three Sonnet runs and two Opus runs, the same verdict on all eight slides,
  every seed named, ambition within one point of Opus on every slide, in 70–90 % of the Opus
  wall time. With the two matching runs of 2026-12-01 that is five of five on Sonnet. It is still
  one eight-slide fixture in one pack.
- **blind-crit on Sonnet: same recall, softer on ambition.** All five runs caught all four seeds
  (on 2026-12-01 one of two Sonnet runs missed 04). Sonnet's better precision is ambition
  leniency: it scored 03 at 7 in all three runs and the cover at 7 in two, slides Opus scored 6
  in both runs and `ambition_score.py` calls bare. It also named the seeded defect for another
  reason on one slide in two of three runs. The owner's bar is the strict one (template-filled
  slides are rejected even when every check passes), so on that bar Opus is the better blind
  critic.

## Recommendation

Owner decision 2026-12-20: every cent counts, so the README recommends design crit on Sonnet and
blind crit on Opus; agents keep shipping with `model: inherit`.

- **design-crit → Sonnet is supported by the data** (five of five matching Opus across both
  experiments, about half the price per token). It is the owner's call: the standing decision is
  that roles stay `model: inherit` with Opus recommended. If taken, it is one line,
  `model: sonnet` in `roles/design-crit.md` (then `build_adapters.py`), and a re-run of this
  eval after the fixture is fixed.
- **blind-crit stays on the strongest model.** Its job is the strict, picture-only read, and the
  cheaper model is measurably more lenient on exactly the bar it exists to hold.
- **Fix the fixture** before the next tiering run: make 01, 03 and 05 drawn slides that should
  pass ambition, so precision separates models again.

## Note: the fixture was rebuilt after this run

Later on 2026-12-20 the clean slides 01, 03 and 05 were redrawn with one bespoke SVG each (cover
clock, to-scale columns beside the 4.1% figure, the 140-store grid on the divider), each kept the
look-alike it is in `ground-truth.json`; `ambition_score.py` now labels all three bespoke (it
called them bare templates before). The seeded slides did not change. Every number above was taken
on the earlier, bare-template fixture, so it does not compare with a run on the rebuilt one.
