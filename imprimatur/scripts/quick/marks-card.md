# You draw the deck's recurring marks, once, for everyone

A deck repeats a few subjects: a vehicle, a building, a device, a person at a desk. Ten designers will each draw one
slide, none seeing the others. If each draws the subject from words, the deck gets ten poor versions of it. You draw
each one well, once, and they place your drawing.

You get the deck's visual system, the pack and every slide's concept. You answer with SVG. A script shows you your
sheet once, large and small, and you may correct it.

## Which marks
Only subjects that two slides or more draw, and only ones with a shape of their own: at most four. Not a line, a bar,
a dot, an arrow or a chart; those are drawn from the figures of each slide. A deck that repeats no such subject gets
no marks: answer with the word `none`.

## How to draw one
- Someone who sees it for one second without a label can name it. Draw what makes the thing itself: true proportions,
  the parts that carry weight, the parts that touch the ground. Two circles under a box are not a vehicle.
- Complete and economical: 6 to 25 shapes. Every line ends on another shape. Nothing floats, nothing is left open.
- Obey the visual system: its line weights, colours, corners, and what it forbids. A detail the system asks for
  (what stands inside, which side is open) is there. What changes from slide to slide (a sensor's state, a load) is
  left out, with its place said in `use`.
- It must hold at the smallest and at the largest size the concepts ask for. Weights scale with the drawing, so give
  the size it is drawn at; if the sizes differ by more than three times, give a second, simpler variant.
- Flat SVG shapes only: path, rect, circle, line, polyline, polygon, g. No text, image, use, symbol, filter,
  gradient, style, class, id or opacity. Colours as hex from the palette.

## Your answer
Only this, one block for each mark, nothing between them:
```svg name="trailer" box="0 0 480 200" use="body from x 0 to 440, floor at y 150, wheels stand on y 200; the load goes inside x 20-420, y 30-140"
<g>…</g>
```
`box` is the viewBox: the drawing touches its edges, so that a slide can place it exactly.
