#!/usr/bin/env python3
"""
The model mix: which strength of model each piece of a deck's work goes to, and why.

Three tiers, named here and never as models: `top`, `middle`, `light`. An adapter whose agent can
start a role on a model of its own maps them to its model names (adapter.json → tiers); on any
other agent the mix does nothing and every role runs as it always did.

    imprimatur next --deck-dir D --set-models strongest|mix   the user's choice, once, at intake
    imprimatur next --deck-dir D --set-models custom --model motion=middle --model simple-slides=top
                                                              their own pick, by kind of work (GROUPS)
    imprimatur models --deck-dir D [--json]                   the groups, the slides' tiers, what ran
    imprimatur models --deck-dir D --up 3,7 --why "…"         a slide whose fix round failed

The choice is deck-state.json → `models`: `mix`, the recommendation below; `custom`, the user's own
pick, with the picked groups in `model_groups` and every other group as recommended; absent or
`strongest`, the strongest model everywhere, the default. What the engine works out lives in its own record
(.imprimatur-record.json): `tiers` (the recommended tier per slide), `tier_moves`, `stop_refusals`,
`model_runs` (which model each role really ran on), `session_models`.

A slide's recommended tier comes from the locked plan: its `visual` and template (deck-state.json), its
brief's Structure / Visual / Density lines (narrative-outline.md), and its art-direction entry:

    top      a custom drawing (`bespoke`), a process that forks or has many parts, no known visual
    middle   a chart, a simple process, rows and columns, several figures, dense or uncounted text,
             a text slide the art direction draws on
    light    text only, or one big number: counted, short, nothing drawn

Unsure means the higher tier. The tier is fixed when `next` names the design step, because a
designer may log its slide under another `visual` than the plan's; a slide re-planned while it is
still pending is read again. With an own pick that tier says which kind of slide it is, and the pick
says its model. A slide moves up one tier when a blind re-check leaves its finding
open, when its designer cannot get its checks green (hooks/designer_stop_gate.py), or by hand.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _paths  # noqa: E402
import gates  # noqa: E402
import scene_files  # noqa: E402

TIERS = ("light", "middle", "top")
CHOICES = ("strongest", "mix", "custom")
LIGHT_ITEMS = 6            # things on a text slide a light model still sets alone; above it: middle
PROCESS_ITEMS = 7          # things on a process slide that is still a simple one; above it: top
STUCK_AFTER = 3            # refused stops before a designer is let go and its slide moves up
EXPORT_TIER = "light"      # the export runs in an agent of no role: a command and its report

# The kinds of work a user can pick a model for. `slides`: the recommended tier of the slides it covers.
GROUPS = {
    "story": {"what": "story and art direction", "roles": ("deck-narrative", "art-director", "deck-contract", "source-extract")},
    "simple-slides": {"what": "text or one big number", "roles": (), "slides": "light"},
    "dense-slides": {"what": "charts, tables, simple processes, dense text", "roles": (), "slides": "middle"},
    "drawn-slides": {"what": "custom drawings", "roles": (), "slides": "top"},
    "motion": {"what": "motion scenes and their fixes", "roles": ("motion-director",)},
    "critics": {"what": "design, blind and motion critics", "roles": ("design-crit", "blind-crit", "slide-crit", "motion-crit")},
    "audit-export": {"what": "brand audit and exports", "roles": ("brand-audit", "export")},
}
BUILDERS = ("deck-designer", "slide-builder")          # their model follows the slide, not the role
GROUP_OF = {r: g for g, v in GROUPS.items() for r in v["roles"]}
SLIDES_OF = {v["slides"]: g for g, v in GROUPS.items() if v.get("slides")}

with open(os.path.join(_paths.plugin_root(__file__), "pipeline.json"), encoding="utf-8") as _f:
    PIPELINE = json.load(_f)

ROWS_RE = re.compile(r"\b(?:tables?|matrix|grid|columns?|rows?|comparisons?|versus|vs|kpis?|strip|cards?|"
                     r"timeline|roadmap|gantt|process|steps?|phases?|charts?|bars?|graph)\b", re.I)
DRAWN_RE = re.compile(r"\b(?:svg|draw(?:n|s|ings?)?|diagrams?|illustrations?|bespoke|polylines?|map|glyphs?|"
                      r"icons?|sketch|motif)\b", re.I)
NOT_RE = re.compile(r"\b(?:no|not|never|without|dropped|none|nothing)\b", re.I)
BRANCH_RE = re.compile(r"\b(?:fork(?:s|ed)?|branch(?:es)?|loops?|swim-?lanes?|lanes?|parallel|merges?|cycle|"
                       r"split(?:s)?|network|feedback)\b", re.I)
FIGURE_RE = re.compile(r"\b(\d+)\s+(?:[a-z-]+\s+){0,2}?(?:hero|numbers?|figures?|metrics?|stats?|sub-metrics?)\b", re.I)
ENTRY_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*\s*(?:slide\s*)?|#{2,4}\s*(?:slide\s*)?|slide\s+)(\d{1,2})\b", re.I | re.M)


# ── one slide ────────────────────────────────────────────────────────────────────────────────
def count_items(density):
    """How many things the brief's Density line puts on the slide; None when it does not count."""
    text = density or ""
    m = re.search(r"\b(\d+)\s+items?\b", text, re.I)
    if m:
        return int(m.group(1))
    nums = re.findall(r"\b(\d+)\s+[A-Za-z]", re.sub(r"\([^)]*\)", " ", text))
    return sum(map(int, nums)) if nums else None


def _draws(text):
    """The first sentence that puts a drawing on the slide; one that rules drawings out does not."""
    for s in re.split(r"(?<=[.;:!?])\s+|\n", text or ""):
        m = DRAWN_RE.search(s)
        if m and not NOT_RE.search(s[:m.start()]):
            return m.group(0)
    return None


def slide_tier(row, brief, art=""):
    """(tier, why) of one slide: its plan row, its brief {structure, visual, density}, its
    art-direction entry."""
    visual, tpl = row.get("visual"), str(row.get("template") or "").replace("-", " ")
    structure, asked, density = (brief.get(k) or "" for k in ("structure", "visual", "density"))
    n = count_items(density)
    if visual == "bespoke" or re.match(r"\W*bespoke\b", asked, re.I):
        return "top", "a custom drawing"
    if visual == "pipeline":
        m = BRANCH_RE.search(f"{structure} {density}")
        if m:
            return "top", f"a process that is not a simple line ({m.group(0).lower()})"
        if n is None or n > PROCESS_ITEMS:
            return "top", f"a process with {n if n is not None else 'an uncounted number of'} parts"
        return "middle", f"a simple process ({n} parts)"
    if visual == "chart":
        return "middle", "a chart"
    if visual != "none":
        return "top", f"the plan does not say what it draws (visual: {visual or 'missing'})"
    if re.match(r"\W*(?:chart|pipeline)\b", asked, re.I):
        return "middle", "the brief asks for a chart or a process"
    m = ROWS_RE.search(tpl) or ROWS_RE.search(f"{structure} {density}")
    if m:
        return "middle", f"rows, columns or several parts ({m.group(0).lower()})"
    if n is None:
        return "middle", "text, but the brief does not count what is on it"
    if n > LIGHT_ITEMS:
        return "middle", f"dense text ({n} items)"
    figures = sum(int(x) for x in FIGURE_RE.findall(density))
    if figures > 1:
        return "middle", f"{figures} figures to set against each other"
    word = _draws(density)
    if word:
        return "middle", f"text, but the brief puts a drawing on it ({word.lower()})"
    word = _draws(art)
    if word:
        return "middle", f"text by the plan, but the art direction draws on it ({word.lower()})"
    return "light", f"{'one figure' if figures else 'text only'}, no drawing ({n} items)"


def _read(deck, rel):
    try:
        with open(os.path.join(deck, rel), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _briefs(deck):
    import narrative_brief
    out = {}
    for n, lines in narrative_brief.split_outline(_read(deck, "narrative-outline.md"))[1].items():
        b, key = {}, None
        for l in lines[1:]:
            m = re.match(r"^\s*[-*]?\s*\**([A-Z][A-Za-z ]{2,18})\**\s*:\**\s*(.*)$", l)
            if m:
                key = m.group(1).strip().lower()
                b[key] = m.group(2).strip()
            elif key and l.strip():
                b[key] += " " + l.strip()
        out[n] = b
    return out


def _entries(deck):
    text = _read(deck, gates.ART)
    m = re.search(r"^#{1,3}\s.*per[ -]slide.*$", text, re.I | re.M)
    if not m:
        return {}
    per = re.split(r"^#{1,2}\s", text[m.end():], maxsplit=1, flags=re.M)[0]
    starts = [(int(x.group(1)), x.end(), x.start()) for x in ENTRY_RE.finditer(per)]
    out = {}
    for i, (n, a, _) in enumerate(starts):
        out.setdefault(n, per[a:starts[i + 1][2] if i + 1 < len(starts) else len(per)])
    return out


# ── the deck ─────────────────────────────────────────────────────────────────────────────────
def enabled(state):
    """The work goes to more than one model: the recommendation or the user's own pick."""
    return (state or {}).get("models") in ("mix", "custom")


def picks(state):
    """{group: tier} the user picked; {} with the recommendation or the strongest everywhere."""
    if (state or {}).get("models") != "custom":
        return {}
    return {g: t for g, t in (state.get("model_groups") or {}).items() if g in GROUPS and t in TIERS}


def shown(adapter, tier):
    """The model a user reads for a tier: this agent's name for it, else the tier itself."""
    name = str(((adapter or {}).get("tiers") or {}).get(tier) or tier)
    return name.capitalize() if (adapter or {}).get("tiers") and name.isalpha() else name


def active(state, adapter):
    """The work is split, each role is its own agent, and this agent can choose a model for it."""
    return enabled(state) and state.get("runner") == "subagents" and bool((adapter or {}).get("tiers"))


def _rows(state):
    return [s for s in (state or {}).get("slides", []) or [] if s.get("file") and isinstance(s.get("n"), int)]


def _pending(row):
    return row.get("status") in (None, "pending", "planned")


def _update(deck, change):
    """change(record) under the deck lock; its return value."""
    with gates._lock(deck):
        rec = gates.load_record(deck)
        out = change(rec)
        gates._write_json(os.path.join(deck, gates.RECORD), rec)
    return out


def slide_tiers(deck, state=None, but=None):
    """{slide number: {tier, why, plan}}: the plan's tier or the user's pick for that kind of slide,
    plus the slide's moves (`but`: moves with this key left out)."""
    state = gates.load_state(deck) if state is None else state
    rec = gates.load_record(deck)
    fixed, moves = rec.get("tiers") or {}, rec.get("tier_moves") or {}
    briefs, entries, out, picked = None, None, {}, picks(state)
    for row in _rows(state):
        n = row["n"]
        t = fixed.get(str(n))
        if t is None or _pending(row):
            if briefs is None:
                briefs, entries = _briefs(deck), _entries(deck)
            tier, why = slide_tier(row, briefs.get(n, {}), entries.get(n, ""))
            t = {"tier": tier, "why": why}
        up = [m for m in moves.get(str(n), []) if but is None or m.get("key") != but]
        base = picked.get(SLIDES_OF[t["tier"]])
        first = f"your pick for {SLIDES_OF[t['tier']]}: {t['why']}" if base else t["why"]
        base = base or t["tier"]
        at = min(TIERS.index(base) + len(up), len(TIERS) - 1)
        why = f"moved up from {base}: {up[-1]['why']}" if up and at > TIERS.index(base) else first
        out[n] = {"tier": TIERS[at], "why": why, "plan": t["tier"], "plan_why": t["why"]}
    return out


def freeze(deck):
    """Fix the plan's tiers in the engine's record (written only when something changed)."""
    now = {str(n): {"tier": t["plan"], "why": t["plan_why"]} for n, t in slide_tiers(deck).items()}
    if now and now != gates.load_record(deck).get("tiers"):
        _update(deck, lambda rec: rec.update(tiers=now))


def highest(names):
    names = [t for t in names if t in TIERS]
    return max(names, key=TIERS.index) if names else "top"


def move_up(deck, nums, why, key=None):
    """Move slides up one tier; [{n, from, to}] of those that moved. A slide moves once per `key`
    (one verdict, one designer). Nothing with the strongest model everywhere."""
    state = gates.load_state(deck)
    if not enabled(state):
        return []
    freeze(deck)
    rows = {r["n"]: r for r in _rows(state)}

    def change(rec):
        done, now = [], slide_tiers(deck, state)
        for n in sorted(set(nums) & set(rows)):
            log = rec.setdefault("tier_moves", {}).setdefault(str(n), [])
            tier = now[n]["tier"]
            if tier == TIERS[-1] or (key and any(m.get("key") == key for m in log)):
                continue
            to = TIERS[TIERS.index(tier) + 1]
            log.append({"from": tier, "to": to, "why": str(why)[:200], "key": key, "at": gates._now(),
                        "sha": _sha(os.path.join(deck, rows[n]["file"]))})
            done.append({"n": n, "from": tier, "to": to})
        return done
    return _update(deck, change)


def _sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def stuck(agent, files):
    """A designer's stop was just refused for these slides. True when it may stop after all: it was
    refused STUCK_AFTER times and a slide of its can move up. Never raises."""
    try:
        by = {}
        for f in files:
            by.setdefault(os.path.dirname(os.path.abspath(f)), set()).add(os.path.basename(f))
        go = False
        for deck, names in by.items():
            state = gates.load_state(deck)
            if not enabled(state):
                continue
            nums = [r["n"] for r in _rows(state) if r["file"] in names]
            now = slide_tiers(deck, state)
            if not nums or any(now[n]["tier"] == TIERS[-1] for n in nums):
                continue               # the top tier has nobody to hand over to: the gate holds

            def change(rec):
                book = rec.setdefault("stop_refusals", {})
                book[agent] = book.get(agent, 0) + 1
                return book[agent]
            if _update(deck, change) >= STUCK_AFTER:
                go = bool(move_up(deck, nums, "its designer could not get its checks green", key=f"stuck:{agent}")) or go
        return go
    except Exception as e:  # noqa: BLE001 — the gate then holds as before
        print(f"tiers: {e}", file=sys.stderr)
        return False


def handed_over(deck, state=None):
    """Slides a designer was let go from and nobody has touched since."""
    state = gates.load_state(deck) if state is None else state
    moves, out = gates.load_record(deck).get("tier_moves") or {}, []
    for r in _rows(state):
        last = (moves.get(str(r["n"])) or [{}])[-1]
        if str(last.get("key")).startswith("stuck:") and last.get("sha") == _sha(os.path.join(deck, r["file"])):
            out.append(r["n"])
    return out


# ── the roles ────────────────────────────────────────────────────────────────────────────────
def role_tier(role, state=None):
    """A role's tier: the user's pick for its group, else the recommended one (pipeline.json →
    roles.<role>.tier; none: top). A fix round is due on the same tier as the first pass."""
    recommended = EXPORT_TIER if role == "export" else (PIPELINE["roles"].get(role) or {}).get("tier") or "top"
    return picks(state).get(GROUP_OF.get(role)) or recommended


def groups(state):
    """{group: {models: [tier …], picked}} in force; several tiers where the recommendation splits a group."""
    out, picked = {}, picks(state)
    for g, v in GROUPS.items():
        now = {picked[g]} if g in picked else {role_tier(r) for r in v["roles"]} | ({v["slides"]} if v.get("slides") else set())
        out[g] = {"models": sorted(now, key=TIERS.index, reverse=True), "picked": g in picked}
    return out


def group_models(state, adapter, g):
    """The words for one group's model; the recommended critics are two, so each is named."""
    now = groups(state)[g]["models"]
    if len(now) == 1:
        return shown(adapter, now[0])
    by = [(t, [r for r in GROUPS[g]["roles"] if role_tier(r, state) == t]) for t in now]
    return ", ".join(f"{shown(adapter, t)} ({' and '.join(r)})" for t, r in by)


def runs(deck):
    return gates.load_record(deck).get("model_runs") or {}


def record_run(deck, agent, role, model, slides=(), fix=False, session=None):
    """One role instance stopped: the model it ran on, and with the work split the tier it was due."""
    state = gates.load_state(deck)
    tier = None
    if enabled(state):
        if role in BUILDERS:
            now = slide_tiers(deck, state, but=f"stuck:{agent}")   # what it was spawned for
            known = [now[n]["tier"] for n in slides if n in now]
            tier = highest(known) if known else None               # slides unknown: nothing to hold it to
        else:
            tier = role_tier(role, state)

    def change(rec):
        book = rec.setdefault("model_runs", {})
        r = book.get(agent)
        if r is None:
            r = book[agent] = {"role": role, "slides": sorted(slides), "model": model, "stops": 0}
            if tier:
                r["tier"] = tier
            if fix:
                r["fix"] = True
        r["stops"] += 1
        r["model"], r["at"] = model or r["model"], gates._now()
        if session and session not in rec.setdefault("session_models", []):
            rec["session_models"].append(session)
    _update(deck, change)


def _slides_words(nums):
    return f" slide{'s' if len(nums) > 1 else ''} {gates._chunk_spec(sorted(nums))}" if nums else ""


def mismatches(deck, adapter):
    """Runs on another model than the one this agent's adapter names for their tier."""
    names, out = (adapter or {}).get("tiers") or {}, []
    for r in runs(deck).values():
        want = names.get(r.get("tier"))
        if want and str(want).lower() not in str(r.get("model") or "").lower():
            out.append(f"{r['role']}{_slides_words(r.get('slides'))} ran on {r.get('model') or 'an unknown model'}, "
                       f"due {r['tier']} ({want})")
    return out


# ── what `imprimatur next` prints ────────────────────────────────────────────────────────────
def spawn(adapter, role, tier, why, slides=(), fix=False):
    out = {"role": role, "slides": sorted(slides), "tier": tier, "model": adapter["tiers"][tier], "why": why}
    if fix:
        out["fix"] = True
    return out


def for_step(d, st, adapter, chunks=(), audits=()):
    """Add to a step the tier and model of each role it starts. `chunks`: the design chunks still to
    build, `audits`: the slide groups to audit now."""
    deck, state = d.path, d.state
    if d.runner != "subagents":
        return
    if state.get("models") in CHOICES and (adapter or {}).get("tiers"):
        st["models_choice"] = in_force(state, adapter)
    if not enabled(state):
        return
    if not active(state, adapter):
        st["models_note"] = ("a model per kind of work was chosen, but this agent cannot choose a model per role: "
                             "every role runs on the session's model")
        return
    sid, out, now = st["id"], [], slide_tiers(deck, state)

    def designers(groups):
        for g in groups:
            t = highest(now[n]["tier"] for n in g if n in now)
            why = next((now[n]["why"] for n in g if n in now and now[n]["tier"] == t), "")
            out.append(spawn(adapter, "deck-designer", t, why, g))

    def per_tier(nums):
        return [g for g in ([n for n in nums if n in now and now[n]["tier"] == t] for t in reversed(TIERS)) if g]

    def role(name, why="the role's tier", slides=(), fix=False):
        g = GROUP_OF.get(name)
        out.append(spawn(adapter, name, role_tier(name, state), f"your pick for {g}" if g in picks(state) else why, slides, fix))

    if sid == "1":
        role("source-extract", "when sources were given")
    elif sid == "4b":
        freeze(deck)
        over = [n for n in handed_over(deck, state) if not any(n in c for c in chunks)]
        designers(list(chunks) + [[n] for n in over])
        if over:
            st["note"] = "; ".join(x for x in (st["note"],
                f"slide {', '.join(f'{n:02d}' for n in over)}: the designer could not get it green and was let go; "
                "one fresh designer each, on the tier named") if x)
        for g in audits:
            role("brand-audit", slides=g)
    elif sid == "4f":
        freeze(deck)
        for (n,) in chunks:
            t = now.get(n) or {"tier": "top", "why": "the plan does not say"}
            out.append(spawn(adapter, "slide-builder", t["tier"], t["why"], [n]))
        role("slide-crit", "one per slide", slides=[n for (n,) in chunks])
    elif sid in ("6", "9"):
        left = [r["n"] for r in _rows(state) if sid == "9" or r.get("status") != "approved"]
        if sid == "6" and st["roles"] == ["slide-builder"]:           # the fast flow: a fresh builder per slide of the list
            for n in (n for n in left if n in now):
                out.append(spawn(adapter, "slide-builder", now[n]["tier"], now[n]["why"], [n]))
        else:
            designers(per_tier(left))
        for r in ("brand-audit", "design-crit", "blind-crit") if sid == "6" else ():
            role(r, "for a re-check")
        if out and st["roles"] != ["slide-builder"]:
            st["note"] = "; ".join(x for x in (st["note"],
                "a round's list goes to one fresh designer per tier, each with its own slides; a slide whose fix "
                f"failed goes up first: imprimatur models --deck-dir {shlex.quote(deck)} --up N --why \"…\"") if x)
    elif sid == "10":
        role("export", "one command and its report")
    else:
        for name in st["roles"]:
            if name in PIPELINE["roles"]:
                started = name == "motion-director" and bool(scene_files.directed(deck))
                role(name, "a fix round" if started else "the role's tier", fix=started)
        if sid == "8" and "motion-crit" in st["roles"]:
            role("motion-director", "a fix round, if the critic asks for one", fix=True)
    if out:
        st["models"] = out
    bad = mismatches(deck, adapter)
    if bad:
        st["models_note"] = "MISMATCH, the choice did not apply: " + "; ".join(bad[:5]) + (" …" if len(bad) > 5 else "")


def words(adapter, m):
    """One printed line for a role to start."""
    how = ((adapter or {}).get("how") or {}).get("model") or "on model {model}"
    return (f"{m['role']}{_slides_words(m['slides'])}{' FIX ROUND' if m.get('fix') else ''}: {m['tier']}, "
            f"{how.replace('{model}', m['model'])} ({m['why']})")


def in_force(state, adapter):
    """One line: the choice this deck runs on."""
    if state.get("models") == "custom":
        p = picks(state)
        return ("your own pick — " + ", ".join(f"{g} = {shown(adapter, p[g])}" for g in GROUPS if g in p)
                + "; every other kind of work as recommended")
    if state.get("models") == "mix":
        return "the recommended mix"
    return "the strongest model everywhere: every role runs on the session's model"


def measured(adapter):
    """What is known about the mix on this agent's models (adapter.json → mix_measured)."""
    return (adapter or {}).get("mix_measured") or "not measured on this agent's models"


def offer(d, adapter):
    """The intake note, while the user has not chosen and the choice can apply."""
    if d.state.get("models") or d.runner != "subagents" or not (adapter or {}).get("tiers"):
        return None
    top, middle, light = (shown(adapter, t) for t in reversed(TIERS))
    cmd = f"imprimatur next --deck-dir {shlex.quote(d.path)} --set-models"
    return (f"ask once, with the intake questions, which models build the deck (wording: phase-1-intake.md, question 12): "
            f"(1) {top} everywhere, the default and the choice when there is no answer: {cmd} strongest; "
            f"(2) the recommended mix, {top} for story, drawings, motion and the blind and motion critics, {middle} for charts, "
            f"tables, dense slides and the design critic, {light} for simple slides, brand audit and exports ({measured(adapter)}): "
            f"{cmd} mix; (3) their own pick by kind of work, {', '.join(GROUPS)} (not measured): "
            f"{cmd} custom --model GROUP=MODEL, repeatable")


def _tier_named(word, adapter):
    word = word.strip().lower()
    names = {t: t for t in TIERS}
    names.update({str(n).lower(): t for t, n in ((adapter or {}).get("tiers") or {}).items()})
    return names.get(word)


def read_picks(pairs, adapter):
    """`group=model` pairs → {group: tier}; ValueError with the valid ones for anything else."""
    kinds = "the kinds of work: " + ", ".join(f"{g} ({v['what']})" for g, v in GROUPS.items())
    models = "the models: " + ", ".join(f"{shown(adapter, t)} ({t})" for t in reversed(TIERS))
    if not pairs:
        raise ValueError(f"--set-models custom needs at least one --model GROUP=MODEL; {kinds}; {models}")
    out = {}
    for pair in pairs:
        g, eq, m = pair.partition("=")
        g = g.strip().lower()
        tier = _tier_named(m, adapter)
        if not eq:
            raise ValueError(f"cannot read --model {pair!r}: write GROUP=MODEL; {kinds}; {models}")
        if g not in GROUPS:
            raise ValueError(f"no kind of work called {g!r}; {kinds}")
        if tier is None:
            raise ValueError(f"no model called {m.strip()!r}; {models}")
        if g in out:
            raise ValueError(f"--model names {g} twice")
        out[g] = tier
    return {g: out[g] for g in GROUPS if g in out}


def choose(deck, choice, adapter, pairs=()):
    """Record the user's choice; it replaces an earlier one. Returns what to tell the session;
    ValueError when it cannot apply or names something unknown."""
    names = (adapter or {}).get("tiers")
    if pairs and choice != "custom":
        raise ValueError("--model goes with --set-models custom")
    if choice != "strongest" and not names:
        raise ValueError(f"{(adapter or {}).get('agent') or 'this environment'} cannot choose a model per role: "
                         "the choice would change nothing, so every role stays on the session's model")
    picked = read_picks(pairs, adapter) if choice == "custom" else None
    with gates._lock(deck):
        state = gates.load_state(deck) or {}
        state["models"] = choice
        state.pop("model_groups", None)
        if picked:
            state["model_groups"] = picked
        gates._write_json(os.path.join(deck, gates.STATE), state)
    top = shown(adapter, TIERS[-1])
    session = ("The session running the pipeline keeps the model set in the app; no choice here changes it"
               + (f". It should be {top}" if names else ""))
    if choice == "strongest":
        return f"models: {in_force(state, adapter)}. {session}."
    out = [f"models: {in_force(state, adapter)}"] + group_lines(state, adapter)
    if choice == "custom":
        out.append("  This combination is not measured. Advice, not a block: critics and motion are best left as recommended.")
    else:
        out.append(f"  What is measured: {measured(adapter)}.")
    out.append(f"  A slide whose fix fails moves up one model; one on {top} has nowhere to go. {session}.")
    return "\n".join(out)


def group_lines(state, adapter):
    return [f"  {g:<14} {group_models(state, adapter, g)}{'  ← your pick' if groups(state)[g]['picked'] else ''}  ({v['what']})"
            for g, v in GROUPS.items()]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur models",
                                 description="Which model each kind of work and each slide runs on and why, the moves, and what really ran.")
    ap.add_argument("--deck-dir", default=os.environ.get("DECK") or ".")
    ap.add_argument("--up", metavar="N[,N]", help="move these slides up one tier (a fix round failed)")
    ap.add_argument("--why", help="with --up: what is still wrong")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(args.deck_dir))
    try:
        state = gates.load_state(deck)
        if state is None:
            print(f"imprimatur models: no {gates.STATE} in {deck}", file=sys.stderr)
            return 2
        if args.up:
            if not (args.why or "").strip():
                print("imprimatur models: --up needs --why", file=sys.stderr)
                return 2
            if not enabled(state):
                print("imprimatur models: every role runs on the strongest model on this deck: nothing to move")
                return 0
            try:
                nums = gates._parse_range(args.up)
            except ValueError:
                print(f"imprimatur models: cannot read --up {args.up!r}", file=sys.stderr)
                return 2
            moved = move_up(deck, nums, args.why.strip())
            for m in moved:
                print(f"slide {m['n']:02d}: {m['from']} → {m['to']}")
            for n in sorted(set(nums) - {m["n"] for m in moved}):
                print(f"slide {n:02d}: stays (at the top already, or not in the plan)")
            return 0
        import process
        adapter = process.adapter_here()
        now = slide_tiers(deck, state)
        bad = mismatches(deck, adapter)
        rec = gates.load_record(deck)
        if args.json:
            print(json.dumps({"models": state.get("models") or "strongest", "groups": groups(state) if enabled(state) else {}, "slides": now,
                              "moves": rec.get("tier_moves") or {}, "runs": runs(deck), "mismatches": bad,
                              "session_models": rec.get("session_models") or []}, indent=2, ensure_ascii=False))
            return 0
        print(f"models: {in_force(state, adapter)}")
        if enabled(state):
            print("\n".join(group_lines(state, adapter)))
            for n, t in sorted(now.items()):
                print(f"  slide {n:02d}  {t['tier']:<7} {t['why']}")
        if rec.get("session_models"):
            print(f"  this session ran on {', '.join(rec['session_models'])}")
        for r in runs(deck).values():
            print(f"  ran: {r['role']}{_slides_words(r.get('slides'))} on {r.get('model') or '?'}"
                  + (f" (due {r['tier']})" if r.get("tier") else ""))
        for b in bad:
            print(f"  MISMATCH: {b}")
        if enabled(state) and not (adapter or {}).get("tiers"):
            print("  (not compared with the plan: this environment names no model per tier)")
        return 0
    except gates.GateError as e:
        print(f"imprimatur models: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
