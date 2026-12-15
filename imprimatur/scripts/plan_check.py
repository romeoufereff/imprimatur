#!/usr/bin/env python3
"""
Design-plan checker (WP4) — mechanically checks a locked `design-decisions.md`
`## Slides` table against the VARIANCE dial's thresholds
(`skills/imprimatur/references/taste-dials.md`), BEFORE any designer is
spawned. Turns "does the plan avoid a wall of cards" from a model tallying
templates by eye into a script that either PASSes or names the exact
violation — and, run again after the deck is assembled, gives design-crit's
deck-level pass the same tally instead of asking the model to recount.

Reads (never writes):
  - `<deck-dir>/design-decisions.md`'s `## Slides` table:
    `| # | File | Template | Visual | Focal | Status |`
  - `<deck-dir>/deck-state.json`'s `dials.variance` (low|medium|high), unless
    `--variance` overrides it; when the state has none, the `Variance:` line of
    `deck-brief.md`, then medium. The run prints where the value came from, and warns when
    the state and the brief disagree.

VARIANCE thresholds (taste-dials.md):
    | Setting | Max same template | Adjacent repeats? | Breather cadence | Min visual (deck >= 8) |
    | low     | <= 3x  | allowed        | >=1 per 5 dense slides | >= 1 |
    | medium  | <= 2x  | allowed        | >=1 per 4 dense slides | >= 2 |
    | high    | <= 2x  | NOT allowed    | >=1 per 3 dense slides | >= 3, incl. >= 1 bespoke |

A "breather" slide is a chapter-break / big-idea / pull-quote / cover-shaped
template — the engine has no brand-specific notion of this, so it is
identified either from the pack's own `templateRoles.breather` list in
design-system.json (if the pack declares one) or, failing that, a filename-
keyword heuristic (divider, big-idea, big-stat, quote, closing, cover) — imperfect,
but the pack is free to declare the real list. For a pack that declares none, the deck
records its own list in `deck-state.json` → `breathers` (template stems), which this script
and `imprimatur check plan` both read, so the gate and a hand run judge the same plan.
`--breather stem1,stem2,...` overrides all of them for one run.

Surface rhythm: when the pack declares `surfaceRhythm` (each template's measured surface
mode and `maxRun`, the longest run of one mode — design-system-forge/surface_map.py), a run
of slides on one mode longer than the pack allows is a violation too. No block, no check.

One of these rules can be waived by the owner, because a storyline fixed in advance may leave
no room for a breather: breather cadence, as `plan.cadence` in the deck's `waivers.json`
(slide "deck", target the violation's count and first slide, a reason of at least 20
characters). One waiver covers one run.

The deck idea (phase-1-intake.md § The deck idea): `deck-brief.md` must carry a `Deck idea:`
line, the `Anchor:` it depends on (the specific fact about this audience, client or
situation) and a `Swap test:` that the idea BREAKS with another company's name on it. A
missing or placeholder line, or a swap test the idea survives (then it is a style, not an
idea), is a plan violation like any other. A deck folder with no deck-brief.md skips this.

Usage:
    plan_check.py --deck-dir D [--variance low|medium|high] [--breather stem1,stem2]

Exit 0 = PASS; 1 = at least one violation (printed).
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ds_config import load  # noqa: E402
import waivers  # noqa: E402

THRESHOLDS = {
    "low":    {"max_repeat": 3, "adjacent_ok": True,  "cadence": 5, "min_visual": 1, "min_bespoke": 0},
    "medium": {"max_repeat": 2, "adjacent_ok": True,  "cadence": 4, "min_visual": 2, "min_bespoke": 0},
    "high":   {"max_repeat": 2, "adjacent_ok": False, "cadence": 3, "min_visual": 3, "min_bespoke": 1},
}

# big-stat: phase-2-3 names it a breather (one figure, one caption), and the plan check
# could not see one (2026-12-14: a minimalist deck failed the cadence on 14-big-stat).
BREATHER_KEYWORDS = ("divider", "big-idea", "big-stat", "quote", "closing", "cover")

ROW_RE = re.compile(
    r"^\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*([^|]+?)\s*\|\s*$"
)


def parse_slides_table(design_decisions_path):
    """Returns a list of {n, file, template, visual, focal, status} dicts, in
    the order they appear in the table (NOT necessarily slide-number order —
    that's the plan's business, not this parser's)."""
    if not os.path.isfile(design_decisions_path):
        sys.exit(f"error: no design-decisions.md at {design_decisions_path}")
    text = open(design_decisions_path, encoding="utf-8").read()
    m = re.search(r"^## Slides\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        sys.exit("error: no '## Slides' section found in design-decisions.md")
    rows = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line.replace("|", "").strip()) <= {"-"}:
            continue
        rm = ROW_RE.match(line)
        if not rm:
            continue
        n, file_, template, visual, focal, status = rm.groups()
        if n.strip() == "#":
            continue  # header row
        rows.append({
            "n": int(n), "file": file_, "template": template,
            "visual": visual.lower(), "focal": focal, "status": status,
        })
    return rows


BRIEF_VARIANCE_RE = re.compile(r"^[\s>*_-]*(?:\*\*|__)?Variance:?(?:\*\*|__)?:?\s*(low|medium|high)\b", re.I | re.M)


def _state_variance(deck_dir):
    path = os.path.join(deck_dir, "deck-state.json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                v = ((json.load(f).get("dials") or {}).get("variance") or "").lower()
            if v in THRESHOLDS:
                return v
        except Exception:
            pass
    return None


def _brief_variance(deck_dir):
    path = os.path.join(deck_dir, "deck-brief.md")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                m = BRIEF_VARIANCE_RE.search(f.read())
            if m:
                return m.group(1).lower()
        except OSError:
            pass
    return None


def variance_source(deck_dir, override):
    """(value, source, warning): the --variance flag, else deck-state.json dials.variance,
    else the Variance: line of deck-brief.md (intake writes the dials there), else medium.
    The warning is set when state and brief name different values (the state wins)."""
    if override:
        return override, "--variance", None
    st, br = _state_variance(deck_dir), _brief_variance(deck_dir)
    warn = None
    if st and br and st != br:
        warn = (f"deck-state.json says variance {st}, deck-brief.md says {br}; using {st} "
                "(the state). Make them agree: record the dials the user confirmed in deck-state.json")
    if st:
        return st, "deck-state.json", warn
    if br:
        return br, "deck-brief.md", None
    return "medium", "default (no dial recorded in deck-state.json or deck-brief.md)", None  # taste-dials.md's own framing


def load_variance(deck_dir, override):
    return variance_source(deck_dir, override)[0]


def state_breathers(deck_dir):
    """deck-state.json → `breathers`: the stems the deck treats as breathers when its pack
    declares none (phase-4-design § 4a step 4). None when absent or not a list of names."""
    path = os.path.join(deck_dir or "", "deck-state.json")
    if not deck_dir or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            v = (json.load(f) or {}).get("breathers")
    except (OSError, ValueError):
        return None
    if isinstance(v, str):
        v = [x for x in v.split(",")]
    if isinstance(v, list):
        v = [str(x).strip() for x in v if str(x).strip()]
        return v or None
    return None


def breather_source(ds, override, deck_dir=None):
    """(breather stems, where they came from): --breather, else the pack's
    templateRoles.breather, else the deck's own list (deck-state.json `breathers`, for a pack
    that declares none), else the filename keywords."""
    if override:
        return set(override), "--breather"
    declared = ds.get("templateRoles.breather")
    if isinstance(declared, list) and declared:
        return set(declared), "the pack's templateRoles.breather"
    own = state_breathers(deck_dir)
    if own:
        return set(own), "deck-state.json breathers"
    # Heuristic fallback — a pack that cares about precision should declare
    # templateRoles.breather in design-system.json instead of relying on this.
    templates = [os.path.splitext(os.path.basename(p))[0]
                for p in __import__("glob").glob(os.path.join(ds.templates_dir, "*.html"))]
    return ({t for t in templates if any(k in t.lower() for k in BREATHER_KEYWORDS)},
            "template names (" + ", ".join(BREATHER_KEYWORDS) + ")")


def breather_set(ds, override, deck_dir=None):
    return breather_source(ds, override, deck_dir)[0]


def cadence_violations(rows, thresholds, breathers):
    """No run of more than `cadence` consecutive non-breather ("dense") slides without one
    breather in between. One violation per run that is too long, so an owner's waiver
    (`plan.cadence`) answers for one run and never for another."""
    runs, run = [], []
    for r in sorted(rows, key=lambda r: r["n"]) + [None]:
        if r and r["template"] not in breathers:
            run.append(r["n"])
            continue
        if len(run) > thresholds["cadence"]:
            runs.append(run)
        run = []
    return [f'{len(run)} consecutive non-breather slides starting at slide '
            f'{run[0]:02d} — breather cadence for this VARIANCE setting is '
            f'>= 1 per {thresholds["cadence"]} dense slides' for run in runs]


def check(rows, thresholds, breathers):
    violations = []
    ordered = sorted(rows, key=lambda r: r["n"])
    n_slides = len(ordered)

    # 1. Max same-template repeat count
    counts = {}
    for r in ordered:
        counts[r["template"]] = counts.get(r["template"], 0) + 1
    for tmpl, c in counts.items():
        if c > thresholds["max_repeat"]:
            violations.append(
                f'template "{tmpl}" used {c}x — exceeds the max-repeat threshold '
                f'({thresholds["max_repeat"]}x) for this VARIANCE setting')

    # 2. Adjacent-repeat rule (high only)
    if not thresholds["adjacent_ok"]:
        for a, b in zip(ordered, ordered[1:]):
            if a["template"] == b["template"]:
                violations.append(
                    f'slides {a["n"]:02d} and {b["n"]:02d} both use template '
                    f'"{a["template"]}" — adjacent repeats are not allowed at this '
                    f'VARIANCE setting (high)')

    # 3. Min visual slides (only enforced for decks of 8+)
    if n_slides >= 8:
        visual_rows = [r for r in ordered if r["visual"] not in ("none", "")]
        bespoke_rows = [r for r in visual_rows if r["visual"] == "bespoke"]
        if len(visual_rows) < thresholds["min_visual"]:
            violations.append(
                f'only {len(visual_rows)} slide(s) carry a real visual (chart/pipeline/'
                f'bespoke) — needs >= {thresholds["min_visual"]} for a {n_slides}-slide deck '
                f'at this VARIANCE setting')
        if thresholds["min_bespoke"] and len(bespoke_rows) < thresholds["min_bespoke"]:
            violations.append(
                f'only {len(bespoke_rows)} bespoke-SVG slide(s) — needs >= '
                f'{thresholds["min_bespoke"]} at this VARIANCE setting (high)')

    # 4. Breather cadence
    violations += cadence_violations(ordered, thresholds, breathers)

    return violations


def surface_violations(rows, ds):
    """Surface rhythm: a pack that declares `surfaceRhythm` (each template's measured mode
    — light / tint / dark / accent — and `maxRun`, the longest run of one mode) gets plans
    checked for it here, before a slide exists. A slide whose template the map does not
    know (bespoke) breaks a run rather than extending it. No block, no check."""
    sr = ds.get("surfaceRhythm")
    if not isinstance(sr, dict):
        return []
    tmap, max_run = sr.get("templates") or {}, sr.get("maxRun") or {}
    out, run_mode, run = [], None, []
    for r in sorted(rows, key=lambda r: r["n"]) + [None]:
        mode = tmap.get(r["template"]) if r else None
        if mode and mode == run_mode:
            run.append(r["n"])
            continue
        limit = max_run.get(run_mode) if run_mode else None
        if isinstance(limit, int) and len(run) > limit:
            out.append(f'{len(run)} consecutive {run_mode} slides ({run[0]:02d}-{run[-1]:02d}) — '
                       f'the pack allows at most {limit} in a row (surfaceRhythm.maxRun.{run_mode})')
        run_mode, run = mode, ([r["n"]] if (r and mode) else [])
    return out


IDEA_FIELDS = ("Deck idea", "Anchor", "Swap test")


def idea_lines(brief_text):
    """{field: value or None} for the three deck-idea lines of deck-brief.md."""
    out = {}
    for field in IDEA_FIELDS:
        m = re.search(rf"^\s*[-*]?\s*\**{field}:\**\s*(.*)$", brief_text, re.M | re.I)
        val = m.group(1).strip() if m else None
        if val is not None and (not val or val.startswith("<") or val.upper().startswith("TBD")):
            val = None
        out[field] = val
    return out


def check_idea(deck_dir):
    """Violations for the deck idea / anchor / swap test in deck-brief.md ([] when absent)."""
    path = os.path.join(deck_dir, "deck-brief.md")
    if not os.path.isfile(path):
        return []
    lines = idea_lines(open(path, encoding="utf-8").read())
    out = [f"deck-brief.md has no {f}: line (or only the template placeholder) — intake owes "
           f"the deck idea, its anchor and the swap test before any slide is designed"
           for f, v in lines.items() if v is None]
    swap = lines.get("Swap test")
    if swap and not re.match(r"^breaks\b", swap, re.I):
        out.append(f'deck-brief.md Swap test: "{swap[:60]}" — the idea survives another company\'s '
                   f"name, so it is a style, not an idea: rebuild it on the Anchor: until the swap "
                   f'test reads "breaks — <why>"')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--variance", choices=sorted(THRESHOLDS), default=None,
                    help="Override deck-state.json's dials.variance")
    ap.add_argument("--breather", default=None,
                    help="Comma-separated template stems to treat as breathers, "
                        "overriding the pack manifest / filename heuristic")
    args = ap.parse_args()

    deck_dir = os.path.abspath(args.deck_dir)
    if not os.path.isdir(deck_dir):
        sys.exit(f"error: no such deck dir: {deck_dir}")

    ds = load()
    rows = parse_slides_table(os.path.join(deck_dir, "design-decisions.md"))
    if not rows:
        sys.exit("error: '## Slides' table has no data rows to check")

    variance, source, vwarn = variance_source(deck_dir, args.variance)
    breathers, bsource = breather_source(ds, [b.strip() for b in args.breather.split(",") if b.strip()]
                                         if args.breather else None, deck_dir)
    thresholds = THRESHOLDS[variance]

    # A storyline fixed in advance can leave no room for a breather: the owner may waive that
    # one rule on record (waivers.json, check "plan.cadence"). No other plan rule has a waiver.
    cadence = cadence_violations(rows, thresholds, breathers)
    findings = [{"check": "plan.cadence", "slide": "deck", "severity": "FAIL", "text": v, "gating": True}
                for v in cadence]
    report = waivers.apply(deck_dir, ds, findings, family="plan")
    waived = {f["text"] for f in findings if f.get("waived")}
    violations = ([v for v in check(rows, thresholds, breathers) if v not in waived]
                  + surface_violations(rows, ds) + check_idea(deck_dir))
    if report.get("error"):
        violations.append(f"waivers.json: {report['error']}")
    if report.get("over_cap"):
        violations.append(f"too many waivers ({report['count']} > {report['max']}) — fix instead")

    if vwarn:
        print(f"  WARN  {vwarn}")
    print(f"VARIANCE={variance} (from {source})  slides={len(rows)}  "
          f"breather templates considered: {', '.join(sorted(breathers)) or '(none found)'} (from {bsource})")
    if violations:
        for v in violations:
            print(f"  FAIL  {v}")
        for line in waivers.format_report(dict(report, over_cap=False, error=None)):
            print(line)
        if any(v in cadence for v in violations):
            print("  If the storyline is fixed and cannot take a breather, the owner can waive this rule:\n"
                  '  waivers.json: {"check": "plan.cadence", "slide": "deck", "target": "<the FAIL line, from its '
                  'count to its slide>", "reason": "…", "by": "owner"}')
        print(f"\n{len(violations)} plan violation(s). Fix the plan (swap a template variant, "
              f"re-insert a breather) and re-run before spawning designers.")
        sys.exit(1)
    for line in waivers.format_report(report):
        print(line)
    print("PASS")


if __name__ == "__main__":
    main()
