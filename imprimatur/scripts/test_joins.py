#!/usr/bin/env python3
"""A join between two slides is named on both (1.16.0).

    python3 scripts/test_joins.py [--no-browser]

The outline put `Join:` on the arriving slide's brief only, so the designer of the slide before never
learned that it had an element to mark, and no gate looked.

  briefs    narrative_brief.py hands every join to both designers: the line of its own brief, or, in
            an outline that names it on one side, the neighbour's line; one id for both
  marks     check_joins.py: an id on one slide only is a finding that names the slide and the element
            that lack it; a pair, an id that runs over three slides, a carry, an echo, a deck with
            motion off, and a neighbour that is not built yet are none
  carries   the same for a carried element (`Carry:`, data-carry); a pair choreograph.py refuses is not half-marked
  gate      `check deck` FAILs on it and `check chunk` does not (browser)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
PY = sys.executable
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-500:]}"))


BRIEF = """# Outline
Arc: a lamp room that had to go dark

## SLIDE 1: The harbour light
Message:    "The harbour light"
Emphasis:   The lamp

## SLIDE 2: The old lamp burned 41 days
Message:    "The old lamp burned 41 days"
Emphasis:   The 41-day bar
{two}
## SLIDE 3: The new lamp has burned since May
Message:    "The new lamp has burned since May"
Emphasis:   The new lamp
{three}
## SLIDE 4: Keepers sleep
Message:    "Keepers sleep"
Join:       none — the turn to people
"""
ONE_SIDE = BRIEF.format(two="", three="Join:       the lamp — 02 ends on its 41-day bar, 03 opens on its new bulb\n")
BOTH = BRIEF.format(two="Join:       to 03 · id lamp · the 41-day bar, the point, lands last\n",
                    three="Join:       from 02 · id lamp · the new bulb, first after the title\n")


def deck(root, name, slides, outline=None, motion=True, rows=None):
    d = os.path.join(root, name)
    os.makedirs(d)
    for f, body in slides.items():
        open(os.path.join(d, f), "w", encoding="utf-8").write(
            f'<html><body><div id="slide"><h1>{f}</h1>{body}</div></body></html>')
    rows = rows if rows is not None else [{"n": int(f[:2]), "file": f, "status": "written"} for f in sorted(slides)]
    json.dump({"motion": {"enabled": motion}, "slides": rows}, open(os.path.join(d, "deck-state.json"), "w"))
    if outline:
        open(os.path.join(d, "narrative-outline.md"), "w", encoding="utf-8").write(outline)
    return d


def briefs_checks(root):
    def said(d, n):
        p = subprocess.run([PY, os.path.join(HERE, "narrative_brief.py"), "--deck-dir", d, "--slides", str(n), "--no-arc"],
                           capture_output=True, text=True)
        return [ln for ln in p.stdout.splitlines() if ln.strip().lower().startswith("join")]
    d = deck(root, "b-one", {}, ONE_SIDE)
    two, three = said(d, 2), said(d, 3)
    check("briefs: a join named only on slide 3's brief reaches slide 2's designer too, as `to 03`, with its words",
          len(two) == 1 and "to 03" in two[0] and "41-day bar" in two[0], two)
    check("briefs: … and both are told the same id", any("join-02-03" in x for x in two) and any("join-02-03" in x for x in three), (two, three))
    d = deck(root, "b-both", {}, BOTH)
    two, three = said(d, 2), said(d, 3)
    check("briefs: named on both sides, each designer gets its own line once, unchanged",
          two == ["Join:       to 03 · id lamp · the 41-day bar, the point, lands last"]
          and three == ["Join:       from 02 · id lamp · the new bulb, first after the title"], (two, three))
    check("briefs: `Join: none` and a cut without a join hand nothing on", said(d, 1) == [] and len(said(d, 4)) == 1, (said(d, 1), said(d, 4)))
    import story_score
    b = story_score.load_briefs(d)
    check("briefs: story_score reads a join on the arriving slide only (the `to` line is not a second join)",
          "Join" not in b.get(2, {}) and "lamp" in b.get(3, {}).get("Join", ""), b)


def marks_checks(root):
    try:
        import check_joins
    except ImportError as e:
        return check("marks: check_joins.py exists", False, e)
    F = check_joins.findings
    A, B = '<div data-join="lamp"><p>41 days</p></div>', '<p data-join="lamp">since May</p>'
    s = lambda **k: {f: k.get(f[3:-5], "") for f in ("01-a.html", "02-b.html", "03-c.html", "04-d.html")}
    f = F(deck(root, "pair", s(b=A, c=B), BOTH))
    check("marks: a matched pair is no finding", f == [], f)
    f = F(deck(root, "arriving", s(c=B), BOTH))
    check("marks: only the arriving slide marked: one finding, on the slide before, naming the id, the mark and what to tag",
          len(f) == 1 and f[0]["slide"] == "02-b.html" and all(x in f[0]["text"] for x in ("lamp", "03-c.html", "since May", "41-day bar"))
          and f[0]["severity"] == "FAIL", f)
    f = F(deck(root, "leaving", s(b=A), BOTH))
    check("marks: only the outgoing slide marked: the finding is on the arriving slide", len(f) == 1 and f[0]["slide"] == "03-c.html", f)
    f = F(deck(root, "old-outline", s(c=B), ONE_SIDE))
    check("marks: an outline with the old one-sided line still says which slide lacks it", len(f) == 1 and f[0]["slide"] == "02-b.html", f)
    f = F(deck(root, "no-outline", s(c=B)))
    check("marks: no outline: the finding is on the marked slide and names both neighbours",
          len(f) == 1 and f[0]["slide"] == "03-c.html" and "02-b.html" in f[0]["text"] and "04-d.html" in f[0]["text"], f)
    f = F(deck(root, "two-ids", s(b=A.replace("lamp", "bulb"), c=B), BOTH))
    check("marks: one id on each side that differ are findings that name each other", f and "bulb" in " ".join(x["text"] for x in f)
          and all(x["severity"] == "FAIL" for x in f), f)
    f = F(deck(root, "three", s(b=A, c=B, d=B)))
    check("marks: an id that runs over three slides is no finding", f == [], f)
    f = F(deck(root, "apart", s(a=A, d=B)))
    check("marks: the same id on slides that are not neighbours joins no cut: a finding", len(f) >= 1, f)
    f = F(deck(root, "echo", s(a='<g data-echo="beam"></g>', d='<g data-echo="beam"></g>', b='<img data-carry="map">', c='<img data-carry="map" width="9">')))
    check("marks: bookends (data-echo) and a carry that changes size are none of this check's business", f == [], f)
    f = F(deck(root, "still", s(c=B), BOTH, motion=False))
    check("marks: motion off: the marks do nothing, no finding", f == [], f)
    rows = [{"n": 1, "file": "01-a.html", "status": "written"}, {"n": 2, "file": "02-b.html", "status": "pending"},
            {"n": 3, "file": "03-c.html", "status": "written"}]
    f = F(deck(root, "unbuilt", {"01-a.html": "", "03-c.html": B}, BOTH, rows=rows))
    check("marks: the neighbour is not built yet: no finding", f == [], f)
    rows[1].pop("file")
    f = F(deck(root, "unbuilt-nofile", {"01-a.html": "", "03-c.html": B}, BOTH, rows=rows))
    check("marks: … nor when its row has no file name yet", f == [], f)
    f = F(deck(root, "comment", s(c='<!-- data-join="lamp" --><script>var x = \'<p data-join="lamp">\'</script>')))
    check("marks: a mark in a comment or a script is not a mark", f == [], f)
    seen = 0
    for base, _dirs, files in os.walk(PLUGIN):
        if "deck-state.json" in files and not any(p in base for p in ("experiments", "__pycache__")):
            seen += 1
            f = F(base)
            check(f"marks: the shipped deck {os.path.relpath(base, PLUGIN)} has none", f == [], f)
    check("marks: at least one shipped deck was read", seen >= 1, seen)


def carry_checks(root):
    """The same two halves for a carried element (`Carry:`, data-carry)."""
    import check_joins
    import choreograph
    import story_score
    F = lambda d: [f for f in check_joins.findings(d) if f["check"] == "carry.half"]
    one = BRIEF.format(two="", three='Carry:      the figure "41 days" from slide 2 (02 → 03), stay\n')
    both = BRIEF.format(two="Carry:      to 03 · id days · the figure 41 days, stay\n",
                        three="Carry:      from 02 · id days · the figure 41 days, stay\n")

    def said(d, n):
        p = subprocess.run([PY, os.path.join(HERE, "narrative_brief.py"), "--deck-dir", d, "--slides", str(n), "--no-arc"],
                           capture_output=True, text=True)
        return [ln for ln in p.stdout.splitlines() if ln.startswith("Carry")]
    d = deck(root, "c-one", {}, one)
    two, three = said(d, 2), said(d, 3)
    check("carry briefs: a carry named only on slide 3's brief reaches slide 2's designer, with its words and one id for both",
          len(two) == 1 and "to 03" in two[0] and "41 days" in two[0] and two[0].endswith("stay") and "carry-02-03" in two[0]
          and any("carry-02-03" in x for x in three), (two, three))
    d = deck(root, "c-both", {}, both)
    check("carry briefs: named on both sides, each designer gets its own line once", [len(said(d, 2)), len(said(d, 3))] == [1, 1], (said(d, 2), said(d, 3)))
    check("carry briefs: choreograph and story_score ask the arriving slide for it, never the one being left",
          list(choreograph.brief_field(d, "Carry")) == [3] and [n for n, b in story_score.load_briefs(d).items() if "Carry" in b] == [3],
          (choreograph.brief_field(d, "Carry"), story_score.load_briefs(d)))
    s = lambda **k: {f: k.get(f[3:-5], "") for f in ("01-a.html", "02-b.html", "03-c.html", "04-d.html")}
    A = '<b data-carry="days" style="font-size:40px">41 days</b>'
    f = F(deck(root, "c-pair", s(b=A, c=A), both))
    check("carry: a pair is no finding", f == [], f)
    f = F(deck(root, "c-half", s(c=A), one))
    check("carry: marked on the arriving slide only: a FAIL on the slide before that names the id, the mark and the thing",
          len(f) == 1 and f[0]["slide"] == "02-b.html" and f[0]["severity"] == "FAIL"
          and all(x in f[0]["text"] for x in ("data-carry", "days", "03-c.html", "the figure")), f)
    f = F(deck(root, "c-half-out", s(b=A), both))
    check("carry: marked on the outgoing slide only: a FAIL on the arriving slide", len(f) == 1 and f[0]["slide"] == "03-c.html", f)
    f = F(deck(root, "c-refused", s(b=A, c=A.replace("40px", "96px")), both))
    check("carry: a pair choreograph.py refuses (text at another size) is marked on both slides: not half-marked", f == [], f)
    f = F(deck(root, "c-size", s(b='<img data-carry="map" width="300">', c='<img data-carry="map" data-carry-morph width="900">')))
    check("carry: a pair that changes size, with data-carry-morph on one side, is no finding", f == [], f)
    f = F(deck(root, "c-three", s(b=A, c=A, d=A)))
    check("carry: an element carried over three slides is no finding", f == [], f)
    f = F(deck(root, "c-still", s(c=A), both, motion=False))
    check("carry: motion off: no finding", f == [], f)
    rows = [{"n": 2, "file": "02-b.html", "status": "pending"}, {"n": 3, "file": "03-c.html", "status": "written"}]
    f = F(deck(root, "c-unbuilt", {"03-c.html": A}, both, rows=rows))
    check("carry: the neighbour is not built yet: no finding", f == [], f)
    d = deck(root, "c-with-join", s(a='<p data-join="lamp">x</p>', b='<p data-join="lamp">x</p>' + A, c=A.replace("days", "nights")), both)
    f = check_joins.findings(d)
    check("carry: beside a whole join, only the carry is reported", f and {x["check"] for x in f} == {"carry.half"}, f)


def gate_checks(root):
    import ds_config
    ds = ds_config.load()
    cover = open(os.path.join(ds.templates_dir, (ds.pick_template("cover") or "01-cover") + ".html"), encoding="utf-8").read()

    def mark(html):
        import re
        out, n = re.subn(r"<(h1|h2|p)\b", r'<\1 data-join="lamp"', html, count=1)
        assert n
        return out
    d = os.path.join(root, "gate")
    os.makedirs(d)
    fonts = os.path.join(ds.templates_dir, "fonts")
    if os.path.isdir(fonts):
        shutil.copytree(fonts, os.path.join(d, "fonts"))
    names = ("01-a.html", "02-b.html")

    def put(a, b):
        for f, h in zip(names, (a, b)):
            open(os.path.join(d, f), "w", encoding="utf-8").write(h)
    json.dump({"design_system": ds.root, "motion": {"enabled": True},
               "slides": [{"n": i + 1, "file": f, "status": "written"} for i, f in enumerate(names)]},
              open(os.path.join(d, "deck-state.json"), "w"))

    def cli(*args):
        p = subprocess.run([PY, os.path.join(HERE, "gates.py")] + list(args) + ["--deck-dir", d, "--json"], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def qa_joins():
        p = subprocess.run([PY, os.path.join(HERE, "qa.py"), "--deck-dir", d, "--json"], capture_output=True, text=True)
        return json.loads(p.stdout)
    put(mark(cover), mark(cover))
    rc, out = cli("deck")
    check("gate: a matched pair passes `check deck`", rc == 0, out)
    put(cover, mark(cover))
    rc, out = cli("deck")
    check("gate: a one-sided id FAILs `check deck`, naming the slide and the id", rc == 1 and "01-a.html" in out and "lamp" in out, out)
    r = qa_joins()
    check("gate: qa.py --deck-dir counts it once and records no deck pass", r["total_failures"] == 1 and not r["pass"], r.get("joins"))
    rc, out = cli("chunk", "--files", "02-b.html")
    check("gate: `check chunk` on the marked slide alone passes", rc == 0, out)
    put(cover, mark(cover).replace("data-join", "data-carry"))
    rc, out = cli("deck")
    check("gate: a half-marked carry FAILs `check deck` once, naming the slide", rc == 1 and "01-a.html" in out and "data-carry" in out
          and qa_joins()["total_failures"] == 1, out)
    rc, out = cli("chunk", "--files", "02-b.html")
    check("gate: `check chunk` on the slide with the half-marked carry passes", rc == 0, out)
    put(cover, mark(cover))
    json.dump([{"check": "join.half", "slide": r["joins"][0]["slide"], "target": "lamp", "reason": "the owner cut the first half of this join"}],
              open(os.path.join(d, "waivers.json"), "w"))
    r = qa_joins()
    check("gate: a waiver on record excuses it like any other finding", r["pass"], r.get("waivers"))


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-joins-"))
    try:
        briefs_checks(tmp)
        marks_checks(tmp)
        carry_checks(tmp)
        if "--no-browser" not in sys.argv:
            gate_checks(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
