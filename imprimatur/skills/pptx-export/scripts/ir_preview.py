#!/usr/bin/env python3
"""
pptx-export — IR preview + fidelity verify loop.

Renders an IR JSON back into a minimal HTML approximation of what build_pptx.py will
produce (absolute-positioned boxes / text / pictures using EXACTLY the properties the
builder writes — nothing the builder drops may appear here), screenshots it at the pack's canvas
(the size extract_ir.py read the slide at),
and pixel-diffs it against a render of the original slide. Output: per-slide MAE +
diff heatmap PNG.

This is the "measure, don't eyeball" engine for the exporter: every extraction/builder
change is judged by the MAE, not by opening PowerPoint. Acceptance bar: MAE < 8.

Honest caveat: the preview uses the browser's text engine, not PowerPoint's — it catches
property loss and geometry drift, not PPT-specific line wrapping. A final human open in
PowerPoint stays in the checklist.

Usage:
    python3 ir_preview.py <deck>/.pptx-ir/02-slide.json --original <deck>/02-slide.html \
        [--out-dir /tmp/irdiff]
    python3 ir_preview.py --deck-dir <deck>   # all slides: IR in <deck>/.pptx-ir, report table
    python3 ir_preview.py --deck-dir <deck> --pptx <file.pptx>   # pptx-export's verify command

With --pptx the deck mode is the export's one verify command: every slide under the content-MAE
bar, the .pptx holding exactly the deck's slides (deck-state.json `slides[]`, else one per IR),
and an IR for each of them. The last line is PASS or FAIL with the reasons; exit 0 only on PASS.
"""

import argparse
import glob as globmod
import json
import os
import re
import sys

from playwright.sync_api import sync_playwright

MAE_PASS = 8.0            # legacy whole-canvas bar (kept for reference)
CONTENT_MAE_PASS = 60.0   # gating bar: MAE over ink-carrying pixels only — calibrate
                          # against a known-good run; whole-canvas MAE is too diluted
                          # (a full serif-fallback preview once passed it)

# Weights the builder can actually produce — the same per-weight family names the
# exporter writes, read from the active design system so the preview matches the PPTX.
# Depth-independent: anchor on the plugin marker rather than counting `..` hops,
# so moving this file between skill folders cannot silently resolve to the wrong
# directory. See scripts/_paths.py.
_here = os.path.dirname(os.path.abspath(__file__))
_probe = _here
while not os.path.isfile(os.path.join(_probe, "scripts", "_paths.py")):
    _parent = os.path.dirname(_probe)
    if _parent == _probe:
        _probe = os.environ.get("IMPRIMATUR_ROOT", "")
        if not os.path.isfile(os.path.join(_probe, "scripts", "_paths.py")):
            raise RuntimeError(f"No scripts/_paths.py found above {_here}; set IMPRIMATUR_ROOT")
        break
    _probe = _parent
sys.path.insert(0, os.path.join(_probe, "scripts"))
from ds_config import load as _load_ds  # noqa: E402
from page_ready import goto_ready, fingerprint_holds  # noqa: E402  (load, then styles, fonts, images, charts: no networkidle, no sleep)

_DS = _load_ds()
CANVAS = _DS.canvas            # the slide px the IR is in (extract_ir.CANVAS)


def _brand_gradient_css():
    """The pack's brand gradient as a CSS string, for the preview render."""
    stops = _DS.get('svg.brandGradientStops') or []
    if stops:
        parts = ', '.join(f"{hexv} {pos}" for pos, hexv, *_ in stops)
        return f"linear-gradient(60deg, {parts})"
    canonical = _DS.get('gradients.canonical') or []
    if canonical:
        return canonical[0]
    return _DS.color('primary') or '#000000'


_BRAND_GRADIENT_CSS = _brand_gradient_css()
_FONT_BY_WEIGHT = sorted(
    ((int(k), v) for k, v in (_DS.get("pptx.fontFamilyByWeight", {}) or {}).items()),
    reverse=True)
_PREVIEW_FONT = _DS.get("typography.familyLabel", "sans-serif")


_FAMILY_PATTERN = _DS.get("typography.familyRequiredPattern", "") or ""
_GENERIC = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif", "ui-sans-serif",
            "ui-monospace", "ui-rounded", "math", "emoji", "fangsong", "-apple-system", "blinkmacsystemfont"}


def _preview_family(st):
    """The CSS font-family of one run in the preview: the family the builder writes for it
    (build_pptx.font_for: the first family of the run's own stack the pack knows), then the rest
    of the slide's own stack as the fallback.

    Until 2026-12 the preview named the pack's typography.familyLabel alone. Where that font is not
    installed (the minimalist pack's Archivo on a machine without it: the slide itself renders its
    stack's next family, system-ui), the preview fell to the browser's default serif and the verify
    compared sans with serif: content-MAE 60–100 on six of the Ostwick Water slides, a FAIL that said
    nothing about the export. A label that is not a font name at all ("Archivo / IBM Plex Sans") did
    the same on every machine. PowerPoint, like the slide, falls back from a missing font; the
    preview now falls back the way the slide does, and still names the builder's font first."""
    stack = [f.strip().strip('"\'').strip() for f in ((st or {}).get('family') or '').split(',')]
    stack = [f for f in stack if f]
    known = lambda f: (any(name == f or name.startswith(f + ' ') for _, name in _FONT_BY_WEIGHT)
                       or bool(_FAMILY_PATTERN and re.fullmatch(f'(?:{_FAMILY_PATTERN})', f, re.I)))
    at = next((i for i, f in enumerate(stack) if known(f)), None)
    fams = stack[at:] if at is not None else [_PREVIEW_FONT] + stack
    return ", ".join(f if f.lower() in _GENERIC else "'" + f.replace("'", "") + "'" for f in fams)


def _font_for_weight(w):
    for threshold, name in _FONT_BY_WEIGHT:
        if w >= threshold:
            return name
    return _FONT_BY_WEIGHT[-1][1] if _FONT_BY_WEIGHT else "sans-serif"


def ir_to_html(ir):
    """Build the preview page. Mirrors build_pptx.py's output model 1:1."""
    parts = []
    meta = ir['slide']
    if meta.get('bgAsset'):
        parts.append(f'<img src="file://{meta["bgAsset"]}" style="position:absolute;left:0;top:0;'
                     f'width:{CANVAS[0]}px;height:{CANVAS[1]}px">')
    bg = meta.get('bg', '#FFFFFF')
    grad = meta.get('bgGradientCss')
    bg_css = f'background:{grad}' if grad else f'background:{bg}'

    for n in ir['nodes']:
        r = n['rect']
        pos = f'position:absolute;left:{r["x"]}px;top:{r["y"]}px;width:{r["w"]}px;height:{r["h"]}px;'
        if n['kind'] == 'box':
            css = pos + 'box-sizing:border-box;'
            if n.get('gradient'):
                # from the IR stops the builder writes (per-shape slice of a continuous
                # gradient included) — NOT the source CSS, which would hide that defect
                g = n['gradient']
                stops = ', '.join(f'{st_["color"]} {st_["pos"]}%' for st_ in g['stops'])
                css += f'background:linear-gradient({g["angle"]}deg, {stops});'
            elif n.get('gradientCss'):
                css += f'background:{n["gradientCss"]};'
            elif n.get('fill'):
                a = n.get('fillAlpha', 1)
                if a < 1:  # builder pre-composites over white
                    c = n['fill'].lstrip('#')
                    rgb = tuple(int(c[i:i+2], 16) for i in (0, 2, 4))
                    comp = tuple(int(round(v * a + 255 * (1 - a))) for v in rgb)
                    css += f'background:rgb{comp};'
                else:
                    css += f'background:{n["fill"]};'
            if n.get('border'):
                css += f'border:{n["border"]["width"]}px solid {n["border"]["color"]};'
            if n.get('radius'):
                css += f'border-radius:{min(n["radius"], min(r["w"], r["h"])/2)}px;'
            parts.append(f'<div style="{css}"></div>')
        elif n['kind'] == 'raster':
            if n.get('asset'):
                parts.append(f'<img src="file://{n["asset"]}" style="{pos}">')
        elif n['kind'] == 'text':
            align = n.get('align', 'left')
            anchor = n.get('anchor', 'top')
            ins = n.get('insets') or {}
            # insets + anchor exactly as the builder writes them (bodyPr l/t/r/b, anchor)
            wrap = (pos + 'box-sizing:border-box;'
                    + f'padding:{ins.get("t", 0)}px {ins.get("r", 0)}px {ins.get("b", 0)}px {ins.get("l", 0)}px;'
                    + f'text-align:{align};display:flex;flex-direction:column;'
                    + {'middle': 'justify-content:center;',
                       'bottom': 'justify-content:flex-end;'}.get(anchor, '')
                    + 'overflow:visible;white-space:nowrap;')
            # group runs into paragraphs (mirrors the builder), each with its own
            # line-height from its runs
            paragraphs, current = [], []
            for run in n['runs']:
                if run['text'] == '\n':
                    paragraphs.append(current)
                    current = []
                else:
                    current.append(run)
            paragraphs.append(current)
            para_html = []
            for para_runs in paragraphs:
                spans = []
                lhs = [r['st'].get('lineHeight') for r in para_runs if r.get('st') and r['st'].get('lineHeight')]
                lh = max(lhs) if lhs else n.get('lineHeight')
                for run in para_runs:
                    st = run['st']
                    # browsers resolve family+weight (PowerPoint resolves the per-weight
                    # full names the builder writes — same physical fonts either way)
                    # single quotes: the style attribute itself is double-quoted —
                    # nested double quotes truncate it and EVERYTHING after silently
                    # falls back (this bug hid behind the diluted whole-canvas MAE)
                    s = (f"font-family:{_preview_family(st)};font-weight:{st['weight']};"
                         f"font-size:{st['size']}px;color:{st['color']};")
                    if st.get('accent'):
                        # The builder writes a real per-run brand-gradient fill (the
                        # deck's own accentGradient when the IR carries one, else the
                        # pack default), so the preview has to use the SAME source or
                        # the MAE reports drift that is really just this file
                        # disagreeing with the pack.
                        grad_css = st.get('accentGradient') or _BRAND_GRADIENT_CSS
                        s += (f'background:{grad_css};'
                              '-webkit-background-clip:text;background-clip:text;color:transparent;')
                    if st.get('italic'):
                        s += 'font-style:italic;'
                    if st.get('spacing'):
                        s += f'letter-spacing:{st["spacing"]}px;'
                    spans.append(f'<span style="{s}">{_esc(run["text"])}</span>')
                lh_css = f'line-height:{lh}px;' if lh else 'line-height:normal;'
                # The line container's own font sets the line's STRUT. Left at the
                # browser default (16px serif) its ascent/descent sits on a different
                # baseline from the runs' and inflates every line past `lh` — a
                # preview-only artefact that scored slide 15 of the 2026-10-01 deck
                # 54.8. PowerPoint has no strut: give the container the paragraph's
                # largest run font so the strut matches the dominant glyphs.
                big = max((r_['st'] for r_ in para_runs if r_.get('st')),
                          key=lambda st_: st_.get('size', 0), default=None)
                if big:
                    lh_css += (f"font-family:{_preview_family(big)};font-size:{big['size']}px;"
                               f"font-weight:{big['weight']};")
                para_html.append(f'<div style="{lh_css}">{"".join(spans)}</div>')
            parts.append(f'<div style="{wrap}">{"".join(para_html)}</div>')
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
            f'<body style="margin:0"><div id="slide" style="position:relative;width:{CANVAS[0]}px;'
            f'height:{CANVAS[1]}px;{bg_css};overflow:hidden">' + '\n'.join(parts) + '</div></body></html>')


def _esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def diff_images(a_path, b_path, heatmap_path):
    """Returns (whole-canvas MAE, content MAE). The content MAE averages only over
    pixels that carry ink in either image — the whole-canvas mean on mostly-white
    slides is so diluted it once passed a preview whose fonts had ALL fallen back
    to serif. Content MAE is the gating number."""
    from PIL import Image, ImageFilter
    import numpy as np
    ai = Image.open(a_path).convert('RGB')
    bi = Image.open(b_path).convert('RGB')
    if ai.size != bi.size:
        bi = bi.resize(ai.size)
    # light blur before diffing: 1px stroke offsets on thin text are rendering noise,
    # not infidelity — without this, a visually identical slide scores ~100 on text
    # pixels while wrong-font/wrong-size defects score the same. Blur separates them.
    ai = ai.filter(ImageFilter.GaussianBlur(2))
    bi = bi.filter(ImageFilter.GaussianBlur(2))
    a = np.asarray(ai, dtype=np.int16)
    b = np.asarray(bi, dtype=np.int16)
    d = np.abs(a - b).mean(axis=2)
    mae = float(d.mean())
    mask = (a.min(axis=2) < 245) | (b.min(axis=2) < 245)
    mae_content = float(d[mask].mean()) if mask.any() else 0.0
    hm = np.zeros((*d.shape, 3), dtype=np.uint8)
    hm[..., 0] = np.clip(d * 3, 0, 255)
    Image.fromarray(hm).save(heatmap_path)
    return mae, mae_content


def preview_one(page, ir_path, original, out_dir, fresh=False):
    name = os.path.splitext(os.path.basename(ir_path))[0]
    os.makedirs(out_dir, exist_ok=True)
    ir = json.load(open(ir_path, encoding='utf-8'))

    html_path = os.path.join(out_dir, f'{name}-preview.html')
    open(html_path, 'w', encoding='utf-8').write(ir_to_html(ir))
    prev_png = os.path.join(out_dir, f'{name}-preview.png')
    goto_ready(page, 'file://' + os.path.abspath(html_path))
    page.locator('#slide').screenshot(path=prev_png)

    orig_png = os.path.join(out_dir, f'{name}-original.png')
    # the slide as the export loaded it (html2pptx.py keeps it, `original` in the IR), while every
    # local file that render loaded is unchanged; otherwise a render of the slide now
    kept = ir.get('original') or {}
    if (not fresh and kept.get('png') and os.path.isfile(kept['png'])
            and os.path.abspath(original) == ir.get('source') and fingerprint_holds(kept.get('inputs') or {})):
        import shutil
        shutil.copyfile(kept['png'], orig_png)
    else:
        goto_ready(page, 'file://' + os.path.abspath(original))
        page.locator('#slide').screenshot(path=orig_png)

    mae, mae_content = diff_images(orig_png, prev_png, os.path.join(out_dir, f'{name}-heatmap.png'))
    return name, mae, mae_content


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ir', nargs='?', help='single IR JSON')
    ap.add_argument('--original', help='original slide HTML (single mode)')
    ap.add_argument('--deck-dir', help='deck mode: previews every IR in <deck>/.pptx-ir')
    ap.add_argument('--ir-dir', default=None,
                    help='deck mode: IR folder when the export used html2pptx --ir-dir '
                         '(default <deck>/.pptx-ir)')
    ap.add_argument('--out-dir', default=None)
    ap.add_argument('--fresh-render', action='store_true',
                    help='render every original slide again instead of using the picture the export kept')
    ap.add_argument('--pptx', default=None,
                    help='deck mode: the exported .pptx; its slide count must equal the deck\'s')
    args = ap.parse_args()
    fails = []

    jobs = []
    if args.deck_dir:
        deck = os.path.abspath(args.deck_dir)
        ir_dir = os.path.abspath(args.ir_dir) if args.ir_dir else os.path.join(deck, '.pptx-ir')
        for irp in sorted(globmod.glob(os.path.join(ir_dir, '[0-9]*.json'))):
            src = json.load(open(irp)).get('source')
            if src and os.path.isfile(src):
                jobs.append((irp, src))
        out_dir = args.out_dir or os.path.join(ir_dir, 'preview')
        if not jobs:
            fails.append(f'no IR with a readable source slide in {ir_dir} (run html2pptx.py first)')
        if args.pptx:
            try:
                state = json.load(open(os.path.join(deck, 'deck-state.json'), encoding='utf-8'))
                want = len([s for s in state.get('slides') or [] if isinstance(s, dict) and s.get('file')])
            except (OSError, ValueError):
                want = 0
            want = want or len(jobs)
            from pptx import Presentation
            if not os.path.isfile(args.pptx):
                got = None
                fails.append(f'no .pptx at {args.pptx} (did the export run and finish? html2pptx.py stops at the export door)')
            else:
                got = len(Presentation(args.pptx).slides)
                print(f'{args.pptx}: {got} slide(s); the deck has {want}; {len(jobs)} IR(s) previewed')
            if got is not None and got != want:
                fails.append(f'count: the .pptx has {got} slide(s), the deck {want}')
            if len(jobs) != want:
                fails.append(f'count: {len(jobs)} IR(s) for {want} slide(s) (stale or partial {ir_dir}?)')
    else:
        if not (args.ir and args.original):
            sys.exit('need IR + --original, or --deck-dir')
        jobs = [(args.ir, args.original)]
        out_dir = args.out_dir or os.path.join(os.path.dirname(os.path.abspath(args.ir)), 'preview')

    worst = 0.0
    if not jobs:
        print('PASS' if not fails else 'FAIL\n  ' + '\n  '.join(fails))
        sys.exit(0 if not fails else 1)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': CANVAS[0], 'height': CANVAS[1]})
        for irp, orig in jobs:
            name, mae, mae_c = preview_one(page, irp, orig, out_dir, fresh=args.fresh_render)
            worst = max(worst, mae_c)
            flag = 'PASS' if mae_c < CONTENT_MAE_PASS else 'FAIL'
            print(f'{flag}  {name}: content-MAE {mae_c:.1f} (canvas {mae:.2f})')
        browser.close()
    print(f'\nworst content-MAE {worst:.1f} (bar: < {CONTENT_MAE_PASS}); previews + heatmaps in {out_dir}')
    if worst >= CONTENT_MAE_PASS:
        fails.append(f'content-MAE {worst:.1f} ≥ {CONTENT_MAE_PASS} on at least one slide (heatmaps in {out_dir})')
    print('PASS' if not fails else 'FAIL\n  ' + '\n  '.join(fails))
    sys.exit(0 if not fails else 1)


if __name__ == '__main__':
    main()
