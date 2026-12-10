#!/usr/bin/env python3
"""
Write every agent adapter from pipeline.json.

    python3 scripts/build_adapters.py            write the generated files
    python3 scripts/build_adapters.py --check    exit 1 when a generated file differs from what
                                                 pipeline.json, the role briefs and the adapter
                                                 would write now (validate_all runs this)

An adapter is a folder `adapters/<name>/` with an `adapter.json`. One that names a `builder`
(a Python file beside it with `build(root, pipeline, adapter, read) -> (files, missing_notes)`)
generates files into the plugin, committed like any source and never edited by hand. This
script knows no agent: the agent's formats live in its adapter folder.

Also checked here, for every adapter: each role's brief exists, every ability a role names is
one pipeline.json defines, and every `<!-- adapter-note: KEY -->` in a brief has a note in each
adapter that builds role files (an adapter with no note for a key drops the line on purpose
only when it lists the key under `"omit_notes"`).
"""
import argparse
import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402

ROOT = _paths.plugin_root(__file__)


def load_pipeline(root=ROOT):
    with open(os.path.join(root, "pipeline.json"), encoding="utf-8") as f:
        return json.load(f)


def adapters(root=ROOT):
    out = []
    for p in sorted(glob.glob(os.path.join(root, "adapters", "*", "adapter.json"))):
        with open(p, encoding="utf-8") as f:
            out.append((os.path.basename(os.path.dirname(p)), os.path.dirname(p), json.load(f)))
    return out


def _builder(folder, adapter):
    path = os.path.join(folder, adapter["builder"])
    spec = importlib.util.spec_from_file_location(f"adapter_{os.path.basename(folder)}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def problems_in(root, pipeline):
    out = []
    abil = set(pipeline.get("abilities", {}))
    for name, role in pipeline["roles"].items():
        if not os.path.isfile(os.path.join(root, role["brief"])):
            out.append(f"role {name}: brief {role['brief']} is missing")
        for a in role.get("abilities", []):
            if a not in abil:
                out.append(f"role {name}: ability {a!r} is not defined in pipeline.json → abilities")
    for name in pipeline.get("skills", []):
        if not os.path.isfile(os.path.join(root, "skills", name, "SKILL.md")):
            out.append(f"skill {name}: skills/{name}/SKILL.md is missing")
    on_disk = sorted(os.path.basename(os.path.dirname(p))
                     for p in glob.glob(os.path.join(root, "skills", "*", "SKILL.md")))
    for extra in sorted(set(on_disk) - set(pipeline.get("skills", []))):
        out.append(f"skill {extra} is on disk but not listed in pipeline.json → skills")
    for h in pipeline.get("hooks", []):
        if not os.path.isfile(os.path.join(root, h["script"])):
            out.append(f"hook {h['script']} is missing")
    return out


def generate(root=ROOT):
    """{adapter: (files, missing_note_keys)} for every adapter that builds files."""
    pipeline = load_pipeline(root)

    def read(rel):
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""        # problems_in() reports the missing file

    out = {}
    for name, folder, adapter in adapters(root):
        if not adapter.get("builder"):
            continue
        files, missing = _builder(folder, adapter).build(root, pipeline, adapter, read)
        missing = [k for k in missing if k not in adapter.get("omit_notes", [])]
        out[name] = (files, missing)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a generated file differs")
    ap.add_argument("--root", default=ROOT)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    problems = problems_in(root, load_pipeline(root))
    drift = []
    for name, (files, missing) in generate(root).items():
        problems += [f"adapter {name}: no note for adapter-note {k!r} (add it, or list it in omit_notes)"
                     for k in missing]
        for rel, content in sorted(files.items()):
            path = os.path.join(root, rel)
            try:
                with open(path, encoding="utf-8") as f:
                    have = f.read()
            except OSError:
                have = None
            if have == content:
                continue
            if a.check:
                drift.append(f"{rel} ({name}) {'is missing' if have is None else 'differs from what pipeline.json writes'}")
            else:
                os.makedirs(os.path.dirname(path) or root, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
                print(f"wrote {rel} ({name})")
    for p in problems + drift:
        print(f"FAIL  {p}")
    if drift:
        print("run: python3 scripts/build_adapters.py   (then commit the generated files)")
    if not problems and not drift:
        print("adapters in sync with pipeline.json" if a.check else "adapters written")
    return 1 if problems or drift else 0


if __name__ == "__main__":
    sys.exit(main())
