#!/usr/bin/env python3
"""
Boot-sequence essentials for the active design-system pack (WP6) — replaces
reading `design-system.json` (14KB) + the pack's `SKILL.md` (24-27KB) +
`tailwind.config.js` (6-7KB) + `slide-base.html` (14-16KB) in full for every
template-slide spawn (designer, brand-audit, design-crit). Those four files
together were 65-90K tokens of boot context per agent, almost entirely
re-stating the same handful of facts: what prefix, what palette, what type
scale, what footer string, what logo rule.

Everything here comes from `design-system.json` (structured, via `ds_config`)
plus a best-effort scan of the pack's `SKILL.md` for a few sections
(`## Logo`, `## Template library`, an `Eyebrow:` line, `### The brand
gradient`) that design-system.json does not carry as structured data. A
section SKILL.md doesn't declare is printed as "(not declared by this pack)"
rather than guessed — the same "an empty answer is a real answer" principle
`pack_inventory.py` already uses.

`design-craft.md` (or whatever reference the pack ships for bespoke-SVG rules)
is intentionally NOT summarized here — WP6: read it only when a brief says
`Visual: bespoke`/`chart`, not on every boot.

`--no-templates` drops the `## Templates` index (≈ 7 KB of a 10 KB brief on a
92-template pack). The index exists for the PLANNER (phase 4a picks templates and
rotates breathers); a designer's templates are already locked in the plan and an
auditor judges values, not template choice — neither needs the list, and both
re-read their boot on every turn (2026-10-04 measurement: 9,850 B vs the "~2 KB"
the agent definitions promised).

The pack's optional prose layer (`design-system.json` → `prose`: character, named
rules, do's and don'ts, known gaps, elevation ladder) is printed as `## Pack rules`,
capped at PROSE_BUDGET bytes so the designer boot stays inside its ≤ 3.5 KB budget;
whatever does not fit is counted and pointed at, never silently dropped. `--prose`
prints only that layer, uncapped (design-crit cites the rules by name from it).
A pack without the block prints nothing extra — the brief is byte-identical.

The pack's `diagram` block, when it has one, is printed as `## Diagram vocabulary`: the
decision colour (`decisionRole`, default `accent`), its tint, and what the colour means in
this pack (`decisionMeaning`, optional). That meaning is one pack's convention, so the
critics read it from here instead of carrying it in their own prompts; a pack that declares
no meaning leaves it to each deck's legend. `--prose` prints this section too (design-crit's
boot reads only that form). A pack without a `diagram` block prints nothing extra.

Pack resolution is `ds_config.load()`'s: `--design-system`, else the deck's own
`deck-state.json` → `design_system` (`--deck-dir`, else $DECK, else the cwd), else
$DECK_DESIGN_SYSTEM, else the default pack. An agent's Bash call runs from the session's
cwd with no $DECK exported, so in a deck context pass `--deck-dir "$DECK"`: without it the
brief describes the session's default pack, not the deck's (2026-12-01: design-crit on an
ACME-pinned deck reported "the pack declares no named rules" from the EPAM pack's brief).

Usage:
    pack_brief.py [--deck-dir DECK | --design-system PATH] [--no-templates] [--prose]
"""
import argparse
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ds_config import load  # noqa: E402


def extract_section(text, heading, max_lines=8):
    """Content of a `## <heading>` (or `### <heading>`) section, case-insensitive,
    word-bounded so '## Logo' doesn't also match '## Logo library'."""
    if not text:
        return None
    pat = re.compile(
        r"^#{2,3}\s+" + re.escape(heading) + r"\s*$(.*?)(?=^#{1,3}\s|\Z)",
        re.M | re.S | re.I,
    )
    m = pat.search(text)
    if not m:
        return None
    lines = [l for l in m.group(1).splitlines() if l.strip()]
    return "\n".join(lines[:max_lines])


def extract_line(text, prefix):
    """First line (anywhere) starting with `prefix`, case-insensitive."""
    if not text:
        return None
    for line in text.splitlines():
        s = line.strip().lstrip("-").strip()
        if s.lower().startswith(prefix.lower()):
            return s
    return None


# Bytes the prose layer may add to the brief. The designer boot is promised ≤ 3 KB and
# tested at ≤ 3.5 KB; the token/type part of a public pack's brief is ~1.5 KB, so the
# layer gets what is left with headroom. Order is priority: named rules (the critic cites
# them), known gaps (so nobody invents around them), don'ts, character, elevation.
PROSE_BUDGET = 1550


def _clip(text, n):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def prose_lines(ds, budget=PROSE_BUDGET):
    """The pack's prose layer as brief lines, or [] when the pack declares none.

    With a budget, each entry is clipped to one line and entries that do not fit are
    counted in a closing pointer line. budget=None prints everything in full.
    """
    prose = ds.get("prose")
    if not isinstance(prose, dict) or not prose:
        return []
    full = budget is None
    entries = []  # (section, line)
    for r in prose.get("namedRules") or []:
        if not isinstance(r, dict) or not r.get("name"):
            continue
        enf = r.get("enforcedBy") or []
        enf = [enf] if isinstance(enf, str) else enf
        line = f"{r['name']}: {r.get('rule', '')}"
        if full and r.get("why"):
            line += f" Why: {r['why']}"
        line = "  - " + (line if full else _clip(line, 160))
        if enf and full:  # what enforces a rule matters to the critic, not the designer
            line += f" [{', '.join(enf)}]"
        entries.append(("Named rules", line))
    for d in prose.get("dos") or []:
        if not isinstance(d, dict):
            continue
        if full:
            entries.append(("Do / don't", f"  - Do: {d.get('do', '')} | Don't: {d.get('dont', '')}"
                            + (f" Why: {d['why']}" if d.get("why") else "")))
        elif d.get("dont"):
            why = f" — {d['why']}" if d.get("why") else ""
            entries.append(("Do / don't", "  - " + _clip(f"Don't {d['dont'].rstrip('.')}{why}", 140)))
    gaps = [g for g in prose.get("knownGaps") or [] if g]
    if gaps:
        entries.insert(sum(1 for s, _ in entries if s == "Named rules"),
                       ("Known gaps", "  " + (" · ".join(g.rstrip(".") for g in gaps) if full
                                       else _clip(" · ".join(g.rstrip(".") for g in gaps), 200))))
    if prose.get("character"):
        entries.append(("Character", "  " + (prose["character"] if full else _clip(prose["character"], 170))))
    elev = [e for e in prose.get("elevation") or [] if isinstance(e, dict) and e.get("level")]
    if elev:
        entries.append(("Elevation", "  " + " < ".join(
            f"{e['level']} ({e.get('build', '')})" for e in elev)))

    out, used, cut = ["## Pack rules (design-system.json → prose; cite a rule by name)"], 0, 0
    order = ["Character", "Named rules", "Do / don't", "Known gaps", "Elevation"]
    kept = []
    for sec, line in entries:
        cost = len(line) + 1 + (len(sec) + 4)
        if not full and used + cost > budget:
            cut += 1
            continue
        used += cost
        kept.append((sec, line))
    for sec in order:
        rows = [l for s, l in kept if s == sec]
        if rows:
            out.append(f"{sec}:")
            out += rows
    if cut:
        out.append(f"  (+{cut} more — `pack_brief.py --prose` prints the whole layer)")
    return out


def diagram_lines(ds):
    """The pack's diagram vocabulary as brief lines, or [] when it declares no `diagram` block."""
    d = ds.get("diagram")
    if not isinstance(d, dict) or not d:
        return []
    tokens = ds.tokens()
    roles = ds.get("roles", {}) or {}

    def show(role):
        tok = roles.get(role) if isinstance(roles.get(role), str) else None
        hexv = tokens.get(tok) if tok else None
        return f"{role}" + (f" = {hexv}" if hexv else "")

    role = d.get("decisionRole", "accent")
    tint = d.get("decisionTintRole")
    meaning = (d.get("decisionMeaning") or "").strip()
    out = ["## Diagram vocabulary (design-system.json → diagram)",
           f"  decision colour: {show(role)}" + (f" · tint {show(tint)}" if tint else ""),
           f"  it means: {meaning}" if meaning else
           "  it means: (not declared by this pack — the deck's own legend says; it must mean "
           "that one thing on every slide)",
           f"  connectors: {d.get('connectorRole', 'primary')} · exception paths dashed "
           f"{d.get('exceptionRole', 'muted')} · ≤ {d.get('maxPanelStyles', 3)} panel styles"]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--design-system", default=None, help="Override the pack (beats --deck-dir)")
    ap.add_argument("--deck-dir", default=None,
                    help="Deck folder: its deck-state.json 'design_system' selects the pack "
                         "(same resolution as ds_config.py --deck-dir)")
    ap.add_argument("--no-templates", action="store_true",
                    help="Omit the ## Templates index (designer / auditor boot — only the planner needs it)")
    ap.add_argument("--prose", action="store_true",
                    help="Print only the pack's prose layer, in full (design-crit)")
    args = ap.parse_args()

    ds = load(args.design_system, deck_dir=args.deck_dir)
    if args.prose:
        lines = prose_lines(ds, budget=None) or [
            "## Pack rules", "  (not declared by this pack — no named rules to cite)"]
        dl = diagram_lines(ds)
        print("\n".join(lines + ([""] + dl if dl else [])))
        return
    skill_path = os.path.join(ds.root, "SKILL.md")
    skill_text = open(skill_path, encoding="utf-8").read() if os.path.isfile(skill_path) else None

    lines = []
    lines.append(f"# {ds.name} — pack brief  (id={ds.id}, prefix={ds.token_prefix})")
    lines.append(f"root: {ds.root}")
    lines.append(f"canvas: {ds.canvas[0]}x{ds.canvas[1]}")
    lines.append("")

    # Palette roles (engine-facing roles -> resolved hex, not raw token dumps)
    roles = ds.get("roles", {}) or {}
    tokens = ds.tokens()
    lines.append("## Palette roles")
    if roles:
        for role, tok in roles.items():
            if role.startswith("$"):  # manifest comment keys, not real roles
                continue
            if isinstance(tok, list):
                hexes = ds.palette(role)
                lines.append(f"  {role}: [{', '.join(hexes)}]")
            elif isinstance(tok, str):
                lines.append(f"  {role}: {tok} = {tokens.get(tok, '?')}")
    else:
        lines.append("  (not declared)")
    lines.append("")

    # Type scale + floors + weights
    lines.append("## Type scale")
    scale = ds.type_scale()
    min_px = ds.get("typography.minFontSizePx", 14)
    weights = ds.get("typography.allowedWeights", []) or []
    lines.append(f"  floor: {min_px}px  |  allowed weights: {', '.join(str(w) for w in weights)}")
    for name, step in sorted(scale.items(), key=lambda kv: -float(re.sub(r"[^\d.]", "", kv[1].get("size", "0")) or 0)):
        lines.append(f"  {ds.token_prefix}-{name}: {step.get('size')} "
                     f"(w{step.get('fontWeight', '?')}, lh{step.get('lineHeight', '?')})")
    lines.append("")

    # Footer
    lines.append("## Footer")
    lines.append(f"  required text: {ds.get('footer.requiredText') or '(not declared)'}")
    lines.append(f"  label: {ds.get('footer.label') or '(not declared)'}")
    lines.append("")

    # Eyebrow
    eyebrow = extract_line(skill_text, "eyebrow:") or extract_line(skill_text, "- eyebrow")
    lines.append("## Eyebrow")
    lines.append(f"  {eyebrow or '(not declared by this pack SKILL.md)'}")
    lines.append("")

    # Logo
    logo = extract_section(skill_text, "Logo", max_lines=6)
    lines.append("## Logo")
    lines.append(logo or "  (not declared by this pack SKILL.md)")
    lines.append("")

    # Gradient rule
    lines.append("## Gradients")
    canonical = ds.get("gradients.canonical", []) or []
    if canonical:
        lines.append(f"  canonical ({len(canonical)}): " + " | ".join(canonical[:4])
                     + (" ..." if len(canonical) > 4 else ""))
    brand_note = extract_section(skill_text, "The brand gradient", max_lines=4)
    if brand_note:
        lines.append(brand_note)
    if not canonical and not brand_note:
        lines.append("  (not declared)")
    lines.append("")

    pl = prose_lines(ds)
    if pl:
        lines += pl + [""]
    dl = diagram_lines(ds)
    if dl:
        lines += dl + [""]

    # Template index — every template on disk, grouped as base + its variants, with the
    # one-line description from the pack's SKILL.md table when there is one, and the
    # structural role (breather / cover / closing) from design-system.json templateRoles.
    # The old form printed the SKILL.md table verbatim: 43 rows for 63 files, so the 20
    # -focal/-asymmetric/-compact/-enhanced/-featured variants were invisible to the
    # planner unless it remembered pack_inventory's bare names, and nothing said which
    # templates were breathers — so one breather template took 7 of 9 breather slots.
    if args.no_templates:
        out = "\n".join(lines).rstrip()
        print(out)
        print(f"\n# ({len(out)} bytes, templates omitted)", file=sys.stderr)
        return

    roles = ds.get("templateRoles", {}) or {}
    role_of = {}
    for role, stems in roles.items():
        if role.startswith("$") or not isinstance(stems, list):
            continue
        for s in stems:
            role_of.setdefault(s, role)
    desc = {}
    tmpl_table = extract_section(skill_text, "Template library", max_lines=200)
    if tmpl_table:
        for line in tmpl_table.splitlines():
            m = re.search(r"templates/([\w.-]+)\.html`?\s*\|\s*(.+?)\s*\|?\s*$", line)
            if m:
                desc[m.group(1)] = re.sub(r"\s*\(variants?:[^)]*\)", "", m.group(2)).strip()
    stems = sorted(os.path.splitext(os.path.basename(p))[0]
                   for p in glob.glob(os.path.join(ds.templates_dir, "*.html")))
    VARIANT_RE = re.compile(r"^(.*?)-(focal|asymmetric|compact|enhanced|featured|minimal)$")
    bases, variants = [], {}
    for s in stems:
        m = VARIANT_RE.match(s)
        base = None
        if m:
            if m.group(1) in stems:
                base = m.group(1)
            else:
                # e.g. 24-task-delegation-asymmetric → base 24-task-delegation-matrix
                # (same numeric prefix, no suffix of its own)
                prefix = m.group(1).split("-")[0]
                cands = [t for t in stems if t.startswith(prefix + "-") and not VARIANT_RE.match(t)]
                base = cands[0] if len(cands) == 1 else None
        if base:
            variants.setdefault(base, []).append("-" + m.group(2))
        else:
            bases.append(s)
    lines.append(f"## Templates ({len(stems)} files; base + variants; [role] from templateRoles)")
    for b in bases:
        tag = f" [{role_of[b]}]" if b in role_of else ""
        d = desc.get(b, "")
        v = ("  · variants: " + ", ".join(variants[b])) if b in variants else ""
        lines.append(f"  {b}{tag}" + (f" — {d}" if d else "") + v)
    declared_breathers = roles.get("breather") if isinstance(roles.get("breather"), list) else None
    if declared_breathers:
        lines.append(f"  breathers (rotate; on a high-variance deck two breathers use two different "
                     f"templates): {', '.join(declared_breathers)}")
    else:
        lines.append("  breathers: not declared by this pack (plan_check.py falls back to a filename guess; "
                     "record the deck's own in deck-state.json `breathers`)")

    out = "\n".join(lines)
    print(out)
    print(f"\n# ({len(out)} bytes)", file=sys.stderr)


if __name__ == "__main__":
    main()
