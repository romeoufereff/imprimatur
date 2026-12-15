#!/usr/bin/env python3
"""The single-file export of a STATIC deck (no motion): build, export, verify.

    python3 test_export_static.py [--keep DIR]

A deck that said no to motion at intake, or whose pack declares no `motion` block, gets
assemble_deck.py's plain viewer. Until 2026-12-14 export_html.py stopped on it with
"window.__DECK not found in index.html", so no deck on such a pack (minimalist, game-studio)
had a single-file export at all.

Like test_export_carry.py this calls export_html.build() itself, without the export gate, on
the scratch deck it builds in a temporary folder only (see that file for why).

The deck: three slides from the active pack's first three templates, deck-state motion off,
assembled (offline). Checks
  viewer   index.html is the plain viewer (no window.__DECK)
  export   export_html.build() writes the file; it carries every slide and no window.__DECK
  verify   verify_html_export.py passes: no request, no console error, every slide within its
           threshold of the static render, arrow keys forward and back, ?static=1
Needs node (the Tailwind CLI) and Playwright: prints "skipped" and exits 0 without them.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SCRIPTS = os.path.join(PLUGIN, "scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-800:]}" if detail and not ok else ""))


def run(args, env=None):
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=900, env=env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", help="build the deck here and leave it")
    a = ap.parse_args()
    if not shutil.which("node"):
        print("skipped: no node (the Tailwind CLI)")
        return 0
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("skipped: no playwright")
        return 0
    from ds_config import load
    ds = load()
    stems = sorted(os.path.splitext(f)[0] for f in os.listdir(ds.templates_dir) if f.endswith(".html"))[:3]
    root = a.keep or tempfile.mkdtemp(prefix="export-static-")
    os.makedirs(root, exist_ok=True)
    try:
        deck = os.path.join(root, "deck")
        shutil.rmtree(deck, ignore_errors=True)
        os.makedirs(deck)
        env = dict(os.environ, DECK_DESIGN_SYSTEM=ds.root)
        files = []
        for n, stem in enumerate(stems, 1):
            p = run([os.path.join(SCRIPTS, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(n), "--slug", f"static-{n}"], env=env)
            if p.returncode:
                check(f"new_slide {stem}", False, p.stderr)
                return 1
            files.append(f"{n:02d}-static-{n}.html")
        state = {"deck": "Static export test", "design_system": ds.root, "motion": {"enabled": False},
                 "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": t, "visual": "none"}
                            for n, (f, t) in enumerate(zip(files, stems), 1)]}
        json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
        p = run([os.path.join(SCRIPTS, "assemble_deck.py"), "--deck-dir", deck], env=env)
        if p.returncode == 2:
            print("skipped: assemble_deck.py could not make the deck offline (Tailwind CLI)")
            return 0
        idx = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
        check("viewer: a deck without motion gets the plain viewer", p.returncode == 0 and "window.__DECK" not in idx, p.stdout + p.stderr)

        import export_html
        out = os.path.join(root, "static.html")
        os.environ["DECK_DESIGN_SYSTEM"] = ds.root
        try:
            size, n, _assets = export_html.build(deck, out)
            built = True
        except SystemExit as e:
            built, size, n = False, 0, 0
            check("export: export_html.build() writes a static deck's file", False, f"exit {e.code}")
        if built:
            page = open(out, encoding="utf-8").read()
            check("export: one file with every slide, no window.__DECK, no src to a sibling slide",
                  n == len(files) and all(f in page for f in files) and "window.__DECK" not in page
                  and 'src="01-' not in page and size > 0, (n, size))
            v = run([os.path.join(HERE, "verify_html_export.py"), "--deck-dir", deck, "--html", out], env=env)
            check("verify: verify_html_export.py PASSes the static export (offline, faithful, keys, ?static=1)",
                  v.returncode == 0 and v.stdout.strip().endswith("PASS"), v.stdout[-1200:] + v.stderr[-400:])
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
