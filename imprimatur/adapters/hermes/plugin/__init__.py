"""
imprimatur's early checks in Hermes Agent: a plugin that hands each tool call to
hooks/dispatch.py, which runs the pipeline.json bindings that apply (the same checks the other
agents' hooks run) and answers {block, reason, context}.

  pre_tool_call          terminal → before-shell, read_file and vision_analyze → before-read,
                         write_file (and an added file in a patch) → before-write;
                         a refusal returns {"action": "block", "message": reason}
  transform_tool_result  write_file / patch → after-file-change, terminal → after-shell; the
                         context (a static verdict, an export summary) is appended to the tool
                         result the model reads
  subagent_start         remembers which sessions are roles, and which role each one is
It also sets IMPRIMATUR_AGENT=hermes, so `imprimatur next` knows which words to print.

Install: link this folder as $HERMES_HOME/plugins/imprimatur and enable it
(`hermes plugins enable imprimatur`). See adapters/README.md.

What Hermes does, from its source and measured with a scripted model (v1.0.0, 2026-12-10):
  - the tool hooks fire inside delegate_task subagents too, and a block there stops the call
  - a post_tool_call return value reaches nobody; transform_tool_result's string replaces the
    result the model reads
  - subagent_start carries child_session_id and child_goal; a subagent's tool hooks carry that
    session id and a task_id starting "sa-"
  - the hooks run in Hermes' background process, whose working directory is Hermes' own install
    folder: a relative path is resolved with Hermes' own resolver for the calling task
  - a pre_tool_call callback that runs longer than 30 s blocks the tool, so this one gives its
    checks BUDGET seconds and then lets the call through
  - a one-shot run may start only delegation.oneshot_max_children subagents (2 by default, seen in
    a live run); the config fragment raises it

Fails open: if Python or the engine is missing, or anything here raises, the tool runs unchecked.
The exporters still run the export door themselves.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time

logger = logging.getLogger(__name__)

ADAPTER = "hermes"
HERE = os.path.dirname(os.path.realpath(__file__))
BUDGET = 25.0                       # seconds for all the checks of one hook call
ROLE_LINE_RE = re.compile(r"imprimatur role:\s*([a-z][a-z-]*)", re.I)

_roles = {}                         # a subagent's session id → its role name, or "" until known
_pending = {}                       # tool_call_id → context a before-check wants the model to read
_PENDING_MAX = 256


def root():
    """The imprimatur/ folder: IMPRIMATUR_ROOT when set, else three levels above this file."""
    return os.environ.get("IMPRIMATUR_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))


def python():
    """A Python for the engine: IMPRIMATUR_PYTHON, else the first python3 on PATH that is not
    part of Hermes' own runtime (which has none of the engine's packages)."""
    if os.environ.get("IMPRIMATUR_PYTHON"):
        return os.environ["IMPRIMATUR_PYTHON"]
    own = [os.path.realpath(p) + os.sep for p in (sys.prefix, sys.base_prefix)]
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep)
            if d and not any((os.path.realpath(d) + os.sep).startswith(o) for o in own)]
    return shutil.which("python3", path=os.pathsep.join(dirs)) or shutil.which("python3") or sys.executable


def resolve(path, task_id):
    """`path` as Hermes' file tools would read it for this task (they follow the task's own
    terminal directory). Falls back to the session's start directory."""
    path = os.path.expanduser(str(path or ""))
    if os.path.isabs(path):
        return path
    try:
        from terminal_backends.workspace_paths import _resolve_path_for_task
        return str(_resolve_path_for_task(path or ".", task_id or "default"))
    except Exception:
        pass
    try:
        from agent.runtime_cwd import resolve_agent_cwd
        base = str(resolve_agent_cwd())
    except Exception:
        base = os.getcwd()
    return os.path.normpath(os.path.join(base, path))


def caller(session_id, task_id):
    """{"caller": "main"} or {"caller": "role", "role": name}."""
    if session_id in _roles or str(task_id or "").startswith("sa-"):
        return {"caller": "role", "role": _roles.get(session_id) or "role"}
    return {"caller": "main"}


def learn_role(session_id, tool, path):
    """A task whose goal did not name its role is told to read roles/<role>.md first."""
    if tool != "read_file" or session_id not in _roles or _roles[session_id]:
        return
    if os.path.realpath(os.path.dirname(path)) == os.path.realpath(os.path.join(root(), "roles")) \
            and path.endswith(".md"):
        _roles[session_id] = os.path.basename(path)[:-3]


def own_brief(who, path):
    """A role reading its own brief: the blind lane lets the blind critic read renders only,
    and here the brief arrives as a file to read rather than as the agent's instructions."""
    if who.get("caller") != "role":
        return False
    brief = os.path.join(root(), "roles", f"{who.get('role')}.md")
    return os.path.realpath(path) == os.path.realpath(brief)


def added_files(patch):
    """[(path, text)] of the files a multi-file patch adds ("*** Add File: p", "+" lines)."""
    out, cur = [], None
    for line in str(patch or "").splitlines():
        if line.startswith("*** Add File: "):
            cur = [line[len("*** Add File: "):].strip(), []]
            out.append(cur)
        elif line.startswith("*** "):
            cur = None
        elif cur and line.startswith("+"):
            cur[1].append(line[1:])
    return [(p, "\n".join(t)) for p, t in out]


def before_events(tool, args, session_id, task_id):
    """The neutral events one Hermes tool call stands for, before it runs."""
    args = args if isinstance(args, dict) else {}
    cwd = resolve(args.get("workdir") or ".", task_id)
    if tool == "terminal":
        base = dict(caller(session_id, task_id), cwd=cwd)
        return [dict(base, when="before-shell", command=str(args.get("command") or ""))]
    if tool in ("read_file", "vision_analyze"):
        raw = str(args.get("path") or args.get("image_url") or "")
        if not raw or raw.startswith(("http://", "https://", "data:")):
            return []
        path = resolve(raw[len("file://"):] if raw.startswith("file://") else raw, task_id)
        learn_role(session_id, tool, path)
        who = caller(session_id, task_id)
        if tool == "read_file" and own_brief(who, path):
            return []
        return [dict(who, cwd=cwd, when="before-read", path=path,
                     offset=args.get("offset"), limit=args.get("limit"))]
    base = dict(caller(session_id, task_id), cwd=cwd)
    if tool == "write_file":
        return [dict(base, when="before-write", path=resolve(args.get("path"), task_id),
                     content=str(args.get("content") or ""))]
    if tool == "patch":
        return [dict(base, when="before-write", path=resolve(p, task_id), content=t)
                for p, t in added_files(args.get("patch"))]
    return []


def result_fields(result):
    """The tool result as a dict (Hermes returns JSON text, sometimes with lines after it)."""
    try:
        d, _end = json.JSONDecoder().raw_decode(str(result).lstrip())
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def after_events(tool, args, result, session_id, task_id):
    args = args if isinstance(args, dict) else {}
    r = result_fields(result)
    base = dict(caller(session_id, task_id), cwd=resolve(args.get("workdir") or ".", task_id))
    if tool == "terminal":
        return [dict(base, when="after-shell", command=str(args.get("command") or ""),
                     exit_code=r.get("exit_code"))]
    if tool in ("write_file", "patch"):
        if r.get("error"):
            return []
        paths = r.get("files_modified") or [r.get("resolved_path") or args.get("path")]
        change = "write" if tool == "write_file" else "edit"
        return [dict(base, when="after-file-change", path=resolve(p, task_id), change=change)
                for p in paths if p]
    return []


def dispatch(event, deadline):
    """hooks/dispatch.py's answer for one event, or None (no time left, or it could not run)."""
    left = deadline - time.monotonic()
    if left <= 0:
        return None
    script = os.path.join(root(), "hooks", "dispatch.py")
    try:
        p = subprocess.run([python(), script, "--adapter", ADAPTER], input=json.dumps(event),
                           capture_output=True, text=True, timeout=left)
        return json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logger.warning("imprimatur check did not run (%s): %s", event.get("when"), exc)
        return None


def pre_tool_call(tool_name="", args=None, session_id="", task_id="", tool_call_id="", **_):
    try:
        deadline = time.monotonic() + BUDGET
        notes = []
        for event in before_events(tool_name, args, session_id, task_id):
            r = dispatch(event, deadline) or {}
            if r.get("block"):
                return {"action": "block", "message": r.get("reason") or "refused by an imprimatur check"}
            if r.get("context"):
                notes.append(r["context"])
        if notes and tool_call_id:
            if len(_pending) >= _PENDING_MAX:
                _pending.clear()
            _pending[tool_call_id] = "\n".join(notes)
    except Exception:
        logger.warning("imprimatur pre-check failed open", exc_info=True)
    return None


def transform_tool_result(tool_name="", args=None, result=None, session_id="", task_id="",
                          tool_call_id="", **_):
    try:
        notes = [_pending.pop(tool_call_id)] if tool_call_id in _pending else []
        if isinstance(result, str):
            deadline = time.monotonic() + BUDGET
            for event in after_events(tool_name, args, result, session_id, task_id):
                r = dispatch(event, deadline) or {}
                notes += [t for t in (r.get("reason") if r.get("block") else "", r.get("context")) if t]
            if notes:
                return result + "\n" + "\n".join(notes)
    except Exception:
        logger.warning("imprimatur post-check failed open", exc_info=True)
    return None


def subagent_start(child_session_id="", child_goal="", **_):
    try:
        if child_session_id:
            m = ROLE_LINE_RE.search(str(child_goal or ""))
            _roles[child_session_id] = m.group(1).lower() if m else ""
    except Exception:
        logger.warning("imprimatur could not note a role", exc_info=True)


def register(ctx):
    # the commands Hermes runs inherit this, so `imprimatur next` prints this adapter's words
    os.environ["IMPRIMATUR_AGENT"] = ADAPTER
    ctx.register_hook("pre_tool_call", pre_tool_call)
    ctx.register_hook("transform_tool_result", transform_tool_result)
    ctx.register_hook("subagent_start", subagent_start)
