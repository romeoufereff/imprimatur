#!/usr/bin/env python3
"""Which slides are a designer's own (hooks/own_slides.py), without a browser.

  prompt    the slides a chunk line or a round's heading names; a neighbour's named in it are not
  shell     a sed, a heredoc, a Python edit: the given slides that changed since the role started
  parallel  a neighbour's slide that changed meanwhile is never this designer's
  unclear   no slides named and nothing that ties a changed slide to the role: said, not guessed
  hook      the stop gate runs QA on exactly those, and `imprimatur next` shows what is unclear

Usage:  python3 hooks/test_own_slides.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
import gates  # noqa: E402
import own_slides  # noqa: E402

results = []
T0 = time.time() - 1000             # when the role started


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-600:]}"))


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def transcript(path, prompt, calls):
    """calls: [(tool, input, start, end)], seconds after the role started."""
    with open(path, "w", encoding="utf-8") as f:
        put = lambda r: f.write(json.dumps(r) + "\n")
        put({"type": "user", "timestamp": iso(T0), "message": {"role": "user", "content": prompt}})
        for i, (tool, inp, a, b) in enumerate(calls):
            put({"type": "assistant", "timestamp": iso(T0 + a), "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": f"t{i}", "name": tool, "input": inp}]}})
            put({"type": "user", "timestamp": iso(T0 + b), "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": f"t{i}", "content": "ok"}]}})
    return path


def deck(tmp, name, changed):
    """A five-slide deck; `changed`: {n: seconds after the start}; the others are older than the role."""
    d = os.path.join(tmp, name + " deck")            # a space, as real deck paths have
    os.makedirs(d)
    rows = []
    for n in range(1, 6):
        p = os.path.join(d, f"0{n}-s{n}.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(f"<p>{n}</p>")
        t = T0 + changed.get(n, -500)
        os.utime(p, (t, t))
        rows.append({"n": n, "file": os.path.basename(p), "status": "written"})
    with open(os.path.join(d, "deck-state.json"), "w", encoding="utf-8") as f:
        json.dump({"runner": "subagents", "slides": rows}, f)
    return d


def prompt_checks():
    for text, want in (
            ("Chunk: slides 5–7 of 12\nBrief: x", [5, 6, 7]),
            ("Chunk: slides 3-3 of 10", [3]),
            ("Slide: 7\nThe other slides are built by other builders.", [7]),
            ("REVISION round 1 — slides 6, 7, 9 (fixes 6, 7, 8, 9, 10)\nFix list: r1.md", [6, 7, 9]),
            ("REVISION round 2 (the last) — slide 2 (fixes 1, 2, 3)\nSlides 4, 7, 9 are being revised by another designer in parallel: do not touch them.", [2]),
            ("REVISION ROUND 2 of 2: slides 05 and 10. All other slides are frozen", [5, 10]),
            ("Review round 1 — slides 3, 4, 5. Templates stay as locked", [3, 4, 5]),
            ("Chunk = slide 04 only. This resolves comment a18.", [4]),
            ("Revision pass on 4 already-written slides (05, 06, 07, 08).", [5, 6, 7, 8]),
            ("Fix list: r1.md\nSlides 4, 7 are being revised by another designer in parallel: do not touch them.", []),
            ("Round 2 revision, slides 2, 5, 6 ONLY (another agent owns slides 9-12; do not touch them).", [2, 5, 6]),
            ("Fix the review comments.\nThen: imprimatur check chunk --deck-dir <DECK> --slides 1,4,10 clean", [1, 4, 10]),
            ("Fix list: r1.md", []),
            ("REVISION round 1. Slide 9 is being revised by another designer: do not touch it.", []),
            ("", [])):
        got = own_slides.named("PLUGIN=/p · PACK=/k · DECK=/d 9 · DS_NAME=ACME\n" + text)
        check(f"prompt: {text.splitlines()[0][:60] if text else '(empty)'!r} → {want}", got == want, got)


def find(tmp, name, body, changed, calls):
    d = deck(tmp, name, changed)
    calls = [(t, {k: v.replace("$D", d) for k, v in i.items()}, a, b) for t, i, a, b in calls]
    tr = transcript(os.path.join(tmp, name + ".jsonl"), f"PLUGIN={PLUGIN} · DECK={d}\n{body}", calls)
    got = own_slides.find({"agent_transcript_path": tr, "cwd": tmp}, tr)
    return d, tr, [os.path.basename(f) for f in got["own"]], [os.path.basename(f) for f in got["unclear"]]


ROUND = "REVISION round 1 — slides 2, 3 (fixes 1, 2)\nFix list: r1.md"
SED = ("Bash", {"command": "sed -i '' 's/a/b/' \"$D/02-s2.html\""}, 10, 12)
HEREDOC = ("Bash", {"command": "cd \"$D\" && cat > 03-s3.html <<'EOF'\n<p>x</p>\nEOF"}, 20, 22)
PYTHON = ("Bash", {"command": "cd \"$D\"\npython3 - <<'E'\nimport glob\nfor p in glob.glob('0[23]-*.html'): open(p,'a').write('x')\nE"}, 30, 33)
READ = ("Bash", {"command": "cat \"$D/04-s4.html\"; python3 \"" + PLUGIN + "/scripts/qa.py\" --files \"$D/04-s4.html\" --json > \"$D/scratch/qa.json\" 2>&1"}, 40, 60)


def find_checks(tmp):
    F = lambda *a: find(tmp, *a)[2:]
    got = F("sed", ROUND, {2: 11}, [SED])
    check("shell: a sed edit of a given slide", got == (["02-s2.html"], []), got)
    got = F("heredoc", ROUND, {3: 21}, [HEREDOC])
    check("shell: a heredoc", got == (["03-s3.html"], []), got)
    got = F("python", ROUND, {2: 31, 3: 31}, [PYTHON])
    check("shell: a Python script that names no file", got == (["02-s2.html", "03-s3.html"], []), got)
    got = F("parallel", ROUND, {2: 11, 4: 11, 5: 11}, [SED])
    check("parallel: the neighbour's slides changed in the same seconds: left alone, nothing unclear", got == (["02-s2.html"], []), got)
    got = F("read", ROUND, {4: 50}, [READ])
    check("only read: another designer's slide it read and ran QA on is not its own", got == ([], []), got)
    got = F("nothing", "Chunk: slides 2-3 of 5", {}, [])
    check("stopped before building: given slides older than the role are not its own", got == ([], []), got)
    got = F("write", "Fix list: r1.md", {1: 5}, [("Edit", {"file_path": "$D/01-s1.html"}, 4, 5)])
    check("an Edit call, no slides named: as before", got == (["01-s1.html"], []), got)
    got = F("extra", ROUND, {2: 11, 4: 26}, [SED, ("Bash", {"command": "sed -i '' s/a/b/ $D/04-s4.html"}, 25, 27)])
    check("a slide it was not given but edited by name is its own too", got == (["02-s2.html", "04-s4.html"], []), got)
    got = F("unnamed", "Fix list: r1.md", {2: 11}, [SED])
    check("no slides named, but its command names the file it changed", got == (["02-s2.html"], []), got)
    got = F("unclear", "Fix list: r1.md", {2: 31, 5: 31, 1: 80}, [PYTHON])
    check("no slides named, no file named: the slides that changed during its command are unclear, others are not",
          got == ([], ["02-s2.html", "05-s5.html"]), got)
    got = F("render", ROUND, {4: 50}, [("Bash", {"command": "python3 - <<'E'\nprint(open('$D/04-s4.html').read())\nE"}, 40, 60)])
    check("a script that only reads a neighbour's slide does not make it its own", got == ([], []), got)
    got = F("reader", "Fix list: r1.md", {4: 50}, [READ])
    check("no slides named, only reading commands: nothing unclear", got == ([], []), got)


def hook_checks(tmp):
    def hook(tr, plan):
        said = os.path.join(tmp, "qa-args")
        if os.path.exists(said):
            os.remove(said)
        fake = os.path.join(tmp, "qa_fake.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write(f"import sys, json\nopen({said!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
                    + ("sys.exit(3)" if plan == "crash" else
                       "print(json.dumps({'pass': False, 'total_failures': 1, 'validate': {}}))"))
        drv = f"import sys; sys.path.insert(0, {HERE!r}); import designer_stop_gate as g; g.QA = {fake!r}; sys.exit(g.main())"
        p = subprocess.run([sys.executable, "-c", drv], capture_output=True, text=True, input=json.dumps(
            {"agent_transcript_path": tr, "agent_id": "a1", "agent_type": "imprimatur:deck-designer", "cwd": tmp}))
        ran = [os.path.basename(a) for a in json.load(open(said)) if a.endswith(".html")] if os.path.exists(said) else []
        return p.stdout, ran, p.stderr
    nxt = lambda d: subprocess.run([sys.executable, os.path.join(PLUGIN, "scripts", "process.py"), "--deck-dir", d],
                                   capture_output=True, text=True).stdout
    d, tr, *_ = find(tmp, "h-sed", ROUND, {2: 11, 4: 11}, [SED])
    out, ran, err = hook(tr, "fail")
    check("hook: a failing slide edited with sed blocks the stop; QA ran on it alone", '"block"' in out and ran == ["02-s2.html"], (out, ran, err))
    out, ran, err = hook(tr, "crash")
    check("hook: QA that cannot run marks that slide, not the neighbour's", not out and list(gates.unchecked_slides(d)) == ["02-s2.html"],
          (out, gates.unchecked_slides(d), err))
    d, tr, *_ = find(tmp, "h-unclear", "Fix list: r1.md", {2: 31, 5: 31}, [PYTHON])
    out, ran, err = hook(tr, "fail")
    said = nxt(d)
    check("hook: unclear: the stop is allowed, no QA on a guess, no mark", not out and not ran and not gates.unchecked_slides(d), (out, ran, err))
    check("hook: ... and `next` names the slides and the command, without BLOCKED",
          "02-s2.html" in said and "05-s5.html" in said and "qa.py" in said and "--files" in said and "BLOCKED" not in said, said)
    gates.clear_unchecked([os.path.join(d, "02-s2.html"), os.path.join(d, "05-s5.html")])
    check("hook: ... until a passing QA run covered them", "02-s2.html" not in nxt(d), nxt(d))


def main():
    prompt_checks()
    with tempfile.TemporaryDirectory() as tmp:
        find_checks(tmp)
        hook_checks(tmp)
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
