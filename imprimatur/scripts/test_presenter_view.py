#!/usr/bin/env python3
"""The presenter view (N in the deck viewer): the slide on stage, the next step or slide, the
speaker notes, timers, and two windows that move together.

    python3 test_presenter_view.py [--no-browser] [--keep DIR] [--shots DIR]

On the active pack (DECK_DESIGN_SYSTEM): five slides from its first five templates, each given
notes in one of the convention's spellings (skills/pptx-export/SKILL.md § Speaker notes
convention) or none, assembled as a motion deck (presenter steps on) and as a plain deck.

  notes      speaker_notes.extract() reads every spelling, ignores ordinary comments, takes
             data-seconds; assemble_deck.py writes them into index.html (#deck-notes) for both
             viewers; a slide without notes is left out
  parity     (browser) the PPTX extractor's NOTES_JS reads the same paragraphs from each slide
  motion     (browser) index.html?steps=1: no window opens and the page is unchanged until N;
             N opens the view on slide 1 with its notes and its target; every press, alternately
             in the view and in the deck, leaves both on the same slide (the same #slide text) and
             the same step ("step k of n", the view's preview frozen at that step); the notes
             follow the slide; the timers run; a screenshot of the view measured (panel sizes)
  export     (browser) the single-file export, network blocked: N opens the view, the notes are
             in it, the step preview is the embedded document frozen at its step, zero requests
  plain      (browser) the plain viewer (no motion): N, notes, keys in both windows
Needs node (the Tailwind CLI) for the decks; prints what it skipped.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PLUGIN, "skills", "html-export", "scripts"))
import speaker_notes  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-700:]}" if detail and not ok else ""))


def run(args, env=None):
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=600, env=env)


# one spelling per slide; the fifth has none
NOTES = [
    ('<aside class="notes" style="display:none" data-seconds="3">\n  <p>Open with the cost of context loss &amp; the hour it takes.</p>\n'
     '  <p>Hand over to the demo.</p>\n</aside>',
     ["Open with the cost of context loss & the hour it takes.", "Hand over to the demo."], 3),
    ('<!-- Footer chrome -->\n<!-- notes: Short form works too.\n\nBlank lines split paragraphs. -->',
     ["Short form works too.", "Blank lines split paragraphs."], None),
    ('<aside class="speaker-notes" style="display:none" data-speaker-notes="Pause here for questions." data-seconds="90s">ignored</aside>',
     ["Pause here for questions."], 90),
    ('<div class="speaker-notes" style="display:none">Two lines\n   of one paragraph,\n\nthen a second.</div>',
     ["Two lines of one paragraph,", "then a second."], None),
    ("", [], None),
]


def unit_checks():
    for i, (html, want, secs) in enumerate(NOTES):
        got = speaker_notes.extract("<html><body><div id='slide'><h1>T</h1></div>" + html + "</body></html>")
        check(f"notes: spelling {i + 1} reads as the PPTX export reads it ({len(want)} paragraph(s), target {secs})",
              got == {"notes": want, "seconds": secs}, got)
    got = speaker_notes.extract("<body><!-- a scaffolding comment --><p>visible</p><br><img src=x></body>")
    check("notes: ordinary comments and slide text are never notes", got == {"notes": [], "seconds": None}, got)
    s = speaker_notes.script_json({"a.html": {"notes": ["</script><!-- x"], "seconds": None}})
    check("notes: the JSON is safe inside a <script> element", "</" not in s and "<!--" not in s and json.loads(s)["a.html"]["notes"] == ["</script><!-- x"], s)


def stepped_slides(deck):
    man = json.load(open(os.path.join(deck, "motion", "motion.json")))
    return {s["file"]: len(s.get("steps") or []) for s in man.get("slides", []) if len(s.get("steps") or []) > 1}


def make_deck(root, ds, stems, motion, extra=()):
    deck = os.path.join(root, "deck")
    shutil.rmtree(deck, ignore_errors=True)
    os.makedirs(deck)
    env = dict(os.environ, DECK_DESIGN_SYSTEM=ds.root)
    files = []
    for n, stem in enumerate(stems, 1):
        p = run([os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(n), "--slug", f"pv-{n}"], env=env)
        if p.returncode:
            check(f"new_slide {stem}", False, p.stderr)
            return None, None
        f = f"{n:02d}-pv-{n}.html"
        path = os.path.join(deck, f)
        html = open(path, encoding="utf-8").read()
        block = NOTES[n - 1][0]
        if block:
            i = html.rfind("</body>")
            html = html[:i] + block + "\n" + html[i:]
            open(path, "w", encoding="utf-8").write(html)
        files.append(f)
    state = {"deck": "Presenter view test", "design_system": ds.root, "motion": motion,
             "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": t, "visual": "none"}
                        for n, (f, t) in enumerate(zip(files, stems), 1)]}
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
    p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=env)
    if p.returncode == 2:
        print("skipped: assemble_deck.py could not make the deck offline (Tailwind CLI)")
        return None, None
    if p.returncode:
        check("assemble_deck.py", False, p.stdout + p.stderr)
        return None, None
    if motion.get("enabled"):
        p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env)
        check("choreograph.py plans the motion deck", p.returncode == 0, p.stdout[-400:] + p.stderr[-400:])
        # the step checks need one stepped slide: the planner decides from the layout, so the last
        # slide (the one without notes) tries the pack's next templates until one is planned in steps
        tried = False
        for stem in extra:
            if p.returncode or stepped_slides(deck):
                break
            tried = True
            os.remove(os.path.join(deck, files[-1]))
            q = run([os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(len(files)),
                     "--slug", f"pv-{len(files)}"], env=env)
            if q.returncode:
                break
            state["slides"][-1]["template"] = stem
            json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
            p = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--files", files[-1]], env=env)
        if tried:     # (the slide list is the same; the stylesheet must cover the new slide)
            run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=env)
    return deck, files


def index_notes(deck):
    idx = open(os.path.join(deck, "index.html"), encoding="utf-8").read()
    m = re.search(r'<script type="application/json" id="deck-notes">(.*?)</script>', idx, re.S)
    return (json.loads(m.group(1)) if m else None), idx


def expected(files):
    return {f: {"notes": NOTES[i][1], "seconds": NOTES[i][2]} for i, f in enumerate(files) if NOTES[i][1] or NOTES[i][2]}


def want_notes(files, k):
    paras = NOTES[k][1]
    return " ".join(paras) if paras else "No speaker notes for this slide."


def browser_checks(ds, motion_deck, mfiles, plain_deck, pfiles, root, shots):
    from playwright.sync_api import sync_playwright
    import verify_html_export as vhe
    from verify_html_export import PRESENTER_STATE, presenter_agrees, presenter_frame

    src = open(os.path.join(PLUGIN, "skills", "pptx-export", "scripts", "extract_ir.py"), encoding="utf-8").read()
    notes_js = re.search(r'NOTES_JS = r"""(.*?)"""', src, re.S).group(1)
    not_webdriver = "Object.defineProperty(navigator,'webdriver',{get:()=>false})"

    def norm(t):
        return re.sub(r"\s+", " ", t or "").strip()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])

        # ── parity with the PPTX export's extractor ──
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = ctx.new_page()
        same = []
        for i, f in enumerate(mfiles):
            page.goto("file://" + os.path.join(motion_deck, f) + "?static=1", wait_until="load")
            same.append(page.evaluate(notes_js) == NOTES[i][1])
        check(f"parity: the PPTX extractor (extract_ir.py NOTES_JS) reads the same notes from all {len(mfiles)} slides", all(same), same)
        ctx.close()

        # ── the motion deck, presenter steps on ──
        stepped = stepped_slides(motion_deck)
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
        ctx.add_init_script(not_webdriver)
        outside, errors = [], []
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:", "about:")) else (outside.append(r.request.url), r.abort()))
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("file://" + os.path.join(motion_deck, "index.html") + "?steps=1", wait_until="load")
        vhe.PLAIN["on"] = False
        vhe.settle(page)
        body = "() => [...document.body.children].map(e => e.tagName + '#' + e.id + ':' + getComputedStyle(e).display).join('|')"
        b0 = page.evaluate(body)
        check("motion: the presenter script adds nothing to the audience window (no element, no window) until N",
              len(ctx.pages) == 1 and "p-" not in b0 and page.evaluate("typeof window.__imprimaturPresenter") == "function", b0)
        with page.expect_popup() as pi:
            page.keyboard.press("n")
        pop = pi.value
        pop.on("pageerror", lambda e: errors.append("view: " + str(e)))
        pop.wait_for_load_state()
        ok, d = presenter_agrees(page, pop)
        st = pop.evaluate(PRESENTER_STATE)
        check("motion: N opens the view on slide 1, the same slide as the room, with slide 1's notes and its 0:03 target",
              ok and st["pos"] == f"Slide 1 / {len(mfiles)}" and norm(st["notes"]) == want_notes(mfiles, 0)
              and st["slide_time"].endswith("/ 0:03") and st["next"].startswith("Next:"), [d, st])
        pop.wait_for_timeout(3300)
        over = pop.evaluate("document.getElementById('p-slide-time').className")
        st2 = pop.evaluate(PRESENTER_STATE)
        check("motion: the timers run; past its target the slide's time is marked", "over" in over and st2["elapsed"] != st["elapsed"]
              and re.match(r"^\d+:\d\d$", st2["elapsed"]) and re.match(r"^\d\d:\d\d$", pop.evaluate("document.querySelector('#p-clock b').textContent")),
              [over, st, st2])
        # measured, not eyeballed: the panels of the view
        if shots:
            os.makedirs(shots, exist_ok=True)
            pop.screenshot(path=os.path.join(shots, "presenter-" + re.sub(r"[^a-z0-9]+", "-", ds.name.lower()).strip("-") + ".png"))
        boxes = pop.evaluate("""() => { const r = id => { const b = document.getElementById(id).getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map(Math.round); };
            return {vw: innerWidth, vh: innerHeight, current: r('p-current'), next: r('p-next'), notes: r('p-notes'),
                    notes_font: getComputedStyle(document.getElementById('p-notes')).fontSize}; }""")
        c, nx, nt = boxes["current"], boxes["next"], boxes["notes"]
        inside = all(b[0] >= 0 and b[1] >= 0 and b[0] + b[2] <= boxes["vw"] and b[1] + b[3] <= boxes["vh"] for b in (c, nx, nt))
        print(f"      view {boxes['vw']}x{boxes['vh']}: current {c[2]}x{c[3]} at ({c[0]},{c[1]}), next {nx[2]}x{nx[3]}, notes {nt[2]}x{nt[3]} ({boxes['notes_font']})")
        check("motion: the view's panels measured — current slide the largest, both previews 16:9, all on screen, notes readable",
              inside and c[2] * c[3] > 2 * nx[2] * nx[3] and abs(c[2] / c[3] - 16 / 9) < 0.02 and abs(nx[2] / nx[3] - 16 / 9) < 0.02
              and nt[3] >= 150 and float(boxes["notes_font"][:-2]) >= 18, boxes)
        # walk the deck: odd presses in the view, even ones in the room
        walk, bad, step_seen = [], [], []
        for press in range(len(mfiles) + sum(n_ - 1 for n_ in stepped.values()) - 1):
            target = pop if press % 2 == 0 else page
            before = page.evaluate("window.__imprimaturViewer.state()")
            target.keyboard.press("ArrowRight")
            page.wait_for_function("(b) => { const s = window.__imprimaturViewer.state(); return !s.busy && (s.current !== b.current || s.stage !== b.stage) && (s.stages <= 1 || !s.stepping || s.settled); }",
                                   arg=before, timeout=20000)
            vs = page.evaluate("window.__imprimaturViewer.state()")
            ok, d = presenter_agrees(page, pop)
            st = pop.evaluate(PRESENTER_STATE)
            want_step = f"step {vs['stage'] + 1} of {vs['stages']}" if vs["stepping"] and vs["stages"] > 1 else ""
            good = ok and norm(st["notes"]) == want_notes(mfiles, vs["current"]) and st["step"] == want_step
            if want_step:
                fr = presenter_frame(pop)
                frozen = fr.evaluate("() => { const m = window.__imprimaturMotion; return m ? {stage: m.stage, settled: m.settled, static: m.static} : null; }") if fr else None
                last = vs["stage"] >= vs["stages"] - 1
                good = good and frozen is not None and (frozen["static"] if last else (frozen["stage"] == vs["stage"] and frozen["settled"]))
                good = good and (st["next"] == f"Next: step {vs['stage'] + 2} of {vs['stages']}" if not last else st["next"].startswith("Next"))
                step_seen.append((vs["current"] + 1, st["step"], frozen))
            walk.append((("view" if target is pop else "room"), vs["current"] + 1, st["step"]))
            if not good:
                bad.append({"press": press, "by": "view" if target is pop else "room", "viewer": vs, "view": st, "agree": d})
        check(f"motion: {len(walk)} presses alternately in the view and in the room — both windows on the same slide and step, notes following, after every one",
              not bad and walk and walk[-1][1] == len(mfiles), bad[:2] or walk)
        if stepped:
            check(f"motion: a stepped slide shows 'step k of n' and its preview frozen at that step ({len(step_seen)} steps seen on {sorted(stepped)})",
                  len(step_seen) >= 2, step_seen)
        else:
            print(f"(motion: none of the first twenty {ds.name} templates was planned in steps — the step checks did not run)")
        st = pop.evaluate(PRESENTER_STATE)
        check("motion: on the last slide the next panel says the deck ends; the slide without notes says so",
              pop.evaluate("getComputedStyle(document.getElementById('p-end')).display") == "flex"
              and norm(st["notes"]) == "No speaker notes for this slide.", st)
        pop.keyboard.press("Home")
        page.wait_for_function("() => { const s = window.__imprimaturViewer.state(); return !s.busy && s.current === 0; }", timeout=20000)
        ok, d = presenter_agrees(page, pop)
        check("motion: Home in the view takes both windows back to slide 1", ok, d)
        pop.close()
        check("motion: closed, the audience window is as it was; no request left the folder, no page error",
              page.evaluate(body) == b0 and not outside and not errors, [outside[:3], errors[:3]])
        ctx.close()

        # ── the single-file export ──
        import export_html
        out = os.path.join(root, "presenter.html")
        try:
            export_html.build(motion_deck, out)
            built = True
        except SystemExit as e:
            built = False
            check("export: export_html.build() writes the file", False, f"exit {e.code}")
        if built:
            ctx = browser.new_context(viewport={"width": 1600, "height": 900})
            ctx.add_init_script(not_webdriver)
            attempts, errors, files_read = [], [], []
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:", "about:")) else (attempts.append(r.request.url), r.abort()))
            ctx.on("request", lambda r: files_read.append(r.url) if r.url.startswith("file:") else None)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("file://" + out + "?steps=1", wait_until="load")
            vhe.settle(page)
            fails, rep = vhe.presenter_check(page, len(mfiles), errors)
            check("export: verify_html_export.presenter_check passes on the single file (opens, agrees, keys both ways, room unchanged)", not fails, [fails, rep])
            with page.expect_popup() as pi:
                page.keyboard.press("N")
            pop = pi.value
            ok, d = presenter_agrees(page, pop)
            st = pop.evaluate(PRESENTER_STATE)
            check("export: the view carries the notes embedded in the file", ok and norm(st["notes"]) == want_notes(mfiles, 0), [d, st])
            if stepped:
                first = mfiles.index(sorted(stepped)[0])
                pop.keyboard.press(str(first + 1)); pop.keyboard.press("Enter")
                page.wait_for_function(f"() => {{ const s = window.__imprimaturViewer.state(); return !s.busy && s.current === {first} && (!s.stepping || s.stages <= 1 || s.settled); }}", timeout=20000)
                ok, d = presenter_agrees(page, pop)
                fr = presenter_frame(pop)
                info = fr.evaluate("() => ({step: window.__IMPRIMATUR_STEP || null, stage: window.__imprimaturMotion && window.__imprimaturMotion.stage, url: location.href})") if fr else None
                vs = page.evaluate("window.__imprimaturViewer.state()")
                check("export: digits + Enter in the view jump both windows; the step preview is the embedded slide frozen at the room's step",
                      ok and info and info["url"] == "about:srcdoc" and (info["step"] == vs["stage"] + 1 and info["stage"] == vs["stage"] if vs["stages"] > 1 and vs["stage"] < vs["stages"] - 1 else True),
                      [d, info, vs])
            pop.close()
            from urllib.parse import unquote
            extra = sorted({u for u in files_read if unquote(u.split("?")[0]) != unquote("file://" + out)})
            check("export: zero network requests, no file read beside the page itself, no page error", not attempts and not extra and not errors,
                  [attempts[:3], extra[:3], errors[:3]])
            ctx.close()

        # ── the plain viewer ──
        if plain_deck:
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
            errors = []
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("file://" + os.path.join(plain_deck, "index.html"), wait_until="load")
            vhe.PLAIN["on"] = True       # (a folder deck: its slide is another file:// document, so no contentDocument here)
            page.wait_for_function("() => document.getElementById('counter').textContent.trim().startsWith('1 /')")
            fails, rep = vhe.presenter_check(page, len(pfiles), errors)
            check("plain: presenter_check passes on the plain viewer", not fails, [fails, rep])
            with page.expect_popup() as pi:
                page.keyboard.press("n")
            pop = pi.value
            seen = []
            for k in range(len(pfiles)):
                if k:
                    (pop if k % 2 else page).keyboard.press("ArrowRight")
                    page.wait_for_function(f"() => document.getElementById('counter').textContent.trim().startsWith('{k + 1} /')")
                ok, d = presenter_agrees(page, pop)
                st = pop.evaluate(PRESENTER_STATE)
                seen.append(ok and norm(st["notes"]) == want_notes(pfiles, k) and st["step"] == "")
            check(f"plain: {len(pfiles)} slides walked from both windows — same slide, its notes, no step label", all(seen), seen)
            pop.close()
            check("plain: no page error", not errors, errors[:3])
            ctx.close()
            vhe.PLAIN["on"] = False
        browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--keep", help="build the decks here and leave them")
    ap.add_argument("--shots", help="write the presenter view's screenshot here")
    a = ap.parse_args()
    unit_checks()
    if not shutil.which("node"):
        print("skipped: the decks (no node: the Tailwind CLI)")
        return report()
    from ds_config import load
    ds = load()
    all_stems = sorted(os.path.splitext(f)[0] for f in os.listdir(ds.templates_dir) if f.endswith(".html"))
    stems = all_stems[:5]
    root = a.keep or tempfile.mkdtemp(prefix="presenter-view-")
    os.makedirs(root, exist_ok=True)
    try:
        mdeck, mfiles = make_deck(os.path.join(root, "motion"), ds, stems,
                                  {"enabled": True, "transition": "crossfade", "steps": True}, extra=all_stems[5:20]) if ds.motion_enabled() else (None, None)
        pdeck, pfiles = make_deck(os.path.join(root, "plain"), ds, stems, {"enabled": False})
        for kind, deck, files in (("motion", mdeck, mfiles), ("plain", pdeck, pfiles)):
            if not deck:
                continue
            got, idx = index_notes(deck)
            check(f"notes: assemble_deck.py writes the slides' notes into the {kind} viewer's index.html, slides without notes left out",
                  got == expected(files), got)
            check(f"notes: the {kind} viewer carries the presenter script and answers N",
                  "window.__imprimaturPresenter = function" in idx and ("presenter.open()" in idx or "viewer.js" in idx))
        if not a.no_browser and mdeck:
            try:
                import playwright  # noqa: F401
            except ImportError:
                print("skipped: the browser checks (no playwright)")
                return report()
            browser_checks(ds, mdeck, mfiles, pdeck, pfiles, root, a.shots)
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    return report()


def report():
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
