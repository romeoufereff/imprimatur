#!/usr/bin/env python3
"""Timing the motion engine owes the story (improvements wave 2a, 2026-12-18).

    python3 scripts/test_motion_timing.py [--no-browser] [--keep DIR] [--only part,part]

Plain-HTML decks built by assemble_deck.py + choreograph.py (test_motion_story.build), measured in
Chromium. Every part fails on the engine before its item landed.

  H1 anchors      director.json `after` / `with` / `gap` / `offset`, named `cues` ("at": "@point"),
                  `group` with manim's lag maths and `fit`: resolved by choreograph.py to absolute `at`
                  (the runtime reads only `at`); a cycle, an unknown id or cue, `at` beside `after` on
                  one beat are refused naming the scene and the beat; choreograph exits 1 on them.
  H2 trace-x      `trace` `by: "x"`: the head advances in x with time, events fire as it crosses them,
                  the end state is the static SVG, the harness counts the events as covered.
  H3 count        a count lands in 15–23 shrinking, uneven steps over 0.5–0.9 s, time-pure; tabular
                  figures while it counts where the face has them (MuseoSans), none where not (Georgia).
  H4 distance     travel hops take ×1.0 / 1.3 / 1.6 at 100 / 200 / 400 px (legS), in the plan and in the
                  runtime; a carried move (moveS) is capped to be at rest 0.75 s after the key press.
  H5 flex         fitting a budget takes holds, then gaps, before durations; a scene's dwells before its
                  scaled hops.
  H7 clock-lint   check_motion_clock.py passes the runtime and fails a seeded random / clock / Date.
     determinism  every sample seeked forward equals reverse and cold (hash, else PSNR > 45 dB); a
                  seeded random runtime is caught.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import choreograph  # noqa: E402
import test_motion_story as story  # noqa: E402


def _spec():
    """A minimal auto spec: the kept title tier a scene starts after."""
    return {"beats": [{"id": "b1", "role": "title", "sel": "#t", "effect": "fade", "at": 0.0, "dur": 0.5}], "budget_ms": 1600}


def _scene(beats, **kw):
    return dict({"name": "story", "keep": ["title"], "beats": beats}, **kw)


def _apply(scene):
    return choreograph.apply_scene(_spec(), scene, {}, 0.45)


def _at(spec, bid):
    return next(b for b in spec["beats"] if b.get("id") == bid)["at"]


def _err(scene):
    try:
        _apply(scene)
    except getattr(choreograph, "SceneError", ()) as e:
        return str(e)
    except Exception as e:      # (before H1: anything else is no answer)
        return f"<{type(e).__name__}: {e}>"
    return None


# ── H1 · relative anchors, cues, groups ──────────────────────────────────────────────────────────
def anchor_plan_checks(check):
    t0 = round(0.5 * 0.6, 3)                    # the scene starts at 60 % of the kept title's end
    try:
        sp = _apply(_scene([
            {"id": "a", "effect": "fade", "sel": "#a", "at": 0, "dur": 0.5},
            {"id": "b", "effect": "draw", "sel": "#b", "after": "a", "gap": 0.1, "dur": 0.4},
            {"id": "c", "effect": "fade", "sel": "#c", "with": "b", "offset": 0.2, "dur": 0.3},
            {"id": "d", "effect": "fade", "sel": "#d", "at": "@point", "dur": 0.3},
        ], cues={"point": {"after": "b", "hold": 0.6}}))
        got = {k: _at(sp, k) for k in "abcd"}
        clean = all(not ({"after", "with", "gap", "offset"} & set(b)) for b in sp["beats"])
    except Exception as e:
        got, clean = repr(e), False
    want = {"a": t0, "b": round(t0 + 0.6, 3), "c": round(t0 + 0.8, 3), "d": round(t0 + 0.6 + 0.4 + 0.6, 3)}
    check("H1 after / with / @cue resolve to absolute at (after = end + gap, with = start + offset, cue = anchor + hold)",
          got == want and clean, {"got": got, "want": want, "anchor keys left": not clean})

    # a group: member i at Σ span[<i] · lag; `fit` rescales the members' dur and offsets
    try:
        sp = _apply(_scene([
            {"id": "x", "effect": "fade", "sel": "#x", "dur": 0.4},
            {"id": "y", "effect": "fade", "sel": "#y", "dur": 0.4},
            {"id": "z", "effect": "fade", "sel": "#z", "dur": 0.4},
            {"id": "row", "group": {"beats": ["x", "y", "z"], "lag": 0.25}, "at": 0.5},
        ]))
        lag = [round(_at(sp, k) - t0, 3) for k in "xyz"]
        sp = _apply(_scene([
            {"id": "x", "effect": "fade", "sel": "#x", "dur": 0.4},
            {"id": "y", "effect": "fade", "sel": "#y", "dur": 0.4},
            {"id": "z", "effect": "fade", "sel": "#z", "dur": 0.4},
            {"id": "row", "group": {"beats": ["x", "y", "z"], "lag": 0.25, "fit": 1.2}},
            {"id": "after-row", "effect": "fade", "sel": "#w", "after": "row", "dur": 0.3},
        ]))
        fit = [round(_at(sp, k) - t0, 3) for k in "xyz"]
        durs = [next(b for b in sp["beats"] if b["id"] == k)["dur"] for k in "xyz"]
        tail = round(_at(sp, "after-row") - t0, 3)
        ids = [b["id"] for b in sp["beats"]]
    except Exception as e:
        lag = fit = durs = tail = ids = repr(e)
    check("H1 group lag: member i sets off Σ dur[<i] · lag after the group (0.5, 0.6, 0.7)", lag == [0.5, 0.6, 0.7], lag)
    check("H1 group fit 1.2: durations ×2 (0.8), offsets ×2 (0, 0.2, 0.4); `after` a group = its last landing; the group is no beat",
          fit == [0.0, 0.2, 0.4] and durs == [0.8, 0.8, 0.8] and tail == 1.2 and isinstance(ids, list) and "row" not in ids,
          {"offsets": fit, "durs": durs, "after-row": tail, "ids": ids})

    # an explain recipe (H10) timed by an anchor: its first stage takes the anchor, the next follow it by the recipe's gap
    if "explain" in getattr(choreograph, "SCENE_RECIPES", ()):
        try:
            sp = _apply(_scene([{"id": "a", "effect": "fade", "sel": "#a", "at": 0, "dur": 0.5},
                                {"id": "ex", "effect": "explain", "after": "a", "steps": [{"write": "#w"}, {"circumscribe": "#c"}]}]))
            ex = [round(_at(sp, k) - t0, 3) for k in ("ex-1", "ex-2")]
        except Exception as e:
            ex = repr(e)
        want_ex = [0.5, round(0.5 + choreograph.EXPLAIN_DUR["write"] + choreograph.EXPLAIN_GAP_S, 3)]
        check("H1 + H10: an explain recipe `after` a beat starts when it lands; its stages follow by the recipe's gap", ex == want_ex, {"got": ex, "want": want_ex})

    # refusals: the scene and the beat named
    cases = {
        "cycle": (_scene([{"id": "p", "effect": "fade", "sel": "#p", "after": "q"}, {"id": "q", "effect": "fade", "sel": "#q", "after": "p"}]), ("cycle", "'p'", "'q'")),
        "unknown id": (_scene([{"id": "p", "effect": "fade", "sel": "#p", "after": "ghost"}]), ("'ghost'", "'p'")),
        "unknown cue": (_scene([{"id": "p", "effect": "fade", "sel": "#p", "at": "@nowhere"}]), ("@nowhere", "'p'")),
        "at + after": (_scene([{"id": "p", "effect": "fade", "sel": "#p"}, {"id": "r", "effect": "fade", "sel": "#r", "at": 1, "after": "p"}]), ("`at`", "`after`", "'r'")),
        "member timed": (_scene([{"id": "p", "effect": "fade", "sel": "#p", "at": 0.2}, {"id": "g", "group": {"beats": ["p"]}}]), ("'p'", "'g'")),
    }
    for name, (sc, must) in cases.items():
        e = _err(sc)
        check(f"H1 refused: {name} — the message names the scene and the beat", bool(e) and not e.startswith("<") and "'story'" in e and all(m in e for m in must), e)


H1_SLIDES = {
    "01-intro.html": story._h1("Why a second boat") + story._p("The waiting is the cost."),
    "02-route.html": story._h1("The route the boat runs") + story._p("Out to the reef", 320) + story._p("Down to the wreck", 420) + story._p("Back by dusk", 520),
}
H1_SCENE = {"v": 1, "slides": {"02-route.html": {"name": "route", "keep": ["title"],
    "cues": {"home": {"after": "out", "hold": 0.5}},
    "beats": [{"id": "out", "effect": "fade", "sel": "#slide > p:nth-of-type(1)", "dur": 0.4},
              {"id": "down", "effect": "fade", "sel": "#slide > p:nth-of-type(2)", "after": "out", "gap": 0.1, "dur": 0.4},
              {"id": "back", "effect": "fade", "sel": "#slide > p:nth-of-type(3)", "at": "@home", "dur": 0.4}]}}}


def anchor_deck_checks(check, root, pw):
    deck = os.path.join(root, "h1")
    c = story.build(deck, H1_SLIDES, H1_SCENE)
    sp = story.spec_of(deck, "02-route.html") if c.returncode == 0 else {}
    by = {b.get("id"): b for b in sp.get("beats") or []}
    ok = c.returncode == 0 and all(isinstance(by.get(k, {}).get("at"), (int, float)) for k in ("out", "down", "back"))
    ok = ok and abs(by["down"]["at"] - (by["out"]["at"] + 0.5)) < 1e-6 and abs(by["back"]["at"] - (by["out"]["at"] + 0.9)) < 1e-6
    check("H1 deck: choreograph writes absolute `at` for anchored beats (down = out + 0.4 + 0.1, back = @home = out + 0.4 + 0.5)",
          ok, (c.stdout + c.stderr)[-500:] if c.returncode else {k: by.get(k, {}).get("at") for k in ("out", "down", "back")})
    # the runtime plays them where the plan put them: `down` has not started at out + 0.45, and has by out + 0.6
    br, pg = story.launch(pw)
    try:
        url = "file://" + os.path.join(deck, "02-route.html")
        op = []
        for t in (by["out"]["at"] + 0.45, by["out"]["at"] + 0.95):
            pg.goto(f"{url}?t={t:.3f}")
            pg.wait_for_function("() => window.__imprimaturMotion && window.__imprimaturMotion.built", timeout=15000)
            op.append(pg.evaluate("() => +getComputedStyle(document.querySelector('#slide > p:nth-of-type(2)')).opacity"))
    finally:
        br.close()
    check("H1 deck: the runtime reads the resolved times (the second line is hidden 0.05 s before its anchor, on its way 0.45 s after)",
          op[0] < 0.01 and op[1] > 0.3, op)
    bad = json.loads(json.dumps(H1_SCENE))
    bad["slides"]["02-route.html"]["beats"][0]["after"] = "back"          # out after back after @home after out: a cycle
    deck2 = os.path.join(root, "h1-bad")
    c2 = story.build(deck2, H1_SLIDES, bad)
    msg = c2.stdout + c2.stderr
    check("H1 deck: a cycle fails the run (exit 1), naming the slide, the scene and a beat",
          c2.returncode == 1 and "02-route.html" in msg and "'route'" in msg and "cycle" in msg, msg[-600:])


# ── H2 · a trend line drawn along time ───────────────────────────────────────────────────────────
# flat for 800 units, a surge of 100 units across (400 up), flat again: by length the pen is past the
# surge at half time; along x it is at its foot (x = 800)
TREND = ('<svg style="position:absolute;left:160px;top:300px" width="1600" height="600" viewBox="0 0 1600 600">'
         '<polyline id="trend" points="0,500 800,490 900,90 1600,80" fill="none" stroke="#333" stroke-width="6"/>'
         '<text id="ev-surge" x="830" y="60" font-size="32">Launch</text>'
         '<text id="ev-late" x="1400" y="60" font-size="32">Plateau</text></svg>')
H2_SLIDES = {"01-trend.html": story._h1("Sales surged at launch") + TREND, "02-next.html": story._h1("What we do next") + story._p("Keep the plateau high.")}
H2_SCENE = {"v": 1, "slides": {"01-trend.html": {"name": "surge", "keep": ["title"], "beats": [
    {"id": "line", "effect": "trace", "sel": "#trend", "by": "x", "ease": "none", "dur": 1.6, "at": 0,
     "events": [{"sel": "#ev-surge", "x": 1010}, {"sel": "#ev-late"}]}]}}}
HEAD_JS = """() => { const el = document.getElementById('trend'), c = el.getAttribute('clip-path');
  const m = c && /url\\(#([^)]+)\\)/.exec(c), cp = m && document.getElementById(m[1]), r = cp && cp.querySelector('rect');
  return r ? +r.getAttribute('x') + +r.getAttribute('width') : null; }"""
SVG_JS = "() => document.querySelector('#slide svg').outerHTML"
OPAC_JS = "(id) => +getComputedStyle(document.getElementById(id)).opacity"


def _frozen(pg, url):
    pg.goto(url + "?t=0")
    pg.wait_for_function("() => window.__imprimaturMotion && window.__imprimaturMotion.built", timeout=15000)


def trace_x_checks(check, root, pw):
    deck = os.path.join(root, "h2")
    c = story.build(deck, H2_SLIDES, H2_SCENE)
    sp = story.spec_of(deck, "01-trend.html")
    line = next((b for b in sp.get("beats") or [] if b.get("id") == "line"), None)
    check("H2 plan: the trace keeps `by` and its events (selectors resolved), the beat spans dur + 0.3 for the last event",
          c.returncode == 0 and line and line.get("by") == "x" and len(line.get("events") or []) == 2 and sp["total_ms"] >= int((line["at"] + 1.6 + 0.3) * 1000) - 1,
          (c.stdout + c.stderr)[-400:] if c.returncode else line)
    if not line:
        return
    at, dur = line["at"], 1.6
    url = "file://" + os.path.join(deck, "01-trend.html")
    br, pg = story.launch(pw)
    try:
        pg.goto(url + "?static=1")
        static_svg = pg.evaluate(SVG_JS)
        _frozen(pg, url)
        heads = {}
        for u in (0.25, 0.5, 0.75):
            pg.evaluate(f"() => window.__imprimaturMotion.seek({at + dur * u})")
            heads[u] = pg.evaluate(HEAD_JS)
        # the event at slide x 1010 (svg x 850): the head crosses it at u = 850 / 1600
        hit = at + dur * 850 / 1600
        ops = []
        for t in (hit - 0.05, hit + 0.25):
            pg.evaluate(f"() => window.__imprimaturMotion.seek({t})")
            ops.append(round(pg.evaluate(OPAC_JS, "ev-surge"), 3))
        # the event with no x: its own centre (svg x ≈ 1400 + half its width)
        late = []
        for t in (at + dur * 1390 / 1600 - 0.05, at + dur + 0.3):
            pg.evaluate(f"() => window.__imprimaturMotion.seek({t})")
            late.append(round(pg.evaluate(OPAC_JS, "ev-late"), 3))
        pg.evaluate("() => window.__imprimaturMotion.seek(99)")
        seek_svg = pg.evaluate(SVG_JS)
        pg.evaluate("() => window.__imprimaturMotion.toEnd()")
        end_svg = pg.evaluate(SVG_JS)
        nodes = pg.evaluate("() => document.querySelectorAll('[id^=imprimatur-trace-]').length")
    finally:
        br.close()
    ok = all(heads[u] is not None and abs(heads[u] - 1600 * u) < 2.5 for u in heads)
    check("H2 the head advances in x with time (ease none: x = 400, 800, 1200 at a quarter, a half, three quarters) — "
          "the surge (412 units of path for 100 of x) is drawn in 1/16 of the time", ok, heads)
    check("H2 events fire as the head crosses their x: hidden 0.05 s before, on its way 0.25 s after (given x and the element's own centre)",
          ops[0] < 0.01 and ops[1] > 0.5 and late[0] < 0.01 and late[1] > 0.99, {"given x": ops, "own centre": late})
    clip_left = "clip-path" in seek_svg.split("<text")[0]
    check("H2 end state: at the end of the line the clip is off (seek), and after the build the SVG is the static one byte for byte (no clip node)",
          end_svg == static_svg and nodes == 0 and not clip_left, {"nodes": nodes, "clip at the end": clip_left, "static": static_svg[-300:], "end": end_svg[-300:]})
    data, p = story.harness_json([deck, "01-trend.html", "--out", os.path.join(root, "h2-sheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("H2 harness: the events are covered (fired by the head), no finding on the slide", r and not r.get("findings"), (p.stdout + p.stderr)[-600:])


# ── H3 · counters that land ──────────────────────────────────────────────────────────────────────
# MuseoSans (the house pack's face) draws proportional figures and has `tnum`; Georgia has no `tnum`
MUSEO = os.path.join(os.path.dirname(HERE), "design-system", "fonts", "MuseoSans-700-latin.woff2")
HAS_MUSEO = os.path.isfile(MUSEO)       # a published copy ships no font files: the count is checked, its tabular figures are not
KPI = ((f'<style>@font-face{{font-family:MuseoT;src:url("file://{MUSEO}");font-weight:700}}</style>' if HAS_MUSEO else "") +
       '<div id="kpi" style="position:absolute;left:200px;top:340px;margin:0;font-family:MuseoT;font-size:160px;font-weight:700">1,284</div>'
       '<div id="kpi2" style="position:absolute;left:1100px;top:340px;margin:0;font-family:Georgia;font-size:160px">4,310</div>')
H3_SLIDES = {"01-kpi.html": story._h1("Dives booked this season") + KPI, "02-next.html": story._h1("What the number buys") + story._p("A second boat.")}
H3_SCENE = {"v": 1, "slides": {"01-kpi.html": {"name": "count", "keep": ["title"], "beats": [
    {"id": "n", "effect": "count-up", "sel": "#kpi", "dur": 0.8, "at": 0},
    {"id": "n2", "effect": "count-up", "sel": "#kpi2", "dur": 0.8, "at": 0}]}}}
COUNT_JS = """([t0, t1, dt]) => { const m = window.__imprimaturMotion, el = document.getElementById('kpi'), el2 = document.getElementById('kpi2'), out = [];
  for (let t = t0; t <= t1 + 1e-9; t += dt) { m.seek(t); out.push([Math.round(t * 1000) / 1000, el.textContent, getComputedStyle(el).fontVariantNumeric,
    getComputedStyle(el2).fontVariantNumeric, el2.textContent]); }
  return out; }"""


def count_checks(check, root, pw):
    deck = os.path.join(root, "h3")
    c = story.build(deck, H3_SLIDES, H3_SCENE)
    b = next((x for x in story.spec_of(deck, "01-kpi.html").get("beats") or [] if x.get("id") == "n"), None)
    if c.returncode or not b:
        check("H3 deck builds", False, (c.stdout + c.stderr)[-500:])
        return
    at = b["at"]
    url = "file://" + os.path.join(deck, "01-kpi.html")
    br, pg = story.launch(pw)
    try:
        pg.goto(url + "?static=1")
        static_style = pg.evaluate("() => document.getElementById('kpi').getAttribute('style')")
        _frozen(pg, url)
        fwd = pg.evaluate(COUNT_JS, [at, at + 1.0, 0.005])
        back = pg.evaluate("""([ts]) => { const m = window.__imprimaturMotion, el = document.getElementById('kpi');
            return ts.slice().reverse().map(t => { m.seek(t); return el.textContent; }).reverse(); }""", [[r[0] for r in fwd]])
        pg.evaluate("() => window.__imprimaturMotion.toEnd()")
        end_style = pg.evaluate("() => document.getElementById('kpi').getAttribute('style')")
        end_text = pg.evaluate("() => document.getElementById('kpi').textContent")
    finally:
        br.close()
    seq = []
    for t, s, *_ in fwd:
        if not seq or seq[-1][1] != s:
            seq.append((t, s))
    vals = [(t, float(s.replace(",", ""))) for t, s in seq if s.replace(",", "").replace(".", "").isdigit()]
    landed = next((t for t, s in seq if s == "1,284"), None)
    steps = [b_ - a_ for (_, a_), (_, b_) in zip(vals, vals[1:])]
    check("H3 the count steps 15–23 times, uneven, and lands within 0.5–0.9 s of its start (not a value per frame)",
          15 <= len(seq) - 1 <= 23 and landed is not None and 0.5 - 0.006 <= landed - at <= 0.9 + 0.006,
          {"values shown": len(seq), "landed after": landed and round(landed - at, 3), "first": seq[:4]})
    check("H3 the steps shrink: the first jump is the largest, the last three move under 2 % of the value together",
          len(steps) > 4 and steps[0] == max(steps) and sum(steps[-3:]) < 0.02 * 1284 and all(s_ >= 0 for s_ in steps),
          {"first": steps[:3], "last three": steps[-3:]})
    gaps = sorted({round(b_[0] - a_[0], 3) for a_, b_ in zip(seq, seq[1:])})
    check("H3 the steps are uneven in time (more than two distinct gaps between them)", len(gaps) > 2, gaps)
    check("H3 time-pure: seeking the same times backwards shows the same digits", back == [r[1] for r in fwd],
          [(r[0], r[1], q) for r, q in zip(fwd, back) if r[1] != q][:5])
    counting = [r[2] for r in fwd if at + 0.02 < r[0] < landed - 0.02] if landed else []
    if HAS_MUSEO:
        check("H3 tabular figures while it counts (a face with `tnum`)", counting and all("tabular-nums" in v for v in counting),
              {"while counting": sorted(set(counting))})
    else:
        print("SKIP  H3 tabular figures while it counts: this copy ships no face with `tnum`")
    check("H3 the static style once it lands", end_style == static_style and end_text == "1,284",
          {"static": static_style, "end": end_style, "text": end_text})
    plain = [r[3] for r in fwd if at + 0.02 < r[0] < landed - 0.02] if landed else []
    moved = len({r[4] for r in fwd})
    check("H3 a face without tabular figures (Georgia) counts in its own figures: no font-variant-numeric set",
          plain and set(plain) == {"normal"} and moved >= 15, {"while counting": sorted(set(plain)), "values": moved})


# ── H4 · travel and carry take the time their distance asks ───────────────────────────────────────
GEO = {"#tok": [210, 610], "#a": [310, 610], "#b": [710, 610]}      # 100 px out, 400 px on, 500 px home


def _travel_scene(dwell):
    return _scene([{"id": "t", "effect": "travel", "token": "#tok", "waypoints": ["#a", "#b"], "dwell": dwell, "at": 0},
                   {"id": "after", "effect": "fade", "sel": "#z", "after": "t", "dur": 0.3}])


def distance_plan_checks(check):
    ds = getattr(choreograph, "distance_scale", None)
    got = [round(ds(p), 3) for p in (50, 100, 150, 200, 300, 400, 900)] if ds else None
    check("H4 duration scale: ×1.0 at ≤ 100 px, ×1.3 at 200, ×1.6 at ≥ 400, linear between",
          got == [1.0, 1.0, 1.15, 1.3, 1.45, 1.6, 1.6], got)
    cm = getattr(choreograph, "carry_move_s", None)
    check("H4 a carried element's move is capped to settle by 0.75 s after the key press: 0.55 s at 100 px and at 500 px (3-4-5), never more than CARRY_MOVE_MAX_S",
          cm and cm(60, 80) == 0.55 and cm(300, 400) == 0.55 and cm(700, 0) == choreograph.CARRY_MOVE_MAX_S == 0.55
          and choreograph.CARRY_CUT_S + choreograph.CARRY_MOVE_MAX_S <= choreograph.CARRY_SETTLE_S + 1e-9,
          cm and (cm(60, 80), cm(300, 400), cm(700, 0)))

    def run(dwell, budget_ms):
        sp = choreograph.apply_scene(dict(_spec(), budget_ms=budget_ms), _travel_scene(dwell), {}, 0.45, geo=GEO)
        t = next(b for b in sp["beats"] if b["id"] == "t")
        return t, sp, round(_at(sp, "after") - t["at"], 3)
    try:
        t, sp, after = run(0.3, 6000)
        check("H4 hops scale with their length (100, 400, 500 px home → 0.55, 0.88, 0.88 s); the beat after it moves with it",
              t.get("legS") == [0.55, 0.88, 0.88] and t.get("dwell") == 0.3 and abs(after - (2.31 + 0.6)) < 1e-3 and "_hops" not in t,
              {"legS": t.get("legS"), "dwell": t.get("dwell"), "after starts": after})
        t, sp, after = run(0.6, 1000)          # the scene took 0.3 + 1.65 + 1.2 + 0.3 before: the scaling must come out of the dwells
        check("H5 scene: over its time, the dwells (holds) give the 0.66 s back first — the moves keep their scaling",
              t.get("legS") == [0.55, 0.88, 0.88] and abs(t.get("dwell", 0) - 0.27) < 0.006 and abs(after - (2.31 + 2 * t["dwell"])) < 0.006,
              {"legS": t.get("legS"), "dwell": t.get("dwell")})
        t, sp, after = run(0.3, 1000)          # dwells at their floor (0.12) still leave it over: the hops give back the rest
        legs = sum(t.get("legS") or [])
        check("H5 scene: dwells at their floor, then the hops lose only what still does not fit (between ×1 and the scaled time)",
              t.get("dwell") == 0.12 and 1.65 < legs < 2.31 and abs(legs + 0.24 - (1.65 + 0.6)) < 0.01,
              {"legS": t.get("legS"), "dwell": t.get("dwell")})
    except Exception as e:
        check("H4 scene travel plan", False, repr(e))
    # a straight token travel from `start` with no stops: one run start -> rest at its speed (1400 px at 700 px/s
    # plus a 0.3 s ramp = 2.3 s); it was counted as one fixed hop and a dwell (1.4 s), so the beat after overlapped it
    try:
        sc = _scene([{"id": "t", "effect": "travel", "token": "#tok", "start": "#far", "straight": True, "speed": 700, "at": 0},
                     {"id": "after", "effect": "fade", "sel": "#z", "after": "t", "dur": 0.3}])
        sp = choreograph.apply_scene(dict(_spec(), budget_ms=6000), sc, {}, 0.45, geo={"#tok": [210, 610], "#far": [1610, 610]})
        t = next(b for b in sp["beats"] if b["id"] == "t")
        check("straight token travel from `start`, no stops: its span is the run at its speed (2.3 s for 1400 px at 700 px/s); the beat after waits for it",
              abs(_at(sp, "after") - t["at"] - 2.3) < 1e-3 and "_runS" not in t and sp["total_ms"] >= int(round((t["at"] + 2.3 + 0.3) * 1000)),
              {"after starts": round(_at(sp, "after") - t["at"], 3), "total_ms": sp["total_ms"]})
    except Exception as e:
        check("straight token travel plan", False, repr(e))


DOT = '<div id="tok" style="position:absolute;left:200px;top:600px;width:20px;height:20px;border-radius:10px;background:#c60"></div>'
STOPS = ('<div id="a" style="position:absolute;left:300px;top:600px;width:20px;height:20px;border:2px solid #333;box-sizing:border-box"></div>'
         '<div id="b" style="position:absolute;left:700px;top:600px;width:20px;height:20px;border:2px solid #333;box-sizing:border-box"></div>')
H4_SLIDES = {"01-run.html": story._h1("One boat, two reefs") + STOPS + DOT, "02-next.html": story._h1("Then home") + story._p("Before the weather turns.")}
H4_SCENE = {"v": 1, "slides": {"01-run.html": {"name": "run", "keep": ["title"], "beats": [
    {"id": "t", "effect": "travel", "token": "#tok", "waypoints": ["#a", "#b"], "dwell": 0.6, "at": 0}]}}}
TOK_JS = "() => { const r = document.getElementById('tok').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }"
CBAR = '<div data-carry="bar" style="position:absolute;left:{x}px;top:40px;width:240px;height:12px;background:rgb(214,140,20)"></div>'
CARRY_SLIDES = {"01-here.html": CBAR.format(x=200) + story._h1("The slice proves the loop", 90) + story._p("One slice, four weeks."),
                "02-there.html": CBAR.format(x=900) + story._h1("Alpha opens the world", 90) + story._p("Five regions and a boss.", 420, 400)}


def distance_deck_checks(check, root, pw):
    deck = os.path.join(root, "h4")
    c = story.build(deck, H4_SLIDES, H4_SCENE)
    sp = story.spec_of(deck, "01-run.html")
    t = next((b for b in sp.get("beats") or [] if b.get("id") == "t"), {})
    check("H4 deck: choreograph measures the hops on the slide (100, 400, 500 px) and writes legS 0.55, 0.88, 0.88",
          c.returncode == 0 and t.get("legS") == [0.55, 0.88, 0.88], (t.get("legS"), (c.stdout + c.stderr)[-300:]))
    if not t.get("legS"):
        return
    at, dw, L = t["at"], float(t.get("dwell", 0.6)), t["legS"]
    br, pg = story.launch(pw)
    try:
        _frozen(pg, "file://" + os.path.join(deck, "01-run.html"))
        dur = pg.evaluate("() => window.__imprimaturMotion.tl.duration()")
        pos = {}
        for name, tt in (("at a", at + L[0]), ("old b", at + L[0] + dw + 0.55), ("at b", at + L[0] + dw + L[1])):
            pg.evaluate(f"() => window.__imprimaturMotion.seek({tt})")
            pos[name] = [round(v) for v in pg.evaluate(TOK_JS)]
    finally:
        br.close()
    ok = abs(pos["at a"][0] - 310) <= 3 and abs(pos["at b"][0] - 710) <= 3 and abs(pos["old b"][0] - 710) > 20
    check("H4 runtime: the token is at the near stop after 0.55 s and at the far one only after 0.88 s more (not at the fixed 0.55)",
          ok and abs(dur * 1000 - sp["total_ms"]) <= 20, {"positions": pos, "timeline ms": round(dur * 1000), "plan ms": sp["total_ms"]})
    # a carried element 700 px away: capped at 0.55 s, at rest by 0.75 s after the key press (it took 0.88 s and
    # settled at 1.05 s under plain H4: a house-pack deck's "5 years", 2026-12-19)
    deck2 = os.path.join(root, "h4-carry")
    story.build(deck2, CARRY_SLIDES)
    mv = ((story.spec_of(deck2, "02-there.html").get("carry") or {}).get("move") or [{}])[0]
    br, pg = story.launch(pw)
    try:
        pg.goto("file://" + os.path.join(deck2, "index.html"), wait_until="networkidle")
        pg.wait_for_function("!!window.__imprimaturViewer", timeout=20000)
        pg.wait_for_timeout(600)
        plan = pg.evaluate("window.__imprimaturViewer.hold(1)")
        frames = [fr for fr in pg.frames if fr is not pg.main_frame]
        xs = []
        for ms in range(0, int(plan.get("ms") or 0) + 1400, 25):
            pg.evaluate("t => window.__imprimaturViewer.seek(t)", ms)
            seen = [x for fr in frames for x in fr.evaluate("""() => [...document.querySelectorAll('[data-motion-standin]')]
                .filter(e => getComputedStyle(e).visibility !== 'hidden').map(e => Math.round(e.getBoundingClientRect().left))""")]
            xs.append((ms, max(seen) if seen else None))     # (the outgoing slide keeps its own stand-in at 200)
        mtl = [fr.evaluate("() => { const m = window.__imprimaturMotion; return m && m.moveTl ? m.moveTl.duration() : null; }") for fr in frames]
        pg.evaluate("window.__imprimaturViewer.release()")
    finally:
        br.close()
    moving = [ms for ms, x in xs if x is not None and 200 + 1 < x < 900 - 1]
    span_ms = (max(moving) - min(moving)) if moving else 0
    check("H4 carry (capped): a bar carried 700 px has moveS 0.55 in the plan, plays a 0.55 s move and is at rest by 0.75 s after the key press (was 0.88 s, at rest 1.05 s)",
          mv.get("moveS") == 0.55 and any(x is not None and abs(x - 0.552) < 0.01 for x in mtl) and moving and max(moving) <= 750 and span_ms >= 400,
          {"moveS": mv.get("moveS"), "in flight ms": span_ms, "last moving ms": max(moving) if moving else None, "moveTl": mtl, "plan": plan.get("type"),
           "xs": [x for x in xs if x[1] not in (None, 200, 900)][:40]})


# ── H5 · flex the holds, keep the moves ──────────────────────────────────────────────────────────
def flex_plan_checks(check):
    ff = getattr(choreograph, "flex_fit", None)
    if not ff:
        check("H5 choreograph.flex_fit exists", False)
        return
    beats = lambda: [{"id": "a", "role": "card", "sel": "#a", "effect": "rise", "at": 0.0, "dur": 0.5},
                     {"id": "b", "role": "card", "sel": "#b", "effect": "rise", "at": 1.0, "dur": 0.5},
                     {"id": "c", "role": "text", "sel": "#c", "effect": "fade-up", "at": 2.0, "dur": 0.5}]
    bs = beats()
    tot = ff(bs, 2.0, bs[2])
    hold_c = round(bs[2]["at"] - (bs[1]["at"] + 0.5), 3)
    check("H5 over by 0.5 s: the holds pay it (durations unchanged), the hold before the point stays ≥ 0.3 s",
          tot <= 2.0 + 1e-6 and [b["dur"] for b in bs] == [0.5, 0.5, 0.5] and hold_c >= 0.3 - 1e-6, (tot, hold_c, bs))
    bs = beats()
    tot = ff(bs, 1.6, bs[2])
    check("H5 over past what the holds hold: they stop at their floors (0 between phrases, 0.3 before the point) and the rest is the caller's (moves)",
          abs(tot - 1.8) < 1e-3 and [b["dur"] for b in bs] == [0.5, 0.5, 0.5] and abs(bs[1]["at"] - 0.5) < 1e-3 and abs(bs[2]["at"] - 1.3) < 1e-3, (tot, bs))
    grp = [{"id": "g", "role": "card", "sel": ["#1", "#2", "#3"], "n": 3, "effect": "rise", "at": 0.0, "dur": 0.5, "stagger": 0.2},
           {"id": "h", "role": "text", "sel": "#h", "effect": "fade", "at": 0.3, "dur": 0.5}]
    tot = ff(grp, 0.8)
    check("H5 a phrase with no hold: the gaps inside it (stagger, offsets) shrink, the durations stay",
          tot <= 0.8 + 1e-6 and grp[0]["dur"] == 0.5 and grp[1]["dur"] == 0.5 and grp[0]["stagger"] < 0.2, (tot, grp))
    # the planner: an auto slide whose build is over its budget keeps its moves (the old fitter scaled every duration)
    regions = [story._region("title", 1, 80, 100, 900, 80, "What the money buys", 64),
               story._group("card", 2, [(80 + 440 * k, 300, 400, 300) for k in range(4)]),
               story._region("text", 9, 80, 700, 900, 60, "A closing line"), story._region("text", 10, 80, 800, 900, 60, "And a last one")]
    durs = {}
    for budget in (4000, 1300):
        sp = choreograph.build_spec(story._classified(regions), story._pack("corporate", "auto", budget), "05-s.html", "t", "h", slide_n=5)
        durs[budget] = ([(b["role"], b["dur"]) for b in sp["beats"]], sp["total_ms"], sp["budget_ms"])
    check("H5 planner: over its budget an auto slide flexes its holds and gaps — every beat keeps the duration it has with room to spare",
          durs[1300][0] == durs[4000][0] and durs[1300][1] <= durs[1300][2] and durs[4000][1] > durs[1300][2], durs)


# ── owed: motion.cut_dir in motion.md, a suffixed transition_in in the pack verifier ─────────────
def owed_checks(check):
    md = open(os.path.join(os.path.dirname(HERE), "skills", "imprimatur", "references", "motion.md"), encoding="utf-8").read()
    i = md.find("**One cut direction per deck")
    para = md[i:md.find("\n\n", i)] if i >= 0 else ""
    check("owed: motion.md names deck-state `motion.cut_dir` beside the `push:down` guidance, and in the overrides table",
          "`push:down`" in para and "motion.cut_dir" in para and '"cut_dir": "down"' in md[md.find("| `deck-state.json` top level"):], para[:200])
    vp_dir = os.path.join(os.path.dirname(HERE), "skills", "design-system-forge", "scripts")
    sys.path.insert(0, vp_dir)
    try:
        import verify_pack
    finally:
        sys.path.remove(vp_dir)
    ok_fn = getattr(verify_pack, "viewer_transition_ok", None)
    cases = {"push:down": True, "push-depth:up": True, "whip-pan:left": True, "push": True, "crossfade": True, None: True,
             "crossfade:down": False, "push:sideways": False, "zoom": False, "push:": False}
    got = {k: ok_fn(k) for k in cases} if ok_fn else None
    check("owed: the pack verifier reads a moving cut with its direction as a viewer transition, and refuses a direction on a cut that does not move",
          got == cases, got)
    tmp = tempfile.mkdtemp(prefix="vp-cut-")
    try:
        json.dump({"name": "t", "motion": {"transition": {"type": "push:down"}, "roleSelectors": {"never": ["footer"]},
                                           "templateOverrides": {"10-divider": {"transition_in": "push-depth:down"}, "20-bad": {"transition_in": "crossfade:up"}}}},
                  open(os.path.join(tmp, "design-system.json"), "w"))
        problems, _, _ = verify_pack.check_contract(tmp)
    except Exception as e:
        problems = [repr(e)]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    cut = [p for p in problems if "transition" in p]
    check("owed: check_contract passes `push:down` / `push-depth:down` in a pack's motion block and names `crossfade:up`",
          len(cut) == 1 and "20-bad" in cut[0], cut)


# ── H7 · determinism: forward, reverse, cold ────────────────────────────────────────────────────
def clock_lint_checks(check):
    lint = os.path.join(HERE, "check_motion_clock.py")
    if not os.path.isfile(lint):
        check("H7 lint: check_motion_clock.py exists", False, lint)
        return
    p = subprocess.run([sys.executable, lint], capture_output=True, text=True)
    check("H7 lint: the shipped runtime builds no timeline from a clock or random (the readiness poll and the key press are allowed by name)",
          p.returncode == 0 and "stylesReady" in p.stdout and "go()" in p.stdout, p.stdout[-600:])
    tmp = tempfile.mkdtemp(prefix="clock-lint-")
    try:
        src = open(os.path.join(HERE, "motion", "motion.js"), encoding="utf-8").read()
        seeded = {"random in a beat": src.replace("  function addBeat(gsap, tl, beat, cfg) {\n", "  function addBeat(gsap, tl, beat, cfg) {\n    var jitter = Math.random();\n", 1),
                  "wall clock in a count": src.replace("  function landingSteps(target) {\n", "  function landingSteps(target) {\n    var t0 = performance.now();\n", 1),
                  "a Date in the build": src.replace("  function construct(gsap, again) {\n", "  function construct(gsap, again) {\n    var d0 = new Date();\n", 1)}
        for name, text in seeded.items():
            f = os.path.join(tmp, "motion.js")
            open(f, "w", encoding="utf-8").write(text)
            q = subprocess.run([sys.executable, lint, f], capture_output=True, text=True)
            check(f"H7 lint: a seeded {name} FAILs, naming the function", text != src and q.returncode == 1 and "FAIL" in q.stdout, q.stdout[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


CARDS = "".join(f'<div style="position:absolute;left:{120 + i * 580}px;top:420px;width:520px;height:300px;background:#eee;padding:24px;box-sizing:border-box">'
                f'<h3 style="margin:0;font-size:36px">{h}</h3><p style="margin:12px 0 0;font-size:28px">{t}</p></div>'
                for i, (h, t) in enumerate((("Plan", "What we agree first."), ("Dive", "Three wrecks a season."), ("Learn", "Every dive pays for the next."))))
DET_SLIDES = dict(H2_SLIDES, **{"03-kpi.html": H3_SLIDES["01-kpi.html"], "04-run.html": H4_SLIDES["01-run.html"],
                                "05-cards.html": story._h1("Three pillars carry it") + CARDS, "06-route.html": H1_SLIDES["02-route.html"]})
DET_SCENE = {"v": 1, "slides": {"01-trend.html": H2_SCENE["slides"]["01-trend.html"], "03-kpi.html": H3_SCENE["slides"]["01-kpi.html"],
                                "04-run.html": H4_SCENE["slides"]["01-run.html"], "06-route.html": H1_SCENE["slides"]["02-route.html"]}}
from motion_harness import PSNR_MIN, _psnr, compare_seeks  # noqa: E402  (H7: the gate lives in the harness, --determinism)


RANDOM_SLIDE = (story._h1("Where the wreck lies")
                + '<div style="position:absolute;left:200px;top:460px;width:420px;height:240px;background:#d33"></div>'
                '<script>document.currentScript.previousElementSibling.style.left = (200 + Math.round(Math.random() * 1000)) + "px";</script>')


def determinism_cli_checks(check, root, pw):
    """The gate on a deck, as the pipeline runs it (§8): motion_harness.py <deck> --determinism."""
    deck = os.path.join(root, "h7-cli")
    c = story.build(deck, {"01-cards.html": DET_SLIDES["05-cards.html"], "02-random.html": RANDOM_SLIDE})
    if c.returncode:
        check("H7 CLI deck builds", False, (c.stdout + c.stderr)[-500:])
        return
    ok = story.harness([deck, "01-cards.html", "--determinism"])
    data, bad = story.harness_json([deck, "--determinism"])
    rows = {r["file"]: r for r in data or []}
    check("H7 CLI: `motion_harness.py <deck> --determinism` exits 0 on a deterministic slide",
          ok.returncode == 0 and "1/1 slide(s)" in ok.stdout, (ok.stdout + ok.stderr)[-500:])
    check("H7 CLI: on a deck with a slide that draws its layout from Math.random it exits 1 and names that slide alone",
          bad.returncode == 1 and rows.get("02-random.html", {}).get("deterministic") is False
          and rows.get("01-cards.html", {}).get("deterministic") is True, ((bad.stdout + bad.stderr)[-600:], rows))


def determinism_checks(check, root, pw):
    deck = os.path.join(root, "h7")
    c = story.build(deck, DET_SLIDES, DET_SCENE)
    if c.returncode:
        check("H7 deck builds", False, (c.stdout + c.stderr)[-500:])
        return
    worst, rows = compare_seeks(pw, deck, sorted(DET_SLIDES))
    bad = {k: round(v, 1) for k, v in worst.items() if v < PSNR_MIN}
    check(f"H7 determinism: on {len(DET_SLIDES)} slides (trace by x, a landing count, scaled travel, cards, anchored beats) every sample "
          f"seeked forward equals the same time seeked in reverse and loaded cold (hash, else PSNR > {PSNR_MIN:g} dB)",
          not bad and len(rows) >= 2 * 5 * len(DET_SLIDES), {"below": bad, "not hash-equal": [r for r in rows if r[3] != "hash"][:8]})
    # the gate can fail: a runtime whose count draws its steps from Math.random is caught
    rt = os.path.join(deck, "motion", "motion.js")
    src = open(rt, encoding="utf-8").read()
    seeded = src.replace("var s = k ? (k + 0.3 * Math.sin(2.39996 * k)) / n : 0,", "var s = k ? (k + 0.45 * Math.sin(2.39996 * k + 6 * Math.random())) / n : 0,", 1)
    try:
        open(rt, "w", encoding="utf-8").write(seeded)
        w2, _ = compare_seeks(pw, deck, ["03-kpi.html"])
    finally:
        open(rt, "w", encoding="utf-8").write(src)
    check("H7 determinism: the gate fails a seeded runtime (count steps drawn from Math.random): the cold loads differ",
          seeded != src and w2.get(("03-kpi.html", "cold"), 99) < PSNR_MIN, {k: round(v, 1) for k, v in w2.items()})


PLAN_PARTS = {"anchors": anchor_plan_checks, "distance": distance_plan_checks, "flex": flex_plan_checks, "clock-lint": clock_lint_checks, "owed": owed_checks}
BROWSER_PARTS = {"anchors-deck": anchor_deck_checks, "trace-x": trace_x_checks, "count": count_checks, "distance-deck": distance_deck_checks,
                 "determinism": determinism_checks, "determinism-cli": determinism_cli_checks}


def run(check, no_browser=False, keep=None, only=None):
    for k, fn in PLAN_PARTS.items():
        if not only or k in only:
            fn(check)
    if no_browser:
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("(timing checks: playwright not installed — browser part skipped)")
        return
    root = keep or tempfile.mkdtemp(prefix="motion-timing-")
    try:
        with sync_playwright() as pw:
            for k, fn in BROWSER_PARTS.items():
                if not only or k in only:
                    fn(check, root, pw)
    finally:
        if not keep:
            shutil.rmtree(root, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--keep")
    ap.add_argument("--only", help="comma-separated parts: " + ", ".join(sorted(set(PLAN_PARTS) | set(BROWSER_PARTS))))
    a = ap.parse_args()
    results = []

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-900:]}" if detail and not ok else ""))

    run(check, a.no_browser, a.keep, set(a.only.split(",")) if a.only else None)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
