#!/usr/bin/env python3
"""imprimatur export pdf|pptx|html|mp4 --deck-dir D [--output F] [--no-verify] [-- exporter args]

One command for an export: the exporter, then its verifier. It adds no gate of its own:
every exporter runs the export door first (gates.require_export) and refuses a deck that
fails it, so this command refuses exactly when the exporter would.

Default output: <deck>/<deck folder name>-<YYYY-MM-DD>.<ext>. Arguments after `--` go to
the exporter unchanged (for example `-- --raster-fallback` for pptx).

Exit code: the exporter's when it fails (2 = refused at the door), else the verifier's
(0 = PASS), else 0 with --no-verify.

The export is recorded in <deck>/deck-metadata.json: `exports.<format>` names the file (relative
to the deck when it is inside it), as phase-10-export.md § Record the artifacts asks, once the
verifier passed or was skipped with --no-verify; `export_runs.<format>` keeps the last run of
every format with its size, verdict and time, a failed one too. Until 2026-12-14 nothing wrote
the record, and an agent had to remember to.
"""
import argparse
import datetime
import json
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
    # the video (H11): the exporter checks its own landings and cuts; `--verify` runs that check again on the file
    "mp4": ("html-export/scripts/export_video.py", "html-export/scripts/export_video.py", "--verify"),
}


def default_output(deck, fmt):
    name = os.path.basename(os.path.normpath(deck))
    return os.path.join(deck, f"{name}-{datetime.date.today().isoformat()}.{fmt}")


def record_export(deck, fmt, out, verify):
    """deck-metadata.json → exports.<fmt> (the file, when the verifier passed or did not run)
    and export_runs.<fmt> (every run). Under the deck lock; never fails the export."""
    try:
        sys.path.insert(0, HERE)
        from gates import _lock
    except Exception:                       # (a copy of this script without gates.py beside it)
        import contextlib
        _lock = lambda d: contextlib.nullcontext()  # noqa: E731
    try:
        rel = os.path.relpath(out, deck)
        name = out if rel.startswith("..") else rel
        with _lock(deck):
            path = os.path.join(deck, "deck-metadata.json")
            meta = {}
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    meta = json.load(f) or {}
            if verify in ("PASS", "not run"):
                exports = meta.get("exports") if isinstance(meta.get("exports"), dict) else {}
                exports[fmt] = name
                meta["exports"] = exports
            runs = meta.get("export_runs") if isinstance(meta.get("export_runs"), dict) else {}
            runs[fmt] = {"file": name, "bytes": os.path.getsize(out) if os.path.isfile(out) else None, "verify": verify,
                         "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            meta["export_runs"] = runs
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, ensure_ascii=False)
                f.write("\n")
            os.replace(tmp, path)
        return True
    except (OSError, ValueError) as e:
        print(f"imprimatur export: warning: could not record the export in deck-metadata.json ({e})", file=sys.stderr)
        return False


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
    if not os.path.isfile(out):
        # (the video without ffmpeg: the frames are there, the file is not — nothing to record)
        print(f"imprimatur export: {args.format} export left no {out} (see the output above)", file=sys.stderr)
        return 1
    if args.no_verify:
        record_export(deck, args.format, out, "not run")
        print(f"imprimatur export: {args.format} written to {out} (not verified)")
        return 0
    v = subprocess.run([sys.executable, os.path.join(SKILLS, verifier), "--deck-dir", deck, flag, out])
    verdict = "PASS" if v.returncode == 0 else "FAIL"
    record_export(deck, args.format, out, verdict)
    print(f"imprimatur export: {args.format.upper()}  {out}  ·  verify: {verdict}"
          + ("" if verdict == "PASS" else "  (not recorded under exports: the file failed its verify)"))
    return v.returncode


if __name__ == "__main__":
    sys.exit(main())
