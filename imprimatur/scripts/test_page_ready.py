#!/usr/bin/env python3
"""Tests for page_ready.py — a page is read once it IS the page, without networkidle or a sleep.

Seeded pages, each late in one of the ways a slide can be late:
  * a Tailwind runtime (a script whose src names tailwindcss) that writes its stylesheet 400 ms after
    load: goto_ready returns only once the style applies;
  * an ECharts instance whose own animation runs 400 ms past load: goto_ready waits for it;
  * an <img> that is in the document: it is complete and decoded;
  * a page with nothing late: ready in well under the 500 ms networkidle alone used to cost;
  * a runtime that never writes: goto_ready gives up after its limit and says why;
  * the render's inputs: loaded_files() lists the local files the page loaded, and
    fingerprint_holds() turns false when one of them changes.

Usage:  python3 scripts/test_page_ready.py      (browser)
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from page_ready import goto_ready, wait_ready, loaded_files, fingerprint, fingerprint_holds  # noqa: E402

PASSED, FAILED = [], []


def check(name, ok, detail=""):
    (PASSED if ok else FAILED).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail and not ok else ""))


PNG_1PX = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201"
                        "a5d2e8a40000000049454e44ae426082")


def write(d, name, text):
    p = os.path.join(d, name)
    mode = "wb" if isinstance(text, bytes) else "w"
    with open(p, mode) as f:
        f.write(text)
    return p


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP  playwright not installed")
        return 0
    d = tempfile.mkdtemp(prefix="page-ready-")
    # a stand-in for the Tailwind play runtime: defines window.tailwind, writes its sheet later
    write(d, "tailwindcss-runtime.js", "window.tailwind = {}; setTimeout(() => { const s = document.createElement('style');"
          " s.textContent = ':root{--tw-x:1} #slide{color: rgb(1, 2, 3)}'; document.head.appendChild(s); }, 400);")
    write(d, "tailwindcss-never.js", "window.tailwind = {};")
    write(d, "style.css", "#slide{background: rgb(9, 8, 7)}")
    write(d, "dot.png", PNG_1PX)
    tw = write(d, "tw.html", '<html><head><script src="tailwindcss-runtime.js"></script></head><body><div id="slide">x</div></body></html>')
    never = write(d, "never.html", '<html><head><script src="tailwindcss-never.js"></script></head><body><div id="slide">x</div></body></html>')
    chart = write(d, "chart.html", """<html><body><div id="slide"><div id="c" _echarts_instance_="ec_1"></div></div><script>
      const t0 = performance.now();
      window.echarts = {getInstanceByDom: el => ({getZr: () => ({animation: {isFinished: () => performance.now() - t0 > 400}})})};
    </script></body></html>""")
    plain = write(d, "plain.html", '<html><head><link rel="stylesheet" href="style.css"></head><body><div id="slide"><img src="dot.png"></div></body></html>')

    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page()

        t = time.time()
        goto_ready(page, "file://" + tw)
        color = page.evaluate("getComputedStyle(document.getElementById('slide')).color")
        check("a Tailwind runtime that writes its sheet late: read only once its style applies", color == "rgb(1, 2, 3)", f"color {color}")
        check("… and not much later than that (≤ 1.5 s)", time.time() - t < 1.5, f"{time.time() - t:.2f} s")

        goto_ready(page, "file://" + chart)
        late = page.evaluate("performance.now()")
        check("a chart still drawing at load: read once its animation is finished", late >= 400, f"read at {late:.0f} ms")

        t = time.time()
        goto_ready(page, "file://" + plain)
        took = time.time() - t
        img = page.evaluate("(() => { const i = document.images[0]; return i.complete && i.naturalWidth === 1; })()")
        bg = page.evaluate("getComputedStyle(document.getElementById('slide')).backgroundColor")
        check("a page with nothing late: its stylesheet and image are in", img and bg == "rgb(9, 8, 7)", f"img {img}, bg {bg}")
        check("… and it is ready in under 0.5 s (networkidle alone waited 0.5 s)", took < 0.5, f"{took:.2f} s")
        files = loaded_files(page)
        check("loaded_files: the stylesheet and the image the page loaded", {os.path.basename(f) for f in files} >= {"style.css", "dot.png"},
              f"{[os.path.basename(f) for f in files]}")
        fp = fingerprint(files + [plain])
        held = fingerprint_holds(fp)
        write(d, "style.css", "#slide{background: rgb(9, 8, 6)}")
        check("fingerprint_holds: true while the inputs are unchanged, false once one changes", held and not fingerprint_holds(fp))

        page.goto("file://" + never, wait_until="load")
        t = time.time()
        why = wait_ready(page, limit_s=1.0)
        check("a runtime that never writes: read anyway after the limit, with the reason", why is not None and "Tailwind" in why and time.time() - t < 2.5, f"{why!r}")
        b.close()

    print(f"\n{len(PASSED)}/{len(PASSED) + len(FAILED)} passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
