#!/usr/bin/env python3
"""Motion that tells the argument: the engine items the Brinewright re-direct refused (2026-12-18).

    python3 scripts/test_motion_story.py [--no-browser] [--keep DIR]

Run on its own, or from test_motion.py (which calls run()). Plain-HTML decks (any active pack
classifies them) built by assemble_deck.py + choreograph.py, measured with motion_harness.py.

  A6  hold before point  an auto-planned slide whose point lands last keeps 0.3–0.5 s of stillness before
                         it, inside its budget (the fitter used to scale the hold away); a counted focal
                         number keeps its time and gets the hold too.
  A11 directional cuts   `push:down`, `push-depth:up`, `whip-pan:left`: parsed, calmed, read from
                         deck-state, a Link and motion.json; the slide's content enters along the
                         cut; in the viewer the stage moves on that axis, mirrored going back; the
                         harness cut checks (near-blank, double exposure, title, arrival) pass.
  A12 hold carry         an element in the same place at the same size on two neighbours is carried
                         as a hold: on show, unmoved, through the cut; the harness carry checks pass.
  A13 spotlight holds    named `stops` with their own `hold`: the underline rests on a word, then moves on;
                         time-pure; the beat is lengthened to fit; the harness has no finding.
  A15 words title        a word split keeps every word on its static x (tight tracking drifted 0.16 px):
                         the split title is the static one; no NEVER LANDS, with `dir: up` forced too.
  A16 scene steps        a director scene marks step boundaries (`step: true`, or a flat `steps` list of
                         beat ids): the slide is stepped there; settled steps hold the rest back.
  D1  follow-through     a card's content settles a beat after the card again (the card no longer
                         counts as the owner of its own children).
  D2  table emphasis     Ostwick 09 rebuilt on the minimalist comparison table: the emphasised row label
                         lands last in place; no cell reported landing at the end.
  D5  whole-pixel text   text that moves sideways sits on the device pixel grid at every frame (1x, 2x),
                         a shape does not; time-pure; end state as authored.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import choreograph  # noqa: E402

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>s</title>
<style>body{{margin:0;background:#fff}} #slide{{position:relative;width:1920px;height:1080px;font:40px/1.3 sans-serif;color:#222;overflow:hidden}}</style>
</head><body><div id="slide">{body}</div></body></html>
"""


def _h1(text, top=80):
    return f'<h1 style="position:absolute;left:200px;top:{top}px;margin:0;font-size:64px">{text}</h1>'


def _p(text, top=320, left=200):
    return f'<p style="position:absolute;left:{left}px;top:{top}px;width:1200px;margin:0;font-size:36px">{text}</p>'


def build(deck, slides, scene=None, motion_of=None, deck_motion=None, env=None):
    """slides {name: body}; motion_of {name: deck-state per-slide `motion`} → completed choreograph run."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    names = sorted(slides)
    for n_ in names:
        open(os.path.join(deck, n_), "w", encoding="utf-8").write(PAGE.format(body=slides[n_]))
    json.dump(scene or {"v": 1, "slides": {}}, open(os.path.join(deck, "motion", "director.json"), "w"), indent=1)
    env = dict(os.environ, **(env or {}))
    state = {"deck": os.path.basename(deck), "design_system": env.get("DECK_DESIGN_SYSTEM"), "motion": dict({"enabled": True}, **(deck_motion or {})),
             "slides": [dict({"n": i + 1, "file": f, "title": f, "status": "written", "template": "x", "visual": "bespoke"},
                             **({"motion": (motion_of or {})[f]} if f in (motion_of or {}) else {})) for i, f in enumerate(names)]}
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=1)
    a = subprocess.run([sys.executable, os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=env, capture_output=True, text=True, timeout=300)
    c = subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env, capture_output=True, text=True, timeout=300)
    c.stdout = a.stdout + a.stderr + c.stdout
    return c


def manifest(deck):
    return json.load(open(os.path.join(deck, "motion", "motion.json"), encoding="utf-8"))


def spec_of(deck, f):
    return next((s for s in manifest(deck)["slides"] if s["file"] == f), {})


def harness(args):
    return subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py")] + args, capture_output=True, text=True, timeout=900)


def harness_json(args):
    p = harness(args + ["--json"])
    try:
        return json.loads(p.stdout), p
    except ValueError:
        return None, p


def cut_rows(data):
    rows = (data.get("cuts") if isinstance(data, dict) else data) or []
    return [c for c in rows if isinstance(c, dict)]


def launch(pw):
    br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
    pg = br.new_page(viewport={"width": 1920, "height": 1080})
    pg.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false})")
    return br, pg


# ── A11 · directional cuts ────────────────────────────────────────────────────────────────────
CUT_SLIDES = {
    "01-surface.html": _h1("At the surface the plan is simple") + _p("Three dives, one boat, one season of weather."),
    "02-down.html": _h1("One level down the costs appear") + _p("Air, crew and the hours the boat waits at anchor."),
    "03-deeper.html": _h1("Deeper still, the risk is time") + _p("Every hour below is an hour the weather can turn."),
    "04-across.html": _h1("Across the reef the answer waits") + _p("A second boat halves the waiting, and the risk with it."),
}
CUT_MOTION = {"02-down.html": {"transition_in": "push:down"}, "03-deeper.html": {"transition_in": "whip-pan:down"},
              "04-across.html": {"transition_in": "push-depth:left"}}


def cut_plan_checks(check):
    sc, cs = choreograph.split_cut, choreograph.cut_scheme
    check("A11 plan: `push:down` splits into the cut and its direction; a bare cut has none; a suffix on a cut that does not move is dropped",
          sc("push:down") == ("push", "down") and sc("whip-pan:left") == ("whip-pan", "left") and sc("push") == ("push", None)
          and sc("crossfade:down") == ("crossfade", None) and sc(None) == (None, None) and sc("push:sideways") == ("push", None),
          [sc(x) for x in ("push:down", "whip-pan:left", "push", "crossfade:down", None, "push:sideways")])
    check("A11 plan: the content enters along the cut — push:down rises (y/up), push:up descends, push:left from the left; a bare push and push-depth as before",
          cs("push:down") == ("y", "up") and cs("push:up") == ("y", "down") and cs("push-depth:left") == ("x", "left")
          and cs("push") == ("x", "right") and cs("push-depth") is None and cs("crossfade") is None and cs(None) is None,
          [cs(x) for x in ("push:down", "push:up", "push-depth:left", "push", "push-depth", "crossfade")])
    prem, corp = choreograph.language_of({"personality": "premium"}), choreograph.language_of({"personality": "corporate"})
    check("A11 plan: a calm personality keeps the direction on the plain cut it plays (premium push-depth:down → push:down, whip-pan:up → crossfade)",
          choreograph.calm_transition("push-depth:down", prem) == "push:down" and choreograph.calm_transition("whip-pan:up", prem) == "crossfade"
          and choreograph.calm_transition("push-depth:down", corp) == "push-depth:down" and choreograph.calm_transition("push", prem) == "push",
          [choreograph.calm_transition(x, prem) for x in ("push-depth:down", "whip-pan:up", "push")])
    with tempfile.TemporaryDirectory() as tmp:
        open(os.path.join(tmp, "narrative-outline.md"), "w").write(
            "## SLIDE 2: Costs\nLink: therefore:down — the costs follow\n\n## SLIDE 3: Risk\nLink: but\n\n## SLIDE 4: Answer\nLink: and-also:up\n")
        links = choreograph.links_by_slide(tmp)
    check("A11 plan: a brief's Link may carry the direction of a cut that moves (`therefore:down`); on a cut that does not, it is dropped",
          links.get(2) == "therefore:down" and links.get(3) == "but" and links.get(4) == "and-also", links)
    # the deck's one direction: deck-state `motion.cut_dir` (main() puts it in deck["cut_dir"])
    regions = [_region("title", 1, 80, 100, 900, 80, "A title", 64), _region("text", 2, 80, 300, 900, 120, "A body")]
    cut = lambda deck=None, **kw: choreograph.build_spec(_classified(regions), _pack(), "02-s.html", "t", "h", slide_n=2, deck=deck, **kw)["transition_in"]
    got = {"link": cut({"cut_dir": "down"}, link="therefore"), "link-own": cut({"cut_dir": "down"}, link="therefore:up"),
           "override": cut({"cut_dir": "down"}, slide_override={"transition_in": "whip-pan"}), "override-own": cut({"cut_dir": "down"}, slide_override={"transition_in": "push:left"}),
           "crossfade": cut({"cut_dir": "down"}, link="and-also"), "no-key": cut({}, link="therefore"), "no-link": cut({"cut_dir": "down"})}
    check("A11 plan: deck-state `motion.cut_dir` gives every moving cut from a Link or a slide override its direction, unless it names its own; "
          "a crossfade, a deck without the key and a slide without a Link are as before",
          got == {"link": "push:down", "link-own": "push:up", "override": "whip-pan:down", "override-own": "push:left",
                  "crossfade": "crossfade", "no-key": "push", "no-link": None}, got)
    # SKILL.md § 3 records the direction as the suffix of the deck's own cut (`motion.transition: push:down`):
    # that suffix is the deck's cut_dir unless `cut_dir` is set; a bare transition names none
    dcd = choreograph.deck_cut_dir
    got = {"suffix": dcd({"transition": "push:down"}), "own-key": dcd({"transition": "push:down", "cut_dir": "up"}),
           "bare": dcd({"transition": "crossfade"}), "none": dcd({})}
    check("A11 deck: a suffix on deck-state `motion.transition` acts as `motion.cut_dir` unless cut_dir is set",
          got == {"suffix": "down", "own-key": "up", "bare": None, "none": None}, got)
    got = cut({"cut_dir": dcd({"transition": "whip-pan:left"})}, link="therefore")
    check("A11 plan: with only `motion.transition: whip-pan:left` a Link's moving cut takes the deck's direction (push:left)",
          got == "push:left", got)


def cut_browser_checks(check, root, pw):
    # the cuts the active pack actually plays: a calm personality (premium, as the minimalist pack is)
    # turns whip-pan into a crossfade and push-depth into a plain push, keeping the direction (see the
    # A11 plan check above); the deck checks expect that, not the corporate result (2026-12-19)
    lang = choreograph.language_of(choreograph.load(None).motion())
    played = lambda t: choreograph.calm_transition(t, lang)
    deck = os.path.join(root, "cuts")
    cho = build(deck, CUT_SLIDES, motion_of=CUT_MOTION)
    m = manifest(deck)
    with tempfile.TemporaryDirectory() as tmp:
        d2 = os.path.join(tmp, "cd")
        build(d2, CUT_SLIDES, motion_of={"02-down.html": {"transition_in": "push"}, "03-deeper.html": {"transition_in": "whip-pan:left"}},
              deck_motion={"cut_dir": "down"})
        m2 = manifest(d2)
    check("A11 deck: with deck-state `motion.cut_dir: down` a bare override is pushed down, one with its own direction keeps it; motion.json records cut_dir",
          m2.get("cut_dir") == "down" and (m2.get("transitions") or {}).get("02-down.html") == "push:down"
          and (m2.get("transitions") or {}).get("03-deeper.html") == played("whip-pan:left"), (m2.get("cut_dir"), m2.get("transitions")))
    check("A11 deck: deck-state cuts reach motion.json and index.html with their direction",
          {k: v for k, v in (m.get("transitions") or {}).items()} == {k: played(v["transition_in"]) for k, v in CUT_MOTION.items()}
          and '"02-down.html": "push:down"' in open(os.path.join(deck, "index.html"), encoding="utf-8").read(), (m.get("transitions"), cho.stdout[-400:]))
    ax = {f: (spec_of(deck, f).get("axis") or {}) for f in CUT_MOTION}
    check("A11 deck: the content of a slide pushed in from below rises (y/up, from the cut); pushed in from the left it enters from the left",
          (ax["02-down.html"].get("axis"), ax["02-down.html"].get("dir"), ax["02-down.html"].get("from")) == ("y", "up", "cut")
          and (ax["04-across.html"].get("axis"), ax["04-across.html"].get("dir")) == ("x", "left"), ax)
    br, pg = launch(pw)
    try:
        pg.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
        pg.wait_for_function("!!window.__imprimaturViewer", timeout=20000)
        pg.wait_for_timeout(500)
        stages = "() => Object.fromEntries(['stage-a','stage-b'].map(id => { const r = document.getElementById(id).getBoundingClientRect(); return [id, [Math.round(r.left), Math.round(r.top)]]; }))"

        def mid(n):
            plan = pg.evaluate(f"window.__imprimaturViewer.hold({n})")
            pg.evaluate("t => window.__imprimaturViewer.seek(t)", plan["ms"] * 0.35)
            st = pg.evaluate(stages)
            pg.evaluate("window.__imprimaturViewer.release()")
            pg.wait_for_timeout(200)
            return plan, st[plan["inStage"]], st[plan["outStage"]]

        p1, in1, out1 = mid(1)            # 1 → 2, push:down
        pg.evaluate("window.__imprimaturViewer.rest(2)")
        pg.wait_for_timeout(300)
        p2, in2, out2 = mid(1)            # 3 → 2, back through slide 2's own cut: mirrored
        p3, in3, out3 = mid(3)            # 2 → 4 … the cut into 4, push-depth:left
    finally:
        br.close()
    check("A11 viewer: push:down — the new slide comes up from below while the one being left rises out (y only)",
          p1["type"] == "push" and p1.get("dir") == "down" and in1[1] > 100 and out1[1] < -100 and in1[0] == 0 and out1[0] == 0, (p1, in1, out1))
    check("A11 viewer: going back to a slide pushed in from below mirrors its cut (it comes down from above, the one being left sinks)",
          p2["type"] == "push" and p2.get("dir") == "down" and in2[1] < -100 and out2[1] > 100, (p2, in2, out2))
    check("A11 viewer: push-depth:left — the new slide comes in from the left",
          p3["type"] == choreograph.split_cut(played("push-depth:left"))[0] and in3[0] < -100 and in3[1] == 0, (p3, in3))
    data, p = harness_json([deck, "--cuts", "1-4", "--out", os.path.join(root, "cutsheets")])
    rows = cut_rows(data or {})
    vert = [r for r in rows if r.get("cut_dir") in ("down", "up")]
    check("A11 harness: every directional cut, forward and back, has no finding — no near-blank frame, no double exposure, no residue — and its title is readable",
          len(rows) == 6 and len(vert) == 2 * sum(choreograph.split_cut(played(v["transition_in"]))[1] in ("down", "up") for v in CUT_MOTION.values()) and all(not r.get("findings") and not r.get("near_blank_s") and not r.get("double_exposure_s") for r in rows)
          and all(r.get("press_to_title_s") is not None for r in rows if r.get("dir") != "back"),
          ([(r.get("cut"), r.get("type"), r.get("cut_dir"), r.get("dir"), r.get("press_to_title_s"), r.get("findings")) for r in rows], (p.stdout + p.stderr)[-600:]))


# ── A12 · a carry that holds its place ────────────────────────────────────────────────────────
BAR = '<div data-carry="bar" style="position:absolute;left:200px;top:40px;width:240px;height:12px;background:rgb(214,140,20)"></div>'
HOLD_SLIDES = {
    "01-slice.html": BAR + _h1("The slice proves the loop", 90) + _p("One vertical slice, four weeks, one playtest a week."),
    "02-alpha.html": BAR + _h1("Alpha opens the world", 90) + _p("Five regions, a save system and the first boss.", 420, 400),
}


def hold_browser_checks(check, root, pw):
    deck = os.path.join(root, "hold")
    cho = build(deck, HOLD_SLIDES)
    s2, s1 = spec_of(deck, "02-alpha.html"), spec_of(deck, "01-slice.html")
    mv = ((s2.get("carry") or {}).get("move") or [{}])[0]
    check("A12 plan: an accent bar in the same place at the same size on both slides is carried as a hold (the carry cut, a move of nothing), not refused as `still`",
          s2.get("transition_in") == "carry" and mv.get("hold") is True and (mv.get("dx"), mv.get("dy")) == (0.0, 0.0)
          and ((s1.get("carryNext") or {}).get("move") or [{}])[0].get("hold") is True and not s2.get("carry_refused")
          and "holds its place through the cut" in cho.stdout, (s2.get("carry"), s2.get("carry_refused"), cho.stdout[-500:]))
    br, pg = launch(pw)
    try:
        pg.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
        pg.wait_for_function("!!window.__imprimaturViewer", timeout=20000)
        pg.wait_for_timeout(600)
        plan = pg.evaluate("window.__imprimaturViewer.hold(1)")
        stage_of = {fr.frame_element().evaluate("e => e.parentElement.id"): fr for fr in pg.frames if fr is not pg.main_frame}
        bar = """() => [...document.querySelectorAll('[data-carry="bar"], [data-motion-standin]')].map(e => { const r = e.getBoundingClientRect(); let o = 1, n = e;
              while (n && n.nodeType === 1) { o *= parseFloat(getComputedStyle(n).opacity); n = n.parentElement; }
              return getComputedStyle(e).visibility === 'hidden' ? null : [Math.round(r.left), Math.round(r.top), o]; }).filter(Boolean)"""
        seen = []
        for t in range(0, int(plan["ms"]) + 700, 50):
            pg.evaluate("t => window.__imprimaturViewer.seek(t)", t)
            so = pg.evaluate("() => Object.fromEntries(['stage-a','stage-b'].map(id => { const c = getComputedStyle(document.getElementById(id)); return [id, c.visibility === 'hidden' ? 0 : parseFloat(c.opacity)]; }))")
            seen.append((t, [(sid, x, y, round(o * so.get(sid, 0), 2)) for sid, fr in stage_of.items() for x, y, o in fr.evaluate(bar)]))
        pg.evaluate("window.__imprimaturViewer.release()")
    finally:
        br.close()
    shown = [max((o for _, _, _, o in v), default=0) for _, v in seen]
    places = {(x, y) for _, v in seen for _, x, y, o in v if o >= 0.5}
    check("A12 viewer: through the whole cut the bar is on show at full strength and never moves (one place, every 50 ms)",
          plan.get("type") == "carry" and min(shown) >= 0.95 and len(places) == 1, (plan.get("type"), shown, places))
    data, p = harness_json([deck, "--cuts", "1-2", "--out", os.path.join(root, "holdsheets")])
    rows = cut_rows(data or {})
    carried = [c for r in rows for c in (r.get("carried") or [])]
    check("A12 harness: the hold cut, forward and back, has no finding; the bar travels 0 px, does not jump or pop at the swap, and is always readable",
          len(rows) == 2 and all(not r.get("findings") for r in rows) and len(carried) == 2
          and all((c.get("travel_px") or 0) <= 1 and (c.get("box_jump_px") or 0) < 1 and not c.get("not_readable_s") for c in carried),
          ([(r.get("cut"), r.get("type"), r.get("findings"), r.get("carried")) for r in rows], (p.stdout + p.stderr)[-500:]))


# ── A13 · spotlight stops with their own holds ────────────────────────────────────────────────
SPOT = ('<p data-spotlight style="position:absolute;left:200px;top:360px;width:1500px;margin:0;font-size:64px">We dive three wrecks a season, '
        'and every one is a '
        '<span style="position:relative">story<span data-spotlight-frame aria-hidden="true" style="position:absolute;left:0;right:0;bottom:-6px;height:10px">'
        '<span data-bracket="u" style="position:absolute;inset:0;background:rgb(61,61,61)"></span></span></span>.</p>')
SPOT_SLIDES = {"01-quote.html": _h1("Why the slice is a dive", 80) + SPOT, "02-next.html": _h1("What the dive costs") + _p("Air, crew and boat time.")}
SPOT_SCENE = {"v": 1, "slides": {"01-quote.html": {"keep": ["title"], "beats": [
    {"id": "words", "effect": "fade", "sel": "[data-spotlight]", "at": 0.0, "dur": 0.4},
    {"id": "walk", "effect": "spotlight", "sel": "[data-spotlight-frame]", "at": 0.5, "dur": 1.0,
     "stops": [{"word": "dive", "hold": 0.6}, "three", {"word": "season,", "hold": 0.3}]}]}}}
UNDER_JS = "() => { const u = document.querySelector('[data-bracket=\"u\"]'); const r = u.getBoundingClientRect(); return [Math.round(r.left * 10) / 10, Math.round(r.width * 10) / 10]; }"
WORD_JS = """(w) => { const p = document.querySelector('[data-spotlight]'), t = p.firstChild, i = t.textContent.indexOf(w), rg = document.createRange();
  rg.setStart(t, i); rg.setEnd(t, i + w.length); const r = rg.getBoundingClientRect(); return [Math.round(r.left * 10) / 10, Math.round(r.width * 10) / 10]; }"""


def spot_browser_checks(check, root, pw):
    deck = os.path.join(root, "spot")
    cho = build(deck, SPOT_SLIDES, SPOT_SCENE)
    b = next((x for x in spec_of(deck, "01-quote.html").get("beats") or [] if x.get("effect") == "spotlight"), {})
    check("A13 plan: named stops pass to the runtime with their holds, and the beat is lengthened to hold them (0.2 + 0.9 s of holds + 4 legs of ≥ 0.3 s)",
          b.get("stops") == [{"word": "dive", "hold": 0.6}, "three", {"word": "season,", "hold": 0.3}] and b.get("dur", 0) >= 2.3 - 1e-6, (b, cho.stdout[-400:]))
    br, pg = launch(pw)
    try:
        pg.goto("file://" + os.path.join(deck, "01-quote.html"), wait_until="networkidle")
        pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
        at0 = pg.evaluate("window.__imprimaturMotion.spec.beats.find(b => b.effect === 'spotlight').at")
        seek = lambda t: pg.evaluate(f"window.__imprimaturMotion.seek({t})")
        dive, three = pg.evaluate(WORD_JS, "dive"), pg.evaluate(WORD_JS, "three")
        on_dive = []
        for k in range(5):
            seek(round(at0 + 0.25 + k * 0.1, 3)); on_dive.append(pg.evaluate(UNDER_JS))
        seek(at0 + 3.0); seek(at0 + 0.45); again = pg.evaluate(UNDER_JS)
        seek(0); seek(at0 + 0.45); again2 = pg.evaluate(UNDER_JS)
        series = []
        for k in range(40):
            seek(round(at0 + k * 0.06, 3)); series.append(pg.evaluate(UNDER_JS)[0])
        pg.evaluate("window.__imprimaturMotion.toEnd()")
        pg.wait_for_timeout(100)
        rest, style = pg.evaluate(UNDER_JS), pg.evaluate("document.querySelector('[data-bracket=\"u\"]').getAttribute('style')")
        story = pg.evaluate("() => { const r = document.querySelector('[data-spotlight-frame]').parentElement.getBoundingClientRect(); return [Math.round(r.left * 10) / 10, Math.round(r.width * 10) / 10]; }")
    finally:
        br.close()
    check("A13 frames: the underline rests on “dive” for its hold — 0.25 → 0.65 s into the beat it sits under the word, unmoved",
          all(abs(x[0] - dive[0]) <= 1.0 and abs(x[1] - dive[1]) <= 1.5 for x in on_dive), (dive, on_dive))
    check("A13 frames: a seek into the hold shows the same frame from any earlier time (a function of time)", again == again2 == on_dive[2], (again, again2, on_dive[2]))
    lefts = sorted(set(round(x) for x in series))
    check("A13 frames: after the hold it moves on, through “three”, and ends under the emphasised word as authored (style restored)",
          any(abs(x - three[0]) <= 1.5 for x in series) and abs(rest[0] - story[0]) <= 1.0 and style == "position:absolute;inset:0;background:rgb(61,61,61)" and len(lefts) > 3,
          (three, series, rest, story, style))
    data, p = harness_json([deck, "01-quote.html", "--out", os.path.join(root, "spotsheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("A13 harness: the slide with a held spotlight has no finding", r and not r.get("findings"), (p.stdout + p.stderr)[-600:])


# ── A15 · a word-split title lands where the static one is ───────────────────────────────────
# A title in tight tracking (-0.02em: tracking-tight, as several packs set it) split into word
# spans drifted along the line (each span's advance is rounded on its own: 0.156 px by the last
# word at 64 px sans-serif, 0.14 px on the Brinewright Archivo title), so a `words` title never
# matched the static slide — NEVER LANDS (0.60 after restore) on Brinewright 05 once `dir: up`
# turned its auto title into `words`.
TIGHT = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:64px;letter-spacing:-0.02em">Every dive pays for a deeper one</h1>'
         + _p("One lap of the loop, and the next dive is deeper.", 320))
WORDS_SLIDES = {"01-loop.html": TIGHT, "02-auto.html": TIGHT.replace("Every dive", "Each dive")}
WORDS_SCENE = {"v": 1, "slides": {"01-loop.html": {"keep": [], "beats": [
    {"id": "t", "effect": "words", "sel": "h1", "role": "title", "at": 0.1, "dur": 0.6}, {"id": "p", "effect": "fade", "sel": "p", "at": 0.7, "dur": 0.4}]}}}


def words_browser_checks(check, root, pw):
    import io
    from PIL import Image, ImageChops, ImageStat
    deck = os.path.join(root, "words")
    cho = build(deck, WORDS_SLIDES, WORDS_SCENE, motion_of={"02-auto.html": {"dir": "up"}})
    auto = {b.get("role"): b.get("effect") for b in spec_of(deck, "02-auto.html").get("beats") or []}
    br, pg = launch(pw)
    try:
        url = "file://" + os.path.join(deck, "01-loop.html")
        pg.goto(url + "?static=1", wait_until="networkidle"); pg.wait_for_timeout(300)
        box = pg.query_selector("h1").bounding_box()
        shot = lambda: Image.open(io.BytesIO(pg.screenshot(clip=box))).convert("L")
        rest = shot()
        pg.goto(url + "?t=1.09", wait_until="networkidle")         # built and frozen 10 ms before the entrance ends (no autoplay)
        pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
        pg.wait_for_timeout(150)
        split = pg.evaluate("document.querySelectorAll('h1 span[aria-hidden]').length")
        done = shot()
    finally:
        br.close()
    m_ = ImageStat.Stat(ImageChops.difference(done, rest)).mean[0]
    check("A15 runtime: a word-split title in tight tracking, once its words have landed (still split, 10 ms before the entrance ends), is pixel for pixel the static title",
          split == 7 and m_ < 0.02, (split, round(m_, 3)))
    data, p = harness_json([deck, "01-loop.html", "02-auto.html", "--out", os.path.join(root, "wordsheets")])
    rows = data if isinstance(data, list) else []
    check("A15 harness: the `words` title lands (no NEVER LANDS), and so does the auto title of a slide forced to `dir: up` — no finding on either",
          len(rows) == 2 and all(not r.get("findings") for r in rows), ([(r.get("file"), r.get("findings")) for r in rows], auto, (p.stdout + p.stderr)[-500:]))


# ── A6 · a hold before the point on an auto-planned slide ───────────────────────────────────
def _region(role, n, x, y, w, h, text, font=24):
    return {"role": role, "sel": f"#slide > :nth-child(1) > :nth-child({n})", "box": {"x": x, "y": y, "w": w, "h": h}, "text": text, "fontPx": font}


def _group(role, first, boxes, text="group"):
    sels = [f"#slide > :nth-child(2) > :nth-child({first + k})" for k in range(len(boxes))]
    bx = [{"x": b[0], "y": b[1], "w": b[2], "h": b[3]} for b in boxes]
    return {"role": role, "sel": sels, "n": len(sels), "boxes": bx, "text": text, "box": choreograph._union_box(bx)}


def _classified(regions, emphasis=None):
    flat = [r for r in regions if not isinstance(r["sel"], list)]
    return {"canvas": [1920, 1080], "template": "t", "regions": regions, "dark": False, "explicitEmphasis": emphasis, "loudest": None,
            "allText": [{"sel": r["sel"], "text": r["text"], "role": r["role"], "fontPx": r.get("fontPx", 0)} for r in flat]}


def _pack(personality="corporate", level="cinematic", budget=1600):
    return {"personality": personality, "level": level, "entranceBudgetMs": budget, "variety": "rotate",
            "allowedEffects": ["fade", "fade-up", "rise", "wipe-up", "words-mask", "lines-mask", "spring", "count-up", "grow-x", "lift", "settle"],
            "roleEffects": {"title": ["lines-mask"], "card": ["rise", "spring"], "text": ["fade-up"], "eyebrow": "fade", "subtitle": "fade",
                            "kpi": "count-up", "list-item": ["fade-up"]}}


def _hold(sp):
    beats, e = sp["beats"], (sp.get("emphasis") or {}).get("sel")
    point = next((b for b in beats if b["role"] == "emphasis"), None) or next((b for b in reversed(beats) if b["sel"] == e), None)
    if point is None:
        return None, None
    before = [b for b in beats if b is not point and b["at"] <= point["at"] + 1e-6]
    return point, round(point["at"] - max(b["at"] + choreograph._span(b) for b in before), 3)


def hold_plan_checks(check):
    sp_ = choreograph._span
    # the helper on a plan the fitter squeezed: the hold had become 0.12 s
    fresh = lambda: [{"id": "b1", "role": "title", "sel": "#t", "effect": "lines-mask", "at": 0.15, "dur": 0.35},
                     {"id": "b2", "role": "card", "sel": ["#a", "#b", "#c"], "n": 3, "effect": "rise", "at": 0.5, "dur": 0.5, "stagger": 0.2},
                     {"id": "b3", "role": "card", "sel": "#d", "effect": "rise", "at": 1.52, "dur": 0.45}]
    beats = fresh()
    got = choreograph.hold_before_point(beats, beats[2], 0.3, 2.0)
    by = {b["id"]: b for b in beats}
    check("A6 helper: a point squeezed to 0.12 s after the build gets 0.3 s of stillness back, inside the budget; the title keeps its time",
          got is not None and abs(got - 0.3) < 0.002 and by["b3"]["at"] + sp_(by["b3"]) <= 2.0 + 1e-6 and (by["b1"]["at"], by["b1"]["dur"]) == (0.15, 0.35),
          (got, beats))
    roomy = fresh()
    got2 = choreograph.hold_before_point(roomy, roomy[2], 0.4, 3.0)
    check("A6 helper: with room in the budget the point simply moves later; the build is untouched",
          abs(got2 - 0.4) < 0.002 and roomy[1]["at"] == 0.5 and roomy[1]["stagger"] == 0.2, (got2, roomy))
    # the planner: four cards and a closing line, the last card the point — on every budget the pack may set
    regions = [_region("eyebrow", 1, 80, 60, 300, 24, "Section"), _region("title", 2, 80, 100, 900, 80, "What the money buys", 64),
               _group("card", 1, [(80 + 440 * k, 300, 400, 420) for k in range(4)]), _region("text", 9, 80, 820, 900, 60, "A closing line")]
    rows = []
    for personality in ("corporate", "premium", "playful"):
        for level in ("cinematic", "auto"):
            for budget in (1200, 1600, 2400):
                cl = _classified(regions, emphasis=regions[2]["sel"][3])
                sp = choreograph.build_spec(cl, _pack(personality, level, budget), "07-s.html", "t", "h", slide_n=7)
                point, hold = _hold(sp)
                want = min(0.5, max(0.3, choreograph.PERSONALITIES[personality]["holdMs"] / 1000.0))
                rows.append((personality, level, budget, point and point["role"], hold, want, sp["total_ms"], sp["budget_ms"]))
    check("A6 planner: a slide whose point lands last keeps 0.3–0.5 s of stillness before it (the personality's hold), on every budget and level, within the budget",
          all(r[4] is not None and r[5] - 0.002 <= r[4] <= 0.5 + 0.002 and r[6] <= r[7] for r in rows), rows)
    # a counted focal number keeps its time (over by 2 s) and still gets its hold: the build before it is compressed
    k_regions = [_region("title", 1, 80, 100, 900, 80, "Playtests say yes", 64), _group("card", 1, [(80 + 600 * k, 300, 540, 300) for k in range(3)]),
                 _region("kpi", 9, 80, 700, 300, 120, "52 min", 120), _region("text", 10, 80, 860, 900, 60, "median session")]
    sp = choreograph.build_spec(_classified(k_regions, emphasis=k_regions[2]["sel"]), _pack(), "04-s.html", "t", "h", slide_n=4)
    point, hold = _hold(sp)
    check("A6 planner: a counted focal number that must be over by 2 s gets its hold before it too (the cards before it are compressed)",
          point and point["effect"] == "count-up" and hold is not None and hold >= 0.3 - 0.002 and point["at"] + point["dur"] <= choreograph.COUNT_BY_S + 1e-6,
          (hold, [(b["id"], b["role"], b["effect"], b["at"], b["dur"], b.get("stagger")) for b in sp["beats"]]))


# ── A16 · presenter steps inside a directed scene ────────────────────────────────────────────
def scene_step_plan_checks(check):
    t = {"id": "b1", "role": "title", "sel": "#t", "effect": "lines-mask", "at": 0.1, "dur": 0.4}
    sc = lambda ids, **kw: [dict({"id": i, "role": "scene", "sel": f"#{i}", "effect": "fade", "at": 0.2 + 0.3 * k, "dur": 0.3}, **kw.get(i, {})) for k, i in enumerate(ids)]
    emph = {"id": "d9", "role": "emphasis", "sel": "#d4", "effect": "focus-pull", "at": 2.0, "dur": 0.4}
    beats = [t] + sc(["d1", "d2", "d3", "d4"], d3={"step": True}) + [emph]
    by_mark = choreograph.scene_steps({}, beats)
    by_list = choreograph.scene_steps({"steps": ["d2", "d4"]}, [t] + sc(["d1", "d2", "d3", "d4"]) + [emph])
    one = choreograph.scene_steps({"steps": ["b1"]}, [t] + sc(["d1", "d2"]))         # a boundary before the first beat opens nothing
    many = choreograph.scene_steps({"steps": ["d1", "d2", "d3", "d4", "d5"]}, [t] + sc(["d1", "d2", "d3", "d4", "d5"]))
    check("A16 plan: `step: true` on a beat opens a step — step 1 is the title and every beat before it, the emphasis comes with the last step",
          by_mark == [["b1", "d1", "d2"], ["d3", "d4", "d9"]], by_mark)
    check("A16 plan: a flat `steps` list of beat ids marks the same boundaries; a mark on the first beat is no step; more than four steps is none",
          by_list == [["b1", "d1"], ["d2", "d3"], ["d4", "d9"]] and one is None and many is None, (by_list, one, many))


STEP_SL = {"01-intro.html": _h1("Why a second boat") + _p("The waiting is the cost."),
           "02-costs.html": _h1("Where the hours go")
           + "".join(f'<div class="c" style="position:absolute;left:{200 + 400 * k}px;top:320px;width:340px;height:220px;border:3px solid #333;border-radius:12px;'
                     f'font-size:32px;padding:20px;box-sizing:border-box">{w}</div>' for k, w in enumerate(["Air", "Crew", "Anchor", "Weather"]))}
STEP_SC = {"v": 1, "slides": {"02-costs.html": {"keep": ["title"], "beats": [
    {"id": "air", "effect": "fade-up", "sel": ".c:nth-of-type(1)", "at": 0.0, "dur": 0.4},
    {"id": "crew", "effect": "fade-up", "sel": ".c:nth-of-type(2)", "at": 0.3, "dur": 0.4},
    {"id": "anchor", "effect": "fade-up", "sel": ".c:nth-of-type(3)", "at": 0.6, "dur": 0.4, "step": True},
    {"id": "weather", "effect": "fade-up", "sel": ".c:nth-of-type(4)", "at": 0.9, "dur": 0.4}]}}}


def scene_step_browser_checks(check, root, pw):
    deck = os.path.join(root, "scenesteps")
    cho = build(deck, STEP_SL, STEP_SC, deck_motion={"steps": True})
    sp = spec_of(deck, "02-costs.html")
    check("A16 deck: the directed slide is stepped where the scene says — the title and two cards, then the other two",
          sp.get("scene") and sp.get("scene_steps") and sp.get("steps") == [["b1", "air", "crew"], ["anchor", "weather"]],
          (sp.get("steps"), sp.get("scene"), cho.stdout[-500:]))
    br, pg = launch(pw)
    try:
        op = "(sel) => [...document.querySelectorAll(sel)].map(e => Math.round(parseFloat(getComputedStyle(e).opacity) * 100) / 100)"
        pg.goto("file://" + os.path.join(deck, "02-costs.html") + "?step=1", wait_until="networkidle")
        pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
        pg.wait_for_timeout(200)
        s1 = pg.evaluate(op, ".c")
        pg.goto("file://" + os.path.join(deck, "02-costs.html") + "?step=2", wait_until="networkidle")
        pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
        pg.wait_for_timeout(200)
        s2 = pg.evaluate(op, ".c")
    finally:
        br.close()
    check("A16 frames: settled step 1 shows the first two cards and holds the other two back; step 2 shows all four",
          s1 == [1, 1, 0, 0] and s2 == [1, 1, 1, 1], (s1, s2))
    data, p = harness_json([deck, "02-costs.html", "--steps", "--out", os.path.join(root, "stepsheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("A16 harness: the stepped scene has no finding (each settled step judged)", r and not r.get("findings"), (p.stdout + p.stderr)[-700:])


# ── D1 · a card's content follows through ─────────────────────────────────────────────────────
def _card(x, head, body):
    return (f'<div style="position:absolute;left:{x}px;top:300px;width:480px;height:420px;border:2px solid #999;border-radius:16px;padding:32px;box-sizing:border-box">'
            f'<h3 style="margin:0 0 12px;font-size:36px">{head}</h3><p style="margin:0;font-size:24px">{body}</p></div>')


FT_SLIDES = {"01-pillars.html": _h1("Three pillars carry it") + _card(120, "Plan", "What we agree before we start.")
             + _card(720, "Build", "What the team ships every sprint.") + _card(1320, "Run", "What stays after we leave."),
             "02-end.html": _h1("Then it runs") + _p("Nothing else on this slide.")}
# (the auto planner sets followThrough on a card only where the pack's motion block says so — the house
#  pack does, game-studio does not; the scene asks for it, so the check holds on every pack)
FT_SCENE = {"v": 1, "slides": {"01-pillars.html": {"keep": [], "beats": [
    {"id": "t", "role": "title", "effect": "fade", "sel": "h1", "at": 0.0, "dur": 0.3},
    {"id": "cards", "role": "card", "effect": "fade-up", "sel": "#slide > div", "at": 0.0, "dur": 0.5, "stagger": 0.15, "followThrough": True}]}}}
FT_JS = """() => { const m = window.__imprimaturMotion, cards = [...document.querySelectorAll('#slide > div')];
  const b = m.spec.beats.find(x => x.followThrough);
  return {beat: b ? [b.id, b.role, b.effect] : null, kids: cards.map(c => [...c.children].map(k => gsap.getTweensOf(k).length)),
          cardsTw: cards.map(c => gsap.getTweensOf(c).length)}; }"""


def follow_browser_checks(check, root, pw):
    deck = os.path.join(root, "follow")
    build(deck, FT_SLIDES, FT_SCENE)
    br, pg = launch(pw)
    try:
        url = "file://" + os.path.join(deck, "01-pillars.html")
        pg.goto(url + "?t=0", wait_until="networkidle")
        pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
        got = pg.evaluate(FT_JS)
        # the head of the first card trails its card: just after the card sets off, the card is further in than its head
        b = pg.evaluate("window.__imprimaturMotion.spec.beats.find(x => x.followThrough)")
        t = round(float(b["at"]) + float(b["dur"]) * 0.45 + 0.02, 3) if b else 0.3
        pg.evaluate(f"window.__imprimaturMotion.seek({t})")
        op = pg.evaluate("() => { const c = document.querySelector('#slide > div'); return [parseFloat(getComputedStyle(c).opacity), parseFloat(getComputedStyle(c.children[0]).opacity), parseFloat(getComputedStyle(c.children[1]).opacity)]; }")
        pg.evaluate("window.__imprimaturMotion.toEnd()")
        pg.wait_for_timeout(100)
        end = pg.evaluate("[...document.querySelectorAll('#slide > div *')].map(e => e.getAttribute('style'))")
        pg.goto(url + "?static=1", wait_until="networkidle")
        static = pg.evaluate("[...document.querySelectorAll('#slide > div *')].map(e => e.getAttribute('style'))")
    finally:
        br.close()
    check("D1 runtime: a card beat planned with follow-through gives each card's head and body a tween of their own (the card no longer counts as their owner)",
          got.get("beat") and got["beat"][1] == "card" and all(all(n >= 1 for n in k) for k in got["kids"]), got)
    check("D1 frames: just after the card sets off its content trails it (the card more opaque than its head and body), and at the end every inline style is as authored",
          op[0] > op[1] + 0.05 and op[0] > op[2] + 0.05 and end == static, (op, end, static))
    data, p = harness_json([deck, "01-pillars.html", "--out", os.path.join(root, "followsheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("D1 harness: the card slide with follow-through has no finding", r and not r.get("findings"), (p.stdout + p.stderr)[-700:])


# ── D2 · the emphasised row label of a table lands without crossing the row below ─────────────
# Ostwick Water slide 09 on the minimalist pack's own comparison table: the emphasis on a row
# label (“Water savings start”) was planned last with a wipe-up that rises 8 px; the label's rule
# slid across the top of the cell below (“What we learn”), landed a second before, and the harness
# reported that cell as LANDS AT THE END. Rebuilt here from the pack template with the slide's rows.
_OW_HEAD = '<div class="pb-[14px] border-b border-out-ink{c}">{t}</div>'
_OW_CELL = '<div class="py-[18px] pr-[24px]{b} text-out-body-sm text-out-body">{t}</div>'
_OW_ROWS = [("Spend decided in January 2027", "£9.6 M", "£0.84 M"), ("Pipes chosen by", "age and material", "leaks heard on the pipe"),
            ("Water savings start", "April 2028, when the works finish", "April 2027, at the first repairs"),
            ("What we learn", "nothing new about where the water goes", "where 140 km actually leak"),
            ("Main risk", "the money goes into pipes that do not leak", "a 7-month delay on 12 km, if they do leak")]
OW_GRID = ('<div class="grid gap-0" style="grid-template-columns: 1fr 380px 380px;">\n'
           + _OW_HEAD.format(c="", t="") + _OW_HEAD.format(c=" text-out-label text-out-muted", t="Dig now") + _OW_HEAD.format(c=" text-out-label text-out-accent", t="Listen first") + "\n"
           + "\n".join("".join(_OW_CELL.format(b=" border-b border-out-rule" if k < len(_OW_ROWS) - 1 else "", t=t) for t in row) for k, row in enumerate(_OW_ROWS))
           + "\n    </div>")


def table_browser_checks(check, root, pw):
    pack = os.path.join(os.path.dirname(os.path.dirname(HERE)), "packs", "minimalist")
    if not os.path.isfile(os.path.join(pack, "templates", "12-comparison-table.html")):
        print("(D2: packs/minimalist not found — skipped)")
        return
    deck = os.path.join(root, "table")
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    env = dict(os.environ, DECK_DESIGN_SYSTEM=pack)
    subprocess.run([sys.executable, os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", "12-comparison-table", "--n", "1", "--slug", "dig",
                    "--force"], env=env, capture_output=True, text=True, timeout=120)
    path = os.path.join(deck, "01-dig.html")
    html = open(path, encoding="utf-8").read()
    a, b = html.index('<div class="grid gap-0"'), html.index("<!-- ── END BODY")
    html = html[:a] + OW_GRID + "\n\n  </div>\n\n  " + html[b:]
    open(path, "w", encoding="utf-8").write(html)
    label = "#slide > :nth-child(3) > :nth-child(1) > :nth-child(10)"         # “Water savings start”
    json.dump({"deck": "table", "design_system": pack, "motion": {"enabled": True},
               "slides": [{"n": 1, "file": "01-dig.html", "title": "dig", "status": "written", "template": "12-comparison-table", "visual": "none",
                           "motion": {"emphasis_sel": label}}]}, open(os.path.join(deck, "deck-state.json"), "w"))
    subprocess.run([sys.executable, os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=env, capture_output=True, text=True, timeout=300)
    cho = subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env, capture_output=True, text=True, timeout=300)
    sp = spec_of(deck, "01-dig.html")
    pt = next((x for x in sp.get("beats") or [] if x.get("sel") == label), {})
    check("D2 plan: the emphasised row label lands last, in place (dist 0) — its way in would cross the landed cell below",
          (sp.get("effects") or {}).get("emphasis") == "last" and sp["beats"][-1] is not None and sp["beats"][-1].get("sel") == label and pt.get("dist") == 0,
          ([(x["id"], x["role"], x["effect"], x.get("dist"), x["sel"] if isinstance(x["sel"], str) else len(x["sel"])) for x in sp.get("beats") or []], cho.stdout[-300:]))
    p = subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py"), deck, "01-dig.html", "--json", "--out", os.path.join(root, "tablesheets")],
                       env=env, capture_output=True, text=True, timeout=900)
    try:
        r = json.loads(p.stdout)[0]
    except (ValueError, IndexError):
        r = {}
    check("D2 harness: no cell of the table is reported landing at the end (“What we learn” was) — no finding",
          r and not r.get("findings"), (r.get("findings"), (p.stdout + p.stderr)[-500:]))


# ── D5 · text that moves sideways lands on whole device pixels ───────────────────────────────
SNAP_SLIDES = {"01-side.html": _h1("From the side, in one piece") + _p("A line that slides in from the left and settles crisp.", 320)
               + '<div id="bar" style="position:absolute;left:200px;top:600px;width:600px;height:24px;background:rgb(40,40,40)"></div>',
               "02-next.html": _h1("And the next slide") + _p("Nothing moves here.")}
SNAP_SCENE = {"v": 1, "slides": {"01-side.html": {"keep": ["title"], "beats": [
    {"id": "line", "effect": "fade-left", "sel": "p", "at": 0.2, "dur": 1.1, "dist": 37},
    {"id": "bar", "effect": "fade-left", "sel": "#bar", "at": 0.2, "dur": 1.1, "dist": 37}]}}}
X_JS = "(sel) => { const t = getComputedStyle(document.querySelector(sel)).transform; return t === 'none' ? 0 : new DOMMatrix(t).e; }"


def snap_browser_checks(check, root, pw):
    deck = os.path.join(root, "snapx")
    build(deck, SNAP_SLIDES, SNAP_SCENE)
    out = {}
    for dpr in (1, 2):
        br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = br.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=dpr)
        pg.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false})")
        try:
            url = "file://" + os.path.join(deck, "01-side.html")
            pg.goto(url + "?t=0", wait_until="networkidle")
            pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
            at = pg.evaluate("window.__imprimaturMotion.spec.beats.find(b => b.id === 'line').at")
            xs, bars, again = [], [], None
            for k in range(1, 23):
                pg.evaluate(f"window.__imprimaturMotion.seek({round(at + k * 0.05, 3)})")
                xs.append(pg.evaluate(X_JS, "p")); bars.append(pg.evaluate(X_JS, "#bar"))
            pg.evaluate(f"window.__imprimaturMotion.seek({round(at + 0.35, 3)})"); again = pg.evaluate(X_JS, "p")
            pg.evaluate("window.__imprimaturMotion.toEnd()"); pg.wait_for_timeout(80)
            end = pg.evaluate("document.querySelector('p').getAttribute('style')")
            out[dpr] = (xs, bars, again, end)
        finally:
            br.close()
    ok_grid = all(all(abs(x * dpr - round(x * dpr)) < 1e-3 for x in out[dpr][0]) for dpr in out)
    moving = all(any(abs(x) >= 1 for x in out[dpr][0]) for dpr in out)
    shape_free = any(abs(b * 2 - round(b * 2)) > 1e-3 for b in out[2][1])
    check("D5 frames: a line of text sliding in from the side sits on the device pixel grid at every frame (whole px at 1x, half px at 2x) and lands at 0; a shape beside it is not snapped",
          ok_grid and moving and shape_free and all(out[d][0][-1] == 0 for d in out), {d: (out[d][0], out[d][1][:6]) for d in out})
    check("D5 frames: a seek gives the same snapped x from any earlier time, and the end state is the authored style",
          all(abs(out[d][2] - out[d][0][6]) < 1e-6 for d in out) and all(out[d][3] == out[1][3] for d in out) and "transform" not in (out[1][3] or ""),
          {d: (out[d][2], out[d][0][6], out[d][3]) for d in out})
    data, p = harness_json([deck, "01-side.html", "--out", os.path.join(root, "snapsheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("D5 harness: the slide with a snapped sideways line has no finding", r and not r.get("findings"), (p.stdout + p.stderr)[-600:])


PLAN_PARTS = {"cut": cut_plan_checks, "hold-point": hold_plan_checks, "scene-steps": scene_step_plan_checks}
BROWSER_PARTS = {"cut": cut_browser_checks, "hold": hold_browser_checks, "spot": spot_browser_checks, "words": words_browser_checks, "scene-steps": scene_step_browser_checks, "follow": follow_browser_checks, "table": table_browser_checks, "snap": snap_browser_checks}


def run(check, no_browser=False, keep=None, only=None):
    """only: the part names to run (PLAN_PARTS / BROWSER_PARTS keys), None = all."""
    for k, fn in PLAN_PARTS.items():
        if not only or k in only:
            fn(check)
    if no_browser:
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("(story checks: playwright not installed — browser part skipped)")
        return
    root = keep or tempfile.mkdtemp(prefix="motion-story-")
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
