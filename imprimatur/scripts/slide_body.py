#!/usr/bin/env python3
"""
Print only the `<body>...</body>` region of one or more slide files, with line
numbers (WP5) — or, with --grep / --lines, only the lines a fix needs.

Both auditors (brand-audit, design-crit) and the revision designer used to
read a slide's full HTML — including its identical ~15-25KB head boilerplate
(Tailwind config, @font-face declarations, the scaler script) — every time
they needed to see a slide's content. That head is design-system-agnostic
noise for anyone judging composition, wording, or a token value already
covered by `validate.py`; re-reading it N times per deck is exactly the kind
of re-read the optimization plan measured (7K tokens by the tenth slide via
design-decisions.md's growth, the same shape of waste here per full-file Read).

The body is still 100–200 lines. A designer that re-read it after each edit, and a
revision designer that read it whole to change one class, spent about 130 K tokens on
body re-reads in one measured run (192 reads, half of them in revisions, 2026-12). A fix
needs the lines it touches: `--grep` finds them by text, `--lines` prints a range.

Usage:
    slide_body.py FILE...                         the body region of each file
    slide_body.py FILE --grep TEXT [--context N]  only the body lines holding TEXT (a
                                                  regular expression, case-insensitive),
                                                  each with N lines either side (default 2)
    slide_body.py FILE --lines A-B                only lines A to B (the file's numbering)

Prints, for each file: a `# <filename>` header, then the lines with 1-based line
numbers matching the file's own line numbering (so a finding can still be
reported as "line 142", directly editable).
"""
import argparse
import os
import re
import sys


def body_bounds(lines):
    start = end = None
    for i, line in enumerate(lines):
        if start is None and re.search(r"<body\b", line):
            start = i
        if re.search(r"</body\s*>", line):
            end = i
    if start is None:
        start, end = 0, len(lines) - 1
    if end is None or end < start:
        end = len(lines) - 1
    return start, end


def numbered(lines, idx):
    return "\n".join(f"{i + 1:>6}\t{lines[i]}" for i in idx)


def body_region_with_lines(path):
    lines = open(path, encoding="utf-8").read().splitlines()
    start, end = body_bounds(lines)
    return numbered(lines, range(start, end + 1))


def grep_lines(path, pattern, context=2):
    """Body lines matching `pattern`, each with `context` lines either side; runs of
    lines that touch are merged, gaps marked with `…`. None when nothing matches."""
    lines = open(path, encoding="utf-8").read().splitlines()
    start, end = body_bounds(lines)
    rx = re.compile(pattern, re.I)
    hits = [i for i in range(start, end + 1) if rx.search(lines[i])]
    if not hits:
        return None
    keep = sorted({j for i in hits for j in range(max(start, i - context), min(end, i + context) + 1)})
    out, prev = [], None
    for j in keep:
        if prev is not None and j != prev + 1:
            out.append("     …")
        out.append(f"{j + 1:>6}\t{lines[j]}")
        prev = j
    return "\n".join(out)


def range_lines(path, spec):
    lines = open(path, encoding="utf-8").read().splitlines()
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", spec or "")
    if not m:
        raise ValueError(f"--lines wants A-B, got {spec!r}")
    a, b = sorted((int(m.group(1)), int(m.group(2))))
    a, b = max(1, a), min(len(lines), b)
    return numbered(lines, range(a - 1, b))


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("files", nargs="+", metavar="FILE")
    ap.add_argument("--grep", metavar="TEXT", help="only body lines matching TEXT (regex, case-insensitive)")
    ap.add_argument("--context", type=int, default=2, help="with --grep: lines either side (default 2)")
    ap.add_argument("--lines", metavar="A-B", help="only lines A to B")
    args = ap.parse_args()
    if args.grep and args.lines:
        ap.error("--grep and --lines do not go together")

    missing = [f for f in args.files if not os.path.isfile(f)]
    if missing:
        for m in missing:
            print(f"error: no such file: {m}", file=sys.stderr)
        sys.exit(2)

    found_any = not args.grep
    for i, path in enumerate(args.files):
        if i:
            print()
        print(f"# {os.path.basename(path)}")
        if args.grep:
            try:
                text = grep_lines(path, args.grep, max(0, args.context))
            except re.error as e:
                sys.exit(f"error: --grep {args.grep!r}: {e}")
            print(text if text is not None else f"(no body line matches {args.grep!r})")
            found_any = found_any or text is not None
        elif args.lines:
            try:
                print(range_lines(path, args.lines))
            except ValueError as e:
                sys.exit(f"error: {e}")
        else:
            print(body_region_with_lines(path))
    sys.exit(0 if found_any else 1)


if __name__ == "__main__":
    main()
