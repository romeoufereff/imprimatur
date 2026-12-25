# State Tracking

How the orchestrator tracks progress across the 10-phase workflow — and how a fresh
session resumes a half-built deck.

**Design principle:** track only what a session actually reads and writes. State is two
artifacts: the **in-chat slide tracker** (working memory) and **`deck-state.json`**
(persistence between sessions, and the slide list every script reads).

---

## 1 · The slide tracker (in-chat, re-printed on every status change)

```
Deck: SAP BW Modernization (10 slides, Executive Pitch)
Dials: density=sparse, variance=high   ·   Brief: deck-brief.md
Last updated: [timestamp]

| # | Title | Template | Visual | Written | QA | Brand | Crit | Status | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Cover | 01-cover | none | ✓ | PASS | PASS | PASS | ✓ approved | — |
| 3 | Problem | 03-two-column | none | ✓ | PASS | FAIL | — | ⚠️ revising | contrast on callout label |
| 6 | Proof | 42-data-chart | chart | ✗ | — | — | — | ⏳ pending | chunk 2 running |
```

### Slide status values (tracker ↔ `deck-state.json`)

| Tracker | JSON `status` | Meaning |
|---|---|---|
| `⏳ pending` | `pending` | Planned at 4a (template + visual locked), file not yet written |
| `🔄 written` | `written` | Designer created it (`log_slide.py`), chunk QA passed, awaiting audits |
| `⚠️ revising` | `revised` | A revision was applied; re-check pending or done |
| `✓ approved` | `approved` | Both audits clear; frozen unless a §9 comment touches it |

### Phase status values

`pending` · `in_progress` · `paused` (awaiting user: skeleton approval, review round,
acceptance) · `completed`.

---

## 2 · deck-state.json

Written into the deck folder **at every phase boundary** by the orchestrator, and
**per slide by the designer chunks** during phase 4 (`log_slide.py` upserts `slides[n]`
under a file lock, so parallel chunk agents never clobber each other). It is the resume
point for an interrupted session and the **slide list of record**: `qa.py --deck-dir`,
`build_review.py`, `assemble_deck.py`, `batch_convert.py` and `html2pptx.py` all take
their slide list from here when present (fallback: the `NN-*.html` glob), which is why
orphan files must be archived rather than left beside the deck (`phase-4-design.md` § 4b).

```json
{
  "deck": "SAP BW Modernization",
  "deck_path": "/…/Work/PharmaCore/Slides/SAP BW Modernization/",
  "phase": 6,
  "phase_name": "Revision Loops",
  "phase_status": "in_progress",
  "dials": { "density": "sparse", "variance": "high" },
  "updated_at": "2026-09-02T14:30:00Z",
  "slides": [
    { "n": 1, "file": "01-cover.html",   "title": "Cover",   "status": "approved",
      "template": "01-cover",            "visual": "none",  "updated_at": "2026-09-02T13:02:11Z" },
    { "n": 3, "file": "03-problem.html", "title": "Problem", "status": "revised",
      "template": "03-two-column-asymmetric", "visual": "none", "updated_at": "2026-09-02T14:21:40Z",
      "notes": "brand-audit contrast fail on callout label — fixed, script re-check pending" },
    { "n": 6, "file": "06-proof.html",   "title": "Proof",   "status": "pending",
      "template": "42-data-chart",       "visual": "chart", "updated_at": "2026-09-02T12:40:00Z" }
  ],
  "open_annotations": 0,
  "review": { "offered": false, "fast_track": false },
  "motion": { "enabled": true, "transition": "crossfade", "steps": false },
  "next_action": "script re-check slide 3; chunk 2 (slides 6-10) still running"
}
```

### Per-slide fields

| Field | Who writes it | Notes |
|---|---|---|
| `n` | orchestrator (4a) | integer, 1-based |
| `file` | orchestrator (4a) | `NN-slug.html`; the filename on disk |
| `title` | orchestrator (4a) | short human title from the skeleton |
| `status` | orchestrator (4a → `pending`; audits → `approved`), `log_slide.py` (`written`, `revised`) | `pending` \| `written` \| `revised` \| `approved` |
| `template` | orchestrator (4a), `log_slide.py` (confirms/overrides on escalation) | pack stem; host template for bespoke/chart |
| `visual` | orchestrator (4a), `log_slide.py` | `none` \| `chart` \| `pipeline` \| `bespoke` — `qa.py` uses it to scope the paint check and PNG render |
| `updated_at` | whoever last wrote the entry | ISO8601 |
| `notes` | orchestrator | optional, one line; the error log for that slide |

### Deck-level fields

- `design_system` — absolute path of the pack this deck is built on (the folder holding
  `design-system.json`). **Written at 4a, read by everything.** `ds_config.py` resolves the
  pack as explicit → this field → `$DECK_DESIGN_SYSTEM` → the shipped default (`{PLUGIN}/design-system`), so hooks
  (per-write verdict, designer stop gate, template-read guard, boot header) and scripts
  judge a deck against its own brand even when the environment names another pack. A
  deck without the field falls back to the environment — fine for a single-brand machine,
  wrong the moment a second pack exists.
- `breathers` — optional, written at 4a only on a pack that declares no
  `templateRoles.breather`: the template stems this deck counts as breathers.
  `plan_check.py` and `imprimatur check plan` read it; a pack's own list wins over it.
- `cobrand` — optional, written at 4a for a client deck that carries a co-brand lockup:
  `{"logo": "assets/<client>.png", "position": "left"}` (+ optional `"name"`, `"sizes"`).
  The logo path is relative to the deck folder. `new_slide.py` applies the lockup on every
  copy, `cobrand.py --deck-dir D` retrofits slides that predate it, and `qa.py` FAILs a
  slide whose lockup is missing or broken (`cobrand` / `cobrand_deck` in its JSON).
  `scripts/cobrand.py` documents the markup.
- `phase` / `phase_name` / `phase_status` — 1–10 per the orchestrator workflow.
- `open_annotations` — count of `status: "open"` in `annotations.json` (0 before any
  review round). A human-readable mirror, not the gate's input: `export_gate.py` reads
  `annotations.json` directly. Keep it accurate anyway — it is what a resumed session reads first.
- `review.offered` — `true` the moment the §9 harness is generated and handed over.
  `review.fast_track` — `true` when the §1 fast-track legitimately skips the harness
  (internal + variance `low` + ≤ 7 slides). One of the two must be `true` before export;
  `export_gate.py` blocks a deck with no `annotations.json` and neither flag.
- `motion` — the §1 intake decision, written once: `{"enabled": false}` (default when the
  question was never asked) or `{"enabled": true, "transition": "crossfade|push|zoom-through",
  "steps": true|false}`. The transition may carry the motion thesis's one deck-wide direction
  as a suffix (`push:down`, `push-depth:up`, `whip-pan:left`; `left|right|up|down`), set after
  §3 from the motion thesis (`{DECK}/motion-thesis.md`). `assemble_deck.py` picks the viewer from it and `choreograph.py`
  exits immediately when it is off; the brief's `Motion:` line is the fallback when the field
  is missing. Per-slide overrides (`motion.enabled`, `motion.emphasis_sel`, `motion.steps` — `false` never steps the slide, `true` puts it first in line for the deck's step budget)
  may sit inside a `slides[]` entry; scripts other than choreograph.py ignore them.
- `runner` — how roles run on this agent, recorded once at intake
  (`bin/imprimatur next --set-runner …`): `subagents` (each role a fresh agent) or `sequential`
  (one session, roles in turn; each role step ends with `handoff/<step>-<role>.md`, ≤ 2 KB, and
  is not done until it exists — design chunks are `handoff/4b-deck-designer-<a>-<b>.md`).
- `models` — which models build the deck (`imprimatur next --set-models …`): `mix` (recommended),
  `custom` (the user's own pick, with `model_groups`: `{"motion": "middle", …}`, tier names only; a
  group not listed is as recommended), or absent / `strongest` for the strongest model everywhere.
  Never edit either by hand. The tiers per slide, their moves and the model
  each role ran on are in `.imprimatur-record.json`; read them with `imprimatur models`
  (`model-mix.md`).
- `flow` — `fast` when one builder and one critic per slide build the deck from one contract
  (`imprimatur next --set-flow fast`, `fast-flow.md`); `daily` when one command builds it by
  single model calls (`--set-flow daily`, `daily-flow.md`); absent / `standard` otherwise. Fixed once the slides are planned.
  `contract.released` is written by `imprimatur fast release`, never by hand.
- `skeleton.approved` / `review.accepted` — the user's two decisions, recorded on their word
  (`bin/imprimatur next --record skeleton-approved | accepted`). `next` does not pass §2 or §9
  without them.
- `gates` — written by the engine, never by hand: `{"deck": {...}, "motion": {...}, "audits": {...}, …}`,
  one entry per `bin/imprimatur check <gate>` (`scripts/gates.py`), each `{"pass", "at", "files"}`.
  The engine keeps the record itself in `.imprimatur-record.json` beside this file and mirrors it
  here: a whole-file rewrite of `deck-state.json` cannot drop a recorded result, and the next
  check restores the mirror. The same file holds the pack's fingerprint, taken at the first
  passing plan check; while the pack differs every check and the door refuse, naming the files,
  until the pack is restored or the user records `--record pack-accepted`. It also holds
  `unchecked`: slides whose `qa.py` could not run when their designer stopped. While one is open
  `imprimatur next` says BLOCKED and the deck, assembly, review and export gates refuse; a
  passing `qa.py` run that covers the slide clears it.
  A whole-deck `qa.py --deck-dir` run writes `gates.deck` itself, a whole-deck `motion_harness.py`
  run writes `gates.motion`; `files` is a hash of the slides, `waivers.json` and the pack's
  manifest (motion: the viewer and motion runtime too) at that moment. The export door accepts
  a recorded pass only when that hash still matches the files on disk.
- `next_action` — one sentence; the single most useful field on resume.
- Companion files: `deck-brief.md` (intent), `design-decisions.md` (the plan and per-slide
  log, `templates/design-decisions-template.md`), `deck-metadata.json` (identity, written by
  `assemble_deck.py`). Do not duplicate their content here.

---

## 3 · Resuming a deck

When invoked on a folder that already contains `deck-state.json` + `deck-brief.md`, start with
`bin/imprimatur next --deck-dir <deck> --resume`: it prints the latest session hand-off
(`handoff/session-<step>.md`), the slide tracker, the due step, drift (slide files the state
does not know, rows whose file is missing) and the one SKILL.md section to open. Then:

1. Read both, plus `annotations.json` if present, and `log_slide.py --deck-dir D --summary`.
2. **Reconcile against reality** — list the `NN-*.html` files actually present and diff
   against `slides[]` (the one-liner in `phase-4-design.md` § 4d). Files win: a slide
   listed `pending` but present on disk means the state is stale; say so and correct it.
   A file not in `slides[]` is an orphan — archive it (§ 4b) rather than adopting it silently.
3. Re-print the tracker, state the recorded `next_action`, and confirm before continuing:
   *"Resuming at phase 6 — slide 3 mid-revision, chunk 2 not yet written. Continue?"*
4. Do **not** re-run intake or re-ask locked questions; `deck-brief.md` is the source of truth.
5. A chunk that was interrupted mid-way is re-spawned for its remaining `pending` slides
   only; already-`written` slides are not regenerated.
6. **Resume in a fresh session.** Everything above comes from files; the previous
   transcript contributes nothing except its full token cost on every turn that follows. A
   v2 built inside its v1 session started at 590 K context. If the user is continuing in an
   old session, say so once and suggest starting a new one on the same folder.

### Phase boundaries

`pipeline.json → boundaries` names three: before 5 (design done), before 7 (audits and
revisions done), before 10 (review accepted). At each, everything the next phase needs is on
disk, and the session's own context (measured: medians of 223–290 K tokens, peaks of 780 K,
re-read on every turn) is not. `next` prints `PHASE BOUNDARY` until
`handoff/session-<step>.md` exists; `next --handoff [--note …]` writes it:

| Line | From |
|---|---|
| done / next / detail | `next`, from the folder |
| slides, gates, open (drift, a BLOCKED check, the step's note, open comments) | `deck-state.json`, the engine's record, `annotations.json` |
| on disk | the reports a phase reads (`audits/*.md`, `blind/r*/report.md`, `handoff/*.md`) |
| notes | `--note`, one per line: what the user said that no file records (a preference, a decision not yet in `design-decisions.md` or `waivers.json`). Never a summary of the work: the files hold that |
| resume | the line the new session starts with |

It refuses a hand-off over 2.5 KB and sets `next_action` to "resume at step N". The new
session's first command is `next --resume`; it reads the SKILL.md section it names and that
step's detail reference, nothing else. How a session ends differs per agent (`next` prints the
agent's words when its adapter is installed); a run with nobody at the keyboard writes the
hand-off and goes on in the same session.

---

## 4 · Errors, retries, escalation

Failure handling lives with the workflow: revision limits, escalation triggers and per-skill
playbooks are in `escalation-and-errors.md`. When something fails, record it in the
tracker's `Notes` column and in `next_action`; that is the whole error log. If a failure
blocks a phase, set `phase_status: "paused"` and say what unblocks it.

## 5 · Update checklist

- [ ] Tracker re-printed after every status change
- [ ] `deck-state.json` written at every phase boundary and read back (verify side effects)
- [ ] During phase 4, chunk agents write their own slide entries via `log_slide.py` — confirm with `--summary` + the disk diff, never from a report alone
- [ ] `updated_at` refreshed on every write; ISO8601
- [ ] `open_annotations` synced after each review round
- [ ] `review.offered` set when the harness is handed over (or `review.fast_track` at §1)
- [ ] On resume: reconcile against files before trusting the state
