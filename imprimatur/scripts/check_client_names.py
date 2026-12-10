#!/usr/bin/env python3
"""Check that no client name sits in text the public snapshot would ship.

The engine is published to a public repository as a snapshot of the private main with
the client packs stripped (publish/publish_public.sh). Stripping folders is mechanical;
what leaked anyway, by the 1.7.1 publish, were the names themselves: 35 mentions in
comments, docstrings, test fixtures and the changelog, each recording which client deck a
bug was found on. Every one had to be rewritten by hand in the snapshot. This check is
why that will not happen again: a client name in published text fails validate_all, so
the sentence is written as "a client deck" at the time it is written.

Which names are client names comes from publish/manifest.json: every pack under packs/
that the manifest does not ship contributes its folder name, its design-system.json `id`
and the first word of its `name`; `names.forbid` adds any other; `names.allow` removes
names that are fine to publish (the house pack's). A checkout without the manifest — a
public clone — has nothing to check and passes.

Scope: the files the snapshot would contain — git-tracked files minus the excluded
packs, the local house pack and publish/ — or, with --root, every file under a staged
tree. Whole words, case-insensitive, so `packs/<client>` in a path matches too.

Usage:  scripts/check_client_names.py [--manifest FILE] [--root DIR] [--verbose]
Exit 0 when clean, 1 otherwise.
"""

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
REPO = os.path.dirname(PLUGIN)

BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf",
              ".otf", ".pdf", ".pptx", ".potx", ".zip", ".pyc"}
# Words that a pack's display name carries without naming anyone.
GENERIC = {"design", "system", "deck", "slide", "slides", "pack", "the", "a", "an"}


def load_manifest(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def excluded_dirs(manifest, repo):
    """Top-level-relative directories the snapshot drops."""
    ship = manifest.get("ship", {})
    shipped_ds = ship.get("design_system", "")
    shipped_packs = set(ship.get("packs", []))
    out = ["imprimatur/design-system"]           # the local house pack is always swapped out
    packs_dir = os.path.join(repo, "packs")
    if os.path.isdir(packs_dir):
        for name in sorted(os.listdir(packs_dir)):
            rel = f"packs/{name}"
            if not os.path.isdir(os.path.join(packs_dir, name)):
                continue
            if name in shipped_packs or rel == shipped_ds:
                continue
            out.append(rel)
    for extra in manifest.get("exclude_extra", []):
        out.append(extra.rstrip("/"))
    return out


def forbidden_names(manifest, repo):
    names = set(manifest.get("names", {}).get("forbid", []))
    for rel in excluded_dirs(manifest, repo):
        if not rel.startswith("packs/"):
            continue
        names.add(os.path.basename(rel))
        ds = os.path.join(repo, rel, "design-system.json")
        if os.path.isfile(ds):
            try:
                d = json.load(open(ds, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d.get("id"):
                names.add(str(d["id"]))
            first = str(d.get("name", "")).split()[:1]
            if first and first[0].lower() not in GENERIC:
                names.add(first[0])
    allow = {a.lower() for a in manifest.get("names", {}).get("allow", [])}
    return sorted({n for n in names if n and n.lower() not in allow},
                  key=str.lower)


def tracked_files(repo):
    """Tracked plus untracked-but-not-ignored files: the same set publish_public.sh stages
    (`git ls-files -co --exclude-standard`), so a new file is checked before its first commit."""
    out = subprocess.run(["git", "-C", repo, "ls-files", "-co", "--exclude-standard", "-z"],
                         capture_output=True, check=True).stdout
    return [p.decode("utf-8", "surrogateescape") for p in out.split(b"\0") if p]


def walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for f in filenames:
            yield os.path.relpath(os.path.join(dirpath, f), root)


def in_scope(rel, excluded):
    return not any(rel == ex or rel.startswith(ex + "/") for ex in excluded)


def scan(base, files, names, verbose=False):
    pattern = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(re.escape(n) for n in names) +
                         r")(?![A-Za-z0-9])", re.IGNORECASE)
    hits = []
    for rel in files:
        for m in pattern.finditer(rel):            # the path itself names the client
            hits.append((rel, 0, m.group(1), "(file name)"))
        if os.path.splitext(rel)[1].lower() in BINARY_EXT:
            continue
        path = os.path.join(base, rel)
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        if b"\0" in raw[:4096]:
            continue
        text = raw.decode("utf-8", "replace")
        for n, line in enumerate(text.split("\n"), 1):
            for m in pattern.finditer(line):
                hits.append((rel, n, m.group(1), line.strip()))
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--manifest", default=os.path.join(REPO, "publish", "manifest.json"))
    ap.add_argument("--root", help="scan every file under this staged tree instead of the "
                                   "repo's tracked files")
    ap.add_argument("--verbose", action="store_true", help="print the line of each hit")
    a = ap.parse_args()

    if not os.path.isfile(a.manifest):
        print("no publish manifest — nothing to check (public checkout)")
        return 0
    manifest = load_manifest(a.manifest)
    names = forbidden_names(manifest, REPO)
    if not names:
        print("manifest forbids no names — nothing to check")
        return 0

    if a.root:
        base = os.path.abspath(a.root)
        files = sorted(walk_files(base))
        where = f"staged tree {base}"
    else:
        base = REPO
        excluded = excluded_dirs(manifest, REPO)
        # A file the snapshot lays over (README.md ← publish/public/README.md) ships as its
        # source, so the source is what gets checked and the private original is skipped —
        # the private README may name the client packs it holds; the public one may not.
        overlay = manifest.get("public_files", {})
        files = [f for f in tracked_files(REPO) if in_scope(f, excluded) and f not in overlay]
        files += [src for src in overlay.values() if os.path.isfile(os.path.join(REPO, src))]
        where = f"{len(files)} tracked file(s) outside {', '.join(excluded)}"

    hits = scan(base, files, names)
    if hits:
        for rel, n, name, line in hits:
            print(f"{rel}:{n}: {name}" + (f"   {line[:110]}" if a.verbose else ""))
        print(f"\n{len(hits)} client-name mention(s) in published text — rewrite each as "
              f"'a client deck' / 'a client pack' (names checked: {', '.join(names)})")
        return 1
    print(f"no client names in {where} (checked: {', '.join(names)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
