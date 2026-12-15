#!/usr/bin/env python3
"""Two scene defects from the game-studio example deck (2026-12-14), on fixtures:

    python3 scripts/test_motion_routes.py [--keep DIR]

  line route    a travel told to ride a straight <line> (`along`) threw inside GSAP's render and
                took the slide's whole timeline down: MotionPathPlugin reads path data from a
                <path> only. The lamp must ride the line from gate A to gate B, seekable, with no
                page error.
  spring icon   a token riding a path (`along`) whose visit springs in an icon with its own transform (`translate(…)
                scale(…)`, an SVG icon placed and sized in the markup) wiped that transform: GSAP
                re-serialised it without the scale. The icon must keep its size at every sample of
                the spring, and its own transform attribute as authored at the end.
Each slide is held with ?t=0 and seeked (the runtime's own hook), so every check is a frame of
the timeline. The deck is on the house pack with a playful personality (text may scale: the
visit's spring scales what it reveals). Needs Playwright (prints "skipped" without it).
"""
import argparse
import os
import shutil
import sys
import tempfile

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
SLIDES = {"01-line.html": LINE, "02-icon.html": ICON}
SCENE = {"v": 1, "slides": {
    "01-line.html": {"keep": ["title"], "beats": [
        {"id": "gates", "effect": "fade", "sel": "#map circle", "at": 0.0, "dur": 0.3},
        {"id": "road", "effect": "draw", "sel": "#road", "at": 0.2, "dur": 0.5},
        {"id": "lamp", "effect": "travel", "sel": "#gateA", "along": "#road", "dur": 1.0, "at": 0.8, "end": "stay"}]},
    "02-icon.html": {"keep": ["title"], "beats": [
        {"id": "net", "effect": "fade", "sel": ["#home", "#st1"], "at": 0.0, "dur": 0.3},
        {"id": "run", "effect": "travel", "sel": "#home", "along": "#link", "onVisit": ["#icon"], "visitEffect": "spring",
         "dur": 0.6, "at": 0.5}]}}}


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
        import json as _json
        pack = os.path.join(root, "playful-pack")
        os.makedirs(pack, exist_ok=True)
        house = os.path.join(os.path.dirname(HERE), "design-system")
        for name in os.listdir(house):
            if name != "design-system.json" and not os.path.exists(os.path.join(pack, name)):
                os.symlink(os.path.join(house, name), os.path.join(pack, name))
        dsj = _json.load(open(os.path.join(house, "design-system.json"), encoding="utf-8"))
        dsj["motion"] = dict(dsj["motion"], personality="playful")
        _json.dump(dsj, open(os.path.join(pack, "design-system.json"), "w", encoding="utf-8"))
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
            br.close()
        check("spring icon: while it springs in, the icon keeps the size its own transform gives it (scale 2)",
              sizes and all(abs(w - rest[2]) <= 2 for _, w in sizes), (rest, sizes))
        check("spring icon: at the end its transform attribute is as authored, and it sits where the static slide has it",
              end_tf == authored and end_box == rest and not errs, (authored, end_tf, rest, end_box, errs[:2]))
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
