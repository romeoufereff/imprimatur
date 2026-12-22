#!/usr/bin/env python3
"""
SubagentStop hook (matcher: agent type `imprimatur:deck-designer`)  —  WP1.

When a deck-designer chunk agent tries to finish, this hook finds every slide
file it wrote or edited during this run (hooks/own_slides.py: the slides its prompt
gives it that changed since it started, and what its own calls wrote, a shell edit
included) and runs the batch `qa.py --json` on exactly those files —
ONE Chromium launch for the whole chunk. If any file FAILs, the agent is
blocked from stopping until it fixes it: this is the same "cannot hand back
a chunk that hasn't passed" guarantee the old per-write hook was meant to
give, now enforced once at chunk-end instead of interrupting every write.

Without slides in the prompt a changed slide may be a parallel designer's. That one is not
checked and does not hold the stop: it goes on record as unclear, and `imprimatur next` names
it with the command to run, until a passing qa.py run covers it.

Why not trust deck-state.json's `written` rows:
`written` may include slides from an EARLIER chunk agent that already passed
and moved to `revised`/`approved` by the time this agent stops — re-checking
those wastes a browser launch on files this agent never touched.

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

When qa.py cannot run (1.16.0: a timeout, a crash, output that is not its JSON) the hook tries
once more. If that fails too the designer may stop — a gate must not trap a role in a loop over
an infrastructure problem — and the slides are marked "not checked" in the engine's record
(`scripts/gates.py` → `mark_unchecked`). `imprimatur next` shows an open mark as BLOCKED, the
deck, assembly, review and export gates refuse while one is open, and a passing qa.py run that
covers the slide clears it. Two runs of QA_TIMEOUT stay under the 300 s the other agents'
adapters give a hook.

With the model mix or the user's own pick (scripts/tiers.py) a designer below the top tier that was refused
three times is let go: its failing slides move up one tier and `imprimatur next` names the
designer that takes them over. The deck's own QA still fails until it has.

Reads the hook payload as JSON on stdin: `agent_transcript_path`
(`transcript_path` as a fallback only when it is itself a subagents/ file),
`agent_type`, `cwd`.
"""
import json
import os
import subprocess
import sys

PLUGIN_ROOT = os.environ.get(
    "CLAUDE_PLUGIN_ROOT",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
SCRIPTS = os.path.join(PLUGIN_ROOT, "scripts")

QA = os.path.join(SCRIPTS, "qa.py")
QA_TIMEOUT = 120                    # seconds per run



def emit_block(reason):
    # Contract (hooks reference, "Stop decision control"): Stop and SubagentStop
    # block with TOP-LEVEL `decision: "block"` + `reason`. The PreToolUse vocabulary
    # (hookSpecificOutput.permissionDecision) this hook used until 1.2.6 is not
    # read on SubagentStop at all — the gate never blocked a single chunk. To
    # allow the stop, print nothing.
    print(json.dumps({"decision": "block", "reason": reason}))


def touched_slides(transcript_path):
    """The designer's own slides, for callers that have only its transcript (record_model.py)."""
    import own_slides
    return set(own_slides.find({}, transcript_path)["own"])


def run_qa(files):
    """(report, None), or (None, why) when qa.py could not run."""
    cmd = [sys.executable, QA, "--files", *files, "--json"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=QA_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"no answer in {QA_TIMEOUT} s"
    except Exception as e:
        return None, str(e)
    try:
        data = json.loads(result.stdout)
        if isinstance(data, dict) and "pass" in data:
            return data, None
    except Exception:
        pass
    last = [ln.strip() for ln in (result.stderr or "").splitlines() if ln.strip()][-1:]
    return None, f"exit {result.returncode} with no JSON report" + (f": {last[0][:200]}" if last else "")


def mark_not_checked(files, why):
    """The slides go on record as not checked, each in its own deck folder. → True when all did."""
    try:
        sys.path.insert(0, SCRIPTS)
        import gates
        by_deck = {}
        for f in files:
            by_deck.setdefault(os.path.dirname(f), []).append(f)
        return all([gates.mark_unchecked(d, fs, why) for d, fs in by_deck.items()])
    except Exception as e:
        print(f"designer_stop_gate: could not mark the slides ({e})", file=sys.stderr)
        return False


def say_unclear(deck, files):
    """Slides that changed while this designer ran a command, and may be a neighbour's: named for
    the orchestrator, not checked here."""
    names = ", ".join(os.path.basename(f) for f in files)
    try:
        sys.path.insert(0, SCRIPTS)
        import gates
        gates.note_unclear(deck, files)
    except Exception as e:  # noqa: BLE001
        print(f"designer_stop_gate: could not record the unclear slides ({e})", file=sys.stderr)
    print(f"designer_stop_gate: unclear whether this designer changed {names} (its prompt names no slides); "
          "not checked here.", file=sys.stderr)


def let_go(payload, transcript_path, files, data):
    """The model mix hands the failing slides to the next tier up (tiers.stuck)."""
    bad = {f for f, v in data.get("validate", {}).items() if v.get("fails")}
    bad |= {f for f, v in data.get("render_checks", {}).items() if int(v.get("failures") or 0)}
    bad |= {f.get("slide") for f in (data.get("copy") or {}).get("findings", [])
            if f.get("severity") == "FAIL" and not f.get("waived")}
    names = {os.path.basename(str(b)) for b in bad if b}
    failing = [f for f in files if os.path.basename(f) in names] or files
    try:
        sys.path.insert(0, SCRIPTS)
        import tiers
        return tiers.stuck(str(payload.get("agent_id") or transcript_path), failing)
    except Exception as e:
        print(f"designer_stop_gate: {e}", file=sys.stderr)
        return False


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
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import own_slides
    try:
        found = own_slides.find(payload, transcript_path)
    except Exception as e:  # noqa: BLE001 — never hold a role on our own bug, never in silence
        print(f"designer_stop_gate: could not work out this designer's slides ({e}); nothing was checked.",
              file=sys.stderr)
        return 0
    files = found["own"]
    if found["unclear"]:
        say_unclear(found["deck"], found["unclear"])
    if not files:
        return 0  # nothing this agent wrote — nothing to gate

    data, why = run_qa(files)
    if data is None:
        print(f"designer_stop_gate: qa.py could not run ({why}); trying once more.", file=sys.stderr)
        data, why = run_qa(files)
    if data is None:
        marked = mark_not_checked(files, why)
        print(f"designer_stop_gate: qa.py could not run twice ({why}); allowing the stop. "
              f"{', '.join(os.path.basename(f) for f in files)} "
              + ("marked not checked: the deck's gates hold until a qa.py run on them passes."
                 if marked else "could NOT be marked: run qa.py on them by hand."), file=sys.stderr)
        return 0

    if data.get("pass"):
        return 0  # allow = no output

    if let_go(payload, transcript_path, files, data):
        return 0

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
