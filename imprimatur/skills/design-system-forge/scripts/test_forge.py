#!/usr/bin/env python3
"""Tests for the forge's prose layer, surface rhythm, site / DESIGN.md probes, evidence tags
and fidelity diff — run from validate_all.sh.

  prose        pack_layers.check_prose: the three public packs are clean; a duplicate rule
               name, a citation of an undeclared rule, a shadow in the elevation ladder with
               banStructuralShadows on, a do without a don't are problems
  brief        pack_brief.py --no-templates surfaces the layer on every public pack within
               the designer budget (≤ 3.5 KB), names every rule; --prose prints it in full;
               a pack without the layer prints no Pack rules section
  surface      the public packs' declared surface maps cover every template; plan_check.py
               FAILs two adjacent dark slides on ACME and passes them apart; surface_map's
               classifier on known grounds
  evidence     DESIGN.md front matter -> every value inferred (third party); emit_pack.py tags
               tokens from the evidence, refuses an upgrade without new evidence, accepts one
               with it; PROVENANCE.md shows the tags and the count; verify_pack / audit_pack
               read the layers and audit catches a prose rule naming a dropped token
  fidelity     compare() on synthetic pages: self = match everywhere; a page with different
               words = match; a recoloured ground = drift; an erased block = missing; the
               ledger marks accepted rows and fixed rows
  browser      (skipped with --no-browser) probe_site.py on a local fixture site: roles,
               :root colours, type triples, the loaded @font-face, the gradient, the primary
               button, the four MISSING items; a pack emitted from it is ACCEPTED; fidelity_diff
               renders two local HTML slides (self + every-letter-changed = match; restyled =
               drift / missing)

No network: every fixture is local (evals/site-fixture, evals/fidelity-fixture) with inline CSS.

Usage:  python3 test_forge.py [--no-browser]
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FORGE = os.path.dirname(HERE)
PLUGIN = os.path.dirname(os.path.dirname(FORGE))
REPO = os.path.dirname(PLUGIN)
PACKS = [os.path.join(REPO, "packs", p) for p in ("acme", "game-studio", "minimalist")]
if not os.path.isdir(PACKS[0]):          # a published copy ships ACME as the default pack
    PACKS[0] = os.path.join(PLUGIN, "design-system")
SITE = os.path.join(FORGE, "evals", "site-fixture")
FID = os.path.join(FORGE, "evals", "fidelity-fixture")
sys.path.insert(0, HERE)
import pack_layers  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {str(detail)[:400]}" if detail and not ok else ""))


def run(args, env=None, cwd=None):
    e = dict(os.environ, **(env or {}))
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=600, env=e, cwd=cwd)


def manifest(pack):
    return json.load(open(os.path.join(pack, "design-system.json"), encoding="utf-8"))


def stems(pack):
    return sorted(f[:-5] for f in os.listdir(os.path.join(pack, "templates")) if f.endswith(".html"))


# ── prose ─────────────────────────────────────────────────────────────────────
def test_prose():
    for pack in PACKS:
        m = manifest(pack)
        p, w = pack_layers.check_prose(m)
        n = len(m["prose"]["namedRules"])
        check(f"prose: {os.path.basename(pack)} layer is clean ({n} named rules)", not p and 3 <= n <= 6, p + w)
    m = manifest(PACKS[0])
    check("prose: a pack without the layer has nothing to check",
          pack_layers.check_prose({k: v for k, v in m.items() if k != "prose"}) == ([], []))
    bad = copy.deepcopy(m)
    bad["prose"]["namedRules"].append(dict(bad["prose"]["namedRules"][0]))
    check("prose: duplicate rule name is a problem",
          any("two rules are named" in x for x in pack_layers.check_prose(bad)[0]))
    bad = copy.deepcopy(m)
    bad["prose"]["namedRules"][0]["enforcedBy"] = ["rules.noSuchRule"]
    check("prose: citing an undeclared rule is a problem",
          any("noSuchRule" in x for x in pack_layers.check_prose(bad)[0]))
    bad = copy.deepcopy(m)
    bad["prose"]["namedRules"][0]["enforcedBy"] = ["rules.requireFooterText"]  # off in ACME
    check("prose: citing a rule the pack turns off is a warning",
          any("turns OFF" in x for x in pack_layers.check_prose(bad)[1]))
    bad = copy.deepcopy(m)
    bad["prose"]["elevation"].append({"level": "floating", "build": "white card with a soft box-shadow"})
    check("prose: a shadow in the elevation ladder under banStructuralShadows is a problem",
          any("floating" in x for x in pack_layers.check_prose(bad)[0]))
    ok = copy.deepcopy(m)
    ok["prose"]["elevation"].append({"level": "flat2", "build": "no shadow, 1 px rule"})
    check("prose: 'no shadow' in a build is not a shadow", not pack_layers.check_prose(ok)[0])
    bad = copy.deepcopy(m)
    bad["prose"]["dos"].append({"do": "something"})
    check("prose: a do without a don't is a problem",
          any("dos[" in x for x in pack_layers.check_prose(bad)[0]))


# ── brief ─────────────────────────────────────────────────────────────────────
def test_brief():
    brief = os.path.join(PLUGIN, "scripts", "pack_brief.py")
    for pack in PACKS:
        r = run([brief, "--design-system", pack, "--no-templates"])
        names = [x["name"] for x in manifest(pack)["prose"]["namedRules"]]
        missing = [n for n in names if n not in r.stdout]
        check(f"brief: {os.path.basename(pack)} carries the prose layer in {len(r.stdout)} B (≤ 3584)",
              r.returncode == 0 and "## Pack rules" in r.stdout and not missing and len(r.stdout) <= 3584,
              f"{len(r.stdout)} B, missing {missing}")
        r = run([brief, "--design-system", pack, "--prose"])
        whys = [x["why"] for x in manifest(pack)["prose"]["namedRules"]]
        check(f"brief --prose: {os.path.basename(pack)} prints every rule with its why and enforcer",
              r.returncode == 0 and all(w in r.stdout for w in whys) and "[" in r.stdout, r.stdout[-300:])
    with tempfile.TemporaryDirectory() as tmp:
        bare = os.path.join(tmp, "bare")
        shutil.copytree(PACKS[0], bare)
        m = manifest(bare)
        m.pop("prose")
        json.dump(m, open(os.path.join(bare, "design-system.json"), "w"), indent=2)
        r = run([brief, "--design-system", bare, "--no-templates"])
        check("brief: a pack without the layer prints no Pack rules section",
              r.returncode == 0 and "Pack rules" not in r.stdout)
        r = run([brief, "--design-system", bare, "--prose"])
        check("brief --prose: a pack without the layer says not declared", "not declared" in r.stdout)


# ── surface rhythm ────────────────────────────────────────────────────────────
def test_surface():
    for pack in PACKS:
        p, _ = pack_layers.check_surface_rhythm(manifest(pack), stems(pack))
        check(f"surface: {os.path.basename(pack)} map covers every template", not p, p)
    m = manifest(PACKS[0])
    p, _ = pack_layers.check_surface_rhythm(m, stems(PACKS[0]) + ["99-new"])
    check("surface: a template missing from the map is a problem", any("99-new" in x for x in p))
    bad = copy.deepcopy(m)
    bad["surfaceRhythm"]["maxRun"] = {"neon": 1}
    check("surface: maxRun naming an undeclared mode is a problem",
          bool(pack_layers.check_surface_rhythm(bad)[0]))
    import surface_map
    calls = {"#1A1A1A": "dark", "#F5F5F5": "light", "#3355DD": "accent", "#D0D0D0": "tint", "#FFFFFF": "light"}
    got = {h: surface_map.classify(h) for h in calls}
    check("surface: classifier on known grounds", got == calls, got)

    plan = os.path.join(PLUGIN, "scripts", "plan_check.py")
    with tempfile.TemporaryDirectory() as tmp:
        def deck(templates):
            d = tempfile.mkdtemp(dir=tmp)
            rows = "\n".join(f"| {i} | {i:02d}-s.html | {t} | none | title | planned |"
                             for i, t in enumerate(templates, 1))
            open(os.path.join(d, "design-decisions.md"), "w").write(
                "## Slides\n\n| # | File | Template | Visual | Focal | Status |\n|---|---|---|---|---|---|\n"
                + rows + "\n")
            return d
        env = {"DECK_DESIGN_SYSTEM": PACKS[0]}
        r = run([plan, "--deck-dir", deck(["01-cover", "03-divider", "25-close", "06-title-body"]),
                 "--variance", "low"], env=env)
        check("plan_check: two adjacent dark ACME slides FAIL on surfaceRhythm.maxRun.dark",
              r.returncode == 1 and "surfaceRhythm.maxRun.dark" in r.stdout, r.stdout)
        r = run([plan, "--deck-dir", deck(["01-cover", "03-divider", "06-title-body", "25-close"]),
                 "--variance", "low"], env=env)
        check("plan_check: the same slides apart PASS", r.returncode == 0, r.stdout)
        r = run([plan, "--deck-dir", deck(["01-cover", "03-divider", "bespoke-x", "25-close"]),
                 "--variance", "low"], env=env)
        check("plan_check: a template the map does not know breaks a run", r.returncode == 0, r.stdout)


# ── evidence tags ─────────────────────────────────────────────────────────────
def emit(tmp, evidence, name):
    out = os.path.join(tmp, name)
    r = run([os.path.join(HERE, "emit_pack.py"), "--evidence", evidence,
             "--decisions", os.path.join(SITE, "decisions.json"), "--out", out, "--force"])
    return out, r


def test_evidence():
    with tempfile.TemporaryDirectory() as tmp:
        ev = os.path.join(tmp, "md.json")
        r = run([os.path.join(HERE, "probe_brand.py"), os.path.join(SITE, "DESIGN.md"), "--out", ev])
        e = json.load(open(ev)) if r.returncode == 0 else {}
        cols = e.get("colors", [])
        check("design-md: 5 distinct colours read (alias merged, non-colour skipped), all inferred",
              len(cols) == 5 and all(c["tag"] == "inferred" for c in cols)
              and e["source"].get("thirdParty"), r.stdout + r.stderr)
        check("design-md: 1.125rem read as 18 px; radii and spacing kept",
              sorted(t["px"] for t in e.get("type", [])) == [18.0, 56.0]
              and e.get("radii", {}).get("md") == "8px", e.get("type"))
        pack, r = emit(tmp, ev, "mdpack")
        m = manifest(pack) if r.returncode == 0 else {}
        tags = m.get("evidence", {}).get("colors", {})
        check("emit: from a DESIGN.md nothing is confirmed by the evidence alone",
              tags.get("blue", {}).get("tag") == "inferred" and tags.get("ink", {}).get("tag") == "inferred",
              r.stderr[-400:])
        check("emit: refuses an upgrade with no new evidence, says so",
              tags.get("faint", {}).get("tag") == "inferred" and "refused upgrade" in r.stderr, r.stderr[-300:])
        check("emit: accepts an upgrade that names its new evidence",
              tags.get("body", {}).get("tag") == "confirmed"
              and "new evidence" in tags.get("body", {}).get("source", ""))
        prov = open(os.path.join(pack, "PROVENANCE.md")).read() if r.returncode == 0 else ""
        c = m.get("evidence", {}).get("counts", {})
        check("emit: PROVENANCE.md shows the tag count and a tag per token",
              f"{c.get('confirmed')} confirmed · {c.get('observed')} observed · {c.get('inferred')} inferred" in prov
              and "| `fx-faint` | #999999 | inferred |" in prov, prov[:600])
        check("emit: hand-back prints the tag count", "evidence tags:" in r.stdout, r.stdout)
        check("emit: the third-party source is named in PROVENANCE.md", "third-party description" in prov)
        gaps = m.get("prose", {}).get("knownGaps", [])
        check("emit: known gaps derived from what the source lacks (logo, grid, floors, charts)",
              all(any(k in g.lower() for g in gaps) for k in ("logo", "slide grid", "type floors", "chart")), gaps)
        check("emit: drafted rules keep their evidence in PROVENANCE.md",
              "## Drafted rules and their evidence" in prov and "2 of 2 filled buttons" in prov)
        v = run([os.path.join(HERE, "verify_pack.py"), "--pack", pack, "--orchestrator", PLUGIN])
        check("verify: the emitted pack (prose + evidence tags) is ACCEPTED", v.returncode == 0, v.stdout[-600:])
        a = run([os.path.join(HERE, "audit_pack.py"), "--pack", pack])
        check("audit: the emitted pack has no drift", a.returncode == 0, a.stdout[-600:])
        mm = manifest(pack)
        mm["prose"]["namedRules"][0]["rule"] += " Never on fx-retired."
        mm["evidence"]["colors"]["gone"] = {"tag": "observed", "source": "x"}
        json.dump(mm, open(os.path.join(pack, "design-system.json"), "w"), indent=2)
        a = run([os.path.join(HERE, "audit_pack.py"), "--pack", pack])
        check("audit: a prose rule naming a token the config lacks is drift",
              a.returncode == 1 and "fx-retired" in a.stdout, a.stdout[-500:])
        check("audit: an evidence tag on a dropped token is drift", "gone" in a.stdout, a.stdout[-500:])
        v = run([os.path.join(HERE, "verify_pack.py"), "--pack", pack, "--orchestrator", PLUGIN])
        check("verify: evidence counts that disagree with the tags are a problem",
              v.returncode == 1 and "disagrees" in v.stdout, v.stdout[-600:])
    bad = {"evidence": {"colors": {"x": {"tag": "probable"}}}}
    check("evidence: an unknown tag is a problem", bool(pack_layers.check_evidence(bad)[0]))


# ── fidelity (no browser) ─────────────────────────────────────────────────────
def page(ground=(245, 245, 245), header=(26, 26, 26), card=True, words=0):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1280, 720), ground)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1280, 120], fill=header)
    for i in range(6):                       # lines of "text": bars of varying length
        ln = 420 + ((i * 37 + words * 53) % 90)
        d.rectangle([64, 200 + i * 40, 64 + ln, 216 + i * 40], fill=(61, 61, 61))
    if card:
        d.rectangle([680, 180, 1216, 540], fill=(255, 255, 255), outline=(208, 208, 208), width=2)
        d.rectangle([720, 230, 990 + (words * 11) % 30, 330], fill=(51, 85, 221))
    d.rectangle([0, 664, 1280, 720], fill=(51, 85, 221))
    return img


def test_fidelity():
    import fidelity_diff as fd
    canvas = (1280, 720)

    def verdicts(a, b):
        return {r["name"]: r["verdict"] for r in fd.compare(a, b, fd.DEFAULT_REGIONS, canvas)["regions"]}

    base = page()
    check("fidelity: a page against itself matches in every region",
          set(verdicts(base, base).values()) == {"match"}, verdicts(base, base))
    v = verdicts(base, page(words=3))
    check("fidelity: different words, same layout -> match", set(v.values()) == {"match"}, v)
    v = verdicts(base, page(header=(217, 119, 87)))
    check("fidelity: header band recoloured -> header drifts, the rest matches",
          v["header"] == "drift" and v["body-left"] == "match", v)
    v = verdicts(base, page(header=(245, 245, 245)))
    check("fidelity: header band gone (page colour) -> header missing", v["header"] == "missing", v)
    v = verdicts(base, page(card=False))
    check("fidelity: the card erased -> body-right missing", v["body-right"] == "missing", v)
    res = fd.compare(base, base.resize((1280, 960)), fd.DEFAULT_REGIONS, canvas)
    check("fidelity: an aspect mismatch is reported before pixels", res["shape"]["aspect_mismatch"])
    with tempfile.TemporaryDirectory() as tmp:
        r1 = dict(fd.compare(base, page(card=False), fd.DEFAULT_REGIONS, canvas), label="s1", source="a", candidate="b")
        rows = fd.write_report([r1], os.path.join(tmp, "r1"), None)
        open_rows = [r for r in rows if r["status"] == "open"]
        check("fidelity: the differs table numbers every non-matching region as open",
              open_rows and all(os.path.isfile(os.path.join(tmp, "r1", f))
                                for f in ("report.md", "contact-sheet.png", "ledger.json")), rows)
        led = json.load(open(os.path.join(tmp, "r1", "ledger.json")))
        led["s1::body-right"] = {"status": "accepted", "reason": "the template has no card; the source's card is an ad"}
        json.dump(led, open(os.path.join(tmp, "ledger.json"), "w"))
        r2 = dict(fd.compare(base, page(card=False), fd.DEFAULT_REGIONS, canvas), label="s1", source="a", candidate="b")
        rows = fd.write_report([r2], os.path.join(tmp, "r2"), os.path.join(tmp, "ledger.json"))
        acc = [r for r in rows if r["key"] == "s1::body-right"]
        check("fidelity: a ledger reason marks the row accepted",
              acc and acc[0]["status"] == "accepted" and "an ad" in acc[0]["reason"], rows)
        r3 = dict(fd.compare(base, base, fd.DEFAULT_REGIONS, canvas), label="s1", source="a", candidate="b")
        rows = fd.write_report([r3], os.path.join(tmp, "r3"), os.path.join(tmp, "r1", "ledger.json"))
        check("fidelity: a row open last time that matches now is marked fixed",
              rows and all(r["status"] == "fixed" for r in rows), rows)
        md = open(os.path.join(tmp, "r2", "report.md")).read()
        check("fidelity: report.md has per-region rows and the numbered differs table",
              "| body-right | missing |" in md and "## Differs from source" in md and "| 1 |" in md, md[:800])


# ── browser ───────────────────────────────────────────────────────────────────
def test_browser():
    with tempfile.TemporaryDirectory() as tmp:
        ev = os.path.join(tmp, "site.json")
        r = run([os.path.join(HERE, "probe_site.py"), os.path.join(SITE, "index.html"), "--out", ev])
        e = json.load(open(ev)) if r.returncode == 0 else {}
        by = {c["hex"]: c for c in e.get("colors", [])}
        check("site: probe ran on the local fixture", r.returncode == 0, r.stderr[-500:])
        check("site: every cluster tagged confirmed (computed style)",
              by and all(c["tag"] == "confirmed" for c in by.values()))
        roles = e.get("roles_observed", {})
        first = {k: (v[0]["hex"] if v else None) for k, v in roles.items()}
        check("site: colours ranked by role (background, text, border, accent)",
              first == {"background": "#F5F5F5", "text": "#1A1A1A", "border": "#D0D0D0", "accent": "#3355DD"},
              first)
        check("site: :root custom-property colours become the declared set",
              set(e.get("theme", {}).get("colors", {}).values()) == {"#3355DD", "#1A1A1A", "#F5F5F5"}
              and by.get("#3355DD", {}).get("snapped_to_theme"))
        trip = {(t["px"], t["lineHeight"], t["weight"]) for t in e.get("type_triples", [])}
        check("site: type triples (size / line-height / weight)",
              {(56, 64.0, "700"), (18, 28.0, "400"), (14, 20.0, "400")} <= trip, sorted(trip))
        faces = e.get("font_faces", [])
        check("site: the @font-face the page declares is listed with its load status",
              any(f["family"] == "Fixture Sans" and f["status"] in ("loaded", "error", "unloaded") for f in faces),
              faces)
        g = (e.get("gradients") or [{}])[0]
        check("site: the gradient parsed with its stops", [s["hex"] for s in g.get("stops", [])] == ["#3355DD", "#1A7F37"]
              and g.get("angle") == 90.0, g)
        btn = e.get("site", {}).get("anchors", {}).get("primaryButton") or {}
        check("site: the primary button's computed style is recorded",
              btn.get("background") == "rgb(51, 85, 221)" and btn.get("borderRadius") == "8px", btn)
        check("site: logo rules, slide grid, type floors and chart colours flagged missing",
              [m["item"] for m in e.get("missing", [])] ==
              ["logo usage rules", "slide grid", "type floors at slide canvas size", "chart colours"])
        pack, r = emit(tmp, ev, "sitepack")
        m = manifest(pack) if r.returncode == 0 else {}
        tags = m.get("evidence", {}).get("colors", {})
        check("emit from site: observed site colours are confirmed, an unseen one inferred",
              tags.get("blue", {}).get("tag") == "confirmed" and tags.get("green", {}).get("tag") == "confirmed"
              and tags.get("faint", {}).get("tag") == "inferred", tags)
        v = run([os.path.join(HERE, "verify_pack.py"), "--pack", pack, "--orchestrator", PLUGIN])
        check("verify: the pack forged from the site is ACCEPTED", v.returncode == 0, v.stdout[-600:])

        import fidelity_diff as fd
        import forge_render as fr
        a, b = os.path.join(FID, "slide-a.html"), os.path.join(FID, "slide-b.html")
        with fr.Renderer() as rr:
            ia = fr.load_image(a, (1280, 720), rr)
            im = fr.load_image(a, (1280, 720), rr, fd.MUTATE_TEXT_JS)
            ib = fr.load_image(b, (1280, 720), rr)
        v = {x["name"]: x["verdict"] for x in fd.compare(ia, ia, fd.DEFAULT_REGIONS, (1280, 720))["regions"]}
        check("fidelity html: a slide against itself matches", set(v.values()) == {"match"}, v)
        v = {x["name"]: x["verdict"] for x in fd.compare(ia, im, fd.DEFAULT_REGIONS, (1280, 720))["regions"]}
        check("fidelity html: every letter changed still matches", set(v.values()) == {"match"}, v)
        v = {x["name"]: x["verdict"] for x in fd.compare(ia, ib, fd.DEFAULT_REGIONS, (1280, 720))["regions"]}
        check("fidelity html: restyled slide -> header drifts, card and footer strip missing",
              v["header"] == "drift" and v["footer"] == "missing" and v["body-right"] == "missing"
              and v["body-left"] == "match", v)
        r = run([os.path.join(HERE, "fidelity_diff.py"), "--source", a, "--candidate", b, "--size", "1280x720",
                 "--out", os.path.join(tmp, "fid")])
        check("fidelity cli: report written, exit 0 (a report, not a gate)",
              r.returncode == 0 and os.path.isfile(os.path.join(tmp, "fid", "report.md")), r.stdout + r.stderr)
        r = run([os.path.join(HERE, "fidelity_diff.py"), "--source", a, "--candidate", b, "--size", "1280x720",
                 "--out", os.path.join(tmp, "fid2"), "--fail-on-open"])
        check("fidelity cli: --fail-on-open exits 1 while rows are open", r.returncode == 1, r.stdout)


def main():
    no_browser = "--no-browser" in sys.argv
    test_prose()
    test_brief()
    test_surface()
    test_evidence()
    test_fidelity()
    if no_browser:
        print("SKIP  browser tests (--no-browser): probe_site.py, rendered fidelity")
    else:
        test_browser()
    n, ok = len(results), sum(results)
    print(f"{ok}/{n} passed")
    sys.exit(0 if ok == n else 1)


if __name__ == "__main__":
    main()
