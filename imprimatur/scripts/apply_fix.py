#!/usr/bin/env python3
"""
Apply the round's mechanical fixes by script, before any designer is started (fix-routing.md
§ Script first).

A mechanical fix is one whose finding already names the exact replacement on a named line: a
class or token swap (a contrast FAIL's `text-muted-soft` → `text-muted`, a raw hex → its pack
token, a banned default class → the pack's, `shrink-0` on a squashed SVG), or a word the copy
lint names verbatim. Nothing in it needs design judgment, yet in four measured runs (2026-12)
fixes like these went to designer spawns that each re-paid a ~30 K boot and re-read the slide;
revisions and variants were 26–36 % of all designer cost.

    apply_fix.py --deck-dir D --fix SLIDE LINE OLD NEW [--fix …]
    apply_fix.py --deck-dir D --from fixes.json      [{"slide": "03", "line": 67, "old": "…", "new": "…"}, …]

SLIDE is the slide's number or file name; LINE the line the finding names (the text is looked
for there, then up to two lines either side, and must occur exactly once in that window). OLD
and NEW are short and hold no markup (`<` or `>`): a fix that adds or removes an element is
not mechanical. Every fix is applied, then the touched slides are re-checked the way a
designer's would be: the static rules and the copy lint (`imprimatur check slide`) and
`qa.py --files <touched> --json`. Any FAIL, or a fix that cannot be placed, and every file is
put back byte for byte, exit 1: route those findings to the round's designer. On a pass, each
touched slide is logged `revised` (`log_slide.py`) and the script prints one line per fix.
A motion deck's touched slides need `choreograph.py --deck-dir D --files …` next (it says so).

Exit 0 applied and re-checked · 1 nothing changed (a fix did not place, or a re-check
failed) · 2 usage.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gates  # noqa: E402

MAX_TEXT = 160
WINDOW = 2


def slide_file(deck, ref):
    """A slide named by number ("3", "03") or file name → its path in the deck, or None."""
    ref = str(ref).strip()
    state = gates.load_state(deck) or {}
    rows = [r for r in state.get("slides", []) or [] if r.get("file")]
    if re.fullmatch(r"\d+", ref):
        for r in rows:
            if r.get("n") == int(ref):
                return os.path.join(deck, r["file"])
        cands = [f for f in os.listdir(deck) if gates.SLIDE_RE.match(f) and f.startswith(f"{int(ref):02d}-")]
        return os.path.join(deck, cands[0]) if len(cands) == 1 else None
    name = os.path.basename(ref)
    return os.path.join(deck, name) if gates.SLIDE_RE.match(name) and os.path.isfile(os.path.join(deck, name)) else None


def refuse_text(old, new):
    for label, t in (("old", old), ("new", new)):
        if not t and label == "old":
            return "the text to replace is empty"
        if len(t) > MAX_TEXT:
            return f"{label} text is {len(t)} characters (a mechanical fix is ≤ {MAX_TEXT})"
        if "<" in t or ">" in t or "\n" in t:
            return f"{label} text holds markup or a line break: not a mechanical fix"
    if old == new:
        return "old and new are the same"
    return None


def place(lines, line, old):
    """Index of the one line within ±WINDOW of `line` (1-based) holding `old` exactly once."""
    lo, hi = max(1, line - WINDOW), min(len(lines), line + WINDOW)
    hits = [i for i in range(lo - 1, hi) if lines[i].count(old) == 1]
    many = [i for i in range(lo - 1, hi) if lines[i].count(old) > 1]
    if len(hits) == 1 and not many:
        return hits[0], None
    if not hits and not many:
        return None, f"'{old}' is not on line {line} (±{WINDOW})"
    return None, f"'{old}' occurs more than once near line {line}: name it more exactly"


def load_fixes(args):
    fixes = [{"slide": s, "line": l, "old": o, "new": n} for s, l, o, n in (args.fix or [])]
    if args.from_file:
        with open(args.from_file, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            raise ValueError(f"{args.from_file}: want a list of {{slide, line, old, new}}")
        fixes += data
    for fx in fixes:
        try:
            fx["line"] = int(fx["line"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"a fix needs a line number: {fx}")
        for k in ("slide", "old", "new"):
            if k not in fx:
                raise ValueError(f"a fix needs {k}: {fx}")
    return fixes


def recheck(deck, paths):
    """(ok, problems): the static rules + copy lint, then qa.py --files on the touched slides."""
    r = gates.gate_slide(deck, paths)
    problems = list(r["problems"])
    if problems:                       # the static verdict failed: no browser needed to say no
        return False, problems
    q = subprocess.run([sys.executable, gates.QA, "--files"] + paths + ["--json"],
                       capture_output=True, text=True, timeout=1800)
    try:
        rep = json.loads(q.stdout)
    except ValueError:
        problems.append("qa.py did not run: " + " ".join(gates._tail(q.stderr or q.stdout, 3)))
        return False, problems
    # The edit itself puts a planned slide's motion out of date; main() names the re-plan, and the whole-deck
    # check fails until it is done. Counting it here undid every fix made after the motion was planned.
    stale = sum("motion spec is STALE" in x for r in (rep.get("render_checks") or {}).values() for x in r.get("motion_fails") or [])
    if not rep.get("pass") and (rep.get("total_failures") or 0) != stale:
        problems.append(f"qa.py: {(rep.get('total_failures') or 0) - stale} failure(s) on "
                        + " ".join(os.path.basename(p) for p in paths))
    return not problems, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--fix", nargs=4, action="append", metavar=("SLIDE", "LINE", "OLD", "NEW"))
    ap.add_argument("--from", dest="from_file", metavar="FIXES.json")
    args = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    if not os.path.isdir(deck):
        print(f"apply_fix: no such deck folder: {deck}", file=sys.stderr)
        return 2
    try:
        fixes = load_fixes(args)
    except (OSError, ValueError) as e:
        print(f"apply_fix: {e}", file=sys.stderr)
        return 2
    if not fixes:
        print("apply_fix: no fix given (--fix SLIDE LINE OLD NEW, or --from FILE)", file=sys.stderr)
        return 2

    originals, texts, problems, done = {}, {}, [], []
    for fx in fixes:
        path = slide_file(deck, fx["slide"])
        tag = f"{fx['slide']}:{fx['line']}"
        if not path:
            problems.append(f"{tag}: no such slide in the deck")
            continue
        why = refuse_text(fx["old"], fx["new"])
        if why:
            problems.append(f"{tag}: {why}")
            continue
        if path not in texts:
            with open(path, "rb") as f:
                originals[path] = f.read()
            texts[path] = originals[path].decode("utf-8").split("\n")
        i, why = place(texts[path], fx["line"], fx["old"])
        if why:
            problems.append(f"{tag}: {why}")
            continue
        texts[path][i] = texts[path][i].replace(fx["old"], fx["new"], 1)
        done.append(f"{os.path.basename(path)}:{i + 1}  {fx['old']} → {fx['new']}")

    def restore():
        for p, raw in originals.items():
            with open(p, "wb") as f:
                f.write(raw)

    if problems:
        print("NOT APPLIED — nothing changed; route these to the round's designer:")
        for p in problems:
            print(f"  {p}")
        return 1
    touched = sorted(p for p in texts if "\n".join(texts[p]).encode("utf-8") != originals[p])
    for p in touched:
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(texts[p]))
    try:
        ok, why = recheck(deck, touched)
    except Exception as e:  # noqa: BLE001 — any failure to re-check puts the files back
        ok, why = False, [f"the re-check could not run: {e}"]
    if not ok:
        restore()
        print("REVERTED — the re-check failed, every file is back as it was; route to the round's designer:")
        for p in why[:12]:
            print(f"  {p}")
        return 1
    state = gates.load_state(deck) or {}
    nums = {r.get("file"): r.get("n") for r in state.get("slides", []) or []}
    unlogged = []
    for p in touched:
        n = nums.get(os.path.basename(p))
        lg = subprocess.run([sys.executable, os.path.join(HERE, "log_slide.py"), "--deck-dir", deck,
                             "--n", str(n), "--file", os.path.basename(p), "--status", "revised"],
                            capture_output=True, text=True) if isinstance(n, int) else None
        if lg is None or lg.returncode:
            unlogged.append(f"{os.path.basename(p)}: " + ((lg.stderr or lg.stdout).strip()[-160:] if lg
                                                          else "not in deck-state.json"))
    for line in done:
        print(f"fixed  {line}")
    print(f"ok {len(done)} fix(es) on {len(touched)} slide(s): static + copy lint + qa.py pass; logged revised")
    for u in unlogged:
        print(f"  not logged (log it: log_slide.py --status revised): {u}")
    if gates.motion_enabled(state):
        print("motion deck: re-run choreograph.py --deck-dir D --files "
              + " ".join(os.path.basename(p) for p in touched))
    return 0


if __name__ == "__main__":
    sys.exit(main())
