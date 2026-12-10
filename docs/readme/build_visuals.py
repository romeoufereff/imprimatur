#!/usr/bin/env python3
"""Render the README's images from the packs in this repository — nothing is hand-made.

Two sets, because two READMEs ship:

    public   docs/readme/public/    ACME · Game Studio · Minimalist   (MIT packs; ships to GitHub)
    private  docs/readme/private/   the house pack and the client packs, declared in
                                    private/sets.json (never published; the folder is excluded
                                    by publish/manifest.json)

Per set:
    hero.png       the cover and one content slide of each pack, side by side — same engine,
                   three brands
    fixture.png    a passing template beside the pack's off-brand fixture, each captioned with
                   validate.py's own verdict
    motion.gif     one slide constructing itself under deck-motion (packs with a `motion` block)

Usage:
    python3 docs/readme/build_visuals.py                 # both sets
    python3 docs/readme/build_visuals.py --set public    # one set
    python3 docs/readme/build_visuals.py --only hero     # one image kind (hero | fixture | motion)

Needs the engine's Python toolchain (Playwright + Chromium, Pillow). Re-run after a template
changes; the images are derived, the packs are the source.
"""
import argparse
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ENGINE = os.path.join(REPO, "imprimatur")
SCRIPTS = os.path.join(ENGINE, "scripts")
sys.path.insert(0, SCRIPTS)
from ds_config import load  # noqa: E402

SETS = {
    "public": {"out": os.path.join(HERE, "public"),
               "packs": ["packs/acme", "packs/game-studio", "packs/minimalist"],
               "fixture_pack": "packs/acme", "motion_pack": "packs/acme"},
}
# The private set (house pack + client packs) is declared in docs/readme/private/sets.json, a
# folder the public snapshot excludes, so this script carries no client name.
_private_sets = os.path.join(HERE, "private", "sets.json")
if os.path.isfile(_private_sets):
    for _name, _s in json.load(open(_private_sets, encoding="utf-8")).items():
        SETS[_name] = dict(_s, out=os.path.join(HERE, _name))
# Which content slide carries the hero: the first template whose stem matches, in this order.
CONTENT_PREFERENCE = ["kpi", "metric", "stats", "big-number", "big-stat", "chart"]
# Chromium flags the motion harness uses for frame-exact captures.
FLAGS = ["--disable-blink-features=AutomationControlled", "--deterministic-mode",
         "--run-all-compositor-stages-before-draw", "--disable-threaded-animation",
         "--font-render-hinting=none", "--force-color-profile=srgb"]
LABEL_FONTS = ["/System/Library/Fonts/Helvetica.ttc", "/Library/Fonts/Arial Unicode.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
INK, MUTED, RULE = (31, 41, 55), (107, 114, 128), (209, 213, 219)
PASS_GREEN, FAIL_RED = (22, 128, 61), (185, 28, 28)


def font(size):
    from PIL import ImageFont
    for p in LABEL_FONTS:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def env_for(pack_root):
    e = dict(os.environ)
    e["DECK_DESIGN_SYSTEM"] = pack_root
    return e


def pick_content(ds):
    stems = ds.template_stems()
    for key in CONTENT_PREFERENCE:
        for s in stems:
            if re.search(r"(^|-)" + key, s.lower()):     # a segment start: "asymmetric" is not "metric"
                return s
    return ds.pick_template("content")


def shoot(page, path, size, settle=600):
    from PIL import Image
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto("file://" + os.path.abspath(path) + "?static=1", wait_until="networkidle")
    page.wait_for_timeout(settle)
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB")


def thumb(im, width):
    from PIL import Image, ImageDraw
    h = round(im.height * width / im.width)
    t = im.resize((width, h), Image.LANCZOS)
    ImageDraw.Draw(t).rectangle([0, 0, width - 1, h - 1], outline=RULE)
    return t


def hero(page, packs, out):
    """3 columns (packs) × 2 rows (cover, content), labelled with the pack's own name."""
    from PIL import Image, ImageDraw
    col_w, gap, margin, label_h = 600, 28, 24, 44
    cols = []
    for root in packs:
        ds = load(root)
        cover, content = ds.pick_template("cover"), pick_content(ds)
        shots = [thumb(shoot(page, ds.path("templates", f"{s}.html"), ds.canvas), col_w) for s in (cover, content)]
        cols.append((ds.name, shots))
        print(f"  hero  {ds.name}: {cover} + {content}")
    row_h = [max(c[1][i].height for c in cols) for i in range(2)]
    W = margin * 2 + col_w * len(cols) + gap * (len(cols) - 1)
    H = margin + label_h + row_h[0] + gap + row_h[1] + margin
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = font(22)
    for i, (name, shots) in enumerate(cols):
        x = margin + i * (col_w + gap)
        d.text((x, margin + 6), name, fill=INK, font=f)
        y = margin + label_h
        for r, s in enumerate(shots):
            im.paste(s, (x, y))
            y += row_h[r] + gap
    im.save(out, optimize=True)
    print(f"  wrote {os.path.relpath(out, REPO)} ({W}×{H})")


def verdict(pack_root, html):
    """validate.py's last line for one file: ('pass', 'All 1 file(s) pass.') or ('fail', 'N failure(s) …')."""
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "validate.py"), html],
                       capture_output=True, text=True, env=env_for(pack_root), cwd=ENGINE)
    lines = [l.strip() for l in (r.stdout + r.stderr).splitlines() if l.strip()]
    last = next((l for l in reversed(lines) if "pass" in l or "failure" in l), lines[-1] if lines else "?")
    last = last.split(" [")[0]
    return ("fail" if "failure" in last else "pass"), last


def fixture(page, pack_root, out):
    """A clean template beside the off-brand fixture, each under the verdict validate.py prints."""
    from PIL import Image, ImageDraw
    ds = load(pack_root)
    good = ds.path("templates", f"{pick_content(ds)}.html")
    bad = next(iter(glob.glob(ds.path("off-brand-fixture.html")) + glob.glob(ds.path("evals", "off-brand-fixture.html"))), None)
    if not bad:
        print(f"  fixture  {ds.name}: no off-brand fixture, skipped")
        return
    col_w, gap, margin, cap_h = 760, 32, 24, 76
    shots = [thumb(shoot(page, p, ds.canvas), col_w) for p in (good, bad)]
    caps = [verdict(pack_root, good), verdict(pack_root, bad)]
    titles = [os.path.basename(good), os.path.basename(bad)]
    W = margin * 2 + col_w * 2 + gap
    H = margin + max(s.height for s in shots) + cap_h + margin
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f_t, f_c = font(20), font(24)
    for i, s in enumerate(shots):
        x = margin + i * (col_w + gap)
        im.paste(s, (x, margin))
        y = margin + s.height + 14
        d.text((x, y), titles[i], fill=MUTED, font=f_t)
        kind, text = caps[i]
        d.text((x, y + 30), text, fill=PASS_GREEN if kind == "pass" else FAIL_RED, font=f_c)
        print(f"  fixture  {ds.name}: {titles[i]} → {text}")
    im.save(out, optimize=True)
    print(f"  wrote {os.path.relpath(out, REPO)} ({W}×{H})")


def motion(pw, pack_root, out, step=0.05, width=880, work=None, template=None, scene=None):
    """Build a one-slide scratch deck, choreograph it, seek the timeline frame by frame, write a GIF.
    `template` (a set's optional `motion_template`) overrides the content pick — a metrics slide
    that is mostly one picture fades in as a block and shows nothing of the choreography.
    `scene` (a set's optional `motion_scene`, a path relative to docs/readme/) is a director scene
    copied to the scratch deck's motion/director.json, so the GIF shows a directed build —
    what the motion-director agent writes for a slide with a bespoke visual."""
    from PIL import Image
    ds = load(pack_root)
    if not ds.motion_enabled():
        print(f"  motion  {ds.name}: pack has no motion block, skipped")
        return
    tmp = work or tempfile.mkdtemp(prefix="readme-motion-")
    deck = os.path.join(tmp, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    os.makedirs(deck)
    stem = template if template in ds.template_stems() else pick_content(ds)
    env = env_for(pack_root)
    subprocess.run([sys.executable, os.path.join(SCRIPTS, "new_slide.py"), "--deck-dir", deck,
                    "--template", stem, "--n", "1", "--slug", "demo", "--force"], check=True, env=env, capture_output=True)
    slide = next(iter(glob.glob(os.path.join(deck, "01-*.html"))))
    json.dump({"deck": "README motion demo", "design_system": pack_root,
               "slides": [{"n": 1, "file": os.path.basename(slide), "title": "demo", "status": "written",
                           "template": stem, "visual": "none"}],
               "motion": {"enabled": True}},
              open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
    if scene:
        os.makedirs(os.path.join(deck, "motion"), exist_ok=True)
        shutil.copy(os.path.join(HERE, scene), os.path.join(deck, "motion", "director.json"))
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "choreograph.py"), "--deck-dir", deck],
                       env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
        raise SystemExit("choreograph failed")
    b = pw.chromium.launch(args=FLAGS)
    page = b.new_page(viewport={"width": ds.canvas[0], "height": ds.canvas[1]})
    url = "file://" + os.path.abspath(slide)
    page.goto(url + "?t=0", wait_until="networkidle")
    page.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=20000)
    page.wait_for_timeout(400)
    duration = float(page.evaluate("window.__imprimaturMotion.tl.duration()"))
    frames, durations = [], []

    def grab(ms):
        im = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        frames.append(im)
        durations.append(ms)

    t = 0.0
    while t <= duration + 1e-6:
        page.evaluate("t => { const m = window.__imprimaturMotion; m.tl.pause(); if (m.idle) m.idle.pause(0); m.tl.time(Math.min(t, m.tl.duration()), true); }", t)
        page.wait_for_timeout(25)
        grab(int(step * 1000))
        t += step
    page.evaluate("() => { const m = window.__imprimaturMotion; m.tl.progress(1); }")
    page.wait_for_timeout(80)
    grab(2200)                       # hold the finished slide
    durations[0] = 600               # and the empty canvas before the first beat
    b.close()
    pal = frames[-1].quantize(colors=255, method=Image.MEDIANCUT)
    q = [f.quantize(palette=pal, dither=Image.FLOYDSTEINBERG) for f in frames]
    q[0].save(out, save_all=True, append_images=q[1:], duration=durations, loop=0, optimize=True)
    print(f"  motion  {ds.name}: {stem}, {duration:.2f}s entrance, {len(frames)} frames" + (f", scene {scene}" if scene else ""))
    print(f"  wrote {os.path.relpath(out, REPO)} ({os.path.getsize(out) // 1024} KB)")
    if not work:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--set", choices=list(SETS), action="append", help="public | private (default both)")
    ap.add_argument("--only", choices=["hero", "fixture", "motion"], action="append")
    ap.add_argument("--work", help="keep the motion scratch deck here instead of a temp dir")
    a = ap.parse_args()
    sets = a.set or list(SETS)
    kinds = a.only or ["hero", "fixture", "motion"]
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=FLAGS)
        page = b.new_page()
        for name in sets:
            s = SETS[name]
            os.makedirs(s["out"], exist_ok=True)
            print(f"[{name}]")
            packs = [os.path.join(REPO, p) for p in s["packs"]]
            if "hero" in kinds:
                hero(page, packs, os.path.join(s["out"], "hero.png"))
            if "fixture" in kinds:
                fixture(page, os.path.join(REPO, s["fixture_pack"]), os.path.join(s["out"], "fixture.png"))
            if "motion" in kinds:
                motion(pw, os.path.join(REPO, s["motion_pack"]), os.path.join(s["out"], "motion.gif"), work=a.work,
                       template=s.get("motion_template"), scene=s.get("motion_scene"))
        b.close()


if __name__ == "__main__":
    main()
