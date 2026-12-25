#!/usr/bin/env python3
"""deck-motion gate — run from validate_all.sh (browser stage; skipped with --fast).

M1 (viewer):
  assemble_deck   a deck WITHOUT the §1 opt-in gets today's plain viewer byte-for-byte and
                  no motion/ folder; a deck WITH it gets the two-stage viewer + motion/viewer.js,
                  the pack's transition (deck override honoured), and deck-metadata records it.
  brief fallback  no deck-state `motion` field + a `- **Motion:** yes · zoom-through · steps`
                  line in deck-brief.md → motion viewer with those settings.
  viewer (browser) ArrowRight/ArrowLeft/Home/End move the counter and the active stage;
                  the next slide is preloaded in the idle stage; ?static=1 reaches the frames.

M2 (choreography + static equivalence) extends this file.

M4 (presenter steps): the planner's grouping and its deck budget on synthetic slides; on a real
deck the stepped slide's settled steps (`?step=k`), play ≡ seek, the end state, and the viewer's
toggle — off by default, forward and back through the steps with real key presses.

M5 (an element that travels across the cut): the pair rules on synthetic measurements — every
refusal by its name, whole painted pixels, one element per cut, the owner beat on arrival and
not counting; on a seeded six-slide deck (plain HTML, whatever pack is active) the plan, the
stale-pair check, a --files re-run that pulls the neighbour in, re-assembly keeping the cut; and
in the viewer the carry cut forward and back held frame by frame, a jump, the static deck,
reduced motion, real key presses with stepping on, a slide left in mid-build, the end state.

Usage:  python3 scripts/test_motion.py [--no-browser]
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from ds_config import load  # noqa: E402
import assemble_deck  # noqa: E402
import choreograph  # noqa: E402
import stall_guard  # noqa: E402

SLIDE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>s</title></head>
<body style="margin:0;background:#fff"><div id="slide" style="width:1920px;height:1080px;font:64px sans-serif">Slide {n}</div></body></html>
"""


# A chart whose parts are marked, as a designer writes one: the <svg> is a picture (role="img": most
# packs list that under `never`), the gridline and axis labels carry no mark (the frame), the first
# bar is the point. Beside it the same chart held still by hand.
CHART_FIXTURE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>c</title></head>
<body style="margin:0;background:#fff"><div id="slide" style="position:relative;width:1920px;height:1080px;font:32px sans-serif">
<h1 style="position:absolute;left:80px;top:60px;margin:0;font-size:64px">Revenue by quarter</h1>
<svg role="img" aria-label="chart" viewBox="0 0 1200 500" style="position:absolute;left:80px;top:220px;width:1200px;height:500px">
  <line x1="0" y1="400" x2="1200" y2="400" stroke="#888" stroke-width="2"/>
  <text x="120" y="440" font-size="24" text-anchor="middle">Q1</text><text x="320" y="440" font-size="24" text-anchor="middle">Q2</text>
  <g data-chart-part="mark" data-chart-focus><rect x="60" y="150" width="120" height="250" fill="#333"/></g>
  <rect x="260" y="250" width="120" height="150" fill="none" stroke="#333" stroke-width="2" data-chart-part="mark"/>
  <rect x="460" y="200" width="120" height="200" fill="none" stroke="#333" stroke-width="2" data-chart-part="mark"/>
  <text x="120" y="136" font-size="24" text-anchor="middle" data-chart-part="label">25</text>
  <polyline points="640,300 800,260 960,280 1120,180" fill="none" stroke="#333" stroke-width="4" stroke-dasharray="10 8" data-chart-part="mark"/>
  <circle cx="1000" cy="80" r="60" fill="none" stroke="#333" stroke-width="16" stroke-dasharray="188.5 377" transform="rotate(-90 1000 80)" data-chart-part="mark"/>
  <g data-chart-part="annotation"><path d="M 190 140 L 250 80" fill="none" stroke="#333" stroke-width="3"/><text x="260" y="84" font-size="24">Launch</text></g>
</svg>
<div data-motion="none" style="position:absolute;left:1340px;top:220px;width:480px;height:400px"><svg viewBox="0 0 480 400" style="width:480px;height:400px">
  <rect x="40" y="100" width="120" height="300" fill="#333" data-chart-part="mark"/><text x="100" y="80" font-size="24" text-anchor="middle" data-chart-part="label">9</text></svg></div>
</div></body></html>
"""

# ── M5 · a deck with carried pairs, in plain HTML (no pack class: any active pack classifies it) ──
#   01 → 02   a 64 × 64 tile, from a side panel into the second of three cards (a stepped slide:
#             the card that owns the tile must play on arrival)
#   03 → 04   a number at the same font size, into a card
#   04 → 05   the same words at 96 px and at 48 px: refused (text is never scaled)
#   04        a mark with no partner
_C_HEAD = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>c</title></head>\n<body style="margin:0;background:#fff">'
           '<div id="slide" style="position:relative;width:1920px;height:1080px;font:28px sans-serif;overflow:hidden">\n')
_C_TAIL = '</div></body></html>\n'
_C_TILE = '<div data-carry="mark" style="width:64px;height:64px;background:#333;border-radius:12px;margin-bottom:20px"></div>'


def _c_card(x, y, head, body, extra=""):
    return (f'<div style="position:absolute;left:{x}px;top:{y}px;width:480px;height:420px;border:2px solid #999;border-radius:16px;padding:32px;box-sizing:border-box">'
            f'{extra}<h3 style="margin:0 0 12px;font-size:36px">{head}</h3><p style="margin:0;font-size:24px">{body}</p></div>')


CARRY_SLIDES = {
    "01-build.html": '<div style="position:absolute;left:0;top:0;width:520px;height:1080px;background:#eee"></div>\n'
                     '<div style="position:absolute;left:120px;top:200px;width:320px">' + _C_TILE + '<h1 style="margin:0;font-size:56px">Build is where it shows</h1></div>\n'
                     '<p style="position:absolute;left:640px;top:220px;width:1100px;margin:0;font-size:32px">Every sprint ends in something a user can open.</p>\n'
                     '<p style="position:absolute;left:640px;top:420px;width:1100px;margin:0;font-size:32px">The backlog is ordered by what the client asked for last.</p>\n',
    "02-pillars.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">Three pillars carry it</h1>\n'
                       + _c_card(120, 300, "Plan", "What we agree before we start.") + "\n" + _c_card(720, 300, "Build", "What the team ships every sprint.", _C_TILE) + "\n"
                       + _c_card(1320, 300, "Run", "What stays after we leave.") + "\n",
    "03-number.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">One number explains the case</h1>\n'
                      '<div style="position:absolute;left:120px;top:620px;width:700px"><div data-carry="hours" style="font-size:56px;font-weight:700;line-height:1.05">1,900h</div>'
                      '<p style="margin:8px 0 0;font-size:24px">analyst hours returned per quarter</p></div>\n'
                      '<p style="position:absolute;left:120px;top:260px;width:1200px;margin:0;font-size:32px">Analysts who rebuilt spreadsheets every morning now open a dashboard.</p>\n'
                      '<p style="position:absolute;left:120px;top:380px;width:1200px;margin:0;font-size:32px">The work moved from collection to interpretation.</p>\n'
                      '<p style="position:absolute;left:120px;top:500px;width:1200px;margin:0;font-size:32px">Two markets are live, five follow.</p>\n',
    "04-facts.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">Scale that de-risks a programme</h1>\n'
                     + _c_card(1100, 260, "Returned", "per quarter, across two markets", '<div data-carry="hours" style="font-size:56px;font-weight:700;line-height:1">1,900h</div>') + "\n"
                     '<div data-carry="model" style="position:absolute;left:120px;top:760px;font-size:96px;font-weight:700">Delivery model</div>\n'
                     '<div data-carry="lonely" style="position:absolute;left:120px;top:300px;width:40px;height:40px;background:#666"></div>\n',
    "05-model.html": '<h1 data-carry="model" style="position:absolute;left:120px;top:80px;margin:0;font-size:48px;font-weight:700">Delivery model</h1>\n'
                     '<p style="position:absolute;left:120px;top:260px;width:1200px;margin:0;font-size:32px">One team, one backlog, one release train.</p>\n',
    "06-close.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">What happens next</h1>\n'
                     '<p style="position:absolute;left:120px;top:260px;width:1200px;margin:0;font-size:32px">A two-week start, then the first release.</p>\n',
}

# ── 2026-12 · a point inside a beat, rows inside a card (plain HTML: any active pack classifies them) ──
_N_HEAD = _C_HEAD
_N_ROW = ('<div class="row" style="display:grid;grid-template-columns:72px 1fr;padding:18px 0;border-top:1px solid #ccc">'
          '<span style="font-weight:700">{k}</span><div><p style="margin:0;font-size:28px;font-weight:700">{item}</p>'
          '<p style="margin:0;font-size:22px">{why}</p></div></div>')


def _n_panel(head, rows, extra=""):
    return ('<div class="panel" style="flex:1;background:#eee;padding:40px;height:720px;box-sizing:border-box">'
            f'<h2 style="margin:0 0 20px;font-size:40px">{head}</h2>{extra}<div class="rows">'
            + "".join(_N_ROW.format(k=k, item=i, why=w) for k, i, w in rows) + '</div></div>')


_N_ROWS_A = [("ES", "Spain hub", "Runs the nightly close"), ("SE", "Sweden hub", "Owns the tax engine"), ("IT", "Italy hub", "Hosts the data lake"),
             ("PL", "Poland hub", "Builds the new ledger"), ("BE", "Belgium hub", "Moves in the spring")]
_N_ROWS_B = [("01", "Faster close", "Three days instead of nine"), ("02", "One ledger", "No more reconciliations"), ("03", "Fewer tools", "Eleven licences retired"),
             ("04", "Audit ready", "Every journal traced"), ("05", "Lower cost", "Run cost down a third")]


def _n_card(x, body_attr=""):
    return (f'<div class="card" style="width:520px;height:460px;border:2px solid #999;border-radius:16px;padding:32px;box-sizing:border-box">'
            f'<h3 style="margin:0 0 12px;font-size:36px">Card {x}</h3><p style="margin:0 0 12px;font-size:24px">What this card is about.</p>'
            f'<p{body_attr} style="margin:0;font-size:24px">The line that carries card {x}.</p></div>')


NESTED_SLIDES = {
    "01-panels.html": '<h1 style="position:absolute;left:120px;top:70px;margin:0;font-size:60px">Five hubs, five reasons to stay</h1>\n'
                      '<div style="position:absolute;left:120px;top:220px;width:1680px;display:flex;gap:40px">'
                      + _n_panel("Where we run", _N_ROWS_A) + _n_panel("Why it pays", _N_ROWS_B) + '</div>\n',
    "02-title-word.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">Revenue grew <span data-motion="emphasis">twice as fast</span></h1>\n'
                          '<p style="position:absolute;left:120px;top:260px;width:1200px;margin:0;font-size:32px">Two markets carried the year.</p>\n'
                          '<p style="position:absolute;left:120px;top:380px;width:1200px;margin:0;font-size:32px">The third opens in spring.</p>\n',
    "03-card-line.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">Two ways to start</h1>\n'
                         '<div style="position:absolute;left:120px;top:300px;display:flex;gap:60px">' + _n_card(1) + _n_card(2, ' data-motion="emphasis"') + '</div>\n',
    "04-card-three.html": '<h1 style="position:absolute;left:120px;top:80px;margin:0;font-size:64px">Three ways to start</h1>\n'
                          '<div style="position:absolute;left:120px;top:300px;display:flex;gap:40px">' + _n_card(1) + _n_card(2, ' data-motion="emphasis"') + _n_card(3) + '</div>\n',
}

GUARD = None   # stall_guard.Guard, armed in main(): a wait that never ends fails the run with the line it is stuck on


def run(args, **kw):
    if GUARD:
        GUARD.tick(limit=330)       # the subprocess brings its own bound (300 s)
    try:
        return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=300, **kw)
    finally:
        if GUARD:
            GUARD.tick()


def make_deck(root, ds, motion=None, brief_motion=None):
    deck = os.path.join(root, "deck")
    os.makedirs(deck)
    files = ["01-one.html", "02-two.html", "03-three.html"]
    for n, f in enumerate(files, 1):
        open(os.path.join(deck, f), "w", encoding="utf-8").write(SLIDE.format(n=n))
    state = {"deck": "Motion Test", "design_system": ds.root,
             "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": "01-cover",
                         "visual": "none"} for n, f in enumerate(files, 1)]}
    if motion is not None:
        state["motion"] = motion
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
    brief = ["# Deck Brief — Motion Test", "", "## Intake", "- **Audience:** executive",
             "- **Outcome:** pitch", "- **Length:** 3 slides", "- **Context:** test"]
    if brief_motion:
        brief.append(f"- **Motion:** {brief_motion}")
    open(os.path.join(deck, "deck-brief.md"), "w", encoding="utf-8").write("\n".join(brief) + "\n")
    return deck, files


def dry_run(ds, tpls):
    """choreograph --dry-run over `tpls` in ONE browser launch → (plans, completed process)."""
    p = run([os.path.join(HERE, "choreograph.py"), "--dry-run", "--json", "--stats", "--files"] + tpls,
            env={**os.environ, "DECK_DESIGN_SYSTEM": ds.root})
    try:
        raw = p.stdout
        plans = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])["slides"]
    except Exception:
        plans = []
    return plans, p


# Fixture templates are picked from the ACTIVE pack by STRUCTURE — what a template's dry-run
# plan shows — never by file name: 08-product-cards, 12-process-flow-diagram and
# 26-key-differentiators-grid were one pack's names, and every other pack failed at
# new_slide.py (2026-10-28). role → (what the shape is, in words; predicate over
# [(role, n, effect)] beats).
FIXTURE_SHAPES = {
    "cards": ("≥ 3 cards and ≥ 3 quantities, one of them counting",
              lambda r: any(ro == "card" and n >= 3 for ro, n, _ in r)
              and sum(n for ro, n, fx in r if ro == "kpi" and fx in ("count-up", "fade-up")) >= 3 and any(fx == "count-up" for _, _, fx in r)),
    "flow": ("an SVG of ≥ 4 boxes with connectors",
             lambda r: any(ro == "svg-card" and n >= 4 for ro, n, _ in r) and any(ro == "connector" for ro, _, _ in r)),
    "grid": ("≥ 5 cards", lambda r: sum(n for ro, n, _ in r if ro == "card") >= 5),
    "pipeline": ("svg-card groups + connectors",
                 lambda r: any(ro == "svg-card" and n >= 2 for ro, n, _ in r) and any(ro == "connector" for ro, _, _ in r)),
    "table": ("a staggered row group", lambda r: any(ro == "row" and n >= 2 for ro, n, _ in r)),
}


def pick_fixtures(ds, plans, wanted=tuple(FIXTURE_SHAPES)):
    """{role: template stem or None}: the first template in name order whose plan has the
    shape FIXTURE_SHAPES[role] asks for; `cover` is the pack's own cover template."""
    def shape(s_):
        return [(b["role"], b.get("n", 1), b["effect"]) for b in s_["beats"]]
    out = {"cover": ds.pick_template("cover")}
    for role in wanted:
        pred = FIXTURE_SHAPES[role][1]
        out[role] = next((os.path.splitext(s_["file"])[0] for s_ in plans if pred(shape(s_))), None)
    return out


def template_override(mo, stem):
    """The pack's motion.templateOverrides entry for a stem, the way choreograph.py looks it
    up (a variant inherits from its base stem)."""
    import re
    overrides = mo.get("templateOverrides") or {}
    for key in (stem, re.sub(r"-(focal|asymmetric|compact|enhanced|featured|minimal|dark|classic|panel)$", "", stem or "")):
        if key and isinstance(overrides.get(key), dict):
            return overrides[key]
    return {}


def plan_checks(check):
    """The planner's rules on synthetic slides: pure Python, no browser, no pack."""
    def region(role, n, x, y, w, h, text, font=24):
        sel = f"#slide > :nth-child(1) > :nth-child({n})"
        return {"role": role, "sel": sel, "box": {"x": x, "y": y, "w": w, "h": h}, "text": text, "fontPx": font}

    def classified(regions):
        return {"canvas": [1920, 1080], "template": "t", "regions": regions, "dark": False, "explicitEmphasis": None,
                "loudest": next((r["sel"] for r in sorted(regions, key=lambda r: -r.get("fontPx", 0)) if r["role"] == "kpi"), None),
                "allText": [{"sel": r["sel"], "text": r["text"], "role": r["role"], "fontPx": r.get("fontPx", 0)} for r in regions]}

    def pack(personality, level="cinematic"):
        return {"personality": personality, "level": level, "entranceBudgetMs": 1600, "variety": "rotate",
                "allowedEffects": ["fade", "fade-up", "fade-left", "rise", "wipe-right", "wipe-up", "wipe-down", "words", "words-mask", "lines-mask",
                                   "spring", "whip", "slam", "snap", "rise-rotate", "grow-y", "grow-x", "draw", "count-up", "lift", "settle"],
                "roleEffects": {"title": ["words", "words-mask"], "hero-title": ["slam", "snap", "rise-rotate"], "kpi": "count-up",
                                "card": ["rise", "spring"], "text": ["fade-up", "whip"], "eyebrow": "fade", "subtitle": "fade"}}

    def title_slide():
        return classified([region("eyebrow", 1, 80, 60, 300, 24, "Section"), region("title", 2, 80, 100, 900, 80, "A short title", 64),
                           region("text", 3, 80, 300, 900, 200, "Body text of the slide")])

    def deck_of(personality, n=8, link=None):
        deck, prev, specs = {"hero": {}, "order": [f"{i:02d}-s.html" for i in range(1, n + 1)]}, {}, []
        for i in range(1, n + 1):
            specs.append(choreograph.build_spec(title_slide(), pack(personality), f"{i:02d}-s.html", "t", "h", slide_n=i,
                                                prev_choices=prev, hero=True, deck=deck, link=link))
        return specs

    def heroes(specs):
        return [i for i, sp in enumerate(specs) if any(b["effect"] in choreograph.HERO_GESTURES for b in sp["beats"])]

    # a point inside a beat (2026-12): no silent hold — the title word is split out; an icon in the title is said to land with it
    t_sel = "#slide > :nth-child(1) > :nth-child(2)"
    for what, info, want in (("a word of the title", {"text": "twice as fast", "inline": True}, "last"),
                             ("an icon inside the title", {"text": "", "inline": False}, "with-parent")):
        c = title_slide()
        c["explicitEmphasis"] = t_sel + " > :nth-child(2)"
        c["emphasisInfo"] = dict(info, sel=c["explicitEmphasis"], box={"x": 400, "y": 100, "w": 200, "h": 80})
        sp = choreograph.build_spec(c, pack("corporate"), "02-s.html", "t", "h", slide_n=2)
        title = [b for b in sp["beats"] if b["role"] == "title"]
        own = [b for b in sp["beats"] if b["sel"] == c["explicitEmphasis"]]
        line = "\n".join(choreograph.summary_lines({"slides": [dict(sp, file="02-s.html")]}))
        ok = (sp["effects"].get("emphasis") == want and title and title[0]["at"] <= 0.2
              and (bool(own) and own[0] is sp["beats"][-1] if want == "last" else (not own and sp["emphasis"].get("via") == t_sel and "(lands with parent)" in line)))
        check(f"emphasis on {what} (corporate): {'split out, it lands last' if want == 'last' else 'it lands with the title, and the summary says so'}",
              ok, (sp["effects"].get("emphasis"), sp.get("emphasis"), [(b["role"], b["at"]) for b in sp["beats"]], line[-160:]))

    for name, budget in (("corporate", 1), ("premium", 1), ("playful", 2), ("energetic", 3)):
        specs = deck_of(name)
        hs = heroes(specs)
        check(f"hero budget: an 8-slide {name} deck of hero slides plans {budget} hero gesture(s), never on adjacent slides",
              len(hs) == budget and all(b - a > 1 for a, b in zip(hs, hs[1:])) and not choreograph.hero_findings({"language": {"name": name}, "slides": specs}),
              json.dumps([[b["effect"] for b in sp["beats"] if b["role"] == "title"] for sp in specs]))
    for name in ("corporate", "premium"):
        fx = {b["effect"] for sp in deck_of(name) for b in sp["beats"]}
        check(f"no transformed text: a {name} plan never holds slam or rise-rotate (text translates and fades, nothing else)",
              not (fx & choreograph.TEXT_TRANSFORM_GESTURES), sorted(fx))
    fx = {b["effect"] for sp in deck_of("energetic") for b in sp["beats"]}
    check("no transformed text: energetic keeps its slam / rise-rotate", bool(fx & choreograph.TEXT_TRANSFORM_GESTURES), sorted(fx))
    check("cuts: the `proof` link is a crossfade for corporate and premium, the zoom-blur elsewhere",
          deck_of("corporate", 3, "proof")[2]["transition_in"] == "crossfade" and deck_of("premium", 3, "proof")[2]["transition_in"] == "crossfade"
          and deck_of("playful", 3, "proof")[2]["transition_in"] == "zoom-blur")
    over = choreograph.build_spec(title_slide(), pack("corporate"), "02-s.html", "t", "h", slide_n=2, slide_override={"transition_in": "zoom-through"})
    check("cuts: a zoom asked for by a slide override is calmed too", over["transition_in"] == "crossfade", over["transition_in"])
    ov = choreograph.slide_overrides({"slides": [{"file": "02-s.html", "transition_in": "push"},
                                                  {"file": "03-s.html", "transition_in": "push", "motion": {"transition_in": "wipe"}}]})
    top = choreograph.build_spec(title_slide(), pack("playful"), "02-s.html", "t", "h", slide_n=2, slide_override=ov["02-s.html"])
    check("deck-state: a slide's transition_in at the entry's top level (outside `motion`) is read as motion.transition_in; one inside `motion` wins",
          ov["02-s.html"].get("transition_in") == "push" and ov["03-s.html"].get("transition_in") == "wipe" and str(top["transition_in"]).startswith("push"),
          (ov, top["transition_in"]))
    # a hero slide's calm title is on screen by 0.5 s: first on stage, 0.35 s at most, never a long word waterfall
    for name in ("corporate", "premium"):
        specs = deck_of(name)
        calm = [b for sp in specs for b in sp["beats"] if b["role"] == "title" and b["effect"] not in choreograph.HERO_GESTURES]
        check(f"hook: every calm title on a {name} hero slide starts by 0.15 s and lasts ≤ {choreograph.QUICK_TITLE_S} s (legible by 0.5 s)",
              len(calm) >= 6 and all(b["at"] <= 0.15 + 1e-6 and b["dur"] <= choreograph.QUICK_TITLE_S + 1e-6 for b in calm),
              [(b["effect"], b["at"], b["dur"]) for b in calm])
    long = title_slide(); long["regions"][1] = dict(long["regions"][1], text="A much longer title of seven words here")
    sp = choreograph.build_spec(long, pack("corporate"), "03-s.html", "t", "h", slide_n=3, hero=True, deck={"hero": {"01-s.html": "snap"}, "order": ["01-s.html", "02-s.html", "03-s.html"]})
    tb = [b for b in sp["beats"] if b["role"] == "title"][0]
    check("hook: a calm hero title of more than three words rises line by line, not word by word", tb["effect"] == "lines-mask" and tb["at"] <= 0.15 + 1e-6, tb)
    # the hook on ordinary slides (2026-12): the title sets off with the first beat and its last word has landed by 0.5 s;
    # the body keeps the times the waterfall gave it
    for n_, fx_ in ((4, "words"), (5, "words-mask")):
        plain = choreograph.build_spec(title_slide(), pack("corporate"), f"{n_:02d}-s.html", "t", "h", slide_n=n_)
        by_ = {b["role"]: b for b in plain["beats"]}
        tb = by_["title"]
        check(f"hook: on an ordinary slide a `{fx_}` title starts with the first beat, lasts no longer than the first half second leaves it and bounds its cascade",
              tb["effect"] == fx_ and tb["at"] == by_["eyebrow"]["at"] == 0.15 and tb["dur"] <= choreograph.TITLE_BY_S - tb["at"] + 1e-6
              and 0.08 <= tb.get("spread", 0) <= choreograph.TITLE_BY_S - tb["at"] - (0.1 if fx_ == "words" else 0.24) + 1e-6, tb)
        check(f"hook ({fx_}): the body is not hurried — it starts where the waterfall put it, after the title has landed",
              by_["text"]["at"] >= choreograph.TITLE_BY_S and plain["total_ms"] >= 800, (by_["text"]["at"], plain["total_ms"]))
    labels = title_slide(); labels["regions"] = [region("eyebrow", 7, 80, 300, 300, 24, "Column one"), region("eyebrow", 8, 700, 300, 300, 24, "Column two")] + labels["regions"]
    sp = choreograph.build_spec(labels, pack("corporate"), "04-s.html", "t", "h", slide_n=4)
    tb = [b for b in sp["beats"] if b["role"] == "title"][0]
    check("hook: under three eyebrows the title no longer waits its turn — it is first on stage and the column labels follow it",
          tb["at"] == 0.15 and sorted(b["at"] for b in sp["beats"] if b["role"] == "eyebrow")[1] > tb["at"], [(b["role"], b["at"]) for b in sp["beats"]])
    wiped = choreograph.build_spec(title_slide(), dict(pack("corporate"), roleEffects=dict(pack("corporate")["roleEffects"], title="wipe-right", text="fade")),
                                   "04-s.html", "t", "h", slide_n=4, slide_override={"dir": "left"})
    tb = [b for b in wiped["beats"] if b["role"] == "title"][0]
    check("hook: a title that is one gesture (a wipe) keeps its own weight and takes no cascade bound", tb["effect"] == "wipe-right" and tb["at"] == 0.15 and tb["dur"] > choreograph.QUICK_TITLE_S
          and "spread" not in tb, tb)
    auto = choreograph.build_spec(title_slide(), pack("corporate", "auto"), "04-s.html", "t", "h", slide_n=4)
    tb = [b for b in auto["beats"] if b["role"] == "title"][0]
    check("hook (auto level): the title starts at 0 and has the whole half second", tb["at"] == 0.0 and tb["dur"] <= choreograph.TITLE_BY_S and tb.get("spread", 0) >= 0.2, tb)
    snap = [b for sp_ in deck_of("corporate") for b in sp_["beats"] if b["effect"] == "snap"]
    check("hook: a snap title in a corporate deck lasts at most 0.45 s (from 160 px it is in place by half a second)",
          len(snap) == 1 and snap[0]["dur"] <= choreograph.SNAP_S + 1e-6 and snap[0]["at"] <= 0.15 + 1e-6, snap)
    # a re-run of one slide starts from what the rest of the deck already spent
    specs = deck_of("corporate")
    deck = {"hero": dict(choreograph.hero_slides([sp for sp in specs if sp["file"] != "05-s.html"])), "order": [sp["file"] for sp in specs]}
    again = choreograph.build_spec(title_slide(), pack("corporate"), "05-s.html", "t", "h", slide_n=5, hero=True, deck=deck)
    check("hero budget: re-choreographing one slide cannot buy a second hero gesture", not heroes([again]), [b["effect"] for b in again["beats"]])

    # ── one number counts
    def kpi_slide(late_cards=False):
        rs = [region("title", 1, 80, 100, 900, 80, "Four numbers", 64)]
        for k in range(4):
            rs.append(region("kpi", 2 + k, 80 + 440 * k, 400, 300, 120, ["42%", "1,900", "73%", "12"][k], 120 if k == 2 else 80))
        return classified(rs)
    for level in ("cinematic", "auto"):
        sp = choreograph.build_spec(kpi_slide(), pack("corporate", level), "03-k.html", "t", "h", slide_n=3)
        cu = [b for b in sp["beats"] if b["effect"] == "count-up"]
        check(f"counters ({level}): of four numbers only the main one counts (the largest type), the others arrive at their value",
              len(cu) == 1 and cu[0]["sel"].endswith("nth-child(4)") and not isinstance(cu[0]["sel"], list)
              and sum(1 for b in sp["beats"] if b["role"] == "kpi" and b["effect"] != "count-up") >= 1,
              [(b["role"], b["effect"], b["sel"]) for b in sp["beats"]])
        check(f"counters ({level}): the count is over within {choreograph.COUNT_BY_S:.0f} s of the slide starting and fits the plan",
              cu and cu[0]["at"] + cu[0]["dur"] <= choreograph.COUNT_BY_S + 0.001 and cu[0]["dur"] >= 0.6
              and sp["total_ms"] >= int(round((cu[0]["at"] + cu[0]["dur"]) * 1000)) - 1, [(b["at"], b["dur"]) for b in cu])
    cls = kpi_slide(); cls["explicitEmphasis"] = cls["regions"][1]["sel"]
    sp = choreograph.build_spec(cls, pack("corporate"), "03-k.html", "t", "h", slide_n=3)
    cu = [b for b in sp["beats"] if b["effect"] == "count-up"]
    check("counters: the focal number is the one that counts, whatever its size", len(cu) == 1 and cu[0]["sel"] == cls["regions"][1]["sel"], cu)
    # the count-up cap (wave 2, 2026-12): 0.9 s by default; the count that IS the slide's point may run up to 1.2 s
    # (the plan's dur is then fitted: the point lands last and is still over by COUNT_BY_S; the digits' cap is the runtime's)
    rt = open(choreograph.RUNTIME_SRC, encoding="utf-8").read()
    check("counters: the count that is the slide's point is marked `point`; the runtime lets its digits run up to 1.2 s (COUNT_POINT_S), any other count 0.9 s",
          cu and cu[0].get("point") is True and getattr(choreograph, "COUNT_POINT_S", 0) == 1.2 and choreograph.COUNT_S == 0.9
          and cu[0]["at"] + cu[0]["dur"] <= choreograph.COUNT_BY_S + 1e-6
          and "COUNT_POINT_S = 1.2" in rt and "COUNT_S = [0.5, 0.9]" in rt and "beat.point ? COUNT_POINT_S : COUNT_S[1]" in rt, cu)
    cls2 = kpi_slide(); cls2["explicitEmphasis"] = cls2["regions"][0]["sel"]       # the point is the title: the number is not it
    cu2 = [b for b in choreograph.build_spec(cls2, pack("corporate"), "03-k.html", "t", "h", slide_n=3)["beats"] if b["effect"] == "count-up"]
    check("counters: a count that is not the slide's point carries no `point` (its digits keep the 0.9 s cap)",
          len(cu2) == 1 and not cu2[0].get("point"), cu2)
    import check_motion
    bad = dict(sp, beats=sp["beats"] + [dict(cu[0], id="x9", sel=cls["regions"][3]["sel"], at=2.4)])
    pf = check_motion.plan_findings(bad)
    check("check_motion: a plan with two counters, one ending after 2 s, fails on both counts",
          any("only the slide's main number counts" in x for x in pf) and any("is over within" in x for x in pf), pf)
    check("check_motion: the planner's own plan raises nothing", not check_motion.plan_findings(sp), check_motion.plan_findings(sp))
    slam = dict(sp, beats=[dict(sp["beats"][0], effect="slam")], language="corporate")
    check("check_motion: slam in a corporate plan fails (text may translate and fade, nothing else)",
          any("transforms text" in x for x in check_motion.plan_findings(slam)), check_motion.plan_findings(slam))
    # ── continuity across the cut
    a = title_slide(); b = title_slide(); b["regions"][1] = dict(b["regions"][1], text="Other words, same place")
    b["regions"][2] = dict(b["regions"][2], text="Another body altogether")
    sp = choreograph.build_spec(b, pack("corporate"), "02-s.html", "t", "h", slide_n=2, prev={"file": "01-s.html", "regions": a["regions"]})
    ids = {x["id"]: x for x in sp["beats"]}
    c = sp.get("carry") or {}
    check("continuity: the eyebrow with the same words in the same place is carried; the title at the same origin changes in place; the body is built",
          c.get("from") == "01-s.html" and [ids[i]["role"] for i in c.get("same", [])] == ["eyebrow"] and [ids[i]["role"] for i in c.get("place", [])] == ["title"]
          and sorted(ids[i]["role"] for i in sp.get("lead", [])) == ["eyebrow", "title"], c)
    moved = title_slide(); moved["regions"][1] = dict(moved["regions"][1], box={"x": 600, "y": 400, "w": 900, "h": 80}, text="Elsewhere")
    sp = choreograph.build_spec(moved, pack("corporate"), "02-s.html", "t", "h", slide_n=2, prev={"file": "01-s.html", "regions": a["regions"]})
    check("continuity: a title somewhere else is not carried", "title" not in [ {x["id"]: x for x in sp["beats"]}[i]["role"] for i in (sp.get("carry") or {}).get("place", [])], sp.get("carry"))
    # ── presenter steps: ideas, not elements ──
    def group(role, first, boxes, text="group"):
        sels = [f"#slide > :nth-child(2) > :nth-child({first + k})" for k in range(len(boxes))]
        bx = [{"x": b[0], "y": b[1], "w": b[2], "h": b[3]} for b in boxes]
        return {"role": role, "sel": sels, "n": len(sels), "boxes": bx, "text": text, "box": choreograph._union_box(bx)}

    def stepped(regions, **kw):
        cls = classified([r for r in regions if not isinstance(r["sel"], list)])
        cls["regions"] = regions
        return choreograph.build_spec(cls, pack("corporate"), kw.pop("file", "04-s.html"), "t", "h", slide_n=4, **kw)

    def stage_of(sp, role, k=None):
        """Which step (0-based) holds the beat of that role (member k, 1-based, of a group)."""
        ids = [b["id"] for b in sp["beats"] if b["role"] == role]
        want = {i if k is None else f"{i}#{k}" for i in ids}
        return next((g for g, st in enumerate(sp["_steps"]["steps"]) if want & set(st)), None)

    head = [region("eyebrow", 1, 80, 60, 300, 24, "Section"), region("title", 2, 80, 100, 1200, 80, "Three options compared", 64)]
    cols = [(80 + 600 * k, 300, 540, 500) for k in range(3)]
    three = stepped(head + [group("card", 10, cols)] + [region("kpi", 20 + k, 120 + 600 * k, 620, 200, 90, ["42%", "1,900", "73%"][k], 90 if k == 1 else 70) for k in range(3)]
                    + [region("text", 30, 80, 860, 1740, 60, "So the second option wins on every count")])
    pl = three["_steps"] or {}
    check("steps: three cards side by side are three steps — the title and the first column arrive together, each column brings its own number, the line under all three comes last",
          pl.get("kind") == "columns" and len(pl.get("steps") or []) == 3 and stage_of(three, "title") == 0 and stage_of(three, "eyebrow") == 0
          and [stage_of(three, "card", k) for k in (1, 2, 3)] == [0, 1, 2] and stage_of(three, "text") == 2
          and sorted(g for g in range(3) for st in [pl["steps"][g]] for a in st if a.split("#")[0] in {b["id"] for b in three["beats"] if b["role"] == "kpi"}) == [0, 1, 2],
          json.dumps(pl))
    check("steps: a spec is not stepped by build_spec alone — the candidate waits for the deck's budget", three["steps"] == [] and "_steps" not in choreograph.compact_spec(three))
    boxes4 = [(80 + 450 * k, 400, 380, 240) for k in range(4)]
    arrows = group("connector", 40, [(460 + 450 * k, 510, 70, 20) for k in range(3)], "arrows")
    flow = stepped(head + [group("svg-card", 10, boxes4, "stages"), arrows])
    pf_ = flow["_steps"] or {}
    cid = next(b["id"] for b in flow["beats"] if b["role"] == "connector")
    check("steps: four boxes in a line joined by arrows are a process — a step per stage, each arrow with the stage it leads to",
          pf_.get("kind") == "process" and len(pf_.get("steps") or []) == 4
          and [next(g for g, st in enumerate(pf_["steps"]) if f"{cid}#{k}" in st) for k in (1, 2, 3)] == [1, 2, 3], json.dumps(pf_))
    six = stepped(head + [group("svg-card", 10, [(60 + 300 * k, 400, 260, 200) for k in range(6)], "stages"),
                          group("connector", 40, [(320 + 300 * k, 490, 40, 20) for k in range(5)], "arrows")])
    check("steps: six stages are told two at a time (never more than four steps)", (six["_steps"] or {}).get("kind") == "process-bands" and len(six["_steps"]["steps"]) == 3, json.dumps(six["_steps"]))
    five = stepped(head + [group("card", 10, [(60 + 360 * k, 300, 330, 500) for k in range(5)])])
    grid = stepped(head + [group("card", 10, [(80 + 600 * (k % 3), 300 + 320 * (k // 3), 540, 280) for k in range(6)])])
    notitle = stepped([group("card", 10, cols)])
    check("steps: five cards in a row, a 2 × 3 grid and a slide without a title take no steps",
          five["_steps"] is None and grid["_steps"] is None and notitle["_steps"] is None, json.dumps([five["_steps"], grid["_steps"], notitle["_steps"]]))
    proof = stepped(head + [region("subtitle", 3, 80, 200, 1200, 40, "Adoption doubled in a year"), region("text", 4, 80, 300, 800, 200, "The claim, in a paragraph"),
                            region("chartBlock", 5, 960, 300, 860, 500, "chart"), region("kpi", 6, 960, 840, 300, 120, "73%", 120)])
    pp = proof["_steps"] or {}
    check("steps: a claim and its evidence are two steps — the words on arrival, the chart and the number on a press",
          pp.get("kind") == "proof" and len(pp.get("steps") or []) == 2 and stage_of(proof, "text") == 0 and stage_of(proof, "subtitle") == 0
          and stage_of(proof, "chartBlock") == 1 and stage_of(proof, "kpi") == 1, json.dumps(pp))
    bare = stepped([head[1], region("text", 4, 80, 300, 800, 200, "A paragraph and nothing to prove it")])
    check("steps: a title and a paragraph are one idea — no steps", bare["_steps"] is None, json.dumps(bare["_steps"]))
    # a figure that is not the ideas themselves is never shown in part; what sits inside something arrives with it
    two_cols = [(80, 300, 840, 400), (1000, 300, 840, 400)]
    bars5 = dict(group("svg-card", 40, [(80 + 352 * k, 800, 340, 40) for k in range(5)], "bars"), fig="#slide > :nth-child(9)")
    labels5 = dict(group("svg-text", 50, [(90 + 352 * k, 805, 120, 30) for k in range(5)], "shares"), fig="#slide > :nth-child(9)")
    chart = stepped(head + [group("card", 10, two_cols), bars5, labels5])
    cp = chart["_steps"] or {}
    bar_id = next(b["id"] for b in chart["beats"] if b["role"] == "svg-card")
    lab_id = next(b["id"] for b in chart["beats"] if b["role"] == "svg-text")
    where = {a: g for g, st in enumerate(cp.get("steps") or []) for a in st}
    check("steps: a five-bar strip under two columns arrives whole, bars and labels together — three bars of five are a different chart",
          len(cp.get("steps") or []) == 2 and len({where.get(f"{bar_id}#{k}") for k in range(1, 6)} | {where.get(f"{lab_id}#{k}") for k in range(1, 6)}) == 1, json.dumps(cp))
    bars2 = dict(group("svg-card", 40, [(80, 800, 840, 40), (1000, 800, 840, 40)], "bars"), fig="#slide > :nth-child(9)")
    pair = stepped(head + [group("card", 10, two_cols), bars2])
    bar_id = next(b["id"] for b in pair["beats"] if b["role"] == "svg-card")
    where = {a: g for g, st in enumerate((pair["_steps"] or {}).get("steps") or []) for a in st}
    check("steps: a figure with exactly one shape per idea is told with the ideas", [where.get(f"{bar_id}#1"), where.get(f"{bar_id}#2")] == [0, 1], json.dumps(pair["_steps"]))
    wide = dict(region("svg-card", 60, 700, 220, 600, 50, "phase"), fig="#slide > :nth-child(8)")       # a header shape over columns 2 and 3 …
    inside = dict(region("svg-text", 61, 900, 230, 200, 30, "Phase label"), fig="#slide > :nth-child(8)")  # … and its label, whose centre sits over column 2
    lab = stepped(head + [group("card", 10, cols), wide, inside])
    where = {a: g for g, st in enumerate((lab["_steps"] or {}).get("steps") or []) for a in st}
    ids_ = {b["role"]: b["id"] for b in lab["beats"]}
    check("steps: a label arrives with the shape it sits in — never an empty shape, never a label on nothing", where.get(ids_["svg-card"]) == where.get(ids_["svg-text"]) is not None, json.dumps(lab["_steps"]))
    cls = classified(head)
    cls["regions"] = head + [group("card", 10, cols)]
    cls["riders"] = [{"sel": "#slide > :nth-child(2) > :nth-child(40)", "box": {"x": 1300, "y": 320, "w": 40, "h": 40}},
                     {"sel": "#slide > :nth-child(2) > :nth-child(41)", "box": {"x": 100, "y": 320, "w": 40, "h": 40}}]
    rd = choreograph.build_spec(cls, pack("corporate"), "04-s.html", "t", "h", slide_n=4)
    card_b = next(b["id"] for b in rd["beats"] if b["role"] == "card")
    check("steps: ink that sits inside a later step's block without being its descendant is handed over as a rider of that block; inside the first step's it needs nothing",
          (rd["_steps"] or {}).get("riders") == [["#slide > :nth-child(2) > :nth-child(40)", f"{card_b}#3"]], json.dumps((rd["_steps"] or {}).get("riders")))
    choreograph.select_steps([rd])
    check("steps: riders ride in the spec of a stepped slide only (compact paths), and a slide the deck does not step carries none",
          rd["steps"] == [] and "riders" not in rd and "riders" not in choreograph.compact_spec(rd), json.dumps(rd.get("riders")))
    # a marked chart (frame, marks, labels, annotation: four beats on its own clock) is one figure for the steps
    cb_ = lambda i, role, at, sel="#x", **k: dict({"id": i, "role": role, "sel": sel, "effect": "fade", "at": at, "dur": 0.4}, **k)
    bx_ = lambda x, y, w, h: {"x": x, "y": y, "w": w, "h": h}
    ch_beats = [cb_("b1", "title", 0.1), cb_("b2", "subtitle", 0.3), cb_("b3", "chart-frame", 0.3, chart=0),
                cb_("b4", "chart-mark", 0.8, sel=["#a", "#b", "#c"], chart=0), cb_("b5", "chart-label", 1.2, chart=0), cb_("b6", "chart-note", 1.8, chart=0)]
    ch_boxes = dict({"b1": bx_(80, 60, 1200, 90), "b2": bx_(80, 160, 1200, 50)}, **{k: bx_(80, 260, 1700, 600) for k in ("b3", "b4", "b5", "b6")})
    pr = choreograph.plan_steps(ch_beats, ch_boxes, {}) or {}
    check("steps: a title, its lead and a marked chart are a claim and its proof — two steps, the chart whole in the second (frame, marks, labels, annotation)",
          pr.get("kind") == "proof" and pr.get("steps") == [["b1", "b2"], ["b3", "b4", "b5", "b6"]], json.dumps(pr))
    co_beats = [cb_("b1", "title", 0.1), cb_("b3", "chart-frame", 0.3, chart=0), cb_("b7", "card", 0.5, sel=["#c1", "#c2", "#c3"]),
                cb_("b4", "chart-mark", 0.9, chart=0), cb_("b6", "chart-note", 1.8, chart=0)]
    co_boxes = dict({"b1": bx_(80, 60, 1200, 90), "b7": bx_(80, 200, 1760, 300)}, **{k: bx_(80, 560, 1100, 400) for k in ("b3", "b4", "b6")})
    co = choreograph.plan_steps(co_beats, co_boxes, {"b7": [bx_(80, 200, 560, 300), bx_(680, 200, 560, 300), bx_(1280, 200, 560, 300)]}) or {}
    co_where = {a: g for g, st in enumerate(co.get("steps") or []) for a in st}
    check("steps: a marked chart under three columns is never split across the steps — its frame is not left on stage without its marks",
          co.get("kind") == "columns" and len({co_where.get(k) for k in ("b3", "b4", "b6")}) == 1 and None not in {co_where.get(k) for k in ("b3", "b4", "b6")}, json.dumps(co))
    lead_beats = [cb_("b1", "title", 0.36), cb_("b4", "text", 0.675), cb_("c1", "chart-frame", 0.36, chart=0), cb_("c2", "chart-mark", 0.76, chart=0), cb_("c4", "chart-label", 1.1, chart=0)]
    lead_boxes = dict({"b1": bx_(80, 60, 1200, 90), "b4": bx_(80, 160, 1200, 50)}, **{k: bx_(80, 260, 1700, 600) for k in ("c1", "c2", "c4")})
    ld = choreograph.plan_steps(lead_beats, lead_boxes, {}) or {}
    check("steps: the lead text is part of the claim although the chart's frame sets off before it (with the title): the evidence begins with the first mark",
          ld.get("steps") == [["b1", "b4"], ["c1", "c2", "c4"]], json.dumps(ld))
    whole_spec = {"file": "c.html", "beats": ch_beats, "steps": pr.get("steps") or []}
    split_spec = {"file": "c.html", "beats": ch_beats, "steps": [["b1", "b2", "b3"], ["b4#1", "b4#2"], ["b4#3", "b5", "b6"]]}
    check("steps: a plan that splits a marked chart across steps is a finding (the frame in step 1, bars in 2 and 3), the planner's own plan is not",
          not choreograph.slide_step_findings(whole_spec)
          and any("chart 1 is split across steps 1, 2, 3" in f for f in choreograph.slide_step_findings(split_spec)), choreograph.slide_step_findings(split_spec))
    check("steps: the chart roles the step planner keeps whole are the chart planner's own", choreograph.STEP_CHART_ROLES == choreograph.CHART_ROLES)
    off = stepped(head + [group("card", 10, cols)], want_steps=False)
    check("steps: a slide the owner opted out of (deck-state motion.steps false) is never a candidate", off["_steps"] is None)

    def deck_specs(kinds, forced=None):
        specs = []
        for i, kind in enumerate(kinds, 1):
            f = f"{i:02d}-s.html"
            regs = {"cols": head + [group("card", 10, cols)], "flow": head + [group("svg-card", 10, boxes4, "stages"), arrows],
                    "proof": head + [region("subtitle", 3, 80, 200, 1200, 40, "Lead"), region("chartBlock", 5, 960, 300, 860, 500, "chart")],
                    "plain": head + [region("text", 4, 80, 300, 800, 200, "Body")]}[kind]
            specs.append(stepped(regs, file=f, want_steps=True if forced == i else None))
        return specs
    specs = deck_specs(["cols"] * 8)
    st = choreograph.select_steps(specs)
    on = [i for i, sp in enumerate(specs, 1) if sp["steps"]]
    check("step budget: of eight slides that could all be stepped the deck steps two (a quarter), far apart, at 1.5 key presses per slide",
          on == [1, 8] and st == {"slides": 2, "of": 8, "presses": 12, "per_slide": 1.5} and all("_steps" not in sp for sp in specs), json.dumps([on, st]))
    check("step budget: the planner's own deck raises nothing; the manifest reports what it costs",
          not choreograph.step_findings({"slides": specs}) and choreograph.step_stats({"slides": specs})["per_slide"] == 1.5, choreograph.step_findings({"slides": specs}))
    specs = deck_specs(["plain", "cols", "cols", "plain", "plain", "flow", "plain", "cols", "plain", "proof", "plain", "plain"])
    st = choreograph.select_steps(specs)
    on = {i: len(sp["steps"]) for i, sp in enumerate(specs, 1) if sp["steps"]}
    check("step budget: the process goes first, then columns as far from it as the deck allows; what is left buys the two-step proof, not a third column slide",
          on.get(6) == 4 and st["slides"] == 3 and st["presses"] <= 18 and st["per_slide"] <= choreograph.PRESS_BUDGET and on.get(10) == 2 and sum(1 for n_ in on.values() if n_ == 3) == 1,
          json.dumps([on, st]))
    specs = deck_specs(["cols"] * 8, forced=5)
    choreograph.select_steps(specs)
    check("step budget: a slide the owner asked to step is first in line", bool(specs[4]["steps"]) and sum(1 for sp in specs if sp["steps"]) == 2, [bool(sp["steps"]) for sp in specs])
    one = deck_specs(["cols"])[0]
    one["file"] = "05-s.html"
    order = [f"{i:02d}-s.html" for i in range(1, 9)]
    choreograph.select_steps([one], order, {"01-s.html": [["b1"], ["b2"], ["b3"]], "08-s.html": [["b1"], ["b2"], ["b3"]]})
    check("step budget: re-choreographing one slide cannot buy steps the rest of the deck has already spent", one["steps"] == [], one["steps"])
    import check_motion
    good = deck_specs(["cols"] * 8)
    choreograph.select_steps(good)
    check("check_motion: the planner's stepped slide raises nothing", not check_motion.plan_findings(good[0]), check_motion.plan_findings(good[0]))
    ids = [b["id"] for b in good[0]["beats"]]
    title_id = next(b["id"] for b in good[0]["beats"] if b["role"] == "title")
    card_id = next(b["id"] for b in good[0]["beats"] if b["role"] == "card")
    def broken(steps_):
        return check_motion.plan_findings(dict(good[0], steps=steps_))
    check("check_motion: five steps on a slide fail (a step is an idea, not an element)",
          any("5 steps" in x for x in broken([[title_id], [f"{card_id}#1"], [f"{card_id}#2"], [f"{card_id}#3"], [ids[0]]])), broken([[title_id], [f"{card_id}#1"], [f"{card_id}#2"], [f"{card_id}#3"], [ids[0]]]))
    check("check_motion: a first step without the title fails", any("carries no title" in x for x in broken([[f"{card_id}#1"], [title_id, f"{card_id}#2"]])), broken([[f"{card_id}#1"], [title_id, f"{card_id}#2"]]))
    check("check_motion: a step naming a member the beat does not have fails", any("member" in x for x in broken([[title_id], [f"{card_id}#7"]])), broken([[title_id], [f"{card_id}#7"]]))
    check("check_motion: the per-beat steps of an older engine fail with the fix", any("older engine" in x for x in broken([{"id": "s1", "beats": [card_id]}])), broken([{"id": "s1", "beats": [card_id]}]))
    check("check_motion: steps on a directed scene fail", any("directed scene" in x for x in check_motion.plan_findings(dict(good[0], scene="x"))), check_motion.plan_findings(dict(good[0], scene="x")))
    greedy = deck_specs(["cols"] * 8)
    for sp in greedy:
        sp["steps"] = sp.pop("_steps")["steps"]
    sf = choreograph.step_findings({"slides": greedy})
    check("step budget: a deck with every slide stepped fails — the slides beyond a quarter are named, and the press budget",
          set(sf) == {f"{i:02d}-s.html" for i in range(3, 9)} and "quarter" in sf["08-s.html"], json.dumps(sf)[:300])
    two = deck_specs(["flow", "flow", "plain", "plain", "plain", "plain", "plain", "plain"])
    for sp in two[:2]:
        sp["steps"] = sp.pop("_steps")["steps"]
    sf = choreograph.step_findings({"slides": two})
    check("step budget: two four-step slides in eight cost 14 presses (1.75 a slide) — the later one is named", list(sf) == ["02-s.html"] and "1.75 per slide" in sf["02-s.html"], json.dumps(sf))
    sc = choreograph.apply_scene(dict(good[0], steps=[["b1"], ["b2"]]), {"name": "s", "beats": [{"effect": "fade", "sel": "#x", "at": 0, "dur": 0.3}]}, {}, 0.45)
    check("steps: a directed scene is told in one piece (apply_scene clears the steps)", sc["steps"] == [] and "_steps" not in sc, sc["steps"])
    # a carried element on a directed slide keeps the auto beat that owns it, unless the scene names it (1.9.1)
    P = choreograph._carry_path_sel
    auto = {"beats": [{"id": "b1", "role": "title", "sel": P([1]), "effect": "fade", "at": 0.1, "dur": 0.4},
                      {"id": "b2", "role": "image", "sel": P([2]), "effect": "fade", "at": 0.9, "dur": 0.3},
                      {"id": "b3", "role": "card", "sel": [P([3, 1]), P([3, 2])], "n": 2, "effect": "fade-up", "at": 0.5, "dur": 0.4}], "total_ms": 1200}
    scene = {"name": "s", "beats": [{"effect": "spring", "sel": P([3, 1]), "at": 0, "dur": 0.4}]}
    ids = lambda sp: [b["id"] for b in sp["beats"] if b["role"] != "scene"]
    no_mark = choreograph.apply_scene(json.loads(json.dumps(auto)), scene, {}, 0.45)
    kept = choreograph.apply_scene(json.loads(json.dumps(auto)), scene, {}, 0.45, carried=[P([2])])
    named = choreograph.apply_scene(json.loads(json.dumps(auto)), scene, {}, 0.45, carried=[P([3, 1, 2])])
    check("scene + carry: the auto beat that owns a carried element stays on a directed slide (it had no beat: on a jump it sat there from frame 0); "
          "the scene starts where it did, and without a mark nothing changes",
          ids(no_mark) == ["b1"] and ids(kept) == ["b1", "b2"] and [b["at"] for b in kept["beats"] if b["role"] == "scene"] == [b["at"] for b in no_mark["beats"] if b["role"] == "scene"],
          (ids(no_mark), ids(kept)))
    check("scene + carry: a carried element the scene names (or one inside what it names) stays the director's — no auto beat is kept for it",
          ids(named) == ["b1"], ids(named))
    sc2 = choreograph.apply_scene(json.loads(json.dumps(auto)), {"name": "s", "beats": [{"effect": "travel", "sel": P([3, 1]), "waypoints": [P([3, 2])], "at": 0, "dur": 0.4, "leg": 0.5, "dwell": 0.3}]}, {}, 0.45, carried=[P([2])])
    t_scene = sc2["total_ms"]
    choreograph.apply_carry(sc2, [{"id": "k", "sel": [2], "text": False, "dx": 0.0, "dy": 700.0}], "01-a.html", "h")
    check("scene + carry: apply_carry leaves a directed slide's total as its scene computed it (the generic span read a travel 1 s short)",
          sc2["total_ms"] == t_scene and t_scene > 1500, (t_scene, sc2["total_ms"]))
    # a travel that moves an element of the slide (`token`, 2026-12)
    tok_scene = {"name": "s", "beats": [{"effect": "travel", "token": "[data-carry='k']", "waypoints": [P([3, 1]), P([3, 2])], "at": 0.5, "leg": 0.5, "dwell": 0.2}]}
    st = choreograph.apply_scene(json.loads(json.dumps(auto)), tok_scene, {"[data-carry='k']": [P([2])]}, 0.45, carried=[P([2])])
    tb = [b for b in st["beats"] if b.get("effect") == "travel"]
    check("scene: a travel with `token` resolves it to the element's path, defaults `sel` to it, and counts the leg home in the scene's length",
          len(tb) == 1 and tb[0]["token"] == P([2]) and tb[0]["sel"] == P([2]) and abs(st["total_ms"] / 1000.0 - (tb[0]["at"] + 2 * (0.5 + 0.2) + 0.5)) < 0.002
          and "[data-carry='k']" in choreograph.scene_selectors(tok_scene) and choreograph.compact_spec(dict(st, beats=tb))["beats"][0]["token"] == [2],
          (tb, st["total_ms"]))
    check("scene + carry: a token travel does not take the carried element's arrival — its auto beat stays, and the carry's owners do not include the travel",
          "b2" in ids(st) and [b["id"] for b, _ in choreograph.carry_owners(st, [{"id": "k", "sel": [2]}])] == ["b2"], (ids(st), choreograph.carry_owners(st, [{"id": "k", "sel": [2]}])))
    early = json.loads(json.dumps(st)); [b.update(at=0.2) for b in early["beats"] if b.get("effect") == "travel"]
    for sp_ in (st, early):
        sp_.update(transition_in="carry", carry={"from": "01-a.html", "same": [], "place": [], "move": [{"id": "k", "sel": [2], "text": False, "dx": 0.0, "dy": 700.0}]})
    ok_f, early_f = choreograph.carry_findings(st), choreograph.carry_findings(early)
    check("scene + carry: a token travel that sets off before the carry has landed the element is a finding (it would appear mid-path); one after it is not",
          not ok_f and any("before the carry has landed it" in x for x in early_f), (ok_f, early_f))
    # stops at an edge, a start, routes and what a route may cross (straight / along, 2026-12)
    res = {"[data-k]": [P([2])], "#a": [P([3, 1])], "#b": [P([3, 2])], "#lane": [P([4])], "#row": [P([5])]}
    route = {"name": "s", "beats": [{"effect": "travel", "token": "[data-k]", "straight": True, "waypoints": ["#a@top", "#b"], "start": "#b@left",
                                     "passable": ["#row"], "at": 0.5},
                                    {"effect": "travel", "token": "[data-k]", "along": ["#lane"], "at": 3.0}]}
    sr_ = choreograph.apply_scene(json.loads(json.dumps(auto)), route, res, 0.45)
    tr_ = [b for b in sr_["beats"] if b.get("effect") == "travel"]
    cs_ = choreograph.compact_spec(dict(sr_, beats=tr_))["beats"]
    check("scene: a stop or start may name an edge (`#a@top`) — the element is resolved, the edge kept beside it; along / passable / start resolve and compact to paths",
          tr_[0]["waypoints"] == [P([3, 1]), P([3, 2])] and tr_[0]["anchors"] == ["top", None] and tr_[0]["start"] == P([3, 2]) and tr_[0]["startEdge"] == "left"
          and cs_[0]["passable"] == [[5]] and cs_[0]["start"] == [3, 2] and cs_[1]["along"] == [[4]]
          and {"#a", "#b", "#lane", "#row", "[data-k]"} <= set(choreograph.scene_selectors(route)), (tr_, cs_))
    loops_, refused_ = choreograph.scene_idle({"idle": [{"effect": "shuttle", "sel": "#a", "to": "#b@top", "dur": 2000},
                                                        {"effect": "shuttle", "sel": "#a"}, {"effect": "breathe", "sel": "#a"}]},
                                              lambda v: res.get(v, v) if isinstance(v, str) else v)
    check("scene loops: `shuttle` is taken (its target resolved, the edge kept), one with no target and any other loop are refused by name",
          len(loops_) == 1 and loops_[0]["sel"] == P([3, 1]) and loops_[0]["to"] == P([3, 2]) and loops_[0]["toEdge"] == "top"
          and [e for e, _ in refused_] == ["shuttle", "breathe"]
          and choreograph.compact_spec({"beats": [], "idle": loops_})["idle"][0]["to"] == [3, 2], (loops_, refused_))
    # per-step travel: a token travel's legs are its members (2026-12)
    tv_ = {"id": "loop", "effect": "travel", "token": P([2]), "waypoints": [P([3, 1]), P([3, 2]), P([3, 3])], "via": [1], "at": 1.0}
    cb_ = [{"id": "b1", "role": "title", "sel": P([1]), "effect": "fade", "at": 0.1, "dur": 0.4}, {"id": "cols", "role": "scene", "sel": [P([4, 1]), P([4, 2])], "n": 2, "effect": "fade", "at": 0.3, "dur": 0.4}]
    gen = choreograph.scene_steps({}, cb_ + [dict(tv_, perStep=True)])
    own = choreograph.scene_steps({"steps": [["b1", "cols#1"], ["cols#2", "loop#1"], ["loop#2-3"]]}, cb_ + [tv_])
    big = choreograph.scene_steps({}, cb_ + [dict(tv_, perStep=True, via=[], waypoints=[P([3, k]) for k in range(1, 5)])])
    ok_sp = {"beats": cb_ + [tv_], "steps": own, "scene": "s", "scene_steps": True}
    bad_sp = dict(ok_sp, steps=[["b1"], ["loop#4"]])
    check("per-step travel: legs = stops that are not `via` + the run home; `perStep` writes step 1 (every other beat) then one leg a press; "
          "a scene's own steps are taken and checked (a leg that does not exist is named); more than four steps is no stepping",
          choreograph.token_legs(tv_) == 3 and gen == [["b1", "cols"], ["loop#1"], ["loop#2"], ["loop#3"]] and own == [["b1", "cols#1"], ["cols#2", "loop#1"], ["loop#2-3"]]
          and big is None and choreograph.slide_step_findings(ok_sp) == [] and any("loop#4" in x for x in choreograph.slide_step_findings(bad_sp))
          and any("directed scene" in x for x in choreograph.slide_step_findings(dict(ok_sp, scene_steps=False))),
          (gen, own, big, choreograph.slide_step_findings(ok_sp), choreograph.slide_step_findings(bad_sp)))
    st2 = json.loads(json.dumps(sr_)); st2.update(transition_in="carry", carry={"from": "01-a.html", "same": [], "place": [], "move": [{"id": "k", "sel": [2], "text": False, "dx": 0.0, "dy": 700.0}]})
    check("scene + carry: a token travel that starts a carried element away from its rest (`start`) is a finding — the carry hands it over at rest",
          any("away from where it rests" in x for x in choreograph.carry_findings(st2)), choreograph.carry_findings(st2))
    axis_checks(check, region, classified, pack)
    chart_checks(check, classified, pack, title_slide)


def axis_checks(check, region, classified, pack):
    """One axis per slide: the layout's axis, every travelling gesture on it, the turn after three
    slides the same way, the findings a mixed or monotonous plan raises. Pure Python."""
    import check_motion

    def group(role, first, boxes, text="group"):
        sels = [f"#slide > :nth-child(2) > :nth-child({first + k})" for k in range(len(boxes))]
        bxs = [{"x": x, "y": y, "w": w, "h": h} for x, y, w, h in boxes]
        return {"role": role, "sel": sels, "n": len(sels), "boxes": bxs, "box": choreograph._union_box(bxs), "text": text}

    head = [region("eyebrow", 1, 80, 60, 300, 24, "Section"), region("title", 2, 80, 100, 900, 80, "A short title", 64)]
    columns = lambda: classified(head + [group("card", 1, [(80 + 600 * k, 300, 540, 420) for k in range(3)]), region("text", 9, 80, 800, 900, 60, "A closing line")])
    rows = lambda: classified(head + [group("list-item", 1, [(80, 300 + 120 * k, 1200, 90) for k in range(4)]), region("text", 9, 80, 820, 900, 60, "A closing line")])
    grid = lambda: classified(head + [group("card", 1, [(80 + 600 * (k % 3), 300 + 300 * (k // 3), 540, 260) for k in range(6)])])
    full = dict(pack("corporate"), roleEffects={"eyebrow": ["fade", "wipe-right"], "title": ["words", "words-mask", "lines-mask", "wipe-right"], "subtitle": ["fade", "fade-up"],
                                                "card": ["spring", "rise", "wipe-up", "fade-up"], "list-item": ["whip", "fade-left", "wipe-right"],
                                                "text": ["fade-left", "whip", "fade-up"], "kpi": "count-up", "hero-title": ["slam", "snap", "rise-rotate"]})

    def layout(cl):
        rs, _ = choreograph.split_charts([r for r in cl["regions"] if r.get("sel")])
        return choreograph.layout_axis(rs)

    check("axis: columns side by side ask for the horizontal, stacked rows for the vertical, a grid for neither",
          (layout(columns()), layout(rows()), layout(grid())) == ("x", "y", None), (layout(columns()), layout(rows()), layout(grid())))

    def deck_of(kinds, pk=full, level=None, **kw):
        order = [f"{i:02d}-s.html" for i in range(1, len(kinds) + 1)]
        deck, prev, specs = {"hero": {}, "axis": {}, "order": order}, {}, []
        for i, kind in enumerate(kinds, 1):
            specs.append(choreograph.build_spec(kind(), dict(pk, level=level or pk["level"]), order[i - 1], "t", "h", slide_n=i, prev_choices=prev, deck=deck, **kw))
        return specs

    def dirs(sp):
        return sorted(choreograph.spec_travel(sp))

    for level in ("cinematic", "auto"):
        specs = deck_of([columns, rows, grid] * 5, level=level)
        seen = [dirs(sp) for sp in specs]
        check(f"axis ({level}): on fifteen slides of three layouts every travelling gesture of a slide shares one axis and one direction",
              all(len(d) == 1 for d in seen) and all([tuple(sp["axis"][k] for k in ("axis", "dir"))] == d for sp, d in zip(specs, seen)), seen)
        check(f"axis ({level}): columns travel along the horizontal, rows and a free grid along the vertical",
              all(sp["axis"]["axis"] == ("x" if i % 3 == 0 else "y") for i, sp in enumerate(specs)), [sp["axis"] for sp in specs])
        check(f"axis ({level}): no plan of the planner's own raises an axis finding, per slide or over the deck",
              not choreograph.axis_findings({"slides": specs}) and not any(choreograph.slide_axis_findings(sp) for sp in specs)
              and not any("direction" in x for sp in specs for x in check_motion.plan_findings(sp)), choreograph.axis_findings({"slides": specs}))
    sp = deck_of([columns])[0]
    by = {b["role"]: b for b in sp["beats"]}
    check("axis: on a slide that enters from the left the headline is revealed in reading direction and every card and line carries dir = left",
          sp["axis"] == {"axis": "x", "dir": "left", "from": "layout"} and by["title"]["effect"] == "wipe-right"
          and by["card"].get("dir") == "left" and by["text"].get("dir", "left") == "left" and "from" not in by["card"], [(b["role"], b["effect"], b.get("dir")) for b in sp["beats"]])
    wiped = dict(full, roleEffects=dict(full["roleEffects"], card="wipe-up", **{"list-item": "wipe-right"}))
    cols_w = deck_of([columns], pk=wiped)[0]
    lines_w = deck_of([lambda: classified(head + [group("list-item", 1, [(80 + 600 * k, 300, 540, 60) for k in range(3)])])], pk=wiped)[0]
    fx_of = lambda sp_, ro: next(b["effect"] for b in sp_["beats"] if b["role"] == ro)
    check("axis: cards entering from the left are never wiped sideways (the edge would cut every line of text mid-word at once) — they travel; a row of one-line items may be wiped",
          fx_of(cols_w, "card") == "fade-up" and fx_of(lines_w, "list-item") == "wipe-right" and dirs(cols_w) == dirs(lines_w) == [("x", "left")],
          (fx_of(cols_w, "card"), fx_of(lines_w, "list-item")))
    sp = deck_of([rows])[0]
    by = {b["role"]: b for b in sp["beats"]}
    check("axis: on a slide that rises the eyebrow does not wipe sideways and the title keeps its kinetic rise",
          sp["axis"]["dir"] == "up" and by["eyebrow"]["effect"] == "fade" and by["title"]["effect"] in ("words", "words-mask", "lines-mask")
          and by["list-item"].get("dir") == "up", [(b["role"], b["effect"], b.get("dir")) for b in sp["beats"]])
    # the turn: at most three slides in a row travel the same way
    for kind, pair in ((columns, ("left", "right")), (rows, ("up", "down"))):
        specs = deck_of([kind] * 9)
        seq = [sp["axis"]["dir"] for sp in specs]
        runs = max(len(list(g)) for _, g in __import__("itertools").groupby(seq))
        check(f"streak: nine {'column' if kind is columns else 'row'} slides in a row never travel the same way more than {choreograph.AXIS_STREAK} times running — the fourth turns",
              runs == choreograph.AXIS_STREAK and seq[:4] == [pair[0]] * 3 + [pair[1]] and specs[3]["axis"]["from"] == "streak"
              and all(len(dirs(sp)) == 1 for sp in specs) and choreograph.axis_stats({"slides": specs})["longest"] == choreograph.AXIS_STREAK, seq)
    turned = deck_of([rows] * 4)[3]
    tb = [b for b in turned["beats"] if b["role"] == "title"][0]
    check("streak: on the slide that descends the kinetic title descends too (dir = down), and nothing on it rises",
          turned["axis"]["dir"] == "down" and tb.get("dir") == "down" and dirs(turned) == [("y", "down")], [(b["role"], b["effect"], b.get("dir")) for b in turned["beats"]])
    free = [sp["axis"] for sp in deck_of([grid] * 5)]
    check("streak: a free layout turns to the other axis rather than to the opposite direction",
          [(a["axis"], a["dir"]) for a in free[:4]] == [("y", "up")] * 3 + [("x", "left")], free)
    stale = deck_of([rows] * 5)
    for sp in stale:
        sp["axis"] = {"axis": "y", "dir": "up", "from": "layout"}
        for b in sp["beats"]:
            if b.get("dir"):
                b["dir"] = "up"
    af = choreograph.axis_findings({"slides": stale})
    check("streak: a plan with five slides in a row rising names the fourth and the fifth", sorted(af) == ["04-s.html", "05-s.html"] and "in a row" in af["04-s.html"], af)
    stale[3]["axis"]["from"] = stale[4]["axis"]["from"] = "cut"
    check("streak: a direction a cut fixes is no finding", not choreograph.axis_findings({"slides": stale}), choreograph.axis_findings({"slides": stale}))
    # a re-run of one slide starts from what its neighbours already use, on both sides
    order = [f"{i:02d}-s.html" for i in range(1, 8)]
    deck = {"hero": {}, "order": order, "axis": {f: ["x", "left"] for f in order if f != "04-s.html"}}
    again = choreograph.build_spec(columns(), full, "04-s.html", "t", "h", slide_n=4, deck=deck)
    check("streak: re-choreographing one slide between six that enter from the left makes it enter from the right",
          again["axis"] == {"axis": "x", "dir": "right", "from": "streak"} and dirs(again) == [("x", "right")], again["axis"])
    deck = {"hero": {}, "order": order, "axis": {f: ["x", "left"] for f in order[:2]}}
    again = choreograph.build_spec(columns(), full, "03-s.html", "t", "h", slide_n=3, deck=deck)
    check("streak: the third slide in a row may still go the same way", again["axis"]["dir"] == "left" and again["axis"]["from"] == "layout", again["axis"])
    # what decides before the layout does
    pushed = choreograph.build_spec(rows(), full, "02-s.html", "t", "h", slide_n=2, slide_override={"transition_in": "push"}, deck={"hero": {}, "order": order})
    check("axis: after a push the slide's content enters from the right, along the push, whatever its layout",
          pushed["axis"] == {"axis": "x", "dir": "right", "from": "cut"} and dirs(pushed) == [("x", "right")], [(b["role"], b["effect"], b.get("dir")) for b in pushed["beats"]])
    deep = choreograph.build_spec(columns(), full, "02-s.html", "t", "h", slide_n=2, slide_override={"transition_in": "push-depth"}, deck={"hero": {}, "order": order})
    check("axis: a cut that does not move sideways leaves the layout in charge", deep["axis"]["from"] == "layout" and deep["axis"]["axis"] == "x", deep["axis"])
    asked = choreograph.build_spec(columns(), full, "02-s.html", "t", "h", slide_n=2, slide_override={"dir": "down"}, deck={"hero": {}, "order": order})
    check("axis: a slide's own `motion.dir` in deck-state decides", asked["axis"] == {"axis": "y", "dir": "down", "from": "deck-state"} and dirs(asked) == [("y", "down")], asked["axis"])
    hero = choreograph.build_spec(rows(), dict(full, roleEffects=dict(full["roleEffects"], **{"hero-title": ["snap"]})), "01-s.html", "t", "h", slide_n=1, hero=True,
                                  deck={"hero": {}, "order": order})
    tb = [b for b in hero["beats"] if b["role"] == "title"][0]
    check("axis: a hero snap keeps its own rules and the rest of the slide follows it in from the same side",
          tb["effect"] == "snap" and hero["axis"]["from"] == "hero" and hero["axis"]["axis"] == "x" and tb.get("dir") == hero["axis"]["dir"]
          and dirs(hero) == [("x", hero["axis"]["dir"])], [(b["role"], b["effect"], b.get("dir")) for b in hero["beats"]])
    still = choreograph.build_spec(classified([region("eyebrow", 1, 80, 60, 300, 24, "Section"), region("image", 2, 80, 200, 900, 500, "")]),
                                   dict(full, roleEffects={"eyebrow": "fade", "image": "fade"}), "02-s.html", "t", "h", slide_n=2, deck={"hero": {}, "order": order})
    check("axis: a slide on which nothing travels has no axis, and breaks a run", still["axis"] is None and not choreograph.spec_travel(still), still["axis"])
    # what a plan may not do, whoever wrote it
    sp = deck_of([columns])[0]
    mixed = dict(sp, beats=[dict(b, effect="whip", dir="up") if b["role"] == "text" else b for b in sp["beats"]])
    check("check_motion: a plan whose text rises on a slide that enters from the left fails as mixed direction",
          any("mixed direction" in x and "both axes" in x for x in check_motion.plan_findings(mixed)) and list(choreograph.axis_findings({"slides": [mixed]})) == ["01-s.html"],
          check_motion.plan_findings(mixed))
    both = dict(sp, beats=[dict(b, dir="right") if b["role"] == "card" else b for b in sp["beats"]])
    check("check_motion: cards from the right under a title wiped from the left fail as running both ways along one axis",
          any("both ways along one axis" in x for x in check_motion.plan_findings(both)), check_motion.plan_findings(both))
    old = dict(sp, beats=[dict(b) for b in sp["beats"]]); old.pop("axis")
    check("check_motion: a plan from an older engine (no recorded axis) is read from its beats", choreograph.axis_of_slide(old) == ("x", "left"), choreograph.axis_of_slide(old))
    scene = dict(sp, beats=sp["beats"] + [{"id": "d1", "role": "scene", "effect": "enter-from", "dir": "up", "sel": "#x", "at": 1, "dur": 0.4}])
    check("axis: a director's scene beat and the parts of a marked chart are not judged", not choreograph.slide_axis_findings(scene)
          and choreograph.beat_travel({"role": "chart-label", "effect": "fade-up", "dir": "up"}) is None, choreograph.slide_axis_findings(scene))
    lines = choreograph.summary_lines({"slides": deck_of([columns, rows, grid])})
    check("summary: the deck's directions and each slide's axis are in the summary the orchestrator reads",
          any(x.startswith("axis: ") and "longest run" in x for x in lines) and any("axis=x/left(layout)" in x for x in lines), lines[:2])


def chart_checks(check, classified, pack, title_slide):
    """A marked chart is planned frame → marks in story order → value labels → annotation (pure: no browser)."""
    import check_motion
    VALUES = ["124", "192", "168", "263"]

    def member(part, tag, n, x, y, w, h, **kw):
        return dict({"sel": f"#slide > :nth-child(4) > :nth-child({n})", "part": part, "tag": tag, "box": {"x": x, "y": y, "w": w, "h": h},
                     "stroked": tag in ("line", "polyline"), "filled": tag in ("rect", "text", "circle")}, **kw)

    def chart_of(members):
        return {"role": "chart", "sel": "#slide > :nth-child(4)", "box": {"x": 100, "y": 300, "w": 1500, "h": 560}, "chart": 0, "members": members, "text": ""}

    def bar_chart(order=(0, 1, 2, 3), focus=None, note=True):
        ms = [member("frame", "line", 1, 100, 800, 1300, 0), member("frame", "text", 2, 150, 820, 60, 30, text="Q1")]
        xs, hs = [150, 450, 750, 1050], [200, 300, 260, 380]
        for k in order:            # written in any order: the chart is read left to right
            ms.append(member("mark", "rect", 10 + k, xs[k], 800 - hs[k], 160, hs[k], **({"focus": True} if focus == k else {})))
        for k in range(4):
            ms.append(member("label", "text", 20 + k, xs[k] + 50, 800 - hs[k] - 40, 60, 30, text=VALUES[k]))
        if note:
            ms += [member("annotation", "path", 30, 1220, 380, 80, 60, stroked=True, filled=False),
                   member("annotation", "text", 31, 1310, 360, 200, 30, text="New pricing")]
        return chart_of(ms)

    def slide(chart):
        c = title_slide()
        c["regions"].append(chart)
        c["allText"] = [a for a in c["allText"] if a["role"] != "chart"] + [
            {"sel": m["sel"], "text": m["text"], "role": "chart-label" if m["part"] == "label" else "chart-note", "fontPx": 24}
            for m in chart["members"] if m.get("text") and m["part"] in ("label", "annotation")]
        return c

    nth = lambda sel: int(sel.rsplit("(", 1)[1].rstrip(")"))
    end = lambda b: b["at"] + b["dur"] + b.get("stagger", 0) * max(0, b.get("n", 1) - 1)
    starts = lambda bs: {s_: b["at"] + i * b.get("stagger", 0) for b in bs for i, s_ in enumerate(b["sel"] if isinstance(b["sel"], list) else [b["sel"]])}
    by = lambda sp, role: sorted([b for b in sp["beats"] if b["role"] == role], key=lambda b: b["at"])

    sp = choreograph.build_spec(slide(bar_chart(order=(2, 0, 3, 1))), pack("corporate"), "03-c.html", "t", "h", slide_n=3)
    frame, marks, labels, notes = by(sp, "chart-frame"), by(sp, "chart-mark"), by(sp, "chart-label"), by(sp, "chart-note")
    title = [b for b in sp["beats"] if b["role"] == "title"][0]
    check("charts: the frame comes first — it sets off with the title tier, and no mark or label sets off before it has landed",
          len(frame) == 1 and frame[0]["n"] == 2 and frame[0]["effect"] == "fade" and frame[0]["at"] >= title["at"] - 1e-6
          and all(b["at"] >= end(frame[0]) - 1e-6 for b in marks + labels), [(b["role"], b["at"], b["dur"]) for b in sp["beats"]])
    ms = starts(marks)
    check("charts: bars grow in reading order whatever order they were written in, as geometry (grow-bar), inside one second",
          [nth(s_) for s_ in sorted(ms, key=ms.get)] == [10, 11, 12, 13] and {b["effect"] for b in marks} == {"grow-bar"}
          and max(end(b) for b in marks) - min(ms.values()) <= choreograph.CHART_MARKS_S + 1e-6, sorted(ms.items(), key=lambda kv: kv[1]))
    ls = starts(labels)
    bar_dur = marks[0]["dur"]
    check("charts: each value label arrives as its own bar lands — after the bar has set off, done after it has landed — and never counts",
          len(ls) == 4 and all(ms[f"#slide > :nth-child(4) > :nth-child({10 + k})"] < ls[f"#slide > :nth-child(4) > :nth-child({20 + k})"]
                               <= ms[f"#slide > :nth-child(4) > :nth-child({10 + k})"] + bar_dur for k in range(4))
          and all(ls[f"#slide > :nth-child(4) > :nth-child({20 + k})"] + labels[0]["dur"] >= ms[f"#slide > :nth-child(4) > :nth-child({10 + k})"] + bar_dur for k in range(4))
          and {b["effect"] for b in labels} == {"fade-up"} and all(b.get("dist") == 8 for b in labels)
          and not any(b["effect"] == "count-up" for b in sp["beats"]), sorted(ls.items(), key=lambda kv: kv[1]))
    data_end = max(end(b) for b in marks + labels)
    check("charts: the annotation comes last, after a hold — its stroke is drawn (trace), its words follow the pen",
          [b["effect"] for b in notes] == ["trace", "fade"] and notes[0]["at"] >= data_end + 0.3 - 0.002 and notes[0]["at"] < notes[1]["at"] < end(notes[0])
          and abs(max(end(b) for b in sp["beats"]) - end(notes[1])) < 1e-6,
          {"notes": [(b["effect"], b["at"], b["dur"]) for b in notes], "data_end": round(data_end, 3), "last_end": round(max(end(b) for b in sp["beats"]), 3),
           "last": [(b["id"], b["role"], b["at"], b["dur"]) for b in sp["beats"] if abs(end(b) - max(end(x) for x in sp["beats"])) < 1e-6]})
    check("charts: the chart's story takes the time it takes — its holds and gaps flex first (H5), the budget grows for what still does not fit, and the plan passes its own checks",
          sp["total_ms"] <= sp["budget_ms"] and sp["budget_ms"] >= 2240 and not choreograph.chart_findings(sp) and not check_motion.plan_findings(sp)
          and len(sp["beats"]) <= 12 and all(b["role"] in choreograph.TIER for b in sp["beats"]),
          (sp["total_ms"], sp["budget_ms"], choreograph.chart_findings(sp), check_motion.plan_findings(sp)))
    early = dict(sp, beats=[dict(b, at=0.2) if b["role"] == "chart-mark" else b for b in sp["beats"]])
    check("check_motion: a plan whose bars set off before the chart's frame has landed fails",
          any("before the frame has landed" in x for x in check_motion.plan_findings(early)), check_motion.plan_findings(early))

    sp = choreograph.build_spec(slide(bar_chart(focus=1)), pack("corporate"), "03-c.html", "t", "h", slide_n=3)
    marks, labels = by(sp, "chart-mark"), by(sp, "chart-label")
    ms, ls = starts(marks), starts(labels)
    order = sorted(ms, key=ms.get)
    gaps = [round(ms[b_] - ms[a_], 3) for a_, b_ in zip(order, order[1:])]
    check("charts: the bar the slide marks as the point (data-chart-focus) lands last, after a breath; its label is the last label",
          [nth(s_) for s_ in order] == [10, 12, 13, 11] and gaps[-1] > gaps[0] + 0.1 and nth(max(ls, key=ls.get)) == 21
          and max(end(b) for b in marks) - min(ms.values()) <= choreograph.CHART_MARKS_S + 1e-6, (order, gaps))
    sp = choreograph.build_spec(slide(bar_chart()), pack("corporate"), "03-c.html", "t", "h", slide_n=3, emphasis_text="192 in the second quarter")
    ms = starts(by(sp, "chart-mark"))
    check("charts: a brief whose Emphasis names a value makes that value's bar the point",
          (sp.get("emphasis") or {}).get("from") == "brief" and nth(max(ms, key=ms.get)) == 11, (sp.get("emphasis"), sorted(ms.items(), key=lambda kv: kv[1])))
    cls = slide(bar_chart()); cls["explicitEmphasis"] = cls["regions"][2]["sel"]
    for name in ("corporate", "playful"):
        sp = choreograph.build_spec(cls, pack(name), "03-c.html", "t", "h", slide_n=3)
        # the point: an emphasis beat where the personality plays one, else the focal element's own late arrival
        point = [b for b in sp["beats"] if b["role"] == "emphasis"] or [b for b in sp["beats"] if b["sel"] == cls["explicitEmphasis"]]
        chart_end = max(end(b) for b in sp["beats"] if b["role"].startswith("chart-"))
        check(f"charts ({name}): the slide's own point still comes after everything else has landed, the chart included",
              point and all(b["at"] >= chart_end + choreograph.PERSONALITIES[name]["holdMs"] / 1000.0 - 0.002 for b in point) and sp["total_ms"] <= sp["budget_ms"],
              [(b["role"], b["effect"], b["at"]) for b in sp["beats"]])

    # what a mark does follows from what it is
    hanging = chart_of([member("frame", "line", 1, 100, 600, 1300, 0), member("mark", "rect", 10, 150, 400, 160, 200), member("mark", "rect", 11, 450, 600, 160, 120)])
    beats, _ = choreograph.plan_chart(hanging)
    gb = [b for b in beats if b["effect"] == "grow-bar"]
    check("charts: a bar hanging from the axis line (a negative value) grows downward from it", len(gb) == 1 and gb[0].get("origin") == ["bottom", "top"], gb)
    across = chart_of([member("mark", "rect", 10 + k, 300, 300 + 90 * k, [700, 420, 560][k], 60) for k in range(3)]
                      + [member("label", "text", 20 + k, 300 + [700, 420, 560][k] + 16, 315 + 90 * k, 70, 30, text=VALUES[k]) for k in range(3)])
    beats, _ = choreograph.plan_chart(across)
    gb, lb = [b for b in beats if b["effect"] == "grow-bar"], [b for b in beats if b["role"] == "chart-label"]
    check("charts: left-aligned bars are horizontal — they grow from the left, top to bottom, and their labels follow sideways",
          len(gb) == 1 and gb[0].get("origin") == "left" and [nth(s_) for s_ in gb[0]["sel"]] == [10, 11, 12] and all(b.get("dir") == "left" for b in lb), (gb, lb))
    line = "#slide > :nth-child(4) > :nth-child(11)"
    lines = chart_of([member("frame", "line", 1, 100, 800, 1300, 0),
                      member("mark", "polyline", 10, 150, 500, 1100, 80), member("mark", "polyline", 11, 150, 300, 1100, 160, focus=True),
                      member("mark", "circle", 12, 1241, 291, 18, 18, on=line), member("label", "text", 20, 1180, 240, 70, 30, text="124%")])
    beats, total = choreograph.plan_chart(lines)
    tr = [b for b in beats if b["effect"] == "trace"]
    dot = [b for b in beats if b["role"] == "chart-mark" and b["effect"] == "fade"]
    lab = [b for b in beats if b["role"] == "chart-label"]
    ts = starts(tr)
    check("charts: an auto line traces along x (`by: x`, left to right in time), not along its path length",
          tr and all(b.get("by") == "x" for b in tr), [(b["sel"], b.get("by")) for b in tr])
    area = choreograph.plan_chart(chart_of([member("frame", "line", 1, 100, 800, 1300, 0), member("mark", "polyline", 10, 150, 500, 1100, 80),
                                            member("mark", "path", 13, 150, 500, 1100, 300, kind="area", filled=True, on="#slide > :nth-child(4) > :nth-child(10)")]))[0]
    ab = [b for b in area if b["role"] == "chart-mark" and "#slide > :nth-child(4) > :nth-child(13)" in choreograph._sels(b)]
    check("charts: the fill under an auto line is traced along x with it (it used to fade in whole ahead of the pen)",
          len(ab) == 1 and ab[0]["effect"] == "trace" and ab[0].get("by") == "x", [(b["sel"], b["effect"], b.get("by")) for b in area])
    check("charts: lines draw (trace), the context series first and the focal one last; its dot lands as the pen arrives, the label with the dot",
          sorted(ts, key=ts.get) == ["#slide > :nth-child(4) > :nth-child(10)", line] and len(dot) == 1 and len(lab) == 1
          and ts[line] < dot[0]["at"] <= ts[line] + tr[0]["dur"] and dot[0]["at"] < lab[0]["at"] and lab[0]["effect"] == "fade"
          and abs(total - end(lab[0])) < 1e-6, [(b["role"], b["effect"], b["at"], b["dur"]) for b in beats])
    donut = chart_of([member("frame", "circle", 1, 200, 300, 380, 380, stroked=True, filled=False),
                      member("mark", "circle", 2, 200, 300, 380, 380, stroked=True, filled=False), member("mark", "circle", 3, 200, 300, 380, 380, stroked=True, filled=False),
                      member("label", "text", 4, 330, 460, 120, 70, text="71%")])
    beats, _ = choreograph.plan_chart(donut)
    sw = [b for b in beats if b["effect"] == "sweep"]
    lab = [b for b in beats if b["role"] == "chart-label"]
    check("charts: a donut's segments sweep one after another over its track (the frame); the centre figure lands with the last segment",
          len(sw) == 1 and sw[0]["n"] == 2 and beats[0]["role"] == "chart-frame" and sw[0]["at"] >= end(beats[0]) - 1e-6
          and lab and lab[0]["at"] > sw[0]["at"] + sw[0]["stagger"], [(b["role"], b["effect"], b["at"], b.get("stagger")) for b in beats])
    kinds = [choreograph._mark_kind(m) for m in (member("mark", "rect", 1, 0, 0, 40, 90), member("mark", "polyline", 2, 0, 0, 400, 90),
                                                 member("mark", "path", 3, 0, 0, 200, 200, stroked=True, filled=False, arc=True),
                                                 member("mark", "circle", 4, 0, 0, 18, 18), member("mark", "path", 5, 0, 0, 200, 200, filled=True))]
    check("charts: a mark's kind is read from what it is drawn with (bar, line, segment, point, shape)", kinds == ["bar", "line", "segment", "point", "shape"], kinds)
    premium = choreograph.plan_chart(bar_chart(), k=500 / 400.0, hold=0.45)[0]
    check("charts: the personality's base unit scales the chart's clock (premium: a 0.5 s frame, a 0.45 s hold before the annotation)",
          abs(premium[0]["dur"] - 0.5) < 1e-6 and [b for b in premium if b["role"] == "chart-note"][0]["at"]
          >= max(end(b) for b in premium if b["role"] in ("chart-mark", "chart-label")) + 0.45 - 1e-6, [(b["role"], b["at"], b["dur"]) for b in premium])

    # ── a donut a chart library drew: ONE pen round the ring (2026-12) ──
    def sector(n, a0, a1, **kw):
        return member("mark", "path", n, 200, 300, 380, 380, kind="segment", filled=True, stroked=False,
                      geo={"t": "sector", "cx": 190, "cy": 190, "r": 180, "a0": a0, "a1": a1, "cw": True}, **kw)
    arcs = [(4.71, 7.05), (7.10, 8.55), (8.60, 9.80), (9.85, 10.95)]
    drawn = chart_of([sector(10 + i, a, b) for i, (a, b) in enumerate(arcs)] + [member("label", "text", 20, 330, 460, 120, 70, text="18", whole=True)])
    drawn["print"] = "x"
    beats, total = choreograph.plan_chart(drawn)
    sw = [b for b in beats if b["effect"] == "sweep"]
    lab = [b for b in beats if b["role"] == "chart-label"]
    check("charts: a drawn donut sweeps as ONE pen — one ring beat, its segments in angle order, the whole sweep inside the marks window; the centre figure lands as the pen closes",
          len(sw) == 1 and sw[0].get("ring") is True and [nth(s_) for s_ in sw[0]["sel"]] == [10, 11, 12, 13] and len(sw[0]["geo"]) == 4
          and sw[0]["dur"] <= choreograph.CHART_MARKS_S + 1e-6 and lab and lab[0]["at"] >= sw[0]["at"] + sw[0]["dur"] * 0.5,
          [(b["role"], b["effect"], b["at"], b["dur"], b.get("ring")) for b in beats])
    shuffled = chart_of([sector(10 + i, *arcs[j]) for i, j in enumerate((2, 0, 3, 1))]); shuffled["print"] = "x"
    sw2 = [b for b in choreograph.plan_chart(shuffled)[0] if b["effect"] == "sweep"]
    check("charts: the pen's order is the angle order, whatever order the segments were drawn in",
          len(sw2) == 1 and [nth(s_) for s_ in sw2[0]["sel"]] == [11, 13, 10, 12], sw2)
    focal = chart_of([sector(10 + i, a, b, **({"focus": True} if i == 1 else {})) for i, (a, b) in enumerate(arcs)]); focal["print"] = "x"
    fb = [b for b in choreograph.plan_chart(focal)[0] if b["effect"] == "sweep"]
    ring_b = [b for b in fb if b.get("ring")]
    alone = [b for b in fb if not b.get("ring")]
    check("charts: a focal segment leaves its place in the ring and sweeps last from its own start angle, after a breath, no faster than the ring's pen",
          len(ring_b) == 1 and [nth(s_) for s_ in ring_b[0]["sel"]] == [10, 12, 13] and len(alone) == 1 and nth(alone[0]["sel"]) == 11
          and alone[0]["at"] >= ring_b[0]["at"] + ring_b[0]["dur"] + 0.3 * choreograph.CHART_FOCUS_PAUSE - 1e-3
          and alone[0].get("geo", {}).get("a0") == 7.10
          and alone[0]["dur"] >= 0.25 - 1e-6 and alone[0]["dur"] / (8.55 - 7.10) >= ring_b[0]["dur"] / (10.95 - 4.71) - 1e-3, fb)
    check("charts: the inverse of the deck's out-ease puts the pen where the ease has it (power3.out, expo.out, linear)",
          abs(1 - (1 - choreograph._ease_inv("power3.out", 0.6)) ** 4 - 0.6) < 1e-9 and abs(1 - 2 ** (-10 * choreograph._ease_inv("expo.out", 0.6)) - 0.6) < 1e-9
          and choreograph._ease_inv("none", 0.3) == 0.3)

    # ── the budget rule for chart slides (2026-12): the chart's clock fits the slide's budget, down to 75 %; the rest is said ──
    auto = dict(pack("corporate", level="auto"), entranceBudgetMs=1400)
    sp = choreograph.build_spec(slide(bar_chart(note=False)), auto, "03-c.html", "t", "h", slide_n=3)
    free_beats, free = choreograph.plan_chart(bar_chart(note=False))
    frame = by(sp, "chart-frame")
    free_durs = sorted((b["role"], b["dur"]) for b in free_beats)
    check("charts: a bar chart that runs past the slide's budget at its full clock (1.5 s against 1.4 s) fits it — the gaps between the bars give first (H5): the frame, the bars and the labels keep their durations",
          free > 1.4 and sp["total_ms"] <= sp["budget_ms"] == 1400 and "chart_over_ms" not in sp and frame and abs(frame[0]["dur"] - 0.4) < 1e-6
          and sorted((b["role"], b["dur"]) for b in sp["beats"] if b["role"].startswith("chart-")) == free_durs
          and not choreograph.chart_findings(sp) and not check_motion.plan_findings(sp),
          (sp["total_ms"], sp["budget_ms"], free, [(b["role"], b["at"], b["dur"]) for b in sp["beats"]]))
    sp = choreograph.build_spec(slide(bar_chart()), auto, "03-c.html", "t", "h", slide_n=3)
    frame = by(sp, "chart-frame")
    check("charts: a chart that does not fit even at 75 % of its clock grows the budget by the rest — and the plan says by how much (chart_over_ms, summary line)",
          sp.get("chart_over_ms", 0) > 0 and sp["budget_ms"] == 1400 + sp["chart_over_ms"] and sp["total_ms"] <= sp["budget_ms"]
          and abs(frame[0]["dur"] - 0.3) < 1e-6 and "chart_over_ms" not in choreograph.compact_spec(sp)
          and any("over the slide's budget" in ln for ln in choreograph.summary_lines({"slides": [dict(sp, file="03-c.html")]})),
          (sp.get("chart_over_ms"), sp["budget_ms"], sp["total_ms"], frame[0]["dur"] if frame else None))



def carry_plan_checks(check):
    """M5, no browser: the pair rules, the plan they write, what a plan may not be."""
    C = choreograph

    def el(i, x, y, w=64, h=64, text=None, font=0.0, **kw):
        e = {"id": i, "path": [2, 1], "tag": "div", "hasText": text is not None, "lines": 1 if text is not None else 0, "text": text or "",
             "box": {"x": x, "y": y, "w": w, "h": h}, "textBox": {"x": x, "y": y, "w": w, "h": h} if text is not None else None,
             "fontPx": font, "font": "sans|700|normal|normal", "lineHeight": "normal", "color": "rgb(0, 0, 0)", "paints": text is None,
             "scale": [1, 1], "rot": 0, "shown": True, "inline": False}
        e.update(kw)
        return e

    here, there, refused, notes = C.carry_moves([el("m", 709.66, 300.4, path=[3, 2])], [el("m", 79.5, 200.0)])
    mv = here[0] if here else {}
    check("carry: a pair is a move in whole painted pixels — round(A) − round(B), halves rounded up as the browser does — with both rests kept unrounded for the runtime",
          len(here) == 1 and not refused and mv.get("dx") == 630.0 and mv.get("dy") == 100.0 and mv.get("from") == [709.66, 300.4] and mv.get("rest") == [79.5, 200.0]
          and mv.get("sel") == [2, 1] and mv.get("text") is False, (here, refused))
    check("carry: the outgoing slide gets the mirror (its own path, the offset reversed, the rests swapped)",
          len(there) == 1 and there[0]["sel"] == [3, 2] and there[0]["dx"] == -630.0 and there[0]["dy"] == -100.0 and there[0]["from"] == [79.5, 200.0] and there[0]["rest"] == [709.66, 300.4], there)
    num = lambda x, y, **kw: el("n", x, y, 180, 60, text=kw.pop("text", "1,900h"), font=kw.pop("font", 56.0), **kw)
    ok_t = C.carry_moves([num(100, 600)], [num(1100, 300)])
    check("carry: text at the same size and the same words is carried on its first line box", len(ok_t[0]) == 1 and ok_t[0][0]["text"] is True and not ok_t[2], ok_t)
    check("carry: a mark whose pair is refused does not count as arriving, so its label decides how it builds; a pair that travels does, "
          "and a neighbour known by its marks alone is not judged",
          C._refused_here([num(100, 600)], [num(1100, 300, text="2,000h")]) == {"n"} and C._refused_here([num(100, 600)], [num(1100, 300)]) == set()
          and C._refused_here([{"id": "n"}], [num(1100, 300)]) == set() and C._refused_here(None, None) == set())
    cases = [
        ("words", [num(100, 600)], [num(1100, 300, text="2,000h")]),
        ("font-size", [num(100, 600, font=112.0)], [num(1100, 300, font=48.0)]),
        ("font", [num(100, 600)], [num(1100, 300, font_=1, **{"font": "serif|400|normal|normal"})]) if False else ("font", [num(100, 600)], [dict(num(1100, 300), font="serif|400|normal|normal")]),
        ("wrap", [num(100, 600)], [dict(num(1100, 300), lines=2)]),
        ("wrap", [dict(num(100, 600), lines=2, inline=True)], [dict(num(1100, 300), lines=2, inline=True)]),
        ("box-size", [num(100, 600)], [dict(num(1100, 300), paints=True, box={"x": 1080, "y": 280, "w": 260, "h": 100})]),
        ("transform", [el("m", 700, 300, scale=[1.2, 1.2])], [el("m", 80, 200)]),
        ("transform", [el("m", 700, 300)], [el("m", 80, 200, rot=0.1)]),
        ("kind", [el("m", 700, 300)], [num(80, 200, **{"id": "m"})]) if False else ("kind", [el("m", 700, 300)], [dict(num(80, 200), id="m")]),
        ("hidden", [el("m", 700, 300, shown=False)], [el("m", 80, 200)]),
        ("duplicate", [el("m", 700, 300)], [el("m", 80, 200), el("m", 300, 200)]),
    ]
    got = []
    for reason, a_, b_ in cases:
        h_, _, r_, _ = C.carry_moves(a_, b_)
        got.append((reason, [x["reason"] for x in r_], len(h_)))
    check("carry: a pair that breaks a rule is refused by name — other words, another font size or typeface, another wrap, another box, a rotated or scaled ancestor, "
          "text against a shape, hidden, marked twice — and nothing is carried",
          all(rs == [want] and n == 0 for want, rs, n in got) and all(want in C.CARRY_REASONS for want, _, _ in got), got)
    # A9 (2026-12-20): a shape, or a box that paints, whose size changes is a resize (no longer `box-size`)
    rz = [C.carry_moves([el("m", 700, 300)], [el("m", 80, 200, w=96, h=96)]),
          C.carry_moves([dict(num(100, 600), paints=True)], [dict(num(1100, 300), paints=True, box={"x": 1080, "y": 280, "w": 260, "h": 100})])]
    check("carry (A9): a shape, or a pill that paints its own box, whose size changes is carried as a resize (cross-fading layouts, capped), both ways",
          all(len(h_) == 1 and not r_ and (h_[0].get("morph") or {}).get("cross") and (t_[0].get("morph") or {}).get("cross")
              and h_[0]["moveS"] <= C.CARRY_MOVE_MAX_S for h_, t_, r_, _n in rz), rz)
    # A12 (2026-12): a pair in the same place at the same size is a hold, not a refusal; a size change is a resize in place (A9)
    hh, ht, hr, hn = C.carry_moves([el("m", 700, 300)], [el("m", 702, 303)])
    h0, _, _, _ = C.carry_moves([num(100, 600)], [num(100, 600)])
    hs = C.carry_moves([el("m", 700, 300)], [el("m", 700, 300, w=96, h=96)])
    check("carry (A12): an element in the same place at the same size is a hold — carried with a move of nothing (whole px), marked `hold`, on both sides; text too",
          len(hh) == 1 and not hr and hh[0].get("hold") is True and (hh[0]["dx"], hh[0]["dy"]) == (-2.0, -3.0) and ht[0].get("hold") is True
          and (ht[0]["dx"], ht[0]["dy"]) == (2.0, 3.0) and "holds its place" in hn[0]
          and len(h0) == 1 and h0[0].get("hold") and (h0[0]["dx"], h0[0]["dy"]) == (0.0, 0.0), (hh, ht, hr, hn, h0))
    check("carry (A12, A9): a same-place pair whose size changes is no hold — it resizes in place (a clip, nothing scaled)",
          len(hs[0]) == 1 and not hs[2] and not hs[0][0].get("hold") and (hs[0][0].get("morph") or {}).get("cross"), hs)
    two = C.carry_moves([el("a", 700, 300), el("b", 900, 300)], [el("a", 80, 200), el("b", 80, 500)])
    check("carry: one element travels per cut — a second valid pair is refused (cap), never dropped in silence",
          [m_["id"] for m_ in two[0]] == ["a"] and [(r["id"], r["reason"]) for r in two[2]] == [("b", "cap")] and len(two[1]) == 1, two)

    target = "#slide > :nth-child(2) > :nth-child(1)"
    beat = lambda i, role, effect, sel, at, **kw: dict({"id": i, "role": role, "effect": effect, "sel": sel, "at": at, "dur": 0.3}, **kw)

    def spec_with(steps, kpi_effect="count-up", group=False):
        cards = [f"#slide > :nth-child({k})" for k in (2, 3, 4)]
        beats = [beat("b1", "title", "fade-up", "#slide > :nth-child(1)", 0.0)]
        if group:
            beats.append(beat("b2", "card", "fade-up", cards, 0.3, n=3, stagger=0.1))
        else:
            beats += [beat("b2", "card", "fade-up", cards[0], 0.3), beat("b4", "card", "fade-up", cards[1], 0.5)]
        beats.append(beat("b3", "kpi", kpi_effect, target, 0.9, dur=1.1))
        return {"file": "02.html", "beats": beats, "steps": [], "carry": None, "transition_in": "push", "total_ms": 2000,
                "_steps": {"steps": steps, "kind": "columns", "score": 3, "riders": [["#slide > :nth-child(9)", "b3"]]} if steps else None}

    move = [{"id": "n", "sel": [2, 1], "text": True, "dx": 100.0, "dy": 0.0, "from": [200, 100], "rest": [100, 100]}]
    sp = C.apply_carry(spec_with([["b1"], ["b2", "b3"], ["b4"]]), [dict(m_) for m_ in move], "01.html", "sha256:abc", allowed={"fade", "fade-up"})
    b3 = next(b for b in sp["beats"] if b["id"] == "b3")
    check("carry: the arrival is written into the incoming slide — the move, the slide it comes from and that slide's hash, the `carry` cut",
          sp["transition_in"] == "carry" and sp["carry"]["move"] == move and sp["carry"]["from"] == "01.html" and sp["carry"]["from_hash"] == "sha256:abc"
          and sp["carry"].get("same") == [] and sp["carry"].get("place") == [], sp["carry"])
    check("carry: the carried number does not count up again — its beat becomes the quiet arrival, and the slide's length follows",
          b3["effect"] == "fade-up" and b3["dur"] <= 0.3 and sp["total_ms"] == int(round(max(b["at"] + C._span(b) for b in sp["beats"]) * 1000)), (b3, sp["total_ms"]))
    check("carry: every beat that owns the element — the element itself and the card that holds it — plays on arrival: its atoms move to the first step, the other steps keep their order",
          sp["_steps"]["steps"] == [["b1", "b2", "b3"], ["b4"]] and sp["_steps"]["riders"] == [], sp["_steps"])
    # one axis per slide: a slide that travels from the left keeps doing so once its number is carried
    sx = spec_with(None)
    for b in sx["beats"]:
        b["dir"] = "left"
    sx["axis"] = {"axis": "x", "dir": "left"}
    sx = C.apply_carry(sx, [dict(m_) for m_ in move], "01.html", "h", allowed={"fade", "fade-up"})
    bx = next(b for b in sx["beats"] if b["id"] == "b3")
    check("carry × one axis: the carried number's quiet arrival keeps the slide's direction (from the left) — no second axis, the slide's axis unchanged",
          bx["effect"] == "fade-up" and bx.get("dir") == "left" and C.slide_axis_findings(sx) == [] and C.axis_of_slide(sx) == ("x", "left"),
          (bx, C.slide_axis_findings(sx)))
    sp1 = C.apply_carry(spec_with([["b1"], ["b2", "b3"]]), [dict(m_) for m_ in move], "01.html", "h")
    check("carry: a grouping left with one step is no grouping (the slide is not stepped)", sp1["_steps"] is None, sp1["_steps"])
    spg = C.apply_carry(spec_with([["b1", "b2#1"], ["b2#2", "b3"], ["b2#3"]], group=True), [dict(m_) for m_ in move], "01.html", "h")
    check("carry: in a group beat only the member that holds the element moves to the first step",
          spg["_steps"]["steps"] == [["b1", "b2#1", "b3"], ["b2#2"], ["b2#3"]] or spg["_steps"]["steps"] == [["b1", "b2#1", "b2#2", "b3"], ["b2#3"]], spg["_steps"])
    own = [(b["id"], k) for b, k in C.carry_owners(spec_with(None, group=True), move)]
    check("carry: the owners of an element are the beat that is the element and the beat (or group member) that contains it", own == [("b2", 0), ("b3", None)], own)

    good = dict(sp, steps=sp["_steps"]["steps"])
    bad_step = dict(good, steps=[["b1", "b2"], ["b3"], ["b4"]])
    check("carry: a plan is checked whatever wrote it — an owner beat waiting for a key press, a carry cut with nothing carried, a move without its cut, two elements in one cut",
          C.carry_findings(good) == [] and any("waits for a key press" in f for f in C.carry_findings(bad_step))
          and any("no element is carried" in f for f in C.carry_findings({"transition_in": "carry", "beats": []}))
          and any("the cut is" in f for f in C.carry_findings(dict(good, transition_in="push")))
          and any("at most" in f for f in C.carry_findings(dict(good, carry=dict(good["carry"], move=move + move)))),
          (C.carry_findings(good), C.carry_findings(bad_step)))
    comp = C.compact_spec(dict(good, carry_refused=[{"id": "x", "reason": "alone", "detail": ""}], carryNext={"to": "03.html", "move": move, "to_hash": "h"}))
    check("carry: the inline spec carries the move tables and not the report (refusals stay in motion.json)",
          "carry_refused" not in comp and comp["carry"]["move"] == move and comp["carryNext"]["to"] == "03.html" and "_steps" not in comp, list(comp))

    # the deck pass: both sides written, a refusal on the incoming slide, a lonely mark, a slide with motion off
    specs = {f: {"file": f, "beats": [beat("b1", "title", "fade-up", "#slide > :nth-child(1)", 0.0)], "steps": [], "carry": None, "transition_in": None, "total_ms": 300, "_steps": None}
             for f in ("01.html", "02.html", "03.html", "05.html")}
    els = {"01.html": [el("m", 700, 300)], "02.html": [el("m", 80, 200), num(100, 600)], "03.html": [num(1100, 300, font=48.0), el("z", 10, 10)],
           "04.html": [{"id": "q"}], "05.html": [el("q", 500, 500)]}
    lines = C.plan_carries(["01.html", "02.html", "03.html", "04.html", "05.html"], specs, els, {}, {f: "sha256:" + f for f in els}, off_files={"04.html"})
    check("carry (deck): the incoming slide gets the move and the cut, the outgoing one the mirror and the hash of its neighbour",
          specs["02.html"]["transition_in"] == "carry" and specs["02.html"]["carry"]["from_hash"] == "sha256:01.html"
          and specs["01.html"]["carryNext"]["to"] == "02.html" and specs["01.html"]["carryNext"]["to_hash"] == "sha256:02.html"
          and specs["01.html"]["carryNext"]["move"][0]["dx"] == -specs["02.html"]["carry"]["move"][0]["dx"], (specs["01.html"].get("carryNext"), specs["02.html"].get("carry")))
    ref3 = [(r["id"], r["reason"]) for r in specs["03.html"].get("carry_refused") or []]
    check("carry (deck): a refused pair leaves the cut alone and is written down with its reason; a mark with no partner is said to do nothing; "
          "a pair across a slide with motion off is refused (off)",
          specs["03.html"]["transition_in"] is None and not (specs["03.html"].get("carry") or {}).get("move") and ("n", "font-size") in ref3 and ("z", "alone") in ref3
          and "carryNext" not in specs["02.html"] and any("refused (font-size)" in ln for ln in lines) and any("refused (alone)" in ln for ln in lines)
          and ("q", "off") in [(r["id"], r["reason"]) for r in specs["05.html"].get("carry_refused") or []] and specs["05.html"]["transition_in"] is None,
          (ref3, lines, specs["05.html"].get("carry_refused")))
    check("carry: assemble_deck keeps a planned `carry` cut and never takes it as a deck's own transition",
          "carry" in assemble_deck.TRANSITION_TYPES and "carry" not in assemble_deck.DECK_TRANSITION_TYPES)


def carry_deck_checks(check, ds, no_browser):
    """M5 on a seeded deck: the plan end to end, then the cut in the viewer."""
    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "carry")
        os.makedirs(deck)
        files = sorted(CARRY_SLIDES)
        for f in files:
            open(os.path.join(deck, f), "w", encoding="utf-8").write(_C_HEAD + CARRY_SLIDES[f] + _C_TAIL)
        json.dump({"deck": "Carry Test", "design_system": ds.root, "motion": {"enabled": True},
                   "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": "content", "visual": "none"} for n, f in enumerate(files, 1)]},
                  open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        asm, cho = os.path.join(HERE, "assemble_deck.py"), os.path.join(HERE, "choreograph.py")
        pa = run([asm, "--deck-dir", deck])
        pc = run([cho, "--deck-dir", deck])
        man = {}
        try:
            man = json.load(open(os.path.join(deck, "motion", "motion.json"), encoding="utf-8"))
        except (OSError, ValueError):
            pass
        by = {s_["file"]: s_ for s_ in man.get("slides", [])}
        if len(by) != len(files):
            check("carry deck: assembled and choreographed", False, (pa.stdout + pa.stderr + pc.stdout + pc.stderr)[-600:])
            return
        tr = man.get("transitions") or {}
        check("carry deck: the two valid pairs are planned as the carry cut, both sides written; the 96 → 48 px title is refused by name and its cut stays the deck's own; the lonely mark is reported",
              tr.get(files[1]) == "carry" and tr.get(files[3]) == "carry" and tr.get(files[4]) != "carry"
              and by[files[1]]["carry"]["move"][0]["id"] == "mark" and by[files[0]]["carryNext"]["to"] == files[1]
              and by[files[3]]["carry"]["move"][0]["id"] == "hours" and by[files[2]]["carryNext"]["to"] == files[3]
              and ("model", "font-size") in [(r["id"], r["reason"]) for r in by[files[4]].get("carry_refused") or []]
              and ("lonely", "alone") in [(r["id"], r["reason"]) for r in by[files[3]].get("carry_refused") or []]
              and "refused (font-size)" in pc.stdout and "refused (alone)" in pc.stdout
              and [c_["id"] for c_ in man.get("carried") or []] == ["mark", "hours"] and len(man.get("carry_refused") or []) == 2,
              (tr, pc.stdout[-500:]))
        own2 = choreograph.carry_owners(by[files[1]], by[files[1]]["carry"]["move"])
        later = {a for st_ in (by[files[1]].get("steps") or [])[1:] for a in st_}
        check("carry deck: the card that holds the carried tile plays on arrival — the planner's steps for that slide never leave it waiting for a key press",
              own2 and not choreograph.carry_findings(by[files[1]]) and not any(f"{b['id']}#{k + 1}" in later or b["id"] in later for b, k in own2 if k is not None),
              (by[files[1]].get("steps"), [(b["id"], k) for b, k in own2]))
        html_i = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
        check("carry deck: the viewer's config names the carry cut for the two incoming slides",
              html_i.count('"carry"') == 2 and f'"{files[1]}": "carry"' in html_i and f'"{files[3]}": "carry"' in html_i)
        run([asm, "--deck-dir", deck])
        html_j = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
        check("carry deck: assembling again after choreography keeps the cut (it is read back from motion.json)", f'"{files[1]}": "carry"' in html_j and f'"{files[3]}": "carry"' in html_j)
        check("carry deck: choreograph --check passes the fresh plan; check_gestures --deck and check_motion's plan rules pass it",
              run([cho, "--deck-dir", deck, "--check"]).returncode == 0 and run([os.path.join(HERE, "check_gestures.py"), "--deck", deck]).returncode == 0)
        inline0 = {f: choreograph.read_spec(open(os.path.join(deck, f), encoding="utf-8").read()) for f in files}
        check("carry deck: the inline spec of each side carries its table, with the neighbour's body hash",
              inline0[files[1]]["carry"]["from_hash"] == by[files[0]]["body_hash"] and inline0[files[0]]["carryNext"]["to_hash"] == by[files[1]]["body_hash"]
              and "carry_refused" not in inline0[files[4]], inline0[files[1]].get("carry"))
        # the outgoing slide of a pair changes: both sides are stale, and a --files run on one plans the other again
        p0 = os.path.join(deck, files[0])
        src0 = open(p0, encoding="utf-8").read()
        open(p0, "w", encoding="utf-8").write(src0.replace("left:120px;top:200px;width:320px", "left:160px;top:260px;width:320px"))
        pk = run([cho, "--deck-dir", deck, "--check"])
        check("carry deck: moving the element on ONE slide makes the pair stale on the other too — --check names both and the way to re-run",
              pk.returncode == 1 and "STALE motion spec" in pk.stdout and f"STALE carried pair: {files[1]}" in pk.stdout and files[0] in pk.stdout.split("re-run:")[-1] and files[1] in pk.stdout.split("re-run:")[-1],
              pk.stdout[-500:])
        pf = run([cho, "--deck-dir", deck, "--files", p0])
        man2 = json.load(open(os.path.join(deck, "motion", "motion.json"), encoding="utf-8"))
        by2 = {s_["file"]: s_ for s_ in man2.get("slides", [])}
        mv0, mv1 = by[files[1]]["carry"]["move"][0], by2[files[1]]["carry"]["move"][0]
        check("carry deck: a --files run on one side of a pair plans its neighbour again and measures both rests (the offset follows the edit), and the deck is current again",
              f"{files[1]}: planned again" in pf.stdout and mv1["dx"] == mv0["dx"] + 40 and mv1["dy"] == mv0["dy"] + 60 and len(by2) == len(files)
              and (man2.get("transitions") or {}).get(files[3]) == "carry" and run([cho, "--deck-dir", deck, "--check"]).returncode == 0,
              (mv0, mv1, pf.stdout[-400:]))
        open(p0, "w", encoding="utf-8").write(src0)
        run([cho, "--deck-dir", deck])
        if no_browser:
            return
        from playwright.sync_api import sync_playwright
        V = "window.__imprimaturViewer"
        EL = r"""() => { const root = document.getElementById('slide'); const pick = el => { if (!el) return null; const cs = getComputedStyle(el); let r = el.getBoundingClientRect();
              const tn = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
              if (tn.length) { const rg = document.createRange(); rg.selectNodeContents(el); const rs = [...rg.getClientRects()].filter(q => q.width > 1); if (rs.length) r = rs[0]; }
              return { x: r.left, y: r.top, w: r.width, h: r.height, vis: cs.visibility !== 'hidden', tf: cs.transform }; };
            return { orig: pick(root.querySelector('[data-carry="ID"]')), clone: pick(root.querySelector('[data-motion-standin="ID"]')),
                     n: root.querySelectorAll('[data-motion-standin]').length, rules: document.querySelectorAll('style[data-motion-carry]').length,
                     html: root.outerHTML, fade: Math.min(1, ...[...root.children].filter(c => !c.hasAttribute('data-motion-standin')).map(c => parseFloat(getComputedStyle(c).opacity))) }; }"""
        SPY = "() => { window.__got = []; window.addEventListener('message', e => { if (e.data && e.data.ns === 'imprimatur-motion') window.__got.push(e.data.type + (e.data.carry ? '+carry' : '') + (e.data.back ? '+back' : '')); }); }"

        def frames_of(pg):
            out = {}
            for fr in pg.frames:
                if fr is not pg.main_frame:
                    try:
                        out[fr.url.split("/")[-1].split("?")[0]] = fr
                    except Exception:
                        pass
            return out

        def static_html(solo, f):
            solo.goto("file://" + os.path.join(deck, f) + "?static=1", wait_until="networkidle")
            solo.wait_for_timeout(200)
            return solo.evaluate("document.getElementById('slide').outerHTML")

        def near(a_, b_, tol=1.0):
            return bool(a_ and b_) and abs(a_["x"] - b_["x"]) <= tol and abs(a_["y"] - b_["y"]) <= tol

        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
            solo, page = ctx.new_page(), ctx.new_page()
            rest_html = {f: static_html(solo, f) for f in files}
            page.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
            page.wait_for_timeout(900)
            if not page.evaluate(f"!!({V} && {V}.state().ready)"):
                print("(M5 browser checks skipped: the slides did not build — GSAP unreachable?)")
                browser.close()
                return
            for a_i, b_i, cid in ((0, 1, "mark"), (2, 3, "hours")):
                el_js = EL.replace("ID", cid)
                # ── forward, held ──
                page.evaluate(f"{V}.rest({a_i})"); page.wait_for_timeout(700)
                home_a = frames_of(page)[files[a_i]].evaluate(el_js)["orig"]
                plan = page.evaluate(f"{V}.hold({b_i})")
                fa, fb = frames_of(page)[files[a_i]], frames_of(page)[files[b_i]]
                page.evaluate(f"{V}.seek(0)")
                o0, i0 = fa.evaluate(el_js), fb.evaluate(el_js)
                check(f"carry cut {a_i + 1}→{b_i + 1}: the viewer plays the carry cut for the planned pair; at the key press the outgoing slide shows a stand-in exactly where the element was, the element itself hidden",
                      (plan or {}).get("type") == "carry" and plan.get("carry") == "fwd" and o0["n"] == 1 and near(o0["clone"], home_a, 0.6) and o0["orig"] and not o0["orig"]["vis"], (plan, o0["clone"], home_a))
                check(f"carry cut {a_i + 1}→{b_i + 1}: the arriving slide holds its stand-in at the OLD place, moved by its layout position — no transform on it, so nothing is scaled or resampled",
                      i0["n"] == 1 and near(i0["clone"], home_a, 1.0) and i0["clone"]["tf"] == "none" and not i0["orig"]["vis"] and i0["rules"] == 1, (i0["clone"], home_a))
                page.evaluate(f"{V}.seek({plan['ms'] - 1})")
                o1 = fa.evaluate(el_js)
                page.evaluate(f"{V}.seek({plan['ms'] + 1})")
                i1 = fb.evaluate(el_js)
                check(f"carry cut {a_i + 1}→{b_i + 1}: where the stages swap the element does not jump (under 1 px between the two stages) and everything else the outgoing slide built has faded",
                      near(o1["clone"], i1["clone"], 1.0) and o1["fade"] < 0.05, (o1["clone"], i1["clone"], o1["fade"]))
                page.evaluate(f"{V}.seek({plan['ms'] + 300})")
                mid = fb.evaluate(el_js)
                page.evaluate(f"{V}.seek({plan['ms'] + 2600})")
                end = fb.evaluate(el_js)
                page.evaluate(f"{V}.seek({plan['ms'] + 300})")
                mid2 = fb.evaluate(el_js)
                check(f"carry cut {a_i + 1}→{b_i + 1}: the stand-in travels and lands on the element's own place, then one is exchanged for the other; the same moment reached twice is the same frame",
                      mid["clone"] and not near(mid["clone"], home_a, 5) and not near(mid["clone"], end["orig"], 5) and end["orig"]["vis"] and (not end["clone"] or not end["clone"]["vis"])
                      and near(mid["clone"], mid2["clone"], 0.01), (mid["clone"], end["orig"], end["clone"]))
                page.evaluate(f"{V}.release()"); page.wait_for_timeout(300)
                done = frames_of(page)[files[b_i]].evaluate(el_js)
                check(f"carry cut {a_i + 1}→{b_i + 1}: released, the arriving slide is its static DOM — no stand-in, no rule left in the document",
                      done["n"] == 0 and done["rules"] == 0 and done["html"] == rest_html[files[b_i]], (done["n"], done["rules"]))
                home_b = done["orig"]
                # ── back, held ──
                plan_b = page.evaluate(f"{V}.hold({a_i})")
                fa, fb = frames_of(page)[files[a_i]], frames_of(page)[files[b_i]]
                page.evaluate(f"{V}.seek(0)")
                bo, bi = fb.evaluate(el_js), fa.evaluate(el_js)
                page.evaluate(f"{V}.seek({plan_b['ms'] + 900})")
                be = fa.evaluate(el_js)
                page.evaluate(f"{V}.release()"); page.wait_for_timeout(300)
                bdone = frames_of(page)[files[a_i]].evaluate(el_js)
                check(f"carry cut {b_i + 1}→{a_i + 1} (back): the same cut the other way — the earlier slide is shown finished with its content held back, the stand-in starts at the later slide's place and lands at home; released it is the static DOM",
                      (plan_b or {}).get("type") == "carry" and plan_b.get("carry") == "back" and plan_b.get("back") is True and near(bo["clone"], home_b, 0.6)
                      and near(bi["clone"], home_b, 1.0) and bi["fade"] < 0.05 and near(be["clone"] if be["clone"] and be["clone"]["vis"] else be["orig"], home_a, 0.6)
                      and bdone["n"] == 0 and bdone["rules"] == 0 and bdone["html"] == rest_html[files[a_i]], (plan_b, bi["clone"], home_b, bdone["n"]))
            # ── a refused pair, and a cut going back that is not a carry: the deck's own cut, the earlier slide finished, its content held back ──
            page.evaluate(f"{V}.rest(4)"); page.wait_for_timeout(500)
            plan_r = page.evaluate(f"{V}.hold(3)")
            f3 = frames_of(page)[files[3]]
            page.evaluate(f"{V}.seek(0)")
            r0 = f3.evaluate(EL.replace("ID", "model"))
            page.evaluate(f"{V}.seek({plan_r['ms'] + 600})")
            r1 = f3.evaluate(EL.replace("ID", "model"))
            page.evaluate(f"{V}.release()"); page.wait_for_timeout(200)
            # The deck's own cut decides how the finished slide comes in (viewer.js, GOING BACK): a cut that
            # shows both stages through each other (crossfade, pan, zoom) holds its content back until the
            # slide being left is nearly gone; a cut whose incoming stage is opaque all the way (`cover`: a
            # push, a hard cut, the leak) brings it in whole from the first frame. Until 2026-12-15 this
            # check knew only the crossfade the house and ACME packs use, and failed the game-studio
            # pack's push.
            if plan_r.get("cover"):
                arrives = r0["fade"] > 0.95 and r1["fade"] > 0.95 and plan_r.get("playAt", 0) == 0
            else:
                arrives = r0["fade"] < 0.05 and r1["fade"] > 0.95 and plan_r.get("playAt", 0) > 0.4 * plan_r["ms"]
            check("going back (no carried pair): the deck's own cut plays, no stand-in anywhere; the earlier slide is finished and its built content "
                  "fades in as one piece once the slide being left is nearly gone (on a cut that covers, a push, it comes in whole)",
                  plan_r.get("type") != "carry" and plan_r.get("back") is True and plan_r.get("carry") is None and r0["n"] == 0 and arrives
                  and frames_of(page)[files[3]].evaluate("document.getElementById('slide').outerHTML") == rest_html[files[3]],
                  (plan_r, r0["fade"], r1["fade"]))
            # ── real key presses: the arrow key carries, a jump does not ──
            page.evaluate(f"{V}.rest(0)"); page.wait_for_timeout(900)
            for fr in frames_of(page).values():
                fr.evaluate(SPY)
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            got_out = frames_of(page).get(files[0]).evaluate("window.__got") if files[0] in frames_of(page) else []
            page.wait_for_function(f"{V}.current() === 1 && !{V}.state().busy", timeout=8000)
            got_in = frames_of(page)[files[1]].evaluate("window.__got")
            moving = frames_of(page)[files[1]].evaluate(EL.replace("ID", "mark"))
            page.wait_for_timeout(2600)
            landed = frames_of(page)[files[1]].evaluate(EL.replace("ID", "mark"))
            check("key press →: the outgoing slide is asked and told to leave, the arriving one is entered with the carry; the stand-in is in flight when the cut ends, and 2.6 s later the slide is its static DOM",
                  "carry?" in got_out and "leave" in got_out and "carry?" in got_in and "enter+carry" in got_in and moving["n"] == 1
                  and landed["n"] == 0 and landed["rules"] == 0 and landed["html"] == rest_html[files[1]], (got_out, got_in, moving["n"], landed["n"]))
            page.evaluate(f"{V}.rest(0)"); page.wait_for_timeout(900)
            for fr in frames_of(page).values():
                fr.evaluate(SPY)
            page.keyboard.press("2"); page.keyboard.press("Enter")
            page.wait_for_timeout(150)
            j_out = frames_of(page).get(files[0]).evaluate("window.__got") if files[0] in frames_of(page) else ["?"]
            j_n = [fr.evaluate("document.querySelectorAll('[data-motion-standin]').length") for fr in frames_of(page).values()]
            page.wait_for_function(f"{V}.current() === 1 && !{V}.state().busy", timeout=8000)
            j_in = frames_of(page)[files[1]].evaluate("window.__got")
            check("a jump (digits + Enter) to the very same neighbour is not the carry cut: nobody is asked, nothing is left, no stand-in exists on either slide",
                  "leave" not in j_out and "carry?" not in j_out and "enter" in j_in and "enter+carry" not in j_in and j_n == [0] * len(j_n), (j_out, j_in, j_n))
            # ── a slide left in the middle of its build is frozen where it is, not snapped to its end ──
            page.evaluate(f"{V}.rest(1)"); page.wait_for_timeout(900)
            page.keyboard.press("ArrowRight")
            page.wait_for_function(f"{V}.current() === 2 && !{V}.state().busy", timeout=8000)
            f2 = frames_of(page)[files[2]]
            before = f2.evaluate("(() => { const m = window.__imprimaturMotion; return { p: m.tl.progress(), dur: m.tl.duration() }; })()")
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(60)
            try:
                during = f2.evaluate("(() => { const m = window.__imprimaturMotion; return { p: m.tl.progress(), paused: m.tl.paused(), left: !!m.leaveTl, n: document.querySelectorAll('[data-motion-standin]').length }; })()")
            except Exception as ex:
                during = {"error": str(ex)[:80]}
            page.wait_for_function(f"{V}.current() === 3 && !{V}.state().busy", timeout=8000)
            if before["p"] < 0.9 and not during.get("error"):
                check("leaving in mid-build: the slide's own timeline is paused where it was (not sent to its end), its stand-in is on stage, and the cut still arrives",
                      during["paused"] and during["left"] and during["p"] < 0.98 and abs(during["p"] - before["p"]) < 0.25 and during["n"] == 1, (before, during))
            else:
                print(f"(leaving in mid-build not judged: the slide had finished its build before the second press — {before}, {during})")
            # ── the static deck and reduced motion: never the carry cut ──
            st = ctx.new_page()
            st.goto("file://" + os.path.join(deck, "index.html") + "?static=1", wait_until="networkidle"); st.wait_for_timeout(600)
            st.keyboard.press("ArrowRight")
            st.wait_for_function(f"{V}.current() === 1 && !{V}.state().busy", timeout=8000)
            s_n = [fr.evaluate("document.querySelectorAll('[data-motion-standin]').length") for fr in frames_of(st).values()]
            check("the static deck (?static=1): → changes slide with no carry cut and no stand-in", s_n == [0] * len(s_n) and len(s_n) == 2, s_n)
            st.close()
            rctx = browser.new_context(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
            rp = rctx.new_page()
            rp.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle"); rp.wait_for_timeout(600)
            rp.evaluate("() => { window.__posted = []; const f = [...document.querySelectorAll('iframe')]; f.forEach(x => { const w = x.contentWindow, p = w.postMessage.bind(w); "
                        "try { w.postMessage = (m, o) => { window.__posted.push(m && m.type); return p(m, o); }; } catch (e) {} }); }")
            t_r = rp.evaluate("performance.now()")
            rp.keyboard.press("ArrowRight")
            rp.wait_for_function(f"{V}.current() === 1 && !{V}.state().busy", timeout=8000)
            took = rp.evaluate("performance.now()") - t_r
            r_n = [fr.evaluate("document.querySelectorAll('[data-motion-standin]').length") for fr in frames_of(rp).values()]
            check("reduced motion: the slides are static, so the viewer never asks for the carry cut (no wait for an answer that cannot come) and plays its own cut",
                  r_n == [0] * len(r_n) and took < 1500 and rp.evaluate(f"{V}.current()") == 1, (r_n, took))
            rctx.close()
            # ── presenter steps: the traveller has a clock of its own, and a step is told at rest only when it has landed ──
            sp_ = ctx.new_page()
            sp_.goto("file://" + os.path.join(deck, "index.html") + "?steps=1", wait_until="networkidle"); sp_.wait_for_timeout(900)
            n_steps = len(by[files[1]].get("steps") or [])
            sp_.keyboard.press("ArrowRight")
            sp_.wait_for_function(f"{V}.current() === 1 && !{V}.state().busy", timeout=8000)
            sp_.wait_for_function(f"{V}.state().settled", timeout=8000)
            at_settle = frames_of(sp_)[files[1]].evaluate(EL.replace("ID", "mark"))
            st_s = sp_.evaluate(f"{V}.state()")
            home2 = None
            solo.goto("file://" + os.path.join(deck, files[1]) + "?static=1", wait_until="networkidle"); solo.wait_for_timeout(150)
            home2 = solo.evaluate(EL.replace("ID", "mark"))["orig"]
            shown = at_settle["clone"] if at_settle["clone"] and at_settle["clone"]["vis"] else at_settle["orig"]
            check(f"steps on: arriving on the stepped slide ({n_steps} steps) the carried element is at its place by the time the first step is reported at rest — it never waits on a step pause short of its place",
                  st_s["stage"] == 0 and st_s["settled"] and near(shown, home2, 0.6) and at_settle["n"] == 0, (st_s, shown, home2, at_settle["n"]))
            presses = 0
            for _ in range(8):
                if sp_.evaluate(f"{V}.current()") != 1:
                    break
                sp_.keyboard.press("ArrowRight"); presses += 1
                sp_.wait_for_timeout(200)
                sp_.wait_for_function(f"!{V}.state().busy && ({V}.state().settled || {V}.current() !== 1)", timeout=8000)
            check("steps on: the slide then takes one key press per remaining step and one to leave — the carry cost no press",
                  presses == max(1, n_steps) and sp_.evaluate(f"{V}.current()") == 2, (presses, n_steps))
            sp_.keyboard.press("ArrowLeft")
            sp_.wait_for_function(f"{V}.current() === 1 && !{V}.state().busy && {V}.state().settled", timeout=8000)
            sp_.wait_for_timeout(200)
            back_s = sp_.evaluate(f"{V}.state()")
            bh = frames_of(sp_)[files[1]].evaluate("document.getElementById('slide').outerHTML")
            check("steps on: back from the next slide shows the stepped slide finished, on its last step, as the static DOM",
                  back_s["stage"] == max(1, n_steps) - 1 and bh == rest_html[files[1]], back_s)
            for _ in range(max(1, n_steps) - 1):
                sp_.keyboard.press("ArrowLeft"); sp_.wait_for_timeout(350)
            sp_.keyboard.press("ArrowLeft")
            sp_.wait_for_function(f"{V}.current() === 0 && !{V}.state().busy", timeout=8000)
            sp_.wait_for_timeout(1500)
            b0 = frames_of(sp_)[files[0]].evaluate(EL.replace("ID", "mark"))
            check("steps on: walking the steps down and one more press back is the carry cut the other way; the first slide ends as its static DOM",
                  b0["n"] == 0 and b0["rules"] == 0 and b0["html"] == rest_html[files[0]], (b0["n"], b0["rules"]))
            browser.close()


READY_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>r</title>{head}</head>
<body style="margin:0;background:#fff"><div id="slide" style="position:relative;width:1920px;height:1080px;font:32px sans-serif">
<h1 style="margin:80px;font-size:64px">A title</h1><p style="margin:80px">Body text of the slide.</p></div></body></html>
"""


def readiness_checks(check, ds):
    """The planner reads a slide only once it is the slide: a slide whose stylesheet, runtime or
    font did not arrive is never planned from — the run stops, says why, exits 2, writes nothing."""
    env = {**os.environ, "DECK_DESIGN_SYSTEM": ds.root}
    with tempfile.TemporaryDirectory() as tmp:
        ok = os.path.join(tmp, "01-ready.html")
        open(ok, "w", encoding="utf-8").write(READY_PAGE.format(head=""))
        _, p = dry_run(ds, [ok])
        check("readiness: a slide with nothing left to load is read (exit 0, no error)", p.returncode == 0 and "error:" not in p.stderr, (p.stdout + p.stderr)[-300:])
        for what, head, needle in (
                ("the Tailwind runtime cannot be fetched", '<script src="https://cdn.tailwindcss.invalid/runtime.js"></script>', "did not load"),
                ("a stylesheet is missing", '<link rel="stylesheet" href="missing.css">', "did not load"),
                ("a font the text uses is missing", '<style>@font-face{font-family:Gone;src:url(gone.woff2)} h1{font-family:Gone,sans-serif}</style>', "did not load")):
            deck = os.path.join(tmp, "deck-" + what.split()[1])
            os.makedirs(deck)
            src = READY_PAGE.format(head=head)
            for name in ("01-fine.html", "02-broken.html"):
                open(os.path.join(deck, name), "w", encoding="utf-8").write(src if name.startswith("02") else READY_PAGE.format(head=""))
            json.dump({"deck": "r", "design_system": ds.root, "motion": {"enabled": True},
                       "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": "01-cover", "visual": "none"} for n, f in ((1, "01-fine.html"), (2, "02-broken.html"))]},
                      open(os.path.join(deck, "deck-state.json"), "w"))
            p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env)
            same = all(open(os.path.join(deck, n), encoding="utf-8").read() == (src if n.startswith("02") else READY_PAGE.format(head="")) for n in ("01-fine.html", "02-broken.html"))
            check(f"readiness: {what} — the run names the slide and the cause, exits 2 and writes no plan (not the slide before it either)",
                  p.returncode == 2 and "error: 02-broken.html" in p.stderr and needle in p.stderr and "no plan was written" in p.stderr and same
                  and not os.path.exists(os.path.join(deck, "motion", "motion.json")), f"rc={p.returncode} {p.stderr[-400:]}")
            d2 = run([os.path.join(HERE, "choreograph.py"), "--dry-run", "--json", "--files", os.path.join(deck, "02-broken.html")], env=env)
            check(f"readiness: {what} — a dry run refuses it too, and prints no plan", d2.returncode == 2 and '"beats"' not in d2.stdout, f"rc={d2.returncode} {d2.stdout[-200:]}")


def carry_ready_checks(check, ds):
    """Readiness × the carried pair: a --files run on one slide of a pair plans its neighbour again
    (pull-in) — a neighbour that is not itself yet stops the run before anything is written; the
    stale-pair check (--check) reads files only, so it answers whatever the network does."""
    env = {**os.environ, "DECK_DESIGN_SYSTEM": ds.root}
    sq = '<div data-carry="k" style="position:absolute;left:{x}px;top:{y}px;width:64px;height:64px;background:#222"></div></div></body>'
    page = lambda x, y, head="": READY_PAGE.format(head=head).replace("</div></body>", sq.format(x=x, y=y))
    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "pair")
        os.makedirs(deck)
        names = ("01-from.html", "02-to.html")
        for name, (x, y) in zip(names, ((300, 700), (1500, 300))):
            open(os.path.join(deck, name), "w", encoding="utf-8").write(page(x, y))
        json.dump({"deck": "r", "design_system": ds.root, "motion": {"enabled": True},
                   "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": "01-cover", "visual": "none"} for n, f in enumerate(names, 1)]},
                  open(os.path.join(deck, "deck-state.json"), "w"))
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env)
        man_path = os.path.join(deck, "motion", "motion.json")
        man = json.load(open(man_path, encoding="utf-8")) if os.path.isfile(man_path) else {}
        to = next((s for s in man.get("slides", []) if s.get("file") == names[1]), {})
        check("readiness × carry: a deck whose slides are ready plans the pair (exit 0, the second slide arrives by the carry cut)",
              p.returncode == 0 and to.get("transition_in") == "carry", f"rc={p.returncode} {to.get('transition_in')} {p.stderr[-300:]}")
        if p.returncode != 0:
            return
        before = {n: open(os.path.join(deck, n), encoding="utf-8").read() for n in names}
        man_before = open(man_path, encoding="utf-8").read()
        # the neighbour is edited (its square moves: the pair's offset is out of date) and its stylesheet no longer loads
        broken = before[names[0]].replace("</head>", '<link rel="stylesheet" href="missing.css"></head>', 1).replace("left:300px", "left:340px", 1)
        open(os.path.join(deck, names[0]), "w", encoding="utf-8").write(broken)
        q = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--files", os.path.join(deck, names[1])], env=env)
        after = {n: open(os.path.join(deck, n), encoding="utf-8").read() for n in names}
        check("readiness × carry: --files on the second slide pulls its neighbour in; the neighbour's stylesheet did not load, so the run names the neighbour, exits 2 and writes nothing — neither slide, nor motion.json",
              q.returncode == 2 and "error: " + names[0] in q.stderr and "did not load" in q.stderr
              and after[names[1]] == before[names[1]] and after[names[0]] == broken and open(man_path, encoding="utf-8").read() == man_before,
              f"rc={q.returncode} {q.stderr[-400:]}")
        c = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--check"], env=env)
        check("readiness × carry: --check reads the files only — with the neighbour unloadable it still answers, naming the stale pair (exit 1)",
              c.returncode == 1 and "STALE carried pair" in c.stdout, f"rc={c.returncode} {c.stdout[-300:]} {c.stderr[-200:]}")


def nested_checks(check, ds):
    """2026-12, browser: rows inside two panels get a list beat of their own; a point inside a beat (a word
    of the title, a line in a card) is built — the beat that holds it moves last, or it is split out and
    lands last — and the end state is still the static slide (check_motion)."""
    lang = choreograph.language_of(ds.motion())
    span = choreograph._span
    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        names = sorted(NESTED_SLIDES)
        for n_ in names:
            open(os.path.join(deck, n_), "w", encoding="utf-8").write(_N_HEAD + NESTED_SLIDES[n_] + _C_TAIL)
        plans, p = dry_run(ds, [os.path.join(deck, n_) for n_ in names])
        by = {s_["file"]: s_ for s_ in plans}
        pan = by.get("01-panels.html") or {"beats": []}
        cards = [b for b in pan["beats"] if b["role"] == "card"]
        rows = [b for b in pan["beats"] if b["role"] == "list-item" and isinstance(b["sel"], list)]
        card_sels = cards[0]["sel"] if cards and isinstance(cards[0]["sel"], list) else []
        def member_start(b, k):
            return b["at"] + (b["order"][k] if b.get("order") else k) * b.get("stagger", 0)
        follows = all(any(r["sel"][0].startswith(cs + " > ") and r["at"] >= member_start(cards[0], k) + 0.6 * cards[0]["dur"] - 0.002
                          for k, cs in enumerate(card_sels)) for r in rows)
        check("rows inside two panels: each panel's five item/reason rows are a list beat of their own (they rode inside their panel: one beat)",
              len(cards) == 1 and len(card_sels) == 2 and len(rows) == 2 and all(r["n"] == 5 for r in rows),
              ([(b["role"], b.get("n"), b["effect"]) for b in pan["beats"]], (p.stdout + p.stderr)[-200:]))
        check("rows inside two panels: a panel's rows set off once that panel is 60 % of the way in, then row by row",
              rows and follows and all(r.get("stagger", 0) > 0 for r in rows), [(b["role"], b["at"], b["dur"], b.get("stagger")) for b in pan["beats"]])
        if lang["textScale"]:
            print(f"(skipped: a point inside a beat — this pack's personality ({lang['name']}) plays an emphasis gesture)")
        else:
            hold = lang["holdMs"] / 1000.0

            def last_after_hold(s_, sel):
                bs = s_["beats"]
                lb = [b for b in bs if b["sel"] == sel]
                rest = [b for b in bs if b["sel"] != sel]
                return bool(lb) and bs[-1] is lb[0] and lb[0]["at"] >= max(b["at"] + span(b) for b in rest) + hold - 0.002
            tw = by.get("02-title-word.html") or {"beats": []}
            e = tw.get("emphasis") or {}
            title = [b for b in tw["beats"] if b["role"] == "title"]
            check("a point inside the title (a <span> in the h1): the title keeps its place, the span is split out and lands last, after the hold — no silent hold",
                  (tw.get("effects") or {}).get("emphasis") == "last" and e.get("from") == "data-motion" and title and title[0]["at"] <= 0.2
                  and last_after_hold(tw, e.get("sel")) and tw["beats"][-1]["effect"] == "fade" and "twice as fast" in tw["beats"][-1].get("text", ""),
                  ([(b["role"], b["effect"], b["at"], b.get("text", "")[:20]) for b in tw["beats"]], e, tw.get("effects")))
            c2 = by.get("03-card-line.html") or {"beats": []}
            e2 = c2.get("emphasis") or {}
            check("a point inside one of two cards (a <p>): the pair is not split, the line is split out and lands last, after the hold",
                  (c2.get("effects") or {}).get("emphasis") == "last" and last_after_hold(c2, e2.get("sel"))
                  and any(b["role"] == "card" and b.get("n") == 2 for b in c2["beats"]),
                  ([(b["role"], b.get("n"), b["effect"], b["at"]) for b in c2["beats"]], e2))
            c3 = by.get("04-card-three.html") or {"beats": []}
            e3 = c3.get("emphasis") or {}
            check("a point inside one of three cards: that card leaves the group and lands last, after the hold; the plan names it (emphasis.via)",
                  (c3.get("effects") or {}).get("emphasis") == "last" and e3.get("via") and e3["sel"].startswith(e3["via"] + " > ")
                  and last_after_hold(c3, e3["via"]) and any(b["role"] == "card" and b.get("n") == 2 for b in c3["beats"]),
                  ([(b["role"], b.get("n"), b["effect"], b["at"]) for b in c3["beats"]], e3))
        # built for real: the end state is the static slide on every fixture (check_motion: end state, plan findings)
        json.dump({"deck": "nested", "design_system": ds.root, "motion": {"enabled": True},
                   "slides": [{"n": i + 1, "file": f, "title": f, "status": "written", "template": "x", "visual": "none"} for i, f in enumerate(names)]},
                  open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        env = {**os.environ, "DECK_DESIGN_SYSTEM": ds.root}
        run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=env)
        r = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env)
        cm = run([os.path.join(HERE, "check_motion.py")] + [os.path.join(deck, n_) for n_ in names] + ["--json"], env=env)
        try:
            res = json.loads(cm.stdout[cm.stdout.index("{"):])
            bad = {f: i_.get("findings") for f, i_ in res["files"].items() if i_.get("findings")}
        except Exception:
            res, bad = None, {"?": (cm.stdout + cm.stderr)[-300:]}
        check("rows and points inside beats, built and played: the end state is the static slide on every fixture, no check_motion finding",
              r.returncode == 0 and res is not None and len(res["files"]) == len(names) and not bad, (r.stdout[-200:], bad))
        if not lang["textScale"]:
            summ = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--summary"], env=env).stdout
            check("--summary says how each point was made (no line says a silent hold for a point inside a beat)",
                  "02-title-word.html" in summ and "emphasis=data-motion" in summ, summ[-400:])


def never_checks(check, ds):
    """check_motion's never-animate check, live: a beat on a never region is a finding; a marked
    chart under a generic never selector is not; what a selector names inside the chart still is."""
    import check_motion
    never = ["svg[role='img']", "[data-client-logo]"]
    body = ('<h1 id="t" style="margin:80px;font-size:64px">A title</h1><div data-client-logo id="lg" style="position:absolute;left:80px;top:900px">Logo</div>'
            '<div data-client-logo id="lg2" style="position:absolute;left:400px;top:900px">Another</div>'
            '<svg role="img" viewBox="0 0 600 300" style="position:absolute;left:80px;top:300px;width:600px;height:300px">'
            '<rect id="m" x="40" y="100" width="80" height="200" fill="#333" data-chart-part="mark"/><g data-client-logo><rect id="cl" x="400" y="20" width="60" height="30" fill="#999"/></g></svg>')
    html = READY_PAGE.replace('<h1 style="margin:80px;font-size:64px">A title</h1><p style="margin:80px">Body text of the slide.</p>', body).format(head="")
    beat = lambda i, role, sel, fx="fade": {"id": i, "role": role, "sel": sel, "effect": fx, "at": 0.1, "dur": 0.3}
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "motion"))
        shutil.copy(choreograph.RUNTIME_SRC, os.path.join(tmp, "motion", "motion.js"))
        spec = {"v": 1, "file": "01-never.html", "body_hash": choreograph.body_hash(html), "idle": [], "steps": [], "budget_ms": 2000, "total_ms": 400,
                "language": "corporate", "easing": {"in": "power3.out", "hero": "power4.out", "move": "power2.inOut"},
                "scale": {"in": 0.94, "hero": 1.0, "textScale": False}, "distancePx": 24, "blur": "none", "intensity": 1, "never": never, "emphasis": None,
                "beats": [beat("b1", "title", "#t"), beat("b2", "image", "#lg"), dict(beat("b3", "chart-mark", "#m", "grow-bar"), chart=1),
                          dict(beat("b4", "chart-mark", "#cl"), chart=1), beat("b5", "scene", "#lg2")]}
        f = os.path.join(tmp, "01-never.html")
        open(f, "w", encoding="utf-8").write(html.replace("</head>", choreograph.block_for(spec, ds.motion().get("gsapUrl") or "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js") + "</head>", 1))
        p = run([os.path.join(HERE, "check_motion.py"), f, "--json"], env={**os.environ, "DECK_DESIGN_SYSTEM": ds.root})
        try:
            info = json.loads(p.stdout)["files"]["01-never.html"]
        except Exception:
            info = {"findings": [p.stdout[-300:] + p.stderr[-300:]]}
        if info.get("note") and "gsap" in str(info["note"]).lower():
            print(f"(never check skipped: {info['note']} — offline?)")
            return
        hits = [x for x in info.get("findings") or [] if "never-animate region" in x]
        check("check_motion: a beat on a never region is a finding, and so is one on something a never selector names INSIDE a marked chart",
              len(hits) == 2 and hits[0].startswith("b2 ") and hits[1].startswith("b4 "), info.get("findings"))
        check("check_motion: the mark of a chart whose own <svg> a generic never selector matches is not a finding (lifted on purpose), nor is a director's scene beat",
              not any(x.startswith(("b3 ", "b5 ")) for x in hits), hits)


def main():
    global GUARD
    no_browser = "--no-browser" in sys.argv
    results = []
    GUARD = stall_guard.arm(__file__)

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {str(detail)[:400]}" if detail and not ok else ""))
        GUARD.tick(name)

    ds = load()
    if not isinstance(ds.get("motion"), dict):
        # The engine never animates a brand that has not said how it moves (ds_config.motion):
        # with no block the viewer stays plain and choreograph.py is a no-op, so there is
        # nothing here to test — skip, the way the evals skip a pack without fixtures.
        print(f"pack declares no `motion` block — the deck-motion gate has nothing to test — skipping [{ds.name}]")
        return 0
    check("pack declares a motion block (motion_enabled)", ds.motion_enabled(),
          "this pack has no `motion` block — the M1 tests need one")
    pack_t = ds.motion()["transition"]["type"]

    plan_checks(check)
    carry_plan_checks(check)

    # ── a test that waits forever fails instead, in bounded time, naming its line (stall_guard) ──
    import time as _time
    sg = os.path.join(HERE, "stall_guard.py")
    t0 = _time.monotonic(); p = run([sg, "--selftest", "sleep", "2"]); took = _time.monotonic() - t0
    check("stall guard: a run in which nothing finishes for the limit exits 3 with one FAIL line — the last check that finished and the line it is stuck on",
          p.returncode == stall_guard.EXIT_CODE and took < 20 and "FAIL  STALLED: nothing finished for 2 s after the check “the one before”" in p.stdout
          and "stall_guard.py:" in p.stdout and "time.sleep(600)" in p.stdout and "not stalled" not in p.stdout, f"rc={p.returncode} {took:.1f}s {p.stdout[-300:]}")
    if not no_browser:
        t0 = _time.monotonic(); p = run([sg, "--selftest", "thenable", "4"]); took = _time.monotonic() - t0
        check("stall guard: an evaluate handed a thenable that never resolves (what a GSAP timeline is until it completes) is stopped the same way, the evaluate line named",
              p.returncode == stall_guard.EXIT_CODE and took < 40 and "FAIL  STALLED" in p.stdout and "page.evaluate(" in p.stdout, f"rc={p.returncode} {took:.1f}s {p.stdout[-300:]}{p.stderr[-200:]}")

    with tempfile.TemporaryDirectory() as tmp:
        # ── disabled deck: plain viewer, byte-identical to build_index_html ──
        deck, files = make_deck(os.path.join(tmp, "off"), ds, motion={"enabled": False})
        p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck])
        html = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
        check("disabled deck: assemble_deck exits 0 and reports the plain viewer",
              p.returncode == 0 and "plain viewer" in p.stdout, p.stdout + p.stderr)
        check("disabled deck: index.html is the plain template byte-for-byte",
              html == assemble_deck.build_index_html("Motion Test", files))
        check("disabled deck: no motion/ folder, metadata motion.enabled=false",
              not os.path.isdir(os.path.join(deck, "motion"))
              and json.load(open(os.path.join(deck, "deck-metadata.json")))["motion"] == {"enabled": False})

        # ── no field, no brief line → still plain (default = no) ──
        deck0, _ = make_deck(os.path.join(tmp, "unset"), ds)
        run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck0])
        check("unanswered deck: default is the plain viewer",
              "viewer.js" not in open(os.path.join(deck0, "index.html"), encoding="utf-8").read())

        # ── brief fallback ──
        deck1, _ = make_deck(os.path.join(tmp, "brief"), ds, brief_motion="yes · zoom-through · steps")
        p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck1])
        cfg = open(os.path.join(deck1, "index.html"), encoding="utf-8").read()
        # a whole-stage zoom is played only where the personality lets text scale; elsewhere it is a crossfade
        zoom_ok = bool(choreograph.language_of(ds.motion()).get("textScale"))
        want_cut = "zoom-through" if zoom_ok else "crossfade"
        check(f"brief fallback: `Motion: yes · zoom-through · steps` selects the motion viewer with those settings ({want_cut} for this personality)",
              f'"type": "{want_cut}"' in cfg and f'"scaleStage": {"true" if zoom_ok else "false"}' in cfg and '"steps": true' in cfg and "motion/viewer.js" in cfg,
              p.stdout + p.stderr)

        # ── enabled deck with a transition override ──
        deck, files = make_deck(os.path.join(tmp, "on"), ds, motion={"enabled": True, "transition": "push"})
        p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck])
        html = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
        meta = json.load(open(os.path.join(deck, "deck-metadata.json")))
        check("enabled deck: assemble_deck reports the motion viewer", p.returncode == 0 and "motion viewer: push" in p.stdout,
              p.stdout + p.stderr)
        check("enabled deck: two stages + motion/viewer.js referenced, deck override wins over pack default",
              'id="stage-a"' in html and 'id="stage-b"' in html and 'src="motion/viewer.js"' in html
              and '"type": "push"' in html, f"pack default was {pack_t}")
        check("enabled deck: motion/viewer.js copied; metadata records motion",
              os.path.isfile(os.path.join(deck, "motion", "viewer.js"))
              and meta.get("motion", {}).get("enabled") is True and meta["motion"]["transition"] == "push")
        check("enabled deck: no new NN-*.html or *.html beside the slides (export globs untouched)",
              sorted(f for f in os.listdir(deck) if f.endswith(".html")) == sorted(files + ["index.html"]))

        if no_browser:
            print("(browser checks skipped)")
        else:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError:
                check("playwright importable", False, "pip install playwright && python3 -m playwright install chromium")
                sync_playwright = None
            if sync_playwright:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch()
                    page = browser.new_page(viewport={"width": 1280, "height": 720})
                    url = "file://" + os.path.join(deck, "index.html")
                    page.goto(url)
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '1 / 3'", timeout=5000)

                    def active_src():
                        return page.evaluate("""() => {
                            const st = [...document.querySelectorAll('.stage')]
                              .sort((a,b) => (parseInt(b.style.zIndex)||0) - (parseInt(a.style.zIndex)||0))[0];
                            return st.querySelector('iframe').getAttribute('src') || '';
                        }""")

                    def idle_src():
                        return page.evaluate("""() => {
                            const st = [...document.querySelectorAll('.stage')]
                              .sort((a,b) => (parseInt(a.style.zIndex)||0) - (parseInt(b.style.zIndex)||0))[0];
                            return st.querySelector('iframe').getAttribute('src') || '';
                        }""")
                    page.wait_for_function("document.querySelectorAll('.stage iframe')[1].getAttribute('src')", timeout=5000)
                    check("viewer: slide 1 active, slide 2 preloaded in the idle stage",
                          active_src().endswith("01-one.html") and idle_src().endswith("02-two.html"),
                          f"active={active_src()} idle={idle_src()}")
                    page.keyboard.press("ArrowRight")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '2 / 3'", timeout=5000)
                    check("viewer: ArrowRight → 2 / 3 with slide 2 on the active stage", active_src().endswith("02-two.html"), active_src())
                    page.keyboard.press("ArrowRight")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '3 / 3'", timeout=5000)
                    page.keyboard.press("ArrowRight")  # past the end: stays
                    page.wait_for_timeout(300)
                    check("viewer: ArrowRight at the last slide stays on 3 / 3",
                          page.inner_text("#counter").strip() == "3 / 3" and active_src().endswith("03-three.html"))
                    page.keyboard.press("ArrowLeft")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '2 / 3'", timeout=5000)
                    check("viewer: ArrowLeft → 2 / 3", active_src().endswith("02-two.html"), active_src())
                    page.keyboard.press("Home")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '1 / 3'", timeout=5000)
                    page.keyboard.press("End")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '3 / 3'", timeout=5000)
                    check("viewer: Home / End jump to the first / last slide", active_src().endswith("03-three.html"))
                    page.keyboard.type("2")
                    page.keyboard.press("Enter")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '2 / 3'", timeout=5000)
                    check("viewer: digits + Enter go to that slide", active_src().endswith("02-two.html"))
                    visible = page.evaluate("""() => [...document.querySelectorAll('.stage')]
                        .filter(s => getComputedStyle(s).visibility === 'visible' && parseFloat(getComputedStyle(s).opacity) > 0.99).length""")
                    check("viewer: exactly one stage visible after a transition", visible == 1, f"visible stages: {visible}")
                    page.goto(url + "?static=1")
                    page.wait_for_function("document.querySelectorAll('.stage iframe')[0].getAttribute('src')", timeout=5000)
                    check("viewer: ?static=1 propagates to the slide frames", "static=1" in active_src(), active_src())
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.keyboard.press("ArrowRight")
                    page.wait_for_function("document.getElementById('counter').textContent.trim() === '2 / 3'", timeout=5000)
                    check("viewer: no page errors in static mode", not errors, errors)
                    browser.close()

    # ══ fixtures · templates from the ACTIVE pack, by structure (see FIXTURE_SHAPES) ═════
    import hashlib
    tpls = sorted(glob.glob(os.path.join(ds.templates_dir, "*.html")))
    if no_browser:
        # the templates sweep is a browser-stage check; here only the fixture roles are needed,
        # so plan in chunks of 12 (one launch each) and stop once every role is filled
        plans, sweep_p, need = [], None, ("cards", "flow", "grid")
        for i in range(0, len(tpls), 12):
            chunk, _ = dry_run(ds, tpls[i:i + 12])
            plans += chunk
            if all(pick_fixtures(ds, plans, need).values()):
                break
    else:
        plans, sweep_p = dry_run(ds, tpls)
    fx = pick_fixtures(ds, plans)
    print("fixtures (by structure): " + ", ".join(f"{k}={v}" for k, v in fx.items()))
    for role in ("cards", "flow", "grid"):
        # A pack without a template of that shape has nothing to test for it (ACME ships no
        # KPI-counter cards and no connector diagram); the shape-specific checks below skip.
        if fx[role]:
            check(f"pack has a template with {FIXTURE_SHAPES[role][0]} (the '{role}' fixture)", True)
        else:
            print(f"(skipped: no template of this pack has {FIXTURE_SHAPES[role][0]} — the '{role}' fixture checks need one)")

    # ══ M2 · choreography on a real deck ═══════════════════════════════════════
    if not (fx["cards"] and fx["flow"]):
        print("(M2 skipped: no fixture)")
    with tempfile.TemporaryDirectory() as tmp:
      if fx["cards"] and fx["flow"]:
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        plan = [(1, fx["cover"], "cover"), (2, fx["cards"], "cards"), (3, fx["flow"], "flow")]
        files = []
        for n, tpl, slug in plan:
            p = run([os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", tpl, "--n", str(n), "--slug", slug])
            if p.returncode != 0:
                check(f"new_slide {tpl}", False, p.stderr[-300:])
            files.append(f"{n:02d}-{slug}.html")
        state = {"deck": "Motion M2", "design_system": ds.root, "motion": {"enabled": True, "transition": "crossfade"},
                 "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": tpl, "visual": "none"}
                            for (n, tpl, _), f in zip(plan, files)]}
        json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        open(os.path.join(deck, "narrative-outline.md"), "w", encoding="utf-8").write("\n".join([
            "# Narrative Outline — Motion M2", "Framework: SCQA", "",
            "## SLIDE 1: Cover", "Message: cover", "Emphasis: the title", "",
            "## SLIDE 2: Toolsets", "Message: automation end to end",
            "Emphasis: the efficiency gain for assessment — up to 75%", "",
            "## SLIDE 3: Flow", "Message: extraction to results", "Emphasis: the structured results box", ""]))
        originals = {f: open(os.path.join(deck, f), "rb").read() for f in files}
        base = {}
        if not no_browser:
            q0 = run([os.path.join(HERE, "qa.py"), "--deck-dir", deck, "--json", "--no-cache"])
            try:
                base = {f: (json.loads(q0.stdout).get("render_checks") or {}).get(f, {}).get("failures", 0) for f in files}
            except ValueError:
                base = {}

        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--stats"])
        check("choreograph: exits 0 and injects into every slide",
              p.returncode == 0 and p.stdout.count("inserted") == 3 and "browser_launches=1" in p.stderr,
              p.stdout[-600:] + p.stderr[-300:])
        check("choreograph: writes motion/motion.json and copies motion.js",
              os.path.isfile(os.path.join(deck, "motion", "motion.json")) and os.path.isfile(os.path.join(deck, "motion", "motion.js")))
        manifest = json.load(open(os.path.join(deck, "motion", "motion.json")))
        by_file = {s_["file"]: s_ for s_ in manifest["slides"]}
        # the per-slide cuts live in index.html; assembling the deck again after choreography must keep them
        import re as _re

        def index_cuts():
            mm = _re.search(r"window\.__DECK\s*=\s*(\{.*?\});", open(os.path.join(deck, "index.html"), encoding="utf-8").read(), _re.S)
            return json.loads(mm.group(1)).get("transitions") if mm else None
        p_again = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck])
        check("assemble after choreograph: index.html carries the per-slide cuts choreograph planned (it used to write an empty map and drop them)",
              p_again.returncode == 0 and bool(manifest.get("transitions")) and index_cuts() == manifest["transitions"],
              json.dumps({"manifest": manifest.get("transitions"), "index": index_cuts()}))
        s2 = by_file.get(files[1]) or {}
        check("choreograph: slide 2 (product cards) → cards stagger + count-ups, emphasis matched from the brief",
              any(b["role"] == "card" and b.get("n", 1) >= 3 for b in s2.get("beats", []))
              and any(b["effect"] == "count-up" for b in s2.get("beats", []))
              and (s2.get("emphasis") or {}).get("from") == "brief",
              json.dumps({"emphasis": s2.get("emphasis"), "roles": [b["role"] for b in s2.get("beats", [])]}))
        mo = ds.motion()
        cover_ms = int(template_override(mo, fx["cover"]).get("budgetMs", mo.get("entranceBudgetMs", 1600)))
        cover_budget = int(cover_ms * (float(mo.get("cinematicBudgetFactor", 1.4)) if mo.get("level") == "cinematic" else 1))
        check("choreograph: every slide within its entrance budget, cover uses the pack's budget for it (template override when declared)",
              all(s_["total_ms"] <= s_["budget_ms"] for s_ in manifest["slides"])
              and (by_file.get(files[0]) or {}).get("budget_ms") == cover_budget and by_file[files[0]].get("transition_in") == "none",
              json.dumps([(s_["file"], s_["total_ms"], s_["budget_ms"]) for s_ in manifest["slides"]]))
        for f in files:
            html = open(os.path.join(deck, f), encoding="utf-8").read()
            spec_len = len(html.split('id="imprimatur-motion-spec"', 1)[1].split("</script>", 1)[0].encode())
            inline = html.split('id="imprimatur-motion-spec"')[1].split("</script>")[0]
            check(f"choreograph: {f} inline spec ≤ 4 KB, compact child-index paths, no class/hex/text payload",
                  spec_len <= 4096 and '"sel":[' in inline and '"text":' not in inline and not any(
                      c in inline for c in (".text-", "#epam", "class=", "#slide >")),
                  f"{spec_len} B")
            v = run([os.path.join(HERE, "validate.py"), os.path.join(deck, f)])
            check(f"validate.py: {f} still passes with the injected block", v.returncode == 0, (v.stdout + v.stderr)[-500:])
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--summary"])
        check("choreograph: --summary prints the language line, the deck's directions + one line per slide, ≤ 3 KB",
              p.returncode == 0 and p.stdout.startswith("language:") and p.stdout.splitlines()[1].startswith("axis: ") and p.stdout.count("\n") == 5
              and p.stdout.count(" axis=") == 3 and len(p.stdout) <= 3072, p.stdout[:300])

        # QA: static == end state, pixel for pixel; nothing else regresses
        if not no_browser:
            q = run([os.path.join(HERE, "qa.py"), "--deck-dir", deck, "--json", "--no-cache"])
            try:
                qd = json.loads(q.stdout)
            except ValueError:
                qd = {}
                check("qa.py --json parses", False, (q.stdout + q.stderr)[-600:])
            rc = (qd.get("render_checks") or {})
            maes = {f: (rc.get(f) or {}).get("motion", {}) or {} for f in files}
            check("qa.py: motion check ran on every slide with MAE 0 (end state == static)",
                  all((maes[f].get("mae") == 0.0) for f in files) and all(not (rc.get(f) or {}).get("motion_fails") for f in files),
                  json.dumps({f: {"mae": maes[f].get("mae"), "fails": (rc.get(f) or {}).get("motion_fails")} for f in files}))
            after = {f: (rc.get(f) or {}).get("failures", 0) for f in files}
            check("qa.py: no regression from the block (failures per slide == pre-choreography baseline)",
                  bool(base) and all(after[f] == base.get(f, 0) for f in files),
                  json.dumps({"baseline": base, "after": after, "validate": {k: v["fails"] for k, v in (qd.get("validate") or {}).items() if v.get("fails")}})[:700])
            # the static predicate itself: under Playwright the runtime touches nothing
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto("file://" + os.path.join(deck, files[1]), wait_until="networkidle")
                page.wait_for_timeout(300)
                st = page.evaluate("() => ({static: window.__imprimaturMotion && window.__imprimaturMotion.static, built: window.__imprimaturMotion && window.__imprimaturMotion.built, veil: !!document.getElementById('imprimatur-motion-veil'), gsap: !!window.gsap})")
                check("runtime: under Playwright (webdriver) it is static, unbuilt, no veil, GSAP never fetched",
                      st.get("static") is True and st.get("built") is False and st.get("veil") is False and st.get("gsap") is False, json.dumps(st))
                static_html = page.evaluate("document.getElementById('slide').outerHTML")
                browser.close()
                # the live path: a browser that does not announce automation
                browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
                for fi, f in enumerate(files):
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto("file://" + os.path.join(deck, f) + "?static=1", wait_until="networkidle")
                    page.wait_for_timeout(300)
                    static_f = page.evaluate("document.getElementById('slide').outerHTML")
                    page.goto("file://" + os.path.join(deck, f), wait_until="networkidle")
                    try:
                        page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                        info = page.evaluate("window.__imprimaturMotion.info")
                    except Exception as e:
                        info = {"error": f"timeout: {e}"}
                    if info.get("error") and "gsap" in str(info["error"]).lower():
                        print(f"(live-path check skipped: {info['error']} — offline?)"); page.close(); break
                    live = page.evaluate("() => ({static: window.__imprimaturMotion.static, built: window.__imprimaturMotion.built, tl: !!(window.__timelines && Object.keys(window.__timelines).length), veil: !!document.getElementById('imprimatur-motion-veil'), dur: window.__imprimaturMotion.tl ? window.__imprimaturMotion.tl.duration() : 0})")
                    check(f"runtime: live path on {f} builds a paused timeline, lifts the veil, autoplays standalone",
                          live.get("static") is False and live.get("built") is True and live.get("tl") and live.get("veil") is False and live.get("dur", 0) > 0.3,
                          json.dumps({"info": info, "live": live}))
                    page.wait_for_timeout(int(info.get("total_ms", 1600)) + 700)
                    page.evaluate("window.__imprimaturMotion.toEnd()")   # leave the slide: idle camera/drift stop and restore
                    after = page.evaluate("document.getElementById('slide').outerHTML")
                    first = next((i for i in range(min(len(static_f), len(after))) if static_f[i] != after[i]), min(len(static_f), len(after)))
                    check(f"runtime: after the entrance {f} is byte-identical to the static slide (attributes, word splits, count-up text restored)",
                          after == static_f, f"len static={len(static_f)} after={len(after)}; first diff @{first}: "
                          f"static={static_f[max(0, first - 40):first + 80]!r} after={after[max(0, first - 40):first + 80]!r}")
                    page.close()
                browser.close()

        # ── director scene: a travelling token on the process-flow slide; the resting slide must still be static ──
        import choreograph as _ch
        flow = files[2]
        scene = {"v": 1, "slides": {flow: {"name": "test-journey", "keep": ["eyebrow", "title"], "beats": [
            {"id": "boxes", "effect": "spring", "sel": "#slide svg rect[rx]", "at": 0.0, "dur": 0.4, "stagger": 0.05},
            {"id": "journey", "effect": "travel", "sel": "#slide svg rect[rx]:nth-of-type(1)", "r": 10, "leg": 0.3, "dwell": 0.1, "trail": True,
             "waypoints": ["#slide svg rect[rx]:nth-of-type(2)", "#slide svg rect[rx]:nth-of-type(3)", "#slide svg rect[rx]:nth-of-type(4)"], "at": 0.5}],
            "emphasis": {"sel": "#slide h1", "effect": "focus-pull", "dur": 0.6}}}}
        os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
        json.dump(scene, open(os.path.join(deck, "motion", "director.json"), "w"))
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--files", os.path.join(deck, flow)])
        man = json.load(open(os.path.join(deck, "motion", "motion.json")))
        sflow = next(s_ for s_ in man["slides"] if s_["file"] == flow)
        check("director: scene merged — travel beat with resolved waypoints, kept opening beats, scene clock",
              p.returncode == 0 and sflow.get("scene") == "test-journey" and any(b["effect"] == "travel" and len(b.get("waypoints", [])) == 3 for b in sflow["beats"])
              and "resolve to nothing" not in p.stdout and any(b["role"] == "title" for b in sflow["beats"]), p.stdout[-400:])
        if not no_browser:
            q = run([os.path.join(HERE, "qa.py"), "--deck-dir", deck, "--files", os.path.join(deck, flow), "--json", "--no-cache"])
            try:
                e = json.loads(q.stdout)["render_checks"][flow]
            except Exception:
                e = {"motion": {}, "motion_fails": ["qa output unreadable"]}
            check("director: QA — resting slide identical (MAE 0), tokens and traces removed, no motion fails",
                  (e.get("motion") or {}).get("mae") == 0.0 and not e.get("motion_fails"), json.dumps({"mae": (e.get("motion") or {}).get("mae"), "fails": e.get("motion_fails")}))
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto("file://" + os.path.join(deck, flow) + "?static=1", wait_until="networkidle"); page.wait_for_timeout(300)
                static_f = page.evaluate("document.getElementById('slide').outerHTML")
                page.goto("file://" + os.path.join(deck, flow), wait_until="networkidle")
                try:
                    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                    info = page.evaluate("window.__imprimaturMotion.info")
                except Exception as ex:
                    info = {"error": str(ex)}
                if not (info.get("error") and "gsap" in str(info["error"]).lower()):
                    page.wait_for_timeout(900)
                    mid = page.evaluate("() => ({tokens: document.querySelectorAll('[data-motion-token]').length, path: !!window.MotionPathPlugin, progress: window.__imprimaturMotion.tl.progress()})")
                    check("director: live path — the token exists mid-scene and the MotionPath plugin loaded", mid.get("tokens", 0) >= 1 and mid.get("path") is True, json.dumps(mid))
                    page.wait_for_timeout(int(info.get("total_ms", 3000)) + 800)
                    page.evaluate("window.__imprimaturMotion.toEnd()")
                    after = page.evaluate("document.getElementById('slide').outerHTML")
                    left = page.evaluate("document.querySelectorAll('[data-motion-token]').length")
                    check("director: after the scene the DOM is byte-identical (tokens/traces gone, SVG transforms restored)", after == static_f,
                          f"tokens left: {left}; len static={len(static_f)} after={len(after)}")
                browser.close()
            s_p = run([os.path.join(HERE, "motion_strip.py"), os.path.join(deck, flow), "--out", os.path.join(tmp, "strip.png"), "--frames", "4"])
            check("motion_strip: writes a filmstrip PNG", s_p.returncode == 0 and os.path.isfile(os.path.join(tmp, "strip.png")), s_p.stdout + s_p.stderr)
            g_p = run([os.path.join(HERE, "scene_graph.py"), os.path.join(deck, flow), "--deck-dir", deck, "--json"])
            try:
                g = json.loads(g_p.stdout)
            except ValueError:
                g = {}
            dg = (g.get("diagrams") or [{}])[0]
            check("scene_graph: the process-flow slide yields a diagram with labelled nodes and arrowed edges + the brief's Emphasis",
                  len(dg.get("nodes") or []) >= 3 and any(e.get("arrow") for e in dg.get("edges") or []) and any(n.get("label") for n in dg.get("nodes") or [])
                  and (g.get("brief") or {}).get("Emphasis"), (g_p.stdout + g_p.stderr)[-500:])
        os.remove(os.path.join(deck, "motion", "director.json"))
        run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--files", os.path.join(deck, flow)])

        # --check / edit / re-run / --strip
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--check"])
        check("choreograph --check: fresh specs are current", p.returncode == 0, p.stdout)
        target = os.path.join(deck, files[2])
        html = open(target, encoding="utf-8").read()
        open(target, "w", encoding="utf-8").write(html.replace("</body>", "<!-- body edit -->\n</body>", 1))
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--check"])
        check("choreograph --check: a body edit makes that slide's spec STALE (exit 1, names the file)",
              p.returncode == 1 and files[2] in p.stdout and files[1] not in p.stdout.split("re-run")[0].split("STALE")[-1], p.stdout)
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--files", target])
        p2 = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--check"])
        manifest2 = json.load(open(os.path.join(deck, "motion", "motion.json")))
        check("choreograph --files: re-choreographs only the touched slide, manifest keeps the others, --check clean again",
              p.returncode == 0 and "replaced" in p.stdout and p2.returncode == 0 and len(manifest2["slides"]) == 3, p.stdout + p2.stdout)
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--strip"])
        restored = {f: open(os.path.join(deck, f), "rb").read() for f in files}
        # assemble_deck.py ran in between and made the deck offline (deck_offline.py): the slides
        # are their pre-choreography bytes in that form, and turn back into them exactly
        import deck_offline
        offline = {f: deck_offline.to_offline(b.decode("utf-8")).encode("utf-8") for f, b in originals.items()}
        check("choreograph --strip: untouched slides return byte-identical to their pre-choreography bytes",
              p.returncode == 0 and all(restored[f] == offline[f] for f in files[:2])
              and all(deck_offline.to_cdn(restored[f].decode("utf-8")).encode("utf-8") == originals[f] for f in files[:2])
              and restored[files[2]] == offline[files[2]].replace(b"</body>", b"<!-- body edit -->\n</body>", 1)
              and not os.path.isfile(os.path.join(deck, "motion", "motion.json")), p.stdout)
        # disabled deck: choreograph is a no-op without a browser
        state["motion"] = {"enabled": False}
        json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--stats"])
        check("choreograph: disabled deck → exit 0, 'disabled', no browser launch, no bytes written",
              p.returncode == 0 and "disabled" in p.stdout and "browser_launches" not in p.stderr
              and all(open(os.path.join(deck, f), "rb").read() == restored[f] for f in files), p.stdout + p.stderr)

    # ══ M3 · 1.6.0: one motion language, the reading beat, Link cuts, counters in sequence, ?t= ══
    if not (fx["cards"] and fx["grid"]):
        print("(M3 skipped: no fixture)")
    with tempfile.TemporaryDirectory() as tmp:
      if fx["cards"] and fx["grid"]:
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        plan = [(1, fx["cover"], "cover"), (2, fx["cards"], "cards"), (3, fx["grid"], "grid")]
        files = []
        for n, tpl, slug in plan:
            p = run([os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", tpl, "--n", str(n), "--slug", slug])
            if p.returncode != 0:
                check(f"M3 new_slide {tpl}", False, p.stderr[-300:])
            files.append(f"{n:02d}-{slug}.html")
        state = {"deck": "Motion M3", "design_system": ds.root, "motion": {"enabled": True, "transition": "crossfade"},
                 "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": tpl, "visual": "none"}
                            for (n, tpl, _), f in zip(plan, files)]}
        json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        open(os.path.join(deck, "narrative-outline.md"), "w", encoding="utf-8").write("\n".join([
            "# Narrative Outline — Motion M3", "Framework: SCQA", "",
            "## SLIDE 1: Cover", "Message: cover", "Emphasis: the title", "Link: therefore", "",
            "## SLIDE 2: Toolsets", "Message: automation end to end", "Emphasis: the efficiency gain for assessment — up to 75%", "Link: therefore", "",
            "## SLIDE 3: Grid", "Message: six principles", "Emphasis: the first principle", "Link: but — the other side", ""]))
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck])
        man = json.load(open(os.path.join(deck, "motion", "motion.json"))) if p.returncode == 0 else {"slides": []}
        by = {s_["file"]: s_ for s_ in man["slides"]}
        lang = man.get("language") or {}
        eases = {b.get("ease") for s_ in man["slides"] for b in s_["beats"] if b.get("ease")}
        check("1.6.0 language: the manifest names the personality and every beat ease is the deck's arrival or hero ease",
              bool(lang.get("name")) and eases <= {lang.get("ease"), lang.get("hero")} and all(s_.get("easing", {}).get("hero") for s_ in man["slides"]),
              json.dumps({"lang": lang, "eases": sorted(e for e in eases if e)}))
        check("1.6.0 link: the brief's Link picks the cut (therefore → push, but → whip-pan); slide 1 ignores it and keeps none",
              len(by) == 3 and by[files[1]].get("transition_in") == "push" and by[files[1]].get("link") == "therefore"
              and by[files[2]].get("transition_in") == "whip-pan" and by[files[0]].get("transition_in") == "none" and not by[files[0]].get("link"),
              json.dumps({f: (s_.get("transition_in"), s_.get("link")) for f, s_ in by.items()}))
        held = []
        for f, s_ in by.items():
            em = [b for b in s_["beats"] if b["role"] == "emphasis"]
            rest = [b for b in s_["beats"] if b["role"] != "emphasis"]
            if em and rest:
                held.append((f, em[0]["at"] >= max(b["at"] + choreograph._span(b) for b in rest) - 0.001))
            elif (s_.get("effects") or {}).get("emphasis") == "last" and len(s_["beats"]) > 1:
                # no gesture: the focal element's own arrival is last, after a hold
                last, others = s_["beats"][-1], s_["beats"][:-1]
                held.append((f, last["sel"] in ((s_.get("emphasis") or {}).get("sel"), (s_.get("emphasis") or {}).get("via")) and last["at"] >= max(b["at"] + choreograph._span(b) for b in others) - 0.001))
            elif (s_.get("effects") or {}).get("emphasis") in ("hold", "with-parent"):
                held.append((f, True))
        check("1.6.0 hold: the point comes after the last landing — an emphasis beat after a hold, or (no gesture) the focal element arriving last",
              held and all(ok for _, ok in held), json.dumps(held))
        kp = [b for b in by.get(files[1], {}).get("beats", []) if b["effect"] == "count-up"]
        check("counters: one number counts on the slide, it is a single element, and it is over within 2 s",
              len(kp) == 1 and not isinstance(kp[0]["sel"], list) and kp[0]["at"] + kp[0]["dur"] <= choreograph.COUNT_BY_S + 0.001,
              json.dumps([(b["at"], b["dur"]) for b in kp]))
        auto = [s_ for s_ in man["slides"] if not s_.get("scene")]
        check("1.6.0 1/3 rule: peak moving ≤ max(4, ⌈total/3⌉) on every auto slide (reported as moving=peak/total)",
              auto and all(s_.get("peak_moving", 99) <= max(4, -(-s_.get("moving", 0) // 3)) for s_ in auto),
              json.dumps([(s_["file"], s_.get("peak_moving"), s_.get("moving")) for s_ in man["slides"]]))
        if ds.motion().get("level") == "cinematic":
            cards = [b for s_ in man["slides"] for b in s_["beats"] if b["role"] == "card"]
            check("1.6.0 cinematic: card beats carry followThrough (content settles after its container)",
                  cards and all(b.get("followThrough") for b in cards), json.dumps([(b.get("n"), b.get("followThrough")) for b in cards]))
        # grid / distance cascade (pure Python: a 2×3 grid of boxes, then nine boxes by distance)
        grid = {"sel": [f"s{i}" for i in range(6)], "boxes": [{"x": 100 + (i % 3) * 300, "y": 200 + (i // 3) * 250, "w": 260, "h": 200} for i in range(6)]}
        order = choreograph.member_order(grid)
        nine = {"sel": [f"s{i}" for i in range(9)], "boxes": [{"x": 100 + (i % 3) * 300, "y": 200 + (i // 3) * 250, "w": 260, "h": 200} for i in range(9)]}
        far = choreograph.member_order(nine)
        check("1.6.0 cascade: a 2×3 grid staggers in reading order with a third of a step added per row; nine boxes stagger by distance from the origin",
              order == [0.0, 1.0, 2.0, 3.33, 4.33, 5.33] and far and far[0] == 0.0 and far[8] == 8.0 and far[3] < far[1] < far[4],
              json.dumps({"grid": order, "nine": far}))
        if not no_browser:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto("file://" + os.path.join(deck, files[1]) + "?t=0.5", wait_until="networkidle")
                try:
                    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                    page.wait_for_timeout(400)
                    st = page.evaluate("() => { const m = window.__imprimaturMotion; return {err: m.info && m.info.error, paused: m.tl && m.tl.paused(), t: m.tl && m.tl.time(), veil: !!document.getElementById('imprimatur-motion-veil'), seekT: m.seekT, aria: document.querySelectorAll('#slide [aria-hidden=\"true\"]').length, label: !!document.querySelector('#slide [aria-label]')}; }")
                except Exception as ex:
                    st = {"err": str(ex)}
                if st.get("err") and "gsap" in str(st["err"]).lower():
                    print(f"(?t= check skipped: {st['err']} — offline?)")
                else:
                    check("1.6.0 ?t= harness: the slide builds, holds at 0.5 s, does not autoplay, no veil",
                          st.get("paused") is True and abs((st.get("t") or 0) - 0.5) < 0.03 and st.get("veil") is False and st.get("seekT") == 0.5, json.dumps(st))
                browser.close()
            q = run([os.path.join(HERE, "qa.py"), "--deck-dir", deck, "--json", "--no-cache"])
            try:
                rc = json.loads(q.stdout).get("render_checks") or {}
            except ValueError:
                rc = {}
            mo_ = {f: (rc.get(f) or {}).get("motion") or {} for f in files}
            check("1.6.0 QA: MAE 0 on every slide with follow-through / lines-mask / aria in play, and the cost row is reported",
                  all(mo_[f].get("mae") == 0.0 for f in files) and all(isinstance(mo_[f].get("cost"), dict) for f in files)
                  and all(not (rc.get(f) or {}).get("motion_fails") for f in files),
                  json.dumps({f: {"mae": mo_[f].get("mae"), "cost": mo_[f].get("cost"), "fails": (rc.get(f) or {}).get("motion_fails")} for f in files})[:900])

    # ══ M4 · presenter steps: the plan, the runtime's settled steps, the viewer's toggle ══
    if not fx["cards"]:
        print("(M4 skipped: no fixture)")
    with tempfile.TemporaryDirectory() as tmp:
      if fx["cards"]:
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        plan = [(1, fx["cover"], "cover"), (2, fx["cards"], "cards")] + [(n, fx["cover"], f"more{n}") for n in range(3, 9)]
        files = []
        for n, tpl, slug in plan:
            p = run([os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", tpl, "--n", str(n), "--slug", slug])
            if p.returncode != 0:
                check(f"M4 new_slide {tpl}", False, p.stderr[-300:])
            files.append(f"{n:02d}-{slug}.html")
        state = {"deck": "Motion M4", "design_system": ds.root, "motion": {"enabled": True, "transition": "crossfade"},
                 "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": tpl, "visual": "none"}
                            for (n, tpl, _), f in zip(plan, files)]}
        json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck])
        # (after assembly: assemble_deck.py makes the folder offline and repoints each slide at vendor/; the motion block is choreograph's)
        originals = {f: open(os.path.join(deck, f), encoding="utf-8").read() for f in files}
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck])
        man = json.load(open(os.path.join(deck, "motion", "motion.json"))) if p.returncode == 0 else {"slides": []}
        by = {s_["file"]: s_ for s_ in man["slides"]}
        cards = by.get(files[1], {})
        n_st = len(cards.get("steps") or [])
        if n_st < 2:
            print(f"(M4 skipped: the pack's '{fx['cards']}' layout has no separable ideas for the planner — nothing is stepped)")
        else:
            sg = man.get("stepping") or {}
            inline = {f: choreograph.read_spec(open(os.path.join(deck, f), encoding="utf-8").read()) or {} for f in files}
            check(f"steps: in an 8-slide deck the cards slide is stepped ({n_st} steps, {cards.get('step_kind')}), the covers are not; the deck stays inside its budget",
                  2 <= n_st <= 4 and all(not by[f].get("steps") for f in files if f != files[1]) and sg.get("slides") == 1 and sg.get("of") == 8
                  and sg.get("presses") == 7 + n_st and sg.get("per_slide", 9) <= choreograph.PRESS_BUDGET and f"steps: 1 of 8 slides stepped" in p.stdout,
                  json.dumps(sg) + p.stdout[-300:])
            check("steps: the grouping rides in the inline spec of the stepped slide only; the head block is still insert-only (strip returns the original bytes)",
                  inline[files[1]].get("steps") == cards["steps"] and all(inline[f].get("steps") == [] for f in files if f != files[1])
                  and all(choreograph.strip_block(open(os.path.join(deck, f), encoding="utf-8").read()) == originals[f] for f in files))
            check("steps: check_gestures --deck and the plan checks pass the planner's deck",
                  run([os.path.join(HERE, "check_gestures.py"), "--deck", deck]).returncode == 0 and not choreograph.step_findings(man))
            html_i = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
            check("steps: the viewer carries the Steps toggle, off unless the deck asked for it", 'id="steps-toggle"' in html_i and '"steps": false' in html_i)
        if n_st >= 2 and not no_browser:
            from playwright.sync_api import sync_playwright
            SIG = """() => { const m = window.__imprimaturMotion, isPath = p => Array.isArray(p) && p.length && p.every(x => typeof x === 'number'), out = [];
                (m.spec.beats || []).forEach(b => { const sels = (Array.isArray(b.sel) && !isPath(b.sel)) ? b.sel : [b.sel];
                  sels.forEach(p => { const el = document.querySelector(m.toSelector(p)); if (!el) return; const cs = getComputedStyle(el);
                    out.push([cs.opacity, cs.transform, cs.clipPath, el.textContent]); }); });
                return JSON.stringify(out); }"""
            ST = "(() => { const m = window.__imprimaturMotion; return {stage: m.stage, settled: m.settled, t: m.tl ? +m.tl.time().toFixed(4) : null, paused: m.tl ? m.tl.paused() : null, stages: m.stages}; })()"
            url = "file://" + os.path.join(deck, files[1])
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto(url + "?static=1&steps=1", wait_until="networkidle"); page.wait_for_timeout(300)
                static_html = page.evaluate("document.getElementById('slide').outerHTML")
                st0 = page.evaluate("({s: window.__imprimaturMotion.static, veil: !!document.getElementById('imprimatur-motion-veil'), built: window.__imprimaturMotion.built})")
                check("steps: ?static=1 wins over ?steps=1 — the finished slide, nothing built, no veil", st0 == {"s": True, "veil": False, "built": False}, json.dumps(st0))
                page.goto(url + "?step=1", wait_until="networkidle")
                try:
                    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                    info = page.evaluate("window.__imprimaturMotion.info")
                except Exception as ex:
                    info = {"error": str(ex)}
                if info.get("error") and "gsap" in str(info["error"]).lower():
                    print(f"(M4 browser checks skipped: {info['error']} — offline?)")
                else:
                    stages = info.get("stages") or []
                    frozen = []
                    for k in range(1, n_st + 1):
                        page.goto(url + f"?step={k}", wait_until="networkidle")
                        page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                        frozen.append(page.evaluate(ST))
                    want_t = [round(stages[k + 1]["start"], 4) if k + 1 < len(stages) else None for k in range(len(stages))]
                    check("runtime: the stepped build has as many steps as the plan, a pause between two steps with nothing in flight, each step starting where the one before came to rest",
                          len(stages) == n_st and all(st_.get("inflight") == 0 for st_ in stages)
                          and all(stages[k + 1]["start"] >= stages[k]["settle"] - 1e-6 for k in range(len(stages) - 1)), json.dumps(stages))
                    check("runtime: ?step=k freezes the slide at settled step k (paused, on the pause before the next step; the last one at the end)",
                          all(f_["paused"] and f_["stage"] == k and f_["settled"] for k, f_ in enumerate(frozen))
                          and all(abs(f_["t"] - (want_t[k] if want_t[k] is not None else info["total_ms"] / 1000.0)) < 0.002 for k, f_ in enumerate(frozen)),
                          json.dumps([(f_["stage"], f_["t"]) for f_ in frozen]) + json.dumps(want_t))
                    # live: the first step plays and waits; each press plays one step; the end is the static DOM
                    page.goto(url + "?steps=1", wait_until="networkidle")
                    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.settled && window.__imprimaturMotion.stage === 0", timeout=15000)
                    a0 = page.evaluate(ST)
                    sig_play = page.evaluate(SIG)
                    page.goto(url + "?step=1", wait_until="networkidle")
                    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
                    check("runtime: with stepping on the slide plays its first step and waits on the first pause; what play shows there is what ?step=1 shows",
                          a0["paused"] and abs(a0["t"] - want_t[0]) < 0.002 and sig_play == page.evaluate(SIG), json.dumps(a0))
                    page.goto(url + "?steps=1", wait_until="networkidle")
                    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.settled && window.__imprimaturMotion.stage === 0", timeout=15000)
                    page.keyboard.press("ArrowRight"); page.wait_for_timeout(260)
                    mid = page.evaluate("(() => { const m = window.__imprimaturMotion; m.tl.pause(); return m.tl.time(); })()")
                    s_play = page.evaluate(SIG)
                    s_seek = page.evaluate("(t) => { const m = window.__imprimaturMotion; m.tl.time(0, true); m.tl.time(t, true); return 1; }", mid) and page.evaluate(SIG)
                    check("runtime: a step half played and the same moment reached by a seek are the same picture (every frame a function of the timeline's time)",
                          want_t[0] < mid < stages[1]["settle"] and s_play == s_seek, f"t={mid}")
                    # (`void`: the value of `tl.play()` is the timeline, a thenable that resolves only on completion —
                    #  an evaluate handed it would wait for a timeline that stops at its next pause, forever)
                    page.evaluate("void window.__imprimaturMotion.tl.play()")
                    seen = []
                    for k in range(1, n_st):
                        if k > 1:
                            page.keyboard.press("ArrowRight")
                        page.wait_for_function(f"window.__imprimaturMotion.settled && window.__imprimaturMotion.stage === {k}", timeout=15000)
                        seen.append(page.evaluate(ST)["t"])
                    page.wait_for_timeout(200)
                    end_html = page.evaluate("document.getElementById('slide').outerHTML")
                    check("runtime: one press plays one step and the slide comes to rest after each; after the last step the DOM is byte-identical to the static slide",
                          len(seen) == n_st - 1 and all(abs(seen[k - 1] - (want_t[k] if want_t[k] is not None else info["total_ms"] / 1000.0)) < 0.01 for k in range(1, n_st))
                          and end_html == static_html, json.dumps(seen))
                    page.keyboard.press("ArrowLeft"); page.wait_for_timeout(250)
                    b1 = page.evaluate(ST)
                    page.keyboard.press("ArrowRight"); page.wait_for_timeout(80); page.keyboard.press("ArrowRight"); page.wait_for_timeout(250)
                    b2 = page.evaluate(ST)
                    check("runtime: back from the finished slide returns to the previous settled step at once (the slide is rebuilt); a press and a second one while it builds end on the finished slide, not past it",
                          b1["stage"] == n_st - 2 and b1["settled"] and b1["paused"] and abs(b1["t"] - want_t[n_st - 2]) < 0.002
                          and b2["stage"] == n_st - 1 and b2["settled"] and page.evaluate("document.getElementById('slide').outerHTML") == static_html, json.dumps([b1, b2]))
                    # ── the viewer ──
                    VS = "window.__imprimaturViewer.state()"
                    def rest(pg, slide, stage=None):
                        pg.wait_for_function("(a) => { const s = window.__imprimaturViewer.state(); return !s.busy && s.current === a[0] && (a[1] === null || (s.settled && s.stage === a[1])); }",
                                             arg=[slide, stage], timeout=15000)
                        return pg.evaluate(VS)
                    def srcs(pg):
                        return pg.evaluate("[...document.querySelectorAll('.stage iframe')].map(f => f.getAttribute('src') || '')")
                    page.goto("file://" + os.path.join(deck, "index.html"), wait_until="networkidle")
                    off0 = page.evaluate(VS); src0 = srcs(page)
                    page.keyboard.press("ArrowRight"); rest(page, 1); page.wait_for_timeout(300)
                    page.keyboard.press("ArrowRight"); off2 = rest(page, 2)
                    check("viewer: stepping is off by default — no slide is asked for steps, one press per slide (the stepped slide included)",
                          off0["stepping"] is False and off2["current"] == 2 and not any("steps=1" in u for u in src0 + srcs(page))
                          and page.inner_text("#counter").strip() == "3 / 8", json.dumps([off0, off2, src0]))
                    page.goto("file://" + os.path.join(deck, "index.html") + "?steps=1", wait_until="networkidle")
                    on0 = rest(page, 0)
                    page.keyboard.press("ArrowRight")
                    walk = [rest(page, 1, 0)]
                    counter1 = page.inner_text("#counter").strip()
                    for k in range(1, n_st):
                        page.keyboard.press("ArrowRight")
                        walk.append(rest(page, 1, k))
                    fr = next(f_ for f_ in page.frames if f_.url.split("?")[0].endswith("/" + files[1]))
                    done_html = fr.evaluate("document.getElementById('slide').outerHTML")
                    page.keyboard.press("ArrowRight")
                    nxt = rest(page, 2)
                    check(f"viewer: with stepping on, forward plays the stepped slide one step per press ({n_st} steps, counter “{counter1}”), shows it finished, then leaves for the next slide",
                          on0["stepping"] is True and [w["stage"] for w in walk] == list(range(n_st)) and all(w["stages"] == n_st for w in walk)
                          and counter1 == f"2 / 8 · 1/{n_st}" and done_html == static_html and nxt["current"] == 2 and all("steps=1" in u for u in srcs(page) if u),
                          json.dumps(walk)[:400])
                    page.keyboard.press("ArrowLeft")
                    back = [rest(page, 1, n_st - 1)]
                    fr = next(f_ for f_ in page.frames if f_.url.split("?")[0].endswith("/" + files[1]))
                    back_html = fr.evaluate("document.getElementById('slide').outerHTML")
                    times = []
                    for k in range(n_st - 2, -1, -1):
                        page.keyboard.press("ArrowLeft")
                        back.append(rest(page, 1, k))
                        times.append(fr.evaluate("+window.__imprimaturMotion.tl.time().toFixed(4)"))
                    page.keyboard.press("ArrowLeft")
                    first = rest(page, 0)
                    check("viewer: back shows the stepped slide finished, then returns step by step to its first step (each on its pause), then to the slide before",
                          [b_["stage"] for b_ in back] == list(range(n_st - 1, -1, -1)) and back_html == static_html
                          and all(abs(t_ - want_t[k]) < 0.002 for t_, k in zip(times, range(n_st - 2, -1, -1))) and first["current"] == 0,
                          json.dumps({"stages": [b_["stage"] for b_ in back], "html_is_static": back_html == static_html, "times": times,
                                      "want": [want_t[k] for k in range(n_st - 2, -1, -1)], "then_on": first["current"],
                                      "html_diff": (lambda a_, b_: None if a_ == b_ else (lambda i_: [a_[max(0, i_ - 80):i_ + 160], b_[max(0, i_ - 80):i_ + 160]])(
                                          next((i_ for i_ in range(min(len(a_), len(b_))) if a_[i_] != b_[i_]), min(len(a_), len(b_)))))(back_html, static_html)}))
                    page.keyboard.press("ArrowRight"); rest(page, 1, 0)
                    page.keyboard.press("ArrowRight"); page.wait_for_timeout(80); page.keyboard.press("ArrowRight"); page.wait_for_timeout(300)
                    dbl = page.evaluate(VS)
                    check("viewer: a second press while a step is building brings that step to rest — it never skips a step or leaves the slide",
                          dbl["current"] == 1 and dbl["stage"] == 1 and dbl["settled"], json.dumps(dbl))
                    page.keyboard.press("t"); page.wait_for_timeout(900)
                    tog = page.evaluate(VS)
                    check("viewer: T turns stepping off — the slides are loaded again without ?steps=1, the Steps button says so",
                          tog["stepping"] is False and tog["current"] == 1 and not any("steps=1" in u for u in srcs(page)) and page.inner_text("#steps-toggle").strip() == "Steps: off",
                          json.dumps([tog, srcs(page)]))
                browser.close()

    # ══ M2 · every template gets a sane plan (the dry run above, one browser) ══════
    if not no_browser:
        p = sweep_p
        if not plans:
            check("templates sweep: JSON parses", False, (p.stdout + p.stderr)[-500:])
        empty = [s_["file"] for s_ in plans if not s_["beats"]]
        over = [(s_["file"], s_["total_ms"], s_["budget_ms"]) for s_ in plans if s_["total_ms"] > s_["budget_ms"]]
        inline_len = lambda s_: len(json.dumps(choreograph.compact_spec(s_), separators=(",", ":")))
        big = [(s_["file"], inline_len(s_)) for s_ in plans if inline_len(s_) > 4096]
        many = [(s_["file"], len(s_["beats"])) for s_ in plans if len(s_["beats"]) > 14]
        check(f"templates sweep: {len(plans)}/{len(tpls)} templates planned in one browser launch",
              len(plans) == len(tpls) and "browser_launches=1" in p.stderr, p.stderr[-200:])
        check("templates sweep: every template gets ≥ 1 beat", not empty, ", ".join(empty))
        check("templates sweep: every plan within its budget", not over, str(over))
        check("templates sweep: every inline spec ≤ 4 KB and ≤ 14 beats", not big and not many, str(big + many))
        byfile = {s_["file"]: s_ for s_ in plans}
        pipe = byfile.get(f"{fx['pipeline']}.html", {}); tbl = byfile.get(f"{fx['table']}.html", {})
        if fx["pipeline"]:
            check(f"templates sweep: some template is read as a bespoke SVG diagram → svg-card groups + connectors ({fx['pipeline']})",
                  any(b["role"] == "svg-card" and b.get("n", 1) >= 2 for b in pipe.get("beats", []))
                  and any(b["role"] == "connector" for b in pipe.get("beats", [])),
                  str([(b["role"], b.get("n", 1)) for b in pipe.get("beats", [])]))
        else:
            print("(skipped: no template of this pack draws an SVG diagram of boxes and connectors)")
        if fx["table"]:
            check(f"templates sweep: some template is read as a table → staggered row group ({fx['table']})",
                  any(b["role"] == "row" and b.get("n", 1) >= 2 for b in tbl.get("beats", [])),
                  str([(b["role"], b.get("n", 1)) for b in tbl.get("beats", [])]))
        else:
            print("(skipped: no template of this pack is a table)")
        title_fx = {b["effect"] for s_ in plans for b in s_["beats"] if b["role"] == "title"}
        emph_fx = {b["effect"] for s_ in plans for b in s_["beats"] if b["role"] == "emphasis"}
        # a personality that never scales text makes its point by order ("last") or stillness ("hold") — no gesture to vary
        emph_fx |= {v for s_ in plans for k, v in (s_.get("effects") or {}).items() if k == "emphasis" and v in ("last", "hold", "with-parent")}
        n_title = sum(1 for s_ in plans for b in s_["beats"] if b["role"] == "title")
        n_emph = sum(1 for s_ in plans if any(b["role"] == "emphasis" for b in s_["beats"]) or (s_.get("effects") or {}).get("emphasis"))
        # A personality that never scales text (corporate, premium) makes its point by order ("last")
        # or stillness ("hold") on every slide — that is the language, not a lack of variety.
        emph_ok = len(emph_fx) >= 2 or (bool(emph_fx) and emph_fx <= {"last", "hold", "with-parent"})
        if n_title >= 3 and n_emph >= 2:
            check("templates sweep: effect rotation gives variety (≥ 3 title effects; ≥ 2 emphasis gestures, or order/stillness only)",
                  len(title_fx) >= 3 and emph_ok, f"title={sorted(title_fx)} emphasis={sorted(emph_fx)}")
        else:
            # rotation needs something to rotate over: a pack whose roleSelectors find a title on two
            # templates has no variety to measure (the finding then is the selectors, reported here)
            print(f"(skipped: variety needs ≥ 3 titled and ≥ 2 emphasised templates; this pack's roleSelectors found title on {n_title}, emphasis on {n_emph} — widen motion.roleSelectors.title)")

    # ══ readiness · a slide that is not itself yet is never planned from ══
    if not no_browser:
        readiness_checks(check, ds)
        carry_ready_checks(check, ds)
        never_checks(check, ds)

    # ══ M5 · an element that travels across the cut (a seeded deck, whatever pack is active) ══
    carry_deck_checks(check, ds, no_browser)

    # ══ charts · the classifier reads a marked chart's parts (one seeded slide, whatever pack is active) ══
    if not no_browser:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = os.path.join(tmp, "01-chart.html")
            open(fixture, "w", encoding="utf-8").write(CHART_FIXTURE)
            cplans, cp = dry_run(ds, [fixture])
            beats = cplans[0]["beats"] if cplans else []
            roles = [(b["role"], b.get("n", 1), b["effect"]) for b in beats if b["role"].startswith("chart-")]
            check("charts (classifier): a marked SVG chart is planned by its parts even under role=\"img\" — unmarked ink is the frame, rects grow, the dashed line traces, the ring sweeps",
                  ("chart-frame", 3, "fade") in roles and ("chart-mark", 2, "grow-bar") in roles and ("chart-mark", 1, "trace") in roles
                  and ("chart-mark", 1, "sweep") in roles and any(r == "chart-label" for r, _, _ in roles) and any(r == "chart-note" and fx == "trace" for r, _, fx in roles),
                  (roles, (cp.stdout + cp.stderr)[-300:]))
            sels = [s_ for b in beats for s_ in (b["sel"] if isinstance(b["sel"], list) else [b["sel"]])]
            still = "#slide > :nth-child(3)"
            check("charts (classifier): a chart held still by hand (data-motion=\"none\" around it) gets no beat, and no chart part is planned twice",
                  beats and not any(s_ == still or s_.startswith(still + " ") for s_ in sels) and len(sels) == len(set(sels)), sels)
            focal = [b for b in beats if b["role"] == "chart-mark" and b["effect"] == "grow-bar"]
            fs = {s_: b["at"] + i * b.get("stagger", 0) for b in focal for i, s_ in enumerate(b["sel"] if isinstance(b["sel"], list) else [b["sel"]])}
            check("charts (classifier): data-chart-focus on a <g> makes the bar inside it the point — it lands last although it is written first",
                  len(fs) == 3 and max(fs, key=fs.get).endswith("> :nth-child(4) > :nth-child(1)"), fs)       # the <g> is the svg's fourth child

    if not no_browser:
        nested_checks(check, ds)

    # the engine items the Brinewright re-direct refused (2026-12-18): directional cuts, a carry that
    # holds its place, spotlight holds, a turn past rest, steps in a directed scene, … (test_motion_story.py)
    import test_motion_story
    test_motion_story.run(check, no_browser)

    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
