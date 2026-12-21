/* imprimatur deck-motion — viewer runtime (copied into <deck>/motion/ by assemble_deck.py).
 *
 * Two stacked iframes (stage-a / stage-b). The active stage shows the current slide; the
 * other one preloads the next slide, hidden. Navigating runs a transition between the two
 * stage wrappers (WAAPI, no library) and swaps roles. Slides built with motion.js hold
 * their entrance until this viewer sends `play`, so a preloaded slide never animates
 * unseen; slides without motion.js simply appear.
 *
 * Parent ↔ slide protocol (postMessage, {ns:"imprimatur-motion", type, ...}, origin "*" —
 * local files, nothing secret):
 *   slide → viewer : ready{total_ms, steps, stages, static} · key{key, shiftKey} · step{stage, of, settled, remaining} ·
 *                    complete · entered{first_ms, landed, ink_ms, moved} · seeked · ended · carry{n, snap} · left{kept}
 *   viewer → slide : enter{from, cover, meet, back, carry, snap} · play · seek{t} · next-step · prev-step · to-end · restart ·
 *                    set-static{value} · carry?{with} · leave{to, ms, held} · seek-leave{t}
 *
 * GOING BACK shows the earlier slide finished: nothing is built a second time. Two finished slides
 * dissolving into each other are two texts on top of each other, so on a cut that shows both
 * stages through each other the earlier slide's built content is held back and fades in as one
 * piece when the slide being left is all but gone (`enter{back}`, then `play` at spec.backAt). A
 * cut whose incoming stage is opaque all the way (a push) brings the slide in whole.
 *
 * THE CARRY CUT. choreograph.py plans it between one pair of neighbours that both mark an element
 * `data-carry`: the element stays on screen and travels to its new place. It plays only between
 * that pair, forward or back, on the arrow keys; a jump (digits, Home, End) gets the deck's own
 * cut, and so does a pair when either slide does not answer `carry?` (a static slide never
 * does) or the reader asked for reduced motion. The slide being left fades everything it built
 * except the element (`leave`), the stages dissolve over the last 120 ms, the arriving slide
 * moves the element from the old place to the new one on a clock of its own.
 *
 * Keys: → ↓ Space PageDown = next slide · ← ↑ PageUp = previous slide (shown in its end state) ·
 *       Home / End · digits + Enter = go to slide · F = fullscreen · S = toggle motion (persisted) ·
 *       T = toggle presenter steps · N = presenter view (a second window: this slide at its step, the next,
 *       the speaker notes, timers; keys in either window drive both — scripts/presenter.js) ·
 *       ?static=1 on index.html forces the static deck · ?slide=N opens on slide N.
 *       Inside the review page (Present mode) the viewer reports at{n} to it and hands Esc / C back as host-key.
 *
 * PRESENTER STEPS (off unless the deck asked for them at intake; T or the Steps button; ?steps=1 /
 * ?steps=0 on index.html). With them on, slides load with ?steps=1: a slide the choreographer
 * split into steps plays its first one on arrival and waits. Forward then plays the next step —
 * or, while a step is still building, brings it to rest — and leaves the slide only from its
 * last step at rest. Back returns to the previous settled step at once, and from the first step
 * to the previous slide (shown finished: back again walks its steps down). With them off no slide
 * is asked for steps and every key does what it did before there were any.
 *
 * Config comes from window.__DECK written by assemble_deck.py:
 *   { slides: ["01-cover.html", …], transition: {type, durationMs}, easing: "cubic-bezier(…)|ease",
 *     scaleStage: true only when the deck's personality lets text scale }
 */
(function () {
  "use strict";
  var NS = "imprimatur-motion";
  var cfg = window.__DECK || {};
  var slides = cfg.slides || [];
  var transition = cfg.transition || { type: "crossfade", durationMs: 450 };
  var perSlide = cfg.transitions || {};        // {file: type} written by choreograph.py (template overrides)
  var DEFAULT_MS = { crossfade: 450, push: 500, "zoom-through": 550, "zoom-blur": 650, "whip-pan": 420, "light-leak": 700, "push-depth": 560, carry: 200, none: 0 };
  var CARRY_DISSOLVE_MS = 120;     // the carry cut: the stages dissolve over its last 120 ms (a hard swap pops whatever the two grounds do not share)
  var PAN_HANDOVER = 0.4;          // the whip-pan: where (as a share of its eased progress) the two stages' opacities hand over, both just under a quarter
  var BACK_LEAD_MS = 30;           // going back: the earlier slide's content starts to fade in this long before the slide being left is under a quarter of its contrast
  var leak = document.getElementById("leak");
  var BLUR = cfg.blur === "none" ? 0 : cfg.blur === "full" ? 1 : 0.4;
  // a whole-stage blur is the most expensive filter a page can run (1920×1080 layer): capped at 4 px whatever the dial
  var bl = function (px) { return "blur(" + Math.min(4, Math.round(px * BLUR)) + "px)"; };
  var easing = cfg.easing || "cubic-bezier(0.45, 0, 0.55, 1)";
  if (!slides.length) return;

  var params = new URLSearchParams(location.search);
  var staticMode = params.get("static") === "1";
  var reducedMotion = false;
  try { reducedMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (e) {}
  try { if (localStorage.getItem("imprimatur.motion") === "off") staticMode = true; } catch (e) { /* private window */ }
  // presenter steps: the deck's intake default, then what this presenter last chose for THIS deck, then the URL
  var stepping = cfg.steps === true, stepsKey = "imprimatur.steps:" + location.pathname;
  try { var saved = localStorage.getItem(stepsKey); if (saved === "on" || saved === "off") stepping = saved === "on"; } catch (e) { /* private window */ }
  if (params.get("steps") === "1") stepping = true; else if (params.get("steps") === "0") stepping = false;

  var stages = [document.getElementById("stage-a"), document.getElementById("stage-b")];
  var frames = stages.map(function (s) { return s.querySelector("iframe"); });
  layerHint(false);     // (an index.html assembled before 2026-12 sets will-change on .stage for good: the inline style wins)
  var counter = document.getElementById("counter");
  var motionBtn = document.getElementById("motion-toggle");
  var stepsBtn = document.getElementById("steps-toggle");
  var active = 0;       // index into stages/frames
  var current = 0;      // slide index
  // ?slide=N (1-based) opens the deck on that slide: the review page's Present mode starts where the reviewer is
  var startAt = parseInt(params.get("slide") || "1", 10);
  if (startAt >= 1 && startAt <= slides.length) current = startAt - 1;
  // Hosted inside the review page (skills/deck-review/scripts/build_review.py): report the slide on
  // screen, and hand Esc / C back so the reviewer returns to comment on the slide they are watching.
  var host = null;
  try { if (window.parent && window.parent !== window) host = window.parent; } catch (e) { /* cross-origin parent */ }
  function toHost(msg) { if (host) try { host.postMessage(Object.assign({ ns: NS }, msg), "*"); } catch (e) {} }
  var busy = false;
  var digits = "";
  var presenter = null;   // the presenter view (N), set up below
  var state = [newState(), newState()];   // per frame: what the slide reported

  function newState() { return { file: null, ready: false, steps: 0, remaining: 0, totalMs: 0, complete: false, loaded: false, stages: 0, stage: 0, settled: false }; }
  function slideUrl(n) { return slides[n] + (staticMode ? "?static=1" : stepping ? "?steps=1" : ""); }
  function post(frame, msg) {
    try { frame.contentWindow.postMessage(Object.assign({ ns: NS }, msg), "*"); } catch (e) { /* not loaded yet */ }
  }
  function setCounter() {
    toHost({ type: "at", n: current, total: slides.length });
    if (!counter) { if (presenter) presenter.update(); return; }
    var st = state[active], text = (current + 1) + " / " + slides.length;
    if (stepping && !staticMode && st && st.stages > 1) text += " · " + (st.stage + 1) + "/" + st.stages;     // which step of this slide is on screen
    counter.textContent = text;
    if (presenter) presenter.update();
  }

  // ── loading ────────────────────────────────────────────────────────────────
  function load(idx, n) {
    var f = frames[idx];
    var st = state[idx] = newState();
    st.file = slides[n];
    return new Promise(function (resolve) {
      var done = false;
      function finish() { if (!done) { done = true; st.loaded = true; resolve(); } }
      f.addEventListener("load", finish, { once: true });
      setTimeout(finish, 2500);            // a frame that never fires load must not wedge the deck
      f.src = slideUrl(n);
    });
  }
  function preload(n) {
    if (n < 0 || n >= slides.length) return;
    var idle = 1 - active;
    if (state[idle].file === slides[n] && state[idle].loaded) return;
    load(idle, n);
  }

  // ── transitions (on the stage wrappers, never inside the slide) ───────────
  // A stage that carries text is never scaled unless the deck's personality lets text scale
  // (window.__DECK.scaleStage, written by assemble_deck.py): a scaled stage re-rasterises every
  // glyph on it, the same flicker the scale budget bans inside a slide. Without it zoom-blur and
  // zoom-through play as a crossfade, light-leak loses its 2 % scale-in and push-depth its 6 %
  // scale-out; the rest of each cut (the leak, the push, the dim) is unchanged.
  var SCALE_OK = !!cfg.scaleStage;
  // A cut that moves the stages may name the way the deck travels (2026-12): `push:down`,
  // `push-depth:up`, `whip-pan:left`. down = we sink: the slide being left rises out and the new
  // one comes up from below; up is the reverse; right is a bare push (the new slide from the
  // right), left its mirror. Going back mirrors it, as it mirrors a bare push. → {type, dir}
  var DIRECTED = { push: 1, "push-depth": 1, "whip-pan": 1 };
  function cutOf(t) {
    var m = /^([a-z-]+):(left|right|up|down)$/.exec(t || "");
    return m ? { type: m[1], dir: DIRECTED[m[1]] ? m[2] : null } : { type: t, dir: null };
  }
  function transitionFor(inFile) {
    var own = perSlide[inFile] === "carry" ? null : perSlide[inFile];      // (`carry` belongs to one pair of neighbours: carryCut() decides when it plays)
    var c = cutOf(staticMode ? "none" : (own || transition.type || "crossfade")), type = c.type;
    if (!SCALE_OK && (type === "zoom-blur" || type === "zoom-through")) type = "crossfade";
    var ms = staticMode ? 0 : (type === cutOf(transition.type || "crossfade").type && transition.durationMs ? transition.durationMs : (DEFAULT_MS[type] || 500));
    return { type: type, ms: ms, dir: c.dir };
  }
  // the stage axis and the sign of the incoming stage's start for a cut's direction: a bare cut
  // and `right` are what a push always did (x, +), left is x −, down y + (from below), up y −
  function moveOf(dir, sign) {
    var ax = dir === "up" || dir === "down" ? "Y" : "X", s = dir === "left" || dir === "up" ? -1 : 1;
    return { tr: function (pct) { return "translate" + ax + "(" + (pct === 0 ? 0 : (s * sign * pct) + "%") + ")"; } };
  }
  // The cut as data: what each layer does, and how the incoming slide meets it.
  //   layers — [{who: "in" | "out" | "leak", frames, ms}] WAAPI keyframes on the stage wrappers
  //   cover  — the incoming stage arrives whole over the outgoing one (a push, a hard cut, the
  //            leak into the close): it brings its title tier with it, already in place, so an
  //            empty card never slides in. A cut that shows both stages through each other (the
  //            crossfade, a pan, a zoom) does not: on a crossfade the slide carries what is the
  //            same in the same place as on the slide being left (see `enter`), and on all of
  //            them the build starts early enough to meet the outgoing slide.
  //   playAt — ms after the key press at which the incoming slide's build starts. On a crossfade
  //            that is while the outgoing slide is still fading (40 % of the way) — or earlier,
  //            when the incoming slide says it needs longer to put something readable on stage
  //            (`entered.ink_ms`: a card whose content trails it, three eyebrows before a title).
  //            The new slide's first ink arrives before the old one is gone, so the screen never
  //            passes through an empty frame; measured, the two are never both readable for 0.1 s.
  //   meetAt — a crossfade, a pan or a zoom: ms after the key press at which the outgoing slide
  //            is all but gone; the build is timed to have ink on stage by then, and a slide that
  //            cannot make it even from the key press starts part-built (`enter.meet`).
  function cutSpec(type, ms, sign, dir) {
    var layers, cover = false, playAt = Math.round(ms * 0.7), mv = moveOf(dir, sign);
    switch (type) {
      case "zoom-blur":
        layers = [{ who: "in", frames: [{ transform: "scale(1.08)", opacity: 0, filter: bl(10) }, { transform: "scale(1)", opacity: 1, filter: "blur(0px)" }], ms: ms },
                  { who: "out", frames: [{ transform: "scale(1)", opacity: 1, filter: "blur(0px)" }, { transform: "scale(0.96)", opacity: 0, filter: bl(6) }], ms: ms * 0.85 }];
        playAt = Math.round(ms * 0.3); break;
      case "whip-pan":
        // A pan shows both stages through each other, and the two slides slide across each other
        // on the way. The opacities hand over at PAN_HANDOVER: the stage being left is under a
        // quarter of its opacity there and the arriving one just under it, so the two are never
        // both readable, and both are still ink (no empty frame). (Until 1.9.1 the arriving stage
        // started at 40 % and the leaving one faded over the whole pan: whatever the arriving slide
        // had on stage at the key press — its title, landed part-built for `meet` — was readable
        // over the old title for 0.2–0.275 s, measured.)
        // The arriving stage starts at 1 %, not 0: a filtered stage at exactly 0 is not rastered,
        // and its slide came back painted by partial repaints, a dither 0.65 MAE off the resting one.
        layers = [{ who: "in", frames: [{ transform: mv.tr(45), opacity: 0.01, filter: bl(12) }, { opacity: 0.24, offset: PAN_HANDOVER }, { transform: mv.tr(0), opacity: 1, filter: "blur(0px)" }], ms: ms },
                  { who: "out", frames: [{ transform: mv.tr(0), opacity: 1, filter: "blur(0px)" }, { opacity: 0.24, offset: PAN_HANDOVER }, { opacity: 0, offset: Math.min(1, PAN_HANDOVER * 1.35) }, { transform: mv.tr(-45), opacity: 0, filter: bl(12) }], ms: ms }];
        playAt = Math.round(ms * 0.3); break;
      case "push-depth":
        layers = [{ who: "in", frames: [{ transform: mv.tr(100), opacity: 1 }, { transform: mv.tr(0), opacity: 1 }], ms: ms },
                  { who: "out", frames: [{ transform: "scale(1)", opacity: 1, filter: "brightness(1)" }, { transform: SCALE_OK ? "scale(0.94)" : "scale(1)", opacity: 0.6, filter: "brightness(0.7)" }], ms: ms }];
        cover = true; break;
      case "light-leak":
        layers = [{ who: "leak", frames: [{ opacity: 0 }, { opacity: 0.95, offset: 0.45 }, { opacity: 0 }], ms: ms * 1.1 },
                  { who: "in", frames: [{ opacity: 0, transform: SCALE_OK ? "scale(1.02)" : "none" }, { opacity: 1, transform: SCALE_OK ? "scale(1)" : "none" }], ms: ms },
                  { who: "out", frames: [{ opacity: 1 }, { opacity: 0 }], ms: ms * 0.6 }];
        cover = true; playAt = Math.round(ms * 0.4); break;
      case "push":
        layers = [{ who: "in", frames: [{ transform: mv.tr(100), opacity: 1 }, { transform: mv.tr(0), opacity: 1 }], ms: ms },
                  { who: "out", frames: [{ transform: mv.tr(0), opacity: 1 }, { transform: mv.tr(-100), opacity: 1 }], ms: ms }];
        cover = true; break;
      case "zoom-through":
        layers = [{ who: "in", frames: [{ transform: "scale(1.06)", opacity: 0 }, { transform: "scale(1)", opacity: 1 }], ms: ms },
                  { who: "out", frames: [{ transform: "scale(1)", opacity: 1 }, { transform: "scale(0.96)", opacity: 0 }], ms: ms }];
        playAt = Math.round(ms * 0.3); break;
      case "carry":   // the outgoing slide fades what it does not keep (its own `leave`); the stages dissolve at the end; the traveller sets off when they have
        layers = [{ who: "in", frames: [{ opacity: 0 }, { opacity: 0, offset: Math.max(0, 1 - CARRY_DISSOLVE_MS / Math.max(1, ms)) }, { opacity: 1 }], ms: ms, easing: "linear" }];
        playAt = ms; break;
      case "none":
        layers = []; cover = true; playAt = 0; break;
      case "crossfade":
      default:
        // only the incoming stage fades (over an opaque outgoing one: no dip to the viewer's dark ground)
        layers = [{ who: "in", frames: [{ opacity: 0, transform: "none" }, { opacity: 1, transform: "none" }], ms: ms }];
        playAt = Math.round(ms * easedTime(0.4));
    }
    // when the outgoing slide is all but gone on a cut that shows both stages through each other
    var meetAt = type === "crossfade" ? Math.round(ms * easedTime(0.85))
               : type === "whip-pan" ? Math.round(ms * easedTime(PAN_HANDOVER))
               : (type === "zoom-blur" || type === "zoom-through") ? Math.round(ms * 0.55) : 0;
    var spec = { type: type, dir: DIRECTED[type] ? dir || null : null, ms: ms, layers: layers, cover: cover, playAt: playAt, meetAt: meetAt };
    spec.backAt = type === "carry" ? ms : backTime(spec);
    return spec;
  }
  // Going back through this cut: when may the earlier slide's content start to fade in? null — the
  // incoming stage is opaque all the way (a push, a hard cut): it brings the slide in whole, the two
  // are never seen through each other. Otherwise BACK_LEAD_MS before the slide being left drops
  // under a quarter of its contrast (the harness's line for a readable text) where the two stages
  // overlap — the only place two texts can sit on top of each other — read off the cut's own
  // layers: its opacity, times what the incoming stage lets through. (On a pan the incoming stage
  // is at 40 % from the start and covers the outgoing one early: held until the outgoing stage's
  // own opacity had dropped, the screen was empty for a frame — 0.025 s on two whip-pans measured.)
  function progressAt(u, ease) {
    if (ease === "linear") return u;
    var m = /cubic-bezier\(\s*([\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*([\d.]+)\s*,\s*(-?[\d.]+)\s*\)/.exec(ease || easing);
    if (!m || u <= 0 || u >= 1) return Math.max(0, Math.min(1, u));
    var x1 = +m[1], y1 = +m[2], x2 = +m[3], y2 = +m[4];
    var bez = function (t, a, b2) { return 3 * (1 - t) * (1 - t) * t * a + 3 * (1 - t) * t * t * b2 + t * t * t; };
    var lo = 0, hi = 1;
    for (var i = 0; i < 30; i++) { var mid = (lo + hi) / 2; if (bez(mid, x1, x2) < u) lo = mid; else hi = mid; }
    return bez((lo + hi) / 2, y1, y2);
  }
  function layerOpacity(L, t) {
    if (!L) return null;
    var fr = L.frames, n = fr.length, pr = progressAt(Math.max(0, Math.min(1, L.ms > 0 ? t / L.ms : 1)), L.easing);
    var pts = fr.map(function (f, i) { return { o: f.opacity, at: typeof f.offset === "number" ? f.offset : (n > 1 ? i / (n - 1) : 0) }; })
      .filter(function (q) { return typeof q.o === "number"; });
    if (!pts.length) return 1;
    for (var k = 1; k < pts.length; k++) if (pr <= pts[k].at) { var w = (pr - pts[k - 1].at) / Math.max(1e-9, pts[k].at - pts[k - 1].at); return pts[k - 1].o + (pts[k].o - pts[k - 1].o) * w; }
    return pts[pts.length - 1].o;
  }
  function backTime(spec) {
    var lin = spec.layers.filter(function (L) { return L.who === "in"; })[0], lout = spec.layers.filter(function (L) { return L.who === "out"; })[0];
    if (!lin || lin.frames.every(function (f) { return f.opacity === undefined || f.opacity >= 1; })) return null;
    var end = Math.max(lin.ms, lout ? lout.ms : 0), gone = 0;
    for (var t = 0; t <= end; t += 5) {
      var vis = (lout ? layerOpacity(lout, t) : 1) * (1 - layerOpacity(lin, t));
      if (vis >= 0.25) gone = t + 5;
    }
    return Math.max(0, Math.round(gone - BACK_LEAD_MS));
  }
  // the share of a transition's time at which the deck's easing has covered share p of the way
  function easedTime(p) {
    var m = /cubic-bezier\(\s*([\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*([\d.]+)\s*,\s*(-?[\d.]+)\s*\)/.exec(easing);
    if (!m) return p;
    var x1 = +m[1], y1 = +m[2], x2 = +m[3], y2 = +m[4];
    var bez = function (u, a, b2) { return 3 * (1 - u) * (1 - u) * u * a + 3 * (1 - u) * u * u * b2 + u * u * u; };
    var lo = 0, hi = 1;
    for (var i = 0; i < 30; i++) { var mid = (lo + hi) / 2; if (bez(mid, y1, y2) < p) lo = mid; else hi = mid; }
    return bez((lo + hi) / 2, x1, x2);
  }
  // start the cut's layers; `held` → paused at 0 for a frame-exact seek (the harness)
  // `will-change` only for the length of a cut (2026-12). A stage that keeps it after a push or a
  // push-depth keeps the raster it had mid-cut: the arrived slide sat 0.04–1.2 MAE off its static
  // pixels (single pixels up to 96/255) until something repainted it whole; dropping the hint on
  // arrival brings it back to 0.000 (measured; resetting the committed transform alone did not).
  function layerHint(on) { stages.forEach(function (s) { s.style.willChange = on ? "transform, opacity" : "auto"; }); if (leak) leak.style.willChange = on ? "opacity" : "auto"; }
  function startLayers(spec, outStage, inStage, held) {
    layerHint(true);
    inStage.style.zIndex = 2; outStage.style.zIndex = 1;
    inStage.style.visibility = "visible";
    if (!spec.layers.length) { inStage.style.opacity = 1; inStage.style.transform = "none"; return []; }
    return spec.layers.map(function (L) {
      var el = L.who === "in" ? inStage : L.who === "out" ? outStage : leak;
      if (!el) return null;
      if (!el.animate || L.ms <= 0) { Object.assign(el.style, L.frames[L.frames.length - 1]); return null; }
      var a = el.animate(L.frames, { duration: L.ms, easing: L.easing || easing, fill: "forwards" });
      if (held) a.pause();
      return a;
    }).filter(Boolean);
  }
  // the build's start, once the incoming slide has said how long it needs before it can be read
  function playTime(spec, entered) {
    if (!spec.meetAt || !entered || typeof entered.ink_ms !== "number") return spec.playAt;
    return Math.max(0, Math.min(spec.playAt, spec.meetAt - entered.ink_ms));
  }
  function finishLayers(anims) {
    return Promise.all(anims.map(function (a) {
      return a.finished.catch(function () {}).then(function () { try { a.commitStyles(); a.cancel(); } catch (e) {} });
    }));
  }
  function hide(stage) {
    stage.style.opacity = 0; stage.style.visibility = "hidden"; stage.style.transform = "none"; stage.style.filter = "none"; stage.style.zIndex = 0;
  }

  // ── navigation ────────────────────────────────────────────────────────────
  function arrived(idle, n) {
    hide(stages[active]);
    layerHint(false);          // the arrived stage is rastered again, whole, at rest
    active = idle; current = n;
    setCounter();
    busy = false;
    preload(current + 1);
    try { window.focus(); } catch (e) {}
  }
  // The carry cut plays between the planned pair only, forward or back, on a move to the
  // neighbour (the arrow keys) — and only when both slides say they can: the one being left that
  // it keeps something on stage, the one arriving that it has something to move. → a promise of
  // "fwd" | "back" | null (null: the deck's own cut).
  var carrySnap = null;
  function carryCut(n, neighbour) {
    carrySnap = null;
    if (!neighbour || staticMode || reducedMotion || navigator.webdriver) return Promise.resolve(null);
    var dirn = (n === current + 1 && perSlide[slides[n]] === "carry") ? "fwd" : (n === current - 1 && perSlide[slides[current]] === "carry") ? "back" : null;
    var idle = 1 - active;
    if (!dirn || !state[active].ready || state[active].isStatic) return Promise.resolve(null);
    // (a slide the cut has just loaded is still building: it answers when it has; one that was waiting answers at once)
    var a = ack(active, "carry", 150), b = ack(idle, "carry", state[idle].ready ? 150 : 800);
    post(frames[active], { type: "carry?", "with": slides[n] });
    post(frames[idle], { type: "carry?", "with": slides[current], arriving: true });   // (arriving: shown settled, its traveller at rest — never "left mid-travel")
    return Promise.all([a, b]).then(function (r) {
      var ok = r[0] && r[1] && r[0].n > 0 && r[1].n > 0;
      carrySnap = ok && r[0].snap ? r[0].snap : null;      // (A9) the slide being left's layout of a resized element, for the slide arriving
      return ok ? dirn : null;
    });
  }
  function go(n, dir, neighbour) {
    n = Math.max(0, Math.min(slides.length - 1, n));
    if (busy || n === current) return;
    busy = true;
    var dirSign = dir || (n > current ? 1 : -1);
    var idle = 1 - active;
    var ready = (state[idle].file === slides[n] && state[idle].loaded) ? Promise.resolve() : load(idle, n);
    ready.then(function () { return carryCut(n, neighbour); }).then(function (carry) {
      var inF = frames[idle], tf = carry ? { type: "carry", ms: DEFAULT_MS.carry } : transitionFor(slides[n]), spec = cutSpec(tf.type, tf.ms, dirSign, tf.dir);
      var pressed = Date.now();
      var playAfter = function (at) {      // `play`, that many ms after the key press
        var wait = at - (Date.now() - pressed);
        if (wait > 0) setTimeout(function () { post(inF, { type: "play" }); }, wait); else post(inF, { type: "play" });
      };
      if (carry) post(frames[active], { type: "leave", to: slides[n], ms: spec.ms });
      // Forward: the slide constructs itself as it arrives. `enter` goes out with the key press: it
      // tells the incoming slide where the viewer is coming from, so whatever is the same in the
      // same place as on the slide being left is on stage from the first frame, and a covering cut
      // brings its title tier in with it. `play` follows at spec.playAt. Backward: shown finished —
      // whole with the stage on a cut that never shows the two slides through each other, and
      // otherwise with its built content fading in as the slide being left goes (spec.backAt).
      if (dirSign > 0) {
        // the slide answers `entered` within a frame; a slide that never answers plays on the default schedule
        ack(idle, "entered", 150).then(function (entered) { playAfter(playTime(spec, entered)); });
        post(inF, { type: "enter", from: slides[current], cover: spec.cover, meet: spec.meetAt, carry: !!carry, snap: carry ? carrySnap : null });
      } else if (spec.backAt === null) post(inF, { type: "to-end" });
      else {
        ack(idle, "entered", 150).then(function () { playAfter(spec.backAt); });
        post(inF, { type: "enter", from: slides[current], back: true, carry: !!carry, snap: carry ? carrySnap : null });
      }
      return finishLayers(startLayers(spec, stages[active], stages[idle], false));
    }).then(function () { arrived(idle, n); });
  }
  // ── a cut, held still (motion_harness.py --cuts) ──────────────────────────
  // The same cutSpec the audience gets, driven by a clock the harness owns: hold(n) prepares the
  // cut from the current slide to slide n frozen at the key press, seek(ms) shows it that many
  // milliseconds later (stage layers through WAAPI currentTime, the incoming slide's build through
  // its own seek message), release() lands on slide n at rest. Both stages stay composited, so a
  // screenshot is the frame a viewer would see.
  var heldCut = null, waiters = [];
  function ack(idx, type, ms) {
    return new Promise(function (resolve) {
      var w = { idx: idx, type: type, resolve: resolve }; waiters.push(w);
      setTimeout(function () { var k = waiters.indexOf(w); if (k >= 0) { waiters.splice(k, 1); resolve(false); } }, ms || 1500);
    });
  }
  function settled() { return new Promise(function (r) { requestAnimationFrame(function () { requestAnimationFrame(function () { r(true); }); }); }); }
  window.__imprimaturViewer = {
    slides: slides,
    current: function () { return current; },
    // what a scripted run needs to know before the next key: where the deck is, and whether it is at rest
    state: function () { var st = state[active]; return { current: current, busy: busy, stepping: stepping && !staticMode, stage: st.stage, stages: st.stages, settled: st.settled, ready: st.ready }; },
    rest: function (n) {      // show slide n finished, no cut
      busy = true; heldCut = null;
      var idle = 1 - active;
      return load(idle, n).then(function () { var p = ack(idle, "ended", 4000); post(frames[idle], { type: "to-end" }); return p; }).then(function () {
        stages[idle].style.visibility = "visible"; stages[idle].style.opacity = 1; stages[idle].style.transform = "none"; stages[idle].style.zIndex = 2;
        arrived(idle, n); busy = false; return settled();
      });
    },
    // (the cut the arrow keys would play: a move to the neighbour is the carry cut where one is planned)
    hold: function (n) {
      if (heldCut || n === current) return Promise.resolve(null);
      busy = true;
      var idle = 1 - active, out = active, back = n < current, spec, carry;
      return load(idle, n).then(function () { return carryCut(n, Math.abs(n - current) === 1); }).then(function (c) {
        carry = c;
        var tf = carry ? { type: "carry", ms: DEFAULT_MS.carry } : transitionFor(slides[n]);
        spec = cutSpec(tf.type, tf.ms, back ? -1 : 1, tf.dir);
        if (carry) post(frames[out], { type: "leave", to: slides[n], ms: spec.ms, held: true });
        if (back && spec.backAt === null) { var e = ack(idle, "ended", 6000); post(frames[idle], { type: "to-end" }); return e.then(function () { return null; }); }
        var p = ack(idle, "entered", 6000);
        post(frames[idle], back ? { type: "enter", from: slides[current], back: true, carry: !!carry, snap: carry ? carrySnap : null }
                                : { type: "enter", from: slides[current], cover: spec.cover, meet: spec.meetAt, carry: !!carry, snap: carry ? carrySnap : null });
        return p;
      }).then(function (entered) {
        spec.playAt = back ? (spec.backAt === null ? 0 : spec.backAt) : playTime(spec, entered);
        heldCut = { n: n, idle: idle, out: out, spec: spec, whole: back && spec.backAt === null, anims: startLayers(spec, stages[out], stages[idle], true) };
        return settled();
      }).then(function () { return { from: slides[current], to: slides[n], type: spec.type, dir: spec.dir, ms: spec.ms, playAt: spec.playAt, cover: spec.cover, inStage: stages[idle].id, outStage: stages[out].id,
                                     back: back, carry: carry || null, dissolveMs: spec.type === "carry" ? CARRY_DISSOLVE_MS : 0 }; });
    },
    seek: function (ms) {
      if (!heldCut) return Promise.resolve(false);
      heldCut.anims.forEach(function (a) { a.currentTime = ms; });
      if (heldCut.spec.type === "carry") post(frames[heldCut.out], { type: "seek-leave", t: ms / 1000 });
      if (heldCut.whole) return settled();          // the slide came in finished with its stage: it has no clock of its own
      var p = ack(heldCut.idle, "seeked", 1500);
      post(frames[heldCut.idle], { type: "seek", t: Math.max(0, ms - heldCut.spec.playAt) / 1000 });
      return p.then(settled);
    },
    release: function () {
      if (!heldCut) return Promise.resolve(false);
      var h = heldCut; heldCut = null;
      h.anims.forEach(function (a) { try { a.finish(); a.commitStyles(); a.cancel(); } catch (e) {} });
      stages[h.idle].style.opacity = 1; stages[h.idle].style.transform = "none"; stages[h.idle].style.filter = "none";
      var p = ack(h.idle, "ended", 4000);
      post(frames[h.idle], { type: "to-end" });
      return p.then(function () { arrived(h.idle, h.n); return settled(); });
    }
  };
  function forward() {
    var st = state[active];
    // presenter steps: the slide plays its next step (or brings the one still building to rest);
    // it is left only from its last step at rest. The slide keeps the count, the viewer never guesses.
    if (stepping && !staticMode && !busy && st.stages > 1 && !(st.stage >= st.stages - 1 && st.settled)) { post(frames[active], { type: "next-step" }); return; }
    if (!staticMode && st.remaining > 0) { post(frames[active], { type: "next-step" }); st.remaining -= 1; return; }
    go(current + 1, 1, true);
  }
  function back() {
    var st = state[active];
    if (stepping && !staticMode && !busy && st.stages > 1 && st.stage > 0) { post(frames[active], { type: "prev-step" }); return; }
    go(current - 1, -1, true);
  }
  function toggleSteps() {
    if (busy) return;
    stepping = !stepping;
    try { localStorage.setItem(stepsKey, stepping ? "on" : "off"); } catch (e) {}
    if (stepsBtn) stepsBtn.textContent = stepping ? "Steps: on" : "Steps: off";
    // Reload both frames in the new mode (a slide is built for one or the other); the active one lands in its end state.
    state = [newState(), newState()];
    setCounter();
    load(active, current).then(function () { post(frames[active], { type: "to-end" }); });
    preload(current + 1);
  }

  function toggleMotion() {
    staticMode = !staticMode;
    try { localStorage.setItem("imprimatur.motion", staticMode ? "off" : "on"); } catch (e) {}
    if (motionBtn) motionBtn.textContent = staticMode ? "Motion: off" : "Motion: on";
    // Reload both frames in the new mode; the active one lands in its end state.
    state = [newState(), newState()];
    load(active, current).then(function () { post(frames[active], { type: "to-end" }); });
    preload(current + 1);
  }
  function fullscreen() {
    var el = document.documentElement;
    if (document.fullscreenElement) { document.exitFullscreen && document.exitFullscreen(); }
    else if (el.requestFullscreen) { el.requestFullscreen(); }
  }

  function onKey(key, shift) {
    if (/^[0-9]$/.test(key)) { digits = (digits + key).slice(-3); return; }
    if (key === "Enter" && digits) { var n = parseInt(digits, 10) - 1; digits = ""; go(n); return; }
    digits = "";
    switch (key) {
      case "ArrowRight": case "ArrowDown": case "PageDown": case " ": case "Spacebar":
        if (shift) back(); else forward(); break;
      case "ArrowLeft": case "ArrowUp": case "PageUp": case "Backspace": back(); break;
      case "Home": go(0, -1); break;
      case "End": go(slides.length - 1, 1); break;
      case "f": case "F": fullscreen(); break;
      case "s": case "S": toggleMotion(); break;
      case "t": case "T": toggleSteps(); break;
      case "n": case "N": if (presenter) presenter.open(); break;
      case "r": case "R": post(frames[active], { type: "restart" }); state[active].remaining = state[active].steps; break;
      case "Escape": case "c": case "C": toHost({ type: "host-key", key: key, n: current }); break;
    }
  }

  document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var handled = ["ArrowRight", "ArrowDown", "PageDown", " ", "Spacebar", "ArrowLeft", "ArrowUp", "PageUp",
                   "Backspace", "Home", "End", "Enter", "f", "F", "s", "S", "r", "R", "t", "T", "n", "N"];
    if (host && (e.key === "c" || e.key === "C" || e.key === "Escape")) e.preventDefault();
    if (handled.indexOf(e.key) >= 0 || /^[0-9]$/.test(e.key)) e.preventDefault();
    onKey(e.key, e.shiftKey);
  });

  window.addEventListener("message", function (e) {
    var m = e.data;
    if (!m || m.ns !== NS) return;
    var idx = frames.indexOf(frames.filter(function (f) { return f.contentWindow === e.source; })[0]);
    if (idx < 0) return;
    var st = state[idx];
    switch (m.type) {
      case "ready":
        st.ready = true; st.isStatic = !!m["static"]; st.steps = m.steps || 0; st.remaining = m.steps || 0; st.totalMs = m.total_ms || 0;
        st.stages = m.stages || 0; st.stage = 0; st.settled = false;
        if (idx === active) { setCounter(); post(frames[idx], { type: "play" }); }   // a slide that became ready after we arrived
        break;
      case "step":
        if (typeof m.stage === "number") { st.stage = m.stage; st.stages = m.of || st.stages; st.settled = !!m.settled; if (idx === active) setCounter(); }
        else st.remaining = typeof m.remaining === "number" ? m.remaining : st.remaining;      // a slide built by engine ≤ 1.8.0
        break;
      case "complete": st.complete = true; break;
      case "entered": case "seeked": case "ended": case "carry":
        for (var k = waiters.length - 1; k >= 0; k--) if (waiters[k].idx === idx && waiters[k].type === m.type) { var w = waiters.splice(k, 1)[0]; w.resolve(m); }
        break;
      case "key": if (idx === active) onKey(m.key, !!m.shiftKey); break;
    }
  });

  // ── one frame at a time: the video contract (H11, 2026-12) ─────────────────────────────
  // window.__imprimatur.frame(t) → a promise, resolved once the frame is on screen (the slide's
  // fonts and charts in, two frames painted in the slide and two here). A cut held with
  // __imprimaturViewer.hold(n): t is seconds after the key press — the stage layers at t (WAAPI),
  // the arriving slide's build at t − playAt (as `seek`), the carried element's own clock at t.
  // No cut held: t on the timeline of the slide on stage, any step (motion.js frameAt). → what
  // the slide answered ({time, duration, end0, t0, stages, landings}; null: a slide without the
  // runtime or a static one), with `cut` when a cut is held. Nothing here runs unless asked: the
  // export (skills/html-export/scripts/export_video.py) is its one caller.
  var framedWaiters = [];
  window.addEventListener("message", function (e) {
    var m = e.data;
    if (!m || m.ns !== NS || m.type !== "framed") return;
    for (var k = framedWaiters.length - 1; k >= 0; k--) if (frames[framedWaiters[k].idx].contentWindow === e.source) { var w = framedWaiters.splice(k, 1)[0]; w.resolve(m); }
  });
  function framed(idx, msg) {
    return new Promise(function (resolve) {
      var w = { idx: idx, resolve: resolve }; framedWaiters.push(w);
      setTimeout(function () { var k = framedWaiters.indexOf(w); if (k >= 0) { framedWaiters.splice(k, 1); resolve(null); } }, 4000);
      post(frames[idx], msg);
    });
  }
  function videoFrame(t) {
    t = Math.max(0, +t || 0);
    var h = heldCut;
    if (!h) return framed(active, { type: "frame", t: t }).then(function (f) { return settled().then(function () { return f; }); });
    h.anims.forEach(function (a) { a.currentTime = t * 1000; });
    if (h.spec.type === "carry") post(frames[h.out], { type: "seek-leave", t: t });
    var cut = { type: h.spec.type, dir: h.spec.dir, ms: h.spec.ms, playAt: h.spec.playAt, from: current, to: h.n };
    if (h.whole) return settled().then(function () { return { cut: cut }; });
    return framed(h.idle, { type: "frame", t: Math.max(0, t * 1000 - h.spec.playAt) / 1000, rel: true })
      .then(function (f) { return settled().then(function () { return Object.assign({}, f || {}, { cut: cut }); }); });
  }
  window.__imprimatur = window.__imprimatur || {};
  window.__imprimatur.frame = videoFrame;

  // ── buttons ───────────────────────────────────────────────────────────────
  window.deckNext = forward; window.deckPrev = back; window.deckGo = go;
  if (motionBtn) {
    motionBtn.textContent = staticMode ? "Motion: off" : "Motion: on";
    motionBtn.addEventListener("click", toggleMotion);
  }
  if (stepsBtn) {
    stepsBtn.textContent = stepping ? "Steps: on" : "Steps: off";
    stepsBtn.addEventListener("click", toggleSteps);
  }

  // ── the presenter view (N): defined by scripts/presenter.js, inlined in index.html by
  //    assemble_deck.py; an index.html assembled before it has none and N does nothing ──
  presenter = typeof window.__imprimaturPresenter === "function" ? window.__imprimaturPresenter({
    slides: slides,
    state: function () { var st = state[active]; return { current: current, stage: st.stage, stages: st.stages, stepping: stepping && !staticMode }; },
    key: function (key, shift) { onKey(key, shift); }
  }) : null;

  // ── boot ──────────────────────────────────────────────────────────────────
  hide(stages[1]);
  stages[0].style.visibility = "visible"; stages[0].style.opacity = 1; stages[0].style.zIndex = 2;
  setCounter();
  load(0, current).then(function () { post(frames[0], { type: "play" }); preload(current + 1); });
})();
