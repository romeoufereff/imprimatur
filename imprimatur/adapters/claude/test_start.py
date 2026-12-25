#!/usr/bin/env python3
"""`imprimatur start`: a deck session that carries only what a deck uses (scripts/start.py, and the
start.py beside this file that says how). A stand-in for the agent records how it was started; no agent, no browser.
Usage:  python3 adapters/claude/test_start.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(HERE))
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
SECRET = "sk-stand-in-value"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-500:]}"))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        bin_, home, deck = (os.path.join(tmp, d) for d in ("bin", "config", os.path.join("decks", "my deck")))
        os.makedirs(bin_), os.makedirs(home)
        stand_in = os.path.join(bin_, "claude")
        with open(stand_in, "w", encoding="utf-8") as f:
            f.write(f"#!{sys.executable}\nimport json, os, sys\njson.dump({{'argv': sys.argv[1:], 'cwd': os.getcwd(), 'env': dict(os.environ)}}, "
                    f"open({os.path.join(tmp, 'seen.json')!r}, 'w'))\nsys.exit(7)\n")
        os.chmod(stand_in, 0o755)
        packs = {}
        for n in ("one", "two"):
            packs[n] = os.path.join(tmp, "pack " + n)
            os.makedirs(packs[n])
            open(os.path.join(packs[n], "design-system.json"), "w").write("{}")

        def settings(value):
            with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
                f.write(value if isinstance(value, str) else json.dumps(value))

        def start(*args, **env):
            seen = os.path.join(tmp, "seen.json")
            if os.path.exists(seen):
                os.remove(seen)
            e = {k: v for k, v in os.environ.items() if k != "DECK_DESIGN_SYSTEM"}
            e.update({"PATH": bin_ + os.pathsep + "/usr/bin:/bin", "CLAUDE_CONFIG_DIR": home, "CLAUDECODE": "1"}, **env)
            p = subprocess.run([sys.executable, CLI, "start", *args], capture_output=True, text=True, env=e, cwd=tmp)
            return p, (json.load(open(seen, encoding="utf-8")) if os.path.exists(seen) else None)

        def value(argv, flag):
            return argv[argv.index(flag) + 1] if flag in argv else None

        settings({"env": {"DECK_DESIGN_SYSTEM": packs["one"], "SOME_TOKEN": SECRET}, "permissions": {"deny": ["Bash(rm *)"]}, "model": "their-model",
                  "hooks": {"Stop": []}, "enabledPlugins": {"other@x": True}, "mcpServers": {"notes": {}}, "statusLine": {"type": "command"}, "claudeMdExcludes": ["/x/CLAUDE.md"]})

        p, _ = start(deck, "--print")
        check("--print shows the command and starts nothing: no agent, no folder", p.returncode == 0 and "command" in p.stdout and _ is None and not os.path.exists(deck), p.stdout + p.stderr)
        check("--print does not show a value of the settings' env", SECRET not in p.stdout + p.stderr)

        p, s = start(deck, "--", "Build me a deck", "--continue")
        check("the agent runs in the deck's folder, made for it, and its exit code comes back", s and s["cwd"] == deck and p.returncode == 7, (p.returncode, p.stdout + p.stderr))
        argv = (s or {}).get("argv") or []
        check("only this plugin, from the engine that was asked, and no server", value(argv, "--plugin-dir") == PLUGIN and "--strict-mcp-config" in argv
              and json.loads(value(argv, "--mcp-config") or "0") == {"mcpServers": {}}, argv)
        check("the user's own settings, skills and plugins are not a source", value(argv, "--setting-sources") == "project,local", argv)
        kept = json.loads(value(argv, "--settings") or "{}")
        check("… but their permissions and model are kept, and nothing heavy", {k: kept.get(k) for k in ("permissions", "model")} == {"permissions": {"deny": ["Bash(rm *)"]}, "model": "their-model"}
              and not set(kept) & {"env", "hooks", "enabledPlugins", "mcpServers", "statusLine"}, kept)
        check("their own CLAUDE.md and the notes of earlier sessions stay out in a folder under home too, and their own exclusions stay",
              kept.get("autoMemoryEnabled") is False and set(kept.get("claudeMdExcludes") or []) == {"/x/CLAUDE.md", os.path.join(home, "CLAUDE.md")}, kept)
        check("the plugin's path is the last thing on the line (Claude Code refuses a switch behind an existing path, in a folder not trusted yet)",
              argv[-2:] == ["--plugin-dir", PLUGIN] and not any(os.path.exists(a) for a in argv[:-1]), argv)
        check("the settings' env reaches the session, and never the command line", s and s["env"].get("SOME_TOKEN") == SECRET and not any(SECRET in a for a in argv), argv)
        check("the pack in the settings is the session's pack", s and s["env"].get("DECK_DESIGN_SYSTEM") == packs["one"] and packs["one"] in p.stdout, p.stdout)
        check("what follows -- is handed on as it was given, behind a switch that takes no list", argv[-5:-2] == ["--no-chrome", "Build me a deck", "--continue"], argv)
        check("a session started from a session is not its child", s and "CLAUDECODE" not in s["env"])
        tools = (value(argv, "--tools") or "").split(",")
        spec = json.load(open(os.path.join(PLUGIN, "adapters", "claude", "adapter.json"), encoding="utf-8"))
        need = {t for ts in spec["tools"].values() for t in ts} | {"Agent", "SendMessage", "Skill"}
        check("every tool a role or the adapter's own instructions use is there", need <= set(tools), sorted(need - set(tools)))

        p, s = start(deck, "--pack", packs["two"])
        check("--pack wins over the settings", s and s["env"].get("DECK_DESIGN_SYSTEM") == packs["two"], p.stdout + p.stderr)
        p, s = start(deck, "--pack", os.path.join(tmp, "no such pack"))
        check("a pack that is not there is refused, nothing starts", p.returncode == 2 and s is None and "no design-system pack" in p.stderr, p.stderr)
        p, s = start(stand_in)
        check("a file in place of a folder is refused", p.returncode == 2 and s is None and "is a file" in p.stderr, p.stderr)
        p, s = start(deck, "--agent", "nobody")
        check("an agent without a lean start is refused, with where to read on", p.returncode == 2 and s is None and "Run lean" in p.stderr, p.stderr)
        settings("{ not json")
        p, s = start(deck)
        check("settings that cannot be read stop the start: their permissions would be lost in silence", p.returncode == 2 and s is None and "permissions" in p.stderr, p.stderr)
        os.remove(os.path.join(home, "settings.json"))
        p, s = start(deck)
        check("no settings at all: it starts, with the default pack", s and "their-model" not in str(s["argv"]) and "the default pack" in p.stdout, p.stdout + p.stderr)
        p, s = start(deck, PATH="/usr/bin:/bin")
        check("the agent's command is missing: it says so", p.returncode == 2 and "not on the PATH" in p.stderr, p.stderr)
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
