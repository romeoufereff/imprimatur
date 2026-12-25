#!/usr/bin/env python3
"""Tests for deck_scorecard.py, the before/after table (plan I8). No browser.

story_score.py and ambition_score.py are replaced by canned JSON, so the test checks what the
scorecard adds: the columns it derives (holds at HOLD_MIN, bare count, rounds, open comments,
tokens only when recorded), the pack it picks (recorded path, a moved pack named in the row, a
missing pack an error and exit 1), and the history: a second run appends, and the markdown shows
both runs oldest first, each stamped with the engine.

Usage:  python3 scripts/test_deck_scorecard.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import deck_scorecard as dc  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {detail}"))


STORY = {"deck": {"slides": 4, "tells": 3, "joined": 1, "carries": 1},
         "slides": [{"has_point": True, "hold_s": 0.1}, {"has_point": True, "hold_s": 0.3},
                    {"has_point": True, "hold_s": 0.9}, {"has_point": False, "hold_s": None}],
         "cuts": [{}, {}, {}]}
AMBITION = {"pass": True, "slides": [{"label": "bespoke"}, {"label": "bare template"},
                                     {"label": "device"}, {"label": "plain"}]}


def fake_json_of(argv, env):
    fake_json_of.packs.append(env["DECK_DESIGN_SYSTEM"])
    return STORY if argv[0].endswith("story_score.py") else AMBITION


fake_json_of.packs = []


def make_deck(root, name, pack, state_extra=None, annotations=None, art=False):
    d = os.path.join(root, name)
    os.makedirs(d)
    state = {"design_system": pack, "gates": {"blind": {"round": 2}}}
    state.update(state_extra or {})
    with open(os.path.join(d, "deck-state.json"), "w") as f:
        json.dump(state, f)
    if annotations is not None:
        with open(os.path.join(d, "annotations.json"), "w") as f:
            json.dump({"annotations": annotations}, f)
    if art:
        open(os.path.join(d, "art-direction.md"), "w").close()
    return d


def main():
    dc._json_of = fake_json_of
    with tempfile.TemporaryDirectory() as tmp:
        pack = os.path.join(tmp, "mypack")
        os.makedirs(pack)
        open(os.path.join(pack, "design-system.json"), "w").write("{}")
        a = make_deck(tmp, "deck-a", pack, {"tokens": {"total": 12_300_000, "cost_usd": 4.7}},
                      [{"status": "resolved"}, {"status": "open"}, {}], art=True)
        moved = make_deck(tmp, "deck-moved", "/nowhere/worktree/packs/acme")
        lost = make_deck(tmp, "deck-lost", "/nowhere/packs/no-such-pack")

        r = dc.score_deck("A", a)
        check("story, joins and cuts come from story_score", (r["tells"], r["joined"], r["cuts"]) == (3, 1, 3), r)
        check(f"holds: slides with a point whose hold is at least {dc.HOLD_MIN} s (0.3 and 0.9 of 0.1/0.3/0.9)",
              (r["held"], r["with_hold"], r["hold_median_s"]) == (2, 3, 0.3), r)
        check("bare: only `bare template` labels count (plain is a warning)", r["bare"] == 1, r["bare"])
        check("rounds: blind round from gates.blind; comments 3, open 2 (no status counts as open)",
              (r["blind_rounds"], r["comments"], r["comments_open"]) == (2, 3, 2), r)
        check("the recorded pack is used as is", fake_json_of.packs[-1] == pack and "note" not in r, r.get("note"))
        md = dc.row_md(r)
        check("row: tokens shown when recorded (12.3 M · $4.70), art direction present, no times column filled",
              "12.3 M · $4.70" in md and "no art direction" not in md and md.rstrip().endswith("| - |"), md)

        rm = dc.score_deck("M", moved)
        check("a moved pack is read from this checkout by name and the row says so",
              json.load(open(os.path.join(fake_json_of.packs[-1], "design-system.json"), encoding="utf-8"))["id"] == "acme"
              and "pack moved" in rm.get("note", ""), rm)
        repo, plugin = dc.REPO, dc.PLUGIN
        dc.REPO, dc.PLUGIN = os.path.join(tmp, "pub"), os.path.join(tmp, "pub", "imprimatur")
        default = os.path.join(dc.PLUGIN, "design-system")
        os.makedirs(default)
        with open(os.path.join(default, "design-system.json"), "w") as f:
            json.dump({"id": "acme"}, f)
        found = [dc.named_pack(n) for n in ("acme", "design-system", "no-such-pack")]
        dc.REPO, dc.PLUGIN = repo, plugin
        check("a published copy: the pack shipped as the default is found by its own name, another name is not",
              found == [default, default, None], found)
        check("no tokens recorded → `-`, never a guess; no annotations → `-`",
              "| - | - |" in dc.row_md(rm) and rm["comments"] is None, dc.row_md(rm))
        check("no art-direction.md is named beside the bare count", "(no art direction)" in dc.row_md(rm))

        rl = dc.score_deck("L", lost)
        check("a pack that cannot be found is an error, not the house pack", "pack not found" in rl.get("error", ""), rl)

        hist = os.path.join(tmp, "runs.json")
        md_path = os.path.join(tmp, "table.md")
        rc1 = dc.main(["--label", f"A={a}", "--history", hist, "--md", md_path, "--note", "before"])
        rc2 = dc.main(["--label", f"A={a}", "--label", f"L={lost}", "--history", hist, "--md", md_path,
                       "--note", "after"])
        runs = json.load(open(hist))
        table = open(md_path).read()
        check("exit 0 when every deck scores, 1 when one cannot", (rc1, rc2) == (0, 1), (rc1, rc2))
        check("history: the second run appends (2 runs, engine stamped)",
              len(runs) == 2 and all({"version", "commit", "date"} <= set(x["engine"]) for x in runs), runs)
        check("markdown: both runs, oldest first, each with its note",
              table.index("· before") < table.index("· after") and table.count("| Deck |") == 2, table[:400])

        deck_list = os.path.join(tmp, "decks.json")
        json.dump([{"name": "Listed", "dir": "deck-a"}], open(deck_list, "w"))
        rc3 = dc.main(["--decks", deck_list, "--json"])
        check("--decks resolves each dir against the list file's folder", rc3 == 0)

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
