#!/usr/bin/env python3
"""
imprimatur check — every gate of the deck pipeline, in the engine.

Until 1.10 the pipeline's must-pass gates lived in one agent's hooks: an agent without
those hooks got the checks only if it remembered to run them, and PDF/PPTX export was not
gated at all. Here they are plain functions with one command line, the same in every agent:

    imprimatur check plan     --deck-dir D [--breather a,b]        plan_check.py on the 4a design plan
    imprimatur check art      --deck-dir D                         art-direction.md: the visual system and one
                                                                   concept per slide of the plan (step 4art)
    imprimatur check slide    --deck-dir D --files 03-x.html ...   static rules + copy lint, no browser
    imprimatur check chunk    --deck-dir D --slides 4-6            every slide logged + qa.py on the chunk
    imprimatur check deck     --deck-dir D                         whole-deck qa.py (records its pass), then
                                                                   ambition_score.py where art-direction.md is
                                                                   (> 1/3 bare-template slides FAILs; records gates.ambition)
    imprimatur check audits   --deck-dir D --begin | (end) [--not-isolated] [--slides 4-6]
                                                                   the read-only audits wrote no slide (a logged
                                                                   designer revision after --begin is routed, not blamed);
                                                                   --slides: one chunk's window (the streamed brand
                                                                   audit), and the deck's end check waits for them all
    imprimatur check assembly --deck-dir D                         index.html, metadata and slides agree
    imprimatur check motion   --deck-dir D                         motion_harness.py: slides, --cuts, --determinism (each records
                                                                   its pass; the door needs all three); story_score.py as warnings
    imprimatur check review   --deck-dir D                         review on record, nothing open, edits applied
    imprimatur check export   --deck-dir D                         the door: everything export requires

Exit 0 pass, 1 fail, 3 the check could not run (the export door then refuses: it fails
closed). `--json` prints the result as one object.

Two rules hold this together:

  The state records, the door re-checks. A whole-deck qa.py run and a whole-deck
  motion_harness.py run record their result in deck-state.json → gates, with a hash of
  the files they judged (slides, waivers.json, the pack's manifest; for motion also the
  viewer and the motion runtime). The door does not re-render anything: it recomputes the
  hash and accepts a recorded pass only for the files as they are now. An edit after QA
  makes the pass stale, and the door says which command renews it. The engine keeps its
  record in .imprimatur-record.json beside deck-state.json and mirrors it into
  deck-state.json → gates, so an agent rewriting deck-state.json by hand cannot lose a
  recorded result (it could still forge one: a known residual, not a guarantee).

  The pack is fixed for the deck. The first passing plan check records a hash of every file
  in the design-system pack; every later check and the door refuse while a file the deck
  depends on differs (the manifest, the Tailwind config, the slide base, fonts and assets,
  and the templates its slides name), naming the files. A change to any other pack file
  (the charts, the gallery, a template the deck does not use) is a warning, not a block. A brand pack is not the deck's to change: restore it, or record the
  user's word that the change is theirs (imprimatur next --record pack-accepted).

  Hooks call the engine, never the other way round. hooks/export_gate.py parses a shell
  command into a deck folder and calls export_gate() here; the exporters call
  require_export() at entry, so running one directly is refused the same way.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import _paths  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
PY = sys.executable
SLIDE_RE = re.compile(r"^\d{2}-.*\.html$")
STATE = "deck-state.json"
RECORD = ".imprimatur-record.json"     # the engine's own record: gates, the pack's fingerprint
LOCK = ".deck.lock"
GATES = ("plan", "art", "slide", "chunk", "deck", "audits", "assembly", "motion", "review", "export")
QA = os.path.join(HERE, "qa.py")
MOTION_HARNESS = os.path.join(HERE, "motion_harness.py")
# (2026-12-19) The motion gate is three whole-deck harness runs, each recorded under its own name
# with the same hash: the slides, every cut both ways (--cuts), and the determinism gate
# (--determinism). The door needs all three current; a slide run alone no longer passes it.
MOTION_RUNS = {"motion": [], "motion-cuts": ["--cuts"], "motion-determinism": ["--determinism"]}
APPLY_EDITS = os.path.join(PLUGIN, "skills", "deck-review", "scripts", "apply_edits.py")
DONE_STATUSES = ("written", "revised", "approved")


class GateError(Exception):
    """The check itself could not run. Hooks let the action through; the door refuses."""


def result(gate, ok, problems=(), fix=None, error=False, **extra):
    return dict({"gate": gate, "ok": bool(ok), "problems": list(problems), "fix": fix,
                 "error": bool(error)}, **extra)


# ── deck folder, state, lock ─────────────────────────────────────────────────────────────────
def looks_like_deck(path):
    """A folder of slides or of the pipeline's own state files (the export door's definition:
    an export from it is gated)."""
    try:
        entries = os.listdir(path)
    except OSError:
        return False
    if any(SLIDE_RE.match(e) for e in entries):
        return True
    return any(e in entries for e in (STATE, "deck-metadata.json", "annotations.json"))


def load_state(deck):
    """deck-state.json, with `gates` taken from the engine's record when there is one (a hand
    rewrite of deck-state.json cannot drop or change a recorded result)."""
    p = os.path.join(deck, STATE)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            state = json.load(f) or {}
    except (OSError, ValueError) as e:
        raise GateError(f"{p} is unreadable: {e}")
    rec = load_record(deck)
    if rec.get("gates"):
        state["gates"] = rec["gates"]
    return state


def load_record(deck):
    """The engine's record ({} when there is none or it cannot be read: the gates then fall
    back to deck-state.json → gates, as decks made before it did)."""
    try:
        with open(os.path.join(deck, RECORD), encoding="utf-8") as f:
            rec = json.load(f)
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _lock(deck):
    import contextlib
    import fcntl

    @contextlib.contextmanager
    def held():
        fh = open(os.path.join(deck, LOCK), "a+")   # the lock log_slide.py takes
        try:
            fcntl.flock(fh, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
            fh.close()
    return held()


def record(deck, gate, ok, **extra):
    """Write deck-state.json → gates.<gate> under the deck lock. Never raises: a recording
    failure must not turn a passing check into a failing one (the door re-checks anyway)."""
    try:
        with _lock(deck):
            p = os.path.join(deck, STATE)
            data = {}
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    data = json.load(f) or {}
            rec = load_record(deck)
            if "gates" not in rec:                  # first record: carry over what deck-state holds
                rec["gates"] = dict(data.get("gates") or {})
            entry = {"pass": bool(ok), "at": _now()}
            entry.update(extra)
            rec["gates"][gate] = entry
            _write_json(os.path.join(deck, RECORD), rec)
            data["gates"] = rec["gates"]            # the mirror; restores what a hand edit dropped
            _write_json(p, data)
    except Exception as e:  # noqa: BLE001
        print(f"gates: could not record {gate} in {STATE} ({e})", file=sys.stderr)


# ── slides whose QA could not run ────────────────────────────────────────────────────────────
# (1.16.0) hooks/designer_stop_gate.py lets a designer stop when qa.py cannot run (a gate must not
# trap a role in a loop), so the slide is marked here instead of passing in silence. The mark
# lives in the engine's record, beside the gates; qa.py takes it off when a run that covers the
# slide passes. While one is open `imprimatur next` says BLOCKED and the deck, assembly, review and
# export gates refuse, whatever pass is on record.
def mark_unchecked(deck, files, why):
    """Mark slides (paths or names) "not checked". → True when the marks are on disk. Never raises."""
    try:
        with _lock(deck):
            rec = load_record(deck)
            marks = rec.setdefault("unchecked", {})
            for f in files:
                marks[os.path.basename(f)] = {"at": _now(), "why": str(why)[:300]}
            _write_json(os.path.join(deck, RECORD), rec)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"gates: could not mark slides as not checked in {RECORD} ({e})", file=sys.stderr)
        return False


def clear_unchecked(files):
    """Take the marks off slides a passing qa.py run covered. Touches nothing (no lock, no
    write) when none of them is marked."""
    by_deck = {}
    for f in files:
        f = os.path.abspath(f)
        by_deck.setdefault(os.path.dirname(f), set()).add(os.path.basename(f))
    for deck, names in by_deck.items():
        now = load_record(deck)
        if not names & (set(now.get("unchecked") or {}) | set(now.get("unclear") or {})):
            continue
        with _lock(deck):
            rec = load_record(deck)
            for key in ("unchecked", "unclear"):
                left = {k: v for k, v in (rec.get(key) or {}).items() if k not in names}
                rec.pop(key, None)
                if left:
                    rec[key] = left
            _write_json(os.path.join(deck, RECORD), rec)


def unchecked_slides(deck):
    """{file: {at, why}} for the deck's live slides that carry an open mark."""
    marks = load_record(deck).get("unchecked") or {}
    if not marks:
        return {}
    live = {os.path.basename(p) for p in deck_slides(deck)}
    return {f: marks[f] for f in sorted(marks) if f in live}


def note_unclear(deck, files):
    """A designer stopped and it is not clear whether these slides are its own (its prompt named
    none; hooks/own_slides.py). Not a mark: nothing is held, `imprimatur next` names them until a
    passing qa.py run covers them."""
    with _lock(deck):
        rec = load_record(deck)
        rec.setdefault("unclear", {}).update({os.path.basename(f): _now() for f in files})
        _write_json(os.path.join(deck, RECORD), rec)


def unclear_note(deck):
    noted = load_record(deck).get("unclear") or {}
    names = sorted(set(noted) & {os.path.basename(p) for p in deck_slides(deck)}) if noted else []
    if not names:
        return None
    return (f"not checked when a designer stopped: {', '.join(names)} changed while it ran a shell command, and its "
            f"prompt named no slides, so whose they are is unclear. Run: python3 {shlex.quote(os.path.join(HERE, 'qa.py'))} "
            "--files " + " ".join(shlex.quote(os.path.join(deck, n)) for n in names))


def unchecked_problems(deck):
    marks = unchecked_slides(deck)
    if not marks:
        return []
    paths = " ".join(shlex.quote(os.path.join(deck, f)) for f in marks)
    return [f"not checked: {', '.join(marks)} — qa.py could not run when the designer stopped "
            f"({next(iter(marks.values())).get('why', '?')}); run qa.py --files {paths} "
            "(a passing run clears the mark)"]


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def deck_slides(deck, state=None):
    """The deck's live slide files: deck-state.json's list when it has one, else the
    NN-*.html files on disk (the same rule as qa.py and check_copy.py)."""
    on_disk = sorted(f for f in os.listdir(deck) if SLIDE_RE.match(f))
    state = load_state(deck) if state is None else state
    known = {s["file"] for s in (state or {}).get("slides", []) or [] if s.get("file")}
    names = sorted(known & set(on_disk)) if known else on_disk
    return [os.path.join(deck, n) for n in names]


# ── hashes: what a recorded pass covers ──────────────────────────────────────────────────────
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _pack_manifest(deck):
    try:
        import ds_config
        root = ds_config.find_root(deck_dir=deck)
        return os.path.join(root, ds_config.MANIFEST_NAME) if root else None
    except Exception:  # noqa: BLE001
        return None


def files_hash(deck, kind):
    """sha256 over the files a recorded `kind` pass covers, by name and content. Names are
    relative to the deck's real path (a deck reached as /var/… and as /private/var/… is one
    deck); the pack's manifest counts by content only, wherever the pack lives."""
    deck = os.path.realpath(deck)
    paths = deck_slides(deck)
    extra = [os.path.join(deck, "waivers.json")]
    pack = _pack_manifest(deck) if kind == "deck" else None
    if kind in MOTION_RUNS:
        extra.append(os.path.join(deck, "index.html"))
        mdir = os.path.join(deck, "motion")
        if os.path.isdir(mdir):
            extra += sorted(os.path.join(mdir, f) for f in os.listdir(mdir)
                            if f.endswith((".js", ".json")))
    h = hashlib.sha256()
    for p in paths + extra:
        if os.path.isfile(p):
            h.update(os.path.relpath(p, deck).encode() + b"\0" + _sha(p).encode() + b"\n")
    if pack and os.path.isfile(pack):
        h.update(b"pack\0" + _sha(pack).encode() + b"\n")
    h.update(f"n={len(paths)}".encode())
    return h.hexdigest()[:20]


# ── the pack is fixed for the deck ───────────────────────────────────────────────────────────
PACK_SKIP_DIRS = {"__pycache__", ".git", "node_modules"}
PACK_SKIP_FILES = {".DS_Store"}


def pack_root(deck):
    m = _pack_manifest(deck)
    return os.path.realpath(os.path.dirname(m)) if m else None


def pack_files(root):
    """{relative path: sha256} for every file of the pack."""
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in PACK_SKIP_DIRS)
        for f in sorted(files):
            if f in PACK_SKIP_FILES or f.endswith(".pyc"):
                continue
            p = os.path.join(d, f)
            if os.path.isfile(p):
                out[os.path.relpath(p, root)] = _sha(p)
    return out


def record_pack(deck):
    """Fingerprint the deck's pack in the engine's record (the first plan pass; the user's
    --record pack-accepted). Returns the pack root, or None when no pack is found."""
    root = pack_root(deck)
    if not root:
        return None
    with _lock(deck):
        rec = load_record(deck)
        rec["pack"] = {"root": root, "at": _now(), "files": pack_files(root)}
        _write_json(os.path.join(deck, RECORD), rec)
    return root


PACK_CORE = ("design-system.json", "tailwind.config.js", "slide-base.html")
PACK_ASSET_DIRS = ("fonts", "assets")


def _template_stem(name):
    name = os.path.basename(str(name or "").strip())
    return name[:-5] if name.endswith(".html") else name


def deck_templates(deck, state=None):
    """The template stems the deck depends on: deck-state.json slides[].template, plus every
    data-template a slide file carries."""
    used = set()
    state = state if state is not None else load_state(deck)
    for s in (state or {}).get("slides") or []:
        if isinstance(s, dict) and s.get("template"):
            used.add(_template_stem(s["template"]))
    for p in deck_slides(deck):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        used.update(_template_stem(m) for m in re.findall(r"data-template=[\"']([^\"']+)[\"']", text))
    used.discard("")
    return used


def pack_in_scope(rel, used):
    """True for the pack files a deck depends on: the manifest, the Tailwind config, the slide
    base, the fonts and assets, and the templates the deck names. Anything else (the charts,
    the gallery, the other templates, the docs) a deck can ignore."""
    rel = rel.replace(os.sep, "/")
    if rel in PACK_CORE:
        return True
    parts = rel.split("/")
    if parts[0] in PACK_ASSET_DIRS or (len(parts) > 2 and parts[0] == "templates" and parts[1] in PACK_ASSET_DIRS):
        return True
    return len(parts) == 2 and parts[0] == "templates" and _template_stem(parts[1]) in used


def pack_check(deck):
    """(problems, warnings). A change to a file the deck depends on blocks; a change to any
    other pack file is only listed. Records written by 1.10.0-1.10.2 hold a hash of every
    pack file, so they are re-scoped here, on read."""
    rec = load_record(deck).get("pack")
    if not rec:
        return [], []
    root = pack_root(deck)
    if not root:
        return [f"the deck's design-system pack cannot be found (the plan was checked against {rec.get('root')})"], []
    if root != rec.get("root"):
        return [f"the deck now uses the pack at {root}; the plan was checked against {rec.get('root')}"], []
    now, then = pack_files(root), rec.get("files") or {}
    used = deck_templates(deck)
    diff = {"changed": sorted(k for k in now.keys() & then.keys() if now[k] != then[k]),
            "added": sorted(now.keys() - then.keys()), "removed": sorted(then.keys() - now.keys())}

    def line(d):
        return [f"{w}: {', '.join(v[:6])}{' …' if len(v) > 6 else ''}" for w, v in d.items() if v]

    hard = {w: [k for k in v if pack_in_scope(k, used)] for w, v in diff.items()}
    soft = {w: [k for k in v if not pack_in_scope(k, used)] for w, v in diff.items()}
    problems = ([f"the design-system pack changed since the plan was checked ({rec.get('at')}) — "
                 f"{'; '.join(line(hard))}"] if any(hard.values()) else [])
    warnings = ([f"the design-system pack has changes the deck does not depend on — {'; '.join(line(soft))}"]
                if any(soft.values()) else [])
    return problems, warnings


def pack_problems(deck):
    """[] while the files of the pack the deck depends on are the ones the plan was checked
    against (or none is recorded yet); otherwise what changed."""
    return pack_check(deck)[0]


def pack_warnings(deck):
    return pack_check(deck)[1]


def pack_fix(deck):
    return ("a brand pack is not the deck's to change: restore it (the pack's own version control, or a "
            f"fresh copy); if the user changed it on purpose, record their word: imprimatur next --deck-dir {deck} "
            "--record pack-accepted")


def record_pass(deck, kind, ok, **extra):
    """Called by qa.py (whole-deck run) and motion_harness.py (whole-deck run) when they finish."""
    record(deck, kind, ok, files=files_hash(deck, kind), **extra)


def recorded_current(deck, kind, state):
    """(ok, why): a recorded pass of `kind` that covers the files as they are now."""
    g = ((state or {}).get("gates") or {}).get(kind)
    if not g:
        return False, f"no {kind} run on record"
    if not g.get("pass"):
        return False, f"the last {kind} run failed ({g.get('at', '?')})"
    if g.get("files") != files_hash(deck, kind):
        return False, f"files changed since the last {kind} pass ({g.get('at', '?')})"
    return True, ""


# ── the gates ────────────────────────────────────────────────────────────────────────────────
def _run(argv, timeout=1800):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GateError(f"{os.path.basename(argv[1])} did not run: {e}")
    return p


def _tail(text, n=12):
    lines = [l for l in (text or "").splitlines() if l.strip()]
    return lines[-n:]


def gate_plan(deck, breather=None):
    """plan_check.py on the 4a plan in design-decisions.md (template variety, the deck idea,
    the visual budget). Records gates.plan. Breathers: the pack's templateRoles.breather, else
    the deck's own list (deck-state.json `breathers`), which plan_check.py reads itself, so the
    gate and a hand run agree; `breather` (--breather) overrides both for this run, as
    plan_check.py's own flag does."""
    changed = pack_problems(deck)
    if changed:
        record(deck, "plan", False)
        return result("plan", False, changed, pack_fix(deck), stage="pack")
    p = _run([PY, os.path.join(HERE, "plan_check.py"), "--deck-dir", deck]
             + (["--breather", breather] if breather else []), timeout=300)
    ok = p.returncode == 0
    record(deck, "plan", ok)
    if ok and not load_record(deck).get("pack"):
        record_pack(deck)
    return result("plan", ok, [] if ok else _tail(p.stdout + p.stderr, 10),
                  None if ok else f"fix the plan in design-decisions.md; plan_check.py --deck-dir {deck}")


def gate_slide(deck, files):
    """validate.py's static rules and the per-slide copy lint: what runs after every slide
    write. No browser."""
    if not files:
        return result("slide", False, ["no slide named (--files)"], error=True)
    paths = [f if os.path.isabs(f) else os.path.join(deck, f) for f in files]
    missing = [p for p in paths if not os.path.isfile(p)]
    if missing:
        return result("slide", False, [f"no such slide: {p}" for p in missing], error=True)
    env = dict(os.environ, DECK=deck)
    v = subprocess.run([PY, os.path.join(HERE, "validate.py")] + paths, capture_output=True, text=True, env=env)
    c = subprocess.run([PY, os.path.join(HERE, "check_copy.py")] + paths, capture_output=True, text=True, env=env)
    problems = []
    if v.returncode not in (0, 1):
        raise GateError("validate.py: " + " ".join(_tail(v.stderr, 3)))
    if v.returncode:
        problems += [l for l in v.stdout.splitlines() if "FAIL" in l][:20] or _tail(v.stdout)
    if c.returncode:
        problems += [l for l in c.stdout.splitlines() if "FAIL" in l][:20] or _tail(c.stdout + c.stderr)
    return result("slide", not problems, problems,
                  None if not problems else "fix the slide, then run the check again")


def _parse_range(spec):
    out = set()
    for part in str(spec).split(","):
        a, _, b = part.strip().partition("-")
        if a:
            out.update(range(int(a), int(b or a) + 1))
    return out


def gate_chunk(deck, slides=None, files=None):
    """A designer's chunk is done: every slide in it was logged (log_slide.py --status
    written/revised/approved) and qa.py --files passes on them. The chunk is named by slide
    numbers from the plan, so the check needs no transcript."""
    state = load_state(deck) or {}
    rows = state.get("slides", []) or []
    if slides:
        nums = _parse_range(slides)
        rows = [r for r in rows if r.get("n") in nums]
        missing_n = sorted(nums - {r.get("n") for r in rows})
    else:
        names = {os.path.basename(f) for f in files or []}
        rows = [r for r in rows if r.get("file") in names]
        missing_n = sorted(names - {r.get("file") for r in rows})
    problems = [f"slide {m} is not in deck-state.json" for m in missing_n]
    targets = []
    for r in rows:
        p = os.path.join(deck, r.get("file") or "")
        if not r.get("file") or not os.path.isfile(p):
            problems.append(f"slide {r.get('n')}: {r.get('file') or 'no file'} is not on disk")
        elif r.get("status") not in DONE_STATUSES:
            problems.append(f"slide {r.get('n')} ({r['file']}) is '{r.get('status')}': it was never logged "
                            "after it was written (log_slide.py --status written), so nobody recorded "
                            "looking at it on its own")
            targets.append(p)
        else:
            targets.append(p)
    if not targets and not problems:
        problems.append("no slide in the chunk")
    if targets:
        q = _run([PY, QA, "--files"] + targets + ["--json"])
        try:
            rep = json.loads(q.stdout)
        except ValueError:
            raise GateError("qa.py: " + " ".join(_tail(q.stderr or q.stdout, 3)))
        if not rep.get("pass"):
            problems.append(f"qa.py: {rep.get('total_failures')} failure(s) — "
                            f"qa.py --files {' '.join(os.path.basename(t) for t in targets)} lists them")
    # (2026-12-19) a carried pair is judged while the slides can still change: a different ground,
    # a size, an SVG part — named now, not at motion time. Only a chunk with a data-carry mark pays the browser.
    marked = [t for t in targets if re.search(r"""\bdata-carry\s*=""", open(t, encoding="utf-8").read())]
    if marked:
        c = _run([PY, os.path.join(HERE, "choreograph.py"), "--deck-dir", deck, "--carry-check", "--files"] + marked)
        if c.returncode != 0:
            problems += [ln for ln in (c.stdout or "").splitlines() if "REFUSED" in ln] or \
                        ["choreograph.py --carry-check: " + " ".join(_tail(c.stderr or c.stdout, 3))]
    return result("chunk", not problems, problems,
                  None if not problems else "fix the slides (or log them), then check the chunk again")


def gate_deck(deck):
    """Whole-deck qa.py; qa.py records its own pass (gates.deck) with the files it judged. Then,
    on a deck that has its art direction (art-direction.md), ambition_score.py: more than a third
    of the slides left as their template with the words changed FAILs the deck (gates.ambition,
    recorded with the slides' hash; a current pass is not measured again)."""
    q = _run([PY, QA, "--deck-dir", deck, "--json"])
    try:
        rep = json.loads(q.stdout)
    except ValueError:
        raise GateError("qa.py: " + " ".join(_tail(q.stderr or q.stdout, 3)))
    problems, fixes = [], []
    if not rep.get("pass"):
        problems.append(f"qa.py: {rep.get('total_failures')} failure(s) across the deck")
        problems += [f"{f['check']}: {f['slide']}: {f['text']}" for f in rep.get("joins") or [] if not f.get("waived")]
        fixes.append(f"qa.py --deck-dir {deck} lists them")
    problems += unchecked_problems(deck)     # a passing run has just cleared them; one still here holds
    amb_problems, warnings = ambition_check(deck)
    if amb_problems:
        problems += amb_problems
        fixes.append(f"ambition_score.py --deck-dir {deck} lists every slide; route the bare-template slides "
                     "to a designer with their art-direction.md concepts")
    return result("deck", not problems, problems, "; ".join(fixes) or None, warnings=warnings)


ART = "art-direction.md"
AMBITION = os.path.join(HERE, "ambition_score.py")


def ambition_check(deck):
    """(problems, warnings) of the ambition measure on the deck as it is now."""
    if not os.path.isfile(os.path.join(deck, ART)):
        return [], [f"no {ART}: ambition not measured (a deck made before the art-direction step)"]
    state = load_state(deck)
    ok, _ = recorded_current(deck, "ambition", state)
    if ok:
        return [], []
    a = _run([PY, AMBITION, "--deck-dir", deck, "--json", "--record"])
    try:
        r = json.loads(a.stdout)
    except ValueError:
        raise GateError("ambition_score.py: " + " ".join(_tail(a.stderr or a.stdout, 3)))
    warnings = list(r.get("warnings") or [])
    if r.get("pass"):
        return [], warnings
    sys.path.insert(0, HERE)
    import ambition_score
    return [f"ambition: {ambition_score.fail_message(r)}"], warnings


def art_problems(deck, state=None):
    """What art-direction.md lacks: the visual system (motif or concept, vocabulary, colour roles,
    what is forbidden) before a per-slide section, and in that section one entry per slide of the
    plan, each naming where the eye lands (`Eye:`)."""
    path = os.path.join(deck, ART)
    if not os.path.isfile(path):
        return [f"no {ART} in the deck folder: the art-director role writes it after the plan (step 4art)"]
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    out = []
    if len(text.encode()) > ART_MAX:
        out.append(f"{ART} is {len(text.encode())} bytes (cap {ART_MAX}): every designer reads it whole — cut it")
    m = re.search(r"^#{1,3}\s.*per[ -]slide.*$", text, re.I | re.M)
    if not m:
        return out + [f"{ART} has no per-slide section (a heading with 'Per slide')"]
    system, per = text[:m.start()], text[m.end():]
    for words, what in ((r"motif|concept", "the motif (the one visual idea the deck is drawn on)"),
                        (r"vocabulary", "the vocabulary (each recurring subject and the mark that draws it)"),
                        (r"colou?r", "the colour roles"),
                        (r"forbidden|never|don['’]t", "what is forbidden")):
        if not re.search(words, system, re.I):
            out.append(f"{ART}: the visual system names no {what}")
    state = load_state(deck) if state is None else state
    nums = sorted({s.get("n") for s in (state or {}).get("slides", []) or [] if isinstance(s.get("n"), int)})
    starts = [(int(x.group(1)), x.start()) for x in
              re.finditer(r"^\s*(?:[-*]\s*)?(?:\*\*\s*(?:slide\s*)?|#{2,4}\s*(?:slide\s*)?|slide\s+)(\d{1,2})\b",
                          per, re.I | re.M)]
    entries = {}
    for i, (n, at) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else len(per)
        entries.setdefault(n, per[at:end])
    for n in nums:
        e = entries.get(n)
        if e is None:
            out.append(f"{ART}: no entry for slide {n:02d} in the per-slide section")
        elif not re.search(r"\beye\b\s*:", e, re.I):
            out.append(f"{ART}: slide {n:02d} does not say where the eye lands (`Eye: …`)")
        elif len(e.strip()) < ART_MIN_ENTRY:
            out.append(f"{ART}: slide {n:02d} has {len(e.strip())} characters: a concept needs the drawing, "
                       "the device and the eye")
    return out


ART_MAX = 16000          # bytes: the art direction is read whole by every designer (the calibration deck's: 9.1 KB)
ART_MIN_ENTRY = 80       # characters in one slide's entry


def gate_art(deck):
    """art-direction.md is there and whole (art_problems). Records gates.art."""
    problems = art_problems(deck)
    record(deck, "art", not problems)
    return result("art", not problems, problems,
                  None if not problems else f"the art-director role fixes {ART} (its brief: roles/art-director.md)")


def _audit_snapshot(deck, only=None):
    """What --begin keeps beside the one hash, so the check can say which slide changed and who
    wrote it: each live slide's sha, and its row in deck-state.json (status, updated_at) as
    log_slide.py last left it. `only`: the slide file names of one chunk."""
    state = load_state(deck) or {}
    rows = {r.get("file"): [r.get("updated_at"), r.get("status")]
            for r in state.get("slides", []) or [] if r.get("file")}
    slides = {os.path.basename(p): _sha(p) for p in deck_slides(deck, state) if os.path.isfile(p)
              and (only is None or os.path.basename(p) in only)}
    return {"slides": slides, "logged": {n: rows.get(n) for n in slides}}


def _scoped_hash(deck, only):
    """files_hash(deck, "audits") over one chunk's slides (and waivers.json) only."""
    deck = os.path.realpath(deck)
    paths = [p for p in deck_slides(deck) if os.path.basename(p) in only]
    h = hashlib.sha256()
    for p in paths + [os.path.join(deck, "waivers.json")]:
        if os.path.isfile(p):
            h.update(os.path.relpath(p, deck).encode() + b"\0" + _sha(p).encode() + b"\n")
    h.update(f"n={len(paths)}".encode())
    return h.hexdigest()[:20]


def _chunk_spec(nums):
    nums = sorted(nums)
    if nums == list(range(nums[0], nums[-1] + 1)):
        return f"{nums[0]}-{nums[-1]}"
    return ",".join(str(n) for n in nums)


def open_chunk_audits(state):
    """The per-chunk audit windows (gates `audits:<slides>`) that are not closed with a pass."""
    g = (state or {}).get("gates") or {}
    return sorted((k.split(":", 1)[1], "still running: no end check on record" if v.get("running")
                   else "failed") for k, v in g.items() if k.startswith("audits:") and not v.get("pass"))


def gate_audits(deck, begin=False, not_isolated=False, slides=None):
    """The audit roles are read-only. --begin records the slides' hash when they start; the
    check at the end fails if a slide changed in between that no designer logged. A slide the
    orchestrator routed to a designer after --begin is a revision, not an audit role's write:
    log_slide.py stamped its row `revised` since --begin. --not-isolated labels a run where
    the blind critique ran in the same session as the rest (it still counts).

    --slides A-B scopes the window to one design chunk: the brand audit streamed on a chunk
    while other chunks are still being designed (their slides change, and are not this
    window's). Its record is gates `audits:A-B`; the whole-deck end check also fails while any
    such window is still running or failed, so every audit that ran stayed read-only."""
    key, only = "audits", None
    if slides:
        try:
            nums = _parse_range(slides)
        except ValueError:
            return result("audits", False, [f"bad --slides {slides!r} (want e.g. 4-6)"], error=True)
        rows = {r.get("n"): r.get("file") for r in (load_state(deck) or {}).get("slides", []) or []}
        missing = sorted(n for n in nums if not rows.get(n) or not os.path.isfile(os.path.join(deck, rows[n])))
        if missing:
            return result("audits", False, [f"slide {n} is not a slide on disk in deck-state.json" for n in missing],
                          "audit a chunk once its slides are written and logged", error=True)
        key, only = f"audits:{_chunk_spec(nums)}", {rows[n] for n in nums}
    snapshot = (lambda: _audit_snapshot(deck, only))
    h = files_hash(deck, "audits") if only is None else _scoped_hash(deck, only)
    if begin:
        record(deck, key, False, files=h, running=True, **snapshot())
        return result("audits", True, note=("audits started; slides hashed" if only is None else
                                            f"chunk audit {key.split(':', 1)[1]} started; its slides hashed"))
    g = ((load_state(deck) or {}).get("gates") or {}).get(key) or {}
    if not g.get("files"):
        return result("audits", False, ["no audit start on record" + ("" if only is None else f" for {key}")],
                      f"run imprimatur check audits --deck-dir {deck} --begin"
                      + ("" if only is None else f" --slides {slides}") + " before the audits")
    if only is None:
        open_ = open_chunk_audits(load_state(deck))
        if open_:
            return result("audits", False,
                          [f"the brand audit on slides {s} is {why}" for s, why in open_],
                          "close each chunk audit (imprimatur check audits --slides A-B after its report is "
                          "saved), or re-run it; then run this check again")
    if g["files"] != h:
        before, now = g.get("slides"), snapshot()
        if before is None:      # a start recorded before per-slide hashes: no way to say which
            record(deck, key, False, files=g["files"], changed=True)
            return result("audits", False, ["a slide changed while the read-only audits ran"],
                          "an audit role wrote a slide, or a revision was routed after --begin "
                          "(this start predates per-slide records, so the check cannot tell): "
                          "revert the audit's change, or run --begin again and re-run the audits")
        logged = g.get("logged") or {}
        changed = sorted(n for n in set(before) | set(now["slides"])
                         if before.get(n) != now["slides"].get(n))
        routed, unlogged = [], []
        for n in changed:
            row = now["logged"].get(n)
            if n in now["slides"] and row and row != logged.get(n) and row[1] == "revised":
                routed.append(n)
            else:
                unlogged.append(n)
        other = not changed     # the hash moved on something that is not a slide (waivers.json)
        if unlogged or other:
            record(deck, key, False, files=g["files"], changed=True, slides=before,
                   logged=logged)
            problems = [f"{n}: changed after --begin with no revision logged for it "
                        "(log_slide.py --status revised): an audit role wrote it, "
                        "or it was edited by hand" for n in unlogged]
            if other:
                problems.append("waivers.json changed while the read-only audits ran")
            if routed:
                problems.append("routed revisions, logged by a designer, are not the cause: "
                                + ", ".join(routed))
            return result("audits", False, problems,
                          "an audit role wrote a slide: revert that change, route it as a fix, "
                          "re-run the audits", routed=routed)
        # only routed revisions: the audits stayed read-only; what they reported on those
        # slides predates the revision, which phase 6's targeted re-check covers
        claims = _owner_claims(deck)
        if claims:
            record(deck, key, False, files=g["files"], slides=before, logged=logged, claims=len(claims))
            return result("audits", False, claims, OWNER_CLAIMS_FIX, routed=routed)
        record(deck, key, True, files=h, isolated=not not_isolated, routed=routed)
        return result("audits", True, isolated=not not_isolated, routed=routed,
                      note=f"{len(routed)} slide(s) revised by a designer after --begin, logged "
                           f"({', '.join(routed)}): audit findings on them predate the revision")
    claims = _owner_claims(deck)
    if claims:
        record(deck, key, False, files=g["files"], slides=g.get("slides"), logged=g.get("logged"), claims=len(claims))
        return result("audits", False, claims, OWNER_CLAIMS_FIX)
    record(deck, key, True, files=h, isolated=not not_isolated)
    return result("audits", True, isolated=not not_isolated)


OWNER_CLAIMS_FIX = ("an audit stated an owner decision that is not on record (waivers.json, deck-state.json "
                    "skeleton.approved / review.accepted): re-run that audit, or strike the claim from its saved "
                    "report and route the finding to the owner. Only the owner writes the record.")


def _owner_claims(deck):
    """Problems for the claims of an owner decision in the audit reports saved in the deck
    folder (handoff/5-*.md, audits/*.md) that the folder does not hold (owner_claims.py)."""
    import owner_claims
    found = owner_claims.check_reports(deck, owner_claims.default_reports(deck))
    return [f"{os.path.relpath(p, deck)}:{n}: states an owner decision not on record — \"{s_[:140]}\""
            for p, bad in found.items() for n, s_ in bad]


def gate_assembly(deck):
    """index.html exists, and deck-metadata.json, deck-state.json and the disk agree on the
    slide count (the drift deck_consistency.py nudges about after the fact)."""
    state = load_state(deck) or {}
    problems = []
    if not os.path.isfile(os.path.join(deck, "index.html")):
        problems.append("no index.html: the deck was never assembled")
    n_state = len([s for s in state.get("slides", []) or [] if s.get("file")])
    n_live = len(deck_slides(deck, state))
    meta = {}
    try:
        with open(os.path.join(deck, "deck-metadata.json"), encoding="utf-8") as f:
            meta = json.load(f) or {}
    except (OSError, ValueError):
        problems.append("deck-metadata.json is missing or unreadable")
    if meta and meta.get("slide_count") not in (None, n_live):
        problems.append(f"deck-metadata.json says {meta.get('slide_count')} slides; {n_live} are live")
    if n_state and n_state != n_live:
        problems.append(f"deck-state.json lists {n_state} slides; {n_live} of them are on disk")
    problems += unchecked_problems(deck)
    ok = not problems
    record(deck, "assembly", ok, files=files_hash(deck, "assembly"))
    return result("assembly", ok, problems, None if ok else f"assemble_deck.py --deck-dir {deck}")


def motion_enabled(state):
    m = (state or {}).get("motion")
    return bool(m.get("enabled")) if isinstance(m, dict) else bool(m)


def story_warnings(deck):
    """story_score.py's estimate and findings as warnings: advice beside a passing harness,
    never a FAIL (a story is judged by the motion critic, not gated)."""
    try:
        import story_score
        r = story_score.score(deck)
        d = r["deck"]
        return [f"story: {d['tells']}/{d['slides']} slides tell their point (story_score.py {deck})"] + \
            [f"story: {x}" for x in story_score.findings(r)]
    except Exception:            # the scorecard is optional: it never decides the gate
        return []


def gate_motion(deck):
    """motion_harness.py on the whole deck, three runs (MOTION_RUNS: the slides, --cuts,
    --determinism); each records its own pass (gates.motion, gates.motion-cuts,
    gates.motion-determinism). The gate passes when all three exit 0."""
    if not motion_enabled(load_state(deck)):
        return result("motion", True, note="motion is off for this deck")
    problems, fixes = [], []
    for kind, flags in MOTION_RUNS.items():
        p = _run([PY, MOTION_HARNESS, deck] + flags, timeout=3600)
        if p.returncode == 1:
            problems += [f"{kind}: {x}" for x in _tail(p.stdout, 6)]
            fixes.append(f"motion_harness.py {deck} {' '.join(flags)}".strip())
        elif p.returncode != 0:
            raise GateError(f"motion_harness.py {' '.join(flags)}: " + " ".join(_tail(p.stderr or p.stdout, 3)))
    if not problems:
        return result("motion", True, warnings=story_warnings(deck))
    return result("motion", False, problems, " ; ".join(fixes) + " — each shows its findings")


def _import(name):
    try:
        return __import__(name)
    except Exception as e:  # noqa: BLE001
        raise GateError(f"{name}.py cannot be imported: {e}")


def review_problems(deck, state):
    """The review gate as it was in hooks/export_gate.py, plus apply_edits.py --check."""
    ann_path = os.path.join(deck, "annotations.json")
    review = (state or {}).get("review", {}) or {}
    if not os.path.isfile(ann_path):
        if review.get("offered") or review.get("fast_track"):
            problems = []
        else:
            return [f"no review round recorded: {ann_path} does not exist, and deck-state.json has "
                    "neither review.offered nor review.fast_track set. Run §9 first: build the review "
                    "harness (build_review.py --serve), hand it to the user and record "
                    "\"review\": {\"offered\": true} — or record \"review\": {\"fast_track\": true} if the "
                    "§1 fast-track genuinely applies. Never export a deck whose review was skipped."]
    else:
        try:
            with open(ann_path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise GateError(f"{ann_path} is unreadable: {e}")
        open_items = [a for a in data.get("annotations", []) if a.get("status") == "open"]
        problems = [f"open annotation #{a.get('id')}: {str(a.get('comment', ''))[:80]} "
                    f"(slide: {a.get('slide_file', '?')})" for a in open_items[:5]]
        if len(open_items) > 5:
            problems.append(f"…and {len(open_items) - 5} more open annotation(s)")
        if open_items:
            problems.append("resolve or decline each (annotations.py resolve/decline <id>)")
    if os.path.isfile(APPLY_EDITS) and os.path.isfile(ann_path):
        p = _run([PY, APPLY_EDITS, "--deck-dir", deck, "--check"], timeout=300)
        if p.returncode == 1:
            problems.append("staged review edits are not applied to the slide source "
                            f"(apply_edits.py --deck-dir {deck}, then promote them)")
        elif p.returncode not in (0, 1):
            raise GateError("apply_edits.py --check: " + " ".join(_tail(p.stderr or p.stdout, 3)))
    return problems


def gate_review(deck):
    state = load_state(deck)
    problems = review_problems(deck, state)
    why = _import("fact_record").gate_status(deck)
    if why:
        problems.append(f"fact record: {why} (fact_record.py --deck-dir {deck} --check)")
    problems += unchecked_problems(deck)
    ok = not problems
    record(deck, "review", ok)
    return result("review", ok, problems)


def copy_problems(deck):
    """Waivers sanity and the deck-level copy lint, waivers applied (no browser)."""
    check_copy, waivers, ds_config = _import("check_copy"), _import("waivers"), _import("ds_config")
    try:
        ds = ds_config.load(deck_dir=deck)
    except SystemExit as e:
        raise GateError(f"no pack for this deck: {e}")
    slides = check_copy.deck_slides(deck)
    findings = check_copy.lint_files(slides, ds, deck=True) if slides else []
    rep = waivers.apply(deck, ds, findings, scope={os.path.basename(p) for p in slides}, whole_deck=True)
    problems = []
    if rep.get("error"):
        problems.append(f"waivers.json: {rep['error']}")
    if rep.get("over_cap"):
        problems.append(f"waivers.json holds {rep['count']} waivers; the pack allows {rep['max']} — "
                        "too many waivers: fix instead")
    open_fails = [f for f in findings if f["severity"] == "FAIL" and not f.get("waived")]
    problems += [f"copy: {f['slide']}: {f['check']} — {f['text'][:140]}" for f in open_fails[:8]]
    if len(open_fails) > 8:
        problems.append(f"copy: …and {len(open_fails) - 8} more")
    if problems:
        problems.append("fix the copy (check_copy.py --deck-dir <deck> lists every finding), or, when the "
                        "owner accepts one, record it in waivers.json (scripts/waivers.py)")
    return problems


def export_gate(deck):
    """The door. Every check below must pass on the deck as it is now; the first group stops
    at its first failure (the order the hook always used), the strict group lists all."""
    deck = os.path.abspath(deck)
    state = load_state(deck)

    changed = pack_problems(deck)
    if changed:
        return result("export", False, changed, pack_fix(deck), stage="pack")
    why = _import("fact_record").gate_status(deck)
    if why:
        return result("export", False, [f"fact gate: {why}"],
                      f"fact_record.py --deck-dir {deck} --check; restore each lost item or record why (--reason <id>)",
                      stage="fact")
    why = _import("deck_offline").gate_status(deck)
    if why:
        return result("export", False, [why],
                      f"assemble_deck.py --deck-dir {deck} (then choreograph.py --deck-dir {deck} for a motion deck)",
                      stage="offline")
    problems = review_problems(deck, state)
    if problems:
        return result("export", False, problems, None, stage="review")

    # 1.10: the door re-checks what the workflow promised before export
    strict = []
    if state is None:
        strict.append("no deck-state.json: nothing records which slides are live, their status or a QA run")
    else:
        rows = [s for s in state.get("slides", []) or [] if s.get("file")]
        if not rows:
            strict.append("deck-state.json lists no slides")
        not_ok = [f"{s.get('n')} ({s.get('status')})" for s in rows if s.get("status") != "approved"]
        if not_ok:
            strict.append(f"not every slide is approved: {', '.join(not_ok[:10])}"
                          f"{' …' if len(not_ok) > 10 else ''} — re-check each, then "
                          "log_slide.py --deck-dir <deck> --n <n> --status approved")
        strict += unchecked_problems(deck)
        ok, why = recorded_current(deck, "deck", state)
        if not ok:
            strict.append(f"whole-deck QA: {why} — run qa.py --deck-dir {deck} "
                          "(or imprimatur check deck) and fix what it lists")
        if motion_enabled(state):
            for kind, flags in MOTION_RUNS.items():
                ok, why = recorded_current(deck, kind, state)
                if not ok:
                    run = f"motion_harness.py {deck} {' '.join(flags)}".strip()
                    strict.append(f"motion harness{' (' + flags[0] + ')' if flags else ''}: {why} — run {run} "
                                  "(or imprimatur check motion, which runs all three); it must exit 0")
    if strict:
        return result("export", False, strict, None, stage="strict")

    problems = copy_problems(deck)
    if problems:
        return result("export", False, problems, None, stage="copy")
    return result("export", True, warnings=pack_warnings(deck))


def require_export(deck_dir, who):
    """An exporter's first line. Refuses (exit 2) unless the door passes; refuses too when the
    door cannot run (fail closed). A folder that is not a deck is not gated (risk on record:
    slides copied into a bare folder export ungated)."""
    if not deck_dir or not os.path.isdir(deck_dir) or not looks_like_deck(deck_dir):
        return
    try:
        r = export_gate(deck_dir)
    except Exception as e:  # noqa: BLE001 — GateError or an engine bug: fail closed either way
        r = result("export", False, [f"the export check could not run: {e}"],
                   "run imprimatur doctor and fix what it reports", error=True)
    if r["ok"]:
        for w in r.get("warnings") or []:
            print(f"{who}: warning: {w}", file=sys.stderr)
        return
    print(f"{who}: BLOCKED before export ({deck_dir})", file=sys.stderr)
    for p in r["problems"]:
        print(f"  {p}", file=sys.stderr)
    if r.get("fix"):
        print(f"  fix: {r['fix']}", file=sys.stderr)
    sys.exit(2)


# ── command line ─────────────────────────────────────────────────────────────────────────────
def run_gate(args):
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    if not os.path.isdir(deck):
        return result(args.gate, False, [f"no such deck folder: {deck}"], error=True)
    g = args.gate
    if g == "plan":
        return gate_plan(deck, getattr(args, "breather", None))
    if g not in ("export",):
        changed = pack_problems(deck)
        if changed:
            return result(g, False, changed, pack_fix(deck), stage="pack")
    if g == "art":
        return gate_art(deck)
    if g == "slide":
        return gate_slide(deck, args.files)
    if g == "chunk":
        if not (args.slides or args.files):
            return result("chunk", False, ["name the chunk: --slides 6-10 or --files"], error=True)
        return gate_chunk(deck, args.slides, args.files)
    if g == "deck":
        return gate_deck(deck)
    if g == "audits":
        return gate_audits(deck, args.begin, args.not_isolated, args.slides)
    if g == "assembly":
        return gate_assembly(deck)
    if g == "motion":
        return gate_motion(deck)
    if g == "review":
        return gate_review(deck)
    return export_gate(deck)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur check", description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("gate", choices=GATES)
    ap.add_argument("--deck-dir", default=os.environ.get("DECK") or ".")
    ap.add_argument("--files", nargs="+", help="slide files (slide, chunk)")
    ap.add_argument("--slides", help="slide numbers from the plan, e.g. 4-6 or 3,5 (chunk; audits: one chunk's window)")
    ap.add_argument("--breather", help="plan: comma-separated template stems to treat as breathers "
                    "for this run (plan_check.py --breather); a deck on a pack that declares none "
                    "records them in deck-state.json `breathers` instead, so every run sees them")
    ap.add_argument("--begin", action="store_true", help="audits: record the start")
    ap.add_argument("--not-isolated", action="store_true",
                    help="audits: the blind critique ran in this same session (labelled, still counts)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        r = run_gate(args)
    except GateError as e:
        r = result(args.gate, False, [str(e)], "run imprimatur doctor and fix what it reports", error=True)
    if args.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
    else:
        head = "PASS" if r["ok"] else ("ERROR" if r["error"] else "FAIL")
        print(f"{head}  check {r['gate']}" + (f" — {r['note']}" if r.get("note") else ""))
        for p in r["problems"]:
            print(f"  {p}")
        for w in r.get("warnings") or []:
            print(f"  warning: {w}")
        if r.get("fix") and not r["ok"]:
            print(f"  fix: {r['fix']}")
    return 0 if r["ok"] else (3 if r["error"] else 1)


if __name__ == "__main__":
    sys.exit(main())
