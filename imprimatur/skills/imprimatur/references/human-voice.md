# Human voice

How the words on a slide come to read as if a person in the room wrote them. Read by
`deck-narrative` while planning, by `deck-designer` when it sets copy, by `design-crit` when
it judges it. The countable part is `{PLUGIN}/scripts/check_copy.py`; this file is the part
no regex sees.

## Why it is decided in the plan, not in a polish pass

The StoryScope study (COLM 2026) had a human author and five models write to the same 10,272
prompts and scored every text on 304 features. Two results shape these rules:

1. **The difference is in the decisions, not the words.** With every style feature removed,
   the choices alone still told human from model 93 % of the time, and editing out cliché
   moved detection from 95.5 % to 93.9 %. Swapping words at the end changes almost nothing.
   What to say, what to leave out, where to start and how to end are settled in
   `narrative-outline.md` or not at all.
2. **Models converge; people scatter.** All five models landed in one tight cluster. A deck
   that applies every rule below, the same way, on every slide is a new template.

The study measured fiction. Each rule here carries one finding over to a business deck by
analogy; none of them overrides a brief's `voice` or a pack's house style.

## The questions, asked while the outline is written

**Meaning: trust the room.**
- Does any line explain what the slide means? A takeaway strip under the content, "this
  highlights the importance of clear ownership", a closing slide of lessons. The title is
  the claim and the body is the evidence; nothing third tells the reader what to conclude.
  "We lost three weeks because nobody owned the mapping file" is the slide. The sentence
  about the importance of ownership is not.
- Is everything in service of one tidy case? Keep the number that cuts against it, the risk
  with no mitigation yet, the question nobody has answered. A deck with no loose end reads
  as a brochure.

**Shape: do not follow the template.**
- Is this agenda, context, three pillars, benefits, next steps? Start where it is
  interesting: the outcome, the worst week, the number, the thing someone said.
- Are there three of everything? Count the content. Two reasons are two reasons, five steps
  are five. `Density:` follows the material, never the card grid.
- Do the stakes climb? Let at least one slide show something that went wrong or could, and
  let the slide types change (a number, a quote, a timeline, a failure), not four card grids.
- Does the deck end on a recap? End on the ask, or on the open decision.

**Weight: admit the mix.**
- Name the trade-off, the cost, where the recommended option is weaker, what we would do
  differently. A proposal in which we are simply right is the least believable kind.

**The world: name things.**
- "A major client", "leading tools", "significant savings" become the name, the system, the
  date, the figure. Only from `source-notes.md`, `source-tables.md`, the intake or the transcript. What is not
  known is never invented: leave a slot such as `[which system?]`, at most two or three in a
  deck, and flag each one to the orchestrator as a question.

**The reader: talk to them.**
- Write to the people who will sit in the room. "You wait until morning for yesterday's
  numbers" is allowed in a title or an ask, and so is "we" for the team making the offer,
  unless the brief's `voice` or the pack asks for the third person.

**Register: let it move.**
- Titles differ in length and form. One can be four blunt words. A question is fine when it
  is one the deck really leaves open, never one the next line answers.
- State judgements plainly when the source gives them: late, expensive, nobody owned it.

## Not every rule, every time

Pick three or four deliberate departures for this deck and write them on the outline's
`Voice:` line ("opens on the failed cutover; names the three systems; closes on the open
budget decision; second person in titles"). Choose different ones for the next deck. Leave
the rest of the deck alone.

## A device you did not write

The copy lint budgets rhetorical devices per deck, contrast frames ("X, not Y", "Not X. Y.")
included. It leaves out a contrast frame the deck was handed: its sentence stands word for
word in `Input/source-notes.md` or `Input/source-tables.md`, or on the `Required text:` line
of `deck-brief.md`. So:

- Quote it exactly. A reworded quote is your sentence and counts.
- Wording the user requires goes on the brief's `Required text:` line, in their words. Never
  add a line there (or to the sources) to get your own phrasing past the budget.
- Anything else over budget: rewrite it. If the owner wants it kept, that is a waiver in the
  deck's `waivers.json`, on their word, with their reason:
  `{"check": "copy.device.contrast-frame", "slide": "deck", "target": "×3", "reason": "…", "by": "owner"}`
  (`target` is the count the finding prints, so a fourth use is not covered).

## On the slide

The designer sets copy from the brief; it does not invent any.
- A bullet is a fact with its content in it, not a statement that something matters.
- Keep bullets uneven when the facts are uneven. Do not pad a list to three or trim it to
  three, and do not recast every bullet into one grammatical mould.
- Labels, captions and legends name the thing ("Order-to-cash, SAP ECC"), not its category
  ("Core process").
- Figures are copied character for character from `Key data:`.

## In a rewrite (review round, a foreign deck)

Diagnose first: the three to five strongest tells, structural before surface. Change as much
as was asked for. "Make it sound less generic" licenses cutting the takeaway line, reordering
and naming; "fix the tone" does not. `fact_record.py` holds every title, figure and name.

## The surface pass, last and short

`check_copy.py` counts what can be counted: banned filler, stock vocabulary, vague
referents, unmeasured "significant" claims, contrast frames, signposts, takeaway lines,
colon reveals. Its warnings are prompts to reread a line, not a score to drive to zero.
- Replace, do not just delete: a dash usually wants a full stop.
- Prefer the plain word to a rarer synonym; a thesaurus swap is its own tell.
- The client's own words stay, even when they are on a list: the pack allows them under
  `copy`, or the owner records a waiver.

## What this is not

Not a licence to fabricate: specificity comes from the user's real facts. Not a checklist to
max out. Not a way past a detector; it is a way to a deck that sounds like its author.
