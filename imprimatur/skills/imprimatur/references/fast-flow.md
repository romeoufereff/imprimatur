# The fast flow

One contract, then every slide at once: a builder and a critic per slide, who talk through files. It replaces
steps 3 to 4b; the approvals before it and every check, audit, motion gate and export door after it are the
same. Set at intake with `imprimatur next --set-flow fast`; it needs a fresh agent per role.

| | Standard | Fast |
|---|---|---|
| Story, plan, art direction | three roles, one after the other | one role, one file, `contract.json` |
| Slides | chunks of up to three, a slide at a time | one builder per slide, all at once, each in `work/NN/` |
| First outside eye | after the last slide | on each slide as soon as its picture lands |
| Motion | labels, then the motion director | the builder labels; it writes a scene itself where the thing moves |
| Repairs | one list for the whole deck | the critic's findings go straight to the slide's builder, who still has it open |

**Choose it** when the story is settled and the deck is wanted soon. **Stay with the standard flow** when the
story still needs work with the user slide by slide, when the agent has no sub-agents, or when only a few agents can run
at once: the time is won by all slides being built together.

## Before it

Phases 1 and 2 as always: the brief with its idea, anchor and swap test, then the skeleton, approved. The
approval matters more here, since nobody asks again before the slides exist. Write what was approved into
`{DECK}/approved-story.md`: per slide one line `N · <title as approved>`, under it the message and every word,
figure and name the user gave for it. A slide the user gave only a title for has only its title there; do not
fill it. Where the user approved the subject and left the wording to you, the line ends in `(title open)`. Then `--record skeleton-approved`.

## The contract

Step 3f. Start, **in one message**: `deck-contract` (header line and paths), and for each slide of the approved
story one `slide-builder` and one `slide-crit`, each with the header line and `Slide: N`. Builders and critics
wait for the release by themselves, so nothing is lost while the contract is written. If the agent limits how
many run at once, start the builders first, then the critics: a slide nobody picks up is judged by the deck's
last look at step 5.

`imprimatur fast release` (the contract's author runs it) refuses a contract that would be built wrong:

- a title that is not the approved one, a slide count that is not the approved count
- approved words that stand neither on a slide nor in its list of what is spoken, and approved sentences somebody reworded
- a figure on a slide that stands in no source
- "four meanings" without four names; more words, beats or points on one slide than a viewer takes in
- a shared element that is not written on both slides, with its box
- a template the pack does not have, a template used too often, no breather where one is due

After the release the author draws the deck's **cast**: at most four things that several slides show (a vehicle, a building),
once, in `cast.md`. It looks at them and hands them out with `imprimatur fast cast --go`; every builder places the same good
drawing instead of making its own from words. Slides that show none of them start at the release. If nothing is handed out
within seven minutes, builders go on from the words.

What only the user can answer comes back as `ASK THE OWNER` (dates and a length of time that disagree, counted
things nobody named, the author's own open questions). **Put them to the user at once, word for word.** The build
goes on; an answer that changes a slide is one message to that slide's builder, or a revision at step 6.

`SPOKEN, NOT SHOWN` lines name approved words the slide leaves to the speaker. **Pass them on too**: the user may want one on
the slide. They stand in `design-decisions.md`, so the brand audit does not take them for lost.

The release compiles the contract into `narrative-outline.md`, `design-decisions.md`, `art-direction.md` and
`motion-thesis.md`, so the plan check, the art check and every later role read what they always read. Change
`contract.json`, never the compiled files; once a slide is published the contract is closed.

## The build

Step 4f. Each builder reads its packet, draws the slide with its motion labels, and runs one check that covers
every rule and every frame. The first picture without a static fault goes to the slide's critic, a clean slide
goes into the deck. The critic's lines go back to the builder; the word (PASS or REVISE) is derived by a script.
At most three pictures per slide are judged, and a builder stops at fifteen minutes with what it has.

You wait; you do not open slides, pictures or packets. Meanwhile:

- `imprimatur fast status`: where every slide stands, and notes on what was not settled.
- `imprimatur fast watch`: the slides so far as a deck that plays (`work/watch/index.html`). Give the user the
  link once half the slides are in, and again when all are: this is the moment they can start to look.
- A builder that ended without `done`: start it again with the same prompt, it finds its folder as it left it.
  If its slide is published and only the farewell is missing, `imprimatur fast done N --force`.

`imprimatur run 4f` closes the step: every slide in, the motion plan of the whole deck (it joins the elements two
builders drew), then the whole-deck QA and the ambition measure.

## After it

Step 5 runs `brand-audit` and `blind-crit` on the whole deck; `design-crit` is left out because every slide had
a critic of its own. The deck's blind critic is a fresh one, and it looks for what a critic of one slide cannot
see: the same layout twice, a mark that changes its meaning, a story with a hole.

Step 6 repairs side by side too. Fixes by script first (`fix-routing.md`), as always; the rest of the merged list
goes into one file with a section `## Slide N` per slide, and `imprimatur fast revise --from <file>` opens those
slides again. Start one fresh `slide-builder` for each, in one message: each finds its list in its packet, and no
critic waits for it. Then `imprimatur run 4f` and the blind re-check of the touched slides. The cap of two rounds
stands. From step 7 on the deck is an ordinary deck: assembly, motion, preview, review, export. The motion director
is called only for a slide nobody labelled.

## What it costs

Speed comes from running agents side by side, not from fewer tokens: a slide costs its builder, its critic and
their repairs whatever the order. The machine sets the pace of the checks. When it is busy, `next` says so.
