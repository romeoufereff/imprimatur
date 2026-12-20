# Phase 10 — Export (detail)

## Gate check first

Do not proceed unless §9 is clear: a review round is on record (`review.offered` or
`review.fast_track` in `deck-state.json`), the latest `annotations.json` (if any) has zero
`open` annotations, `apply_edits.py --check` exits 0, every slide is `approved` in
`deck-state.json`, a whole-deck `qa.py --deck-dir` run passed on the slides as they are now
(an edit after it makes that pass stale), a motion deck's `motion_harness.py` passed the same
way, and the user has accepted. If a comment is still open, return to §9; if no review round
is recorded, §9 has not happened — run it. All but the acceptance are mechanical: every
exporter runs the door at entry and refuses with the reason and the command that fixes it
(`bin/imprimatur check export --deck-dir <deck>` runs the same door on its own,
`bin/imprimatur export pdf|pptx|html --deck-dir <deck> [--output <file>]` runs an exporter and
its verify in one command, and
`export_gate.py` runs it before the command). Reaching it with the gate unclear means the
workflow already went wrong.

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

Spawn **one fresh agent, no role brief** (in the background) with a ≤ 2 KB prompt:
the header block, the chosen format(s), the output filenames below, and the instruction
*"read `{PLUGIN}/skills/<format>-export/SKILL.md` for each format, run its export command,
then its verify command — `verify_pdf_export.py --deck-dir D --pdf <file>` (PDF),
`ir_preview.py --deck-dir D --pptx <file>` (PPTX), `verify_html_export.py --deck-dir D
--html <file>` (HTML) — and report per format in the skill's § Report shape: absolute file
path, page or slide count against the deck's, the verify's PASS or FAIL line with every
reason, and every warning and fallback line verbatim."* A FAIL is not a delivered file:
route it (a stale or orphan slide back to §9 or §4b, an exporter bug to its own session).
Everything the exporter prints — per-slide extraction counts, IR previews, MAE loops —
stays in that agent's context; you get one report. If the report shows an exporter
**bug** (not a slide-authoring problem), stop: that is plugin work for a separate session
(`escalation-and-errors.md`). One real deck session spent 7 × `extract_ir.py`, 7 ×
`build_pptx.py`, reads of the exporter source and 200 M cached tokens debugging the PPTX
pipeline inline.

The commands the subagent runs:

## PDF (`pdf-export`)

```bash
python "{PLUGIN}/skills/pdf-export/scripts/batch_convert.py" \
  --deck-dir "<deck>/" --output "<deck>/<Title>-YYYY-MM-DD.pdf" \
  --slide-selector "#slide" --glob "[0-9]*.html"
```

```bash
python3 "{PLUGIN}/skills/pdf-export/scripts/verify_pdf_export.py" --deck-dir "<deck>/" --pdf "<deck>/<Title>-YYYY-MM-DD.pdf"
```

Playwright element screenshots, not `page.pdf()`, so no print-media relayout (the cause of
gradient-text clipping, font substitution and wrap breakage). The slide list is the
`[0-9]*.html` files on disk (the glob keeps `index.html` and `slide-review.html` out;
`batch_convert.py` does not read `deck-state.json`), so an orphan left on disk becomes a page.
Output: one merged PDF, 20in × 11.25in pages at 192 DPI, matching the browser preview.
Non-standard selector → pass it to `--slide-selector`. Verify: PASS from
`verify_pdf_export.py` — page count against `deck-state.json`, page size, no blank page, each
page against the picture the export kept of its slide, rendered fresh when the slide changed
(`pdf-export/SKILL.md` § Verify).

## PPTX (`pptx-export`)

```bash
python3 "{PLUGIN}/skills/pptx-export/scripts/html2pptx.py" \
  --deck-dir "<deck>/" --output "<deck>/<Title>-YYYY-MM-DD.pptx"
```

Text stays editable at exact positions with the browser's line breaks; cards are shapes;
SVG diagrams become native grouped shapes; gradient covers are native fills. Flags:
`--native-charts`, `--svg-blip`, `--raster-fallback`. Speaker notes travel only when the
slide carries them explicitly (`<aside class="notes">` or `<!-- notes: … -->` — see
`pptx-export/SKILL.md`); plain HTML comments are never exported.

```bash
python3 "{PLUGIN}/skills/pptx-export/scripts/ir_preview.py" --deck-dir "<deck>/" --pptx "<deck>/<Title>-YYYY-MM-DD.pptx"
```

Verify: PASS (content-MAE < 60 on every slide, slide count = the deck's); the final judgment
is the user opening it in PowerPoint. Tell them: machines without the pack's font family
substitute fonts (layout holds, glyphs differ); the PDF remains the fidelity reference when
both exist.

## HTML (`html-export`)

```bash
python3 "{PLUGIN}/skills/html-export/scripts/export_html.py" \
  --deck-dir "<deck>/" --output "<deck>/<Title>-YYYY-MM-DD.html"
python3 "{PLUGIN}/skills/html-export/scripts/verify_html_export.py" --deck-dir "<deck>/" --html "<deck>/<Title>-YYYY-MM-DD.html"
```

One offline file that presents like `index.html`: transitions, motion scenes, keys and the
`?static=1` fallback. A static deck (the plain viewer) exports too. Verify: PASS —
no network, no console errors, navigation and transitions, per-slide MAE ≤ 1.0, static mode
(`html-export/SKILL.md` § Verify).

A video of the deck, only when the user asks for one: `export_video.py "<deck>/" --out
"<deck>/<Title>-YYYY-MM-DD.mp4"` (or `imprimatur export mp4 --deck-dir "<deck>/"`), same door;
its own check must PASS (`html-export/SKILL.md` § Video). Without ffmpeg it leaves a PNG
sequence and the command to encode it: say so, never install it.

## Record the artifacts

`deck-metadata.json` → `"exports": { "pdf": "<file>", "pptx": "<file>", "html": "<file>" }`, whichever were produced.
`imprimatur export <format>` writes it itself once the file passed its verify (or with
`--no-verify`), and keeps every run, a failed one too, under `export_runs.<format>` (file,
bytes, verify, at); an export run any other way is recorded by hand. Read the record back.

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

- [ ] Format(s) chosen; each chosen export ran
- [ ] Each format's report in the § Report shape, its verify PASS
- [ ] PDF: `verify_pdf_export.py` PASS, `Title-YYYY-MM-DD.pdf`
- [ ] PPTX: `ir_preview.py --pptx` PASS, user opened it, `Title-YYYY-MM-DD.pptx`
- [ ] HTML: `verify_html_export.py` PASS, `<Title>-YYYY-MM-DD.html`
- [ ] `deck-metadata.json` → `exports` recorded
- [ ] Deck index updated and read back (only if the user keeps one)
- [ ] User confirms the deliverable(s) are ready
