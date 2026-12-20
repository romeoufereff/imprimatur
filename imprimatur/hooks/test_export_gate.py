#!/usr/bin/env python3
"""Smoke test for export_gate.py — run any time the hook changes.

Usage:  python3 ~/.claude/hooks/test_export_gate.py
Prints one PASS/FAIL line per case and exits non-zero on any failure.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "export_gate.py")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from gate_testkit import make_ready  # noqa: E402  (1.10: slides approved + a QA pass on record)


def run_hook(command, cwd=None, proc_cwd=None):
    body = {"tool_input": {"command": command}}
    if cwd:
        body["cwd"] = cwd
    payload = json.dumps(body)
    proc = subprocess.run(
        [sys.executable, HOOK], input=payload, capture_output=True, text=True,
        cwd=proc_cwd or tempfile.gettempdir()
    )
    return proc.returncode, proc.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="export_gate_test_")
    results = []

    def check(name, expected_code, actual_code, stderr=""):
        ok = expected_code == actual_code
        results.append(ok)
        detail = "" if ok else f"  (expected {expected_code}, got {actual_code}; stderr: {stderr.strip()[:120]})"
        print(f"{'PASS' if ok else 'FAIL'}  {name}{detail}")

    def deck(name, state=None, annotations=None, slides=True):
        d = os.path.join(tmp, name)
        os.makedirs(d, exist_ok=True)
        if slides:
            # a folder only counts as a deck if it holds slides — see _looks_like_deck
            open(os.path.join(d, "01-cover.html"), "w").write("<html></html>")
        if state is not None:
            with open(os.path.join(d, "deck-state.json"), "w") as f:
                json.dump(state, f)
        if annotations is not None:
            with open(os.path.join(d, "annotations.json"), "w") as f:
                json.dump(annotations, f)
        return d

    export_cmd = 'python batch_convert.py --deck-dir "{}" --output out.pdf'

    # 1. Non-export command is never touched
    code, err = run_hook("ls -la /tmp")
    check("non-export command allowed", 0, code, err)

    # 2. Export without --deck-dir: nothing to gate on
    code, err = run_hook("python batch_convert.py --output out.pdf")
    check("export without --deck-dir allowed", 0, code, err)

    # 3. No annotations.json, no deck-state.json -> review skipped -> BLOCK
    d = deck("skipped-review")
    code, err = run_hook(export_cmd.format(d))
    check("no review record blocks export", 2, code, err)

    # 4. No annotations.json, deck-state without review flags -> BLOCK
    d = deck("state-no-flags", state={"phase": 10, "review": {"offered": False}})
    code, err = run_hook(export_cmd.format(d))
    check("deck-state without review flags blocks export", 2, code, err)

    # 5. Harness offered, user declined to comment -> allow
    d = deck("offered", state={"review": {"offered": True}})
    make_ready(d, review=False)
    code, err = run_hook(export_cmd.format(d))
    check("review.offered allows export", 0, code, err)

    # 6. Recorded fast-track -> allow
    d = deck("fast-track", state={"review": {"fast_track": True}})
    make_ready(d, review=False)
    code, err = run_hook(export_cmd.format(d))
    check("review.fast_track allows export", 0, code, err)

    # 7. Open annotations -> BLOCK (regardless of review flags)
    d = deck(
        "open-comments",
        state={"review": {"offered": True}},
        annotations={"annotations": [{"id": "a1", "status": "open", "comment": "fix", "slide_file": "01.html"}]},
    )
    code, err = run_hook(export_cmd.format(d))
    check("open annotation blocks export", 2, code, err)

    # 8. All annotations resolved/declined -> allow
    d = deck(
        "clean",
        annotations={"annotations": [
            {"id": "a1", "status": "resolved"},
            {"id": "a2", "status": "declined"},
        ]},
    )
    make_ready(d, review=False)
    code, err = run_hook(export_cmd.format(d))
    check("resolved annotations allow export", 0, code, err)

    # 9. html2pptx.py is gated the same way
    d = deck("pptx-skipped")
    code, err = run_hook(f'python3 html2pptx.py --deck-dir "{d}" --output out.pptx')
    check("pptx export gated too", 2, code, err)

    # 10. build_pptx.py takes IR paths, not --deck-dir — the gate must still find the deck
    #     via --output. Calling the internals directly used to bypass the gate entirely.
    d = deck("via-build-pptx")
    code, err = run_hook(f'python3 build_pptx.py {d}/.pptx-ir/*.json --output "{d}/Deck.pptx"')
    check("build_pptx.py gated via --output", 2, code, err)

    # 11. Same for the single-file PDF renderer.
    d = deck("via-pdf-renderer")
    code, err = run_hook(f'python3 pdf_renderer.py 01-cover.html --output "{d}/01.pdf"')
    check("pdf_renderer.py gated via --output", 2, code, err)

    # 11b. The video export names the deck as its first argument (H11, 2026-12).
    d = deck("via-export-video")
    code, err = run_hook(f'python3 export_video.py "{d}" --fps 30')
    check("export_video.py gated via its deck argument", 2, code, err)

    # 12. An --output whose parent is a reviewed deck must still be allowed through.
    d = deck("reviewed", state={"review": {"offered": True}})
    make_ready(d, review=False)
    code, err = run_hook(f'python3 build_pptx.py ir.json --output "{d}/Deck.pptx"')
    check("reviewed deck allows --output-derived export", 0, code, err)

    # 13. An --output pointing somewhere that is not a deck folder is not gateable;
    #     allowing beats blocking on a guessed directory.
    code, err = run_hook('python3 batch_convert.py --output /nonexistent/dir/out.pdf')
    check("unidentifiable deck dir allowed", 0, code, err)

    # 14. An --output into a folder that holds no slides is not a deck export.
    d = deck("scratch", slides=False)
    code, err = run_hook(f'python3 batch_convert.py --output "{d}/out.pdf"')
    check("non-deck output folder allowed", 0, code, err)

    # 15-17. Relative --deck-dir resolves against the SESSION cwd / a preceding `cd`, not
    #        the hook process's own cwd (2026-10-01: `--deck-dir .` was blocked with
    #        "annotations.json does not exist" for a reviewed deck).
    clean = {"annotations": [{"id": 1, "status": "resolved", "comment": "ok"}]}
    d = deck("relative-clean", annotations=clean)
    make_ready(d, review=False)
    code, err = run_hook('python3 html2pptx.py --deck-dir . --output out.pptx', cwd=d)
    check("--deck-dir . resolves against payload cwd", 0, code, err)
    code, err = run_hook(f'cd "{d}" && python3 html2pptx.py --deck-dir . --output out.pptx')
    check("--deck-dir . resolves after a leading cd", 0, code, err)
    d = deck("relative-open", annotations={"annotations": [{"id": 1, "status": "open"}]})
    code, err = run_hook(f'cd "{os.path.dirname(d)}" && python3 html2pptx.py '
                         f'--deck-dir={os.path.basename(d)} --output x.pptx')
    check("relative --deck-dir= with open comments still blocked", 2, code, err)

    # 18-24. The copy gate and waivers (2026-11-30): once the review gate passes, an unwaived
    #        copy FAIL, an unreadable waivers.json or more waivers than the cap blocks export.
    reviewed = {"review": {"offered": True}}
    reason = "the client's registered product name, quoted from the brief"

    def copy_deck(name, body, waivers=None, raw=None):
        d = deck(name, state=reviewed)
        open(os.path.join(d, "01-cover.html"), "w").write(
            f"<html><body><div id='slide'>{body}</div></body></html>")
        if waivers is not None:
            json.dump(waivers, open(os.path.join(d, "waivers.json"), "w"))
        if raw is not None:
            open(os.path.join(d, "waivers.json"), "w").write(raw)
        make_ready(d, review=False)
        return d

    d = copy_deck("copy-placeholder", "<h1>Lorem ipsum dolor</h1>")
    code, err = run_hook(export_cmd.format(d))
    check("placeholder copy blocks export, names the check", 2, code, err)
    ok = "copy.placeholder" in err
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  copy gate message names copy.placeholder")

    d = copy_deck("copy-floor-waiver", "<h1>Lorem ipsum dolor</h1>",
                  waivers=[{"check": "copy.placeholder", "slide": "01-cover.html", "target": "Lorem", "reason": reason}])
    code, err = run_hook(export_cmd.format(d))
    check("a waiver cannot cover a floor check (placeholder) — still blocked", 2, code, err)

    d = copy_deck("copy-banned", "<h1>A seamless handover</h1>")
    code, err = run_hook(export_cmd.format(d))
    check("banned phrase blocks export", 2, code, err)

    d = copy_deck("copy-waived", "<h1>A seamless handover</h1>",
                  waivers=[{"check": "copy.banned", "slide": "01-cover.html", "target": "seamless", "reason": reason}])
    code, err = run_hook(export_cmd.format(d))
    check("the same phrase waived on record allows export", 0, code, err)

    d = copy_deck("copy-over-cap", "<h1>A seamless handover</h1>",
                  waivers=[{"check": "copy.banned", "slide": "01-cover.html", "target": "seamless", "reason": reason}]
                  + [{"check": "copy.banned", "slide": "01-cover.html", "target": f"none{i}", "reason": reason}
                     for i in range(5)])
    code, err = run_hook(export_cmd.format(d))
    check("six waivers (cap 5) block export: too many waivers", 2, code, err)

    d = copy_deck("copy-bad-json", "<h1>Plain title</h1>", raw="{not json")
    code, err = run_hook(export_cmd.format(d))
    check("an unreadable waivers.json blocks export", 2, code, err)

    d = copy_deck("copy-clean", "<h1>Migration closed in March</h1>")
    code, err = run_hook(export_cmd.format(d))
    check("clean copy, no waivers -> allowed", 0, code, err)

    # 25-30. The stricter door (1.10): review clean is not enough on its own.
    d = deck("strict-written", state={"review": {"offered": True}})
    make_ready(d, review=False)
    st = json.load(open(os.path.join(d, "deck-state.json")))
    st["slides"][0]["status"] = "revised"
    json.dump(st, open(os.path.join(d, "deck-state.json"), "w"))
    code, err = run_hook(export_cmd.format(d))
    check("a slide not approved blocks export", 2, code, err)
    ok = "not every slide is approved" in err
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  …and the message says which slide")

    d = deck("strict-no-qa", state={"review": {"offered": True},
                                    "slides": [{"n": 1, "file": "01-cover.html", "status": "approved"}]})
    code, err = run_hook(export_cmd.format(d))
    check("no whole-deck QA pass on record blocks export", 2, code, err)

    d = deck("strict-stale", state={"review": {"offered": True}})
    make_ready(d, review=False)
    open(os.path.join(d, "01-cover.html"), "a").write("<!-- edited after QA -->")
    code, err = run_hook(export_cmd.format(d))
    check("a slide edited after the QA pass blocks export (stale pass)", 2, code, err)
    ok = "files changed since the last deck pass" in err
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  …and the message says the pass is stale")

    d = deck("strict-motion", state={"review": {"offered": True}, "motion": {"enabled": True}})
    make_ready(d, review=False, motion_pass=False)
    code, err = run_hook(export_cmd.format(d))
    check("a motion deck with no motion-harness pass blocks export", 2, code, err)
    make_ready(d, review=False)
    code, err = run_hook(export_cmd.format(d))
    check("…and exports once the harness pass is on record", 0, code, err)

    shutil.rmtree(tmp, ignore_errors=True)
    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
