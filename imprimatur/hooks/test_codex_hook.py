#!/usr/bin/env python3
"""The Codex adapter's contract, written from Codex 0.174's hooks reference and from what Codex
was measured to load (its app server's hooks/list and `codex mcp list`, 2026-12-08).

  - the manifest: .codex-plugin/plugin.json names `./hooks/codex-hooks.json` (with the ./: without
    it Codex loads the Claude Code hooks.json instead) and the MCP file; no root plugin.json, which
    Codex reads first, as a manifest with no hooks; the MCP server starts by a relative path from
    cwd "." (Codex expands no variable there)
  - hooks/codex-hooks.json: only events Codex has and the translator handles (PreToolUse,
    PostToolUse), matchers that select its canonical tool names (`Bash`, `apply_patch`), one
    command that exists, a timeout in seconds
  - input as Codex sends it: `tool_name` Bash with `tool_input.command` (a string, or an argv
    list); `apply_patch` with the patch text in `tool_input.command`
  - output as Codex reads it: a refusal is hookSpecificOutput.permissionDecision "deny" with a
    reason; context is hookSpecificOutput.additionalContext with hookEventName; nothing to say
    is no output and exit 0; never a field Codex marks as failed for PreToolUse
    (`continue`, `stopReason`, `suppressOutput`, `ask`)
  - the patch parser: add, update, delete, move
  - a slide added by apply_patch comes back with its STATIC verdict (ACME pack)

Usage: python3 hooks/test_codex_hook.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
HOOK = os.path.join(HERE, "codex_hook.py")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PLUGIN, "conformance"))
import codex_hook  # noqa: E402
import conformance_lib as lib  # noqa: E402

CODEX_EVENTS = {"SessionStart", "SessionEnd", "SubagentStart", "SubagentStop", "PreToolUse", "PermissionRequest",
                "PostToolUse", "PreModelRequest", "PostModelRequest", "PreCompact", "PostCompact",
                "UserPromptSubmit", "Stop", "Interrupt"}
HANDLER_FIELDS = {"type", "command", "timeout", "statusMessage", "additionalContextLimit", "commandWindows", "async"}
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def run(payload):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload) if not isinstance(payload, str) else payload,
                       capture_output=True, text=True, timeout=300)
    out = p.stdout.strip()
    return p.returncode, (json.loads(out) if out else None), p.stdout


def pre_bash(cmd, cwd="/"):
    return {"session_id": "s", "transcript_path": None, "cwd": cwd, "hook_event_name": "PreToolUse",
            "model": "m", "turn_id": "t", "tool_name": "Bash", "tool_use_id": "u1", "permission_mode": "default",
            "tool_input": {"command": cmd}}


def patch_payload(event, patch, cwd):
    return {"session_id": "s", "transcript_path": None, "cwd": cwd, "hook_event_name": event, "model": "m",
            "turn_id": "t", "tool_name": "apply_patch", "tool_use_id": "u2", "permission_mode": "default",
            "tool_input": {"command": patch}, **({"tool_response": "Success"} if event == "PostToolUse" else {})}


def deny_shape(out):
    hso = (out or {}).get("hookSpecificOutput") or {}
    return (set(out) == {"hookSpecificOutput"} and hso.get("hookEventName") == "PreToolUse"
            and hso.get("permissionDecision") == "deny" and bool(hso.get("permissionDecisionReason")))


def main():
    # ── the generated config ────────────────────────────────────────────────────────────
    with open(os.path.join(HERE, "codex-hooks.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    with open(os.path.join(PLUGIN, ".codex-plugin", "plugin.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    check(".codex-plugin/plugin.json names the Codex hook file with its ./ (so Codex skips the Claude Code hooks.json)",
          manifest.get("hooks") == "./hooks/codex-hooks.json")
    check("no root plugin.json (Codex would read it first, and an Agent Plugins manifest carries no hooks)",
          not os.path.exists(os.path.join(PLUGIN, "plugin.json")))
    mcp_rel = manifest.get("mcpServers", "")
    with open(os.path.join(PLUGIN, mcp_rel), encoding="utf-8") as f:
        servers = json.load(f).get("mcpServers", {})
    check("the MCP file: servers started by a relative path from the plugin root, no ${...} (Codex expands none there)",
          mcp_rel.startswith("./") and servers
          and all(v.get("cwd") == "." and "${" not in json.dumps(v)
                  and all(os.path.isfile(os.path.join(PLUGIN, a)) for a in v.get("args", []) if a.endswith(".py"))
                  for v in servers.values()), servers)
    events = cfg.get("hooks", {})
    check("only Codex events, only the ones the translator handles",
          set(events) <= CODEX_EVENTS and set(events) <= {"PreToolUse", "PostToolUse"}, sorted(events))
    groups = [g for gs in events.values() for g in gs]
    check("every matcher compiles and selects Bash or apply_patch",
          groups and all(re.fullmatch(g["matcher"], "Bash") or re.fullmatch(g["matcher"], "apply_patch") for g in groups),
          [g["matcher"] for g in groups])
    handlers = [h for g in groups for h in g["hooks"]]
    check("every handler: a command with only documented fields, a timeout in seconds",
          handlers and all(h["type"] == "command" and set(h) <= HANDLER_FIELDS and 0 < h["timeout"] <= 600
                           for h in handlers), handlers)
    cmds = {h["command"] for h in handlers}
    check("one command, the translator, under the plugin root Codex sets",
          cmds == {'python3 "${PLUGIN_ROOT}/hooks/codex_hook.py"'} and os.path.isfile(HOOK), cmds)
    check("no PreToolUse on apply_patch: the only check there must know the caller, which Codex does not say",
          not any(g["matcher"] == "^apply_patch$" for g in events.get("PreToolUse", [])))

    # ── the patch parser ────────────────────────────────────────────────────────────────
    patch = ("*** Begin Patch\n*** Add File: deck/03-new.html\n+<html>\n+<body></body>\n"
             "*** Update File: deck/01-cover.html\n@@\n-a\n+b\n"
             "*** Update File: old.md\n*** Move to: new.md\n@@\n-x\n+y\n"
             "*** Delete File: gone.html\n*** End Patch\n")
    files = codex_hook.patch_files(patch)
    check("patch: add with its text, update, move (new path), delete",
          files == [("add", "deck/03-new.html", "<html>\n<body></body>"), ("update", "deck/01-cover.html", ""),
                    ("update", "new.md", ""), ("delete", "gone.html", "")], files)
    evs = codex_hook.events_for(patch_payload("PostToolUse", patch, "/w"))
    check("after a patch: one file-change event per written file, none for a delete, caller unknown",
          [(e["when"], e["path"], e["change"]) for e in evs] ==
          [("after-file-change", "deck/03-new.html", "write"), ("after-file-change", "deck/01-cover.html", "edit"),
           ("after-file-change", "new.md", "edit")] and all(e["caller"] == "unknown" for e in evs), evs)
    check("a command as an argv list is joined",
          codex_hook.events_for(dict(pre_bash(""), tool_input={"command": ["bash", "-lc", "ls"]}))[0]["command"] == "bash -lc ls")
    check("events it does not handle: none",
          codex_hook.events_for({"hook_event_name": "SubagentStop", "agent_type": "imprimatur-deck-designer"}) == []
          and codex_hook.events_for(dict(pre_bash("ls"), tool_name="mcp__x__y")) == [])

    # ── end to end, as Codex calls it ───────────────────────────────────────────────────
    loop = ('for n in 1 2 3; do python3 scripts/new_slide.py --deck-dir "/d" --template 02-x '
            '--n $n --slug s; done')
    rc, out, raw = run(pre_bash(loop))
    check("a loop over new_slide.py: denied in Codex's shape", rc == 0 and deny_shape(out), raw)
    check("the deny carries no field Codex fails a PreToolUse hook on",
          not ({"continue", "stopReason", "suppressOutput"} & set(out or {}))
          and (out or {}).get("hookSpecificOutput", {}).get("permissionDecision") != "ask")
    rc, out, raw = run(pre_bash("ls -la"))
    check("a plain command: no output, exit 0", rc == 0 and out is None, raw)
    rc, out, raw = run("{not json")
    check("unreadable input: no output, exit 0", rc == 0 and out is None, raw)

    pack = lib.acme_pack()
    if not pack:
        print("SKIP  the slide case: no ACME pack in this checkout")
    else:
        tmp = tempfile.mkdtemp(prefix="imprimatur-codex-")
        try:
            deck = os.path.join(tmp, "deck")
            os.makedirs(deck)
            lib.write_state(deck, pack, runner="subagents")
            src = open(os.path.join(lib.REFERENCE, "01-cover.html"), encoding="utf-8").read()
            with open(os.path.join(deck, "01-cover.html"), "w", encoding="utf-8") as f:
                f.write(src)
            body = "".join("+" + ln + "\n" for ln in src.splitlines())
            p = f"*** Begin Patch\n*** Add File: 01-cover.html\n{body}*** End Patch\n"
            rc, out, raw = run(patch_payload("PreToolUse", p, deck))
            check("PreToolUse apply_patch (not bound, but called anyway): no output", rc == 0 and out is None, raw)
            rc, out, raw = run(patch_payload("PostToolUse", p, deck))
            hso = (out or {}).get("hookSpecificOutput") or {}
            check("a slide added by apply_patch: STATIC verdict as additionalContext (PostToolUse)",
                  rc == 0 and hso.get("hookEventName") == "PostToolUse"
                  and "STATIC PASS 01-cover.html" in hso.get("additionalContext", "")
                  and "decision" not in (out or {}), raw)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
