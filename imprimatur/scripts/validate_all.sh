#!/usr/bin/env bash
#
# Everything, in one command.
#
# Four documents used to carry their own copy of "the acceptance test", with three
# different working directories and two different expected outputs between them. This
# is the one that runs, and the others link here.
#
# Usage:
#   scripts/validate_all.sh              # full run
#   scripts/validate_all.sh --fast       # skip the browser-rendered checks
#
# Exit 0 only if every stage passes.

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN="$(dirname "$HERE")"
REPO="$(dirname "$PLUGIN")"
PY="${PYTHON:-python3}"
FAST=0
[[ "${1:-}" == "--fast" ]] && FAST=1

pass=0; fail=0
bold=$'\033[1m'; red=$'\033[31m'; green=$'\033[32m'; dim=$'\033[2m'; off=$'\033[0m'
[[ -t 1 ]] || { bold=""; red=""; green=""; dim=""; off=""; }

stage() {  # stage "name" command...
  local name="$1"; shift
  local out rc
  out="$("$@" 2>&1)"; rc=$?
  if [[ $rc -eq 0 ]]; then
    printf "  %s✓%s %-42s %s\n" "$green" "$off" "$name" "${dim}$(tail -1 <<<"$out")${off}"
    pass=$((pass+1))
  else
    printf "  %s✗%s %-42s\n" "$red" "$off" "$name"
    sed 's/^/      /' <<<"$out" | tail -20
    fail=$((fail+1))
  fi
}

echo "${bold}Imprimatur — full check${off}"
echo "  plugin: $PLUGIN"
"$PY" "$HERE/ds_config.py" | sed 's/^/  /'
echo
# The pack under test is whatever ds_config resolves (DECK_DESIGN_SYSTEM, else the default
# pack inside the engine folder, design-system/). The browser checks and the acceptance run below used to glob the
# sibling folder by name, so pointing the env at another pack judged one pack's slides by
# another pack's rules (2026-10-28).
PACK_ROOT="$("$PY" -c "import sys; sys.path.insert(0, '$HERE'); from ds_config import load; print(load().root)" 2>/dev/null)"
[[ -n "$PACK_ROOT" ]] || PACK_ROOT="$PLUGIN/design-system"

# ── 1. structure ──────────────────────────────────────────────────────────
# Every skill must be exactly one SKILL.md at skills/<name>/, with frontmatter the
# Skills API accepts. Nested SKILL.md files load in Claude Code but are rejected on
# upload, so this is what stops the plugin being unpublishable.
echo "${bold}structure${off}"
VALIDATOR=""
shopt -s nullglob
for cand in \
  "$HOME"/Library/Application\ Support/Claude/local-agent-mode-sessions/*/*/*/skills/skill-creator \
  "$HOME"/.claude/skills/skill-creator \
  "$HOME"/.claude/plugins/*/*/skills/skill-creator; do
  if [[ -f "$cand/scripts/quick_validate.py" ]]; then VALIDATOR="$cand"; break; fi
done
shopt -u nullglob
if [[ -n "$VALIDATOR" ]]; then
  for s in "$PLUGIN"/skills/*/; do
    stage "skill: $(basename "$s")" env -C "$VALIDATOR" "$PY" -m scripts.quick_validate "$s"
  done
else
  echo "  ${dim}- skill-creator not found; skipping frontmatter validation${off}"
fi
stage "agents have valid frontmatter" "$PY" - "$PLUGIN" <<'EOF'
import glob, re, sys, os
try:
    import yaml
except ImportError:
    print("pyyaml not installed — skipped"); sys.exit(0)
plugin = sys.argv[1]
found = sorted(glob.glob(os.path.join(plugin, "agents", "*.md")))
bad = [] if found else ["no agent definitions found under agents/"]
for p in found:
    m = re.match(r'^---\n(.*?)\n---', open(p, encoding="utf-8").read(), re.S)
    if not m:
        bad.append(f"{p}: no frontmatter"); continue
    try:
        fm = yaml.safe_load(m.group(1))
    except Exception as e:
        bad.append(f"{p}: {e}"); continue
    missing = {"name", "description", "tools", "model"} - set(fm)
    if missing:
        bad.append(f"{os.path.basename(p)}: missing {sorted(missing)}")
for b in bad:
    print(b)
print(f"{len(found)} agent(s), {len(bad)} problem(s)")
sys.exit(1 if bad else 0)
EOF
# One manifest, every agent: the generated adapter files are what pipeline.json writes now, and
# what every agent reads (engine, roles, skills) names no agent, model or agent tool (stage 4).
stage "adapters generated from pipeline.json"  "$PY" "$HERE/build_adapters.py" --check
stage "adapters: drift caught, briefs verbatim" "$PY" "$HERE/test_adapters.py"
stage "neutral hook runner: bindings, real checks, fail-open" "$PY" "$PLUGIN/hooks/test_dispatch.py"
stage "Codex hooks: config and translator (from its docs)" "$PY" "$PLUGIN/hooks/test_codex_hook.py"
stage "Pi / oh-my-pi extension contract (from their docs)" "$PY" "$PLUGIN/adapters/pi/test_extension.py"
stage "Hermes plugin contract (as measured)" "$PY" "$PLUGIN/adapters/hermes/test_plugin.py"
stage "MCP server: doctor, next, check, run over stdio" "$PY" "$HERE/test_mcp_server.py"
stage "engine, roles, skills name no agent"    "$PY" "$HERE/check_agent_neutral.py"
stage "agent-neutral lint: seeded words FAIL"  "$PY" "$HERE/test_check_agent_neutral.py"
# The prose that tells agents how to use the code: dangling plugin paths, malformed roots,
# stale agent/hook/recipe/format counts, one pack's values written as rules (2026-12-01).
stage "skill docs match the code" "$PY" "$HERE/check_skill_docs.py"
stage "skill-doc lint: seeded drift FAILs" "$PY" "$HERE/test_check_skill_docs.py"

# ── 2. the engine must not know a brand ───────────────────────────────────
# Nothing ever checked that the engine obeys its own brand-agnosticism rule, which is
# how a retired palette accumulated across 72 sites in engine code.
echo
echo "${bold}brand firewall${off}"
stage "no unexplained hexes in engine code" "$PY" "$HERE/check_engine_clean.py"
# The public snapshot strips the client packs; their names must not sit in the text that
# ships either (publish/manifest.json says which; a checkout without it passes).
stage "no client names in published text" "$PY" "$HERE/check_client_names.py"

# ── 3. the pack ───────────────────────────────────────────────────────────
echo
echo "${bold}pack${off}"
stage "brand rules (templates + snippets + charts)" "$PY" "$HERE/validate.py"
# The pack's gallery (docs.gallery) is part of the pack when it ships one: it must list
# every template. A pack without the file is skipped.
GALLERY="$("$PY" -c "import sys; sys.path.insert(0, '$HERE'); from ds_config import load; ds = load(); print(ds.path(ds.get('docs.gallery', 'gallery.html')))" 2>/dev/null)"
if [[ -n "$GALLERY" && -f "$GALLERY" ]]; then
  stage "gallery lists every template" "$PY" "$HERE/build_gallery.py" --check
fi
if [[ $FAST -eq 0 ]]; then
  # No mapfile here: macOS ships bash 3.2. Plain globbing, with nullglob so an absent
  # directory yields nothing rather than a literal pattern.
  shopt -s nullglob
  SLIDES=( "$PACK_ROOT"/templates/*.html \
           "$PACK_ROOT"/charts/*.html \
           "$PACK_ROOT"/snippets/*.html )
  shopt -u nullglob
  # Every render tool reads a page once it is ready (page_ready.py), not after networkidle + a sleep.
  stage "page readiness: late styles, charts, images; no sleep" "$PY" "$HERE/test_page_ready.py"
  if [[ ${#SLIDES[@]} -eq 0 ]]; then
    echo "  ${red}✗${off} no slides found under $PACK_ROOT"
    fail=$((fail+1))
  else
    stage "WCAG AA contrast"         "$PY" "$HERE/check_contrast.py" "${SLIDES[@]}"
    stage "canvas bounds+collisions" "$PY" "$HERE/check_overflow.py" "${SLIDES[@]}"
    stage "silent paint"             "$PY" "$HERE/check_paint.py"    "${SLIDES[@]}"
  # The gradient contrast sampler hides labels to measure behind them: the page it hands on to
  # the next check must be the page it got.
  stage "gradient sampler leaves the page as found" "$PY" "$HERE/test_check_gradient.py"
    # Stragglers, one-word heading tails, flat type ramp: WARN unless the pack's textLayout
    # gates a rule, so this stage fails only on a pack that has asked for it.
    stage "line breaks + type ramp"  "$PY" "$HERE/check_text_layout.py" "${SLIDES[@]}"
  fi
else
  echo "  ${dim}- browser checks skipped (--fast)${off}"
fi
# Template sample copy (check_copy.py, template mode): placeholders are a template's job; a
# banned phrase is a WARN for the pack owner (the deck run FAILs whatever a slide keeps).
stage "copy lint: template sample copy" "$PY" "$HERE/check_copy.py" --templates
# Text that ships unstyled: a pack token class that does not exist (FAIL), text nothing sizes (WARN).
stage "unknown token classes, unsized text" "$PY" "$HERE/test_validate_classes.py"
stage "qa cache: a check re-runs exactly when its input changed" "$PY" "$HERE/test_qa_cache.py"
# motion_harness.py's cache (result_cache.py, no browser): only the changed slides and the cuts touching them
stage "harness cache: changed slides and the cuts touching them" "$PY" "$HERE/test_harness_cache.py"
# One command and one browser per slide, a limit on the checks at work, caches that several runs write at once.
stage "measure: one command per slide, a limit on checks at work, no pass over what was not checked" "$PY" "$HERE/test_measure.py"
# The fast flow: one contract, a builder and a critic per slide, the steps next walks for it (one real check of one slide).
stage "fast flow: contract, packets, one slide's way, the steps" "$PY" "$HERE/test_fast_deck.py"
stage "audit eval: recall + precision" "$PY" "$HERE/run_evals.py" audit
# log_slide.py --deviation (1.6.5): a revision round's --append calls keep one line per slide
stage "bookkeeping eval: one Deviations line per slide" "$PY" "$HERE/run_evals.py" bookkeeping
if [[ $FAST -eq 0 ]]; then
  # Defects qa.py once passed and a reviewer caught: each seeded slide must FAIL naming the
  # element, its fixed twin must pass. A render check that cannot fail its own repro is not a gate.
  stage "render eval: seeded FAIL, fixed PASS" "$PY" "$HERE/run_evals.py" render
  # Co-brand lockup (1.6.1): new_slide.py applies the deck's declared lockup to every copy,
  # and each seeded break (removed, swapped, broken image, lifted, shrunk, unfiltered) FAILs.
  stage "cobrand eval: applied on copy, seeded FAILs" "$PY" "$HERE/run_evals.py" cobrand
  # PPTX export (1.6.5): mig<span>V</span>isor<sup>™</sup> stays one word with a superscript
  # run; text on a background-image element stays editable over a background-only picture.
  stage "export eval: inline runs, text over bg layers" "$PY" "$HERE/run_evals.py" export
  # Contrast over a SIBLING gradient layer is pixel-sampled, not read as white-on-white.
  stage "contrast eval: sibling background layers" "$PY" "$HERE/run_evals.py" contrast
  # check_diagram.py (1.7.0): box spill, connectors through text, arrow tips, connector
  # contrast, accent bars, vocabulary; and the QA freeze beating a deck's !important rule.
  stage "diagram eval: seeded FAIL, look-alikes + fixed PASS" "$PY" "$HERE/run_evals.py" diagram
fi
stage "acceptance: templates pass, fixture fails" \
  "$PY" "$PLUGIN/skills/design-system-forge/scripts/verify_pack.py" \
  --pack "$PACK_ROOT" --orchestrator "$PLUGIN"

# ── 4. the gates themselves ───────────────────────────────────────────────
# A gate that cannot fail is worse than no gate, so the gates have their own tests.
echo
echo "${bold}gates${off}"
stage "export gate"             "$PY" "$PLUGIN/hooks/test_export_gate.py"
stage "imprimatur next: every step, never past a failed check" "$PY" "$HERE/test_next.py"
if [[ $FAST -eq 0 ]]; then
  stage "gates without hooks: check, door, exporters" "$PY" "$HERE/test_gates.py"
else
  stage "gates without hooks (no browser)" "$PY" "$HERE/test_gates.py" --no-browser
fi
if [[ $FAST -eq 0 ]]; then
  stage "imprimatur run: a step's commands, the same gates, stops on a failure" "$PY" "$HERE/test_run.py"
else
  stage "imprimatur run (no browser)" "$PY" "$HERE/test_run.py" --no-browser
fi
# The conformance kit (stage 5): the reference deck is what the ACME templates give now, and
# the engine part holds — the good path to a verified PDF, the reference QA reproduced, one
# planted defect per gate refused by the check and by the exporter. Uses ACME whatever pack is
# under test; prints SKIP in a checkout without it.
stage "conformance: reference deck current" "$PY" "$PLUGIN/conformance/build_reference.py" --check
stage "conformance: what a recorded run says" "$PY" "$PLUGIN/conformance/test_record.py"
stage "model comparison tooling (no model)" "$PY" "$PLUGIN/conformance/test_compare.py"
if [[ $FAST -eq 0 ]]; then
  stage "conformance kit: good path, reference QA, planted defects" "$PY" "$PLUGIN/conformance/run_conformance.py"
else
  stage "conformance kit (no browser)" "$PY" "$PLUGIN/conformance/run_conformance.py" --no-browser
fi
stage "export summary (waivers)" "$PY" "$PLUGIN/hooks/test_export_notify.py"
stage "batch-slide-write block" "$PY" "$PLUGIN/hooks/test_block_batch_slide_write.py"
stage "static write check (hook JSON)" "$PY" "$PLUGIN/hooks/test_slide_write_check.py"
stage "designer stop gate"      "$PY" "$PLUGIN/hooks/test_designer_stop_gate.py"
stage "designer stop gate: whose slides"   "$PY" "$PLUGIN/hooks/test_own_slides.py"
stage "audit reports saved by the hook" "$PY" "$PLUGIN/hooks/test_save_report.py"
stage "model mix: tiers, moves, what ran" "$PY" "$PLUGIN/scripts/test_tiers.py"
stage "large-template read guard" "$PY" "$PLUGIN/hooks/test_block_large_template_read.py"
stage "orchestrator lane guard" "$PY" "$PLUGIN/hooks/test_orchestrator_guard.py"
stage "agent header injection"  "$PY" "$PLUGIN/hooks/test_agent_header.py"
stage "hook output contracts (from the docs)" "$PY" "$PLUGIN/hooks/test_hook_contracts.py"
stage "pack resolution from deck-state"  "$PY" "$PLUGIN/hooks/test_ds_config_deck_state.py"
# 1.10: the engine finds itself and its default pack with no install manifest beside it.
stage "doctor: this install is ready"    "$PY" "$PLUGIN/bin/imprimatur" doctor
if [[ $FAST -eq 0 ]]; then
  stage "engine runs from a bare copy"   "$PY" "$HERE/test_portable_root.py"
else
  stage "engine runs from a bare copy (no browser)" "$PY" "$HERE/test_portable_root.py" --no-browser
fi
stage "no symlinks tracked" bash -c '! git -C "$1" ls-files -s 2>/dev/null | grep "^120000"' _ "$REPO"
stage "engine helper scripts smoke" "$PY" "$HERE/test_helpers.py"
stage "telemetry: split messages once, cost by kind and phase" "$PY" "$HERE/telemetry/test_session_stats.py"
stage "run cost: servers end at acceptance, the motion guide" "$PY" "$HERE/test_run_cost.py"
stage "lean start: only what a deck uses, the user's own settings kept" "$PY" "$PLUGIN/adapters/claude/test_start.py"
stage "daily run: one call per answer, what an agent costs" "$PY" "$HERE/test_quick.py"
stage "engine CLI: contracts the example decks broke" "$PY" "$HERE/test_engine_cli.py"
# Forge layers: prose (named rules, brief budget), surface rhythm (plan_check), evidence tags,
# DESIGN.md and site probes, fidelity diff. Local fixtures only; the site probe and the
# rendered fidelity pairs need the browser.
if [[ $FAST -eq 0 ]]; then
  stage "forge: prose, surface rhythm, evidence tags, site probe, fidelity" "$PY" "$PLUGIN/skills/design-system-forge/scripts/test_forge.py"
else
  stage "forge layers (no browser)" "$PY" "$PLUGIN/skills/design-system-forge/scripts/test_forge.py" --no-browser
fi
# Copy lint, line breaks + type ramp, waivers (2026-11-30): the pure rules always; the seeded
# render (straggler, heading tail, flat ramp vs its fixed twin) and qa.py with and without a
# waiver on a scratch deck from the pack's own content template only in the full run.
if [[ $FAST -eq 0 ]]; then
  stage "copy lint, text layout, waivers"  "$PY" "$HERE/test_text_checks.py"
else
  stage "copy lint, text layout, waivers (no browser)" "$PY" "$HERE/test_text_checks.py" --no-browser
fi
# Every figure, week marker and quote on the slides, looked up in the deck's sources (report only).
stage "trace check: values against the sources" "$PY" "$HERE/test_trace_check.py"
# Facts survive a restyle or a refine round (fact_record.py, read by the export gate); the deck
# idea's anchor and swap test (plan_check.py) and the titles-only read (narrative_brief.py).
stage "fact record: restyle keeps, changes named" "$PY" "$HERE/test_fact_record.py"
stage "deck idea + titles-only read"     "$PY" "$HERE/test_deck_idea.py"
# A join between two slides is named on both briefs and marked on both slides (check_joins.py).
if [[ $FAST -eq 0 ]]; then
  stage "joins: both briefs, both slides, the deck gate" "$PY" "$HERE/test_joins.py"
else
  stage "joins: both briefs, both slides (no browser)" "$PY" "$HERE/test_joins.py" --no-browser
fi
stage "story scorecard: holds, order, carries, cuts" "$PY" "$HERE/test_story_score.py"
stage "deck scorecard: before/after table, packs, history" "$PY" "$HERE/test_deck_scorecard.py"
# The parts of a drawing (motion_parts.py, 2026-12-19): GROUP FADE, SERIES AT ONCE, AGAINST READING,
# PART GRAMMAR, the fine split-exposure run and the overlay rule of EMPTY CONTAINER — the judges on
# hand-made samples always; a six-slide fixture through motion_harness.py in the full run.
if [[ $FAST -eq 0 ]]; then
  stage "motion parts: group fade, series, reading, grammar" "$PY" "$HERE/test_motion_parts.py"
else
  stage "motion parts (no browser)" "$PY" "$HERE/test_motion_parts.py" --no-browser
fi
if [[ $FAST -eq 0 ]]; then
  stage "blind crit: evidence gate, verdict rule, render" "$PY" "$HERE/test_blind_crit.py"
else
  stage "blind crit (no browser)"        "$PY" "$HERE/test_blind_crit.py" --no-browser
fi
# The art direction (check art) and the ambition measure (ambition_score.py, run by check deck):
# the pack's own templates copied verbatim FAIL as bare templates, the same slides with a drawing
# of their own PASS, a larger type treatment is a device, the owner's waiver counts.
if [[ $FAST -eq 0 ]]; then
  stage "ambition: art check, bare templates FAIL, drawn PASS" "$PY" "$HERE/test_ambition_score.py"
else
  stage "ambition: art check, verdict rules (no browser)" "$PY" "$HERE/test_ambition_score.py" --no-browser
fi
if [[ $FAST -eq 0 ]]; then
  stage "deck-motion: viewer, choreography, static equivalence" "$PY" "$HERE/test_motion.py"
else
  stage "deck-motion (no browser)" "$PY" "$HERE/test_motion.py" --no-browser
fi
# A timeline is built from the spec alone: no Math.random / Date.now / performance.now in the runtime
# (the readiness poll and the viewer's key press are allowed by name). The seek determinism gate itself
# (forward, reverse, cold) is part of the timing tests below.
stage "motion clock: no random or wall clock in a timeline" "$PY" "$HERE/check_motion_clock.py"
# Motion timing (improvements wave 2a): director anchors and cues resolved to seconds, trend lines drawn
# along x, counters that land, distance-scaled travel, holds flexed before moves, seek determinism.
if [[ $FAST -eq 0 ]]; then
  stage "motion timing: anchors, trace by x, counts, distance, flex, determinism" "$PY" "$HERE/test_motion_timing.py"
else
  stage "motion timing (no browser)" "$PY" "$HERE/test_motion_timing.py" --no-browser
fi
# Slides that join across their cuts (2026-12-19): a carried move capped to settle by 0.75 s, a pair
# on different grounds refused (and named at chunk time by --carry-check), subject joins from data-join.
if [[ $FAST -eq 0 ]]; then
  stage "motion joins: carry cap, ground, svg, subject joins" "$PY" "$HERE/test_motion_join.py"
else
  stage "motion joins (no browser)" "$PY" "$HERE/test_motion_join.py" --no-browser
fi
# Motion from the designers' labels and the door scenes come in by (2026-12-24): the rules, a labelled deck
# measured clean, unreadable and competing scene files named, a partial run that keeps carried elements.
if [[ $FAST -eq 0 ]]; then
  stage "motion faults: scene files, partial runs, the lock, cold seek, dashed lines" "$PY" "$HERE/test_motion_faults.py"
  stage "motion labels: rules, the scene door, a labelled deck" "$PY" "$HERE/test_motion_labels.py"
else
  stage "motion labels (no browser)" "$PY" "$HERE/test_motion_labels.py" --no-browser
fi
# The motion vocabulary as data (scripts/motion/gestures.json) must match the runtime, the
# choreographer and the personality tables, or the director and the critic read a fiction.
# Morphs, the explain grammar and the drawn annotation mark (wave 2b, 2026-12-18): plan rules always;
# frames, end state and the harness (slide and cut) in the full run.
if [[ $FAST -eq 0 ]]; then
  stage "motion: morphs, explain, drawn marks" "$PY" "$HERE/test_motion_morph.py"
else
  stage "motion: morphs, explain, drawn marks (no browser)" "$PY" "$HERE/test_motion_morph.py" --no-browser
fi
# Every scene example in the director's role and motion.md plans as written (no keyword read as a selector).
if [[ $FAST -eq 0 ]]; then
  stage "scene examples in the docs plan cleanly" "$PY" "$HERE/test_scene_examples.py"
else
  stage "scene examples in the docs plan cleanly (no browser)" "$PY" "$HERE/test_scene_examples.py" --no-browser
fi
stage "gesture catalogue matches the code" "$PY" "$HERE/check_gestures.py"
stage "gesture lint: seeded drift FAILs" "$PY" "$HERE/test_check_gestures.py"
# The cover's depth layers (H14): the forge split recomposes the still exactly, the idle drift
# is the static frame at every rest. Filmstrips around the moment of most motion (H6).
if [[ $FAST -eq 0 ]]; then
  stage "cover depth: exact split, still at every rest" "$PY" "$HERE/test_depth_drift.py"
  stage "motion strip: --around peak" "$PY" "$HERE/test_motion_strip.py"
else
  stage "cover depth (no browser)" "$PY" "$HERE/test_depth_drift.py" --no-browser
  stage "motion strip --around peak (no browser)" "$PY" "$HERE/test_motion_strip.py" --no-browser
fi
if [[ $FAST -eq 0 ]]; then
  # motion_harness.py: dead stretch, text overlap during the build, frame-hash baseline
  stage "motion harness: pace, overlap, baseline" "$PY" "$HERE/test_motion_harness.py"
  stage "motion: a shape turns to rest, then searches" "$PY" "$HERE/test_motion_turn.py"
  stage "motion: routes on a <line>, icons that spring in" "$PY" "$HERE/test_motion_routes.py"
  stage "motion: forward again after going back" "$PY" "$HERE/test_motion_back.py"
  # charts a library draws at run time (ECharts, vendored under scripts/testdata/): drawn whole
  # in the static tools, every pack chart draws, and their motion (reader, fingerprint, gestures)
  stage "chart motion: run-time charts, pack charts draw" "$PY" "$HERE/test_echarts_motion.py"
  # hero stills + image-filled titles (check_hero.py): seeded FAILs, and the PPTX ink fallback
  stage "hero eval: still, text-safe, ink fallback" "$PY" "$HERE/test_check_hero.py"
fi
# A folder deck plays with no network (deck_offline.py, run by assemble_deck.py). Always: every
# template goes offline and back byte for byte, the refusals, exit 2 with nothing written when
# there is no Tailwind CLI. With node: the compile, the vendoring, the stale-stylesheet check.
# Full run: verify_offline_deck.py on a scratch deck from the pack's own templates with the
# network blocked (0 requests leave the folder, 0 console errors, every slide within the
# html-export threshold of its CDN twin, motion played), and the same deck turned back to CDN
# must FAIL it.
if [[ $FAST -eq 0 ]]; then
  stage "offline deck: no request leaves the folder" "$PY" "$HERE/test_deck_offline.py"
  # The single-file export of a deck with two carried pairs (one with its own transform): planned,
  # exported, verify_html_export.py, a key-press walk 1 → 4 → 1 with the element on show in every
  # frame. The test's own scratch deck only: it calls export_html.build() without the export gate
  # (a test deck has no review round), so it is never pointed at a deck.
  stage "html export: carried pairs, verified and walked" "$PY" "$PLUGIN/skills/html-export/scripts/test_export_carry.py"
  stage "html export: a static deck, verified" "$PY" "$PLUGIN/skills/html-export/scripts/test_export_static.py"
  stage "video export: frame(t), chunks, resume, check" "$PY" "$PLUGIN/skills/html-export/scripts/test_export_video.py"
else
  stage "offline deck (no browser)"      "$PY" "$HERE/test_deck_offline.py" --no-browser
fi
# The presenter view (N in the viewer): notes read as the PPTX export reads them, inlined by
# assemble_deck.py; full run: two windows that move together, in the folder, the export and the plain viewer.
if [[ $FAST -eq 0 ]]; then
  stage "presenter view: notes, timers, two windows in step" "$PY" "$HERE/test_presenter_view.py"
else
  stage "presenter view (no browser)"   "$PY" "$HERE/test_presenter_view.py" --no-browser
fi
stage "pptx-export unit tests (svg2shapes, fonts, verify)" env -C "$PLUGIN/skills/pptx-export" "$PY" -m pytest tests/ -q -p no:cacheprovider
# PDF export verify (verify_pdf_export.py): count, page size and blank pages on drawn PDFs always;
# a real batch_convert.py export, swapped pages and a slide edited after the export in the full run.
if [[ $FAST -eq 0 ]]; then
  stage "pdf export verify: count, size, blank, page = slide" "$PY" "$PLUGIN/skills/pdf-export/scripts/test_verify_pdf_export.py"
  stage "pptx export at a 1280x720 canvas; verify fonts fall back as the slide does" "$PY" "$PLUGIN/skills/pptx-export/scripts/test_pptx_canvas.py"
else
  stage "pdf export verify (no browser)" "$PY" "$PLUGIN/skills/pdf-export/scripts/test_verify_pdf_export.py" --no-browser
fi
# Eval fixtures and graders (run_evals.py): the critic calibration deck still holds exactly its
# seeded defects (fixture rot), and the critic-report parsers and the review end-state grader
# still read canned reports the way they did when the baseline was recorded.
if [[ $FAST -eq 0 ]]; then
  stage "critic fixture: seeds intact, clean slides pass" "$PY" "$HERE/run_evals.py" critic-fixture
else
  stage "critic fixture (no browser)" "$PY" "$HERE/run_evals.py" critic-fixture --no-browser
fi
stage "eval graders: critic parsers, review end state" "$PY" "$HERE/test_eval_graders.py"
stage "svg-reconstruct unit tests" env -C "$PLUGIN/skills/svg-reconstruct" "$PY" -m pytest tests/ -q
stage "svg recipes build"       env -C "$PLUGIN/skills/svg-reconstruct" "$PY" -c '
import sys, glob, json; sys.path.insert(0, ".")
from recipes.registry import get_builder
n = 0
for c in sorted(glob.glob("configs/example_*.json")):
    get_builder(json.load(open(c))["type"])(c, "/tmp/_validate_all.svg"); n += 1
print(f"{n}/20 recipes build")'

echo
if [[ $fail -eq 0 ]]; then
  echo "${green}${bold}All $pass stage(s) pass.${off}"
else
  echo "${red}${bold}$fail stage(s) FAILED${off} ($pass passed)."
fi
exit $(( fail > 0 ))
