#!/usr/bin/env python3
"""The deck's recurring marks, drawn once: every one-call designer places the same good drawing.

    marks.py --deck-dir D --shared shared.md --slides slides.json [--model M] [--effort E] [--looks 1] [--names N…]

A designer who answers once cannot look at the trailer it drew, and ten of them draw ten trailers.
One call draws the subjects that several slides repeat (scripts/quick/marks-card.md), a script
renders them large and small, and the same author corrects them from that picture. The code goes
into shared.md under "Marks of this deck", so every slide's call reads it from the cache.

Writes D/marks/sheet.png and marks.md, and shared.md in place (run again: the section is replaced).
Exit 0 with marks or when the deck repeats none, 2 when none could be drawn (shared.md untouched).
"""
import argparse
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path[:0] = [HERE, SCRIPTS]
from draw import ask, find_runner, log, top_model  # noqa: E402

CARD = os.path.join(HERE, "marks-card.md")
HEAD = "## Marks of this deck: place these, do not draw them again"
RULE = ("Copy the group into your SVG and place it: `<g data-part=\"…\" transform=\"translate(x y) scale(k)\">…</g>`, with k = the width you "
        "need ÷ the width of its box. Write the `data-part` yourself. You may add what your slide says about it (its load, its state, an "
        "open door) and change a colour by its role; its shape stays. Where the entry gives a box for it, keep the box's place and width "
        "and let the height follow. Stroke widths scale with k; near half size or less set them again.")
BLOCK = re.compile(r"```svg([^\n]*)\n(.*?)\n?```", re.S)
ATTR = re.compile(r'(\w+)="([^"]*)"')
BANNED = re.compile(r"<\s*(?!/?(?:g|path|rect|circle|ellipse|line|polyline|polygon)\b)/?\s*([a-z!?][\w-]*)|\b(on\w+|style|class|id|href)\s*=", re.I)
MAX = 4


def parse(reply):
    """(marks, problems) of a reply; `none` gives ([], [])."""
    marks, bad = [], []
    for head, body in BLOCK.findall(reply):
        a = dict(ATTR.findall(head))
        name, box = a.get("name", ""), a.get("box", "").split()
        if not re.fullmatch(r"[a-z][a-z0-9-]*", name) or len(box) != 4 or not all(re.fullmatch(r"-?\d+(\.\d+)?", x) for x in box):
            bad.append(f'mark "{name}": needs name="a-z" and box="x y width height"')
        elif float(box[2]) <= 0 or float(box[3]) <= 0:
            bad.append(f'mark "{name}": its box has no size')
        elif BANNED.search(body):
            m = BANNED.search(body)
            bad.append(f'mark "{name}": {m.group(1) or m.group(2)} is not allowed')
        elif len(re.findall(r"<g\b", body)) != len(re.findall(r"</g\s*>", body)):
            bad.append(f'mark "{name}": its groups do not close')
        else:
            marks.append({"name": name, "box": " ".join(box), "use": a.get("use", ""), "svg": body.strip()})
    if not marks and not bad and reply.strip().strip("`.").lower() != "none":
        bad.append("no svg block and not the word none")
    if len(marks) > MAX:
        bad.append(f"{len(marks)} marks: at most {MAX}")
    return marks, bad


def sheet(marks, path):
    """Each mark large and at a fifth of that, on white: what its author looks at."""
    import check_browser
    rows = []
    for m in marks:
        w, h = (float(x) for x in m["box"].split()[2:])
        k = min(820 / w, 420 / h)
        big, small = (f'<svg viewBox="{m["box"]}" width="{w * s:.0f}" height="{h * s:.0f}" fill="none" overflow="visible">{m["svg"]}</svg>'
                      for s in (k, k / 5))
        rows.append(f'<div style="display:flex;align-items:end;gap:60px;padding:30px"><div>{big}</div><div>{small}</div>'
                    f'<b style="font:20px sans-serif">{html.escape(m["name"])}</b></div>')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with check_browser.open_browser() as b:
        page = b.new_page(viewport={"width": 1280, "height": 300})
        page.set_content('<body style="margin:0;background:#fff">' + "".join(rows))
        page.screenshot(path=path, full_page=True)
        page.close()


def section(marks):
    out = [HEAD, RULE] + [f"### {m['name']} (box {m['box']}): {m['use']}\n```svg\n{m['svg']}\n```" for m in marks]
    return "\n\n".join(out) + "\n"


def put(shared, marks):
    """shared.md with the section replaced, or added at its end."""
    head = shared.split("\n" + HEAD)[0].rstrip() + "\n"
    return head + ("\n" + section(marks) if marks else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("--deck-dir", "--shared", "--slides"):
        ap.add_argument(name, required=True)
    ap.add_argument("--model", help="default: the strongest of the adapter")
    ap.add_argument("--names", nargs="+", help="the subjects the contract names (its `cast`): draw exactly these")
    ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    ap.add_argument("--looks", type=int, default=1)
    a = ap.parse_args(argv)
    runner = find_runner()
    if not runner:
        sys.exit("marks: this agent has no one-call runner; set IMPRIMATUR_ONE_CALL to a command that has one")
    model = a.model or top_model(runner)
    with open(CARD, encoding="utf-8") as f:
        system = f.read()
    with open(a.shared, encoding="utf-8") as f:
        shared = f.read()
    with open(a.slides, encoding="utf-8") as f:
        entries = "\n\n".join(s["entry"] for s in json.load(f))
    base = f"{put(shared, []).strip()}\n\n# The slides\n\n{entries}\n\n" + (f"The marks to draw, by name: {', '.join(a.names)}.\n\n" if a.names else "")
    png = os.path.join(a.deck_dir, "marks", "sheet.png")
    best, text, images, looks, tries = None, base + "Draw the marks now.", [], a.looks, 0
    while tries < a.looks + 3:
        tries += 1
        r = ask(runner, model=model, effort=a.effort, system=system, text=text, images=images)
        marks, bad = parse(r["text"]) if r["ok"] else ([], [r.get("error")])
        lost = sorted(set(a.names or []) - {m["name"] for m in marks})
        if r["ok"] and not bad and lost:
            bad = [f"no drawing of {', '.join(lost)}"]
        log(a.deck_dir, ev="call", what="marks", ok=not bad, model=r.get("model"), usage=r.get("usage"), seconds=r.get("seconds"),
            error="; ".join(map(str, bad)) or None)
        if bad:
            text, images = base + "Your last answer could not be used: " + "; ".join(map(str, bad)) + ". Answer again, whole.", []
            continue
        best = marks
        if not marks:
            break
        sheet(marks, png)
        if looks <= 0:
            break
        looks -= 1
        text = (base + "Your marks as they stand:\n" + "\n".join(f'```svg name="{m["name"]}" box="{m["box"]}" use="{m["use"]}"\n{m["svg"]}\n```'
                for m in marks) + "\n\nThe picture shows them large and small. Look as someone who has no label: is each named in one second, "
                "is every line joined, does it stand on its ground, is it finished? Correct what is not, and answer with all marks, whole.")
        images = [png]
    if best is None:
        print("marks: none could be drawn", file=sys.stderr)
        return 2
    os.makedirs(os.path.join(a.deck_dir, "marks"), exist_ok=True)
    with open(os.path.join(a.deck_dir, "marks", "marks.md"), "w", encoding="utf-8") as f:
        f.write(section(best) if best else "none\n")
    with open(a.shared, "w", encoding="utf-8") as f:
        f.write(put(shared, best))
    print("marks: " + (", ".join(m["name"] for m in best) or "none: no subject is repeated"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
