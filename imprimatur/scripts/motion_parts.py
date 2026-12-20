#!/usr/bin/env python3
"""
The parts of a drawing, frame by frame — four findings of motion_harness.py (2026-12-19).

From an owner's review of a deck that passed the harness, the story scorer and a motion critic, and
still drew seven comments, all motion: eleven engineer capsules arriving as one fade, 63 code
stripes as one fade, multi-part glyphs that "just appear", a slanted line drawn from its right end
down. What is painted is read from the DOM at every sample of the entrance, beside the frames:

  GROUP FADE        a beat target (an SVG, a group, a card that holds an SVG) with GROUP_MIN (4) or
                    more visible drawn SVG parts, GROUP_LIKE (3) of them alike and lined up in a
                    row or a column (stripes down a column, pills along a row, a dot grid), that
                    ALL arrive by opacity alone — no part is wiped or drawn on the way in — and all
                    first show and all land within GROUP_S (0.1 s) of each other: the drawing came
                    in as one piece. Judged on a directed slide (a director scene) or one whose
                    director recipe is diagram, process, table or comparison. Not judged: an object
                    icon of unlike parts (a vehicle's body, cab and wheels), a travel's token, an
                    `enter-from` (an object that drives in arrives whole on purpose).
  SERIES AT ONCE    SERIES_MIN (4) or more like siblings — one parent, the same tag and class, the
                    same height or the same width within SERIES_SIZE (25 %) of the median, lined up
                    in a row (top or centre line within 2 px) or a column (left edge or centre) —
                    brought in by opacity, that all reach rest within GROUP_S of each other: a row
                    or a column that should build in reading order. Parts under HAIRLINE_PX (4 px)
                    on their shorter side (rules, gridlines, ticks: a frame lands as one) and parts
                    a wipe or a draw brings in (its order is the wipe's) are not counted.
  AGAINST READING   an element being revealed — a stroke drawn by its dash, or a box opened by a
                    clip-path inset — whose painted part, while 15–85 % of it shows, lies to the
                    RIGHT of its unpainted part on a mostly horizontal (width ≥ height) or rising
                    mark (its left end lower than its right): it is drawn right to left. On a
                    single wordless mark READ_FLAT (1.5) times wider than tall or more, the painted
                    part above or below the unpainted one: a vertical wipe on a horizontal mark.
                    Not judged: words (a title's line mask), a stroke with a marker (an arrow flows
                    from its source to its target), a stroke that turns (length over chord above
                    1.1: an elbow, a U-turn lane follow their route), a closed outline drawn round, separate marks
                    in one path (`M … M …`), one leg of a route drawn leg after leg (it starts where
                    another drawn stroke ends: a loop's way back), an authored dashed stroke (its
                    dashes grow in place), a mark under READ_MIN_PX (60 px) on its longer side.
  PART GRAMMAR      (deck-wide) one part signature — a rounded rect of one radius and height (a
                    stripe, a pill), a circle of one radius (a dot) — that arrives on two or more
                    slides by different effects. A part counts when the beat that brings it brings
                    only parts of its signature (a stripe field, a row of pills, one pill — not an
                    icon arriving whole); a slide's effect for a signature is the one most of its
                    counted parts take; a signature counts on a slide from two counted parts.

A PART is an SVG shape with paint (rect, circle, ellipse, path, line, polyline, polygon) or an HTML
leaf box with a background or a border and no words. Its PROGRESS at a sample is its opacity down
the ancestor chain × the share of its box inside every clip-path inset on the way up × the share of
its length its dash paints, divided by the same product at rest (the completed timeline: the same
page, the same nodes). It is SHOWN from the first sample above 2 % and has LANDED from the first
sample from which it stays at 98 % or more with its centre within 1 px of its resting centre. A part
already landed at t = 0 is not arriving and is never judged.

Not judged here (named so nobody assumes otherwise): a `trace` (its reveal is an SVG clipPath the
runtime builds, not a dash or an inset), a chart drawn at run time (ECharts canvas), order — which
of two series should come first is the story scorer's and the critic's (story_score.py ORDER).
"""
import json
import os

GROUP_MIN = 4         # drawn parts in a drawing that should build
GROUP_S = 0.1         # s: parts that land within this of each other arrived together
SERIES_MIN = 4        # like siblings in a row or a column
SERIES_SIZE = 0.25    # … the same height, or the same width, within this share of the median
SERIES_ALIGN = 2.0    # px: a row shares its top or its centre line, a column its left edge or its centre
READ_SHARE = (0.15, 0.85)   # a reveal is judged while this share of the element shows
READ_FLAT = 1.5       # a vertical wipe is against reading on a single mark this many times wider than tall
READ_STRAIGHT = 1.1   # a stroke longer than this × its chord turns (an elbow 1.41, a U-turn lane 1.22): its direction is its route
READ_MIN_PX = 60      # marks under this on their longer side have no reading direction worth judging (a 30 px map stub)
GROUP_LIKE = 3        # … of which at least this many alike (one tag, the same height or width within SERIES_SIZE) AND lined up in a
                      # row or a column: a drawing of repeated parts (stripes, pills, dots), not an object icon (a vehicle: body,
                      # cab, wheels — three parts 10 px tall, nowhere in line) that arrives whole
GROUP_WHOLE = ("enter-from",)   # an object that drives in from off the canvas arrives whole on purpose
GROUP_RECIPES = ("diagram", "process", "table", "comparison")
HAIRLINE_PX = 4       # a part under this on its shorter side is a rule or a tick (a frame's line), not a part that builds
PART_GRAMMAR_MIN = 2  # arriving parts of one signature on a slide before the slide's effect for it counts

# Every part on the slide, cached on the first call (the same nodes at every sample and at rest).
# {mode: 'sample'} → {p: [[o, clip share, dash share, cx, cy] per part], r: {element index: [kind,
# share, dx, dy]}} for the elements being revealed right now (their own clip-path inset, or the
# dash the runtime writes): painted − unpainted centroid in screen px.
# {mode: 'rest', ids: [...]} → the parts' facts, the beat units that own them, and the facts of the
# revealed elements named in `ids`. /*BEAT_ELS*/ is motion_harness.BEAT_ELS (elsOf), spliced in there.
PARTS_JS = r"""
(a) => {
  const root = document.getElementById('slide'); if (!root) return null;
  const W = window, SH = /^(rect|circle|ellipse|path|line|polyline|polygon)$/;
  const skip = e => e.closest('defs, marker, clipPath, mask, pattern, [data-motion-token], [data-motion-standin], [data-motion-morph], [data-motion-copy], [data-motion-outline]');
  if (!W.__imprParts) {
    const parts = [];
    root.querySelectorAll('*').forEach(e => {
      if (skip(e)) return;
      const t = e.tagName.toLowerCase(), cs = getComputedStyle(e);
      if (e.ownerSVGElement) { if (SH.test(t) && !(cs.fill === 'none' && cs.stroke === 'none')) parts.push(e); }
      else if (!e.children.length && /^(div|span)$/.test(t) && !(e.textContent || '').trim()
               && (cs.backgroundColor !== 'rgba(0, 0, 0, 0)' || cs.borderTopWidth !== '0px' || cs.backgroundImage !== 'none')) parts.push(e);
    });
    W.__imprParts = parts; W.__imprAll = [...root.querySelectorAll('*')];
  }
  const parts = W.__imprParts, all = W.__imprAll;
  const om = new Map(), cm = new Map();
  const op = el => { if (!el || el === document.documentElement) return 1; if (om.has(el)) return om.get(el);
    const cs = getComputedStyle(el); let o = (cs.visibility === 'hidden' || cs.display === 'none') ? 0 : parseFloat(cs.opacity);
    const fo = /opacity\(([\d.]+)\)/.exec(cs.filter || ''); if (fo) o *= parseFloat(fo[1]);
    o *= op(el.parentElement); om.set(el, o); return o; };
  const insetOf = e => { const cp = getComputedStyle(e).clipPath; if (!cp || cp === 'none' || !cp.startsWith('inset(')) return null;
    const v = cp.slice(6, cp.indexOf(')')).replace(/round.*$/, '').trim().split(/\s+/).slice(0, 4); while (v.length < 4) v.push(v[v.length === 3 ? 1 : 0]);
    const r = e.getBoundingClientRect(), val = (s, len) => s.endsWith('%') ? parseFloat(s) / 100 * len : parseFloat(s) || 0;
    return [r.left + val(v[3], r.width), r.top + val(v[0], r.height), r.right - val(v[1], r.width), r.bottom - val(v[2], r.height)]; };
  const clips = el => { if (!el || el === document.documentElement) return []; if (cm.has(el)) return cm.get(el);
    const c = insetOf(el), v = (c ? [c] : []).concat(clips(el.parentElement)); cm.set(el, v); return v; };
  const box = el => { const r = el.getBoundingClientRect(); let x = r.left, y = r.top, w = r.width, h = r.height;
    if (w < 2) { x -= (2 - w) / 2; w = 2; } if (h < 2) { y -= (2 - h) / 2; h = 2; } return [x, y, x + w, y + h]; };
  const inter = (r, c) => [Math.max(r[0], c[0]), Math.max(r[1], c[1]), Math.min(r[2], c[2]), Math.min(r[3], c[3])];
  const area = r => Math.max(0, r[2] - r[0]) * Math.max(0, r[3] - r[1]);
  const share = (r, cs) => { let v = r; for (const c of cs) v = inter(v, c); return [area(v) / area(r), v]; };
  // a stroke's dash at 24 points along it: the painted share, the screen centroids of painted and unpainted points
  const dashOf = el => { if (!el.style || !el.style.strokeDasharray || !el.getTotalLength) return null;
    let len = 0; try { len = el.getTotalLength(); } catch (e) { return null; } if (!(len > 0)) return null;
    const cs = getComputedStyle(el); let pat = (cs.strokeDasharray || '').split(/[\s,]+/).map(parseFloat).filter(v => !isNaN(v));
    if (!pat.length) return null; if (pat.length % 2) pat = pat.concat(pat);
    const period = pat.reduce((x, y) => x + y, 0); if (!(period > 0)) return null;
    const off = parseFloat(cs.strokeDashoffset) || 0, M = el.getScreenCTM(), on = [], no = [];
    for (let i = 0; i < 24; i++) { const s = (i + 0.5) / 24 * len; let q = ((s + off) % period + period) % period, p = true;
      for (let k = 0; k < pat.length; k++) { if (q < pat[k]) { p = k % 2 === 0; break; } q -= pat[k]; }
      let pt = el.getPointAtLength(s); if (M) pt = pt.matrixTransform(M); (p ? on : no).push([pt.x, pt.y]); }
    const mean = ps => ps.length ? [ps.reduce((x, p) => x + p[0], 0) / ps.length, ps.reduce((x, p) => x + p[1], 0) / ps.length] : null;
    return {share: on.length / 24, on: mean(on), off: mean(no)}; };
  const r3 = v => Math.round(v * 1000) / 1000, r1 = v => Math.round(v * 10) / 10;
  if (a && a.mode === 'sample') {
    const P = parts.map(el => { const r = box(el), s = share(r, clips(el))[0], d = dashOf(el);
      return [r3(op(el)), r3(s), d ? r3(d.share) : 1, r1((r[0] + r[2]) / 2), r1((r[1] + r[3]) / 2)]; });
    const R = {};
    all.forEach((el, i) => { if (!el.isConnected || skip(el)) return;
      const st = el.style || {}; let s = null, dx = 0, dy = 0, kind = null;
      if ((st.clipPath || '').startsWith('inset(')) { const c = insetOf(el); if (c) { const r = box(el), sv = share(r, [c]), sh = sv[0], v = sv[1];
          if (sh > 0 && sh < 1) { const A = area(r), Av = area(v), cx = (r[0] + r[2]) / 2, cy = (r[1] + r[3]) / 2, vx = (v[0] + v[2]) / 2, vy = (v[1] + v[3]) / 2;
            s = sh; dx = vx - (A * cx - Av * vx) / (A - Av); dy = vy - (A * cy - Av * vy) / (A - Av); kind = 'clip'; } } }
      if (s === null && st.strokeDasharray) { const d = dashOf(el); if (d && d.on && d.off) { s = d.share; dx = d.on[0] - d.off[0]; dy = d.on[1] - d.off[1]; kind = 'dash'; } }
      if (s !== null) R[i] = [kind, r3(s), r1(dx), r1(dy)]; });
    return {p: P, r: R};
  }
  const m = window.__imprimaturMotion;
/*BEAT_ELS*/
  const owners = [], seen = new Set();
  if (m && m.spec) (m.spec.beats || []).forEach(b => { const els = elsOf(b.sel, b._els);
    els.forEach((el, k) => { if (!el || seen.has(el)) return; seen.add(el);
      owners.push({el, id: b.id + (els.length > 1 ? '#' + (k + 1) : ''), role: b.role || '', effect: b.effect || ''}); }); });
  const ownerOf = el => { let best = null; for (const o of owners) if ((o.el === el || o.el.contains(el)) && (!best || best.el.contains(o.el))) best = o; return best; };
  const sig = el => { const t = el.tagName.toLowerCase(), g = n => parseFloat(el.getAttribute(n));
    if (t === 'rect' && g('rx') > 0) return 'rect rx' + g('rx') + ' h' + Math.round(g('height'));
    if (t === 'circle' && g('r') > 0) return 'circle r' + g('r');
    return null; };
  const P = parts.map(el => { const r = el.getBoundingClientRect(), o = ownerOf(el);
    return {tag: el.tagName.toLowerCase(), cls: el.getAttribute('class') || '', parent: all.indexOf(el.parentElement), svg: !!el.ownerSVGElement,
            x: r.left, y: r.top, w: r.width, h: r.height, sig: sig(el), owner: o ? o.id : null, effect: o ? o.effect : null, role: o ? o.role : null}; });
  // a travel's token is an object that drives in: it arrives whole on purpose
  const toks = [];
  if (m && m.spec) (m.spec.beats || []).forEach(b => { if (b.effect === 'travel' && b.token) { const t = b._tok || elsOf(b.token)[0]; if (t) toks.push(t); } });
  const units = owners.map(o => ({id: o.id, role: o.role, effect: o.effect, tag: o.el.tagName.toLowerCase(),
                                  token: toks.some(t => t === o.el || t.contains(o.el) || o.el.contains(t)),
                                  parts: parts.map((el, i) => (ownerOf(el) === o ? i : -1)).filter(i => i >= 0)})).filter(u => u.parts.length);
  // the slide's own dash pattern (a dashed rule), not the one the runtime writes while it draws: a
  // dashed stroke is drawn by its dashes growing in place, which has no direction
  const authoredDash = el => { const st = el.style, was = st.strokeDasharray; st.strokeDasharray = '';
    const v = getComputedStyle(el).strokeDasharray; st.strokeDasharray = was; return !!v && v !== 'none'; };
  const R = {};
  ((a && a.ids) || []).forEach(i => { const el = all[i]; if (!el) return; const r = el.getBoundingClientRect(), t = el.tagName.toLowerCase(), o = ownerOf(el);
    let ends = null, straight = 1;
    if (el.getTotalLength && /^(line|polyline|path)$/.test(t)) { try { const L = el.getTotalLength(), M = el.getScreenCTM(), q0 = el.getPointAtLength(0), q1 = el.getPointAtLength(L);
        const chord = Math.hypot(q1.x - q0.x, q1.y - q0.y), p0 = M ? q0.matrixTransform(M) : q0, p1 = M ? q1.matrixTransform(M) : q1;
        ends = [p0.x, p0.y, p1.x, p1.y]; straight = chord > 0 ? L / chord : 99; } catch (e) {} }
    R[i] = {tag: t, x: r.left, y: r.top, w: r.width, h: r.height, ends, straight, leaf: SH.test(t) || (!el.ownerSVGElement && !el.children.length),
            text: !!(el.textContent || '').trim(), subpaths: t === 'path' ? ((el.getAttribute('d') || '').match(/[Mm]/g) || []).length : 1,
            marker: !!(el.getAttribute('marker-end') || el.getAttribute('marker-start') || el.closest('[marker-end]')),
            dashed: authoredDash(el),
            owner: o ? o.id : null, role: o ? o.role : null, effect: o ? o.effect : null}; });
  return {parts: P, units, rev: R};
}
"""


def director_recipe(path):
    """The director's recipe for this slide (motion/director.json beside it), or None."""
    try:
        d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(path)), "motion", "director.json"), encoding="utf-8"))
        sc = ((d or {}).get("slides") or {}).get(os.path.basename(path)) or {}
        return (sc.get("recipe") or "").lower() or None
    except (OSError, ValueError, AttributeError):
        return None


def revealed_ids(series):
    """The element indices PARTS_JS saw being revealed at any sample (their facts are read at rest)."""
    return sorted({int(i) for snap in series for i in ((snap or {}).get("r") or {})})


def part_track(series, k, rest, times=None):
    """(shown index, landed index, faded) of part k over the entrance samples; None when it is not
    arriving (on stage from t = 0, invisible at rest, or never landing within the samples).
    faded: no clip or dash cut the part between showing and landing (opacity, and maybe a move)."""
    o_r, s_r, d_r, cx_r, cy_r = rest
    base = o_r * s_r * d_r
    if base < 0.05:
        return None
    prog, off, whole = [], [], []
    for snap in series:
        v = (snap or {}).get("p") or []
        if k >= len(v):
            return None
        o, s, d, cx, cy = v[k]
        prog.append(o * s * d / base)
        off.append(((cx - cx_r) ** 2 + (cy - cy_r) ** 2) ** 0.5)
        whole.append(s >= 0.98 and d >= 0.98)
    if not prog or (prog[0] >= 0.98 and off[0] <= 1.0):
        return None
    landed = len(prog) - 1
    if not (prog[landed] >= 0.98 and off[landed] <= 1.0):
        return None
    while landed > 0 and prog[landed - 1] >= 0.98 and off[landed - 1] <= 1.0:
        landed -= 1
    shown = next((i for i, p in enumerate(prog) if p > 0.02), None)
    if shown is None:
        return None
    # (from the sample before it shows: a small part a wipe passes over goes from cut away to whole
    #  between two samples, and only the sample before tells that a clip, not its opacity, hid it)
    return shown, landed, all(whole[i] for i in range(max(0, shown - 1), landed + 1))


def _union(ps):
    x, y = min(p["x"] for p in ps), min(p["y"] for p in ps)
    return {"x": x, "y": y, "w": max(p["x"] + p["w"] for p in ps) - x, "h": max(p["y"] + p["h"] for p in ps) - y}


def _clusters(items, key, tol):
    """Greedy 1-D clusters of items by key(item): neighbours within tol."""
    out, cur = [], []
    for it in sorted(items, key=key):
        if cur and key(it) - key(cur[-1]) > tol:
            out.append(cur)
            cur = []
        cur.append(it)
    if cur:
        out.append(cur)
    return out


def _hairline(f):
    """A rule, a gridline, a tick: under HAIRLINE_PX on its shorter side. A chart's frame lands as one
    reference (motion.md: frame, then marks), so its lines are not parts that should build."""
    return min(f["w"], f["h"]) < HAIRLINE_PX


def _like(facts, cl):
    hs = sorted(facts[k]["h"] for k in cl)
    ws = sorted(facts[k]["w"] for k in cl)
    mh, mw = hs[len(hs) // 2], ws[len(ws) // 2]
    return (all(abs(facts[k]["h"] - mh) <= SERIES_SIZE * mh for k in cl)
            or all(abs(facts[k]["w"] - mw) <= SERIES_SIZE * mw for k in cl))


AXIS_KEYS = {"row": (lambda f: f["y"], lambda f: f["y"] + f["h"] / 2),
             "column": (lambda f: f["x"], lambda f: f["x"] + f["w"] / 2)}


def _lined_up(facts, ks, n_min):
    """[(axis, cluster)] of the parts among ks of one tag lined up in a row (top or centre line within
    SERIES_ALIGN) or a column (left edge or centre), n_min or more, alike in height or in width."""
    out = []
    for tag in {facts[k]["tag"] for k in ks}:
        same = [k for k in ks if facts[k]["tag"] == tag]
        for axis, fns in AXIS_KEYS.items():
            for fn in fns:
                for cl in _clusters(same, lambda k: fn(facts[k]), SERIES_ALIGN):
                    if len(cl) >= n_min and _like(facts, cl):
                        out.append((axis, cl))
    return out


def _most_alike(facts, ks):
    """The largest run of like parts among ks lined up in a row or a column (stripes down a column,
    pills along a row, a dot grid): a drawing made of repeated parts. An object icon (a vehicle's
    body, cab and wheels) has none."""
    return max([len(cl) for _, cl in _lined_up(facts, ks, 1)] or [0])


def group_fades(facts, units, tr, tm, directed=False, recipe=None):
    if not (directed or (recipe or "") in GROUP_RECIPES):
        return []
    out = []
    for u in units or []:
        if u.get("token") or u.get("effect") in GROUP_WHOLE:
            continue
        ks = [k for k in u["parts"] if k in tr and facts[k].get("svg") and not _hairline(facts[k])]
        if len(ks) < GROUP_MIN or not all(tr[k][2] for k in ks) or _most_alike(facts, ks) < GROUP_LIKE:
            continue
        la = [tm(tr[k][1]) for k in ks]
        sh = [tm(tr[k][0]) for k in ks]
        if max(la) - min(la) <= GROUP_S + 1e-9 and max(sh) - min(sh) <= GROUP_S + 1e-9:
            tags = sorted({facts[k]["tag"] for k in ks})
            out.append({"kind": "GROUP FADE", "_keys": set(ks), "el": f"{u['id']} {u['role']}:{u['effect']} <{u['tag']}> ({len(ks)} parts: {', '.join(tags)})",
                        "t": max(la), "box": _union([facts[k] for k in ks]), "frames": [min(sh), max(la)],
                        "detail": f"{len(ks)} drawn parts fade in as one piece ({min(sh)}–{max(la)} s) — build the parts: stripes wipe "
                                  "in reading order, pills rise one by one, strokes draw (the deck's `Parts:` grammar)"})
    return out


def series_at_once(facts, tr, tm):
    out, groups = [], {}
    for k in tr:
        f = facts[k]
        if tr[k][2] and not _hairline(f):          # (a part a wipe or a draw brings in is built already: its order is the wipe's)
            groups.setdefault((f["parent"], f["tag"], f["cls"]), []).append(k)
    for ks in groups.values():
        if len(ks) < SERIES_MIN:
            continue
        best = None
        for axis, cl in _lined_up(facts, ks, SERIES_MIN):
            la = [tm(tr[k][1]) for k in cl]
            if max(la) - min(la) <= GROUP_S + 1e-9 and (best is None or len(cl) > len(best[1])):
                best = (axis, cl, la)
        if not best:
            continue
        axis, cl, la = best
        f0 = facts[cl[0]]
        owners = sorted({facts[k]["owner"] or "-" for k in cl})
        out.append({"kind": "SERIES AT ONCE", "_keys": set(cl),
                    "el": f"{','.join(owners[:2])} {len(cl)} × <{f0['tag']}{('.' + f0['cls'].split()[0]) if f0['cls'] else ''}> in a {axis}",
                    "t": min(la), "box": _union([facts[k] for k in cl]), "frames": [min(tm(tr[k][0]) for k in cl), max(la)],
                    "detail": f"{len(cl)} like parts reach rest within {max(la) - min(la):.2f} s of each other — build them one by one in "
                              f"reading order ({'left to right' if axis == 'row' else 'top to bottom'}), a stagger the eye can follow"})
    return out


def _chained(f, rev, tol=4.0):
    """True when the stroke starts where another revealed stroke ends, or ends where one starts."""
    e = f.get("ends")
    if not e:
        return False
    near = lambda ax, ay, bx, by: abs(ax - bx) <= tol and abs(ay - by) <= tol
    for g in (rev or {}).values():
        o = g.get("ends")
        if g is f or not o:
            continue
        if near(e[0], e[1], o[2], o[3]) or near(e[2], e[3], o[0], o[1]):
            return True
    return False


def against_reading(series, rev, tm):
    rows_of = {}
    for i, snap in enumerate(series):
        for idx, (kind, s, dx, dy) in ((snap or {}).get("r") or {}).items():
            if READ_SHARE[0] <= s <= READ_SHARE[1]:
                rows_of.setdefault(str(idx), []).append((tm(i), kind, dx, dy))
    out = []
    for idx, rows in rows_of.items():
        f = (rev or {}).get(idx)
        if not f or f.get("text") or f.get("marker") or f.get("dashed") or (f.get("straight") or 1) > READ_STRAIGHT:
            continue                  # (words are read by their own order; an arrow flows from its source; an elbow follows its route)
        if rows[0][1] == "dash" and (not f.get("ends") or (f.get("subpaths") or 1) > 1):
            continue                  # a closed outline (a rect, a circle) drawn round, or separate marks in one path: no reading direction
        if rows[0][1] == "dash" and _chained(f, rev):
            continue                  # one leg of a route drawn leg after leg (a loop's way back): its direction is the route's
        w, h = f["w"], f["h"]
        if max(w, h) < READ_MIN_PX:
            continue
        mdx = sum(r[2] for r in rows) / len(rows)
        mdy = sum(r[3] for r in rows) / len(rows)
        e = f.get("ends")
        rising = False
        if e:
            (lx, ly), (rx, ry) = sorted([(e[0], e[1]), (e[2], e[3])])
            rising = rx - lx >= 0.25 * abs(ry - ly) and ly > ry + 1
        why = None
        if (w >= h or rising) and w >= READ_MIN_PX and mdx > 0.05 * w and abs(mdx) >= 0.5 * abs(mdy):
            why = f"painted from its right end leftwards (by its {rows[0][1]}{', a rising mark' if rising and w < h else ''})"
        elif f.get("leaf") and w >= READ_FLAT * h and w >= READ_MIN_PX and abs(mdy) > abs(mdx):
            why = f"revealed {'top to bottom' if mdy < 0 else 'bottom to top'} (by its {rows[0][1]}) on a mark {w / max(h, 1):.0f}× wider than tall"
        if why:
            out.append({"kind": "AGAINST READING", "el": f"{f.get('owner') or '-'} {f.get('role') or ''}:{f.get('effect') or ''} <{f['tag']}>",
                        "t": rows[0][0], "box": {"x": f["x"], "y": f["y"], "w": max(w, 4), "h": max(h, 4)}, "frames": [rows[0][0], rows[-1][0]],
                        "detail": f"{why}, {w:.0f} × {h:.0f} px — a mark is read left to right: reverse its path, or wipe-right"})
    return out


def part_findings(series, times, rest, directed=False, recipe=None):
    """GROUP FADE, SERIES AT ONCE and AGAINST READING from PARTS_JS at every entrance sample (`series`,
    one per time in `times`) and at rest. → (findings, grammar); grammar = {signature: {effect: parts}}
    of the arriving parts that have one (PART GRAMMAR reads it across the deck)."""
    if not series or not rest or not rest.get("parts"):
        return [], {}
    facts, rest_v = rest["parts"], rest.get("p") or []
    tr = {}
    for k in range(min(len(facts), len(rest_v))):
        t_ = part_track(series, k, rest_v[k])
        if t_:
            tr[k] = t_
    # the grammar is how a deck brings in its PARTS: a part counts when the beat that brings it brings
    # nothing but parts of its kind (a stripe field, a row of pills, one pill) — not an icon arriving whole
    unit_sigs = {u["id"]: {facts[k].get("sig") for k in u["parts"]} for u in rest.get("units") or []}
    grammar = {}
    for k in tr:
        f = facts[k]
        if f.get("sig") and f.get("effect") and unit_sigs.get(f.get("owner")) == {f["sig"]}:
            g = grammar.setdefault(f["sig"], {})
            g[f["effect"]] = g.get(f["effect"], 0) + 1
    num = [t for t in times if isinstance(t, (int, float))]
    tm = lambda i: times[i] if i < len(times) and isinstance(times[i], (int, float)) else (num[-1] if num else 0.0)
    out = group_fades(facts, rest.get("units"), tr, tm, directed, recipe)
    # one defect, one finding: a row of like parts that a GROUP FADE already names (every part of it
    # inside that drawing) is not named again as SERIES AT ONCE (2026-12-19, owner: they fired in pairs)
    named = set().union(*[g["_keys"] for g in out]) if out else set()
    out += [f for f in series_at_once(facts, tr, tm) if not f["_keys"] <= named]
    for f in out:
        f.pop("_keys", None)
    out += against_reading(series, rest.get("rev"), tm)
    return out, grammar


def part_grammar(results):
    """Deck-wide PART GRAMMAR: a signature that arrives on two or more slides by different effects."""
    per = {}
    for r in results:
        for sig, eff in (r.get("parts_grammar") or {}).items():
            n = sum(eff.values())
            if n < PART_GRAMMAR_MIN:
                continue
            top = max(sorted(eff.items()), key=lambda kv: kv[1])[0]
            per.setdefault(sig, []).append((r["file"], top, n))
    out = []
    for sig, rows in sorted(per.items()):
        if len({e for _, e, _ in rows}) > 1:
            out.append({"kind": "PART GRAMMAR", "el": f"{sig} on {len(rows)} slides", "t": 0.0,
                        "detail": "one part, several ways in: " + "; ".join(f"{f} {e} ×{n}" for f, e, n in rows)
                                  + " — one part grammar per deck (motion-thesis.md `Parts:`), the same effect wherever the part appears"})
    return out
