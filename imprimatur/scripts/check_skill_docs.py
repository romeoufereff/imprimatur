#!/usr/bin/env python3
"""The skill and agent documents against the plugin they describe.

The scripts, hooks and agents have tests; the prose that tells an agent how to use them had
none, and it drifted: a table that listed five of seven agents, "the four agents are
registered", a path with a stray leading dot, a pointer to a SKILL.md that never existed, one
pack's type floors written into a pack-agnostic skill. This lint reads
`skills/*/SKILL.md`, `agents/*.md`, `roles/*.md`, `adapters/*/*.md` and `skills/*/references/*.md` and FAILs, with file and
line, on:

  dangling-path   a backticked path naming a plugin file (.py .md .json .js .sh .html) that
                  does not resolve inside the plugin. A path rooted at {PLUGIN}/, $PLUGIN/ or
                  ${CLAUDE_PLUGIN_ROOT}/ must exist exactly there (in fenced code too); any other
                  path must match the tail of some plugin file. Not plugin files, so never
                  checked: paths rooted at {DECK}/$DECK/{PACK}/$PACK (or the `D/` and `Input/`
                  deck shorthands), placeholders (<…>, NN, globs, …), absolute and home paths,
                  URLs, a deck's NN-slug.html slide files, and the names in the explicit
                  allowlists below (deck artefacts, pack files, forge outputs, the user's own
                  files). A new deck-side name goes into those lists, with its group's comment,
                  rather than into a looser heuristic.
  malformed-root  `.{PLUGIN}`, `../{PLUGIN}`, `./$PLUGIN`, `{{PLUGIN}}`, `{PLUGIN}//`,
                  `{PLUGIN}/imprimatur/` (the plugin root already is imprimatur/), and the old
                  layout's roots: `design-system/…`, "design-system SKILL.md",
                  "design-system references/…". The pack is {PACK}; the plugin is {PLUGIN}.
  stale-count     a number (digits or a word) stated as the total of the plugin's agents, hooks,
                  recipes or export formats that disagrees with the filesystem: agents/*.md, the
                  distinct hook scripts hooks/hooks.json runs, the keys of the svg-reconstruct
                  recipe registry, the skills/*-export skills. Only a total claim counts: the
                  number must directly precede the noun (at most one qualifier: §N, export,
                  registered, bundled, shipped, plugin, subagent, SVG, diagram), must follow a
                  determiner (the, all, these, its, our) or open a sentence, clause or
                  parenthesis, and must not be narrowed by what follows (that, which, in, per,
                  for, …). "Spawn three read-only agents", "the two agents that read renders"
                  and "one of the agents" pass.
  literal-value   a brand value stated as a rule in a pack-agnostic document: a weight triple
                  (300/400/700) or a pixel floor (≥20px, >= 20 px, 14px floor, floor of 14px,
                  minimum 14px, at least 14px). Values come from the active pack
                  (`pack_brief.py`, `ds_config.py`). Fenced code is scanned too: a sample
                  command's message is copied verbatim.
  tmp-path        a fixed `/tmp/…` (or `/private/tmp/…`) path, in prose or fenced code. Agents
                  run in parallel — brand-audit and design-crit render the same slide numbers at
                  once — and two decks can be in flight on one machine, so a shared path is
                  overwritten under another agent's feet. Renders go to `{DECK}/scratch/<agent>/`
                  (`references/deck-assembly.md`); a throwaway folder outside a deck comes from
                  `mktemp -d`.

  direct-call     (the orchestrator's documents only: skills/imprimatur/SKILL.md and its
                  references/phase-*.md) a script of the plugin (scripts/*.py,
                  skills/*/scripts/*.py) named as a call instead of an `imprimatur …` command: a
                  path to it under the plugin root, `python3 … name.py`, `name.py --flag` anywhere,
                  or `name.py <argument>` in code. A script named as a noun ("the whole-deck qa.py")
                  passes. The orchestrator learns commands from `imprimatur --help` and `next`,
                  not from script flags; a justified exception goes into CALL_WAIVERS below, with
                  its reason, and is listed in the output.

Waiver (literal-value only). A genuine example of one pack's value, or an engine constant
that no pack sets, may stay literal when its line carries

    <!-- skill-docs: literal-ok — <reason> -->

The reason is required. A marker without one, or on a line with nothing to waive, is itself a
FAIL, so a waiver cannot outlive its line. Waived lines are listed in the output.

Usage:
    check_skill_docs.py                 # the lint (validate_all.sh stage)
    check_skill_docs.py --json          # machine-readable
    check_skill_docs.py --root DIR      # lint another plugin tree (e.g. an older commit's)
Exit 0 when clean, 1 on any FAIL.
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)

EXTS = ("py", "md", "json", "js", "sh", "html")

# ── what is not a plugin file ─────────────────────────────────────────────────────────────
# Each name below is a file the docs mention that lives OUTSIDE the plugin. Grouped by owner;
# add a name to its group, never a pattern.

# Files a deck folder holds, written by the pipeline's scripts or agents, or by the reviewer.
DECK_ARTIFACTS = {
    "deck-state.json", "deck-brief.md", "design-decisions.md", "narrative-outline.md",
    "source-notes.md", "source-tables.md", "deck-metadata.json", "deck-overrides.html",
    "index.html",                      # assemble_deck.py's viewer
    "slide-review.html",               # deck-review's harness
    "annotations.json", "annotations.md", "edits.json",   # the harness's export
    "waivers.json", "fact-record.json", "deck.fact-record.json",
    ".qa-cache.json",                  # qa.py's per-deck cache
    ".imprimatur-record.json",         # gates.py: the engine's record of checks and the pack's fingerprint
    "findings.md", "report.md",        # blind/rN/ (blind-crit); forge/fidelity/ (fidelity_diff.py)
    "disputes.md",                     # blind/rN/: the orchestrator's evidence against a blind finding
    "director.json", "motion.json", "labels.json",    # motion/ (scene_files.py, choreograph.py)
    "motion-thesis.md",                # deck-narrative on a motion deck (the deck's one motion idea)
    "contract.json", "cast.md", "approved-story.md",   # the fast flow: its one plan, and the skeleton as approved
    "scene.json",                      # a slide-builder's scene on its way to `imprimatur scene --submit`
    "art-direction.md",                # art-director at 4art (the visual system, a concept per slide)
}
# Files of a design-system pack ({PACK}/…), which the plugin reads but does not ship.
PACK_FILES = {
    "design-system.json", "tailwind.config.js", "slide-base.html", "off-brand-fixture.html",
    "PROVENANCE.md", "known-issues.md", "gallery.html",
}
# Working files the forge scripts write next to the brand source.
FORGE_OUTPUTS = {"evidence.json", "decisions.json", "pairs.json"}
# The user's own files, named as examples.
USER_FILES = {
    "MOC.md",                          # the user's deck index (phase-10-export.md)
    "skin.py",                         # a restyle script a foreign-deck session writes itself
    "configs/deck-slide8-data-products.json",  # a reconstruction's own config; configs/ ships only example_*.json
}
NOT_PLUGIN = DECK_ARTIFACTS | PACK_FILES | FORGE_OUTPUTS | USER_FILES

PLUGIN_ROOT_RE = re.compile(r"^(?:\{PLUGIN\}|\$PLUGIN|\$\{PLUGIN\}|\$\{CLAUDE_PLUGIN_ROOT\})/")
SIDE_ROOT_RE = re.compile(r"^(?:\{DECK\}|\$DECK|\$\{DECK\}|\{PACK\}|\$PACK|\$\{PACK\}|D|Input)/")
PLACEHOLDER_RE = re.compile(r"[<>*?\[\]…]|\.\.\.|\bNN\b|\{(?!PLUGIN\}|DECK\}|PACK\}|CLAUDE_PLUGIN_ROOT\})")
SLIDE_FILE_RE = re.compile(r"^\d{2}[a-z]?-[\w-]+\.html$")
TOKEN_RE = re.compile(r"(?<![\w./{}$~-])[\w{}$<>*?~…./\[\]-]*[\w}>*\]…]\.(?:" + "|".join(EXTS) + r")(?![\w-])")
SPAN_RE = re.compile(r"`([^`\n]+)`")

MALFORMED = [
    (re.compile(r"(?<![\w.}])\.{1,2}/?(?:\{PLUGIN\}|\$\{?PLUGIN\b)"), "a dot before the plugin root"),
    (re.compile(r"\{\{PLUGIN\}\}|\{PLUGIN\}\{PLUGIN\}"), "a doubled plugin root"),
    (re.compile(r"(?:\{PLUGIN\}|\$PLUGIN)//"), "a doubled slash after the plugin root"),
    (re.compile(r"(?:\{PLUGIN\}|\$PLUGIN|CLAUDE_PLUGIN_ROOT\})/imprimatur/"),
     "the plugin root already is imprimatur/"),
    (re.compile(r"(?<![\w-])design-system(?:/|\s+SKILL\.md|\s+references/)"),
     "the old layout's design-system root: the pack is {PACK}, plugin docs are under {PLUGIN}"),
]

WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUM = r"(\d+|" + "|".join(WORDS) + r")"
QUALIFIER = r"(?:§\s?\d+[a-z]?|export|registered|bundled|shipped|plugin|subagent|svg|diagram)"
COUNT_RE = re.compile(r"(?<![\w.-])" + NUM + r"\s+(?:" + QUALIFIER + r"\s+)?(agents|hooks|recipes|formats)\b",
                      re.IGNORECASE)
DETERMINER_RE = re.compile(r"(?:\b(?:the|all|these|its|our)|^|[.(:;|*—–]|\*\*)\s*$", re.IGNORECASE)
NARROWING_RE = re.compile(r"^\s*(?:that|which|who|whose|in|at|for|per|of|on|from|spawned|running|named|"
                          r"listed|above|below|here|reading|read|with|besides|beside|plus|out)\b", re.IGNORECASE)

LITERALS = [
    (re.compile(r"(?<![\d/])[1-9]00\s*/\s*[1-9]00\s*/\s*[1-9]00(?![\d/])"), "a weight triple"),
    (re.compile(r"(?:≥|>=|⩾)\s*\d+(?:\.\d+)?\s*px\b"), "a pixel floor"),
    (re.compile(r"\b\d+(?:\.\d+)?\s*px\s+(?:floor|minimum)\b", re.IGNORECASE), "a pixel floor"),
    (re.compile(r"\b(?:floor|minimum)\s+(?:of\s+)?\d+(?:\.\d+)?\s*px\b", re.IGNORECASE), "a pixel floor"),
    (re.compile(r"\bat\s+least\s+\d+(?:\.\d+)?\s*px\b", re.IGNORECASE), "a pixel floor"),
]
TMP_RE = re.compile(r"(?<![\w.~$/-])(?:/private)?/tmp(?:/|\b)")
WAIVER_RE = re.compile(r"<!--\s*skill-docs:\s*literal-ok\b\s*[—–:-]?\s*(.*?)\s*-->")

# direct-call: the orchestrator drives every phase through bin/imprimatur.
ORCHESTRATOR_DOCS = re.compile(r"^skills/imprimatur/(?:SKILL\.md|references/phase-[\w-]+\.md)$")
CALL_PATH_RE = re.compile(r"(?:\{PLUGIN\}|\$\{?PLUGIN\}?|\$\{CLAUDE_PLUGIN_ROOT\})/(?:skills/[\w-]+/)?scripts/([\w.-]+\.py)")
CALL_PY_RE = re.compile(r"\bpython3?\s+(?:-\S+\s+)*[\"']?[^\s\"']*?([\w-]+\.py)\b")
CALL_FLAG_RE = re.compile(r"(?<![\w/.-])([\w-]+\.py)\s+--?[A-Za-z]")
CALL_ARG_RE = re.compile(r"(?<![\w/.-])([\w-]+\.py)\s+[^\s`#)|]")
# (file, script) → why that call stays in the orchestrator's path. Empty is the goal.
CALL_WAIVERS = {}


def script_names(index):
    return {os.path.basename(f) for f in index
            if re.match(r"^(?:scripts|skills/[\w-]+/scripts)/[\w.-]+\.py$", f)}


def call_findings(line, code_texts, names):
    """The plugin scripts `line` names as a call: (script, how)."""
    out = []
    for m in CALL_PATH_RE.finditer(line):
        out.append((m.group(1), "a path to the script"))
    for m in CALL_PY_RE.finditer(line):
        if m.group(1) in names:
            out.append((m.group(1), "python3 on the script"))
    for m in CALL_FLAG_RE.finditer(line):
        if m.group(1) in names:
            out.append((m.group(1), "the script with its flags"))
    for text in code_texts:
        for m in CALL_ARG_RE.finditer(text):
            if m.group(1) in names:
                out.append((m.group(1), "the script with an argument"))
    seen, uniq = set(), []
    for name, how in out:
        if name not in seen:
            seen.add(name)
            uniq.append((name, how))
    return uniq


# ── the plugin's facts ────────────────────────────────────────────────────────────────────

def facts(root):
    agents = len(glob.glob(os.path.join(root, "agents", "*.md")))
    hooks = set()
    try:
        cfg = json.load(open(os.path.join(root, "hooks", "hooks.json"), encoding="utf-8"))
        for groups in (cfg.get("hooks") or {}).values():
            for g in groups:
                for h in g.get("hooks", []):
                    hooks.update(re.findall(r"hooks/([\w.-]+\.py)", h.get("command", "")))
    except (OSError, ValueError):
        pass
    recipes = 0
    reg = os.path.join(root, "skills", "svg-reconstruct", "recipes", "registry.py")
    try:
        src = open(reg, encoding="utf-8").read()
        m = re.search(r"_REGISTRY\s*=\s*\{(.*?)\n\}", src, re.S)
        recipes = len(re.findall(r'^\s*"([\w-]+)"\s*:', m.group(1), re.M)) if m else 0
    except OSError:
        pass
    exports = len([d for d in glob.glob(os.path.join(root, "skills", "*-export"))
                   if os.path.isfile(os.path.join(d, "SKILL.md"))])
    return {"agents": agents, "hooks": len(hooks), "recipes": recipes, "formats": exports}


def plugin_index(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "node_modules", ".pptx-ir")]
        for f in filenames:
            out.append(os.path.relpath(os.path.join(dirpath, f), root).replace(os.sep, "/"))
    return out


def doc_files(root):
    pats = ("skills/*/SKILL.md", "agents/*.md", "roles/*.md", "adapters/*/*.md", "skills/*/references/*.md")
    return sorted({p for pat in pats for p in glob.glob(os.path.join(root, pat))})


# ── the rules ─────────────────────────────────────────────────────────────────────────────

def path_finding(token, root, index, doc_dir=None):
    """None when the token is fine; else the reason it is dangling."""
    t = token.strip("'\"()").rstrip(".,;:")
    if t.startswith(("./", "../")) and doc_dir and not PLACEHOLDER_RE.search(t):
        # explicitly relative to the document: it must exist exactly there
        return None if os.path.exists(os.path.normpath(os.path.join(doc_dir, t))) \
            else f"`{t}` does not exist relative to this document"
    if PLUGIN_ROOT_RE.match(t):
        rel = t.split("/", 1)[1]
        if PLACEHOLDER_RE.search(rel):
            return None
        return None if os.path.exists(os.path.join(root, rel)) else f"`{t}` does not exist under the plugin root"
    if SIDE_ROOT_RE.match(t) or t.startswith(("/", "~", "http:", "https:")) or PLACEHOLDER_RE.search(t):
        return None
    clean = t[2:] if t.startswith("./") else t
    if clean in NOT_PLUGIN or os.path.basename(clean) in NOT_PLUGIN or SLIDE_FILE_RE.match(os.path.basename(clean)):
        return None
    tail = "/" + clean
    if any(("/" + f).endswith(tail) for f in index):
        return None
    return f"`{t}` names no file in the plugin"


def count_findings(line, fx):
    out = []
    for m in COUNT_RE.finditer(line):
        before, after = line[:m.start()], line[m.end():]
        if not DETERMINER_RE.search(before) or NARROWING_RE.match(after):
            continue
        raw, noun = m.group(1), m.group(2).lower()
        n = int(raw) if raw.isdigit() else WORDS[raw.lower()]
        if noun == "formats" and not re.search(r"export|§\s?10", line, re.IGNORECASE):
            continue
        actual = fx.get(noun)
        if actual is not None and n != actual:
            label = "export formats" if noun == "formats" else noun
            out.append(f"says {m.group(0).strip()!r}; the plugin has {actual} {label}")
    return out


def lint(root=PLUGIN):
    root = os.path.abspath(root)
    fx = facts(root)
    index = plugin_index(root)
    names = script_names(index)
    findings, waived = [], []

    def add(rel, n, rule, msg):
        findings.append({"file": rel, "line": n, "rule": rule, "message": msg})

    for path in doc_files(root):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        in_fence = False
        for n, line in enumerate(open(path, encoding="utf-8").read().split("\n"), 1):
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
                continue
            # malformed roots: every line, prose and code
            bad_spans = []
            for rx, why in MALFORMED:
                for m in rx.finditer(line):
                    bad_spans.append((m.start(), m.end()))
                    add(rel, n, "malformed-root", f"{m.group(0)!r}: {why}")
            # dangling plugin paths: inline code spans; in fenced code only plugin-rooted paths
            spans = [(0, line)] if in_fence else [(m.start(1), m.group(1)) for m in SPAN_RE.finditer(line)]
            for off, text in spans:
                for m in TOKEN_RE.finditer(text):
                    a = off + m.start()
                    if any(s - 2 <= a <= e for s, e in bad_spans):
                        continue                      # already reported as a malformed root
                    tok = m.group(0)
                    if in_fence and not PLUGIN_ROOT_RE.match(tok.strip("'\"")):
                        continue
                    why = path_finding(tok, root, index, os.path.dirname(path))
                    if why:
                        add(rel, n, "dangling-path", why)
            # fixed /tmp/ paths: every line, prose and code
            for m in TMP_RE.finditer(line):
                where = line[m.start():].split()[0].strip("`'\"),;")
                add(rel, n, "tmp-path",
                    f"{where!r} is a fixed /tmp/ path that parallel agents and decks overwrite; "
                    f"use {{DECK}}/scratch/<agent>/ (or mktemp -d)")
            if ORCHESTRATOR_DOCS.match(rel):
                code = [line] if in_fence else [t for _, t in spans]
                for name, how in call_findings(line, code, names):
                    why = CALL_WAIVERS.get((rel, name))
                    if why:
                        waived.append({"file": rel, "line": n, "values": [name], "reason": why})
                    else:
                        add(rel, n, "direct-call",
                            f"{name} is called directly ({how}); name the `imprimatur …` command "
                            f"(`imprimatur --help` lists them)")
            if not in_fence:
                for msg in count_findings(line, fx):
                    add(rel, n, "stale-count", msg)
            # literal brand values, with the inline waiver
            hits = [(why, m.group(0)) for rx, why in LITERALS for m in rx.finditer(line)]
            w = WAIVER_RE.search(line)
            if w and not w.group(1):
                add(rel, n, "literal-value", "waiver without a reason")
            elif w and not hits:
                add(rel, n, "literal-value", "waiver on a line with no literal value (stale)")
            elif w:
                waived.append({"file": rel, "line": n, "values": [h for _, h in hits], "reason": w.group(1)})
            else:
                for why, val in hits:
                    add(rel, n, "literal-value",
                        f"{val!r} is {why} stated as a rule; take it from the active pack (pack_brief.py)")
    return findings, waived, fx, len(doc_files(root))


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--root", default=PLUGIN, help="plugin directory to lint (default: this plugin)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    findings, waived, fx, nfiles = lint(a.root)
    if a.json:
        print(json.dumps({"ok": not findings, "files": nfiles, "facts": fx,
                          "findings": findings, "waived": waived}, indent=2, ensure_ascii=False))
        return 1 if findings else 0
    for f in findings:
        print(f"FAIL  {f['file']}:{f['line']}  [{f['rule']}] {f['message']}")
    for w in waived:
        print(f"waived  {w['file']}:{w['line']}  {', '.join(w['values'])} — {w['reason']}")
    print(f"{nfiles} doc(s), {len(findings)} finding(s), {len(waived)} waived — agents {fx['agents']}, "
          f"hooks {fx['hooks']}, recipes {fx['recipes']}, export formats {fx['formats']}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
