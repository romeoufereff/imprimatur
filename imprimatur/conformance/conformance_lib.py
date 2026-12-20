"""Shared by build_reference.py and run_conformance.py: where things are, the ACME pack, a
scratch copy of the reference deck, the engine's commands, and the QA result made comparable."""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "scripts")
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
REFERENCE = os.path.join(HERE, "reference")
REFERENCE_QA = os.path.join(HERE, "reference-qa.json")
SAMPLE = os.path.join(HERE, "sample", "request.md")
def requested_slides(path=None):
    """The slide count the request asks for (its `**Length:** N slides` line); 7 when it names none."""
    try:
        with open(path or SAMPLE, encoding="utf-8") as f:
            m = re.search(r"\*\*Length:\*\*\s*(\d+)\s+slides", f.read())
    except OSError:
        m = None
    return int(m.group(1)) if m else 7


RUN_FILE = "conformance-run.json"  # written into the deck folder by --record, never into the repo
SLIDE_RE = re.compile(r"^\d{2}-[\w-]+\.html$")
PY = sys.executable
sys.path.insert(0, SCRIPTS)

SLIDES = [  # (n, template stem, slug, focal point): the reference deck, slide by slide
    (1, "01-cover", "cover", "the deck title, Platform review"),
    (2, "04-statement", "one-path", "one deployment path for every account"),
    (3, "05-big-number", "retention", "124 % net revenue retention"),
    (4, "08-three-column", "three-parts", "the platform's three parts"),
    (5, "18-process", "migration", "the four migration steps"),
    (6, "11-comparison", "before-after", "the after column"),
    (7, "25-close", "next", "multi-region in Q4"),
]


def acme_pack():
    """The ACME pack: packs/acme beside the plugin in the full repository, or the plugin's own
    default pack in the public snapshot (where ACME ships as imprimatur/design-system)."""
    for cand in (os.path.join(os.path.dirname(PLUGIN), "packs", "acme"), os.path.join(PLUGIN, "design-system")):
        try:
            with open(os.path.join(cand, "design-system.json"), encoding="utf-8") as f:
                if json.load(f).get("id") == "acme":
                    return cand
        except (OSError, ValueError):
            continue
    return None


def env(pack):
    """The engine's environment for the kit: the ACME pack, whatever the caller's shell says."""
    e = {k: v for k, v in os.environ.items() if k not in ("DECK", "DECK_DESIGN_SYSTEM")}
    e["DECK_DESIGN_SYSTEM"] = pack
    return e


def write_state(deck, pack, **kw):
    p = os.path.join(deck, "deck-state.json")
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s["design_system"] = pack
    s.update(kw)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)
    return s


def read_state(deck):
    with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
        return json.load(f)


def reference_slides():
    return sorted(f for f in os.listdir(REFERENCE) if SLIDE_RE.match(f))


def fresh_copy(tmp, name, pack):
    """The reference deck in a scratch folder, as a designer leaves it: slides written, not
    yet checked. Intake and the plan are taken as done (they are the agent's part)."""
    d = os.path.join(tmp, name)
    os.makedirs(d)
    files = reference_slides()
    for f in files:
        shutil.copy2(os.path.join(REFERENCE, f), os.path.join(d, f))
    fonts = os.path.join(pack, "templates", "fonts")
    if os.path.isdir(fonts):
        shutil.copytree(fonts, os.path.join(d, "fonts"))
    shutil.copy2(SAMPLE, os.path.join(d, "deck-brief.md"))
    with open(os.path.join(d, "design-decisions.md"), "w", encoding="utf-8") as f:
        f.write("# Design decisions — conformance reference\n")
    with open(os.path.join(d, "narrative-outline.md"), "w", encoding="utf-8") as f:
        f.write("# Narrative outline — conformance reference (stand-in: the narrative is the agent's part)\n")
    write_state(d, pack, runner="subagents", motion={"enabled": False}, skeleton={"approved": True},
                slides=[{"n": int(f[:2]), "file": f, "status": "pending"} for f in files])
    return d


def run(argv, pack, timeout=600):
    p = subprocess.run([PY] + argv, capture_output=True, text=True, env=env(pack), timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def check(gate, deck, pack, *extra):
    rc, out, err = run([CLI, "check", gate, "--deck-dir", deck, "--json"] + list(extra), pack)
    try:
        return rc, json.loads(out)
    except ValueError:
        return rc, {"problems": [(out + err)[-400:]]}


def log(deck, pack, n, status):
    """log_slide.py, the way a designer logs a slide (the template, visual and focal point
    come from SLIDES). Raises when the log is refused: a kit that cannot log proves nothing."""
    row = next(r for r in SLIDES if r[0] == n)
    rc, out, err = run([os.path.join(SCRIPTS, "log_slide.py"), "--deck-dir", deck, "--n", str(n),
                        "--file", f"{n:02d}-{row[2]}.html", "--template", row[1], "--visual", "none",
                        "--focal", row[3], "--status", status], pack)
    if rc:
        raise SystemExit(f"conformance: log_slide.py refused slide {n}: {(out + err)[-300:]}")
    return rc


def run_qa(deck, pack):
    rc, out, err = run([os.path.join(SCRIPTS, "qa.py"), "--deck-dir", deck, "--json"], pack)
    try:
        return json.loads(out)
    except ValueError:
        return {"pass": False, "error": (out + err)[-400:]}


VOLATILE = {"cached", "elapsed", "elapsed_s", "seconds", "time", "duration_ms"}


def normalise_qa(qa):
    """qa.py's JSON without what changes from run to run (cache hits, timings, absolute
    paths): what is left must match the reference exactly."""
    def walk(x):
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items() if k not in VOLATILE}
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, str) and os.sep in x and os.path.isabs(x):
            return os.path.basename(x)
        return x
    return walk(qa)


def diff_json(a, b, path=""):
    """Paths where two JSON values differ (first 20)."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}/{k}: only in {'reference' if k in a else 'this run'}")
            else:
                out += diff_json(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff_json(x, y, f"{path}[{i}]")
    elif a != b:
        out.append(f"{path or '/'}: reference {json.dumps(a)[:80]} · this run {json.dumps(b)[:80]}")
    return out[:20]


def slide_diff(a, b):
    fa = sorted(f for f in os.listdir(a) if SLIDE_RE.match(f))
    fb = sorted(f for f in os.listdir(b) if SLIDE_RE.match(f)) if os.path.isdir(b) else []
    out = []
    if fa != fb:
        out.append(f"slide files differ: {fa} vs {fb}")
    for f in sorted(set(fa) & set(fb)):
        if open(os.path.join(a, f), "rb").read() != open(os.path.join(b, f), "rb").read():
            out.append(f"{f} differs from what the template gives now")
    return out
