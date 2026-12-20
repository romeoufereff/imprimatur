#!/usr/bin/env python3
"""The motion runtime builds its timelines from the spec and nothing else (2026-12, H7).

    python3 scripts/check_motion_clock.py [file.js ...]     # default: motion/motion.js and motion/viewer.js

Every frame of a slide is a function of the timeline's time: a seek, a reverse, a cold load at ?t=,
a filmstrip and the video export must all show the same picture. A timeline built from
`Math.random()`, `Date.now()`, `performance.now()` or `new Date()` breaks that in a way no test of
one run can see. This lint fails on any of them in the runtime, except in the functions named
below, which use the wall clock for something that is not a frame:

  motion.js  stylesReady   the readiness poll: waits (≤ 2.5 s) for the slide's stylesheet before building
  viewer.js  go            the key press: `play` is posted that many ms after the press, whatever the
                           cut took to load (the timeline itself is seeked, never timed)

A use is placed in the innermost named function around it (the runtime is formatted one function
per indented block). Exit 0 when clean, 1 with one line per use otherwise.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = [os.path.join(HERE, "motion", "motion.js"), os.path.join(HERE, "motion", "viewer.js")]
BANNED = re.compile(r"\bMath\.random\s*\(|\bDate\.now\s*\(|\bperformance\.now\s*\(|\bnew\s+Date\s*\(")
ALLOWED = {("motion.js", "stylesReady"): "readiness poll", ("viewer.js", "go"): "key-press timing"}
FUNC = re.compile(r"^(\s*)function\s+([\w$]+)\s*\(")


def enclosing(lines, i):
    """The innermost named function whose block holds line i (by indentation), or None."""
    ind = len(lines[i]) - len(lines[i].lstrip())
    for j in range(i, -1, -1):
        m = FUNC.match(lines[j])
        if not m or (j < i and len(m.group(1)) >= ind):
            continue
        close = re.compile(r"^" + re.escape(m.group(1)) + r"\}")
        end = next((k for k in range(j + 1, len(lines)) if close.match(lines[k])), None)
        if j == i or end is None or end >= i:
            return m.group(2)
    return None


def scan(path):
    name = os.path.basename(path)
    lines = open(path, encoding="utf-8").read().split("\n")
    out = []
    for i, ln in enumerate(lines):
        code = re.sub(r"//.*$", "", ln)            # (a mention in a comment is not a use)
        for m in BANNED.finditer(code):
            fn = enclosing(lines, i)
            ok = (name, fn) in ALLOWED
            out.append({"file": name, "line": i + 1, "call": m.group(0).rstrip("( "), "function": fn, "allowed": ok})
    return out


def main(argv=None):
    paths = (argv if argv is not None else sys.argv[1:]) or DEFAULT
    bad = 0
    for p in paths:
        for u in scan(p):
            if u["allowed"]:
                print(f"ok    {u['file']}:{u['line']} {u['call']} in {u['function']}() — {ALLOWED[(u['file'], u['function'])]}")
            else:
                bad += 1
                print(f"FAIL  {u['file']}:{u['line']} {u['call']} in {u['function'] or 'top level'}() — a timeline is built from the "
                      "spec alone: no random, no wall clock (a seek, a reverse and a cold load must show the same frame)")
    print(f"{len(paths)} file(s), {bad} use(s) of a clock or random outside the allowed functions")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
