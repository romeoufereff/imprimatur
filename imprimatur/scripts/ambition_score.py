#!/usr/bin/env python3
"""
ambition_score.py — is a slide designed, or is it its template with the words changed?

Every check in the pipeline asks whether a slide is *correct*: on brand, legible, inside the canvas,
the claim the brief asked for. None asked whether it was *designed*. On 2026-12-19 a real 11-slide
deck on the house pack passed every check and every critic with a first pass that was each plan
template filled with text, and the owner rejected it on sight. The rebuild that rescued it (one art
direction for the whole deck, every slide redrawn against it) is the calibration here: its first
pass must FAIL this script and its final version must PASS.

Per slide, measured from the HTML and one render (Chromium, frozen, the static end state):

  bespoke ink   the share of the slide's ink that is drawn for this slide: an <svg>, <canvas> or
                painted box (background or border) whose structure is not in the template the plan
                named. Ink = pixels that change when the element is hidden (differential renders:
                the slide, the slide without its bespoke drawing, the slide with its HTML text
                transparent, the slide's background alone). Text and the template's own boxes,
                rules, washes, logo and footer are the rest of the ink.
  template      structural similarity to that template file: multiset Jaccard of the elements'
                tag + class signatures (HTML only; an <svg> counts as one element), 1.0 = the same
                DOM with other words in it.
  device        for a slide with little bespoke ink (a text slide): does it carry a visual device —
                a drawn element (bespoke ink ≥ DEVICE_INK of the canvas), a type treatment larger
                than anything its template sets (≥ LARGE_TYPE_RATIO × the template's largest
                type), or a data mark (a <canvas> or a chart the template does not have)?

A slide is a BARE TEMPLATE when it is close to its template (template ≥ BARE_SIMILARITY) AND its
bespoke ink is under BARE_INK AND it has no device. The deck FAILs when more than a third of its
slides are bare templates.

    ambition_score.py --deck-dir D [--json] [--files 03-x.html ...] [--record]

Exit 0 PASS, 1 FAIL, 2 the script could not run (no slides, no pack, no browser).
`--record` writes the result into deck-state.json → gates.ambition (with the hash of the slide files),
which `imprimatur check deck` does itself.

Calibration (house pack, 2026-12-19, the rejected first pass vs the owner-approved rebuild of the
same 11-slide deck, same templates): see the CHANGELOG line and test_ambition_score.py.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")

BARE_SIMILARITY = 0.50   # template containment at or above which a slide is "close to its template"
BARE_INK = 0.12          # bespoke share of ink under which a slide is "not drawn for itself"
DEVICE_INK = 0.012       # bespoke ink as a share of the canvas that counts as a drawn device
LARGE_TYPE_RATIO = 1.15  # largest type on the slide vs the largest type its template sets …
LARGE_TYPE_CANVAS = 0.11 # … and at least this share of the canvas height (119 px on 1080)
SVG_MATCH = 0.70         # weighted Jaccard of descendant tag counts at which an svg IS the template's
BOX_MATCH = 0.60         # class-set Jaccard at which a painted box is the template's box, one class changed
PIXEL_TOL = 24          # max channel difference still counted as "the same pixel"
DECK_SHARE = 1 / 3       # more than this share of bare-template slides fails the deck


# ── structure, from the HTML (no browser) ────────────────────────────────────────────────────
class _Sig(HTMLParser):
    """Element signatures inside #slide: tag + sorted classes (svg descendants folded into the svg)."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
            "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sigs, self.svgs = Counter(), []
        self.stack, self.in_slide, self.svg_depth, self.cur_svg = [], 0, 0, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if not self.in_slide and a.get("id") == "slide":
            self.in_slide = 1
            self.stack.append(tag)
            return
        if not self.in_slide:
            return
        if self.svg_depth:
            self.cur_svg[tag] += 1
            if tag not in self.VOID:
                self.svg_depth += 1
            return
        if tag in ("script", "style"):
            pass
        cls = " ".join(sorted((a.get("class") or "").split()))
        self.sigs[f"{tag}.{cls}"] += 1
        if tag == "svg":
            self.cur_svg = Counter()
            self.svg_depth = 1
            return
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if self.svg_depth:
            self.cur_svg[tag] += 1
            return
        self.handle_starttag(tag, attrs)
        if self.in_slide and tag not in self.VOID and tag != "svg" and self.stack:
            self.stack.pop()

    def handle_endtag(self, tag):
        if not self.in_slide:
            return
        if self.svg_depth:
            self.svg_depth -= 1
            if self.svg_depth == 0:
                self.svgs.append(self.cur_svg)
                self.cur_svg = None
            return
        if self.stack:
            self.stack.pop()
            if not self.stack:
                self.in_slide = 0


def structure(path):
    p = _Sig()
    with open(path, encoding="utf-8", errors="replace") as f:
        p.feed(f.read())
    return {"sigs": p.sigs, "svgs": p.svgs}


def containment(slide, template):
    """The share of the slide's elements whose signature the template has (each template element
    excuses one): 1.0 = every element of the slide was copied from its template, whatever slots
    were deleted; a rebuilt slide scores low."""
    n = sum(slide.values())
    return sum(min(c, template[k]) for k, c in slide.items()) / n if n else 1.0


def multiset_jaccard(a, b):
    keys = set(a) | set(b)
    inter = sum(min(a[k], b[k]) for k in keys)
    union = sum(max(a[k], b[k]) for k in keys)
    return inter / union if union else 1.0


def svg_is_template(hist, template_svgs):
    return any(multiset_jaccard(hist, t) >= SVG_MATCH for t in template_svgs)


def _classes(sig):
    return set(sig.partition(".")[2].split())


def _take(left, sig, exact=False):
    """Excuse one element of the slide by a template element still unused: the same signature, or
    (a painted box) the same tag with most of its classes (BOX_MATCH) — a template panel with one
    colour or size class changed is still the template's panel, not a drawing of this slide's."""
    if left[sig] > 0:
        left[sig] -= 1
        return True
    if exact:
        return False
    tag, mine = sig.partition(".")[0], _classes(sig)
    best, best_j = None, 0.0
    for k, c in left.items():
        if c <= 0 or k.partition(".")[0] != tag:
            continue
        theirs = _classes(k)
        u = mine | theirs
        j = len(mine & theirs) / len(u) if u else 1.0
        if j > best_j:
            best, best_j = k, j
    if best is not None and best_j >= BOX_MATCH:
        left[best] -= 1
        return True
    return False


def template_of(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        m = re.search(r'data-template="([^"]+)"', f.read())
    return m.group(1) if m else None


# ── the render ───────────────────────────────────────────────────────────────────────────────
# Marks every drawing unit in #slide with data-amb (an index) and returns, per unit, what the
# Python side needs to decide whether it is the template's: kind, signature, svg tag histogram.
UNITS_JS = r"""
() => {
  const root = document.getElementById('slide') || document.body;
  const units = [];
  const sig = el => el.tagName.toLowerCase() + '.' + [...el.classList].sort().join(' ');
  const hist = el => { const h = {}; for (const c of el.querySelectorAll('*')) { const t = c.tagName.toLowerCase(); h[t] = (h[t] || 0) + 1; } return h; };
  const painted = el => {
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') return false;
    const bg = cs.backgroundColor, bgi = cs.backgroundImage;
    const hasBg = (bg && !/rgba\(0, 0, 0, 0\)|transparent/.test(bg)) || (bgi && bgi !== 'none');
    const bw = ['Top','Right','Bottom','Left'].some(s => parseFloat(cs['border' + s + 'Width']) > 0 && !/rgba\(0, 0, 0, 0\)/.test(cs['border' + s + 'Color']));
    return hasBg || bw;
  };
  let i = 0;
  for (const el of root.querySelectorAll('*')) {
    const t = el.tagName.toLowerCase();
    if (el.closest('svg') && t !== 'svg') continue;
    if (t === 'svg' && el.parentElement && el.parentElement.closest('svg')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    let kind = null;
    if (t === 'svg') kind = 'svg';
    else if (t === 'canvas') kind = 'canvas';
    else if (t === 'img') kind = 'img';
    else if (painted(el)) kind = 'box';
    if (!kind) continue;
    el.setAttribute('data-amb', String(i));
    units.push({i, kind, sig: sig(el), hist: kind === 'svg' ? hist(el) : null,
                area: r.width * r.height});
    i++;
  }
  // the largest type size set on visible text, and whether the slide draws a chart at run time
  let maxType = 0;
  for (const el of root.querySelectorAll('*')) {
    if (el.closest('svg')) continue;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) continue;
    maxType = Math.max(maxType, parseFloat(cs.fontSize) || 0);
  }
  for (const t of root.querySelectorAll('svg text')) {
    const fs = parseFloat(getComputedStyle(t).fontSize) || 0;
    maxType = Math.max(maxType, fs);
  }
  return {units, maxType};
}
"""

HIDE_JS = r"""
([mode, ids]) => {
  let st = document.getElementById('amb-hide');
  if (!st) { st = document.createElement('style'); st.id = 'amb-hide'; document.head.appendChild(st); }
  const sel = ids.map(i => `[data-amb="${i}"]`);
  let css = '';
  if (mode === 'bespoke' && ids.length) {
    css = sel.map(s => `${s}:is(svg,canvas,img){visibility:hidden!important}`).join('\n') + '\n' +
          sel.map(s => `${s}:not(svg,canvas,img){background:transparent!important;background-image:none!important;border-color:transparent!important;box-shadow:none!important;outline-color:transparent!important}`).join('\n');
  } else if (mode === 'text') {
    css = `#slide *:not(svg):not(svg *){color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important;text-decoration-color:transparent!important}`;
  } else if (mode === 'bare') {
    css = `#slide *{visibility:hidden!important}`;
  }
  st.textContent = css;
  return new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))));
}
"""


def _ink(a, b):
    import numpy as np
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    return d > PIXEL_TOL


def _shot(page, target):
    import io
    import numpy as np
    from PIL import Image
    png = target.screenshot() if target is not None else page.screenshot()
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


def measure_template(page, path):
    """The template as rendered: its drawing units (what a slide's units are matched against —
    rendered, so what a script of the template draws at run time, a chart's canvas, counts as the
    template's) and its largest type (what a 'larger treatment' is measured against)."""
    from page_ready import goto_ready
    from render_checks import FREEZE_CSS, FREEZE_JS
    goto_ready(page, "file://" + path)
    page.evaluate(FREEZE_JS, FREEZE_CSS)
    info = page.evaluate(UNITS_JS)
    parsed = structure(path)
    sigs = Counter(u["sig"] for u in info["units"] if u["kind"] != "svg") | parsed["sigs"]
    svgs = [Counter(u["hist"] or {}) for u in info["units"] if u["kind"] == "svg"] + parsed["svgs"]
    return {"sigs": sigs, "svgs": svgs, "max_type": info["maxType"]}


def measure_slide(page, path, tmpl):
    from page_ready import goto_ready
    from render_checks import FREEZE_CSS, FREEZE_JS
    goto_ready(page, "file://" + path)
    page.evaluate(FREEZE_JS, FREEZE_CSS)
    info = page.evaluate(UNITS_JS)
    target = page.locator("#slide")
    target = target.first if target.count() else None
    tsigs = tmpl["sigs"] if tmpl else Counter()
    tsvgs = tmpl["svgs"] if tmpl else []
    tmpl_max_type = tmpl["max_type"] if tmpl else 0
    bespoke, chart = [], False
    left = Counter(tsigs)            # each template signature excuses one element of the slide
    for u in info["units"]:
        if u["kind"] == "svg":
            mine = not svg_is_template(Counter(u["hist"] or {}), tsvgs)
        else:
            mine = not _take(left, u["sig"], exact=u["kind"] != "box")
        if mine:
            bespoke.append(u["i"])
            if u["kind"] == "canvas":
                chart = True
    full = _shot(page, target)
    page.evaluate(HIDE_JS, ["bespoke", bespoke])
    no_bespoke = _shot(page, target)
    page.evaluate(HIDE_JS, ["text", []])
    no_text = _shot(page, target)
    page.evaluate(HIDE_JS, ["bare", []])
    bare = _shot(page, target)
    page.evaluate(HIDE_JS, ["none", []])
    total_px = full.shape[0] * full.shape[1]
    ink_all = _ink(full, bare)
    ink_b = _ink(full, no_bespoke)
    ink_t = _ink(full, no_text) & ~ink_b
    n_all = int(ink_all.sum()) or 1
    return {
        "units": len(info["units"]), "bespoke_units": len(bespoke),
        "ink": round(int(ink_all.sum()) / total_px, 4),
        "bespoke_ink": round(int(ink_b.sum()) / n_all, 3),
        "text_ink": round(int(ink_t.sum()) / n_all, 3),
        "bespoke_canvas": round(int(ink_b.sum()) / total_px, 4),
        "max_type": round(info["maxType"], 1), "template_max_type": round(tmpl_max_type or 0, 1),
        "chart": chart, "canvas_h": full.shape[0],
    }


# ── the verdict ──────────────────────────────────────────────────────────────────────────────
LABELS = ("bespoke", "device", "plain", "bare template")


def classify(m):
    """→ (label, device or None).
      bespoke        its own drawing is ≥ BARE_INK of its ink
      device         little drawing of its own, but a visual device (a drawn element, a type
                     treatment larger than its template sets, a data mark)
      plain          little drawing, no device, its structure rebuilt (a text slide; a WARN)
      bare template  little drawing, no device, its structure the template's: the FAIL count"""
    device = None
    if m["bespoke_canvas"] >= DEVICE_INK:
        device = "drawn element"
    elif m["chart"]:
        device = "data mark"
    elif m["max_type"] >= max(LARGE_TYPE_RATIO * (m["template_max_type"] or 0), LARGE_TYPE_CANVAS * m["canvas_h"]):
        device = f"large type ({m['max_type']:.0f}px vs the template's {m['template_max_type']:.0f}px)"
    if m["bespoke_ink"] >= BARE_INK:
        return "bespoke", device
    if device:
        return "device", device
    if m["similarity"] >= BARE_SIMILARITY:
        return "bare template", None
    return "plain", None


def finding_text(m):
    return (f"bare template: {m['similarity']:.2f} of its elements are {m['template']}'s, "
            f"{m['bespoke_ink']:.2f} of its ink is its own drawing, no visual device")


def apply_waivers(deck, rows):
    """The owner's waivers of a bare-template slide (waivers.json, check `ambition.bare`, target a
    piece of the finding text, e.g. "bare template"): the slide stays listed, WAIVED, and stops
    counting toward the deck's FAIL."""
    import waivers
    try:
        import ds_config
        ds = ds_config.load(deck_dir=deck)
    except (Exception, SystemExit):  # noqa: BLE001 — no pack: the defaults hold
        ds = None
    found = [{"check": "ambition.bare", "slide": r["file"], "text": finding_text(r), "severity": "FAIL",
              "gating": True} for r in rows if r["label"] == "bare template"]
    if not found:
        return None
    rep = waivers.apply(deck, ds, found, family="ambition")
    waived = {f["slide"]: f.get("waiver") for f in found if f.get("waived")}
    for r in rows:
        if r["file"] in waived:
            r["waived"] = waived[r["file"]]
    return rep


def deck_slides(deck, files=None):
    on_disk = sorted(f for f in os.listdir(deck) if SLIDE_RE.match(f))
    try:
        with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
            state = json.load(f) or {}
        known = {s.get("file"): s for s in state.get("slides", []) or [] if s.get("file")}
    except (OSError, ValueError):
        known = {}
    names = sorted(set(known) & set(on_disk)) if known else on_disk
    if files:
        want = {os.path.basename(f) for f in files}
        names = [n for n in names if n in want]
    return names, known


def score(deck, files=None):
    from ds_config import load
    deck = os.path.abspath(deck)
    ds = load(deck_dir=deck)
    names, known = deck_slides(deck, files)
    if not names:
        raise RuntimeError(f"no slides in {deck}")
    from playwright.sync_api import sync_playwright
    from charts_still import still_charts
    cw, ch = ds.canvas
    rows, tcache = [], {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": cw, "height": ch})
        still_charts(page)
        for name in names:
            path = os.path.join(deck, name)
            stem = (known.get(name) or {}).get("template") or template_of(path)
            tpath = os.path.join(ds.templates_dir, f"{stem}.html") if stem else None
            if tpath and not os.path.isfile(tpath):
                tpath = None
            if tpath and stem not in tcache:
                tcache[stem] = (structure(tpath), measure_template(page, tpath))
            tstruct, tmpl = tcache.get(stem, (None, None))
            sim = containment(structure(path)["sigs"], tstruct["sigs"]) if tstruct else 0.0
            m = measure_slide(page, path, tmpl)
            m.update({"file": name, "template": stem if tpath else None, "similarity": round(sim, 3)})
            m["label"], m["device"] = classify(m)
            if not tpath:
                m["note"] = f"template {stem!r} not in the pack: similarity not measured" if stem else "no template named"
            rows.append(m)
        browser.close()
    wrep = apply_waivers(deck, rows) if not files else None
    bare = [r["file"] for r in rows if r["label"] == "bare template" and not r.get("waived")]
    plain = [r["file"] for r in rows if r["label"] == "plain"]
    ok = len(bare) <= DECK_SHARE * len(rows)
    warnings = []
    if len(bare) + len(plain) > len(rows) / 2:
        warnings.append(f"{len(bare) + len(plain)} of {len(rows)} slides carry no drawing of their own and no "
                        f"visual device (plain: {', '.join(plain) or 'none'}): a text slide wants a device — "
                        "a drawn element, a type treatment, a data mark")
    out = {"deck": deck, "pass": ok, "slides": rows, "bare": bare, "plain": plain, "n": len(rows),
           "limit": f"at most {int(DECK_SHARE * len(rows))} of {len(rows)} may be bare templates",
           "warnings": warnings}
    if wrep and (wrep.get("applied") or wrep.get("ignored") or wrep.get("stale")):
        import waivers
        out["waivers"] = waivers.format_report(wrep)
    return out


def fail_message(r):
    return (f"{len(r['bare'])} of {r['n']} slides are their template with the words changed "
            f"({', '.join(r['bare'])}); {r['limit']}. Rebuild them against art-direction.md (the deck's "
            "motif and each slide's concept): a template is a starting grid, not the slide.")


def print_report(r):
    print(f"AMBITION — {r['deck']}")
    print(f"  {'slide':<30} {'template':<34} {'tmpl':>5} {'bespoke':>8} {'text':>6}  verdict")
    for s in r["slides"]:
        dev = f"  [{s['device']}]" if s.get("device") else ""
        wv = "  WAIVED" if s.get("waived") else ""
        print(f"  {s['file']:<30} {str(s['template'])[:34]:<34} {s['similarity']:>5.2f} "
              f"{s['bespoke_ink']:>8.2f} {s['text_ink']:>6.2f}  {s['label']}{dev}{wv}")
    for line in r.get("waivers") or []:
        print(line)
    print(f"  bare templates: {len(r['bare'])} of {r['n']} ({r['limit']})")
    for w in r.get("warnings") or []:
        print(f"  WARN {w}")
    if r["pass"]:
        print("AMBITION: PASS")
    else:
        print("AMBITION: FAIL — " + fail_message(r))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--files", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--record", action="store_true", help="record gates.ambition in deck-state.json")
    a = ap.parse_args(argv)
    try:
        r = score(a.deck_dir, a.files)
    except Exception as e:  # noqa: BLE001
        print(f"ambition_score: could not run: {e}", file=sys.stderr)
        return 2
    if a.record and not a.files:
        import gates
        gates.record_pass(r["deck"], "ambition", r["pass"], bare=r["bare"])
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
    else:
        print_report(r)
    return 0 if r["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
