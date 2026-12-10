#!/usr/bin/env python3
"""The Pi / oh-my-pi extension's contract, written from their docs (Pi 1.8.0 docs/extensions.md
and docs/packages.md; oh-my-pi 19.4.8 extension-authoring and plugins, 2026-12-08).

The real extension.ts runs under a stand-in host (contract_harness.mjs, Node with type
stripping), so this checks what the hosts will call and read back:

  - the default export registers `tool_call` and `tool_result`, and names the agent it runs in
    (IMPRIMATUR_AGENT: "omp" when the API carries `zod`, else "pi")
  - tool_call: bash { command }, read { path, offset, limit }, write { path, content }; a refusal
    is { block: true, reason }; anything else returns nothing
  - tool_result: write/edit and bash; a verdict comes back as { content: [...the tool's content,
    { type: "text", text }] }; an errored tool result is left alone
  - oh-my-pi's ctx.agent: "main" is the orchestrator, "sub" a role by its name, missing unknown
  - fails open: no Python, a handler never throws
  - package.json: a Pi package whose `pi` entry names this extension and the skills folder

Usage: python3 adapters/pi/test_extension.py   (SKIP without Node 22.6+; ACME cases SKIP without ACME)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(HERE))
HARNESS = os.path.join(HERE, "contract_harness.mjs")
sys.path.insert(0, os.path.join(PLUGIN, "conformance"))
import conformance_lib as lib  # noqa: E402

LOOP = ('for n in 1 2 3; do python3 scripts/new_slide.py --deck-dir "/d" --template 02-x '
        '--n $n --slug s; done')
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def node_ok():
    try:
        v = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    m = re.match(r"v(\d+)\.(\d+)", v)
    return v if m and (int(m.group(1)), int(m.group(2))) >= (22, 6) else None


def harness(host, cases, env_extra=None):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(cases, f)
    env = dict(os.environ, **(env_extra or {}))
    env.pop("IMPRIMATUR_AGENT", None)
    try:
        p = subprocess.run(["node", "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON",
                            "--disable-warning=ExperimentalWarning", HARNESS, host, f.name],
                           capture_output=True, text=True, timeout=600, env=env)
    finally:
        os.unlink(f.name)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"error": p.stdout + p.stderr}


def call(tool, inp, ctx):
    return {"event": "tool_call", "payload": {"toolName": tool, "toolCallId": "c1", "input": inp}, "ctx": ctx}


def result(tool, inp, ctx, is_error=False):
    return {"event": "tool_result", "payload": {"toolName": tool, "toolCallId": "c1", "input": inp, "isError": is_error,
                                                "content": [{"type": "text", "text": "ok"}]}, "ctx": ctx}


def main():
    with open(os.path.join(PLUGIN, "package.json"), encoding="utf-8") as f:
        pkg = json.load(f)
    pi = pkg.get("pi", {})
    check("package.json: a Pi package naming this extension and the skills (oh-my-pi reads `omp ?? pi`)",
          pi.get("extensions") == ["./adapters/pi/extension.ts"] and pi.get("skills") == ["./skills"]
          and "omp" not in pkg and "type" not in pkg and "pi-package" in pkg.get("keywords", []), pkg)
    check("every path it names exists", all(os.path.exists(os.path.join(PLUGIN, p)) for p in pi.get("extensions", []) + pi.get("skills", [])))

    v = node_ok()
    if not v:
        print("SKIP  the extension cases: no Node 22.6+ (TypeScript type stripping)")
        print(f"\n{results.count(True)}/{len(results)} passed")
        return 0 if all(results) else 1

    out = harness("pi", [call("bash", {"command": LOOP}, {"cwd": "/"}),
                         call("bash", {"command": "ls -la"}, {"cwd": "/"}),
                         call("grep", {"pattern": "x"}, {"cwd": "/"})])
    r = out.get("results") or [None] * 3
    check("Pi: registers tool_call and tool_result, names itself pi",
          out.get("handlers") == ["tool_call", "tool_result"] and out.get("agent") == "pi", out)
    check("Pi: a loop over new_slide.py is refused as { block: true, reason }",
          isinstance(r[0], dict) and r[0].get("block") is True and "new_slide" in r[0].get("reason", "")
          and set(r[0]) == {"block", "reason"}, r[0])
    check("Pi: a plain command and an unhooked tool return nothing", r[1] is None and r[2] is None, r[1:])
    out = harness("omp", [call("bash", {"command": "ls"}, {"cwd": "/", "agent": {"kind": "main"}})])
    check("oh-my-pi (the API carries zod): names itself omp", out.get("agent") == "omp", out)
    out = harness("pi", [call("bash", {"command": LOOP}, {"cwd": "/"})], {"IMPRIMATUR_PYTHON": "/no/such/python"})
    check("no Python: fails open, never throws", (out.get("results") or ["x"])[0] is None, out)

    pack = lib.acme_pack()
    if not pack:
        print("SKIP  the deck cases: no ACME pack in this checkout")
    else:
        tmp = tempfile.mkdtemp(prefix="imprimatur-piext-")
        try:
            deck = os.path.join(tmp, "deck")
            os.makedirs(deck)
            lib.write_state(deck, pack, runner="subagents")
            shutil.copy2(os.path.join(lib.REFERENCE, "01-cover.html"), os.path.join(deck, "01-cover.html"))
            seq = os.path.join(tmp, "seq")
            os.makedirs(seq)
            lib.write_state(seq, pack, runner="sequential")
            w = {"path": "02-new.html", "content": "<html></html>"}
            main_ctx, sub_ctx = {"cwd": deck, "agent": {"kind": "main"}}, {"cwd": deck, "agent": {"kind": "sub", "name": "deck-designer"}}
            out = harness("omp", [call("write", w, main_ctx), call("write", w, sub_ctx), call("write", w, {"cwd": deck}),
                                  call("read", {"path": "deck-brief.md"}, {"cwd": deck, "agent": {"kind": "sub", "name": "blind-crit"}}),
                                  result("write", {"path": "01-cover.html", "content": "…"}, sub_ctx),
                                  result("edit", {"path": "01-cover.html"}, sub_ctx, is_error=True)])
            r = out.get("results") or [None] * 6
            check("oh-my-pi: the main session writing a slide in a subagent deck is refused",
                  isinstance(r[0], dict) and r[0].get("block") and "orchestrator lane" in r[0].get("reason", ""), r[0])
            check("oh-my-pi: the designer (ctx.agent sub) may; an unknown caller is not judged", r[1] is None and r[2] is None, r[1:3])
            check("oh-my-pi: the blind critic opening the brief is refused",
                  isinstance(r[3], dict) and "blind lane" in r[3].get("reason", ""), r[3])
            c = (r[4] or {}).get("content") or []
            check("oh-my-pi: a slide written comes back with the tool's content and its STATIC verdict appended",
                  len(c) == 2 and c[0] == {"type": "text", "text": "ok"} and c[1].get("type") == "text"
                  and "STATIC PASS 01-cover.html" in c[1].get("text", ""), r[4])
            check("an errored tool result is left alone", r[5] is None, r[5])
            out = harness("pi", [call("write", w, {"cwd": seq}), result("write", {"path": "01-cover.html"}, {"cwd": deck})])
            r = out.get("results") or [None] * 2
            check("Pi on a sequential deck: the main session writes the slide (no lane)", r[0] is None, r[0])
            check("Pi: the STATIC verdict on a slide written", "STATIC PASS" in json.dumps(r[1]), r[1])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
