#!/usr/bin/env python3
"""Speaker notes of a slide file, read the way the PPTX export reads them.

    speaker_notes.py <slide.html> [...]        # print each slide's notes as JSON

One source for the notes, written once in the slide (skills/pptx-export/SKILL.md § Speaker
notes convention):

    <aside class="notes" style="display:none" data-seconds="45">
      <p>Open with the cost of context loss.</p>
    </aside>
    <!-- notes: Short form also works. Blank lines split paragraphs. -->

Recognised, as extract_ir.py's NOTES_JS recognises them: `aside.notes`, `aside.speaker-notes`,
any `.speaker-notes`, any `[data-speaker-notes]` (its value wins over its text), and a comment
that starts `notes:` / `speaker notes:` / `speaker-notes:`. A `<p>` or `<li>` inside an element
is one paragraph; otherwise blank lines split them. Ordinary comments are never notes.

`data-seconds` on the notes element is the optional rehearsal target for the slide: the
presenter view (presenter.js, opened with N in the deck viewer) shows the time spent on the
slide against it. Nothing else reads it; the PPTX export ignores it.

assemble_deck.py writes every slide's notes into index.html (`<script id="deck-notes">`), where
the presenter view reads them: a deck re-assembled after a notes edit shows the new text.
"""
import json
import re
import sys
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
        "source", "track", "wbr"}
COMMENT_RE = re.compile(r"^\s*(?:speaker[\s-]?)?notes\s*:\s*([\s\S]*)$", re.I)


def _clean(text):
    """Blank lines split paragraphs; whitespace inside one collapses (NOTES_JS's clean())."""
    return [re.sub(r"\s+", " ", t).strip() for t in re.split(r"\n\s*\n", text) if re.sub(r"\s+", " ", t).strip()]


def _is_notes(tag, attrs):
    cls = (attrs.get("class") or "").split()
    return ((tag == "aside" and ("notes" in cls or "speaker-notes" in cls))
            or "speaker-notes" in cls or "data-speaker-notes" in attrs)


class _Notes(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements, self.comments = [], []
        self.cur = None          # the notes element being read: {depth, attr, text, blocks, block, seconds}

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if self.cur is None:
            if _is_notes(tag, a):
                sec = None
                m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*s?\s*$", a.get("data-seconds", ""))
                if m:
                    sec = float(m.group(1))
                self.cur = {"depth": 0 if tag in VOID else 1, "attr": a.get("data-speaker-notes"),
                            "text": [], "blocks": [], "block": None, "bdepth": 0, "seconds": sec}
                if tag in VOID:
                    self._close()
            return
        if tag in VOID:
            return
        self.cur["depth"] += 1
        if tag in ("p", "li"):
            if self.cur["block"] is None:
                self.cur["block"] = []
                self.cur["bdepth"] = self.cur["depth"]

    def handle_startendtag(self, tag, attrs):
        if self.cur is None and _is_notes(tag, {k: (v or "") for k, v in attrs}):
            self.handle_starttag(tag, attrs)
            if self.cur is not None:
                self._close()

    def handle_endtag(self, tag):
        if self.cur is None or tag in VOID:
            return
        if self.cur["block"] is not None and self.cur["depth"] == self.cur["bdepth"] and tag in ("p", "li"):
            self.cur["blocks"].append("".join(self.cur["block"]))
            self.cur["block"] = None
        self.cur["depth"] -= 1
        if self.cur["depth"] <= 0:
            self._close()

    def handle_data(self, data):
        if self.cur is not None:
            self.cur["text"].append(data)
            if self.cur["block"] is not None:
                self.cur["block"].append(data)

    def handle_comment(self, data):
        m = COMMENT_RE.match(data)
        if m:
            self.comments.extend(_clean(m.group(1)))

    def _close(self):
        c, self.cur = self.cur, None
        if c["block"] is not None:
            c["blocks"].append("".join(c["block"]))
        if c["attr"] and c["attr"].strip():
            paras = _clean(c["attr"])
        elif c["blocks"]:
            paras = [t for t in (re.sub(r"\s+", " ", b).strip() for b in c["blocks"]) if t]
        else:
            paras = _clean("".join(c["text"]))
        self.elements.append((paras, c["seconds"]))


def extract(html):
    """→ {"notes": [paragraph, …], "seconds": target or None} for one slide's HTML."""
    p = _Notes()
    p.feed(html)
    p.close()
    if p.cur is not None:      # an element never closed: what it held so far
        p._close()
    notes = [t for paras, _ in p.elements for t in paras] + p.comments
    secs = next((s for _, s in p.elements if s is not None), None)
    return {"notes": notes, "seconds": (int(secs) if secs is not None and float(secs).is_integer() else secs)}


def deck_notes(deck_dir, files):
    """{file: {"notes": [...], "seconds": n}} for the slides that carry notes or a target."""
    import os
    out = {}
    for f in files:
        path = os.path.join(deck_dir, f)
        if not os.path.isfile(path):
            continue
        n = extract(open(path, encoding="utf-8").read())
        if n["notes"] or n["seconds"] is not None:
            out[f] = n
    return out


def script_json(obj):
    """JSON safe inside a <script> element (no `</`, no `<!--`)."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\u0021--")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(json.dumps({p: extract(open(p, encoding="utf-8").read()) for p in sys.argv[1:]}, indent=1, ensure_ascii=False))
