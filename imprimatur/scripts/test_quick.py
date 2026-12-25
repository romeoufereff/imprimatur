#!/usr/bin/env python3
"""The cheap way to draw a deck (quick/contract.py, marks.py, draw.py, critic.py, daily.py), its one-call runner, and the
per-agent price list (telemetry/agent_cost.py).  No browser, no model: a stand-in runner answers.
Usage:  python3 scripts/test_quick.py"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(HERE, "quick"), os.path.join(HERE, "telemetry"), HERE]
import agent_cost  # noqa: E402
import contract  # noqa: E402
import critic  # noqa: E402
import daily  # noqa: E402
import draw  # noqa: E402
import marks  # noqa: E402

results = []
MODEL = max(agent_cost.load_prices().items(), key=lambda kv: kv[1]["tiers"][0]["output"])[0]        # the dearest on the price list
PARTS = "".join(f'<div data-part="p{i}" data-beat="{i}">x</div>' for i in (1, 2, 3))
SLIDE = ('<html><head><title>t</title></head><body>\n<div id="slide" class="ground">\n  <p>sample</p>\n'
         '  <!-- ── END BODY ── -->\n  <div><span id="page-number">4</span></div>\n</div></body></html>')


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-300:]}"))


def put(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(value if isinstance(value, str) else json.dumps(value))


def get(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def replies():
    check("reply: the fenced block is taken, words around it are not",
          draw.html_of("Here it is.\n```html\n<p>a</p>\n```\nDone.") == "<p>a</p>")
    check("reply: bare HTML is taken, prose is not", draw.html_of("<p>a</p>") == "<p>a</p>" and draw.html_of("I cannot draw this") is None)
    before, body, after = draw.split_slide(SLIDE)
    check("slide: only the body is replaced, footer and page number stay",
          "sample" in body and before.endswith('class="ground">') and "page-number" in after and before + body + after == SLIDE)
    try:
        draw.split_slide("<p>no slide</p>")
        check("slide: a file without a root is refused", False)
    except ValueError:
        check("slide: a file without a root is refused", True)
    bad = {"script": '<script src="x"></script>', "frame": '<div id="slide"></div>', "handler": '<p onclick="x()">a</p>',
           "page number": '<span id="page-number">9</span>', "unbalanced": "<div><div></div>"}
    check("reply: scripts, handlers, the frame's own elements and open tags are refused",
          all(draw.refuse(b) for b in bad.values()), {k: draw.refuse(b) for k, b in bad.items()})
    check("reply: a plain drawing is accepted", draw.refuse(PARTS + '<svg><path d="M0 0H9"/></svg>') is None)
    check("labels: a good body has nothing missing", draw.marks_missing(PARTS, {"carry": None}) == [])
    check("labels: too few, doubled, and a shared element missing or invented are named",
          len(draw.marks_missing('<i data-part="a"></i><i data-part="a"></i>', {"carry": "box"})) == 3
          and draw.marks_missing(PARTS + '<i data-echo="z"></i>', {}) == ["data-echo is not in the entry: remove it"])
    said = '<h1>We wrote off <span>6.1&nbsp;%</span> of it</h1>'
    check("labels: the approved title stands word for word, whatever tags split it", draw.marks_missing(PARTS + said, {}, "We wrote off 6.1 % of it") == []
          and "stands word for word" in draw.marks_missing(PARTS + said, {}, "We lost 6.1 % of it")[0])
    many = draw.short(["same"] * 5 + [f"finding {i}" for i in range(20)])
    check("repair: findings are given once each and their number is capped", len(many) == 13 and many[0] == "same" and "9 more" in many[-1], many[-1])


STUB = """import json,sys,os
req=json.load(sys.stdin); d=os.environ['STUB_DIR']; n=len(os.listdir(d))
open(os.path.join(d,'%03d.json'%n),'w').write(json.dumps(req))
said=json.load(open(os.environ['STUB_SAYS']))
print(json.dumps({'ok':True,'text':said[min(n,len(said)-1)],'model':'m','seconds':0.1,'usage':{'input':1,'cache_write_5m':2,'cache_write_1h':0,'cache_read':3,'output':4}}))
"""


class Stub:
    """A runner that answers from a list and keeps every request."""
    def __init__(self, tmp, says):
        self.dir = tempfile.mkdtemp(dir=tmp)
        put(os.path.join(self.dir, "stub.py"), STUB)
        put(os.path.join(self.dir, "says.json"), says)
        os.makedirs(os.path.join(self.dir, "req"))
        os.environ.update(STUB_DIR=os.path.join(self.dir, "req"), STUB_SAYS=os.path.join(self.dir, "says.json"),
                          IMPRIMATUR_ONE_CALL=os.path.join(self.dir, "stub.py"))

    def requests(self):
        d = os.path.join(self.dir, "req")
        return [json.loads(get(os.path.join(d, f))) for f in sorted(os.listdir(d))]


def new_deck(tmp):
    d = tempfile.mkdtemp(dir=tmp)
    put(os.path.join(d, "pack", "design-system.json"), {"canvas": {"width": 1280, "height": 720}, "typography": {"minFontSizePx": 12}})
    put(os.path.join(d, "deck-state.json"), {"design_system": os.path.join(d, "pack")})
    return d


def drawing(tmp):
    slide = {"n": 4, "slug": "dock", "template": "t", "entry": "ENTRY FOUR", "marks": {}}

    def run(says, checks, critic_lines=None, repairs=1):
        stub, d = Stub(tmp, says), new_deck(tmp)
        deck = draw.Deck(d, "SHARED TEXT", draw.find_runner(), "m", None)
        s = dict(slide)
        def prepare(x):                                   # stands in for new_slide.py
            put(deck.file(x), SLIDE)
            x["_template_body"] = "<p>sample</p>"
        deck.prepare = prepare
        left = list(checks)
        deck.check = lambda x: left.pop(0)
        if critic_lines:
            prepare(s)
        return draw.one_slide(deck, s, repairs, critic_lines), stub.requests(), deck, s

    good = "```html\n" + PARTS + "\n```"
    r, req, deck, s = run([good], [([], [])])
    check("draw: one call for a slide that is clean, the drawing is in the file and the frame is kept",
          r["state"] == "clean" and len(req) == 1 and 'data-part="p1"' in get(deck.file(s)) and "sample" not in get(deck.file(s))
          and "page-number" in get(deck.file(s)), r)
    check("draw: the shared text is the system prompt, the slide's entry is not in it",
          "SHARED TEXT" in req[0]["system"] and "1280 × 720" in req[0]["system"] and "{" not in req[0]["system"] and "ENTRY FOUR" in req[0]["text"] and "ENTRY FOUR" not in req[0]["system"])
    r, req, _, _ = run([good], [(["contrast: 2:1"], []), ([], [])])
    check("draw: a finding goes back once, with the body as it stands",
          r["state"] == "clean" and len(req) == 2 and "contrast: 2:1" in req[1]["text"] and 'data-part="p1"' in req[1]["text"], r)
    r, req, _, _ = run([good], [(["a"], []), (["a"], [])])
    check("draw: what is left after the last repair is reported, not hidden", r["state"] == "findings" and r["left"] == ["a"] and len(req) == 2, r)
    r, req, _, _ = run([good], [([], ["measure did not run"])])
    check("draw: a check that did not run is never clean, and no call is spent on it",
          r["state"] == "findings" and "measure did not run" in r["left"] and len(req) == 1, r)
    r, req, _, _ = run(["sorry, no", good], [([], [])])
    check("draw: an unusable reply is asked for once more, with the reason",
          r["state"] == "clean" and len(req) == 2 and "could not be used" in req[1]["text"], r)
    r, req, _, _ = run(["sorry, no"], [([], [])])
    check("draw: two unusable replies fail the slide", r["state"] == "failed" and len(req) == 2, r)
    r, req, _, _ = run([good], [([], [])], critic_lines=["must change: draw it larger"])
    check("repair: the critic's lines and the present body go in, the slide is not made anew",
          r["state"] == "clean" and len(req) == 1 and "draw it larger" in req[0]["text"] and "sample" in req[0]["text"], r)


def checking(tmp):
    """draw.check with two stand-in scripts: the slide gate and `measure`."""
    d, s = new_deck(tmp), {"n": 4, "slug": "dock", "marks": {}}
    fake, keep = tempfile.mkdtemp(dir=tmp), draw.SCRIPTS
    deck = draw.Deck(d, "x", None, "m", None)
    put(deck.file(s), SLIDE.replace("<p>sample</p>", PARTS))
    import types
    asked, was = [], {k: sys.modules.get(k) for k in ("fast_deck", "fast_contract")}
    put(os.path.join(d, "contract.json"), {"slides": [{"n": 4, "title": "T"}]})
    sys.modules["fast_contract"] = types.SimpleNamespace(story_blocks=lambda deck: {4: "the approved lines"})
    sys.modules["fast_deck"] = types.SimpleNamespace(marks=lambda *a: asked.append(a) or ["theirs"])
    got = draw.label_findings(d, "<p>", s)
    check("check: with a contract the fast flow's own rule judges words and labels", got == ["theirs"] and asked == [("<p>", {"n": 4, "title": "T"}, False, "the approved lines")], asked)
    os.remove(os.path.join(d, "contract.json"))
    check("check: without one, the row of slides.json", "fewer than 3" in draw.label_findings(d, "<p>", s)[0])
    for k, v in was.items():
        sys.modules.pop(k) if v is None else sys.modules.update({k: v})
    def says(*found):
        return f"print({json.dumps({'slides': {'04-dock.html': list(found)}, 'errors': [], 'notes': []})!r})"
    def run(gate, measure):
        put(os.path.join(fake, "gates.py"), gate)
        put(os.path.join(fake, "measure.py"), measure)
        return deck.check(s)
    draw.SCRIPTS = fake
    try:
        check("check: both pass, nothing is found", run("print('PASS')", says()) == ([], []))
        found, errors = run("print('off-pack colour'); raise SystemExit(1)", says("overlap"))
        check("check: the slide gate's lines count like the measured ones", found == ["check slide: off-pack colour", "overlap"] and not errors, found)
        check("check: a gate that fails without a word is still a finding", run("raise SystemExit(2)", says())[0] == ["check slide: exit 2 without a word"])
        check("check: no report from measure is an error, not a pass", run("print('PASS')", "print('crashed')")[1] != [])
    finally:
        draw.SCRIPTS = keep


REPORT = """01 | says: A costs less. | eye: the bar | ambition: 8
02 | says: Loss is at the dock. | eye: the title | ambition: 7
   M the bar has no label (what it breaks)
03 | says: Nothing. | eye: the logo | ambition: 6
04 | recapture | blank
VERDICT: revise"""


def criticism(tmp):
    stub, d = Stub(tmp, [REPORT]), new_deck(tmp)
    slides = [{"n": n, "slug": "s"} for n in (1, 2, 3, 4, 5)]
    put(os.path.join(d, "slides.json"), slides)
    for n in (1, 2, 3, 4):
        put(os.path.join(d, "work", f"{n:02d}", "look", f"{n:02d}-s-still.png"), "png")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = critic.main(["--deck-dir", d, "--slides", os.path.join(d, "slides.json"), "--model", "m"])
    word = {n: get(os.path.join(d, "crit", "r1", f"findings-{n:02d}.md")).split("\n")[0] for n in (1, 2, 3, 4, 5)}
    check("critic: a major finding or an ambition under 7 goes back, the rest passes",
          (word[1], word[2], word[3]) == ("PASS", "REVISE", "REVISE"), word)
    check("critic: a slide it could not see or that has no still is not a pass", word[4] == word[5] == "RECAPTURE" and rc == 2, (rc, word))
    req = stub.requests()
    check("critic: one call for all stills, the role's brief unchanged",
          len(req) == 1 and len(req[0]["images"]) == 4 and req[0]["system"].startswith(get(os.path.join(PLUGIN, "roles", "blind-crit.md"))))
    folder = os.path.join(d, "crit", "r1")
    check("critic → draw: only slides sent back are repaired",
          [n for n in word if draw.critic_findings(folder, n)] == [2, 3] and draw.critic_findings(folder, 99) is None)


CONTRACT = {"motif": "main: a line", "parts": "lines draw", "system": "SYSTEM", "counts": {"two risks": ["a", "b"], "three things": "not named in the sources"},
            "slides": [{"n": 1, "slug": "cover", "template": "t", "scene": "agent", "title": "One", "concept": "A line. Then more.", "echo": {"id": "main", "box": [1, 2, 3, 4]}},
                       {"n": 2, "slug": "b", "template": "t", "scene": "script", "title": "Two", "concept": "A bar of 5.5 cm. More.", "carry": {"id": "bar", "from": None, "to": 3, "box": [5, 6, 7, 8]}},
                       {"n": 3, "slug": "c", "template": "t", "scene": "script", "title": "Three", "concept": "The bar again.",
                        "carry": {"id": "bar", "from": 2, "to": None, "box": [5, 6, 7, 8]}, "echo": {"id": "main", "box": [1, 2, 3, 4]}}]}


def contracts(tmp):
    text = contract.shared(CONTRACT, "PACK", "LABELS")
    check("contract: the shared text holds the system, the counts that have names, a line per slide and the pack",
          all(x in text for x in ("SYSTEM", "two risks: a, b", "- 2: Two — A bar of 5.5 cm.", "PACK", "LABELS")) and "three things" not in text, text)
    by = {s["n"]: s for s in CONTRACT["slides"]}
    one, two = contract.entry(by[1], by, 3), contract.entry(by[2], by, 3)
    check("contract: an entry brings the slide it shares an element with, and no other",
          "### Slide 3 shares your echo" in one and "[1, 2, 3, 4]" in one and "### Slide 3 shares your carry" in two and "### Slide 1" not in two)
    new = contract.patched(CONTRACT, {"system": "S2", "slides": [{"n": 2, "title": "Zwei"}]})
    check("contract: a repair changes what it names and keeps the rest", new["system"] == "S2" and new["motif"] == CONTRACT["motif"]
          and [s["title"] for s in new["slides"]] == ["One", "Zwei", "Three"] and new["slides"][1]["slug"] == "b")
    check("contract: the JSON of a reply, fenced or bare; broken JSON is no contract",
          contract.json_of('```json\n{"a": 1}\n```') == {"a": 1} and contract.json_of('{"a": ') is None and contract.json_of("no") is None)

    class Rules:                                          # stands in for the fast flow's fast_contract.py
        SOURCES = ("deck-brief.md",)
        problems = staticmethod(lambda d, deck, stems: [] if d["system"] == "S2" else ["slide 2: too long"])
        questions = staticmethod(lambda d: ["who?"])
    stub, d = Stub(tmp, [json.dumps(CONTRACT), json.dumps({"system": "S2", "slides": [{"n": 2, "title": "Zwei"}]})]), new_deck(tmp)
    put(os.path.join(d, "deck-brief.md"), "THE BRIEF")
    put(os.path.join(d, "role.md"), "ROLE")
    keep = contract.fast_contract, contract.ROLE, contract.tool, contract.SCRIPTS
    contract.fast_contract, contract.ROLE, contract.tool = (lambda: Rules), os.path.join(d, "role.md"), (lambda *a: "PACK")
    contract.SCRIPTS = os.path.join(d, "engine")           # a release that refuses a slide titled Zwei
    put(os.path.join(contract.SCRIPTS, "fast_deck.py"), "import json, sys\nd = json.load(open(sys.argv[2] + '/contract.json'))\n"
        "if any(s['title'] == 'Drei' for s in d['slides']):\n    print('NOT RELEASED\\n- check plan: FAIL four dense slides\\n- the owner can waive this'); sys.exit(1)\n")
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            rc = contract.author(d, "m", None, 2)
            made, req = json.loads(get(os.path.join(d, "contract.json"))), stub.requests()
            again = contract.author(d, "m", None, 2), len(stub.requests())
            put(os.path.join(d, "contract.json"), {**made, "slides": [dict(s, title="Drei") if s["n"] == 2 else s for s in made["slides"]]})
            stub = Stub(tmp, [json.dumps({"slides": [{"n": 2, "title": "Vier"}]})])
            mended, last = contract.author(d, "m", None, 2), stub.requests()
    finally:
        contract.fast_contract, contract.ROLE, contract.tool, contract.SCRIPTS = keep
    check("contract: one that holds is judged and not paid for again", again == (0, 2), again)
    check("contract: what the plan gate refuses goes back to the author too, the owner's waiver does not",
          mended == 0 and len(last) == 1 and "four dense slides" in last[0]["text"] and "can waive" not in last[0]["text"], (mended, len(last)))
    check("contract: what does not hold goes back once, the answer is laid over it, no slide asks for a scene agent",
          rc == 0 and len(req) == 2 and "too long" in req[1]["text"] and made["slides"][1]["title"] == "Zwei"
          and {s["scene"] for s in made["slides"]} == {"script"}, (rc, len(req)))
    check("contract: the brief is in the message, the author's role is the system text, open questions are printed",
          "THE BRIEF" in req[0]["text"] and req[0]["system"].startswith("ROLE") and "ASK THE OWNER  who?" in out.getvalue())


MARK = '```svg name="van" box="0 0 40 20" use="wheels at y 20"\n<g><path d="M0 0H40V20H0Z"/></g>\n```'


def recurring(tmp):
    good, bad = marks.parse(MARK)
    folder = tempfile.mkdtemp(dir=tmp)
    put(os.path.join(folder, "adapter.json"), {"tiers": {"top": "strong", "light": "weak"}})
    check("model: with none named, the strongest of the runner's adapter", draw.top_model(os.path.join(folder, "one_call.py")) == "strong")
    try:
        draw.top_model(os.path.join(folder, "nowhere", "one_call.py"))
        check("model: an adapter that names none is said, not guessed", False)
    except SystemExit as e:
        check("model: an adapter that names none is said, not guessed", "--model" in str(e))
    check("marks: name, box, use and drawing of a block", not bad and good == [{"name": "van", "box": "0 0 40 20", "use": "wheels at y 20",
                                                                             "svg": '<g><path d="M0 0H40V20H0Z"/></g>'}], bad)
    check("marks: `none` is an answer, prose is not", marks.parse("none") == ([], []) and marks.parse("I would rather not")[1])
    wrong = [MARK.replace("<path", "<text"), MARK.replace("<path", '<path onclick="x"'), MARK.replace("<path", '<path style="x"'),
             MARK.replace("0 0 40 20", "0 0 40"), MARK.replace("</g>", ""), "\n".join([MARK] * 5)]
    check("marks: text, handlers, styles, a broken box, an open group and too many are refused", all(marks.parse(w)[1] for w in wrong),
          [marks.parse(w)[1] for w in wrong])
    once = marks.put("# deck\n", good)
    check("marks: the section is added once and replaced after that", marks.put(once, good) == once and once.count(marks.HEAD) == 1
          and marks.put(once, []) == "# deck\n")
    stub, d, sheets = Stub(tmp, [MARK, MARK.replace("H40V20", "H40V19")]), new_deck(tmp), []
    put(os.path.join(d, "shared.md"), "# deck\n")
    put(os.path.join(d, "slides.json"), [{"n": 1, "entry": "ENTRY"}])
    keep, marks.sheet = marks.sheet, lambda m, path: (sheets.append(m), put(path, "png"))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = marks.main(["--deck-dir", d, "--shared", os.path.join(d, "shared.md"), "--slides", os.path.join(d, "slides.json"), "--model", "m"])
    finally:
        marks.sheet = keep
    req = stub.requests()
    check("marks: drawn, looked at once, and the corrected drawing goes into the shared text",
          rc == 0 and len(req) == 2 and not req[0]["images"] and len(req[1]["images"]) == 1 and "V19" in get(os.path.join(d, "shared.md")), (rc, len(req)))


def whole(tmp):
    """daily.py with every script replaced by a note of its name and arguments."""
    def run(state, critic_says, looks=2, checks=0, harness=(), words=({"1": "PASS", "2": "PASS"},), **more):
        d, calls = new_deck(tmp), []
        put(os.path.join(d, "deck-state.json"), {"design_system": os.path.join(d, "pack"), **state})
        put(os.path.join(d, "contract.json"), {"slides": [{"n": n, "eye": "a → b", "title": "T"} for n in (1, 2)], **more})
        put(os.path.join(d, "slides.json"), [{"n": n, "slug": "s", "template": "t", "entry": "e"} for n in (1, 2)])
        put(os.path.join(d, "shared.md"), "# deck\n")
        put(os.path.join(d, "work", "01", "look", "01-s-still.png"), "png")
        for n in (1, 2):
            put(os.path.join(d, "work", f"0{n}", f"0{n}-s.html"), SLIDE)
            draw.log(d, ev="check", n=n, clean=True, found=[], errors=[])
        for w in words:
            draw.log(d, ev="verdict", round=1, words=w, ambition={})
        draw.log(d, ev="call", what="draw", model=MODEL, usage={"input": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "output": 100000})
        says, sheets = list(critic_says), list(harness)

        class Dry(daily.Daily):
            def sh(self, *argv, ok=(0,)):
                name = os.path.basename(argv[0])
                calls.append((name, list(map(str, argv[1:]))))
                if name == "motion_harness.py" and sheets and "--cuts" not in argv:
                    return sheets.pop(0)
                if name == "fast_deck.py":
                    return 0, "THE CONTRACT HOLDS\nSPOKEN, NOT SHOWN  slide 2: said by the presenter"
                return says.pop(0) if name == "critic.py" else (checks if name == "gates.py" else 0, "said")
        a = daily.argparse.Namespace(deck_dir=d, model="m", effort=None, looks=looks, jobs=4, until=None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = Dry(a).run()
        flows.append(json.loads(get(os.path.join(d, "deck-state.json")))["flow"])
        return rc, calls, out.getvalue()
    flows = []
    moving = {"motion": {"enabled": True}}
    rc, calls, out = run(moving, [(1, "01 PASS\n02 REVISE · ambition 6"), (0, "02 PASS")])
    names = [c[0] for c in calls]
    draws = [c[1] for c in calls if c[0] == "draw.py"]
    check("daily: the contract is judged, released and split, in this order; a drawn slide is not drawn again",
          rc == 0 and names[:3] == ["contract.py", "fast_deck.py", "contract.py"] and (calls[0][1][0], calls[2][1][0]) == ("author", "split") and draws[0][draws[0].index("--only") + 1:][:2] == ["2", "--deck-dir"], calls)
    check("daily: the deck says which flow made it, so the pipeline does not ask for its slides again", flows == ["daily"], flows)
    looks = [c[1] for c in calls if c[0] == "critic.py"]
    check("daily: the second look is only at what the first sent back", len(looks) == 2 and "--only" not in looks[0]
          and looks[1][looks[1].index("--only") + 1:][:2] == ["2", "--deck-dir"] and any("--findings" in d for d in draws), looks)
    check("daily: motion, assembly, QA and both harness runs close it, and the cost is printed",
          names[-7:-2] == ["choreograph.py", "assemble_deck.py", "gates.py", "motion_harness.py", "motion_harness.py"] and f"COST  ${agent_cost.load_prices()[MODEL]['tiers'][0]['output'] / 10:.2f}" in out, out)
    check("daily: the deck check (QA and ambition, recorded) gets --deck-dir, the harness its folder as an argument",
          all(("--deck-dir" in c[1]) == (c[0] == "gates.py") for c in calls[-5:-2]) and calls[-5][1][0] == "deck", calls[-5:-2])
    approved = lambda cs: [c[1][c[1].index("--n") + 1] for c in cs if c[0] == "log_slide.py" and c[1][-1] == "approved"]
    check("daily: a slide the critic passed and every check finds clean is approved", approved(calls) == ["1", "2"], approved(calls))
    rc, calls, out = run(moving, [(1, "01 PASS\n02 REVISE"), (0, "02 PASS")], words=[{"1": "PASS", "2": "REVISE"}])
    check("daily: a slide without the critic's PASS waits for the owner", approved(calls) == ["1"], approved(calls))
    for cast, want in (({"van": [1, 2]}, [["--names", "van"]]), ({}, [])):
        got = [c[1][c[1].index("--names"):][:2] for c in run(moving, [(0, "")], cast=cast)[1] if c[0] == "marks.py"]
        check(f"daily: the contract's cast {cast} decides what is drawn once", got == want, got)
    fade = "== 02-s.html  2.4 s · 1 finding(s)\n   GROUP FADE             t=0.35      van  — as one piece\n   sheet → x.png\n== 01-s.html  2 s · 0 finding(s)\n"
    late = fade.replace("GROUP FADE", "LANDS AT THE END")
    check("daily: approved words that no slide shows are named to the owner", "SPOKEN, NOT SHOWN  slide 2" in run(moving, [(0, "")])[2])
    check("daily: the harness's findings by slide", daily.by_slide(fade) == {2: ["GROUP FADE  t=0.35  van  — as one piece"]}, daily.by_slide(fade))
    rc, calls, out = run(moving, [(0, "01 PASS")], harness=[(1, fade), (0, "")])
    sent = [c for c in calls if c[0] == "draw.py" and "--findings" in c[1]]
    check("daily: what only the deck shows is repaired once, the deck built and checked again",
          rc == 0 and len(sent) == 1 and [c[0] for c in calls].count("assemble_deck.py") == 2 and [c[0] for c in calls].count("gates.py") == 2 and approved(calls) == ["1"] and "LOOK YOURSELF AT  02" in out, out)
    rc, calls, out = run(moving, [(0, "01 PASS")], harness=[(1, fade), (1, late)])
    check("daily: one round only, and what is left is named with its slide",
          rc == 1 and [c[0] for c in calls].count("assemble_deck.py") == 2 and "02-s.html" in out and "LANDS AT THE END" in out and "GROUP FADE" not in out.split("LEFT")[1] and approved(calls) == ["1"], out)
    d = new_deck(tmp)
    draw.log(d, ev="check", n=2, clean=False, found=["motion: GROUP FADE at 0.35 · van"], errors=[])
    put(os.path.join(d, "deck-state.json"), {"design_system": os.path.join(d, "pack")})
    check("daily: a finding the slide shows alone too had its repair already",
          daily.Daily(daily.argparse.Namespace(deck_dir=d)).mend(daily.by_slide(fade)) is False)
    rc, calls, out = run({}, [(0, "01 PASS")], checks=1)
    check("daily: a failed deck check is listed and the run is not clean; a deck without motion gets no motion steps",
          rc == 1 and "LEFT" in out and "gates.py" in out and not approved(calls) and not any("motion" in c[0] or c[0] == "choreograph.py" for c in calls), out)


def runner():
    path = os.path.join(PLUGIN, "adapters", "claude", "one_call.py")
    spec = importlib.util.spec_from_file_location("one_call", path)
    one = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(one)
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 30, "cache_read_input_tokens": 5, "output_tokens": 7,
             "cache_creation": {"ephemeral_1h_input_tokens": 10}}
    lines = "\n".join(map(json.dumps, [{"type": "system"}, {"type": "assistant", "message": {"model": "m-1", "content": [{"type": "text", "text": "hi"}]}},
                                       {"type": "result", "subtype": "success", "is_error": False, "result": "hi", "usage": usage}]))
    r = one.read_stream(lines)
    check("runner: the reply, the model that ran and the tokens by kind", r["ok"] and r["text"] == "hi" and r["model"] == "m-1"
          and r["usage"] == {"input": 2, "cache_write_1h": 10, "cache_write_5m": 20, "cache_read": 5, "output": 7}, r)
    bad = one.read_stream(json.dumps({"type": "result", "subtype": "error", "is_error": True, "result": "limit reached"}))
    check("runner: an error or an empty stream is not an answer", not bad["ok"] and "limit" in bad["error"] and not one.read_stream("")["ok"])
    cmd = one.command("m", None, "/s")
    check("runner: no tools, no settings, no servers, no skills", cmd[cmd.index("--tools") + 1] == "" and cmd[cmd.index("--setting-sources") + 1] == ""
          and "--strict-mcp-config" in cmd and "--disable-slash-commands" in cmd and "--effort" not in cmd)


def turn(mid, minute, read, write, out, model=MODEL, content=()):
    return {"type": "assistant", "timestamp": f"2026-12-24T10:{minute:02d}:00Z",
            "message": {"id": mid, "model": model, "content": list(content), "usage": {
                "input_tokens": 0, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "output_tokens": out}}}


def prices(tmp):
    models = agent_cost.load_prices()
    p = os.path.join(tmp, "agents", "agent-a.jsonl")
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 1920, 1080)).decode()
    rows = [turn("a", 0, 0, 1000, 10), turn("a", 0, 0, 1000, 50),           # one request, logged twice
            turn("b", 1, 1000, 200, 10, content=[{"type": "tool_use", "id": "t", "name": "Look", "input": {}}]),
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": [
                {"type": "text", "text": "12345"}, {"type": "image", "source": {"data": png}}]}]}},
            turn("c", 20, 0, 1500, 10)]                                      # the cache died meanwhile
    put(p, "\n".join(map(json.dumps, rows)))
    put(p[:-6] + ".meta.json", {"agentType": "r", "description": "Build slide 04"})
    a = agent_cost.agent_row(p, models)
    check("cost: writes are split into start, growth and rewriting", a["tokens"] == {
        "start": 1000, "growth": 500, "rewrite": 1200, "read": 1000, "input": 0, "output": 70}, a["tokens"])
    check("cost: a request logged twice counts once", a["turns"] == 3)
    whole = agent_cost.price([{"model": MODEL, "input": 0, "cache_write_5m": 2700, "cache_write_1h": 0, "cache_read": 1000, "output": 70}], models)[0]
    check("cost: the kinds add up to the price list's total", abs(a["total_usd"] - whole) < 2e-4, (a["total_usd"], whole))
    check("cost: pictures by the documented rule, output by tool", a["pictures"] == 1 and a["picture_tokens"] == 69 * 39 and a["result_chars"] == {"Look": 5}, a)
    check("cost: large pictures are capped", agent_cost.picture_tokens(3840, 2160) <= 4784 and agent_cost.picture_tokens(200, 200) == 64)
    cut = agent_cost.agent_row(p, models, since=agent_cost.when("2026-12-24T10:10:00Z"))
    check("cost: a window keeps the split of the whole record", cut["turns"] == 1 and cut["tokens"]["rewrite"] == 1200, cut["tokens"])
    put(p, json.dumps(turn("a", 0, 0, 10, 1, model="unheard-of")))
    check("cost: a model without a price is named, not counted as free",
          "unheard-of" in agent_cost.table([agent_cost.agent_row(p, models)], agent_cost.total([agent_cost.agent_row(p, models)])))


def main():
    keep = {k: os.environ.get(k) for k in ("IMPRIMATUR_ONE_CALL", "STUB_DIR", "STUB_SAYS")}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            replies()
            drawing(tmp)
            checking(tmp)
            criticism(tmp)
            contracts(tmp)
            recurring(tmp)
            whole(tmp)
            runner()
            prices(tmp)
    finally:
        for k, v in keep.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
