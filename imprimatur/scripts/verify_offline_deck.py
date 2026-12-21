#!/usr/bin/env python3
"""verify_offline_deck.py: prove an assembled deck FOLDER plays with no network, and that
going offline changed no pixel.

    python3 verify_offline_deck.py --deck-dir <deck> [--max-mae 1.0] [--json report.json]

The folder twin of skills/html-export/scripts/verify_html_export.py (same metric, same
threshold, same helpers). One chromium, launched the way a person's browser is (so motion.js
plays instead of going static). Checks, in order:

  1. the folder itself, no browser: every Tailwind slide is in its offline form, the
     stylesheet is what a fresh compile of today's slides gives (not stale), no slide
     names a URL a browser would fetch (deck_offline.status).
  2. reference: each slide turned back to its CDN form in a scratch copy and rendered
     statically WITH the network — the picture the deck had before it went offline.
     This pass is the only one that needs the network; --no-reference skips it and the
     report says the pixel comparison did not happen.
  3. every slide opened on its own with `?static=1`, network blocked: mean absolute
     channel difference against its reference (0–255, the check_motion.py metric).
  4. the viewer (index.html), network blocked, arrow keys 1 → N: the counter moves, a cut
     animates on every slide whose transition is not "none", each slide that carries a
     motion block PLAYS it (runtime not static, timeline built by a GSAP that came from
     the folder) to its end, and the end state matches the reference too. Then back to 1.
     A deck that opens with presenter steps on (deck-state `motion.steps: true`) is walked the
     way its presenter walks it: one more press per step on a stepped slide, forward and back
     (`step_presses` in the report).
     Then the presenter view: N opens a second window on the slide on stage, and a key pressed
     in it or in the deck moves both (verify_html_export.presenter_check).
  5. on one motion slide: `?t=` freezes the timeline at that second, and a reduced-motion
     browser gets the static slide.

Through 3–5 every request that is not a file inside the deck folder (or a data:/blob: URL)
is aborted and counted, and every console error and page error is counted. An error the CDN
twin throws too (a typo in a template's own script) is not the offline build's doing: it is
printed as a warning with the count, and does not fail this check; with --no-reference there
is no twin to ask, and every error fails. Exit 0 only when no request left the folder, no
error is new, and every picture is within --max-mae.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time
from urllib.parse import unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from charts_still import still_charts  # noqa: E402
sys.path.insert(0, os.path.join(PLUGIN, "skills", "html-export", "scripts"))
import deck_offline  # noqa: E402

W, H = 1920, 1080
LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled"]
NOT_WEBDRIVER = "Object.defineProperty(navigator,'webdriver',{get:()=>false})"


def url_of(path, query=""):
    return pathlib.Path(path).as_uri() + query


def deck_files(deck_dir):
    """(slide files, the viewer's config or None for the plain viewer)."""
    idx = deck_offline.read(os.path.join(deck_dir, "index.html"))
    m = re.search(r"window\.__DECK\s*=\s*(\{.*?\});\s*</script>", idx, re.S)
    if m:
        cfg = json.loads(m.group(1))
        return cfg["slides"], cfg
    m = re.search(r"const slides = \[(.*?)\];", idx, re.S)
    if not m:
        sys.exit("verify_offline_deck: index.html has no slide list (run assemble_deck.py first)")
    return re.findall(r"'([^']+)'", m.group(1)), None


def folder_bytes(path):
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(path) for f in fs)


def stable_shot(el, page, cap_ms=4000, gap_ms=150):
    """Screenshot once the picture has stopped changing (a chart library draws itself in over
    about a second, with or without a network)."""
    prev = el.screenshot()
    t0 = time.time()
    while (time.time() - t0) * 1000 < cap_ms:
        page.wait_for_timeout(gap_ms)
        cur = el.screenshot()
        if cur == prev:
            return cur
        prev = cur
    return prev


def make_twin(deck_dir, files, tmp):
    """The deck as it was before it went offline: slides in CDN form, everything else linked."""
    twin = os.path.join(tmp, "twin")
    os.makedirs(twin)
    for name in os.listdir(deck_dir):
        src = os.path.join(deck_dir, name)
        if name in files:
            with open(os.path.join(twin, name), "w", encoding="utf-8") as f:
                f.write(deck_offline.to_cdn(deck_offline.read(src)))
        elif name != deck_offline.VENDOR_DIR:
            os.symlink(src, os.path.join(twin, name))
    return twin


def references(browser, twin, files, twin_errors):
    ctx = browser.new_context(viewport={"width": W, "height": H})
    still_charts(ctx)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
    page = ctx.new_page()
    page.on("console", lambda m: twin_errors.add(m.text[:300]) if m.type == "error" else None)
    page.on("pageerror", lambda e: twin_errors.add("pageerror: " + str(e)[:300]))
    out = []
    for f in files:
        page.goto(url_of(os.path.join(twin, f), "?static=1"), wait_until="networkidle")
        if deck_offline.uses_tailwind(deck_offline.read(os.path.join(twin, f))):
            try:
                page.wait_for_function("() => [...document.querySelectorAll('style')].some(s => s.textContent.includes('--tw-'))",
                                       timeout=15000)
            except Exception:
                ctx.close()
                sys.exit(f"verify_offline_deck: the CDN twin of {f} never got its Tailwind stylesheet. The reference "
                         "pass needs the network; pass --no-reference to check requests and errors only.")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        out.append(stable_shot(page.query_selector("#slide"), page))
    ctx.close()
    return out


class Watch:
    """Aborts and records every request that leaves the deck folder; records console errors."""

    def __init__(self, deck_dir):
        self.root = os.path.realpath(deck_dir) + os.sep
        self.outside, self.errors = [], []

    def inside(self, u):
        if u.startswith(("data:", "blob:", "about:")):
            return True
        if not u.startswith("file:"):
            return False
        return os.path.realpath(unquote(urlparse(u).path)).startswith(self.root)

    def context(self, browser, **kw):
        ctx = browser.new_context(viewport={"width": W, "height": H}, **kw)
        still_charts(ctx)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        ctx.add_init_script(NOT_WEBDRIVER)

        def gate(route):
            u = route.request.url
            if self.inside(u):
                return route.continue_()
            self.outside.append(u)
            return route.abort()
        ctx.route("**/*", gate)
        ctx.on("request", lambda r: None if self.inside(r.url) or r.url in self.outside else self.outside.append(r.url))
        return ctx

    def page(self, ctx):
        page = ctx.new_page()
        page.on("console", lambda m: self.errors.append(m.text[:300]) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append("pageerror: " + str(e)[:300]))
        return page


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--max-mae", type=float, default=1.0, help="per-slide threshold (the html-export verifier's)")
    ap.add_argument("--no-reference", action="store_true",
                    help="skip the CDN twin (it needs the network): requests and errors only, no pixel comparison")
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--shots-dir", help="write the offline static PNGs here")
    a = ap.parse_args()
    deck_dir = os.path.realpath(a.deck_dir)
    if not os.path.isfile(os.path.join(deck_dir, "index.html")):
        sys.exit(f"verify_offline_deck: {deck_dir}/index.html not found; run assemble_deck.py first")
    files, cfg = deck_files(deck_dir)
    n = len(files)
    fails, report = [], {"deck": deck_dir, "slides": n, "viewer": "motion" if cfg else "plain"}

    # ── 1. the folder ────────────────────────────────────────────────────────────────────
    try:
        st = deck_offline.status(deck_dir, files, recompile=True)
    except deck_offline.OfflineError as e:
        sys.exit(f"verify_offline_deck: cannot recompile the stylesheet to compare it — {e}")
    report["folder"] = {"offline_slides": len(st["slides"]["offline"]), "cdn_slides": st["slides"]["cdn"],
                        "no_tailwind": len(st["slides"]["plain"]), "stylesheet": st["stylesheet"],
                        "remote_references": st["remote"], "bytes": folder_bytes(deck_dir)}
    if st["slides"]["cdn"]:
        fails.append(f"{len(st['slides']['cdn'])} slide(s) still load the Tailwind CDN runtime: {st['slides']['cdn'][:5]}")
    if st["stylesheet"] in ("missing", "stale"):
        fails.append(f"{deck_offline.STYLESHEET} is {st['stylesheet']} — re-run assemble_deck.py")
    if st["remote"]:
        fails.append(f"{len(st['remote'])} remote reference(s) in the slides: {st['remote'][:5]}")
    has_block = {f: deck_offline.MOTION_SPEC_OPEN in deck_offline.read(os.path.join(deck_dir, f)) for f in files}

    from playwright.sync_api import sync_playwright
    import verify_html_export as vhe   # mae(), and the viewer helpers: one definition of each
    tmp = tempfile.mkdtemp(prefix="offline-deck-")
    watch = Watch(deck_dir)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=LAUNCH_ARGS)

            # ── 2. reference ─────────────────────────────────────────────────────────────
            refs, twin_errors = None, set()
            if not a.no_reference:
                refs = references(browser, make_twin(deck_dir, files, tmp), files, twin_errors)

            def diff(png, i):
                return vhe.mae(png, refs[i]) if refs else None

            # ── 3. each slide on its own, static ─────────────────────────────────────────
            ctx = watch.context(browser)
            page = watch.page(ctx)
            smae = []
            for i, f in enumerate(files):
                page.goto(url_of(os.path.join(deck_dir, f), "?static=1"), wait_until="networkidle")
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(250)
                info = page.evaluate("""() => ({static: !window.__imprimaturMotion || window.__imprimaturMotion.static,
                    veil: !!document.getElementById('imprimatur-motion-veil')})""")
                if not info["static"] or info["veil"]:
                    fails.append(f"?static=1 {f}: {info}")
                png = stable_shot(page.query_selector("#slide"), page)
                if a.shots_dir:
                    os.makedirs(a.shots_dir, exist_ok=True)
                    open(os.path.join(a.shots_dir, f[:-5] + ".png"), "wb").write(png)
                smae.append(diff(png, i))
            page.close()
            if refs:
                worst = max(range(n), key=lambda i: smae[i])
                report["static"] = {"max_mae": round(smae[worst], 4), "worst_slide": files[worst],
                                    "over_threshold": sum(m > a.max_mae for m in smae),
                                    "nonzero": sum(m > 0 for m in smae), "mae": [round(m, 4) for m in smae]}
                fails += [f"static {files[i]}: MAE {m:.3f} > {a.max_mae}" for i, m in enumerate(smae) if m > a.max_mae]
            else:
                report["static"] = "reference skipped (--no-reference): no pixel comparison"

            # ── 4. the viewer ────────────────────────────────────────────────────────────
            page = watch.page(ctx)
            page.goto(url_of(os.path.join(deck_dir, "index.html")), wait_until="networkidle")
            page.add_style_tag(content="#nav{display:none !important}")
            if cfg:
                trans, vmae, played, cuts, no_cut, not_played = cfg.get("transitions", {}), [], 0, 0, [], []
                timed = step_presses = 0
                vhe.settle(page)
                for i, f in enumerate(files):
                    if i > 0:
                        before = vhe.counter(page)
                        page.keyboard.press("ArrowRight")
                        anim = vhe.cut_animations(page)
                        if not vhe.wait_counter(page, before + 1):
                            fails.append(f"viewer: ArrowRight on slide {before}: counter is {vhe.counter(page)}")
                        if trans.get(f, cfg.get("transition", {}).get("type")) != "none":
                            cuts += 1
                            if anim == 0:
                                no_cut.append(i + 1)
                    state, made = vhe.play_through(page)     # (a deck that opens with presenter steps on: one press per step)
                    step_presses += made
                    if state == "timeout":
                        fails.append(f"viewer: {f}: the entrance never finished")
                    fr = vhe.active_frame(page)
                    seen = fr.evaluate("""() => { const m = window.__imprimaturMotion; if (!m) return {runtime: false};
                        return {runtime: true, static: !!m.static, timeline: !!m.tl, gsap: !!window.gsap,
                                seconds: m.tl ? m.tl.duration() : 0}; }""")
                    # a slide that arrives through a cut with everything carried over from the slide
                    # before it has a built, zero-length timeline: that is the runtime at work
                    live = seen.get("runtime") and not seen["static"] and seen["timeline"] and seen["gsap"]
                    timed += bool(live and seen["seconds"] > 0)
                    if has_block[f]:
                        played += bool(live and state == "done")
                        if not (live and state == "done"):
                            not_played.append({"slide": f, "entrance": state, **seen})
                    fr.evaluate("() => { const m = window.__imprimaturMotion; if (m && !m.static && m.toEnd) m.toEnd(); }")
                    page.wait_for_timeout(150)
                    vmae.append(diff(stable_shot(fr.query_selector("#slide"), page), i))
                if no_cut:
                    fails.append(f"viewer: no cut animation observed entering slides {no_cut}")
                if not_played:
                    fails.append(f"viewer: motion did not play (static fallback) on {len(not_played)} slide(s): {not_played[:5]}")
                back_ok = True
                for i in range(n - 1, 0, -1):
                    before = vhe.counter(page)
                    if vhe.walk_steps(page, "ArrowLeft") < 0:      # back through a stepped slide's steps first
                        back_ok = False
                        fails.append(f"viewer: ArrowLeft on slide {before}: a step did not come to rest")
                    page.keyboard.press("ArrowLeft")
                    if not vhe.wait_counter(page, before - 1):
                        back_ok = False
                        fails.append(f"viewer: ArrowLeft on slide {before}: counter is {vhe.counter(page)}")
                if sum(has_block.values()) and not timed:
                    fails.append("viewer: no slide's entrance had any length — nothing moved")
                report["viewer_pass"] = {"motion_played": played, "of_slides_with_a_motion_block": sum(has_block.values()),
                                         "entrances_with_length": timed, "step_presses": step_presses,
                                         "cuts_animated": cuts - len(no_cut), "of_cuts": cuts, "back_ok": back_ok}
                if refs:
                    worst = max(range(n), key=lambda i: vmae[i])
                    report["viewer_pass"].update({"max_mae": round(vmae[worst], 4), "worst_slide": files[worst],
                                                  "over_threshold": sum(m > a.max_mae for m in vmae),
                                                  "mae": [round(m, 4) for m in vmae]})
                    fails += [f"viewer end state {files[i]}: MAE {m:.3f} > {a.max_mae}" for i, m in enumerate(vmae) if m > a.max_mae]
            else:
                moved = 0
                for i in range(1, n):
                    page.keyboard.press("ArrowRight")
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(150)
                    src = page.evaluate("() => document.getElementById('frame').getAttribute('src')")
                    shown = page.inner_text("#counter").split("/")[0].strip()
                    moved += (src == files[i] and shown == str(i + 1))
                if moved != n - 1:
                    fails.append(f"plain viewer: ArrowRight reached {moved} of {n - 1} slides")
                report["viewer_pass"] = {"slides_reached": moved + 1, "of": n}
            # the presenter view (N): a second window on the same slide, keys in either move both
            vhe.PLAIN["on"] = not cfg
            pfails, report["presenter_view"] = vhe.presenter_check(page, n, watch.errors)
            fails += pfails
            page.close()
            ctx.close()

            # ── 5. ?t= and reduced motion still mean what they meant ─────────────────────
            first = next((f for f in files if has_block[f]), None) if cfg else None
            if first:
                ctx = watch.context(browser)
                page = watch.page(ctx)
                page.goto(url_of(os.path.join(deck_dir, first), "?t=0.3"), wait_until="networkidle")
                try:
                    page.wait_for_function("() => !!(window.__imprimaturMotion && window.__imprimaturMotion.tl)", timeout=8000)
                    frozen = page.evaluate("""() => { const m = window.__imprimaturMotion;
                        return {t: m.tl.time(), paused: m.tl.paused(), dur: m.tl.duration()}; }""")
                except Exception:
                    frozen = None
                ok_t = bool(frozen and frozen["paused"] and abs(frozen["t"] - min(0.3, frozen["dur"])) < 0.02)
                if not ok_t:
                    fails.append(f"?t=0.3 on {first}: timeline not frozen at 0.3 s ({frozen})")
                page.close()
                ctx.close()
                ctx = watch.context(browser, reduced_motion="reduce")
                page = watch.page(ctx)
                page.goto(url_of(os.path.join(deck_dir, first)), wait_until="networkidle")
                ok_r = page.evaluate("() => !!(window.__imprimaturMotion && window.__imprimaturMotion.static) && !document.getElementById('imprimatur-motion-veil')")
                if not ok_r:
                    fails.append(f"reduced motion on {first}: the slide did not go static")
                page.close()
                ctx.close()
                report["invariants"] = {"slide": first, "t_freezes": ok_t, "reduced_motion_static": bool(ok_r)}
            browser.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    outside = sorted(set(watch.outside))
    new_errors = [e for e in watch.errors if e not in twin_errors]
    old_errors = sorted({e for e in watch.errors if e in twin_errors})
    report["outside_requests"] = len(watch.outside)
    report["console_errors"] = len(new_errors)
    report["console_errors_the_cdn_twin_has_too"] = {"count": len(watch.errors) - len(new_errors), "messages": old_errors}
    if outside:
        fails.append(f"{len(watch.outside)} request(s) left the deck folder: {outside[:5]}")
    if new_errors:
        fails.append(f"{len(new_errors)} console error(s): {new_errors[:5]}")
    if a.json:
        json.dump(dict(report, fails=fails), open(a.json, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    brief = {k: ({kk: vv for kk, vv in v.items() if kk != "mae"} if isinstance(v, dict) else v) for k, v in report.items()}
    print(json.dumps(brief, indent=1, ensure_ascii=False))
    if old_errors:
        print(f"WARNING: {len(watch.errors) - len(new_errors)} console error(s) the CDN twin throws as well "
              f"(a slide's own script, not the offline build): {old_errors[:3]}")
    if not fails:
        print(f"PASS: {n} slide(s) offline, 0 outside requests, 0 console errors"
              + (" of its own" if old_errors else "")
              + ("" if refs else " — pixel comparison SKIPPED (--no-reference)"))
        return 0
    print("FAIL\n  " + "\n  ".join(fails))
    return 1


if __name__ == "__main__":
    sys.exit(main())
