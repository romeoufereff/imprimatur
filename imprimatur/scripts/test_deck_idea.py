#!/usr/bin/env python3
"""Tests for the deck idea, its anchor and the swap test, and the titles-only read.

plan_check.py: a deck-brief.md with the three lines filled and a swap test that "breaks"
passes; a missing line, a template placeholder, or a swap test the idea survives ("a style,
not an idea") each FAIL naming the line; a deck with no deck-brief.md is not judged on it.
The shipped template's filled example and the eval fixture brief must themselves pass.

narrative_brief.py --titles: each brief's Message: line, in order (the heading when a brief
has none); --titles --built: the first <h1>/<h2> of each built slide, "(no title)" when none.

Breathers (2026-12-14): on a pack that declares no templateRoles.breather, the deck's own list
(deck-state.json `breathers`) is read by plan_check.py and by `imprimatur check plan` alike, the
gate passes --breather through, and the filename fallback sees big-stat.

Usage:  python3 scripts/test_deck_idea.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
results = []

DECISIONS = """# Design decisions
## Locked choices
- accent: primary
## Slides
| # | File | Template | Visual | Focal | Status |
|---|---|---|---|---|---|
| 1 | 01-cover.html | 01-cover | none | title | planned |
| 2 | 02-a.html | 06-title-body | bespoke | diagram | planned |
| 3 | 03-b.html | 03-divider | none | title | planned |
"""

IDEA = """# Deck Brief — Test
## Intake
- **Audience:** executive
## Idea
- **Deck idea:** Every night the warehouse waits for the 22:00 load is a day of late replenishment.
- **Anchor:** Nordwind restocks 140 stores from one overnight batch that lands after the trucks are loaded.
- **Swap test:** breaks — without Nordwind's single overnight load and its truck schedule there is no lost day to win back.
"""


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))


def run(script, *args):
    p = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def plan(tmp, name, brief):
    deck = os.path.join(tmp, name)
    os.makedirs(deck)
    open(os.path.join(deck, "design-decisions.md"), "w").write(DECISIONS)
    if brief is not None:
        open(os.path.join(deck, "deck-brief.md"), "w").write(brief)
    return run("plan_check.py", "--deck-dir", deck, "--variance", "low", "--breather", "01-cover,03-divider")


def test_plan_check(tmp):
    rc, out = plan(tmp, "ok", IDEA)
    check("idea + anchor + swap test that breaks → PASS", rc == 0 and "PASS" in out, out)
    rc, out = plan(tmp, "none", None)
    check("no deck-brief.md → not judged on the idea", rc == 0, out)
    rc, out = plan(tmp, "no-anchor", re.sub(r"^- \*\*Anchor:\*\*.*\n", "", IDEA, flags=re.M))
    check("missing Anchor: → FAIL naming it", rc == 1 and "no Anchor: line" in out, out)
    rc, out = plan(tmp, "placeholder", IDEA.replace(
        "Every night the warehouse waits for the 22:00 load is a day of late replenishment.",
        "<one sentence: the angle only this deck can take>"))
    check("template placeholder in Deck idea: → FAIL", rc == 1 and "no Deck idea: line" in out, out)
    rc, out = plan(tmp, "style", IDEA.replace("breaks — without", "survives — it would work for any retailer; without"))
    check("a swap test the idea survives → FAIL: a style, not an idea",
          rc == 1 and "a style, not an idea" in out, out)


def test_variance_source(tmp):
    import json

    def go(name, brief_var=None, state_var=None):
        deck = os.path.join(tmp, name)
        os.makedirs(deck)
        open(os.path.join(deck, "design-decisions.md"), "w").write(DECISIONS)
        if brief_var:
            open(os.path.join(deck, "deck-brief.md"), "w").write(IDEA + f"- **Variance:** {brief_var}    — default\n")
        if state_var:
            json.dump({"dials": {"variance": state_var}}, open(os.path.join(deck, "deck-state.json"), "w"))
        return run("plan_check.py", "--deck-dir", deck, "--breather", "01-cover,03-divider")[1]

    out = go("v-brief", brief_var="high")
    check("variance: a deck with a brief only reads high, said so", "VARIANCE=high (from deck-brief.md)" in out, out)
    out = go("v-state", state_var="low")
    check("variance: the state alone is read", "VARIANCE=low (from deck-state.json)" in out, out)
    out = go("v-none")
    check("variance: neither → medium, said so", "VARIANCE=medium (from default" in out, out)
    out = go("v-both", brief_var="high", state_var="low")
    check("variance: state and brief disagree → a warning naming both; the state wins",
          "WARN" in out and "low" in out and "high" in out and "VARIANCE=low (from deck-state.json)" in out, out)
    out = go("v-agree", brief_var="low", state_var="low")
    check("variance: state and brief agree → no warning", "WARN" not in out, out)


def test_cadence_waiver(tmp):
    """A fixed storyline can leave no room for a breather: the owner waives `plan.cadence`,
    one run at a time, and nothing else."""
    import json

    deck = os.path.join(tmp, "cadence")
    os.makedirs(deck)
    # high variance allows 3 dense slides in a row: two runs here are too long (02-06, 08-11)
    stems = ["01-cover", "04-a", "05-b", "06-c", "07-d", "08-e", "03-divider", "09-f", "10-g", "11-h", "12-i"]
    rows = "".join(f"| {n} | {n:02d}-s.html | {t} | {'bespoke' if n % 3 == 0 else 'none'} | x | planned |\n"
                   for n, t in enumerate(stems, 1))
    table = "# Design decisions\n## Slides\n| # | File | Template | Visual | Focal | Status |\n|---|---|---|---|---|---|\n"
    open(os.path.join(deck, "design-decisions.md"), "w").write(table + rows)

    def go(*waivers_list):
        path = os.path.join(deck, "waivers.json")
        json.dump(list(waivers_list), open(path, "w"))
        return run("plan_check.py", "--deck-dir", deck, "--variance", "high", "--breather", "01-cover,03-divider")

    why = "the storyline was fixed by the committee before design started"
    first = {"check": "plan.cadence", "slide": "deck", "target": "5 consecutive non-breather slides starting at slide 02",
             "reason": why, "by": "owner"}
    second = dict(first, target="4 consecutive non-breather slides starting at slide 08")
    rc, out = go()
    check("cadence: each run that is too long is its own FAIL, and the waiver route is printed",
          rc == 1 and "5 consecutive" in out and "4 consecutive" in out and '"plan.cadence"' in out, out)
    rc, out = go(first)
    check("cadence: a waiver for one run leaves the other failing",
          rc == 1 and "WAIVED plan.cadence" in out and "1 plan violation" in out and "FAIL  4 consecutive" in out, out)
    rc, out = go(first, second)
    check("cadence: both runs waived → PASS, each printed WAIVED with its reason",
          rc == 0 and out.count("WAIVED plan.cadence") == 2 and why in out and "PASS" in out, out)
    rc, out = go(dict(first, reason="fixed storyline"), second)
    check("cadence: a reason under 20 characters waives nothing",
          rc == 1 and "reason under 20 characters" in out and "FAIL  5 consecutive" in out, out)
    rc, out = go(first, dict(second, target="9 consecutive"))
    check("cadence: a waiver that matches no run is reported stale", rc == 1 and "waiver stale" in out, out)

    sys.path.insert(0, HERE)
    import waivers

    class NoPack:
        def get(self, key, default=None):
            return default

    go(first, second)
    rep = waivers.apply(deck, NoPack(), [])
    check("cadence: the slide gates skip plan.* waivers instead of calling them stale",
          not rep["stale"] and not rep["ignored"], rep)
    open(os.path.join(deck, "design-decisions.md"), "w").write(table + rows.replace("| 05-b |", "| 04-a |"))
    rc, out = go(first, second)
    check("cadence: the waiver does not excuse another plan rule (an adjacent repeat)",
          rc == 1 and "adjacent repeats" in out, out)


def test_shipped_briefs(tmp):
    tpl = open(os.path.join(PLUGIN, "skills", "imprimatur", "templates", "deck-brief-template.md")).read()
    blocks = re.findall(r"```markdown\n(.*?)```", tpl, re.S)
    filled = blocks[-1] if blocks else ""
    rc, out = plan(tmp, "tpl-filled", filled)
    check("the template's filled example passes its own check", rc == 0, out)
    rc, out = plan(tmp, "tpl-blank", blocks[0] if blocks else "")
    check("the template's blank form fails until filled", rc == 1 and "no Deck idea: line" in out, out)
    fixture = open(os.path.join(PLUGIN, "skills", "imprimatur", "evals", "stage-designer", "deck-brief.md")).read()
    rc, out = plan(tmp, "eval-fixture", fixture)
    check("the eval fixture brief carries an idea that passes", rc == 0, out)


def test_titles(tmp):
    deck = os.path.join(tmp, "titles")
    os.makedirs(deck)
    open(os.path.join(deck, "narrative-outline.md"), "w").write("""# Narrative Outline — T
Framework: SCQA — x
Arc: x

## SLIDE 1: Cover
Message:    "Nordwind loses a selling day to every overnight load"
Structure:  cover
## SLIDE 2: The gap
Structure:  two columns
## SLIDE 3: Closing
Message:    [Two decisions unlock the pilot in January]
""")
    rc, out = run("narrative_brief.py", "--deck-dir", deck, "--titles")
    want = ["01  Nordwind loses a selling day to every overnight load", "02  The gap",
            "03  Two decisions unlock the pilot in January"]
    check("--titles: each Message: in order, the heading when none, quotes stripped",
          rc == 0 and out.strip().splitlines() == want, out)
    open(os.path.join(deck, "01-cover.html"), "w").write(
        "<html><head><title>x</title></head><body><h1>Nordwind loses<br>a selling day</h1><h2>sub</h2></body></html>")
    open(os.path.join(deck, "02-gap.html"), "w").write("<html><body><p>no heading</p></body></html>")
    rc, out = run("narrative_brief.py", "--deck-dir", deck, "--titles", "--built")
    check("--titles --built: first <h1> per slide, '(no title)' when none",
          rc == 0 and out.strip().splitlines() == ["01  Nordwind loses a selling day", "02  (no title)"], out)


def test_breathers(tmp):
    """A pack without templateRoles.breather: the gate and plan_check.py judge the same plan.
    Until 2026-12-14 `imprimatur check plan` ran plan_check.py with --deck-dir only, so the
    --breather the phase-4 brief told agents to pass never reached it, and the filename
    fallback did not know big-stat (a minimalist deck: 5 dense slides, slide 07 a big-stat)."""
    import json
    pack = os.path.join(tmp, "no-roles-pack")
    os.makedirs(os.path.join(pack, "templates"))
    ds = json.load(open(os.path.join(PLUGIN, "design-system", "design-system.json"), encoding="utf-8"))
    ds.pop("templateRoles", None)
    json.dump(ds, open(os.path.join(pack, "design-system.json"), "w"))
    for stem in ("01-title", "06-chart", "14-big-stat", "20-pause"):
        open(os.path.join(pack, "templates", stem + ".html"), "w").write("<html></html>")
    env = dict(os.environ, DECK_DESIGN_SYSTEM=pack)
    deck = os.path.join(tmp, "breathers")
    os.makedirs(deck)
    # medium variance: at most 4 dense slides in a row. 02-06 are dense unless 04 (big-stat) or
    # 05 (20-pause, the deck's own breather) counts.
    stems = ["01-title", "06-chart", "06-chart", "14-big-stat", "20-pause", "06-chart", "06-chart"]
    rows = "".join(f"| {n} | {n:02d}-s.html | {t} | {'chart' if t == '06-chart' else 'none'} | x | planned |\n"
                   for n, t in enumerate(stems, 1))
    open(os.path.join(deck, "design-decisions.md"), "w").write(
        "# Design decisions\n## Slides\n| # | File | Template | Visual | Focal | Status |\n|---|---|---|---|---|---|\n" + rows)

    def go(*args, script="plan_check.py"):
        p = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True, env=env)
        return p.returncode, p.stdout + p.stderr

    def state(breathers):
        json.dump({"dials": {"variance": "medium"}, **({"breathers": breathers} if breathers else {})},
                  open(os.path.join(deck, "deck-state.json"), "w"))

    state(None)
    rc, out = go("--deck-dir", deck)
    check("breathers: the filename fallback counts a big-stat (14-big-stat)", "14-big-stat" in out, out)
    # make the deck depend on its own list: 20-pause is a breather only because the deck says so
    stems2 = ["01-title", "06-chart", "07-list", "08-grid", "20-pause", "09-table", "10-steps"]
    rows2 = "".join(f"| {n} | {n:02d}-s.html | {t} | none | x | planned |\n"
                    for n, t in enumerate(stems2, 1))
    open(os.path.join(deck, "design-decisions.md"), "w").write(
        "# Design decisions\n## Slides\n| # | File | Template | Visual | Focal | Status |\n|---|---|---|---|---|---|\n" + rows2)
    rc_p, out_p = go("--deck-dir", deck)
    rc_g, out_g = go("plan", "--deck-dir", deck, script="gates.py")
    check("breathers: without the deck's list both FAIL the cadence",
          rc_p == 1 and rc_g == 1 and "consecutive non-breather" in out_p + out_g, out_p + out_g)
    rc_g, out_g = go("plan", "--deck-dir", deck, "--breather", "01-title,20-pause", script="gates.py")
    check("breathers: `imprimatur check plan --breather` reaches plan_check.py → PASS", rc_g == 0, out_g)
    state(["01-title", "20-pause"])
    rc_p, out_p = go("--deck-dir", deck)
    rc_g, out_g = go("plan", "--deck-dir", deck, script="gates.py")
    check("breathers: deck-state.json `breathers` is read by plan_check.py, said so",
          rc_p == 0 and "from deck-state.json breathers" in out_p, out_p)
    check("breathers: … and by `imprimatur check plan` (no flag) → PASS, the same verdict", rc_g == 0, out_g)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_breathers(tmp)
        test_plan_check(tmp)
        test_variance_source(tmp)
        test_cadence_waiver(tmp)
        test_shipped_briefs(tmp)
        test_titles(tmp)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
