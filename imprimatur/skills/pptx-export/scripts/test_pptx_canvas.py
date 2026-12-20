#!/usr/bin/env python3
"""Tests for the PPTX export at a pack canvas other than 1920x1080, and for its verify's fonts.

A 1280x720 slide with the packs' scaler (it scales #slide to fill the window) and a font stack
whose first family is not installed ("NoSuchFace, sans-serif"):

  * set_canvas: 1920x1080 keeps the builder's constants (6350 EMU/px, 0.5 pt/px); 1280x720 maps
    to 9525 EMU/px and 0.75 pt/px;
  * read at its canvas, the IR is in slide px: the title's box sits inside 1280 px and its size is
    the slide's 64 px; the IR records its canvas;
  * built, the title is 48 pt in a box of the same share of the slide width (before 2026-12 the
    slide was read in a 1920 window: boxes in window px, sizes in slide px, text at 2/3 size);
  * the verify's preview falls back the way the slide does: content-MAE under 10 (it compared the
    slide's sans fallback with the browser's default serif: 60–100 on the minimalist example deck).

Usage:  python3 skills/pptx-export/scripts/test_pptx_canvas.py      (browser)
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PASSED, FAILED = [], []


def check(name, ok, detail=""):
    (PASSED if ok else FAILED).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail and not ok else ""))


SLIDE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;background:white;overflow:hidden}}
#slide{{position:relative;width:1280px;height:720px;transform-origin:0 0;background:white;
       font-family:{family}NoSuchFace, sans-serif;color:black}}
h1{{position:absolute;left:53px;top:96px;margin:0;font-size:64px;font-weight:700;line-height:1.15}}
p{{position:absolute;left:53px;top:420px;margin:0;font-size:22px;width:600px}}
</style></head><body><div id="slide"><h1>Approve the season today</h1><p>One listening season on 140 km, March to August</p></div>
<script>(function(){{var s=document.getElementById('slide');function fit(){{var k=Math.min(innerWidth/1280,innerHeight/720);
s.style.transform='scale('+k+')';}}fit();addEventListener('resize',fit);}})();</script></body></html>"""


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP  playwright not installed")
        return 0
    import build_pptx
    from extract_ir import extract
    import ir_preview

    build_pptx.set_canvas((1920, 1080))
    a = (build_pptx.EMU_PER_PX, build_pptx.PT_PER_PX)
    build_pptx.set_canvas((1280, 720))
    b = (build_pptx.EMU_PER_PX, build_pptx.PT_PER_PX)
    check("set_canvas: 1920x1080 keeps 6350 EMU/px and 0.5 pt/px; 1280x720 is 9525 and 0.75", a == (6350, 0.5) and b == (9525.0, 0.75), f"{a} {b}")

    d = tempfile.mkdtemp(prefix="pptx-canvas-")
    try:
        html = os.path.join(d, "01-slide.html")
        # A real slide names the pack's own family first (the builder writes it, PowerPoint and the
        # preview fall back from it the same way the slide does). An unknown face alone made the
        # builder write the pack's per-weight face: installed on a machine with the house pack, so
        # the preview showed it while the slide showed sans (content-MAE 51 under the house pack).
        fam = (build_pptx._FAMILY_PATTERN.split("|")[0].strip()
               or build_pptx.font_for_weight(400).rsplit(" ", 1)[0])
        open(html, "w", encoding="utf-8").write(SLIDE.format(family=f"'{fam}', " if fam else ""))
        ir_dir = os.path.join(d, ".pptx-ir")
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            page = br.new_page(viewport={"width": 1280, "height": 720})
            ir = extract(page, html, os.path.join(ir_dir, "assets"), "01-slide",
                         keep_original=os.path.join(ir_dir, "originals", "01-slide.png"))
            br.close()
        texts = [n for n in ir["nodes"] if n["kind"] == "text"]
        title = next((n for n in texts if "Approve" in "".join(r["text"] for r in n["runs"])), None)
        size = title and next(r["st"]["size"] for r in title["runs"] if r.get("st"))
        check("read at its canvas, the IR is in slide px: the title inside 1280 px at the slide's 64 px",
              title is not None and title["rect"]["x"] + title["rect"]["w"] <= 1280 and size == 64 and ir.get("canvas") == [1280, 720],
              json.dumps(title and title["rect"]) + f" size={size} canvas={ir.get('canvas')}")
        irp = os.path.join(ir_dir, "01-slide.json")
        json.dump(ir, open(irp, "w", encoding="utf-8"))
        out = os.path.join(d, "deck.pptx")
        build_pptx.build([irp], out)          # the canvas from the IR
        from pptx import Presentation
        sh = [s for s in Presentation(out).slides[0].shapes if s.has_text_frame and "Approve" in s.text_frame.text][0]
        pt = max(r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size)
        share = sh.width / float(build_pptx.SLIDE_W)
        check("built: the title is 48 pt, its box the same share of the slide width as on the slide",
              abs(pt - 48) < 0.01 and abs(share - title["rect"]["w"] / 1280.0) < 0.002, f"{pt} pt, share {share:.4f}")

        ir_preview.CANVAS = (1280, 720)
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            page = br.new_page(viewport={"width": 1280, "height": 720})
            _, mae, mae_c = ir_preview.preview_one(page, irp, html, os.path.join(ir_dir, "preview"))
            br.close()
        # The bug measured 51–100 (sans against serif). Under 10 leaves room for a pack that maps a
        # weight band onto a neighbouring face (house: 400 text written as "Museo Sans 500", 2.9 where
        # Museo is installed; 0.2 where the pack face is missing and both fall back).
        check("the verify's preview falls back as the slide does: content-MAE under 10", mae_c < 10.0, f"content-MAE {mae_c:.1f}")
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print(f"\n{len(PASSED)}/{len(PASSED) + len(FAILED)} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
