#!/usr/bin/env python3
"""
forge_render.py — the forge's one way to turn things into page images, shared by
surface_map.py and fidelity_diff.py so both measure the same pixels.

    load_image(spec, size=None, browser=None) -> PIL.Image (RGB)

`spec` is one of:
    page.png / .jpg      an image on disk (a render_deck.py PNG, an exported slide)
    deck.pdf#3           page 3 (1-based) of a PDF, rasterised with pypdfium2 — the same
                         library probe_brand.py --raster uses; a .pptx source is exported to
                         PDF first (PowerPoint / Keynote), the forge has no PPTX renderer
    slide.html           a slide or template, rendered in Chromium at its canvas size
                         (the pack's canvas when `size` is given, else 1920x1080)

HTML renders wait for network idle and fonts, like render_checks.py, because pack templates
load Tailwind from its CDN; a local fixture with inline CSS needs no network.
"""
import os
import re


def _pdf_page(path, page, size=None):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    if not 1 <= page <= len(doc):
        raise SystemExit(f"error: {path} has {len(doc)} page(s); asked for page {page}")
    pg = doc[page - 1]
    w_pt = pg.get_width()
    scale = (size[0] / w_pt) if size else 2.0
    return pg.render(scale=scale).to_pil().convert("RGB")


class Renderer:
    """One Chromium for many HTML renders. Use as a context manager."""

    def __init__(self):
        self._pw = self._browser = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        return self

    def __exit__(self, *exc):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def html(self, path, size, mutate_js=None, settle_ms=350):
        from io import BytesIO
        from PIL import Image
        page = self._browser.new_page(viewport={"width": int(size[0]), "height": int(size[1])})
        try:
            page.goto("file://" + os.path.abspath(path), wait_until="networkidle")
            page.evaluate("document.fonts.ready || Promise.resolve()")
            page.wait_for_timeout(settle_ms)
            if mutate_js:
                page.evaluate(mutate_js)
                page.wait_for_timeout(100)
            png = page.screenshot()
        finally:
            page.close()
        return Image.open(BytesIO(png)).convert("RGB")


def load_image(spec, size=None, renderer=None, mutate_js=None):
    from PIL import Image
    m = re.match(r"^(.*\.pdf)#(\d+)$", spec, re.I)
    if m:
        return _pdf_page(m.group(1), int(m.group(2)), size)
    low = spec.lower()
    if low.endswith((".html", ".htm")):
        size = size or (1920, 1080)
        if renderer is not None:
            return renderer.html(spec, size, mutate_js)
        with Renderer() as r:
            return r.html(spec, size, mutate_js)
    if low.endswith(".pdf"):
        return _pdf_page(spec, 1, size)
    return Image.open(spec).convert("RGB")


def pack_canvas(pack_dir):
    import json
    try:
        m = json.load(open(os.path.join(pack_dir, "design-system.json"), encoding="utf-8"))
        c = m.get("canvas") or {}
        return int(c.get("width", 1920)), int(c.get("height", 1080))
    except (OSError, ValueError):
        return 1920, 1080


def pack_of(path):
    """The pack folder a template or fixture sits in (the nearest design-system.json)."""
    d = os.path.dirname(os.path.abspath(path))
    while d != os.path.dirname(d):
        if os.path.isfile(os.path.join(d, "design-system.json")):
            return d
        d = os.path.dirname(d)
    return None
