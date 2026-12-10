#!/usr/bin/env python3
"""
Hero stills and image-filled titles — the two cover/divider elements whose text sits on a picture.

HERO STILL (`[data-hero-still]`): one pre-rendered image (a photograph, a 3D render, a poster
frame) filling a title or divider slide, with room left for the headline in a DECLARED
text-safe rectangle (`[data-text-safe]`, the element's own box). FAILs:
  * the still is not embedded (anything but a `data:` URI 404s in the review harness and
    the export, see deck-designer.md), or its decoded bytes exceed the cap — pack
    `heroStill.maxBytes`, default 400 000 (the heaviest template any pack ships today is
    831 KB, the house pack's inline-SVG map; one still at the cap, ≈ 535 KB as base64, keeps
    a hero slide under it);
  * no text-safe rectangle is declared, or the headline (every h1/h2, and the slide's
    largest text) leaves it;
  * the headline's contrast against the pixels ACTUALLY under its glyphs (text hidden, the
    rectangle screenshotted — check_gradient's sampling) is below 3:1 (large text) or 4.5:1.

PROGRESSIVE EDGE BLUR (`[data-edge-blur]`): a photo fading into the text area through stepped
backdrop-blur layers. Stacked blurs compound (sqrt of the summed squares); over the 10 px defocus
cap is a FAIL. The layers' count, radii and area are reported as its paint cost (`edge_blur`).

IMAGE-FILLED TITLE (`[data-ink-fallback]`): headline glyphs that act as a window onto an image
or a token gradient (`background-clip: text`). The fallback is the element's own `color`, a
solid pack ink: it is what pptx-export writes (the run stays editable text, never a picture)
and what a renderer without clip-text shows. FAILs:
  * the element is not clip-text, or its `color` is transparent (no fallback);
  * the slide is not a cover, divider or closing (pack `templateRoles`, else the template's
    name) — a window onto a picture is a title-card device, not a content-slide habit;
  * the glyphs are smaller than 48 px on a 1920 canvas (a window needs a wide stroke);
  * the solid-ink fallback, judged against the pixels under the glyphs (the fill hidden), is
    below the WCAG threshold — the PPTX shows exactly that pair.

Reported by render_checks.py (`hero` in the JSON, counted into the verdict) and standalone:
    check_hero.py FILE...
"""
import base64
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from charts_still import still_charts  # noqa: E402
from check_gradient import _lum, _ratio  # noqa: E402  (one luminance and ratio for every sampler)

DEFAULT_MAX_BYTES = 400_000
ROLE_RE = re.compile(r"cover|title|divider|section|closing|close|hero|opener", re.I)

COLLECT_JS = r"""
() => {
  const slide = document.getElementById('slide'); if (!slide) return {error: 'no #slide element'};
  const R = r => ({x: r.left, y: r.top, w: r.width, h: r.height});
  const glyphBox = el => {     // the union of the element's text line boxes
    const rg = document.createRange(); rg.selectNodeContents(el);
    const rs = [...rg.getClientRects()].filter(r => r.width > 1 && r.height > 1);
    if (!rs.length) return R(el.getBoundingClientRect());
    const x0 = Math.min(...rs.map(r => r.left)), y0 = Math.min(...rs.map(r => r.top));
    return {x: x0, y: y0, w: Math.max(...rs.map(r => r.right)) - x0, h: Math.max(...rs.map(r => r.bottom)) - y0};
  };
  const stills = [...slide.querySelectorAll('[data-hero-still]')].map(el => {
    const cs = getComputedStyle(el);
    const src = el.tagName === 'IMG' ? (el.currentSrc || el.src || '') : ((/url\(["']?(.*?)["']?\)\s*$/.exec(cs.backgroundImage) || [])[1] || '');
    return {box: R(el.getBoundingClientRect()), src: src.slice(0, 64), len: src.length,
            b64: src.startsWith('data:') && src.indexOf(';base64,') > 0 ? src.slice(src.indexOf(';base64,') + 8) : null,
            data: src.startsWith('data:')};
  });
  const safes = [...slide.querySelectorAll('[data-text-safe]')].map(el => R(el.getBoundingClientRect()));
  // the headline: every h1/h2 plus the largest text on the slide
  let big = null, bigPx = 0;
  const texts = [...slide.querySelectorAll('*')].filter(e => !e.closest('svg') && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
  for (const e of texts) { const px = parseFloat(getComputedStyle(e).fontSize); if (px > bigPx && !e.closest('[data-decor-text="ok"]')) { big = e; bigPx = px; } }
  const heads = new Set([...slide.querySelectorAll('h1, h2')].filter(e => (e.textContent || '').trim()));
  if (big) heads.add(big);
  let k = 0;
  const headline = [...heads].map(e => { e.setAttribute('data-hero-probe', 'h' + k); const cs = getComputedStyle(e);
    return {id: 'h' + (k++), text: (e.textContent || '').trim().slice(0, 50), box: glyphBox(e), color: cs.color,
            fontSize: parseFloat(cs.fontSize), fontWeight: parseInt(cs.fontWeight, 10) || 400}; });
  const filled = [...slide.querySelectorAll('[data-ink-fallback]')].map(e => { e.setAttribute('data-hero-probe', 'f' + k); const cs = getComputedStyle(e);
    return {id: 'f' + (k++), text: (e.textContent || '').trim().slice(0, 50), box: glyphBox(e), color: cs.color,
            clip: (cs.webkitBackgroundClip || cs.backgroundClip) === 'text', fill: (cs.backgroundImage || '').slice(0, 40),
            fontSize: parseFloat(cs.fontSize), fontWeight: parseInt(cs.fontWeight, 10) || 400}; });
  const blurOf = e => { const cs = getComputedStyle(e); let px = 0;
    for (const f of [cs.backdropFilter || cs.webkitBackdropFilter || '', cs.filter || '']) { const m = /blur\(([\d.]+)px\)/.exec(f); if (m) px = Math.max(px, +m[1]); }
    return px; };
  const edges = [...slide.querySelectorAll('[data-edge-blur]')].map(el => { const r = el.getBoundingClientRect();
    return {radii: [el, ...el.querySelectorAll('*')].map(blurOf).filter(x => x > 0), area: Math.round(r.width * r.height)}; });
  return {stills, safes, headline, filled, edges, template: slide.getAttribute('data-template') || '', vw: innerWidth, vh: innerHeight};
}
"""

# hide one probed element's glyphs (colour AND a clip-text fill), or bring them back
HIDE_JS = r"""
([id, on]) => {
  const root = document.querySelector('[data-hero-probe="' + id + '"]'); if (!root) return;
  for (const el of [root, ...root.querySelectorAll('*')]) {
    if (on) { el.__h = [el.style.color, el.style.webkitTextFillColor, el.style.backgroundImage, el.style.textShadow];
              el.style.color = 'transparent'; el.style.webkitTextFillColor = 'transparent'; el.style.textShadow = 'none';
              if ((getComputedStyle(el).webkitBackgroundClip || '') === 'text') el.style.backgroundImage = 'none'; }
    else if (el.__h) { [el.style.color, el.style.webkitTextFillColor, el.style.backgroundImage, el.style.textShadow] = el.__h; delete el.__h; }
  }
}
"""
CLEAN_JS = "() => document.querySelectorAll('[data-hero-probe]').forEach(e => e.removeAttribute('data-hero-probe'))"


def _parse(c):
    m = re.match(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)", c or "")
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)), 1.0 if m.group(4) is None else float(m.group(4))) if m else None


def _inside(b, r, tol=2):
    return b["x"] >= r["x"] - tol and b["y"] >= r["y"] - tol and b["x"] + b["w"] <= r["x"] + r["w"] + tol and b["y"] + b["h"] <= r["y"] + r["h"] + tol


def _overlaps(a, b):
    return min(a["x"] + a["w"], b["x"] + b["w"]) > max(a["x"], b["x"]) and min(a["y"] + a["h"], b["y"] + b["h"]) > max(a["y"], b["y"])


def _sample(page, it, vw, vh):
    """Worst-case ratio of the item's colour against the pixels under its glyph box."""
    from PIL import Image
    b = it["box"]
    x, y = max(0, int(b["x"])), max(0, int(b["y"]))
    w, h = max(1, min(int(b["w"]), vw - x)), max(1, min(int(b["h"]), vh - y))
    page.evaluate(HIDE_JS, [it["id"], True])
    try:
        png = page.screenshot(clip={"x": x, "y": y, "width": w, "height": h})
    finally:
        page.evaluate(HIDE_JS, [it["id"], False])
    img = Image.open(io.BytesIO(png)).convert("RGB")
    step = max(1, int((img.width * img.height / 6000) ** 0.5))
    px = img.load()
    lums = [_lum(px[xx, yy]) for yy in range(0, img.height, step) for xx in range(0, img.width, step)]
    col = _parse(it["color"])
    tl = _lum(col[:3])
    return round(min(_ratio(tl, min(lums)), _ratio(tl, max(lums))), 2)


def _need(it):
    return 3.0 if it["fontSize"] >= 24 or (it["fontSize"] >= 18.66 and it["fontWeight"] >= 700) else 4.5


def title_role(ds, template):
    roles = ds.get("templateRoles") or {}
    for role in ("cover", "closing", "divider", "section"):
        v = roles.get(role)
        if template and (template == v or (isinstance(v, list) and template in v)):
            return True
    return bool(ROLE_RE.search(template or ""))


def analyze_page(page, ds):
    """(findings: list[str] | None on error, info: dict) on the loaded slide."""
    res = page.evaluate(COLLECT_JS)
    if res.get("error"):
        return None, {"error": res["error"]}
    if not res["stills"] and not res["filled"] and not res.get("edges"):
        page.evaluate(CLEAN_JS)
        return [], {}
    cw = float((ds.canvas or (1920, 1080))[0])
    cap = int(ds.get("heroStill.maxBytes", DEFAULT_MAX_BYTES) or DEFAULT_MAX_BYTES)
    findings, info = [], {"stills": [], "headline": [], "filled": [], "cap": cap}
    for s in res["stills"]:
        if not s["len"]:
            info["stills"].append({"empty": True})    # an unfilled slot (a template's ground): nothing to cap
            continue
        if not s["data"]:
            findings.append(f"hero still is not embedded ({s['src'][:40]!r}) — a path 404s in review and export; use a data: URI")
            continue
        n = len(s["b64"] or "") * 3 // 4 - (s["b64"] or "").count("=")
        info["stills"].append({"bytes": n})
        if n > cap:
            findings.append(f"hero still is {n:,} bytes — over the {cap:,}-byte cap (heroStill.maxBytes); re-encode (JPEG/WebP q80, ≤ canvas size)")
    if res["stills"]:
        if not res["safes"]:
            findings.append("hero still without a declared text-safe rectangle — wrap the headline in [data-text-safe]")
        for h in res["headline"]:
            if not any(_overlaps(h["box"], s["box"]) for s in res["stills"]):
                continue
            ok = any(_inside(h["box"], r) for r in res["safes"])
            ratio = _sample(page, h, res["vw"], res["vh"])
            need = _need(h)
            info["headline"].append({"text": h["text"], "inside": ok, "ratio": ratio, "need": need})
            if res["safes"] and not ok:
                findings.append(f"headline “{h['text'][:40]}” leaves the text-safe rectangle (glyphs at {int(h['box']['x'])},{int(h['box']['y'])} {int(h['box']['w'])}×{int(h['box']['h'])})")
            if ratio < need - 0.005:
                findings.append(f"headline “{h['text'][:40]}” over the still: worst {ratio}:1 against the pixels under it (need {need}:1)")
    for e in res.get("edges") or []:
        # stacked backdrop blurs compound like Gaussians: the edge's total radius is sqrt(sum r^2)
        total = round(sum(r * r for r in e["radii"]) ** 0.5, 2)
        info.setdefault("edge_blur", []).append({"layers": len(e["radii"]), "radii": e["radii"], "total_px": total, "area_px": e["area"]})
        if total > 10.0 + 1e-6:
            findings.append(f"progressive edge blur compounds to {total} px (layers {e['radii']}) — over the 10 px defocus cap")
    for f in res["filled"]:
        col = _parse(f["color"])
        rec = {"text": f["text"], "clip": f["clip"], "fontSize": f["fontSize"]}
        if not f["clip"]:
            findings.append(f"[data-ink-fallback] “{f['text'][:40]}” is not image-filled (no background-clip:text) — drop the attribute or the fill")
        if not col or col[3] < 0.99:
            findings.append(f"image-filled title “{f['text'][:40]}” has no solid ink fallback (its color is {f['color']}) — set the pack ink class")
            info["filled"].append(rec)
            continue
        if not title_role(ds, res["template"]):
            findings.append(f"image-filled title on {res['template'] or 'this slide'} — only cover, divider and closing slides carry one")
        if f["fontSize"] < 48 * cw / 1920.0 - 0.01:
            findings.append(f"image-filled title “{f['text'][:40]}” at {f['fontSize']:.0f} px — a window onto a picture needs ≥ {48 * cw / 1920.0:.0f} px glyphs")
        ratio = _sample(page, f, res["vw"], res["vh"])
        need = _need(f)
        rec.update(ratio=ratio, need=need)
        info["filled"].append(rec)
        if ratio < need - 0.005:
            findings.append(f"image-filled title “{f['text'][:40]}”: its ink fallback (what PPTX shows) is {ratio}:1 against the ground (need {need}:1)")
    page.evaluate(CLEAN_JS)
    return findings, info


def main():
    from playwright.sync_api import sync_playwright
    from ds_config import load
    ds = load()
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    if not files:
        sys.exit("usage: check_hero.py FILE...")
    cw, ch = ds.canvas
    total = 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": cw, "height": ch})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        for f in files:
            page.goto("file://" + os.path.abspath(f), wait_until="networkidle")
            page.evaluate("document.fonts.ready || Promise.resolve()")
            page.wait_for_timeout(400)
            fs, info = analyze_page(page, ds)
            fs = fs if fs is not None else [f"error: {info.get('error')}"]
            total += len(fs)
            print(f"{os.path.basename(f)}: {len(fs)} finding(s)  {info}")
            for x in fs:
                print("  FAIL  " + x)
        b.close()
    print(f"{total} finding(s) [{ds.name}]")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
