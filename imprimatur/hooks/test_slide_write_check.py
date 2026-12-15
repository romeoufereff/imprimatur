#!/usr/bin/env python3
"""Smoke test for slide_write_check.py — run any time the hook changes.

WP1: the PostToolUse hook must emit the verdict as
`hookSpecificOutput.additionalContext` (the only shape Claude Code injects into
the model's context — a top-level key is silently dropped), never plain stdout
text, and it must run ONLY the instant static check (validate.py) — no browser
launch, no fix_font_paths rescan.

Usage:  python3 hooks/test_slide_write_check.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "scripts")
HOOK = os.path.join(HERE, "slide_write_check.py")

sys.path.insert(0, SCRIPTS)
from ds_config import load  # noqa: E402


def run_hook(file_path):
    payload = {"tool_input": {"file_path": file_path}}
    env = dict(os.environ)
    env["CLAUDE_PLUGIN_ROOT"] = PLUGIN
    t0 = time.time()
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30)
    elapsed = time.time() - t0
    context = None
    if proc.stdout.strip():
        try:
            context = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        except Exception:
            context = f"<unparsable: {proc.stdout[:200]}>"
    return context, elapsed, proc.stderr


def main():
    results = []
    ds = load()
    with tempfile.TemporaryDirectory() as tmp:
        deck_dir = os.path.join(tmp, "deck")
        os.makedirs(deck_dir)
        with open(os.path.join(deck_dir, "deck-state.json"), "w") as f:
            f.write("{}")   # the hook reads slides of a deck only (1.10)
        if os.path.isdir(ds.fonts_dir):
            shutil.copytree(ds.fonts_dir, os.path.join(deck_dir, "fonts"))

        clean_path = os.path.join(ds.templates_dir, (ds.pick_template("cover") or "01-cover") + ".html")
        clean = open(clean_path, encoding="utf-8").read()

        # ── Case 1: clean slide -> STATIC PASS, fast (no browser) ──
        clean_slide = os.path.join(deck_dir, "01-cover.html")
        with open(clean_slide, "w", encoding="utf-8") as f:
            f.write(clean)
        context, elapsed, err = run_hook(clean_slide)
        ok = context == "STATIC PASS 01-cover.html" and elapsed < 5
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [clean slide -> STATIC PASS, <5s]  "
              f"context={context!r} elapsed={elapsed:.2f}s" + ("" if ok else f" stderr={err!r}"))

        # ── Case 2: off-brand class -> STATIC FAIL, names the violation ──
        bad_slide = os.path.join(deck_dir, "02-bad.html")
        # Pack-agnostic: inject a Tailwind default-palette class into the first element
        # that carries a class attribute. (Grepping for a pack-prefixed bg-* class broke
        # the moment a pack's cover painted its canvas some other way.)
        bad = re.sub(r'class="', 'class="bg-blue-500 ', clean, count=1)
        assert bad != clean, "template has no class attribute to taint"
        with open(bad_slide, "w", encoding="utf-8") as f:
            f.write(bad)
        context, elapsed, err = run_hook(bad_slide)
        ok = bool(context) and context.startswith("STATIC FAIL 02-bad.html") and "bg-blue-500" in context
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [off-brand class -> STATIC FAIL names it]  "
              f"context={context!r}" + ("" if ok else f" stderr={err!r}"))

        # ── Case 2b: a banned phrase -> the verdict carries COPY FAIL; a waiver clears it ──
        body_at = clean.index("<body")
        copy_html = clean[:body_at] + re.sub(
            r"(<(p|h2|h1)\b[^>]*>)([^<]{3,})(</\2>)",
            lambda m: m.group(1) + "We leverage one platform." + m.group(4), clean[body_at:], count=1)
        copy_slide = os.path.join(deck_dir, "03-copy.html")
        with open(copy_slide, "w", encoding="utf-8") as f:
            f.write(copy_html)
        context, elapsed, err = run_hook(copy_slide)
        ok = bool(context) and "COPY FAIL" in context and "leverage" in context and elapsed < 5
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [banned phrase -> COPY FAIL in the verdict, <5s]  "
              f"context={context!r}" + ("" if ok else f" stderr={err!r}"))
        with open(os.path.join(deck_dir, "waivers.json"), "w", encoding="utf-8") as f:
            json.dump([{"check": "copy.banned", "slide": "03-copy.html", "target": "leverage",
                        "reason": "the client's own product line, quoted from the brief"}], f)
        context, elapsed, err = run_hook(copy_slide)
        ok = context == "STATIC PASS 03-copy.html"
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [same slide, waiver on record -> STATIC PASS, no COPY line]  "
              f"context={context!r}")
        os.remove(os.path.join(deck_dir, "waivers.json"))

        # ── Case 3: non-slide file -> silent no-op ──
        other = os.path.join(deck_dir, "deck-state.json")
        context, elapsed, err = run_hook(other)
        ok = context is None
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [non-slide file -> no-op]  context={context!r}")

        # ── Case 4: a slide-shaped page outside any deck -> silent no-op (1.10) ──
        site = os.path.join(tmp, "site")
        os.makedirs(site)
        page = os.path.join(site, "01-intro.html")
        shutil.copy(os.path.join(deck_dir, "01-cover.html"), page)
        context, elapsed, err = run_hook(page)
        ok = context is None
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  [NN-name.html outside a deck -> no-op]  context={context!r}")

    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
