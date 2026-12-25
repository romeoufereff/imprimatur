# Motion Thesis Template

`motion-thesis.md` lives in the deck folder beside `narrative-outline.md`. It is the deck's one
motion idea, written once, before any slide is built, so that motion is directed as one deck
and not as eleven separate entrances.

- **deck-narrative, phase 3** — writes it from this template, after the outline, only when
  `deck-brief.md` says `- **Motion:** yes …`. A deck without motion has no thesis.
- **motion-director, §7b** — serves it: the cut direction, the bookends, the carry pairs, the
  hold before each slide's point and the per-slide order below.
- **motion-crit, §8** — judges the deck against it (the deck-level row) and flags a deck
  that carries nothing without the reason written here.
- **`imprimatur next`, §7b** — reads the `Moves:` line: the slides the motion director writes a scene
  for. The others play the scene a script makes from the designer's labels.
- **`story_score.py`** — reads the `Motif:`, `Cut:`, `Close cut:`, `Carry:`, `Echo:` and `Parts:` lines and
  the per-slide table, and names a pair or an echo the slides do not carry.

**The shape is fixed** and short (≤ 2 KB): the key lines are parsed, one per line, exactly as
below. No prose paragraphs; the per-slide table is one row per slide that carries a point.

---

```markdown
# Motion Thesis — <Deck Title>

Motif:      <one word: descent | assembly | convergence | build-up | …> — <one sentence that ties it to the deck idea in deck-brief.md § Idea>
Cut:        <push | push-depth | whip-pan>:<down | up | left | right> — <why this direction is the motif>
Close cut:  <the cut into the closing slide, e.g. push:up or crossfade> — <how the close answers the cover>
Opens:      <how the cover opens: what moves first and why it is the motif's first image>
Closes:     <how the close comes up: it echoes the cover and arrives line by line>
Carry:      <NN-a.html → NN-b.html: the thing (the same words at the same size, or the same shape at the same size)>
Carry:      <a second pair (at least two, at most three in all), or none — <why no second fits>>
Echo:       <the cover element the close repeats, the same words or shape at the same size> | none — <why>
Parts:      <part> <how it builds>; <part> <how it builds> … (stripes wipe-right line by line, top to bottom; pills spring one by one, left to right; strokes draw from their left end) | none — <why>
Moves:      <NN> — <the thing, from where to where>; <NN> — … (at most four: the slides whose point is something that moves) | none — <why>
Hold:       0.3–0.5 s of stillness before each slide's point

## Per slide

| # | Point | Recipe | Order |
|---|---|---|---|
| 3 | <the slide's point in a few words> | <comparison | kpi-row | split | table | process-loop | timeline | quote | close | diagram> | <the beat order, point last: "frame → benchmark falls → ours peels away → hold → gap bracket"> |
```

**Rules for each line.**

- `Motif:` — one idea for the whole deck, taken from the deck idea, not from the pack ("descent"
  for a deck about diving deeper, "assembly" for a platform built piece by piece). If two words
  are needed, the motif is not chosen yet.
- `Cut:` — one cut type and one direction for every cut that moves. `dir` is the way the viewer
  travels: `down` sinks (the new slide comes up from below), `up` surfaces (it comes down from
  above), `left` / `right` move along the horizontal (the new slide comes from that side). A
  `Link: and-also` cut may stay a crossfade (it has no direction); no cut moves against the motif.
- `Close cut:` — the one exception besides the cover: the close may answer the deck's direction
  (surfacing after a descent is `push:up`), or settle with a crossfade.
- `Carry:` — one to three pairs that pass the engine's carry rules (`references/motion.md`
  § An element that travels across the cut: same words at the same type size, or the same shape
  at the same box; a thing that rests in the same place on both slides is a "stay-put" carry).
  When the deck has none, write one line `Carry: none — <the reason>` ("no element is the same
  on two neighbouring slides; the divider titles change size"). A missing reason is a finding.
  Plan at least two: a shared element cannot be added once the slides are built, so the pair
  goes on both slides' briefs (`Carry:`, one id) and the designers build it identical and mark
  it `data-carry` on both slides. `story_score.py` names a pair the slides do not carry.
- `Echo:` — the close's answer to the cover: one thing of the cover (its line, its motif image)
  repeated on the close at the same size, on the closing brief as `Echo:`, marked
  `data-echo` on both by the designer; or `Echo: none — <why>`.
- `Parts:` — the deck's one part grammar: how each kind of part a multi-part SVG is drawn from
  (a code stripe, a pill, a dot, a stroke, a bar) builds, in reading order, the same on every
  slide that shows it. A multi-part drawing never arrives as one fade. Written by the narrative,
  completed by the motion director when a slide shows a part the line does not name;
  `Parts: none — <why>` when no slide draws one. `motion_harness.py` names a drawing that fades
  in whole (GROUP FADE), like parts that land at once (SERIES AT ONCE) and a part brought in by
  different effects on two slides (PART GRAMMAR).
- `Moves:` — the slides whose point is something that moves, each with the thing and its way ("6 — the
  hot trailer leaves its place in the queue for the dock"). Everywhere else the parts appear, grow,
  are drawn and counted in the order of the table below, made by a script from the designer's
  `data-part` / `data-beat` labels. At most four; `Moves: none — <why>` is a full answer.
- `Hold:` — the default stands unless the brief's voice asks for a faster room (never below 0.3 s).
- **Per slide** — every slide whose point is told by a visual or an order (chart, diagram, map,
  timeline, KPI row, table, process). The recipe comes from `references/motion.md`
  § Story recipes; the order is the beat order the designer labels (`data-beat` 1, 2, 3 …) or the director stages, the point last. Title-only
  slides (a divider, a one-line thesis) have no row: the auto plan is right for them.
