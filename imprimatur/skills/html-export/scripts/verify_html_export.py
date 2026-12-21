#!/usr/bin/env python3
"""verify_html_export.py: prove an export_html.py output is offline-clean and faithful.

    python3 verify_html_export.py --deck-dir <deck> --html <export.html> [--max-mae 1.0]

One chromium, pages reused. Checks:
  1. file:// load with every request that is not file/data/blob aborted; attempted requests and
     console errors / page errors must both be zero (file requests other than the page itself
     are reported too: the export must not read siblings).
  2. per slide: arrow-key forward from slide 1, let the entrance finish (the runtime's end
     state is applied, so the idle drift loop does not skew the picture), screenshot #slide,
     MAE against the original NN-*.html rendered statically at 1920x1080 (same metric as
     check_motion.py: mean abs channel difference, 0-255).
  3. arrow-key forward 1 -> N and back to 1: the counter moves each press and a transition
     animation is observed running on every slide whose transition is not "none".
  4. ?static=1: every slide reports static, carries no motion veil, and matches the reference.
  5. the presenter view: N opens a second window that shows the slide on stage; ArrowRight in
     that window and ArrowLeft in the deck's move both together; the deck's own elements are
     unchanged. Its requests and console errors count in 1.
Exit 0 only when every check passes.

A static deck (assemble_deck.py's plain viewer: one iframe, arrow keys, no transitions) is
verified the same way except where that viewer has nothing to check: no transition is expected,
and R / End / Home are not keys of that viewer.
"""
import argparse
import io
import json
import os
import re
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "scripts"))
try:
    from charts_still import still_charts  # noqa: E402  (the engine's scripts/)
except ImportError:            # this skill copied without the engine beside it: charts play as they are
    def still_charts(target):
        return target
import time

from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright

W, H = 1920, 1080
OK_SCHEMES = ("file:", "data:", "blob:")


def mae(a_png, b_png):
    a = Image.open(io.BytesIO(a_png)).convert("RGB")
    b = Image.open(io.BytesIO(b_png)).convert("RGB")
    if a.size != b.size:
        return 255.0
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3.0


def references(browser, deck_dir, files):
    """Original slides, static: online for a CDN deck, from the folder for an offline one
    (its stylesheet is a <link>, loaded before `load` fires)."""
    ctx = browser.new_context(viewport={"width": W, "height": H})
    still_charts(ctx)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
    page = ctx.new_page()
    out = []
    for f in files:
        page.goto("file://" + os.path.join(deck_dir, f) + "?static=1", wait_until="load")
        page.wait_for_function("""() => [...document.querySelectorAll('style')].some(s => s.textContent.includes('--tw-'))
            || !!document.querySelector('link[data-offline="tailwind"]')""", timeout=15000)
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        out.append(page.query_selector("#slide").screenshot())
    ctx.close()
    return out


PLAIN = {"on": False}       # the deck's index.html is the plain viewer (a static deck)


def plain_cfg(idx):
    """The plain viewer's slide list as a motion-viewer-shaped config (no transitions), or None."""
    m = re.search(r"const slides = \[(.*?)\];", idx, re.S)
    if not m or 'id="frame"' not in idx:
        return None
    return {"slides": re.findall(r"'([^']+)'", m.group(1)), "transition": {"type": "none"}, "transitions": {}}


def mark_frame(page):
    """Plain viewer: tag the document on stage, so the next one can be told from it."""
    page.evaluate("() => { const d = document.getElementById('frame').contentDocument; if (d) d.__left = true; }")


def plain_loaded(page, timeout=15000):
    """Plain viewer: the iframe holds a new, loaded slide document with its fonts."""
    page.wait_for_function("""() => { const d = document.getElementById('frame').contentDocument;
        return d && !d.__left && d.readyState === 'complete' && !!d.getElementById('slide'); }""", timeout=timeout)
    page.query_selector("#frame").content_frame().evaluate("document.fonts.ready.then(() => true)")


def active_frame(page):
    if PLAIN["on"]:
        el = page.query_selector("#frame")
        return el.content_frame() if el else None
    sid = page.evaluate("""() => { const s = [...document.querySelectorAll('.stage')]
        .find(s => s.style.visibility === 'visible' && s.style.opacity !== '0'); return s ? s.id : null; }""")
    if not sid:
        return None
    return page.query_selector(f"#{sid} iframe").content_frame()


def counter(page):
    return int(page.inner_text("#counter").split("/")[0])


def settle(page, timeout=20000):
    """Wait until the active slide's entrance is over (or it has no motion / is static). With
    presenter steps on, a stepped slide comes to rest on a step that is not its last: "step"."""
    t0 = time.time()
    while time.time() - t0 < timeout / 1000:
        fr = active_frame(page)
        if fr:
            try:
                st = fr.evaluate("""() => { const m = window.__imprimaturMotion; if (!m) return 'none';
                    if (m.static) return 'static'; if (!m.tl) return 'wait';
                    if (m.stages && m.stages.length > 1 && m.settled && m.stage < m.stages.length - 1) return 'step';
                    return m.tl.progress() >= 1 ? 'done' : 'run'; }""")
            except Exception:
                st = "wait"
            if st in ("done", "static", "none", "step"):
                return st
        page.wait_for_timeout(100)
    return "timeout"


def step_state(page):
    """[step, last step, at rest] of the active slide when the viewer is stepping through it
    (the deck opened with presenter steps on and the slide has steps), else None."""
    fr = active_frame(page)
    if not fr:
        return None
    try:
        return fr.evaluate("""() => { const m = window.__imprimaturMotion;
            return m && !m.static && m.tl && m.stages && m.stages.length > 1 ? [m.stage, m.stages.length - 1, !!m.settled] : null; }""")
    except Exception:
        return None


def walk_steps(page, key, timeout=8000):
    """With presenter steps on, a stepped slide takes one press per step before the next press
    leaves it. Make those presses: ArrowRight plays every step still to come, ArrowLeft goes
    back to the first. → the presses made (0 on a slide without steps or with stepping off),
    or -1 when a step did not come to rest in time. Each press waits for the step before it
    to be at rest, because a press during a build ends that build instead of starting the next."""
    fwd, made = key == "ArrowRight", 0
    for _ in range(8):
        st = step_state(page)
        if not st or (st[0] >= st[1] if fwd else st[0] <= 0):
            return made
        want, t0, arrived = st[0] + (1 if fwd else -1), time.time(), False
        while not st[2] and time.time() - t0 < timeout / 1000:      # the step it is on, at rest first
            page.wait_for_timeout(50)
            st = step_state(page) or st
        page.keyboard.press(key)
        made += 1
        while time.time() - t0 < 2 * timeout / 1000:
            st = step_state(page)
            if st and st[0] == want and st[2]:
                arrived = True
                break
            page.wait_for_timeout(50)
        if not arrived:
            return -1
    return made


def play_through(page):
    """settle(), and on a slide the viewer is stepping through, every step after the first too.
    → (state as settle() gives it, presses made for the steps)."""
    st = settle(page)
    if st != "step":
        return st, 0
    made = walk_steps(page, "ArrowRight")
    return ("timeout", 0) if made < 0 else (settle(page), made)


def wait_counter(page, want, timeout=8000):
    """Poll until the counter shows `want` and the transition is over (one stage left visible)."""
    t0 = time.time()
    while time.time() - t0 < timeout / 1000:
        if PLAIN["on"]:
            if counter(page) == want:
                try:
                    plain_loaded(page, timeout=max(1000, int(timeout - (time.time() - t0) * 1000)))
                    return True
                except Exception:
                    return False
        elif counter(page) == want and page.evaluate(
                "() => [...document.querySelectorAll('.stage')].filter(s => s.style.visibility === 'visible').length") == 1:
            return True
        page.wait_for_timeout(100)
    return False


def cut_animations(page):
    """Stage animations running right after a key press. Most cuts start in the same task as the
    press; the carry cut first asks both slides whether they can (two messages there and back), so
    its layers exist a few milliseconds later: look for up to a quarter of a second."""
    return page.evaluate("""async () => { for (let i = 0; i < 25; i++) { const n = document.getAnimations().length; if (n) return n;
        await new Promise(r => setTimeout(r, 10)); } return 0; }""")


PRESENTER_STATE = """() => { const t = id => (document.getElementById(id) || {}).textContent || '';
    return {pos: t('p-pos'), step: t('p-step'), next: t('p-next-label'), notes: [...document.querySelectorAll('#p-notes p')].map(p => p.textContent.trim()).join(' '),
            elapsed: (document.querySelector('#p-elapsed b') || {}).textContent || '',
            slide_time: (document.querySelector('#p-slide-time b') || {}).textContent || ''}; }"""
SLIDE_TEXT = "() => { const s = document.getElementById('slide'); return s ? s.innerText.replace(/\\s+/g, ' ').trim() : null; }"


def presenter_frame(popup, which="p-current-frame", timeout=10000):
    """The presenter view's preview frame, once its slide document is in."""
    t0 = time.time()
    while time.time() - t0 < timeout / 1000:
        el = popup.query_selector("#" + which)
        fr = el.content_frame() if el else None
        try:
            if fr and fr.evaluate("() => document.readyState === 'complete' && !!document.getElementById('slide')"):
                fr.evaluate("document.fonts.ready.then(() => true)")
                return fr
        except Exception:
            pass
        popup.wait_for_timeout(100)
    return None


def presenter_agrees(page, popup, timeout=10000):
    """Both windows at rest on the same slide: the view's "Slide k / N" is the counter, and its
    current preview holds the slide the audience frame holds (the same #slide text). → (ok, detail)"""
    t0, last = time.time(), None
    while time.time() - t0 < timeout / 1000:
        try:
            k = counter(page)
            st = popup.evaluate(PRESENTER_STATE)
            fa, fp = active_frame(page), presenter_frame(popup, timeout=2000)
            ta = fa.evaluate(SLIDE_TEXT) if fa else None
            tp = fp.evaluate(SLIDE_TEXT) if fp else None
            last = {"counter": k, "view": st["pos"], "step": st["step"], "same_slide_text": ta is not None and ta == tp}
            if st["pos"].startswith(f"Slide {k} /") and ta is not None and ta == tp:
                return True, last
        except Exception as e:
            last = {"error": str(e)[:200]}
        page.wait_for_timeout(150)
    return False, last


def presenter_check(page, n, errors=None, timeout=10000):
    """The presenter view (N): it opens as a second window without changing the audience
    window, shows the slide on stage, and a key pressed in either window moves both.
    Leaves the deck on the slide it found it on. → (fails, report)"""
    fails, rep = [], {}
    body = "() => [...document.body.children].map(e => e.tagName + '#' + e.id + ':' + getComputedStyle(e).display + '/' + getComputedStyle(e).visibility).join('|')"
    before = page.evaluate(body)
    start = counter(page)
    try:
        with page.expect_popup(timeout=timeout) as pi:
            page.keyboard.press("n")
        popup = pi.value
    except Exception as e:
        return [f"presenter view: N opened no window ({str(e)[:120]})"], {"opened": False}
    if errors is not None:
        popup.on("console", lambda m: errors.append("presenter: " + m.text) if m.type == "error" else None)
        popup.on("pageerror", lambda e: errors.append("presenter pageerror: " + str(e)))
    popup.wait_for_load_state()
    ok0, d0 = presenter_agrees(page, popup, timeout)
    if not ok0:
        fails.append(f"presenter view: does not show the audience's slide on opening: {d0}")
    # forward from the view's own window, back from the audience's
    popup.keyboard.press("ArrowRight")
    moved = False
    t0 = time.time()
    while time.time() - t0 < timeout / 1000 and not moved:
        moved = counter(page) != start or popup.evaluate(PRESENTER_STATE)["step"] != d0.get("step", "")
        page.wait_for_timeout(100)
    ok1, d1 = presenter_agrees(page, popup, timeout)
    if start < n and not (moved and ok1):
        fails.append(f"presenter view: ArrowRight in the view did not move both windows together: {d1}")
    page.keyboard.press("ArrowLeft")
    t0 = time.time()
    while start < n and counter(page) != start and time.time() - t0 < timeout / 1000:
        page.wait_for_timeout(100)
    ok2, d2 = presenter_agrees(page, popup, timeout)
    if not ok2:
        fails.append(f"presenter view: after ArrowLeft in the audience window the view shows another slide: {d2}")
    rep = {"opened": True, "agree_on_open": ok0, "agree_after_view_key": ok1, "agree_after_audience_key": ok2,
           "notes_panel": popup.evaluate(PRESENTER_STATE)["notes"][:80]}
    popup.close()
    page.wait_for_timeout(100)
    if page.evaluate(body) != before:
        fails.append("presenter view: the audience window's own elements changed")
    rep["audience_unchanged"] = page.evaluate(body) == before
    return fails, rep


def shot(page):
    fr = active_frame(page)
    try:   # the end state, so the idle drift loop (which runs forever after the entrance) is parked
        fr.evaluate("() => { const m = window.__imprimaturMotion; if (m && !m.static && m.toEnd) m.toEnd(); }")
    except Exception:
        pass
    page.wait_for_timeout(150)
    return fr.query_selector("#slide").screenshot()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--html", required=True)
    ap.add_argument("--max-mae", type=float, default=1.0)
    ap.add_argument("--shots-dir", help="write the exported-slide PNGs here (default: none)")
    a = ap.parse_args()
    deck_dir, html = os.path.abspath(a.deck_dir), os.path.abspath(a.html)
    idx = open(os.path.join(deck_dir, "index.html"), encoding="utf-8").read()
    m = re.search(r"window\.__DECK\s*=\s*(\{.*?\});\s*</script>", idx, re.S)
    cfg = json.loads(m.group(1)) if m else plain_cfg(idx)
    if cfg is None:
        print("FAIL\n  index.html is neither the motion viewer nor the plain viewer")
        return 1
    PLAIN["on"] = not m
    files, trans = cfg["slides"], cfg.get("transitions", {})
    n = len(files)
    fails = []
    report = {}

    with sync_playwright() as pw:
        # a real viewing session: motion on, so navigator.webdriver must not force static mode
        browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        refs = references(browser, deck_dir, files)

        ctx = browser.new_context(viewport={"width": W, "height": H})
        still_charts(ctx)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false})")
        attempts, console_errors, file_reqs = [], [], []

        def gate(route):
            u = route.request.url
            if u.startswith(OK_SCHEMES):
                return route.continue_()
            attempts.append(u)
            return route.abort()
        ctx.route("**/*", gate)
        page = ctx.new_page()
        # (on the context: the presenter view's window and its previews are counted too)
        ctx.on("request", lambda r: (attempts.append(r.url) if not r.url.startswith(OK_SCHEMES) and r.url not in attempts
                                      else file_reqs.append(r.url) if r.url.startswith("file:") else None))
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))
        page.on("requestfailed", lambda r: console_errors.append("requestfailed: " + r.url[:120]) if not r.url.startswith(("blob:", "data:")) and False else None)

        # ── 2 + 3: forward pass, MAE per slide, transitions ──────────────────────────────────
        page.goto("file://" + html, wait_until="load")
        page.add_style_tag(content="#nav{display:none !important}")
        settle(page)
        maes, seen_anim, steps_ok, step_presses = [], [], True, 0
        if PLAIN["on"]:
            plain_loaded(page)
        for i in range(n):
            if i > 0:
                before = counter(page)
                if PLAIN["on"]:
                    mark_frame(page)
                page.keyboard.press("ArrowRight")
                anim = cut_animations(page)
                if not wait_counter(page, before + 1):
                    steps_ok = False
                    fails.append(f"ArrowRight on slide {before}: counter is {counter(page)}")
                if trans.get(files[i], cfg.get("transition", {}).get("type")) != "none":
                    seen_anim.append((i + 1, anim))
            st, made = play_through(page)        # (with presenter steps on: one press per step, then the finished slide)
            step_presses += made
            if st == "timeout":
                fails.append(f"slide {i + 1}: entrance never finished")
            png = shot(page)
            if a.shots_dir:
                os.makedirs(a.shots_dir, exist_ok=True)
                open(os.path.join(a.shots_dir, f"{i + 1:02d}.png"), "wb").write(png)
            maes.append(mae(png, refs[i]))
        no_anim = [s for s, an in seen_anim if an == 0]
        if no_anim:
            fails.append(f"no transition animation observed entering slides {no_anim}")
        back_ok = True
        for i in range(n - 1, 0, -1):
            before = counter(page)
            if walk_steps(page, "ArrowLeft") < 0:          # back through a stepped slide's steps first
                back_ok = False
                fails.append(f"ArrowLeft on slide {before}: a step did not come to rest")
            if PLAIN["on"]:
                mark_frame(page)
            page.keyboard.press("ArrowLeft")
            if not wait_counter(page, before - 1):
                back_ok = False
                fails.append(f"ArrowLeft on slide {before}: counter is {counter(page)}")
        # keys R / End / Home. The viewer takes no key while a cut is running (into a closing slide
        # it lasts 0.8 s and more), so each jump is waited for, never given a fixed time.
        if not PLAIN["on"]:        # (the plain viewer has no R / End / Home)
            page.keyboard.press("r")
            page.wait_for_timeout(700)
            page.keyboard.press("End")
            if not wait_counter(page, n):
                fails.append(f"End did not reach slide {n}: counter is {counter(page)}")
            page.keyboard.press("Home")
            if not wait_counter(page, 1):
                fails.append("Home did not return to slide 1")
        # ── 5: the presenter view (N), on the slide the walk ended on ──
        pfails, report["presenter_view"] = presenter_check(page, n, console_errors)
        fails += pfails
        worst = max(range(n), key=lambda i: maes[i])
        for i, m in enumerate(maes):
            if m > a.max_mae:
                fails.append(f"slide {i + 1}: MAE {m:.3f} > {a.max_mae}")
        report["motion_pass"] = {"max_mae": round(maes[worst], 4), "worst_slide": worst + 1,
                                 "mae": [round(m, 4) for m in maes], "forward_ok": steps_ok, "back_ok": back_ok,
                                 "step_presses": step_presses, "viewer": "plain" if PLAIN["on"] else "motion",
                                 "transition_animations_seen": len(seen_anim) - len(no_anim), "of": len(seen_anim)}
        page.close()

        # ── 4: static ───────────────────────────────────────────────────────────────────────
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))
        page.goto("file://" + html + "?static=1", wait_until="load")
        page.add_style_tag(content="#nav{display:none !important}")
        smae = []
        if PLAIN["on"]:
            plain_loaded(page)
        for i in range(n):
            if i > 0:
                if PLAIN["on"]:
                    mark_frame(page)
                page.keyboard.press("ArrowRight")
                if not wait_counter(page, i + 1):
                    fails.append(f"?static=1 ArrowRight on slide {i}: counter is {counter(page)}")
            page.wait_for_timeout(250)
            fr = active_frame(page)
            info = fr.evaluate("""() => ({static: !window.__imprimaturMotion || window.__imprimaturMotion.static,
                veil: !!document.getElementById('imprimatur-motion-veil')})""")
            if not info["static"] or info["veil"]:
                fails.append(f"?static=1 slide {i + 1}: {info}")
            smae.append(mae(fr.query_selector("#slide").screenshot(), refs[i]))
        report["static_pass"] = {"max_mae": round(max(smae), 4), "worst_slide": smae.index(max(smae)) + 1}
        if max(smae) > a.max_mae:
            fails.append(f"?static=1 max MAE {max(smae):.3f} > {a.max_mae}")
        page.close()
        ctx.close()
        browser.close()

    # The browser reports file:// URLs percent-encoded ("Mobile%20Documents"); compare decoded
    # paths, or a deck folder with a space in its path reports the page itself as an extra read.
    from urllib.parse import unquote
    self_path = unquote(("file://" + html).split("?")[0])
    extra_files = sorted({u for u in file_reqs if unquote(u.split("?")[0]) != self_path})
    report["blocked_requests"] = len(attempts)
    report["console_errors"] = len(console_errors)
    report["other_file_requests"] = len(extra_files)
    if attempts:
        fails.append(f"{len(attempts)} network request(s) attempted: {sorted(set(attempts))[:5]}")
    if console_errors:
        fails.append(f"{len(console_errors)} console error(s): {console_errors[:5]}")
    if extra_files:
        fails.append(f"file requests beyond the page itself: {extra_files[:5]}")
    print(json.dumps(report, indent=1))
    print("PASS" if not fails else "FAIL\n  " + "\n  ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
