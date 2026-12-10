#!/usr/bin/env python3
"""What `run_conformance.py --record` writes (the run's row, into the deck folder; nothing in the repo): a run someone helped is never "supported", a row
names both models (or one per role, when they differed), an adapter must exist, and a row that cannot be written is refused before the
deck is checked.

Usage: python3 conformance/test_record.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_conformance as kit  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def main():
    names = kit.adapter_names()
    check("every adapter folder can be named with --adapter",
          names and all(not kit.record_problems("some agent 1.0", n, 0, "m") for n in names), names)
    check("so can none, and no adapter at all",
          not kit.record_problems("x 1", "none", 0, "m") and not kit.record_problems("x 1", None, 0, "m"))
    bad = kit.record_problems("x 1", "no-such-adapter", 0, "m")
    check("an adapter that does not exist is refused", any("no such adapter" in p for p in bad), bad)
    bad = kit.record_problems("x 1", "none", None, "m")
    check("a row without --interventions is refused", any("--interventions" in p for p in bad), bad)
    bad = kit.record_problems("x 1", "none", 0, None)
    check("a row without --model is refused", any("--model" in p for p in bad), bad)
    check("an agent named with no version is refused", bool(kit.record_problems("justname", "none", 0, "m")))

    items = {"a": True, "b": True}
    row = kit.result_row("Some Agent 2.3.0", "none", "subagents", True, items, 0, "main-m", "role-m")
    check("a name with spaces: the version is the last word",
          (row["agent"], row["version"]) == ("Some Agent", "2.3.0"), row)
    check("every item passes and nobody helped: supported, both models and the count on the row",
          row["supported"] and (row["model"], row["subagent_model"], row["interventions"]) == ("main-m", "role-m", 0), row)
    row = kit.result_row("x 1", "none", "subagents", True, items, 1, "m", "m")
    check("every item passes but someone helped once: not supported", row["supported"] is False, row)
    row = kit.result_row("x 1", "none", "subagents", True, {"a": True, "b": False}, 0, "m", "m")
    check("one item fails: not supported", row["supported"] is False, row)

    mix = ["deck-narrative=big-m", "brand-audit=small-m"]
    check("a mixed run names each role's model instead of --subagent-model",
          not kit.record_problems("x 1", "none", 0, "m", None, mix))
    row = kit.result_row("x 1", "none", "subagents", True, items, 0, "main-m", None, kit.parse_models(mix))
    check("its row carries the model of each role and no single roles' model",
          row["models"] == {"deck-narrative": "big-m", "brand-audit": "small-m"}
          and row["subagent_model"] is None and row["model"] == "main-m" and row["supported"], row)
    check("a run with one model for every role has no per-role list on its row",
          "models" not in kit.result_row("x 1", "none", "subagents", True, items, 0, "m", "role-m"))
    bad = kit.record_problems("x 1", "none", 0, "m", "role-m", mix)
    check("--subagent-model and --models together are refused", any("not both" in p for p in bad), bad)
    for pairs, words in ((["brand-audit"], "role=model"), (["orchestrator=m"], "--model"),
                         (["brand-audit=a", "brand-audit=b"], "twice")):
        bad = kit.record_problems("x 1", "none", 0, "m", None, pairs)
        check(f"--models {' '.join(pairs)} is refused", any(words in p for p in bad), bad)

    tmp = tempfile.mkdtemp(prefix="imprimatur-record-")
    try:
        script = os.path.join(HERE, "run_conformance.py")
        p = subprocess.run([sys.executable, script, "--deck", tmp, "--record", "x 1"], capture_output=True, text=True,
                           timeout=60)
        after = os.path.exists(os.path.join(tmp, kit.lib.RUN_FILE))
        check("the command refuses before it checks the deck, and writes nothing",
              p.returncode == 2 and "not recorded" in p.stderr and "items pass" not in p.stdout and not after,
              (p.returncode, p.stderr, p.stdout[-200:]))
        p = subprocess.run([sys.executable, script, "--deck", tmp, "--record", "x 1", "--interventions", "0",
                            "--model", "m", "--models", "brand-audit"], capture_output=True, text=True, timeout=60)
        after = os.path.exists(os.path.join(tmp, kit.lib.RUN_FILE))
        check("--model and --models are two flags, and a bad pair is refused before the deck is checked",
              p.returncode == 2 and "role=model" in p.stderr and "--model NAME" not in p.stderr
              and "items pass" not in p.stdout and not after, (p.returncode, p.stderr, p.stdout[-200:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    row = kit.result_row("Some Agent 2.1", "none", "subagents", True, {"a": True, "b": False}, 0, "m1", "m2")
    line = kit.table_line(row)
    check("the proposed table line names the agent, the version, both models and where it stopped",
          line.startswith("| Some Agent | 2.1 | subagents | m1, subagents on m2 |") and "1 of 2 items" in line, line)
    check("no record of runs is kept in the repo", not os.path.exists(os.path.join(HERE, "results.json")))
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
