# Phase 1 — Intake & diagnosis (detail)

Read on entering phase 1. `SKILL.md` §1 carries the procedure; this file carries the
questions in full, the boundaries, and the fast-track rule.

## The questions, in order (ask only what you do not already have)

1. **Audience** — executive / mixed (engineers + PMs + execs) / technical. Sets depth, jargon, pacing.
2. **Outcome** — status update / pitch / capability brief / Executive Readout / proposal / case study. Sets opening, structure, closing.
3. **Length** — target 7–15 slides (cover + N content + close).
4. **Context** — client, project, your role, key constraint. Used on the cover and in eyebrows.
5. **Must-haves** — 3–6 things that MUST appear regardless of structure. When the user gives
   wording a slide must carry word for word (a mandate, a slogan, a legal line), copy it
   exactly onto the brief's `Required text:` line; otherwise write `Required text: none`.
6. **Anti-references** *(optional, valuable)* — what the deck must NOT look or sound like
   ("not a wall of identical cards", "no hypey sales tone"). Recorded in `deck-brief.md` so
   every agent steers clear.
7. **Motion** — *"Animate the slides? **Yes** — each slide constructs itself as it opens and
   the deck gets transitions between slides (HTML viewer only; PDF and PPTX are unaffected).
   **No** — a static deck."* If yes, fold the two follow-ups into the same question:
   transition style (`crossfade` default · `push` · `zoom-through`) and **steps** (the viewer
   opens with presenter steps on: about a quarter of the slides are told one idea per key
   press) or **auto** (every slide builds itself; the steps stay one key, `T`, away). Decided **once, here**: a *no* means
   §7b never runs, the viewer stays plain and not one token is spent on motion; a *yes* costs
   one script run at §7b and nothing before it. Default when never asked = no. Only offer it
   when the active pack declares a `motion` block (`imprimatur pack` prints `motion: on`); a pack
   without one cannot say how its brand moves, so the question is moot.

8. **Deck idea** — not a question you ask cold: once you have the context and the sources,
   *propose* the idea with its anchor and run the swap test yourself (next section), then put
   it to the user in the intake summary for a yes or a correction.

9. **Domain** — never a question either. Infer it from the context answer: the file under
   `references/domains/` whose engagements match the deck (today `data-platforms`, the
   default, for data-platform, analytics and AI/ML work), or `none` when no file fits — then
   the narrative agent works from the brief and the source notes alone. Write it as the
   brief's `Domain:` line and state the choice in the intake summary (*"narrative domain:
   data-platforms"*) so the user can correct it in the same reply.

10. **Speaker notes** — off by default and never asked: write `Speaker notes: no` unless the
   user asks for presenter or speaker notes, then `yes`. With `yes`, deck-narrative writes a
   `Notes:` line per content slide (what the presenter says that is not on the slide) and the
   designer puts it in a hidden `<aside class="notes">` that the PPTX export turns into
   presenter notes; PDF and HTML never show it.

11. **Flow** — ask only when no answer is implied: *"How should this deck be built? (a) Step by step, with you on the
   story and the plan: the standard flow, for executives and client decisions. (b) The whole deck as soon as possible once you
   have approved the story: the fast flow, with the same checks and critics. (c) A daily deck: the cheapest, about $3 of
   model calls for ten slides, with simpler motion and one critic."* Leave out (b) when this agent runs no sub-agents, and (c) when
   `--set-flow daily` is refused. Before the skeleton is recorded: `imprimatur next --deck-dir <deck> --set-flow fast`
   (`references/fast-flow.md`) or `--set-flow daily` (`references/daily-flow.md`; skip question 12). No answer: standard.

12. **Models** — ask only when `imprimatur next` offers it (this agent can choose a model per role),
   once, with the other questions. Fill in the model names and the measured result from its note:
   *"Which models should build this deck? (a) <top> for everything, the default. (b) Our recommended
   mix: <top> for the story, custom drawings, motion and the blind and motion critics; <middle> for
   charts, tables, dense slides and the design critic; <light> for simple slides, the brand audit and
   exports. <what was measured>. (c) Your own pick for any of: story and art direction, simple slides,
   charts and dense slides, custom drawings, motion, critics, audit and exports. What you don't name
   stays as recommended. Other combinations are not measured; we would keep critics and motion as
   recommended. With (b) and (c) a slide whose fix fails moves up one model, unless it is on <top>
   already. The model of this session is your app's own setting."*
   (a) or no answer: `imprimatur next --deck-dir <deck> --set-models strongest`; (b): `--set-models
   mix`; (c): `--set-models custom --model motion=<model> --model simple-slides=<model>`, one
   `--model` per kind of work named. For (b) and (c) `references/model-mix.md` applies.

Example: *"Got it. Before we start — will the client team be mostly executives, technical
leads, or mixed? 8, 12 or 15+ slides? What are the non-negotiables (e.g. 'show current SAP
pain', 'prove ROI in 18 months')?"* Do not proceed on a vague brief; five minutes here
saves thirty of rework.

## The deck idea, its anchor and the swap test

A deck without an idea is a template with a client's name on it. Write three lines into
`deck-brief.md` § Idea before the skeleton:

- **Deck idea** — one sentence: the angle only this deck can take. *"PharmaCore's batch
  release waits a night for its data; the platform gives QA that night back."*
- **Anchor** — the specific fact about this audience, client or situation the idea depends
  on: a number they live with, a constraint only they have, a decision on their calendar.
  From the context answer and `source-notes.md`, never invented. *"QA signs off batches only
  after the 22:00 SAP BW load."*
- **Swap test** — put another company's name in the idea. If it still works, it is a style
  ("a modern data platform for a modern pharma company"), not an idea: go back to the anchor
  and rebuild. Record the result as `breaks — <why it stops working with another name on it>`.

The plan check refuses the plan at 4a while any of the three is missing, still the
template placeholder, or the swap test does not read `breaks`. A status update or an internal
readout has an anchor too — the one number or decision this period turns on. The narrative
agent runs the same test on the arc and on every title (`roles/deck-narrative.md`), and
design-crit names a title that would pass unchanged on a competitor's deck (framework 4).

## Source materials — delegate the reading

Never read a PDF, DOCX, PPTX or VTT transcript into your own context: a 2.5 MB PDF is
the single largest tool result ever seen in an orchestrator transcript, and it stays in
context for the rest of the session. Instead start the **`source-extract` role** (`{PLUGIN}/roles/source-extract.md`) with the
file paths; its brief carries this instruction: *extract the facts, figures, quotes and
named entities a deck could use, with a citation (file + page/slide/timestamp) on every
line, and write them to `<deck>/Input/source-notes.md`; a quote is stored with what it is
about, an event with its date, a term with its definition; 6 KB for up to four sources, 0.5 KB
more for each further one, 16 KB at most; do not interpret. Tables go to their own file, `<deck>/Input/source-tables.md`: up to 6 KB, copied
as tables (never as sentences), and the extract names every table it left out.*
`python-pptx` / `python-docx` are installed for it; `markitdown` is not assumed
— it should check before reaching for it. You read `source-notes.md` and the tables file
(both small); the narrative agent reads them too and may open the raw sources itself when a
fact or a table it needs is missing; whoever takes a fact from a raw source (you included, after
an answer from the user) adds it to the notes, or the audit cannot trace it. Why: on a real deck
of 23 sources (2026-12-22) a flat 6 KB cap dropped dates and a definition the slides needed, and
one quote reached the approved storyline without the heading that said what it was about.

## External content vs internal design mechanism — a boundary you hold all pipeline long

Everything a deck needs falls into one of two buckets, sourced by different people.
*External content* — client facts, logos, quotes, verified data, screenshots, the source
materials above — the pack cannot contain any of that; gathering it is your job. *Internal
design mechanism* — which template a content shape maps to, whether the pack ships a
component for it — belongs to whoever has actually looked at the pack: you at phase 4a via
`imprimatur inventory` + `content-shape-map.md`, and the designer when it escalates. On a
real deck a shallow `find -iname "*map*"` over the pack came up empty, an external map
image was pasted in, and the host template already carried a purpose-built native
component. If you suspect the pack lacks something, say so in the plan and let the designer
confirm from the anatomy doc; never assert the negative yourself and substitute an
external asset.

## Set the taste dials

Default them, then surface for confirmation (`taste-dials.md` has the full table):

- **Density** (`sparse` / `balanced` / `dense`) — from audience: executive → sparse, mixed →
  balanced, technical → dense.
- **Variance** (`low` / `medium` / `high`) — from outcome: pitch / capability brief /
  Executive Readout → high, status update → medium, internal update → low.

One line: *"For an executive pitch I'd set density **sparse**, variance **high** — want it
denser or more uniform?"* The dials are how this pipeline prevents its #1 failure mode
(a monotonous wall of card slides); whatever is agreed is the source of truth. Record the
agreed dials in two places: the `Density:` and `Variance:` lines of `deck-brief.md`, and
`deck-state.json` → `dials` (`{"density": "sparse", "variance": "high"}`). The plan check
reads the state first and the brief second, prints which one it used, and warns when they
disagree; with neither it falls back to medium.

## Write the two files

- **`deck-brief.md`** from `templates/deck-brief-template.md`, in the deck folder, before the
  narrative handoff: intake + dials + anti-references + per-deck voice + the `Motion:`,
  `Domain:` and `Speaker notes:` lines, so
  narrative, designer and design-crit read the same locked intent instead of re-deriving it
  from chat.
- **`deck-state.json`** gets the runner once (`imprimatur next --deck-dir <deck>
  --set-runner subagents`, or `sequential` on an agent that cannot start a fresh agent per role)
  and the deck-level `motion` field at the same moment
  (`{"enabled": false}` or `{"enabled": true, "transition": "crossfade", "steps": false}`);
  assembly and choreography read it, with the brief's `Motion:` line as fallback.
- **`design-decisions.md`** from `templates/design-decisions-template.md`, title filled,
  otherwise empty. Phase 4a fills the plan into it; the slide log updates it per slide;
  design-crit and every fresh designer read it. It is the durable record that makes
  parallel chunk agents and a resumed session behave like one designer.

## Fast-track for small internal decks

The full ceremony (separate skeleton approval, review-harness offer) is sized for
client-facing pitches. Fast-track applies only when **all three** hold: the deck is
**internal**, AND variance is **`low`**, AND it has **7 or fewer slides**. A client-facing
deck never fast-tracks, however small. When it applies: present intake summary + skeleton in
**one** message for a single approval, and at §9 offer a plain "look at the preview and tell
me what to change" instead of generating the click-to-comment harness (generate it if the
user asks or has more than a couple of comments). Skipping the harness must be a **recorded
decision, never a drift**: say *"fast-track applies (internal, variance=low, N≤7)"* and set
`"review": { "fast_track": true }` in `deck-state.json` — `export_gate.py` blocks an export
with neither a review round nor this record. What does **not** shrink: the gates — static
check per write, batch QA per chunk, both audits, and export still requires explicit
acceptance with zero open comments.

## Done when

- [ ] Audience, outcome, length, context, must-haves locked; anti-references captured or explicitly skipped
- [ ] Motion decided (yes · transition · steps/auto, or no) and recorded in `deck-brief.md` **and** `deck-state.json` `motion`
- [ ] Deck idea, anchor and swap test (`breaks — …`) in `deck-brief.md` § Idea, confirmed with the user
- [ ] Taste dials defaulted, stated, confirmed
- [ ] Sources (if any) extracted to `Input/source-notes.md` by the source-extract role — not read by you
- [ ] `deck-brief.md` and an empty `design-decisions.md` written to the deck folder
- [ ] User confirms readiness for structure planning
