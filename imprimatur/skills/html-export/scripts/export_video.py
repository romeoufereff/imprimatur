#!/usr/bin/env python3
"""The deck as a video: every frame rendered on purpose, through the deck's own viewer.

    export_video.py <deck> [--fps 30] [--hold 1.5] [--out deck.mp4] [--gif] [--resume] [--slides A-B]
                           [--chunk 240] [--no-check]
    export_video.py --deck-dir <deck> --output deck.mp4 ...        (the form `imprimatur export mp4` uses)
    export_video.py --deck-dir <deck> --verify deck.mp4            (the check alone, on a file already written)

WHAT IT FILMS. The deck as a presenter walks it, from motion/motion.json and the viewer
(index.html): the first slide's entrance, then for every slide its steps if it has any (each
played as one press), a hold of --hold seconds on each settled state, then the cut into the
next slide — the same cut the arrow key plays (cutSpec in viewer.js), the arriving slide
building inside it as it does on screen. The idle loops are not filmed: a held slide is the
static slide.

HOW. Nothing plays in real time. The page contract `window.__imprimatur.frame(t)` (viewer.js,
motion.js) seeks the slide's timeline — and the held cut's stage layers when one is in
progress — to t, then resolves once the fonts are in, every chart has drawn and two frames are
painted. The same t always gives the same picture (the `?t=` freeze, asked for after load), so
frames are rendered in chunks of --chunk, each one written as a PNG and marked done when whole:
--resume renders only the chunks that are missing, provided the plan (the frame list, saved
beside the frames) is unchanged. With ffmpeg on PATH the frames are encoded to H.264 (yuv420p)
and, with --gif, a GIF at half size; without it the PNG sequence stays and the ffmpeg command
is printed.

THE CHECK (after encoding; --no-check skips it). Read back from the encoded file (from the
PNGs when there is no ffmpeg):
  landing   at each beat's planned landing (when its last tween ends on the slide's timeline),
            the video's frame against the same frame rendered again from cold in a fresh page:
            mean absolute error ≤ 0.5 on a PNG sequence, ≤ 3.0 through the H.264 encode. A
            frame that is late, early, missing or not deterministic fails here.
  direction every cut that moves the stages (push, push-depth, whip-pan) must move the way the
            plan says: each pair of neighbouring frames inside the cut votes for the shift that
            best explains it, and the direction over half the pairs show names where the new
            slide comes from (right, left, up = from above, down = from below).
            A cut that does not move the stages is reported, never failed (its slide's own build
            may travel).
Exit 0 when the video was written and the check passed (or was skipped), 1 when the check
failed, 2 when the export door refused.

THE DOOR. main() runs scripts/gates.py `require_export` first, like export_html.py: an
unreviewed deck is refused (exit 2) and there is no bypass flag. build() is the engine's own
entry, called without the door only by test_export_video.py on its own scratch deck.
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SCRIPTS = os.path.join(PLUGIN, "scripts")
sys.path.insert(0, SCRIPTS)

VIEW = (1920, 1080)
# reproducible pixels, and a browser that does not announce automation (the runtime would stay static)
FLAGS = ["--disable-blink-features=AutomationControlled", "--deterministic-mode",
         "--run-all-compositor-stages-before-draw", "--disable-threaded-animation",
         "--font-render-hinting=none", "--force-color-profile=srgb"]
MAE_PNG, MAE_VIDEO = 0.5, 3.0
MOVING_CUTS = ("push", "push-depth", "whip-pan")
V = "window.__imprimaturViewer"


class VideoError(Exception):
    pass


# ── the plan: which frame shows what ──────────────────────────────────────────────────────────
def parse_range(spec, n):
    if not spec:
        return 1, n
    a, _, b = str(spec).partition("-")
    lo, hi = int(a), int(b or a)
    if not (1 <= lo <= hi <= n):
        raise VideoError(f"--slides {spec}: the deck has slides 1–{n}")
    return lo, hi


def times(t0, t1, fps):
    """t0, t0 + 1/fps, … and t1 itself (the landed frame is always filmed)."""
    out, k = [], 0
    while t0 + k / fps < t1 - 1e-6:
        out.append(round(t0 + k / fps, 4))
        k += 1
    out.append(round(t1, 4))
    return out


def settle_of(info, g):
    st = (info or {}).get("stages") or []
    if g + 1 < len(st):
        return st[g + 1]["start"]
    return (info or {}).get("duration") or 0


def plan_frames(segs, fps, hold):
    """Segments → the frame list: [{"seg": i, "t": t}] — a rest segment is one frame rendered and
    held (`copy`: the same picture as the frame before it)."""
    frames = []
    n_hold = max(1, int(round(hold * fps)))
    for i, s in enumerate(segs):
        if s["kind"] == "rest":
            frames.append({"seg": i, "t": s["t"]})
            frames += [{"seg": i, "t": s["t"], "copy": True}] * (n_hold - 1)
        else:
            frames += [{"seg": i, "t": t} for t in times(s["t0"], s["t1"], fps)]
    return frames


def slide_time(seg, t):
    """Where the slide's own timeline stands at a frame of this segment (None: not on one)."""
    if seg["kind"] in ("build", "rest"):
        return t
    if seg["kind"] == "cut" and seg.get("info"):
        i = seg["info"]
        return min(i.get("end0") or 0, (i.get("t0") or 0) + max(0.0, t - seg["playAt"]))
    return None


# ── the page ─────────────────────────────────────────────────────────────────────────────────
class Deck:
    """The deck's viewer in one page, driven only through its hooks."""

    def __init__(self, browser, deck, steps):
        self.page = browser.new_page(viewport={"width": VIEW[0], "height": VIEW[1]})
        url = "file://" + os.path.join(deck, "index.html") + ("?steps=1" if steps else "")
        self.page.goto(url, wait_until="load")
        if not self.page.evaluate("!!(window.__DECK && document.getElementById('stage-a'))"):
            raise VideoError("this deck has the plain viewer (motion is off): there is no motion to film — export a PDF instead")
        try:
            self.page.wait_for_function(f"{V} && window.__imprimatur && window.__imprimatur.frame && {V}.state().ready", timeout=20000)
        except Exception:
            raise VideoError("the viewer has no frame hook (window.__imprimatur.frame): re-run assemble_deck.py so motion/viewer.js is current")
        self.page.add_style_tag(content="#nav,#counter,#motion-toggle,#steps-toggle{display:none !important}")
        self.slides = self.page.evaluate(V + ".slides")
        self.held = None        # (from, to) of the cut held, or None

    def rest(self, n):
        self.release()
        self.page.evaluate(f"{V}.rest({n})")

    def hold(self, n_from, n_to):
        self.release()
        self.page.evaluate(f"{V}.rest({n_from})")       # the slide being left, settled, as the key press finds it
        spec = self.page.evaluate(f"{V}.hold({n_to})")
        self.held = (n_from, n_to)
        return spec

    def release(self):
        if self.held:
            self.page.evaluate(f"{V}.release()")
            self.held = None

    def frame(self, t):
        return self.page.evaluate("t => window.__imprimatur.frame(t)", t)

    def shot(self):
        return self.page.screenshot(type="png")


def plan(dk, lo, hi):
    """Walk the deck once without filming: → segments (0-based slide numbers)."""
    segs = []

    def slide_tail(n, info, first_stage_done):
        stages = (info or {}).get("stages") or [{"start": 0}]
        for g in range(len(stages)):
            if g == 0 and not first_stage_done:
                segs.append({"kind": "build", "slide": n, "stage": 0, "t0": 0.0, "t1": settle_of(info, 0)})
            elif g > 0:
                segs.append({"kind": "build", "slide": n, "stage": g, "t0": stages[g]["start"], "t1": settle_of(info, g)})
            segs.append({"kind": "rest", "slide": n, "stage": g, "last": g == len(stages) - 1, "t": settle_of(info, g)})

    dk.rest(lo)
    f = dk.frame(0) or {}
    info = {k: f.get(k) for k in ("time", "duration", "end0", "t0", "stages", "landings")} if "duration" in f else None
    slide_tail(lo, info, False)
    segs[0]["info"] = info
    for n in range(lo + 1, hi + 1):
        spec = dk.hold(n - 1, n)
        if not spec:
            raise VideoError(f"the viewer would not hold the cut {n} → {n + 1}")
        f = dk.frame(0) or {}
        info = {k: f.get(k) for k in ("time", "duration", "end0", "t0", "stages", "landings")} if "duration" in f else None
        cut_s = spec["ms"] / 1000.0
        land = (spec["playAt"] / 1000.0 + max(0.0, (info["end0"] or 0) - (info["t0"] or 0))) if info else cut_s
        segs.append({"kind": "cut", "from": n - 1, "slide": n, "type": spec["type"], "dir": spec.get("dir"), "carry": spec.get("carry"),
                     "ms": spec["ms"], "playAt": spec["playAt"] / 1000.0, "t0": 0.0, "t1": round(max(cut_s, land), 4), "info": info})
        dk.release()
        slide_tail(n, info, True)
    return segs


def render(dk, seg, t, state):
    """Put the page where this frame is, render it. `state` is what the page shows now."""
    key = (seg["kind"], seg.get("from"), seg["slide"])
    if seg["kind"] == "cut":
        if state.get("key") != key:
            dk.hold(seg["from"], seg["slide"])
        dk.frame(t)
    else:
        if state.get("key") and state["key"][0] == "cut" and state["key"][2] == seg["slide"]:
            dk.release()                                  # the cut has landed: the slide stays
        elif state.get("slide") != seg["slide"]:
            dk.rest(seg["slide"])
        dk.frame(t)
    state.update(key=key, slide=seg["slide"])
    return dk.shot()


def frame_path(frames_dir, k):
    return os.path.join(frames_dir, f"{k:06d}.png")


def capture(deck, segs, frames, frames_dir, chunk, steps, resume, log=print):
    """Render every chunk not yet done. → number of frames rendered in this run."""
    from playwright.sync_api import sync_playwright
    todo = []
    for c in range(0, len(frames), chunk):
        done = os.path.join(frames_dir, f"chunk-{c // chunk:04d}.done")
        if resume and os.path.isfile(done) and all(os.path.isfile(frame_path(frames_dir, k)) for k in range(c, min(len(frames), c + chunk))):
            continue
        todo.append(c)
    rendered = 0
    if not todo:
        return 0
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=FLAGS)
        try:
            dk = Deck(b, deck, steps)
            for c in todo:
                state = {}
                for k in range(c, min(len(frames), c + chunk)):
                    f = frames[k]
                    if f.get("copy") and k > 0:
                        shutil.copyfile(frame_path(frames_dir, k - 1), frame_path(frames_dir, k))
                        continue
                    png = render(dk, segs[f["seg"]], f["t"], state)
                    with open(frame_path(frames_dir, k), "wb") as fh:
                        fh.write(png)
                    rendered += 1
                with open(os.path.join(frames_dir, f"chunk-{c // chunk:04d}.done"), "w") as fh:
                    fh.write(str(min(len(frames), c + chunk) - c))
                log(f"  chunk {c // chunk + 1}/{(len(frames) + chunk - 1) // chunk}: frames {c}–{min(len(frames), c + chunk) - 1}")
        finally:
            b.close()
    return rendered


# ── encoding ─────────────────────────────────────────────────────────────────────────────────
def ffmpeg_cmds(frames_dir, fps, out, gif):
    src = ["-framerate", str(fps), "-i", os.path.join(frames_dir, "%06d.png")]
    cmds = [["ffmpeg", "-y", "-loglevel", "error", *src, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
             "-movflags", "+faststart", out]]
    if gif:
        g = os.path.splitext(out)[0] + ".gif"
        cmds.append(["ffmpeg", "-y", "-loglevel", "error", *src, "-vf",
                     "scale=iw/2:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a", g])
    return cmds


def video_frame(path, k, fps):
    """Frame k of an encoded video, as a PIL image (ffmpeg)."""
    from PIL import Image
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vf", f"select=eq(n\\,{k})", "-vframes", "1",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise VideoError(f"ffmpeg could not read frame {k} of {path}: {r.stderr.decode()[-200:]}")
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


# ── the check ────────────────────────────────────────────────────────────────────────────────
def mae(a, b):
    import numpy as np
    if a.size != b.size:
        b = b.resize(a.size)
    return float(np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16)).mean())


def _profile_shift(p, q, limit):
    """The shift s (|s| ≤ limit) that best lays profile q onto p (q[i] ≈ p[i - s]) → (s, err, err at 0)."""
    import numpy as np
    n = len(p)
    best, err0 = (0, None), None
    for s in range(-limit, limit + 1):
        a0, a1 = max(0, s), min(n, n + s)
        if a1 - a0 < n // 2:
            continue
        e = float(np.abs(q[a0:a1] - p[a0 - s:a1 - s]).mean())
        if s == 0:
            err0 = e
        if best[1] is None or e < best[1] - 1e-9:
            best = (s, e)
    return best[0], best[1], err0


def motion_dir(a, b):
    """Where the content of frame b came from relative to frame a: right (it moved left), left,
    down (it moved up: comes from below), up — or None when no shift explains the change."""
    import numpy as np
    ga = np.asarray(a.convert("L").resize((240, 135)), dtype=np.float32)
    gb = np.asarray(b.convert("L").resize((240, 135)), dtype=np.float32)
    best = None
    for axis, (pa, pb) in (("x", (ga.mean(0), gb.mean(0))), ("y", (ga.mean(1), gb.mean(1)))):
        s, e, e0 = _profile_shift(pa, pb, len(pa) // 2)
        if e0 is None or e0 < 0.5 or abs(s) < 2:
            continue
        gain = 1 - e / e0
        if gain > 0.5 and (best is None or gain > best[2]):
            best = (axis, s, gain)
    if not best:
        return None
    axis, s, _ = best
    if axis == "x":
        return "right" if s < 0 else "left"
    return "down" if s < 0 else "up"


def check(deck, segs, frames, frames_dir, out, fps, steps, encoded, max_samples=16, log=print):
    """→ (ok, report). Landings against a cold render; moving cuts against their planned direction."""
    from PIL import Image
    from playwright.sync_api import sync_playwright
    read = (lambda k: video_frame(out, k, fps)) if encoded else (lambda k: Image.open(frame_path(frames_dir, k)).convert("RGB"))
    limit = MAE_VIDEO if encoded else MAE_PNG
    # the frames at which a beat lands: the first frame whose slide time has reached the landing
    want = []
    for s in segs:                       # (the first segment of each slide carries what its runtime said)
        for L in (s.get("info") or {}).get("landings") or []:
            for k, f in enumerate(frames):
                g = segs[f["seg"]]
                if g["slide"] != s["slide"] or f.get("copy"):
                    continue
                st = slide_time(g, f["t"])
                if st is not None and st >= L["at"] - 1e-4:
                    want.append((k, s["slide"], L))
                    break
    seen, picks = set(), []
    for k, n, L in want:
        if k not in seen:
            seen.add(k)
            picks.append((k, n, L))
    if len(picks) > max_samples:
        step = len(picks) / max_samples
        picks = [picks[int(i * step)] for i in range(max_samples)]
    report = {"landings": [], "cuts": [], "limit": limit, "source": "video" if encoded else "png"}
    ok = True
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=FLAGS)
        try:
            for k, n, L in picks:
                dk = Deck(b, deck, steps)           # cold: a fresh page for every sample
                f = frames[k]
                ref = Image.open(io.BytesIO(render(dk, segs[f["seg"]], f["t"], {}))).convert("RGB")
                dk.page.close()
                got = read(k)
                m = mae(ref, got)
                good = m <= limit
                ok &= good
                report["landings"].append({"frame": k, "slide": n + 1, "beat": L["id"], "at": L["at"], "mae": round(m, 3), "ok": good})
        finally:
            b.close()
    for si, s in enumerate(segs):
        if s["kind"] != "cut":
            continue
        ks = [k for k, f in enumerate(frames) if f["seg"] == si and f["t"] <= s["ms"] / 1000.0 + 1e-6]
        row = {"cut": f"{s['from'] + 1}→{s['slide'] + 1}", "type": s["type"], "planned": s.get("dir"), "measured": None}
        if len(ks) >= 2:
            # every pair of neighbouring frames inside the cut votes (the slide being left and the
            # build arriving blur any single pair); the direction most pairs show is the measure
            votes = [motion_dir(read(k), read(k + 1)) for k in ks[:-1]]
            named = [v for v in votes if v]
            row["votes"] = votes
            row["measured"] = max(set(named), key=named.count) if named and named.count(max(set(named), key=named.count)) * 2 > len(votes) else None
            row["frames"] = ks
        if s["type"] in MOVING_CUTS and not s.get("carry"):
            want_dir = s.get("dir") or "right"
            row["planned"] = want_dir
            row["ok"] = row["measured"] == want_dir
            ok &= row["ok"]
        else:
            row["ok"] = None        # a cut that does not move the stages: reported only
        report["cuts"].append(row)
    report["ok"] = bool(ok)
    return bool(ok), report


# ── the whole export ─────────────────────────────────────────────────────────────────────────
def load_manifest(deck):
    p = os.path.join(deck, "motion", "motion.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        raise VideoError(f"no motion/motion.json in {deck}: choreograph the deck first (choreograph.py --deck-dir {deck})")


def build(deck, out, fps=30, hold=1.5, slides=None, resume=False, gif=False, chunk=240, run_check=True, log=print):
    """Film the deck (no export door: main() runs it first). → (ok, summary dict)."""
    from playwright.sync_api import sync_playwright
    deck = os.path.abspath(deck)
    if not os.path.isfile(os.path.join(deck, "index.html")):
        raise VideoError(f"no index.html in {deck}: assemble the deck first (assemble_deck.py --deck-dir {deck})")
    manifest = load_manifest(deck)
    steps = bool(manifest.get("steps"))
    frames_dir = os.path.splitext(out)[0] + ".frames"
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=FLAGS)
        try:
            dk = Deck(b, deck, steps)
            lo, hi = parse_range(slides, len(dk.slides))
            segs = plan(dk, lo - 1, hi - 1)
        finally:
            b.close()
    frames = plan_frames(segs, fps, hold)
    plan_doc = {"deck": deck, "fps": fps, "hold": hold, "slides": [lo, hi], "steps": steps, "chunk": chunk,
                "segments": segs, "frames": frames}
    plan_path = os.path.join(frames_dir, "plan.json")
    same = False
    if resume and os.path.isfile(plan_path):
        try:
            same = json.load(open(plan_path, encoding="utf-8")) == json.loads(json.dumps(plan_doc))
        except ValueError:
            same = False
        if not same:
            log("  --resume: the plan changed since the frames were rendered — rendering them all again")
    if not same and os.path.isdir(frames_dir):
        shutil.rmtree(frames_dir)
    os.makedirs(frames_dir, exist_ok=True)
    with open(plan_path, "w", encoding="utf-8") as fh:
        json.dump(plan_doc, fh, indent=1)
    rendered = capture(deck, segs, frames, frames_dir, chunk, steps, resume and same, log)
    summary = {"frames": len(frames), "rendered": rendered, "seconds": round(len(frames) / fps, 2), "frames_dir": frames_dir,
               "segments": len(segs), "ffmpeg": bool(shutil.which("ffmpeg")), "out": None, "gif": None}
    encoded = False
    cmds = ffmpeg_cmds(frames_dir, fps, out, gif)
    if summary["ffmpeg"]:
        for c in cmds:
            r = subprocess.run(c, capture_output=True, text=True)
            if r.returncode:
                raise VideoError(f"ffmpeg failed: {r.stderr[-400:]}")
        encoded = True
        summary["out"] = out
        summary["gif"] = os.path.splitext(out)[0] + ".gif" if gif else None
    else:
        summary["ffmpeg_cmds"] = [" ".join(_q(x) for x in c) for c in cmds]
    ok, report = True, None
    if run_check:
        ok, report = check(deck, segs, frames, frames_dir, out, fps, steps, encoded, log=log)
        with open(os.path.join(frames_dir, "check.json"), "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1)
    summary["check"] = report
    return ok, summary


def verify(deck, video):
    """The check alone, on a video this script wrote (its frames folder keeps the plan)."""
    frames_dir = os.path.splitext(video)[0] + ".frames"
    try:
        doc = json.load(open(os.path.join(frames_dir, "plan.json"), encoding="utf-8"))
    except (OSError, ValueError):
        raise VideoError(f"no plan beside {video} ({frames_dir}/plan.json): export it with export_video.py first")
    encoded = os.path.isfile(video) and bool(shutil.which("ffmpeg"))
    return check(os.path.abspath(deck), doc["segments"], doc["frames"], frames_dir, video, doc["fps"], doc["steps"], encoded)


def _q(s):
    return s if all(c.isalnum() or c in "-_./=:%,+" for c in s) else "'" + s.replace("'", "'\\''") + "'"


def print_report(report):
    if not report:
        return
    for r in report["landings"]:
        print(f"  {'ok  ' if r['ok'] else 'FAIL'} landing  slide {r['slide']} `{r['beat']}` at {r['at']:.3f} s (frame {r['frame']}): MAE {r['mae']} (≤ {report['limit']})")
    for r in report["cuts"]:
        tag = "note" if r["ok"] is None else ("ok  " if r["ok"] else "FAIL")
        print(f"  {tag} cut {r['cut']} {r['type']}: planned {r['planned'] or '-'}, measured {r['measured'] or 'no shift'}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("deck", nargs="?")
    ap.add_argument("--deck-dir")
    ap.add_argument("--out", "--output", dest="out")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--hold", type=float, default=1.5, help="seconds held on every settled state (default 1.5)")
    ap.add_argument("--gif", action="store_true", help="a GIF at half size too (needs ffmpeg)")
    ap.add_argument("--resume", action="store_true", help="render only the chunks a previous run did not finish")
    ap.add_argument("--slides", help="A-B: only these slides (1-based), the first one's entrance from blank")
    ap.add_argument("--chunk", type=int, default=240, help="frames per chunk (default 240)")
    ap.add_argument("--no-check", action="store_true", help="skip the landing / direction check")
    ap.add_argument("--verify", metavar="VIDEO", help="run the check alone on a video this script wrote")
    a = ap.parse_args(argv)
    deck = a.deck_dir or a.deck
    if not deck:
        ap.error("give the deck folder")
    deck = os.path.abspath(os.path.expanduser(deck))
    if not os.path.isdir(deck):
        print(f"export_video: no such deck folder: {deck}", file=sys.stderr)
        return 2
    try:
        if a.verify:
            ok, report = verify(deck, os.path.abspath(a.verify))
            print_report(report)
            print(f"export_video: verify {'PASS' if ok else 'FAIL'}  {a.verify}")
            return 0 if ok else 1
        import gates
        gates.require_export(deck, "export_video")          # the door; exits 2 when it refuses
        out = os.path.abspath(os.path.expanduser(a.out)) if a.out else os.path.join(deck, os.path.basename(deck) + ".mp4")
        ok, s = build(deck, out, a.fps, a.hold, a.slides, a.resume, a.gif, max(1, a.chunk), not a.no_check)
    except VideoError as e:
        print(f"export_video: {e}", file=sys.stderr)
        return 1
    print(f"export_video: {s['frames']} frames ({s['seconds']} s at {a.fps} fps), {s['rendered']} rendered this run, in {s['frames_dir']}")
    if s["ffmpeg"]:
        print(f"export_video: MP4  {s['out']}" + (f"  ·  GIF  {s['gif']}" if s["gif"] else ""))
    else:
        print("export_video: ffmpeg is not installed — the PNG sequence is the result; encode it with:")
        for c in s["ffmpeg_cmds"]:
            print("  " + c)
    print_report(s["check"])
    if s["check"] is not None:
        print(f"export_video: check {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
