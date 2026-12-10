#!/usr/bin/env python3
"""check_agent_neutral.py: the real tree is clean; each kind of agent-specific word is caught
where every agent reads; the adapter folders, the generated files and the eval records are not
read; an allowlisted file is skipped. Usage: python3 scripts/test_check_agent_neutral.py"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import check_agent_neutral as can  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {detail}"))


def plant(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    p = subprocess.run([sys.executable, os.path.join(HERE, "check_agent_neutral.py")],
                       capture_output=True, text=True)
    check("the real tree is clean", p.returncode == 0, p.stdout[-400:])

    tmp = tempfile.mkdtemp(prefix="imprimatur-neutral-")
    try:
        plant(tmp, "pipeline.json", "{}")
        cases = {
            "roles/a.md": ("Spawn it with the Agent tool and subagent_type.", "subagent_type"),
            "roles/b.md": ("Open the slide with `Read` first.", "`Read`"),
            "skills/x/SKILL.md": ("Works best in Claude Code.", "Claude"),
            "skills/x/references/r.md": ("Tested on Sonnet only.", "Sonnet"),
            "scripts/s.py": ("root = os.environ['CLAUDE_PLUGIN_ROOT']\n", "CLAUDE_PLUGIN_ROOT"),
            "scripts/t.sh": ("ls ~/.claude/plugins\n", "~/.claude"),
            "bin/tool": ("# a PostToolUse hook calls this\n", "PostToolUse"),
            "skills/x/references/q.md": ("Then suggest /compact to the user.", "/compact"),
            "skills/x/references/e.md": ("An Explore subagent reads the PDF.", "Explore subagent"),
            "scripts/u.py": ("# ask GPT-5 for a second opinion\n", "GPT-5"),
            "scripts/v.py": ("home = os.environ['HERMES_HOME']\n", "HERMES_HOME"),
        }
        for rel, (text, _) in cases.items():
            plant(tmp, rel, text)
        # places the check must not read
        plant(tmp, "adapters/some-agent/adapter.json", '{"agent": "Claude Code", "tools": {"read": ["Read"]}}')
        plant(tmp, "agents/r.md", "tools: Read, Bash\nSendMessage me")
        plant(tmp, "hooks/hooks.json", '{"PreToolUse": "${CLAUDE_PLUGIN_ROOT}"}')
        plant(tmp, "skills/x/evals/run.md", "ran on Opus 5.5 in Claude Code")
        plant(tmp, "scripts/telemetry/probe.py", "# reads Claude transcripts")
        plant(tmp, "scripts/release.sh", "claude plugin update  # ~/.claude/plugins/cache")
        # plain words that look close but are not agent vocabulary
        plant(tmp, "roles/ok.md", "Read the slide, edit the region, write the report. Explore the options. "
                                  "The hook of the slide lands by 0.5 s. `read`, `write` and `edit` are verbs.\n")

        found = can.findings(tmp)
        by_file = {}
        for rel, _line, word, _why in found:
            by_file.setdefault(rel.replace(os.sep, "/"), []).append(word)
        for rel, (_, want) in cases.items():
            check(f"caught in {rel}: {want}", any(want in w or w in want for w in by_file.get(rel, [])), by_file.get(rel))
        for rel in ("adapters/some-agent/adapter.json", "agents/r.md", "hooks/hooks.json",
                    "skills/x/evals/run.md", "scripts/telemetry/probe.py", "scripts/release.sh", "roles/ok.md"):
            check(f"not read or not flagged: {rel}", rel not in by_file, by_file.get(rel))
        p = subprocess.run([sys.executable, os.path.join(HERE, "check_agent_neutral.py"), "--root", tmp],
                           capture_output=True, text=True)
        check("exit 1 on findings, with the fix named", p.returncode == 1 and "adapters/<agent>/" in p.stdout,
              p.stdout[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
