#!/usr/bin/env python3
"""Every scene example in the motion director's role and in motion.md plans cleanly (2026-12-19).

    python3 scripts/test_scene_examples.py [--no-browser]

A blind director copied the role's example scene and choreograph.py answered "1 selector(s)
resolve to nothing: center": a beat's `from` (a stagger's origin) was read as a selector. This
test extracts each JSON example from roles/motion-director.md and
skills/imprimatur/references/motion.md — the ```json scene files and the inline `{"effect": …}`
beats — and holds them to the rules a director's scene is held to:

  plan     scene_selectors() names no motion keyword (`center`, `left`, `top`, an effect name …)
           as a selector; enough examples were read (a doc edit that breaks the extraction fails)
  browser  against one fixture slide that has every element the examples name, each selector
           (placeholders such as `…` or `<the line>` aside) resolves, and apply_scene() plans the
           scene with no SceneError and no refused beat.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import choreograph  # noqa: E402

DOCS = [os.path.join(PLUGIN, "roles", "motion-director.md"),
        os.path.join(PLUGIN, "skills", "imprimatur", "references", "motion.md")]
MIN_EXAMPLES = 10        # the docs held 11 parseable examples when this test was written

# words that are values of a scene's keys, never elements
KEYWORDS = (set(choreograph.STAGGER_ORIGINS) | set(choreograph.CUT_DIRS)
            | {"top", "bottom", "middle", "x", "y", "cut", "layout", "hero", "none", "auto", "fade", "director", "streak"})
try:
    KEYWORDS |= set(json.load(open(os.path.join(HERE, "motion", "gestures.json"), encoding="utf-8")).get("gestures") or {})
except (OSError, ValueError):
    pass


def placeholder(sel):
    s = sel.strip()
    return not s or s in ("…", "...") or (s.startswith("<") and s.endswith(">"))


def _lenient(text):
    """A doc example → JSON: `…` / `...` standing for a value become null; a trailing `, …` goes."""
    t = re.sub(r",\s*(…|\.\.\.)\s*(?=[\]}])", "", text)
    t = re.sub(r"(?<=[:\[,])\s*(…|\.\.\.)(?=\s*[,\]}])", " null", t)
    for cand in (t, "{" + t + "}"):
        try:
            return json.loads(cand)
        except ValueError:
            continue
    return None


def examples():
    """[(where, scene)]: every scene the docs show, as a scene dict ({"beats": …, "idle": …})."""
    out = []
    for path in DOCS:
        s = open(path, encoding="utf-8").read()
        rel = os.path.relpath(path, PLUGIN)
        line = lambda m: s[:m.start()].count("\n") + 1
        for m in re.finditer(r"```json\n(.*?)```", s, re.S):
            obj = _lenient(m.group(1))
            scenes = []
            if isinstance(obj, dict):
                slides = obj.get("slides") if isinstance(obj.get("slides"), dict) else obj
                scenes = [v for v in slides.values() if isinstance(v, dict) and (v.get("beats") or v.get("idle"))]
            out += [(f"{rel}:{line(m)}", sc) for sc in scenes]
        for m in re.finditer(r"`(\{\"effect\"[^`]*\})`", s):
            obj = _lenient(m.group(1))
            if isinstance(obj, dict) and obj.get("effect"):
                out.append((f"{rel}:{line(m)}", {"keep": [], "beats": [dict(obj, id=obj.get("id") or "b1")]}))
        for m in re.finditer(r"`(\"idle\":\s*\[[^`]*\])`", s):
            obj = _lenient(m.group(1))
            if isinstance(obj, dict) and isinstance(obj.get("idle"), list):
                out.append((f"{rel}:{line(m)}", {"keep": [], "beats": [], "idle": obj["idle"]}))
    return out


# One slide with every element the examples name (the role's island diagram, the robot, the lamp's
# beam, the explain lines, the morph pair).
FIXTURE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>body{margin:0}
#slide{position:relative;width:1920px;height:1080px;font:32px sans-serif;overflow:hidden}</style></head><body>
<div id="slide"><h1>Context is rebuilt island by island</h1>
<svg role="img" width="1200" height="700" viewBox="0 0 1200 700">
  <circle cx="100" cy="100" r="30" fill="url(#g)"/><circle cx="300" cy="100" r="30" fill="url(#g)"/>
  <circle cx="500" cy="100" r="30" fill="url(#g)"/><circle cx="700" cy="100" r="30" fill="url(#g)"/>
  <circle cx="900" cy="100" r="30" fill="url(#g)"/><circle cx="1100" cy="100" r="30" fill="url(#g)"/>
  <circle cx="1100" cy="400" r="30" fill="url(#g)"/><circle cx="250" cy="500" r="20" fill="#333"/>
  <g transform="translate(250 560)"><rect width="10" height="10"/></g>
  <line x1="306" y1="500" x2="600" y2="500" stroke="#333"/>
  <g stroke-dasharray="4 4"><path d="M0 0 L10 10" stroke="#999"/></g>
  <text x="10" y="20">a</text><text x="10" y="40">b</text><text x="10" y="60">c</text><text x="10" y="80">d</text>
  <text x="10" y="100">e</text><text x="10" y="120">f</text><text x="10" y="140">g</text><text x="10" y="160">the point</text>
  <path data-beam="a" d="M1400 400 L1500 300 L1500 500 Z" fill="#fc0"/>
</svg>
<ul><li>slow</li><li>costly</li></ul>
<div id="robot" style="width:80px;height:80px;background:#08f"></div>
<div id="floor"><div class="robot" style="width:40px;height:40px;background:#08f"></div></div>
<div id="t1"><span class="x">x</span> = 2</div><div id="t2"><span class="x">x</span><span class="rest"> + 1 = 3</span></div>
<div id="chip" style="visibility:hidden;width:40px;height:20px;background:#0a0"></div>
<div id="card" style="width:400px;height:200px;background:#0a0"></div>
<svg id="eqA" style="visibility:hidden" width="200" height="50"><rect data-k="a" width="20" height="20"/></svg>
<svg id="eqB" width="200" height="50"><rect data-k="a" x="40" width="20" height="20"/></svg>
</div></body></html>"""


def plan_checks(check, exs):
    check(f"the docs hold at least {MIN_EXAMPLES} parseable scene examples (found {len(exs)})",
          len(exs) >= MIN_EXAMPLES, [w for w, _ in exs])
    bad = [(w, s) for w, sc in exs for s in choreograph.scene_selectors(sc) if s.strip().lower() in KEYWORDS]
    check("no example names a motion keyword as a selector (a value read as an element)", not bad, bad)
    # the rule itself: a stagger's origin is no selector; a morph-box's `from` is one; a keyword elsewhere is caught
    sels = choreograph.scene_selectors({"beats": [{"effect": "spring", "sel": "#a", "stagger": 0.06, "from": "center"},
                                                  {"effect": "morph-box", "from": "#chip", "to": "#card"}]})
    seeded = choreograph.scene_selectors({"beats": [{"effect": "travel", "token": "#a", "start": "left", "waypoints": ["#b"]}]})
    check("scene_selectors: a stagger's `from: center` is not a selector, a morph-box's `from` is, and a keyword in `start` is caught",
          "center" not in sels and "#chip" in sels and "#card" in sels and any(s in KEYWORDS for s in seeded), (sels, seeded))


def browser_checks(check, exs):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("(scene examples: playwright not installed — browser part skipped)")
        return
    import tempfile
    sys.path.insert(0, HERE)
    from test_motion_story import _classified, _pack, _region   # noqa: E402
    regions = [_region("title", 1, 80, 60, 1600, 80, "Context is rebuilt island by island", 64)]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        path = os.path.join(tmp, "fixture.html")
        open(path, "w", encoding="utf-8").write(FIXTURE)
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto("file://" + path)
        unresolved, refused = [], []
        for where, sc in exs:
            sels = choreograph.scene_selectors(sc)
            resolved = pg.evaluate(choreograph.RESOLVE_JS, sels)
            unresolved += [(where, s) for s, v in resolved.items() if not v and not placeholder(s)]
            spec = choreograph.build_spec(_classified(regions), _pack(), "02-s.html", "t", "h", slide_n=2)
            ms = choreograph.morph_sources(sc)
            before = set(pg.evaluate(choreograph.HIDDEN_AT_REST_JS, ms)) if ms else set()
            try:
                spec = choreograph.apply_scene(spec, sc, resolved, 0.45, texty=set(), before=before)
                refused += [(where, r) for r in spec.pop("_beat_refused", None) or []]
            except choreograph.SceneError as e:
                refused.append((where, str(e)))
        br.close()
    check("against the fixture slide every example selector resolves (placeholders aside)", not unresolved, unresolved)
    check("apply_scene plans every example with no SceneError and no refused beat", not refused, refused)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    results = []

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-900:]}" if detail and not ok else ""))

    exs = examples()
    plan_checks(check, exs)
    if not a.no_browser:
        browser_checks(check, exs)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
