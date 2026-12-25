#!/usr/bin/env python3
"""
The fast flow: one contract, then every slide on its own way, all at once.

    imprimatur fast inputs                      what the contract's author reads, in one print
    imprimatur fast release [--dry]             check contract.json, compile the plan, write the packets, start the builders
    imprimatur fast cast [--go]                 the things several slides show, drawn once: check and show them; --go hands them out
    imprimatur fast wait packet|findings NN     a builder: blocks until it is there, then prints it
    imprimatur fast wait still NN               a slide's critic: blocks until there is a picture to judge
    imprimatur fast check NN [--force]          a builder: every check of the slide in one run; a clean slide is published
    imprimatur fast done NN                     a builder: nothing is owed any more
    imprimatur fast verdict NN --from FILE      a critic: its lines; the word is derived, the builder gets them
    imprimatur fast watch                       the slides published so far as a deck that plays, in work/watch
    imprimatur fast revise --from FILE          after the audits: `## Slide N` sections; each slide is open again for a fresh builder
    imprimatur fast plan                        every slide in: the motion plan of the whole deck
    imprimatur fast status                      where every slide stands; exit 1 while one is open

Each slide is built in a folder of its own, `work/NN/`, and is copied into the deck folder when its
checks pass. So builders cannot overwrite each other, a half-made slide never stands in the deck, and
every check runs on one slide. The agents meet only through files: a builder that needs its critic
waits for the file, the orchestrator is not asked. `work/log.jsonl` records every event.

The rules are the engine's own (gates.py slide, measure.py); nothing here judges a slide. The slides
land in the deck folder as `written`, with the plan files the later steps read (fast_contract.py), so
the whole-deck QA, the audits, assembly, motion, review and the export door run on them unchanged.
"""
import argparse
import contextlib
import fcntl
import hashlib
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
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import blind_crit  # noqa: E402
import deck_offline  # noqa: E402
import ds_config  # noqa: E402
import fast_cast  # noqa: E402
import fast_contract as fc  # noqa: E402
import gates  # noqa: E402

PLUGIN = _paths.plugin_root(__file__)
CLI = os.path.join(PLUGIN, "bin", "imprimatur")
WORK = "work"
WAIT_S = 570              # a shell call may last ten minutes at most
CAP_S = 900               # a builder's slide: past it the slide is published as it stands
NO_CRITIC_S = 300         # a still nobody has picked up by then is judged by the deck's last look
LOST_CRITIC_S = 600       # … and one whose critic took it and never answered
NO_CAST_S = 420           # … and a cast nobody has handed out by then is drawn by each builder from the words
GONE_S = 1800             # a role that hears nothing from the one it waits for stops waiting
ROUNDS = 3                # pictures a critic judges of one slide: the first, and two repairs
SCENE_S = 4.5


class Run:
    """The fast flow of one deck, as its folder tells it."""

    def __init__(self, deck):
        self.deck = os.path.abspath(os.path.expanduser(deck))
        self.work = os.path.join(self.deck, WORK)

    def p(self, *a):
        return os.path.join(self.work, *a)

    def log(self, ev, **k):
        os.makedirs(self.work, exist_ok=True)
        with open(self.p("log.jsonl"), "a", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(json.dumps({"t": round(time.time(), 2), "ev": ev, **k}, ensure_ascii=False) + "\n")

    def events(self, ev=None, n=None):
        try:
            with open(self.p("log.jsonl"), encoding="utf-8") as f:
                rows = [json.loads(l) for l in f if l.endswith("\n")]
        except FileNotFoundError:
            return []
        return [e for e in rows if (ev is None or e["ev"] == ev) and (n is None or e.get("n") == n)]

    def fresh(self, ev, n):
        """Events of slide n since it was last opened for a repair."""
        since = max([e["t"] for e in self.events("reopen", n)] or [0])
        return [e for e in self.events(ev, n) if e["t"] >= since]

    def first(self, ev, n=None):
        got = self.events(ev, n)
        return got[0]["t"] if got else None

    @contextlib.contextmanager
    def lock(self):
        os.makedirs(self.work, exist_ok=True)
        with open(self.p(".lock"), "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def contract(self):
        return fc.load(self.deck)

    def entry(self, n):
        got = [s for s in self.contract()["slides"] if s["n"] == n]
        if not got:
            sys.exit(f"no slide {n} in {fc.CONTRACT}")
        return got[0]

    def home(self, n):
        return self.p(f"{n:02d}")

    def still(self, n, rnd):
        return self.p("crit", f"{n:02d}-r{rnd}.png")

    def verdict(self, n, rnd):
        try:
            with open(self.p("crit", f"{n:02d}-r{rnd}.json"), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None

    def rounds(self, n):
        """(pictures handed to the critic, verdicts back)."""
        return (sum(os.path.isfile(self.still(n, r)) for r in range(1, ROUNDS + 1)),
                sum(self.verdict(n, r) is not None for r in range(1, ROUNDS + 1)))


def unsettled(deck):
    """The slides whose builder has not said `done` (all of the approved story before the release)."""
    run = Run(deck)
    done = {e["n"] for e in run.events("done")}
    try:
        nums = [s["n"] for s in run.contract()["slides"]]
    except (OSError, ValueError, KeyError, TypeError):
        nums = sorted(fc.story_blocks(deck))
    return [n for n in nums if n not in done]


def tool(*argv, pack=None, timeout=900):
    env = dict(os.environ, **({"DECK_DESIGN_SYSTEM": pack} if pack else {}))
    try:
        p = subprocess.run([sys.executable, CLI, *argv], capture_output=True, text=True, env=env, timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return 124, f"imprimatur {argv[0]}: no answer after {timeout} s"


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def deck_title(deck):
    m = re.search(r"(?m)^#\s*Deck Brief\s*[—–-]+\s*(.+)$", read(os.path.join(deck, "deck-brief.md")))
    return m.group(1).strip() if m else os.path.basename(deck)


# ── the contract ─────────────────────────────────────────────────────────────────────────────
def cmd_inputs(run, a):
    for rel in fc.SOURCES:
        text = read(os.path.join(run.deck, rel)).strip()
        if text:
            print(f"##### {rel}\n{text}\n")
    rc, out = tool("pack-brief", "--deck-dir", run.deck)
    print("##### the pack\n" + out.strip())
    return rc


def cmd_release(run, a):
    """Check the contract, compile it, write the packets, let the builders go."""
    if run.events("publish"):
        sys.exit("NOT RELEASED: slides are already built from this contract; a change now is a revision of those slides")
    try:
        d = run.contract()
    except FileNotFoundError:
        sys.exit(f"NOT RELEASED: no {fc.CONTRACT} in {run.deck}")
    except ValueError as e:
        sys.exit(f"NOT RELEASED: {fc.CONTRACT} does not parse: {e}")
    pack = ds_config.find_root(deck_dir=run.deck)
    if not pack:
        sys.exit("NOT RELEASED: no design-system pack in force (imprimatur doctor)")
    stems = {f[:-5] for f in os.listdir(os.path.join(pack, "templates")) if f.endswith(".html")}
    bad = fc.problems(d, run.deck, stems)
    if not bad:
        compile_deck(run, d, str(pack))
        for name, gate in (("plan", gates.gate_plan), ("art", gates.gate_art)):
            r = gate(run.deck)
            if not r["ok"]:
                bad += [f"check {name}: {x}" for x in r["problems"]]
    if bad:
        print("NOT RELEASED\n- " + "\n- ".join(bad[:24]))
        return 1
    asked = fc.questions(d)
    write(run.p("questions.md"), "".join(f"- {q}\n" for q in asked))
    if not a.dry:
        packets(run, d, str(pack))
        with gates._lock(run.deck):
            state = gates.load_state(run.deck) or {}
            state["contract"] = {"released": True, "questions": len(asked)}
            gates._write_json(os.path.join(run.deck, gates.STATE), state)
        run.log("released", slides=len(d["slides"]), questions=len(asked))
    print("THE CONTRACT HOLDS" if a.dry else "RELEASED: the builders have started")
    if d.get("cast") and not a.dry:
        held = sorted({n for on in d["cast"].values() for n in on})
        print(f"DRAW THE CAST NOW: {', '.join(d['cast'])} in {fast_cast.CAST}, then `imprimatur fast cast`. "
              f"The builders of slides {', '.join(map(str, held))} wait for it.")
    for q in asked:
        print("ASK THE OWNER  " + q)
    for s in d["slides"]:
        if s.get("aloud"):
            print(f"SPOKEN, NOT SHOWN  slide {s['n']}: " + " | ".join(map(str, s["aloud"])))
    return 0


def cmd_cast(run, a):
    """The recurring things, drawn once. Without --go: check them and take their picture."""
    names = list(run.contract().get("cast") or {})
    if not names:
        return print("this deck has no cast: nothing to draw")
    if a.show:
        if a.show not in names:
            sys.exit(f"no {a.show} in the cast ({', '.join(names)})")
        until(lambda: run.first("cast") or time.time() - (run.first("released") or time.time()) > NO_CAST_S, a.seconds)
        text = fast_cast.section(fast_cast.parse(read(os.path.join(run.deck, fast_cast.CAST)), [a.show])[0], [a.show]) if run.first("cast") else ""
        return print(text or f"{a.show} is not drawn: draw it from the visual system")
    if not run.first("released"):
        sys.exit("release the contract first: the slides without a cast start while you draw")
    if run.first("cast"):
        return print("the cast is handed out: the builders are drawing with it")
    got, bad = fast_cast.parse(read(os.path.join(run.deck, fast_cast.CAST)), names)
    if bad and not (a.go and run.events("cast-sheet")):
        print("THE CAST DOES NOT HOLD\n- " + "\n- ".join(bad))
        return 1
    if a.go:
        run.log("cast", names=[n for n in names if n in got])
        return print("HANDED OUT: " + (", ".join(n for n in names if n in got) or "nothing; each builder draws it from the visual system"))
    png = run.p("cast.png")
    fast_cast.sheet(got, png)
    run.log("cast-sheet")
    print(f"{png}\nLook at it once, large and small, as someone without a label: is each thing named in one second, does every line end on "
          "another shape, does it stand on its ground? Correct what is not, then `imprimatur fast cast --go`.")
    return 0


def cast_ready(run, n):
    """A slide that shows none of the cast never waits for it; the others wait until it is handed out, or too late."""
    return not fast_cast.on_slide(run.contract(), n) or run.first("cast") or time.time() - run.first("released") > NO_CAST_S


def compile_deck(run, d, pack):
    title, deck = deck_title(run.deck), run.deck
    with gates._lock(deck):
        state = gates.load_state(deck) or {}
        state["design_system"], state["flow"] = pack, "daily" if state.get("flow") == "daily" else "fast"
        state["slides"] = [{"n": s["n"], "file": fc.file_name(s), "title": s["title"], "template": s["template"],
                            "visual": s.get("visual", "bespoke"), "status": "pending"} for s in d["slides"]]
        if d.get("breathers"):
            state["breathers"] = d["breathers"]
        gates._write_json(os.path.join(deck, gates.STATE), state)
    write(os.path.join(deck, "narrative-outline.md"), fc.outline(d, title))
    write(os.path.join(deck, "design-decisions.md"), fc.decisions(d, title, read(os.path.join(deck, "design-decisions.md"))))
    write(os.path.join(deck, gates.ART), fc.art_direction(d, title, gates.ART_MAX))
    if gates.motion_enabled(state):
        write(os.path.join(deck, "motion-thesis.md"), fc.thesis(d, title))


def packets(run, d, pack):
    """One folder per slide: a deck of its own, with the packet its builder reads."""
    S, by = d["slides"], {s["n"]: s for s in d["slides"]}
    state = gates.load_state(run.deck) or {}
    moving = gates.motion_enabled(state)
    own = {k: v for k, v in state.items() if k not in ("gates", "review")}
    story, brief = fc.story_blocks(run.deck), tool("pack-brief", "--deck-dir", run.deck, "--no-templates")[1].strip()
    cards = {}
    for s in S:
        home = run.home(s["n"])
        os.makedirs(os.path.join(home, "assets"), exist_ok=True)
        write(os.path.join(home, gates.STATE), json.dumps(own, indent=1, ensure_ascii=False))
        for rel in ("deck-brief.md", "motion-thesis.md", "waivers.json", "deck-overrides.html"):
            if os.path.isfile(os.path.join(run.deck, rel)):
                shutil.copy(os.path.join(run.deck, rel), home)
        for sub in ("assets", "fonts"):
            if os.path.isdir(os.path.join(run.deck, sub)):
                shutil.copytree(os.path.join(run.deck, sub), os.path.join(home, sub), dirs_exist_ok=True)
        for part in (["labels"] + (["scene"] if s["scene"] == "agent" else [])) if moving else []:
            if part not in cards:
                rc, out = tool("motion-card", "--part", part, "--deck-dir", home)
                if rc:
                    sys.exit("NOT RELEASED: motion card: " + out[-400:])
                cards[part] = out.strip()
        write(os.path.join(home, "packet.md"), packet(d, s, by, story.get(s["n"]), brief, cards, moving))
    os.makedirs(run.p("crit"), exist_ok=True)


def packet(d, s, by, story, brief, cards, moving):
    last = max(by)
    mates = [(k, (s.get(k) or {}).get(side)) for k in ("carry", "join") for side in ("from", "to")]
    mates += [("echo", {1: last, last: 1}.get(s["n"]))] if s.get("echo") else []
    shared = [f"### {o} · {by[o]['title']} (shares your {k})\nBox there: {(by[o].get(k) or {}).get('box')}\n{by[o]['concept']}"
              for k, o in mates if o in by]
    names = [f"- {k}: {', '.join(map(str, v))}" for k, v in (d.get("counts") or {}).items() if not isinstance(v, str)]
    out = [f"# Slide {s['n']} · {fc.file_name(s)}", "## Your entry\n```json\n" + json.dumps(s, ensure_ascii=False, indent=1) + "\n```"]
    if story:
        out.append("## The owner's story for this slide (words approved)\n" + story)
    out.append(f"## Visual system of the deck\nMotif: {d['motif']}\nParts: {d.get('parts', '')}\n\n{d['system']}")
    if names:
        out.append("## Counted things and their names\n" + "\n".join(names))
    if shared:
        out.append("## The slide you share an element with: draw that element exactly alike\n" + "\n".join(shared))
    out.append("## The other slides (do not repeat their picture)\n" + "\n".join(
        f"- {x['n']}: {x['title']} — {x['concept'].split('. ')[0]}." for x in by.values() if x["n"] != s["n"]))
    out.append("## Pack\n" + brief)
    out += [cards[k] for k in ("labels", "scene") if k in cards and (k == "labels" or s["scene"] == "agent")] if moving else [
        "## Motion\nThis deck has none: no `data-part`, no scene."]
    return "\n\n".join(out) + "\n"


# ── waiting ──────────────────────────────────────────────────────────────────────────────────
def until(f, seconds=None):
    end = time.time() + (WAIT_S if seconds is None else seconds)
    while time.time() < end:
        got = f()
        if got:
            return got
        time.sleep(0.5)
    print("STILL WAITING: run the same command again")
    return None


def cmd_wait(run, a):
    n = a.n
    if a.what == "packet":
        if not run.events("waiting", n):
            run.log("waiting", n=n)
        if until(lambda: (run.first("released") and cast_ready(run, n)) or (not run.first("released") and time.time() - run.first("waiting", n) > GONE_S and "gone"), a.seconds) == "gone":
            print("NOT RELEASED after half an hour: report that, and stop.")
        elif run.first("released") and cast_ready(run, n):
            run.log("start", n=n)
            print(read(os.path.join(run.home(n), "packet.md")))
            names = fast_cast.on_slide(run.contract(), n) if run.first("cast") else []
            if run.events("reopen", n):
                print(REPAIR.format(home=run.home(n)) + read(os.path.join(run.home(n), "repair.md")))
            more = [k for k in run.contract().get("cast") or {} if k not in fast_cast.on_slide(run.contract(), n)
                    and re.search(rf"\b{re.escape(k.replace('-', ' '))}s?\b", json.dumps(run.entry(n)).replace("-", " "), re.I)]
            if more:
                print(f"## If your slide shows a {' or a '.join(more)}: the deck has a drawing of it\n`imprimatur fast cast --show {more[0]} --deck-dir "
                      f"{run.deck}` prints it. Place that one, do not draw your own.\n")
            print(fast_cast.section(fast_cast.parse(read(os.path.join(run.deck, fast_cast.CAST)), names)[0], names))
    elif a.what == "findings":
        sent, _ = run.rounds(n)
        if run.events("reopen", n):
            return print("A REPAIR has no critic of its own: a fresh one looks at the deck afterwards. A clean check, then `imprimatur fast done`.")
        if not sent:
            sys.exit("the critic has no picture yet: `imprimatur fast check` sends the first one without a static fault")

        def back():
            v = run.verdict(n, sent)
            waited = time.time() - run.events("still", n)[-1]["t"]
            taken = any(e.get("round") == sent for e in run.events("critic", n))
            return v or ("alone" if waited > (LOST_CRITIC_S if taken else NO_CRITIC_S) else None)
        v = until(back, a.seconds)
        if v == "alone":
            run.log("uncritiqued", n=n)
            print("NO CRITIC answered for this slide: the deck's last look will judge it. Finish it by your own eye, then `imprimatur fast done`.")
        elif v:
            print(findings_text(v))
    else:
        _, judged = run.rounds(n)
        if closed(run, n):
            return print(f"CLOSED: nothing more to judge on slide {n:02d}. Report and stop.")
        run.log("critic", n=n, round=judged + 1)
        png = run.still(n, judged + 1)
        def seen():
            heard = [e["t"] for e in run.events(n=n) if e["ev"] != "critic"] + [run.first("released") or run.events("critic", n)[0]["t"]]
            return (os.path.isfile(png) and "still") or ((closed(run, n) or time.time() - max(heard) > GONE_S) and "closed")
        got = until(seen, a.seconds)
        if got == "closed":
            print(f"CLOSED: nothing more to judge on slide {n:02d}. Report and stop.")
        elif got:
            print(png)
            before = run.verdict(n, judged) if judged else None
            if before:
                print(f"RECHECK (round {judged + 1}). Your earlier findings:")
                for f in before["open"]:
                    print(f"  {f['id']} {f['sev']} {f['text']}")


def closed(run, n):
    sent, judged = run.rounds(n)
    last = run.verdict(n, judged) if judged else None
    return bool(run.events("done", n) or run.events("reopen", n)) or bool(last and (last["word"] == "PASS" or judged >= ROUNDS))


# ── the critic's word ────────────────────────────────────────────────────────────────────────
def judge(text, n, rnd, before):
    """(verdict dict, what is wrong with the lines). The word is derived, never the critic's own:
    REVISE while a major finding stands, the ambition is under 7 or missing, or a repair broke something."""
    r = blind_crit.parse_report(text)
    s = r["slides"].get(n)
    if not s or (not s["recapture"] and (not s["says"] or s["ambition"] is None)):
        return None, f'write one line "{n:02d} | says: … | eye: … | ambition: N" for this slide'
    old = {f["id"]: f for f in (before or {}).get("open", [])}
    missing = sorted(set(old) - set(r["scores"]))
    if missing:
        return None, f"score {', '.join(missing)}: resolved, partial or unresolved, one line each"
    still = [dict(f, state=r["scores"][i][0], text=r["scores"][i][1] or f["text"]) for i, f in old.items() if r["scores"][i][0] != "resolved"]
    fresh = [(sev, t) for sev, t in s["findings"]] + [(sev, t) for k, sev, t in r["regressions"] if k == n]
    top = max([int(i[1:]) for i in old] + [(before or {}).get("last", 0)] + [0])
    found = still + [{"id": f"F{top + i}", "sev": sev, "text": t, "state": "new"} for i, (sev, t) in enumerate(fresh, 1)]
    if s["ambition"] is not None and s["ambition"] < 7 and not any(f["sev"] == "M" for f in found):
        found.append({"id": f"F{top + len(fresh) + 1}", "sev": "M", "text": "a template filled in: draw something made for this message", "state": "new"})
    revise = bool(s["recapture"]) or any(f["sev"] == "M" for f in found)
    return {"n": n, "round": rnd, "word": "REVISE" if revise else "PASS", "says": s["says"], "eye": s["eye"], "ambition": s["ambition"],
            "recapture": s["recapture"], "open": found, "last": max([int(f["id"][1:]) for f in found] + [top])}, None


def findings_text(v):
    out = [f"{v['word']} · slide {v['n']:02d} · round {v['round']} · ambition {v['ambition']}",
           f"A stranger reads it as: {v['says']}", f"The eye lands on: {v['eye']}"]
    if v["recapture"]:
        out.append(f"The picture itself is broken: {v['recapture']}")
    out += [f"  {f['id']} {'MUST' if f['sev'] == 'M' else 'may'} {f['text']}" + (f" ({f['state']})" if f["state"] != "new" else "") for f in v["open"]]
    if v["word"] == "PASS":
        out.append("Nothing is owed. Take a `may` only where it costs one small edit, then `imprimatur fast done`.")
    elif v["round"] >= ROUNDS:
        out.append("That was the last round for this slide: repair what you can, check it, then `imprimatur fast done`. The deck's last look judges it.")
    else:
        out.append("Repair every MUST so that a stranger sees the difference, then `imprimatur fast check`: the same critic looks again.")
    return "\n".join(out)


def cmd_verdict(run, a):
    n = a.n
    text = sys.stdin.read() if a.source == "-" else read(a.source)
    sent, judged = run.rounds(n)
    if sent <= judged:
        sys.exit(f"no picture of slide {n:02d} is waiting for a verdict")
    v, wrong = judge(text, n, judged + 1, run.verdict(n, judged) if judged else None)
    if wrong:
        print("NOT SENT: " + wrong)
        return 1
    write(run.p("crit", f"{n:02d}-r{judged + 1}.json"), json.dumps(v, indent=1, ensure_ascii=False))
    run.log("verdict", n=n, round=judged + 1, word=v["word"], ambition=v["ambition"], majors=sum(f["sev"] == "M" for f in v["open"]))
    print(f"SENT: {v['word']}. " + (f"Report and stop." if closed(run, n) else f"Next: imprimatur fast wait still {n}"))
    return 0


# ── one slide's check ────────────────────────────────────────────────────────────────────────
def marks(html, s, moving, story=""):
    """What the entry promised and the slide does not carry (or carries without being asked)."""
    out = []
    if moving:
        parts = re.findall(r'data-part="([^"]+)"', html)
        if len(parts) < 3:
            out.append("labels: fewer than 3 data-part")
        out += [f'labels: data-part "{x}" is used twice' for x in sorted({q for q in parts if parts.count(q) > 1})]
    if fc._plain(s["title"]) not in fc._plain(entities.unescape(re.sub(r"<[^>]*>", " ", html))):
        out.append(f'the title is not the entry\'s: "{s["title"]}" stands word for word')
    shown = fc._content(entities.unescape(re.sub(r"<[^>]*>", " ", html)))
    theirs = fc._content(story)
    for words, _ in fc.copy_items(s):
        for piece in re.split(r" · |\n", str(words)):
            c = fc._content(piece)
            if len(c) > 1 and c <= theirs and not c <= shown:                # the owner's words; a label of the author's may go
                out.append(f'the owner\'s words are not on the slide: "{piece[:140]}"')
    for k in ("carry", "join", "echo"):
        e = s.get(k)
        if e and moving and f'data-{k}="{e["id"]}"' not in html:
            out.append(f'missing data-{k}="{e["id"]}" from your entry')
        if not e and f"data-{k}=" in html:
            out.append(f"data-{k} is not in your entry: remove it")
    return out


def cmd_check(run, a):
    n, s = a.n, run.entry(a.n)
    home, name = run.home(n), fc.file_name(s)
    path = os.path.join(home, name)
    if not os.path.isfile(path):
        sys.exit(f"{name} does not exist yet: create it with new_slide.py first")
    moving = gates.motion_enabled(gates.load_state(home) or {})
    since = (run.fresh("start", n) or [{"t": time.time()}])[0]["t"]
    began = time.time()
    scene = os.path.join(home, "motion", f"director-{n:02d}.json")
    if a.force and os.path.isfile(scene):                          # past the cap the script's own scene plays
        os.replace(scene, scene + ".dropped")
    rules = []
    th = threading.Thread(target=lambda: rules.append(tool("check", "slide", "--deck-dir", home, "--files", name)))
    th.start()
    rc, out = tool("measure", "--deck-dir", home, "--files", name, *(["--plan"] if moving else []), "--look", os.path.join(home, "look"), "--json")
    th.join()
    try:
        r = json.loads(out[out.index("{"):out.rindex("}") + 1])
    except ValueError:
        run.log("check", n=n, ok=False, dur=round(time.time() - began, 1), errors=1)
        print("NOT CHECKED: measure gave no report\n" + out[-700:])
        return 2
    found = [x[:300] for v in r["slides"].values() for x in v]
    motion = [x for x in found if x.startswith(("motion:", "static: motion"))]
    still = [x for x in found if x not in motion] + marks(read(path), s, moving, fc.story_blocks(run.deck).get(n, ""))
    if rules[0][0]:
        still += ["check slide: " + l.strip()[:260] for l in rules[0][1].splitlines() if l.strip() and not l.startswith("PASS")][:12]
    errors, bad = [x[:500] for x in r["errors"]], still + motion
    ok = not bad and not errors
    png, strip = (os.path.join(home, "look", f"{name[:-5]}-{k}.png") for k in ("still", "strip"))
    said = []
    if os.path.isfile(png) and (not still or a.force) and hand_in(run, n, png, ok or a.force):
        said.append(f"the critic has the picture: imprimatur fast wait findings {n}")
    if ok or (a.force and os.path.isfile(png)):
        publish(run, n, s, home, name, ok)
        said.insert(0, "PUBLISHED")
    clock = time.time() - since
    run.log("check", n=n, ok=ok, dur=round(time.time() - began, 1), at=round(clock), still=len(still), motion=len(motion),
            errors=len(errors), seconds=r["seconds"], scene="agent" if os.path.isfile(scene) else "labels")
    print(f"{'OK' if ok else 'NOT YET'} · slide {n:02d} · clock {int(clock // 60)}:{int(clock % 60):02d} of {CAP_S // 60}:00")
    print("\n".join(bad[:16] + ["not checked: " + e for e in errors] + ["note " + x[:240] for x in r["notes"] if "(alone)" not in x][:4] + said))
    print("pictures (look at both, once): " + " ".join(x for x in (png, strip) if os.path.isfile(x)))
    if not ok and clock > CAP_S and not a.force:
        print(f"PAST THE CAP: run `imprimatur fast check {n} --force` now, and move on.")
    return 0 if ok or a.force else 1


def hand_in(run, n, png, clean):
    """The picture goes to the critic: the first one without a static fault, then each clean repair it is waiting for."""
    sent, judged = run.rounds(n)
    if sent > judged or closed(run, n) or sent >= ROUNDS or (sent and not clean):
        return False
    if sent and sha(png) == sha(run.still(n, sent)):
        return False                                               # nothing changed that a critic could see
    os.makedirs(run.p("crit"), exist_ok=True)
    tmp = run.still(n, sent + 1) + ".tmp"
    shutil.copy(png, tmp)
    os.replace(tmp, run.still(n, sent + 1))
    run.log("still", n=n, round=sent + 1)
    return True


def publish(run, n, s, home, name, clean):
    """The slide, its scene and what it brought along, into the deck folder; its row in the log."""
    with run.lock():
        shutil.copy(os.path.join(home, name), run.deck)
        for sub in ("assets", "fonts"):
            src, dst = os.path.join(home, sub), os.path.join(run.deck, sub)
            for f in os.listdir(src) if os.path.isdir(src) else []:
                if os.path.isfile(os.path.join(src, f)) and not os.path.exists(os.path.join(dst, f)):
                    os.makedirs(dst, exist_ok=True)
                    shutil.copy(os.path.join(src, f), dst)
        mine, theirs = (os.path.join(d, "motion", f"director-{n:02d}.json") for d in (home, run.deck))
        if os.path.isfile(mine):
            os.makedirs(os.path.dirname(theirs), exist_ok=True)
            shutil.copy(mine, theirs)
        elif os.path.isfile(theirs):
            os.remove(theirs)
    rc, out = tool("log", "--deck-dir", run.deck, "--n", str(n), "--file", name, "--template", s["template"], "--visual", s.get("visual", "bespoke"),
                   "--focal", fc._line(s["eye"].split("→")[0])[:80], "--title", s["title"], "--status", "revised" if run.events("reopen", n) else "written")
    if rc:
        sys.exit("the slide is in the deck folder, but its log row is not: " + out[-300:])
    run.log("publish", n=n, clean=clean, src=sha(os.path.join(home, name)))


def cmd_done(run, a):
    n = a.n
    name, pub = fc.file_name(run.entry(n)), run.fresh("publish", n)
    if not pub:
        sys.exit(f"nothing is published yet: imprimatur fast check {n}")
    if pub[-1]["src"] != sha(os.path.join(run.home(n), name)):
        sys.exit(f"the slide changed after it was published: imprimatur fast check {n}")
    sent, judged = run.rounds(n)
    if sent > judged and not run.events("uncritiqued", n) and not run.events("reopen", n) and not a.force:
        sys.exit(f"the critic is looking at it: imprimatur fast wait findings {n}")
    v = run.verdict(n, judged) if judged else None
    if v and v["word"] == "REVISE" and judged < ROUNDS and not a.force and not run.events("reopen", n):
        sys.exit(f"the critic's MUST findings stand and no repaired picture reached it: repair, then imprimatur fast check {n}")
    run.log("done", n=n, word=v["word"] if v else None, clean=pub[-1]["clean"])
    print(f"DONE · slide {n:02d}: report and stop.")
    return 0


# ── the deck ─────────────────────────────────────────────────────────────────────────────────
def cmd_status(run, a):
    if not run.first("released"):
        print("not released yet: the contract is being written")
        return 1
    zero, late, notes = run.first("released"), [], []
    for s in run.contract()["slides"]:
        n = s["n"]
        pub, done = run.fresh("publish", n), run.fresh("done", n)
        _, judged = run.rounds(n)
        v = run.verdict(n, judged) if judged else None
        if not (pub and done):
            late.append(n)
        if pub and not pub[-1]["clean"]:
            notes.append(f"slide {n:02d} was published past the cap with open findings: check deck names them")
        if v and v["word"] == "REVISE" and done and not run.events("reopen", n):
            notes.append(f"slide {n:02d}: the critic's last word is REVISE: " + "; ".join(f["text"] for f in v["open"] if f["sev"] == "M")[:200])
        if pub and not v and done:
            notes.append(f"slide {n:02d} had no critic: the deck's last look judges it")
        print(f"{n:02d}  " + (f"published {(pub[0]['t'] - zero) / 60:5.1f} min" if pub else "in work            ")
              + f"  checks {len(run.events('check', n))}  critic {v['word'] + ' ' + str(v['ambition']) if v else '-'} ({judged})"
              + ("  done" if done else ""))
    for x in notes:
        print("note  " + x)
    for q in read(run.p("questions.md")).splitlines():
        print("ASK THE OWNER  " + q[2:])
    print("STATUS: " + (f"{len(late)} slide(s) still open: {', '.join(map(str, late))} (a builder that ended without `done`: "
                        "start it again; if its slide is published, imprimatur fast done N --force)" if late else "every slide is in the deck"))
    return 1 if late else 0


def cmd_plan(run, a):
    """The motion plan of the whole deck, once every slide is in: the builders planned one slide each,
    so the elements that travel between two slides and the runtime beside the slides come from here."""
    if not gates.motion_enabled(gates.load_state(run.deck) or {}):
        print("a deck without motion: nothing to plan")
        return 0
    with run.lock():
        rc, text = tool("choreograph", "--deck-dir", run.deck)
    print(text.strip()[-1500:])
    return rc


REPAIR = """## A repair: the slide exists, you open it again

It stands in {home} as the deck has it now. Create nothing. Change what this list names, in one or two edits, and leave the rest as
it is; then one clean check, `done`, report. Your entry above still holds, the owner's words first.

"""


def take_out(run, name, dst):
    """The deck's slide, copied out in its working form. A slide of an assembled deck links the stylesheet compiled into the
    deck's `vendor/`: taken out alone it had no style at all, and one compiled earlier lacks what a repair adds (2026-12-24)."""
    write(os.path.join(dst, name), deck_offline.to_cdn(read(os.path.join(run.deck, name))))
    if os.path.isdir(os.path.join(run.deck, "vendor")):            # its motion runtime stays where the slide looks for it
        shutil.copytree(os.path.join(run.deck, "vendor"), os.path.join(dst, "vendor"), dirs_exist_ok=True)


def cmd_revise(run, a):
    """The merged list of a revision round, one section per slide: every named slide is open again, for a fresh builder each."""
    text = sys.stdin.read() if a.source == "-" else read(os.path.expanduser(a.source))
    parts = re.split(r"(?m)^#{1,4}\s*slide\s+(\d+)\b[^\n]*\n", text, flags=re.I)
    todo = {}
    for n, body in zip(parts[1::2], parts[2::2]):
        if body.strip():
            todo[int(n)] = (todo.get(int(n), "") + "\n" + body.strip()).strip()
    known = {s["n"]: s for s in run.contract()["slides"]}
    if not todo or not set(todo) <= set(known):
        sys.exit("NOTHING OPENED: a heading `## Slide N` and its fixes for each slide" + (f"; there is no slide {sorted(set(todo) - set(known))[0]}" if todo else ""))
    late = [n for n in todo if not run.fresh("done", n)]
    if late:
        sys.exit(f"NOTHING OPENED: slide(s) {', '.join(map(str, late))} still open from before (imprimatur fast status)")
    for n, body in sorted(todo.items()):
        home, name, scene = run.home(n), fc.file_name(known[n]), os.path.join("motion", f"director-{n:02d}.json")
        with run.lock():                                           # the deck's slide is the one that was audited and may have been fixed by script
            take_out(run, name, home)
            if os.path.isfile(os.path.join(run.deck, scene)):
                os.makedirs(os.path.join(home, "motion"), exist_ok=True)
                shutil.copy(os.path.join(run.deck, scene), os.path.join(home, scene))
        write(os.path.join(home, "repair.md"), body + "\n")
        run.log("reopen", n=n)
    print(f"OPEN AGAIN: {', '.join(map(str, sorted(todo)))}. Start one fresh slide-builder for each now, in one message (`Slide: N`), no critic. "
          "When they have reported: imprimatur run 4f, " + ("imprimatur assemble (the deck was assembled already), " if deck_offline.is_offline_deck(run.deck) else "")
          + "then the re-check of step 6.")
    return 0


def cmd_watch(run, a):
    """The published slides as a deck that plays, beside the deck folder's own files."""
    out = run.p("watch")
    have = []
    with run.lock():
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(os.path.join(out, "motion"))
        state = gates.load_state(run.deck) or {}
        for s in state.get("slides", []):
            if os.path.isfile(os.path.join(run.deck, s["file"])):
                take_out(run, s["file"], out)
                m = os.path.join(run.deck, "motion", f"director-{s['n']:02d}.json")
                if os.path.isfile(m):
                    shutil.copy(m, os.path.join(out, "motion"))
                have.append(s)
        for rel in ("deck-brief.md", "motion-thesis.md", "waivers.json"):
            if os.path.isfile(os.path.join(run.deck, rel)):
                shutil.copy(os.path.join(run.deck, rel), out)
        for sub in ("assets", "fonts"):
            if os.path.isdir(os.path.join(run.deck, sub)):
                shutil.copytree(os.path.join(run.deck, sub), os.path.join(out, sub))
    if not have:
        print("no slide is published yet")
        return 1
    write(os.path.join(out, gates.STATE), json.dumps({**{k: v for k, v in state.items() if k != "gates"}, "slides": have}, indent=1, ensure_ascii=False))
    if gates.motion_enabled(state):
        rc, text = tool("choreograph", "--deck-dir", out)
        if rc:
            print("the motion plan failed; the slides play as they are: " + text[-300:])
    rc, text = tool("assemble", "--deck-dir", out, "--title", deck_title(run.deck))
    if rc:
        print(text[-600:])
        return rc
    total = len(state.get("slides", []))
    run.log("watch", slides=len(have))
    print(f"{len(have)} of {total} slides: {os.path.join(out, 'index.html')}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur fast", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck-dir", default=os.environ.get("DECK") or ".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("inputs", "status", "plan", "watch"):
        sub.add_parser(name)
    sub.add_parser("release").add_argument("--dry", action="store_true", help="check and compile only")
    c = sub.add_parser("cast")
    c.add_argument("--go", action="store_true", help="hand the drawings to the builders")
    c.add_argument("--show", metavar="NAME", help="print one of them, for a slide that shows it after all")
    c.add_argument("--seconds", type=float)
    w = sub.add_parser("wait")
    w.add_argument("what", choices=("packet", "findings", "still"))
    w.add_argument("n", type=int)
    w.add_argument("--seconds", type=float, help="give up after this long (default 570)")
    for name in ("check", "done"):
        c = sub.add_parser(name)
        c.add_argument("n", type=int)
        c.add_argument("--force", action="store_true", help="past the cap: publish it as it stands")
    sub.add_parser("revise").add_argument("--from", dest="source", default="-", help="the merged list (a file, or - for stdin)")
    v = sub.add_parser("verdict")
    v.add_argument("n", type=int)
    v.add_argument("--from", dest="source", default="-", help="the critic's lines (a file, or - for stdin)")
    a = ap.parse_args(argv)
    if not os.path.isdir(os.path.expanduser(a.deck_dir)):
        print(f"no such deck folder: {a.deck_dir}", file=sys.stderr)
        return 2
    return {"inputs": cmd_inputs, "release": cmd_release, "cast": cmd_cast, "wait": cmd_wait, "check": cmd_check, "done": cmd_done,
            "verdict": cmd_verdict, "status": cmd_status, "plan": cmd_plan, "revise": cmd_revise, "watch": cmd_watch}[a.cmd](Run(a.deck_dir), a) or 0


if __name__ == "__main__":
    sys.exit(main())
