#!/usr/bin/env python3
"""Tests for blind_crit.py — the blind critic's evidence gate and verdict rule.

1. Evidence gate on synthetic PNGs: a drawn slide passes; a uniform page, a page with one dot,
   a render at the wrong size, the same picture twice, a missing render and a render older
   than its slide each RECAPTURE, naming the file.
2. The verdict rule on saved reports: pass; a major finding → revise; a reading without the
   message's figure → revise (mechanical mismatch); --mismatch → revise; a recapture line →
   recapture; a critic whose VERDICT line disagrees is overruled; findings.md carries no
   brief text; a cover, closing or divider slide (pack templateRoles) gets no automatic
   figure check, while --mismatch still flags one; a breather that carries a claim keeps it;
   a reading that dates the message's figure more fully ("Q4" → "Q4 2026") still carries it;
   a reading whose figures appear nowhere on its slide is made up (the critic saw no picture)
   → recapture; every verdict is recorded as gates.blind (pass, round, verdict word).
3. The re-check: all resolved → pass; partial / unresolved / unscored → revise; a major
   regression → revise; more than three regressions → only three count; a re-read mismatch
   that now matches → resolved; a round-2 render of the touched slides adds every slide
   with an open finding from round 1.
4. (browser; skipped with --no-browser) `render` on three templates of the active pack: one
   PNG per slide at canvas × 0.5, EVIDENCE OK; editing a slide afterwards makes it stale.

Usage:  python3 scripts/test_blind_crit.py [--no-browser]
"""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import blind_crit as bc  # noqa: E402

SCRIPT = os.path.join(HERE, "blind_crit.py")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))


def run(*args):
    p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def drawn(path, size=(960, 540), seed=0, bg=(255, 255, 255)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 40 + 300 + seed * 40, 90], fill=(20, 30, 60))           # a title bar
    for k in range(4):
        d.rectangle([40 + k * 220, 200, 220 + k * 220, 420], outline=(120, 120, 120), width=2)
        d.text((60 + k * 220, 220 + seed * 7), f"Card {k} {seed}", fill=(0, 0, 0))
    im.save(path)


def test_evidence(tmp):
    from PIL import Image, ImageDraw
    good = os.path.join(tmp, "good")
    os.makedirs(good)
    for k in range(3):
        drawn(os.path.join(good, f"0{k + 1}-s.png"), seed=k)
    probs, _ = bc.evidence(bc.pngs_in(good), expect=3, size=(960, 540))
    check("three drawn renders pass the evidence gate", not probs, probs)

    def case(name, make, expect=3, size=(960, 540)):
        d = os.path.join(tmp, name)
        shutil.copytree(good, d)
        make(d)
        return bc.evidence(bc.pngs_in(d), expect=expect, size=size)[0]

    probs = case("blank", lambda d: Image.new("RGB", (960, 540), (250, 250, 250)).save(os.path.join(d, "02-s.png")))
    check("a uniform render → blank", any("02-s.png: blank" in p for p in probs), probs)

    def dot(d):
        im = Image.new("RGB", (960, 540), (255, 255, 255))
        ImageDraw.Draw(im).ellipse([10, 10, 14, 14], fill=(0, 0, 0))
        im.save(os.path.join(d, "02-s.png"))
    probs = case("dot", dot)
    check("a render with one dot on it → blank", any("02-s.png: blank" in p for p in probs), probs)
    probs = case("size", lambda d: drawn(os.path.join(d, "03-s.png"), size=(960, 400), seed=2))
    check("a render at the wrong size → size", any("03-s.png: size 960×400" in p for p in probs), probs)
    probs = case("dup", lambda d: shutil.copy(os.path.join(d, "01-s.png"), os.path.join(d, "03-s.png")))
    check("the same picture twice → duplicate", any("03-s.png: the same picture as 01-s.png" in p for p in probs), probs)
    probs = case("count", lambda d: os.remove(os.path.join(d, "03-s.png")))
    check("a missing render → count", any(p.startswith("count: 2 render(s) for 3") for p in probs), probs)
    probs = bc.evidence(bc.pngs_in(good), expect=3, size=None)[0]
    check("without a size, renders are held to the first one's", not probs, probs)

    # stale, through the CLI and a manifest
    deck = os.path.join(tmp, "stale-deck")
    rnd = os.path.join(deck, "blind", "r1")
    os.makedirs(rnd)
    for k in range(2):
        open(os.path.join(deck, f"0{k + 1}-s.html"), "w").write(f"<p>slide {k}</p>")
        drawn(os.path.join(rnd, f"0{k + 1}-s.png"), seed=k)
    manifest = {"canvas": [1920, 1080], "scale": 0.5, "renders": [
        {"file": f"0{k + 1}-s.html", "png": f"0{k + 1}-s.png", "src_sha": bc._sha(os.path.join(deck, f"0{k + 1}-s.html"))}
        for k in range(2)]}
    json.dump(manifest, open(os.path.join(rnd, "manifest.json"), "w"))
    rc, out = run("evidence", rnd)
    check("CLI: renders that match their manifest → EVIDENCE OK", rc == 0 and "EVIDENCE OK" in out, out)
    open(os.path.join(deck, "02-s.html"), "w").write("<p>slide 1, edited</p>")
    rc, out = run("evidence", rnd)
    check("CLI: a slide edited after its render → RECAPTURE stale", rc == 1 and "02-s.png: stale" in out, out)


OUTLINE = """# Narrative Outline — Test
Framework: SCQA — test

## SLIDE 1: Cover
Message:    Nordwind can cut reporting lag from a day to an hour
## SLIDE 2: Cost
Message:    "Legacy batch costs €450k a year in maintenance"
## SLIDE 3: Plan
Message:    A three-phase migration de-risks the cut-over
"""


def scored(report, score=8):
    """A first-pass report as the role writes it now: every reading line ends `| ambition: N`.
    The fixtures below predate the ambition row; they are about other rules, so their slides
    get a passing score here, and test_ambition sets the scores it is about by hand."""
    out = []
    for line in report.splitlines():
        if re.match(r"^\d{2} \| says:", line) and "ambition" not in line:
            line += f" | ambition: {score}"
        out.append(line)
    return "\n".join(out) + ("\n" if report.endswith("\n") else "")


def deck_with(tmp, name, report, rnd=1, raw=False):
    deck = os.path.join(tmp, name)
    os.makedirs(os.path.join(deck, "blind", f"r{rnd}"), exist_ok=True)
    open(os.path.join(deck, "narrative-outline.md"), "w").write(OUTLINE)
    open(os.path.join(deck, "blind", f"r{rnd}", "report.md"), "w").write(
        report if (raw or rnd > 1) else scored(report))
    return deck


GOOD = """01 | says: Nordwind can get reports within an hour instead of a day | eye: the headline
02 | says: The old batch system costs €450k a year to keep running | eye: €450k in the hero card
   m legend repeats the axis labels
03 | says: The migration runs in three phases to keep the cut-over safe | eye: the three-step flow
VERDICT: pass
"""


def test_verdict(tmp):
    deck = deck_with(tmp, "v-pass", GOOD)
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: readings that carry the claims, minors only → pass", rc == 0 and "VERDICT: pass" in out, out)
    check("verdict: each reading is printed beside the brief", out.count("BRIEF:") == 3, out)

    deck = deck_with(tmp, "v-major", GOOD.replace("   m legend", "   M two hero numbers compete (focal)\n   m legend"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: a major finding → revise, critic's 'pass' overruled",
          rc == 1 and "VERDICT: revise" in out and "the rule's word stands" in out, out)

    deck = deck_with(tmp, "v-fig", GOOD.replace("costs €450k a year to keep running", "is expensive to keep running"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: the message's figure missing from the reading → mismatch, revise",
          rc == 1 and "02 MISMATCH (no figure" in out and "VERDICT: revise" in out, out)
    findings = open(os.path.join(deck, "blind", "r1", "findings.md")).read()
    check("findings.md carries no brief text", "450" not in findings and "Legacy" not in findings, findings)

    deck = deck_with(tmp, "v-flag", GOOD)
    rc, out = run("verdict", "--deck-dir", deck, "--mismatch", "3")
    check("verdict: --mismatch 3 → revise with SAYS/BRIEF side by side",
          rc == 1 and "03 MISMATCH" in out and "SAYS : The migration" in out
          and "BRIEF: A three-phase" in out, out)

    deck = deck_with(tmp, "v-recap", GOOD.replace("03 | says: The migration runs in three phases to keep the cut-over safe | eye: the three-step flow",
                                                  "03 | recapture | the right third of the slide is cut off"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: a recapture line → recapture", rc == 1 and "VERDICT: recapture" in out, out)

    deck = deck_with(tmp, "v-ev", GOOD)
    json.dump({"ok": False, "problems": ["x"]}, open(os.path.join(deck, "blind", "r1", "evidence.json"), "w"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: a failed evidence gate → recapture", rc == 1 and "VERDICT: recapture" in out, out)


def test_dates():
    import blind_crit as bc
    check("figure check: a reading that dates the message's quarter more fully carries it",
          not bc.figure_mismatch("multi-region in Q4, not another move", "it follows in Q4 2026"))
    check("figure check: a fuller date carries the message's month and year",
          not bc.figure_mismatch("approve by July 2026", "approve on 22 July 2026"))
    check("figure check: another quarter does not carry it",
          bc.figure_mismatch("multi-region in Q3", "it follows in Q4 2026"))
    check("figure check: a bare number still differs from another number with a unit (4 ≠ 40 days)",
          bc.figure_mismatch("from 11 days to 4", "now 40 days"))


def test_grounding(tmp):
    def slides(deck, texts):
        for n, t in texts.items():
            open(os.path.join(deck, f"{n:02d}-s{n}.html"), "w").write(
                f'<html><body><div id="slide"><h1>{t}</h1></div></body></html>')

    real = {1: "Nordwind reports within an hour", 2: "The batch system costs €450k a year",
            3: "Three phases keep the cut-over safe"}
    deck = deck_with(tmp, "g-real", GOOD)
    slides(deck, real)
    rc, out = run("verdict", "--deck-dir", deck)
    check("grounding: readings whose figures are on the slides → pass", rc == 0 and "VERDICT: pass" in out, out)
    st = json.load(open(os.path.join(deck, "deck-state.json")))
    check("the verdict is recorded: gates.blind pass, round 1",
          (st.get("gates") or {}).get("blind", {}).get("pass") is True
          and st["gates"]["blind"].get("round") == 1, st)

    deck = deck_with(tmp, "g-made-up", GOOD.replace("€450k a year", "€1.2m a year").replace("€450k in", "€1.2m in"))
    slides(deck, real)
    rc, out = run("verdict", "--deck-dir", deck)
    check("grounding: a reading naming a figure the slide does not carry → recapture, naming it",
          rc == 1 and "VERDICT: recapture" in out and "€1.2m" in out and "did not see" in out, out)
    st = json.load(open(os.path.join(deck, "deck-state.json")))
    check("the verdict is recorded: gates.blind not passed, verdict recapture",
          st["gates"]["blind"].get("pass") is False and st["gates"]["blind"].get("verdict") == "recapture", st)

    deck = deck_with(tmp, "g-date", "01 | says: The cut-over lands in Q4 2026 | eye: the date\nVERDICT: pass\n")
    slides(deck, {1: "The cut-over lands in Q4"})
    rc, out = run("verdict", "--deck-dir", deck)
    check("grounding: a reading that dates the slide's quarter more fully is not made up",
          "recapture" not in out, out)


def test_spawn_paths(tmp, capsys=None):
    import io
    import contextlib
    out = os.path.join(tmp, "blind", "r1")
    names = [f"{k:02d}-s.png" for k in range(1, 30)]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        bc.print_spawn_paths(out, names, tmp, 1)
    text = buf.getvalue()
    groups = re.findall(r"GROUP (\d+) of (\d+) — (\d+)", text)
    check("spawn paths: 29 renders → three groups of at most 14, every path printed once",
          [g[2] for g in groups] == ["14", "14", "1"] and all(os.path.join(out, n) in text.splitlines() for n in names), text)


def test_figures():
    m = bc.figures_match
    check("figures: 35 and 35 weeks match (one side adds a unit)", m("35", "35weeks") and m("35weeks", "35"))
    check("figures: 35 and 3500, 35 and 3.5 do not match", not m("35", "3500") and not m("35", "3.5"))
    check("figures: 35% and 35 weeks do not match; 450 and 450k do not", not m("35%", "35weeks") and not m("450", "450k"))
    check("figures: figure_mismatch — message '35 weeks', reading 'a 35-week plan' → no mismatch",
          not bc.figure_mismatch("A 35-week plan de-risks the cut-over", "The deck says 35 weeks de-risk the cut-over"))
    check("figures: figure_mismatch — 35 weeks vs 3500 → mismatch",
          bc.figure_mismatch("35 weeks de-risk the cut-over", "3500 users move over"))


def test_figures_grounding(tmp):
    deck = deck_with(tmp, "g-unit", "01 | says: A 35-week plan moves the reports | eye: the number\nVERDICT: pass\n")
    open(os.path.join(deck, "01-s1.html"), "w").write(
        '<html><body><div id="slide"><h1>The plan takes 35 weeks</h1></div></body></html>')
    rc, out = run("verdict", "--deck-dir", deck)
    check("grounding: '35-week' read on a slide that says '35 weeks' is not made up", "recapture" not in out.lower(), out)


def test_structural(tmp):
    import ds_config
    ds = ds_config.load()
    cover = ds.pick_template("cover")
    content = ds.pick_template("content")
    outline = OUTLINE.replace("Message:    Nordwind can cut reporting lag from a day to an hour",
                              "Message:    Nordwind board review, 22 August 2026")
    deck = deck_with(tmp, "s-cover", GOOD.replace("Nordwind can get reports within an hour instead of a day",
                                                    "Nordwind board review, prepared for the board"))
    open(os.path.join(deck, "narrative-outline.md"), "w").write(outline)
    json.dump({"design_system": ds.root, "slides": [
        {"n": 1, "file": "01-cover.html", "template": cover},
        {"n": 2, "file": "02-cost.html", "template": content},
        {"n": 3, "file": "03-plan.html", "template": content}]},
        open(os.path.join(deck, "deck-state.json"), "w"))
    roles = bc.structural_slides(deck)
    declared = cover in ((ds.get("templateRoles") or {}).get("cover") or []) or "cover" in cover.lower()
    check("structural: the cover template is a structural slide", (1 in roles) == declared and 2 not in roles,
          f"{roles} cover={cover}")
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: a cover reading without the brief's date → no automatic mismatch, pass",
          rc == 0 and "01 MISMATCH" not in out and "no figure check" in out and "VERDICT: pass" in out, out)
    rc, out = run("verdict", "--deck-dir", deck, "--mismatch", "1")
    check("verdict: --mismatch still flags a cover", rc == 1 and "01 MISMATCH" in out, out)

    deck = deck_with(tmp, "s-content", GOOD.replace("costs €450k a year to keep running", "is expensive to keep running"))
    json.dump({"design_system": ds.root, "slides": [
        {"n": 1, "file": "01-cover.html", "template": cover},
        {"n": 2, "file": "02-cost.html", "template": content}]},
        open(os.path.join(deck, "deck-state.json"), "w"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: a content slide still gets the figure check", rc == 1 and "02 MISMATCH (no figure" in out, out)

    breathers = [t for t in ((ds.get("templateRoles") or {}).get("breather") or [])
                 if not re.search(r"divider|section", t, re.I)]
    if breathers:
        json.dump({"design_system": ds.root, "slides": [
            {"n": 1, "file": "01-cover.html", "template": cover},
            {"n": 2, "file": "02-cost.html", "template": breathers[0]}]},
            open(os.path.join(deck, "deck-state.json"), "w"))
        rc, out = run("verdict", "--deck-dir", deck)
        check(f"verdict: a breather that is not a divider ({breathers[0]}) keeps the figure check",
              rc == 1 and "02 MISMATCH (no figure" in out, out)


def test_recheck_adds(tmp):
    deck = os.path.join(tmp, "adds")
    os.makedirs(os.path.join(deck, "blind", "r1"))
    json.dump([{"id": "F1", "slide": 1, "kind": "mismatch", "text": "x"},
               {"id": "F2", "slide": 5, "kind": "major", "text": "y"}],
              open(os.path.join(deck, "blind", "r1", "findings.json"), "w"))
    slides = ["01-cover.html", "02-a.html", "05-b.html"]
    adds = bc.recheck_adds(deck, 2, {"02-a.html", "05-b.html"}, slides)
    check("re-check render: an untouched slide with an open finding is added", adds == [("01-cover.html", "F1")], adds)
    check("re-check render: round 1 adds nothing", bc.recheck_adds(deck, 1, {"02-a.html"}, slides) == [])
    check("re-check render: no findings file adds nothing", bc.recheck_adds(deck, 3, {"02-a.html"}, slides) == [])


def waive(deck, *entries):
    json.dump([dict(zip(("check", "slide", "target", "reason", "by"), e)) for e in entries],
              open(os.path.join(deck, "waivers.json"), "w"))


REASON = "the box is labelled in the render and the source; the reading is wrong"


def test_waivers(tmp):
    major = GOOD.replace("   m legend", "   M two hero numbers compete (focal)\n   m legend")
    deck = deck_with(tmp, "w-major", major)
    waive(deck, ("blind.major", "02", "two hero numbers", REASON, "owner"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("waiver: the owner waives a major blind finding (waivers.json, blind.major) → pass, printed WAIVED",
          rc == 0 and "VERDICT: pass" in out and "WAIVED blind.major 02-" in out and "(by owner)" in out, out)
    check("…and the waived finding is not carried into the next round's findings",
          json.load(open(os.path.join(deck, "blind", "r1", "findings.json"))) == [], out)

    deck = deck_with(tmp, "w-short", major)
    waive(deck, ("blind.major", "02", "two hero numbers", "wrong", "owner"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("waiver: a reason under 20 characters is ignored, said so → revise",
          rc == 1 and "VERDICT: revise" in out and "reason under" in out, out)

    deck = deck_with(tmp, "w-stale", major)
    waive(deck, ("blind.major", "02", "an empty middle box", REASON, "owner"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("waiver: a target that matches no finding is reported stale → revise",
          rc == 1 and "matches no blind.major finding" in out, out)

    deck = deck_with(tmp, "w-mismatch", GOOD)
    waive(deck, ("blind.mismatch", "3", "three phases", REASON, "owner"))
    rc, out = run("verdict", "--deck-dir", deck, "--mismatch", "3")
    check("waiver: a mismatch waived on the critic's reading (blind.mismatch) → pass",
          rc == 0 and "WAIVED blind.mismatch" in out, out)

    first = major.replace("VERDICT: pass", "VERDICT: revise")
    deck = deck_with(tmp, "w-recheck", first)
    run("verdict", "--deck-dir", deck)
    os.makedirs(os.path.join(deck, "blind", "r2"), exist_ok=True)
    open(os.path.join(deck, "blind", "r2", "report.md"), "w").write("F1 unresolved | still two numbers\nVERDICT: revise\n")
    waive(deck, ("blind.major", "02", "two hero numbers", REASON, "owner"))
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("waiver: on a re-check, an unresolved finding the owner waived → pass, listed as waived",
          rc == 0 and "waived" in out and "VERDICT: pass" in out, out)

    import waivers
    rep = waivers.apply(deck, None, [{"check": "copy.banned", "slide": "02-slide.html", "text": "leverage",
                                      "severity": "FAIL", "gating": True}])
    check("waiver: qa and the gates skip blind.* waivers (not stale, not applied)",
          not rep["stale"] and not rep["applied"] and not rep["ignored"], rep)

    deck = deck_with(tmp, "w-leak", GOOD.replace("   m legend repeats the axis labels",
                                                 "   m legend repeats the axis labels (02-cost.html line 94 has it)"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("verdict: a report that names slide source is flagged (disputes go in disputes.md)",
          "names slide source" in out and "disputes.md" in out, out)


def test_recheck(tmp):
    first = """01 | says: Nordwind can get reports within an hour instead of a day | eye: the headline
02 | says: The old batch system costs €450k a year to keep running | eye: two equal numbers
   M two hero numbers compete (focal)
03 | says: Three boxes | eye: the three-step flow
   M the title is a label, not a claim (title)
VERDICT: revise
"""

    def setup(name, recheck_report, mismatch=None):
        deck = deck_with(tmp, name, first)
        args = ["verdict", "--deck-dir", deck] + (["--mismatch", mismatch] if mismatch else [])
        run(*args)
        os.makedirs(os.path.join(deck, "blind", "r2"), exist_ok=True)
        open(os.path.join(deck, "blind", "r2", "report.md"), "w").write(recheck_report)
        return deck

    deck = setup("r-pass", "F1 resolved | one hero now\nF2 resolved | the title states the plan\nVERDICT: pass\n")
    prev = json.load(open(os.path.join(deck, "blind", "r1", "findings.json")))
    check("first pass wrote two findings to score", [f["id"] for f in prev] == ["F1", "F2"], prev)
    check("…numbered in slide order", [f["slide"] for f in prev] == [2, 3], prev)
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: every finding resolved → pass (scoped to the findings)",
          rc == 0 and "VERDICT: pass — covers the scored findings" in out, out)

    deck = setup("r-partial", "F1 partial | the second number is smaller but still competes\nF2 resolved | ok\nVERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: a partial can never recompute to pass", rc == 1 and "VERDICT: revise" in out, out)

    # the model mix (tiers.py): the slide whose finding is still open moves up a tier, once
    deck = setup("r-mix", "F1 partial | the second number still competes\nF2 resolved | ok\nVERDICT: pass\n")
    with open(os.path.join(deck, "deck-state.json"), "w") as f:
        json.dump({"runner": "subagents", "models": "mix", "slides": [
            {"n": n, "file": f"{n:02d}-x.html", "visual": "chart", "status": "revised"} for n in (1, 2, 3)]}, f)
    import tiers
    first_run = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")[1]
    run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    now = {n: t["tier"] for n, t in tiers.slide_tiers(deck).items()}
    check("re-check with the model mix on: only the slide still open moves up, and the verdict says so",
          now == {1: "middle", 2: "top", 3: "middle"} and "slide 02 moves up, middle → top" in first_run, (now, first_run))

    deck = setup("r-missing", "F1 resolved | one hero now\nVERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: an unscored finding counts as unresolved",
          rc == 1 and "not scored by the re-check" in out, out)

    deck = setup("r-reg", "F1 resolved | ok\nF2 resolved | ok\nR1 02 M the new card overlaps the footer\nVERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: a major regression → revise", rc == 1 and "REGRESSION 02 M" in out, out)

    os.makedirs(os.path.join(deck, "blind", "r3"), exist_ok=True)
    with open(os.path.join(deck, "blind", "r3", "report.md"), "w") as f:
        f.write("R1 resolved | the card sits above the footer now\nVERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "3", "--recheck")
    check("re-check: a regression carried into the next round (R1) is scored resolved there → pass "
          "(the score line took F ids only, so R1 stayed unresolved at every round)",
          rc == 0 and "not scored" not in out and "VERDICT: pass" in out, out)

    regs = "".join(f"R{k} 0{k % 3 + 1} m small thing {k}\n" for k in range(1, 6))
    deck = setup("r-many", "F1 resolved | ok\nF2 resolved | ok\n" + regs + "VERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: more than three regressions → only three count, said so",
          out.count("REGRESSION") == 3 and "only the first 3 count" in out and rc == 0, out)

    rep = bc.parse_report("F2 — 03 | says: A three-phase migration | eye: the flow\n03 | says: x | eye: y\n"
                          "F4 - 02 | says: two\nVERDICT: pass\n")
    check("re-check line 'F2 — 03 | says: …' parses, with its finding id",
          rep["slides"][3]["finding"] is None and rep["slides"][2]["finding"] == "F4"
          and rep["slides"][2]["says"] == "two", rep)
    deck = setup("r-fline", "F1 resolved | ok\nF3 resolved | ok\nF2 — 03 | says: A three-phase migration keeps "
                 "the cut-over low-risk | eye: the flow\nVERDICT: pass\n", mismatch="3")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: a line 'F2 — 03 | says: …' is read as the re-read of that finding → resolved, pass",
          rc == 0 and "not scored" not in out, out)

    deck = setup("r-mismatch", "F1 resolved | ok\nF2 resolved | ok\nF3 resolved | ok\n"
                 "03 | says: A three-phase migration keeps the cut-over low-risk | eye: the flow\nVERDICT: pass\n",
                 mismatch="3")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("re-check: a re-read mismatch that now matches → resolved, pass", rc == 0, out)
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck", "--mismatch", "3")
    check("re-check: a mismatch still flagged → revise", rc == 1 and "unresolved" in out, out)


def test_ambition(tmp):
    rep = bc.parse_report("03 | says: x | eye: y | ambition: 6\n04 | says: z | eye: w | Ambition 8/10\n")
    check("ambition: the score is parsed from the slide line ('ambition: 6', 'Ambition 8/10')",
          rep["slides"][3]["ambition"] == 6 and rep["slides"][4]["ambition"] == 8, rep)

    deck = deck_with(tmp, "a-pass", scored(GOOD, 7), raw=True)
    rc, out = run("verdict", "--deck-dir", deck)
    check("ambition: every slide at 7 → pass, the mean printed", rc == 0 and "VERDICT: pass" in out
          and "ambition: mean 7.0 over 3" in out, out)

    low = scored(GOOD, 8).replace("eye: €450k in the hero card | ambition: 8", "eye: €450k in the hero card | ambition: 6")
    deck = deck_with(tmp, "a-low", low, raw=True)
    rc, out = run("verdict", "--deck-dir", deck)
    check("ambition: one slide at 6 → revise (default reject under 7), the critic's 'pass' overruled",
          rc == 1 and "VERDICT: revise" in out and "02 REVISE  ambition 6 < 7" in out and "overruled" not in out
          and "the rule's word stands" in out, out)
    f = json.load(open(os.path.join(deck, "blind", "r1", "findings.json")))
    check("ambition: the low score is carried to the re-check as an ambition finding",
          [(x["slide"], x["kind"]) for x in f] == [(2, "ambition")], f)

    deck = deck_with(tmp, "a-mean", scored(GOOD, 6), raw=True)
    rc, out = run("verdict", "--deck-dir", deck)
    check("ambition: a deck mean under 7 → revise, said so", rc == 1 and "mean 6.0" in out
          and "the deck is not passed" in out, out)

    deck = deck_with(tmp, "a-none", GOOD, raw=True)
    rc, out = run("verdict", "--deck-dir", deck)
    check("ambition: a slide line with no score is not passed (fail closed)",
          rc == 1 and "ambition: no score" in out, out)

    waive(deck := deck_with(tmp, "a-waived", low, raw=True), ("blind.ambition", "02", "ambition 6", REASON, "owner"))
    rc, out = run("verdict", "--deck-dir", deck)
    check("ambition: the owner's waiver (blind.ambition) → pass, printed WAIVED",
          rc == 0 and "WAIVED blind.ambition 02-" in out, out)

    deck = deck_with(tmp, "a-recheck", low, raw=True)
    run("verdict", "--deck-dir", deck)
    os.makedirs(os.path.join(deck, "blind", "r2"), exist_ok=True)
    open(os.path.join(deck, "blind", "r2", "report.md"), "w").write("F1 — 02 | ambition: 6\nVERDICT: revise\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("ambition re-check: still 6 from the new render → unresolved, revise",
          rc == 1 and "unresolved" in out and "ambition 6 < 7" in out, out)
    open(os.path.join(deck, "blind", "r2", "report.md"), "w").write("F1 resolved | looks better\nF1 — 02 | ambition: 6\nVERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("ambition re-check: the number beats the critic's word (resolved, but 6) → revise", rc == 1, out)
    open(os.path.join(deck, "blind", "r2", "report.md"), "w").write("F1 — 02 | ambition: 8\nVERDICT: pass\n")
    rc, out = run("verdict", "--deck-dir", deck, "--round", "2", "--recheck")
    check("ambition re-check: 8 from the new render → resolved, pass", rc == 0 and "VERDICT: pass" in out, out)


def test_render(tmp):
    import ds_config
    ds = ds_config.load()
    deck = os.path.join(tmp, "render-deck")
    os.makedirs(deck)
    if os.path.isdir(ds.fonts_dir):
        shutil.copytree(ds.fonts_dir, os.path.join(deck, "fonts"))
    picks = sorted(ds.template_stems())[:3]
    for k, stem in enumerate(picks, 1):
        shutil.copy(os.path.join(ds.templates_dir, stem + ".html"), os.path.join(deck, f"{k:02d}-{stem[3:]}.html"))
    json.dump({"design_system": ds.root, "slides": [{"file": f"{k:02d}-{s[3:]}.html"} for k, s in enumerate(picks, 1)]},
              open(os.path.join(deck, "deck-state.json"), "w"))
    rc, out = run("render", "--deck-dir", deck)
    w, h = ds.canvas
    pngs = bc.pngs_in(os.path.join(deck, "blind", "r1"))
    from PIL import Image
    sizes = {Image.open(p).size for p in pngs}
    check(f"render: {len(picks)} templates of the active pack → EVIDENCE OK at {w // 2}×{h // 2}",
          rc == 0 and len(pngs) == len(picks) and sizes == {(w // 2, h // 2)}, out)
    r1 = os.path.join(deck, "blind", "r1")
    listed = [l for l in out.splitlines() if l.startswith(r1) and l.endswith(".png")]
    check("render: prints every PNG path, one per line, for the spawn prompt, and the next command",
          listed == sorted(bc.pngs_in(r1)) and "GROUP 1 of 1" in out and "verdict --deck-dir" in out, out)
    open(os.path.join(r1, "report.md"), "w").write("01 | says: x | eye: y\nVERDICT: pass\n")
    rc, out = run("render", "--deck-dir", deck)
    check("render: a round that already has a report is refused (exit 2), nothing deleted",
          rc == 2 and "--force" in out and "next round" in out and len(bc.pngs_in(r1)) == len(picks), out)
    rc, out = run("render", "--deck-dir", deck, "--force")
    check("render: --force renders over it", rc == 0 and "EVIDENCE OK" in out, out)
    os.remove(os.path.join(r1, "report.md"))
    first = os.path.join(deck, f"01-{picks[0][3:]}.html")
    with open(first, encoding="utf-8") as f:
        html = f.read()
    with open(first, "w", encoding="utf-8") as f:
        f.write(html.replace("</body>", "<!-- edited --></body>"))
    rc, out = run("evidence", os.path.join(deck, "blind", "r1"))
    check("render: a slide edited after the render → stale", rc == 1 and "stale" in out, out)


def main():
    no_browser = "--no-browser" in sys.argv
    with tempfile.TemporaryDirectory() as tmp:
        test_evidence(tmp)
        test_verdict(tmp)
        test_dates()
        test_grounding(tmp)
        test_figures()
        test_spawn_paths(tmp)
        test_figures_grounding(tmp)
        test_recheck(tmp)
        test_recheck_adds(tmp)
        test_structural(tmp)
        test_waivers(tmp)
        test_ambition(tmp)
        if no_browser:
            print("SKIP  render (--no-browser)")
        else:
            test_render(tmp)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
