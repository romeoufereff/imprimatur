#!/usr/bin/env python3
"""depth_layers.py — split an approved cover still into 2–3 depth layers that recompose it exactly.

    depth_layers.py <still.jpg|png|webp> --out DIR [--layers 3|2] [--mask MASK.png] [--band 8]
                    [--max-bytes 600000] [--check]

The cheap answer to a "3D" cover (H14, owner approved 2026-12-18): no model, no download, no
runtime beyond motion.js. The still stays where the template has it; over it sit

  depth-patch   weight 0 — a thin band just inside the moving layers' edges, filled from the
                background around it (push–pull fill): what shows where a layer has moved off
  depth-mid     weight 0.5 — the middle ground's own pixels, exact, everything else transparent
  depth-fg      weight 1 — the foreground's own pixels, exact
(two layers: patch and fg). Every layer is the still's size and lossless (WebP, alpha 0 or 255),
so still + patch + mid + fg at offset 0 is the still, pixel for pixel: the band sits only under
pixels a layer covers. `--check` (and every run) decodes the written files and proves it.

WHICH PIXEL GOES WHERE. With --mask, the forge user decides: a greyscale image the still's size,
black = background, mid grey (85–170) = middle ground, white = foreground (two layers: ≥ 128 is
foreground). Without it, a luminance / edge heuristic: local detail (the blurred gradient of the
luminance) weighted 0.6 and height in the frame (lower = nearer) 0.4, cut at fixed shares (fg the
top 22 %, mid the next 30 %), the regions smoothed. It is a guess that reads well on photographs
with a subject in front of a softer ground; on anything else hand in a mask.

The band is --band px wide (default 8: the runtime's drift never moves a layer more than 6 px,
motion.js DEPTH_MAX_PX), so the patch is a few percent of the frame.

OUTPUT in --out: the three (two) .webp layers, depth-layers.json (sizes, weights, bytes, shares)
and depth-stack.html — the markup to paste into the cover (and closing) template inside the
element that shows the still, which takes `data-depth-stack` (and `position: relative` when it
has no position). The layers are `data:` URIs (one offline file), hidden in the static slide:
PDF, PPTX and every static render see the still alone. The pack opts in with
`motion.coverDepth: true`; choreograph.py then gives the cover and closing slides the idle
`depth-drift`. WEIGHT: printed per layer and in total; the run refuses (exit 1) past --max-bytes
(default 600 000 decoded bytes) — feather the mask less, or hand in a smaller still.
Exit 0 written and recomposed exactly, 1 refused, 2 bad input.
"""
import argparse
import base64
import io
import json
import os
import sys

WEIGHTS = {"patch": 0.0, "mid": 0.5, "fg": 1.0}
SHARES = {3: (0.22, 0.30), 2: (0.22, 0.0)}      # fg share, mid share of the frame (heuristic only)


def _box(a, r):
    """Box blur of a 2-D float array, radius r (integral image; edges clamp)."""
    import numpy as np
    if r < 1:
        return a.astype(np.float64)
    p = np.pad(a.astype(np.float64), r + 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    h, w = a.shape
    s = c[k:k + h, k:k + w] - c[0:h, k:k + w] - c[k:k + h, 0:w] + c[0:h, 0:w]
    return s / (k * k)


def _dilate(mask, r):
    """Binary dilation by a square of radius r."""
    return _box(mask.astype(float), r) > 1e-9


def labels_from_mask(mask_img, size, n):
    import numpy as np
    m = mask_img.convert("L")
    if m.size != size:
        raise ValueError(f"the mask is {m.size[0]}×{m.size[1]}, the still {size[0]}×{size[1]}: they must match")
    g = np.asarray(m, dtype=np.uint8)
    if n == 2:
        return (g >= 128).astype(np.uint8) * 2
    return np.where(g > 170, 2, np.where(g >= 85, 1, 0)).astype(np.uint8)


def labels_auto(rgb, n):
    """0 background, 1 middle ground, 2 foreground: local detail and height in the frame."""
    import numpy as np
    a = np.asarray(rgb, dtype=np.float64)
    lum = 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]
    h, w = lum.shape
    gx = np.zeros_like(lum); gy = np.zeros_like(lum)
    gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
    gy[1:-1, :] = lum[2:, :] - lum[:-2, :]
    detail = _box(np.hypot(gx, gy), max(2, w // 60))
    lo, hi = np.percentile(detail, 2), np.percentile(detail, 98)
    detail = np.clip((detail - lo) / max(1e-9, hi - lo), 0, 1)
    height = np.repeat((np.arange(h) / max(1, h - 1))[:, None], w, axis=1)
    score = 0.6 * detail + 0.4 * height
    fg_share, mid_share = SHARES[n]
    t_fg = np.percentile(score, 100 * (1 - fg_share))
    t_mid = np.percentile(score, 100 * (1 - fg_share - mid_share)) if mid_share else t_fg
    lab = np.where(score >= t_fg, 2, np.where(score >= t_mid, 1, 0))
    # smooth the regions: each label's share in a neighbourhood, the largest wins
    r = max(2, w // 80)
    votes = np.stack([_box((lab == k).astype(float), r) for k in (0, 1, 2)])
    lab = votes.argmax(0).astype(np.uint8)
    if n == 2:
        lab = np.where(lab == 2, 2, 0).astype(np.uint8)
    return lab


def push_pull(rgb, known):
    """Fill the unknown pixels from the known ones around them (a pyramid of masked means)."""
    import numpy as np
    img = np.asarray(rgb, dtype=np.float64)
    if not known.any():
        return np.repeat(np.repeat(img.mean((0, 1))[None, None], img.shape[0], 0), img.shape[1], 1)
    levels = [(img * known[..., None], known.astype(np.float64))]
    while min(levels[-1][1].shape) > 1:
        c, w = levels[-1]
        h2, w2 = (c.shape[0] + 1) // 2, (c.shape[1] + 1) // 2
        cp = np.zeros((h2 * 2, w2 * 2, 3)); wp = np.zeros((h2 * 2, w2 * 2))
        cp[:c.shape[0], :c.shape[1]] = c; wp[:w.shape[0], :w.shape[1]] = w
        levels.append((cp.reshape(h2, 2, w2, 2, 3).sum((1, 3)), wp.reshape(h2, 2, w2, 2).sum((1, 3))))
    c, w = levels[-1]
    fill = c / np.maximum(w, 1e-9)[..., None]
    for c, w in reversed(levels[:-1]):
        up = np.repeat(np.repeat(fill, 2, 0), 2, 1)[:c.shape[0], :c.shape[1]]
        mine = c / np.maximum(w, 1e-9)[..., None]
        k = np.clip(w, 0, 1)[..., None]
        fill = mine * k + up * (1 - k)
    return fill


def split(still, labels, band=8):
    """→ {name: RGBA PIL image}: patch, (mid,) fg."""
    import numpy as np
    from PIL import Image
    rgb = np.asarray(still.convert("RGB"), dtype=np.uint8)
    h, w = labels.shape
    out = {}
    moving = labels > 0
    edge = np.zeros((h, w), dtype=bool)
    for k in (1, 2):
        mine = labels == k
        if mine.any():
            edge |= mine & _dilate(~mine, band)        # inside layer k, within `band` px of where it ends
    fill = np.clip(np.round(push_pull(rgb, ~moving)), 0, 255).astype(np.uint8)
    patch = np.zeros((h, w, 4), dtype=np.uint8)
    patch[edge, :3] = fill[edge]
    patch[edge, 3] = 255
    out["patch"] = Image.fromarray(patch, "RGBA")
    for k, name in ((1, "mid"), (2, "fg")):
        mine = labels == k
        if name == "mid" and not mine.any():
            continue
        lay = np.zeros((h, w, 4), dtype=np.uint8)
        lay[mine, :3] = rgb[mine]
        lay[mine, 3] = 255
        out[name] = Image.fromarray(lay, "RGBA")
    return out


def encode(img):
    buf = io.BytesIO()
    img.save(buf, "WEBP", lossless=True, quality=100, method=4, exact=True)
    return buf.getvalue()


def recompose(still, layers):
    """The still with every layer laid over it at offset 0, in stack order (alpha over)."""
    from PIL import Image
    base = still.convert("RGBA")
    for name in ("patch", "mid", "fg"):
        if name in layers:
            base = Image.alpha_composite(base, layers[name].convert("RGBA"))
    return base.convert("RGB")


def exact(still, layers):
    import numpy as np
    a = np.asarray(still.convert("RGB"), dtype=np.int16)
    b = np.asarray(recompose(still, layers), dtype=np.int16)
    return int(np.abs(a - b).max()), int((np.abs(a - b).sum(-1) > 0).sum())


def snippet(data, size):
    rows = ["<!-- depth layers (design-system-forge depth_layers.py): paste inside the element that shows the cover still;",
            "     that element takes data-depth-stack (and position: relative when it has none). Hidden in the static slide. -->"]
    for name in ("patch", "mid", "fg"):
        if name in data:
            rows.append(f'<img data-depth-layer="{name}" data-depth-weight="{WEIGHTS[name]:g}" hidden alt="" aria-hidden="true" '
                        f'width="{size[0]}" height="{size[1]}" '
                        'style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center;pointer-events:none" '
                        f'src="data:image/webp;base64,{base64.b64encode(data[name]).decode()}">')
    return "\n".join(rows) + "\n"


def run(still_path, out, n=2, mask=None, band=8, max_bytes=600000):
    """→ (ok, report dict). Writes the layers, the JSON and the snippet into `out`."""
    from PIL import Image
    still = Image.open(still_path)
    still.load()
    still = still.convert("RGB")
    labels = labels_from_mask(Image.open(mask), still.size, n) if mask else labels_auto(still, n)
    layers = split(still, labels, band)
    data = {k: encode(v) for k, v in layers.items()}
    decoded = {k: Image.open(io.BytesIO(v)).convert("RGBA") for k, v in data.items()}
    worst, px = exact(still, decoded)
    os.makedirs(out, exist_ok=True)
    for k, v in data.items():
        with open(os.path.join(out, f"depth-{k}.webp"), "wb") as f:
            f.write(v)
    total = sum(len(v) for v in data.values())
    import numpy as np
    report = {"still": os.path.abspath(still_path), "size": list(still.size), "layers": n, "mask": os.path.abspath(mask) if mask else "heuristic",
              "band": band, "weights": {k: WEIGHTS[k] for k in data},
              "share": {name: round(float((labels == k).mean()), 3) for k, name in ((0, "background"), (1, "mid"), (2, "fg"))},
              "bytes": {k: len(v) for k, v in data.items()}, "total_bytes": total, "base64_bytes": sum(4 * ((len(v) + 2) // 3) for v in data.values()),
              "recompose": {"max_diff": worst, "pixels_off": px}, "max_bytes": max_bytes}
    with open(os.path.join(out, "depth-layers.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    with open(os.path.join(out, "depth-stack.html"), "w", encoding="utf-8") as f:
        f.write(snippet(data, still.size))
    ok = worst == 0 and total <= max_bytes
    return ok, report


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("still")
    ap.add_argument("--out", required=True)
    ap.add_argument("--layers", type=int, choices=(2, 3), default=2)
    ap.add_argument("--mask", help="greyscale, the still's size: black background, mid grey middle ground, white foreground")
    ap.add_argument("--band", type=int, default=8, help="px of fill under each moving layer's edge (≥ the runtime's 6 px cap)")
    ap.add_argument("--max-bytes", type=int, default=600000)
    ap.add_argument("--check", action="store_true", help="print the recomposition proof (every run checks it)")
    a = ap.parse_args()
    try:
        ok, r = run(a.still, a.out, a.layers, a.mask, max(6, a.band), a.max_bytes)
    except (OSError, ValueError) as e:
        print(f"depth_layers: {e}", file=sys.stderr)
        return 2
    print(f"depth_layers: {len(r['bytes'])} layers in {os.path.abspath(a.out)}  ·  "
          + ", ".join(f"{k} {v:,} B" for k, v in r["bytes"].items())
          + f"  ·  total {r['total_bytes']:,} B ({r['base64_bytes']:,} as base64)  ·  share fg {r['share']['fg']:.0%} mid {r['share']['mid']:.0%}")
    print(f"depth_layers: recomposed over the still: max difference {r['recompose']['max_diff']}, {r['recompose']['pixels_off']} pixel(s) off"
          + ("  — EXACT" if r["recompose"]["max_diff"] == 0 else "  — NOT exact: refused"))
    if a.layers == 3:
        print("depth_layers: 3 layers, as asked: about twice the weight of the default 2 (choreograph.py warns past 600 KB a slide)")
    if r["total_bytes"] > a.max_bytes:
        print(f"depth_layers: {r['total_bytes']:,} B is over --max-bytes {a.max_bytes:,}: refused (a smaller still, or a mask with less foreground)", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
