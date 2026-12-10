#!/usr/bin/env python3
"""
Codex's hooks → the imprimatur early checks (hooks/dispatch.py) → Codex's answer.

Wired by hooks/codex-hooks.json (generated from pipeline.json by adapters/codex/build.py and
named in .codex-plugin/plugin.json → hooks), so Codex never reads the Claude Code hooks.json
beside it.

Codex 0.174 (hooks reference, checked 2026-12-08):
  - PreToolUse / PostToolUse carry `tool_name` and `tool_input`. Shell commands (and unified
    exec) arrive as `Bash` with `tool_input.command`; file edits arrive as `apply_patch` with the
    patch text in `tool_input.command` ("*** Add File: p", "*** Update File: p",
    "*** Move to: p", "*** Delete File: p", added lines starting with "+").
  - Codex has no file-read tool (reads go through the shell), so before-read has nothing to see.
  - Tool events carry no agent identity (the subagent fields are on SubagentStart/Stop only),
    so a check that must know who is calling (`needs_caller`) is not run here.
  - Deny a tool call: {"hookSpecificOutput": {"hookEventName": "PreToolUse",
    "permissionDecision": "deny", "permissionDecisionReason": …}}. Context for the model:
    hookSpecificOutput.additionalContext. After a tool: {"decision": "block", "reason": …}
    replaces the tool result with the reason. Plain stdout is ignored; exit 0 with no output
    is success.

Fails open: anything it cannot read gives no output and exit 0.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dispatch  # noqa: E402

ADAPTER = "codex"


def command_text(ti):
    cmd = (ti or {}).get("command")
    if isinstance(cmd, list):
        return " ".join(str(c) for c in cmd)
    return str(cmd or "")


def patch_files(patch):
    """[(kind, path, added_text)] from an apply_patch body; kind is add, update or delete. A
    move reports the new path as an update."""
    out, cur = [], None
    for line in (patch or "").splitlines():
        for marker, kind in (("*** Add File: ", "add"), ("*** Update File: ", "update"),
                             ("*** Delete File: ", "delete")):
            if line.startswith(marker):
                cur = [kind, line[len(marker):].strip(), []]
                out.append(cur)
                break
        else:
            if line.startswith("*** Move to: ") and cur:
                cur[1] = line[len("*** Move to: "):].strip()
            elif cur and cur[0] == "add" and line.startswith("+"):
                cur[2].append(line[1:])
    return [(k, p, "\n".join(t)) for k, p, t in out]


def events_for(payload):
    """The neutral events one Codex hook call stands for."""
    ev = payload.get("hook_event_name")
    tool = payload.get("tool_name")
    ti = payload.get("tool_input") or {}
    cwd = payload.get("cwd") or os.getcwd()
    base = {"cwd": cwd, "caller": "unknown"}
    if tool == "Bash":
        when = {"PreToolUse": "before-shell", "PostToolUse": "after-shell"}.get(ev)
        return [dict(base, when=when, command=command_text(ti))] if when else []
    if tool == "apply_patch":
        files = patch_files(command_text(ti) or ti.get("input") or "")
        if ev == "PreToolUse":
            return [dict(base, when="before-write", path=p, content=t) for k, p, t in files if k == "add"]
        if ev == "PostToolUse":
            return [dict(base, when="after-file-change", path=p, change="write" if k == "add" else "edit")
                    for k, p, _ in files if k != "delete"]
    return []


def respond(ev, block, reason, context):
    if ev == "PreToolUse":
        if block:
            return {"hookSpecificOutput": {"hookEventName": ev, "permissionDecision": "deny",
                                           "permissionDecisionReason": reason}}
        return {"hookSpecificOutput": {"hookEventName": ev, "additionalContext": context}} if context else None
    if ev == "PostToolUse":
        out = {}
        if block:
            out.update({"decision": "block", "reason": reason})
        if context:
            out["hookSpecificOutput"] = {"hookEventName": ev, "additionalContext": context}
        return out or None
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    block, reason, contexts = False, "", []
    for event in events_for(payload):
        r = dispatch.dispatch(event, ADAPTER)
        if r.get("context"):
            contexts.append(r["context"])
        if r.get("block"):
            block, reason = True, r.get("reason") or "refused by an imprimatur check"
            break
    out = respond(payload.get("hook_event_name"), block, reason, "\n".join(contexts))
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
