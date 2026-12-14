#!/usr/bin/env python3
"""
Copy lint — the visible text of a deck's slides, checked by script (no browser).

Until this script the only guard on slide copy was prose ("Never use: leverage, synergy…" in
design-craft.md, "no corporate filler" in deck-narrative.md), which a model reads and then
writes past. These are the countable tells; the judgment ones stay with design-crit.

Per slide (cheap, regex only — also run by the slide-write hook and on every qa.py run):
  copy.banned        FAIL  a filler/buzzword phrase from the default list (+ pack `copy.banned.add`,
                           − `copy.banned.allow`). One finding per hit. A WARN in a pack template
                           (its sample copy is replaced in every deck; the deck run FAILs survivors).
  copy.placeholder   FAIL  lorem ipsum, TODO/FIXME/XXX, [insert …], {{token}}, "your text here"
                           (+ `copy.placeholders.add`). Skipped on pack templates: a template's
                           sample copy is a placeholder by design.
  copy.tbd           WARN  TBD / TBC / TBA: sometimes the honest state of a date, never a finish.
  copy.stock-name    FAIL  stock person and company names (John Doe, Jane Smith, Contoso, Acme Corp…).
                           The active pack's own id and name words are allowed automatically (a
                           pack called ACME may say Acme), plus `copy.placeholders.allow`.
                           Skipped on pack templates.
  copy.stock-word    WARN  vocabulary a model reaches for and a person rarely does (pivotal,
                           testament to, at its core, foster, navigate the…; + pack
                           `copy.stockWords.add`, − `.allow`). A prompt to reread the line and
                           use the plain word, never a FAIL (references/human-voice.md).
  copy.vague-referent WARN "a leading provider", "a major client", "one of the top banks": name it
                           from the source or cut it. Skipped on pack templates.
  copy.unmeasured    WARN  "significant savings", "dramatically faster" in a sentence with no
                           figure: say how much or cut the adjective. Skipped on pack templates.

Per deck (qa.py --deck-dir without --files, or this script with --deck-dir):
  copy.device.*      rhetorical devices with a per-deck budget — over budget is a WARN, at
                     2 × budget + 1 a FAIL (a tic, not a device). One finding per device:
                       contrast-frame       "Not X. Y.", "not just X, but Y", "X, not Y", "isn't X, it's Y"
                       where-meets          "where X meets Y"
                       two-fragment-heading heading "X. Y."
                       negation-run         "No X, no Y"
                     budgets in `copy.budgets` (defaults 2 / 1 / 1 / 1).
                     A contrast frame the deck did not write is not counted: its sentence stands
                     word for word in Input/source-notes.md or Input/source-tables.md, or on the
                     `Required text:` line of deck-brief.md.
                     Three more are WARN only, however often they recur — they mark a deck
                     that explains itself, and no count of them is a verdict:
                       signpost             "Let's dive in", "Here's the thing", "Here's why"   (1)
                       takeaway             "Key takeaway", "Ultimately", "At the end of the day",
                                            "this highlights the importance of"               (1)
                       colon-reveal         "The answer: simple."                              (2)
  copy.repeated-sentence WARN  a sentence of ≥ `copy.repeatedSentenceMinWords` (6) words, word
                     for word on two or more slides. One finding per sentence.
  copy.dash-density  WARN  em/en dashes as punctuation (not 2024–2026 ranges): at least `floor`
                     (8) in the deck and at least one per `charsPerDash` (500) characters. Off
                     unless the pack sets `copy.dashDensity.enabled`.

Every finding carries a check id, the slide file (or "deck") and a text; a deck's waivers.json
(waivers.py) can waive one by that id, slide and a target inside the text.

Usage:
    check_copy.py FILE...                 # per-slide rules on these files
    check_copy.py --deck-dir D            # every slide of the deck + the deck-level rules
    check_copy.py --templates             # the active pack's templates (template mode)
    … [--json]
Exit 1 when an unwaived FAIL remains.
"""
import argparse
import html
import json
import os
import re
import sys
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")

# Filler and buzzwords that stand in for a fact. Kept to words whose literal use is rare on a
# business slide ("robust", "powerful", "ecosystem" are left to the pack: a data platform deck
# says them literally). Whole words, case-insensitive; a phrase matches across any whitespace.
DEFAULT_BANNED = [
    "leverage", "leverages", "leveraging", "leveraged", "synergy", "synergies", "synergistic",
    "holistic", "seamless", "seamlessly", "cutting-edge", "best-in-class", "world-class",
    "game-changer", "game-changing", "game changer", "paradigm shift", "state-of-the-art",
    "next-generation", "next-gen", "revolutionary", "revolutionize", "revolutionise",
    "transformative", "unprecedented", "unlock", "unlocks", "unlocking", "unleash", "empower",
    "empowers", "empowering", "supercharge", "turbocharge", "delve", "tapestry", "plethora",
    "myriad", "embark", "elevate", "elevates", "elevating", "reimagine", "reimagined",
    "move the needle", "low-hanging fruit", "best of breed", "one-stop shop", "value-add",
    "in today's fast-paced", "ever-evolving", "ever-changing landscape", "exciting",
]

# Text left by a template or a model, never meant to ship.
DEFAULT_PLACEHOLDERS = [
    r"lorem ipsum", r"dolor sit amet", r"\bTODO\b", r"\bFIXME\b", r"\bXXX+\b",
    r"\[\s*insert\b[^\]]*\]", r"\[\s*(?:your |client |company )?(?:company|client|brand|product|customer) name\s*\]",
    r"\{\{\s*[\w.-]+\s*\}\}", r"\byour (?:text|title|headline|copy|content) here\b",
    r"\bplaceholder text\b", r"\bsample text\b",
]
TBD_RE = re.compile(r"\b(?:TBD|TBC|TBA)\b")
DEFAULT_STOCK_NAMES = [
    "John Doe", "Jane Doe", "John Smith", "Jane Smith", "Joe Bloggs", "Max Mustermann",
    "Erika Mustermann", "Acme", "Contoso", "Fabrikam", "Initech", "Globex", "Northwind Traders",
    "Wayne Enterprises", "Umbrella Corp", "Example Corp", "Company X", "Client X", "Lorem Corp",
]

# Vocabulary a model reaches for and a person rarely does. A WARN, never a FAIL: the fix is
# the plain word, and several of these are literal in some decks (references/human-voice.md).
DEFAULT_STOCK_WORDS = [
    "testament to", "multifaceted", "pivotal", "intricate", "realm", "foster", "fosters",
    "fostering", "underscore", "underscores", "underscoring", "showcasing", "resonate", "resonates", "unwavering", "vibrant", "bustling", "palpable",
    "beacon", "symphony of", "at its core", "worth noting", "navigate the", "navigating the",
    "landscape of", "in the realm of", "a wide range of", "plays a crucial role",
    "plays a key role", "it is important to note",
]
# "a leading provider", "one of the top banks": a referent the source could have named.
VAGUE_REFERENT_RE = re.compile(
    r"\b(?:a|an|one of the|some of the|several)\s+"
    r"(?:leading|major|large|global|well-known|top|prominent|renowned|big|key)\s+(?:[\w-]+\s+)?"
    r"(?:clients?|customers?|compan(?:y|ies)|banks?|retailers?|providers?|vendors?|stud(?:y|ies)|"
    r"reports?|tools?|platforms?|players?|manufacturers?|organi[sz]ations?|firms?|partners?|"
    r"analysts?|brands?|insurers?|operators?)\b", re.I)
# "significant savings" with no figure in the sentence
UNMEASURED_RE = re.compile(
    r"\b(?:significant|substantial|considerable|dramatic|massive|tremendous|huge)(?:ly)?\s+"
    r"(?:[\w-]+\s+)?(?:savings?|improvements?|improved?|reductions?|reduced?|gains?|increases?|"
    r"increased?|growth|benefits?|impact|faster|cheaper|lower|higher|better|uplift|efficienc(?:y|ies))\b",
    re.I)

DEFAULT_BUDGETS = {"contrastFrame": 2, "whereMeets": 1, "twoFragmentHeading": 1, "negationRun": 1,
                   "signpost": 1, "takeaway": 1, "colonReveal": 2}
# devices that mark a deck explaining itself: a prompt to reread, never a FAIL
WARN_ONLY_DEVICES = {"signpost", "takeaway", "colonReveal"}
DEVICE_IDS = {"contrastFrame": "copy.device.contrast-frame", "whereMeets": "copy.device.where-meets",
              "twoFragmentHeading": "copy.device.two-fragment-heading",
              "negationRun": "copy.device.negation-run",
              "signpost": "copy.device.signpost", "takeaway": "copy.device.takeaway",
              "colonReveal": "copy.device.colon-reveal"}
DEVICE_LABELS = {"contrastFrame": 'contrast frames ("Not X. Y.", "not just X, but Y", "X, not Y")',
                 "whereMeets": '"where X meets Y"',
                 "twoFragmentHeading": 'two-fragment headings "X. Y."',
                 "negationRun": 'negation runs "No X, no Y"',
                 "signpost": 'signposts ("Let\'s dive in", "Here\'s the thing")',
                 "takeaway": 'takeaway lines ("Key takeaway", "Ultimately", "this highlights the importance of")',
                 "colonReveal": 'colon reveals ("The answer: simple.")'}
SIGNPOST_RES = [
    re.compile(r"\blet[\'’]?s\s+(?:dive|dig|jump|explore|unpack|break\s+(?:it|this)\s+down|take\s+a\s+(?:closer\s+)?look)\b", re.I),
    re.compile(r"\bhere[\'’]?s\s+(?:the\s+thing|why|the\s+kicker|the\s+catch)\b", re.I),
    re.compile(r"\b(?:simply\s+put|in\s+a\s+nutshell|the\s+bottom\s+line\s+is)\b", re.I),
]
TAKEAWAY_RES = [
    re.compile(r"\bkey\s+takeaways?\b", re.I),
    re.compile(r"\bthe\s+(?:lesson|takeaway|moral)\s+(?:here\s+)?is\b", re.I),
    re.compile(r"\b(?:at\s+the\s+end\s+of\s+the\s+day|in\s+conclusion|in\s+the\s+end|ultimately)\b", re.I),
    re.compile(r"\bwhat\s+(?:really\s+|truly\s+)?matters\s+(?:most\s+)?is\b", re.I),
    re.compile(r"\bthis\s+(?:highlights|underscores|demonstrates|illustrates|shows)\s+the\s+"
               r"(?:importance|value|need|power)\b", re.I),
    re.compile(r"\b(?:it|this)\s+(?:is|was)\s+(?:never|always|really|all)\s+about\b", re.I),
]
# "The answer: simple." — a sentence that is a short noun phrase, a colon and a one-to-three-word reveal
COLON_REVEAL_RE = re.compile(
    r"(?:^|(?<=[.!?]\s))(?:The|Our|Your|Their|Its)\s+[\w'’-]+(?:\s+[\w'’-]+){0,2}:\s+"
    r"[\w'’-]+(?:\s+[\w'’-]+){0,2}[.!]?(?=$|\s+[A-Z])")

CONTRAST_RES = [
    # "Not a platform. A practice." — a short sentence opening with Not, then another sentence
    re.compile(r"(?:^|(?<=[.!?:]\s))Not\s+[^.!?]{1,60}[.!?]\s+[A-Z][^.!?]{0,80}"),
    re.compile(r"\bnot\s+(?:just|only|merely|simply)\b[^.!?]{1,80}?\bbut\b", re.I),
    re.compile(r"\b(?:isn't|is not|aren't|are not|wasn't|was not)\s+(?:just\s+|about\s+)?[^.!?,;]{1,40}[,;—–]\s*"
               r"(?:it's|it is|they're|they are|it was|this is)\b", re.I),
    re.compile(r"\w,\s+not\s+(?!only\b|just\b|yet\b|least\b)[a-z]", re.I),
]
WHERE_MEETS_RE = re.compile(r"\bwhere\s+[\w'’-]+(?:\s+[\w'’-]+){0,3}\s+meets?\s+\w", re.I)
NEGATION_RE = re.compile(r"\bNo\s+[^.,;\n]{1,30}(?:,\s*no\s|\.\s+No\s)")
TWO_FRAGMENT_RE = re.compile(r"^[^.?!]{2,48}[.!]\s+[^.?!]{2,55}[.!]?$")
# a full stop inside an abbreviation does not end a fragment or a sentence
ABBR_RE = re.compile(r"\b(?:St|Dr|Mr|Mrs|Ms|No|Nr|Co|Inc|Ltd|vs|approx|incl|e\.g|i\.e|etc|Fig|p\.a)\.", re.I)
DASH_RE = re.compile(r"(?<!\d)\s*[—–]\s*(?!\d)|(?<=\D)[—–](?=\D)")

SKIP_TAGS = {"script", "style", "template", "noscript", "head", "title", "defs", "metadata",
             "desc", "clippath", "lineargradient", "radialgradient", "pattern", "symbol",
             "mask", "filter", "marker"}
BLOCK_TAGS = {"address", "article", "aside", "blockquote", "body", "br", "dd", "div", "dl", "dt",
              "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr",
              "li", "main", "nav", "ol", "p", "section", "table", "tbody", "td", "tfoot", "th",
              "thead", "tr", "ul", "caption", "text", "tspan", "foreignobject", "svg", "g"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
             "source", "track", "wbr", "path", "rect", "circle", "line", "polyline", "polygon",
             "ellipse", "use", "stop", "image"}
HEADING_TAGS = {"h1", "h2", "h3", "h4"}
SR_ONLY = {"sr-only", "visually-hidden"}

def is_speaker_notes(tag, attrs):
    """A speaker-notes container, as pptx-export's extract_ir.py reads them: aside.notes,
    aside.speaker-notes, .speaker-notes, [data-speaker-notes]. Hidden on the slide; the
    presenter's text, not the slide's."""
    a = dict(attrs)
    cls = set((a.get("class") or "").split())
    return ((tag == "aside" and cls & {"notes", "speaker-notes"}) or "speaker-notes" in cls
            or "data-speaker-notes" in a)


# ── reading the visible copy ─────────────────────────────────────────────────

class _Reader(HTMLParser):
    """Blocks of visible text, each {'text', 'heading', 'notes'}; script/style/hidden parts
    skipped. Speaker notes are kept as blocks of their own with notes=True: the per-slide
    checks read them (a placeholder in a note still reaches the presenter), the deck-level
    counts do not (a note is not slide copy)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.buf, self.stack = [], [], []
        self.skip_depth = 0
        self.heading_depth = 0
        self.notes_depth = 0

    def _flush(self):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if t:
            self.blocks.append({"text": t, "heading": self.heading_depth > 0 and not self.notes_depth,
                                "notes": self.notes_depth > 0})
        self.buf = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = dict(attrs)
        if tag in VOID_TAGS:
            if tag in BLOCK_TAGS:
                self._flush()
            return
        hidden = (tag in SKIP_TAGS or "hidden" in a or (a.get("aria-hidden") or "").lower() == "true"
                  or SR_ONLY & set((a.get("class") or "").split()))
        if self.skip_depth or hidden:
            self.skip_depth += 1
            self.stack.append((tag, True, False))
            return
        notes = is_speaker_notes(tag, attrs)
        if tag in BLOCK_TAGS or notes:
            self._flush()
        if tag in HEADING_TAGS:
            self.heading_depth += 1
        if notes:
            self.notes_depth += 1
        self.stack.append((tag, False, notes))

    def handle_startendtag(self, tag, attrs):
        if tag.lower() in BLOCK_TAGS and not self.skip_depth:
            self._flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID_TAGS:
            return
        # pop to the matching open tag (HTML in the wild leaves some unclosed)
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for t, skipped, notes in reversed(self.stack[i:]):
                    if skipped:
                        self.skip_depth -= 1
                        continue
                    if t in HEADING_TAGS:
                        self._flush()  # the heading's text is one block, flagged as a heading
                        self.heading_depth = max(0, self.heading_depth - 1)
                    if notes:
                        self._flush()
                        self.notes_depth = max(0, self.notes_depth - 1)
                del self.stack[i:]
                break
        if tag in BLOCK_TAGS and not self.skip_depth:
            self._flush()

    def handle_data(self, data):
        if not self.skip_depth:
            self.buf.append(data)

    def close(self):
        super().close()
        self._flush()


def read_blocks(source):
    """Visible text blocks of one slide's HTML (string)."""
    m = re.search(r"<body\b[^>]*>(.*)</body\s*>", source, re.S | re.I)
    body = m.group(1) if m else source
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.S)
    r = _Reader()
    r.feed(body)
    r.close()
    for b in r.blocks:
        b["text"] = b["text"].replace("’", "'").replace("‘", "'").replace(" ", " ")
    return r.blocks


def sentences_of(text):
    protected = ABBR_RE.sub(lambda m: m.group(0).replace(".", "․"), text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", protected)
    return [p.replace("․", ".").strip() for p in parts if re.search(r"[A-Za-z]", p)]


def _sentence_at(text, i):
    """The sentence of `text` that holds the character at i."""
    start = 0
    for s in sentences_of(text):
        j = text.find(s, start)
        if j <= i < j + len(s) + 1:
            return s
        start = max(start, j + 1) if j >= 0 else start
    return text


def _clip(s, n=90):
    s = s.strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# ── configuration from the pack ──────────────────────────────────────────────

def _phrase_re(p):
    body = r"\s+".join(re.escape(w) for w in p.split())
    return re.compile(r"(?<![\w-])" + body + r"(?![\w-])", re.I)


class Config:
    def __init__(self, ds=None):
        get = (lambda k, d=None: ds.get(k, d)) if ds is not None else (lambda k, d=None: d)
        allow = {w.lower() for w in (get("copy.banned.allow", []) or [])}
        banned = [w for w in DEFAULT_BANNED if w.lower() not in allow]
        banned += [w for w in (get("copy.banned.add", []) or []) if w.lower() not in allow]
        self.banned = [(w, _phrase_re(w)) for w in dict.fromkeys(banned)]
        ph_allow = {w.lower() for w in (get("copy.placeholders.allow", []) or [])}
        # the pack's own name: a pack called ACME writes Acme as its brand, not as a stand-in
        if ds is not None:
            for raw in (ds.id, ds.name):
                for w in re.findall(r"[A-Za-z][\w-]+", str(raw or "")):
                    if w.lower() not in {"design", "system", "pack", "the"}:
                        ph_allow.add(w.lower())
        self.placeholders = [re.compile(p, re.I if not re.search(r"\\b[A-Z]{3,}", p) else 0)
                             for p in DEFAULT_PLACEHOLDERS]
        for p in get("copy.placeholders.add", []) or []:
            self.placeholders.append(_phrase_re(p))
        sw_allow = {w.lower() for w in (get("copy.stockWords.allow", []) or [])} | allow
        soft = [w for w in DEFAULT_STOCK_WORDS if w.lower() not in sw_allow]
        soft += [w for w in (get("copy.stockWords.add", []) or []) if w.lower() not in sw_allow]
        self.soft = [(w, _phrase_re(w)) for w in dict.fromkeys(soft)]
        self.stock = [(n, _phrase_re(n)) for n in DEFAULT_STOCK_NAMES
                      if not (set(w.lower() for w in n.split()) & ph_allow) and n.lower() not in ph_allow]
        b = dict(DEFAULT_BUDGETS)
        b.update({k: int(v) for k, v in (get("copy.budgets", {}) or {}).items() if k in DEFAULT_BUDGETS})
        self.budgets = b
        self.repeat_min_words = int(get("copy.repeatedSentenceMinWords", 6) or 6)
        dd = get("copy.dashDensity", {}) or {}
        if isinstance(dd, bool):
            dd = {"enabled": dd}
        self.dash_enabled = bool(dd.get("enabled", False))
        self.dash_floor = int(dd.get("floor", 8))
        self.dash_chars = int(dd.get("charsPerDash", 500))


def _finding(check, slide, severity, text, **extra):
    d = {"check": check, "slide": slide, "severity": severity, "text": text}
    d.update(extra)
    return d


# ── per-slide rules ──────────────────────────────────────────────────────────

def lint_slide(name, blocks, cfg, template_mode=False):
    out = []
    for b in blocks:
        before = len(out)
        _lint_block(name, b, cfg, template_mode, out)
        if b.get("notes"):
            for f in out[before:]:
                f["text"] = "speaker notes: " + f["text"]
                f["notes"] = True
    return out


def _lint_block(name, b, cfg, template_mode, out):
    t = b["text"]
    for word, rx in cfg.banned:
        for m in rx.finditer(t):
            sent = _sentence_at(t, m.start())
            # a template's sample copy is replaced in every deck that copies it, and the deck
            # run FAILs whatever survives; in the template itself it is the pack owner's note
            out.append(_finding("copy.banned", name, "WARN" if template_mode else "FAIL",
                                f'banned phrase "{m.group(0)}" in: "{_clip(sent)}"', match=word))
    for word, rx in cfg.soft:
        for m in rx.finditer(t):
            out.append(_finding("copy.stock-word", name, "WARN",
                                f'stock word "{m.group(0)}" in: "{_clip(_sentence_at(t, m.start()))}" '
                                f"— reread it; use the plain word", match=word))
    if template_mode:
        return
    for m in VAGUE_REFERENT_RE.finditer(t):
        out.append(_finding("copy.vague-referent", name, "WARN",
                            f'vague referent "{m.group(0)}" in: "{_clip(_sentence_at(t, m.start()))}" '
                            f"— name it from the source, or cut it"))
    for m in UNMEASURED_RE.finditer(t):
        sent = _sentence_at(t, m.start())
        if not re.search(r"\d", sent):
            out.append(_finding("copy.unmeasured", name, "WARN",
                                f'"{m.group(0)}" with no figure in: "{_clip(sent)}" — say how much, '
                                f"or cut the adjective"))
    for rx in cfg.placeholders:
        for m in rx.finditer(t):
            out.append(_finding("copy.placeholder", name, "FAIL",
                                f'placeholder "{m.group(0)}" in: "{_clip(t)}"'))
    for m in TBD_RE.finditer(t):
        out.append(_finding("copy.tbd", name, "WARN", f'"{m.group(0)}" in: "{_clip(t)}"'))
    for n, rx in cfg.stock:
        for m in rx.finditer(t):
            out.append(_finding("copy.stock-name", name, "FAIL",
                                f'stock name "{m.group(0)}" in: "{_clip(t)}"'))


# ── text the writer was given ────────────────────────────────────────────────

SOURCE_FILES = (os.path.join("Input", "source-notes.md"), os.path.join("Input", "source-tables.md"))
# `- **Required text:** …` in deck-brief.md, with the indented lines under it
REQUIRED_TEXT_RE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*)?Required text[ \t]*:(?:\*\*)?(.*(?:\n[ \t]+\S.*)*)",
                              re.I | re.M)


def _plain(text):
    """Text as it compares word for word: markdown marks, quote style, case and line wraps
    do not make a sentence a different sentence."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"(?m)^[ \t]*>[ \t]?", "", text)
    return " ".join(re.sub(r"[*_`]", "", text).split()).casefold()


def given_texts(deck_dir):
    """What the deck's writer was handed to quote: the source notes, the source tables and the
    brief's required text."""
    def read(rel):
        try:
            with open(os.path.join(deck_dir, rel), encoding="utf-8") as f:
                return f.read()
        except (OSError, UnicodeDecodeError):
            return ""
    texts = [read(rel) for rel in SOURCE_FILES]
    texts += REQUIRED_TEXT_RE.findall(read("deck-brief.md"))
    return [p for p in (_plain(t) for t in texts) if p]


def _is_given(passage, given):
    p = _plain(passage).strip(" .!?:;\"'")
    return bool(p) and any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", g) for g in given)


def _passage(text, start, end):
    """The whole sentence or sentences of `text` that hold text[start:end]."""
    first, last = _sentence_at(text, start), _sentence_at(text, max(start, end - 1))
    a = text.find(first)
    b = text.find(last, max(a, 0))
    return first if first == last or a < 0 or b < 0 else text[a:b + len(last)]


# ── deck-level rules ─────────────────────────────────────────────────────────

def device_hits(name, blocks, given=(), quoted=None):
    """{budget_key: [(slide, snippet), ...]} for one slide. A contrast frame whose sentence is
    in `given` goes to `quoted` instead."""
    hits = {k: [] for k in DEFAULT_BUDGETS}
    for b in blocks:
        t = b["text"]
        if b["heading"]:
            h = ABBR_RE.sub(lambda m: m.group(0).replace(".", "․"), t)
            if TWO_FRAGMENT_RE.match(h) and len(t.split()) <= 14:
                hits["twoFragmentHeading"].append((name, t))
        spans = []
        for rx in CONTRAST_RES:
            for m in rx.finditer(t):
                # one sentence holding two forms ("not just X, but Y, not Z") is one use
                if not any(a <= m.start() < b for a, b in spans):
                    spans.append((m.start(), m.end()))
                    if given and _is_given(_passage(t, m.start(), m.end()), given):
                        if quoted is not None:
                            quoted.append((name, _sentence_at(t, m.start())))
                    else:
                        hits["contrastFrame"].append((name, _sentence_at(t, m.start())))
        for m in WHERE_MEETS_RE.finditer(t):
            hits["whereMeets"].append((name, _sentence_at(t, m.start())))
        for m in NEGATION_RE.finditer(t):
            hits["negationRun"].append((name, _sentence_at(t, m.start())))
        for key, res in (("signpost", SIGNPOST_RES), ("takeaway", TAKEAWAY_RES)):
            seen = set()
            for rx in res:
                for m in rx.finditer(t):
                    sent = _sentence_at(t, m.start())
                    if sent not in seen:          # one sentence, one use
                        seen.add(sent)
                        hits[key].append((name, sent))
        for m in COLON_REVEAL_RE.finditer(ABBR_RE.sub(lambda a: a.group(0).replace(".", "․"), t)):
            hits["colonReveal"].append((name, m.group(0).strip()))
    return hits


def lint_deck(per_slide_blocks, cfg, given=()):
    """Deck-level findings from {slide: blocks}, slides in deck order. Speaker notes are not
    slide copy: they count toward no device budget, repeat or dash density. `given` is the
    text the writer was handed (given_texts)."""
    per_slide_blocks = {n: [b for b in bl if not b.get("notes")] for n, bl in per_slide_blocks.items()}
    out = []
    all_hits = {k: [] for k in DEFAULT_BUDGETS}
    quoted = []
    for name, blocks in per_slide_blocks.items():
        for k, v in device_hits(name, blocks, given, quoted).items():
            all_hits[k] += v
    for key, hits in all_hits.items():
        budget = cfg.budgets[key]
        n = len(hits)
        if n <= budget:
            continue
        sev = "FAIL" if (n >= 2 * budget + 1 and key not in WARN_ONLY_DEVICES) else "WARN"
        where = "; ".join(f'{s[:2]}: "{_clip(x, 50)}"' for s, x in hits[:4])
        skipped = (f" (not counted: {len(quoted)} quoted from the sources or required by the brief)"
                   if key == "contrastFrame" and quoted else "")
        out.append(_finding(DEVICE_IDS[key], "deck", sev,
                            f"{DEVICE_LABELS[key]} ×{n}, budget {budget}"
                            f"{' (a tic, not a device)' if sev == 'FAIL' else ''} — {where}"
                            + (" …" if n > 4 else "") + skipped, count=n, budget=budget,
                            hits=[{"slide": s, "text": x} for s, x in hits]))

    # the same sentence on two or more slides
    seen = {}
    for name, blocks in per_slide_blocks.items():
        for b in blocks:
            for s in sentences_of(b["text"]):
                key = re.sub(r"[^\w\s]", "", s.lower()).strip()
                if len(key.split()) < cfg.repeat_min_words:
                    continue
                seen.setdefault(key, {"text": s, "slides": []})
                if name not in seen[key]["slides"]:
                    seen[key]["slides"].append(name)
    for key, v in seen.items():
        if len(v["slides"]) >= 2:
            later = v["slides"][1:]
            out.append(_finding("copy.repeated-sentence", later[0], "WARN",
                                f'sentence repeated verbatim on {", ".join(v["slides"])}: "{_clip(v["text"])}"',
                                slides=v["slides"]))

    if cfg.dash_enabled:
        text = " ".join(b["text"] for blocks in per_slide_blocks.values() for b in blocks)
        n = len(DASH_RE.findall(text))
        if n >= cfg.dash_floor and len(text) <= n * cfg.dash_chars:
            out.append(_finding("copy.dash-density", "deck", "WARN",
                                f"{n} em/en dashes in {len(text)} characters of copy (one per "
                                f"{len(text) // max(n, 1)}; flagged at ≥ {cfg.dash_floor} and one per "
                                f"≤ {cfg.dash_chars}) — use a comma, a colon or a full stop where each is natural",
                                count=n))
    return out


# ── entry points ─────────────────────────────────────────────────────────────

def _in_pack(path, ds):
    if ds is None:
        return False
    try:
        root = os.path.abspath(ds.root)
        return os.path.commonpath([os.path.abspath(path), root]) == root
    except ValueError:
        return False


def lint_files(paths, ds=None, deck=False, template_mode=None):
    """Findings for these files; deck-level rules too when deck=True.
    template_mode: None = decide per file (inside the pack root → template)."""
    cfg = Config(ds)
    findings, per_slide = [], {}
    for p in paths:
        name = os.path.basename(p)
        try:
            src = open(p, encoding="utf-8").read()
        except OSError as e:
            findings.append(_finding("copy.error", name, "FAIL", f"cannot read: {e}"))
            continue
        blocks = read_blocks(src)
        per_slide[name] = blocks
        tm = _in_pack(p, ds) if template_mode is None else template_mode
        findings += lint_slide(name, blocks, cfg, template_mode=tm)
    if deck:
        # the deck folder is where its slides are
        given = given_texts(os.path.dirname(os.path.abspath(paths[0]))) if paths else []
        findings += lint_deck(per_slide, cfg, given)
    return findings


def deck_slides(deck_dir):
    """The deck's live slide files, deck-state.json's list when it has one (as qa.py)."""
    on_disk = sorted(f for f in os.listdir(deck_dir) if SLIDE_RE.match(f))
    known = None
    sp = os.path.join(deck_dir, "deck-state.json")
    if os.path.isfile(sp):
        try:
            known = {s["file"] for s in json.load(open(sp, encoding="utf-8")).get("slides", []) or []
                     if s.get("file")}
        except Exception:
            known = None
    names = sorted(known & set(on_disk)) if known else on_disk
    return [os.path.join(deck_dir, n) for n in names]


def format_findings(findings, waived_keys=frozenset()):
    lines = []
    for f in findings:
        tag = "WAIVED" if id(f) in waived_keys or f.get("waived") else f["severity"]
        lines.append(f"  {tag:<6} {f['check']}  {f['text']}")
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("files", nargs="*", metavar="FILE")
    ap.add_argument("--deck-dir", help="lint every slide of this deck plus the deck-level rules")
    ap.add_argument("--templates", action="store_true", help="lint the active pack's templates (template mode)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    from ds_config import load
    import waivers as waivers_mod
    deck_dir = os.path.abspath(args.deck_dir) if args.deck_dir else None
    ds = load(deck_dir=deck_dir)
    if args.templates:
        import glob
        paths = sorted(glob.glob(os.path.join(ds.templates_dir, "*.html")))
        findings = lint_files(paths, ds, deck=False, template_mode=True)
    elif deck_dir:
        paths = deck_slides(deck_dir)
        if args.files:
            wanted = {os.path.basename(f) for f in args.files}
            paths = [p for p in paths if os.path.basename(p) in wanted]
        findings = lint_files(paths, ds, deck=not args.files)
    elif args.files:
        paths = [os.path.abspath(f) for f in args.files]
        findings = lint_files(paths, ds, deck=False)
    else:
        ap.error("pass FILE(s), --deck-dir or --templates")

    report = None
    if deck_dir:
        report = waivers_mod.apply(deck_dir, ds, findings,
                                   scope={os.path.basename(p) for p in paths}, whole_deck=not args.files)
    fails = [f for f in findings if f["severity"] == "FAIL" and not f.get("waived")]
    n_fail = len(fails) + (report["extra_failures"] if report else 0)
    if args.json:
        print(json.dumps({"findings": findings, "waivers": report, "failures": n_fail,
                          "pass": n_fail == 0}, indent=2, ensure_ascii=False))
    else:
        by = {}
        for f in findings:
            by.setdefault(f["slide"], []).append(f)
        for slide, fs in by.items():
            print(slide)
            for line in format_findings(fs):
                print(line)
        if report:
            for line in waivers_mod.format_report(report):
                print(line)
        warns = sum(1 for f in findings if f["severity"] == "WARN" and not f.get("waived"))
        print(f"\n{n_fail} copy FAIL(s), {warns} WARN(s) across {len(paths)} file(s). [{ds.name}]"
              if n_fail or warns else f"Copy clean across {len(paths)} file(s). [{ds.name}]")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
