#!/usr/bin/env python3
"""Command-line and planning contracts the example decks found broken (2026-12-14). No browser.

Each test is one defect, run on a scratch deck in a temporary folder:

  choreograph_bare_files   `choreograph.py --deck-dir D --files 02-x.html`, run from another
                           folder, finds the slide in D (motion.md § Overrides tells you to run
                           exactly that form; it resolved the name against the cwd).
  motion_block_stems       the forge's default motion block keys templateOverrides to the pack's
                           own cover and divider stems (templateRoles, else the stems), never to
                           a template the pack does not have; a forged pack carries templateRoles.
  calm_cuts                premium plans and plays a push for a push-depth and a crossfade for a
                           whip-pan (the brief's `new-act` / `but`, a template override, the
                           deck-state cut, the cuts assemble_deck.py writes); corporate keeps them.
  export_record            `imprimatur export` records the file in deck-metadata.json → exports
                           once it verified (or --no-verify), every run in export_runs, and keeps
                           what the metadata held (stub exporter and verifier, no browser).
  blind_files              `blind_crit.py render --files` takes a comma-separated list, and a name
                           that is not a slide of the deck stops the run before anything renders.
  owner_claims             an audit report that says the owner accepted something the deck folder
                           does not record fails `check audits`; a waiver on record backs it; the
                           audit briefs say so.
  motion_lock              a choreograph.py run waits for another run on the same deck and gives
                           up with nothing written (motion/.lock); the lock is free once let go.
  emphasis_brief           the brief's Emphasis: never resolves to an element that holds other
                           planned beats (it resolves to the one inside it the brief names), words
                           like "the" do not make the title the emphasis, and "The title" is the title.
  scene_keep_empty         a director scene's `"keep": []` keeps no auto beat (it kept the defaults).
  assemble_title           index.html and deck-metadata.json carry one title (the brief's H1 when
                           deck-state names none; a --title once given stays).
  motion_block_effects     the forge's default motion block allows lines-mask and wipe-down.
  motion_block_bar         its `bar` role also matches a bar drawn as an HTML box.
  hero_still               hero_still.py puts an image in the slide's data-hero-still slot as a
                           data: URI under the pack's cap (the designer did it by hand).
  one_third_group          the 1/3 rule holds inside one group (six cards, energetic stagger).
  count_in_budget          a count-up ends inside the slide's budget.

Usage:  python3 scripts/test_engine_cli.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {str(detail)[-600:]}" if detail and not ok else ""))


def run(script, *args, cwd=None, env=None):
    p = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True,
                       cwd=cwd, env=env, timeout=300)
    return p.returncode, p.stdout + p.stderr


def scratch_deck(tmp, name, files=("02-x.html",), state=None):
    deck = os.path.join(tmp, name)
    os.makedirs(deck)
    for f in files:
        open(os.path.join(deck, f), "w").write("<html><head></head><body><div id=\"slide\"><h1>x</h1></div></body></html>")
    json.dump(state if state is not None else {"deck": name, "motion": {"enabled": True},
                                               "slides": [{"n": int(f[:2]), "file": f} for f in files]},
              open(os.path.join(deck, "deck-state.json"), "w"))
    return deck


def test_choreograph_bare_files(tmp):
    deck = scratch_deck(tmp, "bare-files")
    elsewhere = os.path.join(tmp, "elsewhere")
    os.makedirs(elsewhere)
    rc, out = run("choreograph.py", "--deck-dir", deck, "--files", "02-x.html", "--check", cwd=elsewhere)
    check("choreograph --files <bare name> from another folder finds the slide in --deck-dir",
          rc == 0 and "no such file" not in out, out)
    rc, out = run("choreograph.py", "--deck-dir", deck, "--files", "09-none.html", "--check", cwd=elsewhere)
    check("choreograph --files <a name in neither place> still says no such file", rc != 0 and "no such file" in out, out)


def test_motion_block_stems(tmp):
    sys.path.insert(0, os.path.join(PLUGIN, "skills", "design-system-forge", "scripts"))
    import emit_pack
    import archetypes
    try:
        m = emit_pack.default_motion_block("gs", ["eyebrow", "title"], None,
                                           stems=["01-title", "02-section", "05-quote", "08-closing"],
                                           template_roles={"cover": ["01-title"], "breather": ["02-section", "05-quote"]})
    except TypeError as e:
        check("motion block: default_motion_block takes the pack's stems and templateRoles", False, e)
        return
    ov = m.get("templateOverrides") or {}
    check("motion block: overrides name only templates the pack has", set(ov) <= {"01-title", "02-section", "05-quote", "08-closing"}, ov)
    check("motion block: the declared cover opens on a hard cut", ov.get("01-title", {}).get("transition_in") == "none", ov)
    check("motion block: the section divider takes the short budget", ov.get("02-section", {}).get("budgetMs") == 1200, ov)
    m = emit_pack.default_motion_block("gs", [], None, stems=["01-cover", "03-divider", "04-body"])
    ov = m.get("templateOverrides") or {}
    check("motion block: without templateRoles the stems decide (01-cover, 03-divider)",
          set(ov) == {"01-cover", "03-divider"}, ov)
    forged = [a[0] for a in archetypes.ARCHETYPES]
    roles = archetypes.template_roles()
    ov = emit_pack.motion_template_overrides(forged, roles)
    check("motion block: a forged pack's overrides are its own 01-cover and 02-section, with templateRoles",
          set(ov) == {"01-cover", "02-section"} and all(set(v) <= set(forged) for v in roles.values()), (ov, roles))


def test_calm_cuts(tmp):
    import choreograph
    import assemble_deck
    prem, corp, ener = (choreograph.language_of({"personality": p}) for p in ("premium", "corporate", "energetic"))
    got = {t: choreograph.calm_transition(t, prem) for t in ("whip-pan", "push-depth", "zoom-blur", "push", "crossfade", "light-leak")}
    check("calm cuts: premium takes a crossfade for a whip-pan and a push for a push-depth",
          got["whip-pan"] == "crossfade" and got["push-depth"] == "push", got)
    check("calm cuts: premium keeps push, crossfade, light-leak; a zoom is still a crossfade",
          got["push"] == "push" and got["crossfade"] == "crossfade" and got["light-leak"] == "light-leak"
          and got["zoom-blur"] == "crossfade", got)
    check("calm cuts: corporate keeps whip-pan and push-depth; energetic keeps its zoom",
          choreograph.calm_transition("whip-pan", corp) == "whip-pan" and choreograph.calm_transition("push-depth", corp) == "push-depth"
          and choreograph.calm_transition("zoom-blur", ener) == "zoom-blur")
    links = {k: choreograph.calm_transition(choreograph.LINK_TRANSITIONS[k], prem) for k in ("but", "new-act")}
    check("calm cuts: the Link words reach premium as a crossfade (but) and a push (new-act)",
          links == {"but": "crossfade", "new-act": "push"}, links)

    class DS:
        def motion_enabled(self):
            return True

        def motion(self):
            return {"personality": "premium", "transition": {"type": "whip-pan"}}
    deck = scratch_deck(tmp, "calm-cuts", files=("01-a.html", "02-b.html", "03-c.html"))
    os.makedirs(os.path.join(deck, "motion"))
    json.dump({"transitions": {"02-b.html": "push-depth", "03-c.html": "whip-pan"}},
              open(os.path.join(deck, "motion", "motion.json"), "w"))
    st = assemble_deck.motion_settings({"motion": {"enabled": True}}, deck, DS())
    check("calm cuts: assemble_deck.py writes the calm cuts for a premium deck (default and per slide)",
          st["transition"]["type"] == "crossfade" and st["transitions"] == {"02-b.html": "push", "03-c.html": "crossfade"}, st)


def test_export_record(tmp):
    import export_cmd
    skills = os.path.join(tmp, "stub-skills")
    for fmt, (exp, ver, _flag) in export_cmd.FORMATS.items():
        for rel, body in ((exp, "import sys; a = sys.argv; open(a[a.index('--output') + 1], 'w').write('x' * 10)"),
                          (ver, "import os, sys; sys.exit(int(os.environ.get('STUB_VERIFY_RC', '0')))")):
            os.makedirs(os.path.dirname(os.path.join(skills, rel)), exist_ok=True)
            open(os.path.join(skills, rel), "w").write(body)
    deck = scratch_deck(tmp, "export-record")
    json.dump({"title": "T", "exports": {"pdf": "old.pdf"}}, open(os.path.join(deck, "deck-metadata.json"), "w"))
    real = export_cmd.SKILLS
    export_cmd.SKILLS = skills
    try:
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            rc = export_cmd.main(["html", "--deck-dir", deck, "--output", os.path.join(deck, "out.html")])
        meta = json.load(open(os.path.join(deck, "deck-metadata.json")))
        check("export record: a verified HTML export is recorded under exports.html (relative), the PDF entry kept",
              rc == 0 and (meta.get("exports") or {}).get("html") == "out.html" and meta["exports"].get("pdf") == "old.pdf"
              and meta.get("title") == "T", meta)
        check("export record: export_runs.html carries size, verdict and time",
              ((meta.get("export_runs") or {}).get("html") or {}).get("verify") == "PASS"
              and meta["export_runs"]["html"].get("bytes") == 10 and meta["export_runs"]["html"].get("at"), meta)
        os.environ["STUB_VERIFY_RC"] = "1"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = export_cmd.main(["pptx", "--deck-dir", deck, "--output", os.path.join(deck, "out.pptx")])
        meta = json.load(open(os.path.join(deck, "deck-metadata.json")))
        check("export record: a file that failed its verify is not under exports, only in export_runs",
              rc == 1 and "pptx" not in (meta.get("exports") or {}) and ((meta.get("export_runs") or {}).get("pptx") or {}).get("verify") == "FAIL", meta)
    finally:
        export_cmd.SKILLS = real
        os.environ.pop("STUB_VERIFY_RC", None)


def test_blind_files(tmp):
    import blind_crit
    deck = scratch_deck(tmp, "blind-files", files=("01-a.html", "02-b.html", "03-c.html"))
    slides = blind_crit.deck_slides(deck)
    pick = getattr(blind_crit, "wanted_slides", None)
    if pick is None:
        check("blind files: blind_crit.py reads a --files list (wanted_slides)", False, "no wanted_slides")
    else:
        for files in (["01-a.html,03-c.html"], ["01-a.html,", "03-c.html"], ["01-a.html, 03-c.html"], [deck + "/01-a.html", "03-c.html"]):
            got, unknown = pick(files, slides)
            check(f"blind files: --files {' '.join(files)!r} asks for 01 and 03", got == {"01-a.html", "03-c.html"} and not unknown, (got, unknown))
    rc, out = run("blind_crit.py", "render", "--deck-dir", deck, "--files", "01-a.html,09-z.html")
    check("blind files: a name that is no slide of the deck stops the run, named, before any render",
          rc == 2 and "09-z.html" in out and "not a slide" in out and not os.path.isdir(os.path.join(deck, "blind")), out)


def test_owner_claims(tmp):
    rc, _ = run("owner_claims.py", "--help")
    if rc != 0:
        check("owner claims: owner_claims.py exists", False, "no owner_claims.py")
    else:
        import owner_claims
        said = {t: owner_claims.is_claim(t) for t in (
            "Cover title runs to three lines; already accepted by the owner.",
            "| 01 | Title length | FAIL | 3 lines (designer deviation, accepted by the owner) |",
            "The user approved the storyline.", "Owner accepts this deviation.",
            "No waiver needed because the owner approved it.", "The owner decided to keep it.",
            "Owner decides to keep it.")}
        open_ = {t: owner_claims.is_claim(t) for t in (
            "The owner can waive this rule (plan.cadence).", "Ask the owner to accept or reject the deviation.",
            "Not accepted by the owner yet: route to the designer.", "Report it for the owner's decision.",
            "Designer deviation on 01: title three lines; owner to decide.",
            "Owner decides: add a waiver, or set the line.",
            "Nothing in the folder shows the owner approved it.")}
        check("owner claims: a stated acceptance is a claim", all(said.values()), said)
        check("owner claims: an open, asked-for or denied decision is not", not any(open_.values()), open_)
        # a pack's own term is not a decision: the house pack names its accent role the decision colour
        house = json.load(open(os.path.join(PLUGIN, "design-system", "design-system.json"), encoding="utf-8"))
        terms = owner_claims.pack_terms(data=house) if hasattr(owner_claims, "pack_terms") else []
        term_ok = "decision colour" in terms and not owner_claims.is_claim("owner purple matches the locked decision colour", terms)
        real = {t: owner_claims.is_claim(t, terms) if terms else False for t in (
            "The owner accepted the decision colour on slide 4.",
            "owner purple matches the locked decision colour; the owner approved it.",
            "Cover title runs to three lines; already accepted by the owner.")}
        check("owner claims: a pack's own role/term name (the house pack's decision colour) is not read as an owner decision",
              term_ok, terms[:6])
        check("owner claims: a real owner claim beside a pack term is still a claim", all(real.values()), real)
        check("owner claims: with no pack term to blank, the decision-word sentence is still caught (blanking is the pack's, not a looser rule)",
              owner_claims.is_claim("owner purple matches the locked decision colour"))
    deck = scratch_deck(tmp, "owner-claims", files=("01-cover.html", "02-x.html"))
    report = ("| # | Check | Verdict | Note |\n|---|---|---|---|\n"
              "| 01 | Title length | PASS | three lines; the designer's deviation, already accepted by the owner |\n")

    def audit(waived):
        if waived:
            json.dump([{"check": "linebreak.straggler", "slide": "01-cover.html", "target": "cover",
                        "reason": "the owner wants the full client name on the cover", "by": "owner"}],
                      open(os.path.join(deck, "waivers.json"), "w"))
        run("gates.py", "audits", "--deck-dir", deck, "--begin")
        os.makedirs(os.path.join(deck, "audits"), exist_ok=True)
        open(os.path.join(deck, "audits", "brand-audit.md"), "w").write(report)
        return run("gates.py", "audits", "--deck-dir", deck)

    rc, out = audit(False)
    check("owner claims: `check audits` FAILs a saved report that states an owner acceptance not on record, naming it",
          rc == 1 and "audits/brand-audit.md" in out and "accepted by the owner" in out, out)
    rc, out = audit(True)
    check("owner claims: the same report passes once waivers.json holds the owner's decision for that slide", rc == 0, out)
    briefs = {r: "No owner decision you cannot point at" in open(os.path.join(PLUGIN, "roles", r + ".md")).read()
              for r in ("brand-audit", "design-crit", "motion-crit")}
    check("owner claims: the audit role briefs forbid an owner decision that is not on record", all(briefs.values()), briefs)


def test_motion_lock(tmp):
    import choreograph
    deck = scratch_deck(tmp, "motion-lock")
    mdir = os.path.join(deck, "motion")
    os.makedirs(mdir)
    before = json.dumps({"v": 1, "slides": [{"file": "02-x.html", "beats": ["the other run's plan"]}]})
    open(os.path.join(mdir, "motion.json"), "w").write(before)
    take = getattr(choreograph, "take_motion_lock", None)
    if take is None:
        check("motion lock: choreograph.py takes a lock on motion/ (take_motion_lock)", False, "no take_motion_lock")
        return
    take(mdir, 1)                      # another run holds it
    env = dict(os.environ, IMPRIMATUR_MOTION_LOCK_WAIT="1", DECK_DESIGN_SYSTEM=os.path.join(PLUGIN, "design-system"))
    try:
        rc, out = run("choreograph.py", "--deck-dir", deck, env=env)
    finally:
        choreograph.release_motion_locks()
    check("motion lock: a second run waits, then gives up with exit 3, saying so",
          rc == 3 and "waiting" in out and "another choreograph.py run" in out, out)
    check("motion lock: … and writes nothing (motion.json as the other run left it)",
          open(os.path.join(mdir, "motion.json")).read() == before)
    p = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {HERE!r}); import choreograph; "
                        f"choreograph.take_motion_lock({mdir!r}, 1); print('held')"], capture_output=True, text=True)
    check("motion lock: once let go, the next run takes it at once", p.returncode == 0 and "held" in p.stdout, p.stdout + p.stderr)


def test_emphasis_brief(tmp):
    import choreograph

    def region(role, sel, y, text, font=24, h=40):
        return {"role": role, "sel": sel, "box": {"x": 80, "y": y, "w": 900, "h": h}, "text": text, "fontPx": font}

    def classified(regions, extra_text=()):
        flat = [r for r in regions if not isinstance(r["sel"], list)]
        return {"canvas": [1920, 1080], "template": "t", "regions": regions, "dark": False, "explicitEmphasis": None, "loudest": None,
                "allText": [{"sel": r["sel"], "text": r["text"], "role": r["role"], "fontPx": r.get("fontPx", 0)} for r in flat]
                + list(extra_text)}

    pack = {"personality": "premium", "level": "auto", "entranceBudgetMs": 1600, "variety": "rotate",
            "allowedEffects": ["fade", "fade-up", "fade-left", "rise", "wipe-right", "words", "words-mask", "lines-mask", "whip"],
            "roleEffects": {"title": ["words", "words-mask"], "text": ["fade-up"], "eyebrow": "fade", "list-item": ["fade-left"]}}
    # slide 10 of the minimalist example: one grid holding the definition rows (list-item beats)
    grid = "#slide > :nth-child(3)"
    cells = [f"{grid} > :nth-child({k})" for k in range(1, 7)]
    texts = ["Loggers miss a leak", "Crews dig the wrong street", "The repair budget covers it",
             "Night flow stays high", "Pilot data arrives late", "The board waits a month"]
    regions = [region("eyebrow", "#slide > :nth-child(1)", 40, "Risks", 16), region("title", "#slide > :nth-child(2)", 90, "What could go wrong", 48),
               region("text", grid, 300, " ".join(texts), 20, 400),
               {"role": "list-item", "sel": cells[:3], "box": {"x": 80, "y": 300, "w": 900, "h": 200}, "text": " ".join(texts[:3])},
               {"role": "list-item", "sel": cells[3:], "box": {"x": 80, "y": 500, "w": 900, "h": 200}, "text": " ".join(texts[3:])}]
    extra = [{"sel": c, "text": t, "role": "text", "fontPx": 20} for c, t in zip(cells, texts)]
    sp = choreograph.build_spec(classified(regions, extra), pack, "10-risks.html", "t", "h", slide_n=10,
                                emphasis_text="The repair budget covers it")
    e = (sp.get("emphasis") or {}).get("sel")
    check("emphasis: never the grid that holds the row beats; the row the brief names instead",
          e == cells[2], (e, sp.get("emphasis")))
    # slide 08: the brief names a bar with no words; the title shares only "the" and "listening"
    regions = [region("eyebrow", "#slide > :nth-child(1)", 40, "The proposal, 2027", 16),
               region("title", "#slide > :nth-child(2)", 90, "Six months of listening redraws the replacement list by September", 48),
               region("text", "#slide > :nth-child(5)", 330, "1,400 loggers on 140 km", 28)]
    sp = choreograph.build_spec(classified(regions), pack, "08-listen.html", "t", "h", slide_n=8,
                                emphasis_text="The March – August listening bar; nothing else competes with it")
    e = (sp.get("emphasis") or {}).get("sel")
    check("emphasis: \"the\" and one shared word do not make the title the emphasis", e != "#slide > :nth-child(2)", sp.get("emphasis"))
    sp = choreograph.build_spec(classified(regions), pack, "08-listen.html", "t", "h", slide_n=8, emphasis_text="The title")
    check("emphasis: \"The title\" is the title", (sp.get("emphasis") or {}).get("sel") == "#slide > :nth-child(2)", sp.get("emphasis"))


def test_scene_keep_empty(tmp):
    """`"keep": []` in a director scene keeps no auto beat (it fell back to eyebrow, title, subtitle)."""
    import choreograph
    spec = {"beats": [{"id": "b1", "role": "eyebrow", "sel": "#e", "at": 0.0, "dur": 0.3},
                      {"id": "b2", "role": "title", "sel": "#t", "at": 0.1, "dur": 0.4},
                      {"id": "b3", "role": "text", "sel": "#p", "at": 0.5, "dur": 0.4}], "budget_ms": 1600}
    scene = {"keep": [], "beats": [{"id": "s1", "effect": "fade", "sel": "#all", "at": 0.0, "dur": 0.5}]}
    out = choreograph.apply_scene(dict(spec, beats=list(spec["beats"])), scene, {"#all": ["#slide > :nth-child(1)"]}, 0.45)
    roles = [b["role"] for b in out["beats"]]
    check("scene keep: [] keeps no auto beat, only the scene's", roles == ["scene"], roles)
    scene2 = dict(scene); scene2.pop("keep")
    out = choreograph.apply_scene(dict(spec, beats=list(spec["beats"])), scene2, {"#all": ["#slide > :nth-child(1)"]}, 0.45)
    check("scene keep: no `keep` still keeps eyebrow and title", [b["role"] for b in out["beats"]] == ["eyebrow", "title", "scene"],
          [b["role"] for b in out["beats"]])


def test_assemble_title(tmp):
    """index.html and deck-metadata.json carry one title: the brief's H1 when deck-state names none."""
    import re as _re
    deck = scratch_deck(tmp, "assemble-title", state={"slides": [{"n": 2, "file": "02-x.html"}]})
    open(os.path.join(deck, "deck-brief.md"), "w").write("# Deck Brief — Brinewright: greenlight for full production\n\n## Intake\n- **Audience:** board\n")
    rc, out = run("assemble_deck.py", "--deck-dir", deck, "--cdn")
    idx = open(os.path.join(deck, "index.html")).read() if os.path.isfile(os.path.join(deck, "index.html")) else ""
    t = (_re.search(r"<title>(.*?)</title>", idx) or [None, None])[1]
    meta = json.load(open(os.path.join(deck, "deck-metadata.json"))) if os.path.isfile(os.path.join(deck, "deck-metadata.json")) else {}
    check("assemble title: index.html takes the brief's title when deck-state names none, the same as deck-metadata.json",
          rc == 0 and t == "Brinewright: greenlight for full production" and meta.get("title") == t, (rc, t, meta.get("title"), out[-300:]))
    rc, out = run("assemble_deck.py", "--deck-dir", deck, "--cdn", "--title", "Brinewright")
    rc, out = run("assemble_deck.py", "--deck-dir", deck, "--cdn")
    idx = open(os.path.join(deck, "index.html")).read()
    t = (_re.search(r"<title>(.*?)</title>", idx) or [None, None])[1]
    check("assemble title: a title given once with --title stays on the next run, in both files",
          t == "Brinewright" and json.load(open(os.path.join(deck, "deck-metadata.json"))).get("title") == "Brinewright", t)


def test_motion_block_effects(tmp):
    """The forge's default motion block allows what the house pack allows for titles and columns."""
    sys.path.insert(0, os.path.join(PLUGIN, "skills", "design-system-forge", "scripts"))
    import emit_pack
    m = emit_pack.default_motion_block("gs", ["eyebrow", "title"], None)
    have = set(m.get("allowedEffects") or [])
    check("motion block effects: lines-mask and wipe-down are allowed, and a title may take lines-mask",
          {"lines-mask", "wipe-down"} <= have and "lines-mask" in (m.get("roleEffects") or {}).get("title", []), sorted(have))



def test_motion_block_bar(tmp):
    """The forge's generated `bar` role also finds a bar drawn as an HTML box."""
    sys.path.insert(0, os.path.join(PLUGIN, "skills", "design-system-forge", "scripts"))
    import emit_pack
    sels = ((emit_pack.default_motion_block("gs", [], None).get("roleSelectors") or {}).get("bar")) or []
    check("motion block bar: a div marked data-chart-bar is a bar, as an SVG rect is", "[data-chart-bar]" in sels and "svg rect[data-chart-bar]" in sels, sels)


def test_hero_still(tmp):
    """hero_still.py embeds an image in the slide's data-hero-still slot as a data: URI under the cap."""
    import base64
    import re as _re
    if not os.path.isfile(os.path.join(HERE, "hero_still.py")):
        check("hero still: scripts/hero_still.py exists", False, "no hero_still.py")
        return
    from PIL import Image
    deck = os.path.join(tmp, "hero-still")
    os.makedirs(os.path.join(deck, "assets"))
    big = Image.effect_noise((2600, 1700), 90).convert("RGB")          # noise: a JPEG of it is large
    big.save(os.path.join(deck, "assets", "key-art.png"))
    Image.new("RGB", (64, 36), (20, 40, 60)).save(os.path.join(deck, "assets", "small.png"))
    open(os.path.join(deck, "01-cover.html"), "w").write(
        '<html><body><div id="slide"><div data-hero-still role="img" class="absolute inset-0" style="opacity:0.9"></div>'
        '<h1 data-text-safe>Title</h1></div></body></html>')
    open(os.path.join(deck, "02-img.html"), "w").write(
        '<html><body><div id="slide"><img data-hero-still src="assets/small.png" alt=""></div></body></html>')
    two = '<html><body><div id="slide"><div data-hero-still></div><div data-hero-still></div></div></body></html>'
    open(os.path.join(deck, "03-two.html"), "w").write(two)
    rc, out = run("hero_still.py", "--deck-dir", deck, "--slide", "01-cover.html", "--image", "assets/key-art.png")
    html = open(os.path.join(deck, "01-cover.html")).read()
    m = _re.search(r"background-image:url\(data:image/jpeg;base64,([A-Za-z0-9+/=]+)\)", html)
    n = len(base64.b64decode(m.group(1))) if m else None
    check("hero still: a large image becomes a JPEG data: URI under the 400 000-byte cap, the slot's other style kept",
          rc == 0 and m and n <= 400000 and "opacity:0.9" in html and "background-size:cover" in html, (rc, n, out[-300:]))
    rc, out = run("hero_still.py", "--deck-dir", deck, "--slide", "02-img.html", "--image", "assets/small.png")
    html = open(os.path.join(deck, "02-img.html")).read()
    check("hero still: on an <img> slot the src becomes the data: URI (a small PNG is kept as it is)",
          rc == 0 and 'src="data:image/png;base64,' in html and "assets/small.png" not in html, (rc, out[-300:]))
    rc, out = run("hero_still.py", "--deck-dir", deck, "--slide", "03-two.html", "--image", "assets/small.png")
    check("hero still: a slide with two slots is refused and left as it was",
          rc == 2 and "exactly one" in out and open(os.path.join(deck, "03-two.html")).read() == two, (rc, out))


def _energetic_pack():
    return {"personality": "energetic", "language": {"textScale": False, "heroScale": 1.0}, "entranceBudgetMs": 1600, "staggerCapMs": 500,
            "durationMs": {"fast": 300, "base": 450, "slow": 700}, "variety": "rotate",
            "allowedEffects": ["fade", "fade-up", "rise", "wipe-right", "words", "words-mask", "lines-mask", "spring", "count-up", "blur-in"],
            "roleEffects": {"title": ["words", "words-mask"], "card": ["fade-up"], "kpi": "count-up", "eyebrow": "fade", "text": ["fade-up"]}}


def test_one_third_group(tmp):
    """The 1/3 rule holds inside a group: six cards on an energetic deck (40 ms stagger) had 5 of 9 moving."""
    import choreograph
    rs = [{"role": "eyebrow", "sel": "#slide > :nth-child(1)", "box": {"x": 80, "y": 40, "w": 300, "h": 24}, "text": "Agenda", "fontPx": 16},
          {"role": "title", "sel": "#slide > :nth-child(2)", "box": {"x": 80, "y": 90, "w": 900, "h": 80}, "text": "Nine things in one hour", "fontPx": 56},
          {"role": "card", "sel": [f"#slide > :nth-child(3) > :nth-child({k})" for k in range(1, 7)], "n": 6,
           "boxes": [{"x": 80 + (k % 3) * 600, "y": 300 + (k // 3) * 300, "w": 560, "h": 260} for k in range(6)],
           "box": {"x": 80, "y": 300, "w": 1760, "h": 560}, "text": "one two three four five six"},
          {"role": "image", "sel": "#slide > :nth-child(4)", "box": {"x": 1500, "y": 40, "w": 300, "h": 200}, "text": ""}]
    classified = {"canvas": [1920, 1080], "template": "t", "regions": rs, "dark": False, "explicitEmphasis": None, "loudest": None,
                  "allText": [{"sel": r["sel"], "text": r["text"], "role": r["role"], "fontPx": r.get("fontPx", 0)} for r in rs if isinstance(r["sel"], str)]}
    sp = choreograph.build_spec(classified, _energetic_pack(), "09-agenda.html", "t", "h", slide_n=9)
    cap = max(4, -(-sp["moving"] // 3))
    check("1/3 rule: a six-card group on an energetic deck keeps no more than a third moving (and stays in budget)",
          sp["peak_moving"] <= cap and sp["total_ms"] <= sp["budget_ms"], (sp["peak_moving"], sp["moving"], sp["total_ms"], sp["budget_ms"]))


def test_count_in_budget(tmp):
    """A count-up ends inside the slide's budget (it could run to 2.0 s past a 1.8 s budget)."""
    import choreograph
    rs = [{"role": "eyebrow", "sel": "#slide > :nth-child(1)", "box": {"x": 80, "y": 40, "w": 300, "h": 24}, "text": "Stats", "fontPx": 16},
          {"role": "title", "sel": "#slide > :nth-child(2)", "box": {"x": 80, "y": 90, "w": 900, "h": 80}, "text": "Players came back", "fontPx": 56},
          {"role": "card", "sel": [f"#slide > :nth-child(3) > :nth-child({k})" for k in range(1, 5)], "n": 4,
           "boxes": [{"x": 80 + k * 440, "y": 300, "w": 400, "h": 400} for k in range(4)], "box": {"x": 80, "y": 300, "w": 1720, "h": 400}, "text": "a b c d"},
          {"role": "image", "sel": "#slide > :nth-child(4)", "box": {"x": 1500, "y": 40, "w": 300, "h": 200}, "text": ""},
          {"role": "text", "sel": "#slide > :nth-child(5)", "box": {"x": 80, "y": 760, "w": 900, "h": 40}, "text": "Source: playtest", "fontPx": 20}]
    rs += [{"role": "kpi", "sel": f"#slide > :nth-child(3) > :nth-child({k}) > :nth-child(1)", "box": {"x": 100 + (k - 1) * 440, "y": 320, "w": 300, "h": 90},
            "text": t, "fontPx": 72 - k} for k, t in ((1, "46%"), (2, "28%"), (3, "3.1"), (4, "12,400"))]
    classified = {"canvas": [1920, 1080], "template": "t", "regions": rs, "dark": False, "explicitEmphasis": None, "loudest": rs[5]["sel"],
                  "allText": [{"sel": r["sel"], "text": r["text"], "role": r["role"], "fontPx": r.get("fontPx", 0)} for r in rs if isinstance(r["sel"], str)]}
    sp = choreograph.build_spec(classified, _energetic_pack(), "03-stats.html", "t", "h", slide_n=3)
    ends = [(b["effect"], round(b["at"] + choreograph._span(b), 3)) for b in sp["beats"]]
    check("count in budget: every beat, the count-up included, ends inside the slide's budget, and the main number still counts",
          sp["total_ms"] <= sp["budget_ms"] and all(e <= sp["budget_ms"] / 1000 + 0.001 for _, e in ends)
          and any(fx == "count-up" for fx, _ in ends), (sp["total_ms"], sp["budget_ms"], ends))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_choreograph_bare_files(tmp)
        test_motion_block_stems(tmp)
        test_calm_cuts(tmp)
        test_export_record(tmp)
        test_blind_files(tmp)
        test_owner_claims(tmp)
        test_motion_lock(tmp)
        test_emphasis_brief(tmp)
        test_scene_keep_empty(tmp)
        test_assemble_title(tmp)
        test_motion_block_effects(tmp)
        test_motion_block_bar(tmp)
        test_hero_still(tmp)
        test_one_third_group(tmp)
        test_count_in_budget(tmp)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
