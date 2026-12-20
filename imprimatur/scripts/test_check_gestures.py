#!/usr/bin/env python3
"""check_gestures.py must fail on every kind of drift it claims to catch, and pass on the shipped code.

Each case mutates ONE input (the catalogue, the runtime source, choreograph's effect set, the
viewer's cuts, a pack's motion block) in memory and expects a finding that names the gesture.
No browser. Usage: python3 scripts/test_check_gestures.py
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_gestures as cg
import choreograph  # noqa: E402

RUNTIME_SRC = open(cg.RUNTIME, encoding="utf-8").read()


class Pack:
    def __init__(self, motion):
        self._m, self.name = motion, "seeded"

    def motion(self):
        return self._m


def run(cat=None, src=None, choreo=None, viewer=None, ds_defaults=None):
    cat = cat if cat is not None else json.load(open(cg.CATALOGUE, encoding="utf-8"))
    beats, idle, helpers = cg.runtime_gestures(src if src is not None else RUNTIME_SRC)
    return cg.lint(cat, beats, idle, helpers, choreo=choreo, viewer=viewer, ds_defaults=ds_defaults)


def main():
    base = json.load(open(cg.CATALOGUE, encoding="utf-8"))
    results = []

    def check(name, fails, needle):
        ok = any(needle in f for f in fails) if needle else not fails
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — got {fails[:4]}"))

    check("shipped catalogue, runtime and choreograph agree", run(), None)

    c = copy.deepcopy(base); del c["gestures"]["whip"]
    check("a gesture the runtime plays but the catalogue lacks", run(c), "runtime plays `whip`")
    c = copy.deepcopy(base); c["gestures"]["shimmer"] = dict(base["gestures"]["fade"])
    check("a catalogue gesture the runtime cannot play", run(c), "catalogue lists `shimmer`")
    src = RUNTIME_SRC.replace('      case "rise-rotate":', '      case "tilt":\n        break;\n      case "rise-rotate":', 1)
    check("a new runtime case nobody catalogued", run(src=src), "runtime plays `tilt`")
    src = RUNTIME_SRC.replace('case "breathe":', 'case "sway": break;\n      case "breathe":', 1)
    check("a new idle case nobody catalogued", run(src=src), "runtime idle `sway`")
    # the cover's depth drift (H14)
    c = copy.deepcopy(base); del c["idle"]["depth-drift"]
    check("depth-drift: the runtime plays it, the catalogue lacks it", run(c), "runtime idle `depth-drift`")
    src = RUNTIME_SRC.replace("var DEPTH_MAX_PX = 6;", "var DEPTH_MAX_PX = 12;", 1)
    check("depth-drift: the runtime's travel cap raised past the catalogue's", run(src=src), "idle `depth-drift`: catalogue maxPx 6")
    c = copy.deepcopy(base); c["idle"]["depth-drift"]["templateRoles"] = ["cover", "breather", "closing"]
    check("depth-drift: the catalogue lets it play on a breather", run(c), "templateRoles")
    c = copy.deepcopy(base); c["idle"]["depth-drift"].pop("optIn")
    check("depth-drift: not marked opt-in per pack", run(c), "optIn: motion.coverDepth")
    src = RUNTIME_SRC.replace("Math.abs(+b.px || 4)", "Math.abs(+b.px || +b.amp || 4)", 1)
    check("depth-drift: the runtime reads a parameter the catalogue does not declare", run(src=src), "the runtime reads b.['amp'")
    check("choreograph handles an effect the catalogue lacks",
          run(choreo=cg.choreograph_effects() | {"glitch"}), "choreograph.py handles effect `glitch`")
    check("ds_config's default allowedEffects names an unknown gesture",
          run(ds_defaults=cg.ds_default_effects() | {"bounce"}), "allowedEffects names `bounce`")
    check("viewer.js gains a cut the catalogue lacks",
          run(viewer=cg.viewer_transitions() | {"spin"}), "viewer.js cut `spin`")
    c = copy.deepcopy(base); c["gestures"]["pulse"]["personalities"].append("corporate")
    check("allowlist contradiction: pulse (no-op without textScale) allowed for corporate", run(c), "`pulse`: the runtime makes it a no-op")
    c = copy.deepcopy(base); c["gestures"]["outline-fill"]["personalities"].append("playful")
    check("allowlist contradiction: outline-fill is guarded to premium", run(c), "`outline-fill`: the runtime plays it only for `premium`")
    c = copy.deepcopy(base); c["gestures"]["slam"]["personalities"].append("corporate")
    check("slam transforms text: it may not list a personality whose text only translates and fades", run(c), "`slam` transforms text")
    c = copy.deepcopy(base); c["gestures"]["rise-rotate"]["personalities"].append("premium")
    check("rise-rotate tilts text: not for premium", run(c), "`rise-rotate` transforms text")
    c = copy.deepcopy(base); del c["transitions"]["whip-pan"]["directions"]
    check("a cut the planner lets take a direction (choreograph.DIRECTED_CUTS) the catalogue says takes none", run(c), "transitions with directions")
    c = copy.deepcopy(base); c["transitions"]["push"]["directions"] = ["left", "right"]
    check("a directed cut whose directions differ from choreograph.CUT_DIRS", run(c), "transition `push`: directions")
    c = copy.deepcopy(base); c["heroBudget"]["corporate"] = 3
    check("the hero budget differs from choreograph.PERSONALITIES", run(c), "catalogue heroBudget")
    c = copy.deepcopy(base); c["heroGestures"].remove("snap")
    check("the hero gesture list differs from choreograph.HERO_GESTURES", run(c), "catalogue heroGestures")
    c = copy.deepcopy(base); c["steps"]["pressesPerSlide"] = 2
    check("the step limits differ from choreograph's (presses per slide)", run(c), "catalogue steps")
    c = copy.deepcopy(base); c["steps"]["perSlide"] = [2, 6]
    check("the step limits differ from choreograph's (steps per slide)", run(c), "catalogue steps")
    c = copy.deepcopy(base); del c["steps"]
    check("a catalogue without the step limits", run(c), "catalogue steps")
    # ── one axis per slide: how a gesture travels is the planner's table, and what the runtime case reads
    c = copy.deepcopy(base); c["gestures"]["whip"]["travels"] = "up"
    check("a gesture's `travels` differs from choreograph.TRAVEL (a whip follows the slide's direction)", run(c), '`whip`: travels "up" ≠ choreograph.TRAVEL "dir"')
    c = copy.deepcopy(base); c["gestures"]["fade"]["travels"] = "dir"
    check("a fade does not travel", run(c), "`fade`: travels")
    c = copy.deepcopy(base); c["axis"]["streak"] = 5
    check("the streak limit differs from choreograph.AXIS_STREAK", run(c), "catalogue axis")
    c = copy.deepcopy(base); del c["axis"]
    check("a catalogue without the axis limits", run(c), "catalogue axis")
    src = RUNTIME_SRC.replace("var v1 = along(beat, Math.min(24, dist)); v1 = clampTravel(el, v1.x, v1.y, when(i));", "var v1 = clampTravel(el, 0, Math.min(24, dist), when(i));", 1)
    check("a gesture said to follow `dir` whose runtime case no longer reads the beat's direction (a spring that only rises)", run(src=src) if src != RUNTIME_SRC else [],
          "`spring`: travels \"dir\" — yet the runtime case never reads")
    # … and --deck reads a deck's plan: a slide that mixes directions, and the fourth slide in a row travelling the same way
    import contextlib, io, tempfile
    rising = lambda f, d="up": {"file": f, "steps": [], "beats": [{"id": "b1", "role": "title", "sel": "#t", "effect": "words"}, {"id": "b2", "role": "text", "sel": "#x", "effect": "fade-up", "dir": d}]}
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "motion"))
        json.dump({"language": {"name": "corporate"}, "slides": [rising(f"{i:02d}-s.html") for i in range(1, 5)] + [rising("05-s.html", "left")]},
                  open(os.path.join(tmp, "motion", "motion.json"), "w"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rows = cg.deck_usage(base, tmp)
    ok = (any(r.startswith("04-s.html") and "in a row" in r for r in rows) and any(r.startswith("05-s.html") and "mixed direction" in r for r in rows)
          and len(rows) == 2 and "axis: y/up ×4" in buf.getvalue() and "longest run on one axis and direction 4 (limit 3)" in buf.getvalue())
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  --deck: four slides in a row rising and a slide whose text comes from the side while its title rises are both named" + ("" if ok else f"  — got {rows} {buf.getvalue()[:200]}"))
    # … a director's scene is exempt (2026-12-04): its shapes may come from the side under a rising title, and the
    # slide counts in a run with its auto-planned beats alone; those beats must still share one axis
    scene_beats = [{"id": "boxes", "role": "scene", "sel": ["#a", "#b"], "n": 2, "effect": "spring", "dir": "left"},
                   {"id": "d3", "role": "emphasis", "sel": "#t", "effect": "focus-pull"}]
    up = {"axis": "y", "dir": "up", "from": "layout"}
    directed = lambda f, beats: {"file": f, "steps": [], "scene": "flow", "axis": up, "beats": beats + scene_beats}
    still = [{"id": "b1", "role": "title", "sel": "#t", "effect": "fade"}]
    mixed_auto = [{"id": "b1", "role": "eyebrow", "sel": "#e", "effect": "wipe-right"}, {"id": "b2", "role": "title", "sel": "#t", "effect": "words"}]

    def deck_rows(slides):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "motion"))
            json.dump({"language": {"name": "corporate"}, "slides": slides}, open(os.path.join(tmp, "motion", "motion.json"), "w"))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rows = cg.deck_usage(base, tmp)
        return rows, buf.getvalue()
    rows_a, out_a = deck_rows([rising(f"{i:02d}-s.html") for i in range(1, 4)] + [directed("04-d.html", still), rising("05-s.html"), rising("06-s.html")])
    rows_b, _ = deck_rows([rising("01-s.html"), directed("02-d.html", mixed_auto)])
    rows_c, _ = deck_rows([rising(f"{i:02d}-s.html") for i in range(1, 4)] + [dict(directed("04-d.html", still), scene=None), rising("05-s.html"), rising("06-s.html")])
    ok = (not rows_a and "none ×1" in out_a and "longest run on one axis and direction 3" in out_a
          and [r.split(":")[0] for r in rows_b] == ["02-d.html"] and "mixed direction" in rows_b[0]
          and any(r.startswith("04-d.html") and "in a row" in r for r in rows_c))
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  --deck: a director's scene coming from the side under rising slides is no finding and its slide breaks the run when its own beats only fade;"
          " its auto-planned beats that mix are still named; the same slide without its scene extends the run" + ("" if ok else f"  — got {rows_a} {out_a[:200]} {rows_b} {rows_c}"))
    title = {"id": "b1", "role": "title", "sel": "#t", "effect": "fade"}
    card = {"id": "b2", "role": "card", "sel": ["#a", "#b", "#c"], "n": 3, "effect": "fade"}
    stepped = lambda f, n=3: {"file": f, "beats": [title, card], "steps": [["b1", "b2#1"], ["b2#2"], ["b2#3"]][:n]}
    plain = lambda f: {"file": f, "beats": [title, card], "steps": []}
    man = {"slides": [stepped("01-a.html"), plain("02-b.html"), plain("03-c.html"), plain("04-d.html"), stepped("05-e.html"), plain("06-f.html"), plain("07-g.html"), plain("08-h.html")]}
    sf = choreograph.step_findings(man)
    ok = not sf and choreograph.step_stats(man) == {"slides": 2, "of": 8, "presses": 12, "per_slide": 1.5}
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  step budget: two three-step slides in eight is exactly the budget (12 presses, 1.5 a slide) — nothing raised" + ("" if ok else f"  — got {sf}"))
    man["slides"][6] = stepped("07-g.html", 2)
    sf = choreograph.step_findings(man)
    ok = list(sf) == ["07-g.html"] and "quarter" in sf["07-g.html"]
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  step budget: a third stepped slide in eight is named (about a quarter may be stepped)" + ("" if ok else f"  — got {sf}"))
    man["slides"][6] = plain("07-g.html"); man["slides"][0]["steps"] = [["b2#1"], ["b1", "b2#2"], ["b2#3"]]
    sf = choreograph.step_findings(man)
    ok = list(sf) == ["01-a.html"] and "no title" in sf["01-a.html"]
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  steps: a first step without the title is named" + ("" if ok else f"  — got {sf}"))
    c = copy.deepcopy(base); c["transitions"]["zoom-blur"]["scalesStage"] = "never"
    check("a cut that scales the stage is not marked so", run(c), "scalesStage")
    # the carry cut: an element that travels across the cut
    c = copy.deepcopy(base); del c["transitions"]["carry"]
    check("carry: the viewer plays a `carry` cut the catalogue lacks", run(c), "viewer.js cut `carry`")
    c = copy.deepcopy(base); c["carry"]["perCut"] = 3
    check("carry: the catalogue's elements per cut differ from choreograph.CARRY_MAX", run(c), "catalogue carry.perCut")
    c = copy.deepcopy(base); del c["carry"]
    check("carry: a catalogue without the carry limits", run(c), "catalogue carry.perCut")
    c = copy.deepcopy(base); c["transitions"]["carry"]["link"] = "therefore"
    check("carry: the cut may not answer to a Link (it is planned from a marked pair only)", run(c), "transition `carry` must be planned per pair")
    c = copy.deepcopy(base); c["transitions"]["carry"].pop("planned")
    check("carry: the cut must say it is planned per pair", run(c), "transition `carry` must be planned per pair")
    mv = {"id": "k", "sel": [2, 1], "text": True, "dx": 300.0, "dy": 0.0, "from": [400, 100], "rest": [100, 100]}
    t_, card_, kpi_ = ({"id": "b1", "role": "title", "sel": "#slide > :nth-child(1)", "effect": "fade"},
                       {"id": "b2", "role": "card", "sel": "#slide > :nth-child(2)", "effect": "fade"},
                       {"id": "b3", "role": "kpi", "sel": "#slide > :nth-child(2) > :nth-child(1)", "effect": "fade"})
    good = {"file": "second", "beats": [t_, card_, kpi_], "steps": [["b1", "b2", "b3"], ["b4"]], "transition_in": "carry", "carry": {"from": "first", "move": [mv]}}
    cf = [choreograph.carry_findings(good), choreograph.carry_findings(dict(good, steps=[["b1"], ["b2", "b3"]])),
          choreograph.carry_findings(dict(good, carry={"from": "first", "move": []})), choreograph.carry_findings(dict(good, carry={"from": "first", "move": [mv, mv]}))]
    ok = cf[0] == [] and any("key press" in x for x in cf[1]) and any("no element is carried" in x for x in cf[2]) and any("at most" in x for x in cf[3])
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  carry: a plan whose carried element waits on a step, a carry cut with nothing carried, two elements in one cut are each named" + ("" if ok else f"  — got {cf}"))
    man = {"language": {"name": "corporate"}, "slides": [
        {"file": "01-a.html", "beats": [{"effect": "snap"}]}, {"file": "02-b.html", "beats": [{"effect": "words"}]},
        {"file": "03-c.html", "beats": [{"effect": "snap"}]}, {"file": "04-d.html", "beats": [{"effect": "slam"}]}]}
    hf = choreograph.hero_findings(man)
    ok = "01-a.html" not in hf and "number 2" in hf.get("03-c.html", "") and "04-d.html" in hf and "02-b.html" not in hf
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  hero budget: a corporate plan with three hero gestures names the second and third" + ("" if ok else f"  — got {hf}"))
    man = {"language": {"name": "energetic"}, "slides": [
        {"file": "01-a.html", "beats": [{"effect": "snap"}]}, {"file": "02-b.html", "beats": [{"effect": "slam"}]}, {"file": "03-c.html", "beats": [{"effect": "fade"}]}]}
    hf = choreograph.hero_findings(man)
    ok = list(hf) == ["02-b.html"] and "adjacent" in hf["02-b.html"]
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  hero budget: two hero gestures on adjacent slides fail even inside the budget" + ("" if ok else f"  — got {hf}"))
    # ── the chart gestures: one line each in addBeat, read through their helpers
    c = copy.deepcopy(base); del c["gestures"]["trace"]
    check("a chart gesture the runtime plays but the catalogue lacks", run(c), "runtime plays `trace`")
    c = copy.deepcopy(base); c["gestures"]["grow-bar"]["paints"] = ["scale"]
    check("grow-bar is read through its helper: it writes a rect's geometry, not a scale", run(c), "`grow-bar`: paints ['scale'] ≠ runtime ['geometry', 'opacity']")
    c = copy.deepcopy(base); c["gestures"]["sweep"]["cost"] = "low"
    check("a chart gesture's cost follows from its paints (stroke dashes are medium)", run(c), "`sweep`: cost `low`")
    src = RUNTIME_SRC.replace("beat.origin, own, beat.geo); break;", "beat.origin, own, beat.baseline); break;", 1)
    check("grow-bar reading a parameter its entry does not declare", run(src=src), "reads beat.baseline")
    src = RUNTIME_SRC.replace("    var size = el[A].baseVal.value, pos", "    tl.set(el, { scaleY: 0 }); var size = el[A].baseVal.value, pos", 1)
    check("a scale creeping into grow-bar's helper is seen (the paints no longer match)", run(src=src), "`grow-bar`: paints")
    c = copy.deepcopy(base); c["gestures"]["trace"]["roles"].append("chart-axis")
    check("an unknown chart role", run(c), "unknown roles ['chart-axis']")
    part = lambda i, role, effect, at, dur=0.4, **kw: dict({"id": i, "role": role, "effect": effect, "at": at, "dur": dur, "chart": 0, "sel": "#" + i}, **kw)
    good = {"file": "03-c.html", "beats": [part("f", "chart-frame", "fade", 0.2), part("m", "chart-mark", "grow-bar", 0.6, 0.45, stagger=0.1, n=4),
                                           part("l", "chart-label", "fade-up", 0.9, 0.25, stagger=0.1, n=4), part("a", "chart-note", "trace", 1.9)]}
    cf = choreograph.chart_findings(good)
    ok = not cf
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  chart order: frame, then marks and labels, then the annotation raises nothing" + ("" if ok else f"  — got {cf}"))
    bad = {"file": "03-c.html", "beats": [dict(b, at=0.3) if b["id"] == "m" else (dict(b, at=1.0) if b["id"] == "a" else b) for b in good["beats"]]}
    cf = choreograph.chart_findings(bad)
    ok = len(cf) == 2 and "before the frame has landed (0.60 s)" in cf[0] and "m (chart-mark:grow-bar)" in cf[0] and "annotation" in cf[1]
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  chart order: a mark setting off before its frame has landed, and an annotation before the marks have, are both named" + ("" if ok else f"  — got {cf}"))
    cf = choreograph.chart_findings(dict(bad, scene="director"))
    ok = not cf
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  chart order: a director scene is not judged by the auto plan's rule" + ("" if ok else f"  — got {cf}"))
    c = copy.deepcopy(base); c["gestures"]["fade"]["paints"] = ["opacity", "translate"]
    check("paints drift from what the runtime case writes", run(c), "`fade`: paints")
    c = copy.deepcopy(base); c["gestures"]["wipe-right"]["cost"] = "low"
    check("a cost class that does not follow from the paints", run(c), "`wipe-right`: cost `low`")
    c = copy.deepcopy(base); c["gestures"]["snap"]["blurPx"] = 10
    check("blurPx differs from the runtime's blurPx(…)", run(c), "`snap`: blurPx 10")
    src = RUNTIME_SRC.replace("var w = (beat.weight", "var zz = beat.swing; var w = (beat.weight", 1)
    check("the runtime reads a parameter the entry does not declare", run(src=src), "reads beat.swing")
    c = copy.deepcopy(base); c["gestures"]["whip"]["params"]["speed"] = 2
    check("a declared parameter the runtime never reads", run(c), "declares params ['speed']")
    c = copy.deepcopy(base); c["gestures"]["blur-in"]["notWith"] = []
    check("a one-sided exclusion", run(c), "`focus-pull` excludes `blur-in` but `blur-in` does not")
    c = copy.deepcopy(base); c["gestures"]["fade"]["roles"].append("banner")
    check("an unknown role", run(c), "unknown roles ['banner']")
    c = copy.deepcopy(base); c["gestures"]["slam"]["htmlOnly"] = False
    check("htmlOnly flags drift from HTML_ONLY_EFFECTS", run(c), "htmlOnly flags")
    c = copy.deepcopy(base); c["personalities"].append("whimsical")
    check("personalities differ from choreograph.PERSONALITIES", run(c), "≠ choreograph.PERSONALITIES")
    fails, notes = cg.pack_notes(base, Pack({"allowedEffects": ["fade", "wobble"], "roleEffects": {"title": ["words", "jello"]}, "personality": "corporate"}))
    check("a pack asking for a gesture nobody implements", fails, "names `jello`")
    fails, notes = cg.pack_notes(base, Pack({"allowedEffects": ["fade", "lift"], "roleEffects": {"emphasis": ["lift"]}, "personality": "corporate"}))
    ok = not fails and any("`lift`" in n for n in notes)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  a pack binding a gesture its personality rewrites is a note, not a failure")
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
