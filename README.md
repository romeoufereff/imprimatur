# Imprimatur

*Let it be printed.*

A deck pipeline that refuses to ship anything off-brand.

![The same engine driving three design-system packs: a cover and a metrics slide from each](docs/readme/public/hero.png)

<sub>One engine, three packs. Nothing in the pipeline knows which brand it is building for; every colour, size, weight and rule above was asked of the pack at run time. Swap the folder and the same ten phases, the same audits and the same gates produce a different brand.</sub>

Ask for a deck in plain language and it runs the whole thing: narrative, slide design, brand
and design audits, a visual review round where you can edit slides directly, then PDF,
PowerPoint or single-file HTML export. What separates it from a template library is that every stage is checked
against a **design-system pack**, and nothing exports while a check is failing.

It is a [Claude Code](https://claude.com/claude-code) plugin. Version 1.17.1, Python 3.10+ and Node.js, MIT throughout.

## In sixty seconds

You say something like:

> Build me a twelve-slide executive briefing on where the platform migration stands. The audience is the operating committee. I need a PDF and an editable PowerPoint.

Imprimatur asks what it still needs to know, including [how to build it](#three-ways-to-build) (step by step, fast, or as a cheap daily deck), shows you a slide-by-slide skeleton to approve, and runs. The deck folder fills up as it goes:

| | |
|---|---|
| `deck-brief.md` · `narrative-outline.md` · `design-decisions.md` | the decisions, written down, so a reviewer can see why a slide looks the way it does; the brief also records the deck's idea, the fact it rests on, and a swap test it must fail |
| `deck-state.json` | which slide is written, audited, revised; which pack it is built on |
| `NN-slug.html` | one file per slide, byte-copied from a pack template and edited in place |
| `index.html` · `vendor/` | the deck viewer, with the opt-in motion; the folder plays with no network, because the stylesheet is compiled and GSAP is copied in |
| `slide-review.html` · `annotations.json` | the click-to-comment review page and the record of what you asked for |
| `waivers.json` · the fact record | the few findings the owner accepted, each with a reason; every title, figure and name, so a restyle cannot lose one quietly |
| the PDF, the PPTX, the single HTML file | written only after every check passes and no comment is open |

You are consulted three times: the skeleton, the review round, and the export format. The rest is the pipeline's job.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/public/pipeline-dark.svg">
  <img alt="The ten phases, who runs each, and where the gates are" src="docs/readme/public/pipeline-light.svg">
</picture>

One orchestrator skill owns the process. It never writes a slide or a story itself. The stages that need judgment go to agents: `deck-narrative` for the arc, `art-director` for one visual system across the deck and a concept per slide (the designers build against it: a template is a starting grid, not the slide), `deck-designer` for the slides (one agent per chunk of up to three, a bespoke, chart or pipeline slide alone, in parallel, each continued across its own slides so cross-slide decisions hold), then three reviewers together once the slides exist: `brand-audit`, `design-crit`, and `blind-crit`, which sees only the rendered images and says what each slide seems to claim, so the orchestrator can set that beside the brief. A motion deck adds `motion-director` for the slides whose point is something that moves, and for a chart, a diagram or a table whose parts no designer labelled, and `motion-crit`, which judges frozen frames. That is the standard flow; the fast and daily flows below replace its middle. Everything that can be measured is measured by a script, not judged by an agent.

### Three ways to build

At intake you also choose how the slides get built. Your approvals of the skeleton and of the finished deck, the checks, the motion checks and the export gate are the same in all three; what differs is who draws and how many critics look.

| | Standard (default) | Fast | Daily |
|---|---|---|---|
| For | executives, client decisions, a story that still needs work | a settled story, wanted soon | a status, an internal briefing, a first version to talk about |
| Who builds | narrative, art direction, then designers in chunks | one agent writes a single contract, then one builder and one critic per slide, all at once | one command, a single model call per answer, no agents |
| Motion | labels and directed scenes | the builder labels its slide and writes a scene where something moves | labels only, planned by script |
| Critics | brand audit, design crit, blind crit, motion crit | a critic per slide, then brand audit, blind crit, motion crit | one critic for all the pictures, with a second look at what it sent back |
| One measured run, everything on Opus | 10 slides: 214 min, $24.01 | 16 slides: all playable after 11 min, 107 min to the preview, $22.69 | 10 slides: 19 min from the approved story to a checked deck, $3.25 |
| Needs | any agent | an agent that starts subagents | an adapter that can ask a model one question: today Claude Code |

<sub>One run each, on different decks and a laptop busy with other work, so read them as orders of magnitude and not as a benchmark.</sub>

Say which one you want, or set it with `imprimatur next --deck-dir D --set-flow fast` (or `daily`) before the skeleton is approved. In the fast flow `imprimatur fast watch` plays the slides finished so far while the rest are still being built. In the daily flow a slide is approved by the run only if the critic passed its last version and every check is clean; the others are shown to you first. The details are in [fast-flow.md](imprimatur/skills/imprimatur/references/fast-flow.md) and [daily-flow.md](imprimatur/skills/imprimatur/references/daily-flow.md).

### The gates

The gates live in the engine, and in Claude Code hooks run the checks early, so compliance is not something anyone has to remember to run:

| Hook | Fires | What it does |
|---|---|---|
| `slide_write_check` | after every Write or Edit of a slide | the static checks on that one file; the verdict lands in the agent's transcript before it writes the next |
| `designer_stop_gate` | when a designer agent tries to finish | refuses the stop until the chunk's full QA is green |
| `export_gate` | before any export command | blocks PDF, PPTX and HTML export while a check fails, a review comment is open, the fact record is unclean or the folder's compiled stylesheet is stale |
| `export_notify` | after an export command | a desktop notification when it finishes, and the waived findings named in the hand-off |
| `block_batch_slide_write` | before Bash | no loop that writes slides; one slide per tool call, so every write is checked |
| `block_large_template_read` | before Read | a designer never reads an 800 KB template into context; `new_slide.py` copies it instead |
| `orchestrator_guard` | before Read and Write | keeps the orchestrator out of the designer's lane |
| `agent_header` | when any agent starts | injects the deck and the pack, so no agent works against the wrong brand |
| `deck_consistency` | after the metadata is written | slide count in the metadata against the slide files on disk |

A confession about hooks: they are installed globally, and on 2026-11-07 the batch-write hook blocked a heredoc editing a Markdown file in an unrelated repository because the command mentioned a loop and HTML. Version 1.7.2 narrowed it to slide paths. A gate that fires too often gets switched off, which is worse than one that never existed.

## The idea

A folder of pretty colours is not a design system. A design system knows what violates it.

![A passing template beside the pack's off-brand fixture, each captioned with validate.py's own verdict](docs/readme/public/fixture.png)

So every pack ships an off-brand fixture, and the acceptance test has two halves that must
**both** hold: the pack's templates pass, and its off-brand fixture fails. A fixture that
passes means a rule has no teeth, and every deck built on that pack will drift with nothing to
say so.

The engine knows nothing brand-specific. Every colour, size and weight is asked of the active
pack through its manifest, which is why swapping the pack swaps the brand. A leak scan in
the release checks fails the build on any unexplained hex in engine code.

Where the checks stop: they catch what a rule can name. Contrast, floors, overflow, a logo in the wrong place, a connector drawn through a word, a stock phrase or a placeholder left in the copy. Whether the slide is any good is a different question, and that one goes to `design-crit`, which is an agent with a rubric, and to `blind-crit`, which has never seen the brief. Neither is a measurement.

## Quick start

```bash
git clone https://github.com/romeoufereff/imprimatur.git && cd imprimatur
pip install -r imprimatur/requirements.txt
python3 -m playwright install chromium webkit
```

Then in Claude Code:

```
/plugin marketplace add /path/to/imprimatur
/plugin install imprimatur@imprimatur
```

`imprimatur/bin/imprimatur doctor` says whether the install is ready and what to run where it is not. Playwright is pinned to one version, because each version brings its own Chromium and two computers should judge a deck by the same one. OpenCV is optional (`pip install opencv-python-headless`): with it a motion check takes about a fifth less processor time and gives the same numbers.

Then check everything with one command:

```bash
imprimatur/scripts/validate_all.sh
```

It ends with the acceptance test, and that is the line to read:

```
  templates PASS : True
  fixture  FAILS : True
ACCEPTED.
```

Then ask for a deck. In a terminal, `imprimatur/bin/imprimatur start ~/decks/q3` opens a session that carries only what a deck uses: about 23,000 tokens before any work, against 49,000 for a plain one on the same machine and 90,000 in the desktop app, read again on every turn ([INSTALL § 6](INSTALL.md#6--run-lean)). The browsers are not optional: the checks measure a real rendered page, Chromium for layout and PDF, WebKit for the review renders because it catches SVG and gradient bugs Chromium tolerates. [INSTALL.md](INSTALL.md) has the long version, a virtualenv recommendation and the troubleshooting list.

## An example deck

[`examples/night-shift-fleet/night-shift-fleet.html`](examples/night-shift-fleet/night-shift-fleet.html) is one deck built through the whole pipeline on the ACME pack, with motion: a twelve-slide proposal to an invented port's capital committee to move its night shift to robotic yard tractors. Download it and open it in a browser: one self-contained file that works offline, arrow keys to move through it. Everything in it is fictional.

[`examples/ostwick-water/ostwick-water.html`](examples/ostwick-water/ostwick-water.html) is a quieter one on the minimalist pack, with calm motion: an eleven-slide decision paper in which an invented water utility asks its asset board to listen for leaks for one season before replacing 12 km of mains. Same single offline file; everything in it is fictional.

[`examples/brinewright-greenlight/brinewright-greenlight.html`](examples/brinewright-greenlight/brinewright-greenlight.html) was built the same way on the Game Studio pack: an eleven-slide pitch from an invented studio to its publisher's greenlight board to fund a co-op deep-sea salvage game, with a playtest chart, a core-loop diagram and two divers' lamps that search the dark on the cover. One file, offline, fictional.

## Packs

| Pack | Canvas | Templates | Notes |
|---|---|---|---|
| **ACME** · `imprimatur/design-system/` | 1920×1080 | 29 | the pack that ships inside the plugin folder: mono steel-blue accent, Barlow and Barlow Condensed, cinema-scale type. Authored with Claude Design, no client brand involved |
| Game Studio · `packs/game-studio/` | 1920×1080 | 23 | five-accent rotation, Archivo and IBM Plex Sans |
| Minimalist · `packs/minimalist/` | 1280×720 | 21 | warm neutral, one accent reserved for marking the active state |

All three are MIT and real enough to build with. None is a brand you will want to ship under; they exist so the engine runs out of the box and so you can see what a pack is before forging your own.

Point the pipeline at a pack with an environment variable, or let it find the one inside the plugin folder:

```bash
export DECK_DESIGN_SYSTEM=/path/to/packs/game-studio
```

Every validation run prints the active pack's name, so a wrong pointer announces itself.

### Forging a pack from a brand deck

`imprimatur/skills/design-system-forge/` turns a brand's master deck (`.pptx`, `.potx`) or a brand-guidelines PDF into a working pack: manifest, Tailwind tokens, slide base, seed templates and the off-brand fixture.

```bash
python3 imprimatur/skills/design-system-forge/scripts/probe_brand.py "Brand_Master.pptx" --out evidence.json
```

A `.pptx` carries a declared theme, twelve named colours and a font pair the brand's own designer chose. That is ground truth. A PDF has none of it, and gradients do not survive a PDF export at all, so the forge records which values were declared and which were inferred, token by token, in the pack's `PROVENANCE.md`. The judgment calls (which colour fills `primary`, whether the brand grey can carry body text) are walked through with you.

Two weaker sources are read too, and marked as weaker: a website (`probe_site.py` reads computed styles and always flags the logo rules, slide grid, type floors and chart colours as missing) and a DESIGN.md file, whose every value counts as inferred. A logo is never synthesised. The forge also drafts the pack's prose layer, a few named rules with their reasons that the designer brief and `design-crit` quote, and `fidelity_diff.py` reports, region by region, how far a forged template drifted from the source slide.

Be honest about the effort. Colours and fonts are an afternoon. Templates are the design system, and a pack with six templates gives the designer six shapes to work with. That is where the time goes.

## The review round

Before export, the deck opens as a review page. You click an element and say what to change, or drag it, resize it, retype it yourself. Both land in `annotations.json`. The refine step turns comments into edits, re-runs the checks on the touched slides, and regenerates the page, until nothing is open and you say so. ▶ Present (P) plays the assembled deck inside the review page, motion and cuts included, from the slide under review; Esc brings you back to that slide and C opens a comment on it. In the deck viewer, N opens a presenter view in a second window: the slide the room sees at its step, the next step or slide, the speaker notes, and timers; keys in either window drive both, offline in the single-file export too. The export gate reads the same file, so a forgotten comment is a blocked export, not a surprise in the PDF.

The same skill reviews decks nobody built with this engine: hand it a single-file HTML deck from a colleague and it renders, critiques, restyles into a pack and QAs it.

## Export

PDF is rendered through Playwright element screenshots, one slide at a time, not `page.pdf()`, because that is the only route that reproduces what the browser showed you.

PPTX is editable: text stays text with its per-weight font names, cards stay shapes, and inline SVG diagrams become native grouped shapes you can ungroup in PowerPoint. Charts stay vector pictures by default, since a real chart is more useful as one than as 180 rectangles. Every exported slide is compared against its HTML render and the pixel difference is reported.

Neither of those two ever sees motion. The runtime is a no-op under Playwright.

HTML export (`skills/html-export`) is the one that keeps it: the whole deck, transitions, directed scenes, presenter steps and the keys, as one offline `.html` file you can email. Tailwind is compiled ahead of time, GSAP is embedded, fonts and images ride along inside the file. `verify_html_export.py` opens it with the network blocked and checks for zero requests, zero console errors, each slide against its original, and the key presses.

The deck folder itself is offline too. `assemble_deck.py` compiles the deck's stylesheet into `vendor/` and copies GSAP beside it, so `index.html` plays on a train. `--cdn` turns it back into the network version, byte for byte. The compiled stylesheet carries a fingerprint of what it was built from, so a slide edited after assembly is recompiled before QA and a stale folder is refused at export. This is why Node.js is now a prerequisite.

## Motion, if you ask for it

![A slide constructing itself on open under deck-motion](docs/readme/public/motion.gif)

Opt in once, at intake, and each slide constructs itself on open: eyebrow, title, then the cards in reading order, numbers counting up, connectors drawing. The pack says how its brand moves (one arrival ease, one hero ease, one move ease for the whole deck; variety lives in the gesture, never in the curve). The designer marks the parts of a drawing and their place in the story as it draws them (`data-part`, `data-beat`), and the choreographer turns those labels, or the finished slide's structure where there are none, into one GSAP timeline per slide in its head. A check proves the end state equals the static slide pixel for pixel, so the moving deck and the printed deck are the same deck.

Slides that carry a bespoke diagram can get a directed scene instead: a token travels the pipeline as the narration reaches each stage. A critic scores the result from frozen frames and rejects under eight out of ten.

Where the pack allows it, the bookends live: the cover's motif image (a lamp beam, a water line) keeps moving a little while the cover is on screen, and the close's copy of it moves the same way, so the deck ends in the world it opened in. A calm pack keeps both still.

A cycle whose point is that it compounds can say so in motion: the token runs the loop once, then once more, faster and closer to the hub, bringing in the deeper layer as it passes (`repeat-deeper`, the second lap its own key press).

### How the motion got here

**October 2026: build it, then make it quieter.** Motion arrived in 1.5.0 as an intake question with a script behind it: `choreograph.py` reads the finished slide and plans the build, no agent decides it, and a deck that says no costs nothing. Variety, a cinematic level and directed scenes followed within days. Then the owner's reviews: the same animation every time, too much blur, too much zoom, an element that flickers as it lands. Each complaint was probed before it was fixed. The flicker turned out to be text re-rasterising while it shrank, so corporate and premium decks stopped scaling text at all. 1.6.0 gave each pack one motion personality (one arrival ease, one hero ease, one move ease), added `motion_harness.py`, which compares every element with the resting slide every 50 ms, and added `motion-crit`.

**December 2026: measure first.** The next request was "the next level". Five research notes went first (motion specs, presentation storytelling, a teardown of animation frameworks, the web platform, and an audit of what the engine did), and nothing was built until the audit had a baseline. On the 92 templates of the author's house pack, which this repository does not ship, the harness reported 167 findings, and 68 of them were the harness itself: a seek suppressed GSAP's callbacks, so every frozen frame showed counters at zero. In the viewer, every crossfade passed through an empty frame. The notes agreed that the next level was not more effects. It was fixing what had been measured, then timing, then letting the presenter control the pace, then motion that carries meaning.

The work came in slices, each measured with the same ruler before and after:

| Slice | What changed | Measured |
|---|---|---|
| A · instruments that see what the audience sees | Counters are a function of timeline time, so a seek shows what play shows. Only the slide's main number counts, done within 2 s. A travel clamp stops a mover crossing text already on stage. A hero budget per deck (one loud gesture in a corporate deck, never on adjacent slides). The cut lands what two slides share in place and brings the next title in with the cut, so there is no empty frame | harness findings on the house templates 167 → 6, on ACME 2 → 0; on an 18-slide deck, near-blank frames during a cut on 17 of 17 cuts → 0, key press to readable title (median) 0.775 s → 0.375 s |
| B · presenter steps | The planner groups a slide into 2 to 4 ideas from its layout alone: cards one per card, a flow one per stage, a claim then its proof. About a quarter of a deck's slides are stepped, at most 1.5 key presses per slide on average. Off by default; `T` in the viewer or `?steps=1` turns it on, and back steps back | all 92 house templates as one deck: 23 stepped, 1.50 presses per slide, 69 settled steps with no finding; the older one-step-per-beat mode had cost 50 presses on an 18-slide deck |
| C · chart motion | A static SVG chart whose parts are marked (`data-chart-part`) builds as a chart: axes and gridlines, then bars grow or lines trace in story order, the focal mark last, then the annotation. Bars grow by geometry, never by scale | on the three ACME chart templates the frame lands before any mark and the chart is complete by 1.2 to 1.95 s; no text scaled on 276 text elements |
| C2 · an element that travels across the cut | Mark the same thing on two neighbouring slides with `data-carry` and it stays on screen and moves to its new place while the next slide builds. An image, a shape, a chart frame or a card may change size on the way: the box resizes by a clip, its two layouts cross-fade, nothing is scaled. A pair that is not the same thing on both sides (other words, a line of text at another size) is refused by name | box jump at most 0.02 px; pixels inside the box unchanged at 1920 × 1080 and within 0.37 MAE at smaller viewports, where a transform-based stand-in had measured 3.9 to 4.9 |
| One axis per slide | Everything that travels on a slide travels one way, and the direction turns after three slides in a row. Titles start with the first beat and have landed by half a second | slides mixing directions: house 68 of 92 → 0, ACME 17 of 29 → 0; titles not yet readable at 0.5 s: 48 of 81 → 2 of 81; house harness findings 6 → 1, a library-drawn chart that redraws |
| Directed scenes | Written per slide by `motion-director` and exempt from the axis check; the auto-planned beats around them must still share one axis | a real 16-slide deck with twelve directed scenes: end state equal to the static slide on 16 of 16, 15 cuts each way with no near-blank frame |
| Offline folder deck | The deck folder plays with no network (see Export) | every template of the house pack and ACME: no request leaves the folder, static render identical to the network version |

The left-overs were fixed in the same pass, each reproduced first: the planner now refuses to read a slide whose stylesheet failed to load (it used to plan from the unstyled page without a word), a centred label no longer sits a quarter of a pixel off while it builds, and `check_motion.py`'s never-animate check, which had never fired, reads the right key.

All of the December work shipped in 1.9.0.

### What does not change

- Motion is opt-in, asked once at intake. A deck that says no keeps the plain viewer, byte for byte.
- The end state of every slide equals the static slide, pixel for pixel. `check_motion.py` proves it on every QA run, so the printed deck and the moving deck are the same deck.
- Corporate and premium decks never scale or rotate text, and no cut scales a stage that carries text.
- One motion language per deck: variety lives in the gesture, never in the curve.
- Presenter steps are off unless someone turns them on. With them off, the timeline is the auto timeline, tween for tween.
- No agent writes an auto plan. The script reads the slide and its labels; directed scenes, for the slides whose point is something that moves, are the one place a model writes motion, and the harness judges them like everything else.
- Exports never see motion, except the HTML export, which carries it unchanged.

### The instruments

`check_motion.py` runs inside QA: end state against the static slide, a stale plan, the hero budget, one counter, the step limits, a chart split across steps, mixed directions. `check_gestures.py` lints the gesture catalogue against the runtime and, with `--deck`, a deck's plan against its budgets. `motion_harness.py` is the gate at §7b: every element every 50 ms, with `--cuts` to hold the viewer's cut still and measure near-blank time, double exposure and press-to-title in both directions, `--steps` to judge every settled step, `--determinism` to prove a slide seeked forward, back and cold shows the same frames, and `--baseline` for frame hashes that do not drift between runs. It also reads the parts of a drawing (`motion_parts.py`): a row of like parts that fades in as one piece or lands all at once, a mark painted against the reading direction, one part brought in by different effects on two slides. `imprimatur measure` runs every check of a slide, the harness included, in one process and one browser, and all checks on a machine share a fixed number of slots, so ten builders do not start forty browsers at once: ten slides at a time went from 69–81 s a round to 27–34 s. Results are cached in `<deck>/.imprimatur-cache/`, so a re-run measures only the slides and cuts that changed (`--no-cache` measures everything). `story_score.py` reads the plan without a browser and estimates how many slides tell their point through motion, with the hold before the point and the joins across cuts. `verify_offline_deck.py` and `verify_html_export.py` walk the deck with the network blocked, presenter steps included.

## Which agents run it

Since 1.10.0 the engine owns the process, so any coding agent that can read a skill, run a shell command and edit files runs the whole pipeline. `imprimatur next` names the step that is due and who does it, `imprimatur run <step>` runs that step's mechanical commands in order (assembly, choreography, the checks; listed once in `pipeline.json`) and stops on the first failure, `imprimatur check <gate>` runs one gate, and every exporter refuses a deck whose gates have not passed. Every script the orchestrator uses has a command of its own (`imprimatur --help`), so its instructions name `imprimatur …` commands only and the script flags live in each script's `--help`. Hooks only make a check come sooner; nothing is allowed because an agent has none. The adapters in `imprimatur/adapters/` are generated from one manifest, `imprimatur/pipeline.json`, and an agent with no adapter still works from the skills folder and the `imprimatur` command. The standard flow runs everywhere. The fast flow needs an agent that starts subagents, and the daily flow an adapter with a `one_call.py`; both have been run in Claude Code only so far, and `imprimatur next` refuses a flow the agent cannot run.

Every agent gets the same seven-slide request and pack from the conformance kit (`imprimatur/conformance/`), and the kit verifies the deck folder, not the agent's account of it. A run counts when it went through every step with no human help, either to an export that verifies or to a stop the pipeline asks for: the revision round cap, where a finding only the user can waive is handed to the user.

| Agent | Version | Roles run as | Model in the run | Result |
|---|---|---|---|---|
| Claude Code | | subagents | any Claude model | the reference: the pipeline was built in it |
| Codex | 0.174.0 | subagents | GPT-6.2 Sol | supported, 12 of 12 (2026-12-09) |
| Pi | 1.8.0 | one after another | Claude Sonnet 5.5 | supported, 12 of 12 (2026-12-08) |
| Hermes Agent | 1.0.0 | one after another | Claude Sonnet 5.5 | supported, 13 of 13 (2026-12-10) |
| Hermes Agent | 1.0.0 | subagents | Claude Sonnet 5.5 | supported: stopped correctly at the round cap, a blind-critique finding handed to the user (2026-12-10) |
| oh-my-pi | 19.4.8 | subagents | Claude Haiku 5.5, subagents on Gemini 3.8 Flash | supported: stopped correctly at the round cap, a blind-critique finding handed to the user (2026-12-09) |

When the roles run one after another in one session, the blind critic has read the brief, so the kit marks that run "not isolated". The two runs that stopped at the round cap did what the pipeline asks: after two revision rounds the blind critic still read something on one slide the brief did not say, and only the user may waive that, so the agent stopped and asked. The oh-my-pi runs went through a gateway with daily token caps and no prompt caching; a run on another provider would show its time and cost fairly.

**Run it on something else and tell us.** Another agent, another model, another provider: this table only grows when people try them, and a run that fell over is worth reporting too. `imprimatur/conformance/CHECKLIST.md` has the five checks before the run and the exact request. Then its § 4: `run_conformance.py --deck <deck> --record …` verifies the deck folder and prints the line for this table. Propose that line in a pull request with the kit's output in the description; the repository keeps no record of runs beyond this table.

## Which model for which job

Guidance from use, not a benchmark yet. The measurement that will back it or change it is ready: `imprimatur/conformance/MODEL-COMPARISON.md` runs the same request and pack through five model mixes (all Haiku, all Sonnet, all Opus, and the default and cheapest mixes below), several runs each, and scores the decks with the pipeline's own checks. Those runs have not been made yet, and this table will change with them. The two critic rows are measured: on the seeded critic eval (2026-12-01 and 2026-12-20), design crit on Sonnet gave Opus's verdict on every slide, and blind crit on Sonnet kept its recall but scored bare templates a point higher, which is the bar it exists to hold. The December motion work was researched on Sonnet and Opus and built on Fable and Opus; the rest comes from building decks with the pipeline. Gemini and OpenAI columns are untested starting points, mapped by tier from each vendor's model page as of 2026-12-05.

| Job | What it needs | Claude | Gemini (untested) | OpenAI (untested) |
|---|---|---|---|---|
| Orchestrator: intake, skeleton, routing, reading summaries | follows a long skill to the letter, keeps state across many files | Opus 5.5; Sonnet 5.5 has run it | Gemini 4 Carbon | GPT-6.2 Astra |
| Narrative and slide briefs | reasoning over the sources, a voice, the swap test | Opus 5.5; Sonnet 5.5 for a status update | Gemini 4 Neon | GPT-6.2 Astra |
| Art direction | one visual system for the deck and a concept per slide, from the outline and the templates seen as pictures; the measured case was run on Opus | Opus 5.5 | Gemini 4 Carbon | GPT-6.2 Astra |
| Text and card slides from a template | copies, edits in place, obeys the checks | Haiku 5.5 for text only or one big number, Sonnet 5.5 for dense slides and tables | Gemini 3.5 Flash-Lite, else Gemini 4 Hydrogen | GPT-6 Luna, else GPT-6.2 Sol |
| Data slides and marked charts | every figure kept exactly, chart parts marked correctly | Sonnet 5.5 | Gemini 4 Hydrogen | GPT-6.2 Sol |
| Bespoke SVG diagrams | spatial reasoning: geometry, connectors that miss the words | Opus 5.5; Fable 5.2 for a hero diagram that fails twice | Gemini 4 Carbon | GPT-6.2 Astra |
| Brand audit | runs `qa.py`, a few judgment rows | Haiku 5.5 | Gemini 3.5 Flash-Lite | GPT-6 Luna |
| Design crit | the brief, the plan and the slide's code against ten frameworks and the ambition row | Sonnet 5.5: measured equal to Opus on every slide in five runs ([tiering](imprimatur/skills/imprimatur/evals/stage-critic/experiments/2026-12-20-tiering/README.md)) | Gemini 4 Neon | GPT-6.1 Terra |
| Blind crit | vision only, reading a slide cold, holding the ambition bar | Opus 5.5: Sonnet catches the same defects but passes template-filled slides Opus rejects (same measurement) | Gemini 4 Carbon | GPT-6.2 Astra |
| Auto motion plan | nothing: a script plans it from the slide and its labels | no model | no model | no model |
| Directed scenes | spatial and timing reasoning from a scene graph | Opus 5.5 or Fable 5.2 | Gemini 4 Carbon | GPT-6.2 Astra |
| Motion crit | vision on frozen frames, a fixed rubric | Opus 5.5 | Gemini 4 Carbon | GPT-6.2 Astra |
| Review-round edits | small, exact changes | Sonnet 5.5; Haiku 5.5 for text-only fixes | Gemini 4 Hydrogen | GPT-6.2 Sol |
| Exports | runs scripts, reads a checklist | Haiku 5.5 | Gemini 3.5 Flash-Lite | GPT-6 Luna |

The default is the strongest model for everything. The mix we recommend is the opt-in one below: Opus for the session, the story, the drawings, the motion and the blind critics; Sonnet for charts, tables, dense slides and design crit; Haiku for plain text slides, the audit and the exports. The cheapest mix that still clears the gates is Sonnet for the session, the narrative and the critics (a softer blind crit), Haiku everywhere else, with no bespoke diagrams and auto motion only. Clearing the gates is not the same as a good deck: the checks catch what a rule can name, so a cheap model's slides fail on dullness, not on contrast. The gates do tell you when a model is out of its depth. A designer that cannot get its chunk green is not allowed to stop, and a slide that comes back from a second revision round still failing is the signal to move that chunk up a tier.

**Choosing the models.** In Claude Code the pipeline asks once at intake which models should build the deck:

- **Opus everywhere**, the default, also when you don't answer: `imprimatur next --deck-dir D --set-models strongest`.
- **The recommended mix** above: `--set-models mix`. One ten-slide run cost $22.68 against $24.01 with Opus everywhere, about 6 % less, and a gap that small could be chance.
- **Your own pick**, by kind of work: `--set-models custom --model motion=sonnet --model simple-slides=opus`. The kinds are `story`, `simple-slides`, `dense-slides`, `drawn-slides`, `motion`, `critics` and `audit-export`; what you don't name stays as recommended. Other combinations are not measured. We would keep the critics and motion as recommended, but nothing stops you.

The choice covers the standard and the fast flow. The daily flow does not ask: it draws on the strongest model, and `imprimatur daily --model M` names another. With the mix or your own pick, a script sorts each slide from the locked plan and says why, taking the harder kind when unsure, and `imprimatur next` prints the model for each agent it starts. A slide whose fix round fails, or whose designer cannot get its checks green, moves up one model; one already on Opus has nowhere to go. `imprimatur models --deck-dir D` lists the kinds of work with their models, marks your picks, and shows the model every role really ran on, so a choice that did not apply is visible. The session that runs the pipeline keeps the model set in your app. In the other agents every role runs as before.

With Opus everywhere (or in another agent), every agent ships with `model: inherit`, so the whole run uses the session's model until you set `model:` in an agent's frontmatter. Two other vendors' models have run it, in the agents above: GPT-6.2 Sol in Codex, and Gemini 3.8 Flash as oh-my-pi's subagents. The checks are Python scripts that do not care which model called them, and since 1.10.0 the engine enforces the gates in every agent. The comparison holds the request, the pack and the sources fixed, runs each mix end to end, and scores it with the pipeline's own instruments: the gates passed, `qa.py` and harness findings, the blind critic's readings against the brief, the critics' scores, revision rounds, designer refusals and interventions, with time, tokens and cost beside them. What it cannot tell is taste: a mix that clears every gate can still make a dull deck.

**Measure a mix and propose what you find.** We would like numbers from other models and providers than ours. Prepare and launch the runs as `imprimatur/conformance/MODEL-COMPARISON.md` describes (the mixes, their models and prices are in `model-comparison.json`: add yours), then run `python3 imprimatur/conformance/compare.py collect --root <run folder>`, which writes the tables into the run folder. Open a pull request that changes the table above, with those tables in its description.

## What the checks catch

| Check | Runs | Catches |
|---|---|---|
| `validate.py` | on every write, no browser | tokens outside the pack, a missing `data-template`, font sizes under the floor, weights the brand does not use, a footer without the required text, a hex the palette does not sanction |
| `check_contrast.py` | render, Chromium | WCAG AA on every text node, background read from the paint stack under the first word, filled SVG shapes included, not only from ancestors |
| `check_gradient.py` | render | sampled contrast for text over gradients and photos |
| `check_overflow.py` | render | anything leaving the canvas, anything sitting on top of anything else |
| `check_logo.py` | render | logo present, sized and placed as the pack says |
| `check_diagram.py` | render | text leaving its box, a connector visible through a word, an arrow tip buried or short of its node, connector contrast under 3:1, accent stripes the pack bans, one short card in a row |
| `check_cobrand.py` | render, co-branded decks | the client mark sized against the pack logo it pairs with, and sitting where the lockup rule says |
| `check_copy.py` | on every write and at export | banned and stock phrases, placeholders, vague referents, unmeasured claims, rhetorical devices over the deck's budget |
| `check_joins.py` | whole-deck run, motion decks | an element two neighbouring slides hand on (`data-join`) or carry across the cut (`data-carry`) that is marked on one of them only |
| `check_text_layout.py` | render | a paragraph ending on one word, a heading with a one-word last line, a flat type ramp |
| `check_hero.py` | render | a hero image over its byte budget, a headline outside its text-safe area or without contrast under the glyphs |
| `check_motion.py` | render, motion decks | the animated end state against the static slide, a stale spec, a plan over its budgets (hero gestures, counters, steps, one axis per slide) |
| `check_gestures.py` | release; `--deck` for one deck | the gesture catalogue against the runtime, a deck's use against its budgets |
| `motion_harness.py` | §7b, motion decks | every element every 50 ms against the resting slide; `--cuts` and `--steps` measure the cuts and the presenter steps, `--determinism` a timeline that differs between seeks; the parts of a drawing faded in as one, landed all at once or painted against reading order |
| `check_paint.py` | render | a paint reference that does not resolve |
| `ambition_score.py` | `check deck`, once the deck has its art direction | a slide that is its template with the words changed: its own drawing's share of the ink, how much of its DOM is the template's, and for a text slide whether it has a visual device; more than a third of such slides fails the deck |
| `plan_check.py` | before any designer runs | the locked design plan against the variance dial (no deck of identical bullet cards), a deck with no idea, anchor or swap test, a run of slides on one surface |
| `fast_contract.py` | fast and daily flow, before anyone draws | a title that is not the approved one, approved words that went missing or were reworded, a figure no source has, an element two slides share written on one of them only |
| `blind_crit.py` | before the blind critic runs | renders that are blank, duplicated, stale or the wrong size; it also derives the blind verdict by rule |
| `fact_record.py` | review round, export | a title, figure or name lost or changed without its own reason |
| `verify_offline_deck.py` · `verify_html_export.py` | after assembly, after HTML export | a request leaving the folder or the file, a console error, a slide that differs from its original, a cut or a step that does not play |
| `check_engine_clean.py` | release | any brand value that leaked into engine code |
| `check_client_names.py` | release | a client name in text the public snapshot would ship |

Distances scale with the canvas. Screen-reader-only text is skipped. Every check prints the pack it judged by. An owner can waive a finding in `waivers.json`, one finding at a time with a reason, at most five per deck; floor checks such as overflow, the logo and the motion end state cannot be waived.

## Layout

```
imprimatur/                      the engine (MIT)
├── skills/imprimatur/           the orchestrator: intake to export
├── skills/deck-review/          click-to-comment harness, refine loop, foreign-deck mode
├── skills/design-system-forge/  brand deck or PDF → pack
├── skills/pdf-export/           Playwright element screenshots → PDF
├── skills/pptx-export/          HTML → JSON IR → python-pptx, native shapes
├── skills/html-export/          the whole deck, motion included, as one offline .html
├── skills/svg-reconstruct/      parametric geometry for every bespoke SVG
├── pipeline.json                one manifest: roles, steps, gates, skills, hook bindings
├── roles/                       the briefs: source-extract, deck-narrative, deck-designer,
│                                brand-audit, design-crit, blind-crit, motion-director, motion-crit,
│                                art-director; for the fast flow deck-contract, slide-builder,
│                                slide-crit
├── adapters/                    per agent: how roles, tools and hooks map onto it (Claude Code,
│                                Codex, oh-my-pi, Pi, Hermes Agent)
├── agents/                      generated from roles/ by the adapter (with hooks/hooks.json)
├── .codex-plugin/, .omp-plugin/ Codex's and oh-my-pi's manifests, with the MCP server (doctor, next, check, run)
├── package.json                 the Pi / oh-my-pi package: the skills and one extension
├── hooks/                       the early checks, with their tests
├── scripts/                     the checks, the choreographer, the motion runtime and harness,
│                                assembly, release, doctor; fast_deck.py and quick/ build the fast
│                                and the daily flow
├── bin/imprimatur               doctor (is this install ready), next (the step that is due),
│                                run (a step's commands), check (a gate), blind, export,
│                                and one command per script the orchestrator uses
└── design-system/               the default pack: the ACME pack
packs/                           Game Studio and Minimalist
docs/readme/                     the images above and the scripts that render them
```

## Verify

```bash
imprimatur/scripts/validate_all.sh          # everything
imprimatur/scripts/validate_all.sh --fast   # no browser stages
```

Skill structure, the brand firewall, WCAG contrast, canvas bounds, every hook's tests, the export unit tests, the pack acceptance test, the export-gate smoke test. It is green against any of the three packs.

To compare finished decks before and after a change, `python3 imprimatur/scripts/deck_scorecard.py <deck> [<deck> …]` prints one row per deck: slides that tell their point, holds of at least 0.3 s, joined cuts, bare-template slides, blind-crit rounds, open owner comments and the tokens `compare.py collect --record` wrote. `--times` adds how long the checks take with every cache off; `--history runs.json --md table.md` appends the run and rewrites the table of every run, oldest first.

The images in this file are derived, not drawn: `docs/readme/build_visuals.py` renders them from the packs, `docs/readme/build_pipeline_svg.py` draws the diagram. Re-run both after a template changes.

## Changelog

One line per change in [imprimatur/CHANGELOG.md](imprimatur/CHANGELOG.md). Releases before 1.6.1 are in the git log.

## Licence

MIT, in full: the engine and every pack in this repository (`imprimatur/design-system/` and
everything under `packs/`) alike. See [LICENSE.md](LICENSE.md). If you swap in your own brand
pack, that pack carries whatever terms its owner sets; the engine's licence never changes.
