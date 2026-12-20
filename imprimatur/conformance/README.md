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
| `reference/` | the finished copy of that deck: seven ACME slides made by `new_slide.py`, before the art-direction step existed: the engine part's own walk stops at 4art and says so (`--deck` on an agent's deck stays strict) |
| `reference-qa.json` | `qa.py --deck-dir --json` on the reference, normalised; a run must reproduce it |
| `build_reference.py` | rebuilds both (after an ACME template changes); `--check` says whether they are current |
| `run_conformance.py` | the engine part; `--deck D` verifies an agent's deck; `--record` writes the run's row into the deck folder and prints the support-table line to propose |
| `test_record.py` | what a run's row may say: never "supported" over an intervention; nothing is written into the repo |
| `MODEL-COMPARISON.md` | the same kit as a ruler for model mixes: the method and how to run it; results go to the README's model table by merge request |
| `compare.py`, `model-comparison.json` | its tool and its settings (the mixes, prices, the agent's command); `test_compare.py` tests it with no model |
| `CHECKLIST.md` | how to run an agent through it |
| `MODEL-COMPARISON.md` | the same kit as a ruler for model mixes: method, how to run, the results table |
| `compare.py`, `model-comparison.json` | its tool and its settings (the mixes, prices, the agent's command); `test_compare.py` tests it with no model |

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

## Reporting a run

The repository keeps no record of runs. The support table lives in the project README ("Which agents run it"). To add or change a row, run the agent through `CHECKLIST.md`, then `run_conformance.py --deck <DECK> --record …`: it writes the run's row into the deck folder (`conformance-run.json`) and prints the table line. Propose that line in a merge request, with the kit's output in its description and what the script cannot see: wall time, tokens or cost if the agent reports them, and anything the agent did outside the pipeline. A run counts when it went through every step with no human help, either to an export that verifies or to a stop the pipeline asks for (the revision round cap with a finding only the user can waive).
