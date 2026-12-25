#!/usr/bin/env python3
"""A daily deck: one command from the approved story to a deck that plays, with what it cost.

    daily.py --deck-dir D [--model M] [--effort E] [--looks 2] [--jobs 4] [--until STEP]

Before it, as in every flow: the brief, the story the owner approved (approved-story.md), the sources
in Input/, the pack in deck-state.json. Then, each step a script that calls the model once per answer:

    contract   story, art direction and every slide's concept in one call    contract.py
    marks      the subjects that several slides repeat, drawn once           marks.py
    draw       one call per slide, checked, one repair                       draw.py
    look       one critic for all pictures, repairs of what it sends back;   critic.py, draw.py
               a second look at the repaired slides (--looks 2)
    deck       slides into the deck folder, motion from the labels, assembly
    checks     the whole-deck check and the motion harness: the same as in every flow; what only the
               assembled deck shows on a slide gets one repair, then everything is checked again;
               a slide whose last version the critic passed and every check finds clean is logged
               `approved`, any other waits for the owner's word

A step whose output stands is not paid for again: delete contract.json, marks/ or work/ to redo it.
Nothing is loosened here: a slide with findings left is listed, and the deck is then not clean.
Exit 0 clean, 1 something is left (listed), 2 a step failed.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
PLUGIN = os.path.dirname(SCRIPTS)
sys.path[:0] = [HERE, SCRIPTS, os.path.join(PLUGIN, "conformance")]
from contract import pack_env  # noqa: E402
from draw import WORK, log  # noqa: E402

STEPS = ("contract", "marks", "draw", "look", "deck", "checks")


def cost(deck, prices=None):
    """{step: [calls, dollars]} and the total, from D/quick-log.jsonl at the price list's prices."""
    from compare_logs import price
    if prices is None:
        with open(os.path.join(PLUGIN, "conformance", "model-comparison.json"), encoding="utf-8") as f:
            prices = json.load(f)["models"]
    out = {}
    for c in rows(deck, "call"):
        if c.get("usage"):
            usd, unknown = price([{"model": c["model"], **c["usage"]}], prices)
            if unknown:
                raise ValueError(f"no price for {', '.join(unknown)}")
            r = out.setdefault(c["what"], [0, 0.0])
            r[0], r[1] = r[0] + 1, r[1] + usd
    return out, sum(v[1] for v in out.values())


def rows(deck, ev):
    try:
        with open(os.path.join(deck, "quick-log.jsonl"), encoding="utf-8") as f:
            return [r for r in map(json.loads, f) if r["ev"] == ev]
    except FileNotFoundError:
        return []


def by_slide(out):
    """{slide number: ["KIND  t=…  element — detail"]} from the motion harness's report of the slides."""
    found, n = {}, None
    for ln in out.splitlines():
        head = re.match(r"== (\d+)-\S+\.html\s", ln)
        if ln.startswith("=="):
            n = int(head.group(1)) if head else None
        elif n and re.match(r"   [A-Z][A-Z0-9 -]+\s+t=", ln):
            found.setdefault(n, []).append(re.sub(r"\s{2,}", "  ", ln.strip()))
    return found


def said(out):
    """What a failed check says: its finding lines under their headings, without the measurements; else its end."""
    keep, head = [], ""
    for ln in out.splitlines():
        if ln.startswith("=="):
            head = ln
        elif re.match(r"\s+[A-Z][A-Z0-9 -]+\s+t=", ln):
            keep += [head] * (head not in keep) + [ln[:300]]
    return "\n".join(keep or out.splitlines()[-12:])


class Daily:
    def __init__(self, a):
        self.deck, self.a, self.left, self.mended, self.open = os.path.abspath(a.deck_dir), a, [], [], set()
        self.env = pack_env(self.deck)

    def path(self, *p):
        return os.path.join(self.deck, *p)

    def sh(self, *argv, ok=(0,)):
        """One engine script. → (exit code, output); a code outside `ok` ends the run."""
        t = time.monotonic()
        p = subprocess.run([sys.executable, *argv], capture_output=True, text=True, env=self.env)
        name = " ".join(os.path.basename(x) for x in argv[:2])
        log(self.deck, ev="step", name=name, rc=p.returncode, seconds=round(time.monotonic() - t, 1))
        if p.returncode not in ok:
            print(f"STOPPED at {name} (exit {p.returncode})\n" + (p.stdout + p.stderr).strip()[-1500:])
            raise SystemExit(2)
        return p.returncode, (p.stdout if not p.returncode else p.stdout + p.stderr).strip()

    def quick(self, name, *argv, ok=(0,)):
        more = [x for k in ("model", "effort") if getattr(self.a, k) for x in (f"--{k}", getattr(self.a, k))]
        return self.sh(os.path.join(HERE, name), *argv, "--deck-dir", self.deck, *more, ok=ok)

    def plan(self):
        return ["--shared", self.path("shared.md"), "--slides", self.path("slides.json")]

    def slides(self):
        with open(self.path("slides.json"), encoding="utf-8") as f:
            return json.load(f)

    # ── the steps ────────────────────────────────────────────────────────────────────────────
    def contract(self):
        print(self.quick("contract.py", "author", ok=(0,))[1])                      # (one that holds costs nothing)
        out = self.sh(os.path.join(SCRIPTS, "fast_deck.py"), "--deck-dir", self.deck, "release", "--dry")[1]
        spoken = [ln for ln in out.splitlines() if ln.startswith("SPOKEN")]         # approved words that no slide shows: the owner reads them
        print("\n".join(spoken), end="\n" if spoken else "")
        self.sh(os.path.join(HERE, "contract.py"), "split", "--deck-dir", self.deck)
        # release names the flow `fast`, whose next step is a builder per slide: this deck has none to wait for
        with open(self.path("deck-state.json"), encoding="utf-8") as f:
            state = json.load(f)
        with open(self.path("deck-state.json"), "w", encoding="utf-8") as f:
            json.dump({**state, "flow": "daily"}, f, indent=1, ensure_ascii=False)

    def marks(self):
        if os.path.isfile(self.path("marks", "marks.md")):
            import marks
            with open(self.path("marks", "marks.md"), encoding="utf-8") as f:
                made = f.read()
            with open(self.path("shared.md"), encoding="utf-8") as f:
                text = marks.put(f.read(), [])
            with open(self.path("shared.md"), "w", encoding="utf-8") as f:
                f.write(text + ("\n" + made if made.startswith("##") else ""))
            return
        with open(self.path("contract.json"), encoding="utf-8") as f:
            cast = json.load(f).get("cast")
        if cast == {}:                                    # the contract's author looked and found none
            print("marks: none, says the contract")
            return
        print(self.quick("marks.py", *self.plan(), *(["--names", *cast] if cast else []))[1])

    def draw(self):
        todo = [str(s["n"]) for s in self.slides() if not glob.glob(self.path(WORK, f"{s['n']:02d}", "look", "*-still.png"))]
        if todo:
            print(self.quick("draw.py", *self.plan(), "--jobs", str(self.a.jobs), "--only", *todo, ok=(0, 1))[1])

    def look(self):
        only = []
        for rnd in range(1, self.a.looks + 1):
            rc, out = self.quick("critic.py", "--slides", self.path("slides.json"), "--round", str(rnd), *only, ok=(0, 1))
            print(f"look {rnd}\n{out}")
            if rc == 0:
                return
            back = [ln.split()[0] for ln in out.splitlines() if " REVISE" in ln]
            print(self.quick("draw.py", *self.plan(), "--jobs", str(self.a.jobs), "--findings", self.path("crit", f"r{rnd}"), ok=(0, 1))[1])
            only = ["--only", *[str(int(n)) for n in back]]

    def deck_step(self):
        with open(self.path("contract.json"), encoding="utf-8") as f:
            by = {s["n"]: s for s in json.load(f)["slides"]}
        for s in self.slides():
            home, name, c = self.path(WORK, f"{s['n']:02d}"), f"{s['n']:02d}-{s['slug']}.html", by[s["n"]]
            shutil.copy(os.path.join(home, name), self.deck)
            for sub in ("assets", "fonts"):
                if os.path.isdir(os.path.join(home, sub)):
                    shutil.copytree(os.path.join(home, sub), self.path(sub), dirs_exist_ok=True)
            self.sh(os.path.join(SCRIPTS, "log_slide.py"), "--deck-dir", self.deck, "--n", str(s["n"]), "--file", name, "--template",
                    s["template"], "--visual", c.get("visual", "bespoke"), "--focal", c["eye"].split("→")[0].strip()[:80],
                    "--title", c["title"], "--status", "written")
        with open(self.path("deck-state.json"), encoding="utf-8") as f:
            state = json.load(f)
        if (state.get("motion") or {}).get("enabled"):
            self.sh(os.path.join(SCRIPTS, "choreograph.py"), "--deck-dir", self.deck)
        self.sh(os.path.join(SCRIPTS, "assemble_deck.py"), "--deck-dir", self.deck, "--title", state.get("deck") or os.path.basename(self.deck))

    def mend(self, found):
        """One repair of the slides whose motion finding exists in the deck only: a neighbour changes a slide's motion
        (a shared element arrives or is refused). What a slide shows alone too has had its repair. → was anything sent?"""
        own = {c["n"]: " ".join(map(str, c["found"])) for c in rows(self.deck, "check")}
        kind = lambda x: x.split("  ")[0]
        new = {n: [x for x in xs if kind(x) not in own.get(n, "")] for n, xs in found.items()}
        new = {n: xs for n, xs in new.items() if xs}
        if not new:
            return False
        folder = self.path("crit", "deck")
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        for n, xs in new.items():
            with open(os.path.join(folder, f"findings-{n:02d}.md"), "w", encoding="utf-8") as f:
                f.write("REVISE\n" + "".join(f"- motion, in the assembled deck only: {x}\n" for x in xs))
        print("in the deck\n" + self.quick("draw.py", *self.plan(), "--jobs", str(self.a.jobs), "--findings", folder, ok=(0, 1))[1])
        self.mended = sorted(new)
        self.deck_step()
        return True

    def checks(self):
        with open(self.path("deck-state.json"), encoding="utf-8") as f:
            moving = (json.load(f).get("motion") or {}).get("enabled")
        runs = [("gates.py", "deck", "--deck-dir", self.deck)]             # QA and the ambition measure, both recorded
        runs += [("motion_harness.py", self.deck), ("motion_harness.py", self.deck, "--cuts")] if moving else []
        for script, *args in runs:
            flags = [x for x in args if x.startswith("--c")]
            rc, out = self.sh(os.path.join(SCRIPTS, script), *args, ok=range(256))
            if rc and script == "motion_harness.py" and not flags and not self.mended and self.mend(by_slide(out)):
                self.left, self.open = [], set()
                return self.checks()
            if rc:
                self.left.append(f"{script} {' '.join(flags)}".strip() + "\n" + said(out))
                self.open |= set(by_slide(out)) or {s["n"] for s in self.slides()}      # (a finding of no slide's own holds them all)

    def run(self):
        t = time.monotonic()
        for step in STEPS:
            getattr(self, {"deck": "deck_step"}.get(step, step))()
            if step == self.a.until:
                break
        last = {c["n"]: c for c in rows(self.deck, "check")}
        self.left += [f"slide {n:02d}: " + "; ".join(str(x)[:160] for x in (c["found"] + c["errors"])[:4])
                      for n, c in sorted(last.items()) if not c["clean"]]
        words = {}
        for v in rows(self.deck, "verdict"):
            words.update(v["words"])
        if self.a.until in (None, "checks"):
            for s in self.slides():
                n = s["n"]
                if words.get(str(n)) == "PASS" and n not in self.open | set(self.mended) and last.get(n, {}).get("clean"):
                    self.sh(os.path.join(SCRIPTS, "log_slide.py"), "--deck-dir", self.deck, "--n", str(n), "--file", f"{n:02d}-{s['slug']}.html", "--status", "approved")
        by, usd = cost(self.deck)
        print("\nCOST  $" + f"{usd:.2f}" + "  (" + ", ".join(f"{k} {n}× ${v:.2f}" for k, (n, v) in by.items()) + f")  {(time.monotonic() - t) / 60:.1f} min")
        print("CRITIC  " + (f"{sum(w == 'PASS' for w in words.values())} of {len(words)} slides passed" if words else "did not look"))
        again = sorted({int(n) for n in words if words[n] != "PASS"} | set(self.mended))
        if again:
            print("LOOK YOURSELF AT  " + " ".join(f"{n:02d}" for n in again) + "  (repaired after the critic's last look, judged by nobody since)")
        print("LEFT\n- " + "\n- ".join(self.left) if self.left else "CLEAN: every check passes")
        return 1 if self.left else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--model", help="default: the strongest of the adapter")
    ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    ap.add_argument("--looks", type=int, default=2, help="pictures the critic judges of a slide it sends back (default 2)")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--until", choices=STEPS)
    return Daily(ap.parse_args(argv)).run()


if __name__ == "__main__":
    sys.exit(main())
