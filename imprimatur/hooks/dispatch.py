#!/usr/bin/env python3
"""
The early checks for an agent whose hooks do not speak Claude Code's hook payload.

    echo '<event JSON>' | python3 hooks/dispatch.py [--adapter NAME]

The hook scripts beside this file read Claude Code's payload and answer in its shape (Codex's
hooks share that shape). Another agent's adapter (a TypeScript extension, a translator script)
describes what happened in neutral terms instead, and this script runs every binding in
pipeline.json → hooks that applies, feeds each script the payload it already reads, and turns
the answers back into one neutral result. One place decides which check runs when, for every
agent: pipeline.json.

Event (JSON on stdin):

    when      before-shell | before-read | before-write | after-file-change | after-shell |
              role-start | role-stop                       (pipeline.json's neutral events)
    command   the shell command                            (before-shell, after-shell)
    exit_code the command's exit status, when known        (after-shell)
    path      the file read or written; relative to cwd    (before-read, before-write,
                                                            after-file-change)
    content   the text being written                       (before-write)
    offset, limit   a ranged read                          (before-read)
    change    "write" (a new or whole file) or "edit"      (after-file-change; default write)
    caller    "main" (the session running the pipeline), "role" (inside a role), or
              "unknown"; a binding marked `needs_caller` runs only when it is known
    role      the role's name when caller is "role" (blind-crit, deck-designer, …)
    cwd       the working directory

Result (JSON on stdout, always exit 0):

    {"block": bool, "reason": str, "context": str, "ran": [scripts]}

`block` means refuse the tool call (before-*) or hand the reason back as feedback (after-*,
role-stop). `context` is text for the model: a static verdict, an export summary. Like the hooks
it runs, this fails open: an unreadable event, a script that crashes or times out, gives an
empty result.

--adapter NAME reads adapters/NAME/adapter.json → "dispatch": `events` (the neutral events that
agent can report; others are ignored) and `skip` (script → why it cannot run there).
"""
import argparse
import fnmatch
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
TIMEOUT = 300           # the designer's stop gate runs qa.py on a chunk
ROLE_PREFIX = "imprimatur:"

# The payload the hook scripts read: Claude Code's tool and event names (Codex uses the same).
TOOL = {"before-shell": "Bash", "after-shell": "Bash", "before-read": "Read",
        "before-write": "Write"}
EVENT = {"before-shell": "PreToolUse", "before-read": "PreToolUse", "before-write": "PreToolUse",
         "after-file-change": "PostToolUse", "after-shell": "PostToolUse",
         "role-start": "SubagentStart", "role-stop": "SubagentStop"}


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def adapter_hooks(name, root=PLUGIN):
    if not name:
        return None
    a = load_json(os.path.join(root, "adapters", name, "adapter.json")) or {}
    return a.get("dispatch") or {}


def path_matches(path, patterns):
    base = os.path.basename(path)
    for p in patterns:
        if fnmatch.fnmatch(path, p) or (p.startswith("**/") and fnmatch.fnmatch(base, p[3:])):
            return True
    return False


def bindings(event, pipeline, hooks_cfg=None):
    """The pipeline.json bindings that apply to this event, in manifest order."""
    when = event.get("when")
    if hooks_cfg is not None and when not in hooks_cfg.get("events", []):
        return []
    skip = (hooks_cfg or {}).get("skip", {})
    out = []
    for h in pipeline.get("hooks", []):
        if h.get("when") != when or h["script"] in skip:
            continue
        if h.get("needs_caller") and event.get("caller") not in ("main", "role"):
            continue
        if "paths" in h and not path_matches(event.get("path") or "", h["paths"]):
            continue
        if "command_contains" in h and not any(c in (event.get("command") or "")
                                               for c in h["command_contains"]):
            continue
        roles = h.get("roles")
        if roles not in (None, "*") and event.get("role") not in roles:
            continue
        out.append(h)
    return out


def payload_for(event):
    """The payload a hook script reads for this event."""
    when = event["when"]
    cwd = event.get("cwd") or os.getcwd()
    p = {"hook_event_name": EVENT.get(when, ""), "cwd": cwd}
    if event.get("caller") == "role":
        p["agent_type"] = ROLE_PREFIX + (event.get("role") or "role")
    if when in ("before-shell", "after-shell"):
        p["tool_name"] = "Bash"
        p["tool_input"] = {"command": event.get("command") or ""}
        if when == "after-shell" and event.get("exit_code") is not None:
            p["tool_response"] = {"exit_code": event["exit_code"]}
    elif when in ("before-read", "before-write", "after-file-change"):
        path = event.get("path") or ""
        if path and not os.path.isabs(path):
            path = os.path.join(cwd, path)
        ti = {"file_path": path}
        if when == "before-read":
            for k in ("offset", "limit"):
                if event.get(k) is not None:
                    ti[k] = event[k]
        if when == "before-write":
            ti["content"] = event.get("content") or ""
        p["tool_input"] = ti
        p["tool_name"] = (TOOL.get(when) if when != "after-file-change" else
                          "Edit" if event.get("change") == "edit" else "Write")
    else:                                               # role-start, role-stop
        p.update({k: v for k, v in (event.get("extra") or {}).items()})
    return p


def answer(proc):
    """(block, reason, context) from one script's exit status, stdout and stderr."""
    if proc.returncode == 2:
        return True, (proc.stderr or "").strip(), ""
    try:
        d = json.loads(proc.stdout) if (proc.stdout or "").strip() else {}
    except ValueError:
        return False, "", ""
    if not isinstance(d, dict):
        return False, "", ""
    hso = d.get("hookSpecificOutput") or {}
    if hso.get("permissionDecision") == "deny":
        return True, str(hso.get("permissionDecisionReason") or ""), ""
    if d.get("decision") == "block":
        return True, str(d.get("reason") or ""), str(hso.get("additionalContext") or "")
    return False, "", str(hso.get("additionalContext") or d.get("systemMessage") or "")


def dispatch(event, adapter=None, root=PLUGIN):
    result = {"block": False, "reason": "", "context": "", "ran": []}
    pipeline = load_json(os.path.join(root, "pipeline.json"))
    if not isinstance(event, dict) or not pipeline:
        return result
    contexts = []
    payload = json.dumps(payload_for(event))
    for h in bindings(event, pipeline, adapter_hooks(adapter, root)):
        script = os.path.join(root, h["script"])
        try:
            proc = subprocess.run([sys.executable, script], input=payload, capture_output=True,
                                  text=True, timeout=TIMEOUT, cwd=event.get("cwd") or None)
        except (OSError, subprocess.TimeoutExpired):
            continue
        result["ran"].append(h["script"])
        block, reason, context = answer(proc)
        if context:
            contexts.append(context)
        if block:
            result["block"], result["reason"] = True, reason
            break
    result["context"] = "\n".join(contexts)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--adapter")
    a = ap.parse_args(argv)
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = None
    print(json.dumps(dispatch(event, a.adapter)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
