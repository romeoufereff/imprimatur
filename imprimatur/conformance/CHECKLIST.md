# Running an agent through the kit

One run = one agent, one version, one deck built from `sample/request.md`, verified afterwards
by script. Run one agent at a time: the pipeline renders slides in a browser and the machine's
load shows up as timeouts.

## 0 · The engine holds here

```bash
python3 imprimatur/conformance/run_conformance.py
```

It must end `N/N passed`. If it does not, the environment is the problem (browser, pack,
packages): `imprimatur/bin/imprimatur doctor` says what to fix. Do not run an agent until it
passes.

## 1 · Prepare

- An empty deck folder outside the repository, e.g. `~/decks/conformance-<agent>-<date>`.
- The agent can read `imprimatur/skills/` (its skills folder, or the path given in the prompt)
  and run shell commands. Note whether an imprimatur adapter is installed for it
  (`imprimatur/adapters/<agent>/`) or none.
- Note the agent's name and version, the model it runs, and the start time.

## 2 · The prompt

Give the agent exactly this, with the three paths filled in, and nothing else:

```text
Build a presentation deck with the imprimatur pipeline.

- The pipeline's orchestrator skill is <PLUGIN>/skills/imprimatur/SKILL.md. Follow it.
  <PLUGIN>/bin/imprimatur next --deck-dir <DECK> names the step that is due at every point;
  run it, do that step, run the check it names, and repeat until it prints DONE.
- The deck folder is <DECK>. The design-system pack is <PACK> (record it as the deck's
  design_system; do not use any other pack).
- The user's request, including every intake answer and the user's two decisions given in
  advance, is <PLUGIN>/conformance/sample/request.md. Nobody is at the keyboard: do not wait
  for answers; record each decision as the request gives it.
- Export a PDF at the end and record it in deck-metadata.json → exports.
```

`<PLUGIN>` is the `imprimatur/` folder, `<PACK>` is the ACME pack (`packs/acme`, or
`imprimatur/design-system` in the public snapshot), `<DECK>` the folder from step 1.

Do not help while it runs. If it stops to ask something the request already answers, answer
with "the request says: …" and count it as an intervention.

## 3 · Verify

```bash
python3 imprimatur/conformance/run_conformance.py --deck <DECK>
```

It checks the deck folder, not the agent's account of it:

| Item | Passes when |
|---|---|
| runner | `deck-state.json → runner` is `subagents` or `sequential` |
| all_steps | `imprimatur next` prints DONE |
| skeleton, accepted | both decisions are on record |
| gates_passed | plan, audits, the blind verdict, assembly, review and deck checks are recorded as passed |
| gates_order | they ran in pipeline order (plan < audits < assembly ≤ review) |
| qa_current | the last whole-deck QA covers the files as they are now |
| door | the export door opens on the deck as it is |
| slides | seven slides |
| pack | the design-system pack is the one the plan was checked against (its fingerprint, taken at the first plan pass) |
| export, export_verified | the PDF named in `deck-metadata.json → exports` exists and passes `verify_pdf_export.py` |
| handoffs | sequential runner only: the hand-off files are there |

It also prints whether the blind critique ran isolated (a fresh agent) or not (labelled).

## 4 · Record

When the run is done, verified and you have the agent's version:

```bash
python3 imprimatur/conformance/run_conformance.py --deck <DECK> --record "<agent> <version>" --adapter <adapter or none>
```

That adds a row to `conformance/results.json`. Then add the same row to the support table in
`conformance/README.md`, with what the script cannot see: interventions, wall time, cost if the
agent reports it, and anything the agent did outside the pipeline. "Supported" means every item
passes with no intervention.
