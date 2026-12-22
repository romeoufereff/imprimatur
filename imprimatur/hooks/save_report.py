#!/usr/bin/env python3
"""
SubagentStop hook (matcher: the read-only audit roles brand-audit, design-crit, blind-crit).

Writes the role's report into the deck folder, word for word, the moment the role stops:

    brand-audit    audits/brand-audit-<slides>.md   (`Chunk: slides A-B` in its prompt)
                   audits/brand-audit.md            (whole deck)
    design-crit    audits/design-crit.md
    blind-crit     blind/r<N>/report.md             (<N> from the renders its prompt lists)

Before this hook the orchestrator saved each report by typing it out again: on the clean run of
2026-12-20 that was about 20 K tokens of its output, paid once as output and once more as
context, and "verbatim" rested on a model copying text. The roles stay read-only: the hook
writes, not the role.

One role instance stopping again (a message asked it to re-check a slide) appends under
`## Re-check`. Several blind critics of one round append one after the other. A fresh audit of
the same slides replaces the older report, which is kept beside it as `<name>.prev`. Which
instance wrote which file is kept in `audits/.saved.json`.

Never blocks, prints nothing: a report that cannot be saved is saved by the orchestrator, as on
an agent without this hook (`imprimatur next` names the report files it does not find).

Reads the payload on stdin: `agent_type`, `agent_id`, `agent_transcript_path`,
`last_assistant_message` (else the transcript's last text).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import agent_header  # noqa: E402

PREFIX = "imprimatur:"
SAVED = os.path.join("audits", ".saved.json")
CHUNK_RE = re.compile(r"^\s*Chunk:\s*slides?\s+([\d,\s–-]+)", re.M | re.I)
RENDER_RE = re.compile(r"^\W*(/.+?)/blind/r(\d+)/[^/\n]+\.png", re.M)


def records(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    out.append(r)
    except (OSError, TypeError):
        pass
    return out


def prompt_of(recs):
    for r in recs:
        m = r.get("message") or {}
        if r.get("type") == "user" and m.get("role") == "user":
            return agent_header._text(m.get("content"))
    return ""


def report_of(payload, recs):
    """The role's last words: the payload's, else the transcript's last text or hand-back."""
    said = payload.get("last_assistant_message")
    if isinstance(said, str) and said.strip():
        return said.strip()
    for r in reversed(recs):
        if r.get("type") != "assistant":
            continue
        content = (r.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
                t = str((b.get("input") or {}).get("message") or "").strip()
                if t:
                    return t
        t = agent_header._text(content).strip()
        if t:
            return t
    return ""


def target(role, prompt):
    """(deck folder, the report's path in it), or None when the prompt does not say."""
    if role == "blind-crit":
        hits = RENDER_RE.findall(prompt)
        if not hits:
            return None
        deck, n = max(hits, key=lambda h: int(h[1]))
        return deck, os.path.join("blind", f"r{n}", "report.md")
    deck = agent_header.field(prompt, "DECK")
    if not deck:
        return None
    if role == "design-crit":
        return deck, os.path.join("audits", "design-crit.md")
    m = CHUNK_RE.search(prompt)
    if not m:
        return deck, os.path.join("audits", "brand-audit.md")
    import gates
    try:
        nums = gates._parse_range(re.sub(r"\s+", "", m.group(1).replace("–", "-")).strip(",-"))
        return deck, os.path.join("audits", f"brand-audit-{gates._chunk_spec(nums)}.md")
    except (ValueError, IndexError):
        return None


def save(deck, rel, text, who, role):
    """Write, append or replace; returns what it did."""
    path, ledger = os.path.join(deck, rel), os.path.join(deck, SAVED)
    try:
        with open(ledger, encoding="utf-8") as f:
            book = json.load(f)
    except (OSError, ValueError):
        book = {}
    old = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    writers = book.get(rel) or []
    if old is not None and text in old:
        return "already there"
    if old is None:
        body, did, writers = text + "\n", "saved", [who]
    elif who in writers:
        body, did = old.rstrip() + "\n\n## Re-check\n\n" + text + "\n", "appended"
    elif role == "blind-crit":
        body, did, writers = old.rstrip() + "\n\n" + text + "\n", "appended", writers + [who]
    else:
        os.replace(path, path[:-len(".md")] + ".prev")
        body, did, writers = text + "\n", "replaced", [who]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.makedirs(os.path.dirname(ledger), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    book[rel] = writers
    with open(ledger, "w", encoding="utf-8") as f:
        json.dump(book, f, indent=1)
    return did


def main():
    try:
        payload = json.load(sys.stdin)
        role = str(payload.get("agent_type") or "")
        if role not in (PREFIX + "brand-audit", PREFIX + "design-crit", PREFIX + "blind-crit"):
            return 0
        role = role[len(PREFIX):]
        import gates
        recs = records(payload.get("agent_transcript_path"))
        where, text = target(role, prompt_of(recs)), report_of(payload, recs)
        if not where or not text or not os.path.isfile(os.path.join(where[0], "deck-state.json")):
            return 0
        who = str(payload.get("agent_id") or payload.get("agent_transcript_path") or "?")
        with gates._lock(where[0]):              # two critics of one round may stop together
            save(where[0], where[1], text, who, role)
    except Exception as e:  # noqa: BLE001 — a hook that fails must not hold a finished role
        print(f"save_report: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
