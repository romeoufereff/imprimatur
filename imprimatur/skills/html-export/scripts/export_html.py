#!/usr/bin/env python3
"""export_html.py: one self-contained, offline .html holding a whole imprimatur deck.

    python3 export_html.py --deck-dir <deck> --output <file.html>

The output presents the deck exactly like <deck>/index.html (same viewer, transitions, motion
scenes, keys, ?static=1) but loads nothing from the network or from sibling files. A static
deck's plain viewer (no motion) is exported the same way, with the same embedded slides:

  * Tailwind: every slide's utilities are compiled ahead of time (Tailwind CLI 3.4.17, the version
    the Play CDN serves, against the slides' own inline config) into ONE stylesheet, shipped once.
    No JIT runtime. The CLI is installed once into ~/.cache/imprimatur/tailwind-3.4.17.
  * GSAP 3.14.2 (+ MotionPathPlugin when a scene travels) comes from this skill's vendor/ folder.
  * Fonts, images, motion.js: each embedded ONCE as base64 in the parent page; the parent turns
    them into blob: URLs at boot and the slide documents (iframe srcdoc) point at those.
  * viewer.js is the deck's own copy, with a single line patched: the iframe gets `srcdoc`
    instead of `src`.

The export gate (hooks/export_gate.py: open review comments, fact record, copy lint) runs first.
There is deliberately no --no-gate, like the PDF and PPTX exports.
"""
import argparse
import base64
import glob
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
PLUGIN = os.path.dirname(os.path.dirname(SKILL))
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
import deck_offline  # noqa: E402  (the Tailwind compile and the vendored GSAP are shared with assemble_deck.py)
from deck_offline import TW_VERSION, VENDOR, inline_config, pack_config  # noqa: E402,F401

# fonts/…, assets/…, and an npm file assemble_deck.py vendored into the deck (vendor/<pkg>@<range>/…)
ASSET_RE = re.compile(r"""(?<![\w/.-])((?:fonts|assets|vendor/(?:@[\w.-]+/)?[\w.-]+@[\w.^~-]+)/[^'"\s)<>(,;]+\.[A-Za-z0-9]+)""")
MIME = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf",
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
        ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif",
        ".js": "text/javascript", ".css": "text/css"}


def die(msg, code=1):
    print(f"export_html: {msg}", file=sys.stderr)
    sys.exit(code)


# ── gate ─────────────────────────────────────────────────────────────────────────────────────
def run_gate(deck_dir):
    """The same door the PDF/PPTX exports go through (scripts/gates.py), failing closed."""
    import gates
    gates.require_export(deck_dir, "export_html")


# ── tailwind ─────────────────────────────────────────────────────────────────────────────────
def compile_css(deck_dir, slide_paths, tmp):
    """One stylesheet for the deck: scripts/deck_offline.py, the compile a folder deck uses."""
    try:
        return deck_offline.compile_css(deck_dir, slide_paths, tmp,
                                        log=lambda m: print(f"export_html: {m}", file=sys.stderr if m.startswith("warning") else sys.stdout))
    except deck_offline.OfflineError as e:
        die(str(e))


# ── slides ───────────────────────────────────────────────────────────────────────────────────
def strip_tailwind_runtime(html):
    """Works on a CDN slide and on one assemble_deck.py already made offline."""
    try:
        return deck_offline.strip_tailwind_runtime(html)
    except deck_offline.OfflineError as e:
        die(str(e))


def prepare_slide(html, assets, deck_dir, name):
    html = strip_tailwind_runtime(html)
    # an npm file the deck already carries (vendor/<pkg>@<range>/…) is embedded like any asset;
    # the note of where it came from would only read as an external URL
    html = re.sub(r'(\s(?:src|href)="vendor/[^"]+") data-cdn-src="[^"]*"', r"\1", html)

    def sub(m):
        rel = m.group(1)
        path = os.path.join(deck_dir, rel)
        if not os.path.isfile(path):
            print(f"export_html: warning: {name} references missing file {rel}", file=sys.stderr)
            return m.group(0)
        if rel not in assets:
            assets[rel] = path
        return f"@@ASSET:{rel}@@"
    html = ASSET_RE.sub(sub, html)
    # the motion runtime and GSAP are shared blobs, never CDN / sibling-file fetches
    html = re.sub(r'(<script id="imprimatur-motion")[^>]*>\s*</script>',
                  r'<script src="@@LIB:gsap@@"></script>@@MP@@\1 src="@@LIB:motion@@" data-gsap="@@LIB:gsap@@"></script>',
                  html, count=1) if 'id="imprimatur-motion"' in html and "imprimatur-motion-spec" in html else html
    html = re.sub(r"https://cdn\.jsdelivr\.net/npm/gsap@[\w.]+/dist/gsap(?:\.min)?\.js", "@@LIB:gsap@@", html)
    left = [u for u in sorted(set(re.findall(r"https?://[^\"'\s)<>]+", html))) if "w3.org" not in u]
    if left:
        print(f"export_html: warning: {name} still mentions external URLs: {left[:3]}", file=sys.stderr)
    return html


def has_travel(html):
    return re.search(r'"effect"\s*:\s*"travel"', html) is not None


def b64(path_or_bytes):
    data = path_or_bytes if isinstance(path_or_bytes, bytes) else open(path_or_bytes, "rb").read()
    return base64.b64encode(data).decode("ascii")


def js_json(obj):
    """JSON safe inside a <script> element."""
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\u0021--")


RUNTIME = r"""
(function () {
  var data = JSON.parse(document.getElementById("deck-data").textContent);
  var blobs = {};
  function blob(b64, type) {
    var bin = atob(b64), n = bin.length, u = new Uint8Array(n);
    for (var i = 0; i < n; i++) u[i] = bin.charCodeAt(i);
    return URL.createObjectURL(new Blob([u], { type: type }));
  }
  Object.keys(data.assets).forEach(function (k) { blobs["ASSET:" + k] = blob(data.assets[k].b64, data.assets[k].type); });
  Object.keys(data.libs).forEach(function (k) { blobs["LIB:" + k] = blob(data.libs[k], "text/javascript"); });
  var css = data.css;
  window.__slideDoc = function (file, isStatic, steps, step) {
    var h = data.slides[file];
    h = h.replace(/@@MP@@/g, blobs["LIB:mp"] ? '<script src="' + blobs["LIB:mp"] + '"></' + 'script>' : "");
    h = h.replace(/@@(ASSET|LIB):((?:[^@]|@(?!@))+)@@/g, function (m, a, k) { return blobs[a + ":" + k] || m; });
    h = h.replace("</head>", function () { return "<style id=\"tw-compiled\">" + css + "</style></head>"; });
    if (step > 0) h = h.replace(/<head>/i, function (m) { return m + "<script>window.__IMPRIMATUR_STEP=" + (step | 0) + ";</" + "script>"; });   // the presenter view: a step frozen at rest (?step=k)
    else if (isStatic) h = h.replace(/<head>/i, function (m) { return m + "<script>window.__IMPRIMATUR_STATIC=true;</" + "script>"; });
    else if (steps) h = h.replace(/<head>/i, function (m) { return m + "<script>window.__IMPRIMATUR_STEPS=true;</" + "script>"; });   // the viewer's presenter-steps toggle (a srcdoc has no ?steps=1)
    return h;
  };
})();
"""


def build(deck_dir, output):
    deck_dir = os.path.abspath(deck_dir)
    index = os.path.join(deck_dir, "index.html")
    if not os.path.isfile(index):
        die(f"{index} not found; run assemble_deck.py first")
    idx = open(index, encoding="utf-8").read()
    m = re.search(r"window\.__DECK\s*=\s*(\{.*?\});\s*</script>", idx, re.S)
    if not m:
        plain = plain_slides(idx)
        if plain is None:
            die("index.html is neither the motion viewer (window.__DECK) nor the plain viewer "
                "(const slides = [...]); run assemble_deck.py again")
        return build_plain(deck_dir, idx, plain, output)
    deck = json.loads(m.group(1))
    slide_files = deck["slides"]
    slide_paths = [os.path.join(deck_dir, f) for f in slide_files]
    for p in slide_paths:
        if not os.path.isfile(p):
            die(f"slide missing: {p}")
    viewer_path = os.path.join(deck_dir, "motion", "viewer.js")
    if not os.path.isfile(viewer_path):
        viewer_path = os.path.join(PLUGIN, "scripts", "motion", "viewer.js")
    viewer = open(viewer_path, encoding="utf-8").read()
    patched, n = re.subn(r"f\.src\s*=\s*slideUrl\(n\);", "f.srcdoc = window.__slideDoc(slides[n], staticMode, typeof stepping !== \"undefined\" && stepping);", viewer)
    if n != 1:
        die("viewer.js has no `f.src = slideUrl(n);` line to patch (viewer changed; update export_html.py)")
    if "</script" in patched:
        patched = patched.replace("</script", "<\\/script")
    motion_path = os.path.join(deck_dir, "motion", "motion.js")
    if not os.path.isfile(motion_path):
        motion_path = os.path.join(PLUGIN, "scripts", "motion", "motion.js")

    tmp = tempfile.mkdtemp(prefix="html-export-")
    try:
        css = compile_css(deck_dir, slide_paths, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    assets = {}
    slides = {}
    travel = False
    for f, p in zip(slide_files, slide_paths):
        raw = open(p, encoding="utf-8").read()
        travel = travel or has_travel(raw)
        slides[f] = prepare_slide(raw, assets, deck_dir, f)
    libs = {"gsap": b64(os.path.join(VENDOR, "gsap.min.js")), "motion": b64(motion_path)}
    if travel:
        libs["mp"] = b64(os.path.join(VENDOR, "MotionPathPlugin.min.js"))
    data = {"slides": slides, "css": css, "libs": libs,
            "assets": {rel: {"b64": b64(path), "type": MIME.get(os.path.splitext(path)[1].lower())
                             or mimetypes.guess_type(path)[0] or "application/octet-stream"}
                       for rel, path in sorted(assets.items())}}

    # the viewer page: the deck's own index.html, with the external script replaced
    page = idx
    tag = '<script src="motion/viewer.js"></script>'
    if tag not in page:
        die("index.html has no motion/viewer.js script tag")
    page = page.replace(tag, "<script>" + RUNTIME + "</script>\n  <script>" + patched + "</script>")
    page = page.replace("</body>", "")  # re-added below, after the data block
    data_block = '<script id="deck-data" type="application/json">' + js_json(data) + "</script>\n"
    # the data must exist before the runtime scripts run
    page = page.replace("<script>\n    window.__DECK", data_block + "  <script>\n    window.__DECK", 1)
    if "deck-data" not in page.split("window.__DECK")[0]:
        die("could not place the data block before the runtime")
    page += "</body>\n</html>\n"
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    with open(output, "w", encoding="utf-8") as fh:
        fh.write(page)
    return len(page.encode("utf-8")), len(slide_files), len(assets)


# ── a static deck: the plain viewer ──────────────────────────────────────────────────────────
# A deck without motion (the deck said no at intake, or its pack declares no `motion` block) gets
# assemble_deck.py's plain viewer: one iframe, Prev / Next, arrow keys. Until 2026-12-14 the export
# stopped at "window.__DECK not found", so no deck on such a pack had a single-file export. The
# plain viewer is exported as it is, with two lines patched: the iframe takes `srcdoc` from the
# embedded slides instead of `src`, and `?static=1` reaches the slides as in the motion viewer.
PLAIN_LIST_RE = re.compile(r"const slides = \[(.*?)\];", re.S)
PLAIN_GO = "frame.src = slides[i];"
PLAIN_FRAME_RE = re.compile(r'<iframe id="frame" src="[^"]*"></iframe>')


def plain_slides(idx):
    """The slide list of assemble_deck.py's plain viewer, or None when idx is not that viewer."""
    m = PLAIN_LIST_RE.search(idx)
    if not m or PLAIN_GO not in idx or not PLAIN_FRAME_RE.search(idx):
        return None
    return re.findall(r"'([^']+)'", m.group(1))


def build_plain(deck_dir, idx, slide_files, output):
    slide_paths = [os.path.join(deck_dir, f) for f in slide_files]
    for p in slide_paths:
        if not os.path.isfile(p):
            die(f"slide missing: {p}")
    tmp = tempfile.mkdtemp(prefix="html-export-")
    try:
        css = compile_css(deck_dir, slide_paths, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    assets, slides, travel, motion = {}, {}, False, False
    for f, p in zip(slide_files, slide_paths):
        raw = open(p, encoding="utf-8").read()
        travel = travel or has_travel(raw)
        motion = motion or ('id="imprimatur-motion"' in raw and "imprimatur-motion-spec" in raw)
        slides[f] = prepare_slide(raw, assets, deck_dir, f)
    libs = {}
    if motion:      # a slide that still carries a motion block plays it, as it does from the folder
        motion_path = os.path.join(deck_dir, "motion", "motion.js")
        if not os.path.isfile(motion_path):
            motion_path = os.path.join(PLUGIN, "scripts", "motion", "motion.js")
        libs = {"gsap": b64(os.path.join(VENDOR, "gsap.min.js")), "motion": b64(motion_path)}
        if travel:
            libs["mp"] = b64(os.path.join(VENDOR, "MotionPathPlugin.min.js"))
    data = {"slides": slides, "css": css, "libs": libs,
            "assets": {rel: {"b64": b64(path), "type": MIME.get(os.path.splitext(path)[1].lower())
                             or mimetypes.guess_type(path)[0] or "application/octet-stream"}
                       for rel, path in sorted(assets.items())}}
    page = PLAIN_FRAME_RE.sub('<iframe id="frame" title="slide"></iframe>', idx, count=1)
    page = page.replace(PLAIN_GO, "frame.srcdoc = window.__slideDoc(slides[i], STATIC, false);", 1)
    head = '<script id="deck-data" type="application/json">' + js_json(data) + "</script>\n  <script>" + RUNTIME + \
        "</script>\n  <script>const STATIC = /[?&]static=1\\b/.test(location.search);</script>\n  "
    m = re.search(r"<script>\s*const slides = \[", page)
    if not m:
        die("could not place the data block before the plain viewer's script")
    page = page[:m.start()] + head + page[m.start():]
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    with open(output, "w", encoding="utf-8") as fh:
        fh.write(page)
    return len(page.encode("utf-8")), len(slide_files), len(assets)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    run_gate(os.path.abspath(a.deck_dir))
    size, n, na = build(a.deck_dir, a.output)
    print(f"export_html: {a.output}  {size / 1024:.0f} KB  ({n} slides, {na} shared assets, offline)")


if __name__ == "__main__":
    main()
