# deck-motion — §7b Choreography (reference)

How a slide constructs itself when it opens, and how the deck moves between slides. Read on
entering §7b; nothing here applies to a deck that answered **no** to the §1 motion question.

## The decision is made once, at intake

| Where | Value | Effect |
|---|---|---|
| `deck-brief.md` → `- **Motion:** no` / `yes · crossfade · auto` | human record | read by everyone, fallback for the state field |
| `deck-state.json` → `"motion": {"enabled": true, "transition": "crossfade", "steps": false}` | the switch | `assemble_deck.py` picks the two-stage viewer; `choreograph.py` runs; `qa.py` gains the motion row. `steps: true` only means the viewer opens with presenter steps on (see *Presenter steps*); the steps themselves are planned for every motion deck |
| absent / `{"enabled": false}` | default | plain viewer byte-for-byte, `choreograph.py` exits 0 without a browser, zero motion tokens |

A pack without a `motion` block cannot say how its brand moves; `ds_config.py` prints
`motion: off` and the §1 question is not asked.

## What runs, in order

```
§7  assemble_deck.py --deck-dir D                 # two-stage viewer + motion/viewer.js (when enabled)
§7b choreograph.py   --deck-dir D                 # one browser launch: read structure → spec → inject
    choreograph.py   --deck-dir D --summary       # ≤ 3 KB, one line per slide — the only thing you read
§7b motion_harness.py D                           # every element, every 50 ms, against the resting slide — exit 1 on a finding
§8  qa.py --deck-dir D --json                     # + motion row: end state == static, pixel for pixel
```

`choreograph.py` loads each slide static, classifies regions with the pack's
`motion.roleSelectors` (eyebrow, title, subtitle, kpi, bar, arc, connector, chartBlock,
image; `never` = logo, footer strip, decorative washes), detects structural **groups**
(≥ 2 siblings with the same tag + class signature under a flex/grid parent → cards, columns,
list items), measures boxes and orders the beats **hierarchy-first**:

```
eyebrow → title → subtitle → containers (cards, columns) → details (text, list items, images)
→ connectors (arrows draw) → numbers (kpi count-up, bars grow, arcs draw) → EMPHASIS (pop)
```

within a tier top-to-bottom then left-to-right; a group staggers so `items × stagger ≤
staggerCapMs`; the whole entrance fits `entranceBudgetMs` (1600 by default; `templateOverrides`
give the cover more and the divider less). The **emphasis** is the last beat: the brief's
`Emphasis:` sentence matched against region text (`narrative-outline.md`), else a
`data-motion="emphasis"` element, else the loudest number on the slide. The match counts
words that name something ("the", "with", "nothing else" do not), needs two shared words
unless one is the element's whole text ("23%"), takes the title for "The title", and never
lands on an element that holds other planned beats (a grid of rows: it would arrive last and
keep every row inside it hidden until then) — it resolves to the element inside it that the
sentence names, or to nothing. A brief that names a shape with no words (a bar, an arrow)
matches nothing: mark it `data-motion="emphasis"` or set `emphasis_sel`.

### Vocabulary and variety

| Effect | What moves | Typical role |
|---|---|---|
| `fade` / `fade-up` / `fade-left` | opacity; `fade-up` adds a 24 px travel along the slide's direction (`fade-left` is that travel from the left) | eyebrow, text, lists |
| `rise` | opacity + 36 px travel along the slide's direction (+ a 1.5 % scale settle only where text may scale) | cards |
| `blur-in` | opacity + blur 10 px → 0 | titles, subtitles, images |
| `wipe-right` / `wipe-up` / `wipe-down` | clip-path reveal whose edge travels: to the right (the reading direction), upward, downward — the one on the slide's axis is the one that plays | eyebrows, titles, rows, cards |
| `words` | the title's words arrive one by one (plain-text titles only; accent spans fall back to `fade-up`) | titles |
| `lines-mask` | each rendered line of the title lifts through a clip window, lines ~80 ms apart — the calmest headline reveal; what long titles (> 8 words) take | titles |
| `grow-y` / `grow-x` | scale from the baseline / left edge | bars |
| `draw` | stroke-dash reveal | connectors, arcs |
| `grow-bar` | an SVG bar's height (width, for a horizontal bar) grows from the edge it stands on — its geometry, never a scale, so an outlined bar keeps its stroke | the bars of a marked chart |
| `trace` | a stroke is revealed along its own path; a dashed line keeps its dashes where the static chart has them | the lines of a marked chart, the stroke of an annotation |
| `sweep` | a ring or arc sweeps round from where it starts to the end of its ink | donut segments |
| `count-up` | the numeric part counts from 0; prefix/suffix stay. Only the slide's MAIN number counts (the focal quantity, else the one in the largest type) and it is done within 2 s of the slide starting; every other number arrives at its value. No zero or width padding mid-count; the digits are a function of the timeline's time, so a seek or a frozen frame shows the right number | the main kpi |
| `spring` | settles from `scaleIn` (shapes; never text in `corporate` / `premium`) with a small travel along the slide's direction, never an overshoot | cards, icons, boxes |
| `whip` | an 80 ms appearance + a whip along the slide's direction, from below by default (`power4.out`, 0.13–0.2 s) — the waterfall arrival (the hyperframes original is binary; on a projector that reads as flicker) | list items, rows, labels |
| `slam` / `snap` / `rise-rotate` | hero statements, all on the deck's hero ease: scale from `heroScale` with the blur clearing · side-snap (with a motion-blur streak only where text may scale: in `corporate` and `premium` it is the side entrance alone, from 160 px, over at most 0.45 s) · rise with a 6° settle. `slam` and `rise-rotate` transform the text itself, so they play in `playful` and `energetic` only — in `corporate` and `premium` text translates and fades and nothing else, and the choreographer plans `lines-mask` instead. **Hero budget per deck, all three (and `outline-fill`) together: corporate 1, premium 1, playful 2, energetic 3, never on adjacent slides** — enforced while planning; `check_gestures.py --deck` and `check_motion.py` fail a plan that exceeds it | cover, divider and closing titles |
| `focus-pull` | depth of field: everything already on stage blurs and dims for a beat while the focal element stays sharp, then refocuses | emphasis |
| `outline-fill` | the title's glyph outlines draw left to right, then the fill wipes in and the stroke thins away — ordinary filled text at rest; **premium only**, short plain-text titles (anything else takes `lines-mask`) | cover, divider and closing titles |
| `spotlight` | director scene primitive: a bracket or underline frame travels the sentence word by word to the emphasised word and stays; it sits there in the static DOM, so the printed slide shows it too | thesis and pull-quote slides |
| `lift` / `settle` | emphasis — only where the personality lets text scale (a nudge out of rest and back). In `corporate` / `premium` the emphasis is NO gesture: the focal element arrives last, after a hold of stillness (titles keep their place; their point is the hold). Any movement of a landed element reads as a shake | emphasis |

**Quiet emphasis in a corporate deck — what you get.** `settle`, `lift` and `pop` play only in
`playful` and `energetic`. In `corporate` and `premium` a beat that asks for one plays nothing:
the runtime skips it, so a director scene that ends on `settle` ends on its hold of stillness and
nothing else. There the emphasis IS order plus stillness: the focal element (or the beat that
holds it) arrives last, after the personality's hold (`holdMs`: 300 ms corporate, 450 ms
premium). The one emphasis gesture a corporate or premium deck plays is `focus-pull` (the
context blurs and dims for a beat while the focal element stays sharp), and a pack may switch it
off (`motion.focusPull: off`, or `motion.blur: none`), as the house pack does: then that deck has
no emphasis gesture at all. A director who wants a quiet emphasis there asks for nothing: the
order and the hold are the quiet emphasis.

**A point inside a beat (2026-12).** `data-motion="emphasis"` (or `emphasis_sel`) on an element
that is not a beat of its own — a word in the title `h1`, a line inside a card — is resolved to
the beat that brings it. In `corporate` / `premium`: that beat moves last, after the hold, where
the plan allows it (any beat but the title tier and table rows; a member of a group of three or
more leaves the group and lands last); otherwise, when the target is text, it is split out — its
parent arrives without it, and the target arrives on its own (a fade; a 10 px rise when it is a
block), last, after the hold; otherwise the summary says `emphasis=… (lands with parent)`. The
spec's `emphasis.via` names the beat that carries a target inside it. Before this the target was
recorded and nothing was built for it (a silent hold).

The table is prose; the same vocabulary as data is `scripts/motion/gestures.json` — per gesture its
roles, the personalities that play it, parameters with defaults, end-state guarantee, what it
paints and its cost class, a per-deck budget and the gestures it never shares a slide with.
`check_gestures.py` (a `validate_all.sh` stage) fails when the runtime, the choreographer or the
personality tables disagree with it; `check_gestures.py --deck D` counts a deck against it.

**Blur dial** — `motion.blur`: `none` · `subtle` (default, ≈ 40 % of the full amounts) · `full`.
Every defocus in the vocabulary (`blur-in`, the slam and snap streaks, the `focus-pull`, the
zoom-blur and whip-pan transitions) scales with it; at `none` they fall back to blur-free
gestures (`blur-in` → a short rise, `focus-pull` → a settle). Depth of field is a director's
tool for one moment, never the automatic emphasis (Roman, 2026-10-04: "too much blur");
`motion.focusPull: off` turns every focus-pull into a settle on the focal element.

**One motion language per deck (1.6.0).** The pack's `motion.personality` (`corporate` ·
`premium` · `playful` · `energetic`; explicit `motion.language` keys override it) fixes ONE
arrival ease, ONE hero ease (title-card gestures, kinetic text) and ONE move ease (on-screen
travel) for the whole deck, plus the base unit, the hold before the point and the group stagger
rhythm (`corporate` = `power3.out` / `power4.out` / `power2.inOut`, 400 ms, 300 ms, 60 ms). No
beat, scene or slide asks for its own curve: variety lives in the gesture — effect, direction,
stagger origin — never in the curve. The `--summary` opens with the `language:` line; a deck
that showed six curves read as noise (review 2026-10-10, iart / LottieFiles).

**Craft rules the choreographer enforces** (distilled 2026-10-04 from the hyperframes motion
library, whose output Roman benchmarked against): arrivals use out-eases only and never bounce;
speed carries weight (hero 0.5–0.8 s, structure 0.3–0.5,
details 0.15–0.3 — slowest ≈ 3× fastest); a group's build window stays under 0.5 s
(`stagger = min(0.06, 0.5/n)`; a rising row of cards is ordered from start, centre or edges per
slide, a row entering sideways in reading order); everything that travels on a slide shares one
axis, which comes from the slide's layout and turns after three slides the same way (§ One axis
per slide); titles are
kinetic word waterfalls with binary opacity and shrinking gaps; the one counter of a slide lands
in 15–23 shrinking, uneven steps over 0.5–0.9 s (up to 1.2 s when the counted number is the slide's
point: the beat carries `point: true`), in tabular figures while it counts where the face
has them (growing as it counts only where text may scale); draws overlap ~75 %; nothing starts at t = 0 (0.15 s offset); the hero is on screen by 0.5 s; and ONE ambient motion per slide, varied across slides (camera push,
drift, a slower push, stillness). Added in 1.6.0 from the review of iart-ai, LottieFiles and
Motion: **a reading beat** — the emphasis starts `holdMs` after the last beat has LANDED, never
over an arrival (the hold is added to the budget, not squeezed out of it); **the 1/3 rule** — at
most a third of the animated elements move at once (the `moving=peak/total` column; the
waterfall loosens up to three times before anything is shortened); **one counter per slide** —
only the main number counts, it ends within 2 s of the slide starting (never before the card
that holds it has set off; when that leaves no room it simply arrives), and the caption under it
lands after the count settles; **the travel clamp** — the runtime measures every text line on
the resting slide and shortens a mover's travel (a `whip`'s 36 / 48 / 70 px, a rise, a fade-up)
until the path its own lines sweep stays clear of every line already on stage when it sets off: a
number never rises through its own caption, and a staggered list keeps its travel because the
item below is not there yet; **follow-through** — a cinematic card's heading, body and
icon settle a beat after the container (`motion.followThrough`, default on); **rows inside a
panel** (2026-12) — after the group pass the classifier looks inside each of two big sibling
panels (a card group of one or two members; in a row of three or more cards a list is the card's
body and arrives with it) for a stack of three or more same-signature rows (block siblings with text, each under the one before, left edges
aligned, at least half the panel wide: an item / reason grid, a list of hubs): they are a nested
list beat that sets off once its own panel is 60 % of the way in and cascades row by row (two
panels with five rows each planned one beat before); **entrance–exit
continuity** — a cut that moves sideways decides where the slide's elements come from (a push or
a whip-pan → everything enters from the right, along it); **grid cascades** — a card grid staggers in reading order with a third of
a step added per row, a group over eight by distance from its reading origin; **dark slides**
move 15 % less (travel and defocus); defocus is capped at 10 px whatever the blur dial says, the
viewer's stage blur at 4 px.

**Scale budget (Roman, 2026-10-10: "too much zoom in / zoom out, and at the end of the motion
the element looks like it flickers").** A scaled text element is re-rasterised every frame and
snaps to crisp pixels when the scale ends; the focal-element probe measured that snap at 6–15
MAE in the last 700 ms (0.000 at rest). The personality therefore carries `scaleIn`,
`heroScale` and `textScale`: `corporate` and `premium` never scale text — `settle`/`pop`
become the same 8 px lift, counters do not grow, `rise` has no scale — and shapes settle from
`scaleIn` (94 %) instead of popping from nothing; `slam` (scale from `heroScale`) and
`rise-rotate` (a 6° tilt) are not planned there at all — the 1.12 slam that 1.6.0 kept as a
written exception is gone (2026-12); the director's `pulse` and the travel visit's acknowledgement are no-ops there, and an SVG
node whose own `transform` carries a scale, rotation or matrix arrives by opacity alone (GSAP
re-serialises such a transform and drops the native scale — slide 13's icon sat 44 MAE off until
the restore). Word splits are inline spans moved through `top`, pixel-identical to the static
title, restored the moment the entrance completes. The same rule holds for the cut: a stage
that carries text is scaled only where the personality lets text scale. In `corporate` and
`premium` a `zoom-blur` or `zoom-through` — from a `proof` link, a template override or the deck
default — is planned and played as a crossfade, `light-leak` loses its 2 % scale-in and
`push-depth` its 6 % scale-out (`window.__DECK.scaleStage`, written by `assemble_deck.py`). `premium`, the calm personality, also takes
no cut that blurs or dims text on the way: a `whip-pan` (a 12 px blur over both stages) is planned
and played as a crossfade and a `push-depth` (the slide being left darkened to 70 %) as a `push`,
whatever asked for it — a `but` / `new-act` link, a template override, a deck-state cut
(`CALM_CUTS` in `choreograph.py`; corporate keeps both). `motion_probe.py` prints a `FOCAL element`
line (the emphasis target at full resolution) — judge an emphasis by that number, never by the
whole-frame mean, which hid a 14 MAE flicker behind 0.018.

**Groups and ownership (slide 16, 2026-10-10).** A sibling with a different class but the same
tag and a similar box (the highlighted card) joins the card group — alone it never animated and
sat on stage from frame one. An ordinal number inside a card ("1"…"6", "01") rides with the
card's follow-through, never as a late numbers beat; only quantities count up. Follow-through
never touches a child another beat owns (a counting KPI, a bar): two tweens on one opacity made
the number appear, vanish and reappear.

The pack binds each role to one effect **or a list**. With `motion.variety: rotate` (default)
the choreographer turns the list with the slide number and never repeats the previous slide's
choice for the same role, so two consecutive slides construct differently; `fixed` takes the
first entry everywhere (a brand with one gesture). Override per deck with
`deck-state.json` → `motion.variety`. Bespoke SVG diagrams are read too: boxes become
`svg-card` groups (by parent), labels `svg-text`, stroked paths with a marker (own or
inherited) connectors, dashed arcs `arc`; tables give a header beat and one staggered `row`
group. The `--summary` line shows the chosen effect per beat (`card×3:rise`).

### One axis per slide

Everything that **travels** on a slide travels along ONE axis, in ONE direction (2026-12). Before,
a rotating table sent the cards one way and the text another, and half the gestures ignored it (a
wipe always swept right, a whip and a spring always rose): one slide could mix a wipe to the
right, a rising title and text sliding in from the left. A transition should have one direction,
its elements moving together along a primary axis; motion that splits a slide's elements into
unrelated directions tells the viewer they are unrelated.

**What travels.** A gesture travels when its content moves or is revealed along a direction: a
translate (`fade-up`, `rise`, `spring`, `whip`, the short travel a number arrives on), a wipe
(its edge sweeps), a kinetic title (words and lines move through `top`). A fade, a defocus, a
`draw` along its own path, a bar growing from its baseline and the parts of a marked chart do not,
and are left alone; so are a director's scene beats and an emphasis gesture. `dir` on a beat says
where it comes from: `up` (from below — it rises), `down` (from above), `left`, `right` (from
that side). `gestures.json` carries `travels` per gesture.

**Where the axis comes from**, in this order:

1. **The cut**, when the cut itself moves sideways: after a `push` or a `whip-pan` everything
   enters from the right, along it. A crossfade, a push in depth or a zoom has no axis of its own.
2. **The slide's hero gesture**, which keeps its own rules: a `snap` comes from the side, and the
   rest of the slide follows it in from the same side.
3. **The layout** — the slide's main repeated structure, the group that covers the most of it:
   columns standing side by side arrive along the **horizontal**, stacked rows and lists along
   the **vertical**; a grid, a single block or a slide with nothing repeated is **free**
   (vertical first).

**Which direction.** The calm one — a rise, or an entrance from the left, which is the reading
direction — until three slides in a row have used it. The fourth turns
(`choreograph.AXIS_STREAK` = 3): a row of columns enters from the right, a list descends, a free
layout takes the other axis. A slide on which nothing travels has no axis and breaks a run. A
`--files` re-run starts from what the neighbouring slides already use, on both sides
(`motion.json`), as the hero budget does. Only a cut, a hero gesture or a slide's own
`motion.dir` may extend a run past three.

**How each role follows.** The rotation still picks the role's variant; a variant that does not
fit the slide's direction is replaced by the role's next one that travels along it, else by a
plain travel (`fade-up`), else by a fade:

| On a slide that … | titles | eyebrows | cards, rows, list items | text, numbers |
|---|---|---|---|---|
| rises (`y/up`) | the kinetic reveals (`words`, `words-mask`, `lines-mask`) | fade | `rise` / `spring` / `fade-up` from below; `wipe-up` on a short block | `whip` / `fade-up` from below |
| descends (`y/down`) | the same, from above | fade | the same from above; `wipe-down` | from above |
| enters from the left (`x/left`) | `wipe-right` — a headline is revealed in reading direction, not slid | `wipe-right` or fade | from the left, in reading order; `wipe-right` on a row, a list item or a chevron — never on a card (a sideways edge would cut every line of its text mid-word at once) | `fade-left` / `whip` from the left |
| enters from the right (`x/right`) | a short travel from the right | fade | from the right | from the right |

Columns entering from the left keep their travel inside the gap to the column before them, as a
stack of cards does.

**Checked three ways.** The plan: `choreograph.py` records `axis` on every spec (`axis`, `dir`,
`from`: `layout`, `streak`, `cut`, `hero` or `deck-state`) and the `--summary` opens with the
deck's distribution and longest run. The checkers: `check_gestures.py --deck D` and
`check_motion.py` (in `qa.py`) fail a plan whose travelling gestures use two axes or run both ways
along one, and a slide that makes a fourth in a row although it could have turned — a deck
choreographed by an older engine fails here until `choreograph.py --deck-dir D` is run again. The
picture: `motion_harness.py` reads, at every sample, each moving element's own translate against
the resting slide, an inline `top` / `left` and the side a clip is still closed on; an element
travels from 3 px, and a slide whose elements do not share one direction is **MIXED DIRECTION**.
Every run ends with the deck's directions, how many slides mix and the longest run.

**A director's scene is exempt** (2026-12-04): whatever its beats (`role` `scene` / `visit`, and
its emphasis) move does not count in either check — the harness takes each beat's elements as the
runtime resolved them before a travel token shifted the SVG — while the auto-planned beats beside
it (eyebrow, title, the text outside the scene) must still share one axis. In a run the slide
counts with the axis of those auto-planned beats, or as none when they do not travel.

### Levels: `auto` and `cinematic`

`motion.level` in the pack (deck override: `deck-state.json` → `motion.level`):

- **auto** — the entrance only: hierarchy-first beats inside `entranceBudgetMs`, then the
  slide rests.
- **cinematic** — what a presentation should feel like. Pacing becomes a waterfall (each beat
  starts well inside the previous one, gestures 25 % slower, budget × `cinematicBudgetFactor`);
  groups get **parallax** depth (members travel different distances, containers further
  than labels); titles may arrive as **masked words**; and while the slide is on screen an
  **idle** timeline runs: a slow **camera** push toward the emphasis (the content wrapper
  scales to `idle.camera.scale` over `idle.camera.durationMs` with its origin on the focal
  element), **drift** on decorative washes (`idle.drift.selectors`, finite yoyo), optionally a
  **breathe** on the hero. The camera push is OFF in the EPAM pack: a slow scale re-rasterises text every frame
  (measured 0.4 MAE/frame of shimmer at rest, 0.000 without) — it reads as flicker on text slides. Idle motion is killed and every attribute restored the moment the
  slide is left (`to-end`), exported, or checked — the resting slide is still the static slide.

Transitions per slide carry the argument. Precedence: a `deck-state.json` slide override →
the brief's **`Link:`** line (the logical step from the previous slide: `and-also` → crossfade,
`therefore` → push, `but` → whip-pan (a crossfade in premium), `proof` → zoom-blur (a crossfade
in corporate / premium), `new-act` → push-depth (a push in premium); ignored on slide 1) → `templateOverrides.<stem>.transition_in`
(`whip-pan` into a divider, `push-depth` into a quote or big idea, `light-leak` into the close,
`none` for the cover) → the deck default `motion.transition`. A pair of slides that carries an
element across the cut (below: "An element that travels across the cut") takes the `carry` cut
instead, whatever the precedence says. They are written into
`index.html`'s `window.__DECK.transitions` by `choreograph.py`; the summary shows
`in=<cut>/<link>`.

**One cut direction per deck (2026-12).** The cuts that travel take a direction suffix:
`push:down`, `push-depth:up`, `whip-pan:left`, with `dir` ∈ `left | right | up | down`, named
for the way the viewer travels — `down` sinks (the new slide comes up from below), `up`
surfaces (it comes down from above), `left` / `right` move along the horizontal (the new slide
comes from that side). A cut with no suffix keeps its old sideways move. A crossfade, a zoom
and the leak have no direction and take none. The deck chooses ONE direction, from
`motion-thesis.md` `Cut:` (a descent sinks, a build-up rises, a journey travels right), and
states it once as deck-state `motion.cut_dir` (`"motion": {"cut_dir": "down"}`; a suffix on the deck's
own cut, `"motion": {"transition": "push:down"}`, counts as `cut_dir` when `cut_dir` is not set; also read
from and recorded in motion.json `cut_dir`): every moving cut a Link or a slide override chooses inherits it
unless it names its own (`push:up`), while a template override and the deck's own cut keep theirs —
every cut that moves, moves that way, and the `Link:` still picks each cut's type (`therefore` →
`push:<dir>`, `but` → `whip-pan:<dir>`, `new-act` → `push-depth:<dir>`; `and-also` and `proof`
stay directionless). The only exceptions are the bookends: the cover has no cut in, and the
close may answer the deck (`Close cut:`, e.g. `push:up` surfacing after a descent). A cut
against the deck's direction tells the viewer they went back; `story_score.py` reports the
cuts that do (`cut-direction consistency`). The motion director writes each slide's cut as a
`deck-state.json` slide override (`"motion": {"transition_in": "push:down"}`, § Overrides), so
it outranks the Link's plain cut; the cut that moves sets the axis its slide's entrances follow
(§ One axis per slide, rule 1). In `premium` the calm swaps (whip-pan and push-depth played as
a crossfade and a push) still apply.

**Continuity across the cut (2026-12).** Until then the incoming slide faded in with every
element still held in its from-state and got `play` at 70 % of the cut: old slide → empty frame →
construction, on every slide. Now the viewer sends `enter{from, cover}` with the key press and
`play` after it, and the choreographer writes two things into each spec:

- `carry` — against the previous slide of the deck. `same`: same role, same box (± 4 px), same
  words — it is on stage from the first frame of the cut, it never left. `place`: an eyebrow,
  title or subtitle at the same origin (± 12 px) with other words — it changes in place by a
  0.16 s fade with no travel as the build starts, instead of being built again. Applied only
  when the viewer really arrives from that slide; a jump, or the slide opened alone, builds in full.
- `lead` — the title tier. A cut whose incoming stage arrives whole over the outgoing one (a
  push, `push-depth`, the leak into the close, a hard cut) brings it in already in place, so an
  empty card never slides in. A slide with no title beat (a quote under an eyebrow, a scene that
  opens on its statement) brings its first readable content too: the next beats in time, at
  most two, until a title or 2 % of the slide in text is on the card. Scene machinery (`travel`,
  `spotlight`, an emphasis) is never landed.

The build then starts at the first beat that is left, early enough to meet the outgoing slide:
on a crossfade at 40 % of the fade, or earlier when the slide reports (`entered.ink_ms`) that it
needs longer before anything readable is on stage (a card whose content trails it, three
eyebrows before a title); on a pan or a zoom at 30 % of the cut. A slide that could not be
readable in time even with its build started at the key press (five small labels, then the text
0.8 s in) arrives part-built: the viewer tells it when the outgoing slide is gone (`enter.meet`)
and the build starts as far in as it takes.

**The hook on hero slides.** On a cover, divider, big idea or closing slide the title is the
slide. When it plays a calm gesture there — its hero one may not scale or tilt in this
personality, the deck's hero budget is spent, or the rotation chose one — it starts with the
first beat (0.15 s) and lasts at most 0.35 s (`QUICK_TITLE_S`), and a word waterfall of more
than three words becomes `lines-mask`: the title is on screen by 0.5 s.

**The hook on every other slide (2026-12).** Measured on the house templates, an ordinary
slide's title was readable later than 0.5 s on 46 of 69 slides (median 0.65 s, latest 1.35 s),
for two reasons: it waited its turn behind the eyebrows — one to three of them, column labels
included, so it set off at 0.28 s at the median and at 0.45–0.64 s under three — and a word
cascade then took 0.5–0.6 s to bring its last word in. Now every title sets off with the slide's
first beat, and a kinetic title (`words`, `words-mask`, `lines-mask`) has landed its last word or
line by `TITLE_BY_S` (0.5 s): its unit lasts no longer than what is left of the first half second,
and the planner bounds the cascade from first unit to last (`spread` on the beat; the runtime
shrinks its gaps to fit). A title that is one gesture (a wipe, a travel) keeps its own weight.
Nothing else on the slide is moved: the body keeps the times the waterfall gave it, so the title
leads and the rest is not hurried.

`assemble_deck.py` keeps the per-slide cuts when it runs after `choreograph.py` (it reads them
back from `motion/motion.json`; it used to write an empty map and every push and pan silently
became the deck default). Two candidates were measured on
the same 18-slide deck before this one was kept — see the changelog; "the outgoing content exits,
then the incoming enters" left an empty frame on most cuts by construction.

### Charts — frame, marks, annotation

A static SVG chart used to sit on stage, or arrive as one block. A chart whose parts are marked
is planned by its parts instead. The marks are in the slide, not in the pack:

| On an element, or on a `<g>` around several | It is |
|---|---|
| `data-chart-part="mark"` | a bar, a line, a dot on a line, a donut segment |
| `data-chart-part="label"` | a value label; it belongs to the nearest bar, dot or segment, else to the nearest line |
| `data-chart-part="annotation"` | a callout: a leader line, a ring, a bracket, and its words |
| `data-chart-focus` (on a mark or its label) | the point of the chart |
| nothing | the chart's **frame**: axes, gridlines, axis labels, a donut's track |

An `<svg>` is a chart once anything in it carries `data-chart-part`. The order is fixed:

```
title tier → FRAME (one fade, 0.4 s) → MARKS in story order (≤ 1 s) → each VALUE LABEL as its mark lands
→ a hold → ANNOTATION (its stroke is drawn, its words follow the pen)
```

- **The frame first.** The audience sees the scale before the data it is read against. The frame
  sets off with the last beat of the title tier, so it is in place while the title is being read;
  no mark sets off before it has landed.
- **Marks in story order.** Reading order: bars left to right (top to bottom when they are
  horizontal) whatever order they were written in, lines and segments in document order. A mark
  the slide names as the point (`data-chart-focus`, or a value the brief's `Emphasis:` line
  names) lands last, after a breath of half the personality's hold. From the first mark setting
  off to the last one landing takes at most one second (`choreograph.CHART_MARKS_S`).
- **What a mark does follows from what it is.** A `<rect>` grows from the edge it stands on
  (`grow-bar`; a negative bar hanging from an axis line grows downward). A data line, and the
  fill under it, is drawn along x, left to right in time (`trace` with `by: "x"`, the default for
  an auto chart since 2026-12): a surge draws fast, a flat stretch slowly. Any other open stroke
  draws along its path (`trace`). A stroked ring or arc sweeps (`sweep`). A dot lands as the line it
  sits on reaches it. A filled shape that is none of these fades in.
- **A value label arrives as its mark lands**, by a fade and, over a bar, the last 8 px of the
  bar's own travel. It never counts: the one counting number of a slide stays the KPI rule's.
- **The annotation is a drawn mark, last.** Emphasis in a chart is a line that draws, never a
  colour flash, a scale or a dim of what has landed. Context series are muted in the static
  design, so nothing has to recede at run time.

The chart runs on its own clock, and the slide's own point (an emphasis beat, or the focal
element arriving last) still comes after the chart is complete. **The budget rule for chart slides
(2026-12):** the chart's clock is fitted into the slide's own budget (the pack's
`entranceBudgetMs`, × `cinematicBudgetFactor` at the cinematic level, after any template override
and the hold before the point). Its holds give first (the stillness before the annotation and the
focal mark, down to 0.3 s), then the gaps between the marks' starts (down to half, never past the
1/3 rule); only then is it shortened as a whole, frame, marks and labels together, down to 75 % of
itself (`choreograph.CHART_FIT_MIN`: a 0.3 s frame, 0.34 s bars, a 0.75 s marks window). Any auto
slide is fitted the same way (2026-12, H5: `flex_fit`): the stillness between phrases shrinks
first (the 0.3 s before the point is a floor), then the offsets and staggers inside a phrase, and
only what still does not fit shortens the moves.
Only what the shortest clock still cannot fit grows the budget, and the plan says so:
`chart_over_ms` in `motion.json` and a `chart: N ms over the slide's budget …` line under the
slide in `--summary`. Before, the budget simply grew to hold the chart. Chart beats are ordinary beats (`chart-frame`, `chart-mark`,
`chart-label`, `chart-note`, each with the chart's index). A director scene on the slide replaces
them, and may use the three gestures in its own beats.

Three things to know when a chart does not move:

- `data-motion="none"` on the chart or around it holds it still, as anywhere else.
- A pack's generic `never` selector that matches the chart's own `<svg>` (`svg[role='img']`, the
  generated default for pictures) is lifted for a marked chart: the marks on its parts are the
  more specific statement. A `never` selector that names something inside the chart still holds.
- `motion.charts: false` in the pack switches the reading off for every deck on it. The three
  chart gestures are not asked of `allowedEffects`; the marks in the slide are the opt-in.

Every frame is written by the tween's own setter (a bar's `height` and `y`, a stroke's dash
array), so `?t=`, the harness and a filmstrip show what play shows, and at the end the original
attributes are back verbatim. `motion_harness.py` reports per chart when the frame landed, when
the marks were first showing and when the last one landed, when the labels and the annotation
landed and when the chart was complete; a mark or label showing before the frame has landed is
**MARKS BEFORE THEIR FRAME**, an annotation showing before the marks have landed is
**ANNOTATION BEFORE ITS MARKS**. `check_motion.py` and `check_gestures.py --deck` fail the same
order in a plan without a browser (`choreograph.chart_findings`). The harness also counts text
that is scaled or rotated at any sample (**TEXT SCALED**, a finding in `corporate` and
`premium`).

#### Charts a library draws at run time (ECharts)

A chart ECharts draws (a pack's data-chart template, or a bar or donut
file in its `charts/` folder) has no parts in the slide file: the slide holds
an empty container and a config, and the `<svg>` exists only once the page has run. Nobody marks
it. It is read for its parts instead, and then planned exactly like a marked chart:

- **Drawn whole, at once, everywhere.** ECharts plays its own ~1 s entrance on a clock of its own.
  Every browser the engine drives — the planner, the static checks, the PDF, PPTX and review
  renderers, the harness, the export verifiers — loads the page with `scripts/charts_still.py`'s
  init script, which gives every option the slide sets `animation: false`; the runtime does the
  same for the slides it plays. The chart is then drawn in its final state before the page's
  scripts return (measured: the same SVG, byte for byte, as the end of the animated entrance), so
  a static render can no longer catch it mid-entrance (it did: `check_motion` end-state MAE up to
  0.018 run to run on the house chart slides before; 0.0 in every run since). Nothing else about
  the chart changes.
- **Read at plan time, in the planner's own page.** `choreograph.py` asks ECharts' view tree
  what each drawn element is — axes, gridlines, axis labels and the legend are the **frame**; a
  bar, a donut segment, a line, the area under it and its dots are **marks** (with the data item
  each shows); a value label is a **label** of the mark it hangs on (a figure in a donut's hole
  belongs to the whole chart: it lands with the last segment); a `markLine` / `markPoint` /
  `markArea` is the **annotation** — and writes the answers on that page's nodes as the marks a
  hand-marked chart carries. The slide file is never edited. ECharts' view tree is private API:
  it is read there and nowhere else.
- **What the marks do.** A bar (a rounded `<path>`, or a `<rect>`) grows from the edge it stands
  on (`grow-bar`): rebuilt at its grown length the way ECharts builds it, corners kept; a stacked
  column grows from the axis up. A donut segment is a filled sector: it sweeps round through a
  wedge clip (`sweep`). The segments of a donut go round as **one pen** (`ring: true` on one
  sweep beat, its members in angle order): one tween on the deck's ease, at an even angular
  speed, and each segment shows from its own start angle as the pen reaches it. Segments that
  each swept on their own clock overlapped, and two showed as detached wedges at 0.75 s on the
  house donut. A focal segment leaves its place in the ring and sweeps last, from its own start
  angle, after a breath. A line is traced along x, its area comes up with it the same way, its dots land as the pen
  reaches them. Labels fade (over a bar, the last 8 px of its travel). Nothing is scaled.
- **The focal mark.** `data-chart-focus="<name>"` on the chart's container (a category, a data
  item or a series name; several with `|`) — the deck-designer writes it when the slide's point is
  one bar or segment; else the brief's `Emphasis:` line when it names a category, data item or
  series of the chart; else none. It lands last, after a breath. `--summary` says which:
  `chart … read (bar, 7 marks) · focus from brief: Q4 25 · Actual`.
- **A fingerprint, checked before anything plays.** The plan records, per chart, the ECharts
  version, the element count, a hash of the tag sequence and one of the geometry. The runtime
  draws the chart, compares, and on any difference — a newer ECharts from a floating CDN range
  (`echarts@5`), a slide edited after the plan — the chart arrives as **one block** (the pack's
  `chartBlock` gesture) instead, `__imprimaturMotion.info.charts` says why, and the harness reports
  **CHART AS ONE BLOCK**. An offline deck vendors a pinned file and never trips it; re-run
  `choreograph.py` on the slide after any edit.
- **Held still while it builds.** The chart's pointer events are off until the entrance is over, so
  a hover cannot make ECharts redraw a mark in the middle of a tween.

Not read (the chart arrives as one `chartBlock`, and `--summary` says why: `one block — …`): a chart
drawn on a canvas (`renderer: 'svg'` is what gives it nodes), a series other than bar, line and pie,
bars or lines outside a cartesian grid. `data-motion="none"` on the container and
`motion.charts: false` hold it still as for any chart. Fixtures for all of this run on ECharts 5.6.0
vendored under `scripts/testdata/` (`test_echarts_motion.py`), which also fails a pack whose chart
file draws nothing.

### Story recipes — the beat order that tells each shape's point

A slide's point is told by the ORDER its parts arrive in, not by the gestures: setup, then
contrast, then the point, last, after a hold. The auto plan reveals in hierarchy and DOM order,
so a chart draws both lines at once and a table fades in whole; a recipe is the argument order
for a content shape (the shapes of `content-shape-map.md`). The narrative names the recipe and
the order per slide in `motion-thesis.md`; the motion director stages it as a scene and records
`"recipe"` and `"point"` (the id of the beat that carries the point) on the scene, which
`story_score.py` reads (the choreographer ignores both keys).

| Recipe | Content shapes | Beat order (→ = later; the point last) |
|---|---|---|
| `comparison` | chart plus commentary with a benchmark; two states AS-IS / TO-BE | frame (axes, gridlines) → the benchmark traces alone and lands its label → hold → our line peels away from it (`trace`, its area with it) → the gap bracket or label draws last |
| `kpi-row` | hero metric; stat grid; goals plus one metric callout | the who (the context figure or label) → hold → the hero number, the deck's one `count-up` here → its caption once the count settles → the supporting numbers together, in one quieter beat |
| `split` | budget, use of funds, shares (bars, donut) | the point share alone (its bar grows or its segment sweeps, then its value) → hold → the other shares together, quieter; or one total bar that splits |
| `table` | risk register; risks vs mitigations; RACI or matrix; threats with a consequence | row by row from the top, one steady rhythm: the stake → its answer → the owner (or the result) last in the row; nothing sideways |
| `process` | process flow; architecture pipeline; swim lanes | stage by stage in flow order: the connector draws, then the node it leads to (`draw` holds the arrow tip); a token rides the flow when something travels; the outcome last |
| `process-loop` | methodology loop; flywheel; hub with a ring | one lap of the loop (`travel`, `curve: "ring"`, about 2 s); when the point is compounding, the loop repeats once one level deeper (a lower or smaller ring) and the deeper level's label lands last |
| `cycle` (`repeat-deeper`) | cycle, feedback loop, flywheel whose point is that it compounds | one lap at full size (a token travels the loop, each stage met in turn) → the same lap once more, faster and drawn toward the hub, adding a layer as it passes (the inner ring, the second-order effect) → the deeper level's label last; the second lap is its own presenter step (§ Director scenes: loops that loop) || `timeline` | roadmap, Gantt, milestones, maturity staircase | travel along the motif's axis (a marker rides the line, each gate appears as it is passed) → hold → the decisive milestone, the one the brief's `Emphasis:` names |
| `quote` | client quote; pull-quote breather | the quote lands → a hold of about 0.5 s on the turn word (the `spotlight` frame travels there) → the attribution |
| `stack` | pyramid, platform layers | from the foundation up, one tier a beat; the apex (or the tier the point names) last |
| `diagram` | bespoke diagram, ecosystem, map | the world → the protagonist arrives → the journey → the consequence → the point (§ Director scenes, below) |
| `cover` | cover | the motif's first image (`motion-thesis.md` `Opens:`); the title readable by 0.5 s; then, where the pack opts in, the motif image lives (`data-ambient`, § Living bookends) |
| `close` | closing slide: decisions, the ask | echoes the cover (the same motif image, the thesis's `Close cut:`) → the title → the ask comes up line by line → the figure the vote is about last; the build ends still, then the echoed motif moves as it did on the cover (its `data-echo`, § Living bookends) |

**Every recipe:** a hold of 0.3–0.5 s of stillness before the point (`holdMs` of the
personality is a floor, not the target; `story_score.py` does not let kept chrome or a kept
wordless bar landing inside it shorten it); the entrance stays under about 4.5 s, and a story
longer than that is split into presenter steps (§ Presenter steps), each step ≤ 4.5 s, never
6 s of autoplay (the one rule the motion director follows too);
everything that travels follows the thesis's axis unless the slide's data runs across it (a
chart's time axis, a bar's growth); a multi-part SVG builds its parts (stripes wipe-right line by
line, pills one by one, a stroke from its left end) by the deck's one part grammar — the thesis's
`Parts:` line — and never fades in whole; a `draw` follows the path's own direction, so a line
whose path runs right to left is wiped right instead (or reversed by the designer); a row of like
parts that annotates a bar arrives after the bar. A chapter break, a one-line thesis or any title-only slide
has no recipe: the auto plan is right for it.

### Motion from labels — the scene a script makes

A designer marks the parts of the drawing (`data-part="<what it is>"`, rows `lane-1`, `lane-2` …)
and their place in the story (`data-beat="1"` … the point last); `data-fx` only where the shape does
not say how the part arrives. `choreograph.py` turns the labels into a scene (`motion_labels.py`,
whose text states every rule) and plays it like any other: the title tier as the auto plan has it,
marks before their words, rows one after another, a mark on a bar once the bar is under it, a mark at a
line's end (its caption, and a line that sets off from it) once the pen is there, a hold,
the last beat's telling mark as the `point`, all inside 4.5 s, in the pack's own effects. It is
written to `motion/labels.json` (never edited: change the labels). The card a designer and a
director work from is `motion-card.md`, printed with the deck's own numbers by `imprimatur motion-card`.

A rule cannot say that an object goes to its place, that a line breaks away from another, or that a
door swings: that is a scene an agent hands in. **Which scene counts**, best first:
`motion/director-NN.json` (the slide's own, `imprimatur scene --submit NN --from F`), another
`motion/director-<x>.json`, `motion/director.json`, the labels, the auto plan. A scene that loses is
named in the run. A file that cannot be read, or a scene of the wrong shape, exits 1 when its slide
is one the run plans, and that slide keeps the script's version.

### Director scenes — motion that tells the slide's story

The auto plan reveals a slide, and labels say an order; neither knows what a diagram *means*. For
the slides whose point is something that moves (the thesis's `Moves:` line), and for the slides
that tell their point by a visual or an order (a chart, a diagram, a map, a timeline, a KPI row, a
table, a process; not a title-only slide) and carry no labels, the **motion-director** agent
(`roles/motion-director.md`, spawned once per motion deck at §7b, at either level) hands in a
scene (`motion/director-NN.json`): per slide, a one-sentence story and a scene — the world appears,
the protagonist arrives (`enter-from`), travels the diagram (`travel`: a token born behind its
source visits each waypoint along arcs, leaving a trace, revealing what each stop means via
`onVisit`), the consequence lands, the point is made (`emphasis`). `choreograph.py` merges a
scene over the auto plan (the `keep` roles stay as the opening, and so does the beat of an element
marked `data-carry` that no scene beat names; the rest is replaced; the scene runs on its own clock), resolves its CSS selectors to positional paths, and the same QA proves
the resting slide is the static slide — every token and trace is removed on exit.

`travel` options: `via` (pass-through waypoints), `curve: "ring"` + `center` (follow the circle),
`trail` or `onVisit` + `visitEffect: "spring"` (the island IS the trace — Roman's slide-3 story),
`end: "stay"`. The scene emphasis starts `emphasisGap` (0.35 s) after the last beat lands.

**`token` — an element of the slide is the traveller (2026-12).** `"token": "<selector>"` on a
`travel` moves that element itself instead of a born circle: a glyph a carry has just brought in, a
vehicle, a marker. From where it rests on the static slide it goes through the `waypoints` (bowed
legs, `via`, `leg`, `dwell`, `onVisit` as above) and back to where it rests, by translate only — so
**the path ends at its resting place**: the static slide shows it where the story leaves it (the
tractor parked in the charging bay), never at the start of its journey. Nothing is cloned, so there
is never a second image of it (a carry hands this same element over at rest, then it sets off), it
keeps its size at both ends, no text is scaled, and its end state is its rest by construction.
`sel` defaults to the token; `r`, `fill` and `end` do not apply; `trail` defaults to false. Why
not a clone: a clone needs the original hidden while it travels and swapped back at the end — a
second stand-in handoff, the mechanism whose transform-moved stand-in measured 3.9–4.9 MAE in its
box at 1280 × 720 in the carry spike — and a clone redrawn at a size "to fit the lanes" changes
size at both handoffs. An SVG element whose own transform scales or rotates does not travel
(`api.info.tokens` says why). The travel does not bring the element in: give it its own arrival
(its auto beat stays, or a scene beat), and on a carried element set the travel off after the
carry has landed it — `choreograph.py` reports one that sets off within 0.55 s of the build
starting. The harness does not report the element, or what it passes over, as MOVES AFTER LANDING
while the travel runs. A plain travel's own dot and trail marks are handled more narrowly
(1.16.0): at each sample the check leaves out exactly the pixels those marks cover, so a station
the dot crosses is not reported, and a station that really moves while the dot is on it still is. Left while the element is away from its rest (the presenter goes back
mid-loop), the slide declines the carry: the carry measured its move between the two rests, and a
stand-in starting there jumped 930 px in one frame. The deck's own cut plays instead and the
element leaves with its slide.

**How a token goes (2026-12).** By default its legs bow between stops, each on the move ease — fine
for a marker, hesitant for a vehicle. A vehicle takes `straight: true`: straight legs, inner corners
rounded (`corner`, default 24 px), one run from stop to stop with `via` stops as corners, and a
vehicle's speed — a ramp up and a ramp down of at most 0.3 s around a constant cruise (`speed`,
slide px per second, default 700); it never slows at a corner. Or `along: ["#routeOut",
"#routeBack"]`: it rides each path (an SVG `path`, `line` or `polyline`, drawn or invisible —
`fill="none" stroke="none"` is no ink) in turn, from the end nearer to it, at the same speed profile,
with a straight connector between; a path's end is a stop (`dwell`). A stop is its element's centre
or an edge of it: `"#berth@top"` (also `@bottom`, `@left`, `@right`, `@center`) — the traveller
stands on that edge. `start: "#bay@top"` makes it wait there until it sets off; the route then ends
where it rests (not with a carried element: the carry hands it over at rest — reported). The
element is a vehicle: it may not drive over another element of the slide. The harness samples its
box every frame and reports **TOKEN THROUGH A WALL** for any target it overlaps, except its stops,
what holds them or it, and what the beat marks `passable: ["#chargers"]`. A `passable` selector
stands for every element it matches (`"#yard text"` is every label), unlike a stop or a route,
which is one element each.

**Outline → solid (2026-12).** `"arrive": "solidify"` on a token travel: the element shows its
outline while it drives (its fill transparent, its fill colour drawn as a `strokeWidth` stroke) and
fills in to its resting paint as it lands (`arriveDur`, default 0.4 s) — running → stopped. The
same is a scene gesture of its own, `{"effect": "solidify", "sel": "#robot", "at": 2.2, "dur": 0.4}`,
for an element that does not travel. Chosen over a hidden twin that drives in and dissolves into the
solid element: a twin needs an extra invisible element in the static markup, a primitive to show it
only while it moves, and a hand-over at the end (the swap the carry measured at 3.9–4.9 MAE when its
stand-in moved by transform); the fill on the element itself has one image at every frame, its end
is its static paint by construction, and it reads the same — the outline fills. Measured on a robot
fixture: one element, end state MAE 0.0, 0 harness findings, 0 text scaled.

**A shape that turns to rest, then searches (2026-12).** `{"effect": "turn", "sel": "[data-beam='a']",
"fromDeg": -35, "origin": "1412px 414px", "at": 0.3, "dur": 0.9}`: a decorative shape — a lamp's beam,
a dial's needle, a fan blade — turns from `fromDeg` to the angle it rests at, about `origin` (a CSS
transform-origin; for an SVG element in the SVG's own units; default its own `transform-origin`), on
the deck's arrival out-ease, never past rest. It is written through the CSS `rotate` property, so
the element's own `transform` attribute is never touched (GSAP's transform model would re-serialise
it), and the inline `rotate` and `transform-origin` are back verbatim when the turn ends: the end of
the entrance is the static slide. After the entrance a scene may loop it: `"idle": [{"effect":
"search", "sel": "[data-beam='a']", "origin": "1412px 414px", "deg": 5, "dur": 2600, "delay": 0.4}]`
turns it `deg` (≤ 15) either side of rest and back, a sine of the loop's own time, at rest at every
period boundary, until the slide is left. Nothing that holds text turns: `choreograph.py` refuses a
`turn` beat or a `search` loop whose element contains text (`<text>`, a label, a `foreignObject`) by
name, and the runtime skips one too. The harness's TEXT SCALED now reads the individual `rotate` /
`scale` / `translate` properties as well as `transform`. Measured on a fixture of two blurred beams
and a labelled tag: 0 findings, 0 of 4 text elements scaled or rotated, end state MAE 0.0, both cuts
(1 → 2 and back) arrival MAE 0.0 with double exposure 0.000 s — a blurred shape that turned needs no
whole-layer repaint (the turn leaves no transform behind for the raster to keep).

**A travel told over key presses (2026-12).** A directed slide used to take no presenter steps. A
scene may now say how it steps: `"steps": [["b1", "cols#1"], ["cols#2", "loop#1"], ["cols#3",
"loop#2"], ["cols#4", "loop#3"]]` (beat ids and `id#k` members), or `"perStep": true` on a token
travel (step 1 is every other beat, then one leg per press, the scene's emphasis with the last). A
token travel's members are its legs: every stop that is not `via` ends one, and the run home is the
last — so legs = stops + 1, and the element's rest is never a listed stop (with `start`, list the
stops in between). Stops on an edge (`"#col2@top"`) and `straight: true` make it stop where a
presenter would point. The element waits at `start` until its first leg's press; forward plays a
leg, back returns to the previous settled step at once; `?step=k` shows step k, the same frame play
comes to rest on. The deck's step budget still applies (about 1.5 presses a slide: a four-step
slide needs a deck of six). Measured on a stepped close: the tractor on column k's top edge at step
k (x 332 / 752 / 1172 / 1592), columns 1…k shown, the stepped timeline without a finding, three
presses forward and three back landing on each settled step.

**A scene's loop after the entrance (2026-12).** A scene may list `"idle": [{"effect": "shuttle",
"sel": "#floor .robot", "dx": 1000, "dur": 1600, "pause": 0.3, "stagger": 0.4}]` (or `"to":
"#dock@left"` instead of `dx` / `dy`): each element runs to its target and back, translate only, on
`sine.inOut`, for as long as the slide is open. A shape that turned may `search` instead (above). What
is allowed: those and nothing else, starting the
moment the entrance is complete (the idle timeline), killed and restored when the slide is left. What
is refused, and why: a loop during the entrance (the end of the entrance is the static slide, and a
seek there must show what play shows — the loop is on its own timeline, never on the entrance's); a
loop that scales or fades, or turns anything but a shape that holds no text (`breathe`, `drift`, `camera` stay the pack's, and a scene that
asks for them is told so by `choreograph.py`); any loop in the static render, the PDF and PPTX
exports or reduced motion (the runtime does not start there). The single-file HTML export plays the
deck, so its loops run there as in the viewer; its static pass shows none. The harness holds every
loop at its start, so a loop is never a finding — and never checked: route it where it can run.

**The explain grammar (2026-12).** For a slide that derives something — a formula, a rule applied to a
case — a scene may use the recipe `{"effect": "explain", "at": 0.2, "steps": [{"write": "#t1"},
{"copyTo": ["#t1 .x", "#t2 .x"]}, {"write": "#t2 .rest"}, {"circumscribe": "#t2 .rest", "off": true}]}`
(manim's Write, TransformFromCopy and Circumscribe, done the deck's way). `choreograph.py` expands it
into one beat per stage, laid end to end with `gap` (0.3 s) between them; each stage may set `dur`
(0.8 / 0.7 / 1.0 s). `write`: a stroke draws along its own path, a block of text is uncovered line by
line, left to right, by a polygon clip (never a scale). `copy-to`: a copy of the first element, laid
out where it is at its own size, travels by its layout position to the first line of the second (its
counterpart in the next line, held back until then) and hands over in one frame; where the two set
their type differently the copy fades out as the counterpart fades in on the way. `circumscribe`: a
rounded outline in the pack's `accent` role is drawn round the element, held, and drawn off (`off`:
true) or faded (`"fade"`); an outline that stays is refused by name — the static slide would not have
it (draw it into the slide and `trace` it). Every stage after the first opens a presenter step (the
title tier and the first stage are step 1), so a stepped deck tells the explanation one press at a
time and an unstepped one plays it whole. A line built over several steps gives each term its own box
(a flex row): the harness judges every settled step, and half a sentence in one text block reads as
TEXT MID-FLIGHT. The catalogue lists the recipe under `recipes`, its gestures under `gestures`.

**Loops that loop (2026-12, `repeat-deeper`).** A cycle whose point is that it compounds is shown,
not told: `{"id": "deeper", "effect": "repeat-deeper", "of": "lap", "scale": 0.55, "speed": 1.6,
"reveal": "#inner-ring", "label": "#deeper-label"}` re-runs the scene's travel `lap` once more (a
token born behind its source that hops its waypoints, `curve: "ring"` round a hub as a rule; `of`
may list several travels, in order). `choreograph.py` expands it into `deeper-1`, a copy of the lap
whose route — every point, its start too — is drawn toward the hub by `scale` (0.3–0.95; motion.js
`inset`), its legs and dwells divided by `speed` (1–3), a token at most 0.6× smaller, no trail and
no acknowledgement at the stops (they were met on the first lap: a deeper lap is a pass, never a
second arrival, so no landed element moves again); `reveal` adds the layer — one selector fades in
with the lap (`deeper-layer`), or a list beside the lap's waypoints becomes the copy's `onVisit`, each
part appearing as the token passes its stop; `label` fades in last, after a 0.4 s hold once the lap is over (`deeper-label`:
record it as the scene's `point`). The copy follows the lap (`after`, 0.2 s) unless the recipe gives
its own anchor, and opens a presenter step (`step`, default true): the first lap is step 1, the deeper
lap step 2, so a story over about 4.5 s is told in two presses. Nothing is scaled but the route; the
end state is the static slide (the token is removed, the layer and label rest where the slide has
them). Refused by name: no `of`, an id that is not a hopping travel of the scene (a `token` travel ends
where its element rests; `along` rides a fixed path), a scale or speed out of range. Measured on a
six-station ring (`scripts/test_motion_repeat.py`): the deeper token runs at half the radius, the
same t from any frame is the same point, harness, `--steps` and `--determinism` without a finding.

**One thing becoming another (2026-12).** `morph-box` (`from`, `to`, `hold`, `dur`, `contentIn`): a
box changes position, size and corner radius through a `clip-path: inset(… round r)` and a translate on
a childless box — never a scale — its fill mixing the two elements' own colours, and `to`'s content is
laid out at its own size and wiped (or faded) in. `morph` (`sel`, `to`, `phases`): two states whose
parts carry `data-k`; matched SVG shapes interpolate their geometry attributes (a path whose commands
match number for number), matched text translates only, a growing box without text opens by a clip,
anything else cross-fades in place; A's unmatched parts fade out first and B's new ones fade in last
(`phases`, default [0.35, 0.2, 0.8, 0.65]); the DOM ends as `to`. On one slide the state before is
authored `visibility: hidden`, so the static slide, the export and QA show the state after. Across a
cut, a carried pair marked `data-carry-morph` (or asked for by the arriving scene's `{"effect":
"morph-box", "carry": "<id>"}`) is carried as a morph whose new content is wiped in; both sides must
paint a box. An unmarked pair that is no line of text resizes on its own (A9, "An element that
travels across the cut": its two layouts cross-fade).

**A drawn annotation mark (2026-12, a pack's opt-in).** Where the pack sets `motion.annotation:
"drawn"`, one word may be underlined, ringed or bracketed the way a pen would: mark it `<span
data-annotate="underline">twice</span>` (`underline` | `circle` | `bracket`) and run `python3
"$PLUGIN/scripts/annotate_marks.py" --deck-dir "$DECK"` before choreographing. It writes the mark into
the slide once — a tapered outline with a slight wobble fixed by a seed (the same slide gives the same
mark byte for byte), in the pack's `accent` — so the static slide, the PDF and the PPTX show it, and
`choreograph.py` traces it 0.1 s after the line that holds the word has landed, over 0.3 s. One word on
one line, at most two marks a deck: anything else is refused by name. A pack without the opt-in keeps
the clean stroke (the script draws nothing and says so). The game-studio pack opts in (2026-12); the
house, acme and minimalist packs keep the clean stroke.

**How a director reads a slide's story** (the question "how do we understand the storyline
behind a slide?" has three answers, in order of reliability): (1) the narrative brief's `Motion:`
line — deck-narrative writes the visual's storyline in one sentence for bespoke/pipeline/chart
slides, so the story is authored upstream, not reverse-engineered; (2) the **scene graph**
(`scripts/scene_graph.py <slide> --deck-dir D`): nodes with labels and positions, edges with the
nodes they join and the direction their arrows point, free labels, cards and text by role, the
implied flow direction and a protagonist candidate, printed next to the brief's Message / Visual /
Emphasis / Motion in ≤ 3 KB — the input a reasoning step needs, instead of raw HTML; (3) the
director's judgement on top: who is the protagonist, where it starts, what changes, what is left
behind. Several directors can work in parallel, each on `motion/director-<x>.json`; the
choreographer reads them all (§ Motion from labels: which scene counts).

**The harness (1.6.0, after Roman: "make a visual harness for yourself instead of eyeballing").**
`scripts/motion_harness.py <deck> [slides]` seeks every slide's timeline in 50 ms steps, fires
the completion (the restore), and compares the box of every animated element — each beat's
targets, each group member, the emphasis — against the slide at rest. It reports, per element:
MOVES AFTER LANDING (it reached its resting pixels, then changed again: a gesture on a landed
element, two tweens on one element, a scale settle; the dot and trail marks a travel draws are
left out of the comparison where they stand), LANDS AT THE END (hidden by a stray
from-state until the last frames), NEVER LANDS (a restore miss), SNAP AT RESTORE, BEFORE ITS
CONNECTOR (a node visible before the draw that leads to it has finished), VISIBLE FROM FRAME 0
(targeted but on stage at t = 0 — a target that is hidden at 0 and has no ink of its own, an empty
spacer, is not reported), PAINTS BEFORE ITS BEAT (a target its beat hides at t = 0 that still puts
pixels on the screen: the frame is shot again with that element alone hidden and any changed pixel
counts; a wipe's clip snapped to whole pixels once showed a bar's first column, 1 px, before the wipe
began), COUNT RUNS LATE (a count-up still changing after 2 s; counters are
visible to the harness since their digits became a function of time), DEAD STRETCH (inside the build nothing new reaches the screen for
over 3 s — change over 0.5 s windows below max(0.05 % of the frame, ¼ of the slide's median); the
hold before the point and the rest after it are exempt) and TEXT OVERLAP (two text blocks crossing
mid-build for two consecutive samples although they are apart at rest; word-split and lines-mask
spans belong to their sentence) — and, per slide, MIXED DIRECTION (its travelling elements do not
share one axis and direction: § One axis per slide). **The parts of a drawing** (2026-12-19,
`scripts/motion_parts.py`, after an owner left seven motion comments on a deck every check had
passed): what is painted is read from the DOM at every sample — each SVG shape's (and each wordless
HTML box's) opacity down its ancestors × the share of its box inside every clip-path inset × the
share of its length its dash paints, against rest. GROUP FADE: a beat target holding 4+ drawn SVG
parts, at least 3 of them alike and lined up in a row or a column (stripes, pills, dots — an
object icon of unlike parts, a travel's token and an `enter-from` arrive whole on purpose), that
all arrive by opacity alone and all land within 0.1 s of each other, on a directed slide or a
diagram / process / table / comparison recipe. SERIES AT ONCE: 4+ like siblings (one parent, tag
and class, the same height or width within 25 %, lined up in a row or a column; rules and
gridlines under 4 px excluded) brought in by opacity that land within 0.1 s. AGAINST READING: a
stroke drawn by its dash, or a box opened by a clip-path inset, whose painted part lies right of
its unpainted part on a mostly horizontal or rising mark 60 px or longer, or above / below it on a
single wordless mark 1.5× wider than tall or more (words, arrowed connectors, elbows, dashed rules,
closed outlines, separate marks in one path and one leg of a route drawn leg after leg are not
judged). PART GRAMMAR, on the run's last lines: one part signature (a rounded rect of one radius
and height, a circle of one radius), brought by beats that bring only parts of its kind, arriving
on two slides by different effects — the thesis's `Parts:` line is the grammar to follow (§ Story recipes). Not
judged by these: a `trace` (its reveal is an SVG clipPath), a chart drawn at run time, and which of
two series should come first (story_score.py ORDER, and the critic). `--baseline FILE` stores per-slide hashes of the frames at t = 0,
mid-build and rest (the idle timeline held at its first frame, so a slide with drift hashes the
same on every run) and, on a later run, names every slide whose frames changed — run it before
and after an engine change to show which slides the change touched. `--determinism` is the H7 gate (part of `check motion` at §7b since 2026-12-19, beside `--cuts`; each whole-deck run records its pass for the export door): per slide, seven moments seeked forward, then back, then each loaded cold (`?t=`), every frame equal to its forward twin (hash, else PSNR > 45 dB); exit 1 names the slide whose timeline reads a random, a clock or a late style. **The cache**
(2026-12-19, `scripts/result_cache.py`): the slide run, `--cuts` and `--determinism` keep each
result in `<deck>/.imprimatur-cache/`, keyed by the slide's HTML and every file it names (and its
handed-in scene), for a cut by both of its slides and its place, plus the runtime
(`motion/*.js`), `index.html` for a cut, `vendor/`, `fonts/`, every file of the pack, the engine's
sources and Playwright's version, and the flags that change a measurement. A one-slide fix
measures that slide and the cuts on either side of it (four with the cuts going back); every run
prints `cache: N … from .imprimatur-cache (…); M measured (…)` and marks each cached row
`(cached)`. A result with an error is never stored; `--trace` and `--no-cache` measure everything.
The slides, steps and cuts are measured across worker processes, one browser each (`--workers N`,
default min(6, CPUs); `--workers 1` is the one-browser run); the report comes back in the serial order.
The recorded passes (gates.py) still cover the files as they are. Every run ends with the
hook as a number (`title readable after 0.5 s on N/M slides`) and the latest count. **`--cuts
[A-B]` measures what a slide alone cannot: the cut.** It opens the viewer, holds each forward
cut still through `__imprimaturViewer.hold / seek / release` (the same layers and the same
`enter` / `play` schedule a key press runs), screenshots both stages composited every 25 ms and
reports per cut: **near-blank time** (ink = a content-area pixel differing from the composited
empty papers of the two slides by more than 24/255; near-blank = ink under 0.10 % of the content
area — fewer than a handful of words), **double exposure** (two different texts, one per slide,
on top of each other, each at ≥ 25 % of its contrast, for ≥ 0.1 s) and **press-to-title** (key
press → the incoming title legible, the viewer's wait before `play` included). A near-blank
frame or a double exposure is a finding. Every cut is also played for real (a key press, the cut
and the build in real time, until the screen is still) and the arrived screen compared with the slide rendered alone:
**ARRIVAL RESIDUE** above 0.02 MAE (2026-12; a stage the viewer left composited after a push or a
push-depth kept its mid-cut raster, 0.3–1.2 MAE; a held cut is re-rastered by its seek and never
showed it). It then walks the same cuts going back (`--no-back`
skips that) and, on a carry cut, reports each carried element; `--viewport WxH` measures at
another size than 1920 × 1080. A cut that does not finish within 240 s (a viewer
that stopped answering) ends the run with an error instead of hanging. `--trace` prints every element's distance series; a contact
sheet of the offending frames lands in `<deck>/motion/harness/`. It is the gate after
choreography and after any scene edit: zero findings, or the deck is not done. On its first run
it found everything the second review listed and two things it did not (an SVG icon parked off
its native scale, a director's rays wired to the wrong nodes). A slide with presenter steps is
also opened at every settled step, and each of those frames is judged as a slide of its own (see
*Presenter steps*).

**How the classifier reads a slide (rules added 2026-10-11 from a six-slide pitch deck on a client pack).** Groups form
under flex/grid parents, under `ul`/`ol` (an item carries its own marker), and in plain block flow
when ≥ 2 same-tag siblings are card-sized and carry text — even with different classes per
column (a loose signature: tag + width band). A vertical stack always reads top to bottom (the
centre-out / edges-in origins apply to horizontal rows only); a short stack of ≤ 4 cards arrives
one card at a time (0.6 s apart, the extra time added to the budget) with its content trailing
(title, then text — a wrapper without text of its own is opened one level), and its travel is
capped to the gap between cards so nothing rises through its neighbour. Two aligned groups with
the same count (a row of header bars over a row of bodies, no wrapper per column) interleave
column by column: header, body, next column. A filled bar wearing a label class is a block, not
an eyebrow; table cells are never role targets; a block holding only inline text (a node's
digit in a span) is a text block. In a chart: left-aligned bars of varying width are horizontal
and grow from the left, one by one; an outlined box aligned with them is read with them; marker
lines and arrows draw after the bars; a plain stroked line in any diagram draws in instead of
sitting on stage from frame one. A block taller than 150 px reveals downward (`wipe-down`), not
up. **Nothing sits on stage before the title (2026-12):** after the roles are read, a last sweep
collects every piece of ink no region covers. A strip of chevrons or bars (an SVG as low as 40 px)
is read as a diagram; an icon whose row holds exactly one text region joins it (the row becomes
the target); a glyph climbs into the wrapper that carries its paint (a badge, an image
placeholder) and arrives as an `image`; a small mark left inside a diagram arrives with the
diagram's labels. The harness's NEVER ANIMATED finding (ink no beat covers) is what surfaces the
next gap.

**Flicker is measured, not debated.** `scripts/motion_probe.py <deck> <slide…>` samples the
live slide frame by frame and reports rest-state change, snap-backs and end-of-entrance jumps.
Three sources were found and fixed this way (2026-10-04): a slow camera zoom re-rasterising
text at rest (0.4 per frame → camera off for text packs), binary word and list appearances (now
an 80 ms ramp), and the un-splitting of a word-waterfall title at the entrance end re-flowing
it by a few pixels (kerning is lost across inline-block boundaries; the split markup now stays
until the slide is left). Viewer transitions were verified at 60 fps: monotonic opacity, no
blinks, no black frames.

Look at a scene as a filmstrip, never as a still:
`python3 {PLUGIN}/scripts/motion_strip.py <deck>/NN-slug.html --out <deck>/scratch/<role>-<chunk or slide id>/NN.png` (8 frames,
deterministic seeks, deterministic Chromium flags so a MAE means the same thing every run). One
exact moment: `NN-slug.html?t=2.4` builds the timeline and holds it there (no autoplay). Re-run
`choreograph.py --files` after editing a scene.

**The motion critic (1.6.0).** At §8 the orchestrator spawns `roles/motion-crit.md` once, read-only,
on a motion deck: five sampled slides (cover, densest, a directed scene, a divider, the closing),
filmstrips and the probe, nine rubric rows scored 1–10 (hook by 0.5 s, one hero per frame,
readable while building, stillness before the point, one language, variety across the deck,
cost from `qa.py`'s `cost` row, rest, and the **silent one-sentence test** on directed scenes:
the story must be readable from the build strip alone). Under 8 is a finding; the judge is never
the builder. `qa.py` reports `cost` per slide (defocus beats, max blur px, clip beats, counters,
`peak_moving`/`moving`) and fails an extreme entrance (> 6 defocus beats or > 6 counters), an
auto plan that counts more than one number or lets the count run past 2 s, a text-transforming
gesture in a corporate / premium plan, a slide that breaks the deck's hero budget, a plan that
mixes directions on one slide, a fourth slide in a row travelling the same way, and a beat on one
of the pack's never-animate regions (`motion.roleSelectors.never`: the logo, the footer, decor —
a marked chart's own `<svg>` excepted, where the classifier lifts a generic selector on purpose;
a director's scene beat is not judged).

### Living bookends — the cover's world lives, and the close returns to it (2026-12)

The cover is on screen while the room settles; the close is on screen while the room decides.
Both may keep their own imagery alive, a little: the beams sway, the water level swells. The close
answers the cover with the same motif moving the same way, so the deck ends in the world it
opened in.

- **Mark it.** The designer marks a decorative element of the cover, an SVG shape or group or an
  image wrapper, never anything that holds text, `data-ambient="sway | swell | float | glow"`
  (`data-ambient-origin="400px 200px"` for the point it turns or swells about, in the SVG's own
  units; `data-ambient-amp` to ask for less). sway turns it `amp` degrees either side of rest (default 3, cap 8);
  swell scales it vertically by 1 ± `amp` from its bottom edge (0.015, cap 0.04); float moves it
  ± `amp` px up and down (4, cap 8); glow dips its opacity by at most `amp` of its own (0.2, cap
  0.35). The thesis's `Echo:` element carries the same `data-echo="<id>"` on the cover and the
  close (the designer already marks it). On the close the element with the cover's id needs no
  `data-ambient`: it takes the cover's motion. Its own `data-ambient` overrides it.
- **The pack's dial** `motion.ambient`: `"none"` (the default: a calm pack stays still — the
  minimalist pack), `"subtle"` (two slow periods, then still — the house and acme packs),
  `"full"` (until the slide is left — the game-studio pack). Deck-state `motion.ambient` may calm
  it (`"none"` for a board deck), never raise it.
- **What `choreograph.py` plans.** The idle `ambient` loop, on the deck's first and last slides
  (or the cover / closing templates) only, at most 2 elements a slide, a period of 6 s, each amplitude
  capped by the runtime whatever the spec asks. Refused by name in the run's report: a marked
  element on any other slide, one that holds text, a third element, a mark where the pack says
  none. A `--files` run on the close reads the cover's motion from the last plan; after changing
  the cover, re-run the close with it.
- **What the runtime guarantees.** A sine of the idle timeline's own time (no clock, no random:
  the same t is the same frame from anywhere), written through the CSS `rotate` / `scale` /
  `translate` properties or the opacity, never the element's `transform` attribute; at every half
  period (glow: every period) and the end of its cycles every property is back as authored — the
  static DOM. Like every idle loop it starts when the entrance is complete — after the last
  presenter step — and stops the moment a step, a seek or a cut takes the timeline; never in the
  static render, the PDF / PPTX export or reduced motion. Text never moves in it: the runtime
  skips an element that holds text even if a spec asks.
- **What is checked.** `check_motion.py` fails an ambient plan off a bookend, over 2 elements,
  past a cap, faster than a 3 s period or over 8 cycles (`choreograph.ambient_findings`);
  `story_score.py` prints `BOOKENDS echoed `<id>`` when the close moves on the cover's
  `data-echo` motif, and a finding when the cover lives and the close is still (`cover only`), when
  both live on no shared motif (`unlinked`) or when only the close lives. `check_gestures.py` holds
  the catalogue's caps, budget and modes to motion.js and choreograph.py. Measured on a three-slide
  fixture (`scripts/test_motion_ambient.py`): at idle 0, every half period and the end the frame is
  the static frame (MAE 0) and the beam carries no inline style; harness, cuts and `--determinism`
  without a finding.

### Presenter steps — one idea per key press

A presenter who narrates a sequence wants the picture for an idea to arrive when they start
talking about it. Stepping is that, and nothing more: **a step is an idea, never an element.**

**What is stepped.** `choreograph.py` groups a slide's beats — and the members of a group beat —
into steps from the layout alone, the way it decides beats. No brief field, no agent:

| Layout | Steps |
|---|---|
| 2–4 cards side by side (or stacked, each a full-width point) | one per card: **columns** / **rows** |
| 3–8 boxes in a line with connectors between them | one per stage; two stages per step from five stages on: **process** |
| a title and its lead text, then a chart, a table or the number that counts | two: the claim, then the **proof** |

Everything else on the slide joins the idea it sits in (by position); what spans most of the
slide is the frame when it arrives before the ideas and the conclusion when it arrives after; an
arrow belongs to the stage it leads to. Three rules keep every settled step a slide of its own:

- **what sits inside something arrives with it** — a label with its shape, never an empty
  chevron and never a label on nothing;
- **a figure is never shown in part** — an SVG diagram, a marked chart (its frame, marks, labels
  and annotation: see *Charts — frame, marks, annotation*), or the slide's bars, that is not the ideas themselves
  arrives whole (three bars of five are a different chart, and axes without their data are no
  chart): with the idea it sits in, or as the frame / the conclusion when it runs under several.
  Only a figure with exactly one shape per idea is told with the ideas. A marked chart under a
  title and its lead is the proof step, and plays there in its own order (frame, marks, labels,
  annotation); a plan that splits one across steps fails `check_motion.py`;
- **nothing sits on stage ahead of its step** — ink that lies inside a later step's block without
  being its descendant (an icon drawn over an SVG box; in the auto build it is alone for a
  moment) is handed to the runtime as a *rider* of that block (`riders` in the spec) and held
  back until the block's step.

The first step plays on arrival and always carries the title tier and the first idea, so the
slide never waits with nothing to read. A slide without a title beat, a grid of equals, five
cards in a row and a directed scene (told in one piece) take no steps — unless the scene says how it steps (`steps`, or `perStep` on a token travel: "A travel told over key presses").

**The limits**, enforced while planning over the whole deck, the way the hero budget is
(`STEP_MIN/STEP_MAX`, `STEP_SHARE`, `PRESS_BUDGET` in `choreograph.py`; `steps` in
`gestures.json`):

- a stepped slide has **2 to 4 steps** (settled states; the first is the arrival);
- **about a quarter** of a deck's slides are stepped (`round(slides / 4)`, at least one);
- the deck costs **at most 1.5 key presses per slide** on average. A slide costs as many presses
  as it has steps — one for each step after the first, and the one that leaves it — so a slide
  without steps costs 1.

When more slides could be stepped than the deck can afford, the best layout wins (a process,
then columns, then rows and claim → proof) and, among equals, the slide farthest from one
already stepped, so the steps spread over the deck. A `--files` re-run cannot buy steps the rest
of the deck has already spent. `--summary` shows `steps 3/columns` on a stepped slide and one
deck line (`steps: 4 of 18 slides stepped · 27 key presses with stepping on`).

**How it plays.** Stepping is a viewer toggle: the **Steps** button or `T`, off unless intake set
`motion.steps` (then it starts on); the choice is remembered per deck; `index.html?steps=1` /
`?steps=0` force it. With it **off** no slide is asked for steps and the deck plays exactly as a
deck without them — the auto timeline, tween for tween. With it **on** the viewer loads slides
with `?steps=1`, and a stepped slide:

- plays its first step on arrival (through the same `enter` / `play` cut protocol) and comes to
  rest on a pause;
- on forward plays the next step and rests again; a press while a step is still building brings
  that step to rest at once — a press is never lost and never skips a step; only from the last
  step at rest does forward leave the slide;
- on back returns to the previous settled step at once (no reverse animation), and from the
  first step to the previous slide, which is shown finished: back again walks its steps down;
- shows `7 / 18 · 2/3` in the counter (slide, then step).

The runtime does not build a second set of tweens. It builds the slide exactly as the auto
timeline builds it and then moves each member's tweens: a step starts when the step before has
come to rest, and inside a step an element keeps its auto offset from the one before it unless
that would leave nothing moving (the gap another step's elements used to fill); the focal
element keeps its hold. A pause sits between two steps, where no tween is in flight. Because the
tweens are the same, the invariants are the same: the end state is the static DOM, a seek shows
what play shows, `?static=1` and reduced motion show the finished slide (they win over
`?steps=1`), and the deck's one ease language is untouched.

**Frozen frames.** `NN-slide.html?step=k` holds the slide at settled step k (1-based; the last is
the end of the build); `?step=k&t=0.3` is 0.3 s into that step's build; `?steps=1&t=1.2` is the
stepped timeline at 1.2 s. These are what the harness, a filmstrip and a critic ask for.

**What checks it.** `check_motion.py` fails a plan outside the limits (step count, a first step
without the title, an atom that names no beat or member, steps on a scene, the deck's quarter and
its press budget) and runs every stepped slide a second time with `?steps=1`: same static end
state, as many steps as planned, no tween across a pause. `check_gestures.py --deck` prints the
deck's steps and fails on the same limits. `motion_harness.py` opens every stepped slide at each
settled step and raises **STEP WITHOUT A TITLE** (the title's box farther than 10 % of the way
from the paper to rest), **TEXT MID-FLIGHT** (a text block on stage whose words, box ± 2 px or
opacity − 0.05 differ from the resting slide's) and **AHEAD OF ITS STEP** (visible ink no beat
owns inside the resting box of an element of a later step), reports `steps`, `presses` and each step's
moving time per slide and the deck's presses per slide (over 1.5: **PRESS BUDGET**); `--steps`
runs the every-frame analysis on the stepped timeline, and `--cuts --steps` measures the cuts
with stepping on.

### An element that travels across the cut

Sometimes one thing on a slide is the very thing the slide before ended on: the number that was
the big stat and is now one row among others, the icon of the pillar this slide is about. That
thing can stay on screen through the cut and move to its new place. The eye follows it, and the
new slide is read as "that, in its context" without a word from the speaker.

**Marking a pair.** The same `data-carry="<id>"` on the element on both slides, and nothing else
in the markup. The narrative asks for it with a `Carry:` line in both briefs, with one id, and in
`motion-thesis.md` (one to three pairs, or `Carry: none — <reason>`); the designer
adds the attribute to the thing itself (the number's own element, the icon tile), not to the card
around it; the motion director reports a missing one and never edits a slide. A deck uses this once or twice, three times at most. On every
cut it stops meaning anything. A deck that carries nothing says why in its thesis; the motion
critic flags one that does not.

**What may be carried.** `choreograph.py` measures both slides at rest and applies every rule
below. A pair that breaks one is refused: its cut stays the deck's own, and the refusal is said
by name in the run's output, in `--summary` and in `motion.json` (`carry_refused`). A refusal
is a report, not an error.

| Reason | The rule it broke |
|---|---|
| `words` | text: the same words on both slides |
| `font-size` | text: the same font size. Text is never scaled, so a 112 px divider title and a 48 px content title are not a pair (measured: every way of carrying them blanks the screen or shows the words twice) |
| `font` | text: the same family, weight, style and letter-spacing |
| `wrap` | text: the same line breaks; an inline run over several lines cannot be lifted out of its paragraph |
| `box-size` | a box that changes size, and is a line of text on one of the two slides (no box painted, nothing drawn): text is never resized. An image, a shape, a chart frame or a card may change size (below) |
| `kind` | text on one slide, a shape on the other |
| `transform` | no rotated or scaled ancestor |
| `hidden` | visible on both resting slides |
| `still` | it rests within 4 px of the same place on both: nothing to move, the cut's own continuity keeps it on stage |
| `cap` | one element per cut; the first valid pair in the arriving slide's markup travels |
| `duplicate` | an id is marked once per slide |
| `alone` | a mark with no partner on a neighbouring slide does nothing |
| `off` | one of the two slides has motion off |
| `ground` | the same ground behind it on both slides: what is painted in its box with the element hidden differs by less than MAE 0.5 (luminance). A label on a blue wash on one slide and on white on the next pops through the dissolve. Allowed when the element paints an opaque chip of its own over its whole box on both slides (then the harness compares the pixels inside the chip) |
| `svg` | an HTML element: a `<text>` or shape inside an `<svg>` cannot be carried (its stand-in is laid out in HTML, where it does not paint). Set the label over the drawing, or mark the whole `<svg>` |

**A box that changes size (2026-12-20, Magic Move).** An image, a shape, a chart frame (an
element holding an `<svg>`, an `<img>` or a canvas) or a card (a box that paints a fill or a
border) may have another size on the next slide: the small picture that becomes the hero, the
full chart that shrinks into a column. No extra mark: the same `data-carry`. The traveller is the
morph box — a clip-path inset (`round r`, the two corner radii mixed) and its layout position,
never a transform and never a scale — holding the element laid out at each side's own size,
centred in the box: the slide being left hands its layout over at the cut (every computed style
inlined, so it paints in the arriving slide as it painted in its own) and it fades out over the
last 55 % of the move, while the arriving slide's own layout fades in over the first 55 %. Glyphs
are never resized: they cross-fade between the two layouts. The move is capped like any carry
(at rest 0.75 s after the key press), starts on the old box's painted pixels and ends exactly on
the new one; forward and back, with presenter steps and in the single-file export. The run says
`carry \`<id>\` resizes W×H → W×H`. A line of text (words that paint no box and draw nothing)
is still held to the text rules: a different font size is refused (`font-size`), and so is a
different wrap. `data-carry-morph` keeps the older morph: a box of fill whose new content is
wiped in.

**Checked while designing.** `choreograph.py --deck-dir D --carry-check [--files …]` measures
the pairs that touch those slides exactly as above and exits 1 on a refusal; it writes nothing and
needs no motion setting. The designer runs it once both slides of a pair exist, and `imprimatur
check chunk` runs it on a chunk with a marked pair, so a different ground or a size change is
named before design ends, not at §7b. A pair the thesis marks `stay` is built in the same place
at the same size on both slides: a hold, always on time.

**What plays.** The cut between the two slides becomes `carry`, in place of the Link's or the
deck's, for that pair only, in both directions:

1. At the key press the outgoing slide puts a stand-in over the element (a clone in its own
   document) and fades everything else it built over 0.17 s. What no beat owns stays: the
   ground, a wash, the footer.
2. The stages dissolve over the last 120 ms of the 200 ms cut. A hard swap pops whatever the two
   grounds do not share (measured: a side panel appearing in one frame, 451,942 pixels).
3. The arriving slide holds its own stand-in at the old place, then moves it to rest in 0.55 s on
   the deck's move ease, on a clock of its own — whatever the distance: a carried move is capped so
   it is at rest 0.75 s after the key press (`CARRY_MOVE_MAX_S`; the harness names a later one
   CARRIED ELEMENT LATE). Distance scaling (H4) applies to travel inside a slide only. The rest of the slide starts to build a fifth of
   the way into the move. When the move is over and whatever contains the element has landed,
   the stand-in is exchanged for the element.
4. Going back, the earlier slide is shown finished, its content fading in as one piece while the
   element travels the other way. A line of text it would pass over is held back until it has
   gone by.

The stand-in is never scaled and never rotated. It is moved through its layout position
(`left` / `top`), not a transform: laid out where the element was laid out, it is painted on the
same pixels on both stages at any viewport size. Measured on a house-template deck, forward and
back: the box moves at most 0.02 px between the two stages; the pixels inside it differ by MAE
0.0 at 1920 × 1080 and at most 0.37 (of 255) at 1280 × 720 and 1366 × 768. A translated stand-in
measured 3.9 to 4.9 there.

**What it changes in the plan.** A carried number does not count up again. The beat that owns
the element (the element itself, and the card that holds it) plays on arrival and is never a
later step: a carried element moves on the slide change, never on a key press inside the slide.
With stepping on, a step is reported at rest only when the element has landed.

**Where it does not play.** A jump (digits, `Home`, `End`), the static deck, a reader who asked
for reduced motion, a slide that did not build: the deck's own cut. A slide opened alone, or
reached through any other cut, builds exactly as it always did.

**Stale pairs.** Each side of a pair holds the other side's layout, with that slide's body hash.
Editing one slide makes both stale: `choreograph.py --check` prints `STALE carried pair`, and a
`--files` run on one of them plans its neighbour again.

**The harness.** `motion_harness.py --cuts` reports each carried element: the box jump where the
stages swap (a finding from 1 px: CARRIED ELEMENT JUMPS), the pixel change inside its box (from
0.5 MAE: CARRIED ELEMENT POPS; a resized box is judged the same, its layout left being the one
in the box at the swap), the stand-in against the element at the key press (STAND-IN
DIFFERS: a style the element takes from an ancestor did not come along), CARRIED ELEMENT LOST,
and TRAVELLER OVER TEXT when the element is on top of a readable text of the arriving slide for
0.1 s or more. A carried element on show is not a blank screen however small it is; the time it
stood alone is reported (`kept_alone_s`). When the harness reports a crossing, move one of the
two or unmark the pair.

**Switching it off.** Remove the marks, or set `"motion": {"carry": false}` at the top level of
`deck-state.json`.

### What it writes

- Into each slide's `<head>`, just before `</head>` (insert-only, idempotent, `--strip` removes it):
  ```html
  <script id="imprimatur-motion-spec" type="application/json">{…beats…}</script>
  <script id="imprimatur-motion" src="motion/motion.js" data-gsap="…gsap.min.js"></script>
  ```
  Selectors are `#slide > :nth-child(n)` paths only — no class or hex can appear, so the static
  check's regexes never match them and Edit-mode class changes never break them. The spec
  carries `body_hash`; a body edit after choreography makes it STALE. A stepped slide's spec
  also carries `steps`: one list of atoms per step, an atom being a beat (`"b4"`) or a member of
  a group beat (`"b3#2"`, 1-based) — and `riders` when it has any; every other slide carries
  `"steps":[]` as before, so its head block is the one the engine wrote before steps existed.
  The two slides of a carried pair carry the move: `carry.move` on the arriving one,
  `carryNext` on the one before it, each with the other's body hash. A deck without a mark
  carries neither, and its head blocks are byte for byte what they were.
- `<deck>/motion/motion.js` (the runtime) and `<deck>/motion/motion.json` (the deck manifest:
  ordered slides, per-slide specs, the transition — the shape a later video export reads).

### What the runtime guarantees

- **Static under automation.** `navigator.webdriver` (every Playwright run: PDF, PPTX IR, QA),
  `?static=1`, `window.__IMPRIMATUR_STATIC`, `prefers-reduced-motion` → the script returns
  before touching the DOM. Exports never see motion and never fetch GSAP.
- **End state = original DOM.** Inline styles are recorded before the first tween and restored
  at the end; count-ups write the original string back. Every frame in between is a function of
  the timeline's time: digits and arrow markers are written by tween setters, never by
  callbacks, so a seek (`?t=`, the harness, a filmstrip) shows what play would show. `check_motion.py` proves it: static
  screenshot vs end-of-timeline screenshot, MAE ≤ `motion.qa.maxMae` (0 = pixel-identical).
- **An element's own transform is the base of every move.** A label centred by
  `translate(-50%)`, an icon group translated into place: the runtime reads the element's own
  matrix once and pins GSAP's model to it in px before the first tween, and every gesture moves
  relative to that base. (GSAP reads `translate(-50%)` back as "−50 % of the box plus a remainder"
  and measures the box by `offsetWidth`, a rounded number: once a tween had touched such an element
  it sat up to a quarter of a pixel off — its text re-antialiased for the whole build — until the
  restore snapped it back. The harness reported it as LANDS AT THE END on four labels of the
  roadmap template, 2026-12.)
- **One paused GSAP timeline per slide** at `window.__timelines[file]` (hyperframes contract:
  seek-safe `fromTo`, transforms + opacity only, no clocks, no randomness) — the bridge to an
  MP4 export later.
- Embedded in the viewer, a slide holds its entrance until the viewer sends `play` (so a
  preloaded slide never animates unseen); opened standalone it autoplays.
- **Steps only when asked.** Without `?steps=1` (the viewer's toggle) the spec's `steps` are not
  read at all. With it, the same tweens are re-timed step by step and the timeline waits between
  two steps; a slide without steps plays its auto timeline untouched.

## Orchestrator duties at §7b and §8

- **Once, after assembly and after the audits are clear** — motion must never mask a static
  defect. Run the three §7b commands above; read only the `--summary` (§ Reading the summary)
  and override only when a line is wrong (§ Overrides). Never hand-write a motion spec.
- **Director, where labels are not enough.** Spawn `motion-director` once (header block +
  `DECK` + the slides `imprimatur next` names, ≤ 2 KB): those whose point is something that moves,
  and visual slides nobody labelled; it serves
  `motion-thesis.md`, hands its scenes in and reports one line per scene; then re-run
  `choreograph.py --deck-dir D` so the scenes merge in. Title-only slides (dividers, one-line
  statements, agendas) keep the auto plan.
- **The harness is the gate.** A finding names the element and the moment (MOVES AFTER
  LANDING, LANDS AT THE END, BEFORE ITS CONNECTOR …) and writes a contact sheet under
  `<deck>/motion/harness/`. A finding on an auto slide is an engine or override matter
  (`data-motion`, a slide override); a finding on a `SCENE=` slide goes to the motion
  director as a fix round. Never ship a motion deck with findings open.
- **A fix round.** Harness lines that come straight after the director's report go to it as one
  message. Anything later (the motion critic's fixes, a scene gone STALE, a review comment) goes
  to **one fresh `motion-director`**: header block, `FIX ROUND`, the numbered list, each item with
  its slide and the finding's words. It changes those scenes only. A director idle for more than
  five minutes has lost its cached context and pays for all of it again (234–255 K tokens, twice,
  on the clean run of 2026-12-20: $2.33 before a word was written).
- **§8's `qa.py`** also proves the end state equals the static slide pixel for pixel; a later
  body edit makes that slide's spec STALE (`qa.py` FAIL) → `choreograph.py --files <touched>`.
  PDF and PPTX are unaffected either way.
- **The contact sheet.** `motion_strip.py --deck D --out D/scratch/contact.png` puts every
  slide's filmstrip on one page (6 frames at scale 0.2 per slide, captured in parallel, about
  20 s for 11 slides): the whole deck's story at a glance, for the owner at review and for the
  motion critic's deck-level score.
- **The motion critic at §8.** Spawn `motion-crit` once, read-only (header block + `DECK`,
  ≤ 1 KB), in the background while you serve the preview. It scores the deck's story first, from
  the contact sheet against `motion-thesis.md` (motif, order, bookends, continuity), then five
  sampled slides; a deck row under 8 is REVISE. Apply its fixes the way you apply an
  auditor's: an override, a `data-motion` attribute, or a fix round for the failing
  scenes, all in one list — never a hand-written spec. A re-check after those fixes is a
  fresh `motion-crit` with `RECHECK` and its earlier FIX lines; it scores each resolved /
  partial / unresolved and cannot pass on partial.

## Reading the summary

```
02-cards.html        08-product-cards     7 beats  1600 ms  emphasis=brief  [eyebrow,title,card×3,kpi,kpi,kpi]
03-flow.html         12-process-flow      6 beats  1500 ms  emphasis=-      [eyebrow,title,card×2,card×3,connector×3]
```

The second line of the summary is the deck's directions (`axis: y/up ×9 · x/left ×6 · longest run
3`), and every slide line carries its own (`axis=x/left(layout)`; `-` when nothing travels).

Look for: an `emphasis=-` on a slide whose brief named one (the sentence did not match any
region text — add `data-motion="emphasis"` to the element, or set `emphasis_sel`); a slide at
exactly its budget with many beats (dense — fine, or merge with a `data-motion="none"` on the
busiest block); a role that is wrong for the slide (a decorative number counting up → mark it
`data-motion="none"`). Everything else is the pack's taste, not yours.

## Overrides (rare; recorded, never improvised)

| Where | Form | Meaning |
|---|---|---|
| slide markup | `data-motion="none"` on any element | never animate it or its descendants |
| slide markup | `data-motion="emphasis"` | this is the last beat (on an element inside a beat: that beat moves last, or the element is split out and lands last — "A point inside a beat") |
| `deck-state.json` `slides[]` entry | `"motion": {"enabled": false}` | this slide stays static (block stripped) |
| `deck-state.json` `slides[]` entry | `"motion": {"emphasis_sel": "#slide > …"}` | explicit emphasis target |
| `deck-state.json` top level | `"motion": {"steps": true}` | the viewer opens with presenter steps on (the presenter can still turn them off with `T`) |
| `deck-state.json` `slides[]` entry | `"motion": {"steps": false}` | never step this slide |
| `deck-state.json` `slides[]` entry | `"motion": {"steps": true}` | step this slide first when the deck cannot afford every candidate (it still needs a layout with separable ideas, and the deck's limits hold) |
| `choreograph.py --no-steps` | flag | plan no steps for this deck |
| slide markup | `data-carry="<id>"` on the same thing on two neighbouring slides | it stays on screen through the cut and travels to its new place (the pair's rules: "An element that travels across the cut"). An id on one slide only FAILs the whole-deck `qa.py` run (`carry.half`); a pair marked on both that the engine refuses does not |
| slide markup | `data-join="<id>"` on the subject slide A ends on and slide B opens with (the `Join:` line both briefs carry, with one id) | nothing moves: `choreograph.py` records where each mark is (`join` in the spec); on a slide with no director scene the auto plan opens the body on the mark it shares with the slide before (the beat that brings it plays first after the title tier, split out of its group when it is one member of one) and `story_score.py` counts the cut as a `subject` join when A's last subject and one of B's first subjects after the title tier bring the marked element; a planned join that is not marked or not played is named. An id must be on a slide next to its own: `check_joins.py`, in every whole-deck `qa.py` run of a motion deck, FAILs one that is on one slide only (`join.half`), so `check deck` does; `check chunk` does not look |
| `deck-state.json` top level | `"motion": {"carry": false}` | no element is carried in this deck, whatever is marked |
| `deck-state.json` `slides[]` entry | `"motion": {"dir": "up"}` (`up` · `down` · `left` · `right`) | this slide's content comes from there, whatever its layout or the run it sits in |
| `deck-state.json` top level | `"motion": {"transition": "push"}` | viewer transition override (`crossfade` · `push` · `zoom-through` · `none`; a moving cut may take a direction, `push:down`) |
| `deck-state.json` top level | `"motion": {"cut_dir": "down"}` | the deck's one cut direction (`left` · `right` · `up` · `down`): every moving cut chosen by a Link or a slide override takes it unless it names its own (§ One cut direction per deck); without the key, a suffix on `motion.transition` (`push:down`) is the deck's direction |
| `deck-state.json` `slides[]` entry | `"motion": {"transition_in": "push:down"}` | this slide's cut in, whatever its Link says — how the director gives every moving cut the thesis's direction (§ One cut direction per deck) |

Runs on one deck take turns: a `choreograph.py` run that writes holds `motion/.lock` from
before it reads the plan until it has written it, so a designer's one-slide re-run and the
motion director's deck run never overwrite each other — the second waits (it says so) and plans
from what the first left; it gives up after `IMPRIMATUR_MOTION_LOCK_WAIT` seconds (900) with
nothing written, exit 3.
After any override or body edit: `choreograph.py --deck-dir D --files <touched>`, then
`qa.py --deck-dir D --files <touched> --json`.

## Presenting

`index.html`: `→ ↓ Space PageDown` next slide · `← ↑` previous slide (shown finished: on a
cut that shows both slides through each other its content fades in as one piece when the slide
being left is nearly gone, so two finished slides are never read on top of each other) ·
`Home`/`End` · digits + `Enter` · `F` fullscreen · `S` motion on/off (persisted) · `T` presenter
steps on/off (remembered per deck; with them on, forward plays a stepped slide one idea at a
time and back returns one settled step at a time) · `R` replay the slide · `N` presenter view
(a second window: the slide the room sees at its step, the next step or slide, the speaker notes,
the time on this slide against its target, the time since the view opened, the clock, "Slide 3 /
12 · step 2 of 4"; keys pressed in either window drive both; notes and targets as in
`skills/pptx-export/SKILL.md` § Speaker notes convention) ·
`index.html?static=1` forces the static deck, `?steps=1` opens it with steps on. Serve over HTTP
(`imprimatur preview --deck-dir D`) as at §8; `file://` works too.

## Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `qa.py`: `motion: motion spec is STALE` | body edited after choreography | `choreograph.py --files <slide>` |
| `qa.py`: `end state differs … MAE` | an element the runtime could not restore (rare: a script in the slide also writes inline styles) | `data-motion="none"` on that element; report if it recurs |
| `qa.py`: `selector resolves to nothing` | DOM restructured after choreography (also STALE) | re-run `choreograph.py --files` |
| slide shows blank for a moment, then static | GSAP did not load: a deck built with `assemble_deck.py --cdn`, or one assembled before decks were offline, and no network | the runtime lifts the veil and gives up gracefully; re-run `assemble_deck.py` then `choreograph.py` — the deck then carries `vendor/gsap.min.js` and the block loads it (`deck-assembly.md`, Offline by default) |
| `choreograph.py` exits 2: `error: NN-slug.html: … did not load` / `… is not ready` | the slide could not be read as itself: the Tailwind runtime, a stylesheet, a script or a font failed to load (no network, a failed fetch on a loaded machine, a missing file), or its styles never settled within 20 s. The planner used to read such a slide anyway and plan from the unstyled document — a cover with no beats, a two-column slide with 1 beat for 11 — without a word | fix what did not load and run it again; an assembled deck folder needs no network (`assemble_deck.py`). No slide was planned and no plan was written |
| viewer keys do nothing | focus inside a slide that has no runtime (a static slide in a motion deck) | click the dark background; slides with the block forward keys themselves |
| a static SVG chart sits on stage while the slide builds | nothing in it carries `data-chart-part`, so it is a picture (and usually under the pack's `never`) | mark its bars / lines / segments `data-chart-part="mark"`, value labels `label`, a callout `annotation`; re-run `choreograph.py --files` |
| `choreograph.py`: `carry … refused (<reason>)` | a marked pair breaks a rule (other words, another font size, another box, a second element in the cut …) | not an error: the cut stays the deck's own. Change the slides so the pair qualifies, or remove the marks |
| `choreograph.py --check`: `STALE carried pair` | one slide of a pair was edited after the plan | `choreograph.py --files <either slide>`: it plans both again |
| harness `--cuts`: `ARRIVAL RESIDUE` | after the cut the screen is not the slide's static picture: a stage still rastered as it was mid-cut (the viewer keeps `will-change` only while a cut plays) or a style the cut left behind | re-assemble the deck (`assemble_deck.py`) so it carries the current `motion/viewer.js`; if it stays, it is an engine defect |
| harness `--cuts`: `TRAVELLER OVER TEXT` | the carried element passes over text of the arriving slide that is already readable | move one of the two, or remove the marks |
| harness: `MARKS BEFORE THEIR FRAME` | a hand-written or directed plan sets a chart's marks off before its axes and gridlines have landed | let `choreograph.py` plan the chart, or move the scene's frame beat first |

## Never

- Never write or edit a motion spec by hand, and never spawn an agent to "design the
  animation" — the script reads the structure; your job is the summary and the rare override.
- Never give a slide its own curve, a bounce, or an overshoot; never move the whole frame at once
  (the eye needs an anchor); never animate text the viewer is reading; no particles, glow or
  rainbow gradients; one "wow" per deck. Rules distilled 2026-10-10 from howseen's anti-"AI
  motion" list and iart's restraint pass.
- Never run §7b before the audits are clear, and never on a deck that said no at §1.
- Never add `<script>`s or inline styles to slides to achieve motion; everything the runtime
  needs is in the pack's `motion` block.
