#!/usr/bin/env python3
"""
SubagentStop hook (matcher: every imprimatur role, and the built-in agent types the pipeline uses).

Records which model a role really ran on, in the deck's engine record (scripts/tiers.py →
record_run): the role, its slides, the model, and with the mix or the user's own pick the tier it was due. A choice
that silently did not apply (an environment variable that forces one model, a spawn without its
model) then shows in `imprimatur next` and `imprimatur models`. With the strongest everywhere the model is
recorded all the same.

The model is the payload's `model`, else the last one named in the role's own transcript. The
session's own model comes from the parent transcript. An agent of no role is recorded only when
its prompt names a deck and an export.

Never blocks, prints nothing.
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "imprimatur:"
EXPORT_RE = re.compile(r"\bexport\s+(?:pdf|pptx|html|mp4|<format>)|\bexport_html\.py|\bbatch_convert\.py|\bhtml2pptx\.py", re.I)


def builtin():
    """({agent type: role} for the roles run as a built-in type, the built-in types of no role)."""
    roles, types = {}, set()
    for p in glob.glob(os.path.join(os.path.dirname(HERE), "adapters", "*", "adapter.json")):
        with open(p, encoding="utf-8") as f:
            a = json.load(f)
        types.update(a.get("builtin_types") or [])
        roles.update({t: r for r, t in (a.get("builtin_roles") or {}).items()})
    return roles, types - set(roles)


def model_in(recs):
    for r in reversed(recs):
        m = (r.get("message") or {}).get("model") if r.get("type") == "assistant" else None
        if m and not str(m).startswith("<"):          # "<synthetic>": the harness's own words
            return m
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        kind = str(payload.get("agent_type") or "")
        if kind.startswith(PREFIX):
            role = kind[len(PREFIX):]
        else:
            roles, plain = builtin()
            role = roles.get(kind) or ("export" if kind in plain else None)
        if not role:
            return 0
        sys.path.insert(0, HERE)
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
        import agent_header
        import own_slides
        import save_report
        path = payload.get("agent_transcript_path")
        recs = save_report.records(path)
        prompt = save_report.prompt_of(recs)
        if role == "export" and not EXPORT_RE.search(prompt):
            return 0
        deck = agent_header.field(prompt, "DECK")
        if not deck and role == "blind-crit":
            deck = (save_report.target(role, prompt) or (None,))[0]
        if not deck or not os.path.isfile(os.path.join(deck, "deck-state.json")):
            return 0
        import gates
        import tiers
        slides = []
        m = save_report.CHUNK_RE.search(prompt)
        if role == "deck-designer":        # what its prompt gives it, else what it changed (hooks/own_slides.py)
            slides = own_slides.named(prompt) or sorted(
                {int(os.path.basename(f)[:2]) for f in own_slides.find(payload, path)["own"]})
        elif m:
            try:
                slides = gates._parse_range(re.sub(r"\s+", "", m.group(1).replace("–", "-")).strip(",-"))
            except ValueError:
                pass
        parent = [json.loads(l) for l in agent_header._tail_lines(payload.get("transcript_path") or "")
                  if l.startswith("{") and l.endswith("}") and '"assistant"' in l]
        tiers.record_run(deck, str(payload.get("agent_id") or path), role, payload.get("model") or model_in(recs),
                         slides, fix="FIX ROUND" in prompt, session=model_in(parent))
    except Exception as e:  # noqa: BLE001 — a record must never hold a finished role
        print(f"record_model: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
