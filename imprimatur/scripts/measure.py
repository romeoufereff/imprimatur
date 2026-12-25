#!/usr/bin/env python3
"""
Every check of a slide in one command, in one process and one browser.

    imprimatur measure --deck-dir D --files NN-slug.html [more …] [--plan] [--look DIR] [--no-cache] [--json]

A designer or a motion director used to run three to five commands per slide (choreograph.py, qa.py,
motion_harness.py, motion_strip.py, ambition_score.py, a render), each starting its own Python,
Playwright driver and browser, and read as many reports. This runs the same scripts, unchanged, one
after another inside check_browser.shared(): the same rules, the same thresholds, the same caches,
one start, and one list of what to fix. It judges nothing itself.

  static    validate.py, the copy lint and every render check, the motion check included (qa.py --files)
  drawing   ambition_score.py: a slide that is its template with the words changed
  motion    motion_harness.py, on slides that carry motion
  --plan    choreograph.py --files first (after an edit of a slide or of its director scene)
  --look DIR  NN-still.png (WebKit, 960×540) and, with motion, NN-strip.png (8 frames of the build)

Exit 0 when nothing is left to fix, 1 with findings, 2 when a check could not run (that is never a pass).
"""
import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_browser  # noqa: E402

RENDER = os.path.normpath(os.path.join(HERE, "..", "skills", "deck-review", "scripts", "render.py"))
STILL_S = 60
MOTION_MARK = 'id="imprimatur-motion"'


def call(main, argv):
    """A script's own main() with this command line, in this process → (exit code, stdout, stderr)."""
    out, err, was = io.StringIO(), io.StringIO(), sys.argv
    sys.argv = [str(a) for a in argv]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = main()
            except SystemExit as e:
                rc = e.code
                if isinstance(rc, str):
                    print(rc, file=sys.stderr)
                    rc = 1
    except Exception as e:  # noqa: BLE001 — a crashed check is reported as one that could not run
        return 2, out.getvalue(), err.getvalue() + f"{type(e).__name__}: {e}"
    finally:
        sys.argv = was
    return int(rc or 0), out.getvalue(), err.getvalue()


def _last(text, n=3):
    return " / ".join([x.strip() for x in text.splitlines() if x.strip()][-n:])[-600:] or "no output"


def run(deck, files, plan=False, look=None, cache=True):
    """→ {"slides": {name: [finding, …]}, "errors": [...], "notes": [...], "pictures": [...], "seconds": {...}}"""
    import ambition_score
    import motion_harness
    import qa
    names = [os.path.basename(f) for f in files]
    paths = [os.path.join(deck, n) for n in names]
    r = {"slides": {n: [] for n in names}, "errors": [], "notes": [], "pictures": [], "seconds": {}}
    off = [] if cache else ["--no-cache"]

    def timed(what, main, argv):
        t = time.monotonic()
        res = call(main, argv)
        r["seconds"][what] = round(r["seconds"].get(what, 0) + time.monotonic() - t, 1)
        return res

    if plan:
        # The deck's motion lock before the check slot, the order choreograph.py takes them in: a run that
        # waited for the lock while it held a slot kept the lock's holder waiting for that slot (60 s).
        # choreograph.main() finds the lock held here and lets it go when the plan is written.
        import choreograph
        if choreograph.deck_motion(choreograph.load_state(deck), deck).get("enabled"):
            try:
                choreograph.take_motion_lock(os.path.join(deck, "motion"))
            except choreograph.LockBusy as e:
                r["errors"].append(f"plan: {e}")
                return r
    with check_browser.shared():
        if plan:
            rc, out, err = timed("plan", choreograph.main, ["choreograph.py", "--deck-dir", deck, "--files"] + paths)
            r["notes"] += [x.strip() for x in (out + err).splitlines()
                           if re.search(r": labels — |resolve to nothing|refused|skipped|not placed|unknown|WARN|error", x, re.I)][:12]
            if rc:
                r["errors"].append(f"plan: choreograph.py could not plan (exit {rc}): {_last(err or out)}")
                return r

        # the stills are WebKit's, a browser of their own that takes seconds to start and little work: beside the checks
        stills = {n: _start_still(deck, n, look) for n in names} if look else {}
        rc, out, err = timed("static", qa.main, ["qa.py", "--deck-dir", deck, "--files"] + paths + off)
        found = _by_slide(out, names, r["slides"])
        if rc and not found:
            r["errors"].append(f"static: qa.py did not finish (exit {rc}): {_last(err or out)}")

        rc, out, err = timed("drawing", ambition_score.main, ["ambition_score.py", "--deck-dir", deck, "--json", "--files"] + paths)
        try:
            rows = {s["file"]: s for s in json.loads(out)["slides"]}
        except (ValueError, KeyError, TypeError):
            rows = {}
        for n in names:
            if n not in rows:
                r["errors"].append(f"drawing: ambition_score.py gave no row for {n}: {_last(err or out)}")
            elif rows[n]["label"] == "bare template" and not rows[n].get("waived"):
                r["slides"][n].append("drawing: " + ambition_score.finding_text(rows[n]))

        films = {}
        moving = [n for n in names if MOTION_MARK in open(os.path.join(deck, n), encoding="utf-8").read()]
        if moving:
            motion_harness.FILMS = films
            rc, out, err = timed("motion", motion_harness.main, ["motion_harness.py", deck] + moving + ["--json", "--workers", "1"] + off)
            try:
                rows = {s["file"]: s for s in json.loads(out)}
            except (ValueError, KeyError, TypeError):
                rows = {}
            for n in moving:
                s = rows.get(n)
                if not s:
                    r["errors"].append(f"motion: motion_harness.py gave no result for {n}: {_last(err or out)}")
                elif s.get("error"):
                    r["errors"].append(f"motion: {n}: {s['error']}")
                else:
                    r["slides"][n] += [f"motion: {x['kind']} at {x['t']} · {x['el']}" + (f" — {x['detail']}" if x.get("detail") else "")
                                       for x in s.get("findings") or []]
                    r["notes"].append(f"{n}: {s.get('duration')} s of build, title readable at {s.get('title_at')} s")
            if rc and rows and not any(s.get("findings") or s.get("error") for s in rows.values()):
                r["errors"].append(f"motion: motion_harness.py found something it did not name (exit {rc}); run it directly on {', '.join(moving)}")

        if look:
            for n in names:
                _pictures(timed, r, deck, n, look, n in moving, stills[n], films.pop(n, None))
    return r


def _by_slide(text, names, slides):
    """qa.py's printed FAIL lines, sorted under their slide → how many."""
    k, cur = 0, None
    for line in text.splitlines():
        head = line.split("  ")[0].strip()
        if line and not line.startswith(" "):
            cur = head if head in names else None
        elif cur and line.strip().startswith("FAIL"):
            slides[cur].append("static: " + line.strip()[4:].strip())
            k += 1
        elif not cur and line.strip().startswith("FAIL"):
            slides.setdefault("(deck)", []).append("static: " + line.strip()[4:].strip())
            k += 1
    return k


def _start_still(deck, name, look):
    """render.py on one slide, started and not waited for. It works inside the slot this run holds."""
    os.makedirs(look, exist_ok=True)
    png = os.path.join(look, os.path.splitext(name)[0] + "-still.png")
    with contextlib.suppress(OSError):
        os.remove(png)                       # an old picture must not stand in for one that failed
    return png, subprocess.Popen([sys.executable, RENDER, os.path.join(deck, name), "--out", png], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, env=dict(os.environ, IMPRIMATUR_CHECK_SLOTS="0"))


def _pictures(timed, r, deck, name, look, moving, still, film):
    from PIL import Image
    path, stem = os.path.join(deck, name), os.path.splitext(name)[0]
    png, proc = still
    t = time.monotonic()
    try:
        out = proc.communicate(timeout=STILL_S)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        out = f"no picture after {STILL_S} s"
    r["seconds"]["look"] = round(r["seconds"].get("look", 0) + time.monotonic() - t, 1)
    if proc.returncode or not os.path.isfile(png):
        r["errors"].append(f"look: no still of {name}: {_last(out)}")
    else:
        im = Image.open(png)
        im.resize((im.width // 2, im.height // 2), Image.LANCZOS).save(png)
        r["pictures"].append(png)
    if moving:
        import motion_strip
        png = os.path.join(look, stem + "-strip.png")
        rc, out, err = 0, "", ""
        if film:                             # the harness has just shot this slide every 50 ms
            shots = motion_strip.from_samples(*film)
            motion_strip.tile(shots, 0.35, cols=4).save(png)
        else:
            rc, out, err = timed("look", motion_strip.main, ["motion_strip.py", path, "--out", png])
        if rc:
            r["errors"].append(f"look: no filmstrip of {name}: {_last(err or out)}")
        else:
            r["pictures"].append(png)


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--files", nargs="+", required=True, metavar="FILE")
    ap.add_argument("--plan", action="store_true", help="Plan the motion again first (choreograph.py --files)")
    ap.add_argument("--look", metavar="DIR", help="Also write a still and a filmstrip of each slide into this folder")
    ap.add_argument("--no-cache", action="store_true", help="Measure again what an unchanged slide would take from the caches")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    deck = os.path.abspath(a.deck_dir)
    wrong = [f for f in a.files if not os.path.isfile(os.path.join(deck, os.path.basename(f)))]
    if wrong:
        print(f"error: no such slide in {deck}: {', '.join(wrong)}", file=sys.stderr)
        return 2
    t = time.monotonic()
    r = run(deck, a.files, a.plan, a.look and os.path.abspath(a.look), not a.no_cache)
    n = sum(len(v) for v in r["slides"].values())
    rc = 2 if r["errors"] else (1 if n else 0)
    r["pass"], r["seconds"]["all"] = rc == 0, round(time.monotonic() - t, 1)
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
        return rc
    for name, fs in r["slides"].items():
        print(f"{name}: " + ("OK" if not fs and not r["errors"] else f"{len(fs)} to fix"))
        for f in fs:
            print(f"  FAIL  {f}")
    for e in r["errors"]:
        print(f"NOT CHECKED  {e}")
    for x in r["notes"]:
        print(f"note  {x}")
    for p in r["pictures"]:
        print(f"look  {p}")
    print(f"MEASURE: {'PASS' if rc == 0 else 'FAIL'} ({r['seconds']['all']} s)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
