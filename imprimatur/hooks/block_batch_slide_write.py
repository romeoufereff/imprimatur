#!/usr/bin/env python3
"""
PreToolUse hook (matcher: Bash).

Blocks Bash commands that write slide HTML. Slide files may only be created or
changed through the `Write`/`Edit` tools, or by one of the engine's own scripts.

Why this exists: on a real deck the designing session collapsed "hand a brief to
the designer, wait for one slide, repeat" into a single script that
string-templated all N slides in one pass. That produced inconsistent accent
colours across slides and a bespoke SVG that silently rendered invisible — both
defects a genuine per-slide pass would very likely have caught, because they only
become obvious when someone is looking at one slide at a time with actual design
judgment. A prose instruction not to do it failed the one time it mattered, so it
is mechanical now.

Two things follow from routing every slide write through `Write`/`Edit`:
the per-slide `slide_write_check.py` hook actually fires, and the deck-designer
agent cannot batch even once it "knows" all the content.

Scope (1.10): only imprimatur deck work. The hook is installed for every project, and
until 1.10 it blocked a loop writing HTML, or a write to any `NN-name.html`, in projects
that have nothing to do with decks. The write-shape checks now apply only when the
command touches a deck folder (a folder holding deck-state.json, or a sub-folder up to
two levels below one): the session's cwd is one, or a path named in the command resolves
into one. A loop calling new_slide.py is blocked anywhere, since that script exists only
for decks. A write whose target is built from a variable that points into a deck from
elsewhere slips through here; the engine's own chunk check catches the slide that never
got its per-slide record.

A report is not a slide (2026-12): a role saving its report with a heredoc
(`cat > <deck>/audits/design-crit.md <<'EOF' … EOF`, also blind/r<N>/ and motion/ —
orchestrator_guard.report_path) wrote prose that names slides ("01-cover.html -> PASS",
"for the deck in one line"), and the loop and redirection shapes read that prose as a
batch of slide writes. The body of a heredoc that `cat` or `tee` pours into report files
only is data: it is set aside before the shapes are looked for; the rest of the command is
checked as before.

Reads the tool call as JSON on stdin. Exit 0 = allow (silent). Exit 2 = block,
stderr is surfaced to Claude as the reason.
"""
import json
import os
import re
import sys

# The engine's own tools legitimately rewrite slide files — apply_edits materialises
# staged review edits, new_slide creates one slide. Blocking those would break the
# pipeline this hook exists to protect.
ENGINE_SCRIPTS = (
    "apply_edits.py", "annotations.py", "build_review.py",
    "render.py", "qa.py", "validate.py", "check_contrast.py", "check_overflow.py",
    "check_paint.py", "pack_inventory.py", "build_gallery.py", "ds_config.py",
    "batch_convert.py", "pdf_renderer.py", "server.py", "html2pptx.py",
    "extract_ir.py", "build_pptx.py", "ir_preview.py", "svg2shapes.py",
    "probe_brand.py", "emit_pack.py", "verify_pack.py", "validate_all.sh",
    # WP1-WP8 additions (token & speed optimization plan, 2026-09).
    "render_checks.py", "log_slide.py", "slide_body.py", "pack_brief.py",
    "plan_check.py", "assemble_deck.py", "session_stats.py",
    # 1.3.0 additions (2026-09-07 audit): read-only helpers and telemetry.
    "narrative_brief.py", "recipe_brief.py", "check_logo.py", "check_gradient.py",
    "hook_probe.py", "perf_check.py", "release.sh",
    # 1.5.0 deck-motion: choreograph.py appends an insert-only head block (spec + runtime
    # tag) to EVERY already-designed, already-audited slide in one pass — housekeeping on
    # written slides (the _archive argument), no design judgment, so it is sanctioned here
    # rather than forced through N Edits. check_motion/test_motion only read.
    "choreograph.py", "measure.py", "check_motion.py", "test_motion.py",
    # new_slide.py IS a sanctioned engine script for a single slide — but unlike
    # the others above, looping it is itself the batching violation (N slides
    # created without a per-slide look in between), so it gets its own dedicated
    # loop check below RATHER than blanket immunity from the ENGINE_SCRIPTS bypass.
    # It stays listed here for `--help`/discoverability parity with the rest of
    # the allowlist and because a single non-looped call must be allowed too.
    "new_slide.py",
)

# new_slide.py writes its slide file internally (Python file I/O), so a loop that
# calls it leaves no literal ">...html" / "open(...,'w')" text in the Bash command
# for WRITE_PATTERNS/WRITES_HTML to catch below — the exact gap the batching rule
# exists to close. Caught separately, and checked BEFORE the ENGINE_SCRIPTS bypass
# so being a "sanctioned" script doesn't exempt a loop that calls it N times.
# An INVOCATION only — `python3 …/new_slide.py …` or `new_slide.py --…` — not any
# command whose text mentions the script: with the bare-name form this rule blocked a
# `git commit` whose message described the loop rule (2026-09-07).
NEW_SLIDE_RE = re.compile(
    r"python3?[^\n;|&]{0,60}?new_slide\.py\b"      # python3 …/new_slide.py, incl. a subprocess argv list
    r"|\bnew_slide\.py[\"']?\s+--"                  # new_slide.py --deck-dir …
    r"|new_slide\.py[\"']\s*,")                     # ['python3', '…/new_slide.py', …]

# WP8: the orchestrator archives stale/orphan NN-*.html files it finds on disk
# that deck-state.json doesn't know about, moving them to
# `<deck>/_archive/<date>/...` rather than deleting them. The archived copy
# keeps its slide-shaped filename, which would otherwise trip the cp/mv
# WRITE_PATTERNS rule below (a slide-pattern filename appears in the command).
# Sanctioned specifically when the DESTINATION is under an `_archive/` folder —
# this is housekeeping on already-written slides, not new content being batched
# in without a design-judgment pass.
ARCHIVE_MV_RE = re.compile(r"\b(?:mv|cp|rsync)\b[^|;&]*_archive/")

SLIDE = r"\d{2}-[\w.-]*\.html"

# Shapes that write a slide file. Each is a real way the batching failure showed up.
# Interpolated filenames defeat the literal patterns below, so catch the *shape*:
# something that iterates, combined with something that writes HTML.
ITERATES = re.compile(r"\bfor\b[^;]*\bin\b|\bwhile\b\s|\brange\s*\(|\bxargs\b|\bfind\b[^|]*-exec")


# pathlib writes count only on a path matching the target: inline
# (`Path('x.html').write_text(`, `(d / f"{n}.html").write_bytes(`) or through a
# variable assigned that path first (`p = d / f"{n}.html"` … `p.write_text(`).
# A bare `write_text(` is not enough: the hook runs in every project, and without a
# target it blocked a Python heredoc writing a .md plan file and a script writing
# .py files (2026-11-07).
PATHLIB_WRITE = r"\.\s*write_(?:text|bytes)\s*\("


DECK_STATE = "deck-state.json"
# Path-like words in a command: split on whitespace, quotes and shell/python punctuation.
PATH_TOKEN = re.compile(r"""[^\s'"`;|&<>(){}\[\],=]+""")
MAX_TOKENS = 400


def is_deck_dir(path):
    """`path` (a directory) or a parent up to two levels above holds deck-state.json."""
    probe = os.path.abspath(path)
    for _ in range(3):
        if os.path.isfile(os.path.join(probe, DECK_STATE)):
            return True
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return False


def touches_deck(cmd, cwd):
    """True when the command works in or on an imprimatur deck folder."""
    if cwd and is_deck_dir(cwd):
        return True
    for tok in PATH_TOKEN.findall(cmd)[:MAX_TOKENS]:
        if "/" not in tok and ".html" not in tok.lower():
            continue
        p = os.path.expanduser(os.path.expandvars(tok))
        if not os.path.isabs(p):
            p = os.path.join(cwd or os.getcwd(), p)
        probe = p if os.path.isdir(p) else os.path.dirname(p)
        if os.path.isdir(probe) and is_deck_dir(probe):
            return True
    return False


class VariableWrite:
    """`.search(cmd)` like a compiled pattern: a variable assigned a `target` path
    and later written with pathlib. Two passes, not one regex with a backreference,
    which went quadratic on long heredocs (~2 s on 60 KB)."""

    def __init__(self, target):
        self.assign = re.compile(r"\b(\w+)\s*=[^\n;=]*" + target)

    def search(self, cmd):
        names = set(self.assign.findall(cmd))
        if not names:
            return None
        return re.search(r"\b(?:%s)\s*%s" % ("|".join(map(re.escape, names)), PATHLIB_WRITE), cmd)


WRITES_HTML = re.compile(
    r">>?\s*['\"]?[^\s'\"|;&]*\.html"          # redirection to any .html
    r"|open\s*\([^)]*\.html[^)]*['\"](?:w|a|x)"   # python open(..., 'w')
    r"|\.html['\"]\s*,\s*['\"](?:w|a|x)"        # open('x.html','w') arg order
    r"|\.html\b['\"]?\s*\)\s*" + PATHLIB_WRITE +  # pathlib, on a .html path
    r"|\btee\b[^|;&]*\.html")
WRITES_HTML_VAR = VariableWrite(r"\.html\b")

WRITE_PATTERNS = [
    (re.compile(r">>?\s*['\"]?[^\s'\"|;&]*" + SLIDE), "shell redirection into a slide file"),
    (re.compile(r"\btee\b[^|;&]*" + SLIDE), "tee into a slide file"),
    (re.compile(r"\b(?:cp|mv|rsync|install)\b[^|;&]*" + SLIDE), "copying a file onto a slide path"),
    (re.compile(r"open\s*\(\s*[^)]*" + SLIDE + r"[^)]*['\"](?:w|a|x)"), "python open(..., 'w') on a slide file"),
    (re.compile(SLIDE + r"['\"]?\s*\)\s*" + PATHLIB_WRITE + r"|Path\s*\([^)]*" + SLIDE + r"[^)]*\)\s*\.\s*write"),
     "pathlib write to a slide file"),
    (VariableWrite(SLIDE), "pathlib write to a slide file"),
    (re.compile(r"\bsed\b[^|;&]*-i[^|;&]*" + SLIDE), "in-place sed on a slide file"),
]


HEREDOC_OPEN = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")


def _report_targets_only(line, cwd):
    """True when this heredoc's opener line is `cat` / `tee` writing to report files only."""
    try:
        from orchestrator_guard import report_path
    except Exception:
        return False
    m = re.match(r"\s*(cat|tee)\b(.*)$", line)
    if not m:
        return False
    rest = HEREDOC_OPEN.sub(" ", m.group(2))
    if m.group(1) == "cat":
        targets = re.findall(r">>?\s*['\"]?([^\s'\"|;&<>]+)", rest)
        if re.search(r"[|;&]", re.sub(r">>?\s*['\"]?[^\s'\"|;&<>]+", " ", rest)):
            return False
    else:
        if re.search(r"[|;&<>]", rest):
            return False
        targets = [t.strip("'\"") for t in rest.split() if not t.startswith("-")]
    if not targets:
        return False
    def full(t):
        t = os.path.expanduser(os.path.expandvars(t))
        return t if os.path.isabs(t) else os.path.join(cwd or os.getcwd(), t)
    return all(report_path(full(t)) for t in targets)


def strip_report_heredocs(cmd, cwd):
    """`cmd` with the body of every heredoc that cat/tee pours into report files only left out."""
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        m = HEREDOC_OPEN.search(line)
        i += 1
        if not m:
            continue
        tag, j = m.group(2), i
        while j < len(lines) and lines[j].strip() != tag:
            j += 1
        if j < len(lines) and _report_targets_only(line, cwd):
            out.append(tag)          # the body is the report's text, not a command
            i = j + 1
    return "\n".join(out)


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    cmd = (payload.get("tool_input", {}) or {}).get("command", "") or ""
    if not cmd:
        return 0

    # new_slide.py's own file write is invisible to the WRITE_PATTERNS/WRITES_HTML
    # regexes below (it writes via Python, not shell redirection), so a loop that
    # calls it repeatedly would otherwise slip through both this check AND the
    # ENGINE_SCRIPTS bypass right below. Checked FIRST, and independent of
    # ENGINE_SCRIPTS membership, so being a sanctioned script never exempts a loop.
    if ITERATES.search(cmd) and NEW_SLIDE_RE.search(cmd):
        print(
            "BLOCKED by the one-slide-per-turn rule: this Bash command loops and calls "
            "new_slide.py.\n\n"
            "new_slide.py is sanctioned for ONE slide per invocation — that is what keeps a\n"
            "human (or agent) design judgment pass between slides. Looping it recreates the\n"
            "exact batching failure this rule exists to prevent, just one level removed from\n"
            "raw HTML generation: N slides created with nobody looking at any of them.\n\n"
            "Call `new_slide.py` once, edit that slide, report back, and wait for the next\n"
            "brief before creating the next one.",
            file=sys.stderr,
        )
        return 2

    # Every check below needs a .html path in the command. The hook is installed
    # globally, so it sees every Bash call in every project; a command naming no
    # .html file passes here, before any loop or write shape is looked at. (The
    # new_slide.py loop above stays first: that script writes its slide with no
    # .html in the command text.)
    if not re.search(r"\.html", cmd, re.IGNORECASE):
        return 0

    # Outside deck work the hook has nothing to say: an HTML file in another project is
    # not a slide, whatever its name or however many a loop writes.
    if not touches_deck(cmd, payload.get("cwd") or os.getcwd()):
        return 0

    # a report saved with a heredoc: its text names slides, but it is the report's text
    cmd = strip_report_heredocs(cmd, payload.get("cwd") or os.getcwd())
    if not re.search(r"\.html", cmd, re.IGNORECASE):
        return 0

    # Archiving stale/orphan slides out of the way is sanctioned regardless of
    # loop shape — it is cleanup of already-written files, not new content
    # created without a design-judgment pass.
    if ARCHIVE_MV_RE.search(cmd):
        return 0

    # An engine script anywhere in the command means this is sanctioned tooling.
    if any(script in cmd for script in ENGINE_SCRIPTS):
        return 0

    # A loop that writes .html is the batching shape even when the filename is
    # interpolated ("$i-slide.html", f"{n}-{t}.html") and so matches no literal
    # slide pattern. This is the case the original failure actually took.
    if ITERATES.search(cmd) and (WRITES_HTML.search(cmd) or WRITES_HTML_VAR.search(cmd)):
        print(
            "BLOCKED by the one-slide-per-turn rule: this Bash command loops over slides "
            "and writes HTML.\n\n"
            "Generating several slides in one pass is the specific failure this rule exists\n"
            "to prevent — it produced inconsistent accent colours across a deck and a bespoke\n"
            "SVG that rendered invisible, because no one ever looked at a single slide with\n"
            "design judgment.\n\n"
            "Write one slide with the `Write` tool, report back, and wait for the next brief.",
            file=sys.stderr,
        )
        return 2

    for pattern, shape in WRITE_PATTERNS:
        m = pattern.search(cmd)
        if not m:
            continue
        targets = sorted(set(re.findall(SLIDE, cmd)))
        many = len(targets) > 1 or bool(re.search(r"\bfor\b.*\bin\b|\bwhile\b|range\s*\(|glob", cmd))
        print(
            f"BLOCKED by the one-slide-per-turn rule: this Bash command writes slide HTML "
            f"({shape}).\n"
            f"  target(s): {', '.join(targets[:6]) or 'a slide file'}"
            + (f" …and more" if len(targets) > 6 else "") + "\n\n"
            + ("This looks like a script generating several slides in one pass. That is the\n"
               "specific failure this rule exists to prevent: it produces inconsistent accent\n"
               "colours across slides and SVG bugs nobody notices, because no one ever looked\n"
               "at a single slide with design judgment.\n\n"
               if many else
               "Slide HTML may only be created or changed through the Write/Edit tools.\n"
               "Writing it from Bash also skips slide_write_check.py, so the slide never gets\n"
               "its brand audit.\n\n")
            + "Use the `Write` tool, one slide per turn. If you are the deck-designer agent,\n"
              "write this slide, report back, and wait for the next brief.\n"
              "Engine scripts that legitimately rewrite slides (new_slide.py,\n"
              "apply_edits.py) are allowed and unaffected.",
            file=sys.stderr,
        )
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
