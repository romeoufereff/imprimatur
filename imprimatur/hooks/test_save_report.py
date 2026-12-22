#!/usr/bin/env python3
"""save_report.py: each audit role's report lands in the deck folder word for word, in the file
the checks read; a re-check is appended, a fresh audit replaces; anything else writes nothing and
nothing is ever blocked.   Usage:  python3 hooks/test_save_report.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "save_report.py")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-300:]}"))


def main():
    with tempfile.TemporaryDirectory(prefix="imprimatur save ") as tmp:     # a space, as in real paths
        tmp = os.path.realpath(tmp)
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        with open(os.path.join(deck, "deck-state.json"), "w") as f:
            f.write("{}")
        k = [0]

        def stop(role, prompt, said, who, payload_text=True):
            k[0] += 1
            tr = os.path.join(tmp, f"t{k[0]}.jsonl")
            with open(tr, "w") as f:
                f.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
                f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}}) + "\n")
            pay = {"hook_event_name": "SubagentStop", "agent_type": role, "agent_id": who, "agent_transcript_path": tr}
            if payload_text:
                pay["last_assistant_message"] = said
            p = subprocess.run([sys.executable, HOOK], input=json.dumps(pay), capture_output=True, text=True)
            if p.returncode or p.stdout.strip():
                check(f"{role}: exit 0 and no output", False, p.stdout + p.stderr)

        def read(rel):
            p = os.path.join(deck, rel)
            return open(p, encoding="utf-8").read() if os.path.isfile(p) else None

        head = f"PLUGIN=/p · PACK=/k · DECK={deck} · DS_NAME=x\n"
        table = "| slide | verdict |\n|---|---|\n| 01 | PASS “as is” |"
        stop("imprimatur:brand-audit", head + "Chunk: slides 1-3,6\n", table, "a")
        check("brand-audit on a group: saved under the name of its window (gates.py), word for word",
              read("audits/brand-audit-1,2,3,6.md") == table + "\n", os.listdir(deck))
        stop("imprimatur:brand-audit", head + "Chunk: slides 4–5 of 10\n", table, "b")
        check("brand-audit: an en dash and `of N` name the same window as the check",
              read("audits/brand-audit-4-5.md") == table + "\n", os.listdir(os.path.join(deck, "audits")))
        stop("imprimatur:brand-audit", head + "Slides: all\n", table, "c", payload_text=False)
        check("brand-audit on the deck: audits/brand-audit.md, from the transcript when the payload has no text",
              read("audits/brand-audit.md") == table + "\n")
        stop("imprimatur:design-crit", head, "first", "d")
        stop("imprimatur:design-crit", head, "slide 3 now passes", "d")
        check("the same instance again: appended as a re-check",
              read("audits/design-crit.md") == "first\n\n## Re-check\n\nslide 3 now passes\n", read("audits/design-crit.md"))
        stop("imprimatur:design-crit", head, "second audit", "e")
        check("a fresh audit replaces the report and keeps the old one beside it",
              read("audits/design-crit.md") == "second audit\n" and (read("audits/design-crit.prev") or "").startswith("first"))
        r1 = f"BLIND · round 1\n{deck}/blind/r1/01-a.png\n{deck}/blind/r1/02-b.png\n"
        stop("imprimatur:blind-crit", r1, "one", "f")
        stop("imprimatur:blind-crit", r1, "two", "g")
        check("two blind critics of one round: one report, both in it", read("blind/r1/report.md") == "one\n\ntwo\n",
              read("blind/r1/report.md"))
        stop("imprimatur:blind-crit", f"RECHECK\n{deck}/blind/r2/01-a.png\n{deck}/blind/r1/findings.md\n", "F1 resolved", "h")
        check("a blind re-check: its own round's report", read("blind/r2/report.md") == "F1 resolved\n")
        before = sorted(os.path.join(r, f) for r, _, fs in os.walk(deck) for f in fs)
        stop("imprimatur:deck-designer", head, "x", "i")
        stop("imprimatur:brand-audit", "no header", "x", "j")
        stop("imprimatur:design-crit", f"DECK={tmp} · X=1\n", "x", "k")
        check("another role, a prompt with no deck, a folder that is no deck: nothing written",
              before == sorted(os.path.join(r, f) for r, _, fs in os.walk(deck) for f in fs)
              and not os.path.isdir(os.path.join(tmp, "audits")))
        p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
        check("unreadable input: exit 0, nothing printed", p.returncode == 0 and not p.stdout.strip(), p.stderr)
    print(f"{sum(results)}/{len(results)} checks")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
