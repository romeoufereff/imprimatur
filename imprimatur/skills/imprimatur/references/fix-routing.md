# Fix routing — who edits, who re-checks

The one routing rule for a review comment or staged edit (§9, `deck-review`) and for an
accepted audit finding (§6). `SKILL.md` §6 and §9, `phase-5-6-audit-revision.md`,
`phase-9-review.md` and `deck-review/SKILL.md` point here; where any of them reads
differently, this table wins.

**Main session** = the session the user talks to: the orchestrator, or any session running
`deck-review` on a deck folder. The hooks key on main session versus subagent, not on which
skill is loaded, so a later session that only "applies my annotations" is in the same lane.

## Imprimatur deck (a folder with `deck-state.json`)

### Script first

Before any designer is started, the round's **mechanical** fixes go through one script call:
a finding that already names the exact replacement on a named line, with no markup added or
removed (a contrast FAIL's token swap, a raw hex to its pack token, a banned default class to
the pack's, `shrink-0` on a squashed SVG, a word the copy lint names verbatim).

```bash
python3 {PLUGIN}/scripts/apply_fix.py --deck-dir {DECK} --fix 03 67 "text-ds-muted-soft" "text-ds-muted" [--fix …]
```

It applies every fix, re-checks the touched slides the way a designer would (the static rules,
the copy lint, `qa.py --files <touched>`), logs them `revised`, and prints one line per fix. If a
fix cannot be placed or a re-check fails, every file is put back byte for byte and those
findings join the designer's list. Text overflow is never mechanical (density is a content
problem: never smaller type), nor is anything that needs a look. Measured in four runs
(2026-12): revisions and variants were 26–36 % of designer cost, and fixes of this kind each
re-paid a designer's boot.

| Kind of ask | Examples | Who edits | Re-check | Auditor involved |
|---|---|---|---|---|
| **Mechanical**, any number, any round | the finding names the exact replacement on its line: a token or class swap, a word the copy lint names | `apply_fix.py`, one call for the round, before any spawn | the script's own (static, copy lint, `qa.py --files <touched>`); a FAIL reverts it and the fix goes to the designer | no |
| **Text only**, at most 3 in a §9 review round | reword, fix a number or name, typo, tighten copy | main session, a file edit (never a rewrite) | the `STATIC` verdict on each edit (the hook, or `imprimatur check slide`), then `qa.py --deck-dir D --files <touched> --json` | no |
| **Text only**, 4 or more in a §9 round, or any in a §6 audit round | as above | `deck-designer`, in the round's one batch | the designer's `qa.py --files <touched> --json` (stop-gated); you read its report | no |
| **Targeted** | resize within the type ramp, recolour to a token, move, remove, swap an icon; promoting a staged Edit-mode change (`kind: "edit"`) | `deck-designer`, in the round's one batch | `qa.py --deck-dir D --files <touched> --json` | only for a judgment finding whose fix changed layout: one message to the auditor that raised it, with `slide_body.py` output for that slide |
| **Structural** | another layout or template, split a slide, add a chart or bespoke visual (through svg-reconstruct), reorder | `deck-designer`, in the round's one batch; a template swap re-locks the plan row and re-runs `plan_check.py` | `qa.py --files <touched> --json`; `plan_check.py` for the deck-level tally | brand-audit's and design-crit's judgment rows, by message, on the slides whose layout changed |
| **Off-brand or against the brief** | "body text at 10px", "red for emphasis everywhere" | nobody: `declined` with a one-line reason, surfaced to the user | none | no |

- **One designer per round.** After the script, every ask that is not the main session's goes
  to **one fresh `deck-designer`** carrying the round's whole numbered list, whatever chunks
  the slides came from (`phase-4-design.md` § Revision routing). Not a message to a chunk
  designer still alive: it re-reads its whole design context (128–220 K measured) on every turn
  of the revision, where a fresh one boots near 30 K and reads only the lines it fixes.
  In the fast flow a round's list goes to one fresh `slide-builder` per slide, all at once
  (`fast-flow.md` § After it).
- **Variants only on the owner's word.** A second version of a slide ("variant B") is built
  only when the owner asks for one, never offered as a way to settle a finding: pick the fix,
  or put the choice to the owner in words first.
- **Nobody runs `validate.py` by hand.** `slide_write_check.py` returns the static verdict
  after every write or edit of a slide, the main session's included.
- **Auditors are never re-spawned for a re-check.** The exception is blind-crit after an
  audit round (§6): a fresh instance on new renders of the touched slides
  (`phase-5-6-audit-revision.md` § The blind pass). A §9 round does not re-run blind-crit.
- **The main session never looks at pixels.** `orchestrator_guard.py` denies it every
  write of a slide file and every read of an image in a deck folder. The measurements
  of `deck-review` § Proof standard are the editor's job, which for anything but a text
  fix is the designer; the user sees the result in the regenerated review page.
- **Motion decks.** A body change makes that slide's motion spec STALE: re-run
  `choreograph.py --deck-dir D --files <touched>` before the `qa.py` re-check.
- **Step-by-step mode** (the user asks to go one comment at a time) keeps this routing with
  one ask per round trip: a mechanical fix is the script's, a text fix is yours; anything else
  is one message to the round's designer (started fresh for the first such ask) carrying that
  single fix.
- **Caps.** Two revision rounds per deck stage, two cycles per slide; a third, or the same
  finding failing twice, escalates (`escalation-and-errors.md`).

Why the lane exists: a main session that did a review round by hand spent 51 slide Edits,
32 render reads and four designer spawns on one slide, and ended at 614 K context
(`phase-9-review.md`); the 2026-09-07 audit found main sessions at 3–20× the cost of all
their subagents combined (`orchestrator_guard.py`). The two hooks named above are that
lesson in code.

## Foreign deck (one HTML file, no `deck-state.json`)

No orchestrator, no plan, no `deck-designer` and no review harness exist here
(`deck-review/references/foreign-deck.md`), and `orchestrator_guard.py` does not fire
outside a deck folder.

| Kind of ask | Who edits | Re-check | Auditor involved |
|---|---|---|---|
| Any finding or owner ruling, text or layout | the session running `deck-review`, in the restyle and the per-slide stylesheet (`foreign-deck.md` step 5); no three-fix limit | `qa_deck.py` to zero findings or each accepted in `known.txt`, then `fact_record.py --deck … --check` | one re-critique round: fresh `design-crit` instances with `FOREIGN DECK` on fresh renders of the rebuilt slides (step 6) |
| Against the owner's rulings | nobody: back to the owner as a ruling | none | no |
