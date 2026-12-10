| slide | verdict | top finding (framework / tell) | fix |
|---|---|---|---|
| 01 | PASS | — | — |
| 02 | REVISE | title is a label "Current situation" (4), so the planned focal "every order is a day old" is missing | "The 05:00 load means every 06:00 fresh order runs on yesterday's sales" |
| 03 | PASS | minor: the caption runs three sentences where the pack's Do asks for a one-line caption; "Fresh is where a day-old order costs the most" explains the slide (9) | caption: "of fresh lines are empty at store open, twice the ambient 2.0%. Trailing 13 weeks, all 140 stores." |
| 04 | REVISE | card-in-card (tell): the bordered "What the manager sees" box sits inside the bordered pilot panel and repeats its second bullet (7) | delete the inner box (lines 109–112); the after panel keeps two bullets |
| 05 | PASS | — | — (centred on purpose, deviation logged) |
| 06 | REVISE | hero-less / symmetric-grid crutch: four equal columns, so the planned focal "Drafted order" does not lead (1); the title is set at `text-acme-h2`, the same tier as the column heads (2) | set the "Drafted order" heading in `text-acme-primary` and leave the other three ink; restore the title to `text-acme-title` and shorten it: "Managers keep their screens; four things change in their morning" |
| 07 | REVISE | accent with two meanings (tell): step 04 "Send" has a filled `bg-acme-primary` pill reading "Runs on its own", but the legend and the locked accent reserve the blue fill for "a manager decides" | line 123: switch to `border border-acme-rule text-acme-muted` like steps 01–02; minor: the 01–04 numbers set at title size in `primary-mid` compete with the approval step (8) |
| 08 | REVISE | the statement contradicts the plan and the brief: "Pilot shelves ran as empty as the rest… did not move", where the result is 4.1% → 2.3%, and the planned focal "the drop to 2.3%" is absent (4) | "In the twelve pilot stores, fresh stock-outs fell from 4.1% to 2.3%" with "2.3%" in `text-acme-primary`; supporting line: "Eight weeks of hourly orders. We ask to move all 140 stores to the hourly feed." |

Deck-level: plan_check.py → PASS (VARIANCE=low, 8 slides; breathers 01-cover, 03-divider)
Deck-level tells: 06–07 run the same four-up grid at the same x positions and repeat the same facts (drafted at 05:30, approval by 05:50). Cheapest fix: cut 06's "Drafted order" and "Earlier sign-off" columns, which 07 already shows, leaving two columns on 06. The ask is a brief must-have but appears only on the cover; carry it in 08's supporting line (above).
Verdict: deck-level REVISE (02, 04, 06, 07, 08)
