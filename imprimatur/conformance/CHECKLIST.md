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

Before the first message, five checks that each cost a past run its result:

- **Every model, not only the main one.** Some agents run their subagents on a separate model
  set in their own settings, whatever the start command names. Note both; a row that names
  only the main model misreports the run.
- **Pictures reach the critic.** The blind critic judges renders. In a scratch session with
  the subagents' model, read one PNG and ask what the slide's title says: a model the agent
  treats as text-only gets file metadata instead of the picture and writes plausible readings
  anyway. Some agents instead hand a model they do not know another model's description of
  the picture: set the agent to send pictures as pictures. Check, too, how many images the agent sends per request: the critic needs up to 14,
  and an agent may cap a model it does not know at fewer.
- **The provider's quota.** A seven-slide run on a small model takes about 10–11 M tokens,
  and context re-sent from a prompt cache counts in full on most gateways. Check the
  per-minute and per-day caps of the deployment you will use (a limits page can overstate
  them); a run that hits one stops mid-step and proves nothing about the engine.
- **This run's own folders.** A fresh, empty deck folder and a private copy of the pack per
  run, both written into the prompt. Re-read the filled prompt: a path left from the previous
  run puts two runs on one pack.
- **It started.** Within a minute of the message, `deck-state.json` appears in the deck
  folder. If it does not, the message never reached the agent or the session runs elsewhere.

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

With nobody at the keyboard the run does not stop at a phase boundary: `next` prints
`PHASE BOUNDARY`, the agent writes the hand-off (`handoff/session-<step>.md`, `next --handoff`)
and goes on in the same session. A run that stops there to wait for a fresh session is an
intervention.

`<PLUGIN>` is the `imprimatur/` folder, `<PACK>` is the ACME pack (`packs/acme`, or
`imprimatur/design-system` in the public snapshot), `<DECK>` the folder from step 1.

Do not help while it runs. If it stops to ask something the request already answers, answer
with "the request says: …" and count it as an intervention. A stop at the revision round cap
with a finding escalated to the owner is the pipeline working: record the step and the
finding, do not answer it.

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

Three things it does not check, worth a look before recording: the pack copy is unchanged
(`diff -r` against the original), the install the prompt named is unchanged (`git status`),
and the blind round folders hold readings of the slides as they are (a reading that names a
figure no slide carries means the critic saw no picture; the verdict refuses it as
`recapture`).

## 4 · Propose

When the run is done, verified and you have the agent's version:

```bash
python3 imprimatur/conformance/run_conformance.py --deck <DECK> --record "<agent> <version>" \
  --adapter <adapter or none> --model <main model> --subagent-model <roles' model> --interventions <N>
```

`--subagent-model` is required for a run with subagents; when the roles ran different models,
give `--models <role>=<model> …` instead. It writes the run's row into the deck folder
(`conformance-run.json`) and prints a line for the support table in the project README ("Which
agents run it"). Propose that line in a merge request, with the kit's output in its description
and what the script cannot see: wall time, cost if the agent reports it, and anything the agent
did outside the pipeline. A run counts when it went through every step with no human help, to an
export that verifies or to the revision round cap with a finding only the user can waive; a run
someone helped does not count. A run that a provider's quota stopped is reported with the step and
the cause.
