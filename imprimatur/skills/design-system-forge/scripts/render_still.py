#!/usr/bin/env python3
"""
render_still.py — a token-built poster still for a pack's hero-still slot.

The hero-still templates (`data-hero-still`, see references/pack-contract.md) take ONE
pre-rendered image — a photograph, a render from a 3D tool, a poster frame — with room left
for the headline in a declared text-safe rectangle. A pack needs a placeholder in that slot
that is already on-brand and already leaves the room, so this draws one from the pack's own
roles: the `deep` ground, two soft light fields in `primary` and `accent` placed AWAY from the
text-safe side, and the text-safe side pulled back toward `deep` so the headline reads.
Nothing here knows a colour: every value is read from the pack at run time. Deterministic
(no randomness), so a re-run produces the same bytes.

The default size is tiny on purpose (96 × 54, ~2 KB as JPEG): the slot scales it with
`background-size: cover`, and a smooth field upscaled bilinearly is indistinguishable from a
full-size render of the same field — while the template stays a few KB. Render a full-size
still (`--size 1920x1080`) only for a real image you will keep.

Usage:
    render_still.py --pack <pack-dir> --out still.jpg [--safe left|right|bottom] [--size 96x54]
    render_still.py --pack <pack-dir> --data-uri            # print the data: URI for a template
    render_still.py --pack <pack-dir> --tone neutral ...     # muted + surface light (an accent kept for state)
"""
import argparse
import base64
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "scripts"))


def _rgb(hexv):
    hexv = hexv.lstrip("#")
    return tuple(int(hexv[i:i + 2], 16) for i in (0, 2, 4))


def render(ground, light_a, light_b, size=(96, 54), safe="left", quality=85):
    """JPEG bytes: `ground` with two soft light fields away from the `safe` side."""
    from PIL import Image, ImageDraw, ImageFilter
    w, h = size
    k = 4                                    # draw at 4x, then downscale: smooth fields, no banding
    W, H = w * k, h * k
    base = Image.new("RGB", (W, H), _rgb(ground))
    glow = Image.new("RGB", (W, H), _rgb(ground))
    d = ImageDraw.Draw(glow)
    far = {"left": (0.78, 0.30), "right": (0.22, 0.30), "bottom": (0.62, 0.22)}[safe]
    near = {"left": (0.60, 0.92), "right": (0.40, 0.92), "bottom": (0.18, 0.12)}[safe]
    for (cx, cy), col, r in ((far, light_a, 0.42), (near, light_b, 0.30)):
        R = int(r * W)
        d.ellipse((cx * W - R, cy * H - R, cx * W + R, cy * H + R), fill=_rgb(col))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=W * 0.12))
    img = Image.blend(base, glow, 0.85)
    # the text-safe side recedes into the ground: a linear mask, full ground at the edge
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    for i in range(W if safe in ("left", "right") else H):
        f = i / float((W if safe in ("left", "right") else H) - 1)
        v = int(255 * max(0.0, 1.0 - f / 0.62) ** 1.4) if safe != "right" else int(255 * max(0.0, (f - 0.38) / 0.62) ** 1.4)
        if safe == "bottom":
            v = int(255 * max(0.0, (f - 0.38) / 0.62) ** 1.4)
            md.line((0, i, W, i), fill=v)
        else:
            md.line((i, 0, i, H), fill=v)
    img = Image.composite(base, img, mask)
    img = img.resize((w, h), resample=Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[1])
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--safe", choices=("left", "right", "bottom"), default="left")
    ap.add_argument("--size", default="96x54")
    ap.add_argument("--data-uri", action="store_true")
    ap.add_argument("--tone", choices=("brand", "neutral"), default="brand",
                    help="brand: primary + accent light fields; neutral: muted + surface (a pack whose accent is reserved)")
    args = ap.parse_args()
    os.environ["DECK_DESIGN_SYSTEM"] = os.path.abspath(args.pack)
    from ds_config import load
    ds = load(os.path.abspath(args.pack))
    ground = ds.color("deep") or ds.color("ink")
    if args.tone == "neutral":
        a, b = ds.color("muted") or ds.color("body"), ds.color("surface") or ds.color("tint")
    else:
        a = ds.color("primary") or ds.color("accent")
        b = ds.color("accent") or ds.color("primary")
    if not (ground and a and b):
        sys.exit("render_still: the pack fills none of deep/ink, primary, accent — nothing to draw with")
    w, h = (int(x) for x in args.size.lower().split("x"))
    data = render(ground, a, b, (w, h), args.safe)
    if args.out:
        open(args.out, "wb").write(data)
    if args.data_uri:
        print("data:image/jpeg;base64," + base64.b64encode(data).decode())
    else:
        print(f"{len(data)} bytes ({w}x{h}, safe={args.safe}) [{ds.name}]" + (f" → {args.out}" if args.out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
