#!/usr/bin/env python3
"""Loops that loop (A8, 2026-12): the `repeat-deeper` recipe runs a cycle's lap once more, faster
and drawn toward the hub, adding a layer as it passes.

    python3 scripts/test_motion_repeat.py [--keep DIR] [--no-browser]

The fixture: a ring of six stations round a hub, an inner ring (the deeper layer) and a hub label;
the scene draws the stations, runs one lap (`travel`, `curve: "ring"`), then `repeat-deeper` of it
(scale 0.5, speed 2) revealing the inner ring with the lap and landing the label last.

Checks
  plan      expand_recipes: the copy keeps the lap's route, takes `inset`, leg and dwell / speed, no
            trail, follows the lap and opens a presenter step; the layer comes with it, the label
            after it; refused by name: no `of`, an id that is not a travel, a token travel, a scale
            or speed out of range; travel_hops measures the deeper lap's hops drawn in
  run       choreograph: the copy, the layer and the label are planned in that order, the deeper lap
            after the first lap, the scene stepped in two (the second lap its own step), the
            catalogue lists the recipe
  runtime   mid-lap the deeper token is inside the ring at about half its radius (the first lap's
            token on it), the same t from a later frame is the same point, the stations are never
            scaled by the deeper lap; harness: 0 findings, --steps 0 findings, --determinism passes
Needs Playwright for the run and runtime parts (skipped without it, or --no-browser).
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
HOUSE = os.path.join(PLUGIN, "design-system")
sys.path.insert(0, HERE)
results = []

CX, CY, R = 960, 600, 300
ST = "".join(f'<circle class="st" cx="{CX + R * math.cos(math.radians(-90 + 60 * k)):.1f}" cy="{CY + R * math.sin(math.radians(-90 + 60 * k)):.1f}" r="30" fill="rgb(48,85,218)"/>'
             for k in range(6))
CYCLE = ('<h1 style="position:absolute;left:200px;top:60px;margin:0;font-size:56px">Every lap makes the next one cheaper</h1>'
         '<svg id="wheel" viewBox="0 0 1920 1080" style="position:absolute;left:0;top:0;width:1920px;height:1080px">'
         f'<circle id="orbit" cx="{CX}" cy="{CY}" r="{R}" fill="none" stroke="rgb(200,210,225)" stroke-width="4"/>'
         f'<circle id="inner" cx="{CX}" cy="{CY}" r="{R // 2}" fill="none" stroke="rgb(131,83,210)" stroke-width="10"/>'
         + ST + f'<text id="hub" x="{CX}" y="{CY + 10}" font-size="30" text-anchor="middle" fill="rgb(34,34,34)">compounds</text></svg>')
PLAIN = '<h1 style="position:absolute;left:200px;top:60px;margin:0;font-size:56px">Next</h1>'
STN = lambda k: f"#wheel circle.st:nth-of-type({k + 3})"
SCENE = {"v": 1, "slides": {"01-cycle.html": {"name": "the-loop-compounds", "recipe": "cycle", "point": "deep-label", "keep": ["title"], "beats": [
    {"id": "orbit", "effect": "fade", "sel": "#orbit, #wheel circle.st", "at": 0.0, "dur": 0.4},
    {"id": "lap", "effect": "travel", "sel": STN(0), "curve": "ring", "center": [CX, CY], "leg": 0.35, "dwell": 0.1,
     "waypoints": [STN(k) for k in (1, 2, 3, 4, 5, 0)], "after": "orbit"},
    {"id": "deep", "effect": "repeat-deeper", "of": "lap", "scale": 0.5, "speed": 2, "reveal": "#inner", "label": "#hub"}]}}}


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-700:]}"))


def plan_checks():
    import choreograph as C
    lap = {"id": "lap", "effect": "travel", "sel": "#a", "waypoints": ["#b", "#c"], "curve": "ring", "leg": 0.6, "dwell": 0.4, "onVisit": ["#x", None], "trail": True}
    rec = {"id": "deep", "effect": "repeat-deeper", "of": "lap", "scale": 0.5, "speed": 2, "reveal": "#inner", "label": "#lbl"}
    sc, ref = C.expand_recipes({"beats": [lap, rec]})
    b = {x["id"]: x for x in sc["beats"]}
    d = b.get("deep-1") or {}
    check("plan: the deeper lap keeps the route, is drawn in (inset 0.5), runs twice as fast, leaves no trail and visits nothing of the first lap",
          not ref and d.get("effect") == "travel" and d.get("waypoints") == ["#b", "#c"] and d.get("curve") == "ring" and d.get("inset") == 0.5
          and d.get("leg") == 0.3 and d.get("dwell") == 0.2 and d.get("trail") is False and "onVisit" not in d, (d, ref))
    check("plan: it follows the lap, opens a presenter step; the layer comes with it, the label lands after it",
          d.get("after") == "lap" and d.get("step") is True and b["deep-layer"].get("with") == "deep-1" and b["deep-layer"]["sel"] == "#inner"
          and b["deep-label"].get("after") == "deep-1" and [x["id"] for x in sc["beats"]] == ["lap", "deep-1", "deep-layer", "deep-label"], sc["beats"])
    sc2, _ = C.expand_recipes({"beats": [lap, dict(rec, reveal=[None, "#p2"], step=False, at=3.0)]})
    d2 = sc2["beats"][1]
    check("plan: a reveal beside the waypoints becomes the deeper lap's onVisit; `step: false` and an own anchor are kept",
          d2.get("onVisit") == [None, "#p2"] and "step" not in d2 and d2.get("at") == 3.0 and "after" not in d2, d2)
    bad = lambda **kw: C.expand_recipes({"beats": [lap, {"id": "tok", "effect": "travel", "token": "#t", "waypoints": ["#b"]}, dict(rec, **kw)]})[1]
    whys = [bad(of=None), bad(of="nope"), bad(of="tok"), bad(scale=0.1), bad(speed=5)]
    check("plan: refused by name — no `of`, not a travel, a token travel, scale and speed out of range",
          all(len(w) == 1 for w in whys) and "give `of`" in whys[0][0][2] and "not a travel" in whys[1][0][2] and "token" in whys[2][0][2]
          and "`scale`" in whys[3][0][2] and "`speed`" in whys[4][0][2], whys)
    geo = {"#a": (0, 0), "#b": (100, 0), "#c": (100, 100)}
    full, deep = C.travel_hops(dict(lap, legS=None), geo), C.travel_hops(d, geo)
    check("plan: travel_hops measures the deeper lap's hops drawn in by its inset",
          [round(x[1], 3) for x in deep] == [round(x[1] * 0.5, 3) for x in full] and deep[0][0] == 0.3, (full, deep))
    import json as _j
    cat = _j.load(open(os.path.join(HERE, "motion", "gestures.json")))
    check("plan: the catalogue lists the recipe and the travel's `inset`", "repeat-deeper" in cat["recipes"] and "inset" in cat["gestures"]["travel"]["params"])


def harness(args):
    return subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py")] + args, capture_output=True, text=True, timeout=900,
                          env=dict(os.environ, DECK_DESIGN_SYSTEM=HOUSE))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    plan_checks()
    if a.no_browser:
        return finish()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("(runtime skipped: playwright not installed)")
        return finish()
    import test_motion_harness as T
    import motion_harness
    root = a.keep or tempfile.mkdtemp(prefix="motion-repeat-")
    deck = os.path.join(root, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    try:
        _, cho = T.build_scene_deck(deck, {"01-cycle.html": CYCLE, "02-next.html": PLAIN}, SCENE, ds_root=HOUSE)
        spec = next(s for s in json.load(open(os.path.join(deck, "motion", "motion.json")))["slides"] if s["file"] == "01-cycle.html")
        by = {b["id"]: b for b in spec["beats"]}
        ids = [b["id"] for b in spec["beats"]]
        lap_end = by["lap"]["at"] + 0.4 + 6 * (0.35 + 0.1) + 0.4
        check("run: the deeper lap, its layer and its label are planned in order, after the first lap",
              all(k in by for k in ("deep-1", "deep-layer", "deep-label")) and ids.index("deep-1") < ids.index("deep-label")
              and by["deep-1"]["at"] >= lap_end - 0.01 and by["deep-label"]["at"] > by["deep-1"]["at"], (ids, [(b["id"], b["at"]) for b in spec["beats"]], (cho.stdout + cho.stderr)[-400:]))
        steps = spec.get("steps") or []
        check("run: the scene is told in two presses, the second lap its own step", len(steps) == 2 and steps[1][0] == "deep-1", steps)
        url = "file://" + os.path.join(deck, "01-cycle.html")
        tok_js = """() => [...document.querySelectorAll('[data-motion-token]')].filter(e => getComputedStyle(e).opacity > 0.9).map(e => {
            const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2, r.width]; })"""
        st_js = "() => [...document.querySelectorAll('#wheel circle.st')].map(e => getComputedStyle(e).transform)"
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=motion_harness.FLAGS)
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            pg.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false})")
            def seek(t):        # (?t= builds the timeline and holds it there: the completion's restore would take the born tokens away)
                pg.goto(url + f"?t={t}", wait_until="load")
                for _ in range(100):
                    if pg.evaluate("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)"):
                        break
                    pg.wait_for_timeout(100)
                pg.wait_for_timeout(100)
            t1, t2 = by["lap"]["at"] + 1.6, by["deep-1"]["at"] + 1.0
            seek(t1); first = pg.evaluate(tok_js)
            seek(t2); deep = pg.evaluate(tok_js); stations = pg.evaluate(st_js)
            pg.evaluate("window.__imprimaturMotion.seek(0.2)"); pg.evaluate(f"window.__imprimaturMotion.seek({t2})"); pg.wait_for_timeout(60)
            again = pg.evaluate(tok_js)
            br.close()
        dist = lambda p: math.hypot(p[0] - CX, p[1] - CY)
        check("runtime: the first lap's token rides the ring, the deeper one about half its radius in, and smaller",
              first and deep and abs(dist(first[0]) - R) < 25 and abs(dist(deep[0]) - R * 0.5) < 25 and deep[0][2] < first[0][2], (first, deep))
        check("runtime: the same t from a later frame is the same point; no station is scaled by the deeper lap",
              deep and again == deep and all(s in ("none", "matrix(1, 0, 0, 1, 0, 0)") for s in stations), (deep, again, stations))
        p = harness([deck, "01-cycle.html", "--no-cache"])
        check("harness: the cycle slide has no finding", p.returncode == 0 and "0 finding(s)" in p.stdout, (p.stdout + p.stderr)[-700:])
        p = harness([deck, "--steps", "--no-cache"])
        check("harness --steps: every settled step without a finding", p.returncode == 0, (p.stdout + p.stderr)[-700:])
        p = harness([deck, "--determinism", "--no-cache"])
        check("determinism: frames are a function of time", p.returncode == 0, (p.stdout + p.stderr)[-500:])
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    return finish()


def finish():
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
