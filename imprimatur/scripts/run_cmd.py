#!/usr/bin/env python3
"""
imprimatur run — a step's mechanical commands, in order; and one CLI door to every script the
orchestrator uses.

    imprimatur run [STEP] --deck-dir D [--dry-run] [--json]

The commands of a step are listed once, in pipeline.json → steps[].run, as `imprimatur …`
command lines (run adds `--deck-dir D`). Without STEP: the step `next` names as due, when
pipeline.json gives it to the orchestrator alone, then each following orchestrator step the
same way — until a step that needs an agent or the user, an unwritten phase boundary, or a
failure. With STEP: that step only; an agent step's commands are the ones around its spawns
(the step's reference says which side). One line per command (ok / FAIL and its last lines),
the first failure stops the run with its fix line, and the run ends with the step now due.

`run` records nothing itself: the checks and scripts it calls record their own results in
deck-state.json → gates exactly as when run by hand, so `next` and the export door see the
same record either way. A `{"wait": ROLE, "file": F}` item stops the run while `next` gives
the step to ROLE on this deck and F is not on disk yet: spawn the role, then run the step again
(7b: the auto plan, then the motion director, then the plan again with its scenes merged; `--late`
goes on without a scene where the script made one from the slide's labels).

    imprimatur <tool> [--deck-dir D] [args…]

One script each (TOOLS below): the deck is passed the way that script takes it and every other
argument goes through unchanged, so `imprimatur <tool> --help` is the script's own help and
running the script directly does exactly the same thing.
"""
import argparse
import glob
import json
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
SHOW = 25                     # lines of a command's output printed in the run (its tail)

# tool → (script under the plugin, how it takes the deck, fixed leading args, what it is for).
# Deck: "--deck-dir" / "--deck" (that flag), "pos" (the first positional), "opt" (--deck-dir,
# only when given or $DECK is set), None (not at all: file arguments resolve against the deck).
TOOLS = {
    "header":      ("scripts/ds_config.py", "opt", ["--header"], "the header line every role prompt opens with"),
    "pack":        ("scripts/ds_config.py", "opt", [], "the pack in force: name, root, canvas, rules on"),
    "pack-brief":  ("scripts/pack_brief.py", "opt", [], "the pack's essentials: tokens, type, templates"),
    "inventory":   ("scripts/pack_inventory.py", "opt", [], "the pack's templates by kind, for the 4a plan"),
    "outline":     ("scripts/narrative_brief.py", "--deck-dir", [], "the outline: --titles, --list, --slides A-B"),
    "log":         ("scripts/log_slide.py", "--deck-dir", [], "the slide log: --summary, --locked, --n N --status S"),
    "cobrand":     ("scripts/cobrand.py", "--deck-dir", [], "the co-brand lockup on the slides"),
    "assemble":    ("scripts/assemble_deck.py", "--deck-dir", [], "index.html + deck-metadata.json, offline"),
    "preview":     ("scripts/deck_server.py", "--deck-dir", [], "the assembled deck, served until it is accepted: --port N"),
    "choreograph": ("scripts/choreograph.py", "--deck-dir", [], "the motion plan: --summary, --files F…"),
    "motion-card": ("scripts/motion_guide.py", "--deck-dir", ["--card"], "how to label a slide for motion, how to write a scene: --part labels|scene"),
    "scene":       ("scripts/scene_files.py", "--deck-dir", [], "a slide's motion scene: --show NN, --submit NN --from F, --drop NN"),
    "harness":     ("scripts/motion_harness.py", "pos", [], "one motion harness run: --cuts, --determinism"),
    "strip":       ("scripts/motion_strip.py", "--deck", [], "the motion contact sheet (D/scratch/contact.png)"),
    "measure":     ("scripts/measure.py", "--deck-dir", [], "every check of a slide in one run: --files F… --plan --look DIR"),
    "fast":        ("scripts/fast_deck.py", "--deck-dir", [], "the fast flow: release, wait, check NN, verdict NN, status, watch"),
    "qa":          ("scripts/qa.py", "--deck-dir", [], "QA: the whole deck, or --files F… --json"),
    "facts":       ("scripts/fact_record.py", "--deck-dir", [], "the fact record: --before, --check, --reason ID"),
    "fix":         ("scripts/apply_fix.py", "--deck-dir", [], "mechanical fixes: --fix SLIDE LINE OLD NEW"),
    "body":        ("scripts/slide_body.py", None, [], "a slide's body without the template head: FILE…"),
    "review":      ("skills/deck-review/scripts/build_review.py", "--deck-dir", [], "the review page, served: --title T"),
    "edits":       ("skills/deck-review/scripts/apply_edits.py", "--deck-dir", [], "staged review edits into the slides; --check"),
    "daily":       ("scripts/quick/daily.py", "--deck-dir", [], "a daily deck from the approved story, one model call per answer: --looks N"),
}
BLIND = ("scripts/blind_crit.py", ("render", "verdict", "evidence"))


# ── the tools ────────────────────────────────────────────────────────────────────────────────
def split_deck(argv):
    """(deck or None, the other arguments): --deck-dir D / --deck-dir=D taken out."""
    deck, rest, i = None, [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--deck-dir" and i + 1 < len(argv):
            deck, i = argv[i + 1], i + 2
            continue
        if a.startswith("--deck-dir="):
            deck = a.split("=", 1)[1]
        else:
            rest.append(a)
        i += 1
    return deck, rest


def tool_argv(name, argv):
    """The script's own command line for `imprimatur <name> argv`."""
    script, how, lead, _ = TOOLS[name]
    path = os.path.join(PLUGIN, script)
    given, rest = split_deck(argv)
    if "-h" in rest or "--help" in rest:
        return [sys.executable, path, "--help"]
    deck = os.path.abspath(os.path.expanduser(given or os.environ.get("DECK") or "."))
    if how == "opt":
        return [sys.executable, path] + lead + (["--deck-dir", deck] if (given or os.environ.get("DECK")) else []) + rest
    if how == "pos":
        return [sys.executable, path, deck] + lead + rest
    if how is None:
        files = [a if a.startswith("-") or os.path.exists(a) or not os.path.exists(os.path.join(deck, a))
                 else os.path.join(deck, a) for a in rest]
        return [sys.executable, path] + lead + files
    if name == "strip":
        if any(a.endswith(".html") for a in rest if not a.startswith("-")):
            return [sys.executable, path] + rest                 # one slide's filmstrip
        if "--out" not in rest:
            os.makedirs(os.path.join(deck, "scratch"), exist_ok=True)
            rest = rest + ["--out", os.path.join(deck, "scratch", "contact.png")]
    return [sys.executable, path, how, deck] + lead + rest


def tool_main(name, argv):
    return subprocess.call(tool_argv(name, argv))


def blind_main(argv):
    """`imprimatur blind render|verdict|evidence …` → blind_crit.py; plain `imprimatur blind`
    prepares the not-isolated pass (process.blind_main)."""
    if argv and argv[0] in BLIND[1]:
        given, rest = split_deck(argv[1:])
        deck = os.path.abspath(os.path.expanduser(given or os.environ.get("DECK") or "."))
        return subprocess.call([sys.executable, os.path.join(PLUGIN, BLIND[0]), argv[0], "--deck-dir", deck] + rest)
    import process
    return process.blind_main(argv)


def tools_help():
    width = max(len(k) for k in TOOLS)
    lines = [f"    imprimatur {k:<{width}}  {v[3]}" for k, v in TOOLS.items()]
    lines.append(f"    imprimatur {'blind render|verdict':<{width}}  the blind pass: the renders, the verdict word")
    return "\n".join(lines)


# ── run ──────────────────────────────────────────────────────────────────────────────────────
def _step_roles(deck, sid):
    """The roles `next` gives step `sid` on this deck (pipeline.json's plus the deck's own)."""
    import process
    d = process.Deck(deck)
    for describe, _ in process.steps(d):
        st = describe()
        if st["id"] == sid:
            return st
    return None


def orchestrator_only(sid):
    import process
    return all(r == "orchestrator" for r in process.STEPS[sid]["roles"])


def _scenes_due(deck, rel, st):
    """(what is still missing of `rel`, whether a script-made scene stands in for all of it): each slide
    the thesis names on `Moves:`, and for the other slides of the step the first scene file."""
    import process
    import scene_files
    d = process.Deck(deck)
    file_of = {s.get("n"): str(s.get("file")) for s in d.slides if s.get("n") in (st.get("scenes_for") or [])}
    have, source, moves = set(scene_files.directed(deck)), scene_files.read(deck).source, process.moves_slides(d) or set()
    due = [f for n, f in sorted(file_of.items()) if n in moves and f not in have]
    if set(file_of) - moves and not glob.glob(os.path.join(deck, rel)):
        due.append(rel)
    return due, all(source.get(f) == scene_files.LABELS for f in file_of.values() if f not in have)


def run_step(deck, sid, dry=False, out=print, live=False, late=False):
    """Run step `sid`'s commands. Returns (rc, ran, stopped): rc 0 when every command passed,
    `stopped` a reason when a wait item held the run."""
    import process
    p = process.STEPS[sid]
    ran = []
    if p.get("when") == "motion":
        import gates
        if not gates.motion_enabled(gates.load_state(deck)):
            out(f"RUN {sid} · {p['title']} — motion is off for this deck: nothing to run")
            return 0, ran, None
    items = p.get("run") or []
    out(f"RUN {sid} · {p['title']}")
    if not items:
        out("  nothing mechanical in this step: `imprimatur next` says who does it and how")
        return 0, ran, "no commands"
    q = shlex.quote(deck)
    for item in items:
        if isinstance(item, dict):
            role, rel = item.get("wait"), item.get("file")
            st = _step_roles(deck, sid) or {}
            due, labelled = _scenes_due(deck, rel, st) if role in st.get("roles", []) else ([], True)
            if due and late and labelled:
                out(f"  late  no scene handed in for {', '.join(x for x in due if x != rel) or 'any slide'}: the scene the script made from the labels stands")
                continue
            if due:
                why = (f"wait for {role}: no {rel} yet" + (f" for {', '.join(x for x in due if x != rel)}" if due != [rel] else "")
                       + f" — spawn it (imprimatur next --deck-dir {q} says how), then imprimatur run {sid} --deck-dir {q}"
                       + (f"; if it is late, the script's version stands: imprimatur run {sid} --late --deck-dir {q}" if labelled else
                          "; --late cannot stand in for it: not every one of these slides has labelled parts" if late else ""))
                out(f"  WAIT  {why}")
                if st.get("note"):
                    out(f"        {st['note']}")
                return 0, ran, why
            continue
        line = f"imprimatur {item}"
        if dry:
            out(f"  would run  {line} --deck-dir {q}")
            continue
        if live:                                # a long check (the harness) shows what it is on
            print(f"  …     {line}", flush=True)
        argv = [sys.executable, CLI] + shlex.split(item) + ["--deck-dir", deck]
        try:
            pr = subprocess.run(argv, capture_output=True, text=True)
            rc, text = pr.returncode, (pr.stdout or "") + (pr.stderr or "")
        except OSError as e:
            rc, text = 3, str(e)
        lines = [l for l in text.splitlines() if l.strip()]
        ran.append({"step": sid, "cmd": line, "rc": rc, "output": lines[-SHOW:]})
        out(f"  {'ok  ' if rc == 0 else 'FAIL'}  {line}" + ("" if rc == 0 else f"  (exit {rc})"))
        if len(lines) > SHOW:
            out(f"        … {len(lines) - SHOW} earlier line(s)")
        for l in lines[-SHOW:]:
            out(f"        {l}")
        if rc != 0:
            fixes = [l.strip()[4:].strip() for l in lines if l.strip().startswith("fix:")]
            out(f"  fix:  {fixes[-1] if fixes else 'what the lines above report'}")
            out(f"  then: imprimatur run {sid} --deck-dir {q}")
            return rc, ran, f"{line} failed"
    st = _step_roles(deck, sid) or {}
    waits = {i.get("wait") for i in items if isinstance(i, dict)}
    roles = [r for r in st.get("roles", []) if r not in ("orchestrator", "user") and r not in waits]
    if roles and not dry:
        out(f"  also: {', '.join(roles)} at this step — {process.how(process.Deck(deck), st, process.adapter_here())}")
    return 0, ran, None


def run_main(argv=None):
    import process
    ap = argparse.ArgumentParser(prog="imprimatur run", description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("step", nargs="?", help="a step id from pipeline.json (default: the step that is due)")
    ap.add_argument("--deck-dir", default=os.environ.get("DECK") or ".")
    ap.add_argument("--dry-run", action="store_true", help="print the commands; run nothing")
    ap.add_argument("--late", action="store_true", help="7b: do not wait for a scene that has not been handed in where the script made one from the slide's labels")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    if not os.path.isdir(deck):
        print(f"imprimatur run: no such deck folder: {deck}", file=sys.stderr)
        return 2
    if args.step and args.step not in process.STEPS:
        print(f"imprimatur run: no step {args.step!r}; one of: {', '.join(process.STEPS)}", file=sys.stderr)
        return 2
    buf = []
    out = buf.append if args.json else print
    rc, ran, stopped = 0, [], None
    sid = args.step or (process.next_step(deck).get("step") or {}).get("id")
    first = True
    while sid:
        if sid not in process.STEPS:                       # step 0: the runner is not recorded yet
            stopped = "the runner is not recorded: imprimatur next says how"
            break
        if not args.step and not orchestrator_only(sid):
            out(f"STEP {sid} · {process.STEPS[sid]['title']} — an agent or the user does this step: "
                f"`imprimatur next` says who and how; after it, `imprimatur run {sid}` runs its commands")
            stopped = "agent step"
            break
        if not first and (process.next_step(deck).get("boundary") or {}).get("before") == sid:
            stopped = f"phase boundary before {sid}"
            out(f"STOP  phase boundary before step {sid}: `imprimatur next` says how to hand off")
            break
        rc, done, stopped = run_step(deck, sid, args.dry_run, out, live=not args.json, late=args.late)
        ran += done
        if rc or stopped or args.step or args.dry_run:
            break
        due = (process.next_step(deck).get("step") or {}).get("id")
        if due == sid:
            stopped = f"step {sid} is not done yet: `imprimatur next` says what is missing"
            out(f"  step {sid} is still due: `imprimatur next` says what is missing")
            break
        sid, first = due, False
    r = process.next_step(deck)
    st = r.get("step")
    if st:
        out(f"NEXT  {st['id']} · {st['title']}   who: {', '.join(st['roles'])}"
            + (f"\n  BLOCKED: {st['failed']}" if st.get("failed") else ""))
        if any(x not in ("orchestrator", "user") for x in st["roles"]):
            out(f"  how:  {st['how']}")
    else:
        out("DONE — every step of the pipeline is complete (exports recorded).")
    if args.json:
        print(json.dumps({"deck": deck, "rc": rc, "ran": ran, "stopped": stopped,
                          "next": (st or {}).get("id"), "log": buf}, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(run_main())
