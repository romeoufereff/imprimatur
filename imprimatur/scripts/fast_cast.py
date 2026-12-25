#!/usr/bin/env python3
"""The deck's cast: the things several slides show, drawn once by the contract's author, placed by every builder.

Ten builders who each draw a trailer from words draw ten trailers. `contract.json` names what recurs
(`"cast": {"trailer": [1, 2, 4]}`), the author draws each one in `cast.md`, looks at a sheet of them once,
and `imprimatur fast cast --go` hands the drawing to the builders of those slides.
"""
import html
import os
import re

CAST = "cast.md"
MOST = 4
SHAPES = "g path rect circle ellipse line polyline polygon"
RULE = """Copy the group into your SVG and place it: `<g transform="translate(x y) scale(k)">…</g>`, k = the width you need ÷ the width of
its box. Split it into labelled groups where its parts arrive one after the other. Add what your slide says about it (its load, its
state, an open door) and change a colour by its role, on a dark slide above all; its shape stays. Where your entry gives a box for it,
keep the place and the width and let the height follow. Lines scale with k: near half size or less, set their weights again."""
BLOCK = re.compile(r"```svg([^\n]*)\n(.*?)\n?```", re.S)
ATTR = re.compile(r'(\w+)="([^"]*)"')
FORBIDDEN = re.compile(r"<\s*(?!/?(?:" + SHAPES.replace(" ", "|") + r")\b)/?\s*([a-z!?][\w-]*)|\b(on\w+|style|class|id|(?:xlink:)?href)\s*=|(url)\(", re.I)


def problems_in_contract(d):
    """`cast` of the contract: names, each with the slides that show it."""
    cast, bad = d.get("cast") or {}, []
    if not isinstance(cast, dict):
        return ['cast is {"<name>": [slide numbers]}, or left out']
    known = [s.get("n") for s in d.get("slides") or []]
    if len(cast) > MOST:
        bad.append(f"cast: {len(cast)} things (at most {MOST}): only what has a shape of its own and stands on two slides or more")
    for name, on in cast.items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
            bad.append(f'cast "{name}": a-z 0-9 - only')
        if not isinstance(on, list) or len(set(map(str, on))) < 2 or not all(n in known for n in on):
            bad.append(f'cast "{name}": the numbers of the two or more slides that show it')
    return bad


def on_slide(d, n):
    cast = d.get("cast")
    return [k for k, v in cast.items() if n in v] if isinstance(cast, dict) else []


def parse(text, names):
    """({name: {box, use, svg}}, what does not hold) of cast.md against the names in the contract."""
    got, bad = {}, []
    for head, body in BLOCK.findall(text):
        a = dict(ATTR.findall(head))
        name, box, w = a.get("name", ""), a.get("box", "").split(), None
        if name not in names:
            bad.append(f'"{name}" is not in the contract\'s cast ({", ".join(names)})')
        elif len(box) != 4 or not all(re.fullmatch(r"-?\d+(\.\d+)?", x) for x in box) or min(float(box[2]), float(box[3])) <= 0:
            bad.append(f'{name}: box="x y width height"')
        elif FORBIDDEN.search(body):
            w = next(g for g in FORBIDDEN.search(body).groups() if g)
            bad.append(f"{name}: {w} is not allowed; flat shapes only ({SHAPES})")
        elif len(re.findall(r"<g\b(?![^>]*/>)", body)) != len(re.findall(r"</g\s*>", body)):
            bad.append(f"{name}: its groups do not close")
        elif not re.search(r"<(?!g\b)[a-z]", body):
            bad.append(f"{name}: nothing is drawn")
        else:
            got[name] = {"box": " ".join(box), "use": a.get("use", ""), "svg": body.strip()}
    bad += [f'{n}: no ```svg name="{n}" box="…" use="…" block' for n in names if n not in got and not any(b.startswith((n + ":", f'"{n}"')) for b in bad)]
    return got, bad


def sheet(got, path):
    """Each one large, and as small as a slide may show it: what its author looks at."""
    import check_browser
    rows = []
    for name, m in got.items():
        w, h = (float(x) for x in m["box"].split()[2:])
        k = min(820 / w, 420 / h)
        big, small = (f'<svg viewBox="{m["box"]}" width="{w * s:.0f}" height="{h * s:.0f}" fill="none">{m["svg"]}</svg>' for s in (k, k / 5))
        rows.append(f'<div style="display:flex;align-items:end;gap:60px;padding:30px"><div>{big}</div><div>{small}</div>'
                    f'<b style="font:20px sans-serif">{html.escape(name)}</b></div>')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with check_browser.open_browser() as b:
        page = b.new_page(viewport={"width": 1280, "height": 300})
        try:
            page.set_content('<body style="margin:0;background:#fff">' + "".join(rows))
            page.screenshot(path=path, full_page=True)
        finally:
            page.close()


def section(got, names):
    """The part of a packet for a slide that shows these."""
    rows = [f"### {n} (box {got[n]['box']}): {got[n]['use']}\n```svg\n{got[n]['svg']}\n```" for n in names if n in got]
    return "\n\n".join(["## Drawn for you: place it, do not draw it again", RULE, *rows]) + "\n" if rows else ""
