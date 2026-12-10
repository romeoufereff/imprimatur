#!/usr/bin/env python3
"""Offline folder deck gate — run from validate_all.sh.

Pure (always):
  slide forms     every template of the active pack goes offline and comes back byte for byte;
                  a second pass changes nothing; the stylesheet link is the last thing in the
                  head before the motion block; nothing a browser would fetch is left.
  refusals        Tailwind CDN plugins, a text/tailwindcss block, an unknown runtime script:
                  OfflineError, never a half-converted slide.
  motion block    the patterns here equal choreograph.py's; an existing block is pointed at
                  the deck's GSAP; gsap_url() answers local only when the file is there.
  fingerprint     the stylesheet's "compiled from" mark moves with a class or the config, and
                  with nothing else (text, the motion block, the offline form itself).
  no CLI          assemble_deck.py with no node on PATH: exit 2, NOTHING written; --cdn in
                  the same environment builds the network deck and says so.

With node (skipped, loudly, when node is missing):
  assemble        vendor/tailwind.css, GSAP for a motion deck, an npm file a template named on
                  jsdelivr; deck-metadata.json records it; a re-run is byte-identical;
                  --check-offline passes, then FAILS on a slide edited since (stale sheet) and
                  on a remote image; the export gate blocks the stale folder; refresh() (what
                  qa.py calls) rebuilds it; --cdn and back gives the same bytes again.

With a browser (skipped with --no-browser):
  qa.py             a slide edited after assembly: qa.py recompiles before it renders.
  the two commands  assemble + choreograph, twice: byte-identical; the block loads vendor GSAP.
  verify            verify_offline_deck.py passes the deck (0 outside requests, 0 console
                    errors, every slide within the threshold of its CDN twin, motion played),
                    and FAILS the same deck turned back to CDN, naming the requests.

Usage:  python3 scripts/test_deck_offline.py [--no-browser]
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ds_config import load  # noqa: E402
import choreograph  # noqa: E402
import deck_offline as off  # noqa: E402

CDN_HEAD = ('<!DOCTYPE html><html><head><meta charset="utf-8">\n'
            '<script src="https://cdn.tailwindcss.com"></script>\n<script>\n  tailwind.config = { theme: {} };\n</script>\n'
            '<style>#slide{width:1920px;height:1080px}</style>\n  </head>\n'
            '<body><div id="slide" class="p-4">x</div></body></html>\n')


def run(args, **kw):
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=600, **kw)


def tree_hash(root):
    out = {}
    for r, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(r, f)
            out[os.path.relpath(p, root)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


def make_deck(root, ds, stems, motion):
    deck = os.path.join(root, "deck")
    os.makedirs(deck)
    files = []
    for n, stem in enumerate(stems, 1):
        slug = stem.split("-", 1)[1] if "-" in stem else stem
        p = run([os.path.join(HERE, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(n), "--slug", slug],
                env={**os.environ, "DECK_DESIGN_SYSTEM": ds.root})
        if p.returncode:
            raise RuntimeError(f"new_slide {stem}: {p.stderr[-300:]}")
        files.append(f"{n:02d}-{slug}.html")
    state = {"deck": "Offline Test", "design_system": ds.root,
             "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": t, "visual": "none"}
                        for n, (f, t) in enumerate(zip(files, stems), 1)]}
    if motion:
        state["motion"] = {"enabled": True, "transition": "crossfade"}
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
    return deck, files


def main():
    no_browser = "--no-browser" in sys.argv
    results = []

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {str(detail)[:500]}" if detail and not ok else ""))

    ds = load()
    templates = sorted(glob.glob(os.path.join(ds.templates_dir, "*.html")))
    stems = [os.path.basename(t)[:-5] for t in templates]

    # ── slide forms, on the pack's own templates (read, never written) ────────────────────
    bad_trip, bad_twice, bad_remote, bad_link, n_tw = [], [], [], [], 0
    for t in templates:
        src = off.read(t)
        o = off.to_offline(src)
        n_tw += off.uses_tailwind(src)
        if off.to_cdn(o) != src:
            bad_trip.append(os.path.basename(t))
        if off.to_offline(o) != o:
            bad_twice.append(os.path.basename(t))
        if off.remote_refs(o):
            bad_remote.append((os.path.basename(t), off.remote_refs(o)[:2]))
        if off.uses_tailwind(src) and not re.search(re.escape(off.LINK) + r"\s*</head>", o):
            bad_link.append(os.path.basename(t))
    check(f"{len(templates)} templates ({n_tw} on Tailwind): offline and back is byte-identical", templates and not bad_trip, bad_trip[:5])
    check("to_offline twice equals once", not bad_twice, bad_twice[:5])
    check("the stylesheet link is the last thing in the head (where the CDN runtime put its <style>)", not bad_link, bad_link[:5])
    check("an offline template names nothing a browser would fetch", not bad_remote, bad_remote[:3])

    o = off.to_offline(CDN_HEAD)
    check("the CDN tag and the config are switched off, not removed",
          'type="text/plain" data-cdn-src="https://cdn.tailwindcss.com"' in o and off.CFG_OFF in o
          and "tailwind.config = { theme: {} }" in o and '<script src="https://cdn.tailwindcss.com"' not in o, o[:400])
    check("an indented </head> survives the round trip", off.to_cdn(o) == CDN_HEAD)
    check("strip_tailwind_runtime gives the same slide from either form",
          off.strip_tailwind_runtime(o) == off.strip_tailwind_runtime(CDN_HEAD) and "tailwind" not in off.strip_tailwind_runtime(o))
    npm = CDN_HEAD.replace("<style>", '<script src="https://cdn.jsdelivr.net/npm/somelib@5/dist/somelib.min.js"></script>\n<style>')
    on = off.to_offline(npm)
    check("a jsdelivr npm script is pointed at vendor/<pkg>@<range>/ and remembers its URL",
          '<script src="vendor/somelib@5/dist/somelib.min.js" data-cdn-src="https://cdn.jsdelivr.net/npm/somelib@5/dist/somelib.min.js"></script>' in on
          and off.to_cdn(on) == npm and not off.remote_refs(on), on[:600])

    # ── refusals ──────────────────────────────────────────────────────────────────────────
    def refuses(html):
        try:
            off.to_offline(html, name="seeded")
        except off.OfflineError as e:
            return str(e)
        return ""
    check("Tailwind CDN plugins are refused", "plugins" in refuses(CDN_HEAD.replace("tailwindcss.com", "tailwindcss.com?plugins=forms")))
    check("a text/tailwindcss block is refused",
          "text/tailwindcss" in refuses(CDN_HEAD.replace("<style>", '<style type="text/tailwindcss">.a{@apply p-4}</style><style>')))
    check("a runtime call in an unknown script form is refused",
          "does not know" in refuses(CDN_HEAD.replace("<script>\n  tailwind.config", '<script defer>\n  tailwind.config')))
    refs = off.remote_refs('<img src="https://x.test/a.png"><a href="https://x.test/page">l</a><svg xmlns="http://www.w3.org/2000/svg">'
                           '<image href="https://x.test/b.svg"/></svg><style>@import "https://x.test/f.css"; a{background:url(https://x.test/c.png)}</style>'
                           '<script type="text/plain" data-cdn-src="https://cdn.tailwindcss.com"></script>')
    check("remote_refs: image, svg image, @import and url() are fetches; a hyperlink, a namespace and a switched-off tag are not",
          refs == ["https://x.test/a.png", "https://x.test/b.svg", "https://x.test/f.css", "https://x.test/c.png"], refs)

    # ── the motion block ──────────────────────────────────────────────────────────────────
    check("the block patterns equal choreograph.py's",
          off.MOTION_BLOCK_RE.pattern == choreograph.BLOCK_RE.pattern and off.MOTION_BLOCK_RE.flags == choreograph.BLOCK_RE.flags
          and off.MOTION_SPEC_OPEN == f'<script id="{choreograph.SPEC_ID}"')
    spec = {"v": 1, "file": "01-a.html", "beats": [], "gsapUrl": "https://cdn.example/gsap.min.js"}
    block = choreograph.block_for(spec, "https://cdn.example/gsap.min.js")
    with_block = CDN_HEAD.replace("  </head>", "  " + block + "</head>")
    ob = off.to_offline(with_block, gsap=True)
    check("the link goes in right before an existing motion block", off.LINK + off.MOTION_SPEC_OPEN in ob, ob[-700:])
    check("an existing block is pointed at the deck's GSAP (attribute and spec)",
          f'data-gsap="{off.GSAP_LOCAL}"' in ob and f'"gsapUrl":"{off.GSAP_LOCAL}"' in ob and "cdn.example" not in ob)
    check("choreograph's strip + inject leaves the link where it is",
          choreograph.strip_block(ob).count(off.LINK) == 1 and off.to_cdn(ob, gsap_url="https://cdn.example/gsap.min.js") == with_block)
    with tempfile.TemporaryDirectory() as t:
        check("gsap_url: the pack's URL while the deck has no copy", off.gsap_url(t, "PACK") == "PACK" and off.gsap_url(None, "PACK") == "PACK")
        os.makedirs(os.path.join(t, "vendor"))
        open(os.path.join(t, "vendor", "gsap.min.js"), "w").write("//")
        check("gsap_url: the deck's copy once it is there", off.gsap_url(t, "PACK") == off.GSAP_LOCAL)

    fp = off.fingerprint([CDN_HEAD])
    check("fingerprint: the same for the CDN form, the offline form and a choreographed slide",
          fp == off.fingerprint([o]) == off.fingerprint([ob]) and re.fullmatch(r"[0-9a-f]{16}", fp))
    check("fingerprint: a text edit does not move it; a new class or a config change does",
          fp == off.fingerprint([CDN_HEAD.replace(">x<", ">other words<")])
          and fp != off.fingerprint([CDN_HEAD.replace('class="p-4"', 'class="p-4 mt-2"')])
          and fp != off.fingerprint([CDN_HEAD.replace("theme: {}", "theme: { extend: {} }")]))

    # ── no CLI: exit 2, nothing written ───────────────────────────────────────────────────
    pick = [stems[0], stems[len(stems) // 2], stems[-1]] if len(stems) >= 3 else stems
    npm_tpl = next((s for s, t in zip(stems, templates) if off.NPM_CDN_RE.search(off.read(t))), None)
    motion = bool(ds.motion_enabled())
    no_node = {**os.environ, "DECK_DESIGN_SYSTEM": ds.root, "PATH": "/nonexistent"}
    with tempfile.TemporaryDirectory() as t:
        deck, files = make_deck(t, ds, pick, motion)
        before = tree_hash(deck)
        p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=no_node)
        check("no node: assemble_deck exits 2 and says the deck cannot be made offline",
              p.returncode == 2 and "cannot be made offline" in p.stderr and "--cdn" in p.stderr, (p.returncode, p.stderr[-300:]))
        check("no node: nothing was written", tree_hash(deck) == before, sorted(set(tree_hash(deck)) ^ set(before))[:5])
        p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck, "--cdn"], env=no_node)
        meta = json.load(open(os.path.join(deck, "deck-metadata.json"))) if p.returncode == 0 else {}
        check("no node: --cdn builds the network deck and records it as not offline",
              p.returncode == 0 and "needs the network" in p.stdout and meta.get("offline") == {"enabled": False, "complete": False}
              and all(tree_hash(deck)[f] == before[f] for f in files), (p.returncode, p.stdout[-300:], p.stderr[-300:]))
    with tempfile.TemporaryDirectory() as t:
        deck = os.path.join(t, "deck")
        os.makedirs(deck)
        open(os.path.join(deck, "01-a.html"), "w").write('<!DOCTYPE html><html><head></head><body><div id="slide">a</div></body></html>')
        json.dump({"deck": "Plain", "slides": [{"n": 1, "file": "01-a.html"}]}, open(os.path.join(deck, "deck-state.json"), "w"))
        p = run([os.path.join(HERE, "assemble_deck.py"), "--deck-dir", deck], env=no_node)
        check("a deck with no Tailwind slide assembles without node (nothing to localise)",
              p.returncode == 0 and "nothing to localise" in p.stdout and not os.path.isdir(os.path.join(deck, "vendor")), (p.returncode, p.stderr[-300:]))

    # ── assemble, with the CLI ────────────────────────────────────────────────────────────
    if not shutil.which("node"):
        print("(skipped: node not found — the compile, the vendoring and the browser checks did not run)")
    else:
        env = {**os.environ, "DECK_DESIGN_SYSTEM": ds.root}
        asm = [os.path.join(HERE, "assemble_deck.py"), "--deck-dir"]
        with tempfile.TemporaryDirectory() as t:
            deck, files = make_deck(t, ds, pick + ([npm_tpl] if npm_tpl and npm_tpl not in pick else []), motion)
            templates_before = {f: off.read(os.path.join(deck, f)) for f in files}
            p = run(asm + [deck], env=env)
            meta = json.load(open(os.path.join(deck, "deck-metadata.json"))) if p.returncode == 0 else {}
            o = meta.get("offline") or {}
            sheet = os.path.join(deck, "vendor", "tailwind.css")
            check("assemble: exit 0, vendor/tailwind.css written, every slide offline",
                  p.returncode == 0 and os.path.isfile(sheet) and os.path.getsize(sheet) > 2000
                  and all(off.LINK in off.read(os.path.join(deck, f)) for f in files), (p.returncode, p.stderr[-400:]))
            check("assemble: deck-metadata.json records the offline build as complete",
                  o.get("enabled") is True and o.get("complete") is True and o.get("tailwind") == off.TW_VERSION
                  and o.get("stylesheet") == off.STYLESHEET and o.get("remote") == [], o)
            check("assemble: a motion deck carries GSAP, a plain one does not",
                  os.path.isfile(os.path.join(deck, "vendor", "gsap.min.js")) == motion
                  and os.path.isfile(os.path.join(deck, "vendor", "MotionPathPlugin.min.js")) == motion)
            if npm_tpl:
                v = (o.get("vendored") or [{}])[0]
                vdir = os.path.join(deck, "vendor", f"{v.get('package')}@{v.get('range')}")
                check(f"assemble: the npm file {npm_tpl} loads is in the deck with its licence",
                      v.get("file") and os.path.isfile(os.path.join(deck, v["file"]))
                      and any(re.match(r"LICEN", n, re.I) for n in os.listdir(vdir)), o.get("vendored"))
            else:
                print("(no template of this pack loads an npm file from jsdelivr — vendoring not exercised on the pack)")
            check("assemble: the slides turn back into the templates' bytes",
                  all(off.to_cdn(off.read(os.path.join(deck, f))) == templates_before[f] for f in files))
            h1 = tree_hash(deck)
            p2 = run(asm + [deck], env=env)
            h2 = tree_hash(deck)
            check("assemble again: byte-identical folder", p2.returncode == 0 and h1 == h2, [k for k in h1 if h1[k] != h2.get(k)][:5])
            p = run(asm + [deck, "--check-offline"], env=env)
            check("--check-offline: exit 0 on the fresh deck", p.returncode == 0 and "offline:" in p.stdout, (p.returncode, p.stdout[-300:], p.stderr[-300:]))

            target = os.path.join(deck, files[0])
            fresh = off.read(target)
            open(target, "w", encoding="utf-8").write(fresh.replace('id="slide"', 'id="slide" data-x="1"', 1).replace("</body>", '<div class="mt-[37px]"></div></body>', 1))
            p = run(asm + [deck, "--check-offline"], env=env)
            check("--check-offline: a class added since the compile is a stale stylesheet (exit 1, no write)",
                  p.returncode == 1 and "stale" in p.stdout and tree_hash(deck)["vendor/tailwind.css"] == h1["vendor/tailwind.css"], (p.returncode, p.stdout[-300:]))
            gate = os.path.join(os.path.dirname(HERE), "hooks", "export_gate.py")
            g = subprocess.run([sys.executable, gate], capture_output=True, text=True,
                               input=json.dumps({"tool_input": {"command": f'python3 batch_convert.py --deck-dir "{deck}" --output out.pdf'}}))
            check("the export gate blocks the stale folder and says how to fix it",
                  "stale" in (off.gate_status(deck) or "") and g.returncode == 2 and "stale" in g.stderr and "assemble_deck.py" in g.stderr,
                  (g.returncode, g.stderr[-300:]))
            note = off.refresh(deck)
            check("refresh() (qa.py's first step) recompiles it; a second call has nothing to do",
                  note and "recompiled" in note and off.gate_status(deck) is None and off.refresh(deck) is None
                  and "mt-\\[37px\\]" in off.read(sheet), note)
            p = run(asm + [deck], env=env)
            check("re-assemble picks the new class up", p.returncode == 0 and "mt-\\[37px\\]" in off.read(sheet)
                  and run(asm + [deck, "--check-offline"], env=env).returncode == 0, p.stderr[-300:])
            with_class = off.read(target)
            open(target, "w", encoding="utf-8").write(with_class.replace("</body>", '<img src="https://images.example.test/a.png"></body>', 1))
            p = run(asm + [deck], env=env)
            meta = json.load(open(os.path.join(deck, "deck-metadata.json")))
            check("a remote image: assembled, warned on stderr, recorded as not complete",
                  p.returncode == 0 and "NOT fully offline" in p.stderr and meta["offline"]["complete"] is False
                  and meta["offline"]["remote"] == [{"file": files[0], "url": "https://images.example.test/a.png"}], (p.returncode, p.stderr[-300:]))
            check("--check-offline names the remote image (exit 1)",
                  (lambda q: q.returncode == 1 and "images.example.test" in q.stdout)(run(asm + [deck, "--check-offline"], env=env)))
            open(target, "w", encoding="utf-8").write(fresh)
            run(asm + [deck], env=env)
            check("the edits undone and re-assembled: the first build's bytes again",
                  {k: v for k, v in tree_hash(deck).items() if k != "deck-metadata.json"} == {k: v for k, v in h1.items() if k != "deck-metadata.json"})
            p = run(asm + [deck, "--cdn"], env=env)
            back = all(off.read(os.path.join(deck, f)) == templates_before[f] for f in files)
            check("--cdn turns the deck back: template bytes, no vendor/ left",
                  p.returncode == 0 and back and not os.path.exists(os.path.join(deck, "vendor")), p.stdout[-300:])
            run(asm + [deck], env=env)
            check("and offline again: the first build's bytes",
                  {k: v for k, v in tree_hash(deck).items() if k != "deck-metadata.json"} == {k: v for k, v in h1.items() if k != "deck-metadata.json"})

            # ── the two commands, then the proof ──────────────────────────────────────────
            if no_browser:
                print("(skipped with --no-browser: choreograph, verify_offline_deck.py)")
            else:
                open(target, "w", encoding="utf-8").write(with_class)
                q = run([os.path.join(HERE, "qa.py"), "--deck-dir", deck, "--files", target, "--no-cache"], env=env)
                check("qa.py on a slide edited after assembly: recompiles first, says so, leaves the folder current",
                      "recompiled" in q.stderr and run(asm + [deck, "--check-offline"], env=env).returncode == 0, q.stderr[-400:])
                open(target, "w", encoding="utf-8").write(fresh)
                run(asm + [deck], env=env)
                chor = [os.path.join(HERE, "choreograph.py"), "--deck-dir", deck]
                if motion:
                    p = run(chor, env=env)
                    blocks = [off.read(os.path.join(deck, f)) for f in files]
                    check("choreograph: the block loads GSAP from the deck",
                          p.returncode == 0 and all(f'data-gsap="{off.GSAP_LOCAL}"' in b and "cdn.jsdelivr.net/npm/gsap" not in b for b in blocks),
                          p.stderr[-300:])
                    h1 = tree_hash(deck)
                    run(asm + [deck], env=env)
                    p = run(chor, env=env)
                    check("assemble + choreograph again: byte-identical folder, every slide `unchanged`",
                          tree_hash(deck) == h1 and p.stdout.count(": unchanged") == len(files), p.stdout[-300:])
                ver = [os.path.join(HERE, "verify_offline_deck.py"), "--deck-dir", deck, "--json", os.path.join(t, "report.json")]
                p = run(ver, env=env)
                rep = json.load(open(os.path.join(t, "report.json"))) if os.path.isfile(os.path.join(t, "report.json")) else {}
                check("verify_offline_deck: PASS with the network blocked", p.returncode == 0 and "PASS" in p.stdout, p.stdout[-900:] + p.stderr[-300:])
                check("  0 requests left the folder, 0 console errors",
                      rep.get("outside_requests") == 0 and rep.get("console_errors") == 0, rep.get("fails"))
                check("  every slide within the threshold of its CDN twin (static and after the build)",
                      (rep.get("static") or {}).get("over_threshold") == 0
                      and (not motion or (rep.get("viewer_pass") or {}).get("over_threshold") == 0), rep.get("static"))
                if motion:
                    vp = rep.get("viewer_pass") or {}
                    check("  motion played on every slide and every cut animated",
                          vp.get("motion_played") == vp.get("of_slides_with_a_motion_block") == len(files)
                          and vp.get("cuts_animated") == vp.get("of_cuts") and (rep.get("invariants") or {}).get("t_freezes")
                          and (rep.get("invariants") or {}).get("reduced_motion_static"), (vp, rep.get("invariants")))
                if motion:
                    # the same deck opened with presenter steps on (deck-state motion.steps): a stepped slide
                    # waits on each step, so the walk takes one more press per step, forward and back
                    sp = os.path.join(deck, "deck-state.json")
                    st = json.load(open(sp)); st["motion"]["steps"] = True; json.dump(st, open(sp, "w"), indent=2)
                    run(asm + [deck], env=env)
                    run(chor, env=env)
                    man = json.load(open(os.path.join(deck, "motion", "motion.json")))
                    want = sum(max(1, len(s_.get("steps") or [])) - 1 for s_ in man.get("slides") or [])
                    p = run(ver, env=env)
                    rep = json.load(open(os.path.join(t, "report.json"))) if os.path.isfile(os.path.join(t, "report.json")) else {}
                    vp = rep.get("viewer_pass") or {}
                    check(f"verify_offline_deck with presenter steps on: PASS, every slide played to its end, {want} extra press(es) for the steps, back to slide 1",
                          p.returncode == 0 and "PASS" in p.stdout and vp.get("motion_played") == len(files) and vp.get("step_presses") == want
                          and vp.get("back_ok") is True and vp.get("over_threshold") == 0, (vp, p.stdout[-400:]))
                    st["motion"].pop("steps"); json.dump(st, open(sp, "w"), indent=2)
                    run(asm + [deck], env=env)
                    run(chor, env=env)
                # the gate must be able to fail: the same deck, turned back to CDN
                run(asm + [deck, "--cdn"], env=env)
                if motion:
                    run(chor, env=env)
                p = run(ver + ["--no-reference"], env=env)
                rep = json.load(open(os.path.join(t, "report.json")))
                check("verify_offline_deck FAILS the CDN deck: requests left the folder, named",
                      p.returncode == 1 and rep.get("outside_requests", 0) >= len(files)
                      and "cdn.tailwindcss.com" in p.stdout and "request(s) left the deck folder" in p.stdout, p.stdout[-600:])

    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
