#!/usr/bin/env python3
"""Draw the README's pipeline diagram — the ten phases, who runs each, and where the gates are.

One layout, two colourways, light and dark each (the README switches with a <picture>
element):

    neutral  docs/readme/public/   teal + amber, system fonts — ships to GitHub, carries no brand
    epam     docs/readme/private/  styled from the EPAM pack's manifest (tokens, radius, gradient,
                                   family) — the private README; never published

    python3 docs/readme/build_pipeline_svg.py [--theme neutral|epam|all]
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "imprimatur", "scripts"))

NEUTRAL = {
    "light": dict(box="#F6F7F9", stroke="#C9CED6", ink="#1F2937", muted="#6B7280", accent="#0F766E", accent2="#0F766E",
                  accent_ink="#FFFFFF", gate="#B45309", gate_fill="#FFF7ED", line="#9CA3AF", pill="#FFFFFF",
                  radius=10, pill_fill=None, font=None),
    "dark": dict(box="#161B22", stroke="#30363D", ink="#E6EDF3", muted="#8B949E", accent="#2DD4BF", accent2="#2DD4BF",
                 accent_ink="#06201D", gate="#F59E0B", gate_fill="#2A1F0A", line="#6E7681", pill="#0D1117",
                 radius=10, pill_fill=None, font=None),
}


def epam_themes():
    """Both EPAM themes from the pack's own manifest: white cards on 1.5 px rule borders, 16 px
    radius, solid blue numerals, the brand gradient on agent pills, purple for the attention
    marks (gates, the revision loop); on dark, dark-card fills and blue-mid where blue fails
    contrast on black (the pack's own rule). Nothing here is typed in by hand."""
    from ds_config import load
    ds = load(os.path.join(REPO, "imprimatur", "design-system"))
    if ds.id != "epam":
        print(f"skipping the EPAM theme: the pack beside the plugin is {ds.name}")
        return {}
    c = ds.color
    grad = ds.gradients().get("brand-h") or ds.gradients().get("brand")
    stops = re.findall(r"(#[0-9A-Fa-f]{6})\s+(\d+)%", grad or "")
    family = ds.get("typography.familyLabel") or "sans-serif"
    font = f"'{family}', -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    radius = int(str(ds.radii().get("md", "16px")).rstrip("px"))
    light = dict(box="#FFFFFF", stroke=c("rule"), ink=c("ink"), muted=c("muted"), accent=c("primary"),
                 accent2=c("accent"), accent_ink="#FFFFFF", gate=c("accent"), gate_fill=c("surface-accent"),
                 line=ds.tokens().get("gray", "#A0A0A0"), pill="#FFFFFF", radius=radius, pill_fill=stops, font=font)
    dark = dict(box=c("card-dark"), stroke=c("card-dark"), ink="#FFFFFF", muted=ds.tokens().get("gray", "#A0A0A0"),
                accent=c("primary-mid"), accent2=ds.tokens().get("lavender", c("accent")), accent_ink="#FFFFFF",
                gate=ds.tokens().get("lavender", c("accent")), gate_fill=c("card-dark"),
                line=ds.tokens().get("dark", "#464648"), pill=c("canvas-dark"), radius=radius, pill_fill=stops, font=font)
    return {"light": light, "dark": dark}


FONT_DEFAULT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

# (number, title, one line of what happens, [(kind, label)...])   kind: agent | skill | note | gate
PHASES = [
    ("1", "Intake", "audience, outcome, length, taste dials", [("note", "orchestrator → deck-brief.md")]),
    ("2", "Structure", "slide-by-slide skeleton, you approve it", [("note", "plan_check.py holds the variance dial")]),
    ("3", "Narrative", "story arc, one brief per slide", [("agent", "deck-narrative")]),
    ("4", "Design", "one look for the deck, then the slides", [("agent", "art-director → deck-designers"), ("gate", "hook checks every slide write")]),
    ("5", "Audits", "mechanical checks, design critique", [("agent", "brand-audit ∥ design-crit ∥ blind-crit")]),
    ("6", "Revisions", "one merged fix batch, re-checked", [("note", "≤ 2 rounds, then escalate")]),
    ("7", "Assembly", "viewer + metadata from deck state", [("skill", "assemble_deck.py"), ("skill", "7b motion, if asked for · motion-crit")]),
    ("8", "Preview", "served locally, one whole-deck QA", [("note", "a look-ahead, not a sign-off")]),
    ("9", "Review", "click an element, say what to change", [("skill", "deck-review"), ("gate", "zero open comments")]),
    ("10", "Export", "PDF, editable PPTX, one HTML file", [("skill", "pdf · pptx · html export"), ("gate", "export gate: no failing check")]),
]

W, H = 1600, 640
BOX_W, BOX_H, GAP, X0 = 272, 92, 40, 20
ROW_Y = [40, 350]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def pill(x, y, w, kind, label, t):
    FONT = t.get("font") or FONT_DEFAULT
    if kind == "agent":
        fill, stroke, ink, dash = ("url(#brand)" if t.get("pill_fill") else t["accent"]), ("none" if t.get("pill_fill") else t["accent"]), t["accent_ink"], ""
    elif kind == "skill":
        fill, stroke, ink, dash = t["pill"], t["accent"], t["ink"], ""
    elif kind == "gate":
        fill, stroke, ink, dash = t["gate_fill"], t["gate"], t["gate"], ""
    else:
        fill, stroke, ink, dash = "none", t["stroke"], t["muted"], ' stroke-dasharray="3 3"'
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="26" rx="13" fill="{fill}" stroke="{stroke}" stroke-width="1.2"{dash}/>']
    tx = x + 12
    if kind == "gate":
        out.append(f'<path d="M{x + 13} {y + 6} l5 3.5 v6 l-5 3.5 l-5 -3.5 v-6 z" fill="{t["gate"]}"/>')
        tx = x + 24
    out.append(f'<text x="{tx}" y="{y + 17.5}" font-family="{FONT}" font-size="13" font-weight="{"600" if kind == "gate" else "500"}" fill="{ink}">{esc(label)}</text>')
    return "\n".join(out)


def render(t):
    FONT = t.get("font") or FONT_DEFAULT
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">',
         '<defs>',
         (('<linearGradient id="brand" x1="0" y1="0" x2="1" y2="0">' + "".join(f'<stop offset="{p}%" stop-color="{h}"/>' for h, p in t["pill_fill"]) + '</linearGradient>') if t.get("pill_fill") else ''),
         f'<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{t["line"]}"/></marker>',
         '</defs>']
    for i, (num, title, what, pills) in enumerate(PHASES):
        row, col = divmod(i, 5)
        x, y = X0 + col * (BOX_W + GAP), ROW_Y[row]
        o.append(f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="{t["radius"]}" fill="{t["box"]}" stroke="{t["stroke"]}" stroke-width="1.5"/>')
        o.append(f'<text x="{x + 18}" y="{y + 34}" font-size="22" font-weight="700" fill="{t["accent"]}" font-family="{MONO}">{num}</text>')
        o.append(f'<text x="{x + 18 + (34 if len(num) > 1 else 22)}" y="{y + 34}" font-size="20" font-weight="700" fill="{t["ink"]}">{esc(title)}</text>')
        o.append(f'<text x="{x + 18}" y="{y + 64}" font-size="14" fill="{t["muted"]}">{esc(what)}</text>')
        py = y + BOX_H + 14
        for kind, label in pills:
            pw = 12 + int(len(label) * 7.1) + 12 + (12 if kind == "gate" else 0)
            o.append(pill(x + 8, py, min(pw, BOX_W - 16), kind, label, t))
            py += 34
        if col < 4:   # arrow to the next box in the row
            ax = x + BOX_W
            o.append(f'<line x1="{ax + 2}" y1="{y + BOX_H / 2}" x2="{ax + GAP - 3}" y2="{y + BOX_H / 2}" stroke="{t["line"]}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    # 5 → 6: down the right edge, across the gap between rows, down into 6
    x5 = X0 + 4 * (BOX_W + GAP) + BOX_W / 2
    x6 = X0 + BOX_W / 2
    ymid = (ROW_Y[0] + BOX_H + 14 + 34 * 2 + ROW_Y[1]) / 2 + 6
    o.append(f'<path d="M{x5} {ROW_Y[0] + BOX_H + 14 + 34 * 1 + 10} V{ymid} H{x6} V{ROW_Y[1] - 3}" fill="none" stroke="{t["line"]}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    # revision loop: 6 back to 4 (dashed), drawn above the row-2 boxes
    x4 = X0 + 3 * (BOX_W + GAP) + BOX_W / 2
    o.append(f'<path d="M{x6 + 40} {ROW_Y[1]} V{ymid + 18} H{x4} V{ROW_Y[0] + BOX_H + 14 + 34 * 2 + 4}" fill="none" stroke="{t["accent2"]}" stroke-width="1.4" stroke-dasharray="5 4" marker-end="url(#arrow)"/>')
    o.append(f'<text x="{x4 + 10}" y="{ymid + 14}" font-size="12.5" fill="{t["accent2"]}">fixes go back to the designer</text>')
    # legend
    ly = H - 36
    o.append(pill(X0, ly, 96, "agent", "agent", t))
    o.append(pill(X0 + 110, ly, 112, "skill", "skill / script", t))
    o.append(pill(X0 + 236, ly, 150, "gate", "gate: a hook blocks", t))
    o.append(pill(X0 + 400, ly, 130, "note", "orchestrator step", t))
    o.append(f'<text x="{W - 20}" y="{ly + 18}" text-anchor="end" font-size="12.5" fill="{t["muted"]}">every value a slide is judged by comes from the active design-system pack</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Draw the README pipeline diagram.")
    ap.add_argument("--theme", choices=["neutral", "epam", "all"], default="all")
    a = ap.parse_args()
    targets = []
    if a.theme in ("neutral", "all"):
        targets.append((NEUTRAL, os.path.join(HERE, "public")))
    if a.theme in ("epam", "all"):
        targets.append((epam_themes(), os.path.join(HERE, "private")))
    for themes, out in targets:
        os.makedirs(out, exist_ok=True)
        for name, t in themes.items():
            p = os.path.join(out, f"pipeline-{name}.svg")
            open(p, "w", encoding="utf-8").write(render(t))
            print("wrote", os.path.relpath(p, REPO))


if __name__ == "__main__":
    main()
