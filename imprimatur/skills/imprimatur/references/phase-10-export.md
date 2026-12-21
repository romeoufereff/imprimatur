# Phase 10 — Export (detail)

## Gate check first

Do not proceed unless §9 is clear: a review round on record (`review.offered` or
`review.fast_track`), zero `open` annotations, `imprimatur edits --check` clean, every slide
`approved`, a whole-deck QA pass on the slides as they are now (an edit after it makes it
stale), on a motion deck the three harness runs current, and the user's acceptance. An open
comment → back to §9; no review round recorded → §9 has not happened, run it. All but the
acceptance are mechanical: every exporter runs the door at entry and refuses with the reason
and the command that fixes it (`imprimatur check export --deck-dir <deck>` runs the same door
on its own; the `export_gate.py` hook runs it before the command). Reaching it with the gate
unclear means the workflow already went wrong.

## Ask the format — never assume PDF

> *"How do you want the deck delivered — **PDF** (pixel-perfect, presentation-grade, not
> editable), **PPTX** (fully editable in PowerPoint — text, shapes, diagrams — with minor
> rendering approximations), **HTML** (one offline file that opens in a browser, with the
> transitions and motion when the deck has them), or **both** PDF and PPTX?"*

Recommendation: presenting or distributing read-only → PDF (the fidelity reference);
client/account team will edit or reuse → PPTX (+ PDF as reference); a motion deck to send
as it plays, or any deck to send as one file that opens in a browser → HTML; in doubt → PDF and
PPTX. A static deck exports to HTML too (its plain viewer: click-through, no transitions).

## Run the export in a subagent

Spawn **one fresh agent, no role brief** (in the background) with a ≤ 2 KB prompt: the
header block, the chosen format(s), the output filenames, and the instruction *"for each
format run `imprimatur export <format> --deck-dir <deck> --output <deck>/<Title>-YYYY-MM-DD.<ext>`
(the exporter, then its verifier, in one command; the format's skill,
`{PLUGIN}/skills/<format>-export/SKILL.md`, holds its flags, after `--`), and report per format
in the skill's § Report shape: absolute file path, page or slide count against the deck's, the
verify's PASS or FAIL line with every reason, and every warning and fallback line verbatim."*
A FAIL is not a delivered file: route it (a stale or orphan slide back to §9 or §4b, an
exporter bug to its own session). Everything the exporter prints stays in that agent's
context; you get one report. An exporter **bug** (not a slide-authoring problem) is plugin
work for a separate session (`escalation-and-errors.md`): one real deck session spent seven
IR extractions, seven PPTX builds, reads of the exporter source and 200 M cached tokens
debugging the PPTX pipeline inline.

What each format gives, for the report to the user:

- **PDF** — element screenshots, not print media (no gradient-text clipping, font
  substitution or wrap breakage); one merged file, 20in × 11.25in pages at 192 DPI. The pages
  are the `[0-9]*.html` files on disk, not `deck-state.json`: an orphan left on disk becomes a
  page. Verify: page count, page size, no blank page, each page against its slide.
- **PPTX** — editable text at exact positions with the browser's line breaks, cards as shapes,
  SVG diagrams as native grouped shapes, gradient covers as native fills. Speaker notes travel
  only when the slide carries them (`<aside class="notes">` or `<!-- notes: … -->`). Verify:
  content-MAE < 60 on every slide, slide count = the deck's; the final judgment is the user
  opening it in PowerPoint. Tell them: without the pack's font family installed, fonts
  substitute (layout holds, glyphs differ); the PDF stays the fidelity reference.
- **HTML** — one offline file that presents like `index.html`: transitions, motion scenes,
  keys and the `?static=1` fallback. Verify: no network, no console errors, navigation and
  transitions, per-slide MAE ≤ 1.0, static mode.
- **Video** — only when the user asks: `imprimatur export mp4 --deck-dir <deck>`, same door,
  its own check must PASS. Without ffmpeg it leaves a PNG sequence and the command to encode
  it: say so, never install it.

## Record the artifacts

`imprimatur export` writes `deck-metadata.json` → `exports.<format>` once the file passed its
verify, and keeps every run, a failed one too, under `export_runs.<format>`. Read the record
back.

## Register the deck in the user's deck index — only if they keep one

Some setups file decks into a knowledge base (an Obsidian vault MOC, a Confluence index, a
shared register). This is an environment convention, not a pipeline requirement: do it when
the user has such an index and told you about it, skip it silently otherwise — never invent
one, never write outside the deck folder unasked. When it applies (the vault convention this
pipeline was built against uses `<Slides folder>/🖼️ <Area> Slides MOC.md`, e.g.
`Work/<Client>/Slides/🖼️ <Client> Slides MOC.md`):

1. If the MOC does not exist (new area's first deck), create it by copying an existing
   area's Slides MOC structure (frontmatter, `## Decks` table, `## Legacy` if needed,
   `🤖 LLM Context` block, footer link up to the area MOC) and add a down-link from the area MOC.
2. Upsert one row in `## Decks`, sourced only from `deck-metadata.json`: title (linked as
   `[[<deck_path>/deck-brief|<title>]]`), client/engagement, audience → outcome, slide count,
   date, status (which exports are current vs stale if there is a revision history). An
   existing row is updated, not duplicated.
3. Confirm `deck-brief.md` carries a footer backlink to the Slides MOC
   (`*→ [[<Slides folder>/🖼️ <Area> Slides MOC]]*`) — add it on first export.
4. Read the MOC back to confirm the row persisted — never trust the write.

## Done when

- [ ] Format(s) chosen; each ran through `imprimatur export`, its verify PASS
- [ ] Each format's report in the § Report shape (`<Title>-YYYY-MM-DD.<ext>`); PPTX opened by the user
- [ ] `deck-metadata.json` → `exports` recorded and read back
- [ ] Deck index updated and read back (only if the user keeps one)
- [ ] User confirms the deliverable(s) are ready
