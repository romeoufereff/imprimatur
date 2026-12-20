#!/usr/bin/env python3
"""The video export (H11) on a tiny deck: two slides, one cut, filmed at a low frame rate.

    python3 test_export_video.py [--keep DIR]

Like test_export_carry.py this calls export_video.build() itself, without the export door, on
the scratch deck it builds and on nothing else (see that file's docstring for why).

The deck: the active pack's content-bullets template twice, its cut `push:down` (the new slide comes up
from below), choreographed. Checks
  contract  the viewer answers window.__imprimatur.frame(t) with the slide's facts (duration,
            landings), and the same t asked twice gives the same pixels (frame-exact)
  film      build() at 8 fps, hold 0.25 s, chunks of 6 frames: every planned frame is written,
            one cut segment, the check passes (every sampled landing within MAE 0.5 of a cold
            render, the cut measured moving `down`)
  ffmpeg    with ffmpeg: an MP4 is written and checked; without it: the PNG sequence is the
            result and the ffmpeg command is printed (the summary says which)
  resume    one chunk's frames and marker deleted: --resume renders that chunk only
  bites     a landing frame swapped for the frame before the cut → the landing check FAILs;
            the cut's frames flipped top to bottom → the direction check FAILs
Needs Playwright: prints "skipped" and exits 0 without it.
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SCRIPTS = os.path.join(PLUGIN, "scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)


def run(args, env=None):
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=900, env=env)


def make_deck(root, pack, stem):
    deck = os.path.join(root, "deck")
    os.makedirs(deck)
    env = dict(os.environ, DECK_DESIGN_SYSTEM=pack)
    files = []
    for n in (1, 2):
        p = run([os.path.join(SCRIPTS, "new_slide.py"), "--deck-dir", deck, "--template", stem, "--n", str(n), "--slug", f"video-{n}"], env=env)
        if p.returncode:
            raise RuntimeError(f"new_slide: {p.stderr[-300:]}")
        files.append(f"{n:02d}-video-{n}.html")
    state = {"deck": "Video export test", "design_system": pack, "motion": {"enabled": True, "transition": "push:down"},
             "slides": [{"n": n, "file": f, "title": f, "status": "written", "template": stem, "visual": "none"} for n, f in enumerate(files, 1)]}
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=2)
    a = run([os.path.join(SCRIPTS, "assemble_deck.py"), "--deck-dir", deck], env=env)
    c = run([os.path.join(SCRIPTS, "choreograph.py"), "--deck-dir", deck], env=env)
    return deck, a, c


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--keep", default=None)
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
    from PIL import Image, ImageOps
    from ds_config import load
    import export_video as ev
    ds = load()
    stems = sorted(f[:-5] for f in os.listdir(ds.templates_dir) if f.endswith(".html"))
    root = os.path.abspath(a.keep) if a.keep else tempfile.mkdtemp(prefix="export-video-")
    if a.keep:
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(root)
    try:
        stem = next((x for x in stems if "content-bullets" in x), stems[min(1, len(stems) - 1)])     # (a cover's cut is `none`)
        deck, asm, cho = make_deck(root, ds.root, stem)
        check("assemble + choreograph: exit 0", asm.returncode == 0 and cho.returncode == 0, (asm.stderr + cho.stdout + cho.stderr)[-600:])

        # the contract itself
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=ev.FLAGS)
            dk = ev.Deck(b, deck, False)
            dk.rest(0)
            f = dk.frame(0.3) or {}
            p1 = Image.open(io.BytesIO(dk.shot())).convert("RGB")
            dk.frame(5.0)
            dk.frame(0.3)
            p2 = Image.open(io.BytesIO(dk.shot())).convert("RGB")
            b.close()
        check("contract: frame(t) answers with the slide's timeline (duration, landings) and holds it at t",
              f.get("duration", 0) > 0.3 and abs(f.get("time", -1) - 0.3) < 1e-3 and f.get("landings"), f)
        d = ev.mae(p1, p2)
        check("contract: the same t after a seek to the end gives the same pixels (MAE ≤ 0.05)", d <= 0.05, d)

        out = os.path.join(root, "deck.mp4")
        logs = []
        ok, s = ev.build(deck, out, fps=8, hold=0.25, chunk=6, log=logs.append)
        fdir = s["frames_dir"]
        plan = json.load(open(os.path.join(fdir, "plan.json")))
        pngs = sorted(x for x in os.listdir(fdir) if x.endswith(".png"))
        cuts = [g for g in plan["segments"] if g["kind"] == "cut"]
        check("film: every planned frame written, one cut (push down)",
              len(pngs) == s["frames"] == len(plan["frames"]) and len(cuts) == 1 and cuts[0]["type"] == "push" and cuts[0]["dir"] == "down",
              (len(pngs), s["frames"], [(g["kind"], g.get("type"), g.get("dir")) for g in plan["segments"]]))
        rep = s["check"] or {}
        check("check: PASS — landings within MAE of a cold render, the cut measured moving down",
              ok and rep.get("landings") and all(r["ok"] for r in rep["landings"]) and rep["cuts"] and rep["cuts"][0]["measured"] == "down",
              json.dumps(rep)[:600])
        if shutil.which("ffmpeg"):
            check("ffmpeg present: the MP4 is written and the check read it", s["out"] and os.path.isfile(out) and rep.get("source") == "video", s)
        else:
            print("      (ffmpeg not installed: the PNG path is tested)")
            check("no ffmpeg: the PNG sequence is the result, the ffmpeg command is given",
                  s["out"] is None and s.get("ffmpeg_cmds") and "libx264" in s["ffmpeg_cmds"][0] and rep.get("source") == "png", s.get("ffmpeg_cmds"))

        # resume: one chunk lost
        os.remove(os.path.join(fdir, "chunk-0001.done"))
        for k in range(6, 12):
            if os.path.isfile(ev.frame_path(fdir, k)):
                os.remove(ev.frame_path(fdir, k))
        ok2, s2 = ev.build(deck, out, fps=8, hold=0.25, chunk=6, resume=True, run_check=False, log=logs.append)
        copies = sum(1 for k in range(6, min(12, s2["frames"])) if plan["frames"][k].get("copy"))
        check("resume: only the lost chunk is rendered again",
              s2["rendered"] == min(12, s2["frames"]) - 6 - copies and all(os.path.isfile(ev.frame_path(fdir, k)) for k in range(s2["frames"])),
              (s2["rendered"], copies))

        # the check bites: a landing frame that shows the wrong moment
        if rep.get("landings") and not s["out"]:
            k = rep["landings"][-1]["frame"]
            keep = open(ev.frame_path(fdir, k), "rb").read()
            shutil.copyfile(ev.frame_path(fdir, 0), ev.frame_path(fdir, k))
            okb, repb = ev.verify(deck, out)
            open(ev.frame_path(fdir, k), "wb").write(keep)
            check("bites: a landing frame swapped for the blank first frame → landing FAIL",
                  not okb and any(not r["ok"] for r in repb["landings"]), json.dumps(repb)[:400])
            ks = rep["cuts"][0]["frames"]           # (every frame of the cut)
            saved = {k: open(ev.frame_path(fdir, k), "rb").read() for k in ks}
            for k in ks:
                ImageOps.flip(Image.open(ev.frame_path(fdir, k))).save(ev.frame_path(fdir, k))
            okc, repc = ev.verify(deck, out)
            for k, v in saved.items():
                open(ev.frame_path(fdir, k), "wb").write(v)
            check("bites: the cut's frames flipped top to bottom → direction FAIL",
                  not okc and repc["cuts"][0]["ok"] is False, json.dumps(repc["cuts"]))
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
