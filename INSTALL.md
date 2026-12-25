# Installing Imprimatur

Imprimatur turns a brief into a finished deck — narrative, slide design, brand and design
audits, a visual review round, then PDF or PowerPoint export. What separates it from a template
library is that every stage is checked against a design-system pack, and **nothing exports while
a check is failing**.

One folder: the engine, with its default design-system pack inside it (`imprimatur/design-system/`). This repo ships with
**ACME Deck System**, a real 29-template pack built with Claude Design (MIT-safe — no client
brand involved), so the pipeline runs out of the box. Two more ready-made packs live in
`packs/` (Game Studio, Minimalist/Outline) if you want a different flavour without building one.
Building a pack for your own brand is `skills/design-system-forge/`, which ships inside it.

## 1 · Prerequisites

| Requirement | Why |
|---|---|
| `python3` **3.10+** | Two scripts use `str \| None` annotations at runtime; 3.9 fails on import |
| Claude Code | Hosts the plugin and its skills |
| Playwright + Chromium and WebKit | Chromium runs the layout checks and PDF export; WebKit is the default for review renders because it catches SVG and gradient bugs Chromium tolerates |
| Node.js + npm | `assemble_deck.py` compiles each deck's Tailwind so the folder plays with no network, and the HTML export does the same; the Tailwind CLI is installed once into `~/.cache/imprimatur` (needs the network that one time). Without Node, assembly stops with exit 2 and writes nothing; `--cdn` builds a deck that needs the network instead |
| ~200 MB disk | Mostly the browser binaries |

```bash
python3 --version   # must report 3.10 or higher
```

## 2 · Install the plugin

Clone the repo. Claude Code's `/plugin install` always takes the form `<plugin>@<marketplace>`
— there is no bare-path install — so first register this repo as a marketplace (the manifest
at `.claude-plugin/marketplace.json` that tells Claude Code where the plugin lives), then
install the plugin from it:

```
/plugin marketplace add /path/to/imprimatur-repo
/plugin install imprimatur@imprimatur
```

You can also point `marketplace add` at the GitHub repo directly (`romeoufereff/imprimatur`)
instead of a local clone.

Or, without the plugin mechanism (you lose the hooks — the mechanical checks stop firing
automatically, though everything else still works): symlink `imprimatur/skills/imprimatur` into
`~/.claude/skills/`.

**In another agent.** What every agent reads is agent-neutral: the skills, the role briefs
(`imprimatur/roles/`), `imprimatur/pipeline.json` and the engine's gates. Load
`imprimatur/skills/` the way your agent loads skills; at intake the orchestrator records how
roles run (`imprimatur next --deck-dir D --set-runner subagents` when the agent can start a
fresh agent per role, `sequential` when it cannot), and from then on `imprimatur next` names
every step, `imprimatur run` runs its mechanical commands, and the gates hold without hooks: the exporters refuse an unreviewed deck
themselves. An adapter adds an agent's own role definitions and early checks, generated from
`pipeline.json`: Claude Code, Codex, oh-my-pi, Pi and Hermes Agent have one, and Codex and oh-my-pi also
start an MCP server with `doctor`, `next`, `check` and `run`. How to install each, and which checks run where:
[`imprimatur/adapters/README.md`](imprimatur/adapters/README.md).

The default design-system pack ships inside the plugin folder (`imprimatur/design-system/`), so
any install of that folder has a pack. The engine finds it there with no configuration — §5
covers pointing it somewhere else. The engine also finds its own folder by itself (the folder
holding `scripts/_paths.py`); a script copied out of the tree takes `IMPRIMATUR_ROOT`.

## 3 · Install the Python toolchain

Claude Code cannot install Python packages for you. From the repository root:

```bash
pip install -r imprimatur/requirements.txt
python3 -m playwright install chromium webkit
```

Playwright is pinned to one version: each version brings its own Chromium, and two computers
should judge a deck by the same one. `imprimatur doctor` warns when another version is installed.
OpenCV is optional (`pip install opencv-python-headless`): with it a motion check takes about a
fifth less processor time, and the numbers are the same without it.

The browser download is the slow part — a few minutes on a first run. A virtualenv is fine
and recommended. The forge's own dependencies (`python-pptx`, `pdfplumber`) are in that same
file; you need them only if you will build packs from brand artefacts.

## 4 · Verify

First ask the install whether it is ready:

```bash
imprimatur/bin/imprimatur doctor
```

It checks Python and its packages, Playwright's version and browsers, Node and the Tailwind CLI, where the
engine root is and how it was found, which pack is in force and where it came from (the deck,
`DECK_DESIGN_SYSTEM`, or the default), and that the engine and the pack hold no symlinks. Every
problem it prints comes with the command that fixes it; it exits 1 while one is open.

Then one command runs everything:

```bash
imprimatur/scripts/validate_all.sh
```

It checks skill structure, the brand firewall, WCAG contrast, canvas bounds, the pack
acceptance test and the export-gate smoke test. The acceptance test is the one that matters
most, and it has two halves that must **both** hold:

```
  templates PASS : True
  fixture  FAILS : True
ACCEPTED.
```

If the off-brand fixture **passes**, a rule in the pack has no teeth — every deck built on it
will drift with nothing to say so. Fix that before using the pack for real work.

To run the pieces by hand instead:

```bash
cd imprimatur
python3 scripts/validate.py       design-system/templates/*.html
python3 scripts/check_contrast.py design-system/templates/*.html
python3 scripts/check_overflow.py design-system/templates/*.html
python3 skills/design-system-forge/scripts/verify_pack.py \
        --pack design-system --orchestrator .
```

Expected, against the shipped ACME pack:

```
All 29 file(s) pass. [ACME Deck System]
All 29 file(s) pass WCAG AA contrast.
All 29 file(s) fit the 1920x1080 canvas.
All 29 file(s) free of element collisions.
All 29 file(s) render their SVGs at the written size.
  templates PASS : True
  fixture  FAILS : True
ACCEPTED.
```

To try one of the other shipped packs instead, point `DECK_DESIGN_SYSTEM` at it (see §5) — e.g.
`packs/game-studio` or `packs/minimalist`.

**After an update.** Run `imprimatur doctor` again: a new release can pin another Playwright
version, and then `pip install -r imprimatur/requirements.txt` and
`python3 -m playwright install chromium webkit` have to run once more. In Claude Code the installed
plugin is a copy: `claude plugin marketplace update imprimatur`, then
`claude plugin update imprimatur@imprimatur`, and restart the session.

## 5 · Point it at your own brand

```bash
python3 imprimatur/skills/design-system-forge/scripts/probe_brand.py "YourCompany_Master.pptx" --out evidence.json
```

A `.pptx` is the good case: it carries a *declared* theme — twelve named colours and a font pair
the brand's own designer chose. That is ground truth, not inference. A PDF has none of it, and
gradients in particular do not survive a PDF export at all. The forge says which values it
inferred and which were declared, and records both in the pack's `PROVENANCE.md`.

Ask Claude to run the forge and it will walk the judgment calls — which colour fills `primary`,
whether the brand's grey is legible enough to carry body text — with you.

Once a pack exists, point the pipeline at it. The durable way is an `env` block in
`~/.claude/settings.json`, because it survives plugin updates:

```json
{ "env": { "DECK_DESIGN_SYSTEM": "/path/to/packs/game-studio" } }
```

Confirm it took effect — every validation run prints the active pack's name, so you will see
`[Game Studio Deck System]` instead of `[ACME Deck System]`.

You can also replace `imprimatur/design-system/` in place, which needs no environment at all
but is overwritten on the next plugin update. `DECK_DESIGN_SYSTEM` is the durable route.

Packs distributed as their own repository usually ship an `INSTALLATION.md` covering this — read
it rather than guessing at the path.

## 6 · Run lean

A deck session re-reads everything it loaded on every turn, and a deck takes hundreds of turns.
Measured on four real runs (2026-12): the main session started at 70–94 K tokens before the
first word about the deck, and only 6–7 K of that was imprimatur. The rest was other MCP
servers (design tools, notebooks, a browser, artifacts, music), other plugins, and about 33 K
characters of skill listing. Starting lean saves an estimated 8–12 % of a deck's tokens, with
no change to the deck: the pipeline needs its own skills, roles and hooks, a shell, and Python.

`imprimatur doctor`, run from inside a session, says how heavy that session's first turn was
where it can find the session log (Claude Code with a session id, or
`IMPRIMATUR_SESSION_LOG=<transcript.jsonl>`), and warns above 40 K.

This cannot be done from inside a session: what it loaded stays, and a plugin cannot unload any of
it. It has to be started lean.

**Claude Code.** In a terminal:

```bash
imprimatur/bin/imprimatur start ~/decks/q3                    # the folder is made when it is not there
imprimatur/bin/imprimatur start ~/decks/q3 -- --continue      # take up the last session there
```

| Started how (one machine, Opus 5.6, 2026-12) | Tokens before any work |
|---|---|
| The desktop app, with everything connected | about 90 000 |
| `claude` in a terminal | about 49 000 |
| `imprimatur start` | about 23 000 |

It leaves out your MCP servers, other plugins, personal hooks, skills, agents, CLAUDE.md and the
notes Claude keeps of earlier sessions, and the built-in tools no step uses (web search among them). If one of your own hooks guards something,
it does not guard this session. It keeps your login, your permissions, model and other settings, and
the pack you set; `--pack P` takes another. `--print` shows the command and starts nothing. You work
in the terminal, so the desktop app's side panes are not there; the deck, its preview and the review
page open in the browser as always. Put `imprimatur/bin` on your PATH, or link the command into a
folder that is, and it is `imprimatur start`.

**Codex.** MCP servers come from `~/.codex/config.toml` (`[mcp_servers.*]`). Keep a home for
decks with only the imprimatur plugin and its MCP server: `CODEX_HOME=~/.codex-decks codex`.

**Pi / oh-my-pi.** Install only the imprimatur package in the settings a deck runs with;
oh-my-pi starts the plugin's MCP server and loads its extension, nothing else is needed.

**Hermes Agent.** In the `config.yaml` the deck runs with, keep `plugins.enabled` to
`imprimatur` and drop the `mcp_servers` entries a deck does not use.

Whatever the agent: one deck per session, and a fresh session at each phase boundary
(`imprimatur next` prints `PHASE BOUNDARY`; the new session starts with
`imprimatur next --deck-dir <deck> --resume`).

## Troubleshooting

**"No design system found"** — the pipeline needs a pack. Either `imprimatur/design-system/`
is missing from the plugin folder, or `DECK_DESIGN_SYSTEM` points somewhere without a
`design-system.json`. The error lists every path it searched.

**Upgrading from 1.9 or earlier** — the default pack moved from `imprimatur-design-system/` at
the repository root into `imprimatur/design-system/`. A `DECK_DESIGN_SYSTEM` that still names
the old folder now points at nothing, and the engine falls back to the default without a word.
`imprimatur doctor` flags it; point the variable at the new folder or remove it.

**Every slide fails on font URLs** — the pack expects font files it does not have. Set
`checkFontUrlsResolve` to `false` in its `design-system.json` if you are not shipping fonts.

**"pack declares contract 2.0, but this engine implements 1.x"** — pack and pipeline are
different generations. Update the pipeline, or rebuild the pack with the matching forge. The
check exists so a mismatch announces itself rather than surfacing as strange design bugs.

**Playwright or browser errors** — run `python3 -m playwright install chromium webkit` again and
watch for download failures; a corporate proxy often blocks it silently.

**The review page shows stale slides** — it is a snapshot from when the server started. Restart
it after slide edits and hard-refresh the tab.

## Licence

MIT, in full — engine and every pack shipped in this repo alike. See `LICENSE.md`. If you swap
in your own brand pack, that pack carries whatever terms its owner sets; the engine's licence
never changes.
