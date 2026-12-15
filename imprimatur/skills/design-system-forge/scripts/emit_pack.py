#!/usr/bin/env python3
"""
emit_pack.py — write a design-system pack from probe evidence plus your decisions.

The probe records what a brand artefact contains; YOU decide what those observations mean
(which colour is `primary`, which sizes are real ramp steps). This script does the mechanical
half: it assembles those decisions into the pack layout a deck engine expects, fills the
skeleton in ../assets/skeleton/, and keeps the evidence alongside as PROVENANCE.md so anyone
can audit where a token came from.

It deliberately does NOT invent values. A decisions file missing a role produces a pack with
that role absent — visible and fixable — rather than a plausible default that nobody notices.

Usage:
    emit_pack.py --evidence evidence.json --decisions decisions.json --out <pack dir>

See ../references/pack-contract.md for the decisions.json schema and what every field feeds.
"""
import argparse
import json
import os
import re
import shutil
import sys

RULES_DEFAULT = {
    "requireSlideCanvas": True, "requireInlineTailwindConfig": True, "requireFooterText": True,
    "requireFontMarker": True, "requireCanonicalScaler": True, "requireDataTemplate": True,
    "enforceFontSizeFloor": True, "enforceTokenValues": True, "enforceGradientCanon": True,
    "enforcePaletteCensus": True, "banTailwindDefaultPalette": True, "banOffScaleFontWeights": True,
    "banOffBrandFontFamilies": True, "banEmoji": True, "banStructuralShadows": True,
    "banLeftAccentBars": True, "banElementCollisions": True, "checkFontUrlsResolve": False,
}


def die(msg):
    sys.exit(f"error: {msg}")


TAGS = ("confirmed", "observed", "inferred")
TAG_RANK = {"inferred": 0, "observed": 1, "confirmed": 2}


def _px(v):
    try:
        return float(str(v).replace("px", "").strip())
    except (TypeError, ValueError):
        return None


def evidence_tags(ev, dec, colors, authored):
    """One evidence tag per colour token and type step (see probe_brand.py § evidence tags).

    The tag comes from the evidence, not from the decisions: a token whose hex the probe saw
    takes that cluster's tag; one it never saw (a darkened muted, a chosen tint) is inferred.
    decisions.json may DOWNGRADE a tag (`"evidence": {"colors": {"muted": {"tag": "inferred",
    "source": "darkened to 4.6:1"}}}`) but an UPGRADE is refused unless the claim names the
    new evidence (`"newEvidence": "brand guidelines p.12 lists it"`) — a tag is never
    upgraded on say-so. Returns (block, warnings).
    """
    warnings = []
    kind = (ev.get("source") or {}).get("kind", "")
    by_hex = {c["hex"].upper(): c for c in ev.get("colors", [])}
    tag_c = {}
    for name, hexv in colors.items():
        c = by_hex.get(str(hexv).upper())
        if authored:
            tag_c[name] = {"tag": "inferred", "source": "authored design decision"}
        elif c:
            tag = c.get("tag") or ("confirmed" if c.get("snapped_to_theme") else "observed")
            tag_c[name] = {"tag": tag, "source": c.get("tag_source") or
                           ("declared theme colour" if tag == "confirmed" else f"seen in the {kind} source")}
        else:
            tag_c[name] = {"tag": "inferred", "source": "no probe observation — derived or chosen"}
    ramp = ev.get("type") or []
    tag_s = {}
    for name, st in (dec.get("typeScale") or {}).items():
        px = _px(st.get("size"))
        hit = next((s for s in ramp if px is not None and abs(float(s.get("px", -99)) - px) <= 0.6), None)
        if authored or not hit:
            tag_s[name] = {"tag": "inferred", "source": "authored design decision" if authored
                           else "no observed size within 0.6 px — chosen or scaled"}
        else:
            tag = hit.get("tag") or ("confirmed" if kind == "site" else "observed")
            tag_s[name] = {"tag": tag, "source": hit.get("tag_source") or f"{hit.get('count', '?')} run(s) "
                           f"on {hit.get('pages', '?')} page(s) of the {kind} source"}
    claims = dec.get("evidence") or {}
    for section, target in (("colors", tag_c), ("typeScale", tag_s)):
        for name, claim in (claims.get(section) or {}).items():
            if name not in target:
                warnings.append(f"evidence.{section}.{name}: no such {section} entry — claim ignored")
                continue
            claim = claim if isinstance(claim, dict) else {"tag": claim}
            want, have = claim.get("tag"), target[name]["tag"]
            if want not in TAGS:
                die(f"evidence.{section}.{name}: tag {want!r} is not one of {TAGS}")
            if TAG_RANK[want] > TAG_RANK[have]:
                if claim.get("newEvidence"):
                    target[name] = {"tag": want, "source": f"new evidence: {claim['newEvidence']}"}
                else:
                    warnings.append(f"evidence.{section}.{name}: refused upgrade {have} -> {want} "
                                    f"(name the new evidence in `newEvidence` to upgrade)")
            elif want != have or claim.get("source"):
                target[name] = {"tag": want, "source": claim.get("source") or f"downgraded from {have}"}
    counts = {t: 0 for t in TAGS}
    for rec in list(tag_c.values()) + list(tag_s.values()):
        counts[rec["tag"]] += 1
    return {"$comment": "Evidence tag per token and type step: confirmed = read from a declared "
                        "theme or a computed style; observed = seen in rendered output; inferred = "
                        "no direct observation. Written by emit_pack.py from the probe evidence; "
                        "never upgrade a tag by hand without new evidence.",
            "colors": tag_c, "typeScale": tag_s, "counts": counts}, warnings


def known_gaps(ev, dec, roles):
    """What the source did not declare, stated so designers do not invent around it.
    Derived from the evidence and the decisions, never from the brand's name."""
    gaps = []
    for m in ev.get("missing") or []:
        gaps.append(f"{m['item'][0].upper() + m['item'][1:]}: not in the source ({m.get('why', '')})"
                     .replace(" ()", ""))
    kind = (ev.get("source") or {}).get("kind")
    if kind == "pdf" and not ev.get("gradients"):
        gaps.append("Gradients: none readable from a PDF export; do not conclude the brand has none")
    if not dec.get("logo") and not any("logo" in g.lower() for g in gaps):
        gaps.append("Logo usage rules: not declared; never draw, trace or type a logo")
    if not roles.get("viz") and not any("chart" in g.lower() for g in gaps):
        gaps.append("Chart colours: no viz order declared")
    for role in ("primary", "ink", "body", "muted", "rule", "surface"):
        if role not in roles:
            gaps.append(f"Role `{role}`: unfilled")
    return gaps


DIVIDER_RE = re.compile(r"divider|section")


def motion_template_overrides(stems=None, template_roles=None):
    """templateOverrides keyed to THIS pack's templates: its covers (templateRoles.cover, else a
    stem naming a cover) open on a hard cut with a longer budget, its section dividers
    (a breather or any stem naming a divider / section) take a short one. Until 2026-12-14 the
    block named `01-cover` and `05-section-divider` whatever the pack had: a forged pack's
    divider is `02-section`, so the override never applied and the key named a template the
    pack does not have."""
    stems = sorted(set(stems or []))
    roles = template_roles if isinstance(template_roles, dict) else {}
    covers = [s for s in roles.get("cover") or [] if not stems or s in stems] \
        or [s for s in stems if "cover" in s.lower()]
    pool = [s for s in (roles.get("breather") or []) if not stems or s in stems] or stems
    dividers = [s for s in pool if DIVIDER_RE.search(s.lower()) and s not in covers]
    out = {s: {"budgetMs": 2200, "transition_in": "none"} for s in covers}
    out.update({s: {"budgetMs": 1200} for s in dividers})
    return out


def default_motion_block(prefix, scale_names, footer=None, stems=None, template_roles=None):
    """A calm, brand-neutral motion language bound to THIS pack's class names.

    Role selectors are built from the type-scale names the pack actually has (an `eyebrow`
    step becomes `.text-<prefix>-eyebrow`, metric/stat/display steps become kpi targets); the
    footer strip and any logo are never animated. templateOverrides name the pack's own cover
    and divider templates (`stems`, `template_roles`: motion_template_overrides). Values are
    engine defaults the pack may tune later by hand — timings in ms, GSAP ease names.
    """
    names = set(scale_names or [])
    def cls(n):
        return f".text-{prefix}-{n}"
    eyebrow = [cls(n) for n in names if re.search(r"eyebrow|kicker|overline", n)]
    eyebrow += [cls(n) + ".uppercase" for n in names if re.search(r"caption|label", n)]
    kpi = [cls(n) for n in names if re.search(r"metric|stat|number|numeral|hero|display", n)]
    return {
        "$comment": [
            "deck-motion (engine ≥ 1.5.0, contract 1.1): how this brand moves. Generated defaults —",
            "selectors from the pack's own type scale, calm timings. choreograph.py reads a finished",
            "slide, classifies regions with roleSelectors, and emits one paused GSAP timeline per slide;",
            "the runtime is a no-op under Playwright so PDF/PPTX/QA always see the static slide.",
            "Tune durations/easing/transition by hand; keep `never` covering logo, footer and decor.",
        ],
        "enabled": True,
        "entranceBudgetMs": 1600, "staggerCapMs": 500, "distancePx": 24,
        "durationMs": {"fast": 300, "base": 450, "slow": 700},
        "personality": "corporate", "easing": {"transition": "power2.inOut"},
        # lines-mask and wipe-down as the house pack has them (2026-12-14): without lines-mask a title
        # over 8 words fell back to words-mask, whose word spans break shaping and never match the
        # static slide (harness NEVER LANDS on the game-studio example deck)
        "allowedEffects": ["fade", "fade-up", "fade-left", "rise", "blur-in", "wipe-right", "wipe-up", "wipe-down", "words", "words-mask",
                           "lines-mask", "spring", "whip", "slam", "snap", "rise-rotate", "grow-y", "grow-x", "draw", "count-up",
                           "lift", "settle", "focus-pull"],
        "variety": "rotate",
        "transition": {"type": "crossfade", "durationMs": 450},
        "gsapUrl": "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js",
        "roleSelectors": {
            "eyebrow": eyebrow, "title": ["h1"], "subtitle": ["h1 + p", "h2"], "kpi": kpi,
            # a bar drawn as an HTML box counts too (2026-12-14: game-studio's 15-use-of-funds draws
            # its bars as divs, and the SVG-only selector never grew them)
            "bar": ["svg rect[data-chart-bar]", "[data-chart-bar]"],
            "arc": ["svg circle[stroke-dasharray]", "svg path[stroke-dasharray]"],
            "connector": ["svg path[marker-end]", "svg line[marker-end]"],
            "chartBlock": ["#chart", "[data-chart]"],
            "never": ["svg[role='img']", "[data-client-logo]", "[data-decor-bleed]", ".bottom-chrome", "#page-number"],
        },
        "roleEffects": {"eyebrow": ["fade", "wipe-right"], "title": ["words", "words-mask", "lines-mask", "blur-in", "wipe-right"],
                        "hero-title": ["slam", "words", "snap", "rise-rotate"],
                        "subtitle": ["fade", "blur-in", "fade-up"], "card": ["spring", "rise", "wipe-up", "fade-up"],
                        "svg-card": ["spring", "rise", "wipe-right"], "svg-text": ["fade", "blur-in", "whip"],
                        "list-item": ["whip", "fade-left", "wipe-right"], "row": ["whip", "wipe-right", "fade"],
                        "text": ["fade-left", "whip", "blur-in", "fade-up"], "kpi": "count-up", "bar": "grow-y",
                        "arc": "draw", "connector": "draw", "image": ["fade", "blur-in"],
                        "chartBlock": ["fade", "blur-in"], "emphasis": ["focus-pull", "lift", "settle"]},
        "idle": {"camera": {"enabled": False, "scale": 1.035, "durationMs": 7000},
                 "drift": {"enabled": True, "selectors": ["[data-decor-bleed]"], "px": 18, "rot": 1.5, "durationMs": 9000}},
        "templateOverrides": motion_template_overrides(stems, template_roles),
        "qa": {"maxMae": 0.0, "maxInlineBytes": 4096},
    }


def js_tailwind(prefix, colors, scale, gradients, stack, font_class, radii, tracking):
    def q(v):
        return json.dumps(v)

    lines = ["tailwind.config = {", "  theme: {", "    extend: {", "      colors: {"]
    for name, hexv in colors.items():
        lines.append(f"        '{prefix}-{name}': '{hexv}',")
    lines += ["      },", "", "      fontFamily: {",
              f"        {font_class.replace('font-', '')}: [{', '.join(q(s) for s in stack)}],",
              "      },", "", "      fontSize: {"]
    for name, st in scale.items():
        extra = []
        if st.get("lineHeight"):
            extra.append(f"lineHeight: '{st['lineHeight']}'")
        if st.get("fontWeight"):
            extra.append(f"fontWeight: '{st['fontWeight']}'")
        meta = "{ " + ", ".join(extra) + " }" if extra else "{}"
        lines.append(f"        '{prefix}-{name}': ['{st['size']}', {meta}],")
    lines += ["      },"]
    if gradients:
        lines += ["", "      backgroundImage: {"]
        for name, val in gradients.items():
            lines.append(f"        '{prefix}-{name}': '{val}',")
        lines += ["      },"]
    if tracking:
        lines += ["", "      letterSpacing: {"]
        for name, val in tracking.items():
            lines.append(f"        '{prefix}-{name}': '{val}',")
        lines += ["      },"]
    if radii:
        lines += ["", "      borderRadius: {"]
        for name, val in radii.items():
            lines.append(f"        '{prefix}-{name}': '{val}',")
        lines += ["      },"]
    lines += ["    },", "  },", "};"]
    return "\n".join(lines)


def fill(text, mapping):
    for k, v in mapping.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text




def write_pack_skill(out, dec, prefix, colors, roles, gradients, typo, built, manifest):
    """Write the pack's own SKILL.md.

    The engine's SKILL.md files tell the designer to consult the PACK for brand specifics —
    which tokens exist, what the gradient is, which templates are available. A pack without
    that document sends the designer looking for a file that is not there, so the forge
    generates it rather than leaving it to whoever remembers.

    It carries the brand half only. The craft half — layout, typography practice, SVG and
    chart rules — lives once in the engine's references/design-craft.md, because it does not
    change when the brand does.
    """
    p = dec["prefix_label"] if "prefix_label" in dec else prefix
    lines = [f"---", f"name: design-system", f"description: |",
             f"  {dec['name']} — the brand knowledge base for this pack. Token names and values,",
             f"  gradients, the type scale, and the template library. Read this whenever you need a",
             f"  concrete brand value; read the engine's references/design-craft.md for how to use it.",
             f"---", "",
             f"# {dec['name']} (knowledge base)", "",
             f"Generated by design-system-forge from this pack's manifest. Everything below is",
             f"derived from `design-system.json` and `tailwind.config.js`, so it cannot drift from",
             f"the tokens the validator enforces — regenerate the pack and this file follows.", "",
             "## Stack", "",
             f"- Canvas **{manifest['canvas']['width']}×{manifest['canvas']['height']}**, scaled to fit by the scaler in `slide-base.html`",
             f"- Tailwind Play CDN with an inline config (a snapshot of `tailwind.config.js`)",
             f"- Token prefix `{p}-` · font utility `{typo.get('fontUtilityClass','')}`",
             f"- Typeface: {typo.get('familyLabel') or 'system stack'}",
             "", "## Tokens", "",
             "| token | hex | role |", "|---|---|---|"]
    role_of = {}
    for r, t in roles.items():
        if isinstance(t, str):
            role_of.setdefault(t, []).append(r)
    for name, hexv in colors.items():
        lines.append(f"| `{p}-{name}` | `{hexv}` | {', '.join(role_of.get(name, [])) or '—'} |")

    viz = roles.get("viz")
    if isinstance(viz, list) and viz:
        lines += ["", f"Chart series order: {' → '.join(f'`{p}-{v}`' for v in viz)}. "
                      "Adjacent series must stay distinguishable; do not reorder casually."]

    lines += ["", "## Type scale", "", "| step | size | line-height | weight |", "|---|---|---|---|"]
    for name, s in (dec.get("typeScale") or {}).items():
        lines.append(f"| `text-{p}-{name}` | {s.get('size','')} | {s.get('lineHeight','—')} | {s.get('fontWeight','—')} |")
    lines += ["", f"Nothing below **{typo.get('minFontSizePx',14)}px**. Weights are limited to "
                  f"{', '.join(str(w) for w in typo.get('allowedWeights', []))} — anything else fails the audit."]

    if gradients:
        lines += ["", "## Gradients", ""]
        for name, val in gradients.items():
            lines.append(f"- `bg-{p}-{name}` — `{val}`")
        lines += ["", "These are the only sanctioned gradients; the validator rejects near-misses, so "
                      "copy them exactly rather than retyping the stops.",
                  "", "Small text does not go on a gradient. One foreground colour cannot clear 4.5:1 "
                      "against both the light and the dark end, so gradient slides use large text and "
                      "inverted chrome."]

    lines += ["", "## Template library", "",
              "Copy a template verbatim to start a slide — the `data-template` attribute is how the "
              "validator knows a slide came from the pack rather than from memory.", "",
              "| file | what it is for |", "|---|---|"]
    for t in built:
        lines.append(f"| `templates/{t['file']}` | {t['description']} |")
    lines += ["", "These are a floor, not a ceiling: they are generated from this pack's tokens so "
                  "they are correct and on-brand, not so they are the best possible slide. A brief "
                  "that deserves a bespoke layout should get one."]
    prose = manifest.get("prose") or {}
    if prose.get("character"):
        lines += ["", "## Character", "", prose["character"]]
    if prose.get("namedRules"):
        lines += ["", "## Named rules", "",
                  "Cite a rule by name; design-crit does (`pack_brief.py --prose`)."]
        for r in prose["namedRules"]:
            enf = r.get("enforcedBy") or []
            lines.append(f"- **{r['name']}** — {r.get('rule', '')} *Why:* {r.get('why', '—')}"
                         + (f" Enforced by: {', '.join(enf)}." if enf else "")
                         + (f" Evidence ({r.get('tag', 'inferred')}): {r['evidence']}." if r.get("evidence") else ""))
    if prose.get("dos"):
        lines += ["", "## Do's and don'ts", "", "| do | don't | why |", "|---|---|---|"]
        for d in prose["dos"]:
            lines.append(f"| {d.get('do', '')} | {d.get('dont', '')} | {d.get('why', '')} |")
    if prose.get("knownGaps"):
        lines += ["", "## Known gaps", "", "Not declared by the source. Do not invent around them; ask.", ""]
        lines += [f"- {g}" for g in prose["knownGaps"]]
    if prose.get("elevation"):
        lines += ["", "## Elevation", ""]
        lines += [f"- **{e['level']}** — {e.get('build', '')}" + (f" ({e['use']})" if e.get("use") else "")
                  for e in prose["elevation"]]
    lines += ["", "## Where the craft rules live", "",
              "Layout, typography practice, SVG and chart rules are brand-independent and live once "
              "in the engine, at `references/design-craft.md`. This file is only the brand half.", ""]
    with open(os.path.join(out, "SKILL.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="Assemble a design-system pack from evidence + decisions.")
    ap.add_argument("--evidence", default=None,
                    help="Probe output. Omit only with --authored.")
    ap.add_argument("--authored", action="store_true",
                    help="This pack was DESIGNED, not extracted from a brand artefact (a neutral "
                         "starter pack, or one typed from a written brand spec). Provenance then "
                         "records that honestly instead of implying evidence that does not exist.")
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--force", action="store_true", help="Overwrite an existing pack directory")
    args = ap.parse_args()

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skel = os.path.join(here, "assets", "skeleton")

    if args.evidence:
        with open(args.evidence, encoding="utf-8") as f:
            ev = json.load(f)
    elif args.authored:
        ev = {"source": {"path": "(authored — no source artefact)", "kind": "authored",
                         "observations": 0}, "theme": {}, "colors": [], "type": [],
              "dropped_as_noise": 0, "notes": ["Pack was authored, not extracted. Every value "
                                               "here is a design decision, so the usual question "
                                               "\'is this really the brand\'s?\' is answered by "
                                               "whoever wrote it, not by a source file."]}
    else:
        die("pass --evidence <probe output>, or --authored for a pack you are designing yourself")
    with open(args.decisions, encoding="utf-8") as f:
        dec = json.load(f)

    for req in ("id", "name", "tokens", "roles", "typography", "typeScale"):
        if req not in dec:
            die(f"decisions.json is missing '{req}' — see references/pack-contract.md")
    prefix = dec["tokens"].get("prefix") or dec["id"]
    colors = dec["tokens"].get("colors") or {}
    if not colors:
        die("decisions.json declares no colours; a pack without tokens cannot validate anything")

    roles = dec["roles"]
    for role in ("primary", "ink", "body", "muted", "rule", "surface"):
        if role not in roles:
            print(f"  warn: role '{role}' unfilled — engines asking for it will get nothing",
                  file=sys.stderr)
    unknown = [r for r, t in roles.items() if isinstance(t, str) and t not in colors]
    if unknown:
        die(f"roles point at tokens that do not exist: {unknown}")

    out = os.path.abspath(os.path.expanduser(args.out))
    if os.path.exists(out) and not args.force:
        die(f"{out} already exists — pass --force to overwrite, or extend the existing pack")
    os.makedirs(os.path.join(out, "templates"), exist_ok=True)

    typo = dec["typography"]
    stack = typo.get("stack") or [typo.get("familyLabel", "sans-serif"), "sans-serif"]
    font_class = typo.get("fontUtilityClass", f"font-{prefix}")
    gradients = dec.get("gradients") or {}
    cfg = js_tailwind(prefix, colors, dec["typeScale"], gradients, stack, font_class,
                      dec.get("radii") or {}, dec.get("tracking") or {})

    def cls(role, kind="text"):
        tok = roles.get(role)
        return f"{kind}-{prefix}-{tok}" if tok else ""

    brand_gradient = gradients.get("brand") or gradients.get(next(iter(gradients), ""), "") or \
        f"linear-gradient(60deg, {colors[roles['primary']]} 0%, {colors[roles['primary']]} 100%)"
    canvas = dec.get("canvas") or {"width": 1920, "height": 1080}
    footer = dec.get("footer") or {}
    mapping = {
        "PACK_NAME": dec["name"], "P": prefix, "TAILWIND_CONFIG": cfg,
        "CANVAS_W": canvas["width"], "CANVAS_H": canvas["height"],
        "FONT_STACK": ", ".join(f"'{s}'" if " " in s else s for s in stack),
        "FONT_CLASS": font_class, "BRAND_GRADIENT": brand_gradient,
        "MUTED_CLASS": cls("muted"), "INK_CLASS": cls("ink"), "BODY_CLASS": cls("body"),
        "FOOTER_LABEL": footer.get("label", ""),
        # The footer chrome is engine-owned, not slide content, but its text still has to
        # clear the pack's own floor — a pack with a floor above 16px (large-type systems
        # like a cinema-scale deck) would otherwise fail its own rule on every slide.
        "FOOTER_SIZE_PX": max(int(typo.get("minFontSizePx", 16)), 16),
    }

    base = fill(open(os.path.join(skel, "slide-base.html"), encoding="utf-8").read(), mapping)
    with open(os.path.join(out, "slide-base.html"), "w", encoding="utf-8") as f:
        f.write(base)

    # Baseline templates are DERIVED from the pack's own tokens rather than copied from a
    # skeleton, so a pack forged from a brand that supplied only colours still arrives able
    # to make a deck. See scripts/archetypes.py for why layout is arithmetic here.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import archetypes
    marker = "  <!-- ── BODY CONTENT GOES HERE ───────────────────────── -->"
    built = archetypes.build(prefix, roles, dec["typeScale"], canvas, gradients,
                             footer.get("label", ""), typo.get("minFontSizePx", 14))
    for t in built:
        page = base.replace(marker, t["body"])
        page = page.replace('data-template="base"', f'data-template="{t["template"]}"')
        if t["gradient"]:
            # Inline, not a utility class: slide-base paints #slide white through an ID
            # selector, which outranks any class, so a class-based gradient silently loses
            # and leaves pale text on white. Inline style outranks the ID rule.
            # The solid background-color is both a real fallback and what the contrast
            # checker can actually read — a gradient it cannot parse would otherwise be
            # scored against white and reported as illegible.
            solid = colors.get(roles.get("deep") or roles.get("primary"), "")
            paint = f"background-color:{solid};" if solid else ""
            paint += f'background-image:{gradients[t["gradient"]]};'
            page = page.replace('<div id="slide" data-template',
                                f'<div id="slide" style="{paint}" data-template')
            # Chrome has to invert with the background. slide-base sets the footer in the
            # muted role, which is chosen to sit on the light surface — measured at 1.08:1
            # over this gradient, i.e. invisible. A dark slide takes the on-dark colour
            # throughout, chrome included.
            muted_tok, on_dark_tok = roles.get("muted"), roles.get("surface")
            anchor = '<div id="slide"'
            if muted_tok and on_dark_tok and anchor in page:
                head, body_part = page.split(anchor, 1)
                # Only class USES get swapped. The inline tailwind.config in <head> defines
                # what the tokens mean; rewriting a colour there redefines the token and the
                # pack stops matching its own manifest.
                body_part = body_part.replace(f"-{prefix}-{muted_tok}", f"-{prefix}-{on_dark_tok}")
                page = head + anchor + body_part
        with open(os.path.join(out, "templates", t["file"]), "w", encoding="utf-8") as f:
            f.write(page)

    # The fixture must use hexes the pack does NOT own, or the census check has nothing to catch.
    owned = {v.upper() for v in colors.values()}
    off = [h for h in ("#D97757", "#F5F1E8", "#FF00AA", "#123456") if h not in owned]
    fixture = fill(open(os.path.join(skel, "off-brand-fixture.html"), encoding="utf-8").read(),
                   {"OFF_PALETTE_HEX": off[0], "OFF_PALETTE_HEX_2": off[1]})
    with open(os.path.join(out, "off-brand-fixture.html"), "w", encoding="utf-8") as f:
        f.write(fixture)

    with open(os.path.join(out, "tailwind.config.js"), "w", encoding="utf-8") as f:
        f.write(cfg + "\n")

    rules = dict(RULES_DEFAULT)
    rules.update(dec.get("rules") or {})
    manifest = {
        "$comment": [
            f"Generated by design-system-forge from {os.path.basename(ev['source']['path'])}.",
            "Every token here traces to an observation recorded in PROVENANCE.md. Values marked",
            "there as inferred (rather than declared by the source's theme) deserve a human look",
            "before this pack is trusted for client-facing work.",
        ],
        # The interface version between pack and engine. An engine refuses a MAJOR it does
        # not implement, so a pack that stops matching its engine says so at load instead of
        # half-working. Bump minor when the contract gains an optional field; bump major when
        # a required one changes shape or disappears.
        "contractVersion": dec.get("contractVersion", "1.1"),
        "id": dec["id"], "name": dec["name"], "version": dec.get("version", "1.0"),
        "canvas": canvas,
        # Only declare a directory the pack actually has. The engine discovers what a pack
        # provides through these keys, so declaring an empty or absent folder would send the
        # designer looking for files that are not there — the exact failure this indirection
        # exists to prevent. An absent key is a clear answer: "this pack ships none".
        "tokens": dict({"prefix": prefix, "configFile": "tailwind.config.js",
                        "baseFile": "slide-base.html", "templatesDir": "templates"},
                       **{k: v for k, v in (("snippetsDir", "snippets"), ("chartsDir", "charts"))
                          if os.path.isdir(os.path.join(out, v))}),
        "typography": {
            "minFontSizePx": typo.get("minFontSizePx", 14),
            "allowedWeights": typo.get("allowedWeights", [300, 400, 700]),
            "fontUtilityClass": font_class,
            "familyRequiredPattern": typo.get("familyRequiredPattern", typo.get("familyMarker", "")),
            "familyMarker": typo.get("familyMarker", ""),
            "familyLabel": typo.get("familyLabel", ""),
        },
        "footer": footer,
        "gradients": {
            "brandHexMarkers": dec.get("gradientMarkers", []),
            "canonical": [v.replace(" ", "") for v in gradients.values()],
        },
        "palette": {"censusExcludesInlineConfig": True,
                    "censusSources": ["tailwind.config.js", "slide-base.html", "templates/*.html"]},
        "roles": roles,
        "rules": rules,
        "collisionTolerancePx": dec.get("collisionTolerancePx", 4),
        "licensing": dec.get("licensing", {
            "assetsRedistributable": False,
            "note": "Client brand values and any font files in this pack are not covered by the "
                    "pipeline's licence. Confirm redistribution rights before sharing.",
        }),
    }
    # which template plays which structural role (pack-contract.md § templateRoles): the
    # decisions' own list, else the roles of the archetypes written above
    manifest["templateRoles"] = dec["templateRoles"] if isinstance(dec.get("templateRoles"), dict) \
        else archetypes.template_roles()
    for extra in ("svg", "pptx", "charts", "iconPolicy", "editor", "exemptions", "ruleNotes",
                  "copy", "textLayout", "waivers"):  # optional engine blocks, passed through as stated
        if extra in dec:
            manifest[extra] = dec[extra]
    # deck-motion (contract 1.1, optional): how this brand MOVES. The engine's choreograph.py
    # reads it only for decks that opted in at intake; without the block a pack simply cannot
    # animate. A brand with a stated motion language puts it in decisions.json ("motion");
    # otherwise a calm default is derived from the pack's own prefix and type-scale names, so a
    # new pack moves the moment a deck asks. `"motion": false` in decisions.json omits it.
    if dec.get("motion") is False:
        pass
    elif isinstance(dec.get("motion"), dict):
        manifest["motion"] = dec["motion"]
    else:
        manifest["motion"] = default_motion_block(prefix, list((dec.get("typeScale") or {}).keys()), footer,
                                                  stems=[t["template"] for t in built],
                                                  template_roles=manifest.get("templateRoles"))

    authored = ev["source"]["kind"] == "authored"
    # Prose layer (optional): the forge's drafted character / named rules / do's and don'ts,
    # passed through from decisions.json; every drafted rule of an extracted pack must say
    # what evidence it rests on. Known gaps are DERIVED here from what the source lacked, and
    # merged with any the forge wrote.
    prose = dict(dec.get("prose") or {})
    if not authored:
        for r in prose.get("namedRules") or []:
            r.setdefault("tag", "inferred")
            if r.get("tag") not in TAGS:
                die(f"prose rule {r.get('name')!r}: tag {r.get('tag')!r} is not one of {TAGS}")
            if not r.get("evidence"):
                print(f"  warn: drafted rule {r.get('name')!r} names no evidence — a rule must rest on "
                      f"what the source shows, never on the brand's name or reputation", file=sys.stderr)
        gaps = list(prose.get("knownGaps") or [])
        for g in known_gaps(ev, dec, roles):
            if g.split(":")[0].lower() not in " ".join(gaps).lower():
                gaps.append(g)
        if gaps:
            prose["knownGaps"] = gaps
    if prose:
        manifest["prose"] = prose
    if isinstance(dec.get("surfaceRhythm"), dict):
        manifest["surfaceRhythm"] = dec["surfaceRhythm"]
    tag_block, tag_warn = evidence_tags(ev, dec, colors, authored)
    for w in tag_warn:
        print(f"  warn: {w}", file=sys.stderr)
    manifest["evidence"] = tag_block
    with open(os.path.join(out, "design-system.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")

    write_pack_skill(out, dec, prefix, colors, roles, gradients, typo, built, manifest)

    lines = [f"# Provenance — {dec['name']}", ""]
    if authored:
        lines += ["**Authored, not extracted.** No brand artefact was probed; every token below "
                  "is a design decision made by whoever wrote this pack. Treat it as a starting "
                  "point to be replaced by a real brand, not as a record of one.", ""]
    else:
        lines += [f"Source: `{ev['source']['path']}` ({ev['source']['kind']}, "
                  f"{ev['source']['observations']} colour observations)", ""]
    tc = tag_block["counts"]
    lines += [f"**Evidence tags:** {tc['confirmed']} confirmed · {tc['observed']} observed · "
              f"{tc['inferred']} inferred (colour tokens and type steps). *confirmed* = read from a "
              "declared theme or a computed style (older provenance said \"declared\"); *observed* "
              "= seen in rendered output but declared nowhere (older provenance said \"inferred\"); "
              "*inferred* = no direct observation: derived, chosen, or claimed by a third party. "
              "A tag is never upgraded without new evidence.", ""]
    if (ev.get("source") or {}).get("thirdParty"):
        lines += ["The source is a **third-party description** (a DESIGN.md): every value in it is "
                  "someone's claim about the brand, unverified until a deck, PDF or the live site "
                  "confirms it.", ""]
    if authored:
        lines += ["| token | hex | tag |", "|---|---|---|"]
        for name, hexv in colors.items():
            lines.append(f"| `{prefix}-{name}` | {hexv} | inferred |")
    else:
        lines += ["| token | hex | tag | source | area weight | pages |", "|---|---|---|---|---|---|"]
    by_hex = {c["hex"].upper(): c for c in ev.get("colors", [])}
    for name, hexv in ({} if authored else colors).items():
        c = by_hex.get(hexv.upper())
        if c:
            src = tag_block["colors"][name]["source"]
            # Read the weight defensively: an evidence file written by an older probe uses
            # the previous field name, and provenance is not worth crashing a whole pack
            # over. Missing weight prints as unknown rather than taking the run down.
            w = c.get("area_weight", c.get("area_share"))
            w_txt = f"{w:.4f}" if isinstance(w, (int, float)) else "—"
            lines.append(f"| `{prefix}-{name}` | {hexv} | {tag_block['colors'][name]['tag']} | {src} | "
                         f"{w_txt} | {c.get('pages', '—')} |")
        else:
            rec = tag_block["colors"][name]
            label = (rec["source"] if rec["tag"] != "inferred"
                     else f"**no evidence — justify or drop** ({rec['source']})")
            lines.append(f"| `{prefix}-{name}` | {hexv} | {rec['tag']} | {label} | — | — |")
    lines += ["", "| type step | size | tag | source |", "|---|---|---|---|"]
    for name, st in (dec.get("typeScale") or {}).items():
        rec = tag_block["typeScale"].get(name, {})
        lines.append(f"| `{prefix}-{name}` | {st.get('size', '')} | {rec.get('tag', '—')} | {rec.get('source', '')} |")
    if (manifest.get("prose") or {}).get("namedRules"):
        lines += ["", "## Drafted rules and their evidence", "", "| rule | tag | evidence |", "|---|---|---|"]
        for r in manifest["prose"]["namedRules"]:
            lines.append(f"| {r['name']} | {r.get('tag', 'inferred')} | {r.get('evidence') or '**none named**'} |")
    if ev.get("missing"):
        lines += ["", "## Not in the source (flagged, never guessed)", ""]
        lines += [f"- **{m['item']}** — {m.get('why', '')}" for m in ev["missing"]]
    lines += ["", f"Dropped as noise during probing: {ev.get('dropped_as_noise', 0)} colour cluster(s).", ""]
    if ev.get("notes"):
        lines += ["## Probe notes", ""] + [f"- {n}" for n in ev["notes"]] + [""]
    with open(os.path.join(out, "PROVENANCE.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    if args.evidence:
        shutil.copyfile(args.evidence, os.path.join(out, "evidence.json"))

    unevidenced = [] if authored else [n for n, h in colors.items() if h.upper() not in by_hex]
    print(f"wrote pack -> {out}")
    print(f"  SKILL.md, {len(built)} template(s), {len(colors)} token(s), {len(dec['typeScale'])} type step(s), "
          f"{len(gradients)} gradient(s), {sum(1 for v in rules.values() if v)} rule(s) on")
    if unevidenced:
        print(f"  warn: {len(unevidenced)} token(s) with no probe evidence: "
              f"{', '.join(unevidenced)}", file=sys.stderr)
    tc = tag_block["counts"]
    print(f"  evidence tags: {tc['confirmed']} confirmed, {tc['observed']} observed, {tc['inferred']} inferred"
          + (f"; {len(manifest['prose'].get('knownGaps') or [])} known gap(s) in prose"
             if manifest.get("prose") else ""))
    print("  next: surface_map.py --pack " + out + " --write, then verify_pack.py --pack " + out)


if __name__ == "__main__":
    main()
