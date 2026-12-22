#!/usr/bin/env python3
"""
The part of references/motion.md that the motion director needs for this deck.

    motion_guide.py --deck-dir D            the sections this deck needs, then an index of the rest
    motion_guide.py --section "NAME" […]    those sections (or bold-led topics), whole
    motion_guide.py --index                 every section and topic, with its size

motion.md is over 100 KB. The director used to read all of it before its first scene: 40 K tokens,
carried through each of its 60 turns, on decks that hold no library chart, no loop and no
derivation. What a deck needs can be read off its folder, so this prints:

    always                         Vocabulary and variety · One axis per slide · Story recipes ·
                                   Director scenes (its opening and how to read a slide)
    a chart in the outline         Charts
    a chart library in a slide     Charts a library draws at run time
    `Carry:` in the thesis         An element that travels across the cut
    motion.level cinematic         Levels

Nothing is summarised: a section is printed as motion.md has it, and every section or topic left
out is named in the index with the command that prints it.
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GUIDE = os.path.join(os.path.dirname(HERE), "skills", "imprimatur", "references", "motion.md")
SCENES = "Director scenes"
READS = "How a director reads a slide's story"      # the one topic of SCENES every director needs
ALWAYS = ["Vocabulary and variety", "One axis per slide", "Story recipes", SCENES]
HEAD_RE = re.compile(r"^(#{2,4})\s+(.*)$")
TOPIC_RE = re.compile(r"^\*\*(.+?)\*\*", re.S)


def sections(text):
    """[(title, body)] in order: every heading of level 2–4 with the text up to the next one."""
    out, fence = [], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fence = not fence
        m = None if fence else HEAD_RE.match(line)
        if m:
            out.append([m.group(2).strip(), line])
        elif out:
            out[-1][1] += line
    return [(t, b) for t, b in out]


def topics(body):
    """(opening, [(title, text)]): the paragraphs before the first one led by a bold title, then each
    bold-led paragraph with those that follow it."""
    paras = re.split(r"\n{2,}", body.strip("\n"))
    opening, found = [], []
    for p in paras:
        m = TOPIC_RE.match(p)
        if m:
            found.append([" ".join(m.group(1).split()).rstrip("."), p])
        elif found:
            found[-1][1] += "\n\n" + p
        else:
            opening.append(p)
    return "\n\n".join(opening), [(t, b) for t, b in found]


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def needed(deck):
    """The section names (starts of titles) this deck needs, in motion.md's order of use."""
    want = list(ALWAYS)
    outline, thesis = _read(os.path.join(deck, "narrative-outline.md")), _read(os.path.join(deck, "motion-thesis.md"))
    slides = [_read(p) for p in sorted(glob.glob(os.path.join(deck, "[0-9][0-9]-*.html")))]
    library = any(re.search(r"\becharts\b", s, re.I) for s in slides)
    if library or re.search(r"^\W*(?:Visual|Structure)\W*:.*\bchart", outline, re.M | re.I):
        want.append("Charts — ")
    if library:
        want.append("Charts a library draws")
    carries = re.findall(r"^\W*Carry\W*:\W*(.+)$", thesis, re.M | re.I)
    if any(not re.match(r"none\b", c.strip(), re.I) for c in carries) or any("data-carry=" in s for s in slides):
        want.append("An element that travels across the cut")
    try:
        motion = (json.loads(_read(os.path.join(deck, "deck-state.json")) or "{}") or {}).get("motion") or {}
    except ValueError:
        motion = {}
    if isinstance(motion, dict) and motion.get("level") == "cinematic":
        want.append("Levels")
    return want


def find(secs, name):
    """A section, or a topic of any section, whose title starts with (else contains) `name`."""
    pool = [(t, b) for t, b in secs] + [tp for _, b in secs for tp in topics(b)[1]]
    key = name.lower().strip()
    for test in (str.startswith, str.__contains__):
        for t, b in pool:
            if test(t.lower(), key):
                return t, b
    return None


def index(secs, shown=()):
    lines = []
    for t, b in secs:
        if t.startswith(SCENES):
            lines.append(f"- {t}" + (", topic by topic:" if t in shown else f" ({len(b.encode()) / 1024:.1f} KB):"))
            lines += [f"    · {tt} ({len(tb.encode()) / 1024:.1f} KB)" for tt, tb in topics(b)[1]
                      if not (shown and tt.startswith(READS))]
        elif t not in shown:
            lines.append(f"- {t} ({len(b.encode()) / 1024:.1f} KB)")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--deck-dir", default=os.environ.get("DECK"))
    ap.add_argument("--section", nargs="+", metavar="NAME")
    ap.add_argument("--index", action="store_true")
    a = ap.parse_args(argv)
    secs = sections(_read(GUIDE))
    if not secs:
        print(f"motion_guide.py: cannot read {GUIDE}", file=sys.stderr)
        return 3
    if a.section:
        rc = 0
        for name in a.section:
            hit = find(secs, name)
            if hit:
                print(hit[1].rstrip() + "\n")
            else:
                print(f"motion_guide.py: no section or topic named {name!r}: --index lists them", file=sys.stderr)
                rc = 2
        return rc
    if a.index:
        print("\n".join(index(secs)))
        return 0
    if not a.deck_dir or not os.path.isdir(a.deck_dir):
        ap.error("--deck-dir D (the deck folder), --section NAME or --index")
    shown = []
    want = needed(a.deck_dir)
    for t, b in secs:
        if any(t.startswith(w) for w in want):
            shown.append(t)
            if t.startswith(SCENES):
                opening, tps = topics(b)
                b = "\n\n".join([opening] + [tb for tt, tb in tps if tt.startswith(READS)])
            print(b.rstrip() + "\n")
    print("## Not printed: what this deck did not call for\n")
    print('Print one before you use what it covers: `python3 "$PLUGIN/scripts/motion_guide.py" --section "<name>"`.\n')
    print("\n".join(index(secs, shown)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
