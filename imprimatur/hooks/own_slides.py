#!/usr/bin/env python3
"""
Which slides are a designer's own? One answer for the hooks that ask when a designer stops
(designer_stop_gate.py checks them, record_model.py records them).

Until 1.16.0 only Write/Edit calls and `new_slide.py` counted, so a designer that edited with `sed`,
a heredoc or a short Python script had no slides at all and stopped unchecked. A shell command
cannot be read reliably for what it writes, so three things are put together:

  given     the slides the prompt names: `Chunk: slides A-B`, `Slide: N`, a round's heading (`REVISION round 1 —
            slides 6, 7, 9`), the `--slides` / `--files` of the check it is told to run. A given slide
            is its own when the file changed since the role started.
  written   a Write, an Edit or a new_slide.py call on the slide; or a writing shell command that
            names the slide, when the file last changed while that command ran.
  unclear   only when the prompt names no slides: one that changed while a writing command of this
            role ran and that nothing above settles. It may be a parallel designer's, so it is
            never checked, blocked on or marked for this one: the caller says so instead.

Everything else that changed is a neighbour's. A role that only read has none.
"""
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
SLIDE_RE = re.compile(r"^\d{2}-[\w.-]*\.html$")
NEW_SLIDE_RE = re.compile(r"new_slide\.py\b.*?--deck-dir\s+(\"[^\"]+\"|'[^']+'|\S+).*?--n\s+(\d+).*?--slug\s+(\S+)", re.S)

NUMS = r"\d{1,2}\b(?:\s*(?:,\s*and\b|,|–|—|-|\band\b|&)\s*\d{1,2}\b)*"
HEAD_RE = re.compile(r"^\W*(?:slide(?=:)|chunk|revision|revise|review|round|fix|build|rebuild)\b", re.I)
SLIDES_RE = re.compile(r"\bslides?\s*:?\s*\(?\s*(" + NUMS + ")", re.I)
ARG_SLIDES_RE = re.compile(r"\bcheck\s+chunk\b[^\n]*?--slides\s+([\d,–-]+)")
ARG_FILES_RE = re.compile(r"--files((?:\s+[\"']?\S*?\d{2}-[\w.-]*\.html[\"']?)+)")
NOT_ITS_OWN_RE = re.compile(r"do(?: not|n't) touch|\b(?:an)?other (?:designers?|agents?)\b|\bfrozen\b|\bother slides\b", re.I)

# A command that can write a slide. Reading one (cat, a render, a QA run saved to a .json) while its
# own designer changes it must not make it this role's.
SLIDE_ARG = r"(?:\"[^\"\n]*\.html\"|'[^'\n]*\.html'|[^\s;|&<>\"']*\.html|\"?\$\{?\w+\}?\"?)(?=\s|$|[;|&)])"
WRITES_RE = re.compile(
    r"\bsed\s+(?:-\w+\s+)*-\w*i|\bperl\s+(?:-\w+\s+)*-\w*i|(?:^|[\n;|&(])\s*patch\s|\bgit\s+apply\b"
    r"|>{1,2}\s*" + SLIDE_ARG + r"|\btee\s+(?:-a\s+)?" + SLIDE_ARG +
    r"|\b(?:cp|mv)\s[^\n;|&]*?\s" + SLIDE_ARG + r"\s*(?:$|[\n;|&)])")
INLINE_RE = re.compile(r"\b(?:python3?|node|ruby)\s+(?:-\w+\s+)*(?:-c\b|-e\b|-(?=\s|$)|<<)")
INLINE_WRITES_RE = re.compile(r"\bwrite|\bopen\([^\n]*,\s*(?:mode=)?[\"'][rb]*[wax+]|\b(?:shutil|os)\.(?:copy|move|replace|rename)")
SCRIPT_RE = re.compile(r"\b(?:python3?|node|ruby|bash|sh|zsh)\s+(?:-\w+\s+)*(\"[^\"]+\"|'[^']+'|[^\s;|&<>]+\.(?:py|js|mjs|rb|sh))")
SLACK = 1.0                          # seconds: a file's clock against the transcript's


def nums_in(text):
    """'5–7' / '6, 7 and 9' → the numbers; a span that runs backwards or is absurd gives none."""
    out = []
    for part in re.split(r",|\band\b|&", re.sub(r"[–—]", "-", text)):
        m = re.match(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$", part)
        if m:
            out += range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)
    return sorted(set(out))


def named(prompt):
    """The slide numbers a designer's prompt gives it, [] when it names none."""
    found = set()
    for line in (prompt or "").splitlines():
        if not HEAD_RE.match(line):
            continue
        for m in SLIDES_RE.finditer(line):
            # the words around it, up to the next bracket or stop: "(another agent owns slides 9-12)"
            before = re.split(r"[.;(]\s", line[:m.start()])[-1]
            after = re.split(r"[.;(]", line[m.end():])[0]
            if not NOT_ITS_OWN_RE.search(before + " " + after):
                found.update(nums_in(m.group(1)))
                break
        if found:
            break
    for m in ARG_SLIDES_RE.finditer(prompt or ""):
        found.update(nums_in(m.group(1).strip(",-–")))
    for m in ARG_FILES_RE.finditer(prompt or ""):
        found.update(int(n) for n in re.findall(r"(?:^|[\s/\"'])(\d{2})-[\w.-]*\.html", m.group(1)))
    return sorted(found)


def _when(rec):
    try:
        return datetime.fromisoformat(str(rec.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def calls(recs):
    """[(tool, input, start, end)]; a time is None when the transcript has none."""
    out, by_id = [], {}
    for r in recs:
        content = (r.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                by_id[b.get("id")] = len(out)
                out.append([b.get("name"), b.get("input") or {}, _when(r), None])
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in by_id:
                out[by_id[b["tool_use_id"]]][3] = _when(r)
    return out


def _by_tool(made):
    """The slides named by a Write, an Edit or a new_slide.py call, wherever they are."""
    out = set()
    for tool, inp, _a, _b in made:
        if tool in ("Write", "Edit"):
            p = str(inp.get("file_path") or "")
            if SLIDE_RE.match(os.path.basename(p)) and os.path.isfile(p):
                out.add(os.path.abspath(p))
        elif tool == "Bash" and "new_slide.py" in str(inp.get("command") or ""):
            m = NEW_SLIDE_RE.search(str(inp["command"]))
            if m:
                p = os.path.join(m.group(1).strip("\"'"), f"{int(m.group(2)):02d}-{m.group(3)}.html")
                if os.path.isfile(p):
                    out.add(os.path.abspath(p))
    return out


def _can_write(command):
    if WRITES_RE.search(command) or (INLINE_RE.search(command) and INLINE_WRITES_RE.search(command)):
        return True
    # a script of the role's own; the engine's scripts write no slide (new_slide.py is read above)
    return any(not os.path.isfile(os.path.join(SCRIPTS, os.path.basename(m.group(1).strip("\"'"))))
               for m in SCRIPT_RE.finditer(command))


def find(payload, transcript_path):
    """{"given": [n], "own": [path], "unclear": [path], "deck": path or None} for a stopping designer."""
    sys.path.insert(0, HERE)
    import agent_header
    import save_report
    recs = save_report.records(transcript_path)
    prompt = save_report.prompt_of(recs)
    made = calls(recs)
    own, unclear = _by_tool(made), set()
    given = named(prompt)
    deck = agent_header.field(prompt, "DECK")
    if not deck:
        cwd = payload.get("cwd") or ""
        deck = (cwd if agent_header.looks_like_deck(cwd or os.devnull) else
                os.path.dirname(sorted(own)[0]) if own else None)
    start = next((t for t in map(_when, recs) if t), None)
    if deck and start:
        shell = [(str(i.get("command") or ""), a, b) for t, i, a, b in made if t == "Bash"]
        shell = [(c, a, b) for c, a, b in shell if a and _can_write(c)]
        for name in sorted(os.listdir(deck)):
            p = os.path.abspath(os.path.join(deck, name))
            if not SLIDE_RE.match(name) or p in own or not os.path.isfile(p):
                continue
            at = os.path.getmtime(p)
            if at < start - SLACK:
                continue
            during = [c for c, a, b in shell if a - SLACK <= at and (b is None or at <= b + SLACK)]
            if int(name[:2]) in given or any(name in c for c in during):
                own.add(p)
            elif during and not given:
                unclear.add(p)
    return {"given": given, "own": sorted(own), "unclear": sorted(unclear), "deck": deck}
