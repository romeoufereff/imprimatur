#!/usr/bin/env python3
"""
The part of references/motion.md that the motion director needs for this deck.

    motion_guide.py --deck-dir D            the sections this deck needs, then an index of the rest
    motion_guide.py --section "NAME" […]    those sections (or bold-led topics), whole
    motion_guide.py --index                 every section and topic, with its size
    motion_guide.py --deck-dir D --card     the motion card (references/motion-card.md) with this deck's numbers:
                                            how to label a slide, how to write a scene; --part labels | scene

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
CARD = os.path.join(os.path.dirname(GUIDE), "motion-card.md")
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


# What a personality asks of whoever labels a slide or writes a scene; the numbers beside it are the pack's own.
CHARACTER = {
    "corporate": "Clear and even. Marks grow and are drawn, words fade; nothing calls for attention but the order.",
    "premium": "Slow and spare. Fewer parts, longer holds; one thing at a time, and never a flourish.",
    "playful": "Light and quick. Shapes may pop into place and small rows run; the point still waits for its hold.",
    "energetic": "Fast and hard. Short beats, tight rows, strong arrivals; at most one big gesture a slide.",
}


def card(deck, part=None):
    """The card with the numbers the choreographer will use for this deck."""
    sys.path.insert(0, HERE)
    import choreograph
    from ds_config import load
    ds = load(None, deck_dir=deck)
    if not ds.motion_enabled():
        return None
    m = ds.motion()
    lang = choreograph.language_of(m)
    text = _read(CARD)
    head, body = text.split("## This deck", 1)
    body = "## This deck" + body
    for key, val in (("name", lang["name"]), ("character", CHARACTER[lang["name"]]), ("ease", lang["ease"]), ("move", lang["move"]),
                     ("base", f"{lang['baseMs'] / 1000:g}"), ("stagger", f"{max(0.1, lang['staggerMs'] / 1000):g}"),
                     ("hold", f"{min(0.5, max(0.3, lang['holdMs'] / 1000 + 0.05)):g}"),
                     ("text", "Shapes may scale as they arrive; words only move and fade." if lang["textScale"] else "Nothing scales but bars that grow: words and shapes move a little and fade.")):
        body = body.replace("{" + key + "}", val)
    allowed = set(m.get("allowedEffects") or [])
    from motion_labels import FX
    gone = [e for e in FX if allowed and e not in allowed and e != "trace"]
    if gone:
        body = body.replace("\n\n## labels", f"\nThis pack does not play {', '.join(f'`{e}`' for e in gone)}: the script takes the nearest it has.\n\n## labels", 1)
    parts = re.split(r"(?m)^(?=## )", body)
    if part:
        parts = [p for p in parts if p.startswith("## This deck") or p.startswith(f"## {part}")]
    return "".join(parts).rstrip() + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--deck-dir", default=os.environ.get("DECK"))
    ap.add_argument("--section", nargs="+", metavar="NAME")
    ap.add_argument("--index", action="store_true")
    ap.add_argument("--card", action="store_true", help="the motion card with this deck's numbers")
    ap.add_argument("--part", choices=("labels", "scene"), help="with --card: one half of it")
    a = ap.parse_args(argv)
    if a.card:
        if not a.deck_dir or not os.path.isdir(a.deck_dir):
            ap.error("--card needs --deck-dir D (the deck folder)")
        text = card(a.deck_dir, a.part)
        print(text if text else "this deck's pack plays no motion: nothing to label", end="" if text else "\n")
        return 0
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
