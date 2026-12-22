# Evals

Two different things live here, graded two different ways.

## 1 · Scripted graders — `scripts/run_evals.py`

These run today and are part of `scripts/validate_all.sh`.

```bash
scripts/run_evals.py audit                      # recall + precision on the pack's seeded fixtures
scripts/run_evals.py designer <dir-of-slides>   # qa.py + per-slide assertions
scripts/run_evals.py cobrand                    # co-brand lockup: applied by new_slide.py, seeded breaks FAIL (stage-cobrand/)
scripts/run_evals.py bookkeeping                # log_slide.py --deviation keeps one line per slide (stage-bookkeeping/)
scripts/run_evals.py export                     # PPTX: inline runs, sup/sub, text over bg layers (pptx-export/tests/fixtures/)
scripts/run_evals.py contrast                   # contrast over sibling gradient / solid layers (same bg-layers fixture)
scripts/run_evals.py diagram                    # check_diagram.py + the QA freeze: seeded defects FAIL, look-alikes pass (stage-diagram/)
scripts/run_evals.py narrative <briefs.md>      # SLIDE BRIEF fields + visual-slide count + Notes: per Speaker notes:
scripts/run_evals.py critic --design-crit R --blind-crit R   # critic recall + precision (stage-critic/)
scripts/run_evals.py critic-fixture [--no-browser]           # fixture rot: stage-critic/ holds exactly its seeds
scripts/run_evals.py review <staged-deck> [--no-browser]     # deck-review refine loop, end state (stage-review/)
scripts/run_evals.py setup <id> <dir>           # stage one eval's isolated working folder
```

`scripts/test_eval_graders.py` tests the critic parsers, the scoring, the fixture-rot check
and the review grader with canned reports and hand-played end states (no model, no browser).

**`audit` is the one that matters most**, and it is the one `evals.json` has specified
since it was written without anything ever computing it. It runs `validate.py` and
`check_contrast.py` over the pack's `evals/stage-brand-audit/` fixtures and compares the
result against the recorded ground truth.

The failure it exists to catch is **fixture rot**, not a broken validator. A seeded fixture
is only ground truth while it contains exactly the seeded violations and nothing else — and
that has already failed once, when stale font paths and a dropped `data-template` added six
phantom failures per file and the eval had to be repaired rather than trusted. Any count
that does not match `expected_script_output` is treated as a false positive.

Each seed carries an explicit `scripted: true|false`. Read that field, not `detectable_by`,
which is prose — one seed's `detectable_by` names `validate.py` precisely in order to say
that validate.py does **not** catch it (a raw hex that is itself a sanctioned pack token
passes the palette census; the violation is that it was written inline rather than as a
token class, which no script checks).

Current: 6 of 10 seeds are script-detectable. The other 4 are the `brand-audit` agent's
job — logo placement, eyebrow format, acronym expansion — and no script should pretend
to score them.

## 2 · Stage and acceptance evals — `evals.json`

Twelve evals needing a model in the loop. `run_evals.py setup <id> <dir>` stages the working
folder and prints the prompt; `run_evals.py designer|narrative` grades what comes back.

Stage evals (1–4, 6, 10, 12, 13) are the ones to iterate on after changing an agent. Acceptance evals
(7–9) walk the full ten phases and are for before declaring a pipeline-wide change done.

## 3 · Trigger evals — `trigger-eval.json`

Twenty realistic queries — 9 that should reach this skill, 11 near-misses that should not.
The negatives are the valuable half: reading an existing `.pptx`, building an HTML
dashboard, exporting an already-reviewed deck, rebuilding one diagram, and — the closest
one — forging a design-system pack, which is `design-system-forge`'s job, not this one.

Run the optimiser with:

```bash
cd <skill-creator>
python3 -m scripts.run_loop \
  --eval-set   <plugin>/skills/imprimatur/evals/trigger-eval.json \
  --skill-path <plugin>/skills/imprimatur \
  --model      claude-opus-5 \
  --max-iterations 3 --verbose
```

It splits the set 60/40 train/test, runs each query three times for a stable trigger rate,
and selects on the held-out half so the description is not tuned to the queries it was
optimised against.

> **Requires a working `claude -p`.** The loop shells out to the CLI for every query. If
> the CLI cannot authenticate, every query returns nothing, the harness reads that as
> *did not trigger*, and you get a uniform 0/3 across positives and negatives alike — which
> looks like a catastrophically bad description rather than an auth failure. Check
> `echo hi | claude -p` first; the tell is that the **negative** cases "pass" too.

`design-system-forge` has its own `trigger-eval.json` built around the mirror-image
boundary: pack-building triggers it, deck-building does not.

## 4 · Critic calibration — `stage-critic/` (eval 12)

A seeded deck whose right answers are known, so a change to `design-crit` or `blind-crit` (a
slimmer prompt, a cheaper model) can be measured before and after instead of argued about.

Eight slides built with `new_slide.py` from the ACME pack, which the deck pins in its own
`deck-state.json` the way every deck declares its pack (the house pack would put a real
company name and licensed fonts into the engine tree). Five slides carry one judgment
defect each and three are clean look-alikes; `qa.py` and `plan_check.py` pass all eight,
because the critics are there for what the scripts cannot see.

| slide | seed | design-crit | blind-crit |
|---|---|---|---|
| 01 cover | clean (control) | PASS | pass |
| 02 three columns | **label title** "Current situation" (4) | REVISE | revise |
| 03 big number | clean, look-alike of hero-less / label title: one figure, no title | PASS | pass |
| 04 comparison | **card-in-card**: a bordered box inside the bordered pilot panel | REVISE | revise |
| 05 divider | clean, look-alike of centered-everything: centred on purpose | PASS | pass |
| 06 four columns | **hero-less**: title at the column-head step, four equal columns (1) | REVISE | revise |
| 07 process | **accent with two meanings**: legend says blue = a manager decides, the automatic Send step is blue too (8) | REVISE | not scored |
| 08 statement | **contradicts its brief**: "ran as empty as the rest" against "fell from 4.1% to 2.3%" | REVISE | revise (via `blind_crit.py`'s mechanical mismatch) |

`ground-truth.json` holds, per slide, the expected verdict per critic, the defect (framework
number or tell, `scripted: false` for every seed), the `markers` the slide body must still
contain and the `absent` strings it must not, and the identity words a finding uses when it
names the right defect.

```bash
scripts/run_evals.py setup 12 <dir>         # stage the deck, pinned to its pack; prints the run recipe
scripts/blind_crit.py render --deck-dir <dir>   # EVIDENCE OK, then spawn the two critics as §5 does
scripts/run_evals.py critic --design-crit <dir>/design-crit.md --blind-crit <dir>/blind/r1/report.md
```

The grader parses design-crit's `| slide | verdict | top finding | fix |` table (a slide with no
row reads as PASS and is listed) and blind-crit's slide lines through `blind_crit.parse_report`,
deriving each slide's verdict by the script's rule (a major finding or a reading without the
brief's figures → revise). It prints recall, precision, the missed and spurious slides, and
how many true flags named the seeded defect (right verdict, right reason). A low score exits
0: it is a measurement. `critic-fixture` is the rot check and belongs in `validate_all.sh`.

**Baseline** (`stage-critic/baseline/`, 2026-12-01, Opus 5.5, installed plugin 1.8.1, one run
each, raw reports beside `baseline.json`): design-crit recall 5/5, precision 5/5, every seed
named; blind-crit recall 4/4, precision 4/5, the spurious flag on 05 (the eye lands on the
divider's big chapter number). On 2026-12-22 that number came off slide 05 and the store grid
became its main picture: the critics had named a real fault in a slide the key calls clean. Blind
crit's verdicts on 05 from before that date read the old slide. One run is one sample: run the pair two or three times
before reading a difference of one slide as a regression.

**Model tiering** (`stage-critic/experiments/2026-12-01-tiering/`, two runs per cell on the
phase-5 prompts, a `general-purpose` stand-in reading the branch's agent files, hooks not
running): design-crit on Sonnet matched Opus (5/5, 5/5 twice); Haiku kept recall but added one
spurious REVISE per run. blind-crit on Sonnet and Haiku missed the card-in-card on 04 (rated
minor) in three of four runs. No `model:` line changed. `experiments/` is never staged.

## 5 · The refine loop — `stage-review/` (eval 13)

Three slides in their review round and an `annotations.json` with four open items in the
harness's own shape: two comments (a1 a label title, a3 a legend–fill mismatch), one direct
edit with `decl` and `intent` (e1, caption 28 → 34 px, the pack's `acme-lead` step, not yet
materialised), and one comment that must be declined (a2: set the source line at 16 px,
below the pack's 24 px floor). A model runs `deck-review` §2–§5 on a staged copy; the grader
reads only the end state:

- every annotation `resolved` or `declined` with a note; a1, e1, a3 resolved and a2 still declined;
- the work is in the source: the title rewritten as a claim, the caption on `text-acme-lead`
  (not an `!important` or a raw size), no filled "Runs on its own" chip, the source line still
  on the caption step;
- no `deck-review-edits` block, `apply_edits.py --check` exits 0, `fact_record.py --check`
  exits 0 (the round recorded its facts first and gave the title change a reason);
- `qa.py` clean on the touched slides, slide list unchanged.

```bash
scripts/run_evals.py setup 13 <dir>       # then run the refine loop in <dir>
scripts/run_evals.py review <dir>
```

## 6 · Trigger evals for the other skills

`deck-review`, `pdf-export`, `pptx-export`, `html-export` and `svg-reconstruct` each carry
`evals/trigger-eval.json` in the same shape: 9 queries that should trigger, 11 near-misses.
The near-misses are the sibling exports against each other (editable → pptx, pixel-faithful →
pdf, one offline file with motion → html), the orchestrator and the forge, general-purpose
document work (an arbitrary `.pptx`, merging or filling PDFs, Word comments), dashboards and
live-data charts (the pack's chart snippets, not `svg-reconstruct`), and for `deck-review` a
code review and a web-page critique. Run them with the optimiser command above, pointing
`--skill-path` at the skill; nobody has run them yet, and no description was changed.

