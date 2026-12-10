#!/usr/bin/env python3
"""
PostToolUse hook (matcher: Write|Edit)  —  WP1.

Whenever a deck slide file (NN-slug.html, e.g. 01-cover.html) is written or
edited, runs ONLY the instant static check — validate.py (~0.1s, no browser) —
and reports the verdict back to the model via `additionalContext`, so a
`STATIC FAIL` is fixed before the designer copies the same mistake into the
next slide.

This hook used to also run fix_font_paths.py and the full qa.py (contrast +
overflow + paint — three Chromium launches) on every single Write/Edit. That
cost 7s of browser time per write that NO ONE EVER READ: PostToolUse hooks
that print to stdout are shown in transcript mode only, never fed back to the
model, which is why every designer transcript in the optimization-plan review
showed a manual `qa.py` re-run after every write. The browser checks now run
once per chunk, in one launch, via `render_checks.py` / `qa.py --deck-dir`,
gated at chunk-end by `designer_stop_gate.py` (SubagentStop). Font-path
localisation is now `new_slide.py`'s job per file at creation time, not a
whole-deck rescan after every edit.

Since 2026-11-30 the verdict also carries the per-slide copy lint (check_copy.py: banned
phrases, placeholders, stock names — regex only, milliseconds), with the deck's waivers.json
applied to this slide: `STATIC PASS 03-x.html · COPY FAIL: banned phrase "leverage" in: …`.

Reads the tool call as JSON on stdin. Always exits 0 — this hook informs, it
never blocks (WP1's blocking gate is the SubagentStop hook, not this one).

Output contract (re-verified against the hooks reference on 2026-09-07 after the
audit found the previous shape was silently dropped): the verdict goes in
`{"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": …}}`.
The earlier top-level `{"additionalContext": …}` form passed its own tests and
was ignored by Claude Code for a week — zero designer transcripts ever saw a
verdict. `hooks/test_hook_contracts.py` pins the documented shape.
"""
import json
import os
import re
import sys

# The engine lives beside this hook inside the plugin. CLAUDE_PLUGIN_ROOT is set by
# Claude Code for plugin hooks; the relative fallback keeps the hook working when it
# is run directly (tests, or a manual settings.json registration).
PLUGIN_ROOT = os.environ.get(
    "CLAUDE_PLUGIN_ROOT",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
SCRIPTS = os.path.join(PLUGIN_ROOT, "scripts")
sys.path.insert(0, SCRIPTS)


def emit(context):
    # Contract (hooks reference, "PostToolUse decision control" + "Add context for
    # Claude"): additionalContext lives INSIDE hookSpecificOutput next to the event
    # name. A top-level "additionalContext" key is recorded in the transcript's
    # hook_success attachment (so the hook LOOKS healthy) and then dropped — which
    # is exactly what happened for the week after 1.2.0 shipped. Only a
    # hook_additional_context attachment proves the model saw it; see
    # scripts/telemetry/hook_probe.py.
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                             "additionalContext": context}}))


def in_deck(folder):
    probe = folder
    for _ in range(3):
        if os.path.isfile(os.path.join(probe, "deck-state.json")):
            return True
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return False


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    file_path = payload.get("tool_input", {}).get("file_path", "") or ""
    name = os.path.basename(file_path)
    if not re.match(r"^\d{2}-.*\.html$", name):
        return 0
    if not os.path.isfile(file_path):
        return 0
    # Only slides of an imprimatur deck (deck-state.json in the folder or up to two
    # above). Until 1.10 any NN-name.html in any project ran the validator.
    if not in_deck(os.path.dirname(os.path.abspath(file_path))):
        return 0

    if not os.path.isdir(SCRIPTS):
        return 0  # engine not where we expect it — inform-only hook, stay silent

    try:
        import validate  # noqa: E402
        from ds_config import load  # noqa: E402
    except Exception as e:
        # Never let an engine import problem look like a slide defect.
        emit(f"STATIC SKIP {name}: validator unavailable ({e})")
        return 0

    try:
        # The slide's own deck names the pack (deck-state.json "design_system"); the
        # environment is only the fallback. Otherwise every deck on the machine is judged
        # against whichever brand the env happens to name.
        ds = load(deck_dir=os.path.dirname(os.path.abspath(file_path)))
        tokens, gradients = validate.canonical_tokens(ds)
        palette = validate.allowed_hexes(ds)
        import glob
        template_stems = {os.path.splitext(os.path.basename(p))[0]
                          for p in glob.glob(os.path.join(ds.templates_dir, "*.html"))}
        fails, warns = validate.check_file(file_path, ds, tokens, gradients, palette, template_stems)
    except SystemExit as e:
        emit(f"STATIC SKIP {name}: {e}")
        return 0
    except Exception as e:
        emit(f"STATIC SKIP {name}: validator error ({e})")
        return 0

    # The per-slide copy rules (check_copy.py: banned phrases, placeholders, stock names) are
    # regex-only, so they ride along here; the deck's waivers.json is honoured for this slide.
    # The deck-level copy rules (device budgets, repeated sentences) wait for qa.py's whole-deck run.
    copy_note = ""
    try:
        import check_copy  # noqa: E402
        import waivers  # noqa: E402
        found = waivers.copy_findings(check_copy.lint_files([file_path], ds, deck=False))
        waivers.apply(os.path.dirname(os.path.abspath(file_path)), ds, found, scope={name}, whole_deck=False)
        open_ = [f for f in found if not f.get("waived")]
        cf = [f["text"] for f in open_ if f["severity"] == "FAIL"]
        cw = [f["text"] for f in open_ if f["severity"] == "WARN"]
        if cf:
            copy_note += f" · COPY FAIL: {'; '.join(cf[:5])}"
        if cw:
            copy_note += f" · copy warn: {'; '.join(cw[:3])}"
    except Exception as e:  # never let the copy lint turn a static verdict into an error
        copy_note = f" · COPY SKIP ({e})"

    if fails:
        lines = "; ".join(fails)
        emit(f"STATIC FAIL {name}: {lines}{copy_note}")
    else:
        emit(f"STATIC PASS {name}{copy_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
