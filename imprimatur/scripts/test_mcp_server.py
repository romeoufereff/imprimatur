#!/usr/bin/env python3
"""scripts/mcp_server.py over its real transport (newline-delimited JSON-RPC on stdio).

  - initialize answers the client's protocol version with the tools capability and the plugin's
    version; a notification gets no reply; ping answers
  - tools/list: doctor, next, check, run, each with an object input schema; check's gate enum is
    gates.py's list, run's step enum is pipeline.json's steps
  - tools/call next on a fresh deck folder prints what `imprimatur next` prints; check on a deck
    with no plan is an error result carrying the reason (isError, not a protocol error)
  - tools/call run prints what `imprimatur run` prints: a step that passes is no error, --dry-run
    lists the commands and records nothing, a step whose command fails is an error result with
    the failed command, its reasons and the fix, and an unknown step names the steps
  - an unknown tool, an unknown method and a line that is not JSON are protocol errors with the
    right codes, and the server keeps serving after them
  - every MCP server an adapter declares (adapter.json → mcp_servers), started the way its agent
    starts it (a ${...} plugin-root variable filled in, cwd taken from the plugin root), answers
    initialize as this server

Usage: python3 scripts/test_mcp_server.py
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
SERVER = os.path.join(HERE, "mcp_server.py")
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def session(lines):
    """Send the lines in one session; the replies, in order."""
    p = subprocess.run([sys.executable, SERVER], input="".join(l + "\n" for l in lines),
                       capture_output=True, text=True, timeout=600)
    return [json.loads(l) for l in p.stdout.splitlines() if l.strip()], p.stderr


def req(mid, method, params=None):
    m = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        m["params"] = params
    return json.dumps(m)


def main():
    declared = []
    for path in sorted(glob.glob(os.path.join(PLUGIN, "adapters", "*", "adapter.json"))):
        with open(path, encoding="utf-8") as f:
            for srv in json.load(f).get("mcp_servers", {}).values():
                declared.append((os.path.basename(os.path.dirname(path)), srv))
    hello = req(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "0"}}) + "\n"
    answers = []
    for name, srv in declared:
        args = [re.sub(r"\$\{\w+\}", PLUGIN.replace("\\", "/"), a) for a in srv.get("args", [])]
        p = subprocess.run([sys.executable if srv["command"].startswith("python") else srv["command"]] + args,
                           input=hello, capture_output=True, text=True, timeout=120,
                           cwd=os.path.normpath(os.path.join(PLUGIN, srv.get("cwd", "."))))
        try:
            answers.append((name, json.loads(p.stdout.splitlines()[0])["result"]["serverInfo"]["name"]))
        except (ValueError, IndexError, KeyError):
            answers.append((name, p.stdout + p.stderr))
    check("every MCP server an adapter declares starts as its agent starts it and answers initialize",
          declared and all(a == "imprimatur" for _n, a in answers), answers)

    deck = tempfile.mkdtemp(prefix="imprimatur-mcp-")
    try:
        replies, err = session([
            req(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "0"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            req(2, "ping"),
            req(3, "tools/list"),
            req(4, "tools/call", {"name": "next", "arguments": {"deck_dir": deck}}),
            req(5, "tools/call", {"name": "check", "arguments": {"gate": "plan", "deck_dir": deck}}),
            req(6, "tools/call", {"name": "nope", "arguments": {}}),
            req(7, "resources/list"),
            "this is not json",
            req(8, "tools/call", {"name": "check", "arguments": {"gate": "nope", "deck_dir": deck}}),
            req(9, "ping"),
        ])
        by = {r.get("id"): r for r in replies}
        with open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8") as f:
            pipe = json.load(f)
        steps = pipe["steps"] + [s for flow in pipe["flows"].values() for s in flow["steps"]]
        init = by.get(1, {}).get("result", {})
        with open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8") as f:
            version = json.load(f)["plugin"]["version"]
        check("initialize: the client's protocol version, the tools capability, the plugin's version",
              init.get("protocolVersion") == "2025-06-18" and "tools" in init.get("capabilities", {})
              and init.get("serverInfo") == {"name": "imprimatur", "version": version}, init)
        check("a notification gets no reply; ping answers {}",
              len([r for r in replies if r.get("id") is None and "error" not in r]) == 0 and by.get(2, {}).get("result") == {},
              replies[:3])
        tools = {t["name"]: t for t in by.get(3, {}).get("result", {}).get("tools", [])}
        check("tools/list: doctor, next, check, run with object schemas",
              set(tools) == {"doctor", "next", "check", "run"}
              and all(t["inputSchema"]["type"] == "object" and t["description"] for t in tools.values()), sorted(tools))
        check("check's gate enum is the gates the engine runs",
              tools.get("check", {}).get("inputSchema", {}).get("properties", {}).get("gate", {}).get("enum") == list(gates.GATES))
        check("run's step enum is the pipeline's steps, in order; only the deck is required",
              tools.get("run", {}).get("inputSchema", {}).get("properties", {}).get("step", {}).get("enum") == [s["id"] for s in steps]
              and tools["run"]["inputSchema"]["required"] == ["deck_dir"], tools.get("run"))
        want = subprocess.run([sys.executable, CLI, "next", "--deck-dir", deck], capture_output=True, text=True).stdout.strip()
        got = by.get(4, {}).get("result", {})
        check("next: the same text as `imprimatur next`, not an error",
              got.get("isError") is False and got.get("content", [{}])[0].get("text") == want, (got, want))
        got = by.get(5, {}).get("result", {})
        check("check plan on an empty deck: an error result with the reason",
              got.get("isError") is True and got.get("content", [{}])[0].get("text"), got)
        check("an unknown tool: -32602", by.get(6, {}).get("error", {}).get("code") == -32602, by.get(6))
        check("an unknown method: -32601", by.get(7, {}).get("error", {}).get("code") == -32601, by.get(7))
        check("a line that is not JSON: -32700, and the server keeps serving",
              any(r.get("error", {}).get("code") == -32700 for r in replies) and by.get(9, {}).get("result") == {}, replies[-3:])
        got = by.get(8, {}).get("result", {})
        check("an unknown gate: an error result naming the gates", got.get("isError") and "plan" in got["content"][0]["text"], got)

        # run: a scratch deck with an outline and no plan — step 3's command passes, step 4a's fails
        with open(os.path.join(deck, "narrative-outline.md"), "w", encoding="utf-8") as f:
            f.write("# Outline\n\n## SLIDE 1: The order leaves at six\nMessage: \"The order leaves at six\"\n")
        before = sorted(os.listdir(deck))
        call = lambda mid, **kw: req(mid, "tools/call", {"name": "run", "arguments": dict(kw, deck_dir=deck)})
        replies, err = session([call(1, step="7", dry_run=True)])
        dry, after = replies[0].get("result", {}), sorted(os.listdir(deck))
        said = lambda r: (r.get("content") or [{}])[0].get("text", "")
        cli = lambda *a: subprocess.run([sys.executable, CLI, "run", *a, "--deck-dir", deck], capture_output=True, text=True).stdout.strip()
        want7 = [i for i in next(s for s in steps if s["id"] == "7")["run"] if isinstance(i, str)]
        check("run with dry_run: the step's commands as `imprimatur run --dry-run` lists them, nothing run or recorded",
              dry.get("isError") is False and said(dry) == cli("7", "--dry-run") and all(f"imprimatur {c}" in said(dry) for c in want7)
              and after == before, (dry, before, after))
        replies, err = session([call(1, step="3"), call(2, step="4a"), call(3, step="99")])
        by = {r.get("id"): r.get("result", {}) for r in replies}
        check("run 3: the command that passes is no error, and its output comes back",
              by[1].get("isError") is False and "ok    imprimatur outline --titles" in said(by[1]) and "The order leaves at six" in said(by[1]), by[1])
        check("run 4a without a plan: an error result with the failed command, its reasons and the fix",
              by[2].get("isError") is True and "FAIL  imprimatur check plan" in said(by[2]) and "fix:" in said(by[2])
              and said(by[2]) == cli("4a"), by[2])
        check("an unknown step: an error result naming the steps", by[3].get("isError") is True and "4art" in said(by[3]), by[3])
    finally:
        import shutil
        shutil.rmtree(deck, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
