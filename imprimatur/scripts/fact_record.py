#!/usr/bin/env python3
"""
Fact record for restyles and refine rounds: did the deck's facts survive the change?

A restyle (deck-review foreign-deck mode) and a review round (deck-review § 4) both rewrite
slide markup, and nothing checked that a title, a figure or a name came through intact. This
records them before the change and checks them after:

    fact_record.py --deck-dir D --before        # record, per slide: title, figures, names
    ... the restyle or the refine round ...
    fact_record.py --deck-dir D --check         # exit 1: an item gone or altered with no reason
    echo "<why this item went>" | fact_record.py --deck-dir D --reason 03-f2
    echo "<why the slide went>" | fact_record.py --deck-dir D --reason-slide 07-roadmap.html
    fact_record.py --deck-dir D --list          # the record, one line per item
    fact_record.py --deck-dir D --gate          # exit 1 unless the last check was clean and current

Foreign deck (one HTML file holding every slide; slides are the outermost elements matching
--slide, which takes `.class`, `tag` or `tag.class`):

    fact_record.py --deck deck.html --slide .slide --before
    fact_record.py --deck deck-restyled.html --slide .slide --record deck.fact-record.json --check

What is recorded (static HTML, no browser: <body> text with <script>/<style>/<title>, the
`id="page-number"` element and any `data-fact="skip"` subtree left out):
  title   the slide's first <h1>, else first <h2>, else first <h3>, whole.
  figure  numbers with what makes them a fact: currency (€450k, USD 2.1M), percentages and
          points (87 %, 3 pp), multipliers (4×), numbers with a unit from a fixed list (21 minutes,
          4 days, 12 FTE, 3 TB), dates (Q3 2026, H1, FY24, March 2026, 2026-03-12, 12/03/2026),
          and plain numbers (322, 2026). Thousands commas and spaces between number and unit are
          normalised away, so `1,200` = `1200` and `87%` = `87 %`.
  entity  capitalised multi-word names (Azure Data Lake, Bank of England), acronyms (SAP, ARR,
          S/4HANA), a capitalised word in mid-sentence (migrate to Snowflake), inner-capital
          words (SharePoint), and anything in double quotes or guillemets.
What it misses: numbers written as words ("two churned", "eleven"), a name at the start of a
sentence that is a single word ("Snowflake runs…"), lower-case names, a figure whose meaning
changed while its digits stayed ("87 % of users" → "87 % of sessions"), and text drawn in an
image or a canvas. A unit outside the list stays recorded as its bare number.

How the check reads the deck after the change: a figure is matched by its normalised form, a
title or an entity by its words anywhere in a slide's text (so a re-wrapped line or a new
<span> round a word of a name is not a loss; one that splits a word is). An item still on its slide is `kept`; found on another
slide, `moved` (reported, not a failure); found nowhere, `lost` — or `altered` when its slide
gained an unmatched item of the same kind (`87 %` → `85 %`, a reworded title). Lost and
altered items fail the check unless a reason is recorded for them.

Reasons cannot be boilerplate. One reason names one item (`--reason ID`), or one removed slide
(`--reason-slide FILE`, accepted only once that slide is gone from the deck, and covering only
the items that went with it). A reason must say something beyond the item itself: with the
item's own text, its id and every digit and punctuation mark taken out, at least 20 characters
must remain — and that remainder must not repeat another reason's (difflib ratio ≥ 0.85 counts
as a repeat), so "removed per owner (A)" and "removed per owner (B)" are one reason used twice.

The record (default `<deck>/fact-record.json`; for a file, `<file stem>.fact-record.json`
beside it) also keeps the last check's result and a digest of the deck's text at that moment.
`--gate` and the export gate read that: a record whose last check failed, or whose text changed
since a clean check, blocks export. A new `--before` over such a record is refused — a new
baseline over an unexplained loss would launder it — unless `--force` (the owner's call).

Exit codes: 0 pass · 1 check failed / gate closed / reason refused · 2 usage error.
"""
import argparse
import datetime as _dt
import difflib
import hashlib
import json
import os
import re
import sys
from html.parser import HTMLParser

RECORD_NAME = "fact-record.json"
SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")
MIN_REASON_CHARS = 20
REPEAT_RATIO = 0.85

# ── text extraction ─────────────────────────────────────────────────────────

INLINE = {"a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "i", "kbd",
          "mark", "q", "s", "samp", "small", "span", "strong", "sub", "sup", "time", "u", "var",
          "tspan", "font", "del", "ins", "wbr", "nobr"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
        "source", "track", "wbr"}
SKIP = {"script", "style", "noscript", "template", "title", "head"}
SPACES = re.compile(r"[\s\u00a0\u2009\u202f\u2007\u200b]+")
# Inline element boundaries are kept in a chunk as this invisible separator: it joins nothing
# into a name ("<span>Alex Rivera</span><span>Founder</span>" is a name and a role, not one
# three-word name), and the compared text reads it as a space, so chips set side by side with
# no whitespace ("<span>Tool A</span><span>Tool B</span>") stay two names. The cost: a word
# split by inline markup ("mig<span>V</span>isor") reads as two words, so a restyle that adds or
# removes such a split shows as a change.
MARK = "\u2063"


def _simple_selector(sel):
    """`.cls` / `tag` / `tag.cls` / `#id` → (tag|None, cls|None, id|None)."""
    m = re.fullmatch(r"([a-zA-Z][\w-]*)?(?:\.([\w-]+))?(?:#([\w-]+))?", (sel or "").strip())
    if not m or not any(m.groups()):
        raise ValueError(f"--slide takes `.class`, `tag`, `tag.class` or `#id`, not {sel!r}")
    return (m.group(1) or "").lower() or None, m.group(2), m.group(3)


class _Extractor(HTMLParser):
    """Splits a document into slides; each slide into text chunks (one per block element) and
    its headings. With no slide selector the whole <body> is one slide."""

    def __init__(self, slide_sel=None):
        super().__init__(convert_charrefs=True)
        self.sel = _simple_selector(slide_sel) if slide_sel else None
        self.stack = []          # [(tag, skip, slide_root, heading)]
        self.slides = []         # [{"chunks": [...], "headings": [(level, text)]}]
        self.cur = None
        self.buf = []
        self.head_buf = None
        self.head_level = None
        if not self.sel:
            self.cur = {"chunks": [], "headings": []}
            self.slides.append(self.cur)

    # helpers
    def _skipping(self):
        return any(s[1] for s in self.stack)

    def _flush(self):
        if self.cur is None:
            self.buf = []
            return
        text = SPACES.sub(" ", "".join(self.buf)).strip(" " + MARK)
        self.buf = []
        if text.replace(MARK, "").strip():
            self.cur["chunks"].append(text)

    def _matches(self, tag, attrs):
        t, c, i = self.sel
        a = dict(attrs)
        if t and tag != t:
            return False
        if c and c not in (a.get("class") or "").split():
            return False
        if i and a.get("id") != i:
            return False
        return True

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "br":
            self._space()
            return
        if tag in VOID:
            if tag not in INLINE:
                self._flush()
            return
        a = dict(attrs)
        # speaker notes (pptx-export's selector) are the presenter's text, hidden on the slide:
        # editing one must never read as a title, figure or name gone from the slide
        cls = set((a.get("class") or "").split())
        notes = ((tag == "aside" and cls & {"notes", "speaker-notes"}) or "speaker-notes" in cls
                 or "data-speaker-notes" in a)
        skip = (tag in SKIP or a.get("id") == "page-number" or a.get("data-fact") == "skip"
                or bool(notes))
        root = False
        if self.sel and self.cur is None and not self._skipping() and self._matches(tag, attrs):
            self._flush()
            self.cur = {"chunks": [], "headings": []}
            self.slides.append(self.cur)
            root = True
        heading = None
        if tag in ("h1", "h2", "h3") and not self._skipping() and not skip and self.head_buf is None:
            heading = int(tag[1])
            self.head_buf, self.head_level = [], heading
        if tag not in INLINE:
            self._flush()
        else:
            self._mark()
        self.stack.append((tag, skip, root, heading))

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag == "br":
            self._space()
        elif tag not in INLINE:
            self._flush()

    def _mark(self):
        # the heading text carries the same boundaries as the chunk it sits in, so a title and
        # its own chunk normalise to the same string
        self.buf.append(MARK)
        if self.head_buf is not None:
            self.head_buf.append(MARK)

    def _space(self):
        self.buf.append(" ")
        if self.head_buf is not None:
            self.head_buf.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID:
            return
        if not any(s[0] == tag for s in self.stack):
            return
        while self.stack:
            t, skip, root, heading = self.stack.pop()
            if t not in INLINE:
                self._flush()
            else:
                self._mark()
            if heading is not None and self.head_buf is not None and self.cur is not None:
                text = SPACES.sub(" ", "".join(self.head_buf)).strip(" " + MARK)
                if text:
                    self.cur["headings"].append((heading, text))
                self.head_buf = self.head_level = None
            if root:
                self._flush()
                self.cur = None
            if t == tag:
                break

    def handle_data(self, data):
        if self._skipping() or self.cur is None:
            return
        self.buf.append(data)
        if self.head_buf is not None:
            self.head_buf.append(data)

    def close(self):
        super().close()
        self._flush()


def extract_slides(html, slide_sel=None):
    p = _Extractor(slide_sel)
    p.feed(html)
    p.close()
    out = []
    for s in p.slides:
        title = None
        for level in (1, 2, 3):
            hit = [t for lv, t in s["headings"] if lv == level]
            if hit:
                title = hit[0]
                break
        out.append({"chunks": s["chunks"], "title": title})
    return out


# ── items ───────────────────────────────────────────────────────────────────

MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
         r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
DATE_RES = [
    re.compile(rf"(?<![\w])(?:\d{{1,2}}\s)?{MONTH}\.?(?:\s\d{{1,2}},?)?\s\d{{4}}(?![\w])"),
    re.compile(r"(?<![\w])\d{4}-\d{2}-\d{2}(?![\w])"),
    re.compile(r"(?<![\w/.])\d{1,2}[/.]\d{1,2}[/.]\d{2,4}(?![\w/.])"),
    re.compile(r"(?<![\w])(?:Q[1-4]|H[12]|FY\s?'?\d{2,4})(?:\s'?\d{2,4})?(?![\w])"),
]
CUR_WORD = r"(?:EUR|USD|GBP|CHF|JPY|CAD|AUD|SEK|NOK|DKK|PLN|INR|CNY)"
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?"
MAG = r"(?:k|K|m|M|bn|BN|b|B|mn|mio|million|millions|billion|billions|thousand|trillion|tn)(?![\w])"
UNIT = (r"(?:%|pp|p\.p\.|×|x(?![\w])|ms|secs?|seconds?|s(?![\w])|mins?|minutes?|h(?![\w])|hrs?|"
        r"hours?|days?|wks?|weeks?|months?|yrs?|years?|FTEs?|TB|GB|MB|PB|KB|kg|km|bps|°C)")
FIGURE_RE = re.compile(
    rf"(?<![\w.\-/])(?:(?P<cur>[€$£¥₹]|{CUR_WORD}\s?)\s?)?(?P<num>{NUM})"
    rf"(?:\s?(?P<mag>{MAG}))?(?:\s?(?P<unit>{UNIT}))?(?:\s(?P<cur2>{CUR_WORD}))?(?![\w])")

CONNECT = {"of", "and", "&", "for", "de", "der", "van", "von", "la", "le", "du", "di", "da", "the"}
STARTERS = {"the", "a", "an", "our", "we", "this", "these", "that", "those", "in", "on", "at",
            "for", "with", "from", "by", "to", "and", "but", "or", "if", "when", "why", "how",
            "what", "who", "it", "its", "all", "each", "every", "one", "no", "not", "up",
            "down", "as", "is", "are", "be", "do", "you", "your", "their", "they", "my", "i",
            "net", "from"}
TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][\w'’&/\-]*|[.!?:;,()]")
QUOTE_RE = re.compile(r"[“\"„«]([^“”\"„«»]{3,200})[”\"“»]")


def _is_acronym(tok):
    letters = [c for c in tok if c.isalpha()]
    return (len(tok) >= 2 and sum(c.isupper() for c in letters) >= 2
            and all(c.isupper() for c in letters if c.isalpha() and c.isascii()))


def _is_cap(tok):
    return tok[:1].isupper() and not _is_acronym(tok)


def _mask(text, spans):
    chars = list(text)
    for a, b in spans:
        for k in range(a, b):
            chars[k] = " "
    return "".join(chars)


def display(s):
    return SPACES.sub(" ", (s or "").replace(MARK, "")).strip()


# A boundary right against punctuation is not a word break: the browser sets "<span>7 months</span>,"
# as "7 months,". MARK stays a space everywhere else (chips side by side stay two names).
_MARK_BEFORE_CLOSE = re.compile(MARK + r"+(?=[,.;:!?)\]}%…’”»])")
_MARK_AFTER_OPEN = re.compile(r"(?<=[(\[{“‘«¿¡])" + MARK + r"+")


def norm_text(s):
    s = _MARK_AFTER_OPEN.sub("", _MARK_BEFORE_CLOSE.sub("", s or ""))
    s = SPACES.sub(" ", s.replace(MARK, " ")).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return s.strip().casefold()


def norm_figure(m):
    cur = (m.group("cur") or m.group("cur2") or "").strip().upper()
    cur = {"EUR": "€", "USD": "$", "GBP": "£", "JPY": "¥", "INR": "₹"}.get(cur, cur)
    num = re.sub(r",(?=\d{3}(?!\d))", "", m.group("num"))
    mag = (m.group("mag") or "").lower()
    mag = {"million": "m", "millions": "m", "mn": "m", "mio": "m", "billion": "bn",
           "billions": "bn", "b": "bn", "thousand": "k", "trillion": "tn"}.get(mag, mag)
    unit = (m.group("unit") or "").lower().replace("×", "x").replace("p.p.", "pp")
    return f"{cur}{num}{mag}{unit}"


def unit_class(norm):
    if norm.endswith("%") or norm.endswith("pp"):
        return "pct"
    if norm[:1] in "€$£¥₹" or re.match(r"[a-z]{3}\d", norm):
        return "cur"
    if re.search(r"[a-z]", norm):
        return "unit"
    return "num"


def figures_in(text):
    """[(display, norm)] for every figure and date in one chunk of text."""
    text = text.replace(MARK, "")
    out, spans = [], []
    for rx in DATE_RES:
        for m in rx.finditer(_mask(text, spans)):
            out.append((m.group(0), norm_text(m.group(0)).replace(" ", "")))
            spans.append(m.span())
    rest = _mask(text, spans)
    for m in FIGURE_RE.finditer(rest):
        out.append((m.group(0).strip(), norm_figure(m)))
    return out


def _figure_spans(text):
    """Figure and date spans, in `text`'s own offsets (markers kept, and skipped by the match)."""
    keep = [k for k, ch in enumerate(text) if ch != MARK]
    flat = text.replace(MARK, "")
    spans = []
    for rx in DATE_RES:
        for m in rx.finditer(_mask(flat, spans)):
            spans.append(m.span())
    for m in FIGURE_RE.finditer(_mask(flat, spans)):
        spans.append(m.span())
    return [(keep[a], keep[b - 1] + 1) for a, b in spans if b > a]


def entities_in(text):
    """[(display, norm)] for names, acronyms and quotes in one chunk of text."""
    out, spans = [], []
    for m in QUOTE_RE.finditer(text):
        inner = m.group(1).replace(MARK, "").strip()
        if len(inner.split()) >= 2:
            out.append((inner, norm_text(m.group(1))))
            spans.append(m.span())
    rest = _mask(text, spans)
    for a, b in _figure_spans(rest):   # a figure or date ends a name: "Group·22 August"
        rest = rest[:a] + "|" * (b - a) + rest[b:]
    toks = [(m.group(0), m.start(), m.end()) for m in TOKEN_RE.finditer(rest)]

    def joined(k):   # token k follows token k-1 with only whitespace between
        return rest[toks[k - 1][2]:toks[k][1]].strip() == ""
    words = [t for t in toks]
    shouted = len([t for t in words if t[0][:1].isalpha()]) >= 3 and \
        sum(_is_acronym(t[0]) for t in words if t[0][:1].isalpha()) / \
        max(1, len([t for t in words if t[0][:1].isalpha()])) >= 0.6
    i, n = 0, len(toks)
    while i < n:
        tok = toks[i][0]
        if not tok[:1].isalpha() or not (_is_cap(tok) or _is_acronym(tok)):
            i += 1
            continue
        # sentence-initial: the previous token is absent or a sentence stop
        # sentence- or element-initial: nothing before it in the chunk, a sentence stop, or the
        # start of an inline element (a label: "Vertical slice <b>Shipped</b>")
        initial = (i == 0 or toks[i - 1][0] in ".!?:;(" or not rest[:toks[i][1]].strip(" |" + MARK)
                   or MARK in rest[toks[i - 1][2]:toks[i][1]])
        j, caps = i, [i]
        while j + 1 < n:
            nxt = toks[j + 1][0]
            if not joined(j + 1):
                break
            if nxt[:1].isalpha() and (_is_cap(nxt) or _is_acronym(nxt)):
                j += 1
                caps.append(j)
            elif nxt.lower() in CONNECT and j + 2 < n and joined(j + 2) \
                    and (_is_cap(toks[j + 2][0]) or _is_acronym(toks[j + 2][0])):
                j += 2
                caps.append(j)
            else:
                break
        first = i
        if initial and toks[first][0].lower() in STARTERS and len(caps) >= 2:
            first = caps[1]
        if shouted:
            first = j + 1   # a line in capitals: no names to tell apart from it
        if first <= j:
            span_toks = [t for t in toks[first:j + 1]]
            capcount = sum(1 for t in span_toks if t[0][:1].isalpha() and (_is_cap(t[0]) or _is_acronym(t[0])))
            disp = rest[span_toks[0][1]:span_toks[-1][2]]
            if capcount >= 2:
                out.append((disp, norm_text(disp)))
            else:
                single = span_toks[0][0]
                prev = toks[first - 1][0] if first > 0 else ""
                mid = bool(prev) and prev[:1].isalpha() and prev[:1].islower()
                inner_cap = bool(re.search(r"[a-z][A-Z]", single))
                date_like = any(rx.fullmatch(single) for rx in DATE_RES)
                if len(single) < 2:
                    pass
                elif (_is_acronym(single) and not date_like and not single.isdigit()) \
                        or inner_cap or (mid and not initial):
                    out.append((single, norm_text(single)))
        i = j + 1
    return out


def slide_items(slide):
    """[{kind, text, norm}] for one extracted slide, title first."""
    items = []
    title = slide["title"]
    if title:
        items.append({"kind": "title", "text": display(title), "norm": norm_text(title)})
    tnorm = norm_text(title) if title else None
    for chunk in slide["chunks"]:
        for disp, norm in figures_in(chunk):
            items.append({"kind": "figure", "text": disp, "norm": norm})
        if tnorm and norm_text(chunk) == tnorm:
            continue   # a title-case title is the title item, not a run of names
        for disp, norm in entities_in(chunk):
            items.append({"kind": "entity", "text": disp, "norm": norm})
    return items


# ── sources ─────────────────────────────────────────────────────────────────

def deck_slide_files(deck_dir):
    on_disk = sorted(f for f in os.listdir(deck_dir) if SLIDE_RE.match(f))
    known = None
    state = os.path.join(deck_dir, "deck-state.json")
    if os.path.isfile(state):
        try:
            with open(state, encoding="utf-8") as f:
                known = {s["file"] for s in (json.load(f).get("slides") or []) if s.get("file")}
        except Exception:
            known = None
    names = sorted(known & set(on_disk)) if known else on_disk
    return names


def read_source(source):
    """{"kind", ...} → [(slide_key, n, extracted_slide)]."""
    if source["kind"] == "deck-dir":
        d = source["path"]
        out = []
        for k, name in enumerate(deck_slide_files(d), 1):
            html = open(os.path.join(d, name), encoding="utf-8", errors="replace").read()
            m = re.match(r"(\d+)", name)
            out.append((name, int(m.group(1)) if m else k, extract_slides(html)[0]))
        return out
    html = open(source["path"], encoding="utf-8", errors="replace").read()
    slides = extract_slides(html, source.get("slide") or ".slide")
    return [(f"s{k:02d}", k, s) for k, s in enumerate(slides, 1)]


def digest(slides):
    h = hashlib.sha256()
    for key, _, s in slides:
        h.update(key.encode())
        h.update(b"\0")
        h.update(norm_text(" \n ".join(s["chunks"])).encode())
        h.update(b"\1")
    return h.hexdigest()[:16]


def build_items(slides):
    items = []
    for key, n, s in slides:
        counters = {"title": 0, "figure": 0, "entity": 0}
        for it in slide_items(s):
            counters[it["kind"]] += 1
            c = counters[it["kind"]]
            iid = f"{n:02d}-t" if it["kind"] == "title" else f"{n:02d}-{it['kind'][0]}{c}"
            items.append({"id": iid, "slide": key, "n": n, **it})
    # ids must be unique even when two files share a number (03a/03b split)
    seen = {}
    for it in items:
        if it["id"] in seen:
            seen[it["id"]] += 1
            it["id"] = f"{it['id']}.{seen[it['id']]}"
        else:
            seen[it["id"]] = 0
    return items


# ── matching ────────────────────────────────────────────────────────────────

def _word_count(hay, needle):
    if not needle:
        return 0
    return len(re.findall(r"(?<![\w])" + re.escape(needle) + r"(?![\w])", hay))


def presence(after_slides):
    """{slide_key: {"figure": {norm: count}, "text": normalised slide text, "title": norm}}."""
    out = {}
    for key, _, s in after_slides:
        figs = {}
        for chunk in s["chunks"]:
            for _, norm in figures_in(chunk):
                figs[norm] = figs.get(norm, 0) + 1
        out[key] = {"figure": figs, "text": norm_text(" \n ".join(s["chunks"])),
                    "title": norm_text(s["title"]) if s["title"] else None,
                    "title_text": display(s["title"]) if s["title"] else None}
    return out


def match(items, after_slides):
    """Annotates each recorded item with status kept | moved | lost | altered (+ where / now)."""
    pres = presence(after_slides)
    order = [k for k, _, _ in after_slides]

    def count(key, it):
        p = pres[key]
        if it["kind"] == "figure":
            return p["figure"].get(it["norm"], 0)
        return _word_count(p["text"], it["norm"])

    groups = {}
    for it in items:
        groups.setdefault((it["kind"], it["norm"]), []).append(it)
    leftover_after = {}   # (kind, norm) → {slide: spare count}
    for (kind, norm), its in groups.items():
        by_slide = {}
        for it in its:
            by_slide.setdefault(it["slide"], []).append(it)
        avail = {k: count(k, its[0]) for k in order}
        unplaced = []
        for slide, lst in by_slide.items():
            have = avail.get(slide, 0)
            for it in lst:
                if have > 0:
                    it["status"] = "kept"
                    have -= 1
                else:
                    unplaced.append(it)
            if slide in avail:
                avail[slide] = have
        for it in unplaced:
            dest = next((k for k in order if avail.get(k, 0) > 0), None)
            if dest:
                it["status"], it["where"] = "moved", dest
                avail[dest] -= 1
            else:
                it["status"] = "lost"
        leftover_after[(kind, norm)] = avail

    # "altered": a lost figure whose slide gained an unmatched figure of the same class; a lost
    # title whose slide still exists with a title no recorded item accounts for.
    recorded_fig = {}
    for it in items:
        if it["kind"] == "figure":
            recorded_fig.setdefault(it["slide"], {}).setdefault(it["norm"], 0)
            recorded_fig[it["slide"]][it["norm"]] += 1
    for it in items:
        if it.get("status") != "lost" or it["slide"] not in pres:
            continue
        p = pres[it["slide"]]
        if it["kind"] == "title" and p["title"] and p["title"] != it["norm"]:
            it["status"], it["now"] = "altered", p["title_text"]
        elif it["kind"] == "figure":
            cls = unit_class(it["norm"])
            for norm, c in p["figure"].items():
                spare = c - recorded_fig.get(it["slide"], {}).get(norm, 0)
                if spare > 0 and unit_class(norm) == cls and norm != it["norm"]:
                    it["status"], it["now"] = "altered", norm
                    recorded_fig.setdefault(it["slide"], {})[norm] = \
                        recorded_fig.get(it["slide"], {}).get(norm, 0) + 1
                    break
    return items


# ── reasons ─────────────────────────────────────────────────────────────────

def reason_remainder(reason, item_texts, ident):
    r = norm_text(reason)
    for t in sorted({norm_text(x) for x in item_texts if x}, key=len, reverse=True):
        r = r.replace(t, " ")
    r = r.replace(ident.casefold(), " ")
    r = re.sub(r"[\d\W_]+", " ", r)
    return SPACES.sub(" ", r).strip()


def validate_reason(text, item_texts, ident, others):
    """None if the reason stands, else why it is refused. `others` = {ident: remainder}."""
    rem = reason_remainder(text, item_texts, ident)
    if len(rem) < MIN_REASON_CHARS:
        return (f"too short: with the item, its id, digits and punctuation taken out, "
                f"{len(rem)} character(s) remain ({rem!r}); say why in ≥ {MIN_REASON_CHARS}")
    for other, orem in others.items():
        if other == ident or not orem:
            continue
        if difflib.SequenceMatcher(None, rem, orem).ratio() >= REPEAT_RATIO:
            return (f"repeats the reason recorded for {other} — one reason names one item; "
                    f"write what is true of this one")
    return None


def remainders(record, items_by_id, slide_items_map):
    out = {}
    for ident, r in (record.get("reasons") or {}).items():
        it = items_by_id.get(ident)
        out[ident] = reason_remainder(r["text"], [it["text"]] if it else [], ident)
    for key, r in (record.get("slide_reasons") or {}).items():
        out["slide:" + key] = reason_remainder(
            r["text"], [key] + [i["text"] for i in slide_items_map.get(key, [])], key)
    return out


# ── record I/O ──────────────────────────────────────────────────────────────

def now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def load_record(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_record(path, record):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def resolve(args):
    """→ (source, record_path)."""
    if args.deck_dir:
        d = os.path.abspath(os.path.expanduser(args.deck_dir))
        if not os.path.isdir(d):
            sys.exit(f"error: no such deck dir: {d}")
        return {"kind": "deck-dir", "path": d}, args.record or os.path.join(d, RECORD_NAME)
    if args.deck:
        f = os.path.abspath(os.path.expanduser(args.deck))
        if not os.path.isfile(f):
            sys.exit(f"error: no such file: {f}")
        stem = os.path.splitext(os.path.basename(f))[0]
        rec = args.record or os.path.join(os.path.dirname(f), f"{stem}.fact-record.json")
        return {"kind": "file", "path": f, "slide": args.slide or ".slide"}, rec
    if args.record:
        rec = load_record(args.record)
        if rec:
            return rec["source"], args.record
    print("error: pass --deck-dir D or --deck FILE (or --record of an existing record)", file=sys.stderr)
    sys.exit(2)


# ── commands ────────────────────────────────────────────────────────────────

def cmd_before(source, path, force):
    old = load_record(path)
    slides = read_source(source)
    if old and not force:
        last = old.get("last_check") or {}
        if not last.get("clean"):
            print(f"REFUSED: {path} holds a record whose last check "
                  f"{'failed' if last else 'never ran'}. Run --check and settle every lost item "
                  f"(restore it or --reason it) first; a new baseline over an unexplained loss "
                  f"would launder it. --force overrides (the owner's call).", file=sys.stderr)
            return 1
        if last.get("digest") != digest(slides):
            print(f"REFUSED: the deck's text changed since the last clean check of {path}. "
                  f"Run --check first, then --before.", file=sys.stderr)
            return 1
    items = build_items(slides)
    history = list((old or {}).get("history") or [])
    if old:
        history.append({"round": old.get("round", 1), "created": old.get("created"),
                        "items": len(old.get("items") or []),
                        "reasons": len(old.get("reasons") or {}) + len(old.get("slide_reasons") or {}),
                        "last_check": old.get("last_check")})
    record = {"version": 1, "round": (old or {}).get("round", 0) + 1, "created": now(),
              "source": source, "slides": [k for k, _, _ in slides], "items": items,
              "reasons": {}, "slide_reasons": {}, "last_check": None, "history": history}
    save_record(path, record)
    kinds = {}
    for it in items:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    print(f"FACT RECORD — round {record['round']} · {len(slides)} slide(s) · {len(items)} item(s): "
          f"{kinds.get('title', 0)} title(s), {kinds.get('figure', 0)} figure(s), "
          f"{kinds.get('entity', 0)} name(s) → {path}")
    return 0


def evaluate(record, source):
    after = read_source(source)
    items = match([dict(i) for i in record["items"]], after)
    after_keys = {k for k, _, _ in after}
    by_id = {i["id"]: i for i in items}
    by_slide = {}
    for i in items:
        by_slide.setdefault(i["slide"], []).append(i)
    rems = remainders(record, by_id, by_slide)
    # reasons are re-validated at every check: one recorded by hand-editing the file is held to
    # the same rule as one recorded through --reason
    refused = {}
    for ident, r in (record.get("reasons") or {}).items():
        it = by_id.get(ident)
        why = validate_reason(r["text"], [it["text"]] if it else [], ident,
                              {k: v for k, v in rems.items() if k != ident})
        if why:
            refused[ident] = why
    for key, r in (record.get("slide_reasons") or {}).items():
        why = validate_reason(r["text"], [key] + [i["text"] for i in by_slide.get(key, [])], key,
                              {k: v for k, v in rems.items() if k != "slide:" + key})
        if not why and key in after_keys:
            why = "that slide is still in the deck — a slide reason covers only a removed slide"
        if why:
            refused["slide:" + key] = why
    for it in items:
        if it["status"] in ("lost", "altered"):
            if it["id"] in (record.get("reasons") or {}) and it["id"] not in refused:
                it["explained"] = "item"
            elif it["slide"] in (record.get("slide_reasons") or {}) \
                    and "slide:" + it["slide"] not in refused and it["status"] == "lost":
                it["explained"] = "slide"
    return items, after, refused


def _q(s, n=60):
    s = str(s)
    return '"' + (s if len(s) <= n else s[:n - 1] + "…") + '"'


def cmd_check(record, source, path, as_json):
    items, after, refused = evaluate(record, source)
    counts = {k: 0 for k in ("kept", "moved", "lost", "altered")}
    for it in items:
        counts[it["status"]] += 1
    open_items = [i for i in items if i["status"] in ("lost", "altered") and not i.get("explained")]
    clean = not open_items
    record["last_check"] = {"clean": clean, "at": now(), "digest": digest(after),
                            "lost": counts["lost"], "altered": counts["altered"],
                            "moved": counts["moved"], "open": len(open_items)}
    save_record(path, record)
    if as_json:
        print(json.dumps({"clean": clean, "counts": counts, "open": [
            {k: i.get(k) for k in ("id", "slide", "kind", "text", "status", "now")} for i in open_items],
            "moved": [{k: i.get(k) for k in ("id", "slide", "kind", "text", "where")}
                      for i in items if i["status"] == "moved"],
            "refused_reasons": refused}, indent=1, ensure_ascii=False))
        return 0 if clean else 1
    after_keys = {k for k, _, _ in after}
    print(f"FACT CHECK — round {record.get('round', 1)} · {len(items)} item(s) on "
          f"{len(record.get('slides') or [])} slide(s): {counts['kept']} kept · {counts['moved']} moved · "
          f"{counts['lost']} lost · {counts['altered']} altered")
    gone_slides = {}
    for it in open_items:
        if it["status"] == "lost" and it["slide"] not in after_keys:
            gone_slides.setdefault(it["slide"], []).append(it)
    for key, lst in gone_slides.items():
        print(f"  LOST     slide {key} is gone with {len(lst)} item(s) found nowhere else "
              f"(e.g. {_q(lst[0]['text'], 40)}) — one --reason-slide {key} covers them")
    for it in open_items:
        if it["slide"] in gone_slides:
            continue
        if it["status"] == "altered":
            print(f"  ALTERED  {it['id']:<7} {it['kind']:<6} {_q(it['text'])} → {_q(it['now'])}  ({it['slide']})")
        else:
            print(f"  LOST     {it['id']:<7} {it['kind']:<6} {_q(it['text'])}  ({it['slide']})")
    moved = [i for i in items if i["status"] == "moved"]
    for it in moved[:10]:
        print(f"  moved    {it['id']:<7} {it['kind']:<6} {_q(it['text'], 40)}  {it['slide']} → {it['where']}")
    if len(moved) > 10:
        print(f"  moved    … and {len(moved) - 10} more")
    explained = [i for i in items if i.get("explained")]
    if explained:
        print(f"  {len(explained)} lost/altered item(s) carry a reason")
    for ident, why in refused.items():
        print(f"  REASON REFUSED {ident}: {why}")
    if clean:
        print("PASS — every recorded title, figure and name is on a slide, moved, or explained.")
        return 0
    print(f"FAIL — {len(open_items)} item(s) lost or altered with no reason. Restore each, or record "
          f"why, one item per reason:\n  echo \"<why>\" | fact_record.py "
          f"{'--deck-dir ' + _sh(source['path']) if source['kind'] == 'deck-dir' else '--record ' + _sh(path)} "
          f"--reason <id>")
    return 1


def _sh(p):
    return "'" + p.replace("'", "'\\''") + "'" if re.search(r"[^\w./-]", p) else p


def cmd_reason(record, path, ident, text, slide):
    text = (text or "").strip()
    if not text:
        print("error: empty reason (pass it on stdin or with --text)", file=sys.stderr)
        return 2
    by_id = {i["id"]: i for i in record["items"]}
    by_slide = {}
    for i in record["items"]:
        by_slide.setdefault(i["slide"], []).append(i)
    rems = remainders(record, by_id, by_slide)
    if slide:
        if slide not in by_slide and slide not in (record.get("slides") or []):
            print(f"error: {slide} is not a slide in the record", file=sys.stderr)
            return 2
        key = "slide:" + slide
        why = validate_reason(text, [slide] + [i["text"] for i in by_slide.get(slide, [])], slide,
                              {k: v for k, v in rems.items() if k != key})
        if why:
            print(f"REFUSED: {why}", file=sys.stderr)
            return 1
        record.setdefault("slide_reasons", {})[slide] = {"text": text, "at": now()}
        target = f"slide {slide}"
    else:
        it = by_id.get(ident)
        if not it:
            print(f"error: no item {ident!r} in the record (fact_record.py --list shows the ids)",
                  file=sys.stderr)
            return 2
        why = validate_reason(text, [it["text"]], ident, {k: v for k, v in rems.items() if k != ident})
        if why:
            print(f"REFUSED: {why}", file=sys.stderr)
            return 1
        record.setdefault("reasons", {})[ident] = {"text": text, "at": now()}
        target = f"{ident} {_q(it['text'], 40)}"
    record["last_check"] = None   # the next --check decides
    save_record(path, record)
    print(f"reason recorded for {target}; run --check")
    return 0


def cmd_list(record):
    for it in record["items"]:
        print(f"{it['id']:<8} {it['kind']:<6} {it['slide']:<28} {_q(it['text'], 70)}")
    return 0


def gate_status(deck_dir, record_path=None):
    """For the export gate: None when there is nothing to block, else the reason to block.
    No record → None (the check is per review round; a deck that never ran one has nothing
    recorded to protect). A record → its last check must be clean and the deck's text unchanged
    since."""
    path = record_path or os.path.join(deck_dir, RECORD_NAME)
    if not os.path.isfile(path):
        return None
    record = load_record(path)
    if not record:
        return f"{path} is unreadable — re-run fact_record.py --check"
    last = record.get("last_check") or {}
    if not last:
        return f"{path}: a fact record exists but no --check ran since it (or since its last reason)"
    if not last.get("clean"):
        return (f"{path}: the last fact check found {last.get('open', '?')} lost or altered item(s) "
                f"with no reason")
    try:
        cur = digest(read_source(record["source"] if record["source"]["kind"] == "file"
                                 else {"kind": "deck-dir", "path": deck_dir}))
    except Exception as e:   # noqa: BLE001 — an unreadable deck is the exporter's error to report
        return None if isinstance(e, FileNotFoundError) else f"fact check unreadable: {e}"
    if cur != last.get("digest"):
        return f"{path}: slide text changed since the last clean fact check — re-run --check"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    src = ap.add_argument_group("source")
    src.add_argument("--deck-dir", help="imprimatur deck folder (NN-*.html slides)")
    src.add_argument("--deck", help="foreign deck: one HTML file holding every slide")
    src.add_argument("--slide", help="foreign deck: slide selector (.class, tag, tag.class; default .slide)")
    src.add_argument("--record", help="record path (default <deck>/fact-record.json)")
    act = ap.add_mutually_exclusive_group(required=True)
    act.add_argument("--before", action="store_true", help="record the deck as it is now")
    act.add_argument("--check", action="store_true", help="compare the deck now against the record")
    act.add_argument("--reason", metavar="ID", help="record why item ID went (text on stdin or --text)")
    act.add_argument("--reason-slide", metavar="FILE", help="record why a removed slide went")
    act.add_argument("--list", action="store_true", help="print the record, one item per line")
    act.add_argument("--gate", action="store_true", help="exit 1 unless the last check is clean and current")
    ap.add_argument("--text", help="the reason (instead of stdin)")
    ap.add_argument("--force", action="store_true", help="--before over an unsettled record (owner's call)")
    ap.add_argument("--json", action="store_true", help="--check: JSON output")
    args = ap.parse_args(argv)

    source, path = resolve(args)
    if args.before:
        return cmd_before(source, path, args.force)
    if args.gate:
        why = gate_status(source["path"] if source["kind"] == "deck-dir" else os.path.dirname(path), path)
        print(why or "fact gate open")
        return 1 if why else 0
    record = load_record(path)
    if not record:
        print(f"error: no fact record at {path} — run --before first", file=sys.stderr)
        return 2
    if args.check:
        # a restyle may write a new file: --deck names it; otherwise the recorded source
        use = source if (args.deck or args.deck_dir) else record["source"]
        return cmd_check(record, use, path, args.json)
    if args.list:
        return cmd_list(record)
    text = args.text if args.text is not None else (sys.stdin.read() if not sys.stdin.isatty() else "")
    return cmd_reason(record, path, args.reason, text, args.reason_slide)


if __name__ == "__main__":
    sys.exit(main())
