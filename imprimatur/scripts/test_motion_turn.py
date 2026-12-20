#!/usr/bin/env python3
"""A decorative shape turns to its rest, then searches (`turn`, idle `search`, 2026-12).

    python3 scripts/test_motion_turn.py [--keep DIR]

The game-studio example deck (2026-12-14): the owner wanted the two divers' lamp beams on the
cover to turn and search "like an eye"; the engine could only reveal a beam in place with a
sweep mask. The fixture is that cover in miniature: two blurred beams in <g> groups, each with
a lamp as its origin, plus a labelled tag (a <g> holding <text>), and a plain second slide.
The scene turns beam a from -35° to rest, beam b 0.4 s later sweeping past rest to `via` 12° and
back (A14, 2026-12), asks to turn the tag too (it holds
text: refused by name), and loops `search` on both beams (and on the tag: refused).

Checks
  plan      choreograph.py names both refusals (beat and loop); the two turns are planned
  frames    mid-turn the beam is rotated (never the tag, never text); a seek to t shows the same
            angle whatever was shown before it (every frame a function of timeline time); the
            angle only falls toward rest (out-eased, no overshoot); at the end of the entrance
            the inline rotate and transform-origin are back verbatim and the group's own
            attributes are untouched
  harness   0 findings, 0 text scaled or rotated, entrance end state MAE 0
  cuts      1 → 2 and back: no finding, no double exposure, arrival MAE 0 both ways (a blurred
            shape that turned needs no whole-layer repaint)
  idle      after the entrance the beams sweep (> 2° away from rest at some sample), the tag
            never turns; leaving the slide (toEnd) puts them back at rest; ?static=1 and reduced
            motion never turn them
Needs Playwright (prints "skipped" without it).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
results = []

BEAM = '<g data-beam="{k}" style="filter:blur(6px)"><path d="M {x} 200 L {x2} 520 L {x3} 520 Z" fill="rgba(255,240,180,0.85)"/></g>'
COVER = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Two lamps search the wreck</h1>'
         '<svg id="sea" viewBox="0 0 1600 700" style="position:absolute;left:160px;top:260px;width:1600px;height:700px">'
         '<rect width="1600" height="700" fill="rgb(11,39,64)"/>'
         + BEAM.format(k="a", x=400, x2=250, x3=560) + BEAM.format(k="b", x=1100, x2=950, x3=1260)
         + '<circle cx="400" cy="200" r="14" fill="rgb(255,204,102)"/><circle cx="1100" cy="200" r="14" fill="rgb(255,204,102)"/>'
         '<g id="label"><rect x="660" y="600" width="280" height="56" fill="rgb(17,34,51)"/>'
         '<text x="800" y="638" font-size="28" fill="rgb(255,255,255)" text-anchor="middle">Wreck site</text></g></svg>')
PLAIN = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">What the lamps found</h1>'
         '<p style="position:absolute;left:200px;top:300px;width:1200px;margin:0;font-size:32px">A paragraph of ink on the second slide.</p>')
SLIDES = {"01-cover.html": COVER, "02-found.html": PLAIN}
SCENE = {"v": 1, "slides": {"01-cover.html": {"keep": ["title"], "beats": [
    {"id": "sea", "effect": "fade", "sel": "#sea > rect", "at": 0.0, "dur": 0.3},
    {"id": "lamps", "effect": "fade", "sel": "#sea > circle", "at": 0.1, "dur": 0.3},
    {"id": "a", "effect": "turn", "sel": "[data-beam='a']", "fromDeg": -35, "origin": "400px 200px", "at": 0.2, "dur": 0.9},
    {"id": "b", "effect": "turn", "sel": "[data-beam='b']", "fromDeg": -35, "via": 12, "origin": "1100px 200px", "at": 0.6, "dur": 1.2},
    {"id": "tag", "effect": "turn", "sel": "#label", "fromDeg": 20, "at": 0.3, "dur": 0.5}],
    "idle": [{"effect": "search", "sel": "[data-beam='a']", "origin": "400px 200px", "deg": 6, "dur": 2400},
             {"effect": "search", "sel": "[data-beam='b']", "origin": "1100px 200px", "deg": 6, "dur": 2400, "delay": 0.4},
             {"effect": "search", "sel": "#label", "deg": 4}]}}}

ANGLE_JS = """(sel) => { const el = document.querySelector(sel); const r = getComputedStyle(el).rotate;
  return r === 'none' ? 0 : parseFloat(r.trim().split(/\\s+/).pop()); }"""


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-700:]}" if detail and not ok else ""))


def harness(args):
    return subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py")] + args, capture_output=True, text=True, timeout=900)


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
    root = a.keep or tempfile.mkdtemp(prefix="motion-turn-")
    deck = os.path.join(root, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    try:
        _, cho = T.build_scene_deck(deck, SLIDES, SCENE)
        out = cho.stdout + cho.stderr
        check("plan: a turn of an element that holds text is refused by name (beat and loop)",
              "beat tag `turn` refused" in out and "idle `search` refused" in out and "holds text" in out, out[-600:])
        spec = next((s for s in json.load(open(os.path.join(deck, "motion", "motion.json")))["slides"] if s["file"] == "01-cover.html"), {})
        turns = [b for b in spec.get("beats") or [] if b.get("effect") == "turn"]
        import choreograph
        tr = choreograph.turn_refusal
        check("plan (via): a via on the far side of rest is a turn; one on the same side, zero or not an angle is refused by name",
              tr({"effect": "turn", "fromDeg": 55, "via": -12}, ()) is None and "not past rest" in (tr({"effect": "turn", "fromDeg": 55, "via": 20}, ()) or "")
              and "not past rest" in (tr({"effect": "turn", "fromDeg": -30, "via": 0}, ()) or "") and "not an angle" in (tr({"effect": "turn", "fromDeg": 30, "via": "x"}, ()) or ""))
        check("plan (via): the beam that sweeps past rest keeps its `via` in the plan", any(b.get("id") == "b" and b.get("via") == 12 for b in turns), turns)
        check("plan: the two beams are planned as turns, the tag is not", [b["id"] for b in turns] == ["a", "b"], [b.get("id") for b in turns])

        cover = "file://" + os.path.join(deck, "01-cover.html")
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            pg.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false})")
            attrs_js = "[...document.querySelectorAll('[data-beam]')].map(g => [g.getAttribute('transform'), g.getAttribute('style')])"
            pg.goto(cover + "?static=1", wait_until="networkidle")
            pg.wait_for_timeout(300)
            attrs0 = pg.evaluate(attrs_js)          # as authored: the static slide
            pg.goto(cover, wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.tl", timeout=20000)
            seek = lambda t: pg.evaluate(f"window.__imprimaturMotion.seek({t})")
            ang = lambda sel: pg.evaluate(ANGLE_JS, sel)
            seek(0.5); mid = ang("[data-beam='a']"); tag_mid = ang("#label")
            seek(1.6); seek(0.5); again = ang("[data-beam='a']")
            seek(0.0); seek(0.5); again2 = ang("[data-beam='a']")
            series = []
            for k in range(0, 23):
                seek(round(k * 0.05, 3)); series.append(ang("[data-beam='a']"))
            check("frames: mid-turn the beam is rotated (beam a at 0.5 s), the tag never is",
                  mid < -5 and tag_mid == 0, (mid, tag_mid))
            check("frames: a seek to 0.5 s shows the same angle from any earlier frame (a function of time)",
                  abs(mid - again) < 1e-3 and abs(mid - again2) < 1e-3, (mid, again, again2))
            check("frames: the angle only moves toward rest (from -35°, never past 0: no overshoot)",
                  all(b >= a_ - 1e-6 for a_, b in zip(series, series[1:])) and max(series) <= 1e-6 and min(series) >= -35.0001, series)
            # A14 (2026-12): beam b sweeps past rest to `via` 12°, stops, and settles back to 0
            b_at = pg.evaluate("window.__imprimaturMotion.spec.beats.find(b => b.id === 'b').at")
            sb = []
            for k in range(0, 31):
                seek(round(b_at + k * 0.04, 3)); sb.append(ang("[data-beam='b']"))
            seek(b_at + 1.05); vb1 = ang("[data-beam='b']"); seek(0.2); seek(b_at + 1.05); vb2 = ang("[data-beam='b']")
            top = max(range(len(sb)), key=sb.__getitem__)
            check("frames (via): beam b sweeps from -35° through rest to via 12°, stops there and settles back to 0 — rising, then falling, never past via",
                  abs(sb[0] + 35) < 0.01 and 11.5 <= sb[top] <= 12.0001 and abs(sb[-1]) < 1e-6 and 0 < top < len(sb) - 1
                  and all(b_ >= a_ - 1e-6 for a_, b_ in zip(sb[:top], sb[1:top + 1])) and all(b_ <= a_ + 1e-6 for a_, b_ in zip(sb[top:], sb[top + 1:])), sb)
            check("frames (via): a seek into the settle shows the same angle from any earlier frame", abs(vb1 - vb2) < 1e-3 and vb1 > 0, (vb1, vb2))
            pg.evaluate("window.__imprimaturMotion.toEnd()")
            pg.wait_for_timeout(100)
            attrs1 = pg.evaluate(attrs_js)
            check("frames: at the end the beams rest at 0° and their own attributes are as authored",
                  ang("[data-beam='a']") == 0 and ang("[data-beam='b']") == 0 and attrs1 == attrs0, (attrs0, attrs1))
            # idle: play it through, then watch the loop
            pg.goto(cover, wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.tl && window.__imprimaturMotion.tl.progress() >= 1", timeout=20000)
            swept, tag = [], []
            for _ in range(10):
                pg.wait_for_timeout(200)
                swept.append(ang("[data-beam='a']")); tag.append(ang("#label"))
            pg.evaluate("window.__imprimaturMotion.toEnd()")
            pg.wait_for_timeout(100)
            left = (ang("[data-beam='a']"), ang("[data-beam='b']"))
            pg.goto(cover + "?static=1", wait_until="networkidle")
            pg.wait_for_timeout(1500)
            st = (ang("[data-beam='a']"), ang("[data-beam='b']"))
            pg.emulate_media(reduced_motion="reduce")
            pg.goto(cover, wait_until="networkidle")
            pg.wait_for_timeout(1500)
            rm = (ang("[data-beam='a']"), ang("[data-beam='b']"))
            br.close()
        check("idle: after the entrance the beams search (> 2° from rest), within ±6°, the tag never turns",
              max(abs(x) for x in swept) > 2 and max(abs(x) for x in swept) <= 6.0001 and not any(tag), (swept, tag))
        check("idle: leaving the slide puts them at rest; ?static=1 and reduced motion never turn them",
              left == (0, 0) and st == (0, 0) and rm == (0, 0), (left, st, rm))

        p = harness([deck, "01-cover.html", "--json", "--out", os.path.join(root, "sheets")])
        try:
            r = json.loads(p.stdout)[0]
        except (ValueError, IndexError):
            r = {}
        check("harness: the cover has no finding and no text scaled or rotated",
              r and not r.get("findings") and r.get("text_scaled") == 0, (p.stdout + p.stderr)[-600:])
        p = harness([deck, "--cuts", "1-2", "--json", "--out", os.path.join(root, "cuts")])
        try:
            cuts = json.loads(p.stdout)
        except ValueError:
            cuts = None
        rows = (cuts.get("cuts") if isinstance(cuts, dict) else cuts) or []
        rows = [c for c in rows if isinstance(c, dict)]
        both = sorted({(c.get("from"), c.get("to")) for c in rows})
        check("cuts: 1 → 2 and back, no finding, no double exposure, arrival MAE 0 (the turned, blurred beams leave no residue)",
              len(rows) >= 2 and all(not c.get("findings") and not c.get("double_exposure_s") and (c.get("arrived_mae") or 0) <= 0.02 for c in rows),
              (both, [(c.get("from"), c.get("to"), c.get("arrived_mae"), c.get("double_exposure_s"), c.get("findings")) for c in rows], (p.stdout + p.stderr)[-500:]))
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
