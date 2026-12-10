#!/usr/bin/env python3
"""Smoke test for export_notify.py's export summary — run any time the hook changes.

After a PDF/PPTX/HTML export of a deck that has a waivers.json, the hook hands the waived findings
back to the model (PostToolUse `hookSpecificOutput.additionalContext`), so the hand-off names
every exception on record. No waivers file, no output; a non-export command, no output.
IMPRIMATUR_NO_NOTIFY keeps the macOS notification out of the test run.

Usage:  python3 hooks/test_export_notify.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "export_notify.py")


def run_hook(command, cwd=None):
    body = {"tool_input": {"command": command}, "tool_response": {"exit_code": 0}}
    if cwd:
        body["cwd"] = cwd
    env = dict(os.environ, IMPRIMATUR_NO_NOTIFY="1", CLAUDE_PLUGIN_ROOT=os.path.dirname(HERE))
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(body), capture_output=True, text=True,
                       env=env, timeout=30)
    ctx = None
    if p.stdout.strip():
        try:
            ctx = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
        except Exception:
            ctx = f"<unparsable {p.stdout[:200]}>"
    return p.returncode, ctx


def main():
    results = []

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  ({detail})"))

    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "deck")
        os.makedirs(deck)
        open(os.path.join(deck, "01-cover.html"), "w").write("<html></html>")
        rc, ctx = run_hook(f'python3 batch_convert.py --deck-dir "{deck}" --output out.pdf')
        check("no waivers.json -> no summary", rc == 0 and ctx is None, ctx)

        reason = "the client's registered tagline, quoted from the brief"
        json.dump([{"check": "copy.banned", "slide": "01-cover.html", "target": "seamless",
                    "reason": reason, "by": "owner"}], open(os.path.join(deck, "waivers.json"), "w"))
        rc, ctx = run_hook(f'python3 html2pptx.py --deck-dir "{deck}" --output out.pptx')
        check("waivers on record -> additionalContext names each with its reason",
              rc == 0 and ctx and "1 waived finding" in ctx and reason in ctx and "copy.banned" in ctx, ctx)

        rc, ctx = run_hook('python3 html2pptx.py --deck-dir . --output out.pptx', cwd=deck)
        check("relative --deck-dir resolves against the session cwd", rc == 0 and ctx and reason in ctx, ctx)

        rc, ctx = run_hook(f'python3 export_html.py --deck-dir "{deck}" --output deck.html')
        check("an HTML export (export_html.py) gets the same summary",
              rc == 0 and ctx and "1 waived finding" in ctx and reason in ctx, ctx)

        cfg = json.load(open(os.path.join(HERE, "hooks.json")))
        ifs = {h.get("if") for g in cfg["hooks"]["PostToolUse"] for h in g["hooks"]
               if "export_notify.py" in h.get("command", "")}
        check("hooks.json fires the hook after all three exporters",
              {"Bash(*batch_convert.py*)", "Bash(*html2pptx.py*)", "Bash(*export_html.py*)"} <= ifs, ifs)

        open(os.path.join(deck, "waivers.json"), "w").write("{nope")
        rc, ctx = run_hook(f'python3 batch_convert.py --deck-dir "{deck}" --output out.pdf')
        check("unreadable waivers.json -> the summary says so", rc == 0 and ctx and "unreadable" in ctx, ctx)

        rc, ctx = run_hook("ls -la")
        check("non-export command -> silent", rc == 0 and ctx is None, ctx)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if results.count(False) else 0


if __name__ == "__main__":
    sys.exit(main())
