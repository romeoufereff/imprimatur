#!/usr/bin/env python3
"""Smoke test for block_batch_slide_write.py — run any time the hook changes.

A blocking hook is only worth having if it blocks the right things and lets the
rest through. The false-positive cases below matter more than the true positives:
a hook that blocks `validate.py` would make the pipeline unusable, and the
temptation would be to disable it rather than fix it.

Usage:  python3 hooks/test_block_batch_slide_write.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "block_batch_slide_write.py")

BLOCK = 2
ALLOW = 0

CASES = [
    # (expected, name, command)
    (BLOCK, "heredoc into one slide",
     "cat > 03-problem.html <<'EOF'\n<html>…</html>\nEOF"),
    (BLOCK, "loop templating every slide",
     'for i in 01 02 03; do echo "$HTML" > "$i-slide.html"; done'),
    (BLOCK, "python writing slides in one pass",
     "python3 -c \"for n,t in slides: open(f'{n}-{t}.html','w').write(render(t))\""),
    (BLOCK, "append redirection",
     "echo '<div>' >> 07-risks.html"),
    (BLOCK, "cp a template onto a slide path",
     "cp design-system/templates/03-two-column.html deck/04-solution.html"),
    (BLOCK, "in-place sed across slides",
     "sed -i '' 's/foo/bar/' 01-cover.html 02-big-idea.html"),
    (BLOCK, "tee into a slide",
     "echo '<html>' | tee 09-closing.html"),

    (ALLOW, "validate a slide",
     "python3 scripts/validate.py deck/01-cover.html"),
    (ALLOW, "qa a slide",
     "python3 scripts/qa.py deck/05-architecture.html --render /tmp/s.png"),
    (ALLOW, "apply_edits materialises review edits",
     'python3 skills/deck-review/scripts/apply_edits.py --deck-dir "/decks/acme"'),
    (ALLOW, "serve the preview",
     'python3 -m http.server 8934 --directory "/decks/acme"'),
    (ALLOW, "export to pdf",
     'python3 skills/pdf-export/scripts/batch_convert.py --deck-dir "/d" --output "/d/x.pdf" --glob "[0-9]*.html"'),
    (ALLOW, "read a slide",
     "cat 01-cover.html | head -40"),
    (ALLOW, "grep across slides",
     "grep -l 'data-template' deck/*.html"),
    (ALLOW, "write a non-slide file",
     "cat > deck-metadata.json <<'EOF'\n{}\nEOF"),
    (ALLOW, "write index.html (the viewer, not a slide)",
     "cat > index.html <<'EOF'\n<html></html>\nEOF"),
    (ALLOW, "unrelated command",
     "ls -la /tmp"),
    (ALLOW, "a commit message that merely mentions the slide script and a loop",
     "git commit -m 'guard: block a for … in loop that calls new_slide.py more than once'"),
    (ALLOW, "one real slide-script invocation",
     'python3 scripts/new_slide.py --deck-dir "/d" --template 01-cover --n 1 --slug cover'),
    (BLOCK, "a shell loop that invokes the slide script",
     'for n in 1 2 3; do python3 scripts/new_slide.py --deck-dir "/d" --template 02-x --n $n --slug s; done'),

    # WP2: new_slide.py is sanctioned for ONE slide per invocation — a loop
    # calling it must still be blocked (its own file write is invisible to the
    # WRITE_PATTERNS regexes above, so this needs its own check).
    (ALLOW, "new_slide.py single call",
     'python3 scripts/new_slide.py --deck-dir "/decks/acme" --template 01-cover --n 1 --slug cover'),
    (ALLOW, "new_slide.py chained with an Edit-adjacent Bash call (not a loop)",
     'python3 scripts/new_slide.py --deck-dir "/decks/acme" --template 04-big-idea --n 4 --slug big-idea '
     '&& python3 scripts/log_slide.py --deck-dir "/decks/acme" --n 4 --template 04-big-idea --visual none '
     '--focal "hero stat" --status written'),
    (BLOCK, "for-loop calling new_slide.py for every slide",
     'for i in 01 02 03; do python3 scripts/new_slide.py --deck-dir "/d" --template 02-content-bullets '
     '--n "$i" --slug "s$i"; done'),
    (BLOCK, "while-loop calling new_slide.py",
     'while read -r n t; do python3 scripts/new_slide.py --deck-dir "/d" --template "$t" --n "$n" '
     '--slug "s$n"; done < briefs.txt'),
    (BLOCK, "python range() driving new_slide.py via subprocess",
     'python3 -c "import subprocess\\nfor n in range(1,6): subprocess.run([\'python3\','
     '\'scripts/new_slide.py\',\'--deck-dir\',\'/d\',\'--template\',\'t\',\'--n\',str(n),\'--slug\',\'s\'])"'),

    # WP1/WP3/WP5/WP6/WP7/WP8: the rest of the plan's new engine scripts are
    # sanctioned single-call tooling, same as qa.py/validate.py above.
    (ALLOW, "render_checks.py on a batch of files (not a write)",
     'python3 scripts/render_checks.py deck/01-cover.html deck/02-body.html --deck-dir deck --json'),
    (ALLOW, "log_slide.py bookkeeping call",
     'python3 scripts/log_slide.py --deck-dir "/decks/acme" --n 1 --template 01-cover --visual none '
     '--focal "cover" --status written'),
    (ALLOW, "slide_body.py read helper",
     'python3 scripts/slide_body.py deck/01-cover.html deck/02-body.html'),
    (ALLOW, "pack_brief.py boot-sequence call",
     'python3 scripts/pack_brief.py'),
    (ALLOW, "plan_check.py",
     'python3 scripts/plan_check.py --deck-dir "/decks/acme"'),
    (ALLOW, "assemble_deck.py",
     'python3 scripts/assemble_deck.py --deck-dir "/decks/acme"'),

    # 1.5.0 deck-motion: choreograph.py rewrites every slide's <head> in one sanctioned
    # pass (§7b); check_motion.py reads. Both ALLOW even with a slide filename on the line.
    (ALLOW, "choreograph.py whole-deck injection",
     'python3 "$PLUGIN/scripts/choreograph.py" --deck-dir "/decks/acme"'),
    (ALLOW, "choreograph.py on touched slides",
     'python3 scripts/choreograph.py --deck-dir "/decks/acme" --files 03-problem.html 07-risks.html'),
    (ALLOW, "check_motion.py on slides",
     'python3 scripts/check_motion.py /decks/acme/03-problem.html --json'),

    # WP8: archiving stale/orphan slides is sanctioned, even though the archived
    # filename still matches the slide pattern (so it would otherwise trip the
    # cp/mv WRITE_PATTERNS rule below).
    (ALLOW, "mv a stale slide into _archive/",
     'mv "/decks/acme/08-orphan.html" "/decks/acme/_archive/2026-09-02/08-orphan.html"'),
    (ALLOW, "mv several stale slides into _archive/ in one loop",
     'for f in 08-orphan.html 09-old.html; do mv "/decks/acme/$f" '
     '"/decks/acme/_archive/2026-09-02/$f"; done'),
    (BLOCK, "mv onto a slide path that is NOT an archive destination",
     'mv "/decks/acme/draft.html" "/decks/acme/04-solution.html"'),

    # 1.7.2: the hook is installed globally, so it sees every Bash call in every
    # project. A bare `write_text(` (plus any loop word) blocked a Python heredoc
    # editing a .md plan file and a script writing .py files in a non-deck repo
    # (2026-11-07). pathlib writes now count only on a .html / slide path.
    (BLOCK, "loop redirecting into NN-*.html",
     'for n in 01 02 03; do render "$n" > "$n-section.html"; done'),
    (BLOCK, "open(..., 'w') on a slide",
     "python3 -c \"open('deck/03-problem.html', 'w').write(html)\""),
    (BLOCK, "Path('03-x.html').write_text(...)",
     "python3 -c \"from pathlib import Path; Path('03-x.html').write_text(html)\""),
    (BLOCK, "(deck / '05-x.html').write_text(...)",
     "python3 -c \"(deck / '05-x.html').write_text(html)\""),
    (BLOCK, "slide path held in a variable, then write_text",
     "python3 - <<'EOF'\nfrom pathlib import Path\np = Path('deck') / '06-risks.html'\np.write_text(html)\nEOF"),
    (BLOCK, "python heredoc looping write_text over interpolated .html names",
     "python3 - <<'EOF'\nfrom pathlib import Path\nfor n, t in enumerate(titles, 1):\n"
     "    Path(f'deck/{n:02d}-{t}.html').write_text(render(t))\nEOF"),
    (BLOCK, "python loop writing through a variable holding an .html path",
     "python3 - <<'EOF'\nfor n, t in slides:\n    out = deck / f'{n}-{t}.html'\n"
     "    out.write_text(render(t))\nEOF"),

    (ALLOW, "python heredoc with a for loop writing notes.md",
     "python3 - <<'EOF'\nfrom pathlib import Path\nlines = []\nfor item in items:\n"
     "    lines.append(f'- {item}')\nPath('notes.md').write_text('\\n'.join(lines))\nEOF"),
    (ALLOW, "Path('plan.md').write_text(...)",
     "python3 -c \"from pathlib import Path; Path('plan.md').write_text(text)\""),
    (ALLOW, "shell loop writing .py files",
     'for m in fetch parse score; do printf "def run():\\n    pass\\n" > "src/$m.py"; done'),
    (ALLOW, "python loop writing .py and .md files with write_text",
     "python3 - <<'EOF'\nfrom pathlib import Path\nfor name, body in files.items():\n"
     "    Path(f'src/{name}.py').write_text(body)\nPath('docs/plan.md').write_text(plan)\nEOF"),
    (ALLOW, "python loop that reads .html files and writes a .md summary",
     "python3 - <<'EOF'\nfrom pathlib import Path\nrows = []\nfor f in sorted(Path('deck').glob('*.html')):\n"
     "    rows.append(f.name)\nPath('summary.md').write_text('\\n'.join(rows))\nEOF"),

    # No .html path anywhere in the command → allowed before any shape is checked.
    (ALLOW, "no .html path: loop, tee and write_text together",
     "for f in a b; do echo x | tee \"out/$f.txt\"; done; "
     "python3 -c \"import pathlib; [pathlib.Path(p).write_text('') for p in range(3)]\""),
    (BLOCK, "no .html path, but a loop calling new_slide.py (checked before the early exit)",
     'for n in 1 2; do python3 scripts/new_slide.py --deck-dir "/d" --template t --n $n --slug s; done'),

    # 2026-12: a role saving its report with a heredoc — the report's text names slides
    # ("01-cover.html -> PASS", "for the deck in one line"); it is data, not a slide write.
    (ALLOW, "report heredoc into audits/design-crit.md naming slides",
     "cat > audits/design-crit.md <<'EOF'\n| 01 | 01-cover.html -> PASS | title for the deck in one line |\n"
     "| 02 | moved 02-plan.html > 03-ask.html |\nEOF"),
    (ALLOW, "report heredoc teed into blind/r2/report.md",
     "tee blind/r2/report.md <<'EOF'\n01-cover.html -> the eye lands on the title\nEOF"),
    (ALLOW, "report heredoc into motion/motion-crit.md",
     "cat >> motion/motion-crit.md <<EOF\nfor each slide in order: 04-plan.html > 05-ask.html\nEOF"),
    (BLOCK, "report heredoc, then a cp onto a slide path (the rest is still checked)",
     "cat > audits/brand-audit.md <<'EOF'\nok\nEOF\ncp draft.html 04-solution.html"),
    (BLOCK, "heredoc into a non-report .md that names slides with arrows (unchanged)",
     "cat > notes.md <<'EOF'\n01-cover.html -> 02-x.html\nEOF"),
    (BLOCK, "heredoc into a slide file under audits/ is no report",
     "cat > audits/03-problem.html <<'EOF'\n<html>…</html>\nEOF"),
]


# 1.10: outside a deck folder the write shapes are none of the hook's business. Each
# command runs with its cwd in a plain folder (no deck-state.json anywhere above).
# `{deck}` in a command is replaced by the path of a real deck folder.
OUTSIDE_CASES = [
    (ALLOW, "outside a deck: heredoc into an NN-name.html page",
     "cat > 03-problem.html <<'EOF'\n<html>…</html>\nEOF"),
    (ALLOW, "outside a deck: loop templating numbered pages",
     'for i in 01 02 03; do echo "$HTML" > "$i-page.html"; done'),
    (ALLOW, "outside a deck: python writing pages in one pass",
     "python3 -c \"for n,t in pages: open(f'{n}-{t}.html','w').write(render(t))\""),
    (ALLOW, "outside a deck: in-place sed on numbered pages",
     "sed -i '' 's/foo/bar/' 01-intro.html 02-setup.html"),
    (ALLOW, "outside a deck: cp onto a numbered page",
     "cp site/src/01-intro.html site/build/01-intro.html"),
    (BLOCK, "outside a deck: a loop calling new_slide.py is still blocked",
     'for n in 1 2; do python3 scripts/new_slide.py --deck-dir "/d" --template t --n $n --slug s; done'),
    (BLOCK, "outside a deck, but the command names a slide in one",
     "cat > {deck}/03-problem.html <<'EOF'\n<html>…</html>\nEOF"),
    (BLOCK, "outside a deck, but the loop cds into one",
     'cd "{deck}" && for i in 01 02; do echo "$HTML" > "$i-slide.html"; done'),
    (BLOCK, "outside a deck, but cp targets a slide inside one",
     "cp draft.html {deck}/04-solution.html"),
]


def run(command, cwd):
    proc = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps({"tool_input": {"command": command}, "cwd": cwd}),
        capture_output=True, text=True, cwd=cwd,
    )
    return proc.returncode, proc.stderr


def main():
    results = []
    tmp = tempfile.mkdtemp(prefix="bbsw-")
    deck = os.path.join(tmp, "decks", "acme")
    os.makedirs(deck)
    open(os.path.join(deck, "deck-state.json"), "w").write("{}")
    plain = os.path.join(tmp, "site")
    os.makedirs(plain)
    runs = [(e, n, c, deck) for e, n, c in CASES]
    runs += [(e, n, c.replace("{deck}", deck), plain) for e, n, c in OUTSIDE_CASES]
    for expected, name, command, cwd in runs:
        code, err = run(command, cwd)
        ok = code == expected
        results.append(ok)
        verb = "BLOCK" if expected == BLOCK else "allow"
        detail = "" if ok else f"  (expected {expected}, got {code})"
        print(f"{'PASS' if ok else 'FAIL'}  [{verb}] {name}{detail}")
    shutil.rmtree(tmp, ignore_errors=True)

    failed = results.count(False)
    print(f"\n{results.count(True)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
