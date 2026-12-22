#!/usr/bin/env python3
"""build_adapters.py and pipeline.json.

  - the committed generated files are what pipeline.json writes now (--check passes)
  - an edit to a role brief, a hook binding or the version makes --check fail, naming the file;
    running the build brings it back in sync
  - every role file an adapter generates carries the brief verbatim apart from its notes, every
    note marker is filled, and the tools are exactly the role's abilities in the adapter's words
  - a marker with no note fails the build; a brief, hook script or skill that is missing fails it
  - each agent's manifest (adapter.json → manifest) names only paths that exist, every MCP server
    an adapter declares starts a script that exists, the plugin has no root plugin.json (one agent
    reads it before its own manifest and then loads no hooks), and every skill's frontmatter keeps
    the Agent Skills rules
  - pipeline.json: every step's roles are roles or the orchestrator/user, every step's gate and
    every gate is one gates.py runs, every brief and hook script exists, and the steps are the
    ones `imprimatur next` walks

Runs on a copy of the plugin's text files in a scratch folder. No agent is named here: the
adapters are read from adapters/*/adapter.json. Usage: python3 scripts/test_adapters.py
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import build_adapters as ba  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
BUILD = os.path.join(HERE, "build_adapters.py")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def run(root, *extra):
    return subprocess.run([sys.executable, BUILD, "--root", root] + list(extra), capture_output=True, text=True)


def copy_tree(dst):
    """The parts of the plugin the build reads and writes."""
    for rel in ["pipeline.json", "roles", "adapters", "agents", "hooks", "skills", "package.json"]:
        if not os.path.exists(os.path.join(PLUGIN, rel)):
            continue
        src = os.path.join(PLUGIN, rel)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, rel),
                            ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.pdf", "*.pptx", "evals",
                                                          "node_modules", "fonts", "templates"))
        else:
            shutil.copy2(src, os.path.join(dst, rel))
    for d, _s, names in os.walk(os.path.join(PLUGIN)):
        if os.path.basename(d).endswith("-plugin") and "plugin.json" in names:
            rel = os.path.relpath(d, PLUGIN)
            shutil.copytree(d, os.path.join(dst, rel), dirs_exist_ok=True)
        if d.count(os.sep) - PLUGIN.count(os.sep) > 0:
            _s[:] = []


def edit(root, rel, fn):
    p = os.path.join(root, rel)
    s = open(p, encoding="utf-8").read()
    open(p, "w", encoding="utf-8").write(fn(s))


def main():
    pipe = ba.load_pipeline(PLUGIN)
    p = run(PLUGIN, "--check")
    check("the committed generated files are in sync with pipeline.json", p.returncode == 0, p.stdout)

    # pipeline.json against the engine
    roles = set(pipe["roles"])
    check("every step's roles are pipeline roles (or the orchestrator / the user)",
          all(r in roles | {"orchestrator", "user"} for s in pipe["steps"]
              for r in s["roles"] + list(s.get("roles_when", {}))))
    check("every gate a step names, and every gate listed, is one gates.py runs",
          all(s.get("gate", "deck") in gates.GATES for s in pipe["steps"]) and set(pipe["gates"]) == set(gates.GATES),
          (sorted(pipe["gates"]), gates.GATES))
    check("every brief, hook script and skill exists", not ba.problems_in(PLUGIN, pipe), ba.problems_in(PLUGIN, pipe))
    import process
    check("the steps are the ones next walks, in order",
          [s["id"] for s in pipe["steps"]] == [describe()["id"] for describe, _ in process.steps(process.Deck(PLUGIN))])

    # 1.10.3: tables have their own file, named by the role, the intake reference, the skill and the pipeline
    for rel in ("roles/source-extract.md", "skills/imprimatur/references/phase-1-intake.md",
                "skills/imprimatur/SKILL.md", "pipeline.json"):
        text = open(os.path.join(PLUGIN, rel), encoding="utf-8").read()
        check(f"{rel}: the source tables have their own file (Input/source-tables.md)", "source-tables.md" in text)
    role = open(os.path.join(PLUGIN, "roles/source-extract.md"), encoding="utf-8").read()
    check("source-extract: the tables file has its own 6 KB allowance and names the tables it left out",
          "up to 6 KB of its own" in role and "Tables left out" in role)
    # 2026-12-22: on 23 real sources a flat 6 KB cap dropped dates and definitions, and a quote lost what it was about
    check("source-extract: a quote is stored with what it is about, and the notes' cap grows with the sources",
          "stored with what it is about" in role and "0.5 KB more for each further one" in role)
    check("… intake gives the same cap", "0.5 KB\nmore for each further one, 16 KB at most" in
          open(os.path.join(PLUGIN, "skills/imprimatur/references/phase-1-intake.md"), encoding="utf-8").read())
    check("a role that takes a fact from a raw source adds it to the notes (deck-narrative)", "add to the notes" in
          open(os.path.join(PLUGIN, "roles/deck-narrative.md"), encoding="utf-8").read())
    check("source-extract writes both files (pipeline.json)",
          set(pipe["roles"]["source-extract"]["writes"]) == {"Input/source-notes.md", "Input/source-tables.md"})

    # scratch files (2026-12): agents writing to one shared scratch folder overwrote each other's renders;
    # every scratch path in a brief is the agent's own, scratch/<role>-<chunk or slide id>/
    shared = []
    for role, r in pipe["roles"].items():
        for n, line in enumerate(open(os.path.join(PLUGIN, r["brief"]), encoding="utf-8"), 1):
            for m in re.finditer(r"scratch/([\w.$<>-]+)/", line):
                if not re.fullmatch(re.escape(role) + r"-[\w.$<>-]+", m.group(1)):
                    shared.append(f"{r['brief']}:{n} {m.group(0)}")
    check("every scratch path in a role brief is a per-agent folder, scratch/<role>-<chunk or slide id>/", not shared, shared)

    # a brief that says it updates a file "in place" needs the ability to edit one
    for role, r in pipe["roles"].items():
        text = open(os.path.join(PLUGIN, r["brief"]), encoding="utf-8").read()
        if re.search(r"\bin place\b", text, re.I):
            check(f"{role}: its brief says 'in place', so it has the edit ability",
                  "edit" in r["abilities"], r["abilities"])

    # each generated role file: brief verbatim around the notes, tools = abilities
    gen = ba.generate(PLUGIN)
    for name, folder, adapter in ba.adapters(PLUGIN):
        if name not in gen:
            continue
        files, missing = gen[name]
        check(f"{name}: every note marker in the briefs has a note", not missing, missing)
        if not adapter.get("role_file"):
            continue
        for role, r in pipe["roles"].items():
            rel = adapter["role_file"].format(role=role)
            if role in adapter.get("builtin_roles", {}):
                check(f"{name}: {role} runs as a built-in agent type, no file generated", rel not in files, rel)
                continue
            if rel not in files:
                check(f"{name}: {role} has a generated file", False, sorted(files))
                continue
            text = files[rel]
            if rel.endswith(".toml"):
                d = tomllib.loads(text)
                check(f"{name}: {role} is a custom agent file (name, description, instructions)",
                      d.get("name") == adapter.get("agent_prefix", "") + role
                      and d.get("description") == r["description"], d.get("name"))
                text = d.get("developer_instructions", "")
            brief = open(os.path.join(PLUGIN, r["brief"]), encoding="utf-8").read()
            parts = re.split(r"[ \t]*<!--\s*adapter-note:\s*[\w-]+\s*-->[ \t]*\n", brief)
            check(f"{name}: {role} carries its brief verbatim apart from the notes",
                  all(part in text for part in parts) and "adapter-note" not in text)
            if "tools" not in adapter:
                continue
            want = []
            for a in r["abilities"]:
                want += [t for t in adapter["tools"][a] if t not in want]
            m = re.search(r"^tools:\s*(.+)$", text, re.M)
            check(f"{name}: {role} tools are its abilities ({', '.join(r['abilities'])})",
                  m and [t.strip() for t in m.group(1).split(",")] == want, m and m.group(1))

    # the agents' own manifests and MCP servers, from adapter.json; the skills, as the Agent Skills
    # rules have them (one agent skips a skill whose frontmatter breaks them)
    check("no root plugin.json: one agent reads it before its own manifest, and then loads no hooks",
          not os.path.exists(os.path.join(PLUGIN, "plugin.json")))
    man_paths, servers = [], []
    for name, _f, a in ba.adapters(PLUGIN):
        if a.get("manifest"):
            man = json.load(open(os.path.join(PLUGIN, a["manifest"]), encoding="utf-8"))
            man_paths += [(a["manifest"], v) for v in man.values() if isinstance(v, str) and v.startswith("./")]
            check(f"{name}: {a['manifest']} carries the plugin's name and version",
                  man.get("name") == pipe["plugin"]["name"] and man.get("version") == pipe["plugin"]["version"], man)
        for srv in a.get("mcp_servers", {}).values():
            cwd = os.path.normpath(os.path.join(PLUGIN, srv.get("cwd", ".")))
            servers += [os.path.join(cwd, re.sub(r"^\$\{\w+\}", PLUGIN, x)) for x in srv.get("args", []) if x.endswith(".py")]
    check("every path a manifest names exists", man_paths and all(os.path.exists(os.path.join(PLUGIN, v)) for _m, v in man_paths), man_paths)
    check("every MCP server an adapter declares starts a script that exists",
          servers and all(os.path.isfile(x) for x in servers), servers)
    allowed = {"name", "description", "license", "allowed-tools", "metadata", "compatibility"}
    bad = []
    for sk in sorted(glob.glob(os.path.join(PLUGIN, "skills", "*", "SKILL.md"))):
        folder = os.path.basename(os.path.dirname(sk))
        fm = open(sk, encoding="utf-8").read().split("---", 2)[1]
        keys = re.findall(r"^([A-Za-z][\w-]*):", fm, re.M)
        name = re.search(r"^name:\s*(.+)$", fm, re.M)
        desc = re.search(r"^description:\s*(.+)$", fm, re.M)
        if not set(keys) <= allowed or not name or name.group(1).strip().strip("'\"") != folder \
                or not desc or len(desc.group(1).strip().strip("'\"")) > 1024 or folder != folder.lower():
            bad.append(folder)
    check("every skill's frontmatter keeps the Agent Skills rules (fields, name = folder, description ≤ 1024)",
          not bad, bad)

    # drift is caught and repaired, on a scratch copy
    tmp = tempfile.mkdtemp(prefix="imprimatur-adapters-")
    try:
        copy_tree(tmp)
        p = run(tmp, "--check")
        check("scratch copy starts in sync", p.returncode == 0, p.stdout)
        edit(tmp, "roles/deck-narrative.md", lambda s: s + "\nOne more line.\n")
        p = run(tmp, "--check")
        check("a brief edited, not rebuilt: --check fails and names the generated file",
              p.returncode == 1 and "deck-narrative.md" in p.stdout, p.stdout)
        p = run(tmp)
        p2 = run(tmp, "--check")
        check("the build writes it; --check passes again", p.returncode == 0 and p2.returncode == 0, p.stdout + p2.stdout)

        def bump(s):
            d = json.loads(s)
            d["plugin"]["version"] = "9.9.9"
            d["hooks"].append({"when": "before-shell", "script": "hooks/export_gate.py", "does": "twice"})
            return json.dumps(d, indent=2)
        edit(tmp, "pipeline.json", bump)
        p = run(tmp, "--check")
        check("a version bump and a new hook binding: --check fails on the manifest and the hook config",
              p.returncode == 1 and "plugin.json" in p.stdout and "hooks.json" in p.stdout, p.stdout)
        run(tmp)
        manifests = [os.path.join(tmp, a["manifest"]) for _n, _f, a in ba.adapters(tmp) if a.get("manifest")]
        check("the build writes the new version into the manifest",
              manifests and all(json.load(open(m))["version"] == "9.9.9" for m in manifests), manifests)

        edit(tmp, "roles/blind-crit.md", lambda s: s + "\n<!-- adapter-note: no-such-note -->\n")
        p = run(tmp, "--check")
        check("a marker no adapter has a note for fails, naming the key",
              p.returncode == 1 and "no-such-note" in p.stdout, p.stdout)
        edit(tmp, "roles/blind-crit.md", lambda s: s.replace("\n<!-- adapter-note: no-such-note -->\n", ""))
        os.remove(os.path.join(tmp, "roles", "motion-crit.md"))
        p = run(tmp, "--check")
        check("a missing brief fails, naming it", p.returncode == 1 and "roles/motion-crit.md is missing" in p.stdout, p.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
