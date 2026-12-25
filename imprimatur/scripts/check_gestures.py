#!/usr/bin/env python3
"""
The gesture catalogue (`scripts/motion/gestures.json`) against the code that implements it.

The motion vocabulary lives in three places: prose in references/motion.md, Python in
choreograph.py (which effects it emits, rewrites and refuses) and JavaScript in motion/motion.js
(the `case` that plays each one) plus motion/viewer.js (the cuts). The catalogue is the
machine-readable view the motion director picks from and the motion critic scores variety
against — so it must never become a second source of truth that drifts. This lint FAILs when:

  * the runtime plays a gesture (a `case` in addBeat / addIdle, a cut in viewer.js) that the
    catalogue lacks, or the catalogue lists one the runtime cannot play;
  * choreograph.py names an effect (compared, assigned, in HTML_ONLY_EFFECTS, in a beat dict)
    or ds_config's default allowedEffects does, and the catalogue lacks it; a Link / transition
    scheme names a cut the catalogue lacks; HTML_ONLY_EFFECTS differs from the `htmlOnly` flags;
  * the personalities differ from choreograph.PERSONALITIES, or an allowlist contradicts it:
    a gesture the runtime turns into a no-op unless the personality may scale text (`if
    (!cfg.textScale) break`) lists a personality whose textScale is false; a gesture whose
    runtime case is guarded to one personality lists another; a gesture that transform-scales
    text without that gate lists a no-text-scale personality without a written `exception`;
  * what the runtime case paints (opacity, translate, top, scale, rotate, filter, clip-path,
    text writes, inserted nodes, stroke dashes, background, text stroke) differs from the
    entry's `paints`, its `cost` class does not follow from them, its defocus radius differs
    from `blurPx` (or from check_motion.py's cost table), or a parameter the case reads
    (`beat.<name>`) is not declared — or a declared one is never read;
  * an exclusion (`notWith`) is one-sided or names an unknown gesture, or a role is unknown;
  * the catalogue's presenter-step limits (`steps`: steps per slide, the share of a deck that is
    stepped, key presses per slide) differ from choreograph's STEP_MIN / STEP_MAX / STEP_SHARE /
    PRESS_BUDGET — the planner enforces them, the catalogue is where an agent reads them;
  * a gesture's `travels` (how it moves across the slide: along the beat's `dir`, along one axis, in
    its one direction, or not at all) differs from choreograph.TRAVEL — the table the planner keeps
    a slide on one axis with — or says `dir` decides while the runtime case never reads the beat's
    direction; or the catalogue's `axis.streak` differs from choreograph.AXIS_STREAK;
  * the ACTIVE pack's motion block (allowedEffects, roleEffects) asks for a gesture nobody
    implements. A pack that binds a gesture its personality does not allow is printed as a note
    (choreograph rewrites it; the pack is the owner's call), never a failure.

Usage:
    check_gestures.py                 # the lint (validate_all.sh stage)
    check_gestures.py --derive        # what the code says, per gesture (to write an entry)
    check_gestures.py --deck D        # per-deck usage against budgetPerDeck, notWith and the step limits (motion-crit),
                                      # the hero budget, the order of every marked chart's plan, and one axis per
                                      # slide (no slide mixes directions; at most three in a row travel the same way)
"""
import argparse
import ast
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
CATALOGUE = os.path.join(HERE, "motion", "gestures.json")
RUNTIME = os.path.join(HERE, "motion", "motion.js")
VIEWER = os.path.join(HERE, "motion", "viewer.js")
CHOREO = os.path.join(HERE, "choreograph.py")
CHECK_MOTION = os.path.join(HERE, "check_motion.py")
DS_CONFIG = os.path.join(HERE, "ds_config.py")

# parameters every beat may carry; the runtime's addBeat preamble reads them for every effect
COMMON = {"id", "role", "sel", "at", "dur", "stagger", "n", "order", "from", "ease", "dist", "dir", "effect", "text", "col",
          "parallax", "followThrough"}
PAINTS = [   # (class, regex over a runtime case body)
    ("opacity", r"\bopacity\s*:"), ("translate", r"\b[xy]\s*:"), ("top", r"\btop\s*:"), ("scale", r"\bscale[XY]?\s*(?::|=(?!=))"),
    ("rotate", r"\brotation\s*:|\.style\.rotate\s*="), ("filter", r"\bfilter\s*:"), ("clip", r"\bclipPath\s*:"), ("text", r"textContent\s*=(?!=)"),
    ("dom", r"createElement(?:NS)?\("), ("stroke", r"strokeDash"), ("background", r"backgroundPosition\s*:"),
    ("text-stroke", r"WebkitTextStroke"), ("geometry", r"baseVal\.value"),      # an SVG shape's own width / height / x / y
    ("fill", r"\bfillOpacity\s*:|\bbackgroundColor\s*:"),                       # a shape's fill or a box's background repainted every frame
]
HIGH, MEDIUM = {"filter", "text", "dom"}, {"clip", "stroke", "scale", "top", "background", "text-stroke", "geometry", "fill"}
# a case that hands its work to a helper is read through it (the chart gestures are one line each in addBeat)
HELPERS = {"followThrough(": "followThrough", "nudge(": "nudge", "growBar(": "growBar", "strokeReveal(": ["strokeReveal", "penAlong"], "penAlong(": "penAlong",
           "tokenTravel(": "tokenTravel", "sweepRing(": "sweepRing", "solidify(": "solidify", "turnTween(": "turnWriter",
           # (2026-12, H8–H12) a helper that draws through helpers of its own is read with them (a list)
           "morphBox(": ["morphBox", "shellFrame", "morphShell"], "keyMorph(": ["keyMorph", "pairOf", "prepareKeyMorph"],
           "writeIn(": ["writeIn", "prepareWrite", "strokeReveal", "penAlong"], "copyTo(": ["copyTo", "prepareCopy"], "circumscribe(": ["circumscribe", "prepareCircle"]}
SHAPE_ROLES = {"bar", "arc", "connector", "svg-card", "image", "chartBlock", "scene", "visit", "chart-mark", "chart-note", "chart-frame"}


def cost_of(paints):
    p = set(paints)
    return "high" if p & HIGH else ("medium" if p & MEDIUM else "low")


def _func_body(src, name):
    m = re.search(r"function " + re.escape(name) + r"\s*\([^)]*\)\s*\{", src)
    if not m:
        return ""
    i, depth = m.end(), 1
    while depth and i < len(src):
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.end():i - 1]


def _cases(block):
    """{name: body} for every `case "x":` label run in a switch body (shared bodies repeat)."""
    out = {}
    parts = re.split(r"\n\s*((?:case \"[^\"]+\":\s*)+)", block)
    for i in range(1, len(parts), 2):
        body = re.split(r"\n\s*default:", parts[i + 1])[0]
        for nm in re.findall(r'case "([^"]+)"', parts[i]):
            out[nm] = body
    return out


def runtime_gestures(src=None):
    src = src if src is not None else open(RUNTIME, encoding="utf-8").read()
    add = _func_body(src, "addBeat")
    sw = add[add.index("switch (beat.effect)"):]
    beats = _cases(sw)
    idle = _cases(_func_body(src, "addIdle"))
    helpers = {k: "".join(_func_body(src, f) for f in (v if isinstance(v, list) else [v])) for k, v in HELPERS.items()}
    # the cover's depth drift (H14): its helper's body and the runtime's travel cap
    helpers["depthDrift("] = _func_body(src, "depthDrift")
    m = re.search(r"var DEPTH_MAX_PX\s*=\s*(\d+(?:\.\d+)?)", src)
    helpers["const:DEPTH_MAX_PX"] = m.group(1) if m else ""
    # living bookends (A7): the ambient loop's helper, its per-slide budget and its caps
    helpers["ambientLoop("] = _func_body(src, "ambientLoop")
    m = re.search(r"var AMBIENT_MAX\s*=\s*(\d+)", src)
    helpers["const:AMBIENT_MAX"] = m.group(1) if m else ""
    m = re.search(r"var AMBIENT_CAP\s*=\s*\{([^}]*)\}", src)
    helpers["const:AMBIENT_CAP"] = m.group(1) if m else ""
    return beats, idle, helpers


def derive(name, body, helpers):
    """What the code says about one gesture."""
    text = body + "".join(h for k, h in helpers.items() if k in body)
    paints = sorted({c for c, rx in PAINTS if re.search(rx, text)})
    blur = [int(x) for x in re.findall(r"blurPx\((\d+)", body)]
    if "fpBlur" in body:                      # focus-pull: radius from the beat, default 5
        blur.append(int(re.search(r"beat\.blur \|\| (\d+)", body).group(1)))
    gated = bool(re.search(r"cfg\.textScale", text))
    noop = bool(re.match(r"\s*(?://[^\n]*\n\s*)*if \(!cfg\.textScale\) break;", body)) or \
        bool(re.match(r"\s*(?://[^\n]*\n\s*)*if \(cfg\.textScale\)[^\n]*;\s*break;", body))
    guard = re.findall(r'spec\.language !== "(\w+)"', body)
    params = sorted({p for p in re.findall(r"beat\.(\w+)", text) if not p.startswith("_")} - COMMON)     # (a helper the case calls reads them too)
    scale_ungated = bool(re.search(r"\bscale[XY]?\s*(?::|=(?!=))", body)) and not gated
    reads_dir = bool(re.search(r"\balong\(beat|\btravel\(|\btopSign\(beat|beat\.dir\b", body))
    return {"paints": paints, "cost": cost_of(paints), "blurPx": max(blur) if blur else None,
            "textScaleGated": gated, "noopWithoutTextScale": noop, "onlyFor": guard[0] if guard else None,
            "heroScale": "heroScale" in body, "ungatedScale": scale_ungated, "params": params, "readsDir": reads_dir}


def choreograph_effects(src=None):
    """Every effect name choreograph.py handles: compared with / assigned to `effect`/`eff`, a
    beat dict's "effect" value, the HTML_ONLY_EFFECTS set."""
    tree = ast.parse(src if src is not None else open(CHOREO, encoding="utf-8").read())
    found = set()

    def is_effect(n):
        if isinstance(n, ast.Name) and n.id in ("effect", "eff"):
            return True
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == "effect":
            return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
                and isinstance(n.args[0], ast.Constant) and n.args[0].value == "effect":
            return True
        return False

    def consts(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return [n.value]
        if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
            return [e.value for e in n.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if isinstance(n, ast.IfExp):
            return consts(n.body) + consts(n.orelse)
        if isinstance(n, ast.BoolOp):
            return [c for v in n.values for c in consts(v)]
        return []

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            sides = [node.left] + node.comparators
            if any(is_effect(s) for s in sides):
                for s in sides:
                    found.update(consts(s))
        elif isinstance(node, ast.Assign) and any(is_effect(t) for t in node.targets):
            found.update(consts(node.value))
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "effect":
                    found.update(consts(v))
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "HTML_ONLY_EFFECTS" for t in node.targets):
            found.update(consts(node.value))
    return found


def choreograph_tables():
    import choreograph
    return {"personalities": choreograph.PERSONALITIES, "html_only": set(choreograph.HTML_ONLY_EFFECTS),
            "links": set(choreograph.LINK_TRANSITIONS.values()), "schemes": set(choreograph.TRANSITION_SCHEMES),
            "hero": set(choreograph.HERO_GESTURES), "text_transform": set(choreograph.TEXT_TRANSFORM_GESTURES),
            "stage_scale": set(choreograph.STAGE_SCALE_TRANSITIONS),
            "directed": {"cuts": set(choreograph.DIRECTED_CUTS), "dirs": list(choreograph.CUT_DIRS)},
            "steps": {"perSlide": [choreograph.STEP_MIN, choreograph.STEP_MAX], "share": choreograph.STEP_SHARE,
                      "pressesPerSlide": choreograph.PRESS_BUDGET},
            "carry": {"perCut": choreograph.CARRY_MAX},
            "travel": {k: ({"dir": "dir", "y": "up|down", "x": "left|right"}.get(v) if isinstance(v, str) else v[1]) for k, v in choreograph.TRAVEL.items()},
            "axis": {"streak": choreograph.AXIS_STREAK},
            "recipes": set(getattr(choreograph, "SCENE_RECIPES", ())),
            "annotation": annotation_table(),
            "depth": {"maxPx": choreograph.DEPTH_MAX_PX, "templateRoles": list(choreograph.DEPTH_ROLES)},
            "ambient": {"max": choreograph.AMBIENT_MAX, "caps": dict(choreograph.AMBIENT_CAP), "modes": list(choreograph.AMBIENT_MODES),
                        "templateRoles": list(choreograph.AMBIENT_ROLES), "dials": list(choreograph.AMBIENT_DIALS)},
            "roles": set(choreograph.TIER) | {"emphasis", "hero-title", "scene", "visit"}}


def annotation_table():
    """The drawn annotation mark's limits as annotate_marks.py enforces them (H12)."""
    import annotate_marks as am
    return {"kinds": list(am.MARK_KINDS), "perDeck": am.MARK_MAX, "revealS": am.MARK_S, "afterLineS": am.MARK_GAP_S,
            "packKey": "motion." + am.PACK_KEY, "packValues": list(am.PACK_VALUES)}


def viewer_transitions(src=None):
    src = src if src is not None else open(VIEWER, encoding="utf-8").read()
    m = re.search(r"DEFAULT_MS\s*=\s*\{([^}]*)\}", src)
    keys = set(re.findall(r'"?([\w-]+)"?\s*:', m.group(1))) if m else set()
    return keys


def check_motion_radius(src=None):
    src = src if src is not None else open(CHECK_MOTION, encoding="utf-8").read()
    m = re.search(r"radius\s*=\s*(\{[^}]*\})", src)
    return ast.literal_eval(m.group(1)) if m else {}


def ds_default_effects(src=None):
    src = src if src is not None else open(DS_CONFIG, encoding="utf-8").read()
    m = re.search(r'"allowedEffects"\s*:\s*\[([^\]]*)\]', src)
    return set(re.findall(r'"([\w-]+)"', m.group(1))) if m else set()


def depth_lint(I, idle, helpers, tables):
    """The cover's depth drift (H14): the catalogue's travel cap, slide roles and parameters
    against the runtime (DEPTH_MAX_PX, what depthDrift reads) and choreograph (DEPTH_MAX_PX,
    DEPTH_ROLES). A drift that could travel further than the catalogue says, or play on a slide
    the catalogue does not name, is the drift this lint exists for."""
    fails = []
    g, body = I.get("depth-drift"), helpers.get("depthDrift(") or ""
    if g is None:
        return fails
    d = tables.get("depth") or {}
    try:
        rt = float(helpers.get("const:DEPTH_MAX_PX") or "nan")
    except ValueError:
        rt = float("nan")
    if g.get("maxPx") != d.get("maxPx") or g.get("maxPx") != rt:
        fails.append(f"idle `depth-drift`: catalogue maxPx {g.get('maxPx')} ≠ choreograph.DEPTH_MAX_PX {d.get('maxPx')} / motion.js DEPTH_MAX_PX {helpers.get('const:DEPTH_MAX_PX') or 'missing'}")
    if list(g.get("templateRoles") or []) != list(d.get("templateRoles") or []):
        fails.append(f"idle `depth-drift`: catalogue templateRoles {g.get('templateRoles')} ≠ choreograph.DEPTH_ROLES {d.get('templateRoles')}")
    if g.get("optIn") != "motion.coverDepth":
        fails.append("idle `depth-drift`: must say it is opt-in per pack (optIn: motion.coverDepth)")
    reads = sorted({p for p in re.findall(r"\bb\.(\w+)", body) if not p.startswith("_")})
    declared = sorted((g.get("params") or {}).keys())
    if reads != declared:
        fails.append(f"idle `depth-drift`: the runtime reads b.{reads}, the catalogue declares params {declared}")
    if "depth-drift" in idle and "depthDrift(" not in idle["depth-drift"]:
        fails.append("idle `depth-drift`: the addIdle case no longer hands the stack to depthDrift()")
    return fails


def ambient_lint(I, idle, helpers, tables):
    """Living bookends (A7): the catalogue's per-slide budget, amplitude caps, modes, slide roles,
    opt-in and parameters against the runtime (AMBIENT_MAX, AMBIENT_CAP, what ambientLoop reads) and
    choreograph (AMBIENT_MAX, AMBIENT_CAP, AMBIENT_ROLES, AMBIENT_DIALS)."""
    fails = []
    g, body = I.get("ambient"), helpers.get("ambientLoop(") or ""
    if g is None:
        return fails
    a = tables.get("ambient") or {}
    rt_max = helpers.get("const:AMBIENT_MAX") or ""
    if g.get("maxPerSlide") != a.get("max") or str(g.get("maxPerSlide")) != rt_max:
        fails.append(f"idle `ambient`: catalogue maxPerSlide {g.get('maxPerSlide')} ≠ choreograph.AMBIENT_MAX {a.get('max')} / motion.js AMBIENT_MAX {rt_max or 'missing'}")
    rt_cap = {k: float(v) for k, v in re.findall(r"(\w+):\s*([\d.]+)", helpers.get("const:AMBIENT_CAP") or "")}
    if {k: float(v) for k, v in (g.get("caps") or {}).items()} != {k: float(v) for k, v in (a.get("caps") or {}).items()} or rt_cap != {k: float(v) for k, v in (g.get("caps") or {}).items()}:
        fails.append(f"idle `ambient`: catalogue caps {g.get('caps')} ≠ choreograph.AMBIENT_CAP {a.get('caps')} / motion.js AMBIENT_CAP {rt_cap or 'missing'}")
    if sorted(g.get("modes") or {}) != sorted(a.get("modes") or []):
        fails.append(f"idle `ambient`: catalogue modes {sorted(g.get('modes') or {})} ≠ choreograph.AMBIENT_MODES {sorted(a.get('modes') or [])}")
    if list(g.get("templateRoles") or []) != list(a.get("templateRoles") or []):
        fails.append(f"idle `ambient`: catalogue templateRoles {g.get('templateRoles')} ≠ choreograph.AMBIENT_ROLES {a.get('templateRoles')}")
    if g.get("optIn") != "motion.ambient" or list(g.get("dials") or []) != list(a.get("dials") or []):
        fails.append(f"idle `ambient`: must say it is opt-in per pack (optIn: motion.ambient) with the dials {a.get('dials')}")
    reads = sorted({p for p in re.findall(r"\bb\.(\w+)", body) if not p.startswith("_")} - {"sel"})
    declared = sorted((g.get("params") or {}).keys())
    if reads != declared:
        fails.append(f"idle `ambient`: the runtime reads b.{reads}, the catalogue declares params {declared}")
    if "ambient" in idle and "ambientLoop(" not in idle["ambient"]:
        fails.append("idle `ambient`: the addIdle case no longer hands the beat to ambientLoop()")
    return fails


def lint(cat, beats=None, idle=None, helpers=None, choreo=None, tables=None, viewer=None, radius=None, ds_defaults=None):
    if beats is None:
        beats, idle, helpers = runtime_gestures()
    choreo = choreograph_effects() if choreo is None else choreo
    tables = choreograph_tables() if tables is None else tables
    viewer = viewer_transitions() if viewer is None else viewer
    radius = check_motion_radius() if radius is None else radius
    ds_defaults = ds_default_effects() if ds_defaults is None else ds_defaults
    G = cat.get("gestures") or {}
    I = cat.get("idle") or {}
    T = cat.get("transitions") or {}
    P = tables["personalities"]
    fails = []
    # 1 · parity with the runtime
    for nm in sorted(set(beats) - set(G)):
        fails.append(f"runtime plays `{nm}` (motion.js addBeat) — the catalogue has no entry")
    for nm in sorted(set(G) - set(beats)):
        fails.append(f"catalogue lists `{nm}` — motion.js has no case for it")
    for nm in sorted(set(idle) - set(I)):
        fails.append(f"runtime idle `{nm}` (motion.js addIdle) — not in the catalogue's idle list")
    for nm in sorted(set(I) - set(idle)):
        fails.append(f"catalogue idle `{nm}` — motion.js addIdle has no case for it")
    T = {k: v for k, v in T.items() if not k.startswith("$")}
    for nm in sorted(viewer - set(T)):
        fails.append(f"viewer.js cut `{nm}` — not in the catalogue's transitions")
    for nm in sorted(set(T) - viewer):
        fails.append(f"catalogue transition `{nm}` — viewer.js does not know it")
    # 2 · what choreograph and ds_config name
    known = set(G) | set(I)
    for nm in sorted(choreo - known - {"last", "hold"}):
        fails.append(f"choreograph.py handles effect `{nm}` — the catalogue lacks it")
    # 2a · the drawn annotation mark (H12): the limits an agent reads are the ones annotate_marks.py enforces
    if "annotation" in tables:
        have_m = {k: v for k, v in (cat.get("annotation") or {}).items() if not k.startswith("$") and k != "gesture"}
        if have_m != tables["annotation"]:
            fails.append(f"catalogue annotation {have_m} ≠ annotate_marks.py {tables['annotation']}")
        if (cat.get("annotation") or {}).get("gesture") not in G:
            fails.append(f"catalogue annotation: gesture `{(cat.get('annotation') or {}).get('gesture')}` is not in the catalogue")
    # 2b · recipes (2026-12): scene beats choreograph expands into gestures — the same names on both sides, made of real gestures
    R = {k: v for k, v in (cat.get("recipes") or {}).items() if not k.startswith("$")}
    if "recipes" in tables and set(R) != tables["recipes"]:
        fails.append(f"catalogue recipes {sorted(R)} ≠ choreograph.SCENE_RECIPES {sorted(tables['recipes'])}")
    for nm, r in sorted(R.items()):
        for g in r.get("expandsTo") or []:
            if g not in G:
                fails.append(f"recipe `{nm}` expands to `{g}` — no such gesture in the catalogue")
        if nm in G or nm in I:
            fails.append(f"recipe `{nm}` is also a gesture: a recipe is never played as such")
    for nm in sorted(ds_defaults - set(G)):
        fails.append(f"ds_config default allowedEffects names `{nm}` — the catalogue lacks it")
    for nm in sorted((tables["links"] | tables["schemes"]) - set(T)):
        fails.append(f"choreograph's Link / transition schemes name the cut `{nm}` — the catalogue lacks it")
    html_only = {n for n, g in G.items() if g.get("htmlOnly")}
    if html_only != tables["html_only"]:
        fails.append(f"htmlOnly flags {sorted(html_only)} ≠ choreograph.HTML_ONLY_EFFECTS {sorted(tables['html_only'])}")
    # 3 · personalities
    names = cat.get("personalities") or []
    if sorted(names) != sorted(P):
        fails.append(f"catalogue personalities {sorted(names)} ≠ choreograph.PERSONALITIES {sorted(P)}")
    text_scale = {k for k, v in P.items() if v.get("textScale")}
    # 3b · the hero budget and the cuts that scale a stage: the catalogue's view must be the planner's
    if "hero" in tables:
        if set(cat.get("heroGestures") or []) != tables["hero"]:
            fails.append(f"catalogue heroGestures {sorted(cat.get('heroGestures') or [])} ≠ choreograph.HERO_GESTURES {sorted(tables['hero'])}")
        want_b = {k: v.get("heroBudget") for k, v in P.items()}
        have_b = {k: v for k, v in (cat.get("heroBudget") or {}).items() if not k.startswith("$")}
        if have_b != want_b:
            fails.append(f"catalogue heroBudget {have_b} ≠ choreograph.PERSONALITIES heroBudget {want_b}")
        for nm in sorted(tables.get("text_transform") or []):
            extra = set((G.get(nm) or {}).get("personalities") or []) - text_scale
            if extra:
                fails.append(f"`{nm}` transforms text (choreograph.TEXT_TRANSFORM_GESTURES) yet lists {sorted(extra)}, where text may only translate and fade")
        always = {n for n, t in T.items() if isinstance(t, dict) and t.get("scalesStage") == "always"}
        if always != (tables.get("stage_scale") or set()):
            fails.append(f"transitions with scalesStage \"always\" {sorted(always)} ≠ choreograph.STAGE_SCALE_TRANSITIONS {sorted(tables.get('stage_scale') or [])}")
    T = {k: v for k, v in T.items() if not k.startswith("$")}
    # 3b' · directional cuts: the cuts that take a direction are the planner's (choreograph.DIRECTED_CUTS)
    if "directed" in tables:
        have_d = {n for n, t in T.items() if isinstance(t, dict) and t.get("directions")}
        if have_d != tables["directed"]["cuts"]:
            fails.append(f"transitions with directions {sorted(have_d)} ≠ choreograph.DIRECTED_CUTS {sorted(tables['directed']['cuts'])}")
        for n in sorted(have_d):
            if sorted(T[n]["directions"]) != sorted(tables["directed"]["dirs"]):
                fails.append(f"transition `{n}`: directions {T[n]['directions']} ≠ choreograph.CUT_DIRS {tables['directed']['dirs']}")
    # 3c · presenter steps: the limits an agent reads are the limits the planner enforces
    if "steps" in tables:
        have_s = {k: v for k, v in (cat.get("steps") or {}).items() if not k.startswith("$")}
        if have_s != tables["steps"]:
            fails.append(f"catalogue steps {have_s} ≠ choreograph's step limits {tables['steps']}")
    # 3d · one axis per slide: how each gesture travels is the planner's table, and the streak limit is the planner's
    if "travel" in tables:
        for nm, g in sorted(G.items()):
            if g.get("travels") != tables["travel"].get(nm):
                fails.append(f"`{nm}`: travels {json.dumps(g.get('travels'))} ≠ choreograph.TRAVEL {json.dumps(tables['travel'].get(nm))}")
        for nm in sorted(set(tables["travel"]) - set(G)):
            fails.append(f"choreograph.TRAVEL names `{nm}` — the catalogue has no such gesture")
        have_a = {k: v for k, v in (cat.get("axis") or {}).items() if not k.startswith("$")}
        if have_a != tables["axis"]:
            fails.append(f"catalogue axis {have_a} ≠ choreograph's {tables['axis']} (AXIS_STREAK)")
    # 3e · the carry cut: one element per cut, planned from a marked pair only — never a Link, never a scheme, never a scaled stage
    if "carry" in tables:
        have_c = {k: v for k, v in (cat.get("carry") or {}).items() if not k.startswith("$")}
        if have_c.get("perCut") != tables["carry"]["perCut"]:
            fails.append(f"catalogue carry.perCut {have_c.get('perCut')} ≠ choreograph.CARRY_MAX {tables['carry']['perCut']}")
        tc = T.get("carry")
        if isinstance(tc, dict) and (tc.get("planned") != "pair" or tc.get("link") is not None or tc.get("scalesStage") != "never"):
            fails.append("catalogue transition `carry` must be planned per pair (\"planned\": \"pair\"), answer to no Link and never scale the stage")
        if "carry" in (tables["links"] | tables["schemes"]):
            fails.append("choreograph names `carry` as a Link or a direction scheme — it is planned from data-carry marks only")
    for nm, g in sorted(G.items()):
        allow = set(g.get("personalities") or [])
        if allow - set(P):
            fails.append(f"`{nm}`: unknown personalities {sorted(allow - set(P))}")
        if nm not in beats:
            continue
        d = derive(nm, beats[nm], helpers)
        if d["noopWithoutTextScale"] and allow - text_scale:
            fails.append(f"`{nm}`: the runtime makes it a no-op unless the personality scales text, yet it lists {sorted(allow - text_scale)}")
        if d["onlyFor"] and allow != {d["onlyFor"]}:
            fails.append(f"`{nm}`: the runtime plays it only for `{d['onlyFor']}`, the catalogue allows {sorted(allow)}")
        roles = set(g.get("roles") or [])
        if d["ungatedScale"] and not roles <= SHAPE_ROLES and allow - text_scale and not g.get("exception"):
            fails.append(f"`{nm}`: transform-scales without the textScale gate on text roles and lists {sorted(allow - text_scale)} — "
                         f"needs an `exception` saying why")
        if d["heroScale"] and g.get("scalesText") != "heroScale":
            fails.append(f"`{nm}`: the runtime scales it from heroScale — `scalesText` must say \"heroScale\"")
        # 4 · what it paints, what it costs, what it reads
        if sorted(g.get("paints") or []) != d["paints"]:
            fails.append(f"`{nm}`: paints {sorted(g.get('paints') or [])} ≠ runtime {d['paints']}")
        if g.get("cost") != cost_of(g.get("paints") or []):
            fails.append(f"`{nm}`: cost `{g.get('cost')}` does not follow from its paints (→ `{cost_of(g.get('paints') or [])}`)")
        if g.get("travels") in ("dir", "up|down", "left|right") and not d["readsDir"]:
            fails.append(f"`{nm}`: travels {json.dumps(g.get('travels'))} — yet the runtime case never reads the beat's direction (along(beat, …), travel(…), beat.dir)")
        if g.get("blurPx") != d["blurPx"]:
            fails.append(f"`{nm}`: blurPx {g.get('blurPx')} ≠ runtime {d['blurPx']}")
        declared = set((g.get("params") or {}).keys()) - COMMON
        if set(d["params"]) - declared:
            fails.append(f"`{nm}`: reads beat.{', beat.'.join(sorted(set(d['params']) - declared))} — not in its params")
        if declared - set(d["params"]):
            fails.append(f"`{nm}`: declares params {sorted(declared - set(d['params']))} the runtime never reads")
        if not g.get("endState"):
            fails.append(f"`{nm}`: no endState guarantee written")
        if unknown := (roles - tables["roles"]):
            fails.append(f"`{nm}`: unknown roles {sorted(unknown)}")
        for other in g.get("notWith") or []:
            if other not in G and other not in I:
                fails.append(f"`{nm}`: notWith names unknown `{other}`")
            elif nm not in ((G.get(other) or I.get(other) or {}).get("notWith") or []):
                fails.append(f"`{nm}` excludes `{other}` but `{other}` does not exclude `{nm}` (exclusions are symmetric)")
    for nm, g in I.items():
        for other in g.get("notWith") or []:
            if nm not in ((G.get(other) or I.get(other) or {}).get("notWith") or []):
                fails.append(f"idle `{nm}` excludes `{other}` but not the other way round")
    fails += depth_lint(I, idle or {}, helpers or {}, tables)
    fails += ambient_lint(I, idle or {}, helpers or {}, tables)
    want = {n: g["blurPx"] for n, g in G.items() if g.get("blurPx")}
    if radius != want:
        fails.append(f"check_motion.py cost radius table {radius} ≠ catalogue blurPx {want}")
    return fails


def pack_notes(cat, ds):
    """(fails, notes) for the active pack's motion block."""
    m = ds.motion() if hasattr(ds, "motion") else {}
    if not m:
        return [], []
    G = cat.get("gestures") or {}
    fails, notes = [], []
    used = set(m.get("allowedEffects") or [])
    for role, v in (m.get("roleEffects") or {}).items():
        if role.startswith("$"):
            continue
        used |= set(v if isinstance(v, list) else [v])
    for nm in sorted(used - set(G)):
        fails.append(f"pack {ds.name}: motion names `{nm}` — no such gesture in the catalogue (nothing would play it)")
    ann = (cat.get("annotation") or {})
    if m.get("annotation") is not None and m.get("annotation") not in (ann.get("packValues") or []):
        fails.append(f"pack {ds.name}: motion.annotation {m.get('annotation')!r} — {' | '.join(ann.get('packValues') or [])} (a drawn mark is a pack's opt-in)")
    pers = str(m.get("personality") or "corporate")
    for role, v in sorted((m.get("roleEffects") or {}).items()):
        if role.startswith("$"):
            continue
        for nm in (v if isinstance(v, list) else [v]):
            g = G.get(nm) or {}
            if g and pers not in (g.get("personalities") or []):
                notes.append(f"pack {ds.name} ({pers}): roleEffects.{role} lists `{nm}`, which {pers} does not play — "
                             f"{g.get('fallback') or 'choreograph rewrites it'}")
    return fails, notes


def deck_usage(cat, deck):
    """Per-deck counts against budgetPerDeck, and same-slide exclusions."""
    path = os.path.join(deck, "motion", "motion.json")
    man = json.load(open(path, encoding="utf-8"))
    G = cat.get("gestures") or {}
    counts, rows = {}, []
    for s in man.get("slides") or []:
        fx = [b.get("effect") for b in s.get("beats") or []]
        for e in set(fx):
            counts.setdefault(e, []).append(s["file"])
        for e in set(fx):
            clash = sorted(set(fx) & set((G.get(e) or {}).get("notWith") or []))
            if clash and e < clash[0]:
                rows.append(f"{s['file']}: `{e}` with {', '.join('`' + c + '`' for c in clash)} on one slide (notWith)")
    for e, files in sorted(counts.items()):
        b = (G.get(e) or {}).get("budgetPerDeck")
        if b is not None and len(files) > b:
            rows.append(f"`{e}` on {len(files)} slides (budget {b} per deck): {', '.join(files)}")
    # the deck's hero budget (all hero gestures together, never on adjacent slides) and the
    # no-text-transform rule: the same findings check_motion.py raises per slide
    import choreograph
    for f, why in sorted(choreograph.hero_findings(man).items()):
        rows.append(f"{f}: {why}")
    # a marked chart arrives frame first, then its marks, then the annotation
    for s in man.get("slides") or []:
        rows += [f"{s['file']}: {why}" for why in choreograph.chart_findings(s)]
    # one axis per slide, and no more than AXIS_STREAK slides in a row travelling the same way
    for f, why in sorted(choreograph.axis_findings(man).items()):
        rows.append(f"{f}: {why}")
    ax = choreograph.axis_stats(man, judged=True)     # a directed slide counts with its auto-planned beats
    print("axis: " + " · ".join(f"{k} ×{v}" for k, v in sorted(ax["counts"].items(), key=lambda kv: -kv[1]))
          + f" · longest run on one axis and direction {ax['longest']} (limit {choreograph.AXIS_STREAK})")
    # presenter steps: each stepped slide's shape, and the deck's budget
    for f, why in sorted(choreograph.step_findings(man).items()):
        rows.append(f"{f}: {why}")
    # an element carried across the cut: the plan's own rules; every refused pair is named (a report, not a failure)
    for s in man.get("slides") or []:
        rows += [f"{s['file']}: {why}" for why in choreograph.carry_findings(s)]
    carried, refused = man.get("carried") or [], man.get("carry_refused") or []
    if carried or refused:
        print(f"carried across a cut: {len(carried)} element(s)" + (" — " + ", ".join(f"`{c['id']}` {c['from']} → {c['to']}" for c in carried) if carried else "")
              + (f"; {len(refused)} marked pair(s) refused: " + ", ".join(f"`{r['id']}` on {r['to']} ({r['reason']})" for r in refused) if refused else ""))
    st = choreograph.step_stats(man)
    print(f"steps: {st['slides']} of {st['of']} slides stepped, {st['presses']} key presses with stepping on "
          f"({st['per_slide']:.2f} per slide; budget {choreograph.PRESS_BUDGET}, about {int(choreograph.STEP_SHARE * 100)} % of the slides)")
    print(f"gestures in use: " + ", ".join(f"{e}×{len(f)}" for e, f in sorted(counts.items(), key=lambda kv: -len(kv[1]))))
    print(f"distinct gestures: {len(counts)}")
    for r in rows:
        print("OVER  " + r)
    print(f"{len(rows)} budget / exclusion finding(s)")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--derive", action="store_true")
    ap.add_argument("--deck", default=None)
    ap.add_argument("--catalogue", default=CATALOGUE)
    args = ap.parse_args()
    cat = json.load(open(args.catalogue, encoding="utf-8"))
    if args.derive:
        beats, idle, helpers = runtime_gestures()
        for nm, body in sorted(beats.items()):
            print(nm, json.dumps(derive(nm, body, helpers)))
        print("idle:", sorted(idle))
        print("choreograph:", sorted(choreograph_effects()))
        print("viewer:", sorted(viewer_transitions()))
        return 0
    if args.deck:
        return 1 if deck_usage(cat, args.deck) else 0
    fails = lint(cat)
    try:
        from ds_config import load
        ds = load()
        pf, notes = pack_notes(cat, ds)
    except Exception as e:  # no pack resolvable: the engine half still gates
        ds, pf, notes = None, [], [f"(no pack resolved: {e})"]
    fails += pf
    for n in notes:
        print("note  " + n)
    for f in fails:
        print("FAIL  " + f)
    G = cat.get("gestures") or {}
    print(f"{len(G)} gestures, {len(cat.get('idle') or {})} idle, {len([k for k in (cat.get('transitions') or {}) if not k.startswith('$')])} cuts — "
          f"{len(fails)} drift finding(s)" + (f" [{ds.name}]" if ds else ""))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
