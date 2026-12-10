#!/usr/bin/env python3
"""check_hero.py on seeded slides, and what pptx-export makes of the two elements.

Pack-independent: plain HTML fixtures on a 1920 × 1080 canvas, a stand-in pack object for the
byte cap and the template roles. Every seeded defect must FAIL naming itself; the good twins
must pass. Then the PPTX half: an image-filled title exports as editable text in its ink
fallback (no gradient fill, no picture), and a spotlight sentence stays ONE text box with the
frame as a shape.

Usage:  python3 scripts/test_check_hero.py        (browser)
"""
import base64
import io
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_hero  # noqa: E402

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>h</title><style>body{{margin:0}}
#slide{{position:relative;width:1920px;height:1080px;overflow:hidden;font-family:sans-serif;background:{ground}}}
.abs{{position:absolute}}</style></head><body><div id="slide" data-template="{tpl}">{body}</div></body></html>"""


class Pack:
    canvas = (1920, 1080)
    name = "fixture"

    def get(self, key, default=None):
        return {"heroStill.maxBytes": 400_000, "templateRoles": {"cover": "01-cover", "divider": "03-divider"}}.get(key, default)


def jpeg(colour_left, colour_right, size=(96, 54), noise=False):
    from PIL import Image
    im = Image.new("RGB", size)
    for x in range(size[0]):
        f = x / (size[0] - 1)
        c = tuple(int(a + (b - a) * f) for a, b in zip(colour_left, colour_right))
        for y in range(size[1]):
            im.putpixel((x, y), c)
    if noise:
        im = Image.effect_noise(size, 90).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def still(uri):
    return f'<div data-hero-still class="abs" style="inset:0;background:url({uri}) center / cover no-repeat"></div>'


def title(text, color="#FFFFFF", style="", size=96, attr=""):
    return f'<h1 {attr} style="margin:0;font-size:{size}px;font-weight:700;color:{color};{style}">{text}</h1>'


def main():
    from playwright.sync_api import sync_playwright
    dark = jpeg((20, 28, 40), (90, 120, 160))
    bright = jpeg((235, 238, 244), (250, 250, 252))
    big = jpeg((0, 0, 0), (0, 0, 0), size=(1400, 900), noise=True)
    safe = lambda inner, x=80, y=500, w=1100, h=400: f'<div data-text-safe class="abs" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px">{inner}</div>'
    clip = "background:linear-gradient(90deg,#F5F5F5,#999999);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent"
    cases = {
        # name: (template, ground, body, expected substring or None)
        "hero-good": ("01-cover", "#1A1A1A", still(dark) + safe(title("One platform")), None),
        "hero-outside": ("01-cover", "#1A1A1A", still(dark) + safe("") + f'<div class="abs" style="left:1200px;top:80px">{title("Out of bounds")}</div>', "leaves the text-safe rectangle"),
        "hero-contrast": ("01-cover", "#1A1A1A", still(bright) + safe(title("Washed out")), "over the still: worst"),
        "hero-cap": ("01-cover", "#1A1A1A", still(big) + safe(title("Heavy still")), "over the 400,000-byte cap"),
        "hero-path": ("01-cover", "#1A1A1A", '<div data-hero-still class="abs" style="inset:0;background:url(assets/still.jpg)"></div>' + safe(title("By path")), "not embedded"),
        "hero-nosafe": ("01-cover", "#1A1A1A", still(dark) + f'<div class="abs" style="left:80px;top:500px">{title("No room declared")}</div>', "without a declared text-safe rectangle"),
        "fill-good": ("03-divider", "#1A1A1A", f'<div class="abs" style="left:80px;top:400px">{title("Where we go next", style=clip, attr="data-ink-fallback")}</div>', None),
        "fill-content": ("12-table", "#1A1A1A", f'<div class="abs" style="left:80px;top:400px">{title("A table slide", style=clip, attr="data-ink-fallback")}</div>', "only cover, divider and closing"),
        "fill-noclip": ("03-divider", "#1A1A1A", f'<div class="abs" style="left:80px;top:400px">{title("Plain", attr="data-ink-fallback")}</div>', "is not image-filled"),
        "fill-noink": ("03-divider", "#1A1A1A", f'<div class="abs" style="left:80px;top:400px">{title("No ink", color="transparent", style=clip, attr="data-ink-fallback")}</div>', "no solid ink fallback"),
        "fill-small": ("03-divider", "#1A1A1A", f'<div class="abs" style="left:80px;top:400px">{title("Too small to see through", size=32, style=clip, attr="data-ink-fallback")}</div>', "needs ≥ 48 px"),
        "fill-darkink": ("03-divider", "#1A1A1A", f'<div class="abs" style="left:80px;top:400px">{title("Ink on ink", color="#3D3D3D", style=clip, attr="data-ink-fallback")}</div>', "its ink fallback (what PPTX shows)"),
    }
    edge = lambda radii: ('<div data-edge-blur class="abs" style="left:700px;top:0;width:400px;height:1080px">' + "".join(
        f'<div class="abs" style="inset:0;backdrop-filter:blur({r}px)"></div>' for r in radii) + "</div>")
    cases["edge-good"] = ("20-split", "#F5F5F5", still(dark).replace("inset:0", "left:0;top:0;width:1100px;height:1080px") + edge([1.5, 3, 5, 7])
                          + safe(title("Beside the photo", color="#1A1A1A"), x=1160, y=200, w=700, h=500), None)
    cases["edge-over"] = ("20-split", "#F5F5F5", still(dark).replace("inset:0", "left:0;top:0;width:1100px;height:1080px") + edge([6, 6, 6])
                          + safe(title("Beside the photo", color="#1A1A1A"), x=1160, y=200, w=700, h=500), "compounds to 10.39 px")
    results = []
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        for name, (tpl, ground, body, want) in cases.items():
            path = os.path.join(tmp, name + ".html")
            open(path, "w", encoding="utf-8").write(PAGE.format(tpl=tpl, ground=ground, body=body))
            page.goto("file://" + path, wait_until="load")
            page.wait_for_timeout(150)
            fs, info = check_hero.analyze_page(page, Pack())
            fs = fs or []
            ok = (not fs) if want is None else any(want in f for f in fs)
            results.append(ok)
            print(f"{'PASS' if ok else 'FAIL'}  {name}: " + ("clean" if want is None else f"FAILs “{want}”") + ("" if ok else f"  — got {fs} {info}"))
        b.close()

        # PPTX: the ink fallback is what ships; a spotlight sentence stays one text box
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        open(os.path.join(deck, "01-fill.html"), "w", encoding="utf-8").write(PAGE.format(tpl="03-divider", ground="#1A1A1A",
             body=f'<div class="abs" style="left:80px;top:400px">{title("Where we go next", color="#FFFFFF", style=clip, attr="data-ink-fallback")}</div>'))
        spot = ('<p data-spotlight style="margin:0;font-size:72px;color:#222">A fix ships <span style="position:relative">once'
                '<span data-spotlight-frame aria-hidden="true" style="position:absolute;left:0;right:0;bottom:-6px;height:10px">'
                '<span data-bracket="u" style="position:absolute;inset:0;background:#3D3D3D"></span></span></span>.</p>')
        open(os.path.join(deck, "02-spot.html"), "w", encoding="utf-8").write(PAGE.format(tpl="28-thesis-spotlight", ground="#F5F5F5",
             body=f'<div class="abs" style="left:80px;top:300px;width:1600px">{spot}</div>'))
        out = os.path.join(tmp, "x.pptx")
        from gate_testkit import make_ready          # 1.10: html2pptx.py runs the export door
        make_ready(deck)
        p = subprocess.run([sys.executable, os.path.join(HERE, "..", "skills", "pptx-export", "scripts", "html2pptx.py"),
                            "--deck-dir", deck, "--output", out, "--ir-dir", os.path.join(tmp, "ir")], capture_output=True, text=True, timeout=600)
        try:
            from pptx import Presentation
            prs = Presentation(out)
            s1 = [sh for sh in prs.slides[0].shapes if sh.has_text_frame and sh.text_frame.text.strip()]
            run = s1[0].text_frame.paragraphs[0].runs[0]
            ok1 = len(s1) == 1 and str(run.font.color.rgb) == "FFFFFF" and "gradFill" not in run.font._rPr.xml \
                and not any(sh.shape_type == 13 for sh in prs.slides[0].shapes)
            s2 = prs.slides[1].shapes
            texts = [sh.text_frame.text for sh in s2 if sh.has_text_frame and sh.text_frame.text.strip()]
            ok2 = texts == ["A fix ships once."] and sum(1 for sh in s2 if sh.shape_type == 1) == 1
        except Exception as e:
            ok1 = ok2 = False
            texts = [f"{type(e).__name__}: {e}", p.stdout[-300:], p.stderr[-300:]]
        results += [ok1, ok2]
        print(f"{'PASS' if ok1 else 'FAIL'}  pptx: the image-filled title is editable text in its ink fallback (FFFFFF, no gradient, no picture)")
        print(f"{'PASS' if ok2 else 'FAIL'}  pptx: a spotlight sentence stays one text box, its underline one shape" + ("" if ok2 else f"  — {texts}"))
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
