#!/usr/bin/env python3
"""The model mix (scripts/tiers.py): which tier each slide and role gets, and why; when a slide moves
up; what `imprimatur next` prints with it on, off, and on an agent that cannot choose a model; and
the record of the model each role really ran on (hooks/record_model.py).

No browser, no agent, no model.   Usage:  python3 scripts/test_tiers.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import ds_config  # noqa: E402
import gates  # noqa: E402
import tiers  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
HOOK = os.path.join(PLUGIN, "hooks", "record_model.py")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-500:]}"))


def adapters():
    out = {}
    for name in sorted(os.listdir(os.path.join(PLUGIN, "adapters"))):
        p = os.path.join(PLUGIN, "adapters", name, "adapter.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                out[name] = json.load(f)
    return out


ADAPTERS = adapters()
CAN = next(a for a in ADAPTERS.values() if a.get("tiers"))         # an agent that takes a model per role
CANNOT = next(a for a in ADAPTERS.values() if not a.get("tiers") and (a.get("detect") or {}).get("env_equals"))


def env_of(adapter):
    """This process's environment, seen as the given agent's (None: no agent at all)."""
    env = dict(os.environ)
    for a in ADAPTERS.values():
        for k in list((a.get("detect") or {}).get("env", [])) + list((a.get("detect") or {}).get("env_equals", {})):
            env.pop(k, None)
    if adapter:
        d = adapter["detect"]
        env.update({k: "1" for k in d.get("env", [])})
        env.update(d.get("env_equals", {}))
    return env


def cli(d, *args, agent=CAN):
    p = subprocess.run([sys.executable, CLI] + list(args) + ["--deck-dir", d], capture_output=True, text=True,
                       env=env_of(agent))
    return p.returncode, p.stdout + p.stderr


def nxt(d, *extra, agent=CAN):
    code, out = cli(d, "next", "--json", *extra, agent=agent)
    try:
        return json.loads(out)
    except ValueError:
        return {"step": {}, "code": code, "err": out}


BRIEFS = {
    1: ("Cover: title, subtitle", "none", "1 title, 1 subtitle"),
    2: ("Big stat: hero number, one caption line", "none (the number is the slide)", "1 hero number, 1 caption"),
    3: ("Bar chart, two bars", "chart (bar)", "2 bars, 2 labels"),
    4: ("One loss bar over a trip", "bespoke — a bar over a route", "1 bar, 3 stops"),
    5: ("Process, 4 steps left to right", "pipeline", "4 steps"),
    6: ("Two columns, three rows", "none", "3 risks, 3 answers"),
    7: ("Closing: one decision", "none", "1 decision line, 1 date line"),
}
PLAN = {1: ("01-cover", "none"), 2: ("05-big-number", "none"), 3: ("13-bar-chart", "chart"),
        4: ("21-split-figure", "bespoke"), 5: ("18-process", "pipeline"), 6: ("11-comparison", "none"),
        7: ("25-close", "none")}
ART = {1: "Kept as set. Eye: the title.", 2: "The figure at metric size over a hairline. Eye: 41 M.",
       3: "Eye: our bar.", 4: "Eye: the dock.", 5: "Eye: step 3.", 6: "Eye: the answers.", 7: "Eye: the decision."}


def outline(briefs=BRIEFS):
    out = ["# Outline", ""]
    for n, (s, v, dn) in sorted(briefs.items()):
        out += [f"## SLIDE {n}: Title {n}", f"Message:    message {n}", f"Structure:  {s}", f"Visual:     {v}",
                f"Density:    {dn}", ""]
    return "\n".join(out)


def art(entries=ART):
    return "# Art direction\n\n## 1 · Visual system\nMotif: a line.\n\n## 3 · Per slide\n" + \
        "\n".join(f"**{n:02d} slide.** {t}\n" for n, t in sorted(entries.items()))


def deck(tmp, name, models="mix", runner="subagents", plan=PLAN, briefs=BRIEFS, art_=ART, status="pending", **state):
    d = os.path.join(tmp, name)
    os.makedirs(d)
    s = {"runner": runner, "motion": {"enabled": False}, "skeleton": {"approved": True},
         "design_system": ds_config.find_root(),
         "slides": [{"n": n, "file": f"{n:02d}-s.html", "template": t, "visual": v, "status": status}
                    for n, (t, v) in sorted(plan.items())]}
    if models:
        s["models"] = models
    s.update(state)
    for rel, text in (("deck-state.json", json.dumps(s)), ("deck-brief.md", "# b"), ("design-decisions.md", "# d"),
                      ("narrative-outline.md", outline(briefs)), ("art-direction.md", art(art_))):
        with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
            f.write(text)
    for g in ("plan", "art", "ambition"):
        gates.record(d, g, True)
    return d


def set_slide(d, n, **kw):
    p = os.path.join(d, "deck-state.json")
    s = json.load(open(p))
    for row in s["slides"]:
        if row["n"] == n:
            row.update(kw)
    json.dump(s, open(p, "w"))


def tier_of(d):
    return {n: t["tier"] for n, t in tiers.slide_tiers(d).items()}


def one(plan, brief, art_="Eye: it."):
    """The tier of a single slide from its plan row, its brief and its art-direction entry."""
    return tiers.slide_tier({"template": plan[0], "visual": plan[1]}, dict(zip(("structure", "visual", "density"), brief)),
                            art_)


def rules():
    t = one(("05-big-number", "none"), BRIEFS[2])
    check("one big number, no drawing: light, and it says why", t[0] == "light" and "drawing" in t[1], t)
    check("a chart: middle", one(("13-bar-chart", "chart"), BRIEFS[3])[0] == "middle")
    check("a simple process: middle", one(("18-process", "pipeline"), BRIEFS[5])[0] == "middle")
    check("a custom drawing: top", one(("21-split-figure", "bespoke"), BRIEFS[4])[0] == "top")
    t = one(("18-process", "pipeline"), ("Process, 4 steps; step 3 forks to two recipients", "pipeline", "4 steps, 1 fork"))
    check("a process that forks is no simple one: top", t[0] == "top" and "fork" in t[1], t)
    t = one(("18-process", "pipeline"), ("Process", "pipeline", "9 steps, 2 notes"))
    check("a process with many parts: top", t[0] == "top", t)
    check("rows and columns: middle", one(("04-statement", "none"), BRIEFS[6])[0] == "middle")
    check("a template that is a table or a KPI strip: middle, whatever the brief says",
          one(("12-table", "none"), BRIEFS[2])[0] == one(("16-kpi-strip", "none"), BRIEFS[2])[0] == "middle")
    t = one(("06-title-body", "none"), ("Title and body", "none", "1 title, 9 bullets"))
    check("text, but dense: middle", t[0] == "middle" and "10" in t[1], t)
    check("`N items` is the brief's own count", tiers.count_items("2 bars, 1 line: 7 items") == 7
          and tiers.count_items("1 title, 2 lines (of 44)") == 3 and tiers.count_items("a few lines") is None)
    t = one(("05-big-number", "none"), BRIEFS[2], "Eye: 41. A 14-tick rule drawn under it (SVG).")
    check("text by the plan, but the art direction draws on it: middle", t[0] == "middle" and "art" in t[1], t)
    t = one(("05-big-number", "none"), BRIEFS[2], "Eye: 41. No drawing, no icons.")
    check("…an entry that rules drawings out does not count as one", t[0] == "light", t)
    check("three figures are not one big number: middle",
          one(("28-thesis", "none"), ("Hero plus supporting row", "none", "1 hero, 2 supporting numbers"))[0] == "middle")
    unsure = [one(("x", None), BRIEFS[2]), one(("x", "photo"), BRIEFS[2])]
    check("the plan does not say what the visual is: top", all(u[0] == "top" for u in unsure), unsure)
    check("text with no brief to count: middle, not light",
          one(("06-title-body", "none"), ("", "", ""))[0] == "middle")
    check("the brief asks for a drawing the plan forgot: top",
          one(("13-bar-chart", "chart"), ("Bar chart", "bespoke — a map", "2 bars"))[0] == "top")
    r = {role: tiers.role_tier(role) for role in tiers.PIPELINE["roles"]}
    check("the roles, as the owner split them",
          r["brand-audit"] == "light" and r["design-crit"] == "middle"
          and all(r[x] == "top" for x in ("deck-narrative", "art-director", "blind-crit", "motion-crit",
                                          "motion-director", "source-extract")), r)


def plan_and_moves(tmp):
    d = deck(tmp, "moves")
    want = {1: "light", 2: "light", 3: "middle", 4: "top", 5: "middle", 6: "middle", 7: "light"}
    check("a seven-slide plan, slide by slide", tier_of(d) == want, tier_of(d))
    tiers.freeze(d)
    for n in (2, 3, 6):
        set_slide(d, n, visual="bespoke", status="written")      # what a designer logs after building
    check("the tier is the plan's: a designer that logs its slide `bespoke` does not move it", tier_of(d) == want, tier_of(d))
    set_slide(d, 7, visual="bespoke")
    check("…a slide re-planned before it is built gets the new plan's tier", tier_of(d)[7] == "top", tier_of(d))
    set_slide(d, 7, visual="none")

    moved = tiers.move_up(d, [2, 4], "its fix round left the finding open", key="blind r2")
    check("a failed fix round moves the slide up one tier; one at the top stays",
          tier_of(d)[2] == "middle" and tier_of(d)[4] == "top" and [m["n"] for m in moved] == [2], moved)
    tiers.move_up(d, [2], "same verdict, run again", key="blind r2")
    check("the same verdict run twice moves it once", tier_of(d)[2] == "middle")
    tiers.move_up(d, [2], "again", key="blind r3")
    tiers.move_up(d, [2], "again", key="blind r4")
    check("the next one moves it to the top, and there it ends", tier_of(d)[2] == "top")
    gates.record(d, "deck", True)
    check("the moves live in the engine's record: a check recorded later keeps them", tier_of(d)[2] == "top")
    code, out = cli(d, "models", "--up", "3", "--why", "design-crit still says REVISE")
    check("`imprimatur models --up` moves a slide by hand, with its reason",
          code == 0 and tier_of(d)[3] == "top" and "design-crit still says REVISE" in cli(d, "models")[1], out)
    code, out = cli(d, "models", "--up", "5")
    check("…and wants a reason", code == 2 and "--why" in out and tier_of(d)[5] == "middle", out)
    off = deck(tmp, "off", models=None)
    check("with the mix off nothing moves and nothing is written",
          tiers.move_up(off, [2], "x", key="k") == [] and "tier_moves" not in gates.load_record(off))


def next_prints(tmp):
    d = deck(tmp, "next")
    r = nxt(d)["step"]
    m = {tuple(x["slides"]): x for x in r.get("models", []) if x["role"] == "deck-designer"}
    check("design: one line per designer, with its tier, this agent's model for it, and why",
          r.get("id") == "4b" and m.get((4,), {}).get("tier") == "top" and m[(4,)]["model"] == CAN["tiers"]["top"]
          and m[(3,)]["model"] == CAN["tiers"]["middle"] and m[(3,)]["why"], r)
    check("light slides next to each other share a designer, never with a heavier one",
          set(m) == {(1, 2), (3,), (4,), (5,), (6,), (7,)} and m[(1, 2)]["tier"] == "light", list(m))
    text = cli(d, "next")[1]
    check("the printed step says how this agent takes the model",
          "models:" in text and f'model: "{CAN["tiers"]["light"]}"' in text, text)
    check("naming the step fixed the tiers in the engine's record", len(gates.load_record(d).get("tiers") or {}) == 7)

    off = deck(tmp, "next-off", models=None)
    chunks = nxt(off)["step"]["note"]
    check("mix off: no model line, and the chunks are today's",
          "models" not in nxt(off)["step"] and "1-2, 3-3, 4-4, 5-5, 6-7" in chunks, chunks)
    r = nxt(d, agent=CANNOT)["step"]
    check("an agent that cannot choose a model: runs as today, and is told so",
          not r.get("models") and "1-2, 3-3, 4-4, 5-5, 6-7" in r["note"] and "cannot" in (r.get("models_note") or ""), r)
    seq = deck(tmp, "next-seq", runner="sequential")
    check("the sequential runner is one session: no model lines", not nxt(seq)["step"].get("models"))

    new = os.path.join(tmp, "new")
    os.makedirs(new)
    nxt(new, "--set-runner", "subagents")
    check("intake offers the mix once, where it can apply", "--set-models" in (nxt(new)["step"]["note"] or "")
          and "--set-models" not in (nxt(new, agent=CANNOT)["step"]["note"] or ""))
    code, out = cli(new, "next", "--set-models", "mix", agent=CANNOT)
    check("switching it on is refused on an agent that cannot choose", code == 2 and "models" not in gates.load_state(new), out)
    code, out = cli(new, "next", "--set-models", "mix", agent=None)
    check("…and outside an agent", code == 2 and "models" not in gates.load_state(new), out)
    code, out = cli(new, "next", "--set-models", "mix")
    check("switched on: recorded in the deck state, and the session is told its own tier",
          code == 0 and gates.load_state(new)["models"] == "mix" and CAN["tiers"]["top"] in out, out)
    check("…and not offered again", "--set-models" not in (nxt(new)["step"]["note"] or ""))
    cli(new, "next", "--set-models", "strongest")
    check("the choice in force is named once", nxt(new)["step"].get("models_choice", "").startswith("the strongest")
          and cli(new, "next")[1].count("the strongest model everywhere") == 1, cli(new, "next")[1])
    check("switched off again: the strongest model everywhere", gates.load_state(new)["models"] == "strongest"
          and not tiers.enabled(gates.load_state(new)))

    a = deck(tmp, "audits", status="written")
    gates.record_pass(a, "deck", True)
    gates.record_pass(a, "ambition", True, bare=[])
    for n in PLAN:
        open(os.path.join(a, f"{n:02d}-s.html"), "w").write("x")
    gates.record_pass(a, "deck", True)
    gates.record_pass(a, "ambition", True, bare=[])
    r = nxt(a)["step"]
    m = {x["role"]: x["tier"] for x in r.get("models", [])}
    check("audits: brand light, design middle, blind top",
          r["id"] == "5" and m == {"brand-audit": "light", "design-crit": "middle", "blind-crit": "top"}, r)
    gates.record_pass(a, "audits", True)
    r = nxt(a)["step"]
    m = {x["tier"]: x["slides"] for x in r.get("models", []) if x["role"] == "deck-designer"}
    check("revision: the round's list goes to one designer per tier",
          r["id"] == "6" and m == {"light": [1, 2, 7], "middle": [3, 5, 6], "top": [4]}, r)


def shown(tier):
    return tiers.shown(CAN, tier)


def own_pick(tmp):
    """The third choice: a model per kind of work, the rest as recommended."""
    new = os.path.join(tmp, "pick-new")
    os.makedirs(new)
    nxt(new, "--set-runner", "subagents")
    note = nxt(new)["step"]["note"]
    check("intake offers three choices, by this agent's model names, with what was and was not measured",
          all(x in note for x in ("--set-models strongest", "--set-models mix", "--set-models custom", "not measured",
                                  "$22.68", "$24.01", "could be chance", *(shown(t) for t in tiers.TIERS), *tiers.GROUPS)), note)

    def refused(*args, agent=CAN):
        before = gates.load_state(new)
        code, out = cli(new, "next", *args, agent=agent)
        return out if code == 2 and gates.load_state(new) == before else f"NOT REFUSED ({code}): {out}"
    out = refused("--set-models", "custom", "--model", "slides=top")
    check("an unknown group is refused with the list", all(g in out for g in tiers.GROUPS) and "NOT" not in out, out)
    out = refused("--set-models", "custom", "--model", "motion=turbo")
    check("an unknown model is refused with the list", all(t in out and shown(t) in out for t in tiers.TIERS)
          and "NOT" not in out, out)
    for name, args in (("a pick of nothing", ["--set-models", "custom"]), ("no `=`", ["--set-models", "custom", "--model", "motion"]),
                       ("a group named twice", ["--set-models", "custom", "--model", "motion=top", "--model", "motion=light"]),
                       ("--model beside another choice", ["--set-models", "mix", "--model", "motion=top"]),
                       ("--model alone", ["--model", "motion=top"])):
        out = refused(*args)
        check(f"{name} is refused", "NOT REFUSED" not in out, out)
    out = refused("--set-models", "custom", "--model", "motion=top", agent=CANNOT)
    check("an own pick is refused on an agent that cannot choose", "cannot choose" in out, out)

    code, out = cli(new, "next", "--set-models", "custom", "--model", f"Motion={shown('middle')}", "--model", "simple-slides=top")
    s = gates.load_state(new)
    check("a tier or the model's own name, in any case; recorded by group and tier",
          code == 0 and s["models"] == "custom" and s["model_groups"] == {"motion": "middle", "simple-slides": "top"}, (out, s))
    check("the answer names every group's model, and says whose the session's model is",
          shown("light") in out and "session" in out and "app" in out, out)
    check("the choice in force is named once, and not offered again",
          "your own pick" in nxt(new)["step"]["models_choice"] and cli(new, "next")[1].count("your own pick") == 1
          and "--set-models" not in (nxt(new)["step"]["note"] or ""), cli(new, "next")[1])
    cli(new, "next", "--set-models", "mix")
    check("another choice clears the pick", "model_groups" not in gates.load_state(new))

    pick = {"simple-slides": "middle", "drawn-slides": "light", "motion": "middle", "critics": "top"}
    d = deck(tmp, "pick", models="custom", model_groups=pick)
    want = {1: "middle", 2: "middle", 3: "middle", 4: "light", 5: "middle", 6: "middle", 7: "middle"}
    check("each slide on the model picked for its kind; the kinds not named as recommended", tier_of(d) == want, tier_of(d))
    r = nxt(d)["step"]
    m = {tuple(x["slides"]): x for x in r["models"]}
    check("`next` prints the pick on the start, and says it is the user's",
          m[(4,)]["tier"] == "light" and "your pick" in m[(4,)]["why"] and "your pick" not in m[(3,)]["why"], r)
    many = deck(tmp, "pick-chunks", models="custom", model_groups={"dense-slides": "light"},
                plan={1: ("05-big-number", "none"), 2: ("11-comparison", "none"), 3: ("25-close", "none")},
                briefs={1: BRIEFS[2], 2: BRIEFS[6], 3: BRIEFS[7]}, art_={1: ART[2], 2: ART[6], 3: ART[7]})
    mix = deck(tmp, "mix-chunks", plan={1: ("05-big-number", "none"), 2: ("11-comparison", "none"), 3: ("25-close", "none")},
               briefs={1: BRIEFS[2], 2: BRIEFS[6], 3: BRIEFS[7]}, art_={1: ART[2], 2: ART[6], 3: ART[7]})
    groups = [[x["slides"] for x in nxt(x)["step"]["models"]] for x in (many, mix)]
    check("chunks split by the model that results, not by the kind of slide", groups == [[[1, 2, 3]], [[1], [2], [3]]], groups)

    roles = {x: tiers.role_tier(x, gates.load_state(d)) for x in list(tiers.PIPELINE["roles"]) + ["export"]}
    check("the roles: the picked groups, the rest as recommended",
          roles["motion-director"] == "middle" and roles["design-crit"] == roles["blind-crit"] == roles["motion-crit"] == "top"
          and roles["brand-audit"] == roles["export"] == "light" and roles["deck-narrative"] == "top", roles)
    check("every role and every kind of slide is in exactly one group",
          sorted(x for g in tiers.GROUPS.values() for x in g["roles"]) ==
          sorted([x for x in tiers.PIPELINE["roles"] if x not in tiers.BUILDERS] + ["export"])
          and sorted(g["slides"] for g in tiers.GROUPS.values() if g.get("slides")) == sorted(tiers.TIERS))
    tiers.record_run(d, "x1", "motion-director", f"vendor-{CAN['tiers']['middle']}-9")
    tiers.record_run(d, "x2", "deck-designer", f"vendor-{CAN['tiers']['light']}-9", slides=[4])
    check("the mismatch check compares with the pick", tiers.mismatches(d, CAN) == [], tiers.mismatches(d, CAN))
    tiers.record_run(d, "x3", "design-crit", f"vendor-{CAN['tiers']['middle']}-9")
    check("…a role on another model than the one picked is one", len(tiers.mismatches(d, CAN)) == 1)

    tiers.move_up(d, [4], "its finding is still open", key="blind r2")
    check("a failed fix still moves the slide up, from the picked model", tier_of(d)[4] == "middle")
    top = deck(tmp, "pick-top", models="custom", model_groups={"simple-slides": "top"})
    check("a pick of the top tier has nowhere to go", tiers.move_up(top, [2], "x", key="k") == [] and tier_of(top)[2] == "top")
    out = cli(d, "models")[1]
    lines = {g: next((l for l in out.splitlines() if l.strip().startswith(g + " ")), "") for g in tiers.GROUPS}
    check("`imprimatur models` lists the groups with their models and marks the user's",
          all(lines.values()) and {g for g, l in lines.items() if "your pick" in l} == set(pick)
          and shown("middle") in lines["motion"], out)
    j = json.loads(cli(d, "models", "--json")[1])
    check("…and in --json", j["groups"]["motion"] == {"models": ["middle"], "picked": True} and j["models"] == "custom", j.get("groups"))
    out = cli(deck(tmp, "mix-list"), "models")[1]
    check("with the recommendation: the groups, none marked", "critics" in out and "your pick" not in out, out)


def stuck(tmp):
    d = deck(tmp, "stuck", status="written")
    tiers.freeze(d)
    f2, f4 = os.path.join(d, "02-s.html"), os.path.join(d, "04-s.html")
    said = [tiers.stuck("agent-a", [f2]) for _ in range(tiers.STUCK_AFTER)]
    check(f"a designer refused {tiers.STUCK_AFTER} times may stop, and its slide moves up",
          said == [False] * (tiers.STUCK_AFTER - 1) + [True] and tier_of(d)[2] == "middle", said)
    check("the next designer, one tier up, gets its own count", tiers.stuck("agent-b", [f2]) is False)
    check("a slide already at the top is never let go",
          not any(tiers.stuck("agent-c", [f4]) for _ in range(tiers.STUCK_AFTER + 2)))
    r = nxt(d)["step"]
    check("`next` names the slide and the tier that takes it over",
          any(x["slides"] == [2] and x["tier"] == "middle" for x in r.get("models", [])) and "02" in (r["note"] or ""), r)
    off = deck(tmp, "stuck-off", models=None, status="written")
    check("mix off: the gate holds as before",
          not any(tiers.stuck("agent-a", [os.path.join(off, "02-s.html")]) for _ in range(tiers.STUCK_AFTER + 2)))


def ran(tmp):
    d = deck(tmp, "ran")
    tiers.freeze(d)
    k = [0]
    head = f"PLUGIN=/p · PACK=/k · DECK={d} · DS_NAME=x\n"

    def stop(role, prompt, model, who, wrote=(), session="claude-top-9"):
        k[0] += 1
        tr, parent = os.path.join(tmp, f"r{k[0]}.jsonl"), os.path.join(tmp, f"p{k[0]}.jsonl")
        with open(tr, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
            for w in wrote:
                f.write(json.dumps({"type": "assistant", "message": {"model": model, "content": [
                    {"type": "tool_use", "name": "Write", "input": {"file_path": os.path.join(d, w)}}]}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"model": model, "content": []}}) + "\n")
        with open(parent, "w") as f:
            f.write(json.dumps({"type": "assistant", "message": {"model": session, "content": []}}) + "\n")
        p = subprocess.run([sys.executable, HOOK], capture_output=True, text=True, input=json.dumps(
            {"agent_type": role, "agent_id": who, "model": model,
             "agent_transcript_path": tr, "transcript_path": parent, "cwd": tmp}))
        if p.returncode or p.stdout.strip():
            check(f"{role}: exit 0 and no output", False, p.stdout + p.stderr)

    light, middle, top = (f"vendor-{CAN['tiers'][t]}-9" for t in ("light", "middle", "top"))
    stop("imprimatur:brand-audit", head, light, "a")
    stop("imprimatur:deck-designer", head + "Chunk: slides 1–2 of 7\n", light, "b")
    runs = tiers.runs(d)
    check("each role that stopped is on record: its slides, the tier it was due, the model it ran on",
          runs["a"]["model"] == light and runs["a"]["tier"] == "light" and runs["b"]["slides"] == [1, 2]
          and runs["b"]["tier"] == "light", runs)
    check("…and the session's own model", gates.load_record(d).get("session_models") == ["claude-top-9"])
    check("as planned: no mismatch", tiers.mismatches(d, CAN) == [], tiers.mismatches(d, CAN))
    open(os.path.join(d, "03-s.html"), "w").write("x")
    stop("imprimatur:deck-designer", head + "Fix list:\n1. slide 3 …\n", top, "c", wrote=["03-s.html"])
    bad = tiers.mismatches(d, CAN)
    check("a chart slide that ran on the top model: a mismatch, with its slide", len(bad) == 1 and "3" in bad[0] and top in bad[0], bad)
    check("`next` shows it", "ran on" in (nxt(d)["step"].get("models_note") or ""), nxt(d)["step"])
    stop("imprimatur:deck-designer", head + "REVISION round 1 — slides 5, 6 (fixes 6, 7)\nFix list: r1.md\n", middle, "c2")
    stop("imprimatur:deck-designer", head + "Fix list: r1.md\n", middle, "c3")
    now = tiers.runs(d)
    check("a designer that edits through the shell: its slides come from the prompt; unknown ones are held to nothing",
          now["c2"]["slides"] == [5, 6] and now["c2"]["tier"] == "middle" and not now["c3"].get("tier")
          and len(tiers.mismatches(d, CAN)) == 1, now)
    stop("imprimatur:brand-audit", head, light, "a")
    check("the same instance stopping again is one run", tiers.runs(d)["a"]["stops"] == 2 and len(tiers.runs(d)) == 5)

    stop("imprimatur:motion-director", head + "FIX ROUND\n1. …\n", top, "e")
    check("the motion director's fix round is due on the top tier too", tiers.runs(d)["e"]["tier"] == "top"
          and tiers.runs(d)["e"]["fix"] and len(tiers.mismatches(d, CAN)) == 1, tiers.runs(d))
    n = len(tiers.runs(d))
    stop(CAN["builtin_types"][0], "PLUGIN=/p · DECK=" + d + " · DS_NAME=x\nRun imprimatur export pdf", light, "f")
    check("the export's own agent is on record too, due light", tiers.runs(d)["f"]["tier"] == "light"
          and tiers.runs(d)["f"]["role"] == "export", tiers.runs(d).get("f"))
    stop(CAN["builtin_types"][0], "Look something up in the repository", light, "g")
    stop("someone:else", head, light, "h")
    check("an agent that does no deck work leaves no trace", len(tiers.runs(d)) == n + 1, list(tiers.runs(d)))
    r1 = f"BLIND · round 1\n{d}/blind/r1/01-a.png\n"
    stop("imprimatur:blind-crit", r1, top, "i")
    check("the blind critic, whose prompt holds only renders, is recorded", tiers.runs(d).get("i", {}).get("tier") == "top")
    off = deck(tmp, "ran-off", models=None)
    head = head.replace(d, off)
    stop("imprimatur:brand-audit", head, top, "z")
    check("mix off: the model is recorded all the same, with no tier and no mismatch",
          tiers.runs(off)["z"]["model"] == top and not tiers.runs(off)["z"].get("tier") and not tiers.mismatches(off, CAN))
    out = cli(d, "models")[1]
    check("`imprimatur models` prints the slides, the moves and what ran", "MISMATCH" in out and light in out and "slide" in out, out)
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    check("the hook on unreadable input: exit 0, nothing printed", p.returncode == 0 and not p.stdout, p.stderr)


def main():
    with tempfile.TemporaryDirectory(prefix="imprimatur tiers ") as tmp:
        tmp = os.path.realpath(tmp)
        rules()
        plan_and_moves(tmp)
        next_prints(tmp)
        own_pick(tmp)
        stuck(tmp)
        ran(tmp)
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
