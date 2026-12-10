#!/usr/bin/env python3
"""
imprimatur next — which step of the deck pipeline is due, who does it, and how.

The orchestrator skill describes ten phases in prose; an agent that keeps the whole process
in its head drifts the same way a long session does. `next` reads the deck folder and
`deck-state.json` and names the first step that is not done, with everything needed to do it:

    imprimatur next --deck-dir D [--json]
    imprimatur next --deck-dir D --set-runner subagents|sequential
    imprimatur next --deck-dir D --record skeleton-approved|accepted|pack-accepted
    imprimatur blind --deck-dir D [--round N]      the blind pass in a session with no subagents

Every answer starts with the header line every role needs (PLUGIN · PACK · DECK · DS_NAME),
then the step: phase, title, role(s), the role's brief, its inputs and expected outputs, the
check to run after, and the detail reference. The fixed part of every step comes from
pipeline.json → steps, the briefs from roles/; when an adapter under adapters/ recognises the
agent this runs in (its `detect`), `how` is printed in that agent's own words. `next` never writes a check result: the checks
(`imprimatur check …`, whole-deck qa.py, motion_harness.py) record theirs in deck-state.json →
gates, and a step is done only when its outputs exist AND its check passed. So `next` cannot
move past a failed check, and when a later edit undoes an earlier step (a slide back to
`revised`), it goes back to that step.

Runner. How roles run on this agent is recorded once, at intake, in deck-state.json →
`runner`: `subagents` (each role a fresh agent of its own — the isolation the pipeline was
designed with) or `sequential` (one session does every role in turn). In sequential mode each
role ends by writing `handoff/<step>-<role>.md` (what it produced, which files, what is open;
≤ 2 KB), the next role reads only its brief and that file, and a role step is not done until
its hand-off exists. Continuing a role = the same brief, its own previous hand-off and the new
findings file.

Three decisions belong to the user and are recorded, on their word, with --record:
`skeleton-approved` (phase 2), `accepted` (the end of phase 9), and `pack-accepted` (the
design-system pack changed after the plan was checked, and the change is theirs: the pack's
fingerprint is taken again; until then every check refuses).
"""
import argparse
import glob
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
SKILL = os.path.join(PLUGIN, "skills", "imprimatur")
REF = os.path.join(SKILL, "references")
CHUNK = 5
RUNNERS = ("subagents", "sequential")
RECORDS = {"skeleton-approved": ("skeleton", "approved"), "accepted": ("review", "accepted"),
           "pack-accepted": None}                     # the engine's record, not deck-state.json


# ── what the deck folder says ────────────────────────────────────────────────────────────────
class Deck:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.state = gates.load_state(self.path) or {}

    def has(self, rel):
        return os.path.isfile(os.path.join(self.path, rel))

    def gate(self, name):
        return (self.state.get("gates") or {}).get(name) or {}

    def passed(self, name):
        return bool(self.gate(name).get("pass"))

    def current(self, name):
        ok, _ = gates.recorded_current(self.path, name, self.state)
        return ok

    @property
    def slides(self):
        return [s for s in self.state.get("slides", []) or [] if s.get("file")]

    @property
    def motion(self):
        return gates.motion_enabled(self.state)

    @property
    def runner(self):
        return self.state.get("runner")

    def handoff(self, step, role, suffix=""):
        return os.path.join("handoff", f"{step}-{role}{suffix}.md")

    def handed_off(self, step, role, suffix=""):
        return self.runner != "sequential" or self.has(self.handoff(step, role, suffix))

    def chunks(self, statuses=None):
        """Consecutive runs of ≤ 5 slides (whose status is in `statuses`, when given). With no
        statuses: the plan's chunks, which the hand-off files are named after."""
        nums = sorted(s["n"] for s in self.slides if isinstance(s.get("n"), int)
                      and (statuses is None or s.get("status") in statuses))
        out, run = [], []
        for n in nums:
            if run and (n != run[-1] + 1 or len(run) == CHUNK):
                out.append(run)
                run = []
            run.append(n)
        if run:
            out.append(run)
        return out

    def drift(self):
        """Resume check: slide files on disk that deck-state.json does not know, and rows whose
        file is missing (state-tracking § 3 — archive the first, fix the second)."""
        try:
            on_disk = {f for f in os.listdir(self.path) if gates.SLIDE_RE.match(f)}
        except OSError:
            return []
        known = {s["file"] for s in self.slides}
        out = []
        if known:
            out += [f"{f} is on disk but not in deck-state.json — archive it to _archive/<date>/"
                    for f in sorted(on_disk - known)]
        out += [f"slide {s.get('n')} ({s['file']}) is in deck-state.json but not on disk"
                for s in self.slides if s["file"] not in on_disk and s.get("status") != "pending"]
        return out


# ── the steps ────────────────────────────────────────────────────────────────────────────────
def load_pipeline():
    with open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8") as f:
        return json.load(f)


PIPELINE = load_pipeline()
STEPS = {s["id"]: s for s in PIPELINE["steps"]}


def brief_of(role):
    r = PIPELINE["roles"].get(role)
    return os.path.join(PLUGIN, r["brief"]) if r else os.path.join(PLUGIN, "roles", f"{role}.md")


def step(sid, key, title, roles, ref, inputs, outputs, check=None, record=None, note=None, failed=None):
    return {"id": sid, "key": key, "title": title, "roles": roles, "ref": ref, "inputs": inputs,
            "outputs": outputs, "check": check, "record": record, "note": note, "failed": failed}


def failed_note(d, name):
    g = d.gate(name)
    if g and not g.get("pass"):
        return f"the last `check {name}` failed ({g.get('at', '?')}): fix what it listed, then run it again"
    return None


def adapter_here():
    """The adapter whose `detect` matches this environment (an environment variable it names is
    set, or one of `env_equals` has the given value), else None. Exact values are tried first: an
    agent's extension that names itself wins over a variable another agent may also set. The
    adapter folders hold the agent's own words; this code names no agent."""
    found = []
    for p in sorted(glob.glob(os.path.join(PLUGIN, "adapters", "*", "adapter.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                found.append(json.load(f))
        except (OSError, ValueError):
            continue
    for a in found:
        eq = (a.get("detect") or {}).get("env_equals") or {}
        if eq and all(os.environ.get(k) == v for k, v in eq.items()):
            return a
    for a in found:
        if any(os.environ.get(v) for v in (a.get("detect") or {}).get("env", [])):
            return a
    return None


def steps(d):
    """Every step in order, each with done(d) -> bool and describe(d) -> step dict. The fixed part
    of each step (title, roles, inputs, outputs, check, reference) comes from pipeline.json →
    steps; what depends on the deck (chunks, hand-offs, the runner) is added here."""
    D = shlex.quote(d.path)                       # commands below are pasted into a shell
    seq = d.runner == "sequential"
    fills = {"{imprimatur}": shlex.quote(os.path.join(PLUGIN, "bin", "imprimatur")),
             "{scripts}": shlex.quote(os.path.join(PLUGIN, "scripts")), "{deck}": D,
             "{not_isolated}": " --not-isolated" if seq else ""}

    def fill(t):
        for k, v in fills.items():
            t = t.replace(k, v)
        return t

    def base(sid, **over):
        p = STEPS[sid]
        ref = p["ref"].split(" § ")
        st = step(p["id"], p["key"], p["title"], list(p["roles"]),
                  os.path.join(PLUGIN, ref[0]) + (f" § {ref[1]}" if len(ref) > 1 else ""),
                  list(p["inputs"]), list(p["outputs"]),
                  check=fill(p["check"]) if p.get("check") else None, record=p.get("record"),
                  note=p.get("note"), failed=failed_note(d, p["gate"]) if p.get("gate") else None)
        st.update(over)
        return st

    def handoffs(sid, roles):
        return [d.handoff(sid, r) for r in roles] if seq else []

    def s1():
        return base("1")

    def s2():
        return base("2")

    def s3():
        st = base("3")
        st["outputs"] += handoffs("3", ["deck-narrative"])
        return st

    def s4a():
        return base("4a")

    def chunk_todo():
        """Plan chunks still to build: a slide not written yet, or (sequential) no hand-off."""
        pend = {s["n"] for s in d.slides if s.get("status") in ("pending", "planned")}
        return [c for c in d.chunks() if pend & set(c)
                or (seq and not d.has(d.handoff("4b", "deck-designer", f"-{c[0]}-{c[-1]}")))]

    def s4b():
        todo = chunk_todo()
        outs = [f"slides {c[0]}-{c[-1]} written and logged (log_slide.py --status written)" for c in todo] or \
               ["every slide written"]
        if seq:
            outs += [d.handoff("4b", "deck-designer", f"-{c[0]}-{c[-1]}") for c in todo]
        note = (f"chunks still to build: {', '.join(f'{c[0]}-{c[-1]}' for c in todo)} — "
                + ("one chunk at a time, the designer brief each time" if seq
                   else "one fresh designer per chunk, all at once")) if todo else \
            "every slide is written: run the whole-deck check"
        st = base("4b", outputs=outs, note=note)
        if todo:
            st["check"] = (" ; ".join(fill(f"{{imprimatur}} check chunk --deck-dir {{deck}} --slides {c[0]}-{c[-1]}")
                                      for c in todo[:3]) + (" …" if len(todo) > 3 else ""))
        return st

    def s5():
        st = base("5", note=("blind pass without subagents: imprimatur blind --deck-dir D first" if seq else None))
        st["outputs"] += handoffs("5", st["roles"])
        return st

    def s6():
        left = [f"{s.get('n')} ({s.get('status')})" for s in d.slides if s.get("status") != "approved"]
        blind = d.gate("blind")
        notes = ([f"not approved yet: {', '.join(left[:10])}"] if left else []) + (
            [] if blind.get("pass") else
            [f"the blind verdict is {blind.get('verdict')} (round {blind.get('round')}): re-check after the "
             "revision, or escalate at the round cap" if blind else
             "no blind verdict on record: run blind_crit.py verdict on the critic's report"])
        st = base("6", note="; ".join(notes) or None)
        st["outputs"] += handoffs("6", ["deck-designer"])
        return st

    def s7():
        return base("7")

    def s7b():
        bespoke = [s.get("n") for s in d.slides if s.get("visual") in ("bespoke", "pipeline", "chart")]
        st = base("7b", note=(f"slides with a bespoke visual for the motion director: {bespoke}" if bespoke else None))
        if bespoke:
            st["roles"].append("motion-director")
            st["outputs"] += handoffs("7b", ["motion-director"])
        return st

    def s8():
        st = base("8")
        if d.motion:
            st["roles"].append("motion-crit")
        return st

    def s9():
        return base("9")

    def s10():
        return base("10")

    def all_approved():
        return bool(d.slides) and all(s.get("status") == "approved" for s in d.slides)

    def exports_recorded():
        try:
            with open(os.path.join(d.path, "deck-metadata.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            return False
        return bool(meta.get("exports"))

    return [
        (s1, lambda: d.has("deck-brief.md") and d.has("design-decisions.md") and "motion" in d.state),
        (s2, lambda: bool((d.state.get("skeleton") or {}).get("approved"))),
        (s3, lambda: d.has("narrative-outline.md") and d.handed_off("3", "deck-narrative")),
        (s4a, lambda: d.passed("plan") and bool(d.slides) and bool(d.state.get("design_system"))),
        (s4b, lambda: bool(d.slides) and all(s.get("status") in gates.DONE_STATUSES for s in d.slides)
            and d.passed("deck") and not chunk_todo()),
        (s5, lambda: d.passed("audits") and all(d.handed_off("5", r) for r in STEPS["5"]["roles"])),
        (s6, lambda: all_approved() and d.passed("deck") and d.passed("blind")
            and d.handed_off("6", "deck-designer")),
        (s7, lambda: d.passed("assembly")),
        (s7b, lambda: (not d.motion) or d.current("motion")),
        (s8, lambda: d.current("deck")),
        (s9, lambda: d.passed("review") and bool((d.state.get("review") or {}).get("accepted"))
            and all_approved() and d.current("deck")),
        (s10, exports_recorded),
    ]


def header(d):
    try:
        import ds_config
        root = ds_config.find_root(deck_dir=d.path)
        name = ds_config.load(explicit=root).name if root else "<no pack>"
    except (Exception, SystemExit):  # noqa: BLE001
        root, name = None, "<no pack>"
    return f"PLUGIN={PLUGIN} · PACK={root or '<unset>'} · DECK={d.path} · DS_NAME={name}"


def how(d, st, adapter=None):
    """How to run this step's roles on this agent: the matching adapter's words when one
    matches, else the neutral ones."""
    roles = [r for r in st["roles"] if r not in ("orchestrator", "user")]
    hw = (adapter or {}).get("how", {})
    if not roles:
        return hw.get("orchestrator") or "you (the session running the pipeline) do this step"
    if d.runner == "sequential":
        return ("one role at a time in this session: read only the role's brief "
                + ", ".join(brief_of(r) for r in roles)
                + " (its instructions), the inputs listed, and the previous role's hand-off; do the "
                  "work; write the hand-off file named in the outputs (what you produced, which files, "
                  "what is open; ≤ 2 KB) before the next role starts")
    if hw.get("subagents"):
        return f"roles {', '.join(roles)}: {hw['subagents']}"
    return ("spawn one fresh agent per role (" + ", ".join(roles)
            + ") with the header line and the paths; each brief: " + ", ".join(brief_of(r) for r in roles))


def next_step(deck):
    d = Deck(deck)
    adapter = adapter_here()
    out = {"header": header(d), "deck": d.path, "runner": d.runner, "agent": (adapter or {}).get("agent"),
           "drift": d.drift(), "done": []}
    if d.runner not in RUNNERS:
        out["step"] = step("0", "runner", "Record how roles run on this agent", ["orchestrator"], f"{SKILL}/SKILL.md",
                           ["whether this agent can start a fresh sub-agent per role"],
                           ["deck-state.json → runner"],
                           note=f"imprimatur next --deck-dir {shlex.quote(d.path)} --set-runner subagents   (each role its own agent)  "
                                f"or  --set-runner sequential   (one session, roles in turn, hand-off files)")
        out["step"]["how"] = "you decide once, at intake"
        changed = gates.pack_problems(d.path)
        if changed:
            out["step"]["failed"] = "; ".join(changed) + " — " + gates.pack_fix(d.path)
        return out
    changed = gates.pack_problems(d.path)
    for describe, done in steps(d):
        st = describe()
        if done():
            out["done"].append(st["id"])
            continue
        st["how"] = how(d, st, adapter)
        if changed:
            st["failed"] = "; ".join(changed) + " — " + gates.pack_fix(d.path)
        out["step"] = st
        return out
    out["step"] = None
    return out


def print_human(r):
    print(r["header"])
    for w in r["drift"]:
        print(f"  drift: {w}")
    st = r["step"]
    if st is None:
        print("DONE — every step of the pipeline is complete (exports recorded).")
        return
    print(f"NEXT  {st['id']} · {st['title']}" + (f"   (done: {', '.join(r['done'])})" if r["done"] else ""))
    if st.get("failed"):
        print(f"  BLOCKED: {st['failed']}")
    print(f"  who:     {', '.join(st['roles'])}" + (f"   (agent: {r['agent']})" if r.get("agent") else ""))
    print(f"  how:     {st['how']}")
    print(f"  detail:  {st['ref']}")
    print(f"  inputs:  {'; '.join(st['inputs'])}")
    print(f"  outputs: {'; '.join(st['outputs'])}")
    if st.get("check"):
        print(f"  check:   {st['check']}")
    if st.get("record"):
        print(f"  record:  imprimatur next --deck-dir {shlex.quote(r['deck'])} --record {st['record']}")
    if st.get("note"):
        print(f"  note:    {st['note']}")


def set_runner(deck, runner):
    with gates._lock(deck):
        state = gates.load_state(deck) or {}
        state["runner"] = runner
        _save(deck, state)


def record_decision(deck, what):
    if what == "pack-accepted":
        gates.record_pack(deck)
        return
    key, field = RECORDS[what]
    with gates._lock(deck):
        state = gates.load_state(deck) or {}
        state.setdefault(key, {})[field] = True
        _save(deck, state)


def _save(deck, state):
    p = os.path.join(deck, gates.STATE)
    tmp = f"{p}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, p)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur next", description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--deck-dir", default=os.environ.get("DECK") or ".")
    ap.add_argument("--set-runner", choices=RUNNERS)
    ap.add_argument("--record", choices=sorted(RECORDS))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    if not os.path.isdir(deck):
        print(f"imprimatur next: no such deck folder: {deck}", file=sys.stderr)
        return 2
    if args.set_runner:
        set_runner(deck, args.set_runner)
    if args.record:
        record_decision(deck, args.record)
    try:
        r = next_step(deck)
    except gates.GateError as e:
        print(f"imprimatur next: {e}", file=sys.stderr)
        return 3
    if args.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
    else:
        print_human(r)
    return 0


# ── the blind pass without subagents ─────────────────────────────────────────────────────────
BLIND_INSTRUCTION = """\
Blind pass, round {n}, in a session that is not isolated. From here until the report is saved:
  1. Open ONLY the PNG files in {folder} (and, on a re-check, findings.md there). Nothing else:
     not the brief, the plan, the outline, the slide HTML, or what you remember of them.
  2. Follow the blind-crit brief: {brief}.
  3. Save the report to {folder}/report.md, then run:
     {verdict}
This run is recorded as not isolated ({folder}/isolation.json); it counts toward the audit
gate, labelled, and the verdict prints the label."""


def blind_main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur blind",
                                 description="Prepare the blind pass for a session with no subagents.")
    ap.add_argument("--deck-dir", default=os.environ.get("DECK") or ".")
    ap.add_argument("--round", type=int, default=1)
    args = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    folder = os.path.join(deck, "blind", f"r{args.round}")
    pngs = sorted(f for f in os.listdir(folder) if f.endswith(".png")) if os.path.isdir(folder) else []
    if not pngs:
        print(f"imprimatur blind: no renders in {folder} — run python3 "
              f"{shlex.quote(os.path.join(PLUGIN, 'scripts', 'blind_crit.py'))} render --deck-dir "
              f"{shlex.quote(deck)} --round {args.round} first",
              file=sys.stderr)
        return 2
    with open(os.path.join(folder, "isolation.json"), "w", encoding="utf-8") as f:
        json.dump({"isolated": False, "renders": len(pngs)}, f)
    verdict = (f"python3 {shlex.quote(os.path.join(PLUGIN, 'scripts', 'blind_crit.py'))} verdict "
               f"--deck-dir {shlex.quote(deck)} --round {args.round}")
    print(BLIND_INSTRUCTION.format(n=args.round, folder=folder, brief=brief_of("blind-crit"), verdict=verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
