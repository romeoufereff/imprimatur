# PPTX export — fidelity history

The fidelity contract in `../SKILL.md` states what the exporter does now. This file keeps what
each row used to do, in which release that changed, and the deck that showed it. Nothing here
is needed to run or verify an export; read it when an old deck or an old export behaves
differently from the contract.

One entry per change, oldest first.

## 1.4.3 — textboxes are the element's border box, exactly

Up to 1.4.2 the builder padded every textbox by 1/2 px left/top and 4/6 px in size: slack
from the era when text wrapped inside the box, which shifted centred and right-aligned lines.
1.4.3 removed it. Padding lives in the text frame insets (`lIns/tIns/rIns/bIns`), not in the
shape geometry, which is why the verification checklist's geometry cross-check expects
sub-pixel deltas.

## 1.5.8 — translucent gradient stops keep their alpha

Before 1.5.8 a stop's alpha was dropped at parse time, so a fade (`#FFF 0% →
rgba(255,255,255,0) 100%`, the cover image-slot wash) exported as a solid block with a hard
edge. Found on client covers, 2026-10-07. Since then each stop carries `<a:alpha>`.

## 1.5.9 — SVG `<tspan>` runs

Before 1.5.9 the text after a `<tspan>` (its XML tail) was dropped and the tspan's own fill
ignored, so a two-tone repository name exported as just its first word (a client repository
map, 2026-10-07). Since then an SVG `<text>` is one textbox with one run per segment, each in
its own colour.

## 1.6.2 — gradients inherited through `xlink:href`

Before 1.6.2 an SVG gradient that took its stops or attributes from another gradient through
`xlink:href` (as Illustrator exports them) made the SVG fall back to a picture. Since then
`svg2shapes.py` resolves the chain and the SVG converts to native shapes.

## 1.6.4 — chart or diagram is decided by provenance, not size

Before 1.6.4 a 150-element cap doubled as the chart test: a dense hand-drawn diagram (a client
roadmap's knowledge-graph row, 180 elements) became a picture, while a 42-element ECharts chart
exploded into shapes. Since then `extract_ir.py` stamps `data-pptx-chart` on SVGs an ECharts
container drew, those stay pictures, and a hand-drawn SVG converts at any density up to a
500-element safety ceiling.

## 1.6.5 — background images under content

Before 1.6.5 an element with a background image that also held content was screenshotted with
its content baked in (a warning, nothing more). Seen on a client deck's gradient pill badges
inside a grid-line-pattern lane (`07-parallel-lanes.html`), and on 2026-10-23 on an executive
briefing's gantt track (bars and labels over a gridline background) and accelerator cards (a
heading inside a layered gradient border); the designers split those into sibling layers by
hand. Since then only the background is the picture and the content exports as editable shapes
on top, so the split is no longer needed.

## 1.6.6 — `<img>` of an SVG

Before 1.6.6 an `<img>` whose source was an SVG (the co-brand partner logo) was a 1x screenshot:
an 86×31 px EPAM mark, soft when projected. Since then it goes through the same native-shape
path as an inline `<svg>`.
