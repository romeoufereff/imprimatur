#!/usr/bin/env python3
"""Tests for orchestrator_guard.py — the orchestrator's lane, mechanically.

Cases: main session (no agent_type) is denied a slide Write, an outline Write in
a deck folder, and an image Read in a deck folder; Edit is never touched; the
same calls inside a subagent (agent_type present) pass; anything outside a deck
folder passes; a sequential deck has no lane; the deny shape is the PreToolUse contract.

Usage:  python3 hooks/test_orchestrator_guard.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "orchestrator_guard.py")


def run(tool, file_path, agent_type=None):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"file_path": file_path}}
    if agent_type:
        payload["agent_type"] = agent_type
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True)
    if not proc.stdout.strip():
        return None
    out = json.loads(proc.stdout)
    hso = out["hookSpecificOutput"]
    assert hso["hookEventName"] == "PreToolUse" and hso["permissionDecision"] == "deny" and hso["permissionDecisionReason"]
    return "deny"


def main():
    results = []

    def check(name, ok):
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        open(os.path.join(deck, "deck-state.json"), "w").write("{}")
        open(os.path.join(deck, "01-cover.html"), "w").write("<html></html>")
        open(os.path.join(deck, "01-cover.png"), "wb").write(b"\x89PNG")
        other = os.path.join(tmp, "elsewhere")
        os.makedirs(other)
        open(os.path.join(other, "shot.png"), "wb").write(b"\x89PNG")

        check("main: Write slide file -> deny", run("Write", os.path.join(deck, "02-new.html")) == "deny")
        check("main: Write narrative-outline.md in deck -> deny",
              run("Write", os.path.join(deck, "narrative-outline.md")) == "deny")
        check("main: Read slide render in deck -> deny", run("Read", os.path.join(deck, "01-cover.png")) == "deny")
        check("main: Edit slide file -> allowed (text-only fixes)", run("Edit", os.path.join(deck, "01-cover.html")) is None)
        check("main: Write deck-brief.md -> allowed", run("Write", os.path.join(deck, "deck-brief.md")) is None)
        check("main: Read image outside a deck -> allowed", run("Read", os.path.join(other, "shot.png")) is None)
        check("main: Write NN-name.html outside a deck -> allowed",
              run("Write", os.path.join(other, "01-intro.html")) is None)
        site = os.path.join(tmp, "site")
        os.makedirs(site)
        open(os.path.join(site, "01-intro.html"), "w").write("<html></html>")
        open(os.path.join(site, "01-intro.png"), "wb").write(b"\x89PNG")
        check("main: Write NN-name.html beside other numbered pages, no deck-state -> allowed",
              run("Write", os.path.join(site, "02-setup.html")) is None)
        check("main: Read image beside numbered pages, no deck-state -> allowed",
              run("Read", os.path.join(site, "01-intro.png")) is None)
        check("main: Write narrative-outline.md outside a deck -> allowed",
              run("Write", os.path.join(other, "narrative-outline.md")) is None)
        check("designer subagent: Write slide file -> allowed",
              run("Write", os.path.join(deck, "02-new.html"), agent_type="imprimatur:deck-designer") is None)
        check("narrative subagent: Write outline -> allowed",
              run("Write", os.path.join(deck, "narrative-outline.md"), agent_type="imprimatur:deck-narrative") is None)
        check("main: Write art-direction.md in deck -> deny (the art director writes it)",
              run("Write", os.path.join(deck, "art-direction.md")) == "deny")
        check("art-director subagent: Write art-direction.md -> allowed",
              run("Write", os.path.join(deck, "art-direction.md"), agent_type="imprimatur:art-director") is None)
        check("brand-audit subagent: Read render -> allowed (capped by doctrine, not here)",
              run("Read", os.path.join(deck, "01-cover.png"), agent_type="imprimatur:brand-audit") is None)
        # a Read of a render one level below the deck (scratch renders in deck/_renders/)
        sub = os.path.join(deck, "_renders")
        os.makedirs(sub)
        open(os.path.join(sub, "03.png"), "wb").write(b"\x89PNG")
        check("main: Read render in a deck subfolder -> deny", run("Read", os.path.join(sub, "03.png")) == "deny")

        # the blind critic: renders and findings.md only
        blind = "imprimatur:blind-crit"
        check("blind-crit: Read render -> allowed", run("Read", os.path.join(sub, "03.png"), agent_type=blind) is None)
        check("blind-crit: Read findings.md -> allowed",
              run("Read", os.path.join(deck, "blind", "r1", "findings.md"), agent_type=blind) is None)
        for name in ("deck-brief.md", "narrative-outline.md", "design-decisions.md", "01-cover.html"):
            check(f"blind-crit: Read {name} -> deny",
                  run("Read", os.path.join(deck, name), agent_type=blind) == "deny")
        check("blind-crit: Write a file under blind/ outside a round folder -> deny",
              run("Write", os.path.join(deck, "blind", "notes.md"), agent_type=blind) == "deny")
        # its report, where the orchestrator asked it to save it (2026-12: every Write was denied)
        check("blind-crit: Write its report <deck>/blind/r3/report.md -> allowed",
              run("Write", os.path.join(deck, "blind", "r3", "report.md"), agent_type=blind) is None)
        for name, path in (("a slide", os.path.join(deck, "02-new.html")),
                           ("a png into its round folder", os.path.join(deck, "blind", "r3", "01-cover.png")),
                           ("an html into its round folder", os.path.join(deck, "blind", "r3", "01-cover.html")),
                           ("the outline", os.path.join(deck, "narrative-outline.md")),
                           ("an audits/ report (not its lane)", os.path.join(deck, "audits", "design-crit.md")),
                           ("blind/r3/report.md outside a deck", os.path.join(other, "blind", "r3", "report.md"))):
            check(f"blind-crit: Write {name} -> deny", run("Write", path, agent_type=blind) == "deny")
        # an agent whose read tool lists a directory: its own round folder, names only
        os.makedirs(os.path.join(deck, "blind", "r2"))
        one = "imprimatur:slide-crit"
        check("slide-crit: Read a picture -> allowed", run("Read", os.path.join(sub, "03.png"), agent_type=one) is None)
        for name in ("packet.md", "contract.json", "03-loss.html", "deck-brief.md"):
            check(f"slide-crit: Read {name} -> deny", run("Read", os.path.join(deck, name), agent_type=one) == "deny")
        check("blind-crit: Read (list) its round folder blind/r2/ -> allowed",
              run("Read", os.path.join(deck, "blind", "r2") + "/", agent_type=blind) is None)
        check("blind-crit: Read (list) the deck folder -> deny", run("Read", deck, agent_type=blind) == "deny")
        os.makedirs(os.path.join(deck, "blind", "notes"))
        check("blind-crit: Read (list) another folder under blind/ -> deny",
              run("Read", os.path.join(deck, "blind", "notes"), agent_type=blind) == "deny")

        # a sequential deck (no subagents): the main session is every role, so no lane
        seq = os.path.join(tmp, "seq")
        os.makedirs(seq)
        open(os.path.join(seq, "deck-state.json"), "w").write('{"runner": "sequential"}')
        open(os.path.join(seq, "01-cover.png"), "wb").write(b"\x89PNG")
        check("sequential deck, main: Write slide file -> allowed", run("Write", os.path.join(seq, "02-new.html")) is None)
        check("sequential deck, main: Write narrative-outline.md -> allowed",
              run("Write", os.path.join(seq, "narrative-outline.md")) is None)
        check("sequential deck, main: Read render -> allowed", run("Read", os.path.join(seq, "01-cover.png")) is None)
        open(os.path.join(deck, "deck-state.json"), "w").write('{"runner": "subagents"}')
        check("subagents deck, main: Write slide file -> still deny", run("Write", os.path.join(deck, "02-new.html")) == "deny")

    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
