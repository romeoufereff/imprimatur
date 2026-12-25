#!/usr/bin/env python3
"""Tests for story_score.py, the story scorecard (no browser).

Two fixture decks of four slides each, written to a temp folder: a "flat" deck (auto plan
only: everything appears, the point arrives 0.2 s after the last arrival, sideways cuts of
mixed kind, three entrance axes, no thesis) and a "told" deck (director scenes with `recipe`
and `point`, a 0.4 s hold before each point, data-encoding beats, one carried element, every
moving cut `push:down` with a `push:up` close, one axis, a thesis). The scorecard must:

  - read the point from the scene's `point`, else the spec's emphasis, else the scene's last
    meaningful beat, and measure the hold before the phrase that lands it;
  - count meaning (trace, grow, count-up, travel …) against beats that only appear;
  - report directed slides, carries, cut-direction consistency against the thesis's `Cut:`,
    the axis spread, and the slides that tell their point: 0 of 4 flat, 4 of 4 told;
  - parse the thesis (motif, cut, carry pairs, `Carry: none — reason`) and name the findings:
    no thesis, points with no hold, no carry and no reason, cuts against the direction;
  - exit 2 on a folder with no motion/motion.json; write --out JSON.
  - join every cut (H13): `carried` with the element's share of the frame (under ⅙ named),
    `subject` when one subject's text holds the other's, `kept`, else `none`; one JOIN line per cut.

Usage:  python3 scripts/test_story_score.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import story_score  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {detail}"))


def beat(id_, role, effect, at, dur, sel, **kw):
    return dict(id=id_, role=role, effect=effect, at=at, dur=dur, sel=sel, **kw)


S = "#slide > :nth-child"


def flat_deck():
    slides = [
        {"file": "01-cover.html", "total_ms": 900, "transition_in": "none", "axis": {"axis": "x", "dir": "left"},
         "emphasis": {"sel": f"{S}(1)"},
         "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)")]},
        {"file": "02-chart.html", "total_ms": 1800, "transition_in": "push", "axis": {"axis": "y", "dir": "up"},
         "emphasis": {"sel": f"{S}(3)"}, "carry": {"from": "01-cover.html", "same": ["b1"], "place": []},
         "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                   beat("b2", "card", "rise", 0.4, 0.4, f"{S}(2)"),
                   beat("b3", "text", "fade-up", 0.7, 0.4, f"{S}(3)")]},       # the point lands with an arrival
        {"file": "03-kpis.html", "total_ms": 1600, "transition_in": "whip-pan", "axis": {"axis": "x", "dir": "right"},
         "emphasis": {"sel": f"{S}(4)"},
         "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                   beat("b2", "card", "fade", 0.3, 0.4, [f"{S}(2)", f"{S}(3)"], stagger=0.06, n=2),
                   beat("b3", "kpi", "fade-up", 0.96, 0.4, f"{S}(4)")]},       # 0.2 s after the last arrival
        {"file": "04-close.html", "total_ms": 1000, "transition_in": "push-depth", "axis": {"axis": "y", "dir": "up"},
         "beats": [beat("b1", "card", "rise", 0.15, 0.5, f"{S}(1)")]},
    ]
    return {"v": 1, "slides": slides, "transitions": {s["file"]: s["transition_in"] for s in slides},
            "axes": {"counts": {"x/left": 1, "y/up": 2, "x/right": 1}}}, {}, None


def told_deck():
    slides = [
        {"file": "01-cover.html", "total_ms": 1500, "transition_in": "none", "axis": {"axis": "y", "dir": "up"},
         "scene": "the-lamps-search", "emphasis": {"sel": f"{S}(1)"},
         "beats": [beat("b1", "title", "blur-in", 0.15, 0.35, f"{S}(1)"),
                   beat("beam", "scene", "turn", 0.2, 0.9, f"{S}(2)")]},
        {"file": "02-chart.html", "total_ms": 3400, "transition_in": "push:down", "axis": {"axis": "y", "dir": "up"},
         "scene": "benchmark-falls-ours-peels-away",
         "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                   beat("frame", "scene", "fade", 0.4, 0.3, f"{S}(2) > :nth-child(1)"),
                   beat("bench", "scene", "trace", 0.75, 0.8, f"{S}(2) > :nth-child(2)"),
                   beat("ours", "scene", "trace", 1.95, 0.8, f"{S}(2) > :nth-child(3)"),   # 0.4 s after the benchmark
                   beat("gap", "scene", "draw", 3.15, 0.35, f"{S}(2) > :nth-child(4)")]},   # 0.4 s after ours
        {"file": "03-kpis.html", "total_ms": 2600, "transition_in": "push:down", "axis": {"axis": "y", "dir": "up"},
         "scene": "who-then-how-long", "emphasis": {"sel": f"{S}(3)"},
         "carry": {"from": "02-chart.html", "move": [{"id": "gap", "size": [400.0, 60.0]}]},
         "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                   beat("who", "scene", "fade-up", 0.5, 0.4, f"{S}(2)"),
                   beat("hero", "scene", "count-up", 1.3, 1.0, f"{S}(3)", text="52 min"),   # 0.4 s after who
                   beat("rest", "scene", "fade-up", 2.3, 0.3, [f"{S}(4)", f"{S}(5)"], n=2)]},
        {"file": "04-close.html", "total_ms": 2000, "transition_in": "push:up", "axis": {"axis": "y", "dir": "up"},
         "scene": "surfacing",
         "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                   beat("l1", "scene", "fade-up", 0.9, 0.3, f"{S}(2)", text="52 min to recover, every time"),
                   beat("l2", "scene", "fade-up", 1.15, 0.3, f"{S}(3)"),
                   beat("l3", "scene", "fade-up", 1.4, 0.3, f"{S}(4)")]},
    ]
    director = {"v": 1, "slides": {
        "02-chart.html": {"name": "benchmark-falls-ours-peels-away", "recipe": "comparison", "point": "gap"},
        "03-kpis.html": {"name": "who-then-how-long", "recipe": "kpi-row"},
        "04-close.html": {"name": "surfacing", "recipe": "close"},
    }}
    thesis = ("# Motion Thesis — Test\n\n"
              "Motif:      descent — every slide is one level deeper into the evidence\n"
              "Cut:        push:down — the board sinks with the crew\n"
              "Close cut:  push:up — surfacing with the vote\n"
              "Carry:      02-chart.html → 03-kpis.html: the gap bracket, same shape at the same size\n"
              "Carry:      none — no second element is the same on two neighbouring slides\n"
              "Echo:       none — the close is the ask; the cover has no line it repeats\n"
              "Hold:       0.3–0.5 s\n")
    return {"v": 1, "slides": slides, "transitions": {s["file"]: s["transition_in"] for s in slides},
            "axes": {"counts": {"y/up": 4}}}, director, thesis


def write_deck(root, name, plan, director, thesis):
    d = os.path.join(root, name)
    os.makedirs(os.path.join(d, "motion"))
    json.dump(plan, open(os.path.join(d, "motion", "motion.json"), "w"))
    if director:
        for scene in director["slides"].values():        # a scene without beats is refused (scene_files.py)
            scene.setdefault("beats", [{"id": "b", "effect": "fade", "sel": "#b", "at": 0}])
        json.dump(director, open(os.path.join(d, "motion", "director.json"), "w"))
    if thesis:
        open(os.path.join(d, "motion-thesis.md"), "w").write(thesis)
    return d


def main():
    root = tempfile.mkdtemp(prefix="story-score-")
    try:
        flat = write_deck(root, "flat", *flat_deck())
        told = write_deck(root, "told", *told_deck())
        rf, rt = story_score.score(flat), story_score.score(told)
        f, t = rf["deck"], rt["deck"]
        fs, ts = {s["file"]: s for s in rf["slides"]}, {s["file"]: s for s in rt["slides"]}

        # D9: a visual slide whose point only appears does not tell, a text slide may fade its point
        spec = {"file": "05-chart.html", "scene": "s5", "beats": [
            beat("bars", "content", "fade", 0.3, 0.4, S + "(2)"),
            beat("axis", "content", "draw", 0.3, 0.4, S + "(3)"),
            beat("gap", "content", "fade", 1.5, 0.4, S + "(4)")]}
        scene = {"point": "gap"}
        faded = story_score.score_slide(4, spec, scene, {"Visual": "chart, two bars"})
        text = story_score.score_slide(4, spec, scene, {"Visual": "none"})
        spec["beats"][2]["effect"] = "grow-bar"
        grown = story_score.score_slide(4, spec, scene, {"Visual": "chart, two bars"})
        check("D9: a chart slide whose point lands by a fade is FADES and does not tell; the same on a text slide tells; "
              "grown, it tells", faded["verdict"] == "FADES" and not faded["tells"] and text["verdict"] == "TELLS"
              and text["tells"] and grown["verdict"] == "TELLS", (faded["verdict"], text["verdict"], grown["verdict"]))
        check("flat deck: 0 of 4 slides tell their point", f["tells"] == 0, f["tells"])
        check("told deck: 4 of 4 slides tell their point (the cover by its motif, the close by its staged order)", t["tells"] == 4,
              [s["file"] for s in rt["slides"] if s["tells"]])
        check("flat: the point arriving with an arrival has no hold", (fs["02-chart.html"]["hold_s"] or 0) <= 0,
              fs["02-chart.html"]["hold_s"])
        check("flat: the auto emphasis 0.2 s after the last arrival measures 0.2 s",
              abs((fs["03-kpis.html"]["hold_s"] or 0) - 0.2) < 0.011, fs["03-kpis.html"]["hold_s"])
        # decor never shortens the hold (2026-12-19: a kept top bar landing at 0.89 s made a 0.48 s hold read 0.09 s)
        def deco(**over):
            sp = {"file": "05-x.html", "scene": "s", "total_ms": 1500, "carry": {"from": "04-close.html", "same": [], "place": []},
                  "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                            beat("bar", "card", "fade", 0.59, 0.3, f"{S}(2)"),          # a kept top bar, no words
                            beat("pt", "scene", "trace", 0.98, 0.6, f"{S}(3)")]}
            for k_, v_ in over.items():
                sp["beats"][1][k_] = v_
            return story_score.hold_before(sp, sp["beats"][2])
        same = {"file": "05-x.html", "total_ms": 1500, "carry": {"from": "04-close.html", "same": ["kept"], "place": []},
                "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                          beat("kept", "text", "fade", 0.59, 0.3, f"{S}(2)", text="Q3 review"),
                          beat("pt", "kpi", "count-up", 0.98, 0.6, f"{S}(3)")]}
        moved = dict(same, carry={"from": "04-close.html", "same": [], "place": [], "move": [{"id": "logo", "sel": [f"{S}(2)"]}]})
        got = {"decor": deco(), "worded": deco(text="Revenue"), "meaning": deco(effect="draw"),
               "same": story_score.hold_before(same, same["beats"][2]), "moved": story_score.hold_before(moved, moved["beats"][2]),
               "plain": story_score.hold_before(dict(same, carry={}), same["beats"][2])}
        check("hold: a kept decor beat (no words, no meaning) and kept chrome (carry.same, a carried element) do not cut the hold; "
              "a kept beat with words or meaning still does",
              got == {"decor": 0.48, "worded": 0.09, "meaning": 0.09, "same": 0.48, "moved": 0.48, "plain": 0.09}, got)
        c = ts["02-chart.html"]
        check("told: the scene's `point` names the point beat and its recipe is recorded",
              c["point"] == "gap" and c["point_from"] == "scene point" and c["order"] == "scene:comparison", c)
        check("told: 0.4 s hold before the gap", abs(c["hold_s"] - 0.4) < 0.011, c["hold_s"])
        k = ts["03-kpis.html"]
        check("told: the spec's emphasis picks the beat that brings only the target (count-up), 0.4 s hold",
              k["point"] == "hero" and abs(k["hold_s"] - 0.4) < 0.011, k)
        check("told: the close's point is its last line, and the overlapping lines are one phrase after the title",
              ts["04-close.html"]["point"] == "l3" and abs(ts["04-close.html"]["hold_s"] - 0.4) < 0.011,
              ts["04-close.html"])
        check("meaning: trace/draw count, fades do not (chart 3 of 4 scene beats)",
              abs(c["meaning"] - 0.75) < 0.01 and fs["02-chart.html"]["meaning"] == 0.0, (c["meaning"], fs["02-chart.html"]["meaning"]))
        check("deck: directed 0 → 4, carries 0 → 1", f["directed"] == 0 and t["directed"] == 4 and
              f["carries"] == 0 and t["carries"] == 1, (f["directed"], t["directed"], f["carries"], t["carries"]))
        check("cuts: the told deck moves down on every inner cut (consistency 1.0 against the thesis), the close is the bookend",
              t["cut_dir"] == "down" and t["cut_consistency"] == 1.0 and t["close_cut"] == "push:up", t)
        check("cuts: legacy sideways cuts read as `right`; no thesis → the most common direction",
              f["cut_dir"] == "right" and f["cut_consistency"] == 1.0 and f["cuts_moving"] == 2, f)
        check("axes: flat spreads over 3, told over 1", f["axis_spread"] == 3 and t["axis_spread"] == 1 and
              t["axis_dominant_share"] == 1.0, (f["axes"], t["axes"]))
        th = t["thesis"]
        check("thesis parsed: motif, cut, direction, one carry pair",
              th["motif"] == "descent" and th["cut"] == "push:down" and th["cut_dir"] == "down" and len(th["carries"]) == 1, th)

        ff = story_score.findings(rf)
        check("findings (flat): no thesis, points with no hold, no carry and no reason",
              any("no motion-thesis.md" in x for x in ff) and any("no 0.3 s hold" in x for x in ff)
              and any("no carried element" in x for x in ff), ff)
        check("findings (told): none", story_score.findings(rt) == [], story_score.findings(rt))
        # the join test on every cut (H13)
        jt, jf = {j["cut"]: j for j in rt["joins"]}, {j["cut"]: j for j in rf["joins"]}
        check("joins (told): 2→3 carries `gap`, 400 px wide = 0.21 of the frame, big enough to follow",
              jt["2→3"]["join"] == "carried" and jt["2→3"]["carried"] == "gap" and jt["2→3"]["share"] == 0.208 and jt["2→3"]["big_enough"] is True, jt["2→3"])
        check("joins (told): 3→4 joins by subject (the close opens on the number the KPI slide landed last)",
              jt["3→4"]["join"] == "subject" and jt["3→4"]["last_a"]["id"] == "hero" and jt["3→4"]["first_b"]["id"] == "l1", jt["3→4"])
        check("joins (flat): 1→2 keeps the title in place (`kept`), the other cuts join nothing; the deck line counts them",
              jf["1→2"]["join"] == "kept" and jf["2→3"]["join"] == jf["3→4"]["join"] == "none" and f["joined"] == 1 and t["joined"] == 2,
              (jf, f["joined"], t["joined"]))
        small = told_deck()
        small[0]["slides"][2]["carry"]["move"][0]["size"] = [120.0, 40.0]
        rs = story_score.score(write_deck(root, "small", *small))
        check("joins: a carried element under 1/6 of the frame is named (share 0.06, a finding)",
              rs["joins"][1]["big_enough"] is False and rs["deck"]["joins_small"] == 1
              and any("under ⅙ of the frame" in x and "2→3" in x for x in story_score.findings(rs)), (rs["joins"][1], story_score.findings(rs)))
        check("joins: the text report has one JOIN line per cut", story_score.text_report(dict(rt, findings=[])).count("\nJOIN ") == 3)

        # a thesis that says why nothing is carried, and a cut against its direction
        plan, director, thesis = told_deck()
        for s in plan["slides"]:
            s.pop("carry", None)
        plan["transitions"]["03-kpis.html"] = "push"
        thesis = thesis.replace("Carry:      02-chart.html → 03-kpis.html: the gap bracket, same shape at the same size",
                                "Carry:      none — no element is the same on two neighbouring slides")
        r = story_score.score(write_deck(root, "reason", plan, director, thesis))
        fr = story_score.findings(r)
        check("`Carry: none — reason` is read and silences the carry finding",
              r["deck"]["thesis"]["carry_none_reason"] == "no element is the same on two neighbouring slides"
              and not any("no carried element" in x for x in fr), (r["deck"]["thesis"], fr))
        check("a sideways cut in a `down` deck is named, consistency 0.5",
              r["deck"]["cut_consistency"] == 0.5 and any("03-kpis.html" in x and "against down" in x for x in fr), fr)

        # `imprimatur check motion` adds the scorecard as warnings, never as a FAIL
        import gates
        wf, wt = gates.story_warnings(flat), gates.story_warnings(told)
        check("check motion: the estimate and findings are warnings (flat), the estimate alone (told)",
              wf and wf[0].startswith("story: 0/4") and len(wf) > 1 and wt and wt[0].startswith("story: 4/4") and len(wt) == 1,
              (wf, wt))
        check("check motion: a deck the scorecard cannot read gives no warning, no error",
              gates.story_warnings(os.path.join(root, "nowhere")) == [])

        # (2026-12-19) the pairs the thesis names, against what the slides carry; the close's echo of the cover
        plan, director, thesis = told_deck()
        thesis = thesis.replace("Carry:      none — no second element is the same on two neighbouring slides\n",
                                "Carry:      03-kpis.html → 04-close.html: the 52 min figure\n"
                                "Carry:      slide 1 → slide 3: the lamp\n")
        thesis = thesis.replace("Echo:       none — the close is the ask; the cover has no line it repeats\n",
                                "Echo:       the cover's last line, word for word, on the close\n")
        rc = story_score.score(write_deck(root, "pairs", plan, director, thesis))
        tc, fc = rc["deck"]["thesis_carry"], story_score.findings(rc)
        check("thesis carry: the 2→3 pair is carried, 3→4 is not marked (named), 1→3 is not adjacent; the echo is missing",
              [p_["state"] for p_ in tc["pairs"]] == ["carried", "not marked", "not adjacent"] and tc["echo"] == "missing"
              and any("never built the pair" in x and "03-kpis.html → 04-close.html" in x for x in fc)
              and any("thesis echo not built" in x for x in fc), (tc, fc))
        d_ = os.path.join(root, "pairs")
        open(os.path.join(d_, "03-kpis.html"), "w").write('<div data-carry="fig">52 min</div>')
        open(os.path.join(d_, "04-close.html"), "w").write('<div data-carry="fig">52 min</div>')
        plan["slides"][0]["beats"].append(beat("line", "subtitle", "fade", 0.5, 0.3, f"{S}(3)", text="The slice is done."))
        plan["slides"][3]["beats"].append(beat("line", "scene", "fade", 1.8, 0.3, f"{S}(5)", text="The slice is done."))
        json.dump(plan, open(os.path.join(d_, "motion", "motion.json"), "w"))
        rc = story_score.score(d_)
        check("thesis carry: marked on both slides but not in the plan → `refused`; the close repeating the cover's line → echoed",
              rc["deck"]["thesis_carry"]["pairs"][1]["state"] == "refused" and rc["deck"]["thesis_carry"]["echo"] == "echoed",
              rc["deck"]["thesis_carry"])
        check("thesis carry: pairs written as `slide 4 → slide 5` and `4 → 5: …` are read",
              story_score.pair_slides("slide 4 → slide 5: the bar") == (4, 5) and story_score.pair_slides("4 → 5: x") == (4, 5)
              and story_score.pair_slides("none") is None)

        # (2026-12-19) the hold is measured from when the beat before LOOKS at rest: an eased
        # arrival covers 95 % of its change in SETTLE[ease] of its length; travel keeps its span
        sp = {"file": "x.html", "easing": {"in": "expo.out", "move": "power3.inOut"},
              "beats": [beat("a", "scene", "fade-up", 0.0, 0.5, f"{S}(2)"),
                        beat("pt", "scene", "spotlight", 0.75, 1.0, f"{S}(3)")]}
        h_eased = story_score.hold_before(sp, sp["beats"][1])
        sp["beats"][0]["effect"] = "travel"
        sp["beats"][0]["along"] = f"{S}(4)"
        h_travel = story_score.hold_before(sp, sp["beats"][1])
        check("hold: 0.25 s after a 0.5 s expo.out arrival reads 0.53 s (it looked still from 0.22 s); a travel keeps its span (one phrase with the point)",
              abs(h_eased - 0.534) < 0.002 and h_travel is None, (h_eased, h_travel))

        # (2026-12-19) the order rules from the blind motion critic: ORDER instead of TELLS
        plan, director, thesis = told_deck()
        chart = plan["slides"][1]
        chart["beats"][2:4] = [beat("lines", "scene", "trace", 0.75, 1.2, [f"{S}(2) > :nth-child(2)", f"{S}(2) > :nth-child(3)"], n=2)]
        chart["beats"][-1]["at"] = 2.35
        ro = story_score.score(write_deck(root, "together", plan, director, thesis))
        o = {s["file"]: s for s in ro["slides"]}["02-chart.html"]
        check("comparison: both series in one trace beat (Z-03) → ORDER, not TELLS, with the reason",
              o["verdict"] == "ORDER" and not o["tells"] and "benchmark must land alone" in o["order_faults"][0]
              and ro["deck"]["tells"] == 3 and ro["deck"]["out_of_order"] == 1, o)
        plan, director, thesis = told_deck()
        plan["slides"][1]["beats"][3]["at"] = 1.2          # ours starts before the benchmark (0.75 + 0.8) lands
        plan["slides"][1]["beats"][4]["at"] = 2.45
        o = {s["file"]: s for s in story_score.score(write_deck(root, "early", plan, director, thesis))["slides"]}["02-chart.html"]
        check("comparison: our line starting before the benchmark lands → ORDER",
              o["verdict"] == "ORDER" and "before the benchmark `bench` lands" in o["order_faults"][0], o)
        # reveal: the point's destination ("the drop to the lower ring") drawn before the drop (Z-05, X-05)
        loop = {"file": "05-loop.html", "total_ms": 3000, "transition_in": "push:down", "scene": "lap-then-drop",
                "beats": [beat("b1", "title", "lines-mask", 0.15, 0.35, f"{S}(1)"),
                          beat("ring", "scene", "draw", 0.4, 0.5, f"{S}(2) > :nth-child(1)"),
                          beat("lower", "scene", "draw", 1.0, 0.5, f"{S}(2) > :nth-child(2)"),
                          beat("drop", "scene", "draw", 1.9, 0.5, f"{S}(2) > :nth-child(3)")]}
        scene = {"name": "lap-then-drop", "recipe": "process-loop", "point": "drop", "beats": [
            {"id": "ring", "effect": "draw", "sel": "path[data-ring='upper']"}, {"id": "lower", "effect": "draw", "sel": "path[data-ring='lower']"},
            {"id": "drop", "effect": "draw", "sel": "path[data-connector='descend-drop']"}]}
        rows = "\n## Per slide\n\n| # | Point | Recipe | Order |\n|---|---|---|---|\n| 5 | the drop to the lower ring | process-loop | lap → hold → drop |\n"

        def loop_deck(name, beats_at):
            plan, director, thesis = told_deck()
            sl = json.loads(json.dumps(loop))
            for b in sl["beats"]:
                b["at"] = beats_at.get(b["id"], b["at"])
            plan["slides"].insert(4, sl)
            director["slides"]["05-loop.html"] = scene
            return {s["file"]: s for s in story_score.score(write_deck(root, name, plan, director, thesis + rows))["slides"]}
        bad = loop_deck("reveal-bad", {})["05-loop.html"]
        good = loop_deck("reveal-good", {"drop": 1.3, "lower": 2.2})["05-loop.html"]
        check("reveal: the lower ring on screen before the drop that reveals it → ORDER; the drop first, then the ring → no fault",
              bad["verdict"] == "ORDER" and "`lower` (lower)" in bad["order_faults"][0] and good["order_faults"] == [],
              (bad, good))
        check("thesis rows: read by their header (a table with other columns still gives the point)",
              story_score.load_thesis_rows(os.path.join(root, "reveal-bad"))[5]["recipe"] == "process-loop")

        # the CLI: text table, --out JSON, exit 2 without a plan
        out = os.path.join(root, "out", "score.json")
        p = subprocess.run([sys.executable, os.path.join(HERE, "story_score.py"), told, "--out", out],
                           capture_output=True, text=True)
        check("CLI: text table with the estimate, --out writes JSON",
              p.returncode == 0 and "4/4 slides tell their point" in p.stdout and
              json.load(open(out))["deck"]["tells"] == 4, p.stdout + p.stderr)
        os.makedirs(os.path.join(root, "empty"))
        p = subprocess.run([sys.executable, os.path.join(HERE, "story_score.py"), os.path.join(root, "empty")],
                           capture_output=True, text=True)
        check("CLI: exit 2 on a folder with no motion/motion.json", p.returncode == 2 and "motion.json" in p.stderr,
              (p.returncode, p.stderr))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
