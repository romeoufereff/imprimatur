#!/usr/bin/env python3
"""
Filmstrip of a choreographed slide's entrance — the way to LOOK at motion without watching it.

Opens the slide in a browser that does not announce automation (so the runtime plays), waits
for the timeline to build, then captures N frames spread across the entrance (plus one at the
end) and tiles them into one PNG with the time stamp on each frame. The motion director and
the orchestrator read this once instead of narrating the animation to themselves.

`--deck` makes the deck's contact sheet: one filmstrip per slide (6 frames at scale 0.2 by
default, in one row), captured in parallel processes, stacked top to bottom in deck order with
the slide's name above its row — the whole deck's story on one page, for the owner and the
motion critic. A slide that cannot be captured keeps its row, with the reason.

`--around peak` (H6, 2026-12; from the mg-styles-15 jury): the frames are taken around the moment
of most motion instead of evenly — a scan every 40 ms finds the largest change from one frame to
the next (mean absolute difference on a small greyscale copy), and the strip's frames sit 60 ms
apart centred on it, clamped to the entrance. Where a fault shows (a pop, a collision, text read
while it moves) is where the most changes; an even strip steps over it. The peak time is printed.

Usage:
    motion_strip.py <slide.html> [--out strip.png] [--frames 8] [--scale 0.35] [--until SEC] [--around peak]
    motion_strip.py --deck <dir> [--out contact.png] [--frames 6] [--scale 0.2] [--jobs N]
"""
import argparse
import glob
import io
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor

SLIDE_RE = re.compile(r"^\d{2,3}-.+\.html$")
DECK_FRAMES, DECK_SCALE = 6, 0.2


FLAGS = ["--disable-blink-features=AutomationControlled", "--deterministic-mode",
         "--run-all-compositor-stages-before-draw", "--disable-threaded-animation",
         "--font-render-hinting=none", "--force-color-profile=srgb"]   # reproducible pixels (1.6.0); the harness's flags


class StripError(Exception):
    pass


SCAN_STEP, PEAK_STEP = 0.04, 0.06      # --around peak: the scan's step and the strip's spacing (s)


def change_series(shots):
    """[(t, PIL image)] → [(t_mid, change)]: the mean absolute difference between neighbouring
    frames on a 160 × 90 greyscale copy, stamped halfway between them."""
    import numpy as np
    small = [(t, np.asarray(im.convert("L").resize((160, 90)), dtype=np.float32)) for t, im in shots]
    return [((t0 + t1) / 2, float(np.abs(b - a).mean())) for (t0, a), (t1, b) in zip(small, small[1:])]


def peak_times(series, n, total, step=PEAK_STEP):
    """The n sample times around the moment of most motion, `step` apart, inside [0, total].
    → (times, peak time | None when nothing moved: then the even spread)."""
    if not series or max(c for _, c in series) <= 0:
        return [round(total * i / max(1, n - 1), 2) for i in range(n)], None
    peak = max(series, key=lambda tc: tc[1])[0]
    span = step * (n - 1)
    start = min(max(0.0, peak - span / 2), max(0.0, total - span))
    return [round(min(total, start + i * step), 3) for i in range(n)], round(peak, 3)


def capture(path, frames, until=None, around=None):
    """→ (frames [(t, PIL image)], runtime info, seconds covered). Raises StripError.
    around="peak": the frames sit around the moment of most motion (info["peak_t"])."""
    from check_browser import open_browser
    from page_ready import goto_ready
    from PIL import Image
    out = []
    with open_browser(FLAGS) as browser:
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        goto_ready(page, "file://" + path)
        try:
            page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)
        except Exception:
            raise StripError("the slide has no motion runtime (not choreographed?) or GSAP did not load")
        info = page.evaluate("window.__imprimaturMotion.info")
        if info.get("error"):
            raise StripError(f"runtime reported {info['error']}")
        # drive the timeline deterministically: pause it and seek to each sample time
        total = (until if until else info.get("total_ms", 1600) / 1000.0 + 0.4)
        # Freeze everything the runtime drives (entrance + idle), then seek frame by frame. The
        # screenshot is a page clip of #slide's box: an element screenshot would wait for the
        # element to be "stable", which an animating child defeats (it hung for 300 s in CI).
        page.evaluate("() => { const m = window.__imprimaturMotion; m.tl.pause(0); if (m.idle) m.idle.pause(0); }")
        box = page.evaluate("() => { const r = document.getElementById('slide').getBoundingClientRect(); return {x: r.left, y: r.top, width: r.width, height: r.height}; }")
        clip = {"x": max(0, box["x"]), "y": max(0, box["y"]), "width": max(1, min(1920, box["width"])), "height": max(1, min(1080, box["height"]))}
        n = max(2, frames)

        def shot(t):
            page.evaluate("t => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.time(Math.min(t, m.tl.duration()), true); if (m.idle) m.idle.pause(0); }", t)
            page.wait_for_timeout(60)
            return Image.open(io.BytesIO(page.screenshot(clip=clip, timeout=10000))).convert("RGB")
        times = [round(total * i / (n - 1), 2) for i in range(n)]
        if around == "peak":
            scan = [round(k * SCAN_STEP, 3) for k in range(int(total / SCAN_STEP) + 1)]
            times, info["peak_t"] = peak_times(change_series([(t, shot(t)) for t in scan]), n, total)
        for t in times:
            out.append((t, shot(t)))
    return out, info, total


def from_samples(times, frames, n=8):
    """The strip's `n` moments taken from frames that are already there (the harness samples a slide every
    50 ms): the nearest sample to each, stamped with its own time. → [(t, image)]"""
    total = times[-1] + 0.4
    out = []
    for i in range(n):
        want = min(total * i / (n - 1), times[-1])
        k = min(range(len(times)), key=lambda j: abs(times[j] - want))
        if not out or out[-1][0] != times[k]:
            out.append((times[k], frames[k]))
    return out


def tile(frames, scale, cols, label_h=18, pad=8):
    """Frames → one PNG, `cols` across, each frame stamped with its time."""
    from PIL import Image, ImageDraw
    w, h = frames[0][1].size
    fw, fh = int(w * scale), int(h * scale)
    rows = (len(frames) + cols - 1) // cols
    strip = Image.new("RGB", (cols * (fw + pad) + pad, rows * (fh + pad + label_h) + pad), (24, 24, 24))
    draw = ImageDraw.Draw(strip)
    for i, (t, im) in enumerate(frames):
        x = pad + (i % cols) * (fw + pad)
        y = pad + (i // cols) * (fh + pad + label_h)
        strip.paste(im.resize((fw, fh), Image.LANCZOS), (x, y + label_h))
        draw.text((x + 2, y + 2), f"t = {t:.2f} s", fill=(230, 230, 230))
    return strip


def deck_slides(deck):
    """The deck's slides in order: motion/motion.json's order, else deck-state.json's, else NN-*.html."""
    plan = os.path.join(deck, "motion", "motion.json")
    try:
        names = [s["file"] for s in json.load(open(plan, encoding="utf-8"))["slides"]]
        if names:
            return names
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        st = json.load(open(os.path.join(deck, "deck-state.json"), encoding="utf-8"))
        names = [s.get("file") for s in st.get("slides") or [] if isinstance(s, dict) and s.get("file")]
        if names:
            return names
    except (OSError, ValueError, AttributeError):
        pass
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(deck, "*.html")) if SLIDE_RE.match(os.path.basename(p)))


def _strip_job(job):
    """One slide's row for the contact sheet, in its own process: (name, PNG bytes | None, note)."""
    path, frames, scale, until, around = (job + (None,))[:5]
    name = os.path.basename(path)
    try:
        if not os.path.isfile(path):
            raise StripError("no such file")
        shots, info, total = capture(path, frames, until, around)
        img = tile(shots, scale, cols=len(shots))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return name, buf.getvalue(), f"{info.get('total_ms')} ms entrance, {total:.1f} s covered"
    except StripError as e:
        return name, None, str(e)
    except Exception as e:                       # a crashed browser must not lose the other rows
        return name, None, f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"


def contact_sheet(deck, out, frames=DECK_FRAMES, scale=DECK_SCALE, jobs=None, until=None, around=None):
    """Every slide's filmstrip, one row each, top to bottom. → (out path, [(name, note)])."""
    from PIL import Image, ImageDraw
    names = deck_slides(deck)
    if not names:
        raise StripError(f"{deck}: no slides found")
    work = [(os.path.join(deck, n), frames, scale, until, around) for n in names]
    jobs = jobs or max(1, min(len(work), (os.cpu_count() or 4) // 2, 6))
    with ProcessPoolExecutor(max_workers=jobs) as ex:
        rows = list(ex.map(_strip_job, work))
    pad, head = 8, 22
    imgs = [(n, Image.open(io.BytesIO(b)) if b else None, note) for n, b, note in rows]
    width = max([im.width for _, im, _ in imgs if im] or [pad * 2 + frames * (int(1920 * scale) + pad)])
    blank_h = int(1080 * scale) + 18 + 2 * pad
    height = sum(head + (im.height if im else blank_h) for _, im, _ in imgs) + pad
    sheet = Image.new("RGB", (width, height), (16, 16, 16))
    draw = ImageDraw.Draw(sheet)
    y = pad
    for n, im, note in imgs:
        draw.text((pad, y + 4), f"{n}  ·  {note}", fill=(240, 240, 240) if im else (240, 150, 120))
        y += head
        if im:
            sheet.paste(im, (0, y))
            y += im.height
        else:
            draw.rectangle([pad, y + pad, width - pad, y + blank_h - pad], outline=(90, 90, 90))
            y += blank_h
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    sheet.save(out)
    return out, [(n, note) for n, im, note in imgs if im is None]


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("slide", nargs="?")
    ap.add_argument("--deck", help="the deck folder: one filmstrip per slide on one contact sheet")
    ap.add_argument("--out", default=None)
    ap.add_argument("--frames", type=int, default=None, help=f"frames per strip (8; {DECK_FRAMES} with --deck)")
    ap.add_argument("--scale", type=float, default=None, help=f"frame scale (0.35 → 672×378 per frame; {DECK_SCALE} with --deck)")
    ap.add_argument("--until", type=float, default=None, help="Seconds to cover (default: the entrance + 0.4 s)")
    ap.add_argument("--jobs", type=int, default=None, help="--deck: parallel browser processes (default: half the cores, at most 6)")
    ap.add_argument("--around", choices=["peak"], default=None, help="peak: frames around the moment of most motion, not spread evenly")
    args = ap.parse_args()

    if args.deck:
        deck = os.path.abspath(args.deck)
        if not os.path.isdir(deck):
            sys.exit(f"error: no such deck folder: {deck}")
        out = args.out or os.path.join(deck, "scratch", "contact.png")
        try:
            out, failed = contact_sheet(deck, out, args.frames or DECK_FRAMES, args.scale or DECK_SCALE, args.jobs, args.until, args.around)
        except StripError as e:
            sys.exit(f"error: {e}")
        n = len(deck_slides(deck))
        print(f"wrote {out} ({n} slides, {n - len(failed)} filmstrips)")
        for name, note in failed:
            print(f"  {name}: {note}")
        return 1 if failed else 0

    if not args.slide:
        ap.error("give a slide, or --deck <dir>")
    path = os.path.abspath(args.slide)
    if not os.path.isfile(path):
        sys.exit(f"error: no such file: {path}")
    out = args.out or os.path.splitext(path)[0] + ".strip.png"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)  # {DECK}/scratch/<agent>/ on first use
    try:
        frames, info, total = capture(path, args.frames or 8, args.until, args.around)
    except StripError as e:
        sys.exit(f"error: {e}")
    n = len(frames)
    tile(frames, args.scale or 0.35, cols=4 if n > 4 else n).save(out)
    print(f"wrote {out} ({n} frames over {total:.1f} s; entrance {info.get('total_ms')} ms, {len(info.get('resolved', []))} beats)"
          + (f"; around the peak of motion at {info['peak_t']:.2f} s" if info.get("peak_t") is not None else
             ("; nothing moved: spread evenly" if args.around else "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
