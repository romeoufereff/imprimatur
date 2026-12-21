#!/usr/bin/env python3
"""Morphs, the explain grammar and the drawn annotation mark (improvements wave 2b, 2026-12-18).

    python3 scripts/test_motion_morph.py [--no-browser] [--keep DIR] [--only PART,…]

Plain-HTML decks built by assemble_deck.py + choreograph.py (test_motion_story's builder), played
in Chromium and measured with motion_harness.py.

  H8  morph-box       a box becomes another: on one slide (the state before authored hidden) and
                      across a cut (a carried pair marked data-carry-morph, or a scene's morph-box
                      with `carry`): clip-path inset + translate, never a scale; the end state is the
                      static DOM; time-pure; the harness has no finding (slide and cut).
  A9  resize          an unmarked carried picture, shape, chart frame or card that changes size: the
                      planner's rules (a line of text at another size still refused), every frame
                      of the cut both ways (clip, no transform on any node, starts on the old box,
                      ends exactly on the new one by 0.75 s, the two layouts cross-fade, the one
                      handed over at the cut first), time-pure, and the harness's swap pixels.
  H9  morph           a keyed two-state morph (data-k): matched SVG shapes interpolate their geometry,
                      a path whose commands match is interpolated, text translates only, a growing
                      HTML box opens by a clip; unmatched parts fade out first, new ones in last;
                      the DOM ends as `to`; time-pure; no harness finding.
  H10 explain         the recipe expands to write → copy-to → write → circumscribe, one presenter
                      step per stage; a line is written by a clip, a translate-only copy hands over
                      to its counterpart, an accent outline is drawn and taken off; time-pure; the
                      end state is static; no harness finding, plain or stepped.
  H12 mark            annotate_marks.py draws a tapered, seeded outline round one word into the
                      slide once (a pack's opt-in), in the pack's accent; byte-identical on a re-run;
                      the third mark of a deck and a two-word mark are refused; choreograph traces it
                      after its line has landed; the static DOM has the mark; no harness finding.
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
from test_motion_story import build, spec_of, harness_json, cut_rows, launch, _h1  # noqa: E402

SLIDE_HTML = "() => document.getElementById('slide').outerHTML"
# the slide at the timeline's end, before the restore: what the runtime added is still in the DOM (it goes with the
# restore) and must be off show; the rest must already be the static slide
# (the elements a beat owns: another beat's own restore — a split title — comes with the completion)
END_HTML = """(sels) => { const live = [...document.querySelectorAll('[data-motion-morph], [data-motion-copy], [data-motion-outline]')];
  return [sels.map(s => (document.querySelector(s) || {}).outerHTML), live.every(e => getComputedStyle(e).visibility === 'hidden' || getComputedStyle(e).display === 'none')]; }"""
PARTS_HTML = "(sels) => sels.map(s => (document.querySelector(s) || {}).outerHTML)"
# every element's transform scale, multiplied down from #slide, where it holds text: [max |scale − 1|]
TEXT_SCALE_MAX = """() => { const root = document.getElementById('slide'); let worst = 0;
  const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
  while ((n = tw.nextNode())) { if (!n.textContent.trim()) continue; let m = new DOMMatrix();
    for (let e = n.parentElement; e && e !== root; e = e.parentElement) { const t = getComputedStyle(e).transform; if (t && t !== 'none') m = new DOMMatrix(t).multiply(m); }
    worst = Math.max(worst, Math.abs(Math.hypot(m.a, m.b) - 1), Math.abs(Math.hypot(m.c, m.d) - 1)); }
  return worst; }"""


def open_slide(pw, path, query=""):
    br, pg = launch(pw)
    pg.goto("file://" + path + query, wait_until="networkidle")
    pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
    return br, pg


def static_html(pw, path, parts=None):
    br, pg = launch(pw)
    try:
        pg.goto("file://" + path + "?static=1", wait_until="networkidle")
        return (pg.evaluate(SLIDE_HTML), pg.evaluate(PARTS_HTML, parts or []))
    finally:
        br.close()


# ── H8 · morph-box ────────────────────────────────────────────────────────────────────────────
_CHIP = ('<div id="chip" style="position:absolute;left:200px;top:420px;width:240px;height:84px;border-radius:42px;background:rgb(32,64,196);'
         'color:rgb(255,255,255);font-size:34px;line-height:84px;text-align:center;visibility:hidden">Q3 risk</div>')
_CARD = ('<div id="card" style="position:absolute;left:760px;top:300px;width:900px;height:460px;border-radius:14px;background:rgb(32,64,196);'
         'color:rgb(255,255,255);font-size:36px;line-height:1.35;padding:48px;box-sizing:border-box">Q3 risk: two suppliers carry 70 % of the volume, '
         'and both renew in the same quarter.</div>')
BOX_SLIDES = {"01-box.html": _h1("One risk, opened up") + _CHIP + _CARD,
              "02-shown.html": _h1("A state before that is on show") + _CHIP.replace(";visibility:hidden", "") + _CARD}
BOX_SCENE = {"v": 1, "slides": {
    "01-box.html": {"keep": ["title"], "beats": [{"id": "grow", "effect": "morph-box", "from": "#chip", "to": "#card", "at": 0.1, "dur": 0.8, "hold": 0.4}]},
    "02-shown.html": {"keep": ["title"], "beats": [{"id": "grow", "effect": "morph-box", "from": "#chip", "to": "#card", "at": 0.1, "dur": 0.8}]}}}


def _el(i, path, box, paints=True, text="", font="f", fpx=30.0, morph=False, bg="rgb(32, 64, 196)", radius=0.0):
    return {"id": i, "path": path, "tag": "div", "hasText": bool(text), "lines": 1, "text": text, "box": box,
            "textBox": dict(box, h=40) if text else None, "fontPx": fpx, "font": font, "lineHeight": "40px", "color": "rgb(0, 0, 0)",
            "paints": paints, "inline": False, "scale": [1, 1], "rot": 0, "shown": True, "morph": morph, "bg": bg, "radius": radius}


def morph_box_plan_checks(check):
    small, big = {"x": 200, "y": 420, "w": 240, "h": 84}, {"x": 760, "y": 300, "w": 900, "h": 460}
    _h, _t, ref, _n = choreograph.carry_moves([_el("k", [3], small, text="Q3", paints=False)], [_el("k", [3], big, text="Q3 risk: two suppliers", paints=False)])
    check("H8 plan: a line of text whose box changes size is still refused without a morph mark (text is never scaled; a painted box resizes since A9)",
          not _h and ref and ref[0]["reason"] in ("words", "box-size"), ref)
    here, there, ref, notes = choreograph.carry_moves([_el("k", [3], small, text="Q3", morph=True, radius=42)], [_el("k", [4], big, text="Q3 risk: two suppliers")])
    mv = (here or [{}])[0]
    check("H8 plan: marked data-carry-morph (either side), the pair morphs: border boxes, radii and the two fills in the move, mirrored for going back",
          not ref and mv.get("morph", {}).get("a") == [200, 420, 240, 84] and mv["morph"]["b"] == [760, 300, 900, 460] and mv["morph"]["r"] == [42, 0]
          and (mv["dx"], mv["dy"]) == (-560.0, 120.0) and there[0]["morph"]["a"] == [760, 300, 900, 460] and there[0]["morph"]["r"] == [0, 42]
          and "morphs 240×84 → 900×460" in notes[0], (here, there, notes))
    here, _t, ref, _n = choreograph.carry_moves([_el("k", [3], small)], [_el("k", [4], big)], morph={"k"})
    check("H8 plan: a scene's morph-box with `carry` (the id passed in) morphs the pair too", bool(here and here[0].get("morph")) and not ref, (here, ref))
    here, _t, ref, _n = choreograph.carry_moves([_el("k", [3], small, paints=False, text="Q3", morph=True)], [_el("k", [4], big)])
    check("H8 plan: a morph needs a box that paints on both sides — a bare line of text is refused (`morph`), never resized",
          not here and ref and ref[0]["reason"] == "morph" and "morph" in choreograph.CARRY_REASONS, ref)
    beat = {"effect": "morph-box", "from": "#chip", "to": "#card"}
    check("H8 plan: on one slide the state before must be authored hidden — refused by name when it is on show; `carry` is no beat of the slide",
          choreograph.morph_refusal(beat, {"#chip"}) is None and "hidden" in (choreograph.morph_refusal(beat, set()) or "")
          and choreograph.morph_sources({"beats": [beat, {"effect": "morph-box", "carry": "k"}]}) == ["#chip"]
          and choreograph.morph_carries({"beats": [beat, {"effect": "morph-box", "carry": "k"}]}) == ["k"],
          (choreograph.morph_refusal(beat, set()),))


def resize_plan_checks(check):
    """A9: an image, a shape, a chart frame or a card that changes size is carried unmarked; a line of text is not."""
    small, big = {"x": 1500.4, "y": 760.6, "w": 240, "h": 160}, {"x": 120.2, "y": 180.0, "w": 1100, "h": 620}
    img = lambda i, p, b: dict(_el(i, p, b, paints=False), tag="img", graphic=True)
    here, there, ref, notes = choreograph.carry_moves([img("pic", [5], small)], [img("pic", [2], big)])
    mv = (here or [{}])[0]
    check("A9 plan: an image whose box grows is carried unmarked as a resize — border boxes, whole-pixel offset from the painted places, cross-fade, mirrored back",
          not ref and (mv.get("morph") or {}).get("cross") is True and mv["morph"]["a"] == [1500.4, 760.6, 240, 160] and mv["morph"]["b"] == [120.2, 180.0, 1100, 620]
          and (mv["dx"], mv["dy"]) == (1380.0, 581.0) and there[0]["morph"]["a"] == mv["morph"]["b"] and there[0]["morph"]["cross"] is True
          and (there[0]["dx"], there[0]["dy"]) == (-1380.0, -581.0) and mv.get("size") == [1100, 620] and there[0].get("size") == [240, 160]
          and "resizes 240×160 → 1100×620" in (notes or [""])[0], (here, there, ref, notes))
    check("A9 plan: a resize is capped like any carried move (at rest by CARRY_SETTLE_S after the key press), the same both ways",
          mv.get("moveS") == choreograph.CARRY_MOVE_MAX_S == there[0].get("moveS") and choreograph.CARRY_CUT_S + mv["moveS"] <= choreograph.CARRY_SETTLE_S + 1e-9,
          (mv.get("moveS"), there[0].get("moveS")))
    near = {"x": 1450, "y": 760, "w": 300, "h": 200}
    h2, _t, _r, _n = choreograph.carry_moves([img("pic", [5], small)], [img("pic", [5], near)])
    check("A9 plan: a short resize takes the carry's own time (carry_move_s: H4 distance scaling under the cap)",
          h2 and h2[0]["moveS"] == choreograph.carry_move_s(h2[0]["dx"], h2[0]["dy"]) <= choreograph.CARRY_MOVE_MAX_S, h2)
    card_a, card_b = _el("c", [4], small, text="Q3 risk"), _el("c", [4], big, text="Q3 risk: two suppliers carry 70 % of the volume")
    h3, _t, r3, _n = choreograph.carry_moves([card_a], [card_b])
    chart = lambda b, w: dict(_el("ch", [6], b, paints=False, text=w), tag="div", graphic=True)
    h4, _t, r4, _n = choreograph.carry_moves([chart(big, "0 10 20 Q1 Q2")], [chart(small, "0 10 20 Q1 Q2 Q3")])
    check("A9 plan: a card (a box that paints) and a chart frame (it draws: an <svg> inside) resize though their words are laid out anew",
          not r3 and h3[0]["morph"]["cross"] and not r4 and h4[0]["morph"]["cross"] and h4[0]["morph"]["a"][2] == 1100, (h3, r3, h4, r4))
    t_a, t_b = _el("t", [3], small, text="Q3 risk", paints=False, fpx=40), _el("t", [3], big, text="Q3 risk", paints=False, fpx=96)
    h5, _t, r5, _n = choreograph.carry_moves([t_a], [t_b])
    check("A9 plan: a line of text whose font size differs is still refused by name (`font-size`: text is never scaled)",
          not h5 and r5 and r5[0]["reason"] == "font-size" and "40 → 96 px" in r5[0]["detail"] and "never scaled" in choreograph.CARRY_REASONS["font-size"], r5)
    rot = dict(img("pic", [5], small), scale=[1.2, 1.2])
    h6, _t, r6, _n = choreograph.carry_moves([rot], [img("pic", [2], big)])
    two_a = [img("pic", [5], small), dict(card_a, id="c")]
    h7, _t, r7, _n = choreograph.carry_moves(two_a, [img("pic", [2], big), dict(card_b, id="c")])
    check("A9 plan: a scaled ancestor is refused (`transform`); two resizes in one cut — the second is refused (`cap`)",
          not h6 and r6[0]["reason"] == "transform" and len(h7) == 1 and [x["reason"] for x in r7] == ["cap"], (r6, h7, r7))


def morph_box_browser_checks(check, root, pw):
    deck = os.path.join(root, "box")
    cho = build(deck, BOX_SLIDES, BOX_SCENE)
    sp = spec_of(deck, "01-box.html")
    b = next((x for x in sp.get("beats") or [] if x.get("id") == "grow"), {})
    check("H8 plan: the scene's morph-box is a beat on `to` with its state before as `src`; the scene lasts show + hold + change",
          b.get("effect") == "morph-box" and isinstance(b.get("sel"), str) and isinstance(b.get("src"), str) and b["sel"] != b["src"]
          and abs(sp.get("total_ms", 0) / 1000.0 - (b["at"] + 0.3 + 0.4 + 0.8)) < 0.02, (b, sp.get("total_ms"), cho.stdout[-400:]))
    check("H8 plan: a morph-box whose state before is on show at rest is refused by name (the slide keeps its auto plan)",
          "02-shown.html: director scene — beat grow `morph-box` refused" in cho.stdout
          and not any(x.get("effect") == "morph-box" for x in spec_of(deck, "02-shown.html").get("beats") or []), cho.stdout[-600:])
    path = os.path.join(deck, "01-box.html")
    want, want_parts = static_html(pw, path, ["#chip", "#card"])
    br, pg = open_slide(pw, path, "?t=0")
    try:
        at, dur = b["at"], b["dur"]
        m0 = at + 0.3 + 0.4
        probe = """() => { const sh = document.querySelector('[data-motion-morph]'), c = document.getElementById('card'), a = document.getElementById('chip');
          const cs = sh ? getComputedStyle(sh) : null, m = cs && cs.transform !== 'none' ? new DOMMatrix(cs.transform) : new DOMMatrix();
          return { shell: cs ? [cs.visibility, cs.clipPath, cs.backgroundColor, m.a, m.d, m.e, m.f] : null, card: getComputedStyle(c).opacity,
                   chip: [getComputedStyle(a).visibility, getComputedStyle(a).opacity] }; }"""
        frames = {}
        for t in (round(at + 0.5, 3), round(m0 + dur * 0.1, 3), round(m0 + dur * 0.45, 3), round(m0 + dur * 0.9, 3)):
            pg.evaluate(f"window.__imprimaturMotion.seek({t})")
            frames[t] = (pg.evaluate(probe), pg.evaluate(TEXT_SCALE_MAX))
        ts = sorted(frames)
        pg.evaluate(f"window.__imprimaturMotion.seek({ts[2]})")
        again = pg.evaluate(probe)
        pg.evaluate(f"window.__imprimaturMotion.seek({ts[0]})")
        back = pg.evaluate(probe)
        pg.evaluate("window.__imprimaturMotion.seek(window.__imprimaturMotion.tl.duration())")
        at_end = pg.evaluate(END_HTML, ["#chip", "#card"])
        pg.evaluate("window.__imprimaturMotion.toEnd()")
        pg.wait_for_timeout(80)
        left = pg.evaluate(SLIDE_HTML)
    finally:
        br.close()
    f0, f1, f2, f3 = (frames[t][0] for t in ts)
    check("H8 frames: the state before shows and rests while the card waits (card at opacity 0, no box yet)",
          f0["chip"] == ["visible", "1"] and f0["card"] == "0" and (f0["shell"] or [None])[0] == "hidden", f0)
    mid = f2["shell"] or [None] * 7
    check("H8 frames: mid-change one box travels and resizes by clip-path inset (round r) + translate — no scale anywhere, no text scaled",
          mid[0] == "visible" and "inset(" in (mid[1] or "") and "round" in (mid[1] or "") and mid[3] == 1 and mid[4] == 1
          and (mid[5] != 0 or mid[6] != 0) and all(frames[t][1] < 1e-6 for t in ts), {t: frames[t] for t in ts})
    check("H8 frames: the box fills in over the state before (A goes under it), and the card is shown under the box as it opens",
          f1["chip"][0] == "visible" and f2["chip"][0] == "hidden" and f3["card"] == "1" and f3["shell"][0] == "visible", (f1, f2, f3))
    check("H8 frames: time-pure — the same second seeked from later and from earlier gives the same frame", again == f2 and back == f0, (again, f2, back, f0))
    check("H8 end state: at the timeline's end and after leaving, #slide is the static slide byte for byte (no box, authored styles)",
          at_end[0] == want_parts and at_end[1] and left == want and "data-motion-morph" not in left, (at_end[0][-300:], at_end[1], left[-300:], want[-300:]))
    data, p = harness_json([deck, "01-box.html", "--out", os.path.join(root, "boxsheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("H8 harness: the morph-box slide has no finding (no MOVES AFTER LANDING, NEVER LANDS, NEVER ANIMATED for the hidden state, TEXT SCALED)",
          r and not r.get("error") and not r.get("findings"), (r.get("findings"), (p.stdout + p.stderr)[-600:]))


CUT_BOX = {"01-chip.html": _h1("Where the risk sits") + _CHIP.replace(";visibility:hidden", "").replace('id="chip"', 'id="chip" data-carry="risk" data-carry-morph'),
           "02-card.html": _h1("What the risk is") + _CARD.replace('id="card"', 'id="card" data-carry="risk"')}
CUT_ASK = {"01-chip.html": CUT_BOX["01-chip.html"].replace(" data-carry-morph", ""), "02-card.html": CUT_BOX["02-card.html"]}
CUT_ASK_SCENE = {"v": 1, "slides": {"02-card.html": {"keep": ["title"], "beats": [{"id": "m", "effect": "morph-box", "carry": "risk"}]}}}


def carry_morph_browser_checks(check, root, pw):
    deck = os.path.join(root, "boxcut")
    cho = build(deck, CUT_BOX)
    s1, s2 = spec_of(deck, "01-chip.html"), spec_of(deck, "02-card.html")
    mv = ((s2.get("carry") or {}).get("move") or [{}])[0]
    check("H8 carry: a pair marked data-carry-morph is carried across the cut though its box changes size (the carry cut, a morph move both ways)",
          s2.get("transition_in") == "carry" and mv.get("morph", {}).get("b") and ((s1.get("carryNext") or {}).get("move") or [{}])[0].get("morph")
          and not s2.get("carry_refused") and "morphs 240×84 → 900×460" in cho.stdout, (s2.get("carry"), s2.get("carry_refused"), cho.stdout[-500:]))
    br, pg = launch(pw)
    try:
        pg.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
        pg.wait_for_function("!!window.__imprimaturViewer", timeout=20000)
        pg.wait_for_timeout(600)
        plan = pg.evaluate("window.__imprimaturViewer.hold(1)")
        stage_of = {fr.frame_element().evaluate("e => e.parentElement.id"): fr for fr in pg.frames if fr is not pg.main_frame}
        boxes = """() => [...document.querySelectorAll('[data-motion-morph]')].map(e => { const c = getComputedStyle(e), m = c.transform === 'none' ? new DOMMatrix() : new DOMMatrix(c.transform);
              return [c.visibility, c.clipPath, m.a, m.d]; })"""
        seen = []
        for t in range(0, int(plan["ms"]) + 1400, 100):
            pg.evaluate("t => window.__imprimaturViewer.seek(t)", t)
            seen += [x for fr in stage_of.values() for x in fr.evaluate(boxes)]
        pg.evaluate("window.__imprimaturViewer.release()")
    finally:
        br.close()
    shown = [x for x in seen if x[0] == "visible"]
    check("H8 carry: in the viewer the arriving slide's traveller is the box — clipped, translated, never scaled — and it is gone at rest",
          plan.get("type") == "carry" and shown and all(x[2] == 1 and x[3] == 1 and "inset(" in x[1] for x in shown) and seen[-1][0] == "hidden" if seen else False,
          (plan.get("type"), seen[:4], seen[-2:]))
    data, p = harness_json([deck, "--cuts", "1-2", "--out", os.path.join(root, "boxcutsheets")])
    rows = cut_rows(data or {})
    carried = [c for r in rows for c in (r.get("carried") or [])]
    check("H8 carry harness: the morph cut, forward and back, has no finding; the box does not jump at the swap (its border box continues)",
          len(rows) == 2 and all(not r.get("findings") for r in rows) and carried and all(c.get("morph") and (c.get("box_jump_px") or 0) < 2 for c in carried),
          ([(r.get("cut"), r.get("findings"), r.get("carried")) for r in rows], (p.stdout + p.stderr)[-600:]))
    data, p = harness_json([deck, "02-card.html", "--out", os.path.join(root, "boxcutslide")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("H8 carry harness: the arriving slide alone has no finding", r and not r.get("findings"), (r.get("findings"), (p.stdout + p.stderr)[-400:]))
    deck2 = os.path.join(root, "boxask")
    cho2 = build(deck2, CUT_ASK, CUT_ASK_SCENE)
    s2b = spec_of(deck2, "02-card.html")
    mv2 = ((s2b.get("carry") or {}).get("move") or [{}])[0]
    check("H8 carry: unmarked, the same pair morphs because the arriving slide's scene asks `morph-box` with `carry` (and the beat is no beat of the slide)",
          bool(mv2.get("morph")) and not any(x.get("effect") == "morph-box" for x in s2b.get("beats") or []), (s2b.get("carry"), cho2.stdout[-400:]))
    deck3 = os.path.join(root, "boxrefused")
    cho3 = build(deck3, CUT_ASK)
    mv3 = ((spec_of(deck3, "02-card.html").get("carry") or {}).get("move") or [{}])[0]
    check("A9 carry: unmarked and unasked, the painted chip is no line of text — it resizes into the card (a cross-fading morph, capped), and said",
          (mv3.get("morph") or {}).get("cross") is True and 0 < mv3.get("moveS", 0) <= choreograph.CARRY_MOVE_MAX_S and "`risk` resizes 240×84 → 900×460" in cho3.stdout,
          (mv3, cho3.stdout[-400:]))


# ── A9 · a carried picture that changes size ─────────────────────────────────────────────────
# A drawn picture (an <svg>, no words) small on slide 1 and large on slide 2. On slide 1 its frame
# comes from a style rule that only slide 1 has: the layout handed over at the cut must carry it.
_PIC = ('<svg data-carry="pic" {cls}viewBox="0 0 300 200" preserveAspectRatio="none" style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
        'display:block;background:rgb(236,240,248){extra}"><rect x="20" y="120" width="60" height="60" fill="rgb(32,64,196)"/>'
        '<rect x="120" y="70" width="60" height="110" fill="rgb(32,64,196)"/><rect x="220" y="20" width="60" height="160" fill="rgb(200,80,40)"/></svg>')
CUT_PIC = {"01-small.html": _h1("One reading, in the corner") + '<style>#slide .pic-frame{border:6px solid rgb(32,64,196);border-radius:16px;box-sizing:border-box}</style>'
                            + _PIC.format(cls='class="pic-frame" ', x=1480.4, y=700.6, w=300, h=200, extra=""),
           "02-large.html": _h1("The same reading, the whole story", top=60) + _PIC.format(cls="", x=200, y=240, w=1200, h=720, extra=";border-radius:4px")}
RESIZE_PROBE = """() => { const sl = document.getElementById('slide'), sh = document.querySelector('[data-motion-cross]'), el = sl.querySelector('[data-carry="pic"]');
  const sr = sl.getBoundingClientRect(), er = el.getBoundingClientRect(), out = { el: [er.left - sr.left, er.top - sr.top, er.width, er.height], hidden: getComputedStyle(el).visibility === 'hidden' };
  if (!sh || getComputedStyle(sh).visibility !== 'visible') return out;
  const cs = getComputedStyle(sh), b = sh.getBoundingClientRect(), q = (/^inset\\(([-\\d.]+)px ([-\\d.]+)px ([-\\d.]+)px ([-\\d.]+)px/.exec(cs.clipPath) || [0, 0, 0, 0, 0]).slice(1).map(parseFloat);
  let tf = 0; [sh, ...sh.querySelectorAll('*')].forEach(n => { const c = getComputedStyle(n); if ((c.transform && c.transform !== 'none' && !(n instanceof SVGElement)) || (c.scale && c.scale !== 'none')) tf++; });
  out.win = [b.left - sr.left + q[3], b.top - sr.top + q[0], b.width - q[1] - q[3], b.height - q[0] - q[2]]; out.tf = tf; out.round = /round/.test(cs.clipPath);
  out.layers = [...sh.children].map(c => [c.getAttribute('data-motion-layer'), parseFloat(getComputedStyle(c).opacity)]);
  return out; }"""


def carry_resize_browser_checks(check, root, pw):
    deck = os.path.join(root, "resize")
    cho = build(deck, CUT_PIC)
    s1, s2 = spec_of(deck, "01-small.html"), spec_of(deck, "02-large.html")
    mv = ((s2.get("carry") or {}).get("move") or [{}])[0]
    back = ((s1.get("carryNext") or {}).get("move") or [{}])[0]
    check("A9 carry: an unmarked picture that grows is carried as a resize both ways (the carry cut; capped move; said in the run)",
          s2.get("transition_in") == "carry" and (mv.get("morph") or {}).get("cross") and (back.get("morph") or {}).get("cross")
          and mv.get("moveS", 9) <= choreograph.CARRY_MOVE_MAX_S and "`pic` resizes 300×200 → 1200×720" in cho.stdout, (mv, back, cho.stdout[-500:]))
    runs = {}
    br, pg = launch(pw)
    try:
        pg.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
        pg.wait_for_function("!!window.__imprimaturViewer", timeout=20000)
        pg.wait_for_timeout(600)
        for a, b in ((0, 1), (1, 0)):
            pg.evaluate(f"window.__imprimaturViewer.rest({a})")
            plan = pg.evaluate(f"window.__imprimaturViewer.hold({b})")
            fr = {f.frame_element().evaluate("e => e.parentElement.id"): f for f in pg.frames if f is not pg.main_frame}[plan["inStage"]]
            seen = []
            for t in [x * 1000.0 / 60 for x in range(0, 109)]:         # every frame of the first 1.8 s after the key press
                pg.evaluate("t => window.__imprimaturViewer.seek(t)", t)
                seen.append((t, fr.evaluate(RESIZE_PROBE)))
            pg.evaluate("t => window.__imprimaturViewer.seek(t)", 400.0)
            again = fr.evaluate(RESIZE_PROBE)
            pg.evaluate("window.__imprimaturViewer.release()")
            pg.wait_for_timeout(300)
            runs[(a, b)] = (plan, seen, again, dict(seen)[400.0] if 400.0 in dict(seen) else None)
    finally:
        br.close()
    for (a, b), (plan, seen, again, _x) in runs.items():
        shown = [(t, r) for t, r in seen if r.get("win")]
        last_t, last = shown[-1] if shown else (None, {})
        rest_t = next((t for t, r in shown if all(abs(r["win"][i] - last["win"][i]) < 0.01 for i in range(4))), None)
        first = shown[0][1] if shown else {}
        src = CUT_PIC["01-small.html" if a == 0 else "02-large.html"]
        start = [1480.4, 700.6, 300, 200] if a == 0 else [200, 240, 1200, 720]
        d = "forward" if b > a else "back"
        check(f"A9 frames ({d}): the traveller starts on the old box, is clipped (round r) while it moves and never transformed or scaled — no node in it at any frame",
              plan.get("type") == "carry" and shown and all(abs(first["win"][i] - start[i]) < 0.02 for i in range(4))
              and all(r["tf"] == 0 for _t, r in shown) and all(r["round"] for _t, r in shown if r["win"] not in (first["win"], last["win"])),
              (plan.get("type"), first, [r.get("tf") for _t, r in shown][:5], src[:0]))
        check(f"A9 frames ({d}): it ends exactly on the arriving element (Δ < 0.01 px), at rest by 0.75 s after the key press, then hands over "
              "once the element's own beats have landed (element shown, traveller gone)",
              last and all(abs(last["win"][i] - last["el"][i]) < 0.01 for i in range(4)) and rest_t is not None and rest_t <= 750 + 1e-6
              and not seen[-1][1].get("win") and not seen[-1][1]["hidden"] and all(r["hidden"] for _t, r in shown),
              (rest_t, last, seen[-1][1]))
        check(f"A9 frames ({d}): the two layouts cross-fade — the one handed over at the cut (not a re-layout of this slide's) at full strength first, this slide's at the end",
              first.get("layers") == [["left", 1.0], ["here", 0.0]] and last.get("layers") == [["left", 0.0], ["here", 1.0]], (first.get("layers"), last.get("layers")))
        check(f"A9 frames ({d}): time-pure — 400 ms seeked again after the whole second is the same frame", again == dict(seen).get(400.0), (again, dict(seen).get(400.0)))
    data, p = harness_json([deck, "--cuts", "1-2", "--out", os.path.join(root, "resizesheets")])
    rows = cut_rows(data or {})
    carried = [c for r in rows for c in (r.get("carried") or [])]
    check("A9 carry harness: forward and back, no finding; the box does not jump and its pixels do not pop at the swap (the layout handed over is the old one)",
          len(rows) == 2 and all(not r.get("findings") for r in rows) and len(carried) == 2
          and all(c.get("cross") and (c.get("box_jump_px") or 0) < 1 and c.get("swap_mae") is not None and c["swap_mae"] < 0.5 for c in carried),
          ([(r.get("cut"), r.get("findings"), r.get("carried")) for r in rows], (p.stdout + p.stderr)[-600:]))


# ── H9 · keyed two-state morph ───────────────────────────────────────────────────────────────
_SVG = ('<svg id="{id}" width="1200" height="420" viewBox="0 0 1200 420" style="position:absolute;left:200px;top:240px;overflow:visible{vis}">{body}</svg>')
EQ_A = ('<rect data-k="box" x="20" y="40" width="200" height="120" rx="8" fill="rgb(32,64,196)"/>'
        '<text data-k="x" x="300" y="130" font-size="64" fill="rgb(20,20,20)">x</text>'
        '<text data-k="plus" x="380" y="130" font-size="64" fill="rgb(20,20,20)">+</text>'
        '<path data-k="line" d="M20 300 L400 300" stroke="rgb(20,20,20)" stroke-width="6" fill="none"/>')
EQ_B = ('<rect data-k="box" x="500" y="60" width="400" height="200" rx="20" fill="rgb(200,80,40)"/>'
        '<text data-k="x" x="700" y="360" font-size="64" fill="rgb(20,20,20)">x</text>'
        '<text data-k="eq" x="780" y="360" font-size="64" fill="rgb(20,20,20)">=</text>'
        '<path data-k="line" d="M100 390 L1100 390" stroke="rgb(20,20,20)" stroke-width="6" fill="none"/>')
_ROW = ('<div id="{id}" style="position:absolute;left:200px;top:740px;width:1400px;height:200px{vis}">{body}</div>')
ROW_A = ('<div data-k="bar" style="position:absolute;left:0;top:0;width:200px;height:60px;border-radius:6px;background:rgb(32,64,196)"></div>'
         '<div data-k="lbl" style="position:absolute;left:0;top:90px;font-size:32px;line-height:40px">Revenue</div>')
ROW_B = ('<div data-k="bar" style="position:absolute;left:300px;top:0;width:700px;height:60px;border-radius:6px;background:rgb(32,64,196)"></div>'
         '<div data-k="lbl" style="position:absolute;left:600px;top:90px;font-size:32px;line-height:40px">Revenue</div>'
         '<div data-k="n" style="position:absolute;left:1040px;top:8px;font-size:36px;line-height:44px">+12 %</div>')
KEY_SLIDES = {"01-eq.html": _h1("The same terms, one step on") + _SVG.format(id="eqA", vis=";visibility:hidden", body=EQ_A) + _SVG.format(id="eqB", vis="", body=EQ_B)
              + _ROW.format(id="rowA", vis=";visibility:hidden", body=ROW_A) + _ROW.format(id="rowB", vis="", body=ROW_B)}
KEY_SCENE = {"v": 1, "slides": {"01-eq.html": {"keep": ["title"], "beats": [
    {"id": "eq", "effect": "morph", "sel": "#eqA", "to": "#eqB", "at": 0.1, "dur": 1.0, "hold": 0.4},
    {"id": "row", "effect": "morph", "sel": "#rowA", "to": "#rowB", "at": 0.1, "dur": 1.0, "hold": 0.4},
    {"id": "bad", "effect": "morph", "sel": "#eqB", "to": "#eqA", "at": 0.1},
    {"id": "badph", "effect": "morph", "sel": "#rowA", "to": "#rowB", "phases": [0.5, 0.8, 0.2, 0.6]}]}}}
KEY_PROBE = """() => { const q = s => document.querySelector(s), cs = e => getComputedStyle(e), shown = e => { let o = 1; for (let n = e; n && n.nodeType === 1; n = n.parentElement) o *= parseFloat(cs(n).opacity); return cs(e).visibility === 'hidden' ? 0 : Math.round(o * 1000) / 1000; };
  const rect = q('#eqB [data-k=box]'), tx = q('#eqB [data-k=x]'), bar = q('#rowB [data-k=bar]'), lbl = q('#rowB [data-k=lbl]');
  return { rect: [+rect.getAttribute('x'), +rect.getAttribute('width'), cs(rect).fill, shown(rect)], x: [tx.getAttribute('transform'), shown(tx)],
           plus: shown(q('#eqA [data-k=plus]')), eq: shown(q('#eqB [data-k=eq]')), line: [q('#eqB [data-k=line]').getAttribute('d'), shown(q('#eqB [data-k=line]'))],
           bar: [cs(bar).clipPath, cs(bar).transform, shown(bar)], lbl: [cs(lbl).transform, shown(lbl)], n: shown(q('#rowB [data-k=n]')),
           aBox: shown(q('#eqA [data-k=box]')), b: cs(q('#eqB')).visibility }; }"""


def key_plan_checks(check):
    ok = {"effect": "morph", "sel": "#a", "to": "#b"}
    check("H9 plan: a keyed morph needs `sel` and `to`, its state before authored hidden, and phases that make sense — each refused by name",
          choreograph.morph_refusal(ok, {"#a"}) is None and "hidden" in (choreograph.morph_refusal(ok, set()) or "")
          and "phases" in (choreograph.morph_refusal(dict(ok, phases=[0.5, 0.8, 0.2, 0.6]), {"#a"}) or "")
          and choreograph.morph_refusal(dict(ok, phases=[0.35, 0.2, 0.8, 0.65]), {"#a"}) is None
          and "`sel`" in (choreograph.morph_refusal({"effect": "morph", "to": "#b"}, {"#a"}) or "")
          and choreograph.morph_sources({"beats": [ok]}) == ["#a"], choreograph.morph_refusal(ok, set()))


def key_browser_checks(check, root, pw):
    deck = os.path.join(root, "keyed")
    cho = build(deck, KEY_SLIDES, KEY_SCENE)
    sp = spec_of(deck, "01-eq.html")
    eq = next((x for x in sp.get("beats") or [] if x.get("id") == "eq"), {})
    check("H9 plan: the morph is a beat on `to` (the DOM ends as it) with the state before as `src`; the refused beats are named",
          eq.get("effect") == "morph" and isinstance(eq.get("src"), str) and eq["sel"] != eq["src"]
          and "beat bad `morph` refused" in cho.stdout and "beat badph `morph` refused" in cho.stdout
          and [x.get("id") for x in sp.get("beats") or [] if x.get("effect") == "morph"] == ["eq", "row"], (sp.get("beats"), cho.stdout[-600:]))
    path = os.path.join(deck, "01-eq.html")
    parts = ["#eqA", "#eqB", "#rowA", "#rowB"]
    _want, want_parts = static_html(pw, path, parts)
    br, pg = open_slide(pw, path, "?t=0")
    try:
        m0, dur = eq["at"] + 0.3 + 0.4, 1.0
        fr = {}
        for u in (-0.3, 0.1, 0.3, 0.5, 0.7, 0.9):
            t = round(m0 + u * dur, 3) if u >= 0 else round(eq["at"] + 0.4, 3)
            pg.evaluate(f"window.__imprimaturMotion.seek({t})")
            fr[u] = (pg.evaluate(KEY_PROBE), pg.evaluate(TEXT_SCALE_MAX))
        pg.evaluate(f"window.__imprimaturMotion.seek({round(m0 + 0.3 * dur, 3)})")
        again = pg.evaluate(KEY_PROBE)
        pg.evaluate("window.__imprimaturMotion.seek(window.__imprimaturMotion.tl.duration())")
        at_end = pg.evaluate(END_HTML, parts)
        pg.evaluate("window.__imprimaturMotion.toEnd()")
        pg.wait_for_timeout(80)
        left = pg.evaluate(PARTS_HTML, parts)
    finally:
        br.close()
    f = {u: fr[u][0] for u in fr}
    check("H9 frames: before the change the state before is on show and the state after is not",
          f[-0.3]["aBox"] == 1 and f[-0.3]["b"] == "hidden" and f[-0.3]["eq"] == 0, f[-0.3])
    check("H9 frames: A's unmatched part fades out first (gone by 0.35), B's new parts only from 0.65 (SVG and HTML)",
          0 < f[0.1]["plus"] < 1 and f[0.5]["plus"] == 0 and f[0.5]["eq"] == 0 and f[0.5]["n"] == 0 and f[0.7]["eq"] > 0 and f[0.9]["n"] > 0, f)
    r1, r5, r9 = f[0.1]["rect"], f[0.5]["rect"], f[0.9]["rect"]
    check("H9 frames: a matched SVG shape moves and resizes by its own attributes (x, width between the states, fill mixed from the two parts' colours)",
          r1[0] <= 30 and 30 < r5[0] < 490 and 30 < r9[0] <= 500 and 200 < r5[1] < 400 and r5[2] not in ("rgb(32, 64, 196)", "rgb(200, 80, 40)") and r5[3] == 1, (r1, r5, r9))
    l5 = f[0.5]["line"][0] or ""
    check("H9 frames: a path whose commands match number for number is interpolated (M100…/M20… → in between)",
          l5.startswith("M") and l5 not in ("M20 300 L400 300", "M100 390 L1100 390") and f[0.5]["line"][1] == 1, f[0.5]["line"])
    check("H9 frames: matched text translates only (an SVG transform that is a translate; an HTML transform with no scale); no text is scaled at any sample",
          (f[0.5]["x"][0] or "").startswith("translate(") and f[0.5]["x"][1] == 1 and all(fr[u][1] < 1e-6 for u in fr)
          and f[0.5]["lbl"][0].startswith("matrix(1, 0, 0, 1,"), (f[0.5]["x"], f[0.5]["lbl"], [fr[u][1] for u in fr]))
    check("H9 frames: a matched HTML box that grows (no text) opens by a clip as it travels — never a scale",
          "inset(" in (f[0.5]["bar"][0] or "") and f[0.5]["bar"][1].startswith("matrix(1, 0, 0, 1,") and f[0.5]["bar"][2] == 1, f[0.5]["bar"])
    check("H9 frames: time-pure — 0.3 of the change seeked again after later frames is the same frame", again == f[0.3], (again, f[0.3]))
    check("H9 end state: at the timeline's end and after leaving, both states are their static selves (the DOM is `to`, the state before hidden)",
          at_end[0] == want_parts and at_end[1] and left == want_parts, (at_end[0], want_parts))
    data, p = harness_json([deck, "01-eq.html", "--out", os.path.join(root, "keysheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("H9 harness: the keyed morph slide has no finding", r and not r.get("error") and not r.get("findings"), (r.get("findings"), (p.stdout + p.stderr)[-600:]))


# ── H10 · the explain grammar ────────────────────────────────────────────────────────────────
_LINE = '<p id="{id}" style="position:absolute;left:200px;top:{top}px;margin:0;font-size:56px;line-height:72px">{body}</p>'
EX_SLIDES = {"01-explain.html": _h1("Three apples a basket, two baskets")
             + _LINE.format(id="t1", top=300, body='2 × <span class="x" style="display:inline-block">baskets</span> = 6 apples')
             # (a line built over several steps gives each term its own box — a flex row — so a settled step shows whole terms)
             + _LINE.format(id="t2", top=460, body='<span class="x">baskets</span><span class="r">= 3 apples each</span>').replace("margin:0;", "margin:0;display:flex;gap:16px;")}
# (a four-step slide costs three extra presses: the deck's step budget needs six slides for it)
EX_SLIDES.update({f"0{k}-more.html": _h1(f"And then part {k}") for k in range(2, 7)})
EX_SCENE = {"v": 1, "slides": {"01-explain.html": {"keep": ["title"], "beats": [
    {"id": "ex", "effect": "explain", "at": 0.1, "steps": [{"write": "#t1"}, {"copyTo": ["#t1 .x", "#t2 .x"]}, {"write": "#t2 .r"},
                                                          {"circumscribe": "#t2 .r", "off": True}]},
    {"id": "no", "effect": "explain", "steps": [{"circumscribe": "#t2 .r", "off": False}]}]}}}
EX_PROBE = """() => { const q = s => document.querySelector(s), cs = e => getComputedStyle(e);
  const cp = [...document.querySelectorAll('[data-motion-copy]')][0], ol = [...document.querySelectorAll('[data-motion-outline]')][0];
  return { t1: cs(q('#t1')).clipPath, x2: cs(q('#t2 .x')).opacity, r: cs(q('#t2 .r')).clipPath,
           copy: cp ? [cs(cp).visibility, parseFloat(cp.style.left), parseFloat(cp.style.top), cs(cp).fontSize] : null,
           outline: ol ? [cs(ol).visibility, cs(ol.firstChild).stroke, parseFloat(cs(ol.firstChild).strokeDashoffset)] : null }; }"""


def explain_plan_checks(check):
    sc, ref = choreograph.expand_recipes(EX_SCENE["slides"]["01-explain.html"])
    bs = sc["beats"]
    check("H10 plan: `explain` expands into one beat per stage — write, copy-to (src → sel), write, circumscribe — end to end with a 0.3 s gap; "
          "every stage after the first opens a presenter step",
          [b["effect"] for b in bs] == ["write", "copy-to", "write", "circumscribe"] and [b["id"] for b in bs] == ["ex-1", "ex-2", "ex-3", "ex-4"]
          and bs[1]["src"] == "#t1 .x" and bs[1]["sel"] == "#t2 .x" and [bool(b.get("step")) for b in bs] == [False, True, True, True]
          and abs(bs[1]["at"] - (0.1 + 0.8 + 0.3)) < 1e-6 and bs[3]["off"] is True, bs)
    check("H10 plan: an outline that stays (`off: false`) is refused by name — it would not be in the static slide",
          ref and ref[0][0] == "no" and "in the slide itself" in ref[0][2], ref)
    _s, bad = choreograph.expand_recipes({"beats": [{"id": "z", "effect": "explain", "steps": [{"write": "#a", "copyTo": ["#a", "#b"]}]},
                                                    {"id": "y", "effect": "explain", "steps": [{"copyTo": "#a"}]}]})
    check("H10 plan: a stage with two verbs, or a copyTo that is not [from, to], is refused by name", [b[0] for b in bad] == ["z", "y"], bad)


def explain_browser_checks(check, root, pw):
    import ds_config
    deck = os.path.join(root, "explain")
    cho = build(deck, EX_SLIDES, EX_SCENE, deck_motion={"steps": True})
    sp = spec_of(deck, "01-explain.html")
    st = sp.get("steps") or []
    accent = ds_config.load().color("accent")
    check("H10 deck: one presenter step per stage (the title tier with the first), and the outline in the pack's accent",
          len(st) == 4 and "ex-1" in st[0] and st[1:] == [["ex-2"], ["ex-3"], ["ex-4"]] and sp.get("accent") == accent
          and "beat no `explain` refused" in cho.stdout, (st, sp.get("accent"), accent, cho.stdout[-500:]))
    bt = {b["id"]: b for b in sp.get("beats") or []}
    path = os.path.join(deck, "01-explain.html")
    _w, want = static_html(pw, path, ["#t1", "#t2"])
    br, pg = open_slide(pw, path, "?t=0")
    try:
        fr = {}
        for k, share in (("w", 0.5), ("c", 0.4), ("c2", 0.95), ("o", 0.3), ("o2", 0.85)):
            b = bt["ex-1" if k == "w" else "ex-2" if k.startswith("c") else "ex-4"]
            t = round(b["at"] + share * b["dur"], 3)
            pg.evaluate(f"window.__imprimaturMotion.seek({t})")
            fr[k] = (pg.evaluate(EX_PROBE), pg.evaluate(TEXT_SCALE_MAX))
        pg.evaluate(f"window.__imprimaturMotion.seek({round(bt['ex-2']['at'] + 0.4 * bt['ex-2']['dur'], 3)})")
        again = pg.evaluate(EX_PROBE)
        pg.evaluate("window.__imprimaturMotion.seek(window.__imprimaturMotion.tl.duration())")
        at_end = pg.evaluate(END_HTML, ["#t1", "#t2"])
        pg.evaluate("window.__imprimaturMotion.toEnd()")
        pg.wait_for_timeout(80)
        left = pg.evaluate(PARTS_HTML, ["#t1", "#t2"])
    finally:
        br.close()
    f = {k: v[0] for k, v in fr.items()}
    check("H10 frames: write uncovers the line by a polygon clip (no scale anywhere at any sample)",
          (f["w"]["t1"] or "").startswith("polygon(") and all(v[1] < 1e-6 for v in fr.values()), (f["w"], [v[1] for v in fr.values()]))
    c, c2 = f["c"]["copy"] or [None] * 4, f["c2"]["copy"] or [None] * 4
    check("H10 frames: copy-to — a copy at its own size travels while the counterpart waits, then hands over (the copy gone, the counterpart shown)",
          c[0] == "visible" and c[3] == "56px" and f["c"]["x2"] == "0" and c2[0] == "hidden" and f["c2"]["x2"] == "1", (f["c"], f["c2"]))
    o, o2 = f["o"]["outline"] or [None] * 3, f["o2"]["outline"] or [None] * 3
    check("H10 frames: circumscribe draws an outline in the pack's accent round the element, then draws it off",
          o[0] == "visible" and o2[0] == "visible" and o[2] > 0 and o2[2] < 0 and _rgb(accent) == o[1], (o, o2, accent))
    check("H10 frames: time-pure — the copy in flight seeked again is the same frame", again == f["c"], (again, f["c"]))
    check("H10 end state: at the timeline's end and after leaving, both lines are their static selves; no copy or outline on show",
          at_end[0] == want and at_end[1] and left == want, (at_end, want))
    br, pg = launch(pw)
    try:
        op = "() => [getComputedStyle(document.querySelector('#t2 .x')).opacity, getComputedStyle(document.querySelector('#t2 .r')).clipPath]"
        seen = []
        for k in (2, 3):
            pg.goto("file://" + path + f"?step={k}", wait_until="networkidle")
            pg.wait_for_function("!!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=20000)
            pg.wait_for_timeout(200)
            seen.append(pg.evaluate(op))
    finally:
        br.close()
    check("H10 steps: settled step 2 has the copied term in place and the rest of the line not yet written; step 3 has it written",
          seen[0][0] == "1" and seen[0][1] != "none" and seen[1][1] == "none", seen)
    for args, name in (([deck, "01-explain.html"], "plain"), ([deck, "01-explain.html", "--steps"], "stepped")):
        data, p = harness_json(args + ["--out", os.path.join(root, "exsheets-" + name)])
        r = (data or [{}])[0] if isinstance(data, list) else {}
        check(f"H10 harness ({name}): the explain slide has no finding", r and not r.get("error") and not r.get("findings"), (r.get("findings"), (p.stdout + p.stderr)[-500:]))


# ── H12 · a drawn annotation mark ─────────────────────────────────────────────────────────────
MARK_SLIDES = {"01-mark.html": _h1("The fleet charges twice a night")
               + '<p id="l1" style="position:absolute;left:200px;top:340px;width:1400px;margin:0;font-size:48px;line-height:64px">Every tractor parks <span data-annotate="underline">twice</span> before dawn.</p>'
               + '<p id="l2" style="position:absolute;left:200px;top:520px;width:1400px;margin:0;font-size:48px;line-height:64px">The bay holds <span data-annotate="circle">six</span> at once.</p>',
               "02-more.html": _h1("And three is too many")
               + '<p style="position:absolute;left:200px;top:340px;margin:0;font-size:48px">A <span data-annotate="bracket">third</span> mark is refused.</p>'
               + '<p style="position:absolute;left:200px;top:520px;margin:0;font-size:48px">Not <span data-annotate="underline">two words</span> either.</p>'}


def mark_plan_checks(check):
    import annotate_marks as am
    box = {"x": 400, "y": 340, "w": 160, "h": 60}
    g1, g2 = am.mark_geometry("underline", box, 48, am.seed_of("01-mark.html", 0, "underline", "twice")), am.mark_geometry("underline", box, 48, am.seed_of("01-mark.html", 0, "underline", "twice"))
    g3 = am.mark_geometry("underline", box, 48, am.seed_of("01-mark.html", 1, "underline", "twice"))
    svg = am.mark_svg("01-mark-1", 0, "underline", g1, "rgb(1, 2, 3)")
    widths = [((l[0] - r[0]) ** 2 + (l[1] - r[1]) ** 2) ** 0.5 for l, r in zip(g1["outline"][:32], g1["outline"][32:][::-1])]
    check("H12 plan: a mark is fixed by its seed — the same slide, place, kind and word give the same mark byte for byte; another place, another wobble",
          am.mark_svg("x", 0, "underline", g1, "rgb(1, 2, 3)") == am.mark_svg("x", 0, "underline", g2, "rgb(1, 2, 3)") and g1["spine"] != g3["spine"], g1["spine"][:2])
    check("H12 plan: the mark is a tapered outline (thin at both ends, full in the middle) seen through its spine's mask, about 1–2 KB",
          widths[0] < 0.4 * max(widths) and widths[-1] < 0.4 * max(widths) and "data-mark-spine" in svg and 'mask="url(#imprimatur-mark-01-mark-1)"' in svg
          and 600 < len(svg) < 2600, (round(widths[0], 2), round(max(widths), 2), len(svg)))
    check("H12 plan: one word on one line, a known kind — anything else is refused by name",
          am.refusal({"kind": "underline", "text": "twice", "lines": 1}) is None and "one word" in am.refusal({"kind": "underline", "text": "two words", "lines": 1})
          and "ONE line" in am.refusal({"kind": "circle", "text": "word", "lines": 2}) and am.refusal({"kind": "zigzag", "text": "w", "lines": 1}))
    html = '<html><body><div id="slide" class="x"><div>a</div><div><div>b</div></div>\n</div><div>after</div></body></html>'
    once = am.write_marks(html, [svg])
    check("H12 plan: the mark is written as the last child of #slide, and writing again replaces it (never a second copy)",
          once.index(svg) < once.index("<div>after</div>") and once.index(svg) > once.index("<div>b</div>") and am.write_marks(once, [svg]) == once
          and am.write_marks(once, []) == html.replace("\n</div><div>after", "\n</div><div>after"), once)
    spec = {"beats": [{"id": "b1", "role": "title", "effect": "fade", "sel": "#slide > :nth-child(1)", "at": 0, "dur": 0.4},
                      {"id": "b2", "role": "text", "effect": "fade-up", "sel": ["#slide > :nth-child(2)", "#slide > :nth-child(3)"], "at": 0.3, "dur": 0.4, "stagger": 0.2, "n": 2},
                      {"id": "b3", "role": "image", "effect": "fade", "sel": "#slide > :nth-child(4)", "at": 0.5, "dur": 0.4}], "total_ms": 1000}
    out = choreograph.plan_marks(spec, [{"id": "01-mark-1", "svg": "#slide > :nth-child(4)", "ink": "#slide > :nth-child(4) > :nth-child(2)",
                                         "word": "#slide > :nth-child(3) > :nth-child(1)"}])
    mk = out["beats"][-1]
    check("H12 plan: the mark is traced after the line holding its word has landed (that member's own end + 0.1 s, 0.3 s), and the mark's own auto beat is dropped",
          mk["effect"] == "trace" and abs(mk["at"] - (0.3 + 0.2 + 0.4 + 0.1)) < 1e-6 and mk["dur"] == 0.3 and not any(b["id"] == "b3" for b in out["beats"])
          and out["total_ms"] >= 1300, out["beats"])


def mark_browser_checks(check, root, pw):
    import ds_config
    src = ds_config.load()
    pack = os.path.join(root, "pack-drawn")
    shutil.copytree(src.root, pack, dirs_exist_ok=True)
    pj = os.path.join(pack, "design-system.json")
    d = json.load(open(pj, encoding="utf-8"))
    d.setdefault("motion", {})["annotation"] = "drawn"
    json.dump(d, open(pj, "w", encoding="utf-8"), indent=1)
    deck = os.path.join(root, "marks")
    env = {"DECK_DESIGN_SYSTEM": pack}
    run_ = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "annotate_marks.py"), "--deck-dir", deck] + list(a),
                                     env=dict(os.environ, **env), capture_output=True, text=True, timeout=300)
    # the clean half on a copy of the pack with no opt-in (a pack may ship one: game-studio does)
    pack_clean = os.path.join(root, "pack-clean")
    shutil.copytree(src.root, pack_clean, dirs_exist_ok=True)
    pc = os.path.join(pack_clean, "design-system.json")
    dc = json.load(open(pc, encoding="utf-8"))
    (dc.get("motion") or {}).pop("annotation", None)
    json.dump(dc, open(pc, "w", encoding="utf-8"), indent=1)
    env_clean = {"DECK_DESIGN_SYSTEM": pack_clean}
    clean = os.path.join(root, "marks-clean")
    build(clean, MARK_SLIDES, env=env_clean)
    rc = subprocess.run([sys.executable, os.path.join(HERE, "annotate_marks.py"), "--deck-dir", clean], env=dict(os.environ, **env_clean),
                        capture_output=True, text=True, timeout=300)
    check("H12 opt-in: a pack without motion.annotation \"drawn\" keeps the clean stroke — nothing is drawn, and the run says so",
          rc.returncode == 0 and "keeps the clean stroke" in rc.stdout and "data-mark" not in open(os.path.join(clean, "01-mark.html")).read(), rc.stdout + rc.stderr)
    build(deck, MARK_SLIDES, env=env)
    r1 = run_()
    first = {f: open(os.path.join(deck, f), encoding="utf-8").read() for f in MARK_SLIDES}
    r2 = run_()
    again = {f: open(os.path.join(deck, f), encoding="utf-8").read() for f in MARK_SLIDES}
    check("H12 build: two marks are drawn into slide 1 (the deck's limit); the third is refused by name, and so is a mark on two words",
          r1.returncode == 1 and first["01-mark.html"].count("<svg data-mark=") == 2 and "data-mark" not in first["02-more.html"]
          and "at most 2" in r1.stdout and "not one word" in r1.stdout, r1.stdout + r1.stderr)
    check("H12 build: drawing again changes nothing, byte for byte (a fixed seed; the old marks are replaced, never doubled)",
          again == first and "wrote 0 slide(s)" in r2.stdout, r2.stdout)
    accent = ds_config.load(pack).color("accent")
    check("H12 build: the ink is the pack's accent", accent and f'fill="{accent}"' in first["01-mark.html"], accent)
    cho = subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=dict(os.environ, **env), capture_output=True, text=True, timeout=300)
    sp = spec_of(deck, "01-mark.html")
    marks = [b for b in sp.get("beats") or [] if str(b.get("id", "")).startswith("mark-")]
    check("H12 plan: each mark is a `trace` on its ink, after the line it marks has landed",
          len(marks) == 2 and all(m_["effect"] == "trace" and m_["dur"] == 0.3 for m_ in marks), (sp.get("beats"), cho.stdout[-400:]))
    path = os.path.join(deck, "01-mark.html")
    _w, want = static_html(pw, path, ["#slide > svg[data-mark]"])
    br, pg = open_slide(pw, path, "?t=0")
    try:
        ink = """() => [...document.querySelectorAll('svg[data-mark] [data-mark-spine]')].map(e => [getComputedStyle(e).opacity, e.style.strokeDasharray])"""
        mk0 = marks[0]
        pg.evaluate(f"window.__imprimaturMotion.seek({round(mk0['at'] - 0.05, 3)})")
        before = pg.evaluate(ink)
        pg.evaluate(f"window.__imprimaturMotion.seek({round(mk0['at'] + 0.15, 3)})")
        mid = pg.evaluate(ink)
        pg.evaluate("window.__imprimaturMotion.seek(window.__imprimaturMotion.tl.duration())")
        # (as on every traced line, the pen's opacity stays inline until the restore: the end frame is judged by what it paints)
        at_end = pg.evaluate("() => [...document.querySelectorAll('svg[data-mark] [data-mark-spine]')].map(e => [getComputedStyle(e).opacity, getComputedStyle(e).strokeDasharray])")
        pg.evaluate("window.__imprimaturMotion.toEnd()")
        pg.wait_for_timeout(80)
        left = pg.evaluate(PARTS_HTML, ["#slide > svg[data-mark]"])
    finally:
        br.close()
    check("H12 frames: before its beat the mark is not drawn (its spine hidden); half way the pen has drawn part of the spine",
          before and before[0][0] == "0" and mid[0][0] == "1" and len((mid[0][1] or "").split()) >= 2, (before, mid))
    check("H12 end state: the mark is in the static DOM; at the end of the timeline both marks are whole (spine opaque, no dash); the slide left is that DOM byte for byte",
          want[0] and "data-mark-ink" in want[0] and at_end == [["1", "none"], ["1", "none"]] and left == want, (at_end, left, want))
    data, p = harness_json([deck, "01-mark.html", "--out", os.path.join(root, "marksheets")])
    r = (data or [{}])[0] if isinstance(data, list) else {}
    check("H12 harness: the slide with two drawn marks has no finding", r and not r.get("error") and not r.get("findings"), (r.get("findings"), (p.stdout + p.stderr)[-600:]))


def _rgb(hexv):
    h = (hexv or "").lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})" if len(h) == 6 else None


PLAN_PARTS = {"morph-box": morph_box_plan_checks, "resize": resize_plan_checks, "morph": key_plan_checks, "explain": explain_plan_checks, "mark": mark_plan_checks}
BROWSER_PARTS = {"morph-box": morph_box_browser_checks, "carry-morph": carry_morph_browser_checks, "carry-resize": carry_resize_browser_checks, "morph": key_browser_checks,
                 "explain": explain_browser_checks, "mark": mark_browser_checks}


def run(check, no_browser=False, keep=None, only=None):
    for k, fn in PLAN_PARTS.items():
        if not only or k in only:
            fn(check)
    if no_browser:
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("(morph checks: playwright not installed — browser part skipped)")
        return
    root = keep or tempfile.mkdtemp(prefix="motion-morph-")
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
