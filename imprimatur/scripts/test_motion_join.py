#!/usr/bin/env python3
"""Slides that join across their cuts (2026-12-19).

    python3 scripts/test_motion_join.py [--no-browser] [--keep DIR] [--only part,part]

A real deck (11 slides) planned two carried pairs and lost both, ending with joined 0/10: a 686 px
carry settled at 1.05 s against the 0.75 s the cut allows (distance scaling, H4, made the engine
contradict itself), and a label on a blue wash on one slide and on white on the next popped
through the dissolve (found only at motion time). This file holds the four fixes:

  cap       a carried move is capped (CARRY_MOVE_MAX_S) so it is at rest by CARRY_SETTLE_S after the
            key press; the harness names a later one CARRIED ELEMENT LATE.
  ground    a pair whose grounds differ is refused as `ground` (allowed when both sides paint an
            opaque chip of their own), and `choreograph.py --carry-check` names it while designing;
            a part of an SVG drawing is refused as `svg` (its stand-in would not paint).
  joins     `data-join` marks are recorded in the plan; story_score.py counts a `subject` join only
            when A's last subject and B's first subject (after the title tier) bring the marked
            element, and names a brief's `Join:` that is not marked or not played.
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
import story_score  # noqa: E402
import test_motion_story as story  # noqa: E402


# ── plan rules, no browser ──────────────────────────────────────────────────────────────────────
def _el(i="k", x=100.0, y=100.0, ground=None, own=False, svg=False, text=True, w=300.0, h=40.0):
    return {"id": i, "path": [3], "tag": "p", "hasText": text, "lines": 1 if text else 0, "text": "Cutover gate" if text else "",
            "box": {"x": x, "y": y, "w": w, "h": h}, "textBox": {"x": x, "y": y + 6, "w": w, "h": 28} if text else None,
            "fontPx": 22.0, "font": "Museo|700|normal|normal", "paints": own, "inline": False, "scale": [1, 1], "rot": 0.0,
            "shown": True, "own": own, "svg": svg, **({"ground": ground} if ground else {})}


def _ground(rgb, w=304, h=44):
    from PIL import Image
    return {"img": Image.new("RGB", (w, h), rgb), "origin": [0, 0], "box": [2, 2, w - 4, h - 4], "text": [2, 8, w - 4, 28]}


def cap_plan_checks(check):
    cm = choreograph.carry_move_s
    check("cap: a carried move never takes longer than CARRY_MOVE_MAX_S (0.55 s), so cut + move is at rest by CARRY_SETTLE_S (0.75 s) — at 100, 686 and 1500 px",
          [cm(100, 0), cm(522, 446), cm(1500, 0)] == [0.55, 0.55, 0.55]
          and choreograph.CARRY_CUT_S + choreograph.CARRY_MOVE_MAX_S <= choreograph.CARRY_SETTLE_S + 1e-9,
          [cm(100, 0), cm(522, 446), cm(1500, 0)])
    check("cap: travel inside a slide keeps H4 (a 400 px hop is still ×1.6)", choreograph.distance_scale(400) == 1.6)
    here, _t, refused, _n = choreograph.carry_moves([_el(x=200)], [_el(x=900)])
    check("cap: a 700 px pair is carried with moveS 0.55 (was 0.88 and settled at 1.05 s)",
          not refused and here and here[0]["moveS"] == 0.55, (here, refused))


def ground_plan_checks(check):
    if not getattr(choreograph, "ground_diff", None):
        check("ground: choreograph.ground_diff exists", False)
        return
    blue, white = _ground((232, 241, 255)), _ground((255, 255, 255))
    _h, _t, refused, _n = choreograph.carry_moves([_el(x=200, ground=blue)], [_el(x=500, ground=white)])
    r = refused[0] if refused else {}
    check("ground: a label on a blue wash on one slide and on white on the next is refused as `ground`, both colours and the MAE named",
          r.get("reason") == "ground" and "rgb(232, 241, 255)" in r.get("detail", "") and "rgb(255, 255, 255)" in r.get("detail", ""), refused)
    here, _t, refused, _n = choreograph.carry_moves([_el(x=200, ground=white)], [_el(x=500, ground=_ground((255, 255, 255)))])
    check("ground: the same ground on both slides is carried", here and not refused, refused)
    here, _t, refused, _n = choreograph.carry_moves([_el(x=200, ground=blue, own=True)], [_el(x=500, ground=white, own=True)])
    check("ground: grounds that differ under an opaque chip of its own on BOTH slides — carried (nothing behind it shows)", here and not refused, refused)
    _h, _t, refused, _n = choreograph.carry_moves([_el(x=200, ground=blue, own=True)], [_el(x=500, ground=white)])
    check("ground: a chip on one slide only does not excuse the ground — refused", [x["reason"] for x in refused] == ["ground"], refused)
    here, _t, refused, _n = choreograph.carry_moves([_el(x=200)], [_el(x=500)])
    check("ground: a pair measured without grounds (an old caller) is judged as before", here and not refused, refused)
    _h, _t, refused, _n = choreograph.carry_moves([_el(x=200, svg=True)], [_el(x=500)])
    check("svg: a <text> inside an <svg> is refused as `svg` (its HTML stand-in would not paint), the side named",
          [x["reason"] for x in refused] == ["svg"] and "the slide before" in refused[0]["detail"], refused)
    check("ground / svg: both reasons are in CARRY_REASONS", {"ground", "svg"} <= set(choreograph.CARRY_REASONS))


def _spec(f, beats, join=None, carry=None):
    s = {"file": f, "beats": beats, "scene": "s"}
    if join:
        s["join"] = join
    if carry:
        s["carry"] = carry
    return s


def _b(i, at, sel, role="scene", effect="fade", dur=0.3):
    return {"id": i, "at": at, "sel": sel, "role": role, "effect": effect, "dur": dur}


def join_plan_checks(check):
    A = _spec("01-a.html", [_b("title", 0.0, "#slide > :nth-child(1)"), _b("bar", 0.4, "#slide > :nth-child(2)"),
                            _b("pilot", 1.2, "#slide > :nth-child(3) > :nth-child(2)")],
              join=[{"id": "pilot", "sel": "#slide > :nth-child(3) > :nth-child(2)"}])
    B = _spec("02-b.html", [_b("eyebrow", 0.0, "#slide > :nth-child(1) > :nth-child(1)"), _b("title", 0.05, "#slide > :nth-child(1) > :nth-child(2)"),
                            _b("stat", 0.3, "#slide > :nth-child(2) > :nth-child(1)"), _b("rest", 0.9, "#slide > :nth-child(4)")],
              join=[{"id": "pilot", "sel": "#slide > :nth-child(2)"}])
    scene_a = {"point": "pilot"}
    j = story_score.join_of(A, B, scene_a, None)
    check("joins: A lands the marked subject last, B's first beat after its title tier (eyebrow / title scene beats skipped) brings B's mark → `subject`",
          j["join"] == "subject" and (j.get("join_mark") or {}).get("id") == "pilot" and j["first_b"]["id"] == "stat", j)
    B2 = dict(B, beats=[_b("eyebrow", 0.0, "#slide > :nth-child(1) > :nth-child(1)"), _b("rest", 0.3, "#slide > :nth-child(4)"),
                        _b("stat", 0.9, "#slide > :nth-child(2) > :nth-child(1)")])
    j2 = story_score.join_of(A, B2, scene_a, None)
    check("joins: marked but B opens on something else → `none`, the mark kept with opens_b false",
          j2["join"] == "none" and j2["join_mark"]["opens_b"] is False and j2["join_mark"]["ends_a"] is True, j2)
    res = {"deck": {"thesis": {"present": True, "echo": "x", "carries": [1, 2]}, "carries": 2, "cut_consistency": None, "thesis_carry": {}},
           "slides": [], "cuts": [],
           "joins": [dict(j2, cut="1→2", **{"from": "01-a.html", "into": "02-b.html", "planned": "the pilot — 01 ends on it, 02 opens on it"}),
                     dict(story_score.join_of(_spec("02-b.html", B["beats"]), _spec("03-c.html", B["beats"]), None, None),
                          cut="2→3", **{"from": "02-b.html", "into": "03-c.html", "planned": "the gate — …"})]}
    fs = story_score.findings(res)
    check("joins: a planned join marked and not played names the slide that does not open on it; a planned join with no marks is named",
          any("join 1→2 `pilot` marked and not played" in f and "02-b.html does not open on it" in f for f in fs)
          and any("join 2→3 planned" in f and "not marked" in f for f in fs), fs)


def join_first_plan_checks(check):
    bs = [_b("t", 0.0, "#slide > :nth-child(1)", role="title"), _b("p", 0.4, "#slide > :nth-child(2)", role="text"),
          _b("k", 0.8, "#slide > :nth-child(3) > :nth-child(1)", role="kpi"), _b("q", 1.0, "#slide > :nth-child(4)", role="text")]
    out = choreograph.order_join_first(bs, ["#slide > :nth-child(3)"])
    check("join first: the beat that brings the joined element (or a part of it) moves to the front of the body, after the title tier; the rest keep their order",
          [b["id"] for b in out] == ["t", "k", "p", "q"], [b["id"] for b in out])
    check("join first: no beat brings the mark — the order is unchanged",
          [b["id"] for b in choreograph.order_join_first(bs, ["#slide > :nth-child(9)"])] == ["t", "p", "k", "q"])


# ── decks in a browser ──────────────────────────────────────────────────────────────────────────
WASH = '<div style="position:absolute;left:0;top:360px;width:1920px;height:300px;background:rgb(232,241,255)"></div>'
LABEL = '<p data-carry="gate" style="position:absolute;margin:0;left:{x}px;top:{y}px;font:700 22px/28px sans-serif;color:rgb(120,60,200);white-space:nowrap{chip}">Cutover gate: 99.999 % parity</p>'
CHIP = ";background:rgb(255,255,255);padding:4px 10px;border-radius:4px"


def _ground_slides(chip):
    c = CHIP if chip else ""
    return {"01-parity.html": WASH + story._h1("Parity clears the gate") + LABEL.format(x=700, y=500, chip=c),
            "02-roadmap.html": story._h1("Four waves to month 24") + LABEL.format(x=500, y=600, chip=c) + story._p("Wave 1 · months 1–7", 320)}


def _carry_check(deck):
    return subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--carry-check"],
                          capture_output=True, text=True, timeout=300)


def ground_deck_checks(check, root, pw):
    bad = os.path.join(root, "ground-bad")
    c = story.build(bad, _ground_slides(False))
    cc = _carry_check(bad)
    check("ground deck: --carry-check names the different ground (exit 1, REFUSED (ground), both colours) — before motion time",
          cc.returncode == 1 and "REFUSED (ground)" in cc.stdout and "rgb(232, 241, 255)" in cc.stdout, (cc.returncode, cc.stdout[-600:], cc.stderr[-300:]))
    sp = story.spec_of(bad, "02-roadmap.html")
    check("ground deck: choreograph refuses the same pair by name; the cut stays the deck's own",
          not (sp.get("carry") or {}).get("move") and any(r.get("reason") == "ground" for r in sp.get("carry_refused") or [])
          and "refused (ground)" in c.stdout, (sp.get("carry"), sp.get("carry_refused"), c.stdout[-500:]))
    good = os.path.join(root, "ground-chip")
    c = story.build(good, _ground_slides(True))
    cc = _carry_check(good)
    mv = ((story.spec_of(good, "02-roadmap.html").get("carry") or {}).get("move") or [{}])[0]
    check("ground deck: with an opaque chip of its own on both slides the pair passes --carry-check and is carried",
          cc.returncode == 0 and "all carried" in cc.stdout and mv.get("id") == "gate", (cc.stdout[-400:], mv, c.stdout[-300:]))
    data, p = story.harness_json([good, "--cuts", "--no-back"])
    rows = story.cut_rows(data) if data else []
    f12 = next((r for r in rows if r.get("cut") == "1→2"), {})
    el = (f12.get("carried") or [{}])[0]
    kinds = sorted(f["kind"] for f in f12.get("findings") or [])
    check("ground deck (harness): the chip is compared inside itself — no CARRIED ELEMENT POPS, own ground recorded, at rest by 0.75 s",
          f12.get("type") == "carry" and el.get("own_ground") is True and el.get("swap_mae") is not None and el["swap_mae"] < 0.5 and not kinds
          and el.get("at_rest_s") is not None and el["at_rest_s"] <= 0.75 + 0.025, (kinds, el, (p.stdout + p.stderr)[-500:] if not data else ""))


def svg_deck_checks(check, root, pw):
    d = os.path.join(root, "svg")
    T = '<svg style="position:absolute;left:0;top:300px" width="1920" height="400"><text data-carry="g" x="{x}" y="100" font-size="22" font-weight="700">Cutover gate</text></svg>'
    story.build(d, {"01-a.html": story._h1("Parity") + T.format(x=300), "02-b.html": story._h1("Roadmap") + T.format(x=900)})
    cc = _carry_check(d)
    check("svg deck: a <text> inside an <svg> marked on both slides is refused as `svg` at --carry-check", cc.returncode == 1 and "REFUSED (svg)" in cc.stdout,
          (cc.returncode, cc.stdout[-400:]))


def join_deck_checks(check, root, pw):
    d = os.path.join(root, "join")
    c = story.build(d, {"01-a.html": story._h1("The pilot took 6 weeks") + '<div data-join="pilot" style="position:absolute;left:200px;top:400px;width:600px;height:60px;background:rgb(40,80,200)"></div>',
                        "02-b.html": story._h1("Parity on the pilot") + '<p data-join="pilot" style="position:absolute;left:200px;top:400px;margin:0;font-size:96px">99.9994 %</p>',
                        "03-c.html": story._h1("Waves") + story._p("Four of them.")})
    a, b, cc_ = (story.spec_of(d, f) for f in ("01-a.html", "02-b.html", "03-c.html"))
    check("join deck: choreograph records each data-join mark's place (spec `join`), and nothing on a slide without one",
          (a.get("join") or [{}])[0].get("id") == "pilot" and (b.get("join") or [{}])[0].get("sel", "").startswith("#slide > :nth-child(")
          and "join" not in cc_, (a.get("join"), b.get("join"), c.stdout[-300:]))
    r = story_score.score(d)
    j = r["joins"][0]
    check("join deck: story_score finds the marks on cut 1→2 (join_mark) — whether it is played is the beats' order", (j.get("join_mark") or {}).get("id") == "pilot", j)


def join_first_deck_checks(check, root, pw):
    d = os.path.join(root, "join-first")
    # two body paragraphs read before the mark (the first paragraph under a title is its subtitle)
    paras = story._p("Batch jobs ran on both cores each night.", top=480) + story._p("Differences were triaged the next morning.", top=580)
    mark = ('<div data-join="pilot" style="position:absolute;left:200px;top:700px;width:700px;height:180px;background:rgb(40,80,200);'
            'border-radius:8px"><p style="margin:40px;font-size:72px;color:rgb(255,255,255)">99.9994 %</p></div>')
    c = story.build(d, {"01-a.html": story._h1("The pilot took 6 weeks") + '<div data-join="pilot" style="position:absolute;left:200px;top:400px;width:600px;height:60px;background:rgb(40,80,200)"></div>',
                        "02-b.html": story._h1("Parity on the pilot") + story._p("Every record compared, both sides, for six weeks.") + paras + mark,
                        "03-c.html": story._h1("Waves") + story._p("Four of them.") + paras + mark.replace("pilot", "elsewhere")})
    b, cc_ = story.spec_of(d, "02-b.html"), story.spec_of(d, "03-c.html")
    body = [x for x in b.get("beats") or [] if x.get("role") not in ("eyebrow", "title", "subtitle")]
    jsel = ((b.get("join") or [{}])[0]).get("sel") or ""
    first = min(body, key=lambda x: x["at"]) if body else {}
    check("join first deck: an auto-planned slide opens its body on the element it shares a data-join with the slide before",
          bool(jsel) and any(story_score.related(s_, jsel) for s_ in story_score._sels(first.get("sel"))),
          ([(x["id"], x["at"], x["sel"]) for x in body], jsel, c.stdout[-300:]))
    j = story_score.score(d)["joins"][0]
    check("join first deck: story_score counts cut 1→2 as opening on the mark (opens_b)", (j.get("join_mark") or {}).get("opens_b") is True, j)
    g = os.path.join(root, "join-first-group")
    pmark = '<p data-join="pilot" style="position:absolute;left:200px;top:680px;width:1200px;margin:0;font-size:36px">Parity held at 99.9994 %.</p>'
    story.build(g, {"01-a.html": story._h1("The pilot took 6 weeks") + pmark.replace("top:680px", "top:400px"),
                    "02-b.html": story._h1("Parity on the pilot") + story._p("Every record compared, both sides, for six weeks.") + paras + pmark})
    bg = story.spec_of(g, "02-b.html")
    gbody = sorted([x for x in bg.get("beats") or [] if x.get("role") not in ("eyebrow", "title", "subtitle")], key=lambda x: x["at"])
    gsel = ((bg.get("join") or [{}])[0]).get("sel")
    check("join first deck: a joined paragraph read in one group with its neighbours is split out into a beat of its own, played first; the group keeps the rest",
          len(gbody) >= 2 and gbody[0].get("sel") == gsel and isinstance(gbody[1].get("sel"), list) and gsel not in gbody[1]["sel"],
          [(x["id"], x["at"], x["sel"]) for x in gbody])
    body3 = sorted([x for x in cc_.get("beats") or [] if x.get("role") not in ("eyebrow", "title", "subtitle")], key=lambda x: x["at"])
    check("join first deck: a mark the slide before does not share leaves the reading order alone",
          bool(body3) and body3[0].get("role") == "text", [(x["id"], x["role"]) for x in body3])


PLAN_PARTS = {"cap": cap_plan_checks, "ground": ground_plan_checks, "joins": join_plan_checks, "join-first": join_first_plan_checks}
BROWSER_PARTS = {"ground-deck": ground_deck_checks, "svg-deck": svg_deck_checks, "join-deck": join_deck_checks, "join-first-deck": join_first_deck_checks}


def run(check, no_browser=False, keep=None, only=None):
    for k, fn in PLAN_PARTS.items():
        if not only or k in only:
            fn(check)
    if no_browser:
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("(join checks: playwright not installed — browser part skipped)")
        return
    root = keep or tempfile.mkdtemp(prefix="motion-join-")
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
