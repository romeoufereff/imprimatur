# Deck Brief Template

The orchestrator writes a filled copy of this as `deck-brief.md` into the deck folder
once intake is locked, **before** handing off to narrative. It is the single
human- and agent-readable source of truth for *this deck's* intent — the per-deck
companion to the brand-level `design-system/SKILL.md`.

**Why a file and not just chat:** every sub-skill (narrative, designer, design-crit)
otherwise re-derives audience/tone/constraints from the conversation, drifting as the run
gets long. A short markdown brief in the deck folder means each skill reads the same
locked intent on every invocation. It also captures two things the old intake dropped on
the floor: **anti-references** (what the deck must *not* look or sound like) and a
**per-deck voice** note (the brand voice, narrowed to this audience).

Keep it short — one screen. It records decisions, not prose. `deck-metadata.json` holds
the machine fields (paths, slide count) and links back to this file.

---

```markdown
# Deck Brief — <Deck Title>

## Intake
- **Audience:** <executive | mixed | technical>
- **Outcome:** <pitch | status update | capability brief | Executive Readout | proposal | case study>
- **Length:** <N slides>
- **Context:** <client / engagement / your role / key constraint>
- **Must-haves:**
  1. <non-negotiable 1>
  2. <non-negotiable 2>
  3. <…>
- **Required text:** <none | sentences the slides must carry word for word, one per indented line>   — the copy lint does not count a contrast frame ("X, not Y") quoted from here or from the sources
- **Motion:** <no | yes · crossfade|push|zoom-through · steps|auto>   — decided at intake; `no` = static deck, §7b skipped
- **Domain:** <data-platforms | none | another file in references/domains/>   — the narrative agent's subject expertise; inferred from Context, never asked; default `data-platforms`
- **Speaker notes:** <no | yes>   — default `no`; `yes` only when the user asks for presenter notes: narrative writes a `Notes:` line per content slide, the designer puts it in a hidden `<aside class="notes">`, PPTX carries it

## Idea  (see references/phase-1-intake.md § The deck idea; plan_check.py refuses the plan without it)
- **Deck idea:** <one sentence: the angle only this deck can take>
- **Anchor:** <the specific fact about this audience / client / situation the idea depends on>
- **Swap test:** <breaks — why the idea stops working with another company's name on it>

## Taste dials  (see references/taste-dials.md)
- **Density:** <sparse | balanced | dense>   — default for this audience: <…>
- **Variance:** <low | medium | high>        — default for this outcome: <…>
- **Override note:** <why the user changed a default, or "defaults accepted">

## Anti-references  (what this deck must NOT be)
- Visual: <e.g. "not a wall of identical cards", "no stock-photo hero", "avoid the busy
  consulting-matrix look">
- Tonal: <e.g. "not salesy / hypey", "no jargon the steering committee won't know">
- Comparable to avoid: <e.g. "don't make it look like a generic SaaS pitch template">

## Voice  (brand voice, narrowed to this audience)
- <1–3 lines: how this deck should sound. e.g. "Confident and specific; lead with the
  business outcome, then the how. Plain language — CFO is in the room. No hedging.">
```

---

## Filled example

```markdown
# Deck Brief — SAP BW Modernization

## Intake
- **Audience:** executive
- **Outcome:** pitch
- **Length:** 10 slides
- **Context:** Data-modernization pitch to PharmaCore Inc.; I'm the delivery lead;
  €2M engagement; C-suite + steering committee in the room.
- **Must-haves:**
  1. SAP BW batch-processing bottleneck
  2. Snowflake + Databricks target architecture
  3. 18-month ROI proof
  4. Risk mitigation (data governance, change management)
- **Motion:** yes · crossfade · auto
- **Domain:** data-platforms
- **Speaker notes:** no

## Idea
- **Deck idea:** PharmaCore's batch release waits a night for its data; the platform gives QA that night back.
- **Anchor:** QA signs off finished batches only after the 22:00 SAP BW load, so every release decision runs a day behind production.
- **Swap test:** breaks — a company without PharmaCore's overnight release gate has no lost night to win back; the arc would need a different spine.

## Taste dials
- **Density:** sparse   — default for executive audience
- **Variance:** high    — default for pitch outcome
- **Override note:** defaults accepted

## Anti-references
- Visual: not a wall of cards; at least one bespoke architecture visual and one big-number moment.
- Tonal: not hypey; this is a steering committee, not a sales floor.
- Comparable to avoid: generic "digital transformation" template deck.

## Voice
- Confident, specific, outcome-first. Open each slide with the business "so what," then the how.
  Plain language — expand every acronym on first use. No hedging, no filler bullets.
```
