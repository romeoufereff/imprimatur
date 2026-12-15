#!/usr/bin/env python3
"""
SubagentStop hook (matcher: agent type `imprimatur:deck-designer`)  —  WP1.

When a deck-designer chunk agent tries to finish, this hook finds every slide
file it wrote or edited during this run (by scanning its OWN transcript for
Write/Edit tool calls on `NN-*.html`, plus `new_slide.py`/`log_slide.py`
Bash invocations) and runs the batch `qa.py --json` on exactly those files —
ONE Chromium launch for the whole chunk. If any file FAILs, the agent is
blocked from stopping until it fixes it: this is the same "cannot hand back
a chunk that hasn't passed" guarantee the old per-write hook was meant to
give, now enforced once at chunk-end instead of interrupting every write.

Why scan the transcript instead of trusting deck-state.json's `written` rows:
`written` may include slides from an EARLIER chunk agent that already passed
and moved to `revised`/`approved` by the time this agent stops — re-checking
those wastes a browser launch on files this agent never touched. The
transcript is the ground truth for "what did THIS run touch."

Output contract (re-verified 2026-09-07 against the hooks reference, "Stop
decision control"): block with top-level `{"decision": "block", "reason": …}`;
allow by printing nothing. Until 1.2.6 this hook emitted the PreToolUse
vocabulary (`hookSpecificOutput.permissionDecision: deny`), which SubagentStop
does not read — it never blocked anything. It also scanned `transcript_path`,
which on SubagentStop is the MAIN session's transcript; the subagent's own is
`agent_transcript_path`. Both fixed; `hooks/test_hook_contracts.py` pins them.

The matcher `^imprimatur:deck-designer$` (plugin-scoped agent type) restricts
this hook to designer chunks; it still no-ops defensively on any other
`agent_type`.

Waivers (2026-11-30): qa.py applies the deck's waivers.json, so a waived finding no longer
counts and `pass` already reflects it; the block reason names open copy FAILs and any problem
with the waivers file itself (unreadable, over the cap, a waiver ignored).

Reads the hook payload as JSON on stdin: `agent_transcript_path`
(`transcript_path` as a fallback only when it is itself a subagents/ file),
`agent_type`, `cwd`.
"""
import json
import os
import re
import subprocess
import sys

PLUGIN_ROOT = os.environ.get(
    "CLAUDE_PLUGIN_ROOT",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
SCRIPTS = os.path.join(PLUGIN_ROOT, "scripts")

SLIDE_RE = re.compile(r"^\d{2}-[\w.-]*\.html$")
NEW_SLIDE_BASH_RE = re.compile(r"new_slide\.py\b.*?--deck-dir\s+(\S+).*?--n\s+(\d+).*?--slug\s+(\S+)")


def emit_block(reason):
    # Contract (hooks reference, "Stop decision control"): Stop and SubagentStop
    # block with TOP-LEVEL `decision: "block"` + `reason`. The PreToolUse vocabulary
    # (hookSpecificOutput.permissionDecision) this hook used until 1.2.6 is not
    # read on SubagentStop at all — the gate never blocked a single chunk. To
    # allow the stop, print nothing.
    print(json.dumps({"decision": "block", "reason": reason}))


def touched_slides(transcript_path):
    """Scan a subagent transcript JSONL for Write/Edit calls on NN-*.html.

    Returns a set of absolute file paths. Best-effort: a transcript line that
    fails to parse is skipped rather than aborting the scan.
    """
    touched = set()
    if not transcript_path or not os.path.isfile(transcript_path):
        return touched
    try:
        with open(transcript_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                msg = rec.get("message") or {}
                content = msg.get("content")
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "tool_use":
                        continue
                    name = block.get("name")
                    inp = block.get("input") or {}
                    if name in ("Write", "Edit"):
                        fp = inp.get("file_path") or ""
                        if SLIDE_RE.match(os.path.basename(fp)) and os.path.isfile(fp):
                            touched.add(os.path.abspath(fp))
                    elif name == "Bash":
                        cmd = str(inp.get("command") or "")
                        if "new_slide.py" in cmd:
                            m = NEW_SLIDE_BASH_RE.search(cmd)
                            if m:
                                deck_dir, n, slug = m.groups()
                                cand = os.path.join(deck_dir, f"{n}-{slug}.html")
                                if os.path.isfile(cand):
                                    touched.add(os.path.abspath(cand))
    except Exception:
        pass
    return touched


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    agent_type = str(payload.get("agent_type") or "")
    # Defensive no-op if this hook is ever wired to a broader matcher than
    # `^imprimatur:deck-designer$` — the matcher should already restrict this,
    # but a hook that silently misfires on the wrong agent is worse than one
    # that does nothing.
    if "deck-designer" not in agent_type:
        return 0

    if not os.path.isdir(SCRIPTS):
        return 0  # engine not where expected — fail open, never block on our own bug

    transcript_path = payload.get("agent_transcript_path")
    if not transcript_path:
        # Fallback for harness versions without the field — but never scan the
        # main session's transcript by mistake: it holds the orchestrator's own
        # slide edits, not this agent's.
        cand = payload.get("transcript_path") or ""
        transcript_path = cand if "/subagents/" in cand.replace(os.sep, "/") else None
    files = sorted(touched_slides(transcript_path))
    if not files:
        return 0  # nothing this agent wrote — nothing to gate

    deck_dirs = {os.path.dirname(f) for f in files}
    deck_dir = sorted(deck_dirs)[0] if len(deck_dirs) == 1 else None

    cmd = [sys.executable, os.path.join(SCRIPTS, "qa.py"), "--files", *files, "--json"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except Exception as e:
        # A gate that can't run must not silently pass — but it also must not
        # hard-block the pipeline on an infra problem it can't explain. Allow,
        # and say why in the transcript via stderr (informational only).
        print(f"designer_stop_gate: qa.py failed to run ({e}); allowing stop.", file=sys.stderr)
        return 0

    try:
        data = json.loads(result.stdout)
    except Exception:
        print("designer_stop_gate: qa.py --json produced unparsable output; allowing stop.",
              file=sys.stderr)
        return 0

    if data.get("pass"):
        return 0  # allow = no output

    # Build a compact reason: filenames + counts, not the full verdict dump.
    lines = []
    for fname, v in data.get("validate", {}).items():
        if v.get("fails"):
            lines.append(f"{fname}: {len(v['fails'])} static FAIL(s) — {'; '.join(v['fails'][:3])}")
    for fname, v in data.get("render_checks", {}).items():
        # The entry's own `failures` is what qa.py counted for it: the sampled contrast over
        # gradients is left out of a --files chunk run (brand-audit's whole-deck call; a
        # computed contrast FAIL counts), waived findings are already taken off. Counting
        # the lists here instead would misattribute why the gate fired.
        n_render_fails = int(v.get("failures") or 0)
        if n_render_fails:
            lines.append(f"{fname}: {n_render_fails} render-check FAIL(s)")
    copy_open = [f for f in (data.get("copy") or {}).get("findings", [])
                 if f.get("severity") == "FAIL" and not f.get("waived")]
    for f in copy_open[:5]:
        lines.append(f"{f.get('slide')}: copy FAIL {f.get('check')} — {f.get('text', '')[:120]}")
    wrep = data.get("waivers") or {}
    if wrep.get("error"):
        lines.append(f"waivers.json: {wrep['error']}")
    if wrep.get("over_cap"):
        lines.append(f"waivers.json: {wrep.get('count')} waivers > {wrep.get('max')} — too many waivers, fix instead")
    for x in (wrep.get("ignored") or [])[:3]:
        lines.append(f"waivers.json: ignored — {x.get('why')}")
    if copy_open or any(int(v.get("failures") or 0) for v in data.get("render_checks", {}).values()):
        lines.append("A finding the owner has accepted can go on record in the deck's waivers.json "
                     "(check, slide, target, reason; see scripts/waivers.py) — never as a silent edit.")
    reason = (
        f"qa.py --json found {data.get('total_failures', '?')} failure(s) across "
        f"{len(files)} slide(s) this chunk wrote. Fix them, re-run "
        f"`qa.py --files {' '.join(os.path.basename(f) for f in files)}` on the touched "
        f"files only, then report back.\n" + "\n".join(lines[:10])
    )
    emit_block(reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
