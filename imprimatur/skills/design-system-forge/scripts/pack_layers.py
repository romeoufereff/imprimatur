#!/usr/bin/env python3
"""
pack_layers.py — contract checks for the pack's optional layers, shared by verify_pack.py
(does the layer meet the contract?) and audit_pack.py (does it still agree with the rest of
the pack?). Standalone like the rest of the forge: reads a manifest dict and nothing else.

Layers (all optional; a pack without them validates exactly as before):

  prose          character, named rules, do's and don'ts, known gaps, elevation ladder —
                 the WHY behind the tokens, read by designers (pack_brief.py) and cited by
                 design-crit. Named rules point at what enforces them (`enforcedBy`).
  surfaceRhythm  each template's surface mode (light / tint / dark / accent) and the longest
                 run of one mode a deck plan may hold; plan_check.py reads it.
  evidence       one tag per token and type step: confirmed / observed / inferred
                 (emit_pack.py writes it from the probe evidence; never hand-upgraded).

Each check returns (problems, warnings) lists of strings.
"""
import re

TAGS = ("confirmed", "observed", "inferred")
TAG_RANK = {t: i for i, t in enumerate(reversed(TAGS))}  # inferred 0 < observed 1 < confirmed 2
SURFACE_MODES = ("light", "tint", "dark", "accent")
# enforcedBy entries that name something outside the manifest: an engine check by script
# name, or design-crit's judgement. Everything else must resolve as a manifest path.
FREE_PREFIXES = ("check:", "judgement", "judgment", "design-crit")


def _get(m, dotted):
    cur = m
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None, False
    return cur, True


def check_prose(m):
    problems, warnings = [], []
    prose = m.get("prose")
    if prose is None:
        return problems, warnings
    if not isinstance(prose, dict):
        return ["prose must be an object (character, namedRules, dos, knownGaps, elevation)"], warnings
    rules = m.get("rules") or {}

    if not str(prose.get("character") or "").strip():
        warnings.append("prose.character is empty — designers get rules without the reason they exist")

    named = prose.get("namedRules") or []
    if not isinstance(named, list):
        problems.append("prose.namedRules must be a list")
        named = []
    if named and not 3 <= len(named) <= 6:
        warnings.append(f"prose.namedRules has {len(named)} rule(s); three to six stay citable")
    seen = set()
    for i, r in enumerate(named):
        if not isinstance(r, dict) or not r.get("name") or not r.get("rule"):
            problems.append(f"prose.namedRules[{i}] needs a name and a rule")
            continue
        key = r["name"].strip().lower()
        if key in seen:
            problems.append(f"prose.namedRules: two rules are named {r['name']!r} — a critic "
                            f"citing it would be ambiguous")
        seen.add(key)
        if not r.get("why"):
            warnings.append(f"named rule {r['name']!r} has no `why`")
        if r.get("tag") is not None and r["tag"] not in TAGS:
            problems.append(f"named rule {r['name']!r}: tag {r['tag']!r} is not one of {TAGS}")
        enf = r.get("enforcedBy") or []
        enf = [enf] if isinstance(enf, str) else enf
        for ref in enf:
            ref = str(ref).strip()
            if not ref or ref.lower().startswith(FREE_PREFIXES):
                continue
            if ref.startswith("rules."):
                name = ref.split(".", 1)[1]
                if name not in rules:
                    problems.append(f"named rule {r['name']!r} cites {ref}, which the pack does not declare")
                elif not rules[name]:
                    warnings.append(f"named rule {r['name']!r} cites {ref}, which this pack turns OFF — "
                                    f"nothing mechanical enforces it")
                continue
            _, ok = _get(m, ref)
            if not ok:
                problems.append(f"named rule {r['name']!r} cites {ref}, which does not resolve in "
                                f"design-system.json")

    for i, d in enumerate(prose.get("dos") or []):
        if not isinstance(d, dict) or not d.get("do") or not d.get("dont"):
            problems.append(f"prose.dos[{i}] must pair a `do` with a `dont`")
        elif not d.get("why"):
            warnings.append(f"prose.dos[{i}] has no `why`")

    gaps = prose.get("knownGaps")
    if gaps is not None and not (isinstance(gaps, list) and all(isinstance(g, str) for g in gaps)):
        problems.append("prose.knownGaps must be a list of strings")

    shadows_banned = bool(rules.get("banStructuralShadows"))
    for i, e in enumerate(prose.get("elevation") or []):
        if not isinstance(e, dict) or not e.get("level") or not e.get("build"):
            problems.append(f"prose.elevation[{i}] needs a level and a build")
            continue
        build = str(e["build"]).lower()
        if shadows_banned and re.search(r"(?<!no )(box-)?shadow", build):
            problems.append(f"prose.elevation level {e['level']!r} is built with a shadow, but "
                            f"rules.banStructuralShadows is on — the ladder must climb by border, "
                            f"fill and tone")
    return problems, warnings


def check_surface_rhythm(m, template_stems=None):
    problems, warnings = [], []
    sr = m.get("surfaceRhythm")
    if sr is None:
        return problems, warnings
    if not isinstance(sr, dict):
        return ["surfaceRhythm must be an object (modes, maxRun, templates)"], warnings
    modes = sr.get("modes") or list(SURFACE_MODES)
    bad = [x for x in modes if x not in SURFACE_MODES]
    if bad:
        problems.append(f"surfaceRhythm.modes {bad} — modes are {SURFACE_MODES}")
    max_run = sr.get("maxRun") or {}
    if not isinstance(max_run, dict):
        problems.append("surfaceRhythm.maxRun must map a mode to the longest allowed run")
        max_run = {}
    for mode, n in max_run.items():
        if mode not in modes:
            problems.append(f"surfaceRhythm.maxRun names {mode!r}, which is not a declared mode")
        if not isinstance(n, int) or n < 1:
            problems.append(f"surfaceRhythm.maxRun.{mode} must be a positive integer")
    tmap = sr.get("templates") or {}
    for stem, mode in tmap.items():
        if mode not in modes:
            problems.append(f"surfaceRhythm.templates.{stem} = {mode!r}, not a declared mode")
    if template_stems is not None:
        stems = set(template_stems)
        missing = sorted(stems - set(tmap))
        stale = sorted(set(tmap) - stems)
        if missing:
            problems.append(f"surfaceRhythm.templates has no mode for {len(missing)} template(s): "
                            f"{', '.join(missing[:6])}" + (" …" if len(missing) > 6 else "")
                            + " — re-run surface_map.py --write")
        if stale:
            problems.append(f"surfaceRhythm.templates names {len(stale)} template(s) not on disk: "
                            f"{', '.join(stale[:6])}")
    return problems, warnings


def check_evidence(m, token_names=None, scale_names=None):
    """`evidence` = {"colors": {token: {tag, source}}, "typeScale": {step: {tag, source}},
    "counts": {confirmed, observed, inferred}}."""
    problems, warnings = [], []
    ev = m.get("evidence")
    if ev is None:
        return problems, warnings
    if not isinstance(ev, dict):
        return ["evidence must be an object (colors, typeScale, counts)"], warnings
    tally = {t: 0 for t in TAGS}
    for section in ("colors", "typeScale", "fonts", "roles"):
        for name, rec in (ev.get(section) or {}).items():
            tag = rec.get("tag") if isinstance(rec, dict) else rec
            if tag not in TAGS:
                problems.append(f"evidence.{section}.{name}: tag {tag!r} is not one of {TAGS}")
                continue
            if section in ("colors", "typeScale"):
                tally[tag] += 1
    counts = ev.get("counts")
    if isinstance(counts, dict) and {k: counts.get(k, 0) for k in TAGS} != tally:
        problems.append(f"evidence.counts {counts} disagrees with the tags themselves {tally}")
    if token_names is not None:
        untagged = sorted(set(token_names) - set(ev.get("colors") or {}))
        stale = sorted(set(ev.get("colors") or {}) - set(token_names))
        if untagged:
            warnings.append(f"evidence: {len(untagged)} colour token(s) carry no tag: "
                            f"{', '.join(untagged[:6])}")
        if stale:
            problems.append(f"evidence tags {len(stale)} colour token(s) the pack no longer has: "
                            f"{', '.join(stale[:6])}")
    if scale_names is not None:
        stale = sorted(set(ev.get("typeScale") or {}) - set(scale_names))
        if stale:
            problems.append(f"evidence tags type step(s) the pack no longer has: {', '.join(stale[:6])}")
    return problems, warnings


def prose_token_refs(m, prefix):
    """Token names (`<prefix>-<name>`) the prose layer mentions, for audit_pack's drift check."""
    prose = m.get("prose")
    if not isinstance(prose, dict) or not prefix:
        return set()
    import json
    text = json.dumps(prose)
    return set(re.findall(r"(?<!\w)" + re.escape(prefix) + r"-([a-z0-9][a-z0-9-]*)", text))
