#!/usr/bin/env python3
"""Tests for render_checks' cache (.qa-cache.json): every check re-runs when its input changed, and
only then.

The static checks read the slide without its motion block; the motion check reads the whole slide
and the runtime. Seeded on a two-slide deck (one with a motion block, one without), with the two
check functions counted instead of run (no browser):

  * cold: both checks on the motion slide, the static checks on the other;
  * warm: nothing runs, both slides come from the cache;
  * a re-choreograph (only the motion block rewritten): the motion check alone re-runs;
  * a body edit: both checks re-run on that slide, the other slide stays cached;
  * a new runtime (motion/motion.js): both checks re-run on the motion slide only;
  * the block removed: the static checks re-run (the slide now renders without the runtime);
  * a slide's counts are the single pass's: static failures + motion failures, and an error
    still floors the count at 1;
  * --no-cache runs everything.

Usage:  python3 scripts/test_qa_cache.py
"""
import contextlib
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render_checks as rc  # noqa: E402
from ds_config import load  # noqa: E402

PASSED, FAILED = [], []


def check(name, ok, detail=""):
    (PASSED if ok else FAILED).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail and not ok else ""))


BLOCK = ('<script id="imprimatur-motion-spec" type="application/json">{"v":1,"budget_ms":%d}</script>\n'
         '<script id="imprimatur-motion" src="motion/motion.js" data-gsap="vendor/gsap.min.js"></script>\n')


def slide(body, block=None):
    return f"<!DOCTYPE html><html><head><title>x</title>\n{block or ''}</head><body><div id=\"slide\">{body}</div></body></html>\n"


CALLS = {"static": [], "motion": []}
STATIC_FAILS = {"a.html": 0, "b.html": 0}
STATIC_ERRORS = {"a.html": [], "b.html": []}
MOTION_FAILS = {"a.html": []}


def fake_static(page, path, *a, **k):
    n = os.path.basename(path)
    CALLS["static"].append(n)
    raw = STATIC_FAILS[n]
    errors = list(STATIC_ERRORS[n])
    e = {"file": n, "errors": errors, "motion": None, "motion_fails": [], "failures": max(raw, 1) if errors else raw,
         "pass": raw == 0 and not errors, "cached": False}
    return e, raw


def fake_motion(page, path, ds):
    n = os.path.basename(path)
    if "imprimatur-motion" not in open(path, encoding="utf-8").read():
        return {"motion": None, "motion_fails": []}
    CALLS["motion"].append(n)
    return {"motion": {"file": n}, "motion_fails": list(MOTION_FAILS.get(n, []))}


class _Stub:
    def __getattr__(self, name):
        return _Stub()

    def __call__(self, *a, **k):
        return _Stub()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def run(deck, use_cache=True):
    CALLS["static"].clear()
    CALLS["motion"].clear()
    paths = [os.path.join(deck, "a.html"), os.path.join(deck, "b.html")]
    with contextlib.redirect_stderr(open(os.devnull, "w")):
        res, total = rc.run(paths, DS, deck_dir=deck, use_cache=use_cache)
    return res, total, sorted(CALLS["static"]), sorted(CALLS["motion"])


DS = None


def main():
    global DS
    DS = load()
    rc._check_static, rc._check_motion = fake_static, fake_motion
    import playwright.sync_api as sa
    sa.sync_playwright = lambda: _Stub()           # no browser: the checks are counted, not run
    import deck_offline
    deck_offline.refresh = lambda d: None

    deck = tempfile.mkdtemp(prefix="qa-cache-")
    os.makedirs(os.path.join(deck, "motion"))
    rt = os.path.join(deck, "motion", "motion.js")
    open(rt, "w").write("/* runtime v1 */")
    a, b = os.path.join(deck, "a.html"), os.path.join(deck, "b.html")
    open(a, "w").write(slide("<h1>A</h1>", BLOCK % 2000))
    open(b, "w").write(slide("<h1>B</h1>"))

    res, total, st, mo = run(deck)
    check("cold: the static checks on both slides, the motion check on the motion slide", st == ["a.html", "b.html"] and mo == ["a.html"], f"{st} {mo}")
    res, total, st, mo = run(deck)
    check("warm: nothing runs, both slides from the cache", not st and not mo and all(e["cached"] for e in res.values()), f"{st} {mo}")

    open(a, "w").write(slide("<h1>A</h1>", BLOCK % 2400))       # choreograph rewrote the block only
    res, total, st, mo = run(deck)
    check("a re-choreograph (the motion block alone rewritten): only the motion check re-runs", st == [] and mo == ["a.html"], f"{st} {mo}")
    check("… and the other slide stays cached", res["b.html"]["cached"] and not res["a.html"]["cached"])

    open(a, "w").write(slide("<h1>A, edited</h1>", BLOCK % 2400))
    res, total, st, mo = run(deck)
    check("a body edit: both checks re-run on that slide, the other stays cached", st == ["a.html"] and mo == ["a.html"] and res["b.html"]["cached"], f"{st} {mo}")

    open(rt, "w").write("/* runtime v2 */")
    res, total, st, mo = run(deck)
    check("a new runtime: both checks re-run on the motion slide, never on the slide without one", st == ["a.html"] and mo == ["a.html"], f"{st} {mo}")

    open(a, "w").write(slide("<h1>A, edited</h1>"))               # choreograph --strip
    res, total, st, mo = run(deck)
    check("the block removed: the static checks re-run (the page no longer loads the runtime)", st == ["a.html"] and mo == [], f"{st} {mo}")
    check("… and its entry carries no motion result", res["a.html"]["motion"] is None and res["a.html"]["motion_fails"] == [])

    # the counts are the single pass's: static + motion failures; an error floors the count at 1
    open(a, "w").write(slide("<h1>A, counted</h1>", BLOCK % 2000))
    STATIC_FAILS["a.html"], MOTION_FAILS["a.html"] = 2, ["stale spec"]
    res, total, st, mo = run(deck)
    e = res["a.html"]
    check("a slide's failures are its static failures plus its motion failures", e["failures"] == 3 and e["pass"] is False and total == 3, f"{e['failures']} / {total}")
    open(a, "w").write(slide("<h1>A, motion only</h1>", BLOCK % 2000))
    STATIC_FAILS["a.html"], MOTION_FAILS["a.html"] = 0, []
    STATIC_ERRORS["a.html"] = ["overflow check error: boom"]
    res, total, st, mo = run(deck)
    e = res["a.html"]
    check("an error still counts at least one failure", e["failures"] == 1 and e["pass"] is False, f"{e['failures']}")
    STATIC_ERRORS["a.html"] = []
    res, total, st, mo = run(deck)
    check("an entry with an error is never cached", st == ["a.html"], f"{st}")
    res, total, st, mo = run(deck, use_cache=False)
    check("--no-cache: every check runs", st == ["a.html", "b.html"] and mo == ["a.html"], f"{st} {mo}")

    # ── I5 (2026-12-19): what else the keys cover ──
    run(deck)
    res, total, st, mo = run(deck)
    check("I5: warm again before the key checks", not st and not mo, f"{st} {mo}")
    # a file the slide names (an image, vendor/tailwind.css): that slide's static checks re-run
    open(os.path.join(deck, "pic.svg"), "w").write("<svg xmlns='http://www.w3.org/2000/svg'/>")
    open(b, "w").write(slide('<h1>B</h1><img src="pic.svg">'))
    run(deck)
    open(os.path.join(deck, "pic.svg"), "w").write("<svg xmlns='http://www.w3.org/2000/svg' width='9'/>")
    res, total, st, mo = run(deck)
    check("I5: a changed image the slide names: its static checks re-run, nothing else", st == ["b.html"] and mo == [], f"{st} {mo}")
    # the spec-only rewrite (choreograph) still keeps the static hit with the new key
    open(a, "w").write(slide("<h1>A, motion only</h1>", BLOCK % 3100))
    res, total, st, mo = run(deck)
    check("I5: a motion-spec-only rewrite keeps the static hit; the motion check re-runs", st == [] and mo == ["a.html"], f"{st} {mo}")
    # a visible change misses
    open(a, "w").write(slide("<h1>A, motion only, now visible</h1>", BLOCK % 3100))
    res, total, st, mo = run(deck)
    check("I5: a visible change misses (both checks re-run on that slide)", st == ["a.html"] and mo == ["a.html"], f"{st} {mo}")
    # the deck's plan (motion/motion.json) says something new about this slide: the motion check re-runs
    import check_motion
    real_df = check_motion.deck_findings
    check_motion.deck_findings = lambda d, n: dict(real_df(d, n), hero="hero budget spent")
    res, total, st, mo = run(deck)
    check("I5: a new deck-plan finding for the slide (motion.json): the motion check alone re-runs", st == [] and mo == ["a.html"], f"{st} {mo}")
    check_motion.deck_findings = real_df
    run(deck)
    # the engine's own sources: every check re-runs
    import result_cache
    real_engine = result_cache._ENGINE.get("h")
    result_cache._ENGINE["h"] = "a-changed-engine"
    res, total, st, mo = run(deck)
    check("I5: a change to the engine's sources re-runs every check", st == ["a.html", "b.html"] and mo == ["a.html"], f"{st} {mo}")
    result_cache._ENGINE["h"] = real_engine
    run(deck)
    # the pack: a file of it changes (a font, a logo, a template) — every check re-runs
    import shutil
    from ds_config import load as ds_load
    pack = os.path.join(tempfile.mkdtemp(prefix="qa-pack-"), "pack")
    shutil.copytree(DS.root, pack, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".git"))
    DS = ds_load(pack)
    run(deck)
    res, total, st, mo = run(deck)
    check("I5: warm on the copied pack", not st and not mo, f"{st} {mo}")
    some = sorted(os.path.join(d, f) for d, _, fs in os.walk(pack) for f in fs if f.endswith((".woff2", ".svg", ".png", ".html")))[0]
    with open(some, "ab") as fh:
        fh.write(b"\n")
    res, total, st, mo = run(deck)
    check("I5: a change to any file of the pack re-runs every check", st == ["a.html", "b.html"] and mo == ["a.html"], f"{st} {os.path.relpath(some, pack)}")

    print(f"\n{len(PASSED)}/{len(PASSED) + len(FAILED)} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
