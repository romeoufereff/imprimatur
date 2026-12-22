#!/usr/bin/env python3
"""The model comparison's tooling, with no model and no browser.

The settings name a price for every model they use; each run gets its roles' models pinned in
its own plugin copy and a prompt that names its own folders; a stand-in agent (a small script
that writes the same logs) is launched through preflight and the run loop, and the run counts
only when the models in the logs are the planned ones; a provider's limit stops the loop; and
the collector writes its tables into the run folder, never into the repository.

Usage:  python3 conformance/test_compare.py
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import compare                    # noqa: E402
import compare_logs as logs       # noqa: E402
import compare_score as score     # noqa: E402
import conformance_lib as lib     # noqa: E402
import run_conformance            # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[-600:]}"))


def quiet(fn, *a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        value = fn(*a, **kw)
    return value, out.getvalue()


# The stand-in agent: reads the command line and the prompt as the real one would, writes a
# session log with a subagent file per role, and streams an init and a result event. FAKE=wrong
# makes the designer answer with another model (the probes do not start it), FAKE=swapped every
# subagent; FAKE=limit ends on the provider's limit.
FAKE = textwrap.dedent('''
    import json, os, re, shutil, sys
    a = sys.argv[1:]
    def opt(name):
        return a[a.index(name) + 1] if name in a else None
    sid, model, plugin, kind = opt("--session-id"), opt("--model"), opt("--plugin-dir"), opt("--kind")
    prompt = sys.stdin.read()
    mode, logdir = os.environ.get("FAKE", ""), os.environ["FAKE_LOGS"]

    def pinned(role):
        text = open(os.path.join(plugin, "agents", role + ".md")).read()
        m = re.search(r"(?m)^model: (.*)$", text).group(1)
        if os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE") == "1":
            m = os.environ["CLAUDE_CODE_SUBAGENT_MODEL"]
        if mode == "swapped" or (mode == "wrong" and role == "deck-designer"):
            m = "some-other-model"
        return m

    def turn(mid, m, text="ok"):
        return {"type": "assistant", "timestamp": "2026-01-01T10:05:00Z", "message": {"id": mid, "model": m,
                "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1000,
                          "cache_read_input_tokens": 5000, "output_tokens": 100}}}

    def write(roles):
        notes = [{"path": "/somewhere/else/NOTES.md", "type": "User"}] if mode == "leak" else []
        base = os.path.join(logdir, "proj", sid)
        os.makedirs(os.path.join(base, "subagents"), exist_ok=True)
        with open(base + ".jsonl", "w") as f:
            f.write(json.dumps({"type": "user", "timestamp": "2026-01-01T10:00:00Z",
                                "message": {"content": prompt}}) + "\\n")
            f.write(json.dumps(turn("m0", model)) + "\\n")
            if notes:
                f.write(json.dumps({"type": "attachment",
                                    "attachment": {"type": "instructions", "files": notes}}) + "\\n")
        for k, role in enumerate(roles):
            p = os.path.join(base, "subagents", "agent-%d" % k)
            json.dump({"agentType": "imprimatur:" + role}, open(p + ".meta.json", "w"))
            open(p + ".jsonl", "w").write(json.dumps(turn("s%d" % k, pinned(role))) + "\\n")

    reply, error = "done", False
    if kind == "spawn":
        write([re.search(r"imprimatur:([a-z-]+)", prompt).group(1)])
    elif kind == "picture":
        reply = open(re.search(r"image at (\\S+?)\\. Reply", prompt).group(1) + ".txt").read()
    else:
        if mode == "limit":
            reply, error = "Claude usage limit reached. Your limit will reset at 5pm", True
            write([])
        else:
            deck = re.search(r"The deck folder is (.*?)\\. The design-system", prompt).group(1)
            json.dump({"slides": []}, open(os.path.join(deck, "deck-state.json"), "w"))
            write(["deck-narrative", "deck-designer", "brand-audit", "design-crit", "blind-crit"])
    print(json.dumps({"type": "system", "subtype": "init", "model": model,
                      "plugins": [{"name": "imprimatur", "path": plugin}] if plugin else []}))
    print(json.dumps({"type": "result", "is_error": error, "result": reply, "total_cost_usd": 0.01}))
    sys.exit(1 if error else 0)
''')


def unit():
    config = compare.load_config()
    for key in config["mixes"]:
        models = compare.mix_models(config, key)
        check(f"mix {key}: a priced model for every role",
              set(models) == set(config["roles"]) and all(m in config["models"] for m in models.values()), models)
    check("the judge's model has a price", config["judge"]["model"] in config["models"])
    check("the five mixes asked for are there",
          {"all-haiku", "all-sonnet", "all-opus", "default", "cheapest"} <= set(config["mixes"]))
    roles = set(json.load(open(os.path.join(lib.PLUGIN, "pipeline.json")))["roles"])
    check("the settings' roles are the pipeline's, plus the session", set(config["roles"]) == roles | {"orchestrator"},
          set(config["roles"]) ^ (roles | {"orchestrator"}))
    code = "".join(open(os.path.join(HERE, f), encoding="utf-8").read()
                   for f in ("compare.py", "compare_logs.py", "compare_score.py"))
    check("the code names no model (they live in model-comparison.json)",
          not re.search(r"haiku|sonnet|opus|fable|gpt-|gemini", code, re.I))

    prices = {"m": {"tiers": [{"up_to_prompt": 1000, "input": 1, "output": 2, "cache_write_5m": 0,
                               "cache_write_1h": 0, "cache_read": 0},
                              {"input": 10, "output": 20, "cache_write_5m": 0, "cache_write_1h": 0,
                               "cache_read": 0}]}}
    row = dict(model="m", cache_write_5m=0, cache_write_1h=0, cache_read=0)
    cost, unknown = logs.price([dict(row, input=1000, output=0), dict(row, input=2000, output=0),
                                dict(row, model="x", input=1, output=1)], prices)
    check("each request is priced in its own tier; an unknown model is named", cost == 0.021 and unknown == ["x"],
          (cost, unknown))
    reply = {"type": "assistant", "message": {"id": "a", "model": "m", "usage": {
        "output_tokens": 3, "cache_creation": {"ephemeral_5m_input_tokens": 4, "ephemeral_1h_input_tokens": 5}}}}
    more = json.loads(json.dumps(reply))
    more["message"]["usage"]["output_tokens"] = 9
    rows = logs.requests_in([reply, more], "r")
    check("a reply logged twice is one request, with its final count",
          len(rows) == 1 and rows[0]["output"] == 9 and rows[0]["cache_write_1h"] == 5, rows)
    said = logs.human_messages([
        {"type": "user", "message": {"content": "the prompt"}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}},
        {"type": "user", "isMeta": True, "message": {"content": "Stop hook feedback: …"}},
        {"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": "done"}},
        {"type": "user", "origin": {"kind": "human"}, "message": {"content": "go on"}}])
    check("only a person's messages count as messages", said == ["the prompt", "go on"], said)
    att = lambda **a: {"type": "attachment", "attachment": a}
    counts = logs.hook_counts([
        att(type="hook_blocking_error", hookEvent="SubagentStop", toolUseID="1"),
        att(type="hook_blocking_error", hookEvent="SubagentStop", toolUseID="1"),
        att(type="hook_success", hookEvent="PreToolUse", toolUseID="2",
            stdout='{"hookSpecificOutput":{"permissionDecision": "deny"}}'),
        att(type="hook_additional_context", hookEvent="PostToolUse", toolUseID="3", content=["STATIC FAIL x"])],
        config["agent"]["hook_events"])
    check("refused stops, denied calls and failing static verdicts are counted once each", counts == (1, 1, 1), counts)
    handed = logs.last_reply([{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "SubagentHandback", "input": {"message": "| 01 | REVISE |"}}]}}])
    check("a report returned by hand-back is read", handed == "| 01 | REVISE |", handed)

    texts = score.slide_texts(lib.REFERENCE, lib.PLUGIN)
    kept, missing = score.facts_kept(texts, config["facts"])
    check("the reference deck keeps every fact of the request", not missing, missing)
    without = {n: t.replace("124", "") for n, t in texts.items()}
    check("a fact taken off the slides is named as missing",
          score.facts_kept(without, config["facts"])[1] == ["retention-124"])
    request = open(lib.SAMPLE, encoding="utf-8").read()
    # Slides 4 and 5 draw one box per name. A name the request says nothing about leaves an empty
    # box, which the blind critic rightly flags: the run stops at the round cap for no fault of its own.
    flat = " ".join(request.split()).lower()
    bare = [n for n in ("ingest", "the semantic model", "delivery", "shadow", "reconcile", "cut over", "retire")
            if not re.search(n + r" \([^)]{8,}\)", flat)]
    check("the request says something about every part and every step it names", not bare, bare)
    extra = score.unsourced_figures(texts, request, lib.PLUGIN)
    check("a figure the request does not hold is listed, the request's own are not", extra == ["03: 71%"], extra)

    order = compare.order_of(["a", "b", "c"], 3)
    check("runs go round by round, each round starting with another mix",
          [m for m, _ in order] == list("abcbcacab"), order)
    ok = compare.status_after(config, 0, {"is_error": False}, "", False)
    limit = compare.status_after(config, 1, {"is_error": True, "result": "You've hit your limit"}, "", False)
    broke = compare.status_after(config, 1, {"is_error": True, "result": "segfault"}, "", False)
    check("done, stopped by a limit, and failed are told apart", (ok, limit, broke) == ("done", "void", "error"),
          (ok, limit, broke))
    env = compare.env_for(config, {"mix": "default", "pack": "/p"},
                          base={"CLAUDE_CODE_SUBAGENT_MODEL": "x", "CLAUDECODE": "1", "HOME": "/h"})
    tiered = compare.env_for(config, {"mix": "tiered", "pack": "/p"}, base={"ANTHROPIC_DEFAULT_SONNET_MODEL": "x"})
    check("the tiered mix pins its three models by its own environment, and forces none",
          tiered.get("ANTHROPIC_DEFAULT_SONNET_MODEL") == "claude-sonnet-5-5"
          and "CLAUDE_CODE_SUBAGENT_MODEL" not in tiered
          and set(config["mixes"]["tiered"]["env"].values()) <= set(config["models"]), tiered)
    uni = compare.env_for(config, {"mix": "all-opus", "pack": "/p"}, base={})
    check("a mixed run inherits no model override; a one-model run forces its model on every subagent",
          "CLAUDE_CODE_SUBAGENT_MODEL" not in env and "CLAUDECODE" not in env and env["HOME"] == "/h"
          and uni["CLAUDE_CODE_SUBAGENT_MODEL"] == config["mixes"]["all-opus"]["all"], (env, uni))
    check("run_conformance --record takes the model of each role",
          run_conformance.parse_models(["deck-narrative=a", "blind-crit=b"]) == {"deck-narrative": "a", "blind-crit": "b"})

    doc = open(os.path.join(HERE, "MODEL-COMPARISON.md"), encoding="utf-8").read()
    check("MODEL-COMPARISON.md keeps no results in the repository", "results:start" not in doc and "## Results" not in doc)

    base = {"invalid": [], "clean": True, "owner_score": 4, "judge": {"findings_mean": 2.0},
            "deck": {"items_passed": 12, "items_total": 12, "qa_failures": 0, "facts_kept": 14,
                     "unsourced_figures": [], "revision_rounds": 1, "own_blind_majors": 1,
                     "own_blind_mismatches": 0},
            "session": {"wall_minutes": 10, "tokens_total": 2_000_000, "cost_usd": 1.5, "stop_blocks": 0,
                        "hook_denials": 0, "interventions": 0}}
    two = [dict(base, id="default-1", mix="default"),
           dict(base, id="default-2", mix="default", session=dict(base["session"], wall_minutes=20)),
           dict(base, id="default-3", mix="default", invalid=["interrupted"],
                session=dict(base["session"], wall_minutes=999))]
    table = score.tables(config, two)
    check("the table gives median and range over valid runs and says why a run does not count",
          "| README default mix | 15 (10–20) |" in table and "no: interrupted" in table
          and "| README default mix | 2/2 |" in table, table)


def motion_request(tmp):
    """`prepare --request motion`: the run's copy holds that request as sample/request.md, its facts
    replace the conformance request's, and the slide count the kit checks follows it."""
    root = os.path.join(tmp, "cmp-motion")
    quiet(compare.prepare, root, ["all-opus"], 1, "motion", 240)
    config = compare.load_config(root)
    run = compare.run_of(root, "all-opus-1")
    want = open(os.path.join(HERE, "sample", "request-motion.md"), encoding="utf-8").read()
    got = open(os.path.join(run["plugin"], "conformance", "sample", "request.md"), encoding="utf-8").read()
    check("--request motion: the run's copy holds that request where the prompt points", got == want)
    facts = compare.read_json(os.path.join(HERE, "sample", "request-motion.facts.json"))
    check("--request motion: its facts are the comparison's, the timeout is kept",
          config["facts"] == facts and config["timeout_minutes"] == 240
          and compare.read_json(os.path.join(root, "plan.json"))["request"] == "motion")
    path = os.path.join(run["plugin"], "conformance", "sample", "request.md")
    check("the kit checks the slide count the request asks for (10 here, 7 for the conformance request)",
          lib.requested_slides(path) == 10 and lib.requested_slides() == 7)
    text = want.lower()
    misses = [k for k, rx in facts.items() if not k.startswith("$") and not re.search(rx, text)]
    check("every fact of the motion request matches the request's own words", not misses, misses)
    quiet(compare.redo, root, "all-opus-1")
    again = open(path, encoding="utf-8").read()
    check("redo prepares the run again on the plan's request, not the conformance one", again == want)


def end_to_end(tmp):
    motion_request(tmp)
    root = os.path.join(tmp, "cmp")
    _, said = quiet(compare.prepare, root, ["default", "all-haiku"], 1)
    config = compare.load_config(root)
    run = compare.run_of(root, "default-1")
    pins = {r: compare.pinned_model(run["plugin"], r, config["agent"]["role_file"]) for r in config["roles_used"][1:]}
    check("prepare writes each role's model into that run's own plugin copy",
          pins == {r: run["models"][r] for r in pins}, pins)
    check("the agent's copy holds the request and not the reference deck or the past results",
          os.listdir(os.path.join(run["plugin"], "conformance")) == ["sample"])
    prompt = open(os.path.join(run["dir"], "prompt.txt"), encoding="utf-8").read()
    other = compare.run_of(root, "all-haiku-1")
    check("the prompt names this run's folders and no other run's",
          run["deck"] in prompt and run["pack"] in prompt and run["plugin"] in prompt and other["dir"] not in prompt,
          prompt)
    check("launch.sh and the exact command are written",
          os.access(os.path.join(root, "launch.sh"), os.X_OK)
          and run["models"]["orchestrator"] in open(os.path.join(run["dir"], "command.txt")).read())
    _, said = quiet(compare.preflight, root, config, run, False)
    check("preflight passes on a fresh run", "FAIL" not in said, said)
    with open(os.path.join(run["deck"], "left-over.txt"), "w") as f:
        f.write("x")
    ok, said = quiet(compare.preflight, root, config, run, False)
    check("preflight refuses a deck folder that is not empty", not ok and "not empty" in said, said)
    os.remove(os.path.join(run["deck"], "left-over.txt"))

    # point the comparison at the stand-in agent
    fake = os.path.join(tmp, "fake_agent.py")
    with open(fake, "w") as f:
        f.write(FAKE)
    agent = config["agent"]
    for command, kind in (("run_command", "run"), ("spawn_probe_command", "spawn"),
                          ("picture_probe_command", "picture")):
        head = [sys.executable, fake, "--kind", kind, "--model", "{model}"]
        agent[command] = head + (["--plugin-dir", "{plugin}"] if kind != "picture" else [])
    agent["log_dir"] = os.path.join(tmp, "logs")
    config["poll_seconds"] = 0.05
    compare.write_json(os.path.join(root, "model-comparison.json"), config)

    real_picture, real_deck = compare.picture, score.score_deck

    def picture(path, word):                    # the stand-in cannot see: leave it the word
        real_picture(path, word)
        with open(path + ".txt", "w") as f:
            f.write(word)
    compare.picture = picture
    score.score_deck = lambda *a, **kw: {"started": True, "slides": 7, "items_passed": 12, "items_total": 12}
    saved = dict(os.environ)
    os.environ["FAKE_LOGS"] = agent["log_dir"]
    try:
        os.environ["FAKE"] = ""
        rc, said = quiet(compare.run_all, root, ["default-1"], True, True, False)
        summary = compare.read_json(os.path.join(root, "results", "default-1.json"))
        check("a run goes through both live probes, starts, finishes and counts",
              rc == 0 and compare.run_of(root, "default-1")["status"] == "done" and not summary["invalid"]
              and summary["clean"], said + json.dumps(summary.get("invalid")))
        s = summary["session"] or {}
        check("its tokens and cost come from the logs, per role",
              s.get("tokens_total") == 6 * 6110 and s.get("cost_usd", 0) > 0 and "blind-crit" in s.get("roles", {}), s)

        deck = os.path.join(tmp, "a-deck")
        os.makedirs(deck)
        compare.write_json(os.path.join(deck, "deck-state.json"), {"runner": "subagents"})
        quiet(compare.record_tokens, deck, s, os.path.join(tmp, "logs", "abc-123.jsonl"))
        line = compare.read_json(os.path.join(deck, "deck-state.json"))
        check("--record writes the run's tokens, dollars and roles into deck-state and keeps the rest",
              line.get("runner") == "subagents" and line["tokens"]["total"] == s["tokens_total"]
              and line["tokens"]["cost_usd"] == s["cost_usd"] and line["tokens"]["sessions"] == ["abc-123"]
              and "blind-crit" in line["tokens"]["by_role"], line)
        two = compare.merge_sessions([s, s])
        check("a deck built over two sessions adds them up, role by role",
              two["tokens_total"] == 2 * s["tokens_total"] and abs(two["cost_usd"] - 2 * s["cost_usd"]) < 0.01
              and two["roles"]["blind-crit"]["tokens"] == 2 * s["roles"]["blind-crit"]["tokens"], two)

        import compare_score
        gp = {"roles": {"general-purpose": {"models": ["claude-opus-5-5"]}}}
        check("the orchestrator's unnamed helper counts when it ran the orchestrator's model",
              compare_score.model_problems(gp, {"orchestrator": "claude-opus-5-5"}) == []
              and compare_score.model_problems(gp, {"orchestrator": "claude-sonnet-5-5"})
              and compare_score.model_problems({"roles": {"other-helper": {"models": ["x"]}}},
                                               {"orchestrator": "x"}), gp)
        os.environ["FAKE"] = "wrong"
        quiet(compare.redo, root, "default-1")
        rc, said = quiet(compare.run_all, root, ["default-1"], True, False, False)
        summary = compare.read_json(os.path.join(root, "results", "default-1.json"))
        check("a role that ran another model: the run does not count and the loop stops",
              rc == 1 and any("deck-designer ran some-other-model" in w for w in summary["invalid"]), said)
        os.environ["FAKE"] = "swapped"
        quiet(compare.redo, root, "default-1")
        rc, said = quiet(compare.run_all, root, ["default-1"], True, True, False)
        check("subagents on another model: the live probe fails and the run never starts",
              rc == 1 and compare.run_of(root, "default-1")["status"] == "prepared"
              and "ran ['some-other-model']" in said, said)

        os.environ["FAKE"] = "leak"
        rc, said = quiet(compare.run_all, root, ["default-1"], True, True, False)
        check("a user's standing instructions reaching the session: the run never starts",
              rc == 1 and compare.run_of(root, "default-1")["status"] == "prepared" and "NOTES.md" in said, said)

        os.environ["FAKE"] = "limit"
        rc, said = quiet(compare.run_all, root, ["all-haiku-1"], True, False, False)
        check("the provider's limit marks the run void and stops",
              rc == 1 and compare.run_of(root, "all-haiku-1")["status"] == "void" and "redo" in said, said)
        quiet(compare.redo, root, "all-haiku-1")
        check("redo gives a fresh run and keeps the old one aside",
              compare.run_of(root, "all-haiku-1")["status"] == "prepared"
              and any(n.startswith("all-haiku-1-") for n in os.listdir(os.path.join(root, "old"))))
        os.environ["FAKE"] = ""
        rc, said = quiet(compare.run_all, root, ["all-haiku-1"], True, True, False)
        summary = compare.read_json(os.path.join(root, "results", "all-haiku-1.json"))
        check("a one-model mix counts, its model forced on every subagent",
              rc == 0 and not summary["invalid"], said + json.dumps(summary["invalid"]))
        score.score_deck = lambda *a, **kw: (_ for _ in ()).throw(AssertionError("scored again"))
        compare.write_json(os.path.join(root, "results", "all-haiku-1.judge.json"), {"findings_mean": 3.0})
        _, said = quiet(compare.collect, root)
        text = open(os.path.join(root, "results", "results.md"), encoding="utf-8").read()
        check("collect takes the judge's numbers into the run folder's tables without scoring the decks again",
              re.search(r"\| all-haiku-1 \| yes \| done \| 12/12 \| 3\.0 \|", text), text[-900:])
    finally:
        compare.picture, score.score_deck = real_picture, real_deck
        os.environ.clear()
        os.environ.update(saved)


def main():
    unit()
    if not lib.acme_pack():
        print("SKIP  end to end: the ACME pack is not in this checkout")
    else:
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="imprimatur-compare-"))
        try:
            end_to_end(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
