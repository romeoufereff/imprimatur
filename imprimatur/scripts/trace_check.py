#!/usr/bin/env python3
"""
Traceability: is every figure, week marker and quote on the slides in the deck's sources?

    trace_check.py --deck-dir D [--json]

Reads each slide's visible text (as fact_record.py reads it) and looks every value up in
`D/Input/source-notes.md` and `D/Input/source-tables.md`. It reports:

  no source   a figure, a week marker (Week 12, W3, weeks 4–6) or a quoted string of two words
              or more that neither file holds. A figure matches across a unit one side leaves
              out ("35" and "35 weeks"), never across two units or a magnitude (450 is not 450k);
              a date matches a source date that says as much or more ("Q4" in "Q4 2026").
  no label    a value the sources give only as tentative (on its line, in a heading above it or
              in its table's header: proposed, provisional, assumption) on a slide that carries
              none of those words. The pack sets its own list in `trace.labelWords`.
  names       capitalised names the sources never mention, listed on one line to skim.

Report only: it always exits 0 when it ran (2 on a usage error). A person decides — a sum or a
difference the deck worked out is not in any source, and shows here by design. It does not
read speaker notes, images or numbers written as words.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fact_record as fr  # noqa: E402
from blind_crit import figures_match  # noqa: E402

SOURCE_FILES = ("source-notes.md", "source-tables.md")
DEFAULT_LABELS = ["proposed", "provisional", "assumption", "assumed"]

WEEK_RE = re.compile(r"(?<![\w-])(?:[Ww](?:ee)?[Kk]s?\.?\s?|W)(\d{1,2})"
                     r"(?:\s?(?:[–—-]|to)\s?(?:(?:[Ww](?:ee)?[Kk]s?\.?\s?|W))?(\d{1,2}))?(?![\w])")
# "day 7", "Day-7", "days 3–5": a point in a playtest or a schedule, like a week marker — not
# the figure 7 (2026-12-14: "Back on day 7" was reported unsourced against "Day-7 return 46 %")
DAY_RE = re.compile(r"(?<![\w-])[Dd]ays?[\s-]?(\d{1,3})(?:\s?(?:[–—-]|to)\s?(\d{1,3}))?(?![\w])")
# a month is the same month however it is written ("Mar 2027" on a timeline, "March 2027" in the notes)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
MONTH_RE = re.compile(r"\b(" + "|".join(m[:3] + "(?:" + m[3:] + ")?" if len(m) > 3 else m for m in MONTHS) + r"|sept)\.?(?![a-z])", re.I)


def month3(text):
    """Every month name in `text` as its first three letters, lower case ("March 2027" → "mar 2027")."""
    return MONTH_RE.sub(lambda m: m.group(1)[:3].lower(), text or "")


# "3-5 days" holds two numbers; the figure pattern would see only the first
RANGE_RE = re.compile(r"(?<![\w.,\-/])((?:[€$£])?\d{1,3}(?:[.,]\d+)?)\s?[–—-]\s?(?=\d{1,3}(?:[.,]\d+)?(?![\d\-/]))")


def label_words(ds):
    words = (ds.get("trace.labelWords") if ds is not None else None) or DEFAULT_LABELS
    return [str(w).strip() for w in words if str(w).strip()]


def labels_in(text, words):
    return [w for w in words if re.search(r"(?<!\w)" + re.escape(w) + r"s?(?!\w)", text, re.I)]


def values_in(text, days=None):
    """([(display, norm)] figures, [(display, [week numbers])] week markers) in one text. Day
    markers ("day 7", "Day-7") are taken out of the figures the same way, into `days` when given."""
    text = text.replace(fr.MARK, "")
    weeks = [(m.group(0), [int(g) for g in m.groups() if g]) for m in WEEK_RE.finditer(text)]
    rest = WEEK_RE.sub(lambda m: " " * len(m.group(0)), text)     # "Week 12" is not the figure 12
    if days is not None:
        days.extend((m.group(0), [int(g) for g in m.groups() if g]) for m in DAY_RE.finditer(rest))
    rest = DAY_RE.sub(lambda m: " " * len(m.group(0)), rest)      # nor is "day 7" the figure 7
    figures = fr.figures_in(RANGE_RE.sub(r"\1 to ", rest))
    # "01", "02": the numbering of steps and sections, not a value
    return [(d, n) for d, n in figures if not re.fullmatch(r"0\d", d)], weeks


def quotes_in(text):
    out = []
    for m in fr.QUOTE_RE.finditer(text.replace(fr.MARK, "")):
        inner = m.group(1).strip()
        if len(inner.split()) >= 2:
            out.append(inner)
    return out


def _plain(text):
    text = text.replace(fr.MARK, " ")
    text = re.sub(r"(?m)^[ \t]*>[ \t]?", "", text)
    text = re.sub(r"[*_`]", "", text)
    return " ".join(fr.norm_text(text).split())


def read_sources(deck_dir, words):
    """The sources as lines that know their context: each line's values, and whether the line,
    a heading above it or its table's header marks them as tentative."""
    lines, texts, found = [], [], []
    for name in SOURCE_FILES:
        path = os.path.join(deck_dir, "Input", name)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        found.append(name)
        texts.append(text)
        headings, table_head = {}, None
        for no, line in enumerate(text.splitlines(), 1):
            h = re.match(r"^\s*(#{1,6})\s+(.*)", line)
            if h:
                level = len(h.group(1))
                headings = {k: v for k, v in headings.items() if k < level}
                headings[level] = h.group(2)
            if line.lstrip().startswith("|"):
                table_head = table_head or line
            else:
                table_head = None
            context = " ".join([line, table_head or ""] + list(headings.values()))
            day_marks = []
            figures, weeks = values_in(line, day_marks)
            covered, days = set(), set()
            for _, ns in weeks:
                covered.update(range(min(ns), max(ns) + 1))     # "weeks 4–8" holds week 6
            for _, ns in day_marks:
                days.update(range(min(ns), max(ns) + 1))
            lines.append({"where": f"{name}:{no}", "figures": figures, "weeks": covered, "days": days,
                          "tentative": bool(labels_in(context, words))})
    return {"files": found, "lines": lines, "plain": _plain("\n".join(texts))}


def _figure_hits(display, norm, sources):
    is_date = any(rx.fullmatch(display) for rx in fr.DATE_RES)
    words = set(fr.norm_text(month3(display)).split())
    hits = []
    for line in sources["lines"]:
        for d, n in line["figures"]:
            if figures_match(norm, n) or (is_date and words <= set(fr.norm_text(month3(d)).split())):
                hits.append(line)
                break
    return hits


def trace(deck_dir, ds=None):
    words = label_words(ds)
    sources = read_sources(deck_dir, words)
    report = {"sources": sources["files"], "labels": words, "slides": 0, "values": 0,
              "no_source": [], "no_label": [], "names": []}
    names = {}
    for name in fr.deck_slide_files(deck_dir):
        with open(os.path.join(deck_dir, name), encoding="utf-8", errors="replace") as f:
            slide = fr.extract_slides(f.read())[0]
        report["slides"] += 1
        labelled = bool(labels_in(" ".join(slide["chunks"]).replace(fr.MARK, " "), words))
        seen = set()

        def judge(kind, display, hits):
            report["values"] += 1
            if not hits:
                report["no_source"].append({"slide": name, "kind": kind, "text": display})
            elif not labelled and kind != "quote" and all(h["tentative"] for h in hits):
                report["no_label"].append({"slide": name, "kind": kind, "text": display,
                                           "source": hits[0]["where"]})

        for chunk in slide["chunks"]:
            day_marks = []
            figures, weeks = values_in(chunk, day_marks)
            for display, numbers in day_marks:
                for n in numbers:
                    if ("day", n) not in seen:
                        seen.add(("day", n))
                        judge("day", display, [ln for ln in sources["lines"] if n in ln["days"]])
            for display, norm in figures:
                if ("figure", norm) not in seen:
                    seen.add(("figure", norm))
                    judge("figure", display, _figure_hits(display, norm, sources))
            for display, numbers in weeks:
                for n in numbers:
                    if ("week", n) not in seen:
                        seen.add(("week", n))
                        judge("week", display, [ln for ln in sources["lines"] if n in ln["weeks"]])
            quotes = quotes_in(chunk)
            for quote in quotes:
                key = _plain(quote).strip(" .!?,;:")
                if ("quote", key) not in seen:
                    seen.add(("quote", key))
                    judge("quote", quote, [True] if key in sources["plain"] else [])
            for display, norm in fr.entities_in(chunk):
                if " " in display and display not in quotes and _plain(display) not in sources["plain"]:
                    names.setdefault(norm, display)
    report["names"] = sorted(names.values())
    return report


def format_report(r):
    if not r["sources"]:
        return [f"TRACE — no Input/source-notes.md or source-tables.md: nothing to trace "
                f"{r['slides']} slide(s) against."]
    lines = [f"TRACE — {r['slides']} slide(s) against {', '.join(r['sources'])}"]
    for f in r["no_source"]:
        lines.append(f'  no source  {f["slide"]}  {f["kind"]:<6} "{f["text"][:100]}"')
    for f in r["no_label"]:
        lines.append(f'  no label   {f["slide"]}  {f["kind"]:<6} "{f["text"][:60]}" — tentative in '
                     f'{f["source"]}; the slide says none of: {", ".join(r["labels"])}')
    if r["names"]:
        shown = "; ".join(r["names"][:8]) + (" …" if len(r["names"]) > 8 else "")
        lines.append(f"  names not in the sources ({len(r['names'])}): {shown}")
    lines.append(f"{r['values']} value(s) · {len(r['no_source'])} with no source · "
                 f"{len(r['no_label'])} missing a label · report only")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    deck = os.path.abspath(a.deck_dir)
    if not os.path.isdir(deck):
        print(f"no such deck folder: {deck}", file=sys.stderr)
        return 2
    from ds_config import load
    report = trace(deck, load(deck_dir=deck))
    print(json.dumps(report, indent=2, ensure_ascii=False) if a.json else "\n".join(format_report(report)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
