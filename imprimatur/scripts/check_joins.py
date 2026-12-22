#!/usr/bin/env python3
"""
A join, or a carried element, between two slides is marked on both (1.16.0).

A motion deck joins most cuts by subject: slide A ends on a thing, slide B opens on it, and the
designers mark that element on both with the same `data-join="<id>"` (choreograph.py orders the
motion on the marks, story_score.py scores the cut). A carried element is marked the same way with
`data-carry="<id>"`. With one mark missing the join or the carry silently does nothing. qa.py runs this on a whole-deck run of a motion deck, so `check deck` FAILs on it; a chunk
run does not look, because the other half may belong to a designer who is still working.

A mark needs the same id on a slide next to its own. Not findings: an id that runs on over three
or more neighbouring slides; `data-echo` (the bookends); a deck with motion off, where the marks do
nothing; a neighbour that is not built yet; a carried pair marked on both slides that
choreograph.py refuses (another size, another ground …): that is its finding, under its reason.

A half-marked carry FAILs (`carry.half`) although its cut falls back to the deck's own. `check
chunk` already FAILs a marked pair the engine would refuse, so that it is fixed while the slides
can still change; a pair with one half is refused for certain, and it passed only because the
other half belonged to another chunk. Later the motion director can add a mark, but not the element
built the same on both slides. A cut meant to be plain takes one edit: the mark comes off.

    check_joins.py <deck>        # prints the findings; exit 1 when there is one
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gates  # noqa: E402
from narrative_brief import join_lines, split_outline  # noqa: E402

KINDS = (("Join", "join.half", "data-join"), ("Carry", "carry.half", "data-carry"))
DEAD_RE = re.compile(r"<!--.*?-->|<(script|style)\b.*?</\1\s*>", re.S | re.I)


def marks(path, attr):
    """{id: what the element marked with `attr` is, in words} for one slide file."""
    mark_re = re.compile(r"""<([a-zA-Z][\w-]*)\b[^<>]*?\b""" + attr + r"""\s*=\s*["']([^"']+)["'][^<>]*>""")
    with open(path, encoding="utf-8", errors="replace") as f:
        html = DEAD_RE.sub(" ", f.read())
    out = {}
    for m in mark_re.finditer(html):
        text = " ".join(re.sub(r"<[^>]*>", " ", html[m.end():m.end() + 600]).split())[:40]
        out.setdefault(m.group(2), f"<{m.group(1).lower()}>" + (f' "{text}"' if text else ""))
    return out


def deck_row(deck, state):
    """The deck's slides in order, as [(number, file or None when it is not on disk)]."""
    on_disk = {os.path.basename(p) for p in gates.deck_slides(deck, state)}
    row = {int(f[:2]): f for f in on_disk}
    for s in (state or {}).get("slides") or []:
        f, n = s.get("file"), s.get("n")
        n = int(f[:2]) if f and re.match(r"\d\d-", f) else n
        if isinstance(n, int):
            row.setdefault(n, None)
    return sorted(row.items())


def findings(deck, state=None):
    deck = os.path.abspath(deck)
    try:
        state = gates.load_state(deck) if state is None else state
    except gates.GateError:                     # an unreadable deck-state.json is another check's finding
        return []
    if not gates.motion_enabled(state):
        return []
    row = deck_row(deck, state)
    try:
        with open(os.path.join(deck, "narrative-outline.md"), encoding="utf-8") as f:
            briefs = split_outline(f.read())[1]
    except OSError:
        briefs = {}
    return [f for kind in KINDS for f in _half_marked(deck, row, briefs, *kind)]


def _half_marked(deck, row, briefs, field, check, attr):
    have = {n: marks(os.path.join(deck, f), attr) if f else {} for n, f in row}
    out = []
    for k, (n, name) in enumerate(row):
        sides = {"from": row[k - 1] if k else None, "to": row[k + 1] if k + 1 < len(row) else None}
        for i, what in have[n].items():
            if any(s and i in have[s[0]] for s in sides.values()):
                continue
            # which neighbour lacks it: the outline says, else the slide's place in the deck, else either
            mine = join_lines(briefs, n, field)
            named = [j for j in mine if j["id"] == i] or (mine if len(mine) == 1 else [])
            named = named or [{"dir": d} for d, s in sides.items()
                              if s and any(j["id"] == i and j["dir"] != d for j in join_lines(briefs, s[0], field))]
            dirs = {j["dir"] for j in named if sides[j["dir"]]} or {d for d, s in sides.items() if s}
            if any(sides[d][1] is None for d in dirs):
                continue                                    # not built yet: nothing to say
            lacks = [sides[d] for d in ("from", "to") if d in dirs]
            elsewhere = [f for m, f in row if m != n and i in have[m]]
            other = sorted({x for s in lacks for x in have[s[0]]
                            if not any(x in have[m] for m, _f in row if m != s[0])})
            wants = [j["text"] for s in lacks for j in join_lines(briefs, s[0], field) if j["id"] == i and j["text"]] \
                or [j["text"] for j in named if j.get("text")]
            text = (f'{attr}="{i}" is on {name} ({what}) and on no element of '
                    f"{' or '.join(s[1] for s in lacks) or 'a neighbouring slide'}"
                    + (f' (the outline: {wants[0][:120]})' if wants else "")
                    + (f"; it carries `{'`, `'.join(other)}` instead: one id for both" if other else "")
                    + (f"; {', '.join(elsewhere)} has it but is not next to this slide" if elsewhere else "")
                    + f" — mark the element this {field.lower()} names there with the same id, or take this mark off")
            out.append({"check": check, "slide": lacks[0][1] if len(lacks) == 1 else name,
                        "severity": "FAIL", "text": text, "gating": True})
    return out


def main():
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        sys.exit("usage: check_joins.py <deck>")
    found = findings(sys.argv[1])
    for f in found:
        print(f"FAIL  {f['slide']}  {f['text']}")
    print(f"{len(found)} half-marked join(s) or carried element(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
