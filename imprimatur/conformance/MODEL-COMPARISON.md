# Model comparison

The README's "which model for which job" table is guidance from use. This is the measurement
that is meant to back it or change it: the same request and pack, five model mixes, several
runs of each, scored by the pipeline's own checks. The results are not kept in the repository:
the collector writes them into the run folder, and a change to the README's table is proposed
in a merge request with those tables in its description.

## The mixes

| Role | all-haiku | all-sonnet | all-opus | default | cheapest |
|---|---|---|---|---|---|
| orchestrator (the session) | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Sonnet 5.5 | Sonnet 5.5 |
| deck-narrative | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | **Opus 5.5** | Sonnet 5.5 |
| deck-designer | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Sonnet 5.5 | **Haiku 5.5** |
| brand-audit | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Haiku 5.5 | Haiku 5.5 |
| design-crit | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Sonnet 5.5 | Sonnet 5.5 |
| blind-crit | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | **Opus 5.5** | Sonnet 5.5 |

Effort is `high` for every mix, so the mixes differ by model only. `model-comparison.json`
holds the exact model names, prices and the agent's command line; nothing else here names one.

A sixth mix, `tiered`, runs the engine's own model mix (`--set-models mix`): the request asks for it,
the three model names are pinned by environment variables, and the session passes a model with each
role it starts. A deck of that run lists what really ran with `imprimatur models`; the per-role
models `collect` prints are the check that the mix applied. Prepare it by name: `--mix tiered`.

Two lines of the README's mixes cannot be pinned in this pipeline, so they are not measured:
the README splits slide work by slide kind (template, data, bespoke diagram), but one role,
`deck-designer`, builds them all; and "Haiku for the exports" has no role, because the session
runs the export scripts itself.

## Request and pack

`sample/request.md` and the ACME pack, both public: seven static slides for an operating
committee, every intake answer and both user decisions given in advance, so a run needs nobody.
It is the request the conformance runs already use, so there is a history to compare with.

A second request measures a motion deck: `sample/request-motion.md`, ten animated slides for an
investment committee, the same way (every answer and both decisions given in advance), with its
sixteen facts in `request-motion.facts.json`. `prepare --request motion` puts it where the prompt
points, swaps in its facts, and the kit then checks the ten slides it asks for; give such a run
more time, `--timeout 240`, since the motion steps add the director, the harness and the cuts:

```bash
python3 imprimatur/conformance/compare.py prepare --root ~/imprimatur-scratch/motion-run --mix all-opus --runs 1 --request motion --timeout 240
```

## How many runs

Three of each, fifteen in all, in rounds (each round runs every mix once), so a comparison
stopped early is still balanced.

What three runs can show: a gap that holds every time. 3 clean of 3 against 0 of 3 happens by
chance about one time in twenty. 3 of 3 against 2 of 3 shows nothing. For a measured number
(minutes, findings), read two mixes as different only when their ranges do not overlap. If the
two mixes the README is about (default, cheapest) come out close, add two more runs of those
two before saying anything:

```bash
python3 imprimatur/conformance/compare.py prepare --root ~/imprimatur-scratch/model-comparison-2 --mix default cheapest --runs 2
```

## What is scored

| Number | Where it comes from | What it shows | What it does not show |
|---|---|---|---|
| Clean runs | all items of `run_conformance.py --deck`, and no message from you | the mix finishes the pipeline unaided | that the deck is good |
| Gate items | the same, per run | how far a run that failed got | |
| QA failures left | `qa.py` on the final deck, run again by the collector | brand and layout rules broken at the end; 0 on any finished deck, since the door refuses otherwise | how hard it was to get to 0 |
| Facts kept | fourteen facts of the request, matched on the slides' text | the mix dropped something it was told to say | whether the fact is said well |
| Figures not in the request | every figure on the slides that the request does not hold | invented numbers | a correct derived figure is listed too: read the list |
| Judge findings | one fixed model (Opus 5.5) reads each deck's renders blind, three times: major findings plus figure mismatches against one fixed outline | the same reader for every deck, so mixes compare | it is a model's taste, and it is one of the models compared |
| Owner score | you, 1–5, on a sheet that hides the mix | whether you would send the deck | anything but your taste, from one rater |
| Revision rounds | the blind rounds in the deck folder | rework the run's own critic asked for | a weak critic asks for none |
| Own blind findings | round 1 of the run's own blind critic | what the mix caught in itself | **not comparable across mixes**: the critic's model changes with the mix |
| Refused stops | the log: a designer not allowed to finish with failing slides | how often a model was out of its depth | |
| Hook denials | the log: tool calls a hook refused | how often it went off the rails | |
| Interventions | messages in the session after the prompt | should be 0 | |
| Minutes | first to last entry of the logs | wall time, machine and provider load included | model speed alone |
| Tokens, cost | every request in the logs, priced per request at list prices | the relative cost of the mixes | your bill: a subscription or a gateway counts differently |

Not scored on the conformance request: motion (it is static, so there is no harness finding and
neither motion role runs; the motion request scores the harness), source reading (the request has no sources, so `source-extract` does not run), and
the review round with real comments (the request accepts the deck as it is).

## What it costs

Planning figures, not measurements (`compare.py estimate` prints them):

| Mix | Tokens per run | Cost per run, list | Minutes per run | Three runs |
|---|---|---|---|---|
| all-haiku | ~12 M | $0.30 (up to $1.50 if its prompts pass 100 K) | 15–40 | $1 |
| all-sonnet | ~12 M | $4.70 | 15–30 | $14 |
| all-opus | ~12 M | $9.40 | 20–40 | $28 |
| default | ~12 M | $4.70 | 15–30 | $14 |
| cheapest | ~12 M | $2.80 | 15–40 | $8 |

All fifteen: about 180 M tokens, about $65 at list prices, four to nine hours one after
another. Add a few dollars for the preflight probes and about $10 for the judge. Most tokens
are context read back from the prompt cache. On a subscription this is a large share of a
week's allowance: spread the rounds over days if need be; finished runs are skipped.

## How to run

Everything lives in one folder outside the repository, by default
`~/imprimatur-scratch/model-comparison`.

**1. Prepare** (once; costs nothing). It copies the engine and the pack, so all runs use the
same code even if the checkout changes:

```bash
python3 imprimatur/conformance/compare.py prepare
```

Each run gets `runs/<mix>-<n>/`: `plugin/` (its own copy, each role's model written into
`agents/<role>.md`), `packs/acme/`, an empty `deck/`, `prompt.txt` (CHECKLIST.md's prompt,
filled), `settings.json` and `command.txt` (the exact command and environment).

**2. One run first**, to see the preflight pass and the numbers appear (about $5):

```bash
~/imprimatur-scratch/model-comparison/launch.sh --only all-sonnet-1
```

**3. The rest:**

```bash
~/imprimatur-scratch/model-comparison/launch.sh
```

It shows the estimate, asks once, checks the engine (`run_conformance.py`, 2 minutes), then
for each run: preflight, start, record. The agent runs unattended with Bash, Read, Write and
Edit allowed (`--permission-mode acceptEdits` plus the list in `command.txt`).

**4. Judge, look, collect:**

```bash
python3 ~/imprimatur-scratch/model-comparison/engine/imprimatur/conformance/compare.py judge
```

```bash
python3 ~/imprimatur-scratch/model-comparison/engine/imprimatur/conformance/compare.py sheet
```

Open `sheet.html`, score each deck 1–5 in `ratings.json`, then, from the repository:

```bash
python3 imprimatur/conformance/compare.py collect --root ~/imprimatur-scratch/model-comparison
```

It prints the tables and writes them to `results/results.md` in the run folder. If they back a
change to the README's "Which model for which job" table, propose it in a merge request with
those tables in the description.

**A deck's own token line.** For one finished deck, outside a comparison, `collect --deck` with the
session that built it prints the same numbers, and `--record` writes the tokens, list-price dollars,
each role's share, the wall minutes and the session id into the deck's `deck-state.json` as
`tokens`, the line `scripts/deck_scorecard.py` shows:

```bash
python3 imprimatur/conformance/compare.py collect --deck <DECK> --session <SESSION-ID> [<SESSION-ID> …] --record
```

### Preflight

The five checks of `CHECKLIST.md` §1, run before every run inside
`launch.sh` (or alone: `compare.py preflight <run>`):

| CHECKLIST.md | What the script does |
|---|---|
| Every model, not only the main one | each role's model is read back from the plugin copy; then a live probe starts one subagent per model and reads from the log which model answered, that the plugin loaded is this run's copy, and that no instruction file from outside the run reached the session |
| Pictures reach the critic | a live probe shows each critic model a picture of a made-up word and asks for it |
| The provider's quota | prints the planned tokens. No command reports what is left: **check your usage page yourself** |
| This run's own folders | the deck folder is empty, the pack and plugin copies are untouched, the prompt names them and no other run's |
| It started | warns if there is no `deck-state.json` after five minutes |

### When a run goes wrong

A run **does not count** when a role ran another model than planned, when a user's own
instruction files reached it, when it read or wrote another run's folder, when its first
message was not its prompt, when the provider's limit stopped it, or when you interrupted it.
The table says why. Prepare it again with `compare.py redo <run>` and launch.

A run that stops by itself at a failed check, or hits the 150-minute cap, **does count**: that
is a result about the mix.

## How to read the table

Decide in this order, and write down the numbers beside each claim:

1. **Clean runs.** A mix with 3/3 clears the gates. The README may say "clears the gates" only
   about such a mix.
2. **Facts kept and invented figures.** A deck that drops a must-have or invents a number is
   wrong however it looks. One such run in three is worth a sentence in the README.
3. **Judge findings and owner score**, between the mixes that pass 1 and 2. Different only if
   the ranges do not overlap. If the judge and you disagree, you win.
4. **Cost and minutes**, between mixes that 3 cannot separate: the cheaper one is the better
   recommendation.

For the README's two sentences: "cheapest mix that still clears the gates" stands if
`cheapest` is 3/3 (and `all-haiku` is not, or `all-haiku` takes the sentence). The "sensible
default" stands unless another mix beats it at 3 without costing more, or matches it at 3 for
clearly less.

## What this cannot tell

- **Other work.** One short, static, text-led deck with a given outline. Nothing about long
  decks, bespoke diagrams, data-heavy slides, motion, reading source documents, or a person
  asking for changes.
- **Which role is worth the better model.** Mixes change several roles together. `default`
  against `cheapest` changes the narrative and the designer at once.
- **Small differences.** Three runs separate only large, repeatable ones.
- **Other providers or agents.** One agent, one model family.
- **Next month.** Models, prices and this engine change. A result carries the engine commit
  (`plan.json`) and the date.
- **Good design.** The checks catch what a rule can name. Your score is the only measure of
  whether a deck is good, and it is one person's.
