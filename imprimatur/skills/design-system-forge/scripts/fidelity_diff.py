#!/usr/bin/env python3
"""
fidelity_diff.py — does a forged template RESEMBLE the source slide it was modelled on?

Forge acceptance proves rules (templates pass, the off-brand fixture fails), not resemblance.
This script puts a number on resemblance, per region, so "it looks like their deck" stops
being an opinion. A template and its source slide never carry the same words, so it is
calibrated for resemblance, not pixel equality:

  1. Shape first. Aspect ratio and the horizontal BANDS of each page (runs of rows that
     share a ground colour: a header bar, a dark footer strip, a full-bleed panel) are
     compared before any pixel is: band count, ground colour and boundary offsets in canvas px.
  2. Then per named region (default: header, body-left, body-right, footer; or your own in
     --regions), never one global number:
       structure   SSIM on grayscale blurred to ~2 % of the width, so a line of text is a
                   blob with a position and a weight rather than letters; best of a small
                   translation search (±1.5 % of the canvas)
       layout      overlap of the blurred ink masks — where the content sits; SSIM alone
                   scores a near-empty region ~1 whatever it holds
       colour     ΔE (CIE76) of the region's ground, and of its palette (the colours
                   covering ≥ 3 % of the region, each matched to the nearest on the other side)
       alignment   the bounding box of the region's ink (anything ≥ 15 ΔE off its ground) on
                   each side; per axis the best-holding anchor (left / right / centre, top /
                   bottom / middle), the larger of the two in canvas px
     and a verdict: match / drift / missing (the source has ink there, the candidate none).
  3. Paired crops of every region on one contact sheet, and a numbered "differs from source"
     table. Each row is open, accepted (with the reason, from --ledger) or fixed (was open in
     the ledger, matches now). The updated ledger is written next to the report.

It is a REPORT, not a gate: exit 0 whatever it finds (--fail-on-open exits 1 while a row is
open), until thresholds are proven on a real forge run.

Sources (see forge_render.py): an image, `deck.pdf#N` (a .pptx is exported to PDF first),
or an HTML slide rendered at the pack canvas.

    fidelity_diff.py --source deck.pdf#4 --candidate pack/templates/03-two-column.html --out fid/
    fidelity_diff.py --pairs pairs.json --out fid/          # [{"source", "candidate", "label"}]
    fidelity_diff.py --source before.png --candidate after.png --out fid/   # foreign-deck restyle
    fidelity_diff.py --calibrate packs/a packs/b packs/c --out cal/       # the calibration table

Pure numpy + Pillow: requirements.txt has no image-metrics library (no scikit-image), so SSIM,
the blur and ΔE are implemented here.
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forge_render  # noqa: E402

ANALYSIS_W = 640
DEFAULT_REGIONS = [
    {"name": "header", "box": [0.0, 0.0, 1.0, 0.2]},
    {"name": "body-left", "box": [0.0, 0.2, 0.5, 0.85]},
    {"name": "body-right", "box": [0.5, 0.2, 1.0, 0.85]},
    {"name": "footer", "box": [0.0, 0.85, 1.0, 1.0]},
]
# Thresholds, set on the calibration in references/extraction.md § Fidelity (three public
# packs: a template against itself, against itself with every letter changed, against the
# same-role template of another pack, against its pack's off-brand fixture). Constants, not
# flags: move them only with a new calibration table.
MATCH_STRUCTURE = 0.80    # blurred SSIM at or above
MATCH_COLOUR = 12.0       # palette ΔE at or below
MATCH_GROUND = 10.0       # ground ΔE at or below
MATCH_ALIGN = 0.06        # largest ink-box anchor offset, as a fraction of the canvas width
MATCH_LAYOUT = 0.60       # ink overlap (soft Dice of the blurred ink masks) at or above
INK_DE = 15.0             # a pixel this far from its region's ground is ink
MISSING_INK = 0.002       # candidate ink coverage below this where the source has ≥ 10x more


# ── colour ────────────────────────────────────────────────────────────────────
def rgb_to_lab(arr):
    a = arr.astype(np.float64) / 255.0
    a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = a @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def hexof(rgb):
    return "#%02X%02X%02X" % tuple(int(round(c)) for c in rgb)


def palette(rgb, min_share=0.03, k=6):
    """[(rgb mean, share)] of the colour buckets covering ≥ min_share of the area."""
    flat = rgb.reshape(-1, 3).astype(np.int64)
    keys = (flat[:, 0] // 16) * 256 + (flat[:, 1] // 16) * 16 + flat[:, 2] // 16
    uniq, inv, counts = np.unique(keys, return_inverse=True, return_counts=True)
    order = np.argsort(-counts)
    out = []
    for idx in order[:k]:
        share = counts[idx] / len(flat)
        if share < min_share and out:
            break
        out.append((flat[inv == idx].mean(0), float(share)))
    return out


def palette_distance(pa, pb):
    if not pa or not pb:
        return 100.0
    la = rgb_to_lab(np.array([c for c, _ in pa]))
    lb = rgb_to_lab(np.array([c for c, _ in pb]))
    d_ab = np.sqrt(((la[:, None, :] - lb[None, :, :]) ** 2).sum(-1))
    wa = np.array([s for _, s in pa])
    wb = np.array([s for _, s in pb])
    # symmetric: each side's colours matched to the nearest on the other, area-weighted
    return float(((d_ab.min(1) * wa).sum() / wa.sum() + (d_ab.min(0) * wb).sum() / wb.sum()) / 2)


# ── structure ─────────────────────────────────────────────────────────────────
def gauss_kernel(sigma):
    r = max(1, int(3 * sigma))
    x = np.arange(-r, r + 1)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    return k / k.sum()


def blur(img, sigma):
    k = gauss_kernel(sigma)
    pad = len(k) // 2
    p = np.pad(img, pad, mode="edge")
    p = np.apply_along_axis(lambda r: np.convolve(r, k, mode="valid"), 1, p)
    return np.apply_along_axis(lambda c: np.convolve(c, k, mode="valid"), 0, p)


def ssim(a, b):
    """Mean SSIM of two grayscale arrays (0-255), Gaussian window σ=1.5 (Wang et al. 2004)."""
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mu_a, mu_b = blur(a, 1.5), blur(b, 1.5)
    va = blur(a * a, 1.5) - mu_a ** 2
    vb = blur(b * b, 1.5) - mu_b ** 2
    cov = blur(a * b, 1.5) - mu_a * mu_b
    s = ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))
    return float(s.mean())


def shifted_ssim(a, b, max_shift):
    """Best SSIM over integer shifts of b within ±max_shift (compared on the overlap)."""
    best = -1.0
    steps = sorted({0, max_shift // 2, max_shift, -max_shift // 2, -max_shift})
    h, w = a.shape
    for dy in steps:
        for dx in steps:
            ya, yb = max(0, dy), max(0, -dy)
            xa, xb = max(0, dx), max(0, -dx)
            hh, ww = h - abs(dy), w - abs(dx)
            if hh < 8 or ww < 8:
                continue
            best = max(best, ssim(a[ya:ya + hh, xa:xa + ww], b[yb:yb + hh, xb:xb + ww]))
    return best


# ── regions ───────────────────────────────────────────────────────────────────
def ground_and_ink(rgb):
    pal = palette(rgb, 0.0, 1)
    ground = pal[0][0] if pal else np.array([255, 255, 255])
    lab = rgb_to_lab(rgb)
    gl = rgb_to_lab(np.array([ground]))[0]
    ink = np.sqrt(((lab - gl) ** 2).sum(-1)) >= INK_DE
    return ground, ink


def ink_box(ink):
    ys, xs = np.nonzero(ink)
    if len(xs) == 0:
        return None
    h, w = ink.shape
    return [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]


def bands(rgb, de=8.0, min_rows=0.02):
    """Horizontal bands: runs of rows whose median colour stays within `de` of the run's
    first row. Returns [{y0, y1, hex}] in fractions of the height; short runs merge up."""
    h = rgb.shape[0]
    med = np.median(rgb, axis=1)
    lab = rgb_to_lab(med)
    out, start = [], 0
    for y in range(1, h + 1):
        if y == h or np.sqrt(((lab[y] - lab[start]) ** 2).sum()) > de:
            out.append([start, y])
            start = y
    merged = []
    for s, e in out:
        if merged and (e - s) < min_rows * h:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [{"y0": round(s / h, 4), "y1": round(e / h, 4), "hex": hexof(np.median(med[s:e], 0))}
            for s, e in merged]


def compare_bands(bs, bc, canvas_h):
    edges_s = [b["y1"] for b in bs[:-1]]
    edges_c = [b["y1"] for b in bc[:-1]]
    offsets = [round(min((abs(e - f) for f in edges_c), default=1.0) * canvas_h) for e in edges_s]
    return {"source": len(bs), "candidate": len(bc), "edge_offsets_px": offsets,
            "max_offset_px": max(offsets) if offsets else 0}


def ink_overlap(ink_a, ink_b, sigma, max_shift):
    """Where the content sits, independent of what it says: 1 - the normalised L1 distance
    between the two ink masks blurred to ~2 % of the width (a soft Dice), best of the same
    small shift search. Both regions empty -> 1.0.

    SSIM alone is not enough: on a mostly empty region the blurred page has almost no
    variance and SSIM sits near 1 whatever the content (measured: 8 of 35 cross-pack pairs of
    light templates matched in every region on SSIM, ground and offset alone)."""
    da, db = blur(ink_a.astype(np.float64), sigma), blur(ink_b.astype(np.float64), sigma)
    if da.sum() + db.sum() < 1e-6 * da.size:
        return 1.0
    best = 0.0
    h, w = da.shape
    steps = sorted({0, max_shift // 2, max_shift, -max_shift // 2, -max_shift})
    for dy in steps:
        for dx in steps:
            ya, yb, xa, xb = max(0, dy), max(0, -dy), max(0, dx), max(0, -dx)
            hh, ww = h - abs(dy), w - abs(dx)
            a, b = da[ya:ya + hh, xa:xa + ww], db[yb:yb + hh, xb:xb + ww]
            s = a.sum() + b.sum()
            if s > 0:
                best = max(best, 1 - np.abs(a - b).sum() / s)
    return float(best)


def region_metrics(src, cand, box, canvas_w):
    h, w = src.shape[:2]
    x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    a, b = src[y0:y1, x0:x1], cand[y0:y1, x0:x1]
    sigma = max(1.0, 0.02 * w)
    ga = blur(a.astype(np.float64).mean(-1), sigma)
    gb = blur(b.astype(np.float64).mean(-1), sigma)
    structure = shifted_ssim(ga, gb, max(2, int(0.015 * w)))
    pa, pb = palette(a), palette(b)
    colour = palette_distance(pa, pb)
    gnd_a, ink_a = ground_and_ink(a)
    gnd_b, ink_b = ground_and_ink(b)
    ground = float(np.sqrt(((rgb_to_lab(np.array([gnd_a]))[0] - rgb_to_lab(np.array([gnd_b]))[0]) ** 2).sum()))
    layout = ink_overlap(ink_a, ink_b, sigma, max(2, int(0.015 * w)))
    cov_a, cov_b = float(ink_a.mean()), float(ink_b.mean())
    ba, bb = ink_box(ink_a), ink_box(ink_b)
    if ba and bb:
        # Content length moves the trailing edges of a text block (a longer line, one more
        # wrapped line), so a block counts as aligned when ANY anchor holds on each axis:
        # left, right or centre; top, bottom or middle. A block that moved shifts all three.
        # Measured: comparing all four edges flagged 4 of 72 regions of a template against
        # itself with every letter changed (quote and closing slides, up to 534 px).
        rw = (x1 - x0) / w
        rh = (y1 - y0) / h * h / w
        dx = min(abs(ba[0] - bb[0]), abs(ba[2] - bb[2]), abs((ba[0] + ba[2]) - (bb[0] + bb[2])) / 2) * rw
        dy = min(abs(ba[1] - bb[1]), abs(ba[3] - bb[3]), abs((ba[1] + ba[3]) - (bb[1] + bb[3])) / 2) * rh
        off = max(dx, dy)
    else:
        off = 0.0 if not ba and not bb else 1.0
    if cov_a >= 10 * MISSING_INK and cov_b < MISSING_INK:
        verdict = "missing"
    elif (structure >= MATCH_STRUCTURE and layout >= MATCH_LAYOUT and colour <= MATCH_COLOUR
          and ground <= MATCH_GROUND and off <= MATCH_ALIGN):
        verdict = "match"
    else:
        verdict = "drift"
    why = []
    if structure < MATCH_STRUCTURE:
        why.append(f"structure {structure:.2f} < {MATCH_STRUCTURE}")
    if layout < MATCH_LAYOUT:
        why.append(f"ink layout {layout:.2f} < {MATCH_LAYOUT}")
    if colour > MATCH_COLOUR:
        why.append(f"palette ΔE {colour:.1f} > {MATCH_COLOUR:g}")
    if ground > MATCH_GROUND:
        why.append(f"ground {hexof(gnd_a)} vs {hexof(gnd_b)} (ΔE {ground:.1f})")
    if off > MATCH_ALIGN:
        why.append(f"content block offset {round(off * canvas_w)} px")
    if verdict == "missing":
        why.insert(0, f"source ink {cov_a:.1%}, candidate {cov_b:.2%}")
    return {"structure": round(structure, 3), "layout": round(layout, 3),"colour_de": round(colour, 1), "ground_de": round(ground, 1),
            "ground": [hexof(gnd_a), hexof(gnd_b)], "align_px": round(off * canvas_w),
            "ink": [round(cov_a, 4), round(cov_b, 4)], "verdict": verdict, "why": "; ".join(why)}


# ── one pair ──────────────────────────────────────────────────────────────────
def compare(src_img, cand_img, regions, canvas):
    """Both images -> metrics dict. Heights and bands before pixels."""
    sa = src_img.width / src_img.height
    ca = cand_img.width / cand_img.height
    ah = round(ANALYSIS_W / sa)
    src = np.asarray(src_img.convert("RGB").resize((ANALYSIS_W, ah), Image.LANCZOS))
    cand = np.asarray(cand_img.convert("RGB").resize((ANALYSIS_W, ah), Image.LANCZOS))
    shape = {"source_px": [src_img.width, src_img.height], "candidate_px": [cand_img.width, cand_img.height],
             "aspect": [round(sa, 4), round(ca, 4)], "aspect_mismatch": abs(sa - ca) / sa > 0.02}
    b = compare_bands(bands(src), bands(cand), canvas[1])
    rows = []
    for r in regions:
        m = region_metrics(src, cand, r["box"], canvas[0])
        rows.append(dict(name=r["name"], box=r["box"], **m))
    return {"shape": shape, "bands": b, "regions": rows, "_arrays": (src_img, cand_img)}


# ── output ────────────────────────────────────────────────────────────────────
def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def contact_sheet(results, path, crop_h=200, crop_w=640):
    rows = []
    for res in results:
        s_img, c_img = res["_arrays"]
        for r in res["regions"]:
            x0, y0, x1, y1 = r["box"]
            crops = []
            for img in (s_img, c_img.resize(s_img.size)):
                w, h = img.size
                c = img.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
                k = min(crop_w / max(1, c.width), crop_h / max(1, c.height))
                crops.append(c.resize((max(1, int(c.width * k)), max(1, int(c.height * k)))))
            rows.append((f"{res['label']} · {r['name']}", r, crops))
    if not rows:
        return
    label_w = 300
    sheet = Image.new("RGB", (label_w + 2 * crop_w + 30, len(rows) * (crop_h + 16) + 10), "white")
    d = ImageDraw.Draw(sheet)
    f, fs = _font(16), _font(13)
    colour = {"match": (26, 127, 55), "drift": (180, 105, 14), "missing": (200, 30, 30)}
    for i, (name, r, (a, b)) in enumerate(rows):
        y = 8 + i * (crop_h + 16)
        d.text((8, y), f"{i + 1}. {name}", fill=(20, 20, 20), font=f)
        d.text((8, y + 24), r["verdict"].upper(), fill=colour[r["verdict"]], font=f)
        d.text((8, y + 48), f"structure {r['structure']:.2f}  layout {r['layout']:.2f}", fill=(60, 60, 60), font=fs)
        d.text((8, y + 66), f"palette dE {r['colour_de']}  ground dE {r['ground_de']}", fill=(60, 60, 60), font=fs)
        d.text((8, y + 84), f"offset {r['align_px']} px", fill=(60, 60, 60), font=fs)
        d.text((8, y + 110), "source | candidate", fill=(120, 120, 120), font=fs)
        for j, c in enumerate((a, b)):
            x = label_w + j * (crop_w + 10)
            sheet.paste(c, (x, y))
            d.rectangle([x - 1, y - 1, x + c.width, y + c.height], outline=(190, 190, 190))
    sheet.save(path)


def differs_rows(results, ledger):
    """Numbered rows: every region that does not match, and every ledger row that now does."""
    rows = []
    for res in results:
        if res["shape"]["aspect_mismatch"]:
            key = f"{res['label']}::aspect"
            prior = ledger.get(key, {})
            rows.append({"key": key, "what": f"aspect {res['shape']['aspect'][0]} vs {res['shape']['aspect'][1]}",
                         "verdict": "drift", "status": "accepted" if prior.get("status") == "accepted" else "open",
                         "reason": prior.get("reason", "")})
        for r in res["regions"]:
            key = f"{res['label']}::{r['name']}"
            prior = ledger.get(key, {})
            if r["verdict"] == "match":
                if prior and prior.get("status") in ("open", "fixed"):
                    rows.append({"key": key, "what": "now matches", "verdict": "match", "status": "fixed",
                                 "reason": prior.get("reason") or f"structure {r['structure']:.2f}, "
                                                                   f"palette ΔE {r['colour_de']}"})
                continue
            status = "accepted" if prior.get("status") == "accepted" else "open"
            rows.append({"key": key, "what": r["why"] or r["verdict"], "verdict": r["verdict"],
                         "status": status, "reason": prior.get("reason", "") if status == "accepted" else ""})
    return rows


def write_report(results, out, ledger_in):
    os.makedirs(out, exist_ok=True)
    ledger = {}
    if ledger_in and os.path.isfile(ledger_in):
        ledger = json.load(open(ledger_in, encoding="utf-8"))
    contact_sheet(results, os.path.join(out, "contact-sheet.png"))
    rows = differs_rows(results, ledger)
    md = ["# Fidelity report", "",
          "Resemblance, not pixel equality: structure is SSIM on a blurred page, colour is ΔE of "
          "ground and palette, alignment is the ink block's largest edge offset. A report, not "
          "a gate. Paired crops: `contact-sheet.png`.", ""]
    for res in results:
        sh, bd = res["shape"], res["bands"]
        md += [f"## {res['label']}", "", f"- source: `{res['source']}` {sh['source_px'][0]}x{sh['source_px'][1]}",
               f"- candidate: `{res['candidate']}` {sh['candidate_px'][0]}x{sh['candidate_px'][1]}",
               f"- aspect {sh['aspect'][0]} vs {sh['aspect'][1]}" + ("  **mismatch**" if sh["aspect_mismatch"] else ""),
               f"- bands: {bd['source']} in the source, {bd['candidate']} in the candidate; "
               f"largest band-edge offset {bd['max_offset_px']} px", "",
               "| region | verdict | structure | layout | palette ΔE | ground ΔE | offset px |",
               "|---|---|---|---|---|---|---|"]
        for r in res["regions"]:
            md.append(f"| {r['name']} | {r['verdict']} | {r['structure']:.2f} | {r['layout']:.2f} | {r['colour_de']} | "
                      f"{r['ground_de']} | {r['align_px']} |")
        md.append("")
    md += ["## Differs from source", ""]
    if rows:
        md += ["| # | where | what differs | verdict | status | reason |", "|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            md.append(f"| {i} | {r['key']} | {r['what']} | {r['verdict']} | {r['status']} | {r['reason']} |")
        md += ["", "Mark a row accepted by giving it a reason in the ledger "
               "(`{\"<where>\": {\"status\": \"accepted\", \"reason\": \"…\"}}`) and re-run with "
               "`--ledger`; a row that later matches is marked fixed."]
    else:
        md.append("Nothing differs: every region matches.")
    open(os.path.join(out, "report.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    new_ledger = {r["key"]: {"status": r["status"], "reason": r["reason"], "what": r["what"]} for r in rows}
    json.dump(new_ledger, open(os.path.join(out, "ledger.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    clean = [{k: v for k, v in res.items() if not k.startswith("_")} for res in results]
    json.dump({"results": clean, "differs": rows}, open(os.path.join(out, "report.json"), "w", encoding="utf-8"),
              indent=2, ensure_ascii=False)
    return rows


# ── calibration ───────────────────────────────────────────────────────────────
ROLE_KEYS = {"cover": ["01-cover", "01-title"], "section": ["divider", "-section"],
             "two-column": ["two-column"], "quote": ["-quote"], "timeline": ["timeline"],
             "closing": ["-clos"]}
# Every letter and digit replaced (same length, same case), so content differs and layout holds.
MUTATE_TEXT_JS = r"""
() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const rot = (c) => /[a-z]/.test(c) ? String.fromCharCode((c.charCodeAt(0) - 97 + 7) % 26 + 97)
          : /[A-Z]/.test(c) ? String.fromCharCode((c.charCodeAt(0) - 65 + 7) % 26 + 65)
          : /[0-9]/.test(c) ? String((+c + 3) % 10) : c;
  let n; while ((n = w.nextNode())) { if (n.parentElement && /SCRIPT|STYLE/.test(n.parentElement.tagName)) continue;
    n.textContent = n.textContent.split('').map(rot).join(''); } }
"""


def role_template(pack, role):
    stems = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(pack, "templates", "*.html")))
    for key in ROLE_KEYS[role]:
        for s in stems:
            if key in s and "grid" not in s:
                return os.path.join(pack, "templates", s + ".html")
    return None


def calibrate(packs, out):
    rows = []
    with forge_render.Renderer() as r:
        cache = {}

        renders = os.path.join(out, "renders")
        os.makedirs(renders, exist_ok=True)

        def img(path, mutate=False):
            # renders are kept in <out>/renders so a re-calibration after a threshold change
            # re-scores without re-rendering (delete the folder after changing a template)
            key = (path, mutate)
            if key not in cache:
                png = os.path.join(renders, os.path.basename(os.path.dirname(os.path.dirname(path)) if
                                                             "templates" in path else os.path.dirname(path))
                                   + "-" + os.path.basename(path)[:-5] + ("-mutated" if mutate else "") + ".png")
                if os.path.isfile(png):
                    cache[key] = Image.open(png).convert("RGB")
                else:
                    cache[key] = forge_render.load_image(path, forge_render.pack_canvas(forge_render.pack_of(path)),
                                                         r, MUTATE_TEXT_JS if mutate else None)
                    cache[key].save(png)
            return cache[key]

        for pack in packs:
            canvas = forge_render.pack_canvas(pack)
            fixture = os.path.join(pack, "off-brand-fixture.html")
            for role in ROLE_KEYS:
                t = role_template(pack, role)
                if not t:
                    continue
                cases = [("self", t, False), ("self, every letter changed", t, True)]
                for other in packs:
                    if other != pack:
                        o = role_template(other, role)
                        if o:
                            cases.append((f"same role, {os.path.basename(other)}", o, False))
                if os.path.isfile(fixture):
                    cases.append(("off-brand fixture", fixture, False))
                for kind, cand, mut in cases:
                    res = compare(img(t), img(cand, mut), DEFAULT_REGIONS, canvas)
                    for reg in res["regions"]:
                        rows.append({"pack": os.path.basename(pack), "role": role, "template": os.path.basename(t),
                                     "case": kind.split(",")[0] if kind.startswith("same role") else kind,
                                     "against": os.path.basename(cand), "region": reg["name"],
                                     **{k: reg[k] for k in ("structure", "layout", "colour_de", "ground_de", "align_px", "verdict")}})
    os.makedirs(out, exist_ok=True)
    json.dump(rows, open(os.path.join(out, "calibration.json"), "w"), indent=2)
    summary = {}
    for row in rows:
        s = summary.setdefault(row["case"], {"n": 0, "match": 0, "drift": 0, "missing": 0, "structure": []})
        s["n"] += 1
        s[row["verdict"]] += 1
        s["structure"].append(row["structure"])
    print(f"{'case':<28} {'regions':>7} {'match':>6} {'drift':>6} {'missing':>7}  structure min/median")
    for case, s in summary.items():
        st = sorted(s["structure"])
        print(f"{case:<28} {s['n']:>7} {s['match']:>6} {s['drift']:>6} {s['missing']:>7}  "
              f"{st[0]:.2f} / {st[len(st) // 2]:.2f}")
    # per pair: a pair counts as resembling when every region matches
    pairs = {}
    for row in rows:
        k = (row["pack"], row["role"], row["case"], row["against"])
        pairs.setdefault(k, []).append(row["verdict"])
    by_case = {}
    for (pack, role, case, against), vs in pairs.items():
        c = by_case.setdefault(case, [0, 0])
        c[0] += 1
        c[1] += all(v == "match" for v in vs)
    for case, (n, ok) in by_case.items():
        print(f"  pairs '{case}': {ok}/{n} match in every region")
    return rows


def main():
    ap = argparse.ArgumentParser(description="Per-region resemblance of a template to its source slide.")
    ap.add_argument("--source")
    ap.add_argument("--candidate")
    ap.add_argument("--label", default=None)
    ap.add_argument("--pairs", help="JSON list of {source, candidate, label}")
    ap.add_argument("--regions", help="JSON {\"regions\": [{\"name\", \"box\": [x0,y0,x1,y1] fractions}]}")
    ap.add_argument("--size", help="Render HTML at WxH (default: the candidate's pack canvas, else 1920x1080)")
    ap.add_argument("--ledger", help="A previous ledger.json: accepted rows keep their reason, open rows "
                                     "that now match are marked fixed")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fail-on-open", action="store_true")
    ap.add_argument("--calibrate", nargs="+", metavar="PACK")
    args = ap.parse_args()

    if args.calibrate:
        calibrate([os.path.abspath(p) for p in args.calibrate], args.out)
        return
    if args.pairs:
        pairs = json.load(open(args.pairs, encoding="utf-8"))
    elif args.source and args.candidate:
        pairs = [{"source": args.source, "candidate": args.candidate, "label": args.label}]
    else:
        ap.error("give --source and --candidate, --pairs, or --calibrate")
    regions = DEFAULT_REGIONS
    if args.regions:
        regions = json.load(open(args.regions, encoding="utf-8"))["regions"]
    results = []
    with forge_render.Renderer() as r:
        for i, p in enumerate(pairs, 1):
            if args.size:
                size = tuple(int(x) for x in args.size.lower().split("x"))
            else:
                pk = forge_render.pack_of(p["candidate"]) if p["candidate"].lower().endswith(".html") else None
                size = forge_render.pack_canvas(pk) if pk else (1920, 1080)
            s_img = forge_render.load_image(p["source"], size, r)
            c_img = forge_render.load_image(p["candidate"], size, r)
            res = compare(s_img, c_img, regions, size)
            res.update(label=p.get("label") or f"pair {i}", source=p["source"], candidate=p["candidate"])
            results.append(res)
    rows = write_report(results, args.out, args.ledger)
    for res in results:
        print(f"{res['label']}: " + ", ".join(f"{r['name']} {r['verdict']} (ssim {r['structure']:.2f}, "
                                              f"layout {r['layout']:.2f}, ΔE {r['colour_de']}, "
                                              f"{r['align_px']} px)" for r in res["regions"])
              + f"; bands {res['bands']['source']}/{res['bands']['candidate']}, "
                f"edge offset ≤ {res['bands']['max_offset_px']} px")
    n_open = sum(1 for r in rows if r["status"] == "open")
    print(f"differs from source: {len(rows)} row(s) — {n_open} open, "
          f"{sum(1 for r in rows if r['status'] == 'accepted')} accepted, "
          f"{sum(1 for r in rows if r['status'] == 'fixed')} fixed -> {os.path.join(args.out, 'report.md')}")
    sys.exit(1 if (args.fail_on_open and n_open) else 0)


if __name__ == "__main__":
    main()
