#!/usr/bin/env python3
"""session_stats.py on a fixture transcript: split messages counted once, costs and splits right.

The fixture is a main session and one role's transcript, in the agent's own shape (one record
per content block, each repeating the message id and its usage):

  main    m1 (two records: a text block, then a role start of the designer) and m2 (a shell call
          to assemble_deck.py); usage 10 fresh · 100 cache write · 1000 cache read · 50 out on
          m1, 0 · 0 · 2000 · 10 on m2
  role    deck-designer, s1 in three records: 5 · 200 · 0 · 20

Expected: two main turns, not three; m1's usage once (main cost 485 + 250 = 735 units at
fresh ×1, cache write ×1.25, cache read ×0.1, output ×5); the role's turn once (355 units);
by kind: main 67.4 %, deck-designer 32.6 %; by phase: design = m1 + the role, assembly = m2.

Usage:  python3 scripts/telemetry/test_session_stats.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STATS = os.path.join(HERE, "session_stats.py")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def rec(mid, t, block, usage):
    return {"type": "assistant", "timestamp": f"2026-12-18T10:{t}Z",
            "message": {"id": mid, "role": "assistant", "content": [block], "usage": usage}}


def write_fixture(root):
    u1 = {"input_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000, "output_tokens": 50}
    u2 = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 2000, "output_tokens": 10}
    us = {"input_tokens": 5, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 0, "output_tokens": 20}
    main = [
        {"type": "user", "timestamp": "2026-12-18T10:00:00.000Z", "message": {"role": "user", "content": "build a deck"}},
        rec("m1", "01:00.000", {"type": "text", "text": "Starting the designers."}, u1),
        rec("m1", "01:00.500", {"type": "tool_use", "id": "tu1", "name": "Agent",
                                "input": {"subagent_type": "imprimatur:deck-designer", "description": "slides 1-3",
                                          "prompt": "PLUGIN=… chunk 1-3"}}, u1),
        rec("m2", "10:00.000", {"type": "tool_use", "id": "tu2", "name": "Bash",
                                "input": {"command": "python3 scripts/assemble_deck.py --deck-dir D"}}, u2),
    ]
    path = os.path.join(root, "sess.jsonl")
    with open(path, "w") as f:
        f.write("\n".join(json.dumps(r) for r in main) + "\n")
    sub = os.path.join(root, "sess", "subagents")
    os.makedirs(sub)
    role = [rec("s1", "02:00.000", {"type": "text", "text": "Boot."}, us),
            rec("s1", "02:00.100", {"type": "tool_use", "id": "a", "name": "Bash",
                                    "input": {"command": "python3 new_slide.py --n 1"}}, us),
            rec("s1", "02:00.200", {"type": "tool_use", "id": "b", "name": "Bash",
                                    "input": {"command": "python3 log_slide.py --n 1"}}, us)]
    with open(os.path.join(sub, "agent-a1.jsonl"), "w") as f:
        f.write("\n".join(json.dumps(r) for r in role) + "\n")
    with open(os.path.join(sub, "agent-a1.meta.json"), "w") as f:
        json.dump({"agentType": "imprimatur:deck-designer", "description": "slides 1-3"}, f)
    return path


def main():
    tmp = tempfile.mkdtemp(prefix="session-stats-")
    try:
        path = write_fixture(tmp)
        p = subprocess.run([sys.executable, STATS, path, "--json"], capture_output=True, text=True)
        try:
            out = json.loads(p.stdout)
        except ValueError:
            check("session_stats --json runs on the fixture", False, p.stdout + p.stderr)
            return 1
        main_row, role = out["agents"][0], out["agents"][1]
        check("split messages: one turn per message id (main 2, role 1)",
              main_row["turns"] == 2 and role["turns"] == 1, (main_row["turns"], role["turns"]))
        check("split messages: usage counted once per message",
              main_row["usage"] == {"fresh_in": 10, "cache_write": 100, "cache_read": 3000, "out": 60, "cost_eq": 735}
              and role["usage"] == {"fresh_in": 5, "cache_write": 200, "cache_read": 0, "out": 20, "cost_eq": 355},
              (main_row["usage"], role["usage"]))
        check("the legacy columns agree (output, cache read, context peak of one message)",
              main_row["output_tok"] == 60 and main_row["cache_read_tok"] == 3000 and main_row["ctx_peak"] == 2000,
              main_row)
        bk = out["by_kind"]
        check("by kind: main and the designer, with cost-equivalent shares",
              bk["main"]["cost_eq"] == 735 and bk["imprimatur:deck-designer"]["cost_eq"] == 355
              and bk["main"]["share_pct"] == 67.4 and bk["imprimatur:deck-designer"]["share_pct"] == 32.6, bk)
        bp = out["by_phase"]
        check("by phase: the designer start opens design (its message and the role's), assemble_deck.py opens assembly",
              bp == {"design": {"main": 485, "roles": 355}, "assembly": {"main": 250, "roles": 0}}, bp)
        p = subprocess.run([sys.executable, STATS, path], capture_output=True, text=True)
        check("text report: the cost tables by kind and by phase",
              p.returncode == 0 and "cost by kind" in p.stdout and "cost by phase" in p.stdout
              and "1090" in p.stdout, p.stdout[-600:] + p.stderr)

        # imprimatur doctor: a heavy first turn warns, a lean one does not (B2, the lean run profile)
        doctor = os.path.join(os.path.dirname(HERE), "doctor.py")
        heavy = os.path.join(tmp, "heavy.jsonl")
        with open(heavy, "w") as f:
            f.write(json.dumps(rec("h1", "00:01.000", {"type": "text", "text": "hi"},
                                   {"input_tokens": 3, "cache_creation_input_tokens": 84000,
                                    "cache_read_input_tokens": 0, "output_tokens": 9})) + "\n")
        for log, want in ((heavy, "warn"), (path, "ok")):
            p = subprocess.run([sys.executable, doctor, "--json"], capture_output=True, text=True,
                               env=dict(os.environ, IMPRIMATUR_SESSION_LOG=log))
            rows = [r for r in json.loads(p.stdout or "{}").get("rows", []) if r["area"] == "context"]
            check(f"doctor: a first turn of {'84' if want == 'warn' else '1'} K tokens → context {want}",
                  len(rows) == 1 and rows[0]["level"] == want and ("Run lean" in (rows[0]["fix"] or "")) == (want == "warn"),
                  rows or p.stdout[-300:] + p.stderr[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
