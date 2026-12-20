#!/usr/bin/env python3
"""motion_parts.py and two harness defaults (2026-12-19) — the parts of a drawing, judged.

From an owner's review of a deck every check had passed (seven comments, all motion). Pure checks,
no browser, on hand-made samples:

  group fade      six SVG parts that fade in together on a directed slide → GROUP FADE; the same
                  parts one by one, the same fade on an undirected slide with no recipe, parts a wipe
                  brought in → nothing
  series          six like capsules in a row landing together → SERIES AT ONCE; staggered 0.1 s
                  apart, unlike sizes, hairlines (a chart's gridlines) → nothing
  reading         a near-horizontal line painted from its right end → AGAINST READING; from its left
                  end, an arrowed connector, an elbow, a dashed rule → nothing; a wipe-down on a flat
                  bar → AGAINST READING
  grammar         stripes wiped on two slides and faded on a third → PART GRAMMAR; the same effect
                  everywhere → nothing
  split           SPLIT EXPOSURE at 12.5 ms: one or two fine samples under the line, three (the flagged whip) over it
  overlay         EMPTY CONTAINER skips a target OVERLAY_JS names (a decoration wash over words)

Browser (skipped with --no-browser, or offline — GSAP is a CDN script): a five-slide deck through
motion_harness.py — a six-pill glyph faded whole (GROUP FADE, SERIES AT ONCE) and built one by one
(nothing); a line drawn from its right end (AGAINST READING) and from its left (nothing); a gradient
wash laid over words before they arrive (no EMPTY CONTAINER) and the same box with a border (EMPTY
CONTAINER).

Usage:  python3 scripts/test_motion_parts.py [--no-browser]
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import motion_parts as P  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {str(detail)[:600]}" if detail and not ok else ""))


def _series(n_parts, shows, n=12, clip_before=False):
    """Samples every 0.05 s: part k is hidden until sample shows[k], whole from there. clip_before:
    hidden by a clip (opacity already 1) instead of by its opacity."""
    out = []
    for i in range(n):
        p = []
        for k in range(n_parts):
            on = i >= shows[k]
            p.append([1.0 if (on or clip_before) else 0.0, 1.0 if (on or not clip_before) else 0.0, 1.0, 100 + 40 * k, 500])
        out.append({"p": p, "r": {}})
    return out


def _facts(n_parts, w=20, h=80, tag="rect", hs=None):
    return [{"tag": tag, "cls": "", "parent": 7, "svg": True, "x": 90 + 40 * k, "y": 460, "w": w, "h": (hs or [h] * n_parts)[k],
             "sig": "rect rx10 h80", "owner": "pills", "effect": "fade", "role": "scene"} for k in range(n_parts)]


def pure():
    times = [round(0.05 * i, 2) for i in range(12)]
    rest_p = [[1.0, 1.0, 1.0, 100 + 40 * k, 500] for k in range(6)]
    unit = [{"id": "pills", "role": "scene", "effect": "fade", "tag": "g", "parts": list(range(6))}]
    whole = {"parts": _facts(6), "units": unit, "p": rest_p, "rev": {}}
    f, gram = P.part_findings(_series(6, [3] * 6), times, whole, directed=True)
    kinds = sorted(x["kind"] for x in f)
    check("group fade: six parts that fade in together on a directed slide → GROUP FADE, named once (the row inside it is not named again as SERIES AT ONCE)",
          kinds == ["GROUP FADE"] and gram == {"rect rx10 h80": {"fade": 6}}, (kinds, gram))
    f, _ = P.part_findings(_series(6, [2, 3, 4, 5, 6, 7]), times, whole, directed=True)
    check("group fade: the same parts one by one, 0.05 s apart → nothing", not f, f)
    f, _ = P.part_findings(_series(6, [3] * 6), times, whole, directed=False, recipe=None)
    check("group fade: an undirected slide with no recipe is not judged (the row still is: SERIES AT ONCE)",
          [x["kind"] for x in f] == ["SERIES AT ONCE"], f)
    f, _ = P.part_findings(_series(6, [3] * 6), times, whole, directed=False, recipe="process")
    check("group fade: a process recipe is judged without a scene", "GROUP FADE" in [x["kind"] for x in f], f)
    f, _ = P.part_findings(_series(6, [3] * 6, clip_before=True), times, whole, directed=True)
    check("group fade: parts a wipe brought in (hidden by a clip the sample before) → nothing", not f, f)
    f, _ = P.part_findings(_series(6, [3, 3, 3, 3, 3, 5]), times, whole, directed=False)
    check("series: five land together, the sixth 0.1 s later — still within 0.1 s → SERIES AT ONCE; 0.15 s → nothing",
          "SERIES AT ONCE" in [x["kind"] for x in f]
          and "SERIES AT ONCE" not in [x["kind"] for x in P.part_findings(_series(6, [3, 3, 3, 3, 3, 6]), times, whole)[0]], f)
    unlike = dict(whole, parts=_facts(6, hs=[80, 20, 80, 20, 80, 20]))
    unlike["parts"] = [dict(x, w=[20, 60, 20, 60, 20, 60][k]) for k, x in enumerate(unlike["parts"])]
    check("series: unlike sizes (neither the heights nor the widths agree) → no SERIES AT ONCE",
          "SERIES AT ONCE" not in [x["kind"] for x in P.part_findings(_series(6, [3] * 6), times, unlike)[0]])
    hair = dict(whole, parts=_facts(6, w=2, h=600, tag="line"))
    check("series / group fade: gridlines (2 px wide) are a frame's lines, not parts → nothing",
          not P.part_findings(_series(6, [3] * 6), times, hair, directed=True)[0])

    def rev(dx, dy, kind="dash", **kw):
        ser = [{"p": [], "r": {"4": [kind, s, dx, dy]}} for s in (0.0, 0.2, 0.5, 0.8, 1.0)]
        facts = dict({"tag": "line", "x": 100, "y": 300, "w": 1745, "h": 112, "ends": [1845, 300, 100, 412], "straight": 1.0,
                      "leaf": True, "marker": False, "dashed": False, "owner": "flare", "role": "scene", "effect": "draw"}, **kw)
        return P.against_reading(ser, {"4": facts}, lambda i: 0.05 * i)
    check("reading: a near-horizontal line painted from its right end → AGAINST READING",
          [x["kind"] for x in rev(600, -40)] == ["AGAINST READING"], rev(600, -40))
    check("reading: the same line painted from its left end → nothing", not rev(-600, 40))
    check("reading: an arrowed connector, an elbow (length 1.4 × chord), a dashed rule → nothing",
          not rev(600, -40, marker=True) and not rev(600, -40, straight=1.4) and not rev(600, -40, dashed=True))
    check("reading: a steep line falling to the right, drawn from its top → not judged (neither flat nor rising)",
          not rev(30, 300, w=60, h=400, ends=[100, 300, 160, 700]))
    check("reading: a wipe-down (painted above, unpainted below) on a bar 10× wider than tall → AGAINST READING",
          [x["kind"] for x in rev(0, -20, "clip", w=400, h=40, ends=None, tag="rect")] == ["AGAINST READING"])
    check("reading: a closed outline drawn round by its dash, a block of words revealed by a mask, a 30 px stub → nothing",
          not rev(600, -40, w=600, h=124, ends=None, tag="rect") and not rev(0, -20, "clip", w=400, h=70, ends=None, tag="span", text=True)
          and not rev(20, 0, w=30, h=2, ends=[130, 300, 100, 300]))
    check("reading: separate marks in one path (three gate ticks, `M … M … M …`) → nothing", not rev(600, -40, subpaths=3))
    leg_out = {"tag": "path", "x": 100, "y": 300, "w": 684, "h": 2, "ends": [100, 300, 784, 300], "straight": 1.0, "leaf": True}
    leg_back = {"tag": "path", "x": 100, "y": 400, "w": 684, "h": 102, "ends": [784, 300, 100, 402], "straight": 1.07, "leaf": True,
                "owner": "loop#2", "role": "scene", "effect": "draw"}
    ser = [{"p": [], "r": {"5": ["dash", s, 300, 40]}} for s in (0.2, 0.5, 0.8)]
    check("reading: the way back of a loop drawn leg after leg (it starts where the way out ends) → nothing; alone → AGAINST READING",
          not P.against_reading(ser, {"4": leg_out, "5": leg_back}, lambda i: 0.05 * i)
          and P.against_reading(ser, {"5": leg_back}, lambda i: 0.05 * i))
    check("reading: a wipe-down on a tall gate bar → nothing", not rev(0, -60, "clip", w=16, h=260, ends=None, tag="rect"))
    obj = dict(whole, parts=[dict(f, tag=["rect", "rect", "circle", "circle", "rect", "rect"][k], w=[56, 28, 24, 24, 12, 6][k], h=[30, 46, 24, 24, 8, 4][k])
                             for k, f in enumerate(_facts(6))])
    check("group fade: an icon of unlike parts (a vehicle: body, cab, wheels) arrives whole → no GROUP FADE",
          not [x for x in P.part_findings(_series(6, [3] * 6), times, obj, directed=True)[0] if x["kind"] == "GROUP FADE"])
    tok = dict(whole, units=[dict(unit[0], token=True)])
    ent = dict(whole, units=[dict(unit[0], effect="enter-from")])
    check("group fade: a travel's token, or a group that enters from off the canvas → no GROUP FADE",
          not [x for w_ in (tok, ent) for x in P.part_findings(_series(6, [3] * 6), times, w_, directed=True)[0] if x["kind"] == "GROUP FADE"])
    mixed = dict(whole, parts=[dict(f, sig=("rect rx10 h80" if k < 5 else "circle r4")) for k, f in enumerate(_facts(6))])
    check("grammar: parts brought by a beat that brings other kinds too (an icon) do not count toward the grammar",
          P.part_findings(_series(6, [3] * 6), times, mixed, directed=True)[1] == {}, P.part_findings(_series(6, [3] * 6), times, mixed, directed=True)[1])

    res = [{"file": "05.html", "parts_grammar": {"rect rx3 h6": {"wipe-right": 63}}},
           {"file": "06.html", "parts_grammar": {"rect rx3 h6": {"wipe-right": 8}, "rect rx11 h22": {"spring": 3}}},
           {"file": "09.html", "parts_grammar": {"rect rx3 h6": {"fade": 90}}},
           {"file": "10.html", "parts_grammar": {"rect rx11 h22": {"spring": 1}}}]
    g = P.part_grammar(res)
    check("grammar: stripes wiped on two slides and faded on a third → one PART GRAMMAR naming all three",
          len(g) == 1 and g[0]["kind"] == "PART GRAMMAR" and "09.html fade ×90" in g[0]["detail"], g)
    check("grammar: the same effect everywhere, or one part alone on a slide → nothing", not P.part_grammar(res[:2] + res[3:]))

    import motion_harness as H
    ts = [round(i * H.SPLIT_FINE, 4) for i in range(12)]
    two = [None] * 4 + [("a", "b")] * 2 + [None] * 6
    three = [None] * 4 + [("a", "b")] * 3 + [None] * 5
    four = [None] * 4 + [("a", "b")] * 4 + [None] * 4
    one = [None] * 4 + [("a", "b")] + [None] * 7
    r1, r2, r3, r4 = (H.longest_run(x, ts, H.SPLIT_FINE)[0] for x in (one, two, three, four))
    check("split: at 12.5 ms one or two fine samples (0.0125, 0.025 s: the whip the critic passed) are under the line, "
          "three (0.0375 s: the whip it flagged, X/Z 6→7) and four are over it",
          r1 < H.SPLIT_S - 1e-9 and r2 < H.SPLIT_S - 1e-9 and r3 >= H.SPLIT_S - 1e-9 and r4 >= H.SPLIT_S - 1e-9, (r1, r2, r3, r4, H.SPLIT_S))
    check("split: the fine windows run from one coarse step before a split run to one after",
          H.split_windows([0.0, 0.025, 0.05, 0.075, 0.1], [None, ("a", "b"), ("a", "b"), None, None], 0.025) == [(0.0, 0.075)])

    from PIL import Image, ImageDraw

    def frame(box, words):
        im = Image.new("RGB", (400, 300), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        if box:
            dr.rectangle((50, 50, 350, 250), fill=(200, 220, 255))
        if words:
            dr.rectangle((80, 120, 300, 160), fill=(20, 20, 20))
        return im
    tgt = [{"id": "wash", "role": "decor", "effect": "fade", "tag": "div", "x": 50, "y": 50, "w": 300, "h": 200, "at": 0.1}]
    text = {"1": {"t": "Alpha", "r": [[80, 120, 300, 160]]}}
    late = [frame(k >= 2, k >= 7) for k in range(12)]
    times = [round(0.05 * k, 2) for k in range(12)]
    plain = H.empty_containers(tgt, text, late, times, frame(True, True))
    over = H.empty_containers(tgt, text, late, times, frame(True, True), overlays={"wash": True})
    check("overlay: a wash over words that arrive 0.25 s later — a container → EMPTY CONTAINER; named an overlay → nothing",
          [x["kind"] for x in plain] == ["EMPTY CONTAINER"] and not over, (plain, over))


# ── the browser fixture ──────────────────────────────────────────────────────────────────────
PILLS = ''.join(f'<rect x="{10 + 84 * k}" y="10" width="72" height="22" rx="11" fill="#eee" stroke="#333" stroke-width="2"/>' for k in range(6))
GLYPH = f'<svg id="g" viewBox="0 0 520 44" width="1040" height="88" style="position:absolute;left:200px;top:400px">{PILLS}</svg>'
TITLE = '<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">{t}</h1>'
LINE = ('<svg id="s" viewBox="0 0 1600 300" width="1600" height="300" style="position:absolute;left:160px;top:400px">'
        '<line id="l" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#222" stroke-width="4"/></svg>')
WORDS = '<p id="w" style="position:absolute;left:260px;top:480px;margin:0;font-size:40px">Words under the box</p>'
BOX = '<div id="o" style="position:absolute;left:200px;top:420px;width:900px;height:200px;{paint}"></div>'


def build(deck):
    import shutil
    import test_motion_harness as T
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(T.choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    title = lambda t: {"id": "t", "role": "title", "sel": "h1", "effect": "fade", "at": 0.0, "dur": 0.3}
    scene = {"scene": "parts-fixture"}
    T.write_slide(deck, "01-glyph-whole.html", TITLE.format(t="Six rules, one fade") + GLYPH,
                  [title(0), dict(T.fade("#g", 0.4, 0.3), role="scene")], extra=scene)
    T.write_slide(deck, "02-glyph-built.html", TITLE.format(t="Six rules, one by one") + GLYPH,
                  [title(0), dict(T.fade("#g rect", 0.4, 0.25), sel=[f"#g rect:nth-of-type({k + 1})" for k in range(6)], role="scene", effect="spring", stagger=0.12, n=6, **{"from": "start"})], extra=scene)
    T.write_slide(deck, "03-line-back.html", TITLE.format(t="Drawn from the right") + LINE.format(x1=1500, y1=40, x2=100, y2=260),
                  [title(0), {"id": "l", "role": "scene", "sel": "#l", "effect": "draw", "at": 0.4, "dur": 0.8}], extra=scene)
    T.write_slide(deck, "04-line-read.html", TITLE.format(t="Drawn from the left") + LINE.format(x1=100, y1=260, x2=1500, y2=40),
                  [title(0), {"id": "l", "role": "scene", "sel": "#l", "effect": "draw", "at": 0.4, "dur": 0.8}], extra=scene)
    wash = "background-image:linear-gradient(90deg,rgba(0,0,0,.15),rgba(0,0,0,0))"
    T.write_slide(deck, "05-wash.html", TITLE.format(t="A wash over words") + BOX.format(paint=wash) + WORDS,
                  [title(0), dict(T.fade("#o", 0.3, 0.2), role="scene"), dict(T.fade("#w", 1.0, 0.3), role="scene")], extra=scene)
    T.write_slide(deck, "06-boxed.html", TITLE.format(t="A box round words") + BOX.format(paint="border:4px solid #333") + WORDS,
                  [title(0), dict(T.fade("#o", 0.3, 0.2), role="scene"), dict(T.fade("#w", 1.0, 0.3), role="scene")], extra=scene)
    return deck


def browser():
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("playwright not installed — browser checks skipped")
        return
    with tempfile.TemporaryDirectory() as tmp:
        deck = build(os.path.join(tmp, "deck"))
        p = subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py"), deck, "--json", "--out", os.path.join(tmp, "sheets")],
                           capture_output=True, text=True, timeout=900)
        try:
            res = {r["file"]: r for r in json.loads(p.stdout)}
        except ValueError:
            check("harness --json parses", False, (p.stdout + p.stderr)[-800:])
            return
        errs = [r.get("error") for r in res.values() if r.get("error")]
        if errs and any("gsap" in str(e).lower() for e in errs):
            print(f"(browser checks skipped: {errs[0]} — offline?)")
            return
        kinds = {f: sorted({x["kind"] for x in r.get("findings") or []}) for f, r in res.items()}
        check("browser: a six-pill glyph faded whole on a directed slide → GROUP FADE, named once (no SERIES AT ONCE for the same pills)",
              kinds.get("01-glyph-whole.html") == ["GROUP FADE"], kinds)
        mine = {"GROUP FADE", "SERIES AT ONCE", "AGAINST READING", "EMPTY CONTAINER"}
        check("browser: the same pills springing in one by one → none of the parts findings",
              not mine & set(kinds.get("02-glyph-built.html", [])), kinds)
        check("browser: a rising line drawn from its right end → AGAINST READING", "AGAINST READING" in kinds.get("03-line-back.html", []), kinds)
        check("browser: the same line drawn from its left end → nothing", not mine & set(kinds.get("04-line-read.html", [])), kinds)
        check("browser: a gradient wash laid over words before they arrive → no EMPTY CONTAINER",
              "EMPTY CONTAINER" not in kinds.get("05-wash.html", []), kinds)
        check("browser: the same box with a border (it draws round the words) → EMPTY CONTAINER",
              "EMPTY CONTAINER" in kinds.get("06-boxed.html", []), kinds)
        g = res.get("01-glyph-whole.html", {}).get("parts_grammar") or {}
        check("browser: the pills' signature is recorded for the deck's grammar", g.get("rect rx11 h22") == {"fade": 6}, g)


def main():
    pure()
    if "--no-browser" not in sys.argv:
        browser()
    print(f"{sum(RESULTS)}/{len(RESULTS)} checks passed")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
