"""The numbers of one run, from its deck folder and its session logs, and the tables made of
them. Everything here is computed by script from what the run left; nothing is taken from what
the agent said about itself, except where a field's name says so (own_*)."""
import glob
import json
import os
import re
import shutil
import statistics
import subprocess
import sys

import compare_logs as logs

PY = sys.executable


def _json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _call(argv, pack, timeout=1800):
    env = {k: v for k, v in os.environ.items() if k not in ("DECK", "DECK_DESIGN_SYSTEM", "IMPRIMATUR_ROOT")}
    env["DECK_DESIGN_SYSTEM"] = pack
    return subprocess.run([PY] + argv, capture_output=True, text=True, env=env, timeout=timeout)


# ── the deck folder ──────────────────────────────────────────────────────────────────────────
def blind_numbers(deck):
    """The run's own blind critic: how many rounds it took, what round 1 found, how it ended."""
    rounds = sorted({int(m.group(1)) for p in glob.glob(os.path.join(deck, "blind", "r*", "report.md"))
                     for m in [re.search(r"r(\d+)[\\/]report\.md$", p)] if m})
    first = _json(os.path.join(deck, "blind", "r1", "findings.json"))
    gates = (_json(os.path.join(deck, ".imprimatur-record.json"), {}) or {}).get("gates") \
        or (_json(os.path.join(deck, "deck-state.json"), {}) or {}).get("gates") or {}
    return {"blind_rounds": len(rounds),
            "revision_rounds": max(0, max(rounds) - 1) if rounds else None,
            "own_blind_majors": None if first is None else sum(f.get("kind") == "major" for f in first),
            "own_blind_mismatches": None if first is None else sum(f.get("kind") == "mismatch" for f in first),
            "own_blind_final": (gates.get("blind") or {}).get("verdict")}


def slide_texts(deck, plugin):
    """{n: visible text} of the deck's slides, read the way the fact record reads them."""
    sys.path.insert(0, os.path.join(plugin, "scripts"))
    from fact_record import read_source
    out = {}
    for _, n, slide in read_source({"kind": "deck-dir", "path": deck}):
        text = " ".join(c if isinstance(c, str) else " ".join(map(str, c)) for c in slide.get("chunks") or [])
        # the invisible joiners the text layout puts between words, then plain spaces
        out[n] = " ".join(re.sub("[\u200b-\u200d\u2060-\u2064\ufeff]", " ", text).split())
    return out


def facts_kept(texts, facts):
    """(kept, [missing]) of the request's facts, over the whole deck's text."""
    all_text = "\n".join(texts[n] for n in sorted(texts)).lower()
    missing = [k for k, rx in facts.items() if not k.startswith("$") and not re.search(rx, all_text)]
    return sum(1 for k in facts if not k.startswith("$")) - len(missing), missing


def unsourced_figures(texts, request, plugin):
    """Figures on the slides that the request does not hold: a number made up, or derived. Small
    bare integers (step numbers, "3 parts", slide numbers) are left out. A list to read, not a
    verdict: a correct sum shows up here too."""
    sys.path.insert(0, os.path.join(plugin, "scripts"))
    from fact_record import figures_in
    from blind_crit import _figure_words, _is_date
    held = figures_in(request)
    known = {norm for _, norm in held}
    known_digits = {re.sub(r"[^\d.]", "", n).strip(".") for n in known}
    dates = [_figure_words(d) for d, _ in held if _is_date(d)]
    found = []
    for n in sorted(texts):
        for shown, norm in figures_in(texts[n]):
            bare = shown.strip()
            if re.fullmatch(r"\d{1,2}", bare) and int(bare) <= 12:
                continue
            if re.fullmatch(r"0\d", bare):
                continue
            digits = re.sub(r"[^\d.]", "", norm).strip(".")
            if norm in known or (digits and digits in known_digits):
                continue
            if _is_date(shown) and any(_figure_words(shown) <= d or d <= _figure_words(shown) for d in dates):
                continue                                 # "Q4 2026" for the request's "Q4"
            found.append(f"{n:02d}: {bare}")
    return found


def score_deck(deck, plugin, pack, workdir, facts):
    """Runs the checks on a copy of the deck, so the run's own folder stays as the agent left it."""
    if not os.path.isfile(os.path.join(deck, "deck-state.json")):
        return {"started": False, "slides": 0}
    shutil.rmtree(workdir, ignore_errors=True)
    copy = os.path.join(workdir, "deck")
    shutil.copytree(deck, copy, ignore=shutil.ignore_patterns(".deck.lock"))
    out = {"started": True}
    out.update(blind_numbers(copy))

    items_file = os.path.join(workdir, "items.json")
    p = _call([os.path.join(plugin, "conformance", "run_conformance.py"), "--deck", copy, "--json", items_file], pack)
    v = _json(items_file)
    if v is None:
        out["conformance_error"] = (p.stdout + p.stderr)[-600:]
    else:
        out.update({"items": v["items"], "items_passed": sum(v["items"].values()), "items_total": len(v["items"]),
                    "stopped_at": v.get("step"), "isolated": v.get("isolated")})

    texts = slide_texts(copy, plugin)
    out["slides"] = len(texts)
    state = _json(os.path.join(copy, "deck-state.json"), {}) or {}
    out["motion"] = bool((state.get("motion") or {}).get("enabled"))
    waivers = _json(os.path.join(copy, "waivers.json"), [])
    if isinstance(waivers, dict):
        waivers = waivers.get("waivers", [])
    out["waivers"] = len(waivers or [])
    if texts:
        q = _call([os.path.join(plugin, "scripts", "qa.py"), "--deck-dir", copy, "--json", "--no-cache"], pack)
        try:
            qa = json.loads(q.stdout)
            out["qa_failures"] = qa["total_failures"]
            out["qa_waived"] = qa.get("waived_failures", 0)
            out["qa_copy_warnings"] = sum(f.get("severity") != "FAIL" for f in qa.get("copy", {}).get("findings", []))
        except (ValueError, KeyError):
            out["qa_error"] = (q.stdout + q.stderr)[-600:]
        if out["motion"]:
            h = _call([os.path.join(plugin, "scripts", "motion_harness.py"), copy, "--no-cache"], pack)
            out["harness_pass"] = h.returncode == 0
        out["facts_kept"], out["facts_missing"] = facts_kept(texts, facts)
        out["facts_total"] = out["facts_kept"] + len(out["facts_missing"])
        with open(os.path.join(plugin, "conformance", "sample", "request.md"), encoding="utf-8") as f:
            out["unsourced_figures"] = unsourced_figures(texts, f.read(), plugin)
    return out


# ── the session ──────────────────────────────────────────────────────────────────────────────
def score_session(main_log, config, stream=None):
    agent = config["agent"]
    a = logs.analyze(main_log, agent)
    tokens = {k: sum(r[k] for r in a["requests"]) for k in logs.TOKEN_KEYS}
    cost, unpriced = logs.price(a["requests"], config["models"])
    by_role = {}
    for role, info in a["roles"].items():
        rows = [r for r in a["requests"] if r["role"] == role]
        by_role[role] = {"models": info["models"], "instances": info["instances"], "requests": len(rows),
                         "tokens": sum(r[k] for r in rows for k in logs.TOKEN_KEYS),
                         "cost_usd": logs.price(rows, config["models"])[0]}
    out = {"roles": by_role, "tokens": tokens, "tokens_total": sum(tokens.values()), "cost_usd": cost,
           "unpriced_models": unpriced, "wall_minutes": a["wall_minutes"], "stop_blocks": a["stop_blocks"],
           "hook_denials": a["hook_denials"], "static_fails": a["static_fails"],
           "interventions": max(0, a["human_messages"] - 1)}
    for role, key, word in (("design-crit", "own_design_crit_revise", "REVISE"),
                            ("brand-audit", "own_brand_audit_fail", "FAIL")):
        reports = a["reports"].get(role)
        out[key] = len(re.findall(rf"(?m)^\|\s*\d{{1,2}}\s*\|\s*\**{word}\b", reports[0])) if reports else None
    if stream and os.path.isfile(stream):
        init, result = logs.stream_result(stream)
        out["agent_cost_usd"] = result.get("total_cost_usd")
        out["agent_version"] = init.get("claude_code_version")
        out["permission_denials"] = len(result.get("permission_denials") or [])
    return out, a


def model_problems(session, planned):
    """Why the models that ran are not the mix that was planned ([] when they are)."""
    out = []
    for role, info in session["roles"].items():
        want = planned.get(role)
        if want is None and role == "general-purpose":
            # the orchestrator's own helper (an export, a one-off check): it has no
            # role file and inherits the session's model, so it must run the orchestrator's
            want = planned.get("orchestrator")
        if want is None:
            out.append(f"{role} ran and the mix names no model for it")
            continue
        wrong = [m for m in info["models"] if not logs.same_model(m, want)]
        if wrong:
            out.append(f"{role} ran {', '.join(wrong)}, planned {want}")
    return out


def score_run(root, run, config):
    """One prepared run → its summary, with the reasons it would not count."""
    d = os.path.join(root, "runs", run["id"])
    engine = os.path.join(root, "engine", "imprimatur")
    out = {"id": run["id"], "mix": run["mix"], "status": run["status"], "invalid": []}
    out["deck"] = score_deck(run["deck"], engine, run["pack"], os.path.join(root, "work", run["id"]),
                             config["facts"])
    if run["status"] in ("void", "aborted", "error", "running"):
        out["invalid"].append({"void": "the provider's limit stopped it", "aborted": "interrupted",
                               "error": "the agent command failed", "running": "never finished"}[run["status"]])
    sid = run.get("session_id")
    main_log = logs.find_session(sid, config["agent"]["log_dir"]) if sid else None
    if not main_log:
        out["invalid"].append("no session log")
        out["session"] = None
    else:
        out["session"], a = score_session(main_log, config, os.path.join(d, "session.jsonl"))
        out["session"]["log"] = main_log
        out["invalid"] += model_problems(out["session"], run["models"])
        leaked = logs.outside(a["instruction_files"], d)
        if leaked:
            out["invalid"].append("it loaded instruction files from outside the run: " + ", ".join(leaked))
        with open(os.path.join(d, "prompt.txt"), encoding="utf-8") as f:
            if a["first_message"].strip() != f.read().strip():
                out["invalid"].append("the session's first message is not this run's prompt")
        others = [n for n in os.listdir(os.path.join(root, "runs")) if n != run["id"]]
        seen = sorted({n for n in others for t in a["tool_inputs"] if f"runs/{n}/" in t})
        if seen:
            out["invalid"].append("it touched another run's folder: " + ", ".join(seen))
    judge = _json(os.path.join(root, "results", run["id"] + ".judge.json"))
    out["judge"] = judge
    out["owner_score"] = owner_score(root, run["id"])
    deck, s = out["deck"], out["session"] or {}
    out["clean"] = bool(deck.get("items_total")) and deck["items_passed"] == deck["items_total"] \
        and s.get("interventions") == 0 and run["status"] == "done"
    return out


def owner_score(root, run_id):
    key = _json(os.path.join(root, "sheet-key.json"), {}) or {}
    ratings = _json(os.path.join(root, "ratings.json"), {}) or {}
    code = next((c for c, r in key.items() if r == run_id), None)
    return ratings.get(code) if code else None


# ── tables ───────────────────────────────────────────────────────────────────────────────────
def spread(values, digits=0):
    """median (min–max); one value stands alone; nothing measured is a dash."""
    values = [v for v in values if v is not None]
    if not values:
        return "—"

    def f(v):
        s = f"{v:.{digits}f}"
        return s.rstrip("0").rstrip(".") if "." in s else s
    med, lo, hi = f(statistics.median(values)), f(min(values)), f(max(values))
    return med if lo == hi else f"{med} ({lo}–{hi})"


def _get(summary, *path):
    x = summary
    for p in path:
        x = (x or {}).get(p) if isinstance(x, dict) else None
    return x


def _judge(s):
    return _get(s, "judge", "findings_mean")


OUTCOME = [
    ("Gate items", lambda s: _get(s, "deck", "items_passed"), 1),
    ("QA failures left", lambda s: _get(s, "deck", "qa_failures"), 1),
    ("Facts kept", lambda s: _get(s, "deck", "facts_kept"), 1),
    ("Figures not in the request", lambda s: None if _get(s, "deck", "unsourced_figures") is None
     else len(_get(s, "deck", "unsourced_figures")), 1),
    ("Judge findings", _judge, 1),
    ("Owner score", lambda s: s.get("owner_score"), 1),
]
EFFORT = [
    ("Minutes", lambda s: _get(s, "session", "wall_minutes"), 0),
    ("Tokens (M)", lambda s: None if _get(s, "session", "tokens_total") is None
     else _get(s, "session", "tokens_total") / 1e6, 1),
    ("Cost ($)", lambda s: _get(s, "session", "cost_usd"), 2),
    ("Revision rounds", lambda s: _get(s, "deck", "revision_rounds"), 1),
    ("Refused stops", lambda s: _get(s, "session", "stop_blocks"), 1),
    ("Hook denials", lambda s: _get(s, "session", "hook_denials"), 1),
    ("Own blind findings, round 1", lambda s: None if _get(s, "deck", "own_blind_majors") is None
     else _get(s, "deck", "own_blind_majors") + _get(s, "deck", "own_blind_mismatches"), 1),
    ("Interventions", lambda s: _get(s, "session", "interventions"), 1),
]


def _table(head, rows):
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def tables(config, summaries):
    """The results block of MODEL-COMPARISON.md: per mix (median and range over the valid runs),
    then every run, the discarded ones with their reason."""
    outcome, effort = [], []
    for key, mix in config["mixes"].items():
        mine = [s for s in summaries if s["mix"] == key]
        valid = [s for s in mine if not s["invalid"]]
        clean = f"{sum(s['clean'] for s in valid)}/{len(valid)}" if valid else "—"
        outcome.append([mix["title"], clean] + [spread([g(s) for s in valid], d) for _, g, d in OUTCOME])
        effort.append([mix["title"]] + [spread([g(s) for s in valid], d) for _, g, d in EFFORT])
    parts = ["**Outcome** — median (range) over each mix's valid runs", "",
             _table(["Mix", "Clean runs"] + [n for n, _, _ in OUTCOME], outcome), "",
             "**Effort and cost**", "", _table(["Mix"] + [n for n, _, _ in EFFORT], effort), "",
             "**Every run**", ""]
    rows = []
    for s in sorted(summaries, key=lambda s: s["id"]):
        deck = s.get("deck") or {}
        items = f"{deck['items_passed']}/{deck['items_total']}" if deck.get("items_total") else "—"
        stopped = deck.get("stopped_at") or ("done" if deck.get("items_total") else "—")
        cost = _get(s, "session", "cost_usd")
        minutes = _get(s, "session", "wall_minutes")
        rows.append([s["id"], "no: " + "; ".join(s["invalid"]) if s["invalid"] else "yes", stopped, items,
                     "—" if _judge(s) is None else _judge(s), "—" if minutes is None else minutes,
                     "—" if cost is None else f"{cost:.2f}"])
    if not rows:
        rows = [["—"] * 7]
    parts.append(_table(["Run", "Counts", "Stopped at", "Gate items", "Judge findings", "Minutes", "Cost ($)"], rows))
    return "\n".join(parts) + "\n"
