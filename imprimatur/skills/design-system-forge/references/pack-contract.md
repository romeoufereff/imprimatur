# The pack contract

What a design-system pack must contain, and the `decisions.json` you write to produce one.

- [What "standalone" means](#what-standalone-means)
- [decisions.json](#decisionsjson)
- [Rules → the data each one needs](#rules--the-data-each-one-needs)
- [Roles](#roles)
- [Prose layer](#prose-layer-optional--prose) · [Surface rhythm](#surface-rhythm-optional--surfacerhythm) · [Evidence tags](#evidence-tags--evidence)

## What "standalone" means

This skill does not import a deck orchestrator, and a pack it produces is a plain folder — no
engine code inside it. The contract below is written out here so the forge works with nothing
else installed.

When an orchestrator *is* installed, `verify_pack.py` finds its `validate.py` and runs the pack
through it via the `DECK_DESIGN_SYSTEM` environment variable. That is the real test, because it
uses the engine the pack will actually face. Treat a contract-only result as provisional: the
pack is structurally sound but nothing has yet confirmed it can reject anything.

## decisions.json

Your judgment, in machine-readable form. `emit_pack.py` does not fill gaps — an absent field
produces an absent field, visibly, rather than a default nobody notices.

```json
{
  "id": "northwind",
  "name": "Northwind Design System",
  "version": "1.0",
  "canvas": { "width": 1920, "height": 1080 },

  "tokens": {
    "prefix": "nw",
    "colors": {
      "blue":    "#0B5FFF",
      "teal":    "#0E7C7B",
      "purple":  "#6B3FA0",
      "ink":     "#14161A",
      "body":    "#3A3E45",
      "muted":   "#6B7079",
      "rule":    "#D5D9E0",
      "tint":    "#EEF3FF",
      "surface": "#F6F7F9"
    }
  },

  "roles": {
    "primary": "blue", "accent": "purple",
    "ink": "ink", "body": "body", "muted": "muted",
    "rule": "rule", "tint": "tint", "surface": "surface",
    "viz": ["blue", "teal", "purple"]
  },

  "typography": {
    "familyLabel": "Source Sans 3",
    "familyMarker": "Source Sans",
    "familyRequiredPattern": "Source Sans",
    "fontUtilityClass": "font-nw",
    "stack": ["Source Sans 3", "system-ui", "sans-serif"],
    "allowedWeights": [300, 400, 700],
    "minFontSizePx": 14
  },

  "typeScale": {
    "display": { "size": "88px", "lineHeight": "1.05", "fontWeight": "300" },
    "title":   { "size": "40px", "lineHeight": "1.1",  "fontWeight": "700" },
    "body":    { "size": "20px", "lineHeight": "1.5",  "fontWeight": "400" }
  },

  "gradients":       { "brand": "linear-gradient(60deg, #0B5FFF 0%, #6B3FA0 100%)" },
  "gradientMarkers": ["#0B5FFF", "#6B3FA0"],
  "tracking":        { "eyebrow": "0.22em" },
  "radii":           { "sm": "8px", "pill": "9999px" },
  "footer":          { "requiredText": "Client Confidential", "label": "Client Confidential." },
  "rules":           { "checkFontUrlsResolve": false },
  "licensing":       { "assetsRedistributable": false, "note": "…" }
}
```

**Every role must name a token that `tokens.colors` actually declares.** `emit_pack.py`
refuses otherwise — `roles point at tokens that do not exist: [...]` — because a role
pointing at nothing is how a pack ends up silently painting in engine defaults. The example
above is exercised in `evals/`, so it cannot drift from what the tool accepts.

`gradientMarkers` are the hexes that identify a string as an *attempted* brand gradient, so a
near-miss can be reported as a near-miss rather than as an unknown gradient. Pick the stops a
designer would recognise — usually the first and last.

Optional passthrough blocks (`svg`, `pptx`, `charts`, `iconPolicy`, `editor`, `exemptions`,
`ruleNotes`, `surfaceRhythm`) are copied verbatim if present. `prose` is passed through with
derived known gaps merged in, and `evidence` claims are checked against the probe (see
[Evidence tags](#evidence-tags--evidence)). Add them when the consuming engine has features
that need brand values — a parametric SVG builder, a PPTX exporter that resolves fonts by full
name per weight, a review editor's properties panel.

## Rules → the data each one needs

`rules` is a set of toggles for mechanical checks. **Turn a rule off when the brand genuinely
has no such constraint** — that is an honest statement about the brand. Never leave a rule on
and invent data to satisfy it; the pack then enforces a fiction.

| rule | needs |
|---|---|
| `requireSlideCanvas` | `canvas.width/height` |
| `requireInlineTailwindConfig` | the config block inside `slide-base.html` |
| `requireCanonicalScaler` | the scaler script in `slide-base.html` |
| `requireDataTemplate` | every template carries `data-template` |
| `requireFooterText` | `footer.requiredText` |
| `requireFontMarker` / `banOffBrandFontFamilies` | `typography.familyMarker`, `familyRequiredPattern` |
| `enforceFontSizeFloor` | `typography.minFontSizePx` |
| `banOffScaleFontWeights` | `typography.allowedWeights` |
| `enforceTokenValues` | tokens in `tailwind.config.js` |
| `enforcePaletteCensus` | `palette.censusSources` |
| `enforceGradientCanon` | `gradients.canonical`, `gradients.brandHexMarkers` |
| `banTailwindDefaultPalette`, `banEmoji`, `banStructuralShadows`, `banLeftAccentBars` | nothing — pure bans |
| `banElementCollisions` | `collisionTolerancePx` |
| `enforceDiagramVocabulary` | the optional `diagram` block (below); roles `primary`, `muted`, `accent`, `tint` by default |
| `checkFontUrlsResolve` | a `fonts/` directory with the files — leave **off** unless you ship fonts |

A caution about the palette census: it validates a slide's hexes against the union of the
pack's own files, so it is self-referential. It catches a slide that drifts from the pack; it
cannot catch a pack whose tokens were wrong to begin with. That is what `PROVENANCE.md` is for.

## Roles

Engines ask for a role, never a token name — that indirection is what lets shared code stay
brand-blind. Fill at least `primary`, `ink`, `body`, `muted`, `rule`, `surface`, plus `viz`.

Two judgment calls worth care:

**`muted` must be legible.** It carries eyebrows, captions and sub-labels. Check it against the
surface it will sit on; below 4.5:1 it cannot hold body text. Brands very often have no legible
muted — darken theirs, record the ratio and the fact that you derived it, and consider keeping
the brand's own value as `muted-soft` for decorative use at large sizes. Shipping an
inaccessible token harms every deck built afterwards, silently.

**`viz` order is a decision.** Adjacent series must be distinguishable; lead with the two most
separable hues rather than copying palette order.

## Motion (optional — contract 1.1, deck-motion)

```json
"motion": {
  "enabled": true,
  "entranceBudgetMs": 1600, "staggerCapMs": 500, "distancePx": 24,
  "durationMs": {"fast": 300, "base": 450, "slow": 700},
  "personality": "corporate", "easing": {"transition": "power2.inOut"},
  "allowedEffects": ["fade", "fade-up", "fade-left", "grow-y", "grow-x", "draw", "count-up", "pop"],
  "transition": {"type": "crossfade", "durationMs": 450},
  "gsapUrl": "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js",
  "roleSelectors": {"eyebrow": [".text-<prefix>-eyebrow"], "title": ["h1"], "subtitle": ["h1 + p", "h2"],
                    "kpi": [".text-<prefix>-metric", ".text-<prefix>-stat"],
                    "bar": ["svg rect[data-chart-bar]"], "arc": ["svg circle[stroke-dasharray]"],
                    "connector": ["svg path[marker-end]"], "chartBlock": ["#chart", "[data-chart]"],
                    "never": ["svg[role='img']", "[data-client-logo]", "[data-decor-bleed]", ".bottom-chrome"]},
  "roleEffects": {"eyebrow": "fade", "title": "fade-up", "card": "fade-up", "list-item": "fade-left",
                  "kpi": "count-up", "bar": "grow-y", "arc": "draw", "connector": "draw", "emphasis": "pop"},
  "templateOverrides": {"01-cover": {"budgetMs": 2200, "transition_in": "none"}},
  "qa": {"maxMae": 0.0, "maxInlineBytes": 4096}
}
```

How the brand *moves*. The engine's `choreograph.py` (orchestrator §7b) reads a finished
slide, classifies regions with `roleSelectors` — the only brand knowledge in the block; the
engine never guesses which class is an eyebrow — and emits one paused GSAP timeline per slide
within `entranceBudgetMs`; the deck viewer plays `transition` between slides. `never` must
cover the logo, the footer strip and decorative washes. The runtime is a no-op under
Playwright, so the block changes nothing for PDF/PPTX; `qa.py` fails any slide whose animated
end state is not pixel-identical to the static one (`qa.maxMae`).

`emit_pack.py` writes a calm default derived from the prefix and type-scale names; put a
`"motion"` object in decisions.json to state the brand's own language, or `"motion": false`
to ship a pack that cannot animate (then the pipeline never asks the motion question).
Absent the block the engine behaves exactly as before 1.5.0.

## Structural declarations (optional, read by the engine when present)

- **`templateRoles`** — `{"breather": [stems], "cover": [stems], "closing": [stems]}`.
  `plan_check.py` uses `breather` for the VARIANCE dial's cadence rule (without it the
  engine guesses from filenames) and `pack_brief.py` tags the templates so the planner
  rotates between breathers instead of reusing one. `emit_pack.py` writes the archetypes'
  roles when the decisions declare none, and the generated motion block keys its
  `templateOverrides` to these stems (a cover opens on a hard cut, a section divider takes a
  short budget), never to a template the pack does not have.
- **`logo`** — `{"selector": "<css selector for the logo element>", "tolerancePx": 3}`.
  `check_logo.py` measures each slide's logo against the template named in its
  `data-template`, so only the selector is declared; heights, corners and fills come from
  the templates themselves. Without this block the check is skipped.
- **`diagram`** — the diagram vocabulary, by role, read by `check_diagram.py` (in `qa.py`):
  `{"connectorRole": "primary", "exceptionRole": "muted", "decisionRole": "accent",
  "tintRole": "tint", "maxPanelStyles": 3, "maxTintPanels": 1}` (these are the defaults;
  `tintRole` may be a list when the pack has more than one focal tint).
  Optional **`decisionMeaning`** — one line saying what the decision colour means in this
  pack (the house pack: `"a person decides — …"`). `pack_brief.py` prints it under
  `## Diagram vocabulary`, and brand-audit and design-crit judge every use of the decision
  colour against it. Leave it out and the critics fall back to the deck's own legend: the
  colour must mean that one thing on every slide. No check reads it; `verify_pack.py` and
  `audit_pack.py` accept a pack with or without it.
  The vocabulary is always measured and reported (`vocabulary` in `qa.py --json`: panel
  styles, tinted panels, solid and dashed connector colours, everything painted in the
  decision colour); it FAILs only with `rules.enforceDiagramVocabulary: true`. Turn that on
  once the pack's own diagram templates pass it — `check_diagram.py --vocabulary` with no
  arguments lists them. The geometry checks in the same script (text leaving its box,
  connectors through text, arrow tips, connector contrast, uneven card rows, and accent
  stripes — left bars and top-stripe cards — under `banLeftAccentBars`) need no declaration.
  `decisionTintRole` (default `surface-accent`) names the card fill that carries the decision
  colour, so decision cards are listed with the colour's other uses.
- **`copy`** — the copy lint's vocabulary, read by `check_copy.py` (in `qa.py`, the
  slide-write hook and the export gate). Every key is optional; the defaults are below.
  ```json
  "copy": {
    "banned":       {"add": ["omnichannel"], "allow": ["leverage"]},
    "placeholders": {"add": ["Brand Name"], "allow": ["Northwind"]},
    "stockWords":   {"add": ["north star"], "allow": ["pivotal"]},
    "budgets":      {"contrastFrame": 2, "whereMeets": 1, "twoFragmentHeading": 1, "negationRun": 1,
                     "signpost": 1, "takeaway": 1, "colonReveal": 2},
    "repeatedSentenceMinWords": 6,
    "dashDensity":  {"enabled": false, "floor": 8, "charsPerDash": 500}
  }
  ```
  `banned.add` / `allow` extend or trim the engine's buzzword list (a client whose product is
  literally "Seamless" allows it); `placeholders.add` adds stand-in strings, `allow` lets a
  stock name through — the pack's own `id` and `name` words are allowed automatically, so a
  pack called ACME may write Acme. `stockWords.add` / `allow` do the same for the softer
  vocabulary list (pivotal, testament to, at its core…), which only ever WARNs, as do vague
  referents ("a leading provider") and unmeasured claims ("significant savings" with no
  figure). Device budgets are per deck: over budget is a WARN, at 2 × budget + 1 a FAIL —
  except `signpost`, `takeaway` and `colonReveal`, which stay WARN however often they recur
  (`references/human-voice.md` in the engine: a prompt to reread, not a verdict). `dashDensity` turns on the em/en-dash WARN for a brand whose voice
  bans them. Templates are linted in template mode: placeholders and stock names are skipped
  (sample copy is a placeholder by design) and a banned phrase is a WARN for the pack owner;
  a deck slide that keeps it FAILs.
- **`textLayout`** — line breaks and the type ramp, read by `check_text_layout.py` (in
  `qa.py` through `render_checks.py`):
  `{"straggler": "warn", "unbalancedHeading": "warn", "flatTypeRamp": "warn", "minRampStep": 1.25}`
  (the defaults). Each rule is `"off"`, `"warn"` or `"fail"`; set `"fail"` once the pack's own
  templates are clean (`check_text_layout.py` with no arguments lists them).
- **`waivers`** — `{"max": 5, "minReasonChars": 20, "floor": []}` (the defaults), read by
  `waivers.py`: how many entries a deck's `waivers.json` may hold before the file itself
  FAILs, how long a reason must be, and check ids the pack adds to the engine's floor of
  checks no waiver can cover (it can add, never remove).

Absent any of these three blocks the engine uses the defaults shown; no pack needs them to
pass. `emit_pack.py` copies them from `decisions.json` when present.

## Prose layer (optional) — `prose`

Tokens say what; the prose layer says why, so a designer does not invent around a gap and a
critic can cite a rule instead of a taste. It lives in `design-system.json` (structured, so
`pack_brief.py` can fit it to the designer's budget and `verify_pack.py` / `audit_pack.py`
can check it), and `emit_pack.py` renders it into the pack's `SKILL.md`.

```json
"prose": {
  "character": "Two to four sentences: what the system reads as, and its signature moves.",
  "namedRules": [
    {"name": "Red Means Now", "rule": "out-accent marks the current item only; …",
     "why": "The signal keeps its meaning only if it is never spent on anything else.",
     "enforcedBy": ["ruleNotes.enforceTokenValues", "roles.accent"],
     "evidence": "(forged packs) what in the source shows it", "tag": "observed"}
  ],
  "dos": [{"do": "…", "dont": "…", "why": "…"}],
  "knownGaps": ["No logo or logo rules.", "No gradient is declared."],
  "elevation": [{"level": "flat", "build": "the white page", "use": "…"},
                {"level": "hairline", "build": "1 px out-rule line", "use": "…"}]
}
```

- **Named rules**: three to six, each citable by name. `enforcedBy` points at what enforces it:
  `rules.<name>` (must exist; a rule the pack turns off is a warning, since then nothing
  mechanical does), any manifest path (`roles.accent`, `typography.minFontSizePx`,
  `surfaceRhythm.maxRun` — must resolve), or `judgement` / `check:<script>` for what only a
  critic or an engine check sees. Names are unique.
- **Do's and don'ts** come in pairs with a reason; pack-specific, never generic advice.
- **Known gaps** — what the pack does not declare. The forge derives them from what the source
  lacked (a website has no logo rules, slide grid, slide type floors or chart order; a PDF
  has no readable gradients) and merges in any it wrote.
- **Elevation** (optional): named levels from flat upward. With `banStructuralShadows` on,
  no level may be built with a shadow — the ladder climbs by border, fill and tone.
- In a forged pack every named rule carries `evidence` and a `tag` (below); a rule drafted
  from the brand's name or reputation rather than from the source is not a rule.

Consumers: `pack_brief.py` prints it as `## Pack rules` within ~1.5 KB (rules, gaps,
don'ts, character, elevation — what does not fit is counted and pointed at); `pack_brief.py
--prose` prints it whole for design-crit, which cites a broken rule or don't by name.
`audit_pack.py` flags prose that names a `<prefix>-<token>` the config no longer defines.
Absent the block, the brief is byte-identical to before.

## Surface rhythm (optional) — `surfaceRhythm`

```json
"surfaceRhythm": {"modes": ["light", "dark"], "maxRun": {"dark": 1},
                  "templates": {"01-title": "light", "03-section-divider": "dark", …}}
```

Each template's surface mode — `light`, `tint`, `dark` or `accent` — and the longest run of
one mode a deck plan may hold. `plan_check.py` flags a plan that breaks it before any slide
is built; a slide on a template the map does not know (bespoke) breaks a run. Modes not in
`maxRun` are unconstrained (the breather cadence already governs long light runs). The map is
**measured, not typed**: `surface_map.py --pack <pack> --write` renders every template and
classifies its dominant colour (Lab: chroma ≥ 30 → accent, L* < 40 → dark, L* < 94 → tint,
else light); `--check` exits 1 when the declared map disagrees with the renders.
`verify_pack.py` requires the map to cover every template on disk.

## Evidence tags — `evidence`

```json
"evidence": {"colors": {"primary": {"tag": "confirmed", "source": "declared theme colour"}},
             "typeScale": {"title": {"tag": "observed", "source": "14 run(s) on 9 page(s)"}},
             "counts": {"confirmed": 7, "observed": 4, "inferred": 2}}
```

Written by `emit_pack.py` from the probe evidence — one tag per colour token and type step:
**confirmed** (read from a declared theme or a computed style), **observed** (seen in rendered
output, declared nowhere), **inferred** (no direct observation: derived, chosen, or claimed by
a third party such as a DESIGN.md). This is the old declared / inferred line with the middle
named: "declared" became confirmed, and the old "inferred" (seen, not declared) became
observed. A `decisions.json` `evidence` entry may downgrade a tag; an upgrade is refused
unless it names `newEvidence`. `verify_pack.py` checks the tags and the counts;
`audit_pack.py` flags a tag on a token the config no longer has. `emit_pack.py --authored`
tags everything inferred; a pack made before this block simply has none, and nothing
changes for it.

## Hero stills, image-filled titles, the word spotlight (optional)

Markup conventions, not manifest blocks; one optional field. A pack without them behaves as
before.

- **`heroStill.maxBytes`** (default `400000`) — the cap on one embedded still's decoded
  bytes. A title or divider template may carry ONE pre-rendered image on an element marked
  `data-hero-still` (a `background: url(data:…) center / cover` layer, or an `<img>`), with
  the headline inside an element marked `data-text-safe` — that element's box IS the declared
  text-safe rectangle. `check_hero.py` (in `qa.py`) FAILs a still that is not a `data:` URI or
  is over the cap, a still with no text-safe rectangle, a headline (h1/h2 and the slide's
  largest text) outside it, and a headline under 3:1 (4.5:1 small) against the pixels
  actually under its glyphs. An empty slot (the forge's archetype ships one) passes. Why
  400 000: no pack ships a raster today and the heaviest template is 831 KB (an inline-SVG
  map); one still at the cap is ≈ 535 KB of base64 and keeps a hero slide under it.
  PDF: rendered as shown. PPTX: the still is one picture, the text stays editable boxes.
  A deck puts its own image in the slot with `scripts/hero_still.py --deck-dir D --slide F
  --image <file>` (a `data:` URI, re-encoded under the cap when it must be).
  `render_still.py --pack P [--tone neutral] --data-uri` draws an on-brand placeholder from
  the pack's `deep`, `primary` and `accent` roles (96 × 54, ≈ 600 bytes, scaled by cover).
- **Cover depth layers** (`motion.coverDepth`, owner approved 2026-12-18) — the approved cover
  still split into 2–3 layers that drift a few pixels while the cover (and the closing slide)
  is on screen. `scripts/depth_layers.py <still> --out DIR [--layers 2|3] [--mask M.png]`
  writes them: a thin fill band (`patch`, weight 0), the middle ground (`mid`, 0.5, three
  layers only) and the foreground (`fg`, 1), each the still's size, lossless WebP with alpha 0
  or 255, so the still with its layers laid over it at offset 0 is the still pixel for pixel
  (every run proves it on the decoded files). The masks come from a luminance / edge heuristic
  (detail and height in the frame), or from the forge user's own greyscale mask (black
  background, grey middle, white foreground) — no model is downloaded. The depth-stack.html it writes is
  the markup: `<img data-depth-layer data-depth-weight hidden>` children (data: URIs) of the
  element that shows the still, which takes `data-depth-stack`. Lay the layers on the still's
  own box at the still's pixel size: scaled, their edges resample against what is under them
  and the drift starts with a faint seam. Set `"coverDepth": true` in the motion block (or
  `{"px": 4, "dur": 9000, "cycles": 2}`); choreograph.py then gives the cover and closing
  templates (`templateRoles` cover / closing) the idle `depth-drift`, and nothing else ever.
  Static renders, the PDF and the PPTX see the still alone (the layers are hidden). WEIGHT,
  measured on three 1920 × 1280 photographs, two layers: 178–594 KB decoded (237–792 KB as
  base64) per slide that carries the stack; three layers about twice that (1.18 MB on the
  busiest). Two layers is the default; ask for three (`--layers 3`) only when the middle ground
  earns its weight. The run refuses past `--max-bytes` (600 000); hand in a mask with less
  foreground, or a smaller still, when it does. choreograph.py weighs the layers again on each
  slide that carries a stack and prints a WARNING past 600 KB decoded (a stack pasted by hand,
  or split with a raised `--max-bytes`); the slide still drifts.
- **Living bookends** (`motion.ambient`: `"none"`, the default · `"subtle"` · `"full"`) — whether
  the cover's marked motif image (`data-ambient`) may keep moving a little after its entrance and
  the close's echo of it with it: subtle plays two slow periods and stops, full loops until the
  slide is left. A calm brand says `"none"` and both bookends stay still. Nothing else in the pack
  changes (`references/motion.md` § Living bookends in the imprimatur skill).
- **Drawn annotation marks** (`motion.annotation`: `"drawn"` or `"clean"`, the default) — with
  `"drawn"`, a word marked `<span data-annotate="underline|circle|bracket">` gets a hand-drawn
  mark in the pack's `accent` from `scripts/annotate_marks.py --deck-dir D` (one word on one line,
  at most two a deck; references/motion.md § A drawn annotation mark). Any other value FAILs
  `check_gestures.py`. game-studio opts in; the other shipped packs keep the clean stroke.
- **Image-filled title** — headline glyphs as a window onto a token gradient or a still
  (`background-clip: text`), marked `data-ink-fallback`; the element's own text colour class
  is the fallback ink. Cover, divider and closing templates only (`templateRoles`, else the
  template's name), ≥ 48 px on a 1920 canvas <!-- skill-docs: literal-ok — check_hero.py's own constant, the same for every pack -->. `check_hero.py` judges the ink against the
  ground; pptx-export writes the run in that ink (editable text — never the pack gradient,
  never a picture).
- **Word spotlight** — the sentence carries `data-spotlight`; the emphasised word is a
  `relative` inline span holding `<span data-spotlight-frame aria-hidden="true">` with one
  `data-bracket="u"` underline or two `data-bracket="l"` / `"r"` corner brackets. The frame is
  part of the static slide (print and PPTX show it: the sentence stays one text box, the frame
  pieces become shapes); the motion director's `spotlight` beat walks it to the word.
- **Progressive edge blur** — a photo fading into the text area through stepped backdrop-blur
  layers inside an element marked `data-edge-blur`. Stacked blurs compound; `check_hero.py`
  FAILs √(Σr²) over 10 px and reports layers, radii and area as the paint cost. PDF keeps it;
  PPTX drops the blur and the fade (the photo exports with a hard edge) — a PDF-first device.
