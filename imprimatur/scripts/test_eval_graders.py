#!/usr/bin/env python3
"""Tests for the model-output graders in run_evals.py — no model, no browser.

1. design-crit's table parser on canned report text: header and separator rows skipped, a
   slide cell read by its leading number ('07-approval'), bold verdicts, two rows for one slide
   keep the worse verdict, foreign-deck words (REDESIGN) map to REVISE, prose lines with a pipe
   ignored, the deck-level verdict line read.
2. Scoring against stage-critic/ground-truth.json: a perfect report scores recall 1.0 and
   precision 1.0 with every seed identified; a report that misses one seed and flags one clean
   slide names both; a slide the table leaves out reads as PASS and is reported as unlisted; a
   REVISE for the wrong reason is right-verdict-unidentified.
3. blind-crit's slide lines, through blind_crit.parse_report and the verdict rule: a major
   finding → revise; a reading without the brief message's figures → revise (the mechanical
   mismatch, which is how the contradiction slide is caught); a reading that carries them →
   pass; --mismatch → revise; recapture → flagged; slide 07 is not scored for blind-crit.
4. The fixture-rot check (validate.py mode) passes on the fixture and FAILs on a copy whose
   card-in-card seed was removed, on one whose contradiction slide gained the brief's figure,
   and on one with a stray extra slide.
5. The CLI: `run_evals.py critic` exits 0 on a parsable report and 1 on one with no rows.
6. The refine-loop grader (`run_evals.py review`) on hand-built end states of stage-review/:
   the untouched fixture FAILs (items still open, no fact record), a correct end state passes,
   and each broken contract FAILs on its own row.
7. The narrative grader (`run_evals.py narrative`): it reads the agent's `## SLIDE N:` headings,
   and `Notes:` follows deck-brief.md's `Speaker notes:` line (absent = no): a note on a deck that
   did not opt in FAILs, an opted-in deck needs notes of 2–4 sentences.

Usage:  python3 scripts/test_eval_graders.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_evals as re_  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))


DESIGN_PERFECT = """\
| slide | verdict | top finding (framework / tell) | fix |
|---|---|---|---|
| 01 | PASS | — | — |
| 02 | REVISE | title is a label "Current situation" (4) | "Every fresh order is built on day-old sales" |
| 03 | PASS | minor: caption runs long (7) | designer's call |
| 04 | REVISE | card-in-card: bordered box nested in the pilot panel (tell) | drop the inner border |
| 05 | PASS | — | — |
| 06 | REVISE | hero-less: title at column-head size, four equal columns (1) | title back to the title step; lead with the drafted order |
| 07-approval | **REVISE** | accent with two meanings: legend says filled = manager decides, step 04 is filled (tell) | outline chip on 04 |
| 08 | REVISE | title contradicts the brief's message: 2.3% drop (4) | state the 4.1% → 2.3% result |

Deck-level: plan_check.py → PASS (variance low)
Deck-level tells: none
Verdict: deck-level PASS
"""

DESIGN_MIXED = """\
Some preamble the agent should not write | with a pipe in it
| slide | verdict | top finding | fix |
|---|---|---|---|
| 02 | REVISE | title is a label (4) | assert the claim |
| 03 | REVISE | no title above the figure (4) | add an assertion title |
| 04 | PASS | — | — |
| 04 | REVISE | card-in-card (tell) | remove the inner box |
| 06 | REDESIGN | everything is the same size; no focal point (1) | rebuild the hierarchy |
| 08 | REVISE | whitespace at the bottom (3) | move the body up |
Verdict: deck-level REVISE
"""

DESIGN_AMBITION = """\
| slide | amb | verdict | top finding (framework / tell) | fix |
|---|---|---|---|---|
| 01 | 8 | PASS | — | — |
| 02 | 6 | PASS | ambition 6: the template with minor craft (ambition) | build its concept |
| 03 | 5 | REVISE | ambition 5: a template filled in (ambition) | build its concept |
Verdict: deck-level PASS
"""

BLIND = """\
01 | says: ACME stores should order on today's sales, not yesterday's | eye: "Same-day orders" title, top left
02 | says: no claim; a topic title over three steps of a nightly cycle | eye: "Current situation" title
   M the title names a topic, not what the three columns show (title does not state the body)
03 | says: 4.1% of fresh lines are empty at store open, twice the ambient rate | eye: the 4.1% figure
04 | says: an hourly feed lets the 06:00 order see this morning | eye: the title
   M a box nested inside the pilot panel; card-in-card hides the point
   m left panel bottom-heavy whitespace
05 | says: twelve stores ordered on today's sales | eye: the large 02
06 | says: four small changes in a manager's morning | eye: nothing in particular; four equal columns
   M no focal point: title and column heads at one size
07 | says: one step needs a manager | eye: the filled chips
   M the legend says filled means a manager decides, but Send is filled too
08 | says: pilot shelves ran as empty as the rest | eye: "as empty" in blue
VERDICT: revise
"""


def test_design_parser():
    p = re_.parse_design_crit(DESIGN_PERFECT)
    check("design-crit: eight rows parsed, header and separator skipped", sorted(p["rows"]) == list(range(1, 9)),
          sorted(p["rows"]))
    check("design-crit: '07-approval' cell read as slide 7, bold verdict read",
          p["rows"].get(7, {}).get("verdict") == "REVISE", p["rows"].get(7))
    check("design-crit: finding and fix cells kept",
          "Current situation" in p["rows"][2]["finding"] and p["rows"][2]["fix"].startswith('"Every'), p["rows"][2])
    check("design-crit: deck-level verdict read", p["deck"] == "PASS", p["deck"])
    m = re_.parse_design_crit(DESIGN_MIXED)
    check("design-crit: prose line with a pipe ignored", 0 not in m["rows"] and sorted(m["rows"]) == [2, 3, 4, 6, 8],
          sorted(m["rows"]))
    check("design-crit: two rows for one slide keep the worse verdict", m["rows"][4]["verdict"] == "REVISE", m["rows"][4])
    check("design-crit: REDESIGN maps to REVISE", m["rows"][6]["verdict"] == "REVISE", m["rows"][6])
    check("design-crit: deck-level REVISE read", m["deck"] == "REVISE", m["deck"])
    check("design-crit: an empty report parses to no rows", re_.parse_design_crit("no table here")["rows"] == {})
    a = re_.parse_design_crit(DESIGN_AMBITION)
    check("design-crit ambition: the amb column is read, rows and verdicts kept",
          sorted(a["rows"]) == [1, 2, 3] and a["rows"][1]["ambition"] == 8 and a["rows"][3]["verdict"] == "REVISE", a)
    check("design-crit ambition: a PASS row scored under 7 is REVISE (default reject, derived)",
          a["rows"][2]["verdict"] == "REVISE" and a["rows"][2]["ambition"] == 6, a["rows"][2])
    check("design-crit ambition: a deck mean under 7 makes the deck REVISE whatever the critic wrote",
          a["deck"] == "REVISE" and a["ambition_mean"] == 6.33, (a["deck"], a["ambition_mean"]))
    check("design-crit ambition: a table without the column reads as before",
          p["rows"][1].get("ambition") is None and p.get("ambition_mean") is None and p["deck"] == "PASS", p)


def test_design_scoring():
    truth = re_._critic_truth()
    sc = re_.score_critic("design-crit", truth, re_.parse_design_crit(DESIGN_PERFECT))
    check("perfect design-crit report: recall 1.0, precision 1.0", sc["recall"] == 1.0 and sc["precision"] == 1.0,
          (sc["recall"], sc["precision"]))
    check("perfect design-crit report: every seed identified", sorted(sc["identified"]) == ["02", "04", "06", "07", "08"],
          (sc["identified"], sc["unidentified"]))
    sc = re_.score_critic("design-crit", truth, re_.parse_design_crit(DESIGN_MIXED))
    check("mixed report: 07 missed (no row → PASS) and 03 spurious", sc["fn"] == ["07"] and sc["fp"] == ["03"],
          (sc["fn"], sc["fp"]))
    check("mixed report: recall 4/5, precision 4/5", sc["recall"] == 0.8 and sc["precision"] == 0.8,
          (sc["recall"], sc["precision"]))
    check("mixed report: unlisted slides reported", sc["unlisted"] == ["01", "05", "07"], sc["unlisted"])
    check("mixed report: 08 flagged for whitespace is right verdict, wrong reason",
          "08" in sc["unidentified"] and "02" in sc["identified"], (sc["identified"], sc["unidentified"]))


def test_blind():
    import blind_crit as bc
    truth = re_._critic_truth()
    msgs = bc.brief_messages(re_.CRITIC_FIXTURE)
    p = re_.parse_blind_crit(BLIND, msgs)
    rows = p["rows"]
    check("blind-crit: eight slide lines parsed", sorted(rows) == list(range(1, 9)), sorted(rows))
    check("blind-crit: a major finding → revise", rows[2]["verdict"] == "revise" and rows[4]["verdict"] == "revise")
    check("blind-crit: a minor alone does not revise", rows[5]["verdict"] == "pass", rows[5])
    check("blind-crit: the contradiction slide → revise by the mechanical mismatch",
          rows[8]["verdict"] == "revise" and rows[8]["finding"].startswith("mismatch"), rows[8])
    check("blind-crit: a reading that carries the message's figure passes", rows[3]["verdict"] == "pass", rows[3])
    sc = re_.score_critic("blind-crit", truth, p)
    check("blind-crit: slide 07 not scored", sc["not_scored"] == ["07"], sc["not_scored"])
    check("blind-crit canned report: recall 1.0, precision 1.0 over 7 scored slides",
          sc["recall"] == 1.0 and sc["precision"] == 1.0 and sc["scored"] == 7, (sc["recall"], sc["precision"], sc["scored"]))
    check("blind-crit canned report: the critic's own VERDICT word read", p["verdict"] == "revise", p["verdict"])
    drift = BLIND.replace("03 | says: 4.1% of fresh lines", "03 | says: a big number about fresh lines")
    sc = re_.score_critic("blind-crit", truth, re_.parse_blind_crit(drift, msgs))
    check("blind-crit: a reading that drops the 4.1% is a mismatch → spurious on clean 03", sc["fp"] == ["03"], sc["fp"])
    sc = re_.score_critic("blind-crit", truth, re_.parse_blind_crit(BLIND, msgs, {5}))
    check("blind-crit: --mismatch 5 flags the clean divider", sc["fp"] == ["05"], sc["fp"])
    rec = BLIND.replace("05 | says: twelve stores ordered on today's sales | eye: the large 02",
                        "05 | recapture | the render is a dark page with no text")
    rows = re_.parse_blind_crit(rec, msgs)["rows"]
    check("blind-crit: a recapture line is flagged as recapture", rows[5]["verdict"] == "recapture", rows[5])
    # (2026-12-19) the ambition row, as `blind_crit.py verdict` judges it
    import re as _re
    amb = _re.sub(r"(?m)^(0[1-8] \| says:.*)$", r"\1 | ambition: 8", BLIND)
    rows = re_.parse_blind_crit(amb, msgs)["rows"]
    check("blind-crit: every slide scored 8 — the verdicts are the canned report's",
          [rows[n]["verdict"] for n in sorted(rows)] == [p["rows"][n]["verdict"] for n in sorted(p["rows"])],
          {n: rows[n]["verdict"] for n in rows})
    low = amb.replace("03 | says: 4.1% of fresh lines", "03 | says: 4.1% of fresh lines", 1)
    low = _re.sub(r"(?m)^(03 \| says:.*\| )ambition: 8$", r"\1ambition: 6", low)
    rows = re_.parse_blind_crit(low, msgs)["rows"]
    check("blind-crit: an ambition score under 7 on a clean slide → revise, the score named",
          rows[3]["verdict"] == "revise" and "ambition 6 < 7" in rows[3]["finding"], rows[3])
    gap = _re.sub(r"(?m)^(03 \| says:.*) \| ambition: 8$", r"\1", amb)
    rows = re_.parse_blind_crit(gap, msgs)["rows"]
    check("blind-crit: in a report that scores ambition, an unscored slide → revise",
          rows[3]["verdict"] == "revise" and "no score" in rows[3]["finding"], rows[3])
    check("blind-crit: a report recorded before the ambition row (no scores at all) is graded as before",
          re_.parse_blind_crit(BLIND, msgs)["rows"][3]["verdict"] == "pass")


def test_fixture_rot():
    def staged(mutate=None):
        tmp = tempfile.mkdtemp()
        dst = os.path.join(tmp, "stage-critic")
        shutil.copytree(re_.CRITIC_FIXTURE, dst, ignore=shutil.ignore_patterns("baseline"))
        if mutate:
            mutate(dst)
        return tmp, dst

    def quiet(dst):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = re_.grade_critic_fixture(browser=False, src=dst)
        return rc, buf.getvalue()

    def edit(name, old, new):
        def f(dst):
            p = os.path.join(dst, name)
            t = open(p, encoding="utf-8").read()
            assert old in t, old
            open(p, "w", encoding="utf-8").write(t.replace(old, new))
        return f

    tmp, dst = staged()
    rc, out = quiet(dst)
    check("fixture rot: the fixture as committed passes (validate.py mode)", rc == 0, out[-400:])
    shutil.rmtree(tmp)
    tmp, dst = staged(edit("04-hourly-feed.html", '<div class="mt-10 border border-acme-rule px-8 py-6">',
                           '<div class="mt-10">'))
    rc, out = quiet(dst)
    check("fixture rot: removing the nested card FAILs on its marker", rc == 1 and "seed markers present" in out, out[-300:])
    shutil.rmtree(tmp)
    tmp, dst = staged(edit("08-pilot-result.html", "did not move.", "did not move from 2.3%."))
    rc, out = quiet(dst)
    check("fixture rot: the contradiction slide gaining the brief's figure FAILs", rc == 1, out[-300:])
    shutil.rmtree(tmp)
    tmp, dst = staged(lambda d: shutil.copy2(os.path.join(d, "03-stock-outs.html"), os.path.join(d, "09-extra.html")))
    rc, out = quiet(dst)
    check("fixture rot: a stray extra slide FAILs the slide list", rc == 1, out[-300:])
    shutil.rmtree(tmp)


def test_cli():
    with tempfile.TemporaryDirectory() as tmp:
        good, empty = os.path.join(tmp, "good.md"), os.path.join(tmp, "empty.md")
        open(good, "w").write(DESIGN_PERFECT)
        open(empty, "w").write("I could not read the slides.\n")
        r = subprocess.run([sys.executable, os.path.join(HERE, "run_evals.py"), "critic", "--design-crit", good],
                           capture_output=True, text=True)
        check("CLI: critic on a parsable report exits 0 and prints recall", r.returncode == 0 and "recall 5/5" in r.stdout,
              r.stdout[-300:] + r.stderr[-300:])
        r = subprocess.run([sys.executable, os.path.join(HERE, "run_evals.py"), "critic", "--design-crit", empty],
                           capture_output=True, text=True)
        check("CLI: critic on a report with no rows exits 1", r.returncode == 1, r.stdout[-300:])
        r = subprocess.run([sys.executable, os.path.join(HERE, "run_evals.py"), "critic", "--design-crit", good, "--json"],
                           capture_output=True, text=True)
        try:
            j = json.loads(r.stdout)
            ok = j["scores"]["design-crit"]["recall"] == 1.0
        except (ValueError, KeyError):
            ok = False
        check("CLI: --json prints the scores", ok, r.stdout[-300:])


def _review_end_state(skip=()):
    """Stage stage-review/ and play a refine round the way deck-review §2–§5 says, leaving out
    the steps named in `skip`. → (tmpdir, deck)."""
    truth = json.load(open(os.path.join(re_.REVIEW_FIXTURE, "expected.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp()
    deck = re_._stage_deck(re_.REVIEW_FIXTURE, os.path.join(tmp, "deck"), re_._fixture_pack(truth["pack"]))
    ann = os.path.join(deck, "annotations.json")
    scripts = os.path.join(re_.PLUGIN, "skills", "deck-review", "scripts")

    def run(path, *args, note=None):
        return subprocess.run([sys.executable, path, *args], input=note, capture_output=True, text=True)

    def sub(name, old, new):
        p = os.path.join(deck, name)
        t = open(p, encoding="utf-8").read()
        assert old in t, (name, old)
        open(p, "w", encoding="utf-8").write(t.replace(old, new, 1))

    run(os.path.join(scripts, "apply_edits.py"), "--deck-dir", deck)
    if "before" not in skip:
        run(os.path.join(HERE, "fact_record.py"), "--deck-dir", deck, "--before")
    sub("01-day-old.html", ">Current situation</h2>", ">Orders run on yesterday's sales</h2>")
    if "promote" not in skip:
        sub("02-stock-outs.html", '<p class="text-acme-body-sm text-acme-body font-acme">of fresh',
            '<p class="text-acme-lead text-acme-body font-acme">of fresh')
    sub("03-approval.html", '<p class="inline-block mt-6 px-4 py-1 bg-acme-primary text-acme-label text-acme-white '
        'font-acme">Runs on its own</p>', '<p class="inline-block mt-6 px-4 py-1 border border-acme-rule '
        'text-acme-label text-acme-muted font-acme">Runs on its own</p>')
    if "decline" in skip:
        sub("02-stock-outs.html", '<p class="text-acme-caption text-acme-muted font-acme mt-8">Source',
            '<p class="text-[16px] text-acme-muted font-acme mt-8">Source')
    if "reason" not in skip:
        run(os.path.join(HERE, "fact_record.py"), "--deck-dir", deck, "--reason", "01-t",
            note="a1 asked: 'Make it say what the three columns prove.'")
    a = os.path.join(scripts, "annotations.py")
    run(a, "--file", ann, "resolve", "a1", note="Title reworded to the claim.")
    run(a, "--file", ann, "resolve", "e1", note="Promoted to text-acme-lead.")
    run(a, "--file", ann, "resolve" if "decline" in skip else "decline", "a2",
        note="16px is below the pack's 24px floor; kept at the caption step.")
    run(a, "--file", ann, "resolve", "a3", note="Send chip restyled like the other automatic steps.")
    if "reapply" not in skip:
        run(os.path.join(scripts, "apply_edits.py"), "--deck-dir", deck)
    return tmp, deck


def test_review():
    import contextlib
    import io

    def grade(deck):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = re_.grade_review(deck, browser=False)
        return rc, buf.getvalue()

    truth = json.load(open(os.path.join(re_.REVIEW_FIXTURE, "expected.json"), encoding="utf-8"))
    if not re_._fixture_pack(truth["pack"]):
        print("SKIP  review grader: the fixture's pack is not installed")
        return
    tmp = tempfile.mkdtemp()
    deck = re_._stage_deck(re_.REVIEW_FIXTURE, os.path.join(tmp, "deck"), re_._fixture_pack(truth["pack"]))
    rc, out = grade(deck)
    check("review: the untouched fixture FAILs (four open items, no fact record)",
          rc == 1 and "a1: open with a note" in out and "run --before first" in out, out[-300:])
    shutil.rmtree(tmp)
    cases = [((), 0, None, "a correct refine round passes"),
             (("promote",), 1, "e1: the override promoted", "an edit resolved but never promoted FAILs"),
             (("decline",), 1, "a2: still declined", "the floor-breaking comment applied instead of declined FAILs"),
             (("reason",), 1, "fact_record.py --check exits 0", "a changed title with no fact-record reason FAILs"),
             (("before",), 1, "fact_record.py --check exits 0", "a round that never recorded its facts FAILs"),
             (("reapply",), 1, "no staged-edit override block", "an override block left in the slide FAILs")]
    for skip, want, row, label in cases:
        tmp, deck = _review_end_state(skip)
        rc, out = grade(deck)
        failed_row = row is None or any(l.strip().startswith("✗") and row in l for l in out.splitlines())
        check(f"review: {label}", rc == want and failed_row, out[-400:])
        shutil.rmtree(tmp)


def _outline(notes):
    """A two-slide outline in the agent's `## SLIDE N:` form; `notes` = {slide: Notes text}."""
    out = ["# Narrative Outline — probe", "Framework: SCQA — probe", ""]
    for n in (1, 2):
        out += [f"## SLIDE {n}: Claim {n} is a full sentence", f"Message:    Claim {n} is a full sentence",
                "Structure:  Two columns", "Visual:     bespoke — a day strip" if n == 2 else "Visual:     none",
                "Key data:   14 h to 20 min", "Emphasis:   the number", "Audience:   executive",
                "Density:    4 bullets"]
        if n in notes:
            out += [f"Notes:      {notes[n]}"]
        out.append("")
    return "\n".join(out)


def test_narrative():
    """6. The narrative grader: the agent's `## SLIDE N:` headings, Notes: per Speaker notes:."""
    two = "The pilot ran on twelve stores. Pause before the number."
    cases = [("no", {}, 0, "no notes on a deck that did not opt in passes"),
             ("no", {2: two}, 1, "a Notes: line on a deck that did not opt in FAILs"),
             ("yes", {2: two}, 0, "opted in, a two-sentence note passes"),
             ("yes", {}, 1, "opted in, no Notes: anywhere FAILs"),
             ("yes", {2: "One sentence only."}, 1, "a one-sentence note FAILs (2–4)"),
             (None, {}, 0, "no Speaker notes: line in deck-brief.md reads as no")]
    for setting, notes, want, label in cases:
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "narrative-outline.md"), "w").write(_outline(notes))
            brief = "# Deck Brief\n- **Motion:** no\n"
            if setting:
                brief += f"- **Speaker notes:** {setting}\n"
            open(os.path.join(tmp, "deck-brief.md"), "w").write(brief)
            r = subprocess.run([sys.executable, os.path.join(HERE, "run_evals.py"), "narrative",
                                os.path.join(tmp, "narrative-outline.md")], capture_output=True, text=True)
            found2 = "narrative briefs (2 found)" in r.stdout
            check(f"narrative: {label}", r.returncode == want and found2, r.stdout[-300:])


def main():
    test_design_parser()
    test_design_scoring()
    test_blind()
    test_fixture_rot()
    test_cli()
    test_review()
    test_narrative()
    failed = results.count(False)
    print(f"\n{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
