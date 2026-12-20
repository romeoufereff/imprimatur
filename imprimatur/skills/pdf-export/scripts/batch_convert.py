#!/usr/bin/env python3
"""
Batch-convert a directory of HTML slide files to a merged PDF.

Usage:
    python batch_convert.py --deck-dir /path/to/slides/ --output deck.pdf
    python batch_convert.py --deck-dir /path/to/slides/ --output deck.pdf --slide-selector .slide
    python batch_convert.py --deck-dir /path/to/slides/ --output deck.pdf --scale 1 --debug

The script:
  1. Finds all .html files in --deck-dir (sorted alphabetically).
  2. Renders each to a temporary per-slide PDF via pdf_renderer.py.
  3. Merges all per-slide PDFs into --output using PyPDF2.
  4. Cleans up the temporary per-slide PDFs.

One server and one browser render every slide (pdf_renderer.SlideRenderer). Each page's picture
is kept in <deck>/scratch/pdf-export/ with pages.json — the PDF's sha256, the render settings and,
per slide, the sha256 of every local file its render loaded — so verify_pdf_export.py compares
each page with the very picture the export placed on it instead of rendering the deck again.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

# Allow importing sibling scripts
sys.path.insert(0, str(Path(__file__).parent))

from pdf_renderer import SlideRenderer, render_pdf


def _require_export(deck_dir, who):
    """The export door (scripts/gates.py): refuses with exit 2 unless the deck passes every
    check export requires, and also when the check cannot run. Hooks or no hooks."""
    import os as _os
    probe = _os.path.dirname(_os.path.abspath(__file__))
    while not _os.path.isfile(_os.path.join(probe, "scripts", "_paths.py")):
        parent = _os.path.dirname(probe)
        if parent == probe:
            probe = _os.environ.get("IMPRIMATUR_ROOT", "")
            break
        probe = parent
    try:
        sys.path.insert(0, _os.path.join(probe, "scripts"))
        import gates
    except Exception as e:  # noqa: BLE001 — fail closed: no door, no export
        sys.exit(f"{who}: BLOCKED — the export check cannot run ({e}); run imprimatur doctor")
    gates.require_export(deck_dir, who)


def main():
    parser = argparse.ArgumentParser(description="Batch HTML→PDF converter")
    parser.add_argument("--deck-dir", required=True, help="Directory containing HTML slide files")
    parser.add_argument("--output", required=True, help="Output merged PDF path")
    parser.add_argument("--slide-selector", default="#slide", help="CSS selector for the slide element (default: #slide)")
    parser.add_argument("--scale", type=int, default=2, help="device_scale_factor: 2=retina (default), 1=standard")
    # Default: the deck's pack canvas. A slide scales itself to fill the window, so a 1280×720
    # pack captured in a 1920×1080 window came out 1.5× too large (1440×810 pt pages, 2026-12-15).
    parser.add_argument("--viewport-width", type=int, default=None, help="default: the pack canvas width")
    parser.add_argument("--viewport-height", type=int, default=None, help="default: the pack canvas height")
    parser.add_argument("--glob", default="[0-9]*.html", help="Glob pattern for slide files (default: [0-9]*.html, the numbered slides; a deck folder also holds index.html and exported .html files)")
    parser.add_argument("--keep-individual", action="store_true", help="Keep per-slide PDFs after merging")
    parser.add_argument("--debug", action="store_true", help="Save debug PNG alongside each PDF")
    args = parser.parse_args()

    deck_dir = Path(args.deck_dir)
    if not deck_dir.is_dir():
        print(f"❌ --deck-dir not found: {deck_dir}")
        sys.exit(1)
    _require_export(str(deck_dir.resolve()), "batch_convert.py")

    # Never treat the deck viewer or the review harness as slides, even under a wide --glob
    # ('*.html' also matches exported single-file decks: the default is '[0-9]*.html').
    NON_SLIDES = {"index.html", "slide-review.html"}
    slides = [p for p in sorted(deck_dir.glob(args.glob)) if p.name not in NON_SLIDES]
    if not slides:
        print(f"❌ No slide files matching '{args.glob}' in {deck_dir}")
        sys.exit(1)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    viewport = {"width": args.viewport_width, "height": args.viewport_height}
    if viewport["width"] is None or viewport["height"] is None:
        try:
            import ds_config  # on sys.path once the export door has run
            cw, ch = ds_config.load(deck_dir=str(deck_dir.resolve())).canvas
        except Exception as e:  # noqa: BLE001 — say so, then fall back to the 16:9 default
            print(f"⚠️  pack canvas unreadable ({e}); using 1920×1080")
            cw, ch = 1920, 1080
        viewport = {"width": viewport["width"] or cw, "height": viewport["height"] or ch}

    print(f"📄 Converting {len(slides)} slides to PDF...\n")

    # Use a temp dir for individual slide PDFs unless user wants to keep them
    if args.keep_individual:
        slide_pdf_dir = output_path.parent / (output_path.stem + "_slides")
        slide_pdf_dir.mkdir(exist_ok=True)
        cleanup = False
    else:
        _tmpdir = tempfile.TemporaryDirectory()
        slide_pdf_dir = Path(_tmpdir.name)
        cleanup = True

    # the pictures each page is made of, kept for verify_pdf_export.py (pages.json says which PDF)
    keep_dir = deck_dir.resolve() / "scratch" / "pdf-export"
    keep_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = keep_dir / "pages.json"
    if manifest_path.exists():
        manifest_path.unlink()          # a run that fails half way leaves no manifest for the pictures it did not write
    try:
        from page_ready import fingerprint      # the engine's scripts/ (on the path once the export door has run)
    except ImportError:
        fingerprint = None
    pages = []

    slide_pdfs = []
    with SlideRenderer(scale=args.scale, viewport=viewport) as renderer:
        for i, html_path in enumerate(slides, 1):
            out_pdf = slide_pdf_dir / f"{i:02d}-{html_path.stem}.pdf"
            png = keep_dir / f"{i:02d}-{html_path.stem}.png"
            print(f"[{i:2d}/{len(slides)}] {html_path.name}...", end=" ", flush=True)
            try:
                render_pdf(
                    html_path=str(html_path),
                    output_path=str(out_pdf),
                    slide_selector=args.slide_selector,
                    scale=args.scale,
                    viewport=viewport,
                    debug=args.debug,
                    renderer=renderer,
                    keep_png=str(png),
                )
                size_kb = out_pdf.stat().st_size / 1024
                print(f"✓ ({size_kb:.1f}KB)")
                slide_pdfs.append(out_pdf)
                pages.append({"slide": html_path.name, "png": png.name,
                              "inputs": fingerprint(renderer.last_inputs) if fingerprint else {}})
            except Exception as e:
                print(f"✗\n  Error: {e}")
                if cleanup:
                    _tmpdir.cleanup()
                sys.exit(1)

    print(f"\n✨ All slides rendered.\n")
    print(f"🔗 Merging {len(slide_pdfs)} PDFs...")

    try:
        from PyPDF2 import PdfMerger
        merger = PdfMerger()
        for pdf in slide_pdfs:
            merger.append(str(pdf))
        merger.write(str(output_path))
        merger.close()
        size_mb = output_path.stat().st_size / 1024 / 1024
        print(f"✅ Merged → {output_path} ({size_mb:.1f}MB)")
    except ImportError:
        # Fallback: try pypdf (newer name for PyPDF2)
        try:
            from pypdf import PdfMerger
            merger = PdfMerger()
            for pdf in slide_pdfs:
                merger.append(str(pdf))
            merger.write(str(output_path))
            merger.close()
            size_mb = output_path.stat().st_size / 1024 / 1024
            print(f"✅ Merged → {output_path} ({size_mb:.1f}MB)")
        except ImportError:
            print("⚠️  PyPDF2/pypdf not installed. Per-slide PDFs are at:")
            for pdf in slide_pdfs:
                print(f"   {pdf}")
            print("\nInstall with: pip install PyPDF2")
            if cleanup:
                cleanup = False  # don't delete them

    if cleanup:
        _tmpdir.cleanup()

    if output_path.exists() and fingerprint and len(pages) == len(slides):
        h = hashlib.sha256(output_path.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps({
            "pdf": os.path.abspath(str(output_path)), "pdf_sha256": h, "scale": args.scale,
            "selector": args.slide_selector, "viewport": [viewport["width"], viewport["height"]],
            "pages": pages}, indent=1), encoding="utf-8")

    if args.keep_individual:
        print(f"📁 Per-slide PDFs kept at: {slide_pdf_dir}")


if __name__ == "__main__":
    main()
