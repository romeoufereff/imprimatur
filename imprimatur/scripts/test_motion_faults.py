#!/usr/bin/env python3
"""Engine faults of the fast-pipeline experiment (2026-12-23), each on a fixture that showed it:

    python3 scripts/test_motion_faults.py [--no-browser] [--keep DIR] [--only NAME]

  scene files     two files under motion/ hold a scene for one slide: director.json won over
                  director-NN.json in silence. The slide's own file wins, and the run says so; two
                  files of equal standing with different scenes are refused by name.
  unreadable      a scene file that is not JSON, or holds no `slides`, or a scene of the wrong shape
                  (a `via` of [x, y] pairs) was skipped in silence or crashed the run. The run plans
                  what it can, names the file and the slide, and exits 1.
  files           a `--files` run before the whole deck was planned took its deck order from
                  motion.json and dropped a planned shared element as "alone". A `--files` run plans
                  the pair as a whole-deck run does, whatever motion.json holds.
  busy neighbour  a slide edited while it was being planned got a spec measured on its old body.
                  It is not written, and the run says so.
  lock order      `measure --plan` waited for the deck's motion lock with a check slot in its hand;
                  the lock's holder waited for that slot. It takes the lock first, and holds no slot
                  while it waits.
  cold seek       `?t=` on a slide with several overlapping token travels and a local GSAP left some
                  tokens at their start: GSAP queues a tween first rendered by a seek until its first
                  tick, and the queue ran out of time order. Cold and re-seeked frames are the same.
  dashed draw     `draw` on a dashed line tweened the dash pattern from "0 L" to its own values: loose
                  fragments all along the line. At any moment the ink is the static dashes up to the
                  pen and nothing after it.
"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import choreograph  # noqa: E402
from test_motion_story import PAGE, _h1, _p, build, manifest  # noqa: E402

results = []


def check(name, ok, got=""):
    results.append(bool(ok))
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  → {str(got)[:700]}"), flush=True)


def plan(deck, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, *args], capture_output=True, text=True, timeout=300)


def spec_of(deck, f):
    return next((s for s in manifest(deck)["slides"] if s["file"] == f), None)


def scene(name, *sels, **kw):
    return dict({"name": name, "beats": [{"id": f"b{i}", "effect": "fade", "sel": s, "at": 0.2 * i, "dur": 0.3} for i, s in enumerate(sels)]}, **kw)


def write(deck, name, data):
    with open(os.path.join(deck, "motion", name), "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


# ── which scene file counts ─────────────────────────────────────────────────
def files_checks(root):
    print("scene files, unreadable scenes")
    d = os.path.join(root, "scenes")
    slides = {f"0{i}-s.html": _h1(f"Slide {i} says one thing") + f'<p id="a" style="position:absolute;left:200px;top:320px">First</p><p id="b" style="position:absolute;left:200px;top:480px">Second {i}</p>'
              for i in (1, 2, 3, 4)}
    build(d, slides)
    os.remove(os.path.join(d, "motion", "director.json"))
    write(d, "director.json", {"v": 1, "slides": {"01-s.html": scene("deck-file", "#a"), "02-s.html": scene("deck-file", "#a")}})
    write(d, "director-01.json", {"v": 1, "slides": {"01-s.html": scene("own-file", "#b")}})
    r = plan(d)
    out = r.stdout + r.stderr
    check("a slide's own file wins over director.json", spec_of(d, "01-s.html").get("scene") == "own-file", spec_of(d, "01-s.html").get("scene"))
    check("… and the run names both files", r.returncode == 0 and "director-01.json" in out and "director.json" in out and "01-s.html" in out, out)
    check("a slide only director.json names keeps its scene", spec_of(d, "02-s.html").get("scene") == "deck-file")

    write(d, "director-a.json", {"v": 1, "slides": {"03-s.html": scene("from-a", "#a")}})
    write(d, "director-b.json", {"v": 1, "slides": {"03-s.html": scene("from-b", "#b")}})
    r = plan(d)
    out = r.stdout + r.stderr
    check("two files of equal standing, two scenes: refused, both named", r.returncode == 1 and "director-a.json" in out and "director-b.json" in out and "03-s.html" in out, (r.returncode, out))
    check("… and neither is played", spec_of(d, "03-s.html").get("scene") not in ("from-a", "from-b"), spec_of(d, "03-s.html").get("scene"))
    write(d, "director-b.json", {"v": 1, "slides": {"03-s.html": scene("from-a", "#a")}})
    check("the same scene in both files is no conflict", plan(d).returncode == 0 and spec_of(d, "03-s.html").get("scene") == "from-a")
    os.remove(os.path.join(d, "motion", "director-a.json")); os.remove(os.path.join(d, "motion", "director-b.json"))

    write(d, "director-04.json", '{"v": 1, "slides": {"04-s.html": {"beats": [')
    r = plan(d)
    out = r.stdout + r.stderr
    check("a scene file that is not JSON: exit 1, the file named", r.returncode == 1 and "director-04.json" in out, (r.returncode, out))
    check("… and the other slides are planned", spec_of(d, "01-s.html").get("scene") == "own-file" and len(manifest(d)["slides"]) == 4)
    r = plan(d, "--files", "02-s.html")
    check("a run on another slide is not failed by it, and still says it", r.returncode == 0 and "director-04.json" in r.stdout + r.stderr, (r.returncode, r.stdout + r.stderr))
    check("a run on that slide is", plan(d, "--files", "04-s.html").returncode == 1)
    for label, data in (("a file with no `slides`", {"v": 1, "04-s.html": scene("x", "#a")}),
                        ("a scene with no beats", {"v": 1, "slides": {"04-s.html": {"name": "x"}}}),
                        ("beats that are not objects", {"v": 1, "slides": {"04-s.html": {"name": "x", "beats": ["#a"]}}})):
        write(d, "director-04.json", data)
        r = plan(d, "--files", "04-s.html")
        out = r.stdout + r.stderr
        check(f"{label}: exit 1, the file named", r.returncode == 1 and "director-04.json" in out and "Traceback" not in out, (r.returncode, out[-600:]))
    write(d, "director-04.json", {"v": 1, "slides": {"04-s.html": {"name": "x", "beats": [
        {"id": "go", "effect": "travel", "token": "#a", "start": "#b", "waypoints": ["#a"], "via": [[300, 200]], "straight": True}]}}})
    r = plan(d, "--files", "04-s.html")
    out = r.stdout + r.stderr
    check("`via` as [x, y] pairs: refused by name, no crash", r.returncode == 1 and "Traceback" not in out and "04-s.html" in out and "go" in out and "via" in out, (r.returncode, out[-600:]))
    write(d, "director-04.json", {"v": 1, "slides": {"4-s.html": scene("x", "#a")}})
    r = plan(d)
    check("a scene for a slide the deck does not have is said", r.returncode == 0 and "4-s.html" in r.stdout + r.stderr, r.stdout + r.stderr)


# ── a --files run plans what the whole-deck run plans ───────────────────────
def chip(cid, left, top):
    return (f'<div data-carry="{cid}" style="position:absolute;left:{left}px;top:{top}px;width:240px;height:160px;background:rgb(40,90,160)"></div>')


def carry_checks(root):
    print("shared elements in a --files run")
    d = os.path.join(root, "carry")
    build(d, {"01-a.html": _h1("One block leaves the yard") + _p("The first line of the first slide"),
              "02-b.html": _h1("It reaches the second yard") + chip("k1", 300, 500),
              "03-c.html": _h1("It reaches the third yard") + chip("k1", 1200, 500) + chip("k2", 300, 760),
              "04-d.html": _h1("The other block goes on") + chip("k2", 1200, 760),
              "05-e.html": _h1("Nothing is shared here") + _p("The last line of the last slide")})
    full = {s["file"]: s for s in manifest(d)["slides"]}
    check("the whole deck carries both pairs", [f for f, s in full.items() if (s.get("carry") or {}).get("move")] == ["03-c.html", "04-d.html"], full.keys())
    KEYS = ("carry", "carryNext", "carry_refused", "transition_in")
    before = json.load(open(os.path.join(d, "motion", "motion.json"), encoding="utf-8"))

    def one(case):
        what, files, had = case
        w = os.path.join(root, "carry-" + re.sub(r"\W+", "-", what))
        shutil.copytree(d, w)
        mj = os.path.join(w, "motion", "motion.json")
        if had is None:
            os.remove(mj)
        else:
            json.dump(dict(before, slides=[s for s in before["slides"] if s["file"] in had]), open(mj, "w"))
        r = plan(w, "--files", *files)
        now = {s["file"]: s for s in manifest(w)["slides"]}
        diff = [f"{f}.{k}: {json.dumps(full[f].get(k))[:120]} → {json.dumps(now[f].get(k))[:120]}" for f in now for k in KEYS if full[f].get(k) != now[f].get(k)]
        stale = plan(w, "--check")
        return what, r, set(files) <= set(now), diff, stale
    cases = [("no plan yet, first of a pair", ["02-b.html"], None), ("no plan yet, second of a pair", ["04-d.html"], None),
             ("no plan yet, middle of a chain", ["03-c.html"], None), ("a plan of the slide alone", ["03-c.html"], ["03-c.html"]),
             ("the whole plan there", ["03-c.html"], list(full)), ("the whole plan there, first", ["02-b.html"], list(full))]
    with ThreadPoolExecutor(3) as x:
        for what, r, there, diff, stale in x.map(one, cases):
            check(f"{what}: the pair is planned as in the whole deck", r.returncode == 0 and there and not diff, (diff, r.stdout[-300:]))
            check(f"{what}: no stale pair is left behind", stale.returncode == 0, stale.stdout)

    # a neighbour somebody edits while this run plans it
    w = os.path.join(root, "carry-busy")
    shutil.copytree(d, w)
    p3, inject = os.path.join(w, "03-c.html"), choreograph.inject
    was = open(p3, encoding="utf-8").read()
    touched = []

    def late(path, *a, **k):
        if not touched and os.path.basename(path) == "02-b.html":
            touched.append(1)
            src = open(p3, encoding="utf-8").read()
            open(p3, "w", encoding="utf-8").write(src.replace("third yard", "third yard today"))
        return inject(path, *a, **k)
    choreograph.inject, argv, sys.argv = late, sys.argv, ["choreograph.py", "--deck-dir", w, "--files", "02-b.html"]
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = choreograph.main()
    finally:
        choreograph.inject, sys.argv = inject, argv
    now = open(p3, encoding="utf-8").read()
    said = out.getvalue() + err.getvalue()
    check("a neighbour edited meanwhile keeps the edit", "third yard today" in now and touched)
    check("… is not given a spec measured on its old body", choreograph.read_spec(now) == choreograph.read_spec(was) and re.search(r"03-c\.html.*(changed|edited)", said), said)
    check("… and motion.json does not claim it was", spec_of(w, "03-c.html")["body_hash"] == full["03-c.html"]["body_hash"], rc)


# ── measure --plan waits for the deck's lock without a check slot ────────────
def lock_checks(root):
    import fcntl
    import check_browser
    print("the motion lock before the check slot")
    d = os.path.join(root, "lock")
    build(d, {"01-a.html": _h1("One slide is planned at a time") + _p("A line under the title")})
    with open(os.path.join(d, "motion", choreograph.MOTION_LOCK), "a+") as mine:
        fcntl.flock(mine, fcntl.LOCK_EX)
        env = dict(os.environ, IMPRIMATUR_CHECK_SLOTS="1", TMPDIR=root)       # (slots of this test's own)
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "measure.py"), "--deck-dir", d, "--files", "01-a.html", "--plan"],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        said = []
        reader = threading.Thread(target=lambda: said.append(p.stderr.readline()), daemon=True)
        reader.start(); reader.join(20)
        slot = os.path.join(root, os.path.basename(check_browser.slot_dir()), "0")
        free = True
        if os.path.isfile(slot):
            with open(slot, "a") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    free = False
        check("a measure --plan that waits for the lock says so and holds no slot", said and "waiting" in said[0] and free and p.poll() is None, (said, free, p.poll()))
        fcntl.flock(mine, fcntl.LOCK_UN)
    out, err = p.communicate(timeout=120)
    check("… and plans and measures once the lock is free", p.returncode in (0, 1) and "MEASURE:" in out and "NOT CHECKED" not in out, (p.returncode, out[-500:], err[-300:]))


# ── the runtime ─────────────────────────────────────────────────────────────
YARD = (_h1("Five lanes open one after another")
        + '<svg style="position:absolute;left:0;top:0" width="1920" height="1080" viewBox="0 0 1920 1080">'
        + "".join(f'<rect id="gate{i}" x="100" y="{250 + 140 * i}" width="80" height="60" fill="rgb(210,210,210)"/>'
                  f'<rect id="van{i}" class="van" x="{1500 - 120 * i}" y="{250 + 140 * i}" width="80" height="60" fill="rgb(40,90,160)"/>' for i in range(5)) + "</svg>")
DASH = (_h1("The dashed limit is drawn")
        + '<svg style="position:absolute;left:0;top:0" width="1920" height="1080" viewBox="0 0 1920 1080">'
          '<path id="limit" d="M 200 400 L 1600 400" fill="none" stroke="rgb(20,20,20)" stroke-width="8" stroke-dasharray="40 24"/>'
          '<path id="shifted" d="M 200 600 L 1600 600" fill="none" stroke="rgb(20,20,20)" stroke-width="8" stroke-dasharray="40 24" stroke-dashoffset="-10"/>'
          '<path id="solid" d="M 200 800 L 1600 800" fill="none" stroke="rgb(20,20,20)" stroke-width="8"/></svg>')
# GSAP's first tick is held back until the frame has been read: what a fast local GSAP does most of the time, every time
HOLD = """Object.defineProperty(navigator, 'webdriver', { get: () => false });
(() => { const raf = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = f => window.gsap && !window.__go ? setTimeout(() => window.requestAnimationFrame(f), 20) : raf(f); })();"""
XS = "sel => [...document.querySelectorAll(sel)].map(e => Math.round(e.getBoundingClientRect().left))"


def runtime_checks(root):
    from check_browser import open_browser
    d = os.path.join(root, "runtime")
    straight = [{"id": "vans", "effect": "fade", "sel": ".van", "at": 0.05, "dur": 0.15, "stagger": 0.25}] + [
        {"id": f"go{i}", "effect": "travel", "token": f"#van{i}", "start": f"#gate{i}", "waypoints": [f"#van{i}"], "straight": True, "speed": 1400, "at": 0.2 + 0.25 * i} for i in range(5)]
    bowed = [straight[0]] + [{k: v for k, v in b.items() if k not in ("straight", "speed")} for b in straight[1:]]
    build(d, {"01-straight.html": YARD, "02-bowed.html": YARD, "03-dash.html": DASH},
          scene={"v": 1, "slides": {"01-straight.html": {"name": "s", "beats": straight}, "02-bowed.html": {"name": "b", "beats": bowed},
                                    "03-dash.html": {"name": "d", "keep": [], "beats": [{"id": f"l{i}", "effect": "draw", "sel": s, "at": 0, "dur": 1.0} for i, s in enumerate(("#limit", "#shifted", "#solid"))]}}})
    print("cold seek")
    with open_browser() as b:
        ctx = b.new_context(viewport={"width": 1920, "height": 1080})
        ctx.add_init_script(HOLD)
        page = ctx.new_page()

        def cold(name, t):
            page.goto("file://" + os.path.join(d, name) + f"?t={t}")
            page.wait_for_function("window.__timelines && Object.keys(window.__timelines).length", timeout=20000, polling=20)
        local = 'data-gsap="vendor/' in open(os.path.join(d, "01-straight.html"), encoding="utf-8").read()
        check("the fixture loads GSAP from vendor/", local)
        for name in ("01-straight.html", "02-bowed.html"):
            bad, moved = [], 0
            for t in (0.6, 0.9, 1.2, 1.5, 1.8):
                cold(name, t)
                first = page.evaluate(XS, ".van")
                again = page.evaluate(f"t => {{ const tl = Object.values(window.__timelines)[0]; tl.time(0, true); tl.time(t, true); return ({XS})('.van'); }}", t)
                moved += sum(x > 110 for x in again)
                if first != again:
                    bad.append((t, first, again))
            check(f"{name}: a slide opened at ?t= shows every token where playing shows it", not bad and moved >= 6, bad or moved)

        print("dashed draw")
        # the ink on one row of the picture, as [from, to] runs in slide px
        from PIL import Image

        def runs(png, y):
            im, out, start = Image.open(io.BytesIO(png)).convert("L"), [], None
            for x in range(190, 1612):
                dark = im.getpixel((x, y)) < 140
                if dark and start is None:
                    start = x
                if not dark and start is not None:
                    out.append((start, x)); start = None
            return out
        cold("03-dash.html", 0)
        page.evaluate("window.__go = 1; window.__imprimatur.frame(99)"); page.wait_for_timeout(120)
        still = {y: runs(page.screenshot(), y) for y in (400, 600, 800)}
        check("the static line is dashed", len(still[400]) == 22 and len(still[800]) == 1, still[400])
        loose, seen = [], 0
        for t in (0.1, 0.2, 0.35, 0.6):
            cold("03-dash.html", t)
            page.wait_for_timeout(60)
            shot = page.screenshot()
            for y in (400, 600):
                now = runs(shot, y)
                seen += len(now)
                # every run but the last is one of the static dashes, in order from the first, and the last is the start of the next
                want = still[y][:len(now)]
                ok = all(abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1 for a, b in zip(now[:-1], want[:-1])) and (not now or (abs(now[-1][0] - want[-1][0]) <= 1 and now[-1][1] <= want[-1][1] + 1))
                if not ok:
                    loose.append((t, y, now[:6]))
        check("at every moment the ink is the static dashes up to the pen", not loose and seen > 20, loose or seen)
        solid = []
        for t in (0.2, 0.35):
            cold("03-dash.html", t); page.wait_for_timeout(60)
            solid.append(runs(page.screenshot(), 800))
        check("a solid line still draws from its start in one piece", all(len(r) == 1 and r[0][0] <= 202 for r in solid) and solid[0][0][1] < solid[1][0][1] < 1600, solid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--keep", default=None)
    ap.add_argument("--only", choices=("files", "carry", "lock", "runtime"))
    a = ap.parse_args()
    if a.no_browser:
        print("test_motion_faults: every case plans a slide in a browser — skipped (--no-browser)")
        return 0
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("test_motion_faults: playwright not installed — skipped")
        return 0
    root = a.keep or tempfile.mkdtemp(prefix="imprimatur-faults-")
    os.makedirs(root, exist_ok=True)
    try:
        for name, fn in (("files", files_checks), ("carry", carry_checks), ("lock", lock_checks), ("runtime", runtime_checks)):
            if a.only in (None, name):
                fn(root)
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"test_motion_faults: {sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
