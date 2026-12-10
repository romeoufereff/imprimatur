#!/usr/bin/env python3
"""`imprimatur next` walks a deck through every step, and never past a failed check.

A scratch deck is taken from an empty folder to "exports recorded" with stand-in outputs:
files written by the test, check results recorded the way the checks record them
(scripts/gates.py). At each point `next --json` must name the right step. Then:

  - a failed check holds its step (BLOCKED, the step does not advance)
  - a slide put back to `revised` after the review sends `next` back to revision (6)
  - an edit after the last whole-deck QA sends it back to the preview QA (8)
  - a motion deck stops at choreography (7b) until a motion-harness pass covers the files
  - sequential runner: a role step waits for its hand-off file (3, and each design chunk)
  - drift: a slide file the state does not know is reported
  - `imprimatur blind` refuses without renders, then records the pass as not isolated

No browser, no agent. Usage:  python3 scripts/test_next.py
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-300:]}"))


def nxt(d, *extra, env=None):
    p = subprocess.run([sys.executable, CLI, "next", "--deck-dir", d, "--json"] + list(extra),
                       capture_output=True, text=True, env=env)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"step": {"id": "?"}, "err": p.stdout + p.stderr}


def sid(r):
    return (r.get("step") or {}).get("id", "DONE") if r.get("step") is not None else "DONE"


def state(d, **kw):
    p = os.path.join(d, "deck-state.json")
    s = json.load(open(p)) if os.path.isfile(p) else {}
    s.update(kw)
    json.dump(s, open(p, "w"), indent=2)


def set_status(d, status, only=None):
    p = os.path.join(d, "deck-state.json")
    s = json.load(open(p))
    for row in s["slides"]:
        if only is None or row["n"] in only:
            row["status"] = status
    json.dump(s, open(p, "w"), indent=2)


def write(d, rel, text="x"):
    os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
    open(os.path.join(d, rel), "w").write(text)


def walk_to_design(d, pack, n=7, motion=False, runner="subagents"):
    """Intake → plan, with stand-ins; returns at 4b."""
    nxt(d, "--set-runner", runner)
    write(d, "deck-brief.md", "# brief")
    write(d, "design-decisions.md", "# decisions")
    state(d, motion={"enabled": motion})
    nxt(d, "--record", "skeleton-approved")
    write(d, "narrative-outline.md", "# outline")
    if runner == "sequential":
        write(d, "handoff/3-deck-narrative.md", "outline written")
    gates.record(d, "plan", True)
    state(d, design_system=pack,
          slides=[{"n": i, "file": f"{i:02d}-s{i}.html", "status": "pending"} for i in range(1, n + 1)])


def main():
    import ds_config
    pack = ds_config.find_root()
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-next-"))
    try:
        d = os.path.join(tmp, "deck")
        os.makedirs(d)
        r = nxt(d)
        check("empty folder: first record the runner (step 0)", sid(r) == "0", r)
        nxt(d, "--set-runner", "subagents")
        r = nxt(d)
        check("runner recorded: intake (1)", sid(r) == "1" and r["header"].startswith("PLUGIN="), r)
        write(d, "deck-brief.md", "# brief")
        write(d, "design-decisions.md", "# decisions")
        state(d, motion={"enabled": False})
        check("brief + decisions + motion: structure (2), with a record command", sid(nxt(d)) == "2"
              and nxt(d)["step"]["record"] == "skeleton-approved")
        nxt(d, "--record", "skeleton-approved")
        check("skeleton approved: narrative (3) by deck-narrative",
              sid(nxt(d)) == "3" and nxt(d)["step"]["roles"] == ["deck-narrative"])
        write(d, "narrative-outline.md", "# outline")
        check("outline written: design plan (4a)", sid(nxt(d)) == "4a")
        gates.record(d, "plan", False)
        r = nxt(d)
        check("plan check failed: still 4a, BLOCKED", sid(r) == "4a" and r["step"]["failed"], r)
        gates.record(d, "plan", True)
        state(d, design_system=pack,
              slides=[{"n": i, "file": f"{i:02d}-s{i}.html", "status": "pending"} for i in range(1, 8)])
        r = nxt(d)
        check("plan passed, 7 slides seeded: design (4b), chunks 1-5 and 6-7",
              sid(r) == "4b" and "1-5, 6-7" in (r["step"]["note"] or ""), r)
        for i in range(1, 8):
            write(d, f"{i:02d}-s{i}.html", f"<html><body>slide {i}</body></html>")
        set_status(d, "written", only={1, 2, 3, 4, 5})
        r = nxt(d)
        check("chunk 1-5 written: still 4b, only 6-7 left", sid(r) == "4b" and "6-7" in r["step"]["note"]
              and "1-5" not in r["step"]["note"], r)
        set_status(d, "written")
        gates.record_pass(d, "deck", False)
        r = nxt(d)
        check("all written, whole-deck QA failed: still 4b, BLOCKED", sid(r) == "4b" and r["step"]["failed"], r)
        gates.record_pass(d, "deck", True)
        r = nxt(d)
        check("QA passed: audits (5) by the three auditors",
              sid(r) == "5" and set(r["step"]["roles"]) == {"brand-audit", "design-crit", "blind-crit"}, r)
        gates.record(d, "audits", True, isolated=True)
        check("audits passed: revision (6)", sid(nxt(d)) == "6")
        set_status(d, "approved")
        gates.record_pass(d, "deck", True)
        r = nxt(d)
        check("every slide approved, no blind verdict on record: still revision (6)",
              sid(r) == "6" and "no blind verdict" in (r["step"]["note"] or ""), r)
        gates.record(d, "blind", False, round=1, verdict="revise")
        r = nxt(d)
        check("every slide approved, the blind verdict revise: still revision (6), naming it",
              sid(r) == "6" and "blind verdict is revise" in (r["step"]["note"] or ""), r)
        gates.record(d, "blind", True, round=2, verdict="pass")
        check("every slide approved, QA and the blind re-check passed: assembly (7)", sid(nxt(d)) == "7")
        gates.record(d, "assembly", True)
        r = nxt(d)
        check("the QA pass still covers the files: preview counts as done, review (9)", sid(r) == "9", r)
        gates.record(d, "review", True)
        r = nxt(d)
        check("review gate passed but no acceptance: still 9, with the record command",
              sid(r) == "9" and r["step"]["record"] == "accepted", r)
        nxt(d, "--record", "accepted")
        check("accepted: export (10)", sid(nxt(d)) == "10")
        write(d, "deck-metadata.json", json.dumps({"slide_count": 7, "exports": {"pdf": "deck.pdf"}}))
        check("exports recorded: DONE", sid(nxt(d)) == "DONE")

        set_status(d, "revised", only={3})
        r = nxt(d)
        check("a slide back to revised after review: back to revision (6)", sid(r) == "6"
              and "3 (revised)" in (r["step"]["note"] or ""), r)
        set_status(d, "approved")
        open(os.path.join(d, "03-s3.html"), "a").write("<!-- edited after QA -->")
        r = nxt(d)
        check("an edit after the last whole-deck QA: back to the preview QA (8)", sid(r) == "8", r)
        gates.record_pass(d, "deck", True)
        check("QA re-run on the edited files: DONE again", sid(nxt(d)) == "DONE")

        write(d, "09-old.html", "<html></html>")
        r = nxt(d)
        check("drift: a slide file the state does not know is reported",
              any("09-old.html" in w for w in r["drift"]), r)

        # motion deck: 7b holds until a harness pass covers the files
        m = os.path.join(tmp, "motion")
        os.makedirs(m)
        walk_to_design(m, pack, n=3, motion=True)
        for i in range(1, 4):
            write(m, f"{i:02d}-s{i}.html", f"<html>{i}</html>")
        set_status(m, "approved")
        gates.record_pass(m, "deck", True)
        gates.record(m, "audits", True)
        gates.record(m, "blind", True, round=1, verdict="pass")
        gates.record(m, "assembly", True)
        check("motion deck, assembled: choreography (7b)", sid(nxt(m)) == "7b")
        gates.record_pass(m, "motion", True)
        check("harness pass on record: past 7b", sid(nxt(m)) == "9")

        # sequential runner: hand-offs hold role steps
        q = os.path.join(tmp, "seq")
        os.makedirs(q)
        nxt(q, "--set-runner", "sequential")
        write(q, "deck-brief.md", "# brief")
        write(q, "design-decisions.md", "# d")
        state(q, motion={"enabled": False})
        nxt(q, "--record", "skeleton-approved")
        write(q, "narrative-outline.md", "# outline")
        r = nxt(q)
        check("sequential: outline without its hand-off stays at 3, naming the hand-off file",
              sid(r) == "3" and any("handoff/3-deck-narrative.md" in o for o in r["step"]["outputs"])
              and "one role at a time" in r["step"]["how"], r)
        write(q, "handoff/3-deck-narrative.md", "outline written; 6 slides")
        check("hand-off written: 4a", sid(nxt(q)) == "4a")
        gates.record(q, "plan", True)
        state(q, design_system=pack,
              slides=[{"n": i, "file": f"{i:02d}-s{i}.html", "status": "written"} for i in range(1, 7)])
        for i in range(1, 7):
            write(q, f"{i:02d}-s{i}.html", f"<html>{i}</html>")
        gates.record_pass(q, "deck", True)
        r = nxt(q)
        check("sequential: slides written but no chunk hand-offs: still 4b",
              sid(r) == "4b" and "1-5, 6-6" in (r["step"]["note"] or ""), r)
        write(q, "handoff/4b-deck-designer-1-5.md", "chunk 1-5")
        write(q, "handoff/4b-deck-designer-6-6.md", "chunk 6")
        r = nxt(q)
        check("both chunk hand-offs: audits (5), the blind pass via imprimatur blind, --not-isolated check",
              sid(r) == "5" and "imprimatur blind" in (r["step"]["note"] or "")
              and "--not-isolated" in r["step"]["check"], r)

        # the briefs come from roles/, the steps from pipeline.json, the agent's words from its adapter
        r = nxt(q)
        briefs = [os.path.join(PLUGIN, "roles", f"{x}.md") for x in r["step"]["roles"]]
        check("each role's brief is named from roles/ and exists",
              all(os.path.isfile(b) and b in r["step"]["how"] for b in briefs), r)
        pipe = json.load(open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8"))
        check("pipeline.json lists the steps in the order next walks them",
              [s["id"] for s in pipe["steps"]] == ["1", "2", "3", "4a", "4b", "5", "6", "7", "7b", "8", "9", "10"])
        detect, equals = [], []
        for a in sorted(glob.glob(os.path.join(PLUGIN, "adapters", "*", "adapter.json"))):
            ad = json.load(open(a, encoding="utf-8"))
            detect += [(ad, v) for v in (ad.get("detect") or {}).get("env", [])]
            if (ad.get("detect") or {}).get("env_equals"):
                equals.append((ad, ad["detect"]["env_equals"]))
        names = {v for _, v in detect} | {k for _, eq in equals for k in eq}
        bare = {k: v for k, v in os.environ.items() if k not in names}
        ad_deck = os.path.join(tmp, "adapter")
        os.makedirs(ad_deck)
        walk_to_design(ad_deck, pack, n=2)
        r = nxt(ad_deck, env=bare)
        check("no adapter recognises the environment: neutral words, no agent named",
              r.get("agent") is None and "spawn one fresh agent per role" in r["step"]["how"], r)
        if detect:
            ad, var = detect[0]
            r = nxt(ad_deck, env=dict(bare, **{var: "1"}))
            check("an adapter recognises the environment: its agent and its own words",
                  r.get("agent") == ad["agent"] and ad["how"]["subagents"] in r["step"]["how"], r)
        for ad, eq in equals:
            # an extension that names itself wins over a variable another agent also sets
            r = nxt(ad_deck, env=dict(bare, **eq, **({detect[0][1]: "1"} if detect else {})))
            check(f"an exact value names its adapter, first ({ad['agent']})",
                  r.get("agent") == ad["agent"] and ad["how"]["subagents"] in r["step"]["how"], r)

        # a deck folder whose path has a space: the export record is still read
        sp = os.path.join(tmp, "with space")
        shutil.copytree(d, sp)
        check("a deck path with a space: exports recorded still reads DONE", sid(nxt(sp)) == "DONE", nxt(sp))

        # imprimatur blind
        p = subprocess.run([sys.executable, CLI, "blind", "--deck-dir", q], capture_output=True, text=True)
        check("blind: no renders → exit 2, says how to render", p.returncode == 2 and "blind_crit.py" in p.stderr and " render " in p.stderr, p.stderr)
        write(q, "blind/r1/01-s1.png", "png")
        p = subprocess.run([sys.executable, CLI, "blind", "--deck-dir", q], capture_output=True, text=True)
        iso = json.load(open(os.path.join(q, "blind", "r1", "isolation.json")))
        check("blind: with renders → the fixed instruction, recorded as not isolated",
              p.returncode == 0 and "Open ONLY the PNG files" in p.stdout and iso["isolated"] is False, p.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
