#!/usr/bin/env python3
"""
Story scorecard of a choreographed deck: does its motion tell the argument? No browser.

Reads what the pipeline already wrote — `motion/motion.json` (the plan the runtime plays),
`motion/director*.json` (the scenes), `narrative-outline.md` (the briefs) and
`motion-thesis.md` (the deck's one motion idea) — and reports, per slide:

  meaning    the share of beats (outside the title tier) whose effect encodes data or a
             relation — a line traces, a bar grows, a number counts, a token travels, a
             connector draws — against beats that only appear (fade, rise, wipe, whip …)
  hold       seconds of stillness before the beat that carries the slide's point: its start
             minus the moment the phrase before it LOOKS at rest (an eased arrival has covered
             95 % of its change after SETTLE[ease] of its length; a travel, a count, a spotlight
             keep their whole span); kept chrome and kept decor (decor_beats) never shorten it
  verdict    TELLS, or ORDER when the slide would tell but reaches its point out of its recipe's
             order (order_faults: the benchmark not landing alone before ours; what the point
             reveals already on screen before it), with the reason as a finding; or FADES when
             the slide's brief asks for a visual (bespoke, chart, pipeline …) and its point only
             appears (a fade, rise, wipe, spring: no effect of MEANING), a finding too (plan D9)
  order      how the point is reached: `scene` (a director scene, `recipe` named when the
             scene records one), `last` (the auto plan lands the point last), or `-`
  entrance   the entrance length in seconds

per cut, the join test (H13, from cinetic): the last subject of the slide being left (its point,
else the beat that lands last outside the title tier), the first subject of the slide arriving
(its first beat outside the title tier), what joins them — `carried` (an element travels across
the cut: motion.json `carry.move`), `subject` (the two subjects say the same thing: one's text
holds the other's), `kept` (elements stay in the same place: `carry.same`) or `none` — and, for
a carried element, whether it is big enough to follow: its larger side at least ⅙ of the
frame's (320 px of 1920, 180 of 1080; JOIN_MIN);

per `Carry:` pair of the thesis (thesis_carry_check), whether the slides carry it — `carried`, or
`refused` / `one side` / `not marked` / `not adjacent` — and whether the close carries the thesis's
`Echo:` of the cover (a shared `data-echo` mark or a line of the same words); each miss is a
finding, as are fewer than two pairs with no `Carry: none — <reason>` and no `Echo:` line;

the bookends (A7, bookend_check): whether the close plays the cover's ambient motion on the
cover's `data-echo` motif — `echoed`, else `cover only` / `unlinked` / `close only` (each a
finding) or `still` (no ambient motion: a calm pack);

and per deck: directed slides, carried elements, cut-direction consistency (against the
thesis's `Cut:` when there is one, else the most common direction), the spread of entrance
axes, and one estimate: the slides that tell their point (a point, reached in argument order,
after a hold of at least HOLD_MIN seconds, and told by meaning or by a staged order).

The point beat, in this order: the scene's `point` (a beat id); the scene's `emphasis`
beat; the last non-title beat on the spec's emphasis element; on a scene, its last beat that
encodes meaning, else its last beat. The cover is exempt from the hold (the hook rule puts its
title first). A slide whose point is its title has no point beyond the title (no hold judged).

Usage:
    story_score.py <deck-dir>                 # text table
    story_score.py <deck-dir> --json          # the same as JSON
    story_score.py <deck-dir> --out score.json
Exit 0 when the deck could be read, 2 when it has no motion/motion.json.
"""
import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from narrative_brief import CUT_FIELDS, outgoing, split_outline  # noqa: E402

HOLD_MIN = 0.3            # the hold a point needs (motion.md § Story recipes: 0.3–0.5 s)
HOLD_TOL = 0.005          # float noise in times the choreographer rounds to the millisecond
MEANING_MIN = 0.2         # a slide whose beats mostly only appear tells its point by order alone
TITLE_ROLES = {"eyebrow", "title", "subtitle"}
# effects whose motion is a statement about the data or a relation, not an appearance
MEANING = {"trace", "draw", "grow-bar", "grow-x", "grow-y", "sweep", "count-up", "travel",
           "spotlight", "solidify", "enter-from", "turn", "pulse", "focus-pull"}
DIRS = ("up", "down", "left", "right")
MOVING_CUTS = ("push-depth", "push", "whip-pan")       # the cuts that travel; the rest have no direction
CUT_RE = re.compile(r"^\s*([a-z-]+)(?::(up|down|left|right))?\s*$")
JOIN_MIN = 1 / 6          # a carried element the eye can follow: its larger side at least this share of the frame's
JOIN_FIRST_S = 0.05       # B opens on every body beat that sets off this close to its first one (a phrase of one subject)
FRAME = (1920, 1080)
# (2026-12-19) The share of an eased beat's length after which it has covered 95 % of its change:
# from there a viewer (and the motion critic reading frozen frames) sees it at rest, so the hold
# before a point is measured from there. Effects whose change runs to the end — a token travelling,
# a count ticking, a spotlight walking, a beam turning — keep their whole span; an unknown ease too.
SETTLE = {"expo.out": 0.432, "power4.out": 0.451, "quint.out": 0.451, "power3.out": 0.527,
          "quart.out": 0.527, "power2.out": 0.632, "cubic.out": 0.632, "power1.out": 0.776,
          "quad.out": 0.776, "sine.out": 0.798, "circ.out": 0.312,
          "power3.inOut": 0.768, "power2.inOut": 0.842, "sine.inOut": 0.856}
# a beat with no ease of its own plays the slide's (motion.js): `move` for a stroke, else `in`
STROKES = {"trace", "draw"}
SETTLE_WHOLE = {"travel", "count-up", "spotlight", "turn", "search", "sweep", "focus-pull"}
# The order rules (2026-12-19, from the blind motion critic): a slide whose beats reach the point
# out of its recipe's order gets the verdict ORDER instead of TELLS (order_faults).
STOP = {"the", "and", "with", "from", "into", "onto", "that", "this", "than", "then", "last", "first",
        "against", "over", "under", "after", "before", "slide", "point", "each", "every"}
KEY_RE = re.compile(r"^\s*(?:[-*]\s*)?\**(motif|cut|close cut|carry|echo|opens|closes|hold|parts)\**\s*:\s*\**\s*(.*)$", re.I)


# ---------------------------------------------------------------- inputs

def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load_director(deck):
    out = {}
    for p in sorted(glob.glob(os.path.join(deck, "motion", "director*.json"))):
        d = load_json(p)
        if isinstance(d, dict) and isinstance(d.get("slides"), dict):
            out.update(d["slides"])
    return out


def parse_cut(text):
    """'push:down' → ('push', 'down'); a legacy sideways cut moves right (the new slide comes from
    the right); a cut that does not travel has no direction."""
    m = CUT_RE.match(text or "")
    if not m:
        return (text or None, None)
    kind, d = m.group(1), m.group(2)
    if kind in MOVING_CUTS:
        return kind, d or "right"
    return kind, None


def load_thesis(deck):
    """motion-thesis.md → {present, motif, cut, cut_dir, close_cut, carries, carry_none_reason, echo…, parts}."""
    p = os.path.join(deck, "motion-thesis.md")
    t = {"present": os.path.isfile(p), "motif": None, "cut": None, "cut_dir": None, "close_cut": None,
         "carries": [], "carry_none": False, "carry_none_reason": None,
         "echo": None, "echo_none": False, "echo_none_reason": None, "parts": None}
    if not t["present"]:
        return t
    for line in open(p, encoding="utf-8").read().splitlines():
        m = KEY_RE.match(line)
        if not m:
            continue
        key, val = m.group(1).lower(), m.group(2).strip().strip("*").strip()
        head = re.split(r"\s+[—–-]\s+", val, maxsplit=1)
        if key == "motif" and not t["motif"]:
            t["motif"] = head[0].strip() or None
        elif key == "cut" and not t["cut"]:
            t["cut"] = head[0].strip()
            t["cut_dir"] = parse_cut(t["cut"].split()[0] if t["cut"] else "")[1]
        elif key == "close cut" and not t["close_cut"]:
            t["close_cut"] = head[0].strip()
        elif key == "carry":
            if re.match(r"^none\b", val, re.I):
                t["carry_none"] = True
                reason = head[1].strip() if len(head) > 1 else ""
                t["carry_none_reason"] = t["carry_none_reason"] or reason or None
            elif val and not val.startswith("<"):
                t["carries"].append(val)
        elif key == "parts" and t["parts"] is None and val and not val.startswith("<"):
            t["parts"] = val          # the deck's one part grammar (motion_harness.py PART GRAMMAR judges the slides against one another)
        elif key == "echo" and t["echo"] is None and not t["echo_none"]:
            if re.match(r"^none\b", val, re.I):
                t["echo_none"] = True
                t["echo_none_reason"] = (head[1].strip() if len(head) > 1 else "") or None
            elif val and not val.startswith("<"):
                t["echo"] = val
    return t


PAIR_RE = re.compile(r"(?:\b(\d{1,2})-[\w.-]*?\.html|\bslide\s*(\d{1,2})\b|^\s*(\d{1,2})\b)", re.I)


def pair_slides(text):
    """'04-a.html → 05-b.html: the 52 min' / 'slide 4 → slide 5' / '4 → 5: …' → (4, 5), else None."""
    parts = re.split(r"\s*(?:→|->|—>)\s*", text or "", maxsplit=1)
    if len(parts) != 2:
        return None
    got = []
    for part in parts:
        m = PAIR_RE.search(part)
        if not m:
            return None
        got.append(int(next(g for g in m.groups() if g)))
    return tuple(got)


def carry_marks(deck, name):
    """The data-carry ids marked in a slide file (choreograph.py's CARRY_MARK_RE)."""
    try:
        html = open(os.path.join(deck, name), encoding="utf-8").read()
    except OSError:
        return set()
    return set(re.findall(r"""\bdata-carry\s*=\s*["']([^"']+)["']""", html))


def thesis_carry_check(deck, plan, thesis):
    """(2026-12-19) The pairs the thesis names against what the slides carry. Per `Carry:` pair:
    `carried` (motion.json: the arriving slide's carry.from is the slide before and carry.move is
    not empty — choreograph.py accepted a data-carry pair), else why not: `refused` (both slides
    marked with one id: choreograph.py refused it, its --summary names the reason), `one side`
    (marked on one slide only), `not marked`, or `unreadable` (the line names no two slides).
    And the close's echo of the cover (`Echo:`): `echoed` when the cover and the close share a
    `data-echo` id, or a beat with the same words; else `missing`."""
    specs = plan.get("slides") or []
    by_n = {i + 1: s for i, s in enumerate(specs)}
    rows = []
    for line in thesis.get("carries") or []:
        pr = pair_slides(line)
        row = {"line": line, "pair": pr, "state": "unreadable"}
        if pr and pr[0] in by_n and pr[1] in by_n:
            a, b = by_n[pr[0]], by_n[pr[1]]
            carry = b.get("carry") or {}
            if pr[1] == pr[0] + 1 and carry.get("from") == a.get("file") and carry.get("move"):
                row["state"] = "carried"
            else:
                ma, mb = carry_marks(deck, a.get("file", "")), carry_marks(deck, b.get("file", ""))
                row["state"] = ("not adjacent" if pr[1] != pr[0] + 1 else "refused" if ma & mb
                                else "one side" if ma or mb else "not marked")
        rows.append(row)
    echo = None
    if thesis.get("echo") and specs:
        cover, close = specs[0], specs[-1]
        marks = lambda s: set(re.findall(r"""\bdata-echo\s*=\s*["']([^"']+)["']""",
                                         _read(os.path.join(deck, s.get("file", "")))))
        words = lambda s: {_norm(b.get("text")) for b in s.get("beats") or [] if _norm(b.get("text"))}
        echo = "echoed" if (marks(cover) & marks(close)) or (words(cover) & words(close)) else "missing"
    return {"pairs": rows, "echo": echo}


def bookend_check(plan):
    """(A7, 2026-12) Living bookends: does the close return to the cover's world in motion? The
    `ambient` idle loops of the deck's first and last slides (motion.json). `echoed`: the close plays
    an ambient loop on an element with a `data-echo` id the cover's ambient element also carries (the
    same motif, moving); `cover only`: the cover lives and the close is still; `unlinked`: both live,
    on no shared motif; `close only`: the close lives and the cover is still; `still`: neither (no
    finding — a calm pack, or a deck with no marked imagery). None for a deck of one slide."""
    specs = plan.get("slides") or []
    if len(specs) < 2:
        return None
    amb = lambda s: [b for b in s.get("idle") or [] if isinstance(b, dict) and b.get("effect") == "ambient"]
    cov, clo = amb(specs[0]), amb(specs[-1])
    ids = {b.get("echo") for b in cov if b.get("echo")}
    motif = sorted({b.get("echo") for b in clo if b.get("echo") in ids})
    state = ("echoed" if motif else "unlinked" if cov and clo else "cover only" if cov else "close only" if clo else "still")
    desc = lambda bs: [f"{b.get('mode')}" + (f" `{b['echo']}`" if b.get("echo") else "") for b in bs]
    return {"state": state, "motif": motif, "cover": desc(cov), "close": desc(clo),
            "cover_file": specs[0].get("file"), "close_file": specs[-1].get("file")}


def _read(p):
    try:
        return open(p, encoding="utf-8").read()
    except OSError:
        return ""


def load_thesis_rows(deck):
    """motion-thesis.md's per-slide table → {slide number: {point, recipe, order}}, its columns
    found by the header row (`| # | Point | Recipe | Order |`; a hand-written table may name
    other columns: only these three are read)."""
    p = os.path.join(deck, "motion-thesis.md")
    out, cols = {}, None
    if not os.path.isfile(p):
        return out
    for line in open(p, encoding="utf-8").read().splitlines():
        if not line.strip().startswith("|"):
            cols = None if not line.strip() else cols
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "#":
            cols = {c.lower(): k for k, c in enumerate(cells)}
        elif cols and re.fullmatch(r"\d+", cells[0]):
            get = lambda name: cells[cols[name]] if name in cols and cols[name] < len(cells) else None
            out[int(cells[0])] = {"point": get("point"), "recipe": (get("recipe") or "").strip("`").lower() or None,
                                  "order": get("order")}
    return out


def load_briefs(deck):
    """{slide number: {field: value}} from narrative-outline.md (Visual, Emphasis, Structure)."""
    p = os.path.join(deck, "narrative-outline.md")
    if not os.path.isfile(p):
        return {}
    _, briefs, _ = split_outline(open(p, encoding="utf-8").read())
    out = {}
    for n, lines in briefs.items():
        f = {}
        for line in lines[1:]:
            m = re.match(r"^\s*(Visual|Emphasis|Structure|Motion|Carry|Join)\s*:\s*(.+)$", line)
            if m and m.group(1) in CUT_FIELDS and outgoing(m.group(2)):
                continue                # the outgoing half of the next cut's join or carry (1.16.0): said on the slide it opens
            if m and m.group(1) not in f:
                f[m.group(1)] = m.group(2).strip()
        out[n] = f
    return out


# ---------------------------------------------------------------- per slide

def span(b):
    """How long a beat lasts, as the choreographer counts it (apply_scene)."""
    eff = b.get("effect")
    if eff == "travel":
        if b.get("along") and not b.get("token"):
            return 0.25 + float(b.get("dur") or 0.8) + 0.5
        n = len(b["waypoints"]) if isinstance(b.get("waypoints"), list) else 1
        leg, dwell = float(b.get("leg", 0.55)), float(b.get("dwell", 0.3))
        if b.get("legS"):           # (H4) the hops choreograph measured: a dwell after every stop that is not `via`
            via = {int(x) for x in b.get("via") or []}
            core = sum(b["legS"]) + dwell * sum(1 for k in range(n) if k not in via)
            return core if b.get("token") else 0.4 + core + 0.4
        if b.get("token"):
            n = max(n, len(b["along"]) if isinstance(b.get("along"), list) else (1 if b.get("along") else 0))
            return n * (leg + dwell) + leg
        return 0.4 + n * (leg + dwell) + 0.4
    n = b.get("n") or (len(b["sel"]) if isinstance(b.get("sel"), list) else 1)
    return float(b.get("dur") or 0.0) + float(b.get("stagger") or 0.0) * max(0, n - 1)


def _sels(v):
    return [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]


def _parts(v):
    """Every selector a beat names, a comma list split into its parts."""
    return [y.strip() for x in _sels(v) for y in re.split(r",(?![^()\[\]]*[)\]])", x) if y.strip()]


def settle_end(b, easing=None):
    """When a beat looks at rest: its last item's start plus the share of its length its ease
    needs to cover 95 % of the change (SETTLE); the whole span for effects that run to the end.
    `easing` is the slide's (motion.json `easing`: in, move), what the runtime plays a beat
    with no ease of its own with."""
    easing = easing or {}
    ease = b.get("ease") or easing.get("move" if b.get("effect") in STROKES else "in")
    if b.get("effect") in SETTLE_WHOLE or ease not in SETTLE:
        return b["at"] + span(b)
    n = b.get("n") or (len(b["sel"]) if isinstance(b.get("sel"), list) else 1)
    lead = float(b.get("stagger") or 0.0) * max(0, n - 1)
    return b["at"] + lead + float(b.get("dur") or 0.0) * SETTLE[ease]


def related(a, b):
    """Two positional paths name the same element or one holds the other."""
    return a == b or a.startswith(b + " >") or b.startswith(a + " >")


def point_beat(spec, scene):
    beats = spec.get("beats") or []
    by_id = {b.get("id"): b for b in beats}
    if scene and scene.get("point") in by_id:
        return by_id[scene["point"]], "scene point"
    emph = [b for b in beats if b.get("role") == "emphasis"]
    if emph:
        return emph[-1], "scene emphasis"
    target = (spec.get("emphasis") or {}).get("sel")
    if target:
        hits = [b for b in beats if any(related(s, target) for s in _sels(b.get("sel")))]
        body = [b for b in hits if b.get("role") not in TITLE_ROLES]
        # a beat that brings only the target (or what is inside it) is the point; a group beat
        # that also brings its neighbours is the setup the point stands in
        within = [b for b in body if _sels(b.get("sel")) and
                  all(s == target or s.startswith(target + " >") for s in _sels(b.get("sel")))]
        if within:
            return min(within, key=lambda b: b["at"]), "emphasis"
        if body:
            return max(body, key=lambda b: b["at"]), "emphasis"
        if hits and not spec.get("scene"):
            return max(hits, key=lambda b: b["at"]), "emphasis (title)"
    if spec.get("scene"):
        own = [b for b in beats if b.get("role") not in TITLE_ROLES]
        meant = [b for b in own if b.get("effect") in MEANING]
        pool = meant or own
        if pool:
            return max(pool, key=lambda b: b["at"]), "scene last"
    return None, None


def decor_beats(spec):
    """The ids of beats that do not cut a hold (2026-12-19: a kept top bar landing at 0.89 s cut the
    hold before a point at 0.98 s to 0.09 s). Two kinds, both already named by the choreographer:
      kept chrome  `carry.same` (same role, box and words as on the slide before: the viewer lands
                   it at once, it never left the screen) and an element carried across the cut
                   (`carry.move`: landed with the carry, never built);
      kept decor   on a directed slide, an auto beat the scene kept (not the title tier, not a
                   scene beat, not the emphasis) that holds no words and encodes nothing — a bar,
                   a rule, a panel. (The pack's decor proper — logo, footer, washes — is `never`
                   and has no beat at all.)"""
    carry = spec.get("carry") or {}
    out = set(carry.get("same") or [])
    moved = [p for mv in carry.get("move") or [] for p in _sels(mv.get("sel"))]
    for b in spec.get("beats") or []:
        if moved and any(related(s, m) for s in _sels(b.get("sel")) for m in moved):
            out.add(b.get("id"))
        elif (spec.get("scene") and b.get("role") not in TITLE_ROLES | {"scene", "emphasis"}
              and not b.get("text") and b.get("effect") not in MEANING):
            out.add(b.get("id"))
    return out


def hold_before(spec, point):
    """Stillness before the phrase that lands the point: beats whose times overlap in a chain
    form one phrase (a row of three, a box that draws while its label fades); the hold is the
    gap between the end of the phrase before and the start of the point's phrase. Decor beats
    (decor_beats: kept chrome, kept decor) are not phrases: they never shorten the hold."""
    decor = decor_beats(spec)
    easing = spec.get("easing") or {}
    beats = sorted((b for b in spec.get("beats") or []
                    if b is point or (b.get("role") != "emphasis" and b.get("id") not in decor)),
                   key=lambda b: b["at"])
    phrases, cur = [], None          # [start, end, holds-point, seen at rest]
    for b in beats:
        s, e = b["at"], b["at"] + span(b)
        if cur and s < cur[1] - 1e-6:
            cur[1] = max(cur[1], e)
            cur[2] = cur[2] or b is point
            cur[3] = max(cur[3], settle_end(b, easing))
        else:
            cur = [s, e, b is point, settle_end(b, easing)]
            phrases.append(cur)
    for k, ph in enumerate(phrases):
        if ph[2]:
            return round(ph[0] - phrases[k - 1][3], 3) if k else None
    return None


def _words(text):
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in STOP}


def _sel_words(sels):
    """The words an author's selector names a thing by: its attribute values and ids
    (`[data-ring='lower']` → lower), never the positional paths motion.json resolves them to."""
    out = set()
    for s in _parts(sels):
        for v in re.findall(r"=\s*['\"]?([^'\"\]]+)", s):
            out |= _words(v.replace("-", " ").replace("_", " "))
        for v in re.findall(r"#([A-Za-z][\w-]*)", s):
            out |= _words(v.replace("-", " ").replace("_", " "))
    return out


def order_faults(i, spec, scene, brief, row, point):
    """The order rules of the story recipes (motion.md § Story recipes) a frame-reading critic
    catches and the last-beat test misses; each fault is one sentence. Read from the plan's times
    (motion.json) and the director's own selectors (director.json, by beat id).

      comparison  the benchmark series lands before the subject series starts: two series in one
                  trace beat, or a second trace that starts before the first has landed, draws
                  them together (the recipe: the benchmark traces alone → hold → ours peels away)
      reveal      what the point reveals is not on screen before it: a beat before the point whose
                  selector or id names a word of the point (the thesis row's Point, else the
                  brief's Emphasis) that the point's own selector does not (the drop to the lower
                  ring, with `[data-ring='lower']` drawn first)
    """
    if i == 0 or not point or not spec.get("scene"):
        return []
    beats = spec.get("beats") or []
    body = [b for b in beats if b.get("role") not in TITLE_ROLES and b.get("role") != "emphasis"]
    own = {b.get("id"): b for b in (scene or {}).get("beats") or [] if isinstance(b, dict)}
    recipe = ((scene or {}).get("recipe") or (row or {}).get("recipe") or "").lower()
    brief = brief or {}
    out = []
    p_at = point["at"]
    # comparison
    bench = re.search(r"\bbenchmark\b", brief.get("Visual", "") + " " + brief.get("Emphasis", ""), re.I)
    if recipe == "comparison" or (not recipe and bench):
        series = sorted((b for b in body if b is not point and b.get("effect") == "trace"
                         and b["at"] < p_at - 1e-6), key=lambda b: b["at"])
        both = [b for b in series if len(_parts((own.get(b.get("id")) or b).get("sel"))) >= 2]
        if both:
            out.append(f"comparison: `{both[0].get('id')}` traces {len(_parts((own.get(both[0].get('id')) or both[0]).get('sel')))} "
                       f"series in one beat at {both[0]['at']:.2f} s — the benchmark must land alone before ours starts")
        elif len(series) >= 2:
            first = series[0]
            lands = first["at"] + span(first)
            early = [b for b in series[1:] if b["at"] < lands - 0.05]
            if early:
                out.append(f"comparison: `{early[0].get('id')}` starts at {early[0]['at']:.2f} s, before the benchmark "
                           f"`{first.get('id')}` lands at {lands:.2f} s")
    # reveal: what the point arrives at — the words after its last `to` / `into` / `onto`, up to
    # the clause's end, its head noun dropped when it has modifiers: the modifier is what sets the
    # thing apart from its siblings ("the drop to the lower ring" → lower: the upper ring is a ring too)
    said_text = (row or {}).get("point") or brief.get("Emphasis", "")
    dest = re.findall(r"\b(?:to|into|onto)\s+([^,;:.—–()]+)", said_text, re.I)
    seq = [w for w in re.findall(r"[a-z]{4,}", dest[-1].lower()) if w not in STOP] if dest else []
    said = set(seq[:-1] if len(seq) > 1 else seq)
    mine = _sel_words((own.get(point.get("id")) or {}).get("sel")) | _words(point.get("id"))
    named = said - mine
    if named:
        for b in sorted(body, key=lambda b: b["at"]):
            if b is point or b["at"] >= p_at - 1e-6 or b.get("id") not in own:
                continue
            hit = (_sel_words(own[b["id"]].get("sel")) | _words(b.get("id"))) & named
            if hit:
                out.append(f"reveal: `{b['id']}` ({', '.join(sorted(hit))}) is on screen at {b['at']:.2f} s, "
                           f"before `{point.get('id')}` reveals it at {p_at:.2f} s")
                break
    # (fill — "a scene whose brief says things fill must fill them" — is not scored: the one case
    #  the critic caught, Z-07, never says fill in its brief or thesis (its pips exist only in the
    #  markup), and the one place the words say it, Y-03's "the area fills", the critic passed with
    #  a fading area: words alone cannot tell a fill that tells from one that does not.)
    return out


def score_slide(i, spec, scene, brief, row=None):
    beats = spec.get("beats") or []
    body = [b for b in beats if b.get("role") not in TITLE_ROLES and b.get("role") != "emphasis"]
    meant = [b for b in body if b.get("effect") in MEANING]
    meaning = round(len(meant) / len(body), 2) if body else 0.0
    point, how = point_beat(spec, scene)
    title_point = bool(point) and point.get("role") in TITLE_ROLES
    has_point = bool(point) and not title_point
    hold = hold_before(spec, point) if has_point else None
    cover = i == 0
    if spec.get("scene"):
        order = "scene" + (f":{scene['recipe']}" if scene and scene.get("recipe") else "")
    elif has_point and point["at"] >= max(b["at"] for b in body or [point]) - 1e-6:
        order = "last"
    else:
        order = "-"
    stages = len({round(b["at"], 2) for b in body})
    told_by = meaning >= MEANING_MIN or (has_point and point.get("effect") in MEANING) or \
        (order.startswith("scene") and stages >= 3)
    held = cover or (hold is not None and hold >= HOLD_MIN - HOLD_TOL)
    tells = has_point and order != "-" and held and told_by
    faults = order_faults(i, spec, scene, brief, row, point) if has_point else []
    visual = (brief or {}).get("Visual", "")
    kind = visual.split()[0].strip("(,;").lower() if visual else ""
    point_fades = has_point and kind not in ("", "none", "text") and point.get("effect") not in MEANING
    verdict = ("ORDER" if faults else "FADES" if point_fades else "TELLS") if tells else None
    tells = tells and not faults and not point_fades
    return {
        "file": spec.get("file"),
        "directed": bool(spec.get("scene")),
        "scene": spec.get("scene"),
        "recipe": (scene or {}).get("recipe"),
        "beats": len(beats),
        "meaning": meaning,
        "point": (point or {}).get("id"),
        "point_from": how,
        "point_effect": (point or {}).get("effect"),
        "has_point": has_point,
        "hold_s": hold,
        "order": order,
        "entrance_s": round((spec.get("total_ms") or 0) / 1000.0, 2),
        "axis": "/".join(x for x in ((spec.get("axis") or {}).get("axis"), (spec.get("axis") or {}).get("dir")) if x) or None,
        "cut_in": spec.get("transition_in"),
        "carried_in": bool(((spec.get("carry") or {}).get("move"))),
        "visual": visual.split()[0].strip("(,;") if visual else None,
        "tells": tells,
        "verdict": verdict,
        "order_faults": faults,
        "point_fades": point_fades,
    }


# ---------------------------------------------------------------- joins

def _subject(b):
    if not b:
        return None
    return {"id": b.get("id"), "role": b.get("role"), "effect": b.get("effect"), "text": (b.get("text") or "")[:60] or None}


def last_subject(spec, scene):
    point, _ = point_beat(spec, scene)
    if point and point.get("role") not in TITLE_ROLES:
        return point
    body = [b for b in spec.get("beats") or [] if not _title_tier(b)]
    return max(body or spec.get("beats") or [None], key=lambda b: (b["at"] + span(b)) if b else 0)


def _title_tier(b):
    """A beat of the title tier: the auto plan's roles, or a scene beat the director named so."""
    return b.get("role") in TITLE_ROLES or (b.get("role") == "scene" and b.get("id") in TITLE_ROLES)


def first_subject(spec):
    body = [b for b in spec.get("beats") or [] if not _title_tier(b) and b.get("role") != "emphasis"]
    return min(body or spec.get("beats") or [None], key=lambda b: b["at"] if b else 0)


def first_subjects(spec, within=JOIN_FIRST_S):
    """Every body beat that sets off within `within` s of the first one: the subject B opens on."""
    body = [b for b in spec.get("beats") or [] if not _title_tier(b) and b.get("role") != "emphasis"]
    if not body:
        return []
    t0 = min(float(b.get("at") or 0) for b in body)
    return [b for b in body if float(b.get("at") or 0) <= t0 + within + 1e-9]


def _on(beat, sel):
    """Does the beat bring the marked element (it, a part of it, or what holds it)?"""
    return bool(beat) and isinstance(sel, str) and any(related(s, sel) for s in _sels(beat.get("sel")))


def marked_join(a_spec, b_spec, la):
    """(2026-12-19) A subject join the slides mark (`data-join` on both, choreograph's spec["join"]):
    {"id", "ends_a", "opens_b"} — whether A's last subject brings A's mark and one of B's first
    subjects brings B's — or None when the two slides share no join mark."""
    ja = {j.get("id"): j.get("sel") for j in a_spec.get("join") or [] if isinstance(j, dict)}
    jb = {j.get("id"): j.get("sel") for j in b_spec.get("join") or [] if isinstance(j, dict)}
    shared = sorted(set(ja) & set(jb))
    if not shared:
        return None
    i = shared[0]
    return {"id": i, "ends_a": _on(la, ja[i]), "opens_b": any(_on(b, jb[i]) for b in first_subjects(b_spec))}


def _norm(t):
    return re.sub(r"\s+", " ", (t or "").strip().lower())


def join_of(a_spec, b_spec, a_scene, b_scene, frame=FRAME):
    """The join on the cut from slide A to slide B (see the module doc)."""
    la, fb = last_subject(a_spec, a_scene), first_subject(b_spec)
    carry = b_spec.get("carry") or {}
    moves = carry.get("move") or []
    moves = moves if isinstance(moves, list) else [moves]
    row = {"last_a": _subject(la), "first_b": _subject(fb), "carried": None, "share": None, "big_enough": None}
    if carry.get("from") == a_spec.get("file") and moves:
        mv = moves[0]
        row["carried"] = mv.get("id")
        row["join"] = "carried"
        size = mv.get("size")
        if isinstance(size, (list, tuple)) and len(size) == 2:
            row["share"] = round(max(float(size[0]) / frame[0], float(size[1]) / frame[1]), 3)
            row["big_enough"] = row["share"] >= JOIN_MIN - 1e-9
        return row
    mj = marked_join(a_spec, b_spec, la)
    if mj:
        row["join_mark"] = mj
    ta, tb = _norm((la or {}).get("text")), _norm((fb or {}).get("text"))
    if mj and mj["ends_a"] and mj["opens_b"]:
        row["join"] = "subject"
    elif ta and tb and (ta in tb or tb in ta):
        row["join"] = "subject"
    elif carry.get("from") == a_spec.get("file") and carry.get("same"):
        row["join"] = "kept"
    else:
        row["join"] = "none"
    return row


# ---------------------------------------------------------------- per deck

def score(deck):
    deck = os.path.abspath(deck)
    plan = load_json(os.path.join(deck, "motion", "motion.json"))
    if not isinstance(plan, dict) or not isinstance(plan.get("slides"), list):
        raise FileNotFoundError(f"{deck}: no motion/motion.json (run choreograph.py first)")
    director = load_director(deck)
    briefs = load_briefs(deck)
    thesis = load_thesis(deck)
    rows = load_thesis_rows(deck)
    slides = [score_slide(i, s, director.get(s.get("file")), briefs.get(i + 1), rows.get(i + 1))
              for i, s in enumerate(plan["slides"])]

    transitions = plan.get("transitions") or {}
    names = [s["file"] for s in slides]
    cuts = []
    for k, name in enumerate(names[1:], start=1):
        kind, d = parse_cut(transitions.get(name) or slides[k]["cut_in"] or "")
        cuts.append({"into": name, "cut": transitions.get(name) or slides[k]["cut_in"], "dir": d,
                     "bookend": k == len(names) - 1})
    inner = [c for c in cuts if not c["bookend"]]
    moving = [c for c in inner if c["dir"]]
    want = thesis.get("cut_dir")
    if moving:
        counts = {d: sum(1 for c in moving if c["dir"] == d) for d in DIRS}
        ref = want or max(counts, key=counts.get)
        consistency = round(counts.get(ref, 0) / len(moving), 2)
    else:
        ref, consistency = want, None
    axes = (plan.get("axes") or {}).get("counts") or {}
    if not axes:
        for s in slides:
            if s["axis"]:
                axes[s["axis"]] = axes.get(s["axis"], 0) + 1
    n_axes = sum(axes.values())
    carries = sum(1 for s in slides if s["carried_in"])
    specs = plan["slides"]
    joins = []
    for k in range(1, len(specs)):
        j = join_of(specs[k - 1], specs[k], director.get(specs[k - 1].get("file")), director.get(specs[k].get("file")))
        planned = (briefs.get(k + 1) or {}).get("Join")
        if planned and re.match(r"^\W*(none|no|n/a)\b", planned.strip().lower()):
            planned = None
        joins.append(dict({"cut": f"{k}→{k + 1}", "from": specs[k - 1].get("file"), "into": specs[k].get("file"), "planned": planned}, **j))
    point_slides = [s for s in slides if s["has_point"]]
    deck_out = {
        "deck": deck,
        "slides": len(slides),
        "directed": sum(1 for s in slides if s["directed"]),
        "with_point": len(point_slides),
        "held": sum(1 for s in point_slides[1 if slides and slides[0]["has_point"] else 0:]
                    if s["hold_s"] is not None and s["hold_s"] >= HOLD_MIN - HOLD_TOL),
        "carries": carries,
        "carry_reason": thesis.get("carry_none_reason"),
        "cuts_moving": len(moving),
        "cuts_still": len(inner) - len(moving),
        "cut_dir": ref,
        "cut_consistency": consistency,
        "close_cut": cuts[-1]["cut"] if cuts else None,
        "axes": axes,
        "axis_spread": len(axes),
        "axis_dominant_share": round(max(axes.values()) / n_axes, 2) if n_axes else None,
        "meaning_mean": round(sum(s["meaning"] for s in slides) / len(slides), 2) if slides else 0.0,
        "tells": sum(1 for s in slides if s["tells"]),
        "out_of_order": sum(1 for s in slides if s["verdict"] == "ORDER"),
        "point_fades": sum(1 for s in slides if s["verdict"] == "FADES"),
        "joined": sum(1 for j in joins if j["join"] != "none"),
        "joins_small": sum(1 for j in joins if j["big_enough"] is False),
        "joins_planned": sum(1 for j in joins if j.get("planned") or j["join"] == "carried"),
        "thesis": thesis,
        "thesis_carry": thesis_carry_check(deck, plan, thesis) if thesis["present"] else {"pairs": [], "echo": None},
        "bookends": bookend_check(plan),
    }
    return {"deck": deck_out, "slides": slides, "cuts": cuts, "joins": joins}


def findings(result):
    """The lines a reviewer acts on: points with no hold, no carry and no reason, cuts that
    move against the thesis. Advice, never a gate."""
    d, out = result["deck"], []
    th = d["thesis"]
    if not th["present"]:
        out.append("no motion-thesis.md: the deck has no stated motion idea")
    late = [s["file"] for s in result["slides"][1:] if s["has_point"]
            and (s["hold_s"] is None or s["hold_s"] < HOLD_MIN - HOLD_TOL)]
    if late:
        out.append(f"{len(late)} slide(s) with a point and no {HOLD_MIN:.1f} s hold before it: " + ", ".join(late))
    for s in result["slides"]:
        for f in s.get("order_faults") or []:
            out.append(f"{s['file']} out of order — {f}")
        if s.get("verdict") == "FADES":
            out.append(f"{s['file']} point only appears — its brief asks for a {s['visual']} and `{s['point']}` lands by "
                       f"`{s['point_effect']}`: tell it (draw, grow, trace, count, travel, solidify …)")
    if d["carries"] == 0 and not th.get("carry_reason") and not th.get("carry_none_reason"):
        out.append("no carried element and no stated reason (motion-thesis.md `Carry: none — <reason>`)")
    tc = d.get("thesis_carry") or {}
    why = {"refused": "both slides are marked and choreograph.py refused the pair (its --summary says why)",
           "one side": "only one of the two slides has the data-carry mark",
           "not marked": "neither slide has a data-carry mark: the designer never built the pair",
           "not adjacent": "the two slides are not neighbours: a carry crosses one cut",
           "unreadable": "the line names no two slides (write `NN-a.html → NN-b.html: the thing`)"}
    for row in tc.get("pairs") or []:
        if row["state"] != "carried":
            out.append(f"thesis carry not carried — `{row['line'][:60]}`: {why[row['state']]}")
    if th["present"] and not th.get("carry_none") and 0 < len(th.get("carries") or []) < 2:
        out.append("the thesis names one carried pair: name at least two, or say why no second fits (`Carry: none — <reason>` for the rest)")
    if th["present"] and not th.get("echo") and not th.get("echo_none"):
        out.append("the thesis names no echo of the cover on the close (`Echo: <the element>` or `Echo: none — <reason>`)")
    elif tc.get("echo") == "missing":
        out.append(f"thesis echo not built — `{th['echo'][:60]}`: the cover and the close share no data-echo mark and no line of the same words")
    be = d.get("bookends") or {}
    if be.get("state") == "cover only":
        out.append(f"bookends: the cover's imagery lives ({', '.join(be['cover'])}) and the close does not return to it — "
                   f"mark the cover's motif on {be['close_file']} with the same data-echo id (it takes the cover's motion)")
    elif be.get("state") == "unlinked":
        out.append(f"bookends: the cover ({', '.join(be['cover'])}) and the close ({', '.join(be['close'])}) both live, on no shared motif — "
                   "the close echoes the cover when its moving element carries the cover's data-echo id")
    elif be.get("state") == "close only":
        out.append(f"bookends: the close lives ({', '.join(be['close'])}) and the cover is still — the cover opens the world the close returns to")
    if d["cut_consistency"] is not None and d["cut_consistency"] < 1.0:
        against = [c["into"] for c in result["cuts"] if not c["bookend"] and c["dir"] and c["dir"] != d["cut_dir"]]
        out.append(f"cuts that move against {d['cut_dir']}: " + ", ".join(against))
    joins = result.get("joins") or []
    # (cuts that join nothing are counted on the DECK line — `joined N/M` — and judged by the
    #  motion critic's Joins row; a deck that says `Carry: none` may join by subject alone)
    # (2026-12-19) a subject join the brief plans (`Join:` on the arriving slide's brief): marked on both
    # slides with one data-join id, A ends on it and B opens on it
    for j in joins:
        if j["join"] != "none" or not j.get("planned"):
            continue
        mj = j.get("join_mark")
        if not mj:
            out.append(f"join {j['cut']} planned (`{j['planned'][:50]}`) and not marked: the same data-join id on the subject on both slides")
        else:
            miss = [x for x, ok in ((f"{j['from']} does not end on it (its last subject is `{(j['last_a'] or {}).get('id')}`)", mj["ends_a"]),
                                    (f"{j['into']} does not open on it (its first subject is `{(j['first_b'] or {}).get('id')}`)", mj["opens_b"])) if not ok]
            out.append(f"join {j['cut']} `{mj['id']}` marked and not played: " + "; ".join(miss))
    small = [f"{j['cut']} `{j['carried']}` {j['share']:.2f}" for j in joins if j["big_enough"] is False]
    if small:
        out.append(f"carried element under ⅙ of the frame (hard to follow across the cut): " + ", ".join(small))
    return out


def text_report(result):
    d = result["deck"]
    lines = [f"STORY — {os.path.basename(d['deck'])} · {d['tells']}/{d['slides']} slides tell their point"]
    lines.append(f"{'slide':<28} {'dir':>3} {'mean':>5} {'hold':>6} {'order':<18} {'in':>5}  point")
    for s in result["slides"]:
        hold = "-" if s["hold_s"] is None else f"{s['hold_s']:.2f}"
        lines.append(f"{s['file'][:28]:<28} {'S' if s['directed'] else '-':>3} {s['meaning']:>5.2f} {hold:>6} "
                     f"{s['order'][:18]:<18} {s['entrance_s']:>5.2f}  {(s['verdict'] + ' ') if s.get('verdict') else ''}{s['point'] or '-'}"
                     f"{' (' + s['point_from'] + ')' if s['point_from'] else ''}")
    for j in result.get("joins") or []:
        size = "" if j["share"] is None else f" {j['share']:.2f} of frame{'' if j['big_enough'] else ' (< 1/6)'}"
        sub = lambda x: (x or {}).get("text") or (x or {}).get("id") or "-"
        mk = (j.get("join_mark") or {}).get("id")
        lines.append(f"JOIN {j['cut']:<6} {j['join']:<8}{(' `' + j['carried'] + '`') if j['carried'] else ''}{(' `' + mk + '`') if mk and not j['carried'] else ''}{size}"
                     f"  ·  last of A: {sub(j['last_a'])[:30]}  ·  first of B: {sub(j['first_b'])[:30]}")
    th = d["thesis"]
    cons = "-" if d["cut_consistency"] is None else f"{d['cut_consistency']:.2f}"
    lines.append(f"DECK directed {d['directed']}/{d['slides']} · held {d['held']} · carries {d['carries']} · "
                 f"cuts moving {d['cuts_moving']} still {d['cuts_still']} · direction {d['cut_dir'] or '-'} {cons} · "
                 f"close {d['close_cut'] or '-'} · axes {d['axis_spread']} (dominant {d['axis_dominant_share']}) · "
                 f"meaning {d['meaning_mean']:.2f} · joined {d['joined']}/{max(0, d['slides'] - 1)} (planned {d['joins_planned']})")
    lines.append("THESIS " + ("absent" if not th["present"] else
                 f"motif {th['motif'] or '-'} · cut {th['cut'] or '-'} · carry "
                 + (f"none ({th['carry_none_reason'] or 'no reason'})" if th["carry_none"] else str(len(th["carries"])))
                 + (f" · parts {th['parts'][:60]}" if th.get("parts") else "")))
    be = d.get("bookends")
    if be:
        lines.append(f"BOOKENDS {be['state']}" + (f" `{'`, `'.join(be['motif'])}`" if be["motif"] else "")
                     + f" · cover {', '.join(be['cover']) or 'still'} · close {', '.join(be['close']) or 'still'}")
    for f in findings(result):
        lines.append(f"  - {f}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("deck")
    ap.add_argument("--json", action="store_true", help="print JSON instead of the table")
    ap.add_argument("--out", help="also write the JSON here")
    args = ap.parse_args(argv)
    try:
        r = score(args.deck)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    r["findings"] = findings(r)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(r, f, indent=2, ensure_ascii=False)
    print(json.dumps(r, indent=2, ensure_ascii=False) if args.json else text_report(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
