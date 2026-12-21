#!/usr/bin/env python3
"""Living bookends (A7, 2026-12): the cover's own imagery moves a little while it is on screen
(idle `ambient`), and the close returns to it — the same motif, the same motion.

    python3 scripts/test_motion_ambient.py [--keep DIR] [--no-browser]

The fixture: a cover whose two lamp beams are marked `data-ambient="sway"` (one also
`data-echo="beams"`), a water band `data-ambient="swell"` (a third element: over the budget of
two), and a labelled tag marked `data-ambient` (it holds text: refused); a middle slide with a
marked shape (not a bookend: refused); a close whose beam carries `data-echo="beams"` and no
`data-ambient` of its own (it takes the cover's motion). Pack: the house pack, `motion.ambient`
"subtle" (two periods, then still).

Checks
  plan      ambient_dial: a pack's dial, calmed but never raised by deck-state; ambient_idle and
            the choreograph run: two elements on the cover, the third and the text refused by
            name, the middle slide refused, the close's echo planned with the cover's mode;
            nothing where the pack says none; ambient_findings (check_motion) names a plan
            off a bookend, over budget, past a cap, too fast
  story     story_score.bookend_check: echoed / cover only / unlinked / close only / still,
            and the finding lines
  runtime   at idle time 0, every half period and the end of the cycles the beam has no
            inline rotate (the static DOM) and the frame is the static frame (MAE 0); a quarter
            period in it is turned by the amplitude (3°) and never more; the same t from a later
            frame gives the same angle; the tag never moves; toEnd puts every attribute back;
            ?static=1 never moves anything
  harness   cover and close: no finding; cuts 1 → 2 → 3 and back: no finding; --determinism passes
Needs Playwright for the runtime and harness parts (skipped without it, or --no-browser).
"""
import argparse
import json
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

BEAM = ('<g data-beam="{k}" data-ambient="sway" data-ambient-origin="{x}px 200px"{echo}>'
        '<path d="M {x} 200 L {x2} 520 L {x3} 520 Z" fill="rgba(255,240,180,0.85)"/></g>')
COVER = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Two lamps light the wreck</h1>'
         '<svg id="sea" viewBox="0 0 1600 700" style="position:absolute;left:160px;top:260px;width:1600px;height:700px">'
         '<rect width="1600" height="700" fill="rgb(11,39,64)"/>'
         + BEAM.format(k="a", x=400, x2=250, x3=560, echo=' data-echo="beams"') + BEAM.format(k="b", x=1100, x2=950, x3=1260, echo="")
         + '<rect id="water" data-ambient="swell" x="0" y="560" width="1600" height="140" fill="rgb(20,70,110)"/>'
         '<g id="tag" data-ambient="float"><rect x="660" y="600" width="280" height="56" fill="rgb(17,34,51)"/>'
         '<text x="800" y="638" font-size="28" fill="rgb(255,255,255)" text-anchor="middle">Wreck site</text></g></svg>')
MIDDLE = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">What the lamps found</h1>'
          '<svg style="position:absolute;left:200px;top:300px;width:400px;height:400px" viewBox="0 0 400 400">'
          '<circle id="buoy" data-ambient="float" cx="200" cy="200" r="80" fill="rgb(255,204,102)"/></svg>')
CLOSE = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Back to the wreck, with a plan</h1>'
         '<svg id="sea2" viewBox="0 0 1600 700" style="position:absolute;left:160px;top:260px;width:1600px;height:700px">'
         '<rect width="1600" height="700" fill="rgb(11,39,64)"/>'
         '<g id="beam-close" data-echo="beams"><path d="M 800 200 L 650 520 L 960 520 Z" fill="rgba(255,240,180,0.85)"/></g></svg>')
SLIDES = {"01-cover.html": COVER, "02-found.html": MIDDLE, "03-close.html": CLOSE}

ANGLE_JS = """(sel) => { const el = document.querySelector(sel); const r = getComputedStyle(el).rotate;
  return r === 'none' ? 0 : parseFloat(r.trim().split(/\\s+/).pop()); }"""


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-700:]}"))


def harness(args):
    return subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py")] + args, capture_output=True, text=True, timeout=900,
                          env=dict(os.environ, DECK_DESIGN_SYSTEM=HOUSE))


def plan_checks():
    import choreograph as C
    import story_score as S
    dial = C.ambient_dial
    check("plan: the dial — absent / false is none, true is subtle; deck-state calms it, never raises it",
          dial({}) == "none" and dial({"ambient": False}) == "none" and dial({"ambient": True}) == "subtle"
          and dial({"ambient": "full"}, {"ambient": "subtle"}) == "subtle" and dial({"ambient": "subtle"}, {"ambient": "full"}) == "subtle"
          and dial({"ambient": "full"}, {"ambient": False}) == "none" and dial({"ambient": "loud"}) == "none",
          [dial({}), dial({"ambient": True}), dial({"ambient": "full"}, {"ambient": "subtle"})])
    mk = lambda i, mode=None, echo=None, texty=False, amp=None: {"path": [i], "mode": mode, "echo": echo, "texty": texty, "amp": amp, "origin": None}
    marks = [mk(1, "sway", "beams"), mk(2, "sway"), mk(3, "swell"), mk(4, "float", texty=True)]
    out, notes = C.ambient_idle("subtle", "cover", marks)
    check("plan: two elements live on the cover; the third is over the budget and the text is refused, both by name",
          [e["mode"] for e in out] == ["sway", "sway"] and out[0]["echo"] == "beams" and out[0]["cycles"] == 2
          and any("holds text" in n for n in notes) and any(f"more than {C.AMBIENT_MAX}" in n for n in notes), (out, notes))
    out2, notes2 = C.ambient_idle("subtle", None, marks)
    out3, notes3 = C.ambient_idle("none", "cover", marks)
    check("plan: nothing off a bookend, nothing where the pack says none — each said once",
          not out2 and "only the bookends" in notes2[0] and not out3 and "not opted in" in notes3[0], (notes2, notes3))
    out4, _ = C.ambient_idle("full", "cover", [mk(1, "glow", amp="9")])
    check("plan: an amplitude past the cap is capped; full loops until the slide is left (cycles 0)",
          out4[0]["amp"] == C.AMBIENT_CAP["glow"] and out4[0]["cycles"] == 0, out4)
    cover = [{"effect": "ambient", "mode": "sway", "amp": 3, "dur": 6000, "echo": "beams", "origin": "400px 200px"}]
    out5, _ = C.ambient_idle("subtle", "close", [mk(2, echo="beams"), mk(3, echo="other")], cover=cover)
    check("plan: on the close the cover's data-echo element takes the cover's motion (not its px origin); another id stays still",
          len(out5) == 1 and out5[0]["mode"] == "sway" and out5[0]["echo"] == "beams" and out5[0].get("echoOf") == "cover" and "origin" not in out5[0], out5)
    good = {"bookend": "cover", "idle": [{"effect": "ambient", "sel": "#a", "mode": "sway", "amp": 3, "dur": 6000, "cycles": 2}]}
    bad = {"idle": [{"effect": "ambient", "sel": ["#a", "#b", "#c"], "mode": "sway", "amp": 20, "dur": 800, "cycles": 2},
                    {"effect": "ambient", "sel": "#d", "mode": "spin"}]}
    fb = C.ambient_findings(bad)
    check("plan: ambient_findings passes a bookend plan and names a plan off a bookend, over budget, past its cap, too fast, an unknown mode",
          C.ambient_findings(good) == [] and len(fb) == 5 and any("not a bookend" in x for x in fb) and any("at most 2" in x for x in fb)
          and any("over its cap" in x for x in fb) and any("3000" in x for x in fb) and any("`spin`" in x for x in fb), fb)
    import check_motion
    check("plan: check_motion's plan findings carry the ambient findings", any("not a bookend" in x for x in check_motion.plan_findings(dict(bad, file="x.html"))))
    # story_score
    amb = lambda mode, echo=None: dict({"effect": "ambient", "mode": mode}, **({"echo": echo} if echo else {}))
    plan = lambda a, b: {"slides": [{"file": "01.html", "idle": a}, {"file": "02.html", "idle": []}, {"file": "03.html", "idle": b}]}
    st = lambda a, b: S.bookend_check(plan(a, b))["state"]
    check("story: bookend_check — echoed, cover only, unlinked, close only, still",
          st([amb("sway", "beams")], [amb("sway", "beams")]) == "echoed" and st([amb("sway", "beams")], []) == "cover only"
          and st([amb("sway", "beams")], [amb("float", "x")]) == "unlinked" and st([], [amb("float")]) == "close only" and st([], []) == "still"
          and S.bookend_check({"slides": [{"file": "a"}]}) is None)
    res = {"deck": {"thesis": {"present": True, "echo": "x", "carries": ["a", "b"], "carry_none": False}, "carries": 1, "cut_consistency": None,
                    "thesis_carry": {"pairs": [], "echo": "echoed"}, "bookends": S.bookend_check(plan([amb("sway", "beams")], []))},
           "slides": [], "cuts": [], "joins": []}
    check("story: a cover that lives and a still close is a finding that names the fix (the data-echo id)",
          any("bookends: the cover's imagery lives" in f and "data-echo" in f for f in S.findings(res)), S.findings(res))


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
    root = a.keep or tempfile.mkdtemp(prefix="motion-ambient-")
    deck = os.path.join(root, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    try:
        _, cho = T.build_scene_deck(deck, SLIDES, {"v": 1, "slides": {}}, ds_root=HOUSE)
        out = cho.stdout + cho.stderr
        specs = {s["file"]: s for s in json.load(open(os.path.join(deck, "motion", "motion.json")))["slides"]}
        amb = lambda f: [b for b in specs[f].get("idle") or [] if b.get("effect") == "ambient"]
        check("run: the cover's two beams live (sway, subtle: 2 cycles); the water is over the budget, the tag holds text — both said",
              [b["mode"] for b in amb("01-cover.html")] == ["sway", "sway"] and all(b["cycles"] == 2 for b in amb("01-cover.html"))
              and specs["01-cover.html"].get("bookend") == "cover" and "more than 2 elements" in out and "holds text" in out, (amb("01-cover.html"), out[-800:]))
        check("run: the middle slide is not a bookend — refused by name, nothing planned",
              not amb("02-found.html") and "02-found.html: ambient: refused" in out, out[-600:])
        check("run: the close echoes the cover — its data-echo beam sways as the cover's did",
              [(b["mode"], b.get("echo"), b.get("echoOf")) for b in amb("03-close.html")] == [("sway", "beams", "cover")]
              and specs["03-close.html"].get("bookend") == "close", amb("03-close.html"))
        import story_score
        sc = story_score.score(deck)
        check("story: the deck's bookends are echoed on `beams`", (sc["deck"]["bookends"] or {}).get("state") == "echoed"
              and sc["deck"]["bookends"]["motif"] == ["beams"], sc["deck"].get("bookends"))
        import check_motion
        check("check_motion: the plans hold no ambient finding", all(not choreograph_findings(check_motion, s) for s in specs.values()),
              [choreograph_findings(check_motion, s) for s in specs.values()])

        cover = "file://" + os.path.join(deck, "01-cover.html")
        import numpy as np
        from PIL import Image
        import io
        shot = lambda pg: np.asarray(Image.open(io.BytesIO(pg.screenshot())).convert("RGB"), dtype=np.int16)
        mae = lambda x, y: float(np.abs(x - y).mean())
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=motion_harness.FLAGS)
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            attrs_js = "[...document.querySelectorAll('[data-ambient],[data-echo]')].map(g => [g.id, g.getAttribute('transform'), g.getAttribute('style')])"
            pg.goto(cover + "?static=1", wait_until="load"); pg.wait_for_timeout(400)
            static, attrs0 = shot(pg), pg.evaluate(attrs_js)
            pg.wait_for_timeout(1500)
            st_moved = (pg.evaluate(ANGLE_JS, "[data-beam='a']"), pg.evaluate("getComputedStyle(document.querySelector('#tag')).translate"))
            pg.goto(cover, wait_until="load")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.tl && window.__imprimaturMotion.idle", timeout=20000)
            pg.evaluate("(() => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.progress(1); m.idle.pause(); })()")
            pg.wait_for_timeout(100)
            b0 = next(b for b in amb("01-cover.html") if b.get("echo") == "beams")
            per, delay = b0["dur"] / 1000.0, b0.get("delay", 0)
            end = max(b.get("delay", 0) + b["cycles"] * b["dur"] / 1000.0 for b in amb("01-cover.html"))
            seek = lambda t: (pg.evaluate(f"void window.__imprimaturMotion.idle.time({t})"), pg.wait_for_timeout(60))
            inline_js = "(() => { const e = document.querySelector(\"[data-beam='a']\"); return e.getAttribute('style'); })()"
            rests = []
            for t in (delay + per / 2, delay + per, delay + 2 * per):
                seek(t); rests.append((pg.evaluate(ANGLE_JS, "[data-beam='a']"), pg.evaluate(inline_js)))
            frames = []
            for t in (0, end, end + 3):          # (the second beam sets off 0.6 s later: the whole frame is at rest only before both and after both)
                seek(t); frames.append(mae(static, shot(pg)))
            seek(delay + per / 4); q = pg.evaluate(ANGLE_JS, "[data-beam='a']"); tag_q = pg.evaluate("getComputedStyle(document.querySelector('#tag')).translate")
            series = []
            for k in range(0, 41):
                seek(round(delay + k * per / 20, 3)); series.append(pg.evaluate(ANGLE_JS, "[data-beam='a']"))
            seek(delay + 1.7 * per); seek(delay + per / 4); q2 = pg.evaluate(ANGLE_JS, "[data-beam='a']")
            pg.evaluate("window.__imprimaturMotion.toEnd()"); pg.wait_for_timeout(100)
            attrs1 = pg.evaluate(attrs_js)
            br.close()
        check("runtime: ?static=1 never moves a marked element", st_moved == (0, "none"), st_moved)
        check("runtime: at half a period, a period and the end of its 2 cycles the beam is at rest and carries no inline style",
              all(r[0] == 0 and r[1] is None for r in rests), rests)
        check("runtime: at idle 0 and once both beams' cycles are over the frame is the static frame (MAE 0)", frames == [0, 0, 0], frames)
        check("runtime: a quarter period in the beam is turned by its amplitude (3°); over two periods it never goes past it",
              abs(q - 3.0) < 1e-3 and max(abs(x) for x in series) <= 3.0001, (q, series))
        check("runtime: the same idle t from a later frame gives the same angle (a function of time)", abs(q - q2) < 1e-6, (q, q2))
        check("runtime: the tag (it holds text) never moves", tag_q == "none", tag_q)
        check("runtime: toEnd puts every marked element's attributes back as authored", attrs1 == attrs0, (attrs0, attrs1))

        p = harness([deck, "01-cover.html", "03-close.html", "--json", "--no-cache", "--out", os.path.join(root, "sheets")])
        try:
            rows = json.loads(p.stdout)
        except ValueError:
            rows = []
        check("harness: cover and close have no finding and no text scaled",
              len(rows) == 2 and all(not r.get("findings") and r.get("text_scaled") == 0 for r in rows), (p.stdout + p.stderr)[-600:])
        p = harness([deck, "--cuts", "--json", "--no-cache", "--out", os.path.join(root, "cuts")])
        try:
            cuts = json.loads(p.stdout)
        except ValueError:
            cuts = None
        rows = [c for c in ((cuts.get("cuts") if isinstance(cuts, dict) else cuts) or []) if isinstance(c, dict)]
        check("cuts: 1 → 2 → 3 and back, no finding",
              len(rows) >= 4 and all(not c.get("findings") for c in rows), [(c.get("from"), c.get("to"), c.get("findings")) for c in rows] or (p.stdout + p.stderr)[-600:])
        p = harness([deck, "--determinism", "--no-cache", "--out", os.path.join(root, "det")])
        check("determinism: every slide's frames are a function of time", p.returncode == 0, (p.stdout + p.stderr)[-600:])
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    return finish()


def choreograph_findings(check_motion, spec):
    import choreograph
    return choreograph.ambient_findings(spec)


def finish():
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
