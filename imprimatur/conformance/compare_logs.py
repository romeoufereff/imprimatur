"""Reads what a run's session left: which model each role really ran, tokens per request, wall
time, the hooks' refusals, the messages a person sent. One log format so far (`claude-code`:
a session .jsonl with its subagents' files beside it, plus the command's streamed output);
another agent adds a reader that returns the same dictionary.

Nothing here names a model: names come from the logs and are priced from the settings file."""
import glob
import json
import os
import re
from datetime import datetime

TOKEN_KEYS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")


def read_jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    out.append(rec)
    except OSError:
        pass
    return out


def find_session(session_id, log_dir):
    """The session's main transcript, wherever the agent filed it. None when it left none."""
    root = os.path.expanduser(log_dir)
    hits = glob.glob(os.path.join(root, "*", session_id + ".jsonl"))
    return hits[0] if hits else None


def transcripts(main_path, agent):
    """[(role, path)]: the main session is the orchestrator; each subagent file is the role its
    sidecar names, without the plugin's prefix."""
    out = [("orchestrator", main_path)]
    for path in sorted(glob.glob(os.path.join(main_path[: -len(".jsonl")], "subagents", "agent-*.jsonl"))):
        try:
            with open(path[: -len(".jsonl")] + ".meta.json", encoding="utf-8") as f:
                kind = json.load(f).get("agentType") or "unknown"
        except (OSError, ValueError):
            kind = "unknown"
        prefix = agent.get("role_prefix", "")
        if prefix and kind.startswith(prefix):
            kind = kind[len(prefix):]
        out.append((agent.get("builtin_roles", {}).get(kind, kind), path))
    return out


def requests_in(records, role):
    """One row per model request. A reply is logged once per content block with the same id, so
    the entry with the most output tokens stands for the request."""
    best = {}
    for r in records:
        if r.get("type") != "assistant":
            continue
        m = r.get("message") or {}
        u, mid, model = m.get("usage"), m.get("id"), m.get("model")
        if not u or not mid or not model or model.startswith("<"):
            continue
        if mid not in best or (u.get("output_tokens") or 0) >= (best[mid][1].get("output_tokens") or 0):
            best[mid] = (model, u)
    rows = []
    for model, u in best.values():
        split = u.get("cache_creation") or {}
        w5, w1 = split.get("ephemeral_5m_input_tokens"), split.get("ephemeral_1h_input_tokens")
        if w5 is None and w1 is None:
            w5, w1 = u.get("cache_creation_input_tokens"), 0
        rows.append({"role": role, "model": model, "input": u.get("input_tokens") or 0,
                     "cache_write_5m": w5 or 0, "cache_write_1h": w1 or 0,
                     "cache_read": u.get("cache_read_input_tokens") or 0,
                     "output": u.get("output_tokens") or 0})
    return rows


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def human_messages(records):
    """The messages a person (or the script that started the run) sent: not tool results, not
    what the agent's harness injected."""
    out = []
    for r in records:
        if r.get("type") != "user" or r.get("isMeta") or r.get("isCompactSummary") or r.get("isSidechain"):
            continue
        content = (r.get("message") or {}).get("content")
        if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            continue
        origin = r.get("origin")
        if origin and origin.get("kind") != "human":
            continue
        text = _text(content).strip()
        if text and not text.startswith(("<task-notification", "<system-reminder", "[Request interrupted")):
            out.append(text)
    return out


def hook_counts(records, events):
    """stop_blocks: a role was not allowed to stop (its slides failed QA). denials: a tool call a
    hook refused. static_fails: a slide write that came back with a failing static verdict.
    `events` is the agent's names for those hooks (`hook_events` in the settings file)."""
    stops, denials, static = set(), set(), set()
    for k, r in enumerate(records):
        a = r.get("attachment") or {}
        if r.get("type") != "attachment":
            continue
        key = a.get("toolUseID") or k
        if a.get("type") == "hook_blocking_error" and a.get("hookEvent") in events.get("stop", []):
            stops.add(key)
        if a.get("hookEvent") == events.get("before_tool") and re.search(r'"permissionDecision"\s*:\s*"deny"', a.get("stdout") or ""):
            denials.add(key)
        if a.get("type") == "hook_additional_context":
            c = a.get("content")
            if "STATIC FAIL" in (" ".join(map(str, c)) if isinstance(c, list) else str(c)):
                static.add(key)
    return len(stops), len(denials), len(static)


def last_reply(records):
    """A subagent's report: its last text, or the message of its hand-back call."""
    for r in reversed(records):
        if r.get("type") == "assistant":
            content = (r.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use" \
                        and block.get("name") == "SubagentHandback":
                    return str((block.get("input") or {}).get("message") or "")
            t = _text(content).strip()
            if t:
                return t
    return ""


def instruction_files(records):
    """The instruction files (a user's or a project's standing notes) the session loaded."""
    return [f.get("path", "?") for r in records if r.get("type") == "attachment"
            for a in [r.get("attachment") or {}] if a.get("type") == "instructions"
            for f in a.get("files") or [] if isinstance(f, dict)]


def outside(paths, folder):
    """The paths that are not inside `folder`."""
    base = os.path.realpath(folder) + os.sep
    return sorted({p for p in paths if not os.path.realpath(p).startswith(base)})


def tool_inputs(records):
    """Every tool call's input as one string per call (to see which paths a run touched)."""
    for r in records:
        if r.get("type") != "assistant":
            continue
        content = (r.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                yield json.dumps(b.get("input"), ensure_ascii=False)


def _time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def analyze(main_path, agent):
    out = {"requests": [], "roles": {}, "stop_blocks": 0, "hook_denials": 0, "static_fails": 0,
           "wall_minutes": None, "first_message": "", "human_messages": 0, "reports": {}, "tool_inputs": [], "instruction_files": []}
    times = []
    for role, path in transcripts(main_path, agent):
        records = read_jsonl(path)
        rows = requests_in(records, role)
        out["requests"] += rows
        info = out["roles"].setdefault(role, {"models": [], "instances": 0})
        info["instances"] += 1
        info["models"] = sorted(set(info["models"]) | {r["model"] for r in rows})
        s, d, f = hook_counts(records, agent.get("hook_events", {}))
        out["stop_blocks"] += s
        out["hook_denials"] += d
        out["static_fails"] += f
        times += [t for t in (_time(r.get("timestamp")) for r in records if r.get("timestamp")) if t]
        out["tool_inputs"] += list(tool_inputs(records))
        out["instruction_files"] += instruction_files(records)
        if role == "orchestrator":
            said = human_messages(records)
            out["first_message"] = said[0] if said else ""
            out["human_messages"] = len(said)
        else:
            out["reports"].setdefault(role, []).append(last_reply(records))
    if times:
        out["wall_minutes"] = round((max(times) - min(times)).total_seconds() / 60, 1)
    return out


def stream_result(path):
    """The command's own streamed output: the init event (which model, which plugin) and the
    final result event (cost as the agent counts it, error or not)."""
    init, result = {}, {}
    for r in read_jsonl(path):
        if r.get("type") == "system" and r.get("subtype") == "init":
            init = r
        elif r.get("type") == "result":
            result = r
    return init, result


def price(rows, models):
    """(USD, [models with no price]). Each request is priced by itself: a tier depends on the
    length of that request's prompt."""
    total, unpriced = 0.0, set()
    for r in rows:
        table = models.get(r["model"]) or models.get(re.sub(r"-\d{8}$", "", r["model"]))
        if not table:
            unpriced.add(r["model"])
            continue
        prompt = r["input"] + r["cache_write_5m"] + r["cache_write_1h"] + r["cache_read"]
        tier = next(t for t in table["tiers"] if t.get("up_to_prompt") is None or prompt <= t["up_to_prompt"])
        total += sum(r[k] * tier[k] for k in TOKEN_KEYS) / 1e6
    return round(total, 4), sorted(unpriced)


def same_model(ran, planned):
    """A log may add a date to the name that was asked for."""
    return ran == planned or re.sub(r"-\d{8}$", "", ran) == planned
