#!/usr/bin/env python3
"""The blind critic in one model call: every still of the deck in, one report out.

The critic needs no tools: its brief (roles/blind-crit.md, unchanged) says that it sees pictures
and nothing else. As an agent it pays for a whole agent's start and for every picture again on
each turn. Here the stills that `measure --look` wrote go into one call at half size (960 × 540,
700 tokens each) and the verdict per slide is derived by the same rule as in blind_crit.py.

    critic.py --deck-dir D --slides slides.json [--model M] [--effort E] [--round 1] [--only 3 7]

Reads D/work/NN/look/*-still.png. Writes D/crit/r<round>/report.md and findings-NN.md (first line
PASS or REVISE, then the critic's lines), which `draw.py --findings` takes. At most 14 slides a call.
Exit 0 when every slide passes, 1 when one goes back, 2 when a slide was not judged (never a pass).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
PLUGIN = os.path.dirname(SCRIPTS)
sys.path[:0] = [HERE, SCRIPTS]
import blind_crit  # noqa: E402
from draw import WORK, ask, find_runner, log, top_model  # noqa: E402

GROUP = 14
NOTE = ("\n\n---\nIn this run the pictures are in the message itself, each after its file name: you have no tools, open "
        "nothing and save nothing. Your answer is the report, in the exact format above, and nothing else.\n")


def judge(rows, slide):
    """(word, lines) of one slide by the verdict rule: a major finding or an ambition under 7 goes back."""
    s = rows.get(slide)
    if not s or s["recapture"] or s["ambition"] is None:
        return "RECAPTURE", [(s or {}).get("recapture") or "the critic gave no line or no score for this slide"]
    major = any(sev == "M" for sev, _ in s["findings"])
    head = f"a viewer says: {s['says']} · the eye lands on: {s['eye']} · ambition {s['ambition']}"
    lines = [head] + [("must change: " if sev == "M" else "better: ") + text for sev, text in s["findings"]]
    if s["ambition"] < blind_crit.AMBITION_MIN:
        lines.append(f"ambition {s['ambition']}: the slide reads as a template; draw what only this message needs")
    return ("REVISE" if major or s["ambition"] < blind_crit.AMBITION_MIN else "PASS"), lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--slides", required=True)
    ap.add_argument("--model", help="default: the strongest of the adapter")
    ap.add_argument("--effort")
    ap.add_argument("--round", type=int, default=1)
    ap.add_argument("--only", nargs="+", type=int)
    a = ap.parse_args(argv)
    runner = find_runner()
    if not runner:
        sys.exit("critic: this agent has no one-call runner; set IMPRIMATUR_ONE_CALL to a command that has one")
    with open(a.slides, encoding="utf-8") as f:
        slides = [s for s in json.load(f) if not a.only or s["n"] in a.only]
    with open(os.path.join(PLUGIN, "roles", "blind-crit.md"), encoding="utf-8") as f:
        system = f.read() + NOTE
    stills = {s["n"]: os.path.join(a.deck_dir, WORK, f"{s['n']:02d}", "look", f"{s['n']:02d}-{s['slug']}-still.png") for s in slides}
    there = [n for n in stills if os.path.isfile(stills[n])]
    rows, reports, failed = {}, [], []
    for i in range(0, len(there), GROUP):
        group = there[i:i + GROUP]
        r = ask(runner, model=a.model or top_model(runner), effort=a.effort, system=system, images=[stills[n] for n in group],
                text=f"Round {a.round}. {len(group)} slides, in the deck's order. Write the report.")
        log(a.deck_dir, ev="call", what="critic", ok=r["ok"], model=r.get("model"), usage=r.get("usage"),
            seconds=r.get("seconds"), slides=group, error=r.get("error"))
        if r["ok"]:
            reports.append(r["text"].strip())
            rows.update(blind_crit.parse_report(r["text"])["slides"])
        else:
            failed.append(r.get("error"))
    out = os.path.join(a.deck_dir, "crit", f"r{a.round}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(reports) + "\n")
    words = {}
    for n in stills:
        words[n], lines = judge(rows, n) if n in there else ("RECAPTURE", ["no still: the slide has not been checked"])
        with open(os.path.join(out, f"findings-{n:02d}.md"), "w", encoding="utf-8") as f:
            f.write(words[n] + "\n" + "\n".join(lines) + "\n")
        print(f"{n:02d} {words[n]}" + (f" · ambition {rows[n]['ambition']}" if n in rows else ""))
    for e in failed:
        print(f"critic: a call failed: {e}", file=sys.stderr)
    log(a.deck_dir, ev="verdict", round=a.round, words={str(k): v for k, v in words.items()},
        ambition={str(n): r["ambition"] for n, r in rows.items() if n in stills})
    return 2 if "RECAPTURE" in words.values() else 1 if "REVISE" in words.values() else 0


if __name__ == "__main__":
    sys.exit(main())
