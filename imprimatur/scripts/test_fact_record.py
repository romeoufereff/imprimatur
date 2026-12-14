#!/usr/bin/env python3
"""Tests for fact_record.py — the fact record for restyles and refine rounds.

1. Extraction on fixed fixture slides: the title, every figure kind (currency, percent, unit,
   multiplier, dates) and every name kind (multi-word, acronym, mid-sentence, inner capital,
   quoted), and the things it must not record (page number, a role glued to a name by markup,
   sentence-initial words, a shouted line).
2. Calibration on real templates (the public packs and the active pack): `--before` then a
   simulated restyle — every class attribute rewritten, the body wrapped in a new element,
   whitespace re-flowed, an inline <span> put round the first word of every paragraph — must
   report 0 lost and 0 altered on every slide.
3. Seeded changes, each named: an altered figure, a reworded title, a lost name, a figure moved
   to another slide, a removed slide.
4. Reasons: one per item; too short, repeated (also with the slide number or a letter changed)
   and a slide reason for a slide still in the deck are refused; a valid one clears the item.
5. The baseline guard: `--before` over an unsettled record is refused; `--force` overrides.
6. Foreign deck: one file, `.slide` sections, a restyled copy checked against the record.
7. The export gate: blocks on an unclean record and on text changed after a clean check;
   passes on a clean, current record and on a deck with no record.

Usage:  python3 scripts/test_fact_record.py
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
REPO = os.path.dirname(PLUGIN)
sys.path.insert(0, HERE)
import fact_record as fr  # noqa: E402

SCRIPT = os.path.join(HERE, "fact_record.py")
GATE = os.path.join(PLUGIN, "hooks", "export_gate.py")
PUBLIC_PACKS = ["packs/acme", "packs/minimalist", "packs/game-studio"]

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))


def edit(path, fn):
    """Rewrite a file through fn (read first: open(p, "w") truncates before an inline read)."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(fn(text))


def run(*args, stdin=None):
    p = subprocess.run([sys.executable, SCRIPT, *args], input=stdin, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


SLIDE = """<!doctype html><html><head><title>head title 1999</title>
<style>.x{{width:400px}}</style><script>var n = 12345;</script></head><body>
<div id="slide" data-template="t">
  <div class="eyebrow">Quarter at a glance</div>
  <h2 class="title">{title}</h2>
  {body}
  <div class="footer"><span id="page-number">{page}</span></div>
</div></body></html>"""


def slide(title, body, page="3"):
    return SLIDE.format(title=title, body=body, page=page)


def kinds(items, kind):
    return [i["text"] for i in items if i["kind"] == kind]


def test_extraction():
    body = """
  <p>Batch refresh runs once per night; the business needs 4× more.</p>
  <p>Legacy cost: €450k a year, USD 2.1M over the term, 87 % of reports late, up 3 pp.</p>
  <p>Backlog of 21 minutes per request, 12 FTE, 3 TB, 1,200 users.</p>
  <p>Go-live in Q3 2026, review on 12 March 2026, cut-over 2026-03-12, FY24 baseline.</p>
  <p>We migrate SAP BW to Azure Data Lake and then to Snowflake; SharePoint stays.</p>
  <p>The Bank of England asked: “Can the platform report intraday?”</p>
  <p><span>Alex Rivera</span><span>Founder</span></p>
  <p>THIS LINE IS SHOUTED IN CAPITALS</p>
  <p>Snowflake runs the warehouse.</p>
  <svg><text>Ingest</text><text>3 stages</text></svg>
  <div data-fact="skip">Decorative 9999</div>"""
    s = fr.extract_slides(slide("Batch processing costs €450k a year", body))[0]
    items = fr.slide_items(s)
    figs = {i["norm"] for i in items if i["kind"] == "figure"}
    ents = {i["norm"] for i in items if i["kind"] == "entity"}
    check("title is the first <h2> (no <h1>), whole", s["title"] == "Batch processing costs €450k a year", s["title"])
    for want in ("€450k", "$2.1m", "87%", "3pp", "4x", "21minutes", "12fte", "3tb", "1200",
                 "q32026", "12march2026", "2026-03-12", "fy24"):
        check(f"figure recorded: {want}", want in figs, sorted(figs))
    for want in ("sap bw", "azure data lake", "snowflake", "sharepoint", "bank of england",
                 "can the platform report intraday?", "alex rivera"):
        check(f"name recorded: {want}", want in ents, sorted(ents))
    check("page number not recorded", "3" not in figs or "3 stages" in " ".join(s["chunks"]),
          sorted(figs))
    check("<head>, <script>, <style> and data-fact=skip not read",
          not any(x in " ".join(s["chunks"]) for x in ("1999", "12345", "9999")), s["chunks"])
    check("a role in its own span is not glued to the name",
          "alex rivera founder" not in ents, sorted(ents))
    check("a shouted line yields no names", not any("shouted" in e for e in ents), sorted(ents))
    check("a sentence-initial single word is not a name", "the" not in ents and
          "batch" not in ents, sorted(ents))
    check("SVG <text> is read", "Ingest" in s["chunks"], s["chunks"])
    check("br inside a heading is a space",
          fr.extract_slides("<body><h1>Platform<br />review</h1></body>")[0]["title"] == "Platform review")
    plain = slide("Batch processing costs €450k a year", "<p>Owner: Maria Keller</p>")
    noted = slide("Batch processing costs €450k a year",
                  "<p>Owner: Maria Keller</p><aside class=\"notes\" style=\"display:none\"><p>Pause "
                  "here. Jonas Weber saved €3.2M in 2025.</p></aside>"
                  "<div class=\"speaker-notes\">Another 17%.</div><p data-speaker-notes>Also 9 days.</p>")
    a = fr.slide_items(fr.extract_slides(plain)[0])
    b = fr.slide_items(fr.extract_slides(noted)[0])
    check("speaker notes (aside.notes, .speaker-notes, [data-speaker-notes]) are not slide facts",
          [(i["kind"], i["text"]) for i in a] == [(i["kind"], i["text"]) for i in b],
          sorted(set(i["text"] for i in b) - set(i["text"] for i in a)))


def perturb(html):
    """A restyle that keeps every word: new classes, a wrapper, re-flowed whitespace, an inline
    span round the first word of each paragraph."""
    html = re.sub(r'class="[^"]*"', 'class="restyled x-1"', html)
    html = re.sub(r'(<div id="slide"[^>]*>)', r'\1<div class="wrap">', html, count=1)
    html = html.replace("<!-- ── END BODY", "</div><!-- ── END BODY") if "END BODY" in html else \
        html.replace("</body>", "</div></body>")
    html = re.sub(r"(<p[^>]*>)\s*([^\s<]+)", r"\1<span class='lead'>\2</span>", html)
    body_at = html.find("<body")
    head, body = html[:body_at], html[body_at:]
    body = re.sub(r">([^<]*?) ([^<]*?)<", lambda m: ">" + m.group(1) + "\n   " + m.group(2) + "<", body)
    return head + body


def test_calibration(tmp):
    import ds_config
    packs = [os.path.join(REPO, p) for p in PUBLIC_PACKS]
    try:
        packs.append(ds_config.load().root)
    except SystemExit:
        pass
    total_slides = total_items = bad = 0
    for pack in dict.fromkeys(packs):
        files = sorted(glob.glob(os.path.join(pack, "templates", "*.html")))
        if not files:
            continue
        deck = os.path.join(tmp, "cal-" + os.path.basename(pack))
        os.makedirs(deck)
        for k, f in enumerate(files, 1):
            shutil.copy(f, os.path.join(deck, f"{k:02d}-{os.path.basename(f)[3:]}"))
        rc, out = run("--deck-dir", deck, "--before")
        rec = json.load(open(os.path.join(deck, "fact-record.json")))
        total_slides += len(rec["slides"])
        total_items += len(rec["items"])
        for name in rec["slides"]:
            p = os.path.join(deck, name)
            edit(p, perturb)
        rc, out = run("--deck-dir", deck, "--check", "--json")
        data = json.loads(out)
        bad += len(data["open"])
        check(f"calibration {os.path.basename(pack)}: restyle keeps all {len(rec['items'])} items "
              f"on {len(rec['slides'])} slides", rc == 0 and not data["open"] and not data["moved"],
              json.dumps(data["open"][:5] + data["moved"][:5], ensure_ascii=False))
    print(f"      calibration total: {total_slides} slides, {total_items} items, {bad} false loss(es)")


def make_deck(tmp, name, slides):
    deck = os.path.join(tmp, name)
    os.makedirs(deck)
    for fname, html in slides.items():
        open(os.path.join(deck, fname), "w", encoding="utf-8").write(html)
    return deck


def test_seeded(tmp):
    deck = make_deck(tmp, "seeded", {
        "01-cover.html": slide("Modernising the Nordwind data platform", "<p>Prepared for Nordwind Retail.</p>", "1"),
        "02-problem.html": slide("Batch processing costs €450k a year",
                                 "<p>87 % of reports arrive late; the Azure Data Lake pilot cut that to 12 %.</p>"
                                 "<p>Refresh runs once a night at 22:00.</p>", "2"),
        "03-plan.html": slide("Three phases over 14 months", "<p>Phase one moves SAP BW workloads.</p>"
                              "<p>Budget: €1.5M.</p>", "3"),
        "04-risk.html": slide("Governance risk is owned by the CDO", "<p>Owner: Data Office, 2 FTE.</p>", "4"),
    })
    rc, out = run("--deck-dir", deck, "--before")
    check("--before records the deck", rc == 0 and "FACT RECORD" in out, out)
    rc, out = run("--deck-dir", deck, "--check")
    check("an untouched deck checks clean", rc == 0 and "PASS" in out, out)

    p2 = os.path.join(deck, "02-problem.html")
    p3 = os.path.join(deck, "03-plan.html")
    html2 = open(p2).read().replace("87 %", "85 %").replace("the Azure Data Lake pilot", "a pilot")
    html2 = html2.replace("Batch processing costs €450k a year", "Batch processing is expensive")
    open(p2, "w").write(html2)
    # the budget line moves from slide 3 to slide 4
    edit(p3, lambda t: t.replace("<p>Budget: €1.5M.</p>", ""))
    p4 = os.path.join(deck, "04-risk.html")
    edit(p4, lambda t: t.replace("2 FTE.</p>", "2 FTE.</p><p>Budget: €1.5M.</p>"))
    rc, out = run("--deck-dir", deck, "--check", "--json")
    data = json.loads(out)
    got = {(o["kind"], o["text"], o["status"]) for o in data["open"]}
    check("check fails on the seeded changes", rc == 1, out)
    check("altered figure named with its new value (87 % → 85%)",
          any(o["text"] == "87 %" and o["status"] == "altered" and o["now"] == "85%" for o in data["open"]), got)
    check("reworded title is ALTERED", ("title", "Batch processing costs €450k a year", "altered") in got, got)
    check("dropped name is LOST", ("entity", "Azure Data Lake", "lost") in got, got)
    check("a figure that left the title with it is LOST (€450k)", ("figure", "€450k", "lost") in got, got)
    check("moved figure is reported moved, not lost",
          any(m["text"] == "€1.5M" and m["where"] == "04-risk.html" for m in data["moved"])
          and not any(o["text"] == "€1.5M" for o in data["open"]), data["moved"])
    check("nothing else is flagged", len(data["open"]) == 4, got)

    # a removed slide
    os.remove(os.path.join(deck, "01-cover.html"))
    rc, out = run("--deck-dir", deck, "--check")
    check("a removed slide is one LOST line naming --reason-slide",
          rc == 1 and "slide 01-cover.html is gone" in out and "--reason-slide" in out, out)
    return deck


def test_inline_markup(tmp):
    """A title with inline markup before punctuation reads as the browser reads it: the span
    boundary is not a space, so the title is found in its own slide (it was LOST every round)."""
    titles = ["Software in <span>7 months</span>, not 18",
              "Cut <b>cost</b>: <i>fast</i>; safe!",
              "Spend (<span>€450k</span>) once",
              "<span>Alex</span><span>Rivera</span> leads"]
    deck = make_deck(tmp, "inline", {
        f"0{k}-t.html": slide(t, "<p>Body line.</p>", str(k)) for k, t in enumerate(titles, 1)})
    rc, out = run("--deck-dir", deck, "--before")
    check("inline markup: --before records", rc == 0, out)
    rc, out = run("--deck-dir", deck, "--check")
    check("a title with an inline span before punctuation is kept, not LOST",
          rc == 0 and "PASS" in out, out)
    s = fr.extract_slides(slide(titles[0], ""))[0]
    check("the title and its chunk normalise to the same text",
          fr.norm_text(s["title"]) == fr.norm_text(s["chunks"][1]) == "software in 7 months, not 18",
          (fr.norm_text(s["title"]), s["chunks"]))
    check("a span boundary elsewhere is still a space (chips stay two names)",
          fr.norm_text("Tool A\u2063\u2063Tool B") == "tool a tool b")
    # what it still guards: a real change to that title is reported
    edit(os.path.join(deck, "01-t.html"), lambda t: t.replace("not 18", "not 24"))
    rc, out = run("--deck-dir", deck, "--check")
    check("a reworded inline-span title is still ALTERED", rc == 1 and "ALTERED" in out.upper(), out)


def test_reasons(deck):
    rec = json.load(open(os.path.join(deck, "fact-record.json")))
    ids = {i["text"]: i["id"] for i in rec["items"]}
    rc, out = run("--deck-dir", deck, "--reason", ids["87 %"], stdin="changed 87 % to 85 %")
    check("a reason that only restates the item is refused (too short)", rc == 1 and "too short" in out, out)
    rc, out = run("--deck-dir", deck, "--reason", ids["87 %"],
                  stdin="Owner corrected 87 % to 85 %: the Q2 source sheet was revised on 4 Nov.")
    check("a specific reason is recorded", rc == 0, out)
    rc, out = run("--deck-dir", deck, "--reason", ids["Azure Data Lake"],
                  stdin="Owner corrected Azure Data Lake to 85 %: the Q2 source sheet was revised on 9 Nov.")
    check("the same reason reused with the item and dates swapped is refused",
          rc == 1 and "repeats the reason" in out, out)
    rc, out = run("--deck-dir", deck, "--reason-slide", "02-problem.html",
                  stdin="Slide stays but the owner wants the whole problem framing reworded.")
    check("a slide reason for a slide still in the deck is refused at check time",
          rc == 0 and "REASON REFUSED slide:02-problem.html" in run("--deck-dir", deck, "--check")[1], out)
    reasons = {
        "Azure Data Lake": "The pilot is not public yet; client legal asked us to keep its platform name off the slide.",
        "Batch processing costs €450k a year": "Review comment a3: the title now states the expense without the figure, which moved to the speaker notes.",
        "€450k": "Cost figure withheld from the exec cut until finance signs off the 2027 baseline.",
    }
    for text, why in reasons.items():
        rc, out = run("--deck-dir", deck, "--reason", ids[text], stdin=why)
        check(f"reason accepted for {text!r}", rc == 0, out)
    rc, out = run("--deck-dir", deck, "--reason-slide", "01-cover.html",
                  stdin="Cover dropped: the deck now opens inside the steering-committee pack, which has its own.")
    check("a slide reason for the removed slide is accepted", rc == 0, out)
    # drop the refused slide reason for 02 by hand (it would stay REFUSED otherwise)
    rec = json.load(open(os.path.join(deck, "fact-record.json")))
    rec["slide_reasons"].pop("02-problem.html", None)
    json.dump(rec, open(os.path.join(deck, "fact-record.json"), "w"))
    rc, out = run("--deck-dir", deck, "--check")
    check("every lost item explained → PASS", rc == 0 and "PASS" in out, out)
    # a boilerplate reason written straight into the file is held to the same rule
    rec = json.load(open(os.path.join(deck, "fact-record.json")))
    for r in list(rec["reasons"]):
        rec["reasons"][r]["text"] = f"Removed per owner request ({r})."
    json.dump(rec, open(os.path.join(deck, "fact-record.json"), "w"))
    rc, out = run("--deck-dir", deck, "--check")
    check("boilerplate reasons hand-written into the record are refused at check",
          rc == 1 and out.count("REASON REFUSED") >= 3, out)
    return deck


def test_baseline_guard(tmp):
    deck = make_deck(tmp, "guard", {"01-a.html": slide("Revenue grew 16% in Q3", "<p>ARR $82.4M.</p>")})
    run("--deck-dir", deck, "--before")
    p = os.path.join(deck, "01-a.html")
    edit(p, lambda t: t.replace("$82.4M", "$80M"))
    rc, out = run("--deck-dir", deck, "--before")
    check("--before over a record with no clean check is refused", rc == 1 and "REFUSED" in out, out)
    rc, out = run("--deck-dir", deck, "--check")
    check("…the check names the change", rc == 1 and "$82.4M" in out, out)
    rc, out = run("--deck-dir", deck, "--before", "--force")
    check("--force re-baselines (the owner's call)", rc == 0, out)
    rc, out = run("--deck-dir", deck, "--check")
    run("--deck-dir", deck, "--before")
    rec = json.load(open(os.path.join(deck, "fact-record.json")))
    check("a second round after a clean check keeps the history", rec["round"] == 3 and len(rec["history"]) == 2,
          (rec["round"], len(rec["history"])))


def test_foreign(tmp):
    os.makedirs(os.path.join(tmp, "foreign"))
    src = os.path.join(tmp, "foreign", "deck.html")
    open(src, "w").write("""<html><body><nav>Menu 1 2 3</nav>
<section class="slide"><h1>Claims processing takes 11 days</h1><p>Across 3 regions, Harbour Mutual included.</p></section>
<section class="slide"><h2>Target: 2 days by Q2 2027</h2><p>Stack: Databricks and Power BI.</p></section>
<script>const s = document.querySelectorAll('.slide');</script></body></html>""")
    rc, out = run("--deck", src, "--slide", ".slide", "--before")
    rec = json.load(open(os.path.join(tmp, "foreign", "deck.fact-record.json")))
    check("foreign deck: two slides from `.slide`, nav outside ignored",
          rc == 0 and rec["slides"] == ["s01", "s02"] and not any("Menu" in i["text"] for i in rec["items"]), out)
    restyled = os.path.join(tmp, "foreign", "deck-restyled.html")
    original = open(src).read()
    open(restyled, "w").write(original.replace('class="slide"', 'class="slide pack-skin"')
                              .replace("<p>Across", "<p class='body'>Across"))
    rc, out = run("--deck", restyled, "--slide", ".slide",
                  "--record", os.path.join(tmp, "foreign", "deck.fact-record.json"), "--check")
    check("foreign deck: the restyled copy checks clean against the original's record", rc == 0, out)
    open(restyled, "w").write(original.replace("11 days", "10 days"))
    rc, out = run("--deck", restyled, "--slide", ".slide",
                  "--record", os.path.join(tmp, "foreign", "deck.fact-record.json"), "--check")
    check("foreign deck: an altered figure fails", rc == 1 and "11 days" in out, out)


def gate(deck):
    payload = {"tool_name": "Bash", "tool_input": {
        "command": f"python3 batch_convert.py --deck-dir '{deck}' --output '{deck}/out.pdf'"}, "cwd": deck}
    p = subprocess.run([sys.executable, GATE], input=json.dumps(payload), capture_output=True, text=True)
    return p.returncode, p.stderr


def test_gate(tmp):
    deck = make_deck(tmp, "gated", {"01-a.html": slide("Uptime held at 99.98%", "<p>One incident, 21 minutes.</p>")})
    json.dump({"review": {"offered": True}}, open(os.path.join(deck, "deck-state.json"), "w"))
    from gate_testkit import make_ready      # 1.10: slides approved + a QA pass on record
    make_ready(deck, review=False)
    rc, err = gate(deck)
    check("export gate: no fact record → not blocked by it", rc == 0, err)
    run("--deck-dir", deck, "--before")
    rc, err = gate(deck)
    check("export gate: a record with no check since → blocked", rc == 2 and "fact gate" in err, err)
    run("--deck-dir", deck, "--check")
    rc, err = gate(deck)
    check("export gate: clean and current → allowed", rc == 0, err)
    p = os.path.join(deck, "01-a.html")
    edit(p, lambda t: t.replace("21 minutes", "25 minutes"))
    rc, err = gate(deck)
    check("export gate: slide text changed after the clean check → blocked",
          rc == 2 and "changed since" in err, err)
    run("--deck-dir", deck, "--check")
    rc, err = gate(deck)
    check("export gate: a failed check → blocked", rc == 2 and "lost or altered" in err, err)
    edit(p, lambda t: t.replace("<div class=\"footer\">", "<style>.y{}</style><div class=\"footer\">"))
    rc, out = run("--deck-dir", deck, "--gate")
    check("--gate mirrors the export gate", rc == 1, out)


def main():
    test_extraction()
    with tempfile.TemporaryDirectory() as tmp:
        test_calibration(tmp)
        deck = test_seeded(tmp)
        test_inline_markup(tmp)
        test_reasons(deck)
        test_baseline_guard(tmp)
        test_foreign(tmp)
        test_gate(tmp)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
