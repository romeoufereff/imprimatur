#!/usr/bin/env python3
"""Tests for check_browser.py (the limit, one browser), measure.py (every check of a slide in one command),
and the two faults found while building them (2026-12-23): caches that lost each other's results, and a
named slide that qa.py passed without checking it.

    python3 scripts/test_measure.py
"""
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_tmp = tempfile.TemporaryDirectory()
os.environ["TMPDIR"] = _tmp.name            # the slots of this test, not the machine's
tempfile.tempdir = None
import check_browser as C  # noqa: E402
import measure as M  # noqa: E402
import motion_strip  # noqa: E402

fails = []


def check(name, ok, got=""):
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  → {got}"))
    if not ok:
        fails.append(name)


def child(code, **env):
    return subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {HERE!r})\n" + code], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, **env))


HOLD = "import check_browser as C, time\nwith C.slot(bulk={bulk}) as w:\n    print('in', flush=True); time.sleep({s})\n"


def held(n, bulk=False, s=20, slots=2):
    ps = [child(HOLD.format(bulk=bulk, s=s), IMPRIMATUR_CHECK_SLOTS=str(slots)) for _ in range(n)]
    for p in ps:
        p.stdout.readline()
    return ps


def stop(ps):
    for p in ps:
        p.kill(); p.wait(); p.stdout.close()


@contextlib.contextmanager
def slots(n, wait=None):
    was, C.WAIT_S = C.WAIT_S, wait if wait is not None else C.WAIT_S
    os.environ["IMPRIMATUR_CHECK_SLOTS"] = str(n)
    try:
        yield
    finally:
        C.WAIT_S = was
        del os.environ["IMPRIMATUR_CHECK_SLOTS"]


# ── the limit ─────────────────────────────────────────────────────────────────
with slots(2, wait=0.6):
    ps = held(2)
    with C.slot() as w:
        check("with every slot taken a check waits, then goes ahead without one", 0.55 <= w < 3, w)
    t = time.monotonic(); ps[0].send_signal(signal.SIGKILL); ps[0].wait()
    with C.slot() as w:
        check("a check that was killed gives its slot back", w < 0.4, w)
        with C.slot() as w2:
            check("a slot inside a slot is free", w2 == 0.0, w2)
    stop(ps)
    ps = held(1, bulk=True)
    with C.slot(bulk=True) as w:
        check("bulk work never takes the last slot", w >= 0.55, w)
    with C.slot() as w:
        check("… and one slide's check gets it at once", w < 0.3, w)
    stop(ps)
with slots(0):
    with C.slot() as w:
        check("IMPRIMATUR_CHECK_SLOTS=0 turns the limit off", w == 0.0, w)
check("the depth is back to nothing", C._state["depth"] == 0, C._state)

# ── one browser ───────────────────────────────────────────────────────────────
with C.shared():
    with C.open_browser(["--mute-audio"]) as a:
        a.new_page(); check("a check works on a page of its own", len(a.contexts) == 1)
    with C.open_browser(["--mute-audio"]) as b:
        check("the next check gets the same browser, without the last one's pages", b is a and not b.contexts, b.contexts)
    with C.open_browser(["--hide-scrollbars"]) as c:
        check("other launch flags get another browser", c is not a)
    try:
        with C.open_browser(["--mute-audio"]) as b:
            b.new_page(); raise RuntimeError("a check that crashed")
    except RuntimeError:
        pass
    check("a crashed check leaves no page behind", not a.contexts, a.contexts)
check("shared() closes its browsers and its session", not a.is_connected() and C._state["session"] is None)

# ── measure: the verdict ──────────────────────────────────────────────────────
deck = os.path.join(_tmp.name, "deck")
os.makedirs(deck)
MOVES, STILL = "01-moves.html", "02-still.html"
open(os.path.join(deck, MOVES), "w").write('<html><script id="imprimatur-motion"></script></html>')
open(os.path.join(deck, STILL), "w").write("<html></html>")
import ambition_score  # noqa: E402
import motion_harness  # noqa: E402
import qa  # noqa: E402


@contextlib.contextmanager
def said(static=("", 0), drawing=None, motion=None):
    """The three checks, each replaced by what it prints and its exit code."""
    drawing = drawing or (json.dumps({"slides": [{"file": f, "label": "own drawing"} for f in (MOVES, STILL)]}), 0)
    motion = motion or (json.dumps([{"file": MOVES, "findings": [], "duration": 2, "title_at": 0.3}]), 0)
    was = [(m, m.main) for m in (qa, ambition_score, motion_harness)]
    asked = {}

    def fake(name, text, rc):
        def main():
            asked[name] = sys.argv[1:]
            print(text)
            if isinstance(rc, BaseException):
                raise rc
            return rc
        return main
    for (m, _), (text, rc) in zip(was, (static, drawing, motion)):
        m.main = fake(m.__name__, text, rc)
    try:
        yield asked
    finally:
        for m, f in was:
            m.main = f


def verdict(files=(MOVES, STILL), **kw):
    import io
    out, was = io.StringIO(), sys.argv
    sys.argv = ["measure.py", "--deck-dir", deck, "--files", *files, "--json"]
    try:
        with said(**kw) as asked, contextlib.redirect_stdout(out):
            rc = M.main()
    finally:
        sys.argv = was
    return rc, json.loads(out.getvalue()), asked


rc, r, asked = verdict()
check("nothing found: exit 0", rc == 0 and r["pass"], (rc, r))
check("the motion check runs on the slide that moves, not on the still one",
      MOVES in asked["motion_harness"] and STILL not in asked["motion_harness"], asked)
rc, r, _ = verdict(static=(f"{MOVES}\n  FAIL  overflow: h1\n{STILL}  OK\n", 1))
check("a static FAIL lands under its slide: exit 1", rc == 1 and r["slides"][MOVES] == ["static: overflow: h1"] and not r["slides"][STILL], (rc, r))
rc, r, _ = verdict(motion=(json.dumps([{"file": MOVES, "findings": [{"kind": "DEAD STRETCH", "el": "x", "t": 1}]}]), 1))
check("a motion finding: exit 1", rc == 1 and "DEAD STRETCH" in r["slides"][MOVES][0], (rc, r))
rc, r, _ = verdict(drawing=(json.dumps({"slides": [{"file": MOVES, "label": "own drawing"}]}), 0))
check("a check that skipped a slide is not a pass: exit 2", rc == 2 and not r["pass"], (rc, r))
for name, kw in {"static": {"static": ("", RuntimeError("no browser"))}, "motion": {"motion": ("Traceback", 1)},
                 "drawing": {"drawing": ("", SystemExit("error: gone"))}}.items():
    rc, r, _ = verdict(**kw)
    check(f"the {name} check could not run: exit 2, and it says so", rc == 2 and not r["pass"] and any(e.startswith(name) for e in r["errors"]), (rc, r))
rc, r, _ = verdict(motion=(json.dumps([{"file": MOVES, "error": "no timeline"}]), 1))
check("a slide the harness could not measure: exit 2", rc == 2, (rc, r))
p = subprocess.run([sys.executable, os.path.join(HERE, "measure.py"), "--deck-dir", deck, "--files", "09-none.html"], capture_output=True, text=True)
check("a slide that is not there: exit 2", p.returncode == 2 and "09-none.html" in p.stderr, (p.returncode, p.stderr))

got = motion_strip.from_samples([0, 0.05, 0.1, 0.15, 0.2], list("abcde"), n=8)
check("the strip's moments come from the harness's samples, each once, first to last",
      got[0] == (0, "a") and got[-1] == (0.2, "e") and len({t for t, _ in got}) == len(got), got)

# ── frames measured as they are shot give what comparing them all afterwards gives ─────
import io  # noqa: E402
import random  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
H, rnd = motion_harness, random.Random(7)


def frame(box, words, dot=None):
    im = Image.new("RGB", (400, 300), (255, 255, 255)); dr = ImageDraw.Draw(im)
    if box:
        dr.rectangle((50, 50, 350, 250), outline=(220, 0, 90), width=4)
    if words:
        dr.rectangle((80, 120, 300, 160), fill=(20, 20, 20))
    if dot:
        dr.ellipse((dot[0], dot[1], dot[0] + 9, dot[1] + 9), fill=(0, 90, 200))
    return im


def png(im):
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def film_answers(how):
    rest = frame(True, True)
    shots = [frame(k >= 2, k >= 7, (rnd.randrange(390), rnd.randrange(290)) if k % 3 else None) for k in range(16)] + [rest, rest]
    card = {"id": "a", "role": "scene", "effect": "draw", "tag": "rect", "x": 50, "y": 50, "w": 300, "h": 200, "at": 0.1}
    words = {"1": {"t": "Alpha", "r": [[80, 120, 300, 160]]}}
    line, spots = {"x": 80, "y": 120, "w": 220, "h": 40}, [{"x": rnd.randrange(330), "y": rnd.randrange(230), "w": 60.5, "h": 55.25} for _ in range(12)]
    film = H.Film(rest)
    film.watch(card, [line]); film.watch(line); film.watch(line, against="first")
    for box, inside in H.word_boxes([card], words):
        film.watch(box, inside)
        for ln in inside:
            film.watch(ln); film.watch(ln, against="first")
    for sp in spots:
        film.watch(sp)
    for im in shots:
        film._wait = png(im); film.develop()
    check(how + "the film's distances are the ones every frame compared in full gives",
          all(film.distances(sp) == H.distances(shots, sp, rest=rest) for sp in spots + [line])
          and film.distances(card, [line]) == H.distances(shots, card, [line], rest=rest)
          and film.distances(line, against="first") == H.distances(shots, line, against="first"))
    check(how + "… its dead-stretch series too", H.change_series(film, 0.05) == H.change_series(shots, 0.05))
    times = [round(0.05 * k, 2) for k in range(16)]
    a, b = H.empty_containers([card], words, film, times, rest), H.empty_containers([card], words, shots, times, rest)
    check(how + "… and an empty container is found from either", a == b and [x["kind"] for x in a] == ["EMPTY CONTAINER"], (a, b))
    check(how + "a frame kept as its PNG comes back as it was", all(film[i].tobytes() == shots[i].tobytes() for i in (0, 17, 5, 5, 9)) and len(film) == 18)
    big = [im.resize((1920, 1080)) for im in shots[:9]]       # the size the slides are: the grey copy is made again only where something changed
    film = H.Film(big[-1])
    film.watch(line, spots[:2])
    for im in big:
        film._wait = png(im); film.develop()
    check(how + "at a slide's own size: the grey copies and a box with holes in it",
          all(a.tobytes() == H._grey_small(im).tobytes() for a, im in zip(film.small, big)) and film.distances(line, spots[:2]) == H.distances(big, line, spots[:2], rest=big[-1]))


library, H.cv2 = H.cv2, None
film_answers("Pillow: ")
H.cv2 = library
if library:
    film_answers("OpenCV, held against Pillow: ")
else:
    print("skip  OpenCV is not installed: the Pillow way alone was tested")


# ── the browser is the pinned one ────────────────────────────────────────────
import doctor  # noqa: E402
want = doctor.pinned(os.path.join(os.path.dirname(HERE), "requirements.txt"), "playwright")
rows = []
for have in (want, "1.40.0"):
    rep = doctor.Report()
    doctor.check_playwright_version(rep, have)
    rows.append(rep.rows)
check("requirements.txt pins Playwright, and doctor names another version", bool(want) and rows[0] == [] and rows[1][0]["level"] == doctor.WARN and want in rows[1][0]["fix"], rows)

# ── the harness lets go of its browser before another check gets one ──────────
with C.shared():
    with open(os.devnull, "w") as null, contextlib.redirect_stdout(null), contextlib.redirect_stderr(null):
        M.call(motion_harness.main, ["motion_harness.py", deck, MOVES, "--no-cache", "--workers", "1"])
    left = [c for b in C._state["session"].browsers.values() for c in b.contexts]
    check("motion_harness.main() leaves no page open (it waited for the garbage collector, and a later check hung)", not left, left)

# ── several runs of one deck at once keep each other's results ────────────────
SAVE = """import os, time
{imp}
time.sleep(max(0, {at} - time.time()))
for k in range(8):
    {save}
"""
at = time.time() + 2.5
ps = [child(SAVE.format(imp="import result_cache as R", at=at, save=f"s = R.Store({deck!r}, 'harness-slides'); s.put(f'{i}-{{k}}', {{'v': k}}); s.save()")) for i in range(6)]
ps += [child(SAVE.format(imp="import render_checks as R", at=at, save=f"R._save_cache({deck!r}, {{f'{i}-{{k}}': {{'v': k}}}})")) for i in range(6)]
outs = [p.communicate()[0] for p in ps]
check("the cache writers ran", all(p.returncode == 0 for p in ps), [o for o in outs if o][:1])
import render_checks  # noqa: E402
n = len(json.load(open(os.path.join(deck, ".imprimatur-cache", "harness-slides.json"))))
check("six runs at once: the harness's store keeps all 48 results", n == 48, n)
n = len(render_checks._load_cache(deck))
check("six runs at once: qa.py's cache keeps all 48 results", n == 48, n)

# ── qa.py --files checks what it is given ─────────────────────────────────────
import argparse  # noqa: E402
json.dump({"slides": [{"file": MOVES}]}, open(os.path.join(deck, "deck-state.json"), "w"))


def targets(files, cwd=None):
    was = os.getcwd()
    try:
        os.chdir(cwd or was)
        return [os.path.basename(t) for t in qa.resolve_targets(argparse.Namespace(deck_dir=deck, files=files, slides=None, targets=[]))[0]]
    except SystemExit as e:
        return e.code
    finally:
        os.chdir(was)


check("a slide not logged yet is checked", targets([STILL]) == [STILL], targets([STILL]))
rel = os.path.join("deck", MOVES)
check("a path relative to where the command runs is checked", targets([rel], _tmp.name) == [MOVES], targets([rel], _tmp.name))
check("a slide that is not there is an error, not a pass", targets(["09-none.html"]) not in (0, None, []) and not isinstance(targets(["09-none.html"]), list),
      targets(["09-none.html"]))

print(f"\n{len(fails)} failure(s)")
_tmp.cleanup()
sys.exit(1 if fails else 0)
