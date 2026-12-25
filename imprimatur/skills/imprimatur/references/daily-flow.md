# The daily flow

One command from the approved story to a checked deck, about $3 of model calls for ten slides on the strongest
model. It starts no agents: every step is one question to the model, asked by a script. Set at intake with
`imprimatur next --set-flow daily`. It works where the agent's adapter has a `one_call.py`; elsewhere
`next` refuses it.

| | Standard, fast | Daily |
|---|---|---|
| Drawing | a designer that looks at its slide while it draws | one call per slide, one repair after its check |
| Motion | labels, and scenes written by an agent where the thing moves | labels only, planned by script |
| Critics | slide or design critic, brand audit, blind critic, motion critic | one critic for all pictures, a second look at what it sends back |
| Checks | every rule, every motion check, the export door | the same |

**Choose it** for everyday decks: a status, an internal briefing, a first version to talk about. **Take the standard
or the fast flow** when the deck is for executives or a client decision, or when motion has to carry the argument.

## Before it

Phases 1 and 2 as always, then `{DECK}/approved-story.md` as `fast-flow.md` § Before it describes, then
`--record skeleton-approved`. The question about models (intake 12) falls away: the run draws on the strongest model;
`imprimatur daily --model M` names another.

## The run

Step 4d: `imprimatur run 4d --deck-dir {DECK}`, in the background; ten slides take 10 to 20 minutes. It writes the contract,
draws once what several slides show, draws and checks every slide, asks the critic, repairs, assembles the deck, plans the
motion and runs the whole-deck checks. Give the user at once:

- every `ASK THE OWNER` line (a question only they can answer) and every `SPOKEN, NOT SHOWN` line (approved words no slide shows), word for word;
- at the end the link to `index.html`, the cost line, and the slides under `LOOK YOURSELF AT`.

A slide is logged `approved` when the critic passed its last version and every check finds it clean. Any other
stays open: a slide repaired after the last look has been judged by nobody. Show it to the user first; it is approved on their word.

What stands is not paid for again: a second run starts where the first stopped, and only the critic is asked anew. To redo a
step, delete `contract.json`, `marks/` or `work/`. `LEFT` lists what a check still finds; fix it as in every flow
(`fix-routing.md`) and run the check it names. No gate is looser here: a deck with findings does not pass 7b or the export door.

## After it

Step 7 (assembly on record), 7b (the motion checks, including the determinism run), 8 and the review follow as always, without the
motion critic. `imprimatur run` does 7 to 8 by itself. The user's comments at the review go to a `deck-designer`, as in the standard flow.
