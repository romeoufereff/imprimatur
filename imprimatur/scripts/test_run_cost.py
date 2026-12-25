#!/usr/bin/env python3
"""What keeps a long run cheap: servers that end with the acceptance (deck_server.py, and the
review page's server through it) and the motion guide that prints only what a deck needs
(motion_guide.py).  No browser, no agent.   Usage:  python3 scripts/test_run_cost.py"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import deck_server  # noqa: E402
import motion_guide  # noqa: E402

PLUGIN = os.path.dirname(HERE)
PACK = os.path.join(os.path.dirname(PLUGIN), "packs", "acme")
if not os.path.isdir(PACK):          # a published copy ships ACME as the default pack
    PACK = os.path.join(PLUGIN, "design-system")
LONG = 60               # seconds a loaded machine may take for what needs a few
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-300:]}"))


def put(deck, name, text):
    with open(os.path.join(deck, name), "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text))


def servers(tmp):
    deck = os.path.join(tmp, "deck")
    os.makedirs(deck)
    cli = [sys.executable, os.path.join(PLUGIN, "bin", "imprimatur"), "preview", "--deck-dir", deck]
    p = subprocess.run(cli, capture_output=True, text=True)
    check("preview: a folder with no index.html is refused with the command to run",
          p.returncode == 2 and "run 7" in p.stderr, p.stderr)
    put(deck, "index.html", "<p>hello</p>")
    put(deck, "deck-state.json", {"review": {"offered": True}})
    said = []
    httpd = deck_server.open_server(deck, 18934)
    other = deck_server.open_server(deck, httpd.server_address[1])
    check("preview: a taken port moves on to the next free one",
          other.server_address[1] != httpd.server_address[1])
    other.server_close()
    deck_server.stop_when_accepted(httpd, deck, every=0.05, say=lambda t, **k: said.append(t))
    t = threading.Thread(target=lambda: httpd.serve_forever(poll_interval=0.05), daemon=True)
    t.start()
    body = urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/index.html", timeout=LONG).read()
    put(deck, "deck-state.json", "{ half a fi")                       # mid-write
    time.sleep(0.4)
    check("preview: serves the deck, and an unreadable state file does not stop it",
          b"hello" in body and t.is_alive() and not said)
    put(deck, "deck-state.json", {"review": {"offered": True, "accepted": True}})
    t.join(LONG)
    check("preview: the acceptance on record stops the server, saying so", not t.is_alive() and len(said) == 1, said)
    httpd.server_close()
    again = deck_server.open_server(deck, 18934)
    deck_server.stop_when_accepted(again, deck, every=0.05, say=lambda t, **k: said.append(t))
    t = threading.Thread(target=lambda: again.serve_forever(poll_interval=0.05), daemon=True)
    t.start()
    time.sleep(0.5)
    check("preview: started on an accepted deck, it stays up", t.is_alive() and len(said) == 1)
    again.shutdown()
    again.server_close()
    src = open(os.path.join(PLUGIN, "skills", "deck-review", "scripts", "build_review.py"), encoding="utf-8").read()
    check("review page: its server ends the same way", "stop_when_accepted(httpd" in src)


def guide(tmp):
    deck = os.path.join(tmp, "plain")
    os.makedirs(deck)
    put(deck, "narrative-outline.md", "SLIDE 1\nVisual: diagram\n")
    put(deck, "motion-thesis.md", "Carry: none\n")
    text = open(motion_guide.GUIDE, encoding="utf-8").read()
    titles = [t for t, _ in motion_guide.sections(text)]
    known = motion_guide.ALWAYS + ["Charts — ", "Charts a library draws", "An element that travels across the cut", "Levels"]
    check("guide: every section it can ask for exists in motion.md",
          all(any(t.startswith(k) for t in titles) for k in known), [k for k in known if not any(t.startswith(k) for t in titles)])

    def run(*a):
        return subprocess.run([sys.executable, os.path.join(HERE, "motion_guide.py"), *a], capture_output=True, text=True)
    plain = run("--deck-dir", deck).stdout
    check("guide: a deck with no chart, carry or cinematic level gets the common sections, under half of motion.md",
          "## Vocabulary and variety" in plain and "Story recipes" in plain and len(plain) < len(text) / 2
          and "\n## Charts — " not in plain and "\n### Charts a library" not in plain, len(plain))
    put(deck, "narrative-outline.md", "SLIDE 1\nVisual: chart (line)\n")
    put(deck, "motion-thesis.md", "Carry: 1 -> 2 the clock\n")
    rich = motion_guide.needed(deck)
    check("guide: a chart in the outline and a carry in the thesis bring their sections",
          "Charts — " in rich and any(n.startswith("An element that travels") for n in rich), rich)
    one = run("--section", "Charts — ")
    check("guide: --section prints one section whole, as motion.md has it",
          one.returncode == 0 and one.stdout.strip() and one.stdout.strip().splitlines()[0] in text, one.stdout[:200] + one.stderr)
    import choreograph
    sizes = {}
    for who in choreograph.PERSONALITIES:
        ds = os.path.join(deck, f"pack-{who}")
        shutil.copytree(PACK, ds, ignore=shutil.ignore_patterns("fonts", "assets", "seeds", "examples"))
        path = os.path.join(ds, "design-system.json")
        m = json.load(open(path, encoding="utf-8"))
        m["motion"] = {**(m.get("motion") or {}), "personality": who}
        json.dump(m, open(path, "w", encoding="utf-8"))
        env = dict(os.environ, DECK_DESIGN_SYSTEM=ds)
        r = subprocess.run([sys.executable, os.path.join(HERE, "motion_guide.py"), "--deck-dir", deck, "--card"], capture_output=True, text=True, env=env)
        lang = choreograph.language_of(m["motion"])
        sizes[who] = len(r.stdout)
        check(f"card: {who} — its own words, ease and beat, nothing left to fill in",
              r.returncode == 0 and f"This deck: {who}" in r.stdout and lang["ease"] in r.stdout and motion_guide.CHARACTER[who] in r.stdout
              and f"a beat {lang['baseMs'] / 1000:g} s" in r.stdout and not re.search(r"\{[a-z]+\}", r.stdout), r.stdout[:400] + r.stderr)
    check("card: short, a tenth of the director's reading", max(sizes.values()) < 5000, sizes)
    import motion_labels
    body = open(motion_guide.CARD, encoding="utf-8").read()
    named = set(re.findall(r"`([a-z]+(?:-[a-z]+)*)`", body.split("`data-fx` only", 1)[1].split("\n- ", 1)[0]))
    check("card: every data-fx it names is one the script reads, and it names them all", named == set(motion_labels.FX), named ^ set(motion_labels.FX))
    check("guide: an unknown section is an error", run("--section", "no such section").returncode != 0)


def main():
    with tempfile.TemporaryDirectory(prefix="imprimatur-cost-") as tmp:
        servers(os.path.realpath(tmp))
        guide(os.path.realpath(tmp))
    print(f"{sum(results)}/{len(results)} checks")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
