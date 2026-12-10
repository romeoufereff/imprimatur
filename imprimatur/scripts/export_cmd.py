#!/usr/bin/env python3
"""imprimatur export pdf|pptx|html --deck-dir D [--output F] [--no-verify] [-- exporter args]

One command for an export: the exporter, then its verifier. It adds no gate of its own:
every exporter runs the export door first (gates.require_export) and refuses a deck that
fails it, so this command refuses exactly when the exporter would.

Default output: <deck>/<deck folder name>-<YYYY-MM-DD>.<ext>. Arguments after `--` go to
the exporter unchanged (for example `-- --raster-fallback` for pptx).

Exit code: the exporter's when it fails (2 = refused at the door), else the verifier's
(0 = PASS), else 0 with --no-verify.
"""
import argparse
import datetime
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SKILLS = os.path.join(os.path.dirname(HERE), "skills")

# format → (exporter, verifier, the verifier's flag for the exported file)
FORMATS = {
    "pdf": ("pdf-export/scripts/batch_convert.py", "pdf-export/scripts/verify_pdf_export.py", "--pdf"),
    "pptx": ("pptx-export/scripts/html2pptx.py", "pptx-export/scripts/ir_preview.py", "--pptx"),
    "html": ("html-export/scripts/export_html.py", "html-export/scripts/verify_html_export.py", "--html"),
}


def default_output(deck, fmt):
    name = os.path.basename(os.path.normpath(deck))
    return os.path.join(deck, f"{name}-{datetime.date.today().isoformat()}.{fmt}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="imprimatur export",
                                 description="Export a deck through its export door, then verify the file.")
    ap.add_argument("format", choices=sorted(FORMATS))
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--output", help="the file to write (default: <deck>/<deck name>-<date>.<format>)")
    ap.add_argument("--no-verify", action="store_true", help="export only; skip the verifier")
    args = ap.parse_args(argv)

    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    if not os.path.isdir(deck):
        print(f"imprimatur export: no such deck folder: {deck}", file=sys.stderr)
        return 2
    out = os.path.abspath(os.path.expanduser(args.output)) if args.output else default_output(deck, args.format)
    exporter, verifier, flag = FORMATS[args.format]

    r = subprocess.run([sys.executable, os.path.join(SKILLS, exporter),
                        "--deck-dir", deck, "--output", out, *extra])
    if r.returncode != 0:
        print(f"imprimatur export: {args.format} export did not finish (exit {r.returncode}); "
              f"{'refused at the export door' if r.returncode == 2 else 'see the output above'}",
              file=sys.stderr)
        return r.returncode
    if args.no_verify:
        print(f"imprimatur export: {args.format} written to {out} (not verified)")
        return 0
    v = subprocess.run([sys.executable, os.path.join(SKILLS, verifier), "--deck-dir", deck, flag, out])
    verdict = "PASS" if v.returncode == 0 else "FAIL"
    print(f"imprimatur export: {args.format.upper()}  {out}  ·  verify: {verdict}")
    return v.returncode


if __name__ == "__main__":
    sys.exit(main())
