---
name: design-system-forge
description: |
  Forges a client's brand into a working design-system pack (design-system.json, Tailwind
  tokens, slide-base.html, seed templates, an off-brand fixture), every token backed by
  evidence from a brand deck (.pptx/.potx), a guidelines PDF, the brand's live site or a
  DESIGN.md, never guessed. Use when someone wants decks in a client's own look or asks what a
  brand file really declares: "here's their master template, what are their real colours",
  "onboard this client into the deck pipeline", "pull the palette out of this pptx". Also
  amends a pack already on disk: re-theme it, migrate its type scale, fix an inaccessible
  token, toggle a rule, audit it for drift.
license: MIT for the pipeline logic; the design-system pack it drives carries its own terms — see LICENSE.md
metadata:
  author: Roman Iuferev
---

# Design System Forge

You turn a brand artefact into a **pack**: a self-contained folder of tokens and rules that a
deck pipeline reads to produce on-brand output. The pack is a contract, not a mood board —
downstream engines ask it for `roles.primary` or `typography.allowedWeights` and expect a real
answer.

The bar for "done" is unusual and worth stating up front:

> **A pack must be able to REJECT off-brand work, not just produce on-brand work.**

A folder of pretty colours isn't a design system. A design system knows what violates it. That
is why every pack ships its own off-brand regression fixture, and why the acceptance test is
*templates pass, fixture fails*.

## The one rule that matters most

**Never mint a token without evidence.** Every colour, size, weight and gradient in the pack
must trace back to something actually observed in the source file, with a count and an area
weight. The probe script records this for you; the pack keeps it.

This is not bureaucracy. Brand decks are full of near-duplicates — antialiasing, JPEG artefacts,
a rectangle someone nudged to `#0048FE` by hand. Sampling naively yields hundreds of "brand
colours", and a pack built from those is worse than no pack: it launders noise into a contract
that then vouches for the noise. When you cannot find evidence for a value you think should
exist, say so and leave it out rather than inventing a plausible one.

## Workflow

### 1 · Probe the source

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/probe_brand.py" "<brand deck>.pptx" --out evidence.json
python3 "{PLUGIN}/skills/design-system-forge/scripts/probe_brand.py" "<guidelines>.pdf" --out evidence.json --raster
```

The probe dispatches on file type and writes one `evidence.json`: observed colours with area
weights and where they were seen, observed type sizes with their fonts and sample strings,
font families by frequency, and any gradients it can read.

A `.pptx` is the good case and you should say so: it carries a **declared** theme
(`ppt/theme/theme1.xml` — twelve named colours and a major/minor font pair) that the brand's own
designer wrote. That is ground truth, not inference. A PDF has none of it, so everything is
inferred from what the pages happen to contain, and your confidence should be visibly lower.

Two more sources, both writing the same `evidence.json` shape:

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/probe_site.py" https://brand.example/ https://brand.example/product --out evidence.json
python3 "{PLUGIN}/skills/design-system-forge/scripts/probe_brand.py" DESIGN.md --out evidence.json
```

The **site probe** reads computed styles in Chromium: colours by role (text, background,
border, accent), type triples, the web fonts that actually loaded, `:root` custom properties,
spacing / radii / shadows / gradients, and the anchor elements (primary button, headings,
body). It lists what a website cannot give a slide system — logo usage rules, a slide grid,
type floors at slide size, chart colours — as `missing`, on every run. Those become known
gaps, never guesses. A **DESIGN.md** (front matter: colors, typography, rounded, spacing) is a
third party's description of a brand: every value in it comes out `inferred` and unverified.

Every value carries an **evidence tag**: `confirmed` (a declared theme or a computed style),
`observed` (seen in rendered output, declared nowhere), `inferred` (no direct observation).
Never upgrade a tag without new evidence.

**A logo is never synthesised.** Not drawn, traced, typed as a wordmark or cut from a
screenshot: it comes as the brand's own file, or the pack ships without one and says so.

Read `references/extraction.md` for what each path can and cannot see, and for the traps
(theme-referenced vs literal colours, `potx` masters, PDFs that are one big flattened image).

### 2 · Read the evidence like a designer, not a histogram

Open `evidence.json` and look at the ranked colours before deciding anything. You are looking
for the shape of a system:

- A **structural** colour appears across many pages in large areas (backgrounds, bars, headers).
- An **accent** appears often but small (links, key numbers, one word in a headline).
- A **decorative** colour appears on one or two pages, usually large and unrepeated.
- **Noise** appears once, tiny, and within a hair of a colour you already have.

The same logic applies to type: real ramp steps recur across pages. A size seen twice on one
page is a one-off, not a step.

Say what you concluded in one line, with numbers, before you build anything — *"structural set
is #3F7FD1 (18% of inked area, 22 pages), #1A1A1A (text, 40 pages), #F5F5F5 (surface, 12 pages);
dropping 31 colours below 0.5% as noise."* That sentence is what a human can actually check.

### 3 · Map clusters onto roles — the judgment step

This is the part a script cannot do. The engine asks for semantic **roles**; only the pack knows
which of the brand's colours fills each one. Assign at minimum `primary`, `ink`, `body`, `muted`,
`rule`, `surface`, and an ordered `viz` list for charts.

Two things to get right:

- **`muted` must stay legible.** Pick it against the surface it will sit on and check contrast —
  a brand's "light grey" is very often below 4.5:1 and cannot carry body text. If the brand has
  no legible muted, darken theirs and record that you did, with the ratio. Shipping an
  inaccessible token is a real harm to every deck built afterwards.
- **`viz` order is a decision, not a copy of the palette.** Adjacent series must be
  distinguishable; put the two most separable hues first.

### 4 · Emit the pack

Write your judgment calls into a `decisions.json` first — the id, name, tokens, the role
map, type scale, gradients and which rules apply, and a `prose` block: the pack's character,
three to six **named rules** (each with its reason, what enforces it, and the `evidence` in
the source that shows it, with its tag), paired do's and don'ts, and known gaps. Draft them
from the evidence only — *"accent appears on 2 of 41 pages, only on the active tab"* is a
rule's evidence; the brand's name, reputation or what you remember of it is not. A rule
you cannot point at evidence for is a gap, not a rule. When a value is your derivation (a
darkened `muted`), say so in `decisions.json` → `evidence` so it is tagged `inferred`. `references/pack-contract.md` documents
every field, and carries a complete worked example that is exercised in `evals/`, so it
cannot drift from what the tool accepts. Then:

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/emit_pack.py" \
    --evidence evidence.json --decisions decisions.json --out "<packs>/<client>/"
```

`--decisions` is required; `--evidence` is what ties each value back to something observed.
For a pack that was **designed rather than extracted** — a neutral starter, or one typed
from a written brand spec — use `--authored` instead of `--evidence`, so `PROVENANCE.md`
records that honestly instead of implying evidence that does not exist. Add `--force` to
overwrite an existing pack directory.

It writes the skeleton from `assets/skeleton/` filled with your decisions:
`design-system.json`, `tailwind.config.js`, `slide-base.html`, six seed templates,
`off-brand-fixture.html`, the pack's own `SKILL.md`, and `PROVENANCE.md`. Turn a rule
**off** when the brand genuinely has no such constraint, rather than inventing data to
satisfy it — `references/pack-contract.md` lists what data each of the 18 rules needs.

Set `licensing.assetsRedistributable` honestly. Client fonts and logos are almost never
redistributable, and the pack is the natural place to say so.

The emitted manifest carries a `motion` block (contract 1.1 — how the brand *moves*: entrance
budget, transition, and which classes are eyebrows / numbers so the engine's choreographer
can read a slide). It is a derived default unless the brand states a motion language — if the
guidelines have one (durations, easing, "no bouncing"), put it in `decisions.json` →
`motion`; if the brand must never animate, `"motion": false`. `references/pack-contract.md`
§ Motion has the fields.

**Cover depth (optional, owner approved).** When the owner wants the cover to breathe, split
the approved cover still into depth layers and paste the stack into the cover and closing
templates, then set `motion.coverDepth: true` (`references/pack-contract.md` § Cover depth
layers — the weight is real: 0.2–0.6 MB per slide for two layers):

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/depth_layers.py" "<cover-still>" --out "<packs>/<client>/depth/" [--mask mask.png]
```

It must print `EXACT`; it refuses a split that does not recompose the still or is over its
byte cap.

Then measure each template's surface (light / tint / dark / accent) so plans can be checked
for surface rhythm, and set `surfaceRhythm.maxRun` (for example `{"dark": 1}` when dark
grounds are punctuation):

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/surface_map.py" --pack "<packs>/<client>/" --write
```

### 5 · Verify — the acceptance test

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/verify_pack.py" \
    --pack "<packs>/<client>/" --orchestrator "{PLUGIN}"
```

**Pass `--orchestrator` explicitly.** Without it the script searches for any installed
`validate.py` and picks one, which on a machine with more than one deck pipeline installed
means the pack gets verified against the wrong engine and still prints ACCEPTED. It now
refuses when the choice is ambiguous, but naming the engine is better than relying on that.

This checks the pack against the contract on its own, then runs that engine's `validate.py`
— the real thing the pack will face in production. Two results must both hold:

- the pack's own seed templates **pass**
- `off-brand-fixture.html` **fails**, and fails on the rules it was built to trip

A fixture that passes means the pack cannot defend itself; go back and find out which rule is
toothless. Report both outcomes with the actual counts. Then run `audit_pack.py --pack <pack>`
once: it checks the pack against itself (inline configs vs `tailwind.config.js`, token-name
collisions, raw hexes and sizes outside the token system) — the drift check that `verify_pack.py`
does not do. Never report a pack as done on the
strength of the templates alone — that is exactly the half-measure this skill exists to prevent.

Rules prove the pack can reject; they do not prove it resembles the source. For every seed
template the source has a model for, run the fidelity report (a `.pptx` exported to PDF first):

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/fidelity_diff.py" \
    --pairs pairs.json --out "<packs>/<client>/forge/fidelity/"   # [{"source": "deck.pdf#4", "candidate": "templates/03-two-column.html", "label": "two-column"}]
```

It reports per region (match / drift / missing, with structure, colour and alignment numbers)
and a numbered "differs from source" table; give every row a reason in the ledger (accepted)
or fix it. It is a report, not a gate: thresholds are calibrated on the public packs only.

## What to hand back

State plainly, in this order: where the pack is, what the probe found (counts, not adjectives),
which judgment calls you made and why, the evidence-tag count (*"9 confirmed, 3 observed, 4
inferred"*) and which inferred values matter, what you could not determine from the source (the
known gaps), the verification result, and the fidelity rows still open. The unknowns matter as much as the findings — a pack whose gaps are named
can be finished by a human in ten minutes; one whose gaps are papered over gets discovered three
decks later.

## When the source is thin

Brand artefacts are often worse than they look: a 6-page teaser with two colours, a PDF that is
a single flattened export, a deck that inherited half its styling from a template nobody has.
Say so early and offer the honest options — forge a partial pack and mark the gaps, ask for a
better source (a `.potx`, the brand guidelines, a link to their site), or supplement from the
brand's live site with `probe_site.py` — its colours and type are confirmed computed styles,
but it never supplies logo rules, a slide grid, slide type floors or chart colours. Do not quietly pad a thin pack with defaults; a pack that claims more than it
knows will be trusted, and that is worse than an obviously incomplete one.

## Amending an existing pack

Most of a pack's life happens after it is forged. Tokens get corrected, a scale turns out too
small, a brand refreshes one colour, a new rule needs to bite. This is a different job from
forging: there is no fresh artefact to probe, evidence already lives in the pack itself
(`PROVENANCE.md`, the manifest, the templates as-shipped), and the risk is no longer "wrong
guess" but **drift** — the canonical files say one thing and some of the pack's own consumers
quietly say another.

The same rule from the top of this document still governs: *never mint a token without
evidence.* Here "evidence" usually means the pack's own history (what `PROVENANCE.md` already
says, what `design-system.json.version` implies) rather than a probe, but the discipline is
identical — say what changed and why, in one line with numbers, before touching files.

### 0 · Establish a baseline

Before changing anything, run both checks against the pack as it stands:

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/verify_pack.py" --pack "<pack>/" --orchestrator "{PLUGIN}"
python3 "{PLUGIN}/skills/design-system-forge/scripts/audit_pack.py" --pack "<pack>/"
```

`verify_pack.py` tells you whether the pack currently meets its own contract.
`audit_pack.py` tells you whether the pack is internally consistent: whether
every template's inline config still matches `tailwind.config.js`, whether any token name
collides across Tailwind categories, whether raw hex values or undersized text have crept into
templates outside the token system. **Run this before you start, not just after** — a pack can
carry pre-existing drift that has nothing to do with your change, and attributing it to your
edit wastes time on both ends.

### 1 · Name the change and its evidence

Say in one line what is changing and why, exactly as the forge workflow does for a fresh probe:
*"raising `muted` from #9A9A9A to #6A6A6A — the shipped value is 2.8:1 on the surface token and
fails AA; darkened until 4.6:1"*, or *"adding a `deep` role for gradient chrome — the brand
refresh deck (`2026-refresh.pptx`) declares one new theme colour, `#0C1E3A`, used on 9 of 14
slides."* If the change is a pure design decision with no new source (a scale bump because
reviewers keep saying slides look sparse, a rule toggle because a brand constraint turned out
not to exist) — say that plainly too. It is still a decision worth a sentence, not silence.

Read `references/amendment-patterns.md` before editing anything nontrivial. It generalises the
recurring ways an HTML pack like this one breaks under a change that looks correct in isolation
— token names colliding across Tailwind categories, a token-only fix that never reaches the
templates that hardcode the old value, flexbox and SVG traps that turn a passing mechanical
check into a slide that still looks wrong. Most costly amendment mistakes are on that list
already; five minutes there is cheaper than finding out from a client review.

### 2 · Change the canonical files first

`design-system.json` and `tailwind.config.js` are the source of truth; `slide-base.html`'s
inline config is a copy of the latter. Change these three before touching a single template.
This ordering exists because of a specific, measured failure mode: a scale can be raised in the
tokens while every template keeps its own hardcoded `text-[Npx]`, so the config technically
says the right thing and nothing downstream changes — see the "token-only change" section of
`references/amendment-patterns.md` for the full story and how large that gap got in practice.

If you are editing the inline `tailwind.config = {…}` block inside an HTML file by hand (rather
than regenerating it), do not anchor a regex replacement on a specific brace pattern —
indentation varies between files and a mismatched anchor deletes the wrong closing brace
silently, taking a whole sibling block with it. Match braces properly, or edit through a real
parse of the block, and diff the `{`/`}` counts before and after as a cheap sanity check.

### 3 · Propagate to every consumer

A pack's consumers are not only `templates/*.html`. Anything a deck designer is told to copy
verbatim from — `charts/`, `snippets/`, worked examples in `references/templates/` — carries the
same tokens and rots the same way if skipped, and usually rots *silently* because nothing
outside `templates/` is gated by default. Grep the whole pack for the old value, not just the
directory you meant to change:

```bash
grep -rn "9A9A9A" "<pack>/" --include='*.html' --include='*.js'
```

Then re-run `audit_pack.py` (§0) — it exists specifically to catch a consumer you forgot, by
comparing every file's inline config and literal hex/size usage against the canonical files
rather than trusting that you found them all by eye.

### 4 · Re-verify, measured not eyeballed

```bash
python3 "{PLUGIN}/skills/design-system-forge/scripts/audit_pack.py" --pack "<pack>/"
python3 "{PLUGIN}/skills/design-system-forge/scripts/verify_pack.py" --pack "<pack>/" --orchestrator "{PLUGIN}"
```

`audit_pack.py` should come back clean (or only flag pre-existing drift you are not touching).
`verify_pack.py` must still show templates passing and the fixture failing — an amendment that
weakens a rule until the fixture stops tripping it is a regression even though nothing
"failed." If the change touches geometry (a type-scale raise, a spacing token, anything that
moves text), render before and after and measure the difference — text-box positions, computed
font sizes, pixel deltas — rather than asking whether it "looks right." A scale raise that only
changes tokens can pass every mechanical gate and still leave the majority of templates
visually untouched; the only way to know is to measure what actually rendered.

### 5 · Record the decision

Update `PROVENANCE.md` with the same evidence-and-reasoning line from step 1, bump
`design-system.json`'s `version`, and if the pack keeps a running log of cross-cutting fixes
(a `known-issues.md` or similar), add an entry there when the change fixes something that could
recur — a token collision, a silent-paint trap, a contrast failure. That file is what stops the
next person (including a future you) from rediscovering the same bug by hand. State plainly, as
in forging: where the pack is, what changed, what evidence backed it, and the verify/audit
result — never report an amendment done on the strength of the edit alone.
