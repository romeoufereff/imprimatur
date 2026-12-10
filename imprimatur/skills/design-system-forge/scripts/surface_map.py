#!/usr/bin/env python3
"""
surface_map.py — measure each template's surface mode, so a plan can be checked for
surface rhythm before a slide is built.

A pack's `surfaceRhythm` block declares the modes it uses (light / tint / dark / accent),
the longest run of one mode a deck plan may hold (`maxRun`), and the mode of every
template. Typing that map by hand for every template of every pack is how it rots, so this
script MEASURES it: each template is rendered at its canvas size, the dominant colour of the
page is taken (the most common colour bucket; text and hairlines are too small to win), and
classified by lightness and chroma in CIE Lab:

    accent   chroma >= 30 and L* < 94     a saturated ground (rose, violet, the brand blue)
    dark     L* < 40                       navy, charcoal, ink
    tint     L* < 94                       grey or pale-coloured grounds
    light    otherwise                     white and near-white pages

The thresholds were set on the three public packs (66 templates); the nearest pack token
to the measured colour is reported beside the mode so a human can check the call.

    surface_map.py --pack <pack>              print the measured map
    surface_map.py --pack <pack> --check      exit 1 when the declared map disagrees
    surface_map.py --pack <pack> --write      write surfaceRhythm.templates (keeps modes/maxRun)
"""
import argparse
import glob
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from forge_render import Renderer, pack_canvas  # noqa: E402
from probe_brand import _srgb_to_lab, _delta_e  # noqa: E402

MODES = ("light", "tint", "dark", "accent")


def classify(hex_str):
    L, a, b = _srgb_to_lab(hex_str)
    chroma = (a * a + b * b) ** 0.5
    if chroma >= 30 and L < 94:
        return "accent"
    if L < 40:
        return "dark"
    if L < 94:
        return "tint"
    return "light"


def dominant(img):
    small = img.convert("RGB").resize((160, 90))
    buckets = Counter()
    sums = {}
    for px in small.getdata():
        key = tuple(c // 12 for c in px)
        buckets[key] += 1
        s = sums.setdefault(key, [0, 0, 0])
        for i in range(3):
            s[i] += px[i]
    key, n = buckets.most_common(1)[0]
    s = sums[key]
    return "#%02X%02X%02X" % tuple(round(v / n) for v in s), n / (160 * 90)


def pack_tokens(pack):
    import re
    try:
        cfg = open(os.path.join(pack, "tailwind.config.js"), encoding="utf-8").read()
    except OSError:
        return {}
    return {n: h.upper() for n, h in re.findall(r"'[\w]+-([\w-]+)'\s*:\s*'(#[0-9A-Fa-f]{6})'", cfg)}


def measure(pack, renderer=None):
    size = pack_canvas(pack)
    tokens = pack_tokens(pack)
    files = sorted(glob.glob(os.path.join(pack, "templates", "*.html")))
    out = {}
    own = renderer is None
    r = Renderer().__enter__() if own else renderer
    try:
        for f in files:
            hexv, share = dominant(r.html(f, size))
            near = min(tokens.items(), key=lambda kv: _delta_e(_srgb_to_lab(kv[1]), _srgb_to_lab(hexv)),
                       default=(None, None))
            out[os.path.splitext(os.path.basename(f))[0]] = {
                "mode": classify(hexv), "dominant": hexv, "share": round(share, 2),
                "nearestToken": near[0],
            }
    finally:
        if own:
            r.__exit__(None, None, None)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[1])
    ap.add_argument("--pack", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--write", action="store_true")
    args = ap.parse_args()
    pack = os.path.abspath(args.pack)
    mpath = os.path.join(pack, "design-system.json")
    manifest = json.load(open(mpath, encoding="utf-8"))

    measured = measure(pack)
    counts = Counter(v["mode"] for v in measured.values())
    for stem, v in measured.items():
        print(f"  {stem:<28} {v['mode']:<7} {v['dominant']}  {int(v['share'] * 100):>3}% of page"
              f"  ~{v['nearestToken']}")
    print(f"{len(measured)} template(s): " + ", ".join(f"{counts[m]} {m}" for m in MODES if counts[m]))

    sr = manifest.get("surfaceRhythm")
    if args.write:
        sr = dict(sr or {})
        sr.setdefault("modes", [m for m in MODES if counts[m]])
        sr.setdefault("maxRun", {})
        sr["templates"] = {k: v["mode"] for k, v in measured.items()}
        manifest["surfaceRhythm"] = sr
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"wrote surfaceRhythm.templates ({len(measured)}) -> {mpath}")
        return
    if args.check:
        if not isinstance(sr, dict):
            print("pack declares no surfaceRhythm — nothing to check")
            return
        declared = sr.get("templates") or {}
        diff = [(k, declared.get(k), v["mode"]) for k, v in measured.items() if declared.get(k) != v["mode"]]
        stale = sorted(set(declared) - set(measured))
        for k, d, m in diff:
            print(f"  MISMATCH  {k}: declared {d}, measured {m}")
        for k in stale:
            print(f"  STALE     {k}: declared but no such template")
        if diff or stale:
            print(f"{len(diff) + len(stale)} difference(s) — re-run with --write after checking them")
            sys.exit(1)
        print("declared surface map matches the rendered templates")


if __name__ == "__main__":
    main()
