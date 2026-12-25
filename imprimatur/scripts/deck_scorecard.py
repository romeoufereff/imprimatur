#!/usr/bin/env python3
"""
Before/after scorecard of finished decks (plan I8 / G3): one row per deck, re-run per release.

Per deck, from what the pipeline already wrote, by the engine this script ships with:

  story      slides that tell their point / slides (story_score.py `tells`)
  holds      slides whose point beat waits at least HOLD_MIN s / slides with a point, and the
             median hold in seconds (story_score.py `hold_s`)
  joins      cuts joined (carried, subject or kept) / cuts (story_score.py `joined`, `cuts`)
  ambition   bare-template slides / slides, and the verdict ambition_score.py gives (the gate
             itself binds only a deck with art-direction.md; the count is reported for every deck)
  rounds     blind-crit rounds (deck-state gates.blind.round) and owner review comments
             (annotations.json: all of them, and how many are still open)
  tokens     deck-state `tokens` when the run recorded one (`compare.py collect --deck D --session S
             --record`, plan I7): tokens and list-price dollars; otherwise `-`, never a guess
  times      with --times only: seconds for motion_harness.py, --cuts, --determinism and qa.py on a
             COPY of the deck with every cache off (--no-cache), plus each exit code and the machine's
             1-minute load before the run, since a loaded machine doubles these numbers

The pack: the deck-state `design_system` path when it exists; when it does not (a deck built in a
worktree since removed), the pack of the same name under this checkout's packs/ (or the house pack
for `design-system`), and the row says `pack moved`. A pack that cannot be found stops the row with
an error: a wrong DECK_DESIGN_SYSTEM silently falls back to the house pack in the checks.

Each run is stamped with the engine's version (the CHANGELOG's first heading), its git commit and
the date. --history <file.json> appends the run to a file of runs, and the markdown it writes
(--md) shows every run in that file, oldest first, so the table reads before → after.

Usage:
    deck_scorecard.py <deck-dir> [<deck-dir> …] [--label name=dir …]
    deck_scorecard.py --decks decks.json             # [{"name": "...", "dir": "..."}, …]
    … [--times] [--json] [--history runs.json] [--md table.md] [--note "what changed"]
Exit 0 when every deck could be scored, 1 when one could not.
"""
import argparse
import datetime
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
REPO = os.path.dirname(PLUGIN)
sys.path.insert(0, HERE)
from story_score import HOLD_MIN  # noqa: E402

TIME_RUNS = (  # (column, argv after the script path); {deck} is the copy
    ("harness", ["motion_harness.py", "{deck}", "--no-cache"]),
    ("cuts", ["motion_harness.py", "{deck}", "--cuts", "--no-cache"]),
    ("determinism", ["motion_harness.py", "{deck}", "--determinism", "--no-cache"]),
    ("qa", ["qa.py", "--deck-dir", "{deck}", "--json", "--no-cache"]),
)
COPY_SKIP = (".imprimatur-cache", ".qa-cache.json", "scratch", "blind", "revision", "audits")


def engine_stamp():
    version = "?"
    try:
        with open(os.path.join(PLUGIN, "CHANGELOG.md"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("## "):
                    version = line[3:].strip()
                    break
    except OSError:
        pass
    try:
        commit = subprocess.run(["git", "-C", PLUGIN, "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True, timeout=10).stdout.strip() or "?"
        dirty = subprocess.run(["git", "-C", PLUGIN, "status", "--porcelain", "--", "scripts", "motion"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit, dirty = "?", ""
    return {"version": version, "commit": commit + ("+dirty" if dirty else ""),
            "date": datetime.date.today().isoformat()}


def named_pack(name):
    """This checkout's pack of that name, or None: packs/<name>, else the default pack when the
    name is `design-system` or the default's own id (a published copy ships one pack as the default)."""
    cand, default = os.path.join(REPO, "packs", name), os.path.join(PLUGIN, "design-system")
    if os.path.isfile(os.path.join(cand, "design-system.json")):
        return cand
    try:
        with open(os.path.join(default, "design-system.json"), encoding="utf-8") as f:
            own = json.load(f).get("id")
    except (OSError, ValueError):
        return None
    return default if name in ("design-system", own) else None


def resolve_pack(deck):
    """(pack path, note). The recorded path, else the same-named pack in this checkout."""
    try:
        with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
            recorded = json.load(f).get("design_system")
    except (OSError, ValueError):
        recorded = None
    if not recorded:
        raise ValueError("deck-state.json names no design_system")
    if os.path.isfile(os.path.join(recorded, "design-system.json")):
        return recorded, ""
    name = os.path.basename(os.path.normpath(recorded))
    cand = named_pack(name)
    if cand:
        return cand, f"pack moved: {name} read from this checkout"
    raise ValueError(f"pack not found: {recorded} (and no {name} in this checkout)")


def _json_of(argv, env):
    p = subprocess.run([sys.executable] + argv, capture_output=True, text=True, env=env, timeout=1800)
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise RuntimeError(f"{os.path.basename(argv[0])} exit {p.returncode}: "
                           f"{(p.stderr or p.stdout).strip()[-300:]}")


def measure_times(deck, env):
    """Seconds per check on a copy of the deck, every cache off."""
    out = {"load_1m": round(os.getloadavg()[0], 1)}
    with tempfile.TemporaryDirectory(prefix="scorecard-") as tmp:
        copy = os.path.join(tmp, os.path.basename(os.path.normpath(deck)))
        shutil.copytree(deck, copy, ignore=shutil.ignore_patterns(*COPY_SKIP))
        for col, argv in TIME_RUNS:
            cmd = [sys.executable, os.path.join(HERE, argv[0])] + [a.format(deck=copy) for a in argv[1:]]
            t0 = time.monotonic()
            p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=3600)
            out[col] = round(time.monotonic() - t0)
            out[col + "_exit"] = p.returncode
    return out


def score_deck(name, deck, times=False):
    deck = os.path.abspath(deck)
    row = {"name": name, "deck": deck}
    try:
        pack, note = resolve_pack(deck)
    except ValueError as e:
        row["error"] = str(e)
        return row
    env = dict(os.environ, DECK_DESIGN_SYSTEM=pack)
    row["pack"] = os.path.basename(os.path.normpath(pack))
    if note:
        row["note"] = note
    try:
        ss = _json_of([os.path.join(HERE, "story_score.py"), deck, "--json"], env)
        am = _json_of([os.path.join(HERE, "ambition_score.py"), "--deck-dir", deck, "--json"], env)
    except (RuntimeError, subprocess.SubprocessError) as e:
        row["error"] = str(e)
        return row
    d = ss["deck"]
    pointed = [s for s in ss["slides"] if s.get("has_point") and s.get("hold_s") is not None]
    holds = [s["hold_s"] for s in pointed]
    row.update({
        "slides": d["slides"],
        "tells": d["tells"],
        "held": sum(1 for h in holds if h >= HOLD_MIN),
        "with_hold": len(holds),
        "hold_median_s": round(statistics.median(holds), 2) if holds else None,
        "joined": d["joined"],
        "cuts": len(ss.get("cuts") or []),
        "carries": d.get("carries", 0),
        "bare": sum(1 for s in am["slides"] if s.get("label") == "bare template"),
        "ambition_pass": bool(am.get("pass")),
        "art_direction": os.path.isfile(os.path.join(deck, "art-direction.md")),
    })
    try:
        with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    row["blind_rounds"] = ((state.get("gates") or {}).get("blind") or {}).get("round")
    row["tokens"] = state.get("tokens")
    try:
        with open(os.path.join(deck, "annotations.json"), encoding="utf-8") as f:
            ann = json.load(f).get("annotations") or []
        row["comments"] = len(ann)
        row["comments_open"] = sum(1 for a in ann if a.get("status") not in ("resolved", "done", "closed"))
    except (OSError, ValueError, AttributeError):
        row["comments"] = row["comments_open"] = None
    if times:
        row["times"] = measure_times(deck, env)
    return row


def _tokens_cell(t):
    if not t:
        return "-"
    if isinstance(t, dict):
        v = t.get("total") or t.get("cost_eq")
        cell = f"{v / 1e6:.1f} M" if isinstance(v, (int, float)) else "recorded"
        return cell + (f" · ${t['cost_usd']:.2f}" if isinstance(t.get("cost_usd"), (int, float)) else "")
    return f"{t / 1e6:.1f} M" if isinstance(t, (int, float)) else str(t)


def _times_cell(t):
    if not t:
        return "-"
    parts = []
    for col, _ in TIME_RUNS:
        if col in t:
            parts.append(f"{t[col]}" + ("" if t.get(col + "_exit") == 0 else f"(exit {t[col + '_exit']})"))
    return " / ".join(parts) + f" · load {t.get('load_1m')}"


HEAD = ("| Deck | Story | Holds | Joins | Bare | Blind rounds | Comments (open) | Tokens "
        "| Harness / cuts / determinism / qa, s |\n|---|---|---|---|---|---|---|---|---|")


def row_md(r):
    if r.get("error"):
        return f"| {r['name']} | error: {r['error']} |||||||| "
    hold = f"{r['held']}/{r['with_hold']}" + (f" (median {r['hold_median_s']} s)" if r["hold_median_s"] is not None else "")
    bare = f"{r['bare']}/{r['slides']}" + ("" if r["art_direction"] else " (no art direction)")
    com = "-" if r["comments"] is None else f"{r['comments']} ({r['comments_open']})"
    name = r["name"] + (" ¹" if r.get("note") else "")
    return (f"| {name} | {r['tells']}/{r['slides']} | {hold} | {r['joined']}/{r['cuts']} | {bare} "
            f"| {r['blind_rounds'] if r['blind_rounds'] is not None else '-'} | {com} "
            f"| {_tokens_cell(r.get('tokens'))} | {_times_cell(r.get('times'))} |")


def render_md(runs):
    out = ["# Deck scorecard", "",
           "Written by `imprimatur/scripts/deck_scorecard.py`; do not edit by hand. Each section is one run, "
           "oldest first. Story: slides that tell their point. Holds: point beats that wait at least "
           f"{HOLD_MIN} s. Joins: cuts joined by a carried, shared or kept element. Bare: slides that "
           "read as the bare template. Tokens: `-` until a run records them (plan I7). Times: every cache "
           "off, on a copy of the deck; they swing with machine load.", ""]
    for run in runs:
        e = run["engine"]
        out += [f"## {e['date']} · engine {e['version']} @ {e['commit']}"
                + (f" · {run['note']}" if run.get("note") else ""), "", HEAD]
        out += [row_md(r) for r in run["rows"]]
        notes = [f"¹ {r['name']}: {r['note']}" for r in run["rows"] if r.get("note")]
        out += ([""] + notes if notes else []) + [""]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("decks", nargs="*", help="deck folders (named by their folder)")
    ap.add_argument("--label", action="append", default=[], metavar="NAME=DIR", help="a deck with a name")
    ap.add_argument("--decks", dest="deck_list", help='JSON list of {"name", "dir"}')
    ap.add_argument("--times", action="store_true", help="also time the checks, every cache off (minutes)")
    ap.add_argument("--json", action="store_true", help="print the run as JSON")
    ap.add_argument("--history", help="append the run to this JSON file of runs")
    ap.add_argument("--md", help="write the markdown table of every run in --history (or this run) here")
    ap.add_argument("--note", help="a few words on what this run measures (shown in the heading)")
    a = ap.parse_args(argv)

    decks = [(os.path.basename(os.path.normpath(d)), d) for d in a.decks]
    for lab in a.label:
        name, _, d = lab.partition("=")
        decks.append((name, d))
    if a.deck_list:
        base = os.path.dirname(os.path.abspath(a.deck_list))
        with open(a.deck_list, encoding="utf-8") as f:
            decks += [(x["name"], os.path.join(base, os.path.expanduser(x["dir"]))) for x in json.load(f)]
    if not decks:
        ap.error("no decks given")

    run = {"engine": engine_stamp(), "note": a.note, "times": a.times,
           "rows": [score_deck(n, d, a.times) for n, d in decks]}
    runs = [run]
    if a.history:
        try:
            with open(a.history, encoding="utf-8") as f:
                runs = json.load(f) + [run]
        except FileNotFoundError:
            pass
        with open(a.history, "w", encoding="utf-8") as f:
            json.dump(runs, f, indent=2, ensure_ascii=False)
            f.write("\n")
    md = render_md(runs)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write(md + "\n")
    print(json.dumps(run, indent=2, ensure_ascii=False) if a.json else render_md([run]))
    return 1 if any(r.get("error") for r in run["rows"]) else 0


if __name__ == "__main__":
    sys.exit(main())
