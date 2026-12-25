#!/usr/bin/env python3
"""Tests for the fast flow: the contract check (fast_contract.py), the packets, the waiting, one slide's
way through its builder and its critic (fast_deck.py), and the steps `imprimatur next` walks (process.py).

    python3 scripts/test_fast_deck.py [--no-browser]
"""
import contextlib
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import deck_offline  # noqa: E402
import fast_contract as fc  # noqa: E402
import fast_deck as F  # noqa: E402
import gates  # noqa: E402
import process  # noqa: E402
import tiers  # noqa: E402

PLUGIN = os.path.dirname(HERE)
ACME = os.path.join(os.path.dirname(PLUGIN), "packs", "acme")
if not os.path.isdir(ACME):          # a published copy ships ACME as the default pack
    ACME = os.path.join(PLUGIN, "design-system")
_tmp = tempfile.TemporaryDirectory()
fails = []


def check(name, ok, got=""):
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  → {str(got)[:600]}"))
    if not ok:
        fails.append(name)


BRIEF = """# Deck Brief — Sensors in every cold-chain trailer

## Intake
- **Audience:** executive
- **Outcome:** decision
- **Length:** 4 slides
- **Motion:** {motion}

## Idea
- **Deck idea:** The trailer already knows the load is spoiling; nobody hears it.
- **Anchor:** 41 M EUR written off in 2025, against one alarm that rings in the depot 14 hours later.
- **Swap test:** breaks — no other fleet has the 14 hours.

## Taste dials
- **Density:** sparse
- **Variance:** medium
"""
STORY = """1 · Sensors in every trailer
The trailer knows first.

2 · We wrote off 41 M EUR last year
Figures: 41 M EUR, 2025.
1. a numbered list is not a slide

## SLIDE 3: Three alarms reach nobody
The alarms: door, compressor, probe. The depot hears them 14 hours later.

4 · Fit 300 trailers by 30 June
Start 2 March, 17 weeks.
"""


def entry(n, slug, template, title, **k):
    return dict({"n": n, "slug": slug, "template": template, "visual": "bespoke", "scene": "script", "title": title, "eyebrow": None,
                 "copy": [["The trailer knows", "label"]], "concept": "A long trailer drawn in one line. The line heats up where the load spoils, and that is what is remembered.",
                 "eye": "the trailer → the hot spot → the label", "beats": ["the trailer draws", "the hot spot grows"],
                 "point": "the load spoils where nobody looks", "recipe": "diagram", "carry": None, "join": None, "echo": None}, **k)


CONTRACT = {
    "motif": "temperature line: one line runs through the deck and heats up where the load is lost",
    "arc": "from the loss to the order", "opens": "the line draws", "closes": "the line cools", "cut": "crossfade", "close_cut": "crossfade",
    "parts": "lines draw, marks grow", "system": "Vocabulary: a trailer is one long box, 6 px line. Colour roles: the accent is the hot load, grey is the rest. "
    "Type: title, hero, label. Forbidden: icons, equal cards, a gradient behind words. Grid: twelve columns, 80 px margin.",
    "counts": {"three alarms": ["door", "compressor", "probe"]}, "open": [],
    "slides": [
        entry(1, "cover", "01-cover", "Sensors in every trailer", aloud=["The trailer knows first"], echo={"id": "line", "what": "the line", "box": [80, 600, 1760, 8]}),
        entry(2, "write-off", "05-big-number", "We wrote off 41 M EUR last year", copy=[["41 M EUR", "hero"], ["2025", "label"]], aloud=["a numbered list is not a slide"],
              carry={"id": "trailer", "from": None, "to": 3, "box": [100, 500, 800, 200], "look": "grey box"}),
        entry(3, "alarms", "18-process", "Three alarms reach nobody", copy=[["14 hours later", "label"]], aloud=["The alarms: door, compressor, probe. The depot hears them 14 hours later."], scene="agent",
              carry={"id": "trailer", "from": 2, "to": None, "box": [100, 500, 800, 200], "look": "grey box"}),
        entry(4, "order", "25-close", "Fit 300 trailers by 30 June", copy=[["Start 2 March", "label"], ["17 weeks", "label"]],
              echo={"id": "line", "what": "the line", "box": [80, 600, 1760, 8]})]}


def deck(name, contract=CONTRACT, motion=True, **state):
    d = os.path.join(_tmp.name, name)
    os.makedirs(d)
    open(os.path.join(d, "deck-brief.md"), "w").write(BRIEF.format(motion="yes · crossfade" if motion else "no"))
    open(os.path.join(d, "approved-story.md"), "w").write(STORY)
    open(os.path.join(d, "design-decisions.md"), "w").write("# Design Decisions\n\n## Locked choices\n\n- the owner wants no photographs\n")
    json.dump(dict({"runner": "subagents", "flow": "fast", "skeleton": {"approved": True}, "design_system": ACME,
                    "motion": {"enabled": True, "transition": "crossfade"} if motion else False}, **state),
              open(os.path.join(d, "deck-state.json"), "w"))
    json.dump(contract, open(os.path.join(d, "contract.json"), "w"))
    return d


def fast(d, *argv, stdin=None):
    """(exit code, what it printed) of `imprimatur fast …`, in this process."""
    out, was = io.StringIO(), sys.stdin
    sys.stdin = io.StringIO(stdin or "")
    try:
        with contextlib.redirect_stdout(out):
            rc = F.main(["--deck-dir", d, *map(str, argv)])
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
        out.write("" if isinstance(e.code, int) else str(e.code))
    finally:
        sys.stdin = was
    return rc, out.getvalue()


# ── the contract ─────────────────────────────────────────────────────────────────────────────
base = deck("base")
T = {f[:-5] for f in os.listdir(os.path.join(ACME, "templates"))}
check("a contract that holds has no problem and no question", fc.problems(CONTRACT, base, T) == [] and fc.questions(CONTRACT) == [],
      (fc.problems(CONTRACT, base, T), fc.questions(CONTRACT)))
check("the approved story: `N · title`, `## SLIDE N:`, and a numbered list inside a slide is not a slide",
      sorted(fc.story_blocks(base)) == [1, 2, 3, 4] and "numbered list" in fc.story_blocks(base)[2], fc.story_blocks(base))


open(os.path.join(base, "approved-story.md"), "w").write(STORY.replace("2 · We wrote off 41 M EUR last year", "2 · The write-off (title open)"))
check("a subject whose wording is open takes the author's title", fc.problems(CONTRACT, base, T) == [], fc.problems(CONTRACT, base, T))
open(os.path.join(base, "approved-story.md"), "w").write(STORY)


def broken(change):
    d = copy.deepcopy(CONTRACT)
    change(d)
    return fc.problems(d, base, T)


CASES = [
    ("a title that is not the approved one", lambda d: d["slides"][1].update(title="We lost 41 M EUR"), "approved title"),
    ("a slide more than the owner approved", lambda d: d["slides"].append(entry(5, "more", "22-quote", "More")), "owner approved 4"),
    ("a figure no source has", lambda d: d["slides"][1]["copy"].append(["53 % of it in summer", "label"]), "53 stand"),
    ("counted things without names", lambda d: d.update(counts={}), "counts something"),
    ("counted things with a name missing", lambda d: d.update(counts={"three alarms": ["door", "probe"]}), "2 name"),
    ("a template the pack has not", lambda d: d["slides"][2].update(template="99-none"), "no template 99-none"),
    ("too many beats", lambda d: d["slides"][2].update(beats=list("abcdefg")), "2-6 beats"),
    ("two points in one sentence too long", lambda d: d["slides"][2].update(point="word " * 30), "two points are two slides"),
    ("more words than a viewer reads", lambda d: d["slides"][2].update(copy=[["word " * 120, "label"]]), "nobody takes that in"),
    ("a carry the neighbour does not have", lambda d: d["slides"][2].update(carry=None), "not matched on slide 3"),
    ("a carry without its box", lambda d: d["slides"][1]["carry"].pop("box"), "needs its box"),
    ("a join over a slide", lambda d: d["slides"][0].update(join={"id": "x", "from": None, "to": 3, "what": "y"}), "goes to a neighbour"),
    ("agents for every scene", lambda d: [s.update(scene="agent") for s in d["slides"]], "with scene agent"),
    ("copy without saying what it is", lambda d: d["slides"][0].update(copy=["The trailer knows"]), "exact words"),
    ("approved words that are nowhere", lambda d: d["slides"][2].pop("aloud"), "door, compressor, probe"),
    ("an approved sentence in other words", lambda d: d["slides"][2].update(copy=[["The depot hears them only 14 hours later", "note"]]), "the owner approved \"The depot hears them 14 hours later"),
    ("a cast on one slide only", lambda d: d.update(cast={"trailer": [2]}), "two or more slides"),
    ("a cast on a slide there is not", lambda d: d.update(cast={"trailer": [2, 9]}), "two or more slides"),
    ("a cast of five", lambda d: d.update(cast={k: [1, 2] for k in "abcde"}), "at most 4"),
    ("a slide with no eye", lambda d: d["slides"][0].update(eye=""), "missing eye"),
    # shapes an author may write: a sentence for each, never a crash (2026-12-25: a middle slide with a list of two carries)
    ("a list of carries", lambda d: d["slides"][1].update(carry=[d["slides"][1]["carry"], {"id": "month", "from": None, "to": 3, "box": [0, 0, 9, 9]}]), "slide 2: carry is one object or null, not a list"),
    ("a list of carries on the neighbour", lambda d: d["slides"][2].update(carry=[d["slides"][2]["carry"]]), "slide 3: carry is one object or null, not a list"),
    ("a join that is a text", lambda d: d["slides"][0].update(join="the trailer"), "slide 1: join is one object or null"),
    ("a carry to a file, not a number", lambda d: d["slides"][1]["carry"].update(to="03"), "to is the neighbour's number"),
    ("a carry without an id on either side", lambda d: [d["slides"][i]["carry"].pop("id") for i in (1, 2)], "carry needs its id"),
    ("an echo without an id", lambda d: d["slides"][0].update(echo={"box": [0, 0, 9, 9]}), "echo needs its id"),
    ("a box that is a text", lambda d: d["slides"][1]["carry"].update(box="100 500 800 200"), "box is [left"),
    ("beats in one text", lambda d: d["slides"][2].update(beats="draw"), "beats is a list"),
    ("beats that are objects", lambda d: d["slides"][2].update(beats=[{"a": 1}, {"b": 2}]), "every beat is a text"),
    ("a number written as a text", lambda d: d["slides"][2].update(n="3"), "written as a number"),
    ("slides as an object", lambda d: d.update(slides={"1": {}}), "slides is a list"),
    ("a slide that is a text", lambda d: d["slides"].append("the end"), "slide 5: is an object"),
    ("counts in a list", lambda d: d.update(counts=["three alarms"]), "counts is an object"),
    ("a cast of lists", lambda d: d.update(cast={"trailer": [[1], [2]]}), "two or more slides"),
]
check("a contract that is a list: a sentence, not a crash", "is one object" in fc.problems([CONTRACT], base, T)[0])
check("one element across three slides holds", broken(lambda d: [d["slides"][2]["carry"].update(to=4), d["slides"][3].update(
    carry={"id": "trailer", "from": 3, "to": None, "box": [100, 500, 800, 200], "look": "grey box"})]) == [])
for name, change, said in CASES:
    got = broken(change)
    check(f"refused: {name}", any(said in x for x in got), got)
check("counted things the sources do not name: a question for the owner, not a refusal",
      broken(lambda d: d.update(counts={"three alarms": "not named in the sources"})) == []
      and "three alarms" in fc.questions(dict(CONTRACT, counts={"three alarms": "not named in the sources"}))[0])

for text, asks in (("six products by 31 December, 12 weeks from 22 September", True), ("Start 2 March, 17 weeks, done 30 June", False),
                   ("2 March to 30 June", False), ("12 weeks by 31 December", False), ("from March 2 to March 12, ten days", False),
                   ("1 October 2026, 3 months, then 1 January 2027", False), ("5 May to 9 May, 3 weeks", True),
                   ("14 January, paid back in 14 months, first lane live in March\n1,900 trailers", False), ("from March 1, 2027 to 31 March 2027, 2 weeks", True)):
    check(f"dates and a length of time: {text!r} → {'asks' if asks else 'fine'}", bool(fc.time_mismatch(text)) == asks, fc.time_mismatch(text))
for text, want in (("demurrage still has four meanings", [(4, "meanings")]), ("6 certified data products", [(6, "products")]),
                   ("done in 12 weeks", []), ("$4 costs", []), ("two or three things", [(3, "things")]),
                   ("the next 12 km comes first", [])):
    got = [(n, w) for n, w, _ in fc.counted(text)]
    check(f"counted: {text!r}", got == want, got)

# ── release ──────────────────────────────────────────────────────────────────────────────────
d = deck("release")
st = process.next_step(d)["step"]
check("next: the contract is due, by its own role", st["id"] == "3f" and st["roles"] == ["deck-contract"] and "slide-builder" in st["note"], st)
waited = {}
th = threading.Thread(target=lambda: waited.update(r=subprocess.run(
    [sys.executable, os.path.join(HERE, "fast_deck.py"), "--deck-dir", d, "wait", "packet", "2"], capture_output=True, text=True, timeout=60)))
th.start()
bad = copy.deepcopy(CONTRACT)
bad["slides"][2]["template"] = "99-none"
json.dump(bad, open(os.path.join(d, "contract.json"), "w"))
rc, out = fast(d, "release")
check("a contract that does not hold is not released, and says why", rc == 1 and "99-none" in out and not os.path.isdir(os.path.join(d, "work", "02")), out)
json.dump(CONTRACT, open(os.path.join(d, "contract.json"), "w"))
rc, out = fast(d, "release")
check("released", rc == 0 and "RELEASED" in out, out)
th.join()
check("a builder that waited gets its packet by itself", "# Slide 2 · 02-write-off.html" in waited["r"].stdout, waited["r"].stdout[:300] + waited["r"].stderr[-300:])
pk = open(os.path.join(d, "work", "03", "packet.md")).read()
check("the packet: its entry, the owner's words, the slide it shares an element with, the other slides, the pack, the motion card",
      all(x in pk for x in ("## Your entry", "door, compressor, probe", "2 · We wrote off 41 M EUR last year (shares your carry)", "- 4: Fit 300 trailers", "## Pack", "data-part")), pk[:900])
check("only a slide with a scene of its own reads how to write one", len(pk) > len(open(os.path.join(d, "work", "02", "packet.md")).read()) + 800)
state = json.load(open(os.path.join(d, "deck-state.json")))
check("the plan files are compiled and their checks passed", state["gates"]["plan"]["pass"] and state["gates"]["art"]["pass"]
      and [s["status"] for s in state["slides"]] == ["pending"] * 4 and state["contract"]["released"], state)
dd = open(os.path.join(d, "design-decisions.md")).read()
check("what the owner locked at intake stays in design-decisions.md", "no photographs" in dd and "| 03 | 03-alarms.html | 18-process |" in dd, dd)
th_ = open(os.path.join(d, "motion-thesis.md")).read()
check("the thesis names the slides that move and the pair that travels", "Moves:      03 — " in th_ and "02-write-off.html → 03-alarms.html" in th_, th_)
import narrative_brief  # noqa: E402
check("the outline is one the outline reader reads", sorted(narrative_brief.split_outline(open(os.path.join(d, "narrative-outline.md")).read())[1]) == [1, 2, 3, 4])
st = process.next_step(d)["step"]
check("next: the build is due, a builder and a critic per slide", st["id"] == "4f" and st["roles"] == ["slide-builder", "slide-crit"] and "1-4" in st["note"], st)
still = deck("still", motion=False)
json.dump(dict(CONTRACT, slides=[dict(s, carry=None, echo=None, scene="script") for s in CONTRACT["slides"]]), open(os.path.join(still, "contract.json"), "w"))
rc, out = fast(still, "release")
check("a deck without motion: no thesis, no labels asked for", rc == 0 and not os.path.exists(os.path.join(still, "motion-thesis.md"))
      and "no `data-part`" in open(os.path.join(still, "work", "01", "packet.md")).read(), out)

# ── the cast: drawn once, placed by every builder ────────────────────────────────────────────
c = deck("cast", dict(CONTRACT, cast={"trailer": [2, 4]}))
check("no cast before the release", "release the contract first" in fast(c, "cast")[1])
rc, out = fast(c, "release")
check("released with a cast: the author draws it, and it is said who waits", rc == 0 and "DRAW THE CAST NOW: trailer" in out and "slides 2, 4 wait" in out, out)
check("a slide without a cast does not wait", "# Slide 1 " in fast(c, "wait", "packet", 1, "--seconds", 1)[1])
check("a slide that shows it waits", "STILL WAITING" in fast(c, "wait", "packet", 2, "--seconds", 1)[1])
CASTING = '```svg name="trailer" box="0 0 480 200" use="floor at y 150"\n{}\n```\n'
for name, body, said in (("no file", None, 'no ```svg name="trailer"'), ("words in it", "<g><text>T</text></g>", "text is not allowed"),
                         ("a style", '<rect style="x" width="4" height="4"/>', "style is not allowed"), ("a paint server", '<rect fill="url(#a)" width="4" height="4"/>', "url is not allowed"),
                         ("an open group", '<g><rect width="4" height="4"/>', "do not close"), ("nothing in it", "<g></g>", "nothing is drawn")):
    if body:
        open(os.path.join(c, "cast.md"), "w").write(CASTING.format(body))
    rc, out = fast(c, "cast", "--go")
    check(f"cast not handed out: {name}", rc == 1 and said in out, out)
open(os.path.join(c, "cast.md"), "w").write(CASTING.format('<g><rect x="0" y="0" width="480" height="200" fill="black"/></g>'))
shot, F.fast_cast.sheet = F.fast_cast.sheet, lambda got, path: None
rc, out = fast(c, "cast")
F.fast_cast.sheet = shot
check("its author looks at it before anyone gets it", rc == 0 and "cast.png" in out and "STILL WAITING" in fast(c, "wait", "packet", 2, "--seconds", 1)[1], out)
rc, out = fast(c, "cast", "--go")
two = fast(c, "wait", "packet", 2, "--seconds", 1)[1]
check("handed out: the packet ends with the drawing", rc == 0 and "HANDED OUT: trailer" in out and "Drawn for you" in two and 'width="480"' in two and "floor at y 150" in two, two[-600:])
check("a slide that does not show it does not get it", "Drawn for you" not in fast(c, "wait", "packet", 3, "--seconds", 1)[1])
check("a slide that shows it after all is told where it is", "cast --show trailer" in fast(c, "wait", "packet", 1, "--seconds", 1)[1]
      and 'width="480"' in fast(c, "cast", "--show", "trailer")[1] and "no lorry" in fast(c, "cast", "--show", "lorry")[1])
c = deck("cast-lost", dict(CONTRACT, cast={"trailer": [2, 4]}))
fast(c, "release")
was, F.NO_CAST_S = F.NO_CAST_S, 0
out = fast(c, "wait", "packet", 2, "--seconds", 1)[1]
F.NO_CAST_S = was
check("a cast that never comes does not hold its slides", "# Slide 2 " in out and "Drawn for you" not in out, out[-300:])

# ── one slide: builder and critic ────────────────────────────────────────────────────────────
real, found = F.tool, {"slides": [], "errors": [], "rules": 0}


def tool(*argv, **k):
    """The checks replaced by what they would say; everything else runs."""
    if argv[0] == "measure":
        home, name = argv[2], argv[4]
        look = os.path.join(home, "look")
        os.makedirs(look, exist_ok=True)
        html = open(os.path.join(home, name)).read()
        open(os.path.join(look, name[:-5] + "-still.png"), "w").write(html)
        return 0, json.dumps({"slides": {name: found["slides"]}, "errors": found["errors"], "notes": ["x: carry refused (alone) — y"], "seconds": {"all": 1}, "pictures": []})
    if argv[0] == "check":
        return found["rules"], "PASS slide" if not found["rules"] else "FAIL raw hex"
    return real(*argv, **k)


F.tool = tool
NAME, home = "02-write-off.html", os.path.join(d, "work", "02")
PARTS = '<div data-part="a" data-beat="1">x</div><div data-part="b" data-beat="2" data-carry="trailer">x</div><i data-part="c" data-beat="2"></i>'


def draw(text, words=True):
    s = CONTRACT["slides"][int(NAME[:2]) - 1]
    title, text = s["title"], text + ("".join(f"<p>{w}</p>" for w, _ in s["copy"]) if words else "")
    open(os.path.join(home, NAME), "w").write(f"<html><body id='slide'><h1>{title.replace(' ', '<br>', 1)}</h1>{text}</body></html>")


rc, out = fast(d, "check", 2)
check("nothing to check before the slide exists", rc == 1 and "new_slide.py" in out, out)
draw("v1")
rc, out = fast(d, "check", 2)
check("a slide without its labels and its shared element: named, not published, no picture to the critic",
      rc == 1 and "fewer than 3 data-part" in out and 'data-carry="trailer"' in out and not os.path.exists(os.path.join(d, NAME))
      and not os.listdir(os.path.join(d, "work", "crit")), out)
open(os.path.join(home, NAME), "w").write(f"<h1>We lost 41 M EUR</h1>{PARTS}")
rc, out = fast(d, "check", 2)
check("a title that is not the approved one does not pass", rc == 1 and "stands word for word" in out, out)
NAME, home = "04-order.html", os.path.join(d, "work", "04")
draw("x" + PARTS, words=False)
rc, out = fast(d, "check", 4)
check("the owner's words are looked for on the slide", rc == 1 and 'not on the slide: "Start 2 March"' in out and "17 weeks" in out, out)
os.remove(os.path.join(home, NAME))
NAME, home = "02-write-off.html", os.path.join(d, "work", "02")
draw("v2" + PARTS)
found["slides"] = ["motion: LATE title"]
rc, out = fast(d, "check", 2)
check("only the motion is open: the critic gets the picture, the deck does not get the slide",
      rc == 1 and "the critic has the picture" in out and "PUBLISHED" not in out and "(alone)" not in out, out)
found["slides"] = []
rc, out = fast(d, "check", 2)
row = [s for s in json.load(open(os.path.join(d, "deck-state.json")))["slides"] if s["n"] == 2][0]
check("clean: published and logged written", rc == 0 and "PUBLISHED" in out and os.path.isfile(os.path.join(d, NAME)) and row["status"] == "written", (out, row))
rc, out = fast(d, "done", 2)
check("not done while the critic is looking", rc == 1 and "critic is looking" in out, out)
rc, out = fast(d, "wait", "still", 2, "--seconds", 5)
check("the critic gets the picture's path and nothing about the slide", rc == 0 and out.strip().endswith("02-r1.png") and "41 M" not in out, out)
rc, out = fast(d, "verdict", 2, "--from", "-", stdin="02 | says: a loss | eye: 41\n")
check("a verdict without an ambition score is not sent", rc == 1 and "NOT SENT" in out, out)
rc, out = fast(d, "verdict", 2, "--from", "-", stdin="02 | says: They lost 41 M. | eye: the figure | ambition: 6\n   m The label is small.\n")
check("ambition under 7 is REVISE, whatever the findings say", "SENT: REVISE" in out, out)
rc, out = fast(d, "wait", "findings", 2, "--seconds", 5)
check("the builder reads the critic's own words, and what it must repair", "They lost 41 M." in out and "F2 MUST a template filled in" in out and "F1 may The label" in out, out)
rc, out = fast(d, "check", 2)
check("a check of the same picture does not cost the critic a round", "the critic has the picture" not in out, out)
rc, out = fast(d, "done", 2)
check("not done with a MUST open and no repair", rc == 1 and "findings stand" in out, out)
draw("v3" + PARTS)
rc, out = fast(d, "done", 2)
check("not done with a slide that is not the published one", rc == 1 and "changed after it was published" in out, out)
fast(d, "check", 2)
rc, out = fast(d, "wait", "still", 2, "--seconds", 5)
check("the same critic sees the repair beside its own findings", "02-r2.png" in out and "RECHECK (round 2)" in out and "F2 M a template" in out, out)
rc, out = fast(d, "verdict", 2, "--from", "-", stdin="02 | says: They lost 41 M. | eye: the figure | ambition: 8\nF1 resolved | big now\n")
check("every open finding is scored", rc == 1 and "score F2" in out, out)
rc, out = fast(d, "verdict", 2, "--from", "-", stdin="02 | says: They lost 41 M. | eye: the figure | ambition: 8\nF1 resolved | big now\nF2 resolved | drawn\nR1 02 M The label left the slide.\n")
check("what the repair broke sends it back", "SENT: REVISE" in out and F.Run(d).verdict(2, 2)["open"][0]["id"] == "F3", (out, F.Run(d).verdict(2, 2)))
draw("v4" + PARTS)
fast(d, "check", 2)
rc, out = fast(d, "verdict", 2, "--from", "-", stdin="02 | says: They lost 41 M. | eye: the figure | ambition: 8\nF3 resolved | back\n")
check("the third look settles it", "SENT: PASS. Report and stop." in out, out)
rc, out = fast(d, "done", 2)
check("done", rc == 0, out)
rc, out = fast(d, "wait", "still", 2, "--seconds", 5)
check("a critic that asks again is told to stop", "CLOSED" in out, out)

# a slide whose critic never lets go: the third round is the last
NAME, home = "04-order.html", os.path.join(d, "work", "04")
LINE = "04 | says: Order. | eye: the date | ambition: 8\n"
P4 = PARTS.replace(' data-carry="trailer"', ' data-echo="line"')
for i, tail in enumerate(("   M No date.\n", "F1 unresolved | same\n", "F1 partial | half\n"), 1):
    draw(f"w{i}" + P4)
    fast(d, "check", 4)
    out = fast(d, "verdict", 4, "--from", "-", stdin=LINE + tail)[1]
rc, said = fast(d, "wait", "findings", 4, "--seconds", 5)
check("after the last round the builder repairs once more and lets go", "Report and stop" in out and "last round" in said and fast(d, "done", 4)[0] == 0, (out, said))

# nobody criticises slide 1; slide 3 runs past the cap
NAME, home = "01-cover.html", os.path.join(d, "work", "01")
draw("c1" + P4)
fast(d, "check", 1)
was, F.NO_CRITIC_S = F.NO_CRITIC_S, 0
rc, out = fast(d, "wait", "findings", 1, "--seconds", 5)
F.NO_CRITIC_S = was
check("a slide no critic took goes on without one", "NO CRITIC" in out and fast(d, "done", 1)[0] == 0, out)
gone, F.GONE_S = F.GONE_S, -1
rc, out = fast(d, "wait", "still", 3, "--seconds", 5)
check("a critic whose builder is gone stops waiting", "CLOSED" in out, out)
u = deck("unreleased")
rc, out = fast(u, "wait", "packet", 1, "--seconds", 5)
check("a builder whose contract never comes stops waiting", "NOT RELEASED" in out, out)
F.GONE_S = gone
NAME, home = "03-alarms.html", os.path.join(d, "work", "03")
draw("a1" + PARTS)
os.makedirs(os.path.join(home, "motion"), exist_ok=True)
open(os.path.join(home, "motion", "director-03.json"), "w").write("{}")
found["slides"], cap, F.CAP_S = ["static: overflow", "motion: NO HOLD"], F.CAP_S, -1
rc, out = fast(d, "check", 3)
check("past the cap the check says what to do", rc == 1 and "--force" in out, out)
rc, out = fast(d, "check", 3, "--force")
F.CAP_S = cap
check("forced: published as it stands, with the script's motion", rc == 0 and os.path.isfile(os.path.join(d, NAME)) and not os.path.exists(os.path.join(d, "motion", "director-03.json")), out)
rc, out = fast(d, "status")
check("status: open until its builder is done, and the forced slide is named", rc == 1 and "1 slide(s) still open: 3" in out and "published past the cap" in out and "had no critic" in out, out)
check("next stays at the build while a slide is open", process.next_step(d)["step"]["id"] == "4f" and ": 3" in process.next_step(d)["step"]["note"])
fast(d, "done", 3, "--force")
rc, out = fast(d, "status")
check("status: every slide is in", rc == 0 and "every slide is in the deck" in out, out)
rc, out = fast(d, "release")
check("a contract is closed once slides are built from it", rc == 1 and "already built" in out, out)
found["slides"] = []
gates.record(d, "deck", True)
gates.record(d, "ambition", True)
r = process.next_step(d)
check("a list without a slide opens nothing", "NOTHING OPENED" in fast(d, "revise", stdin="fix it all")[1] and "no slide 9" in fast(d, "revise", stdin="## Slide 9\nx")[1])
check("after the build: brand audit and a fresh blind critic for the whole deck, no design critic, no session boundary",
      r["step"]["id"] == "5" and r["step"]["roles"] == ["brand-audit", "blind-crit"] and not r["boundary"] and "3f" in r["done"], r["step"])
check("the motion director is not sent to a slide with labels", process.director_slides(process.Deck(d)) == [])

# ── a revision round: the named slides are open again, a fresh builder each ──────────────────
step5 = process.next_step(d)["step"]
gates.record(d, "audits", True)
st = process.next_step(d)["step"]
check("next: the round's list goes to a builder per slide", st["id"] == "6" and st["roles"] == ["slide-builder"] and "fast revise" in st["note"], st)
open(os.path.join(d, "03-alarms.html"), "a").write("<!-- fixed by script after the build -->")
rc, out = fast(d, "revise", stdin="# Round 1\n\n## Slide 3\n1. restore the owner's line\n\n### Slide 1: the cover\n- the line is too thin\n")
check("opened again: only what the list names", rc == 0 and "OPEN AGAIN: 1, 3." in out, out)
check("a slide is not opened twice", "NOTHING OPENED" in fast(d, "revise", stdin="## Slide 3\nx")[1])
NAME, home = "03-alarms.html", os.path.join(d, "work", "03")
check("the builder starts from the slide as the deck has it", "fixed by script" in open(os.path.join(home, NAME)).read())
out = fast(d, "wait", "packet", 3, "--seconds", 1)[1]
check("its packet ends with its own list", "restore the owner's line" in out and "too thin" not in out and "Create nothing" in out, out[-900:])
rc, out = fast(d, "status")
check("the build is open again", rc == 1 and "still open: 1, 3" in out, out)
check("not done before the repair is in the deck", fast(d, "done", 3)[0] == 1)
draw("a2" + PARTS)
stills = sorted(os.listdir(os.path.join(d, "work", "crit")))
rc, out = fast(d, "check", 3)
row = [s for s in json.load(open(os.path.join(d, "deck-state.json")))["slides"] if s["n"] == 3][0]
check("a repair goes into the deck as revised, and to no critic", rc == 0 and "PUBLISHED" in out and row["status"] == "revised"
      and sorted(os.listdir(os.path.join(d, "work", "crit"))) == stills and "no critic" in fast(d, "wait", "findings", 3)[1], (out, row))
check("its clock starts with the repair", "clock 0:0" in out, out)
rc, out = fast(d, "done", 3)
NAME, home = "01-cover.html", os.path.join(d, "work", "01")
draw("c2" + P4)
fast(d, "check", 1), fast(d, "done", 1)
check("all repaired: every slide is in", rc == 0 and fast(d, "status")[0] == 0, fast(d, "status")[1])
check("a second round opens them again", fast(d, "revise", stdin="## Slide 3\nx")[0] == 0 and fast(d, "status")[0] == 1)
# an assembled deck: its slides link the stylesheet in the deck's vendor/, which neither a work folder nor the preview has
raw, linked = os.path.join(d, "01-cover.html"), deck_offline.LINK
was, tw = open(raw).read(), '<script src="https://cdn.tailwindcss.com/3.4.17"></script>'
open(raw, "w").write(deck_offline.to_offline("<head>" + tw + "</head>" + was))
os.makedirs(os.path.join(d, "vendor"))
open(os.path.join(d, "vendor", "tailwind.css"), "w").write("x")
check("(the slide is in its assembled form)", linked in open(raw).read() and tw not in open(raw).read())
rc, out = fast(d, "revise", stdin="## Slide 1\nx")
got = open(os.path.join(d, "work", "01", "01-cover.html")).read()
check("after assembly a repair opens the slide with its styles, and says to assemble again", rc == 0 and tw in got and linked not in got and "imprimatur assemble" in out, (out, got[:200]))
planned, real_tool = [], F.tool
F.tool = lambda verb, *argv: planned.append((verb, open(os.path.join(argv[1], "01-cover.html")).read())) or (0, "")
rc, out = fast(d, "watch")
F.tool = real_tool
check("after assembly the preview's motion is planned on slides with their styles, then made offline", rc == 0 and [v for v, _ in planned] == ["choreograph", "assemble"]
      and tw in planned[0][1] and linked not in planned[0][1], (out, [(v, h[:120]) for v, h in planned]))
F.tool = real

# ── the flow, and the models ─────────────────────────────────────────────────────────────────
n = deck("flow", runner="sequential", flow="standard")


def nxt(*argv):
    return subprocess.run([sys.executable, os.path.join(PLUGIN, "bin", "imprimatur"), "next", "--deck-dir", n, *argv], capture_output=True, text=True)


r = nxt("--set-flow", "fast")
check("no fast flow without an agent per role", r.returncode == 2 and "wait for each other" in r.stderr, r.stderr)
r = nxt("--set-runner", "subagents", "--set-flow", "fast")
check("--set-flow fast leads to the contract", r.returncode == 0 and "NEXT  3f" in r.stdout, r.stdout + r.stderr)
r = nxt("--set-flow", "standard")
check("… and back, while nothing is planned", "NEXT  3 " in r.stdout, r.stdout + r.stderr)
os.remove(os.path.join(n, "approved-story.md"))
r = nxt("--set-flow", "fast")
check("the approval needs its file", "NEXT  2 " in r.stdout and "approved-story.md" in r.stdout, r.stdout)
check("a deck already planned keeps its flow", subprocess.run([sys.executable, os.path.join(PLUGIN, "bin", "imprimatur"), "next", "--deck-dir", d, "--set-flow", "standard"],
                                                              capture_output=True, text=True).returncode == 2)
m = deck("models", models="mix")
fast(m, "release")
dk, st = process.Deck(m), {"id": "4f", "roles": ["slide-builder", "slide-crit"], "note": None}
tiers.for_step(dk, st, {"agent": "x", "tiers": {"light": "small", "middle": "mid", "top": "big"}}, chunks=[[1], [2], [3], [4]])
got = [(x["role"], x["slides"], x["model"]) for x in st.get("models", [])]
check("with the model mix a builder gets its slide's model, the critics the critics'",
      [g[1] for g in got if g[0] == "slide-builder"] == [[1], [2], [3], [4]] and ("slide-crit", [1, 2, 3, 4], "big") in got, got)

# ── the real checks answer the way this reads them ───────────────────────────────────────────
if "--no-browser" not in sys.argv:
    b = deck("real", motion=False)
    json.dump(json.load(open(os.path.join(still, "contract.json"))), open(os.path.join(b, "contract.json"), "w"))
    fast(b, "release")
    subprocess.run([sys.executable, os.path.join(HERE, "new_slide.py"), "--deck-dir", os.path.join(b, "work", "01"), "--template", "01-cover", "--n", "01", "--slug", "cover"],
                   capture_output=True, text=True)
    t = time.time()
    rc, out = fast(b, "check", 1)
    check("one real check of one slide: a verdict, a picture, no error", "NOT CHECKED" not in out and "not checked:" not in out and "01-cover-still.png" in out and rc in (0, 1), out)
    print(f"      ({time.time() - t:.1f} s)")

print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)
