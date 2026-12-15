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
