#!/usr/bin/env python3
"""Calibrated motion crit (H6): motion_strip.py `--around peak`, and the critic's anchors and rules.

    python3 scripts/test_motion_strip.py [--no-browser]

Checks
  pure     change_series measures the change between neighbouring frames; peak_times centres the
           samples on the largest one, `PEAK_STEP` apart, clamped inside the entrance (a peak at
           the very start or end still gives n frames inside it); nothing moving → the even spread
  browser  a slide whose small line fades at 0.1 s and whose big block fades in at 1.4–1.8 s:
           --around peak finds the peak inside the block's fade and every frame within 0.3 s
           of it, where the even strip spreads its frames from 0 to the end
  crit     roles/motion-crit.md and the generated agent carry the score anchors (5 student … 9
           shortlist, "most first renders deserve 5–7"), the impression rule, the --around peak
           strip, the Joins row and the four story rules; the director's role carries the rules
Needs numpy and Pillow; the browser part Playwright (and the GSAP CDN, as test_motion_harness).
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[:400]}"))


def main():
    from PIL import Image
    import motion_strip as ms
    grey = lambda v: Image.new("RGB", (320, 180), (v, v, v))
    shots = [(0.0, grey(0)), (0.1, grey(10)), (0.2, grey(200)), (0.3, grey(205))]
    ser = ms.change_series(shots)
    check("pure: the change is measured between neighbours, stamped halfway",
          [round(t, 2) for t, _ in ser] == [0.05, 0.15, 0.25] and round(max(ser, key=lambda x: x[1])[0], 2) == 0.15, ser)
    times, peak = ms.peak_times([(0.2, 1.0), (1.5, 9.0), (2.4, 2.0)], 5, 3.0)
    check("pure: five frames centred on the peak, PEAK_STEP apart",
          peak == 1.5 and len(times) == 5 and abs(times[2] - 1.5) < 1e-6 and all(abs((b - a) - ms.PEAK_STEP) < 1e-6 for a, b in zip(times, times[1:])), times)
    t0, _ = ms.peak_times([(0.01, 5.0)], 6, 2.0)
    t1, _ = ms.peak_times([(1.99, 5.0)], 6, 2.0)
    check("pure: a peak at the start or the end still gives every frame inside the entrance",
          t0[0] == 0 and len(t0) == 6 and t1[-1] <= 2.0 and len(t1) == 6 and t1 == sorted(t1), (t0, t1))
    te, pe = ms.peak_times([(0.5, 0.0), (1.0, 0.0)], 4, 1.5)
    check("pure: nothing moved → the even spread, no peak", pe is None and te == [0.0, 0.5, 1.0, 1.5], te)

    plugin = os.path.dirname(HERE)
    crit = open(os.path.join(plugin, "roles", "motion-crit.md"), encoding="utf-8").read()
    agent = open(os.path.join(plugin, "agents", "motion-crit.md"), encoding="utf-8").read()
    director = open(os.path.join(plugin, "roles", "motion-director.md"), encoding="utf-8").read()
    anchors = ["| 5 | student work", "| 6 | a template", "| 7 | solid professional", "| 8 | agency", "| 9 | award shortlist",
               "Most first renders deserve 5–7", "At least one FIX must raise the impression", "--around peak", "**Joins**",
               "a declining metric never rises in", "beats are \"the point\"", "no three push-ins in a row",
               "a chart carried across a cut keeps each data point's identity"]
    missing = [a for a in anchors if a not in crit]
    check("crit: the role carries the score anchors, the impression rule, the peak strip, the Joins row and the four rules", not missing, missing)
    check("crit: the generated agent is rebuilt from the role (build_adapters.py)", all(a in agent for a in anchors), [a for a in anchors if a not in agent])
    rules = ["A declining metric never rises in", "At most a quarter of the deck's beats are the point", "No three push-ins in a row", "keeps each data point's identity"]
    check("crit: the director's role carries the four rules", all(r in director for r in rules), [r for r in rules if r not in director])

    if "--no-browser" in sys.argv:
        return finish()
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("(browser part skipped: playwright not installed)")
        return finish()
    import test_motion_harness as T
    root = tempfile.mkdtemp(prefix="motion-strip-")
    try:
        os.makedirs(os.path.join(root, "motion"))
        shutil.copy(T.choreograph.RUNTIME_SRC, os.path.join(root, "motion", "motion.js"))
        body = ('<div class="b" id="a" style="top:80px">A small line</div>'
                '<div id="big" style="position:absolute;left:100px;top:260px;width:1700px;height:700px;background:#123"></div>')
        T.write_slide(root, "01-peak.html", body, [T.fade("#a", 0.1, dur=0.3), T.fade("#big", 1.4, dur=0.4)])
        path = os.path.join(root, "01-peak.html")
        peak_shots, info, _ = ms.capture(path, 6, around="peak")
        even, _, _ = ms.capture(path, 6)
        ts = [t for t, _ in peak_shots]
        check("browser: --around peak finds the peak inside the big block's fade and keeps every frame within 0.3 s of it",
              info.get("peak_t") is not None and 1.4 <= info["peak_t"] <= 1.8 and all(abs(t - info["peak_t"]) <= 0.3 for t in ts), (info.get("peak_t"), ts))
        check("browser: the even strip spreads from 0 to the end (the flag changes the sampling)",
              even[0][0] == 0 and even[-1][0] > 1.8 and [t for t, _ in even] != ts, [t for t, _ in even])
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return finish()


def finish():
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
