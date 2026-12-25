#!/usr/bin/env python3
"""Motion made from the designer's labels (motion_labels.py), and the one door scenes come in by (scene_files.py):

    python3 scripts/test_motion_labels.py [--no-browser] [--keep DIR]

  rules     each shape its effect; marks before words; rows one after another; the last beat after a hold;
            a long story inside the time a build may take; a pack's own effects only; what is not labelled
  door      a scene is checked before it is written, one slide at a time; dropped, the script's version is back
  deck      a labelled fixture through choreograph.py and motion_harness.py: no finding; a handed-in scene wins,
            a broken one falls back to the labels; an unlabelled slide is planned as before
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import choreograph  # noqa: E402
import motion_labels as ML  # noqa: E402
import scene_files  # noqa: E402

results = []
LANG = choreograph.language_of({"personality": "corporate"})


def check(name, ok, got=""):
    results.append(bool(ok))
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"  → {str(got)[:700]}"), flush=True)


def box(x=100, y=300, w=100, h=100):
    return {"x": x, "y": y, "w": w, "h": h}


def shape(tag="path", b=None, stroke=False, fill=True, length=400, ends=None, dashes=0, marker=False, path="#s"):
    b = b or box()
    return {"tag": tag, "stroke": stroke, "fill": fill, "len": length, "ends": ends or [b["x"], b["y"], b["x"] + b["w"], b["y"]], "dashes": dashes, "marker": marker, "box": b, "path": path}


_n = [0]


def part(name, beat=None, b=None, shapes=(), text="", **kw):
    _n[0] += 1
    b = b or box()
    return dict({"part": name, "beat": None if beat is None else str(beat), "fx": "", "tag": "g", "svg": bool(shapes), "text": text, "box": b, "path": f"#slide > :nth-child({_n[0]})",
                 "carry": None, "join": None, "seen": True, "image": False, "paint": False, "kids": 0, "shapes": list(shapes), "nShapes": len(shapes), "own": False, "inside": None}, **kw)


def line(name, beat, b=None, **kw):
    s = {k: kw.pop(k) for k in ("ends", "dashes", "marker", "length") if k in kw}
    return part(name, beat, b, [shape(b=b, stroke=True, fill=False, **s)], own=True, **kw)


def rect(name, beat, b=None, **kw):
    return part(name, beat, b, [shape("rect", b)], own=True, **kw)


def words(name, beat=None, text="Some words", **kw):
    return part(name, beat, text=text, **kw)


def make(parts, spec=None, lang=LANG, **kw):
    return ML.compile_labels(parts, spec or {"beats": []}, lang, **kw)


def by_id(sc):
    return {b["id"]: b for b in sc["beats"]}


def clock(sc):
    """{id: (start, end)} on the scene's clock."""
    out = {}
    for b in sc["beats"]:
        t = b["at"] if "at" in b else out[b["after"]][1] + b["gap"] if "after" in b else out[b["with"]][0] + b["offset"]
        out[b["id"]] = (t, t + b["dur"] + b.get("stagger", 0) * ((len(b["sel"]) if isinstance(b["sel"], list) else 1) - 1))
    return out


def rules():
    print("shapes")
    e = lambda p: ML.effect_of(p)[0]
    wide, tall = box(w=600, h=40), box(w=40, h=600)
    cases = [("a wide bar grows sideways", rect("a", 1, wide), "grow-x"), ("a tall bar grows up", rect("a", 1, tall), "grow-y"), ("a square settles in", rect("a", 1), "spring"),
             ("a line is drawn", line("a", 1), "draw"), ("a dashed line is drawn", line("a", 1, dashes=20), "draw"), ("a dash too fine to follow is wiped", line("a", 1, dashes=900), "wipe-right"),
             ("a line whose path runs right to left is wiped", line("a", 1, wide, ends=[700, 300, 100, 300]), "wipe-right"),
             ("… an arrow that points left is drawn from its source", line("a", 1, wide, ends=[700, 300, 100, 300], marker=True), "draw"),
             ("words only fade", words("a", 1), "fade"), ("a card with words rises without scaling", part("a", 1, text="x", paint=True, kids=2), "fade-up"),
             ("a drawing of four shapes is wiped, not faded whole", part("a", 1, shapes=[shape() for _ in range(4)]), "wipe-right"), ("an icon of two settles in", part("a", 1, shapes=[shape(), shape()]), "spring"),
             ("an HTML rule grows", part("a", 1, wide, paint=True), "grow-x"), ("an image fades", part("a", 1, image=True), "fade")]
    for name, p, want in cases:
        check(name, e(p) == want, e(p))
    g = part("bars", 1, shapes=[shape("rect", box(100 + 80 * i, 700 - 100 * i, 40, 100 + 100 * i), path=f"#b{i}") for i in range(3)])
    check("a group of columns on one base grows column by column", ML.effect_of(g) == ("grow-y", ["#b0", "#b1", "#b2"]), ML.effect_of(g))
    g = part("frame", 1, shapes=[shape(stroke=True, fill=False, path=f"#l{i}") for i in range(3)])
    check("a group of lines: the pen follows its lines, not the group (it has no length)", ML.effect_of(g) == ("draw", ["#l0", "#l1", "#l2"]), ML.effect_of(g))

    print("the order")
    sc, notes = make([words("title"), words("axis-name", 1), line("axis", 1), rect("ours", 2, tall), words("ours-name", 2), line("gap", 3), words("gap-name", 3)])
    ids, t = [b["id"] for b in sc["beats"]], clock(sc)
    check("the title tier without an automatic beat gets one", ids[0] == "title" and by_id(sc)["title"]["role"] == "title", ids)
    check("marks set off before their words", ids[1:] == ["axis", "axis-name", "ours", "ours-name", "gap", "gap-name"] and t["axis-name"][0] - t["axis"][0] == 0.15, ids)
    check("the next beat follows the marks of the one before", 0 <= t["ours"][0] - t["axis"][1] <= 0.06, t)
    landed = max(v[1] for k, v in t.items() if not k.startswith("gap"))
    check("the last beat waits for everything, then holds 0.3–0.5 s", 0.3 <= t["gap"][0] - landed <= 0.5, (t["gap"], landed))
    check("the point is the last beat's telling mark", sc["point"] == "gap" and not notes, (sc["point"], notes))
    sc, _ = make([line("a", 1), rect("bar", 2, wide), part("number", 2, text="58 %", fx="count-up"), words("n", 2)])
    check("a number that counts in the last beat is the point", sc["point"] == "number", sc["point"])
    sc, notes = make([rect("bar", 1, tall), words("last", 2)])
    check("a last beat of words only is said", any("only words" in n for n in notes), notes)

    print("rows")
    sc, _ = make([rect(f"lane-{i}", 1, box(100, 300 + 60 * i, 900, 40)) for i in (10, 2, 1)] + [words(f"lane-{i}-name", 1, b=box(110, 305 + 60 * i, 80, 30)) for i in (1, 2, 10)])
    b = by_id(sc)
    check("a row is one beat in the order of its numbers", b["lane"]["sel"] == ["[data-part='lane-1']", "[data-part='lane-2']", "[data-part='lane-10']"] and b["lane"]["stagger"] == 0.1, b)
    names = [x for x in sc["beats"] if x["id"] != "lane"]
    check("a row of words keeps step with its row of marks", len(names) == 1 and names[0]["stagger"] == b["lane"]["stagger"], sc["beats"])
    check("words on a bar wait until the bar is under them", names[0]["offset"] >= 0.5 * b["lane"]["dur"], names)
    sc, _ = make([rect(f"dot-{i}", 1) for i in range(1, 41)])
    check("a long row stays within 1.2 s", 0.02 <= sc["beats"][0]["stagger"] <= 1.2 / 39 + 0.001, sc["beats"][0]["stagger"])
    ground, van = rect("road", 1, box(100, 300, 1200, 400)), part("van", 1, box(900, 400, 200, 80), [shape() for _ in range(4)])
    sc, _ = make([van, ground])
    check("a mark drawn on a bar comes after the bar, whatever their order in the file", [x["id"] for x in sc["beats"]] == ["road", "van"] and by_id(sc)["van"]["offset"] >= 0.2, sc["beats"])

    print("what waits for a pen")
    run = lambda k=1, **kw: line("run", k, box(200, 500, 1000, 0), length=1000, **kw)
    dot = lambda n, x, k=1: part(n, k, box(x - 16, 484, 32, 32), [shape("circle", box(x - 16, 484, 32, 32))], own=True)
    late = lambda sc, a, b: clock(sc)[a][0] - clock(sc)[b][0]
    for order in ("dot first", "line first"):
        ps = [dot("end", 1200), run()]
        sc, _ = make(ps if order == "dot first" else ps[::-1])
        d = by_id(sc)["run"]["dur"]
        check(f"a dot at a line's end waits until the pen is there ({order} in the file)", 0.6 * d <= late(sc, "end", "run") <= d and by_id(sc)["run"].get("at") == 0, sc["beats"])
    sc, _ = make([dot("begin", 200), run(), words("begin-name", 1, b=box(150, 530, 100, 40))])
    check("a dot where the line sets off does not wait, nor do its words", clock(sc)["begin"][0] == 0 and clock(sc)["begin-name"][0] == 0.15, sc["beats"])
    sc, _ = make([run(), dot("half", 700), dot("end", 1200)])
    check("a stop on the way is there when the pen passes it", 0 < late(sc, "half", "run") < late(sc, "end", "run"), sc["beats"])
    sc, _ = make([run(fx="trace"), dot("end", 1200)])
    check("a trace is slower to arrive than a drawn line, and its dot knows", late(sc, "end", "run") >= 0.8 * by_id(sc)["run"]["dur"], sc["beats"])
    sc, _ = make([run(), dot("end", 1200), words("end-name", 1, b=box(1150, 560, 200, 40)), words("far", 1, b=box(100, 800, 200, 40))])
    check("the caption of a dot that waits follows it, other words do not", abs(late(sc, "end-name", "end") - 0.15) < 0.002 and clock(sc)["far"][0] == 0.15, sc["beats"])
    sc, _ = make([run(), words("answer", 1, b=box(1260, 480, 300, 40))])
    check("words a line points at wait for it", late(sc, "answer", "run") >= 0.6 * by_id(sc)["run"]["dur"], sc["beats"])
    next_ = line("next", 1, box(1216, 500, 400, 0), length=400)
    sc, _ = make([next_, run(), dot("end", 1200)])
    check("a line that sets off from that dot comes after it", clock(sc)["next"][0] > clock(sc)["end"][0] > clock(sc)["run"][0], sc["beats"])
    area = part("area", 1, box(200, 300, 1000, 500), [shape("polygon", box(200, 300, 1000, 500))], own=True, fx="wipe-right")
    fall = line("fall", 1, box(200, 300, 1000, 390), ends=[200, 300, 1200, 690], fx="trace")
    sc, _ = make([area, fall])
    check("an area does not run ahead of its trace", late(sc, "area", "fall") >= 0.8 * by_id(sc)["fall"]["dur"], sc["beats"])
    ring = [line(n, 1, b, ends=e, marker=True) for n, b, e in (("north", box(200, 300, 400, 0), [200, 300, 600, 300]), ("east", box(600, 300, 0, 300), [600, 300, 600, 600]),
                                                 ("south", box(200, 600, 400, 0), [600, 600, 200, 600]), ("west", box(200, 300, 0, 300), [200, 600, 200, 300]))]
    sc, _ = make(ring)
    t = clock(sc)
    check("a ring of lines starts at the first in the file and goes round", t["north"][0] == 0 and t["north"][0] < t["east"][0] < t["south"][0] < t["west"][0], t)
    sc, _ = make([run()] + [dot(f"stop-{i}", 200 + 250 * i) for i in (1, 2, 3, 4)])
    t = clock(sc)
    r_, st = by_id(sc)["run"], by_id(sc)["stop"]
    pen = [r_["dur"] * ML._pen_at(LANG["ease"], min(ML.ARRIVED, i / 4)) for i in (1, 2, 3, 4)]
    check("a row of stops on one line stays a row when no stop is ahead of the pen", all(st["offset"] + i * st["stagger"] >= pen[i] - 0.001 for i in range(4)), (st, pen))
    sc, _ = make([run(fx="trace")] + [dot(f"stop-{i}", 200 + 250 * i) for i in (1, 2, 3, 4)])
    t, d = clock(sc), by_id(sc)["run"]["dur"]
    pen = [d * ML._pen_at(LANG["move"], min(ML.ARRIVED, (250 * i - 30) / 1000)) for i in (1, 2, 3, 4)]
    check("… and each stop comes up at its own time when the pen is slower than the row", all(t[f"stop-{i + 1}"][0] >= pen[i] - 0.02 for i in range(4)) if "stop-1" in t else
          all(by_id(sc)["stop"]["offset"] + i * by_id(sc)["stop"]["stagger"] >= pen[i] - 0.02 for i in range(4)), (t, pen))
    sc, _ = make([line("a", 1), run(2), dot("end", 1200, 2)])
    t = clock(sc)
    check("the hold before the last beat stands: its line opens it", 0.3 <= t["run"][0] - t["a"][1] <= 0.5 and sc["point"] == "run" and t["end"][0] > t["run"][0], (t, sc["point"]))

    print("in from the left")
    van = lambda n, x, y, **kw: part(n, kw.pop("k", 1), box(x, y, 200, 80), [shape() for _ in range(4)], fx="slide-right", **kw)
    b = by_id(make([van("van", 900, 400)])[0])["van"]
    check("with a clear way: from off the canvas", (b["effect"], b["dir"]) == ("enter-from", "left") and 0.6 <= b["dur"] <= 1.1, b)
    b = by_id(make([rect("stop", 1, box(700, 380, 120, 120)), van("van", 900, 400)])[0])["van"]
    check("something stands in its way: a short slide that stops short of it", b["effect"] == "fade-left" and b["dir"] == "left" and 16 <= b["dist"] <= 72, b)
    b = by_id(make([rect("lane", 1, box(600, 390, 900, 100)), van("van", 900, 400)])[0])["van"]
    check("on a lane that begins inside the slide it stays on its lane", b["effect"] == "fade-left" and b["dist"] <= 296, b)
    b = by_id(make([van("van", 900, 400), rect("later", 2, box(700, 380, 120, 120))])[0])["van"]
    check("what arrives later is not in the way", b["effect"] == "enter-from", b)
    b = by_id(make([words("card", 1, b=box(900, 400, 300, 200), fx="slide-right")])[0])["card"]
    check("words slide a short way, they do not cross the canvas", b["effect"] == "fade-left", b)
    b = by_id(make([van("van", 900, 400)], allowed={"fade", "wipe-right"})[0])["van"]
    check("a pack without sideways travel: a fade", b["effect"] == "fade" and "dist" not in b, b)

    print("the time a build may take")
    many = [line(f"step{'abcdefghij'[i]}", i + 1, length=1800) for i in range(9)]
    sc, notes = make(many)
    end = max(v[1] for v in clock(sc).values())
    check("nine beats play inside 4.5 s, the hold kept", end <= 4.55 and [b for b in sc["beats"]][-1]["gap"] == 0.35, (end, sc["beats"][-1]))
    check("… and the run says they are too fast to follow", any("too fast" in n for n in notes) or end / 9 > 0.45, notes)
    check("no beat is shorter than 0.2 s", min(b["dur"] for b in sc["beats"]) >= 0.2)

    print("the automatic plan underneath")
    t_, x_ = words("title"), rect("hero", 1, wide)
    spec = {"axis": {"axis": "y", "dir": "up"}, "beats": [{"id": "b1", "role": "title", "sel": t_["path"], "at": 0, "dur": 0.4}, {"id": "b2", "role": "subtitle", "sel": x_["path"], "at": 0.1, "dur": 0.4},
                                                          {"id": "b3", "role": "svg-card", "sel": ["#slide > :nth-child(900)", x_["path"]], "at": 0.3, "dur": 0.4, "text": "A forgotten box"}]}
    sc, notes = make([t_, x_, part("icon", 2, shapes=[shape()])], spec)
    b = by_id(sc)
    check("the title keeps the automatic plan's own arrival", "title" not in b and "title" in sc["keep"], sc)
    check("a role the plan gave to a labelled part of the drawing is not kept: one beat per element", "subtitle" not in sc["keep"], sc["keep"])
    check("a part nobody labelled arrives with beat 1, and is named", b["unlabelled"]["sel"] == "#slide > :nth-child(900)" and any("A forgotten box" in n for n in notes), (b, notes))
    check("what travels takes the slide's one direction", b["icon"].get("dir") == "up", b["icon"])
    check("a shape that paints nothing (a route) is no forgotten part", "unlabelled" not in by_id(make([t_, x_], spec, blank={"#slide > :nth-child(900)"})[0]))

    print("notes and odd labels")
    sc, notes = make([line("a", 1, box(100, 300)), line("b", 2, box(900, 300)), words("b-name", None, b=box(900, 420, 200, 40))])
    check("a forgotten data-beat: the beat of what it stands next to, and said", by_id(sc)["b-name"].get("with") == "b" and any("b-name" in n for n in notes), (sc["beats"], notes))
    sc, notes = make([line("a", 1), part("inner", 1, inside="a")])
    check("a part inside a part arrives with it", [x["id"] for x in sc["beats"]] == ["a"] and any("inner" in n for n in notes), notes)
    sc, notes = make([line("a", 1, fx="explode"), words("w", 1, fx="grow-x")])
    check("an effect no label can ask for, words asked to stretch: by the shape, and said", [x["effect"] for x in sc["beats"]] == ["draw", "fade"] and len(notes) == 2, (sc["beats"], notes))
    check("no beat on any part: the automatic plan stands", make([line("a", None)])[0] is None)
    sc, _ = make([part("load", 1, carry="k1", b=wide, shapes=[shape("rect", wide)], own=True), line("a", 1)], arriving={"k1"})
    check("a part that travels in with the cut is there from the start", by_id(sc)["load"]["effect"] == "fade" and by_id(sc)["load"]["at"] == 0, sc["beats"])
    j = rect("shared", 3)
    sc, _ = make([line("a", 1), line("b", 2), j], join=[j["path"]])
    check("a mark shared with the slide before opens the body", sc["beats"][0]["id"] == "shared", sc["beats"])
    sc, _ = make([part("icon", 1, shapes=[shape()]), rect("bar", 1, wide)], allowed={"fade", "fade-up", "wipe-right"})
    check("a pack's own effects only", {b["effect"] for b in sc["beats"]} == {"fade-up", "wipe-right"}, sc["beats"])
    for p in choreograph.PERSONALITIES:
        l_ = choreograph.language_of({"personality": p})
        sc, _ = make([line("a", 1), rect("b", 2, tall), line("c", 3)], lang=l_)
        t = clock(sc)
        check(f"{p}: a hold of 0.3–0.5 s before the point, at its own pace", 0.295 <= t["c"][0] - t["b"][1] <= 0.505 and by_id(sc)["b"]["dur"] == round(1.3 * l_["baseMs"] / 1000, 3), t)
    chart = part("chart", 2, box(200, 300, 900, 500), kids=1)
    spec = {"beats": [{"id": "b1", "role": "chart-mark", "sel": chart["path"] + " > :nth-child(1)", "effect": "trace", "at": 0.5, "dur": 0.8, "by": "x"},
                      {"id": "b2", "role": "chart-label", "sel": chart["path"] + " > :nth-child(2)", "effect": "fade", "at": 1.1, "dur": 0.3}]}
    sc, _ = make([line("a", 1), chart], spec)
    b = by_id(sc)
    check("a labelled chart builds by the parts the automatic plan reads in it", b["chart-1"]["effect"] == "trace" and b["chart-1"]["role"] == "chart-mark" and b["chart-2"]["offset"] == 0.6 and "unlabelled" not in b, sc["beats"])


def door(root):
    print("the door scenes come in by")
    d = os.path.join(root, "door")
    os.makedirs(os.path.join(d, "motion"))
    for n in ("01-a.html", "02-b.html"):
        open(os.path.join(d, n), "w").write("<html></html>")

    def cli(*a, stdin=None):
        return subprocess.run([sys.executable, os.path.join(HERE, "..", "bin", "imprimatur"), "scene", "--deck-dir", d, *a], input=stdin, capture_output=True, text=True, timeout=60)
    good = {"name": "mine", "beats": [{"id": "a", "effect": "draw", "sel": "#x", "at": 0}]}
    r = cli("--submit", "2", "--from", "-", stdin=json.dumps(good))
    own = os.path.join(d, "motion", "director-02.json")
    check("a scene is handed in as the slide's own file", r.returncode == 0 and json.load(open(own))["slides"] == {"02-b.html": good}, r.stdout + r.stderr)
    was = open(own).read()
    for what, text, word in (("not JSON", "{", "JSON"), ("no beats", '{"name": "x"}', "beats"), ("another slide's scene", json.dumps({"slides": {"01-a.html": good}}), "one slide at a time"),
                             ("a `via` of points", json.dumps({"beats": [{"id": "go", "effect": "travel", "token": "#a", "via": [[1, 2]]}]}), "via")):
        r = cli("--submit", "02", "--from", "-", stdin=text)
        check(f"{what}: refused with the reason, the scene there stands", r.returncode == 1 and word in r.stdout and open(own).read() == was, r.stdout + r.stderr)
    scene_files.write_labels(d, {"02-b.html": dict(good, name="labels"), "01-a.html": dict(good, name="labels")}, planned={"01-a.html", "02-b.html"})
    r = cli("--show", "02")
    check("--show gives the scene the slide plays", json.loads(r.stdout)["name"] == "mine", r.stdout)
    check("--drop: the script's version is back", cli("--drop", "02").returncode == 0 and json.loads(cli("--show", "02").stdout)["name"] == "labels")
    scene_files.write_labels(d, {}, planned={"02-b.html"})
    check("labels.json keeps the slides a run did not plan, and drops one that lost its labels", list(scene_files.read(d).slides) == ["01-a.html"], scene_files.read(d).slides)
    scene_files.write_labels(d, {}, planned={"01-a.html"})
    check("no labels, no file", not os.path.exists(os.path.join(d, "motion", "labels.json")))


def deck(root):
    from test_motion_story import _h1, build, harness_json, launch, spec_of
    print("a labelled deck")
    d = os.path.join(root, "deck")
    svg = lambda s: f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" viewBox="0 0 1920 1080">{s}</svg>'
    txt = lambda n, k, x, y, t, a="": f'<div data-part="{n}" data-beat="{k}" {a} style="position:absolute;left:{x}px;top:{y}px;width:360px;font-size:32px">{t}</div>'
    title = lambda t: _h1(t).replace("<h1", '<h1 data-part="title"')
    lanes = title("Three lanes go first") + svg(
        '<rect data-part="road" data-beat="1" x="200" y="300" width="1000" height="440" fill="rgb(232,232,232)"/>'
        + "".join(f'<rect data-part="lane-{i}" data-beat="2" x="200" y="{300 + 120 * (i - 1)}" width="1000" height="100" fill="rgb(65,97,128)"/>'
                  f'<line data-part="run-{i}" data-beat="2" x1="420" y1="{350 + 120 * (i - 1)}" x2="{1000 - 100 * i}" y2="{350 + 120 * (i - 1)}" stroke="#fff" stroke-width="6"/>' for i in (1, 2, 3))
        + '<path data-part="bracket" data-beat="3" d="M1230 300 H1260 V640 H1230" fill="none" stroke="#222" stroke-width="4"/>'
        + '<path id="route" d="M200 900 H1200" fill="none" stroke="none"/>') \
        + "".join(txt(f"order-{i}", 2, 220, 325 + 120 * (i - 1), f"Lane {i}", 'class="w"') for i in (1, 2, 3)) + txt("share", 3, 1300, 440, "62 %", 'data-fx="count-up"')
    slides = {"01-lanes.html": lanes,
              "02-plain.html": _h1("Nothing here is labelled") + '<p style="position:absolute;left:200px;top:320px">One line of words</p>',
              "03-lanes.html": lanes.replace("Three lanes", "The same lanes"),
              "04-half.html": title("One box was forgotten") + svg('<line data-part="base" data-beat="1" x1="200" y1="800" x2="1400" y2="800" stroke="#222" stroke-width="4"/><rect data-part="ours" data-beat="2" x="300" y="400" width="120" height="398" fill="rgb(65,97,128)"/>')
              + '<div style="position:absolute;left:900px;top:300px;width:500px;height:200px;background:#eee">A forgotten box</div>'}
    slides["05-pen.html"] = title("The dot waits for the line") + svg(
        '<path data-part="fall" data-beat="1" data-fx="trace" d="M200 400 L900 600 L1500 760" fill="none" stroke="rgb(65,97,128)" stroke-width="8"/>'
        '<circle data-part="end-dot" data-beat="1" cx="1500" cy="760" r="16" fill="rgb(65,97,128)"/>'
        '<path data-part="onward" data-beat="1" d="M1520 760 H1700" fill="none" stroke="#222" stroke-width="4"/>'
        '<g data-part="van" data-beat="2" data-fx="slide-right" fill="rgb(29,45,61)"><rect x="900" y="860" width="200" height="60"/><rect x="1104" y="880" width="40" height="40"/><circle cx="940" cy="930" r="14"/><circle cx="1060" cy="930" r="14"/></g>') + (
        '<div data-cobrand="lockup" style="position:absolute;left:100px;top:300px;display:flex;gap:24px"><img data-cobrand="client" alt="Client" style="height:40px" '
        'src="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 width=%2790%27 height=%2740%27%3E%3Crect width=%2790%27 height=%2740%27/%3E%3C/svg%3E">'
        '<svg width="60" height="40"><rect width="60" height="40" fill="#222"/></svg></div>')
    r = build(d, slides, scene={"v": 1, "slides": {"03-lanes.html": {"name": "mine", "beats": [{"id": "x", "effect": "fade", "sel": "[data-part]:not([data-part='title'])", "at": 0}]}}})
    s1, s2, s3 = (spec_of(d, f) for f in sorted(slides)[:3])
    check("a labelled slide plays the scene its labels make", r.returncode == 0 and s1.get("scene") == "labels" and s1.get("scene_from") == "labels", r.stdout[-600:])
    check("… its point the counted number, after the bracket is drawn beside it", {b["id"]: b["effect"] for b in s1["beats"]}.get("share") == "count-up", s1.get("beats"))
    check("an unlabelled slide is planned as before", not s2.get("scene") and len(s2["beats"]) == 2, s2.get("scene"))
    check("a handed-in scene is played in place of the labels", s3.get("scene") == "mine" and "scene_from" not in s3, s3.get("scene"))
    check("the forgotten box is named in the run", "04-half.html: labels" in r.stdout and "A forgotten box" in r.stdout, r.stdout[-600:])
    made = json.load(open(os.path.join(d, "motion", "labels.json")))["slides"]
    check("labels.json holds what the script made for every labelled slide", sorted(made) == ["01-lanes.html", "03-lanes.html", "04-half.html", "05-pen.html"], sorted(made))
    s5 = {b["id"]: b for b in spec_of(d, "05-pen.html")["beats"]}
    # where the line's end is on screen as the dot starts: how long that takes differs with a pack's ease
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br, pg = launch(pw)
        pg.goto("file://" + os.path.join(d, "05-pen.html") + "?t=0")
        pg.wait_for_function("() => window.__imprimaturMotion && window.__imprimaturMotion.built", timeout=15000)
        pg.evaluate(f"() => window.__imprimaturMotion.seek({s5['end-dot']['at']})")
        pen = pg.evaluate("() => { const r = document.querySelector('[id^=imprimatur-trace-] rect'); return r ? +r.getAttribute('x') + +r.getAttribute('width') : 0; }")
        br.close()
    check("in the browser too: the dot and the onward line wait for the trace", s5["fall"]["at"] < s5["end-dot"]["at"] < s5["onward"]["at"] and pen >= 200 + 0.97 * 1300, (pen, s5))
    check("a co-brand lockup stands still: no beat for the client's mark", "unlabelled" not in s5, s5.get("unlabelled"))
    check("… and the van drives in from off the canvas", s5["van"]["effect"] == "enter-from", s5["van"])
    res, p = harness_json([d, "01-lanes.html", "04-half.html", "05-pen.html"])
    rows = res if isinstance(res, list) else list((res or {}).values())
    check("the harness finds nothing on the labelled slides", len(rows) == 3 and not any(x.get("findings") or x.get("error") for x in rows), [(x.get("file"), x.get("findings"), x.get("error")) for x in rows] or p)

    open(os.path.join(d, "motion", "director-03.json"), "w").write(json.dumps({"v": 1, "slides": {"03-lanes.html": {"name": "bad", "beats": [
        {"id": "a", "effect": "fade", "sel": "[data-part='road']", "after": "nobody"}]}}}))
    c = subprocess.run([sys.executable, os.path.join(HERE, "choreograph.py"), "--deck-dir", d, "--files", "03-lanes.html"], capture_output=True, text=True, timeout=120)
    check("a handed-in scene that cannot be timed: exit 1, and the labels play", c.returncode == 1 and "03-lanes.html" in c.stderr and spec_of(d, "03-lanes.html").get("scene_from") == "labels", (c.returncode, c.stderr[-300:]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--keep", default=None)
    a = ap.parse_args()
    rules()
    root = a.keep or tempfile.mkdtemp(prefix="imprimatur-labels-")
    os.makedirs(root, exist_ok=True)
    try:
        door(root)
        try:
            import playwright  # noqa: F401
        except ImportError:
            a.no_browser = True
        if not a.no_browser:
            deck(root)
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"test_motion_labels: {sum(results)}/{len(results)} passed" + (" (no browser: the deck was not planned)" if a.no_browser else ""))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
