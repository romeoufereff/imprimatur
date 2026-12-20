#!/usr/bin/env python3
"""
PreToolUse hook (matcher: Bash).

Blocks pdf-export / pptx-export commands (batch_convert.py, html2pptx.py) when:
  1. the target deck's annotations.json still has open review comments, OR
  2. no review round is recorded at all — no annotations.json AND deck-state.json
     has neither review.offered nor review.fast_track set. That state means the
     §9 visual-review harness was skipped (not passed), which is the known failure
     mode where a "looks good" on the §8 preview short-circuits the review gate.
  3. the deck holds a fact-record.json (scripts/fact_record.py) whose last --check
     was not clean, or whose slide text changed since that check.

Mechanically enforces the deck-review gate instead of relying on Claude
remembering to check.

Since 2026-11-30, once the review gate passes, it also blocks when:
  3. the deck's waivers.json is unreadable, or holds more waivers than the pack allows
     (`waivers.max`, default 5 — "too many waivers: fix instead"), or
  4. the copy lint (scripts/check_copy.py, no browser, milliseconds) finds an unwaived FAIL
     anywhere in the deck: a placeholder, a stock name, a banned phrase, a rhetorical device
     used as a tic. Every check that needs a browser stays with qa.py; this is the part cheap
     enough to re-run at the door. A finding the owner accepts goes on record in waivers.json.
The waived findings themselves are listed after the export by export_notify.py.

It also blocks an export from an offline deck folder whose stylesheet is stale: a slide was
edited after assemble_deck.py compiled vendor/tailwind.css (scripts/deck_offline.py), so the
export would render a slide that is missing a rule. A CDN deck has no such file and passes.

Since 1.10 the checks themselves live in scripts/gates.py (export_gate()), which every
exporter also runs at entry; this hook only turns a Bash command into a deck folder and
answers in Claude Code's shape. The door is stricter too: every slide approved in
deck-state.json, a whole-deck qa.py pass and (motion decks) a motion_harness.py pass on
record for the files as they are now, and apply_edits.py --check clean. The hook fails
open when the engine cannot run; the exporter's own door fails closed.

Reads the tool call as JSON on stdin (Claude Code's standard hook contract).
Exit 0 = allow (silent). Exit 2 = block, stderr is surfaced to Claude as the reason.
"""
import json
import os
import re
import shlex
import sys

# Every entry point that can produce a deliverable. The first two are the documented
# CLIs; the last two are their internals, which pptx-export/SKILL.md and
# pdf-export/SKILL.md both name — calling them directly used to walk straight past
# this gate.
EXPORT_SCRIPTS = ("batch_convert.py", "html2pptx.py", "build_pptx.py", "pdf_renderer.py", "export_html.py", "export_video.py")


def _looks_like_deck(path):  # the same rule as gates.looks_like_deck
    """True if the folder holds slide files or the pipeline's own state artifacts."""
    try:
        entries = os.listdir(path)
    except OSError:
        return False
    if any(re.match(r"^\d{2}-.*\.html$", e) for e in entries):
        return True
    return any(e in entries for e in ("deck-state.json", "deck-metadata.json", "annotations.json"))


def _base_dir(payload, tokens):
    """The directory relative paths in the command resolve against.

    The hook process does NOT run in the Bash tool's working directory, so
    os.path.abspath('.') here pointed at whatever folder the hook happened to start in —
    `cd <deck> && html2pptx.py --deck-dir .` was blocked with "annotations.json does not
    exist" for a deck that had one (2026-10-01). Resolution order: the session cwd from
    the hook payload (Claude Code's contract), then any `cd <dir>` earlier in the same
    command, applied in sequence the way the shell would."""
    base = payload.get("cwd") or os.getcwd()
    for i, tok in enumerate(tokens):
        if tok == "cd" and i + 1 < len(tokens):
            nxt = os.path.expanduser(tokens[i + 1])
            if not nxt.startswith("-") and nxt not in ("&&", ";", "||"):
                base = os.path.normpath(os.path.join(base, nxt))
        elif any(s in tok for s in EXPORT_SCRIPTS):
            break   # a cd AFTER the export command cannot affect it
    return base


def _resolve(base, path):
    return os.path.normpath(os.path.join(base, os.path.expanduser(path)))


def _gates():
    """scripts/gates.py, or None when it cannot be imported (the hook then allows: the
    exporter runs the same door at entry, and that one fails closed)."""
    plugin = os.environ.get("CLAUDE_PLUGIN_ROOT",
                            os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, os.path.join(plugin, "scripts"))
    try:
        import gates
        return gates
    except Exception as e:  # noqa: BLE001
        print(f"export_gate: engine not importable ({e}); the exporter checks at entry", file=sys.stderr)
        return None


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    tool_input = payload.get("tool_input", {}) or {}
    cmd = tool_input.get("command", "") or ""

    if not any(script in cmd for script in EXPORT_SCRIPTS):
        return 0

    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return 0

    base = _base_dir(payload, tokens)
    deck_dir = None
    for i, tok in enumerate(tokens):
        if tok == "--deck-dir" and i + 1 < len(tokens):
            deck_dir = _resolve(base, tokens[i + 1])
            break
        if tok.startswith("--deck-dir="):
            deck_dir = _resolve(base, tok.split("=", 1)[1])
            break

    # export_video.py takes the deck as its first argument (`export_video.py <deck> …`)
    if not deck_dir:
        for i, tok in enumerate(tokens[:-1]):
            if tok.endswith("export_video.py") and not tokens[i + 1].startswith("-"):
                cand = _resolve(base, tokens[i + 1])
                if os.path.isdir(cand):
                    deck_dir = cand
                break

    # build_pptx.py takes IR paths, not --deck-dir, and batch_convert can be pointed at
    # an --output inside the deck folder. Falling back to the output's parent closes that
    # bypass — but only when that folder actually holds slides, so exporting to a scratch
    # directory is not mistaken for an unreviewed deck.
    if not deck_dir:
        for i, tok in enumerate(tokens):
            if tok in ("--output", "-o") and i + 1 < len(tokens):
                cand = os.path.dirname(_resolve(base, tokens[i + 1]))
                if _looks_like_deck(cand):
                    deck_dir = cand
                break

    if not deck_dir or not os.path.isdir(deck_dir):
        # Nothing identifiable to gate on. Allowing here is deliberate: guessing a deck
        # folder and blocking on the wrong one would be worse than the miss.
        return 0

    gates = _gates()
    if gates is None:
        return 0
    try:
        r = gates.export_gate(deck_dir)
    except gates.GateError as e:
        # never block on our own bug here; the exporter's own door refuses instead
        print(f"export_gate: check could not run ({e}); the exporter checks at entry", file=sys.stderr)
        return 0
    if r["ok"]:
        return 0
    print(f"BLOCKED by the export gate ({r.get('stage', 'export')}) for {deck_dir}:", file=sys.stderr)
    for p in r["problems"]:
        print(f"  {p}", file=sys.stderr)
    if r.get("fix"):
        print(f"  fix: {r['fix']}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
