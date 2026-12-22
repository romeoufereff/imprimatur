#!/usr/bin/env python3
"""hooks/dispatch.py — the early checks for an agent that reports tool calls in neutral terms.

  - binding choice: by event, path glob, command substring, role; an adapter's events and skips;
    a check that must know who is calling runs only when the caller is known
  - the real hook scripts, through the neutral event, on a scratch deck in the ACME pack:
    a loop over new_slide.py refused; a whole read of a large pack template refused, a ranged
    read allowed; a slide written by the main session in a subagent deck refused, by a role or
    by an unknown caller not; a slide just written comes back with its STATIC verdict
  - fails open: unreadable input, an empty pipeline, a crashing script

Usage: python3 hooks/test_dispatch.py   (the ACME cases print SKIP in a checkout without ACME)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PLUGIN, "conformance"))
import dispatch  # noqa: E402
import conformance_lib as lib  # noqa: E402

results = []
RAN = "hooks/record_model.py"          # every role that stops


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def scripts(event, adapter=None):
    pipe = dispatch.load_json(os.path.join(PLUGIN, "pipeline.json"))
    return [h["script"] for h in dispatch.bindings(event, pipe, dispatch.adapter_hooks(adapter))]


def cli(event, adapter=None):
    argv = [sys.executable, os.path.join(HERE, "dispatch.py")] + (["--adapter", adapter] if adapter else [])
    p = subprocess.run(argv, input=event if isinstance(event, str) else json.dumps(event),
                       capture_output=True, text=True, timeout=300)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, {"_raw": p.stdout + p.stderr}


def main():
    # ── binding choice ──────────────────────────────────────────────────────────────────
    sh = {"when": "before-shell", "command": "ls"}
    check("before-shell: the batch-write guard and the export door",
          scripts(sh) == ["hooks/block_batch_slide_write.py", "hooks/export_gate.py"], scripts(sh))
    check("after-file-change on a slide: the static check only",
          scripts({"when": "after-file-change", "path": "/d/03-x.html"}) == ["hooks/slide_write_check.py"])
    check("after-file-change on deck-metadata.json: the consistency check only",
          scripts({"when": "after-file-change", "path": "/d/deck-metadata.json"}) == ["hooks/deck_consistency.py"])
    check("after-file-change on another file: nothing", scripts({"when": "after-file-change", "path": "/d/notes.md"}) == [])
    check("after-shell: the export summary only after an exporter",
          scripts({"when": "after-shell", "command": "python3 x/export_html.py --deck-dir d"}) == ["hooks/export_notify.py"]
          and scripts({"when": "after-shell", "command": "ls"}) == [])
    check("a lane check runs for a known caller, not an unknown one",
          scripts({"when": "before-write", "path": "/d/01-a.html", "caller": "main"}) == ["hooks/orchestrator_guard.py"]
          and scripts({"when": "before-write", "path": "/d/01-a.html", "caller": "unknown"}) == []
          and scripts({"when": "before-write", "path": "/d/01-a.html"}) == [])
    check("role-stop: the designer's gate for the designer only, the model record for every role",
          scripts({"when": "role-stop", "caller": "role", "role": "deck-designer"}) == ["hooks/designer_stop_gate.py", RAN]
          and scripts({"when": "role-stop", "caller": "role", "role": "art-director"}) == [RAN])
    check("role-stop: the audit roles' reports are saved",
          all(scripts({"when": "role-stop", "caller": "role", "role": r}) == ["hooks/save_report.py", RAN]
              for r in ("brand-audit", "design-crit", "blind-crit")))
    check("an adapter's events: an event it cannot report runs nothing",
          scripts({"when": "before-read", "path": "/p/templates/x.html", "caller": "main"}, "codex") == []
          and scripts(sh, "codex") == scripts(sh))
    check("every adapter that dispatches names only pipeline events",
          all(set((dispatch.adapter_hooks(n) or {}).get("events", [])) <= set(dispatch.EVENT)
              for n in os.listdir(os.path.join(PLUGIN, "adapters"))))

    # ── fails open ──────────────────────────────────────────────────────────────────────
    rc, r = cli("not json")
    check("unreadable input: exit 0, nothing blocked", rc == 0 and r.get("block") is False and not r.get("ran"), r)
    rc, r = cli({"when": "no-such-event"})
    check("an unknown event: nothing runs", rc == 0 and r.get("ran") == [], r)
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "hooks"))
        with open(os.path.join(tmp, "pipeline.json"), "w") as f:
            json.dump({"hooks": [{"when": "before-shell", "script": "hooks/boom.py"}]}, f)
        with open(os.path.join(tmp, "hooks", "boom.py"), "w") as f:
            f.write("raise SystemExit('boom')\n")
        r = dispatch.dispatch({"when": "before-shell", "command": "ls"}, root=tmp)
        check("a crashing script: not a block", r["block"] is False and r["ran"] == ["hooks/boom.py"], r)

    # ── the real scripts, on a scratch deck ─────────────────────────────────────────────
    loop = ('for n in 1 2 3; do python3 scripts/new_slide.py --deck-dir "/d" --template 02-x '
            '--n $n --slug s; done')
    rc, r = cli({"when": "before-shell", "command": loop, "cwd": "/"})
    check("a loop over new_slide.py: refused, with the reason", r.get("block") and "new_slide" in r.get("reason", ""), r)
    rc, r = cli({"when": "before-shell", "command": "ls -la", "cwd": "/"})
    check("a plain command: allowed", r.get("block") is False, r)

    pack = lib.acme_pack()
    if not pack:
        print("SKIP  the deck cases: no ACME pack in this checkout")
    else:
        tmp = tempfile.mkdtemp(prefix="imprimatur-dispatch-")
        try:
            tpack = os.path.join(tmp, "pack")
            shutil.copytree(pack, tpack, ignore=shutil.ignore_patterns("fonts", "*.png", "*.pdf"))
            big = os.path.join(tpack, "templates", "99-big-map.html")
            with open(big, "w") as f:
                f.write("<!-- " + "x" * (120 * 1024) + " -->\n")
            deck = os.path.join(tmp, "deck")
            os.makedirs(deck)
            lib.write_state(deck, tpack, runner="subagents")
            rc, r = cli({"when": "before-read", "path": big, "cwd": deck, "caller": "main"}, "pi")
            check("a whole read of a large pack template: refused", r.get("block") and "new_slide.py" in r.get("reason", ""), r)
            rc, r = cli({"when": "before-read", "path": big, "offset": 1, "limit": 40, "cwd": deck, "caller": "main"}, "pi")
            check("a ranged read of it: allowed", r.get("block") is False, r)

            slide = os.path.join(deck, "02-new.html")
            ev = {"when": "before-write", "path": "02-new.html", "content": "<html></html>", "cwd": deck}
            rc, r = cli(dict(ev, caller="main"), "omp")
            check("the main session writes a slide in a subagent deck: refused (relative path, cwd)",
                  r.get("block") and "orchestrator lane" in r.get("reason", ""), r)
            rc, r = cli(dict(ev, caller="role", role="deck-designer"), "omp")
            check("the designer writes it: allowed", r.get("block") is False, r)
            rc, r = cli(dict(ev, caller="unknown"), "omp")
            check("an unknown caller: the lane check does not run", r.get("block") is False and not r.get("ran"), r)
            rc, r = cli({"when": "before-read", "path": "01-cover.png", "cwd": deck, "caller": "role",
                         "role": "blind-crit"}, "omp")
            check("the blind critic reads a render: allowed", r.get("block") is False, r)
            rc, r = cli({"when": "before-read", "path": "deck-brief.md", "cwd": deck, "caller": "role",
                         "role": "blind-crit"}, "omp")
            check("the blind critic reads the brief: refused", r.get("block") and "blind lane" in r.get("reason", ""), r)

            shutil.copy2(os.path.join(lib.REFERENCE, "01-cover.html"), os.path.join(deck, "01-cover.html"))
            rc, r = cli({"when": "after-file-change", "path": os.path.join(deck, "01-cover.html"), "cwd": deck,
                         "caller": "main"}, "pi")
            check("a slide just written: its STATIC verdict comes back as context",
                  r.get("block") is False and "STATIC PASS 01-cover.html" in r.get("context", ""), r)
            with open(os.path.join(deck, "01-cover.html"), encoding="utf-8") as f:
                html = f.read()
            with open(os.path.join(deck, "01-cover.html"), "w", encoding="utf-8") as f:
                f.write(html.replace("<h1", '<h1 style="color:#ff00aa"', 1))
            rc, r = cli({"when": "after-file-change", "path": "01-cover.html", "cwd": deck, "change": "edit",
                         "caller": "main"}, "pi")
            check("an off-palette edit: STATIC FAIL in the context", "STATIC FAIL 01-cover.html" in r.get("context", ""), r)
            del slide
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
