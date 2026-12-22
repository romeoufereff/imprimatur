#!/usr/bin/env python3
"""
Traceability: is every figure, week marker and quote on the slides in the deck's sources?

    trace_check.py --deck-dir D [--json]

Reads each slide's visible text (as fact_record.py reads it) and looks every value up in
`D/Input/source-notes.md` and `D/Input/source-tables.md`. It reports:

  no source   a figure, a week marker (Week 12, W3, weeks 4–6) or a quoted string of two words
              or more that neither file holds. A figure matches across a unit one side leaves
              out ("35" and "35 weeks"), never across two units or a magnitude (450 is not 450k);
              a date matches a source date that says as much or more ("Q4" in "Q4 2026"). A day and
              month is one date in any order or spelling ("29 July", "July 29th", "29.07.2026"), never
              the bare figure 29, and a day inside a source's range is in it. The dates in
              `D/deck-brief.md` count as the user's word. A month alone ("in July") is not looked up.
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


# A day and month, or a month and year: read as one date before the figure pattern sees its numbers.
# On the first real client deck (2026-12-22) "29 July" was read as the figure 29, and another 29 in the
# notes hid that the date was not in them. Lower case only for a full month name that is no other word.
_MON = (r"(?:JANUARY|FEBRUARY|MARCH|APRIL|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER|"
        r"JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEPT|SEP|OCT|NOV|DEC|"
        r"[Jj]anuary|[Ff]ebruary|March|[Aa]pril|[Jj]une|[Jj]uly|[Aa]ugust|[Ss]eptember|[Oo]ctober|[Nn]ovember|[Dd]ecember|"
        r"Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)(?![A-Za-z])\.?")
_DAY = r"(?:3[01]|[12]\d|0?[1-9])(?!\d)(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s(?:19|20)\d{2}(?![\w])|\s['’]\d{2}(?![\w]))"
_TO = r"\s?(?:[–—-]|to|and|&)\s?"
DM_RE = re.compile(rf"(?<![\w.,/€$£-])(?:(?P<d0>{_DAY})(?:\s(?P<m0>{_MON}))?{_TO})?(?P<d1>{_DAY})\s(?:of\s)?(?P<m1>{_MON})(?P<y1>{_YEAR})?")
MD_RE = re.compile(rf"(?<!\w)(?P<m1>{_MON})\s(?P<d0>{_DAY})(?!\s?(?:%|[/:]\d|[.,]\d))(?:{_TO}(?P<d1>{_DAY})(?![\w%]))?(?P<y1>{_YEAR})?(?![\w%])")
MY_RE = re.compile(rf"(?<!\w)(?P<m1>{_MON})(?P<y1>{_YEAR})")
ISO_RE = re.compile(r"(?<!\d)(?P<y>(?:19|20)\d{2})-(?P<m>0[1-9]|1[0-2])-(?P<d>0[1-9]|[12]\d|3[01])(?!\d)")
NUM_RE = re.compile(r"(?<![\w/.])(?P<a>\d{1,2})(?P<s>[/.])(?P<b>\d{1,2})(?P=s)(?P<y>(?:19|20)\d{2})(?![\w/])")
# words that can follow a date; any other lower-case word after "March 12" may make it a count
_AFTER_DATE = set("a an and as at by for from in into is it on or our the then to until was we when where will with".split())


def _mon(text):
    return [m[:3] for m in MONTHS].index(text[:3].lower()) + 1


def _yr(text):
    if not text:
        return None
    n = int(re.sub(r"\D", "", text))
    return n if n > 99 else 2000 + n


def dates_in(text):
    """([{display, ends, days, unsure}], the text with those dates blanked). `ends`: the dates it
    names, each a set of (day, month, year) readings, None for a part it does not say; `days`:
    every day it covers (a range holds the days between its ends); `unsure`: it may be a count."""
    out = []

    def take(rx, read):
        nonlocal text
        def one(m):
            got = read(m)
            if got is None:
                return m.group(0)
            ends, unsure = got
            days = set().union(*ends)
            if len(ends) == 2:
                (d0, m0, y), (d1, m1, _) = [next(iter(e)) for e in ends]
                k = (m0, d0)
                while k < (m1, d1) and len(days) < 400:
                    days.add((k[1], k[0], y))
                    k = (k[0], k[1] + 1) if k[1] < 31 else (k[0] + 1, 1)
            out.append({"at": m.start(), "display": m.group(0).strip(), "ends": ends, "days": days, "unsure": unsure})
            return " " * len(m.group(0))
        text = rx.sub(one, text)

    def day(t):
        return int(re.match(r"\d+", t).group(0))

    def iso(m):
        return [{(int(m["d"]), int(m["m"]), int(m["y"]))}], False

    def numeric(m):
        a, b, y = int(m["a"]), int(m["b"]), int(m["y"])
        reads = {(d, mo, y) for d, mo in ((a, b), (b, a)) if 1 <= mo <= 12 and 1 <= d <= 31}
        return ([reads], False) if reads else None

    def dm(m):
        m1, y = _mon(m["m1"]), _yr(m["y1"])
        ends = [{(day(m["d1"]), m1, y)}]
        if m["d0"]:
            ends.insert(0, {(day(m["d0"]), _mon(m["m0"]) if m["m0"] else m1, y)})
        return ends, False

    def md(m):
        m1, y = _mon(m["m1"]), _yr(m["y1"])
        nxt = re.match(r"\s([a-z]+)", text[m.end():])
        ends = [{(day(m["d0"]), m1, y)}]
        if m["d1"]:
            ends.append({(day(m["d1"]), m1, y)})
        elif not y and int(day(m["d0"])) > 12:
            ends[0].add((None, m1, 2000 + day(m["d0"])))          # "Jan 26" may be January 2026
        return ends, bool(nxt and not y and nxt.group(1) not in _AFTER_DATE)

    take(ISO_RE, iso)
    take(NUM_RE, numeric)
    take(DM_RE, dm)
    take(MD_RE, md)
    take(MY_RE, lambda m: ([{(None, _mon(m["m1"]), _yr(m["y1"]))}], False))
    return sorted(out, key=lambda d: d["at"]), text


def _date_known(reads, days):
    """One reading of a slide's date is held by a source date that says as much or more."""
    return any(all(w is None or w == h for w, h in zip(r, s)) for r in reads for s in days)


def label_words(ds):
    words = (ds.get("trace.labelWords") if ds is not None else None) or DEFAULT_LABELS
    return [str(w).strip() for w in words if str(w).strip()]


def labels_in(text, words):
    return [w for w in words if re.search(r"(?<!\w)" + re.escape(w) + r"s?(?!\w)", text, re.I)]


def values_in(text, days=None, dates=None):
    """([(display, norm)] figures, [(display, [week numbers])] week markers) in one text. Day
    markers ("day 7", "Day-7") and dates ("29 July") are taken out of the figures the same way,
    into `days` and `dates` when given."""
    text = text.replace(fr.MARK, "")
    found, text = dates_in(text)
    if dates is not None:
        dates.extend(found)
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
            day_marks, dates = [], []
            figures, weeks = values_in(line, day_marks, dates)
            covered, days = set(), set()
            for _, ns in weeks:
                covered.update(range(min(ns), max(ns) + 1))     # "weeks 4–8" holds week 6
            for _, ns in day_marks:
                days.update(range(min(ns), max(ns) + 1))
            lines.append({"where": f"{name}:{no}", "figures": figures, "weeks": covered, "days": days,
                          "dates": set().union(*(d["days"] for d in dates)) if dates else set(),
                          "tentative": bool(labels_in(context, words))})
    brief = os.path.join(deck_dir, "deck-brief.md")
    if found and os.path.isfile(brief):          # the occasion's date is the user's word, not a source's
        with open(brief, encoding="utf-8", errors="replace") as f:
            for no, line in enumerate(f, 1):
                dates = dates_in(line)[0]
                if dates:
                    lines.append({"where": f"deck-brief.md:{no}", "figures": [], "weeks": set(), "days": set(),
                                  "dates": set().union(*(d["days"] for d in dates)), "tentative": bool(labels_in(line, words))})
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
        whole = " ".join(slide["chunks"]).replace(fr.MARK, " ")
        labelled = bool(labels_in(whole, words))
        months = {_mon(m.group(1)) for m in MONTH_RE.finditer(whole)}
        seen = set()

        def judge(kind, display, hits):
            report["values"] += 1
            if not hits:
                report["no_source"].append({"slide": name, "kind": kind, "text": display})
            elif not labelled and kind != "quote" and all(h["tentative"] for h in hits):
                report["no_label"].append({"slide": name, "kind": kind, "text": display,
                                           "source": hits[0]["where"]})

        for chunk in slide["chunks"]:
            day_marks, dates = [], []
            figures, weeks = values_in(chunk, day_marks, dates)
            for date in dates:
                for reads in date["ends"]:
                    key = ("date", tuple(sorted(reads, key=str)))
                    if key in seen:
                        continue
                    seen.add(key)
                    hits = [ln for ln in sources["lines"] if _date_known(reads, ln["dates"])]
                    if not hits and date["unsure"]:      # "In March 12 teams joined": the count, if the sources hold it
                        hits = _figure_hits(str(next(d for d, _, _ in reads if d)), str(next(d for d, _, _ in reads if d)), sources)
                    judge("date", date["display"], hits)
            for display, numbers in day_marks:
                for n in numbers:
                    if ("day", n) not in seen:
                        seen.add(("day", n))
                        judge("day", display, [ln for ln in sources["lines"] if n in ln["days"]])
            for display, norm in figures:
                if ("figure", norm) not in seen:
                    seen.add(("figure", norm))
                    # a year alone, or a day set apart from its month (a date tile), is in the source's date
                    part = int(display) if re.fullmatch(r"\d{1,2}|(?:19|20)\d{2}", display) else None
                    judge("figure", display, _figure_hits(display, norm, sources) or (part and [
                        ln for ln in sources["lines"]
                        if any(part == y or (part == d and m in months) for d, m, y in ln["dates"])]))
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
