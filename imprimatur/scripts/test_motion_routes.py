#!/usr/bin/env python3
"""Scene defects around a travel's route, on fixtures (the first two from the game-studio example deck, 2026-12-14):

    python3 scripts/test_motion_routes.py [--keep DIR]

  line route    a travel told to ride a straight <line> (`along`) threw inside GSAP's render and
                took the slide's whole timeline down: MotionPathPlugin reads path data from a
                <path> only. The lamp must ride the line from gate A to gate B, seekable, with no
                page error.
  spring icon   a token riding a path (`along`) whose visit springs in an icon with its own transform (`translate(…)
                scale(…)`, an SVG icon placed and sized in the markup) wiped that transform: GSAP
                re-serialised it without the scale. The icon must keep its size at every sample of
                the spring, and its own transform attribute as authored at the end.
  born token    a plain travel's own dot, and the trail marks it leaves, crossing stations that are
                already on stage: the stations do not move, so motion_harness.py reports nothing
                (hopping, and riding a path). A station that really changes while the dot is on it
                (a pulse) is still MOVES AFTER LANDING, and it alone.
Each slide is held with ?t=0 and seeked (the runtime's own hook), so every check is a frame of
the timeline. The deck is on the house pack with a playful personality (text may scale: the
visit's spring scales what it reveals). Needs Playwright (prints "skipped" without it).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
results = []

LINE = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">The lamp rides the line</h1>'
        '<svg id="map" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
        '<line id="road" x1="100" y1="300" x2="1400" y2="300" stroke="rgb(120,120,120)" stroke-width="4"/>'
        '<circle id="gateA" cx="100" cy="300" r="20" fill="rgb(40,90,160)"/>'
        '<circle id="gateB" cx="1400" cy="300" r="20" fill="rgb(40,90,160)"/></svg>')
ICON = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Each station lights up</h1>'
        '<svg id="net" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
        '<circle id="home" cx="150" cy="300" r="18" fill="rgb(40,90,160)"/>'
        '<path id="link" d="M 150 300 C 400 200, 600 200, 800 300" fill="none" stroke="rgb(120,120,120)" stroke-width="4"/>'
        '<circle id="st1" cx="800" cy="300" r="30" fill="rgb(220,220,220)"/>'
        '<g id="icon" transform="translate(770 200) scale(2)"><rect width="30" height="30" rx="6" fill="rgb(200,80,60)"/></g></svg>')
# three drawings placed at their own scale, one for each wipe (2026-12-24: they faded, whatever the scene said)
WIPED = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Three crates come off the truck</h1>'
         '<svg id="yard" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
         + "".join(f'<g id="w{k}" transform="translate({100 + 500 * k} 150) scale(0.5)"><rect width="600" height="400" fill="rgb(200,80,60)"/>'
                   '<circle cx="300" cy="200" r="80" fill="rgb(40,90,160)"/></g>' for k in range(3)) + '</svg>')
SLIDES = {"01-line.html": LINE, "02-icon.html": ICON, "03-wiped.html": WIPED}
SCENE = {"v": 1, "slides": {
    "01-line.html": {"keep": ["title"], "beats": [
        {"id": "gates", "effect": "fade", "sel": "#map circle", "at": 0.0, "dur": 0.3},
        {"id": "road", "effect": "draw", "sel": "#road", "at": 0.2, "dur": 0.5},
        {"id": "lamp", "effect": "travel", "sel": "#gateA", "along": "#road", "dur": 1.0, "at": 0.8, "end": "stay"}]},
    "02-icon.html": {"keep": ["title"], "beats": [
        {"id": "net", "effect": "fade", "sel": ["#home", "#st1"], "at": 0.0, "dur": 0.3},
        {"id": "run", "effect": "travel", "sel": "#home", "along": "#link", "onVisit": ["#icon"], "visitEffect": "spring",
         "dur": 0.6, "at": 0.5}]},
    "03-wiped.html": {"keep": ["title"], "beats": [
        {"id": e, "effect": e, "sel": f"#w{k}", "at": 0.2 + 0.2 * k, "dur": 0.4} for k, e in enumerate(("wipe-right", "wipe-up", "wipe-down"))]}}}


# ── the token a plain travel makes, over stations already on stage (1.16.0) ──
# Orange dot, blue stations: s2 is passed through (`via`), s3 is a stop (it gets a trail mark).
STATIONS = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">The order visits every station</h1>'
            '<svg id="row" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
            '<path id="rail" d="M 150 300 L 1350 300" fill="none" stroke="rgb(120,120,120)" stroke-width="4"/>'
            + "".join(f'<circle id="s{k + 1}" cx="{150 + 400 * k}" cy="300" r="40" fill="rgb(40,90,160)"/>' for k in range(4)) + '</svg>')
_ON_STAGE = {"id": "stations", "effect": "fade", "sel": "#row circle", "at": 0.0, "dur": 0.3, "stagger": 0.1}
_RAIL = {"id": "rail", "effect": "draw", "sel": "#rail", "at": 0.0, "dur": 0.4}
_HOP = {"id": "run", "effect": "travel", "sel": "#s1", "waypoints": ["#s2", "#s3", "#s4"], "via": [0], "r": 24, "fill": "rgb(240,130,20)",
        "leg": 0.5, "dwell": 0.3, "at": 0.8}
_RIDE = {"id": "run", "effect": "travel", "sel": "#s1", "along": "#rail", "r": 24, "fill": "rgb(240,130,20)", "dur": 1.6, "at": 0.8}
BORN_SLIDES = {"01-hop.html": STATIONS, "02-ride.html": STATIONS}
BORN_SCENE = {"v": 1, "slides": {"01-hop.html": {"keep": ["title"], "beats": [_ON_STAGE, _RAIL, _HOP]},
                                 "02-ride.html": {"keep": ["title"], "beats": [_ON_STAGE, _RAIL, _RIDE]}}}
# the same ride, and s2 pulses to 1.5 × while the dot is passing it (only a pack where things may scale plays a pulse)
REAL_SLIDES = {"01-real.html": STATIONS}
REAL_SCENE = {"v": 1, "slides": {"01-real.html": {"keep": ["title"], "beats": [
    _ON_STAGE, _RAIL, _RIDE, {"id": "jump", "effect": "pulse", "sel": "#s2", "scale": 1.5, "at": 1.3, "dur": 0.6}]}}}


def harness(deck, pack):
    """motion_harness.py over every slide → {file: [finding, …]}"""
    p = subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py"), deck, "--no-cache", "--json"], capture_output=True, text=True,
                       timeout=900, env=dict(os.environ, DECK_DESIGN_SYSTEM=pack))
    try:
        return {r["file"]: r["findings"] or ([r["error"]] if r.get("error") else []) for r in json.loads(p.stdout)}
    except (ValueError, KeyError):
        return {"error": [(p.stdout + p.stderr)[-600:]]}


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-700:]}" if detail and not ok else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep")
    a = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("skipped: playwright not installed")
        return 0
    import test_motion_harness as T
    root = a.keep or tempfile.mkdtemp(prefix="motion-routes-")
    deck = os.path.join(root, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    try:
        # A pack whose personality lets text scale (playful): there the visit's spring scales what it
        # reveals, the case that wiped the icon (the game-studio deck was energetic then). The house
        # pack, with only its motion personality changed; every other file is the house pack's own.
        pack = os.path.join(root, "playful-pack")
        os.makedirs(pack, exist_ok=True)
        house = os.path.join(os.path.dirname(HERE), "design-system")
        for name in os.listdir(house):
            if name != "design-system.json" and not os.path.exists(os.path.join(pack, name)):
                os.symlink(os.path.join(house, name), os.path.join(pack, name))
        dsj = json.load(open(os.path.join(house, "design-system.json"), encoding="utf-8"))
        dsj["motion"] = dict(dsj["motion"], personality="playful")
        json.dump(dsj, open(os.path.join(pack, "design-system.json"), "w", encoding="utf-8"))
        T.build_scene_deck(deck, SLIDES, SCENE, ds_root=pack)
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            centre = """(sel) => { const t = document.querySelector(sel); if (!t) return null; const r = t.getBoundingClientRect();
                return [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2), Math.round(r.width)]; }"""

            # ── line route ──
            line = "file://" + os.path.join(deck, "01-line.html")
            pg.goto(line + "?static=1", wait_until="networkidle")
            a_x, b_x = pg.evaluate(centre, "#gateA")[0], pg.evaluate(centre, "#gateB")[0]
            pg.goto(line + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=20000)
            track, ldur = [], pg.evaluate("window.__imprimaturMotion.tl.duration()")
            for t in [round(ldur * k / 10, 3) for k in range(4, 11)]:
                try:
                    pg.evaluate(f"window.__imprimaturMotion.seek({t})")
                    track.append(pg.evaluate(centre, "#map [data-motion-token]"))
                except Exception as e:      # (the render threw: the seek itself fails)
                    errs.append(str(e)[:200])
                    track.append(None)
            xs = [p[0] for p in track if p]
            check("line route: the lamp rides the <line> from gate A to gate B, no page error",
                  not errs and len(xs) == len(track) and all(b >= a_ for a_, b in zip(xs, xs[1:]))
                  and abs(xs[0] - a_x) < 60 and abs(xs[-1] - b_x) < 8, (errs[:2], track, a_x, b_x))

            # ── spring icon ──
            errs.clear()
            icon = "file://" + os.path.join(deck, "02-icon.html")
            pg.goto(icon + "?static=1", wait_until="networkidle")
            rest = pg.evaluate(centre, "#icon")
            authored = pg.evaluate("document.getElementById('icon').getAttribute('transform')")
            pg.goto(icon + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=20000)
            dur = pg.evaluate("window.__imprimaturMotion.tl.duration()")
            sizes = []
            for k in range(1, 13):
                t = round(dur * k / 12, 3)
                pg.evaluate(f"window.__imprimaturMotion.seek({t})")
                op = pg.evaluate("+getComputedStyle(document.getElementById('icon')).opacity")
                if op > 0.05:
                    sizes.append((t, pg.evaluate(centre, "#icon")[2]))
            pg.evaluate("window.__imprimaturMotion.toEnd()")
            pg.wait_for_timeout(100)
            end_tf = pg.evaluate("document.getElementById('icon').getAttribute('transform')")
            end_box = pg.evaluate(centre, "#icon")

            # ── wipes on scaled drawings ──
            wiped, state = "file://" + os.path.join(deck, "03-wiped.html"), """() => [0, 1, 2].map(k => { const g = document.getElementById('w' + k),
                c = getComputedStyle(g), r = g.getBoundingClientRect(); return [+c.opacity, c.clipPath, g.getAttribute('transform'), Math.round(r.left), Math.round(r.top), Math.round(r.width)]; })"""
            pg.goto(wiped + "?static=1", wait_until="networkidle")
            still = pg.evaluate(state)
            pg.goto(wiped + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=20000)
            way = []
            for k in range(3):
                pg.evaluate(f"window.__imprimaturMotion.seek({0.2 + 0.2 * k + 0.08})")
                way.append(pg.evaluate(state)[k])
            pg.evaluate("window.__imprimaturMotion.toEnd()")
            pg.wait_for_timeout(100)
            after = pg.evaluate(state)
            br.close()
        check("scaled drawings: each of the three wipes uncovers (a clip on the way, full opacity) and leaves size and place alone",
              all(w[0] == 1 and w[1].startswith("inset(") and w[2:] == s[2:] for w, s in zip(way, still)), (still, way))
        check("scaled drawings: at the end they stand as the static slide has them", after == still and not errs, (still, after, errs[:2]))
        check("spring icon: while it springs in, the icon keeps the size its own transform gives it (scale 2)",
              sizes and all(abs(w - rest[2]) <= 2 for _, w in sizes), (rest, sizes))
        check("spring icon: at the end its transform attribute is as authored, and it sits where the static slide has it",
              end_tf == authored and end_box == rest and not errs, (authored, end_tf, rest, end_box, errs[:2]))

        # ── born token ──
        born, real = os.path.join(root, "born"), os.path.join(root, "real")
        def judge(args):
            d, slides, scene, ds = args
            T.build_scene_deck(d, slides, scene, ds_root=ds)
            return harness(d, ds)
        with ThreadPoolExecutor(2) as ex:
            got, got_real = ex.map(judge, [(born, BORN_SLIDES, BORN_SCENE, house), (real, REAL_SLIDES, REAL_SCENE, pack)])
        check("born token: a travel's dot and its trail marks over stations already on stage are no finding (hopping)", got.get("01-hop.html") == [], got)
        check("born token: … nor when it rides a path across them", got.get("02-ride.html") == [], got)
        moved = [f for f in got_real.get("01-real.html", []) if f["kind"] == "MOVES AFTER LANDING"]
        check("born token: a station that pulses while the dot is on it is still MOVES AFTER LANDING, and it alone",
              len(moved) == 1 and moved[0]["el"].startswith("stations#2 "), got_real)
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
