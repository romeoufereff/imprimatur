#!/usr/bin/env python3
"""deck_offline.py: what a deck folder needs to play with no network, shared by the folder
deck (assemble_deck.py) and the single-file export (skills/html-export/scripts/export_html.py).

A slide copied from a pack template fetches up to three things when it is opened:

  * the Tailwind Play CDN runtime                         (every template)
  * GSAP, named by the motion block choreograph.py writes (motion decks)
  * a library a template loads from cdn.jsdelivr.net/npm  (a chart library, now and then)

Each is replaced by a file inside the deck folder, in the DECK'S copy of the slide. A pack
template is never edited.

  vendor/tailwind.css     the deck's utilities, compiled once (Tailwind CLI 3.4.17, the version
                          the Play CDN serves) from the slides' own inline config
  vendor/gsap.min.js      GSAP 3.14.2 + MotionPathPlugin, the copies the single-file export ships
  vendor/<pkg>@<range>/   an npm file a slide named on jsdelivr, with the package's licence

The offline form of a slide is the CDN form with its fetches switched off, not deleted, so it
can be turned back byte for byte (to_cdn) and every tool that reads a slide's inline config
still finds it:

  <script src="https://cdn.tailwindcss.com"></script>     →  <script type="text/plain" data-cdn-src="https://cdn.tailwindcss.com"></script>
  <script>tailwind.config = {…}</script>                  →  <script type="text/plain" data-offline="tailwind-config">tailwind.config = {…}</script>
  (the runtime appends its <style> to the head)           →  <link rel="stylesheet" href="vendor/tailwind.css" data-offline="tailwind"> last in the head
  <script src="https://cdn.jsdelivr.net/npm/p@1/f.js">    →  <script src="vendor/p@1/f.js" data-cdn-src="https://cdn.jsdelivr.net/npm/p@1/f.js">
  data-gsap="https://…/gsap.min.js" (the motion block)    →  data-gsap="vendor/gsap.min.js"

The stylesheet is a build product: a class added to a slide afterwards is not in it until it is
compiled again. Its first line carries a fingerprint of what it was compiled from (every class
token in the slides' class attributes, and their inline configs), so "stale" is a cheap, exact
question with no compiler: qa.py asks it and recompiles before it renders (refresh), the
export gate asks it and blocks (gate_status). status(recompile=True) is the stronger form —
compile again and compare the bytes — for verify_offline_deck.py and --check-offline.

Anything that cannot be made local raises OfflineError BEFORE a file is written; a URL this
module has no way to fetch (an <img src="https://…">) is left alone and reported by remote_refs().
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
VENDOR = os.path.join(PLUGIN, "skills", "html-export", "vendor")   # GSAP, shipped with the plugin
TW_VERSION = "3.4.17"          # what https://cdn.tailwindcss.com redirects to
GSAP_VERSION = "3.14.2"
CACHE = os.path.expanduser("~/.cache/imprimatur")
TW_HOME = os.path.join(CACHE, f"tailwind-{TW_VERSION}")
NPM_HOME = os.path.join(CACHE, "npm")

VENDOR_DIR = "vendor"                       # inside the deck folder
STYLESHEET = VENDOR_DIR + "/tailwind.css"
GSAP_LOCAL = VENDOR_DIR + "/gsap.min.js"
GSAP_FILES = ("gsap.min.js", "MotionPathPlugin.min.js", "GSAP-LICENSE.md")

LINK = f'<link rel="stylesheet" href="{STYLESHEET}" data-offline="tailwind">\n'
LINK_RE = re.compile(r'<link rel="stylesheet" href="' + re.escape(STYLESHEET) + r'" data-offline="tailwind">\n?')
_TW_URL = r'(https://cdn\.tailwindcss\.com[^"]*)'
TW_CDN_RE = re.compile(r'<script((?:\s[^>]*?)?\s)src="' + _TW_URL + '"')
TW_OFF_RE = re.compile(r'<script((?:\s[^>]*?)?\s)type="text/plain" data-cdn-src="' + _TW_URL + '"')
CFG_ON_RE = re.compile(r"<script(>\s*tailwind\.config\s*=)")
CFG_OFF = '<script type="text/plain" data-offline="tailwind-config">'
NPM_CDN_RE = re.compile(r'(<(?:script|link)\b[^>]*?\s(?:src|href)=")'
                        r'(https://cdn\.jsdelivr\.net/npm/((?:@[\w.-]+/)?[\w.-]+)@([\w.^~-]+)/([\w./+-]+))"')
NPM_OFF_RE = re.compile(r'(<(?:script|link)\b[^>]*?\s(?:src|href)=")' + VENDOR_DIR + r'/[^"]+" data-cdn-src="'
                        r'(https://cdn\.jsdelivr\.net/npm/((?:@[\w.-]+/)?[\w.-]+)@([\w.^~-]+)/([\w./+-]+))"')
# the motion block, as choreograph.py writes it (SPEC_ID / RUNTIME_ID / BLOCK_RE there; a test
# keeps the two in step). Its JSON holds words that are Tailwind utilities (`blur`), so the
# compiler never reads it.
MOTION_SPEC_OPEN = '<script id="imprimatur-motion-spec"'
MOTION_BLOCK_RE = re.compile(
    r"[ \t]*<script id=\"imprimatur-motion-spec\"[^>]*>.*?</script>\s*"
    r"<script id=\"imprimatur-motion\"[^>]*>\s*</script>\n?", re.DOTALL | re.IGNORECASE)
GSAP_ATTR_RE = re.compile(r'(<script id="imprimatur-motion"[^>]*?\sdata-gsap=")[^"]*(")')
GSAP_SPEC_RE = re.compile(r'(<script id="imprimatur-motion-spec"[^>]*>(?:(?!</script>).)*?"gsapUrl":")[^"]*(")', re.DOTALL)
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.DOTALL | re.IGNORECASE)
# what a browser fetches when it opens the slide (a hyperlink is not a fetch)
REMOTE_RE = re.compile(
    r'''<(?:script|link|img|iframe|video|audio|source|embed|object|image|use|track)\b[^>]*?\s'''
    r'''(?:src|href|data|poster|xlink:href)=["'](https?://[^"']+)["']'''
    r'''|url\(\s*["']?(https?://[^"')\s]+)'''
    r'''|@import\s+["'](https?://[^"']+)'''
    r'''|\sdata-gsap=["'](https?://[^"']+)["']''', re.IGNORECASE)


class OfflineError(Exception):
    """The deck cannot be made offline (or the Tailwind compile failed). Nothing was written."""


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_if_changed(path, data):
    """Write str or bytes; True when the file changed. A re-run must not touch what is current."""
    binary = isinstance(data, bytes)
    if os.path.isfile(path):
        with open(path, "rb") as f:
            if f.read() == (data if binary else data.encode("utf-8")):
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"       # two QA runs may rebuild the same sheet at once
    with open(tmp, "wb") as f:
        f.write(data if binary else data.encode("utf-8"))
    os.replace(tmp, path)
    return True


# ── tailwind ─────────────────────────────────────────────────────────────────────────────────
def tailwind_cli():
    """Path of the Tailwind CLI, installed once into ~/.cache/imprimatur (needs node + npm)."""
    if not shutil.which("node"):
        raise OfflineError("node not found; the Tailwind CLI needs Node.js")
    cli = os.path.join(TW_HOME, "node_modules", "tailwindcss", "lib", "cli.js")
    if not os.path.isfile(cli):
        if not shutil.which("npm"):
            raise OfflineError("npm not found; needed once to install the Tailwind CLI")
        os.makedirs(TW_HOME, exist_ok=True)
        subprocess.run(["npm", "init", "-y", "--silent"], cwd=TW_HOME, capture_output=True)
        r = subprocess.run(["npm", "install", f"tailwindcss@{TW_VERSION}", "--silent"],
                           cwd=TW_HOME, capture_output=True, text=True)
        if r.returncode or not os.path.isfile(cli):
            raise OfflineError(f"could not install tailwindcss@{TW_VERSION}: {r.stderr[-400:]}")
    return cli


def inline_config(html):
    m = re.search(r"tailwind\.config\s*=\s*(\{.*?\n?\};?)\s*</script>", html, re.S)
    return m.group(1).rstrip(";") if m else None


def pack_config(deck_dir):
    try:
        st = json.load(open(os.path.join(deck_dir, "deck-state.json"), encoding="utf-8"))
        cfg = os.path.join(os.path.expanduser(st.get("design_system", "")), "tailwind.config.js")
        return cfg if os.path.isfile(cfg) else None
    except Exception:
        return None


def class_source(html):
    """A slide as the compiler reads it: CDN form, no motion block. The same slide gives the
    same stylesheet whether it is offline yet, and whether choreograph.py has run yet."""
    return MOTION_BLOCK_RE.sub("", to_cdn(html))


def compile_css(deck_dir, slide_paths, tmp=None, log=None):
    """One minified stylesheet for every slide in `slide_paths`. Raises OfflineError."""
    log = log or (lambda msg: None)
    own = tmp is None
    tmp = tmp or tempfile.mkdtemp(prefix="deck-offline-")
    try:
        srcdir = os.path.join(tmp, "src")
        os.makedirs(srcdir, exist_ok=True)
        htmls = [class_source(read(p)) for p in slide_paths]
        for p, h in zip(slide_paths, htmls):
            with open(os.path.join(srcdir, os.path.basename(p)), "w", encoding="utf-8") as f:
                f.write(h)
        configs = sorted({c for c in map(inline_config, htmls) if c})
        cfg_path = os.path.join(tmp, "tailwind.config.js")
        if len(configs) > 1:
            log("warning: slides carry different tailwind configs; using the first")
        if configs:
            body = f"const cfg = {configs[0]};\n"
            note = "slides' inline config"
        else:
            pc = pack_config(deck_dir)
            if not pc:
                raise OfflineError("no inline tailwind.config in the slides and no pack tailwind.config.js found")
            body = f"const cfg = require({json.dumps(pc)});\n"
            note = "pack tailwind.config.js"
        cli = tailwind_cli()
        with open(cfg_path, "w", encoding="utf-8") as f:
            f.write(body + f"cfg.content = {json.dumps([os.path.join(srcdir, '*.html')])};\nmodule.exports = cfg;\n")
        # when the pack is reachable, confirm its theme still equals what the slides ship
        pc = pack_config(deck_dir)
        if pc and configs:
            chk = os.path.join(tmp, "cmp.js")
            with open(chk, "w", encoding="utf-8") as f:
                f.write(f"const a=require({json.dumps(pc)}).theme; const cfg0={configs[0]};"
                        "const same=JSON.stringify(a)===JSON.stringify(cfg0.theme);"
                        "process.stdout.write(same?'same':'differs');")
            r = subprocess.run(["node", chk], capture_output=True, text=True)
            if r.stdout.strip() == "differs":
                log("warning: pack tailwind.config.js differs from the slides' inline config; "
                    "compiled with the inline one (what the deck actually renders with)")
        src = os.path.join(tmp, "in.css")
        out = os.path.join(tmp, "out.css")
        with open(src, "w", encoding="utf-8") as f:
            f.write("@tailwind base;\n@tailwind components;\n@tailwind utilities;\n")
        r = subprocess.run(["node", cli, "-c", cfg_path, "-i", src, "-o", out, "--minify"],
                           capture_output=True, text=True, cwd=tmp)
        if r.returncode or not os.path.isfile(out):
            raise OfflineError(f"tailwind compile failed: {(r.stderr or r.stdout)[-600:]}")
        css = read(out)
        log(f"tailwind {TW_VERSION} ({note}): {len(css) // 1024} KB css for {len(slide_paths)} slides")
        return css
    finally:
        if own:
            shutil.rmtree(tmp, ignore_errors=True)


def strip_tailwind_runtime(html):
    """The slide with no Tailwind runtime, config or stylesheet link at all (either form): the
    single-file export inlines the compiled sheet itself."""
    html = LINK_RE.sub("", html)
    html = re.sub(r'<script[^>]*\s(?:src|data-cdn-src)="https://cdn\.tailwindcss\.com[^"]*"[^>]*></script>\s*', "", html)
    html = re.sub(r'<script(?: type="text/plain" data-offline="tailwind-config")?>\s*tailwind\.config\s*=.*?</script>\s*',
                  "", html, flags=re.S)
    if "cdn.tailwindcss.com" in html or "tailwind.config" in html:
        raise OfflineError("a slide still references the Tailwind runtime after stripping it")
    return html


# ── the two forms of a slide ─────────────────────────────────────────────────────────────────
def uses_tailwind(html):
    return bool(TW_CDN_RE.search(html) or TW_OFF_RE.search(html))


def set_gsap(html, url):
    """Point an existing motion block at `url` (attribute and inline spec). The block itself,
    its place and its removal pattern are choreograph.py's and stay as they are."""
    html = GSAP_ATTR_RE.sub(lambda m: m.group(1) + url + m.group(2), html)
    return GSAP_SPEC_RE.sub(lambda m: m.group(1) + url + m.group(2), html)


def to_cdn(html, gsap_url=None):
    """The slide as the pack template wrote it. Exact inverse of to_offline()."""
    html = LINK_RE.sub("", html)
    html = TW_OFF_RE.sub(r'<script\1src="\2"', html)
    html = html.replace(CFG_OFF, "<script>")
    html = NPM_OFF_RE.sub(r'\1\2"', html)
    return set_gsap(html, gsap_url) if gsap_url else html


def to_offline(html, gsap=False, name="a slide"):
    """The slide with every fetch this module can replace pointed into the deck folder.
    Idempotent: the result of a second call equals the first."""
    html = to_cdn(html)
    m = TW_CDN_RE.search(html)
    if m:
        if "?" in m.group(2):
            raise OfflineError(f"{name} loads Tailwind plugins from the CDN ({m.group(2)}); "
                               "the offline build compiles the core only")
        if re.search(r'<style[^>]*type="text/tailwindcss"', html):
            raise OfflineError(f'{name} has a <style type="text/tailwindcss"> block, which only the CDN runtime reads')
        html = TW_CDN_RE.sub(r'<script\1type="text/plain" data-cdn-src="\2"', html)
        html = CFG_ON_RE.sub(lambda c: CFG_OFF[:-1] + c.group(1), html)
        for attrs, body in SCRIPT_RE.findall(html):
            if "tailwind." in body and 'type="text/plain"' not in attrs:
                raise OfflineError(f"{name} has a script that calls the Tailwind runtime in a form "
                                   "this build does not know (expected <script>tailwind.config = {…}</script>)")
        at = html.find(MOTION_SPEC_OPEN)
        end = html.lower().rfind("</head>")
        if end < 0:
            raise OfflineError(f"{name} has no </head>")
        at = at if 0 <= at < end else end
        html = html[:at] + LINK + html[at:]

    def vend(mm):
        if ".." in mm.group(5).split("/"):
            return mm.group(0)
        return f'{mm.group(1)}{VENDOR_DIR}/{mm.group(3)}@{mm.group(4)}/{mm.group(5)}" data-cdn-src="{mm.group(2)}"'
    html = NPM_CDN_RE.sub(vend, html)
    return set_gsap(html, GSAP_LOCAL) if gsap else html


def remote_refs(html):
    """URLs the slide would still fetch from the network when opened, in document order."""
    out = []
    for m in REMOTE_RE.finditer(html):
        u = next(g for g in m.groups() if g)
        if u not in out:
            out.append(u)
    return out


def gsap_url(deck_dir, fallback):
    """Where the motion block should load GSAP from: the deck's own copy when assemble_deck.py
    put one there, else the pack's URL."""
    if deck_dir and os.path.isfile(os.path.join(deck_dir, *GSAP_LOCAL.split("/"))):
        return GSAP_LOCAL
    return fallback


# ── npm files a slide named on jsdelivr ──────────────────────────────────────────────────────
def npm_file(pkg, rng, path):
    """(package root, file, resolved version) for cdn.jsdelivr.net/npm/<pkg>@<rng>/<path>,
    installed once into ~/.cache/imprimatur/npm (install scripts off). A range such as `5` is
    resolved at that first install and stays put on this machine."""
    home = os.path.join(NPM_HOME, f"{pkg}@{rng}".replace("/", "+"))
    root = os.path.join(home, "node_modules", *pkg.split("/"))
    f = os.path.join(root, *path.split("/"))
    if not os.path.isfile(f):
        if not shutil.which("npm"):
            raise OfflineError(f"npm not found; needed once to fetch {pkg}@{rng}")
        os.makedirs(home, exist_ok=True)
        subprocess.run(["npm", "init", "-y", "--silent"], cwd=home, capture_output=True)
        r = subprocess.run(["npm", "install", f"{pkg}@{rng}", "--silent", "--ignore-scripts", "--no-audit", "--no-fund"],
                           cwd=home, capture_output=True, text=True)
        if r.returncode or not os.path.isfile(f):
            raise OfflineError(f"could not fetch {pkg}@{rng}/{path} from npm: {(r.stderr or 'file not in the package')[-300:]}")
    try:
        version = json.load(open(os.path.join(root, "package.json"), encoding="utf-8")).get("version", rng)
    except (OSError, ValueError):
        version = rng
    return root, f, version


def _copy(src, dst):
    with open(src, "rb") as f:
        return write_if_changed(dst, f.read())


# ── the deck ─────────────────────────────────────────────────────────────────────────────────
CLASS_ATTR_RE = re.compile(r"""\bclass\s*=\s*(?:"([^"]*)"|'([^']*)')""")
FINGERPRINT_RE = re.compile(r"classes ([0-9a-f]{16})\b")


def fingerprint(htmls):
    """What the stylesheet depends on, without the compiler: every class token in a class
    attribute of these slides (motion block aside) and their inline configs."""
    tokens, configs = set(), set()
    for h in htmls:
        src = class_source(h)
        for m in CLASS_ATTR_RE.finditer(src):
            tokens.update((m.group(1) or m.group(2) or "").split())
        configs.add(inline_config(src) or "")
    blob = "\n".join(sorted(tokens)) + "\0" + "\0".join(sorted(configs))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def css_header(n, fp):
    return (f"/* imprimatur offline deck: Tailwind {TW_VERSION}, compiled by assemble_deck.py from {n} slide(s), "
            f"classes {fp}. A build product: re-run assemble_deck.py after editing a slide. */\n")


def deck_slide_files(deck_dir):
    """The deck's slides as deck-state.json lists them (the list assemble_deck.py works from)."""
    try:
        st = json.load(open(os.path.join(deck_dir, "deck-state.json"), encoding="utf-8"))
        slides = sorted(st.get("slides", []) or [], key=lambda s: s.get("n", 0))
        return [s["file"] for s in slides if s.get("file") and os.path.isfile(os.path.join(deck_dir, s["file"]))]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def make_offline(deck_dir, slide_files, gsap=False, log=None):
    """Compile, vendor, rewrite. Everything that can fail runs before the first write, so a
    deck is either converted or untouched. Returns the report assemble_deck.py prints and
    records in deck-metadata.json."""
    slides = [(f, os.path.join(deck_dir, f)) for f in slide_files]
    old = {f: read(p) for f, p in slides}
    new = {f: to_offline(old[f], gsap=gsap, name=f) for f, _ in slides}
    vend = {}
    for f, _ in slides:
        for m in NPM_OFF_RE.finditer(new[f]):
            key = (m.group(3), m.group(4), m.group(5))
            if key not in vend:
                vend[key] = npm_file(*key)
    tw = [p for f, p in slides if TW_OFF_RE.search(new[f])]
    css = compile_css(deck_dir, tw, log=log) if tw else None

    vdir = os.path.join(deck_dir, VENDOR_DIR)
    if css is not None:
        css = css_header(len(tw), fingerprint([new[f] for f, p in slides if p in tw])) + css
        write_if_changed(os.path.join(deck_dir, *STYLESHEET.split("/")), css)
    if gsap:
        for name in GSAP_FILES:
            _copy(os.path.join(VENDOR, name), os.path.join(vdir, name))
    vendored = []
    for (pkg, rng, path), (root, src, version) in sorted(vend.items()):
        dst = os.path.join(vdir, f"{pkg}@{rng}")
        _copy(src, os.path.join(dst, *path.split("/")))
        for lic in sorted(os.listdir(root)):
            if re.match(r"(LICEN[CS]E|NOTICE|COPYING)", lic, re.I) and os.path.isfile(os.path.join(root, lic)):
                _copy(os.path.join(root, lic), os.path.join(dst, lic))
        vendored.append({"package": pkg, "range": rng, "version": version, "file": f"{VENDOR_DIR}/{pkg}@{rng}/{path}"})
    changed = [f for f, p in slides if new[f] != old[f] and write_if_changed(p, new[f])]
    remote = [{"file": f, "url": u} for f, _ in slides for u in remote_refs(new[f])]
    return {"enabled": True, "complete": not remote,
            "tailwind": TW_VERSION if css is not None else None,
            "stylesheet": STYLESHEET if css is not None else None,
            "css_bytes": len(css.encode("utf-8")) if css is not None else 0,
            "tailwind_slides": len(tw), "slides_rewritten": len(changed),
            "gsap": GSAP_LOCAL if gsap else None, "vendored": vendored, "remote": remote}


def make_cdn(deck_dir, slide_files, pack_gsap=None):
    """The reverse, in place: every slide back to its CDN form, the vendored files removed."""
    changed = 0
    for f in slide_files:
        p = os.path.join(deck_dir, f)
        html = read(p)
        changed += write_if_changed(p, to_cdn(html, gsap_url=pack_gsap))
    vdir = os.path.join(deck_dir, VENDOR_DIR)
    if os.path.isdir(vdir):
        for name in ("tailwind.css",) + GSAP_FILES:
            if os.path.isfile(os.path.join(vdir, name)):
                os.remove(os.path.join(vdir, name))
        for name in os.listdir(vdir):          # vendor/<pkg>@<range>/ and vendor/@scope/
            if ("@" in name) and os.path.isdir(os.path.join(vdir, name)):
                shutil.rmtree(os.path.join(vdir, name), ignore_errors=True)
        if not os.listdir(vdir):
            os.rmdir(vdir)
    return changed


def status(deck_dir, slide_files, recompile=False):
    """What is true of the folder right now. `stylesheet` is one of: none (no slide uses
    Tailwind), missing, current, stale (the slides' classes or config changed since it was
    compiled). The fingerprint answers that without the compiler; recompile=True also compiles
    again and compares the bytes, and raises OfflineError when the compile cannot run."""
    forms = {"offline": [], "cdn": [], "plain": []}
    remote = []
    tw, tw_html = [], []
    for f in slide_files:
        p = os.path.join(deck_dir, f)
        html = read(p)
        if TW_OFF_RE.search(html) and LINK_RE.search(html):
            forms["offline"].append(f)
            tw.append(p)
            tw_html.append(html)
        elif uses_tailwind(html):
            forms["cdn"].append(f)
        else:
            forms["plain"].append(f)
        remote += [{"file": f, "url": u} for u in remote_refs(html)]
    sheet = os.path.join(deck_dir, *STYLESHEET.split("/"))
    if not tw and not forms["cdn"]:
        state = "none"
    elif not os.path.isfile(sheet):
        state = "missing"
    else:
        css = read(sheet)
        m = FINGERPRINT_RE.search(css.split("\n", 1)[0])
        fp = fingerprint(tw_html)
        state = "current" if m and m.group(1) == fp else "stale"
        if state == "current" and recompile and css != css_header(len(tw), fp) + compile_css(deck_dir, tw):
            state = "stale"
    return {"slides": forms, "stylesheet": state, "remote": remote,
            "offline": not forms["cdn"] and not remote and state in ("none", "current")}


def is_offline_deck(deck_dir):
    """assemble_deck.py made this folder offline (a CDN deck has no vendor/tailwind.css)."""
    return os.path.isfile(os.path.join(deck_dir, *STYLESHEET.split("/")))


def gate_status(deck_dir):
    """Why an export from this folder must wait, or None. Only an offline deck can be stale;
    no compiler is run."""
    if not is_offline_deck(deck_dir):
        return None
    st = status(deck_dir, deck_slide_files(deck_dir))
    if st["slides"]["cdn"]:
        return (f"{len(st['slides']['cdn'])} slide(s) were added since the deck was made offline and still load the "
                f"Tailwind CDN runtime ({', '.join(st['slides']['cdn'][:3])})")
    if st["stylesheet"] == "stale":
        return (f"{STYLESHEET} is stale: a slide's classes changed since assemble_deck.py compiled it, "
                "so the export would render a slide that is missing a rule")
    return None


def refresh(deck_dir, log=None):
    """Bring an offline deck's vendor/ back in step with its slides (QA calls this before it
    renders). A no-op for a CDN deck and for a current one. Returns a one-line note when it
    rebuilt something; raises OfflineError when it had to and could not."""
    if not is_offline_deck(deck_dir) or not gate_status(deck_dir):
        return None
    rep = make_offline(deck_dir, deck_slide_files(deck_dir),
                       gsap=os.path.isfile(os.path.join(deck_dir, *GSAP_LOCAL.split("/"))), log=log)
    return (f"offline: {STYLESHEET} recompiled, the slides changed since it was built "
            f"({rep['tailwind_slides']} slide(s), {rep['slides_rewritten']} converted)")
