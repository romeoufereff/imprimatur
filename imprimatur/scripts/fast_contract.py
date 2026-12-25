#!/usr/bin/env python3
"""
The deck contract of the fast flow: what it must hold, what it says that does not add up, and the
files it is compiled into. fast_deck.py is the command (`imprimatur fast`); this is its library.

One author writes `contract.json` (roles/deck-contract.md): the story's order, the visual system and
one entry per slide. Builders start from it at the same moment, each alone, so what is wrong here is
wrong sixteen times over. problems() is the check before anyone builds:

  - every slide has what a builder needs, templates exist, shared elements are matched on both sides
  - a counted thing in a title ("four meanings") has its names, or the owner is asked for them
  - a slide's dates and its length of time agree (22 September + 12 weeks is not 31 December)
  - a figure on a slide is in the brief, the approved story or the sources
  - a slide says one thing: one point, a limited number of beats and words

What only the owner can settle is a question (questions()), not a problem: the build goes on, the
orchestrator asks. compile_files() then writes narrative-outline.md, design-decisions.md,
art-direction.md, motion-thesis.md and the deck-state.json rows, so every later step, gate and role
reads the files it has always read.
"""
import datetime
import json
import os
import re

import fast_cast

CONTRACT = "contract.json"
STORY = "approved-story.md"
SOURCES = ("deck-brief.md", STORY, os.path.join("Input", "source-notes.md"), os.path.join("Input", "source-tables.md"))
CONTRACT_MAX = 36000      # characters: sixteen slides took 31,000
MAX_BEATS, MAX_WORDS, MAX_POINT = 6, 100, 22
VISUALS = ("none", "chart", "pipeline", "bespoke")
NEEDS = ("slug", "template", "title", "concept", "eye", "beats", "point", "recipe", "scene")

NUMBERS = {w: i for i, w in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
_MONTH = "(" + "|".join([m for m in MONTHS] + [m[:3] for m in MONTHS]) + r")\.?"
DATE_RE = re.compile(rf"(?<![\d.,])(\d{{1,2}})(?:st|nd|rd|th)?[ \t]+{_MONTH}(?:[ \t]+(\d{{4}}))?\b"
                     rf"|\b{_MONTH}[ \t]+(\d{{1,2}})(?:st|nd|rd|th)?\b(?![.,]\d)(?:,?[ \t]+(\d{{4}}))?", re.I)
SPAN_RE = re.compile(r"\b(\d+|" + "|".join(NUMBERS) + r")[\s-]+(day|week|month)s?\b", re.I)
COUNT_RE = re.compile(r"\b(" + "|".join(NUMBERS) + r"|[2-9]|1[0-2])\s+((?:[a-z][a-z-]*\s+){0,2}?)([a-z][a-z-]*[a-z]s)\b", re.I)
NOT_COUNTED = set("days weeks months years hours minutes seconds quarters times points percent dollars euros pounds is was has this its as "
                  "thus plus versus across less or and to of by km m cm mm kg g t l ml kw mw gw kwh mwh gwh ha m2 m3 bn mn k".split())
TITLE_OPEN_RE = re.compile(r"\(title open\)", re.I)      # the owner approved the subject and left the wording
FIGURE_RE = re.compile(r"\d[\d.,]*\d|\d")


# ── reading ──────────────────────────────────────────────────────────────────────────────────
def load(deck):
    with open(os.path.join(deck, CONTRACT), encoding="utf-8") as f:
        return json.load(f)


def file_name(s):
    return f"{s['n']:02d}-{s['slug']}.html"


def copy_items(s):
    """[(the exact words, what they are)] of a slide's copy."""
    return [(str(c[0]), str(c[1])) if isinstance(c, (list, tuple)) and len(c) > 1 else
            (str(c[0] if isinstance(c, (list, tuple)) and c else c), "") for c in s.get("copy") or []]


def words_of(s):
    """Every word the slide carries, as text."""
    return "\n".join([str(s.get("title") or ""), str(s.get("eyebrow") or "")] + [t for t, _ in copy_items(s)])


def sources(deck):
    out = []
    for rel in SOURCES:
        try:
            with open(os.path.join(deck, rel), encoding="utf-8", errors="replace") as f:
                out.append(f.read())
        except OSError:
            continue
    return "\n".join(out)


def story_blocks(deck):
    """{slide number: its part of approved-story.md}: a line `N · title` (or `## SLIDE N: title`) opens a slide."""
    try:
        with open(os.path.join(deck, STORY), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return {}
    marks = []
    for m in re.finditer(r"(?im)^(?:#{1,4}\s*)?(?:(?:slide\s+)(\d{1,2})\s*[·:.—–-]|(\d{1,2})\s*·)\s*(\S.*)$", text):
        if int(m.group(1) or m.group(2)) == len(marks) + 1:         # in order: a numbered list inside a slide is not a slide
            marks.append(m)
    return {i + 1: text[m.start():(marks[i + 1].start() if i + 1 < len(marks) else len(text))].strip()
            for i, m in enumerate(marks)}


def story_title(block):
    return re.sub(r"^(?:#{1,4}\s*)?(?:slide\s+)?\d{1,2}\s*[·:.—–-]\s*", "", block.splitlines()[0], flags=re.I).strip()


def _plain(text):
    return re.sub(r"[\W_]+", " ", str(text or "")).strip().lower()


# ── the owner's words ────────────────────────────────────────────────────────────────────────
DIRECTION_RE = re.compile(r"\b(?:Story|Emphasis|Note|Picture|Visual|Breather)\b(?::[^.!?]*[.!?]?|\.)", re.I)      # about the slide, not on it
SMALL = set("the and for with from that this into over under then than are was were has have had its our your their not one can all but who what when "
            "title also line lines copy words text message point points figures reasons".split())


def _content(text):
    """The words that carry a sentence: figures, and words of three letters or more, the plural and the singular alike."""
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in _plain(text).split() if w not in SMALL and (len(w) > 2 or w.isdigit())}


def approved_lines(block):
    """The clauses of a story entry a viewer is meant to get: without its title, its stage directions and the notes in brackets to the maker."""
    title, text = story_title(block), re.sub(r"\([^)]*\b(?:do not|don't|not named|title open)\b[^)]*\)", " ", block)
    first, _, rest = text.partition("\n")
    first = re.sub(r"^\W*(?:slide\s*)?\d+\s*[·:.)-]*\s*(?:title:)?", "", first, flags=re.I).strip().replace(title, " ", 1) if title else first
    text = DIRECTION_RE.sub(" ", first + "\n" + rest)
    return [c.strip(" .,–-") for c in re.split(r"(?<!\d)[.;:!?](?=\s|$)|(?<=\d)[.;:](?=\s|$)|[()\n]| · ", text) if len(_content(c)) >= 3]


def words_lost(s, block):
    """Approved clauses that stand neither on the slide nor in `aloud`: most of their words are nowhere."""
    have = _content(" ".join([str(s.get("title") or ""), str(s.get("eyebrow") or ""), words_of(s), *map(str, s.get("aloud") or [])]))
    return [c for c in approved_lines(block) if len(_content(c) & have) < 0.7 * len(_content(c))]


def reworded(s, block):
    """[(what the copy says, what the owner approved)] for sentences that are the owner's in all but the wording."""
    out, whole = [], f" {_plain(block)} "
    for words, _ in copy_items(s):
        for piece in re.split(r" · |\n|(?<=[.!?:])\s", str(words)):
            c = _content(piece)
            if len(c) < 5 or f" {_plain(piece)} " in whole:
                continue
            near = max(approved_lines(block), key=lambda a: len(c & _content(a)), default="")
            if len(c & _content(near)) >= 0.7 * len(c):
                out.append((piece, near))
    return out


# ── what does not add up ─────────────────────────────────────────────────────────────────────
def _number(word):
    return NUMBERS.get(word.lower()) or int(word)


def dates_in(text):
    """[(date, whether the year was written)], in the order they stand."""
    out = []
    for m in DATE_RE.finditer(text):
        day, mon, year = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(4), m.group(6))
        month = next(i for name, i in MONTHS.items() if name.startswith(mon.lower()))
        out.append((int(day), month, int(year) if year else None))
    years = [y for *_, y in out if y]
    got = []
    for d, mth, y in out:
        try:
            got.append(datetime.date(y or (years[0] if years else 2001), mth, d))
        except ValueError:
            continue
    return got


def time_mismatch(text):
    """The sentence for the owner when a length of time and two dates on one slide disagree, else None.
    Any pair of the slide's dates may be the one the length spans: one that fits is enough."""
    spans, dates = SPAN_RE.findall(text), sorted(set(dates_in(text)))
    if not spans or len(dates) < 2:
        return None
    for n, unit in spans:
        days = _number(n) * {"day": 1, "week": 7, "month": 30.4}[unit.lower()]
        slack = {"day": 1, "week": 6, "month": 16}[unit.lower()]
        gaps = [(abs((b - a).days - days), a, b) for i, a in enumerate(dates) for b in dates[i + 1:]]
        off, a, b = min(gaps)
        if off > slack:
            end = a + datetime.timedelta(days=round(days))
            return (f"{n} {unit.lower()}s from {a.day} {a:%B} is {end.day} {end:%B}, and the slide says {b.day} {b:%B}: "
                    "which one is right, or what do they measure?")
    return None


def counted(text):
    """[(number, noun, the words)] of the counted things in a title: "four meanings", "six data products"."""
    out, at = [], 0
    while True:
        m = COUNT_RE.search(text, at)
        if not m:
            return out
        between, noun = m.group(2).lower().split(), m.group(3).lower()
        if {noun, *between} & NOT_COUNTED or re.search(r"[$€£]\s*$", text[:m.start()]):
            at = m.end(1)                                  # "two or three things": the next number may count
            continue
        out.append((_number(m.group(1)), noun, m.group(0)))
        at = m.end()


def _count_entry(d, number, noun):
    for k, v in (d.get("counts") or {}).items():
        if any(n == number and x == noun for n, x, _ in counted(k)):
            return v
    return None


def questions(d):
    """What only the owner can settle: the author's own `open` list, counted things without names, dates that disagree."""
    out = [str(q) for q in d.get("open") or []]
    for k, v in (d.get("counts") or {}).items():
        if isinstance(v, str):
            out.append(f"\"{k}\": what are they called? ({v})")
    for s in d.get("slides") or []:
        t = time_mismatch(words_of(s))
        if t:
            out.append(f"slide {s.get('n')}: {t}")
    return list(dict.fromkeys(out))


def _figures(text):
    return {f.replace(",", "").rstrip(".") for f in FIGURE_RE.findall(text)}


def _shape(d):
    """Fields that are not the kind of thing the checks and compile_files() read. Named here, once, so that a
    contract written in another shape gets a sentence and not a crash."""
    if not isinstance(d, dict):
        return [f"{CONTRACT} is one object: {{\"motif\": …, \"slides\": […]}}"]
    bad = [f"{k} is {what}" for k, kind, what in (("slides", list, "a list of objects, one per slide"), ("counts", dict, 'an object: {"six data products": ["…"]}'),
                                                    ("open", list, "a list of questions")) if d.get(k) and not isinstance(d[k], kind)]
    if isinstance(d.get("counts"), dict):
        bad += [f'counts "{k}" is a list of names, or "not named in the sources"' for k, v in d["counts"].items() if not isinstance(v, (str, list))]
    for i, s in enumerate(d["slides"] if isinstance(d.get("slides"), list) else [], 1):
        w = f"slide {i}: "
        if not isinstance(s, dict):
            bad.append(w + "is an object")
            continue
        if type(s.get("n")) is not int:
            bad.append(w + "n is its number, written as a number")
        bad += [w + f"{k} is a text" for k in ("slug", "template", "title", "eye", "concept", "point", "recipe") if s.get(k) and not isinstance(s[k], str)]
        bad += [w + f"{k} is a list" for k in ("copy", "beats", "aloud") if s.get(k) and not isinstance(s[k], list)]
        if isinstance(s.get("beats"), list) and not all(isinstance(b, str) for b in s["beats"]):
            bad.append(w + "every beat is a text")
        for k in ("carry", "join", "echo"):
            c = s.get(k)
            if not c:
                continue
            if isinstance(c, list):
                bad.append(w + f"{k} is one object or null, not a list: a slide shares one element. The same one may arrive and go on "
                               "(from and to both set); of two different ones keep the one that carries the story")
            elif not isinstance(c, dict):
                bad.append(w + f"{k} is one object or null")
            else:
                if not isinstance(c.get("id"), str) or not c["id"]:
                    bad.append(w + f"{k} needs its id, a text")
                bad += [w + f"{k}: {side} is the neighbour's number, or null" for side in ("from", "to") if c.get(side) is not None and type(c[side]) is not int]
                if c.get("box") and not isinstance(c["box"], list):
                    bad.append(w + f"{k}: box is [left, top, width, height]")
    return bad


def problems(d, deck, templates=None):
    """What the author must fix before anyone builds."""
    shape = _shape(d)
    if shape:
        return shape                                       # the rest reads these fields: checked once they can be read
    bad, S = [], d.get("slides") or []
    if not S:
        return ["no slides"]
    if [s.get("n") for s in S] != list(range(1, len(S) + 1)):
        bad.append(f"slides must be n 1..{len(S)}, in order")
    size = len(json.dumps(d, ensure_ascii=False))
    if size > CONTRACT_MAX:
        bad.append(f"{CONTRACT} is {size} characters (at most {CONTRACT_MAX}): shorten the concepts")
    for k in ("motif", "system"):
        if not d.get(k):
            bad.append(f"missing {k}")
    story = story_blocks(deck)
    if not story:
        bad.append(f"no {STORY} with one line `N · <title>` per slide: the orchestrator writes it from what the owner approved")
    elif len(story) != len(S):
        bad.append(f"{len(S)} slides, and the owner approved {len(story)}")
    known, named = _figures(sources(deck)), set()
    for s in S:
        w = f"slide {s.get('n')}: "
        bad += [w + "missing " + k for k in NEEDS if not s.get(k)]
        if s.get("n") in story and not TITLE_OPEN_RE.search(story[s["n"]].splitlines()[0]) and f" {_plain(s.get('title'))} " not in f" {_plain(story_title(story[s['n']]))} ":
            bad.append(w + f"the approved title is \"{story_title(story[s['n']])[:140]}\"")
        if templates is not None and s.get("template") not in templates:
            bad.append(w + f"no template {s.get('template')} in the pack")
        if not re.fullmatch(r"[a-z0-9-]+", str(s.get("slug") or "")):
            bad.append(w + "slug: a-z 0-9 - only")
        if s.get("scene") not in ("agent", "script"):
            bad.append(w + "scene is agent or script")
        if s.get("visual", "bespoke") not in VISUALS:
            bad.append(w + f"visual is one of {', '.join(VISUALS)}")
        if not 2 <= len(s.get("beats") or []) <= MAX_BEATS:
            bad.append(w + f"2-{MAX_BEATS} beats")
        if len(str(s.get("point") or "").split()) > MAX_POINT:
            bad.append(w + f"the point is one short sentence (at most {MAX_POINT} words): two points are two slides")
        n = len(words_of(s).split())
        if n > MAX_WORDS:
            bad.append(w + f"{n} words (at most {MAX_WORDS}): nobody takes that in while someone talks")
        if any(not r for _, r in copy_items(s)):
            bad.append(w + 'copy is a list of ["the exact words", "what they are"]')
        if known:
            lost = sorted(f for f in _figures(words_of(s)) - known if len(f) > 1)
            if lost:
                bad.append(w + f"{', '.join(lost)} stand(s) in no source ({', '.join(SOURCES[:3])}): use the owner's figures only")
        if s.get("n") in story and s.get("copy") is not None:
            lost = words_lost(s, story[s["n"]])
            if lost:
                bad.append(w + "approved words neither in `copy` nor in `aloud` (what is said, not shown): " + " | ".join(f'"{x[:110]}"' for x in lost[:6]))
            bad += [w + f'the owner approved "{b[:120]}", not "{a[:120]}": their wording, whole or a part of it' for a, b in reworded(s, story[s["n"]])[:4]]
        for number, noun, said in counted(str(s.get("title") or "")):
            v = _count_entry(d, number, noun)
            if (number, noun) in named:
                continue
            named.add((number, noun))
            if v is None:
                bad.append(w + f'"{said}" counts something: put its {number} names in `counts`, or "not named in the sources" to ask the owner')
            elif not isinstance(v, str) and len(v) != number:
                bad.append(w + f'`counts` has {len(v)} name(s) for "{said}"')
    agents = sum(s.get("scene") == "agent" for s in S)
    if agents > max(2, (len(S) + 2) // 3):
        bad.append(f"{agents} slides with scene agent (at most {max(2, (len(S) + 2) // 3)}): only where the point is a thing that moves")
    return bad + fast_cast.problems_in_contract(d) + _pairs(S)


def _pairs(S):
    """A shared element is written on both slides, on neighbours, with a box where it travels."""
    bad, by = [], {s["n"]: s for s in S if isinstance(s.get("n"), int)}
    for s in by.values():
        for kind in ("carry", "join"):
            c = s.get(kind)
            if not c:
                continue
            for side, back in (("to", "from"), ("from", "to")):
                o = c.get(side)
                if not o:
                    continue
                other = (by.get(o) or {}).get(kind) or {}
                if abs(o - s["n"]) != 1:
                    bad.append(f"slide {s['n']}: a {kind} goes to a neighbour, not to slide {o}")
                elif other.get("id") != c.get("id") or other.get(back) != s["n"]:
                    bad.append(f"slide {s['n']}: {kind} {c.get('id')} is not matched on slide {o}")
            if kind == "carry" and len(c.get("box") or []) != 4:
                bad.append(f"slide {s['n']}: a carry needs its box [left, top, width, height]")
    if sum(1 for s in by.values() if (s.get("carry") or {}).get("to")) > 3:
        bad.append("more than three carries: a deck where everything travels has no moment")
    return bad


# ── the files the rest of the pipeline reads ─────────────────────────────────────────────────
def _line(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _cell(text):
    return _line(text).replace("|", "/")


def thesis(d, title):
    S = d["slides"]
    by = {s["n"]: s for s in S}
    motif = _line(d["motif"])
    out = [f"# Motion Thesis — {title}", "", f"Motif:      {motif.replace(': ', ' — ', 1)}",
           f"Cut:        {_line(d.get('cut') or 'crossfade')}" + ("" if "—" in str(d.get("cut")) else " — as in the contract"),
           f"Close cut:  {_line(d.get('close_cut') or 'crossfade')}" + ("" if "—" in str(d.get("close_cut")) else " — the close"),
           f"Opens:      {_line(d.get('opens'))}", f"Closes:     {_line(d.get('closes'))}"]
    carries = [f"Carry:      {file_name(s)} → {file_name(by[s['carry']['to']])}: {_line(s['carry'].get('look') or s['carry']['id'])}"
               for s in S if (s.get("carry") or {}).get("to")]
    out += carries or ["Carry:      none — no element is shared by two neighbours"]
    echo = S[0].get("echo")
    out.append(f"Echo:       {_line(echo.get('what') or echo['id'])}" if echo else "Echo:       none — the close stands on its own")
    out.append(f"Parts:      {_line(d.get('parts')) or 'none — each slide says its own'}")
    moves = [f"{s['n']:02d} — {_line(s['point']).replace(';', ',')}" for s in S if s["scene"] == "agent"]
    out.append("Moves:      " + ("; ".join(moves) or "none — every point is told by parts that grow, draw or appear"))
    out += ["Hold:       0.3–0.5 s of stillness before each slide's point", "", "## Per slide", "",
            "| # | Point | Recipe | Order |", "|---|---|---|---|"]
    out += [f"| {s['n']} | {_cell(s['point'])} | {_cell(s['recipe'])} | {_cell(' → '.join(s['beats']))} |" for s in S]
    return "\n".join(out) + "\n"


def outline(d, title):
    out = [f"# Narrative Outline — {title}", "", "Compiled from contract.json (fast flow). The words of a slide are in its entry there.", "",
           f"Arc: {_line(d.get('arc') or d.get('opens'))}", ""]
    for s in d["slides"]:
        out += [f"## SLIDE {s['n']}: {_line(s['title'])}", f"Message: {_line(s['title'])}", f"Structure: {_line(s['recipe'])}",
                f"Visual: {s.get('visual', 'bespoke')} — {_line(s['concept']).split('. ')[0]}", f"Emphasis: {_line(s['point'])}",
                f"Density: {len(copy_items(s))} items, {len(words_of(s).split())} words"]
        for kind, said in (("carry", "Carry"), ("join", "Join")):
            c = s.get(kind)
            for side in ("from", "to"):
                if c and c.get(side):
                    out.append(f"{said}: {side} {c[side]:02d} · id {c['id']} · {_line(c.get('look') or c.get('what') or c['id'])}")
        out.append("")
    return "\n".join(out)


def art_direction(d, title, limit):
    """art-direction.md, within `limit` bytes: a concept too long for it is cut at a sentence, the whole stands in contract.json."""
    head = "\n".join([f"# Art Direction — {title}", "", "Compiled from contract.json (fast flow), where every concept stands whole.", "",
                      "## Visual system", "", f"**Motif.** {_line(d['motif'])}", "", "**Vocabulary, colour roles and what is forbidden.**", "",
                      str(d["system"]).strip(), "", f"**How parts arrive.** {_line(d.get('parts'))}", "", "## Per slide", ""])
    room = (limit - len(head.encode()) - 200) // max(1, len(d["slides"]))
    out = [head]
    for s in d["slides"]:
        top, eye = f"### {s['n']:02d} · {_line(s['title'])}\n\n", f"\n\nEye: {_line(s['eye'])}\n"
        text = _line(s["concept"])
        while len((top + text + eye).encode()) > room and ". " in text.rstrip("."):
            text = text.rstrip(".").rsplit(". ", 1)[0] + "."
        out.append(top + text + eye)
    return "\n".join(out)


def slides_table(d):
    return ["| # | File | Template | Visual | Focal | Status |", "|---|---|---|---|---|---|"] + [
        f"| {s['n']:02d} | {file_name(s)} | {s['template']} | {s.get('visual', 'bespoke')} | {_cell(s['eye'].split('→')[0])[:90]} | pending |"
        for s in d["slides"]]


def decisions(d, title, old):
    """design-decisions.md with the contract's table and lock; what stood under other headings stays."""
    keep = re.findall(r"(?ms)^## (?!Slides\b|Locked choices\b)(.*?)(?=^## |\Z)", old)
    locks = re.search(r"(?ms)^## Locked choices[^\n]*\n(.*?)(?=^## |\Z)", old)
    lines = [l for l in (locks.group(1).splitlines() if locks else []) if l.startswith("- ") and not l.startswith("- flow:")]
    out = [f"# Design Decisions — {title}", "", "## Locked choices", ""] + lines + [f"- flow: fast; motif: {_line(d['motif'])[:160]}", "",
           "## Slides", ""] + slides_table(d) + [""]
    aloud = [f"- {s['n']:02d}: {_line(x)}" for s in d["slides"] for x in s.get("aloud") or []]
    if aloud:
        out += ["## Approved words that are spoken, not shown", ""] + aloud + [""]
        keep = [k for k in keep if not k.startswith("Approved words that are spoken")]
    out += ["## " + k.rstrip() + "\n" for k in keep] if keep else ["## Deviations", ""]
    return "\n".join(out) + "\n"
