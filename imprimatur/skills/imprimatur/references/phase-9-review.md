# Phase 9 — Visual review & refine (detail)

This is the hard gate before export. Instead of a vague thumbs-up, the user marks up the
slides element by element in the `deck-review` harness, and you refine against those marks.
Full procedure: `{PLUGIN}/skills/deck-review/SKILL.md`.

## The loop

1. **Generate and serve the harness**: `imprimatur review --deck-dir <deck> --title "<Deck Title>"`
   (it keeps serving: run it in the background). Serving is the default; never pass
   `--no-serve` here: a `file://` harness cannot write to the deck folder, so comments would
   sit in the browser and get stranded. Served mode autosaves every comment into
   `<deck>/annotations.json`; the slide list comes from `deck-state.json`, so archived orphans
   never appear.

   Hand it over:
   > "I've opened a **review page** in your browser. In **Comment** mode, click any element
   > you'd like changed and type what to improve. In **Edit** mode you can change it yourself
   > — size, colour, gradient, spacing, or drag and resize — and I'll fold it into the slides
   > properly. Everything saves as you go; tell me when you're done. If it already looks good,
   > say so."

   The moment it is handed over, set `"review": { "offered": true }` in `deck-state.json`:
   that tells a resumed session — and the export door — that the review round happened.

   **Motion deck: the contact sheet beside it.** `imprimatur run 7b` left every slide's
   filmstrip on one page at `<deck>/scratch/contact.png` (`imprimatur strip` writes it again
   after a change), so the owner judges the story at a glance (motif, one direction, the
   carries) before going slide by slide. Hand over its path with the review page; never open
   it yourself.

2. **Record the facts, then read `annotations.json`** when the user says they are done.
   First `imprimatur facts --before` — every title, figure and name, per slide, before
   anything changes (it refuses a new baseline while the previous round's check is
   unsettled). The annotations carry written comments and `kind:"edit"` direct
   manipulations: **`imprimatur edits` first**, so staged edits are materialised — until then
   the slide files show the pre-edit design. Then route the round — comments and staged edits
   together — as **one batch** by **`fix-routing.md`**: mechanical fixes by `imprimatur fix`
   first; up to 3 text-only comments are your own edits; every targeted or structural ask, and
   every staged edit to promote into real source (deck-review §2), goes in one designer pass
   carrying the whole numbered list; re-checks are `imprimatur qa --files <touched> --json`,
   with an auditor's judgment rows only where layout changed. After the promotions, run
   `imprimatur edits` again so the promoted overrides drop out. The orchestrator never
   rebuilds a slide itself: the audit behind this rule found a review round done "by hand" in
   the main session — 51 slide edits, 32 render reads, four designer spawns for one slide, a
   session that ended at 614 K context.
   Mark each annotation `resolved` (one-line note) or `declined` (reason).
   Then `imprimatur facts --check`: a title, figure or name that is gone or altered fails it
   until restored or explained — one reason per item (`echo "<why>" | imprimatur facts --reason
   <id>`; a removed slide takes one `--reason-slide`). A comment that asked for the change is a
   reason, quoted with its id ("Review comment a3 asked to drop the cost figure from the
   title"); boilerplate is refused. Moved items are reported, not failed. The export door
   blocks while the last check failed or the slide text changed after it.

3. **Regenerate the harness** and ask for a re-review. Loop until **zero open comments** and
   the user accepts. Then `imprimatur run 9` — staged edits all applied (`edits --check`), the
   review on record, a final whole-deck QA: no deck reaches export still carrying a
   `<style id="deck-review-edits">` staging block.

## What clears the gate

- The user reviewed in the harness and has **no open comments** (none added, or every one
  `resolved` / `declined`-with-reason), AND says "go ahead" / "export it".
- The harness was **generated and offered** (`review.offered` recorded) and the user chooses
  not to open it and says "looks good, no changes". Declining the offer is their right; the
  offer is not optional. The only path that skips generating it is a recorded §1 fast-track.

## What does not

- Any annotation still `open` in the latest `annotations.json`.
- No response, or "I'll check later".
- An acceptance given **before the harness was offered** — "looks good" at the §8 preview is
  feedback on the preview. Generate and offer the harness, then let them accept or decline
  with the review surface in hand.

## Done when

- [ ] Harness generated and handed over (or fast-track recorded per §1); `review.offered: true` (or `review.fast_track: true`)
- [ ] Every annotation `resolved` or `declined`-with-reason (zero `open`)
- [ ] `imprimatur facts --check` passes on the round's last change (every lost or altered item restored or explained)
- [ ] Touched slides re-checked per `fix-routing.md` and back to `approved` (`imprimatur log --n <n> --status approved`)
- [ ] `imprimatur run 9` passes — the export door refuses a slide not approved and a QA pass older than the last edit
- [ ] User explicitly accepts (`imprimatur next --record accepted`); ready to ask PDF / PPTX / both
- [ ] Phase boundary: `{DECK}/handoff/session-10.md` written (`next --handoff`; the format choice, if
      the user already gave it, as a `--note`) and the user offered a fresh session for export
      (`state-tracking.md` § Phase boundaries)
