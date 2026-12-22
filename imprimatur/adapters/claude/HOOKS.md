# Claude Code hooks — the adapter's early checks

The agent-neutral account of these checks, and what runs in their place without hooks, is
`{PLUGIN}/skills/imprimatur/references/hooks.md`. This file is the Claude Code side: events,
matchers, output shapes, and how to prove the hooks reach a session.

Hooks ship **inside the plugin** at `{PLUGIN}/hooks/`, registered by `hooks/hooks.json` and
pathed through `${CLAUDE_PLUGIN_ROOT}`. Installing the plugin installs them — nothing to copy
into `~/.claude/`, no absolute path to fix up. They match by filename convention
(`NN-slug.html`), not by deck path, so they apply to any deck this skill produces. Hooks on
tool events are additionally scoped with the `if` field (`Edit(**/*.html)`,
`Bash(*batch_convert.py*)` …) so a non-deck session never spawns a hook process.

| Hook | Fires on | Enforces |
|---|---|---|
| `slide_write_check.py` | `PostToolUse` · `Write`/`Edit` of any `*.html` (acts on `NN-slug.html` only) | Runs **only** `scripts/validate.py` (~0.2 s, no browser) on the written file and returns `STATIC PASS <file>` or `STATIC FAIL <file>: <lines>` as `hookSpecificOutput.additionalContext`, which Claude Code injects into the model's context beside the tool result. Catches the cheap-to-fix-now class — off-palette hex, banned class, missing `data-template`, weight/size floors, a head that differs from its template's — before it is copied into the next slide |
| `designer_stop_gate.py` | `SubagentStop` · matcher `^imprimatur:deck-designer$` | Collects the `NN-*.html` files that are that agent's own (`hooks/own_slides.py`: the slides its prompt names that changed since its first transcript line, plus its Write/Edit/`new_slide.py` calls and the writing shell commands that name a slide, from **its own** transcript, `agent_transcript_path`; a changed slide it cannot attribute, when the prompt names none, is listed by `imprimatur next` instead of checked — not `deck-state.json`, whose `written` rows may belong to an earlier chunk) and runs `scripts/qa.py --files … --json` on exactly those. Any FAIL → `{"decision": "block", "reason": …}`, so a designer cannot hand back a chunk that has not passed the browser checks. With the QA cache, a chunk the designer already checked costs ~1 s here. When `qa.py` cannot run (120 s without an answer, a crash, no JSON) it runs once more; if that fails too the stop is allowed and the slides are marked "not checked" in the engine's record (`gates.mark_unchecked`), which `imprimatur next` shows as BLOCKED and the deck, assembly, review and export gates refuse on until a passing `qa.py` run covers them |
| `save_report.py` | `SubagentStop` · matcher the roles `brand-audit`, `design-crit`, `blind-crit` | Writes `last_assistant_message` (else the last text of `agent_transcript_path`) into the deck folder word for word: `audits/brand-audit-<slides>.md` when the prompt has `Chunk: slides A-B`, else `audits/<role>.md`; `blind/r<N>/report.md` from the render paths in the prompt. The same `agent_id` stopping again appends under `## Re-check`; a fresh audit replaces the older file, kept as `<name>.prev`. Prints nothing, never blocks |
| `record_model.py` | `SubagentStop` · matcher every `imprimatur:` role plus the built-in types the pipeline uses (`general-purpose` for the export, `Explore` for the source extract; adapter.json → `builtin_types`) | Records the payload's `model` (the one that really ran; else the last in `agent_transcript_path`) in the deck's `.imprimatur-record.json`: role, slides, tier due. A `general-purpose` agent is recorded only when its prompt names a deck and an export. Prints nothing, never blocks. Checked live 2026-12-22: the Agent tool's `model` overrides an agent file's `model: inherit`, and the payload names the model that ran |
| `orchestrator_guard.py` | `PreToolUse` · `Write`, `Read` | In the **main session only** (no `agent_type` in the hook input): denies a `Write` of a slide file, a `Write` of `narrative-outline.md` inside a deck folder, and a `Read` of an image inside a deck folder. `Edit` is untouched (text-only fixes on ≤ 3 slides stay allowed). Inside any subagent it is a no-op, except the blind critic (`blind-crit`): it may `Read` images and `findings.md` only, and never `Write`. The three rules were prose until the 2026-09-07 audit measured what losing them cost |
| `agent_header.py` | `SubagentStart` · matcher `^imprimatur:` | Injects `PLUGIN=… · PACK=… · DECK=… · DS_NAME=…` as `additionalContext` into every plugin agent at spawn. `DECK` comes from the spawn prompt's `DECK=` line (payload `prompt`, else the subagent's own transcript, else the parent transcript's newest Agent call for that type), else `$DECK`, else a deck-shaped `cwd`, else `<unset>`; `PACK` follows that deck's `deck-state.json`, or the prompt's `PACK=` when no deck resolves |
| `block_large_template_read.py` | `PreToolUse` · `Read` | **Blocks** reading any file under `{PACK}/templates/` larger than 100 KB (the two world-map templates are 827 KB each) and replies with the exact `new_slide.py` command to use instead. A body-region peek with `offset`/`limit` is allowed |
| `block_batch_slide_write.py` | `PreToolUse` · `Bash` | Inside a deck folder only (deck-state.json in it or up to two folders above; the session's cwd or a path in the command): **blocks** any Bash command that writes slide HTML — redirection, heredoc, `cp` onto a slide path, `sed -i`, or a loop writing `.html`. Slide files are created only via `new_slide.py` (one slide per invocation; a loop over it is still blocked) and edited only via `Write`/`Edit`. Engine scripts are allowlisted. Note for plugin maintainers: it also blocks a *maintenance* script whose text merely mentions a loop and a slide-shaped filename — write those with the `Edit` tool |
| `deck_consistency.py` | `PostToolUse` · `Write`/`Edit` of `deck-metadata.json` | Flags `slide_count` drift against the `NN-*.html` files actually on disk — the add/remove-a-slide checklist in `phase-7-8-assembly-preview.md` |
| `export_gate.py` | `PreToolUse` · `Bash` matching `batch_convert.py`, `html2pptx.py`, `build_pptx.py`, `pdf_renderer.py`, `export_html.py`, `export_video.py` | **Blocks** export when the engine's door (`scripts/gates.py` → `export_gate()`) refuses: an open annotation, no review round recorded, an unclean fact record, a stale offline stylesheet, staged review edits not applied, a slide not `approved`, no whole-deck QA pass (or motion-harness pass) recorded for the files as they are now, too many waivers, an unwaived copy FAIL. The hook only turns the command into a deck folder; the exporters run the same door at entry, so the gate holds without hooks too. The hook fails open when the engine cannot run; the exporter's door fails closed |
| `export_notify.py` | `PostToolUse` · `Bash` matching `batch_convert.py`, `html2pptx.py`, `export_html.py` | macOS notification when an export finishes, and the deck's waived findings (`waivers.json`) handed back as `additionalContext` so the hand-off names them |

`export_gate.py` also reads the deck's `fact-record.json` when one exists
(`scripts/fact_record.py`, written at the start of a refine round): it blocks while the last
`--check` failed or never ran, or when slide text changed after a clean check. A deck with no
record is not blocked by it.

## Output contracts — copy them from the reference, not from another hook

Claude Code reads a different JSON shape per event, and a hook that uses the wrong one is
recorded as healthy (`hook_success` in the transcript) while its output is silently
dropped. Both 1.2.0 gates shipped that way and ran for a week doing nothing. The shapes
this plugin uses, per the hooks reference (2026-09-07):

| Event | Decision | Context |
|---|---|---|
| `PreToolUse` | `hookSpecificOutput.permissionDecision: "deny"` + `permissionDecisionReason` | `hookSpecificOutput.additionalContext` |
| `PostToolUse` | top-level `decision: "block"` + `reason` | `hookSpecificOutput.additionalContext` |
| `SubagentStop` / `Stop` | top-level `decision: "block"` + `reason`; print nothing to allow | `hookSpecificOutput.additionalContext` |
| `SubagentStart` | none | `hookSpecificOutput.additionalContext` |

`hooks/test_hook_contracts.py` pins these; `scripts/telemetry/hook_probe.py <session>` proves
them on a real session — a `hook_additional_context` attachment is the only record that the
model saw the text. After every reinstall, restart Claude Code and either run
`scripts/telemetry/live_probe.sh` (three headless sessions; needs `claude login`) or do the
four moves by hand in a fresh session — Edit a slide (expect `STATIC PASS`), try to Write
one and to Read a `.png` in a deck folder (expect two `BLOCKED (orchestrator lane)`
errors), spawn an imprimatur agent (it echoes a `PLUGIN=` header) — then run
`hook_probe.py` on that session. Verified this way for 1.3.0 on 2026-09-07.

## What the designer actually sees

The static verdict is the only per-write feedback. It arrives as a system reminder beside
every `Write`/`Edit` result on a slide, so a designer fixes a `STATIC FAIL` before moving on
and never needs to run `validate.py` by hand — if it ever does, the hook is broken and the
right move is to say so. Browser checks (overflow + collision on every slide, paint on
chart/pipeline/bespoke slides, logo geometry, gradient contrast, contrast hard-FAILs in the
orchestrator's whole-deck run) happen once per chunk via `qa.py --deck-dir D --files … --json`,
and the stop gate re-runs them (from cache when nothing changed) before the agent's report
is accepted.

## deck-motion and the hooks

`choreograph.py` rewrites every slide's `<head>` in one pass, which is exactly the shape
`block_batch_slide_write.py` exists to block — it is allowlisted (`ENGINE_SCRIPTS`) because
it appends an insert-only block to already-designed, already-audited slides: housekeeping,
no design judgment (the same argument that sanctions `_archive/` moves). The per-write
static check tolerates the block (insert-only head diff, nth-child selectors that no palette
or class regex can match); `qa.py` gains the motion row (`check_motion.py`) only for slides
that carry the block. A deck that declined motion at §1 never meets any of this.

## Maintenance

`hooks/hooks.json` is generated: the bindings live in `pipeline.json → hooks` (neutral events)
and `adapters/claude/adapter.json → events` maps them onto Claude Code's. If a script moves or
is renamed, change `pipeline.json` and run `python3 scripts/build_adapters.py`.
Running the skill *without* installing the plugin (a bare symlink into `~/.claude/skills/`)
means the hooks do not fire — install the plugin. Never keep a second copy of these hooks
registered in `~/.claude/settings.json`: the pre-plugin copies double-fired on every tool
call for two weeks and one of them errored on every write. Hook tests live in
`hooks/test_*.py` and run from `scripts/validate_all.sh` (also `pytest hooks/` via
`hooks/test_hooks_pytest.py`).
