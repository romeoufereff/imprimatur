"""The Claude Code adapter, generated from pipeline.json and adapter.json.

build(root, pipeline, adapter) -> {relative path: file content}:

  agents/<role>.md           frontmatter (name, description, tools, model) + the role's brief, with
                             each `<!-- adapter-note: KEY -->` line replaced by this adapter's note
  hooks/hooks.json           the neutral hook bindings in Claude Code's events, matchers and `if`
  .claude-plugin/plugin.json the plugin's metadata

A role this adapter runs as a built-in agent type (builtin_roles) gets no agents/ file. Called by
scripts/build_adapters.py; never edit the generated files by hand.
"""
import json
import re

NOTE_RE = re.compile(r"^([ \t]*)<!--\s*adapter-note:\s*([\w-]+)\s*-->[ \t]*\n", re.M)


def _notes(body, notes, missing):
    """Each marker line becomes this adapter's note, indented like the marker; a marker with
    no note here is dropped with its line."""
    def sub(m):
        key = m.group(2)
        if key not in notes:
            missing.add(key)
            return ""
        return m.group(1) + notes[key] + "\n"
    return NOTE_RE.sub(sub, body)


def _tools(abilities, adapter):
    out = []
    for a in abilities:
        for t in adapter["tools"][a]:
            if t not in out:
                out.append(t)
    return ", ".join(out)


def agent_file(name, role, brief, adapter, missing):
    fm = ["---",
          f"name: {name}",
          f"description: {json.dumps(role['description'], ensure_ascii=False)}",
          f"tools: {_tools(role['abilities'], adapter)}",
          f"model: {adapter['model']}",
          "---",
          ""]
    return "\n".join(fm) + "\n" + _notes(brief, adapter.get("notes", {}), missing)


def hooks_json(pipeline, adapter):
    events = {}
    groups = {}
    for h in pipeline["hooks"]:
        ev = adapter["events"][h["when"]]
        name = ev["event"]
        if name in ("SubagentStart", "SubagentStop"):
            roles, prefix = h.get("roles", "*"), adapter["role_prefix"]
            matcher = ("^(" + "|".join([prefix] + [t + "$" for t in adapter["builtin_types"]]) + ")"
                       if roles == "*" and h.get("builtin_types") else "^" + prefix if roles == "*" else
                       "^" + prefix + roles[0] + "$" if len(roles) == 1 else
                       "^" + prefix + "(" + "|".join(roles) + ")$")
        else:
            matcher = ev["matcher"]
        key = (name, matcher)
        if key not in groups:
            groups[key] = {"matcher": matcher, "hooks": []}
            events.setdefault(name, []).append(groups[key])
        cmd = adapter["hook_command"].replace("<script>", h["script"])
        tools = ev.get("if_tools", [])
        conds = ([f"{t}({p})" for p in h["paths"] for t in tools] if "paths" in h else
                 [f"{t}(*{c}*)" for c in h["command_contains"] for t in tools] if "command_contains" in h else [])
        for c in conds:
            groups[key]["hooks"].append({"type": "command", "if": c, "command": cmd})
        if not conds:
            groups[key]["hooks"].append({"type": "command", "command": cmd})
    return json.dumps({"hooks": events}, indent=2, ensure_ascii=False) + "\n"


def build(root, pipeline, adapter, read):
    """`read(rel)` returns a file of the plugin as text."""
    files, missing = {}, set()
    for name, role in pipeline["roles"].items():
        if name in adapter.get("builtin_roles", {}):
            continue
        files[f"agents/{name}.md"] = agent_file(name, role, read(role["brief"]), adapter, missing)
    files["hooks/hooks.json"] = hooks_json(pipeline, adapter)
    meta = {k: pipeline["plugin"][k] for k in adapter["manifest_fields"] if k in pipeline["plugin"]}
    files[adapter["manifest"]] = json.dumps(meta, indent=2, ensure_ascii=False) + "\n"
    return files, sorted(missing)
