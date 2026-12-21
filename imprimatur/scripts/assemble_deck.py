#!/usr/bin/env python3
"""
Assemble the deck viewer + metadata (WP8) — one script call instead of two
hand-typed Writes (`index.html` used to be a "Step 6" the deck-designer agent
did per-deck, duplicating work §7 assembly already owns; `deck-metadata.json`
was retyped from `deck-brief.md` by eye each time).

Writes, from `<deck-dir>/deck-state.json` (+ `deck-brief.md` when present):
  1. `index.html` — the iframe click-through viewer, slide list taken from
     deck-state.json's `slides[]` in `n` order (so an inserted/removed/
     reordered slide is never a stale array retyped by hand).
  2. `deck-metadata.json` — title/client/engagement/audience/deck_type parsed
     from `deck-brief.md`'s `## Intake` bullets when the file exists (best-
     effort; a missing bullet is left as null, never guessed), slide_count +
     dials from deck-state.json, deck_path/deck_url from `--deck-dir`. An
     EXISTING deck-metadata.json's `exports`, `status`, `created_at` and
     `version` fields are preserved across a re-run (an assembled export
     record must never be silently wiped by a later re-assembly).
  3. `vendor/` — the deck plays with NO NETWORK (deck_offline.py): the slides' Tailwind
     compiled once into `vendor/tailwind.css` and every slide pointed at it instead of
     the CDN runtime, GSAP copied in for a motion deck, an npm file a slide named on
     jsdelivr copied in too. This is the default, because a deck is presented in rooms
     whose network nobody checked; `--cdn` asks for the old network-dependent deck
     (and turns an offline one back). When the Tailwind CLI cannot be had (no Node.js,
     no first install) the script stops with exit 2 and writes NOTHING — it never
     hands back a CDN deck that looks like an offline one. A URL it cannot fetch (an
     image on someone's server) is left in place, printed as a warning and recorded in
     deck-metadata.json `offline.remote`; `offline.complete` is then false.

Run it again after any slide edit: the stylesheet is a build product, and a class added
since is not in it (`--check-offline` says so without writing anything).

Usage:
    assemble_deck.py --deck-dir D [--title "Deck Title"] [--cdn | --check-offline]
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ds_config import load as _load_ds  # noqa: E402  (font family comes from the pack, never hardcoded)
import deck_offline  # noqa: E402

INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      width: 100%; height: 100%; background: #111; overflow: hidden;
      font-family: "{font_family}", "-apple-system", sans-serif;
    }}
    iframe {{ width: 100%; height: 100%; border: none; display: block; }}
    #nav {{
      position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
      display: flex; align-items: center; gap: 12px;
      background: rgba(0, 0, 0, 0.7); border-radius: 99px; padding: 10px 20px; z-index: 100;
    }}
    #nav button {{
      background: none; border: 1px solid rgba(255, 255, 255, 0.3); color: #fff;
      border-radius: 6px; padding: 6px 16px; cursor: pointer; font-size: 14px;
      transition: all 0.2s ease;
    }}
    #nav button:hover {{ background: rgba(255, 255, 255, 0.1); border-color: rgba(255, 255, 255, 0.6); }}
    #counter {{ color: rgba(255, 255, 255, 0.6); font-size: 13px; min-width: 60px; text-align: center; }}
  </style>
</head>
<body>
  <iframe id="frame" src="{first_slide}"></iframe>

  <div id="nav">
    <button onclick="prev()">← Prev</button>
    <span id="counter">1 / {count}</span>
    <button onclick="next()">Next →</button>
  </div>

  {presenter}
  <script>
    const slides = [
{slide_list}
    ];

    let i = 0;
    const frame = document.getElementById('frame');
    const counter = document.getElementById('counter');

    function go(n) {{
      i = Math.max(0, Math.min(slides.length - 1, n));
      frame.src = slides[i];
      counter.textContent = `${{i + 1}} / ${{slides.length}}`;
      if (presenter) presenter.update();
    }}

    function next() {{ go(i + 1); }}
    function prev() {{ go(i - 1); }}

    function onKey(key) {{
      if (key === 'ArrowRight' || key === 'ArrowDown') next();
      if (key === 'ArrowLeft' || key === 'ArrowUp') prev();
      if ((key === 'n' || key === 'N') && presenter) presenter.open();
    }}
    // N: the presenter view (presenter.js above): this slide, the next, the notes, timers
    const presenter = window.__imprimaturPresenter ? window.__imprimaturPresenter({{
      slides: slides, state: () => ({{ current: i, stage: 0, stages: 0, stepping: false }}), key: onKey
    }}) : null;

    document.addEventListener('keydown', (e) => {{
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      onKey(e.key);
    }});

    go(0);
  </script>
</body>
</html>
"""

# The motion viewer (deck-motion, 1.5.0): two stacked stages, a transition between them,
# behaviour in motion/viewer.js (copied beside index.html). Chosen ONLY when the deck opted in
# at intake (deck-state.json `motion.enabled`) AND the pack declares a `motion` block; every
# other deck keeps INDEX_TEMPLATE above byte-for-byte, so a static deck costs nothing.
MOTION_INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      width: 100%; height: 100%; background: #111; overflow: hidden;
      font-family: "{font_family}", "-apple-system", sans-serif;
    }}
    .stage {{ position: fixed; inset: 0; opacity: 0; visibility: hidden; }}
    .stage iframe {{ width: 100%; height: 100%; border: none; display: block; background: #111; }}
    #nav {{
      position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
      display: flex; align-items: center; gap: 12px;
      background: rgba(0, 0, 0, 0.7); border-radius: 99px; padding: 10px 20px; z-index: 100;
    }}
    #nav button {{
      background: none; border: 1px solid rgba(255, 255, 255, 0.3); color: #fff;
      border-radius: 6px; padding: 6px 16px; cursor: pointer; font-size: 14px;
      transition: all 0.2s ease;
    }}
    #nav button:hover {{ background: rgba(255, 255, 255, 0.1); border-color: rgba(255, 255, 255, 0.6); }}
    #counter {{ color: rgba(255, 255, 255, 0.6); font-size: 13px; min-width: 60px; text-align: center; }}
    #motion-toggle, #steps-toggle {{ font-size: 12px; opacity: 0.7; }}
  </style>
</head>
<body>
  <div class="stage" id="stage-a"><iframe title="slide"></iframe></div>
  <div class="stage" id="stage-b"><iframe title="next slide"></iframe></div>
  <div id="leak" style="position:fixed;inset:0;pointer-events:none;opacity:0;z-index:50;background:radial-gradient(ellipse at 30% 40%, rgba(255,255,255,0.95), rgba(255,255,255,0) 60%)"></div>

  <div id="nav">
    <button onclick="deckPrev()">← Prev</button>
    <span id="counter">1 / {count}</span>
    <button onclick="deckNext()">Next →</button>
    <button id="motion-toggle" title="S toggles motion">Motion: on</button>
    <button id="steps-toggle" title="T toggles presenter steps: forward plays a stepped slide one idea at a time">Steps: off</button>
  </div>

  {presenter}
  <script>
    window.__DECK = {deck_config};
  </script>
  <script src="motion/viewer.js"></script>
</body>
</html>
"""

# WAAPI easing for the stage transition; GSAP ease names from the pack map onto CSS curves
# so the viewer needs no library. Unknown names fall back to a neutral in-out.
EASING_CSS = {
    "power1.inOut": "cubic-bezier(0.45, 0, 0.55, 1)",
    "power2.inOut": "cubic-bezier(0.65, 0, 0.35, 1)",
    "power3.inOut": "cubic-bezier(0.83, 0, 0.17, 1)",
    "power2.out": "cubic-bezier(0.33, 1, 0.68, 1)",
    "power3.out": "cubic-bezier(0.22, 1, 0.36, 1)",
    "sine.inOut": "cubic-bezier(0.37, 0, 0.63, 1)",
    "linear": "linear", "none": "linear", "ease": "ease",
}
TRANSITION_TYPES = ("crossfade", "push", "zoom-through", "zoom-blur", "whip-pan", "light-leak", "push-depth", "carry", "none")
# `carry` is a cut between one planned pair of slides (an element travels from one to the other:
# choreograph.py writes it per slide); it is never a deck's own transition.
DECK_TRANSITION_TYPES = tuple(t for t in TRANSITION_TYPES if t != "carry")
MOTION_RUNTIME_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "motion")

INTAKE_FIELDS = {
    "client": ("client",),
    "engagement": ("engagement",),
    "audience": ("audience",),
    "outcome": ("deck_type", "outcome"),  # deck-brief's "Outcome:" -> deck_type
}


def load_json(path, default=None):
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default if default is not None else {}


def parse_intake(brief_path):
    """Best-effort `- **Key:** value` extraction from deck-brief.md's ## Intake
    section. Never guesses a field it can't find — a missing bullet stays null."""
    out = {}
    if not os.path.isfile(brief_path):
        return out
    text = open(brief_path, encoding="utf-8").read()
    m = re.search(r"^## Intake\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    section = m.group(1) if m else text
    bullets = dict(re.findall(r"^\s*-\s*\*\*([^*:]+):\*\*\s*(.+)$", section, re.M))
    bullets = {k.strip().lower(): v.strip() for k, v in bullets.items()}
    for meta_key, brief_keys in INTAKE_FIELDS.items():
        for bk in brief_keys:
            if bk in bullets:
                out[meta_key if meta_key != "outcome" else "deck_type"] = bullets[bk]
                break
    # title: the brief's own H1 ("# Deck Brief — <Title>")
    tm = re.search(r"^#\s+Deck Brief\s*[—-]\s*(.+)$", text, re.M)
    if tm:
        out["title"] = tm.group(1).strip()
    return out


PRESENTER_JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "presenter.js")


def presenter_block(deck_dir, slide_files):
    """The presenter view (N in the viewer, scripts/presenter.js) and the slides' speaker notes,
    inlined: the single-file export and the offline folder carry them with no extra file. The
    notes are read from the slides (speaker_notes.py, the PPTX export's convention), so they are
    written once, in the slide; re-assemble after editing them."""
    import speaker_notes
    notes = speaker_notes.deck_notes(deck_dir, slide_files) if deck_dir else {}
    js = open(PRESENTER_JS, encoding="utf-8").read()
    return ('<script type="application/json" id="deck-notes">' + speaker_notes.script_json(notes) + "</script>\n"
            "  <script>\n" + js + "  </script>")


def build_index_html(title, slide_files, deck_dir=None):
    slide_list = ",\n".join(f"      '{s}'" for s in slide_files)
    try:
        font_family = _load_ds().get("typography.familyLabel", "sans-serif")
    except Exception:
        font_family = "sans-serif"
    return INDEX_TEMPLATE.format(
        title=title, first_slide=slide_files[0] if slide_files else "",
        count=len(slide_files), slide_list=slide_list, font_family=font_family,
        presenter=presenter_block(deck_dir, slide_files),
    )


def parse_motion_line(brief_path):
    """`- **Motion:** yes · push · steps` (or `no`) from deck-brief.md → the deck-state shape,
    or None when the brief has no Motion line. deck-state.json wins when both exist; this is
    the fallback for a deck whose intake wrote the brief but never the state field."""
    if not os.path.isfile(brief_path):
        return None
    text = open(brief_path, encoding="utf-8").read()
    m = re.search(r"^\s*-\s*\*\*Motion:\*\*\s*(.+)$", text, re.M)
    if not m:
        return None
    parts = [p.strip().lower() for p in re.split(r"[·,|/]", m.group(1)) if p.strip()]
    if not parts or parts[0] not in ("yes", "y", "on", "true"):
        return {"enabled": False}
    out = {"enabled": True}
    for p in parts[1:]:
        if p in DECK_TRANSITION_TYPES:
            out["transition"] = p
        elif p in ("steps", "build-ins", "buildins"):
            out["steps"] = True
        elif p in ("auto", "entrance", "no steps"):
            out["steps"] = False
    return out


def motion_settings(state, deck_dir, ds):
    """What the viewer should do for THIS deck, or None for the plain viewer.

    Two independent yeses are needed: the deck's (intake → deck-state.json `motion`, brief
    fallback) and the pack's (`motion` block, ds_config.motion_enabled()). A deck that asked
    for motion on a pack without a motion block gets the plain viewer and a printed reason —
    never a guessed brand motion.
    """
    deck_m = state.get("motion")
    if not isinstance(deck_m, dict):
        deck_m = parse_motion_line(os.path.join(deck_dir, "deck-brief.md")) or {"enabled": False}
    if not deck_m.get("enabled"):
        return None
    if ds is None or not ds.motion_enabled():
        print("motion: the deck opted in but the pack declares no `motion` block — plain viewer",
              file=sys.stderr)
        return None
    pack_m = ds.motion()
    # a cut that moves the stages may carry a direction (`push:down`, choreograph.split_cut)
    from choreograph import language_of, calm_transition, split_cut
    t = dict(pack_m.get("transition") or {})
    override = deck_m.get("transition")
    if isinstance(override, str) and split_cut(override)[0] in DECK_TRANSITION_TYPES:
        t["type"] = override
    elif isinstance(override, dict):
        t.update(override)
    if split_cut(t.get("type"))[0] not in DECK_TRANSITION_TYPES:
        t["type"] = "crossfade"
    ease_name = (pack_m.get("easing") or {}).get("transition", "power2.inOut")
    # A stage that carries text is scaled only where the deck's personality lets text scale: a
    # whole-stage zoom becomes a crossfade for corporate / premium, and the viewer drops the small
    # stage scales inside light-leak and push-depth (scaleStage false).
    lang = language_of(pack_m)
    t["type"] = calm_transition(t["type"], lang)
    # the per-slide cuts choreograph.py already planned for this deck (motion/motion.json), if any
    planned = load_json(os.path.join(deck_dir, "motion", "motion.json"), {}) or {}
    cuts = planned.get("transitions") if isinstance(planned.get("transitions"), dict) else {}
    return {
        "transitions": {f: calm_transition(t_, lang) for f, t_ in cuts.items() if split_cut(t_)[0] in TRANSITION_TYPES},
        "scaleStage": bool(lang.get("textScale")),
        "transition": {"type": t["type"], "durationMs": int(t.get("durationMs", 450))},
        "easing": EASING_CSS.get(ease_name, EASING_CSS["power1.inOut"]),
        "steps": bool(deck_m.get("steps", False)),
        "blur": deck_m.get("blur") or pack_m.get("blur", "subtle"),
    }


def build_motion_index_html(title, slide_files, settings, font_family, deck_dir=None):
    deck_config = json.dumps({
        "slides": slide_files,
        "transition": settings["transition"],
        # per-slide cuts: written by choreograph.py; kept when the deck is re-assembled after it
        # (an empty map here silently turned every push and pan back into the deck default)
        "transitions": {f: t for f, t in (settings.get("transitions") or {}).items() if f in slide_files},
        "blur": settings.get("blur", "subtle"),
        "scaleStage": bool(settings.get("scaleStage", False)),
        "easing": settings["easing"],
        "steps": settings["steps"],
    }, ensure_ascii=False)
    return MOTION_INDEX_TEMPLATE.format(title=title, count=len(slide_files),
                                        deck_config=deck_config, font_family=font_family,
                                        presenter=presenter_block(deck_dir, slide_files))


def install_motion_runtime(deck_dir):
    """Copy motion/viewer.js (and motion.js when choreograph.py has shipped it) beside index.html."""
    dst = os.path.join(deck_dir, "motion")
    os.makedirs(dst, exist_ok=True)
    copied = []
    for name in ("viewer.js", "motion.js"):
        src = os.path.join(MOTION_RUNTIME_DIR, name)
        if os.path.isfile(src):
            with open(src, "rb") as fi, open(os.path.join(dst, name), "wb") as fo:
                fo.write(fi.read())
            copied.append(name)
    return copied


def check_offline(deck_dir, slide_files):
    """--check-offline: say whether the folder plays with no network; write nothing.
    Exit 0 offline, 1 not (each reason on its own line), 2 the check could not run."""
    try:
        st = deck_offline.status(deck_dir, slide_files, recompile=True)
    except deck_offline.OfflineError as e:
        print(f"offline check could not run: {e}", file=sys.stderr)
        return 2
    why = []
    if st["slides"]["cdn"]:
        why.append(f"{len(st['slides']['cdn'])} slide(s) still load the Tailwind CDN runtime: "
                   + ", ".join(st["slides"]["cdn"][:5]))
    if st["stylesheet"] == "missing":
        why.append(f"{deck_offline.STYLESHEET} is missing")
    if st["stylesheet"] == "stale":
        why.append(f"{deck_offline.STYLESHEET} is stale: a slide changed since it was compiled")
    why += [f"{r['file']} still fetches {r['url']}" for r in st["remote"]]
    if why:
        print("NOT offline:\n  " + "\n  ".join(why))
        print("re-run: assemble_deck.py --deck-dir D   (then choreograph.py --deck-dir D for a motion deck)")
        return 1
    print(f"offline: {len(st['slides']['offline'])} slide(s) on {deck_offline.STYLESHEET} ({st['stylesheet']}), "
          f"{len(st['slides']['plain'])} without Tailwind, no remote reference")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--title", default=None, help="Override the deck title")
    ap.add_argument("--cdn", action="store_true",
                    help="Build the network-dependent deck (Tailwind and GSAP from their CDNs); "
                         "turns an offline deck back")
    ap.add_argument("--check-offline", action="store_true",
                    help="Report whether the folder plays with no network (stale stylesheet, CDN slides, "
                         "remote references); writes nothing. Exit 1 when it does not")
    args = ap.parse_args()

    deck_dir = os.path.abspath(args.deck_dir)
    if not os.path.isdir(deck_dir):
        sys.exit(f"error: no such deck dir: {deck_dir}")

    state = load_json(os.path.join(deck_dir, "deck-state.json"), {})
    slides = sorted(state.get("slides", []) or [], key=lambda s: s.get("n", 0))
    slide_files = [s["file"] for s in slides if s.get("file")]
    if not slide_files:
        sys.exit(f"error: deck-state.json in {deck_dir} has no slides[] with a 'file' field — "
                 f"nothing to assemble")

    if args.check_offline:
        sys.exit(check_offline(deck_dir, slide_files))

    # ONE title for index.html and deck-metadata.json (2026-12-14: the viewer took deck-state's
    # `deck` or "Untitled Deck" while the metadata took the brief's H1, and a deck whose state
    # names none opened as "Untitled Deck"): --title, else a title the metadata already carries
    # (one set by --title stays), else deck-state's `deck`, else the brief's H1.
    _prev = (load_json(os.path.join(deck_dir, "deck-metadata.json"), {}) or {}).get("title")
    title = (args.title or (_prev if _prev and _prev != "Untitled Deck" else None) or state.get("deck")
             or parse_intake(os.path.join(deck_dir, "deck-brief.md")).get("title") or "Untitled Deck")

    # index.html — plain viewer, or the two-stage motion viewer when deck AND pack both say so
    try:
        ds = _load_ds(deck_dir=deck_dir)
    except SystemExit:
        ds = None
    settings = motion_settings(state, deck_dir, ds)

    # no network at present time (see the module docstring). First, because it is the one
    # step that can fail: a deck that cannot be made offline is left exactly as it was.
    if args.cdn:
        back = deck_offline.make_cdn(deck_dir, slide_files,
                                     pack_gsap=ds.motion().get("gsapUrl") if settings else None)
        offline = {"enabled": False, "complete": False}
        offline_line = f"CDN deck (--cdn): needs the network to render{f'; {back} slide(s) turned back' if back else ''}"
    else:
        try:
            offline = deck_offline.make_offline(deck_dir, slide_files, gsap=bool(settings),
                                                log=lambda m: print(f"offline: {m}", file=sys.stderr) if m.startswith("warning") else None)
        except deck_offline.OfflineError as e:
            print(f"error: this deck cannot be made offline — {e}\n"
                  f"       Nothing was written. Fix the cause and re-run, or pass --cdn to build a deck "
                  f"that needs the network every time it is opened.", file=sys.stderr)
            sys.exit(2)
        parts = []
        if offline["stylesheet"]:
            parts.append(f"Tailwind {offline['tailwind']} → {offline['stylesheet']} "
                         f"({offline['css_bytes'] // 1024} KB, {offline['tailwind_slides']} slide(s))")
        if offline["gsap"]:
            parts.append(f"GSAP {deck_offline.GSAP_VERSION} → {offline['gsap']}")
        parts += [f"{v['package']} {v['version']} → {v['file']}" for v in offline["vendored"]]
        offline_line = "offline: " + ("; ".join(parts) if parts else "nothing to localise (no slide loads Tailwind)")
        if offline["remote"]:
            print(f"WARNING: this deck is NOT fully offline — {len(offline['remote'])} reference(s) still "
                  f"need the network:", file=sys.stderr)
            for r in offline["remote"][:20]:
                print(f"  {r['file']}: {r['url']}", file=sys.stderr)

    index_path = os.path.join(deck_dir, "index.html")
    with open(index_path, "w", encoding="utf-8") as f:
        if settings:
            font_family = ds.get("typography.familyLabel", "sans-serif")
            f.write(build_motion_index_html(title, slide_files, settings, font_family, deck_dir))
        else:
            f.write(build_index_html(title, slide_files, deck_dir))
    runtime = install_motion_runtime(deck_dir) if settings else []

    # deck-metadata.json — merge onto whatever already exists so an export
    # record (exports/status/created_at/version) is never silently wiped.
    meta_path = os.path.join(deck_dir, "deck-metadata.json")
    existing = load_json(meta_path, {})
    intake = parse_intake(os.path.join(deck_dir, "deck-brief.md"))

    meta = dict(existing)  # preserve unknown/legacy fields verbatim
    meta["title"] = title
    for k in ("client", "engagement", "audience", "deck_type"):
        if intake.get(k):
            meta[k] = intake[k]
        else:
            meta.setdefault(k, existing.get(k))
    meta["slide_count"] = len(slide_files)
    meta["deck_path"] = deck_dir + os.sep
    meta["deck_url"] = "file://" + os.path.join(deck_dir, "index.html")
    meta["deck_brief"] = "deck-brief.md" if os.path.isfile(os.path.join(deck_dir, "deck-brief.md")) else existing.get("deck_brief")
    meta["dials"] = state.get("dials", existing.get("dials", {}))
    meta.setdefault("created_at", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    meta.setdefault("version", "1.0")
    meta.setdefault("status", "in_progress")
    meta.setdefault("exports", {})
    if settings:
        meta["motion"] = {"enabled": True, "transition": settings["transition"]["type"],
                          "steps": settings["steps"], "viewer": "motion/viewer.js"}
    else:
        meta["motion"] = {"enabled": False}
    meta["offline"] = {k: v for k, v in offline.items() if k not in ("css_bytes", "slides_rewritten", "tailwind_slides")}

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
        f.write("\n")

    kind = (f"motion viewer: {settings['transition']['type']} {settings['transition']['durationMs']} ms"
            f"{', steps' if settings['steps'] else ''}; runtime {', '.join(runtime)}") if settings else "plain viewer"
    print(f"wrote {index_path} ({len(slide_files)} slide(s); {kind})")
    print(offline_line)
    print(f"wrote {meta_path}")


if __name__ == "__main__":
    main()
