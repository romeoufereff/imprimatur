#!/usr/bin/env python3
"""
Motion from the designer's labels: a scene for every labelled slide, made by a rule, in no time.

A designer marks each part of the drawing that arrives on its own:

    data-part="<meaning>"   what it is; rows of like parts are lane-1, lane-2 …; the title tier is
                            eyebrow | title | subtitle and needs no beat
    data-beat="<k>"         its place in the story, from 1; parts that arrive together share k
    data-fx="<effect>"      only where the shape does not say how it arrives (FX below)

choreograph.py calls compile_page() on every labelled slide that no agent has handed a scene in for,
and plays the result like any director scene (same QA, same timing rules); it is written to
motion/labels.json, the start for an agent whose slide needs more (scene_files.py --show).

    the title tier    stays as the automatic plan has it
    a beat            its marks set off first, its words 0.15 s after; the next beat follows the marks
    ground first      a mark or a word that stands on a bar of the same beat waits until the bar is under it
    a line's end      in one beat, a mark a line runs into, or passes, waits for the pen; so does a line
                      that sets off from it, and the caption of that mark; an area follows its trace
    a row             lane-1 … lane-9 of one beat arrive one after another, in at most ROW_S
    the last beat     waits until everything has landed, then the personality's hold; its telling
                      mark (a line drawn, a bar grown, a number counted) is the scene's `point`
    the whole         inside SCENE_S: a longer story is played faster, never cut
    a carried part    is there when the slide opens (it travelled in with the cut)
    no label          a part of the slide nobody labelled arrives with beat 1, and the run says so

What a rule cannot tell from a shape, it does not guess: an object that moves to its place, a line
that breaks away from another, a thing that turns. Those are an agent's scene. An object that comes in
from the left to where it stands is `data-fx="slide-right"`: from off the canvas when nothing stands in its
way, else a short slide that stops short of what does.
"""
import math
import re

MARK_RE = re.compile(r"""\bdata-part\s*=\s*["'][^"']+["']""")
TIER = ("eyebrow", "title", "subtitle")
FX = ("grow-x", "grow-y", "draw", "trace", "spring", "rise", "wipe-right", "slide-right", "fade", "fade-up", "count-up")
TELLING = ("count-up", "trace", "draw", "grow-x", "grow-y")          # says something about the data; story_score.py MEANING
SECOND = {"spring": "fade-up", "rise": "fade-up", "fade-up": "fade", "grow-x": "wipe-right", "grow-y": "wipe-right",
          "wipe-right": "fade", "draw": "wipe-right", "count-up": "fade", "fade-left": "fade"}      # what a pack that does not allow an effect gets instead
SCENE_S = 4.5            # the longest a build runs by itself (motion.md § Story recipes)
ROW_S = 1.2              # the longest a row takes from its first member to its last
WORDS_S = 0.15           # words follow their mark
NEXT_S = 0.05            # the next beat follows the marks of the one before
MIN_DUR = 0.2
MANY_SHAPES = 4          # a group of this many shapes is wiped, not faded whole (motion_parts.py GROUP FADE)
TOUCH = 14               # px: a line and a mark this close meet
CAPTION = 200            # px: the nearest mark this close is the one words name
ARRIVED = 0.985          # the share of its way at which a pen is seen to be there (an out-ease creeps over the rest)
SLIDE_PX = 160           # a slide that cannot start off the canvas: at most this far
DASHES = 400             # a finer dash than this is a texture: wiped, not drawn

LABELS_JS = r"""
() => {
  const root = document.getElementById('slide'); if (!root) return [];
  const SH = 'path,line,polyline,polygon,rect,circle,ellipse';
  const path = el => { const p = []; let n = el; while (n && n !== root) { if (!n.parentElement) return null; p.unshift([].indexOf.call(n.parentElement.children, n) + 1); n = n.parentElement; }
    return n ? '#slide' + p.map(i => ' > :nth-child(' + i + ')').join('') : null; };
  const box = el => { const r = el.getBoundingClientRect(), o = root.getBoundingClientRect(); return {x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height}; };
  const inDefs = el => !!el.closest('defs,marker,clipPath,mask,pattern,symbol');
  const seen = el => { const c = getComputedStyle(el); return c.display !== 'none' && c.visibility !== 'hidden' && parseFloat(c.opacity) > 0.01; };
  const painted = c => !!c && c !== 'none' && c !== 'transparent' && !/rgba\([^)]*,\s*0\)$/.test(c);
  const leaf = el => { const c = getComputedStyle(el), t = el.tagName.toLowerCase(); let len = 0, ends = null, pts = null;
    try { len = el.getTotalLength ? el.getTotalLength() : 0; if (len) { const M = el.getScreenCTM(), a = el.getPointAtLength(0).matrixTransform(M), b = el.getPointAtLength(len).matrixTransform(M); ends = [a.x, a.y, b.x, b.y];
      if (/^(path|line|polyline)$/.test(t)) { const o = root.getBoundingClientRect(); pts = Array.from({length: 33}, (_, k) => { const q = el.getPointAtLength(len * k / 32).matrixTransform(M); return [q.x - o.left, q.y - o.top]; }); } } } catch (e) {}
    const dash = (c.strokeDasharray || 'none') === 'none' ? [] : c.strokeDasharray.split(/[ ,]+/).map(parseFloat).filter(x => x >= 0);
    const period = dash.reduce((s, x) => s + x, 0);
    return {tag: t, stroke: painted(c.stroke) && parseFloat(c.strokeWidth) > 0, fill: t !== 'line' && painted(c.fill) && parseFloat(c.fillOpacity) > 0, len, ends, pts, dashes: period > 0 ? len / period : 0,
            marker: !!(c.markerEnd && c.markerEnd !== 'none') || !!(c.markerStart && c.markerStart !== 'none'), box: box(el), path: path(el)}; };
  const all = Array.from(root.querySelectorAll('[data-part]')).filter(el => !inDefs(el));
  return all.map((el, i) => {
    const svg = !!el.ownerSVGElement, c = getComputedStyle(el), t = el.tagName.toLowerCase();
    const shapes = (el.matches(SH) ? [el] : Array.from(el.querySelectorAll(SH))).filter(x => !inDefs(x) && seen(x) && (() => { const b = x.getBoundingClientRect(); return b.width + b.height > 0; })());
    const text = (el.textContent || '').replace(/\s+/g, ' ').trim(), b = box(el);
    const outer = el.parentElement && el.parentElement.closest('[data-part]');
    return {part: el.getAttribute('data-part').trim(), beat: el.getAttribute('data-beat'), fx: (el.getAttribute('data-fx') || '').trim(), tag: t, svg, text: text.slice(0, 80), box: b,
            path: path(el), carry: el.getAttribute('data-carry') || null, join: el.getAttribute('data-join') || null, seen: seen(el) && b.w + b.h > 0,
            image: /^(img|image|picture|canvas|video)$/.test(t) || (!text && !shapes.length && !!el.querySelector('img,image,canvas')),
            paint: !svg && (painted(c.backgroundColor) || c.backgroundImage !== 'none' || ['Top', 'Right', 'Bottom', 'Left'].some(s => parseFloat(c['border' + s + 'Width']) > 0 && painted(c['border' + s + 'Color']))),
            kids: el.children.length, shapes: shapes.length > 60 ? shapes.slice(0, 60).map(leaf) : shapes.map(leaf), nShapes: shapes.length,
            own: svg && shapes.length === 1 && shapes[0] === el, inside: outer ? outer.getAttribute('data-part') : null};
  });
}
"""


# of these selectors, the SVG shapes that paint nothing: a route a scene's token rides is no part of the picture
BLANK_JS = r"""
sels => { const none = c => !c || c === 'none' || c === 'transparent' || /rgba\([^)]*,\s*0\)$/.test(c);
  return sels.filter(s => { const el = document.querySelector(s); if (!el || !el.ownerSVGElement || !el.matches('path,line,polyline,polygon,rect,circle,ellipse')) return false;
    const c = getComputedStyle(el); return none(c.stroke) && none(c.fill); }); }
"""


def _wide(b, k=1.5):
    return b["w"] >= k * b["h"]


def _tall(b, k=1.5):
    return b["h"] >= k * b["w"]


def _outline(s):
    return s["stroke"] and not s["fill"]


def _pen(s):
    """How a stroke arrives: drawn from its own start, unless the pen would run against the reading
    direction (motion_parts.py AGAINST READING) or its dash is too fine to follow."""
    if s["dashes"] > DASHES:
        return "wipe-right"
    e = s.get("ends")
    if e and not s["marker"] and _wide(s["box"]) and e[2] < e[0] - 0.5 * s["box"]["w"]:
        return "wipe-right"
    return "draw"


def effect_of(p):
    """(effect, the selectors it is aimed at or None for the part itself) for one part, from its shape."""
    b, shapes = p["box"], p["shapes"]
    if p["text"]:                                   # words never scale and are never drawn
        return ("fade-up" if p["paint"] and not p["svg"] and p["kids"] else "fade"), None
    if p["image"]:
        return "fade", None
    if p["own"]:
        s = shapes[0]
        if _outline(s):
            return _pen(s), None
        if s["tag"] == "rect":
            return ("grow-x" if _wide(b) else "grow-y" if _tall(b) else "spring"), None
        return ("wipe-right" if b["w"] >= 300 and _wide(b) else "spring"), None
    if not shapes:                                  # an HTML box
        if p["paint"] and not p["kids"]:
            return ("grow-x" if _wide(b) else "grow-y" if _tall(b, 1.2) else "spring"), None
        return "wipe-right", None
    if p["nShapes"] == len(shapes) and all(_outline(s) for s in shapes) and all(_pen(s) == "draw" for s in shapes):
        return "draw", [s["path"] for s in shapes]          # (a <g> has no length of its own: the pen follows its lines)
    if len(shapes) >= 2 and p["nShapes"] == len(shapes) and all(s["tag"] == "rect" and s["fill"] for s in shapes):
        bs = [s["box"] for s in shapes]
        if all(_tall(x, 1.2) for x in bs) and max(x["y"] + x["h"] for x in bs) - min(x["y"] + x["h"] for x in bs) <= 2:
            return "grow-y", [s["path"] for s in shapes]
        if all(_wide(x) for x in bs) and max(x["x"] for x in bs) - min(x["x"] for x in bs) <= 2:
            return "grow-x", [s["path"] for s in shapes]
    return ("wipe-right" if p["nShapes"] >= MANY_SHAPES else "spring"), None


def allowed_effect(e, allowed):
    """The effect a pack plays for this one: itself, or the nearest it allows. `trace` is a drawing's own (no pack lists it)."""
    while allowed and e not in allowed and e != "trace" and e in SECOND:
        e = SECOND[e]
    return e


def duration(e, p, base):
    """Seconds, on the personality's base."""
    if e in ("draw", "trace"):
        n = max([s["len"] for s in p["shapes"]] or [0])
        if e == "trace":
            return min(2.6, max(2.0, 1.4 + n / 2000)) * base
        return min(1.7, max(0.9, 0.8 + n / 2200)) * base
    if e == "count-up":
        return 0.7
    return {"fade": 0.75, "spring": 0.9, "fade-up": 0.9, "rise": 1.0, "wipe-right": 1.1, "grow-x": 1.3, "grow-y": 1.3}.get(e, 1.0) * base


def _related(a, b):
    return a == b or a.startswith(b + " >") or b.startswith(a + " >")


def _sels(b):
    s = b.get("sel")
    return s if isinstance(s, list) else [s] if s else []


def _on(a, b):
    """a stands on b: inside its box, and b is the larger by far."""
    return (a["x"] >= b["x"] - 2 and a["y"] >= b["y"] - 2 and a["x"] + a["w"] <= b["x"] + b["w"] + 2 and a["y"] + a["h"] <= b["y"] + b["h"] + 2
            and b["w"] * b["h"] >= 2 * a["w"] * a["h"])


def _sel(name):
    return "[data-part='" + name.replace("\\", "\\\\").replace("'", "\\'") + "']"


def _near(p, others):
    """The beat of the closest part: a label somebody forgot to number arrives with what it stands by."""
    def gap(a, b):
        dx = max(0, a["x"] - b["x"] - b["w"], b["x"] - a["x"] - a["w"])
        dy = max(0, a["y"] - b["y"] - b["h"], b["y"] - a["y"] - a["h"])
        return dx * dx + dy * dy
    return min(others, key=lambda q: gap(p["box"], q["box"]))["k"]


def _pen_at(ease, y):
    """The share of a beat's time at which its ease has covered share y of the way."""
    m = re.match(r"(power(\d)|sine|expo|circ)\.(out|inOut|in)$", str(ease or ""))
    if not m:
        return y
    kind, how = m.group(1), m.group(3)
    into = {"sine": lambda x: 1 - math.cos(x * math.pi / 2), "expo": lambda x: 2 ** (10 * (x - 1)) if x > 0 else 0.0,
            "circ": lambda x: 1 - math.sqrt(max(0.0, 1 - x * x))}.get(kind) or (lambda x: x ** (int(m.group(2)) + 1))
    f = {"in": into, "out": lambda x: 1 - into(1 - x), "inOut": lambda x: into(2 * x) / 2 if x < 0.5 else 1 - into(2 - 2 * x) / 2}[how]
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < y else (lo, mid)
    return hi


def _gap(a, b):
    """px between two boxes (0: they touch)."""
    return math.hypot(max(0, a["x"] - b["x"] - b["w"], b["x"] - a["x"] - a["w"]), max(0, a["y"] - b["y"] - b["h"], b["y"] - a["y"] - a["h"]))


def _line(p):
    """The points of a part that is one open line, in the order it is drawn, every 8 px or closer; else None."""
    if len(p["shapes"]) != 1 or p["nShapes"] != 1 or p["text"] or p["e"] not in ("draw", "trace", "wipe-right"):
        return None
    s = p["shapes"][0]
    if not _outline(s) or s["tag"] not in ("path", "line", "polyline"):
        return None
    e = s.get("ends")
    pts = s.get("pts") or ([[e[0], e[1]], [e[2], e[3]]] if e else None)
    if not pts or math.dist(pts[0], pts[-1]) < 24:                 # closed, or a tick
        return None
    if p["e"] == "wipe-right" and pts[0][0] > pts[-1][0]:           # (revealed from its left end, whichever way it is written)
        pts = pts[::-1]
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        n = max(1, math.ceil(math.dist(a, b) / 8))
        out += [[a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n] for j in range(1, n + 1)]
    return out


def _share(p, i):
    """How much of its way the pen of line p has done at point i: by length, or by x where the line is revealed by x."""
    pts = p["line"]
    if p["e"] == "draw":
        return i / (len(pts) - 1)
    x0, w = p["box"]["x"], max(1.0, p["box"]["w"])
    return min(1.0, max(0.0, (pts[i][0] - x0) / w))


def _meets(p, b, near=TOUCH):
    """Where line p first comes within `near` px of box b: the index of the point, or None."""
    return next((i for i, (x, y) in enumerate(p["line"]) if b["x"] - near <= x <= b["x"] + b["w"] + near and b["y"] - near <= y <= b["y"] + b["h"] + near), None)


def _inside(p, b):
    return sum(b["x"] - 2 <= x <= b["x"] + b["w"] + 2 and b["y"] - 2 <= y <= b["y"] + b["h"] + 2 for x, y in p["line"]) / len(p["line"])


def _area_of(q, p):
    """q is the area under (or over) the line p: a filled shape of the line's own width that holds the line."""
    return (q["own"] and q["shapes"][0]["fill"] and q["shapes"][0]["tag"] in ("path", "polygon") and abs(q["box"]["x"] - p["box"]["x"]) <= 6
            and abs(q["box"]["x"] + q["box"]["w"] - p["box"]["x"] - p["box"]["w"]) <= 6 and _inside(p, q["box"]) > 0.9)


def waits(xs):
    """Which part of one beat waits for which: [(part, the part it waits for, seconds after that one starts)]
    of parts that know their effect, length and ease. A line waits for the mark it sets off from only when
    that mark waits itself (kind "from"), words for the mark they name likewise."""
    lines = [p for p in xs if p.get("line")]
    out = []
    for q in xs:
        if q["e"] == "chart":
            continue
        for p in lines:
            if p is q:
                continue
            if _area_of(q, p):
                out.append((q, p, "line", p["d"] * _pen_at(p["ease"], ARRIVED)))
                continue
            if q.get("line"):
                x, y = q["line"][0]
                i = _meets(p, {"x": x, "y": y, "w": 0, "h": 0})
            else:
                i = None if _inside(p, q["box"]) > 0.6 else _meets(p, q["box"], 45 if q["words"] else TOUCH)       # (a line that runs on it: its ground)
                tail, tip = (_gap(q["box"], dict(zip("xywh", list(p["line"][n]) + [0, 0]))) for n in (0, -1))
                if i is None and q["words"] and tip <= 90 and tip < tail:
                    i = len(p["line"]) - 1                                             # (the line points at the words)
            if i is not None and _share(p, i) > 0.04:
                out.append((q, p, "line", p["d"] * _pen_at(p["ease"], min(ARRIVED, _share(p, i)))))
        marks = [m for m in xs if m is not q and not m["words"] and m["e"] != "chart" and not m.get("line") and min(m["box"]["w"], m["box"]["h"]) > 6]     # (a thin one is a rule)
        if q.get("line"):
            x, y = q["line"][0]
            out += [(q, m, "from", 0.3 * m["d"]) for m in marks if _gap({"x": x, "y": y, "w": 0, "h": 0}, m["box"]) <= TOUCH and _inside(q, m["box"]) <= 0.6]
        elif q["words"] and marks:
            near = min(marks, key=lambda m: (_gap(q["box"], m["box"]), m["box"]["w"] * m["box"]["h"]))
            if _gap(q["box"], near["box"]) <= CAPTION:
                out.append((q, near, "from", WORDS_S))
    # nobody waits for a part that waits for them: of a ring of lines, the first in the file starts
    kept = []

    def reaches(a, b, seen):
        return a is b or any(reaches(w, b, seen | {id(a)}) for q, w, _, _ in kept if q is a and id(w) not in seen)
    for w in sorted(out, key=lambda w: (w[0]["i"], w[1]["i"])):
        kept.append(w)
    for w in list(kept):
        if w[0]["i"] < w[1]["i"] and reaches(w[1], w[0], frozenset()):
            kept.remove(w)
    for w in list(kept):
        if reaches(w[1], w[0], frozenset()):
            kept.remove(w)
    return kept


def slide_in(xs, others):
    """How a row that comes in from the left goes: ("enter-from", px) when every one of them has a clear way from
    the edge of the canvas, else ("fade-left", px): a short slide, stopping short of what stands there."""
    clear, room, far = True, SLIDE_PX, 0
    for x in xs:
        b = x["box"]
        far = max(far, b["x"] + b["w"])
        for o in others:
            c = o["box"]
            if any(o is y for y in xs) and c["x"] >= b["x"]:
                continue
            if c["y"] >= b["y"] + b["h"] or c["y"] + c["h"] <= b["y"] or c["x"] >= b["x"] or _related(o["path"], x["path"]):
                continue
            if o["own"] and _outline(o["shapes"][0]) and _wide(c, 8):
                continue                                # a line it runs along
            if _on(b, c):                               # its ground: it does not leave it
                if c["x"] > 4:
                    clear, room = False, min(room, b["x"] - c["x"] - 4)
                continue
            clear, room = False, min(room, b["x"] - c["x"] - c["w"] - 8)
        if x["text"]:
            clear = False                               # words do not cross the canvas
    return ("enter-from", far) if clear else ("fade-left", int(max(16, room)))


def compile_labels(parts, spec, lang, allowed=(), arriving=(), join=(), carried=(), blank=()):
    """→ (scene or None, [note]). Pure. `parts`: LABELS_JS. `spec`: the slide's automatic plan (its title
    tier and its direction are kept). `arriving`: the data-carry ids that travel in with the cut.
    `join`: the paths of the marks shared with the slide before (they open the body).
    `carried`: the paths of every data-carry element (apply_scene keeps their beats itself).
    `blank`: the paths of the shapes that paint nothing (BLANK_JS)."""
    notes, body, tier = [], [], []
    for p in parts:
        if not p["seen"]:
            notes.append(f"`{p['part']}` is not visible at rest: left out")
        elif p["inside"]:
            notes.append(f"`{p['part']}` lies inside `{p['inside']}` and arrives with it (parts do not nest)")
        else:
            (tier if p["part"] in TIER else body).append(dict(p))
    for p in body:
        try:
            p["k"] = float(p["beat"])
        except (TypeError, ValueError):
            p["k"] = None
    numbered = [p for p in body if p["k"] is not None]
    if not numbered:
        if body:
            notes.append("no part has a data-beat: the automatic plan stands")
        return None, notes
    lost = [p for p in body if p["k"] is None]
    for p in lost:
        p["k"] = _near(p, numbered)
    if lost:
        notes.append("no data-beat on " + ", ".join(f"`{p['part']}`" for p in lost[:6]) + ": each arrives with the part it stands next to")

    used = set()
    base = lang["baseMs"] / 1000.0
    auto = [b for b in spec.get("beats") or [] if b.get("role") != "emphasis"]
    first_k = min(p["k"] for p in numbered)
    axis = (spec.get("axis") or {}).get("dir")

    # ── the title tier: the automatic plan's own, unless it took a labelled part of the drawing for it ──
    keep = [r for r in TIER if not any(_related(s, p["path"]) for b in auto if b.get("role") == r for s in _sels(b) for p in body)]
    kept = [b for b in auto if b.get("role") in keep]
    beats = []

    def add(b):
        n, k = b["id"], 2
        while b["id"] in used:
            b["id"] = f"{n}-{k}"
            k += 1
        used.add(b["id"])
        beats.append(b)
        return b["id"]
    for p in tier:
        if not any(_related(s, p["path"]) for b in kept for s in _sels(b)):
            add(dict({"id": p["part"], "role": p["part"], "effect": allowed_effect("fade-up" if p["part"] == "title" else "fade", allowed), "sel": _sel(p["part"]), "at": 0,
                      "dur": round(0.9 * base, 3)}, **({"dir": axis} if axis and p["part"] == "title" else {})))

    # ── what each part does ──
    here = []
    for i, p in enumerate(body):
        p["i"] = i
        if p["carry"] and p["carry"] in arriving:
            add({"id": p["part"], "effect": "fade", "sel": _sel(p["part"]), "at": 0, "dur": 0.3})
            continue
        if any(_related(p["path"], j) for j in join):
            p["k"], p["i"] = first_k, i - len(body)
        inner = [b for b in auto if str(b.get("role", "")).startswith("chart") and all(s == p["path"] or s.startswith(p["path"] + " >") for s in _sels(b))]
        if inner and not p["fx"]:
            p["inner"], p["e"], p["aim"] = sorted(inner, key=lambda b: b.get("at") or 0), "chart", None       # a chart builds by its own parts, as the automatic plan has it
        else:
            e, p["aim"] = effect_of(p)
            if p["fx"] and p["fx"] not in FX:
                notes.append(f"`{p['part']}`: data-fx=\"{p['fx']}\" is no effect a label can ask for ({' '.join(FX)}); it arrives by its shape")
            elif p["fx"]:
                if p["text"] and p["fx"] in ("grow-x", "grow-y", "draw", "trace"):
                    notes.append(f"`{p['part']}` holds words, and words are not drawn or stretched: `{p['fx']}` is a {e} here")
                else:
                    p["aim"] = p["aim"] if p["fx"] == e or (p["fx"] == "trace" and e == "draw") else None
                    e = p["fx"]
                    if e in ("draw", "trace") and not p["own"] and not p["aim"]:
                        p["aim"] = [s["path"] for s in p["shapes"] if s["len"]] or None
            p["e"] = e if e == "slide-right" else allowed_effect(e, allowed)
        p["words"] = bool(p["text"]) and p["e"] not in ("count-up", "chart")
        here.append(p)

    # ── the parts nobody labelled: with beat 1, so nothing stands there before its time ──
    loose = [(b, s) for b in auto if b.get("role") not in keep for s in _sels(b)
             if s not in blank and not any(_related(s, p["path"]) for p in body + tier) and not any(_related(s, c) for c in carried)]
    if loose:
        said = sorted({(b.get("text") or b.get("role") or "")[:40] for b, _ in loose})
        notes.append(f"{len(loose)} part(s) of the slide have no data-part and arrive with beat 1: {'; '.join(x for x in said if x)[:160]}")
    if not here and not loose:
        return ({"name": "labels", "keep": keep, "beats": beats} if beats else None), notes

    # ── the beats ──
    ks = sorted({p["k"] for p in here}) or [first_k]
    end = {}           # beat id → when it has landed, on the scene's clock
    hold = min(0.5, max(0.3, lang["holdMs"] / 1000.0 + 0.05))
    point = prev = None
    for k in ks:
        rows = {}
        for p in sorted((p for p in here if p["k"] == k), key=lambda p: p["i"]):
            rows.setdefault((re.sub(r"\d+", "#", p["part"]) if re.search(r"\d", p["part"]) else p["part"], p["e"], len(p["aim"] or [1])), []).append(p)
        groups = []
        for xs in rows.values():
            xs = sorted(xs, key=lambda p: ([int(n) for n in re.findall(r"\d+", p["part"])], p["i"]))
            groups.append(xs)
        # marks before words, and what a mark stands on before the mark
        depth = lambda xs: sum(all(any(_on(x["box"], y["box"]) for y in ys) for x in xs) for ys in groups if ys is not xs and not ys[0]["words"])
        groups = sorted(groups, key=lambda xs: (xs[0]["words"], min(x["i"] for x in xs) if xs[0]["i"] < 0 else 0, depth(xs), min(x["i"] for x in xs)))
        last = k == ks[-1] and len(ks) > 1
        start, marks = 0.0, []
        if prev:
            anchor = max(end, key=end.get) if last else prev
            start = end[anchor] + (hold if last else NEXT_S)

        # when each row would set off by itself, in seconds after the beat begins
        grounds, plan, row_step = [], [], {}       # grounds: (the parts of a row that grows or is wiped in, its offset, its length)
        for xs in groups:
            p, e = xs[0], xs[0]["e"]
            g = {"xs": xs, "e": e, "id": re.sub(r"-?\d+$", "", p["part"]) or p["part"] if len(xs) > 1 else p["part"], "step": 0.0, "d": 0.0, "extra": {}}
            off = 0.0 if not plan else WORDS_S if p["words"] else min(WORDS_S, 0.08 * sum(1 for y in plan if not y["xs"][0]["words"]))
            under = [o + 0.5 * d_ for ys, o, d_ in grounds if all(any(_on(x["box"], y["box"]) for y in ys) for x in xs)]
            if under:
                off = max(off, max(under))
            g["off"] = off
            plan.append(g)
            if e == "chart":
                continue
            g["aim"] = [s for x in xs for s in (x["aim"] or [_sel(x["part"])])]
            g["d"] = round(max(MIN_DUR, max(duration(e, x, base) for x in xs)), 3)
            if len(g["aim"]) > 1:
                step = min(max(0.1, lang["staggerMs"] / 1000.0), ROW_S / (len(g["aim"]) - 1))
                step = row_step.setdefault(len(xs), step) if len(g["aim"]) == len(xs) else step      # (a row of words keeps step with its row of marks)
                g["step"] = round(max(0.02, step), 3)
            if e == "slide-right":
                e, px = slide_in(xs, [o for o in here if o["k"] <= k])
                if allowed and "fade-left" not in allowed:
                    e = "fade"
                g["e"], g["extra"] = e, {"enter-from": {"dir": "left"}, "fade-left": {"dir": "left", "dist": px}}.get(e, {})
                g["d"] = round(min(1.1, max(0.7, px / 1800.0)) if e == "enter-from" else (1.2 if e == "fade-left" else 0.75) * base, 3)
            elif e == "trace":
                g["extra"] = {"by": "x"}
            elif e in ("spring", "fade-up", "rise") and axis:
                g["extra"] = {"dir": axis}
            if e in ("grow-x", "grow-y", "wipe-right") and not p["text"]:
                if not any(q is not x and q["e"] in ("draw", "trace") and _line(q) and _area_of(x, dict(q, line=_line(q))) for x in xs for ys in groups for q in ys):
                    grounds.append((xs, off, g["d"]))

        # … and what has to wait for a pen
        flat = [x for g in plan if g["e"] != "chart" for x in g["xs"]]
        for g in plan:
            n = 0
            for x in g["xs"] if g["e"] != "chart" else ():
                x.update(d=g["d"], nat=round(g["off"] + n * g["step"], 3), ease=lang["move"] if g["e"] == "trace" else lang["ease"])
                x["line"] = _line(x)
                n += len(x["aim"] or [1])
        need_of, t0s = {}, {}
        for q, w, how, s in waits(flat):
            need_of.setdefault(id(q), []).append((w, how, s))

        def starts(x):
            if id(x) not in t0s:
                t0s[id(x)] = x["nat"]
                for w, how, s in need_of.get(id(x), ()):
                    ws = starts(w)
                    if how == "line" or ws > w["nat"] + 0.001:
                        t0s[id(x)] = max(t0s[id(x)], ws + s)
            return t0s[id(x)]
        rows = []
        for g in plan:
            late = [starts(x) - x["nat"] for x in g["xs"]] if g["e"] != "chart" else [0.0]
            if max(late) - min(late) <= 0.05 or len(late) > 12:            # the row as it was, or all of it later
                rows.append(dict(g, off=g["off"] + (max(late) if max(late) > 0.001 else 0.0)))
            else:                                                          # each when its own line gets there
                rows += [dict(g, xs=[x], id=x["part"], aim=x["aim"] or [_sel(x["part"])], off=starts(x), step=g["step"] if x["aim"] and len(x["aim"]) > 1 else 0.0) for x in g["xs"]]
        first = min(range(len(rows)), key=lambda i: (rows[i]["off"], i)) if rows else 0
        if rows and rows[0]["off"] > 0.001:                                # what the others wait for opens the beat
            rows.insert(0, rows.pop(first))
        zero = rows[0]["off"] if rows else 0.0
        lead = None
        for g in rows:
            p, name, off = g["xs"][0], g["id"], g["off"] - zero
            when = ({"at": 0} if not prev else {"after": anchor, "gap": round(hold if last else NEXT_S, 3)}) if lead is None else None
            if g["e"] == "chart":
                t0 = p["inner"][0].get("at") or 0
                head = None
                for j, b in enumerate(p["inner"]):
                    nb = {x: v for x, v in b.items() if x not in ("id", "at", "text", "n") and not str(x).startswith("_")}
                    o = off + (b.get("at") or 0) - t0
                    nb.update({"id": f"{name}-{j + 1}"}, **(when if when else {"with": lead or head, "offset": round(o, 3)}))
                    bid = add(nb)
                    n = len(_sels(b))
                    end[bid] = start + o + float(b.get("dur") or 0.4) + float(b.get("stagger") or 0) * max(0, n - 1)
                    head, when = head or bid, None
                    lead = lead or bid
                    marks.append(bid)
                continue
            aim = g["aim"]
            b = {"id": name, "effect": g["e"], "sel": aim[0] if len(aim) == 1 else aim, "dur": g["d"]}
            if len(aim) > 1:
                b["stagger"] = g["step"]
            b.update(g["extra"])
            b.update(when if when else {"with": lead, "offset": round(off, 3)})
            bid = add(b)
            end[bid] = start + off + g["d"] + b.get("stagger", 0) * (len(aim) - 1)
            lead = lead or bid
            if not p["words"]:
                marks.append(bid)
        if k == ks[0] and loose:
            sels = [s for _, s in loose]
            b = {"id": "unlabelled", "effect": "fade", "sel": sels[0] if len(sels) == 1 else sels, "dur": round(max(MIN_DUR, 0.75 * base), 3)}
            b.update({"with": lead, "offset": 0.0} if lead else {"at": 0})
            bid = add(b)
            end[bid] = start + b["dur"]
            lead = lead or bid
        mine = marks or [lead]
        prev = max(mine, key=lambda i: end[i])
        if k == ks[-1]:
            by = {b["id"]: b for b in beats}
            point = next((i for e in TELLING for i in mine if by[i]["effect"] == e), mine[0])
            if not marks and any(not p["words"] for p in here):
                notes.append(f"the last beat brings only words (`{lead}`): give the mark that proves them the same data-beat")

    # ── inside the time a build may take ──
    kept_end = max((b["at"] + b["dur"] + b.get("stagger", 0) * max(0, b.get("n", 1) - 1) for b in kept), default=0.0)
    room, need = SCENE_S - kept_end * 0.6, max(end.values(), default=0.0)
    still = hold if len(ks) > 1 else 0.0
    if need > room:
        f = (room - still) / max(0.01, need - still)
        for b in beats:
            for x in ("dur", "stagger", "gap", "offset"):
                if b.get(x) and not (x == "gap" and b[x] == round(hold, 3)):
                    b[x] = round(max(MIN_DUR if x == "dur" else 0.0, b[x] * f), 3)
        if f < 0.6:
            notes.append(f"{len(ks)} beats need {need:.1f} s and are played in {room:.1f} s: too fast to follow, join beats that make one step")
    return {"name": "labels", "keep": keep, "point": point, "beats": beats}, notes


def compile_page(page, spec, pack_motion, arriving=(), join=(), carried=()):
    """compile_labels() for the slide open in `page`."""
    from choreograph import language_of
    blank = page.evaluate(BLANK_JS, sorted({s for b in spec.get("beats") or [] for s in _sels(b) if isinstance(s, str)}))
    return compile_labels(page.evaluate(LABELS_JS), spec, language_of(pack_motion), allowed=set(pack_motion.get("allowedEffects") or []),
                          arriving=set(arriving), join=list(join or ()), carried=list(carried or ()), blank=set(blank))


if __name__ == "__main__":
    print(__doc__.strip())
