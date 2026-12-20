#!/usr/bin/env python3
"""Tests for the art-direction step and the ambition measure (ambition_score.py, `check art`,
`check deck`).

No browser:
  - containment: a slide copied from its template scores 1.0 whatever slots it deleted; a
    rebuilt slide scores low
  - the verdict per slide (bespoke / device / plain / bare template) at the thresholds
  - `check art`: a whole art-direction.md passes; no file, no per-slide section, a slide with no
    entry, an entry with no `Eye:`, a visual system with no motif / vocabulary / colour / forbidden,
    an oversized file each FAIL naming what is missing
  - `check deck` on a deck without art-direction.md does not measure ambition (a warning)
With a browser (the active pack's own templates, so it holds for every pack):
  - six templates copied verbatim → six bare templates → FAIL
  - four of them given a drawing of their own → two bare of six (≤ ⅓) → PASS
  - a type treatment larger than the template sets is a device, not a bare template
  - the owner's waiver (ambition.bare) takes a slide out of the count, printed WAIVED
  - `check deck` with art-direction.md on the bare deck FAILs naming ambition, and records it
Optional calibration (IMPRIMATUR_AMBITION_CALIBRATION="<rejected deck>:<accepted deck>", two deck
folders of the same deck on the house pack): the rejected first pass FAILs, the accepted final
PASSes.

    python3 scripts/test_ambition_score.py [--no-browser]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import ambition_score as amb  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
SCRIPT = os.path.join(HERE, "ambition_score.py")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-400:]}"))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ── no browser ───────────────────────────────────────────────────────────────────────────────
def test_structure(tmp):
    tmpl = os.path.join(tmp, "t.html")
    write(tmpl, '<html><body><div id="slide" class="bg-white"><h1 class="t">T</h1>'
                '<div class="card a"><p class="x">1</p></div><div class="card a"><p class="x">2</p></div>'
                '<div class="card a"><p class="x">3</p></div><svg><rect/><rect/></svg></div></body></html>')
    filled = os.path.join(tmp, "f.html")
    write(filled, '<html><body><div id="slide" class="bg-white"><h1 class="t">Our claim</h1>'
                  '<div class="card a"><p class="x">only one card kept</p></div></div></body></html>')
    rebuilt = os.path.join(tmp, "r.html")
    write(rebuilt, '<html><body><div id="slide" class="bg-white"><h1 class="t">Our claim</h1>'
                   '<div class="grid z"><span class="q">a</span><span class="q">b</span><span class="w">c</span></div>'
                   '<svg><circle/><circle/><line/></svg></div></body></html>')
    t, f, r = amb.structure(tmpl), amb.structure(filled), amb.structure(rebuilt)
    check("containment: a template with slots deleted is still all template (1.0)",
          amb.containment(f["sigs"], t["sigs"]) == 1.0, (f["sigs"], t["sigs"]))
    c = amb.containment(r["sigs"], t["sigs"])
    check("containment: a rebuilt body scores low", c < 0.5, c)
    check("the svg's descendants are folded into its histogram, not the element list",
          t["svgs"] == [Counter({"rect": 2})] and "rect." not in t["sigs"], t)
    check("an svg with the template's histogram is the template's; another is not",
          amb.svg_is_template(Counter({"rect": 2}), t["svgs"])
          and not amb.svg_is_template(Counter({"circle": 2, "line": 1}), t["svgs"]))


def m(**kw):
    base = {"bespoke_canvas": 0.0, "chart": False, "max_type": 48, "template_max_type": 48, "canvas_h": 1080,
            "bespoke_ink": 0.0, "similarity": 0.9}
    base.update(kw)
    return base


def test_classify():
    check("verdict: the template with no drawing and no device → bare template",
          amb.classify(m())[0] == "bare template")
    check("verdict: its own drawing is ≥ the bespoke-ink share → bespoke",
          amb.classify(m(bespoke_ink=amb.BARE_INK, bespoke_canvas=0.05))[0] == "bespoke")
    check("verdict: a small drawn element (≥ the canvas share) → device",
          amb.classify(m(bespoke_ink=0.05, bespoke_canvas=amb.DEVICE_INK))[0] == "device")
    check("verdict: type larger than the template's AND ≥ 11 % of the canvas → device (large type)",
          amb.classify(m(max_type=168))[1].startswith("large type"))
    check("verdict: type larger than the template's but small on the canvas → no device",
          amb.classify(m(max_type=92))[0] == "bare template")
    check("verdict: a chart the template does not have → device (data mark)",
          amb.classify(m(chart=True)) == ("device", "data mark"))
    check("verdict: rebuilt structure, no drawing, no device → plain (a WARN, not the FAIL count)",
          amb.classify(m(similarity=amb.BARE_SIMILARITY - 0.01))[0] == "plain")


ART_GOOD = """# Art direction: test deck

## 1 · Visual system
**Motif.** One time rule; every slide is that rule at another zoom.
**Vocabulary.**
- people → upright capsules 28 wide, filled = staying, outline = leaving
**Colour roles.** accent = the new way; muted = the old way; decision colour = a person signs.
**Forbidden.** No icons, no shadows, no card grids where the message has a shape.

## 3 · Per slide
**01 cover, night.** The rule under the title, the end dot rising out of the glow; the template's title block stays. Eye: title → dot.
**02 clock, night.** Eleven capsules on the rule, six hollow under one bracket; drop the eyebrow and the stat cards. Eye: 6 of 11 → hollow marks.
"""


def art_deck(tmp, name, text, n=2):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "deck-state.json"), "w") as f:
        json.dump({"slides": [{"n": i, "file": f"{i:02d}-s.html"} for i in range(1, n + 1)]}, f)
    if text is not None:
        write(os.path.join(d, "art-direction.md"), text)
    return d


def test_art(tmp):
    d = art_deck(tmp, "art-good", ART_GOOD)
    check("check art: a whole art direction passes", gates.art_problems(d) == [], gates.art_problems(d))
    p = gates.art_problems(art_deck(tmp, "art-none", None))
    check("check art: no art-direction.md → FAIL naming the step", p and "4art" in p[0], p)
    p = gates.art_problems(art_deck(tmp, "art-noper", ART_GOOD.replace("## 3 · Per slide", "## 3 · Slides")))
    check("check art: no per-slide section → FAIL", p and "per-slide" in p[-1], p)
    p = gates.art_problems(art_deck(tmp, "art-missing", ART_GOOD, n=3))
    check("check art: a slide of the plan with no entry → FAIL naming it", any("slide 03" in x for x in p), p)
    p = gates.art_problems(art_deck(tmp, "art-eye", ART_GOOD.replace("Eye: 6 of 11 → hollow marks.", "")))
    check("check art: an entry that does not say where the eye lands → FAIL", any("slide 02" in x and "Eye" in x for x in p), p)
    p = gates.art_problems(art_deck(tmp, "art-system", ART_GOOD.replace("**Motif.** One time rule; every slide is that rule at another zoom.\n", "")
                                    .replace("**Forbidden.** No icons, no shadows, no card grids where the message has a shape.\n", "")))
    check("check art: a visual system with no motif and nothing forbidden → FAIL naming both",
          any("motif" in x for x in p) and any("forbidden" in x for x in p), p)
    p = gates.art_problems(art_deck(tmp, "art-big", ART_GOOD + "x" * gates.ART_MAX))
    check("check art: a file over the cap → FAIL (every designer reads it whole)", any("cap" in x for x in p), p)
    rows = ART_GOOD.replace("**02 clock", "- 24 months of runway, then the cliff.\n**02 clock")
    p = gates.art_problems(art_deck(tmp, "art-bullet", rows))
    check("check art: a bullet that starts with a number is not read as a slide entry", p == [], p)
    r = subprocess.run([sys.executable, CLI, "check", "art", "--deck-dir", art_deck(tmp, "art-cli", ART_GOOD), "--json"],
                       capture_output=True, text=True)
    try:
        out = json.loads(r.stdout)
    except ValueError:
        out = {"raw": r.stdout + r.stderr}
    check("imprimatur check art: PASS, recorded as gates.art", r.returncode == 0 and out.get("ok")
          and json.load(open(os.path.join(tmp, "art-cli", "deck-state.json")))["gates"]["art"]["pass"] is True, out)


# ── with a browser ───────────────────────────────────────────────────────────────────────────
def drawing():
    """A drawing no template has (bars, dots, a baseline), in the pack's own colours, three roles
    so that it reads on any canvas (a template's canvas may be the accent itself, 2026-12-19)."""
    import ds_config
    ds = ds_config.load()
    bar = ds.color("accent") or ds.color("primary") or "currentColor"
    dot = ds.color("ink") or "currentColor"
    rim = ds.color("white") or ds.color("surface") or ds.color("tint") or "currentColor"
    return ('<svg data-test-drawing="1" style="position:absolute;left:880px;top:260px;z-index:60" width="900" '
            'height="560" viewBox="0 0 900 560">' + "".join(
                f'<rect x="{20 + 70 * k}" y="{540 - 40 * k}" width="48" height="{40 * k}" fill="{bar}" '
                f'stroke="{rim}" stroke-width="6"/>' for k in range(1, 13)) + "".join(
                f'<circle cx="{44 + 70 * k}" cy="{520 - 40 * k}" r="14" fill="{dot}" stroke="{rim}" stroke-width="4"/>'
                for k in range(1, 12))
            + f'<line x1="0" y1="545" x2="900" y2="545" stroke="{dot}" stroke-width="6"/></svg>')


def pack_deck(tmp, name, n=6):
    """n of the active pack's templates, copied verbatim into a scratch deck (the smallest ones:
    the world maps are 800 KB)."""
    import ds_config
    ds = ds_config.load()
    d = os.path.join(tmp, name)
    os.makedirs(d)
    if os.path.isdir(ds.fonts_dir):
        shutil.copytree(ds.fonts_dir, os.path.join(d, "fonts"))
    stems = sorted(ds.template_stems(), key=lambda s: os.path.getsize(os.path.join(ds.templates_dir, s + ".html")))
    picks = sorted(stems[:n])
    rows = []
    for k, stem in enumerate(picks, 1):
        name_k = f"{k:02d}-{stem[3:] if stem[:2].isdigit() else stem}.html"
        shutil.copy(os.path.join(ds.templates_dir, stem + ".html"), os.path.join(d, name_k))
        rows.append({"n": k, "file": name_k, "template": stem, "status": "written"})
    with open(os.path.join(d, "deck-state.json"), "w") as f:
        json.dump({"design_system": ds.root, "slides": rows}, f, indent=1)
    return d, rows


def add_to_slide(path, html):
    with open(path, encoding="utf-8") as f:
        s = f.read()
    i = s.find('id="slide"')
    j = s.find(">", i) + 1
    with open(path, "w", encoding="utf-8") as f:
        f.write(s[:j] + html + s[j:])


def score(d):
    r = subprocess.run([sys.executable, SCRIPT, "--deck-dir", d, "--json"], capture_output=True, text=True, timeout=900)
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        return r.returncode, {"raw": (r.stdout + r.stderr)[-600:]}


def test_render(tmp):
    d, rows = pack_deck(tmp, "bare")
    rc, r = score(d)
    labels = [s.get("label") for s in r.get("slides", [])]
    check(f"six templates of the active pack copied verbatim → six bare templates → FAIL (exit 1)",
          rc == 1 and r.get("pass") is False and labels == ["bare template"] * 6, (rc, labels, r.get("raw")))
    sims = [s.get("similarity") for s in r.get("slides", [])]
    check("…each one 1.0 its template, none of its ink its own drawing",
          all(x == 1.0 for x in sims) and all(s.get("bespoke_ink", 1) < amb.BARE_INK for s in r.get("slides", [])),
          r.get("slides"))

    for row in rows[:4]:
        add_to_slide(os.path.join(d, row["file"]), drawing())
    rc, r = score(d)
    labels = [s.get("label") for s in r.get("slides", [])]
    # (bespoke, or a device where the template's own ink is heavy: the house panel divider is 55 %
    # ink, the drawing 11.9 % of it, one grade under bespoke — either way not a bare template)
    check("four given a drawing of their own → drawn (bespoke or device); two bare of six (≤ ⅓) → PASS (exit 0)",
          rc == 0 and r.get("pass") is True and all(x in ("bespoke", "device") for x in labels[:4])
          and labels.count("bespoke") >= 3 and len(r.get("bare", [])) == 2,
          (rc, labels, r.get("raw")))

    tmax = (r.get("slides") or [{}] * 6)[4].get("template_max_type") or 100
    size = round(max(1.3 * tmax, 0.16 * 1080))
    big = (f'<p style="position:absolute;left:80px;top:640px;z-index:60;font-size:{size}px;line-height:1;margin:0">'
           '€38 M</p>')
    add_to_slide(os.path.join(d, rows[4]["file"]), big)
    rc, r = score(d)
    s5 = (r.get("slides") or [{}] * 6)[4]
    check(f"a type treatment larger than its template sets ({size} px) → device, not a bare template",
          s5.get("label") == "device" and (s5.get("device") or "").startswith("large type"), s5)

    with open(os.path.join(d, "waivers.json"), "w") as f:
        json.dump([{"check": "ambition.bare", "slide": rows[5]["file"], "target": "bare template",
                    "reason": "the owner keeps the pack's closing slide exactly as the pack draws it", "by": "owner"}], f)
    rc, r = score(d)
    s6 = (r.get("slides") or [{}] * 6)[5]
    check("the owner's waiver (ambition.bare) takes the slide out of the count, printed WAIVED",
          s6.get("waived") and r.get("bare") == [] and any("WAIVED" in w for w in r.get("waivers") or []), r)

    d2, _ = pack_deck(tmp, "bare-gate", n=3)
    import gates as g
    rc_no = g.ambition_check(d2)
    check("check deck without art-direction.md: ambition not measured, said as a warning",
          rc_no[0] == [] and any("not measured" in w for w in rc_no[1]), rc_no)
    write(os.path.join(d2, "art-direction.md"), ART_GOOD)
    problems, _ = g.ambition_check(d2)
    st = json.load(open(os.path.join(d2, "deck-state.json")))
    check("check deck with art-direction.md on a bare deck: an ambition FAIL naming the slides, recorded",
          problems and problems[0].startswith("ambition:") and "art-direction.md" in problems[0]
          and st.get("gates", {}).get("ambition", {}).get("pass") is False, (problems, st.get("gates")))


def test_calibration():
    spec = os.environ.get("IMPRIMATUR_AMBITION_CALIBRATION")
    if not spec or ":" not in spec:
        print("SKIP  calibration (set IMPRIMATUR_AMBITION_CALIBRATION=<rejected deck>:<accepted deck>)")
        return
    first, final = spec.split(":", 1)
    rc1, r1 = score(first)
    rc2, r2 = score(final)
    check(f"calibration: the rejected first pass FAILs ({len(r1.get('bare', []))} bare of {r1.get('n')})",
          rc1 == 1, r1.get("bare"))
    check(f"calibration: the accepted final PASSes ({len(r2.get('bare', []))} bare of {r2.get('n')})",
          rc2 == 0, r2.get("bare"))


def main():
    no_browser = "--no-browser" in sys.argv
    with tempfile.TemporaryDirectory(prefix="imprimatur-ambition-") as tmp:
        test_structure(tmp)
        test_classify()
        test_art(tmp)
        if no_browser:
            print("SKIP  render (--no-browser)")
        else:
            test_render(tmp)
            test_calibration()
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
