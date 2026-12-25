#!/usr/bin/env python3
"""
The motion scenes of a deck: where they are written, which one counts, and the one door they come in by.

A scene tells how one slide builds. Agents submit scenes, the script makes the rest from the
designer's labels (motion_labels.py), and only choreograph.py turns either into motion in a slide file.

    imprimatur scene --deck-dir D                         which scene each slide plays, and why
    imprimatur scene --deck-dir D --show NN               the scene slide NN plays now, as JSON: the start for your own
    imprimatur scene --deck-dir D --submit NN --from F    check scene F ("-": stdin) and hand it in for slide NN
    imprimatur scene --deck-dir D --drop NN               take the handed-in scene back: the script's version plays again

`--submit` writes motion/director-NN.json (whole, in one move) and touches no slide: the next
`imprimatur measure --files NN-slug.html --plan` (or `imprimatur choreograph --files …`) plays it. Exit 1: refused, with the reasons.

WHICH SCENE COUNTS, best first. A scene that loses to another file is named in the run, never dropped in silence.
    motion/director-NN.json     the slide's own file
    motion/director-<x>.json    a director's file for several slides; two of them with different scenes
                                for one slide are refused, both named
    motion/director.json        the deck's file
    motion/labels.json          written by choreograph.py from the slide's data-part labels; never edited
A file that cannot be read, or a scene of the wrong shape, is a fault: it is named, the slide keeps the
script's version, and choreograph.py exits 1 when the slide is one it was asked to plan.
"""
import argparse
import glob
import json
import os
import re
import sys

LABELS = "labels.json"
OWN_RE = re.compile(r"^director-0*(\d+)\.json$")
SLIDE_NO = re.compile(r"^(\d{2,})-")
LIST_OF_TEXT = ("waypoints",)
NUMBERS = ("dur", "gap", "offset", "stagger", "leg", "dwell", "speed", "corner", "r", "hold")


def number_of(name):
    m = SLIDE_NO.match(os.path.basename(name or ""))
    return int(m.group(1)) if m else None


def _num(v):
    if isinstance(v, bool):
        return False
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def shape_faults(scene):
    """What is wrong with a scene's shape, whatever slide it is for (no browser): [sentence]."""
    if not isinstance(scene, dict):
        return ["a scene is an object with `beats`"]
    beats = scene.get("beats")
    if not isinstance(beats, list) or not beats:
        return ["no `beats`: a scene needs at least one"]
    out = []
    for i, b in enumerate(beats):
        if not isinstance(b, dict):
            out.append(f"beat {i + 1} is not an object (it is {json.dumps(b)[:40]})")
            continue
        who = f"beat `{b.get('id') or i + 1}`"
        if not isinstance(b.get("effect"), str) and not isinstance(b.get("group"), (dict, list)):
            out.append(f"{who}: no `effect`")
        if b.get("effect") == "travel" and b.get("via") is not None and not (isinstance(b["via"], list) and all(isinstance(x, int) and not isinstance(x, bool) for x in b["via"])):
            out.append(f"{who}: `via` lists positions in `waypoints` to pass without stopping, like [0, 2], not points or selectors")
        for k in LIST_OF_TEXT:
            if b.get(k) is not None and not (isinstance(b[k], list) and all(x is None or isinstance(x, str) for x in b[k])):
                out.append(f"{who}: `{k}` is a list of selectors")
        sel = b.get("sel")
        if sel is not None and not isinstance(sel, str) and not (isinstance(sel, list) and all(isinstance(x, str) for x in sel)):
            out.append(f"{who}: `sel` is a selector or a list of selectors")
        out += [f"{who}: `{k}` is a number of seconds or pixels, not {json.dumps(b[k])[:30]}" for k in NUMBERS if b.get(k) is not None and not _num(b[k])]
    return out


class Scenes:
    """slides {file: scene} · source {file: scene file} · notes [sentence] · faults [(scene file, slide file or number or None, why)]"""

    def __init__(self):
        self.slides, self.source, self.notes, self.faults = {}, {}, [], []

    def faults_for(self, names):
        """(faults that concern one of these slides, the others)."""
        nums = {number_of(n) for n in names}
        mine = [f for f in self.faults if f[1] is None or f[1] in names or (isinstance(f[1], int) and f[1] in nums)]
        return mine, [f for f in self.faults if f not in mine]


def read(deck_dir, labels=True, names=None):
    """Every scene of the deck, one per slide (the order in the module's text). `names`: the deck's
    slide files, to name a scene for a slide that is not there."""
    s = Scenes()
    if not deck_dir:
        return s
    found = {}           # slide → [(rank, file, scene)]
    paths = sorted(glob.glob(os.path.join(deck_dir, "motion", "director*.json")))
    if labels:
        paths += [p for p in [os.path.join(deck_dir, "motion", LABELS)] if os.path.isfile(p)]
    for p in paths:
        base = os.path.basename(p)
        own = OWN_RE.match(base)
        own = int(own.group(1)) if own else None
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            s.faults.append((base, own, f"cannot be read ({str(e)[:80]})"))
            continue
        slides = data.get("slides") if isinstance(data, dict) else None
        if not isinstance(slides, dict):
            s.faults.append((base, own, 'holds no `slides` ({"v": 1, "slides": {"NN-slug.html": {…}}})'))
            continue
        for name, scene in slides.items():
            bad = shape_faults(scene)
            if bad:
                s.faults.append((base, name, "; ".join(bad[:4])))
                continue
            if names is not None and name not in names:
                if base != LABELS:
                    s.notes.append(f"motion/{base}: a scene for {name}, which is no slide of this deck")
                continue
            rank = 0 if base == LABELS else 1 if base == "director.json" else 3 if own is not None and own == number_of(name) else 2
            found.setdefault(name, []).append((rank, base, scene))
    for name, rows in sorted(found.items()):
        top = max(r[0] for r in rows)
        best = [r for r in rows if r[0] == top]
        if any(r[2] != best[0][2] for r in best[1:]):
            files = " and ".join(f"motion/{r[1]}" for r in best)
            s.faults.append((" + ".join(r[1] for r in best), name, f"{files} hold different scenes for this slide: keep one"))
            best = [r for r in rows if r[0] == 0]
            if not best:
                continue
        s.slides[name], s.source[name] = best[0][2], best[0][1]
        lost = [r[1] for r in rows if 0 < r[0] < best[0][0] and r[2] != best[0][2]]
        if lost:
            s.notes.append(f"{name}: plays the scene in motion/{best[0][1]}, not the one in motion/{', motion/'.join(lost)}")
    return s


def scene_of(path):
    """(scene, its file) for one slide file, or (None, None)."""
    s = read(os.path.dirname(os.path.abspath(path)))
    name = os.path.basename(path)
    return s.slides.get(name), s.source.get(name)


def directed(deck_dir):
    """The slides that play a scene an agent submitted."""
    s = read(deck_dir, labels=False)
    return sorted(s.slides)


def write_atomic(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(data)
    os.replace(tmp, path)


def write_labels(deck_dir, made, planned):
    """motion/labels.json: the scenes the script made for the slides this run planned, beside those of
    the slides it did not. No file for a deck without labels."""
    p = os.path.join(deck_dir, "motion", LABELS)
    try:
        with open(p, encoding="utf-8") as f:
            old = json.load(f)["slides"]
    except (OSError, ValueError, KeyError, TypeError):
        old = {}
    now = {k: v for k, v in old.items() if k not in planned and os.path.isfile(os.path.join(deck_dir, k))}
    now.update((k, v) for k, v in made.items() if k in planned)
    if now:
        write_atomic(p, json.dumps({"$comment": "written by choreograph.py from the slides' data-part labels; change the labels, not this file",
                                    "v": 1, "slides": dict(sorted(now.items()))}, indent=1, ensure_ascii=False) + "\n")
    elif os.path.isfile(p):
        os.remove(p)


def slide_name(deck_dir, which):
    """'3', '03' or '03-slug.html' → the slide's file, or None."""
    files = sorted(os.path.basename(p) for p in glob.glob(os.path.join(deck_dir, "[0-9][0-9]*-*.html")))
    if os.path.basename(which) in files:
        return os.path.basename(which)
    hit = [f for f in files if which.isdigit() and number_of(f) == int(which)]
    return hit[0] if len(hit) == 1 else None


def submit(deck_dir, name, text):
    """Check a scene and write it as the slide's own file → [fault]; [] = handed in. The text is the scene,
    or a scene file ({"slides": {name: scene}})."""
    try:
        data = json.loads(text)
    except ValueError as e:
        return [f"not JSON: {e}"]
    if isinstance(data, dict) and isinstance(data.get("slides"), dict):
        if set(data["slides"]) != {name}:
            return [f"it holds {', '.join(sorted(data['slides'])) or 'no slide'}; hand in one slide at a time, here {name}"]
        data = data["slides"][name]
    bad = shape_faults(data)
    if bad:
        return bad
    os.makedirs(os.path.join(deck_dir, "motion"), exist_ok=True)
    write_atomic(own_path(deck_dir, name), json.dumps({"v": 1, "slides": {name: data}}, indent=1, ensure_ascii=False) + "\n")
    return []


def own_path(deck_dir, name):
    return os.path.join(deck_dir, "motion", f"director-{number_of(name):02d}.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--show", metavar="NN")
    g.add_argument("--submit", metavar="NN")
    g.add_argument("--drop", metavar="NN")
    ap.add_argument("--from", dest="src", metavar="FILE")
    a = ap.parse_args()
    deck = os.path.abspath(a.deck_dir)
    which = a.show or a.submit or a.drop
    name = slide_name(deck, which) if which else None
    if which and not name:
        print(f"error: no slide {which} in {deck}", file=sys.stderr)
        return 2
    if a.submit:
        if not a.src:
            print("error: --submit needs --from FILE (or --from - for stdin)", file=sys.stderr)
            return 2
        try:
            text = sys.stdin.read() if a.src == "-" else open(a.src, encoding="utf-8").read()
        except OSError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        bad = submit(deck, name, text)
        for b in bad:
            print(f"REFUSED  {name}: {b}")
        if not bad:
            print(f"handed in: {own_path(deck, name)}\nplay it: imprimatur measure --deck-dir <deck> --files {name} --plan")
        return 1 if bad else 0
    if a.drop:
        p = own_path(deck, name)
        if not os.path.isfile(p):
            print(f"{name}: no scene of its own to take back")
            return 0
        os.remove(p)
        print(f"{name}: taken back; the next plan plays {read(deck).source.get(name) or 'the automatic plan'}")
        return 0
    s = read(deck)
    if a.show:
        if name not in s.slides:
            print(f"{name}: no scene (it plays the automatic plan; label its parts with data-part, or hand one in)", file=sys.stderr)
            return 1
        print(json.dumps(s.slides[name], indent=1, ensure_ascii=False))
        return 0
    for f in sorted(os.path.basename(p) for p in glob.glob(os.path.join(deck, "[0-9][0-9]*-*.html"))):
        print(f"{f}: {('script, from labels' if s.source[f] == LABELS else 'motion/' + s.source[f]) if f in s.source else 'automatic plan'}")
    for x in s.notes:
        print(f"note  {x}")
    for f, sl, why in s.faults:
        print(f"FAULT  motion/{f}: {f'{sl}: ' if isinstance(sl, str) else ''}{why}")
    return 1 if s.faults else 0


if __name__ == "__main__":
    sys.exit(main())
