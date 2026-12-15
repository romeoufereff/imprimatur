#!/usr/bin/env python3
"""Smoke test for designer_stop_gate.py — run any time the hook or qa.py changes.

Builds a fake subagent transcript (JSONL) with Write tool_use entries pointing at
real slide files in a scratch deck dir, then invokes the hook exactly as Claude
Code would (JSON payload on stdin) and checks the top-level `decision` it emits (Stop/SubagentStop contract).

WP1 acceptance: a chunk with one seeded failure must be blocked; a clean chunk
must pass. Requires the active design-system pack (DECK_DESIGN_SYSTEM env, or
the default pack inside the engine folder) and Playwright/Chromium (qa.py's render checks run
for real — this is a smoke test, not a mock).

Usage:  python3 hooks/test_designer_stop_gate.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "scripts")
HOOK = os.path.join(HERE, "designer_stop_gate.py")

sys.path.insert(0, SCRIPTS)
from ds_config import load  # noqa: E402


def clean_and_overflow_slides():
    """A genuinely pack-valid slide (a real template file, which already passes
    validate.py + every render check) as the clean case, and the same content
    with one element pushed 400px past the right edge as the seeded-failure
    case. Using a real template — rather than a hand-rolled stub — means the
    'clean' case is only clean because of the overflow check, not because it
    skips every other rule the pack declares (footer text, scaler, data-template,
    font marker, etc.), which a minimal stub would have to fake or dodge.
    """
    import re
    ds = load()
    template_path = os.path.join(ds.templates_dir, (ds.pick_template("cover") or "01-cover") + ".html")
    with open(template_path, encoding="utf-8") as f:
        clean = f.read()
    # Insert the overflowing element right after the OPENING #slide tag, so it is
    # a child of #slide (the overflow/collision checkers only walk #slide's own
    # subtree) — not merely appended near </body>, which would land outside it.
    injected = (
        '<div style="position:absolute;left:2200px;top:60px;width:600px;'
        'color:#1A1A1A;font-size:28px">Deliberately overflowing test element.</div>'
    )
    overflow, n = re.subn(r'(<div id="slide"[^>]*>)', r'\1' + injected, clean, count=1)
    assert n == 1, "could not locate the #slide opening tag in the template"
    return clean, overflow


def make_transcript(path, deck_dir, filenames):
    """One JSONL line per Write tool_use, matching Claude Code's transcript shape
    closely enough for touched_slides()'s parser (message.content[].tool_use)."""
    with open(path, "w", encoding="utf-8") as f:
        for fn in filenames:
            rec = {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "tool_use", "name": "Write",
                         "input": {"file_path": os.path.join(deck_dir, fn), "content": "..."}}
                    ]
                },
            }
            f.write(json.dumps(rec) + "\n")


def run_hook(transcript_path, agent_type="imprimatur:deck-designer"):
    # Real SubagentStop payloads carry the MAIN transcript in transcript_path and
    # the subagent's own in agent_transcript_path; the hook must read the latter.
    payload = {"transcript_path": "/nonexistent/main-session.jsonl",
              "agent_transcript_path": transcript_path, "agent_type": agent_type,
              "cwd": os.getcwd(), "session_id": "test", "hook_event_name": "SubagentStop"}
    env = dict(os.environ)
    env["CLAUDE_PLUGIN_ROOT"] = PLUGIN
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=180)
    decision = None
    if proc.stdout.strip():
        try:
            decision = json.loads(proc.stdout)["decision"]
        except Exception:
            decision = f"<unparsable: {proc.stdout[:200]}>"
    return decision, proc.stdout, proc.stderr


def main():
    import shutil
    results = []
    ds = load()
    with tempfile.TemporaryDirectory() as tmp:
        deck_dir = os.path.join(tmp, "deck")
        os.makedirs(deck_dir)
        # Fonts must resolve locally (checkFontUrlsResolve) or validate.py FAILs
        # every case on an unrelated rule — copy them in, same as new_slide.py does.
        if os.path.isdir(ds.fonts_dir):
            shutil.copytree(ds.fonts_dir, os.path.join(deck_dir, "fonts"))

        clean_html, overflow_html = clean_and_overflow_slides()

        # ── Case 1: clean chunk -> allow (or no decision at all, both fine) ──
        with open(os.path.join(deck_dir, "01-clean.html"), "w", encoding="utf-8") as f:
            f.write(clean_html)
        transcript = os.path.join(tmp, "clean.jsonl")
        make_transcript(transcript, deck_dir, ["01-clean.html"])
        decision, out, err = run_hook(transcript)
        ok = decision is None and not out.strip()
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [clean chunk -> allow]  decision={decision!r}"
              + ("" if ok else f"  stdout={out!r} stderr={err!r}"))

        # ── Case 2: chunk with a seeded overflow -> deny ──
        with open(os.path.join(deck_dir, "02-overflow.html"), "w", encoding="utf-8") as f:
            f.write(overflow_html)
        transcript2 = os.path.join(tmp, "overflow.jsonl")
        make_transcript(transcript2, deck_dir, ["02-overflow.html"])
        decision, out, err = run_hook(transcript2)
        ok = decision == "block" and bool(json.loads(out).get("reason"))
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [chunk with seeded overflow -> block + reason]  decision={decision!r}"
              + ("" if ok else f"  stdout={out!r} stderr={err!r}"))

        # ── Case 2b: a banned phrase in the copy -> block, the reason names the copy FAIL ──
        # (2026-11-30) qa.py runs the copy lint; a waiver on record lets the same chunk stop.
        import re
        body_at = clean_html.index("<body")
        # The phrase goes into body copy when the cover has any (a <p>), else a heading: on a pack
        # whose cover title is display-size (game-studio, 132 px) the sentence in the h1 overflows,
        # and the gate rightly reports an overflow this case never meant to plant.
        body = clean_html[body_at:]
        for tags in ("p", "h2|h1"):
            planted, n = re.subn(rf"(<({tags})\b[^>]*>)([^<]{{3,}})(</\2>)",
                                 lambda m: m.group(1) + "We leverage one platform." + m.group(4), body, count=1)
            if n:
                break
        copy_html = clean_html[:body_at] + planted
        with open(os.path.join(deck_dir, "03-copy.html"), "w", encoding="utf-8") as f:
            f.write(copy_html)
        transcript3 = os.path.join(tmp, "copy.jsonl")
        make_transcript(transcript3, deck_dir, ["03-copy.html"])
        decision, out, err = run_hook(transcript3)
        reason = json.loads(out).get("reason", "") if decision == "block" else ""
        ok = decision == "block" and "copy.banned" in reason and "waivers.json" in reason
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [banned phrase -> block, reason names copy.banned + waivers]  "
              f"decision={decision!r}" + ("" if ok else f"  stdout={out[:400]!r} stderr={err[-300:]!r}"))

        with open(os.path.join(deck_dir, "waivers.json"), "w", encoding="utf-8") as f:
            json.dump([{"check": "copy.banned", "slide": "03-copy.html", "target": "leverage",
                        "reason": "the client's own product line, quoted from the brief"}], f)
        decision, out, err = run_hook(transcript3)
        ok = decision is None and not out.strip()
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [same chunk with a waiver on record -> allow]  decision={decision!r}"
              + ("" if ok else f"  stdout={out[:400]!r} stderr={err[-300:]!r}"))

        with open(os.path.join(deck_dir, "waivers.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        decision, out, err = run_hook(transcript3)
        reason = json.loads(out).get("reason", "") if decision == "block" else ""
        ok = decision == "block" and "not valid JSON" in reason
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [unreadable waivers.json -> block, says so]  decision={decision!r}"
              + ("" if ok else f"  stdout={out[:400]!r}"))
        os.remove(os.path.join(deck_dir, "waivers.json"))

        # ── Case 3: wrong agent_type -> no-op (never even runs qa.py) ──
        decision, out, err = run_hook(transcript2, agent_type="imprimatur:brand-audit")
        ok = decision is None and not out.strip()
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [non-designer agent_type -> no-op]  decision={decision!r}")

        # ── Case 4: no transcript / nothing touched -> no-op ──
        empty_transcript = os.path.join(tmp, "empty.jsonl")
        open(empty_transcript, "w").close()
        decision, out, err = run_hook(empty_transcript)
        ok = decision is None
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [empty transcript -> no-op]  decision={decision!r}")

    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
