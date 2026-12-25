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
  - phase boundaries: at each one (before 5, 7 and 10) `next` names it, `--handoff` writes the
    hand-off, and a fresh process resuming with `--resume` (no state but the folder) names the
    same due step, prints the hand-off and the session's note, and the boundary is not named again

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
import process  # noqa: E402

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
    write(d, "art-direction.md", "# Art direction")      # step 4art, stood in for
    gates.record(d, "art", True)
    gates.record(d, "ambition", True)                     # the measure `check deck` records, stood in for
    if runner == "sequential":
        write(d, "handoff/4art-art-director.md", "art direction written")


def run_cli(d, *extra):
    p = subprocess.run([sys.executable, CLI, "next", "--deck-dir", d] + list(extra),
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def boundaries(tmp, pack):
    """Each phase boundary: named once, handed off to disk, resumed by a fresh process."""
    b = os.path.join(tmp, "boundaries")
    os.makedirs(b)
    walk_to_design(b, pack, n=4)
    for i in range(1, 5):
        write(b, f"{i:02d}-s{i}.html", f"<html><body>slide {i}</body></html>")

    def at_boundary(before, note):
        r = nxt(b)
        bd = r.get("boundary") or {}
        check(f"before {before}: next names the boundary, the hand-off file and the resume line",
              sid(r) == before and bd.get("before") == before and bd.get("handoff") == f"handoff/session-{before}.md"
              and "--resume" in (bd.get("resume") or ""), r)
        rc, out = run_cli(b, "--handoff", "--note", note)
        hp = os.path.join(b, "handoff", f"session-{before}.md")
        text = open(hp, encoding="utf-8").read() if os.path.isfile(hp) else ""
        check(f"before {before}: --handoff writes the hand-off (≤ cap) with the note and the due step",
              rc == 0 and note in text and f"next: {before} ·" in text and len(text.encode()) <= 2500
              and "resume at step " + before in json.load(open(os.path.join(b, "deck-state.json"))).get("next_action", ""),
              out + text)
        r = nxt(b)
        check(f"before {before}: once handed off, the boundary is not named again", sid(r) == before
              and r.get("boundary") is None, r)
        rc, out = run_cli(b, "--resume")
        check(f"before {before}: a fresh session resumes from the folder alone (hand-off, note, tracker, due step)",
              rc == 0 and "RESUME" in out and note in out and f"NEXT  {before} ·" in out and "tracker:" in out
              and f"SKILL.md § {before}" in out, out)
        r = nxt(b, "--resume")
        check(f"before {before}: --resume --json carries the hand-off text",
              sid(r) == before and note in ((r.get("resume") or {}).get("text") or ""), r)

    set_status(b, "written")
    gates.record_pass(b, "deck", True)
    at_boundary("5", "the owner wants the cost slide kept to one number")
    rc, out = run_cli(b, "--handoff", "--note", "x" * 3000)
    check("a hand-off over the cap is refused, naming the cap", rc == 2 and "cap" in out, out)
    gates.record(b, "audits", True, isolated=True)
    set_status(b, "approved")
    gates.record_pass(b, "deck", True)
    gates.record(b, "blind", True, round=1, verdict="pass")
    at_boundary("7", "design-crit's slide 3 finding declined by the owner")
    gates.record(b, "assembly", True)
    gates.record(b, "review", True)
    nxt(b, "--record", "accepted")
    at_boundary("10", "the owner wants PDF and PPTX")
    rc, out = run_cli(b, "--note", "stray")
    check("--note without --handoff is refused", rc == 2, out)


def streamed(tmp, pack):
    """The brand audit by group: 4b names groups of landed slides (only full ones while slides are
    still in design); once every slide is in a window that passed and has its report, step 5 is
    design-crit and blind-crit only."""
    s = os.path.join(tmp, "streamed")
    os.makedirs(s)
    walk_to_design(s, pack, n=7)
    for i in range(1, 8):
        write(s, f"{i:02d}-s{i}.html", f"<html><body>slide {i}</body></html>")
    set_status(s, "written", only={1, 2, 3})
    r = nxt(s)
    check("streamed: three landed slides are no group yet while 4-7 is still in design",
          sid(r) == "4b" and "brand audit starts when 5 slides" in (r["step"]["note"] or "")
          and "--begin" not in r["step"]["note"], r)
    set_status(s, "written", only={1, 2, 3, 4, 5, 6})
    r = nxt(s)
    note = r["step"]["note"] or ""
    check("streamed: five of six landed slides are named as a group, with one check command",
          sid(r) == "4b" and "--begin --slides 1-5," in note and "check chunk" in note and "1-6" not in note, r)
    gates.record(s, "audits:1-5", False, running=True)
    r = nxt(s)
    note = r["step"]["note"] or ""
    check("streamed: a group being audited is not named again, only its window to close",
          "--begin" not in note and "--slides 1-5" in note and "close each open" in note, r)
    set_status(s, "written")
    r = nxt(s)
    check("streamed: nothing left in design: the last slides go as a small group",
          sid(r) == "4b" and "--begin --slides 6-7," in (r["step"]["note"] or ""), r)
    gates.record(s, "audits:1-5", True)
    write(s, "audits/brand-audit-1-5.md", "| slide | verdict |")
    set_status(s, "written")
    gates.record_pass(s, "deck", True)
    r = nxt(s)
    check("streamed: one group audited of two: step 5 still runs brand-audit",
          sid(r) == "5" and "brand-audit" in r["step"]["roles"], r)
    gates.record(s, "audits:6-7", True)
    write(s, "audits/brand-audit-6-7.md", "| slide | verdict |")
    r = nxt(s)
    check("streamed: every slide audited: step 5 is design-crit and blind-crit, merging the group reports",
          sid(r) == "5" and r["step"]["roles"] == ["design-crit", "blind-crit"]
          and "audits/brand-audit-*.md" in (r["step"]["note"] or "")
          and not any("brand-audit" in o for o in r["step"]["outputs"]), r)


def daily(tmp, pack):
    """The daily flow: one command between the approval and the assembly; no audit, no critic of the motion, every gate."""
    d = os.path.join(tmp, "daily")
    os.makedirs(d)
    nxt(d, "--set-runner", "sequential")
    import process
    os_env, os.environ["IMPRIMATUR_ONE_CALL"] = dict(os.environ), "x"
    try:
        own = process.answers_one_call()
        here, process.adapter_here = process.adapter_here, lambda: {"_folder": "pi"}
        os.environ.pop("IMPRIMATUR_ONE_CALL")
        other = process.answers_one_call()
        process.adapter_here = lambda: {"_folder": "claude"}
        ours = process.answers_one_call()
    finally:
        process.adapter_here = here
        os.environ.clear()
        os.environ.update(os_env)
    check("daily: only where the agent can answer a single question, or a runner is named", (own, other, ours) == (True, False, True), (own, other, ours))
    write(d, "deck-brief.md")
    write(d, "design-decisions.md")
    state(d, motion={"enabled": True}, flow="daily", design_system=pack)
    nxt(d, "--record", "skeleton-approved")
    check("daily: the approval needs the story as approved", sid(nxt(d)) == "2", nxt(d))
    write(d, "approved-story.md")
    r = nxt(d)
    check("daily: then one step builds the deck, by the session itself, sequential or not",
          sid(r) == "4d" and r["step"]["roles"] == ["orchestrator"] and "run 4d" in r["step"]["check"] and "background" in r["step"]["note"], r)
    state(d, slides=[{"n": i, "file": f"{i:02d}-s{i}.html", "status": s, "template": "13-bar-chart", "visual": "chart"} for i, s in ((1, "approved"), (2, "written"))])
    for n in (1, 2):
        write(d, f"{n:02d}-s{n}.html", "<div></div>")
    write(d, "art-direction.md")
    gates.record(d, "ambition", True)
    gates.record(d, "deck", False)
    r = nxt(d)
    check("daily: a failed deck check holds it there and is named", sid(r) == "4d" and "check deck" in (r["step"]["failed"] or ""), r)
    gates.record(d, "deck", True)
    gates.record(d, "ambition", False)
    check("daily: so does the ambition measure", sid(nxt(d)) == "4d", nxt(d))
    gates.record(d, "ambition", True)
    r = nxt(d)
    check("daily: no audits, no revision round, no session boundary: assembly is next", sid(r) == "7" and not r.get("boundary"), r)
    gates.record(d, "assembly", True)
    r = nxt(d)
    check("daily: the motion gate stands; no motion director is asked for", sid(r) == "7b" and r["step"]["roles"] == ["orchestrator"], r)
    by = {s["id"]: s for s in (f() for f, _ in process.steps(process.Deck(d)))}
    check("daily: the walk, and no motion critic", list(by) == ["1", "2", "4d", "7", "7b", "8", "9", "10"] and by["8"]["roles"] == ["orchestrator"], list(by))
    check("daily: the review names the slides no critic has passed", "slide(s) 2 first" in by["9"]["note"] and "explicit word" in by["9"]["note"], by["9"]["note"])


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
              slides=[{"n": i, "file": f"{i:02d}-s{i}.html", "status": "pending",
                       "visual": "chart" if i == 5 else "none"} for i in range(1, 8)])
        r = nxt(d)
        check("plan passed, 7 slides seeded: art direction (4art) by the art director, before any slide",
              sid(r) == "4art" and r["step"]["roles"] == ["art-director"]
              and "check art" in (r["step"]["check"] or ""), r)
        write(d, "art-direction.md", "# Art direction")
        gates.record(d, "art", False)
        r = nxt(d)
        check("art check failed: still 4art, BLOCKED", sid(r) == "4art" and r["step"]["failed"], r)
        gates.record(d, "art", True)
        r = nxt(d)
        check("art direction passed: design (4b), chunks of ≤ 3, the chart slide on its own",
              sid(r) == "4b" and "1-3, 4-4, 5-5, 6-7" in (r["step"]["note"] or "")
              and any("art-direction.md" in i for i in r["step"]["inputs"]), r)
        for i in range(1, 8):
            write(d, f"{i:02d}-s{i}.html", f"<html><body>slide {i}</body></html>")
        set_status(d, "written", only={1, 2, 3, 4, 5})
        r = nxt(d)
        check("chunks 1-3, 4 and 5 written: still 4b, only 6-7 left", sid(r) == "4b" and "6-7" in r["step"]["note"]
              and "1-3" not in r["step"]["note"].split(";")[0], r)
        set_status(d, "written")
        gates.record_pass(d, "deck", False)
        r = nxt(d)
        check("all written, whole-deck QA failed: still 4b, BLOCKED", sid(r) == "4b" and r["step"]["failed"], r)
        gates.record_pass(d, "deck", True)
        r = nxt(d)
        check("QA passed but no ambition measure on record: still 4b", sid(r) == "4b", r)
        gates.record_pass(d, "ambition", False, bare=["02-s2.html", "03-s3.html", "04-s4.html"])
        r = nxt(d)
        check("ambition FAIL on record: still 4b, BLOCKED naming the bare-template slides",
              sid(r) == "4b" and "02-s2.html" in (r["step"]["failed"] or "")
              and "art-direction.md" in (r["step"]["failed"] or ""), r)
        gates.record_pass(d, "ambition", True, bare=[])
        r = nxt(d)
        check("QA and ambition passed: audits (5) by the three auditors",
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
        r = nxt(m)
        check("motion deck, no slide carries a visual or an order: no motion director",
              "motion-director" not in r["step"]["roles"], r)
        cover = ((ds_config.load(explicit=pack).get("templateRoles") or {}).get("cover") or ["01-cover"])[0]
        s_ = json.load(open(os.path.join(m, "deck-state.json")))
        s_["slides"] = [{"n": 1, "file": "01-s1.html", "status": "approved", "template": cover, "visual": "none"},
                        {"n": 2, "file": "02-s2.html", "status": "approved", "template": "x-plain", "visual": "chart"},
                        {"n": 3, "file": "03-s3.html", "status": "approved", "template": "x-plain", "visual": "none"}]
        json.dump(s_, open(os.path.join(m, "deck-state.json"), "w"), indent=2)
        write(m, "narrative-outline.md", "# outline\n## SLIDE 1: Cover\nStructure: title\n"
              "## SLIDE 2: Spend\nStructure: hero chart\nVisual: chart (bar)\n"
              "## SLIDE 3: Rollout\nStructure: three-step process, left to right\nVisual: none\n")
        gates.record_pass(m, "deck", True)
        r = nxt(m)
        check("director by default: the chart and the process slide, not the cover, with the thesis",
              sid(r) == "7b" and "motion-director" in r["step"]["roles"]
              and "[2, 3]" in (r["step"]["note"] or "") and "motion-thesis.md" in (r["step"]["note"] or ""), r)
        # a slide with a row in motion-thesis.md is directed whatever its keywords (2026-12-19: rows 4, 6, 9 were left out)
        write(m, "motion-thesis.md", "# Motion Thesis — x\n\nMotif: descent — x\n| 3 | not a table row yet |\n\n## Per slide\n\n"
              "| # | Point | Recipe | Order |\n|---|---|---|---|\n| 01 | the cover opens the descent | cover | a → b |\n"
              "| 3 | rollout | process-loop | a → b |\n\n## Notes\n| 2 | outside the table |\n")
        r = nxt(m)
        check("director: the keyword selection united with every slide that has a row in motion-thesis.md (the cover's row too)",
              sid(r) == "7b" and "[1, 2, 3]" in (r["step"]["note"] or ""), r["step"].get("note"))
        dd = type("D", (), {"path": m, "slides": []})()
        check("thesis rows: only the per-slide table counts, `| 01 |` is slide 1",
              process._thesis_rows(dd) == {1, 3}, process._thesis_rows(dd))
        # labels: a slide whose parts the designer marked has a script-made scene; the director gets
        # the slides nobody labelled and those the thesis names on `Moves:`
        os.remove(os.path.join(m, "motion-thesis.md"))
        plain = {i: open(os.path.join(m, f"{i:02d}-s{i}.html")).read() for i in (2, 3)}
        write(m, "02-s2.html", '<html><i data-part="bar-1" data-beat="1"></i></html>')
        gates.record_pass(m, "deck", True)
        r = nxt(m)
        check("labels: a labelled chart is not the director's, an unlabelled process slide still is",
              "motion-director" in r["step"]["roles"] and "[3]" in (r["step"]["note"] or ""), r["step"].get("note"))
        write(m, "03-s3.html", '<html><i data-part="step-1" data-beat="1"></i></html>')
        gates.record_pass(m, "deck", True)
        r = nxt(m)
        check("labels: every visual slide labelled and nothing that moves: no motion director",
              sid(r) == "7b" and "motion-director" not in r["step"]["roles"], r["step"].get("roles"))
        write(m, "motion-thesis.md", "Moves:      2 — the load jumps the queue, from 4 to 1; slide 03 — the needle swings\n")
        r = nxt(m)
        check("labels: the slides on the thesis's `Moves:` line are the director's though they are labelled",
              "[2, 3]" in (r["step"]["note"] or "") and "from its labels" in (r["step"]["note"] or ""), r["step"].get("note"))
        write(m, "motion-thesis.md", "Moves: none — 3 slides, nothing travels\n")
        r = nxt(m)
        check("labels: `Moves: none` names no slide, whatever numbers its reason holds",
              "motion-director" not in r["step"]["roles"], r["step"].get("note"))
        os.remove(os.path.join(m, "motion-thesis.md"))
        for i, html in plain.items():
            write(m, f"{i:02d}-s{i}.html", html)
        gates.record_pass(m, "deck", True)
        gates.record_pass(m, "motion", True)
        check("a slide-harness pass alone does not pass 7b: the cut run and the determinism run are part of the gate",
              sid(nxt(m)) == "7b")
        gates.record_pass(m, "motion-cuts", True)
        gates.record_pass(m, "motion-determinism", False)
        r = nxt(m)
        check("a failed determinism run holds 7b and is named", sid(r) == "7b" and "motion-determinism" in (r["step"]["failed"] or ""),
              r["step"].get("failed"))
        gates.record_pass(m, "motion-determinism", True)
        check("all three harness runs on record: past 7b", sid(nxt(m)) == "9")
        write(m, "02-s2.html", "<html>2 edited</html>")
        for kind in gates.MOTION_RUNS:
            gates.record_pass(m, kind, True)
        r = nxt(m)
        check("motion deck at the preview (8): motion-crit is named; the determinism run is no longer repeated there (it is in the 7b gate)",
              sid(r) == "8" and "--determinism" not in (r["step"]["check"] or "")
              and "motion-crit" in r["step"]["roles"], r["step"])
        gates.record_pass(m, "deck", True)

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
        write(q, "art-direction.md", "# Art direction")
        gates.record(q, "art", True)
        r = nxt(q)
        check("sequential: art direction without its hand-off stays at 4art, naming the hand-off file",
              sid(r) == "4art" and any("handoff/4art-art-director.md" in o for o in r["step"]["outputs"]), r)
        write(q, "handoff/4art-art-director.md", "art direction written")
        gates.record(q, "ambition", True)
        for i in range(1, 7):
            write(q, f"{i:02d}-s{i}.html", f"<html>{i}</html>")
        gates.record_pass(q, "deck", True)
        r = nxt(q)
        check("sequential: slides written but no chunk hand-offs: still 4b",
              sid(r) == "4b" and "1-3, 4-6" in (r["step"]["note"] or ""), r)
        write(q, "handoff/4b-deck-designer-1-3.md", "chunk 1-3")
        r = nxt(q)
        check("sequential: one chunk hand-off of two: still 4b, naming the other",
              sid(r) == "4b" and "4-6" in (r["step"]["note"] or "") and "1-3" not in (r["step"]["note"] or ""), r)
        write(q, "handoff/4b-deck-designer-4-6.md", "chunk 4-6")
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
              [s["id"] for s in pipe["steps"]] == ["1", "2", "3", "4a", "4art", "4b", "5", "6", "7", "7b", "8", "9", "10"])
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

        boundaries(tmp, pack)
        streamed(tmp, pack)
        daily(tmp, pack)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
