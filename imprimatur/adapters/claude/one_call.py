#!/usr/bin/env python3
"""One question to a model, one answer, no agent around it.

An agent starts with 14,000 to 56,000 tokens of tools, skills and instructions and pays for them
in every agent anew. A step that needs no tools (draw this slide, judge these pictures) does not
need them: this sends a system prompt, a text and pictures through Claude Code's print mode with
every customization off (about 600 tokens of its own) and returns the reply and what it cost in tokens.

stdin   {"model": "...", "effort": "low|medium|high" or null, "system": "...", "text": "...",
         "images": ["/abs/a.png", …], "timeout": 600}
stdout  {"ok": true, "text": "...", "model": "...", "seconds": 1.2,
         "usage": {"input", "cache_write_5m", "cache_write_1h", "cache_read", "output"}}
        or {"ok": false, "error": "..."}; exit 0 either way, 2 on a bad request.

The five-minute cache is asked for: the calls of one deck follow each other within it, and the
one-hour cache costs 60 % more to write.
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

# What a parent session leaves in the environment and a call of its own must not inherit.
DROP = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_EFFORT", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SIMPLE")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def message(text, images):
    """The user message: each picture after its file name, then the text."""
    content = []
    for path in images:
        kind = TYPES.get(os.path.splitext(path)[1].lower())
        if not kind:
            raise ValueError(f"not a picture this can send: {path}")
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        content += [{"type": "text", "text": f"Picture {os.path.basename(path)}:"},
                    {"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}}]
    return {"type": "user", "message": {"role": "user", "content": content + [{"type": "text", "text": text}]}}


def command(model, effort, system_file):
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--system-prompt-file", system_file,
           "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
           "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    return cmd + (["--effort", effort] if effort else [])


def read_stream(out):
    """The reply and its tokens from the streamed lines."""
    res, model, texts = None, None, []
    for line in out.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        if r.get("type") == "assistant":
            m = r.get("message") or {}
            model = m.get("model") or model
            texts += [b.get("text") or "" for b in m.get("content") or [] if isinstance(b, dict) and b.get("type") == "text"]
        elif r.get("type") == "result":
            res = r
    if res is None:
        return {"ok": False, "error": "no result line"}
    if res.get("is_error") or res.get("subtype") != "success":
        return {"ok": False, "error": str(res.get("result") or res.get("subtype"))[:400]}
    u = res.get("usage") or {}
    split = u.get("cache_creation") or {}
    w1 = split.get("ephemeral_1h_input_tokens") or 0
    return {"ok": True, "text": res.get("result") or "".join(texts), "model": model,
            "usage": {"input": u.get("input_tokens") or 0, "cache_write_1h": w1,
                      "cache_write_5m": (u.get("cache_creation_input_tokens") or 0) - w1,
                      "cache_read": u.get("cache_read_input_tokens") or 0, "output": u.get("output_tokens") or 0}}


def ask(req):
    if not shutil.which("claude"):
        return {"ok": False, "error": "the claude command is not on the path"}
    env = {k: v for k, v in os.environ.items() if k not in DROP}
    env["FORCE_PROMPT_CACHING_5M"] = "1"
    t = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="one-call-") as tmp:      # an empty folder: no project files to pick up
        system = os.path.join(tmp, "system.md")
        with open(system, "w", encoding="utf-8") as f:
            f.write(req["system"])
        line = json.dumps(message(req["text"], req.get("images") or [])) + "\n"
        try:
            p = subprocess.run(command(req["model"], req.get("effort"), system), input=line, cwd=tmp, env=env,
                               capture_output=True, text=True, timeout=req.get("timeout") or 600)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"no answer in {req.get('timeout') or 600} s"}
    r = read_stream(p.stdout)
    if not r["ok"] and r["error"] == "no result line":
        r["error"] += f" (exit {p.returncode}): {p.stderr.strip()[-300:]}"
    return {**r, "seconds": round(time.monotonic() - t, 1)}


def main():
    try:
        req = json.load(sys.stdin)
        req["model"], req["system"], req["text"]
    except (ValueError, KeyError, TypeError) as e:
        print(json.dumps({"ok": False, "error": f"bad request: {e!r}"}))
        return 2
    try:
        print(json.dumps(ask(req)))
    except (OSError, ValueError) as e:
        print(json.dumps({"ok": False, "error": str(e)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
