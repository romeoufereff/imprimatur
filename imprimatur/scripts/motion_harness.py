#!/usr/bin/env python3
"""
Motion harness — every element, every frame, measured against the resting slide.

What a filmstrip cannot do: it shows eight moments and a human guesses. This drives each slide's
timeline deterministically (seek, never play), screenshots EVERY step (default 50 ms) through the
entrance, fires the completion (the restore), and compares the box of every animated element —
each beat's targets, each group member, the emphasis — against the slide at rest (`?static=1`).
The last sample is the end of the timeline itself, whatever the step. From the per-element distance
series it reports, per slide, the findings a viewer notices:

  MOVES AFTER LANDING   the element reached its resting pixels, then changed again (the jump up,
                        the shake, the zoom-out at the end: an emphasis re-applying a from-state,
                        two tweens on one element, a scale settle)
  LANDS AT THE END      first reaches rest only in the last 10 % of the entrance or at the restore
                        (hidden by a stray from-state until then: icons that "appear at the end")
  NEVER LANDS           still differs from rest after the restore (a restore miss — qa.py's MAE row
                        would also fail)
  SNAP AT RESTORE       the completion changes the element (a transform removed from a layer)
  BEFORE ITS CONNECTOR  a node visible before the `draw` beat that leads to it has finished
  VISIBLE FROM FRAME 0  an element some beat targets that is already at rest at t = 0 (never
                        animated: the highlighted card nobody grouped)
  DEAD STRETCH          inside the build, nothing new appears for longer than --dead-max (3 s):
                        the picture's change over 0.5 s stays under max(0.05 % of the frame,
                        ¼ of the slide's median change). The deliberate hold before the point
                        (the focal beat's own start) and everything after the slide has come to
                        rest are exempt — a long silence there is the reading beat, not a gap.
  TEXT OVERLAP          two text blocks intersect at a sampled time although they do not at rest,
                        for two consecutive samples (a card rising through its neighbour's label, a
                        title sliding over the eyebrow). A block is the nearest non-inline ancestor
                        of a text node, so word-split spans and lines-mask wrappers are one block and
                        never reported against each other; text at opacity < 0.05 or clipped away by
                        a wipe does not count.

  COUNT RUNS LATE       a count-up whose digits are still changing more than 2 s after the slide
                        started (the number a speaker points at is not yet the number). Counters
                        are seen at all since 2026-12: their digits are a function of the timeline's
                        time, so a seek shows them (before, 68 of 167 house findings were the harness
                        looking at frozen zeros).

  MARKS BEFORE THEIR FRAME   in a chart whose parts are marked (choreograph's chart-frame / chart-mark /
                        chart-label / chart-note beats), a mark or a value label is showing before the
                        chart's frame — axes, gridlines, axis labels — has landed: the audience sees data
                        before the scale it is read against. ANNOTATION BEFORE ITS MARKS is the same
                        rule one step on. Read from the DOM at every sample, per part: its PROGRESS is
                        its opacity down the ancestor chain, as a share of its resting opacity, times
                        the share of its ink it has laid down (a <rect>'s area, or a drawn bar's — a
                        <path> the runtime rebuilds as it grows; a stroke's revealed length, from the
                        dash array the runtime writes while it draws; a drawn donut segment's angle
                        that its sweep's wedge clip lets through; 1 for text and dots). A part is SHOWING from the first sample at which its progress is above
                        2 %, and has LANDED at the first sample from which it stays at 98 % or more
                        (text and dots also within 0.5 px of their resting place). Per chart the report
                        carries when the frame landed, when the marks were first showing and when the
                        last one landed, when the labels and the annotation landed, and `complete_at`
                        (the last part to land).
  CHART AS ONE BLOCK    a chart a library drew at run time (ECharts) whose fingerprint did not match the
                        plan's (another library version, an edit after the plan): the runtime brought it
                        in as one block instead of frame, marks, labels (motion.js checkCharts).
  TEXT SCALED           a visible text element (opacity ≥ 5 %) whose transform, multiplied down from
                        #slide, differs from the same product on the resting slide by more than 0.4 %
                        in scale or 0.2° in rotation, at any sample. A finding where the deck's
                        personality does not let text scale (corporate, premium); every run reports the
                        count (`text_scaled` of `text_hosts`) whatever the personality.

  MIXED DIRECTION       the slide's travelling elements do not share one direction. Read from the DOM at
                        every sample, per element the runtime is moving: its own translate against the
                        resting slide's (the transform's e / f, in px or SVG units), the inline `top` /
                        `left` of a split title's word and line spans (the kinetic titles move them
                        that way) and the side
                        on which a clip-path inset is still at least half closed (a wipe's edge travels
                        too). The stand-in of an element carried across a cut ([data-motion-standin])
                        is never read: it goes along the line between its two places, whatever the
                        slide's axis. An element TRAVELS when its largest offset over the build is 3 px or
                        more, or it is wiped; its direction is where it comes from, in the planner's
                        words: up (from below, it rises), down (from above), left, right (from that
                        side). A finding when a slide's elements travel along both axes, or both ways
                        along one. Not judged: a director's scene beats, the parts of a marked chart
                        (a label rises with its bar), an emphasis gesture, the idle drift. Per slide
                        the report carries `axis` ("y/up", "x/left", …, "mixed", or None when nothing
                        travels), `travel` (elements per direction) and `axis_planned`; the last line
                        of a run gives the deck's distribution and its longest run of consecutive
                        slides on one axis and direction.

Each finding names the element (role, effect, text snippet), the time, and the frames; a contact
sheet of the offending frames is written next to the report so the eye confirms what the number
says. Exit 1 when any finding is raised — the §7b gate after choreography.

Per slide the report also carries `title_at` (the 50 ms step at which the title's pixels are the
resting ones) and `count_done_at`; the last line of a run counts the slides whose title is readable
later than 0.5 s.

THE CUT BETWEEN TWO SLIDES (`--cuts [A-B]`): a slide measured alone says nothing about what the
audience sees while one slide leaves and the next arrives. This mode opens the deck's viewer
(index.html), holds each cut still (forward, then going back) with the viewer's own hook (`__imprimaturViewer.hold /
seek / release`: the same layer keyframes and the same `enter` / `play` schedule a key press runs,
on a clock the harness owns), and screenshots BOTH stages composited every --cut-step (25 ms) from
the key press until 1.6 s after the cut ends. Per cut it reports:

  near-blank time    how long the screen carries almost nothing. Each slide's PAPER is the slide at
                     `?t=0`: nothing built yet — the ground, the washes, whatever no beat owns.
                     The paper under a frame is the two papers composited the way the two stages
                     are at that moment (position and opacity). INK is a pixel of the content area
                     (the frame minus the bottom 100 px chrome strip) whose grey level differs
                     from that paper by more than 24 / 255: text, a rule or a filled shape at
                     roughly 10 % of full contrast or more. A frame is NEAR-BLANK when ink covers
                     less than 0.10 % of the content area (about 1,900 px at 1920 × 980: fewer
                     than a handful of words; one title line is 0.4–0.8 %). Measured at full
                     resolution — the 2026-12 audit thresholded grey < 200 on a 240 × 118
                     downsample, which averages thin strokes away and counts a wash as ink.
                     Stage filters (a blur of ≤ 4 px, the dim of push-depth) and the leak overlay
                     are switched off for this one measurement: they change every pixel of the
                     paper, and a softened slide is not an empty one (whether it can be READ is
                     the press-to-title row, taken from the real frame).
  double exposure    how long two different texts, one from each slide, sit on top of each other
                     (line boxes intersecting by the TEXT OVERLAP rule) while BOTH are at 25 % of
                     their full contrast or more (stage opacity × own opacity; a line under an
                     opaque incoming stage is hidden by it). The chrome strip is left out, as for
                     ink (a page number changing from 3 to 4 is not two slides at once). A finding
                     from 0.10 s.
  press-to-title     seconds from the key press — the viewer's wait before it posts `play` included
                     — to the incoming title being LEGIBLE: the title's box in the composited frame
                     is within 10 % of the way from the paper to the resting slide (nine tenths of
                     its ink in place), and stays so. `landed` is the stricter time at which the
                     box is the resting one (MAE < 0.6).

A cut with near-blank time above zero, or a double exposure, is a finding (exit 1).

ARRIVAL RESIDUE (2026-12). After every cut, forward and back, the cut is also played for real — a
key press, the cut and the slide's build in real time until the screen is still (two shots 300 ms apart the same), idle motion
paused at its start — and the screen is compared with the arriving slide rendered alone (content
area, footer chrome excluded): `arrived_mae` (`end_mae` is the same comparison after the held cut
is released; the seek re-rasters the stages, so the held path alone cannot show this). Above
RESIDUE_MAE (either one) it is a finding — the screen keeps something of the cut after it is over.
Not measured with `--steps` (a key press steps the slide instead of leaving it). Measured: a stage left with `will-change: transform` kept the raster it had
mid-push (MAE 0.04–0.63, single pixels up to 94/255), and a slide carried in after such an arrival
then failed the carry checks by accident.

GOING BACK. After the forward cuts the same cuts are held the other way (5→4, 4→3 …; `--no-back`
skips this), with the same three rows. Going back the viewer shows the earlier slide finished: on
a cut that shows both stages through each other its built content fades in as one piece when the
slide being left is under a quarter of its contrast, so the double-exposure row is the thing to
read; a cut whose incoming stage is opaque brings the slide in whole (`play +0`). A backward row
carries `"dir": "back"`, the text-scaled count over its samples and `end_mae` (the frame after the
cut against the resting slide, content area).

THE CARRY CUT (an element that travels across the cut: `data-carry` on both slides, planned by
choreograph.py). Three things differ. NEAR-BLANK knows a kept element: a frame with the carried
element on show (≥ 90 % opacity on either stage) is not blank however little ink it is (a lone
64 × 64 tile measured 0.2 %, a 32 × 32 mark 0.05 %, against the 0.10 % line); how long it stood
alone under that line is reported as `kept_alone_s`. Each carried element gets a row (`carried`):

  box jump          distance in slide px between the element's box on the stage being left, 1 ms
                    before the cut ends, and on the arriving stage as it ends (stages dissolved,
                    the arriving slide's own clock at 0). The box is the
                    first line box of a text element (a Range rectangle) and the border box of
                    anything else; the visible one of {stand-in, element}. From 1 px:
                    CARRIED ELEMENT JUMPS
  pixels at the swap  MAE (0–255) inside its border box (+2 px) between those two frames — the
                    first shot with the arriving stage switched off, so it is what the stage being
                    left shows alone: the two pictures the dissolve blends between. From 0.5:
                    CARRIED ELEMENT POPS. Not on show on one of the two: CARRIED ELEMENT LOST
  dissolve step     the largest MAE in that box between two consecutive samples while the stages
                    dissolve (whatever fades behind the element is in it; a row, not a finding)
  flip              MAE in the box across the sample at which the stand-in is exchanged for the
                    element (a row; under a viewport scale an element inside a container that
                    still carries the build's identity transform is rastered a fraction of a pixel
                    off until the slide's restore — measured 2–3 at 1280 × 720, 0.0 at 1920 × 1080)
  stand-in          MAE in the box between the outgoing slide at rest and the frame at the key
                    press. From 0.5: STAND-IN DIFFERS (a style the element takes from an ancestor
                    did not come along with the clone)
  at rest, travels  first sample from which the box stays within 0.5 px of its last place at full
                    opacity; the distance covered
  over text         longest run of samples with the travelling stand-in on top of a readable text
                    (≥ 25 % contrast, the TEXT OVERLAP intersection rule) of the arriving slide that
                    is not its own words. From 0.10 s: TRAVELLER OVER TEXT

and the cut reports `text_scaled` of `text_hosts` (TEXT SCALED during the cut is a finding where
the personality does not let text scale) and `end_mae`. `--viewport WxH` measures at another
viewport than 1920 × 1080: the slide is scaled to it, and a stand-in that is not painted where
the element was shows up in the pixels row there first.

PRESENTER STEPS. A slide the choreographer split into steps (2–4 ideas; the first plays on arrival,
each later one waits for a key press when the viewer's stepping toggle is on) is also opened at
every settled step — `?step=k`, the frame the room looks at while the speaker talks — and each of
those frames must be a slide someone can read:

  STEP WITHOUT A TITLE   at a settled step the title is not on stage: its box is farther than 10 %
                         of the way from the paper (`?t=0`) to the resting slide — the press-to-title
                         ruler — or the slide has no title beat at all
  TEXT MID-FLIGHT        at a settled step a text block is on stage but not at rest: its words, the
                         box around its lines (± 2 px; a clip in progress trims it) or its opacity
                         (− 0.05) differ from the resting slide's. Text that has not arrived yet
                         (opacity < 0.05, or under a tenth of its line boxes inside a closed wipe)
                         is simply not there, which is what a later step is for
  AHEAD OF ITS STEP      ink that no beat owns sits inside the resting box of an element of a LATER step and is
                         on stage already (an icon drawn over an SVG box that has not arrived): the
                         smallest animated box that holds it decides which step it belongs to. In the
                         auto build such a mark is alone for a moment; here it would sit there for as
                         long as the speaker talks. The planner hands these to the runtime as riders
  TWEEN ACROSS A PAUSE   the runtime found a tween that starts before a pause and ends after it
  STEP COUNT             a slide with more than 4 steps (or 1: a step list that reveals nothing)

Per slide the report carries `steps` (settled states; 1 = not stepped), `presses` (the key presses
the slide costs with stepping on = its steps: one per step after the first, and the one that
leaves it) and `step_s` (how long each step moves, press to rest). The last line gives the deck's
presses per slide; above 1.5 it is a finding (PRESS BUDGET). `--steps` runs the every-frame
analysis above on the STEPPED timeline of the stepped slides instead of the auto one (same
findings, the stepped clock; a count must be over within 2 s of its own step starting), and with
`--cuts` it opens the viewer with stepping on, so a cut is measured into a slide's first step.

BASELINE ACROSS ENGINE VERSIONS (`--baseline FILE`): per slide, the hashes of three frames — t = 0,
mid-build (the 50 ms step nearest half the timeline) and rest (after the completion restore, with
the idle timeline the completion starts held at its first frame: a slide with drift is as
run-stable as any other) — plus the timeline duration. The first run writes the file; every later run compares and names the slides
whose frames changed (exit 1), so an engine change is shown to have left a deck untouched, or exactly
which slides it altered. `--baseline-write` re-records. Each frame carries two hashes: `exact` (the
RGB pixels) and `q` (480 × 270 box-downscaled, 3 bits dropped per channel). `exact` was bit-stable
across separate browser launches under the deterministic flags below — measured 2026-11-30 on the
ACME pack's 25 choreographed templates (75/75 frames identical, two launches) and the harness test's
seeded slides — so a difference is reported as "changed" only when `q` differs too; a slide whose
`exact` alone moved reads "same within tolerance" (under ~8/255 on a 4 × 4 block average), a seam
for a future GPU or font-rasteriser change rather than a pass.

Usage:
    motion_harness.py <deck-dir> [NN-slug.html …] [--step 0.05] [--out DIR] [--json]
                      [--dead-max 3.0] [--baseline FILE [--baseline-write]]
    motion_harness.py <deck-dir> --cuts [A-B] [--cut-step 0.025] [--no-back] [--viewport WxH] [--json]
    motion_harness.py <deck-dir> --steps [NN-slug.html …]      # the stepped timelines, frame by frame
    motion_harness.py <deck-dir> --cuts --steps                # cuts with the viewer's stepping on
"""
import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from charts_still import still_charts  # noqa: E402

FLAGS = ["--disable-blink-features=AutomationControlled", "--deterministic-mode",
         "--run-all-compositor-stages-before-draw", "--disable-threaded-animation",
         "--font-render-hinting=none", "--force-color-profile=srgb"]
LAND = 0.6      # MAE below which an element is "at rest"
MOVE = 2.0      # MAE above which, after landing, it has visibly changed (a real jump measured 11–38; a token crossing a landed spoke 1.8)
MIN_PX = 12     # ignore boxes thinner than this (hairlines measure nothing)
DEAD_MAX = 3.0        # s: longest stretch inside the build with nothing new on screen
DEAD_WINDOW = 0.5     # s: change is measured between t and t − 0.5 s
DEAD_FLOOR = 0.0005   # share of the (downscaled) frame that must change in a window, at least (≈ a 46 × 46 px mark on 1920 × 1080)
DEAD_REL = 0.25       # … or a quarter of the slide's median change, whichever is larger
PIX_DELTA = 10        # a pixel "changed" when its grey level moved by more than this (0–255)
OVERLAP_MIN_PX = 3    # an intersection narrower or shorter than this is a touching line box, not an overlap
OVERLAP_SHARE = 0.15  # … and it must cover this share of the smaller line box
COUNT_BY = 2.0        # s: a count-up is over by now (choreograph.COUNT_BY_S)
CHART_SHOWN = 0.02    # a chart part is showing above this share of its resting ink × opacity
CHART_LANDED = 0.98   # … and has landed from this share on
SCALE_TOL = 0.004     # a text element is scaled when its transform's scale differs from rest by more than this (0.4 %)
ROTATE_TOL = 0.2      # … or its rotation by more than this (degrees)
# the cut between two slides (--cuts)
CHROME_PX = 100       # bottom strip (logo, footer, page number) left out of the content area
INK_DELTA = 24        # a pixel is ink when its grey level differs from the paper's by more than this (0–255): ~10 % contrast
BLANK_SHARE = 0.001   # near-blank: ink covers under 0.10 % of the content area
GHOST_VIS = 0.25      # a text counts as readable from a quarter of its full contrast
GHOST_S = 0.10        # two readable texts on top of each other for this long is a double exposure
LEGIBLE = 0.10        # the title is legible when its box is within 10 % of the paper → rest distance
CUT_TAIL = 1.6        # s sampled after the cut's own duration
RESIDUE_MAE = 0.02    # ARRIVAL RESIDUE: the arrived screen against the slide rendered alone (0–255); a clean arrival measures 0.000
TRAVEL_PX = 3.0       # an element travels when its largest offset from rest is at least this (px, or SVG user units)
CLIP_SHUT = 50.0      # … or a clip-path inset is at least this far closed on one side (%): a wipe in progress
AXIS_STREAK = 3       # consecutive slides on one axis and direction (choreograph.AXIS_STREAK)
AXIS_EXEMPT = ("scene", "visit", "emphasis", "chart-frame", "chart-mark", "chart-label", "chart-note")   # choreograph.AXIS_EXEMPT_ROLES
# presenter steps
STEP_MAX = 4          # settled states on a stepped slide (choreograph.STEP_MAX)
PRESS_BUDGET = 1.5    # key presses per slide, deck average (choreograph.PRESS_BUDGET)
STEP_BOX_PX = 2.0     # a text block at a settled step is at rest when the box around its lines is within this of the resting one
STEP_FADE = 0.05      # … and its opacity within this
# the carry cut (an element that travels across the cut)
JUMP_PX = 1.0         # the carried element's box may not jump by this much (slide px) between the stage being left and the one arriving
SWAP_MAE = 0.5        # … nor its pixels differ by this much (MAE 0–255 inside its box) between the two
CROSS_S = 0.10        # the traveller on top of a readable text of the incoming slide for this long is a finding
REST_PX = 0.5         # at rest: within this of its resting place, at full opacity
VIEW = [1920, 1080]   # the viewport the cuts are measured at (--viewport)

# A beat's elements, for every probe that reads the spec's beats. The runtime resolves each selector
# ONCE, on the untouched DOM, before it builds anything (`b._els`, a travel's `b._visits`): a
# director's travel token inserted into an SVG shifts the :nth-child index of every later sibling,
# so a positional selector read again on the built slide lands on the wrong node. `elsOf(sel, pre)`
# → one element (or null) per selector: the runtime's own when it resolved every one of them, the
# selector run again otherwise (the static slide, where nothing was built; a beat the runtime could
# not resolve in full). Spliced into the probes below at `/*BEAT_ELS*/`; it needs `m` in scope.
BEAT_ELS = r"""
  const isPath = p => Array.isArray(p) && p.length && p.every(x => typeof x === 'number');
  const selsOf = s => (Array.isArray(s) && !isPath(s)) ? s : [s];
  const elsOf = (s, pre) => { const sels = selsOf(s), own = Array.isArray(pre) && pre.length === sels.length ? pre : null;
    return sels.map((sl, k) => { if (own) return own[k] || null; let el = null; try { el = document.querySelector(m.toSelector(sl)); } catch (e) {} return el; }); };
"""


def _with_els(js):
    return js.replace("/*BEAT_ELS*/", BEAT_ELS)


# Text blocks at one moment: every text node's line boxes (Range rects), grouped by the nearest
# non-inline ancestor — so the runtime's word spans and lines-mask wrappers (inline spans) and a
# gradient unit (inline-block) belong to the sentence they split, never to a block of their own.
# Invisible text (effective opacity < 0.05, visibility hidden) is left out; a clip-path inset on
# the block or an ancestor (a wipe in progress) trims the rects to what is actually shown.
TEXT_BOXES_JS = r"""
() => {
  const root = document.getElementById('slide'); if (!root) return {};
  const pathOf = el => { const p = []; for (let e = el; e && e !== root; e = e.parentElement) p.unshift([...e.parentElement.children].indexOf(e) + 1); return p.join('.'); };
  const blockOf = el => {
    for (let e = el; e && e !== root; e = e.parentElement) {
      if (e.ownerSVGElement || e.tagName.toLowerCase() === 'svg') { if (e.tagName.toLowerCase() === 'text') return e; continue; }
      if (!/^(inline|inline-block|inline-flex|contents)$/.test(getComputedStyle(e).display)) return e;
    }
    return root;
  };
  const insetOf = (e) => {   // clip-path: inset(t r b l) in % or px → a screen rect (on the transformed box)
    const cp = getComputedStyle(e).clipPath; if (!cp || cp === 'none' || !cp.startsWith('inset(')) return null;
    const v = cp.slice(6, cp.indexOf(')')).trim().split(/\s+/).slice(0, 4); while (v.length < 4) v.push(v[v.length === 3 ? 1 : 0]);
    const r = e.getBoundingClientRect(), val = (s, len) => s.endsWith('%') ? parseFloat(s) / 100 * len : parseFloat(s) || 0;
    return [r.left + val(v[3], r.width), r.top + val(v[0], r.height), r.right - val(v[1], r.width), r.bottom - val(v[2], r.height)];
  };
  const out = {};
  const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  const vis = new Map();
  const seen = el => {   // [effective opacity, clip rects] for an element, memoised per call
    if (vis.has(el)) return vis.get(el);
    let o = 1, clips = [], hidden = false;
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.visibility === 'hidden' || cs.display === 'none') hidden = true;
      o *= parseFloat(cs.opacity); const fo = /opacity\(([\d.]+)\)/.exec(cs.filter || ''); if (fo) o *= parseFloat(fo[1]);
      const c = insetOf(e); if (c) clips.push(c);
    }
    const v = [hidden ? 0 : o, clips]; vis.set(el, v); return v;
  };
  while (tw.nextNode()) {
    const tn = tw.currentNode, txt = tn.textContent.trim();
    if (!txt || /^(script|style)$/i.test(tn.parentNode.tagName)) continue;
    const host = tn.parentElement; const [o, clips] = seen(host);
    if (o < 0.05) continue;
    const rg = document.createRange(); rg.selectNodeContents(tn);
    let rects = [...rg.getClientRects()].map(r => [r.left, r.top, r.right, r.bottom]);
    for (const c of clips) rects = rects.map(r => [Math.max(r[0], c[0]), Math.max(r[1], c[1]), Math.min(r[2], c[2]), Math.min(r[3], c[3])]);
    rects = rects.filter(r => r[2] - r[0] > 1 && r[3] - r[1] > 1);
    if (!rects.length) continue;
    const b = blockOf(host), k = pathOf(b);
    if (!out[k]) out[k] = {t: '', r: [], o: 0};
    out[k].o = Math.max(out[k].o, o);
    out[k].t = (out[k].t + ' ' + txt).trim().slice(0, 40); out[k].r.push(...rects.map(r => r.map(x => Math.round(x * 10) / 10)));
  }
  return out;
}
"""

TARGETS_JS = _with_els(r"""
() => {
  const m = window.__imprimaturMotion; if (!m || !m.spec) return {error: 'no runtime'};
/*BEAT_ELS*/
  const out = []; const seen = new Set(); const outEls = [];
  const add = (beat, el, k) => {
    if (!el || seen.has(el)) return; seen.add(el); outEls.push(el);
    const r = el.getBoundingClientRect();
    out.push({id: beat.id + (k === null ? '' : '#' + (k + 1)), role: beat.role, effect: beat.effect, at: beat.at, dur: beat.dur, stagger: beat.stagger || 0, n: beat.n || 1,
              text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40), tag: el.tagName.toLowerCase(),
              x: r.left, y: r.top, w: r.width, h: r.height, draws: beat.effect === 'draw',
              arrow: beat.effect === 'draw' && !!(el.closest('[marker-end]') || el.getAttribute('marker-end'))}); };
  (m.spec.beats || []).forEach(b => {
    const els = elsOf(b.sel, b._els);
    els.forEach((el, k) => add(b, el, els.length > 1 ? k : null));
    (b.onVisit || []).forEach((v, k) => { if (!v) return; const vs = elsOf(v, (b._visits || [])[k]); vs.forEach((el, j) => add({id: b.id + '.visit' + (k + 1), role: 'visit', effect: b.visitEffect || 'fade', at: b.at, dur: b.dur}, el, vs.length > 1 ? j : null)); });
  });
  // everything with ink that is not chrome: a leaf no beat covers sits on stage from frame one
  const never = new Set();
  (m.spec.never || []).forEach(s => { try { document.querySelectorAll(s).forEach(e => { never.add(e); e.querySelectorAll('*').forEach(d => never.add(d)); }); } catch (e) {} });
  const leaves = [];
  document.querySelectorAll('#slide *').forEach(e => {
    if (never.has(e)) return;
    const t = e.tagName.toLowerCase();
    const shape = e.ownerSVGElement && /^(rect|circle|ellipse|path|line|polyline|polygon|text|image)$/.test(t)
      && !(t !== 'text' && t !== 'image' && getComputedStyle(e).fill === 'none' && getComputedStyle(e).stroke === 'none');   // (a route drawn for a traveller to follow: no ink)
    const ink = shape || t === 'img' || (!e.ownerSVGElement && Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim().length > 1))
      || (!e.ownerSVGElement && !e.children.length && /^(div|span)$/.test(t) && (getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)' || getComputedStyle(e).borderTopWidth !== '0px'));
    if (!ink) return;
    const r = e.getBoundingClientRect();
    if (r.width < 6 || r.height < 6 || r.bottom > 980 || r.width * r.height > 0.5 * 1920 * 1080 || r.right <= 0 || r.left >= 1920) return;
    if (e.closest('defs, marker, clipPath, mask')) return;
    if (outEls.some(te => te === e || te.contains(e))) return;   // inside an animated element: it rides with it
    leaves.push({tag: t, x: r.left, y: r.top, w: r.width, h: r.height, text: (e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 30)});
  });
  const inside = (o, l) => l.x >= o.x - 8 && l.y >= o.y - 8 && l.x + l.w <= o.x + o.w + 8 && l.y + l.h <= o.y + o.h + 8;   // a title may overhang its card by a few px
  const orphans = leaves.filter(l => !out.some(o => inside(o, l)));
  // a travel that moves an element of the slide (`token`): while it runs, what it moves and what it
  // passes over change because of it — the window it runs in and the zone it can cover
  const tokens = [];
  (m.spec.beats || []).forEach(b => {
    if (b.effect !== 'travel' || !b.token) return;
    const tok = b._tok || elsOf(b.token)[0]; if (!tok) return;
    const tr = tok.getBoundingClientRect(), wps = (b._wps || (b.waypoints || []).map(w => elsOf(w)[0])).filter(Boolean), hw = tr.width / 2, hh = tr.height / 2;
    const boxes = [tr].concat(wps.map(w => w.getBoundingClientRect())).concat((b.along ? elsOf(b.along) : []).map(w => w.getBoundingClientRect()))
      .concat(b.start && elsOf(b.start)[0] ? [elsOf(b.start)[0].getBoundingClientRect()] : []);
    const leg = Math.max(0.25, +b.leg || 0.55), dwell = Math.max(0, +b.dwell || 0.3);
    // walls: every other target it may not drive through — not a stop, not what the scene marks `passable`,
    // not the element itself, not what holds it or a stop (a panel, the diagram)
    const alongEls = b.along ? elsOf(b.along) : [], startEl = b.start ? elsOf(b.start)[0] : null;
    const stops = wps.concat(alongEls).concat(startEl ? [startEl] : []), pass = b.passable ? elsOf(b.passable) : [];
    const R = el => el.getBoundingClientRect(), holds = (o, q) => o.left <= q.left + 1 && o.top <= q.top + 1 && o.right >= q.right - 1 && o.bottom >= q.bottom - 1;
    const related = (a, c) => a === c || a.contains(c) || c.contains(a);
    const walls = out.map((o, i) => ({o, el: outEls[i]})).filter(({el}) => el && !related(el, tok) && !stops.some(x => related(x, el)) && !pass.some(x => related(x, el))
        && !holds(R(el), tr) && !stops.concat(pass).some(x => holds(R(el), R(x))))
      .map(({o}) => ({id: o.id, text: o.text, x: o.x, y: o.y, w: o.w, h: o.h}));
    const runs = Math.max(wps.length, alongEls.length, 1);
    tokens.push({id: b.id, at: +b.at || 0, end: (+b.at || 0) + runs * (leg * 1.6 + dwell) + leg + 0.1 + (b.straight || alongEls.length ? 4 : 0),
                 x: Math.min(...boxes.map(r => r.left)) - hw, y: Math.min(...boxes.map(r => r.top)) - hh,
                 x2: Math.max(...boxes.map(r => r.right)) + hw, y2: Math.max(...boxes.map(r => r.bottom)) + hh, walls});
  });
  return {targets: out, duration: m.tl ? m.tl.duration() : null, file: m.spec.file, orphans, tokens};
}
""")


# Where each `token` travel's element is right now (screen px): the wall check samples it every frame.
TOKEN_RECTS_JS = r"""
() => { const m = window.__imprimaturMotion; if (!m || !m.spec) return {};
  const out = {};
  (m.spec.beats || []).forEach(b => { if (b.effect === 'travel' && b.token && b._tok) { const r = b._tok.getBoundingClientRect(); out[b.id] = {x: r.left, y: r.top, w: r.width, h: r.height}; } });
  return out; }
"""


# At t = 0: is each target actually hidden (opacity up the chain, or clipped away)? A target that
# is hidden at 0 and whose box never differs from rest has no ink of its own (an empty spacer, a
# container whose children are all targets themselves): it is not "visible from frame 0".
HIDDEN0_JS = _with_els(r"""
() => {
  const m = window.__imprimaturMotion; if (!m || !m.spec) return {};
/*BEAT_ELS*/
  const out = {};
  const hidden = el => { let o = 1;
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e); if (e.id !== 'slide' && cs.visibility === 'hidden') return true;
      o *= parseFloat(cs.opacity);
      const cp = cs.clipPath || ''; const mm = /^inset\(([-\d.]+)% ([-\d.]+)% ([-\d.]+)% ([-\d.]+)%/.exec(cp);
      if (mm && mm.slice(1).some(v => parseFloat(v) >= 99)) return true;      // a wipe that has not opened: the box itself is cut away
    }
    return o < 0.05; };
  (m.spec.beats || []).forEach(b => {
    const els = elsOf(b.sel, b._els);
    els.forEach((el, k) => { if (el) out[b.id + (els.length > 1 ? '#' + (k + 1) : '')] = hidden(el); });
  });
  return out;
}
""")


# The parts of every marked chart at one moment (choreograph's chart-* beats): opacity down the
# ancestor chain, the ink laid down so far, and the box. Ink is a <rect>'s area, a stroke's
# revealed length (the inline dash array the runtime writes while it draws — every dash but the
# closing gap; without one, the ink of the computed pattern along the path), 1 for anything else.
CHART_STATE_JS = _with_els(r"""
() => {
  const m = window.__imprimaturMotion; if (!m || !m.spec) return [];
/*BEAT_ELS*/
  const strokeInk = el => { let len = 0; try { len = el.getTotalLength(); } catch (e) { return 1; }
    const cs = getComputedStyle(el), raw = cs.strokeDasharray;
    if (!raw || raw === 'none' || raw.indexOf('%') >= 0) return len || 1;
    let pat = raw.split(/[\s,]+/).map(parseFloat); if (!pat.length || pat.some(v => isNaN(v) || v < 0)) return len || 1;
    if (pat.length % 2) pat = pat.concat(pat);
    const period = pat.reduce((a, b) => a + b, 0); if (!(period > 0)) return len || 1;
    const off = parseFloat(cs.strokeDashoffset) || 0; let ink = 0, n = 0;
    for (let p = Math.floor(off / period) * period; p - off < len && n < 5000; p += period) { let q = p;
      for (let i = 0; i < pat.length; i += 2, n++) { const a = q - off, b = a + pat[i]; if (b > 0 && a < len) ink += Math.min(len, b) - Math.max(0, a); q += pat[i] + pat[i + 1]; } }
    return ink; };
  const out = [];
  (m.spec.beats || []).forEach(b => {
    if (!/^chart-/.test(b.role || '')) return;
    const sels = elsOf(b.sel, b._els);
    sels.forEach((el, k) => {
      if (!el) return;
      let o = 1; for (let e = el; e && e.id !== 'slide'; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.display === 'none') o = 0; o *= parseFloat(cs.opacity); }
      const tag = el.tagName.toLowerCase(), r = el.getBoundingClientRect(); let ink = 1, fixed = true;
      const g = Array.isArray(b.geo) ? b.geo[k] : b.geo;
      if (b.effect === 'grow-bar' && tag === 'path' && el.getBBox) { const bb = el.getBBox(); ink = bb.width * bb.height; fixed = false; }   // a drawn bar: its rebuilt rectangle
      else if (b.effect === 'sweep' && g && g.t === 'sector') {          // a drawn segment: the share of its angle the wedge clip lets through
        fixed = false; ink = 1;
        const cm = /url\(#(imprimatur-sweep-\d+)\)/.exec(el.getAttribute('clip-path') || ''), w = cm && document.getElementById(cm[1]);
        const pts = w && w.firstElementChild ? ((w.firstElementChild.getAttribute('d') || '').match(/-?[\d.]+/g) || []).map(Number) : [];
        if (cm) { let span = 0; for (let i = 4; i + 1 < pts.length; i += 2) { let a = Math.atan2(pts[i + 1] - pts[1], pts[i] - pts[0]) - Math.atan2(pts[i - 1] - pts[1], pts[i - 2] - pts[0]);
            while (a > Math.PI) a -= 2 * Math.PI; while (a <= -Math.PI) a += 2 * Math.PI; span += a; }
          ink = Math.min(1, Math.abs(span) / (Math.abs(g.a1 - g.a0) + 0.12)); } }
      else if (tag === 'rect' && el.width && el.width.baseVal) { ink = el.width.baseVal.value * el.height.baseVal.value; fixed = false; }
      else if (el.getTotalLength && tag !== 'text' && getComputedStyle(el).fill === 'none') { fixed = false;
        if (el.style.strokeDasharray) { const a = el.style.strokeDasharray.split(/[\s,]+/).map(parseFloat); ink = 0; for (let i = 0; i < a.length - 1; i += 2) ink += a[i] || 0; }
        else ink = strokeInk(el); }
      out.push({id: b.id + (sels.length > 1 ? '#' + (k + 1) : ''), role: b.role, effect: b.effect, chart: b.chart || 0, o, ink, fixed, x: r.left, y: r.top,
                tag, text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 24)});
    });
  });
  return out;
}
""")

# Every text element's transform, multiplied down from #slide: [scale x, scale y, rotation°, opacity, text].
# all = true (the resting slide): also every element whose product is not the identity, so a text
# node the runtime wraps later (a word span) is judged against the element it was split out of.
TEXT_SCALE_JS = r"""
(all) => {
  const root = document.getElementById('slide'); if (!root) return {};
  const pathOf = el => { const p = []; for (let e = el; e && e !== root; e = e.parentElement) p.unshift([...e.parentElement.children].filter(c => !c.hasAttribute('data-motion-token')).indexOf(e) + 1); return p.join('.'); };
  const memo = new Map();
  const chain = el => { if (el === root || !el) return [new DOMMatrix(), 1]; if (memo.has(el)) return memo.get(el);
    const [pm, po] = chain(el.parentElement), cs = getComputedStyle(el);
    // the individual transform properties count too (a turn writes `rotate`): translate, rotate, scale, then transform
    let m = pm;
    if (cs.translate && cs.translate !== 'none') { const t = cs.translate.split(' ').map(parseFloat); m = m.translate(t[0] || 0, t[1] || 0); }
    if (cs.rotate && cs.rotate !== 'none') { const deg = parseFloat(cs.rotate.trim().split(/\s+/).pop()); if (deg) m = m.rotate(deg); }
    if (cs.scale && cs.scale !== 'none') { const k = cs.scale.split(' ').map(parseFloat); m = m.scale(k[0], k.length > 1 ? k[1] : k[0]); }
    const v = [(cs.transform && cs.transform !== 'none') ? m.multiply(new DOMMatrix(cs.transform)) : m, po * (cs.visibility === 'hidden' || cs.display === 'none' ? 0 : parseFloat(cs.opacity))];
    memo.set(el, v); return v; };
  const row = (el, text) => { const [m, o] = chain(el); return [Math.hypot(m.a, m.b), Math.hypot(m.c, m.d), Math.atan2(m.b, m.a) * 180 / Math.PI, o, text]; };
  const out = {};
  const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  while (tw.nextNode()) { const tn = tw.currentNode, host = tn.parentElement;
    if (!host || !tn.textContent.trim() || /^(script|style)$/i.test(host.tagName)) continue;
    const k = pathOf(host); if (!out[k]) out[k] = row(host, tn.textContent.trim().slice(0, 30)); }
  if (all) root.querySelectorAll('*').forEach(el => { const r = row(el, ''); if (Math.abs(r[0] - 1) > 1e-4 || Math.abs(r[1] - 1) > 1e-4 || Math.abs(r[2]) > 1e-3) { const k = pathOf(el); if (!out[k]) out[k] = r; } });
  return out;
}
"""


# What the runtime is moving at one moment. rest = true (the resting slide): every element's own
# translate, by path, to judge the samples against. Otherwise: every element whose own translate
# differs from the resting one, a word or line span of a split title with an inline `top` / `left`,
# or an inline clip-path — with the beat target that owns it (the innermost one that contains it)
# and whether an emphasis beat owns it too.
TRAVEL_JS = _with_els(r"""
(rest) => {
  const root = document.getElementById('slide'); if (!root) return {};
  const pathOf = el => { const p = []; for (let e = el; e && e !== root; e = e.parentElement) p.unshift([...e.parentElement.children].filter(c => !c.hasAttribute('data-motion-token')).indexOf(e) + 1); return p.join('.'); };
  const ef = el => { const tf = getComputedStyle(el).transform; if (!tf || tf === 'none') return null; const mm = new DOMMatrix(tf); return [mm.e, mm.f]; };
  const out = {};
  if (rest === true) { root.querySelectorAll('*').forEach(el => { const v = ef(el); if (v) out[pathOf(el)] = v; }); return out; }
  const m = window.__imprimaturMotion; if (!m || !m.spec) return {};
/*BEAT_ELS*/
  const owners = [], seen = new Set(), focal = [];
  // each beat's elements as the runtime resolved them (elsOf): a director scene's moving shapes
  // found again by selector, after its travel token went in, would read as owned by nobody
  (m.spec.beats || []).forEach(b => { const sels = elsOf(b.sel, b._els);
    sels.forEach((el, k) => {
      if (!el) return; if (b.role === 'emphasis') focal.push(el);
      if (seen.has(el)) return; seen.add(el); owners.push({el, id: b.id + (sels.length > 1 ? '#' + (k + 1) : ''), role: b.role, effect: b.effect}); }); });
  const ownerOf = el => { let best = null; for (const o of owners) if ((o.el === el || o.el.contains(el)) && (!best || best.el.contains(o.el))) best = o; return best; };
  root.querySelectorAll('*').forEach(el => {
    if (el.hasAttribute('data-motion-token')) return;
    // (the stand-in of an element carried across the cut goes along the line that joins its two
    //  places, whatever the slide's axis: it is not an arrival of this slide, never a second axis)
    if (el.closest('[data-motion-standin]')) return;
    // (an inline top / left counts only on the spans the runtime splits a title into: a layout's own `top: 40px` is not motion)
    const st = el.style || {}, cp = st.clipPath || '', split = el.tagName === 'SPAN' && el.getAttribute('aria-hidden') === 'true' && st.position === 'relative';
    const top = split ? (parseFloat(st.top) || 0) : 0, left = split ? (parseFloat(st.left) || 0) : 0;
    const now = ef(el), k = pathOf(el), was = (rest && rest[k]) || [0, 0];
    const dx = now ? now[0] - was[0] : 0, dy = now ? now[1] - was[1] : 0;
    let clip = null; const mm = /^inset\(([-\d.]+)% ([-\d.]+)% ([-\d.]+)% ([-\d.]+)%/.exec(cp);
    if (mm) clip = mm.slice(1).map(parseFloat);
    if (Math.abs(dx) < 0.01 && Math.abs(dy) < 0.01 && !top && !left && !clip) return;
    const o = ownerOf(el);
    out[k] = {id: o ? o.id : null, role: o ? o.role : null, effect: o ? o.effect : null, dx: dx + left, dy: dy + top, clip,
              focal: focal.some(f => f === el || f.contains(el) || el.contains(f)), tag: el.tagName.toLowerCase(),
              text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 24)};
  });
  return out;
}
""")


def travel_directions(series, times, emph_at=None):
    """(per-direction {dir: [labels]}, axis) from TRAVEL_JS at every sample. An element's direction
    is where it comes from — up (from below), down (from above), left, right — read at its largest
    offset from rest; a clip that is at least half closed on one side names the edge that travels.
    axis: "y/up" …, "mixed", or None when nothing travels."""
    best = {}       # path → {"x": (|dx|, sign), "y": (|dy|, sign), "clips": set, "row": …}
    for snap, t in zip(series, times):
        for k, r in (snap or {}).items():
            if r.get("role") in AXIS_EXEMPT:
                continue
            if r.get("focal") and emph_at is not None and isinstance(t, (int, float)) and t >= emph_at - 1e-6:
                continue        # the point is being made on a landed element: not an arrival
            b = best.setdefault(k, {"x": (0.0, 0), "y": (0.0, 0), "clips": set(), "row": r})
            if abs(r["dx"]) > b["x"][0]:
                b["x"] = (abs(r["dx"]), 1 if r["dx"] > 0 else -1)
            if abs(r["dy"]) > b["y"][0]:
                b["y"] = (abs(r["dy"]), 1 if r["dy"] > 0 else -1)
            c = r.get("clip")
            if c:
                for side, name in ((0, "up"), (1, "left"), (2, "down"), (3, "right")):   # the inset still closed → the edge travels away from it
                    if c[side] >= CLIP_SHUT:
                        b["clips"].add(name)
    out = {}
    for k, b in sorted(best.items()):
        dirs = set(b["clips"])
        if b["x"][0] >= TRAVEL_PX:
            dirs.add("right" if b["x"][1] > 0 else "left")
        if b["y"][0] >= TRAVEL_PX:
            dirs.add("up" if b["y"][1] > 0 else "down")
        r = b["row"]
        label = f"{r.get('id') or '<' + r.get('tag', '?') + '>'} {r.get('role') or '-'}:{r.get('effect') or '-'}" + (f" “{r['text']}”" if r.get("text") else "")
        for d in dirs:
            out.setdefault(d, []).append(label)
    if not out:
        return out, None
    return out, (f"{'y' if next(iter(out)) in ('up', 'down') else 'x'}/{next(iter(out))}" if len(out) == 1 else "mixed")


def chart_order(rest, series, times):
    """(per-chart report, findings) from CHART_STATE_JS on the resting slide and at every sample.
    The definitions are the docstring's: progress = opacity share × ink share; showing above 2 %,
    landed from the first sample at which it stays at 98 % or more."""
    if not rest:
        return [], []
    ref = {r["id"]: r for r in rest}
    shown, landed = {}, {}
    for i, states in enumerate(series):
        for st in states or []:
            r = ref.get(st["id"])
            if not r:
                continue
            o = min(1.0, st["o"] / r["o"]) if r["o"] > 0 else 1.0
            k = min(1.0, st["ink"] / r["ink"]) if r["ink"] > 0 else 1.0
            p = max(0.0, o) * max(0.0, k)
            in_place = (not st.get("fixed")) or (abs(st["x"] - r["x"]) <= 0.5 and abs(st["y"] - r["y"]) <= 0.5)
            if p > CHART_SHOWN:
                shown.setdefault(st["id"], times[i])
            if p >= CHART_LANDED and in_place:
                landed.setdefault(st["id"], times[i])
            else:
                landed.pop(st["id"], None)
    report, findings = [], []
    for ci in sorted({r["chart"] for r in rest}):
        parts = {role: [r for r in rest if r["chart"] == ci and r["role"] == role] for role in ("chart-frame", "chart-mark", "chart-label", "chart-note")}
        first = lambda rs: min((shown[r["id"]] for r in rs if r["id"] in shown), default=None)
        last = lambda rs: (max(landed[r["id"]] for r in rs) if rs and all(r["id"] in landed for r in rs) else ("never" if rs else None))
        row = {"chart": ci + 1, "parts": {k.replace("chart-", ""): len(v) for k, v in parts.items()},
               "frame_landed_at": last(parts["chart-frame"]),
               "marks_shown_at": first(parts["chart-mark"]), "marks_landed_at": last(parts["chart-mark"]),
               "labels_shown_at": first(parts["chart-label"]), "labels_landed_at": last(parts["chart-label"]),
               "annotation_shown_at": first(parts["chart-note"]), "annotation_landed_at": last(parts["chart-note"])}
        every = [r for rs in parts.values() for r in rs]
        row["complete_at"] = last(every)
        report.append(row)
        name = lambda r: f"{r['id']} {r['role']}:{r['effect']} <{r['tag']}>" + (f" “{r['text']}”" if r["text"] else "")
        fl = row["frame_landed_at"]
        if parts["chart-frame"]:
            early = sorted((shown[r["id"]], name(r)) for r in parts["chart-mark"] + parts["chart-label"]
                           if r["id"] in shown and (fl == "never" or shown[r["id"]] < fl - 1e-6))
            if early:
                findings.append({"kind": "MARKS BEFORE THEIR FRAME", "el": early[0][1], "t": early[0][0],
                                 "detail": f"chart {ci + 1}: {len(early)} mark(s) or label(s) showing from {early[0][0]} s; the frame "
                                           f"({len(parts['chart-frame'])} part(s): axes, gridlines, axis labels) "
                                           + ("never lands during the build" if fl == "never" else f"lands at {fl} s")
                                           + " — a chart arrives frame first, then its marks"})
        data = parts["chart-mark"] + parts["chart-label"]
        dl = last(data)
        if data and parts["chart-note"]:
            early = sorted((shown[r["id"]], name(r)) for r in parts["chart-note"] if r["id"] in shown and (dl == "never" or shown[r["id"]] < dl - 1e-6))
            if early:
                findings.append({"kind": "ANNOTATION BEFORE ITS MARKS", "el": early[0][1], "t": early[0][0],
                                 "detail": f"chart {ci + 1}: the annotation is showing from {early[0][0]} s; the marks "
                                           + ("never land during the build" if dl == "never" else f"land at {dl} s") + " — the annotation comes last"})
    return report, findings


def text_scaling(rest, series, times):
    """[{el, t, scale, rotation}]: each visible text element, the first sample at which its
    transform (multiplied down from #slide) differs from its resting one in scale or rotation.
    An element that does not exist at rest (a word span) is judged against the nearest ancestor
    that does."""
    def ref(k):
        while k and k not in rest:
            k = k.rpartition(".")[0]
        return rest.get(k) or [1.0, 1.0, 0.0, 1.0, ""]
    out, seen = [], set()
    for i, hosts in enumerate(series):
        for k, v in (hosts or {}).items():
            if k in seen or v[3] < 0.05:
                continue
            r = ref(k)
            sx, sy = v[0] / (r[0] or 1.0), v[1] / (r[1] or 1.0)
            rot = (v[2] - r[2] + 180.0) % 360.0 - 180.0
            if abs(sx - 1) > SCALE_TOL or abs(sy - 1) > SCALE_TOL or abs(rot) > ROTATE_TOL:
                seen.add(k)
                out.append({"el": f"“{v[4]}”", "path": k, "t": times[i], "scale": [round(sx, 3), round(sy, 3)], "rotation": round(rot, 2)})
    return out


def mae(a, b):
    from PIL import ImageChops, ImageStat
    if a.size != b.size:
        return 255.0
    st = ImageStat.Stat(ImageChops.difference(a, b))
    return sum(st.mean) / 3.0


def crop(im, t, inner=()):
    x0, y0 = max(0, int(t["x"]) - 1), max(0, int(t["y"]) - 1)
    x1, y1 = min(im.width, int(t["x"] + t["w"]) + 1), min(im.height, int(t["y"] + t["h"]) + 1)   # 1 px: a neighbour rising into a wider margin read as motion
    c = im.crop((x0, y0, x1, y1))
    if inner:
        from PIL import ImageDraw
        dr = ImageDraw.Draw(c)
        for o in inner:
            dr.rectangle((int(o["x"]) - x0 - 1, int(o["y"]) - y0 - 1, int(o["x"] + o["w"]) - x0 + 1, int(o["y"] + o["h"]) - y0 + 1), fill=(0, 0, 0))
    return c


def _related(a, b):
    """True when one block path contains the other (a div's own text and its child's)."""
    return a == b or a.startswith(b + ".") or b.startswith(a + ".") or not a or not b


def _hit(r, s, strict=True):
    iw = min(r[2], s[2]) - max(r[0], s[0])
    ih = min(r[3], s[3]) - max(r[1], s[1])
    if not strict:
        return iw > 0 and ih > 0
    if iw < OVERLAP_MIN_PX or ih < OVERLAP_MIN_PX:
        return False
    small = min((r[2] - r[0]) * (r[3] - r[1]), (s[2] - s[0]) * (s[3] - s[1]))
    return iw * ih >= OVERLAP_SHARE * max(1.0, small)


def overlap_pairs(blocks, strict=True):
    """{(pathA, pathB): area} for text blocks whose line boxes intersect."""
    keys = sorted(blocks)
    out = {}
    for i, a in enumerate(keys):
        ra = blocks[a]["r"]
        for b in keys[i + 1:]:
            if _related(a, b):
                continue
            best = 0.0
            for r in ra:
                for s in blocks[b]["r"]:
                    if _hit(r, s, strict):
                        best = max(best, (min(r[2], s[2]) - max(r[0], s[0])) * (min(r[3], s[3]) - max(r[1], s[1])))
            if best:
                out[(a, b)] = best
    return out


def text_overlaps(rest_blocks, series, times):
    """Findings: pairs intersecting at ≥ 2 consecutive samples that do not intersect at rest."""
    at_rest = set(overlap_pairs(rest_blocks, strict=False))
    runs, cur = {}, {}
    for i, blocks in enumerate(series):
        hits = overlap_pairs(blocks) if blocks else {}
        for pair, area in hits.items():
            if pair in at_rest:
                continue
            c = cur.get(pair)
            if c and c["last"] == i - 1:
                c.update(last=i, n=c["n"] + 1, peak=max(c["peak"], area))
            else:
                if c and c["n"] >= 2:
                    runs.setdefault(pair, []).append(c)
                rr = blocks[pair[0]]["r"] + blocks[pair[1]]["r"]
                cur[pair] = {"first": i, "last": i, "n": 1, "peak": area,
                             "ta": blocks[pair[0]]["t"], "tb": blocks[pair[1]]["t"],
                             "box": {"x": min(r[0] for r in rr), "y": min(r[1] for r in rr),
                                     "w": max(r[2] for r in rr) - min(r[0] for r in rr), "h": max(r[3] for r in rr) - min(r[1] for r in rr)}}
    for pair, c in cur.items():
        if c["n"] >= 2:
            runs.setdefault(pair, []).append(c)
    out = []
    for pair, rs in runs.items():
        c = max(rs, key=lambda x: x["n"])
        out.append({"kind": "TEXT OVERLAP", "el": f"“{c['ta'][:30]}” × “{c['tb'][:30]}”", "t": times[c["first"]],
                    "detail": f"{times[c['first']]}–{times[c['last']]} s ({c['n']} samples, peak {int(c['peak'])} px²); apart at rest",
                    "frames": [times[c["first"]], times[c["last"]]], "pair": list(pair), "box": c["box"]})
    return sorted(out, key=lambda f: f["t"])


def _grey_small(im):
    return im.convert("L").resize((480, 270), resample=4)   # BOX: a 4 × 4 average, sub-pixel noise falls out


def change_series(frames, step):
    """Share of the frame that changed between t and t − DEAD_WINDOW, per entrance frame."""
    from PIL import ImageChops
    lag = max(1, int(round(DEAD_WINDOW / step)))
    small = [_grey_small(f) for f in frames]
    out = [None] * len(small)
    for i in range(lag, len(small)):
        diff = ImageChops.difference(small[i], small[i - lag]).point(lambda v: 255 if v > PIX_DELTA else 0)
        out[i] = diff.histogram()[255] / float(480 * 270)
    return out


def dead_stretches(change, times, exempt, dead_max=DEAD_MAX):
    """Stretches inside the build where nothing new appears for longer than dead_max seconds.
    `exempt` = [(t0, t1)] (the hold before the point). A stretch that runs to the end of the
    entrance is the slide at rest, not a gap: only stretches closed by a later change count."""
    vals = sorted(c for c in change if c is not None)
    if not vals:
        return [], 0.0, 0.0
    med = vals[len(vals) // 2]
    floor = max(DEAD_FLOOR, DEAD_REL * med)
    lag_t = DEAD_WINDOW
    runs, start = [], None
    for c, t in zip(change, times):
        if c is None:
            continue
        held = any(a - 1e-6 <= t <= b + lag_t + 1e-6 for a, b in exempt)
        still = c < floor and not held
        if still and start is None:
            start = t - lag_t          # the window that first saw nothing began half a second earlier
        elif not still and start is not None:
            if t - start > dead_max:
                runs.append((round(start, 2), round(t, 2)))
            start = None
    return runs, med, floor


def frame_hashes(im):
    import hashlib
    exact = hashlib.sha256(im.tobytes()).hexdigest()[:16]
    q = im.resize((480, 270), resample=4).point(lambda v: v >> 3)
    return {"exact": exact, "q": hashlib.sha256(q.tobytes()).hexdigest()[:16]}


def hold_windows(spec_beats, emphasis):
    """The deliberate hold before the point: from the moment every other beat has landed to the
    focal beat's start (an emphasis beat, or — corporate/premium — the focal element's own late
    arrival). A director scene's emphasisGap is the same window."""
    def end(b):
        n = int(b.get("n") or 1)
        order = b.get("order")
        spread = (max(order) if order else max(0, n - 1)) * float(b.get("stagger") or 0)
        return float(b.get("at") or 0) + float(b.get("dur") or 0) + spread
    sels = [x for x in ((emphasis or {}).get("sel"), (emphasis or {}).get("via")) if x is not None]   # via: the beat that carries a target inside it
    focal = [b for b in spec_beats if b.get("role") == "emphasis" or b.get("sel") in sels]
    # the hold starts when the last of the beats that land before the point has landed
    return [(max([end(b) for b in spec_beats if b is not f and end(b) <= float(f.get("at") or 0) + 1e-6] or [float(f.get("at") or 0)]),
             float(f.get("at") or 0)) for f in focal]


def contained(outer, inner):
    return (inner is not outer and inner["x"] >= outer["x"] - 1 and inner["y"] >= outer["y"] - 1
            and inner["x"] + inner["w"] <= outer["x"] + outer["w"] + 1 and inner["y"] + inner["h"] <= outer["y"] + outer["h"] + 1
            and inner["w"] * inner["h"] < 0.8 * outer["w"] * outer["h"])


# At a settled step: ink no beat owns (the leaf test of TARGETS_JS), visible, lying inside the box of
# an animated element whose step has not been played yet. `k` = the step on screen (1-based).
# Where every beat target sits on the RESTING slide, by unit id (`b4`, `b3#2`). A block that has not
# arrived yet is measured where it will be, not where its from-state holds it (a rise starts 24 px low:
# a mark near the block's top edge would fall outside the box it belongs to).
REST_BOXES_JS = _with_els(r"""
() => {
  const m = window.__imprimaturMotion; if (!m || !m.spec) return {};
/*BEAT_ELS*/
  const out = {};
  (m.spec.beats || []).forEach(b => { const sels = elsOf(b.sel, b._els);
    sels.forEach((el, i) => {
      if (!el) return; const r = el.getBoundingClientRect(); out[b.id + (sels.length > 1 ? '#' + (i + 1) : '')] = [r.left, r.top, r.width, r.height]; }); });
  return out;
}
""")

AHEAD_JS = _with_els(r"""
(a) => {
  const k = a.k, boxes = a.boxes || {};
  const m = window.__imprimaturMotion; if (!m || !m.spec || !m.units) return [];
/*BEAT_ELS*/
  const targets = [];
  (m.spec.beats || []).forEach(b => { const sels = elsOf(b.sel, b._els);
    sels.forEach((el, i) => {
      if (!el) return; const id = b.id + (sels.length > 1 ? '#' + (i + 1) : ''), u = m.units[id], q = el.getBoundingClientRect(),
        r = boxes[id] ? {left: boxes[id][0], top: boxes[id][1], width: boxes[id][2], height: boxes[id][3]} : q;
      targets.push({el, id, g: u ? u[2] : 0, x: r.left, y: r.top, w: r.width, h: r.height, role: b.role}); }); });
  const never = new Set();
  (m.spec.never || []).forEach(s => { try { document.querySelectorAll(s).forEach(e => { never.add(e); e.querySelectorAll('*').forEach(d => never.add(d)); }); } catch (e) {} });
  const shown = el => { let o = 1; for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
    const cs = getComputedStyle(e); if (cs.visibility === 'hidden' || cs.display === 'none') return 0; o *= parseFloat(cs.opacity); } return o; };
  const out = {};
  document.querySelectorAll('#slide *').forEach(e => {
    if (never.has(e) || e.closest('defs, marker, clipPath, mask')) return;
    const t = e.tagName.toLowerCase();
    const shape = e.ownerSVGElement && /^(rect|circle|ellipse|path|line|polyline|polygon|text|image)$/.test(t);
    const ink = shape || t === 'img' || (!e.ownerSVGElement && Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim().length > 1))
      || (!e.ownerSVGElement && !e.children.length && /^(div|span)$/.test(t) && (getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)' || getComputedStyle(e).borderTopWidth !== '0px'));
    if (!ink) return;
    const r = e.getBoundingClientRect();
    if (r.width < 6 || r.height < 6 || r.bottom > 980 || r.width * r.height > 0.5 * 1920 * 1080) return;
    if (targets.some(x => x.el === e || x.el.contains(e))) return;
    if (shown(e) < 0.05) return;
    const hosts = targets.filter(x => r.left >= x.x - 8 && r.top >= x.y - 8 && r.right <= x.x + x.w + 8 && r.bottom <= x.y + x.h + 8);
    if (!hosts.length) return;
    const h = hosts.reduce((a, b) => a.w * a.h <= b.w * b.h ? a : b);
    if (h.g > k - 1) { const o = out[h.id] = out[h.id] || {host: h.id, role: h.role, step: h.g + 1, n: 0, x: Math.round(r.left), y: Math.round(r.top), tag: t}; o.n += 1; }
  });
  return Object.values(out).slice(0, 8);
}
""")


def _norm(t):
    return " ".join((t or "").split())


def _bbox(rects):
    return [min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)]


def text_in_flight(rest_blocks, blocks):
    """Text blocks on stage at a settled step that are not at rest: [(text, why)]."""
    out = []
    area = lambda rs: sum(max(0.0, x[2] - x[0]) * max(0.0, x[3] - x[1]) for x in rs)
    for k, b in sorted((blocks or {}).items()):
        r = (rest_blocks or {}).get(k)
        if not r:
            out.append((b["t"], "not on the resting slide at all (a node the build added)"))
            continue
        if area(b["r"]) < 0.1 * area(r["r"]):
            continue          # a wipe that has not opened shows a sliver of its line boxes, not text: it has not arrived
        # (word-split spans join with spaces a sentence did not have around its accent spans: compare the letters)
        if _norm(b["t"]).replace(" ", "") != _norm(r["t"]).replace(" ", ""):
            out.append((b["t"], f"reads “{_norm(b['t'])[:28]}”, at rest “{_norm(r['t'])[:28]}”"))
            continue
        if float(b.get("o", 1)) < float(r.get("o", 1)) - STEP_FADE:
            out.append((b["t"], f"opacity {float(b.get('o', 1)):.2f}, at rest {float(r.get('o', 1)):.2f}"))
            continue
        d = max(abs(x - y) for x, y in zip(_bbox(b["r"]), _bbox(r["r"])))
        if d > STEP_BOX_PX:
            out.append((b["t"], f"{d:.0f} px from its resting box"))
    return out


def analyze_steps(page, path, rest, rest_text, paper, title, rest_boxes=None):
    """Open the slide at every settled step and judge each frame as a slide of its own.
    → {"steps", "presses", "step_s", "findings"}; a slide without steps costs nothing but one load less."""
    from PIL import Image
    url = "file://" + os.path.abspath(path)
    page.goto(url + "?step=1", wait_until="networkidle")
    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
    info = page.evaluate("window.__imprimaturMotion.info")
    stages = info.get("stages") or []
    n = len(stages) or 1
    out = {"steps": n, "presses": n, "step_s": [round(st["settle"] - st["start"], 3) for st in stages] if n > 1 else [], "findings": []}
    if n < 2:
        return out
    if n > STEP_MAX:
        out["findings"].append({"kind": "STEP COUNT", "el": "the whole slide", "t": 0.0, "detail": f"{n} steps — a stepped slide has 2 to {STEP_MAX}"})
    span = mae(crop(paper, title), crop(rest, title)) if title and title["w"] >= MIN_PX and title["h"] >= MIN_PX else None
    for k in range(1, n + 1):
        if k > 1:
            page.goto(url + f"?step={k}", wait_until="networkidle")
            page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
        page.wait_for_timeout(60)
        frame = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
        blocks = page.evaluate(TEXT_BOXES_JS)
        at = round(stages[k - 1]["settle"], 3)
        if not title:
            out["findings"].append({"kind": "STEP WITHOUT A TITLE", "el": f"step {k}/{n}", "t": at, "detail": "the slide has no title beat: a settled step has nothing to name it"})
        elif span is not None and span > LAND:
            d = mae(crop(frame, title), crop(rest, title))
            if d > LEGIBLE * span:
                out["findings"].append({"kind": "STEP WITHOUT A TITLE", "el": f"step {k}/{n} “{title['text']}”", "t": at, "box": title,
                                        "detail": f"the title's box is {d:.2f} from rest (paper → rest {span:.2f}; legible within {LEGIBLE * span:.2f})"})
        for text, why in text_in_flight(rest_text, blocks)[:6]:
            out["findings"].append({"kind": "TEXT MID-FLIGHT", "el": f"step {k}/{n} “{text[:30]}”", "t": at, "detail": why})
        for a in page.evaluate(AHEAD_JS, {"k": k, "boxes": rest_boxes or {}}) or []:
            out["findings"].append({"kind": "AHEAD OF ITS STEP", "el": f"step {k}/{n} <{a['tag']}> at {a['x']},{a['y']}", "t": at,
                                    "detail": f"{a['n']} mark(s) no beat owns sit inside {a['host']} ({a['role']}), which arrives at step {a['step']} — on stage before the thing they belong to"})
        if stages[k - 1].get("inflight"):
            out["findings"].append({"kind": "TWEEN ACROSS A PAUSE", "el": f"step {k}/{n}", "t": round(stages[k - 1]["start"], 3),
                                    "detail": f"{stages[k - 1]['inflight']} tween(s) start before the pause that opens this step and end after it"})
    return out


def analyze(page, path, step, trace=False, dead_max=DEAD_MAX, stepped=False):
    from PIL import Image
    url = "file://" + os.path.abspath(path)
    page.goto(url + "?static=1", wait_until="networkidle")
    page.wait_for_timeout(350)
    # a drawn chart whose fingerprint does not match is played as one block: judge the beats the runtime plays
    page.evaluate("(() => { const m = window.__imprimaturMotion; if (m && m.checkCharts) m.checkCharts(); })()")
    rest = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    rest_text = page.evaluate(TEXT_BOXES_JS)
    tg = page.evaluate(TARGETS_JS)          # boxes measured on the RESTING slide (at t = 0 an enter-from sits off-canvas)
    title_box = page.evaluate(TITLE_JS)     # the title beat's box at rest (None: the slide has no title beat)
    rest_boxes = page.evaluate(REST_BOXES_JS)
    rest_chart, rest_scale = page.evaluate(CHART_STATE_JS), page.evaluate(TEXT_SCALE_JS, True)
    rest_tf = page.evaluate(TRAVEL_JS, True)
    if tg.get("error"):
        return {"file": os.path.basename(path), "error": tg["error"], "findings": []}
    page.goto(url + ("?steps=1&t=0" if stepped else "?t=0"), wait_until="networkidle")
    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
    info = page.evaluate("window.__imprimaturMotion.info")
    if info.get("error"):
        return {"file": os.path.basename(path), "error": info["error"], "findings": []}
    stages = (info.get("stages") or []) if stepped else []
    if stepped:
        # the stepped clock: where each element's own tweens sit once the steps are laid end to end
        units = page.evaluate("window.__imprimaturMotion.units") or {}
        for tt in tg["targets"]:
            u = units.get(tt["id"])
            if u:
                tt.update(at=u[0], dur=round(u[1] - u[0], 3), stagger=0, n=1)
    on_canvas = [t for t in tg["targets"] if t["x"] < 1920 and t["y"] < 1080 and t["x"] + t["w"] > 0 and t["y"] + t["h"] > 0]
    targets = [t for t in on_canvas if t["w"] >= MIN_PX and t["h"] >= MIN_PX]
    tokens = tg.get("tokens") or []
    duration = float(page.evaluate("window.__imprimaturMotion.tl.duration()"))
    hidden0 = page.evaluate(HIDDEN0_JS) or {}
    scene = bool(page.evaluate("!!window.__imprimaturMotion.spec.scene"))
    spec = page.evaluate("(() => { const s = window.__imprimaturMotion.spec; return {beats: (s.beats || []).map(b => ({role: b.role, sel: JSON.stringify(b.sel), at: b.at, dur: b.dur, n: b.n, stagger: b.stagger, order: b.order})), emphasis: s.emphasis ? Object.assign({sel: JSON.stringify(s.emphasis.sel)}, s.emphasis.via ? {via: JSON.stringify(s.emphasis.via)} : {}) : null, steps: Array.isArray(s.steps) && s.steps.every(Array.isArray) ? s.steps.length : 0, axis: s.axis || null}; })()")
    times, frames, text_series = [], [], []
    chart_series, scale_series, travel_series = [], [], []
    may_scale = bool(page.evaluate("!!((window.__imprimaturMotion.spec.scale || {}).textScale)"))
    def sample(t):
        page.evaluate("t => { const m = window.__imprimaturMotion; m.tl.pause(); if (m.idle) m.idle.pause(0); m.tl.time(Math.min(t, m.tl.duration()), true); }", t)
        page.wait_for_timeout(25)
        frames.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB")); times.append(round(t, 3))
        text_series.append(page.evaluate(TEXT_BOXES_JS))
        chart_series.append(page.evaluate(CHART_STATE_JS) if rest_chart else None)
        scale_series.append(page.evaluate(TEXT_SCALE_JS, False))
        travel_series.append(page.evaluate(TRAVEL_JS, rest_tf))
        if tokens:
            token_series.append(page.evaluate(TOKEN_RECTS_JS))

    token_series = []
    t = 0.0
    while t <= duration + 1e-6:
        sample(t)
        t += step
    # … and the last moment of the build itself. A tween that ends between the last step and the end
    # of the timeline was never seen at rest before the restore: its element read "LANDS AT THE END —
    # only at the restore" although nothing changed there (a sideways move is still a fraction of a
    # pixel out 40 ms before its end; a vertical one snaps to whole pixels and hid this).
    if times and duration - times[-1] > 1e-3:
        sample(duration)
    # completion: the restore (keepSplits) fires through onComplete; then the full restore (leaving the slide)
    # (the completion also starts the idle timeline — drift on the washes — on the wall clock: left to
    #  run, the frame shot 60 ms later was a different one on every run, and the `rest` hash of every
    #  slide with drift changed from run to run. It is held at its first frame, as during the samples.)
    page.evaluate("() => { const m = window.__imprimaturMotion; m.tl.progress(1); if (m.idle) m.idle.pause(0); }")
    page.wait_for_timeout(60)
    frames.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB")); times.append("complete")
    page.evaluate("() => window.__imprimaturMotion.toEnd()")
    page.wait_for_timeout(60)
    frames.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB")); times.append("left")

    findings, rows = [], []
    for o in (tg.get("orphans") or [])[:8]:
        findings.append({"kind": "NEVER ANIMATED", "el": f"<{o['tag']}> at {int(o['x'])},{int(o['y'])} {int(o['w'])}×{int(o['h'])}" + (f" “{o['text']}”" if o["text"] else ""), "t": 0.0,
                         "detail": "visible from frame 0 — no beat covers it (a marker, a line, an unclassified block)"})
    draws = [tt for tt in targets if tt["draws"] and tt.get("arrow")]   # only an arrowed connector "leads to" a node; an axis line does not
    for tt in targets:
        # every animated element inside this one is masked — a thin one too (a spotlight underline, a rule):
        # it is measured nowhere, but its travel must not make its host read as late
        inner = [o for o in on_canvas if contained(tt, o)]
        ref = crop(rest, tt, inner)
        d = [mae(crop(f, tt, inner), ref) for f in frames]
        n_ent = len(d) - 2                       # entrance frames; d[-2] = complete, d[-1] = left
        landed = next((i for i in range(n_ent) if d[i] < LAND), None)
        label = f"{tt['id']} {tt['role']}:{tt['effect']} <{tt['tag']}> “{tt['text']}”" if tt["text"] else f"{tt['id']} {tt['role']}:{tt['effect']} <{tt['tag']}>"
        row = {"id": tt["id"], "role": tt["role"], "effect": tt["effect"], "text": tt["text"], "planned_at": tt["at"],
               "landed_at": times[landed] if landed is not None else None, "d_complete": round(d[-2], 3), "d_left": round(d[-1], 3)}
        rows.append(row)
        if trace:
            every = max(1, int(round(0.1 / step)))
            print(f"   trace {label[:70]:70s} at={tt['at']} " + " ".join(f"{d[i]:.1f}" for i in range(0, n_ent, every)) + f" | complete {d[-2]:.1f} left {d[-1]:.1f}")
        if landed == 0 and tt["role"] not in ("emphasis",) and d[0] < LAND and hidden0.get(tt["id"]):
            # Hidden at 0, yet its box already equals rest: it has no ink of its own there (an empty
            # spacer, a container whose content is other targets, masked above). It is not "visible
            # from frame 0"; it lands when it shows — the first resting frame from its own start on.
            row["inkless"] = True
            i0 = next((i for i in range(n_ent) if times[i] >= float(tt["at"] or 0) - 1e-6), n_ent - 1)
            landed = next((i for i in range(i0, n_ent) if d[i] < LAND), None)
            row["landed_at"] = times[landed] if landed is not None else None
        elif landed == 0 and tt["role"] not in ("emphasis",) and d[0] < LAND:
            findings.append({"kind": "VISIBLE FROM FRAME 0", "el": label, "t": 0.0})
            continue
        if landed is None:
            if d[-2] < LAND:
                findings.append({"kind": "LANDS AT THE END", "el": label, "t": "complete", "detail": f"only at the restore (min during entrance {min(d[:n_ent]):.2f})"})
            else:
                findings.append({"kind": "NEVER LANDS", "el": label, "t": "left", "detail": f"after restore {d[-2]:.2f}, after leaving {d[-1]:.2f}"})
            continue
        planned_end = float(tt["at"] or 0) + float(tt["dur"] or 0) + float(tt.get("stagger") or 0) * max(0, int(tt.get("n") or 1) - 1)
        # (what a token travel moves, or passes over, is at rest only once the travel is over: from `start`, or turning solid as it lands)
        zones_ = [z for z in tokens if tt["x"] < z["x2"] and tt["x"] + tt["w"] > z["x"] and tt["y"] < z["y2"] and tt["y"] + tt["h"] > z["y"]]
        planned_end = max([planned_end] + [z["end"] for z in zones_])
        if landed >= int(0.9 * n_ent) and tt["role"] != "emphasis" and times[landed] > planned_end + 0.35:
            findings.append({"kind": "LANDS AT THE END", "el": label, "t": times[landed], "detail": f"planned to land by {planned_end:.2f} s; entrance ends at {duration:.2f} s"})
        thr = MOVE * 2 if tt["draws"] else MOVE     # a drawn stroke's box overlaps its sibling rays; a real jump of a line reads far above 4
        # (inside a token travel's zone while it runs, a change is the travel: the element it moves, what it passes over)
        moved_by = [z for z in tokens if tt["x"] < z["x2"] and tt["x"] + tt["w"] > z["x"] and tt["y"] < z["y2"] and tt["y"] + tt["h"] > z["y"]]
        later = [(times[i], round(d[i], 2)) for i in range(landed + 1, n_ent) if d[i] > thr and (d[i - 1] > thr or (i + 1 < n_ent and d[i + 1] > thr))
                 and not any(z["at"] - 1e-6 <= times[i] <= z["end"] for z in moved_by)]
        if later:
            # the largest excursion and its span
            peak = max(later, key=lambda x: x[1])
            findings.append({"kind": "MOVES AFTER LANDING", "el": label, "t": later[0][0], "detail": f"landed {times[landed]} s, then {len(later)} frame(s) differ, peak {peak[1]} at {peak[0]} s", "frames": [later[0][0], peak[0], later[-1][0]]})
        if d[-2] > MOVE and d[n_ent - 1] < LAND:
            findings.append({"kind": "SNAP AT RESTORE", "el": label, "t": "complete", "detail": f"last frame {d[n_ent - 1]:.2f} → after restore {d[-2]:.2f}"})
        # a node that appears before the draw leading to it: the draw whose end sits inside this box
        for dr in draws:
            ex, ey = dr["x"] + dr["w"], dr["y"] + dr["h"] / 2
            inside = tt["x"] - 8 <= ex <= tt["x"] + tt["w"] + 8 and tt["y"] - 8 <= ey <= tt["y"] + tt["h"] + 8
            if inside and not row.get("inkless") and dr["id"] != tt["id"] and not tt["draws"] and tt["tag"] in ("rect", "circle", "g", "text", "div") and times[landed] < dr["at"] + dr["dur"] - 0.05 and tt["role"] in ("scene", "svg-card", "card"):
                findings.append({"kind": "BEFORE ITS CONNECTOR", "el": label, "t": times[landed], "detail": f"{dr['id']} draws until {dr['at'] + dr['dur']:.2f} s"})
    # a token travel through a wall: its element's box on another target's (a vehicle cannot drive through what
    # the slide draws; the scene marks what it may cross `passable`; its stops are where it may go)
    for z in tokens:
        hit = {}
        for i, tm in enumerate(times[:len(token_series)]):
            if not isinstance(tm, (int, float)) or not (z["at"] - 1e-6 <= tm <= z["end"]):
                continue
            r = (token_series[i] or {}).get(z["id"])
            if not r:
                continue
            for w in z.get("walls") or []:
                ox = min(r["x"] + r["w"], w["x"] + w["w"]) - max(r["x"], w["x"])
                oy = min(r["y"] + r["h"], w["y"] + w["h"]) - max(r["y"], w["y"])
                if ox > 3 and oy > 3 and w["id"] not in hit:
                    hit[w["id"]] = (tm, w)
        for wid, (tm, w) in sorted(hit.items(), key=lambda kv: kv[1][0]):
            findings.append({"kind": "TOKEN THROUGH A WALL", "el": f"{z['id']} × {wid}" + (f" “{w['text'][:30]}”" if w.get("text") else ""), "t": tm,
                             "detail": "the travelling element drives over another element of the slide — route it round (straight legs, `via` corners, "
                                       "`along` a lane) or mark it `passable` if it may cross it"})
    # the hook and the counters, as numbers every run reports
    t_rows = [r["landed_at"] for r in rows if r["role"] == "title"]
    title_at = (max(t_rows) if all(isinstance(x, (int, float)) for x in t_rows) else None) if t_rows else None
    c_rows = [r for r in rows if r["effect"] == "count-up"]
    count_done = None
    if c_rows:
        count_done = max(r["landed_at"] for r in c_rows) if all(isinstance(r["landed_at"], (int, float)) for r in c_rows) else "never"
        if stepped and isinstance(count_done, (int, float)):
            # a count belongs to its step: it is over within COUNT_BY of that step starting
            cu = max(c_rows, key=lambda r: r["landed_at"])
            opens = max([st["start"] for st in stages if st["start"] <= float(cu["planned_at"] or 0) + 1e-6] or [0.0])
            count_done = round(count_done - opens, 3)
        if not scene and (count_done == "never" or count_done > COUNT_BY + step + 1e-6):
            late = max(c_rows, key=lambda r: r["landed_at"] if isinstance(r["landed_at"], (int, float)) else 1e9)
            findings.append({"kind": "COUNT RUNS LATE", "el": f"{late['id']} kpi:count-up “{late['text']}”", "t": count_done,
                             "detail": f"digits still changing after {COUNT_BY:.0f} s — a count is over within {COUNT_BY:.0f} s of the slide starting"})
    # pace: a stretch of the build where nothing new reaches the screen
    n_ent = len(frames) - 2
    change = change_series(frames[:n_ent], step)
    holds = hold_windows(spec.get("beats") or [], spec.get("emphasis"))
    dead, med, floor = dead_stretches(change, times[:n_ent], holds, dead_max)
    if stepped:
        dead = []          # between two steps the slide waits for the presenter: stillness there is the point
    for a, b in dead:
        findings.append({"kind": "DEAD STRETCH", "el": "the whole frame", "t": a,
                         "detail": f"{a}–{b} s: {b - a:.1f} s with nothing new on screen (change < {floor * 100:.3f} % of the frame per {DEAD_WINDOW} s; "
                                   f"median {med * 100:.3f} %) — tighten the beat after it, or cut the wait",
                         "frames": [a, b]})
    # readability: two text blocks crossing while they build
    findings += text_overlaps(rest_text, text_series, times[:n_ent])
    # a marked chart: frame, then marks, then the annotation; and no text is ever scaled where it may not be
    charts, chart_f = chart_order(rest_chart, chart_series, times[:n_ent])
    findings += chart_f
    # a chart drawn at run time that is not the one the plan saw arrived as one block (motion.js checkCharts)
    for c in info.get("charts") or []:
        if not c.get("ok"):
            findings.append({"kind": "CHART AS ONE BLOCK", "el": f"chart {int(c.get('chart') or 0) + 1}", "t": 0.0,
                             "detail": f"its fingerprint does not match the plan — {c.get('why')}; it arrived as one block instead of "
                                       "frame, marks, labels. Run choreograph.py again on this slide (or pin the chart library's version)"})
    scaled = text_scaling(rest_scale, scale_series, times[:n_ent])
    if not may_scale:
        findings += [{"kind": "TEXT SCALED", "el": x["el"], "t": x["t"],
                      "detail": f"scale {x['scale'][0]} × {x['scale'][1]}, rotation {x['rotation']}° against the resting slide — here text may translate and fade, nothing else"}
                     for x in scaled[:6]]
    # one axis per slide: where every travelling element comes from
    emph = [float(b.get("at") or 0) for b in spec.get("beats") or [] if b.get("role") == "emphasis"]
    travel, axis = travel_directions(travel_series, times[:n_ent], min(emph) if emph else None)
    if axis == "mixed":
        axes = {("y" if d in ("up", "down") else "x") for d in travel}
        findings.append({"kind": "MIXED DIRECTION", "el": "the whole slide", "t": 0.0,
                         "detail": ("travelling elements use both axes" if len(axes) > 1 else "travelling elements run both ways along one axis") + ": "
                                   + "; ".join(f"{d} ×{len(v)} ({v[0][:44]})" for d, v in sorted(travel.items(), key=lambda kv: -len(kv[1])))
                                   + " — one axis and one direction per slide"})
    pl = spec.get("axis") if isinstance(spec.get("axis"), dict) else None
    mid = min(range(n_ent), key=lambda i: abs(times[i] - duration / 2)) if n_ent else 0
    hashes = {"duration": round(duration, 3), "t0": frame_hashes(frames[0]), "mid": dict(frame_hashes(frames[mid]), t=times[mid]),
              "rest": frame_hashes(frames[-2])}
    # presenter steps: every settled step, opened as the frozen frame it is
    st_res = {"steps": 1, "presses": 1, "step_s": [], "findings": []}
    if int(spec.get("steps") or 0) > 1:
        try:
            st_res = analyze_steps(page, path, rest, rest_text, frames[0], title_box, rest_boxes)
        except Exception as e:      # a runtime older than ?step=k: nothing to judge
            st_res["note"] = str(e)[:120]
    findings += st_res["findings"]
    return {"file": os.path.basename(path), "duration": round(duration, 3), "step": step, "targets": len(targets),
            "title_at": title_at, "count_done_at": count_done, "stepped_clock": bool(stepped),
            "steps": st_res["steps"], "presses": st_res["presses"], "step_s": st_res["step_s"],
            "charts": charts, "charts_drawn": info.get("charts") or [], "text_scaled": len(scaled), "text_hosts": len(rest_scale),
            "axis": axis, "axis_planned": f"{pl.get('axis')}/{pl.get('dir')}" if pl else None, "travel": {d: len(v) for d, v in travel.items()},
            "findings": findings, "rows": rows, "pace": {"median_change": round(med, 5), "floor": round(floor, 5), "holds": holds},
            "hashes": hashes, "_frames": frames, "_times": times, "_targets": targets}


def sheet(result, out_dir):
    """Contact sheet of the frames around each finding (crop of the element, 3 frames), labelled."""
    from PIL import Image, ImageDraw
    fr, times, targets = result["_frames"], result["_times"], {t["id"]: t for t in result["_targets"]}
    tiles = []
    for f in result["findings"]:
        tid = f["el"].split(" ")[0]
        tt = targets.get(tid) or f.get("box")
        if not tt and f["kind"] == "DEAD STRETCH":
            tt = {"x": 0, "y": 0, "w": 1920, "h": 1080}
        if not tt:
            continue
        picks = f.get("frames") or [f["t"]]
        idx = [times.index(p) for p in picks if p in times]
        if not idx:
            continue
        idx = sorted(set([max(0, idx[0] - 1)] + idx))[:4]
        crops = [crop(fr[i], tt) for i in idx]
        crops = [c.resize((c.width // 3, c.height // 3)) if c.width > 960 else c for c in crops]   # a whole-frame finding: a third of the size
        w = sum(c.width for c in crops) + 8 * (len(crops) + 1); h = max(c.height for c in crops) + 36
        tile = Image.new("RGB", (max(w, 600), h), (28, 28, 28)); dr = ImageDraw.Draw(tile)
        dr.text((6, 4), f"{f['kind']} — {f['el'][:90]} — frames {[times[i] for i in idx]}", fill=(240, 240, 240))
        x = 8
        for c in crops:
            tile.paste(c, (x, 30)); x += c.width + 8
        tiles.append(tile)
    if not tiles:
        return None
    W = max(t.width for t in tiles); H = sum(t.height + 6 for t in tiles)
    page = Image.new("RGB", (W, H), (20, 20, 20)); y = 0
    for t in tiles:
        page.paste(t, (0, y)); y += t.height + 6
    p = os.path.join(out_dir, result["file"].replace(".html", ".harness.png"))
    page.save(p)
    return p


# ── the cut between two slides ────────────────────────────────────────────────

STAGES_JS = r"""
() => ['stage-a', 'stage-b'].map(id => { const e = document.getElementById(id), cs = getComputedStyle(e), r = e.getBoundingClientRect();
  return {id, opacity: cs.visibility === 'hidden' ? 0 : parseFloat(cs.opacity), z: parseInt(cs.zIndex) || 0, x: r.left, y: r.top, w: r.width, h: r.height}; })
"""
TITLE_JS = _with_els(r"""
() => { const m = window.__imprimaturMotion; if (!m || !m.spec) return null;
  const b = (m.spec.beats || []).find(x => x.role === 'title'); if (!b) return null;
/*BEAT_ELS*/
  const el = elsOf(b.sel, b._els)[0];
  if (!el) return null; const r = el.getBoundingClientRect();
  return {x: r.left, y: r.top, w: r.width, h: r.height, text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40)}; }
""")


def _chrome(h):
    """The chrome strip's height on a frame h px tall (100 px of a 1080 px slide)."""
    return int(round(CHROME_PX * h / 1080.0))


def ink_share(im, paper):
    """Share of the content area that is ink: pixels whose grey level differs from the paper's
    (the same frame with nothing built) by more than INK_DELTA."""
    from PIL import ImageChops
    box = (0, 0, im.width, im.height - _chrome(im.height))
    hist = ImageChops.difference(im.convert("L").crop(box), paper.convert("L").crop(box)).histogram()
    return sum(hist[INK_DELTA + 1:]) / float(box[2] * box[3])


STAGE_FILTER_JS = ("() => ['stage-a', 'stage-b'].some(id => (getComputedStyle(document.getElementById(id)).filter || 'none') !== 'none')"
                   " || (document.getElementById('leak') && parseFloat(getComputedStyle(document.getElementById('leak')).opacity) > 0.01)")


def paper_frame(size, layers):
    """The two papers composited as the stages are: [(stage, image)] from the bottom up."""
    from PIL import Image
    base = Image.new("RGB", size, (17, 17, 17))
    for st, im in layers:
        op = max(0.0, min(1.0, st["opacity"]))
        if op <= 0.003:
            continue
        x, y = int(round(st["x"])), int(round(st["y"]))
        if abs(st["w"] - im.width) > 2:
            im = im.resize((max(1, int(round(st["w"]))), max(1, int(round(st["h"])))))
        box = (max(0, x), max(0, y), min(size[0], x + im.width), min(size[1], y + im.height))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        piece = im.crop((box[0] - x, box[1] - y, box[2] - x, box[3] - y))
        base.paste(piece if op >= 0.997 else Image.blend(base.crop(box), piece, op), box[:2])
    return base


def _shot(page):
    from PIL import Image
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB")


def slide_facts(page, path):
    """One slide alone: its resting frame, its paper (`?t=0`: nothing built yet) and its title box."""
    url = "file://" + os.path.abspath(path)
    page.goto(url + "?static=1", wait_until="networkidle")
    page.wait_for_timeout(350)
    rest = _shot(page)
    title = page.evaluate(TITLE_JS)
    try:
        scale_rest = page.evaluate(TEXT_SCALE_JS, True)
    except Exception:
        scale_rest = {}
    has = 'id="imprimatur-motion"' in open(path, encoding="utf-8").read()
    paper = rest
    if has:
        page.goto(url + "?t=0", wait_until="networkidle")
        try:
            page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
            page.wait_for_timeout(60)
            paper = _shot(page)
        except Exception:
            pass
    return {"rest": rest, "paper": paper, "title": title, "ink_rest": ink_share(rest, paper), "scale_rest": scale_rest}


def _stage_blocks(frame, st, cover=None):
    """Text blocks of one stage's slide in viewer coordinates, each with its visibility (0–1)."""
    try:
        blocks = frame.evaluate(TEXT_BOXES_JS) or {}
    except Exception:
        return []
    k = st["w"] / float(VIEW[0]) if st["w"] else 1.0
    out = []
    for b in blocks.values():
        rects = [[st["x"] + r[0] * k, st["y"] + r[1] * k, st["x"] + r[2] * k, st["y"] + r[3] * k] for r in b["r"]]
        if min(r[1] for r in rects) >= VIEW[1] - _chrome(VIEW[1]):
            continue                      # the chrome strip (footer line, page number): outside the content area, as for ink
        vis = st["opacity"] * float(b.get("o", 1))
        if cover and cover["opacity"] > 0:
            cx = sum((r[0] + r[2]) / 2 for r in rects) / len(rects); cy = sum((r[1] + r[3]) / 2 for r in rects) / len(rects)
            if cover["x"] <= cx <= cover["x"] + cover["w"] and cover["y"] <= cy <= cover["y"] + cover["h"]:
                vis *= (1 - cover["opacity"])
        out.append({"t": b["t"], "r": rects, "v": vis})
    return out


def ghost_pairs(out_blocks, in_blocks):
    """Pairs of different texts, one per slide, both readable and on top of each other."""
    pairs = []
    for a in out_blocks:
        if a["v"] < GHOST_VIS:
            continue
        for b in in_blocks:
            if b["v"] < GHOST_VIS:
                continue
            if a["t"] == b["t"] and len(a["r"]) == len(b["r"]) and all(abs(x - y) <= 2 for ra, rb in zip(a["r"], b["r"]) for x, y in zip(ra, rb)):
                continue        # the same words in the same place: nothing to see
            if any(_hit(r, s2) for r in a["r"] for s2 in b["r"]):
                pairs.append((a["t"], b["t"]))
    return pairs


LEGACY_MS = {"crossfade": 450, "push": 500, "zoom-through": 550, "zoom-blur": 650, "whip-pan": 420, "light-leak": 700, "push-depth": 560, "none": 0}


class LegacyViewer:
    """A viewer older than the hold / seek hook (engine ≤ 1.8.0), held from outside so a deck
    built before the hook can be measured with the same ruler: the cut is started with the
    viewer's own deckNext(), its stage animations are paused at once and driven through
    currentTime, the viewer's real-time `play` message is swallowed, and the incoming slide's
    timeline is seeked on the schedule that viewer used (`play` at 70 % of the cut). Navigation is
    forward by one slide only."""
    def __init__(self, page, stage_of):
        self.page, self.stage_of = page, stage_of
        self.slides = page.evaluate("window.__DECK.slides")
        self.cur = 0

    def _frame_ready(self, fr):
        try:
            fr.wait_for_function("!window.__imprimaturMotion || !!window.__imprimaturMotion.info || window.__imprimaturMotion.static", timeout=8000)
        except Exception:
            pass

    def _rest_active(self):
        for fr in self.stage_of.values():
            if not fr.url.split("?")[0].endswith("/" + self.slides[self.cur]):
                continue                  # the preloaded next slide stays unbuilt: sending it to its end would un-hide it for good
            try:
                fr.evaluate("() => { const m = window.__imprimaturMotion; if (m && m.tl) m.toEnd(); }")
            except Exception:
                pass

    def rest(self, n):
        while self.cur < n:
            self.page.evaluate("window.deckNext()")
            self.page.wait_for_timeout(1300)
            self.cur += 1
        self.page.wait_for_timeout(400)
        self._rest_active()

    def hold(self, n):
        cfg = self.page.evaluate("window.__DECK")
        to = self.slides[n]
        typ = (cfg.get("transitions") or {}).get(to) or (cfg.get("transition") or {}).get("type") or "crossfade"
        ms = (cfg.get("transition") or {}).get("durationMs") if typ == (cfg.get("transition") or {}).get("type") else None
        ms = int(ms or LEGACY_MS.get(typ, 500))
        for fr in self.stage_of.values():
            self._frame_ready(fr)
        self.page.wait_for_timeout(250)
        ins = next((k for k, fr in self.stage_of.items() if fr.url.split("?")[0].endswith("/" + to)), None)
        if ins is None:
            return None
        # the viewer's own `play` (a real-time timer) must not start the incoming build: this harness owns that clock
        try:
            self.stage_of[ins].evaluate("() => window.addEventListener('message', e => { if (e.data && e.data.type === 'play') e.stopImmediatePropagation(); }, true)")
        except Exception:
            pass
        # start the cut and take its clock away as soon as its stage animations exist
        self.page.evaluate("""async () => { window.deckNext();
            for (let i = 0; i < 60 && !document.getAnimations().some(a => a.effect && a.effect.target && /^stage-|^leak$/.test(a.effect.target.id)); i++) await new Promise(r => setTimeout(r, 10));
            window.__held = document.getAnimations().filter(a => a.effect && a.effect.target && /^stage-|^leak$/.test(a.effect.target.id));
            window.__held.forEach(a => { a.pause(); a.currentTime = 0; }); }""")
        self.page.wait_for_timeout(120)
        outs = [k for k in self.stage_of if k != ins][0]
        self.plan = {"from": self.slides[self.cur], "to": to, "type": typ, "ms": ms, "playAt": int(round(ms * 0.7)), "inStage": ins, "outStage": outs, "legacy": True}
        self.seek(0)
        return self.plan

    def seek(self, ms):
        self.page.evaluate("t => { (window.__held || []).forEach(a => { try { a.currentTime = t; } catch (e) {} }); }", ms)
        fr = self.stage_of.get(self.plan["inStage"])
        if fr:
            try:
                fr.evaluate("t => { const m = window.__imprimaturMotion; if (m && m.tl) m.seek(t); }", max(0.0, ms - self.plan["playAt"]) / 1000.0)
            except Exception:
                pass
        self.page.wait_for_timeout(30)        # (no requestAnimationFrame wait: with every animation paused nothing asks for a frame)

    def release(self):
        self.page.evaluate("() => { (window.__held || []).forEach(a => { try { a.finish(); } catch (e) {} }); window.__held = []; }")
        self.page.wait_for_timeout(250)
        self.cur += 1
        self._rest_active()
        self.page.wait_for_timeout(100)


class HookViewer:
    def __init__(self, page):
        self.page, self.v = page, "window.__imprimaturViewer"
        self.slides = page.evaluate(self.v + ".slides")

    def rest(self, n):
        if self.page.evaluate(self.v + ".current()") != n:
            self.page.evaluate(f"{self.v}.rest({n})")

    def hold(self, n):
        return self.page.evaluate(f"{self.v}.hold({n})")

    def seek(self, ms):
        self.page.evaluate(f"t => {self.v}.seek(t)", ms)

    def release(self):
        self.page.evaluate(f"{self.v}.release()")


# The carried element(s) of one slide at one moment: the original (found by its data-carry mark)
# and its stand-in (data-motion-standin), each with the box it is aligned on — the first line box
# of a text element (a Range rectangle), the border box of anything else — how much of it shows
# (opacity down the ancestor chain) and whether it is hidden.
CARRY_EL_JS = r"""
() => { const root = document.getElementById('slide'); if (!root) return [];
  const pick = el => { if (!el) return null; let n = el, op = 1; const cs0 = getComputedStyle(el);
    while (n && n.nodeType === 1) { op *= parseFloat(getComputedStyle(n).opacity); n = n.parentElement; }
    let r = el.getBoundingClientRect(), text = false; const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); const tn = []; let t;
    while ((t = w.nextNode())) if (t.textContent.trim()) tn.push(t);
    if (tn.length) { const rg = document.createRange(); rg.setStartBefore(tn[0]); rg.setEndAfter(tn[tn.length - 1]);
      const rs = [...rg.getClientRects()].filter(q => q.width > 1 && q.height > 1); if (rs.length) { r = rs[0]; text = true; } }
    const b = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height, op, vis: cs0.visibility !== 'hidden' && cs0.display !== 'none', text,
             words: text ? el.textContent.replace(/\s+/g, ' ').trim().slice(0, 40) : '', bx: b.left, by: b.top, bw: b.width, bh: b.height }; };
  const k = root.getBoundingClientRect().width / (root.offsetWidth || 1920) || 1;
  const ids = new Set([...root.querySelectorAll('[data-carry]')].map(e => e.getAttribute('data-carry')));
  [...root.querySelectorAll('[data-motion-standin]')].forEach(e => { if (e.getAttribute('data-motion-standin')) ids.add(e.getAttribute('data-motion-standin')); });
  return [...ids].map(id => ({ id, k, orig: pick(root.querySelector('[data-carry="' + id + '"]')), clone: pick(root.querySelector('[data-motion-standin="' + id + '"]')) }));
}
"""


def _carried(frame, st):
    """{id: the one of {stand-in, original} that is on show on this stage} in viewer coordinates
    (`k`: screen px per slide px), each with `which` and its opacity through the stage."""
    try:
        els = frame.evaluate(CARRY_EL_JS) or []
    except Exception:
        return {}
    ks = st["w"] / float(VIEW[0]) if st["w"] else 1.0
    out = {}
    for e in els:
        for which in ("clone", "orig"):
            b = e.get(which)
            if b and b["vis"] and b["op"] > 0.02:
                out[e["id"]] = dict(b, which=which, k=(e.get("k") or 1.0) * ks, op=b["op"] * st["opacity"],
                                    x=st["x"] + b["x"] * ks, y=st["y"] + b["y"] * ks, w=b["w"] * ks, h=b["h"] * ks,
                                    bx=st["x"] + b["bx"] * ks, by=st["y"] + b["by"] * ks, bw=b["bw"] * ks, bh=b["bh"] * ks)
                break
    return out


def _box_mae(a, b, box, pad=2):
    """(MAE 0–255, largest difference) of two frames inside a box (viewer px, padded)."""
    from PIL import ImageChops
    x0, y0 = max(0, int(box[0]) - pad), max(0, int(box[1]) - pad)
    x1, y1 = min(a.width, int(box[2] + 0.999) + pad), min(a.height, int(box[3] + 0.999) + pad)
    if x1 <= x0 or y1 <= y0:
        return None, None
    h = ImageChops.difference(a.crop((x0, y0, x1, y1)).convert("L"), b.crop((x0, y0, x1, y1)).convert("L")).histogram()
    n = float(sum(h)) or 1.0
    return round(sum(i * v for i, v in enumerate(h)) / n, 3), max(i for i, v in enumerate(h) if v)


def _union(*bs):
    bs = [b for b in bs if b]
    return [min(b["bx"] for b in bs), min(b["by"] for b in bs), max(b["bx"] + b["bw"] for b in bs), max(b["by"] + b["bh"] for b in bs)]


def carry_report(plan, step, times, frames, tracks, in_blocks, swap, rest_out, rest_in, final):
    """The carried elements of one carry cut, from what analyze_cut sampled. → (rows, findings).

    tracks      per grid sample: {"top": "in" | "out", "in": {id: box}, "out": {id: box}} (_carried)
    in_blocks   per grid sample: the incoming slide's text blocks (_stage_blocks)
    swap        {"before": (frame of the outgoing stage alone 1 ms before the cut ends, its boxes),
                 "after": (frame 1 ms after it, the incoming stage's boxes)}
    Definitions (the spike's, 2026-12):
      box jump          distance (slide px) between the element's box on the stage being left, 1 ms before the
                        cut ends, and on the arriving stage as it ends
      pixels at the swap  MAE inside the element's border box between those two frames: what the
                        dissolve blends between. The first is shot with the arriving stage switched off.
      dissolve step     the largest MAE inside that box between two consecutive samples while the stages dissolve
                        (whatever fades behind the element is in it: a card going, a panel arriving)
      flip              MAE inside the box across the sample at which the stand-in is exchanged for the element
      stand-in          MAE inside the box between the outgoing slide at rest and the frame at the key press
      at rest           first sample from which the box stays within 0.5 px of its last place at full opacity
      over text         longest run of samples with the travelling stand-in on top of a readable text
                        (≥ 25 % contrast) of the arriving slide that is not its own"""
    rows, findings = [], []
    ms = plan["ms"]
    ids = sorted({i for tr in tracks for side in ("in", "out") for i in tr[side]})
    cut = f"{plan['from']} → {plan['to']}"
    for i in ids:
        seen = [(t, (tr[tr["top"]].get(i) or tr["in"].get(i) or tr["out"].get(i))) for t, tr in zip(times, tracks)]
        seen = [(t, v) for t, v in seen if v]
        if not seen:
            continue
        last = seen[-1][1]
        k = last.get("k") or 1.0
        row = {"id": i, "text": bool(last.get("text")), "rest": [round(last["x"], 2), round(last["y"], 2)]}
        b0, b1 = (swap.get("before") or (None, {}))[1].get(i), (swap.get("after") or (None, {}))[1].get(i)
        if b0 and b1:
            row["box_jump_px"] = round(((b1["x"] - b0["x"]) ** 2 + (b1["y"] - b0["y"]) ** 2) ** 0.5 / k, 3)
            row["size_jump_px"] = [round((b1["w"] - b0["w"]) / k, 2), round((b1["h"] - b0["h"]) / k, 2)]
            row["swap_mae"], row["swap_max"] = _box_mae(swap["before"][0], swap["after"][0], _union(b0, b1))
        else:
            row["box_jump_px"] = None
            row["visible_at_swap"] = [bool(b0), bool(b1)]
        # the largest change in the box from one sample to the next while the stages dissolve
        lo = ms - (plan.get("dissolveMs") or 0)
        steps_ = []
        for j in range(1, len(times)):
            if lo - 1 <= times[j] * 1000.0 <= ms + 0.5:          # (up to the end of the cut: after it the traveller has set off)
                va = tracks[j - 1]["out"].get(i) or tracks[j - 1]["in"].get(i)
                vb = tracks[j]["in"].get(i) or tracks[j]["out"].get(i)
                if va and vb:
                    steps_.append(_box_mae(frames[j - 1], frames[j], _union(va, vb))[0])
        row["dissolve_step_mae"] = max([x for x in steps_ if x is not None] or [None], key=lambda x: -1 if x is None else x)
        # the flip: stand-in → element, on the arriving slide
        row["flip_mae"] = None
        for j in range(1, len(times)):
            va, vb = tracks[j - 1]["in"].get(i), tracks[j]["in"].get(i)
            if va and vb and va["which"] == "clone" and vb["which"] == "orig":
                row["flip_mae"], row["flip_at"] = _box_mae(frames[j - 1], frames[j], _union(va, vb))[0], times[j]
                break
        first = tracks[0]["out"].get(i)
        if first and rest_out is not None:
            row["standin_mae"] = _box_mae(rest_out, frames[0], _union(first))[0]
        at = None
        for t, v in reversed(seen):
            if ((v["x"] - last["x"]) ** 2 + (v["y"] - last["y"]) ** 2) ** 0.5 > REST_PX * k or v["op"] < 0.98:
                break
            at = t
        row["at_rest_s"] = at
        row["travel_px"] = round(((last["x"] - seen[0][1]["x"]) ** 2 + (last["y"] - seen[0][1]["y"]) ** 2) ** 0.5 / k, 1)
        gone = [t for t, tr in zip(times, tracks) if not any((tr[sd].get(i) or {}).get("op", 0) >= GHOST_VIS for sd in ("in", "out"))]
        row["not_readable_s"] = round(len(gone) * step, 3)
        # the traveller on top of a text of the arriving slide
        run = best = 0
        hit_at = hit_text = None
        for j, tr in enumerate(tracks):
            v = tr["in"].get(i)
            over = None
            if v and v["which"] == "clone" and tr["top"] == "in" and ((v["x"] - last["x"]) ** 2 + (v["y"] - last["y"]) ** 2) ** 0.5 > REST_PX * k:
                mine = [v["bx"] - 2, v["by"] - 2, v["bx"] + v["bw"] + 2, v["by"] + v["bh"] + 2]
                box = [v["x"], v["y"], v["x"] + v["w"], v["y"] + v["h"]]
                for b in in_blocks[j]:
                    own = all(r[0] >= mine[0] and r[1] >= mine[1] and r[2] <= mine[2] and r[3] <= mine[3] for r in b["r"]) or \
                        (v.get("words") and b["t"] == v["words"][:40] and any(_hit(box, r, strict=False) for r in b["r"]))
                    if b["v"] < GHOST_VIS or own:
                        continue            # not readable yet, or the stand-in's own words (a line box is taller than a tight border box)
                    if any(_hit(box, r) for r in b["r"]):
                        over = b["t"]
                        break
            run = run + 1 if over else 0
            if run > best:
                best, hit_at, hit_text = run, times[j - run + 1], over
        row["over_text_s"] = round(best * step, 3) if best >= 2 else 0.0
        if final is not None and rest_in is not None:
            row["end_mae"] = _box_mae(rest_in, final, [last["bx"], last["by"], last["bx"] + last["bw"], last["by"] + last["bh"]])[0]
        rows.append(row)
        name = f"`{i}` ({cut})"
        if row["box_jump_px"] is None:
            findings.append({"kind": "CARRIED ELEMENT LOST", "el": name, "t": ms / 1000.0,
                             "detail": f"not on show on both stages where they swap (left {bool(b0)}, arriving {bool(b1)}) — a carried element never leaves the screen"})
        else:
            if row["box_jump_px"] >= JUMP_PX:
                findings.append({"kind": "CARRIED ELEMENT JUMPS", "el": name, "t": ms / 1000.0,
                                 "detail": f"its box moves {row['box_jump_px']} px between the stage being left and the one arriving (limit {JUMP_PX} px)"})
            if row["swap_mae"] is not None and row["swap_mae"] >= SWAP_MAE:
                findings.append({"kind": "CARRIED ELEMENT POPS", "el": name, "t": ms / 1000.0,
                                 "detail": f"its pixels differ by MAE {row['swap_mae']} (largest {row['swap_max']} / 255) between the two stages (limit {SWAP_MAE}): "
                                           "the stand-in is not painted where the element was"})
        if row.get("standin_mae") is not None and row["standin_mae"] >= SWAP_MAE:
            findings.append({"kind": "STAND-IN DIFFERS", "el": name, "t": 0.0,
                             "detail": f"the stand-in differs from the element it replaces by MAE {row['standin_mae']} at the key press (limit {SWAP_MAE}) — a style the element takes from an ancestor is lost on the clone"})
        if row["over_text_s"] >= CROSS_S:
            findings.append({"kind": "TRAVELLER OVER TEXT", "el": f"{name} × “{(hit_text or '')[:30]}”", "t": hit_at,
                             "detail": f"{row['over_text_s']} s with the travelling element on top of a readable text of the arriving slide — "
                                       "move one of the two, or do not carry this pair"})
    return rows, findings


def real_arrival(page, viewer, n_from, n_to, rest_img, stage_of, limit_s=10.0):
    """MAE (content area, 0–255) between the screen after a REAL key press — the cut and the slide's
    build played in real time, the screen at rest (unchanged over 300 ms), idle motion paused — and the arriving
    slide rendered alone. None when it cannot be measured (no hook, the viewer did not arrive, the build
    did not complete). A cut held and seeked to its end is rastered at rest by the seek, so the held path
    never shows what a stage left composited mid-cut keeps (measured: 0.000 held, 1.18 played)."""
    if not isinstance(viewer, HookViewer) or rest_img is None:
        return None
    to = viewer.slides[n_to]
    viewer.rest(n_from)
    page.wait_for_timeout(150)
    page.keyboard.press("ArrowRight" if n_to > n_from else "ArrowLeft")
    try:
        page.wait_for_function(f"(() => {{ const s = window.__imprimaturViewer.state(); return s.current === {n_to} && !s.busy; }})()", timeout=limit_s * 1000)
    except Exception:
        return None
    fr = next((f for f in stage_of.values() if f.url.split("?")[0].endswith("/" + to)), None)
    if fr is None:
        return None
    try:
        fr.wait_for_function("(() => { const m = window.__imprimaturMotion; return !m || !m.tl || m.static || m.tl.progress() >= 1; })()", timeout=limit_s * 1000)
    except Exception:
        return None
    # at rest = two shots 300 ms apart are the same picture (a carry arrival hands over after the slide's
    # own timeline says it is done; a residue is stable, a build is not), idle motion paused at its start
    im, prev = None, None
    for _ in range(int(limit_s / 0.3)):
        try:
            fr.evaluate("() => { const m = window.__imprimaturMotion; if (m && m.idle) m.idle.pause(0); }")
        except Exception:
            pass
        page.wait_for_timeout(300)
        im = _shot(page)
        if prev is not None and im.size == prev.size and mae(im, prev) == 0:
            break
        prev = im
    else:
        return None
    if im is None or im.size != rest_img.size:
        return None
    h = im.height - _chrome(im.height)
    return round(mae(im.crop((0, 0, im.width, h)), rest_img.crop((0, 0, im.width, h))), 3)


def analyze_cut(page, facts, deck, n_from, n_to, step, viewer=None, stage_of=None, arrive=True):
    """Hold the viewer's cut n_from → n_to (0-based; n_to < n_from is the cut going back) still and sample it."""
    slides = viewer.slides
    viewer.rest(n_from)
    plan = viewer.hold(n_to)
    if not plan:
        return {"cut": f"{n_from + 1}→{n_to + 1}", "error": "the viewer could not hold this cut", "findings": []}
    fa, fb = facts[slides[n_from]], facts[slides[n_to]]
    judged = min(fa["ink_rest"], fb["ink_rest"]) >= 3 * BLANK_SHARE      # a near-empty slide cannot be told from its paper
    carry = plan.get("carry")
    total = plan["ms"] / 1000.0 + CUT_TAIL
    times, frames, inks, ghosts, tracks, in_blocks, kept = [], [], [], [], [], [], []
    scale_series = {plan["inStage"]: [], plan["outStage"]: []}
    may_scale = True
    try:
        may_scale = bool(stage_of[plan["inStage"]].evaluate("!!(window.__imprimaturMotion && ((window.__imprimaturMotion.spec || {}).scale || {}).textScale)"))
    except Exception:
        pass
    t = 0.0
    while t <= total + 1e-6:
        viewer.seek(t * 1000.0)
        im = _shot(page)
        st = {x["id"]: x for x in page.evaluate(STAGES_JS)}
        s_in, s_out = st[plan["inStage"]], st[plan["outStage"]]
        ob = _stage_blocks(stage_of.get(plan["outStage"]), s_out, cover=s_in) if plan["outStage"] in stage_of else []
        ib = _stage_blocks(stage_of.get(plan["inStage"]), s_in) if plan["inStage"] in stage_of else []
        plain = im
        if page.evaluate(STAGE_FILTER_JS):          # a filtered stage or the leak: measure the ink without them
            tag = page.add_style_tag(content=".stage{filter:none !important} #leak{opacity:0 !important}")
            plain = _shot(page)
            tag.evaluate("e => e.remove()")
        ink = ink_share(plain, paper_frame(im.size, [(s_out, fa["paper"]), (s_in, fb["paper"])]))
        times.append(round(t, 3)); frames.append(im); inks.append(ink); ghosts.append(ghost_pairs(ob, ib))
        for sid, sx in ((plan["inStage"], s_in), (plan["outStage"], s_out)):
            hosts = {}
            if (carry or plan.get("back")) and sx["opacity"] >= 0.02 and sid in stage_of:
                try:
                    hosts = stage_of[sid].evaluate(TEXT_SCALE_JS, False)
                except Exception:
                    hosts = {}
            scale_series[sid].append(hosts)
        if carry:
            tr = {"top": "in" if s_in["opacity"] >= 0.5 else "out", "in": _carried(stage_of[plan["inStage"]], s_in), "out": _carried(stage_of[plan["outStage"]], s_out)}
            tracks.append(tr); in_blocks.append(ib)
            # a carried element is on show: the screen is not empty, however small the element is
            kept.append(any(v["op"] >= 0.9 for sd in ("in", "out") for v in tr[sd].values()))
        else:
            kept.append(False)
        t += step
    swap = {}
    if carry:
        # the frame the stage being left would show alone 1 ms before the cut ends, and the arriving one as the cut ends
        # (the stages have dissolved, the arriving slide's own clock is at 0: nothing of its build is under the element yet)
        ms = plan["ms"]
        viewer.seek(ms - 1.0)
        tag = page.add_style_tag(content=f"#{plan['inStage']}{{opacity:0 !important}}")
        st = {x["id"]: x for x in page.evaluate(STAGES_JS)}
        swap["before"] = (_shot(page), _carried(stage_of[plan["outStage"]], dict(st[plan["outStage"]], opacity=1.0)))
        tag.evaluate("e => e.remove()")
        viewer.seek(float(ms))
        st = {x["id"]: x for x in page.evaluate(STAGES_JS)}
        swap["after"] = (_shot(page), _carried(stage_of[plan["inStage"]], st[plan["inStage"]]))
    viewer.release()
    page.wait_for_timeout(120)
    final = _shot(page)          # the arrived screen: the arrival residue (every cut), the end state (back, carry)
    blank = [i for i, k in enumerate(inks) if k < BLANK_SHARE and not kept[i]] if judged else []
    run, best, g_at, g_pair = 0, 0, None, None
    for i, g in enumerate(ghosts):
        run = run + 1 if g else 0
        if run > best:
            best, g_at, g_pair = run, times[i - run + 1], g[0]
    ghost_s = round(best * step, 3) if best >= 2 else 0.0
    # press-to-title: the incoming title's box, from the paper to the resting slide
    legible = landed = None
    tb = fb["title"]
    if tb and tb["w"] >= MIN_PX and tb["h"] >= MIN_PX:
        ref = crop(fb["rest"], tb)
        span = mae(crop(fb["paper"], tb), ref)
        dist = [mae(crop(f, tb), ref) for f in frames]
        if span > LAND:
            ok = [x <= LEGIBLE * span for x in dist]
            i = len(ok)
            while i > 0 and ok[i - 1]:
                i -= 1
            legible = times[i] if i < len(ok) else None
        ok = [x < LAND for x in dist]
        i = len(ok)
        while i > 0 and ok[i - 1]:
            i -= 1
        landed = times[i] if i < len(ok) else None
    i_min = min(range(len(inks)), key=inks.__getitem__)
    # text scaled or rotated on either stage, against each slide at rest
    scaled, hosts_n = [], 0
    for sid, rest_s in ((plan["inStage"], fb.get("scale_rest") or {}), (plan["outStage"], fa.get("scale_rest") or {})):
        scaled += text_scaling(rest_s, scale_series[sid], times)
        hosts_n += len({k for hs in scale_series[sid] for k in (hs or {})})
    res = {"cut": f"{n_from + 1}→{n_to + 1}", "from": plan["from"], "to": plan["to"], "type": plan["type"], "ms": plan["ms"],
           "play_at_ms": plan["playAt"], "step": step, "judged": judged,
           "ink_before": round(fa["ink_rest"] * 100, 3), "ink_after": round(fb["ink_rest"] * 100, 3),
           "min_ink": round(inks[i_min] * 100, 3), "min_ink_at": times[i_min],
           "near_blank_s": round(len(blank) * step, 3), "near_blank_from": times[blank[0]] if blank else None,
           "double_exposure_s": ghost_s, "double_exposure_pair": list(g_pair) if g_pair and ghost_s else None, "press_to_title_s": legible, "press_to_title_landed_s": landed,
           "title": (tb or {}).get("text"), "findings": [], "_frames": frames, "_times": times}
    if plan.get("back"):
        res["dir"] = "back"
    if carry or plan.get("back"):
        res["text_scaled"], res["text_hosts"], res["samples"] = len(scaled), hosts_n, len(times)
    res["end_mae"] = round(mae(final.crop((0, 0, final.width, final.height - _chrome(final.height))),
                               fb["rest"].crop((0, 0, final.width, final.height - _chrome(final.height)))), 3) if final is not None and final.size == fb["rest"].size else None
    res["arrived_mae"] = real_arrival(page, viewer, n_from, n_to, fb.get("rest"), stage_of) if arrive else None
    worst = max([x for x in (res["end_mae"], res["arrived_mae"]) if x is not None] or [0.0])
    if worst > RESIDUE_MAE:
        res["findings"].append({"kind": "ARRIVAL RESIDUE", "el": f"{plan['from']} → {plan['to']} ({plan['type']}{', back' if plan.get('back') else ''})", "t": "arrived",
                                "detail": f"the arrived screen differs from {plan['to']} rendered alone: MAE {worst} (played {res['arrived_mae']}, held {res['end_mae']}; "
                                          f"over {RESIDUE_MAE}) — the cut left something behind (a stage still rastered as it was mid-cut, a style the cut did not take back)"})
    if blank:
        res["findings"].append({"kind": "NEAR-BLANK CUT", "el": f"{plan['from']} → {plan['to']} ({plan['type']})", "t": times[blank[0]],
                                "detail": f"{res['near_blank_s']} s with under {BLANK_SHARE * 100:.2f} % of the content area in ink "
                                          f"(minimum {res['min_ink']} % at {times[i_min]} s; the slides rest at {res['ink_before']} % and {res['ink_after']} %)"})
    if ghost_s >= GHOST_S:
        res["findings"].append({"kind": "DOUBLE EXPOSURE", "el": f"“{g_pair[0][:30]}” × “{g_pair[1][:30]}”", "t": g_at,
                                "detail": f"{ghost_s} s with both slides' text readable on top of each other ({plan['from']} → {plan['to']}, {plan['type']})"})
    if carry:
        res["carry"] = carry
        res["kept_alone_s"] = round(sum(1 for i, k in enumerate(inks) if k < BLANK_SHARE and kept[i]) * step, 3)
        res["carried"], cf = carry_report(plan, step, times, frames, tracks, in_blocks, swap, fa["rest"], fb["rest"], final)
        res["findings"] += cf
        if not res["carried"]:
            res["findings"].append({"kind": "CARRIED ELEMENT LOST", "el": f"{plan['from']} → {plan['to']}", "t": 0.0,
                                    "detail": "the viewer played the carry cut but no carried element was found on either stage"})
        if not may_scale:
            res["findings"] += [{"kind": "TEXT SCALED", "el": x["el"], "t": x["t"],
                                 "detail": f"scale {x['scale'][0]} × {x['scale'][1]}, rotation {x['rotation']}° against the resting slide, during the cut"} for x in scaled[:6]]
    return res


def cut_sheet(res, out_dir, every=0.1):
    """A filmstrip of one cut (a frame every 100 ms, a quarter of the size), time-stamped."""
    from PIL import Image, ImageDraw
    fr, times = res.get("_frames") or [], res.get("_times") or []
    pick = [i for i, t in enumerate(times) if abs(t / every - round(t / every)) < 1e-6][:14]
    if not pick:
        return None
    w, h = 384, 216
    page = Image.new("RGB", (7 * (w + 6) + 6, ((len(pick) + 6) // 7) * (h + 24) + 6), (24, 24, 24)); d = ImageDraw.Draw(page)
    for k, i in enumerate(pick):
        x, y = 6 + (k % 7) * (w + 6), 6 + (k // 7) * (h + 24)
        page.paste(fr[i].resize((w, h)), (x, y + 18)); d.text((x + 2, y + 2), f"+{times[i]:.2f} s", fill=(230, 230, 230))
    p = os.path.join(out_dir, "cut-" + res["cut"].replace("→", "-") + ".png")
    page.save(p)
    return p


CUT_BUDGET_S = 240     # one cut takes 10–40 s; a viewer that stops answering must not hang the run


class Watchdog:
    """A cut that does not finish is a harness failure, said out loud: a page.evaluate on a viewer
    that never answers has no timeout of its own and would wait for ever."""
    def __init__(self, what):
        import threading
        self.what = what
        self.timer = threading.Timer(CUT_BUDGET_S, self.fire)
        self.timer.daemon = True

    def fire(self):
        sys.stderr.write(f"\nerror: {self.what} did not finish within {CUT_BUDGET_S} s — the viewer stopped answering. "
                         "A deck assembled before the hold / seek hook is held from outside and can stall; "
                         "re-run assemble_deck.py and choreograph.py with this engine and measure again.\n")
        sys.stderr.flush()
        os._exit(3)

    def __enter__(self):
        self.timer.start()
        return self

    def __exit__(self, *a):
        self.timer.cancel()


def _print_cut(r):
    if r.get("error"):
        print(f"== {r['cut']}  [{r['error']}]")
        return
    print(f"== {r['cut']:7s} {r['type']:11s} {r['ms']:4d} ms  play +{r['play_at_ms']} ms  near-blank {r['near_blank_s']:.3f} s"
          f"{'' if r['judged'] else ' (not judged: a slide is nearly empty)'}  min ink {r['min_ink']:.3f} % at {r['min_ink_at']} s"
          f"  double exposure {r['double_exposure_s']:.3f} s  press→title {r['press_to_title_s']} s (landed {r['press_to_title_landed_s']})  arrived MAE {r.get('arrived_mae')} (held {r.get('end_mae')})  {r['to']}")
    for c in r.get("carried") or []:
        print(f"   carried `{c['id']}`: box jump {c.get('box_jump_px')} px · pixels in its box at the swap MAE {c.get('swap_mae')} (max {c.get('swap_max')}) · "
              f"dissolve step {c.get('dissolve_step_mae')} · flip {c.get('flip_mae')} · stand-in {c.get('standin_mae')} · travels {c.get('travel_px')} px · "
              f"at rest {c.get('at_rest_s')} s · over text {c.get('over_text_s')} s · end {c.get('end_mae')}")
    if "text_scaled" in r:
        print(f"   text scaled or rotated: {r['text_scaled']} of {r['text_hosts']} text element(s) over {r['samples']} samples · end state MAE {r.get('end_mae')}"
              + (f" · the kept element alone on stage {r['kept_alone_s']} s" if r.get("carry") else ""))
    for fd in r["findings"]:
        print(f"   {fd['kind']:22s} t={fd['t']:<9} {fd['el']}  — {fd['detail']}")


def run_cuts(deck, rng, step, out_dir, as_json, steps=False, back=True, viewport=None):
    from playwright.sync_api import sync_playwright
    index = os.path.join(deck, "index.html")
    if not os.path.isfile(index):
        sys.exit(f"error: no index.html in {deck} — assemble the deck first")
    results = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=FLAGS)
        if viewport:
            VIEW[0], VIEW[1] = int(viewport[0]), int(viewport[1])
        page = b.new_page(viewport={"width": VIEW[0], "height": VIEW[1]})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        page.goto("file://" + index + ("?steps=1" if steps else ""), wait_until="networkidle")    # ?steps=1: the viewer's presenter-steps toggle, on
        if not page.evaluate("!!(window.__DECK && document.getElementById('stage-a'))"):
            sys.exit("error: this deck has the plain viewer (motion is off) — there is no cut to measure")
        page.add_style_tag(content="#nav{display:none !important}")
        page.wait_for_timeout(500)
        stage_of = {}
        for fr in page.frames:
            if fr is not page.main_frame:
                try:
                    stage_of[fr.frame_element().evaluate("e => e.parentElement.id")] = fr
                except Exception:
                    pass
        hooked = page.evaluate("!!window.__imprimaturViewer")
        viewer = HookViewer(page) if hooked else LegacyViewer(page, stage_of)
        if not hooked and not as_json:
            print("(viewer without the hold / seek hook: held from outside, `play` at 70 % of the cut as that viewer schedules it)")
        slides = viewer.slides
        lo, hi = (rng[0] - 1, rng[1] - 1) if rng else (0, len(slides) - 1)
        lo, hi = max(0, lo), min(len(slides) - 1, hi)
        solo = b.new_page(viewport={"width": VIEW[0], "height": VIEW[1]})
        still_charts(solo)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        facts = {slides[i]: slide_facts(solo, os.path.join(deck, slides[i])) for i in range(lo, hi + 1)}
        solo.close()
        page.wait_for_timeout(600)
        for i in range(lo, hi):
            with Watchdog(f"cut {i + 1}→{i + 2} of {os.path.basename(deck)}"):
                r = analyze_cut(page, facts, deck, i, i + 1, step, viewer=viewer, stage_of=stage_of, arrive=not steps)
            r["sheet"] = cut_sheet(r, out_dir)
            results.append(r)
            if not as_json:
                _print_cut(r)
        # the same cuts going back (the hold / seek hook knows the direction; a viewer without it cannot be walked back)
        if back and hooked:
            if not as_json and hi > lo:
                print("-- going back")
            for i in range(hi, lo, -1):
                with Watchdog(f"cut {i + 1}→{i} of {os.path.basename(deck)}"):
                    r = analyze_cut(page, facts, deck, i, i - 1, step, viewer=viewer, stage_of=stage_of, arrive=not steps)
                r["sheet"] = cut_sheet(r, out_dir)
                results.append(r)
                if not as_json:
                    _print_cut(r)
        b.close()
    total = sum(len(r.get("findings") or []) for r in results)
    if as_json:
        print(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in results], indent=1, ensure_ascii=False))
    else:
        for label, rows in (("", [r for r in results if not r.get("error") and r.get("dir") != "back"]),
                            ("going back, ", [r for r in results if not r.get("error") and r.get("dir") == "back"])):
            if not rows and label:
                continue
            ok = rows
            pt = sorted(r["press_to_title_s"] for r in ok if isinstance(r.get("press_to_title_s"), (int, float)))
            print(f"{label}{len(ok)} cut(s): near-blank on {sum(1 for r in ok if r['near_blank_s'] > 0)}, longest {max([r['near_blank_s'] for r in ok] or [0]):.3f} s; "
                  f"double exposure on {sum(1 for r in ok if r['double_exposure_s'] >= GHOST_S)}; "
                  f"press→title median {pt[len(pt) // 2] if pt else '-'} s, worst {pt[-1] if pt else '-'} s ({len(pt)} with a title beat); "
                  f"{sum(len(r.get('findings') or []) for r in ok) if label else total} finding(s)")
        cs = [(r, c) for r in results for c in r.get("carried") or []]
        if cs:
            jumps = [c["box_jump_px"] for _, c in cs if c.get("box_jump_px") is not None]
            maes = [c["swap_mae"] for _, c in cs if c.get("swap_mae") is not None]
            print(f"carried elements: {len(cs)} over {len({r['cut'] for r, _ in cs})} cut(s) (both directions); largest box jump {max(jumps) if jumps else '-'} px, "
                  f"largest pixel change in the box at the swap MAE {max(maes) if maes else '-'}; text scaled at any sample: "
                  f"{sum(r.get('text_scaled') or 0 for r in results if r.get('carry'))}")
    return 1 if total else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("deck_dir")
    ap.add_argument("slides", nargs="*")
    ap.add_argument("--step", type=float, default=0.05)
    ap.add_argument("--out", default=None, help="Directory for contact sheets (default: <deck>/motion/harness)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--trace", action="store_true", help="Print every element's distance-to-rest series (one value per 100 ms)")
    ap.add_argument("--dead-max", type=float, default=DEAD_MAX, help="Longest stretch inside the build with nothing new on screen (s)")
    ap.add_argument("--baseline", default=None, help="Frame-hash baseline file: written on the first run, compared on every later one")
    ap.add_argument("--baseline-write", action="store_true", help="Re-record the baseline instead of comparing")
    ap.add_argument("--cuts", nargs="?", const="all", default=None, metavar="A-B",
                    help="Measure the viewer's cuts instead of the slides: every forward cut, or slides A to B (1-based)")
    ap.add_argument("--cut-step", type=float, default=0.025, help="Sampling step through a cut (s)")
    ap.add_argument("--no-back", action="store_true", help="With --cuts: the forward cuts only (default: every cut forward, then the same cuts going back)")
    ap.add_argument("--viewport", default=None, metavar="WxH", help="With --cuts: measure at this viewport instead of 1920x1080 (the slide is scaled to it)")
    ap.add_argument("--steps", action="store_true",
                    help="Presenter steps on: analyse the stepped timeline of the stepped slides frame by frame (with --cuts: the viewer's stepping toggle on)")
    args = ap.parse_args()
    deck = os.path.abspath(args.deck_dir)
    if args.cuts:
        rng = None
        if args.cuts != "all":
            a, _, b2 = args.cuts.partition("-")
            rng = (int(a), int(b2 or a) if (b2 or a) else int(a))
        out_c = args.out or os.path.join(deck, "motion", "harness")
        os.makedirs(out_c, exist_ok=True)
        vp = [int(x) for x in args.viewport.lower().split("x")] if args.viewport else None
        return run_cuts(deck, rng, args.cut_step, out_c, args.json, steps=args.steps, back=not args.no_back, viewport=vp)
    files = [os.path.join(deck, s) for s in args.slides] if args.slides else sorted(
        os.path.join(deck, f) for f in os.listdir(deck) if f.endswith(".html") and f[:2].isdigit() and 'id="imprimatur-motion"' in open(os.path.join(deck, f), encoding="utf-8").read())
    if args.steps:
        import choreograph
        def n_steps(f):
            sp = choreograph.read_spec(open(f, encoding="utf-8").read()) or {}
            return len(sp.get("steps") or []) if all(isinstance(x, list) for x in sp.get("steps") or []) else 0
        skipped = [f for f in files if n_steps(f) < 2]
        files = [f for f in files if f not in skipped]
        if not args.json:
            print(f"(--steps: the stepped timeline of {len(files)} stepped slide(s); {len(skipped)} slide(s) without steps play the auto timeline and are not re-measured)")
    out_dir = args.out or os.path.join(deck, "motion", "harness")
    os.makedirs(out_dir, exist_ok=True)
    from playwright.sync_api import sync_playwright
    results, total = [], 0
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=FLAGS)
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        for f in files:
            r = analyze(page, f, args.step, trace=args.trace, dead_max=args.dead_max, stepped=args.steps)
            png = sheet(r, out_dir) if r.get("findings") else None
            r["sheet"] = png
            total += len(r.get("findings") or [])
            results.append(r)
            if not args.json:
                print(f"== {r['file']}  {r.get('duration', 0)} s · {r.get('targets', 0)} elements · axis {r.get('axis') or '-'} · {len(r.get('findings') or [])} finding(s)"
                      + (f" · {r['steps']} steps ({' + '.join(str(x) for x in r['step_s'])} s)" if r.get("steps", 1) > 1 else "") + (f"  [{r['error']}]" if r.get("error") else ""))
                for c in r.get("charts") or []:
                    print(f"   chart {c['chart']}: frame landed {c['frame_landed_at']} s · marks {c['marks_shown_at']}–{c['marks_landed_at']} s · labels landed {c['labels_landed_at']} s"
                          f" · annotation {c['annotation_shown_at']}–{c['annotation_landed_at']} s · complete {c['complete_at']} s · title {r.get('title_at')} s")
                for fd in r.get("findings") or []:
                    print(f"   {fd['kind']:22s} t={fd['t']:<9} {fd['el']}" + (f"  — {fd['detail']}" if fd.get("detail") else ""))
                if png:
                    print(f"   sheet → {png}")
        b.close()
    changed = baseline(args.baseline, results, args.step, rewrite=args.baseline_write, quiet=args.json) if args.baseline else []
    # presenter steps over the run: what the slides cost in key presses with stepping on
    ok_r = [r for r in results if not r.get("error")]
    stepped_r = [r for r in ok_r if r.get("steps", 1) > 1]
    presses = sum(r.get("presses", 1) for r in ok_r)
    per_slide = presses / float(len(ok_r)) if ok_r else 0.0
    over = bool(stepped_r) and not args.steps and not args.slides and per_slide > PRESS_BUDGET + 1e-9
    if over:
        total += 1
    if args.json:
        print(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in results], indent=1, ensure_ascii=False))
    else:
        ta = sorted(r["title_at"] for r in results if isinstance(r.get("title_at"), (int, float)))
        if ta:
            print(f"title readable after 0.5 s on {sum(1 for x in ta if x > 0.5)}/{len(ta)} slide(s) with a title beat (median {ta[len(ta) // 2]} s, latest {ta[-1]} s)")
        cd = [r["count_done_at"] for r in results if r.get("count_done_at") is not None]
        if cd:
            nums = [x for x in cd if isinstance(x, (int, float))]
            print(f"count-ups on {len(cd)} slide(s): latest finishes at {max(nums) if nums else '-'} s"
                  + (f"; {len(cd) - len(nums)} never reach their value under seek" if len(nums) < len(cd) else ""))
        if stepped_r:
            longest = max(x for r in stepped_r for x in r["step_s"])
            print(f"steps: {len(stepped_r)} of {len(ok_r)} slide(s) stepped, {sum(r['steps'] for r in stepped_r)} settled steps judged; "
                  + (f"{presses} key presses with stepping on = {per_slide:.2f} per slide (budget {PRESS_BUDGET}); " if not args.steps else "")
                  + f"longest step {longest} s")
        if over:
            print(f"   PRESS BUDGET           the deck costs {per_slide:.2f} key presses per slide with stepping on — the budget is {PRESS_BUDGET}")
        ch = [c for r in results for c in r.get("charts") or []]
        if ch:
            done = [c["complete_at"] for c in ch if isinstance(c["complete_at"], (int, float))]
            print(f"marked charts: {len(ch)} on {sum(1 for r in results if r.get('charts'))} slide(s); latest complete at {max(done) if done else '-'} s")
        print(f"text scaled or rotated at any sample: {sum(r.get('text_scaled') or 0 for r in results)} of {sum(r.get('text_hosts') or 0 for r in results)} text element(s)")
        ax = axis_summary(ok_r)
        if ax["slides"]:
            print("direction: " + " · ".join(f"{k} ×{v}" for k, v in sorted(ax["counts"].items(), key=lambda kv: -kv[1]))
                  + f" · mixed on {ax['mixed']} slide(s)"
                  + ("" if (args.slides or args.steps) else f" · longest run on one axis and direction {ax['longest']}"      # a run is a fact about the whole deck
                     + (f" (from {ax['at']}; the planner's limit is {AXIS_STREAK})" if ax["longest"] > AXIS_STREAK else "")))
        print(f"{total} finding(s) on {len(results)} slide(s)")
    if not args.slides and not args.steps and not args.baseline_write:
        # a whole-deck run: the export door accepts this pass only for the files judged here
        try:
            import gates
            gates.record_pass(deck, "motion", not (total or changed or any(r.get("error") for r in results)))
        except Exception as e:  # noqa: BLE001 — recording must never change the harness's verdict
            print(f"motion_harness: could not record the result ({e})", file=sys.stderr)
    return 1 if (total or changed) else 0


def axis_summary(results):
    """The measured directions of a run: slides per axis and direction ("none" = nothing travels),
    how many mix, and the longest run of consecutive slides on one axis and direction."""
    counts, longest, at, run, start, prev = {}, 0, None, 0, None, None
    for r in results:
        a = r.get("axis")
        counts[a or "none"] = counts.get(a or "none", 0) + 1
        ok = bool(a) and a != "mixed"
        if ok and a == prev:
            run += 1
        else:
            run, start = (1 if ok else 0), r.get("file")
        if run > longest:
            longest, at = run, start
        prev = a if ok else None
    return {"slides": len(results), "counts": counts, "mixed": counts.get("mixed", 0), "longest": longest, "at": at}


def baseline(path, results, step, rewrite=False, quiet=False):
    """Write the per-slide frame hashes, or compare against the stored ones. Returns the list of
    slides whose frames changed (exact hash and the quantised one both differ)."""
    cur = {r["file"]: r["hashes"] for r in results if r.get("hashes")}
    say = (lambda *a: None) if quiet else print
    if rewrite or not os.path.isfile(path):
        old = {}
        if os.path.isfile(path) and not rewrite:
            old = json.load(open(path, encoding="utf-8")).get("slides", {})
        json.dump({"v": 1, "step": step, "flags": FLAGS, "frames": ["t0", "mid", "rest"], "slides": dict(old, **cur)},
                  open(path, "w", encoding="utf-8"), indent=1, sort_keys=True)
        say(f"baseline: wrote {len(cur)} slide(s) × 3 frames → {path}")
        return []
    data = json.load(open(path, encoding="utf-8"))
    ref = data.get("slides", {})
    changed, tolerant, new = [], [], []
    for f, h in sorted(cur.items()):
        b = ref.get(f)
        if not b:
            new.append(f)
            continue
        diff = [k for k in ("t0", "mid", "rest") if b.get(k, {}).get("exact") != h[k]["exact"]]
        hard = [k for k in diff if b.get(k, {}).get("q") != h[k]["q"]]
        if b.get("duration") != h["duration"]:
            hard = ["duration"] + hard
        if hard:
            changed.append((f, hard, b.get("duration"), h["duration"]))
        elif diff:
            tolerant.append((f, diff))
    for f, ks, d0, d1 in changed:
        say(f"BASELINE CHANGED  {f}: " + ", ".join(ks) + (f" (timeline {d0} → {d1} s)" if "duration" in ks else ""))
    for f, ks in tolerant:
        say(f"baseline ~same    {f}: {', '.join(ks)} differ by under the quantised tolerance")
    for f in new:
        say(f"baseline new      {f}: not in the baseline")
    same = len(cur) - len(changed) - len(tolerant) - len(new)
    say(f"baseline: {same}/{len(cur)} slide(s) identical, {len(tolerant)} within tolerance, {len(changed)} changed, {len(new)} new [{path}]")
    return changed


if __name__ == "__main__":
    sys.exit(main())
