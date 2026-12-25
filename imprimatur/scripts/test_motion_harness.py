#!/usr/bin/env python3
"""motion_harness.py gate — the pace, text-overlap and baseline rows on seeded slides.

Pack-independent: the fixture slides are plain HTML with a hand-written spec (CSS selectors,
which the runtime resolves like choreograph's paths) and the deck runtime copied beside them,
so the harness is judged on exactly the defect each slide seeds, whatever pack is active.

  pace       a 4 s gap between two arrivals            → DEAD STRETCH
             the same gap when the late beat is the point → exempt (the hold before the point)
             a 1.5 s gap                                 → nothing
  overlap    a block rising 160 px through its neighbour's line → TEXT OVERLAP (two samples)
             the same block rising 24 px                 → nothing
             a word waterfall and a lines-mask title     → nothing (their spans are one block)
  clamp      the same block asked to rise 160 px through a line already on stage → the runtime
             shortens the travel to the gap: nothing (the overlap above is now seeded with an
             off-canvas arrival, which no clamp shortens)
  counter    a count-up under seek: mid-count digits with no zero padding, the right number after a
             seek back, the original string at the end; the harness sees it land → nothing
             a count still running after 2 s            → COUNT RUNS LATE
  baseline   two runs of the same deck                   → every frame hash identical
             one beat's travel changed                    → BASELINE CHANGED names that slide only
  charts     a marked chart built frame → marks → labels → annotation → nothing, and the report
             says when each part landed; the same chart with its bars set off before the frame
             and its annotation before the marks → MARKS BEFORE THEIR FRAME, ANNOTATION BEFORE ITS
             MARKS. Under seek: a bar's height (never a scale) grows from the edge it stands on
             and shrinks again on a seek back; a dashed line keeps its dashes where they are while
             it draws; a ring with a native rotate sweeps without losing it; the end state is the
             static DOM
  text scale a text block that scale-grows in a corporate deck → TEXT SCALED; the same spec where
             the personality lets text scale → counted, not a finding
  cuts       (a five-slide deck in the motion viewer, --cuts) a title that keeps its place across
             the cut → no near-blank frame, title legible within the cut; a push into a slide whose
             text arrives a second after two dots → NEAR-BLANK CUT; a push into a slide with no
             title beat → its statement arrives with the card; a finished slide dissolving over
             different words in the same place → DOUBLE EXPOSURE
  steps      (a six-slide deck) three ideas told in three steps → every settled step judged, nothing
             raised, `steps` 3 and three step durations; the title held back to the second step →
             STEP WITHOUT A TITLE; five steps → STEP COUNT; a stray mark over a later step's block →
             AHEAD OF ITS STEP, and nothing once it is that block's rider; a deck that costs 3 presses a slide →
             PRESS BUDGET; --steps measures the stepped timeline (longer than the auto one, clean);
             text at a settled step that is shifted, faded, clipped or still counting → TEXT MID-FLIGHT
             (the judge alone, on block lists); --cuts --steps on slides without steps = --cuts
  paint0     bars at fractional x / y wiped in later (wipe-right, wipe-down, wipe-up) → nothing; the same
             slide on a runtime whose wipe opens 25 % outside the element (the 2026-12 from-state) →
             PAINTS BEFORE ITS BEAT names the bars whose snapped clip shows a 1 px column at t = 0
  tokens     a director's travel token inserted into an SVG shifts every positional selector there:
             HIDDEN0, REST_BOXES, CHART_STATE and TARGETS still find, on the built slide, the elements
             the static slide has (the runtime's own `_els`), and the slide raises nothing (read again
             by selector, an empty frame was the legend beside it: VISIBLE FROM FRAME 0)

Usage:  python3 scripts/test_motion_harness.py     (browser; skipped offline — GSAP is a CDN script)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import choreograph  # noqa: E402
import stall_guard  # noqa: E402
import motion_harness  # noqa: E402

GSAP = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"
PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>h</title>
<style>body{{margin:0;background:#fff}} #slide{{position:relative;width:1920px;height:1080px;font:40px/1.3 sans-serif;color:#222}}
#slide .b{{position:absolute;left:200px;width:1200px}}</style>
</head><body><div id="slide">{body}</div></body></html>
"""


def spec_for(name, beats, emphasis=None, language="corporate", extra=None):
    total = max(b["at"] + b["dur"] + b.get("stagger", 0) * max(0, b.get("n", 1) - 1) for b in beats)
    return dict(_spec(name, beats, emphasis, language, total), **(extra or {}))


def _spec(name, beats, emphasis, language, total):
    return {"v": 1, "file": name, "beats": beats, "emphasis": emphasis, "idle": [], "steps": [],
            "budget_ms": int(total * 1000) + 1, "total_ms": int(total * 1000),
            "language": language, "easing": {"in": "power3.out", "hero": "power4.out", "move": "power2.inOut"},
            "scale": {"in": 0.94, "hero": 1.12, "textScale": False}, "distancePx": 24, "blur": "none", "intensity": 1}


def write_slide(deck, name, body, beats, emphasis=None, language="corporate", extra=None):
    html = PAGE.format(body=body)
    html = html.replace("</head>", choreograph.block_for(spec_for(name, beats, emphasis, language, extra), GSAP) + "</head>", 1)
    open(os.path.join(deck, name), "w", encoding="utf-8").write(html)


def fade(sel, at, dur=0.4, **kw):
    return dict({"id": sel.strip("#.").replace(" ", ""), "role": "text", "sel": sel, "effect": "fade", "at": at, "dur": dur}, **kw)


# ── a glyph carried in, then driven round the slide by a director's travel (`token`, 2026-12) ──
# Plain HTML (any active pack classifies it), PLANNED by choreograph.py: slide 1 holds the glyph
# in a dock; slide 2 a yard of four bays with the same glyph parked in the charging bay, and a scene
# whose travel moves that glyph berth → stack → berth and home to the bay.
# (2026-12-19) the glyph rides on a white chip of its own: on slide 2 it parks over the grey charging
# bay, on slide 1 on white, and a carried element whose ground differs is refused (`ground`) unless
# it has its own opaque chip on both slides
TOKEN_GLYPH = ('<div data-carry="tractor" style="position:absolute;left:{x}px;top:{y}px;width:96px;height:96px;background:#fff;border-radius:8px">'
               '<svg viewBox="0 0 96 96" width="96" height="96" style="display:block"><rect x="8" y="36" width="56" height="30" rx="4" fill="#333"/>'
               '<rect x="56" y="20" width="28" height="46" rx="4" fill="#666"/><circle cx="24" cy="74" r="12" fill="#222"/><circle cx="70" cy="74" r="12" fill="#222"/></svg></div>')
TOKEN_SLIDES = {
    "01-dock.html": '<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:64px">The tractor waits at the dock</h1>'
                    '<div style="position:absolute;left:160px;top:560px;width:420px;height:300px;border:2px solid #999;border-radius:12px"></div>'
                    '<p style="position:absolute;left:700px;top:600px;width:1000px;margin:0;font-size:32px">One vehicle moves every container between the berths and the stack.</p>'
                    + TOKEN_GLYPH.format(x=322, y=662),
    "02-yard.html": '<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:64px">It runs the loop, then charges</h1>'
                    '<svg id="yard" viewBox="0 0 1600 700" style="position:absolute;left:160px;top:260px;width:1600px;height:700px">'
                    '<rect x="100" y="100" width="260" height="140" rx="10" fill="#eee" stroke="#999" stroke-width="3"/>'
                    '<rect x="670" y="100" width="260" height="140" rx="10" fill="#eee" stroke="#999" stroke-width="3"/>'
                    '<rect x="1240" y="100" width="260" height="140" rx="10" fill="#eee" stroke="#999" stroke-width="3"/>'
                    '<rect x="670" y="460" width="260" height="140" rx="10" fill="#eee" stroke="#999" stroke-width="3"/>'
                    '<text x="230" y="285" font-size="30" text-anchor="middle">Berth A</text><text x="800" y="285" font-size="30" text-anchor="middle">Stack</text>'
                    '<text x="1370" y="285" font-size="30" text-anchor="middle">Berth B</text><text x="800" y="645" font-size="30" text-anchor="middle">Charging bay</text></svg>'
                    + TOKEN_GLYPH.format(x=912, y=742),
}
TOKEN_SCENE = {"v": 1, "slides": {"02-yard.html": {"name": "the-tractor-runs-the-loop", "keep": ["eyebrow", "title"], "beats": [
    {"id": "bays", "effect": "fade-up", "sel": "#yard rect", "at": 0.0, "dur": 0.4, "stagger": 0.08},
    {"id": "names", "effect": "fade", "sel": "#yard text", "at": 0.3, "dur": 0.3},
    {"id": "tractor", "effect": "fade", "sel": "[data-carry='tractor']", "at": 0.5, "dur": 0.3},     # its arrival (the carry lands it instead)
    # (its default bowed legs swing the 96 px glyph across the bay names: this fixture is about the carry's
    #  hand-over, not routing — the lanes fixture is the wall check's)
    {"id": "loop", "effect": "travel", "token": "[data-carry='tractor']", "leg": 0.5, "dwell": 0.2, "at": 1.0, "passable": ["#yard text"],
     "waypoints": ["#yard rect:nth-of-type(1)", "#yard rect:nth-of-type(2)", "#yard rect:nth-of-type(3)"]}]}}}


# ── a vehicle that drives round what the slide draws (straight / along, 2026-12) ──
# Stacks are walls, the charging row is passable, the tractor rests in the berth (svg units = slide px
# − (160, 240)). Route markers are invisible 2-unit circles (no ink, no target).
_YARD = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">{title}</h1>'
         '<svg id="yard" viewBox="0 0 1600 720" style="position:absolute;left:160px;top:240px;width:1600px;height:720px">'
         '<rect id="stackA" x="200" y="220" width="400" height="220" fill="#ddd"/><rect id="stackB" x="700" y="220" width="400" height="220" fill="#ddd"/>'
         '<rect id="berth" x="1300" y="40" width="260" height="120" fill="#eee" stroke="#999" stroke-width="3"/>'
         '<g id="chargers"><rect x="300" y="560" width="200" height="110" fill="#cfe"/><rect x="600" y="560" width="200" height="110" fill="#cfe"/>'
         '<rect id="charger3" x="900" y="560" width="200" height="110" fill="#cfe"/></g>'
         '<text x="1430" y="195" font-size="26" text-anchor="middle">Berth</text><text x="700" y="705" font-size="26" text-anchor="middle">Charging row</text>'
         '<circle id="c1" cx="1200" cy="100" r="2" fill="none"/><circle id="c2" cx="1200" cy="615" r="2" fill="none"/>'
         '<circle id="c3" cx="1000" cy="500" r="2" fill="none"/><circle id="c4" cx="1200" cy="500" r="2" fill="none"/>'
         '<path id="routeOut" d="M1430 100 L1200 100 L1200 615 L1000 615" fill="none" stroke="none"/>'
         '<path id="routeBack" d="M1000 615 L1000 500 L1200 500 L1200 100 L1430 100" fill="none" stroke="none"/></svg>'
         + '<div data-tractor style="position:absolute;left:1542px;top:292px;width:96px;height:96px">'
           '<svg viewBox="0 0 96 96" width="96" height="96" style="display:block"><rect x="8" y="36" width="56" height="30" rx="4" fill="#333"/>'
           '<rect x="56" y="20" width="28" height="46" rx="4" fill="#666"/><circle cx="24" cy="74" r="12" fill="#222"/><circle cx="70" cy="74" r="12" fill="#222"/></svg></div>')
LANES_SLIDES = {"01-straight.html": _YARD.format(title="Straight lanes, round the stacks"),
                "02-along.html": _YARD.format(title="Along the drawn routes"),
                "03-wall.html": _YARD.format(title="A route through a stack")}
_LANE_BASE = [{"id": "blocks", "effect": "fade", "sel": "#yard rect", "at": 0.0, "dur": 0.3},
              {"id": "names", "effect": "fade", "sel": "#yard text", "at": 0.2, "dur": 0.3},
              {"id": "tractor", "effect": "fade", "sel": "[data-tractor]", "at": 0.3, "dur": 0.3}]
LANES_SCENE = {"v": 1, "slides": {
    "01-straight.html": {"keep": ["title"], "beats": _LANE_BASE + [
        {"id": "run", "effect": "travel", "token": "[data-tractor]", "straight": True, "speed": 900, "dwell": 0.4, "at": 0.8, "passable": ["#chargers"],
         "waypoints": ["#c1", "#c2", "#charger3", "#c3", "#c4", "#c1"], "via": [0, 1, 3, 4, 5]}]},
    "02-along.html": {"keep": ["title"], "beats": _LANE_BASE + [
        {"id": "run", "effect": "travel", "token": "[data-tractor]", "along": ["#routeOut", "#routeBack"], "speed": 900, "dwell": 0.4, "at": 0.8, "passable": ["#chargers"]}]},
    "03-wall.html": {"keep": ["title"], "beats": _LANE_BASE + [
        {"id": "run", "effect": "travel", "token": "[data-tractor]", "straight": True, "speed": 900, "dwell": 0.4, "at": 0.8, "passable": ["#chargers"],
         "waypoints": ["#charger3"]}]}}}


# ── running robots: a scene's loop after the entrance (`shuttle`, 2026-12) ──
_FLOOR = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">The robots keep running</h1>'
          '<svg id="floor" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
          + "".join(f'<rect x="100" y="{y}" width="1200" height="60" fill="#eee"/>' for y in (80, 260, 440))
          + "".join(f'<g class="robot"><rect x="110" y="{y + 5}" width="50" height="50" rx="8" fill="#36c"/></g>' for y in (80, 260, 440))
          + '</svg>')
LOOP_SLIDES = {"01-floor.html": _FLOOR}
LOOP_SCENE = {"v": 1, "slides": {"01-floor.html": {"keep": ["title"], "beats": [
    {"id": "lanes", "effect": "fade", "sel": "#floor > rect", "at": 0.0, "dur": 0.3},
    {"id": "robots", "effect": "fade", "sel": "#floor .robot", "at": 0.3, "dur": 0.3}],
    "idle": [{"effect": "shuttle", "sel": "#floor .robot", "dx": 1000, "dur": 1600, "pause": 0.3, "stagger": 0.4},
             {"effect": "breathe", "sel": "#floor .robot"}]}}}


# ── a robot drives into the 40 m circle and turns from running (outline) to stopped (solid) (2026-12) ──
_ZONE = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">It stops inside the circle</h1>'
         '<svg id="site" viewBox="0 0 1600 600" style="position:absolute;left:160px;top:300px;width:1600px;height:600px">'
         '<circle id="zone" cx="1100" cy="300" r="200" fill="none" stroke="#c33" stroke-width="3" stroke-dasharray="12 8"/>'
         '<rect id="lane" x="100" y="270" width="760" height="60" fill="#eee"/>'
         '<g id="robot"><rect x="1070" y="270" width="60" height="60" rx="10" fill="#36c"/></g>'
         '<text x="1100" y="560" font-size="26" text-anchor="middle">40 m</text>'
         '<circle id="laneEnd" cx="150" cy="300" r="2" fill="none"/></svg>')
SOLID_SLIDES = {"01-zone.html": _ZONE}
SOLID_SCENE = {"v": 1, "slides": {"01-zone.html": {"keep": ["title"], "beats": [
    {"id": "site", "effect": "fade", "sel": ["#zone", "#lane", "#site text"], "at": 0.0, "dur": 0.3},
    {"id": "robot", "effect": "fade", "sel": "#robot", "at": 0.3, "dur": 0.3},
    {"id": "park", "effect": "travel", "token": "#robot", "start": "#laneEnd", "straight": True, "speed": 800, "at": 0.8, "arrive": "solidify",
     "passable": ["#lane", "#zone"]}]}}}


# ── a stepped close: one leg of the tractor per key press (per-step travel, 2026-12) ──
# Five plain slides first (a deck spends about 1.5 key presses a slide: a four-step close needs six).
_COLS = ('<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Four moves to go live</h1>'
         '<div id="cols" style="position:absolute;left:200px;top:420px;width:1620px;height:420px">'
         + "".join(f'<div style="position:absolute;left:{x}px;top:0;width:360px;height:420px;border-top:6px solid #333;background:#eee;'
                   f'box-sizing:border-box;padding:32px;font-size:30px">Move {k}</div>' for k, x in enumerate((0, 420, 840, 1260), 1))
         + '</div><div data-tractor style="position:absolute;left:1592px;top:324px;width:96px;height:96px">'
           '<svg viewBox="0 0 96 96" width="96" height="96" style="display:block"><rect x="8" y="36" width="56" height="30" rx="4" fill="#fff" stroke="#333" stroke-width="3"/>'
           '<rect x="56" y="20" width="28" height="46" rx="4" fill="#fff" stroke="#333" stroke-width="3"/><circle cx="24" cy="74" r="12" fill="#333"/><circle cx="70" cy="74" r="12" fill="#333"/></svg></div>')
STEP_SLIDES = dict({f"0{k}-plain.html": f'<h1 style="position:absolute;left:200px;top:80px;margin:0;font-size:56px">Plain slide {k}</h1>'
                                         f'<p style="position:absolute;left:200px;top:300px;width:1200px;margin:0;font-size:32px">A paragraph of ink on slide {k}.</p>'
                    for k in range(1, 6)}, **{"06-close.html": _COLS})
STEP_SCENE = {"v": 1, "slides": {"06-close.html": {"keep": ["title"], "beats": [
    {"id": "cols", "effect": "fade-up", "sel": "#cols > div", "at": 0.0, "dur": 0.4, "stagger": 0.15},
    {"id": "tractor", "effect": "fade", "sel": "[data-tractor]", "at": 0.2, "dur": 0.3},
    {"id": "loop", "effect": "travel", "token": "[data-tractor]", "start": "#cols > div:nth-child(1)@top", "straight": True, "speed": 800, "dwell": 0.2, "at": 0.9,
     "waypoints": ["#cols > div:nth-child(2)@top", "#cols > div:nth-child(3)@top"]}],
    "steps": [["b1", "cols#1", "tractor"], ["cols#2", "loop#1"], ["cols#3", "loop#2"], ["cols#4", "loop#3"]]}}}


def build_scene_deck(deck, slides, scene, ds_root=None, stem=None):
    """Slides (plain HTML, or each laid on a copy of the pack template `stem`) + a director scene + deck-state;
    assemble_deck.py then choreograph.py. → (slide names, completed choreograph process)"""
    import re as _re
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    names = sorted(slides)
    env = dict(os.environ, **({"DECK_DESIGN_SYSTEM": ds_root} if ds_root else {}))
    for k_, n_ in enumerate(names, 1):
        if stem:
            subprocess.run([sys.executable, os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(k_),
                            "--slug", n_[3:-5], "--force"], env=env, capture_output=True, text=True, timeout=120)
            path_ = os.path.join(deck, n_)
            body = _re.sub(r'<h1[^>]*>.*?</h1>', '', slides[n_]).replace('style="position:absolute;', 'style="z-index:50;position:absolute;')
            html_ = _re.sub(r'(<div[^>]*\bid="slide"[^>]*>)', lambda m_: m_.group(1) + body, open(path_, encoding="utf-8").read(), count=1)
            open(path_, "w", encoding="utf-8").write(html_)
        else:
            open(os.path.join(deck, n_), "w", encoding="utf-8").write(PAGE.format(body=slides[n_]))
    json.dump(scene, open(os.path.join(deck, "motion", "director.json"), "w"), indent=1)
    root = ds_root or env.get("DECK_DESIGN_SYSTEM")
    json.dump({"deck": os.path.basename(deck), "design_system": root, "motion": {"enabled": True},
               "slides": [{"n": i + 1, "file": f, "title": f, "status": "written", "template": "x", "visual": "bespoke"} for i, f in enumerate(names)]},
              open(os.path.join(deck, "deck-state.json"), "w"), indent=1)
    subprocess.run([sys.executable, os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=env, capture_output=True, text=True, timeout=300)
    cho = subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env, capture_output=True, text=True, timeout=300)
    return names, cho


# ── the carry the other way: the slide whose token travel sets off from `start` hands the glyph on (2026-12) ──
# Back into it the slide is shown settled, the glyph at rest: the carry must play (it was declined — a fresh
# build holds the travel at its start, 1216 px from rest on the example deck, and "left mid-travel" fired).
OUT_SLIDES = {"01-yard.html": TOKEN_SLIDES["02-yard.html"], "02-dock.html": TOKEN_SLIDES["01-dock.html"]}
OUT_SCENE = {"v": 1, "slides": {"01-yard.html": {"name": "the-tractor-comes-home", "keep": ["eyebrow", "title"], "beats": [
    {"id": "bays", "effect": "fade-up", "sel": "#yard rect", "at": 0.0, "dur": 0.4, "stagger": 0.08},
    {"id": "names", "effect": "fade", "sel": "#yard text", "at": 0.3, "dur": 0.3},
    {"id": "home", "effect": "travel", "token": "[data-carry='tractor']", "start": "#yard rect:nth-of-type(3)@top", "straight": True, "speed": 900,
     "at": 0.8, "passable": ["#yard rect", "#yard text"]}]}}}


def build_token_deck(deck, ds_root=None, stem=None):
    """The token deck (a glyph carried in, then driven round the yard by the scene): build_scene_deck."""
    return build_scene_deck(deck, TOKEN_SLIDES, TOKEN_SCENE, ds_root, stem)


def build(deck, rise=160):
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    three = '<div class="b" id="a" style="top:200px">First block arrives</div><div class="b" id="b" style="top:400px">Second block, much later</div>'
    write_slide(deck, "01-gap.html", three, [fade("#a", 0.1), fade("#b", 4.5)])
    write_slide(deck, "02-hold.html", three, [fade("#a", 0.1), fade("#b", 4.5, role="emphasis")], emphasis={"sel": "#b", "from": "brief"})
    write_slide(deck, "03-short-gap.html", three, [fade("#a", 0.1), fade("#b", 1.9)])
    pair = ('<div class="b" id="p" style="top:440px">The line that is already read</div>'
            '<div class="b" id="q" style="top:340px">The line that rises into place</div>')
    # an arrival from off the canvas is never shortened: it crosses the line that is already there
    write_slide(deck, "04-overlap.html", pair, [fade("#p", 0.1), dict(fade("#q", 0.6, dur=rise / 160.0), role="scene", effect="enter-from", dir="up")])
    write_slide(deck, "05-near.html", pair, [fade("#p", 0.1), dict(fade("#q", 0.6, dur=1.0), effect="fade-up", dist=24)])
    titles = ('<div class="b" id="w" style="top:160px;font-size:72px">Every word arrives on its own beat</div>'
              '<div class="b" id="l" style="top:420px;width:900px">A long title that wraps over three lines and rises line by line through its mask window</div>')
    write_slide(deck, "06-splits.html", titles, [dict(fade("#w", 0.1, dur=0.6), effect="words"), dict(fade("#l", 0.6, dur=0.6), effect="lines-mask")])
    spot = ('<div class="b" style="top:300px;font-size:72px" data-spotlight id="s">Every region runs one build, so a fix ships '
            '<span style="position:relative">once<span data-spotlight-frame aria-hidden="true" style="position:absolute;left:0;right:0;bottom:-6px;height:10px">'
            '<span data-bracket="u" style="position:absolute;inset:0;background:#3D3D3D"></span></span></span>.</div>')
    write_slide(deck, "07-spotlight.html", spot, [fade("#s", 0.1), dict(fade("[data-spotlight-frame]", 0.6, dur=1.6), role="scene", effect="spotlight")])
    head = '<div class="b" id="t" style="top:300px;font-size:120px;font-weight:700;color:#1A1A1A">Premium titles</div>'
    write_slide(deck, "08-outline.html", head, [dict(fade("#t", 0.15, dur=1.2), role="title", effect="outline-fill")], language="premium")
    write_slide(deck, "09-outline-corp.html", head, [dict(fade("#t", 0.15, dur=1.2), role="title", effect="outline-fill")])
    # the travel clamp: 160 px (and a 48 px whip) asked for, with 48 px (8 px) between the mover's box and the block already on stage
    write_slide(deck, "10-clamped.html", pair, [fade("#p", 0.1), dict(fade("#q", 0.6, dur=1.0), effect="fade-up", dist=160)])
    write_slide(deck, "11-whip.html", pair.replace("top:440px", "top:400px"), [fade("#p", 0.1), dict(fade("#q", 0.6, dur=0.6), effect="whip")])
    # counters: digits are a function of the timeline's time
    nums = ('<div class="b" id="n" style="top:260px;font-size:120px;font-weight:700">100%</div>'
            '<div class="b" id="g" style="top:470px;font-size:72px">12,500+</div><div class="b" id="c" style="top:640px">of regions are live</div>')
    write_slide(deck, "12-count.html", nums, [fade("#c", 0.1), dict(fade("#n", 0.3, dur=1.0), role="kpi", effect="count-up"),
                                              dict(fade("#g", 0.4, dur=1.0), role="kpi", effect="count-up")])
    write_slide(deck, "13-late-count.html", nums, [fade("#c", 0.1), fade("#g", 0.2), dict(fade("#n", 1.6, dur=1.0), role="kpi", effect="count-up")])
    # a marked chart: frame, three bars (one hangs from the axis), two value labels, a dashed line, a ring, an annotation
    write_slide(deck, "14-chart.html", CHART, chart_beats())
    write_slide(deck, "15-chart-early.html", CHART, chart_beats(bars_at=0.05, note_at=0.4))
    # text that scale-grows: a finding where text may only translate and fade, a count where it may scale
    grow = '<div class="b" id="z" style="top:300px;font-size:72px">A line of text that grows</div>'
    write_slide(deck, "16-text-scaled.html", grow, [dict(fade("#z", 0.1, dur=0.6), effect="grow-y")])
    ok = dict(spec_for("17-text-scale-ok.html", [dict(fade("#z", 0.1, dur=0.6), effect="grow-y")], language="playful"), scale={"in": 0.8, "hero": 1.3, "textScale": True})
    open(os.path.join(deck, "17-text-scale-ok.html"), "w", encoding="utf-8").write(
        PAGE.format(body=grow).replace("</head>", choreograph.block_for(ok, GSAP) + "</head>", 1))


OLD_WIPES = (('inset(-25% 100% -25% 0%)', 'inset(-25% 100% -25% -25%)'), ('inset(0% -25% 100% -25%)', 'inset(-25% -25% 100% -25%)'),
             ('inset(100% -25% 0% -25%)', 'inset(100% -25% -25% -25%)'))


def build_paint0(deck, old=False):
    """Bars at fractional positions, each wiped in after t = 0. `old`: the runtime copy keeps the wipe's
    from-state window 25 % outside the element (what shipped before 2026-12-19)."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    js = open(choreograph.RUNTIME_SRC, encoding="utf-8").read()
    if old:
        for new_, old_ in OLD_WIPES:
            js = js.replace(new_, old_)
    open(os.path.join(deck, "motion", "motion.js"), "w", encoding="utf-8").write(js)
    bars = "".join(f'<div id="w{i}" style="position:absolute;left:{200 + i * 150.25:.2f}px;top:{300 + i * 40.3:.2f}px;width:{100.6 + i}px;height:30px;background:#222"></div>'
                   for i in range(6))
    beats = [dict(fade(f"#w{i}", 0.6 + 0.1 * i, dur=0.5), effect=("wipe-down", "wipe-right", "wipe-up", "wipe-down", "wipe-up", "wipe-right")[i]) for i in range(6)]
    write_slide(deck, "01-wipes.html", '<div class="b" id="t" style="top:100px">Six bars wiped in</div>' + bars, [fade("#t", 0.1)] + beats)


CHART = ('<svg id="ch" role="img" viewBox="0 0 1200 500" style="position:absolute;left:200px;top:200px;width:1200px;height:500px">'
         '<line id="ax" x1="0" y1="400" x2="1200" y2="400" stroke="#999" stroke-width="2"/><text id="xl" x="100" y="440" font-size="28">Q1</text>'
         '<rect id="r1" x="60" y="250" width="120" height="150" fill="none" stroke="#333" stroke-width="2"/>'
         '<rect id="r2" x="260" y="150" width="120" height="250" fill="#333"/><rect id="r3" x="460" y="400" width="120" height="60" fill="#333"/>'
         '<text id="v1" x="120" y="236" text-anchor="middle" font-size="28">12</text><text id="v2" x="320" y="136" text-anchor="middle" font-size="28">25</text>'
         '<polyline id="ln" points="640,300 800,260 960,280 1120,180" fill="none" stroke="#333" stroke-width="4" stroke-dasharray="10 8"/>'
         '<circle id="ring" cx="1000" cy="80" r="60" fill="none" stroke="#333" stroke-width="16" stroke-dasharray="188.5 377" transform="rotate(-90 1000 80)"/>'
         '<path id="lead" d="M 400 150 L 470 90" fill="none" stroke="#333" stroke-width="3"/><text id="note" x="480" y="92" font-size="28">Launch</text></svg>')


def chart_beats(bars_at=0.5, note_at=1.9):
    """The chart's plan as choreograph writes one: frame, marks, value labels, annotation."""
    part = lambda i, role, sel, effect, at, dur, **kw: dict({"id": i, "role": role, "sel": sel, "effect": effect, "at": at, "dur": dur, "chart": 0}, **kw)
    return [part("f", "chart-frame", ["#ax", "#xl"], "fade", 0.1, 0.4, stagger=0.0, n=2),
            part("m", "chart-mark", ["#r1", "#r2", "#r3"], "grow-bar", bars_at, 0.45, stagger=0.1, n=3, origin=["bottom", "bottom", "top"]),
            part("l", "chart-label", ["#v1", "#v2"], "fade-up", bars_at + 0.3, 0.25, stagger=0.1, n=2, dist=8),
            part("t", "chart-mark", "#ln", "trace", bars_at + 0.3, 0.6),
            part("s", "chart-mark", "#ring", "sweep", bars_at + 0.4, 0.6),
            part("a", "chart-note", "#lead", "trace", note_at, 0.4),
            part("b", "chart-note", "#note", "fade", note_at + 0.2, 0.3)]


CHART_SEEK_JS = r"""
async () => {
  const m = window.__imprimaturMotion; await m.build();
  const g = id => document.getElementById(id), n = (id, a) => parseFloat(g(id).getAttribute(a));
  const at = t => { m.seek(t); const ln = g('ln'), ring = g('ring');
    return {h1: n('r1', 'height'), y1: n('r1', 'y'), tf1: g('r1').getAttribute('transform'), sw1: getComputedStyle(g('r1')).strokeWidth,
            h3: n('r3', 'height'), y3: n('r3', 'y'), dash: ln.style.strokeDasharray, off: ln.style.strokeDashoffset, len: ln.getTotalLength(),
            ring: ring.style.strokeDasharray, ringT: ring.getAttribute('transform'), ringO: parseFloat(getComputedStyle(ring).opacity),
            v1: getComputedStyle(g('v1')).transform}; };
  const out = {mid: at(0.7), later: at(0.85), back: at(0.6), line: at(1.1), end: at(m.tl.duration())};
  m.toEnd(); out.html = document.getElementById('slide').outerHTML;
  return out;
}
"""


def chart_seek(deck):
    """Seeks on the chart slide (events suppressed, as the harness and ?t= seek) and its end state against ?static=1."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        url = "file://" + os.path.join(deck, "14-chart.html")
        pg.goto(url + "?static=1", wait_until="networkidle"); static = pg.evaluate("document.getElementById('slide').outerHTML")
        pg.goto(url + "?t=0", wait_until="networkidle")
        out = pg.evaluate(CHART_SEEK_JS)
        b.close()
    out["same"] = out.pop("html") == static
    return out


def build_steps(deck):
    """Six slides: three ideas in three steps; the same with the title held back; no steps; five steps;
    a stray mark ahead of its step; the same mark handed to the runtime as a rider."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    body = ('<div class="b" id="t" style="top:120px;font-size:72px;font-weight:700">Three ideas, one at a time</div>'
            + "".join(f'<div class="b" id="{k}" style="top:{300 + 150 * i}px">Idea {k.upper()}: a line of text the room can read</div>' for i, k in enumerate("abcde")))
    beats = [dict(fade("#t", 0.15, dur=0.5), role="title"), fade("#a", 0.4), fade("#b", 0.6), dict(fade("#c", 0.8, dur=0.6), effect="fade-up"),
             fade("#d", 0.9), fade("#e", 1.0)]
    write_slide(deck, "01-steps.html", body, beats, extra={"steps": [["t", "a", "d", "e"], ["b"], ["c"]]})
    write_slide(deck, "02-late-title.html", body, beats, extra={"steps": [["a", "d", "e"], ["t", "b"], ["c"]]})
    write_slide(deck, "03-plain.html", body, beats)
    write_slide(deck, "04-five.html", body, beats, extra={"steps": [["t", "a"], ["b"], ["c"], ["d"], ["e"]]})
    # a mark no beat owns, drawn over the block of the third step (a sibling, not a descendant): on stage from the first
    mark = '<div id="mark" style="position:absolute;left:1300px;top:612px;width:24px;height:24px;background:#222"></div>'
    write_slide(deck, "05-ahead.html", body + mark, beats, extra={"steps": [["t", "a", "d", "e"], ["b"], ["c"]]})
    write_slide(deck, "06-rider.html", body + mark, beats, extra={"steps": [["t", "a", "d", "e"], ["b"], ["c"]], "riders": [["#mark", "c"]]})


VIEWER = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>cuts</title>
<style>*{{margin:0;padding:0}} html,body{{width:100%;height:100%;background:#111;overflow:hidden}}
.stage{{position:fixed;inset:0;opacity:0;visibility:hidden}} .stage iframe{{width:100%;height:100%;border:none;display:block;background:#111}}</style></head>
<body><div class="stage" id="stage-a"><iframe title="slide"></iframe></div><div class="stage" id="stage-b"><iframe title="next slide"></iframe></div>
<div id="nav"><span id="counter"></span></div>
<script>window.__DECK = {cfg};</script><script src="motion/viewer.js"></script></body></html>
"""


def build_cuts(deck):
    """Five slides in the motion viewer (an 800 ms crossfade, two pushes): what each cut must report."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    here = os.path.dirname(choreograph.RUNTIME_SRC)
    for f in ("motion.js", "viewer.js"):
        shutil.copy(os.path.join(here, f), os.path.join(deck, "motion", f))
    body = ('<div class="b" id="t" style="top:160px;font-size:72px;font-weight:700">{title}</div>'
            '<div class="b" id="x" style="top:420px">{text}</div><div id="dot" style="position:absolute;left:1700px;top:900px;width:20px;height:20px;background:#222"></div>')
    title = lambda at: dict(fade("#t", at, dur=0.5), role="title")
    slides = ["01-a.html", "02-b.html", "03-c.html", "04-e.html", "05-d.html"]
    write_slide(deck, slides[0], body.format(title="The first title sits here", text="A paragraph of body text under the first title, long enough to be ink."),
                [title(0.15), fade("#x", 0.4), fade("#dot", 0.1)])
    # 2 · the title keeps its place (carry.place): it changes in place, the body builds at once
    write_slide(deck, slides[1], body.format(title="Other words, the same place", text="A different paragraph of body text under the second title, also ink."),
                [title(0.15), fade("#x", 0.4), fade("#dot", 0.1)], extra={"carry": {"from": slides[0], "same": [], "place": ["t"]}, "lead": ["t"]})
    # 3 · a push brings in a card that carries nothing readable: two dots arrive, the title and the
    #     text more than a second later — the screen is empty meanwhile. (A covering cut lands the
    #     lead and at most two more beats looking for something to read; both are dots here, and a
    #     third dot keeps the build's clock. On a crossfade the runtime would start it part-built.)
    dots = ''.join(f'<div id="dot{k}" style="position:absolute;left:{1700 + 40 * (k - 1)}px;top:900px;width:20px;height:20px;background:#222"></div>' for k in (2, 3))
    write_slide(deck, slides[2], body.format(title="Late", text="Text that keeps the audience waiting for more than a second.") + dots,
                [fade("#dot", 0.1), fade("#dot2", 0.2), fade("#dot3", 0.3), title(1.4), fade("#x", 1.6)], extra={"lead": []})
    # 4 · a covering cut into a slide WITHOUT a title beat: its lead is a label (the dot stands in
    #     for an eyebrow), its statement is a scene beat. The card must arrive with the statement
    #     on it, not as an empty card (the regression: 0.025 s near-blank on a push into a quote).
    write_slide(deck, slides[3], body.format(title="A statement with no title role", text="The supporting line under the statement arrives later."),
                [dict(fade("#dot", 0.15, dur=0.25), role="eyebrow"), dict(fade("#t", 0.24, dur=0.5), role="scene", effect="fade-up"), fade("#x", 1.0)],
                extra={"lead": ["dot"]})
    # 5 · no motion at all: a finished slide dissolves in over different words in the same place
    open(os.path.join(deck, slides[4]), "w", encoding="utf-8").write(PAGE.format(body=body.format(
        title="Yet another headline", text="Words that sit exactly where the previous slide has its words.")))
    cfg = {"slides": slides, "transition": {"type": "crossfade", "durationMs": 800}, "transitions": {slides[2]: "push", slides[3]: "push"}, "blur": "none", "scaleStage": False,
           "easing": "cubic-bezier(0.65, 0, 0.35, 1)", "steps": False}
    open(os.path.join(deck, "index.html"), "w", encoding="utf-8").write(VIEWER.format(cfg=json.dumps(cfg)))


def build_carry(deck):
    """Four slides, two carried pairs (hand-written specs: the planner's output, as the runtime reads it).
      one → two    a 32 × 32 square travels 1,265 px while the arriving slide shows a dot and nothing else for
                   0.9 s: under 0.10 % of ink on stage, and not a blank screen — the kept element is there
      three → four a number starts on top of a paragraph that is on stage at once and rides along it:
                   the traveller over a readable text of the arriving slide"""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    here = os.path.dirname(choreograph.RUNTIME_SRC)
    for f in ("motion.js", "viewer.js"):
        shutil.copy(os.path.join(here, f), os.path.join(deck, "motion", f))
    names = ["one", "two", "three", "four"]
    slides = [f"{k:02d}-{n}.html" for k, n in enumerate(names, 1)]
    title = lambda at: dict(fade("#t", at, dur=0.4), role="title")
    head = '<div class="b" id="t" style="top:160px;font-size:72px;font-weight:700">{title}</div>'
    sq = '<div id="k" data-carry="k" style="position:absolute;left:{x}px;top:{y}px;width:32px;height:32px;background:#222"></div>'
    dot = '<div id="dot" style="position:absolute;left:1700px;top:900px;width:20px;height:20px;background:#222"></div>'
    para = '<div class="b" id="x" style="top:420px">{text}</div>'
    num = '<div id="n" data-carry="n" style="position:absolute;left:{x}px;top:{y}px;font-size:72px;font-weight:700;line-height:1.3">1,900h</div>'
    move = lambda i, sel, text, a, b: {"id": i, "sel": sel, "text": text, "dx": float(a[0] - b[0]), "dy": float(a[1] - b[1]), "from": list(a), "rest": list(b)}
    # (a slide scales itself to the window, as a pack's slide-base does: the cut is measured at 1280 × 720 too)
    scaler = ("<script>(function(){var s=document.getElementById('slide');function f(){var k=Math.min(innerWidth/1920,innerHeight/1080);"
              "s.style.transformOrigin='0 0';s.style.transform=k===1?'none':'scale('+k+')';}f();addEventListener('resize',f);})()</script>")
    write_slide(deck, slides[0], head.format(title="The square starts down here") + para.format(text="A paragraph of body text under the first title, long enough to be ink across the slide.") + sq.format(x=300, y=700) + scaler,
                [title(0.15), fade("#x", 0.4), fade("#k", 0.2)], extra={"carryNext": {"to": slides[1], "move": [move("k", "#k", False, (1500, 300), (300, 700))]}})
    write_slide(deck, slides[1], head.format(title="And arrives up there") + para.format(text="The text of the second slide keeps the room waiting.") + sq.format(x=1500, y=300) + dot + scaler,
                [fade("#dot", 0.0, dur=0.1), fade("#k", 0.2), title(0.9), fade("#x", 1.1)],
                extra={"lead": ["t"], "carry": {"from": slides[0], "same": [], "place": [], "move": [move("k", "#k", False, (300, 700), (1500, 300))]}})
    write_slide(deck, slides[2], head.format(title="One number explains it") + num.format(x=200, y=420) + scaler,
                [title(0.15), fade("#n", 0.3)], extra={"carryNext": {"to": slides[3], "move": [move("n", "#n", True, (1300, 440), (200, 420))]}})
    write_slide(deck, slides[3], head.format(title="The number moves along the line") + para.format(text="A paragraph that is on stage while the number passes.") + num.format(x=1300, y=440) + scaler,
                [title(0.15), fade("#x", 0.0, dur=0.05), fade("#n", 0.3)],
                extra={"lead": ["t"], "carry": {"from": slides[2], "same": [], "place": [], "move": [move("n", "#n", True, (200, 420), (1300, 440))]}})
    cfg = {"slides": slides, "transition": {"type": "crossfade", "durationMs": 450}, "transitions": {slides[1]: "carry", slides[3]: "carry"}, "blur": "none", "scaleStage": False,
           "easing": "cubic-bezier(0.65, 0, 0.35, 1)", "steps": False}
    open(os.path.join(deck, "index.html"), "w", encoding="utf-8").write(VIEWER.format(cfg=json.dumps(cfg)))
    return slides


COUNT_JS = r"""
async () => {
  const m = window.__imprimaturMotion; await m.build();
  const at = t => { m.seek(t); return [document.getElementById('n').textContent, document.getElementById('g').textContent]; };
  const out = {mid: at(0.8), later: at(1.1), back: at(0.5), end: at(m.tl.duration())};
  out.zero = at(0.31);
  return out;
}
"""
CLAMP_JS = r"""
async (t) => {
  const m = window.__imprimaturMotion; await m.build(); m.seek(t);
  const q = document.getElementById('q'), mt = new DOMMatrixReadOnly(getComputedStyle(q).transform);
  return {ty: mt.m42, opacity: parseFloat(getComputedStyle(q).opacity)};
}
"""


def seek_checks(deck):
    """Live seeks on the counter and the clamped slides (suppressed events, as the harness and ?t= seek)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto("file://" + os.path.join(deck, "12-count.html") + "?t=0", wait_until="networkidle")
        counts = pg.evaluate(COUNT_JS)
        pg.goto("file://" + os.path.join(deck, "12-count.html") + "?t=0.9", wait_until="networkidle")
        pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
        counts["url"] = pg.evaluate("document.getElementById('n').textContent")
        clamp = {}
        for f in ("10-clamped.html", "11-whip.html"):
            pg.goto("file://" + os.path.join(deck, f) + "?t=0", wait_until="networkidle")
            clamp[f] = pg.evaluate(CLAMP_JS, 0.62)
        b.close()
    return counts, clamp


LIVE_JS = r"""
async (t) => {
  const m = window.__imprimaturMotion; await m.build(); m.tl.pause(); m.tl.time(t, true);
  const cs = e => e ? getComputedStyle(e) : null;
  const spot = document.querySelector('[data-spotlight]'), bar = document.querySelector('[data-bracket]'), title = document.getElementById('t');
  const loops = m.tl.getChildren(true, true, false).filter(c => (c.repeat && c.repeat()) || (c.yoyo && c.yoyo())).length;
  return {spotT: spot ? cs(spot).transform : null, wordT: spot ? cs(spot.querySelector('span')).transform : null,
          barT: bar ? cs(bar).transform : null, stroke: title ? cs(title).webkitTextStrokeWidth : null,
          fill: title ? cs(title).webkitTextFillColor : null, loops, dur: m.tl.duration()};
}
"""


def live_checks(deck):
    """(ok, detail): seek the live runtime mid-build and at the end; compare the DOM to ?static=1."""
    from playwright.sync_api import sync_playwright
    out, ok = {}, True
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        for f, t in (("07-spotlight.html", 1.0), ("08-outline.html", 0.5), ("09-outline-corp.html", 0.5)):
            url = "file://" + os.path.join(deck, f)
            pg.goto(url + "?static=1", wait_until="networkidle"); static = pg.evaluate("document.getElementById('slide').outerHTML")
            pg.goto(url + "?t=0", wait_until="networkidle")
            mid = pg.evaluate(LIVE_JS, t)
            pg.evaluate("() => window.__imprimaturMotion.toEnd()")
            end = pg.evaluate("document.getElementById('slide').outerHTML")
            out[f] = dict(mid, same=end == static)
        b.close()
    s, o, c = out["07-spotlight.html"], out["08-outline.html"], out["09-outline-corp.html"]
    ok = (s["same"] and o["same"] and c["same"] and s["spotT"] == "none" and s["wordT"] == "none" and s["barT"] not in (None, "none")
          and s["loops"] == 0 and o["stroke"] not in ("0px", None) and c["stroke"] == "0px")
    return ok, out


def carry_axis_probe(deck, slides):
    """The carry cut 1→2 of build_carry's deck, held in the viewer and sampled every 50 ms while the
    stand-in travels: TRAVEL_JS on the arriving slide (what MIXED DIRECTION is judged on) at every
    sample, and once more with a transform forced onto the stand-in (a traveller moved by transform
    must not count either). None when the viewer did not build."""
    from playwright.sync_api import sync_playwright
    import motion_harness as mh
    V = "window.__imprimaturViewer"
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
        pg.wait_for_timeout(900)
        if not pg.evaluate(f"!!({V} && {V}.state().ready)"):
            b.close()
            return None
        pg.evaluate(f"{V}.rest(0)"); pg.wait_for_timeout(700)
        plan = pg.evaluate(f"{V}.hold(1)") or {}
        fr = next(f for f in pg.frames if f is not pg.main_frame and f.url.split("?")[0].endswith(slides[1]))
        rest_tf = {}       # (the arriving slide's elements carry no transform of their own at rest; #slide is not judged)
        series, times, lefts, rows = [], [], [], []
        for k in range(0, 17):
            pg.evaluate(f"{V}.seek({plan.get('ms', 200) + k * 50})")
            snap = fr.evaluate(mh.TRAVEL_JS, rest_tf) or {}
            series.append(snap); times.append(k * 0.05)
            sv = fr.evaluate("(() => { const s = document.querySelector('[data-motion-standin]'); return s ? parseFloat(s.style.left) : null; })()")
            if sv is not None:
                lefts.append(sv)
        # the stand-in's own key in TRAVEL_JS (its path under #slide), and whether it is reported once a transform moves it
        PATH = ("s => { const root = document.getElementById('slide'); const p = []; for (let e = s; e && e !== root; e = e.parentElement) "
                "p.unshift([...e.parentElement.children].filter(c => !c.hasAttribute('data-motion-token')).indexOf(e) + 1); return p.join('.'); }")
        keyed = fr.evaluate("(() => { const s = document.querySelector('[data-motion-standin]'); return s ? (%s)(s) : null; })()" % PATH)
        forced = fr.evaluate("""(rest) => { const s = document.querySelector('[data-motion-standin]'); if (!s) return -1;
            s.style.transform = 'translate(40px, 30px)'; const k = (%s)(s); const r = (%s)(rest); s.style.transform = 'none'; return k in r ? 1 : 0; }"""
                             % (PATH, mh.TRAVEL_JS.strip()), rest_tf)
        b.close()
    _, axis = mh.travel_directions(series, times)
    standin_rows = [s_[keyed] for s_ in series if keyed and keyed in s_]
    return {"type": plan.get("type"), "seen": len(lefts), "moved": round(max(lefts) - min(lefts), 1) if lefts else 0,
            "axis": axis, "standin_rows": standin_rows[:3], "forced_rows": forced}


GUARD = None   # stall_guard.Guard, armed in main(): a wait that never ends fails the run with the line it is stuck on


def build_axis(deck):
    """One axis per slide, as the harness measures it: every gesture that follows `dir` in each of
    the four directions, the fixed ones, and the slides that mix."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    rows = "".join(f'<div class="b" id="{i}" style="top:{120 + 130 * k}px;width:520px;left:{200 + (k % 2) * 700}px">{t}</div>'
                   for k, (i, t) in enumerate((("a", "Fades and travels"), ("r", "Rises as a block"), ("s", "Springs into place"), ("w", "Whips in"),
                                               ("n", "73%"), ("u", "No defocus allowed"))))

    def six(d):
        return [dict(fade("#a", 0.1, dur=0.5), effect="fade-up", dir=d), dict(fade("#r", 0.2, dur=0.5), role="card", effect="rise", dir=d),
                dict(fade("#s", 0.3, dur=0.5), role="card", effect="spring", dir=d), dict(fade("#w", 0.4, dur=0.5), effect="whip", dir=d),
                dict(fade("#n", 0.5, dur=0.8), role="kpi", effect="count-up", dir=d), dict(fade("#u", 0.6, dur=0.5), effect="blur-in", dir=d)]
    for k, d in enumerate(("up", "down", "left", "right"), 1):
        write_slide(deck, f"{k:02d}-{d}.html", rows, six(d), extra={"axis": {"axis": "y" if d in ("up", "down") else "x", "dir": d, "from": "layout"}})
    titles = ('<div class="b" id="w" style="top:120px;font-size:72px">Every word arrives</div><div class="b" id="m" style="top:300px;font-size:72px">Words through a mask</div>'
              '<div class="b" id="l" style="top:480px;width:900px">A long title that wraps over three lines and drops line by line through its mask window</div>'
              '<div class="b" id="c" style="top:760px;height:120px;background:#eee">A block wiped downward</div>')
    write_slide(deck, "05-kinetic-down.html", titles, [dict(fade("#w", 0.1, dur=0.6), role="title", effect="words", dir="down"), dict(fade("#m", 0.3, dur=0.6), role="title", effect="words-mask", dir="down"),
                                                        dict(fade("#l", 0.5, dur=0.6), role="title", effect="lines-mask", dir="down"), dict(fade("#c", 0.7, dur=0.5), role="card", effect="wipe-down")])
    write_slide(deck, "06-kinetic-up.html", titles, [dict(fade("#w", 0.1, dur=0.6), role="title", effect="words"), dict(fade("#m", 0.3, dur=0.6), role="title", effect="words-mask"),
                                                      dict(fade("#l", 0.5, dur=0.6), role="title", effect="lines-mask"), dict(fade("#c", 0.7, dur=0.5), role="card", effect="wipe-up")])
    three = ('<div class="b" id="e" style="top:160px">An eyebrow wiped to the right</div><div class="b" id="t" style="top:320px;font-size:72px">A title that rises</div>'
             '<div class="b" id="x" style="top:520px">Body text that slides in from the left</div>')
    write_slide(deck, "07-left.html", three, [dict(fade("#e", 0.1), role="eyebrow", effect="wipe-right"), dict(fade("#t", 0.3, dur=0.6), role="title", effect="wipe-right"),
                                              dict(fade("#x", 0.6), effect="fade-left")])
    # the mix this rule ends: a wipe to the right, a rise and a slide from the left on one slide
    write_slide(deck, "08-mixed.html", three, [dict(fade("#e", 0.1), role="eyebrow", effect="wipe-right"), dict(fade("#t", 0.3, dur=0.6), role="title", effect="words"),
                                               dict(fade("#x", 0.6), effect="fade-up", dir="left")])
    write_slide(deck, "09-opposed.html", three, [fade("#e", 0.1), dict(fade("#t", 0.3, dur=0.6), effect="fade-up", dir="left"), dict(fade("#x", 0.6), effect="fade-up", dir="right")])
    write_slide(deck, "10-still.html", three, [fade("#e", 0.1), fade("#t", 0.3), fade("#x", 0.6)])
    # not judged: a director's scene beat; the point made on a landed element where text may scale
    write_slide(deck, "11-scene.html", three, [fade("#e", 0.1), dict(fade("#t", 0.3, dur=0.6), effect="fade-up", dir="left"),
                                               dict(fade("#x", 0.6, dur=0.6), role="scene", effect="enter-from", dir="up")])
    card = ('<div class="b" id="k" style="top:200px;height:420px;background:#eee"><div style="padding:24px">Card heading</div><div style="padding:0 24px">First line of the card</div>'
            '<div style="padding:12px 24px">Second line of the card</div></div>')
    write_slide(deck, "12-follow.html", card, [dict(fade("#k", 0.1, dur=0.6), role="card", effect="rise", dir="left", followThrough=True)])
    nudge = dict(spec_for("13-nudge.html", [fade("#e", 0.05), dict(fade("#t", 0.1, dur=0.5), effect="fade-up", dir="left"), dict(fade("#x", 0.3, dur=0.5), effect="fade-up", dir="left"),
                                            dict(fade("#t", 1.4, dur=0.6), role="emphasis", effect="lift")], emphasis={"sel": "#t", "from": "brief"}, language="playful"),
                 scale={"in": 0.8, "hero": 1.3, "textScale": True})
    open(os.path.join(deck, "13-nudge.html"), "w", encoding="utf-8").write(
        PAGE.format(body=three).replace("</head>", choreograph.block_for(nudge, GSAP) + "</head>", 1))


def build_scene_axis(deck):
    """A director's scene is exempt from one axis per slide (owner, 2026-12-04): shapes rising in an
    SVG while a travel token runs through them, under a title that wipes in from the left. The
    scene's selectors are positional, and the token is inserted before the first shape, so every
    selector would land on the wrong node if read again after the build. → {file: spec}."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    body = ('<div class="b" id="e" style="top:80px">An eyebrow</div><div class="b" id="t" style="top:180px;font-size:72px">A title from the left</div>'
            '<svg width="1600" height="400" viewBox="0 0 1600 400" style="position:absolute;left:160px;top:480px">'
            + "".join(f'<rect x="{40 + 400 * k}" y="100" width="300" height="200" rx="16" fill="#ccc"/>' for k in range(4)) + '</svg>')
    rect = lambda k: f"#slide > :nth-child(3) > :nth-child({k})"
    scene = [{"id": "boxes", "role": "scene", "effect": "spring", "dir": "up", "sel": [rect(k) for k in range(1, 5)], "n": 4, "at": 0.6, "dur": 0.4, "stagger": 0.05},
             {"id": "journey", "role": "scene", "effect": "travel", "sel": rect(1), "waypoints": [rect(k) for k in range(2, 5)], "r": 10, "leg": 0.3, "dwell": 0.1, "at": 1.2, "dur": 0.4}]
    left = [dict(fade("#e", 0.05), role="eyebrow", effect="wipe-right"), dict(fade("#t", 0.15, dur=0.5), role="title", effect="wipe-right")]
    mixed = [dict(fade("#e", 0.05), role="eyebrow", effect="wipe-right"), dict(fade("#t", 0.15, dur=0.5), role="title", effect="fade-up", dir="up")]
    still = [dict(fade("#e", 0.05), role="eyebrow"), dict(fade("#t", 0.15, dur=0.5), role="title")]
    as_auto = [dict(scene[0], role="svg-card"), scene[1]]
    ax = {"axis": {"axis": "x", "dir": "left", "from": "layout"}}
    slides = {"01-scene.html": (left + scene, dict(ax, scene="test")),      # (a) the scene rises, the title wipes from the left
              "02-auto.html": (left + as_auto, ax),                         # … the same motion, the shapes planned by the engine
              "03-scene-mixed.html": (mixed + scene, dict(ax, scene="test")),   # (b) the auto-planned beats themselves mix
              "04-scene-still.html": (still + scene, dict(ax, scene="test"))}   # the auto-planned beats do not travel
    specs = {}
    for f, (beats, extra) in slides.items():
        write_slide(deck, f, body, beats, extra=extra)
        specs[f] = dict(spec_for(f, beats, extra=extra), file=f)
    return specs


def build_token_probes(deck):
    """Every probe reads the elements the runtime resolved (1.9.1). A director's travel token goes in
    before the first shape of an SVG, so every positional selector into that SVG names the node one
    place earlier once the slide is built. The SVG holds: the scene's shape, a legend that never moves
    (on stage from frame 0), an empty frame a beat fades in (no ink: hidden at 0, nothing to see), a
    bar marked as a chart part. Read again on the built slide, the empty frame's selector named the
    legend (VISIBLE FROM FRAME 0, a false finding) and the bar's named the empty frame."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    body = ('<div class="b" id="t" style="top:120px;font-size:72px">A scene with a token</div>'
            '<svg width="1600" height="500" viewBox="0 0 1600 500" style="position:absolute;left:160px;top:380px">'
            '<rect x="40" y="100" width="300" height="200" rx="16" fill="#ccc"/>'
            '<text x="440" y="220" font-size="40" fill="#222">A legend</text>'
            '<rect x="840" y="100" width="300" height="200" fill="none"/>'
            '<rect x="1240" y="150" width="200" height="300" fill="#3a6"/></svg>')
    k = lambda n: f"#slide > :nth-child(2) > :nth-child({n})"
    beats = [dict(fade("#t", 0.05, dur=0.4), role="title"),
             {"id": "src", "role": "scene", "effect": "spring", "sel": k(1), "at": 0.3, "dur": 0.4},
             {"id": "journey", "role": "scene", "effect": "travel", "sel": k(1), "waypoints": [k(3), k(4)], "r": 10, "leg": 0.3, "dwell": 0.1, "at": 0.8, "dur": 0.4},
             {"id": "frame", "role": "svg-card", "effect": "fade", "sel": k(3), "at": 1.0, "dur": 0.3},
             {"id": "bar", "role": "chart-mark", "effect": "fade", "chart": 1, "sel": k(4), "at": 1.2, "dur": 0.3}]
    write_slide(deck, "01-token.html", body, beats, extra={"scene": "test", "never": ["#slide svg text"]})     # (the legend is the pack's to keep still)


TOKEN_PROBES = ("HIDDEN0_JS", "REST_BOXES_JS", "CHART_STATE_JS", "TARGETS_JS")


def token_probes(deck):
    """The probes on the static slide and on the built slide (t = 0 and the end of its timeline):
    {probe: (static, t0, end)} of what each says about the beats it resolves."""
    from playwright.sync_api import sync_playwright
    import motion_harness as mh
    def read(pg):
        out = {}
        out["HIDDEN0_JS"] = pg.evaluate(mh.HIDDEN0_JS)
        out["REST_BOXES_JS"] = {i: [round(v, 1) for v in b] for i, b in (pg.evaluate(mh.REST_BOXES_JS) or {}).items()}
        out["CHART_STATE_JS"] = {c["id"]: [c["tag"], round(c["x"], 1), round(c["y"], 1)] for c in pg.evaluate(mh.CHART_STATE_JS) or []}
        out["TARGETS_JS"] = {t["id"]: [t["tag"], round(t["x"], 1), round(t["y"], 1)] for t in (pg.evaluate(mh.TARGETS_JS) or {}).get("targets", [])}
        return out
    url = "file://" + os.path.join(deck, "01-token.html")
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto(url + "?static=1", wait_until="networkidle")
        rest = read(pg)
        pg.goto(url + "?t=0", wait_until="networkidle")
        pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
        tokens = pg.evaluate("document.querySelectorAll('[data-motion-token]').length")
        t0 = read(pg)
        pg.evaluate("() => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.time(m.tl.duration() - 0.001, true); }")
        end = read(pg)
        b.close()
    return tokens, {p: (rest[p], t0[p], end[p]) for p in TOKEN_PROBES}


def build_centred(deck):
    """Elements that carry a transform of their own: labels centred by translate(-50%) on boxes of
    fractional width, a line centred vertically, a centred card — each moved by a different gesture."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    lab = lambda i, left, w, text: (f'<div id="{i}" style="position:absolute;top:420px;left:{left}%;width:{w}px;transform:translate(-50%,0);'
                                    f'font-size:20px;text-align:center;white-space:nowrap">{text}</div>')
    centred = ('<div class="b" id="h" style="top:160px">A row of labels centred on their ticks</div>' + lab("c1", 20, 66.266, "Q1 ’26") + lab("c2", 40, 67.5, "Q3 ’26")
               + lab("c3", 60, 87.625, "Now") + '<div id="v" style="position:absolute;left:200px;top:70%;height:41.4px;transform:translateY(-50%);font-size:28px">Centred on a line</div>'
               + '<div id="w" style="position:absolute;top:560px;left:75%;width:300.5px;height:120px;transform:translate(-50%,0);background:#eee">A card</div>')
    write_slide(deck, "01-centred.html", centred, [fade("#h", 0.1), dict(fade("#c1", 0.3, dur=0.4), sel=["#c1", "#c2", "#c3"], n=3, stagger=0.06, effect="whip"),
                                                    dict(fade("#v", 0.5, dur=0.4), effect="fade-up", dir="up"), dict(fade("#w", 0.6, dur=0.4), role="card", effect="wipe-up")])
    # a sideways move that ends with the timeline, between two 50 ms steps (0.73 s), still 1.8 px out at the last step
    late = '<div class="b" id="a" style="top:200px">First block arrives</div><div class="b" id="b" style="top:400px">The last line slides in from the left</div>'
    write_slide(deck, "02-ends-off-grid.html", late, [fade("#a", 0.1), dict(fade("#b", 0.33, dur=0.4), effect="fade-up", dir="left", ease="none")])


def build_covered(deck):
    """Marks a later mark is drawn over: a ring a disc fills, a wall a row of discs comes to touch."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    dot = lambda i, x, y, d, css: f'<div id="{i}" style="position:absolute;left:{x}px;top:{y}px;width:{d}px;height:{d}px;box-sizing:border-box;border-radius:50%;{css}"></div>'
    head = '<div class="b" id="h" style="top:160px">A mark that a later one covers</div>'
    line = '<div class="b" id="m" style="top:820px">And a line of words in between</div>'
    write_slide(deck, "01-ring.html", head + line + dot("ring", 800, 400, 160, "border:4px solid #3355DD") + dot("disc", 796, 396, 168, "background:#3355DD"),
                [fade("#h", 0.1), fade("#ring", 0.4), fade("#m", 1.0), fade("#disc", 2.4)])
    write_slide(deck, "02-wall.html", head + line + '<div id="wall" style="position:absolute;left:1200px;top:300px;width:60px;height:420px;background:#111"></div>'
                + dot("d1", 1160, 320, 60, "background:#3355DD") + dot("d2", 1160, 480, 60, "background:#3355DD"),
                [fade("#h", 0.1), fade("#wall", 0.4), fade("#m", 1.0), dict(fade("#d1", 2.4), sel=["#d1", "#d2"], n=2, stagger=0.05)])


def interrupted(deck):
    """Kill a run with workers in the middle; → the worker processes it started and those still there 10 s later."""
    import signal
    import time
    def kids(pid):
        return [int(x) for x in subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()]
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "motion_harness.py"), deck, "--no-cache", "--workers", "2", "--out", os.path.join(deck, "sheets")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    seen, end = [], time.time() + 60
    while time.time() < end and p.poll() is None:
        seen = kids(p.pid)
        if any(kids(k) for k in seen):      # (a worker with a browser of its own)
            break
        time.sleep(0.1)
    p.send_signal(signal.SIGKILL); p.wait()
    end = time.time() + 10
    left = seen
    while left and time.time() < end:
        time.sleep(0.5)
        left = [k for k in seen if subprocess.run(["ps", "-p", str(k)], capture_output=True).returncode == 0]
    return seen, left


def standin_words(deck):
    """The stand-in of a card whose words have colours of their own: → the colour each word is painted in, element and stand-in."""
    from playwright.sync_api import sync_playwright
    card = ('<div id="card" data-carry="card" style="position:absolute;left:200px;top:400px;width:300px;height:160px;background:#fff">'
            '<p style="color:#6A6A6A">grey</p><p style="color:#3355DD">blue</p><p style="-webkit-text-fill-color:maroon">filled</p></div>')
    write_slide(deck, "03-card.html", '<div class="b" id="h" style="top:160px">A card that travels</div>' + card, [fade("#h", 0.1), fade("#card", 0.4)])
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto("file://" + os.path.join(deck, "03-card.html") + "?static=1", wait_until="load")
        got = pg.evaluate("""() => { const el = document.getElementById('card'), c = window.__imprimaturMotion.standIn(el);
          document.getElementById('slide').appendChild(c);
          return [el, c].map(x => [...x.querySelectorAll('p')].map(p => getComputedStyle(p).webkitTextFillColor)); }""")
        b.close()
    os.remove(os.path.join(deck, "03-card.html"))
    return got


def covered_cases():
    """landed_under on drawn frames, 0.1 s apart: which lateness a covering mark explains, and which it does not."""
    from PIL import Image, ImageDraw
    T = [round(0.1 * i, 1) for i in range(31)]
    ring = {"id": "ring", "at": 0.3, "x": 100, "y": 100, "w": 100, "h": 100}
    disc = {"id": "disc", "at": 2.5, "x": 98, "y": 98, "w": 104, "h": 104}
    side = {"id": "disc", "at": 2.5, "x": 180, "y": 130, "w": 60, "h": 40}
    edge = {"id": "disc", "at": 2.5, "x": 200, "y": 100, "w": 60, "h": 100}

    def film(shows, over, dx=lambda s: 0, paint=True):
        def frame(s):
            im = Image.new("RGB", (400, 300), "white"); dr = ImageDraw.Draw(im)
            if s >= shows:
                dr.ellipse((100 + dx(s), 100, 200 + dx(s), 200), outline=(48, 85, 218), width=8)
            if paint and s >= 2.6 and not over["h"]:
                dr.line((over["x"], over["y"], over["x"] + over["w"], over["y"]), fill=(48, 85, 218), width=12)
            elif paint and s >= 2.6:
                dr.ellipse((over["x"], over["y"], over["x"] + over["w"], over["y"] + over["h"]), fill=(48, 85, 218))
            return im
        fr = [frame(s) for s in T]
        return motion_harness.landed_under(fr, T, fr[-1], ring, [], [ring, over], 0.6, len(T))
    line = {"id": "line", "at": 2.5, "x": 60, "y": 150, "w": 200, "h": 0}      # what getBoundingClientRect says of a drawn line
    return {"a thick line across it": film(0.4, dict(line, pen=6)), "the same line, its thickness unknown": film(0.4, line),
            "still moving when the line comes": film(0.4, dict(line, pen=6), dx=lambda s: min(20, 10 * s)), "filled": film(0.4, disc), "touched": film(0.4, side), "edge to edge": film(0.4, edge), "never came before the disc": film(2.6, disc),
            "still moving when the disc comes": film(0.4, disc, dx=lambda s: min(20, 10 * s)), "comes late": film(1.5, disc),
            "jumps with the touch": film(0.4, side, dx=lambda s: 0 if s < 2.6 else -30), "no covering mark": film(0.4, dict(disc, at=0.2))}


CENTRED_JS = r"""
(ids) => { const out = {};
  ids.forEach(id => { const el = document.getElementById(id), r = el.getBoundingClientRect(); out[id] = [r.left, r.top]; });
  return out; }
"""


def centred_seek(deck):
    """Where each centred element sits on the resting slide and at the end of its move (before the restore)."""
    from playwright.sync_api import sync_playwright
    ids = ["c1", "c2", "c3", "v", "w"]
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto("file://" + os.path.join(deck, "01-centred.html") + "?static=1", wait_until="networkidle")
        rest = pg.evaluate(CENTRED_JS, ids)
        pg.goto("file://" + os.path.join(deck, "01-centred.html") + "?t=0", wait_until="networkidle")
        pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
        pg.evaluate("() => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.time(m.tl.duration() - 0.001, true); }")
        landed = pg.evaluate(CENTRED_JS, ids)
        b.close()
    return {i: (round(abs(landed[i][0] - rest[i][0]), 4), round(abs(landed[i][1] - rest[i][1]), 4)) for i in ids}


def build_fixes(deck):
    """Fixtures for the 2026-12 left-overs: a snap title, bounded title cascades, a slide with idle drift."""
    os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
    shutil.copy(choreograph.RUNTIME_SRC, os.path.join(deck, "motion", "motion.js"))
    head = '<div class="b" id="t" style="top:300px;font-size:96px;font-weight:700">A title that snaps in</div><div class="b" id="x" style="top:520px">And a line under it</div>'
    snap = [dict(fade("#t", 0.15, dur=0.45), role="title", effect="snap", dir="left"), dict(fade("#x", 0.4), effect="fade-up", dir="left")]
    write_slide(deck, "02-snap.html", head, snap, extra={"blur": "subtle"})
    loud = dict(spec_for("03-snap-playful.html", snap, language="playful"), scale={"in": 0.8, "hero": 1.3, "textScale": True}, blur="subtle")
    open(os.path.join(deck, "03-snap-playful.html"), "w", encoding="utf-8").write(PAGE.format(body=head).replace("</head>", choreograph.block_for(loud, GSAP) + "</head>", 1))
    titles = ('<div class="b" id="w" style="top:120px;font-size:56px">Every word of this title lands inside the first half second</div>'
              '<div class="b" id="m" style="top:320px;font-size:56px">Ten words lifted through a mask, none of them late</div>'
              '<div class="b" id="l" style="top:520px;width:700px">A long title that wraps over three lines and rises line by line through its mask window</div>')
    for name, bound in (("04-cascade.html", True), ("05-cascade-free.html", False)):
        kw = lambda v: {"spread": v} if bound else {}
        write_slide(deck, name, titles, [dict(fade("#w", 0.15, dur=0.35), role="title", effect="words", **kw(0.23)), dict(fade("#m", 0.15, dur=0.35), role="title", effect="words-mask", **kw(0.08)),
                                         dict(fade("#l", 0.15, dur=0.35), role="title", effect="lines-mask", **kw(0.1))])
    wash = '<div id="z" data-decor-bleed style="position:absolute;left:1200px;top:200px;width:500px;height:500px;border-radius:50%;background:#ddd"></div>'
    write_slide(deck, "06-drift.html", wash + three_blocks(), [fade("#a", 0.1), fade("#b", 0.4)],
                extra={"idle": [{"effect": "drift", "sel": ["#z"], "px": 18, "rot": 1.5, "dur": 9000}], "never": ["[data-decor-bleed]"]})


def three_blocks():
    return '<div class="b" id="a" style="top:200px">First block arrives</div><div class="b" id="b" style="top:400px">Second block, a little later</div>'


FIX_JS = r"""
(ids) => { const m = window.__imprimaturMotion; const out = {dur: m.tl ? m.tl.duration() : null};
  const ef = id => { const el = document.getElementById(id); if (!el) return null; const cs = getComputedStyle(el), tf = cs.transform;
    const mm = (!tf || tf === 'none') ? {e: 0, f: 0} : new DOMMatrix(tf); return [mm.e, mm.f, cs.filter, el.getBoundingClientRect().left, el.getBoundingClientRect().top]; };
  ids.forEach(id => { out[id] = ef(id); });
  if (m.tl) { const starts = id => { const host = document.getElementById(id); if (!host) return null; const t = [];
      m.tl.getChildren(true, true, false).forEach(c => (c.targets ? c.targets() : []).forEach(x => { if (x && x.nodeType === 1 && x !== host && host.contains(x) && c.duration() > 0.05) t.push([c.startTime(), c.startTime() + c.totalDuration()]); }));
      return t.length ? [Math.min(...t.map(v => v[0])), Math.max(...t.map(v => v[1]))] : null; };
    out.casc = {w: starts('w'), m: starts('m'), l: starts('l')}; }
  return out; }
"""


def fix_seek(deck):
    """What the left-over fixes do, read from the DOM under a seek."""
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        for f in ("02-snap.html", "03-snap-playful.html"):
            pg.goto("file://" + os.path.join(deck, f) + "?t=0.15", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            a = pg.evaluate(FIX_JS, ["t"])
            pg.evaluate("() => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.time(0.5, true); }")
            out[f] = {"start": a["t"], "at_0_5": pg.evaluate(FIX_JS, ["t"])["t"]}
        for f in ("04-cascade.html", "05-cascade-free.html"):
            pg.goto("file://" + os.path.join(deck, f) + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            out[f] = pg.evaluate(FIX_JS, [])["casc"]
        b.close()
    return out


def pure_checks(check):
    """(2026-12-19, from the blind motion critic) the two new judges on hand-made inputs, no browser:
    SPLIT EXPOSURE (a whip with the quote and the incoming title side by side, X/Z 6→7) and EMPTY
    CONTAINER (X-08's Alpha callout, a frame with no words in it)."""
    import motion_harness as H
    from PIL import Image, ImageDraw
    st = lambda op, x: {"opacity": op, "x": x, "y": 0, "w": 1920, "h": 1080}
    quote = [{"t": "We said one more dive", "r": [[-151, 343, 1297, 442]], "v": 0.46}]
    title = [{"t": "The slice built one district", "r": [[713, 114, 1704, 213]], "v": 0.16}]
    got = {"whip": H.split_pair(st(0.46, -247), st(0.17, 617), quote, title),
           "push": H.split_pair(st(1.0, -247), st(1.0, 617), [dict(quote[0], v=1.0)], [dict(title[0], v=1.0)]),
           "crossfade": H.split_pair(st(0.5, 0), st(0.5, 0), [dict(quote[0], v=0.5)], [dict(title[0], v=0.5)]),
           "faint": H.split_pair(st(0.46, -247), st(0.1, 617), quote, [dict(title[0], v=0.1)])}
    check("split exposure: a whip with both stages see-through, moving, a readable text each side → a pair; "
          "a push (opaque stages), a crossfade (in place) and a title under 15 % → none",
          got["whip"] == ("We said one more dive", "The slice built one district") and not got["push"]
          and not got["crossfade"] and not got["faint"], got)

    def frame(box, words):
        im = Image.new("RGB", (400, 300), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        if box:
            dr.rectangle((50, 50, 350, 250), outline=(220, 0, 90), width=4)
        if words:
            dr.rectangle((80, 120, 300, 160), fill=(20, 20, 20))
        return im
    tgt = [{"id": "alpha", "role": "scene", "effect": "draw", "tag": "rect", "x": 50, "y": 50, "w": 300, "h": 200, "at": 0.1}]
    text = {"1": {"t": "Alpha", "r": [[80, 120, 300, 160]]}}
    times = [round(0.05 * k, 2) for k in range(12)]
    late = [frame(k >= 2, k >= 7) for k in range(12)]           # box from 0.10 s, words from 0.35 s: 0.25 s empty
    soon = [frame(k >= 2, k >= 4) for k in range(12)]           # words 0.10 s after the box
    whole = [frame(k >= 2, k >= 2) for k in range(12)]          # the card arrives with its words
    r = {n: H.empty_containers(tgt, text, fr, times, frame(True, True)) for n, fr in (("late", late), ("soon", soon), ("whole", whole))}
    check("empty container: a box on screen 0.25 s before its words → EMPTY CONTAINER; 0.10 s, or the words with the box → nothing",
          [f["kind"] for f in r["late"]] == ["EMPTY CONTAINER"] and r["late"][0]["t"] == 0.1 and not r["soon"] and not r["whole"], r)
    early = [dict(tgt[0], at=0.4)]
    check("empty container: paint in the box before the box's own beat is someone else's (a row band) → nothing",
          not H.empty_containers(early, text, late, times, frame(True, True)))


def run(args):
    if GUARD:
        GUARD.tick(limit=930)       # the subprocess brings its own bound (900 s)
    try:
        return subprocess.run([sys.executable, os.path.join(HERE, "motion_harness.py")] + args, capture_output=True, text=True, timeout=900)
    finally:
        if GUARD:
            GUARD.tick()


def main():
    global GUARD
    results = []
    GUARD = stall_guard.arm(__file__)

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {str(detail)[:600]}" if detail and not ok else ""))
        GUARD.tick(name)

    pure_checks(check)
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("playwright not installed — skipped")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "deck")
        build(deck)
        base = os.path.join(tmp, "baseline.json")
        p = run([deck, "--json", "--out", os.path.join(tmp, "sheets"), "--baseline", base])
        try:
            res = {r["file"]: r for r in json.loads(p.stdout)}
        except ValueError:
            check("harness --json parses", False, (p.stdout + p.stderr)[-800:])
            return 1
        errs = [r.get("error") for r in res.values() if r.get("error")]
        if errs and any("gsap" in str(e).lower() for e in errs):
            print(f"(skipped: {errs[0]} — offline?)")
            return 0
        kinds = {f: sorted({x["kind"] for x in r.get("findings") or []}) for f, r in res.items()}
        check("pace: a 4 s gap between arrivals is a DEAD STRETCH", "DEAD STRETCH" in kinds.get("01-gap.html", []), kinds)
        d = next((x for x in res["01-gap.html"]["findings"] if x["kind"] == "DEAD STRETCH"), {})
        check("pace: the stretch is placed where nothing arrives (starts by 0.6 s, ends by 4.6 s)",
              d and d["frames"][0] <= 0.6 and 3.9 <= d["frames"][1] <= 4.65, d)
        check("pace: the same gap before the point (the late beat is the emphasis) is the hold — exempt",
              not kinds.get("02-hold.html"), kinds.get("02-hold.html"))
        check("pace: a 1.8 s gap is no finding", not kinds.get("03-short-gap.html"), kinds.get("03-short-gap.html"))
        # (the neighbour it crosses also reads MOVES AFTER LANDING: its pixels change after it landed — true, and the old row)
        check("overlap: a block arriving from off the canvas through its neighbour is a TEXT OVERLAP",
              "TEXT OVERLAP" in kinds.get("04-overlap.html", []), kinds.get("04-overlap.html"))
        o = next((x for x in res["04-overlap.html"]["findings"] if x["kind"] == "TEXT OVERLAP"), {})
        check("overlap: the finding names both blocks and holds ≥ 2 samples", "already read" in o.get("el", "") and "rises" in o.get("el", "")
              and "samples" in o.get("detail", ""), o)
        check("overlap: rising 24 px stays clear of the neighbour — nothing", not kinds.get("05-near.html"), kinds.get("05-near.html"))
        check("overlap: word-split and lines-mask spans are one block — nothing", not kinds.get("06-splits.html"), kinds.get("06-splits.html"))
        for f in ("07-spotlight.html", "08-outline.html", "09-outline-corp.html"):
            check(f"feature 2: {f} — the harness sees nothing (lands once, rests where the static slide is, no snap)", not kinds.get(f), kinds.get(f))
        check("feature 2: spotlight / outline-fill — mid-build frames as designed, no text scaled, no loop, end state == static DOM",
              *live_checks(deck))
        for f in ("10-clamped.html", "11-whip.html"):
            check(f"clamp: {f} — travel asked through a line already on stage: the harness sees no overlap, nothing moves after landing",
                  not kinds.get(f), kinds.get(f))
        counts, clamp = seek_checks(deck)
        # (the room is between the two blocks' boxes: 48 px on the first slide, 8 px on the whip slide, less the 2 px kept clear)
        check("clamp: the 160 px rise starts no further than the 48 px between the two blocks, the 48 px whip no further than its 8 px",
              20 < clamp["10-clamped.html"]["ty"] <= 48 and 0 < clamp["11-whip.html"]["ty"] <= 8, clamp)
        num = lambda x: float(x.replace(",", "").rstrip("%+"))
        check("counter: mid-count digits under a suppressed seek, no zero padding or width padding (no 099%, no 00,000+)",
              all(x and x[0] != "0" for x in counts["mid"] + counts["later"]) and 0 < num(counts["mid"][0]) < 100 and counts["mid"][0].endswith("%")
              and 0 < num(counts["mid"][1]) < 12500 and counts["mid"][1].endswith("+") and "," in counts["later"][1], counts)
        check("counter: forward, then a seek BACK shows the smaller number again; the first frame of the count starts from 0",
              num(counts["mid"][0]) < num(counts["later"][0]) and num(counts["back"][0]) < num(counts["mid"][0]) and num(counts["zero"][0]) <= 5, counts)
        check("counter: at the end of the timeline the original strings are back verbatim; ?t=0.9 freezes a mid-count number",
              counts["end"] == ["100%", "12,500+"] and 0 < num(counts["url"]) < 100, counts)
        done = res["12-count.html"].get("count_done_at")
        check("counter: the harness sees the count land (count_done_at within the plan) and raises nothing",
              isinstance(done, (int, float)) and done <= 1.45 and not kinds.get("12-count.html"), (done, kinds.get("12-count.html")))
        check("counter: a count still running after 2 s is COUNT RUNS LATE", "COUNT RUNS LATE" in kinds.get("13-late-count.html", []), kinds.get("13-late-count.html"))
        # ── a marked chart: frame, marks, annotation
        ch = (res["14-chart.html"].get("charts") or [{}])[0]
        num = lambda *ks: all(isinstance(ch.get(k), (int, float)) for k in ks)
        check("charts: frame → marks → labels → annotation is no finding, and no text in it is scaled",
              not kinds.get("14-chart.html") and res["14-chart.html"].get("text_scaled") == 0, (kinds.get("14-chart.html"), res["14-chart.html"].get("text_scaled")))
        check("charts: the report says when each part landed, in that order (frame ≤ first mark showing; marks and labels landed ≤ annotation showing; complete = the last)",
              num("frame_landed_at", "marks_shown_at", "marks_landed_at", "labels_landed_at", "annotation_shown_at", "annotation_landed_at", "complete_at")
              and ch["frame_landed_at"] <= ch["marks_shown_at"] and max(ch["marks_landed_at"], ch["labels_landed_at"]) <= ch["annotation_shown_at"]
              and ch["complete_at"] == ch["annotation_landed_at"] and ch["parts"] == {"frame": 2, "mark": 5, "label": 2, "note": 2}, ch)
        early = kinds.get("15-chart-early.html", [])
        check("charts: bars set off before the frame has landed are MARKS BEFORE THEIR FRAME; an annotation before the marks is ANNOTATION BEFORE ITS MARKS",
              "MARKS BEFORE THEIR FRAME" in early and "ANNOTATION BEFORE ITS MARKS" in early, early)
        e = next((x for x in res["15-chart-early.html"]["findings"] if x["kind"] == "MARKS BEFORE THEIR FRAME"), {})
        check("charts: the finding names the first mark showing, how many are early and when the frame lands", "grow-bar" in e.get("el", "") and "frame" in e.get("detail", "")
              and "lands at" in e.get("detail", "") and e.get("t", 9) < 0.3, e)
        cs = chart_seek(deck)
        check("grow-bar: under seek a bar's HEIGHT grows from the edge it stands on (y + height stays the baseline; a negative bar keeps its top), forward and back; never a transform",
              0 < cs["back"]["h1"] < cs["mid"]["h1"] < cs["later"]["h1"] < 150 and all(abs(cs[k]["y1"] + cs[k]["h1"] - 400) < 0.01 for k in ("mid", "later", "back"))
              and 0 < cs["later"]["h3"] < 60 and cs["later"]["y3"] == 400 and cs["mid"]["tf1"] is None and cs["mid"]["sw1"] == "2px", cs)
        dash = [float(x.replace("px", "")) for x in cs["line"]["dash"].replace(",", " ").split()]     # the browser serialises it as "10, 8, …"
        check("trace: a dashed line mid-draw keeps its dashes where the static chart has them (10 8 10 8 …), is cut at the pen, and repeats nowhere on the path",
              len(dash) >= 6 and dash[:4] == [10.0, 8.0, 10.0, 8.0] and dash[-1] > cs["line"]["len"]
              and 0.25 * cs["line"]["len"] < sum(dash[:-1]) < 0.75 * cs["line"]["len"] and float(cs["line"]["off"].replace("px", "") or 0) == 0, cs["line"])
        check("sweep: a ring with a native rotate sweeps (not held to a fade), and keeps its rotate while it does",
              bool(cs["line"]["ring"]) and cs["line"]["ringT"] == "rotate(-90 1000 80)" and cs["line"]["ringO"] > 0.9, cs["line"])
        check("charts: at the end of the timeline nothing inline is left (height, dash array) and the DOM is the static DOM; a value label is translated, never scaled",
              cs["end"]["h1"] == 150 and cs["end"]["dash"] == "" and cs["end"]["ring"] == "" and cs["same"]
              and (cs["later"]["v1"] == "none" or cs["later"]["v1"].startswith("matrix(1, 0, 0, 1,")), cs["end"])
        check("text scale: a text block that scale-grows in a corporate deck is TEXT SCALED",
              "TEXT SCALED" in kinds.get("16-text-scaled.html", []) and res["16-text-scaled.html"].get("text_scaled") == 1, kinds.get("16-text-scaled.html"))
        check("text scale: where the personality lets text scale it is counted, not a finding",
              "TEXT SCALED" not in kinds.get("17-text-scale-ok.html", ["?"]) and res["17-text-scale-ok.html"].get("text_scaled") == 1, kinds.get("17-text-scale-ok.html"))
        # ── nothing a beat has hidden paints at t = 0 (2026-12: a wipe's snapped clip showed a 1 px column)
        pres = {}
        for old in (False, True):
            pdeck = os.path.join(tmp, "paint0-old" if old else "paint0")
            build_paint0(pdeck, old=old)
            pp = run([pdeck, "--json", "--out", os.path.join(tmp, "sheets")])
            try:
                pres[old] = json.loads(pp.stdout)[0]
            except (ValueError, IndexError):
                pres[old] = {"error": (pp.stdout + pp.stderr)[-400:]}
        p_new = [x for x in pres[False].get("findings") or [] if x["kind"] == "PAINTS BEFORE ITS BEAT"]
        p_old = [x for x in pres[True].get("findings") or [] if x["kind"] == "PAINTS BEFORE ITS BEAT"]
        check("paint0: bars at fractional positions wiped in later (right, down, up) paint nothing at t = 0 (MIXED DIRECTION, three wipes on one slide, and AGAINST READING, a wide bar wiped top to bottom, are other rows' business)",
              not pres[False].get("error") and not p_new and {x["kind"] for x in pres[False].get("findings") or []} <= {"MIXED DIRECTION", "AGAINST READING"},
              pres[False].get("findings") or pres[False].get("error"))
        check("paint0: the same slide on a runtime whose wipe opens 25 % outside the element is PAINTS BEFORE ITS BEAT, naming the bar and its 1 px column",
              bool(p_old) and all("wipe-" in x["el"] and x["t"] == 0.0 for x in p_old) and any(" 1×30 px" in x.get("detail", "") for x in p_old),
              p_old or pres[True].get("findings") or pres[True].get("error"))
        check("baseline: the first run writes three hashes per slide", os.path.isfile(base)
              and all(set(v) >= {"t0", "mid", "rest", "duration"} for v in json.load(open(base))["slides"].values())
              and len(json.load(open(base))["slides"]) == 17, p.stdout[-300:])
        two = ["03-short-gap.html", "04-overlap.html"]   # a second launch over two slides keeps the stage short
        p2 = run([deck] + two + ["--baseline", base, "--out", os.path.join(tmp, "sheets")])
        check("baseline: a second browser launch on the same slides is identical frame for frame (bit-stable)",
              "2/2 slide(s) identical" in p2.stdout and "BASELINE CHANGED" not in p2.stdout, p2.stdout[-700:])
        build(deck, rise=200)      # an "engine change": one beat travels further
        p3 = run([deck] + two + ["--baseline", base, "--out", os.path.join(tmp, "sheets")])
        changed = [ln for ln in p3.stdout.splitlines() if ln.startswith("BASELINE CHANGED")]
        check("baseline: a changed beat names that slide and only that slide (exit 1)",
              p3.returncode == 1 and len(changed) == 1 and "04-overlap.html" in changed[0], p3.stdout[-700:])
        # ── the cut between two slides
        cdeck = os.path.join(tmp, "cuts")
        build_cuts(cdeck)
        pc = run([cdeck, "--cuts", "--json", "--out", os.path.join(tmp, "cutsheets")])
        try:
            cuts = {c["cut"]: c for c in json.loads(pc.stdout)}
        except ValueError:
            check("cuts: harness --cuts --json parses", False, (pc.stdout + pc.stderr)[-800:])
            cuts = {}
        if cuts:
            ck = {k: sorted(x["kind"] for x in c.get("findings") or []) for k, c in cuts.items()}
            a = cuts.get("1→2", {})
            check("cuts: a title that keeps its place — no near-blank frame, no double exposure, and both stages were measured (ink never near zero)",
                  not ck.get("1→2") and a.get("near_blank_s") == 0 and a.get("double_exposure_s", 1) < 0.1 and a.get("min_ink", 0) > 0.15, a)
            check("cuts: press-to-title counts from the key press, the viewer's wait before `play` included, and lands inside the cut",
                  isinstance(a.get("press_to_title_s"), (int, float)) and a["play_at_ms"] / 1000.0 <= a["press_to_title_s"] <= 0.8 + 0.2, a)
            b2 = cuts.get("2→3", {})
            check("cuts: a push into a slide whose text arrives a second after a dot is a NEAR-BLANK CUT (≥ 0.5 s) with a late press-to-title",
                  "NEAR-BLANK CUT" in ck.get("2→3", []) and b2.get("near_blank_s", 0) >= 0.5 and (b2.get("press_to_title_s") or 0) > 1.2, b2)
            c4 = cuts.get("3→4", {})
            check("cuts: a covering cut into a slide without a title beat brings its first readable content in — no near-blank frame, ink on the card all the way",
                  c4.get("type") == "push" and "NEAR-BLANK CUT" not in ck.get("3→4", ["?"]) and c4.get("near_blank_s") == 0 and c4.get("min_ink", 0) >= 0.3, c4)
            check("cuts: a finished slide dissolving over different words in the same place is a DOUBLE EXPOSURE",
                  "DOUBLE EXPOSURE" in ck.get("4→5", []) and cuts["4→5"].get("double_exposure_s", 0) >= 0.1, cuts.get("4→5"))
            check("cuts: findings make the run exit 1", pc.returncode == 1, pc.returncode)
            # stepping on, slides without steps: the viewer asks for steps, nobody has any — the cut is the same cut
            ps = run([cdeck, "--cuts", "1-2", "--steps", "--json", "--out", os.path.join(tmp, "cutsheets")])
            try:
                s12 = json.loads(ps.stdout)[0]
            except (ValueError, IndexError):
                s12 = {}
            check("steps: --cuts --steps on slides without steps measures the cut the audience gets with stepping off (same ink, same press-to-title)",
                  s12.get("cut") == "1→2" and all(s12.get(k) == a.get(k) for k in ("near_blank_s", "double_exposure_s", "press_to_title_s", "min_ink", "play_at_ms")),
                  {k: (s12.get(k), a.get(k)) for k in ("near_blank_s", "double_exposure_s", "press_to_title_s", "min_ink", "play_at_ms")})
            # going back: the same cuts the other way, the earlier slide finished and never two texts on top of each other
            back = {k: c for k, c in cuts.items() if c.get("dir") == "back"}
            check("cuts: --cuts walks every cut back as well (4 forward, 4 back), and a cut going back says so",
                  sorted(back) == ["2→1", "3→2", "4→3", "5→4"] and sorted(k for k in cuts if k not in back) == ["1→2", "2→3", "3→4", "4→5"], sorted(cuts))
            check("cuts (back): two slides with different words in the same place do not dissolve into a double exposure going back — the earlier slide's content is held until the other is nearly gone; "
                  "its title is still legible inside the cut and the screen is never empty",
                  all(back.get(k, {}).get("double_exposure_s", 1) < 0.1 and "DOUBLE EXPOSURE" not in ck.get(k, ["?"]) and back[k].get("near_blank_s") == 0 for k in ("2→1", "5→4"))
                  and (back.get("2→1", {}).get("press_to_title_s") or 9) <= 1.0, {k: (c.get("type"), c.get("double_exposure_s"), c.get("near_blank_s"), c.get("press_to_title_s")) for k, c in back.items()})
            check("cuts (back): a push going back brings the earlier slide in whole (the stage is opaque: nothing to hold back), finished from the first frame",
                  back.get("4→3", {}).get("type") == "push" and back["4→3"].get("play_at_ms") == 0 and back["4→3"].get("end_mae", 9) < 0.6, back.get("4→3"))
            # arrival residue (2026-12): every cut, played for real, lands on the slide's static pixels
            arrived = {k: c.get("arrived_mae") for k, c in cuts.items()}
            check("cuts: every cut played for real (forward and back) lands on the arriving slide's static pixels — arrived MAE measured, no ARRIVAL RESIDUE",
                  len(arrived) == 8 and all(isinstance(v, (int, float)) and v <= 0.02 for v in arrived.values())
                  and not any("ARRIVAL RESIDUE" in v for v in ck.values()), arrived)
            sticky = os.path.join(tmp, "cuts-sticky")
            shutil.copytree(cdeck, sticky)
            ip = os.path.join(sticky, "index.html")
            src = open(ip, encoding="utf-8").read()
            open(ip, "w", encoding="utf-8").write(src.replace("</style>", " .stage{will-change:transform,opacity !important}</style>", 1))
            pr = run([sticky, "--cuts", "2-4", "--no-back", "--json", "--out", os.path.join(tmp, "cutsheets")])
            try:
                sc = {c["cut"]: c for c in json.loads(pr.stdout)}
            except ValueError:
                sc = {}
            check("cuts: a stage kept composited after a push (will-change held for good, as index.html had it until 2026-12) is an ARRIVAL RESIDUE — "
                  "seen when the cut is played, not when it is held",
                  any("ARRIVAL RESIDUE" in [f["kind"] for f in c.get("findings") or []] and (c.get("arrived_mae") or 0) > 0.02
                      # played worse than held by more than the harness's own limit. The composited stage itself
                      # shifts the held raster a little (3→4 holds at 0.024 every run), and the played residue
                      # swings with the frames a loaded machine drops (0.03–0.19 in 12 runs, the healthy deck 0.000;
                      # measured 2026-12-25), so a ratio between the two fails by chance
                      and (c.get("arrived_mae") or 0) - (c.get("end_mae") or 0) > 0.02
                      for c in sc.values() if c.get("type") == "push"),
                  {k: (c.get("type"), c.get("arrived_mae"), c.get("end_mae"), [f["kind"] for f in c.get("findings") or []]) for k, c in sc.items()} or (pr.stdout + pr.stderr)[-400:])
            pn = run([cdeck, "--cuts", "1-2", "--no-back", "--json", "--out", os.path.join(tmp, "cutsheets")])
            try:
                only = [c["cut"] for c in json.loads(pn.stdout)]
            except ValueError:
                only = None
            check("cuts: --no-back measures the forward cuts only", only == ["1→2"], only)
        # ── an element that travels across the cut
        import motion_harness as mh
        from PIL import Image
        white = Image.new("RGB", (400, 300), (255, 255, 255))

        def with_square(x):
            im = white.copy(); im.paste((20, 20, 20), (x, 100, x + 40, 140)); return im

        cbox = lambda x, which="clone": {"x": x, "y": 100, "w": 40, "h": 40, "bx": x, "by": 100, "bw": 40, "bh": 40, "op": 1.0, "vis": True, "which": which, "k": 1.0, "text": False, "words": ""}
        cplan = {"ms": 200, "dissolveMs": 120, "from": "a", "to": "b"}
        ctimes = [0.0, 0.1, 0.2, 0.3]

        def creport(x_after, lost=False):
            tracks = [{"top": "out", "in": {"k": cbox(100)}, "out": {"k": cbox(100)}}] * 2 + [{"top": "in", "in": {} if lost else {"k": cbox(x_after)}, "out": {}}] * 2
            swap = {"before": (with_square(100), {"k": cbox(100)}), "after": (with_square(x_after), {} if lost else {"k": cbox(x_after)})}
            rows, fs = mh.carry_report(cplan, 0.1, ctimes, [with_square(100)] * 2 + [with_square(x_after)] * 2, tracks, [[]] * 4, swap, None, None, None)
            return rows, sorted(f["kind"] for f in fs)

        same_r, same_k = creport(100)
        check("carry (the judge): an element on the same pixels on both stages is neither a jump nor a pop",
              not same_k and same_r[0]["box_jump_px"] == 0 and same_r[0]["swap_mae"] == 0, (same_r, same_k))
        jump_r, jump_k = creport(104)
        check("carry (the judge): a box 4 px away on the arriving stage is CARRIED ELEMENT JUMPS, and its pixels CARRIED ELEMENT POPS",
              jump_k == ["CARRIED ELEMENT JUMPS", "CARRIED ELEMENT POPS"] and jump_r[0]["box_jump_px"] == 4.0 and jump_r[0]["swap_mae"] > mh.SWAP_MAE, (jump_r, jump_k))
        check("carry (the judge): an element that is not on show on the arriving stage is CARRIED ELEMENT LOST", creport(100, lost=True)[1] == ["CARRIED ELEMENT LOST"], creport(100, lost=True))
        # ── a vehicle round what the slide draws: straight lanes, a drawn route, and a route through a wall (2026-12) ──
        ldeck = os.path.join(tmp, "lanes")
        _, lcho = build_scene_deck(ldeck, LANES_SLIDES, LANES_SCENE)
        pl = run([ldeck, "--json", "--out", os.path.join(tmp, "lanesheets")])
        try:
            lr = {r["file"]: r for r in json.loads(pl.stdout)}
        except ValueError:
            lr = {}
        kinds_of = lambda f: [x["kind"] for x in (lr.get(f) or {}).get("findings") or []]
        walls = [x["el"] for x in (lr.get("03-wall.html") or {}).get("findings") or [] if x["kind"] == "TOKEN THROUGH A WALL"]
        check("lanes: a tractor driven on straight legs round the stacks, and one riding the drawn routes, cross no wall (the charging row is passable); "
              "a route cut diagonally through a stack is TOKEN THROUGH A WALL, naming it; no text scaled; invisible routes are no ink",
              lcho.returncode == 0 and kinds_of("01-straight.html") == [] and kinds_of("02-along.html") == [] and any("blocks#2" in w for w in walls)
              and all((r.get("text_scaled") or 0) == 0 for r in lr.values()), ({f: kinds_of(f) for f in lr}, (lcho.stdout + lcho.stderr)[-300:]))
        from playwright.sync_api import sync_playwright as _spw
        with _spw() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            pg.goto("file://" + os.path.join(ldeck, "01-straight.html") + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            track = pg.evaluate("""() => { const m = window.__imprimaturMotion, el = document.querySelector('[data-tractor]'), out = [];
                for (let t = 1.1; t <= 2.2; t += 0.05) { m.seek(t); const r = el.getBoundingClientRect(); out.push([Math.round(t * 100) / 100, r.left + r.width / 2, r.top + r.height / 2]); }
                m.seek(m.tl.duration()); const r = el.getBoundingClientRect(); return {track: out, end: [r.left, r.top]}; }""")
            br.close()
        steps_ = [((b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2) ** 0.5 for a, b in zip(track["track"], track["track"][1:])]
        cruise = [x for x in steps_ if x > 0.95 * 45]
        check("lanes: a straight run cruises at its `speed` (900 px/s: 45 px per 50 ms, never faster) and ends where it rests",
              len(cruise) >= 6 and max(steps_) <= 45 * 1.04 and abs(sum(cruise) / len(cruise) - 45) < 1.5 and [round(v) for v in track["end"]] == [1542, 292],
              (steps_, track["end"]))
        # ── running robots: a scene's loop after the entrance (`shuttle`, 2026-12) ──
        odeck = os.path.join(tmp, "loops")
        _, ocho = build_scene_deck(odeck, LOOP_SLIDES, LOOP_SCENE)
        po = run([odeck, "--json", "--out", os.path.join(tmp, "loopsheets")])
        try:
            orr = json.loads(po.stdout)[0]
        except (ValueError, IndexError):
            orr = {}
        check("loops: a scene may loop `shuttle` only — a `breathe` it asks for is refused by name; the slide's entrance has no finding and no text scaled (the harness holds the loop at its start)",
              "idle `breathe` refused" in ocho.stdout and orr and not orr.get("findings") and orr.get("text_scaled") == 0, ((ocho.stdout)[-300:], orr.get("findings")))
        oslide = os.path.join(odeck, "01-floor.html")
        with _spw() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            xs = lambda: pg.evaluate("[...document.querySelectorAll('#floor .robot')].map(g => Math.round(g.getBoundingClientRect().left))")
            pg.goto("file://" + oslide, wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            at_end = pg.evaluate("() => { const m = window.__imprimaturMotion; return m.tl.duration(); }")
            # read the robots on the very tick the entrance completes (a GSAP ticker listener runs after that
            # tick's render, before the loop started in it has rendered a frame): a wall-clock poll followed by a
            # second evaluate lets a loaded machine run a frame or two of the loop first (272 for 270, 2026-12-19)
            pg.evaluate("""() => { const m = window.__imprimaturMotion; window.__firstXs = null;
                const f = () => { if (m.tl.progress() >= 1) { gsap.ticker.remove(f);
                  window.__firstXs = [...document.querySelectorAll('#floor .robot')].map(g => Math.round(g.getBoundingClientRect().left)); } };
                gsap.ticker.add(f); }""")
            pg.wait_for_function("window.__firstXs !== null", timeout=10000)
            first = pg.evaluate("window.__firstXs")
            seen = []
            for _ in range(10):
                pg.wait_for_timeout(250)
                seen.append(xs())
            pg.evaluate("window.__imprimaturMotion.toEnd()")
            pg.wait_for_timeout(100)
            left = xs()
            pg.goto("file://" + oslide + "?static=1", wait_until="networkidle")
            s0 = xs(); pg.wait_for_timeout(1800); s1 = xs()
            pg.emulate_media(reduced_motion="reduce")
            pg.goto("file://" + oslide, wait_until="networkidle")
            r0 = xs(); pg.wait_for_timeout(1800); r1 = xs()
            br.close()
        moved = max(max(abs(a - b) for a, b in zip(row, first)) for row in seen)
        check("loops: at the end of the entrance the robots are where the static slide has them; then they run their lanes for as long as the slide is open "
              "(> 500 px away), and leaving the slide puts them back; ?static=1 and reduced motion never move them",
              first == s0 and moved > 500 and left == s0 and s0 == s1 and r0 == r1 == s0, (at_end, first, moved, left, s0, s1, r0, r1))
        # ── a robot drives into the circle as an outline and turns solid as it stops (`arrive: "solidify"`, 2026-12) ──
        zdeck = os.path.join(tmp, "solid")
        _, zcho = build_scene_deck(zdeck, SOLID_SLIDES, SOLID_SCENE)
        pz = run([zdeck, "--json", "--out", os.path.join(tmp, "solidsheets")])
        try:
            zr = json.loads(pz.stdout)[0]
        except (ValueError, IndexError):
            zr = {}
        with _spw() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            pg.goto("file://" + os.path.join(zdeck, "01-zone.html") + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            paint = pg.evaluate("""() => { const m = window.__imprimaturMotion, g = document.getElementById('robot'), r = g.querySelector('rect'), D = m.tl.duration();
                const at = t => { m.seek(t); const cs = getComputedStyle(r); return {x: Math.round(g.getBoundingClientRect().left), fo: +cs.fillOpacity, stroke: cs.stroke}; };
                return {drive: at(D * 0.6), end: at(D), n: document.querySelectorAll('#robot').length, extra: document.querySelectorAll('[data-motion-token], [data-motion-standin]').length}; }""")
            pg.goto("file://" + os.path.join(zdeck, "01-zone.html") + "?static=1", wait_until="networkidle")
            still = pg.evaluate("() => { const r = document.querySelector('#robot rect'), cs = getComputedStyle(r); return {x: Math.round(document.getElementById('robot').getBoundingClientRect().left), fo: +cs.fillOpacity, stroke: cs.stroke}; }")
            br.close()
        check("solidify: the robot drives in as an outline (no fill, its fill colour as stroke) and lands solid, exactly its static paint and place — one element, no twin; "
              "the slide has no finding, no text scaled",
              zcho.returncode == 0 and paint["drive"]["fo"] == 0 and paint["drive"]["stroke"] != "none" and paint["drive"]["x"] != still["x"]
              and paint["end"] == still and still["fo"] == 1 and paint["n"] == 1 and paint["extra"] == 0
              and zr and not zr.get("findings") and zr.get("text_scaled") == 0, (paint, still, zr.get("findings")))
        # ── a stepped close: one leg of the tractor per key press (per-step travel, 2026-12) ──
        sdeck = os.path.join(tmp, "stepped")
        _, scho = build_scene_deck(sdeck, STEP_SLIDES, STEP_SCENE)
        check("per-step travel: the scene's steps are taken on a directed slide (4 steps, kind scene, within the deck's press budget)",
              scho.returncode == 0 and "06-close.html: inserted" in scho.stdout and "4 steps (scene)" in scho.stdout, scho.stdout[-400:])
        ps_ = run([sdeck, "06-close.html", "--steps", "--json", "--out", os.path.join(tmp, "stepsheets")])
        try:
            sr6 = json.loads(ps_.stdout)[0]
        except (ValueError, IndexError):
            sr6 = {}
        with _spw() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            frozen = []
            for k in range(1, 5):
                pg.goto("file://" + os.path.join(sdeck, "06-close.html") + f"?step={k}", wait_until="networkidle")
                pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                pg.wait_for_timeout(200)
                frozen.append(pg.evaluate("() => [Math.round(document.querySelector('[data-tractor]').getBoundingClientRect().left), [...document.querySelectorAll('#cols > div')].map(c => +getComputedStyle(c).opacity)]"))
            pg.goto("file://" + os.path.join(sdeck, "index.html") + "?steps=1", wait_until="load")
            pg.wait_for_function("window.__imprimaturViewer && window.__imprimaturViewer.state().ready", timeout=20000)
            pg.wait_for_timeout(1200)
            for _ in range(5):
                pg.keyboard.press("ArrowRight")
                pg.wait_for_timeout(1300)
            pg.wait_for_timeout(1800)
            pressed = []
            for key in ["ArrowRight"] * 3 + ["ArrowLeft"] * 3:
                pg.keyboard.press(key)
                pg.wait_for_timeout(2400)
                fr = next((f for f in pg.frames if f.url.split("?")[0].endswith("/06-close.html")), None)
                st = pg.evaluate("window.__imprimaturViewer.state()")
                pressed.append((st["current"] + 1, st["stage"], fr.evaluate("() => Math.round(document.querySelector('[data-tractor]').getBoundingClientRect().left)") if fr else None))
            br.close()
        xs_ = [332, 752, 1172, 1592]
        check("per-step travel: at settled step k the tractor stands on column k's top edge with columns 1…k shown (`?step=k`); the stepped timeline has no finding",
              [f[0] for f in frozen] == xs_ and [sum(1 for o in f[1] if o > 0.99) for f in frozen] == [1, 2, 3, 4]
              and sr6 and not sr6.get("findings") and (sr6.get("text_scaled") or 0) == 0, (frozen, sr6.get("findings")))
        check("per-step travel: real key presses play one leg each (forward), and back returns to the previous settled step at once",
              pressed == [(6, 1, 752), (6, 2, 1172), (6, 3, 1592), (6, 2, 1172), (6, 1, 752), (6, 0, 332)], pressed)
        # ── a glyph carried in, then driven round the yard by the scene's travel (`token`, 2026-12) ──
        tdeck = os.path.join(tmp, "token")
        tnames, tcho = build_token_deck(tdeck)
        check("token: choreograph.py plans the carry and merges the scene (exit 0, the carry travels)", tcho.returncode == 0 and "carry `tractor` travels" in tcho.stdout, (tcho.stdout + tcho.stderr)[-500:])

        def _beats(o):
            if isinstance(o, dict):
                if o.get("id") == "loop" and o.get("effect") == "travel":
                    yield o
                for v in o.values():
                    yield from _beats(v)
            elif isinstance(o, list):
                for v in o:
                    yield from _beats(v)
        try:
            loop = next(_beats(json.load(open(os.path.join(tdeck, "motion", "motion.json")))), {})
        except (OSError, ValueError):
            loop = {}
        check("token: `passable` is a set — \"#yard text\" stands for all four bay names, not the first one (the planner kept only the first match)",
              len(loop.get("passable") or []) == 4, loop.get("passable"))
        pt = run([tdeck, "--json", "--out", os.path.join(tmp, "tokensheets")])
        try:
            tr = {r["file"]: r for r in json.loads(pt.stdout)}
        except ValueError:
            tr = {}
        y2 = tr.get("02-yard.html", {})
        check("token: the slide whose glyph runs the loop has no finding (the travel's own movement and what it passes over are the travel's), no text scaled",
              y2 and not y2.get("findings") and y2.get("text_scaled") == 0 and not (tr.get("01-dock.html", {}).get("findings")),
              {f: [(x["kind"], x["el"][:40]) for x in r.get("findings") or []] for f, r in tr.items()} or (pt.stdout + pt.stderr)[-400:])
        pc = run([tdeck, "--cuts", "--json", "--out", os.path.join(tmp, "tokensheets")])
        try:
            tc = {c["cut"]: c for c in json.loads(pc.stdout)}
        except ValueError:
            tc = {}
        good_cut = lambda c: (c.get("type") == "carry" and c.get("double_exposure_s") == 0 and c.get("near_blank_s") == 0 and not c.get("findings")
                              and (c.get("arrived_mae") or 0) <= 0.02 and (c.get("text_scaled") or 0) == 0
                              and all((x.get("box_jump_px") or 0) < 1 and (x.get("swap_mae") or 0) < 0.5 and (x.get("standin_mae") or 0) < 0.5 for x in c.get("carried") or [{}]))
        check("token: the carry that brings the glyph in, forward and back — no double exposure, the stand-in hands over at rest (no jump, no pop), no residue, nothing scaled",
              set(tc) == {"1→2", "2→1"} and all(good_cut(c) for c in tc.values()),
              {k: (c.get("double_exposure_s"), c.get("arrived_mae"), [x["kind"] for x in c.get("findings") or []], c.get("carried")) for k, c in tc.items()} or (pc.stdout + pc.stderr)[-400:])
        odeck = os.path.join(tmp, "token-out")
        _, ocho = build_scene_deck(odeck, OUT_SLIDES, OUT_SCENE)
        po = run([odeck, "--cuts", "--json", "--out", os.path.join(tmp, "tokensheets-out")])
        try:
            oc = {c["cut"]: c for c in json.loads(po.stdout)}
        except ValueError:
            oc = {}
        check("token with `start`, carried out: forward AND back the cut is the carry (the slide arriving is shown settled, its glyph at rest — "
              "never 'left mid-travel'); no double exposure, no blank, box jump < 1 px, arrival MAE ≤ 0.02",
              ocho.returncode == 0 and set(oc) == {"1→2", "2→1"} and all(good_cut(c) for c in oc.values()),
              {k: (c.get("type"), c.get("double_exposure_s"), c.get("near_blank_s"), c.get("arrived_mae"), [x["kind"] for x in c.get("findings") or []], c.get("carried"))
               for k, c in oc.items()} or (ocho.stdout + po.stdout + po.stderr)[-600:])
        from playwright.sync_api import sync_playwright
        from PIL import Image, ImageChops
        import io as _io
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            pg.goto("file://" + os.path.join(tdeck, "02-yard.html") + "?t=0", wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            spot = pg.evaluate("""t => { const m = window.__imprimaturMotion, el = document.querySelector('[data-carry="tractor"]');
                const at = s => { m.seek(s); const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; };
                return {rest: at(m.tl.duration()), mid: at(t), stop1: at(2.0), end: at(m.tl.duration()), n: document.querySelectorAll('[data-carry="tractor"]').length,
                        clones: document.querySelectorAll('[data-motion-standin], [data-motion-token]').length}; }""", 2.4)
            shots = []
            for path in ("0", "end"):
                pg.evaluate("p => { const m = window.__imprimaturMotion; m.seek(p === 'end' ? m.tl.duration() : 0); m.seek(2.4); }", path)
                pg.wait_for_timeout(80)
                shots.append(Image.open(_io.BytesIO(pg.screenshot())).convert("L"))
            # in the viewer, arriving by the carry: the travel still plays once the carry has landed the glyph
            # (it was landed with the glyph's own beat and skipped — the timeline stopped before the loop)
            pv = br.new_page(viewport={"width": 1920, "height": 1080})
            pv.goto("file://" + os.path.join(tdeck, "index.html"), wait_until="load")
            pv.wait_for_function("window.__imprimaturViewer && window.__imprimaturViewer.state().ready", timeout=20000)
            pv.wait_for_timeout(1500)
            pv.keyboard.press("ArrowRight")
            seen, done = [], None
            for _ in range(60):
                pv.wait_for_timeout(150)
                fr = next((f for f in pv.frames if f.url.split("?")[0].endswith("/02-yard.html")), None)
                if not fr:
                    continue
                q = fr.evaluate("""() => { const m = window.__imprimaturMotion, r = document.querySelector('[data-carry="tractor"]').getBoundingClientRect();
                    return {x: Math.round(r.left), y: Math.round(r.top), t: m && m.tl ? m.tl.time() : null, d: m && m.tl ? m.tl.duration() : null}; }""")
                seen.append((q["x"], q["y"]))
                if q["t"] is not None and q["d"] and q["t"] >= q["d"] - 1e-3:
                    done = q
                    break
            # left mid-loop: the slide declines the carry (a stand-in would start at the rest, across the slide)
            pv.goto("file://" + os.path.join(tdeck, "index.html"), wait_until="load")
            pv.wait_for_function("window.__imprimaturViewer && window.__imprimaturViewer.state().ready", timeout=20000)
            pv.wait_for_timeout(1500)
            pv.keyboard.press("ArrowRight")
            away = None
            for _ in range(40):
                pv.wait_for_timeout(100)
                fr = next((f for f in pv.frames if f.url.split("?")[0].endswith("/02-yard.html")), None)
                r_ = fr.evaluate("() => { const r = document.querySelector('[data-carry=\"tractor\"]').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; }") if fr else None
                if r_ and abs(r_[0] - 912) + abs(r_[1] - 742) > 150:
                    away = r_
                    break
            pv.keyboard.press("ArrowLeft")
            stand = 0
            for _ in range(12):
                pv.wait_for_timeout(80)
                stand += sum(f.evaluate("() => document.querySelectorAll('[data-motion-standin]').length") for f in pv.frames if f is not pv.main_frame)
            pv.wait_for_function("!window.__imprimaturViewer.state().busy", timeout=10000)
            back_on = pv.evaluate("window.__imprimaturViewer.current()")
            br.close()
        check("token: left mid-loop, the slide declines the carry — no stand-in (it would start at the rest, a jump across the slide), the deck's own cut takes the viewer back",
              away is not None and stand == 0 and back_on == 0, (away, stand, back_on))
        far = max([abs(x - 912) + abs(y - 742) for x, y in seen] or [0])
        check("token: arriving by the carry in the viewer, the travel still plays — the glyph leaves its rest on the loop and is at rest when the timeline ends",
              far > 100 and done is not None and (done["x"], done["y"]) == (912, 742), (far, done, seen[-3:]))
        diff = ImageChops.difference(shots[0], shots[1]).getbbox()
        check("token: the glyph itself travels (one element, no clone) — away from its rest mid-loop, at rest again at the end; t = 2.4 s reached from the start and from the end is the same frame",
              spot["n"] == 1 and spot["clones"] == 0 and spot["mid"] != spot["rest"] and spot["end"] == spot["rest"] and diff is None, (spot, diff))
        kdeck = os.path.join(tmp, "carry")
        ks = build_carry(kdeck)
        pk = run([kdeck, "--cuts", "--json", "--out", os.path.join(tmp, "carrysheets")])
        try:
            kc = {c["cut"]: c for c in json.loads(pk.stdout)}
        except ValueError:
            check("carry: harness --cuts --json parses", False, (pk.stdout + pk.stderr)[-800:])
            kc = {}
        if kc:
            kk = {k: sorted(x["kind"] for x in c.get("findings") or []) for k, c in kc.items()}
            f12, b21 = kc.get("1→2", {}), kc.get("2→1", {})
            el = (f12.get("carried") or [{}])[0]
            check("carry: the planned pair is measured as the carry cut both ways, and each carried element has its rows — box jump under 1 px, pixels at the swap under 0.5 MAE, no text scaled, the end state the resting slide",
                  f12.get("type") == "carry" and f12.get("carry") == "fwd" and b21.get("type") == "carry" and b21.get("carry") == "back" and b21.get("dir") == "back"
                  and el.get("id") == "k" and el.get("box_jump_px", 9) < mh.JUMP_PX and el.get("swap_mae", 9) < mh.SWAP_MAE and (el.get("standin_mae") or 0) < mh.SWAP_MAE
                  and 1200 < el.get("travel_px", 0) < 1300 and 0.6 <= (el.get("at_rest_s") or 0) <= 0.8 and f12.get("text_scaled") == 0 and (f12.get("end_mae") or 0) < 0.6
                  and all((c_.get("box_jump_px") or 0) < mh.JUMP_PX and (c_.get("swap_mae") or 0) < mh.SWAP_MAE for c_ in b21.get("carried") or [{}]) and len(b21.get("carried") or []) == 1,
                  (f12.get("type"), el, b21.get("carried")))
            check("carry: a lone 32 × 32 traveller is under the 0.10 % ink line for most of a second and the cut is NOT near-blank — a kept element is on show; the time it stood alone is reported",
                  not kk.get("1→2") and f12.get("near_blank_s") == 0 and f12.get("min_ink", 1) < 0.1 and f12.get("kept_alone_s", 0) >= 0.3, (kk.get("1→2"), f12.get("min_ink"), f12.get("kept_alone_s")))
            check("carry: going back the text the traveller would pass over is held until it has gone by — no finding",
                  not kk.get("2→1") and (b21.get("carried") or [{}])[0].get("over_text_s", 9) <= 0.025, (kk.get("2→1"), b21.get("carried")))
            o34 = (kc.get("3→4", {}).get("carried") or [{}])[0]
            check("carry: a number that rides along a paragraph already on stage is TRAVELLER OVER TEXT (≥ 0.1 s), and nothing else is wrong with that cut",
                  kk.get("3→4") == ["TRAVELLER OVER TEXT"] and o34.get("over_text_s", 0) >= 0.1 and o34.get("text") is True and o34.get("box_jump_px", 9) < mh.JUMP_PX and o34.get("swap_mae", 9) < mh.SWAP_MAE,
                  (kk.get("3→4"), o34))
            check("carry: the cut between the two pairs is the deck's own, forward and back, with no carried rows",
                  kc.get("2→3", {}).get("type") == "crossfade" and kc.get("3→2", {}).get("type") == "crossfade" and not kc["2→3"].get("carried") and not kc["3→2"].get("carried")
                  and kc["3→2"].get("double_exposure_s", 1) < 0.1, (kc.get("2→3", {}).get("type"), kc.get("3→2", {}).get("double_exposure_s")))
            pv = run([kdeck, "--cuts", "1-2", "--viewport", "1280x720", "--json", "--out", os.path.join(tmp, "carrysheets")])
            try:
                small = {c["cut"]: c for c in json.loads(pv.stdout)}
            except ValueError:
                small = {}
            sv = [c_ for k_ in ("1→2", "2→1") for c_ in small.get(k_, {}).get("carried") or []]
            check("carry: at 1280 × 720 the stand-in is still painted where the element was — box jump under 1 px, pixels at the swap under 0.5 MAE, both ways",
                  len(sv) == 2 and all(isinstance(c_.get("box_jump_px"), (int, float)) and c_["box_jump_px"] < mh.JUMP_PX
                                       and isinstance(c_.get("swap_mae"), (int, float)) and c_["swap_mae"] < mh.SWAP_MAE for c_ in sv), sv or (pv.stdout + pv.stderr)[-400:])
            ax = carry_axis_probe(kdeck, ks)
            if ax is None:
                print("(carry axis probe skipped: the viewer did not build — GSAP unreachable?)")
            else:
                check("carry × one axis: the stand-in travelling the diagonal that joins its two places is never read as the arriving slide's travel — no MIXED DIRECTION, even with a transform forced on it",
                      ax["seen"] >= 3 and ax["moved"] > 100 and ax["axis"] != "mixed" and not ax["standin_rows"] and ax["forced_rows"] == 0, ax)
        # ── presenter steps: every settled step is a slide someone can read
        rest_b = {"1.2": {"t": "Three ideas, one at a time", "r": [[200, 120, 900, 210]], "o": 1}, "1.3": {"t": "73%", "r": [[200, 300, 400, 350]], "o": 1}}
        still = {"1.2": {"t": "Three ideas, one  at a  time", "r": [[200, 120, 380, 210], [390, 120, 900, 210]], "o": 1}}     # word-split spans: more boxes, the same sentence in the same place
        flying = [("moved", {"1.2": dict(rest_b["1.2"], r=[[200, 150, 900, 240]])}), ("faded", {"1.2": dict(rest_b["1.2"], o=0.6)}),
                  ("clipped", {"1.2": dict(rest_b["1.2"], r=[[200, 120, 520, 210]])}), ("counting", {"1.3": dict(rest_b["1.3"], t="41%")})]
        check("steps (the judge): text at rest — split into word spans or not — is not in flight; text that has not arrived is not judged",
              not mh.text_in_flight(rest_b, still) and not mh.text_in_flight(rest_b, {}), mh.text_in_flight(rest_b, still))
        check("steps (the judge): a block 30 px off its place, at 60 % opacity, half wiped or still counting is TEXT MID-FLIGHT",
              all(len(mh.text_in_flight(rest_b, b_)) == 1 for _, b_ in flying), [(n_, mh.text_in_flight(rest_b, b_)) for n_, b_ in flying])
        sdeck = os.path.join(tmp, "steps")
        build_steps(sdeck)
        pst = run([sdeck, "--json", "--out", os.path.join(tmp, "stepsheets")])
        try:
            sres = {r["file"]: r for r in json.loads(pst.stdout)}
        except ValueError:
            check("steps: harness --json parses", False, (pst.stdout + pst.stderr)[-800:])
            sres = {}
        if sres:
            sk = {f: sorted({x["kind"] for x in r.get("findings") or []}) for f, r in sres.items()}
            one, plain = sres["01-steps.html"], sres["03-plain.html"]
            check("steps: three ideas in three steps — every settled step judged, nothing raised; the report carries steps, presses and each step's time",
                  not sk["01-steps.html"] and one.get("steps") == 3 and one.get("presses") == 3 and len(one.get("step_s") or []) == 3 and all(0.3 <= x <= 1.3 for x in one["step_s"]), one.get("step_s"))
            check("steps: with stepping off the stepped slide is the slide without steps, frame for frame (same duration, same three hashes)",
                  one.get("duration") == plain.get("duration") and all(one["hashes"][k]["exact"] == plain["hashes"][k]["exact"] for k in ("t0", "mid", "rest"))
                  and plain.get("steps") == 1 and plain.get("presses") == 1 and not sk["03-plain.html"], (one.get("duration"), plain.get("duration")))
            lt = [x for x in sres["02-late-title.html"]["findings"] if x["kind"] == "STEP WITHOUT A TITLE"]
            check("steps: a title held back to the second step leaves the first one unreadable — STEP WITHOUT A TITLE, on step 1 only",
                  len(lt) == 1 and lt[0]["el"].startswith("step 1/3"), sk["02-late-title.html"])
            check("steps: five steps on a slide is a STEP COUNT finding", "STEP COUNT" in sk["04-five.html"], sk["04-five.html"])
            ah = [x for x in sres["05-ahead.html"]["findings"] if x["kind"] == "AHEAD OF ITS STEP"]
            check("steps: a mark no beat owns, drawn over the block of step 3, is AHEAD OF ITS STEP on steps 1 and 2 (and on nothing else)",
                  sorted(x["el"][:8] for x in ah) == ["step 1/3", "step 2/3"] and sk["05-ahead.html"] == ["AHEAD OF ITS STEP"], sres["05-ahead.html"]["findings"])
            check("steps: the same mark as a rider of that block is held back until its step — nothing raised, and the slide rests where the static one does",
                  not sk["06-rider.html"] and sres["06-rider.html"]["hashes"]["rest"]["exact"] == sres["05-ahead.html"]["hashes"]["rest"]["exact"], sk["06-rider.html"])
            ptxt = run([sdeck, "--out", os.path.join(tmp, "stepsheets")])
            check("steps: the run reports the deck's key presses and fails a deck over 1.5 a slide (PRESS BUDGET, exit 1)",
                  "steps: 5 of 6 slide(s) stepped" in ptxt.stdout and "= 3.00 per slide" in ptxt.stdout and "PRESS BUDGET" in ptxt.stdout and ptxt.returncode == 1, ptxt.stdout[-500:])
            pss = run([sdeck, "01-steps.html", "--steps", "--json", "--out", os.path.join(tmp, "stepsheets")])
            try:
                st1 = json.loads(pss.stdout)[0]
            except (ValueError, IndexError):
                st1 = {}
            check("steps: --steps measures the stepped timeline frame by frame — the steps laid end to end (longer than the auto build), every element landing once, nothing raised",
                  st1.get("stepped_clock") is True and st1.get("duration", 0) > one["duration"] + 0.3 and not st1.get("findings")
                  and abs(st1["duration"] - sum(one["step_s"])) < 0.1, (st1.get("duration"), one["duration"], st1.get("findings")))
        # ── one axis per slide
        adeck = os.path.join(tmp, "axis")
        build_axis(adeck)
        pa = run([adeck, "--json", "--out", os.path.join(tmp, "axissheets")])
        try:
            ax = {r["file"]: r for r in json.loads(pa.stdout)}
        except ValueError:
            check("axis: harness --json parses", False, (pa.stdout + pa.stderr)[-800:])
            ax = None
        if ax:
            ak = {f: sorted({x["kind"] for x in r.get("findings") or []}) for f, r in ax.items()}
            for k, d in enumerate(("up", "down", "left", "right"), 1):
                r = ax[f"{k:02d}-{d}.html"]
                check(f"axis: fade-up, rise, spring, whip, a counted number and the no-blur fallback all come from `{d}` when the beat says so — six elements, one direction, no finding",
                      r.get("axis") == f"{'y' if d in ('up', 'down') else 'x'}/{d}" and r.get("travel") == {d: 6} and r.get("axis_planned") == r.get("axis")
                      and "MIXED DIRECTION" not in ak[r["file"]], (r.get("axis"), r.get("travel"), ak[r["file"]]))
            r = ax["05-kinetic-down.html"]
            check("axis: with dir = down the word waterfall, both masked titles and a downward wipe all descend",
                  r.get("axis") == "y/down" and set(r.get("travel") or {}) == {"down"} and not ak[r["file"]], (r.get("axis"), r.get("travel"), ak[r["file"]]))
            r = ax["06-kinetic-up.html"]
            check("axis: without a dir they rise, as before", r.get("axis") == "y/up" and set(r.get("travel") or {}) == {"up"} and not ak[r["file"]], (r.get("axis"), r.get("travel")))
            r = ax["07-left.html"]
            check("axis: a wipe to the right and a slide from the left are one direction (from the left)", r.get("axis") == "x/left" and r.get("travel") == {"left": 3} and not ak[r["file"]],
                  (r.get("axis"), r.get("travel")))
            mixed = next((x for x in ax["08-mixed.html"].get("findings") or [] if x["kind"] == "MIXED DIRECTION"), {})
            check("axis: a wipe to the right, a word rise and a slide from the left on one slide are MIXED DIRECTION — both axes, each direction named with an element",
                  ax["08-mixed.html"].get("axis") == "mixed" and "both axes" in mixed.get("detail", "") and "wipe-right" in mixed.get("detail", "") and "up ×" in mixed.get("detail", ""), mixed)
            opp = next((x for x in ax["09-opposed.html"].get("findings") or [] if x["kind"] == "MIXED DIRECTION"), {})
            check("axis: two blocks entering from opposite sides are MIXED DIRECTION — both ways along one axis", "both ways along one axis" in opp.get("detail", ""), opp)
            check("axis: a slide of fades has no axis and no finding", ax["10-still.html"].get("axis") is None and not ax["10-still.html"].get("travel") and not ak["10-still.html"],
                  (ax["10-still.html"].get("axis"), ak["10-still.html"]))
            check("axis: a director's scene beat is not judged — the slide keeps the direction of its planned beats",
                  ax["11-scene.html"].get("axis") == "x/left" and "MIXED DIRECTION" not in ak["11-scene.html"], (ax["11-scene.html"].get("axis"), ak["11-scene.html"]))
            r = ax["12-follow.html"]
            check("axis: a card entering from the left with content inside it is one direction (nothing inside it rises)",
                  r.get("axis") == "x/left" and set(r.get("travel") or {}) == {"left"} and not ak[r["file"]], (r.get("axis"), r.get("travel"), ak[r["file"]]))
            check("axis: where text may scale, the nudge that makes the point on a landed element is not an arrival — the slide keeps its direction",
                  ax["13-nudge.html"].get("axis") == "x/left" and "MIXED DIRECTION" not in ak["13-nudge.html"], (ax["13-nudge.html"].get("axis"), ax["13-nudge.html"].get("travel"), ak["13-nudge.html"]))
            patxt = run([adeck, "--out", os.path.join(tmp, "axissheets")])
            check("axis: the run's last lines give the deck's directions, how many slides mix and the longest run on one axis and direction",
                  "direction: " in patxt.stdout and "mixed on 2 slide(s)" in patxt.stdout and "longest run on one axis and direction 3" in patxt.stdout
                  and "· axis x/left ·" in patxt.stdout and patxt.returncode == 1, patxt.stdout[-600:])
            one = run([adeck, "07-left.html", "--out", os.path.join(tmp, "axissheets")])
            check("axis: a run over chosen slides does not claim a longest run (a run is a fact about the whole deck)",
                  "direction: x/left ×1" in one.stdout and "longest run" not in one.stdout and one.returncode == 0, one.stdout[-300:])
        # ── every probe reads the elements the runtime resolved, not its selectors again (1.9.1)
        tdeck = os.path.join(tmp, "token-probes")
        build_token_probes(tdeck)
        n_tok, tp = token_probes(tdeck)
        check("token probes: the scene's travel inserts its token (and trail marks) into the SVG, so every positional selector there names another node once the slide is built",
              n_tok >= 1, n_tok)
        for p in ("REST_BOXES_JS", "CHART_STATE_JS", "TARGETS_JS"):
            st, t0_, en = tp[p]
            check(f"token probes: {p} finds the same element for every beat on the built slide (t = 0 and the end of the timeline) as on the static one",
                  st and {i: v[0] for i, v in t0_.items()} == {i: v[0] for i, v in st.items()} and en == st, (st, t0_, en))
        h_st, h0, _ = tp["HIDDEN0_JS"]
        check("token probes: HIDDEN0_JS at t = 0 says the empty frame is hidden (its beat has not started) and the legend is no target at all",
              h0.get("frame") is True and h0.get("bar") is True and set(h0) == set(h_st), (h_st, h0))
        ptk = run([tdeck, "--json", "--out", os.path.join(tmp, "tokensheets")])
        try:
            tk = json.loads(ptk.stdout)[0]
            tkk = [(x["kind"], x["el"][:40]) for x in tk.get("findings") or []]
        except (ValueError, IndexError, KeyError):
            tk, tkk = {}, [(ptk.stdout + ptk.stderr)[-400:]]
        check("token probes: the harness raises nothing on the slide — no VISIBLE FROM FRAME 0 for the empty frame (read again by selector, it was the legend), "
              "and the bar is reported as the chart's mark", not tkk, tkk)
        # ── a director's scene is exempt from one axis per slide; the auto-planned beats beside it are not
        sdeck2 = os.path.join(tmp, "scene-axis")
        sspecs = build_scene_axis(sdeck2)
        ps2 = run([sdeck2, "--json", "--out", os.path.join(tmp, "sceneaxissheets")])
        try:
            sx = {r["file"]: r for r in json.loads(ps2.stdout)}
        except ValueError:
            check("scene axis: harness --json parses", False, (ps2.stdout + ps2.stderr)[-800:])
            sx = None
        if sx:
            import check_motion
            sk2 = {f: sorted({x["kind"] for x in r.get("findings") or []}) for f, r in sx.items()}
            r = sx["01-scene.html"]
            check("scene axis (a): shapes of a director's scene rising under a title that wipes in from the left are not MIXED DIRECTION — the slide keeps its title's axis, even with a travel token shifting every positional selector",
                  r.get("axis") == "x/left" and r.get("travel") == {"left": 2} and "MIXED DIRECTION" not in sk2[r["file"]], (r.get("axis"), r.get("travel"), sk2[r["file"]]))
            r = sx["02-auto.html"]
            check("scene axis (a, control): the same shapes planned by the engine instead of a director are MIXED DIRECTION — the four shapes are seen rising",
                  r.get("axis") == "mixed" and r.get("travel") == {"left": 2, "up": 4} and "MIXED DIRECTION" in sk2[r["file"]], (r.get("axis"), r.get("travel"), sk2[r["file"]]))
            r = sx["03-scene-mixed.html"]
            check("scene axis (b): on a directed slide the auto-planned beats must still share one axis — an eyebrow from the left and a rising title are MIXED DIRECTION, the scene's shapes left out",
                  r.get("axis") == "mixed" and r.get("travel") == {"left": 1, "up": 1} and "MIXED DIRECTION" in sk2[r["file"]], (r.get("axis"), r.get("travel"), sk2[r["file"]]))
            r = sx["04-scene-still.html"]
            check("scene axis: a directed slide whose auto-planned beats only fade has no axis (it counts as none in a run)",
                  r.get("axis") is None and not r.get("travel") and "MIXED DIRECTION" not in sk2[r["file"]], (r.get("axis"), r.get("travel"), sk2[r["file"]]))
            r = ax["08-mixed.html"] if ax else {}
            check("scene axis (c): an ordinary slide that mixes axes is still MIXED DIRECTION", r.get("axis") == "mixed", r.get("axis"))
            # (d) the plan checks read the same four slides the same way
            plan_mixed = {f: bool(choreograph.slide_axis_findings(sp)) for f, sp in sspecs.items()}
            pf_mixed = {f: any("mixed direction" in x for x in check_motion.plan_findings(sp)) for f, sp in sspecs.items()}
            measured = {f: sx[f].get("axis") == "mixed" for f in sspecs}
            check("scene axis (d): slide_axis_findings and check_motion.plan_findings agree with the harness on every slide (02 and 03 mix; 01 and 04 do not)",
                  plan_mixed == measured == pf_mixed == {"01-scene.html": False, "02-auto.html": True, "03-scene-mixed.html": True, "04-scene-still.html": False},
                  (plan_mixed, pf_mixed, measured))
            judged = {f: choreograph.judged_axis(sp) for f, sp in sspecs.items() if f != "03-scene-mixed.html"}
            check("scene axis (d): the streak rule counts a directed slide with the axis the harness measures on it (its auto-planned beats), an ordinary one with its recorded axis",
                  {f: (f"{a[0]}/{a[1]}" if a else None) for f, a in judged.items()} == {f: sx[f].get("axis") if f != "02-auto.html" else "x/left" for f in judged}, judged)
            lefts = [dict(sspecs["01-scene.html"], file=f"{k:02d}-l.html", scene=None, beats=sspecs["01-scene.html"]["beats"][:2]) for k in range(1, 4)]
            run_still = {"slides": lefts + [sspecs["04-scene-still.html"], dict(lefts[0], file="05-l.html")]}
            run_dir = {"slides": lefts + [dict(sspecs["01-scene.html"], file="04-d.html")]}
            run_plain = {"slides": lefts + [dict(sspecs["04-scene-still.html"], scene=None), dict(lefts[0], file="05-l.html")]}
            check("scene axis (d): a directed slide whose auto beats only fade breaks a run of slides from the left; one whose title wipes from the left extends it (4th in a row); the same slide without its scene extends it",
                  not choreograph.axis_findings(run_still) and list(choreograph.axis_findings(run_dir)) == ["04-d.html"]
                  and "05-l.html" in choreograph.axis_findings(run_plain),
                  (choreograph.axis_findings(run_still), choreograph.axis_findings(run_dir), choreograph.axis_findings(run_plain)))
        # ── a mark a later one is drawn over (2026-12-24)
        cov = covered_cases()
        check("covered later: a ring a disc fills, and one a disc touches, landed when they stood still, not when the disc came",
              cov["filled"] is not None and cov["touched"] is not None and cov["edge to edge"] is not None and max(cov["filled"], cov["touched"], cov["edge to edge"]) <= 9, cov)
        check("covered later: a line is as thick as its stroke, and does not hide a mark that still moves",
              cov["a thick line across it"] is not None and cov["the same line, its thickness unknown"] is None
              and cov["still moving when the line comes"] is None, cov)
        check("covered later: a mark that never came, still moves, comes late, or jumps as it is covered is still late",
              all(cov[k] is None for k in ("never came before the disc", "still moving when the disc comes", "comes late", "jumps with the touch", "no covering mark")), cov)
        vdeck = os.path.join(tmp, "covered")
        build_covered(vdeck)
        pcv = run([vdeck, "--json", "--out", os.path.join(tmp, "coveredsheets")])
        try:
            vk = {r["file"]: sorted({x["kind"] for x in r.get("findings") or []}) for r in json.loads(pcv.stdout)}
        except (ValueError, KeyError):
            vk = {"?": [(pcv.stdout + pcv.stderr)[-300:]]}
        check("covered later: in the browser too, no LANDS AT THE END on either slide", len(vk) == 2 and not any("LANDS AT THE END" in k for k in vk.values()), vk)
        words = standin_words(vdeck)
        check("carry: the words on a travelling card keep their own colours", words[0] == words[1] and len(set(words[0])) == 3, words)
        if shutil.which("pgrep"):
            seen, left = interrupted(vdeck)
            check("an interrupted run takes its workers with it: none is left 10 s after it was killed", len(seen) >= 2 and not left, (seen, left))
        # ── an element's own transform is the base of every move (2026-12)
        cdeck2 = os.path.join(tmp, "centred")
        build_centred(cdeck2)
        off = centred_seek(cdeck2)
        check("centred labels: an element centred by translate(-50%) on a fractional box sits exactly where the static slide has it once its move is over — "
              "before the restore (GSAP's own read of that transform left it up to a quarter of a pixel off)",
              all(max(v) <= 0.002 for v in off.values()), off)
        pcn = run([cdeck2, "--json", "--out", os.path.join(tmp, "centredsheets")])
        try:
            cres = {r["file"]: r for r in json.loads(pcn.stdout)}
            ck = sorted({x["kind"] for x in cres["01-centred.html"].get("findings") or []})
        except (ValueError, KeyError):
            cres, ck = {}, [(pcn.stdout + pcn.stderr)[-300:]]
        check("centred labels: the harness sees them land with their beat — no LANDS AT THE END, nothing at all", not ck, ck)
        late = cres.get("02-ends-off-grid.html") or {}
        row = next((r for r in late.get("rows") or [] if r["id"] == "b"), {})
        check("the end of the timeline is sampled whatever the step: a sideways move that ends there, between two 50 ms steps, lands at 0.73 s — not \"only at the restore\"",
              late and not late.get("findings") and row.get("landed_at") == 0.73, (late.get("findings"), row))
        # ── the 2026-12 left-overs: a snap without its streak, bounded title cascades, a stable rest frame
        fdeck = os.path.join(tmp, "fixes")
        build_fixes(fdeck)
        fx = fix_seek(fdeck)
        pf = run([fdeck, "--json", "--out", os.path.join(tmp, "fixsheets")])
        try:
            fr = {r["file"]: r for r in json.loads(pf.stdout)}
        except ValueError:
            check("fixes: harness --json parses", False, (pf.stdout + pf.stderr)[-800:])
            fr = None
        if fr:
            sn, sp_ = fx["02-snap.html"], fx["03-snap-playful.html"]
            check("snap (corporate): no streak — no filter at any moment, the title sets off 160 px to the side and is within 2 px of its place at 0.5 s",
                  sn["start"][2] == "none" and abs(sn["start"][0] + 160) < 0.5 and abs(sn["at_0_5"][0]) < 2 and sn["at_0_5"][2] == "none", sn)
            check("snap (playful): where text may be more than moved and faded the streak and the longer travel stay",
                  sp_["start"][2].startswith("blur(") and sp_["start"][0] <= -239, sp_)
            c4, c5 = fx["04-cascade.html"], fx["05-cascade-free.html"]
            spans = lambda c: {k: round(v[1] - v[0], 3) for k, v in c.items() if v}
            # (first unit setting off → last unit done: the bound plus one unit's own duration — 0.18 s a word, 0.35 s a masked word or line)
            check("title cascade: with `spread` the last word or line sets off within it (0.23 s words, 0.08 s masked words, 0.1 s lines); without, the gesture's own cascade",
                  spans(c4).get("w", 9) <= 0.23 + 0.185 and spans(c4).get("m", 9) <= 0.08 + 0.355 and spans(c4).get("l", 9) <= 0.10 + 0.355
                  and spans(c5).get("w", 0) > 0.5 and spans(c5).get("m", 0) > 0.7 and spans(c5).get("l", 0) > 0.5, (spans(c4), spans(c5)))
            check("title cascade: every one of the three bounded titles has landed by 0.5 s (title_at), and the unbounded ones have not",
                  fr["04-cascade.html"].get("title_at") is not None and fr["04-cascade.html"]["title_at"] <= 0.5 and fr["05-cascade-free.html"]["title_at"] > 0.5,
                  (fr["04-cascade.html"].get("title_at"), fr["05-cascade-free.html"].get("title_at")))
            base2 = os.path.join(tmp, "drift-baseline.json")
            run([fdeck, "06-drift.html", "--baseline", base2, "--out", os.path.join(tmp, "fixsheets")])
            again = [run([fdeck, "06-drift.html", "--baseline", base2, "--out", os.path.join(tmp, "fixsheets")]).stdout for _ in range(2)]
            check("baseline: the rest frame of a slide with idle drift is the same on every launch (the idle timeline is held at its first frame)",
                  all("1/1 slide(s) identical" in o and "BASELINE CHANGED" not in o for o in again), again[-1][-300:])
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
