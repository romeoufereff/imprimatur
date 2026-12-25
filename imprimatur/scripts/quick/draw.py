#!/usr/bin/env python3
"""Draws the slides of a deck with one model call per slide, and scripts for the rest.

The premium flow gives every slide an agent that creates the file, draws, runs the check, looks at
pictures and repairs, in 10 to 30 turns. Here a script does all of that but the drawing:

  1. new_slide.py makes the file from the slide's template;
  2. one call returns the slide's body (scripts/quick/draw-card.md, the deck's shared text and the
     slide's entry in, HTML out). The shared text is the same for every slide, so the first call
     writes it to the cache and the others read it;
  3. `measure` checks it: the same rules as in every other flow, motion from the labels;
  4. what the check or a critic found goes back in a fresh call with the current body and a still.

    draw.py --deck-dir D --shared shared.md --slides slides.json [--model M] [--effort E]
            [--only 3 7] [--jobs 4] [--repairs 1] [--findings DIR] [--json]

slides.json   [{"n": 3, "slug": "benchmark", "title": "…", "template": "11-comparison", "entry": "<markdown>",
                "marks": {"carry": "id", "join": null, "echo": null}}, …]
--findings    repair only: DIR/findings-NN.md, one file per slide a critic sent back

Every slide lives in D/work/NN, a one-slide deck, so slides never wait for each other; the finished
files are left there. D needs what a deck needs (deck-state.json, deck-brief.md, motion-thesis.md),
copied into each. Writes D/quick-log.jsonl: one line per call and per check, with tokens.
Exit 0 when every slide is clean, 1 when one has findings left, 2 when a slide could not be drawn.
"""
import argparse
import concurrent.futures as cf
import glob
import html as entities
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
PLUGIN = os.path.dirname(SCRIPTS)
CARD = os.path.join(HERE, "draw-card.md")
END_BODY = re.compile(r"<!--[^>]*END BODY[^>]*-->")
WORK = "work"             # the fast flow's folder too: a slide of either flow can be repaired by the other
LOCK = threading.Lock()


def find_runner():
    """The command that asks a model one question. $IMPRIMATUR_ONE_CALL, else the one adapter that has it."""
    own = os.environ.get("IMPRIMATUR_ONE_CALL")
    if own:
        return own
    hits = sorted(glob.glob(os.path.join(PLUGIN, "adapters", "*", "one_call.py")))
    return hits[0] if hits else None


def top_model(runner):
    """What a daily run draws with when nobody names a model: the strongest one of the runner's adapter
    (adapter.json → tiers.top). The owner's choice of 2026-12-24: the weaker ones save little and show."""
    try:
        with open(os.path.join(os.path.dirname(runner), "adapter.json"), encoding="utf-8") as f:
            return json.load(f)["tiers"]["top"]
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("quick: no model named, and this runner's adapter names no strongest one: pass --model")


def ask(runner, **req):
    p = subprocess.run([sys.executable, runner], input=json.dumps(req), capture_output=True, text=True)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"ok": False, "error": f"the runner gave no answer (exit {p.returncode}): {p.stderr[-300:]}"}


def log(deck, **k):
    with LOCK, open(os.path.join(deck, "quick-log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": round(time.time(), 1), **k}) + "\n")


def html_of(reply):
    """The HTML in a reply: the fenced block, or the whole reply when it is bare HTML. None otherwise."""
    m = re.search(r"```(?:html)?[ \t]*\n(.*?)\n?```", reply, re.S)
    body = (m.group(1) if m else reply).strip()
    return body if body.startswith("<") and body.endswith(">") else None


def split_slide(html):
    """(before, body, after): the body is what stands between the root's opening tag and the
    template's END BODY mark (or its footer). Raises ValueError when the file has neither."""
    root = re.search(r'<div\b[^>]*\bid="slide"[^>]*>', html)
    end = END_BODY.search(html, root.end() if root else 0)
    if not root or not end:
        raise ValueError("no slide root or no END BODY mark")
    return html[: root.end()], html[root.end(): end.start()], html[end.start():]


FORBIDDEN = (
    (re.compile(r"<\s*(script|style|iframe|link|meta|head|body|html)\b", re.I), "holds a <{0}> tag"),
    (re.compile(r"\bon[a-z]+\s*=", re.I), "holds an event handler"),
    (re.compile(r'\bid\s*=\s*"(slide|page-number)"'), "repeats the element {0}"),
)


def refuse(body):
    """Why a reply cannot go into a slide, or None. The body may draw, not run or replace the frame."""
    for rx, why in FORBIDDEN:
        m = rx.search(body)
        if m:
            return why.format(m.group(1)) if m.groups() else why
    opened, closed = len(re.findall(r"<div\b", body)), len(re.findall(r"</div\s*>", body))
    if opened != closed:
        return f"{opened} <div> opened, {closed} closed"
    return None


def plain(text):
    return re.sub(r"[\W_]+", " ", entities.unescape(re.sub(r"<[^>]*>", " ", str(text or "")))).strip().lower()


def marks_missing(body, marks, title=None):
    """The labels a script needs: parts named once, and the elements shared with another slide; and the approved title, word for word."""
    parts = re.findall(r'data-part="([^"]+)"', body)
    out = ["labels: fewer than 3 data-part"] if len(parts) < 3 else []
    out += [f'labels: data-part "{p}" is used twice' for p in sorted({p for p in parts if parts.count(p) > 1})]
    for kind in ("carry", "join", "echo"):
        want = (marks or {}).get(kind)
        if want and f'data-{kind}="{want}"' not in body:
            out.append(f'data-{kind}="{want}" from the entry is missing')
        if not want and f"data-{kind}=" in body:
            out.append(f"data-{kind} is not in the entry: remove it")
    if title and plain(title) not in plain(body):
        out.append(f'the title is not the entry\'s: "{title}" stands word for word')
    return out


def label_findings(deck, body, s):
    """The slide's words and labels against its entry, by the fast flow's own rule where the deck has a contract
    (one rule for both flows); else what the row of slides.json asks."""
    try:
        import fast_contract
        import fast_deck
        with open(os.path.join(deck, "contract.json"), encoding="utf-8") as f:
            entry = next(e for e in json.load(f)["slides"] if e["n"] == s["n"])
        with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
            moving = bool((json.load(f).get("motion") or {}).get("enabled"))
        rule, story = fast_deck.marks, fast_contract.story_blocks(deck).get(s["n"], "")
    except (ImportError, AttributeError, OSError, StopIteration):
        return marks_missing(body, s.get("marks"), s.get("title"))
    return rule(body, entry, moving, story)


def sizes(pack):
    """The pack's canvas and smallest type size, for the card (the engine's own defaults where it names none)."""
    with open(os.path.join(pack or "", "design-system.json"), encoding="utf-8") as f:
        d = json.load(f)
    box, floor = d.get("canvas") or {}, (d.get("typography") or {}).get("minFontSizePx", 14)
    return {"W": box.get("width", 1920), "H": box.get("height", 1080), "FLOOR": floor}


class Deck:
    def __init__(self, deck, shared, runner, model, effort):
        self.dir, self.runner, self.model, self.effort = os.path.abspath(deck), runner, model, effort
        # the deck's own pack, whatever pack the caller's shell points at
        with open(os.path.join(self.dir, "deck-state.json"), encoding="utf-8") as f:
            pack = json.load(f).get("design_system")
        self.env = {**os.environ, **({"DECK_DESIGN_SYSTEM": pack} if pack else {})}
        with open(CARD, encoding="utf-8") as f:
            card = f.read().rstrip()
        for key, value in sizes(pack).items():
            card = card.replace("{" + key + "}", str(value))
        self.system = card + "\n\n" + shared.strip() + "\n"

    def folder(self, s):
        return os.path.join(self.dir, WORK, f"{s['n']:02d}")

    def file(self, s):
        return os.path.join(self.folder(s), f"{s['n']:02d}-{s['slug']}.html")

    def prepare(self, s):
        """The slide's own folder and its file from the template."""
        w = self.folder(s)
        os.makedirs(w, exist_ok=True)
        for name in ("deck-state.json", "deck-brief.md", "motion-thesis.md", "waivers.json"):
            src = os.path.join(self.dir, name)
            if os.path.isfile(src):
                shutil.copy(src, w)
        if os.path.isdir(os.path.join(self.dir, "assets")):
            shutil.copytree(os.path.join(self.dir, "assets"), os.path.join(w, "assets"), dirs_exist_ok=True)
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "new_slide.py"), "--deck-dir", w, "--force",
                            "--template", s["template"], "--n", str(s["n"]), "--slug", s["slug"]],
                           capture_output=True, text=True, env=self.env)
        if p.returncode:
            raise RuntimeError(f"new_slide.py: {(p.stderr or p.stdout).strip()[-300:]}")
        with open(self.file(s), encoding="utf-8") as f:
            s["_template_body"] = split_slide(f.read())[1].strip()

    def warm(self):
        """Puts the shared text into the cache, so that slides drawn side by side read it instead of each writing it."""
        r = ask(self.runner, model=self.model, effort=self.effort, system=self.system, text="Answer with the word ready.")
        log(self.dir, ev="call", what="warm", ok=r["ok"], model=r.get("model"), usage=r.get("usage"), seconds=r.get("seconds"), error=r.get("error"))
        return r["ok"]

    def call(self, s, what, text, images=()):
        """One call, once more when the reply is unusable. Writes the body into the slide → None or why not."""
        why = None
        for _ in range(2):
            r = ask(self.runner, model=self.model, effort=self.effort, system=self.system,
                    text=text + (f"\n\nYour last answer could not be used: {why}." if why else ""), images=list(images))
            body = html_of(r["text"]) if r["ok"] else None
            why = r.get("error") if not r["ok"] else "no HTML block in it" if not body else refuse(body)
            log(self.dir, ev="call", n=s["n"], what=what, ok=not why, model=r.get("model"), usage=r.get("usage"),
                seconds=r.get("seconds"), error=why)
            if not why:
                self.write(s, body)
                return None
        return why

    def write(self, s, body):
        """Only the body changes. The motion of the body before it goes too: the check plans it again."""
        with open(self.file(s), encoding="utf-8") as f:
            before, _, after = split_slide(f.read())
        tmp = self.file(s) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(before + "\n\n  " + body.strip() + "\n\n  " + after)
        os.replace(tmp, self.file(s))

    def body(self, s):
        with open(self.file(s), encoding="utf-8") as f:
            return split_slide(f.read())[1].strip()

    def draw(self, s):
        return self.call(s, "draw", f"{s['entry'].strip()}\n\n## The template's own body (its frame stays, its content goes)\n"
                                    f"```html\n{s['_template_body']}\n```\n\nDraw slide {s['n']} now.")

    def repair(self, s, findings, look=True):
        still = self.still(s)
        return self.call(s, "repair", f"{s['entry'].strip()}\n\n## Your slide as it stands\n```html\n{self.body(s)}\n```\n\n"
                                      f"## What has to change\n" + "\n".join(f"- {x}" for x in findings)
                         + "\n\nThe picture shows the slide as it stands. Fix exactly these points, keep what works, and answer with the "
                           "whole body again.", [still] if look and os.path.isfile(still) else [])

    def still(self, s):
        return os.path.join(self.folder(s), "look", f"{s['n']:02d}-{s['slug']}-still.png")

    def check(self, s):
        """→ (findings, errors): the labels, the slide gate and `measure`, as in the fast flow. An error is a check
        that did not run: never a pass."""
        w, name, t = self.folder(s), os.path.basename(self.file(s)), time.monotonic()
        found = label_findings(self.dir, self.body(s), s)
        g = subprocess.run([sys.executable, os.path.join(SCRIPTS, "gates.py"), "slide", "--deck-dir", w, "--files", name],
                           capture_output=True, text=True, env=self.env)
        if g.returncode:
            lines = [x.strip() for x in (g.stdout + g.stderr).splitlines() if x.strip() and not x.startswith("PASS")]
            found += ["check slide: " + x[:260] for x in lines[:12]] or [f"check slide: exit {g.returncode} without a word"]
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "measure.py"), "--deck-dir", w, "--files", name, "--plan",
                            "--look", os.path.join(w, "look"), "--no-cache", "--json"], capture_output=True, text=True, env=self.env)
        try:
            r = json.loads(p.stdout[p.stdout.index("{"): p.stdout.rindex("}") + 1])
            found += [x for v in r["slides"].values() for x in v]
            errors, notes = list(r["errors"]), list(r["notes"])
        except (ValueError, KeyError):
            errors, notes = [f"measure.py gave no report (exit {p.returncode}): {(p.stderr or p.stdout)[-400:]}"], []
        log(self.dir, ev="check", n=s["n"], clean=not found and not errors, found=found, errors=errors, notes=notes[:6],
            seconds=round(time.monotonic() - t, 1))
        return found, errors


def short(findings, limit=12, width=300):
    """The findings a repair call gets: each once, cut to a line."""
    out = []
    for f in findings:
        f = " ".join(str(f).split())[:width]
        if f not in out:
            out.append(f)
    return out[:limit] + ([f"and {len(out) - limit} more of the same kinds"] if len(out) > limit else [])


def one_slide(deck, s, repairs, critic=None):
    """→ {"n", "state": clean | findings | failed, "left": [...]}"""
    n = s["n"]
    try:
        if critic is None:
            deck.prepare(s)
            why = deck.draw(s)
        else:
            why = deck.repair(s, critic)
        if why:
            return {"n": n, "state": "failed", "left": [why]}
        found, errors = deck.check(s)
        for _ in range(repairs):
            if errors or not found:
                break
            why = deck.repair(s, short(found))
            if why:
                return {"n": n, "state": "failed", "left": [why]}
            found, errors = deck.check(s)
        return {"n": n, "state": "clean" if not found and not errors else "findings", "left": found + errors}
    except (OSError, RuntimeError, ValueError) as e:
        log(deck.dir, ev="failed", n=n, error=str(e))
        return {"n": n, "state": "failed", "left": [str(e)]}


def critic_findings(folder, n):
    """The lines of findings-NN.md under its verdict word, or None when the critic did not send the slide back."""
    try:
        with open(os.path.join(folder, f"findings-{n:02d}.md"), encoding="utf-8") as f:
            head, _, rest = f.read().strip().partition("\n")
    except OSError:
        return None
    return [x.strip() for x in rest.splitlines() if x.strip()] if head.strip() == "REVISE" else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--shared", required=True)
    ap.add_argument("--slides", required=True)
    ap.add_argument("--model", help="default: the strongest of the adapter")
    ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    ap.add_argument("--only", nargs="+", type=int)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--repairs", type=int, default=1)
    ap.add_argument("--findings")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    runner = find_runner()
    if not runner:
        sys.exit("quick draw: this agent has no one-call runner; set IMPRIMATUR_ONE_CALL to a command that has one")
    with open(a.shared, encoding="utf-8") as f:
        deck = Deck(a.deck_dir, f.read(), runner, a.model or top_model(runner), a.effort)
    with open(a.slides, encoding="utf-8") as f:
        slides = [s for s in json.load(f) if not a.only or s["n"] in a.only]
    critic = {s["n"]: critic_findings(a.findings, s["n"]) for s in slides} if a.findings else {}
    if a.findings:
        slides = [s for s in slides if critic[s["n"]]]
    if not slides:
        print("nothing to draw")
        return 0
    if len(slides) > 1:
        deck.warm()
    with cf.ThreadPoolExecutor(max(1, a.jobs)) as pool:
        rows = list(pool.map(lambda s: one_slide(deck, s, a.repairs, critic.get(s["n"])), slides))
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"{r['n']:02d} {r['state']}" + "".join(f"\n   {x[:200]}" for x in r["left"][:6]))
    return 2 if any(r["state"] == "failed" for r in rows) else 1 if any(r["state"] != "clean" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
