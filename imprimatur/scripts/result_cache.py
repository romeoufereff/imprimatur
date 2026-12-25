#!/usr/bin/env python3
"""
Result cache for the slow browser checks: a result is reused only for the exact inputs that made it.

THE RULE: a cached result must never let a stale pass through. A key is a sha256 over everything
that changes a result, and when it is not certain whether something does, it is in the key:

  * the slide's own HTML, every local file it names (src / href / data-* / url(): the deck's
    vendor/tailwind.css, fonts, images, the runtime) and, for the harness, the slide's entry in
    motion/director.json (the one part of that file the harness reads);
  * the deck's shared files: everything under vendor/ and fonts/, and the runtime files directly
    in motion/ (*.js: motion.js, viewer.js); index.html for a cut (the viewer's slide list and
    transitions);
  * the engine: every non-test file of scripts/ and scripts/motion/ (the harness, qa, the checks,
    the runtime as shipped), plus the Playwright version (it pins the browser build);
  * the active pack: every file of it, by content (ds_config's resolution, the one the gates use);
  * the CLI flags that change a measurement (step, dead-max, steps, viewport, the output folder …).

Where it lives: inside the deck, <deck>/.imprimatur-cache/<name>.json (harness-slides.json,
harness-cuts.json, harness-determinism.json). Delete the folder, or pass --no-cache, to measure
everything again. A run with an error is never stored.

The gate records (gates.py) are unchanged: a whole-deck run that took some results from here still
records a pass only for the files as they are now, and a result is only here for those exact files.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from scene_files import scene_of  # noqa: E402

CACHE_DIR = ".imprimatur-cache"
VERSION = "1"            # bump when what a cached entry holds changes shape
MAX_ENTRIES = 600        # per store: the oldest entries go first

_FILE_SHA = {}           # (path, size, mtime_ns) -> sha256 (one process hashes a file once)


def sha_file(path):
    try:
        st = os.stat(path)
    except OSError:
        return "missing"
    k = (path, st.st_size, st.st_mtime_ns)
    if k not in _FILE_SHA:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
        _FILE_SHA[k] = h.hexdigest()
    return _FILE_SHA[k]


def key(*parts):
    """sha256 over the JSON of the parts (dicts sorted): the cache key."""
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def tree_hash(root, skip_dirs=(), recurse=True, suffixes=None):
    """sha256 over every file under root by relative name and content (empty when root is absent)."""
    h = hashlib.sha256()
    if not os.path.isdir(root):
        return "none"
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if recurse and x not in skip_dirs and x != "__pycache__")
        for f in sorted(files):
            if f == ".DS_Store" or f.endswith(".pyc") or (suffixes and not f.endswith(suffixes)):
                continue
            p = os.path.join(d, f)
            h.update(os.path.relpath(p, root).encode() + b"\0" + sha_file(p).encode() + b"\n")
    return h.hexdigest()


_ENGINE = {}


def engine_hash():
    """Every non-test source the checks run (scripts/*.py|js|json except test_*, scripts/motion/**)
    and the Playwright version. A change to any of them invalidates every cached result."""
    if "h" not in _ENGINE:
        h = hashlib.sha256()
        for f in sorted(os.listdir(HERE)):
            p = os.path.join(HERE, f)
            if os.path.isfile(p) and f.endswith((".py", ".js", ".json")) and not f.startswith("test_"):
                h.update(f.encode() + b"\0" + sha_file(p).encode() + b"\n")
        h.update(b"motion\0" + tree_hash(os.path.join(HERE, "motion")).encode())
        try:
            from importlib.metadata import version
            h.update(b"playwright\0" + version("playwright").encode())
        except Exception:  # noqa: BLE001 — no metadata: the key still differs from one with it
            h.update(b"playwright\0unknown")
        h.update(VERSION.encode())
        _ENGINE["h"] = h.hexdigest()
    return _ENGINE["h"]


def pack_hash(deck=None, root=None):
    """Every file of the active pack by content; root wins, else ds_config's resolution for the deck."""
    if root is None:
        try:
            import ds_config
            root = ds_config.find_root(deck_dir=deck)
        except Exception:  # noqa: BLE001
            root = None
    if not root:
        return "no-pack"
    return os.path.realpath(root) + "|" + tree_hash(root, skip_dirs=(".git", "node_modules"))


_REF_RE = re.compile(r"""(?:\s(?:src|href|data-[\w-]+)\s*=\s*["']([^"'#?]+)|url\(\s*["']?([^"')#?]+))""", re.I)


def refs(html, base_dir):
    """The local files a page names (src, href, data-*, url()), resolved against its folder; only
    the ones that exist (a URL, a bare word in a data attribute and an absent file are not files)."""
    out = set()
    for m in _REF_RE.finditer(html):
        v = (m.group(1) or m.group(2) or "").strip()
        if not v or re.match(r"^[a-z][\w+.-]*:", v, re.I) and not v.lower().startswith("file:"):
            continue
        if v.lower().startswith("file://"):
            v = v[7:]
        p = v if os.path.isabs(v) else os.path.join(base_dir, v)
        p = os.path.normpath(p)
        if os.path.isfile(p):
            out.add(p)
    return sorted(out)


def page_hash(html, base_dir):
    """The page's own text and every local file it names."""
    h = hashlib.sha256(html.encode("utf-8"))
    for p in refs(html, base_dir):
        h.update(b"\0" + os.path.relpath(p, base_dir).encode() + b"\0" + sha_file(p).encode())
    return h.hexdigest()


def slide_hash(path):
    """A slide for the harness: its HTML, the files it names, and the scene handed in for it (scene_files.py)."""
    path = os.path.abspath(path)
    base = os.path.dirname(path)
    try:
        html = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return "missing"
    return key(page_hash(html, base), scene_of(path)[0])


def deck_env(deck, with_index=False):
    """The deck's shared inputs: vendor/, fonts/, the runtime files directly in motion/ (not the
    harness's output, not the plans), and index.html for a cut."""
    parts = {
        "vendor": tree_hash(os.path.join(deck, "vendor")),
        "fonts": tree_hash(os.path.join(deck, "fonts")),
        "runtime": tree_hash(os.path.join(deck, "motion"), recurse=False, suffixes=(".js",)),
    }
    if with_index:
        parts["index"] = sha_file(os.path.join(deck, "index.html"))
    return parts


def lock(path):
    """An exclusive lock beside `path`, held until the file is closed; None where nothing can be locked."""
    try:
        import fcntl
        os.makedirs(os.path.dirname(path), exist_ok=True)
        f = open(path + ".lock", "a")
        fcntl.flock(f, fcntl.LOCK_EX)
        return f
    except (ImportError, OSError):
        return None


class Store:
    """One JSON file of {key: entry} under <deck>/.imprimatur-cache/. Disabled (never reads, never
    writes) when enabled is False or there is no deck."""

    def __init__(self, deck, name, enabled=True):
        self.enabled = bool(enabled and deck)
        self.path = os.path.join(deck, CACHE_DIR, name + ".json") if deck else None
        self.data, self.dirty = self._read() if self.enabled else {}, False
        self.new = {}                   # what this run measured: added to whatever the file holds by then

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, k):
        return self.data.get(k) if self.enabled else None

    def put(self, k, value):
        if not self.enabled:
            return
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            return                      # not storable as is: measured again next time
        self.data.pop(k, None)
        self.data[k] = self.new[k] = value            # newest last: the cap drops from the front
        self.dirty = True

    def save(self):
        if not (self.enabled and self.dirty):
            return
        d = os.path.dirname(self.path)
        try:
            os.makedirs(d, exist_ok=True)
            held = lock(self.path)
        except OSError:
            return
        try:
            # several checks of one deck run at once (a builder per slide): read again under the lock and
            # add this run's results, or the last one to finish would drop what the others measured
            self.data = {k: v for k, v in self._read().items() if k not in self.new}
            self.data.update(self.new)
            while len(self.data) > MAX_ENTRIES:
                del self.data[next(iter(self.data))]
            fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".json")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
            self.dirty, self.new = False, {}
        except OSError:
            pass
        finally:
            if held:
                held.close()
