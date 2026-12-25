#!/usr/bin/env python3
"""
deck-motion §7b — read each finished slide's STRUCTURE and derive how it constructs itself.

One Chromium launch per deck (the render_checks.run shape). For every slide: load it static,
classify regions with the pack's `motion.roleSelectors` (eyebrow, title, subtitle, kpi, bar,
arc, connector, chartBlock, image; `never` = logo / footer / decor), detect structural groups
(≥ 2 siblings with the same tag+class signature under a flex/grid parent → cards, columns,
list items), measure boxes, order hierarchy-first (eyebrow → title → subtitle → containers →
details → connectors → kpi → emphasis; within a tier top-to-bottom then left-to-right), time
the beats inside the pack's entrance budget, pick the EMPHASIS (the brief's `Emphasis:` line
matched against region text; else the largest kpi / gradient-text) as the last beat, and emit
a per-slide spec.

The spec + the runtime (`motion/motion.js`) are INJECTED into the slide head before `</head>`
— the one place validate.py tolerates additions (insert-only head diff; precedent:
deck-review's apply_edits.py). Selectors are `#slide > :nth-child(n)` paths only, so no
palette/class regex can ever match them and Edit-mode class changes never break them. The
block is idempotent (re-running replaces it) and `--strip` removes it byte-for-byte.

The runtime is a NO-OP under Playwright (navigator.webdriver), so PDF, PPTX and every QA
screenshot see the untouched slide; `check_motion.py` (in qa.py) proves the end state equals
the static state pixel-for-pixel and fails on a stale spec (`body_hash`).

Decided ONCE at §1 intake: deck-state.json `motion.enabled` false (or absent) → this script
exits 0 immediately, no browser, no bytes written. A pack without a `motion` block → same.

AN ELEMENT THAT TRAVELS ACROSS THE CUT: the same `data-carry="<id>"` on an element of two
neighbouring slides. Both rests are measured here and the pair is planned as the `carry` cut
(carry_moves / plan_carries / apply_carry); a pair that breaks a rule is refused by name and
reported, its cut stays the deck's own. Each side of a pair stores the other slide's body
hash, so `--check` also names a stale pair, and a `--files` run on one side plans the other
again. A deck without a mark is planned byte for byte as before.

Usage:
    choreograph.py --deck-dir D                      # every slide in deck-state.json; inject
    choreograph.py --deck-dir D --files 03-x.html …  # only these (after an edit)
    choreograph.py --deck-dir D --check              # exit 1 if any spec's body_hash is stale, or a carried pair's neighbour changed
    choreograph.py --deck-dir D --summary            # one line per slide from motion/motion.json
    choreograph.py --deck-dir D --strip              # remove every injected block
    choreograph.py --dry-run --json --files T/*.html # plan only (templates, tests); writes nothing
"""
import argparse
import copy
import glob
import hashlib
import json
import math
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from charts_still import still_charts  # noqa: E402
from ds_config import load  # noqa: E402
from deck_offline import gsap_url as local_gsap_url  # noqa: E402
import motion_labels  # noqa: E402
import scene_files  # noqa: E402
try:
    from narrative_brief import CUT_FIELDS, outgoing, split_outline  # noqa: E402
except Exception:  # pragma: no cover — the brief is optional input
    split_outline = None

ENGINE_VERSION = "choreograph.py 1.6.0"
SPEC_ID = "imprimatur-motion-spec"
RUNTIME_ID = "imprimatur-motion"
BLOCK_RE = re.compile(
    r"[ \t]*<script id=\"" + SPEC_ID + r"\"[^>]*>.*?</script>\s*"
    r"<script id=\"" + RUNTIME_ID + r"\"[^>]*>\s*</script>\n?",
    re.DOTALL | re.IGNORECASE)
BODY_RE = re.compile(r"<body\b.*?</body\s*>", re.DOTALL | re.IGNORECASE)
RUNTIME_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "motion", "motion.js")
SLIDE_RE = re.compile(r"^\d{2}-[\w.-]*\.html$")

MAX_BEATS = 12           # more than this and an entrance reads as noise; dense slides merge beats
MERGEABLE = {"eyebrow", "subtitle", "text", "list-item", "row", "svg-text", "svg-card", "kpi", "bar", "arc", "connector", "image", "card", "chartBlock"}
SEL_PATH_RE = re.compile(r":nth-child\((\d+)\)")


# The co-brand lockup (cobrand.py) stands still in every pack. A pack's own `never` list names its footer, not
# the cover's lockup: there the client's mark faded in beside the pack's, which was already standing.
NEVER_MARKS = ["[data-cobrand]"]


def _union_box(bxs):
    bxs = [b for b in bxs if b]
    if not bxs:
        return {}
    x0 = min(b.get("x", 0) for b in bxs); y0 = min(b.get("y", 0) for b in bxs)
    x1 = max(b.get("x", 0) + b.get("w", 0) for b in bxs); y1 = max(b.get("y", 0) + b.get("h", 0) for b in bxs)
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


def _sels(r):
    return list(r["sel"]) if isinstance(r["sel"], list) else [r["sel"]]


def _merge(a, b):
    sels = _sels(a) + _sels(b)
    out = {"role": a["role"], "sel": sels, "n": len(sels), "box": _union_box([a.get("box"), b.get("box")]),
           "text": " | ".join(x for x in (a.get("text"), b.get("text")) if x)[:160]}
    ba, bb = _boxes_of(a), _boxes_of(b)
    if ba and bb:
        out["boxes"] = ba + bb       # member boxes survive a merge, so a grid still cascades by row
    if a.get("fig") and a.get("fig") == b.get("fig"):
        out["fig"] = a["fig"]        # … and so does the figure both halves were read from
    return out


def merge_beats(regions, max_beats=MAX_BEATS):
    """Collapse an over-long plan: first adjacent same-role runs (three kpi beats → one
    staggered group), then same-role beats anywhere (text, list items, data), until the plan
    has ≤ max_beats. Order is preserved: a merged group sits where its first member was."""
    regions = list(regions)
    changed = True
    while len(regions) > max_beats and changed:
        changed = False
        for i in range(len(regions) - 1):
            a, b = regions[i], regions[i + 1]
            if a["role"] == b["role"] and a["role"] in MERGEABLE:
                regions[i:i + 2] = [_merge(a, b)]
                changed = True
                break
    for role in ("eyebrow", "text", "svg-text", "list-item", "row", "kpi", "image", "connector", "bar", "arc", "card", "svg-card", "subtitle"):
        if len(regions) <= max_beats:
            break
        idx = [i for i, r in enumerate(regions) if r["role"] == role]
        if len(idx) >= 2:
            merged = regions[idx[0]]
            for j in idx[1:]:
                merged = _merge(merged, regions[j])
            regions = [r for i, r in enumerate(regions) if i not in idx[1:]]
            regions[idx[0]] = merged
    return regions


def sel_to_path(sel):
    """'#slide > :nth-child(1) > :nth-child(3)' → [1, 3]; anything else stays a string."""
    if isinstance(sel, str) and sel.startswith("#slide") and ">" in sel:
        nums = SEL_PATH_RE.findall(sel)
        rest = SEL_PATH_RE.sub("", sel).replace("#slide", "").replace(">", "").strip()
        if nums and not rest:
            return [int(n) for n in nums]
    return sel


def compact_spec(spec):
    """The inline form: compact paths, no debug text. motion.json keeps the readable form."""
    out = {k: v for k, v in spec.items() if k not in ("engine", "effects", "step_kind", "carry_refused", "charts_read", "chart_over_ms") and not k.startswith("_")}
    beats = []
    for b in spec["beats"]:
        nb = {k: v for k, v in b.items() if k != "text"}
        nb["sel"] = [sel_to_path(s) for s in b["sel"]] if isinstance(b["sel"], list) else sel_to_path(b["sel"])
        if isinstance(b.get("waypoints"), list):
            nb["waypoints"] = [sel_to_path(s) for s in b["waypoints"]]
        for key in ("token", "start", "src"):
            if isinstance(b.get(key), str):
                nb[key] = sel_to_path(b[key])
        if b.get("effect") == "travel" and b.get("token"):
            for key in ("along", "passable"):
                if isinstance(b.get(key), str):
                    nb[key] = sel_to_path(b[key])
                elif isinstance(b.get(key), list):
                    nb[key] = [sel_to_path(x) for x in b[key]]
        if isinstance(b.get("onVisit"), list):
            nb["onVisit"] = [[sel_to_path(s) for s in x] if isinstance(x, list) else sel_to_path(x) for x in b["onVisit"]]
        beats.append(nb)
    out["beats"] = beats
    if spec.get("emphasis"):
        out["emphasis"] = dict(spec["emphasis"], sel=sel_to_path(spec["emphasis"]["sel"]))
        if spec["emphasis"].get("via"):
            out["emphasis"]["via"] = sel_to_path(spec["emphasis"]["via"])
    out["idle"] = [dict(b, sel=[sel_to_path(s) for s in b["sel"]] if isinstance(b["sel"], list) else sel_to_path(b["sel"]),
                        **({"to": sel_to_path(b["to"])} if isinstance(b.get("to"), str) else {}))
                   for b in spec.get("idle") or []]
    if spec.get("riders"):
        out["riders"] = [[sel_to_path(s), a] for s, a in spec["riders"]]
    if spec.get("charts"):
        out["charts"] = [dict(c, sel=sel_to_path(c["sel"]), host=sel_to_path(c["host"])) for c in spec["charts"]]
    return out


# Hierarchy tiers: lower plays earlier. Emphasis is appended last whatever its role.
TIER = {"eyebrow": 0, "title": 1, "subtitle": 2, "card": 3, "svg-card": 3, "image": 4, "text": 4, "list-item": 4,
        "row": 4, "svg-text": 4, "chartBlock": 4, "connector": 5, "bar": 6, "arc": 6, "kpi": 6}
ROLE_DUR = {"eyebrow": "fast", "title": "base", "subtitle": "fast", "card": "base", "svg-card": "base",
            "list-item": "fast", "row": "fast", "text": "fast", "svg-text": "fast", "image": "base",
            "chartBlock": "base", "connector": "base", "bar": "base", "arc": "slow", "kpi": "slow", "emphasis": "base"}
# Effects that need an HTML element (they split or clip text); on anything else they fall back.
HTML_ONLY_EFFECTS = {"words", "words-mask", "lines-mask", "whip", "slam", "snap", "rise-rotate", "outline-fill"}
# The vocabulary as data: scripts/motion/gestures.json (roles, personalities, parameters, end-state
# guarantee, cost, per-deck budget, exclusions). check_gestures.py fails the release when this file,
# the runtime or the catalogue knows a gesture the others do not.
# Cinematic speed weights (seconds): the hero carries gravity, structure is the professional
# standard, details are quick. Slowest ≈ 3× fastest within a scene, as the craft rules ask.
CINEMATIC_DUR = {"eyebrow": 0.25, "title": 0.6, "subtitle": 0.35, "card": 0.5, "svg-card": 0.45, "image": 0.5,
                 "list-item": 0.28, "row": 0.28, "text": 0.3, "svg-text": 0.26, "chartBlock": 0.5,
                 "connector": 0.55, "arc": 0.8, "bar": 0.7, "kpi": 1.4, "emphasis": 0.6}
# ── one axis per slide (2026-12) ─────────────────────────────────────────────
# Everything that TRAVELS on a slide travels along one axis, in one direction. Until 2026-12 a
# rotating table sent the cards one way and the text another on the same slide, and half the
# gestures ignored the table altogether (a wipe always swept right, a whip always rose): a single
# slide mixed a rise, a slide from the left and a wipe to the right. The axis now comes from the
# slide itself, in this order:
#   1. the cut that brings the slide in, when the cut itself moves along an axis (CUT_AXIS, below);
#   2. the slide's hero gesture, which keeps its own rules (a snap comes from the side);
#   3. the LAYOUT: the slide's main repeated structure — columns standing side by side arrive along
#      the horizontal, stacked rows and lists along the vertical; a grid or a single block is free
#      (vertical first).
# The direction along the axis is the calm one — a rise, or an entrance from the left, which is the
# reading direction — until three slides in a row have used it: the fourth turns (AXIS_STREAK), to
# the opposite direction, or to the other axis where the layout is free. A --files re-run starts
# from what the neighbouring slides already use (motion.json), as the hero budget does.
# `dir` keeps the runtime's names: up = rises from below · down = descends from above · left =
# enters from the left · right = enters from the right.
AXIS_DIRS = {"y": ("up", "down"), "x": ("left", "right")}
AXIS_OF = {"up": "y", "down": "y", "left": "x", "right": "x"}
AXIS_STREAK = 3          # at most this many consecutive slides on the same axis and direction
# How each gesture travels: "dir" = along the beat's `dir`, whichever of the four it is; "y" = up
# or down (the kinetic titles); a pair = the one direction the gesture has; absent = it does not
# travel (a fade, a defocus, a draw, a bar growing from its baseline, the marks of a chart).
TRAVEL = {"fade-up": "dir", "rise": "dir", "spring": "dir", "whip": "dir", "count-up": "dir",
          "words": "y", "words-mask": "y", "lines-mask": "y",
          "fade-left": ("x", "left"), "wipe-right": ("x", "left"), "outline-fill": ("x", "left"),
          "wipe-up": ("y", "up"), "wipe-down": ("y", "down"),
          "snap": "x", "rise-rotate": ("y", "up")}
# A wipe's edge travels too: the wipe a slide plays is the one on its axis (none enters from the right).
WIPES = {("x", "left"): "wipe-right", ("y", "up"): "wipe-up", ("y", "down"): "wipe-down"}
STAGGER_FROM = ["start", "center", "edges", "start", "center"]     # a rising row of cards: reading order, centre-out, edges-in, per slide
STAGGER_ORIGINS = ("start", "center", "edges", "end")     # motion.js orderIndex: where a stagger begins (a beat's `from`)
AXIS_EXEMPT_ROLES = ("scene", "visit", "emphasis", "chart-frame", "chart-mark", "chart-label", "chart-note")
# Motion personality (1.6.0): ONE arrival ease, ONE hero ease (title-card gestures, kinetic text)
# and ONE move ease (on-screen travel) per deck — never per slide. A deck that rotated six curves
# read as noise; consistency reads as confidence (iart motion-art-direction, LottieFiles brand
# motion identity). Variety lives in the gesture: effect, direction, stagger origin. baseMs
# scales the cinematic weights, holdMs is the reading beat of stillness before the point,
# staggerMs the group rhythm. No personality ever overshoots: arrivals stay out-eased.
PERSONALITIES = {
    "corporate": {"ease": "power3.out", "hero": "power4.out", "move": "power2.inOut", "baseMs": 400, "holdMs": 300, "staggerMs": 60,
                  "scaleIn": 0.94, "heroScale": 1.0, "textScale": False, "heroBudget": 1},
    "premium":   {"ease": "power2.out", "hero": "expo.out",   "move": "sine.inOut",   "baseMs": 500, "holdMs": 450, "staggerMs": 80,
                  "scaleIn": 0.97, "heroScale": 1.0, "textScale": False, "heroBudget": 1},
    "playful":   {"ease": "power4.out", "hero": "circ.out",   "move": "power2.inOut", "baseMs": 300, "holdMs": 250, "staggerMs": 50,
                  "scaleIn": 0.8, "heroScale": 1.3, "textScale": True, "heroBudget": 2},
    "energetic": {"ease": "expo.out",   "hero": "power4.out", "move": "power3.inOut", "baseMs": 250, "holdMs": 200, "staggerMs": 40,
                  "scaleIn": 0.6, "heroScale": 1.4, "textScale": True, "heroBudget": 3},
}
# The big gestures: a title that slams, snaps in on a streak, tilts or draws its own outline. One
# reads as a statement; five in an 18-slide deck read as a template (measured 2026-12: the
# catalogue's per-gesture budgets added up to five and nothing enforced any of them while
# choreographing). heroBudget is the whole deck's allowance, all of them together, and two
# never sit on adjacent slides. Enforced here at plan time; check_gestures.py --deck and
# check_motion.py fail a plan that exceeds it.
HERO_GESTURES = {"slam", "snap", "rise-rotate", "outline-fill"}
# Hero gestures that transform text itself (a scale, a rotation). Where the personality does not
# let text scale (corporate, premium) text may translate and fade and nothing else: these are
# never planned there (the runtime plays a plain rise if a hand-written spec asks for one).
TEXT_TRANSFORM_GESTURES = {"slam", "rise-rotate"}
# Cuts that scale a whole stage, text included: the same re-rasterised text the scale budget bans
# inside a slide. corporate / premium take a crossfade instead (the viewer also drops the 2 %
# scale-in of light-leak and the 6 % scale-out of push-depth when the deck may not scale text).
STAGE_SCALE_TRANSITIONS = {"zoom-blur", "zoom-through"}
# A calm personality (premium) also takes no cut that blurs or dims the text on the way: a
# whip-pan sweeps both stages through a 12 px blur, a push-depth darkens the slide being left to
# 70 % under the one arriving. Both reached a premium deck through the brief's Link (`but`,
# `new-act`) or a template override; on the minimalist example deck (2026-12-14) the owner
# replaced each by hand — the push-depths by a push, the whip-pan by a crossfade — so that is
# what premium now plans and plays. corporate keeps both: its decks played them through every
# release since 1.6 with no such request. The deck may still name any cut for one slide in
# deck-state.json; it is calmed the same way.
CALM_CUTS = {"premium": {"whip-pan": "crossfade", "push-depth": "push"}}
QUICK_TITLE_S = 0.35     # a hero slide's title on a calm gesture: on screen by 0.5 s (0.15 s offset + this)
# The hook on every slide (2026-12). Measured on the house templates: the title was readable later
# than 0.5 s on 46 of 69 ordinary slides (median 0.65 s, latest 1.35 s), for two reasons — it
# waited its turn behind one to three eyebrows (it set off at 0.28 s at the median, at 0.45–0.64 s
# under three column labels), and a word cascade then took 0.5–0.6 s to bring its last word in.
# Now the title sets off with the slide's first beat, and a kinetic title has landed its last word
# or line by TITLE_BY_S: the unit is as long as the window allows and the cascade (first unit to
# last) is bounded (`spread`). Nothing else on the slide is moved: the body keeps the times the
# waterfall gave it, so the title leads and the rest is not hurried.
TITLE_BY_S = 0.5
KINETIC_TITLES = ("words", "words-mask", "lines-mask")
SNAP_S = 0.45            # a snap title: from 160 px away it is within a pixel of its place 0.31 s in
COUNT_BY_S = 2.0         # a count is over within this long of the slide starting: the number a speaker points at is the number
COUNT_S = 0.9            # how long a count's digits run (motion.js COUNT_S[1]) …
COUNT_POINT_S = 1.2      # … and when the counted number is the slide's point: up to this long (motion.js COUNT_POINT_S)
# Scale budget (Roman, 2026-10-10: "we use zoom in / zoom out too much, and at the end of the
# motion the element looks like it flickers"): a scaled text element is re-rasterised every
# frame and snaps to crisp pixels when the scale ends — that snap is the flicker. corporate and
# premium never scale text (settle → a lift, counters do not grow, rise has no scale); shapes
# and cards settle from scaleIn instead of popping from nothing; the hero slam from heroScale.
# Entrance–exit continuity: the cut that brought a slide in decides where its elements come from
# (a push to the left is followed by content entering from the right, along the push). A cut that
# does not move sideways — a crossfade, a push in depth, a zoom — has no axis of its own and
# leaves the slide's layout in charge (until 2026-12 the depth cuts sent everything upward).
TRANSITION_SCHEMES = {
    "push":         ("x", "right"),
    "whip-pan":     ("x", "right"),
}
# Directional cuts (2026-12, A11): a cut that moves the stages may name the way the deck travels,
# `push:down`, `push-depth:up`, `whip-pan:left`. down = we sink: the slide being left rises out and
# the new one comes up from below (its content then rises too: dir up); up is the reverse; right
# is what a bare push does (the new slide comes in from the right) and left its mirror. A bare
# value plays exactly as before. Going back the viewer mirrors the direction. A suffix on a cut
# that does not move the stages (a crossfade, a zoom, the leak) means nothing and is dropped.
DIRECTED_CUTS = ("push", "push-depth", "whip-pan")
CUT_DIRS = ("left", "right", "up", "down")
CUT_CONTENT_DIR = {"right": "right", "left": "left", "down": "up", "up": "down"}   # where the incoming content enters from


def split_cut(t):
    """`push:down` → ("push", "down"); a bare or unknown value → (value, None)."""
    if not isinstance(t, str):
        return t, None
    base, _, d = t.partition(":")
    return (base, d) if d in CUT_DIRS and base in DIRECTED_CUTS else (base if d else t, None)


def cut_scheme(t):
    """(axis, dir) the cut `t` gives the slide it brings in, or None (a cut with no axis)."""
    base, d = split_cut(t)
    if d:
        cd = CUT_CONTENT_DIR[d]
        return (AXIS_OF[cd], cd)
    return TRANSITION_SCHEMES.get(base or "")
# The narrative's logical connective between a slide and the one before (the brief's `Link:`
# line) → the cut that marks it. A cut that does not mark a logical step is decoration.
LINK_TRANSITIONS = {"and-also": "crossfade", "therefore": "push", "but": "whip-pan", "proof": "zoom-blur", "new-act": "push-depth"}


def language_of(m):
    """The deck's motion language from the pack: the personality preset, with any explicit
    `motion.language` keys (ease, hero, move, baseMs, holdMs, staggerMs) on top."""
    name = str(m.get("personality") or "corporate").lower()
    lang = dict(PERSONALITIES.get(name) or PERSONALITIES["corporate"])
    over = m.get("language") if isinstance(m.get("language"), dict) else {}
    lang.update({k: v for k, v in over.items() if k in lang})
    e = m.get("easing") if isinstance(m.get("easing"), dict) else {}
    for src, dst in (("in", "ease"), ("hero", "hero"), ("move", "move")):
        if isinstance(e.get(src), str) and e[src]:
            lang[dst] = e[src]
    lang["name"] = name if name in PERSONALITIES else "corporate"
    return lang


def calm_transition(transition, lang):
    """The cut a deck may actually play: a whole-stage zoom becomes a crossfade where the
    personality does not let text scale, and a calm personality (CALM_CUTS) swaps the cuts that
    blur or dim text for the plain ones."""
    base, d = split_cut(transition)
    if base in STAGE_SCALE_TRANSITIONS and not lang.get("textScale"):
        return "crossfade"
    calm = CALM_CUTS.get(lang.get("name"), {}).get(base, base)
    return f"{calm}:{d}" if d and calm in DIRECTED_CUTS else calm


def hero_slides(slides):
    """[(file, effect)] for the slides of a manifest (or a list of specs) that play a hero gesture."""
    out = []
    for s in slides or []:
        fx = [b.get("effect") for b in s.get("beats") or [] if b.get("effect") in HERO_GESTURES]
        if fx:
            out.append((s.get("file"), fx[0]))
    return out


def hero_findings(manifest):
    """{file: reason} for every slide whose hero gesture breaks the deck's budget: more than the
    personality's heroBudget in the deck (the later ones are named), or one right after another."""
    lang = manifest.get("language") if isinstance(manifest.get("language"), dict) else {}
    name = lang.get("name") if lang.get("name") in PERSONALITIES else "corporate"
    budget = int(lang.get("heroBudget", PERSONALITIES[name]["heroBudget"]))
    slides = manifest.get("slides") or []
    order = [s.get("file") for s in slides]
    heroes = hero_slides(slides)
    out = {}
    for k, (f, e) in enumerate(heroes):
        if k >= budget:
            out[f] = (f"hero gesture `{e}` is number {k + 1} in a {name} deck (budget {budget}: "
                      f"{', '.join(x for x, _ in heroes[:budget]) or 'none'} already used it)")
    for (fa, ea), (fb, eb) in zip(heroes, heroes[1:]):
        if order.index(fb) - order.index(fa) == 1 and fb not in out:
            out[fb] = f"hero gesture `{eb}` right after `{ea}` on {fa} — never on adjacent slides"
    if not PERSONALITIES[name]["textScale"]:
        for s in slides:
            bad = sorted({b.get("effect") for b in s.get("beats") or []} & TEXT_TRANSFORM_GESTURES)
            if bad and s.get("file") not in out:
                out[s.get("file")] = f"`{bad[0]}` transforms text — {name} text may translate and fade, nothing else"
    return out


# ── one axis per slide: the layout, the choice, the findings ──────────────────

LAYOUT_ROLES = ("card", "svg-card", "list-item", "row", "text", "image", "chartBlock", "kpi")


def layout_axis(regions):
    """The axis a slide's layout asks for: "x" when its main repeated structure stands side by side
    (a row of columns), "y" when it is stacked (rows, a list), None when the layout is free (a
    grid, one block, nothing that repeats). The main structure is the group that covers the most
    of the slide — a group's members, or columns paired header over body; without any group, the
    slide's content blocks themselves."""
    def area(b):
        return (b or {}).get("w", 0) * (b or {}).get("h", 0)
    cols = {}
    for r in regions:
        if r.get("col") and r.get("box"):
            cols.setdefault(r["col"][0], []).append(r["box"])
    cands = []
    if len(cols) >= 2:
        bands = [_union_box(v) for v in cols.values()]
        cands.append((area(_union_box(bands)), bands))
    for r in regions:
        bxs = _boxes_of(r) if isinstance(r.get("sel"), list) else None
        if bxs and len(bxs) >= 2 and r["role"] in LAYOUT_ROLES:
            cands.append((area(_union_box(bxs)), bxs))
    if not cands:
        singles = [r["box"] for r in regions if r["role"] in LAYOUT_ROLES and not isinstance(r.get("sel"), list) and r.get("box")
                   and not r.get("ordinal")]
        if len(singles) >= 2:
            cands.append((area(_union_box(singles)), singles))
    if not cands:
        return None
    return _axis_of(max(cands, key=lambda c: c[0])[1])


def beat_travel(b, spec=None):
    """(axis, dir) of the direction one beat travels in, or None: it does not travel, or the axis
    rule does not apply to it (a director's scene beat, the parts of a marked chart, an emphasis).
    Read from the plan alone — the harness measures the same thing in the browser."""
    if b.get("role") in AXIS_EXEMPT_ROLES:
        return None
    g = b.get("effect")
    how = TRAVEL.get(g)
    scale = (spec or {}).get("scale") or {}
    if g == "blur-in" and (spec or {}).get("blur") == "none":
        how = "dir"                       # no defocus allowed: the runtime plays a short travel instead
    if g == "count-up" and scale.get("textScale"):
        how = None                        # where text may scale the number grows in place
    if how is None:
        return None
    d = b.get("dir")
    if how == "dir":
        d = d if d in AXIS_OF else "up"
    elif how == "y":
        d = "down" if d == "down" else "up"
    elif how == "x":
        d = "right" if d == "right" else "left"
    else:
        return how
    return (AXIS_OF[d], d)


def spec_travel(spec):
    """Every direction a slide's plan travels in: {(axis, dir): [beat ids]}."""
    out = {}
    for b in spec.get("beats") or []:
        t = beat_travel(b, spec)
        if t:
            out.setdefault(t, []).append(b.get("id"))
    return out


def _run_with(seq, i, value):
    """Length of the run of equal neighbours through position i of seq if it held `value`."""
    n, k = 1, i - 1
    while k >= 0 and seq[k] == value:
        n, k = n + 1, k - 1
    k = i + 1
    while k < len(seq) and seq[k] == value:
        n, k = n + 1, k + 1
    return n


def pick_axis(kind, deck, file, forced=None):
    """The axis and direction of one slide. `kind` is what the layout asks for (layout_axis),
    `forced` what a cut or a hero gesture has already decided ((axis, dir, why)). `deck["axis"]`
    is the deck's memory ({file: [axis, dir] | None}), `deck["order"]` its slide order: the
    choice is the first candidate that keeps the run of equal neighbours at AXIS_STREAK or under,
    counting the slides on both sides that are already planned. → (axis, dir, why)."""
    if forced:
        return forced
    if kind in AXIS_DIRS:
        cands = [(kind, d) for d in AXIS_DIRS[kind]]
    else:
        cands = [("y", "up"), ("x", "left"), ("y", "down"), ("x", "right")]
    order = list(deck.get("order") or [])
    known = deck.get("axis") or {}
    if file in order:
        seq = [tuple(known[f]) if known.get(f) else None for f in order]
        i = order.index(file)
    else:                                   # no deck order (a single slide, a test): the slides planned so far, in call order
        seq = list(deck.get("axis_log") or []) + [None]
        i = len(seq) - 1
    runs = [_run_with(seq, i, c) for c in cands]
    for k, c in enumerate(cands):
        if runs[k] <= AXIS_STREAK:
            return (c[0], c[1], "layout" if k == 0 else "streak")
    k = min(range(len(cands)), key=lambda j: runs[j])
    return (cands[k][0], cands[k][1], "layout" if k == 0 else "streak")


def slide_axis_findings(spec):
    """What one slide's plan may not do: travel along more than one axis, or both ways along one."""
    seen = spec_travel(spec)
    if len(seen) < 2:
        return []
    parts = [f"{d} ({', '.join(str(i) for i in ids[:4])})" for (a, d), ids in sorted(seen.items())]
    if len({a for a, _ in seen}) > 1:
        return ["mixed direction — the travelling gestures use both axes: " + "; ".join(parts) + " — one axis per slide"]
    return ["mixed direction — the travelling gestures run both ways along one axis: " + "; ".join(parts) + " — one direction per slide"]


def axis_of_slide(spec):
    """(axis, dir) a planned slide travels in, or None: its recorded axis, else what its beats say."""
    a = spec.get("axis")
    if isinstance(a, dict) and a.get("axis") in AXIS_DIRS and a.get("dir") in AXIS_OF:
        return (a["axis"], a["dir"])
    seen = spec_travel(spec)
    return next(iter(seen)) if len(seen) == 1 else None


def judged_axis(spec):
    """(axis, dir) the streak rule counts a slide with, or None. A slide that carries a director's
    scene counts with what its own auto-planned beats travel in (None when they do not travel):
    the scene's movement is exempt, so the axis recorded for the slide does not speak for it.
    Every other slide: axis_of_slide. A check only — the planner keeps axis_of_slide."""
    if spec.get("scene"):
        seen = spec_travel(spec)
        return next(iter(seen)) if len(seen) == 1 else None
    return axis_of_slide(spec)


def axis_stats(manifest, judged=False):
    """The deck's directions: {"counts": {"y/up": n, …, "none": n}, "longest": the longest run of
    consecutive slides on one axis and direction, "at": the file that run starts on}. judged=True:
    each slide as the streak rule counts it (judged_axis); otherwise as planned (axis_of_slide)."""
    of = judged_axis if judged else axis_of_slide
    seq = [(s.get("file"), of(s)) for s in manifest.get("slides") or []]
    counts, longest, at, run, start = {}, 0, None, 0, None
    prev = None
    for f, a in seq:
        key = f"{a[0]}/{a[1]}" if a else "none"
        counts[key] = counts.get(key, 0) + 1
        if a and a == prev:
            run += 1
        else:
            run, start = (1 if a else 0), f
        if run > longest:
            longest, at = run, start
        prev = a
    return {"counts": counts, "longest": longest, "at": at}


def axis_findings(manifest):
    """{file: reason} for a deck's plan: a slide that mixes directions, and every slide that
    extends a run of more than AXIS_STREAK consecutive slides on one axis and direction although
    it could have turned (a cut or a hero gesture that fixes the direction is the only excuse).
    A director's scene beats are judged by neither rule (beat_travel, judged_axis)."""
    out = {}
    slides = manifest.get("slides") or []
    for s in slides:
        own = slide_axis_findings(s)
        if own:
            out[s.get("file")] = own[0]
    run, prev = 0, None
    for s in slides:
        a = judged_axis(s)
        run = run + 1 if (a and a == prev) else (1 if a else 0)
        prev = a
        why = (s.get("axis") or {}).get("from") if isinstance(s.get("axis"), dict) else None
        if a and run > AXIS_STREAK and why not in ("cut", "hero", "deck-state") and s.get("file") not in out:
            out[s.get("file")] = (f"slide {run} in a row travelling {a[0]}/{a[1]} — at most {AXIS_STREAK} consecutive slides on one axis "
                                  f"and direction (re-run choreograph.py on the deck)")
    return out


# ── presenter steps (2026-12) ────────────────────────────────────────────────
# A step is an IDEA, never an element: a column of a comparison, a stage of a process, the proof
# after its claim. A stepped slide passes through 2–4 settled states; the first one plays on
# arrival and always carries the title, each later one waits for a key press. The planner groups
# the beats (and the members of a group beat) into those steps from the layout alone — no brief
# field, no agent — and writes the grouping; the runtime re-times each step so that nothing is in
# flight where the slide waits. A deck that is not presented with stepping on (the viewer's
# toggle, off by default) never looks at any of this: its timeline is the auto one.
#
# Budget, enforced at plan time over the whole deck the way the hero budget is: about a quarter
# of the slides are stepped, and a deck costs at most 1.5 key presses per slide on average. A
# slide costs as many presses as it has steps: one for each step after the first, and the one
# that leaves it — so an unstepped slide costs 1.
STEP_MIN, STEP_MAX = 2, 4
STEP_SHARE = 0.25
PRESS_BUDGET = 1.5
STEP_FRAME_ROLES = ("eyebrow", "title", "subtitle")     # the title tier is on stage from the first step
STEP_ANCHOR_ROLES = ("card", "svg-card")
STEP_CHART_ROLES = ("chart-frame", "chart-mark", "chart-label", "chart-note")     # a marked chart (CHART_ROLES, below)
STEP_DATA_ROLES = ("kpi", "bar", "arc", "chartBlock", "row") + STEP_CHART_ROLES
# what a layout is worth when the deck cannot afford every candidate: a process told stage by
# stage first, then columns compared one after another, then stacked points and claim → proof
STEP_SCORE = {"process": 4, "columns": 3, "rows": 2, "proof": 2, "process-bands": 2}
# gestures that own more than their own elements (a travelling token, a frame that walks a
# sentence, a defocus of everything else): a slide that plays one is told in one piece
STEP_WHOLE_EFFECTS = {"travel", "spotlight", "focus-pull", "enter-from", "pulse", "morph-box", "morph"}


def step_atoms(beats, boxes, mboxes, figs=None):
    """What a step is made of: a whole beat ("b4"), or one member of a group beat ("b3#2", 1-based,
    the harness's naming). A group gives up its members only when each has a box of its own."""
    atoms = []
    for b in beats:
        sels = b["sel"] if isinstance(b["sel"], list) else [b["sel"]]
        mb = mboxes.get(b["id"])
        if len(sels) > 1 and mb and len(mb) == len(sels):
            atoms += [{"a": f"{b['id']}#{k + 1}", "beat": b, "box": bx or {}} for k, bx in enumerate(mb)]
        else:
            atoms.append({"a": b["id"], "beat": b, "box": boxes.get(b["id"]) or {}})
    for a in atoms:       # the figure an atom is part of: one <svg> diagram, one marked chart, or the slide's bars
        role = a["beat"]["role"]
        a["fig"] = ((figs or {}).get(a["beat"]["id"]) or (f"chart:{int(a['beat'].get('chart') or 0)}" if role in STEP_CHART_ROLES else None)
                    or ("bars" if role == "bar" else None))
    return atoms


def _axis_of(bxs):
    """'x' when the boxes stand side by side (a row of columns), 'y' when they are stacked, else None."""
    def lined(lo, size, olo, osize):
        s = sorted(bxs, key=lambda b: b[lo])
        apart = all(s[i + 1][lo] >= s[i][lo] + 0.6 * s[i][size] for i in range(len(s) - 1))
        across = max(b[olo] for b in bxs) < min(b[olo] + b[osize] for b in bxs)      # they share a band across
        return apart and across
    if lined("x", "w", "y", "h"):
        return "x"
    if lined("y", "h", "x", "w"):
        return "y"
    return None


def _holds(outer, inner, tol=6):
    return bool(outer and inner and inner.get("x", 0) >= outer.get("x", 0) - tol and inner.get("y", 0) >= outer.get("y", 0) - tol
                and inner.get("x", 0) + inner.get("w", 0) <= outer.get("x", 0) + outer.get("w", 0) + tol
                and inner.get("y", 0) + inner.get("h", 0) <= outer.get("y", 0) + outer.get("h", 0) + tol)


def plan_steps(beats, boxes, mboxes, canvas=(1920, 1080), riders=None, figs=None):
    """The idea-level steps of one slide, from its layout — or None when the layout has no
    separable ideas. → {"steps": [[atom, …], …], "kind", "score"}; the first step is what plays on
    arrival (the title tier, the frame, the first idea), every later one waits for a key press.

      columns / rows   2–4 cards side by side (or stacked, each a full-width point): one per step
      process          3–8 boxes in a line with connectors between them: one stage per step, two
                       per step from five stages on (a step is never one of more than four)
      proof            a title and its lead text, then the evidence — a chart (a block, or one whose
                       parts are marked), a table, the number that counts: two steps, the claim
                       and the proof

    Everything else on the slide joins the idea it sits in (by position along the axis); what
    spans most of the slide is the frame when it arrives before the ideas and the conclusion
    when it arrives after. What sits inside something else arrives with it (a label with its
    shape — never an empty chevron). `riders` (the classifier's ink that sits inside an animated
    block without being its descendant: an icon drawn over an SVG box) are placed with the atom
    that holds them and come back under "riders" when that is a later step, so the runtime can
    hold them back until then. A figure — one SVG diagram, a marked chart (its frame, marks, labels
    and annotation: place_charts), or the slide's bars — that is not the
    ideas themselves is never shown in part (three bars of five are a different chart): it
    arrives whole, with the idea it sits in, or as the frame / the conclusion when it runs under
    several; only a figure with exactly one shape per idea is told with them. No title beat, a directed scene, a grid of equals → None."""
    W, H = canvas
    if not any(b["role"] == "title" for b in beats):
        return None
    if any(b.get("effect") in STEP_WHOLE_EFFECTS or b["role"] in ("scene", "visit") for b in beats):
        return None
    atoms = step_atoms(beats, boxes, mboxes, figs)
    frame = [a for a in atoms if a["beat"]["role"] in STEP_FRAME_ROLES]
    tail = [a for a in atoms if a["beat"]["role"] == "emphasis"]          # a gesture on the focal element: with the last step
    content = [a for a in atoms if a not in frame and a not in tail]
    if not content:
        return None

    def out(stages, kind, fixed=()):
        # what sits inside something else arrives with it: the smallest atom that holds it decides
        area = lambda a: a["box"].get("w", 0) * a["box"].get("h", 0) if a["box"] else 0
        where = {a["a"]: g for g, st in enumerate(stages) for a in st}
        for a in sorted([x for st in stages for x in st], key=area, reverse=True):
            if a["a"] in fixed or not a["box"]:
                continue
            hosts = [b for st in stages for b in st if b is not a and b["box"] and area(b) > area(a) and _holds(b["box"], a["box"])]
            if hosts:
                where[a["a"]] = where[min(hosts, key=area)["a"]]
        stages = [[a for st in stages for a in st if where[a["a"]] == g] for g in range(len(stages))]
        stages = [frame + stages[0]] + [s for s in stages[1:] if s]      # (the first step may be the title tier alone: a claim)
        if not (STEP_MIN <= len(stages) <= STEP_MAX):
            return None
        stages[-1] = stages[-1] + tail
        order = {a["a"]: i for i, a in enumerate(atoms)}
        ride = []
        for r in riders or []:
            hosts = [(g, a) for g, st in enumerate(stages) for a in st if a["box"] and _holds(a["box"], r.get("box"))]
            if hosts:
                g, a = min(hosts, key=lambda x: area(x[1]))
                if g >= 1:
                    ride.append([r["sel"], a["a"]])
        return {"steps": [[a["a"] for a in sorted(s, key=lambda a: order[a["a"]])] for s in stages],
                "kind": kind, "score": STEP_SCORE[kind], "riders": ride}

    # the anchor: the slide's one repeated structure along one axis
    best = None
    cols = sorted({b["col"][0] for b in beats if b.get("col")})
    if len(cols) >= 2:
        bands = [_union_box([boxes.get(b["id"]) for b in beats if b.get("col") and b["col"][0] == c]) for c in cols]
        if all(bands) and _axis_of(bands) == "x":
            best = {"axis": "x", "bands": bands, "at": min(b["at"] for b in beats if b.get("col")), "area": 1e12, "beat": None}
    for b in beats:
        mb = mboxes.get(b["id"])
        if best and best["area"] == 1e12:
            break
        if b["role"] not in STEP_ANCHOR_ROLES or not isinstance(b["sel"], list) or not mb or len(mb) != len(b["sel"]) or not all(mb):
            continue
        axis = _axis_of(mb)
        u = _union_box(mb)
        if axis == "x" and not (u["w"] >= 0.5 * W and min(m["w"] for m in mb) >= 0.08 * W and min(m["h"] for m in mb) >= 0.08 * H):
            continue
        if axis == "y" and not (u["h"] >= 0.3 * H and min(m["w"] for m in mb) >= 0.3 * W and min(m["h"] for m in mb) >= 0.06 * H):
            continue
        if axis and (best is None or u["w"] * u["h"] > best["area"]):
            lo = "x" if axis == "x" else "y"
            best = {"axis": axis, "bands": sorted(mb, key=lambda m: m[lo]), "at": b["at"], "area": u["w"] * u["h"], "beat": b}
    if best:
        lo, size = ("x", "w") if best["axis"] == "x" else ("y", "h")
        bands = best["bands"]
        span = _union_box(bands)
        linked = [a for a in content if a["beat"]["role"] in ("connector", "arc") and a["box"]
                  and a["box"].get(lo, 0) >= span[lo] - 8 and a["box"].get(lo, 0) + a["box"].get(size, 0) <= span[lo] + span[size] + 8]
        kind = "process" if (linked and best["axis"] == "x" and len(bands) >= 3) else ("columns" if best["axis"] == "x" else "rows")
        if len(bands) > STEP_MAX:
            if kind != "process" or len(bands) > 2 * STEP_MAX:
                return None                    # five cards are not five ideas, and pairs of them are not ideas either
            bands = [_union_box(bands[i:i + 2]) for i in range(0, len(bands), 2)]
            kind = "process-bands"
        stages = [[] for _ in bands]
        mid = [b[lo] + b[size] / 2.0 for b in bands]
        # figures that are not the ideas themselves stay whole
        own_fig = (figs or {}).get(best["beat"]["id"]) if best["beat"] else None
        whole, by_fig = {}, {}
        for a in content:
            if a["fig"] and a["fig"] != own_fig and a["beat"] is not best["beat"] and not a["beat"].get("col"):
                by_fig.setdefault(a["fig"], []).append(a)
        for members in by_fig.values():
            shapes = [a for a in members if a["beat"]["role"] in ("svg-card", "bar") and a["box"]] or [a for a in members if a["box"]]
            u = _union_box([a["box"] for a in members])
            if not u or not shapes:
                continue
            cs = [a["box"][lo] + a["box"][size] / 2.0 for a in shapes]
            if len(shapes) == len(bands) and all(sum(1 for c in cs if b[lo] - 1 <= c <= b[lo] + b[size] + 1) == 1 for b in bands):
                continue                           # one shape per idea: told with them
            u0, u1 = u[lo], u[lo] + u[size]
            if sum(1 for m in mid if u0 <= m <= u1) >= 2:
                g = 0 if min(a["beat"]["at"] for a in members) < best["at"] else len(bands) - 1
            else:
                c = (u0 + u1) / 2.0
                inside = [i for i, b in enumerate(bands) if b[lo] - 1 <= c <= b[lo] + b[size] + 1]
                g = inside[0] if inside else min(range(len(bands)), key=lambda i: abs(mid[i] - c))
            for a in members:
                whole[a["a"]] = g
        for a in content:
            if a["a"] in whole:
                stages[whole[a["a"]]].append(a)
                continue
            bx = a["box"]
            if not bx:
                stages[0 if a["beat"]["at"] < best["at"] else -1].append(a)
                continue
            a0, a1 = bx.get(lo, 0), bx.get(lo, 0) + bx.get(size, 0)
            c = (a0 + a1) / 2.0
            if sum(1 for m in mid if a0 <= m <= a1) >= 2 and (a1 - a0) >= 0.6 * span[size]:
                stages[0 if a["beat"]["at"] < best["at"] else -1].append(a)       # spans most of the ideas: the frame, or the conclusion
                continue
            inside = [i for i, b in enumerate(bands) if b[lo] - 1 <= c <= b[lo] + b[size] + 1]
            if inside:
                k = inside[0]
            elif a["beat"]["role"] in ("connector", "arc"):
                after = [i for i, b in enumerate(bands) if b[lo] >= c]
                k = after[0] if after else len(bands) - 1                           # an arrow belongs to the stage it leads to
            else:
                k = min(range(len(bands)), key=lambda i: abs(mid[i] - c))
            stages[k].append(a)
        return out(stages, kind, fixed={a["a"] for a in content if a["beat"].get("col") or a["beat"] is best["beat"] or a["a"] in whole})   # the ideas themselves stay where they are

    # claim → proof
    data = [a for a in content if a["beat"]["role"] in STEP_DATA_ROLES]
    weighty = [a for a in data if a["beat"]["role"] in ("chartBlock", "row", "bar", "arc", "chart-mark") or a["beat"].get("effect") == "count-up"]
    if not weighty:
        return None
    # (a marked chart's frame sets off with the title tier — it is the slide's structure — so the
    #  evidence begins with the first mark, not with the axes)
    t_data = min(a["beat"]["at"] for a in data if a["beat"]["role"] != "chart-frame")
    claim = [a for a in content if a not in data and a["beat"]["at"] < t_data]
    if not claim and not any(a["beat"]["role"] == "subtitle" for a in frame):
        return None                             # a bare title is a label, not a claim someone can talk to
    proof = [a for a in content if a not in claim]
    return out([claim, proof], "proof", fixed={a["a"] for a in data})


def step_budget(n_slides):
    """(how many slides of a deck may be stepped, how many key presses the deck may cost)."""
    return max(1, int(n_slides * STEP_SHARE + 0.5)), PRESS_BUDGET * n_slides


def presses_of(slide):
    """Key presses a slide costs a presenter with stepping on: its steps (1 when it has none)."""
    return max(1, len(slide.get("steps") or []))


def select_steps(specs, order=None, fixed=None):
    """Decide which of this run's candidates (spec["_steps"], from plan_steps) the deck can
    afford, and write the winners' grouping into spec["steps"]. `order` is the whole deck's file
    order, `fixed` the slides of the deck that are not being planned in this run ({file: steps}):
    their steps stand and count against the budget. Candidates are taken best layout first; among
    equals the one farthest from an already stepped slide, so the steps spread over the deck
    instead of crowding its first third."""
    order = list(order or [s["file"] for s in specs])
    fixed = fixed or {}
    pos = {f: i for i, f in enumerate(order)}
    n = len(order) or len(specs)
    cap_slides, cap_presses = step_budget(n)
    chosen = [f for f in order if len(fixed.get(f) or []) > 1]
    extra = sum(len(fixed[f]) - 1 for f in chosen)
    cands = [s for s in specs if s.get("_steps")]
    for s in specs:
        s["steps"] = []
        s.pop("riders", None)
    while cands and len(chosen) < cap_slides:
        def rank(s):
            p = pos.get(s["file"], 0)
            return (s["_steps"]["score"], min([abs(p - pos.get(f, 0)) for f in chosen] or [n]), -p)
        pick = max(cands, key=rank)
        cands.remove(pick)
        cost = len(pick["_steps"]["steps"]) - 1
        if n + extra + cost > cap_presses + 1e-9:
            continue                           # too dear for what is left: a cheaper candidate may still fit
        pick["steps"] = pick["_steps"]["steps"]
        pick["step_kind"] = pick["_steps"]["kind"]
        if pick["_steps"].get("riders"):
            pick["riders"] = pick["_steps"]["riders"]     # ink held back until the step of the block it sits in (stepping only)
        chosen.append(pick["file"])
        extra += cost
    for s in specs:
        s.pop("_steps", None)
    return {"slides": len(chosen), "of": n, "presses": n + extra, "per_slide": round((n + extra) / float(n), 3) if n else 0.0}


def step_stats(manifest):
    slides = manifest.get("slides") or []
    n = len(slides)
    stepped = [s for s in slides if len(s.get("steps") or []) > 1]
    presses = sum(presses_of(s) for s in slides)
    return {"slides": len(stepped), "of": n, "presses": presses, "per_slide": round(presses / float(n), 3) if n else 0.0}


def _atom(a):
    """'b3#2' → ('b3', 2, 2); 'b3#2-4' → ('b3', 2, 4); 'b3' → ('b3', None, None)."""
    m = re.match(r"^([^#]+)(?:#(\d+)(?:-(\d+))?)?$", str(a))
    if not m:
        return str(a), None, None
    lo = int(m.group(2)) if m.group(2) else None
    return m.group(1), lo, int(m.group(3)) if m.group(3) else lo


def slide_step_findings(spec):
    """What one slide's steps may not be, whatever wrote them (pure: no browser)."""
    steps = spec.get("steps") or []
    if not steps:
        return []
    out = []
    if not all(isinstance(s, list) for s in steps):
        return ["steps are in the per-beat form of an older engine — re-run choreograph.py --deck-dir D"]
    if not (STEP_MIN <= len(steps) <= STEP_MAX):
        out.append(f"{len(steps)} steps — a stepped slide has {STEP_MIN} to {STEP_MAX} (a step is an idea, not an element)")
    if spec.get("scene") and not spec.get("scene_steps"):
        out.append("a directed scene is told in one piece — it takes no steps (unless the scene says how: `steps`, or `perStep` on a token travel)")
    beats = {b.get("id"): b for b in spec.get("beats") or []}
    seen = {}
    for k, st in enumerate(steps):
        if not st:
            out.append(f"step {k + 1} is empty — a key press would show nothing")
        for a in st:
            bid, lo, hi = _atom(a)
            b = beats.get(bid)
            if not b:
                out.append(f"step {k + 1} names `{a}` — no such beat")
                continue
            n = len(b["sel"]) if isinstance(b.get("sel"), list) and not (b["sel"] and all(isinstance(x, int) for x in b["sel"])) else 1
            n = token_legs(b) or n                    # (a token travel's members are its legs)
            if lo is not None and (lo < 1 or hi > n):
                out.append(f"step {k + 1} names `{a}` — beat {bid} has {n} member(s)")
                continue
            for i in (range(lo, hi + 1) if lo is not None else range(1, n + 1)):
                if (bid, i) in seen and seen[(bid, i)] != k:
                    out.append(f"`{bid}#{i}` is in step {seen[(bid, i)] + 1} and in step {k + 1}")
                seen[(bid, i)] = k
    # a marked chart is one figure: a pause inside it would hold the room on axes without their
    # data, or on three bars of five (a beat no step names plays with the first)
    charts = {}
    for bid, b in beats.items():
        if b.get("role") in STEP_CHART_ROLES:
            n = len(b["sel"]) if isinstance(b.get("sel"), list) and not (b["sel"] and all(isinstance(x, int) for x in b["sel"])) else 1
            charts.setdefault(int(b.get("chart") or 0), set()).update(seen.get((bid, i), 0) for i in range(1, n + 1))
    for ci, where in sorted(charts.items()):
        if len(where) > 1:
            out.append(f"chart {ci + 1} is split across steps {', '.join(str(k + 1) for k in sorted(where))} — a settled step would show it half-built "
                       "(a marked chart arrives whole, in one step)")
    for r in spec.get("riders") or []:
        if not (isinstance(r, list) and len(r) == 2 and _atom(r[1])[0] in beats):
            out.append(f"rider {r!r} names no beat of this slide")
    first = {_atom(a)[0] for a in steps[0]}
    if not any(beats.get(i, {}).get("role") == "title" for i in first):
        out.append("the first step carries no title — the slide would wait with nothing to read")
    return out


def step_findings(manifest):
    """{file: reason} for every slide whose steps break a limit: its own shape (2–4 steps, a title
    in the first, every atom real), or the deck's budget — more stepped slides than about a
    quarter, or more than 1.5 key presses per slide on average (the later stepped slides are named)."""
    slides = manifest.get("slides") or []
    out = {}
    for s in slides:
        own = slide_step_findings(s)
        if own:
            out[s.get("file")] = own[0]
    n = len(slides)
    cap_slides, cap_presses = step_budget(n)
    stepped = [s for s in slides if len(s.get("steps") or []) > 1]
    for s in stepped[cap_slides:]:
        out.setdefault(s.get("file"), f"stepped slide number {stepped.index(s) + 1} of a {n}-slide deck — about a quarter may be stepped ({cap_slides})")
    presses = sum(presses_of(s) for s in slides)
    for s in reversed(stepped):
        if presses <= cap_presses + 1e-9:
            break
        out.setdefault(s.get("file"), f"the deck costs {sum(presses_of(x) for x in slides)} key presses for {n} slides "
                                      f"({sum(presses_of(x) for x in slides) / float(n):.2f} per slide) — the budget is {PRESS_BUDGET} per slide")
        presses -= len(s["steps"]) - 1
    return out


# Runs inside the slide (static, 1920×1080 viewport, scale 1). Returns regions with role,
# box, nth-child selector and text; the Python side orders and times them.
CLASSIFY_JS = r"""
(params) => {
  const root = document.getElementById('slide');
  if (!root) return {error: 'no #slide'};
  const W = params.canvas[0], H = params.canvas[1];
  const rb = root.getBoundingClientRect();
  const sx = rb.width ? W / rb.width : 1, sy = rb.height ? H / rb.height : 1;
  const box = el => { const b = el.getBoundingClientRect();
    return {x: (b.left - rb.left) * sx, y: (b.top - rb.top) * sy, w: b.width * sx, h: b.height * sy}; };
  const SVG_SHAPE = /^(path|line|polyline|polygon|circle|ellipse|rect)$/i;
  const visible = el => { const cs = getComputedStyle(el); const b = box(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    // a straight connector has a zero-height box; any stroked SVG shape with extent counts
    if (SVG_SHAPE.test(el.tagName)) return (b.w > 1 || b.h > 1);
    return b.w > 1 && b.h > 1; };
  const path = el => { const parts = [];
    while (el && el !== root) { const p = el.parentElement; if (!p) return null;
      const i = Array.prototype.indexOf.call(p.children, el) + 1; parts.unshift(':nth-child(' + i + ')'); el = p; }
    return el === root ? '#slide > ' + parts.join(' > ') : null; };
  const chromeTop = H - (params.chromeZonePx || 100);
  const never = new Set();
  const markNever = el => { never.add(el); el.querySelectorAll('*').forEach(d => never.add(d)); };
  (params.neverSelectors || []).forEach(s => { try { root.querySelectorAll(s).forEach(markNever); } catch (e) {} });
  root.querySelectorAll('[data-motion="none"]').forEach(markNever);
  root.querySelectorAll('*').forEach(el => { if (never.has(el)) return; const b = box(el);
    if (b.y >= chromeTop && b.h < 80 && !el.querySelector('h1,h2')) markNever(el); });   // footer strip
  root.querySelectorAll('script,style,template,defs,marker,lineargradient,radialgradient,filter').forEach(markNever);
  const isNever = el => { while (el && el !== root) { if (never.has(el)) return true; el = el.parentElement; } return false; };

  const regions = []; const taken = new Set();
  const take = (el, role) => { if (taken.has(el) || isNever(el) || !visible(el)) return null;
    const sel = path(el); if (!sel) return null; taken.add(el);
    const r = {role, sel, box: box(el), text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 160),
               fontPx: parseFloat(getComputedStyle(el).fontSize) || 0, gradientText: /gradient-text/.test(el.className || '')};
    regions.push(r); return r; };

  // 1 · role selectors from the pack (brand knowledge)
  const roleOrder = ['eyebrow', 'title', 'subtitle', 'kpi', 'bar', 'arc', 'connector', 'chartBlock', 'image'];
  const sels = params.roleSelectors || {};
  const TABLE_TAG = /^(TABLE|THEAD|TBODY|TR|TD|TH)$/;
  roleOrder.forEach(role => { (sels[role] || []).forEach(s => { let list = [];
    try { list = Array.from(root.querySelectorAll(s)); } catch (e) {}
    list = list.filter(el => !TABLE_TAG.test(el.tagName) && !el.closest('table'));   // a table is read as header + rows, never as eyebrows or kpis
    if (role === 'eyebrow' || role === 'subtitle') list = list.filter(el => { const b = box(el), bg = getComputedStyle(el).backgroundColor;
      return !(b.w >= 200 && bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent'); });   // a filled bar with a label class is a block (a column header), not an eyebrow
    list.forEach(el => { if (role === 'chartBlock') { take(el, role); el.querySelectorAll('*').forEach(d => taken.add(d)); }
      else take(el, role); }); }); });
  root.querySelectorAll('img, picture, video').forEach(el => take(el, 'image'));

  const insideTaken = el => { let p = el.parentElement; while (p && p !== root) { if (taken.has(p)) return true; p = p.parentElement; } return false; };
  // 1b · bespoke SVG diagrams: boxes → svg-card groups (by parent), labels → svg-text groups,
  //      stroked paths/lines with a marker (own or inherited from a <g>) → connectors,
  //      dashed/arc paths → arc. The logo and decor are already in `never`.
  const SVG_SHAPE_RE = /^(rect|circle|ellipse|polygon|path|line|polyline)$/i;
  const hasMarker = el => { let p = el; while (p && p.tagName.toLowerCase() !== 'svg') { if (p.getAttribute && (p.getAttribute('marker-end') || p.getAttribute('marker-start'))) return true; p = p.parentElement; } return false; };
  const memberText = [];   // every group member with text, for the emphasis matcher
  const groupOf = (members, role) => { const sels = [], bxs = [], texts = [];
    members.forEach(m => { const p = path(m); if (p) { sels.push(p); bxs.push(box(m)); taken.add(m);
      const tx = (m.textContent || '').replace(/\s+/g, ' ').trim(); texts.push(tx.slice(0, 40));
      if (tx) memberText.push({sel: p, text: tx.slice(0, 160), role, fontPx: parseFloat(getComputedStyle(m).fontSize) || 0}); } });
    if (!sels.length) return null;
    const u = {x: Math.min(...bxs.map(b => b.x)), y: Math.min(...bxs.map(b => b.y)),
               w: Math.max(...bxs.map(b => b.x + b.w)) - Math.min(...bxs.map(b => b.x)), h: Math.max(...bxs.map(b => b.y + b.h)) - Math.min(...bxs.map(b => b.y))};
    return sels.length === 1 ? {role, sel: sels[0], box: u, text: texts[0]} : {role, sel: sels, n: sels.length, box: u, text: texts.filter(Boolean).join(' | ').slice(0, 160), boxes: bxs}; };
  const readingOrder = (a, b) => { const A = box(a), B = box(b); return Math.round(A.y / 24) - Math.round(B.y / 24) || A.x - B.x; };
  const svgGroups = [];
  /*@chart-parts@*/
  root.querySelectorAll('svg').forEach(svg => {
    if (isNever(svg) || taken.has(svg) || insideTaken(svg)) return;
    const shapes = Array.from(svg.querySelectorAll('rect,circle,ellipse,polygon,path,line,polyline,text')).filter(el => !isNever(el) && !taken.has(el) && visible(el));
    if (shapes.length < 3) return;                       // an icon, not a diagram
    const sb = box(svg); if (sb.w < 200 || sb.h < 40) return;   // a strip of chevrons or bars (1760 × 56) is a diagram too; a glyph is not
    const byParent = new Map(); const texts = new Map(); const conns = [], arcs = [];
    shapes.forEach(el => {
      const tag = el.tagName.toLowerCase(); const b = box(el);
      if (tag === 'text') { const k = el.parentElement; (texts.get(k) || texts.set(k, []).get(k)).push(el); return; }
      const stroked = getComputedStyle(el).stroke && getComputedStyle(el).stroke !== 'none';
      if ((tag === 'path' || tag === 'line' || tag === 'polyline') && hasMarker(el)) { conns.push(el); return; }
      if ((tag === 'line' || tag === 'polyline' || tag === 'path') && stroked && (tag === 'line' || getComputedStyle(el).fill === 'none') && !(el.getAttribute('stroke-dasharray') || getComputedStyle(el).strokeDasharray !== 'none') && (b.w >= 20 || b.h >= 20)) { conns.push(el); return; }
      if ((tag === 'path' || tag === 'circle') && stroked && (el.getAttribute('stroke-dasharray') || getComputedStyle(el).strokeDasharray !== 'none') && getComputedStyle(el).fill === 'none') { arcs.push(el); return; }
      if (tag === 'rect' && b.w >= 40 && b.h >= 24) { const k = el.parentElement; (byParent.get(k) || byParent.set(k, []).get(k)).push(el); return; }
      if ((tag === 'circle' || tag === 'ellipse' || tag === 'polygon' || tag === 'path') && !stroked && b.w >= 40 && b.h >= 40) { const k = el.parentElement; (byParent.get(k) || byParent.set(k, []).get(k)).push(el); }
    });
    const fig = path(svg), figured = g => { if (g) { g.fig = fig; svgGroups.push(g); } };   // fig: the figure (this <svg>) a group was read from
    byParent.forEach(members => figured(groupOf(members.sort(readingOrder), 'svg-card')));
    texts.forEach(members => figured(groupOf(members.sort(readingOrder), 'svg-text')));
    if (conns.length) figured(groupOf(conns.sort(readingOrder), 'connector'));
    if (arcs.length) figured(groupOf(arcs.sort(readingOrder), 'arc'));
    taken.add(svg); svg.querySelectorAll('*').forEach(d => taken.add(d));
  });
  // 1c · tables: header row → text, body rows → one staggered 'row' group
  root.querySelectorAll('table').forEach(tbl => {
    if (isNever(tbl) || taken.has(tbl) || insideTaken(tbl)) return;
    const head = Array.from(tbl.querySelectorAll('thead tr')).filter(visible);
    const rows = Array.from(tbl.querySelectorAll('tbody tr, :scope > tr')).filter(r => visible(r) && !head.includes(r));
    if (head.length) { const g = groupOf(head, 'text'); if (g) svgGroups.push(g); }
    if (rows.length) { const g = groupOf(rows, rows.length > 1 ? 'row' : 'text'); if (g) svgGroups.push(g); }
    taken.add(tbl); tbl.querySelectorAll('*').forEach(d => taken.add(d));
  });

  // 2 · structural groups: ≥2 siblings, same tag + class signature, under a flex/grid parent
  const sig = el => el.tagName + '|' + Array.from(el.classList).sort().join('.');
  const groups = [];
  const walk = el => {
    if (isNever(el) || taken.has(el)) return;
    const cs = getComputedStyle(el);
    const kids = Array.from(el.children).filter(k => !isNever(k) && visible(k) && !taken.has(k) && !insideTaken(k));
    // a flex/grid row, a list (ul/ol: its items carry their own markers), or a plain block stack of
    // card-sized siblings (three cards one under another need no flex parent to be a group)
    const isList = /^(UL|OL)$/.test(el.tagName), isFlow = /flex|grid/.test(cs.display);
    if ((isFlow || isList || true) && kids.length >= 2) {
      const by = {}; kids.forEach(k => { (by[sig(k)] = by[sig(k)] || []).push(k); });
      // a sibling with a different class but the same tag and a similar box (a highlighted card, the
      // "featured" column) is still a member: alone it would never animate and sit there from frame one
      const big = Object.values(by).filter(ms => ms.length >= 2);
      if (big.length === 1) { const g = big[0]; const a0 = Math.min(...g.map(k => { const b = box(k); return b.w * b.h; }));
        kids.forEach(k => { if (g.includes(k) || k.tagName !== g[0].tagName) return; const b = box(k);
          if (b.w * b.h >= a0 * 0.5 && b.w * b.h <= a0 * 2.5) { g.push(k); const sg = sig(k); if (by[sg] && by[sg].length === 1) delete by[sg]; } });
        g.sort(readingOrder); }
      // no class signature repeats: siblings of the same tag with a similar width and text of their own
      // still form a stack (three cards, three column headers, three bodies — classes may differ per column)
      if (!big.length) {
        const loose = {};
        kids.forEach(k => { const b = box(k); if (b.w < 200 || b.h < 40 || !(k.textContent || '').trim()) return;
          const key = k.tagName + '|' + Math.round(b.w / 40) + '|' + (b.h >= 200 ? 'tall' : 'short'); (loose[key] = loose[key] || []).push(k); });
        Object.values(loose).forEach(ms => { if (ms.length >= 2) { const key = 'loose|' + sig(ms[0]) + '|' + ms.length; by[key] = ms.sort(readingOrder); ms.forEach(k => { const sg = sig(k); if (by[sg] && by[sg].length === 1) delete by[sg]; }); } });
      }
      Object.values(by).forEach(members => {
        if (members.length < 2) return;
        const bxs = members.map(box);
        const minW = Math.min(...bxs.map(b => b.w)), minH = Math.min(...bxs.map(b => b.h));
        if (minW < 40 || minH < 16) return;
        if (!isFlow && !isList && !(minW >= 200 && minH >= 48 && members.every(m => (m.textContent || '').trim()))) return;   // in block flow only card-sized text-bearing siblings group
        const area = Math.min(...bxs.map(b => b.w * b.h));
        const role = (area >= 60000 || members.some(m => m.querySelector('h2,h3,h4'))) ? 'card' : 'list-item';
        const sels = [], texts = [];
        members.forEach(m => { const p = path(m); if (p) { sels.push(p); taken.add(m); m.querySelectorAll('*').forEach(d => { if (!taken.has(d)) taken.add(d); });
          const tx = (m.textContent || '').replace(/\s+/g, ' ').trim(); texts.push(tx.slice(0, 60));
          if (tx) memberText.push({sel: p, text: tx.slice(0, 160), role, fontPx: parseFloat(getComputedStyle(m).fontSize) || 0}); } });
        if (sels.length >= 2) { const b0 = bxs[0];
          groups.push({role, sel: sels, box: {x: Math.min(...bxs.map(b => b.x)), y: Math.min(...bxs.map(b => b.y)),
            w: Math.max(...bxs.map(b => b.x + b.w)) - Math.min(...bxs.map(b => b.x)), h: Math.max(...bxs.map(b => b.y + b.h)) - Math.min(...bxs.map(b => b.y))},
            text: texts.join(' | ').slice(0, 160), n: sels.length, boxes: bxs}); }
      });
    }
    Array.from(el.children).forEach(walk);
  };
  walk(root);
  // 2b · rows inside a card (2026-12). Two big sibling panels become one card group and everything
  //      inside a member rides with it: an item / reason grid of five rows in each panel arrived as
  //      one block (a two-panel slide had one beat). A stack of 3 or more same-signature rows inside a
  //      panel — block siblings with text, each under the one before, left edges aligned, at least
  //      half the panel wide — is a list of its own: it follows its panel in, one row after another.
  const nested = [];
  // Panels only (a group of one or two members): in a row of three or more cards a bullet list is
  //  the card's body and arrives with it (nesting there doubled the beats of 20 house templates and
  //  broke the column pairing of two).
  groups.filter(g => g.role === 'card' && g.sel.length <= 2).forEach(g => g.sel.forEach(ms => {
    const m = document.querySelector(ms); if (!m) return;
    const mb = box(m), stacks = [];
    m.querySelectorAll('*').forEach(p => {
      if (isNever(p) || p.ownerSVGElement || p.closest('table')) return;
      const kids = Array.from(p.children).filter(k => !isNever(k) && visible(k) && !/^inline/.test(getComputedStyle(k).display) && (k.textContent || '').trim());
      const by = {}; kids.forEach(k => { (by[sig(k)] = by[sig(k)] || []).push(k); });
      Object.values(by).forEach(rows => {
        if (rows.length < 3) return;
        rows.sort(readingOrder); const bxs = rows.map(box);
        if (bxs.every((b, i) => b.w >= 0.5 * mb.w && b.h >= 16 && (i === 0 || (b.y >= bxs[i - 1].y + bxs[i - 1].h - 2 && Math.abs(b.x - bxs[0].x) <= 8)))) stacks.push(rows);
      });
    });
    stacks.filter(s => !stacks.some(o => o !== s && o.some(r => s.some(x => r !== x && r.contains(x)))))     // the outermost stack
      .forEach(rows => { const r = groupOf(rows, 'list-item'); if (r) { r.within = ms; nested.push(r); } });
  }));
  // kpi / bar / arc / connector found INSIDE a group member still get their own beat (data
  // reads after its container lands); everything else inside a member rides with the member.
  const dataRoles = new Set(['kpi', 'bar', 'arc', 'connector']);
  const keep = regions.filter(r => dataRoles.has(r.role) || !groups.some(g => g.sel.some(s => { const m = document.querySelector(s); return m && m.contains(document.querySelector(r.sel)) && m !== document.querySelector(r.sel); })));

  // 3 · remaining text blocks (a standalone paragraph, a caption) → 'text'
  const textBlocks = [];
  root.querySelectorAll('p, h2, h3, h4, blockquote, figcaption, li, span, div').forEach(el => {
    if (isNever(el) || taken.has(el) || insideTaken(el)) return;
    const own = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
    const kidsInline = el.children.length > 0 && Array.from(el.children).every(c => /^inline/.test(getComputedStyle(c).display) || c.tagName === 'B' || c.tagName === 'SPAN' && !c.children.length);
    if (!own && !(kidsInline && (el.textContent || '').trim())) return;   // a block holding only inline text (a node's digit in a span) is a text block
    const cs = getComputedStyle(el);
    if (cs.display.indexOf('inline') === 0) {   // inline text rides with its block — unless it is a flex/grid item
      const pd = el.parentElement ? getComputedStyle(el.parentElement).display : '';
      if (!/flex|grid/.test(pd)) return;
    }
    if (!visible(el)) return;
    const r = take(el, 'text'); if (r) textBlocks.push(r);
  });
  const all = keep.concat(svgGroups).concat(groups).concat(nested);
  // Merge stray text blocks sharing a parent into one beat so a dense slide stays ≤ ~12 beats.
  const byParent = {};
  textBlocks.forEach(r => { const el = document.querySelector(r.sel); const p = el && el.parentElement ? path(el.parentElement) || 'root' : 'root';
    (byParent[p] = byParent[p] || []).push(r); });
  Object.values(byParent).forEach(list => {
    if (list.length === 1) { all.push(list[0]); return; }
    const bxs = list.map(r => r.box);
    all.push({role: 'text', sel: list.map(r => r.sel), n: list.length, text: list.map(r => r.text).join(' | ').slice(0, 160),
      box: {x: Math.min(...bxs.map(b => b.x)), y: Math.min(...bxs.map(b => b.y)),
            w: Math.max(...bxs.map(b => b.x + b.w)) - Math.min(...bxs.map(b => b.x)), h: Math.max(...bxs.map(b => b.y + b.h)) - Math.min(...bxs.map(b => b.y))}});
  });

  // 3·· a label inside a block that is a target itself rides with that block. On its own beat an
  //      eyebrow planned for 0.4 s stayed invisible until its container faded in at 2.1 s: the plan
  //      said one thing and the screen another (LANDS AT THE END on the maturity wave).
  { const held = [];
    all.forEach(r => (Array.isArray(r.sel) ? r.sel : [r.sel]).forEach(sl => { const e = document.querySelector(sl); if (e) held.push({e, r}); }));
    for (let i = all.length - 1; i >= 0; i--) { const r = all[i];
      if (Array.isArray(r.sel) || !['eyebrow', 'subtitle', 'text', 'image'].includes(r.role)) continue;
      const e = document.querySelector(r.sel);
      if (e && held.some(h => h.r !== r && h.e !== e && !h.e.ownerSVGElement && h.e.tagName.toLowerCase() !== 'svg' && h.e.contains(e))) all.splice(i, 1); } }

  // 3a · nothing sits on stage before the title. Ink no region covers (an icon beside a note, a
  //      marker dot, a placeholder glyph, a small mark inside a diagram) used to stay visible from
  //      frame 0 while everything around it built: 66 findings on the house templates (2026-12).
  //      An icon whose row holds exactly one text region joins it (the row becomes the target);
  //      anything else arrives as a quiet beat of its own: leftover diagram marks with the
  //      diagram's labels, glyphs and markers as an image.
  const regionEls = [];
  all.forEach(r => (Array.isArray(r.sel) ? r.sel : [r.sel]).forEach((sl, k) => { const e = document.querySelector(sl); if (e) regionEls.push({el: e, r, k, b: box(e)}); }));
  const covered = el => regionEls.some(x => x.el === el || x.el.contains(el));
  const holdsRegion = el => regionEls.some(x => el.contains(x.el));
  const within = (o, l) => l.x >= o.x - 8 && l.y >= o.y - 8 && l.x + l.w <= o.x + o.w + 8 && l.y + l.h <= o.y + o.h + 8;
  const painted = el => { const cs = getComputedStyle(el); return (cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent') || cs.backgroundImage !== 'none' || cs.borderTopWidth !== '0px'; };
  const inkLeaf = e => { const t = e.tagName.toLowerCase();
    if (e.ownerSVGElement) return /^(rect|circle|ellipse|path|line|polyline|polygon|text|image)$/.test(t);
    if (t === 'img') return true;
    if (Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim().length > 1)) return true;
    return !e.children.length && /^(div|span)$/.test(t) && painted(e); };
  const units = [], riders = [];
  root.querySelectorAll('*').forEach(e => {
    if (isNever(e) || covered(e) || !inkLeaf(e) || !visible(e) || e.closest('defs, marker, clipPath, mask')) return;
    const b = box(e);
    if (b.w < 6 || b.h < 6 || b.y + b.h > chromeTop || b.w * b.h > 0.5 * W * H || b.x + b.w <= 0 || b.x >= W) return;
    if (regionEls.some(x => within(x.b, b))) {             // inside an animated block's box: it reads as part of it
      // … but it is not a descendant of it (an icon drawn over an SVG box), so it does not arrive with it. In
      // the auto build that is a moment; with presenter steps it would sit on stage for as long as the
      // speaker talks. Reported as a rider — the unit that carries the mark — for the step plan to place.
      let r = e;
      if (e.ownerSVGElement) { for (let p = e.parentElement; p && p.tagName.toLowerCase() !== 'svg' && !holdsRegion(p) && !isNever(p); p = p.parentElement) r = p; }
      else { for (let p = e.parentElement; p && p !== root && !holdsRegion(p) && !isNever(p) && regionEls.some(x => within(x.b, box(p))); p = p.parentElement) r = p; }
      if (!riders.includes(r)) riders.push(r);
      return;
    }
    // the unit that moves: a leftover mark stays itself inside a diagram, a glyph is its whole <svg>;
    // either climbs into a wrapper that carries its paint (a badge, a placeholder box) and holds nothing animated
    let u = e;
    if (e.ownerSVGElement && !holdsRegion(e.ownerSVGElement)) u = e.ownerSVGElement;
    if (!u.ownerSVGElement) {
      for (let p = u.parentElement; p && p !== root && !isNever(p) && !holdsRegion(p); p = p.parentElement) {
        const pb = box(p), ub = box(u);
        if (pb.w * pb.h > 0.5 * W * H) break;
        if (painted(p) || pb.w * pb.h <= 2.5 * ub.w * ub.h) u = p; else break;
      }
    }
    if (!units.includes(u) && !units.some(x => x.contains(u))) { for (let i = units.length - 1; i >= 0; i--) if (u.contains(units[i])) units.splice(i, 1); units.push(u); }
  });
  const WIDEN = new Set(['text', 'list-item', 'subtitle', 'eyebrow']);
  const extras = new Map();
  units.forEach(u => {
    const ub = box(u);
    let P = u.parentElement; while (P && P !== root && !holdsRegion(P)) P = P.parentElement;
    if (P && P !== root && !u.ownerSVGElement) {
      const inside = regionEls.filter(x => P.contains(x.el));
      if (inside.length === 1 && WIDEN.has(inside[0].r.role)) {
        const x = inside[0], pb = box(P), pp = path(P);
        const un = {w: Math.max(x.b.x + x.b.w, ub.x + ub.w) - Math.min(x.b.x, ub.x), h: Math.max(x.b.y + x.b.h, ub.y + ub.h) - Math.min(x.b.y, ub.y)};
        if (pp && !isNever(P) && pb.w * pb.h <= 3 * un.w * un.h) {      // the row is the icon and its line: one target
          if (Array.isArray(x.r.sel)) { x.r.sel[x.k] = pp; if (x.r.boxes && x.r.boxes[x.k]) x.r.boxes[x.k] = pb; } else { x.r.sel = pp; x.r.box = pb; }
          x.el = P; x.b = pb; return;
        }
      }
    }
    const svg = u.ownerSVGElement, key = svg || u.parentElement;
    const role = svg ? 'svg-text' : (u.tagName.toLowerCase() !== 'svg' && u.tagName !== 'IMG' && (u.textContent || '').trim().length > 1 ? 'text' : 'image');
    const g = extras.get(key) || extras.set(key, {}).get(key);
    (g[role] = g[role] || []).push(u);
  });
  extras.forEach(byRole => Object.keys(byRole).forEach(role => { const g = groupOf(byRole[role].sort(readingOrder), role); if (g) all.push(g); }));

  // 3b · idle drift targets (decorative washes are never-animate for the ENTRANCE, but may drift while the slide is on screen)
  const driftTargets = {};
  (params.driftSelectors || []).forEach(s => { try { const list = Array.from(root.querySelectorAll(s)).map(path).filter(Boolean); if (list.length) driftTargets[s] = list; } catch (e) {} });

  // 4 · emphasis candidates: the explicit attribute wins, then the brief text, then the loudest number
  const explicit = Array.from(root.querySelectorAll('[data-motion="emphasis"]')).filter(el => !isNever(el)).map(path).filter(Boolean);
  // what the focal element is, for a target that is not a beat of its own (a word in the title, a
  // line inside a card): text of its own or not, inline or a block, where it sits
  let emphasisInfo = null;
  { const es = explicit[0] || params.emphasisSel || null; let ee = null;
    try { ee = es ? document.querySelector(es) : null; } catch (e) {}
    if (ee) { const tx = (ee.textContent || '').replace(/\s+/g, ' ').trim();
      emphasisInfo = {sel: es, text: !ee.ownerSVGElement || ee.tagName.toLowerCase() === 'text' ? tx.slice(0, 80) : '',
                      inline: /^inline/.test(getComputedStyle(ee).display) && !ee.ownerSVGElement, box: box(ee)}; } }
  const kpis = regions.filter(r => r.role === 'kpi' || r.gradientText).sort((a, b) => (b.fontPx || 0) - (a.fontPx || 0));
  // dark slide? (motion scales down 15 % on a dark ground: it reads brighter on a projector)
  const lum = el => { const c = getComputedStyle(el).backgroundColor || ''; const mm = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/.exec(c);
    if (!mm || (mm[4] !== undefined && parseFloat(mm[4]) < 0.5)) return null; return (0.2126 * mm[1] + 0.7152 * mm[2] + 0.0722 * mm[3]) / 255; };
  const L0 = lum(root), L1 = lum(document.body), L = L0 !== null ? L0 : (L1 !== null ? L1 : 1);
  const riderList = riders.filter(u => !riders.some(o => o !== u && o.contains(u))).map(u => ({sel: path(u), box: box(u)})).filter(r => r.sel).slice(0, 24);
  return {canvas: [W, H], template: root.getAttribute('data-template') || null, regions: all, driftTargets, dark: L < 0.35, riders: riderList,
          explicitEmphasis: explicit[0] || null, emphasisInfo, loudest: kpis[0] ? kpis[0].sel : null,
          allText: regions.map(r => ({sel: r.sel, text: r.text, role: r.role, fontPx: r.fontPx || 0})).concat(memberText)};
}
"""


# ── charts: frame → marks in story order → value labels → annotation ─────────
# A static SVG chart whose parts are marked is planned by its parts instead of sitting on stage
# (or arriving as one block). The marks are in the slide, never in the pack:
#   data-chart-part="mark"        a bar, a line, a point on a line, a donut segment
#   data-chart-part="label"       a value label: it arrives as the mark it belongs to lands
#   data-chart-part="annotation"  a callout (a leader line, a ring, a bracket, its text): drawn last
#   data-chart-focus              on a mark (or its label): the point of the chart — it lands last
# on the element or on a <g> around several; every other drawn element of that <svg> is the
# chart's FRAME (axes, gridlines, axis labels, a donut's track). The order is fixed (research
# 2026-12, after Heer & Robertson's staging): the frame first, so the audience sees the scale
# before the data; then the marks in story order — reading order, unless the slide names one as
# the point, which then lands last; each value label as its mark lands, never counting with it;
# the annotation after a hold. What a mark does follows from what it is: a <rect> grows from the
# baseline it stands on (`grow-bar`), an open stroke draws along its path (`trace`), a ring or
# arc sweeps (`sweep`), a dot lands as the line reaches it.
CHART_ROLES = ("chart-frame", "chart-mark", "chart-label", "chart-note")
TIER.update({"chart-frame": 3, "chart-mark": 6, "chart-label": 6, "chart-note": 7})
ROLE_DUR.update({"chart-frame": "base", "chart-mark": "base", "chart-label": "fast", "chart-note": "base"})
CINEMATIC_DUR.update({"chart-frame": 0.4, "chart-mark": 0.45, "chart-label": 0.25, "chart-note": 0.4})
# seconds at the corporate base unit (400 ms); the personality's baseMs scales them
CHART_S = {"frame": 0.4, "bar": 0.45, "line": 0.6, "segment": 0.7, "point": 0.2, "shape": 0.35, "area": 0.6,
           "label": 0.25, "note": 0.4, "note-text": 0.3}
CHART_MARKS_S = 1.0      # from the first mark setting off to the last one landing, the focal mark's pause included
CHART_FOCUS_PAUSE = 0.5  # of the personality's hold: the beat of stillness before the focal mark sets off

# Spliced into CLASSIFY_JS (the /*@chart-parts@*/ line), after the pack's role selectors have run.
# One region per marked chart: {role: 'chart', sel: the <svg>, members: [{sel, part, tag, box, …}]}.
CHART_PARTS_JS = r"""
  // 1a · static charts whose parts are marked ([data-chart-part]): the chart is planned by its parts
  if (params.charts !== false) Array.from(root.querySelectorAll('svg')).filter(svg => svg.querySelector('[data-chart-part]')).forEach((svg, ci) => {
    const sp = path(svg);
    if (!sp || svg.closest('[data-motion="none"]') || (svg.parentElement !== root && never.has(svg.parentElement))) return;   // held still by hand, or inside a never-animate region
    // The marks on the elements are the more specific statement: a generic never selector that matches
    // the chart's own <svg> (svg[role='img'], the default for pictures) is lifted for this chart. A never
    // selector that names something INSIDE it, and data-motion="none", still hold.
    const inside = Array.from(svg.querySelectorAll('*'));
    never.delete(svg); inside.forEach(d => never.delete(d));
    (params.neverSelectors || []).forEach(s => { try { svg.querySelectorAll(s).forEach(markNever); } catch (e) {} });
    svg.querySelectorAll('[data-motion="none"], defs, marker, clipPath, mask, pattern, symbol, style, script, title, desc').forEach(markNever);
    // a role selector that reached into the chart (an arc, a bar), or a chart block around it: the chart's own plan owns them
    for (let i = regions.length - 1; i >= 0; i--) { const e = document.querySelector(regions[i].sel);
      if (e && (e === svg || svg.contains(e) || (regions[i].role === 'chartBlock' && e.contains(svg)))) { taken.delete(e); e.querySelectorAll('*').forEach(d => taken.delete(d)); regions.splice(i, 1); } }
    const up = (el, f) => { for (let e = el; e && e !== svg; e = e.parentElement) { const v = f(e); if (v) return v; } return null; };
    const members = [], els = [];
    svg.querySelectorAll('rect,circle,ellipse,polygon,path,line,polyline,text,image,use').forEach(el => {
      if (isNever(el) || !visible(el)) return;
      const p = path(el); if (!p) return;
      const tag = el.tagName.toLowerCase(), cs = getComputedStyle(el);
      const part = (up(el, e => e.getAttribute('data-chart-part')) || 'frame').trim().toLowerCase();
      const m = {sel: p, part: /^(mark|label|annotation)$/.test(part) ? part : 'frame', tag, box: box(el),
                 stroked: !!cs.stroke && cs.stroke !== 'none' && parseFloat(cs.strokeWidth) > 0,
                 filled: tag !== 'line' && !!cs.fill && cs.fill !== 'none'};
      if (tag === 'text') { m.text = (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60); m.fontPx = parseFloat(cs.fontSize) || 0; }
      if (tag === 'path') { const d = el.getAttribute('d') || ''; m.arc = /[Aa]/.test(d) && !/[LlHhVvCcSsQqTt]/.test(d); }
      if (up(el, e => e.hasAttribute('data-chart-focus'))) m.focus = true;
      // what the run-time chart reader (ECHARTS_READ_JS) wrote on this page: what the mark is and what it is drawn from
      const kind = el.getAttribute('data-chart-kind');
      if (kind) { m.kind = kind; try { const g = JSON.parse(el.getAttribute('data-chart-geo') || 'null'); if (g) m.geo = g; } catch (e) {} }
      ['key', 'of', 'on', 'name'].forEach(a => { const v = el.getAttribute('data-chart-' + a); if (v) m[a === 'of' || a === 'on' ? a + 'Key' : a] = v; });
      if (el.hasAttribute('data-chart-whole')) m.whole = true;
      members.push(m); els.push(el);
    });
    const keyed = {}; members.forEach(m => { if (m.key) keyed[m.key] = m.sel; });
    members.forEach(m => { if (m.ofKey) m.of = keyed[m.ofKey]; if (m.onKey) m.on = keyed[m.onKey]; delete m.ofKey; delete m.onKey; delete m.key; });
    // a dot belongs to the line whose stroke passes through its centre
    const lines = members.map((m, i) => (m.part === 'mark' && m.stroked && !m.filled && /^(line|polyline|path)$/.test(m.tag)) ? i : -1).filter(i => i >= 0);
    members.forEach((m, i) => { if (m.part !== 'mark' || !m.filled || !/^(circle|ellipse)$/.test(m.tag)) return;
      try { const bb = els[i].getBBox(), pt = svg.createSVGPoint(); pt.x = bb.x + bb.width / 2; pt.y = bb.y + bb.height / 2;
        const k = lines.find(j => els[j].isPointInStroke(pt)); if (k !== undefined) m.on = members[k].sel; } catch (e) {} });
    if (!members.some(m => m.part !== 'frame')) return;
    const reg = {role: 'chart', sel: sp, box: box(svg), chart: ci, members, text: ''};
    if (svg.hasAttribute('data-chart-print')) { try { reg.print = JSON.parse(svg.getAttribute('data-chart-print')); } catch (e) {} reg.host = svg.getAttribute('data-chart-host'); }
    svgGroups.push(reg);
    members.forEach(m => { if (m.text && m.part !== 'frame') memberText.push({sel: m.sel, text: m.text, role: m.part === 'label' ? 'chart-label' : 'chart-note', fontPx: m.fontPx || 0}); });
    taken.add(svg); inside.forEach(d => taken.add(d));
  });
"""
CLASSIFY_JS = CLASSIFY_JS.replace("  /*@chart-parts@*/\n", CHART_PARTS_JS.lstrip("\n"))


# ── charts a library draws at run time (ECharts) ────────────────────────────────────────────
# A pack may draw its charts with ECharts (the house pack does): the slide holds an empty
# container and a config, and the <svg> exists only once the page has run. Such a chart is read
# here, in the planner's own page and nowhere else, from ECharts' final picture (every static
# tool draws it with its entrance off: charts_still.py; the runtime does the same before it plays
# the chart). The reader asks ECharts' view tree what each drawn element IS — an axis, a gridline
# or a legend (the frame), a bar or a donut segment or a line (a mark, with the data item it
# shows), a value label (and the mark it labels), a markLine / markPoint / markArea (the
# annotation) — finds each element's own node through zrender's vnode keys, and writes the answer
# on those nodes as the attributes a hand-marked chart carries (data-chart-part, data-chart-focus)
# plus what a mark is drawn from (data-chart-kind, data-chart-geo: a bar's rectangle and corner
# radii, a segment's centre, radii and angles). CHART_PARTS_JS then plans the chart exactly as it
# plans a hand-marked one. The slide file is never edited: the stamps live in this page only.
# ECharts' view tree is private API: it is read only here, never in a deck. What the deck gets is a
# FINGERPRINT of the drawn <svg> (CHART_PRINT_FN: the ECharts version, the element count, a hash
# of the tag sequence and one of the geometry); the runtime draws the chart, compares, and on a
# mismatch (another ECharts from a floating CDN range, a slide edited after the plan) the chart
# arrives as one block instead, and the motion harness says so.
# The focal mark: `data-chart-focus="<name>"` on the chart's container (a category, a data item or
# a series name), else the brief's `Emphasis:` line when it names one, else none.
# Not read (the chart stays one block, and --summary says why): a canvas chart, a series type
# other than bar / pie / line, bars or lines outside a cartesian grid.
CHART_PRINT_FN = r"""
function chartPrint(svg) {
  var tags = 2166136261, geo = 2166136261, n = 0, i, k;
  var mix = function (h, s) { for (var j = 0; j < s.length; j++) { h ^= s.charCodeAt(j); h = Math.imul(h, 16777619) >>> 0; } return h; };
  var keys = ["d", "transform", "x", "y", "width", "height", "cx", "cy", "r", "points", "x1", "y1", "x2", "y2"];
  var els = svg.querySelectorAll("*");
  for (i = 0; i < els.length; i++) {
    var e = els[i], t = e.tagName.toLowerCase(), g = t;
    for (k = 0; k < keys.length; k++) g += "|" + (e.getAttribute(keys[k]) || "");
    if (t === "text" || t === "tspan") g += "|" + e.textContent;
    tags = mix(tags, t + ";"); geo = mix(geo, g + ";"); n++;
  }
  return { v: (window.echarts && window.echarts.version) || "", n: n, tags: tags.toString(36), geo: geo.toString(36) };
}
"""
ECHARTS_READ_JS = r"""
(params) => {
  const root = document.getElementById('slide');
  const out = {charts: [], skipped: []};
  if (!root || !window.echarts || typeof echarts.getInstanceByDom !== 'function') return out;
  /*@chart-print@*/
  const path = el => { const parts = [];
    while (el && el !== root) { const p = el.parentElement; if (!p) return null;
      parts.unshift(':nth-child(' + (Array.prototype.indexOf.call(p.children, el) + 1) + ')'); el = p; }
    return el === root ? '#slide > ' + parts.join(' > ') : null; };
  const r4 = v => Math.round(v * 10000) / 10000;
  const norm = s => String(s == null ? '' : s).toLowerCase().replace(/[^\p{L}\p{N}%€$£.]+/gu, ' ').trim();
  const has = (hay, needle) => { const n = norm(needle); return n.length >= 2 && (' ' + norm(hay) + ' ').indexOf(' ' + n + ' ') >= 0; };
  const innerKey = o => Object.keys(o).find(k => /^__ec_inner_/.test(k));
  const ecData = el => { const k = el && innerKey(el); return k ? el[k] : null; };
  const flat = (g, acc) => { if (!g) return acc; if (g.isGroup) g.children().forEach(ch => flat(ch, acc)); else acc.push(g); return acc; };
  const hostOf = el => { for (let e = el; e; e = e.parent) if (e.__hostTarget) return e.__hostTarget; return null; };
  root.querySelectorAll('[_echarts_instance_]').forEach(host => {
    const hp = path(host);
    const skip = why => out.skipped.push({host: hp, why});
    if (host.closest('[data-motion="none"]')) return skip('held still (data-motion="none")');
    let c = null; try { c = echarts.getInstanceByDom(host); } catch (e) {}
    if (!c) return skip('no ECharts instance on the container');
    const svg = host.querySelector('svg');
    if (!svg) return skip('drawn on a canvas (only the SVG renderer has nodes to move)');
    let opt = {}; try { opt = c.getOption() || {}; } catch (e) {}
    if (opt.animation !== false) return skip('ECharts was still playing its own entrance in the planner (charts_still.py missing)');
    let zr, list, vroot;
    try { zr = c.getZr(); list = zr.storage.getDisplayList(true); vroot = zr.painter && zr.painter._oldVNode; } catch (e) {}
    if (!list || !vroot) return skip('this ECharts build has no SVG node tree to read (version ' + (echarts.version || '?') + ')');
    const nodeOf = new Map();
    (function walk(v) { if (!v) return; if (v.key != null && v.elm) nodeOf.set(String(v.key), v.elm); (v.children || []).forEach(walk); })(vroot);
    const views = [];
    (c._componentsViews || []).forEach(v => views.push({kind: 'component', type: String(v.type || ''), view: v, els: flat(v.group, [])}));
    (c._chartsViews || []).forEach(v => views.push({kind: 'series', type: String(v.type || ''), view: v, els: flat(v.group, [])}));
    const owner = new Map();
    views.forEach((v, i) => v.els.forEach(e => { owner.set(e, i); const tc = e.getTextContent && e.getTextContent(); if (tc) owner.set(tc, i);
      const gl = e.getTextGuideLine && e.getTextGuideLine(); if (gl) owner.set(gl, i); }));
    views.forEach((v, i) => { if (v.view.group && !owner.has(v.view.group)) owner.set(v.view.group, i); });   // a label hosted by a group (a markLine's line) finds its view through it
    const viewOf = el => { for (let e = el; e; e = e.__hostTarget || e.parent) if (owner.has(e)) return views[owner.get(e)]; return null; };
    const model = c.getModel();
    const seriesOf = i => { try { return model.getSeriesByIndex(i); } catch (e) { return null; } };
    // what can be read: bar / line on a cartesian grid, pie
    const bad = [];
    try { model.eachSeries(s => { const t = s.subType, cs = s.coordinateSystem && s.coordinateSystem.type;
      if (!/^(bar|line|pie)$/.test(t)) bad.push('a ' + t + ' series'); else if (t !== 'pie' && cs !== 'cartesian2d') bad.push('a ' + t + ' series on a ' + cs + ' grid'); }); } catch (e) { bad.push('its series could not be read'); }
    if (bad.length) return skip('not read: ' + bad.join(', '));
    const items = [], byId = new Map();
    for (const el of list) {
      if (el.invisible) continue;
      const node = nodeOf.get(String(el.id));
      if (!node) return skip('a drawn element has no node of its own (' + el.type + ')');
      const v = viewOf(el), lh = hostOf(el), ec = ecData(el);
      const it = {el, node, part: 'frame', view: v};
      if (v && v.kind === 'component' && /^mark(Line|Point|Area)$/.test(v.type)) it.part = 'annotation';
      else if (v && v.kind === 'series') {
        if (lh && lh !== el) { it.part = 'label'; it.of = lh; }
        else if (ec && ec.dataIndex != null && ec.dataType !== 'edge') {
          const s = seriesOf(ec.seriesIndex), t = s && s.subType, sh = el.shape || {};
          it.part = 'mark'; it.series = ec.seriesIndex; it.data = ec.dataIndex;
          if (t === 'bar' && el.type === 'rect') {
            let along = 'h'; try { along = s.getBaseAxis().isHorizontal() ? 'h' : 'w'; } catch (e) {}
            const r = sh.r == null ? 0 : sh.r;
            it.kind = 'bar'; it.geo = {t: 'rect', x: r4(sh.x), y: r4(sh.y), w: r4(sh.width), h: r4(sh.height), r: Array.isArray(r) ? r.map(r4) : r4(r), g: along};
          } else if (t === 'pie' && el.type === 'sector') {
            it.kind = 'segment'; it.geo = {t: 'sector', cx: r4(sh.cx), cy: r4(sh.cy), r: r4(sh.r), r0: r4(sh.r0 || 0), a0: r4(sh.startAngle), a1: r4(sh.endAngle), cw: sh.clockwise !== false};
          } else if (t === 'line') it.kind = 'point';
          else it.kind = 'shape';
          const sname = s && s.name && !/^series\u0000/.test(s.name) ? s.name : '';          // (ECharts names an unnamed series "series\0<n>")
          try { it.name = [s.getData().getName(ec.dataIndex) || '', sname].join('|'); } catch (e) { it.name = '|' + sname; }
        } else if (/polyline$/.test(el.type) || /polygon$/.test(el.type)) {
          // a line series' stroke (and the area under it): the series is the item
          let si = null; views.forEach(x => { if (x === v) { try { si = x.view.__model ? x.view.__model.seriesIndex : null; } catch (e) {} } });
          it.part = 'mark'; it.kind = /polyline$/.test(el.type) ? 'line' : 'area'; it.series = si;
          const s = si != null ? seriesOf(si) : null; it.name = '|' + (s && s.name && !/^series\u0000/.test(s.name) ? s.name : '');
        }
      }
      items.push(it); byId.set(el, it);
    }
    const marks = items.filter(x => x.part === 'mark');
    if (!marks.length) return skip('no data marks were drawn');
    // keys: a label names the mark it belongs to; an area its line; a dot its line
    marks.forEach((m, i) => { m.key = 'm' + i; });
    const lineOf = {}; marks.forEach(m => { if (m.kind === 'line') lineOf[m.series] = m; });
    marks.forEach(m => { if ((m.kind === 'area' || m.kind === 'point') && lineOf[m.series]) m.on = lineOf[m.series].key; });
    const under = (g, el) => { for (let e = el; e; e = e.parent) if (e === g) return true; return false; };
    items.forEach(x => { if (x.part === 'label') { const host = byId.get(x.of) || marks.find(m => under(x.of, m.el)); x.ofKey = host && host.part === 'mark' ? host.key : null;
      if (host && host.kind === 'segment' && host.geo) {          // a figure in the hole of a donut is the whole chart's: it lands with the last segment
        const b = x.node.getBBox ? x.node.getBBox() : null;
        // (ECharts places a label through a transform: its box is in the label's own units, and the
        //  sector's centre is in the root <svg>'s — the centre is mapped across before it is compared)
        let px = b ? b.x + b.width / 2 : 0, py = b ? b.y + b.height / 2 : 0;
        try { const sv = x.node.ownerSVGElement, m = x.node.getCTM(), sm = sv && sv.getCTM();
          if (b && m && sm) { const q = new DOMPoint(px, py).matrixTransform(sm.inverse().multiply(m)); px = q.x; py = q.y; } } catch (e) {}
        if (b && Math.hypot(px - host.geo.cx, py - host.geo.cy) < Math.max(4, host.geo.r0)) x.whole = true; }
      if (!x.ofKey && !x.whole) x.part = 'frame'; } });
    // the focal mark: the container's data-chart-focus, else the brief's Emphasis line
    let focusFrom = null, focused = [];
    const named = host.getAttribute('data-chart-focus');
    const pick = (want, exact) => {
      const terms = exact ? String(want).split(/[|,;]/).map(s => s.trim()).filter(Boolean) : [want];
      const hit = (name, which) => terms.some(t => exact ? norm(t) === norm(name.split('|')[which] || '') : has(t, name.split('|')[which] || ''));
      const items_ = marks.filter(m => m.kind !== 'area' && m.kind !== 'point' && m.name && m.name !== '|');
      let got = items_.filter(m => hit(m.name, 0));                       // a category / data item
      if (!got.length) got = items_.filter(m => hit(m.name, 1));         // else a whole series
      return got.length && got.length < items_.length ? got : [];
    };
    if (named != null && named.trim()) { focused = pick(named, true); focusFrom = focused.length ? 'data-chart-focus' : null;
      if (!focused.length) out.skipped.push({host: hp, why: 'data-chart-focus="' + named + '" names no mark of this chart', soft: true}); }
    else if (params && params.emphasis) { focused = pick(params.emphasis, false); focusFrom = focused.length ? 'brief' : null; }
    const print = chartPrint(svg);
    // stamps, in this page only
    items.forEach(x => {
      const n = x.node;
      if (x.part !== 'frame') n.setAttribute('data-chart-part', x.part);
      if (x.part === 'mark') { n.setAttribute('data-chart-key', x.key); n.setAttribute('data-chart-kind', x.kind);
        if (x.geo) n.setAttribute('data-chart-geo', JSON.stringify(x.geo)); if (x.on) n.setAttribute('data-chart-on', x.on);
        if (x.name) n.setAttribute('data-chart-name', x.name); }
      if (x.part === 'label') { if (x.whole) n.setAttribute('data-chart-whole', ''); else n.setAttribute('data-chart-of', x.ofKey); }
    });
    focused.forEach(m => m.node.setAttribute('data-chart-focus', ''));
    marks.forEach(m => { if (m.name) m.name = m.name.split('|').filter(Boolean).join(' · '); });
    svg.setAttribute('data-chart-print', JSON.stringify(print));
    svg.setAttribute('data-chart-host', hp);
    out.charts.push({host: hp, sel: path(svg), print, marks: marks.length, kinds: [...new Set(marks.map(m => m.kind))].sort(),
                     focus: focusFrom, focused: focused.map(m => m.name)});
  });
  return out;
}
""".replace("  /*@chart-print@*/\n", CHART_PRINT_FN.strip("\n") + "\n")


def split_charts(regions):
    """(regions without the marked charts, the charts): a chart runs on its own clock (place_charts)."""
    charts = [r for r in regions if r.get("role") == "chart" and r.get("members")]
    return [r for r in regions if r.get("role") != "chart"], charts


def _gap(a, b):
    """Distance in px between two boxes (0 when they touch or overlap)."""
    dx = max(0.0, a["x"] - (b["x"] + b["w"]), b["x"] - (a["x"] + a["w"]))
    dy = max(0.0, a["y"] - (b["y"] + b["h"]), b["y"] - (a["y"] + a["h"]))
    return math.hypot(dx, dy)


CHART_KINDS = ("bar", "line", "segment", "point", "shape", "area")


def _mark_kind(m):
    """What a mark is, from what it is drawn with: bar | line | segment | point | shape — or what
    the run-time chart reader said it is (an ECharts bar is a rounded <path>, a donut segment a
    filled one; `area` is the fill under a line, which arrives with its line)."""
    if m.get("kind") in CHART_KINDS:
        return m["kind"]
    tag, open_stroke = m.get("tag"), bool(m.get("stroked")) and not m.get("filled")
    if tag == "rect":
        return "bar"
    if open_stroke and (tag in ("circle", "ellipse") or (tag == "path" and m.get("arc"))):
        return "segment"
    if open_stroke and tag in ("line", "polyline", "path"):
        return "line"
    bx = m.get("box") or {}
    if m.get("filled") and tag in ("circle", "ellipse") and max(bx.get("w", 0), bx.get("h", 0)) <= 48:
        return "point"
    return "shape"


def _bar_origins(bars, frame):
    """(horizontal?, {sel: edge the bar grows from}). Bars that share their left edges are
    horizontal; the edge is the one the bar stands on — `bottom` / `left`, or `top` / `right`
    for a negative value hanging from an axis line of the frame."""
    bx = [b["box"] for b in bars]
    lefts, bottoms = {round(b["x"]) for b in bx}, {round(b["y"] + b["h"]) for b in bx}
    if len(bars) >= 2 and len(lefts) != len(bottoms):
        horizontal = len(lefts) < len(bottoms)
    else:
        horizontal = sum(b["w"] for b in bx) > 2 * sum(b["h"] for b in bx)
    axes = [f["box"] for f in frame if f.get("tag") == "line" and f.get("box")]
    out = {}
    for b in bars:
        r = b["box"]
        if horizontal:
            near = [a["x"] for a in axes if a["w"] <= 2 and a["y"] <= r["y"] + 2 and a["y"] + a["h"] >= r["y"] + r["h"] - 2]
            far = any(abs(x - (r["x"] + r["w"])) <= 2 for x in near) and not any(abs(x - r["x"]) <= 2 for x in near)
            out[b["sel"]] = "right" if far else "left"
        else:
            near = [a["y"] for a in axes if a["h"] <= 2 and a["x"] <= r["x"] + 2 and a["x"] + a["w"] >= r["x"] + r["w"] - 2]
            far = any(abs(y - r["y"]) <= 2 for y in near) and not any(abs(y - (r["y"] + r["h"])) <= 2 for y in near)
            out[b["sel"]] = "top" if far else "bottom"
    return horizontal, out


def _chart_beats(ci, role, effect, members, dur, **extra):
    """[(sel, start)] → beats. Members a constant step apart share one staggered beat; a different
    step starts a new beat, so every beat's own `at` / `stagger` say exactly when each member sets
    off (no per-member order table: the harness and the travel clamp read the plain form)."""
    members = sorted(members, key=lambda x: x[1])
    runs = []
    for sel, start in members:
        run = runs[-1] if runs else None
        step = round(start - run[-1][1], 3) if run else None
        if run and (len(run) == 1 or abs(step - round(run[1][1] - run[0][1], 3)) <= 0.0015):
            run.append((sel, start))
        else:
            runs.append([(sel, start)])
    out = []
    for run in runs:
        b = {"role": role, "sel": [x[0] for x in run] if len(run) > 1 else run[0][0], "effect": effect,
             "at": round(run[0][1], 3), "dur": round(dur, 3), "chart": ci}
        if len(run) > 1:
            b["stagger"] = round(run[1][1] - run[0][1], 3)
            b["n"] = len(run)
        b.update(extra)
        out.append(b)
    return out


def _ease_inv(ease, y):
    """The share of a tween's time at which an out-ease has covered share y of the way (where the
    pen of a ring sweep is when it reaches a segment's angle). GSAP's powerN.out is 1 − (1 − x)^(N+1)."""
    y = min(1.0, max(0.0, float(y)))
    m = re.match(r"power(\d)\.out$", str(ease or ""))
    if m:
        return 1.0 - (1.0 - y) ** (1.0 / (int(m.group(1)) + 1))
    if ease == "expo.out":
        return 1.0 if y >= 1 else min(1.0, -math.log2(max(1e-9, 1.0 - y)) / 10.0)
    if ease == "circ.out":
        return 1.0 - math.sqrt(max(0.0, 1.0 - y * y))
    if ease == "sine.out":
        return math.asin(y) * 2.0 / math.pi
    return y


def plan_chart(chart, k=1.0, hold=0.3, focus=(), rise=True, ease="power3.out", gap_k=1.0):
    """One marked chart → (beats, end), on the chart's own clock: its frame starts at 0.
    `k` scales every duration (the personality's base unit), `hold` is the stillness before the
    annotation, `focus` names selectors the deck calls the point (the brief's Emphasis) on top of
    the slide's own data-chart-focus marks; `rise` False keeps a bar's label to a plain fade (a
    pack that does not allow `fade-up`). The chart gestures themselves are not asked of the pack's
    `allowedEffects`: the marks in the slide are the opt-in (`motion.charts: false` switches the
    reading off for a whole pack). `gap_k` scales the gaps between the marks' starts on their own,
    durations untouched (H5: the fitter takes time from the gaps before it shortens a move)."""
    S = {key: v * k for key, v in CHART_S.items()}
    ci = int(chart.get("chart") or 0)
    members = [dict(m) for m in chart.get("members") or [] if m.get("sel") and m.get("box")]
    frame = [m for m in members if m["part"] not in ("mark", "label", "annotation")]
    marks = [m for m in members if m["part"] == "mark"]
    labels = [m for m in members if m["part"] == "label"]
    notes = [m for m in members if m["part"] == "annotation"]
    focus = {f for f in focus if f}
    beats, t = [], 0.0
    if frame:
        beats += _chart_beats(ci, "chart-frame", "fade", [(m["sel"], 0.0) for m in frame], S["frame"])
        t = S["frame"]                                    # no mark sets off before the frame has landed
    elif chart.get("print"):
        t = S["frame"]          # a drawn chart with no frame (a donut): its marks still wait while the title is read
    for m in marks:
        m["kind"] = _mark_kind(m)
    bars = [m for m in marks if m["kind"] == "bar"]
    horizontal, origins = _bar_origins(bars, frame) if bars else (False, {})
    if bars and all((m.get("geo") or {}).get("t") == "rect" for m in bars):     # a drawn chart says which way its bars grow
        horizontal = all(m["geo"].get("g") == "w" for m in bars)
        origins = {m["sel"]: (("right" if m["geo"]["w"] < 0 else "left") if horizontal else ("top" if m["geo"]["h"] > 0 else "bottom"))
                   for m in bars}
    if bars:   # bars in reading order (left to right; a horizontal chart top to bottom), whatever order they were written in
        # (in a stack, the segment nearest the edge the column stands on first: nothing grows in mid-air)
        ordered = iter(sorted(bars, key=lambda m: (round(m["box"]["y"] / 4), m["box"]["x"] if origins.get(m["sel"], "left") != "right" else -m["box"]["x"]) if horizontal
                              else (round(m["box"]["x"] / 4), -(m["box"]["y"] + m["box"]["h"]) if origins.get(m["sel"], "bottom") == "bottom" else m["box"]["y"])))
        marks = [next(ordered) if m["kind"] == "bar" else m for m in marks]
    by_sel = {m["sel"]: m for m in marks}
    lines = [m for m in marks if m["kind"] == "line"]
    for m in marks:    # a dot (and the fill under a line) rides with its line: the one its centre sits on, else the only line it touches
        if m["kind"] not in ("point", "area"):
            continue
        host = by_sel.get(m.get("on"))
        if not host or host["kind"] != "line":
            touching = [ln for ln in lines if _gap(m["box"], ln["box"]) <= 4]
            host = touching[-1] if touching else None
        m["host"] = host["sel"] if host else None
    # a value label belongs to the nearest compact mark (a bar, a dot, a segment) within reach, else to the nearest line
    for lb in labels:
        if lb.get("whole") or lb.get("of") in by_sel:   # the reader knows whose label it is (a figure in a donut's hole: the last segment's, below)
            continue
        compact = [(m, _gap(lb["box"], m["box"])) for m in marks if m["kind"] != "line"]
        compact = [(m, g) for m, g in compact if g <= 80]
        cands = compact or [(m, _gap(lb["box"], m["box"])) for m in marks]
        if cands:
            best = min(g for _, g in cands)
            lb["of"] = [m for m, g in cands if g <= best + 0.5][-1]["sel"]      # a tie (a donut's centre figure) goes to the last mark
    units = []         # story units: a bar, a line with its dots, a segment
    for m in marks:
        if m["kind"] in ("point", "area") and m.get("host"):
            continue
        units.append({"mark": m, "kind": m["kind"], "points": [p for p in marks if p.get("host") == m["sel"] and p["kind"] == "point"],
                      "areas": [a for a in marks if a.get("host") == m["sel"] and a["kind"] == "area"]})
    for u in units:
        own = {u["mark"]["sel"]} | {p["sel"] for p in u["points"]}
        tagged = [u["mark"]] + u["points"] + [lb for lb in labels if lb.get("of") in own]
        u["focus"] = any(x.get("focus") or x["sel"] in focus for x in tagged)
    units = [u for u in units if not u["focus"]] + [u for u in units if u["focus"]]     # the point lands last
    for lb in labels:
        if lb.get("whole") and units:                      # the whole chart's figure arrives as its last mark lands
            lb["of"] = units[-1]["mark"]["sel"]
    # A donut a chart library drew (every mark a filled sector): ONE pen goes round the ring (2026-12).
    # Segments that each swept on their own clock overlapped and showed as detached wedges; now the
    # ring's segments, in the pen's order, share one sweep at an even angular speed and each shows from
    # its own start angle as the pen reaches it. A focal segment still lands last, after a breath,
    # sweeping from its own start angle at the same speed.
    ring = []
    if len(units) >= 2 and all(u["kind"] == "segment" and (u["mark"].get("geo") or {}).get("t") == "sector" for u in units):
        ring = [u for u in units if not u["focus"]]
        cw = ring[0]["mark"]["geo"].get("cw", True) is not False if ring else True
        ring.sort(key=lambda u: float(u["mark"]["geo"]["a0"]) * (1 if cw else -1))
        if len(ring) < 2:
            ring = []
    start, timed = {}, {"bar": [], "line": [], "segment": [], "shape": [], "point": [], "area": []}
    ends = [t]
    if ring:
        geo_ = lambda u: u["mark"]["geo"]
        sg = 1 if cw else -1
        focal_units = [u for u in units if u["focus"]]
        pause = hold * CHART_FOCUS_PAUSE if focal_units else 0.0
        a_from = float(geo_(ring[0])["a0"])
        extent = (float(geo_(ring[-1])["a1"]) - a_from) * sg
        f_spans = [abs(float(geo_(u)["a1"]) - float(geo_(u)["a0"])) for u in focal_units]
        per_rad = max(0.05, CHART_MARKS_S * k - pause) / max(1e-6, extent + sum(f_spans))
        ring_dur = max(S["segment"] * 0.5, extent * per_rad)
        for u in ring:                                    # when the pen reaches the segment's start and its end
            a = (float(geo_(u)["a0"]) - a_from) * sg / max(1e-6, extent)
            b = (float(geo_(u)["a1"]) - a_from) * sg / max(1e-6, extent)
            s0, s1 = t + ring_dur * _ease_inv(ease, a), t + ring_dur * _ease_inv(ease, b)
            start[u["mark"]["sel"]] = (s0, max(0.05, s1 - s0), "segment")
            ends.append(s1)
        beats += _chart_beats(ci, "chart-mark", "sweep", [(u["mark"]["sel"], t) for u in ring], ring_dur, ring=True)
        tf = t + ring_dur + pause
        for u, sp in zip(focal_units, f_spans):
            fd = max(0.25 * k, sp * per_rad)
            start[u["mark"]["sel"]] = (tf, fd, "segment")
            beats += _chart_beats(ci, "chart-mark", "sweep", [(u["mark"]["sel"], tf)], fd)
            ends.append(tf + fd)
            tf += fd
        last_sel = (focal_units or ring)[-1]["mark"]["sel"]
        for lb in labels:                                 # the whole chart's figure lands with the segment that lands last
            if lb.get("whole"):
                lb["of"] = last_sel
        units = []                                        # (planned: nothing left for the generic clock below)
    n_bars = sum(1 for u in units if u["kind"] == "bar")
    bar_step = min(0.18 * k, 0.7 * k / max(1, n_bars - 1)) * gap_k
    gaps = [bar_step if (a["kind"] == "bar" and b["kind"] == "bar") else S[a["kind"]] * 0.65 * gap_k for a, b in zip(units, units[1:])]
    if units:
        first_focus = next((i for i, u in enumerate(units) if u["focus"]), None)
        pause = hold * CHART_FOCUS_PAUSE if first_focus else 0.0      # a breath before the point (not before a chart's only mark)
        room = max(0.0, CHART_MARKS_S * k - S[units[-1]["kind"]] - pause)
        if sum(gaps) > room:
            f = room / sum(gaps)
            gaps = [max(0.02, g * f) for g in gaps]
        if first_focus:
            gaps[first_focus - 1] += pause
    for i, u in enumerate(units):
        at = t + sum(gaps[:i])
        kind = u["kind"]
        start[u["mark"]["sel"]] = (at, S[kind], kind)
        timed[kind].append((u["mark"]["sel"], at))
        ends.append(at + S[kind])
        for a in u["areas"]:                              # the fill under a line comes up as the line is drawn
            start[a["sel"]] = (at, S[kind], "area")
            timed["area"].append((a["sel"], at))
        for p in u["points"]:                             # as the pen arrives
            pa = at + max(0.0, S[kind] - 0.1 * k)
            start[p["sel"]] = (pa, S["point"], "point")
            timed["point"].append((p["sel"], pa))
            ends.append(pa + S["point"])
    for kind, group in timed.items():
        if not group:
            continue
        # a line, and the fill under it, is drawn along x, left to right in time (`by: "x"`, the runtime's
        # traceAlongX), not along its path length: a surge draws fast, a flat stretch slowly (2026-12 default)
        effect = "grow-bar" if kind == "bar" else ("trace" if kind in ("line", "area") else ("sweep" if kind == "segment" else "fade"))
        for b in _chart_beats(ci, "chart-mark", effect, group, S["line"] if kind == "area" else S[kind], **({"by": "x"} if kind in ("line", "area") else {})):
            if kind == "bar":                             # the edge each bar stands on, when it is not the bottom
                edges = [origins.get(s_, "bottom") for s_ in _sels(b)]
                if set(edges) != {"bottom"}:
                    b["origin"] = edges[0] if len(set(edges)) == 1 else edges
            beats.append(b)
    # each value label as its mark lands (after it, never counting with it)
    lag = {"bar": 0.7, "point": 0.5, "segment": 0.6, "shape": 0.5}
    lab = {"still": [], "up": [], "left": []}
    for lb in labels:
        at0, dur0, kind = start.get(lb.get("of"), (t, 0.0, None))
        at = at0 + (max(0.0, dur0 - 0.1 * k) if kind == "line" else dur0 * lag.get(kind, 0.0))
        way = ("left" if horizontal else "up") if (kind == "bar" and rise) else "still"      # a bar's label follows the bar's last pixels
        lab[way].append((lb["sel"], at))
        ends.append(at + S["label"])
    for way, group in lab.items():
        if group:
            effect = "fade" if way == "still" else "fade-up"
            beats += _chart_beats(ci, "chart-label", effect, group, S["label"], **({} if way == "still" else {"dist": 8, "dir": way}))
    end = max(ends)
    if notes:          # the annotation: after the marks and a hold; its strokes are drawn, its words follow the pen
        tn = end + (hold if (marks or labels) else 0.0)
        pen = [m for m in notes if m.get("stroked") and not m.get("filled") and m.get("tag") != "text"]
        rest = [m for m in notes if m not in pen]
        if pen:
            beats += _chart_beats(ci, "chart-note", "trace", [(m["sel"], tn) for m in pen], S["note"])
            end = tn + S["note"]
        if rest:
            ta = tn + (S["note"] * 0.6 if pen else 0.0)
            beats += _chart_beats(ci, "chart-note", "fade", [(m["sel"], ta) for m in rest], S["note-text"])
            end = max(end, ta + S["note-text"])
    # what the runtime grows or sweeps a drawn mark from: a bar's corner radii (its box and the edge it
    # stands on, `origin`, it has already), a segment's centre, radius and angles — one per member,
    # or one for the beat when the members share it
    geo = {}
    for m in marks:
        g = m.get("geo") or {}
        if g.get("t") == "rect":
            geo[m["sel"]] = {"t": "rect", "r": g.get("r", 0)}
        elif g.get("t") == "sector":
            geo[m["sel"]] = {"t": "sector", **{k_: round(float(g[k_]), 2 if k_ in ("cx", "cy", "r") else 4) for k_ in ("cx", "cy", "r", "a0", "a1")}, "cw": g.get("cw", True) is not False}
    for b in beats:
        if b["role"] == "chart-mark" and b["effect"] in ("grow-bar", "sweep") and any(s_ in geo for s_ in _sels(b)):
            gs = [geo.get(s_) for s_ in _sels(b)]
            b["geo"] = gs[0] if all(g_ == gs[0] for g_ in gs) else gs
    texts = {m["sel"]: m.get("text") for m in members if m.get("text")}
    for b in beats:
        tx = " | ".join(texts[s_] for s_ in _sels(b) if texts.get(s_))
        if tx:
            b["text"] = tx[:80]
    return beats, round(end, 3)


CHART_FIT_MIN = 0.75     # a chart's clock is fitted into the slide's budget down to 75 % of itself (frame 0.3 s, bars 0.34 s, marks 0.75 s)


def place_charts(beats, charts, lang, t0, budget_ms, emph_sel=None, emphasis=None, rise=True):
    """Put every marked chart's beats on the slide's timeline → (beats, budget_ms, total s, over_ms).
    The chart's frame sets off with the last beat of the title tier (the frame is the slide's
    structure: it is in place while the title is being read, and the hook stays the title's); the
    chart then runs on its own clock. The slide's point (an emphasis beat, or the focal element
    arriving last) still comes after everything else has landed.
    The budget rule for chart slides (2026-12): the chart's clock is fitted into the slide's own
    budget — its holds first, then the gaps between its marks (H5), then shortened as a whole, down
    to CHART_FIT_MIN of itself — and only what the shortest clock
    still cannot fit grows the budget; that excess is returned (`over_ms`, written to the plan as
    `chart_over_ms` and shown in the summary), never added in silence."""
    k, hold = lang["baseMs"] / 400.0, lang["holdMs"] / 1000.0
    tier = [b for b in beats if b["role"] in ("eyebrow", "title", "subtitle")]
    last = max(tier, key=lambda b: b["at"]) if tier else None
    start = last["at"] if last else t0
    points = [b for b in beats if b["role"] == "emphasis" or (emphasis == "last" and emph_sel and b["sel"] == emph_sel)]
    after = (hold + max(_span(b) for b in points)) if points else 0.0      # the point still to come after the chart
    room_end = budget_ms / 1000.0 - after
    out, end, n = list(beats), 0.0, 0
    for c in sorted(charts, key=lambda c: (round((c.get("box") or {}).get("y", 0) / 24.0), (c.get("box") or {}).get("x", 0))):
        f, g, h = 1.0, 1.0, hold
        pc = lambda f_, g_, h_: plan_chart(c, k * f_, h_, focus=(emph_sel,), rise=rise, ease=lang["ease"], gap_k=g_)
        over = lambda e_: start + e_ > room_end + 1e-6
        cb, c_end = pc(f, g, h)
        # (H5) over the budget: the holds give first (the stillness before the annotation and the focal
        # mark, down to the 0.3 s floor), then the gaps between the marks' starts (down to half); the
        # moves themselves are shortened only after that, as a whole, down to CHART_FIT_MIN
        if over(c_end) and h > HOLD_POINT_S[0]:
            h = max(HOLD_POINT_S[0], h - (start + c_end - room_end))
            cb, c_end = pc(f, g, h)
        if over(c_end):
            lo, hi = FLEX_GAP_MIN, 1.0
            if over(pc(f, lo, h)[1]):
                g = lo
            else:
                for _ in range(20):
                    mid = (lo + hi) / 2
                    lo, hi = (lo, mid) if over(pc(f, mid, h)[1]) else (mid, hi)
                g = lo
            cb, c_end = pc(f, g, h)
        for _ in range(3):                                # (the hold before an annotation is not scaled: settle in a few rounds)
            if start + c_end <= room_end + 1e-6 or f <= CHART_FIT_MIN + 1e-6 or c_end <= 0:
                break
            f = max(CHART_FIT_MIN, f * max(0.0, room_end - start) / c_end)
            cb, c_end = pc(f, g, h)
        for b in cb:
            n += 1
            b["id"] = f"c{n}"
            b["at"] = round(b["at"] + start, 3)
        out += cb
        end = max(end, start + c_end)
        start += 0.15 * k                                 # a second chart follows the first by a step
    if n:
        for b in points:
            if b["at"] < end + hold:
                b["at"] = round(end + hold, 3)
    tot = max((b["at"] + _span(b) for b in out), default=0.0)
    need = int(math.ceil(tot * 1000))
    return out, max(budget_ms, need), tot, max(0, need - budget_ms)


def chart_findings(spec):
    """What a chart's plan may not do, whoever wrote it (pure: no browser): a mark or a value label
    setting off before the chart's frame has landed; an annotation before its marks have. A
    director scene replaces the chart's plan and is not judged here."""
    out = []
    if spec.get("scene"):
        return out
    by = {}
    for b in spec.get("beats") or []:
        if b.get("role") in CHART_ROLES:
            by.setdefault(int(b.get("chart") or 0), []).append(b)
    end = lambda b: float(b.get("at") or 0) + float(b.get("dur") or 0) + float(b.get("stagger") or 0) * max(0, int(b.get("n") or 1) - 1)
    for ci, bs in sorted(by.items()):
        frame_end = max((end(b) for b in bs if b["role"] == "chart-frame"), default=None)
        data = [b for b in bs if b["role"] in ("chart-mark", "chart-label")]
        if frame_end is not None:
            for b in data:
                if float(b.get("at") or 0) < frame_end - 0.005:
                    out.append(f"chart {ci + 1}: {b.get('id')} ({b['role']}:{b.get('effect')}) sets off at {float(b.get('at') or 0):.2f} s, before the frame "
                               f"has landed ({frame_end:.2f} s) — a chart arrives frame first, then its marks")
        data_end = max((end(b) for b in data), default=None)
        if data_end is not None:
            for b in bs:
                if b["role"] == "chart-note" and float(b.get("at") or 0) < data_end - 0.005:
                    out.append(f"chart {ci + 1}: {b.get('id')} (the annotation) sets off at {float(b.get('at') or 0):.2f} s, before the marks have landed "
                               f"({data_end:.2f} s) — the annotation comes last")
    return out


# ── an element that travels across the cut (2026-12) ─────────────────────────────────────────
# `data-carry="<id>"` on an element of slide N and on an element of slide N+1 marks a pair: the
# thing stays on screen through the cut and moves from its place on N to its place on N+1. Both
# rests are measured here, at plan time, on the static slides; the runtime only gets the
# difference (motion.js: a stand-in travels, never the element; viewer.js: the `carry` cut).
#
# A text element is aligned on its first line box (a Range rectangle: the glyphs' own box, which
# does not move with line-height), anything else on its border box. A pair must pass every rule
# below; a pair that fails one is REFUSED — the cut stays the deck's own, and the refusal is
# reported with its reason (never dropped in silence). Measured in the spike (2026-12): a text
# pair whose font size differs cannot be carried without scaling text or blanking the screen,
# so it is refused whatever the mark says.
CARRY_REASONS = {
    "duplicate": "the id is marked more than once on one slide",
    "kind": "text on one slide, not on the other",
    "words": "not the same words on both slides",
    "font-size": "the font size differs (text is never scaled)",
    "font": "the typeface differs (family, weight, style or letter-spacing)",
    "wrap": "the text wraps differently on the two slides",
    "box-size": "the box is not the same size on both slides, and on one of them it is a line of text (no box painted, nothing drawn): "
                "text is never resized — an image, a shape, a chart frame or a card may change size",
    "transform": "a rotated or scaled ancestor",
    "hidden": "not visible on the resting slide",
    "still": "it rests in the same place on both slides: nothing to move (no longer raised: such a pair is a hold, 2026-12)",
    "cap": "more than one carried element in one cut",
    "alone": "no partner on a neighbouring slide",
    "off": "motion is off on one of the two slides",
    "morph": "a morph-box needs a box that paints (a fill, a border) on both slides: text alone is never resized",
    "ground": "it sits on a different ground on the two slides (what is painted behind it differs): the dissolve shows the "
              "ground change through it — put it on the same ground on both, or give it an opaque chip of its own",
    "svg": "a part of an SVG drawing: its stand-in is laid out in HTML, where an SVG <text> or shape does not paint — "
           "mark an HTML element (a label set over the drawing, or the whole <svg>)",
}
CARRY_LAND_S = 0.55      # motion.js MOVE_S: the stand-in is at rest this long after the build starts (a move of ≤ 100 px; H4 scales it)
# Duration scales with distance (2026-12, H4; LottieFiles' motion rule): a move of 100 px takes its
# base time, 200 px 1.3×, 400 px 1.6×, linear between, clamped outside. A long trip no longer looks
# rushed beside a short one at the same duration. For travel legs and carried elements (a carried
# element capped by CARRY_MOVE_MAX_S, below), never for an entrance (an arrival's distance is a
# gesture's, not a trip's). The plan writes the scaled times (`legS`, `moveS`); motion.js reads them.
DIST_SCALE = ((100.0, 1.0), (200.0, 1.3), (400.0, 1.6))


def distance_scale(px):
    """The duration factor for a move of `px` slide pixels (H4)."""
    px = abs(float(px or 0))
    if px <= DIST_SCALE[0][0]:
        return DIST_SCALE[0][1]
    for (a, fa), (b, fb) in zip(DIST_SCALE, DIST_SCALE[1:]):
        if px <= b:
            return fa + (fb - fa) * (px - a) / (b - a)
    return DIST_SCALE[-1][1]


# A carried element is at rest by CARRY_SETTLE_S after the key press (2026-12-19): the motion
# critic's rubric and the harness (CARRIED ELEMENT LATE) hold it there. Scaled by H4 a 686 px trip
# took 0.88 s and settled at 1.05 s (a house-pack deck: the pair was dropped, no setting could
# shorten it). The cut runs CARRY_CUT_S first (viewer.js DEFAULT_MS.carry), so a carried move never
# takes longer than CARRY_SETTLE_S - CARRY_CUT_S: a long trip is faster, never later. H4 keeps
# scaling travel legs inside a slide, which have no cut to fit.
CARRY_SETTLE_S = 0.75
CARRY_CUT_S = 0.2
CARRY_MOVE_MAX_S = round(CARRY_SETTLE_S - CARRY_CUT_S, 3)


def carry_move_s(dx, dy):
    """How long a carried element travels across the cut: MOVE_S scaled by its distance (H4),
    capped at CARRY_MOVE_MAX_S so that it is at rest by CARRY_SETTLE_S after the key press."""
    return round(min(CARRY_LAND_S * distance_scale(math.hypot(dx, dy)), CARRY_MOVE_MAX_S), 3)
CARRY_MAX = 1            # carried elements per cut: one thing travels, the eye follows one thing
CARRY_STILL_PX = 4       # a pair closer than this is `same` (it never leaves the screen), not a move
CARRY_SIZE_PX = 1.0      # box / line-box sizes must agree within this
CARRY_FONT_PX = 0.25     # font sizes must agree within this
CARRY_JS = r"""
() => {
  const root = document.getElementById('slide'); if (!root) return [];
  const rb = root.getBoundingClientRect(), k = rb.width / (root.offsetWidth || 1920) || 1;
  const path = el => { const p = []; let n = el; while (n && n !== root) { p.unshift([].indexOf.call(n.parentElement.children, n) + 1); n = n.parentElement; } return p; };
  const rel = q => ({ x: (q.left - rb.left) / k, y: (q.top - rb.top) / k, w: q.width / k, h: q.height / k });
  const alpha = c => { const m = /rgba?\(([^)]+)\)/.exec(c || ''); if (!m) return 0; const p = m[1].split(',').map(parseFloat); return p.length > 3 ? p[3] : 1; };
  // its own ground (2026-12-19): an opaque fill of the element or of a part of it (a CSS background, an SVG
  // rect / path) that covers its whole border box — a chip. Then what lies behind it never shows through it.
  const ownGround = el => { const b = el.getBoundingClientRect();
    return [el, ...el.querySelectorAll('*')].some(n => { const c = getComputedStyle(n); if (parseFloat(c.opacity) < 0.98) return false;
      if (n instanceof SVGElement) { if (!/^(rect|path|circle|ellipse|polygon)$/i.test(n.tagName) || alpha(c.fill) < 0.98 || parseFloat(c.fillOpacity) < 0.98) return false; }
      else if (alpha(c.backgroundColor) < 0.98) return false;
      const r = n.getBoundingClientRect(); return r.left <= b.left + 0.5 && r.top <= b.top + 0.5 && r.right >= b.right - 0.5 && r.bottom >= b.bottom - 0.5; }); };
  return [...root.querySelectorAll('[data-carry]')].map(el => {
    const tn = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let t;
    while ((t = w.nextNode())) if (t.textContent.trim() && !/^(SCRIPT|STYLE)$/.test(t.parentNode.tagName)) tn.push(t);
    let tb = null, lines = 0;
    if (tn.length) { const rg = document.createRange(); rg.setStartBefore(tn[0]); rg.setEndAfter(tn[tn.length - 1]);
      const rs = [...rg.getClientRects()].filter(q => q.width > 1 && q.height > 1);
      if (rs.length) { tb = rel(rs[0]); lines = new Set(rs.map(q => Math.round(q.top / 4))).size; } }
    const cs = getComputedStyle(el);
    // everything between the element and #slide: a scale or a rotation there, and how much of it shows
    let m = new DOMMatrix(), n = el, op = 1, shown = cs.visibility !== 'hidden';
    while (n && n !== root) { const c = getComputedStyle(n); if (c.transform && c.transform !== 'none') m = new DOMMatrix(c.transform).multiply(m);
      op *= parseFloat(c.opacity); if (c.display === 'none') shown = false; n = n.parentElement; }
    const paints = alpha(cs.backgroundColor) > 0.02 || (cs.backgroundImage && cs.backgroundImage !== 'none' && cs.webkitBackgroundClip !== 'text' && cs.backgroundClip !== 'text') ||
                   ['Top', 'Right', 'Bottom', 'Left'].some(s => parseFloat(cs['border' + s + 'Width']) > 0 && cs['border' + s + 'Style'] !== 'none') || (cs.boxShadow && cs.boxShadow !== 'none');
    return { id: el.getAttribute('data-carry'), path: path(el), tag: el.tagName.toLowerCase(), hasText: tn.length > 0, lines,
             text: el.textContent.replace(/\s+/g, ' ').trim().slice(0, 400), box: rel(el.getBoundingClientRect()), textBox: tb,
             fontPx: parseFloat(cs.fontSize) || 0, font: [cs.fontFamily, cs.fontWeight, cs.fontStyle, cs.letterSpacing].join('|'),
             lineHeight: cs.lineHeight, color: cs.color, paints: !!paints, inline: cs.display === 'inline',
             morph: el.hasAttribute('data-carry-morph'), bg: cs.backgroundColor, radius: (v => /%/.test(v) ? parseFloat(v) / 100 * Math.min(el.getBoundingClientRect().width / k, el.getBoundingClientRect().height / k) : parseFloat(v) || 0)(cs.borderTopLeftRadius || '0'),
             scale: [Math.hypot(m.a, m.b), Math.hypot(m.c, m.d)], rot: Math.atan2(m.b, m.a), shown: shown && op >= 0.05, own: ownGround(el),
             svg: el instanceof SVGElement && el.tagName.toLowerCase() !== 'svg',
             graphic: /^(img|svg|canvas|video|picture)$/i.test(el.tagName) || !!el.querySelector('img, svg, canvas, video, picture') };
  });
}
"""


def _carry_path_sel(path):
    return "#slide" + "".join(f" > :nth-child({int(i)})" for i in path)


# The ground of a carried element (2026-12-19): what the slide paints behind it, read with the
# element (and everything inside it) hidden, inside its border box padded by GROUND_PAD px — the
# region motion_harness.py compares at the swap. A house-pack deck's "Cutover gate" label sat on a
# blue wash on one slide and on white on the next: the harness found CARRIED ELEMENT POPS (MAE 9.7)
# at motion time, after the slides were built. A pair whose grounds differ by GROUND_MAE (0–255,
# luminance) or more is refused as `ground` — unless both sides paint an opaque chip of their own
# over the whole box (CARRY_JS `own`): then nothing behind it shows. `choreograph.py --carry-check`
# runs the same measurement while the slides are designed, so a mismatch is named before design ends.
GROUND_PAD = 2
GROUND_MAE = 0.5          # motion_harness.SWAP_MAE: the pixels at the swap may differ by less than this
GROUND_HIDE_JS = r"""
(id) => { const root = document.getElementById('slide'); if (!root) return null;
  const el = [...root.querySelectorAll('[data-carry]')].find(e => e.getAttribute('data-carry') === id); if (!el) return null;
  let st = document.getElementById('__carry_ground');
  if (!st) { st = document.createElement('style'); st.id = '__carry_ground'; document.head.appendChild(st); }
  el.setAttribute('data-carry-ground', '');
  st.textContent = '[data-carry-ground], [data-carry-ground] * { visibility: hidden !important; }';
  const b = el.getBoundingClientRect(); let t = null;
  const tn = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let x;
  while ((x = w.nextNode())) if (x.textContent.trim()) tn.push(x);
  if (tn.length) { const rg = document.createRange(); rg.setStartBefore(tn[0]); rg.setEndAfter(tn[tn.length - 1]);
    const rs = [...rg.getClientRects()].filter(q => q.width > 1 && q.height > 1); if (rs.length) t = [rs[0].left, rs[0].top, rs[0].width, rs[0].height]; }
  return { box: [b.left, b.top, b.width, b.height], text: t }; }
"""
GROUND_SHOW_JS = r"""
() => { const st = document.getElementById('__carry_ground'); if (st) st.remove();
  document.querySelectorAll('[data-carry-ground]').forEach(e => e.removeAttribute('data-carry-ground')); }
"""


def carry_grounds(page, els):
    """Add each carried element's ground to its CARRY_JS record: {"img" (PIL RGB, the border box
    padded by GROUND_PAD, the element hidden), "origin" (the crop's corner), "box" / "text"
    (viewport px: the border box, the first line box)}. Best effort: an element that cannot be
    shot keeps no ground, and its pair skips the check."""
    import io
    try:
        from PIL import Image
    except ImportError:
        return els
    vs = page.viewport_size or {}
    vw, vh = vs.get("width", 1920), vs.get("height", 1080)
    for e in els or []:
        try:
            r = page.evaluate(GROUND_HIDE_JS, e["id"])
            if not r:
                continue
            x, y, w, h = r["box"]
            x0, y0 = max(0, math.floor(x) - GROUND_PAD), max(0, math.floor(y) - GROUND_PAD)
            x1, y1 = min(vw, math.ceil(x + w) + GROUND_PAD), min(vh, math.ceil(y + h) + GROUND_PAD)
            if x1 - x0 < 1 or y1 - y0 < 1:
                continue
            png = page.screenshot(clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
            e["ground"] = {"img": Image.open(io.BytesIO(png)).convert("RGB"), "origin": [x0, y0], "box": r["box"], "text": r.get("text")}
        except Exception:
            continue
        finally:
            try:
                page.evaluate(GROUND_SHOW_JS)
            except Exception:
                pass
    return els


def ground_diff(a, c):
    """(MAE 0–255 in luminance, mean colour on the slide before, mean colour here) of the two grounds
    of a pair, or None when either was not measured. The whole padded border boxes when the two are
    the same size; else (a text pair laid in boxes of other widths) the first line boxes, padded."""
    ga, gc = (a or {}).get("ground"), (c or {}).get("ground")
    if not ga or not gc or ga.get("img") is None or gc.get("img") is None:
        return None
    from PIL import ImageChops, ImageStat
    ia, ic = ga["img"], gc["img"]
    same = abs(ga["box"][2] - gc["box"][2]) <= CARRY_SIZE_PX and abs(ga["box"][3] - gc["box"][3]) <= CARRY_SIZE_PX
    if not same and ga.get("text") and gc.get("text"):
        def cut(g):
            t, o = g["text"], g["origin"]
            x0, y0 = max(0, math.floor(t[0]) - GROUND_PAD - o[0]), max(0, math.floor(t[1]) - GROUND_PAD - o[1])
            return g["img"].crop((x0, y0, min(g["img"].width, x0 + math.ceil(t[2]) + 2 * GROUND_PAD),
                                  min(g["img"].height, y0 + math.ceil(t[3]) + 2 * GROUND_PAD)))
        ia, ic = cut(ga), cut(gc)
    w, h = min(ia.width, ic.width), min(ia.height, ic.height)
    if w < 1 or h < 1:
        return None
    ia, ic = ia.crop((0, 0, w, h)), ic.crop((0, 0, w, h))
    hist = ImageChops.difference(ia.convert("L"), ic.convert("L")).histogram()
    n = float(sum(hist)) or 1.0
    mae = round(sum(i * v for i, v in enumerate(hist)) / n, 3)
    rgb = lambda im: "rgb(" + ", ".join(str(round(v)) for v in ImageStat.Stat(im).mean[:3]) + ")"
    return mae, rgb(ia), rgb(ic)


def _resizable(e):
    """May this carried element change size across the cut (A9)? Anything but a text element: no
    words at all (an image, a shape), a box that paints (a card, a chip), or one that draws (an
    <img>, an <svg>, a canvas: a chart frame). Its words, if any, are laid out at each size, never scaled."""
    return not e.get("hasText") or bool(e.get("paints")) or bool(e.get("graphic"))


def carry_moves(prev_els, cur_els, morph=()):
    """Pairs of [data-carry] elements across two adjacent slides.

    A pair marked `data-carry-morph` (on either side), or whose id is in `morph` (a director scene
    asked `morph-box` with `carry`), is a MORPH (2026-12, H8): its box may change size. Both sides
    must paint a box (CARRY_REASONS["morph"]); the words, the type and the wrap may differ (the
    content of each side is laid out at its own size and wiped in, never resized). Its move aligns
    the border boxes and carries "morph": {"a", "b" ([x, y, w, h] on the slide left and here), "r"
    (corner radii), "bg" (the two fills, read from the elements — the pack's own colours)}.

    An unmarked pair whose box changes size and that is no text element on either side (_resizable:
    an image, a shape, a chart frame, a card) is a RESIZE (2026-12-20, A9): the same "morph" record
    with "cross": true, plus "moveS" (capped like any carried move) and "size". Its two layouts
    cross-fade inside the box while it travels (motion.js addCrossTraveller); nothing is scaled.

    → (here, there, refused, notes). `here` is the move table of the incoming slide, `there` its
    mirror for the outgoing one (what it keeps on stage when it is left, and how the element
    arrives on the way back). A move: {"id", "sel" (child-index path), "text", "dx", "dy" (where
    the element comes FROM relative to its rest here, in whole slide px taken from the painted
    positions), "from" / "rest" (the two rests of its alignment box, unrounded: the runtime snaps
    the offset to device pixels on a scaled viewport)}. `refused` is [{"id", "reason" (a key of
    CARRY_REASONS), "detail"}]; a refused pair is not in the tables. Pure: no browser."""
    here, there, refused, notes = [], [], [], []
    prev_els, cur_els = list(prev_els or []), list(cur_els or [])

    def no(i, reason, detail=""):
        refused.append({"id": i, "reason": reason, "detail": detail})

    for i in sorted({e["id"] for e in cur_els} & {e["id"] for e in prev_els}):
        pa, ca = [e for e in prev_els if e["id"] == i], [e for e in cur_els if e["id"] == i]
        if len(pa) != 1 or len(ca) != 1:
            no(i, "duplicate", f"{len(pa)} on the slide before, {len(ca)} on this one"); continue
        a, c = pa[0], ca[0]
        if not (a.get("shown", True) and c.get("shown", True)):
            no(i, "hidden"); continue
        if a.get("svg") or c.get("svg"):
            no(i, "svg", f"<{'text' if (a.get('hasText') or c.get('hasText')) else 'shape'}> inside an <svg> on {'both slides' if a.get('svg') and c.get('svg') else ('the slide before' if a.get('svg') else 'this slide')}"); continue
        if a.get("morph") or c.get("morph") or i in (morph or ()):
            if len(here) >= CARRY_MAX:
                no(i, "cap", f"`{here[0]['id']}` travels in this cut"); continue
            if any(abs(s - 1) > 0.002 for e in (a, c) for s in e.get("scale") or (1, 1)) or any(abs(e.get("rot") or 0) > 0.002 for e in (a, c)):
                no(i, "transform"); continue
            if not (a.get("paints") and c.get("paints")):
                no(i, "morph", f"paints: {bool(a.get('paints'))} on the slide before, {bool(c.get('paints'))} here"); continue
            ba, bc = a["box"], c["box"]
            px = lambda v: math.floor(v + 0.5)
            dx, dy = float(px(ba["x"]) - px(bc["x"])), float(px(ba["y"]) - px(bc["y"]))
            box = lambda b: [round(b["x"], 3), round(b["y"], 3), round(b["w"], 3), round(b["h"], 3)]
            mo = {"a": box(ba), "b": box(bc), "r": [round(float(a.get("radius") or 0), 3), round(float(c.get("radius") or 0), 3)], "bg": [a.get("bg") or "", c.get("bg") or ""]}
            mi = {"a": mo["b"], "b": mo["a"], "r": mo["r"][::-1], "bg": mo["bg"][::-1]}
            here.append({"id": i, "sel": list(c["path"]), "text": False, "dx": dx, "dy": dy, "from": mo["a"][:2], "rest": mo["b"][:2], "morph": mo})
            there.append({"id": i, "sel": list(a["path"]), "text": False, "dx": -dx, "dy": -dy, "from": mo["b"][:2], "rest": mo["a"][:2], "morph": mi})
            notes.append(f"`{i}` morphs {ba['w']:.0f}×{ba['h']:.0f} → {bc['w']:.0f}×{bc['h']:.0f} and travels {math.hypot(dx, dy):.0f} px "
                         f"(Δ {dx:g}, {dy:g}; border box; the box resizes by clip, its content is wiped in at its own size)")
            continue
        # A box that changes size across the cut (2026-12-20, A9; Keynote's Magic Move): an image, a
        # shape, a chart frame, a card — anything that is not a line of text. No mark is needed. The
        # traveller is the morph box (a clip-path inset and its layout position, never a scale) that
        # holds the element laid out at each side's own size: the one being left (a copy the slide
        # being left hands over at the cut) fades out, the one arriving fades in. A text element
        # (words that paint no box and draw nothing) still goes through the text rules below: a
        # different font size is refused (`font-size`), whatever the mark says.
        ba, bc = a["box"], c["box"]
        if (abs(ba["w"] - bc["w"]) > CARRY_SIZE_PX or abs(ba["h"] - bc["h"]) > CARRY_SIZE_PX) and _resizable(a) and _resizable(c):
            if any(abs(s - 1) > 0.002 for e in (a, c) for s in e.get("scale") or (1, 1)) or any(abs(e.get("rot") or 0) > 0.002 for e in (a, c)):
                no(i, "transform"); continue
            gd = None if (a.get("own") and c.get("own")) else ground_diff(a, c)
            if gd and gd[0] >= GROUND_MAE:
                no(i, "ground", f"{gd[1]} behind it on the slide before, {gd[2]} here (MAE {gd[0]:g})"); continue
            if len(here) >= CARRY_MAX:
                no(i, "cap", f"`{here[0]['id']}` travels in this cut"); continue
            px = lambda v: math.floor(v + 0.5)
            dx, dy = float(px(ba["x"]) - px(bc["x"])), float(px(ba["y"]) - px(bc["y"]))
            box = lambda b: [round(b["x"], 3), round(b["y"], 3), round(b["w"], 3), round(b["h"], 3)]
            mo = {"a": box(ba), "b": box(bc), "r": [round(float(a.get("radius") or 0), 3), round(float(c.get("radius") or 0), 3)],
                  "bg": [a.get("bg") or "", c.get("bg") or ""], "cross": True}
            mi = {"a": mo["b"], "b": mo["a"], "r": mo["r"][::-1], "bg": mo["bg"][::-1], "cross": True}
            ms_ = carry_move_s(dx, dy)
            here.append({"id": i, "sel": list(c["path"]), "text": False, "dx": dx, "dy": dy, "from": mo["a"][:2], "rest": mo["b"][:2], "morph": mo,
                         "size": [round(bc["w"], 1), round(bc["h"], 1)], "moveS": ms_})
            there.append({"id": i, "sel": list(a["path"]), "text": False, "dx": -dx, "dy": -dy, "from": mo["b"][:2], "rest": mo["a"][:2], "morph": mi,
                          "size": [round(ba["w"], 1), round(ba["h"], 1)], "moveS": ms_})
            notes.append(f"`{i}` resizes {ba['w']:.0f}×{ba['h']:.0f} → {bc['w']:.0f}×{bc['h']:.0f} and travels {math.hypot(dx, dy):.0f} px "
                         f"(Δ {dx:g}, {dy:g}; border box; the box resizes by clip, its two layouts cross-fade, nothing is scaled; at rest in {ms_:g} s)")
            continue
        if bool(a["hasText"]) != bool(c["hasText"]):
            no(i, "kind"); continue
        text = bool(a["hasText"])
        if any(abs(s - 1) > 0.002 for e in (a, c) for s in e.get("scale") or (1, 1)) or any(abs(e.get("rot") or 0) > 0.002 for e in (a, c)):
            no(i, "transform"); continue
        if text:
            if a["text"] != c["text"]:
                no(i, "words", f"“{a['text'][:30]}” → “{c['text'][:30]}”"); continue
            if abs(a["fontPx"] - c["fontPx"]) > CARRY_FONT_PX:
                no(i, "font-size", f"{a['fontPx']:g} → {c['fontPx']:g} px"); continue
            if a.get("font") != c.get("font"):
                no(i, "font", f"{a.get('font')} → {c.get('font')}"); continue
            ta, tc = a.get("textBox"), c.get("textBox")
            if not ta or not tc:
                no(i, "hidden", "no line of text to measure"); continue
            if (a.get("lines") or 1) > 1 and (a.get("inline") or c.get("inline")):
                no(i, "wrap", "an inline run over several lines cannot be lifted out of its paragraph: mark the block"); continue
            if (a.get("lines") or 1) != (c.get("lines") or 1) or abs(ta["w"] - tc["w"]) > CARRY_SIZE_PX or abs(ta["h"] - tc["h"]) > CARRY_SIZE_PX:
                no(i, "wrap", f"{a.get('lines') or 1} line(s), first {ta['w']:.0f}×{ta['h']:.0f} → {c.get('lines') or 1} line(s), first {tc['w']:.0f}×{tc['h']:.0f}"); continue
        if not text or a.get("paints") or c.get("paints"):
            # a shape, or text that paints a box of its own (a pill, a tile): the box travels too
            if abs(a["box"]["w"] - c["box"]["w"]) > CARRY_SIZE_PX or abs(a["box"]["h"] - c["box"]["h"]) > CARRY_SIZE_PX:
                no(i, "box-size", f"{a['box']['w']:.0f}×{a['box']['h']:.0f} → {c['box']['w']:.0f}×{c['box']['h']:.0f}"); continue
            if text and (abs((ta["x"] - a["box"]["x"]) - (tc["x"] - c["box"]["x"])) > CARRY_SIZE_PX or abs((ta["y"] - a["box"]["y"]) - (tc["y"] - c["box"]["y"])) > CARRY_SIZE_PX):
                no(i, "box-size", "the text sits elsewhere inside its box"); continue
        ra, rc = (a["textBox"], c["textBox"]) if text else (a["box"], c["box"])
        # whole pixels, from the PAINTED positions: a box laid out at x = 709.66 is painted at 710, and a
        # stand-in started 629.656 px off its rest is resampled (measured: MAE 3.9 inside its box at the swap)
        px = lambda v: math.floor(v + 0.5)          # (the browser's rounding, not Python's round-half-to-even)
        dx, dy = float(px(ra["x"]) - px(rc["x"])), float(px(ra["y"]) - px(rc["y"]))
        # A pair in the same place at the same size (2026-12, A12) is a HOLD: the element stays on
        # screen, unmoved, through the cut while the rest of the slide changes underneath it — the
        # same carry cut with a move of (at most CARRY_STILL_PX, in whole pixels) nothing. Until then
        # it was refused as `still` ("nothing to move"): the redirect's accent bar 7 → 8 could not
        # stay. A size change of a text element is still refused above (box-size, font-size, wrap); one
        # of an image, a shape, a chart frame or a card is a resize (A9, above).
        hold = abs(dx) <= CARRY_STILL_PX and abs(dy) <= CARRY_STILL_PX
        gd = None if (a.get("own") and c.get("own")) else ground_diff(a, c)
        if gd and gd[0] >= GROUND_MAE:
            no(i, "ground", f"{gd[1]} behind it on the slide before, {gd[2]} here (MAE {gd[0]:g})"); continue
        if len(here) >= CARRY_MAX:
            no(i, "cap", f"`{here[0]['id']}` travels in this cut"); continue
        pa_, pc_ = [round(ra["x"], 3), round(ra["y"], 3)], [round(rc["x"], 3), round(rc["y"], 3)]
        hk = {"hold": True} if hold else {}
        # the element's painted size, for the join test on the cut (story_score.py: at least ⅙ of the frame)
        hk["size"] = [round(c["box"]["w"], 1), round(c["box"]["h"], 1)]
        ms_ = {"moveS": carry_move_s(dx, dy)}      # (H4, capped 2026-12-19) at rest by CARRY_SETTLE_S whatever the distance
        here.append(dict({"id": i, "sel": list(c["path"]), "text": text, "dx": dx, "dy": dy, "from": pa_, "rest": pc_}, **hk, **ms_))
        there.append(dict({"id": i, "sel": list(a["path"]), "text": text, "dx": -dx, "dy": -dy, "from": pc_, "rest": pa_}, **hk, **ms_))
        if hold:
            notes.append(f"`{i}` holds its place through the cut (Δ {dx:g}, {dy:g} px; {'first line box' if text else 'border box'}"
                         + (f", {a['fontPx']:g} px type)" if text else f", {a['box']['w']:.0f}×{a['box']['h']:.0f})"))
            continue
        notes.append(f"`{i}` travels {math.hypot(dx, dy):.0f} px (Δ {dx:g}, {dy:g}; {'first line box' if text else 'border box'}"
                     + (f", {a['fontPx']:g} px type" if text else f", {a['box']['w']:.0f}×{a['box']['h']:.0f}")
                     + (f"; colour {a.get('color')} → {c.get('color')}: it dissolves on the way" if text and a.get("color") != c.get("color") else "") + ")")
    return here, there, refused, notes


def _carry_related(sel, target):
    """Is the beat selector the carried element, something inside it, or something that holds it?"""
    return isinstance(sel, str) and (sel == target or sel.startswith(target + " > ") or target.startswith(sel + " > "))


def carry_owners(spec, moves):
    """[(beat, member index or None)] for every beat that owns a carried element of this slide:
    the element itself, a part of it, or what contains it (its card, its column)."""
    out = []
    for mv in moves or []:
        target = _carry_path_sel(mv["sel"])
        for b in spec.get("beats") or []:
            if b.get("effect") == "travel" and b.get("token"):
                continue                 # it moves the element after the carry has landed it: not its arrival
            if isinstance(b.get("sel"), list):
                out += [(b, k) for k, s in enumerate(b["sel"]) if _carry_related(s, target)]
            elif _carry_related(b.get("sel"), target):
                out.append((b, None))
    return out


def apply_carry(spec, moves, prev_file, prev_hash, allowed=None, fast_s=0.3):
    """Write a carried arrival into the incoming slide's spec: the move table, the `carry` cut,
    and what follows for the beats that own the element.

      * the element is on stage before the slide starts, so its number does not count up again
        (a count-up there becomes the quiet arrival the planner uses for every other number);
      * the beat that owns it plays on arrival and is not a step: in the candidate grouping
        (spec["_steps"]) its atom moves to the first step; a grouping left with fewer than two
        steps is no grouping."""
    spec["carry"] = dict(spec.get("carry") or {"from": prev_file, "same": [], "place": []}, move=moves, from_hash=prev_hash)
    spec["carry"]["from"] = prev_file
    spec["transition_in"] = "carry"
    owners = carry_owners(spec, moves)
    for b, _k in owners:
        if b.get("effect") == "count-up":
            b["effect"] = "fade-up" if (not allowed or "fade-up" in allowed) else "fade"
            b["dur"] = round(min(b.get("dur", fast_s), fast_s), 3)
            b["dist"] = 10
    if owners and spec.get("beats") and not spec.get("scene"):
        # (a directed slide keeps the total its scene computed: _span does not know a travel's
        #  legs or a focus-pull's hold, and read the scene 1.05 s short — 1.9.1)
        spec["total_ms"] = int(round(max(b["at"] + _span(b) for b in spec["beats"]) * 1000))
    plan = spec.get("_steps")
    if plan and owners:
        first = []          # atoms that must play on arrival
        for g, st in enumerate(plan["steps"]):
            for a in st:
                bid, lo, hi = _atom(a)
                for b, k in owners:
                    if b["id"] == bid and (lo is None or k is None or lo <= k + 1 <= hi):
                        first.append(a)
        if any(a not in plan["steps"][0] for a in first):
            steps = [list(plan["steps"][0]) + [a for st in plan["steps"][1:] for a in st if a in first]] + \
                    [[a for a in st if a not in first] for st in plan["steps"][1:]]
            order = {a: i for i, a in enumerate(a for st in plan["steps"] for a in st)}
            steps = [sorted(st, key=order.get) for st in steps if st]
            if len(steps) < STEP_MIN:
                spec["_steps"] = None
            else:
                plan["steps"] = steps
                plan["riders"] = [r for r in plan.get("riders") or [] if r[1] not in steps[0]]
    return spec


CARRY_MARK_RE = re.compile(r"""\bdata-carry\s*=\s*["']([^"']+)["']""")
# A subject join (2026-12-19): the narrative names, per cut, the subject that ends slide A and opens
# slide B (the brief's `Join:` line); the designer marks that element on both slides with the same
# `data-join="<id>"`. Nothing moves across the cut: the plan only records where each mark is
# (spec["join"]: [{"id", "sel"}]), so story_score.py can tell whether A's last subject and B's first
# subject are that element. A slide without a mark is planned byte for byte as before.
JOIN_MARK_RE = re.compile(r"""\bdata-join\s*=\s*["']([^"']+)["']""")
JOIN_JS = r"""
() => { const root = document.getElementById('slide'); if (!root) return [];
  const path = el => { const p = []; let n = el; while (n && n !== root) { p.unshift([].indexOf.call(n.parentElement.children, n) + 1); n = n.parentElement; } return p; };
  return [...root.querySelectorAll('[data-join]')].map(el => ({ id: el.getAttribute('data-join'), path: path(el) })); }
"""


def carry_marks(path):
    try:
        return set(CARRY_MARK_RE.findall(strip_block(open(path, encoding="utf-8").read())))
    except OSError:
        return set()


def carry_neighbours(files, order, old_slides):
    """A --files run: a slide that shares a carried element with one of the named slides — by a
    mark both carry now, or by the pair the last plan wrote — is planned again with it, because
    each side of a pair holds the other side's layout. → (files in deck order, {added file: why})."""
    base = os.path.dirname(files[0]) if files else ""
    names = [os.path.basename(f) for f in files]
    old = {s_.get("file"): s_ for s_ in old_slides or []}
    pulled = {}
    for name in list(names):
        if name not in order:
            continue
        k = order.index(name)
        for nb, first, second in ([(order[k - 1], order[k - 1], name)] if k > 0 else []) + ([(order[k + 1], name, order[k + 1])] if k < len(order) - 1 else []):
            if nb in names or nb in pulled or not os.path.isfile(os.path.join(base, nb)):
                continue
            was = ((old.get(second) or {}).get("carry") or {})
            if (carry_marks(os.path.join(base, name)) & carry_marks(os.path.join(base, nb))) or (was.get("move") and was.get("from") == first):
                pulled[nb] = f"it shares a carried element with {name}"
    if pulled:
        key = {f: i for i, f in enumerate(order)}
        files = sorted(set(files) | {os.path.join(base, n) for n in pulled}, key=lambda f: key.get(os.path.basename(f), 1e9))
    return files, pulled


def plan_carries(order, specs, carry_els, regions_of, hash_of, off_files=(), allowed=None, fast_s=0.3, morph=None):
    """Every pair of neighbours of the deck that carries a mark on both sides: measure, apply the
    rules, write both sides. `specs` is {file: spec} of the slides planned in this run (changed
    in place); `carry_els` / `regions_of` / `hash_of` what was measured ({file: …}). → report
    lines. A refused pair is written into the incoming slide's spec (`carry_refused`) and said."""
    lines = []
    paired = {}        # file → ids that found a partner (carried or refused)
    for a, b in zip(order, order[1:]):
        ea, eb = carry_els.get(a), carry_els.get(b)
        shared = {e["id"] for e in ea or []} & {e["id"] for e in eb or []}
        if not shared:
            continue
        if a in off_files or b in off_files:
            off, on = (a, b) if a in off_files else (b, a)
            if on in specs:
                specs[on].setdefault("carry_refused", []).extend({"id": i, "reason": "off", "detail": f"{off} has motion off"} for i in sorted(shared))
            lines += [f"{on}: carry `{i}` refused (off) — {CARRY_REASONS['off']} ({off})" for i in sorted(shared)]
            for f_ in (a, b):
                paired.setdefault(f_, set()).update(shared)
            continue
        here, there, refused, notes = carry_moves(ea, eb, (morph or {}).get(b) or ())
        for f_ in (a, b):
            paired.setdefault(f_, set()).update(shared)
        lines += [f"{b}: carry {n_} from {a}" for n_ in notes]
        lines += [f"{b}: carry `{r['id']}` refused ({r['reason']}) — {CARRY_REASONS[r['reason']]}{': ' + r['detail'] if r['detail'] else ''}; the cut from {a} stays the deck's own" for r in refused]
        sb, sa = specs.get(b), specs.get(a)
        if sb is not None and refused:
            sb.setdefault("carry_refused", []).extend(dict(r, **{"from": a}) for r in refused)
        if not here:
            continue
        if sb is None or sa is None:
            lines.append(f"{b}: carry — {a if sa is None else b} was not planned in this run: its side of the move is stale (re-run both)")
        if sb is not None:
            apply_carry(sb, here, a, hash_of.get(a), allowed=allowed, fast_s=fast_s)
        if sa is not None:
            # what the outgoing slide keeps on stage as it is left: the traveller, and whatever the
            # planner found the same in the same place on both slides (it never leaves the screen)
            keep = []
            if sb is not None:
                beats_b = {x["id"]: x for x in sb.get("beats") or []}
                for bid in (sb.get("carry") or {}).get("same") or []:
                    rb_ = next((r for r in regions_of.get(b) or [] if r.get("sel") == (beats_b.get(bid) or {}).get("sel")), None)
                    ra_ = rb_ and next((r for r in regions_of.get(a) or [] if r.get("role") == rb_.get("role") and isinstance(r.get("sel"), str) and r.get("box") and rb_.get("box")
                                        and (r.get("text") or "") == (rb_.get("text") or "") and all(abs(r["box"].get(k, 0) - rb_["box"].get(k, 0)) <= 4 for k in "xywh")), None)
                    if ra_ and isinstance(sel_to_path(ra_["sel"]), list):
                        keep.append(sel_to_path(ra_["sel"]))
            sa["carryNext"] = {"to": b, "move": there, "to_hash": hash_of.get(b), **({"keep": keep} if keep else {})}
    # a mark that found no partner does nothing: say so
    for f_ in order:
        if f_ in off_files:
            continue
        alone = sorted({e["id"] for e in carry_els.get(f_) or []} - paired.get(f_, set()))
        for i in alone:
            if f_ in specs:
                specs[f_].setdefault("carry_refused", []).append({"id": i, "reason": "alone", "detail": ""})
            lines.append(f"{f_}: carry `{i}` refused (alone) — {CARRY_REASONS['alone']}")
    return lines


def carry_check(order, only=None, canvas=(1920, 1080)):
    """The designer's check at chunk time (2026-12-19): every pair of neighbours in `order` (slide
    paths, deck order) that share a data-carry id — only the pairs touching `only` when given — is
    measured as choreograph would measure it (CARRY_JS, the grounds) and judged by carry_moves. A
    refusal (a size, a wrap, a different ground …) is named now, while the slide can still change,
    instead of at motion time. → (ok, lines). Writes nothing; motion need not be on."""
    names = [os.path.basename(p) for p in order]
    path_of = dict(zip(names, order))
    marks = {n: set(CARRY_MARK_RE.findall(strip_block(open(p, encoding="utf-8").read()))) if os.path.isfile(p) else set()
             for n, p in path_of.items()}
    want = {os.path.basename(p) for p in only} if only else set(names)
    pairs = [(a, b) for a, b in zip(names, names[1:]) if marks[a] & marks[b] and (a in want or b in want)]
    lines = []
    for n in sorted(want):
        k = names.index(n) if n in names else -1
        nbs = [names[j] for j in (k - 1, k + 1) if 0 <= j < len(names) and k >= 0]
        for i in sorted(marks.get(n, set()) - set().union(*[marks[x] for x in nbs] or [set()])):
            lines.append(f"{n}: carry `{i}` has no partner on a neighbouring slide yet (mark the same id on the slide before or after)")
    if not pairs:
        return True, lines + ["carry check: no marked pair to measure"]
    from check_browser import open_browser
    els = {}
    with open_browser() as browser:
        page = browser.new_page(viewport={"width": canvas[0], "height": canvas[1]})
        still_charts(page)
        failed = watch_requests(page)
        for n in sorted({x for pr in pairs for x in pr}):
            open_ready(page, path_of[n], failed)
            els[n] = carry_grounds(page, page.evaluate(CARRY_JS))
    ok = True
    for a, b in pairs:
        here, _there, refused, notes = carry_moves(els[a], els[b])
        lines += [f"{a} → {b}: carry {n_}" for n_ in notes]
        for r in refused:
            ok = False
            lines.append(f"{a} → {b}: carry `{r['id']}` REFUSED ({r['reason']}) — {CARRY_REASONS[r['reason']]}{': ' + r['detail'] if r['detail'] else ''}")
    lines.append(f"carry check: {len(pairs)} pair(s), {'all carried' if ok else 'a pair would be refused — fix the slide now'}")
    return ok, lines


def _refused_here(before, here):
    """The shared marks whose carry the rules refuse: such an element does not travel in, so it builds as its label says.
    (A neighbour known by its marks alone, from a --files run, has no boxes to judge: nothing is refused here.)"""
    if any("path" not in e for e in (before or []) + (here or [])):
        return set()
    return {r["id"] for r in carry_moves(before or [], here or [])[2]}


def carry_marks_in(els):
    return {e["id"] for e in els or []}


def stale_pairs(files):
    """[(file, why)] for every carried pair, in the specs of these slides (deck order), whose
    other side has changed since the plan or is no longer the neighbour."""
    names = [os.path.basename(f) for f in files]
    html = {os.path.basename(f): open(f, encoding="utf-8").read() for f in files}
    spec = {n: read_spec(h) or {} for n, h in html.items()}
    now = {n: body_hash(strip_block(h)) for n, h in html.items()}
    out = []
    for k, n in enumerate(names):
        c, cn = spec[n].get("carry") or {}, spec[n].get("carryNext") or {}
        if c.get("move"):
            before = names[k - 1] if k > 0 else None
            if c.get("from") != before:
                out.append((n, f"it carries `{c['move'][0].get('id')}` in from {c.get('from')}, which is no longer the slide before it"))
            elif c.get("from_hash") and c["from_hash"] != now.get(before):
                out.append((n, f"{before} changed since the pair was measured"))
            elif (spec.get(before) or {}).get("carryNext", {}).get("to") != n:
                out.append((n, f"{before} does not know it hands `{c['move'][0].get('id')}` over (plan both again)"))
        if cn.get("move"):
            after = names[k + 1] if k < len(names) - 1 else None
            if cn.get("to") != after:
                out.append((n, f"it hands `{cn['move'][0].get('id')}` to {cn.get('to')}, which is no longer the slide after it"))
            elif cn.get("to_hash") and cn["to_hash"] != now.get(after):
                out.append((n, f"{after} changed since the pair was measured"))
            elif not ((spec.get(after) or {}).get("carry") or {}).get("move"):
                out.append((n, f"{after} no longer carries `{cn['move'][0].get('id')}` in (plan both again)"))
    return out


def carry_findings(spec):
    """What a spec's carried pair may not be, whatever wrote it (pure: no browser)."""
    c, out = spec.get("carry") or {}, []
    moves = c.get("move") or []
    if not moves and spec.get("transition_in") == "carry":
        out.append("the cut in is `carry` but no element is carried — re-run choreograph.py --deck-dir D")
    if moves and spec.get("transition_in") != "carry":
        out.append(f"an element is carried in but the cut is `{spec.get('transition_in')}` — re-run choreograph.py --deck-dir D")
    if len(moves) > CARRY_MAX:
        out.append(f"{len(moves)} carried elements in one cut — at most {CARRY_MAX}")
    steps = spec.get("steps") or []
    if moves and len(steps) > 1 and all(isinstance(s, list) for s in steps):
        later = {(_atom(a)[0], i) for st in steps[1:] for a in st for i in ([None] if _atom(a)[1] is None else range(_atom(a)[1], _atom(a)[2] + 1))}
        for b, k in carry_owners(spec, moves):
            if (b["id"], None) in later or (k is not None and (b["id"], k + 1) in later):
                out.append(f"beat {b['id']} owns the carried element and waits for a key press — a carried element moves on the slide change, its beat plays on arrival")
                break
    # a travel that moves the carried element sets off once the carry has landed it (the original is hidden
    # behind its stand-in until then: it would appear mid-path, a jump)
    others = [float(b.get("at") or 0) for b in spec.get("beats") or [] if not (b.get("effect") == "travel" and b.get("token"))]
    first = min(others) if others else 0.0
    for mv in moves:
        target = _carry_path_sel(mv.get("sel")) if isinstance(mv.get("sel"), list) else None
        for b in spec.get("beats") or []:
            if target and b.get("effect") == "travel" and isinstance(b.get("token"), str) and _carry_related(b["token"], target) \
                    and float(b.get("at") or 0) < first + float(mv.get("moveS") or CARRY_LAND_S) - 1e-6:
                out.append(f"travel {b.get('id')} moves the carried element `{mv.get('id')}` from {float(b.get('at') or 0):.2f} s, before the carry has landed it "
                           f"({first + float(mv.get('moveS') or CARRY_LAND_S):.2f} s) — start the travel later")
            if target and b.get("effect") == "travel" and isinstance(b.get("token"), str) and _carry_related(b["token"], target) and b.get("start"):
                out.append(f"travel {b.get('id')} starts the carried element `{mv.get('id')}` away from where it rests (`start`), but the carry hands it over at rest "
                           f"— drop `start` (it leaves from its rest) or do not carry it")
    for mv in moves + ((spec.get("carryNext") or {}).get("move") or []):
        if not (isinstance(mv.get("sel"), list) and all(isinstance(x, int) for x in mv["sel"])
                and all(isinstance(mv.get(k), (int, float)) for k in ("dx", "dy"))):
            out.append(f"carried element `{mv.get('id')}` has no usable move (sel / dx / dy)")
    return out


# Resolves a director scene's CSS selectors inside #slide to nth-child paths (the only form the
# inline spec carries). Returns {selector: [path, …]}.
# ── a slide is read only once it IS the slide ────────────────────────────────
# Until 2026-12 the planner waited for `networkidle`, for the fonts and 350 ms more, and then read
# whatever was there. Every one of those waits is also satisfied by a slide whose stylesheet never
# arrived: when the fetch of the Tailwind runtime fails (a refused or failed request — on a machine
# under heavy load they do fail), the page still finishes loading and the network still goes
# quiet. The classifier then read an unstyled document and planned from it without a word: a
# cover came out with no beats at all, a two-column slide with 1 beat for 11 (reproduced by
# refusing that one request; a held parser and a 40× slower CPU did NOT reproduce it — the waits
# hold against slowness, not against a failure). A different plan for the same slide is the one
# thing this script may never produce silently, so readiness is now a set of facts, and a slide
# that does not show them is not planned: the run stops, names the slide and the reason, exits 2
# and writes nothing.
#   * the document has finished loading and holds #slide;
#   * no script, stylesheet or font the slide asked for failed to load (the browser's own report);
#   * every <link rel="stylesheet"> has its sheet;
#   * where the slide loads the Tailwind runtime: the runtime is there and has written its
#     stylesheet; and nothing about the styles has changed over four looks 50 ms apart (the
#     runtime compiles again when the document grows);
#   * the fonts are in, and two frames have been drawn since.
READY_S = 20
READY_JS = r"""
async (limitMs) => {
  const t0 = performance.now(), sleep = ms => new Promise(r => setTimeout(r, ms));
  const frame = () => Promise.race([new Promise(r => requestAnimationFrame(() => r())), sleep(250)]);
  const runtimes = [...document.querySelectorAll('script[src]')].filter(s => /tailwindcss/.test(s.src) && !/^text\/plain/i.test(s.type || ''));
  const written = () => [...document.querySelectorAll('style')].filter(s => (s.textContent || '').includes('--tw-')).map(s => s.textContent.length).join(',');
  const why = () => {
    if (document.readyState !== 'complete') return 'the document has not finished loading';
    if (!document.getElementById('slide')) return 'it has no #slide element';
    const dead = [...document.querySelectorAll('link[rel~="stylesheet"]')].filter(l => !l.disabled && !l.sheet).map(l => l.getAttribute('href'));
    if (dead.length) return 'a stylesheet did not load: ' + dead.join(', ');
    if (runtimes.length) {
      if (typeof window.tailwind === 'undefined') return 'the Tailwind runtime did not load: ' + runtimes[0].src;
      if (!written()) return 'the Tailwind runtime has not written its stylesheet';
    }
    return null;
  };
  let last = null, same = 0, reason = why();
  while (performance.now() - t0 < limitMs) {
    reason = why();
    if (!reason) {
      const sig = written() + '|' + document.styleSheets.length + '|' + document.querySelectorAll('#slide *').length;
      same = sig === last ? same + 1 : 0; last = sig;
      if (same >= 3) break;
    } else same = 0;
    await sleep(50);
  }
  if (reason || same < 3) return {ok: false, why: reason || 'its styles were still changing', ms: Math.round(performance.now() - t0)};
  if (document.fonts && document.fonts.ready) await Promise.race([document.fonts.ready, sleep(Math.max(1000, limitMs - (performance.now() - t0)))]);
  const lost = document.fonts ? [...document.fonts].filter(f => f.status === 'error').map(f => f.family) : [];
  if (lost.length) return {ok: false, why: 'a font did not load: ' + [...new Set(lost)].join(', '), ms: Math.round(performance.now() - t0)};
  if (document.fonts && document.fonts.status === 'loading') return {ok: false, why: 'its fonts were still loading', ms: Math.round(performance.now() - t0)};
  await frame(); await frame();
  return {ok: true, ms: Math.round(performance.now() - t0), styles: runtimes.length ? 'tailwind runtime' : 'stylesheets', sheets: document.styleSheets.length};
}
"""


class NotReady(Exception):
    """A slide that cannot be read as itself: planning from it would give a different plan."""


def watch_requests(page):
    """Collect what the browser itself reports as not loaded, per navigation: [(type, url, why)].
    Clear the list before each goto."""
    failed = []
    page.on("requestfailed", lambda r: failed.append((r.resource_type, r.url, r.failure or "failed")))
    page.on("response", lambda r: failed.append((r.request.resource_type, r.url, f"HTTP {r.status}")) if r.status >= 400 else None)
    return failed


def open_ready(page, path_, failed, limit_s=READY_S):
    """Load a slide static and return only when it is ready to be read (READY_JS); raise NotReady
    with the reason otherwise. `failed` is the list watch_requests() gave for this page."""
    name = os.path.basename(path_)
    del failed[:]
    try:
        page.goto("file://" + path_ + "?static=1", wait_until="networkidle")
    except Exception as e:        # a navigation that never settles is not a slide to plan from either
        raise NotReady(f"{name}: the slide did not finish loading ({str(e).splitlines()[0][:160]})")
    try:
        ready = page.evaluate(READY_JS, int(limit_s * 1000))
    except Exception as e:
        raise NotReady(f"{name}: the readiness check could not run ({str(e).splitlines()[0][:160]})")
    lost = [f for f in failed if f[0] in ("script", "stylesheet", "font", "document") and not f[1].split("?")[0].endswith("/motion/motion.js")]
    if lost:
        kind, url, why = lost[0]
        raise NotReady(f"{name}: a {kind} it needs did not load: {url} ({why})" + (f" — and {len(lost) - 1} more" if len(lost) > 1 else ""))
    if not ready.get("ok"):
        raise NotReady(f"{name}: {ready.get('why')} (waited {ready.get('ms', 0) / 1000.0:.1f} s)")
    return ready


RESOLVE_JS = r"""
(sels) => {
  const root = document.getElementById('slide'); if (!root) return {};
  const path = el => { const parts = [];
    while (el && el !== root) { const p = el.parentElement; if (!p) return null;
      const i = Array.prototype.indexOf.call(p.children, el) + 1; parts.unshift(':nth-child(' + i + ')'); el = p; }
    return el === root ? '#slide > ' + parts.join(' > ') : null; };
  const out = {};
  sels.forEach(s => { try { out[s] = Array.from(root.querySelectorAll(s)).map(path).filter(Boolean); } catch (e) { out[s] = []; } });
  return out;
}
"""

# The selectors a scene asks to TURN (a `turn` beat, a `search` loop) that hold text: text is never
# rotated, so such a turn is refused by name (motion.js skips it too).
HOLDS_TEXT_JS = r"""
(sels) => {
  const root = document.getElementById('slide'); if (!root) return [];
  const texty = el => { if (/^(text|tspan|textpath|foreignobject)$/i.test(el.tagName) || el.querySelector('text,tspan,textPath,foreignObject')) return true;
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
    while (tw.nextNode()) { const h = tw.currentNode.parentElement; if (tw.currentNode.textContent.trim() && !(h && /^(style|script|title|desc)$/i.test(h.tagName))) return true; }
    return false; };
  return sels.filter(s => { try { return Array.from(root.querySelectorAll(s)).some(texty); } catch (e) { return false; } });
}
"""
# ── a drawn annotation mark (2026-12, H12) ───────────────────────────────────────────────────────
# annotate_marks.py writes a pen's mark into the slide (a pack's opt-in, `motion.annotation: "drawn"`):
# an <svg data-mark> whose ink is revealed by a `trace` (the runtime draws its mask's spine). Here: the
# mark's ink, the mark itself and the word it marks (the data-mark-for-th [data-annotate] of the slide).
MARKS_JS = r"""
() => { const root = document.getElementById('slide'); if (!root) return [];
  const path = el => { const parts = [];
    while (el && el !== root) { const p = el.parentElement; if (!p) return null;
      parts.unshift(':nth-child(' + (Array.prototype.indexOf.call(p.children, el) + 1) + ')'); el = p; }
    return el === root ? '#slide > ' + parts.join(' > ') : null; };
  const words = [...root.querySelectorAll('[data-annotate]')];
  return [...root.querySelectorAll('svg[data-mark]')].map(svg => { const ink = svg.querySelector('[data-mark-ink]'), k = parseInt(svg.getAttribute('data-mark-for'), 10);
    return { id: svg.getAttribute('data-mark'), svg: path(svg), ink: ink ? path(ink) : null, word: isNaN(k) || !words[k] ? null : path(words[k]) }; });
}
"""


def plan_marks(spec, marks):
    """The arrival of every drawn mark on a slide: a `trace` on its ink, MARK_GAP_S after the line that
    holds its word has landed (every beat whose element is, or holds, the word), over MARK_S — a pen
    underlines a word once it has been read, never before. A beat the classifier gave the mark itself is
    dropped (its trace is its only arrival). The beat joins the presenter step of the line it marks."""
    from annotate_marks import MARK_S, MARK_GAP_S
    beats = list(spec.get("beats") or [])
    added = []
    for mk in marks or []:
        if not mk.get("ink") or not mk.get("svg"):
            continue
        mine = lambda x: isinstance(x, str) and (x == mk["svg"] or x.startswith(mk["svg"] + " > "))
        kept = []
        for b in beats:
            sels = b["sel"] if isinstance(b.get("sel"), list) else [b.get("sel")]
            hit = [mine(x) for x in sels]
            if not any(hit):
                kept.append(b)
            elif isinstance(b.get("sel"), list) and not all(hit):
                nb = dict(b, sel=[x for x, h in zip(sels, hit) if not h])
                nb["n"] = len(nb["sel"])
                nb.pop("order", None)
                kept.append(nb)
        beats = kept
        landed, owner = 0.0, None
        w = mk.get("word")
        for b in beats:
            if b.get("role") == "emphasis" or not isinstance(w, str):
                continue
            sels = b["sel"] if isinstance(b.get("sel"), list) else [b.get("sel")]
            for k, x in enumerate(sels):
                if isinstance(x, str) and (x == w or w.startswith(x + " > ")):
                    lag = ((b["order"][k] if b.get("order") and k < len(b["order"]) else k) * float(b.get("stagger", 0))) if len(sels) > 1 else 0.0
                    end = float(b.get("at", 0)) + lag + float(b.get("dur", 0))
                    if end >= landed:
                        landed, owner = end, b["id"]
        nb = {"id": f"mark-{mk.get('id')}", "role": "scene", "effect": "trace", "sel": mk["ink"], "at": round(landed + MARK_GAP_S, 3), "dur": MARK_S}
        added.append((nb, owner))
    if not added:
        return spec
    tail = [b for b in beats if b.get("role") == "emphasis"]
    beats = [b for b in beats if b.get("role") != "emphasis"] + [nb for nb, _o in added] + tail
    spec["beats"] = beats
    end = max(float(b.get("at", 0)) + _span(b) for b in beats)
    spec["total_ms"] = max(int(spec.get("total_ms") or 0), int(round(end * 1000)))
    spec["budget_ms"] = max(int(spec.get("budget_ms") or 0), spec["total_ms"])
    plan = spec.get("_steps")
    if plan and plan.get("steps"):
        for nb, owner in added:
            g = next((i for i, st in enumerate(plan["steps"]) if any(_atom(a)[0] == owner for a in st)), len(plan["steps"]) - 1)
            plan["steps"][g] = list(plan["steps"][g]) + [nb["id"]]
    spec["marks"] = [nb["id"] for nb, _o in added]
    return spec


# Which of these selectors are authored hidden at rest (visibility: hidden): the state before of a morph.
HIDDEN_AT_REST_JS = r"""
(sels) => {
  const root = document.getElementById('slide'); if (!root) return [];
  return sels.filter(s => { try { const el = root.querySelector(s); return !!el && getComputedStyle(el).visibility === 'hidden'; } catch (e) { return false; } });
}
"""
SPOT_LEG_S = 0.3                  # a spotlight with named stops: the shortest leg from one word to the next
TURN_EFFECTS = ("turn",)          # scene beats that rotate an element
TURN_MAX_DEG = 180


def turn_selectors(scene):
    """The selectors a scene turns: `turn` beats and `search` loops."""
    out = [b.get("sel") for b in scene.get("beats") or [] if isinstance(b, dict) and b.get("effect") in TURN_EFFECTS]
    out += [b.get("sel") for b in scene.get("idle") or [] if isinstance(b, dict) and b.get("effect") == "search"]
    return sorted({x for x in out if isinstance(x, str)})


def turn_refusal(b, texty):
    """Why a `turn` beat (or a `search` loop) cannot play, or None."""
    if b.get("sel") in (texty or ()):
        return f"`{b.get('sel')}` holds text, and text is never rotated: turn the shape alone (a <g> of paths without its label)"
    if b.get("effect") == "turn":
        try:
            deg = float(b.get("fromDeg"))
        except (TypeError, ValueError):
            return "no `fromDeg`: give the angle it turns from, in degrees (its rest is 0)"
        if not deg or abs(deg) > TURN_MAX_DEG:
            return f"`fromDeg` {b.get('fromDeg')} is not a turn: a non-zero angle within ±{TURN_MAX_DEG}°"
        if b.get("via") is not None:
            # (2026-12, A14) the sweep past rest: via lies on the other side of 0 from fromDeg
            try:
                via = float(b.get("via"))
            except (TypeError, ValueError):
                return f"`via` {b.get('via')!r} is not an angle: give the degrees it sweeps past rest to"
            if not via or abs(via) > TURN_MAX_DEG or (via > 0) == (deg > 0):
                return (f"`via` {b.get('via')} is not past rest: it lies on the other side of 0 from `fromDeg` {b.get('fromDeg')}, "
                        f"non-zero, within ±{TURN_MAX_DEG}°")
    if b.get("origin") is not None and not isinstance(b.get("origin"), str):
        return "`origin` is a CSS transform-origin string (\"1412px 414px\", in the SVG's own units for an SVG element)"
    return None


EDGE_RE = re.compile(r"@(top|bottom|left|right|center)$")


def split_edge(sel):
    """'#yard rect:nth-of-type(2)@top' → ('#yard rect:nth-of-type(2)', 'top'); no anchor → (sel, None)."""
    m = EDGE_RE.search(sel) if isinstance(sel, str) else None
    return (sel[:m.start()], m.group(1)) if m else (sel, None)


def scene_selectors(scene):
    scene = expand_recipes(scene)[0]
    out = []
    for b in scene.get("beats", []):
        for key in ("sel", "waypoints", "token", "start", "along", "passable", "from", "to", "src"):
            v = b.get(key)
            if key == "from" and b.get("effect") != "morph-box" and v in STAGGER_ORIGINS:
                continue            # a stagger's origin (`"from": "center"`), not an element: only morph-box names one
            if isinstance(v, str):
                out.append(split_edge(v)[0])
            elif isinstance(v, list):
                out += [split_edge(x)[0] for x in v if isinstance(x, str)]
        for v in b.get("onVisit") or []:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, list):
                out += [x for x in v if isinstance(x, str)]
        for ev in b.get("events") or []:           # (H2: a trace's event annotations)
            if isinstance(ev, dict) and isinstance(ev.get("sel"), str):
                out.append(ev["sel"])
    for b in scene.get("idle") or []:
        for key in ("sel", "to"):
            v = b.get(key) if isinstance(b, dict) else None
            if isinstance(v, str):
                out.append(split_edge(v)[0])
            elif isinstance(v, list):
                out += [split_edge(x)[0] for x in v if isinstance(x, str)]
    e = scene.get("emphasis") or {}
    if isinstance(e.get("sel"), str):
        out.append(e["sel"])
    return sorted(set(out))


# What a scene may loop after its entrance (2026-12): `shuttle` — an element to a target and back,
# translate only, forever, from the moment the entrance is complete until the slide is left. Never
# during the entrance (the end of the entrance is the static slide; seek = play there), never a
# scale, a rotation or a fade, never in the static render, the PDF / PPTX export or reduced motion
# (the runtime does not start in those). Anything else a scene asks to loop is refused, by name.
# `search` (2026-12): a shape that turned to its rest sweeps a few degrees either side of it and back
# (a lamp's beam searching), a sine of the loop's own time, at rest at every period boundary; never
# on anything that holds text.
SCENE_IDLE = ("shuttle", "search")

# Cover depth layers (H14, 2026-12; owner approved 2026-12-18). A pack that opts in
# (`motion.coverDepth: true`) and whose cover / closing template holds the forge's layer stack
# (`[data-depth-stack]` with `<img data-depth-layer hidden>` children, design-system-forge
# depth_layers.py) gets the idle `depth-drift` on those slides only: the layers move a few px by
# their weight on a finite yoyo and are gone (the static still) at every rest. Any other slide,
# or a pack that has not opted in, gets nothing. The runtime caps the travel at DEPTH_MAX_PX
# (motion.js); check_gestures.py holds these numbers to the catalogue and the runtime.
DEPTH_ROLES = ("cover", "closing")
DEPTH_MAX_PX = 6
DEPTH_DEFAULT = {"px": 4, "dur": 9000, "cycles": 2}
DEPTH_STACK_RE = re.compile(r"<[^>]+\sdata-depth-stack[\s=>/]")
DEPTH_LAYER_RE = re.compile(r"<img\b[^>]*\sdata-depth-layer[\s=>/]")
# The weight budget (wave 2, 2026-12): the layers of one slide, decoded from their data: URIs, warn
# past this (the forge's depth_layers.py refuses past the same number by default; a stack pasted by
# hand or split with a raised --max-bytes is caught here). Two layers is the default, three on request.
DEPTH_BUDGET_B = 600000
DEPTH_URI_RE = re.compile(r"<img\b[^>]*\sdata-depth-layer[^>]*?\ssrc=[\"']data:[^;,\"']*;base64,([A-Za-z0-9+/=\s]+)[\"']")


def depth_weight(html):
    """(decoded bytes of the slide's depth layers held as data: URIs, how many layers)."""
    uris = DEPTH_URI_RE.findall(html or "")
    total = 0
    for u in uris:
        u = re.sub(r"\s+", "", u)
        total += len(u) * 3 // 4 - u[-2:].count("=")
    return total, len(DEPTH_LAYER_RE.findall(html or ""))


def depth_idle(pack_motion, role_ok, html):
    """→ (the idle entry or None, a note for the run's report or None). `motion.coverDepth` is
    true, or an object overriding px / dur (ms, one period) / cycles."""
    want = (pack_motion or {}).get("coverDepth")
    has = bool(DEPTH_STACK_RE.search(html or "")) and bool(DEPTH_LAYER_RE.search(html or ""))
    if want is not True and not isinstance(want, dict):
        return None, ("cover depth: the slide has a layer stack but the pack has not opted in (motion.coverDepth) — it stays still" if has else None)
    if not has:
        return None, None
    if not role_ok:
        return None, "cover depth: refused — only the cover and the closing slide drift (templateRoles cover / closing)"
    cfg = dict(DEPTH_DEFAULT, **(want if isinstance(want, dict) else {}))
    weight, n = depth_weight(html)
    note = (f"cover depth: WARNING the {n} depth layers weigh {weight / 1000:.0f} KB on this slide, over the {DEPTH_BUDGET_B // 1000} KB "
            f"budget: re-split with depth_layers.py (2 layers, the default; a smaller still; a mask with less foreground)"
            if weight > DEPTH_BUDGET_B else None)
    return {"effect": "depth-drift", "sel": "[data-depth-stack]", "px": min(DEPTH_MAX_PX, abs(float(cfg["px"]))),
            "dur": int(cfg["dur"]), "cycles": max(1, min(4, int(cfg["cycles"])))}, note


# ── living bookends (A7, 2026-12) ─────────────────────────────────────────────────────────────
# The cover's own imagery keeps living while the presenter talks (beams sway, a water level
# swells), and the close returns to the cover's world: the same motif, the same motion. The
# designer marks a decorative element (an SVG shape or group, an image wrapper — never anything
# that holds text) `data-ambient="sway|swell|float|glow"`; the thesis's `Echo:` element carries the
# same `data-echo="<id>"` on the cover and the close. Where the pack opts in (`motion.ambient`:
# "subtle" — two periods, then still; "full" — until the slide is left; "none", the default, for a
# calm pack), the cover and the close (the deck's first and last slides, or the cover / closing
# templates) get an idle `ambient` loop on their marked elements, at most AMBIENT_MAX a slide, each
# amplitude capped (AMBIENT_CAP, the runtime's own caps). On the close, an element with the cover's
# `data-echo` id and no `data-ambient` of its own takes the cover's motion: the echo moves the way
# the cover moved (`echo` on the entry; story_score.py reports the bookends). A deck-state
# `motion.ambient` may calm the pack's dial (full → subtle → none), never raise it. Never on any
# other slide, never on text: refused by name in the run's report.
AMBIENT_MODES = ("sway", "swell", "float", "glow")
AMBIENT_MAX = 2                                                  # motion.js AMBIENT_MAX
AMBIENT_CAP = {"sway": 8, "swell": 0.04, "float": 8, "glow": 0.35}      # motion.js AMBIENT_CAP (deg, scale, px, opacity share)
AMBIENT_AMP = {"sway": 3, "swell": 0.015, "float": 4, "glow": 0.2}      # motion.js AMBIENT_AMP: the defaults
AMBIENT_DIALS = ("none", "subtle", "full")
AMBIENT_CYCLES = {"subtle": 2, "full": 0}                        # 0: until the slide is left
AMBIENT_DUR_MS = 6000                                            # one period (the runtime's floor is 3000)
AMBIENT_ROLES = ("cover", "closing")
AMBIENT_MARK_RE = re.compile(r"""\bdata-(?:ambient|echo)\s*=\s*["'][^"']+["']""")
AMBIENT_JS = r"""
() => { const root = document.getElementById('slide'); if (!root) return [];
  const path = el => { const p = []; let n = el; while (n && n !== root) { p.unshift([].indexOf.call(n.parentElement.children, n) + 1); n = n.parentElement; } return p; };
  const texty = el => { if (/^(text|tspan|textpath|foreignobject)$/i.test(el.tagName) || el.querySelector('text,tspan,textPath,foreignObject')) return true;
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
    while (tw.nextNode()) { const h = tw.currentNode.parentElement; if (tw.currentNode.textContent.trim() && !(h && /^(style|script|title|desc)$/i.test(h.tagName))) return true; }
    return false; };
  return [...root.querySelectorAll('[data-ambient],[data-echo]')].map(el => ({
    path: path(el), mode: el.getAttribute('data-ambient'), echo: el.getAttribute('data-echo'),
    origin: el.getAttribute('data-ambient-origin'), amp: el.getAttribute('data-ambient-amp'), texty: texty(el) })); }
"""


def ambient_dial(pack_motion, deck_motion=None):
    """The deck's ambient dial: the pack's `motion.ambient` (true = "subtle", false / absent = "none"),
    calmed — never raised — by deck-state `motion.ambient`."""
    def norm(v):
        return "subtle" if v is True else "none" if v in (False, None) else (v if v in AMBIENT_DIALS else "none")
    dial = norm((pack_motion or {}).get("ambient"))
    if isinstance(deck_motion, dict) and "ambient" in deck_motion:
        want = norm(deck_motion["ambient"])
        dial = min(dial, want, key=AMBIENT_DIALS.index)
    return dial


def ambient_idle(dial, bookend, marks, cover=None):
    """→ (idle `ambient` entries, notes for the run's report). `bookend` is "cover", "close" or None;
    `marks` what AMBIENT_JS read; `cover` the cover's ambient entries (for the close's echo)."""
    marked = [m for m in marks or [] if m.get("mode")]
    echo_of = {c.get("echo"): c for c in cover or [] if c.get("echo")} if bookend == "close" else {}
    echoes = [m for m in marks or [] if not m.get("mode") and m.get("echo") in echo_of]
    if not marked and not echoes:
        return [], []
    if dial == "none":
        return [], (["ambient: the slide marks data-ambient but the pack has not opted in (motion.ambient) — it stays still"] if marked else [])
    if not bookend:
        return [], ["ambient: refused — only the bookends live (the cover and the close: the deck's first and last slides)"]
    out, notes = [], []
    for m in marked + echoes:
        sel = _carry_path_sel(m["path"])
        mode = m.get("mode") or echo_of[m["echo"]]["mode"]
        if mode not in AMBIENT_MODES:
            notes.append(f"ambient: `{mode}` refused — one of {' | '.join(AMBIENT_MODES)}")
            continue
        if m.get("texty"):
            notes.append(f"ambient: {sel} holds text, and text never moves in an ambient loop — mark the shape alone (refused)")
            continue
        if len(out) >= AMBIENT_MAX:
            notes.append(f"ambient: more than {AMBIENT_MAX} elements marked — the first {AMBIENT_MAX} live, {sel} stays still")
            continue
        src = m if m.get("mode") else echo_of[m["echo"]]
        try:
            amp = abs(float(src.get("amp"))) if src.get("amp") not in (None, "") else AMBIENT_AMP[mode]
        except (TypeError, ValueError):
            amp = AMBIENT_AMP[mode]
        e = {"effect": "ambient", "sel": sel, "mode": mode, "amp": round(min(AMBIENT_CAP[mode], amp), 4),
             "dur": int(src.get("dur") or AMBIENT_DUR_MS), "cycles": AMBIENT_CYCLES[dial], "delay": round(0.6 * len(out), 3)}
        origin = m.get("origin") or (src.get("origin") if src is not m and "px" not in str(src.get("origin") or "") else None)
        if origin:
            e["origin"] = origin                  # (a cover's origin in its own SVG units is not the close's: only a % one is taken over)
        if m.get("echo"):
            e["echo"] = m["echo"]
        if not m.get("mode"):
            e["echoOf"] = "cover"                 # the close took the cover's motion for its echo
        out.append(e)
    return out, notes


def ambient_findings(spec):
    """What an ambient plan may not hold, whatever wrote it (check_motion.py): a slide that is not a
    bookend, more than AMBIENT_MAX elements, an unknown mode, an amplitude past its cap, a period
    under 3 s or more than 8 cycles."""
    amb = [b for b in spec.get("idle") or [] if isinstance(b, dict) and b.get("effect") == "ambient"]
    if not amb:
        return []
    out = []
    if spec.get("bookend") not in ("cover", "close"):
        out.append("ambient motion on a slide that is not a bookend — only the cover and the close live (re-run choreograph.py)")
    # (the inline spec writes one selector as a compact path — a list of child indexes — and several as a list of those)
    one = lambda s: not isinstance(s, list) or all(isinstance(x, int) for x in s)
    n = sum(1 if one(b.get("sel")) else len(b["sel"]) for b in amb)
    if n > AMBIENT_MAX:
        out.append(f"{n} ambient elements — at most {AMBIENT_MAX} a slide")
    for b in amb:
        mode = b.get("mode")
        if mode not in AMBIENT_MODES:
            out.append(f"ambient mode `{mode}` — one of {' | '.join(AMBIENT_MODES)}")
            continue
        try:
            amp, dur, cyc = abs(float(b.get("amp") or 0)), float(b.get("dur") or AMBIENT_DUR_MS), int(b.get("cycles") or 0)
        except (TypeError, ValueError):
            out.append(f"ambient `{mode}`: amp / dur / cycles are not numbers")
            continue
        if amp > AMBIENT_CAP[mode] + 1e-9:
            out.append(f"ambient `{mode}` amplitude {amp:g} — over its cap {AMBIENT_CAP[mode]:g}")
        if dur < 3000:
            out.append(f"ambient `{mode}` period {dur:.0f} ms — at least 3000 (ambient motion is slow)")
        if not 0 <= cyc <= 8:
            out.append(f"ambient `{mode}` cycles {cyc} — 0 (until the slide is left) to 8")
    return out


def scene_idle(scene, conv, texty=None):
    """→ (idle entries in spec form, refused [(effect, why)])."""
    out, refused = [], []
    for b in scene.get("idle") or []:
        if not isinstance(b, dict):
            continue
        if b.get("effect") not in SCENE_IDLE:
            refused.append((b.get("effect"), "a scene may loop `shuttle` (translate an element to a target and back) or "
                                             "`search` (a shape turns a few degrees either side of its rest); "
                                             "a loop that scales or fades is refused"))
            continue
        if b.get("effect") == "search":
            why = turn_refusal(b, texty)
            if why:
                refused.append(("search", why))
                continue
            nb = dict(b)
            sel = conv(b.get("sel"))
            nb["sel"] = sel[0] if isinstance(sel, list) and len(sel) == 1 else sel
            out.append(nb)
            continue
        nb = {k: v for k, v in b.items() if k not in ("sel", "to")}
        sel = conv(b.get("sel"))
        nb["sel"] = sel[0] if isinstance(sel, list) and len(sel) == 1 else sel
        if isinstance(b.get("to"), str):
            to, edge = split_edge(b["to"])
            t_ = conv(to)
            nb["to"] = t_[0] if isinstance(t_, list) and t_ else t_
            if edge:
                nb["toEdge"] = edge
        if not b.get("to") and not (b.get("dx") or b.get("dy")):
            refused.append(("shuttle", "no target: give `to` (a selector, `@edge` allowed) or `dx` / `dy` in slide px"))
            continue
        out.append(nb)
    return out, refused


# ── relative anchors and named cues (2026-12, H1) ─────────────────────────────────────────────
# A director writes WHEN a beat plays the way a story is told: "the arrow draws after the newcomer
# has landed", "the label comes with the arrow, 0.2 s in", "the pull happens at the point". These
# are resolved here, once, to the absolute `at` the runtime has always read — motion.js never sees
# an anchor. A beat gives exactly one of:
#   "at": 1.2                       seconds after the scene starts (as before)
#   "at": "@point"                  a named cue of the scene (+ `offset`)
#   "after": "<beat id>"            when that beat (or group) has landed (+ `gap`, default 0)
#   "with": "<beat id>"             when that beat (or group) sets off (+ `offset`, default 0)
# A scene's `cues` name moments: {"point": {"after": "journey", "hold": 0.6}} is 0.6 s after the
# journey has landed; a cue takes `after` / `with` / `at` (a number or another "@cue") and `hold`.
# A `group` entry in `beats` times beats as one phrase, with manim's lag maths:
#   {"id": "row", "group": {"beats": ["a", "b", "c"], "lag": 0.25, "fit": 1.2}, "after": "title"}
# member i sets off at Σ span[<i] · lag after the group starts (lag 1: one after another, 0: all at
# once); `fit` rescales the members' `dur` and their offsets so the group lasts that long. A member
# takes its time from its group and gives none of its own. Refused, with the slide, the scene and
# the beat named: a cycle, an unknown id or cue, `at` with `after` / `with` on one beat, a member
# in two groups or with a time of its own.
GROUP_LAG = 1.0
TRACE_EVENT_S = 0.3      # motion.js EVENT_S: an event annotation of a `trace` `by: "x"` fades in this long (H2)


class SceneError(ValueError):
    """A director scene whose timing cannot be resolved (H1); the message names the scene and the beat."""


def _anchor_of(b, what, where):
    """→ ('at', number) | ('cue', name, offset) | ('after', id, gap) | ('with', id, offset) | None."""
    at, after, with_ = b.get("at"), b.get("after"), b.get("with")
    given = [k for k, v in (("at", at), ("after", after), ("with", with_)) if v is not None]
    if len(given) > 1:
        raise SceneError(f"{where}: {what} gives {' and '.join('`' + g + '`' for g in given)} — one anchor per beat "
                         "(`at` a time or \"@cue\", `after` a beat id, or `with` a beat id)")
    if isinstance(at, str):
        if not at.startswith("@") or len(at) < 2:
            raise SceneError(f"{where}: {what} `at` {at!r} is neither seconds nor a cue (\"@name\")")
        return ("cue", at[1:], float(b.get("offset") or 0))
    if at is not None:
        try:
            return ("at", float(at))
        except (TypeError, ValueError):
            raise SceneError(f"{where}: {what} `at` {at!r} is neither seconds nor a cue (\"@name\")")
    if after is not None:
        return ("after", str(after), float(b.get("gap") or 0))
    if with_ is not None:
        return ("with", str(with_), float(b.get("offset") or 0))
    return None


def resolve_scene_times(nbs, scene, span, t0=0.0, where="scene"):
    """Give every directed beat (`nbs`, the scene's own beats as apply_scene built them, ids set) an
    absolute `at` = t0 + its time in the scene, from `at` / `after` / `with` / "@cue" and the scene's
    `group` entries and `cues` (H1). `span(b)` is how long a beat occupies the stage. Raises SceneError.
    The anchor keys are taken off the beats: the runtime reads `at` alone."""
    by_id = {}
    for b in nbs:
        if b["id"] in by_id:
            raise SceneError(f"{where}: beat id {b['id']!r} is used twice")
        by_id[b["id"]] = b
    groups, member_of = {}, {}
    for i, g in enumerate(scene.get("beats") or []):
        if not (isinstance(g, dict) and isinstance(g.get("group"), (dict, list))):
            continue
        gid = str(g.get("id") or f"d{i + 1}")
        spec_ = g["group"] if isinstance(g["group"], dict) else {"beats": g["group"]}
        members = [str(x) for x in spec_.get("beats") or []]
        if gid in by_id or gid in groups:
            raise SceneError(f"{where}: group id {gid!r} is used twice")
        if not members:
            raise SceneError(f"{where}: group {gid!r} has no `beats`")
        for m in members:
            if m not in by_id:
                raise SceneError(f"{where}: group {gid!r} names beat {m!r}, which is not a beat of this scene")
            if m in member_of:
                raise SceneError(f"{where}: beat {m!r} is in two groups ({member_of[m]!r} and {gid!r})")
            if _anchor_of(by_id[m], f"beat {m!r}", where) is not None:
                raise SceneError(f"{where}: beat {m!r} is in group {gid!r} and gives a time of its own — a member takes its time from its group")
            member_of[m] = gid
        lag = spec_.get("lag", g.get("lag", GROUP_LAG))
        fit = spec_.get("fit", g.get("fit"))
        try:
            lag = max(0.0, float(lag))
            fit = None if fit is None else float(fit)
        except (TypeError, ValueError):
            raise SceneError(f"{where}: group {gid!r}: `lag` and `fit` are seconds / ratios")
        if fit is not None and fit <= 0:
            raise SceneError(f"{where}: group {gid!r}: `fit` {fit} is not a duration")
        groups[gid] = {"members": members, "lag": lag, "fit": fit, "anchor": _anchor_of(g, f"group {gid!r}", where)}
    cues = scene.get("cues") if isinstance(scene.get("cues"), dict) else {}
    # a group's members: offsets from the group's start, manim's lag maths, rescaled by `fit`
    for gid, g in groups.items():
        offs, acc = [], 0.0
        for m in g["members"]:
            offs.append(acc)
            acc += span(by_id[m]) * g["lag"]
        natural = max(o + span(by_id[m]) for o, m in zip(offs, g["members"]))
        if g["fit"] is not None and natural > 0:
            f = g["fit"] / natural
            for m in g["members"]:
                b = by_id[m]
                b["dur"] = round(max(0.05, float(b.get("dur", 0.4)) * f), 3)
                if b.get("stagger"):
                    b["stagger"] = round(float(b["stagger"]) * f, 3)
            offs = [o * f for o in offs]
        g["offs"] = dict(zip(g["members"], offs))

    memo, stack = {}, []

    def node_time(key):
        """key: ('beat', id) | ('group', id) | ('cue', name) → its start (cue: its moment), scene-relative."""
        if key in memo:
            return memo[key]
        if key in stack:
            chain = " → ".join(f"{k[0]} {k[1]!r}" for k in stack[stack.index(key):] + [key])
            raise SceneError(f"{where}: the timing is a cycle: {chain}")
        stack.append(key)
        kind, name = key
        if kind == "beat" and name in member_of:
            t = node_time(("group", member_of[name])) + groups[member_of[name]]["offs"][name]
        elif kind == "cue":
            c = cues.get(name)
            if not isinstance(c, dict):
                raise SceneError(f"{where}: cue \"@{name}\" is not one of the scene's `cues` ({', '.join(sorted(cues)) or 'none declared'})")
            t = resolve(_anchor_of(c, f"cue \"@{name}\"", where), f"cue \"@{name}\"") + float(c.get("hold") or 0)
        else:
            src = by_id[name] if kind == "beat" else None
            anc = _anchor_of(src, f"beat {name!r}", where) if src is not None else groups[name]["anchor"]
            t = resolve(anc, f"{kind} {name!r}")
        stack.pop()
        memo[key] = t
        return t

    def ref(name, who):
        if name in groups:
            return ("group", name)
        if name in by_id:
            return ("beat", name)
        raise SceneError(f"{where}: {who} is timed from {name!r}, which is not a beat or group of this scene "
                         f"({', '.join(sorted(list(by_id) + list(groups)))})")

    def end_of(key):
        if key[0] == "group":
            return max(node_time(("beat", m)) + span(by_id[m]) for m in groups[key[1]]["members"])
        return node_time(key) + span(by_id[key[1]])

    def resolve(anc, who):
        if anc is None:
            return 0.0
        if anc[0] == "at":
            return anc[1]
        if anc[0] == "cue":
            if not isinstance(cues.get(anc[1]), dict):
                raise SceneError(f"{where}: {who} is timed at \"@{anc[1]}\", which is not one of the scene's `cues` "
                                 f"({', '.join(sorted(cues)) or 'none declared'})")
            return node_time(("cue", anc[1])) + anc[2]
        if anc[0] == "after":
            return end_of(ref(anc[1], who)) + anc[2]
        return node_time(ref(anc[1], who)) + anc[2]

    for name in list(cues):
        node_time(("cue", name))            # (a cue nobody uses is still checked)
    rel = {b["id"]: node_time(("beat", b["id"])) for b in nbs}
    for b in nbs:
        if rel[b["id"]] < -1e-9:
            raise SceneError(f"{where}: beat {b['id']!r} resolves to {rel[b['id']]:.2f} s, before the scene starts")
        b["at"] = round(t0 + rel[b["id"]], 3)
        for k in ("after", "with", "gap", "offset"):
            b.pop(k, None)
    return {"groups": {g: [round(t0 + rel[m], 3) for m in v["members"]] for g, v in groups.items()},
            "cues": {c: round(t0 + memo[("cue", c)], 3) for c in cues}}


# ── travel that takes the time its distance asks (2026-12, H4 + H5) ──────────────────────────────
# Where every element a travel names rests, in slide px (its centre), measured on the resting slide.
CENTRES_JS = r"""
(sels) => {
  const root = document.getElementById('slide'); if (!root) return {};
  const sr = root.getBoundingClientRect(), k = (root.offsetWidth ? sr.width / root.offsetWidth : 1) || 1, out = {};
  sels.forEach(s => { try { const el = root.querySelector(s); if (!el) return; const r = el.getBoundingClientRect();
    out[s] = [(r.left + r.width / 2 - sr.left) / k, (r.top + r.height / 2 - sr.top) / k]; } catch (e) {} });
  return out;
}
"""
DWELL_FLOOR = 0.12       # a travel's dwell at a stop is a hold: the fitter takes it down to this before it shortens a move (H5)


def travel_selectors(scene):
    """The selectors whose rests a scene's hopping travels are measured from (H4)."""
    out = []
    for b in scene.get("beats") or []:
        if not (isinstance(b, dict) and b.get("effect") == "travel") or b.get("along") or (b.get("straight") and not b.get("token")):
            continue
        for v in [b.get("token"), b.get("start"), b.get("sel")] + list(b.get("waypoints") or []):
            v = v[0] if isinstance(v, list) and v else v
            if isinstance(v, str):
                out.append(split_edge(v)[0])
    return sorted(set(out))


def travel_hops(b, geo):
    """A hopping travel (waypoints, bowed legs — not `straight`, not `along`, which run at a speed) →
    [(the fixed hop time, the hop's length in slide px)], one per hop the runtime makes: stops joined by
    `via` are one hop, a token's run home is the last. None when a rest is not measured."""
    if not (isinstance(b, dict) and b.get("effect") == "travel") or b.get("straight") or b.get("along"):
        return None
    wps = b.get("waypoints") if isinstance(b.get("waypoints"), list) else []
    def pt(s):
        s = s[0] if isinstance(s, list) and s else s
        return geo.get(split_edge(s)[0]) if isinstance(s, str) else None
    rest = pt(b["token"]) if b.get("token") else None
    begin = (pt(b["start"]) if b.get("start") else rest) if b.get("token") else pt(b.get("sel"))
    if not wps or not begin:
        return None
    leg, via = max(0.25, float(b.get("leg") or 0.55)), {int(x) for x in b.get("via") or []}
    out, cur, segs, dist = [], begin, 0, 0.0
    for k, w in enumerate(wps):
        p = pt(w)
        if not p:
            return None
        dist += math.hypot(p[0] - cur[0], p[1] - cur[1])
        cur, segs = p, segs + 1
        if k in via and k < len(wps) - 1:
            continue
        out.append((leg * (1 + 0.6 * (segs - 1)), dist * float(b.get("inset") or 1)))     # (A8: a deeper lap is drawn toward its hub)
        segs, dist = 0, 0.0
    if rest and math.hypot(cur[0] - rest[0], cur[1] - rest[1]) > 2:
        out.append((leg, math.hypot(cur[0] - rest[0], cur[1] - rest[1])))
    return out


def straight_runs(b, geo):
    """A straight token travel (`straight: true`, a vehicle at `speed`) -> the seconds of each run the
    runtime drives (motion.js tokenTravel `drive`: the distance at the cruise plus one ramp of
    <= 0.3 s), one per stop that is not `via`, the run home last. A travel from `start` with no stops
    is one run, start -> rest: it used to be counted as one fixed hop and a dwell (1.4 s) whatever the
    distance, so the beats after it overlapped a long drive. None when a rest is not measured."""
    if not (isinstance(b, dict) and b.get("effect") == "travel" and b.get("token") and b.get("straight")) or b.get("along"):
        return None
    def pt(s):
        s = s[0] if isinstance(s, list) and s else s
        return geo.get(split_edge(s)[0]) if isinstance(s, str) else None
    rest = pt(b["token"])
    begin = pt(b["start"]) if b.get("start") else rest
    if not rest or not begin:
        return None
    wps = b.get("waypoints") if isinstance(b.get("waypoints"), list) else []
    via = {int(x) for x in b.get("via") or []}
    spd = max(50.0, float(b.get("speed") or 700))
    def run(L):
        return 0.0 if L < 0.5 else L / spd + min(0.3, 0.5 * L / spd)
    out, cur, dist = [], begin, 0.0
    for k, w in enumerate(wps):
        p = pt(w)
        if not p:
            return None
        dist += math.hypot(p[0] - cur[0], p[1] - cur[1])
        cur = p
        if k in via:
            continue
        out.append(run(dist))
        dist = 0.0
    if math.hypot(cur[0] - rest[0], cur[1] - rest[1]) > 2:
        dist += math.hypot(cur[0] - rest[0], cur[1] - rest[1])
    if dist > 0:
        out.append(run(dist))
    return [round(x, 3) for x in out]


def scale_travel(directed, kept, scene, span, t0, budget_s, where="scene"):
    """Give each measured travel its distance-scaled hops (`legS`, H4) and keep the scene inside its
    budget — the pack's, or the time the scene took before the scaling, whichever is longer (H5): the
    dwells at the stops (holds) are taken down toward DWELL_FLOOR first; only when they are all there
    do the hops lose their scaling, toward their fixed time. → {"total0", "total", "dwell", "legs"}."""
    def total():
        trial = [dict(b) for b in directed]
        resolve_scene_times(trial, scene, span, t0, where)
        return max([b["at"] + span(b) for b in kept + trial] or [0.0])
    movers = [b for b in directed if b.get("_hops")]
    total0 = total()
    dwell0 = {id(b): float(b.get("dwell", 0.3)) for b in movers}

    def put(fd, fl):
        for b in movers:
            b["legS"] = [round(base * (1 + (distance_scale(d) - 1) * fl), 3) for base, d in b["_hops"]]
            if "dwell" in b or fd < 1:
                b["dwell"] = round(max(min(DWELL_FLOOR, dwell0[id(b)]), dwell0[id(b)] * fd), 3)
    limit = max(budget_s, total0)
    put(1.0, 1.0)
    fd, fl = 1.0, 1.0
    if total() > limit + 1e-3:
        lo, hi = 0.0, 1.0                    # holds first: the largest dwell factor that fits
        put(0.0, 1.0)
        if total() <= limit + 1e-3:
            for _ in range(24):
                mid = (lo + hi) / 2
                put(mid, 1.0)
                lo, hi = (mid, hi) if total() <= limit + 1e-3 else (lo, mid)
            fd = lo
        else:                                # dwells at their floor: then the moves give back their scaling
            fd, lo, hi = 0.0, 0.0, 1.0
            for _ in range(24):
                mid = (lo + hi) / 2
                put(0.0, mid)
                lo, hi = (mid, hi) if total() <= limit + 1e-3 else (lo, mid)
            fl = lo
        put(fd, fl)
    for b in movers:
        b.pop("_hops", None)
    return {"total0": round(total0, 3), "total": round(total(), 3), "dwell": round(fd, 3), "legs": round(fl, 3)}


# The morph gestures (2026-12, H8–H9). On one slide the state BEFORE is an element authored hidden
# (visibility: hidden): the static slide, the export and QA show the state after; only motion shows
# the change. A morph-box with `carry` instead of `from` asks the carried pair of that id to morph
# across the cut (carry_moves), and is no beat of this slide.
MORPH_SHOW_S = 0.3                # motion.js MORPH_SHOW_S: the state before comes in over this long
MORPH_HOLD_S = 0.6                # … and rests this long before it changes (a beat's `hold`)


def morph_sources(scene):
    """The selectors a scene morphs FROM on its own slide (morph-box `from`, morph `sel`)."""
    out = []
    for b in scene.get("beats") or []:
        if isinstance(b, dict) and b.get("effect") == "morph-box" and isinstance(b.get("from"), str) and not b.get("carry"):
            out.append(b["from"])
        elif isinstance(b, dict) and b.get("effect") == "morph" and isinstance(b.get("sel"), str):
            out.append(b["sel"])
    return sorted(set(out))


def morph_carries(scene):
    """The carry ids a scene asks to morph across the cut into its slide (morph-box with `carry`)."""
    return sorted({str(b["carry"]) for b in scene.get("beats") or []
                   if isinstance(b, dict) and b.get("effect") == "morph-box" and b.get("carry")})


def morph_refusal(b, before):
    """Why a morph-box beat cannot play on its slide, or None."""
    if b.get("effect") == "morph-box" and not b.get("carry"):
        if not isinstance(b.get("from"), str) or not isinstance(b.get("to"), str):
            return "give `from` (the state before) and `to` (the box it becomes), or `carry` (a carried pair's id) to morph across the cut"
        if b["from"] not in (before or ()):
            return (f"`{b['from']}` is on show at rest: on one slide the state before is authored hidden (visibility: hidden), "
                    "so the static slide shows `to` — or morph across the cut with `carry`")
        if b.get("contentIn") not in (None, "wipe", "fade"):
            return f"`contentIn` {b.get('contentIn')!r}: \"wipe\" (default) or \"fade\""
    if b.get("effect") == "morph":
        if not isinstance(b.get("sel"), str) or not isinstance(b.get("to"), str):
            return "give `sel` (the state before, its parts keyed with data-k) and `to` (the state after, keyed the same way)"
        if b["sel"] not in (before or ()):
            return (f"`{b['sel']}` is on show at rest: the state before is authored hidden (visibility: hidden), so the static slide — "
                    "and the DOM at the end — is `to`")
        ph = b.get("phases")
        if ph is not None and not (isinstance(ph, list) and len(ph) == 4 and all(isinstance(x, (int, float)) and 0 <= x <= 1 for x in ph)
                                   and ph[0] > 0 and ph[1] < ph[2] and ph[3] < 1):
            return (f"`phases` {ph!r}: four shares of the change, [out end, move start, move end, in start] — "
                    "e.g. [0.35, 0.2, 0.8, 0.65]: out ends after 0, the move starts before it ends, in starts before 1")
    return None


# ── the explain grammar (2026-12, H10) ─────────────────────────────────────────────────────────
# A RECIPE is a scene beat that stands for several (choreograph expands it before anything else):
#   {"effect": "explain", "at": 0.2, "steps": [{"write": "#t1"}, {"copyTo": ["#t1 .x", "#t2 .x"]},
#                                              {"circumscribe": "#t2 .result", "off": true}]}
# Each stage becomes one beat — `write` (lines or strokes draw), `copy-to` (a translate-only copy of
# the first element flies to the second and hands over), `circumscribe` (an outline in the pack's
# accent drawn round the element and taken off) — laid end to end with `gap` (0.3 s) between them,
# and every stage after the first opens a presenter step (the title tier and the first stage are
# step 1): one stage per key press when the deck steps, the whole explanation in one piece when it
# does not. An outline that stays (`off: false`) is refused: the static slide would not have it —
# draw it into the slide and `trace` it.
SCENE_RECIPES = ("explain", "repeat-deeper")
REPEAT_RECIPE = SCENE_RECIPES[1]

# ── loops that loop (A8, 2026-12): `repeat-deeper` ─────────────────────────────────────────────
# A cycle whose point is that it compounds is shown, not told: the lap runs once at full size, then
# once more, faster and drawn toward the hub, adding a layer as it passes.
#   {"id": "lap2", "effect": "repeat-deeper", "of": "lap", "scale": 0.6, "speed": 1.5,
#    "reveal": [null, "#inner-b", "#inner-c"] | "#inner-ring", "label": "#deeper-label", "step": true}
# `of` names the lap: one travel beat of the scene, or a list of them in order — a token born behind
# its source that hops its waypoints (not a `token` travel, which ends where its element rests, and
# not `along`). Each becomes a copy `<id>-<k>` with `inset` (the route drawn toward its hub by `scale`,
# 0.3–0.95: motion.js), `leg` and `dwell` divided by `speed` (1–3), no trail and no acknowledgement
# at the stops (they were met on the first lap): a deeper lap is a pass, not a second arrival.
# `reveal` adds the layer: a list beside the lap's waypoints becomes the copy's `onVisit` (each part
# appears as the token passes its stop); one selector fades in with the lap (`<id>-layer`). `label`
# lands last, REPEAT_HOLD_S after the lap (`<id>-label`, a fade): the recipe's point. The copies follow the lap
# (`after` its last beat, `gap` 0.2 s) unless the recipe gives its own anchor; `step` (default true)
# makes the deeper lap a presenter step of its own — a story over about 4.5 s is told in two presses.
# Refused by name: no `of`, an id that is not a hopping travel of this scene, a scale or speed out of range.
REPEAT_SCALE = (0.3, 0.95)
REPEAT_SPEED = (1.0, 3.0)
REPEAT_GAP_S = 0.2
REPEAT_HOLD_S = 0.4         # the stillness before the label, the recipe's point (story_score.py HOLD_MIN 0.3)


def expand_repeat(b, i, beats):
    """A `repeat-deeper` recipe beat → (the beats it stands for, None) or ([], why)."""
    rid = b.get("id") or f"d{i + 1}"
    of = b.get("of")
    ids = [of] if isinstance(of, str) else of if isinstance(of, list) and all(isinstance(x, str) for x in of) else None
    if not ids:
        return [], "give `of`: the id of the lap's travel beat (or a list of them, in order)"
    by_id = {x.get("id"): x for x in beats if isinstance(x, dict) and x.get("id")}
    laps = []
    for x in ids:
        t = by_id.get(x)
        if not t or t.get("effect") != "travel":
            return [], f"`{x}` is not a travel beat of this scene: a deeper lap re-runs a travel"
        if t.get("token") or t.get("along") or not isinstance(t.get("waypoints"), list) or not t["waypoints"]:
            return [], (f"`{x}` is a token or `along` travel, or has no waypoints: only a token born behind its source "
                        "that hops its waypoints runs a deeper lap (a token travel ends where its element rests)")
        laps.append(t)
    try:
        scale, speed = float(b.get("scale", 0.6)), float(b.get("speed", 1.5))
    except (TypeError, ValueError):
        return [], "`scale` and `speed` are numbers"
    if not REPEAT_SCALE[0] <= scale <= REPEAT_SCALE[1]:
        return [], f"`scale` {scale:g} — the deeper lap is drawn toward the hub by {REPEAT_SCALE[0]:g}–{REPEAT_SCALE[1]:g}"
    if not REPEAT_SPEED[0] <= speed <= REPEAT_SPEED[1]:
        return [], f"`speed` {speed:g} — the deeper lap runs {REPEAT_SPEED[0]:g}–{REPEAT_SPEED[1]:g}× the first"
    anchored = any(b.get(k) is not None for k in ("at", "after", "with"))
    out = []
    for k, t in enumerate(laps):
        nb = {key: v for key, v in t.items() if key not in ("id", "at", "after", "with", "offset", "gap", "onVisit", "trail", "legS",
                                                            "perStep", "step", "group")}
        nb.update(id=f"{rid}-{k + 1}", inset=round(scale, 3), trail=False,
                  leg=round(float(t.get("leg", 0.55)) / speed, 3), dwell=round(float(t.get("dwell", 0.3)) / speed, 3))
        rv = b.get("reveal")
        if k == 0 and isinstance(rv, list):
            nb["onVisit"] = rv
        if k == 0:
            if anchored:
                nb.update({key: b[key] for key in ("at", "after", "with", "offset", "gap") if b.get(key) is not None})
            else:
                nb.update(after=ids[-1], gap=REPEAT_GAP_S)
            if b.get("step", True):
                nb["step"] = True
        else:
            nb.update(after=out[-1]["id"], gap=0.0)
        out.append(nb)
    if isinstance(b.get("reveal"), str):
        out.append({"id": f"{rid}-layer", "role": "scene", "effect": "fade", "sel": b["reveal"], "with": out[0]["id"],
                    "offset": 0.3, "dur": 0.6})
    if isinstance(b.get("label"), str):
        out.append({"id": f"{rid}-label", "role": "scene", "effect": "fade", "sel": b["label"], "after": out[len(laps) - 1]["id"],
                    "gap": REPEAT_HOLD_S, "dur": 0.4})
    return out, None
EXPLAIN_DUR = {"write": 0.8, "copyTo": 0.7, "circumscribe": 1.0}
EXPLAIN_GAP_S = 0.3


def expand_recipes(scene):
    """→ (the scene with every recipe beat replaced by the beats it stands for, refusals [(id, recipe, why)])."""
    beats, refused = [], []
    for i, b in enumerate(scene.get("beats") or []):
        if not (isinstance(b, dict) and b.get("effect") in SCENE_RECIPES):
            beats.append(b)
            continue
        if b.get("effect") == REPEAT_RECIPE:           # (A8) a deeper lap of a travel already in the scene
            more, why = expand_repeat(b, i, scene.get("beats") or [])
            if why:
                refused.append((b.get("id") or f"d{i + 1}", b["effect"], why))
            beats += more
            continue
        rid, steps = b.get("id") or f"d{i + 1}", b.get("steps")
        if not isinstance(steps, list) or not steps:
            refused.append((rid, b["effect"], "give `steps`: stages in order, each {\"write\": sel}, {\"copyTo\": [from, to]} or {\"circumscribe\": sel}"))
            continue
        # (H1) a recipe timed by an anchor (`after` / `with` / "@cue"): its first stage takes the anchor,
        # each later stage comes `after` the one before by the recipe's gap — resolved with the scene
        anchored = b.get("after") is not None or b.get("with") is not None or isinstance(b.get("at"), str)
        t, gap, out, bad = (0.0 if anchored else float(b.get("at", 0) or 0)), float(b.get("gap", EXPLAIN_GAP_S)), [], None
        for k, st in enumerate(steps):
            kinds = [x for x in ("write", "copyTo", "circumscribe") if isinstance(st, dict) and x in st]
            if len(kinds) != 1:
                bad = f"stage {k + 1}: exactly one of `write`, `copyTo`, `circumscribe`"
                break
            kind = kinds[0]
            dur = float(st.get("dur", EXPLAIN_DUR[kind]))
            nb = {"id": f"{rid}-{k + 1}", "role": b.get("role", "scene"), "at": round(t, 3), "dur": round(dur, 3)}
            if kind == "write":
                if not isinstance(st["write"], (str, list)):
                    bad = f"stage {k + 1}: `write` takes a selector (or a list of them)"
                    break
                nb.update(effect="write", sel=st["write"])
                if isinstance(st.get("stagger"), (int, float)):
                    nb["stagger"] = st["stagger"]
            elif kind == "copyTo":
                pair = st["copyTo"]
                if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(x, str) for x in pair)):
                    bad = f"stage {k + 1}: `copyTo` takes [from, to], two selectors"
                    break
                nb.update(effect="copy-to", src=pair[0], sel=pair[1])
            else:
                off = st.get("off", True)
                if off not in (True, "fade"):
                    bad = (f"stage {k + 1}: `circumscribe` is always taken off (`off`: true draws it off, \"fade\" fades it) — "
                           "an outline that stays must be in the slide itself: draw it there and `trace` it")
                    break
                nb.update(effect="circumscribe", sel=st["circumscribe"], off=off)
            if k:
                nb["step"] = True
            if anchored:
                nb.pop("at")
                if k:
                    nb.update({"after": out[-1]["id"], "gap": round(gap, 3)})
                else:
                    nb.update({key: b[key] for key in ("after", "with", "at", "offset") if b.get(key) is not None})
            out.append(nb)
            t += dur + gap
        if bad:
            refused.append((rid, b["effect"], bad))
            continue
        beats += out
    return dict(scene, beats=beats), refused


def apply_scene(spec, scene, resolved, d_base, carried=None, texty=None, before=None, geo=None):
    """Merge a director scene into an auto spec. `keep` roles stay as the opening (eyebrow, title,
    the side panel…); every other auto beat is replaced by the scene's beats, which start when
    the kept beats are done and run on their own clock (a story takes the time it takes).

    `carried`: the path selectors of this slide's [data-carry] elements. The auto beat that owns
    one stays too, unless a scene beat names the element, something inside it or what holds it
    (then the director owns it). Without it, a carried element no scene beat names had no beat
    at all: entered by a jump, or with reduced motion, it sat on stage from frame 0 while the
    scene built (1.9.1). It does not move the scene's start: that is still set by the kept roles."""
    scene, rec_refused = expand_recipes(scene)          # (a recipe — explain — is the beats it stands for)
    for rid_, eff_, why_ in rec_refused:
        spec.setdefault("_beat_refused", []).append((rid_, eff_, why_))
    # `keep` names the auto roles that stay; an empty list keeps none (until 2026-12-14 `[]` read as
    # "not given" and kept the default roles, so a director asked for `["title"]` to get less)
    keep = set(scene["keep"]) if isinstance(scene.get("keep"), list) else {"eyebrow", "title", "subtitle"}
    kept = [b for b in spec["beats"] if b["role"] in keep and b["role"] != "emphasis"]
    kept_end = max((b["at"] + b["dur"] + b.get("stagger", 0) * max(0, b.get("n", 1) - 1) for b in kept), default=0.0)
    t0 = round(kept_end * 0.6 + float(scene.get("offset", 0.0)), 3)

    def conv(v):
        if isinstance(v, str):
            paths = resolved.get(v) or []
            return paths[0] if len(paths) == 1 else (paths if paths else v)
        if isinstance(v, list):
            flat = []
            for x in v:
                r = resolved.get(x) if isinstance(x, str) else None
                flat += r if r else ([x] if isinstance(x, str) else [])
            return flat
        return v

    if carried:
        sels = lambda v: v if isinstance(v, list) else [v]
        # (a travel that moves an element — `token` — does not bring it in: its own beat or the carry does)
        named = [x for b in scene.get("beats", []) if not (b.get("effect") == "travel" and b.get("token") and (b.get("sel") in (None, b.get("token"))))
                 for x in sels(conv(b.get("sel")))]
        for t in carried:
            if any(_carry_related(x, t) for x in named):
                continue                    # the director owns it
            kept += [b for b in spec["beats"] if b not in kept and b["role"] != "emphasis"
                     and any(_carry_related(x, t) for x in sels(b.get("sel")))]
    dropped = [b for b in spec["beats"] if b not in kept]

    beats = list(kept)
    directed = []                       # the scene's own beats (H1: their anchors are resolved below)
    for i, b in enumerate(scene.get("beats", [])):
        if isinstance(b, dict) and isinstance(b.get("group"), (dict, list)):
            continue                    # a group times its members; it is no beat of its own (H1)
        if b.get("effect") in TURN_EFFECTS:
            why = turn_refusal(b, texty)
            if why:
                spec.setdefault("_beat_refused", []).append((b.get("id") or f"d{i + 1}", b.get("effect"), why))
                continue
        if b.get("effect") == "morph-box":
            if b.get("carry"):
                continue                    # the carried pair of that id morphs across the cut (plan_carries): no beat here
            why = morph_refusal(b, before)
            if why:
                spec.setdefault("_beat_refused", []).append((b.get("id") or f"d{i + 1}", b.get("effect"), why))
                continue
            b = dict({k: v for k, v in b.items() if k not in ("from", "to")}, sel=b["to"], src=b["from"])
        if b.get("effect") == "morph":
            why = morph_refusal(b, before)
            if why:
                spec.setdefault("_beat_refused", []).append((b.get("id") or f"d{i + 1}", b.get("effect"), why))
                continue
            b = dict({k: v for k, v in b.items() if k != "to"}, sel=b["to"], src=b["sel"])     # the DOM ends as `to`: the beat's element
        nb = dict(b)
        nb["id"] = b.get("id") or f"d{i + 1}"
        nb["role"] = b.get("role", "scene")
        if b.get("effect") == "travel" and b.get("token"):
            one = lambda v: (lambda r: r[0] if isinstance(r, list) and r else (r if isinstance(r, str) else v))(conv(v))
            nb["token"] = one(b["token"])
            # stops and the start may name an edge (`selector@top`): the element, and the edge kept beside it
            if isinstance(b.get("waypoints"), list):
                pairs = [split_edge(w) if isinstance(w, str) else (w, None) for w in b["waypoints"]]
                b = dict(b, waypoints=[w for w, _ in pairs])
                nb["waypoints_one"] = [one(w) for w, _ in pairs]
                if any(e for _, e in pairs):
                    nb["anchors"] = [e for _, e in pairs]
            if isinstance(b.get("start"), str):
                st_, ed_ = split_edge(b["start"])
                nb["start"] = one(st_)
                if ed_:
                    nb["startEdge"] = ed_
            # `along` is an ordered list of routes (one element each); `passable` is a set: a selector
            # stands for every element it matches ("#yard text" is every label, not the first one)
            if isinstance(b.get("along"), str):
                nb["along"] = one(b["along"])
            elif isinstance(b.get("along"), list):
                nb["along"] = [one(x) for x in b["along"] if isinstance(x, str)]
            if isinstance(b.get("passable"), (str, list)):
                flat = []
                for x in (b["passable"] if isinstance(b["passable"], list) else [b["passable"]]):
                    if isinstance(x, str):
                        r = conv(x)
                        flat += r if isinstance(r, list) else [r]
                nb["passable"] = flat
        nb["sel"] = conv(b.get("sel")) if b.get("sel") is not None else nb.get("token")
        if isinstance(b.get("src"), str):
            src_ = conv(b["src"])
            nb["src"] = src_[0] if isinstance(src_, list) and src_ else src_
        if isinstance(nb["sel"], list) and len(nb["sel"]) > 1:
            nb["n"] = len(nb["sel"])
        if "waypoints_one" in nb:
            nb["waypoints"] = nb.pop("waypoints_one")      # (one element per stop: its anchor stays beside it)
        elif "waypoints" in b:
            nb["waypoints"] = conv(b["waypoints"])
        if "onVisit" in b:
            nb["onVisit"] = [conv(x) for x in b["onVisit"]]
        if isinstance(b.get("events"), list):     # (H2) a trace's annotations, fired as the line's head passes their x
            nb["events"] = [dict(ev, sel=conv(ev["sel"])) for ev in b["events"] if isinstance(ev, dict) and isinstance(ev.get("sel"), str)]
        nb["at"] = b.get("at")          # (seconds, "@cue", or none beside `after` / `with`: resolved below, H1)
        nb["dur"] = round(float(b.get("dur", 0.4)), 3)
        if b.get("effect") == "spotlight" and isinstance(b.get("stops"), list):
            # named stops with their own holds (2026-12, A13): the beat lasts long enough for every
            # hold plus a leg of at least SPOT_LEG_S per stop and one to the emphasised word
            nb["stops"] = [x if isinstance(x, str) else {"word": str(x.get("word") or ""), "hold": round(max(0.0, float(x.get("hold") or 0)), 3)}
                           for x in b["stops"] if isinstance(x, str) or (isinstance(x, dict) and x.get("word"))]
            need = 0.2 + sum(x["hold"] for x in nb["stops"] if isinstance(x, dict)) + SPOT_LEG_S * (len(nb["stops"]) + 1)
            nb["dur"] = round(max(nb["dur"], need), 3)
        hops = travel_hops(b, geo) if geo else None
        if hops:
            nb["_hops"] = hops                   # (H4) [(the fixed hop time, its distance in slide px)]: scaled below
        runs = straight_runs(b, geo) if geo else None
        if runs is not None:
            nb["_runS"] = runs                   # a straight token travel's runs at its speed: its span below
        beats.append(nb)
        directed.append(nb)
    # the end of the scene: a travel beat lasts 0.4 + legs + dwells + 0.4
    def span(b):
        if b.get("effect") == "travel":
            if b.get("_runS") is not None:  # a straight token travel: its measured runs, a dwell at every stop that is not `via`
                via = {int(x) for x in b.get("via") or []}
                return sum(b["_runS"]) + float(b.get("dwell", 0.3)) * sum(1 for k in range(len(b.get("waypoints") or [])) if k not in via)
            if b.get("legS"):           # (H4) measured hops: exactly the runtime's clock (a dwell after every stop that is not `via`)
                via = {int(x) for x in b.get("via") or []}
                core = sum(b["legS"]) + float(b.get("dwell", 0.3)) * sum(1 for k in range(len(b.get("waypoints") or [])) if k not in via)
                return core if b.get("token") else 0.4 + core + 0.4
            if b.get("along") and not b.get("token"):
                return 0.25 + float(b.get("dur", 0.8)) + 0.5
            n = len(b.get("waypoints") or []) if isinstance(b.get("waypoints"), list) else 1
            if b.get("token"):          # the element itself: no birth, no fade; a last leg home to where it rests
                # (a straight or along run lasts length / speed: not known here — the runtime's timeline is the truth)
                n = max(n, len(b["along"]) if isinstance(b.get("along"), list) else (1 if b.get("along") else 0))
                return n * (float(b.get("leg", 0.55)) + float(b.get("dwell", 0.3))) + float(b.get("leg", 0.55))
            return 0.4 + n * (float(b.get("leg", 0.55)) + float(b.get("dwell", 0.3))) + 0.4
        if b.get("effect") == "focus-pull":
            return 0.45 + max(0.5, float(b.get("dur", 0.6))) + 0.6
        if b.get("effect") == "trace" and b.get("events"):
            return b["dur"] + TRACE_EVENT_S        # (H2) an event the head reaches last fades in after the line has landed
        if b.get("effect") in ("morph-box", "morph"):
            return MORPH_SHOW_S + max(0.0, float(b.get("hold", MORPH_HOLD_S))) + max(0.2, float(b.get("dur", 0.6)))
        return b["dur"] + b.get("stagger", 0) * max(0, b.get("n", 1) - 1)
    if any(b.get("_hops") for b in directed):
        scale_travel(directed, kept, scene, span, t0, spec.get("budget_ms", 0) / 1000.0, where=f"scene {scene.get('name') or 'director'!r}")
    resolve_scene_times(directed, scene, span, t0, where=f"scene {scene.get('name') or 'director'!r}")
    total = max((b["at"] + span(b) for b in beats), default=0.0)
    e = scene.get("emphasis")
    if isinstance(e, dict) and e.get("sel"):
        sel = conv(e["sel"])
        if isinstance(sel, list) and len(sel) == 1:
            sel = sel[0]                       # several focal elements stay a list: focus-pull keeps them all sharp
        # the point comes AFTER the last beat has landed (a reading beat of its own), not over it
        beats.append({"id": f"d{len(scene.get('beats', [])) + 1}", "role": "emphasis", "sel": sel,
                      "effect": e.get("effect", "focus-pull"), "at": round(total + float(scene.get("emphasisGap", 0.35)), 3), "dur": float(e.get("dur", d_base))})
        spec["emphasis"] = {"sel": sel if isinstance(sel, str) else sel[0], "from": "director"}
        total = max(total, beats[-1]["at"] + span(beats[-1]))
    for b in beats:
        b.pop("_runS", None)
    spec["beats"] = beats
    loops, refused = scene_idle(scene, conv, texty)
    if loops:
        spec["idle"] = list(spec.get("idle") or []) + loops
    if refused:
        spec["_idle_refused"] = refused
    spec["total_ms"] = int(round(total * 1000))
    spec["budget_ms"] = max(spec.get("budget_ms", 0), spec["total_ms"])
    spec["peak_moving"], spec["moving"] = concurrency([b for b in beats if b["role"] != "emphasis"])   # reported, never enforced: a scene is authored
    spec["scene"] = scene.get("name") or "director"
    spec["steps"] = []                      # a directed scene is told in one piece — unless it says how to step (below)
    spec.pop("_steps", None)
    sst = scene_steps(scene, beats)
    if sst:
        spec["_steps"] = {"steps": sst, "score": 100, "kind": "scene"}
        spec["scene_steps"] = True
    spec["effects"] = dict(spec.get("effects") or {}, scene=f"{len(scene.get('beats', []))} directed beats, {len(dropped)} auto beats replaced")
    return spec


def token_legs(b):
    """How many legs a token travel has, one per presenter step when it is stepped: every stop that is
    not `via`, every `along` path, and the run home (the rest is never a listed stop). None: not a token travel."""
    if not (isinstance(b, dict) and b.get("effect") == "travel" and b.get("token")):
        return None
    via = set(b.get("via") or [])
    wps = b.get("waypoints") if isinstance(b.get("waypoints"), list) else []
    paths = b["along"] if isinstance(b.get("along"), list) else ([b["along"]] if b.get("along") else [])
    return (len(paths) if paths else sum(1 for k in range(len(wps)) if k not in via)) + 1


def scene_steps(scene, beats):
    """Presenter steps a scene asks for (2026-12): its own `steps` (lists of beat ids and `id#k` atoms — a
    token travel's legs are its members, `loop#2` is its second leg), step boundaries (`step: true` on a
    beat, or a flat `steps` list of the beat ids that open a step), or `perStep: true` on a token travel:
    step 1 is every other beat, then one leg per key press, the scene's emphasis with the last. None when it
    asks for none, or for more than STEP_MAX (then the scene plays in one piece)."""
    if isinstance(scene.get("steps"), list) and scene["steps"] and all(isinstance(x, list) for x in scene["steps"]):
        return [[str(a) for a in st] for st in scene["steps"]]
    # Step boundaries (2026-12, A16): a beat that opens a step — `step: true` on the beat, or its id in a
    # flat `steps` list ("steps": ["d3", "d5"]). Step 1 is every beat before the first boundary (the kept
    # title tier with it), each boundary takes the beats after it up to the next, the scene's emphasis
    # comes with the last step. Fewer than two steps, or more than STEP_MAX: none (the scene plays whole).
    flat = scene.get("steps") if isinstance(scene.get("steps"), list) and all(isinstance(x, str) for x in scene["steps"]) else []
    opens = {b["id"] for b in beats if b.get("role") != "emphasis" and (b.get("step") is True or b["id"] in flat)}
    if opens:
        out, cur = [], []
        for b in beats:
            if b.get("role") == "emphasis":
                continue
            if b["id"] in opens and cur:
                out.append(cur)
                cur = []
            cur.append(b["id"])
        out.append(cur)
        out[-1] += [b["id"] for b in beats if b.get("role") == "emphasis"]
        return out if STEP_MIN <= len(out) <= STEP_MAX else None
    per = [b for b in beats if b.get("perStep") and token_legs(b)]
    if not per:
        return None
    tb = per[0]
    legs = token_legs(tb)
    if 1 + legs > STEP_MAX:
        return None
    last = [b["id"] for b in beats if b.get("role") == "emphasis"]
    first = [b["id"] for b in beats if b is not tb and b["id"] not in last]
    out = [first] + [[f"{tb['id']}#{k}"] for k in range(1, legs + 1)]
    out[-1] += last
    return out


# ── spec building (pure Python; testable without a browser) ──────────────────

def _words(s):
    return {w for w in re.findall(r"[a-z0-9%€$]{3,}", (s or "").lower())}


# Words that say nothing about WHICH element the brief means. They counted as overlap: on the
# minimalist example deck (2026-12-14) "The March – August listening bar; nothing else competes
# with it" met the title "Six months of listening redraws…" on {the, listening} = 2/8, exactly
# the 0.25 bar, and the title was recorded as the emphasis of a slide whose point is a bar.
EMPHASIS_STOP = {"the", "and", "with", "for", "its", "this", "that", "then", "than", "from", "into", "onto",
                 "over", "are", "was", "were", "has", "have", "had", "not", "nothing", "else", "all", "any",
                 "our", "their", "them", "they", "there", "which", "what", "when", "where", "who", "will",
                 "would", "should", "can", "could", "each", "only", "just", "also", "very", "more", "most",
                 "less", "beneath", "below", "above", "directly", "read", "across", "competes", "it's"}
# "Emphasis: The title" (the brief means the slide's title, whatever its words)
TITLE_REF_RE = re.compile(r"^\W*(?:the\s+)?(?:slide(?:'s)?\s+)?(?:title|headline)\b", re.I)


def match_emphasis(emphasis_text, candidates, font_of=None):
    """Best region for the brief's `Emphasis:` sentence by word overlap (ties → larger type);
    None below 0.25. Words that name no element (EMPHASIS_STOP) do not count, and one shared word
    counts only when it is the candidate's whole text; a sentence that names the title ("The
    title") takes the title candidate."""
    if TITLE_REF_RE.match(emphasis_text or ""):
        t = next((c for c in candidates if c.get("role") in ("title", "hero-title")), None)
        if t:
            return t["sel"]
    want = _words(emphasis_text) - EMPHASIS_STOP
    if not want:
        return None
    font_of = font_of or {}
    best, score = None, (0.0, 0.0)
    for c in candidates:
        have = _words(c.get("text")) - EMPHASIS_STOP
        if not have:
            continue
        inter = len(want & have)
        # one shared word names an element only when that is all of it ("23%", a one-word label);
        # one word in common with a seven-word title is a coincidence, not a reference
        if inter < 2 and inter < len(have):
            continue
        s = (inter / max(1, min(len(want), len(have))), float(font_of.get(c["sel"], 0)))
        if s > score:
            best, score = c, s
    return best["sel"] if best and score[0] >= 0.25 else None


def pick_effect(role_effects, role, slide_n, prev_choice=None, variety="rotate", fallback="fade"):
    """The pack binds a role to one effect or to a LIST of variants. With variety=rotate the
    variant turns with the slide number and never repeats the previous slide's choice for the
    same role, so two consecutive slides never construct the same way; variety=fixed takes the
    first entry (a brand that wants one gesture everywhere)."""
    v = role_effects.get(role, fallback)
    if isinstance(v, str):
        return v
    if not v:
        return fallback
    if variety == "fixed" or len(v) == 1:
        return v[0]
    i = (int(slide_n or 0) + sum(ord(c) for c in role)) % len(v)
    if v[i] == prev_choice:
        i = (i + 1) % len(v)
    return v[i]


def _span(b):
    """How long a beat occupies the stage: its duration plus the spread of its members."""
    n = b.get("n", 1)
    order = b.get("order")
    spread = (max(order) if order else max(0, n - 1)) * b.get("stagger", 0)
    return b["dur"] + spread


HOLD_POINT_S = (0.3, 0.5)     # the stillness before the point on an auto-planned slide (A6): the personality's holdMs, clamped here


def hold_before_point(beats, point, want, budget_s, keep=("title", "eyebrow", "subtitle")):
    """Leave `want` seconds of stillness between the end of everything else on the slide and the
    point itself, inside the slide's budget (2026-12, A6). The fitter scaled the
    hold the planner left with every other time (0.3 s became 0.15–0.20 on Brinewright 07, 09, 10)
    and could slide the point back over the build. First the point moves later, if the budget
    has room; else the build before it is compressed toward 0 (titles, eyebrows and counts keep
    their times: the title is on stage by 0.5 s, a count reads as one), durations floored at
    0.2 s. → the hold achieved (s), in place. A point that cannot have it all gets what fits."""
    if not point or point not in beats:
        return None
    before = [b for b in beats if b is not point]      # everything else lands first: the point is last
    if not before:
        return None
    end = lambda bs: max([b["at"] + _span(b) for b in bs] or [0.0])
    prev_end = end(before)
    if point["at"] - prev_end >= want - 1e-3:
        return round(point["at"] - prev_end, 3)
    latest = budget_s - _span(point)               # the latest the point may start
    if latest - prev_end < want:
        fixed = [b for b in before if b["role"] in keep or b.get("effect") == "count-up"]
        free = [b for b in before if b not in fixed]
        fixed_end, free_end = end(fixed), end(free)
        if fixed_end > latest - want + 1e-6:
            # (H5) the hold is a floor and the fitter keeps every move's length: a title still arriving
            # where the hold must be is shortened (never below 0.3 s; it keeps its start)
            for b in fixed:
                if b.get("effect") != "count-up" and b["at"] + _span(b) > latest - want + 1e-6:
                    b["dur"] = round(max(min(b["dur"], 0.3), latest - want - b["at"] - (_span(b) - b["dur"])), 3)
            fixed_end = end(fixed)
        target = max(fixed_end, latest - want)
        if free and free_end > target > 0:
            f = target / free_end
            for _ in range(4):
                for b in free:
                    b["at"] = round(b["at"] * f, 3)
                    b["dur"] = round(max(0.2, b["dur"] * f), 3)
                    if "stagger" in b:
                        b["stagger"] = round(b["stagger"] * f, 3)
                free_end = end(free)
                if free_end <= target + 1e-3:
                    break
                f = target / free_end
            for b in free:                  # (a duration at its floor can still end past the target: it starts earlier)
                if b["at"] + _span(b) > target + 1e-3:
                    b["at"] = round(max(0.0, target - _span(b)), 3)
        prev_end = end(before)
    point["at"] = round(max(point["at"], min(prev_end + want, max(prev_end, latest))), 3)
    return round(point["at"] - prev_end, 3)


FLEX_GAP_MIN = 0.5       # the offsets between beat starts inside a phrase (and staggers) compress to half before a move shortens (H5)


def _phrases(beats):
    """Beats whose times overlap in a chain form one phrase → [[beat…]] in time order."""
    out, end = [], None
    for b in sorted(beats, key=lambda x: x["at"]):
        if out and b["at"] < end - 1e-6:
            out[-1].append(b)
            end = max(end, b["at"] + _span(b))
        else:
            out.append([b])
            end = b["at"] + _span(b)
    return out


def flex_fit(beats, budget, point=None, hold_floor=None):
    """Fit an auto plan into `budget` seconds by taking time from holds and gaps first (2026-12, H5;
    anatomy-reveal's retiming: "a longer film breathes instead of slow motion"):
      1. the stillness between phrases (a hold) shrinks toward 0 — the one before the point only to
         `hold_floor` (HOLD_POINT_S[0]: the 0.3 s before the point is a floor);
      2. then the offsets between beat starts inside a phrase, and the staggers between members,
         shrink toward FLEX_GAP_MIN of themselves.
    No duration changes here: the caller shortens moves only if the plan is still over. In place;
    → the total (s)."""
    if not beats:
        return 0.0
    hold_floor = HOLD_POINT_S[0] if hold_floor is None else hold_floor
    end = lambda bs: max(b["at"] + _span(b) for b in bs)
    tot = end(beats)
    if tot <= budget + 1e-6:
        return tot
    ph = _phrases(beats)
    first = ph[0][0]["at"]
    holds = [max(0.0, p[0]["at"] - end(q)) for q, p in zip(ph, ph[1:])]
    floors = [min(h, hold_floor) if point is not None and any(b is point for b in p) else 0.0 for h, p in zip(holds, ph[1:])]
    offs = [[(b, b["at"] - p[0]["at"]) for b in p] for p in ph]
    stag = {id(b): b.get("stagger") for p in ph for b in p if b.get("stagger")}

    def lay(fh, fg):
        t = first
        for k, p in enumerate(offs):
            if k:
                t += floors[k - 1] + (holds[k - 1] - floors[k - 1]) * fh
            for b, o in p:
                b["at"] = round(t + o * fg, 3)
                if id(b) in stag:
                    b["stagger"] = round(stag[id(b)] * fg, 3)
            t = end([b for b, _ in p])
        return end(beats)
    if lay(0.0, 1.0) <= budget + 1e-6:            # holds alone can pay: the largest share of them kept
        lo, hi = 0.0, 1.0
        for _ in range(24):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if lay(mid, 1.0) <= budget + 1e-6 else (lo, mid)
        return lay(lo, 1.0)
    # the gaps: never past the 1/3 rule (no more than a third of the elements in motion at once,
    # at least 4 — or what the plan already had), which the retiming above has just bought
    peak0, moving = concurrency(beats)
    cap = max(peak0, 4, -(-moving // 3))
    floor = FLEX_GAP_MIN
    lay(0.0, floor)
    if concurrency(beats)[0] > cap:
        lo, hi = FLEX_GAP_MIN, 1.0                # the tightest gaps that keep the rule
        for _ in range(16):
            mid = (lo + hi) / 2
            lay(0.0, mid)
            lo, hi = (lo, mid) if concurrency(beats)[0] <= cap else (mid, hi)
        floor = hi
    if lay(0.0, floor) > budget + 1e-6:
        # holds and gaps together cannot pay: the gaps stay as they were and the caller scales the
        # moves with their gaps (one ratio, so the 1/3 rule the retiming bought still holds)
        return lay(0.0, 1.0)
    lo, hi = floor, 1.0
    for _ in range(24):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if lay(0.0, mid) <= budget + 1e-6 else (lo, mid)
    return lay(0.0, lo)


def enclosing_beat(beats, sel):
    """(beat, member) for a target that is no beat's own: the nearest beat whose element — or one of
    whose members — contains it (a word in the title, a line inside a card). None when nothing does."""
    if not isinstance(sel, str):
        return None
    best = None
    for b in beats:
        for s in _sels(b):
            if isinstance(s, str) and sel.startswith(s + " > ") and (best is None or len(s) > len(best[1])):
                best = (b, s)
    return best


def _boxes_of(r):
    """Per-member boxes of a region when they line up with its selectors (else None)."""
    if isinstance(r.get("sel"), list):
        bx = r.get("boxes")
        return list(bx) if bx and len(bx) == len(r["sel"]) else None
    return [r["box"]] if r.get("box") else None


def member_order(r):
    """Stagger order for a group's members, as multiples of the stagger: a grid cascades in
    reading order with a third of a step added per row (LottieFiles' +20 ms per row); a large
    group (> 8) staggers by distance from its reading origin, so the feel is constant whatever
    the count (iart). None → the runtime's start / center / edges order applies."""
    bxs = _boxes_of(r)
    sels = r.get("sel")
    if not isinstance(sels, list) or not bxs or len(sels) < 4:
        return None
    if len(sels) > 8:
        x0, y0 = min(b["x"] for b in bxs), min(b["y"] for b in bxs)
        dist = [math.hypot(b["x"] - x0, b["y"] - y0) for b in bxs]
        mx = max(dist) or 1.0
        return [round(dd / mx * (len(sels) - 1), 2) for dd in dist]
    rows = {}
    for i, b in enumerate(bxs):
        rows.setdefault(int(round(b["y"] / 40.0)), []).append(i)
    if len(rows) < 2 or max(len(v) for v in rows.values()) < 2:
        return None
    order = [0.0] * len(sels)
    for ri, key in enumerate(sorted(rows)):
        members = sorted(rows[key], key=lambda i: bxs[i]["x"])
        for ci, i in enumerate(members):
            order[i] = round(ri * (len(members) + 0.33) + ci, 2)
    return order


_NUM_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def _is_ordinal(text):
    """True for a step number or zero-padded label ('01', '6', '3'), False for a quantity."""
    text = (text or "").strip()
    m = _NUM_RE.search(text)
    if not m:
        return True
    raw = m.group(0)
    if re.match(r"^0\d", raw):
        return True
    return text == raw and "." not in raw and abs(float(raw.replace(",", ""))) <= 20


def pair_columns(regions):
    """Two groups with the same member count whose members line up in columns (a header row of
    boxes over a body row of boxes, no wrapper around each column) become column singles in
    reading order: header 1, body 1, header 2, body 2 … The retiming lands a body after its header
    and the next column after the previous one."""
    groups = [r for r in regions if isinstance(r.get("sel"), list) and _boxes_of(r) and r.get("n", 0) >= 2]
    pairs, used = [], set()
    for i, a in enumerate(groups):
        for b in groups[i + 1:]:
            if a["n"] != b["n"] or a["n"] > 4 or id(a) in used or id(b) in used:
                continue
            ba, bb = _boxes_of(a), _boxes_of(b)
            ia = sorted(range(a["n"]), key=lambda k: (round(ba[k]["x"] / 40), ba[k]["y"]))
            ib = sorted(range(b["n"]), key=lambda k: (round(bb[k]["x"] / 40), bb[k]["y"]))
            ok, top = True, None
            for ka, kb in zip(ia, ib):
                A, B = ba[ka], bb[kb]
                ov = min(A["x"] + A["w"], B["x"] + B["w"]) - max(A["x"], B["x"])
                lo, hi = (A, B) if A["y"] < B["y"] else (B, A)
                gap = hi["y"] - (lo["y"] + lo["h"])
                if ov < 0.8 * min(A["w"], B["w"]) or A["w"] < 120 or gap < -8 or gap > 90:
                    ok = False
                    break
                t = A["y"] < B["y"]
                if top is None:
                    top = t
                elif top != t:
                    ok = False
                    break
            if ok:
                pairs.append((a, b, ia, ib, top))
                used.add(id(a)); used.add(id(b))
    if not pairs:
        return regions
    heads = {id(p[0] if p[4] else p[1]): p for p in pairs}
    out = []
    for r in regions:
        if id(r) in heads:
            a, b, ia, ib, top = heads[id(r)]
            head, body, ih, ibd = (a, b, ia, ib) if top else (b, a, ib, ia)
            bh, bbx = _boxes_of(head), _boxes_of(body)
            for c, (kh, kb) in enumerate(zip(ih, ibd)):
                out.append({"role": head["role"], "sel": head["sel"][kh], "box": bh[kh], "text": "", "col": [c, 0]})
                out.append({"role": body["role"], "sel": body["sel"][kb], "box": bbx[kb], "text": "", "col": [c, 1]})
        elif id(r) in used:
            continue
        else:
            out.append(r)
    return out


def _vertical(r):
    """True when a group's members are stacked top to bottom (a list, a column of cards)."""
    bxs = _boxes_of(r)
    if not bxs or len(bxs) < 2:
        return False
    xs = max(b["x"] for b in bxs) - min(b["x"] for b in bxs)
    ys = max(b["y"] for b in bxs) - min(b["y"] for b in bxs)
    return ys > xs


def _tall(r):
    bxs = _boxes_of(r) or ([r["box"]] if r.get("box") else [])
    return bool(bxs) and all(b["h"] > 1.2 * b["w"] for b in bxs)


def _below(k, b):
    """Is box b the caption directly under box k (same column, just beneath)?"""
    if not k or not b:
        return False
    ov = min(k["x"] + k["w"], b["x"] + b["w"]) - max(k["x"], b["x"])
    if ov < 0.5 * min(k["w"], b["w"]):
        return False
    return k["y"] + k["h"] - 12 <= b["y"] <= k["y"] + k["h"] + 90


TITLE_TIER_ROLES = ("eyebrow", "title", "subtitle")


def _path_related(a, b):
    """Two positional paths name the same element or one holds the other."""
    return a == b or a.startswith(b + " >") or b.startswith(a + " >")


def order_join_first(beats, join_sels):
    """`beats` with every body beat that brings a joined element (`join_sels`, positional paths)
    moved to the front of the body, after the title tier; the rest keep their order."""
    def joined(b):
        return b.get("role") not in TITLE_TIER_ROLES and any(_path_related(x, j) for x in _sels(b) for j in join_sels)
    hit = [b for b in beats if joined(b)]
    if not hit:
        return list(beats)
    head = [b for b in beats if b.get("role") in TITLE_TIER_ROLES]
    rest = [b for b in beats if b not in head and b not in hit]
    return head + hit + rest


def retime(beats, overlap, t0):
    """Waterfall timing: each beat starts inside the previous one (a new tier waits a little
    longer). Counters run one after another — the eye reads one moving number at a time."""
    t, last_tier = t0, None
    for i, b in enumerate(beats):
        tier = TIER.get(b["role"], 4)
        if i > 0:
            prev = beats[i - 1]
            if b.get("col") and prev.get("col") and prev["col"][0] == b["col"][0]:
                t = prev["at"] + 0.3                                  # a column's body follows its header
            elif b.get("col") and prev.get("col"):
                t = prev["at"] + max(0.45, _span(prev) * 0.8)         # the next column once this one has landed
            else:
                if b["role"] == "kpi" and prev["role"] == "kpi" and b["effect"] == "count-up":
                    f = 0.6
                else:
                    f = overlap[0] if tier != last_tier else overlap[1]
                t = prev["at"] + _span(prev) * f
        b["at"] = round(t, 3)
        last_tier = tier


def concurrency(beats, slot=0.05):
    """(peak, total): the most elements in motion in any 50 ms slot, and how many move at all.
    The 1/3 rule (LottieFiles): with 3+ elements, no more than a third moving at once."""
    spans, total = [], 0
    for b in beats:
        n = b.get("n", 1) if isinstance(b.get("sel"), list) else 1
        order = b.get("order")
        for i in range(n):
            s = b["at"] + (order[i] if order and i < len(order) else i) * b.get("stagger", 0)
            spans.append((s, s + b["dur"]))
        total += n
    if not spans:
        return 0, 0
    end = max(e for _, e in spans)
    peak, t = 0, 0.0
    while t <= end:
        peak = max(peak, sum(1 for s, e in spans if s <= t < e))
        t += slot
    return peak, total


def build_spec(classified, pack_motion, file, template, body_hash, emphasis_text=None,
               slide_override=None, want_steps=None, slide_n=0, prev_choices=None, variety=None, hero=False,
               link=None, deck=None, prev=None, canvas=None, chart_notes=None, join_first=None):
    """Order, time and name the beats. Returns the per-slide spec dict.
    `prev_choices` ({role: effect} from the previous slide) is updated in place so the
    rotation remembers what the deck just did. `link` is the narrative's connective to the
    previous slide (and-also | therefore | but | proof | new-act): it picks the cut in.
    `deck` is the deck-wide memory ({"hero": {file: effect}, "order": [files]}, updated in
    place): which slides have spent the deck's hero-gesture budget. `prev` is the slide before
    this one in the deck ({"file", "regions"}): what sits in the same place on both is carried
    across the cut instead of being built again. `want_steps`: False = this slide is never
    stepped, True = the owner asked for it (first in line for the deck's step budget), None = the
    layout decides. The candidate grouping is returned under "_steps"; select_steps() turns the
    ones the deck can afford into "steps"."""
    m = pack_motion
    lang = language_of(m)
    variety = variety or m.get("variety", "rotate")
    prev_choices = prev_choices if prev_choices is not None else {}
    durs = m.get("durationMs") or {}
    d = {k: (durs.get(k, v) or v) / 1000.0 for k, v in (("fast", 300), ("base", 450), ("slow", 700))}
    role_effects = m.get("roleEffects") or {}
    allowed = set(m.get("allowedEffects") or [])
    level = (slide_override.get("level") if slide_override else None) or m.get("level", "auto")
    cinematic = level == "cinematic"
    budget_ms = int(m.get("entranceBudgetMs", 1600))
    if cinematic:
        budget_ms = int(budget_ms * float(m.get("cinematicBudgetFactor", 1.4)))
    stagger_cap = int(m.get("staggerCapMs", 500)) / 1000.0
    transition_in = None
    overrides = m.get("templateOverrides") or {}
    stem = template or ""
    for key in (stem, re.sub(r"-(focal|asymmetric|compact|enhanced|featured|minimal|dark|classic|panel)$", "", stem)):
        if key and isinstance(overrides.get(key), dict):
            o = overrides[key]
            budget_ms = int(o.get("budgetMs", budget_ms))
            if cinematic and "budgetMs" in o:
                budget_ms = int(budget_ms * float(m.get("cinematicBudgetFactor", 1.4)))
            transition_in = o.get("transition_in", transition_in)
            break
    slide_override = slide_override or {}
    # The cut in carries the argument (iart presentation-video): slide override > the narrative's
    # connective to the previous slide > the template's override > the deck default. The first
    # slide has nothing before it, so a Link there is ignored.
    # A Link may carry the deck's direction for a cut that moves (`therefore:down` → push:down).
    link_key, _, link_dir = re.sub(r"[\s_]+", "-", str(link or "").strip().lower()).partition(":")
    link_used = link_key if link_key in LINK_TRANSITIONS and int(slide_n or 0) > 1 else None
    if link_used:
        transition_in = LINK_TRANSITIONS[link_used]
        if link_dir in CUT_DIRS and transition_in in DIRECTED_CUTS:
            transition_in = f"{transition_in}:{link_dir}"
    if slide_override.get("transition_in"):
        transition_in = slide_override["transition_in"]
    # The deck's one direction (deck-state `motion.cut_dir`, A11): a moving cut chosen by the Link or
    # by a slide override inherits it, unless it names its own (`push:up`). A template override and
    # the deck's own cut keep theirs; without the key nothing changes.
    deck_dir_ = (deck or {}).get("cut_dir")
    if deck_dir_ in CUT_DIRS and (link_used or slide_override.get("transition_in")) and transition_in in DIRECTED_CUTS:
        transition_in = f"{transition_in}:{deck_dir_}"
    transition_in = calm_transition(transition_in, lang)
    deck = deck if deck is not None else {}
    hero_map = deck.setdefault("hero", {})
    hero_map.pop(file, None)
    deck_order = deck.get("order") or []

    def hero_free():
        """May this slide still play a hero gesture? Budget left, and no neighbour has one."""
        if len(hero_map) >= int(lang.get("heroBudget", 1)):
            return False
        if file in deck_order:
            i = deck_order.index(file)
            return not any(deck_order[j] in hero_map for j in (i - 1, i + 1) if 0 <= j < len(deck_order))
        return deck.get("last") not in hero_map

    regions = [r for r in classified.get("regions", []) if r.get("sel")]
    drawn = []          # charts drawn at run time that are planned by their parts (their fingerprints)
    regions, charts = split_charts(regions)        # a marked chart is planned by its parts, on its own clock (place_charts below)
    if charts:                                     # … and its beats count toward the slide's beat cap
        m = dict(m, maxBeats=max(4, int(m.get("maxBeats", MAX_BEATS)) - sum(len(plan_chart(c)[0]) for c in charts)))
    # order: tier, then row (24 px tolerance), then x
    def key(r):
        b = r.get("box") or {}
        return (TIER.get(r["role"], 4), round((b.get("y", 0)) / 24.0), b.get("x", 0))
    regions.sort(key=key)
    # An ordinal label ("01", "6", a bare step number) is not a statistic: it never counts and
    # never grows — it appears as a mark, one after another, after its card (Roman liked the
    # numbers arriving one by one). Only a quantity counts up.
    regions = [dict(r, ordinal=True) if r["role"] == "kpi" and _is_ordinal(r.get("text")) else r for r in regions]
    bars = [r for r in regions if r["role"] == "bar" and r.get("box")]
    horizontal_bars = False
    if len(bars) >= 2:
        xs = {round(b["box"]["x"]) for b in bars}
        ws = {round(b["box"]["w"]) for b in bars}
        horizontal_bars = len(xs) <= 2 and len(ws) > 1          # left-aligned bars of varying width
        x0 = min(b["box"]["x"] for b in bars)
        for r in regions:   # an outlined box aligned with the bars (the reference bar) is read with them
            if r["role"] == "svg-card" and not isinstance(r.get("sel"), list) and r.get("box") and abs(r["box"]["x"] - x0) < 6:
                r["role"] = "bar"
        regions.sort(key=key)
    regions = merge_beats(regions, int(m.get("maxBeats", MAX_BEATS)))
    paired = pair_columns(regions)       # column by column — unless that turns a tidy plan into noise
    if len(paired) <= int(m.get("maxBeats", MAX_BEATS)):
        regions = paired
    if bars:   # in a bar chart the marker lines and arrows come after the bars they annotate
        regions.sort(key=lambda r: (6.5 if r["role"] == "connector" else TIER.get(r["role"], 4), round((r.get("box") or {}).get("y", 0) / 24.0), (r.get("box") or {}).get("x", 0)))

    # emphasis — explicit attribute > deck-state override > brief text > loudest number. Chosen
    # before the beats are named: the one number that counts is the focal one.
    emph_sel, emph_from = None, None
    if classified.get("explicitEmphasis"):
        emph_sel, emph_from = classified["explicitEmphasis"], "data-motion"
    elif slide_override.get("emphasis_sel"):
        emph_sel, emph_from = slide_override["emphasis_sel"], "deck-state"
    elif emphasis_text:
        # Labels are never the eye-landing element: eyebrows, captions and small SVG labels are
        # excluded; among the rest the brief's sentence is matched by word overlap, ties going to
        # the larger type (a title or a number beats a body line).
        LABEL_ROLES = {"eyebrow", "connector", "arc", "bar", "image", "chartBlock"}
        def is_label(a):
            return a.get("role") in LABEL_ROLES or (a.get("role") == "svg-text" and float(a.get("fontPx") or 0) < 22)
        cands = [{"sel": r["sel"], "text": r["text"][:80] if r.get("text") else None, "role": r["role"]}
                 for r in regions if not isinstance(r["sel"], list) and r["role"] not in LABEL_ROLES]
        font_of = {a["sel"]: a.get("fontPx", 0) for a in classified.get("allText", [])}
        cands += [{"sel": a["sel"], "text": a["text"], "role": a.get("role")} for a in classified.get("allText", [])
                  if not is_label(a) and a["sel"] not in {c["sel"] for c in cands}]
        # Never an element that holds other planned beats: its text is the union of theirs, so it
        # wins any word count, and as the emphasis it arrives last — its children inside it stay
        # invisible until then (a definitions grid of 15 spans kept 12 row beats hidden until
        # 1.85 s on the minimalist example deck: 11 × LANDS AT THE END). The brief then resolves
        # to the element inside it that it names, or to nothing.
        planned = [x for r in regions for x in (r["sel"] if isinstance(r["sel"], list) else [r["sel"]]) if isinstance(x, str)]
        cands = [c for c in cands if not any(x.startswith(c["sel"] + " > ") for x in planned)]
        emph_sel = match_emphasis(emphasis_text, cands, font_of)
        emph_from = "brief" if emph_sel else None
    if not emph_sel and classified.get("loudest"):
        emph_sel, emph_from = classified["loudest"], "loudest"
    emph_via = None

    # Only the slide's MAIN number counts (2026-12). Five counters in a row kept the numbers a
    # speaker points at moving for three seconds, and the eye reads one moving number at a time:
    # the focal quantity counts (else the one in the largest type, the first in reading order
    # among equals); every other number arrives at its final value.
    quantities = [a for a in classified.get("allText", []) if a.get("role") == "kpi" and not _is_ordinal(a.get("text"))]
    main_kpi = None
    if quantities:
        main_kpi = emph_sel if emph_sel in {a["sel"] for a in quantities} else \
            max(quantities, key=lambda a: float(a.get("fontPx") or 0))["sel"]
        split = []
        for r in regions:      # a merged group of numbers gives up the one that counts
            if r["role"] == "kpi" and isinstance(r["sel"], list) and main_kpi in r["sel"]:
                k, bxs = r["sel"].index(main_kpi), _boxes_of(r)
                sels = [x for x in r["sel"] if x != main_kpi]
                rest = {"role": "kpi", "sel": sels if len(sels) > 1 else sels[0], "text": r.get("text", ""),
                        "box": _union_box([bx for j, bx in enumerate(bxs) if j != k]) if bxs else r.get("box")}
                if len(sels) > 1:
                    rest["n"] = len(sels)
                    if bxs:
                        rest["boxes"] = [bx for j, bx in enumerate(bxs) if j != k]
                split.append(rest)
                split.append({"role": "kpi", "sel": main_kpi, "box": bxs[k] if bxs else r.get("box"),
                              "text": next((a.get("text") or "" for a in quantities if a["sel"] == main_kpi), "")})
            else:
                split.append(r)
        regions = split

    beats = []
    chart_over = 0           # ms the slide's budget grew because a chart's shortest clock did not fit (place_charts)
    chosen, boxes, mboxes, figs = {}, {}, {}, {}
    nest_of = {}             # beat id → the card member its rows sit in (rows inside a card: a list of their own)
    slide_hero = None
    quick_titles = set()     # ids of hero-slide titles that play a calm gesture: on screen by 0.5 s
    # One motion language per deck (1.6.0): the personality fixes the arrival ease, the hero
    # ease and the base unit; variety lives in effect, direction and stagger origin. Craft rules
    # kept from 1.5.x: out-eases only, speed carries weight (hero 0.5–0.8 s, structure 0.3–0.5,
    # details 0.15–0.3), a group's build window stays under 0.5 s, the hero is on screen by
    # 0.5 s, nothing starts at t = 0. Entrance–exit continuity: the transition that brought the
    # slide in decides where its elements come from; otherwise directions rotate per slide.
    k_base = lang["baseMs"] / 400.0

    def settle_for(r, role, words_n, calmed):
        def settle(effect):
            """The pack's pick, rewritten to what this element on this deck can actually play."""
            if effect in TEXT_TRANSFORM_GESTURES and not lang["textScale"]:
                # corporate / premium: text translates and fades, nothing else — the calmest headline reveal instead
                effect = next((e for e in ("lines-mask", "words-mask", "fade-up") if e in allowed), "fade")
                calmed.append(True)
            if effect in HTML_ONLY_EFFECTS and (role.startswith("svg") or "svg" in str(r.get("sel"))):
                effect = "fade-up"
            # The word waterfall (binary opacity, words pop into place) is a title-card gesture: on a
            # long, wrapping title the not-yet-arrived words read as holes in the sentence. Long titles
            # rise line by line through a mask (the calmest headline reveal); a slam becomes a snap.
            if role == "title" and words_n > 8:
                if effect in ("words", "words-mask", "outline-fill"):
                    effect = "lines-mask" if "lines-mask" in allowed else "words-mask"
                elif effect == "slam":
                    effect = "snap"
            if effect == "outline-fill" and (lang["name"] != "premium" or role not in ("title", "hero-title")):
                effect = "lines-mask" if "lines-mask" in allowed else "fade-up"   # outline-then-fill is the premium title reveal only
            if role == "bar" and effect == "grow-y":
                bx = r.get("box") or {}
                if horizontal_bars or bx.get("w", 0) > 2 * max(1, bx.get("h", 1)):
                    effect = "grow-x" if "grow-x" in allowed else effect      # horizontal bars grow from their left edge
            if effect == "wipe-up" and "wipe-down" in allowed:
                bxs = _boxes_of(r) or ([r["box"]] if r.get("box") else [])
                if bxs and min(b["h"] for b in bxs) > 150:
                    effect = "wipe-down"                                    # a block of several lines is read top to bottom: it reveals downward
            if r.get("ordinal") and effect == "count-up":
                effect = ("spring" if lang["textScale"] else "whip") if ("whip" in allowed) else "fade-up"
            if effect not in allowed:
                effect = "fade"
            return effect
        return settle

    # One axis per slide (2026-12): decided before any beat is named. A hero gesture keeps its own
    # rules and the slide follows it (a snap comes from the side: so does everything else); else
    # the cut that brings the slide in; else the layout, turned when three neighbours in a row
    # already travel the same way (pick_axis).
    deck_axis = deck.setdefault("axis", {})
    deck_axis.pop(file, None)
    cut_axis = cut_scheme(transition_in)
    forced = None
    t_r = next((x for x in regions if x["role"] == "title"), None)
    if t_r is not None:      # will the title play a hero gesture? (the same pick the loop below makes)
        t_role = "hero-title" if (hero and role_effects.get("hero-title")) else "title"
        t_fx = settle_for(t_r, "title", len((t_r.get("text") or "").split()), [])(
            pick_effect(role_effects, t_role, slide_n, prev_choices.get(t_role), variety))
        if t_fx in HERO_GESTURES and hero_free():
            if TRAVEL.get(t_fx) == "x":
                forced = ("x", cut_axis[1] if cut_axis and cut_axis[0] == "x" else ("left" if (int(slide_n or 0) % 2) else "right"), "hero")
            elif isinstance(TRAVEL.get(t_fx), tuple):
                forced = TRAVEL[t_fx] + ("hero",)
    if slide_override.get("dir") in AXIS_OF:
        forced = (AXIS_OF[slide_override["dir"]], slide_override["dir"], "deck-state")
    elif not forced and cut_axis:
        forced = (cut_axis[0], cut_axis[1], "cut")
    axis_a, axis_d, axis_why = pick_axis(layout_axis(regions), deck, file, forced)
    blur_none = m.get("blur") == "none"

    def fits(g):
        """Does gesture g travel along this slide's axis and direction (or not travel at all)?"""
        how = TRAVEL.get(g)
        if how is None or how == "dir":
            return True
        if how in AXIS_DIRS:
            return how == axis_a
        return how == (axis_a, axis_d)

    for i, r in enumerate(regions):
        role = r["role"]
        eff_role = "hero-title" if (hero and role == "title" and role_effects.get("hero-title")) else role
        words_n = len((r.get("text") or "").split())

        calmed = []
        settle = settle_for(r, role, words_n, calmed)
        svg = role.startswith("svg") or "svg" in str(r.get("sel"))

        def wipe_ok(g):
            """A wipe that also moves its block (up, down) is for HTML blocks; an upward one only for a
            short block; and a card is never wiped sideways."""
            if g not in WIPES.values():
                return True
            if g == "wipe-right":
                # a headline, a row or a chevron is revealed along its one line; a card holds lines of text,
                # and a sideways edge cuts every one of them mid-word at once (seen in the frames of a
                # three-column slide, 2026-12): a card on a slide that enters from the left travels instead
                return role != "card"
            if svg:
                return False
            bxs = _boxes_of(r) or ([r["box"]] if r.get("box") else [])
            return g == "wipe-down" or not (bxs and min(b["h"] for b in bxs) > 150)   # a block of several lines is read top to bottom: it never reveals upward

        def along(g):
            """The gesture this element plays on this slide's axis: the pick itself when it does not
            travel or follows `dir`; a wipe turned onto the axis; else the role's next variant that
            fits; else a plain travel along the axis (a fade where the pack allows nothing else)."""
            if fits(g) and wipe_ok(g):
                return g
            if g in WIPES.values() and role in ("card", "svg-card", "list-item", "row"):
                w = WIPES.get((axis_a, axis_d))
                if w and w in allowed and wipe_ok(w):
                    return w
            v = role_effects.get(eff_role)
            variants = [x for x in (v if isinstance(v, list) else [v]) if x]
            k0 = variants.index(g) + 1 if g in variants else 0
            turned = [settle(variants[(k0 + k) % len(variants)]) for k in range(len(variants))]
            turned = [c for c in turned if c not in HERO_GESTURES and fits(c) and wipe_ok(c)]
            for c in turned:                  # a variant that travels along the axis first: the direction stays visible,
                if TRAVEL.get(c):             # and the rotation does not drift toward fades and defocus
                    return c
            if turned:
                return turned[0]
            if role == "title" and WIPES.get((axis_a, axis_d)) == "wipe-right" and "wipe-right" in allowed:
                return "wipe-right"           # a headline entering from the left is revealed in reading direction, not slid
            return "fade-up" if ("fade-up" in allowed and role != "eyebrow") else "fade"

        # a number's gesture is decided per number (an ordinal label before it must not hand its whip to a quantity)
        picked = (chosen.get(role) if role != "kpi" else None) or pick_effect(role_effects, eff_role, slide_n, prev_choices.get(eff_role), variety)
        effect = settle(picked)
        if effect in HERO_GESTURES and effect != slide_hero:
            if hero_free() and slide_hero is None:
                slide_hero = effect
            else:
                # the deck's hero budget is spent, or the neighbouring slide just played one: the calm variants
                v = role_effects.get(eff_role)
                calm = [e for e in (settle(x) for x in (v if isinstance(v, list) else [v]) if x and x not in HERO_GESTURES)
                        if e not in HERO_GESTURES]
                effect = calm[int(slide_n or 0) % len(calm)] if calm else \
                    settle(next((e for e in ("lines-mask", "words-mask", "fade-up") if e in allowed), "fade"))
                calmed.append(True)
        if (calmed or eff_role == "hero-title") and role == "title" and effect not in HERO_GESTURES:
            # On a hero slide (cover, divider, big idea, closing) the title IS the slide. When it
            # plays a calm gesture — its hero one may not scale or tilt here, the deck's budget is
            # spent, or the rotation simply chose one — it must not pay for that in time: the
            # title is on screen by 0.5 s. A word waterfall of more than three words cannot be;
            # it rises line by line instead.
            if effect in ("words", "words-mask") and words_n > 3:
                effect = "lines-mask" if "lines-mask" in allowed else effect
            quick_titles.add(f"b{i + 1}")
        if effect not in HERO_GESTURES:
            effect = along(effect)            # everything that travels on this slide travels along its one axis
        counts = role == "kpi" and effect == "count-up" and r["sel"] == main_kpi
        quiet = role == "kpi" and effect == "count-up" and not counts
        if quiet:
            effect = "fade-up" if "fade-up" in allowed else "fade"      # not the main number: it arrives at its value
        chosen[eff_role] = picked if role == "kpi" else effect
        n = r.get("n", 1) if isinstance(r.get("sel"), list) else 1
        if cinematic:
            dur = CINEMATIC_DUR.get(role, 0.4) * k_base
        else:
            dur = d[ROLE_DUR.get(role, "base")]
        if counts:
            # long enough to read as a number, not a flash; the slide's point may land over longer
            dur = max(COUNT_POINT_S if r["sel"] == emph_sel else COUNT_S, dur)
        elif quiet:
            dur = (CINEMATIC_DUR["subtitle"] * k_base) if cinematic else d["fast"]
        stagger = 0.0
        if n > 1:
            stagger = min(lang["staggerMs"] / 1000.0, min(stagger_cap, 0.5) / n) if cinematic else min(0.12, stagger_cap / n)
            if role == "card" and n <= 4 and _vertical(r):
                stagger = 0.6                                 # a short vertical stack of cards: one card, its content, then the next (Roman)
                budget_ms += int((stagger - 0.06) * (n - 1) * 1000)
            elif role == "card" and n <= 4:
                stagger = min(0.25, 0.75 / max(1, n - 1))
            elif role == "bar":
                stagger = min(0.18, 0.7 / max(1, n - 1))      # bars one by one, top to bottom
        beat = {"id": f"b{i + 1}", "role": role, "sel": r["sel"], "effect": effect,
                "at": 0.0, "dur": round(dur, 3)}
        if n > 1:
            beat["stagger"] = round(stagger, 3)
            beat["n"] = n
            order = member_order(r)
            if order:
                beat["order"] = order
        if quiet:
            beat["dist"] = 10                 # the short rise a counted number makes, without the count
        if counts and r["sel"] == emph_sel:
            beat["point"] = True              # the runtime lets the point's digits run up to COUNT_POINT_S
        # the slide's direction, on every beat that travels along one (a fixed gesture carries its own)
        how = TRAVEL.get(effect)
        if how == "dir" or how == axis_a or (effect == "blur-in" and blur_none):
            beat["dir"] = axis_d
        if cinematic:
            if role in ("card", "svg-card", "image"):
                beat["parallax"] = True
                beat["dist"] = int(m.get("distancePx", 24) * 1.6)
                if n > 1 and _vertical(r) and axis_a == "y":
                    # stacked cards: the travel must fit the gap, or the next card rises through the
                    # one above it (seen on a 22 px gap with 55 px of parallax travel)
                    bxs = sorted(_boxes_of(r) or [], key=lambda b: b["y"])
                    gaps = [bxs[k + 1]["y"] - (bxs[k]["y"] + bxs[k]["h"]) for k in range(len(bxs) - 1)]
                    gap = min(gaps) if gaps else 24
                    beat["parallax"] = False
                    beat["dist"] = int(max(6, min(beat["dist"], gap * 0.7)))
                elif n > 1 and axis_a == "x" and not _vertical(r):
                    # columns side by side entering from the left, along the row: the same rule turned on
                    # its side (each column sets off from over the one before it, which has landed)
                    bxs = sorted(_boxes_of(r) or [], key=lambda b: b["x"])
                    gaps = [bxs[k + 1]["x"] - (bxs[k]["x"] + bxs[k]["w"]) for k in range(len(bxs) - 1) if bxs[k + 1]["x"] >= bxs[k]["x"] + bxs[k]["w"] - 1]
                    gap = min(gaps) if gaps else 24
                    if axis_d == "left":         # (from the right a column sets off over the place of one that is not there yet)
                        beat["parallax"] = False
                        beat["dist"] = int(max(6, min(beat["dist"], gap * 0.7)))
                beat["ease"] = lang["ease"]
                if n > 1 and "order" not in beat and not _vertical(r) and axis_a == "y":
                    beat["from"] = STAGGER_FROM[int(slide_n or 0) % len(STAGGER_FROM)]   # centre-out / edges-in only on a rising row; a stack reads top to bottom, a row entering sideways in reading order
                if role == "card" and m.get("followThrough", True):
                    beat["followThrough"] = True     # the card's content settles a beat after its container
            elif role in ("list-item", "row", "text", "svg-text"):
                beat["ease"] = lang["ease"]
                if role in ("list-item", "row") and effect == "whip":
                    beat["weight"] = "normal"
            elif role in ("eyebrow", "subtitle"):
                beat["ease"] = lang["ease"]
            elif role == "title":
                beat["dist"] = int(m.get("distancePx", 24) * 1.3)
                beat["ease"] = lang["hero"]
        if r.get("text"):
            beat["text"] = r["text"][:80]
        if r.get("col"):
            beat["col"] = r["col"]
        boxes[beat["id"]] = r.get("box")
        mboxes[beat["id"]] = _boxes_of(r)
        if r.get("within"):
            nest_of[beat["id"]] = r["within"]
        figs[beat["id"]] = r.get("fig")
        beats.append(beat)

    # (2026-12-19) a subject join into this slide (`data-join` shared with the slide before): the
    # beat that brings the marked element opens the body, right after the title tier, so the slide
    # opens on the subject the last one ended on. Only the order changes; the waterfall times it.
    if join_first:
        # a joined element that is one member of a group beat is split out into a beat of its own
        # (the rest of the group keeps its place), as the emphasis split does below
        for host in [b_ for b_ in beats if isinstance(b_.get("sel"), list) and len(b_["sel"]) > 1
                     and b_.get("role") not in TITLE_TIER_ROLES]:
            ks = [k for k, x in enumerate(host["sel"]) if any(_path_related(x, j) for j in join_first)]
            if not ks or len(ks) == len(host["sel"]):
                continue
            nid = 1 + max([int(b_["id"][1:]) for b_ in beats if str(b_.get("id", "")).startswith("b") and b_["id"][1:].isdigit()] or [0])
            mine = [host["sel"][k] for k in ks]
            own = {kk: vv for kk, vv in host.items() if kk not in ("n", "order", "from", "id", "text", "boxes")}
            own.update({"id": f"b{nid}", "sel": mine[0] if len(mine) == 1 else mine})
            if len(mine) > 1:
                own["n"] = len(mine)
            else:
                own.pop("stagger", None)
            hb = mboxes.get(host["id"])
            if hb and len(hb) == len(host["sel"]):
                mboxes[own["id"]] = [hb[k] for k in ks]
                boxes[own["id"]] = _union_box(mboxes[own["id"]])
                mboxes[host["id"]] = [bx for k, bx in enumerate(hb) if k not in ks]
            if host.get("order") and len(host["order"]) == len(host["sel"]):
                host["order"] = [o for k, o in enumerate(host["order"]) if k not in ks]
            host["sel"] = [x for k, x in enumerate(host["sel"]) if k not in ks]
            host["n"] = len(host["sel"])
            if host["n"] == 1:
                host["sel"] = host["sel"][0]
                host.pop("order", None)
            if host["id"] in nest_of:
                nest_of[own["id"]] = nest_of[host["id"]]
            figs[own["id"]] = figs.get(host["id"])
            beats.append(own)
        beats[:] = order_join_first(beats, join_first)
    t0 = 0.15 if cinematic else 0.0
    overlap = (0.5, 0.35) if cinematic else (0.7, 0.5)
    retime(beats, overlap, t0)
    # the 1/3 rule: when more than a third of the animated elements would move at once, the
    # waterfall loosens (less overlap) before the budget fitter shortens anything
    peak, moving = concurrency(beats)
    # (the factor is the share of the previous beat that plays before the next one starts, so
    # loosening RAISES it: 0.5 → 0.75 → 1.0, i.e. the next beat waits for the previous to land)
    loose, rounds = overlap, 0
    while beats and peak > max(4, -(-moving // 3)) and rounds < 3:
        loose = (min(1.2, loose[0] + 0.25), min(1.2, loose[1] + 0.25))
        retime(beats, loose, t0)
        peak, moving = concurrency(beats)
        rounds += 1
    # … and a group whose OWN members overlap past the cap is spread out: loosening moves beats
    # apart, never the members of one beat. A member that sets off every `stagger` and lasts `dur`
    # has ⌈dur / stagger⌉ in motion at once, so the stagger becomes dur / cap (2026-12-15: an
    # energetic deck's 40 ms stagger put 5 of 9 elements in motion on a six-card agenda; the
    # corporate 60 ms had stayed under the cap). The budget fitter below scales stagger and
    # duration together, which keeps the ratio.
    cap = max(4, -(-moving // 3))
    if beats and peak > cap:
        spread = False
        for b in beats:
            n = b.get("n", 1) if isinstance(b.get("sel"), list) else 1
            need = round(b["dur"] / cap + 0.0005, 3)
            if n > cap and 0 < b.get("stagger", 0) < need:
                b["stagger"] = need
                spread = True
        if spread:
            retime(beats, loose, t0)
            peak, moving = concurrency(beats)
    # rows inside a card follow their card in (follow-through): the first row sets off once the card
    # that holds them is 60 % of the way in, never while it is still arriving from nothing
    for nb in [b for b in beats if b["id"] in nest_of]:
        for hb in beats:
            hs = _sels(hb)
            if hb is nb or nest_of[nb["id"]] not in hs:
                continue
            k = hs.index(nest_of[nb["id"]])
            order = hb.get("order")
            late = hb.get("from") in ("center", "edges", "end") and not order
            m_at = hb["at"] + ((_span(hb) - hb["dur"]) if late else (order[k] if order and k < len(order) else k) * hb.get("stagger", 0))
            nb["at"] = round(max(nb["at"], m_at + 0.6 * hb["dur"]), 3)
    # a number is read after it has settled: the caption directly under a counted KPI lands
    # when the count is done, not while the digits are still moving
    for kb in [b for b in beats if b["role"] == "kpi" and b["effect"] == "count-up" and boxes.get(b["id"])]:
        for tb in [b for b in beats if b["role"] in ("text", "subtitle") and boxes.get(b["id"])]:
            if _below(boxes[kb["id"]], boxes[tb["id"]]) and tb["at"] < kb["at"] + kb["dur"] * 0.85:
                tb["at"] = round(kb["at"] + kb["dur"] * 0.85, 3)

    # the point: where the focal element (chosen above) sits in time
    point_id = None                           # the beat that makes the point, when one is placed last (A6 keeps the hold before it)
    count_point = None                        # a counted focal number that had to start before the build ended
    if emph_sel and beats and not lang["textScale"]:
        # The point is made by ORDER and STILLNESS, never by a gesture on a landed element (corporate /
        # premium): the focal element's own arrival is moved to the end, after a hold of stillness.
        # Titles keep their place (the hero must be on screen by 0.5 s): their point is the hold.
        own_beat = next((b for b in beats if b["sel"] == emph_sel), None)
        host = next((b for b in beats if isinstance(b["sel"], list) and emph_sel in b["sel"]), None)
        member = emph_sel
        # A target inside a beat (a word of the title, a line of a card, 2026-12): the beat that brings
        # it is the one that moves — before, such a target was recorded and nothing was built for it.
        inside = None if (own_beat or host) else enclosing_beat(beats, emph_sel)
        if inside:
            if isinstance(inside[0]["sel"], list):
                host, member = inside
            else:
                own_beat = inside[0]
            emph_via = inside[1]               # the beat (or member) that carries the target: what the hold checks look for
        info = classified.get("emphasisInfo") if (classified.get("emphasisInfo") or {}).get("sel") == emph_sel else None
        if own_beat and own_beat["role"] not in ("title", "eyebrow", "subtitle", "row"):
            beats.remove(own_beat)
            own_beat["at"] = round(max(b["at"] + _span(b) for b in beats) + lang["holdMs"] / 1000.0, 3)
            beats.append(own_beat)
            budget_ms += int(lang["holdMs"])
            chosen["emphasis"] = "last"
            point_id = own_beat["id"]
        elif host and host.get("n", 0) > 2 and host["role"] in ("card", "list-item", "text", "kpi", "svg-card"):
            emph_sel_ = emph_sel
            emph_sel = member                 # (the member that holds the target, when the target is inside one)
            k = host["sel"].index(emph_sel)
            host["sel"] = [x for x in host["sel"] if x != emph_sel]
            host["n"] = len(host["sel"])
            if host.get("order") and len(host["order"]) > k:
                host["order"] = [o for i, o in enumerate(host["order"]) if i != k]
            last = {kk: vv for kk, vv in host.items() if kk not in ("n", "stagger", "order", "from", "id")}
            last.update({"id": f"b{len(beats) + 1}", "sel": emph_sel, "dur": round(host["dur"] * 1.3, 3)})
            hb = mboxes.get(host["id"])
            if hb and len(hb) > k:               # the member's box follows it into its own beat
                boxes[last["id"]] = hb[k]
                mboxes[host["id"]] = [bx for i, bx in enumerate(hb) if i != k]
            last["at"] = round(max(b["at"] + _span(b) for b in beats) + lang["holdMs"] / 1000.0, 3)
            beats.append(last)
            budget_ms += int(lang["holdMs"])
            chosen["emphasis"] = "last"
            point_id = last["id"]
            emph_sel = emph_sel_
        elif inside and info and info.get("text"):
            # the beat that brings it keeps its place (a title is on screen by 0.5 s; a pair of cards is
            # not split): the target is text, so it is split out and arrives on its own, last, after the
            # personality's hold of stillness. Its parent arrives without it.
            nid = 1 + max([int(b["id"][1:]) for b in beats if str(b.get("id", "")).startswith("b") and b["id"][1:].isdigit()] or [0])
            parent = inside[0]
            eff = "fade" if (info.get("inline") or "fade-up" not in allowed) else "fade-up"
            dur = min(0.6, max(0.35, (CINEMATIC_DUR["emphasis"] * k_base) if cinematic else d["base"]))
            last = {"id": f"b{nid}", "role": "text", "sel": emph_sel, "effect": eff, "dur": round(dur, 3), "text": info["text"][:80],
                    "at": round(max(b["at"] + _span(b) for b in beats) + lang["holdMs"] / 1000.0, 3)}
            if eff == "fade-up":
                last.update({"dir": axis_d, "dist": 10})
            if cinematic:
                last["ease"] = lang["ease"]
            boxes[last["id"]] = info.get("box") or boxes.get(parent["id"])
            mboxes[last["id"]] = [boxes[last["id"]]] if boxes[last["id"]] else None
            beats.append(last)
            budget_ms += int(lang["holdMs"])
            chosen["emphasis"] = "last"
            point_id = last["id"]
            emph_via = None                    # the target has a beat of its own now
        elif inside:
            chosen["emphasis"] = "with-parent"    # not text and its beat may not move: it lands with what holds it (said, not silent)
        else:
            chosen["emphasis"] = "hold"
    elif emph_sel and beats:
        eff = pick_effect(role_effects, "emphasis", slide_n, prev_choices.get("emphasis"), variety, fallback="settle")
        if eff == "focus-pull" and len(beats) < 3:
            eff = "lift"
        if eff in allowed:
            chosen["emphasis"] = eff
            # the point comes AFTER the last beat has landed, plus a reading beat of stillness
            # (hold discipline) — never over an arrival. The hold is not construction time: it
            # is added to the budget rather than squeezed out of it.
            at = max(b["at"] + _span(b) for b in beats) + lang["holdMs"] / 1000.0
            budget_ms += int(lang["holdMs"])
            beats.append({"id": f"b{len(beats) + 1}", "role": "emphasis", "sel": emph_sel, "effect": eff,
                          "at": round(at, 3), "dur": round((CINEMATIC_DUR["emphasis"] * k_base) if cinematic else d["base"], 3)})
            point_id = beats[-1]["id"]
    prev_choices.update(chosen)

    # fit the budget: scale start times (durations keep a floor) until total ≤ budget; the
    # floor can keep a dense slide over, so finish by sliding late beats back onto the budget
    def total(bs):
        return max((b["at"] + _span(b)) for b in bs) if bs else 0.0
    tot = total(beats)
    budget = budget_ms / 1000.0
    if tot > budget and beats:
        # (H5) the holds between phrases and the gaps inside them give their time first; the moves keep theirs
        tot = flex_fit(beats, budget, next((b for b in beats if b.get("id") == point_id), None) if point_id else None)
    rounds = 0
    while tot > budget and beats and rounds < 4:
        k = budget / tot
        for b in beats:
            b["at"] = round(b["at"] * k, 3)
            b["dur"] = round(max(0.2, b["dur"] * k), 3)
            if "stagger" in b:
                b["stagger"] = round(b["stagger"] * k, 3)
        tot = total(beats)
        rounds += 1
    if tot > budget:
        for b in beats:
            if b["at"] + _span(b) > budget:
                b["at"] = round(max(0.0, budget - _span(b)), 3)
                if _span(b) > budget:   # a single huge group: shrink its stagger, then its duration
                    if "stagger" in b and b.get("n", 1) > 1:
                        b["stagger"] = round(max(0.0, (budget - b["dur"]) / (b["n"] - 1)), 3)
                    if _span(b) > budget:
                        b["dur"] = round(max(0.12, budget - b.get("stagger", 0) * max(0, b.get("n", 1) - 1)), 3)
        tot = total(beats)
    # A count is over within COUNT_BY_S of the slide starting (in the viewer counters were still
    # running 3.4 s after the key press: the number a speaker points at was not yet the number).
    # It never starts before the member that contains it has set off; when that leaves no room for
    # a count that reads as one, the number arrives at its value instead.
    for cb in [x for x in beats if x["effect"] == "count-up" and isinstance(x["sel"], str)]:
        host_at = 0.0
        for hb in beats:
            if hb is cb:
                continue
            hs = hb["sel"] if isinstance(hb["sel"], list) else [hb["sel"]]
            for k, hsel in enumerate(hs):
                if isinstance(hsel, str) and cb["sel"].startswith(hsel + " > "):
                    order = hb.get("order")
                    late = hb.get("from") in ("center", "edges", "end") and not order
                    host_at = max(host_at, hb["at"] + ((_span(hb) - hb["dur"]) if late else
                                                       (order[k] if order and k < len(order) else k) * hb.get("stagger", 0)))
        # … and within the slide's budget: the count ran after the fitter and could end past it
        # (2026-12-15: 1.39 + 0.6 = 1.99 s on a 1.8 s budget, game-studio 03-stats)
        end_by = min(COUNT_BY_S, budget)
        dur = min(1.6, max(0.6, cb["dur"]))
        at = round(max(min(cb["at"], end_by - dur), host_at), 3)
        dur = round(min(dur, end_by - at), 3)          # (rounded: 1.8 - 1.2 is 0.59999…, under the 0.6 a count needs)
        if dur < 0.6:
            cb["effect"] = "fade-up" if "fade-up" in allowed else "fade"
            cb["dur"] = round((CINEMATIC_DUR["subtitle"] * k_base) if cinematic else d["fast"], 3)
            cb["dist"] = 10
        else:
            cb["at"], cb["dur"] = round(at, 3), round(dur, 3)
        if cb["sel"] == emph_sel and chosen.get("emphasis") == "last" and \
                cb["at"] < max([x["at"] + _span(x) for x in beats if x is not cb] or [0.0]) - 0.001:
            chosen["emphasis"] = "hold"     # the focal number could not wait for the whole build: its point is the stillness after it
            count_point = cb                # (A6 tries to give it its hold back below, the build before it compressed)
    for qb in beats:
        if qb["role"] != "title" or isinstance(qb["sel"], list):
            continue
        qb["at"] = round(min(qb["at"], t0), 3)                    # first on stage, with the eyebrow rather than after it
        window = max(QUICK_TITLE_S, TITLE_BY_S - qb["at"])        # what is left of the first half second
        if qb["id"] in quick_titles:
            qb["dur"] = round(min(qb["dur"], QUICK_TITLE_S), 3)
        elif qb["effect"] in KINETIC_TITLES:
            qb["dur"] = round(min(qb["dur"], window), 3)
        elif qb["effect"] == "snap" and not lang["textScale"]:
            qb["dur"] = round(min(qb["dur"], SNAP_S), 3)
        if qb["effect"] in KINETIC_TITLES:
            # the last word or line lands inside the window: a word pops in about 0.1 s; a masked word
            # (on the arrival ease) is within a third of a pixel of its place some 70 % of the way
            # through its own duration, a masked line (on the hero ease) some 65 % (measured: with
            # the unit taken as "half-way" the last masked word landed at 0.55 s)
            unit = 0.1 if qb["effect"] == "words" else (0.72 if qb["effect"] == "words-mask" else 0.65) * max(0.35, qb["dur"])
            qb["spread"] = round(max(0.08, window - unit - 0.02), 3)
    tot = total(beats) if beats else tot
    if charts:
        beats, budget_ms, tot, chart_over = place_charts(beats, charts, lang, t0, budget_ms, emph_sel, chosen.get("emphasis"), "fade-up" in allowed or not allowed)
        # a chart ECharts draws at run time: the runtime checks its fingerprint before it plays the
        # parts, and on a mismatch the chart arrives as one block, the way the pack brings a chart block
        fb_effect = pick_effect(role_effects, "chartBlock", slide_n, None, "fixed")
        if allowed and fb_effect not in allowed:
            fb_effect = "fade"
        fb_dur = round((CINEMATIC_DUR["chartBlock"] * k_base) if cinematic else d[ROLE_DUR["chartBlock"]], 3)
        for c in charts:
            if c.get("print") and c.get("host"):
                drawn.append({"chart": int(c.get("chart") or 0), "sel": c["sel"], "host": c["host"], "print": c["print"],
                              "fallback": {"effect": fb_effect, "dur": fb_dur}})
        chart_box = {int(c.get("chart") or 0): c.get("box") for c in charts}
        for cb in beats:                 # for the step plan every beat of a chart sits where the chart sits: it is one figure
            if cb["role"] in CHART_ROLES:
                boxes[cb["id"]] = chart_box.get(int(cb.get("chart") or 0))
    # A hold before the point (2026-12, A6): the planner left holdMs of stillness before the focal
    # beat, then the fitter scaled it with everything else and could slide the point back over the
    # build — 1 of 10 Brinewright slides kept 0.3 s. Restored here, inside the budget.
    hold_point = None
    if point_id and chosen.get("emphasis") not in ("hold", "with-parent"):
        pb = next((b for b in beats if b.get("id") == point_id), None)
        want = min(HOLD_POINT_S[1], max(HOLD_POINT_S[0], lang["holdMs"] / 1000.0))
        hold_point = hold_before_point(beats, pb, want, budget_ms / 1000.0)
        if hold_point is not None:
            tot = total(beats)
    elif count_point is not None and count_point in beats:
        # a count is over by COUNT_BY_S: it keeps its time, and the build before it is compressed
        want = min(HOLD_POINT_S[1], max(HOLD_POINT_S[0], lang["holdMs"] / 1000.0))
        cut_at = count_point["at"]
        # (a caption that waits for the count to be done stays after it: it is part of the point)
        riders = [b for b in beats if b is not count_point and b["at"] >= cut_at + 0.8 * count_point["dur"] - 1e-6]
        rest_ = [b for b in beats if b not in riders]
        hold_point = hold_before_point(rest_, count_point, want, min(budget_ms / 1000.0, cut_at + _span(count_point)))
        if hold_point is not None and hold_point >= want - 1e-3 and abs(count_point["at"] - cut_at) < 1e-6 and not riders:
            chosen["emphasis"] = "last"     # it lands last after its hold after all
            beats.remove(count_point)
            beats.append(count_point)
        tot = total(beats)
    # The point arrives where it rests (2026-12, D2). It lands last, after everything around it: a
    # point that travels in from beside a neighbour that has already landed crosses that neighbour —
    # on the Ostwick comparison table (slide 09) the emphasised row label rose 8 px through its wipe,
    # and its own rule (border-bottom) slid across the top of the cell below, which had landed a
    # second earlier: the harness saw that cell change at the end (LANDS AT THE END, “What we
    # learn”). A point whose way in crosses another planned box arrives in place (dist 0): the same
    # gesture, no travel.
    if point_id and beats:
        pb = next((b for b in beats if b.get("id") == point_id), None)
        way = pb and beat_travel(pb, {"blur": m.get("blur", "subtle"), "scale": {"textScale": bool(lang["textScale"])}})
        bx = pb and boxes.get(pb["id"])
        if way and bx and pb.get("dist") != 0:
            reach = float(pb.get("dist") or m.get("distancePx") or 24)
            x0, y0, x1, y1 = bx["x"], bx["y"], bx["x"] + bx["w"], bx["y"] + bx["h"]
            band = {"up": (x0, y1, x1, y1 + reach), "down": (x0, y0 - reach, x1, y0),
                    "left": (x0 - reach, y0, x0, y1), "right": (x1, y0, x1 + reach, y1)}[way[1]]
            inside = lambda a, c: a["x"] >= c["x"] - 1 and a["y"] >= c["y"] - 1 and a["x"] + a["w"] <= c["x"] + c["w"] + 1 and a["y"] + a["h"] <= c["y"] + c["h"] + 1
            others = [ob for b in beats if b is not pb for ob in ((mboxes.get(b["id"]) or []) if isinstance(b["sel"], list) else [boxes.get(b["id"])]) if ob]
            if any(not inside(ob, bx) and not inside(bx, ob) and min(band[2], ob["x"] + ob["w"]) - max(band[0], ob["x"]) > 2
                   and min(band[3], ob["y"] + ob["h"]) - max(band[1], ob["y"]) > 0.5 for ob in others):
                pb["dist"] = 0
    if beats:
        peak, moving = concurrency([b for b in beats if b["role"] != "emphasis"])
    if slide_hero:
        hero_map[file] = slide_hero
    deck["last"] = file
    # the slide's axis, as planned — None when nothing on it travels (fades, draws, a count)
    axis = None
    if any(beat_travel(b, {"blur": m.get("blur", "subtle"), "scale": {"textScale": bool(lang["textScale"])}}) for b in beats):
        axis = {"axis": axis_a, "dir": axis_d, "from": axis_why}
    deck_axis[file] = [axis_a, axis_d] if axis else None
    deck.setdefault("axis_log", []).append((axis_a, axis_d) if axis else None)
    # Continuity across the cut (2026-12). `lead`: the title tier, which a covering cut (a push, a
    # hard cut) brings in already in place. `carry`: against the previous slide of the deck —
    # `same` = same role, same box (±4 px), same words: it never leaves the screen; `place` = a
    # title-tier element at the same origin (±12 px) with other words: it changes in place by a
    # short fade instead of being built again. The runtime applies them only when the viewer
    # really arrives from that slide (`enter`); a slide opened alone builds itself in full.
    title_tier = [b["id"] for b in beats if b["role"] in ("eyebrow", "title", "subtitle")]
    lead = title_tier or ([min(beats, key=lambda b: b["at"])["id"]] if beats else [])
    carry = None
    if prev and prev.get("regions"):
        same, place = [], []
        for b in beats:
            bx = boxes.get(b["id"])
            if isinstance(b["sel"], list) or not bx or b["id"] not in boxes:
                continue
            for pr in prev["regions"]:
                pb = pr.get("box")
                if pr.get("role") != b["role"] or isinstance(pr.get("sel"), list) or not pb:
                    continue
                if b.get("text") and b["text"] == (pr.get("text") or "")[:80] and all(abs(bx.get(k, 0) - pb.get(k, 0)) <= 4 for k in "xywh"):
                    same.append(b["id"])
                    break
                if b["role"] in ("eyebrow", "title", "subtitle") and abs(bx.get("x", 0) - pb.get("x", 0)) <= 12 and abs(bx.get("y", 0) - pb.get("y", 0)) <= 12:
                    place.append(b["id"])
                    break
        if same or place:
            carry = {"from": prev.get("file"), "same": same, "place": place}

    # Presenter steps: the candidate grouping this layout allows (see plan_steps). Whether the
    # slide is stepped is the deck's decision (select_steps): until then "steps" stays empty.
    step_plan = None if want_steps is False else plan_steps(beats, boxes, mboxes, tuple(canvas or classified.get("canvas") or (1920, 1080)),
                                                             riders=classified.get("riders"), figs=figs)
    if step_plan and want_steps is True:
        step_plan["score"] += 10

    # idle motion (cinematic): camera toward the emphasis (else the title), drift on the washes
    idle = []
    idle_cfg = m.get("idle") or {}
    if cinematic and idle_cfg:
        # ONE ambient motion per scene ("don't use the same ambient zoom on every scene"), rotating
        # camera push → drift (when the slide has washes) → a slower, smaller push → stillness.
        cam = idle_cfg.get("camera") if isinstance(idle_cfg.get("camera"), dict) else {}
        drift = idle_cfg.get("drift") if isinstance(idle_cfg.get("drift"), dict) else {}
        focus_sel = emph_sel or next((b["sel"] for b in beats if b["role"] == "title" and not isinstance(b["sel"], list)), None)
        targets = []
        for s_ in (drift.get("selectors") or []):
            targets += (classified.get("driftTargets") or {}).get(s_, [])
        mode = ["camera", "drift", "camera-slow", "still"][int(slide_n or 0) % 4]
        if mode == "drift" and not (targets and drift.get("enabled", True)):
            mode = "camera"
        if mode in ("camera", "camera-slow") and cam.get("enabled", True) and focus_sel:
            idle.append({"effect": "camera", "sel": focus_sel,
                         "scale": cam.get("scale", 1.035) if mode == "camera" else 1 + (cam.get("scale", 1.035) - 1) * 0.6,
                         "dur": cam.get("durationMs", 7000) if mode == "camera" else int(cam.get("durationMs", 7000) * 1.4)})
        elif mode == "drift":
            idle.append({"effect": "drift", "sel": targets, "px": drift.get("px", 18), "rot": drift.get("rot", 1.5), "dur": drift.get("durationMs", 9000)})
        breathe = idle_cfg.get("breathe")
        if isinstance(breathe, dict) and breathe.get("enabled", False) and emph_sel and mode == "still":
            idle.append({"effect": "breathe", "sel": emph_sel, "scale": breathe.get("scale", 1.015), "dur": breathe.get("durationMs", 4000)})

    return {
        "v": 1, "file": file, "template": template, "body_hash": body_hash, "engine": ENGINE_VERSION,
        "level": level, "idle": idle,
        "budget_ms": budget_ms, "total_ms": int(round(tot * 1000)), "transition_in": transition_in, "link": link_used,
        "language": lang["name"], "hero": slide_hero,
        "easing": {"in": lang["ease"], "hero": lang["hero"], "move": lang["move"],
                   "transition": (m.get("easing") or {}).get("transition", "power2.inOut")},
        "scale": {"in": lang["scaleIn"], "hero": lang["heroScale"], "textScale": bool(lang["textScale"])},
        "distancePx": m.get("distancePx", 24), "gsapUrl": m.get("gsapUrl"),
        # dark slides read brighter on a projector: travel and defocus scale down (LottieFiles)
        "intensity": 0.85 if classified.get("dark") else 1,
        "blur": m.get("blur", "subtle"), "focusPull": m.get("focusPull", "on"),
        "peak_moving": peak, "moving": moving,
        "never": list((m.get("roleSelectors") or {}).get("never") or []) + NEVER_MARKS,
        "emphasis": ({"sel": emph_sel, "from": emph_from, **({"via": emph_via} if emph_via and chosen.get("emphasis") in ("last", "with-parent", "hold") else {})}
                     if emph_sel else None),
        "lead": lead, "carry": carry, "axis": axis,
        "effects": chosen,
        "beats": beats, "steps": [], "_steps": step_plan,
        **({"charts": drawn} if drawn else {}),
        **({"chart_over_ms": chart_over} if chart_over else {}),
        **({"charts_read": chart_notes} if chart_notes else {}),
    }

# ── file I/O ─────────────────────────────────────────────────────────────────

def body_hash(html):
    m = BODY_RE.search(html)
    region = m.group(0) if m else html
    return "sha256:" + hashlib.sha256(region.encode("utf-8")).hexdigest()[:32]


def block_for(spec, gsap_url):
    payload = json.dumps(compact_spec(spec), ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")   # never close our own tag early
    return (f'<script id="{SPEC_ID}" type="application/json">{payload}</script>\n'
            f'<script id="{RUNTIME_ID}" src="motion/motion.js" data-gsap="{gsap_url}"></script>\n')


def strip_block(html):
    return BLOCK_RE.sub("", html)


def read_spec(html):
    m = re.search(r'<script id="' + SPEC_ID + r'"[^>]*>(.*?)</script>', html, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(1).replace("<\\/", "</"))
    except ValueError:
        return None


def write_slide(path, html):
    """A slide file, whole in one move: a reader (or an editor) sees the old one or the new one."""
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)


BUSY = "changed while it was being planned"


def inject(path, spec, gsap_url):
    """The one place motion is written into a slide. A slide that is no longer the one the spec was
    measured on is left as it is: its author's edit stands, and it is planned again from that."""
    src = open(path, encoding="utf-8").read()
    stripped = strip_block(src)
    if spec.get("body_hash") and body_hash(stripped) != spec["body_hash"]:
        return BUSY
    idx = stripped.lower().rfind("</head>")
    if idx < 0:
        return "SKIPPED (no </head>)"
    out = stripped[:idx] + block_for(spec, gsap_url) + stripped[idx:]
    if out == src:
        return "unchanged"
    write_slide(path, out)
    return "replaced" if BLOCK_RE.search(src) else "inserted"


INDEX_CFG_RE = re.compile(r"(window\.__DECK\s*=\s*)(\{.*?\})(;\s*\n)", re.DOTALL)


def write_index_transitions(deck_dir, transitions):
    """Per-slide transitions live in the pack's templateOverrides, which only choreograph.py
    resolves; the viewer reads them from window.__DECK in index.html (no fetch — file:// has
    none). assemble_deck.py leaves an empty map; this fills it, idempotently."""
    p = os.path.join(deck_dir, "index.html")
    if not os.path.isfile(p):
        return
    src = open(p, encoding="utf-8").read()
    m = INDEX_CFG_RE.search(src)
    if not m:
        return
    try:
        cfg = json.loads(m.group(2))
    except ValueError:
        return
    cfg["transitions"] = transitions
    out = src[:m.start(2)] + json.dumps(cfg, ensure_ascii=False) + src[m.end(2):]
    if out != src:
        open(p, "w", encoding="utf-8").write(out)


def load_state(deck_dir):
    p = os.path.join(deck_dir, "deck-state.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def slide_overrides(state):
    """file -> the slide's motion override from deck-state.json. A `transition_in` written at the
    slide entry's top level (beside `motion`, not inside it) is read as motion.transition_in —
    it used to be dropped without a word; one inside `motion` wins when both are set."""
    out = {}
    for s in state.get("slides", []) if isinstance(state, dict) else []:
        if not isinstance(s, dict):
            continue
        m = dict(s.get("motion") or {}) if isinstance(s.get("motion"), dict) else {}
        if s.get("transition_in") and not m.get("transition_in"):
            m["transition_in"] = s["transition_in"]
            m["_top_level"] = True             # (the run says so in one line)
        out[s.get("file")] = m
    return out


def deck_motion(state, deck_dir):
    m = state.get("motion")
    if isinstance(m, dict):
        return m
    # brief fallback — same reading assemble_deck.py does
    try:
        from assemble_deck import parse_motion_line
        return parse_motion_line(os.path.join(deck_dir, "deck-brief.md")) or {"enabled": False}
    except Exception:
        return {"enabled": False}


def brief_field(deck_dir, field):
    """{n: text} of one `Field:` line per slide brief in narrative-outline.md, when it exists."""
    out = {}
    p = os.path.join(deck_dir, "narrative-outline.md")
    if not split_outline or not os.path.isfile(p):
        return out
    _, briefs, _ = split_outline(open(p, encoding="utf-8").read())
    pat = re.compile(r"^\s*[-*]?\s*\**" + re.escape(field) + r":?\**\s*(.+)$", re.I)
    for n, lines in briefs.items():
        for line in lines:
            m = pat.match(line)
            if m and field in CUT_FIELDS and outgoing(m.group(1)):
                continue            # `Carry: to 08 …` speaks of the next cut: slide 8 has its own line
            if m:
                out[n] = m.group(1).strip()
                break
    return out


def emphasis_by_slide(deck_dir):
    """{n: 'Emphasis: …' text} from narrative-outline.md."""
    return brief_field(deck_dir, "Emphasis")


def links_by_slide(deck_dir):
    """{n: 'Link: …'} — the logical connective to the previous slide (and-also | therefore | but |
    proof | new-act); the first word of the line is what counts."""
    out = {}
    for n, v in brief_field(deck_dir, "Link").items():
        w = re.split(r"[\s(—–:,.]+", v.strip().lower().replace("_", "-"), 1)[0]
        if w in LINK_TRANSITIONS:
            d = re.match(r"\s*[\w-]+\s*:\s*(left|right|up|down)\b", v.strip().lower())
            out[n] = f"{w}:{d.group(1)}" if d and LINK_TRANSITIONS[w] in DIRECTED_CUTS else w
    return out


def slide_number(name):
    m = re.match(r"^(\d{2})-", name)
    return int(m.group(1)) if m else None


def chart_notes(read):
    """What the run-time chart reader found on one slide, for motion.json and --summary:
    [{host, read: kinds | skipped: why, focus}]."""
    out = []
    for c in (read or {}).get("charts") or []:
        out.append({"host": c.get("host"), "kinds": c.get("kinds"), "marks": c.get("marks"), "focus": c.get("focus"),
                    **({"focused": c["focused"]} if c.get("focused") else {})})
    for c in (read or {}).get("skipped") or []:
        out.append({"host": c.get("host"), "skipped": c.get("why"), **({"soft": True} if c.get("soft") else {})})
    return out


# How a corporate / premium point was made, where it is worth saying: a target inside a beat that may
# neither move nor be split out lands with the element that holds it — reported, never a silent "hold".
EMPHASIS_SAID = {"with-parent": " (lands with parent)"}


def summary_lines(manifest):
    out = []
    lang = manifest.get("language")
    if isinstance(lang, dict):
        out.append(f"language: {lang.get('name')} · ease {lang.get('ease')} · hero {lang.get('hero')} · move {lang.get('move')}"
                   f" · base {lang.get('baseMs')} ms · hold {lang.get('holdMs')} ms · stagger {lang.get('staggerMs')} ms")
    st = manifest.get("stepping")
    if isinstance(st, dict) and st.get("slides"):
        out.append(f"steps: {st.get('slides')} of {st.get('of')} slides stepped · {st.get('presses')} key presses with stepping on "
                   f"({st.get('per_slide')} per slide, budget {st.get('budget')})")
    if any(isinstance(s.get("axis"), dict) for s in manifest.get("slides", [])):
        ax_ = axis_stats(manifest)
        out.append("axis: " + " · ".join(f"{k} ×{v}" for k, v in sorted(ax_["counts"].items(), key=lambda kv: -kv[1]))
                   + f" · longest run {ax_['longest']} (limit {AXIS_STREAK})")
    for s in manifest.get("slides", []):
        e = s.get("emphasis") or {}
        beats = s.get("beats", [])
        roles = ",".join(f"{b['role']}" + (f"×{b['n']}" if b.get("n") else "") + f":{b['effect']}" for b in beats)
        idle = ",".join(b["effect"] for b in s.get("idle") or [])
        if s.get("scene"):
            idle = f"{idle or '-'}  SCENE={s['scene']}"
        ax = s.get("axis") if isinstance(s.get("axis"), dict) else None
        out.append(f"{s['file']:34s} {s.get('template') or '?':30s} {len(beats):2d} beats {s.get('total_ms', 0):5d} ms"
                   f"{'  steps ' + str(len(s.get('steps', []))) + ('/' + s['step_kind'] if s.get('step_kind') else '') if s.get('steps') else ''}"
                   f"  in={s.get('transition_in') or 'deck'}{'/' + s['link'] if s.get('link') else ''}"
                   f"  axis={(ax['axis'] + '/' + ax['dir'] + '(' + str(ax.get('from')) + ')') if ax else '-'}"
                   f"  moving={s.get('peak_moving', '-')}/{s.get('moving', '-')}  idle={idle or '-'}  emphasis={e.get('from') or '-'}{EMPHASIS_SAID.get((s.get('effects') or {}).get('emphasis'), '') if e else ''}  [{roles}]")
        if s.get("chart_over_ms"):
            out.append(f"{'':34s} chart: {s['chart_over_ms']} ms over the slide's budget at the shortest chart clock ({int(CHART_FIT_MIN * 100)} %) — the budget grew by that")
        for c in s.get("charts_read") or []:
            if c.get("skipped"):
                out.append(f"{'':34s} chart {c.get('host')}: {'note' if c.get('soft') else 'one block'} — {c['skipped']}")
            else:
                out.append(f"{'':34s} chart {c.get('host')}: read ({', '.join(c.get('kinds') or [])}, {c.get('marks')} marks)"
                           f" · focus {('from ' + c['focus'] + ': ' + ', '.join(c.get('focused') or [])) if c.get('focus') else 'none'}")
        for mv in (s.get("carry") or {}).get("move") or []:
            out.append(f"{'':34s} carries `{mv['id']}` in from {s['carry'].get('from')} (Δ {mv['dx']:g}, {mv['dy']:g} px)")
        for r in s.get("carry_refused") or []:
            out.append(f"{'':34s} carry `{r['id']}` REFUSED ({r['reason']}): {CARRY_REASONS.get(r['reason'], '')}{' — ' + r['detail'] if r.get('detail') else ''}")
    return out


# One choreograph.py run at a time per deck (2026-12-14). A run reads motion/motion.json at the
# start (the hero budget, the axes, the steps of the slides it does not plan) and merges into it
# at the end; a designer re-running one slide while the motion director re-planned the deck could
# land in between, and the later writer kept a plan made from slides as they were before the
# other's edit, or dropped the other's specs. Every run that writes now holds motion/.lock from
# before it reads anything until it has written: a second run waits for the first (and then
# plans from what the first left), and gives up after IMPRIMATUR_MOTION_LOCK_WAIT seconds (900)
# with nothing written. The lock is an flock: the system lets go of it when a run dies.
MOTION_LOCK = ".lock"
_held_locks = []


class LockBusy(Exception):
    pass


def take_motion_lock(motion_dir, wait_s=None):
    import fcntl
    import time
    os.makedirs(motion_dir, exist_ok=True)
    if any(h.name == os.path.join(motion_dir, MOTION_LOCK) for h in _held_locks):
        return None                 # this process holds it already (measure.py takes it before its check slot)
    wait_s = float(os.environ.get("IMPRIMATUR_MOTION_LOCK_WAIT", 900) if wait_s is None else wait_s)
    fh = open(os.path.join(motion_dir, MOTION_LOCK), "a+")
    t0, said = time.time(), False
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if time.time() - t0 >= wait_s:
                fh.close()
                raise LockBusy(f"another choreograph.py run on this deck still holds {os.path.join(motion_dir, MOTION_LOCK)} "
                               f"after {wait_s:.0f} s")
            if not said:
                print("waiting: another choreograph.py run is writing this deck's motion plan "
                      "(motion/.lock); this run starts when it has written", file=sys.stderr)
                said = True
            time.sleep(0.25)
    # (the file stays empty: a deck folder re-planned twice is byte-identical, and the flock is
    # the lock, not anything written in it)
    _held_locks.append(fh)
    return fh


def release_motion_locks():
    import fcntl
    while _held_locks:
        fh = _held_locks.pop()
        try:
            fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()


def write_json_atomic(path, data, **kw):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, **kw)
    os.replace(tmp, path)


def deck_cut_dir(dm, manifest_path=None):
    """The deck's one cut direction (A11). Deck-state `motion.cut_dir` wins; without it the suffix
    of the deck's own cut `motion.transition` (`push:down` → `down`) is the deck's direction, as
    SKILL.md § 3 records it; without either, the direction motion.json recorded last run. None when
    nothing names one. A value that is not a direction is returned as is (the caller warns)."""
    dm = dm or {}
    cd = dm.get("cut_dir")
    if cd is None and isinstance(dm.get("transition"), str):
        _, _, suffix = dm["transition"].strip().lower().partition(":")
        cd = suffix or None
    if cd is None and manifest_path and os.path.isfile(manifest_path):
        try:
            cd = json.load(open(manifest_path, encoding="utf-8")).get("cut_dir")
        except (OSError, ValueError):
            cd = None
    return cd


def main():
    try:
        return run()
    except LockBusy as e:
        print(f"error: {e}. Nothing was planned or written; run it again when the other run is done.", file=sys.stderr)
        return 3
    except NotReady as e:
        # Never a plan from a slide that was not there. A slide is injected only after every slide
        # of the run has been read, so nothing has been written.
        print(f"error: {e}\n       choreograph.py plans a slide only from its finished render: no slide was planned and no plan was written. "
              f"Check the network (or assemble the deck first — assemble_deck.py makes a folder that needs none) and run it again.", file=sys.stderr)
        return 2
    finally:
        release_motion_locks()


def resolve_slide_path(name, deck_dir):
    """A --files name: a bare or relative name is the deck's slide when --deck-dir holds it
    (motion.md § Overrides runs `--deck-dir D --files <touched>` from wherever the agent is;
    until 2026-12-14 the name was read against the cwd and the run stopped at "no such file").
    Otherwise, and for an absolute path, the path as given."""
    name = os.path.expanduser(name)
    if not os.path.isabs(name) and deck_dir and os.path.isfile(os.path.join(deck_dir, name)):
        return os.path.join(deck_dir, name)
    return os.path.abspath(name)


def deck_order(deck_dir, state):
    """The deck's slide files in order: deck-state's list (a slide not built yet keeps its place),
    else the folder's."""
    if not deck_dir:
        return []
    return [s["file"] for s in sorted(state.get("slides", []), key=lambda s: s.get("n", 0)) if s.get("file")] \
        or sorted(os.path.basename(p) for p in glob.glob(os.path.join(deck_dir, "*.html")) if SLIDE_RE.match(os.path.basename(p)))


def run():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", default=None)
    ap.add_argument("--files", nargs="*", default=None, help="Slide files (default: deck-state slides[])")
    ap.add_argument("--dry-run", action="store_true", help="Plan only; write nothing")
    ap.add_argument("--json", action="store_true", help="Print the specs as JSON")
    ap.add_argument("--strip", action="store_true", help="Remove the injected block from the slides")
    ap.add_argument("--check", action="store_true", help="Exit 1 if any injected spec is stale (body changed)")
    ap.add_argument("--summary", action="store_true", help="One line per slide from motion/motion.json")
    ap.add_argument("--stats", action="store_true", help="Print browser launches / timings on stderr")
    ap.add_argument("--no-steps", action="store_true", help="Plan no presenter steps for this deck (default: the layout decides, inside the deck's step budget)")
    ap.add_argument("--steps", action="store_true", help=argparse.SUPPRESS)   # ≤ 1.8.0: one step per beat. Steps are planned for every deck now; whether they are used is the viewer's toggle.
    ap.add_argument("--design-system", default=None)
    ap.add_argument("--carry-check", action="store_true",
                    help="Measure the deck's data-carry pairs (those touching --files, else all) and exit 1 if one would be refused; "
                         "writes nothing, needs no motion setting (the designer's check at chunk time)")
    args = ap.parse_args()

    deck_dir = os.path.abspath(args.deck_dir) if args.deck_dir else None
    if not deck_dir and not args.files:
        sys.exit("error: pass --deck-dir D, or --files … with --dry-run")
    if deck_dir and not os.path.isdir(deck_dir):
        sys.exit(f"error: no such deck dir: {deck_dir}")

    state = load_state(deck_dir) if deck_dir else {}
    motion_dir = os.path.join(deck_dir, "motion") if deck_dir else None
    manifest_path = os.path.join(motion_dir, "motion.json") if motion_dir else None

    # files
    if args.files:
        files = [resolve_slide_path(f, deck_dir) for f in args.files]
    else:
        files = [os.path.join(deck_dir, n_) for n_ in deck_order(deck_dir, state)]
    missing = [f for f in files if not os.path.isfile(f)]
    if missing:
        sys.exit("error: no such file: " + ", ".join(missing))

    if args.summary:
        if not manifest_path or not os.path.isfile(manifest_path):
            sys.exit("no motion/motion.json — run choreograph.py --deck-dir D first (or motion is disabled)")
        for line in summary_lines(json.load(open(manifest_path, encoding="utf-8"))):
            print(line)
        return 0

    if args.carry_check:
        if not deck_dir:
            sys.exit("error: --carry-check needs --deck-dir")
        order = [os.path.join(deck_dir, n_) for n_ in deck_order(deck_dir, state)]
        ok, lines = carry_check(order, files if args.files else None, load(args.design_system, deck_dir=deck_dir).canvas)
        for line in lines:
            print(line)
        return 0 if ok else 1

    if args.strip:
        if motion_dir:
            take_motion_lock(motion_dir)
        n = 0
        for f in files:
            src = open(f, encoding="utf-8").read()
            out = strip_block(src)
            if out != src:
                write_slide(f, out); n += 1
        if manifest_path and os.path.isfile(manifest_path):
            os.remove(manifest_path)
        print(f"stripped motion block from {n} slide(s)")
        return 0

    if args.check:
        stale, clean = [], 0
        for f in files:
            html = open(f, encoding="utf-8").read()
            spec = read_spec(html)
            if not spec:
                continue
            if spec.get("body_hash") != body_hash(html):
                stale.append(os.path.basename(f))
            else:
                clean += 1
        # a carried pair is measured on two slides: it is stale when either of them changed, or when
        # they are no longer neighbours (the offset in one slide's spec is the other slide's layout)
        pairs = stale_pairs(files)
        if stale:
            print("STALE motion spec (body changed since choreography): " + ", ".join(stale))
        for name, why in pairs:
            print(f"STALE carried pair: {name} — {why}")
        if stale or pairs:
            again = sorted(set(stale) | {n for n, _ in pairs})
            print(f"re-run: choreograph.py --deck-dir D --files {' '.join(again)}")
            return 1
        print(f"motion specs current on {clean} slide(s)")
        return 0

    # gating — the §1 decision, then the pack
    dm = deck_motion(state, deck_dir) if deck_dir else {"enabled": True}
    if deck_dir and os.path.isfile(os.path.join(deck_dir, "deck-state.json")) and not dm.get("enabled") and not args.dry_run:
        print("motion disabled for this deck (deck-state.json motion.enabled is not true) — nothing to do")
        return 0
    ds = load(args.design_system, deck_dir=deck_dir)
    if not ds.motion_enabled():
        print(f"pack {ds.name} declares no `motion` block — nothing to do")
        return 0
    pack_m = ds.motion()
    # GSAP from the deck's own vendor/ copy when assemble_deck.py put one there (an offline
    # deck), else from the pack's URL: the one place the block's data-gsap and the spec's
    # gsapUrl are decided.
    pack_m = dict(pack_m, gsapUrl=local_gsap_url(deck_dir, pack_m.get("gsapUrl")))
    if deck_dir and not args.dry_run:
        take_motion_lock(motion_dir)     # held until this run has written (main() lets go)
    fixed_steps = {}      # a --files re-run: the steps of the slides not planned in this run stand
    emph = emphasis_by_slide(deck_dir) if deck_dir else {}
    links = links_by_slide(deck_dir) if deck_dir else {}
    per_slide = slide_overrides(state)

    params = {
        "canvas": list(ds.canvas),
        "roleSelectors": {k: v for k, v in (pack_m.get("roleSelectors") or {}).items() if not str(k).startswith("$") and k != "never"},
        "neverSelectors": list((pack_m.get("roleSelectors") or {}).get("never") or []) + NEVER_MARKS,
        "chromeZonePx": int(pack_m.get("chromeZonePx", 100)),
        "driftSelectors": ((pack_m.get("idle") or {}).get("drift") or {}).get("selectors", []),
        "charts": pack_m.get("charts", True) is not False,     # false: a marked chart is read as before (one block, or left on stage)
    }

    from check_browser import open_browser
    import time
    t0 = time.time()
    specs, results = [], []
    scene_errors = []    # director scenes whose timing could not be resolved (H1): the run fails, by name
    prev_choices = {}
    variety = dm.get("variety") if isinstance(dm.get("variety"), str) else None
    # deck-wide memory for the hero budget. A --files re-run starts from what the other slides
    # of the deck already spent (motion.json), so one edited slide cannot buy a second hero.
    deck = {"hero": {}, "axis": {}, "order": [os.path.basename(f) for f in files]}
    # the deck's one direction for its moving cuts (A11): deck-state `motion.cut_dir`, else the suffix
    # of deck-state `motion.transition` (`push:down`), else motion.json `cut_dir`
    cd_ = deck_cut_dir(dm, manifest_path)
    if cd_ in CUT_DIRS:
        deck["cut_dir"] = cd_
    elif cd_ is not None:
        print(f"motion.cut_dir {cd_!r} is not one of {' | '.join(CUT_DIRS)} — ignored (the cuts keep their own direction)", file=sys.stderr)
    old_slides, asked = [], set(deck["order"])
    if args.files and deck_dir:
        # the deck's own order, not the last plan's: before the whole deck was planned once, a pair of a
        # carried element was refused as "alone" (2026-12-23)
        doing, order_ = asked, deck_order(deck_dir, state)
        deck["order"] = order_ + sorted(doing - set(order_)) if doing <= set(order_) else sorted(doing | set(order_))
    if args.files and manifest_path and os.path.isfile(manifest_path):
        try:
            old_slides = [s_ for s_ in json.load(open(manifest_path, encoding="utf-8")).get("slides", []) if s_["file"] in deck["order"]]
            deck["hero"] = {f_: e_ for f_, e_ in hero_slides(old_slides) if f_ not in doing}
            # … and from the direction the neighbouring slides already travel in
            deck["axis"] = {s_["file"]: (list(axis_of_slide(s_)) if axis_of_slide(s_) else None) for s_ in old_slides if s_["file"] not in doing}
            fixed_steps = {s_["file"]: s_.get("steps") or [] for s_ in old_slides
                           if s_["file"] not in doing and all(isinstance(x, list) for x in s_.get("steps") or [])}
            # (A7) the close echoes the cover's ambient motion: a run that does not plan the cover reads it from the last plan
            first_ = next((s_ for s_ in old_slides if deck["order"] and s_["file"] == deck["order"][0] and s_["file"] not in doing), None)
            if first_:
                deck["ambient_cover"] = [b_ for b_ in first_.get("idle") or [] if b_.get("effect") == "ambient"]
        except (OSError, ValueError, KeyError):
            pass
    carry_on = dm.get("carry") is not False       # deck-state motion.carry: false — no element is carried in this deck
    pulled = {}
    if args.files and carry_on:
        files, pulled = carry_neighbours(files, deck["order"], old_slides)
        if pulled:
            deck["hero"] = {f_: e_ for f_, e_ in deck["hero"].items() if f_ not in pulled}
            deck["axis"] = {f_: a_ for f_, a_ in deck["axis"].items() if f_ not in pulled}      # (a pulled neighbour is planned again: its direction too)
            fixed_steps = {f_: st_ for f_, st_ in fixed_steps.items() if f_ not in pulled}
    # the scenes handed in for this deck (scene_files.py): which file counts, what lost, what cannot be read.
    # A fault on a slide this run was asked for fails the run by name; the slide keeps the script's own version.
    handed = scene_files.read(deck_dir, labels=False, names=set(deck["order"]))
    director = handed.slides
    say_ = lambda f_: f"motion/{f_[0]}: {f_[1] + ': ' if isinstance(f_[1], str) else ''}{f_[2]}"
    mine_, others_ = handed.faults_for(asked)
    scene_errors += [say_(f_) for f_ in mine_]
    results += [f"scene — {x}" for x in handed.notes] + [f"scene not used — {say_(f_)}" for f_ in mine_ + others_]
    labelled = {}      # {file: the scene made from its data-part labels}: motion/labels.json
    # hero slides (cover, dividers/breathers, closing) take the hero-title gestures (slam, snap…)
    hero_roles = {k: v for k, v in (ds.get("templateRoles") or {}).items()
                  if k in ("cover", "breather", "closing") and isinstance(v, list)}
    if isinstance(dm.get("level"), str):
        pack_m = dict(pack_m, level=dm["level"])
    prev = None        # the slide before the current one in the deck: {"file", "regions"}
    carry_els, regions_of, hash_of, off_files = {}, {}, {}, set()     # per file, for the carried pairs (planned after the loop)
    charts_read = {}   # per file: what ECHARTS_READ_JS found (charts read, charts left as one block and why)
    morph_ids = {}     # per file: the carry ids a director scene asks to morph into it (H8)
    with open_browser() as browser:
        page = browser.new_page(viewport={"width": ds.canvas[0], "height": ds.canvas[1]})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        failed = watch_requests(page)

        def classify(path_):
            open_ready(page, path_, failed)       # raises NotReady: a slide that is not itself yet is never read
            name_ = os.path.basename(path_)
            # charts ECharts drew: read in this page, the answers stamped on its nodes for CLASSIFY_JS
            charts_read[name_] = page.evaluate(ECHARTS_READ_JS, {"emphasis": emph.get(slide_number(name_))}) if params["charts"] else {}
            out_ = page.evaluate(CLASSIFY_JS, params)
            src_ = open(path_, encoding="utf-8").read()
            hash_of[name_] = body_hash(strip_block(src_))
            if carry_on and isinstance(out_, dict) and not out_.get("error"):
                regions_of[name_] = out_.get("regions") or []
                if CARRY_MARK_RE.search(src_):          # (a deck without a mark never runs the measurement)
                    carry_els[name_] = carry_grounds(page, page.evaluate(CARRY_JS))
            return out_

        def with_scene(name_, spec_, scene_, from_):
            """The spec with this scene played on the slide open in `page` → (spec, notes). Whatever a
            scene holds that cannot be used is a SceneError: one bad beat never takes the run down."""
            said, spec_ = [], copy.deepcopy(spec_)
            try:
                resolved = page.evaluate(RESOLVE_JS, scene_selectors(scene_))
                texty = set(page.evaluate(HOLDS_TEXT_JS, turn_selectors(scene_))) if turn_selectors(scene_) else set()
                before_ = set(page.evaluate(HIDDEN_AT_REST_JS, morph_sources(scene_))) if morph_sources(scene_) else set()
                if morph_carries(scene_):
                    morph_ids[name_] = set(morph_carries(scene_))
                missing = [k for k, v in resolved.items() if not v]
                if missing:
                    said.append(f"{name_}: director scene — {len(missing)} selector(s) resolve to nothing: {', '.join(missing[:3])}")
                geo = page.evaluate(CENTRES_JS, travel_selectors(scene_)) if travel_selectors(scene_) else None     # (H4) where a travel's stops rest
                spec_ = apply_scene(spec_, scene_, resolved, (pack_m.get("durationMs") or {}).get("base", 450) / 1000.0,
                                    carried=[_carry_path_sel(e["path"]) for e in carry_els.get(name_) or [] if e.get("path")], texty=texty,
                                    before=before_, geo=geo)
            except SceneError:
                morph_ids.pop(name_, None)
                raise
            except (TypeError, ValueError, KeyError, IndexError, AttributeError) as e_:
                morph_ids.pop(name_, None)
                raise SceneError(f"scene {scene_.get('name') or 'director'!r}: a beat cannot be read ({type(e_).__name__}: {str(e_)[:120]})") from e_
            for eff_, why_ in spec_.pop("_idle_refused", None) or []:
                said.append(f"{name_}: director scene — idle `{eff_}` refused: {why_}")
            for id_, eff_, why_ in spec_.pop("_beat_refused", None) or []:
                said.append(f"{name_}: director scene — beat {id_} `{eff_}` refused: {why_}")
            if any(b_.get("effect") == "circumscribe" for b_ in spec_.get("beats") or []):
                spec_["accent"] = ds.color("accent")        # the outline is drawn in the pack's accent, never a colour of its own
            if from_ == scene_files.LABELS:
                spec_["scene_from"] = "labels"
            return spec_, said

        for f in files:
            name = os.path.basename(f)
            html = open(f, encoding="utf-8").read()
            override = per_slide.get(name) or {}
            if override.get("_top_level"):
                results.append(f"{name}: note — transition_in {override['transition_in']!r} read from the slide entry's top level "
                               "in deck-state.json; it belongs in the slide's `motion` object")
            before = deck["order"][deck["order"].index(name) - 1] if name in deck["order"] and deck["order"].index(name) > 0 else None
            if before and (not prev or prev["file"] != before):
                # a --files re-run: the slide before this one was not classified in this run
                bp = os.path.join(os.path.dirname(f), before)
                bc = classify(bp) if os.path.isfile(bp) else {}
                prev = {"file": before, "regions": bc.get("regions") or []} if not bc.get("error") else None
            elif not before:
                prev = None
            if override.get("enabled") is False:
                if not args.dry_run and BLOCK_RE.search(html):
                    write_slide(f, strip_block(html))
                results.append(f"{name}: motion off for this slide (deck-state override)")
                off_files.add(name)
                carry_els[name] = [{"id": i_} for i_ in sorted(CARRY_MARK_RE.findall(strip_block(html)))]     # (its marks, so a pair across it is refused by name)
                continue
            params["emphasisSel"] = override.get("emphasis_sel") if isinstance(override.get("emphasis_sel"), str) else None
            classified = classify(f)
            params["emphasisSel"] = None
            if classified.get("error"):
                results.append(f"{name}: {classified['error']}")
                prev = None
                continue
            n = slide_number(name)
            stem = classified.get("template") or ""
            base = re.sub(r"-(focal|asymmetric|compact|enhanced|featured|minimal|dark|classic|panel|left)$", "", stem)
            hero = any(stem in v or base in v for k, v in hero_roles.items())
            join_first = None
            if JOIN_MARK_RE.search(html):      # (2026-12-19) a mark this slide shares with the slide before opens its body
                # the slide before in the folder (not this run's order: a run over one slide still knows it)
                sib_ = sorted(os.path.basename(x) for x in glob.glob(os.path.join(os.path.dirname(f), "[0-9][0-9]-*.html")))
                k_ = sib_.index(name) if name in sib_ else -1
                pp_ = os.path.join(os.path.dirname(f), sib_[k_ - 1]) if k_ > 0 else None
                try:
                    prev_ids = set(JOIN_MARK_RE.findall(strip_block(open(pp_, encoding="utf-8").read()))) if pp_ else set()
                except OSError:
                    prev_ids = set()
                join_first = [_carry_path_sel(j_["path"]) for j_ in page.evaluate(JOIN_JS)
                              if j_.get("path") and j_.get("id") in prev_ids] or None
            spec = build_spec(classified, pack_m, name, classified.get("template"), body_hash(strip_block(html)),
                              emphasis_text=emph.get(n), slide_override=override,
                              want_steps=False if args.no_steps else (override.get("steps") if isinstance(override.get("steps"), bool) else None),
                              canvas=ds.canvas,
                              slide_n=n if n is not None else len(specs) + 1, prev_choices=prev_choices, variety=variety,
                              hero=hero, link=links.get(n), deck=deck, prev=prev,
                              chart_notes=chart_notes(charts_read.get(name)), join_first=join_first)
            prev = {"file": name, "regions": classified.get("regions") or []}
            tries = [(director[name], handed.source[name])] if name in director else []
            if motion_labels.MARK_RE.search(html):
                made, notes_ = motion_labels.compile_page(
                    page, spec, pack_m, join=join_first or (), carried=[_carry_path_sel(e["path"]) for e in carry_els.get(name) or [] if e.get("path")],
                    arriving=({e["id"] for e in carry_els.get(name) or []} & {e["id"] for e in carry_els.get(before) or []})
                    - _refused_here(carry_els.get(before), carry_els.get(name)))
                results += [f"{name}: labels — {x}" for x in notes_]
                if made:
                    labelled[name] = made
                    tries.append((made, scene_files.LABELS))
            for scene, from_ in tries:
                try:
                    spec, said_ = with_scene(name, spec, scene, from_)
                except SceneError as e_:
                    # (H1) a timing that cannot be resolved, a beat that cannot be read: the slide keeps the script's version, the run fails by name
                    results.append(f"{name}: director scene refused — {e_}")
                    if name in asked:
                        scene_errors.append(f"{name}: director {e_} (motion/{from_})")
                    continue
                results += said_
                break
            if "data-mark-ink" in html:
                spec = plan_marks(spec, page.evaluate(MARKS_JS))      # a drawn mark: traced once its line has landed (H12)
            depth, depth_note = depth_idle(pack_m, any(stem in v or base in v for k, v in hero_roles.items() if k in DEPTH_ROLES), html)
            if depth:
                spec["idle"] = list(spec.get("idle") or []) + [depth]
            if depth_note:
                results.append(f"{name}: {depth_note}")
            if AMBIENT_MARK_RE.search(strip_block(html)):     # (A7) living bookends: the cover's imagery, echoed on the close
                k_ = deck["order"].index(name) if name in deck["order"] else -1
                role_ = next((k for k, v in hero_roles.items() if k in AMBIENT_ROLES and (stem in v or base in v)), None)
                bookend = ("cover" if k_ == 0 or role_ == "cover" else
                           "close" if (k_ == len(deck["order"]) - 1 and k_ > 0) or role_ == "closing" else None)
                amb, amb_notes = ambient_idle(ambient_dial(pack_m, dm), bookend, page.evaluate(AMBIENT_JS), cover=deck.get("ambient_cover"))
                if amb:
                    spec["idle"] = list(spec.get("idle") or []) + amb
                    spec["bookend"] = bookend
                    if bookend == "cover":
                        deck["ambient_cover"] = amb
                results += [f"{name}: {x}" for x in amb_notes]
            if JOIN_MARK_RE.search(html):          # (2026-12-19) where the subject joins of this slide are: read by story_score.py
                spec["join"] = [{"id": j_["id"], "sel": _carry_path_sel(j_["path"])} for j_ in page.evaluate(JOIN_JS) if j_.get("path")]
            specs.append(spec)
            results.append((f, spec))
        # a carried pair needs both rests: the neighbours of a planned slide that are not planned in this run are measured too
        if carry_on:
            for name in [s_["file"] for s_ in specs]:
                k_ = deck["order"].index(name) if name in deck["order"] else -1
                for nb in ([deck["order"][k_ + 1]] if 0 <= k_ < len(deck["order"]) - 1 else []):
                    np_ = os.path.join(os.path.dirname(files[0]), nb)
                    if nb not in hash_of and os.path.isfile(np_) and CARRY_MARK_RE.search(open(np_, encoding="utf-8").read()) and carry_els.get(name):
                        classify(np_)

    # carried pairs: planned over the deck's neighbours once every slide of this run is measured,
    # and before the step budget (a carried element's beat is not a step)
    if carry_on:
        results.extend(plan_carries(deck["order"], {s_["file"]: s_ for s_ in specs}, carry_els, regions_of, hash_of, off_files,
                                    allowed=set(pack_m.get("allowedEffects") or []),
                                    fast_s=((pack_m.get("durationMs") or {}).get("fast", 300) or 300) / 1000.0, morph=morph_ids))
    for name, why in sorted(pulled.items()):
        results.append(f"{name}: planned again — {why}")
    # a brief that asks for a carried element (a `Carry:` line) and got none: said, so the mark is not forgotten
    if carry_on and deck_dir:
        for s_ in specs:
            want = brief_field(deck_dir, "Carry").get(slide_number(s_["file"]))
            if want and not re.match(r"^\W*(none|no|n/a)\b", want.strip().lower()) and not (s_.get("carry") or {}).get("move"):
                results.append(f"{s_['file']}: the brief asks for a carried element (Carry: {want[:60]}) and none is planned — mark the thing on this slide and on the one "
                               "before it with the same data-carry id" + ("; a marked pair was refused (above)" if s_.get("carry_refused") else ""))

    # the deck's step budget is a decision over all its slides: only now is a spec final
    stepping = select_steps(specs, deck["order"], fixed_steps)
    busy = set()        # slides somebody edited while this run was planning them: not written
    for k, r in enumerate(results):
        if isinstance(r, str):
            continue
        f, spec = r
        name, st = os.path.basename(f), (f", {len(spec['steps'])} steps ({spec.get('step_kind')})" if spec.get("steps") else "")
        if not args.dry_run:
            what = inject(f, spec, pack_m.get("gsapUrl"))
            if what == BUSY:
                busy.add(name)
                results[k] = f"{name}: not written — it {BUSY}; plan it again: choreograph.py --deck-dir D --files {name}"
                if name in asked:
                    scene_errors.append(results[k])
                continue
            results[k] = (f"{name}: {what} — {len(spec['beats'])} beats, {spec['total_ms']} ms{st}"
                          f"{', emphasis via ' + spec['emphasis']['from'] + EMPHASIS_SAID.get((spec.get('effects') or {}).get('emphasis'), '') if spec.get('emphasis') else ''}")
        else:
            results[k] = f"{name}: {len(spec['beats'])} beats, {spec['total_ms']} ms{st} (dry run)"

    if not args.dry_run and deck_dir:
        os.makedirs(motion_dir, exist_ok=True)
        shutil.copyfile(RUNTIME_SRC, os.path.join(motion_dir, "motion.js"))
        specs = [s_ for s_ in specs if s_["file"] not in busy]          # (the plan never claims a slide it did not write)
        manifest = {"v": 1, "engine": ENGINE_VERSION, "deck": state.get("deck"), "language": language_of(pack_m),
                    "transition": {**(pack_m.get("transition") or {}), **({"type": dm["transition"]} if isinstance(dm.get("transition"), str) else {})},
                    "steps": bool(dm.get("steps")), "slides": specs, **({"cut_dir": deck["cut_dir"]} if deck.get("cut_dir") else {})}
        if manifest_path and os.path.isfile(manifest_path):
            # keep specs of slides not re-choreographed this run (--files subset)
            try:
                old = json.load(open(manifest_path, encoding="utf-8"))
                done = {s["file"] for s in specs}
                manifest["slides"] = sorted([s for s in old.get("slides", []) if s["file"] not in done and os.path.isfile(os.path.join(deck_dir, s["file"]))] + specs,
                                            key=lambda s: s["file"])
            except (OSError, ValueError):
                pass
        manifest["transitions"] = {s["file"]: s["transition_in"] for s in manifest["slides"] if s.get("transition_in")}
        # carried pairs over the whole deck, and every pair that was marked and refused (with its reason)
        carried = [{"from": s["carry"]["from"], "to": s["file"], "id": mv["id"], "dx": mv["dx"], "dy": mv["dy"]}
                   for s in manifest["slides"] for mv in (s.get("carry") or {}).get("move") or []]
        refused = [dict(r, to=s["file"]) for s in manifest["slides"] for r in s.get("carry_refused") or []]
        if carried or refused:
            manifest["carried"], manifest["carry_refused"] = carried, refused
        # presenter steps over the whole deck: how many slides are stepped and what the deck costs in key presses
        manifest["stepping"] = dict(step_stats(manifest), budget=PRESS_BUDGET, share=STEP_SHARE)
        manifest["axes"] = dict(axis_stats(manifest), limit=AXIS_STREAK)
        write_json_atomic(manifest_path, manifest, indent=1, ensure_ascii=False)
        scene_files.write_labels(deck_dir, labelled, planned={os.path.basename(f) for f in files} - busy)
        write_index_transitions(deck_dir, manifest["transitions"])

    if args.json:
        print(json.dumps({"slides": specs}, indent=1, ensure_ascii=False))
    else:
        for r in results:
            print(r)
        if stepping["slides"]:
            st_ = step_stats(manifest) if (not args.dry_run and deck_dir) else stepping
            print(f"steps: {st_['slides']} of {st_['of']} slides stepped, {st_['presses']} key presses with stepping on "
                  f"({st_['per_slide']:.2f} per slide; budget {PRESS_BUDGET})")
        if not args.dry_run and deck_dir:
            print(f"wrote {manifest_path}; runtime motion/motion.js")
    if args.stats:
        print(f"browser_launches=1 files={len(files)} seconds={time.time() - t0:.1f}", file=sys.stderr)
    for e_ in scene_errors:
        print(f"ERROR {e_}", file=sys.stderr)
    return 1 if scene_errors else 0


if __name__ == "__main__":
    sys.exit(main())
