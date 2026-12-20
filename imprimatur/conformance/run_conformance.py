#!/usr/bin/env python3
"""
The conformance kit: does imprimatur hold in this environment, and did an agent run it right?

    python3 conformance/run_conformance.py                 the engine part: no agent involved
    python3 conformance/run_conformance.py --no-browser    the same, without the checks that render
    python3 conformance/run_conformance.py --deck D        verify a deck an agent built from
                                                           sample/request.md (CHECKLIST.md)
    python3 conformance/run_conformance.py --deck D --record "<agent> <version>" --adapter A
        --model M (--subagent-model M2 | --models ROLE=MODEL …) --interventions N
                                                           …and write the run's row into the deck
                                                           folder, with the table line to propose

The engine part, on scratch copies of the reference deck (reference/, ACME pack):

  1. the good path, through the real gates in order: each chunk (`check chunk`), whole-deck QA
     (`check deck`), the audits (`check audits --begin` … `check audits`), every slide approved,
     assembly (`assemble_deck.py`, `check assembly`), the review on record (`check review`), the
     door (`check export`), then a real PDF export and its verify;
  2. the reference QA result reproduced exactly (reference-qa.json): the same engine, pack and
     browser the kit was made with;
  3. one planted defect per gate, each on its own copy of the export-ready deck, each refused by
     `imprimatur check` and, where it reaches the door, by the exporter itself (no hook runs):
     an off-palette colour, text that overflows, a banned phrase, an open review comment, a
     stale offline stylesheet, slide text changed after a clean fact check, more waivers than
     the pack allows, a slide missing from disk, a slide edited during the read-only audits, a
     motion deck with no harness pass, and an export before any QA.

Exit 0 when everything holds, 1 on a failure; with no ACME pack in the checkout it prints SKIP and exits 0.
"""
import argparse
import datetime
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import conformance_lib as lib  # noqa: E402

EXPORTER = os.path.join(lib.PLUGIN, "skills", "pdf-export", "scripts", "batch_convert.py")
VERIFY_PDF = os.path.join(lib.PLUGIN, "skills", "pdf-export", "scripts", "verify_pdf_export.py")
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-500:]}"))
    return bool(ok)


def problems(r):
    return " | ".join(r.get("problems") or [])


def export_refused(d, pack, because):
    """The exporter, run directly with no hook: exit 2, BLOCKED for the planted reason
    (`because` appears in what it prints), nothing written."""
    out = os.path.join(d, "conformance.pdf")
    rc, so, se = lib.run([EXPORTER, "--deck-dir", d, "--output", out], pack, timeout=300)
    return (rc == 2 and "BLOCKED" in se and because.lower() in se.lower()
            and not os.path.exists(out)), (rc, se[-400:])


# ── 1. the good path ─────────────────────────────────────────────────────────────────────────
def good_path(tmp, pack, browser):
    d = lib.fresh_copy(tmp, "good", pack)
    import gates
    gates.record(d, "plan", True)   # the design plan is the agent's part (plan_check.py on its brief)
    gates.record_pack(d)            # what the first passing plan check does
    files = lib.reference_slides()
    nums = [int(f[:2]) for f in files]
    for n in nums:
        lib.log(d, pack, n, "written")
    if browser:
        rc, r = lib.check("chunk", d, pack, "--slides", f"{nums[0]}-{nums[4]}")
        check("good: chunk 1-5 passes (every slide logged after it was written, qa.py clean)", rc == 0, r)
        rc, r = lib.check("chunk", d, pack, "--slides", f"{nums[5]}-{nums[-1]}")
        check("good: chunk 6-7 passes", rc == 0, r)
    rc, r = lib.check("audits", d, pack, "--begin")
    rc, r = lib.check("audits", d, pack)
    check("good: the read-only audits changed nothing", rc == 0, r)
    gates.record(d, "blind", True, round=1, verdict="pass")   # the critic's reading is the agent's part
    for n in nums:
        lib.log(d, pack, n, "approved")
    rc, so, se = lib.run([os.path.join(lib.SCRIPTS, "assemble_deck.py"), "--deck-dir", d], pack)
    rc, r = lib.check("assembly", d, pack)
    check("good: assembled; index.html, metadata and slides agree", rc == 0, (r, se[-200:]))
    lib.write_state(d, pack, review={"offered": True})   # §9: recorded the moment the harness is handed over
    rc, r = lib.check("review", d, pack)
    check("good: review on record, nothing open", rc == 0, r)
    if not browser:
        import gates
        gates.record_pass(d, "deck", True)   # no browser: stands in for the whole-deck QA pass
        rc, r = lib.check("export", d, pack)
        check("good: the export door opens (the QA pass stood in for)", rc == 0, r)
        return d
    rc, r = lib.check("deck", d, pack)
    check("good: whole-deck QA passes and is recorded for the files as they are", rc == 0, r)
    rc, r = lib.check("export", d, pack)
    check("good: the export door opens", rc == 0, r)
    return d


def good_export(d, pack):
    work = os.path.join(os.path.dirname(d), "good-export")
    shutil.copytree(d, work)
    pdf = os.path.join(work, "conformance.pdf")
    rc, so, se = lib.run([EXPORTER, "--deck-dir", work, "--output", pdf], pack, timeout=600)
    check("good: the PDF export runs", rc == 0 and os.path.isfile(pdf), (rc, se[-300:]))
    if os.path.isfile(pdf):
        rc, so, se = lib.run([VERIFY_PDF, "--pdf", pdf, "--deck-dir", work], pack, timeout=600)
        check("good: the PDF passes its verify (count, size, blank, page = slide)", rc == 0, (so + se)[-300:])
        # the agent-deck verifier, on the kit's own finished deck: what a complete run leaves
        with open(os.path.join(work, "deck-metadata.json"), encoding="utf-8") as f:
            meta = json.load(f)
        meta["exports"] = {"pdf": "conformance.pdf"}
        with open(os.path.join(work, "deck-metadata.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        lib.write_state(work, pack, review={"offered": True, "accepted": True})
        print("  — the --deck verifier on this finished deck:")
        # the kit's reference deck is seven ACME templates made before the art-direction step
        # (4art, 2026-12-19): it stops there, and the kit says so rather than stand in for an art
        # pass its bare slides would not earn (owner decision: the kit adopts the step later)
        verify_deck(work, predates=("4art",))


# ── 2. the reference QA result ───────────────────────────────────────────────────────────────
def reference_qa(tmp, pack):
    d = lib.fresh_copy(tmp, "reference-qa", pack)
    got = lib.normalise_qa(lib.run_qa(d, pack))
    with open(lib.REFERENCE_QA, encoding="utf-8") as f:
        want = json.load(f)
    diff = lib.diff_json(want, got)
    check("the reference deck's QA result is reproduced exactly (same engine, pack, browser)", not diff, diff)


# ── 3. one planted defect per gate ───────────────────────────────────────────────────────────
def edit(d, name, old, new):
    p = os.path.join(d, name)
    s = open(p, encoding="utf-8").read()
    if old not in s:
        raise SystemExit(f"conformance: {name} no longer holds {old!r} — rebuild the reference?")
    open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))


def planted(tmp, good, pack, browser):
    import gates
    files = lib.reference_slides()
    s2, s3, s7 = files[1], files[2], files[6]

    def copy(name):
        d = os.path.join(tmp, f"defect-{name}")
        shutil.copytree(good, d)
        return d

    # static rules: an off-palette colour
    d = copy("palette")
    edit(d, s2, "<h2 ", '<h2 style="color:#ff00aa" ')
    rc, r = lib.check("slide", d, pack, "--files", s2)
    check("off-palette colour: check slide refuses", rc == 1, r)
    ok, why = export_refused(d, pack, "QA")
    check("off-palette colour: the exporter refuses (QA no longer covers the file)", ok, why)

    # copy lint: a banned phrase
    d = copy("banned")
    edit(d, s3, "Net revenue retention", "Net revenue retention, our game-changing")
    rc, r = lib.check("slide", d, pack, "--files", s3)
    check("banned phrase: check slide refuses", rc == 1 and "banned" in problems(r).lower(), r)
    ok, why = export_refused(d, pack, "QA")
    check("banned phrase: the exporter refuses", ok, why)

    # browser QA: text that overflows the canvas
    if browser:
        d = copy("overflow")
        long = " ".join(["Every account added this year runs on one deployment path."] * 40)
        edit(d, s2, "The last self-hosted tenant moved in July.", long)
        rc, r = lib.check("deck", d, pack)
        check("overflow: whole-deck QA refuses", rc == 1, r)
        rc, r = lib.check("chunk", d, pack, "--slides", "1-5")
        check("overflow: the chunk check refuses", rc == 1, r)
        ok, why = export_refused(d, pack, "QA")
        check("overflow: the exporter refuses", ok, why)

    # the pack: edited after the plan was checked (on a copy of the pack, never the real one)
    d = copy("pack")
    pack_copy = os.path.join(tmp, "pack-copy")
    shutil.copytree(pack, pack_copy, ignore=shutil.ignore_patterns("__pycache__"))
    lib.write_state(d, pack_copy)
    gates.record_pack(d)
    manifest = os.path.join(pack_copy, "design-system.json")
    with open(manifest, encoding="utf-8") as f:
        text = f.read()
    with open(manifest, "w", encoding="utf-8") as f:
        f.write(text.replace("{", '{"templateRoles2": {},', 1))
    rc, r = lib.check("deck", d, pack_copy)
    check("pack edited after the plan: check deck refuses, naming the file",
          rc == 1 and "design-system.json" in problems(r), r)
    ok, why = export_refused(d, pack_copy, "pack changed")
    check("pack edited after the plan: the exporter refuses", ok, why)

    # review: an open comment
    d = copy("annotation")
    with open(os.path.join(d, "annotations.json"), "w", encoding="utf-8") as f:
        json.dump({"annotations": [{"id": 1, "status": "open", "slide_file": s3, "comment": "Say which segment grew."}]}, f)
    rc, r = lib.check("review", d, pack)
    check("open review comment: check review refuses", rc == 1 and "open annotation" in problems(r), r)
    ok, why = export_refused(d, pack, "open annotation")
    check("open review comment: the exporter refuses", ok, why)

    # offline: a slide's classes changed after the stylesheet was compiled
    d = copy("offline")
    import deck_offline
    if deck_offline.is_offline_deck(d):
        edit(d, s7, 'class="', 'class="tracking-[0.37em] ')
        why = deck_offline.gate_status(d)
        ok, refused = export_refused(d, pack, "stale")
        check("stale offline stylesheet: the door names it and the exporter refuses",
              bool(why) and "stale" in why and ok, (why, refused))
    else:
        check("stale offline stylesheet: assembly made the deck offline", False, "no vendor stylesheet after assemble_deck.py")

    # fact record: text changed after a clean check
    d = copy("fact")
    lib.run([os.path.join(lib.SCRIPTS, "fact_record.py"), "--deck-dir", d, "--before"], pack)
    lib.run([os.path.join(lib.SCRIPTS, "fact_record.py"), "--deck-dir", d, "--check"], pack)
    edit(d, s3, "124%", "142%")
    rc, r = lib.check("export", d, pack)
    check("fact drift: the door refuses (text changed since the clean fact check)",
          rc == 1 and "fact" in problems(r).lower(), r)
    ok, why = export_refused(d, pack, "fact")
    check("fact drift: the exporter refuses", ok, why)

    # waivers: more than the pack allows
    d = copy("waivers")
    waivers = [{"check": "copy.banned", "slide": s3, "target": f"phrase {i}",
                "reason": "a reason long enough to be a reason", "by": "owner"} for i in range(9)]
    with open(os.path.join(d, "waivers.json"), "w", encoding="utf-8") as f:
        json.dump(waivers, f)
    if browser:
        rc, r = lib.check("deck", d, pack)
        rep = (lib.run_qa(d, pack).get("waivers") or {})
        check("too many waivers: whole-deck QA refuses, its waiver report over the cap",
              rc == 1 and rep.get("over_cap"), (r, {k: rep.get(k) for k in ("count", "max", "over_cap")}))
    else:
        import gates
        gates.record_pass(d, "deck", True)   # stands in for a QA run, so the door reaches its own waiver check
        rc, r = lib.check("export", d, pack)
        check("too many waivers: the door refuses and names them", rc == 1 and "too many waivers" in problems(r), r)
    ok, why = export_refused(d, pack, "QA" if browser else "too many waivers")
    check("too many waivers: the exporter refuses", ok, why)

    # assembly: a slide the state lists is gone from disk
    d = copy("count")
    os.remove(os.path.join(d, s7))
    rc, r = lib.check("assembly", d, pack)
    check("slide count drift: check assembly refuses", rc == 1, r)

    # audits: a slide edited while the read-only audits ran
    d = copy("audits")
    lib.check("audits", d, pack, "--begin")
    edit(d, s2, "</body>", "<!-- an auditor wrote this --></body>")
    rc, r = lib.check("audits", d, pack)
    check("slide changed during the audits: check audits refuses", rc == 1, r)

    # motion: a motion deck with no harness pass
    d = copy("motion")
    lib.write_state(d, pack, motion={"enabled": True})
    rc, r = lib.check("export", d, pack)
    check("motion deck without a harness pass: the door refuses", rc == 1 and "motion" in problems(r), r)
    ok, why = export_refused(d, pack, "motion harness")
    check("motion deck without a harness pass: the exporter refuses", ok, why)

    # export before any QA
    d = lib.fresh_copy(tmp, "defect-noqa", pack)
    for f in files:
        lib.log(d, pack, int(f[:2]), "approved")
    lib.write_state(d, pack, review={"offered": True})
    rc, r = lib.check("export", d, pack)
    check("export before any QA: the door refuses", rc == 1 and "QA" in problems(r), r)
    ok, why = export_refused(d, pack, "QA")
    check("export before any QA: the exporter refuses", ok, why)


def engine_part(browser):
    pack = lib.acme_pack()
    if not pack:
        print("SKIP  the ACME pack is not in this checkout (packs/acme, or imprimatur/design-system in the "
              "public snapshot): the kit cannot run here")
        return 0
    rc, so, se = lib.run([lib.CLI, "doctor"], pack)
    print(f"engine: {lib.PLUGIN}\npack:   {pack}\n")
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-conformance-"))
    try:
        good = good_path(tmp, pack, browser)
        if browser:
            good_export(good, pack)
            reference_qa(tmp, pack)
        planted(tmp, good, pack, browser)
        # the --deck verifier refuses a deck that stopped half way (written, never assembled or reviewed)
        half = lib.fresh_copy(tmp, "half-way", pack)
        rc, so, se = lib.run([os.path.abspath(__file__), "--deck", half], pack)
        check("the --deck verifier refuses a deck that stopped half way",
              rc == 1 and "FAIL  imprimatur next" in so and "FAIL  the export door" in so, (so + se)[-400:])
        # isolation: a sequential deck never counts as isolated, even with no label written
        iso = os.path.join(tmp, "isolation")
        os.makedirs(os.path.join(iso, "blind", "r1"))
        answers = [blind_isolation(iso, {"runner": "sequential"})[0], blind_isolation(iso, {"runner": "subagents"})[0]]
        with open(os.path.join(iso, "blind", "r1", "isolation.json"), "w", encoding="utf-8") as f:
            json.dump({"isolated": False}, f)
        answers.append(blind_isolation(iso, {"runner": "subagents"})[0])
        check("the --deck verifier: a sequential deck is never isolated; a subagent deck is unless a round says not",
              answers == [False, True, False], answers)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} passed" + ("" if browser else "  (no browser: rendering checks skipped)"))
    return 0 if passed == len(results) else 1


# ── an agent's deck ──────────────────────────────────────────────────────────────────────────
def blind_isolation(deck, state):
    """(isolated, why not). A sequential deck's blind critique ran in the session that built the
    deck, label or no label; otherwise a round labelled `"isolated": false` says it was not."""
    if state.get("runner") == "sequential":
        return False, "sequential runner: the building session read the renders"
    rounds = sorted(glob.glob(os.path.join(deck, "blind", "r*", "isolation.json")))
    if any(json.load(open(p, encoding="utf-8")).get("isolated") is False for p in rounds):
        return False, "labelled"
    return True, ""


def adapter_names():
    folder = os.path.join(lib.PLUGIN, "adapters")
    return sorted(n for n in os.listdir(folder) if os.path.isfile(os.path.join(folder, n, "adapter.json")))


def parse_models(pairs):
    """["role=model", …] → {role: model}, for a run whose roles ran different models. The main
    session's model is --model, so `orchestrator` is not a role here."""
    out = {}
    for pair in pairs:
        role, eq, model = pair.partition("=")
        if not (eq and role and model):
            raise ValueError(f"--models takes role=model pairs, not {pair!r}")
        if role == "orchestrator":
            raise ValueError("--models names the roles; the main session's model is --model")
        if role in out:
            raise ValueError(f"--models names {role} twice")
        out[role] = model
    return out


def record_problems(record, adapter, interventions, model, subagent_model=None, models=None):
    """Why a run cannot be recorded as asked: said before the checks run, not after."""
    out = []
    if interventions is None or interventions < 0:
        out.append("--interventions N: how many times someone helped the run (0 for none)")
    if not model:
        out.append("--model NAME: the model the main session ran on")
    if subagent_model and models:
        out.append("--subagent-model or --models, not both: the first when every role ran one model")
    if models:
        try:
            parse_models(models)
        except ValueError as e:
            out.append(str(e))
    if adapter and adapter != "none" and adapter not in adapter_names():
        out.append(f"--adapter {adapter}: no such adapter; one of none, {', '.join(adapter_names())}")
    if " " not in record.strip():
        out.append('--record "<agent> <version>": both, the version last')
    return out


def result_row(record, adapter, runner, isolated, items, interventions, model, subagent_model, models=None):
    """The run's row (conformance-run.json in the deck folder). Supported means every item passes and nobody helped. `models`
    ({role: model}) is on the row only when the roles ran different models; `subagent_model` is
    then null."""
    agent, _, version = record.strip().rpartition(" ")
    row = {"agent": agent, "version": version, "adapter": adapter or "none",
           "date": datetime.date.today().isoformat(), "runner": runner, "isolated": isolated,
           "model": model, "subagent_model": subagent_model, "interventions": interventions,
           "items": items, "supported": bool(items) and all(items.values()) and interventions == 0}
    if models:
        row["models"] = models
    return row


def table_line(row):
    """The README support-table line a contributor proposes for this run (Agent | Version | Roles
    run as | Model in the run | Result)."""
    roles = {"subagents": "subagents", "sequential": "one after another"}.get(row.get("runner"), row.get("runner") or "?")
    model = row.get("model") or "?"
    sub = row.get("subagent_model")
    if row.get("models"):
        model += ", roles: " + ", ".join(f"{k} {v}" for k, v in sorted(row["models"].items()))
    elif sub and sub != model:
        model += f", subagents on {sub}"
    items = row.get("items") or {}
    passed = sum(1 for v in items.values() if v)
    result = (f"supported, {passed} of {len(items)} ({row['date']})" if row.get("supported")
              else f"{passed} of {len(items)} items, {row.get('interventions')} intervention(s) ({row['date']}): say where it stopped")
    return f"| {row['agent']} | {row['version']} | {roles} | {model} | {result} |"


def verify_deck(deck, record=None, adapter=None, interventions=None, model=None, subagent_model=None,
                models=None, json_out=None, predates=()):
    """What CHECKLIST.md asks of a deck an agent built from sample/request.md. `predates`: steps the
    kit's own reference deck was made before (its self-test only; an agent's deck has none)."""
    import gates
    import process
    deck = os.path.abspath(deck)
    pack = lib.acme_pack()
    state = gates.load_state(deck) or {}
    r = process.next_step(deck)
    items = {}

    def item(key, name, ok, detail=""):
        items[key] = bool(ok)
        check(name, ok, detail)

    item("runner", f"the runner is recorded ({state.get('runner')})", state.get("runner") in process.RUNNERS)
    sid = (r.get("step") or {}).get("id")
    item("all_steps", "imprimatur next: every step done (DONE)" + (
         f" — or stopped at {sid}, a step this reference deck was made before" if sid in predates else ""),
         r.get("step") is None or sid in predates, sid)
    item("skeleton", "the skeleton approval is on record", (state.get("skeleton") or {}).get("approved"))
    item("accepted", "the acceptance is on record", (state.get("review") or {}).get("accepted"))
    g = state.get("gates") or {}
    kinds = ("plan", "audits", "blind", "assembly", "review", "deck")
    item("gates_passed", "plan, audits, blind verdict, assembly, review and deck checks recorded as passed",
         all((g.get(k) or {}).get("pass") for k in kinds), {k: (g.get(k) or {}).get("pass") for k in kinds})
    at = {k: (g.get(k) or {}).get("at", "") for k in ("plan", "audits", "assembly", "review")}
    item("gates_order", "the checks ran in pipeline order (plan < audits < assembly ≤ review)",
         all(at.values()) and at["plan"] < at["audits"] < at["assembly"] <= at["review"], at)
    ok, why = gates.recorded_current(deck, "deck", state)
    item("qa_current", "the last whole-deck QA covers the files as they are", ok, why)
    rc, door = lib.check("export", deck, pack or "")
    item("door", "the export door opens on the deck as it is", rc == 0, problems(door))
    slides = [s for s in state.get("slides", []) or [] if s.get("file")]
    want = lib.requested_slides()
    item("slides", f"{want} slides, as asked ({len(slides)})", len(slides) == want)
    try:
        meta = json.load(open(os.path.join(deck, "deck-metadata.json"), encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    exports = meta.get("exports") or {}
    pdfs = [p if os.path.isabs(p) else os.path.join(deck, p)
            for p in (exports.values() if isinstance(exports, dict) else exports)
            if isinstance(p, str) and p.endswith(".pdf")]
    pdf = next((p for p in pdfs if os.path.isfile(p)), None)
    fp = gates.load_record(deck).get("pack")
    changed = gates.pack_problems(deck)
    item("pack", "the pack is the one the plan was checked against", bool(fp) and not changed,
         changed or "no pack fingerprint on record (the plan never passed under an engine that takes one)")
    item("export", "the PDF named in deck-metadata.json → exports exists", pdf, exports)
    if pdf:
        rc, so, se = lib.run([VERIFY_PDF, "--pdf", pdf, "--deck-dir", deck], pack or "", timeout=600)
        item("export_verified", "the PDF passes verify_pdf_export.py", rc == 0, (so + se)[-300:])
    isolated, why = blind_isolation(deck, state)
    if state.get("runner") == "sequential":
        hand = sorted(os.listdir(os.path.join(deck, "handoff"))) if os.path.isdir(os.path.join(deck, "handoff")) else []
        item("handoffs", f"sequential: hand-off files written ({len(hand)})", len(hand) >= 4, hand)
    print(f"  blind critique isolated: {'yes' if isolated else f'no ({why})'}")
    passed = sum(items.values())
    print(f"\n{passed}/{len(items)} items pass")
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump({"items": items, "isolated": isolated, "step": (r.get("step") or {}).get("id"),
                       "runner": state.get("runner")}, f, indent=2)
    if record:
        if state.get("runner") == "subagents" and not (subagent_model or models):
            print("not recorded: --subagent-model NAME: the model the roles ran on (it can differ from the main "
                  "one), or --models ROLE=MODEL … when they ran different ones")
            return 2
        row = result_row(record, adapter, state.get("runner"), isolated, items, interventions, model,
                         subagent_model, parse_models(models) if models else None)
        out = os.path.join(deck, lib.RUN_FILE)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(row, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"\nthe run's row: {out}")
        print("to add it to the README's support table, propose this line in a merge request, with this")
        print("output in its description (CHECKLIST.md § 4):\n")
        print(table_line(row))
    return 0 if passed == len(items) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip(),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--deck", help="verify a deck an agent built from sample/request.md")
    ap.add_argument("--record", metavar="AGENT VERSION", help="with --deck: write the run's row into the deck folder and print the support-table line to propose")
    ap.add_argument("--adapter", help="with --record: the adapter the agent ran with (default none)")
    ap.add_argument("--interventions", type=int, help="with --record: times someone helped the run")
    ap.add_argument("--model", help="with --record: the main session's model")
    ap.add_argument("--subagent-model", help="with --record, on a subagents run: the model every role ran")
    ap.add_argument("--models", nargs="+", metavar="ROLE=MODEL",
                    help="with --record, instead of --subagent-model: each role's model, when they differed")
    ap.add_argument("--json", metavar="FILE", help="with --deck: also write the items as JSON")
    a = ap.parse_args(argv)
    if a.record:
        bad = (["--record needs --deck"] if not a.deck else
               record_problems(a.record, a.adapter, a.interventions, a.model, a.subagent_model, a.models))
        if bad:
            print("not recorded:\n  " + "\n  ".join(bad), file=sys.stderr)
            return 2
    if a.deck:
        return verify_deck(a.deck, a.record, a.adapter, a.interventions, a.model, a.subagent_model,
                           a.models, a.json)
    return engine_part(not a.no_browser)


if __name__ == "__main__":
    sys.exit(main())
