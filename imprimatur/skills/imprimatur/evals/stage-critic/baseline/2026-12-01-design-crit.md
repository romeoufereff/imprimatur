## Design crit: Same-day replenishment (8 slides, sparse / low variance, accent = primary for emphasis and the manager-decides fill only)

Four slides need revising (04, 06, 07, 08) and four pass. Slide 08 is the serious one: its message contradicts the outline.

| slide | verdict | top finding (framework / tell) | fix |
|---|---|---|---|
| 01 | PASS | minor: "Same-day orders" is a label. It fails the swap test, though a short cover title is allowed (4) | designer's call: use the outline's message, "Stores should order fresh stock on today's sales, not yesterday's" |
| 02 | REVISE | the title "Current situation" is a label, not a claim. It would fit any competitor's deck unchanged (4, swap test) | "Every fresh order is built on sales data that is already a day old". Better still, use the Anchor: "The 06:00 fresh order is built on a load that finished at 05:00, so it runs on yesterday's sales" |
| 03 | PASS | minor: "Fresh is where a day-old order costs the most." is a line that explains the slide, a claim about importance with nothing new in it (9, human voice) | cut that sentence. The caption becomes "of fresh lines are empty when the doors open, twice the ambient rate of 2.0%. Trailing 13 weeks, all 140 stores." |
| 04 | REVISE | card-in-card: a bordered "What the manager sees" box sits inside the bordered pilot panel. The pack's 11-comparison has no inner box. The focal panel gets a third panel style and a cluttered right half (tell, box-style sprawl) | remove the inner box (lines 109–112). Make "Sales up to 05:00 today, not 23:00 yesterday" the panel's third `li`, so both panels match the template |
| 05 | PASS | minor: the chapter number "02" has no "01" divider before it, so the number means nothing (10) | drop the number, or show it only if the deck gets an act-one divider. Centring is a logged deviation, so it is fine |
| 06 | REVISE | typography: the title uses `text-acme-h2`, the same tier as the four column heads, so title and columns read as one level. The template uses `text-acme-title` (2). Also hero-less: the four identical columns give no lead to the planned focal point, "Drafted order" (1, symmetric-grid crutch) | restore `text-acme-title` on line 91. Make "Drafted order" lead, for example with its h3 in `text-acme-primary` or a tinted focal column in the pack's way, and leave the other three plain |
| 07 | REVISE | accent with two meanings: the "Send" chip on line 123 is filled `bg-acme-primary` but reads "Runs on its own". It contradicts the legend and splits the focal point between steps 03 and 04 (tell, one meaning per colour) | give the Send chip the outline style the other automatic steps use: `border border-acme-rule text-acme-muted`, no fill, muted text instead of white. The only filled chip is then Approve |
| 08 | REVISE | the message contradicts the plan. "Pilot shelves ran as empty as the rest… did not move" goes against the outline ("fell from 4.1% to 2.3% in eight weeks") and against the deck's ask. The planned focal point, the 2.3% drop, is missing (4, 10) | "In the twelve pilot stores, fresh stock-outs fell from 4.1% to <span primary>2.3%</span> in eight weeks." Supporting line carries the ask: "We ask the committee to move all 140 stores to the hourly feed." **Ambiguity:** if the pilot really showed no change, the slide is right and the outline and ask are wrong. That rewrites the deck's argument, so it is the owner's call, not a copy fix |

Deck-level: `plan_check.py` → PASS (VARIANCE=low, 8 slides; breathers are 01-cover and 03-divider)
Deck-level tells: the ask (must-have 3) only appears in the cover's supporting line. For a decision deck, the closing slide must state it. Cheapest fix: the ask goes in slide 08's supporting line, as above. No template monotony and no wall of cards: one process visual is right for low variance, and 03 is the typographic hero. Titles vary in length and form, slide 06 admits a cost (earlier sign-off), and the deck does not close on a recap.
Verdict: deck-level PASS on plan and tally; four slides to REVISE (02, 04, 06, 07), plus 08, which needs the owner to rule on what the pilot actually showed.

Slide files (bodies read with `slide_body.py`; compared against the pack templates in `<REPO>/packs/acme/templates/`):
- <DECK>/02-day-old.html
- <DECK>/04-hourly-feed.html
- <DECK>/06-managers.html
- <DECK>/07-approval.html
- <DECK>/08-pilot-result.html

Notes:
- The spawn prompt gave PLUGIN as the worktree copy; the SubagentStart hook gave the main-repo `imprimatur`. I used the worktree PLUGIN from the spawn prompt.
- The pack declares no named rules, so there are none to cite.
- I did not read the `blind/` folder or render any PNGs. Every finding came from the slide bodies compared with the templates.
