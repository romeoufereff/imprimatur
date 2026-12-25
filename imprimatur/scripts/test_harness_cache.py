#!/usr/bin/env python3
"""Tests for the motion harness cache (<deck>/.imprimatur-cache/, result_cache.py): a slide, a cut or
a determinism row is measured again exactly when one of its inputs changed, and never served stale.

No browser: the measuring functions of motion_harness are replaced by counters that return a
plain result, so what is tested is which slides and cuts get measured. Seeded on a four-slide deck
with a viewer (index.html, motion/viewer.js with the hold / seek hook), a runtime (motion/motion.js),
vendor/, fonts/, a director.json and a pack of its own (declared in deck-state.json):

  slides       cold all · warm none (and the run says so) · a one-slide edit measures that slide only ·
               its director.json entry, an image it names · motion.js, vendor/, the pack, the engine,
               a flag (--step) invalidate every slide · --no-cache measures all · an error is never
               stored · a contact sheet overwritten since is measured again
  cuts         cold all 6 (3 forward, 3 back) · warm none, and no browser opens · an edit to slide 2
               re-measures the 4 cuts that touch it (1→2, 2→3, 3→2, 2→1), never 3→4 / 4→3 · motion.js,
               viewer.js, index.html, the pack invalidate every cut · --no-cache · a viewer whose
               slide list differs from index.html's turns the cache off for the run · the worker
               path (several processes) caches the same way, in order
  determinism  cold, warm, one-slide edit
  engine       result_cache.engine_hash changes when a source file changes

Usage:  python3 scripts/test_harness_cache.py
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import motion_harness as mh  # noqa: E402
import result_cache  # noqa: E402

PASSED, FAILED = [], []


def check(name, ok, detail=""):
    (PASSED if ok else FAILED).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail and not ok else ""))


SLIDES = ["01-a.html", "02-b.html", "03-c.html", "04-d.html"]
CALLS = {"slides": [], "cuts": [], "det": [], "browser": 0}
ERRORS = set()
SHEET_FOR = set()


def slide_html(word, img=None):
    return ("<!DOCTYPE html><html><head><title>x</title>"
            '<script id="imprimatur-motion-spec" type="application/json">{"v":1}</script>'
            '<script id="imprimatur-motion" src="motion/motion.js" data-gsap="vendor/gsap.min.js"></script>'
            f'</head><body><div id="slide"><h1>{word}</h1>' + (f'<img src="{img}">' if img else "") + "</div></body></html>\n")


def make_deck():
    root = tempfile.mkdtemp(prefix="harness-cache-")
    deck, pack = os.path.join(root, "deck"), os.path.join(root, "pack")
    os.makedirs(os.path.join(deck, "motion"))
    os.makedirs(os.path.join(deck, "vendor"))
    os.makedirs(os.path.join(deck, "fonts"))
    os.makedirs(pack)
    open(os.path.join(pack, "design-system.json"), "w").write('{"name": "test-pack"}')
    open(os.path.join(pack, "logo.svg"), "w").write("<svg/>")
    for i, s in enumerate(SLIDES):
        open(os.path.join(deck, s), "w").write(slide_html(f"slide {i + 1}"))
    open(os.path.join(deck, "pic.svg"), "w").write("<svg/>")
    open(os.path.join(deck, "motion", "motion.js"), "w").write("/* runtime v1 */")
    open(os.path.join(deck, "motion", "viewer.js"), "w").write("window.__imprimaturViewer = {};")
    open(os.path.join(deck, "motion", "director.json"), "w").write(json.dumps({"slides": {"01-a.html": {"recipe": "build", "beats": [{"id": "b", "effect": "fade", "sel": "#b"}]}}}))
    open(os.path.join(deck, "motion", "motion.json"), "w").write("{}")
    open(os.path.join(deck, "vendor", "gsap.min.js"), "w").write("/* gsap */")
    open(os.path.join(deck, "fonts", "f.woff2"), "w").write("font")
    write_index(deck, SLIDES)
    open(os.path.join(deck, "deck-state.json"), "w").write(json.dumps({"design_system": pack, "slides": [{"file": s} for s in SLIDES]}))
    return deck, pack


def write_index(deck, slides, extra=""):
    open(os.path.join(deck, "index.html"), "w").write(
        '<!DOCTYPE html><html><body><div id="stage-a"></div><script>window.__DECK = '
        + json.dumps({"slides": slides, "transition": {"type": "push"}}) + ';</script>'
        + '<script src="motion/viewer.js"></script>' + extra + "</body></html>")


# ── fakes for the browser-bound functions ──
def fake_slide_runs(files, step, trace, dead_max, stepped, out_dir, workers=None):
    for f in files:
        n = os.path.basename(f)
        CALLS["slides"].append(n)
        r = {"file": n, "duration": 1.0, "targets": 1, "findings": [], "hashes": {}, "axis": None}
        if n in ERRORS:
            r = {"file": n, "error": "boom", "findings": []}
        if n in SHEET_FOR:
            p = os.path.join(out_dir, n + ".png")
            open(p, "w").write("sheet of " + n)
            r["findings"] = [{"kind": "DEAD STRETCH", "t": 1, "el": "x", "detail": "d"}]
            r["sheet"] = p
        yield r, ""


class FakeViewer:
    def __init__(self, slides):
        self.slides = slides


VIEWER_SLIDES = {"list": None}


def fake_open_cuts(b, deck, steps):
    CALLS["browser"] += 1
    slides = VIEWER_SLIDES["list"] or json.loads(open(os.path.join(deck, "index.html")).read().split("window.__DECK = ")[1].split(";</script>")[0])["slides"]
    return _Stub(), FakeViewer(slides), {}, True


def fake_cut(i, j):
    CALLS["cuts"].append(f"{i + 1}>{j + 1}")
    return {"cut": f"{i + 1}→{j + 1}", "dir": "back" if j < i else "fwd", "type": "push", "findings": [],
            "near_blank_s": 0.0, "double_exposure_s": 0.0, "split_exposure_s": 0.0, "press_to_title_s": 0.3}


class _Stub:
    def __getattr__(self, name):
        return _Stub()

    def __call__(self, *a, **k):
        return _Stub()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_in_workers(n, fn, jobs):
    for job in jobs:
        if fn is mh._seek_job:                    # one slide's determinism (in workers since 2026-12-23)
            yield fake_compare(None, job[0], [job[1]])
            continue
        _deck, _steps, i, j = job[:4]
        yield fake_cut(i, j)


def install():
    mh._slide_runs = fake_slide_runs
    mh._open_cuts = fake_open_cuts
    mh._facts_of = lambda b, deck, names: {}
    mh.analyze_cut = lambda page, facts, deck, i, j, step, **k: fake_cut(i, j)
    mh.cut_sheet = lambda r, out_dir: None
    mh.in_workers = fake_in_workers
    import playwright.sync_api as sa
    sa.sync_playwright = lambda: _Stub()
    mh.compare_seeks = fake_compare


def fake_compare(pw, deck, names):
    rows = []
    for f in names:
        CALLS["det"].append(f)
        rows += [(f, "reverse", 0.0, "hash"), (f, "cold", 0.0, "hash")]
    return {}, rows


def harness(deck, *args):
    """motion_harness.main() on the deck → (slides measured, printed text)."""
    CALLS["slides"].clear()
    argv = sys.argv
    sys.argv = ["motion_harness.py", deck] + list(args)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            mh.main()
    finally:
        sys.argv = argv
    return sorted(CALLS["slides"]), out.getvalue()


def cuts(deck, use_cache=True, workers=1):
    CALLS["cuts"].clear()
    CALLS["browser"] = 0
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        mh.run_cuts(deck, None, 0.025, os.path.join(deck, "motion", "harness"), True, workers=workers, use_cache=use_cache)
    res = json.loads(out.getvalue())
    return sorted(CALLS["cuts"]), res


def det(deck, use_cache=True):
    CALLS["det"].clear()
    files = [os.path.join(deck, s) for s in SLIDES]
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        mh.run_determinism(deck, files, as_json=True, use_cache=use_cache)
    return sorted(CALLS["det"])


def touch(path, text):
    with open(path, "a") as f:
        f.write(text)


def main():
    install()
    deck, pack = make_deck()
    os.environ.pop("DECK_DESIGN_SYSTEM", None)
    ALL = sorted(SLIDES)

    # ── slides ──
    got, out = harness(deck)
    check("slides cold: every slide measured", got == ALL, f"{got}")
    got, out = harness(deck)
    check("slides warm, nothing changed: no slide measured", got == [], f"{got}")
    check("… the run says which slides came from the cache", "cache: 4 slide(s) from .imprimatur-cache" in out and "(cached)" in out, out[-400:])
    check("… and the cache lives inside the deck", os.path.isfile(os.path.join(deck, ".imprimatur-cache", "harness-slides.json")))
    open(os.path.join(deck, "02-b.html"), "w").write(slide_html("slide 2, one word changed"))
    got, out = harness(deck)
    check("slides: a one-slide text edit measures that slide only", got == ["02-b.html"], f"{got}")
    check("… and the run names it as measured", "1 measured (02-b.html)" in out, out[-300:])
    got, _ = harness(deck)
    check("slides: warm again after the edit", got == [], f"{got}")
    open(os.path.join(deck, "motion", "director.json"), "w").write(json.dumps({"slides": {"01-a.html": {"recipe": "race", "beats": [{"id": "b", "effect": "fade", "sel": "#b"}]}}}))
    got, _ = harness(deck)
    check("slides: the slide's director.json entry changed: that slide only", got == ["01-a.html"], f"{got}")
    open(os.path.join(deck, "motion", "motion.json"), "w").write('{"changed": 1}')
    got, _ = harness(deck)
    check("slides: motion.json (read by neither the harness nor the runtime) leaves the cache alone", got == [], f"{got}")
    open(os.path.join(deck, "03-c.html"), "w").write(slide_html("slide 3", img="pic.svg"))
    harness(deck)
    touch(os.path.join(deck, "pic.svg"), "<!-- edited -->")
    got, _ = harness(deck)
    check("slides: an image the slide names changed: that slide only", got == ["03-c.html"], f"{got}")
    touch(os.path.join(deck, "motion", "motion.js"), "/* v2 */")
    got, _ = harness(deck)
    check("slides: a change to motion.js measures every slide", got == ALL, f"{got}")
    touch(os.path.join(deck, "vendor", "gsap.min.js"), "/* v2 */")
    got, _ = harness(deck)
    check("slides: a change under vendor/ measures every slide", got == ALL, f"{got}")
    touch(os.path.join(pack, "logo.svg"), "<!-- v2 -->")
    got, _ = harness(deck)
    check("slides: a change to the pack measures every slide", got == ALL, f"{got}")
    real = result_cache._ENGINE.get("h")
    result_cache._ENGINE["h"] = "another engine"
    got, _ = harness(deck)
    check("slides: a change to the engine measures every slide", got == ALL, f"{got}")
    result_cache._ENGINE["h"] = real
    harness(deck)
    got, _ = harness(deck, "--step", "0.1")
    check("slides: a flag that changes the measurement (--step) measures every slide", got == ALL, f"{got}")
    got, out = harness(deck, "--no-cache")
    check("slides: --no-cache measures every slide", got == ALL and "cache: off" in out, f"{got}")
    ERRORS.add("04-d.html")
    open(os.path.join(deck, "04-d.html"), "w").write(slide_html("slide 4 broken"))
    harness(deck)
    got, _ = harness(deck)
    check("slides: a result with an error is never stored", got == ["04-d.html"], f"{got}")
    ERRORS.clear()
    SHEET_FOR.add("01-a.html")
    open(os.path.join(deck, "01-a.html"), "w").write(slide_html("slide 1 with a finding"))
    harness(deck)
    got, _ = harness(deck)
    check("slides: a result with a contact sheet comes from the cache while the sheet is its own", "01-a.html" not in got, f"{got}")
    touch(os.path.join(deck, "motion", "harness", "01-a.html.png"), "overwritten by another run")
    got, _ = harness(deck)
    check("slides: … and is measured again once the sheet was overwritten", "01-a.html" in got, f"{got}")
    SHEET_FOR.clear()

    # ── cuts ──
    ALLC = sorted(["1>2", "2>3", "3>4", "4>3", "3>2", "2>1"])
    got, res = cuts(deck)
    check("cuts cold: every cut, both ways", got == ALLC and len(res) == 6, f"{got}")
    got, res = cuts(deck)
    check("cuts warm: no cut measured, and no browser opened", got == [] and CALLS["browser"] == 0 and all(r.get("cached") for r in res), f"{got} browser={CALLS['browser']}")
    check("… the results keep their order", [r["cut"] for r in res] == ["1→2", "2→3", "3→4", "4→3", "3→2", "2→1"], [r["cut"] for r in res])
    open(os.path.join(deck, "02-b.html"), "w").write(slide_html("slide 2, another word"))
    got, res = cuts(deck)
    check("cuts: an edit to slide 2 re-measures the four cuts that touch it, and only those", got == sorted(["1>2", "2>3", "3>2", "2>1"]), f"{got}")
    check("… the others come from the cache", [r["cut"] for r in res if r.get("cached")] == ["3→4", "4→3"], [r["cut"] for r in res if r.get("cached")])
    touch(os.path.join(deck, "motion", "motion.js"), "/* v3 */")
    got, _ = cuts(deck)
    check("cuts: a change to motion.js re-measures every cut", got == ALLC, f"{got}")
    touch(os.path.join(deck, "motion", "viewer.js"), "/* v2 */")
    got, _ = cuts(deck)
    check("cuts: a change to viewer.js re-measures every cut", got == ALLC, f"{got}")
    write_index(deck, SLIDES, extra="<!-- a transition changed -->")
    got, _ = cuts(deck)
    check("cuts: a change to index.html re-measures every cut", got == ALLC, f"{got}")
    touch(os.path.join(pack, "design-system.json"), " ")
    got, _ = cuts(deck)
    check("cuts: a change to the pack re-measures every cut", got == ALLC, f"{got}")
    got, _ = cuts(deck, use_cache=False)
    check("cuts: --no-cache re-measures every cut", got == ALLC, f"{got}")
    VIEWER_SLIDES["list"] = list(reversed(SLIDES))
    open(os.path.join(deck, "03-c.html"), "w").write(slide_html("slide 3 edited"))
    got, _ = cuts(deck)
    check("cuts: a viewer whose slide list differs from index.html's: the cache is off, every cut measured", got == ALLC, f"{got}")
    VIEWER_SLIDES["list"] = None
    cuts(deck)
    open(os.path.join(deck, "04-d.html"), "w").write(slide_html("slide 4 edited"))
    got, res = cuts(deck, workers=3)
    check("cuts, worker path: an edit to slide 4 re-measures 3→4 and 4→3 only", got == ["3>4", "4>3"], f"{got}")
    check("… in the run's order", [r["cut"] for r in res] == ["1→2", "2→3", "3→4", "4→3", "3→2", "2→1"], [r["cut"] for r in res])

    # ── determinism ──
    got = det(deck)
    check("determinism cold: every slide", got == ALL, f"{got}")
    got = det(deck)
    check("determinism warm: none", got == [], f"{got}")
    open(os.path.join(deck, "02-b.html"), "w").write(slide_html("slide 2, third edit"))
    got = det(deck)
    check("determinism: a one-slide edit re-checks that slide only", got == ["02-b.html"], f"{got}")
    got = det(deck, use_cache=False)
    check("determinism: --no-cache re-checks every slide", got == ALL, f"{got}")

    # ── the engine's hash covers its sources ──
    src = tempfile.mkdtemp(prefix="engine-")
    open(os.path.join(src, "motion_harness.py"), "w").write("# v1")
    open(os.path.join(src, "test_x.py"), "w").write("# test")
    real_here = result_cache.HERE
    try:
        result_cache.HERE = src
        result_cache._ENGINE.clear()
        h1 = result_cache.engine_hash()
        touch(os.path.join(src, "test_x.py"), "# a test edit")
        result_cache._ENGINE.clear()
        h2 = result_cache.engine_hash()
        touch(os.path.join(src, "motion_harness.py"), "# a fix")
        result_cache._ENGINE.clear()
        h3 = result_cache.engine_hash()
    finally:
        result_cache.HERE = real_here
        result_cache._ENGINE.clear()
    check("engine hash: a source change changes it, a test file does not", h1 == h2 and h2 != h3, f"{h1[:8]} {h2[:8]} {h3[:8]}")

    shutil.rmtree(os.path.dirname(deck), ignore_errors=True)
    print(f"\n{len(PASSED)}/{len(PASSED) + len(FAILED)} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
