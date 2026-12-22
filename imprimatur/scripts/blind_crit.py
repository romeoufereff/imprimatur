#!/usr/bin/env python3
"""
Blind critique support: the renders, the evidence gate, and the verdict rule.

design-crit judges with the brief, the plan and the outline in hand, so it can read an intent
into a slide that does not show it. The `blind-crit` agent gets PNGs only and writes, per
slide, what the slide says and what the eye lands on first; this script does everything around
that judgment that must not be left to an agent:

  render    every slide of the deck to <deck>/blind/r<N>/NN-slug.png (Chromium, frozen, the
            static end state), then the evidence gate on them
  evidence  the gate alone, on any folder of PNGs (a foreign deck's render_deck.py output)
  verdict   reads the critic's report, sets each "says:" sentence beside the brief's Message:,
            derives the verdict word by the stated rule, and writes the finding list the
            re-check critic scores (with no brief text in it)

    blind_crit.py render   --deck-dir D [--round 1] [--files 03-x.html ... | 03-x.html,05-y.html] [--scale 0.5] [--force]
                           (prints the PNG paths to paste into the spawn, ≤ 14 a group; refuses a round
                           that already has a report unless --force)
    blind_crit.py evidence DIR [--expect N] [--size 960x540]
    blind_crit.py verdict  --deck-dir D --round 1 [--mismatch 3,7]
    blind_crit.py verdict  --deck-dir D --round 2 --recheck [--mismatch 5]

THE EVIDENCE GATE (exit 1 = RECAPTURE: a critique of a bad render is not a critique)
  count     one PNG per expected slide (the deck's slide list, or --expect)
  size      every PNG the expected size (canvas × scale, or --size) ±1 px; without either,
            every PNG the size of the first
  blank     near-uniform render: < 0.15 % of pixels differ from the dominant colour (a slide
            that failed to load, an unrevealed build step, a white page). Calibrated on the
            158 templates of four packs at 0.5 scale: the sparsest (a big-stat slide) has
            1.46 %, ten times the threshold
  duplicate two renders with mean absolute difference < 0.05 (navigation that never moved,
            the same file captured twice); the closest two different templates (a template
            and its `-enhanced` variant) measure 1.71
  stale     render older than its slide's last change (from the render manifest)

THE VERDICT RULE (the word is derived, never felt; the orchestrator reports it verbatim)
  first pass   recapture  if the evidence gate failed or the critic marked any slide recapture
               revise     if any slide has a major (M) finding, or its "says:" does not match the
                          brief's Message: — by the orchestrator's --mismatch, or mechanically:
                          the message carries a figure and the reading carries none of them
                          (not on a cover, closing or divider slide: its line is a title, a date or
                          a section name, not a claim — the orchestrator can still flag one by hand)
                          — or its ambition score is under 7 (5 a template filled in, 6 the
                          template with minor craft, 7 solid professional bespoke, 8 agency, 9 award
                          shortlist), or it has none (an unscored slide is not passed). A deck mean
                          under 7 needs a slide under 7, so the per-slide rule covers it; the mean
                          is printed
               pass       otherwise
  re-check     recapture  as above
               revise     any earlier finding scored partial or unresolved, or missing from the
                          re-check report (unscored = unresolved), any major regression, or any
                          mismatch still standing; an ambition finding is re-scored from the
                          number on its `F3 — 05 | ambition: N` line (≥ 7 resolved), else from
                          the critic's resolved / partial / unresolved
               pass       otherwise — and a pass covers the scored findings, not the whole deck
  A critic whose own VERDICT line differs from the rule's is overruled, and the output says so.

Report shapes the parser reads (one slide per line, findings indented under it):
  03 | says: <one sentence> | eye: <what the eye lands on first> | ambition: <1–10>
     M <major finding> (framework / tell)
     m <minor finding>
  04 | recapture | <what is wrong with the render>
  re-check:  F2 resolved | <what the new render shows>      R1 05 M <regression>
"""
import argparse
import datetime as _dt
import glob
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from charts_still import still_charts  # noqa: E402

SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")
BLANK_MIN_FRACTION = 0.0015   # share of pixels that must differ from the dominant colour
BLANK_TOL = 12                # max channel distance still counted as "the dominant colour"
DUP_MAE = 0.05                # mean absolute difference (0–255) below which two renders are one
SIZE_TOL = 1
MAX_REGRESSIONS = 3


# ── evidence ────────────────────────────────────────────────────────────────

def _load(path):
    from PIL import Image
    return Image.open(path).convert("RGB")


def blank_fraction(img):
    """Share of pixels that are NOT the dominant colour (± BLANK_TOL per channel)."""
    import numpy as np
    small = img.resize((min(img.width, 480), min(img.height, 270)))
    a = np.asarray(small, dtype=np.int16).reshape(-1, 3)
    colours, counts = np.unique(a, axis=0, return_counts=True)
    dom = colours[counts.argmax()]
    near = np.abs(a - dom).max(axis=1) <= BLANK_TOL
    return float(1.0 - near.mean())


def mae(img_a, img_b):
    import numpy as np
    if img_a.size != img_b.size:
        return 255.0
    a = np.asarray(img_a.resize((480, 270)), dtype=np.int16)
    b = np.asarray(img_b.resize((480, 270)), dtype=np.int16)
    return float(np.abs(a - b).mean())


def evidence(pngs, expect=None, size=None, manifest=None, deck_dir=None):
    """→ (problems: [str], stats: {png: {...}})."""
    problems, stats, imgs = [], {}, {}
    if expect is not None and len(pngs) != expect:
        problems.append(f"count: {len(pngs)} render(s) for {expect} slide(s)")
    if not pngs:
        problems.append("count: no renders")
        return problems, stats
    for p in pngs:
        try:
            imgs[p] = _load(p)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{os.path.basename(p)}: unreadable ({e})")
    want = size or (imgs[pngs[0]].size if pngs[0] in imgs else None)
    for p, im in imgs.items():
        name = os.path.basename(p)
        frac = blank_fraction(im)
        stats[name] = {"size": list(im.size), "ink": round(frac, 5)}
        if want and (abs(im.width - want[0]) > SIZE_TOL or abs(im.height - want[1]) > SIZE_TOL):
            problems.append(f"{name}: size {im.width}×{im.height}, expected {want[0]}×{want[1]} "
                            f"(cropped, or captured at the wrong viewport)")
        if frac < BLANK_MIN_FRACTION:
            problems.append(f"{name}: blank — {frac * 100:.3f} % of pixels differ from the "
                            f"background (slide not loaded, or a build step never revealed)")
    import numpy as np
    names = [p for p in pngs if p in imgs]
    small = {p: np.asarray(imgs[p].resize((480, 270)), dtype=np.int16) for p in names}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            d = float(np.abs(small[a] - small[b]).mean())
            if d < DUP_MAE:
                problems.append(f"{os.path.basename(b)}: the same picture as {os.path.basename(a)} "
                                f"(MAE {d:.3f}) — navigation did not move, or one slide captured twice")
    if manifest and deck_dir:
        for entry in manifest.get("renders", []):
            src = os.path.join(deck_dir, entry["file"])
            if os.path.isfile(src) and _sha(src) != entry.get("src_sha"):
                problems.append(f"{entry['png']}: stale — {entry['file']} changed after the render")
    return problems, stats


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def pngs_in(folder):
    return sorted(p for p in glob.glob(os.path.join(folder, "*.png"))
                  if not os.path.basename(p).startswith(("contact", "_")))


def print_evidence(problems, n, folder):
    if problems:
        print(f"RECAPTURE — {len(problems)} problem(s) with the renders in {folder}:")
        for p in problems:
            print(f"  {p}")
        print("Fix the capture and render again; do not spawn or score a critic on these.")
        return 1
    print(f"EVIDENCE OK — {n} render(s) in {folder}")
    return 0


# ── render ──────────────────────────────────────────────────────────────────

def deck_slides(deck_dir):
    on_disk = sorted(f for f in os.listdir(deck_dir) if SLIDE_RE.match(f))
    known = None
    state = os.path.join(deck_dir, "deck-state.json")
    if os.path.isfile(state):
        try:
            with open(state, encoding="utf-8") as f:
                known = {s["file"] for s in (json.load(f).get("slides") or []) if s.get("file")}
        except Exception:
            known = None
    return sorted(known & set(on_disk)) if known else on_disk


def slide_no(name):
    m = re.match(r"^(\d{2})-", name)
    return int(m.group(1)) if m else None


def wanted_slides(files, slides):
    """(the slide names --files asks for, the ones that are not slides of the deck). Takes
    names as separate arguments, comma-separated, or both, with or without a folder. Until
    2026-12-14 a comma-separated list was one name that matched nothing, and with a space after
    the comma (`a.html, b.html`) the first name was silently dropped: one slide was rendered."""
    names = [os.path.basename(n.strip()) for f in files for n in str(f).split(",") if n.strip()]
    known = set(slides)
    return {n for n in names if n in known}, [n for n in dict.fromkeys(names) if n not in known]


def recheck_adds(deck, rnd, wanted, slides):
    """[(file, finding id)] for slides with an open finding from round rnd-1 that are not in
    `wanted`. Rendering only the touched slides left a finding on an untouched slide unscored,
    so the verdict stayed revise for good (a cover flagged in round 1, never edited, 2026-12-09)."""
    if rnd < 2:
        return []
    prev = load_findings(deck, rnd - 1) or []
    by_no = {slide_no(s): s for s in slides}
    out = []
    for f in prev:
        name = by_no.get(f.get("slide"))
        if name and name not in wanted and name not in {n for n, _ in out}:
            out.append((name, f.get("id", "?")))
    return out


STRUCTURAL = ("cover", "closing", "divider", "section")
STRUCTURAL_NAME_RE = re.compile(r"cover|clos|divider|section", re.I)


def structural_slides(deck):
    """{n: role} for the deck's cover, closing and divider slides: the template each slide
    was built from (deck-state.json) set against the pack's templateRoles, else the template's
    name when the pack declares no roles. Their line is a title, a date or a section name, so
    the mechanical figure check does not apply (it flagged a correct cover whose brief carried
    the meeting date, 2026-12-09). A breather is not one of them unless its template is a
    divider: a pack may list its big-number and statement slides as breathers, and those carry
    the deck's claims."""
    state = os.path.join(deck, "deck-state.json")
    if not os.path.isfile(state):
        return {}
    try:
        slides = json.load(open(state, encoding="utf-8")).get("slides") or []
    except (OSError, ValueError):
        return {}
    roles = {}
    try:
        from ds_config import find_root, MANIFEST_NAME
        root = find_root(None, deck)
        if root:
            roles = json.load(open(os.path.join(root, MANIFEST_NAME), encoding="utf-8")).get("templateRoles") or {}
    except Exception:
        roles = {}
    role_of = {}
    for role in STRUCTURAL + ("breather",):
        v = roles.get(role) or []
        for stem in ([v] if isinstance(v, str) else v):
            if role != "breather" or re.search(r"divider|section", stem, re.I):
                role_of.setdefault(stem, "divider" if role == "breather" else role)
    out = {}
    for s in slides:
        n = s.get("n") or slide_no(s.get("file") or "")
        t = s.get("template") or ""
        if not n or not t:
            continue
        if t in role_of:
            out[n] = role_of[t]
        elif not roles and STRUCTURAL_NAME_RE.search(t):
            out[n] = "structural"
    return out


def round_dir(deck_dir, rnd):
    return os.path.join(deck_dir, "blind", f"r{rnd}")


def cmd_render(args):
    from ds_config import load
    from render_checks import FREEZE_CSS, FREEZE_JS
    deck = os.path.abspath(args.deck_dir)
    ds = load(deck_dir=deck)
    cw, ch = ds.canvas
    slides = deck_slides(deck)
    if args.files:
        wanted, unknown = wanted_slides(args.files, slides)
        if unknown:
            print(f"error: --files names {', '.join(unknown)}, not a slide of this deck "
                  f"({len(slides)} slide(s): {', '.join(slides[:4])}{' …' if len(slides) > 4 else ''}); "
                  "nothing rendered", file=sys.stderr)
            return 2
        for name, fid in recheck_adds(deck, args.round, wanted, slides):
            print(f"note: {name} added — {fid} from round {args.round - 1} is still open, and a "
                  "re-check scores only what it sees")
            wanted.add(name)
        slides = [s for s in slides if s in wanted]
    if not slides:
        print("error: no slides to render", file=sys.stderr)
        return 2
    out = round_dir(deck, args.round)
    used = [f for f in ("report.md", "findings.json") if os.path.isfile(os.path.join(out, f))]
    if used and not args.force:
        print(f"error: round {args.round} already has {' and '.join(used)} in {out}; rendering again "
              f"would delete its renders and rewrite its manifest. Use the next round "
              f"(--round {args.round + 1}), or pass --force to render over this one.", file=sys.stderr)
        return 2
    os.makedirs(out, exist_ok=True)
    for old in pngs_in(out):
        os.remove(old)
    from PIL import Image
    from playwright.sync_api import sync_playwright
    renders = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": cw, "height": ch})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        for name in slides:
            path = os.path.join(deck, name)
            page.goto("file://" + path, wait_until="networkidle")
            page.evaluate("document.fonts.ready || Promise.resolve()")
            page.wait_for_timeout(400)
            page.evaluate(FREEZE_JS, FREEZE_CSS)
            png = os.path.join(out, os.path.splitext(name)[0] + ".png")
            target = page.locator("#slide")
            if target.count():
                target.first.screenshot(path=png)
            else:
                page.screenshot(path=png)
            if args.scale != 1:
                im = Image.open(png)
                im.resize((round(im.width * args.scale), round(im.height * args.scale)),
                          Image.LANCZOS).save(png)
            renders.append({"file": name, "png": os.path.basename(png), "src_sha": _sha(path)})
        browser.close()
    manifest = {"round": args.round, "at": _dt.datetime.now().isoformat(timespec="seconds"),
                "canvas": [cw, ch], "scale": args.scale, "renders": renders}
    json.dump(manifest, open(os.path.join(out, "manifest.json"), "w"), indent=1)
    size = (round(cw * args.scale), round(ch * args.scale))
    problems, stats = evidence(pngs_in(out), expect=len(slides), size=size,
                               manifest=manifest, deck_dir=deck)
    json.dump({"ok": not problems, "problems": problems, "stats": stats},
              open(os.path.join(out, "evidence.json"), "w"), indent=1)
    rc = print_evidence(problems, len(renders), out)
    if not problems:
        print_spawn_paths(out, [r["png"] for r in renders], deck, args.round)
    return rc


GROUP_MAX = 14


def print_spawn_paths(out, names, deck, rnd):
    """The PNG paths, one per line, ready to paste into a critic's spawn prompt, at most 14
    to a group (one critic each). The critic can only Read files: a folder gives it no picture."""
    paths = [os.path.join(out, n) for n in names]
    groups = [paths[i:i + GROUP_MAX] for i in range(0, len(paths), GROUP_MAX)]
    print("\nPaste these paths into the spawn prompt, one blind-crit per group. Never give the critic "
          "a folder: it can only read files, and with a folder it sees no picture.")
    for k, g in enumerate(groups, 1):
        print(f"\nGROUP {k} of {len(groups)} — {len(g)} render(s)")
        for p in g:
            print(p)
    print(f"\nNext: save each report to {os.path.join(out, 'report.md')} (several critics: one after the "
          f"other), then run: blind_crit.py verdict --deck-dir {deck}" + (" --recheck" if rnd > 1 else "")
          + (f" --round {rnd}" if rnd != 1 else ""))


def cmd_evidence(args):
    folder = os.path.abspath(args.dir)
    size = tuple(int(x) for x in args.size.lower().split("x")) if args.size else None
    manifest, deck = None, None
    mpath = os.path.join(folder, "manifest.json")
    if os.path.isfile(mpath):
        manifest = json.load(open(mpath))
        deck = args.deck_dir or os.path.dirname(os.path.dirname(folder))   # <deck>/blind/r<N>
        if size is None and manifest.get("canvas"):
            size = tuple(round(v * manifest.get("scale", 1)) for v in manifest["canvas"])
    expect = args.expect
    if expect is None and manifest:
        expect = len(manifest.get("renders", []))
    pngs = pngs_in(folder)
    problems, stats = evidence(pngs, expect=expect, size=size, manifest=manifest, deck_dir=deck)
    if args.json:
        print(json.dumps({"ok": not problems, "problems": problems, "stats": stats}, indent=1))
        return 1 if problems else 0
    return print_evidence(problems, len(pngs), folder)


# ── the report and the verdict rule ─────────────────────────────────────────

# A finding to score is F<n> (from the first pass) or R<n> (a major regression carried into the next
# round, its id given in that round's findings.md): a score or a re-read line takes either.
SLIDE_LINE = re.compile(r"^\s*(?:([FR]\d+)\s*[—–-]\s*)?(\d{1,3})\s*\|\s*(.+)$", re.I)
FINDING_LINE = re.compile(r"^\s+([Mm])\s+(.+)$")
SCORE_LINE = re.compile(r"^\s*([FR]\d+)\s+(resolved|partial|unresolved)\b\s*\|?\s*(.*)$", re.I)
REGRESSION_LINE = re.compile(r"^\s*R\d+\s+(\d{1,3})\s+([Mm])\s+(.+)$")
VERDICT_LINE = re.compile(r"^\s*VERDICT\s*:\s*(\w+)", re.I | re.M)
AMBITION_PART = re.compile(r"^\s*ambition\s*:?\s*(\d{1,2})\b", re.I)
AMBITION_MIN = 7      # 5 a template filled in · 6 minor craft · 7 solid bespoke · 8 agency · 9 award shortlist
AMBITION_WORDS = {5: "a template filled in", 6: "the template with minor craft"}


def parse_report(text):
    """→ {"slides": {n: {"says", "eye", "recapture", "findings": [(sev, text)]}},
          "scores": {F: (status, note)}, "regressions": [(n, sev, text)], "verdict": word}"""
    slides, scores, regressions, cur = {}, {}, [], None
    for line in text.splitlines():
        m = SCORE_LINE.match(line)
        if m:
            scores[m.group(1).upper()] = (m.group(2).lower(), m.group(3).strip())
            continue
        m = REGRESSION_LINE.match(line)
        if m:
            regressions.append((int(m.group(1)), m.group(2), m.group(3).strip()))
            continue
        m = SLIDE_LINE.match(line)
        if m:
            n = int(m.group(2))
            parts = [p.strip() for p in m.group(3).split("|")]
            entry = {"says": None, "eye": None, "recapture": None, "findings": [], "ambition": None,
                     "finding": m.group(1).upper() if m.group(1) else None}
            for part in parts:
                low = part.lower()
                if low.startswith("says:"):
                    entry["says"] = part[5:].strip()
                elif low.startswith("eye:"):
                    entry["eye"] = part[4:].strip()
                elif low.startswith("ambition"):
                    a = AMBITION_PART.match(part)
                    entry["ambition"] = int(a.group(1)) if a else None
                elif low.startswith("recapture"):
                    entry["recapture"] = part[9:].strip(" :—-") or "recapture"
            if entry["recapture"] is None and len(parts) > 1 and parts[0].lower() == "recapture":
                entry["recapture"] = parts[1]
            if entry["recapture"] is None and "recapture" in [p.lower() for p in parts]:
                entry["recapture"] = "recapture"
            slides[n] = entry
            cur = n
            continue
        m = FINDING_LINE.match(line)
        if m and cur is not None:
            slides[cur]["findings"].append(("M" if m.group(1) == "M" else "m", m.group(2).strip()))
    v = VERDICT_LINE.search(text)
    return {"slides": slides, "scores": scores, "regressions": regressions,
            "verdict": v.group(1).lower() if v else None}


def brief_messages(deck_dir):
    """{n: message} from narrative-outline.md (the Message: line, else the SLIDE heading)."""
    path = os.path.join(deck_dir, "narrative-outline.md")
    if not os.path.isfile(path):
        return {}
    from narrative_brief import split_outline, SLIDE_HDR_RE
    _, briefs, order = split_outline(open(path, encoding="utf-8").read())
    out = {}
    for n in order:
        msg = None
        for line in briefs[n][1:]:
            m = re.match(r"^\s*Message:\s*(.+)$", line)
            if m:
                msg = m.group(1).strip().strip('"“”[]')
                break
        out[n] = msg or SLIDE_HDR_RE.match(briefs[n][0]).group(2).strip()
    return out


_NORM_FIG = re.compile(r"^([€$£¥₹]?)(\d[\d.]*?)\.?([^\d].*)?$")
_MAGNITUDES = {"k", "m", "bn", "tn"}


def figures_match(a, b):
    """Two figure norms are the same figure: equal, or the numeric parts are equal and one
    side adds a unit ("35" read on a slide that says "35 weeks"). A magnitude is not a unit
    (450 is not 450k), and two different units never match (35% is not 35 weeks)."""
    if a == b:
        return True
    ma, mb = _NORM_FIG.match(a or ""), _NORM_FIG.match(b or "")
    if not (ma and mb):
        return False
    (ca, na, ra), (cb, nb, rb) = ma.groups(""), mb.groups("")
    try:
        if float(na) != float(nb):
            return False
    except ValueError:
        return False
    if ca != cb or ra == rb:
        return ca == cb and ra == rb
    longer = ra or rb
    return (not ra or not rb) and longer not in _MAGNITUDES


def figure_mismatch(message, says):
    """True when the message carries figures and the reading carries none of them. A reading
    that gives a figure more fully still carries it: "Q4" in the message, "Q4 2026" read."""
    from fact_record import DATE_RES, figures_in, norm_text
    want = figures_in(message or "")
    if not want:
        return False
    got = figures_in(says or "")
    if any(figures_match(w, g) for _, w in want for _, g in got):
        return False
    got_words = [set(norm_text(d).split()) for d, _ in got]
    dates = [d for d, _ in want if any(rx.fullmatch(d) for rx in DATE_RES)]
    return not any(set(norm_text(d).split()) <= g for d in dates for g in got_words)


def _figure_words(display):
    from fact_record import norm_text
    return set(norm_text(display).split())


def _is_date(display):
    from fact_record import DATE_RES
    return any(rx.fullmatch(display) for rx in DATE_RES)


def slide_figures(deck):
    """{n: [(display, norm)]} — the figures each slide's own text carries (the HTML on disk)."""
    try:
        from fact_record import figures_in, read_source
        slides = read_source({"kind": "deck-dir", "path": deck})
    except Exception:  # noqa: BLE001 — no readable slides: nothing to ground against
        return {}
    out = {}
    for _, n, sl in slides:
        text = " ".join(c if isinstance(c, str) else " ".join(map(str, c)) for c in sl.get("chunks") or [])
        out[n] = figures_in(text)
    return out


def ungrounded(says, carried):
    """The reading's figures when none of them is on the slide: a reading made up, not seen
    (a critic that got no picture writes a plausible slide). [] when any figure is there."""
    from fact_record import figures_in
    read = figures_in(says or "")
    if not read or carried is None:
        return []
    norms = {n for _, n in carried}
    for d, n in read:
        if any(figures_match(n, c) for c in norms):
            return []
        if _is_date(d) and any(_is_date(c) and (_figure_words(d) <= _figure_words(c)
                                                  or _figure_words(c) <= _figure_words(d))
                               for c, _ in carried):
            return []
    return [d for d, _ in read]


def parse_list(spec):
    out = set()
    for part in (spec or "").replace(" ", "").split(","):
        if part:
            out.add(int(part))
    return out


def _clip(s, n=110):
    s = s or "—"
    return s if len(s) <= n else s[:n - 1] + "…"


SOURCE_RE = re.compile(r"\b\d{2}-[\w-]+\.html\b|\bsource line\b|\bline \d+\b|<[a-z]+[ >]", re.I)


def _slide_file(deck, n):
    hits = sorted(glob.glob(os.path.join(deck, f"{n:02d}-*.html")))
    return os.path.basename(hits[0]) if hits else f"{n:02d}-slide.html"


def blind_waivers(deck, items):
    """The owner's waivers of blind findings (waivers.json, check blind.major / blind.mismatch).
    items: [{"check", "slide": n, "text"}] → (a waived flag per item, the waiver report)."""
    import waivers
    ds = None
    try:
        import ds_config
        ds = ds_config.load(deck_dir=deck)
    except (Exception, SystemExit):  # noqa: BLE001 — no pack: the defaults hold
        ds = None
    found = [{"check": i["check"], "slide": _slide_file(deck, i["slide"]), "text": i["text"],
              "severity": "FAIL", "gating": True} for i in items]
    rep = waivers.apply(deck, ds, found, family="blind")
    for a in rep["applied"]:
        print(f"  WAIVED {a['check']} {a['slide']}: {_clip(a['finding'], 70)} — {_clip(a['reason'], 60)}"
              + (f" (by {a['by']})" if a.get("by") else ""))
    for x in rep["ignored"] + rep["stale"]:
        print(f"  waiver note: {x['why']}")
    return [bool(f.get("waived")) for f in found], rep


def cmd_verdict(args):
    deck = os.path.abspath(args.deck_dir)
    folder = round_dir(deck, args.round)
    report_path = args.report or os.path.join(folder, "report.md")
    if not os.path.isfile(report_path):
        print(f"error: no critic report at {report_path} — save the blind-crit report there",
              file=sys.stderr)
        return 2
    report_text = open(report_path, encoding="utf-8").read()
    rep = parse_report(report_text)
    leak = SOURCE_RE.search(report_text)
    if leak:
        print(f"note: the report names slide source ({leak.group(0)!r}). A blind report holds only what "
              "the renders show; a dispute goes in disputes.md beside it, never in the report")
    iso_path = os.path.join(folder, "isolation.json")   # written by `imprimatur blind` (no subagents)
    if os.path.isfile(iso_path):
        try:
            isolated = bool(json.load(open(iso_path)).get("isolated", True))
        except (OSError, ValueError):
            isolated = True
        if not isolated:
            print("isolation: NOT ISOLATED — the critic ran in the session that knows the brief "
                  "(counts toward the audit gate, labelled)")
    ev_path = os.path.join(folder, "evidence.json")
    evidence_ok = True
    if os.path.isfile(ev_path):
        evidence_ok = bool(json.load(open(ev_path)).get("ok", True))
    messages = brief_messages(deck)
    flagged = parse_list(args.mismatch)
    structural = structural_slides(deck)
    on_slides = slide_figures(deck)

    lines, recap, revise_slides = [], [], {}
    if not evidence_ok:
        recap.append("evidence gate failed (evidence.json)")
    mismatches, scored = [], []
    for n, e in sorted(rep["slides"].items()):
        if e["recapture"]:
            recap.append(f"{n:02d}: {e['recapture']}")
            continue
        if e["says"] is None:
            continue
        made_up = ungrounded(e["says"], on_slides.get(n))
        if made_up:
            recap.append(f"{n:02d}: the reading names {', '.join(made_up)}, which the slide does not "
                         "carry — the critic did not see this render; check that the critic's reads "
                         "return pictures, then re-spawn it")
            continue
        msg = messages.get(n)
        auto = figure_mismatch(msg, e["says"]) and n not in structural
        tag = "MISMATCH" if (n in flagged or auto) else "compare "
        why = " (no figure of the message in the reading)" if auto and n not in flagged else ""
        if n in structural and n not in flagged:
            tag += f" ({structural[n]}: no figure check)"
        lines.append(f"{n:02d} {tag}{why}\n     SAYS : {_clip(e['says'])}\n     BRIEF: {_clip(msg)}")
        if n in flagged or auto:
            mismatches.append(n)
            revise_slides.setdefault(n, []).append("mismatch" + why)
        majors = [t for s, t in e["findings"] if s == "M"]
        if majors:
            revise_slides.setdefault(n, []).extend(majors)
        if not args.recheck:
            amb = e.get("ambition")
            if amb is None:
                revise_slides.setdefault(n, []).append(
                    "ambition: no score (the slide line must end `| ambition: N`, 1–10) — an unscored slide is not passed")
            else:
                scored.append(amb)
                if amb < AMBITION_MIN:
                    revise_slides.setdefault(n, []).append(
                        f"ambition {amb} < {AMBITION_MIN}: {AMBITION_WORDS.get(amb, 'below solid professional bespoke')}")

    if args.recheck:
        prev = load_findings(deck, args.round - 1)
        if prev is None:
            print(f"error: no findings list for round {args.round - 1} "
                  f"({os.path.join(round_dir(deck, args.round - 1), 'findings.json')})", file=sys.stderr)
            return 2
        open_f = []
        for f in prev:
            status, note = rep["scores"].get(f["id"], ("unresolved", "not scored by the re-check"))
            if f["kind"] == "mismatch":
                # a mismatch is re-scored by comparison, not by the critic's word
                status = "unresolved" if f["slide"] in mismatches else (
                    "resolved" if f["slide"] in rep["slides"] and rep["slides"][f["slide"]]["says"] else status)
            elif f["kind"] == "ambition":
                # ambition is re-scored from the new render's number (`F3 — 05 | ambition: N`), when given
                amb = (rep["slides"].get(f["slide"]) or {}).get("ambition")
                if amb is not None:
                    status = "resolved" if amb >= AMBITION_MIN else "unresolved"
                    note = f"ambition {amb}" + ("" if amb >= AMBITION_MIN else f" < {AMBITION_MIN}")
            f["status"], f["note"] = status, note
            if status != "resolved":
                open_f.append(f)
        regs = rep["regressions"]
        over = len(regs) > MAX_REGRESSIONS
        major_regs = [r for r in regs[:MAX_REGRESSIONS] if r[1] == "M"]
        says = lambda n: "mismatch: " + ((rep["slides"].get(n) or {}).get("says") or "")
        items = ([{"check": {"mismatch": "blind.mismatch", "ambition": "blind.ambition"}.get(f["kind"], "blind.major"),
                   "slide": f["slide"],
                   "text": says(f["slide"]) if f["kind"] == "mismatch" else f["text"], "ref": ("f", k)}
                  for k, f in enumerate(open_f)]
                 + [{"check": "blind.major", "slide": r[0], "text": r[2], "ref": ("r", k)} for k, r in enumerate(major_regs)]
                 + [{"check": "blind.mismatch", "slide": n, "text": says(n), "ref": ("m", n)} for n in mismatches])
        if items:
            waived, _ = blind_waivers(deck, items)
            gone = {i["ref"] for i, w in zip(items, waived) if w}
            for k, f in enumerate(open_f):
                if ("f", k) in gone:
                    f["status"], f["note"] = "waived", "the owner's waiver (waivers.json)"
            open_f = [f for k, f in enumerate(open_f) if ("f", k) not in gone]
            major_regs = [r for k, r in enumerate(major_regs) if ("r", k) not in gone]
            mismatches = [n for n in mismatches if ("m", n) not in gone]
        word = "recapture" if recap else ("revise" if (open_f or major_regs or mismatches) else "pass")
        print(f"BLIND RE-CHECK — round {args.round} · {len(prev)} earlier finding(s)")
        for f in prev:
            print(f"  {f['id']:<4} {f['slide']:02d} {f['status']:<10} {_clip(f['text'], 70)}"
                  + (f"  — {_clip(f['note'], 50)}" if f['status'] != 'resolved' else ""))
        for r in regs[:MAX_REGRESSIONS]:
            print(f"  REGRESSION {r[0]:02d} {r[1]} {_clip(r[2], 90)}")
        if over:
            print(f"  note: the re-check reported {len(regs)} regressions; only the first "
                  f"{MAX_REGRESSIONS} count — a re-check scores, it does not open a new hunt")
        for l in lines:
            print("  " + l.replace("\n", "\n  "))
        nxt = [f for f in open_f] + [{"id": f"R{k}", "slide": r[0], "kind": "major", "text": r[2]}
                                     for k, r in enumerate(major_regs, 1)]
    else:
        items = [{"check": "blind.mismatch" if w.startswith("mismatch") else (
                      "blind.ambition" if w.startswith("ambition") else "blind.major"), "slide": n,
                  "text": ("mismatch: " + (rep["slides"][n]["says"] or "")) if w.startswith("mismatch") else w,
                  "why": w} for n, why in sorted(revise_slides.items()) for w in why]
        if items:
            waived, _ = blind_waivers(deck, items)
            kept = {}
            for i, w in zip(items, waived):
                if not w:
                    kept.setdefault(i["slide"], []).append(i["why"])
            revise_slides = kept
            mismatches = [n for n in mismatches if any(x.startswith("mismatch") for x in kept.get(n, []))]
        word = "recapture" if recap else ("revise" if revise_slides else "pass")
        print(f"BLIND CRIT — round {args.round} · {len(rep['slides'])} slide(s) read")
        if any("compare" in l for l in lines):
            print("  Each reading beside the brief's message. A reading that does not carry the "
                  "message's claim (same subject, same claim, same direction or number) is a "
                  "mismatch: re-run with --mismatch <slides>.")
        for l in lines:
            print("  " + l.replace("\n", "\n  "))
        for n, why in sorted(revise_slides.items()):
            if any(w.startswith("mismatch") for w in why) and len(why) == 1:
                continue
            print(f"  {n:02d} REVISE  " + "; ".join(_clip(w, 80) for w in why if not w.startswith("mismatch")))
        if scored:
            mean = sum(scored) / len(scored)
            print(f"  ambition: mean {mean:.1f} over {len(scored)} slide(s)"
                  + (f" — under {AMBITION_MIN}: the deck is not passed" if mean < AMBITION_MIN else ""))
        nxt = []
        k = 0
        for n, why in sorted(revise_slides.items()):
            for w in why:
                k += 1
                if w.startswith("mismatch"):
                    nxt.append({"id": f"F{k}", "slide": n, "kind": "mismatch",
                                "text": "write what this slide says; the comparison is the orchestrator's"})
                elif w.startswith("ambition"):
                    nxt.append({"id": f"F{k}", "slide": n, "kind": "ambition",
                                "text": w.split(" — ")[0] + " — score this slide's ambition again from the new render"})
                else:
                    nxt.append({"id": f"F{k}", "slide": n, "kind": "major", "text": w})
    for r in recap:
        print(f"  RECAPTURE {r}")
    if rep["verdict"] and rep["verdict"] != word:
        print(f"  note: the critic wrote VERDICT: {rep['verdict']}; the rule gives {word} — the rule's word stands")
    save_findings(deck, args.round, nxt)
    if args.recheck and word == "pass":
        print("VERDICT: pass — covers the scored findings, not the whole deck")
    else:
        print(f"VERDICT: {word}")
    if word == "revise" and args.round >= 3:
        print("  round cap reached (two revision rounds): escalate to the owner, do not run a third")
    try:
        import gates
        gates.record(deck, "blind", word == "pass", round=args.round, verdict=word)
        if args.recheck and word == "revise":           # its fix round failed: one tier up (mix or own pick)
            import tiers
            for m in tiers.move_up(deck, [f["slide"] for f in nxt] + list(mismatches), f"its fix round failed the blind re-check (round {args.round})",
                                   key=f"blind r{args.round}"):
                print(f"  models: slide {m['n']:02d} moves up, {m['from']} → {m['to']}")
    except Exception as e:  # noqa: BLE001 — the printed verdict stands; the step check reads the record
        print(f"note: the verdict was not recorded ({e})", file=sys.stderr)
    return 0 if word == "pass" else 1


def load_findings(deck, rnd):
    path = os.path.join(round_dir(deck, rnd), "findings.json")
    if not os.path.isfile(path):
        return None
    return json.load(open(path))


def save_findings(deck, rnd, findings):
    folder = round_dir(deck, rnd)
    os.makedirs(folder, exist_ok=True)
    json.dump(findings, open(os.path.join(folder, "findings.json"), "w"), indent=1, ensure_ascii=False)
    # the re-check critic reads this one; it carries the critic's own words, never the brief
    with open(os.path.join(folder, "findings.md"), "w", encoding="utf-8") as f:
        f.write(f"# Findings to score (round {rnd})\n\n")
        for x in findings:
            f.write(f"{x['id']} {x['slide']:02d} {x['text']}\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render the deck's slides and run the evidence gate")
    r.add_argument("--deck-dir", required=True)
    r.add_argument("--round", type=int, default=1)
    r.add_argument("--files", nargs="+")
    r.add_argument("--scale", type=float, default=0.5)
    r.add_argument("--force", action="store_true",
                   help="render over a round that already has a report or findings")
    e = sub.add_parser("evidence", help="the evidence gate on a folder of PNGs")
    e.add_argument("dir")
    e.add_argument("--expect", type=int)
    e.add_argument("--size", help="WxH")
    e.add_argument("--deck-dir")
    e.add_argument("--json", action="store_true")
    v = sub.add_parser("verdict", help="the verdict rule on a saved critic report")
    v.add_argument("--deck-dir", required=True)
    v.add_argument("--round", type=int, default=1)
    v.add_argument("--report", help="default <deck>/blind/r<N>/report.md")
    v.add_argument("--mismatch", help="slides whose reading does not match the brief, e.g. 3,7")
    v.add_argument("--recheck", action="store_true", help="score the previous round's findings")
    args = ap.parse_args(argv)
    return {"render": cmd_render, "evidence": cmd_evidence, "verdict": cmd_verdict}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
