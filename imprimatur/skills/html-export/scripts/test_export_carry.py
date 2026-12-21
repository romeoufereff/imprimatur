#!/usr/bin/env python3
"""The single-file export of a deck whose cuts carry an element across (1.9.1): build, verify, walk.

    python3 test_export_carry.py [--keep DIR]

WHY THIS TEST SKIPS THE EXPORT GATE. hooks/export_gate.py refuses a deck with no review round on
record, and a test deck never has one. Until 1.9.1 no test exported a deck at all: the gate tests
feed the hook command lines, and the carry cut's single-file export had never run. This file is
the ONE place that calls export_html.build() itself, without the gate. It exports only the
scratch deck it builds in a temporary folder, takes no deck from the command line, and so cannot
take anyone's deck past the gate. Every export a person asks for goes through export_html.py,
whose main() runs the gate first. Writing a review flag into a deck-state.json to get past the
gate is not the way: the flag is a record that a review happened.

The deck: six copies of the active pack's first template, with three marked pairs on top:
  1 → 2   `mark`  a 64 × 64 square that travels from the lower right to the upper right
  3 → 4   `tile`  a 64 × 64 square centred on its place by its own translate(-50%, -50%),
                  travelling from the lower right to the lower left (an element's own transform)
  5 → 6   `grow`  a 64 × 64 square that grows into a 360 × 240 card on its way to the upper
                  left (A9: a resize — the layout the slide being left hands over at the cut
                  travels through the export's srcdoc frames too)
Checks
  plan     choreograph.py plans the three carries (`mark` and `tile` travel, `grow` resizes)
  export   export_html.build() writes the file, offline, both slides carrying data-carry
  verify   verify_html_export.py passes: no request, no console error, every slide within its
           threshold of the static render, keys forward and back, ?static=1
  walk     real key presses on the export, 1 → 6 and back to 1, every animation frame sampled:
           on each of the six carried cuts the element is on show (opacity ≥ 0.9 on a visible
           stage) in every frame from the key press until it rests, a stand-in did travel
           (the carry cut played, not the deck's own), the counter moves, and 1.4 s after the
           press the arriving slide holds the element at rest and no stand-in shows on screen
           (one may stay in the hidden stage until that slide is next shown: not on screen).
A second deck, when the pack has templates that draw a chart at run time (ECharts, vendored at
`vendor/echarts@5/…`): the first template, two chart templates, the first again, exported and
verified. Until 1.11.0 the export's placeholder pattern could not match the "@" in that path,
so the library never loaded in the exported file and every chart was blank.
Needs node (the Tailwind CLI) and Playwright: prints "skipped" and exits 0 without them.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SCRIPTS = os.path.join(PLUGIN, "scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)

SQUARE = ('<div data-carry="{id}" style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
          'z-index:50;background:currentColor;border-radius:12px{extra}"></div>')
PAIRS = {1: ("mark", 1600, 820, ""), 2: ("mark", 1600, 180, ""),
         3: ("tile", 1600, 860, ";transform:translate(-50%,-50%)"), 4: ("tile", 300, 860, ";transform:translate(-50%,-50%)"),
         5: ("grow", 1000, 560, ""), 6: ("grow", 120, 200, "")}
SIZES = {6: (360, 240)}      # (64 × 64 elsewhere)

# every animation frame of the viewer: per stage its opacity and, inside it, the carried element's
WALK_JS = r"""
() => { const P = window.__walk = { log: [], press: null };
  document.addEventListener('keydown', () => { P.press = performance.now(); P.log = []; }, true);
  const chain = el => { let o = 1; for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const cs = getComputedStyle(e); if (cs.visibility === 'hidden' || cs.display === 'none') return 0; o *= parseFloat(cs.opacity); } return o; };
  const tick = () => { if (P.press !== null) { const row = { t: performance.now() - P.press, s: {}, standin: false, counter: (document.getElementById('counter') || {}).textContent };
      ['stage-a', 'stage-b'].forEach(id => { const st = document.getElementById(id), cs = getComputedStyle(st);
        const so = cs.visibility === 'hidden' ? 0 : parseFloat(cs.opacity); let el = {};
        try { const d = st.querySelector('iframe').contentDocument;
          d.querySelectorAll('[data-carry], [data-motion-standin]').forEach(e => {
            const k = e.getAttribute('data-carry') || e.getAttribute('data-motion-standin'); const v = so * chain(e);
            if (e.hasAttribute('data-motion-standin') && v > 0.02) row.standin = true;   // (a stand-in left in the hidden stage until that slide is next shown is not on screen)
            el[k] = Math.max(el[k] || 0, v); }); } catch (e) { el = null; }
        row.s[id] = el; });
      P.log.push(row); }
    requestAnimationFrame(tick); };
  requestAnimationFrame(tick); }
"""


def run(args, env=None):
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=900, env=env)


def make_deck(root, pack, stem):
    """Four slides of `stem`, the marked squares added, assembled then choreographed."""
    deck = os.path.join(root, "deck")
    os.makedirs(deck)
    env = dict(os.environ, DECK_DESIGN_SYSTEM=pack)
    files = []
    for n in range(1, 7):
        p = run([os.path.join(SCRIPTS, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(n), "--slug", f"carry-{n}"], env=env)
        if p.returncode:
            raise RuntimeError(f"new_slide: {p.stderr[-300:]}")
        f = f"{n:02d}-carry-{n}.html"
        path = os.path.join(deck, f)
        html = open(path, encoding="utf-8").read()
        i, x, y, extra = PAIRS[n]
        html, k = re.subn(r'(<div[^>]*\bid="slide"[^>]*>)', lambda m: m.group(1) + SQUARE.format(id=i, x=x, y=y, extra=extra, w=SIZES.get(n, (64, 64))[0], h=SIZES.get(n, (64, 64))[1]), html, count=1)
        if not k:
            raise RuntimeError(f"{stem}: no <div id=\"slide\">")
        open(path, "w", encoding="utf-8").write(html)
        files.append(f)
    state = {"deck": "Carry export test", "design_system": pack, "motion": {"enabled": True},
             "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": stem, "visual": "none"} for n, f in enumerate(files, 1)]}
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
    a = run([os.path.join(SCRIPTS, "assemble_deck.py"), "--deck-dir", deck], env=env)
    c = run([os.path.join(SCRIPTS, "choreograph.py"), "--deck-dir", deck], env=env)
    return deck, files, a, c


def walk(html, n_slides, carried, settle_ms=1800):
    """Real key presses on the export: ArrowRight to the last slide, ArrowLeft back to the first.
    → (rows, failures). `carried` = {(from, to): id} for the carried cuts (1-based)."""
    from playwright.sync_api import sync_playwright
    rows, fails = [], []
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        page.goto("file://" + html, wait_until="load")
        page.wait_for_function("window.__imprimaturViewer && window.__imprimaturViewer.state().ready", timeout=20000)
        page.wait_for_timeout(2500)
        page.evaluate(WALK_JS)
        cur = 1
        for key, to in [("ArrowRight", k) for k in range(2, n_slides + 1)] + [("ArrowLeft", k) for k in range(n_slides - 1, 0, -1)]:
            page.wait_for_function("!window.__imprimaturViewer.state().busy", timeout=10000)
            page.wait_for_timeout(settle_ms)     # the slide on stage has finished building
            page.keyboard.press(key)
            page.wait_for_timeout(1400)
            log = page.evaluate("window.__walk.log")
            state = page.evaluate("window.__imprimaturViewer.state()")
            row = {"cut": f"{cur}→{to}", "current": state["current"] + 1, "frames": len(log)}
            if state["current"] + 1 != to:
                fails.append(f"{key} on slide {cur}: the viewer is on slide {state['current'] + 1}, not {to}")
            i = carried.get((cur, to))
            if i:
                seen = [(r["t"], max([(v or {}).get(i, 0) for v in r["s"].values()] or [0])) for r in log if r["s"] and all(v is not None for v in r["s"].values())]
                within = [(t, v) for t, v in seen if t <= 1000]
                low = [(round(t), round(v, 2)) for t, v in within if v < 0.9]
                row.update(id=i, min_shown=round(min([v for _, v in within] or [0]), 3), frames_under=len(low), standin=any(r["standin"] for r in log))
                end = log[-1] if log else None
                act = None
                if end:
                    act = max(end["s"], key=lambda k: (end["s"][k] or {}).get(i, 0))
                row["end_shown"] = round(max((v or {}).get(i, 0) for v in end["s"].values()), 3) if end else None
                row["standin_at_end"] = bool(end and end["standin"])
                if not within:
                    fails.append(f"{row['cut']}: no frame sampled (the iframe documents could not be read)")
                if low:
                    fails.append(f"{row['cut']}: `{i}` under 0.9 opacity in {len(low)} frame(s) within 1 s of the press: {low[:4]}")
                if not row["standin"]:
                    fails.append(f"{row['cut']}: no stand-in seen — the deck's own cut played, not the carry cut")
                if row["standin_at_end"]:
                    fails.append(f"{row['cut']}: a stand-in is still on a visible stage 1.4 s after the press")
                if not row["end_shown"] or row["end_shown"] < 0.98:
                    fails.append(f"{row['cut']}: `{i}` not at rest on the arriving slide 1.4 s after the press ({row['end_shown']})")
            rows.append(row)
            cur = to
        b.close()
    return rows, fails


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--keep", default=None, help="build the deck and the export in this folder and keep them")
    a = ap.parse_args()
    results = []

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {str(detail)[:700]}" if detail and not ok else ""))

    try:
        import playwright  # noqa: F401
    except ImportError:
        print("playwright not installed — skipped")
        return 0
    if not shutil.which("node"):
        print("node not on PATH (no Tailwind CLI) — skipped")
        return 0
    from ds_config import load
    import export_html
    ds = load()
    stems = sorted(f[:-5] for f in os.listdir(ds.templates_dir) if f.endswith(".html"))
    root = os.path.abspath(a.keep) if a.keep else tempfile.mkdtemp(prefix="export-carry-")
    if a.keep:
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(root)
    try:
        deck, files, asm, cho = make_deck(root, ds.root, stems[0])
        check("assemble + choreograph: exit 0", asm.returncode == 0 and cho.returncode == 0, (asm.stderr + cho.stdout + cho.stderr)[-600:])
        check("plan: the three pairs carry (1 → 2 `mark`, 3 → 4 `tile`, the one with its own translate(-50%, -50%), 5 → 6 `grow` resizes 64×64 → 360×240)",
              "carry `mark` travels" in cho.stdout and "carry `tile` travels" in cho.stdout and "carry `grow` resizes 64×64 → 360×240" in cho.stdout,
              [l for l in cho.stdout.splitlines() if "carry" in l])
        out = os.path.join(root, "deck.html")
        size, n, _ = export_html.build(deck, out)          # (the test-only path: no gate, this scratch deck only — see the docstring)
        page = open(out, encoding="utf-8").read()
        check("export: the file is written, holds all six slides and the three carried pairs, and names no remote script",
              n == 6 and all(('data-carry=\\"%s\\"' % i) in page for i in ("mark", "tile", "grow"))     # (the slides sit JSON-encoded in the data block)
              and "cdn.jsdelivr" not in page and "cdn.tailwindcss" not in page, (n, size))
        v = run([os.path.join(HERE, "verify_html_export.py"), "--deck-dir", deck, "--html", out])
        check("verify_html_export.py: PASS (offline, faithful, keys forward and back, ?static=1)", v.returncode == 0, (v.stdout + v.stderr)[-900:])
        rows, fails = walk(out, n, {(1, 2): "mark", (2, 1): "mark", (3, 4): "tile", (4, 3): "tile", (5, 6): "grow", (6, 5): "grow"})
        for r in rows:
            print("      " + json.dumps(r))
        check("walk: real key presses 1 → 6 → 1 on the export land on every slide; on all six carried cuts the element stays on show in every frame, "
              "a stand-in travels, and it rests on the arriving slide with no stand-in left", not fails and len(rows) == 10, fails)

        # The same deck with ~1 s cuts: the viewer takes no key while one is running, so a verifier
        # that waits a fixed 700 ms presses Home into the cut End started and reports "Home did not
        # return to slide 1" (a deck ending on a closing slide's light-leak, 0.8 s, did).
        index = os.path.join(deck, "index.html")
        src = open(index, encoding="utf-8").read()
        m = re.search(r"window\.__DECK\s*=\s*(\{.*?\});\s*</script>", src, re.S)
        cfg = dict(json.loads(m.group(1)), transition={"type": "light-leak", "durationMs": 900}, transitions={})
        open(index, "w", encoding="utf-8").write(src[:m.start(1)] + json.dumps(cfg) + src[m.end(1):])
        slow = os.path.join(root, "slow-cuts.html")
        export_html.build(deck, slow)                          # (the same test-only path as above)
        sv = run([os.path.join(HERE, "verify_html_export.py"), "--deck-dir", deck, "--html", slow])
        check("verify_html_export.py: PASS on 1 s cuts too (it waits for each cut to end, End and Home included)",
              sv.returncode == 0, (sv.stdout + sv.stderr)[-900:])

        chart_stems = [s for s in stems if "echarts.init" in open(os.path.join(ds.templates_dir, s + ".html"), encoding="utf-8").read()]
        if chart_stems:
            cdeck = os.path.join(root, "chart-deck")
            os.makedirs(cdeck)
            env = dict(os.environ, DECK_DESIGN_SYSTEM=ds.root)
            seq = [stems[0], chart_stems[0], chart_stems[-1], stems[0]]
            cfiles = []
            for n, stem in enumerate(seq, 1):
                p = run([os.path.join(SCRIPTS, "new_slide.py"), "--deck-dir", cdeck, "--template", stem, "--n", str(n),
                         "--slug", f"chart-{n}"], env=env)
                if p.returncode:
                    raise RuntimeError(f"new_slide: {p.stderr[-300:]}")
                cfiles.append(f"{n:02d}-chart-{n}.html")
            json.dump({"deck": "Chart export test", "design_system": ds.root, "motion": {"enabled": True},
                       "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": s, "visual": "none"}
                                  for n, (f, s) in enumerate(zip(cfiles, seq), 1)]},
                      open(os.path.join(cdeck, "deck-state.json"), "w"), indent=2)
            ca = run([os.path.join(SCRIPTS, "assemble_deck.py"), "--deck-dir", cdeck], env=env)
            cc = run([os.path.join(SCRIPTS, "choreograph.py"), "--deck-dir", cdeck], env=env)
            check("chart deck: assemble + choreograph exit 0", ca.returncode == 0 and cc.returncode == 0, (ca.stderr + cc.stderr)[-600:])
            cout = os.path.join(root, "chart-deck.html")
            export_html.build(cdeck, cout)                     # (the same test-only path as above)
            cv = run([os.path.join(HERE, "verify_html_export.py"), "--deck-dir", cdeck, "--html", cout])
            check(f"chart deck ({', '.join(sorted(set(chart_stems[:1] + chart_stems[-1:])))}): the export loads the vendored chart library "
                  "(a path with '@'), and verify passes: no console error, charts faithful to the static slides", cv.returncode == 0,
                  (cv.stdout + cv.stderr)[-900:])
        else:
            print("      (no template in this pack draws a chart at run time: the chart export is not exercised)")

        # a glyph carried in, then driven round the slide by a director's travel (`token`, 2026-12): the
        # export plays it, verify finds every slide faithful to its static render, and the walk sees the
        # carry hand the glyph over (on show in every frame, one stand-in, none left)
        import test_motion_harness as tmh
        tdeck = os.path.join(root, "token-deck")
        _, tcho = tmh.build_token_deck(tdeck, ds.root, stem=stems[0])
        check("token deck: choreograph plans the carry and the scene's travel of the carried glyph", tcho.returncode == 0 and "carry `tractor` travels" in tcho.stdout,
              (tcho.stdout + tcho.stderr)[-500:])
        tout = os.path.join(root, "token-deck.html")
        export_html.build(tdeck, tout)                     # (the same test-only path as above)
        tv = run([os.path.join(HERE, "verify_html_export.py"), "--deck-dir", tdeck, "--html", tout])
        check("token deck: verify_html_export.py PASS — every slide faithful to its static render with the travel in the file", tv.returncode == 0, (tv.stdout + tv.stderr)[-900:])
        trows, tfails = walk(tout, 2, {(1, 2): "tractor", (2, 1): "tractor"}, settle_ms=4200)
        for r in trows:
            print("      " + json.dumps(r))
        check("token deck: real key presses 1 → 2 → 1 — the carried glyph is on show in every frame of both cuts, a stand-in travels, none is left", not tfails and len(trows) == 2, tfails)
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
