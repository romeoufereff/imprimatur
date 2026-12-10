#!/usr/bin/env python3
"""
PostToolUse hook (matcher: Bash).

Fires a native macOS notification when a pdf-export/pptx-export/html-export command
(batch_convert.py, html2pptx.py, export_html.py) finishes — so a multi-second export doesn't
require staring at the terminal.

Export summary (2026-11-30): when the exported deck has a waivers.json, the waived findings
are handed back to the model as `additionalContext` — "exported with N waived findings: …" —
so the hand-off message names every exception on record instead of letting it pass silently.

Reads the tool call (+ response) as JSON on stdin. Always exits 0.
"""
import json
import os
import shlex
import subprocess
import sys


def waiver_summary(payload, cmd):
    """One paragraph naming the deck's waivers, or "" (no deck, no file, any error)."""
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return ""
    base = payload.get("cwd") or os.getcwd()
    deck = None
    for i, tok in enumerate(tokens):
        if tok == "cd" and i + 1 < len(tokens):
            base = os.path.normpath(os.path.join(base, os.path.expanduser(tokens[i + 1])))
        if tok == "--deck-dir" and i + 1 < len(tokens):
            deck = tokens[i + 1]
        elif tok.startswith("--deck-dir="):
            deck = tok.split("=", 1)[1]
    if not deck:
        return ""
    deck = os.path.normpath(os.path.join(base, os.path.expanduser(deck)))
    plugin = os.environ.get("CLAUDE_PLUGIN_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, os.path.join(plugin, "scripts"))
    try:
        import waivers  # noqa: E402
        entries, err = waivers.read(deck)
    except Exception:
        return ""
    if err:
        return f"Export summary: the deck's waivers.json is unreadable ({err})."
    if not entries:
        return ""
    lines = [f"- {w.get('check')} on {w.get('slide')} (\"{w.get('target')}\"): {w.get('reason')}"
             + (f" — {w['by']}" if w.get("by") else "") for w in entries if isinstance(w, dict)]
    return (f"Export summary: this deck shipped with {len(lines)} waived finding(s) on record "
            f"in waivers.json. Name them in the hand-off:\n" + "\n".join(lines))


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    cmd = payload.get("tool_input", {}).get("command", "") or ""
    if "batch_convert.py" in cmd:
        kind = "PDF"
    elif "html2pptx.py" in cmd:
        kind = "PPTX"
    elif "export_html.py" in cmd:
        kind = "HTML"
    else:
        return 0

    summary = waiver_summary(payload, cmd)
    if summary:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                                 "additionalContext": summary}}))

    # macOS-only by nature. Exit quietly elsewhere rather than raising FileNotFoundError
    # on every export — the hooks ship with the plugin and have to survive being shared.
    if sys.platform != "darwin" or os.environ.get("IMPRIMATUR_NO_NOTIFY"):
        return 0

    # Prefer the tool's own exit status. Substring-matching stderr for "Error" reported
    # successful exports as failed whenever a library wrote a routine warning.
    resp = payload.get("tool_response", {}) or {}
    if isinstance(resp, dict) and resp.get("exit_code") is not None:
        failed = resp.get("exit_code") != 0
    else:
        stderr_text = str(resp.get("stderr") or "") if isinstance(resp, dict) else ""
        failed = "Traceback (most recent call last)" in stderr_text
    status = "failed" if failed else "finished"

    try:
        subprocess.run(
            ["osascript", "-e",
             f'display notification "{kind} export {status}" with title "Claude Code — deck export"'],
            capture_output=True,
        )
    except Exception:
        # A missing osascript must never turn a successful export into a hook error.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
