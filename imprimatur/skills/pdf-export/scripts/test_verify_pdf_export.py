#!/usr/bin/env python3
"""Tests for verify_pdf_export.py — the PDF export's one PASS/FAIL command.

A scratch deck is built from fixtures/alpha.html and fixtures/beta.html (copied in as
01-alpha.html and 02-beta.html, with a deck-state.json listing both).

1. (no browser) PDFs drawn with Pillow, checked with --no-render: the right count, size and ink
   PASS; one page short FAILs on count; a page at the wrong DPI FAILs on size; a white page FAILs
   as blank; without deck-state.json the count comes from the [0-9]*.html files batch_convert.py
   would take (index.html and slide-review.html excluded); a missing PDF exits 2.
2. (browser; skipped with --no-browser) a real batch_convert.py export PASSes with every page
   under the MAE bar; the same pages in swapped order FAIL on both; a slide edited after the
   export FAILs on its own page only.

Usage:  python3 skills/pdf-export/scripts/test_verify_pdf_export.py [--no-browser]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import verify_pdf_export as v  # noqa: E402

VERIFY = os.path.join(HERE, "verify_pdf_export.py")
BATCH = os.path.join(HERE, "batch_convert.py")
FIXTURES = os.path.join(HERE, "fixtures")
SLIDES = [("alpha.html", "01-alpha.html"), ("beta.html", "02-beta.html")]


def _canvas():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "scripts"))
    import ds_config
    return ds_config.load().canvas


def make_deck(root, state=True):
    deck = os.path.join(root, "deck")
    os.makedirs(deck)
    # The fixtures are drawn at 1920×1080; the verifier expects the ACTIVE pack's canvas, so
    # the slide box is set to that canvas (a 1280×720 pack failed every size check, 2026-12-15).
    cw, ch = _canvas()
    for src, dst in SLIDES:
        html = open(os.path.join(FIXTURES, src), encoding="utf-8").read()
        html = html.replace("#slide { position: relative; width: 1920px; height: 1080px;",
                            f"#slide {{ position: relative; width: {cw}px; height: {ch}px;", 1)
        open(os.path.join(deck, dst), "w", encoding="utf-8").write(html)
    if state:
        json.dump({"deck": "PDF verify fixture",
                   "slides": [{"n": i, "file": dst, "status": "approved"}
                              for i, (_, dst) in enumerate(SLIDES, 1)]},
                  open(os.path.join(deck, "deck-state.json"), "w"), indent=1)
    return deck


def drawn_pdf(path, pages, canvas, dpi=192, scale=2):
    """A PDF the way pdf_renderer.py writes one: one RGB picture per page at 96 × scale DPI."""
    from PIL import Image, ImageDraw
    imgs = []
    for kind in pages:
        im = Image.new("RGB", (canvas[0] * scale, canvas[1] * scale), "white")
        if kind != "blank":
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, im.width, im.height // 5], fill=(47, 93, 138))
            d.rectangle([im.width // 16, im.height // 2, im.width // 2, im.height * 4 // 5], fill=(232, 238, 245))
        imgs.append(im)
    imgs[0].save(path, format="PDF", resolution=dpi, save_all=True, append_images=imgs[1:])
    return path


def run(*args):
    return subprocess.run([sys.executable, VERIFY] + list(args), capture_output=True, text=True, timeout=600)


def main():
    browser = "--no-browser" not in sys.argv
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {detail[-400:]}"))

    tmp = tempfile.mkdtemp(prefix="verify-pdf-")
    try:
        deck = make_deck(tmp)
        canvas = v.load_ds(deck_dir=deck).canvas
        pt = f"{canvas[0] * 0.75:.0f}×{canvas[1] * 0.75:.0f} pt"

        # ── 1. no browser ──
        good = drawn_pdf(os.path.join(tmp, "good.pdf"), ["ink", "ink"], canvas)
        p = run("--deck-dir", deck, "--pdf", good, "--no-render")
        check(f"right count, {pt}, ink on every page: PASS (exit 0)",
              p.returncode == 0 and p.stdout.rstrip().endswith("PASS"), p.stdout + p.stderr)

        short = drawn_pdf(os.path.join(tmp, "short.pdf"), ["ink"], canvas)
        p = run("--deck-dir", deck, "--pdf", short, "--no-render")
        check("one page for two slides: FAIL on count",
              p.returncode == 1 and "count: 1 page(s) for 2 slide(s) (deck-state.json)" in p.stdout, p.stdout)

        small = drawn_pdf(os.path.join(tmp, "dpi.pdf"), ["ink", "ink"], canvas, dpi=96)
        p = run("--deck-dir", deck, "--pdf", small, "--no-render")
        check("pages at 96 DPI instead of 192: FAIL on size",
              p.returncode == 1 and "page 1:" in p.stdout and "expected" in p.stdout, p.stdout)

        blank = drawn_pdf(os.path.join(tmp, "blank.pdf"), ["ink", "blank"], canvas)
        p = run("--deck-dir", deck, "--pdf", blank, "--no-render")
        check("a white page: FAIL as blank, naming the page",
              p.returncode == 1 and "page 2: blank" in p.stdout and "page 1: blank" not in p.stdout, p.stdout)

        bare = make_deck(os.path.join(tmp, "bare"), state=False)
        for extra in ("index.html", "slide-review.html"):
            shutil.copy(os.path.join(FIXTURES, "alpha.html"), os.path.join(bare, extra))
        files, source = v.deck_slides(bare)
        check("no deck-state.json: the [0-9]*.html files, viewer and harness excluded",
              files == ["01-alpha.html", "02-beta.html"] and "on disk" in source, f"{files} {source}")

        p = run("--deck-dir", deck, "--pdf", os.path.join(tmp, "missing.pdf"))
        check("a missing PDF exits 2", p.returncode == 2, p.stdout)

        p = run("--deck-dir", deck, "--pdf", good, "--no-render", "--json")
        try:
            rep = json.loads(p.stdout)
            ok = rep["ok"] and rep["pages"] == 2 and rep["slides"] == 2 and not rep["rendered"]
        except (ValueError, KeyError):
            ok = False
        check("--json carries the counts and ok", ok, p.stdout)

        # ── 2. browser: a real export ──
        if browser:
            out = os.path.join(tmp, "export.pdf")
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "scripts"))
            from gate_testkit import make_ready      # 1.10: batch_convert.py runs the export door
            make_ready(deck)
            b = subprocess.run([sys.executable, BATCH, "--deck-dir", deck, "--output", out,
                                "--slide-selector", "#slide", "--glob", "[0-9]*.html"],
                               capture_output=True, text=True, timeout=600)
            check("batch_convert.py exports the fixture deck", b.returncode == 0 and os.path.isfile(out),
                  b.stdout + b.stderr)
            rep = v.verify(deck, out, log=lambda *_: None)
            maes = [r.get("mae") for r in rep["rows"]]
            check("a real export PASSes, every page under the MAE bar",
                  rep["ok"] and len(maes) == 2 and all(m is not None and m <= 1.0 for m in maes),
                  json.dumps(rep["fails"]) + f" maes={maes}")
            check("the verify compares each page with the picture the export kept (no second render)",
                  [r.get("ref") for r in rep["rows"]] == ["export", "export"], json.dumps(rep["rows"]))
            fresh = v.verify(deck, out, log=lambda *_: None, fresh=True)
            check("--fresh-render renders every page again, and the export still PASSes",
                  fresh["ok"] and [r.get("ref") for r in fresh["rows"]] == ["fresh", "fresh"], json.dumps(fresh["fails"]))

            from pypdf import PdfReader, PdfWriter
            w = PdfWriter()
            pages = PdfReader(out).pages
            w.add_page(pages[1])
            w.add_page(pages[0])
            swapped = os.path.join(tmp, "swapped.pdf")
            with open(swapped, "wb") as f:
                w.write(f)
            rep = v.verify(deck, swapped, log=lambda *_: None)
            check("pages in swapped order: FAIL on both, by MAE",
                  not rep["ok"] and sum("MAE" in f for f in rep["fails"]) == 2, json.dumps(rep["fails"]))

            beta = os.path.join(deck, "02-beta.html")
            html = open(beta, encoding="utf-8").read()
            open(beta, "w", encoding="utf-8").write(
                html.replace('<div class="side"></div>', "")       # the side panel removed
                    .replace("Beta: the second page", "Beta: edited after export"))
            rep = v.verify(deck, out, log=lambda *_: None)
            check("a slide edited after the export: FAIL on its own page only",
                  not rep["ok"] and len(rep["fails"]) == 1 and rep["fails"][0].startswith("page 2 (02-beta.html): MAE"),
                  json.dumps(rep["fails"]))
            check("… its page alone is rendered fresh; the unchanged one keeps the export's picture",
                  [r.get("ref") for r in rep["rows"]] == ["export", "fresh"], json.dumps(rep["rows"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"{sum(results)}/{len(results)} checks pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
