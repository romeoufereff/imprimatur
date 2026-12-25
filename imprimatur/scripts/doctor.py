#!/usr/bin/env python3
"""
imprimatur doctor — is this install ready to build a deck, and which pack is in force?

Checks, in order, each with the command that fixes a problem:
  python     3.10 or newer
  packages   the engine's Python packages (the forge's and the test runner's are optional)
  browsers   Playwright's Chromium and WebKit binaries
  tailwind   Node, npm and the Tailwind CLI that deck assembly compiles with
  engine     where the engine root is, and whether it was found from this file's location
             or only through $IMPRIMATUR_ROOT
  pack       which pack is in force and where it came from (explicit, the deck's
             deck-state.json, $DECK_DESIGN_SYSTEM, or the default inside the engine), its
             contract, and any source that is set but points at nothing
  symlinks   none inside the engine folder (an agent that installs a copy may not keep them,
             and some refuse a link that leaves the folder); a link in an outside pack warns
  context    only where this session's log can be found ($IMPRIMATUR_SESSION_LOG, or the
             adapter's `session_log`): a first turn over 40 K tokens warns. imprimatur's own
             share is about 6–7 K; measured deck sessions started at 70–94 K, the rest other
             servers, plugins and the skill listing, re-read on every turn (INSTALL.md § Run lean)

Usage:
    imprimatur doctor [--deck-dir D] [--design-system P] [--json]
    python3 scripts/doctor.py ...                (the same thing)

Exit 0 when nothing FAILs (warnings allowed), 1 otherwise. No network, nothing written.
"""
import argparse
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402

OK, WARN, FAIL = "ok", "warn", "FAIL"

# (import name, pip name, required, why)
PACKAGES = [
    ("playwright", "playwright", True, "renders slides for the checks and the exports"),
    ("pptx", "python-pptx", True, "PPTX export"),
    ("PIL", "Pillow", True, "images in exports and SVG rasterising"),
    ("pypdf", "pypdf", True, "merges per-slide PDFs"),
    ("numpy", "numpy", True, "SVG geometry"),
    ("pdfplumber", "pdfplumber", False, "the forge reads PDF brand guides"),
    ("pypdfium2", "pypdfium2", False, "the forge rasterises PDF pages"),
    ("cv2", "opencv-python-headless", False, "the motion check compares pictures faster"),
    ("pytest", "pytest", False, "validate_all.sh runs svg-reconstruct's tests"),
]

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache"}


class Report:
    def __init__(self):
        self.rows = []

    def add(self, area, level, msg, fix=None):
        self.rows.append({"area": area, "level": level, "msg": msg, "fix": fix})

    @property
    def failed(self):
        return any(r["level"] == FAIL for r in self.rows)


def check_python(rep):
    v = sys.version_info
    if v >= (3, 10):
        rep.add("python", OK, f"{v.major}.{v.minor}.{v.micro} at {sys.executable}")
    else:
        rep.add("python", FAIL, f"{v.major}.{v.minor} is too old: two engine scripts need 3.10+",
                "install Python 3.10 or newer and run the engine with it")


def check_packages(rep):
    req = os.path.join(_paths.plugin_root(__file__), "requirements.txt")
    for mod, pip, required, why in PACKAGES:
        found = importlib.util.find_spec(mod) is not None
        if mod == "pypdf" and not found:
            found = importlib.util.find_spec("PyPDF2") is not None
        if found:
            rep.add("packages", OK, f"{pip}")
        else:
            rep.add("packages", FAIL if required else WARN,
                    f"{pip} missing ({why})" + ("" if required else ", optional"),
                    f"pip install -r {req}" if required else f"pip install {pip}")


def pinned(req, name):
    """The version requirements.txt pins `name` to, or None."""
    m = re.search(rf"^{re.escape(name)}==([\w.]+)", open(req, encoding="utf-8").read(), re.M)
    return m and m.group(1)


def check_playwright_version(rep, have=None):
    """Each Playwright brings its own Chromium: with another one than the pinned, a check may judge a slide differently."""
    want = pinned(os.path.join(_paths.plugin_root(__file__), "requirements.txt"), "playwright")
    if have is None:
        try:
            have = importlib.metadata.version("playwright")
        except importlib.metadata.PackageNotFoundError:
            return
    if want and have != want:
        rep.add("packages", WARN, f"playwright {have}, tested with {want}: checks may differ from other computers'",
                f"pip install playwright=={want} && python3 -m playwright install chromium webkit")


def check_browsers(rep):
    if importlib.util.find_spec("playwright") is None:
        rep.add("browsers", FAIL, "no Playwright, so no browsers", "pip install playwright")
        return
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            paths = {"chromium": p.chromium.executable_path, "webkit": p.webkit.executable_path}
    except Exception as e:  # noqa: BLE001 — the driver itself failed to start
        rep.add("browsers", FAIL, f"Playwright did not start: {str(e).splitlines()[0][:160]}",
                f"{sys.executable} -m playwright install chromium webkit")
        return
    for name, path in paths.items():
        if path and os.path.exists(path):
            rep.add("browsers", OK, f"{name}")
        else:
            level = FAIL if name == "chromium" else WARN
            why = "layout checks and PDF export" if name == "chromium" else "review renders"
            rep.add("browsers", level, f"{name} not installed ({why})",
                    f"{sys.executable} -m playwright install {name}")


def check_tailwind(rep):
    try:
        import deck_offline
        tw_home, tw_version = deck_offline.TW_HOME, deck_offline.TW_VERSION
    except Exception:  # noqa: BLE001
        tw_home, tw_version = None, "?"
    if not shutil.which("node"):
        rep.add("tailwind", WARN, "node not found: deck assembly stops with exit 2 "
                "(`assemble_deck.py --cdn` builds a deck that needs the network instead)",
                "install Node.js (it brings npm)")
        return
    rep.add("tailwind", OK, f"node at {shutil.which('node')}")
    cli = tw_home and os.path.join(tw_home, "node_modules", "tailwindcss", "lib", "cli.js")
    if cli and os.path.isfile(cli):
        rep.add("tailwind", OK, f"Tailwind CLI {tw_version} at {tw_home}")
    elif shutil.which("npm"):
        rep.add("tailwind", OK, f"Tailwind CLI {tw_version} not installed yet; the first "
                "assembly installs it (needs the network once)")
    else:
        rep.add("tailwind", WARN, "npm not found: the Tailwind CLI cannot be installed",
                "install npm (it ships with Node.js)")


def check_engine(rep):
    try:
        root = _paths.plugin_root(__file__)
    except RuntimeError as e:
        rep.add("engine", FAIL, str(e), f"export {_paths.ROOT_ENV}=/path/to/imprimatur")
        return None
    how = _paths.root_source(__file__)
    rep.add("engine", OK, f"root {root} (found from {'this file' if how == 'location' else '$' + _paths.ROOT_ENV})")
    env = os.environ.get(_paths.ROOT_ENV)
    if env and os.path.abspath(os.path.expanduser(env)) != root:
        rep.add("engine", WARN, f"${_paths.ROOT_ENV}={env} is not the engine running now ({root}); "
                "it is only used when a script cannot find its own root",
                f"export {_paths.ROOT_ENV}={root}")
    return root


def check_pack(rep, explicit, deck_dir):
    import ds_config
    deck = ds_config.deck_dir_from(deck_dir) if deck_dir else ds_config.guess_deck_dir([])
    if deck_dir and not deck:
        rep.add("pack", WARN, f"{deck_dir} is not inside a deck (no deck-state.json above it)")
    sources = [
        ("--design-system", explicit),
        (f"deck {deck}" if deck else "deck", ds_config.pack_from_deck_state(deck) if deck else None),
        ("$DECK_DESIGN_SYSTEM", os.environ.get("DECK_DESIGN_SYSTEM")),
        ("default", ds_config.DEFAULT_DS),
    ]
    chosen = None
    for label, cand in sources:
        if not cand:
            continue
        path = os.path.abspath(os.path.expanduser(cand))
        has = os.path.isfile(os.path.join(path, ds_config.MANIFEST_NAME))
        if has and chosen is None:
            chosen = (label, path)
        elif not has:
            fix = {"$DECK_DESIGN_SYSTEM": "point DECK_DESIGN_SYSTEM at a folder holding "
                   "design-system.json, or unset it (until 1.10 the default pack was "
                   "imprimatur-design-system/ at the repository root; it is now "
                   f"{ds_config.DEFAULT_DS})",
                   "default": "restore design-system/ inside the engine folder, or set "
                   "DECK_DESIGN_SYSTEM"}.get(label, "fix the path")
            level = FAIL if label in ("--design-system", "default") else WARN
            rep.add("pack", level, f"{label} names {path}, which holds no design-system.json", fix)
    if chosen is None:
        rep.add("pack", FAIL, "no pack resolves", "set DECK_DESIGN_SYSTEM to a pack folder")
        return None
    label, path = chosen
    try:
        ds = ds_config.load(explicit=path)
    except SystemExit as e:
        rep.add("pack", FAIL, f"{path}: {e}")
        return None
    problem = ds.check_contract()
    if problem:
        rep.add("pack", FAIL, f"{ds.name}: {problem}", "update the engine or rebuild the pack")
    rep.add("pack", OK, f"{ds.name} at {path} (from {label})")
    return path


def find_symlinks(top):
    out = []
    for dirpath, dirnames, filenames in os.walk(top):
        for d in list(dirnames):
            if d in SKIP_DIRS:
                dirnames.remove(d)
            elif os.path.islink(os.path.join(dirpath, d)):
                out.append(os.path.join(dirpath, d))
                dirnames.remove(d)   # os.walk does not follow it anyway; never descend
        out += [os.path.join(dirpath, f) for f in filenames if os.path.islink(os.path.join(dirpath, f))]
    return sorted(out)


def check_symlinks(rep, root, pack):
    tops = [("engine", root, FAIL)]
    if pack and root and not (os.path.abspath(pack) + os.sep).startswith(root + os.sep):
        tops.append(("pack", pack, WARN))
    for area, top, level in tops:
        if not top:
            continue
        links = find_symlinks(top)
        if not links:
            rep.add("symlinks", OK, f"none in the {area} folder")
        for link in links:
            target = os.readlink(link)
            rep.add("symlinks", level, f"{link} -> {target}",
                    f'rm "{link}" && cp -R "{os.path.normpath(os.path.join(os.path.dirname(link), target))}" "{link}"')


LEAN_FIRST_TURN = 40_000      # tokens: imprimatur's own share is about 6–7 K (measured 2026-12)


def session_log():
    """This session's transcript, when it can be found: $IMPRIMATUR_SESSION_LOG, else the place
    the recognised agent's adapter names (adapter.json → session_log: the variable holding the
    session id, and a glob with {id}). None when neither says."""
    p = os.environ.get("IMPRIMATUR_SESSION_LOG")
    if p:
        return p if os.path.isfile(p) else None
    try:
        import glob
        import process
        sl = (process.adapter_here() or {}).get("session_log") or {}
    except Exception:  # noqa: BLE001 — the check is advice; it never breaks doctor
        return None
    sid = os.environ.get(sl.get("id_env") or "")
    if not sid or not sl.get("glob"):
        return None
    found = glob.glob(os.path.expanduser(sl["glob"].replace("{id}", sid)))
    return found[0] if found else None


def first_turn_context(path):
    """Tokens of context the session's first answer was given (fresh + cache write + cache read)."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            u = (rec.get("message") or {}).get("usage") if rec.get("type") == "assistant" else None
            if u:
                return sum(u.get(k, 0) or 0 for k in
                           ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return None


def check_context(rep):
    """A heavy first turn: everything the session loaded before the deck (other servers, plugins,
    the skill listing) rides every turn of a deck run. Only where the session log can be found."""
    path = session_log()
    n = first_turn_context(path) if path else None
    if n is None:
        return
    if n > LEAN_FIRST_TURN:
        rep.add("context", WARN, f"this session's first turn carried {n // 1000} K tokens of context; "
                f"imprimatur's own share is about 6–7 K, and the rest is re-read on every turn of a deck run",
                "start deck sessions with `imprimatur start <folder>`; INSTALL.md § Run lean says what it leaves out, and how other agents do it")
    else:
        rep.add("context", OK, f"first turn {n // 1000} K tokens of context (lean)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur doctor", description=__doc__.split("\n\n")[0])
    ap.add_argument("--deck-dir", help="report the pack this deck resolves to")
    ap.add_argument("--design-system", help="an explicit pack, as scripts take it")
    ap.add_argument("--json", action="store_true", help="machine-readable report")
    args = ap.parse_args(argv)

    rep = Report()
    check_python(rep)
    check_packages(rep)
    check_playwright_version(rep)
    check_browsers(rep)
    check_tailwind(rep)
    root = check_engine(rep)
    pack = check_pack(rep, args.design_system, args.deck_dir) if root else None
    check_symlinks(rep, root, pack)
    check_context(rep)

    if args.json:
        print(json.dumps({"ok": not rep.failed, "rows": rep.rows}, indent=2))
    else:
        area = None
        for r in rep.rows:
            if r["area"] != area:
                area = r["area"]
                print(area)
            print(f"  {r['level']:<5} {r['msg']}")
            if r["fix"] and r["level"] != OK:
                print(f"        fix: {r['fix']}")
        n_fail = sum(r["level"] == FAIL for r in rep.rows)
        n_warn = sum(r["level"] == WARN for r in rep.rows)
        print(f"\n{'NOT READY' if n_fail else 'READY'}: {n_fail} problem(s), {n_warn} warning(s)")
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
