#!/usr/bin/env python3
"""The engine runs from a bare copy of its folder, the way any agent might install it.

A bare copy is `imprimatur/` without the one agent's install manifest, its hooks and its
role files, in a scratch folder far from this repository, with no DECK_DESIGN_SYSTEM and
no IMPRIMATUR_ROOT. In it:

  1. `bin/imprimatur doctor --json` finds the engine root from its own location (the copy,
     not this checkout) and resolves the default pack inside the copy.
  2. `ds_config.py` resolves the same default pack.
  3. Every skill script that finds the root inline starts (`--help`), and svgkit imports.
  4. A second pack, named by DECK_DESIGN_SYSTEM, checks a template: validate.py always,
     qa.py too in the full run (it starts a browser).
  5. A script copied out of the tree on its own refuses with a message naming
     IMPRIMATUR_ROOT, and runs once IMPRIMATUR_ROOT names the copy.

Usage:  python3 scripts/test_portable_root.py [--no-browser]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
REPO = os.path.dirname(PLUGIN)
PY = sys.executable
NO_BROWSER = "--no-browser" in sys.argv

# What a bare install leaves out: every agent adapter, and the files generated from one (the
# manifest folder, hooks, role definitions). What stays: pipeline.json, roles/, the engine, skills.
LEAVE_OUT = {".claude-plugin", "hooks", "agents", "adapters", "node_modules", "__pycache__", ".pytest_cache"}
INLINE_ROOT_SCRIPTS = [
    "skills/pptx-export/scripts/build_pptx.py",
    "skills/pptx-export/scripts/extract_ir.py",
    "skills/pptx-export/scripts/ir_preview.py",
    "skills/pptx-export/scripts/svg2shapes.py",
    "skills/pdf-export/scripts/verify_pdf_export.py",
    "skills/deck-review/scripts/build_review.py",
    "skills/design-system-forge/scripts/verify_pack.py",
]

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  {detail}"))


def run(argv, env, cwd, timeout=180):
    p = subprocess.run(argv, env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def second_pack():
    """A pack other than the default to point DECK_DESIGN_SYSTEM at: packs/acme in this
    repository, else none (the public snapshot ships ACME as the default)."""
    p = os.path.join(REPO, "packs", "acme")
    return p if os.path.isfile(os.path.join(p, "design-system.json")) else None


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-bare-"))
    try:
        copy = os.path.join(tmp, "anywhere", "imprimatur")
        shutil.copytree(PLUGIN, copy, ignore=lambda d, names: [n for n in names if n in LEAVE_OUT])
        env = {k: v for k, v in os.environ.items()
               if k not in ("DECK_DESIGN_SYSTEM", "IMPRIMATUR_ROOT", "DECK", "CLAUDE_PLUGIN_ROOT")}
        work = os.path.join(tmp, "work")
        os.makedirs(work)

        # 1. doctor
        rc, out, err = run([PY, os.path.join(copy, "bin", "imprimatur"), "doctor", "--json"], env, work)
        try:
            rows = json.loads(out)["rows"]
        except ValueError:
            rows = []
        eng = [r["msg"] for r in rows if r["area"] == "engine" and r["level"] == "ok"]
        check("doctor finds the copy's root from its own location",
              any(m.startswith(f"root {copy} ") and "this file" in m for m in eng), f"{eng} {err[-300:]}")
        pk = [r["msg"] for r in rows if r["area"] == "pack" and r["level"] == "ok"]
        check("doctor resolves the default pack inside the copy",
              any(os.path.join(copy, "design-system") in m and "(from default)" in m for m in pk), str(pk))
        links = [r for r in rows if r["area"] == "symlinks" and r["level"] != "ok"]
        check("doctor finds no symlink in the copy", not links, str(links))

        # 2. ds_config
        rc, out, err = run([PY, os.path.join(copy, "scripts", "ds_config.py")], env, work)
        check("ds_config resolves the copy's default pack",
              rc == 0 and os.path.join(copy, "design-system") in out, (out + err)[-300:])

        # 3. inline root finders
        for rel in INLINE_ROOT_SCRIPTS:
            rc, out, err = run([PY, os.path.join(copy, rel), "--help"], env, work)
            check(f"{rel} starts", rc == 0, err[-300:])
        rc, out, err = run([PY, "-c", "import svgkit.presets"], env, os.path.join(copy, "skills", "svg-reconstruct"))
        check("svgkit.presets imports", rc == 0, err[-300:])

        # 4. another pack through the environment
        pack = second_pack()
        if pack:
            with open(os.path.join(pack, "design-system.json"), encoding="utf-8") as f:
                name = json.load(f).get("name", "")
            deck = os.path.join(tmp, "deck")
            os.makedirs(deck)
            tpl = sorted(f for f in os.listdir(os.path.join(pack, "templates")) if f.endswith(".html"))[0]
            shutil.copy(os.path.join(pack, "templates", tpl), os.path.join(deck, tpl))
            if os.path.isdir(os.path.join(pack, "templates", "fonts")):
                shutil.copytree(os.path.join(pack, "templates", "fonts"), os.path.join(deck, "fonts"))
            penv = dict(env, DECK_DESIGN_SYSTEM=pack)
            rc, out, err = run([PY, os.path.join(copy, "scripts", "validate.py"), os.path.join(deck, tpl)], penv, work)
            check(f"validate.py passes {tpl} against {name or 'the second pack'}",
                  rc == 0 and (not name or name in out), (out + err)[-400:])
            if not NO_BROWSER:
                rc, out, err = run([PY, os.path.join(copy, "scripts", "qa.py"), os.path.join(deck, tpl)],
                                   penv, work, timeout=300)
                check(f"qa.py passes {tpl} from the bare copy", rc == 0, (out + err)[-400:])
        else:
            print("SKIP  no second pack in this checkout")

        # 5. the process runs from the copy with no adapter: neutral words, the copy's briefs
        nd = os.path.join(tmp, "next-deck")
        os.makedirs(nd)
        cli = os.path.join(copy, "bin", "imprimatur")
        run([PY, cli, "next", "--deck-dir", nd, "--set-runner", "sequential"], env, work)
        for f in ("deck-brief.md", "design-decisions.md"):
            open(os.path.join(nd, f), "w").write("# x")
        with open(os.path.join(nd, "deck-state.json")) as f:
            st = json.load(f)
        st.update(motion={"enabled": False}, skeleton={"approved": True})
        with open(os.path.join(nd, "deck-state.json"), "w") as f:
            json.dump(st, f)
        rc, out, err = run([PY, cli, "next", "--deck-dir", nd, "--json"], env, work)
        try:
            r = json.loads(out)
        except ValueError:
            r = {}
        step = r.get("step") or {}
        check("imprimatur next runs from the copy: step 3, the copy's brief, no agent named",
              rc == 0 and step.get("id") == "3" and r.get("agent") is None
              and os.path.join(copy, "roles", "deck-narrative.md") in step.get("how", ""), (out + err)[-400:])

        # 6. a script copied out of the tree
        alone = os.path.join(tmp, "alone")
        os.makedirs(alone)
        shutil.copy(os.path.join(copy, "skills", "pdf-export", "scripts", "verify_pdf_export.py"), alone)
        script = os.path.join(alone, "verify_pdf_export.py")
        rc, out, err = run([PY, script, "--help"], env, work)
        check("a script out of the tree refuses and names IMPRIMATUR_ROOT",
              rc != 0 and "IMPRIMATUR_ROOT" in err, err[-300:])
        rc, out, err = run([PY, script, "--help"], dict(env, IMPRIMATUR_ROOT=copy), work)
        check("…and runs once IMPRIMATUR_ROOT names the copy", rc == 0, err[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
