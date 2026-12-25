#!/usr/bin/env python3
"""
imprimatur next — which step of the deck pipeline is due, who does it, and how.

The orchestrator skill describes ten phases in prose; an agent that keeps the whole process
in its head drifts the same way a long session does. `next` reads the deck folder and
`deck-state.json` and names the first step that is not done, with everything needed to do it:

    imprimatur next --deck-dir D [--json]
    imprimatur next --deck-dir D --set-runner subagents|sequential
    imprimatur next --deck-dir D --set-flow fast|daily|standard  fast: one builder and one critic per slide, all at once,
                                                  from one contract (references/fast-flow.md); daily: one command,
                                                  no agents, the cheapest (references/daily-flow.md); default: standard
    imprimatur next --deck-dir D --set-models strongest|mix|custom [--model GROUP=MODEL]…
                                                   which models build the deck (tiers.py); default: strongest
    imprimatur next --deck-dir D --record skeleton-approved|accepted|pack-accepted
    imprimatur next --deck-dir D --handoff [--note "…"]…   write the phase-boundary hand-off
    imprimatur next --deck-dir D --resume          a fresh session's first command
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

Phase boundaries. The session running the pipeline is its most expensive context: every turn
re-reads everything before it. At the boundaries in pipeline.json → boundaries (after design,
after the audits and revisions, after the review) nothing of the conversation so far is needed
again, so the session ends there. `next` names a boundary that has no hand-off yet; `--handoff`
writes `handoff/session-<next step>.md` from the deck folder (done steps, the slides' status,
the gates, what is open, the reports on disk) plus the session's own `--note` lines (what the
user said that no file records), and prints the one line that resumes it. `--resume`, the
first command of the fresh session, prints that hand-off, the slide tracker and the due step:
together with the skill's section for that step, that is all the new session reads.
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
import scene_files  # noqa: E402
import tiers  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
SKILL = os.path.join(PLUGIN, "skills", "imprimatur")
REF = os.path.join(SKILL, "references")
CHUNK = 3                     # a designer's context grows with every slide it holds (measured
                              # 17.5 K → 128–220 K across five), so chunks stay small
AUDIT_GROUP = 5               # slides one brand-audit instance takes: it boots on the pack, the brief
                              # and the plan whatever it audits, so one slide each pays ten boots
SOLO = ("bespoke", "chart", "pipeline")   # a slide with its own visual gets a designer of its own
RUNNERS = ("subagents", "sequential")
FLOWS = ("standard", "fast", "daily")
RECORDS = {"skeleton-approved": ("skeleton", "approved"), "accepted": ("review", "accepted"),
           "pack-accepted": None}                     # the engine's record, not deck-state.json


# ── what the deck folder says ────────────────────────────────────────────────────────────────
class Deck:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.state = gates.load_state(self.path) or {}
        # {slide: tier} while the model mix applies here (tiers.py), else {}: chunks then split by tier
        self.tiers = ({n: t["tier"] for n, t in tiers.slide_tiers(self.path, self.state).items()}
                      if tiers.active(self.state, adapter_here()) else {})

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

    @property
    def fast(self):
        """The fast flow: only where each role is an agent of its own, since builders and critics wait for each other."""
        return self.state.get("flow") == "fast" and self.runner != "sequential"

    @property
    def daily(self):
        """The daily flow: one command draws the deck by single model calls; it starts no agent, so any runner will do."""
        return self.state.get("flow") == "daily"

    def handoff(self, step, role, suffix=""):
        return os.path.join("handoff", f"{step}-{role}{suffix}.md")

    def handed_off(self, step, role, suffix=""):
        return self.runner != "sequential" or self.has(self.handoff(step, role, suffix))

    def chunks(self, statuses=None):
        """Consecutive runs of ≤ CHUNK slides (whose status is in `statuses`, when given); a slide
        whose visual is bespoke, a chart or a pipeline is a chunk of its own. With the mix or an own pick,
        slides of different tiers never share one. With no statuses:
        the plan's chunks, which the hand-off files are named after."""
        rows = sorted((s for s in self.slides if isinstance(s.get("n"), int)
                       and (statuses is None or s.get("status") in statuses)), key=lambda s: s["n"])
        out, run = [], []
        for s in rows:
            n, solo = s["n"], s.get("visual") in SOLO
            if run and (solo or n != run[-1] + 1 or len(run) == CHUNK or self.tiers.get(n) != self.tiers.get(run[-1])):
                out.append(run)
                run = []
            run.append(n)
            if solo:
                out.append(run)
                run = []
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


# ── which slides the motion director takes ───────────────────────────────────────────────────
# A slide carries its point through a visual or an order: its plan row's visual is bespoke, a
# chart or a pipeline, or its brief (Structure: / Visual:) or its template names one of these
# shapes. A cover, divider, breather or closing (the pack's templateRoles) never does.
DIRECTED_VISUALS = ("bespoke", "pipeline", "chart")
ORDER_RE = re.compile(r"\b(?:chart|graph|diagram|map|timeline|roadmap|gantt|milestones?|kpis?|metrics?|"
                      r"table|matrix|process|pipeline|flow|funnel|steps?|phases?|stages?|ladder|staircase|"
                      r"sequence|journey|cycle|waterfall)\b", re.I)


def _title_only_stems(d):
    """The pack's cover, closing and breather templates (templateRoles), plus the deck's own
    breathers: slides whose point is their title."""
    try:
        import ds_config
        root = ds_config.find_root(deck_dir=d.path)
        roles = (ds_config.load(explicit=root).get("templateRoles") or {}) if root else {}
    except (Exception, SystemExit):  # noqa: BLE001
        roles = {}
    out = set()
    for k in ("cover", "closing", "breather", "divider", "agenda"):
        v = roles.get(k) or []
        out.update(v if isinstance(v, list) else [v])
    out.update(d.state.get("breathers") or [])
    return out


def _brief_shapes(d):
    """{slide number: the brief's Structure: and Visual: text} from narrative-outline.md."""
    p = os.path.join(d.path, "narrative-outline.md")
    out = {}
    try:
        import narrative_brief
        with open(p, encoding="utf-8") as f:
            _, briefs, _ = narrative_brief.split_outline(f.read())
    except (OSError, ImportError, SystemExit):
        return out
    for n, lines in briefs.items():
        parts = []
        for l in lines[1:]:
            m = re.match(r"^\s*(Structure|Visual)\s*:\s*(.*)$", l)
            if m and not (m.group(1) == "Visual" and re.match(r"none\b", m.group(2).strip(), re.I)):
                parts.append(m.group(2))       # "Visual: none (…)" names what is not there
        out[n] = " ".join(parts)
    return out


THESIS_ROW_RE = re.compile(r"^\s*\|\s*(?:slide\s*)?0*(\d+)\b[^|]*\|")


def _thesis_rows(d):
    """The slide numbers with a row in motion-thesis.md's per-slide table (`| 3 | <point> | …`):
    the narrative named them as slides whose point the motion tells."""
    try:
        with open(os.path.join(d.path, "motion-thesis.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return set()
    out, in_table = set(), False
    for line in text.splitlines():
        if re.match(r"^\s*#{2,}\s*per[- ]slide", line, re.I):
            in_table = True
            continue
        if in_table and re.match(r"^\s*#", line):
            break
        m = THESIS_ROW_RE.match(line) if in_table else None
        if m:
            out.add(int(m.group(1)))
    return out


MOVES_RE = re.compile(r"^\W*Moves\W*:\s*(.*)$", re.I | re.M)


def moves_slides(d):
    """The slides motion-thesis.md names on its `Moves:` line (`6 — the hot trailer jumps the queue;
    8 — …`): their point is a thing that moves, which no label can say. None without the line."""
    try:
        with open(os.path.join(d.path, "motion-thesis.md"), encoding="utf-8") as f:
            said = MOVES_RE.findall(f.read())
    except OSError:
        return None
    if not said:
        return None
    return {int(m.group(1)) for line in said for part in line.split(";") for m in [re.match(r"\W*(?:slides?\s*)?0*(\d+)\b", part, re.I)] if m}


def labelled_slides(d):
    """The slides whose designer marked the parts of the drawing (`data-part`, `data-beat`): a script
    makes their scene (motion_labels.py)."""
    out = set()
    for s in d.slides:
        try:
            with open(os.path.join(d.path, str(s.get("file") or "")), encoding="utf-8") as f:
                html = f.read()
        except OSError:
            continue
        if re.search(r"\bdata-part\s*=", html) and re.search(r"\bdata-beat\s*=", html):
            out.add(s.get("n"))
    return out


def director_slides(d):
    """The slides the motion director writes a scene for: those the thesis names on its `Moves:`
    line, and of the slides that carry their point through a visual or an order (visual_slides)
    those nobody labelled. A deck without labels and without the line: all of visual_slides."""
    moves, labelled = moves_slides(d), labelled_slides(d)
    if d.daily:            # a daily deck moves by its labels alone
        return []
    if d.fast:             # its builders hand in the scenes themselves; a dropped one plays from its labels
        return sorted(n for n in visual_slides(d) if n not in labelled and
                      not any(s.get("n") == n and s.get("file") in scene_files.directed(d.path) for s in d.slides))
    return sorted((moves or set()) | {n for n in visual_slides(d) if n not in labelled})


def visual_slides(d):
    """The slides whose point is told by a visual or an order: those the keywords find (a brief's Structure: /
    Visual:, the template's name, a chart / bespoke / pipeline visual), title-only templates
    aside, united with every slide that has a row in motion-thesis.md (the thesis wins: a slide
    it gives an order to is directed whatever its template)."""
    title_only = _title_only_stems(d)
    shapes = _brief_shapes(d)
    rows = _thesis_rows(d)
    out = []
    for s in d.slides:
        n, tpl = s.get("n"), str(s.get("template") or "")
        if n in rows:
            out.append(n)
            continue
        if tpl in title_only:
            continue
        brief = shapes.get(n, "")
        if s.get("visual") in DIRECTED_VISUALS or ORDER_RE.search(brief) \
                or ORDER_RE.search(tpl.replace("-", " ")):
            out.append(n)
    return out if d.slides else sorted(rows)


# ── the steps ────────────────────────────────────────────────────────────────────────────────
def load_pipeline():
    with open(os.path.join(PLUGIN, "pipeline.json"), encoding="utf-8") as f:
        return json.load(f)


PIPELINE = load_pipeline()
STEPS = {s["id"]: s for s in PIPELINE["steps"] + [x for f in (PIPELINE.get("flows") or {}).values() for x in f["steps"]]}
BOUNDARIES = {b["before"]: b for b in PIPELINE.get("boundaries", [])}
HANDOFF_MAX = 2500            # bytes: the hand-off is read on every turn of the next session


def brief_of(role):
    r = PIPELINE["roles"].get(role)
    return os.path.join(PLUGIN, r["brief"]) if r else os.path.join(PLUGIN, "roles", f"{role}.md")


def step(sid, key, title, roles, ref, inputs, outputs, check=None, record=None, note=None, failed=None):
    return {"id": sid, "key": key, "title": title, "roles": roles, "ref": ref, "inputs": inputs,
            "outputs": outputs, "check": check, "record": record, "note": note, "failed": failed}


def failed_note(d, name):
    for kind in (gates.MOTION_RUNS if name == "motion" else (name,)):      # the motion gate is three recorded runs
        g = d.gate(kind)
        if g and not g.get("pass"):
            run = "" if kind == name else f" ({kind})"
            return f"the last `check {name}`{run} failed ({g.get('at', '?')}): fix what it listed, then run it again"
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
                found.append({**json.load(f), "_folder": os.path.basename(os.path.dirname(p))})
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
        st = base("2")
        if d.fast or d.daily:
            st["outputs"].append("approved-story.md: per slide a line `N · <title as approved>`, under it its message, its words and figures")
        return st

    def busy():
        """A loaded machine makes every check of a fast or daily deck several times slower: say so before the start."""
        load, cpus = os.getloadavg()[0], os.cpu_count() or 1
        return [f"this machine is busy (load {load:.0f} on {cpus} cores): the checks will be slower than usual"] if load > cpus else []

    def s3f():
        return base("3f", note="; ".join(["in the same message start step 4f's roles, one slide-builder and one slide-crit per slide of the "
                                          "approved story (`Slide: N`): they wait for the release by themselves", "put every `ASK THE OWNER` line to the user at once; "
                                          "the build goes on meanwhile"] + busy()))

    def s4f():
        import fast_deck
        left = fast_deck.unsettled(d.path)
        st = base("4f", note="; ".join(([f"one slide-builder and one slide-crit per slide, all at once, `Slide: N` in each prompt; still open: {_spec(left)}"] if left else
                                         ["every slide is in: run the whole-deck check"])
                                        + [fill("the deck so far, to watch: {imprimatur} fast watch --deck-dir {deck}")] + busy()))
        st["failed"] = ambition_failed() if not left else None
        st["spawn"] = {"chunks": [[n] for n in left]}
        return st

    def s4d():
        return base("4d", note="; ".join(["start it in the background: 10 to 20 minutes for ten slides", "put every `ASK THE OWNER` and `SPOKEN, NOT SHOWN` "
                                          "line it prints to the user", "its last lines say what it cost, which slides to look at yourself and what is left",
                                          fill("a deck finding it left: fix it, then {imprimatur} check deck --deck-dir {deck}; running this step again asks the critic again")]
                                         + busy()), failed=failed_note(d, "deck") or ambition_failed())

    def s3():
        st = base("3")
        st["outputs"] += handoffs("3", ["deck-narrative"])
        return st

    def s4a():
        return base("4a")

    def s4art():
        st = base("4art")
        st["outputs"] += handoffs("4art", ["art-director"])
        return st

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
        if not seq:
            groups = audit_groups({n for c in todo for n in c})
            if groups:
                g = _spec(groups[0])
                note += ("; brand audit, one role instance per group of landed slides: "
                         + ", ".join(_spec(x) for x in groups)
                         + fill(f" (for each: {{imprimatur}} check chunk --deck-dir {{deck}} --slides {g} && "
                                f"{{imprimatur}} check audits --deck-dir {{deck}} --begin --slides {g}, then "
                                f"brand-audit with `Chunk: slides {g}`, its report in audits/brand-audit-{g}.md, "
                                "then the second check without --begin)"))
            elif todo and unaudited({n for c in todo for n in c}):
                note += f"; the brand audit starts when {AUDIT_GROUP} slides have landed, or all of them"
            open_ = [s for s, _ in gates.open_chunk_audits(d.state)]
            if open_:
                note += ("; close each open audit window once its report is on disk: "
                         + " && ".join(fill("{imprimatur} check audits --deck-dir {deck} --slides ") + s for s in open_))
        st = base("4b", outputs=outs, note=note)
        st["spawn"] = {"chunks": todo, "audits": [] if seq else groups}
        st["failed"] = st["failed"] or ambition_failed()
        if todo:
            st["check"] = (" ; ".join(fill(f"{{imprimatur}} check chunk --deck-dir {{deck}} --slides {c[0]}-{c[-1]}")
                                      for c in todo[:3]) + (" …" if len(todo) > 3 else ""))
        return st

    def ambition_failed():
        g = d.gate("ambition")
        if not d.has(gates.ART) or not g or g.get("pass"):
            return None
        return (f"the last `check deck` failed on ambition ({g.get('at', '?')}): bare-template slides "
                f"{', '.join(g.get('bare') or []) or '?'} — a designer rebuilds them against art-direction.md, "
                "then run the check again")

    def _spec(nums):
        return gates._chunk_spec(nums)

    def audit_windows():
        """{slide number: "done" | "running"} from the chunk audits on record: done when the window
        closed with a pass and its report is saved, running (or failed) otherwise."""
        out = {}
        for k, g in ((d.state.get("gates") or {}).items()):
            if not k.startswith("audits:"):
                continue
            spec = k.split(":", 1)[1]
            ok = g.get("pass") and d.has(os.path.join("audits", f"brand-audit-{spec}.md"))
            for n in gates._parse_range(spec):
                if ok or n not in out:
                    out[n] = "done" if ok else "running"
        return out

    def unaudited(pending=()):
        """The landed slides no brand audit has opened a window on."""
        have = audit_windows()
        return sorted(n for c in d.chunks() for n in c if n not in have and n not in pending)

    def audit_groups(pending):
        """Landed slides to audit together, at most AUDIT_GROUP to a role instance. While slides are
        still being designed only a full group is worth an instance."""
        left = unaudited(pending)
        groups = [left[i:i + AUDIT_GROUP] for i in range(0, len(left), AUDIT_GROUP)]
        return [g for g in groups if len(g) == AUDIT_GROUP or not pending]

    def audit_roles():
        """Step 5's roles: brand-audit drops out when it already ran on every slide."""
        roles = [r for r in STEPS["5"]["roles"] if not (d.fast and r == "design-crit")]     # each slide had its own critic
        have = audit_windows()
        if not seq and d.chunks() and all(have.get(n) == "done" for c in d.chunks() for n in c):
            roles.remove("brand-audit")
        return roles

    def s5():
        roles = audit_roles()
        notes = (["blind pass without subagents: imprimatur blind --deck-dir D first"] if seq else []) + (
            ["brand-audit already ran on every slide (audits/brand-audit-*.md): merge those reports at 6; "
             "design-crit and blind-crit run once on the whole deck"] if "brand-audit" not in roles else [])
        if d.fast:
            notes.append("the fast flow's critics saw one slide each: this is the first look at the whole deck")
        st = base("5", roles=roles, note="; ".join(notes) or None)
        st["outputs"] = [o for o in st["outputs"] if "design-crit" in roles or "design-crit" not in o]
        st["outputs"] = [o for o in st["outputs"] if "brand-audit" in roles or "brand-audit" not in o]
        st["outputs"] += handoffs("5", st["roles"])
        return st

    def s6():
        left = [f"{s.get('n')} ({s.get('status')})" for s in d.slides if s.get("status") != "approved"]
        blind = d.gate("blind")
        notes = ([f"not approved yet: {', '.join(left[:10])}"] if left else []) + (
            [] if blind.get("pass") else
            [f"the blind verdict is {blind.get('verdict')} (round {blind.get('round')}): re-check after the "
             "revision, or escalate at the round cap" if blind else
             "no blind verdict on record: run imprimatur blind verdict on the critic's report"])
        if d.fast:
            notes.insert(0, fill("the merged list goes in by {imprimatur} fast revise --deck-dir {deck} --from <file> (`## Slide N` sections); then one fresh "
                                 "slide-builder per slide it names, all in one message"))
        st = base("6", note="; ".join(notes) or None, **({"roles": ["slide-builder"]} if d.fast else {}))
        st["failed"] = st["failed"] or ambition_failed()
        st["outputs"] += handoffs("6", ["deck-designer"])
        return st

    def s7():
        return base("7")

    def s7b():
        directed = director_slides(d)
        st = base("7b", note=(f"slides for the motion director (with the deck's motion-thesis.md): {directed}"
                              + (", each in place of the scene the script made from its labels" if labelled_slides(d) & set(directed) else
                                 ", their point is told by a visual or an order") if directed else None))
        if directed:
            st["roles"].append("motion-director")
            st["scenes_for"] = directed
            st["outputs"] += handoffs("7b", ["motion-director"])
        return st

    def s8():
        st = base("8")
        if d.motion and not d.daily:
            st["roles"].append("motion-crit")
            # (the determinism gate, H7, moved into `check motion` at 7b on 2026-12-19, beside the cut
            #  run: the export door needs all three recorded, so the preview does not run it again)
        return st

    def s9():
        left = [str(s.get("n")) for s in d.slides if s.get("status") != "approved"] if d.daily else []
        if not left:
            return base("9")
        return base("9", note=f"{STEPS['9']['note']}; show the user slide(s) {', '.join(left)} first: no critic has passed their last version. On the "
                              "user's word: log_slide.py --status approved")

    def s10():
        return base("10")

    def ambition_ok():
        """The ambition measure passed — on a deck that has its art direction (a deck made before
        the step has none to be held to)."""
        return not d.has(gates.ART) or d.passed("ambition")

    def all_approved():
        return bool(d.slides) and all(s.get("status") == "approved" for s in d.slides)

    def exports_recorded():
        try:
            with open(os.path.join(d.path, "deck-metadata.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            return False
        return bool(meta.get("exports"))

    walk = [
        (s1, lambda: d.has("deck-brief.md") and d.has("design-decisions.md") and "motion" in d.state),
        (s2, lambda: bool((d.state.get("skeleton") or {}).get("approved"))),
        (s3, lambda: d.has("narrative-outline.md") and d.handed_off("3", "deck-narrative")),
        (s4a, lambda: d.passed("plan") and bool(d.slides) and bool(d.state.get("design_system"))),
        (s4art, lambda: d.has(gates.ART) and d.passed("art") and d.handed_off("4art", "art-director")),
        (s4b, lambda: bool(d.slides) and all(s.get("status") in gates.DONE_STATUSES for s in d.slides)
            and d.passed("deck") and ambition_ok() and not chunk_todo()),
        (s5, lambda: d.passed("audits") and all(d.handed_off("5", r) for r in audit_roles())),
        (s6, lambda: all_approved() and d.passed("deck") and not gates.unchecked_slides(d.path) and ambition_ok() and d.passed("blind")
            and d.handed_off("6", "deck-designer")),
        (s7, lambda: d.passed("assembly")),
        (s7b, lambda: (not d.motion) or all(d.current(k) for k in gates.MOTION_RUNS)),
        (s8, lambda: d.current("deck")),
        (s9, lambda: d.passed("review") and bool((d.state.get("review") or {}).get("accepted"))
            and all_approved() and d.current("deck")),
        (s10, exports_recorded),
    ]
    if not d.fast and not d.daily:
        return walk
    walk[1] = (s2, lambda: bool((d.state.get("skeleton") or {}).get("approved")) and d.has("approved-story.md"))
    if d.daily:          # one command for the build; its one critic saw the whole deck, so the audits and their round go too
        walk[2:8] = [(s4d, lambda: bool(d.slides) and all(s.get("status") in gates.DONE_STATUSES for s in d.slides)
                      and d.passed("deck") and ambition_ok() and not gates.unchecked_slides(d.path))]
        return walk
    walk[2:6] = [
        (s3f, lambda: bool((d.state.get("contract") or {}).get("released")) and d.passed("plan") and d.passed("art")),
        (s4f, lambda: bool(d.slides) and all(s.get("status") in gates.DONE_STATUSES for s in d.slides)
            and not _unsettled(d) and d.passed("deck") and ambition_ok())]
    return walk


def _unsettled(d):
    import fast_deck
    return fast_deck.unsettled(d.path)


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
    unchecked = gates.unchecked_problems(d.path)
    for describe, done in steps(d):
        st = describe()
        if done():
            out["done"].append(st["id"])
            continue
        st["how"] = how(d, st, adapter)
        tiers.for_step(d, st, adapter, **(st.pop("spawn", None) or {}))
        if st["id"] == "1":
            st["note"] = "; ".join(x for x in (st["note"], tiers.offer(d, adapter)) if x)
        if changed:
            st["failed"] = "; ".join(changed) + " — " + gates.pack_fix(d.path)
        elif unchecked:
            st["failed"] = "; ".join(unchecked + ([st["failed"]] if st["failed"] else []))
        st["note"] = "; ".join(x for x in (st["note"], gates.unclear_note(d.path)) if x) or None
        out["step"] = st
        out["boundary"] = boundary(d, st["id"], adapter)
        return out
    out["step"] = None
    return out


# ── phase boundaries: end the session, resume from the folder ────────────────────────────────
def handoff_rel(sid):
    return os.path.join("handoff", f"session-{sid}.md")


def resume_line(d):
    return (f"Continue the imprimatur deck in {d.path}: run "
            f"{shlex.quote(os.path.join(PLUGIN, 'bin', 'imprimatur'))} next --deck-dir {shlex.quote(d.path)} --resume "
            "and follow it.")


def fresh_session_words(adapter):
    hw = (adapter or {}).get("how", {})
    return hw.get("fresh_session") or ("end this session and start a new one in the same folder "
                                       "(or use this agent's command that clears or compacts the conversation)")


def boundary(d, sid, adapter=None):
    """The boundary before step `sid`, when it has no hand-off yet; else None."""
    b = BOUNDARIES.get(sid)
    if not b or d.has(handoff_rel(sid)) or ((d.fast or d.daily) and sid in ("5", "7")):   # their session stays small
        return None
    return {"before": sid, "phase": b["phase"], "handoff": handoff_rel(sid), "carry": b.get("carry"),
            "write": f"imprimatur next --deck-dir {shlex.quote(d.path)} --handoff [--note \"…\"]",
            "fresh_session": fresh_session_words(adapter), "resume": resume_line(d)}


def tracker(d):
    """The slide tracker in one line per status: what a resumed session re-prints first."""
    by = {}
    for s in d.slides:
        by.setdefault(s.get("status") or "?", []).append(f"{s.get('n'):02d}" if isinstance(s.get("n"), int)
                                                          else str(s.get("n")))
    return " · ".join(f"{k}: {', '.join(v)}" for k, v in sorted(by.items())) or "no slides yet"


def gates_line(d):
    out = []
    names = []
    for name in gates.GATES:
        names += list(gates.MOTION_RUNS) if name == "motion" else [name]
        if name == "deck":
            names.append("ambition")
    for name in names:
        g = d.gate(name)
        if g:
            out.append(f"{name} {'pass' if g.get('pass') else 'FAIL'} {g.get('at', '')}".strip())
    b = d.gate("blind")
    if b:
        out.append(f"blind {b.get('verdict')} r{b.get('round')}")
    return " · ".join(out) or "none recorded"


def reports_on_disk(d):
    pats = ("audits/*.md", "blind/r*/report.md", "handoff/*.md", "annotations.json", "Input/source-*.md")
    found = []
    for p in pats:
        found += sorted(os.path.relpath(f, d.path) for f in glob.glob(os.path.join(d.path, p)))
    return [f for f in found if not os.path.basename(f).startswith("session-")]


def write_handoff(deck, notes=()):
    """handoff/session-<next step>.md from the folder plus the session's notes. Returns (path, text)."""
    d = Deck(deck)
    r = next_step(deck)
    st = r["step"]
    sid = st["id"] if st else "done"
    b = BOUNDARIES.get(sid) or {}
    title = st["title"] if st else "every step is done"
    lines = [f"# Session hand-off — before step {sid} ({title})",
             f"deck: {d.path}",
             f"pack: {d.state.get('design_system') or '<unset>'} · runner: {d.runner} · motion: "
             f"{'on' if d.motion else 'off'}",
             f"done: {', '.join(r['done']) or 'nothing yet'}",
             f"next: {sid} · {title}" + (f" — detail: {st['ref']}" if st else ""),
             f"slides: {tracker(d)}",
             f"gates: {gates_line(d)}"]
    if b.get("carry"):
        lines.append(f"carried by the folder: {b['carry']}")
    open_ = list(r["drift"])
    if st and st.get("failed"):
        open_.append(f"BLOCKED: {st['failed']}")
    if st and st.get("note"):
        open_.append(st["note"])
    try:
        with open(os.path.join(d.path, "annotations.json"), encoding="utf-8") as f:
            ann = json.load(f)
        items = ann.get("annotations", ann) if isinstance(ann, dict) else ann
        n_open = sum(1 for a in items if isinstance(a, dict) and a.get("status", "open") == "open")
        if n_open:
            open_.append(f"{n_open} review comment(s) open in annotations.json")
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    if open_:
        lines.append("open:")
        lines += [f"- {o}" for o in open_]
    rep = reports_on_disk(d)
    if rep:
        lines.append("on disk: " + ", ".join(rep[:24]) + (" …" if len(rep) > 24 else ""))
    notes = [" ".join(n.split()) for n in notes if n and n.strip()]
    lines.append("notes from the session (what no file records):")
    lines += [f"- {n}" for n in notes] or ["- none"]
    lines.append(f"resume: {resume_line(d)}")
    text = "\n".join(lines) + "\n"
    if len(text.encode("utf-8")) > HANDOFF_MAX:
        raise ValueError(f"the hand-off is {len(text.encode('utf-8'))} bytes (cap {HANDOFF_MAX}): "
                         "shorten the notes — anything a file already records stays out")
    rel = handoff_rel(sid)
    p = os.path.join(d.path, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    with gates._lock(d.path):
        raw = _raw_state(d.path)
        raw["next_action"] = f"resume at step {sid}: {rel}"
        _save(d.path, raw)
    return p, text


def _raw_state(deck):
    p = os.path.join(deck, gates.STATE)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def latest_handoff(d, sid):
    p = os.path.join(d.path, handoff_rel(sid))
    if os.path.isfile(p):
        return p
    found = sorted(glob.glob(os.path.join(d.path, "handoff", "session-*.md")), key=os.path.getmtime)
    return found[-1] if found else None


def print_resume(r):
    """A fresh session's first read: the hand-off, the tracker, the due step, and what to open."""
    d = Deck(r["deck"])
    st = r["step"]
    p = latest_handoff(d, st["id"] if st else "done")
    print("RESUME — a fresh session on a deck in progress. Read nothing from an earlier session; the "
          "folder is the record.")
    if p:
        with open(p, encoding="utf-8") as f:
            print(f"--- {os.path.relpath(p, d.path)} ---")
            print(f.read().rstrip())
            print("---")
    else:
        print("(no session hand-off on disk: the state and the files below are the whole record)")
    print(f"tracker: {tracker(d)}")
    print_human(r)
    if st:
        sec = {"4a": "4", "4art": "4", "4b": "4", "3f": "Fast flow", "4f": "Fast flow", "4d": "Daily flow"}.get(st["id"], st["id"])
        print(f"  open:    {SKILL}/SKILL.md § {sec}, then the detail above; no other phase's reference")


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
    if st.get("models_choice"):
        print(f"  models:  {st['models_choice']}")
    for m in st.get("models") or []:
        print("           " + tiers.words(adapter_here(), m))
    if st.get("models_note"):
        print(f"  models:  {st['models_note']}")
    print(f"  detail:  {st['ref']}")
    print(f"  inputs:  {'; '.join(st['inputs'])}")
    print(f"  outputs: {'; '.join(st['outputs'])}")
    if st.get("check"):
        print(f"  check:   {st['check']}")
    if st.get("record"):
        print(f"  record:  imprimatur next --deck-dir {shlex.quote(r['deck'])} --record {st['record']}")
    if st.get("note"):
        print(f"  note:    {st['note']}")
    b = r.get("boundary")
    if b:
        print(f"PHASE BOUNDARY — {b['phase']} is done. Before step {b['before']}: write the hand-off "
              f"({b['write']}), then end this session: {b['fresh_session']}; the new session starts with: "
              f"{b['resume']}  (nobody at the keyboard: write the hand-off and go on here)")


def set_runner(deck, runner):
    with gates._lock(deck):
        state = gates.load_state(deck) or {}
        state["runner"] = runner
        _save(deck, state)


def answers_one_call():
    """Can this agent ask a model one question without an agent around it (adapters/<id>/one_call.py)? A plain
    shell counts as the agent whose runner is installed."""
    here = adapter_here()
    return bool(os.environ.get("IMPRIMATUR_ONE_CALL")) or bool(glob.glob(os.path.join(PLUGIN, "adapters", here["_folder"] if here else "*", "one_call.py")))


def set_flow(deck, flow):
    """Which flow builds the slides; what cannot be changed any more is a ValueError."""
    with gates._lock(deck):
        state = gates.load_state(deck) or {}
        if flow == "fast" and state.get("runner") == "sequential":
            raise ValueError("the fast flow needs an agent per role (--set-runner subagents): its builders and critics wait for each other")
        if flow == "daily" and not answers_one_call():
            raise ValueError("the daily flow asks the model single questions, and this agent's adapter has no one_call.py: take the standard or the fast flow")
        if flow != (state.get("flow") or "standard") and state.get("slides"):
            raise ValueError("the plan of this deck is already locked in the " + (state.get("flow") or "standard") + " flow")
        state["flow"] = flow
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
    ap.add_argument("--set-flow", choices=FLOWS, help="fast: one contract, then every slide at once, each with its own critic; daily: one command, no agents, the cheapest")
    ap.add_argument("--set-models", choices=tiers.CHOICES,
                    help="strongest everywhere (default), the recommended mix, or custom: your own pick per kind of work")
    ap.add_argument("--model", action="append", default=[], metavar="GROUP=MODEL",
                    help=f"with --set-models custom, repeatable; GROUP: {', '.join(tiers.GROUPS)}")
    ap.add_argument("--record", choices=sorted(RECORDS))
    ap.add_argument("--handoff", action="store_true",
                    help="write handoff/session-<next step>.md for a fresh session to resume from")
    ap.add_argument("--note", action="append", default=[],
                    help="with --handoff: one thing the user said that no file records (repeatable)")
    ap.add_argument("--resume", action="store_true",
                    help="a fresh session's first command: the hand-off, the tracker and the due step")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    if not os.path.isdir(deck):
        print(f"imprimatur next: no such deck folder: {deck}", file=sys.stderr)
        return 2
    if args.note and not args.handoff:
        print("imprimatur next: --note goes with --handoff", file=sys.stderr)
        return 2
    if args.model and args.set_models != "custom":
        print("imprimatur next: --model goes with --set-models custom", file=sys.stderr)
        return 2
    if args.set_runner:
        set_runner(deck, args.set_runner)
    if args.set_flow:
        try:
            set_flow(deck, args.set_flow)
        except ValueError as e:
            print(f"imprimatur next: {e}", file=sys.stderr)
            return 2
    if args.set_models:
        try:
            said = tiers.choose(deck, args.set_models, adapter_here(), args.model)
        except ValueError as e:
            print(f"imprimatur next: {e}", file=sys.stderr)
            return 2
        print(said, file=sys.stderr if args.json else sys.stdout)
    if args.record:
        record_decision(deck, args.record)
    try:
        if args.handoff:
            try:
                path, text = write_handoff(deck, args.note)
            except ValueError as e:
                print(f"imprimatur next: {e}", file=sys.stderr)
                return 2
            d = Deck(deck)
            if args.json:
                print(json.dumps({"handoff": path, "bytes": len(text.encode("utf-8")),
                                  "resume": resume_line(d),
                                  "fresh_session": fresh_session_words(adapter_here())}, ensure_ascii=False))
            else:
                print(f"hand-off written: {path} ({len(text.encode('utf-8'))} bytes)")
                print(f"end this session: {fresh_session_words(adapter_here())}")
                print(f"the new session starts with: {resume_line(d)}")
            return 0
        r = next_step(deck)
    except gates.GateError as e:
        print(f"imprimatur next: {e}", file=sys.stderr)
        return 3
    if args.json:
        if args.resume:
            p = latest_handoff(Deck(deck), (r["step"] or {}).get("id", "done"))
            r["resume"] = {"handoff": p, "text": open(p, encoding="utf-8").read() if p else None,
                           "tracker": tracker(Deck(deck))}
        print(json.dumps(r, indent=2, ensure_ascii=False))
    elif args.resume:
        print_resume(r)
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
        print(f"imprimatur blind: no renders in {folder} — run imprimatur blind render --deck-dir "
              f"{shlex.quote(deck)} --round {args.round} first (blind_crit.py render)",
              file=sys.stderr)
        return 2
    with open(os.path.join(folder, "isolation.json"), "w", encoding="utf-8") as f:
        json.dump({"isolated": False, "renders": len(pngs)}, f)
    verdict = (f"{shlex.quote(os.path.join(PLUGIN, 'bin', 'imprimatur'))} blind verdict "
               f"--deck-dir {shlex.quote(deck)} --round {args.round}")
    print(BLIND_INSTRUCTION.format(n=args.round, folder=folder, brief=brief_of("blind-crit"), verdict=verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
