#!/usr/bin/env python3
"""
Rebuild the conformance kit's reference deck and its reference QA result.

    python3 conformance/build_reference.py            rewrite reference/ and reference-qa.json
    python3 conformance/build_reference.py --check    exit 1 when reference/ is not what the
                                                      pack's templates give now

The reference is the finished copy of the sample request (sample/request.md): seven slides of
the ACME pack, each made by new_slide.py from the template that carries that part of the story,
with the template's own copy (the ACME templates tell this exact story). `reference-qa.json` is
`qa.py --deck-dir --json` on it, normalised (conformance_lib.normalise_qa); run_conformance.py
must reproduce it exactly, which proves the engine, the pack and the browser are the ones the
kit was made with.

Re-run it after an ACME template changes, and commit both.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import conformance_lib as lib  # noqa: E402

SLIDES = lib.SLIDES


def build(out, pack):
    os.makedirs(out, exist_ok=True)
    lib.write_state(out, pack, slides=[])
    env = lib.env(pack)
    for n, stem, slug, _focal in SLIDES:   # one new_slide.py call per slide, as the designer makes them
        p = subprocess.run([sys.executable, os.path.join(lib.SCRIPTS, "new_slide.py"), "--deck-dir", out,
                            "--template", stem, "--n", f"{n:02d}", "--slug", slug],
                           capture_output=True, text=True, env=env)
        if p.returncode:
            sys.exit(f"new_slide.py {stem}: {p.stderr[-400:]}")
    lib.write_state(out, pack, slides=[{"n": n, "file": f"{n:02d}-{slug}.html", "template": stem, "status": "written"}
                                       for n, stem, slug, _focal in SLIDES])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    pack = lib.acme_pack()
    if not pack:
        print("SKIP  the ACME pack is not in this checkout (packs/acme or imprimatur/design-system)")
        return 0
    tmp = tempfile.mkdtemp(prefix="imprimatur-ref-")
    try:
        fresh = os.path.join(tmp, "reference")
        build(fresh, pack)
        if a.check:
            diff = lib.slide_diff(fresh, lib.REFERENCE)
            for d in diff:
                print(f"FAIL  {d}")
            print("reference matches the pack's templates" if not diff else
                  "rebuild: python3 conformance/build_reference.py, then commit reference/ and reference-qa.json")
            return 1 if diff else 0
        shutil.rmtree(lib.REFERENCE, ignore_errors=True)
        os.makedirs(lib.REFERENCE)
        for f in sorted(os.listdir(fresh)):
            if lib.SLIDE_RE.match(f):
                shutil.copy2(os.path.join(fresh, f), os.path.join(lib.REFERENCE, f))
        work = lib.fresh_copy(tmp, "qa", pack)
        qa = lib.run_qa(work, pack)
        with open(lib.REFERENCE_QA, "w", encoding="utf-8") as f:
            json.dump(lib.normalise_qa(qa), f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"wrote {lib.REFERENCE} ({len(SLIDES)} slides) and {lib.REFERENCE_QA} (pass={qa.get('pass')})")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
