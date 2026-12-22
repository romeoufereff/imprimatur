#!/usr/bin/env python3
"""Forward again into a slide the viewer first showed by going BACK (1.16.0), in the real viewer:

    python3 scripts/test_motion_back.py [--keep DIR]

The viewer holds two slides at a time. On 1 → 2 → 3 → back to 2, slide 2 is loaded afresh and shown
settled: its DOM is the static one, its word splits and born tokens are gone, and it was never
entered forward. Back to 1 and forward to 2, it stood still at 0 % with presenter steps on (`play`
took it for a slide at rest) until another key press.

  plays     the slide builds on its own, to the end, as on a first arrival; steps on and off
  same      mid-build it shows what a first arrival shows at that time: the title's words hidden
            until their turn, the travel's dot there. (A timeline rewound over the restored DOM
            animates spans that are no longer in the page: the title stood there from frame 0.)
  back      going back shows the slide settled, byte for byte its static DOM, before and after
  again     the same walk a second time plays again
Needs Playwright (prints "skipped" without it).
"""
import argparse
import os
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
HOUSE = os.path.join(os.path.dirname(HERE), "design-system")
sys.path.insert(0, HERE)
results = []

PLAIN = '<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">{}</h1>'
BUILT = ('<h1 id="t" style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Every word arrives in turn here</h1>'
         '<svg id="row" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
         + "".join(f'<circle id="s{k + 1}" cx="{150 + 400 * k}" cy="300" r="40" fill="rgb(40,90,160)"/>' for k in range(4)) + '</svg>')
SLIDES = {"01-first.html": PLAIN.format("The first slide"), "02-built.html": BUILT, "03-next.html": PLAIN.format("The next slide"),
          "04-last.html": PLAIN.format("The last slide")}     # (four: on 3 the viewer preloads 4 over slide 2, so back to 2 loads it afresh)
SCENE = {"v": 1, "slides": {"02-built.html": {"keep": [], "beats": [
    {"id": "words", "effect": "words", "sel": "#t", "at": 0.0, "dur": 1.0},
    {"id": "stations", "effect": "fade", "sel": "#row circle", "at": 0.4, "dur": 0.3, "stagger": 0.1},
    {"id": "run", "effect": "travel", "sel": "#s1", "waypoints": ["#s2", "#s3"], "r": 24, "fill": "rgb(240,130,20)", "leg": 0.4, "dwell": 0.2, "at": 1.2}]}}}
V = "window.__imprimaturViewer"
# what the audience sees of the build held at t: every word's and every shape's opacity, the born marks, where the dot is
AT = """(t) => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.time(t, true);
  const op = e => { let o = 1; for (; e && e.id !== 'slide'; e = e.parentElement) o *= +getComputedStyle(e).opacity; return +o.toFixed(2); };
  const w = document.createTreeWalker(document.getElementById('t'), NodeFilter.SHOW_TEXT), words = [];
  while (w.nextNode()) if (w.currentNode.textContent.trim()) words.push([w.currentNode.textContent.trim(), op(w.currentNode.parentElement)]);
  return JSON.stringify([words, [...document.querySelectorAll('#row circle')].map(e => [Math.round(e.getBoundingClientRect().x), op(e)])]); }"""
HTML = "document.getElementById('slide').outerHTML"


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-900:]}" if detail and not ok else ""), flush=True)


def walk(deck, steps):
    """The walk in one browser → [(check name, ok, detail)]"""
    from playwright.sync_api import sync_playwright
    out, mode = [], "steps on" if steps else "steps off"
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        ctx = br.new_context(viewport={"width": 1920, "height": 1080})
        solo = ctx.new_page()
        solo.goto("file://" + os.path.join(deck, "02-built.html") + "?static=1", wait_until="networkidle")
        static = solo.evaluate(HTML)
        solo.close()

        def opened():
            pg = ctx.new_page()
            pg.goto("file://" + os.path.join(deck, "index.html") + ("?steps=1" if steps else ""), wait_until="networkidle")
            pg.wait_for_function(f"{V}.current() === 0 && !{V}.state().busy", timeout=30000)
            return pg

        def go(pg, key, n):
            pg.keyboard.press(key)
            pg.wait_for_function(f"{V}.current() === {n} && !{V}.state().busy", timeout=30000)
            return next((f for f in pg.frames if f.url.split("?")[0].endswith("02-built.html")), None)

        def done(fr):
            try:
                fr.wait_for_function("window.__imprimaturMotion.tl.progress() >= 1 && window.__imprimaturMotion.restored", timeout=20000)
                return True
            except Exception:      # noqa: BLE001 — the freeze itself: reported by the check
                return False

        pg = opened()
        fr = go(pg, "ArrowRight", 1)
        want = [fr.evaluate(AT, t) for t in (0.3, 1.0, 2.2)]
        pg.close()

        pg = opened()
        for lap in ("", " (a second time)"):
            fr = go(pg, "ArrowRight", 1)
            if not lap:
                out.append((f"{mode}: the first arrival plays to its end", done(fr), ""))
            go(pg, "ArrowRight", 2)
            fr = go(pg, "ArrowLeft", 1)
            pg.wait_for_timeout(900)
            html = fr.evaluate(HTML)
            out.append((f"{mode}: back from 3, slide 2 is settled, its static DOM{lap}", html == static, html[:600]))
            go(pg, "ArrowLeft", 0)
            fr = go(pg, "ArrowRight", 1)
            ended = done(fr)
            out.append((f"{mode}: forward again, slide 2 plays to its end by itself{lap}", ended and fr.evaluate(HTML) == static,
                        fr.evaluate("(() => { const m = window.__imprimaturMotion; return [m.tl.paused(), m.tl.progress(), m.restored, m.settled]; })()")))
            if not lap:
                go(pg, "ArrowRight", 2)
                go(pg, "ArrowLeft", 1)
                go(pg, "ArrowLeft", 0)
                fr = go(pg, "ArrowRight", 1)
                got = [fr.evaluate(AT, t) for t in (0.3, 1.0, 2.2)]
                out.append((f"{mode}: … and mid-build it shows what a first arrival shows (words, stations, dot)", got == want, (got, want)))
                pg.close()
                pg = opened()
        br.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep")
    a = ap.parse_args()
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        print("skipped: playwright not installed")
        return 0
    import test_motion_harness as T
    root = a.keep or tempfile.mkdtemp(prefix="motion-back-")
    deck = os.path.join(root, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    try:
        _, cho = T.build_scene_deck(deck, SLIDES, SCENE, ds_root=HOUSE)
        check("the deck is planned", cho.returncode == 0, (cho.stdout + cho.stderr)[-600:])
        with ThreadPoolExecutor(2) as ex:
            for rows in ex.map(lambda s: walk(deck, s), (True, False)):
                for r in rows:
                    check(*r)
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
