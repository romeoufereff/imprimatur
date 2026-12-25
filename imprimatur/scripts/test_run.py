#!/usr/bin/env python3
"""`imprimatur run` and the CLI's script doors, on scratch decks.

  steps     every step's `run` list in pipeline.json is `imprimatur …` commands the CLI knows
            (a tool, `check <gate>` with a real gate, or `blind render|verdict`), and a wait
            item names a role and a file
  tools     each door builds the script's own command line: the deck where that script takes
            it (--deck-dir, --deck, the first positional, or only when given), other
            arguments unchanged, --help the script's own; a slide file named for `body`
            resolves against the deck; `strip` defaults its sheet to scratch/contact.png
  doors     `imprimatur header` and `imprimatur log --summary` run the scripts for real
  same      `run 7` on one copy of a scratch deck and the scripts by hand (assemble_deck.py,
            then `check assembly`) on another record the same gate: both pass, both current
  stop      a failing script stops the run: exit non-zero, the fix and `then:` lines, the
            check after it never runs, nothing recorded for it
  wait      7b on a motion deck whose slide the motion director takes: the auto plan, then
            WAIT until motion/director.json exists; with it, the gate and the contact sheet
            (--dry-run: no browser)
  agent     `run` with no step at an agent step runs nothing and says who does it
  plan      `run 4a` records gates.plan exactly as `check plan` does (a failing plan: both FAIL)
  chain     `run` with no step at 7 on a static deck goes on into 8 and records the whole-deck
            QA (browser; skipped with --no-browser)

Usage:  python3 scripts/test_run.py [--no-browser]
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import gates  # noqa: E402
import process  # noqa: E402
import run_cmd  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
PY = sys.executable
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
NO_BROWSER = "--no-browser" in sys.argv
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-600:]}"))


def cli(*args):
    p = subprocess.run([PY, CLI] + list(args), capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def run_json(d, *args):
    p = subprocess.run([PY, CLI, "run"] + list(args) + ["--deck-dir", d, "--json"], capture_output=True, text=True)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, {"log": [p.stdout + p.stderr], "ran": []}


def state(d, **kw):
    p = os.path.join(d, "deck-state.json")
    s = json.load(open(p)) if os.path.isfile(p) else {}
    s.update(kw)
    json.dump(s, open(p, "w"), indent=2)
    return s


def gate(d, name):
    return (gates.load_state(d) or {}).get("gates", {}).get(name) or {}


def text(r):
    return "\n".join(r.get("log") or [])


def test_steps():
    known = set(run_cmd.TOOLS) | {"check", "blind"}
    bad = []
    for s in process.PIPELINE["steps"]:
        for item in s.get("run") or []:
            if isinstance(item, dict):
                if not (item.get("wait") in process.PIPELINE["roles"] and item.get("file")):
                    bad.append((s["id"], item))
                continue
            argv = shlex.split(item)
            if argv[0] not in known or (argv[0] == "check" and argv[1] not in gates.GATES) \
                    or (argv[0] == "blind" and argv[1] not in run_cmd.BLIND[1]):
                bad.append((s["id"], item))
    check("every step's run list is imprimatur commands the CLI knows", not bad, bad)
    check("7 and 7b run their scripts through the CLI, not python3 by path",
          all("python3" not in (process.STEPS[i].get("check") or "") for i in ("7", "7b")),
          [process.STEPS[i].get("check") for i in ("7", "7b")])


def test_tools(tmp):
    d = os.path.join(tmp, "tools")
    os.makedirs(d)
    open(os.path.join(d, "03-x.html"), "w").write("<html><body>x</body></html>")
    a = run_cmd.tool_argv
    s = lambda rel: os.path.join(PLUGIN, rel)  # noqa: E731
    check("qa: --deck-dir D, other arguments unchanged",
          a("qa", ["--deck-dir", d, "--files", "03-x.html", "--json"])
          == [PY, s("scripts/qa.py"), "--deck-dir", d, "--files", "03-x.html", "--json"])
    check("harness: the deck as the first positional",
          a("harness", ["--deck-dir", d, "--cuts"]) == [PY, s("scripts/motion_harness.py"), d, "--cuts"])
    check("strip: --deck D and the contact sheet under scratch/ by default",
          a("strip", ["--deck-dir", d]) == [PY, s("scripts/motion_strip.py"), "--deck", d, "--out",
                                            os.path.join(d, "scratch", "contact.png")])
    check("strip: an --out given is kept", a("strip", ["--deck-dir", d, "--out", "x.png"])[-1] == "x.png")
    check("header: ds_config.py --header, the deck only when named",
          a("header", ["--deck-dir", d]) == [PY, s("scripts/ds_config.py"), "--header", "--deck-dir", d]
          and "--deck-dir" not in a("header", []) if not os.environ.get("DECK") else True)
    check("body: a slide file resolves against the deck",
          a("body", ["--deck-dir", d, "03-x.html"]) == [PY, s("scripts/slide_body.py"), os.path.join(d, "03-x.html")])
    check("--help is the script's own", a("log", ["--help"]) == [PY, s("scripts/log_slide.py"), "--help"])
    check("review and edits are the deck-review skill's scripts",
          a("review", ["--deck-dir", d])[1].endswith("skills/deck-review/scripts/build_review.py")
          and a("edits", ["--deck-dir", d, "--check"])[-1] == "--check")
    check("every door names a script that exists",
          all(os.path.isfile(os.path.join(PLUGIN, v[0])) for v in run_cmd.TOOLS.values())
          and os.path.isfile(os.path.join(PLUGIN, run_cmd.BLIND[0])))
    rc, out = cli("blind", "render", "--help")
    check("blind render: blind_crit.py's own subcommand", rc == 0 and "--round" in out, out)
    rc, out = cli("nonsense")
    check("an unknown command names the commands", rc == 2 and "run" in out and "qa" in out, out)


def new_deck(tmp, name, ds, cover_path, n=1, **kw):
    d = os.path.join(tmp, name)
    os.makedirs(d)
    for i in range(1, n + 1):
        shutil.copy(cover_path, os.path.join(d, f"{i:02d}-s{i}.html"))
    fonts = os.path.join(ds.templates_dir, "fonts")
    if os.path.isdir(fonts):
        shutil.copytree(fonts, os.path.join(d, "fonts"))
    open(os.path.join(d, "deck-brief.md"), "w").write("# Deck brief — Scratch\n\n**Client:** Test\n")
    open(os.path.join(d, "design-decisions.md"), "w").write("# Design decisions\n")
    base = dict(design_system=ds.root, runner="subagents", motion={"enabled": False},
                skeleton={"approved": True},
                slides=[{"n": i, "file": f"{i:02d}-s{i}.html", "status": "approved", "template": "cover"}
                        for i in range(1, n + 1)])
    base.update(kw)
    state(d, **base)
    return d


def main():
    import ds_config
    ds = ds_config.load()
    cover = ds.pick_template("cover") if hasattr(ds, "pick_template") else None
    cover = cover or sorted(f for f in os.listdir(ds.templates_dir) if f.endswith(".html"))[0]
    cover_path = cover if os.path.isabs(cover) else os.path.join(
        ds.templates_dir, cover if cover.endswith(".html") else cover + ".html")
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-run-"))
    try:
        test_steps()
        test_tools(tmp)

        # doors that run for real (no browser)
        d0 = new_deck(tmp, "doors", ds, cover_path)
        rc, out = cli("header", "--deck-dir", d0)
        check("imprimatur header prints the header line", rc == 0 and "PLUGIN=" in out and "DECK=" in out, out)
        rc, out = cli("log", "--deck-dir", d0, "--summary")
        check("imprimatur log --summary runs log_slide.py on the deck", rc == 0, out)

        # same: run 7 vs the scripts by hand
        da = new_deck(tmp, "via-run", ds, cover_path, n=2)
        db = new_deck(tmp, "by-hand", ds, cover_path, n=2)
        rc_a, r = run_json(da, "7")
        pa = subprocess.run([PY, os.path.join(PLUGIN, "scripts", "assemble_deck.py"), "--deck-dir", db],
                            capture_output=True, text=True)
        rc_b = pa.returncode
        if rc_b == 0:
            rc_b = subprocess.run([PY, CLI, "check", "assembly", "--deck-dir", db], capture_output=True).returncode
        ga, gb = gate(da, "assembly"), gate(db, "assembly")
        if pa.returncode == 2:                    # no Tailwind CLI on this machine: both refuse alike
            check("run 7 without a Tailwind CLI fails as assemble_deck.py does, nothing recorded",
                  rc_a == 2 and not ga and not gb, (rc_a, text(r)))
        else:
            check("run 7: assemble then check assembly, both ok",
                  rc_a == 0 and [x["cmd"] for x in r["ran"]] == ["imprimatur assemble", "imprimatur check assembly"],
                  text(r))
            check("run 7 records gates.assembly as the scripts by hand do (pass, current files)",
                  rc_b == 0 and ga.get("pass") and gb.get("pass")
                  and ga.get("files") == gates.files_hash(da, "assembly")
                  and gb.get("files") == gates.files_hash(db, "assembly")
                  and set(ga) == set(gb), (ga, gb))
            check("the run ends with the step now due", "NEXT" in text(r) or "DONE" in text(r), text(r))

        # stop: a failing script stops the run before the check after it
        dc = new_deck(tmp, "stop", ds, cover_path)
        state(dc, slides=[])
        rc, r = run_json(dc, "7")
        t = text(r)
        check("a failing script stops the run: exit 1, fix and then lines",
              rc == 1 and "FAIL  imprimatur assemble" in t and "fix:" in t and "then: imprimatur run 7" in t, t)
        check("the check after the failure never ran and recorded nothing",
              [x["cmd"] for x in r["ran"]] == ["imprimatur assemble"] and not gate(dc, "assembly"), r["ran"])

        # wait: 7b on a motion deck with a slide for the motion director
        dw = new_deck(tmp, "wait", ds, cover_path, n=2, motion={"enabled": True})
        s = json.load(open(os.path.join(dw, "deck-state.json")))
        s["slides"][1].update(visual="chart", template="13-bar-chart")
        json.dump(s, open(os.path.join(dw, "deck-state.json"), "w"), indent=2)
        rc, r = run_json(dw, "7b", "--dry-run")
        t = text(r)
        check("7b waits for the motion director after the auto plan",
              rc == 0 and "would run  imprimatur choreograph --deck-dir" in t and "WAIT" in t
              and "motion/director*.json" in t and "check motion" not in t, t)
        rc, r = run_json(dw, "7b", "--dry-run", "--late")
        t = text(r)
        check("--late does not stand in for a scene where the slide has no labels, and says so",
              "WAIT" in t and "--late cannot stand in" in t and "check motion" not in t, t)
        import scene_files
        os.makedirs(os.path.join(dw, "motion"), exist_ok=True)
        slide = s["slides"][1]["file"]
        with open(os.path.join(dw, "motion-thesis.md"), "w") as f:
            f.write("Moves: 2 — the bar walks to its place\n")
        scene_files.write_labels(dw, {slide: {"name": "labels", "beats": [{"id": "bar", "effect": "fade", "sel": "#a", "at": 0}]}}, [slide])
        rc, r = run_json(dw, "7b", "--dry-run")
        t = text(r)
        check("a slide on the `Moves:` line is waited for by name, with the way to go on without it",
              "WAIT" in t and slide in t and "--late" in t and "cannot" not in t, t)
        rc, r = run_json(dw, "7b", "--dry-run", "--late")
        t = text(r)
        check("--late goes on with the script's scene and names the slide",
              "WAIT" not in t and "late" in t and slide in t and "imprimatur check motion" in t, t)
        os.remove(os.path.join(dw, "motion-thesis.md"))
        os.remove(os.path.join(dw, "motion", "labels.json"))
        os.makedirs(os.path.join(dw, "motion"), exist_ok=True)
        open(os.path.join(dw, "motion", "director.json"), "w").write("{}")
        rc, r = run_json(dw, "7b", "--dry-run")
        t = text(r)
        check("with director.json on disk: the gate and the contact sheet follow",
              rc == 0 and "WAIT" not in t and "imprimatur check motion" in t and "imprimatur strip" in t, t)
        dn = new_deck(tmp, "static7b", ds, cover_path)
        rc, r = run_json(dn, "7b")
        check("7b on a static deck runs nothing", rc == 0 and "motion is off" in text(r) and not r["ran"], text(r))

        # agent: no step at an agent step runs nothing
        dg = new_deck(tmp, "agent", ds, cover_path)   # due: 3 (no narrative-outline.md yet)
        rc, r = run_json(dg)
        check("run with no step at an agent step runs nothing and says who does it",
              rc == 0 and not r["ran"] and "an agent or the user does this step" in text(r), text(r))

        # plan: run 4a records what check plan records
        dp1 = new_deck(tmp, "plan-run", ds, cover_path)
        dp2 = new_deck(tmp, "plan-check", ds, cover_path)
        rc1, r = run_json(dp1, "4a")
        rc2, out = cli("check", "plan", "--deck-dir", dp2)
        g1, g2 = gate(dp1, "plan"), gate(dp2, "plan")
        check("run 4a and check plan agree (exit, gates.plan)",
              rc1 == rc2 and bool(g1) and g1.get("pass") == g2.get("pass"), (rc1, rc2, g1, g2, text(r)))

        # chain: 7 → (7b skipped on a static deck) → 8, with the browser
        if not NO_BROWSER:
            dx = new_deck(tmp, "chain", ds, cover_path)
            for k in ("plan", "art", "deck", "ambition", "audits", "blind"):
                gates.record(dx, k, True)
            open(os.path.join(dx, "narrative-outline.md"), "w").write("# o\n")
            open(os.path.join(dx, "art-direction.md"), "w").write("# a\n")
            rc, r = run_json(dx)
            cmds = [x["cmd"] for x in r["ran"]]
            if any(x["rc"] == 2 for x in r["ran"] if x["cmd"] == "imprimatur assemble"):
                check("chain: skipped (no Tailwind CLI)", True)
            else:
                check("run with no step goes on from 7 into 8 (static deck: 7b skipped)",
                      cmds[:3] == ["imprimatur assemble", "imprimatur check assembly", "imprimatur check deck"], text(r))
                check("the chained whole-deck QA is recorded as check deck records it",
                      gate(dx, "deck").get("files") == gates.files_hash(dx, "deck"), gate(dx, "deck"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n = len(results)
    print(f"\n{sum(results)}/{n} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
