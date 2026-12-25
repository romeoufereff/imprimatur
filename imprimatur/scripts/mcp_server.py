#!/usr/bin/env python3
"""
imprimatur's driver as MCP tools, for any agent that speaks the Model Context Protocol.

    python3 scripts/mcp_server.py        (stdio; an agent's manifest starts it: adapters/*/adapter.json → mcp_servers)

Four tools, each a thin call into bin/imprimatur, so a tool call does exactly what the shell
command does and prints the same text:

    doctor  {deck_dir?}                          is this install ready; which pack is in force
    next    {deck_dir}                           the step that is due, who does it, how, the check
    check   {gate, deck_dir, files?, slides?,    one gate of the pipeline; a failed check is a
             begin?, not_isolated?}               tool error carrying the reasons
    run     {deck_dir, step?, dry_run?}          a step's mechanical commands in order (pipeline.json
                                                 → steps[].run); without a step, the due orchestrator
                                                 steps in a row; a failed command is a tool error
                                                 carrying its last lines and the fix

The server holds no state and writes nothing itself: `check` records its result in
deck-state.json → gates, and `run` writes what the step's own commands write (the assembled deck,
the motion plan, their gates). Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout
(MCP stdio). Standard library only.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
VERSION = "2025-06-18"
TIMEOUT = 900
RUN_TIMEOUT = 5400               # a run is several commands; the motion gate alone may take an hour (gates.py)

sys.path.insert(0, HERE)
try:
    import gates  # noqa: E402
    GATES = list(gates.GATES)
except Exception:                       # the server must start even if the engine cannot load
    GATES = ["plan", "art", "slide", "chunk", "deck", "audits", "assembly", "motion", "review", "export"]


try:                                    # the steps `imprimatur run` takes, in pipeline order
    with open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8") as _f:
        _pipe = json.load(_f)
    STEPS = [(str(s["id"]), bool(s.get("run"))) for s in _pipe["steps"] + [x for f in (_pipe.get("flows") or {}).values() for x in f["steps"]]]
except (OSError, ValueError, KeyError, TypeError):
    STEPS = []


def _plugin_version():
    try:
        with open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8") as f:
            return json.load(f)["plugin"]["version"]
    except (OSError, ValueError, KeyError):
        return "0"


DECK = {"type": "string", "description": "the deck folder (absolute path)"}
TOOLS = [
    {"name": "doctor",
     "description": "Is this imprimatur install ready (Python packages, browser, pack, fonts), and "
                    "which design-system pack is in force for the deck. Run it first in a new environment.",
     "inputSchema": {"type": "object", "properties": {"deck_dir": DECK}}},
    {"name": "next",
     "description": "The pipeline step that is due for this deck: what to do, which role does it, "
                    "the inputs and outputs, and the check to run afterwards. Run it at every point "
                    "until it says DONE.",
     "inputSchema": {"type": "object", "properties": {"deck_dir": DECK}, "required": ["deck_dir"]}},
    {"name": "check",
     "description": "Run one gate of the pipeline and record the result in deck-state.json. A gate "
                    "that fails returns an error with the reasons; fix them and run it again.",
     "inputSchema": {"type": "object", "properties": {
         "gate": {"type": "string", "enum": GATES},
         "deck_dir": DECK,
         "files": {"type": "array", "items": {"type": "string"}, "description": "slide files (slide, chunk)"},
         "slides": {"type": "string", "description": "slide numbers from the plan, e.g. 6-10 (chunk)"},
         "begin": {"type": "boolean", "description": "audits: record the start"},
         "not_isolated": {"type": "boolean", "description": "the blind pass ran without a fresh agent"}},
         "required": ["gate", "deck_dir"]}},
    {"name": "run",
     "description": "Run a pipeline step's mechanical commands in order and stop at the first failure, which "
                    "returns an error with the reasons and the fix. Without a step: the due orchestrator "
                    "steps in a row, until one needs an agent or the user. Ends with the step now due.",
     "inputSchema": {"type": "object", "properties": {
         "deck_dir": DECK,
         "step": dict({"type": "string", "description": "a step id; steps with commands: "
                       + ", ".join(i for i, has in STEPS if has)}, **({"enum": [i for i, _ in STEPS]} if STEPS else {})),
         "dry_run": {"type": "boolean", "description": "list the commands, run nothing"}},
         "required": ["deck_dir"]}},
]


def argv_for(name, args):
    if name == "doctor":
        out = ["doctor"]
        if args.get("deck_dir"):
            out += ["--deck-dir", str(args["deck_dir"])]
        return out
    if name == "next":
        return ["next", "--deck-dir", str(args["deck_dir"])]
    if name == "check":
        gate = str(args["gate"])
        if gate not in GATES:
            raise ValueError(f"unknown gate {gate!r}; one of {', '.join(GATES)}")
        out = ["check", gate, "--deck-dir", str(args["deck_dir"])]
        if args.get("files"):
            out += ["--files"] + [str(f) for f in args["files"]]
        if args.get("slides"):
            out += ["--slides", str(args["slides"])]
        if args.get("begin"):
            out.append("--begin")
        if args.get("not_isolated"):
            out.append("--not-isolated")
        return out
    if name == "run":
        out = ["run"]
        if args.get("step"):
            step, known = str(args["step"]), [i for i, _ in STEPS]
            if known and step not in known:
                raise ValueError(f"unknown step {step!r}; one of {', '.join(known)}")
            out.append(step)
        out += ["--deck-dir", str(args["deck_dir"])]
        if args.get("dry_run"):
            out.append("--dry-run")
        return out
    raise ValueError(f"unknown tool {name!r}")


def call_tool(name, args):
    try:
        argv = argv_for(name, args or {})
    except (KeyError, ValueError) as e:
        return {"content": [{"type": "text", "text": f"imprimatur: {e}"}], "isError": True}
    limit = RUN_TIMEOUT if name == "run" else TIMEOUT
    try:
        p = subprocess.run([sys.executable, CLI] + argv, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return {"content": [{"type": "text", "text": f"imprimatur {' '.join(argv)}: timed out after {limit} s"}], "isError": True}
    text = (p.stdout or "") + (("\n" + p.stderr) if (p.stderr or "").strip() else "")
    return {"content": [{"type": "text", "text": text.strip() or f"exit {p.returncode}"}],
            "isError": p.returncode != 0}


def handle(msg):
    """The response to one JSON-RPC message, or None for a notification."""
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None
    if method == "initialize":
        asked = (msg.get("params") or {}).get("protocolVersion")
        result = {"protocolVersion": asked or VERSION,
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "imprimatur", "version": _plugin_version()}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = msg.get("params") or {}
        if params.get("name") not in {t["name"] for t in TOOLS}:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": f"unknown tool {params.get('name')!r}"}}
        result = call_tool(params["name"], params.get("arguments") or {})
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = handle(msg) if isinstance(msg, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
