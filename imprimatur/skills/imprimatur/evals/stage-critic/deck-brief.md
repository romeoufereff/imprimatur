# Deck Brief — Same-day replenishment

Calibration fixture for the critic agents (design-crit, blind-crit). Fictional company and
figures; built from the ACME pack's templates with new_slide.py.

## Intake
- **Audience:** executive (the ACME operating committee)
- **Outcome:** decision
- **Length:** 8 slides
- **Context:** the ACME platform group asks the operating committee to move fresh-stock
  replenishment in all 140 stores from yesterday's sales to an hourly sales feed, after a
  twelve-store pilot.
- **Must-haves:**
  1. Orders are built on sales data that is a day old
  2. The fresh stock-out rate at store open
  3. The pilot result and the ask

## Idea
- **Deck idea:** ACME stores order fresh stock for today on yesterday's tills; an hourly feed lets the 06:00 order see this morning.
- **Anchor:** the nightly load finishes at 05:00 and the fresh order leaves at 06:00, so every fresh order is built on the previous day's sales.
- **Swap test:** breaks — a retailer whose orders already read intraday sales has no day-old order to fix; the deck would need another spine.

## Taste dials  (see {PLUGIN}/skills/imprimatur/references/taste-dials.md)
- **Density:** sparse   — executive audience (atomic-item budget ≤8, ≤4 bullets/column)
- **Variance:** low     — a short decision paper; one process visual carries the change, and
  three quiet drawings (the cover clock, the stock-out columns, the store grid) carry the rest
- **Override note:** variance lowered from the decision default on purpose: 8 slides

## Anti-references
- Visual: not a wall of cards; no icon garnish; no second highlight colour.
- Tonal: not a sales pitch — the committee wants the pilot number and the ask.

## Voice
- Plain, specific, outcome-first. Times as 05:00 / 06:00. No acronyms.
