#!/usr/bin/env python3
"""check_skill_docs.py must fail on every kind of drift it claims to catch, and pass on the shipped docs.

A scratch plugin tree (3 agents, 2 hook scripts, 4 recipes, 2 export skills, a few real files)
holds one SKILL.md per case: each seeded snippet must FAIL on the named rule, each clean
look-alike must produce no finding at all. No browser. Usage: python3 scripts/test_check_skill_docs.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_skill_docs as cs  # noqa: E402

DOC = "skills/demo/SKILL.md"


def scaffold(root):
    files = {
        "agents/alpha.md": "", "agents/beta.md": "", "agents/gamma.md": "",
        "hooks/hooks.json": json.dumps({"hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate.py"'}]}],
            "PostToolUse": [{"matcher": "Write", "hooks": [
                {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate.py"'},
                {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/check.py"'}]}]}}),
        "hooks/gate.py": "", "hooks/check.py": "",
        "skills/svg-reconstruct/recipes/registry.py":
            '_REGISTRY = {\n    "donut": "a",\n    "pie": "b",\n    "gauge": "c",\n    "cycle": "d",\n}\n',
        "skills/svg-reconstruct/SKILL.md": "---\nname: svg-reconstruct\n---\n",
        "skills/pdf-export/SKILL.md": "---\nname: pdf-export\n---\n",
        "skills/pptx-export/SKILL.md": "---\nname: pptx-export\n---\n",
        "scripts/real.py": "", "skills/demo/scripts/tool.py": "",
        "skills/demo/references/ref.md": "# ref\n",
    }
    for rel, text in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w", encoding="utf-8").write(text)


def run(root, text):
    open(os.path.join(root, DOC), "w", encoding="utf-8").write("---\nname: demo\n---\n\n" + text + "\n")
    findings, waived, _, _ = cs.lint(root)
    return [f for f in findings if f["file"] == DOC], waived


def main():
    root = tempfile.mkdtemp(prefix="skilldocs-")
    results = []

    def check(name, got, rule=None, needle=""):
        findings = got[0]
        if rule is None:
            ok = not findings
        else:
            ok = any(f["rule"] == rule and needle in f["message"] for f in findings)
        results.append(ok)
        shown = [f"{f['rule']}: {f['message']}" for f in findings[:3]]
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — got {shown}"))

    try:
        scaffold(root)
        fx = cs.facts(root)
        ok = fx == {"agents": 3, "hooks": 2, "recipes": 4, "formats": 2}
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  facts from the scratch tree" + ("" if ok else f"  — got {fx}"))

        # ── shipped docs ──
        findings, _, _, n = cs.lint(cs.PLUGIN)
        ok = not findings and n > 0
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  shipped skills, agents and references are clean ({n} docs)"
              + ("" if ok else f"  — got {findings[:3]}"))

        # ── 1. dangling plugin paths ──
        check("plugin-rooted path that does not exist", run(root, "Run `{PLUGIN}/scripts/missing.py` first."),
              "dangling-path", "missing.py")
        check("plugin-rooted path in fenced code", run(root, '```bash\npython3 "{PLUGIN}/scripts/gone.py"\n```'),
              "dangling-path", "gone.py")
        check("$PLUGIN-rooted path that does not exist", run(root, 'Run `python3 "$PLUGIN/skills/demo/scripts/nope.py"`.'),
              "dangling-path", "nope.py")
        check("an agent addressed as a skill", run(root, "per `alpha/SKILL.md`'s pattern"),
              "dangling-path", "alpha/SKILL.md")
        check("a document-relative path that does not exist", run(root, "see `../nope.md`"),
              "dangling-path", "../nope.md")
        check("a bare script name nobody ships", run(root, "then `ghost_check.py --json`"),
              "dangling-path", "ghost_check.py")

        # ── 2. malformed roots ──
        check("stray dot before {PLUGIN}", run(root, "(see `.{PLUGIN}/agents/alpha.md`)"),
              "malformed-root", ".{PLUGIN}")
        check("../{PLUGIN}", run(root, "read through `../{PLUGIN}/scripts/real.py`"),
              "malformed-root", "../{PLUGIN}")
        check("{PLUGIN}/imprimatur/ doubles the root", run(root, "`{PLUGIN}/imprimatur/scripts/real.py`"),
              "malformed-root", "imprimatur/")
        check("old layout: design-system references/", run(root, "see design-system references/known-issues.md §5"),
              "malformed-root", "design-system")
        check("old layout: design-system SKILL.md", run(root, "(design-system SKILL.md § Layout rules)"),
              "malformed-root", "design-system")
        check("old layout: design-system/charts/", run(root, "prefer `design-system/charts/` (ECharts)"),
              "malformed-root", "design-system")
        got = run(root, "(see `.{PLUGIN}/agents/alpha.md`)")
        ok = not any(f["rule"] == "dangling-path" for f in got[0])
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  a malformed root is reported once, not also as dangling")

        # ── 3. stale counts ──
        check("'The four agents' with three on disk", run(root, "The four agents are registered by the plugin."),
              "stale-count", "3 agents")
        check("'Nine hooks ship' with two hook scripts", run(root, "Nine hooks ship in `{PLUGIN}/hooks/`."),
              "stale-count", "2 hooks")
        check("'(20 recipes:' with four registered", run(root, "Builds diagrams (20 recipes: donut, pie, …)."),
              "stale-count", "4 recipes")
        check("'the three §10 formats' with two export skills", run(root, "pdf-export (one of the three §10 formats)."),
              "stale-count", "2 export formats")
        check("'all 7 agents' in digits", run(root, "All 7 agents ship with the plugin."), "stale-count", "3 agents")

        # ── 4. literal brand values ──
        check("weight triple", run(root, "tokens only, weights 300/400/700, etc."), "literal-value", "300/400/700")
        check("≥Npx body floor", run(root, "body ≥20px, always"), "literal-value", "≥20px")
        check(">= N px", run(root, "labels >= 16 px"), "literal-value", ">= 16 px")
        check("'14px floor'", run(root, '"declined: 12px below the 14px floor"'), "literal-value", "14px floor")
        check("'minimum of N px'", run(root, "captions at a minimum of 14 px"), "literal-value", "minimum of 14 px")
        check("'at least N px'", run(root, "body at least 20px"), "literal-value", "at least 20px")
        check("literal in fenced code", run(root, '```bash\necho "12px is below the 14px floor"\n```'),
              "literal-value", "14px floor")
        check("waiver without a reason", run(root, "300/400/700 <!-- skill-docs: literal-ok -->"),
              "literal-value", "without a reason")
        check("waiver on a line with nothing to waive",
              run(root, "plain prose <!-- skill-docs: literal-ok — an old example -->"), "literal-value", "stale")

        # ── 5. fixed /tmp/ paths ──
        check("/tmp/ path in prose", run(root, "Render a PNG (`qa.py --files <slide> --render /tmp/NN.png`)"),
              "tmp-path", "/tmp/NN.png")
        check("/tmp/ path in fenced code", run(root, '```bash\nmotion_harness.py "$DECK" --out /tmp/harness\n```'),
              "tmp-path", "/tmp/harness")
        check("/private/tmp/ path", run(root, "written to /private/tmp/deck-ir"), "tmp-path", "/private/tmp/deck-ir")

        # ── clean look-alikes: zero findings each ──
        check("real plugin paths, rooted, relative and bare", run(root,
              "`{PLUGIN}/scripts/real.py`, `$PLUGIN/skills/demo/scripts/tool.py`, `real.py`, "
              "`scripts/real.py`, `references/ref.md`, `./references/ref.md`, `${CLAUDE_PLUGIN_ROOT}/hooks/gate.py`"))
        check("deck, pack, placeholder and outside paths", run(root,
              "`{DECK}/deck-state.json`, `$DECK/narrative-outline.md`, `D/blind/r1/report.md`, `NN-*.html`, "
              "`recipes/<type>.md`, `03-problem-statement.html`, `annotations.json`, `/var/data/x.json`, "
              "`https://x.test/y.html`, `{PACK}/references/known-issues.md`, `.qa-cache.json`, `.html`, "
              "`{PLUGIN}/../imprimatur-design-system`, `evidence.json`, `MOC.md`"))
        check("fenced code: only plugin-rooted paths are checked", run(root,
              '```bash\npython3 scripts/local_only.py --out report.json\n```'))
        check("design-system words that are not the old root", run(root,
              "the imprimatur-design-system/ folder, its `design-system.json`, the `design-system-forge` skill, "
              "a design-system pack"))
        check("correct totals", run(root,
              "The three agents are registered. Two hooks ship in `{PLUGIN}/hooks/`. (4 recipes: donut, …) "
              "pdf-export (one of the two §10 formats)."))
        check("counts that are not totals", run(root,
              "Spawn two read-only agents in parallel; the two agents that read renders; one of the agents; "
              "spawn five agents per wave; three formats of evidence (.pptx, .pdf, DESIGN.md); "
              "the 20 recipe types; ten hooks for later"))
        check("scratch paths and words that only contain tmp", run(root,
              '`real.py --render "$DECK/scratch/brand-audit/NN.png"`, `{DECK}/scratch/review/s.png`, '
              '`EVAL="$(mktemp -d)/eval-1"`, `$TMPDIR`, `deck/tmp/x.png`, `~/tmp/a`, the tmp folder'))
        check("numbers that are not brand floors", run(root,
              "nothing below the pack's `typography.minFontSizePx`; ≥ 3:1 contrast; ≤ 3 KB; 1920×1080; "
              "font-size: 37px → 46px; 1/2 px left/top; 12px is below the pack's type floor; within 8 stage px"))
        got = run(root, "≥ 48 px on a 1920 canvas <!-- skill-docs: literal-ok — the checker's own constant -->")
        ok = not got[0] and any(w["file"] == DOC and "≥ 48 px" in w["values"] for w in got[1])
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  a waived literal passes and is listed as waived")

        # ── direct-call: the orchestrator's documents name `imprimatur …` commands only ──
        orch = os.path.join(root, "skills", "imprimatur", "references", "phase-7-demo.md")
        os.makedirs(os.path.dirname(orch), exist_ok=True)

        def orch_run(text):
            open(orch, "w", encoding="utf-8").write(text + "\n")
            findings, waived, _, _ = cs.lint(root)
            open(orch, "w", encoding="utf-8").write("# clean\n")
            return [f for f in findings if f["file"].endswith("phase-7-demo.md")], waived

        check("orchestrator doc: a plugin-rooted script path",
              orch_run('```bash\npython3 "{PLUGIN}/scripts/real.py" --deck-dir D\n```'), "direct-call", "real.py")
        check("orchestrator doc: a skill's script with its flags in prose",
              orch_run("then tool.py --check must exit 0"), "direct-call", "tool.py")
        check("orchestrator doc: a script with an argument in a code span",
              orch_run("run `real.py render` first"), "direct-call", "real.py")
        check("orchestrator doc: a script named as a noun passes", orch_run("the whole-deck `real.py` pass"))
        check("orchestrator doc: an imprimatur command passes", orch_run("`imprimatur qa --files 03-x.html --json`"))
        check("a role brief may call its scripts (the rule is the orchestrator's)",
              run(root, 'python3 "{PLUGIN}/scripts/real.py" --deck-dir D'))
        cs.CALL_WAIVERS[("skills/imprimatur/references/phase-7-demo.md", "real.py")] = "a test waiver"
        got = orch_run("then `real.py --json`")
        cs.CALL_WAIVERS.clear()
        ok = not got[0] and any(w["reason"] == "a test waiver" for w in got[1])
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  a waived direct call passes and is listed as waived")
        os.remove(orch)

        # ── the CLI: --json and exit status ──
        run(root, "The four agents are registered by the plugin.")
        cp = subprocess.run([sys.executable, os.path.join(HERE, "check_skill_docs.py"), "--root", root, "--json"],
                            capture_output=True, text=True)
        try:
            out = json.loads(cp.stdout)
            ok = cp.returncode == 1 and out["ok"] is False and out["findings"][0]["rule"] == "stale-count"
        except (ValueError, KeyError, IndexError):
            ok = False
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  --json on a seeded tree: exit 1, the finding in the JSON")
        run(root, "Nothing to see.")
        cp = subprocess.run([sys.executable, os.path.join(HERE, "check_skill_docs.py"), "--root", root],
                            capture_output=True, text=True)
        ok = cp.returncode == 0 and "0 finding(s)" in cp.stdout
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  a clean tree exits 0")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print(f"{sum(results)}/{len(results)} checks pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
