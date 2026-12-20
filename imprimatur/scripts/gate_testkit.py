"""Test fixtures only: mark a scratch deck export-ready, the way a finished pipeline run
leaves one, without running the pipeline.

The export door (scripts/gates.py) requires review on record, every slide approved and a
whole-deck QA pass (and, on a motion deck, a motion-harness pass) recorded for the files as
they are now. A test that exercises an exporter or a single gate on a two-slide fixture needs
that state without rendering QA on slides built to test something else. Writing it here is
exactly what an agent could do by hand to the state file (the residual the door documents),
so nothing in the pipeline calls this module; tests do.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gates  # noqa: E402

SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")


def make_ready(deck, review=True, motion_pass=True):
    p = os.path.join(deck, "deck-state.json")
    state = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    files = sorted(f for f in os.listdir(deck) if SLIDE_RE.match(f))
    known = {s.get("file") for s in state.get("slides", []) or []}
    rows = [s for s in state.get("slides", []) or [] if s.get("file") in files]
    rows += [{"n": int(f[:2]), "file": f} for f in files if f not in known]
    for s in rows:
        s["status"] = "approved"
    state["slides"] = sorted(rows, key=lambda s: s["n"])
    if review and not os.path.isfile(os.path.join(deck, "annotations.json")):
        state.setdefault("review", {})["offered"] = True
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    gates.record_pass(deck, "deck", True)
    if motion_pass and gates.motion_enabled(state):
        for kind in gates.MOTION_RUNS:
            gates.record_pass(deck, kind, True)
