#!/usr/bin/env python3
"""
The engine, the roles and the skills name no agent, no model and no agent's tool vocabulary.

    python3 scripts/check_agent_neutral.py [--root PLUGIN]      exit 1 on a finding

imprimatur runs in more than one agent. What every agent reads — pipeline.json, the role briefs
(roles/), the skills (skills/), the engine (scripts/, bin/), the conformance kit — says what to do in plain terms
("start the role as a fresh agent", "open the file", "run the check"); how a given agent does it
lives in its adapter (adapters/<agent>/) and in the files generated from it (agents/, hooks/ and
the agent's manifest folder), which this check does not read.

It fails on:
  - an agent or vendor by name, or a model family;
  - an agent's tool names and switches: tool names in backticks (`Read`, `Edit`, …), spawn and
    message parameters, hook event names, the agent's environment variables and install folders.

Files that exist only to serve one agent are listed in ALLOW with the reason; the eval records
under skills/*/evals/ are measurements of runs in a named agent and stay as recorded.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402

ROOT = _paths.plugin_root(__file__)
SCAN = ["pipeline.json", "bin", "roles", "scripts", "skills", "conformance"]
SKIP_DIRS = {"__pycache__", "node_modules", ".pytest_cache", "evals", "telemetry"}
EXTS = (".py", ".md", ".json", ".sh", ".js", ".txt", "")
ALLOW = {
    "scripts/check_agent_neutral.py": "this check: it spells the words it looks for",
    "scripts/test_check_agent_neutral.py": "this check's test: planted findings",
    "scripts/release.sh": "the release script reinstalls the plugin into the one agent the owner develops in",
    "scripts/validate_all.sh": "looks for the skill validator in that agent's install folders",
    "scripts/check_skill_docs.py": "reads the generated hook config and accepts its root variable in docs",
    "scripts/test_check_skill_docs.py": "a fixture shaped like the generated hook config",
    "scripts/test_portable_root.py": "clears the adapter's root variable to prove the engine needs none",
    "conformance/README.md": "the support table names the agents that were run",
    "conformance/model-comparison.json": "the model comparison's settings: its mixes by model name, one agent's flags and log names",
    "conformance/MODEL-COMPARISON.md": "the model comparison's method and results, by model name",
    "conformance/test_compare.py": "fixtures: session logs and settings shaped like the agent in model-comparison.json",
}
# telemetry/ (excluded by SKIP_DIRS) reads one agent's session transcripts: adapter tooling.

PATTERNS = [
    (r"\b(?:Claude|Anthropic|Codex|OpenAI|ChatGPT|Gemini|Copilot|Hermes|oh-my-pi)\b", "an agent or vendor by name"),
    (r"\bGPT-?\d", "a model by name"),
    (r"\b(?:Opus|Sonnet|Haiku|Fable)\b|\bclaude-(?:opus|sonnet|haiku|fable)", "a model family by name"),
    (r"`(?:Read|Write|Edit|MultiEdit|Bash|Grep|Glob|NotebookEdit|TodoWrite|WebFetch|WebSearch|Task|Agent)`",
     "an agent's tool name"),
    (r"\b(?:subagent_type|SendMessage|run_in_background|TaskCreate|AskUserQuestion)\b", "an agent's tool parameter"),
    (r"\b(?:PreToolUse|PostToolUse|SubagentStart|SubagentStop|UserPromptSubmit|SessionStart)\b", "a hook event name"),
    (r"\bCLAUDE\w*|\bCODEX_\w+|\bHERMES_\w+", "an agent's environment variable"),
    (r"\.claude-plugin\b|\.codex-plugin\b|\.omp-plugin\b|~/\.claude\b|\$HOME/\.claude\b|~/\.codex\b",
     "an agent's install or manifest folder"),
    (r"\bgeneral-purpose (?:sub)?agent|`general-purpose`|`Explore`|\bExplore (?:sub)?agent", "an agent's built-in agent type"),
    (r"(?<![\w/])/compact\b", "an agent's slash command"),
]
COMPILED = [(re.compile(p), why) for p, why in PATTERNS]


def files(root):
    for top in SCAN:
        p = os.path.join(root, top)
        if os.path.isfile(p):
            yield top
            continue
        for d, subs, names in os.walk(p):
            subs[:] = sorted(s for s in subs if s not in SKIP_DIRS)
            for n in sorted(names):
                if os.path.splitext(n)[1] in EXTS:
                    yield os.path.relpath(os.path.join(d, n), root)


def findings(root):
    out = []
    for rel in files(root):
        if rel.replace(os.sep, "/") in ALLOW:
            continue
        try:
            text = open(os.path.join(root, rel), encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for rx, why in COMPILED:
                m = rx.search(line)
                if m:
                    out.append((rel, i, m.group(0), why))
                    break
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--root", default=ROOT)
    a = ap.parse_args(argv)
    found = findings(os.path.abspath(a.root))
    for rel, line, word, why in found:
        print(f"FAIL  {rel}:{line}  {word!r} — {why}")
    if found:
        print(f"\n{len(found)} finding(s). Say it in plain terms (start a fresh agent, continue the "
              "agent, open the file, run the check); put the agent's own words in its adapter "
              "(adapters/<agent>/).")
        return 1
    print("agent-neutral: the engine, the roles and the skills name no agent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
