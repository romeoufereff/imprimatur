# Motion card

`imprimatur motion-card --deck-dir D` prints this with the numbers of the deck's own personality; `--part labels`
or `--part scene` prints one half. It is all the common case needs. The whole reference is `motion.md`.

## This deck: {name}

{character}
Arrivals {ease} · moves {move} · a beat {base} s · a row {stagger} s apart · {hold} s of stillness before the point.
{text}

## labels: how a slide gets its motion

You draw the slide where its story ENDS and say what arrives when; a script makes the motion.

- `data-part="<what it is>"` on every element or `<g>` that arrives on its own. Rows of like parts are `lane-1`,
  `lane-2` … and arrive one after another. A name beside a mark is a part of its own. The title tier is
  `eyebrow`, `title`, `subtitle`.
- `data-beat="<k>"`, from 1: its place in the story. What arrives together shares k; the title tier has none.
  Three to five beats. Beat 1 is what the rest is read against: the scale, the outline, the ground.
- **The last beat is the point.** Give it the mark that proves it, not only words. It plays after the hold.
- Every visible element belongs to one part, except the pack's own page number and rules. Parts do not nest.
- The shape says how a part arrives: a bar grows from its base, a line is drawn from its start, a group of four
  or more shapes is wiped in from the left, another shape settles in, words fade just after their mark, a part
  standing on a bar waits for the bar. Draw a line from its left (or first) end;
  one that must run from right to left fades in (`data-fx="fade"`), or it is AGAINST READING.
- In one beat a mark at a line's end (or on its way), its caption and the next line wait for the pen, and an area
  waits for its trace: no extra beat for them. An arrowhead is a `marker-end` or a part of its own, never a second
  piece of the line's path (both pieces draw at once).
- `data-fx` only where the shape does not say it: `grow-x` `grow-y` `draw` `trace` (a line of data over time)
  `spring` `rise` `wipe-right` `slide-right` (a vehicle: in from the left) `fade` `fade-up` `count-up` (the one
  number the slide is about, at most one, never a number that falls).
- A slide the thesis names under `Moves:`: the moving thing is one part, drawn where it ends, with a clear lane
  behind it and a mark where it came from. Label it like the rest; an agent adds the move.

See the plan without writing anything: `imprimatur choreograph --deck-dir D --dry-run --files NN-slug.html`. It
names a part without a label, a forgotten beat, a last beat of words only.

## scene: a slide whose point is something that moves

The script's scene plays already. Start from it, change only what the point needs, hand it in:

    imprimatur scene --deck-dir D --show NN > scene.json
    imprimatur scene --deck-dir D --submit NN --from scene.json
    imprimatur measure --deck-dir D --files NN-slug.html --plan --look <folder>

- **The object goes to its place:** `{"id": "jump", "effect": "travel", "token": "[data-part='hot']", "start":
  "[data-part='slot-4']", "straight": true, "speed": 1400, "after": "queue", "gap": 0.35}`. It takes its distance at
  `speed` (px a second, 700 if not said) + 0.3 s; `dur` has no say. `start` and the token meet box centre on box
  centre: draw the mark where it came from as large as the thing itself.
  Its own arrival beat goes `with` the travel (a `fade`, `"with": "jump", "offset": 0, "dur": 0.15`), never earlier:
  it waits at `start` until it goes, and ends where it rests. Stops on the way go in `waypoints` (selectors);
  `via` lists the positions in it to pass without stopping (`[0, 2]`), never points.
- **Something stands in the way: it drives along a lane.** The same with `"along": ["#lane"]` for `straight`: a
  route drawn on the slide as `<path id="lane" fill="none" stroke="none">`. What it may cross is listed in `passable`.
- **A dot rides a line that is drawn:** `{"effect": "travel", "sel": "<where it is born>", "along": "<the line>", "r": 8, "fill": "#hex", "trail": false}`.
  Give it `fill`: without one it copies the line's own, often `none`.
- **A shape turns** (a door, a needle; never words): `{"effect": "turn", "sel": "…", "fromDeg": -35, "origin": "1412px 414px", "dur": 0.6}`.
- A row of like shapes that travels together is one `<path>`, not a group (SERIES AT ONCE).
- Time a beat by another: `after` + `gap`, or `with` + `offset`. `point` names the beat that lands last, 0.3–0.5 s
  after the rest. Everything is over in 4.5 s; the first body part is there within 0.6 s of the title.
- Every part keeps a beat. Words never scale or turn. One thing travels at a time. What moves, moves one way.
- No clean scene in reach? `imprimatur scene --deck-dir D --drop NN`: the script's version plays.

Anything else (a lap that repeats deeper, one thing becoming another, one move per key press, an explanation in
stages): `python3 scripts/motion_guide.py --index`, then `--section "<name>"`.
