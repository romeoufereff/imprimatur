#!/usr/bin/env python3
"""owner_claims.py: an audit report may state an owner decision only when it is on record.

    owner_claims.py --deck-dir D [REPORT.md ...]     (default: D/handoff/5-*.md, D/audits/*.md)
    owner_claims.py --deck-dir D -                   (the report on stdin)

On the example deck of 2026-12-14 the brand audit called a designer's cover-title deviation
"already accepted by the owner". Nobody had accepted it: the designer's own Deviations line said
so, and the audit repeated it as the owner's word, which turns a finding the owner should see
into one nobody routes. An owner decision exists in the deck folder or nowhere:

  waivers.json          an entry for that slide (or "deck"): the owner's exception to a finding
                        (roles never write waivers — the owner does)
  deck-state.json       skeleton.approved (the structure, phase 2), review.accepted (the deck,
                        the end of phase 9) — `imprimatur next --record …`

A sentence that says the owner / user / client accepted, approved, signed off, agreed, waived,
chose or confirmed something is a claim. It is backed when it names a slide that has a waiver
(or a deck-level waiver exists), or names the structure / skeleton / outline with the skeleton
approved, or the deck / review with the deck accepted. Anything else is printed UNSUPPORTED and
the exit code is 1. A sentence that asks, offers or leaves the decision open ("the owner can
waive", "ask the owner to accept", "not accepted by the owner", "until the owner decides"), says
the decision is still to be made ("Owner decides: add a waiver, or …") or denies one ("nothing in
the folder shows the owner approved it") is not a claim. `imprimatur check audits` runs this on the reports saved in the deck
folder.

A pack's own vocabulary is not a decision: the house pack names its accent role the decision
colour (`diagram.decisionRole`), so "owner purple matches the locked decision colour" (a risk
owner's column) said nothing about the owner. The active pack's role and term names that
hold a decision word (`decisionRole` -> decision colour / role / tint / card; any role key or
token name; a `terms` list if the pack keeps one) are blanked before a sentence is read, so
only the words outside them can make it a claim.
"""
import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import waivers  # noqa: E402

WHO = r"(?:owner|user|client|art director|stakeholders?)"
DECIDED = (r"(?:accept\w*|approv\w*|sign(?:ed|s)?[- ]off|agree\w*|waiv\w*|ok(?:'?d|ayed)|sanction\w*|"
           r"decid\w*|decision|chose|chosen|confirm\w*|green[- ]?lit|blessed|endorsed)")
CLAIM_RES = [
    re.compile(rf"\b{WHO}(?:'s)?\b[^.;:\n]{{0,48}}?\b{DECIDED}", re.I),
    re.compile(rf"\b{DECIDED}\b[^.;:\n]{{0,28}}?\bby (?:the )?{WHO}\b", re.I),
    re.compile(rf"\b{WHO}[- ](?:approved|accepted|sanctioned|agreed|signed[- ]off)\b", re.I),
]
VERB_RE = re.compile(rf"\b{DECIDED}", re.I)
# the decision is open, asked for, conditional or denied: one of these among the four words
# before the decision verb means the sentence does not say the decision was made
OPEN_WORDS = {"can", "could", "may", "might", "should", "would", "must", "will", "shall", "need", "needs",
              "to", "ask", "asks", "asked", "asking", "whether", "if", "until", "unless", "pending", "awaiting",
              "await", "not", "never", "no", "without", "nobody", "none", "for", "let", "lets", "yet", "once",
              "when", "before", "isn't", "wasn't", "hasn't", "hadn't", "didn't", "doesn't", "won't", "cannot"}
# "Owner decides: …": the decision is still to be made ("Owner accepts this" is a claim)
STILL_OPEN_RE = re.compile(rf"\b{WHO}\s+decides?\b(?!\s+(?:to|that|on|against|in)\b)", re.I)
# "Nothing in the folder shows the owner approved it": the clause denies what it goes on to name
DENIED_RE = re.compile(r"^\W*(?:nothing|no|nobody|none|neither)\b[^,;:]*?\b(?:shows?|says?|records?|states?|proves?)\b[^,;:]*$", re.I)
SLIDE_RES = [re.compile(r"\bslides?\s*#?\s*(\d{1,2})\b", re.I), re.compile(r"\b(\d{2})-[a-z0-9][\w-]*(?:\.html)?\b", re.I),
             re.compile(r"\bS(\d{1,2})\b")]
STRUCTURE_RE = re.compile(r"\b(?:skeleton|structure|outline|storyline|story ?line|narrative arc|slide order)\b", re.I)
DECK_RE = re.compile(r"\b(?:the deck|deck as a whole|review round|final review|the review)\b", re.I)


# what a role prefix names in prose: "decisionRole" -> "decision colour", "decision card", ...
TERM_NOUNS = ("colour", "color", "colours", "colors", "role", "tint", "card", "cards", "fill", "chip", "chips", "accent", "token")
_ROLE_KEY = re.compile(r"^([a-z]+(?:[A-Z][a-z]+)*?)(?:Tint)?(?:Role|Roles|Meaning|Colou?r)$")


def _words_of(key):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(key)).replace("-", " ").replace("_", " ").lower().strip()


def pack_terms(deck=None, data=None):
    """The active pack's own names that hold a decision word (so they are never read as one):
    every role key and token name, every `<x>Role` key as "<x> colour / role / tint / card …",
    and a top-level `terms` list. `data` is a design-system.json already read (tests)."""
    if data is None:
        try:
            import ds_config
            root = ds_config.find_root(deck_dir=deck) if deck else ds_config.find_root()
            data = json.load(open(os.path.join(root, ds_config.MANIFEST_NAME), encoding="utf-8")) if root else {}
        except Exception:
            data = {}
    out = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).startswith("$"):
                    continue
                m = _ROLE_KEY.match(str(k))
                if m and isinstance(v, str):
                    stem = _words_of(m.group(1))
                    out.update(f"{stem} {n}" for n in TERM_NOUNS)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(data)
    roles = data.get("roles") if isinstance(data, dict) else None
    for k, v in (roles or {}).items():
        if not str(k).startswith("$"):
            out.add(_words_of(k))
            if isinstance(v, str):
                out.add(_words_of(v))
    for t in (data.get("terms") or []) if isinstance(data, dict) and isinstance(data.get("terms"), list) else []:
        if isinstance(t, str):
            out.add(t.lower().strip())
    return sorted((t for t in out if t and VERB_RE.search(t)), key=len, reverse=True)


def mask_terms(sentence, terms):
    """The sentence with each pack term blanked (same length, so offsets and clauses keep)."""
    for t in terms or ():
        sentence = re.sub(r"\b" + r"[\s-]+".join(map(re.escape, t.split())) + r"\b", lambda m: "_" * len(m.group(0)), sentence, flags=re.I)
    return sentence


def sentences(text):
    """(line number, sentence, the slides its line names) for every sentence of every line;
    table cells are split too, and a row whose first cell is a slide number names that slide."""
    for n, line in enumerate(text.splitlines(), 1):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.lstrip().startswith("|") else [line]
        row = {int(cells[0])} if len(cells) > 1 and re.fullmatch(r"\d{1,2}", cells[0]) else set()
        line_slides = row | slides_named(line)
        for cell in cells:
            for s in re.split(r"(?<=[.!?])\s+", cell):
                if s.strip():
                    yield n, s.strip(), line_slides


def is_claim(sentence, terms=()):
    sentence = mask_terms(sentence, terms)
    for rx in CLAIM_RES:
        for m in rx.finditer(sentence):
            verbs = list(VERB_RE.finditer(sentence, m.start(), m.end()))
            if not verbs:
                continue
            v = verbs[-1] if rx is not CLAIM_RES[1] else verbs[0]
            if DENIED_RE.match(sentence[:v.start()]):
                continue
            if STILL_OPEN_RE.match(sentence, m.start()):
                continue
            lead = re.split(r"[;:,()\u2014\u2013]", sentence[max(0, v.start() - 48):v.start()])[-1]   # this clause only
            before = re.findall(r"[\w']+", lead)[-4:]
            if not any(w.lower() in OPEN_WORDS for w in before):
                return True
    return False


def slides_named(sentence):
    out = set()
    for rx in SLIDE_RES:
        out.update(int(x) for x in rx.findall(sentence))
    return out


def record(deck):
    """What the deck folder holds as the owner's decisions."""
    entries, err = waivers.read(deck)
    w_slides, w_deck = set(), False
    for w in entries if isinstance(entries, list) else []:
        s = str((w or {}).get("slide", "")).strip()
        if s.lower() == "deck":
            w_deck = True
        m = re.match(r"(\d{1,2})", os.path.basename(s))
        if m:
            w_slides.add(int(m.group(1)))
    state = {}
    p = os.path.join(deck, "deck-state.json")
    if os.path.isfile(p):
        try:
            state = json.load(open(p, encoding="utf-8")) or {}
        except (OSError, ValueError):
            state = {}
    return {"waived_slides": w_slides, "deck_waiver": w_deck,
            "skeleton": bool((state.get("skeleton") or {}).get("approved")),
            "accepted": bool((state.get("review") or {}).get("accepted")),
            "error": err}


def backed(sentence, rec, line_slides=()):
    named = slides_named(sentence) or set(line_slides)
    if named:
        return all(n in rec["waived_slides"] for n in named) or (rec["deck_waiver"] and re.search(r"\bwaiv", sentence, re.I) is not None)
    if STRUCTURE_RE.search(sentence):
        return rec["skeleton"]
    if DECK_RE.search(sentence) and rec["accepted"]:
        return True
    return rec["deck_waiver"] and re.search(r"\bwaiv", sentence, re.I) is not None


def unsupported(deck, text):
    """[(line, sentence)] of the claims of an owner decision the deck folder does not hold."""
    rec, terms = record(deck), pack_terms(deck)
    return [(n, s) for n, s, ls in sentences(text) if is_claim(s, terms) and not backed(s, rec, ls)]


def default_reports(deck):
    return sorted(glob.glob(os.path.join(deck, "handoff", "5-*.md")) + glob.glob(os.path.join(deck, "audits", "*.md")))


def check_reports(deck, paths):
    """{path: [(line, sentence)]} of unsupported claims, for the reports that have any."""
    out = {}
    for p in paths:
        try:
            text = sys.stdin.read() if p == "-" else open(p, encoding="utf-8").read()
        except OSError:
            continue
        bad = unsupported(deck, text)
        if bad:
            out[p] = bad
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("reports", nargs="*", help="report files, or - for stdin (default: the deck's saved audit reports)")
    a = ap.parse_args(argv)
    deck = os.path.abspath(a.deck_dir)
    paths = a.reports or default_reports(deck)
    if not paths:
        print("no audit report saved in the deck folder (handoff/5-*.md, audits/*.md): nothing to check")
        return 0
    found = check_reports(deck, paths)
    for p, bad in found.items():
        for n, s in bad:
            print(f"UNSUPPORTED  {os.path.basename(p) if p != '-' else 'stdin'}:{n}  {s[:200]}")
    if found:
        print(f"\n{sum(len(b) for b in found.values())} owner decision(s) stated that are not on record "
              "(waivers.json, deck-state.json skeleton.approved / review.accepted). Report the finding "
              "for the owner to decide instead; only the owner writes the record.")
        return 1
    print(f"owner claims: none unsupported in {len(paths)} report(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
