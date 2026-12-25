#!/usr/bin/env python3
"""How a Claude Code session for a deck starts with only what a deck uses (`imprimatur start`).

A session keeps what it loaded at its start on every later turn, and a plugin cannot take any of it
back. Measured on one machine (2026-12-25, Opus 5.6, one word asked): the desktop app 90 K tokens before the first
word, `claude` in a terminal 49 K, without MCP servers 47 K, with the pipeline's tools only 34 K,
as below 24 K.

Left out: every MCP server, the user's plugins, hooks, skills, agents, CLAUDE.md and memory notes, and
the built-in tools no step uses. A CLAUDE.md in the deck's folder or above it is the project's and stays. Kept: the login, and every other user setting (permissions, model, how the model
is reached), because a deck session must not ask for, allow or send to something else than the user set
up. The settings' `env` goes into the environment and never onto the command line.
"""
import json
import os

TOOLS = ("Bash", "Read", "Write", "Edit", "Grep", "Glob", "Agent", "SendMessage", "Skill", "AskUserQuestion",
         "TaskCreate", "TaskUpdate", "TaskList", "TaskStop")
HEAVY = ("hooks", "enabledPlugins", "extraKnownMarketplaces", "mcpServers", "statusLine", "env")
# what a session leaves in the environment of the shell it opened; a new session is not its child
DROP = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_EFFORT", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SIMPLE")


def config_dir(environ):
    return os.path.abspath(environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))


def user_settings(environ):
    path = os.path.join(config_dir(environ), "settings.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        try:
            got = json.load(f)
        except ValueError as e:
            raise ValueError(f"{path} is not valid JSON ({e}): the permissions in it could not be kept") from None
    return got if isinstance(got, dict) else {}


def session(engine, extra, environ):
    """(command, environment, what is left out) of a lean session on the engine folder `engine`."""
    mine = user_settings(environ)
    env = {k: v for k, v in environ.items() if k not in DROP}
    env.update({k: str(v) for k, v in (mine.get("env") or {}).items()})
    kept = {k: v for k, v in mine.items() if k not in HEAVY}
    # In a folder under the home folder both come in all the same: ~/.claude/CLAUDE.md is found on the way up, as if
    # it were the project's, and the notes of earlier sessions are a source of their own (13 K tokens, 2026-12-25).
    kept["autoMemoryEnabled"] = False
    own = os.path.join(config_dir(environ), "CLAUDE.md")
    kept["claudeMdExcludes"] = list(mine.get("claudeMdExcludes") or []) + sorted({own, os.path.realpath(own)})
    cmd = ["claude", "--setting-sources", "project,local", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
    cmd += ["--settings", json.dumps(kept, ensure_ascii=False), "--tools", ",".join(TOOLS)]
    # takes no value: a request in `extra` behind it is not read as one more tool
    cmd += ["--no-chrome", *extra]
    # The one value that is a path stands last. In a folder that is not trusted yet Claude Code does not start
    # when a switch follows the name of something that exists ("a file name may have added …"): the shell could
    # have put both there. (Tried four orders, 2026-12-25; its question whether to trust the folder still comes.)
    cmd += ["--plugin-dir", engine]
    return cmd, env, "MCP servers, your other plugins, personal hooks, skills, agents, CLAUDE.md and memory notes"
