"""HTML → PDF via Playwright element screenshot (bypasses print-media relayout).

One server and one browser for a whole export (SlideRenderer): until 2026-12 every slide started
its own HTTP server, Playwright driver and Chromium (render_png() per slide), about 3 s a slide
before anything was drawn. render_png() and render_pdf() keep their one-slide form for callers
that render one slide; batch_convert.py opens a SlideRenderer once and passes it in.
"""

import io
import os
import sys
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from server import start_http_server

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "scripts"))
try:
    from charts_still import still_charts  # noqa: E402  (the engine's scripts/)
except ImportError:            # this skill copied without the engine beside it: charts play as they are
    def still_charts(target):
        return target
try:
    from page_ready import goto_ready, loaded_files  # noqa: E402  (the engine's scripts/: load, then styles, fonts, images, charts)
except ImportError:            # this skill copied without the engine beside it: the old waits
    def goto_ready(page, url, timeout=None):
        page.goto(url, wait_until="networkidle", timeout=timeout)
        page.evaluate("document.fonts.ready || Promise.resolve()")
        time.sleep(0.5)

    def loaded_files(page, base_url=None):
        return []

TW_JS = """
() => {
  const styles = [...document.querySelectorAll('style')];
  const links  = [...document.querySelectorAll('link')];
  const hasTw  = styles.some(s =>
    s.textContent.includes('--tw-') ||
    s.textContent.includes('tailwind')
  );
  const hasCss = styles.length > 0 || links.length > 0;
  return hasTw || hasCss;
}
"""


class SlideRenderer:
    """One HTTP server (serving the filesystem root, so absolute-path @font-face URLs resolve), one
    Chromium and one context (viewport, device scale) for every slide of a run. Each slide gets a
    page of its own, closed after its shot.

        with SlideRenderer(scale=2, viewport={"width": 1920, "height": 1080}) as r:
            png = r.png("deck/01-cover.html")
            r.last_inputs        # the local files that render loaded (the slide, its CSS, fonts, images)
    """

    def __init__(self, scale=2, viewport=None):
        self.scale = scale
        self.viewport = viewport or {"width": 1920, "height": 1080}
        self.last_inputs = []
        self._pw = self._browser = self._context = self._httpd = None

    def __enter__(self):
        # Serve from filesystem root so absolute-path @font-face src URLs resolve.
        # Without this, Playwright 404s on fonts → falls back to system font with
        # different metrics → text overflows slide boundary → clipping artifacts.
        self._httpd, _, self.base_url = start_http_server("/", port=0)
        try:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch()
            self._context = self._browser.new_context(viewport=self.viewport, device_scale_factor=self.scale)
        except Exception:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        for close in (lambda: self._browser and self._browser.close(), lambda: self._pw and self._pw.stop(),
                      lambda: self._httpd and self._httpd.shutdown()):
            try:
                close()
            except Exception:      # noqa: BLE001 — tearing down: nothing left to save
                pass
        self._pw = self._browser = self._context = self._httpd = None

    def png(self, html_path, slide_selector="#slide"):
        """The slide element's screenshot (PNG bytes) exactly as render_pdf() places it on its page."""
        url = f"{self.base_url}{Path(html_path).absolute()}"
        page = self._context.new_page()
        try:
            still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)

            # Emulate screen media BEFORE loading — Tailwind generates utility classes
            # based on the active media type at render time.
            page.emulate_media(media="screen")

            page.on(
                "console",
                lambda msg: print(f"  [browser {msg.type}] {msg.text}")
                if "error" in msg.type.lower()
                else None,
            )
            page.on("pageerror", lambda err: print(f"  [page error] {err}"))

            # `load`, then the page is ready: styles applied (the Tailwind runtime's sheet too),
            # nothing in flight, fonts in, images decoded, charts drawn (page_ready.py).
            goto_ready(page, url, timeout=60000)

            # Wait for Tailwind CDN to inject its generated <style> block.
            try:
                page.wait_for_function(TW_JS, timeout=10000)
            except Exception:
                print("  ⚠️  Tailwind/CSS detection timeout — continuing anyway")

            # Force a layout flush (page_ready already waited for the fonts and two frames).
            page.evaluate("document.body.offsetHeight")

            slide_el = page.query_selector(slide_selector)
            if slide_el is None:
                print(f"  ⚠️  Selector '{slide_selector}' not found — falling back to viewport screenshot")
                png_bytes = page.screenshot(full_page=False)
            else:
                png_bytes = slide_el.screenshot()
            self.last_inputs = sorted(set(loaded_files(page, self.base_url)) | {str(Path(html_path).absolute())})
        finally:
            page.close()
        return png_bytes


def render_pdf(
    html_path: str,
    output_path: str,
    slide_selector: str = "#slide",
    scale: int = 2,
    viewport: dict = None,
    debug: bool = False,
    renderer: "SlideRenderer" = None,
    keep_png: str = None,
) -> None:
    """
    Render a single HTML file to PDF using a Playwright element screenshot.
    The screenshot itself is SlideRenderer.png(); verify_pdf_export.py compares each page with
    that same picture (kept by batch_convert.py) or, when it has none, with a fresh render by the
    same function, so the check and the export cannot drift apart.

    Why element screenshot instead of page.pdf():
    - page.pdf() always switches Chromium to print media internally, even after
      emulate_media("screen"). This re-layout breaks gradient text clipping,
      text wrapping in long headings, and custom font metrics.
    - Element screenshot captures the element in screen mode — exactly what the
      browser shows — then Pillow converts the PNG to a PDF page at the correct DPI.

    Args:
        html_path: Path to the HTML slide file.
        output_path: Destination PDF path.
        slide_selector: CSS selector for the slide container (default: "#slide").
        scale: device_scale_factor. 2 = retina (3840x2160 → 192 DPI → 20in×11.25in).
        viewport: Browser viewport dict. Defaults to {"width": 1920, "height": 1080}.
        debug: If True, also saves a PNG alongside the PDF for inspection.
        renderer: an open SlideRenderer (its scale and viewport win); None renders this slide alone.
        keep_png: a path to keep the page's picture at (verify_pdf_export.py compares against it).
    """
    if renderer is not None:
        png_bytes = renderer.png(html_path, slide_selector=slide_selector)
    else:
        png_bytes = render_png(html_path, slide_selector=slide_selector, scale=scale, viewport=viewport)
    if keep_png:
        with open(keep_png, "wb") as f:
            f.write(png_bytes)

    # PNG → PDF via Pillow.
    # scale=2 → image is 2× viewport pixels → DPI = 96 × 2 = 192
    # At 192 DPI a 3840×2160 image = 20in × 11.25in (correct 16:9 slide size).
    dpi = 96 * (renderer.scale if renderer is not None else scale)
    img = Image.open(io.BytesIO(png_bytes))

    if debug:
        debug_png = str(output_path).replace(".pdf", "_debug.png")
        img.save(debug_png)
        print(f"  🔍 Debug PNG saved: {debug_png}")

    img.convert("RGB").save(output_path, format="PDF", resolution=dpi)


def render_png(
    html_path: str,
    slide_selector: str = "#slide",
    scale: int = 2,
    viewport: dict = None,
) -> bytes:
    """One slide alone: a SlideRenderer opened and closed for it."""
    with SlideRenderer(scale=scale, viewport=viewport) as r:
        return r.png(html_path, slide_selector=slide_selector)
