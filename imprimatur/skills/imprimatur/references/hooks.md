# Early checks (hooks) and the gates behind them

Two layers keep a deck honest. **The gates** live in the engine (`scripts/gates.py`,
`imprimatur check <gate>`) and hold in every agent: the exporters run the export door
themselves, and `imprimatur next` will not move past a step whose check failed. **The hooks**
are early warnings an agent adapter wires to its own events: they catch a mistake at the
moment it is made instead of at the next gate. An agent without hooks loses the early warning,
never the gate.

The bindings are listed once, in neutral events, in `{PLUGIN}/pipeline.json → hooks`; each
adapter maps them onto its agent (`{PLUGIN}/adapters/<agent>/`, which also documents the
agent's own event names, output shapes and how to prove the hooks fire). An agent whose
hooks describe a tool call in its own shape hands the call to `{PLUGIN}/hooks/dispatch.py`, which
runs the same bindings with the same scripts; its adapter's `dispatch` block lists the events
that agent can report, so the table below holds wherever the event exists. Every hook acts only
on deck work: a folder with `deck-state.json` in it or up to two folders above. Outside a deck
it never fires.

| Check | When | What it does | Without hooks |
|---|---|---|---|
| `slide_write_check.py` | after a file write or edit, on `NN-slug.html` | `validate.py` only (~0.2 s, no browser) on the slide just written: `STATIC PASS <file>` or `STATIC FAIL <file>: <lines>` beside the result. Catches the cheap-to-fix-now class — off-palette hex, banned class, missing `data-template`, weight/size floors, a head that differs from its template's — before it is copied into the next slide | `imprimatur check slide --files NN-slug.html` after each slide (the designer's brief says so) |
| `designer_stop_gate.py` | when a `deck-designer` role stops | runs `qa.py --files … --json` on that designer's own slides (`own_slides.py`: the slides its prompt names that changed since it started, plus what its own calls wrote, a `sed`, heredoc or Python edit included; never a parallel designer's) and refuses its report while any fails (with the model mix or an own pick, a designer below the top tier is let go after three refusals and its failing slides move up a tier). If `qa.py` cannot run (a timeout, a crash) it tries once more; if that fails too the designer may stop and the slides are marked **not checked** in `.imprimatur-record.json`: `imprimatur next` says BLOCKED with the command to run, the deck, assembly, review and export gates refuse, and a passing `qa.py` run that covers the slide clears the mark | `imprimatur check chunk --slides A-B` before the report |
| `save_report.py` | when a `brand-audit`, `design-crit` or `blind-crit` role stops | writes its report into the deck folder word for word (`<deck>/audits/`, `<deck>/blind/r<N>/report.md`); a re-check by the same instance is appended; never blocks | the orchestrator saves each report verbatim |
| `record_model.py` | when any role stops | records the model it ran on in `.imprimatur-record.json`, with the tier it was due with the model mix or an own pick (`model-mix.md`); `imprimatur next` and `imprimatur models` name a mismatch; never blocks | nothing records it: check the agent's own log |
| `orchestrator_guard.py` | before a file read or write | keeps the lanes: the orchestrating session writes no slide and no `narrative-outline.md` and opens no render in a deck folder (text-only edits on ≤ 3 slides stay allowed); the blind critic opens images and `findings.md` only and writes nothing but its own report (`<deck>/blind/r<N>/report.md`) | the lanes are in the briefs; `check audits` fails when a read-only audit changed a slide; the blind pass run in the same session is labelled not isolated |
| `agent_header.py` | when an imprimatur role starts | adds `PLUGIN=… · PACK=… · DECK=… · DS_NAME=…` to the role's context | `imprimatur next` prints the header line with every step; open every role's prompt with it |
| `block_large_template_read.py` | before a file read | refuses a whole-file read of a pack template over 100 KB (the two world-map templates are 827 KB) and names the `new_slide.py` command instead; a ranged read is allowed | the designer brief: never read a template |
| `block_batch_slide_write.py` | before a shell command | refuses a shell command that writes slide HTML (redirection, heredoc, `cp` onto a slide path, `sed -i`, a loop writing `.html`) or loops over `new_slide.py`. Engine scripts are allowlisted; a report saved with a heredoc (`audits/`, `blind/r<N>/`, `motion/`) is not read as slide writes because its text names slides | `check chunk` fails a slide whose content has no `log_slide.py` record after it was written |
| `deck_consistency.py` | after a write or edit of `deck-metadata.json` | flags `slide_count` drift against the `NN-*.html` files on disk (the add/remove-a-slide checklist in `phase-7-8-assembly-preview.md`) | `imprimatur check assembly` |
| `export_gate.py` | before a shell command that runs an exporter | the export door (`gates.export_gate()`): an open annotation, no review round, an unclean fact record, a stale offline stylesheet, staged review edits not applied, a slide not `approved`, no current whole-deck QA (or motion-harness) pass, too many waivers, an unwaived copy FAIL. The hook fails open when the engine cannot run | every exporter runs the same door at entry and fails closed: nothing to add |
| `export_notify.py` | after a shell command that ran an exporter | a desktop notification when an export finishes, and the deck's waived findings (`waivers.json`) handed back so the hand-off names them | read `waivers.json` at hand-off |

`export_gate.py` and the exporters also read the deck's `fact-record.json` when one exists
(`scripts/fact_record.py`, written at the start of a refine round): export is refused while the
last `--check` failed or never ran, or when slide text changed after a clean check.

## What the designer actually sees

The static verdict is the only per-slide feedback: from the hook where the agent runs one,
else from `imprimatur check slide`. Browser checks (overflow + collision on every slide, paint
on chart/pipeline/bespoke slides, logo geometry, gradient contrast, contrast hard-FAILs in the
orchestrator's whole-deck run) happen once per chunk via `qa.py --deck-dir D --files … --json`,
and the chunk check re-runs them (from cache when nothing changed) before the report is
accepted.

## deck-motion and the hooks

`choreograph.py` rewrites every slide's `<head>` in one pass, which is exactly the shape
`block_batch_slide_write.py` exists to block — it is allowlisted (`ENGINE_SCRIPTS`) because
it appends an insert-only block to already-designed, already-audited slides: housekeeping,
no design judgment (the same argument that sanctions `_archive/` moves). The per-write
static check tolerates the block (insert-only head diff, nth-child selectors that no palette
or class regex can match); `qa.py` gains the motion row (`check_motion.py`) only for slides
that carry the block. A deck that declined motion at §1 never meets any of this.

## Maintenance

A binding changes in `pipeline.json → hooks` only; `python3 scripts/build_adapters.py`
rewrites each adapter's generated hook config, and `build_adapters.py --check` (in
`validate_all.sh`) fails while one is out of date. Hook tests live in `hooks/test_*.py` and run
from `scripts/validate_all.sh`.
