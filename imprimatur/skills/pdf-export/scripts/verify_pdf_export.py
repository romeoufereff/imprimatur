#!/usr/bin/env python3
"""verify_pdf_export.py: prove a batch_convert.py PDF is the deck, page for page.

    python3 verify_pdf_export.py --deck-dir <deck> --pdf <export.pdf> [--max-mae 1.0] [--json]
    python3 verify_pdf_export.py --deck-dir <deck> --pdf <export.pdf> --no-render   # 1-3 only

Checks, every one scripted (no viewer, no macOS tool):
  1. count  — pages == the deck's slides: deck-state.json `slides[]` (the slide list of record),
              else the `[0-9]*.html` files batch_convert.py would pick up. An orphan slide left on
              disk, or a slide that failed to render, shows up here.
  2. size   — every page is the pack's canvas at the export's DPI: points = pixels / DPI × 72
              with pixels = canvas × scale and DPI = 96 × scale, so canvas × 0.75 pt at any
              scale (1920×1080 → 1440×810 pt). Tolerance 0.5 pt.
  3. blank  — each page image carries ink: the evidence gate's rule from blind_crit.py
              (BLANK_MIN_FRACTION of pixels away from the dominant colour, ± BLANK_TOL).
  4. match  — each page image against the picture of its slide: the one the export itself
              rendered and kept (batch_convert.py → <deck>/scratch/pdf-export/pages.json), when
              that record is of THIS PDF (its sha256), at the same scale, selector and viewport,
              and every local file the render loaded (the slide, its stylesheet, fonts, images) is
              unchanged since; else a fresh render by pdf_renderer (the function the export used).
              --fresh-render always renders. MAE as in check_motion.py and verify_html_export.py
              (mean absolute channel difference, 0-255), bar --max-mae (default 1.0,
              verify_html_export.py's). The page is JPEG-encoded by Pillow, which costs about
              0.2-0.7 on a real deck; the wrong slide on a page scores 10+. Until 2026-12 every
              page was rendered again here, one browser per page (43 s on 11 slides).

Output: one line per page, then PASS or FAIL with the reasons (or --json). Exit 0 only when every
check passes; 2 when the PDF or deck cannot be read.
"""
import argparse
import contextlib
import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _plugin_scripts():
    probe = HERE
    while not os.path.isfile(os.path.join(probe, "scripts", "_paths.py")):
        parent = os.path.dirname(probe)
        if parent == probe:
            probe = os.environ.get("IMPRIMATUR_ROOT", "")
            if not os.path.isfile(os.path.join(probe, "scripts", "_paths.py")):
                raise RuntimeError(f"No scripts/_paths.py found above {HERE}; set IMPRIMATUR_ROOT")
            break
        probe = parent
    return os.path.join(probe, "scripts")


sys.path.insert(0, _plugin_scripts())
from blind_crit import BLANK_MIN_FRACTION, blank_fraction  # noqa: E402
from ds_config import load as load_ds  # noqa: E402

SIZE_TOL_PT = 0.5
NON_SLIDES = {"index.html", "slide-review.html"}   # batch_convert.py's own exclusions


def deck_slides(deck_dir):
    """The slide files the PDF should hold, in order."""
    try:
        state = json.load(open(os.path.join(deck_dir, "deck-state.json"), encoding="utf-8"))
        slides = sorted((s for s in state.get("slides") or [] if isinstance(s, dict) and s.get("file")),
                        key=lambda s: s.get("n", 0))
        if slides:
            return [s["file"] for s in slides], "deck-state.json"
    except (OSError, ValueError):
        pass
    files = sorted(os.path.basename(p) for p in glob.glob(os.path.join(deck_dir, "[0-9]*.html")))
    return [f for f in files if f not in NON_SLIDES], "[0-9]*.html on disk"


def mae(img_a, img_b):
    """check_motion.py / verify_html_export.py: mean absolute channel difference, 0-255."""
    from PIL import ImageChops, ImageStat
    a, b = img_a.convert("RGB"), img_b.convert("RGB")
    if a.size != b.size:
        return 255.0
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3.0


def page_image(page):
    """The one picture batch_convert.py put on the page (largest, if there are several)."""
    imgs = page.images
    if not imgs:
        return None
    return max((i.image for i in imgs), key=lambda im: im.width * im.height)


def kept_pictures(deck_dir, pdf_path, scale, selector, viewport):
    """{slide file: png path} the export kept for exactly this PDF, settings and inputs (pages.json
    by batch_convert.py); {} when there is no such record. A slide whose render inputs changed
    since the export is left out (it is rendered fresh)."""
    import hashlib
    rec = os.path.join(deck_dir, "scratch", "pdf-export", "pages.json")
    try:
        man = json.load(open(rec, encoding="utf-8"))
        with open(pdf_path, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
    except (OSError, ValueError):
        return {}
    if (man.get("pdf_sha256") != sha or man.get("scale") != scale or man.get("selector") != selector
            or list(man.get("viewport") or []) != list(viewport)):
        return {}
    try:
        from page_ready import fingerprint_holds
    except ImportError:
        return {}
    out = {}
    for p in man.get("pages") or []:
        png = os.path.join(os.path.dirname(rec), p.get("png") or "")
        if p.get("slide") and os.path.isfile(png) and fingerprint_holds(p.get("inputs") or {}):
            out[p["slide"]] = png
    return out


def verify(deck_dir, pdf_path, max_mae=1.0, render=True, selector="#slide", scale=2, log=print, fresh=False):
    from PIL import Image
    try:
        from pypdf import PdfReader
    except ImportError:  # batch_convert.py accepts either
        from PyPDF2 import PdfReader

    deck_dir, pdf_path = os.path.abspath(deck_dir), os.path.abspath(pdf_path)
    ds = load_ds(deck_dir=deck_dir)
    cw, ch = ds.canvas
    want_pt = (cw * 72 / 96, ch * 72 / 96)
    files, source = deck_slides(deck_dir)
    pages = PdfReader(pdf_path).pages
    fails, rows = [], []

    if len(pages) != len(files):
        fails.append(f"count: {len(pages)} page(s) for {len(files)} slide(s) ({source})")

    kept = {} if (fresh or not render) else kept_pictures(deck_dir, pdf_path, scale, selector, (cw, ch))
    stack = contextlib.ExitStack()
    renderer = []                     # one browser for every page rendered fresh, opened on the first

    def render_png(path, slide_selector, scale, viewport):
        if not renderer:
            from pdf_renderer import SlideRenderer
            renderer.append(stack.enter_context(SlideRenderer(scale=scale, viewport=viewport)))
        return renderer[0].png(path, slide_selector=slide_selector)
    if not render:
        render_png = None

    for i, page in enumerate(pages):
        name = files[i] if i < len(files) else None
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        row = {"page": i + 1, "slide": name, "size_pt": [round(w, 2), round(h, 2)]}
        if abs(w - want_pt[0]) > SIZE_TOL_PT or abs(h - want_pt[1]) > SIZE_TOL_PT:
            fails.append(f"page {i + 1}: {w:.1f}×{h:.1f} pt, expected {want_pt[0]:.1f}×{want_pt[1]:.1f} "
                         f"(canvas {cw}×{ch} × 0.75)")
        img = page_image(page)
        if img is None:
            fails.append(f"page {i + 1}: no image on the page")
            rows.append(row)
            continue
        ink = blank_fraction(img.convert("RGB"))
        row["ink"] = round(ink, 5)
        if ink < BLANK_MIN_FRACTION:
            fails.append(f"page {i + 1}: blank — {ink * 100:.3f} % of pixels differ from the background")
        if render_png and name:
            if name in kept:
                ref = Image.open(kept[name])
                row["ref"] = "export"
            else:
                with contextlib.redirect_stderr(io.StringIO()):   # the font server logs every GET
                    ref = Image.open(io.BytesIO(render_png(os.path.join(deck_dir, name),
                                                           slide_selector=selector, scale=scale,
                                                           viewport={"width": cw, "height": ch})))
                row["ref"] = "fresh"
            m = mae(img, ref)
            row["mae"] = round(m, 4)
            if img.size != ref.size:
                fails.append(f"page {i + 1}: image {img.width}×{img.height}, "
                             f"{'the export' + chr(39) + 's picture' if row['ref'] == 'export' else 'fresh render'} "
                             f"{ref.width}×{ref.height} (exported at another --scale?)")
            elif m > max_mae:
                fails.append(f"page {i + 1} ({name}): MAE {m:.3f} > {max_mae} against "
                             + ("the picture the export rendered" if row["ref"] == "export" else "a fresh render"))
        rows.append(row)
        log(f"  page {i + 1:>2}  {name or '(no slide)':<36} {w:.0f}×{h:.0f} pt  ink {row['ink']:.4f}"
            + (f"  MAE {row['mae']:.3f}" if "mae" in row else ""))
    stack.close()
    return {"pdf": pdf_path, "deck": deck_dir, "pages": len(pages), "slides": len(files),
            "slide_source": source, "page_pt": list(want_pt), "max_mae": max_mae,
            "rendered": bool(render_png), "rows": rows, "fails": fails, "ok": not fails}


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--max-mae", type=float, default=1.0)
    ap.add_argument("--slide-selector", default="#slide")
    ap.add_argument("--scale", type=int, default=2, help="the --scale the export used (default 2)")
    ap.add_argument("--no-render", action="store_true", help="count, size and blank only (no browser)")
    ap.add_argument("--fresh-render", action="store_true",
                    help="compare every page with a fresh render, not with the picture the export kept")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not os.path.isfile(a.pdf):
        print(f"FAIL\n  no such PDF: {a.pdf}")
        return 2
    if not os.path.isdir(a.deck_dir):
        print(f"FAIL\n  no such deck folder: {a.deck_dir}")
        return 2
    rep = verify(a.deck_dir, a.pdf, a.max_mae, render=not a.no_render, selector=a.slide_selector,
                 scale=a.scale, log=(lambda *_: None) if a.json else print, fresh=a.fresh_render)
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print(f"{rep['pages']} page(s), {rep['slides']} slide(s) ({rep['slide_source']}), "
              f"page {rep['page_pt'][0]:.0f}×{rep['page_pt'][1]:.0f} pt"
              + ("" if rep["rendered"] else ", match not checked (--no-render)"))
        print("PASS" if rep["ok"] else "FAIL\n  " + "\n  ".join(rep["fails"]))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
