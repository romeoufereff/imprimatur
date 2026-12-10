# Extraction: what each source can tell you

- [PPTX / POTX](#pptx--potx)
- [PDF](#pdf)
- [Measured: the same deck, both ways](#measured-the-same-deck-both-ways)
- [A live website](#a-live-website)
- [A DESIGN.md](#a-designmd)
- [Evidence tags](#evidence-tags)
- [Fidelity: does the template resemble the source?](#fidelity-does-the-template-resemble-the-source)
- [When the source lies](#when-the-source-lies)

## PPTX / POTX

The good case. `ppt/theme/theme1.xml` holds a **declared** design system: twelve named colour
slots (`dk1`, `lt1`, `dk2`, `lt2`, `accent1`–`accent6`, `hlink`, `folHlink`) and a major/minor
font pair. A designer wrote those. Treat them as ground truth and let observation rank them
rather than replace them — `probe_brand.py` snaps sampled colours onto theme hexes within the
merge threshold, so the pack carries the designer's exact value instead of a rendering of it.

Consequences worth knowing:

- **A declared colour survives low usage.** An accent used on two pages is still a brand token.
  The probe never drops a theme colour on usage grounds; thresholds only arbitrate undeclared
  colours, which is where the noise lives.
- **Shape colours may be theme references, not literals.** A run or fill can say "accent2"
  rather than a hex. The probe resolves those through the theme; if the theme is missing, they
  come back unresolved and the deck will look like it has almost no colour. Missing theme +
  suspiciously few colours is the signature of that failure, not of a monochrome brand.
- **Groups double-count.** A group shape and its children both report areas, so a heavily
  grouped deck inflates certain colours. Per-observation area is capped at one page to stop a
  single bleed shape or group from dominating the ranking.
- **`.potx` is better than `.pptx` when you can get it.** A template carries masters and
  layouts — the intended system — rather than one deck's usage of it.

## PDF

No theme, no declared anything. Everything is inferred from what the pages happen to contain,
and the pack you produce should say so.

`probe_brand.py` reads vector objects and text spans through `pdfplumber`: rectangles and
curves give fill colours with real bounding-box areas; characters give font name, size in
points (converted to CSS px) and fill colour. That is usually enough for both a palette and a
type ramp, without rasterising anything.

- **Colour spaces vary.** Fills arrive as 1-tuple grey, 3-tuple RGB or 4-tuple CMYK. CMYK is
  converted naively; a brand that specifies Pantone or ICC-managed CMYK will come out close but
  not exact, so prefer a `.pptx` or a digital spec for final values.
- **Font names are subset-mangled.** `ABCDEF+SourceSans3-Light` is normal. The family is after the
  `+`; the numeric suffix is usually the weight.
- **A flattened export has no vector objects at all.** If the probe reports few colours and no
  type steps, the PDF is images. Re-run with `--raster` to sample pixels — those colours are
  marked `raster` in the evidence because they are pixels, not declared values, and they carry
  antialiasing and JPEG artefacts. Raise `--delta-e` when working from raster.

## Measured: the same deck, both ways

A real brand template was probed as `.pptx` and again as its PowerPoint PDF export, and both
results scored against the brand's known token values. This is what the PDF path costs:

| | PPTX | PDF |
|---|---|---|
| core brand colours recovered (ΔE≤3) | 7/8 | 6/8 |
| colour clusters returned | 10 | 18 |
| type steps | 13 | 17 |
| font families | 4 | 4 (after subset-prefix stripping; 20 before) |
| **gradients readable** | **12** | **0** |

Read it as: **colour survives the round trip, gradients do not.** Recall is close, and the PDF
even found one accent the theme never declared (it appears only in charts). But a PDF export
flattens gradients into shading patterns with no stop list, so a brand gradient is simply
invisible on that path. The probe now says so explicitly rather than letting silence read as
"this brand has no gradient".

The PDF also returns roughly twice the clusters — export materialises intermediate fills the
source only implied — so expect to discard more, and lean harder on `pages` and area weight
when deciding what is structural.

Both paths produced packs that passed the full acceptance test, so a PDF-only brand is
workable. Just get the source file when you can.

## A live website

`probe_site.py <url> [<url> …]` loads each page in Chromium (Playwright, already an engine
dependency), walks every visible element and reads **computed** styles — what the browser
paints after the cascade, not what a stylesheet says. It writes the same `evidence.json`
shape as `probe_brand.py` (the same `Evidence` class and ΔE merge), so `emit_pack.py` takes it
unchanged, plus what only a site has:

- colours ranked by area **with the roles they were seen in** (`roles_observed`: text,
  background, border, accent = the fill or text of a link or button when chromatic);
- type **triples** (size / line-height / weight) ranked by characters set, with families, and
  the `@font-face` rules the page declared with each face's load status — a family that never
  loaded is a fallback, not the brand face;
- `:root` / `html` custom properties: colour values become the declared set clusters snap to;
- spacing, radii, shadows and gradients by frequency; the computed style of the anchor
  elements (the most repeated filled button, h1–h3, a body paragraph).

What a website **cannot** tell a slide system is listed under `missing` on every run, and
`emit_pack.py` carries it into `prose.knownGaps` and `PROVENANCE.md`: logo usage rules, a
slide grid, type floors at slide canvas size, chart colours. Never fill them from the site:
web body sizes are set for arm's length, UI accents are not a chart palette, and a header logo
says nothing about clear space. **A logo is never synthesised** — not drawn, traced, typed as a
wordmark or cut from a screenshot. It comes as the brand's own file, or the pack ships without
one and says so in its known gaps.

Each URL counts as one page, so probe three or four representative pages (home, a product
page, an article) rather than one: a colour on every page is structure, one on a single page
is a campaign. Calibrated only on a local fixture site so far (`evals/site-fixture/`); it has
not yet been run against a real brand's site.

## A DESIGN.md

`probe_brand.py DESIGN.md` reads a design description in the DESIGN.md format — YAML front
matter with `colors`, `typography` (fontFamily / fontSize / fontWeight / lineHeight per step),
`rounded`, `spacing` — into the same evidence shape. Every value is **declared by a third
party and unverified**: someone's reading of a brand, usually of its website. All of it is
tagged `inferred`, `PROVENANCE.md` says the source is a third-party description, and the prose
below the front matter is never evidence for a token or a rule. Use it to know where to look;
confirm each value against the brand's deck, PDF or live site before relying on it (a re-probe
with real evidence is the "new evidence" an upgrade needs).

## Evidence tags

Every colour cluster and type step in the evidence, and every token in the pack, carries one
tag — the declared-versus-inferred line this document always drew, with the middle named:

| tag | means | from |
|---|---|---|
| confirmed | read from a declared theme or a computed style | `theme1.xml` colours, a site's `:root` properties and computed styles |
| observed | seen in rendered output, declared nowhere | PPTX shape fills and runs, PDF vector fills, raster pixels |
| inferred | no direct observation | a value the forge derived (a darkened `muted`), a token no probe saw, a DESIGN.md claim |

A tag is never upgraded without new evidence: `emit_pack.py` refuses a `decisions.json`
claim stronger than the evidence unless it names `newEvidence`, and says so. Drafted named
rules carry a tag and the evidence behind them too. `PROVENANCE.md` shows a tag per token and
type step and the count; the hand-back prints the count (*"9 confirmed, 0 observed, 4
inferred"*).

## Fidelity: does the template resemble the source?

`verify_pack.py` proves rules, not resemblance. `fidelity_diff.py` renders a forged template
beside the source page it was modelled on — a PDF page (`deck.pdf#4`, rasterised with
pypdfium2 as `--raster` does), a PNG, or an HTML slide; a `.pptx` source is exported to PDF
first, the forge has no PPTX renderer — and reports **per region**, never one number:
aspect and horizontal bands first (count, ground colour, edge offsets in px), then per region
(default header / body-left / body-right / footer, or named boxes in `--regions`) a structure
score (SSIM on a page blurred to ~2 % of its width, so text is a weighted blob, best of a
±1.5 % shift), palette and ground ΔE, and the ink block's edge offset — with a verdict, match /
drift / missing. Paired crops go on `contact-sheet.png`; `report.md` ends with a numbered
"differs from source" table whose rows are open, accepted (a reason in `--ledger`) or fixed.

Calibrated on the three public packs (`fidelity_diff.py --calibrate`), template by template
for six roles (cover, section, two-column, quote, timeline, closing):

| candidate vs template | regions match / drift / missing | pairs matching in every region |
|---|---|---|
| itself | 72 / 0 / 0 | 18 / 18 |
| itself, every letter and digit changed | 70 / 2 / 0 | 17 / 18 |
| same-role template of another pack | 10 / 130 / 4 | 0 / 35 |
| the pack's off-brand fixture | 3 / 69 / 0 | 0 / 18 |

Per pack (ACME / Game Studio / Minimalist), same-role regions that still match: 3 / 5 / 2 of
48, all near-empty margins of light pages; fixture regions that match: 1 / 0 / 2 of 24. The
two letter-changed drifts are ACME's closing slide, where a 288 px display line re-wraps when
its words change and moves a whole line into the next region — display-size copy is the
known weak spot. Two things the calibration changed: comparing all four edges of the ink
block flagged 4 of 72 letter-changed regions (a longer line moves the right edge), so
alignment takes the best of left / right / centre and top / bottom / middle; and SSIM alone
let 8 of 35 cross-pack pairs match everywhere (a near-empty region has no variance, so it
scores ~1 whatever it holds), so a second structure number, the overlap of the blurred ink
masks (*layout*, ≥ 0.60), was added. Thresholds: structure ≥ 0.80, layout ≥ 0.60, palette
ΔE ≤ 12, ground ΔE ≤ 10, offset ≤ 6 % of the width (`fidelity_diff.py` constants).

It runs as a report at forge acceptance, one pair per seed template the source has a model
for, and before/after a foreign-deck restyle. Not a gate until the thresholds are proven on a
real forge run.

## When the source lies

Brand artefacts drift from the brand. This is normal and you should expect it.

The clearest example: a real template declares its font scheme as **Calibri**, while
the brand's actual typeface is Source Sans 3 — the theme's font slots were simply never updated,
and the running text confirms Calibri throughout. A probe reports what is there. If what is
there contradicts what you know about the brand, say so explicitly rather than silently
"correcting" it, and let the human decide which is authoritative.

The same applies to near-duplicate hexes. Two tokens differing in a single digit
(`#2B59C3` vs `#2B59C4`) usually means one of them is a transcription slip, or the brand was
revised and one artefact never caught up. The evidence cannot tell you which is correct — only
that they differ. Report the discrepancy with both values and where each was seen; that is
genuinely useful, and guessing is not.

Finally, a thin source is a thin source. A six-page teaser gives you two colours and no ramp.
Forge the partial pack, mark the gaps in `PROVENANCE.md`, and ask for a better artefact — a
`.potx`, the written brand guidelines, or the brand's live site. Padding a thin pack with
plausible defaults produces something that will be trusted and shouldn't be.
