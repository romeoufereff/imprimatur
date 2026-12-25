#!/usr/bin/env python3
"""What each agent of a run cost, and which kind of token the money went to.

`session_stats.py` compares shares of a bill in units; this one prices every request from the
price list in `conformance/model-comparison.json` and splits the cache writes by their cause,
because each cause has another cure:

  start     the agent's first prompt: general instructions, tool descriptions, its own prompt.
            Cure: an agent with few tools and a short prompt.
  growth    what each turn added: command output, pictures, the agent's own words.
            Cure: shorter reports, fewer and smaller pictures.
  rewrite   text that had been in the cache and was written to it again, because the agent
            waited longer than the cache lives (five minutes by default).
            Cure: do not hold an agent open while it waits; end its turn, start a fresh one.

    agent_cost.py <session.jsonl | folder of agent-*.jsonl | agent.jsonl …>
                  [--since ISO] [--until ISO] [--match TEXT] [--json]

--since / --until count the requests made in that window; --match keeps the agents whose
description or role holds TEXT. Prints numbers only, never a word from the transcripts.
"""
import argparse
import datetime
import glob
import json
import os
import struct
import base64
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFORMANCE = os.path.join(HERE, "..", "..", "conformance")
sys.path.insert(0, CONFORMANCE)
from compare_logs import price, read_jsonl  # noqa: E402

KINDS = ("start", "growth", "rewrite", "read", "input", "output")
PATCH = 28            # one visual token is a 28 × 28 px block
MAX_EDGE, MAX_VISUAL = 2576, 4784   # high-resolution tier (Claude 4.7 and later)


def load_prices(path=None):
    with open(path or os.path.join(CONFORMANCE, "model-comparison.json"), encoding="utf-8") as f:
        return json.load(f)["models"]


def when(s):
    try:
        t = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()


def picture_tokens(w, h):
    """Visual tokens of a picture. Over the limit it is scaled down first, here by the area or
    the edge, whichever binds: right to within a row of blocks."""
    scale = min(1.0, MAX_EDGE / max(w, h))
    if -(-w * scale // PATCH) * -(-h * scale // PATCH) > MAX_VISUAL:
        scale = min(scale, (MAX_VISUAL * PATCH * PATCH / (w * h)) ** 0.5)
    return int(min(MAX_VISUAL, -(-w * scale // PATCH) * -(-h * scale // PATCH)))


def png_size(data):
    """(width, height) from the start of a base64 PNG, else None."""
    try:
        head = base64.b64decode(data[:64])
    except (ValueError, TypeError):
        return None
    return struct.unpack(">II", head[16:24]) if head[:8] == b"\x89PNG\r\n\x1a\n" else None


def requests(records):
    """One entry per model request, in order: a reply is logged once per content block."""
    out, at = [], {}
    for r in records:
        m = r.get("message") or {}
        u, mid, model = m.get("usage"), m.get("id"), m.get("model")
        if r.get("type") != "assistant" or not u or not mid or not model or model.startswith("<"):
            continue
        split = u.get("cache_creation") or {}
        w5, w1 = split.get("ephemeral_5m_input_tokens"), split.get("ephemeral_1h_input_tokens")
        if w5 is None and w1 is None:
            w5, w1 = u.get("cache_creation_input_tokens"), 0
        row = {"model": model, "t": when(r.get("timestamp")), "input": u.get("input_tokens") or 0,
               "cache_write_5m": w5 or 0, "cache_write_1h": w1 or 0,
               "cache_read": u.get("cache_read_input_tokens") or 0, "output": u.get("output_tokens") or 0}
        if mid not in at:
            at[mid] = len(out)
            out.append(row)
        elif row["output"] >= out[at[mid]]["output"]:
            row["t"] = out[at[mid]]["t"] or row["t"]
            out[at[mid]] = row
    return out


def split_writes(rows):
    """Adds start / growth / rewrite (tokens) to each request, from what stood in the prompt of
    the request before it."""
    before = None
    for r in rows:
        write = r["cache_write_5m"] + r["cache_write_1h"]
        r["prompt"] = write + r["cache_read"] + r["input"]
        again = 0 if before is None else min(write, max(0, before - r["cache_read"]))
        r["start"] = write if before is None else 0
        r["rewrite"] = again
        r["growth"] = 0 if before is None else write - again
        before = r["prompt"]
    return rows


def cost_by_kind(rows, models):
    """USD per kind of token. Each request is priced by itself, since a tier depends on the
    length of its prompt; its writes are shared out by the split above."""
    out, unpriced = dict.fromkeys(KINDS, 0.0), set()
    zero = {"input": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "output": 0}
    for r in rows:
        whole, missing = price([r], models)
        unpriced.update(missing)
        if missing:
            continue
        # one kind at a time, at the tier of the whole prompt
        table = models.get(r["model"]) or next(v for k, v in models.items() if r["model"].startswith(k))
        tier = next(t for t in table["tiers"] if t.get("up_to_prompt") is None or r["prompt"] <= t["up_to_prompt"])
        part = {k: r[k] * tier[k] / 1e6 for k in zero}
        write = r["cache_write_5m"] + r["cache_write_1h"]
        paid = part["cache_write_5m"] + part["cache_write_1h"]
        for k in ("start", "growth", "rewrite"):
            out[k] += paid * r[k] / write if write else 0.0
        out["read"] += part["cache_read"]
        out["input"] += part["input"]
        out["output"] += part["output"]
    return out, sorted(unpriced)


def contents(records):
    """What was put into the context: pictures (and their visual tokens) and characters of
    command output, by tool."""
    names, chars, pics, visual = {}, {}, 0, 0
    for r in records:
        body = (r.get("message") or {}).get("content")
        for b in body if isinstance(body, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                names[b.get("id")] = b.get("name")
            elif b.get("type") == "tool_result":
                inner = b.get("content")
                tool = names.get(b.get("tool_use_id"), "?")
                for c in inner if isinstance(inner, list) else [{"type": "text", "text": str(inner or "")}]:
                    if c.get("type") == "image":
                        pics += 1
                        size = png_size((c.get("source") or {}).get("data") or "")
                        visual += picture_tokens(*size) if size else 0
                    elif c.get("type") == "text":
                        chars[tool] = chars.get(tool, 0) + len(c.get("text") or "")
    return {"pictures": pics, "picture_tokens": visual, "result_chars": chars}


def agent_row(path, models, since=None, until=None):
    records = read_jsonl(path)
    rows = split_writes(requests(records))      # split on the whole record, then cut the window
    rows = [r for r in rows if (not since or (r["t"] and r["t"] >= since)) and (not until or (r["t"] and r["t"] < until))]
    if not rows:
        return None
    try:
        with open(path[: -len(".jsonl")] + ".meta.json", encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        meta = {}
    usd, unpriced = cost_by_kind(rows, models)
    times = [r["t"] for r in rows if r["t"]]
    return {"name": meta.get("description") or os.path.basename(path)[: -len(".jsonl")],
            "role": meta.get("agentType") or "main", "models": sorted({r["model"] for r in rows}),
            "turns": len(rows), "first_prompt": rows[0]["prompt"], "peak_prompt": max(r["prompt"] for r in rows),
            "tokens": {"start": sum(r["start"] for r in rows), "growth": sum(r["growth"] for r in rows),
                       "rewrite": sum(r["rewrite"] for r in rows), "read": sum(r["cache_read"] for r in rows),
                       "input": sum(r["input"] for r in rows), "output": sum(r["output"] for r in rows)},
            "usd": {k: round(v, 4) for k, v in usd.items()}, "total_usd": round(sum(usd.values()), 4),
            "minutes": round((max(times) - min(times)).total_seconds() / 60, 1) if times else 0.0,
            "started": min(times).isoformat() if times else None, "unpriced": unpriced, **contents(records)}


def find_agents(paths):
    out = []
    for p in paths:
        p = os.path.expanduser(p)
        if os.path.isdir(p):
            out += sorted(glob.glob(os.path.join(p, "*.jsonl")))
        elif os.path.isfile(p):
            out.append(p)
            out += sorted(glob.glob(os.path.join(p[: -len(".jsonl")], "subagents", "*.jsonl")))
        else:
            sys.exit(f"agent_cost: no such file or folder: {p}")
    return out


def total(rows):
    t = {"agents": len(rows), "turns": sum(r["turns"] for r in rows), "pictures": sum(r["pictures"] for r in rows),
         "tokens": {k: sum(r["tokens"][k] for r in rows) for k in KINDS},
         "usd": {k: round(sum(r["usd"][k] for r in rows), 4) for k in KINDS}}
    t["total_usd"] = round(sum(r["total_usd"] for r in rows), 4)
    t["unpriced"] = sorted({m for r in rows for m in r["unpriced"]})
    return t


def table(rows, t):
    head = f"{'agent':34s} {'turns':>5s} {'min':>6s} {'first':>7s} {'peak':>7s} {'pics':>4s} " + " ".join(f"{k + ' $':>9s}" for k in KINDS) + f" {'total $':>8s}"
    lines = [head]
    for r in rows:
        lines.append(f"{r['name']:34.34s} {r['turns']:5d} {r['minutes']:6.1f} {r['first_prompt']:7d} {r['peak_prompt']:7d} "
                     f"{r['pictures']:4d} " + " ".join(f"{r['usd'][k]:9.2f}" for k in KINDS) + f" {r['total_usd']:8.2f}")
    lines.append(f"{'TOTAL ' + str(t['agents']) + ' agents':34s} {t['turns']:5d} {'':6s} {'':7s} {'':7s} {t['pictures']:4d} "
                 + " ".join(f"{t['usd'][k]:9.2f}" for k in KINDS) + f" {t['total_usd']:8.2f}")
    if t["unpriced"]:
        lines.append("NOT PRICED (no entry in model-comparison.json), so the total is too low: " + ", ".join(t["unpriced"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--match", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    for flag in ("since", "until"):
        if getattr(a, flag) and not when(getattr(a, flag)):
            sys.exit(f"agent_cost: --{flag} is not an ISO time: {getattr(a, flag)}")
    models = load_prices()
    rows = [r for r in (agent_row(p, models, when(a.since) if a.since else None, when(a.until) if a.until else None)
                        for p in find_agents(a.paths)) if r]
    rows = [r for r in rows if a.match.lower() in (r["name"] + " " + r["role"]).lower()]
    if not rows:
        sys.exit("agent_cost: no request in that window")
    rows.sort(key=lambda r: r["started"] or "")
    t = total(rows)
    print(json.dumps({"agents": rows, "total": t}, indent=1) if a.json else table(rows, t))


if __name__ == "__main__":
    main()
