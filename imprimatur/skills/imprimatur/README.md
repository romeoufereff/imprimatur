# Imprimatur

**Author:** Roman Iuferev

An agent plugin that turns a raw brief ("I need a deck pitching X to client Y") into a
presentation-ready PDF or editable PPTX — with brand compliance and design-quality gates built
into the loop instead of left to a human reviewer at the end. It runs in any agent that can
read skills and run shell commands: the process, the gates and the role briefs are the agent's
to follow (`imprimatur next` names each step), and an adapter per agent (`adapters/`) adds that
agent's role definitions and early checks.

**It is design-system agnostic.** The pipeline holds the *process*; a swappable
`design-system/` folder holds the *brand*. Replace that folder and the same ten phases, the same
audits, and the same gates produce a deck in a completely different flavor. The pack shipped here
is the brand's; see [Swapping the design system](#swapping-the-design-system) to use your own.

This is the orchestrator skill. It owns intake, coordination, state tracking, and the final export
gate; it never generates content or pixels itself. The judgment goes to the role briefs in
`roles/`, the mechanics to six more skills and the `imprimatur` command
([Roles and skills](#roles-and-skills)).

## Why this exists

A single "write me a deck" prompt to an LLM reliably produces the same failure modes: walls of
identical bullet cards, labels instead of assertive titles, off-brand colors, text that overflows
its container. Splitting the work into narrow roles with hard gates between them (generate →
mechanical audit → design critique → human visual review) catches those failures before they reach
a client-facing PDF.

## Process (10 phases)

The ten phases, the agents and the gates are drawn in the repository's top-level
[README](../../../README.md#how-it-works); phase-by-phase detail, revision-limit rules and
error handling live in [`SKILL.md`](SKILL.md), and end-to-end test scenarios in
[`TESTING-GUIDE.md`](TESTING-GUIDE.md). In one breath: intake → structure (you approve) →
narrative → design plan, art direction and designer agents → brand-audit ∥ design-crit ∥
blind-crit → revisions → assembly (and motion, if asked for) → preview → visual review (zero open
comments) → PDF / PPTX / HTML export.

That is the standard flow. Two others replace its middle and keep the approvals, the checks and the
export door: the **fast flow** ([`references/fast-flow.md`](references/fast-flow.md), steps 3f and
4f: one contract, then a builder and a critic per slide, all at once) and the **daily flow**
([`references/daily-flow.md`](references/daily-flow.md), step 4d: one command, single model calls, no
agents, about $3 for ten slides). The flow is chosen at intake with `imprimatur next --set-flow`.

## Architecture: engine vs. pack

Everything in this package falls on one side of a single line.

| | **Engine** (brand-blind) | **Design-system pack** (brand-specific) |
|---|---|---|
| What | The 10-phase workflow, all sub-skills, all QA scripts, the hooks | Tokens, palette, fonts, logo, footer string, type scale, templates |
| Where | Everywhere *except* `design-system/` | `design-system/` — one folder, nothing outside it |
| Knows about the brand | **Nothing.** It asks the manifest | It *is* the brand |
| Licensed | MIT | Whatever the brand owner says (see [License](#license)) |

The engine never hardcodes a token name, hex, font, footer string, or type size. When a script or
a sub-skill needs one, it reads `design-system/design-system.json` — the contract between the two
halves — via `scripts/ds_config.py`. That single indirection is what makes the swap work, and it
is enforced by convention plus a leak scan (see [Verifying a swap](#verifying-a-swap)).

## Swapping the design system

### The short version

Replace the `design-system/` folder with your own, keeping the same internal structure and a
valid `design-system.json`. Nothing else changes. To keep several packs side by side, leave the
default in place and point an environment variable at the one you want:

```bash
export DECK_DESIGN_SYSTEM=/path/to/acme-design-system
```

Resolution order is an explicit `--design-system`, the deck's own `deck-state.json`,
`$DECK_DESIGN_SYSTEM`, then the pack shipped inside the plugin folder (`{PACK}`, that is
`design-system/`). `imprimatur doctor` says which one is in force. If none holds a
`design-system.json`, the scripts stop with an actionable error rather than silently falling back
to defaults — a pass against rules nobody declared would be worse than no check at all.

### What a pack must contain

```
your-design-system/
├── design-system.json     ← REQUIRED — the contract (see below)
├── SKILL.md               ← the prose rulebook the designer reads before every slide
├── tailwind.config.js     ← token definitions: 'yourprefix-name': '#RRGGBB'
├── slide-base.html        ← the canonical slide shell: config block, @font-face, footer, scaler
├── templates/*.html       ← the slide template library (this is the real work — see below)
├── fonts/                 ← font files referenced by slide-base.html
├── references/            ← per-template anatomy docs, known issues
├── snippets/  ·  charts/  ← optional: reusable diagram + chart examples
└── gallery.html           ← generated by scripts/build_gallery.py
```

**Be honest about the effort.** Swapping colors and fonts is an afternoon. Templates are the
design system — a pack with no templates gives the designer nothing to copy, and the mechanical
`data-template` check will fail every slide. Two realistic paths:

1. **Derive from an existing pack.** Copy `design-system/`, rename the token prefix everywhere
   (`sed -i '' 's/ds-/acme-/g'` across `templates/*.html`, `slide-base.html`,
   `tailwind.config.js`, `snippets/`, `charts/`), swap the hex values, fonts, logo markup, and
   footer string, then update `design-system.json`. You inherit the whole template library and
   its layout thinking; you own the visual result.
2. **Author your own.** Start from `slide-base.html`, build templates one at a time, and run the
   validators after each. Slower, but the templates end up genuinely yours.

### What `design-system.json` declares

The manifest is the only thing the engine reads to learn your brand. The shipped pack is the worked example; every key is documented inline there with a `$comment`.

| Section | Declares | Consumed by |
|---|---|---|
| `canvas` | Slide dimensions (e.g. 1920×1080) | validators, overflow/contrast checks, gallery |
| `tokens` | Token `prefix`, and the file/dir names inside the pack | validate.py, designer, gallery |
| `typography` | `minFontSizePx` floor, `allowedWeights`, font utility class, family stack + label | validate.py, brand-audit |
| `footer` | `requiredText` (grep marker) and `label` (human string) | validate.py, brand-audit, designer |
| `gradients` | `canonical` gradient strings + `brandHexMarkers` | validate.py gradient-canon check |
| `palette` | `censusSources` — which pack files define the sanctioned hexes | validate.py palette firewall |
| `roles` | **The key abstraction.** Maps semantic roles (`primary`, `accent`, `ink`, `muted`, `rule`, `tint`, `viz`…) onto *your* token names | svgkit presets, PPTX chart colors, gallery chrome |
| `svg` | Font stack, gradient stops, wedge sequence, icon stroke, min sizes for generated SVG | svg-reconstruct/svgkit |
| `pptx` | `fontFamilyByWeight` — installed per-weight family names PowerPoint resolves by | pptx-export |
| `rules` | On/off switches for each mechanical check | validate.py |
| `ruleNotes` | Your own explanation appended to a failure message | validate.py messages |
| `exemptions` | Pack-specific escape hatches (e.g. templates allowed to bleed decoration off-canvas) | check_overflow.py |
| `licensing` | Whether the pack's assets may be redistributed | humans |

`roles` deserves a note: engine code that needs a color asks for a *role*, never a token name.
`ds.color("primary")` looks up `roles.primary` → your token name → its hex in your Tailwind
config. That is why the SVG builder, the PPTX chart styling, and the template gallery all
re-flavor themselves without a line of code changing.

A rule you don't want is simply `false` in `rules` — unknown or absent rules default to off, so a
minimal pack can start with structure checks only and turn the firewall on as the pack matures.

### Verifying a swap

Run these from the skill root after pointing at a new pack. They are the same checks the pipeline
runs on every slide, so a green run means the pack is wired correctly:

```bash
python3 scripts/ds_config.py          # prints the resolved pack, prefix, canvas, active rules
python3 scripts/validate.py           # grep-level checks across the pack's whole template set
python3 scripts/check_contrast.py     # render-level WCAG AA (Playwright)
python3 scripts/check_overflow.py     # render-level canvas bounds (Playwright)
python3 scripts/build_gallery.py      # regenerate the visual catalog, then eyeball it
```

And confirm no brand value leaked back into the engine — this should print nothing:

```bash
grep -rn -i "yourbrand" . --exclude-dir=design-system --exclude-dir=evals
```

## Roles and skills

**Roles** need judgment. Each is a brief in [`roles/`](../../roles/), run as a fresh agent where the
agent can start one, else in turn by the one session.

| Role | What it does |
|---|---|
| [`source-extract`](../../roles/source-extract.md) | Reads the user's sources at intake into `Input/source-notes.md` |
| [`deck-narrative`](../../roles/deck-narrative.md) | Story strategist: Pyramid/S-curve/SCQA framing, one brief per slide, the deck's motion idea |
| [`art-director`](../../roles/art-director.md) | One visual system for the deck and a concept per slide, before anything is drawn |
| [`deck-designer`](../../roles/deck-designer.md) | Builds a chunk of ≤ 3 slides (a bespoke, chart or pipeline slide alone) from pack templates, chunks in parallel; labels drawings for motion |
| [`brand-audit`](../../roles/brand-audit.md) | Compliance: one whole-deck `qa.py --json`, then the judgment rows no script settles |
| [`design-crit`](../../roles/design-crit.md) | Principles-based review (hierarchy, whitespace, assertion-evidence, anti-slop tells) and a deck-level verdict |
| [`blind-crit`](../../roles/blind-crit.md) | Sees the rendered pictures only and says what each slide seems to claim |
| [`motion-director`](../../roles/motion-director.md) | Motion scenes for the slides whose point is something that moves, and for visual slides nobody labelled |
| [`motion-crit`](../../roles/motion-crit.md) | Judges the motion from frozen frames |
| [`deck-contract`](../../roles/deck-contract.md), [`slide-builder`](../../roles/slide-builder.md), [`slide-crit`](../../roles/slide-crit.md) | Fast flow only: one contract for the deck, then a builder and a critic per slide |

**Skills** wrap the scripts:

| Skill | What it does |
|---|---|
| [`deck-review`](../deck-review/SKILL.md) | Click-to-comment review page and refine loop, the gate before export |
| [`pdf-export`](../pdf-export/SKILL.md) | The deck as PDF, via Playwright element screenshots |
| [`pptx-export`](../pptx-export/SKILL.md) | The deck as editable PowerPoint; pdf-export stays the fidelity reference |
| [`html-export`](../html-export/SKILL.md) | The whole deck, motion included, as one offline `.html` file |
| [`svg-reconstruct`](../svg-reconstruct/SKILL.md) | Parametric geometry for **every** bespoke SVG: 20 recipe types and the rules any one-off diagram is authored under. Never eyeball path data |
| [`design-system-forge`](../design-system-forge/SKILL.md) | Builds a pack from a brand deck, a guidelines PDF or a site |

The pack itself ([`design-system`](../../design-system/SKILL.md)) is not a workflow step; every role reads it.

## Verify

```bash
imprimatur/scripts/validate_all.sh          # everything
imprimatur/scripts/validate_all.sh --fast   # skip the browser-rendered checks
```

More than a hundred stages: skill structure, agent frontmatter, the brand firewall, the pack's own
rules, WCAG contrast, canvas bounds, silent paint, the acceptance test, and the tests of the gates,
the flows, the motion engine and the exports. This replaced four copies of "the acceptance test" that lived in four documents
with three different working directories between them.

## Early checks (hooks)

The gates live in the engine (`imprimatur check <gate>`; every exporter runs the export door
itself), so they hold in any agent. On top of them, an agent adapter wires early checks to the
agent's own events, catching a mistake when it is made instead of at the next gate: the static
verdict after every slide write, the designer's stop gate, the read guard on large templates,
the batch-write block, the lane guard, the metadata consistency check, the export door before
an exporter command, and the export notification. They are bound once, in neutral events, in
`pipeline.json → hooks`; `scripts/build_adapters.py` writes each adapter's hook config from
there. What each one does, and what replaces it in an agent without hooks:
`skills/imprimatur/references/hooks.md`.

`hooks/test_*.py` cover the static verdict, the stop gate, the batch-write allowlist and the
export gate's allow/block cases; run `pytest hooks/ -q` after touching any of them.

## Installing

See `INSTALL.md` at the repository root, and the agent's adapter under `adapters/<agent>/`.
Without an adapter the skills still work: record `--set-runner sequential` at intake and the
pipeline runs its role briefs one after another, gated by the engine.

**Run lean.** A deck session re-reads on every turn whatever it loaded at the start: other
servers, other plugins, the skill listing. Measured, deck sessions started at 70–94 K tokens of
which imprimatur was 6–7 K. Start deck sessions with only what a deck uses: `imprimatur start <folder>`
where the agent's adapter has a `start.py`, by hand elsewhere (`INSTALL.md` § 6); `imprimatur doctor` warns when this session's first turn was
over 40 K, where it can find the session log.

## Dependencies

The parts that touch a browser or a file need:

| Purpose | Dependency | Used by |
|---|---|---|
| Slide styling | Tailwind CSS **Play CDN** (inline config per file) while a slide is worked on; the **Tailwind CLI** (Node.js) compiles it at assembly, so the deck folder plays offline | templates, slides; `imprimatur assemble`, html-export |
| Charts | Apache **ECharts 5** (SVG renderer) | deck-designer, pack `charts/` |
| Fonts | whatever the pack bundles in `design-system/fonts/` | every generated slide |
| Rendering / screenshots | **Playwright** (Python, pinned version) with Chromium and WebKit | every render check, the motion harness, pdf-export |
| Motion check | **Pillow**; **OpenCV** if installed, for less processor time | motion_harness |
| PDF assembly | **Pillow**, **pypdf** | pdf-export |
| PPTX assembly | **python-pptx** | pptx-export |
| Local preview server | Python **stdlib** `http.server` (`deck_server.py`; stops at acceptance) | orchestrator §8 preview, deck-review served mode |
| Everything else | Python 3 **stdlib only** | validators, gallery, review harness |

```bash
pip install -r imprimatur/requirements.txt
python3 -m playwright install chromium webkit
```

Node.js is needed for assembly and the HTML export. No API keys: the model calls go through the agent
that runs the pipeline. `imprimatur doctor` says what is missing.

## Folder layout

```
<repo>/
├── imprimatur/                      ← the engine. Knows no brand values.
│   ├── pipeline.json                ← roles, steps, gates, skills, hook bindings: one manifest
│   ├── roles/                       ← the judgment-bearing stages' briefs, in no agent's terms
│   ├── adapters/                    ← per agent: how roles, tools and hooks map onto it
│   ├── bin/imprimatur               ← doctor · next · run · check · export, and one command per script
│   ├── skills/
│   │   ├── imprimatur/              ← the orchestrator (you are in its README)
│   │   │   SKILL.md · README.md · TESTING-GUIDE.md
│   │   │   references/ · templates/ · evals/
│   │   ├── design-system-forge/     ← builds a pack from a brand deck or PDF
│   │   ├── deck-review/             ← the §9 visual gate
│   │   ├── pdf-export/  pptx-export/  html-export/
│   │   └── svg-reconstruct/         ← all bespoke SVG goes through this
│   ├── agents/ hooks/               ← generated by an adapter from pipeline.json (+ hook scripts)
│   ├── scripts/                     ← ds_config, validate, contrast, overflow,
│   │                                  paint, qa, font paths, inventory, gallery, doctor
│   └── design-system/               ← THE DEFAULT PACK — everything brand-specific
│       design-system.json · tailwind.config.js · slide-base.html
│       templates/ · references/templates/ · fonts/ · snippets/ · charts/ · evals/
└── packs/                           ← every other pack
```

The split is the whole architecture: the engine reads every concrete value from the pack's
`design-system.json`. Point `DECK_DESIGN_SYSTEM` at a different pack and the same ten phases
produce a deck in a different brand.

## Using this pipeline

Trigger the orchestrator with a natural request — "Build me a deck pitching X to client Y" — and
it drives the rest, asking for your input only at intake, structure approval, and the final
visual-review gate. See [`SKILL.md`](SKILL.md) for the full trigger list and
[`TESTING-GUIDE.md`](TESTING-GUIDE.md) for worked examples.

## License

The **engine** — SKILL.md files, agent definitions, Python scripts, hooks, prompts, the
manifest schema — is [MIT-licensed](../../../LICENSE.md): free to use, modify, and
redistribute, with attribution.

The **pack carries its own licence**. `imprimatur/design-system/` holds one brand's colour values,
logo geometry, template content and fonts, and its owner decides who may pass them on: the
`licensing` block of its `design-system.json` says so in words, and the repository's
[LICENSE.md](../../../LICENSE.md) says it for the pack that ships here. The licence boundary is the
folder boundary, so read both before sharing a pack onward.
