#!/usr/bin/env python3
"""Cover depth layers (H14): the forge's split recomposes the still exactly, and the idle
`depth-drift` is the static slide at every rest.

    python3 scripts/test_depth_drift.py [--keep DIR] [--no-browser]

Checks
  split     depth_layers.py on a synthetic 1600 × 900 still: 3 layers (patch, mid, fg) written,
            every one the still's size; the files decoded and laid over the still at offset 0
            give the still back pixel for pixel (max difference 0) — with the heuristic and with
            an explicit mask, whose regions it follows exactly; the same layers saved lossy
            (WebP q80) do NOT recompose (the proof can fail); the patch is only a thin band
  plan      choreograph.depth_idle: nothing unless the pack opts in (motion.coverDepth), nothing
            on a slide without the stack, refused by name on a slide that is not the cover or the
            close, the travel capped at DEPTH_MAX_PX whatever the pack asks
  runtime   a cover with the stack (still and layers 1:1) and the idle drift: at idle time 0, half
            a period, a period and the end the frame equals the static render (MAE 0) and the
            layers carry no inline transform or display (the static DOM); a quarter period in
            the layers are on show and moved, the heaviest by at most 6 px and more than the
            lighter one; the same t from any earlier frame gives the same offsets; the layers
            shown at offset 0 by hand recompose the still in the browser (MAE 0); toEnd puts
            every attribute back as authored; ?static=1 never shows a layer
Needs numpy and Pillow; the runtime part needs Playwright (skipped without it, or --no-browser).
"""
import argparse
import base64
import io
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PLUGIN, "skills", "design-system-forge", "scripts"))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[:500]}"))


def synthetic_still(w=1600, h=900):
    """A sky gradient, a soft hill, a detailed subject low in the frame, a little texture."""
    import numpy as np
    from PIL import Image, ImageDraw
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    r = (40 + 60 * y + 10 * x) * np.ones((h, w))
    g = (70 + 80 * y) * np.ones((h, w))
    b = (140 - 40 * y + 20 * x) * np.ones((h, w))
    rng = np.random.RandomState(7)
    img = np.clip(np.stack([r, g, b], -1) + rng.normal(0, 0.6, (h, w, 3)).round(), 0, 255).astype(np.uint8)
    im = Image.fromarray(img, "RGB")
    d = ImageDraw.Draw(im)
    d.ellipse([-200, int(h * 0.55), w + 200, int(h * 1.6)], fill=(46, 84, 60))
    for k in range(9):                       # the subject: a cluster of striped discs
        cx, cy, rr = 500 + k * 70, int(h * 0.72) + (k % 3) * 30, 60 + (k % 4) * 10
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(200 - k * 10, 120 + k * 8, 60))
        for s in range(-rr, rr, 12):
            d.line([cx - rr, cy + s, cx + rr, cy + s + 6], fill=(240, 220, 180), width=2)
    return im


SLIDE = ('<h1 class="b" style="top:40px;margin:0">A cover that breathes</h1>'
         '<div data-depth-stack style="position:absolute;left:160px;top:150px;width:1600px;height:900px">'
         '<img data-hero-still alt="" src="{still}" style="display:block;width:1600px;height:900px">{layers}</div>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    import numpy as np
    from PIL import Image
    import depth_layers as dl
    import choreograph
    root = a.keep or tempfile.mkdtemp(prefix="depth-drift-")
    os.makedirs(root, exist_ok=True)
    try:
        still = synthetic_still()
        sp = os.path.join(root, "still.png")
        still.save(sp)
        # ── split ──
        ok, r = dl.run(sp, os.path.join(root, "auto"), n=3)
        files = {k: Image.open(os.path.join(root, "auto", f"depth-{k}.webp")).convert("RGBA") for k in ("patch", "mid", "fg")}
        check("split: three lossless layers, each the still's size, recompose it exactly (max difference 0)",
              ok and all(f.size == still.size for f in files.values()) and dl.exact(still, files) == (0, 0) and r["recompose"]["max_diff"] == 0, r)
        alpha = {k: np.asarray(f)[..., 3] for k, f in files.items()}
        check("split: every layer pixel is all there or not there (alpha 0 or 255), mid and fg never overlap",
              all(set(np.unique(v)) <= {0, 255} for v in alpha.values()) and not ((alpha["mid"] > 0) & (alpha["fg"] > 0)).any())
        band = float((alpha["patch"] > 0).mean())
        check("split: the patch is a thin band under the moving layers' edges (< 15 % of the frame), always under a layer",
              0 < band < 0.15 and not ((alpha["patch"] > 0) & (alpha["mid"] == 0) & (alpha["fg"] == 0)).any(), band)
        lossy = {}
        for k, f in files.items():
            buf = io.BytesIO(); f.save(buf, "WEBP", quality=80); lossy[k] = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")
        check("split: the same layers saved lossy (WebP q80) do not recompose — the proof can fail", dl.exact(still, lossy)[0] > 0, dl.exact(still, lossy))
        mask = Image.new("L", still.size, 0)
        from PIL import ImageDraw
        md = ImageDraw.Draw(mask)
        md.rectangle([0, 500, 1600, 900], fill=128)
        md.ellipse([400, 520, 1200, 880], fill=255)
        mp = os.path.join(root, "mask.png"); mask.save(mp)
        ok2, r2 = dl.run(sp, os.path.join(root, "mask"), n=3, mask=mp)
        fm = {k: Image.open(os.path.join(root, "mask", f"depth-{k}.webp")).convert("RGBA") for k in ("patch", "mid", "fg")}
        mk = np.asarray(mask)
        check("split: an explicit mask is followed exactly (white → fg, grey → mid) and recomposes exactly",
              ok2 and dl.exact(still, fm) == (0, 0) and ((np.asarray(fm["fg"])[..., 3] > 0) == (mk > 170)).all()
              and ((np.asarray(fm["mid"])[..., 3] > 0) == ((mk >= 85) & (mk <= 170))).all(), r2)
        html = open(os.path.join(root, "auto", "depth-stack.html"), encoding="utf-8").read()
        check("split: the stack snippet holds the three layers hidden, weighted, as data: URIs",
              len(re.findall(r'<img data-depth-layer="(patch|mid|fg)" data-depth-weight="[\d.]+" hidden', html)) == 3 and html.count("data:image/webp;base64,") == 3)
        # ── plan ──
        stack = '<div data-depth-stack><img data-depth-layer="fg" hidden src="x"></div>'
        d0 = choreograph.depth_idle({}, True, stack)
        d1 = choreograph.depth_idle({"coverDepth": True}, True, "<div>no stack</div>")
        d2 = choreograph.depth_idle({"coverDepth": True}, False, stack)
        d3 = choreograph.depth_idle({"coverDepth": {"px": 40, "cycles": 9}}, True, stack)
        check("plan: not without the pack's opt-in, not without the stack, refused by name off the cover / close, capped",
              d0[0] is None and "not opted in" in (d0[1] or "") and d1 == (None, None) and d2[0] is None and "refused" in (d2[1] or "")
              and d3[0] and d3[0]["effect"] == "depth-drift" and d3[0]["px"] == choreograph.DEPTH_MAX_PX and d3[0]["cycles"] == 4, (d0, d1, d2, d3))

        # the weight budget (wave 2): the layers of one slide over 600 KB decoded are warned about, under it nothing
        import base64 as b64
        def heavy(n_bytes, k=2):
            uri = b64.b64encode(b"\0" * n_bytes).decode()
            return '<div data-depth-stack>' + "".join(f'<img data-depth-layer="l{i}" hidden src="data:image/webp;base64,{uri}">' for i in range(k)) + '</div>'
        w_over = choreograph.depth_idle({"coverDepth": True}, True, heavy(310000))
        w_under = choreograph.depth_idle({"coverDepth": True}, True, heavy(290000))
        check("plan: a slide whose depth layers weigh over 600 KB (2 × 310 KB) still drifts and is warned about, by weight; 2 × 290 KB is not",
              w_over[0] and "WARNING" in (w_over[1] or "") and "620 KB" in (w_over[1] or "") and w_under[0] and w_under[1] is None,
              (w_over[1], w_under[1]))
        check("split: two layers by default, three only on request (--layers 3)",
              dl.run.__defaults__[0] == 2 and "default=2" in open(dl.__file__, encoding="utf-8").read(), dl.run.__defaults__)

        if a.no_browser:
            print("(runtime skipped: --no-browser)")
            return finish()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("(runtime skipped: playwright not installed)")
            return finish()
        # ── runtime ── the slide: still and layers 1:1, then the idle entry added to its spec
        import test_motion_harness as T
        uri = lambda p, mime: f"data:{mime};base64," + base64.b64encode(open(p, "rb").read()).decode()
        layers = "".join(f'<img data-depth-layer="{k}" data-depth-weight="{dl.WEIGHTS[k]:g}" hidden alt="" '
                         f'style="position:absolute;left:0;top:0;width:1600px;height:900px;pointer-events:none" '
                         f'src="{uri(os.path.join(root, "auto", f"depth-{k}.webp"), "image/webp")}">' for k in ("patch", "mid", "fg"))
        deck = os.path.join(root, "deck")
        shutil.rmtree(deck, ignore_errors=True)
        names, cho = T.build_scene_deck(deck, {"01-cover.html": SLIDE.format(still=uri(sp, "image/png"), layers=layers)}, {"v": 1, "slides": {}})
        path = os.path.join(deck, "01-cover.html")
        src = open(path, encoding="utf-8").read()
        m = re.search(r'(<script id="imprimatur-motion-spec" type="application/json">)(.*?)(</script>)', src, re.S)
        if not m:
            check("runtime: the slide was choreographed", False, (cho.stdout + cho.stderr)[-400:])
            return finish()
        spec = json.loads(m.group(2))
        period, cycles = 4.0, 2
        spec["idle"] = [{"effect": "depth-drift", "sel": "[data-depth-stack]", "px": 6, "dur": int(period * 1000), "cycles": cycles}]
        open(path, "w", encoding="utf-8").write(src[:m.start(2)] + json.dumps(spec) + src[m.end(2):])
        url = "file://" + path
        offs_js = """() => [...document.querySelectorAll('[data-depth-layer]')].map(e => {
            const t = getComputedStyle(e).transform, d = getComputedStyle(e).display; let x = 0, y = 0;
            if (t && t !== 'none') { const v = t.match(/-?[\\d.e]+/g).map(Number); x = v[4]; y = v[5]; }
            return {k: e.getAttribute('data-depth-layer'), x, y, shown: d !== 'none', inline: !!(e.style.transform || e.style.display)}; })"""
        attrs_js = "[...document.querySelectorAll('[data-depth-layer]')].map(e => [...e.attributes].map(a => a.name + '=' + a.value.slice(0, 40)).join(' '))"
        mae = lambda x, y: float(np.abs(np.asarray(x, dtype=np.int16) - np.asarray(y, dtype=np.int16)).mean())
        import motion_harness
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=motion_harness.FLAGS)
            pg = br.new_page(viewport={"width": 1920, "height": 1080})
            pg.goto(url + "?static=1", wait_until="load"); pg.wait_for_timeout(300)
            static = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
            st_offs = pg.evaluate(offs_js); attrs0 = pg.evaluate(attrs_js)
            # the layers shown at offset 0 by hand: the browser's own recomposition
            pg.evaluate("document.querySelectorAll('[data-depth-layer]').forEach(e => e.hidden = false)"); pg.wait_for_timeout(100)
            shown0 = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
            pg.goto(url, wait_until="load")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.tl && window.__imprimaturMotion.idle", timeout=20000)
            pg.evaluate("(() => { const m = window.__imprimaturMotion; m.tl.pause(); m.tl.progress(1); m.idle.pause(); })()")
            pg.wait_for_timeout(100)
            seek = lambda t: (pg.evaluate(f"void window.__imprimaturMotion.idle.time({t})"), pg.wait_for_timeout(60))
            rests, rest_offs = [], []
            for t in (0, period / 2, period, period * cycles):
                seek(t); rests.append(mae(static, Image.open(io.BytesIO(pg.screenshot())).convert("RGB")))
                rest_offs.append(pg.evaluate(offs_js))
            seek(period / 4); q = pg.evaluate(offs_js); qimg = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
            seek(period * 1.9); seek(period / 4); q2 = pg.evaluate(offs_js)
            pg.evaluate("window.__imprimaturMotion.toEnd()"); pg.wait_for_timeout(100)
            attrs1 = pg.evaluate(attrs_js)
            br.close()
        check("runtime: ?static=1 never shows a layer", st_offs and not any(o["shown"] for o in st_offs), st_offs)
        check("runtime: the layers shown at offset 0 recompose the still in the browser (MAE 0)", mae(static, shown0) == 0, mae(static, shown0))
        check("runtime: at idle 0, half a period, a period and the end the frame is the static frame (MAE 0) and the layers are the static DOM",
              all(x == 0 for x in rests) and all(not o["shown"] and not o["inline"] for offs in rest_offs for o in offs), (rests, rest_offs))
        by = {o["k"]: o for o in q}
        dist = {k: (v["x"] ** 2 + v["y"] ** 2) ** 0.5 for k, v in by.items()}
        check("runtime: a quarter period in, the layers are on show and moved — fg ≤ 6 px and further than mid, the patch still",
              all(o["shown"] for o in q) and 0 < dist["mid"] < dist["fg"] <= 6.0 + 1e-6 and dist["patch"] == 0 and mae(static, qimg) > 0, (q, dist))
        check("runtime: the same idle t from a later frame gives the same offsets (a function of time)", q == q2, (q, q2))
        check("runtime: toEnd puts every layer attribute back as authored", attrs1 == attrs0, (attrs0, attrs1))
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    return finish()


def finish():
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
