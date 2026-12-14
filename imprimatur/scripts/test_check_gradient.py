#!/usr/bin/env python3
"""check_gradient.analyze_page hides each label to sample what is behind it. Later checks run
on the same page load, so it must leave the slide as it found it: the same DOM, byte for byte,
and the same pixels. The slide is written here: labels over filtered gradients (an SVG box with
a drop shadow, an HTML card with one), which is where a partial repaint shifts the dither."""
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {detail}"))


BOX = ('<rect x="{x}" y="0" width="380" height="300" rx="16" fill="url(#g)" filter="url(#s)"/>'
       '<text x="{tx}" y="150" fill="#ffffff" font-size="40" text-anchor="middle">Stage {n}</text>')
SLIDE = ("<!DOCTYPE html><html><body style='margin:0'><div id='slide' style='position:relative;width:1920px;"
         "height:1080px;background:#fff;font-family:sans-serif'>"
         "<svg width='1700' height='360' style='position:absolute;left:100px;top:100px;overflow:visible'><defs>"
         "<linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='#1a1a1a'/>"
         "<stop offset='1' stop-color='#3d3d3d'/></linearGradient>"
         "<filter id='s' x='-20%' y='-20%' width='140%' height='140%'><feDropShadow dx='0' dy='12' "
         "stdDeviation='14' flood-opacity='0.25'/></filter></defs>"
         + "".join(BOX.format(x=i * 420, tx=i * 420 + 190, n=i + 1) for i in range(4)) +
         "</svg>"
         "<div style='position:absolute;left:100px;top:560px;width:1700px;height:360px;border-radius:24px;"
         "background:linear-gradient(120deg,#1a1a1a,#3d3d3d);filter:drop-shadow(0 12px 18px rgba(0,0,0,.25))'>"
         "<p style='position:absolute;left:80px;top:80px;margin:0;color:#fff;font-size:48px'>A label with its own style</p>"
         "<h2 class='plain' style='position:absolute;left:80px;top:200px;margin:0;color:#fff'><span>A label with a span</span></h2>"
         "</div><style>.plain{font-size:56px}</style></div></body></html>")


def main():
    try:
        from playwright.sync_api import sync_playwright
        from PIL import Image, ImageChops
    except ImportError as e:
        print(f"playwright or Pillow not installed — skipped ({e})")
        return 0
    import check_gradient
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "slide.html")
        open(path, "w", encoding="utf-8").write(SLIDE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.goto("file://" + path, wait_until="load")
            page.wait_for_timeout(300)
            dom = "document.documentElement.outerHTML"
            html0 = page.evaluate(dom)
            before = page.locator("#slide").screenshot()
            rows = check_gradient.analyze_page(page)
            after = page.locator("#slide").screenshot()
            html1 = page.evaluate(dom)
            again = check_gradient.analyze_page(page)
            browser.close()
    check("the sampler read all six labels, SVG text included",
          len(rows) == 6 and sum(bool(r.get("svg")) for r in rows) == 4, rows)
    check("the DOM is byte for byte what it was (no probe attribute, no empty style left)",
          html0 == html1, [s for s in html1.replace(">", ">\n").splitlines()
                           if "data-gradient-probe" in s or 'style=""' in s][:3])
    a, b = Image.open(io.BytesIO(before)).convert("RGB"), Image.open(io.BytesIO(after)).convert("RGB")
    diff = ImageChops.difference(a, b)
    changed = sum(1 for px in diff.getdata() if px != (0, 0, 0))
    check("the slide's pixels are what they were", changed == 0, f"{changed} changed pixel(s) in {diff.getbbox()}")
    check("a second run on the same page measures the same", again == rows, (rows, again))
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
