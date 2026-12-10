#!/usr/bin/env python3
"""
probe_site.py — read a brand's live site and record what it actually renders, as forge
evidence.

The forge's fallback source when a brand deck is thin. It loads each URL in Chromium, walks
every visible element and reads COMPUTED styles — what the browser paints, not what a
stylesheet hopes for — and writes one evidence.json in the shape probe_brand.py writes, so
emit_pack.py takes it unchanged:

  colours       ranked by area (the Evidence class from probe_brand.py, same ΔE merge), each
                cluster with the roles it was seen in: text, background, border, accent
                (the fill or text of a link or button, when it is chromatic)
  type          the type ramp (size steps), plus type TRIPLES — size / line-height / weight —
                with their families, ranked by characters set in them
  fonts         families by frequency, and the @font-face rules the page actually LOADED
                (document.fonts, status per face)
  theme         :root / html custom properties: colour values become the declared colours
                clusters snap to; the h1 and body families become major / minor
  site          spacing, radii, shadows, gradients by frequency; the computed style of the
                anchor elements (primary button, h1-h3, body paragraph)
  missing       what a website cannot tell a slide system — logo usage rules, a slide grid,
                type floors at slide canvas size, chart colours — always listed, never guessed

Every colour cluster carries an evidence tag: `confirmed` (a computed style is a reading of
what the browser paints). Nothing here assigns roles — that is the forge's judgment, recorded
in decisions.json — and nothing here draws, traces or types a logo: a logo comes as a file
from the brand, or the pack ships without one and says so.

Usage:
    probe_site.py <url> [<url> ...] [--out evidence.json] [--viewport 1440x900]
                  [--max-elements 6000] [--delta-e 3.0] [--min-area 0.002]

A file path is accepted as well as a URL (tests use local fixtures). Each URL counts as one
"page", so a colour seen on three pages of the site ranks like one seen on three slides.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from probe_brand import Evidence, _hex, _srgb_to_lab  # noqa: E402

# What a website does not carry and a slide system needs. Listed on every run: the forge
# must ask for these or mark them as gaps, never fill them from the site.
MISSING = [
    {"item": "logo usage rules", "why": "a site shows a logo in its header; clear space, minimum size, "
     "colour variants and placement on a slide are rules a site never states"},
    {"item": "slide grid", "why": "a site is a scrolling column at a browser width; margins, columns and "
     "safe areas for a 16:9 canvas are not on it"},
    {"item": "type floors at slide canvas size", "why": "web sizes are set for reading at arm's length; "
     "the smallest legible size on a 1280x720 or 1920x1080 projected slide is a separate decision"},
    {"item": "chart colours", "why": "a categorical palette and its order are rarely on a marketing site; "
     "UI accents are not a chart palette"},
]

COLLECT_JS = r"""
(maxEls) => {
  const out = {els: [], vars: {}, faces: [], faceRules: [], anchors: {},
               doc: {w: document.documentElement.scrollWidth, h: document.documentElement.scrollHeight}};
  const root = getComputedStyle(document.documentElement);
  const probe = document.createElement('span');
  document.body.appendChild(probe);
  const resolveColor = (v) => {
    if (!v || !CSS.supports('color', v)) return null;
    probe.style.color = ''; probe.style.color = v;
    return getComputedStyle(probe).color;
  };
  for (const sheet of Array.from(document.styleSheets)) {
    let rules; try { rules = sheet.cssRules; } catch (e) { continue; }
    for (const r of Array.from(rules || [])) {
      if (r.type === 5) {  // @font-face
        out.faceRules.push({family: (r.style.getPropertyValue('font-family') || '').replace(/["']/g, '').trim(),
                            weight: r.style.getPropertyValue('font-weight') || '400',
                            src: (r.style.getPropertyValue('src') || '').slice(0, 300)});
        continue;
      }
      if (!r.selectorText || !/^(:root|html)\b/.test(r.selectorText.trim())) continue;
      for (const name of Array.from(r.style)) {
        if (!name.startsWith('--')) continue;
        const val = root.getPropertyValue(name).trim();
        out.vars[name] = {value: val.slice(0, 200), color: resolveColor(val)};
      }
    }
  }
  probe.remove();
  if (document.fonts) document.fonts.forEach(f => out.faces.push(
      {family: f.family.replace(/["']/g, ''), weight: f.weight, style: f.style, status: f.status}));
  const visible = (el, cs, r) => r.width > 0 && r.height > 0 && cs.display !== 'none' &&
      cs.visibility !== 'hidden' && parseFloat(cs.opacity) > 0.01;
  const ownText = (el) => Array.from(el.childNodes).filter(n => n.nodeType === 3)
      .map(n => n.textContent).join('').replace(/\s+/g, ' ').trim();
  const all = Array.from(document.querySelectorAll('body, body *')).slice(0, maxEls);
  const sy = window.scrollY, sx = window.scrollX;
  for (const el of all) {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (!visible(el, cs, r)) continue;
    const tag = el.tagName.toLowerCase();
    const interactive = tag === 'a' || tag === 'button' || el.getAttribute('role') === 'button' ||
        (tag === 'input' && /submit|button/.test(el.type || ''));
    out.els.push({
      tag, interactive, w: r.width, h: r.height,
      text: ownText(el).slice(0, 80), chars: ownText(el).length,
      color: cs.color, bg: cs.backgroundColor, bgImage: cs.backgroundImage,
      borders: ['Top', 'Right', 'Bottom', 'Left'].map(s => [parseFloat(cs['border' + s + 'Width']) || 0,
                                                       cs['border' + s + 'Color'], cs['border' + s + 'Style']]),
      fontSize: parseFloat(cs.fontSize), lineHeight: cs.lineHeight, weight: cs.fontWeight,
      family: cs.fontFamily, radius: cs.borderRadius, shadow: cs.boxShadow,
      spacing: [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft,
                cs.marginTop, cs.marginBottom, cs.rowGap, cs.columnGap],
    });
  }
  const pick = (el) => {
    if (!el) return null;
    const cs = getComputedStyle(el);
    return {selector: el.tagName.toLowerCase() + (el.className && typeof el.className === 'string'
              ? '.' + el.className.trim().split(/\s+/).slice(0, 3).join('.') : ''),
            text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60),
            color: cs.color, background: cs.backgroundColor, fontFamily: cs.fontFamily,
            fontSize: cs.fontSize, lineHeight: cs.lineHeight, fontWeight: cs.fontWeight,
            letterSpacing: cs.letterSpacing, textTransform: cs.textTransform,
            padding: cs.padding, borderRadius: cs.borderRadius, border: cs.border, boxShadow: cs.boxShadow};
  };
  const firstVisible = (sel, test) => Array.from(document.querySelectorAll(sel)).find(el => {
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    return visible(el, cs, r) && (!test || test(el, cs));
  });
  out.anchors.h1 = pick(firstVisible('h1'));
  out.anchors.h2 = pick(firstVisible('h2'));
  out.anchors.h3 = pick(firstVisible('h3'));
  out.anchors.body = pick(firstVisible('p', el => (el.textContent || '').trim().length > 40) || document.body);
  // primary button: the interactive element with an opaque fill whose fill is the most common
  // among such elements (a site's primary CTA repeats; a one-off promo button does not)
  const btns = Array.from(document.querySelectorAll('a, button, [role=button], input[type=submit]'))
      .filter(el => { const cs = getComputedStyle(el), r = el.getBoundingClientRect();
                      return visible(el, cs, r) && !/rgba\(0, 0, 0, 0\)|transparent/.test(cs.backgroundColor); });
  const freq = {};
  btns.forEach(el => { const k = getComputedStyle(el).backgroundColor; freq[k] = (freq[k] || 0) + 1; });
  const top = Object.entries(freq).sort((a, b) => b[1] - a[1])[0];
  out.anchors.primaryButton = top ? pick(btns.find(el => getComputedStyle(el).backgroundColor === top[0])) : null;
  out.anchors.primaryButtonCount = top ? top[1] : 0;
  return out;
}
"""

RGBA_RE = re.compile(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)")


def css_color(value):
    """(hex, alpha) from a computed rgb()/rgba() string, or (None, 0)."""
    if not value:
        return None, 0.0
    m = RGBA_RE.search(value)
    if not m:
        return None, 0.0
    a = m.group(4)
    alpha = 1.0 if a is None else (float(a[:-1]) / 100 if a.endswith("%") else float(a))
    return _hex(tuple(float(m.group(i)) for i in (1, 2, 3))), alpha


def chroma(hex_str):
    _, a, b = _srgb_to_lab(hex_str)
    return (a * a + b * b) ** 0.5


def parse_gradient(css):
    """A computed linear/radial-gradient as {kind, angle, stops:[{pos, hex}], css}."""
    m = re.match(r"\s*(repeating-)?(linear|radial|conic)-gradient\((.*)\)\s*$", css, re.S)
    if not m:
        return None
    body = m.group(3)
    angle = None
    am = re.match(r"\s*(-?[\d.]+)deg", body)
    if am:
        angle = float(am.group(1))
    elif re.match(r"\s*to ", body):
        angle = {"to top": 0, "to right": 90, "to bottom": 180, "to left": 270}.get(
            re.match(r"\s*(to [a-z]+)", body).group(1))
    stops = []
    for cm in RGBA_RE.finditer(body):
        hexv, alpha = css_color(cm.group(0))
        tail = body[cm.end():cm.end() + 12]
        pm = re.match(r"\s*([\d.]+)%", tail)
        stops.append({"pos": round(float(pm.group(1)) / 100, 3) if pm else None, "hex": hexv,
                      "alpha": round(alpha, 2)})
    if len(stops) < 2:
        return None
    return {"kind": m.group(2), "angle": angle, "stops": stops, "css": css[:240]}


def first_family(stack):
    return (stack or "").split(",")[0].strip().strip("'\"") or "?"


def px(v):
    try:
        return round(float(str(v).replace("px", "")), 1)
    except (TypeError, ValueError):
        return None


def probe(urls, viewport=(1440, 900), max_elements=6000, delta_e=3.0, min_area=0.002):
    from playwright.sync_api import sync_playwright
    ev = Evidence()
    triples = defaultdict(lambda: {"chars": 0, "families": Counter(), "samples": []})
    roles = {k: Counter() for k in ("text", "background", "border", "accent")}
    spacing, radii, shadows, grads = Counter(), Counter(), Counter(), []
    custom, faces, face_rules, anchors = {}, {}, [], {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
        for i, url in enumerate(urls, start=1):
            target = url if re.match(r"^[a-z]+://", url) else "file://" + os.path.abspath(url)
            page.goto(target, wait_until="networkidle")
            page.evaluate("document.fonts.ready || Promise.resolve()")
            page.wait_for_timeout(300)
            data = page.evaluate(COLLECT_JS, max_elements)
            doc_area = float(max(1, data["doc"]["w"]) * max(1, data["doc"]["h"]))
            for name, v in data["vars"].items():
                hexv, alpha = css_color(v.get("color"))
                custom[name] = {"value": v["value"], "hex": hexv if alpha > 0.5 else None}
            for f in data["faces"]:
                key = (f["family"], f["weight"], f["style"])
                if key not in faces or f["status"] == "loaded":
                    faces[key] = f["status"]
            face_rules += [r for r in data["faceRules"] if r not in face_rules]
            if i == 1:
                anchors = data["anchors"]
            for el in data["els"]:
                area = el["w"] * el["h"] / doc_area
                bg, a_bg = css_color(el["bg"])
                if bg and a_bg > 0.5:
                    ev.color(bg, area, "background", i)
                    roles["background"][bg] += area
                    if el["interactive"] and chroma(bg) >= 20:
                        ev.color(bg, area, "accent", i)
                        roles["accent"][bg] += 1
                if el["chars"]:
                    fg, a_fg = css_color(el["color"])
                    fs = el["fontSize"] or 0
                    if fg and a_fg > 0.5:
                        t_area = el["chars"] * fs * fs * 0.5 / doc_area
                        ev.color(fg, t_area, "text", i)
                        roles["text"][fg] += el["chars"]
                        if el["interactive"] and chroma(fg) >= 20:
                            ev.color(fg, t_area, "accent", i)
                            roles["accent"][fg] += 1
                    fam = first_family(el["family"])
                    w = str(el["weight"])
                    ev.text(fs, f"{fam} {w}" if w not in ("400", "normal") else fam, i, el["text"])
                    lh = el["lineHeight"]
                    lh_px = px(lh) if lh != "normal" else "normal"
                    t = triples[(round(fs, 1), lh_px, w)]
                    t["chars"] += el["chars"]
                    t["families"][fam] += el["chars"]
                    if len(t["samples"]) < 2 and el["text"]:
                        t["samples"].append(el["text"][:40])
                for bw, bc, bs in el["borders"]:
                    if bw >= 0.5 and bs not in ("none", "hidden"):
                        h, a = css_color(bc)
                        if h and a > 0.3:
                            ev.color(h, min(area, (el["w"] + el["h"]) * 2 * bw / doc_area), "border", i)
                            roles["border"][h] += 1
                for s in el["spacing"]:
                    v = px(s)
                    if v:
                        spacing[v] += 1
                if el["radius"] and el["radius"] not in ("0px",):
                    radii[el["radius"]] += 1
                if el["shadow"] and el["shadow"] != "none":
                    shadows[el["shadow"][:120]] += 1
                if el["bgImage"] and "gradient" in el["bgImage"]:
                    g = parse_gradient(el["bgImage"])
                    if g:
                        # stops are painted colours too (probe_brand.py records pptx gradient
                        # stops the same way), weighted by the share of the element each holds
                        for st in g["stops"]:
                            if st["hex"] and st["alpha"] > 0.5:
                                ev.color(st["hex"], area / len(g["stops"]), "gradient", i)
                        if g not in grads:
                            g["page"] = i
                            grads.append(g)
        browser.close()

    declared = {k: v["hex"] for k, v in custom.items() if v.get("hex")}
    colors, dropped = ev.cluster_colors(delta_e, min_area, snap_to=list(declared.values()))
    for c in colors:
        c["tag"] = "confirmed"
        c["tag_source"] = "computed style" + (" + :root custom property" if c["snapped_to_theme"] else "")
    h1, body = anchors.get("h1") or {}, anchors.get("body") or {}
    theme = {"colors": declared,
             "fonts": {k: first_family(v.get("fontFamily")) for k, v in (("major", h1), ("minor", body)) if v}}

    def top(counter, n=8):
        return [{"value": k, "count": round(v, 4) if isinstance(v, float) else v}
                for k, v in counter.most_common(n)]

    notes = [f"site probe: {len(urls)} page(s) at {viewport[0]}x{viewport[1]}; every colour, size and "
             f"family is a computed style (tag: confirmed)",
             f"{len(declared)} :root colour custom propert(ies) used as the declared set clusters snap to"
             if declared else "no :root colour custom properties — nothing declared to snap to"]
    if not [f for f, s in faces.items() if s == "loaded"]:
        notes.append("no web font reported as loaded — families below may be fallbacks, not the brand face")
    notes.append("a logo is never synthesised from a site: export the brand's own file, or ship the pack "
                 "without one and list it under prose.knownGaps")
    return {
        "source": {"path": urls[0] if len(urls) == 1 else urls, "kind": "site",
                   "observations": len(ev.colors), "viewport": list(viewport)},
        "theme": theme,
        "colors": colors,
        "dropped_as_noise": dropped,
        "roles_observed": {k: [{"hex": h, "weight": round(w, 4) if isinstance(w, float) else w}
                               for h, w in cnt.most_common(6)] for k, cnt in roles.items()},
        "type": ev.type_ramp(),
        "type_triples": sorted(
            [{"px": k[0], "lineHeight": k[1], "weight": k[2], "chars": v["chars"],
              "families": dict(v["families"].most_common(3)), "samples": v["samples"]}
             for k, v in triples.items()], key=lambda t: -t["chars"])[:24],
        "fonts": dict(sorted(ev.fonts.items(), key=lambda kv: -kv[1])[:20]),
        "font_faces": [{"family": k[0], "weight": k[1], "style": k[2], "status": s}
                       for k, s in sorted(faces.items())],
        "font_face_rules": face_rules[:40],
        "gradients": grads[:12],
        "site": {"custom_properties": custom, "spacing_px": top(spacing, 12), "radii": top(radii),
                 "shadows": top(shadows, 6), "anchors": anchors},
        "missing": MISSING,
        "notes": notes,
    }


def main():
    ap = argparse.ArgumentParser(description="Record what a brand's website actually renders.")
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--out", default="evidence.json")
    ap.add_argument("--viewport", default="1440x900")
    ap.add_argument("--max-elements", type=int, default=6000)
    ap.add_argument("--delta-e", type=float, default=3.0)
    ap.add_argument("--min-area", type=float, default=0.002)
    args = ap.parse_args()
    vw, vh = (int(x) for x in args.viewport.lower().split("x"))
    out = probe(args.urls, (vw, vh), args.max_elements, args.delta_e, args.min_area)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
        f.write("\n")
    loaded = sum(1 for f in out["font_faces"] if f["status"] == "loaded")
    print(f"site: {out['source']['observations']} colour observations -> {len(out['colors'])} clusters "
          f"({out['dropped_as_noise']} dropped as noise), {len(out['type'])} type steps, "
          f"{len(out['type_triples'])} type triples, {loaded} loaded font face(s), "
          f"{len(out['theme']['colors'])} :root colour(s), {len(out['gradients'])} gradient(s)")
    for c in out["colors"][:8]:
        print(f"  {c['hex']}  weight {c['area_weight']:.4f}  {c['kinds']}  [{c['tag']}]")
    for role, items in out["roles_observed"].items():
        print(f"  {role:<10} " + ", ".join(i["hex"] for i in items[:4]))
    for m in out["missing"]:
        print(f"  MISSING  {m['item']} — {m['why']}")
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
