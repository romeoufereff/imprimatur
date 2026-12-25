#!/usr/bin/env python3
"""The deck's contract in one model call, and the split into what one-call drawing needs.

    contract.py author --deck-dir D [--model M] [--effort E] [--repairs 2]
    contract.py split  --deck-dir D

author   The brief of the contract's author (roles/deck-contract.md, unchanged) as the system text;
         the deck's own sources and the pack in the message; contract.json out. The rules of the fast
         flow (scripts/fast_contract.py) check it, and what does not hold goes back in one more call.
         Both files belong to the fast flow; without them this command stops and says so.
split    contract.json → D/shared.md (the visual system, the other slides in a line each, the pack, the
         label card: the same words for every slide, so they are cached once) and D/slides.json (one
         entry per slide). Every slide's scene becomes `script`: nobody writes a scene in this flow.

Exit 0 when it holds, 1 when problems are left (they are printed), 2 when no contract came back.
"""
import argparse
import importlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
PLUGIN = os.path.dirname(SCRIPTS)
sys.path[:0] = [HERE, SCRIPTS]
from draw import ask, find_runner, log, top_model  # noqa: E402

ROLE = os.path.join(PLUGIN, "roles", "deck-contract.md")
NOTE = ("\n\n---\nIn this run you have no tools: everything `fast inputs` prints is in the message, and a script writes and checks "
        "the file. Your answer is the contract itself, one JSON object, no words before or after it. No agent writes scenes in "
        "this run: every slide has `\"scene\": \"script\"`, so choose points that a part can show by growing, being drawn or "
        "appearing. A `cast` is named in the contract and nothing more: its drawing is asked for in a call of its own. The builders draw in one answer without seeing the result: give the boxes and lengths that matter in pixels.\n")
SHARED_MARKS = ("Attributes named in the entry go on the element itself, an HTML element: `data-carry=\"<id>\"`, `data-join=\"<id>\"`; "
                "`data-echo=\"<id>\"` may sit on an SVG group. A carried element stands exactly in its box and still needs a `data-part`.")


def pack_env(deck):
    with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
        pack = json.load(f).get("design_system")
    return {**os.environ, **({"DECK_DESIGN_SYSTEM": pack} if pack else {})}


def tool(deck, script, *args):
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], capture_output=True, text=True, env=pack_env(deck))
    if p.returncode:
        sys.exit(f"contract: {script}: {(p.stderr or p.stdout).strip()[-400:]}")
    return p.stdout.strip()


def json_of(reply):
    """The JSON object in a reply, fenced or bare; None when there is none."""
    a, b = reply.find("{"), reply.rfind("}")
    try:
        d = json.loads(reply[a: b + 1]) if a >= 0 else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def patched(d, change):
    """The contract with a repair laid over it: a slide in the answer replaces the keys it names, any other key replaces its own."""
    out = {**d, **{k: v for k, v in change.items() if k != "slides"}}
    new = {s["n"]: s for s in change.get("slides") or [] if isinstance(s, dict) and "n" in s}
    out["slides"] = [{**s, **new.pop(s.get("n"), {})} for s in d.get("slides") or []] + list(new.values())
    return out


def fast_contract():
    try:
        return importlib.import_module("fast_contract")
    except ImportError:
        return None


def refused(deck, d):
    """What `release` has against the contract beyond its own rules: the plan and the art gate judge what it compiles.
    The author hears it as well, or a contract that is paid for stops the run. How the owner may waive is not for the author."""
    path = os.path.join(deck, "contract.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "fast_deck.py"), "--deck-dir", deck, "release", "--dry"],
                       capture_output=True, text=True, env=pack_env(deck))
    if not p.returncode:
        return []
    lines = [x[2:].strip() for x in p.stdout.splitlines() if x.startswith("- ")]
    return [x for x in lines if "waive" not in x] or ["release: " + (p.stdout + p.stderr).strip()[-400:]]


def judged(rules, deck, d, stems):
    return rules.problems(d, deck, stems) or refused(deck, d)


def author(deck, model, effort, repairs):
    rules, runner = fast_contract(), find_runner()
    if not rules or not os.path.isfile(ROLE):
        sys.exit("contract: author needs the fast flow (scripts/fast_contract.py, roles/deck-contract.md)")
    if not runner:
        sys.exit("contract: this agent has no one-call runner; set IMPRIMATUR_ONE_CALL to a command that has one")
    model = model or top_model(runner)
    with open(ROLE, encoding="utf-8") as f:
        system = f.read() + NOTE
    parts = []
    for rel in rules.SOURCES:
        path = os.path.join(deck, rel)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                parts.append(f"##### {rel}\n{f.read().strip()}")
    text = "\n\n".join(parts + ["##### the pack\n" + tool(deck, "pack_brief.py", "--deck-dir", deck)])
    templates = os.path.join(pack_env(deck).get("DECK_DESIGN_SYSTEM", ""), "templates")
    stems = {f[:-5] for f in os.listdir(templates) if f.endswith(".html")} if os.path.isdir(templates) else None
    fix = lambda d, bad: ("\n\n##### your contract as it stands\n" + json.dumps(d, ensure_ascii=False) + "\n\n##### what does not hold: fix exactly "
                          "this. Answer with one JSON object that holds only what changes: the top-level keys you change, and under `slides` "
                          "the slides you change, each with its `n` and the keys that are new\n- " + "\n- ".join(bad[:24]))
    d, bad, more = None, ["no contract"], ""
    try:                                              # one that stands is judged, not paid for again; a broken one is repaired
        with open(os.path.join(deck, "contract.json"), encoding="utf-8") as f:
            d = json.load(f)
        bad = judged(rules, deck, d, stems)
        more = fix(d, bad)
    except FileNotFoundError:
        pass
    for turn in range(repairs + 1 if bad else 0):
        r = ask(runner, model=model, effort=effort, system=system, text=text + more + ("" if d else "\n\nWrite contract.json now."), timeout=1200)
        new = json_of(r["text"]) if r["ok"] else None
        why = r.get("error") if not r["ok"] else None if new else "the answer holds no JSON object that parses"
        log(deck, ev="call", what="contract", ok=not why, model=r.get("model"), usage=r.get("usage"), seconds=r.get("seconds"), error=why)
        if why:
            bad = bad if d else [why]
            more = (more if d else "") + f"\n\n##### your last answer could not be used\n{why}"
            continue
        d = patched(d, new) if d else new
        for s in d.get("slides") or []:
            s["scene"] = "script"
        bad = judged(rules, deck, d, stems)
        if not bad:
            break
        more = fix(d, bad)
    if d is None:
        print("NO CONTRACT\n- " + "\n- ".join(bad))
        return 2
    with open(os.path.join(deck, "contract.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    print("THE CONTRACT HOLDS" if not bad else "DOES NOT HOLD\n- " + "\n- ".join(bad))
    for q in rules.questions(d):
        print("ASK THE OWNER  " + q)
    return 1 if bad else 0


def entry(s, by, last):
    """What the drawer of one slide reads about it, with the slides it shares an element with. Not `aloud`: approved
    words the speaker says, which must not turn up on the slide."""
    own = {k: v for k, v in s.items() if k not in ("scene", "recipe", "aloud", "slug", "template", "visual") and v is not None}
    out = [f"# Slide {s['n']}", "```json\n" + json.dumps(own, ensure_ascii=False, indent=1) + "\n```"]
    mates = [(k, (s.get(k) or {}).get(side)) for k in ("carry", "join") for side in ("from", "to")]
    mates.append(("echo", {1: last, last: 1}.get(s["n"]) if s.get("echo") else None))
    for kind, other in mates:
        if other in by and other != s["n"]:
            box = (by[other].get(kind) or {}).get("box")
            out.append(f"### Slide {other} shares your {kind}: draw that element exactly alike\nBox there: {box}\n{by[other]['concept']}")
    if any(s.get(k) for k in ("carry", "join", "echo")):
        out.append(SHARED_MARKS)
    return "\n\n".join(out)


def shared(d, pack, labels):
    near = "\n".join(f"- {s['n']}: {s['title']} — {re.split(r'(?<=[a-z)%])[.] ', s['concept'])[0].rstrip('.')}." for s in d["slides"])
    counts = [f"- {k}: {', '.join(map(str, v))}" for k, v in (d.get("counts") or {}).items() if not isinstance(v, str)]
    return "\n\n".join(x for x in (
        f"# The deck\n\n## Visual system\nMotif: {d['motif']}\nParts: {d.get('parts', '')}\n\n{d['system']}",
        "## Counted things and their names\n" + "\n".join(counts) if counts else "",
        "## The deck's slides (do not repeat another slide's picture)\n" + near, "## Pack\n" + pack, labels) if x) + "\n"


def split(deck):
    with open(os.path.join(deck, "contract.json"), encoding="utf-8") as f:
        d = json.load(f)
    with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
        moving = (json.load(f).get("motion") or {}).get("enabled")
    labels = tool(deck, "motion_guide.py", "--card", "--part", "labels", "--deck-dir", deck) if moving else "## Motion\nThis deck has none: no `data-part`."
    S = d["slides"]
    by = {s["n"]: s for s in S}
    rows = [{"n": s["n"], "slug": s["slug"], "title": s["title"], "template": s["template"], "entry": entry(s, by, max(by)),
             "marks": {k: (s.get(k) or {}).get("id") for k in ("carry", "join", "echo")}} for s in S]
    with open(os.path.join(deck, "shared.md"), "w", encoding="utf-8") as f:
        f.write(shared(d, tool(deck, "pack_brief.py", "--deck-dir", deck, "--no-templates"), labels))
    with open(os.path.join(deck, "slides.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
    print(f"shared.md and slides.json written: {len(rows)} slides")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("author")
    a.add_argument("--model", help="default: the strongest of the adapter")
    a.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    a.add_argument("--repairs", type=int, default=2)
    for p in (a, sub.add_parser("split")):
        p.add_argument("--deck-dir", required=True)
    a = ap.parse_args(argv)
    deck = os.path.abspath(a.deck_dir)
    return author(deck, a.model, a.effort, a.repairs) if a.cmd == "author" else split(deck)


if __name__ == "__main__":
    sys.exit(main())
