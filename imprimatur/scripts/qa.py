#!/usr/bin/env python3
"""
One-call slide QA wrapper — design-system agnostic (WP1).

Runs the full mechanical audit on one or more slide files in a single command:

    1. validate.py         — grep-level brand rules (tokens, font floors, scaler,
                              head-identity — imported directly, no subprocess)
    2. render_checks.py    — ONE Chromium launch for every file: overflow +
                              collisions (every file), paint (bespoke/chart/pipeline
                              visuals, or unconditionally with no deck-state.json),
                              contrast, computed AND pixel-sampled over gradients/
                              images (`gradient_contrast`); both always computed. A
                              computed ratio below WCAG AA gates every run, a --files
                              chunk run included (since 2026-12-14); the sampled rows
                              gate only a whole-deck run — --deck-dir without --files —
                              or with --contrast, and a chunk run reports them — see
                              --contrast below. Until 2026-10-06 the sampled rows
                              were never counted, so a slide could carry
                              `gradient_contrast[].fail: true` and still `pass: true`.
    3. optional WebKit render via deck-review/scripts/render.py (--render)

Also, since 2026-11-30: the copy lint (check_copy.py — banned phrases, placeholders, stock names
on every run; device budgets, repeated sentences and dash density on a whole-deck run), the
joins of a motion deck (check_joins.py, whole-deck run: a data-join or data-carry id on one slide only FAILs), the
line-break and type-ramp checks (check_text_layout.py, inside render_checks), and the deck's
waivers.json (waivers.py): a waived finding is printed WAIVED and stops counting; too many
waivers, an unreadable file, or a waiver on a floor check is reported (the first two FAIL).

render_checks.py also runs the diagram checks (check_diagram.py: text leaving its box,
connectors through text, arrow tips, connector contrast, accent stripes, uneven card rows, and the
slide's diagram `vocabulary`, which gates only under rules.enforceDiagramVocabulary), logo
geometry (when the pack declares a `logo` spec) and
pixel-sampled contrast for text over gradients/images, and memoises every result in
<deck>/.qa-cache.json by content hash — so the stop gate, the orchestrator's whole-deck
run and brand-audit's run cost ~0 s for files that have not changed (--no-cache to force).

This replaces the old validate+contrast+overflow+paint quadruple-subprocess (four
Chromium launches per invocation) that made a "manual qa.py re-run" cost 15-30s.

Usage:
    qa.py <slide.html> [<slide2.html> ...]        # explicit files (legacy form)
    qa.py --files a.html b.html ...
    qa.py --deck-dir /path/to/deck                # every NN-*.html in the deck
                                                    # (deck-state.json's slide list,
                                                    # when present, filters out
                                                    # orphan/archived files)
    qa.py <slide.html> --render <deck>/scratch/<agent>/slide.png [--scale 0.5]
    qa.py --deck-dir D --json

Exit code 0 only if every step passes.
"""

import argparse
import glob
import json as jsonlib
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS_DIR)
RENDER = os.path.normpath(os.path.join(
    SCRIPTS_DIR, "..", "skills", "deck-review", "scripts", "render.py"))

import validate  # noqa: E402
import render_checks  # noqa: E402
import check_copy  # noqa: E402
import check_joins  # noqa: E402
import waivers  # noqa: E402
from ds_config import load  # noqa: E402

SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")


def resolve_targets(args):
    """Returns (targets: list[str], deck_dir: str|None)."""
    if args.deck_dir:
        deck_dir = os.path.abspath(args.deck_dir)
        if not os.path.isdir(deck_dir):
            sys.exit(f"error: no such deck dir: {deck_dir}")
        on_disk = sorted(f for f in os.listdir(deck_dir) if SLIDE_RE.match(f))
        state_path = os.path.join(deck_dir, "deck-state.json")
        known = None
        if os.path.isfile(state_path):
            try:
                with open(state_path, encoding="utf-8") as f:
                    data = jsonlib.load(f)
                known = {s["file"] for s in data.get("slides", []) or [] if s.get("file")}
            except Exception:
                known = None
        # deck-state.json's slide list, when present, is the source of truth for
        # WHICH files are live slides — orphan/archived NN-*.html on disk that
        # deck-state.json doesn't know about are silently skipped (WP8).
        # An empty or absent slide list (deck-state.json written at intake, before
        # any slide exists) means "no opinion yet" — fall back to what is on disk.
        names = sorted(known & set(on_disk)) if known else on_disk
        targets = [os.path.join(deck_dir, n) for n in names]
        if args.files:
            # A slide named here is checked, on the deck's slide list or not, and one that is not there is an
            # error: until 2026-12-23 a relative path (`--files deck/03-x.html`) or a slide not logged yet
            # matched nothing, and the run said "nothing to check" with exit 0 — a pass over no slide at all.
            here = {os.path.realpath(os.path.join(deck_dir, n)): os.path.join(deck_dir, n) for n in on_disk}
            targets, wrong = [], []
            for f in args.files:
                hit = next((here[p] for p in (os.path.realpath(os.path.join(deck_dir, f)), os.path.realpath(f)) if p in here), None)
                (targets if hit else wrong).append(hit or f)
            if wrong:
                print(f"error: no such slide in {deck_dir}: {', '.join(wrong)}", file=sys.stderr)
                sys.exit(2)
            targets = sorted(set(targets))
        return targets, deck_dir

    if args.files:
        targets = args.files
    elif args.slides:
        targets = args.slides
    else:
        sys.exit("error: nothing to check — pass FILE(s), --files, or --deck-dir")

    missing = [t for t in targets if not os.path.isfile(t)]
    if missing:
        for m in missing:
            print(f"error: no such file: {m}", file=sys.stderr)
        sys.exit(2)
    deck_dir = os.path.dirname(os.path.abspath(targets[0])) if targets else None
    return [os.path.abspath(t) for t in targets], deck_dir


def run_validate(targets, ds):
    """Returns ({filename: {"fails": [...], "warns": [...]}}, total_fail_count)."""
    tokens, gradients = validate.canonical_tokens(ds)
    palette = validate.allowed_hexes(ds)
    template_stems = {os.path.splitext(os.path.basename(p))[0]
                      for p in glob.glob(os.path.join(ds.templates_dir, "*.html"))}
    out, total = {}, 0
    for path in targets:
        fails, warns = validate.check_file(path, ds, tokens, gradients, palette, template_stems)
        out[os.path.basename(path)] = {"fails": fails, "warns": warns}
        total += len(fails)
    return out, total


def print_human(validate_results, render_results, verbose, copy_found=(), waiver_report=None, join_found=()):
    for name, v in validate_results.items():
        if v["fails"] or v["warns"]:
            print(name)
            for f in v["fails"]:
                print(f"  {'WAIVED' if f in v.get('waived', []) else 'FAIL'}  {f}")
            for w in v["warns"]:
                print(f"  warn  {w}")
    render_checks.print_report(render_results, verbose=verbose)
    by = {}
    for f in copy_found:
        by.setdefault(f["slide"], []).append(f)
    for slide, fs in by.items():
        print(f"{slide}  (copy)")
        for f in fs:
            tag = "WAIVED" if f.get("waived") else ("FAIL" if f["severity"] == "FAIL" else "warn")
            print(f"  {tag}  {f['check']}: {f['text']}")
    for f in join_found:
        print(f"{f['slide']}  (joins)\n  {'WAIVED' if f.get('waived') else 'FAIL'}  {f['check']}: {f['text']}")
    lines = waivers.format_report(waiver_report)
    if lines:
        print("waivers.json")
        for line in lines:
            print(line)


def apply_waivers(deck_dir, ds, targets, whole_deck, validate_results, render_results, copy_found, join_found=()):
    """Normalise every finding, match the deck's waivers.json against them, and take each
    waived gating finding off its count. Returns (report, waived_failures, extra_failures).
    Waived findings stay in the output, marked WAIVED; nothing is cached (render_checks has
    already written its cache), so editing waivers.json never needs a cache bust."""
    found = waivers.validate_findings(validate_results)
    per_render = {}
    for name, entry in render_results.items():
        per_render[name] = waivers.render_findings(name, entry)
        found += per_render[name]
    found += waivers.copy_findings(copy_found) + list(join_found)
    rep = waivers.apply(deck_dir, ds, found, scope={os.path.basename(t) for t in targets},
                        whole_deck=whole_deck)
    if not rep["applied"]:
        return rep, 0, rep["extra_failures"]
    for f in found:
        if not f.get("waived"):
            continue
        if f["check"].startswith("static."):
            validate_results[f["slide"]].setdefault("waived", []).append(f["text"])
        elif any(f is g for g in per_render.get(f["slide"], [])):
            e = render_results[f["slide"]]
            e.setdefault("waived", []).append({"check": f["check"], "text": f["text"], "reason": f["waiver"]})
            if f["gating"]:
                e["failures"] = max(0, e.get("failures", 0) - 1)
                e["pass"] = e["failures"] == 0 and not e.get("errors")
    return rep, rep["waived_failures"], rep["extra_failures"]


def main():
    ap = argparse.ArgumentParser(description="Run validate.py + render_checks.py (+ optional render) on slides.")
    ap.add_argument("slides", nargs="*", help="Slide .html files (legacy positional form)")
    ap.add_argument("--files", nargs="+", metavar="FILE", help="Explicit slide files")
    ap.add_argument("--deck-dir", metavar="D", help="Check every NN-*.html slide in this deck folder")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--verbose", action="store_true",
                    help="Include contrast 'verify manually' notes")
    ap.add_argument("--contrast", action="store_true",
                    help="Force the SAMPLED contrast FAILs (text over gradients/images) to count "
                         "toward pass/fail even in a --files chunk run (default: they count for "
                         "--deck-dir without --files — the orchestrator's whole-deck run — and are "
                         "reported everywhere else). Computed contrast over a flat background "
                         "counts in every run.")
    ap.add_argument("--no-cache", action="store_true",
                    help="Ignore .qa-cache.json and re-render every file (default: unchanged files "
                         "come back from the cache without a page load — see render_checks.py)")
    ap.add_argument("--render", metavar="OUT_PNG",
                    help="Also render the FIRST target to this PNG via WebKit (render.py)")
    ap.add_argument("--scale", type=float, default=0.5,
                    help="Downscale the --render PNG by this factor (default 0.5 -> 960x540; "
                         "pass 1.0 for full 1920x1080). The designer only needs a render to "
                         "eyeball, not a full-resolution export (WP7).")
    args = ap.parse_args()

    targets, deck_dir = resolve_targets(args)
    if not targets:
        print("nothing to check.")
        sys.exit(0)

    # Contrast scoping: a computed ratio below WCAG AA (text over a flat background) is
    # exact and counts in every run. The SAMPLED rows over gradients/images count in a
    # whole-deck run (--deck-dir without --files — the orchestrator's pass) or whenever
    # --contrast is passed; a --files chunk run (designer_stop_gate.py, a designer's own
    # fix-and-recheck loop) reports them. Until 2026-12-14 the computed FAILs were
    # report-only in a chunk run too, and a chunk passed with 2.67:1 eyebrows.
    whole_deck_run = bool(args.deck_dir) and not args.files
    count_contrast = args.contrast or whole_deck_run

    ds = load()
    validate_results, validate_fails = run_validate(targets, ds)
    render_results, render_fails = render_checks.run(
        targets, ds, deck_dir=deck_dir, verbose=args.verbose, count_contrast=count_contrast,
        use_cache=not args.no_cache)
    # copy lint (check_copy.py, no browser): the per-slide rules on every run, the deck-level
    # ones (device budgets, repeated sentences, dash density) on a whole-deck run only
    copy_found = waivers.copy_findings(check_copy.lint_files(targets, ds, deck=whole_deck_run))
    copy_fails = sum(1 for f in copy_found if f["severity"] == "FAIL")
    # a join or a carried element marked on one of its two slides only (check_joins.py): whole-deck runs of a motion deck.
    # In a chunk the other half may belong to a designer who is still working.
    join_found = check_joins.findings(deck_dir) if whole_deck_run else []
    waiver_report, waived_fails, waiver_extra = apply_waivers(
        deck_dir, ds, targets, whole_deck_run, validate_results, render_results, copy_found, join_found)
    total_fails = validate_fails + render_fails + copy_fails + len(join_found) - waived_fails + waiver_extra
    if whole_deck_run and deck_dir:
        # the export door accepts this pass only for the files judged here (scripts/gates.py)
        try:
            import gates
            gates.record_pass(deck_dir, "deck", total_fails == 0)
        except Exception as e:  # noqa: BLE001 — recording must never change qa.py's verdict
            print(f"qa.py: could not record the whole-deck result ({e})", file=sys.stderr)

    if total_fails == 0:
        # a slide marked "not checked" (its QA could not run when the designer stopped) is checked now
        try:
            import gates
            gates.clear_unchecked(targets)
        except Exception as e:  # noqa: BLE001 — the mark stays, which only holds a gate
            print(f"qa.py: could not clear a not-checked mark ({e})", file=sys.stderr)

    if args.json:
        out = {
            "validate": validate_results,
            "render_checks": render_checks.to_jsonable(render_results),
            "copy": {"findings": copy_found,
                     "failures": sum(1 for f in copy_found if f["severity"] == "FAIL" and not f.get("waived"))},
            "joins": join_found,
            "waivers": waiver_report,
            "waived_failures": waived_fails,
            "total_failures": total_fails,
            "gradient_contrast_fails": sum(int(e.get("gradient_contrast_fails") or 0)
                                           for e in render_results.values()),
            "contrast_counted": count_contrast,
            "pass": total_fails == 0,
        }
        print(jsonlib.dumps(out, indent=2, ensure_ascii=False))
    else:
        print_human(validate_results, render_results, args.verbose, copy_found, waiver_report, join_found)
        n = len(targets)
        cached = sum(1 for e in render_results.values() if e.get("cached"))
        wl = waivers.summary_line(waiver_report)
        wl = f" · {wl}" if wl else ""
        if total_fails:
            print(f"\n{total_fails} failure(s) across {n} file(s) ({cached} from cache){wl}. [{ds.name}]")
        else:
            print(f"All {n} file(s) pass ({cached} from cache){wl}. [{ds.name}]")

    if args.render:
        if os.path.isfile(RENDER):
            import subprocess
            raw = args.render
            need_scale = args.scale and args.scale != 1.0
            tmp_out = raw + ".full.png" if need_scale else raw
            r = subprocess.run([sys.executable, RENDER, targets[0], "--out", tmp_out])
            if r.returncode == 0 and need_scale:
                try:
                    from PIL import Image
                    img = Image.open(tmp_out)
                    img = img.resize((max(1, int(img.width * args.scale)),
                                      max(1, int(img.height * args.scale))), Image.LANCZOS)
                    img.save(raw)
                    os.remove(tmp_out)
                    print(f"saved {raw} ({img.width}x{img.height}, scale={args.scale})")
                except Exception as e:
                    print(f"warn: scale post-process failed ({e}); kept full-res at {tmp_out}")
        else:
            print(f"warn: render.py not found at {RENDER}; skipping render step")

    sys.exit(1 if total_fails else 0)


if __name__ == "__main__":
    main()
