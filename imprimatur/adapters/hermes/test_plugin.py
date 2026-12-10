#!/usr/bin/env python3
"""The Hermes Agent adapter's contract, written from Hermes Agent v1.0.0 as it was measured with a
scripted model on 2026-12-10 (the payloads and results below are the shapes it sent).

  - the install: the folder holds plugin.yaml and __init__.py; plugin.yaml names the hooks
    register() registers and the pipeline's version; the config fragment links the skills,
    enables the plugin and asks for native pictures, with the placeholder for the plugin's folder
  - input as Hermes sends it: terminal {command, workdir}, read_file {path, offset, limit},
    vision_analyze {image_url}, write_file {path, content}, patch {path, old_string, new_string}
  - who is calling: a session announced by subagent_start is a role, named by its goal's
    `imprimatur role:` line or by the brief it reads first; a task_id starting "sa-" is a role;
    everything else is the main session
  - output as Hermes reads it: a refusal is {"action": "block", "message"}; context is the
    transform_tool_result string: the result with the verdict appended; nothing to say is None
  - the real checks on a scratch deck (ACME pack): the batch loop, the orchestrator's lane, the
    static verdict, the blind critic's lane (its own brief and the renders, nothing else)
  - fails open without Python or the engine, and gives up before Hermes' 30 s limit on a
    pre_tool_call hook, past which Hermes blocks the tool
  - `imprimatur next` speaks this adapter's words when HERMES_AGENT is set, and always once the
    plugin has named itself

Usage: python3 adapters/hermes/test_plugin.py
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(HERE))
FOLDER = os.path.join(HERE, "plugin")
sys.path.insert(0, os.path.join(PLUGIN, "conformance"))
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
import build_adapters  # noqa: E402
import conformance_lib as lib  # noqa: E402
import process  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def load():
    spec = importlib.util.spec_from_file_location("hermes_imprimatur", os.path.join(FOLDER, "__init__.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Ctx:
    def __init__(self):
        self.hooks = {}

    def register_hook(self, name, fn):
        self.hooks[name] = fn


def call(hook, tool, args, session="main-1", task="local-abc", call_id="c1", **more):
    """A hook as Hermes calls it: keyword arguments, more of them than the hook reads."""
    return hook(tool_name=tool, args=args, session_id=session, task_id=task, tool_call_id=call_id,
                turn_id="t", api_request_id="r", conversation_id="v", telemetry_schema_version="x", **more)


def blocked(out, text):
    return isinstance(out, dict) and set(out) == {"action", "message"} and out["action"] == "block" \
        and text in out["message"]


def main():
    mod = load()
    ctx = Ctx()
    mod.register(ctx)
    pre = ctx.hooks["pre_tool_call"]
    after = ctx.hooks["transform_tool_result"]
    start = ctx.hooks["subagent_start"]
    pipe = json.load(open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8"))
    adapter = json.load(open(os.path.join(HERE, "adapter.json"), encoding="utf-8"))

    # ── the install ─────────────────────────────────────────────────────────────────────
    manifest = open(os.path.join(FOLDER, "plugin.yaml"), encoding="utf-8").read()
    provided = [ln.strip()[2:] for ln in manifest.split("provides_hooks:")[1].splitlines() if ln.startswith("  - ")]
    check("plugin.yaml names exactly the hooks register() registers",
          sorted(provided) == sorted(ctx.hooks), (provided, sorted(ctx.hooks)))
    check("plugin.yaml carries the pipeline's name and version",
          f"name: {pipe['plugin']['name']}\n" in manifest
          and f"version: \"{pipe['plugin']['version']}\"" in manifest, manifest)
    cfg = open(os.path.join(PLUGIN, adapter["config_file"]), encoding="utf-8").read()
    body = "\n".join(ln for ln in cfg.splitlines() if not ln.startswith("#"))
    check("the config fragment: the skills folder (by the placeholder), the plugin enabled, native pictures",
          '"${IMPRIMATUR_ROOT}/skills"' in body and "- imprimatur" in body and "image_input_mode: native" in body
          and "hooks_auto_accept" not in body, body)
    cap = re.search(r"^delegation:\n  oneshot_max_children: (\d+)$", body, re.M)
    check("it lets a one-shot run start enough subagents for a deck (Hermes' default is 2), still bounded",
          cap and 20 <= int(cap.group(1)) <= 100, body)
    check("the fragment grants nothing: no approval, consent or auto-accept setting",
          not any(w in body for w in ("approvals", "auto_accept", "yolo", "auto_approve")), body)
    check("the plugin finds the engine from its own folder, through a link too",
          os.path.realpath(mod.root()) == os.path.realpath(PLUGIN), mod.root())

    # ── what Hermes sends → neutral events ──────────────────────────────────────────────
    ev = mod.before_events("terminal", {"command": "ls", "workdir": "/w"}, "main-1", "local-a")
    check("terminal → before-shell with its command and workdir, from the main session",
          [(e["when"], e["command"], e["cwd"], e["caller"]) for e in ev] == [("before-shell", "ls", "/w", "main")], ev)
    ev = mod.before_events("read_file", {"path": "/w/a.html", "offset": 2, "limit": 5}, "main-1", "local-a")
    check("read_file → before-read with its range",
          [(e["when"], e["path"], e["offset"], e["limit"]) for e in ev] == [("before-read", "/w/a.html", 2, 5)], ev)
    ev = mod.before_events("vision_analyze", {"image_url": "file:///w/01.png"}, "main-1", "local-a")
    check("vision_analyze of a local file → before-read of that file",
          [(e["when"], e["path"]) for e in ev] == [("before-read", "/w/01.png")], ev)
    check("a picture from the web: no event",
          mod.before_events("vision_analyze", {"image_url": "https://x/a.png"}, "main-1", "local-a") == [])
    ev = mod.before_events("write_file", {"path": "/w/n.html", "content": "x"}, "main-1", "local-a")
    check("write_file → before-write with the text",
          [(e["when"], e["path"], e["content"]) for e in ev] == [("before-write", "/w/n.html", "x")], ev)
    check("a targeted patch: no before-write (an edit is not a new file)",
          mod.before_events("patch", {"path": "/w/n.html", "old_string": "a", "new_string": "b"}, "main-1", "l") == [])
    ev = mod.before_events("patch", {"patch": "*** Begin Patch\n*** Add File: /w/3.html\n+<a>\n*** Update File: /w/4.html\n+b\n*** End Patch\n"},
                           "main-1", "l")
    check("a multi-file patch: before-write for the file it adds",
          [(e["path"], e["content"]) for e in ev] == [("/w/3.html", "<a>")], ev)
    check("tools with no check: no event",
          mod.before_events("web_search", {"query": "x"}, "main-1", "l") == []
          and mod.after_events("read_file", {"path": "/w/a"}, "{}", "main-1", "l") == [])
    res = json.dumps({"bytes_written": 1, "resolved_path": "/w/n.html", "files_modified": ["/w/n.html"]})
    ev = mod.after_events("write_file", {"path": "n.html"}, res + "\nanother plugin's line", "main-1", "l")
    check("after write_file: after-file-change on the path Hermes says it wrote",
          [(e["when"], e["path"], e["change"]) for e in ev] == [("after-file-change", "/w/n.html", "write")], ev)
    check("after a failed patch: nothing",
          mod.after_events("patch", {"path": "/w/n.html"}, json.dumps({"error": "no match"}), "main-1", "l") == [])
    ev = mod.after_events("terminal", {"command": "ls"}, json.dumps({"output": "", "exit_code": 3}), "main-1", "l")
    check("after terminal: after-shell with the exit code",
          [(e["when"], e["command"], e["exit_code"]) for e in ev] == [("after-shell", "ls", 3)], ev)

    # ── who is calling ──────────────────────────────────────────────────────────────────
    check("a session nobody announced is the main one", mod.caller("main-1", "local-a") == {"caller": "main"})
    start(child_session_id="kid-1", child_goal="imprimatur role: deck-designer\nbuild slides 1-5",
          parent_session_id="main-1", child_role="leaf", child_subagent_id="sa-0-x")
    check("a role named in the goal", mod.caller("kid-1", "sa-0-x") == {"caller": "role", "role": "deck-designer"})
    start(child_session_id="kid-2", child_goal="judge the renders")
    check("a role not named: still a role, not the main session",
          mod.caller("kid-2", "sa-1-x") == {"caller": "role", "role": "role"})
    mod.before_events("read_file", {"path": os.path.join(PLUGIN, "roles", "blind-crit.md")}, "kid-2", "sa-1-x")
    check("then named by the brief it reads first", mod.caller("kid-2", "sa-1-x")["role"] == "blind-crit")
    check("a subagent's task id marks a role even if its start was missed",
          mod.caller("unseen", "sa-3-abc")["caller"] == "role")

    # ── the real checks ─────────────────────────────────────────────────────────────────
    loop = ('for n in 1 2 3; do python3 scripts/new_slide.py --deck-dir "/d" --template 02-x '
            '--n $n --slug s; done')
    out = call(pre, "terminal", {"command": loop})
    check("a loop over new_slide.py: blocked in Hermes' shape", blocked(out, "new_slide.py"), out)
    check("a plain command: nothing", call(pre, "terminal", {"command": "ls -la"}) is None)

    pack = lib.acme_pack()
    if not pack:
        print("SKIP  the deck cases: no ACME pack in this checkout")
    else:
        tmp = tempfile.mkdtemp(prefix="imprimatur-hermes-")
        try:
            deck = os.path.join(tmp, "deck")
            os.makedirs(os.path.join(deck, "blind", "r1"))
            lib.write_state(deck, pack, runner="subagents")
            slide = os.path.join(deck, "01-cover.html")
            shutil.copy2(os.path.join(lib.REFERENCE, "01-cover.html"), slide)
            render = os.path.join(deck, "blind", "r1", "01-cover.png")
            open(render, "wb").close()
            write = {"path": os.path.join(deck, "02-new.html"), "content": "<html></html>"}
            out = call(pre, "write_file", write)
            check("the main session writing a slide: blocked (orchestrator lane)", blocked(out, "orchestrator lane"), out)
            out = call(pre, "vision_analyze", {"image_url": render})
            check("the main session looking at a render: blocked", blocked(out, "slide render"), out)
            out = call(pre, "write_file", write, session="kid-1", task="sa-0-x")
            check("the designer writing the same slide: allowed", out is None, out)
            wrote = json.dumps({"bytes_written": 9, "resolved_path": slide, "files_modified": [slide]})
            out = call(after, "write_file", {"path": slide}, session="kid-1", task="sa-0-x", result=wrote)
            check("after the write: the result the model reads ends with the STATIC verdict",
                  isinstance(out, str) and out.startswith(wrote) and "STATIC PASS 01-cover.html" in out, out)
            brief = os.path.join(PLUGIN, "roles", "blind-crit.md")
            check("the blind critic reads its own brief",
                  call(pre, "read_file", {"path": brief}, session="kid-2", task="sa-1-x") is None)
            check("and the render", call(pre, "vision_analyze", {"image_url": render}, session="kid-2", task="sa-1-x") is None)
            out = call(pre, "read_file", {"path": slide}, session="kid-2", task="sa-1-x")
            check("but not the slide's HTML (blind lane)", blocked(out, "blind lane"), out)
            out = call(pre, "read_file", {"path": os.path.join(PLUGIN, "roles", "deck-designer.md")},
                       session="kid-2", task="sa-1-x")
            check("nor another role's brief", blocked(out, "blind lane"), out)
            check("a read result is left as it is",
                  call(after, "read_file", {"path": slide}, result="{}") is None)

            # ── failing open ────────────────────────────────────────────────────────────
            for var, value, what in (("IMPRIMATUR_PYTHON", "/nonexistent/python", "no Python"),
                                     ("IMPRIMATUR_ROOT", tmp, "no engine")):
                os.environ[var] = value
                try:
                    out = call(pre, "write_file", write)
                    check(f"{what}: the call goes through", out is None, out)
                finally:
                    del os.environ[var]
            slow = os.path.join(tmp, "slow.sh")
            with open(slow, "w") as f:
                f.write("#!/bin/sh\nexec sleep 20\n")
            os.chmod(slow, 0o755)
            os.environ["IMPRIMATUR_PYTHON"], keep = slow, mod.BUDGET
            mod.BUDGET = 0.5
            try:
                t = time.monotonic()
                out = call(pre, "terminal", {"command": loop})
                check("a check that hangs is given up on, and the call goes through",
                      out is None and time.monotonic() - t < 10, (out, time.monotonic() - t))
            finally:
                mod.BUDGET = keep
                del os.environ["IMPRIMATUR_PYTHON"]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    check("the budget stays under Hermes' 30 s limit, past which it blocks the tool", 0 < mod.BUDGET < 30)

    # ── detection and wording ───────────────────────────────────────────────────────────
    saved = dict(os.environ)
    try:
        for _name, _folder, other in build_adapters.adapters(PLUGIN):
            d = other.get("detect") or {}
            for k in list(d.get("env", [])) + list(d.get("env_equals", {})):
                os.environ.pop(k, None)
        os.environ["HERMES_AGENT"] = "true"
        found = process.adapter_here()
        check("HERMES_AGENT set (no plugin): `next` uses this adapter",
              (found or {}).get("agent") == adapter["agent"], found and found.get("agent"))
        text = process.how(type("D", (), {"runner": "subagents"})(), {"roles": ["blind-crit"]}, found)
        check("its words: delegate_task, the role line the plugin reads, vision_analyze for pictures",
              "delegate_task" in text and "imprimatur role: <role>" in text and "vision_analyze" in text, text)
        for _name, _folder, other in build_adapters.adapters(PLUGIN):
            for k in (other.get("detect") or {}).get("env", []):
                os.environ.setdefault(k, "1")         # every other agent's variable, inherited
        load().register(Ctx())
        check("with the plugin loaded: this adapter, whatever agent's shell Hermes was started from",
              (process.adapter_here() or {}).get("agent") == adapter["agent"])
        os.environ["IMPRIMATUR_AGENT"] = "pi"
        check("an agent that names itself wins over the inherited HERMES_AGENT",
              (process.adapter_here() or {}).get("agent") != adapter["agent"])
    finally:
        os.environ.clear()
        os.environ.update(saved)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
