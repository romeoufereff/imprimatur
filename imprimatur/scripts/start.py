#!/usr/bin/env python3
"""imprimatur start [DIR] — an agent session for a deck that carries only what a deck uses.

What a session loads is fixed when it starts and is read again on every turn, so it has to be
chosen here: other servers, plugins and skills cannot be taken out later. The agent's adapter says
how (adapters/<id>/start.py: session(engine, extra, environ) → command, environment, what is left out).

    imprimatur start                              in this folder
    imprimatur start ~/decks/q3                   in that one (made when it is not there)
    imprimatur start ~/decks/q3 --pack P          with that design-system pack
    imprimatur start ~/decks/q3 -- "Build me …"   everything after -- goes to the agent
    imprimatur start ~/decks/q3 -- --continue     … so this takes up the last session there

  --agent ID   which agent, where more than one adapter can start one
  --print      print the command and what is left out, start nothing
Exit 2 when it cannot start; otherwise the agent's own exit code.
"""
import argparse
import glob
import importlib.util
import os
import shlex
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def starters():
    """{adapter id: path} of the adapters that can start a lean session."""
    return {os.path.basename(os.path.dirname(p)): p for p in sorted(glob.glob(os.path.join(PLUGIN, "adapters", "*", "start.py")))}


def load(path):
    spec = importlib.util.spec_from_file_location("adapter_start", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="imprimatur start", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", nargs="?", default=".")
    ap.add_argument("--pack")
    ap.add_argument("--agent")
    ap.add_argument("--print", action="store_true", dest="show")
    a = ap.parse_args(argv)

    def no(msg):
        print(f"imprimatur start: {msg}", file=sys.stderr)
        return 2
    known = starters()
    if a.agent and a.agent not in known:
        return no(f"no lean start for {a.agent!r} (there is one for: {', '.join(known) or 'none'}). INSTALL.md § Run lean says how to do it by hand")
    if not a.agent and len(known) != 1:
        return no(f"name the agent with --agent: {', '.join(known) or 'no adapter can start one'}")
    folder = os.path.abspath(os.path.expanduser(a.dir))
    if os.path.exists(folder) and not os.path.isdir(folder):
        return no(f"{folder} is a file, not a folder")
    try:
        cmd, env, left_out = load(known[a.agent or next(iter(known))]).session(PLUGIN, extra, dict(os.environ))
    except (OSError, ValueError) as e:
        return no(e)
    if a.pack:
        env["DECK_DESIGN_SYSTEM"] = os.path.abspath(os.path.expanduser(a.pack))
    pack = env.get("DECK_DESIGN_SYSTEM")
    if pack and not os.path.isfile(os.path.join(os.path.expanduser(pack), "design-system.json")):
        return no(f"no design-system pack at {pack}")
    print(f"folder    {folder}\npack      {pack or 'the default pack'}\nleft out  {left_out}")
    if a.show:
        print("command   " + shlex.join(cmd))
        return 0
    exe = shutil.which(cmd[0], path=env.get("PATH"))
    if not exe:
        return no(f"`{cmd[0]}` is not on the PATH")
    os.makedirs(folder, exist_ok=True)
    os.chdir(folder)
    env["PWD"] = folder
    sys.stdout.flush()
    os.execve(exe, cmd, env)


if __name__ == "__main__":
    sys.exit(main())
