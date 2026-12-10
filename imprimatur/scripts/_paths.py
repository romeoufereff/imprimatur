"""Locate the engine root without counting directories.

Every script that needs a sibling file used to count `..` hops from its own
`__file__` — `os.path.join(dirname(__file__), "..", "..", "scripts")` and
friends. That works until a file moves one level, and then it fails silently by
resolving to a plausible-but-wrong directory rather than raising. The engine
already learned this lesson once with `@font-face` paths (which is why new_slide.py
localises fonts per file); this is the same fix applied to Python imports.

The root is the directory that holds `scripts/_paths.py` — this file. Walk up
from the caller until a directory has it. Depth becomes irrelevant, so moving a
script between `scripts/` and `skills/<name>/scripts/` costs nothing, and the
root is found the same way in any agent: no install manifest is needed beside it
(until 1.10 the marker was one agent's manifest folder, so a copy installed
without that folder could not find itself). `$IMPRIMATUR_ROOT` is the fallback
for a script copied out of the tree.

The few scripts under `skills/` that walk up inline (they must find this file
before they can import it) test the same marker: `ROOT_MARKER` below.

Usage:
    from _paths import plugin_root, engine_scripts, default_pack
"""

import os

ROOT_MARKER = os.path.join("scripts", "_paths.py")
ROOT_ENV = "IMPRIMATUR_ROOT"
DEFAULT_PACK_DIR = "design-system"


def _is_root(path):
    return os.path.isfile(os.path.join(path, ROOT_MARKER))


def plugin_root(start=None):
    """Nearest ancestor directory holding `scripts/_paths.py`, else `$IMPRIMATUR_ROOT`.

    Raises rather than guessing: a wrong root resolves to a directory that
    exists but holds the wrong pack, and that surfaces later as inexplicable
    design bugs instead of an import error.
    """
    here = os.path.abspath(start or __file__)
    if os.path.isfile(here):
        here = os.path.dirname(here)
    probe = here
    while True:
        if _is_root(probe):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    env = os.environ.get(ROOT_ENV)
    if env and _is_root(env):
        return os.path.abspath(env)
    raise RuntimeError(
        f"No {ROOT_MARKER} found above {here}, and ${ROOT_ENV} "
        f"{'does not point at the engine root' if env else 'is not set'}. The engine "
        f"scripts must live inside the imprimatur folder; check where this file was "
        f"copied to, or set {ROOT_ENV} to that folder."
    )


def root_source(start=None):
    """'location' when the root was found by walking up from `start`, 'env' when only
    `$IMPRIMATUR_ROOT` found it. `imprimatur doctor` reports it."""
    root = plugin_root(start)
    here = os.path.abspath(start or __file__)
    return "location" if (here + os.sep).startswith(root + os.sep) else "env"


def engine_scripts(start=None):
    """`<engine root>/scripts` — the shared engine modules (ds_config, validate…)."""
    return os.path.join(plugin_root(start), "scripts")


def default_pack(start=None):
    """The design-system pack that ships inside the engine folder: `<root>/design-system`.

    Inside, not beside: an agent that installs only the engine folder still gets a
    pack. Until 1.10 the pack sat beside the plugin (`imprimatur-design-system/` at the
    repository root), which only an install that cloned the whole repository had.
    """
    return os.path.join(plugin_root(start), DEFAULT_PACK_DIR)
