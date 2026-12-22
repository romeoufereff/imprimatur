#!/usr/bin/env python3
"""trace_check.py: what the slides claim, looked up in the deck's sources. Standard library
only; the deck is written here."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trace_check  # noqa: E402

results = []

NOTES = """# Source notes
- Retention is **124 %** over twelve months (report p.3).
- The programme runs 35 weeks; the pilot is weeks 4–8 and the board meets in Q4 2026.
- A first release takes 3-5 days.
- The head of operations: “We stopped porting fixes by hand,” in July 2026.

## Assumptions for the business case
- Run cost falls to €450k a year.

## Facts
- 12 FTE run the platform today.
"""
TABLES = """| Stage | Proposed headcount |
|---|---|
| Build | 17 FTE |

| Team | Tickets |
|---|---|
| Support | 1,200 |
"""


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[:500]}"))


class Pack:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


def deck(tmp, name, slides, sources=True):
    d = os.path.join(tmp, name)
    os.makedirs(os.path.join(d, "Input"))
    if sources:
        open(os.path.join(d, "Input", "source-notes.md"), "w", encoding="utf-8").write(NOTES)
        open(os.path.join(d, "Input", "source-tables.md"), "w", encoding="utf-8").write(TABLES)
    for i, body in enumerate(slides, 1):
        open(os.path.join(d, f"{i:02d}-s.html"), "w", encoding="utf-8").write(
            f"<html><body><div id='slide'>{body}<span id='page-number'>{i}</span></div></body></html>")
    return d


def texts(rows):
    return sorted((r["slide"][:2], r["text"]) for r in rows)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        good = deck(tmp, "good", [
            "<h1>124% retention</h1><p>35 weeks, a pilot in Week 6, board in Q4.</p>",
            "<p>First release in 5 days</p><blockquote>“We stopped porting fixes by hand”</blockquote>"
            "<p>01</p><p>02</p><p>1200 tickets, 12 FTE</p>",
        ])
        # 2026-12-14 (game-studio example deck): a short month name and a day marker were reported
        # with no source; a month or a day the notes do not hold still is
        days = deck(tmp, "days", ["<p>Jul 2026: the head of operations. Back on day 7.</p>",
                                  "<p>Sept 2026, and day 9</p>"])
        open(os.path.join(days, "Input", "source-notes.md"), "a", encoding="utf-8").write("- Day-7 return 46 % against a genre benchmark of 28 %.\n")
        r = trace_check.trace(days, Pack())
        check("a short month name is the source's month (Jul 2026 = July 2026), and 'day 7' is the source's Day-7, not the figure 7",
              ("01", "Jul 2026") not in texts(r["no_source"]) and not any(t[0] == "01" for t in texts(r["no_source"])), texts(r["no_source"]))
        check("a month and a day the sources do not hold are still reported (Sept 2026, day 9)",
              ("02", "Sept 2026") in texts(r["no_source"]) and any(t[0] == "02" and "9" in t[1] for t in texts(r["no_source"])), texts(r["no_source"]))
        r = trace_check.trace(good, Pack())
        check("figures, a week inside a source range, the end of '3-5 days', a shorter date and a "
              "quote are all found; step numbers are not values",
              not r["no_source"] and not r["no_label"] and r["values"] >= 8, r)

        # 2026-12-22 (first real client deck): a day and month with no year read as the bare figure 29, so
        # any other 29 in the notes hid a date that was not in them
        def dated(name, notes, slides, brief=None):
            d = deck(tmp, name, slides)
            open(os.path.join(d, "Input", "source-notes.md"), "w", encoding="utf-8").write(notes)
            if brief:
                open(os.path.join(d, "deck-brief.md"), "w", encoding="utf-8").write(brief)
            r = trace_check.trace(d, Pack())
            return texts(r["no_source"]), [x["kind"] for x in r["no_source"]], texts(r["no_label"])

        got, kinds, _ = dated("date-gone", "- 29 systems were counted in July.\n",
                              ["<p>Issued 29 July</p>", "<p>Signed July 29, 2026</p>", "<p>The 29th of July</p>"])
        check("a date the notes do not hold is reported as a date, though they hold a 29 and a July",
              got == [("01", "29 July"), ("02", "July 29, 2026"), ("03", "29th of July")] and set(kinds) == {"date"}, (got, kinds))
        got, _, _ = dated("date-forms", "- The request was issued on 29 July 2026 (request.pdf p. 1).\n- Sprint 28 September – 2 October.\n- Live since January 2026.\n",
                          ["<p>29 July</p><p>Jul 29</p><p>29 JULY 2026</p>", "<p>July 29th, 2026</p><p>29.07.2026</p><p>2026-07-29</p>",
                           "<p>29/07/2026 and 07/29/2026</p><p>July 2026</p>", "<p>30 September</p><p>28 Sept – 2 Oct</p><p>29–30 Sep</p>",
                           "<p>Live since Jan 26</p><p>Jan '26</p>", "<p>2026</p><div><b>29</b></div><div>July</div>"])
        check("one date, however it is written, a day inside a source range, 'Jan 26' for January 2026, a bare year "
              "and a day set apart from its month are all found", not got, got)
        got, _, _ = dated("date-more", "- Issued 29 July.\n- The pilot runs 3–5 March 2027.\n",
                          ["<p>29 July 2025</p>", "<p>6 March 2027</p>", "<p>29 August</p>"])
        check("a date that says more than the source, a day outside its range and another month are reported",
              got == [("01", "29 July 2025"), ("02", "6 March 2027"), ("03", "29 August")], got)
        got, _, _ = dated("date-not", "- 12 teams joined in March, 40 % of them in May.\n- It covers 24 hours, 7 days; release 1.15.2.\n- 5 systems may stop; 50 of 50 agreed.\n",
                          ["<p>In March 12 teams joined</p><p>In May 40 % of them</p>", "<p>24/7 cover, release 1.15.2</p>",
                           "<p>5 may stop</p><p>50/50 agreed</p><p>Work starts in July</p>"])
        check("a count after a month, 'may' the verb, 24/7, 50/50, a version and a month alone are no dates",
              not any(t in ("March 12", "May 40", "5 may", "24/7", "50/50") for _, t in got)
              and not any("July" in t or "1.15" in t for _, t in got), got)
        got, _, _ = dated("date-brief", "- Nothing dated.\n", ["<p>Board meeting, 14 January 2027</p>", "<p>15 January 2027</p>"],
                          brief="# Brief\nOccasion: board meeting on 14 January 2027\n")
        check("the date the user gave at intake (deck-brief.md) has a source; another day has none",
              got == [("02", "15 January 2027")], got)
        _, _, lab = dated("date-label", "## Proposed dates\n- Go-live 1 March 2027.\n", ["<p>Go-live 1 March</p>", "<p>Go-live 1 March, proposed</p>"])
        check("a date the notes give as proposed needs the label on the slide", lab == [("01", "1 March")], lab)

        bad = deck(tmp, "bad", [
            "<h1>131 % retention</h1><p>Done by Week 40, W12.</p>",
            "<p>“Nobody ever ported a fix by hand”</p><p>35 % of teams, €450 saved</p>",
        ])
        r = trace_check.trace(bad, Pack())
        got = texts(r["no_source"])
        check("a figure, two week markers and a quote the sources do not hold are each listed by slide",
              {("01", "131 %"), ("01", "Week 40"), ("01", "W12"), ("02", "Nobody ever ported a fix by hand")}
              <= set(got), got)
        check("35 % is not 35 weeks, and €450 is not €450k",
              ("02", "35 %") in got and ("02", "€450") in got, got)

        tentative = deck(tmp, "tentative", [
            "<p>Run cost €450k a year</p>",
            "<p>Run cost €450k a year (assumption)</p>",
            "<p>Build team of 17 FTE</p>",
            "<p>Build team of 17 FTE, proposed</p><p>12 FTE today</p>",
        ])
        r = trace_check.trace(tentative, Pack())
        check("a value under an 'Assumptions' heading or a 'Proposed' column with no label on its slide "
              "is listed; a labelled one and a plain fact are not",
              texts(r["no_label"]) == [("01", "€450k"), ("03", "17 FTE")] and not r["no_source"], r)
        check("… naming the source line", any(x["source"].startswith("source-notes.md:") for x in r["no_label"]), r)
        r = trace_check.trace(tentative, Pack({"trace.labelWords": ["indicative"]}))
        check("the pack's trace.labelWords replaces the list: nothing in these sources says 'indicative'",
              not r["no_label"] and r["labels"] == ["indicative"], r)

        p = subprocess.run([sys.executable, os.path.join(HERE, "trace_check.py"), "--deck-dir", bad],
                           capture_output=True, text=True)
        check("report only: unsourced values still exit 0, and the report says so",
              p.returncode == 0 and "no source" in p.stdout and "report only" in p.stdout, p.stdout + p.stderr)
        p = subprocess.run([sys.executable, os.path.join(HERE, "trace_check.py"), "--deck-dir", bad, "--json"],
                           capture_output=True, text=True)
        check("--json carries the same findings", p.returncode == 0 and json.loads(p.stdout)["no_source"], p.stdout)
        none = deck(tmp, "none", ["<p>124 %</p>"], sources=False)
        out = "\n".join(trace_check.format_report(trace_check.trace(none, Pack())))
        check("a deck with no sources says so instead of listing every number", "nothing to trace" in out, out)
        p = subprocess.run([sys.executable, os.path.join(HERE, "trace_check.py"), "--deck-dir", none + "-gone"],
                           capture_output=True, text=True)
        check("a missing deck folder is a usage error", p.returncode == 2, p.returncode)

    plugin = os.path.dirname(HERE)
    for rel in ("roles/brand-audit.md", "skills/imprimatur/references/phase-5-6-audit-revision.md"):
        with open(os.path.join(plugin, rel), encoding="utf-8") as f:
            check(f"{rel} runs it", "trace_check.py" in f.read())

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
