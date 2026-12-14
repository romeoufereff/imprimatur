#!/usr/bin/env python3
"""Tests for the copy lint (check_copy.py), the line-break / type-ramp check
(check_text_layout.py) and waivers on record (waivers.py) — and their wiring into qa.py.

  python3 scripts/test_text_checks.py              # everything (browser parts included)
  python3 scripts/test_text_checks.py --no-browser # the pure parts only

Prints one PASS/FAIL line per case and exits non-zero on any failure. The browser part renders
a seeded slide (a straggler, a one-word heading tail, a flat ramp) and its fixed twin, and runs
qa.py on a scratch deck built from the active pack's own content template, with and without a
waiver — so it holds on any shipped pack.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_copy  # noqa: E402
import check_text_layout as ctl  # noqa: E402
import waivers  # noqa: E402
from ds_config import load  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[:400]}"))


class FakeDS:
    """Just enough of ds_config.DesignSystem for the pure parts."""
    def __init__(self, data=None, name="Test Pack", id_="test"):
        self.data, self.name, self.id, self.root = data or {}, name, id_, "/nonexistent-pack"

    def get(self, dotted, default=None):
        node = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node


def slide(body):
    return f"<html><head><title>t</title><style>.x{{color:red}}</style></head><body><div id='slide'>{body}</div></body></html>"


def lint_html(html, ds=None, template_mode=False):
    return check_copy.lint_slide("01-x.html", check_copy.read_blocks(html), check_copy.Config(ds), template_mode)


def ids(found):
    return sorted((f["check"], f["severity"]) for f in found)


# ── copy lint: per slide ─────────────────────────────────────────────────────

def test_copy_slide():
    f = lint_html(slide("<h1>We leverage the platform</h1><p>Lorem ipsum dolor</p><p>Go-live TBD</p>"
                        "<p>Owner: Jane Doe</p>"))
    check("copy: banned, placeholder, tbd and stock name each found once",
          ids(f) == [("copy.banned", "FAIL"), ("copy.placeholder", "FAIL"), ("copy.stock-name", "FAIL"),
                     ("copy.tbd", "WARN")], ids(f))
    f = lint_html(slide("<p class='sr-only'>synergy</p><span aria-hidden='true'>synergy</span>"
                        "<div hidden>synergy</div><script>var a='synergy'</script><p>Plain words.</p>"))
    check("copy: hidden, aria-hidden, sr-only and script text is not copy", not f, ids(f))
    f = lint_html(slide("<svg><text x='1' y='2'>TODO label</text></svg>"))
    check("copy: SVG labels are copy", ids(f) == [("copy.placeholder", "FAIL")], ids(f))
    notes = ("<p>Plain words.</p><aside class='notes' style='display:none'><p>Lorem ipsum, "
             "then the pilot figure.</p></aside>")
    f = lint_html(slide(notes))
    check("copy: a placeholder in speaker notes still FAILs, labelled as notes",
          ids(f) == [("copy.placeholder", "FAIL")] and f[0]["text"].startswith("speaker notes:")
          and f[0].get("notes") is True, [(x["check"], x["text"][:40]) for x in f])
    blocks = check_copy.read_blocks(slide("<h2>A title</h2>" + notes))
    check("copy: notes are their own block (notes=True), the slide's blocks are not",
          [(b["text"][:7], b["notes"]) for b in blocks] == [("A title", False), ("Plain w", False), ("Lorem i", True)],
          [(b["text"][:7], b["notes"]) for b in blocks])
    f = lint_html(slide("<p>a todo list and a seamless-looking join</p>"))
    check("copy: lower-case 'todo' and a hyphen-joined look-alike are not hits", not f, ids(f))
    ds = FakeDS({"copy": {"banned": {"add": ["omnichannel"], "allow": ["leverage"]}}})
    f = lint_html(slide("<p>We leverage an omnichannel plan.</p>"), ds)
    check("copy: pack copy.banned.add / allow extend and trim the list",
          [x["match"] for x in f] == ["omnichannel"], [x.get("match") for x in f])
    f = lint_html(slide("<p>Acme platform, Contoso pilot</p>"), FakeDS(name="ACME Design System", id_="acme"))
    check("copy: the pack's own name is not a stock name (a pack called ACME writes Acme)",
          [x["text"].split(" in:")[0] for x in f] == ['stock name "Contoso"'], [x["text"] for x in f])
    f = lint_html(slide("<p>Lorem ipsum and synergy, John Doe</p>"), template_mode=True)
    check("copy: template mode skips placeholders and stock names; a banned phrase is a WARN",
          ids(f) == [("copy.banned", "WARN")], ids(f))


# ── copy lint: per deck ──────────────────────────────────────────────────────

def deck(*texts, heading=False):
    return {f"{i + 1:02d}-s.html": [{"text": t, "heading": heading}] for i, t in enumerate(texts)}


def test_copy_deck():
    cfg = check_copy.Config(None)
    frames = ["Outcomes, not outputs.", "Not a platform. A practice.", "It is not just a tool, but a habit.",
              "Speed, not ceremony.", "Owners, not committees."]
    f = check_copy.lint_deck(deck(*frames[:2]), cfg)
    check("copy deck: 2 contrast frames = within budget 2, no finding", not f, ids(f))
    with_notes = deck(*frames[:2])
    for name, extra in zip(with_notes, frames[2:]):
        with_notes[name].append({"text": extra + " " + extra, "heading": False, "notes": True})
    f = check_copy.lint_deck(with_notes, cfg)
    check("copy deck: contrast frames inside speaker notes count toward no budget", not f, ids(f))
    rep = {"01-s.html": [{"text": "The pilot cut refresh latency from fourteen hours to twenty minutes.",
                          "heading": False}],
           "02-s.html": [{"text": "The pilot cut refresh latency from fourteen hours to twenty minutes.",
                          "heading": False, "notes": True}]}
    f = check_copy.lint_deck(rep, cfg)
    check("copy deck: a note repeating a slide's sentence is not a repeated sentence", not f, ids(f))
    f = check_copy.lint_deck(deck(*frames[:3]), cfg)
    check("copy deck: 3 contrast frames = WARN (over budget)", ids(f) == [("copy.device.contrast-frame", "WARN")], ids(f))
    f = check_copy.lint_deck(deck(*frames), cfg)
    check("copy deck: 5 contrast frames = FAIL (2 x budget + 1)",
          ids(f) == [("copy.device.contrast-frame", "FAIL")] and "×5" in f[0]["text"], f)
    f = check_copy.lint_deck(deck("Twelve rooms. Three ways.", "One team. One plan.", "Fast. Safe.", heading=True), cfg)
    check("copy deck: 3 two-fragment headings = FAIL (budget 1)",
          ids(f) == [("copy.device.two-fragment-heading", "FAIL")], ids(f))
    f = check_copy.lint_deck(deck("Where data meets decisions.", "No forms, no queues.",
                                  "Migration closed in March."), cfg)
    check("copy deck: one where-meets and one negation run are within budget", not f, ids(f))
    s = "Every tenant now runs the same build across regions."
    f = check_copy.lint_deck(deck(s, "Other copy here.", s), cfg)
    check("copy deck: a 9-word sentence on two slides is a repeated-sentence WARN on the later slide",
          ids(f) == [("copy.repeated-sentence", "WARN")] and f[0]["slide"] == "03-s.html", f)
    dashy = deck(*["Plan — build — run — measure — learn."] * 1)
    check("copy deck: dash density is off unless the pack turns it on", not check_copy.lint_deck(dashy, cfg))
    cfg_on = check_copy.Config(FakeDS({"copy": {"dashDensity": {"enabled": True, "floor": 4}}}))
    f = check_copy.lint_deck(dashy, cfg_on)
    check("copy deck: dash density WARN with the pack toggle on (4 dashes, floor 4)",
          ids(f) == [("copy.dash-density", "WARN")], ids(f))
    f = check_copy.lint_deck(deck("Revenue 2024–2026 grew in Q1–Q3 by 3–4 points."), cfg_on)
    check("copy deck: number ranges (2024–2026) are not punctuation dashes", not f, ids(f))
    cfg_b = check_copy.Config(FakeDS({"copy": {"budgets": {"contrastFrame": 0}}}))
    f = check_copy.lint_deck(deck(frames[0]), cfg_b)
    check("copy deck: pack copy.budgets overrides the default (budget 0 -> one use FAILs)",
          ids(f) == [("copy.device.contrast-frame", "FAIL")], ids(f))


class _Pack:
    """A stand-in manifest: only the dotted `get` and the id/name Config reads."""
    id = name = "probe"

    def __init__(self, d):
        self.d = d

    def get(self, k, default=None):
        return self.d.get(k, default)


def test_copy_given_text():
    """A contrast frame the writer was handed (a source sentence, the brief's required text) is
    not the writer's tic."""
    quote = "We buy outcomes, not licences."
    required = "Not a pilot. A production system."
    own = ["Ship weekly, not quarterly.", "Own the data, not the tool."]
    bodies = [f"<p>{quote}</p>", f"<p>{required}</p>", f"<p>{own[0]}</p>", f"<p>{own[1]}</p>"]
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for i, body in enumerate(bodies, 1):
            paths.append(os.path.join(d, f"{i:02d}-s.html"))
            open(paths[-1], "w", encoding="utf-8").write(slide(body))

        def frames():
            found = check_copy.lint_files(paths, None, deck=True)
            return next((f for f in found if f["check"] == "copy.device.contrast-frame"), None)

        f = frames()
        check("copy deck: with no sources all four contrast frames count", f and f["count"] == 4, f)
        os.makedirs(os.path.join(d, "Input"))
        open(os.path.join(d, "Input", "source-notes.md"), "w", encoding="utf-8").write(
            "- CFO, interview p.3: > \u201cWe buy *outcomes*, not\n  licences.\u201d\n")
        f = frames()
        check("copy deck: a sentence quoted word for word from the source notes is not counted "
              "(across a line wrap, curly quotes and markdown marks)",
              f and f["count"] == 3 and not any(quote[:-1] in h["text"] for h in f["hits"]), f)
        check("… and the finding says how many were left out", f and "not counted: 1" in f["text"], f)
        open(os.path.join(d, "deck-brief.md"), "w", encoding="utf-8").write(
            f"## Intake\n- **Required text:**\n  1. {required}\n- **Motion:** no\n")
        check("copy deck: the brief's required text is not counted either: 2 left, within budget",
              frames() is None, frames())
        os.remove(os.path.join(d, "Input", "source-notes.md"))
        open(os.path.join(d, "Input", "source-tables.md"), "w", encoding="utf-8").write(
            f"| claim | source |\n|---|---|\n| {quote} | p.3 |\n")
        check("copy deck: a cell of the source tables counts as quoted", frames() is None, frames())
        open(os.path.join(d, "Input", "source-tables.md"), "w", encoding="utf-8").write(
            "We buy outcomes and never licences.\n")
        f = frames()
        check("copy deck: a paraphrase of the source still counts", f and f["count"] == 3, f)
        open(os.path.join(d, "deck-brief.md"), "w", encoding="utf-8").write(
            f"## Intake\n- **Required text:** none\n- **Voice:** {required}\n")
        f = frames()
        check("copy deck: only the required-text line of the brief excuses a sentence", f and f["count"] == 4, f)


def test_copy_human_voice():
    """The humanizer-derived rules (references/human-voice.md): all WARN, none a verdict."""
    f = lint_html(slide("<p>This platform is a testament to pivotal work.</p>"))
    check("voice: two stock words = two copy.stock-word WARNs, no FAIL",
          ids(f) == [("copy.stock-word", "WARN")] * 2, ids(f))
    f = lint_html(slide("<p>Demos and showcases run every Friday.</p>"))
    check("voice: 'showcases' as a noun is literal, not a stock word", not f, ids(f))
    f = lint_html(slide("<p>Proven at a leading European bank and one of the top retailers.</p>"))
    check("voice: 'a leading European bank' and 'one of the top retailers' = two vague-referent WARNs",
          ids(f) == [("copy.vague-referent", "WARN")] * 2, ids(f))
    f = lint_html(slide("<p>Delivers significant savings across the estate.</p>"))
    check("voice: 'significant savings' with no figure = copy.unmeasured WARN",
          ids(f) == [("copy.unmeasured", "WARN")], ids(f))
    f = lint_html(slide("<p>Delivers significant savings of 12% across the estate.</p>"))
    check("voice: the same claim with its figure passes", not f, ids(f))
    f = lint_html(slide("<p>Finance waits until 07:00 for yesterday's numbers. Owner: Finance.</p>"))
    check("voice: a plain, named, measured line raises nothing", not f, ids(f))
    f = lint_html(slide("<p>A pivotal step at a leading bank with significant gains.</p>"), template_mode=True)
    check("voice: template mode keeps the stock-word WARN, skips vague referents and unmeasured claims",
          ids(f) == [("copy.stock-word", "WARN")], ids(f))
    f = lint_html(slide("<p>A pivotal step. We foster reuse.</p>"),
                  ds=_Pack({"copy.stockWords.allow": ["pivotal"], "copy.stockWords.add": ["north star"]}))
    check("voice: pack copy.stockWords.allow trims the list", ids(f) == [("copy.stock-word", "WARN")], ids(f))
    f = lint_html(slide("<p>Our north star is reuse.</p>"), ds=_Pack({"copy.stockWords.add": ["north star"]}))
    check("voice: pack copy.stockWords.add extends it", ids(f) == [("copy.stock-word", "WARN")], ids(f))

    cfg = check_copy.Config(None)
    f = check_copy.lint_deck(deck("Key takeaways"), cfg)
    check("voice deck: one takeaway line is within budget 1", not f, ids(f))
    lines = ["Key takeaways", "Ultimately, the data wins.", "At the end of the day it is ownership.",
             "In conclusion, we recommend option B.", "This highlights the importance of ownership."]
    f = check_copy.lint_deck(deck(*lines), cfg)
    check("voice deck: five takeaway lines = WARN, never FAIL (a prompt to reread, not a verdict)",
          ids(f) == [("copy.device.takeaway", "WARN")], ids(f))
    f = check_copy.lint_deck(deck("Let's dive in.", "Here's the thing about batch windows."), cfg)
    check("voice deck: two signposts = signpost WARN (budget 1)", ids(f) == [("copy.device.signpost", "WARN")], ids(f))
    f = check_copy.lint_deck(deck("The answer: simple.", "The result: chaos.", "The fix: one owner."), cfg)
    check("voice deck: three colon reveals = colon-reveal WARN (budget 2)",
          ids(f) == [("copy.device.colon-reveal", "WARN")], ids(f))
    f = check_copy.lint_deck(deck("Owner: Finance", "Status: on track", "Budget: 1.2 M EUR",
                                  "The plan: migrate 40 reports by June and retire the old warehouse."), cfg)
    check("voice deck: 'Label: value' rows and a long clause after a colon are not colon reveals", not f, ids(f))


def test_copy_templates():
    ds = load()
    import glob
    paths = sorted(glob.glob(os.path.join(ds.templates_dir, "*.html")))
    f = check_copy.lint_files(paths, ds, deck=False, template_mode=True)
    fails = [x for x in f if x["severity"] == "FAIL"]
    check(f"copy templates: no FAIL in template mode across {len(paths)} templates of {ds.name} "
          f"({len(f)} WARN for the pack owner)", not fails, fails[:3])


# ── waivers ──────────────────────────────────────────────────────────────────

def findings():
    return [
        {"check": "copy.banned", "slide": "03-offer.html", "severity": "FAIL", "gating": True,
         "text": 'banned phrase "seamless" in: "A seamless handover."'},
        {"check": "copy.banned", "slide": "03-offer.html", "severity": "FAIL", "gating": True,
         "text": 'banned phrase "leverage" in: "We leverage it."'},
        {"check": "copy.banned", "slide": "04-plan.html", "severity": "FAIL", "gating": True,
         "text": 'banned phrase "leverage" in: "Leverage the team."'},
        {"check": "overflow", "slide": "04-plan.html", "severity": "FAIL", "gating": True,
         "text": "<div> overflows canvas by 40px — 'x'"},
        {"check": "linebreak.straggler", "slide": "04-plan.html", "severity": "WARN", "gating": False,
         "text": '<p> "Ship it" ends with "today." alone'},
        {"check": "copy.device.contrast-frame", "slide": "deck", "severity": "WARN", "gating": False,
         "text": "contrast frames ×3, budget 2 — …"},
    ]


def write_waivers(d, entries):
    with open(os.path.join(d, "waivers.json"), "w", encoding="utf-8") as f:
        json.dump(entries, f)


REASON = "the client's registered tagline, quoted from the brief"


def test_waivers():
    with tempfile.TemporaryDirectory() as d:
        rep = waivers.apply(d, None, findings())
        check("waivers: no file -> nothing applied, no extra failure",
              rep["applied"] == [] and rep["extra_failures"] == 0 and rep["file"] is None, rep)

        write_waivers(d, [{"check": "copy.banned", "slide": "03-offer.html", "target": "seamless", "reason": REASON}])
        fs = findings()
        rep = waivers.apply(d, None, fs)
        check("waivers: an exact waiver takes one gating finding off and marks it",
              rep["waived_failures"] == 1 and fs[0].get("waived") and not fs[1].get("waived"), rep)

        write_waivers(d, [{"check": "copy.banned", "slide": "03-offer.html", "target": "banned phrase", "reason": REASON}])
        rep = waivers.apply(d, None, findings())
        check("waivers: a target matching two findings is ignored and says 'name one'",
              not rep["applied"] and "name one" in rep["ignored"][0]["why"], rep)

        write_waivers(d, [{"check": "copy.banned", "slide": "05-gone.html", "target": "synergy", "reason": REASON}])
        rep = waivers.apply(d, None, findings())
        check("waivers: a waiver that matches nothing is reported stale", len(rep["stale"]) == 1, rep)

        write_waivers(d, [{"check": "overflow", "slide": "04-plan.html", "target": "overflows", "reason": REASON}])
        fs = findings()
        rep = waivers.apply(d, None, fs)
        check("waivers: a floor check (overflow) cannot be waived",
              not rep["applied"] and "floor" in rep["ignored"][0]["why"] and not fs[3].get("waived"), rep)

        write_waivers(d, [{"check": "copy.banned", "slide": "04", "target": "leverage", "reason": "ok"}])
        rep = waivers.apply(d, None, findings())
        check("waivers: a reason under the minimum length is ignored", "reason under" in rep["ignored"][0]["why"], rep)

        write_waivers(d, [{"check": "copy.banned", "slide": "04", "target": "leverage", "reason": REASON}])
        rep = waivers.apply(d, None, findings())
        check("waivers: a slide given as its NN number matches NN-*.html",
              len(rep["applied"]) == 1 and rep["applied"][0]["slide"] == "04-plan.html", rep)

        write_waivers(d, [{"check": "linebreak.straggler", "slide": "04-plan.html", "target": "today.", "reason": REASON}])
        rep = waivers.apply(d, None, findings())
        check("waivers: a WARN finding can be waived (recorded, takes no failure off)",
              len(rep["applied"]) == 1 and rep["waived_failures"] == 0, rep)

        write_waivers(d, [{"check": "copy.device.contrast-frame", "slide": "deck", "target": "frames ×3", "reason": REASON}])
        rep_chunk = waivers.apply(d, None, findings(), scope={"03-offer.html"}, whole_deck=False)
        rep_deck = waivers.apply(d, None, findings(), scope={"03-offer.html", "04-plan.html"}, whole_deck=True)
        check("waivers: a deck-level waiver is out of scope on a chunk run, applied on the whole-deck run",
              rep_chunk["out_of_scope"] == 1 and not rep_chunk["stale"] and len(rep_deck["applied"]) == 1,
              (rep_chunk, rep_deck))
        write_waivers(d, [{"check": "copy.device.contrast-frame", "slide": "deck", "target": "frames ×2", "reason": REASON}])
        rep = waivers.apply(d, None, findings())
        check("waivers: a device waiver names its count — one written for x2 does not cover x3",
              not rep["applied"] and len(rep["stale"]) == 1, rep)

        write_waivers(d, [{"check": "copy.banned", "slide": "04-plan.html", "target": "Leverage the", "reason": REASON}]
                      + [{"check": "copy.banned", "slide": f"{i:02d}-x.html", "target": "zzz", "reason": REASON}
                         for i in range(10, 15)])
        rep = waivers.apply(d, None, findings())
        check("waivers: more than 5 waivers is itself a FAIL (extra failure), the matching one still applies",
              rep["over_cap"] and rep["extra_failures"] == 1 and len(rep["applied"]) == 1, rep)
        rep = waivers.apply(d, FakeDS({"waivers": {"max": 8}}), findings())
        check("waivers: the pack's waivers.max raises the cap", not rep["over_cap"], rep)
        rep = waivers.apply(d, FakeDS({"waivers": {"floor": ["copy.banned"]}}), findings())
        check("waivers: a pack can add a check to the floor",
              not rep["applied"] and all("floor" in x["why"] for x in rep["ignored"][:1]), rep)

        with open(os.path.join(d, "waivers.json"), "w") as f:
            f.write("{not json")
        rep = waivers.apply(d, None, findings())
        check("waivers: an unreadable waivers.json is a FAIL, not a silent no-op",
              rep["error"] and rep["extra_failures"] == 1, rep)
        check("waivers: static ids name validate.py's messages",
              waivers.static_id('head block does not match its declared template "x"') == "static.head-identity"
              and waivers.static_id("hex color(s) outside the X palette: #123456") == "static.palette"
              and waivers.static_id("something new") == "static.other")


# ── text layout: the judgment, from measurements ─────────────────────────────

def blk(lines, heading=False, words=None, chars=None, pretty=False, balance=False, br=False,
        role=None, sizes=None, last="word"):
    n_words = words if words is not None else sum(L["n"] for L in lines)
    return {"tag": "h1" if heading else "p", "heading": heading, "role": role or ("h1" if heading else "body"),
            "text": "x", "chars": chars if chars is not None else n_words * 6, "words": n_words,
            "lastWord": last, "lines": lines, "pretty": pretty, "balance": balance, "nowrap": False,
            "br": br, "sizes": sizes or {}, "fontSize": 20}


def test_layout_judge():
    cfg = ctl.settings(None)
    straggler = blk([{"w": 900, "n": 8}, {"w": 90, "n": 1}], chars=60)
    f = ctl.judge({"blocks": [straggler]}, cfg)
    check("layout: one word on the last of 2 lines at 10% of a 50-char measure = straggler WARN",
          [(x["check"], x["severity"]) for x in f] == [("linebreak.straggler", "WARN")], f)
    for name, b in (("text-wrap: pretty", blk([{"w": 900, "n": 8}, {"w": 90, "n": 1}], chars=60, pretty=True)),
                    ("two words on the last line", blk([{"w": 900, "n": 8}, {"w": 150, "n": 2}], chars=60)),
                    ("a narrow column (< 30 chars a line)", blk([{"w": 200, "n": 3}, {"w": 40, "n": 1}], chars=20)),
                    ("an authored <br>", blk([{"w": 900, "n": 8}, {"w": 90, "n": 1}], chars=60, br=True)),
                    ("a long last word filling > 30%", blk([{"w": 900, "n": 8}, {"w": 400, "n": 1}], chars=60))):
        check(f"layout: no straggler for {name}", not ctl.judge({"blocks": [b]}, cfg), ctl.judge({"blocks": [b]}, cfg))
    head = blk([{"w": 1200, "n": 5}, {"w": 200, "n": 1}], heading=True, chars=40)
    f = ctl.judge({"blocks": [head]}, cfg)
    check("layout: a 2-line heading ending on one word at 17% = unbalanced-heading WARN",
          [x["check"] for x in f] == ["linebreak.unbalanced-heading"], f)
    check("layout: text-wrap: balance on the heading clears it",
          not ctl.judge({"blocks": [dict(head, balance=True)]}, cfg))
    four = blk([{"w": 1200, "n": 5}] * 3 + [{"w": 200, "n": 1}], heading=True, chars=80)
    check("layout: a 4-line heading is a statement, not judged as a heading", not ctl.judge({"blocks": [four]}, cfg))
    gated = ctl.settings(FakeDS({"textLayout": {"straggler": "fail", "unbalancedHeading": "off"}}))
    f = ctl.judge({"blocks": [straggler, head]}, gated)
    check("layout: pack textLayout sets severity per rule (straggler fail, heading off)",
          [(x["check"], x["severity"]) for x in f] == [("linebreak.straggler", "FAIL")], f)
    body = blk([{"w": 900, "n": 8}], sizes={28: 200})
    flat = [body, blk([{"w": 900, "n": 4}], heading=True, role="h2", sizes={30: 25})]
    f = ctl.judge({"blocks": flat}, cfg)
    check("layout: h2 30px over a 28px body (1.07:1) = flat type ramp WARN",
          [x["check"] for x in f] == ["type-ramp.flat"] and abs(f[0]["step"] - 30 / 28) < 0.01, f)
    ok = [body, blk([{"w": 900, "n": 4}], heading=True, role="h2", sizes={56: 25}),
          blk([{"w": 400, "n": 3}], heading=True, role="h3", sizes={32: 15})]
    check("layout: 28 / 32 / 56 px has a 1.75:1 step — not flat", not ctl.judge({"blocks": ok}, cfg))
    same = [body, blk([{"w": 900, "n": 4}], heading=True, role="h2", sizes={28: 25})]
    check("layout: a heading set at body size is flat (1.00:1)",
          [x["check"] for x in ctl.judge({"blocks": same}, cfg)] == ["type-ramp.flat"])
    check("layout: no heading on the slide -> no ramp verdict",
          not ctl.judge({"blocks": [body]}, cfg))


# ── browser: the render check and qa.py with waivers ─────────────────────────

FIXTURE_CSS = ("#slide{position:relative;width:1920px;height:1080px;font-family:monospace}"
               "#slide p{position:absolute;left:80px;font-size:20px;line-height:1.4;margin:0;width:40ch}"
               "#slide h1{position:absolute;left:80px;top:600px;margin:0;width:24ch;font-weight:400}"
               "#slide h2{position:absolute;left:1000px;top:80px;margin:0;font-weight:400}")


def fixture(fixed):
    wrap_p = "text-wrap:pretty" if fixed else ""
    wrap_h = "text-wrap:balance" if fixed else ""
    h2 = "56px" if fixed else "21px"
    h1 = "40px" if fixed else "22px"   # seeded ramp 20 / 21 / 22 px: flat
    return (f"<html><head><style>{FIXTURE_CSS}</style></head><body><div id='slide'>"
            f"<p style='top:80px;{wrap_p}'>aaaa bbbb cccc dddd eeee ffff gggg hhhh iiii</p>"
            f"<p style='top:300px'>Body copy that fits on one line here.</p>"
            f"<h1 style='font-size:{h1};{wrap_h}'>aaaaa bbbbb ccccc ddddd eeeee</h1>"
            f"<h2 style='font-size:{h2}'>Ramp</h2></div></body></html>")


def test_layout_browser(tmp):
    from playwright.sync_api import sync_playwright
    ds = load()
    out = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        for fixed in (False, True):
            path = os.path.join(tmp, f"fixture-{int(fixed)}.html")
            open(path, "w").write(fixture(fixed))
            page.goto("file://" + path)
            page.wait_for_timeout(150)
            out[fixed] = ctl.analyze_page(page, FakeDS())[0]
        browser.close()
    got = sorted(x["check"] for x in out[False])
    check("layout (rendered): the seeded slide reports a straggler, an unbalanced heading and a flat ramp",
          got == ["linebreak.straggler", "linebreak.unbalanced-heading", "type-ramp.flat"], out[False])
    check("layout (rendered): its fixed twin (pretty, balance, a 56px title) reports nothing",
          not out[True], out[True])


# Where a template keeps its first line of copy: a paragraph or a title first, then the lower
# headings and list items, then a bare box. Which of these a pack uses is the pack's choice.
TEXT_TAGS = (r"p|h2|h1", r"h[3-6]|li", r"div|span|td")


def rewrite_first_text(body, text):
    """`body` with the text of its first text element replaced by `text`, and whether one was
    found."""
    for tags in TEXT_TAGS:
        out, n = re.subn(r"(<(" + tags + r")\b[^>]*>)(\s*[^<\s][^<]{2,})(</\2>)",
                         lambda m: m.group(1) + text + m.group(4), body, count=1)
        if n:
            return out, True
    return body, False


def make_deck(tmp, ds, text):
    """One real slide, copied by new_slide.py from the pack's content template, its first
    line of copy rewritten to `text`. No deck when nothing could be rewritten: the checks
    that follow would be reading the template's own words."""
    d = os.path.join(tmp, "deck")
    os.makedirs(d, exist_ok=True)
    tpl = ds.pick_template("content")
    p = subprocess.run([sys.executable, os.path.join(HERE, "new_slide.py"), "--deck-dir", d, "--template", tpl,
                        "--n", "2", "--slug", "copy"], capture_output=True, text=True)
    files = [f for f in os.listdir(d) if f.startswith("02-")]
    if p.returncode or not files:
        return None, None, p.stdout + p.stderr
    path = os.path.join(d, files[0])
    html = open(path, encoding="utf-8").read()
    body_start = html.index("<body")
    head, body = html[:body_start], html[body_start:]
    body2, found = rewrite_first_text(body, text)
    if not found:
        return None, None, f"no text element to rewrite in the pack's content template ({tpl})"
    open(path, "w", encoding="utf-8").write(head + body2)
    return d, files[0], ""


def qa(deck_dir, *extra):
    p = subprocess.run([sys.executable, os.path.join(HERE, "qa.py"), "--deck-dir", deck_dir, "--json", *extra],
                       capture_output=True, text=True, timeout=240)
    try:
        return json.loads(p.stdout), p
    except ValueError:
        return {}, p


def test_rewrite_first_text():
    """The scratch deck's banned phrase must land whatever element a pack writes copy in
    (ACME's contents template has only h3 and div; the phrase was never planted)."""
    for name, body in (("a paragraph before a heading", "<h3>Third</h3><p>Body copy</p>"),
                       ("only a lower heading", "<div><div></div><h3>Where it stands</h3></div>"),
                       ("only a bare box", "<div>\n  <div>Contents</div>\n</div>")):
        out, found = rewrite_first_text(body, "PLANTED")
        check(f"qa fixture: the phrase is planted in a template with {name}",
              found and out.count("PLANTED") == 1, out)
    out, found = rewrite_first_text("<div>\n  <div class='rule'></div>\n</div>", "PLANTED")
    check("qa fixture: a template with no text says so", not found and "PLANTED" not in out, out)


def test_qa_waivers(tmp):
    ds = load()
    d, name, err = make_deck(tmp, ds, "We leverage one shared platform.")
    if not d:
        check("qa: scratch deck from the pack's content template", False, err)
        return
    data, p = qa(d)
    copy_f = [f for f in (data.get("copy") or {}).get("findings", []) if f["check"] == "copy.banned"]
    base_total = data.get("total_failures", -1)
    check("qa: a deck slide with a banned phrase FAILs, and the JSON carries copy + text_layout",
          len(copy_f) == 1 and data.get("pass") is False and "text_layout" in (data.get("render_checks") or {}).get(name, {}),
          (data.get("copy"), p.stderr[-300:]))
    write_waivers(d, [{"check": "copy.banned", "slide": name, "target": "leverage", "reason": REASON, "by": "test"}])
    data2, p2 = qa(d)
    check("qa: the same deck with a matching waiver has one failure fewer, the finding marked waived",
          data2.get("total_failures") == base_total - 1
          and any(f.get("waived") for f in data2["copy"]["findings"]) and len(data2["waivers"]["applied"]) == 1,
          (data2.get("total_failures"), base_total, data2.get("waivers")))
    human = subprocess.run([sys.executable, os.path.join(HERE, "qa.py"), "--deck-dir", d],
                           capture_output=True, text=True, timeout=240).stdout
    check("qa: the human report still prints the waived finding (WAIVED) and its reason",
          "WAIVED" in human and REASON in human, human[-600:])
    write_waivers(d, [{"check": "copy.banned", "slide": name, "target": "leverage", "reason": REASON}]
                  + [{"check": "copy.banned", "slide": name, "target": f"nothing{i}", "reason": REASON} for i in range(5)])
    data3, _ = qa(d)
    check("qa: six waivers (cap 5) add a FAIL and list five stale ones",
          data3.get("total_failures") == base_total and data3["waivers"]["over_cap"]
          and len(data3["waivers"]["stale"]) == 5, data3.get("waivers"))
    os.remove(os.path.join(d, "waivers.json"))


def main():
    no_browser = "--no-browser" in sys.argv
    test_copy_slide()
    test_copy_deck()
    test_copy_given_text()
    test_copy_human_voice()
    test_copy_templates()
    test_waivers()
    test_layout_judge()
    test_rewrite_first_text()
    if not no_browser:
        tmp = tempfile.mkdtemp(prefix="text_checks_")
        try:
            test_layout_browser(tmp)
            test_qa_waivers(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
