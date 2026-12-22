#!/usr/bin/env python3
"""
Print only the SLIDE BRIEFs a designer chunk needs from narrative-outline.md.

The outline is 12–26 KB for a real deck and every chunk agent used to `cat` all
of it at boot (2026-09-07 audit) — the other chunks' briefs are pure context
cost to an agent that is forbidden from touching those slides. This prints the
outline's header (framework + arc, so the chunk knows the story it serves) and
then only the requested `## SLIDE N:` blocks.

Usage:
    narrative_brief.py --deck-dir D --slides 6-10        # a range
    narrative_brief.py --deck-dir D --slides 2,5,6       # a list
    narrative_brief.py --deck-dir D --slides 3 --no-arc  # one brief, no header
    narrative_brief.py --deck-dir D --list               # slide numbers + messages only
    narrative_brief.py --deck-dir D --titles             # the titles alone, in order (each
                                                          # brief's Message:) — the titles-only read
    narrative_brief.py --deck-dir D --titles --built     # the same read on the built slides
                                                          # (first <h1>, else <h2>, per slide)

A join is handed to both designers: a brief printed with --slides has every `Join:` and `Carry:` its slide
takes part in, also one that only the neighbour's brief names (join_lines).

Exit 2 if a requested slide has no brief — that is a gap for the orchestrator
to route back to deck-narrative, not one for the designer to fill.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SLIDE_HDR_RE = re.compile(r"^##\s*SLIDE\s+(\d+)\s*:\s*(.*)$", re.I)


def parse_slides(spec):
    out = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.update(range(min(a, b), max(a, b) + 1))
        elif part.isdigit():
            out.add(int(part))
        else:
            sys.exit(f"error: cannot parse --slides part {part!r}")
    return sorted(out)


def split_outline(text):
    """Returns (header_lines, {n: [lines]}, order)."""
    header, briefs, order, cur = [], {}, [], None
    for line in text.splitlines():
        m = SLIDE_HDR_RE.match(line)
        if m:
            cur = int(m.group(1))
            briefs[cur] = [line]
            order.append(cur)
            continue
        if cur is None:
            header.append(line)
        else:
            briefs[cur].append(line)
    return header, briefs, order


# A join (1.16.0) is named on both briefs of its cut: `Join: to 08 · id pilot · <what 07 ends on>` on
# slide 7's, `Join: from 07 · id pilot · <what 08 opens on>` on slide 8's. A line with no from/to is
# the older form, on the arriving slide only. A carried element (`Carry:`) is named the same way.
CUT_FIELDS = ("Carry", "Join")
CUT_RES = {f: re.compile(r"^\s*[-*]?\s*\**" + f + r"\**:\**\s*(.+)$", re.I) for f in CUT_FIELDS}
JOIN_SIDE_RE = re.compile(r"^(from|to)\s+(?:slide\s+)?(\d+)\b[\s·,:;—–-]*", re.I)
JOIN_ID_RE = re.compile(r"^id:?\s+[`\"']?([A-Za-z0-9][\w-]*)[`\"']?[\s·,:;—–-]*", re.I)


def outgoing(value):
    """Is this `Join:` / `Carry:` value the half for the slide being left (`to NN …`)?"""
    m = JOIN_SIDE_RE.match(value.strip())
    return bool(m) and m.group(1).lower() == "to"


def _own_joins(lines, field):
    """The `Join:` (or `Carry:`) lines of one brief: [{dir, id (None when the line names none), text}]."""
    out = []
    for line in (lines or [])[1:]:
        m = CUT_RES[field].match(line)
        if not m or re.match(r"^\W*(none|no|n/a)\b", m.group(1), re.I):
            continue
        rest = m.group(1).strip()
        side = JOIN_SIDE_RE.match(rest)
        rest = rest[side.end():] if side else rest
        jid = JOIN_ID_RE.match(rest)
        rest = rest[jid.end():] if jid else rest
        out.append({"dir": side.group(1).lower() if side else "from", "id": jid.group(1) if jid else None,
                    "text": rest.strip()})
    return out


def join_lines(briefs, n, field="Join"):
    """The joins (or, with field "Carry", the carried elements) slide n takes part in:
    [{dir: from|to, id, text, own}]. A join only the neighbour's
    brief names is handed on (`own` False), and one with no id gets the same default on both
    sides, so the two designers always read one id."""
    out = []
    for d, nb, a, b in (("from", n - 1, n - 1, n), ("to", n + 1, n, n + 1)):
        back = "to" if d == "from" else "from"
        mine = next((j for j in _own_joins(briefs.get(n), field) if j["dir"] == d), None)
        theirs = next((j for j in _own_joins(briefs.get(nb), field) if j["dir"] == back), None)
        if not mine and not theirs:
            continue
        ids = [j["id"] for j in (mine, theirs) if j and j["id"]]
        out.append({"dir": d, "nb": nb, "id": ids[0] if ids else f"{field.lower()}-{a:02d}-{b:02d}",
                    "text": (mine or theirs)["text"], "own": bool(mine), "id_named": bool(mine and mine["id"])})
    return out


def with_joins(briefs, n):
    """Slide n's brief as its designer reads it: every join and carry it takes part in, with its id."""
    lines = "\n".join(briefs[n]).rstrip().splitlines()
    for field, j in [(f, j) for f in CUT_FIELDS for j in join_lines(briefs, n, f)]:
        if j["own"] and j["id_named"]:
            continue
        what = f"{field + ':':<12}{j['dir']} {j['nb']:02d} · id {j['id']} · " + (
            f"the `{field}:` line above; the same id goes on both slides" if j["own"]
            else f"named on slide {j['nb']}'s brief: {j['text']}")
        lines.append(what)
    return lines


def message_of(lines):
    """A brief's Message: line (the title-to-be), else its `## SLIDE N:` heading."""
    for line in lines[1:]:
        m = re.match(r"^\s*Message:\s*(.+)$", line)
        if m:
            return m.group(1).strip().strip('"“”[]').strip()
    return SLIDE_HDR_RE.match(lines[0]).group(2).strip()


def print_titles(deck_dir, built):
    """The titles-only read: do the titles alone, in order, tell the story?"""
    if built:
        from fact_record import deck_slide_files, extract_slides, display
        names = deck_slide_files(deck_dir)
        if not names:
            sys.exit(f"error: no NN-*.html slides in {deck_dir}")
        for name in names:
            html = open(os.path.join(deck_dir, name), encoding="utf-8", errors="replace").read()
            title = extract_slides(html)[0]["title"]
            print(f"{name[:2]}  {display(title) if title else '(no title)'}")
        return 0
    path = os.path.join(deck_dir, "narrative-outline.md")
    if not os.path.isfile(path):
        sys.exit(f"error: {path} not found — has deck-narrative run?")
    _, briefs, order = split_outline(open(path, encoding="utf-8").read())
    for n in order:
        print(f"{n:02d}  {message_of(briefs[n])}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--slides", help="e.g. 6-10 or 2,5,6")
    ap.add_argument("--list", action="store_true", help="Print slide numbers and messages only")
    ap.add_argument("--no-arc", action="store_true", help="Omit the outline header (framework + arc)")
    ap.add_argument("--titles", action="store_true",
                    help="Print only each slide's title-to-be (Message:), in order")
    ap.add_argument("--built", action="store_true",
                    help="With --titles: read the titles from the built NN-*.html slides instead")
    args = ap.parse_args()

    if args.titles:
        return print_titles(os.path.abspath(args.deck_dir), args.built)

    path = os.path.join(os.path.abspath(args.deck_dir), "narrative-outline.md")
    if not os.path.isfile(path):
        sys.exit(f"error: {path} not found — has deck-narrative run?")
    header, briefs, order = split_outline(open(path, encoding="utf-8").read())

    if args.list:
        for n in order:
            first = briefs[n][0]
            print(f"{n:02d}  {SLIDE_HDR_RE.match(first).group(2).strip()}")
        return 0

    if not args.slides:
        sys.exit("error: pass --slides <range|list> or --list")
    wanted = parse_slides(args.slides)
    missing = [n for n in wanted if n not in briefs]

    if not args.no_arc:
        hdr = [l for l in header if l.strip()]
        if hdr:
            print("\n".join(hdr))
            print()
    for n in wanted:
        if n in briefs:
            print("\n".join(with_joins(briefs, n)))
            print()
    if missing:
        print(f"error: no SLIDE BRIEF for slide(s) {', '.join(str(m) for m in missing)} in "
              f"{path} — report this gap to the orchestrator; do not invent a brief.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
