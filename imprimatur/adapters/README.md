# Agent adapters

Everything an agent needs to run the pipeline is agent-neutral: the skills, the role briefs
(`roles/`), `pipeline.json`, and the engine's gates (`bin/imprimatur check`, and the exporters
that run the export door themselves). An adapter adds what one agent can do better than that:
its own role definitions, early checks wired to its own events, and the words
`imprimatur next` prints for it. The gates hold with or without one.

**The model mix and the user's own pick** (`skills/imprimatur/references/model-mix.md`) need an agent that can choose a model
for each role it starts. Its adapter then has `tiers` (`top`, `middle`, `light` → the agent's model
names), `how.model` (how to pass one, `{model}` filled in) and `mix_measured` (what a whole run
showed; without it the user reads "not measured"). Today only Claude Code's has them,
proven with one live start per tier and one whole run of the mix. Without `tiers` both are refused and
every role runs as before.
Add them only after a live run shows the chosen model really answered.

**The flows.** The standard flow runs with every adapter and with none. The fast flow
(`skills/imprimatur/references/fast-flow.md`) needs the `subagents` runner. The daily flow
(`references/daily-flow.md` there) starts no agents and needs one file from the adapter, `one_call.py`:
it asks the agent's model one question and returns the answer with the tokens it used. Today only
Claude Code's has it; `imprimatur next --set-flow daily` is refused elsewhere, unless
`IMPRIMATUR_ONE_CALL` names a command that does the same. Both flows have been run live in Claude Code only.

**The lean start.** `imprimatur start` opens a session with only what a deck uses, through the
adapter's `start.py`: `session(engine, extra, environ)` returns the command, its environment and a line on what is
left out. Today only Claude Code's has one; for the others `INSTALL.md` § 6 says how to do it by hand.
Keep what decides how the agent may act and how it reaches its model, and put no value of the user's
environment on the command line.

`scripts/build_adapters.py` writes every generated file from `pipeline.json`, the briefs and
these folders; `--check` (in validate_all) fails when a generated file is stale. Never edit a
generated file by hand.

| Agent | Folder | Generated / used | Roles | Early checks |
|---|---|---|---|---|
| Claude Code | `claude/` | `.claude-plugin/plugin.json`, `agents/*.md`, `hooks/hooks.json` | plugin agents `imprimatur:<role>` | every binding, in Claude Code's own hooks ([HOOKS.md](claude/HOOKS.md)) |
| Codex | `codex/` | `.codex-plugin/plugin.json` (names the hook file and `.codex-plugin/mcp.json`), `hooks/codex-hooks.json`, `codex/agents/imprimatur-<role>.toml` | custom agents `imprimatur-<role>`, once copied into `.codex/agents/` or `~/.codex/agents/`; else a default agent told to follow `roles/<role>.md` | shell (batch-write guard, export door, export summary) and patches (static verdict, metadata consistency), through `hooks/codex_hook.py` |
| oh-my-pi | `omp/` | `.omp-plugin/plugin.json` (the MCP server); uses `package.json` (the Pi extension), the skills, and Claude Code's `agents/*.md`, which it reads as they are | task agents by name (`deck-designer`, …) | shell, read and write: every binding but the role start/stop ones, through `pi/extension.ts` |
| Pi | `pi/` | `package.json` (a Pi package: the skills and `pi/extension.ts`) | none: the sequential runner, one session plays each role in turn | shell, read and write, through `pi/extension.ts`; the lane checks stand down on a sequential deck |
| Hermes Agent | `hermes/` | `hermes/plugin/plugin.yaml` and `hermes/config-fragment.yaml`; `hermes/plugin/__init__.py` is the plugin, written by hand | no role files: one `delegate_task` per role, told to read `roles/<role>.md` | shell, file and picture reads, writes, through the plugin, in the main session and in subagents, the lane checks included |

## Install

- **Claude Code:** the marketplace at the repository root (`/plugin marketplace add`, then
  install `imprimatur`).
- **Codex:** add the repository as a plugin marketplace (`codex plugin marketplace add <repo>`;
  Codex reads the root `.claude-plugin/marketplace.json`) and install `imprimatur`. Codex reads
  `.codex-plugin/plugin.json`: skills from `skills/`, the MCP server (`doctor`, `next`, `check`, `run`),
  hooks from `hooks/codex-hooks.json`. Start a new session, open `/hooks` and trust the three
  imprimatur hooks: until then Codex lists them as untrusted and skips them without a word. For the role agents, copy `adapters/codex/agents/*.toml`
  into `.codex/agents/` (one project) or `~/.codex/agents/` (every project).
- **oh-my-pi:** `omp plugin install <path to imprimatur/>` (or link it while developing:
  `omp plugin link`). It loads the extension from `package.json`, the skills, the MCP server from
  `.omp-plugin/plugin.json`, and the role agents from `agents/`. Restart omp after an
  update: extensions do not reload.
- **Pi:** `pi install <path to imprimatur/>` (a local path is loaded in place). Start each deck
  with `imprimatur next --deck-dir D --set-runner sequential`.
- **Hermes Agent** (v1.0.0): link the plugin folder,
  `ln -s <path to imprimatur>/adapters/hermes/plugin ~/.hermes/plugins/imprimatur`; merge
  `adapters/hermes/config-fragment.yaml` into `~/.hermes/config.yaml`, replacing
  `${IMPRIMATUR_ROOT}` with the path of `imprimatur/` (it adds the skills folder, enables the
  plugin, makes pictures reach the model as pictures, and lets a one-shot `hermes -z` run start up
  to 40 subagents instead of 2); then `hermes gateway restart`, since a running gateway keeps the
  old settings. `hermes plugins list` shows `imprimatur` enabled. If your model endpoint is a
  proxy on this machine, Hermes takes it for a local model and waits 900 s on a silent request
  before retrying; `agent.local_stream_stale_timeout: 300` in `config.yaml` shortens that.

Every agent needs Python 3 on its PATH (the engine and the hook runner) and the engine's
packages (`imprimatur doctor` names what is missing).

## How the non-Claude adapters run the early checks

The hook scripts in `hooks/` read Claude Code's payload (Codex's hooks use the same shape). An
agent that describes a tool call in its own shape hands it to `hooks/dispatch.py` as a neutral
event (`before-shell`, `before-read`, `before-write`, `after-file-change`, `after-shell`, with
the command or path, and who is calling when the agent can tell). The runner picks the
`pipeline.json → hooks` bindings that apply, feeds each script the payload it already reads,
and answers `{block, reason, context}`. One place decides which check runs when, for every
agent. Each adapter's `dispatch` block lists the events its agent can report and why the
others cannot run there.

A check marked `needs_caller` (the lane guard) runs only where the agent says whether the main
session or a role is calling: in oh-my-pi (`ctx.agent`) and in Hermes (`subagent_start` names each
subagent's session), not in Codex (its tool events carry no agent identity). On a deck with the sequential runner the lane guard stands down everywhere:
the one session is every role.

## Why Hermes gets a plugin and not shell hooks

Hermes has both. Measured with v1.0.0 on 2026-12-10, with a scripted model standing in for a real
one (so every request Hermes sent could be read):

- Text added after a tool reaches the model only through a plugin's `transform_tool_result`. A
  `post_tool_call` return value reached no request, and a shell hook cannot answer
  `transform_tool_result` (it can only return JSON objects; the hook takes a string). The static
  verdict on a slide has to reach its writer.
- A plugin hears `subagent_start` with the subagent's session id and goal, so it knows a role from
  the main session and the lane checks run.
- The tool hooks fire inside subagents, and a block there stops the call.

Two limits of the plugin: Hermes blocks a tool whose `pre_tool_call` callback runs longer than
30 s, so the plugin gives its checks 25 s and then lets the call through; and a subagent cannot be
given fewer tools, so the blind critic's lane covers `read_file`, `vision_analyze` and
`write_file`, not a `cat` in the terminal.

## Contract tests

Each adapter is tested against its agent's documentation, not against a live agent; where the
two disagreed, the test follows what the agent was measured to do. Codex's documentation has
the root `plugin.json` naming the hooks; Codex 0.174 reads a root `plugin.json` first, as a
manifest with no hooks, and loads none (measured with its app server's `hooks/list`, which
lists every hook it found and whether it is trusted):

| Test | What it pins |
|---|---|
| `hooks/test_hook_contracts.py` | Claude Code's output shapes |
| `hooks/test_codex_hook.py` | the Codex manifest as Codex was measured to read it (the hook file with its `./`, no root `plugin.json`, the MCP server by a relative path); its hook config fields, events and matchers; its payloads in (Bash, `apply_patch`), its answers out |
| `pi/test_extension.py` | the extension under a stand-in Pi and oh-my-pi host (Node type stripping): the events it registers, the inputs it reads, the `{ block, reason }` and `{ content }` it returns, `ctx.agent` |
| `hermes/test_plugin.py` | the plugin as Hermes calls it (payload and result shapes as v1.0.0 sent them): the events, who is calling, the block shape, the verdict appended to the result, the real checks on a scratch deck, failing open inside the time limit, agent detection |
| `hooks/test_dispatch.py` | the neutral runner: which binding runs for which event, the real checks on a scratch deck, failing open |
| `scripts/test_mcp_server.py` | the MCP server over stdio, and every server an adapter declares, started the way its agent starts it |
| `scripts/test_adapters.py` | the generated files are current; the briefs are carried verbatim; every path an agent's manifest names exists; no root `plugin.json`; every skill's frontmatter keeps the Agent Skills rules |

A live run is a different question, and the conformance kit asks it: `conformance/CHECKLIST.md`.
