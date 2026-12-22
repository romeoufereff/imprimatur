#!/usr/bin/env python3
"""
Compare model mixes on the pipeline, with the conformance kit as the ruler.

    compare.py estimate                         tokens, cost and time per mix, before spending any
    compare.py prepare  [--root R]              one folder per run: engine copy with the roles'
                                                models pinned, private pack, empty deck, prompt
                        [--request motion]      another request of sample/ (request-<name>.md,
                                                its facts in request-<name>.facts.json)
    compare.py preflight --root R RUN           CHECKLIST.md's checks for one run
    compare.py run      --root R [--only RUN]   preflight, start the agent, record, one run at a time
    compare.py judge    --root R                one fixed model reads every deck's renders blind
    compare.py sheet    --root R                the decks side by side, unlabelled, to score by eye
    compare.py collect  --root R                the numbers and the tables (into R/results/)
    compare.py collect  --deck D [--session L]  the same numbers for any finished deck
    compare.py redo     --root R RUN            set a discarded run aside and prepare it again

`prepare` writes R/launch.sh, which is `run` on that folder. The method and how to read the
table: MODEL-COMPARISON.md. Which models and which agent command: model-comparison.json.
"""
import argparse
import datetime
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import compare_logs as logs      # noqa: E402
import compare_score as score    # noqa: E402
import conformance_lib as lib    # noqa: E402

CONFIG = os.path.join(HERE, "model-comparison.json")
CHECKLIST = os.path.join(HERE, "CHECKLIST.md")
OUTLINE = os.path.join(HERE, "comparison-outline.md")
DEFAULT_ROOT = "~/imprimatur-scratch/model-comparison"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "node_modules", ".DS_Store", ".git")


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def load_config(root=None):
    """The comparison folder's copy once there is one: every run of a comparison reads the same."""
    mine = os.path.join(root, "model-comparison.json") if root else None
    return read_json(mine if mine and os.path.isfile(mine) else CONFIG)


def mix_models(config, key):
    """{role: model} for a mix."""
    mix = config["mixes"][key]
    if mix.get("all"):
        return {r: mix["all"] for r in config["roles"]}
    missing = [r for r in config["roles"] if r not in mix["roles"]]
    if missing:
        raise SystemExit(f"mix {key} names no model for: {', '.join(missing)}")
    return dict(mix["roles"])


def tree_sha(folder):
    """One hash over a folder's files, by relative name and content."""
    h = hashlib.sha256()
    for base, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".pytest_cache"))
        for name in sorted(files):
            if name.endswith(".pyc") or name == ".DS_Store":
                continue
            p = os.path.join(base, name)
            h.update(os.path.relpath(p, folder).encode() + b"\0")
            with open(p, "rb") as f:
                h.update(f.read())
            h.update(b"\1")
    return h.hexdigest()[:16]


# ── estimate ─────────────────────────────────────────────────────────────────────────────────
def estimate(config, key):
    """(tokens, USD, (min, max minutes)) for one run of a mix, from the planning figures."""
    models = mix_models(config, key)
    tokens, cost = 0, 0.0
    for role, e in config["estimate"]["roles"].items():
        tiers = config["models"][models[role]]["tiers"]
        t = next(t for t in tiers if t.get("up_to_prompt") is None or e["prompt"] <= t["up_to_prompt"])
        cost += (e["cache_write"] * t["cache_write_5m"] + e["cache_read"] * t["cache_read"]
                 + e["output"] * t["output"]) / 1e6
        tokens += e["cache_write"] + e["cache_read"] + e["output"]
    return tokens, cost, tuple(config["estimate"]["minutes"].get(key, (15, 40)))


def print_estimate(config, counts):
    """counts: {mix: runs}."""
    print(f"{'mix':<12} {'runs':>4} {'M tokens/run':>13} {'$/run':>7} {'min/run':>8} {'$ all runs':>11}")
    total_t = total_c = lo = hi = 0
    for key, n in counts.items():
        t, c, (a, b) = estimate(config, key)
        print(f"{key:<12} {n:>4} {t / 1e6:>13.1f} {c:>7.2f} {f'{a}–{b}':>8} {c * n:>11.2f}")
        total_t, total_c, lo, hi = total_t + t * n, total_c + c * n, lo + a * n, hi + b * n
    print(f"all: about {total_t / 1e6:.0f} M tokens, ${total_c:.0f} at list prices, "
          f"{lo / 60:.1f}–{hi / 60:.1f} hours one run after another. Planning figures, not measurements.")


# ── prepare ──────────────────────────────────────────────────────────────────────────────────
def fill_prompt(plugin, pack, deck):
    """The prompt of CHECKLIST.md §2, the one every agent run is given, with its paths filled."""
    with open(CHECKLIST, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"## 2 · The prompt.*?```text\n(.*?)```", text, re.S)
    if not m:
        raise SystemExit("CHECKLIST.md §2 holds no ```text prompt")
    out = m.group(1).replace("<PLUGIN>", plugin).replace("<PACK>", pack).replace("<DECK>", deck)
    left = re.findall(r"<(?:PLUGIN|PACK|DECK)>", out)
    if left:
        raise SystemExit(f"unfilled in the prompt: {left}")
    return out


def pin_models(plugin, models, role_file):
    """Write each role's model into its agent file. Returns {role: model} for the files written."""
    done = {}
    for role, model in models.items():
        p = os.path.join(plugin, role_file.format(role=role))
        if not os.path.isfile(p):
            continue                       # the orchestrator, and roles run by a built-in agent
        with open(p, encoding="utf-8") as f:
            text = f.read()
        new, n = re.subn(r"(?m)^model: .*$", f"model: {model}", text, count=1)
        if not n:
            raise SystemExit(f"{p} has no model: line to pin")
        with open(p, "w", encoding="utf-8") as f:
            f.write(new)
        done[role] = model
    return done


def pinned_model(plugin, role, role_file):
    p = os.path.join(plugin, role_file.format(role=role))
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        m = re.search(r"(?m)^model: (.*)$", f.read())
    return m.group(1).strip() if m else None


def settings_for(config):
    text = json.dumps(config["agent"]["settings"])
    return json.loads(text.replace("{home}", os.path.expanduser("~")))


def argv_for(config, command, **values):
    values.setdefault("effort", config["effort"])
    return [a.format(**values) for a in config["agent"][command] + config["agent"]["base_flags"]]


def env_for(config, run, base=None):
    agent = config["agent"]
    env = {k: v for k, v in (base if base is not None else os.environ).items() if k not in agent["unset_env"]}
    for k, v in agent["env"].items():
        env[k] = v.format(pack=run["pack"])
    everywhere = config["mixes"][run["mix"]].get("all")
    if everywhere:                       # one model for the mix: force it on built-in agents too
        for k, v in agent.get("uniform_env", {}).items():
            env[k] = v.format(model=everywhere)
    env.update(config["mixes"][run["mix"]].get("env") or {})
    return env


def make_run(root, config, run_id, mix, k, request_path=None):
    d = os.path.join(root, "runs", run_id)
    os.makedirs(os.path.join(d, "deck"))
    plugin, pack, deck = os.path.join(d, "plugin"), os.path.join(d, "packs", "acme"), os.path.join(d, "deck")
    shutil.copytree(os.path.join(root, "engine", "imprimatur"), plugin, ignore=SKIP)
    # the agent gets the request, not the finished reference deck, the past results or this tool
    conf = os.path.join(plugin, "conformance")
    for name in os.listdir(conf):
        if name != "sample":
            p = os.path.join(conf, name)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    if request_path:                     # the agent's prompt names sample/request.md: that is this request
        shutil.copyfile(request_path, os.path.join(conf, "sample", "request.md"))
    line = config["mixes"][mix].get("request_line")
    if line:                             # an intake answer this mix needs and the request does not give
        with open(os.path.join(conf, "sample", "request.md"), "a", encoding="utf-8") as f:
            f.write(f"\n{line}\n")
    shutil.copytree(os.path.join(root, "engine", "packs", "acme"), pack, ignore=SKIP)
    models = mix_models(config, mix)
    pin_models(plugin, models, config["agent"]["role_file"])
    prompt = fill_prompt(plugin, pack, deck)
    with open(os.path.join(d, "prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    write_json(os.path.join(d, "settings.json"), settings_for(config))
    run = {"id": run_id, "mix": mix, "k": k, "models": models, "effort": config["effort"], "dir": d,
           "plugin": plugin, "pack": pack, "deck": deck, "pack_sha": tree_sha(pack),
           "plugin_sha": tree_sha(plugin), "status": "prepared"}
    write_json(os.path.join(d, "run.json"), run)
    argv = argv_for(config, "run_command", model=models["orchestrator"], plugin=plugin,
                    settings=os.path.join(d, "settings.json"), session_id="NEW-UUID")
    env = env_for(config, run, base={})
    with open(os.path.join(d, "command.txt"), "w", encoding="utf-8") as f:
        f.write(f"# what `run` executes, from {d}, with prompt.txt on its input\n")
        f.write(" ".join(f"{k}={shlex.quote(v)}" for k, v in env.items()) + " \\\n  ")
        f.write(" ".join(shlex.quote(a) for a in argv) + " < prompt.txt\n")
    return run


def order_of(mixes, runs):
    """Round by round, each round starting one mix further on: no mix always runs first, and a
    comparison stopped early is still balanced."""
    out = []
    for k in range(1, runs + 1):
        shift = (k - 1) % len(mixes)
        out += [(m, k) for m in mixes[shift:] + mixes[:shift]]
    return out


def git(*args):
    p = subprocess.run(["git", "-C", lib.PLUGIN] + list(args), capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def request_files(name):
    """(request path, facts dict or None) for `--request <name>`: sample/request-<name>.md and,
    when it exists, sample/request-<name>.facts.json (the facts the deck must carry)."""
    base = os.path.join(HERE, "sample", f"request-{name}")
    if not os.path.isfile(base + ".md"):
        raise SystemExit(f"no request {base}.md")
    facts = read_json(base + ".facts.json") if os.path.isfile(base + ".facts.json") else None
    return base + ".md", facts


def prepare(root, mixes, runs, request=None, timeout=None):
    config = load_config()
    request_path = None
    if request:
        request_path, facts = request_files(request)
        config["facts"] = facts or {}
        config["request"] = request
    if timeout:
        config["timeout_minutes"] = timeout
    if os.path.exists(os.path.join(root, "plan.json")):
        raise SystemExit(f"{root} already holds a comparison. Use another --root, or `run` it.")
    pack = lib.acme_pack()
    if not pack:
        raise SystemExit("the ACME pack is not in this checkout")
    mixes = mixes or list(config["mixes"])
    unknown = [m for m in mixes if m not in config["mixes"]]
    if unknown:
        raise SystemExit(f"no such mix: {', '.join(unknown)}")
    runs = runs or config["runs_per_mix"]
    os.makedirs(os.path.join(root, "results"), exist_ok=True)
    shutil.copytree(lib.PLUGIN, os.path.join(root, "engine", "imprimatur"), ignore=SKIP)
    shutil.copytree(pack, os.path.join(root, "engine", "packs", "acme"), ignore=SKIP)
    write_json(os.path.join(root, "model-comparison.json"), config)
    order = []
    for mix, k in order_of(mixes, runs):
        run_id = f"{mix}-{k}"
        make_run(root, config, run_id, mix, k, request_path)
        order.append(run_id)
    write_json(os.path.join(root, "plan.json"), {
        "created": datetime.datetime.now().isoformat(timespec="seconds"), "order": order, "mixes": mixes,
        "runs_per_mix": runs, "request": request or "conformance", "engine_commit": git("rev-parse", "--short", "HEAD"),
        "engine_dirty": bool(git("status", "--porcelain", "--", lib.PLUGIN)), "engine_checked": False})
    sh = os.path.join(root, "launch.sh")
    tool = os.path.join(root, "engine", "imprimatur", "conformance", "compare.py")
    with open(sh, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n# Runs the comparison in this folder, one run at a time; finished runs are skipped.\n"
                "# Options: --only RUN [RUN ...] · --yes (no question before spending) · --no-probe\n"
                f"AWAKE=\"\"; command -v caffeinate >/dev/null && AWAKE=\"caffeinate -i\"\n"
                f"exec $AWAKE {shlex.quote(sys.executable)} {shlex.quote(tool)} run --root {shlex.quote(root)} \"$@\"\n")
    os.chmod(sh, 0o755)
    print(f"prepared {len(order)} runs in {root}\n")
    print_estimate(config, {m: runs for m in mixes})
    print(f"\nstart:  {shlex.quote(sh)}")


def plan_of(root):
    p = os.path.join(root, "plan.json")
    if not os.path.isfile(p):
        raise SystemExit(f"no comparison in {root}: run `compare.py prepare --root {root}` first")
    return read_json(p)


def run_of(root, run_id):
    p = os.path.join(root, "runs", run_id, "run.json")
    if not os.path.isfile(p):
        raise SystemExit(f"no run {run_id} in {root}")
    return read_json(p)


def save_run(run):
    write_json(os.path.join(run["dir"], "run.json"), run)


# ── preflight ────────────────────────────────────────────────────────────────────────────────
def agent_call(config, run, command, prompt, cwd, timeout=600, **values):
    """One short agent command → (init event, result event, session id)."""
    sid = str(uuid.uuid4())
    argv = argv_for(config, command, session_id=sid, settings=os.path.join(run["dir"], "settings.json"), **values)
    os.makedirs(cwd, exist_ok=True)
    out = os.path.join(cwd, sid + ".stream.jsonl")
    try:
        p = subprocess.run(argv, input=prompt, capture_output=True, text=True, cwd=cwd,
                           env=env_for(config, run), timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {}, {"is_error": True, "result": str(e)}, sid
    with open(out, "w", encoding="utf-8") as f:
        f.write(p.stdout)
    init, result = logs.stream_result(out)
    if not result:
        result = {"is_error": True, "result": (p.stderr or p.stdout)[-600:]}
    return init, result, sid


def static_checks(root, config, run):
    """The checks that cost nothing: the pins, and this run's own folders."""
    out = []
    role_file = config["agent"]["role_file"]
    wrong = []
    for role in config["roles"]:
        got = pinned_model(run["plugin"], role, role_file)
        if got is not None and got != run["models"][role]:
            wrong.append(f"{role}: {got}, planned {run['models'][role]}")
    absent = [r for r in config["roles_used"] if r != "orchestrator"
              and pinned_model(run["plugin"], r, role_file) is None]
    out.append(("every role's model is pinned in this run's plugin copy", not wrong and not absent,
                "; ".join(wrong + [f"{r}: no agent file" for r in absent])))
    problems = []
    if not os.path.isdir(run["deck"]) or os.listdir(run["deck"]):
        problems.append("the deck folder is not empty")
    engine_pack = tree_sha(os.path.join(root, "engine", "packs", "acme"))
    if tree_sha(run["pack"]) != engine_pack:
        problems.append("the pack copy differs from the engine's")
    if tree_sha(run["plugin"]) != run["plugin_sha"]:
        problems.append("the plugin copy changed since prepare")
    with open(os.path.join(run["dir"], "prompt.txt"), encoding="utf-8") as f:
        prompt = f.read()
    problems += [f"the prompt does not name {k}" for k in ("plugin", "pack", "deck") if run[k] not in prompt]
    others = [n for n in os.listdir(os.path.join(root, "runs")) if n != run["id"]]
    problems += [f"the prompt names run {n}" for n in others if f"runs/{n}/" in prompt]
    out.append(("this run has its own empty deck folder, pack and plugin, and its prompt names them",
                not problems, "; ".join(problems)))
    return out


def probe_roles(config, run):
    """One role per distinct subagent model: {model: role}, the designer only if it is alone."""
    out = {}
    for role in sorted((r for r in config["roles_used"] if r != "orchestrator"),
                       key=lambda r: r == "deck-designer"):
        out.setdefault(run["models"][role], role)
    return out


def model_probe(root, config, run, cwd):
    """Starts one subagent per distinct model and reads from the log which model answered."""
    out = []
    for model, role in probe_roles(config, run).items():
        init, result, sid = agent_call(
            config, run, "spawn_probe_command",
            config["agent"]["spawn_probe_prompt"].format(role=role), cwd,
            model=run["models"]["orchestrator"], plugin=run["plugin"])
        why = []
        if result.get("is_error"):
            why.append(str(result.get("result"))[:300])
        else:
            paths = [os.path.realpath(p.get("path", "")) for p in init.get("plugins", [])
                     if p.get("name") == "imprimatur"]
            if paths != [os.path.realpath(run["plugin"])]:
                why.append(f"the plugin loaded is {paths or 'none'}, not this run's copy")
            main = logs.find_session(sid, config["agent"]["log_dir"])
            if not main:
                why.append("the probe left no session log: `collect` would find none either")
            else:
                log = logs.analyze(main, config["agent"])
                seen = log["roles"]
                leaked = logs.outside(log["instruction_files"], run["dir"])
                if leaked:
                    why.append("the session loaded instruction files from outside the run: " + ", ".join(leaked))
                for who, want in (("orchestrator", run["models"]["orchestrator"]), (role, model)):
                    ran = (seen.get(who) or {}).get("models") or []
                    if not ran or any(not logs.same_model(m, want) for m in ran):
                        why.append(f"{who} ran {ran or 'nothing'}, planned {want}")
        out.append((f"live: the session runs {run['models']['orchestrator']} and the {role} subagent {model}",
                    not why, "; ".join(why)))
    return out


def picture(path, word):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (480, 160), "white")
    try:
        font = ImageFont.load_default(size=72)
        ImageDraw.Draw(im).text((40, 40), word, fill="black", font=font)
    except TypeError:                                     # an older Pillow: draw small, scale up
        small = Image.new("RGB", (80, 20), "white")
        ImageDraw.Draw(small).text((4, 4), word, fill="black")
        im = small.resize((480, 120), Image.NEAREST)
    im.save(path)


def picture_probe(config, run, cwd):
    """A made-up word in a picture: only a model that was sent the pixels can say it."""
    out = []
    used = [r for r in config["vision_roles"] if r in config["roles_used"]]
    os.makedirs(cwd, exist_ok=True)
    for model in sorted({run["models"][r] for r in used}):
        word = "".join(random.choice("BDFGHKLMNPRSTVZ") + random.choice("AEIOU") for _ in range(3))
        image = os.path.join(cwd, "probe.png")
        picture(image, word)
        _, result, _ = agent_call(config, run, "picture_probe_command",
                                  config["agent"]["picture_probe_prompt"].format(image=image), cwd, model=model)
        said = str(result.get("result", ""))
        ok = not result.get("is_error") and word.lower() in said.lower()
        out.append((f"live: a picture reaches {model} (the critics' model)", ok,
                    "" if ok else f"the picture says {word}, the model said: {said[:200]}"))
    return out


def preflight(root, config, run, probe=True):
    results = static_checks(root, config, run)
    if probe and all(ok for _, ok, _ in results):
        cwd = os.path.join(root, "probe", run["id"])
        shutil.rmtree(cwd, ignore_errors=True)
        results += model_probe(root, config, run, cwd)
        results += picture_probe(config, run, cwd)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      {detail}"))
    t, c, _ = estimate(config, run["mix"])
    print(f"note  quota: this run is planned at {t / 1e6:.0f} M tokens (about ${c:.2f} at list prices); "
          "no command reports what is left, so check your plan's usage page")
    if not probe:
        print("note  the two live checks (the models that really answer, pictures reaching the critic) were skipped")
    return all(ok for _, ok, _ in results)


# ── run ──────────────────────────────────────────────────────────────────────────────────────
def engine_check(root):
    print("checking that the engine holds here (run_conformance.py, about 2 minutes)…")
    tool = os.path.join(root, "engine", "imprimatur", "conformance", "run_conformance.py")
    p = subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=1800)
    print("  " + (p.stdout.strip().splitlines() or ["no output"])[-1])
    if p.returncode:
        print(p.stdout[-2000:] + p.stderr[-1000:])
        raise SystemExit("the engine does not pass here: fix that before spending a run")


def status_after(config, returncode, result, stderr, timed_out):
    if timed_out:
        return "timeout"
    if returncode == 0 and result and not result.get("is_error"):
        return "done"
    text = f"{result.get('result', '')} {result.get('subtype', '')} {result.get('api_error_status', '')} {stderr}"
    if re.search(config["agent"]["limit_pattern"], text, re.I):
        return "void"
    return "error"


def start(config, run):
    d = run["dir"]
    sid = str(uuid.uuid4())
    argv = argv_for(config, "run_command", model=run["models"]["orchestrator"], plugin=run["plugin"],
                    settings=os.path.join(d, "settings.json"), session_id=sid)
    run.update({"status": "running", "session_id": sid,
                "started": datetime.datetime.now().isoformat(timespec="seconds")})
    save_run(run)
    out_path, err_path = os.path.join(d, "session.jsonl"), os.path.join(d, "stderr.log")
    timed_out, warned, began = False, False, time.time()
    with open(os.path.join(d, "prompt.txt"), encoding="utf-8") as prompt, \
            open(out_path, "w", encoding="utf-8") as out, open(err_path, "w", encoding="utf-8") as err:
        proc = subprocess.Popen(argv, stdin=prompt, stdout=out, stderr=err, cwd=d, env=env_for(config, run))
        print(f"started {run['id']} (session {sid})")
        try:
            while proc.poll() is None:
                time.sleep(min(10, max(0.05, config.get("poll_seconds", 10))))
                minutes = (time.time() - began) / 60
                if not warned and minutes > config["start_warning_minutes"] \
                        and not os.path.isfile(os.path.join(run["deck"], "deck-state.json")):
                    warned = True
                    print(f"WARNING: no deck-state.json after {minutes:.0f} min. Look at {out_path}.")
                if minutes > config["timeout_minutes"]:
                    timed_out = True
                    proc.terminate()
                    proc.wait(timeout=60)
        except KeyboardInterrupt:
            proc.terminate()
            run["status"] = "aborted"
            save_run(run)
            raise
    _, result = logs.stream_result(out_path)
    with open(err_path, encoding="utf-8", errors="replace") as f:
        stderr = f.read()[-3000:]
    run.update({"status": status_after(config, proc.returncode, result, stderr, timed_out),
                "ended": datetime.datetime.now().isoformat(timespec="seconds")})
    save_run(run)
    return run


def run_all(root, only, yes, probe, check_engine=True):
    config = load_config(root)
    plan = plan_of(root)
    for run_id in only or []:
        run_of(root, run_id)
    for run_id in plan["order"]:
        if run_of(root, run_id)["status"] == "running":
            print(f"note: {run_id} was cut off (or is running in another window): "
                  f"`compare.py redo --root {root} {run_id}` prepares it again")
    pending = [i for i in plan["order"] if (not only or i in only) and run_of(root, i)["status"] == "prepared"]
    if not pending:
        print("nothing to run (finished runs are skipped; `redo` prepares one again)")
        return 0
    counts = {}
    for i in pending:
        counts[run_of(root, i)["mix"]] = counts.get(run_of(root, i)["mix"], 0) + 1
    print(f"{len(pending)} run(s) to do: {', '.join(pending)}\n")
    print_estimate(config, counts)
    if not yes:
        try:
            answer = input("\nThis spends real quota, with Bash allowed to the agent. Start? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print("nothing started")
            return 1
    if check_engine and not plan.get("engine_checked"):
        engine_check(root)
        plan["engine_checked"] = True
        write_json(os.path.join(root, "plan.json"), plan)
    for run_id in pending:
        run = run_of(root, run_id)
        print(f"\n── {run_id} ({config['mixes'][run['mix']]['title']}) ──")
        if not preflight(root, config, run, probe):
            print(f"{run_id} not started: fix the failed check, then launch again")
            return 1
        run = start(config, run)
        try:
            summary = score.score_run(root, run, config)
        except Exception as e:  # noqa: BLE001 — the run is on disk; scoring it can be repeated
            print(f"{run_id}: {run['status']}, but scoring it failed ({e}); `compare.py collect` tries again")
            if run["status"] == "void":
                return 1
            continue
        write_json(os.path.join(root, "results", run_id + ".json"), summary)
        deck, session = summary["deck"], summary["session"] or {}
        print(f"{run_id}: {run['status']} · gate items {deck.get('items_passed', '—')}/{deck.get('items_total', '—')}"
              f" · {session.get('wall_minutes', '—')} min · ${session.get('cost_usd', '—')}")
        for why in summary["invalid"]:
            print(f"  does not count: {why}")
        if run["status"] == "void":
            print(f"stopped: the provider's limit. When it resets: compare.py redo --root {root} {run_id}, then launch")
            return 1
        if any(" ran " in w for w in summary["invalid"]):
            print("stopped: a role ran another model than planned; the next runs would too")
            return 1
    collect(root)
    print("\nnext: `compare.py judge`, then `compare.py sheet`, score the decks, `compare.py collect`")
    return 0


def redo(root, run_id):
    config = load_config(root)
    run = run_of(root, run_id)
    old = os.path.join(root, "old", f"{run_id}-{datetime.datetime.now():%Y%m%d-%H%M%S}")
    os.makedirs(os.path.dirname(old), exist_ok=True)
    shutil.move(run["dir"], old)
    for suffix in (".json", ".judge.json"):
        p = os.path.join(root, "results", run_id + suffix)
        if os.path.isfile(p):
            shutil.move(p, os.path.join(old, "result" + suffix))
    shutil.rmtree(judge_dir(root, run_id), ignore_errors=True)
    # the same request the plan was prepared with, or the rerun builds another deck
    request = (read_json(os.path.join(root, "plan.json")) or {}).get("request")
    request_path = request_files(request)[0] if request and request != "conformance" else None
    make_run(root, config, run_id, run["mix"], run["k"], request_path)
    print(f"{run_id} prepared again; the earlier attempt is in {old}")


# ── judge and sheet ──────────────────────────────────────────────────────────────────────────
def judge_dir(root, run_id):
    """Named by a hash: the judge reads these paths, and a run's name says its mix."""
    return os.path.join(root, "judge", hashlib.sha256(run_id.encode()).hexdigest()[:10])


def judged_copy(root, run):
    """The deck as the judge sees it: the fixed brief in place of the run's own outline, no
    earlier critic rounds, no waivers."""
    target = judge_dir(root, run["id"])
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(run["deck"], target, ignore=shutil.ignore_patterns("blind", "waivers.json", ".deck.lock",
                                                                        "scratch"))
    shutil.copy2(OUTLINE, os.path.join(target, "narrative-outline.md"))
    return target


def judge(root, only, dry=False):
    config = load_config(root)
    scripts = os.path.join(root, "engine", "imprimatur", "scripts")
    with open(os.path.join(root, "engine", "imprimatur", "agents", "blind-crit.md"), encoding="utf-8") as f:
        brief = re.sub(r"\A---.*?\n---\n", "", f.read(), flags=re.S)
    j = config["judge"]
    for run_id in plan_of(root)["order"]:
        run = run_of(root, run_id)
        if (only and run_id not in only) or run["status"] not in ("done", "timeout"):
            continue
        if not any(lib.SLIDE_RE.match(f) for f in os.listdir(run["deck"])):
            print(f"{run_id}: no slides to judge")
            continue
        deck = judged_copy(root, run)
        env = dict(os.environ, DECK_DESIGN_SYSTEM=run["pack"])
        p = subprocess.run([sys.executable, os.path.join(scripts, "blind_crit.py"), "render", "--deck-dir", deck,
                            "--round", "1"], capture_output=True, text=True, env=env, timeout=900)
        folder = os.path.join(deck, "blind", "r1")
        pngs = sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".png"))
        print(f"{run_id}: rendered {len(pngs)} slides" + ("" if not p.returncode else " (evidence gate failed)"))
        if dry:
            continue
        reps = []
        for k in range(1, j["repeats"] + 1):
            prompt = "Round 1. Read these renders and reply with your report only:\n" + "\n".join(pngs)
            as_judge = dict(config, mixes={run["mix"]: {}})    # the judge's model, never the mix's
            _, result, _ = agent_call(as_judge, run, "judge_command", prompt, folder, model=j["model"],
                                      system=brief, timeout=900)
            if result.get("is_error"):
                print(f"  repeat {k}: the judge command failed: {str(result.get('result'))[:200]}")
                break
            report = os.path.join(folder, f"report-{k}.md")
            with open(report, "w", encoding="utf-8") as f:
                f.write(str(result.get("result", "")) + "\n")
            v = subprocess.run([sys.executable, os.path.join(scripts, "blind_crit.py"), "verdict", "--deck-dir",
                                deck, "--round", "1", "--report", report],
                               capture_output=True, text=True, env=env, timeout=300)
            found = read_json(os.path.join(folder, "findings.json"))
            reps.append({"majors": sum(f["kind"] == "major" for f in found),
                         "mismatches": sum(f["kind"] == "mismatch" for f in found),
                         "recapture": "VERDICT: recapture" in v.stdout, "cost_usd": result.get("total_cost_usd")})
            print(f"  repeat {k}: {reps[-1]['majors']} major, {reps[-1]['mismatches']} mismatch"
                  + (" · RECAPTURE, not counted" if reps[-1]["recapture"] else ""))
        good = [r["majors"] + r["mismatches"] for r in reps if not r["recapture"]]
        write_json(os.path.join(root, "results", run_id + ".judge.json"),
                   {"model": j["model"], "reps": reps,
                    "findings_mean": round(sum(good) / len(good), 1) if good else None})
    return 0


def sheet(root, seed=None):
    """Every judged deck as a row of slides under a letter, in random order, so the eye does not
    know the mix. The key is written beside the page, not into it."""
    judged = [i for i in plan_of(root)["order"]
              if os.path.isdir(os.path.join(judge_dir(root, i), "blind", "r1"))]
    if not judged:
        raise SystemExit("no renders yet: run `compare.py judge` (or `judge --dry` to render only)")
    key_path = os.path.join(root, "sheet-key.json")
    key = read_json(key_path) if os.path.isfile(key_path) else {}
    new = [i for i in judged if i not in key.values()]
    random.Random(seed).shuffle(new)
    letters = [chr(a) + chr(b) for a in range(65, 91) for b in range(65, 91)]
    free = [c for c in [chr(a) for a in range(65, 91)] + letters if c not in key]
    key.update({free[n]: i for n, i in enumerate(new)})
    write_json(key_path, key)
    ratings = os.path.join(root, "ratings.json")
    scores = read_json(ratings) if os.path.isfile(ratings) else {}
    write_json(ratings, {c: scores.get(c) for c in sorted(key)})
    rows = []
    for code in sorted(key, key=lambda c: (len(c), c)):
        folder = os.path.join(judge_dir(root, key[code]), "blind", "r1")
        if not os.path.isdir(folder):
            continue
        shots = "".join(f'<img src="judge-sheet/{code}/{f}" loading="lazy">'
                        for f in sorted(os.listdir(folder)) if f.endswith(".png"))
        # copied under the letter, so a picture's address does not name the run
        target = os.path.join(root, "judge-sheet", code)
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(folder, target, ignore=lambda _, names: [n for n in names if not n.endswith(".png")])
        rows.append(f"<h2>Deck {code}</h2><div>{shots}</div>")
    page = os.path.join(root, "sheet.html")
    with open(page, "w", encoding="utf-8") as f:
        f.write("<!doctype html><meta charset=utf-8><title>Deck sheet</title><style>body{font:16px sans-serif;"
                "margin:24px;background:#222;color:#eee}div{display:grid;grid-template-columns:repeat(4,1fr);"
                "gap:8px}img{width:100%}</style><p>Score each deck 1–5 (5 = I would send it as it is) in "
                "ratings.json. Do not open sheet-key.json first.</p>" + "".join(rows))
    print(f"look at:  {page}\nscore in: {ratings}")
    return 0


# ── collect ──────────────────────────────────────────────────────────────────────────────────
def collect(root, rescore=False):
    """Scores the runs not scored yet (all of them with `rescore`), adds the judge's and your
    scores, writes the tables."""
    config = load_config(root)
    summaries = []
    for run_id in plan_of(root)["order"]:
        run = run_of(root, run_id)
        if run["status"] == "prepared":
            continue
        path = os.path.join(root, "results", run_id + ".json")
        if os.path.isfile(path) and not rescore:
            summary = read_json(path)
            summary["judge"] = score._json(os.path.join(root, "results", run_id + ".judge.json"))
            summary["owner_score"] = score.owner_score(root, run_id)
        else:
            summary = score.score_run(root, run, config)
        summaries.append(summary)
        write_json(path, summary)
    block = score.tables(config, summaries)
    write_json(os.path.join(root, "results", "all.json"), summaries)
    with open(os.path.join(root, "results", "results.md"), "w", encoding="utf-8") as f:
        f.write(block)
    print("\n" + block)
    print(f"written: {os.path.join(root, 'results', 'results.md')}")
    return 0


def merge_sessions(parts):
    """One deck built over several sessions (a resume after an escalation, a fresh session per
    phase): their numbers added up, role by role."""
    if len(parts) == 1:
        return parts[0]
    out = {"tokens": {}, "tokens_total": 0, "cost_usd": 0.0, "unpriced_models": [], "roles": {},
           "wall_minutes": 0.0, "interventions": 0}
    for s in parts:
        for k, v in s["tokens"].items():
            out["tokens"][k] = out["tokens"].get(k, 0) + v
        out["tokens_total"] += s["tokens_total"]
        out["cost_usd"] = round(out["cost_usd"] + (s["cost_usd"] or 0), 4)
        out["unpriced_models"] = sorted(set(out["unpriced_models"]) | set(s["unpriced_models"] or []))
        out["wall_minutes"] = round(out["wall_minutes"] + (s["wall_minutes"] or 0), 1)
        out["interventions"] += s["interventions"] or 0
        for r, v in s["roles"].items():
            acc = out["roles"].setdefault(r, {"tokens": 0, "cost_usd": 0.0, "models": []})
            acc["tokens"] += v["tokens"]
            acc["cost_usd"] = round(acc["cost_usd"] + (v["cost_usd"] or 0), 4)
            acc["models"] = sorted(set(acc["models"]) | set(v["models"]))
    return out


def token_line(session, logs_used):
    """deck-state `tokens`: what building the deck cost, from the sessions' logs and their roles' logs."""
    if isinstance(logs_used, str):
        logs_used = [logs_used]
    return {"total": session["tokens_total"], "by_kind": session["tokens"],
            "cost_usd": session["cost_usd"], "unpriced_models": session["unpriced_models"],
            "by_role": {r: {"tokens": v["tokens"], "cost_usd": v["cost_usd"], "models": v["models"]}
                        for r, v in session["roles"].items()},
            "wall_minutes": session["wall_minutes"], "interventions": session["interventions"],
            "sessions": [os.path.splitext(os.path.basename(p))[0] for p in logs_used],
            "measured": datetime.date.today().isoformat(),
            "prices_as_of": load_config().get("prices_as_of")}


def record_tokens(deck, session, logs_used):
    path = os.path.join(deck, "deck-state.json")
    state = read_json(path)
    state["tokens"] = token_line(session, logs_used)
    write_json(path, state)
    print(f"recorded: tokens {session['tokens_total'] / 1e6:.1f} M, ${session['cost_usd']} in {path}",
          file=sys.stderr)


def collect_deck(deck, session, record=False):
    """The numbers of any finished deck, outside a comparison."""
    import tempfile
    config = load_config()
    state = score._json(os.path.join(deck, "deck-state.json"), {}) or {}
    pack = state.get("design_system") if os.path.isdir(str(state.get("design_system"))) else lib.acme_pack()
    with tempfile.TemporaryDirectory(prefix="imprimatur-collect-") as tmp:
        out = {"deck": score.score_deck(os.path.abspath(deck), lib.PLUGIN, pack, os.path.realpath(tmp),
                                        config["facts"])}
    if session:
        found = []
        for one in ([session] if isinstance(session, str) else session):
            main = one if os.path.isfile(one) else logs.find_session(one, config["agent"]["log_dir"])
            if not main:
                raise SystemExit(f"no session log for {one}")
            found.append(main)
        out["session"] = merge_sessions([score.score_session(m, config)[0] for m in found])
        if record:
            record_tokens(deck, out["session"], found)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("estimate")
    p = sub.add_parser("prepare")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("--mix", nargs="+")
    p.add_argument("--runs", type=int)
    p.add_argument("--request", help="another request of sample/: `motion` is request-motion.md")
    p.add_argument("--timeout", type=int, help="minutes before a run is stopped (config: timeout_minutes)")
    p = sub.add_parser("preflight")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("run")
    p.add_argument("--no-probe", action="store_true")
    p = sub.add_parser("run")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("--only", nargs="+")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--no-probe", action="store_true")
    p = sub.add_parser("redo")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("run")
    p = sub.add_parser("judge")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("--only", nargs="+")
    p.add_argument("--dry", action="store_true", help="render only, ask no model")
    p = sub.add_parser("sheet")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p = sub.add_parser("collect")
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("--rescore", action="store_true", help="run the checks on every deck again")
    p.add_argument("--deck", help="one finished deck, outside a comparison")
    p.add_argument("--session", nargs="+", help="with --deck: the session id(s) or transcript(s) that built it; "
                   "several are added up (a deck resumed in a fresh session)")
    p.add_argument("--record", action="store_true",
                   help="with --deck and --session: write the run's tokens into the deck's deck-state.json")
    a = ap.parse_args(argv)
    root = os.path.abspath(os.path.expanduser(a.root)) if hasattr(a, "root") else None
    if a.cmd == "estimate":
        config = load_config()
        print_estimate(config, {m: config["runs_per_mix"] for m in config["mixes"]})
        return 0
    if a.cmd == "prepare":
        prepare(root, a.mix, a.runs, a.request, a.timeout)
        return 0
    if a.cmd == "preflight":
        config = load_config(root)
        return 0 if preflight(root, config, run_of(root, a.run), not a.no_probe) else 1
    if a.cmd == "run":
        return run_all(root, a.only, a.yes, not a.no_probe)
    if a.cmd == "redo":
        redo(root, a.run)
        return 0
    if a.cmd == "judge":
        return judge(root, a.only, a.dry)
    if a.cmd == "sheet":
        return sheet(root)
    if a.deck:
        if a.record and not a.session:
            ap.error("--record needs --session: the tokens come from the session's log")
        return collect_deck(a.deck, a.session, a.record)
    return collect(root, a.rescore)


if __name__ == "__main__":
    sys.exit(main())
