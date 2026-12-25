#!/usr/bin/env python3
"""
Waivers on record — the one sanctioned way past a gate, written down in the deck folder.

Until 1.8 every gate was a hard block and an exception the owner had accepted (a client's own
tagline that says "seamless", a straggler the art director wants) had no form: it was argued
again in every review round, or "fixed" by weakening the slide. A waiver is that decision on
record, specific to one finding, with its reason, and every gate prints it.

`<deck>/waivers.json` (a list, or {"waivers": [...]}):

    [{"check": "copy.banned", "slide": "07-offer.html", "target": "seamless",
      "reason": "the client's registered product tagline, quoted from the brief", "by": "owner"}]

  check   the finding's id, as qa.py / check_copy.py print it (copy.banned, linebreak.straggler,
          collision, contrast, static.palette, …); or a blind-crit finding the evidence
          contradicts: `blind.major` (target: a piece of the major finding's text) or
          `blind.mismatch` (target: a piece of the critic's "says:" reading) or
          `blind.ambition` (target: a piece of "ambition N < 7"). Only
          `blind_crit.py verdict` reads the blind.* waivers; the gates read the rest, except
          `plan.cadence` (a storyline fixed in advance with no room for a breather; target:
          a piece of that violation, e.g. "5 consecutive non-breather slides starting at slide
          03"; slide "deck"), which only `plan_check.py` reads, and `ambition.bare` (a slide
          the owner keeps as its template, e.g. a cover; target: "bare template"), which only
          `ambition_score.py` reads
  slide   the slide file (or its NN number); "deck" for a deck-level finding (copy.device.*)
  target  a piece of the finding's text (≥ 3 characters, case-insensitive) that matches exactly
          ONE finding of that check on that slide. A target that matches several is ignored and
          says so ("name one"); one that matches nothing is reported as stale. A device finding's
          text carries its count (×4), so a waiver written for four uses does not cover a fifth.
  reason  why the exception stands, ≥ `waivers.minReasonChars` (20) characters
  by      optional: who decided (the owner, the client brief)

Rules:
  - a waived finding is still printed (WAIVED) and listed in the JSON, the review page and the
    export summary; it just stops counting toward pass/fail;
  - more than `waivers.max` (5) waivers is itself a FAIL: "too many waivers — fix instead";
  - an unreadable waivers.json is a FAIL (a broken file must not silently waive nothing);
  - the FLOOR cannot be waived (a waiver naming a floor check is rejected with a message):
      static.head-identity, static.data-template, static.canvas, static.scaler, static.config,
      static.font-url   — the copy-from-template promise and what the exporters need to render
                          the slide at all (fonts, canvas, scaler);
      overflow          — content past the canvas is cut off in the PDF and the PPTX; a
                          sanctioned bleed already has its own marker, data-decor-bleed="ok";
      logo, cobrand     — the brand's and the client's marks (corner, size, order, white-on-white);
      motion            — the animated end state must equal the static slide the exporters print;
      render-error      — a check that did not run is not a finding to excuse;
      copy.placeholder  — lorem ipsum and TODO never ship.
    A pack may add to the floor (`waivers.floor`), never remove from it.
  - waivers for slides outside the run (a --files chunk) are out of scope, not stale; deck-level
    waivers apply only on a whole-deck run.
"""
import json
import os
import re

FILE_NAME = "waivers.json"
DEFAULT_MAX = 5
DEFAULT_MIN_REASON = 20
MIN_TARGET = 3

FLOOR = (
    "static.head-identity", "static.data-template", "static.canvas", "static.scaler",
    "static.config", "static.font-url", "overflow", "logo", "cobrand", "motion",
    "render-error", "copy.placeholder",
)

# validate.py reports free-text FAIL lines; this names each one by what it checks, so a waiver
# can say which kind of static finding it covers. First match wins.
STATIC_IDS = [
    ("static.undefined-class", r"^undefined class"),
    ("static.head-identity", r"head block does not match"),
    ("static.data-template", r"data-template"),
    ("static.canvas", r'missing id="slide"'),
    ("static.scaler", r"scaler"),
    ("static.config", r"inline tailwind\.config"),
    ("static.font-url", r"font URL does not resolve"),
    ("static.footer", r"footer"),
    ("static.font-marker", r"font stack"),
    ("static.font-floor", r"below .*floor"),
    ("static.token", r"\btoken\b"),
    ("static.palette", r"palette"),
    ("static.weight", r"font weight"),
    ("static.raw-size", r"hardcoded font size"),
    ("static.font-family", r"font class|font-family"),
    ("static.emoji", r"emoji"),
    ("static.shadow", r"shadow"),
    ("static.accent-bar", r"accent bar"),
    ("static.eyebrow-body", r"eyebrow"),
    ("static.rule-data", r"rule \w+ is on but"),
]


def static_id(message):
    for cid, rx in STATIC_IDS:
        if re.search(rx, message, re.I):
            return cid
    return "static.other"


# ── findings from a qa.py run, normalised ────────────────────────────────────

def _f(check, slide, text, gating, severity="FAIL"):
    return {"check": check, "slide": slide, "severity": severity, "text": text, "gating": gating}


def validate_findings(validate_results):
    out = []
    for name, v in (validate_results or {}).items():
        for msg in v.get("fails", []):
            out.append(_f(static_id(msg), name, msg, True))
    return out


def render_findings(name, e):
    """One normalised finding per item render_checks counted (or would count) for this slide.
    `gating` mirrors render_checks._check_one's arithmetic, so a waived gating finding takes
    exactly one failure off the total."""
    import check_diagram  # local: keeps waivers.py importable without the browser stack
    counted = bool(e.get("contrast_counted", True))
    out = []
    for err in e.get("errors") or []:
        out.append(_f("render-error", name, str(err), True))
    for v in e.get("overflow") or []:
        out.append(_f("overflow", name, f'<{v.get("tag")}> overflows canvas by {v.get("over")}px — '
                                        f'{v.get("text") or v.get("cls") or v.get("tag")!r}', True))
    for c in e.get("collisions") or []:
        la = c["a"].get("txt") or c["a"].get("cls") or c["a"].get("tag")
        lb = c["b"].get("txt") or c["b"].get("cls") or c["b"].get("tag")
        out.append(_f("collision", name, f'{c.get("kind")} — {la!r} / {lb!r}', True))
    for s in e.get("svg_sizing") or []:
        out.append(_f("svg-sizing", name, f'{s.get("kind")} — {s.get("text") or ""} {s.get("element") or ""}'.strip(), True))
    for d in e.get("diagram") or []:
        try:
            txt = check_diagram.describe(d)
        except Exception:
            txt = json.dumps(d, ensure_ascii=False)[:200]
        out.append(_f("diagram", name, txt, True))
    for c in e.get("contrast_fails") or []:
        if c.get("tag") == "svg-text":
            continue  # the sampled row below is the counted one
        out.append(_f("contrast", name, f'<{c.get("tag")}> {c.get("ratio")}:1 < {c.get("need")}:1 — {c.get("text")!r}',
                      True))                          # (counted in a --files run too, since 2026-12-14)
    for g in e.get("gradient_contrast") or []:
        if g.get("fail") and not g.get("on_shape"):       # (on a shape: listed above)
            out.append(_f("contrast", name, f'<{g.get("tag")}> over gradient/image: sampled worst '
                                            f'{g.get("ratio_worst")}:1 < {g.get("need")}:1 — {g.get("text")!r}',
                          counted))
    for x in e.get("logo") or []:
        out.append(_f("logo", name, str(x), True))
    for x in (e.get("cobrand") or []) + (e.get("cobrand_deck") or []):
        out.append(_f("cobrand", name, str(x), True))
    for v in e.get("paint") or []:
        out.append(_f("paint", name, f'<{v.get("tag")}> {v.get("label")!r} {v.get("prop")}=url(#{v.get("id")}) {v.get("issue")}', True))
    for x in e.get("motion_fails") or []:
        out.append(_f("motion", name, str(x), True))
    for t in e.get("text_layout") or []:
        out.append(_f(t["check"], name, t["text"], t["severity"] == "FAIL", t["severity"]))
    return out


def copy_findings(findings):
    """check_copy.py's findings, marked gating in place (the same dicts, so a waiver's mark
    shows wherever they are printed)."""
    for f in findings or []:
        f["gating"] = f["severity"] == "FAIL"
    return list(findings or [])


# ── the waivers file ─────────────────────────────────────────────────────────

def settings(ds):
    get = (lambda k, d=None: ds.get(k, d)) if ds is not None else (lambda k, d=None: d)
    floor = list(FLOOR) + [c for c in (get("waivers.floor", []) or []) if c not in FLOOR]
    return {"max": int(get("waivers.max", DEFAULT_MAX) or DEFAULT_MAX),
            "min_reason": int(get("waivers.minReasonChars", DEFAULT_MIN_REASON) or DEFAULT_MIN_REASON),
            "floor": floor}


def read(deck_dir):
    """(entries, error) — entries is [] when there is no file; error is a message or None."""
    if not deck_dir:
        return [], None
    p = os.path.join(deck_dir, FILE_NAME)
    if not os.path.isfile(p):
        return [], None
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return [], f"{FILE_NAME} is not valid JSON ({e})"
    if isinstance(data, dict):
        data = data.get("waivers", [])
    if not isinstance(data, list):
        return [], f'{FILE_NAME} must be a list of waivers (or {{"waivers": [...]}})'
    return data, None


def _slide_matches(w_slide, f_slide):
    w = str(w_slide or "").strip()
    if not w:
        return False
    if w == f_slide or os.path.basename(w) == f_slide:
        return True
    return bool(re.fullmatch(r"\d{1,2}", w)) and f_slide.startswith(w.zfill(2) + "-")


def _in_scope(w_slide, scope, whole_deck):
    if str(w_slide).strip().lower() == "deck":
        return whole_deck
    if scope is None:
        return True
    return any(_slide_matches(w_slide, s) for s in scope)


def _is_floor(check, floor):
    return any(check == f or check.startswith(f + ".") for f in floor)


# Families only one caller can judge: blind_crit.py verdict reads blind.*, plan_check.py reads
# plan.*. Every other caller skips them, so they are not reported stale where they cannot match.
FAMILIES = ("blind", "plan", "ambition")


def apply(deck_dir, ds, findings, scope=None, whole_deck=True, family=None):
    """Match the deck's waivers against `findings` (normalised dicts) and mark the waived ones
    (`waived: True`, `waiver: reason`). Returns the report; `extra_failures` is what the
    waivers file itself adds (over the cap, unreadable). `family="blind"` or `"plan"` reads
    only that family's waivers (FAMILIES); without it they are skipped, not reported stale."""
    st = settings(ds)
    entries, error = read(deck_dir)
    rep = {"file": os.path.join(deck_dir, FILE_NAME) if deck_dir and (entries or error) else None,
           "count": len(entries), "max": st["max"], "applied": [], "ignored": [], "stale": [],
           "out_of_scope": 0, "over_cap": False, "error": error, "extra_failures": 0,
           "waived_failures": 0}
    if error:
        rep["extra_failures"] = 1
        return rep
    if not entries:
        return rep
    for i, w in enumerate(entries):
        label = f"#{i + 1}"
        if not isinstance(w, dict):
            rep["ignored"].append({"waiver": w, "why": f"{label}: not an object"})
            continue
        check, slide = str(w.get("check") or "").strip(), str(w.get("slide") or "").strip()
        if next((f for f in FAMILIES if check.startswith(f + ".")), None) != family:
            continue
        target, reason = str(w.get("target") or "").strip(), str(w.get("reason") or "").strip()
        missing = [k for k, v in (("check", check), ("slide", slide), ("target", target), ("reason", reason)) if not v]
        if missing:
            rep["ignored"].append({"waiver": w, "why": f"{label}: missing {', '.join(missing)}"})
            continue
        if _is_floor(check, st["floor"]):
            rep["ignored"].append({"waiver": w, "why": f"{label}: {check} is a floor check and cannot be waived — fix it"})
            continue
        if len(reason) < st["min_reason"]:
            rep["ignored"].append({"waiver": w, "why": f"{label}: reason under {st['min_reason']} characters — say why the exception stands"})
            continue
        if len(target) < MIN_TARGET:
            rep["ignored"].append({"waiver": w, "why": f"{label}: target under {MIN_TARGET} characters"})
            continue
        if not _in_scope(slide, scope, whole_deck):
            rep["out_of_scope"] += 1
            continue
        tl = target.lower()
        hits = [f for f in findings
                if f["check"] == check and (_slide_matches(slide, f["slide"])
                                            or (slide.lower() == "deck" and f["slide"] == "deck"))
                and tl in f["text"].lower()]
        if not hits:
            rep["stale"].append({"waiver": w, "why": f"{label}: matches no {check} finding on {slide} — fixed? remove the waiver"})
            continue
        if len(hits) > 1:
            rep["ignored"].append({"waiver": w, "why": f"{label}: target matches {len(hits)} {check} findings on {slide} — name one"})
            continue
        f = hits[0]
        if f.get("waived"):
            rep["ignored"].append({"waiver": w, "why": f"{label}: that finding is already waived by an earlier entry"})
            continue
        f["waived"] = True
        f["waiver"] = reason
        rep["applied"].append({"check": check, "slide": f["slide"], "target": target, "reason": reason,
                               "by": w.get("by"), "finding": f["text"], "severity": f.get("severity", "FAIL")})
        if f.get("gating", f.get("severity") == "FAIL"):
            rep["waived_failures"] += 1
    if len(entries) > st["max"]:
        rep["over_cap"] = True
        rep["extra_failures"] += 1
    return rep


def format_report(rep, indent="  "):
    lines = []
    if not rep:
        return lines
    if rep.get("error"):
        lines.append(f"{indent}FAIL   waivers: {rep['error']}")
    for a in rep.get("applied", []):
        lines.append(f"{indent}WAIVED {a['check']} on {a['slide']}: {a['finding'][:110]}")
        lines.append(f"{indent}       reason: {a['reason']}" + (f" ({a['by']})" if a.get("by") else ""))
    for x in rep.get("ignored", []):
        lines.append(f"{indent}warn   waiver ignored — {x['why']}")
    for x in rep.get("stale", []):
        lines.append(f"{indent}warn   waiver stale — {x['why']}")
    if rep.get("over_cap"):
        lines.append(f"{indent}FAIL   too many waivers ({rep['count']} > {rep['max']}) — fix instead")
    return lines


def summary_line(rep):
    if not rep or not (rep.get("count") or rep.get("error")):
        return ""
    return (f"waivers: {len(rep.get('applied', []))} applied, {len(rep.get('ignored', []))} ignored, "
            f"{len(rep.get('stale', []))} stale ({rep.get('count', 0)}/{rep.get('max')} on record)")


def review_pill_html(deck_dir):
    """The deck-review page's top-bar pill: '' without waivers, else "N waivers on record" with
    every entry (check, slide, target, reason) in its tooltip; an unreadable file says so."""
    import html as _h
    entries, err = read(deck_dir)
    if err:
        return f' <span class="pill" title="{_h.escape(err)}">waivers.json unreadable</span>'
    rows = [w for w in entries if isinstance(w, dict)]
    if not rows:
        return ""
    tip = "\n".join(f"{w.get('check')} · {w.get('slide')} · \"{w.get('target')}\" — {w.get('reason')}"
                    for w in rows)
    return (f' <span class="pill" id="waiverPill" title="{_h.escape(tip)}">'
            f'{len(rows)} waiver{"s" if len(rows) != 1 else ""} on record</span>')
