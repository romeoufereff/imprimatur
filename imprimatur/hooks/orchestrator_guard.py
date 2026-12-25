#!/usr/bin/env python3
"""
PreToolUse hook (matcher: Write|Read) — the orchestrator's lane, mechanically.

Every invariant that protects the designer is a hook; every rule that protects
the ORCHESTRATOR was prose — and the 2026-09-07 audit found the prose lost
whenever a review loop got messy: one session's main agent wrote five slide
files and the narrative outline itself, another read 32 slide renders
(94 % of everything that entered its context), and the main sessions ended
at 3–20× the cost of all their subagents combined. This hook turns three of
those rules into denials:

  1. Write of a slide file (NN-slug.html) from the main session
     → slides come into being only inside a deck-designer spawn (new_slide.py
       + Edit). Edit is deliberately NOT blocked: the doctrine allows the
       orchestrator text-only Edits on ≤ 3 slides in a review round.
  2. Write of narrative-outline.md (or art-direction.md) from the main session
     → the deck-narrative agent (the art-director agent) writes it; a gap goes back
       to that agent.
  3. Read of an image file that sits in a deck folder, from the main session
     → the designer and design-crit already looked; the orchestrator consumes
       qa.py --json and slide_body.py, never pixels.

One subagent has a lane too: the blind critic (`agent_type` ending in `blind-crit`) may
Read images and `findings.md` only — nothing that carries the brief or the plan — and may
Write one thing: its own report, a markdown file in a round folder of a deck
(`<deck>/blind/r<N>/report.md`), when the orchestrator asks it to save it there (until
2026-12 every Write was denied, so a stand-in critic with a Write tool could not save the
report it was told to). Nothing else: no slide, no file elsewhere under blind/, no file
outside a deck. Its blindness is this rule, not its prompt. The fast flow's critic of one slide
(`slide-crit`) has the same lane with images only: its lines go out through `imprimatur fast verdict`.

"Main session" = the hook input carries no `agent_type` (the reference
documents `agent_id`/`agent_type` as present only inside a subagent). Inside
any subagent the hook is a no-op, so designers keep writing and auditors keep
their (capped) renders.

A deck run with the sequential runner (`deck-state.json → runner: "sequential"`, an agent with
no subagents) has no orchestrator lane: the main session writes the outline and the slides
itself, so rules 1–3 stand down there.

"Deck folder" = the file's directory (or a parent within 2 levels) holds
deck-state.json. Anything else — a screenshot in Downloads, an `01-intro.html`
in an unrelated project — is untouched: this guard fails open outside deck
work. (Until 1.10 a folder of NN-*.html files also counted, and rule 1 applied
to a slide-shaped name anywhere, so the main session could not write a numbered
HTML page in any project.)

Output: PreToolUse deny is `hookSpecificOutput.permissionDecision: "deny"` +
`permissionDecisionReason` (hooks reference, PreToolUse decision control).
Exit 0 always.
"""
import json
import os
import re
import sys

SLIDE_RE = re.compile(r"^\d{2}-[\w.-]*\.html$")
IMAGE_RE = re.compile(r"\.(?:png|jpe?g|gif|webp)$", re.I)
BLIND_DIR_RE = re.compile(r"(^|/)blind(/r\d+)?$")
# where a report-writing role saves its report, relative to the deck folder: the blind critic's
# round folder (the only one open to it), the audit reports, the motion critique
REPORT_RES = {
    "blind": re.compile(r"^blind/r\d+/[\w.-]+\.md$"),
    "audits": re.compile(r"^audits/[\w.-]+\.(?:md|json)$"),
    "motion": re.compile(r"^motion/[\w.-]+\.md$"),
}


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def is_deck_folder(path):
    """True if `path` or a parent up to 2 levels above holds deck-state.json."""
    probe = os.path.abspath(path)
    for _ in range(3):
        try:
            entries = os.listdir(probe)
        except OSError:
            entries = []
        if "deck-state.json" in entries:
            return True
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return False


def deck_runner(path):
    """`deck-state.json → runner` of the deck that holds `path` (the same 2-level search), or ""."""
    probe = os.path.abspath(path)
    for _ in range(3):
        state = os.path.join(probe, "deck-state.json")
        if os.path.isfile(state):
            try:
                with open(state, encoding="utf-8") as f:
                    return str((json.load(f) or {}).get("runner") or "")
            except (OSError, ValueError, AttributeError):
                return ""
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return ""


def deck_root(path):
    """The deck folder holding `path` (the same 2-level search as is_deck_folder), or None."""
    probe = os.path.dirname(os.path.abspath(path))
    for _ in range(3):
        if os.path.isfile(os.path.join(probe, "deck-state.json")):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return None


def report_path(path, kinds=("blind", "audits", "motion")):
    """True when `path` is a report file a role saves in its deck's report folders (`kinds`)."""
    if not path or os.path.islink(path):
        return False
    root = deck_root(path)
    if not root:
        return False
    rel = os.path.relpath(os.path.abspath(path), root).replace(os.sep, "/")
    return any(REPORT_RES[k].match(rel) for k in kinds)


def blind_lane(payload):
    """The blind critic (agents/blind-crit.md) sees renders and nothing else: a Read of
    anything but an image or the previous round's findings.md is denied, so it cannot open the
    brief, the plan, the outline or the slide HTML and read an intent into a slide."""
    tool = payload.get("tool_name")
    file_path = (payload.get("tool_input") or {}).get("file_path") or ""
    base = os.path.basename(file_path)
    if tool == "Read" and (IMAGE_RE.search(base) or base == "findings.md"):
        return 0
    # listing its own round folder (an agent whose read tool lists a directory): names only
    if tool == "Read" and os.path.isdir(file_path) and BLIND_DIR_RE.search(file_path.rstrip("/")):
        return 0
    # its own report, saved where the orchestrator asked: a .md in a round folder of a deck
    if tool == "Write" and report_path(file_path, kinds=("blind",)):
        return 0
    deny(f"BLOCKED (blind lane): {base or tool} — the blind critic judges the rendered PNGs "
         f"only (and, on a re-check, findings.md). No brief, plan, outline or slide HTML: what "
         f"the slide says must come from the picture. The one Write open to it is its report, "
         f"a .md file in the round folder (<deck>/blind/r<N>/report.md).")
    return 0


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    role = str(payload.get("agent_type") or "").split(":")[-1]
    if role == "blind-crit":
        return blind_lane(payload)
    if role == "slide-crit":
        base = os.path.basename((payload.get("tool_input") or {}).get("file_path") or "")
        if payload.get("tool_name") != "Read" or not IMAGE_RE.search(base):
            deny(f"BLOCKED (blind lane): {base or payload.get('tool_name')} — a slide's critic opens the picture "
                 "`imprimatur fast wait still` printed and nothing else: what the slide says must come from the picture.")
        return 0
    if payload.get("agent_type"):
        return 0  # inside a subagent — not the orchestrator's lane

    tool = payload.get("tool_name")
    file_path = (payload.get("tool_input") or {}).get("file_path") or ""
    if not file_path:
        return 0
    base = os.path.basename(file_path)
    folder = os.path.dirname(os.path.abspath(file_path))
    if deck_runner(folder) == "sequential":
        return 0  # no subagents: the main session is every role in turn, so it has no lane

    if tool == "Write":
        if SLIDE_RE.match(base) and is_deck_folder(folder):
            deny(
                f"BLOCKED (orchestrator lane): {base} is a slide file. Slides are created "
                f"only inside a deck-designer spawn (new_slide.py → Edits → log_slide.py), "
                f"never by the orchestrator — a full Write here is how five hand-typed "
                f"slides and a retyped head ended up in one real deck. Route it: spawn or "
                f"SendMessage the owning designer with ≤ 3 numbered fixes. Text-only fixes "
                f"on ≤ 3 slides may use Edit directly."
            )
            return 0
        if base == "narrative-outline.md" and is_deck_folder(folder):
            deny(
                "BLOCKED (orchestrator lane): narrative-outline.md is written by the "
                "deck-narrative agent, which has Write and owns the briefs. Send the gap back "
                "to it (SendMessage if alive, else a fresh spawn) instead of retyping the "
                "outline — that cost 26 KB of output tokens in one real session."
            )
            return 0
        if base == "art-direction.md" and is_deck_folder(folder):
            deny(
                "BLOCKED (orchestrator lane): art-direction.md is written by the art-director "
                "role (step 4art), which reads the brief, the outline, the plan and the pack's "
                "templates as pictures. Send a gap back to it instead of writing the art "
                "direction here."
            )
            return 0
        return 0

    if tool == "Read" and IMAGE_RE.search(base) and is_deck_folder(folder):
        deny(
            f"BLOCKED (orchestrator lane): {base} is a slide render inside a deck folder. "
            f"The designer looked at it when it built the slide and design-crit judges "
            f"composition; the orchestrator verifies from files — `qa.py --deck-dir D --json` "
            f"for geometry, `slide_body.py` for content, the review harness for the user's "
            f"eyes. Reading renders is what filled two orchestrator sessions to 600–800 K "
            f"context. If a human needs to see it, hand over the preview URL."
        )
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
