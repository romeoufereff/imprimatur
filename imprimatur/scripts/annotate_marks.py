#!/usr/bin/env python3
"""
Hand-drawn annotation marks, drawn ONCE into the slide (improvements H12, 2026-12-18).

    annotate_marks.py --deck-dir D [--files 03-x.html …] [--check]

A pack that opts in (`motion.annotation: "drawn"` in its design-system.json) may underline, ring
or bracket ONE word on a slide the way a pen would: the designer marks the word

    <span data-annotate="underline">twice</span>          (underline | circle | bracket)

and this script writes the mark into the slide itself, as the last child of #slide:

    <svg data-mark="03-x-1" data-mark-for="0" data-mark-kind="underline" aria-hidden="true" …>
      <defs><mask id="imprimatur-mark-03-x-1" …><path data-mark-spine d="…" stroke="white" …/></mask></defs>
      <path data-mark-ink d="…" fill="<the pack's accent>" mask="url(#imprimatur-mark-03-x-1)"/>
    </svg>

  * The mark is a FILLED, tapered outline (thin at both ends, full in the middle) round a centre
    line with a slight wobble — the pressure of a pen. Its wobble comes from a seed fixed by the
    slide, the mark's place on it, its kind and the word: the same slide gives the same mark, byte
    for byte, on every run; nothing is ever random, and the runtime never redraws it.
  * It is in the static DOM: the PDF, the PPTX, the single-file export and QA show the finished
    mark. With motion on, choreograph.py plans a `trace` on its ink after the line that holds the
    word has landed (MARK_GAP_S), over MARK_S: the runtime draws the mask's centre line, which
    uncovers the outline from its first point to its last (motion.js, the `trace` case).
  * Its colour is the pack's `accent` role, never a colour of its own.
  * Limits (anidoodle's rule for a drawn underline): ONE word, on ONE line; at most MARK_MAX marks
    in a deck (in deck order: a third is refused by name and not drawn).
  * A pack without the opt-in keeps the clean stroke: nothing is drawn, and the run says so.

Re-running replaces the marks this script wrote (by their `data-mark`), so a slide edited after
the marks were drawn gets marks that fit it again. `--check` writes nothing and exits 1 when a
slide's marks are not the ones this run would write (or a refusal stands).
"""
import argparse
import glob
import json
import math
import os
import re
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

MARK_KINDS = ("underline", "circle", "bracket")
MARK_MAX = 2              # marks per deck
MARK_S = 0.3              # the reveal: how long the pen takes (choreograph.py)
MARK_GAP_S = 0.1          # … after the line that holds the word has landed
PACK_KEY, PACK_VALUES = "annotation", ("drawn", "clean")
ANNOTATE_RE = re.compile(r"""<[a-zA-Z][^>]*\bdata-annotate\s*=\s*["']([^"']*)["']""")
MARK_BLOCK_RE = re.compile(r"""\n?<svg data-mark="[^"]*"[\s\S]*?</svg>\n?""")
SLIDE_OPEN_RE = re.compile(r"""<div\b[^>]*\bid\s*=\s*["']slide["'][^>]*>""")


# ── geometry (pure) ───────────────────────────────────────────────────────────────────────────
class Rng:
    """A small fixed linear congruential generator: the same seed, the same numbers, on any Python."""
    def __init__(self, seed):
        self.s = int(seed) % 2147483648 or 1

    def next(self):
        self.s = (1103515245 * self.s + 12345) % 2147483648
        return self.s / 2147483648.0


def seed_of(file, k, kind, word):
    return zlib.crc32(f"{os.path.basename(file)}|{k}|{kind}|{word}".encode("utf-8"))


def _spine(kind, box, n):
    """The centre line of a mark round a word box {x, y, w, h} (slide px): [(x, y)] n points."""
    x0, y0, w, h = box["x"], box["y"], box["w"], box["h"]
    pts = []
    if kind == "underline":
        a, b = (x0 - 0.04 * w - 4, y0 + h * 0.98), (x0 + w * 1.04 + 4, y0 + h * 0.93)
        c = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 0.06 * h)
        for i in range(n):
            t = i / (n - 1)
            pts.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]))
    elif kind == "circle":
        cx, cy, rx, ry = x0 + w / 2, y0 + h / 2, w / 2 + 0.22 * h + 10, h / 2 + 0.12 * h + 8
        a0, sweep = math.radians(200), math.radians(-390)          # round once and a little past the start, as a hand does
        for i in range(n):
            t = i / (n - 1)
            a = a0 + sweep * t
            pts.append((cx + rx * math.cos(a) * (1 + 0.03 * t), cy + ry * math.sin(a) * (1 + 0.03 * t)))
    else:   # bracket: a square bracket under the word, ends turned up
        lo, l, r = y0 + h + 0.12 * h, x0 - 6, x0 + w + 6
        up = lo - 0.22 * h
        legs = [(l, up), (l, lo), (r, lo), (r, up)]
        segs = [math.dist(legs[i], legs[i + 1]) for i in range(3)]
        tot = sum(segs)
        for i in range(n):
            d, j = tot * i / (n - 1), 0
            while j < 2 and d > segs[j]:
                d -= segs[j]
                j += 1
            f = d / segs[j] if segs[j] else 0
            pts.append((legs[j][0] + (legs[j + 1][0] - legs[j][0]) * f, legs[j][1] + (legs[j + 1][1] - legs[j][1]) * f))
    return pts


def mark_geometry(kind, box, font_px, seed):
    """→ {"spine": [(x, y)], "outline": [(x, y)], "width": W, "bbox": [x, y, w, h]} in slide px.
    The outline is the spine offset either side by half a tapered width, plus a seeded wobble."""
    if kind not in MARK_KINDS:
        raise ValueError(f"unknown mark kind {kind!r}: {' | '.join(MARK_KINDS)}")
    n = 48 if kind == "circle" else 32
    rng = Rng(seed)
    f1, f2 = 1.4 + rng.next(), 3.0 + 2 * rng.next()
    p1, p2 = 2 * math.pi * rng.next(), 2 * math.pi * rng.next()
    amp = max(0.8, min(2.2, font_px * 0.03))
    W = max(4.0, min(10.0, font_px * 0.11))
    base = _spine(kind, box, n)
    spine, left, right = [], [], []
    for i, (x, y) in enumerate(base):
        s = i / (n - 1)
        a, b = base[max(0, i - 1)], base[min(n - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        wob = amp * (0.6 * math.sin(2 * math.pi * f1 * s + p1) + 0.4 * math.sin(2 * math.pi * f2 * s + p2))
        px, py = x + nx * wob, y + ny * wob
        half = W / 2 * (0.22 + 0.78 * math.sin(math.pi * s) ** 0.6)     # thin at both ends: the pressure of a pen
        spine.append((px, py))
        left.append((px + nx * half, py + ny * half))
        right.append((px - nx * half, py - ny * half))
    outline = left + right[::-1]
    xs, ys = [p[0] for p in outline + spine], [p[1] for p in outline + spine]
    pad = W
    return {"spine": spine, "outline": outline, "width": W,
            "bbox": [min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad]}


def _d(pts, ox, oy, close=False):
    f = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
    s = "M" + " L".join(f"{f(x - ox)} {f(y - oy)}" for x, y in pts)
    return s + ("Z" if close else "")


def mark_svg(mark_id, k, kind, geo, color):
    """The mark as markup: an absolutely positioned <svg> in slide px, its ink masked by its spine."""
    x, y, w, h = geo["bbox"]
    mid = "imprimatur-mark-" + re.sub(r"[^A-Za-z0-9_-]", "-", mark_id)
    sw = round(geo["width"] * 1.8 + 4, 1)
    return (f'<svg data-mark="{mark_id}" data-mark-for="{k}" data-mark-kind="{kind}" aria-hidden="true" width="{w:.1f}" height="{h:.1f}" '
            f'viewBox="0 0 {w:.1f} {h:.1f}" style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;overflow:visible;pointer-events:none">'
            f'<defs><mask id="{mid}" maskUnits="userSpaceOnUse" x="-20" y="-20" width="{w + 40:.1f}" height="{h + 40:.1f}">'
            f'<path data-mark-spine d="{_d(geo["spine"], x, y)}" fill="none" stroke="white" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>'
            f'</mask></defs><path data-mark-ink d="{_d(geo["outline"], x, y, True)}" fill="{color}" mask="url(#{mid})"/></svg>')


def slide_close(html):
    """Index of the `</div>` that closes #slide in raw markup (None when there is no #slide)."""
    m = SLIDE_OPEN_RE.search(html)
    if not m:
        return None
    depth, i = 1, m.end()
    tag = re.compile(r"<(/?)div\b[^>]*?(/?)>", re.I)
    while depth:
        t = tag.search(html, i)
        if not t:
            return None
        if t.group(1):
            depth -= 1
        elif not t.group(2):
            depth += 1
        i = t.end()
        if not depth:
            return t.start()
    return None


def write_marks(html, svgs):
    """The slide with its old marks taken out and `svgs` put in as the last children of #slide."""
    html = MARK_BLOCK_RE.sub("", html)
    if not svgs:
        return html
    at = slide_close(html)
    if at is None:
        raise ValueError("no #slide element")
    return html[:at] + "\n" + "\n".join(svgs) + "\n" + html[at:]


# ── measuring (the browser) ───────────────────────────────────────────────────────────────────
MEASURE_JS = r"""
() => { const root = document.getElementById('slide'); if (!root) return [];
  const rb = root.getBoundingClientRect(), k = rb.width / (root.offsetWidth || 1920) || 1;
  return [...root.querySelectorAll('[data-annotate]')].map((el, i) => {
    const rg = document.createRange(); rg.selectNodeContents(el);
    const rs = [...rg.getClientRects()].filter(q => q.width > 1 && q.height > 1), r = el.getBoundingClientRect();
    const lines = new Set(rs.map(q => Math.round(q.top / 4))).size;
    const b = rs.length ? rs.reduce((a, q) => ({l: Math.min(a.l, q.left), t: Math.min(a.t, q.top), r: Math.max(a.r, q.right), b: Math.max(a.b, q.bottom)}), {l: 1e9, t: 1e9, r: -1e9, b: -1e9}) : {l: r.left, t: r.top, r: r.right, b: r.bottom};
    return { k: i, kind: el.getAttribute('data-annotate'), text: el.textContent.replace(/\s+/g, ' ').trim(), lines,
             box: { x: (b.l - rb.left) / k, y: (b.t - rb.top) / k, w: (b.r - b.l) / k, h: (b.b - b.t) / k }, fontPx: parseFloat(getComputedStyle(el).fontSize) || 32 };
  });
}
"""


def refusal(a):
    """Why one annotation cannot be drawn, or None."""
    if a["kind"] not in MARK_KINDS:
        return f"`data-annotate=\"{a['kind']}\"`: {' | '.join(MARK_KINDS)}"
    if not a["text"] or re.search(r"\s", a["text"]):
        return f"“{a['text'][:30]}” is not one word: a drawn mark marks ONE word"
    if a["lines"] != 1:
        return f"“{a['text'][:30]}” breaks over {a['lines']} lines: a drawn mark marks a word on ONE line"
    return None


def deck_files(deck_dir):
    try:
        st = json.load(open(os.path.join(deck_dir, "deck-state.json"), encoding="utf-8"))
        out = [os.path.join(deck_dir, s["file"]) for s in st.get("slides") or [] if s.get("file")]
        if out:
            return [f for f in out if os.path.isfile(f)]
    except (OSError, ValueError, KeyError):
        pass
    return sorted(f for f in glob.glob(os.path.join(deck_dir, "*.html")) if re.match(r"\d", os.path.basename(f)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1] if __doc__ else None)
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--files", nargs="*", help="only these slides (the deck's limit still counts every slide)")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 when a slide's marks would change")
    a = ap.parse_args()
    from ds_config import load
    ds = load()
    mode = (ds.motion() or {}).get(PACK_KEY) if hasattr(ds, "motion") else None
    if mode not in (None,) + PACK_VALUES:
        print(f"pack {ds.name}: motion.{PACK_KEY} {mode!r} — {' | '.join(PACK_VALUES)}", file=sys.stderr)
        return 2
    files = deck_files(a.deck_dir)
    wanted = {os.path.basename(f) for f in a.files} if a.files else None
    if mode != "drawn":
        n = sum(len(ANNOTATE_RE.findall(open(f, encoding="utf-8").read())) for f in files)
        print(f"pack {ds.name} keeps the clean stroke (motion.{PACK_KEY} is not \"drawn\"): no mark drawn"
              + (f" — {n} data-annotate mark(s) left as they are" if n else ""))
        return 0
    color = ds.color("accent")
    if not color:
        print(f"pack {ds.name}: no `accent` role — a drawn mark has no colour of its own", file=sys.stderr)
        return 2
    from playwright.sync_api import sync_playwright
    from page_ready import goto_ready
    drawn, refused, changed = 0, [], []
    with sync_playwright() as p:
        br = p.chromium.launch()
        page = br.new_page(viewport={"width": ds.canvas[0], "height": ds.canvas[1]})
        for f in files:
            name, html = os.path.basename(f), open(f, encoding="utf-8").read()
            if not ANNOTATE_RE.search(html) and not MARK_BLOCK_RE.search(html):
                continue
            goto_ready(page, "file://" + os.path.abspath(f) + "?static=1")
            svgs = []
            for ann in page.evaluate(MEASURE_JS):
                why = refusal(ann)
                if not why and drawn >= MARK_MAX:
                    why = f"the deck already has {MARK_MAX} drawn marks (at most {MARK_MAX} a deck)"
                if why:
                    refused.append(f"{name}: annotation {ann['k'] + 1} not drawn — {why}")
                    continue
                drawn += 1
                mid = f"{os.path.splitext(name)[0]}-{ann['k'] + 1}"
                geo = mark_geometry(ann["kind"], ann["box"], ann["fontPx"], seed_of(name, ann["k"], ann["kind"], ann["text"]))
                svgs.append(mark_svg(mid, ann["k"], ann["kind"], geo, color))
            if wanted is not None and name not in wanted:
                continue
            new = write_marks(html, svgs)
            if new != html:
                changed.append(name)
                if not a.check:
                    open(f, "w", encoding="utf-8").write(new)
        br.close()
    for line in refused:
        print(line)
    verb = "would change" if a.check else "wrote"
    print(f"{drawn} drawn mark(s) in the deck (at most {MARK_MAX}); {verb} {len(changed)} slide(s)" + (f": {', '.join(changed)}" if changed else ""))
    return 1 if refused or (a.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
