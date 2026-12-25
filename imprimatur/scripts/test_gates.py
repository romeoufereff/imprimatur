#!/usr/bin/env python3
"""`imprimatur check` and the export door, with no hook anywhere in the loop.

An agent without hooks runs these commands itself; every exporter runs the door at entry.
This test drives both on a scratch deck built from the active pack's own cover template:

  slide     a clean slide passes; one with placeholder copy FAILs
  chunk     a slide never logged FAILs; logged, it passes qa.py --files
  deck      whole-deck qa.py passes and records gates.deck with the files' hash
  audits    --begin, no change → pass (labelled not isolated when asked); a slide edited in
            between → FAIL, naming the slide; one routed to a designer after --begin and logged
            `revised` → pass, reported as routed (an unlogged edit beside it still FAILs)
            --slides (one chunk's window, the streamed brand audit): another chunk's slide
            changing meanwhile is not its concern; its own slide edited unlogged FAILs; the
            deck's end check fails while any chunk window is failed or still running
  assembly  no index.html → FAIL
  review    nothing on record → FAIL; review.offered → pass
  export    each strict condition refuses on its own: a slide not approved, no QA pass, a
            stale QA pass (slide edited after it), a motion deck without a harness pass
  record    the engine keeps its results in .imprimatur-record.json: deck-state.json rewritten
            by hand without `gates` loses nothing, and the next record restores the mirror
  pack      once fingerprinted, a pack file edited, added or removed makes every check and the
            door refuse, naming the file; `imprimatur next` says BLOCKED; the user's
            `--record pack-accepted` takes the fingerprint again and the checks pass
  no hooks  batch_convert.py, html2pptx.py, build_pptx.py, export_html.py and export_video.py, run directly on
            an unreviewed deck, each exit 2 before doing anything; on a deck whose state file
            is unreadable (the door cannot run) they refuse too: fail closed
  hook      hooks/export_gate.py lets that unreadable deck through (fail open) — the exporter
            is the one that refuses
  apply_fix a fix that adds markup, or whose text is not on its line, is refused with nothing
            changed; one that breaks the static rules is reverted byte for byte; a mechanical
            fix is applied, re-checked (qa.py, browser) and logged revised

Usage:  python3 scripts/test_gates.py [--no-browser]     (--no-browser skips chunk and deck)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
PY = sys.executable
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
NO_BROWSER = "--no-browser" in sys.argv
EXPORTERS = {
    "batch_convert.py": ["skills/pdf-export/scripts/batch_convert.py", "--deck-dir", "{d}", "--output", "{d}/x.pdf"],
    "html2pptx.py": ["skills/pptx-export/scripts/html2pptx.py", "--deck-dir", "{d}", "--output", "{d}/x.pptx"],
    "build_pptx.py": ["skills/pptx-export/scripts/build_pptx.py", "{d}/.pptx-ir/01.json", "--output", "{d}/x.pptx"],
    "export_html.py": ["skills/html-export/scripts/export_html.py", "--deck-dir", "{d}", "--output", "{d}/x.html"],
    "export_video.py": ["skills/html-export/scripts/export_video.py", "{d}", "--out", "{d}/x.mp4"],
}

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def cli(*args):
    p = subprocess.run([PY, CLI, "check"] + list(args) + ["--json"], capture_output=True, text=True)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, {"problems": [p.stdout + p.stderr]}


def state(d, **kw):
    p = os.path.join(d, "deck-state.json")
    s = json.load(open(p)) if os.path.isfile(p) else {}
    s.update(kw)
    json.dump(s, open(p, "w"), indent=2)
    return s


def drop_gate(d, name):
    """Remove a recorded result the way the engine keeps it (its record and the mirror)."""
    for f in (".imprimatur-record.json", "deck-state.json"):
        p = os.path.join(d, f)
        if os.path.isfile(p):
            s = json.load(open(p))
            (s.get("gates") or {}).pop(name, None)
            json.dump(s, open(p, "w"), indent=2)


def revise(d, name):
    """What a routed revision leaves: the slide's file changed and log_slide.py's row for it,
    status revised, stamped after the audits began."""
    open(os.path.join(d, name), "a").write("<!-- revised by a designer -->")
    s = json.load(open(os.path.join(d, "deck-state.json")))
    for row in s["slides"]:
        if row.get("file") == name:
            row["status"], row["updated_at"] = "revised", "2099-01-01T00:00:%02dZ" % (revise.k % 60)
    revise.k += 1
    json.dump(s, open(os.path.join(d, "deck-state.json"), "w"), indent=2)


revise.k = 0


def next_cli(d, *args):
    return subprocess.run([PY, CLI, "next", "--deck-dir", d] + list(args), capture_output=True, text=True)


def set_status(d, status):
    s = json.load(open(os.path.join(d, "deck-state.json")))
    for row in s["slides"]:
        row["status"] = status
    json.dump(s, open(os.path.join(d, "deck-state.json"), "w"), indent=2)


def main():
    import ds_config
    from gate_testkit import make_ready
    ds = ds_config.load()
    cover = ds.pick_template("cover") if hasattr(ds, "pick_template") else None
    cover = cover or sorted(f for f in os.listdir(ds.templates_dir) if f.endswith(".html"))[0]
    cover_path = cover if os.path.isabs(cover) else os.path.join(ds.templates_dir, cover if cover.endswith(".html") else cover + ".html")
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-gates-"))
    try:
        def new_deck(name):
            d = os.path.join(tmp, name)
            os.makedirs(d)
            shutil.copy(cover_path, os.path.join(d, "01-cover.html"))
            fonts = os.path.join(ds.templates_dir, "fonts")
            if os.path.isdir(fonts):
                shutil.copytree(fonts, os.path.join(d, "fonts"))
            state(d, design_system=ds.root,
                  slides=[{"n": 1, "file": "01-cover.html", "status": "pending"}])
            return d

        # slide
        d = new_deck("slide")
        rc, r = cli("slide", "--deck-dir", d, "--files", "01-cover.html")
        check("slide: the pack's cover passes the static rules and the copy lint", rc == 0, r)
        bad = os.path.join(d, "02-bad.html")
        open(bad, "w").write(open(os.path.join(d, "01-cover.html")).read().replace("<body", "<body data-x", 1)
                             .replace("</body>", "<p>Lorem ipsum dolor sit amet</p></body>", 1))
        rc, r = cli("slide", "--deck-dir", d, "--files", "02-bad.html")
        check("slide: placeholder copy FAILs", rc == 1, r)

        # chunk + deck (browser)
        if not NO_BROWSER:
            d = new_deck("chunk")
            rc, r = cli("chunk", "--deck-dir", d, "--slides", "1")
            check("chunk: a slide never logged after it was written FAILs",
                  rc == 1 and any("never logged" in p for p in r["problems"]), r)
            set_status(d, "written")
            rc, r = cli("chunk", "--deck-dir", d, "--slides", "1")
            check("chunk: logged, qa.py --files passes", rc == 0, r)
            rc, r = cli("deck", "--deck-dir", d)
            g = json.load(open(os.path.join(d, "deck-state.json"))).get("gates", {}).get("deck", {})
            check("deck: whole-deck qa.py passes and records its pass with the files' hash",
                  rc == 0 and g.get("pass") is True and g.get("files"), (r, g))

        # audits
        d = new_deck("audits")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: no start on record FAILs", rc == 1, r)
        cli("audits", "--deck-dir", d, "--begin")
        rc, r = cli("audits", "--deck-dir", d, "--not-isolated")
        check("audits: nothing changed → pass, labelled not isolated",
              rc == 0 and r.get("isolated") is False, r)
        cli("audits", "--deck-dir", d, "--begin")
        open(os.path.join(d, "01-cover.html"), "a").write("<!-- an auditor wrote this -->")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: a slide changed during the audits FAILs", rc == 1, r)
        check("audits: an unlogged edit is named as the audit role's, with the slide",
              any("01-cover.html" in p and "audit role" in p for p in r["problems"]), r)

        # audits: a revision the orchestrator routed to a designer after --begin
        d = new_deck("audits-routed")
        shutil.copy(os.path.join(d, "01-cover.html"), os.path.join(d, "02-next.html"))
        state(d, slides=[{"n": 1, "file": "01-cover.html", "status": "written"},
                         {"n": 2, "file": "02-next.html", "status": "written"}])
        cli("audits", "--deck-dir", d, "--begin")
        revise(d, "01-cover.html")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: a slide revised and logged after --begin is a routed revision, not a FAIL",
              rc == 0 and r.get("routed") == ["01-cover.html"] and not r["problems"], r)
        g = json.load(open(os.path.join(d, "deck-state.json")))["gates"]["audits"]
        check("audits: the pass is recorded against the slides as they now are, naming the routed one",
              g.get("pass") is True and g.get("routed") == ["01-cover.html"], g)
        cli("audits", "--deck-dir", d, "--begin")
        revise(d, "01-cover.html")
        open(os.path.join(d, "02-next.html"), "a").write("<!-- an auditor wrote this -->")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: beside a routed revision, an unlogged edit still FAILs and only it is blamed",
              rc == 1 and any("02-next.html" in p and "audit role" in p for p in r["problems"])
              and not any("01-cover.html" in p and "audit role" in p for p in r["problems"]), r)
        cli("audits", "--deck-dir", d, "--begin")
        s = json.load(open(os.path.join(d, "deck-state.json")))
        for row in s["slides"]:
            row["updated_at"] = "2099-01-01T00:00:00Z"
        json.dump(s, open(os.path.join(d, "deck-state.json"), "w"), indent=2)
        open(os.path.join(d, "02-next.html"), "a").write("<!-- an auditor wrote this too -->")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: a hand-edited log row alone does not clear an edit that was never logged as revised",
              rc == 1, r)

        # audits per chunk: the brand audit streamed while other chunks are still being designed
        d = new_deck("audits-chunks")
        shutil.copy(os.path.join(d, "01-cover.html"), os.path.join(d, "02-next.html"))
        state(d, slides=[{"n": 1, "file": "01-cover.html", "status": "written"},
                         {"n": 2, "file": "02-next.html", "status": "pending"}])
        rc, r = cli("audits", "--deck-dir", d, "--begin", "--slides", "1")
        g = json.load(open(os.path.join(d, "deck-state.json")))["gates"]
        check("audits --slides: the start is recorded as the chunk's own window", rc == 0 and "audits:1-1" in g
              and "audits" not in g, (r, list(g)))
        open(os.path.join(d, "02-next.html"), "a").write("<!-- chunk 2 still designing -->")
        rc, r = cli("audits", "--deck-dir", d, "--slides", "1")
        check("audits --slides: a slide of another chunk changing meanwhile is not this window's → pass", rc == 0, r)
        cli("audits", "--deck-dir", d, "--begin", "--slides", "2")
        open(os.path.join(d, "02-next.html"), "a").write("<!-- the chunk's auditor wrote this -->")
        rc, r = cli("audits", "--deck-dir", d, "--slides", "2")
        check("audits --slides: a slide of its own chunk changed with no revision logged FAILs, naming it",
              rc == 1 and any("02-next.html" in p and "audit role" in p for p in r["problems"]), r)
        cli("audits", "--deck-dir", d, "--begin")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: the deck's end check fails while a chunk window failed, naming the chunk",
              rc == 1 and any("slides 2-2" in p and "failed" in p for p in r["problems"]), r)
        cli("audits", "--deck-dir", d, "--begin", "--slides", "2")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: … and while a chunk window is still running", rc == 1
              and any("slides 2-2" in p and "still running" in p for p in r["problems"]), r)
        cli("audits", "--deck-dir", d, "--slides", "2")
        cli("audits", "--deck-dir", d, "--begin")
        rc, r = cli("audits", "--deck-dir", d)
        check("audits: every chunk window closed with a pass → the deck's audits pass", rc == 0, r)
        rc, r = cli("audits", "--deck-dir", d, "--begin", "--slides", "9")
        check("audits --slides: a slide that is not on disk is an error, nothing recorded", rc == 3, r)

        # assembly, review
        rc, r = cli("assembly", "--deck-dir", d)
        check("assembly: no index.html FAILs", rc == 1 and any("index.html" in p for p in r["problems"]), r)
        rc, r = cli("review", "--deck-dir", d)
        check("review: nothing on record FAILs", rc == 1, r)
        state(d, review={"offered": True})
        rc, r = cli("review", "--deck-dir", d)
        check("review: review.offered passes", rc == 0, r)

        # export: each strict condition on its own
        d = new_deck("export")
        make_ready(d)
        rc, r = cli("export", "--deck-dir", d)
        check("export: a ready deck passes the door", rc == 0, r)
        set_status(d, "revised")
        rc, r = cli("export", "--deck-dir", d)
        check("export: a slide not approved FAILs", rc == 1 and any("approved" in p for p in r["problems"]), r)
        make_ready(d)
        drop_gate(d, "deck")
        rc, r = cli("export", "--deck-dir", d)
        check("export: no whole-deck QA pass FAILs", rc == 1 and any("no deck run" in p for p in r["problems"]), r)

        # (1.16.0) a slide whose QA could not run holds the door, whatever pass is on record
        make_ready(d)
        gates.mark_unchecked(d, [os.path.join(d, "01-cover.html")], "no answer in 120 s")
        rc, r = cli("export", "--deck-dir", d)
        check("export: a slide marked not checked FAILs even with a current QA pass, naming the slide and the command",
              rc == 1 and any("not checked: 01-cover.html" in p and "qa.py --files" in p for p in r["problems"]), r)
        gates.record(d, "deck", True)
        check("record: another gate's record keeps the mark", list(gates.unchecked_slides(d)) == ["01-cover.html"])
        gates.clear_unchecked([os.path.join(d, "01-cover.html")])
        make_ready(d)
        rc, r = cli("export", "--deck-dir", d)
        check("export: the mark cleared → the door opens", rc == 0 and not gates.unchecked_slides(d), r)

        # record: a hand rewrite of deck-state.json cannot lose a recorded result
        make_ready(d)
        s = json.load(open(os.path.join(d, "deck-state.json")))
        s.pop("gates", None)
        json.dump(s, open(os.path.join(d, "deck-state.json"), "w"), indent=2)
        rc, r = cli("export", "--deck-dir", d)
        check("record: deck-state.json rewritten without `gates` → the recorded QA pass still counts", rc == 0, r)
        cli("audits", "--deck-dir", d, "--begin")
        g = json.load(open(os.path.join(d, "deck-state.json"))).get("gates") or {}
        check("record: the next record restores the mirror in deck-state.json",
              "deck" in g and "audits" in g, sorted(g))
        make_ready(d)
        open(os.path.join(d, "01-cover.html"), "a").write("<!-- edited after QA -->")
        rc, r = cli("export", "--deck-dir", d)
        check("export: an edit after the QA pass makes it stale", rc == 1 and any("changed since" in p for p in r["problems"]), r)
        make_ready(d)
        state(d, motion={"enabled": True})
        s = json.load(open(os.path.join(d, "deck-state.json")))
        s["gates"].pop("motion", None)
        json.dump(s, open(os.path.join(d, "deck-state.json"), "w"))
        rc, r = cli("export", "--deck-dir", d)
        check("export: a motion deck without a harness pass FAILs",
              rc == 1 and any("motion harness" in p for p in r["problems"]), r)
        # (2026-12-19) the motion gate is three recorded runs: a slide pass alone does not open the door
        make_ready(d)
        rc, r = cli("export", "--deck-dir", d)
        ok_all = rc == 0
        gates.record_pass(d, "motion-cuts", False)
        rc, r = cli("export", "--deck-dir", d)
        check("export: all three motion runs on record pass; a failed cut run (--cuts) FAILs the door and names the run",
              ok_all and rc == 1 and any("--cuts" in p and "failed" in p for p in r["problems"])
              and not any("--determinism" in p for p in r["problems"]), r)
        gates.record_pass(d, "motion-cuts", True)
        open(os.path.join(d, "01-cover.html"), "a").write("<!-- edited after the harness -->")
        gates.record_pass(d, "deck", True)
        gates.record_pass(d, "motion", True)
        rc, r = cli("export", "--deck-dir", d)
        check("export: an edit after the cut and determinism runs makes both stale, even with a fresh slide pass",
              rc == 1 and any("--cuts" in p and "changed since" in p for p in r["problems"])
              and any("--determinism" in p and "changed since" in p for p in r["problems"]), r)

        # pack: fixed for the deck once fingerprinted
        import gates as gates_mod
        pack = os.path.join(tmp, "pack-copy")
        shutil.copytree(ds.root, pack, ignore=shutil.ignore_patterns("__pycache__"))
        d = new_deck("pack")
        state(d, design_system=pack)
        make_ready(d)
        check("pack: fingerprinted (the first plan pass does this) → the door passes",
              gates_mod.record_pack(d) == os.path.realpath(pack) and cli("export", "--deck-dir", d)[0] == 0)
        manifest = os.path.join(pack, "design-system.json")
        orig = open(manifest, encoding="utf-8").read()
        open(manifest, "w", encoding="utf-8").write(orig.replace("{", '{"templateRoles2": {},', 1))
        rc, r = cli("export", "--deck-dir", d)
        check("pack: the manifest edited → the door refuses, naming the file",
              rc == 1 and r.get("stage") == "pack" and any("design-system.json" in p for p in r["problems"]), r)
        rc, r = cli("plan", "--deck-dir", d)
        rc2, r2 = cli("assembly", "--deck-dir", d)
        check("pack: and so do the other checks (plan, assembly)",
              rc == 1 and rc2 == 1 and r.get("stage") == "pack" and r2.get("stage") == "pack", (r, r2))
        p = next_cli(d)
        check("pack: imprimatur next says BLOCKED and names the way out",
              "BLOCKED" in p.stdout and "pack-accepted" in p.stdout, p.stdout[-500:])
        open(manifest, "w", encoding="utf-8").write(orig)
        open(os.path.join(pack, "templates", "99-new.html"), "w").write("<html></html>")
        rc, r = cli("export", "--deck-dir", d)
        check("pack: a template the deck does not use, added → the door passes, with a warning naming it",
              rc == 0 and any("99-new.html" in w for w in r.get("warnings", [])), r)
        os.remove(os.path.join(pack, "templates", "99-new.html"))
        rc, r = cli("export", "--deck-dir", d)
        check("pack: restored → the door passes again, no warning", rc == 0 and not r.get("warnings"), r)
        chart = os.path.join(pack, "charts", "bar-chart.html")
        if os.path.isfile(chart):
            chart_orig = open(chart, encoding="utf-8").read()
            open(chart, "w", encoding="utf-8").write(chart_orig + "\n<!-- engine upgrade -->\n")
            rc, r = cli("export", "--deck-dir", d)
            check("pack: a changed chart file the deck does not use → the door passes, with a warning",
                  rc == 0 and any("bar-chart.html" in w for w in r.get("warnings", [])), r)
            rc, r = cli("plan", "--deck-dir", d)
            check("pack: ... and the other checks are not blocked by it", r.get("stage") != "pack", r)
            open(chart, "w", encoding="utf-8").write(chart_orig)
        tw = os.path.join(pack, "tailwind.config.js")
        tw_orig = open(tw, encoding="utf-8").read()
        open(tw, "w", encoding="utf-8").write(tw_orig + "\n// edited\n")
        rc, r = cli("export", "--deck-dir", d)
        check("pack: a changed tailwind.config.js → the door refuses, naming it",
              rc == 1 and r.get("stage") == "pack" and any("tailwind.config.js" in p for p in r["problems"]), r)
        open(tw, "w", encoding="utf-8").write(tw_orig)
        tpl = os.path.join(pack, "templates", os.path.basename(cover_path))
        tpl_orig = open(tpl, encoding="utf-8").read()
        open(tpl, "w", encoding="utf-8").write(tpl_orig + "\n<!-- edited -->\n")
        rc, r = cli("export", "--deck-dir", d)
        check("pack: a changed template the deck's slide names → the door refuses, naming it",
              rc == 1 and r.get("stage") == "pack" and any(os.path.basename(cover_path) in p for p in r["problems"]), r)
        open(tpl, "w", encoding="utf-8").write(tpl_orig)
        # a record written by 1.10.2 hashes every file of the pack and has no scope marker
        rec_path = os.path.join(d, ".imprimatur-record.json")
        rec = json.load(open(rec_path))
        rec["pack"] = {"root": os.path.realpath(pack), "at": "2026-12-01T00:00:00Z",
                       "files": gates_mod.pack_files(os.path.realpath(pack))}
        json.dump(rec, open(rec_path, "w"))
        if os.path.isfile(chart):
            open(chart, "w", encoding="utf-8").write(chart_orig + "\n<!-- 1.10.2 -->\n")
            rc, r = cli("export", "--deck-dir", d)
            check("pack: a 1.10.2-style record (every file hashed) is re-scoped on read: an unused chart change "
                  "only warns", rc == 0 and r.get("warnings"), r)
            open(chart, "w", encoding="utf-8").write(chart_orig)
        open(manifest, "w", encoding="utf-8").write(orig.replace("{", '{"templateRoles2": {},', 1))
        p = next_cli(d, "--record", "pack-accepted")
        rc, r = cli("export", "--deck-dir", d)
        check("pack: the user's --record pack-accepted takes the fingerprint again; the door no longer refuses "
              "for the pack, but the whole-deck QA covered the old manifest and must run again",
              p.returncode == 0 and "BLOCKED" not in p.stdout and rc == 1 and r.get("stage") != "pack"
              and any("whole-deck QA" in x for x in r["problems"]), (p.stdout[-300:], r))
        make_ready(d)
        rc, r = cli("export", "--deck-dir", d)
        check("pack: QA recorded again on the accepted pack → the door passes", rc == 0, r)

        # imprimatur export (1.10.1): this deck passes the door, so the exporter itself runs;
        # it has no index.html, so the exporter stops, and its own exit code comes back (not 2)
        p = subprocess.run([PY, CLI, "export", "html", "--deck-dir", d, "--output", os.path.join(d, "driver.html")],
                           capture_output=True, text=True, timeout=300)
        check("imprimatur export html: a deck that passes the door reaches the exporter; its exit code is passed back",
              p.returncode not in (0, 2) and "BLOCKED" not in p.stderr and "index.html" in p.stderr
              and "did not finish" in p.stderr, (p.returncode, p.stderr[-400:]))

        # no hooks: every exporter refuses an unreviewed deck on its own
        d = new_deck("unreviewed")
        os.makedirs(os.path.join(d, ".pptx-ir"))
        open(os.path.join(d, ".pptx-ir", "01.json"), "w").write("{}")
        for name, argv in EXPORTERS.items():
            a = [x.replace("{d}", d) for x in argv]
            p = subprocess.run([PY, os.path.join(PLUGIN, a[0])] + a[1:], capture_output=True, text=True, timeout=300)
            check(f"no hooks: {name} refuses an unreviewed deck (exit 2, nothing written)",
                  p.returncode == 2 and "BLOCKED" in p.stderr
                  and not any(os.path.exists(os.path.join(d, f"x{e}")) for e in (".pdf", ".pptx", ".html")),
                  (p.returncode, p.stderr[-300:]))

        for fmt in ("pdf", "pptx", "html"):
            before = set(os.listdir(d))
            p = subprocess.run([PY, CLI, "export", fmt, "--deck-dir", d], capture_output=True, text=True, timeout=300)
            check(f"imprimatur export {fmt}: an unreviewed deck is refused at the door (exit 2, nothing written)",
                  p.returncode == 2 and "refused at the export door" in p.stderr and set(os.listdir(d)) == before,
                  (p.returncode, p.stderr[-300:], set(os.listdir(d)) - before))

        # apply_fix.py: the round's mechanical fixes by script, re-checked, or put back
        d = new_deck("apply-fix")
        subprocess.run([PY, os.path.join(HERE, "log_slide.py"), "--deck-dir", d, "--n", "1", "--template",
                        os.path.splitext(os.path.basename(cover_path))[0], "--visual", "none", "--focal", "cover",
                        "--status", "approved"], capture_output=True, text=True)
        slide = os.path.join(d, "01-cover.html")
        raw = open(slide, "rb").read()
        ln = next(i + 1 for i, l in enumerate(raw.decode().split("\n")) if 'id="slide"' in l)
        af = os.path.join(HERE, "apply_fix.py")

        def fix(*a):
            return subprocess.run([PY, af, "--deck-dir", d] + list(a), capture_output=True, text=True, timeout=600)
        p = fix("--fix", "1", str(ln), 'id="slide"', 'id="slide"><p>x</p')
        check("apply_fix: a fix that adds markup is not mechanical — refused, nothing changed",
              p.returncode == 1 and "markup" in p.stdout and open(slide, "rb").read() == raw, p.stdout + p.stderr)
        p = fix("--fix", "1", str(ln + 40), 'id="slide"', 'id="slide" ')
        check("apply_fix: text that is not on the named line (±2) is refused, nothing changed",
              p.returncode == 1 and "is not on line" in p.stdout and open(slide, "rb").read() == raw, p.stdout)
        p = fix("--fix", "1", str(ln), 'id="slide"', 'id="slide" style="color:#123456"')
        # the edit puts a planned slide's motion out of date: that alone never undoes it (2026-12-24)
        import types
        import apply_fix
        was_run, was_gate = apply_fix.subprocess.run, apply_fix.gates.gate_slide
        late = "motion spec is STALE — the body changed after choreography"
        said = lambda found: types.SimpleNamespace(stdout=json.dumps({"pass": False, "total_failures": len(found),
                                                                      "render_checks": {"01-x.html": {"motion_fails": found}}}), stderr="")
        apply_fix.gates.gate_slide = lambda deck, paths: {"problems": []}
        got = []
        for found in ([late], [late, "motion: a beat is over budget"]):
            apply_fix.subprocess.run = lambda *a, found=found, **k: said(found)
            got.append(apply_fix.recheck(d, ["01-x.html"]))
        apply_fix.subprocess.run, apply_fix.gates.gate_slide = was_run, was_gate
        check("apply_fix: an out-of-date motion plan does not undo a fix, any other finding does",
              got[0] == (True, []) and got[1][0] is False and "1 failure(s)" in got[1][1][0], got)
        check("apply_fix: a fix that breaks the static rules is reverted byte for byte, for the designer",
              p.returncode == 1 and "REVERTED" in p.stdout and open(slide, "rb").read() == raw, p.stdout + p.stderr)
        if not NO_BROWSER:
            p = fix("--fix", "01-cover.html", str(ln), 'id="slide"', 'id="slide" ')
            row = json.load(open(os.path.join(d, "deck-state.json")))["slides"][0]
            check("apply_fix: a mechanical fix is applied, re-checked (static, copy lint, qa.py) and logged revised",
                  p.returncode == 0 and "fixed  01-cover.html" in p.stdout and open(slide, "rb").read() != raw
                  and row.get("status") == "revised", p.stdout + p.stderr)

        # fail closed: the door cannot read the state → exporters refuse; the hook lets it pass
        d = new_deck("broken")
        open(os.path.join(d, "deck-state.json"), "w").write("{not json")
        open(os.path.join(d, "annotations.json"), "w").write(json.dumps({"annotations": []}))
        p = subprocess.run([PY, os.path.join(PLUGIN, "skills/pdf-export/scripts/batch_convert.py"),
                            "--deck-dir", d, "--output", os.path.join(d, "x.pdf")], capture_output=True, text=True)
        check("fail closed: an unreadable deck-state.json → the exporter refuses",
              p.returncode == 2 and "could not run" in p.stderr, (p.returncode, p.stderr[-300:]))
        hook = subprocess.run([PY, os.path.join(PLUGIN, "hooks", "export_gate.py")], capture_output=True, text=True,
                              input=json.dumps({"tool_input": {"command": f'python3 batch_convert.py --deck-dir "{d}" --output x.pdf'}}))
        check("fail open: the hook lets the same command through (the exporter refuses it)",
              hook.returncode == 0, (hook.returncode, hook.stderr[-300:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
