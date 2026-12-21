#!/usr/bin/env python3
"""
deck-motion QA — proves a choreographed slide ends exactly where the static slide is.

Runs inside render_checks' shared page (no extra browser launch) for every slide that
carries the injected block (`id="imprimatur-motion"`); slides without it cost nothing.

  1. The page is already loaded static (Playwright → navigator.webdriver → the runtime did
     nothing). Screenshot #slide → A.
  2. `__imprimaturMotion.build({force:true}); toEnd()` → the timeline runs to its end and
     every animated element's inline style / text is restored. Screenshot → B.
  3. MAE(A, B) must be ≤ motion.qa.maxMae (pack; default 0.0 — pixel-identical).
     Plus: every selector resolves (groups: all members), no target inside a `never`
     region (a marked chart's own <svg> excepted: the classifier lifts a generic never selector
     for it on purpose; a director's scene beat is not judged), total ≤ budget, inline spec ≤ maxInlineBytes, the runtime loaded (GSAP
     reachable), and `body_hash` equals the current body — a stale spec is a FAIL that
     names the fix (`choreograph.py --files …`).
  4. A slide with presenter steps is run a second time as the viewer's stepping toggle runs it
     (`?steps=1`): the re-timed timeline must end on the same static picture, build as many
     steps as the plan names, and leave no tween in flight across a pause. The plan itself is
     held to the step limits: 2–4 steps a slide, a title in the first, about a quarter of the
     deck stepped, at most 1.5 key presses per slide on average (the deck's motion/motion.json).

Standalone:  check_motion.py FILE... [--json]
"""
import argparse
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from charts_still import still_charts  # noqa: E402
from page_ready import goto_ready  # noqa: E402  (load, then styles, fonts, images and charts: no networkidle, no sleep)
import choreograph  # noqa: E402

MARK = 'id="imprimatur-motion"'


def applies(path):
    try:
        with open(path, encoding="utf-8") as f:
            return MARK in f.read()
    except OSError:
        return False


def _mae(a_png, b_png):
    from PIL import Image, ImageChops, ImageStat
    a = Image.open(io.BytesIO(a_png)).convert("RGB")
    b = Image.open(io.BytesIO(b_png)).convert("RGB")
    if a.size != b.size:
        return 255.0
    diff = ImageChops.difference(a, b)
    stat = ImageStat.Stat(diff)
    return sum(stat.mean) / 3.0


END_STATE_JS = r"""
async () => {
  const m = window.__imprimaturMotion;
  if (!m) return {error: 'runtime not present (motion.js missing beside the slide?)'};
  // snapshot the static computed style of every target BEFORE the timeline exists
  const isPath0 = p => Array.isArray(p) && p.length && p.every(x => typeof x === 'number');
  const before = new Map();
  (m.spec.beats || []).forEach(b => {
    const sels = (Array.isArray(b.sel) && !isPath0(b.sel)) ? b.sel : [b.sel];
    sels.forEach(p => { const s = m.toSelector(p); let el = null; try { el = document.querySelector(s); } catch (e) {}
      if (el) { const cs = getComputedStyle(el); before.set(s, {opacity: cs.opacity, transform: cs.transform, filter: cs.filter, clip: cs.clipPath, text: el.textContent, html: el.innerHTML}); } });
  });
  const info = await m.build({force: true});
  if (!info) return {error: 'build returned nothing'};
  if (info.error) return {error: info.error};
  m.toEnd();
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const spec = m.spec; const root = document.getElementById('slide');
  const problems = [];
  // The pack's never-animate regions (logo, footer, decor): the spec carries the selectors as `never`.
  // (Until 2026-12 this read `spec.neverSelectors`, a key no spec has, so the check below never fired.)
  // A chart whose parts are marked is planned by its parts on purpose: the generic selector that
  // matches the chart's own <svg> (svg[role='img'], the default for pictures) is lifted for it, exactly
  // as the classifier lifts it — a selector that names something INSIDE the chart still holds, and so
  // does a never region around it. A director's scene beat is authored by hand for one visual (often
  // the very picture a generic selector keeps still): it is not judged here.
  const never = new Set();
  const markNever = el => { never.add(el); el.querySelectorAll('*').forEach(d => never.add(d)); };
  const neverSel = Array.isArray(spec.never) ? spec.never : [];
  neverSel.forEach(s => { try { root.querySelectorAll(s).forEach(markNever); } catch (e) {} });
  const charts = new Set();
  spec.beats.forEach(b => { if (!/^chart-/.test(b.role || '')) return;
    const sels = (Array.isArray(b.sel) && !isPath0(b.sel)) ? b.sel : [b.sel];
    sels.forEach(p => { let el = null; try { el = document.querySelector(m.toSelector(p)); } catch (e) {} const svg = el && el.closest('svg'); if (svg) charts.add(svg); }); });
  charts.forEach(svg => { if (svg.parentElement !== root && never.has(svg.parentElement)) return;
    never.delete(svg); svg.querySelectorAll('*').forEach(d => never.delete(d));
    neverSel.forEach(s => { try { svg.querySelectorAll(s).forEach(markNever); } catch (e) {} }); });
  const authored = b => b.role === 'scene' || b.role === 'visit' || (b.role === 'emphasis' && !!spec.scene);
  const seen = new Set();
  const isPath = p => Array.isArray(p) && p.length && p.every(x => typeof x === 'number');
  spec.beats.forEach(b => {
    const sels = (Array.isArray(b.sel) && !isPath(b.sel)) ? b.sel : [b.sel];
    sels.forEach(p => { const s = m.toSelector(p); let el = null; try { el = document.querySelector(s); } catch (e) {}
      if (!el) { problems.push(`${b.id} (${b.role}): selector resolves to nothing — ${s}`); return; }
      if (never.has(el) && !authored(b)) problems.push(`${b.id} (${b.role}): targets a never-animate region (the pack's motion.roleSelectors.never) — ${s}`);
      if (!root.contains(el)) problems.push(`${b.id} (${b.role}): target outside #slide — ${s}`);
      const cs = getComputedStyle(el); const was = before.get(s);
      if (was) {
        if (cs.opacity !== was.opacity) problems.push(`${b.id} (${b.role}): end-state opacity ${cs.opacity} ≠ static ${was.opacity} — ${s}`);
        if (cs.transform !== was.transform) problems.push(`${b.id} (${b.role}): end-state transform ${cs.transform} ≠ static ${was.transform} — ${s}`);
        if (el.textContent !== was.text) problems.push(`${b.id} (${b.role}): end-state text differs from static — ${s}`);
        if (el.innerHTML !== was.html) problems.push(`${b.id} (${b.role}): end-state markup differs from static (word split not restored?) — ${s}`);
        if (cs.filter !== was.filter) problems.push(`${b.id} (${b.role}): end-state filter ${cs.filter} ≠ static ${was.filter} — ${s}`);
        if (cs.clipPath !== was.clip) problems.push(`${b.id} (${b.role}): end-state clip-path ${cs.clipPath} ≠ static ${was.clip} — ${s}`);
      }
      seen.add(s); });
  });
  const veil = document.getElementById('imprimatur-motion-veil');
  if (veil) problems.push('veil still present after toEnd()');
  return {problems, total_ms: info.total_ms, steps: info.steps, beats: spec.beats.length,
          resolved: info.resolved, budget_ms: spec.budget_ms, stages: info.stages || null};
}
"""


def plan_findings(spec, deck_dir=None):
    """What a plan may not contain, whatever wrote it (pure: no browser).
      * an auto plan counts ONE number, and that count is over within COUNT_BY_S of the slide
        starting (a director scene runs on its own clock and is exempt);
      * where the deck's personality does not let text scale, no beat scales or rotates text;
      * the deck's hero-gesture budget (read from <deck>/motion/motion.json): no more than the
        personality allows in the whole deck, never on adjacent slides;
      * presenter steps: 2–4 on a stepped slide, a title in the first, every atom a real beat or
        member, none on a directed scene — and the deck's step budget (about a quarter of the
        slides, at most 1.5 key presses per slide on average);
      * a marked chart arrives frame first: no mark or value label sets off before the chart's
        frame has landed, and the annotation waits for the marks (choreograph.chart_findings);
      * one axis per slide: the travelling gestures of a slide share one axis and one direction —
        and, over the deck, no more than choreograph.AXIS_STREAK consecutive slides travel the
        same way unless a cut or a hero gesture fixes the direction (choreograph.axis_findings);
      * an element carried across the cut: one per cut, the `carry` cut and the move together,
        and the beat that owns the element never waiting for a key press
        (choreograph.carry_findings);
      * ambient motion (A7): on the cover and the close only, at most AMBIENT_MAX elements, each
        mode's amplitude under its cap, a slow period (choreograph.ambient_findings)."""
    out = []
    beats = spec.get("beats") or []
    name = spec.get("file")
    counts = [b for b in beats if b.get("effect") == "count-up"]
    if not spec.get("scene"):
        n = sum(int(b.get("n") or 1) for b in counts)
        if n > 1:
            out.append(f"{n} numbers count up — only the slide's main number counts; the others arrive at their value "
                       f"(re-run choreograph.py --files {name})")
        for b in counts:
            end = float(b.get("at") or 0) + float(b.get("dur") or 0)
            if end > choreograph.COUNT_BY_S + 0.005:
                out.append(f"count-up {b.get('id')} ends at {end:.2f} s — a count is over within {choreograph.COUNT_BY_S:.0f} s of the slide starting")
    lang = str(spec.get("language") or "corporate")
    text_scale = bool((spec.get("scale") or {}).get("textScale", (choreograph.PERSONALITIES.get(lang) or {}).get("textScale")))
    if not text_scale:
        for e in sorted({b.get("effect") for b in beats} & choreograph.TEXT_TRANSFORM_GESTURES):
            out.append(f"`{e}` transforms text — in a {lang} deck text may translate and fade, nothing else")
    out += choreograph.chart_findings(spec)
    mixed = choreograph.slide_axis_findings(spec)
    out += [f"{why} (re-run choreograph.py --files {name})" for why in mixed]
    out += choreograph.carry_findings(spec)
    out += choreograph.ambient_findings(spec)
    deck = deck_findings(deck_dir, name)
    if deck["axis"] and not mixed:
        out.append(deck["axis"])
    why = deck["hero"]
    if why and not any(why.split(" — ")[0] in o for o in out) and "transforms text" not in why:
        out.append(why)
    own = choreograph.slide_step_findings(spec)
    out += own
    if deck["step"] and not own:
        out.append(deck["step"])
    return out


def deck_findings(deck_dir, name):
    """What the deck's plan (<deck>/motion/motion.json) says about this one slide: its axis-streak,
    hero-budget and step-budget findings (None each when there is none or no manifest). The only part
    of motion.json the motion check reads — render_checks' cache keys the motion check on it."""
    out = {"axis": None, "hero": None, "step": None}
    man = os.path.join(deck_dir, "motion", "motion.json") if deck_dir else None
    if not (man and os.path.isfile(man)):
        return out
    for k, fn in (("axis", choreograph.axis_findings), ("hero", choreograph.hero_findings), ("step", choreograph.step_findings)):
        try:
            out[k] = fn(json.load(open(man, encoding="utf-8"))).get(name)
        except (OSError, ValueError):
            out[k] = None
    return out


def analyze_page(page, ds, path):
    """Returns (findings: list[str] | None on error, info: dict). Call AFTER every other check:
    it drives the page's timeline (and restores the DOM) — and it starts by RELOADING the
    slide, so the static reference is the pristine render, not whatever an earlier analyzer
    left behind (2026-10-04: check_gradient's probe left a 0.016 MAE residue on the
    process-flow diagram's filtered shapes, which read as a motion failure)."""
    name = os.path.basename(path)
    try:
        goto_ready(page, "file://" + os.path.abspath(path))
    except Exception as e:
        return [f"{name}: reload for the motion check failed: {e}"], {"file": name}
    html = open(path, encoding="utf-8").read()
    spec = choreograph.read_spec(html)
    m = ds.motion() if hasattr(ds, "motion") else {}
    qa = m.get("qa") or {}
    max_mae = float(qa.get("maxMae", 0.0))
    max_inline = int(qa.get("maxInlineBytes", 4096))
    findings, info = [], {"file": name}
    if not spec:
        return [f"{name}: motion block present but the spec is not valid JSON"], info

    # static facts first
    sm = re.search(r'<script id="' + choreograph.SPEC_ID + r'"[^>]*>(.*?)</script>', html, re.DOTALL)
    inline_bytes = len(sm.group(1).encode("utf-8")) if sm else 0
    info["inline_bytes"] = inline_bytes
    if inline_bytes > max_inline:
        findings.append(f"motion spec is {inline_bytes} B inline (pack cap {max_inline} B) — too many beats; let choreograph.py merge text blocks")
    current = choreograph.body_hash(choreograph.strip_block(html))
    info["spec_hash"] = spec.get("body_hash")
    if spec.get("body_hash") != current:
        findings.append(f"motion spec is STALE — the body changed after choreography; re-run choreograph.py --deck-dir D --files {name}")
    if spec.get("total_ms", 0) > spec.get("budget_ms", 10 ** 9):
        findings.append(f"entrance {spec['total_ms']} ms exceeds the budget {spec['budget_ms']} ms")
    # motion cost (1.6.0, after Motion's performance tier list): defocus is accelerated but its cost
    # grows with radius × layer area; clip-paths paint; a count-up writes text every frame. The
    # numbers are reported for the motion critic; only an extreme entrance is a finding.
    beats = spec.get("beats") or []
    blur_k = {"none": 0.0, "subtle": 0.4, "full": 1.0}.get(str(spec.get("blur", "subtle")), 0.4) * float(spec.get("intensity") or 1)
    radius = {"blur-in": 10, "slam": 16, "snap": 14, "focus-pull": 5}
    lang_ = str(spec.get("language") or "corporate")
    may_scale = bool((spec.get("scale") or {}).get("textScale", (choreograph.PERSONALITIES.get(lang_) or {}).get("textScale")))
    filt = [b for b in beats if b.get("effect") in radius and (may_scale or b.get("effect") != "snap")]   # corporate / premium: a snap has no streak
    clips = [b for b in beats if str(b.get("effect", "")).startswith("wipe") or b.get("effect") in ("words-mask", "lines-mask")]
    count_ups = sum(b.get("n", 1) for b in beats if b.get("effect") == "count-up")
    info["cost"] = {"filter_beats": len(filt), "max_blur_px": round(min(10.0, max([radius[b["effect"]] for b in filt] + [0]) * blur_k), 1),
                    "clip_beats": len(clips), "count_ups": count_ups,
                    "peak_moving": spec.get("peak_moving"), "moving": spec.get("moving"), "language": spec.get("language")}
    if len(filt) > 6 or count_ups > 6:
        findings.append(f"motion cost: {len(filt)} defocus beats and {count_ups} counters in one entrance — too much churn; "
                        f"mark the busiest block data-motion=\"none\" or let choreograph.py merge it")

    findings += plan_findings(spec, os.path.dirname(os.path.abspath(path)))

    slide = page.query_selector("#slide")
    if slide is None:
        return [f"{name}: no #slide element"], info
    try:
        a = slide.screenshot()
    except Exception as e:
        return [f"{name}: static screenshot failed: {e}"], info

    try:
        res = page.evaluate(END_STATE_JS)
    except Exception as e:
        return [f"{name}: running the motion timeline failed: {e}"], info
    if res.get("error"):
        # The runtime is responsible for leaving the slide readable; a missing GSAP (offline)
        # is reported but is not a slide defect.
        if "gsap" in str(res["error"]).lower():
            info["note"] = res["error"]
            return findings, info
        return findings + [f"{name}: {res['error']}"], info

    try:
        b = slide.screenshot()
        mae = _mae(a, b)
    except Exception as e:
        return findings + [f"{name}: end-state screenshot failed: {e}"], info
    info.update({"mae": round(mae, 4), "total_ms": res.get("total_ms"), "steps": res.get("steps"),
                 "beats": res.get("beats"), "budget_ms": res.get("budget_ms")})
    if mae > max_mae:
        findings.append(f"end state differs from the static slide: MAE {mae:.3f} > {max_mae} — motion must never change the final picture")
    for p in res.get("problems") or []:
        findings.append(p)
    unresolved = [r for r in res.get("resolved") or [] if not r.get("n")]
    if unresolved:
        findings.append("beats with no resolved target: " + ", ".join(f"{r['id']}/{r['role']}" for r in unresolved))
    # presenter steps: the same slide as the stepping toggle builds it — re-timed, with pauses
    steps = spec.get("steps") or []
    if len(steps) > 1 and all(isinstance(x, list) for x in steps):
        info["steps"] = len(steps)
        try:
            goto_ready(page, "file://" + os.path.abspath(path) + "?steps=1")
            res2 = page.evaluate(END_STATE_JS)
            mae2 = _mae(a, page.query_selector("#slide").screenshot())
        except Exception as e:
            return findings + [f"{name}: running the stepped timeline failed: {e}"], info
        if res2.get("error"):
            if "gsap" not in str(res2["error"]).lower():
                findings.append(f"with steps on: {res2['error']}")
            return findings, info
        stages = res2.get("stages") or []
        info.update({"steps_mae": round(mae2, 4), "stepped_total_ms": res2.get("total_ms"),
                     "step_ms": [int(round((s["settle"] - s["start"]) * 1000)) for s in stages]})
        if mae2 > max_mae:
            findings.append(f"with steps on the end state differs from the static slide: MAE {mae2:.3f} > {max_mae}")
        for p in res2.get("problems") or []:
            findings.append("with steps on: " + p)
        if len(stages) != len(steps):
            findings.append(f"the plan names {len(steps)} steps, the runtime built {len(stages)}")
        flying = sum(int(s.get("inflight") or 0) for s in stages)
        if flying:
            findings.append(f"{flying} tween(s) are in flight across a pause between two steps — a settled step must be still")
    return findings, info


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--design-system", default=None)
    args = ap.parse_args()
    from ds_config import load
    from playwright.sync_api import sync_playwright
    ds = load(args.design_system, deck_dir=os.path.dirname(os.path.abspath(args.files[0])))
    out, total = {}, 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": ds.canvas[0], "height": ds.canvas[1]})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        for f in args.files:
            if not applies(f):
                out[os.path.basename(f)] = {"skipped": "no motion block"}
                continue
            goto_ready(page, "file://" + os.path.abspath(f))
            findings, info = analyze_page(page, ds, f)
            info["findings"] = findings or []
            out[os.path.basename(f)] = info
            total += len(findings or [])
        browser.close()
    if args.json:
        print(json.dumps({"files": out, "total_failures": total}, indent=2, ensure_ascii=False))
    else:
        for name, info in out.items():
            if info.get("skipped"):
                print(f"{name}: skipped ({info['skipped']})"); continue
            status = "PASS" if not info["findings"] else "FAIL"
            print(f"{name}: {status}  mae={info.get('mae')} total={info.get('total_ms')} ms beats={info.get('beats')} steps={info.get('steps')}")
            for x in info["findings"]:
                print(f"  FAIL  {x}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
