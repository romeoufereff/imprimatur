/* imprimatur deck-motion — slide runtime (copied into <deck>/motion/ by choreograph.py).
 *
 * Loaded synchronously from the slide's <head> next to an inline JSON spec
 * (<script id="imprimatur-motion-spec" type="application/json">). It plays the slide's
 * entrance choreography as ONE paused GSAP timeline, hyperframes-contract style:
 * registered at window.__timelines[file], seek-safe fromTo tweens, transforms and
 * opacity only, nothing time- or random-dependent.
 *
 * STATIC MODE — the guarantee every exporter relies on. When any of these hold the script
 * returns before touching the DOM: navigator.webdriver (Playwright: PDF, PPTX IR, QA),
 * ?static=1 in the URL, window.__IMPRIMATUR_STATIC, prefers-reduced-motion. The slide is
 * then byte-for-byte what the designer wrote. QA still gets `__imprimaturMotion.build({force:true})`
 * to prove the END state equals the static state (check_motion.py).
 *
 * END STATE = ORIGINAL DOM, by construction: every animated element's inline `style`
 * attribute is recorded before the first tween and restored when the timeline completes
 * or is sent to its end; count-ups write the original string back verbatim.
 *
 * EVERY FRAME IS A FUNCTION OF THE TIMELINE'S TIME, nothing else. Whatever the slide shows at
 * second t — a counter's digits, an arrow's marker — is written by a tween's own property setter,
 * never by an onUpdate / call() callback: a seek suppresses callbacks (the harness, a filmstrip,
 * `?t=`), and a frame that depends on which callbacks happened to fire is not the frame the
 * audience sees. Forward play, a seek and a reverse all land on the same picture.
 *
 * PRESENTER STEPS (`?steps=1`, set by the viewer's toggle; never on by itself). The spec's
 * `steps` group the beats — and the members of a group beat — into 2–4 ideas. With stepping on,
 * the same tweens are re-timed so that each step plays as one piece and the slide comes to rest
 * between two steps with nothing in flight; the timeline waits there (addPause) for `next-step`.
 * `prev-step` returns to the previous settled step at once. Without `?steps=1` none of this
 * runs: the timeline is the auto one, tween for tween. `?step=k` freezes the slide at settled
 * step k (1-based; `&t=0.3` = 0.3 s into that step's build) — the frame a harness can ask for.
 *
 * Messages (parent viewer ↔ this slide), {ns:"imprimatur-motion", type, ...}:
 *   out: ready{total_ms, steps, stages, static} · key{key, shiftKey} · step{stage, of, settled, remaining} ·
 *        complete · entered{first_ms, landed, swapped, ink_ms, moved, back} · seeked · ended · carry{n, snap} · left{kept}
 *   in : enter{from, cover, meet, back, carry, snap} · play · seek{t} · next-step · prev-step · to-end · restart ·
 *        set-static{value} · carry?{with} · leave{to, ms, held} · seek-leave{t}
 * `enter` is how a slide arrives through a cut (see enter() below): what is the same in the same
 * place as on the slide being left is on stage from the first frame. `enter{back}` shows the slide
 * settled (going back): its built content fades in as one piece, nothing is built again. `seek`
 * freezes the arrival t seconds after `play` would have started it (the harness's view of a cut).
 * `carry?` / `leave` / `enter{carry}` are the carry cut: an element that travels from its place on
 * one slide to its place on the next (see "an element that travels across the cut" below).
 * Standalone (no parent): autoplay on load. `?t=1.25` builds the timeline and freezes it at that
 * second (no autoplay): the frozen frame any screenshot, filmstrip or critic can rely on.
 */
(function () {
  "use strict";
  var NS = "imprimatur-motion";
  var specEl = document.getElementById("imprimatur-motion-spec");
  var selfEl = document.getElementById("imprimatur-motion");
  if (!specEl) return;
  var spec;
  try { spec = JSON.parse(specEl.textContent || "{}"); } catch (e) { return; }
  if (!spec || !Array.isArray(spec.beats)) return;

  var reduced = false;
  try { reduced = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (e) {}
  var isStatic = !!(navigator.webdriver || /[?&]static=1(?:&|$)/.test(location.search) ||
                    window.__IMPRIMATUR_STATIC || reduced);
  var embedded = window.parent && window.parent !== window;

  // ── charts ECharts draws: drawn whole, at once ─────────────────────────────
  // This script runs in the <head>, before the slide's own chart config. ECharts would otherwise
  // play its own ~1 s entrance on a clock of its own — a second animation inside the chart, which
  // no seek can reach. Every option the slide sets is given `animation: false` instead: the chart
  // is drawn in its final state at once (measured: the same SVG, byte for byte, as the end of its
  // entrance), and the timeline below builds it — a chart choreograph.py read is planned by its
  // parts, any other arrives as one block. (charts_still.py does the same for the static tools.)
  function stillCharts() {
    var still = function (init) { return function () {
      var c = init.apply(this, arguments);
      if (c && typeof c.setOption === "function" && !c.__imprimaturStill) {
        var set = c.setOption;
        c.setOption = function (opt) { var a = [].slice.call(arguments);
          if (opt && typeof opt === "object") a[0] = Object.assign({}, opt, { animation: false });
          return set.apply(this, a); };
        try { Object.defineProperty(c, "__imprimaturStill", { value: true }); } catch (e) {}
      }
      return c; }; };
    var hook = function (ns) {
      if (!ns || typeof ns !== "object" || ns.__imprimaturHooked) return;
      try { Object.defineProperty(ns, "__imprimaturHooked", { value: true }); } catch (e) { return; }
      var init = ns.init, wrapped = typeof init === "function" ? still(init) : init;
      try { Object.defineProperty(ns, "init", { configurable: true, enumerable: true,
        get: function () { return wrapped; }, set: function (f) { init = f; wrapped = typeof f === "function" ? still(f) : f; } }); } catch (e) {}
    };
    var ns = window.echarts;
    if (ns) { hook(ns); return; }
    try { Object.defineProperty(window, "echarts", { configurable: true, enumerable: true,
      get: function () { return ns; }, set: function (v) { ns = v; hook(v); } }); } catch (e) {}
  }
  if (!isStatic) stillCharts();
  var seekT = null;   // ?t=<seconds>: build, then hold the timeline at that moment
  try { var mt = /[?&]t=(\d+(?:\.\d+)?)(?:&|$)/.exec(location.search); if (mt) seekT = parseFloat(mt[1]); } catch (e) {}
  // presenter steps: ?steps=1 (the viewer's toggle) · ?step=k (a settled step, frozen — implies stepping)
  var stepsOn = false, stepK = null;
  try {
    stepsOn = /[?&]steps=1(?:&|$)/.test(location.search) || !!window.__IMPRIMATUR_STEPS;
    var mk0 = /[?&]step=(\d+)(?:&|$)/.exec(location.search); if (mk0) { stepK = parseInt(mk0[1], 10); stepsOn = true; }
    // (the single-file export's srcdoc has no query: the presenter view's frozen step comes as a global)
    if (stepK === null && window.__IMPRIMATUR_STEP > 0) { stepK = parseInt(window.__IMPRIMATUR_STEP, 10); stepsOn = true; }
  } catch (e) {}
  var gsapUrl = (selfEl && selfEl.getAttribute("data-gsap")) || spec.gsapUrl ||
                "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js";

  var api = {
    spec: spec, static: isStatic, built: false, tl: null, steps: 0, stepsDone: 0,
    build: build, play: play, toEnd: toEnd, restart: restart, nextStep: nextStep, prevStep: prevStep,
    stepsRemaining: function () { return Math.max(0, api.steps - api.stepsDone); },
    stepping: stepsOn, stages: null, stage: 0, settled: false, units: null,
    seek: function (t) { if (api.tl) { stopIdle(); api.tl.pause(); api.tl.time(Math.max(0, Math.min(+t || 0, api.tl.duration())), true); } },
    seekT: seekT, info: null,
  };
  window.__imprimaturMotion = api;
  window.__timelines = window.__timelines || {};

  function post(msg) {
    if (!embedded) return;
    try { window.parent.postMessage(Object.assign({ ns: NS }, msg), "*"); } catch (e) {}
  }

  // ── veil: nothing paints before the from-states are applied ──────────────
  var veil = null;
  if (!isStatic) {
    veil = document.createElement("style");
    veil.id = "imprimatur-motion-veil";
    veil.textContent = "#slide{visibility:hidden !important}";
    (document.head || document.documentElement).appendChild(veil);
  }
  function unveil() { if (veil && veil.parentNode) veil.parentNode.removeChild(veil); veil = null; }

  // ── GSAP ─────────────────────────────────────────────────────────────────
  function loadGsap() {
    return new Promise(function (resolve, reject) {
      if (window.gsap) return resolve(window.gsap);
      var s = document.createElement("script");
      s.src = gsapUrl; s.async = true;
      s.onload = function () { window.gsap ? resolve(window.gsap) : reject(new Error("gsap missing after load")); };
      s.onerror = function () { reject(new Error("gsap failed to load: " + gsapUrl)); };
      (document.head || document.documentElement).appendChild(s);
    });
  }
  function loadMotionPath() {
    return new Promise(function (resolve) {
      if (window.MotionPathPlugin) { try { window.gsap.registerPlugin(window.MotionPathPlugin); } catch (e) {} return resolve(true); }
      var sc = document.createElement("script");
      sc.src = gsapUrl.replace(/gsap(\.min)?\.js(\?.*)?$/, "MotionPathPlugin$1.js"); sc.async = true;
      sc.onload = function () { try { window.gsap.registerPlugin(window.MotionPathPlugin); resolve(true); } catch (e) { resolve(false); } };
      sc.onerror = function () { resolve(false); };
      (document.head || document.documentElement).appendChild(sc);
    });
  }
  function domReady() {
    return new Promise(function (resolve) {
      if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", resolve, { once: true });
      else resolve();
    });
  }
  function stylesReady() {
    // Tailwind Play CDN injects its stylesheet after parse; measuring before that is wrong.
    var start = Date.now();
    return new Promise(function (resolve) {
      (function poll() {
        var ok = [].slice.call(document.querySelectorAll("style")).some(function (s) {
          return (s.textContent || "").indexOf("--tw-") >= 0 || (s.textContent || "").indexOf("tailwind") >= 0;
        }) || !document.querySelector('script[src*="tailwindcss"]');
        if (ok || Date.now() - start > 2500) return resolve();
        setTimeout(poll, 30);
      })();
    }).then(function () { return (document.fonts && document.fonts.ready) || Promise.resolve(); })
      .then(function () { return new Promise(function (r) { requestAnimationFrame(function () { r(); }); }); });
  }

  // ── selectors & restore ───────────────────────────────────────────────────
  // A selector is a CSS string, or a compact path: child indexes from #slide ([1,3,2] →
  // "#slide > :nth-child(1) > :nth-child(3) > :nth-child(2)"). A group is an array of either.
  function isPath(p) { return Array.isArray(p) && p.length > 0 && p.every(function (x) { return typeof x === "number"; }); }
  function toSel(p) {
    if (isPath(p)) return "#slide" + p.map(function (i) { return " > :nth-child(" + i + ")"; }).join("");
    return String(p);
  }
  function resolve(sel) {
    if (sel && sel.nodeType === 1) return [sel];
    var list = (Array.isArray(sel) && !isPath(sel)) ? sel : [sel];
    var out = [];
    list.forEach(function (s) {
      if (s && s.nodeType === 1) { out.push(s); return; }
      try { var el = document.querySelector(toSel(s)); if (el) out.push(el); } catch (e) {}
    });
    return out;
  }
  // Every selector in the spec is resolved BEFORE any beat is built. Positional paths are only
  // valid against the untouched DOM: a travelling token inserted into an SVG during the build
  // would shift the :nth-child index of every sibling after it, and a later beat (or the scene's
  // emphasis, or a travel's own onVisit) would land on the wrong node (found by a director,
  // 2026-10-04). Resolved elements are kept on the beat; `resolve()` passes them through.
  function preResolve(spec) {
    var fix = function (b) {   // the spec itself stays untouched (QA re-reads its selectors); refs ride alongside
      if (!b) return;
      if (b.sel !== undefined) b._els = resolve(b.sel);
      if (b.along) b._along = resolve(b.along)[0] || null;
      if (Array.isArray(b.waypoints)) b._wps = b.waypoints.map(function (w) { return resolve(w)[0] || null; });
      if (Array.isArray(b.onVisit)) b._visits = b.onVisit.map(function (v) { return v ? resolve(v) : null; });
      if (Array.isArray(b.events)) b._events = b.events.map(function (ev) { return ev && ev.sel ? resolve(ev.sel) : []; });   // (H2: a trace's event annotations)
      if (b.token) {         // a travel that moves an element of the slide: where it and its stops rest, measured before any from-state exists
        b._tok = resolve(b.token)[0] || null;
        var sl0 = document.getElementById("slide"), sr0 = sl0 ? sl0.getBoundingClientRect() : null, k0 = slideScale();
        var box0 = function (el) { if (!el || !sr0) return null; var r = el.getBoundingClientRect(); return { x: (r.left - sr0.left) / k0, y: (r.top - sr0.top) / k0, w: r.width / k0, h: r.height / k0 }; };
        b._tokBox = box0(b._tok);
        b._tokRest = b._tokBox ? { x: b._tokBox.x + b._tokBox.w / 2, y: b._tokBox.y + b._tokBox.h / 2 } : null;
        b._wpBoxes = (b._wps || []).map(box0);
        b._startBox = b.start ? box0(resolve(b.start)[0]) : null;
        b._alongPts = b.along ? (Array.isArray(b.along) && !isPath(b.along) ? b.along : [b.along]).map(function (sx) { var pe = resolve(sx)[0]; return pe ? samplePath(pe, sr0, k0) : null; }).filter(Boolean) : null;
      }
    };
    (spec.beats || []).forEach(fix);
    (spec.idle || []).forEach(fix);
    // a scene's loop (`shuttle`): where each element and its target rest, before any from-state exists
    (spec.idle || []).forEach(function (b) {
      if (b.effect !== "shuttle") return;
      var sl1 = document.getElementById("slide"), sr1 = sl1 ? sl1.getBoundingClientRect() : null, k1 = slideScale();
      var box1 = function (el) { if (!el || !sr1) return null; var r = el.getBoundingClientRect(); return { x: (r.left - sr1.left) / k1, y: (r.top - sr1.top) / k1, w: r.width / k1, h: r.height / k1 }; };
      b._restBoxes = (b._els || []).map(box1);
      b._toBox = b.to ? box1(resolve(b.to)[0]) : null;
    });
    owned = [];
    (spec.beats || []).forEach(function (b) { (b._els || []).forEach(function (e) { owned.push(e); }); });
  }
  api.resolve = resolve; api.toSelector = toSel;
  api.checkCharts = function () { return checkCharts(); };

  // A chart ECharts drew is planned by its parts only if it is the chart the plan saw: the same
  // ECharts, the same elements in the same order, the same geometry (choreograph.py recorded
  // the fingerprint). Otherwise — a newer ECharts from a floating CDN range, a slide edited after
  // the plan — its parts' paths may name other nodes: the chart's beats are replaced by ONE
  // beat on the chart's container, the way the pack brings a chart block, and api.info.charts
  // says why (the motion harness reports it). Its pointer events are held until the entrance is
  // over, so a hover cannot make ECharts redraw a mark in the middle of a tween.
  function chartPrint(svg) {
    var tags = 2166136261, geo = 2166136261, n = 0, i, k;
    var mix = function (h, s) { for (var j = 0; j < s.length; j++) { h ^= s.charCodeAt(j); h = Math.imul(h, 16777619) >>> 0; } return h; };
    var keys = ["d", "transform", "x", "y", "width", "height", "cx", "cy", "r", "points", "x1", "y1", "x2", "y2"];
    var els = svg.querySelectorAll("*");
    for (i = 0; i < els.length; i++) {
      var e = els[i], t = e.tagName.toLowerCase(), g = t;
      for (k = 0; k < keys.length; k++) g += "|" + (e.getAttribute(keys[k]) || "");
      if (t === "text" || t === "tspan") g += "|" + e.textContent;
      tags = mix(tags, t + ";"); geo = mix(geo, g + ";"); n++;
    }
    return { v: (window.echarts && window.echarts.version) || "", n: n, tags: tags.toString(36), geo: geo.toString(36) };
  }
  var chartReport = null, chartHolds = [];
  function checkCharts() {      // (touches the spec, never the DOM: the harness calls it on a static load too)
    if (chartReport) return chartReport;
    chartReport = [];
    (spec.charts || []).forEach(function (c) {
      var host = resolve(c.host)[0], svg = resolve(c.sel)[0], now = svg ? chartPrint(svg) : null, want = c.print || {}, why = null;
      if (!host || !svg) why = "the chart's <svg> is not where the plan saw it";
      else if (now.v !== want.v) why = "ECharts " + (now.v || "?") + " drew it, the plan saw " + (want.v || "?");
      else if (now.n !== want.n || now.tags !== want.tags) why = "it has other elements than the plan saw (" + now.n + " for " + want.n + ")";
      else if (now.geo !== want.geo) why = "its geometry is not the one the plan saw";
      chartReport.push({ chart: c.chart, ok: !why, why: why });
      if (!why) { if (host) chartHolds.push(host); return; }
      var fb = c.fallback || {}, first = -1, ids = {};
      spec.beats.forEach(function (b, i) { if (/^chart-/.test(b.role || "") && (+b.chart || 0) === (+c.chart || 0)) { if (first < 0) first = i; ids[b.id] = true; } });
      if (first < 0 || !host) return;
      var block = { id: spec.beats[first].id, role: "chartBlock", sel: c.host, effect: fb.effect || "fade", at: spec.beats[first].at, dur: fb.dur || 0.5, fallback: true };
      spec.beats = spec.beats.filter(function (b, i) { return i === first || !ids[b.id]; }).map(function (b) { return b.id === block.id ? block : b; });
      // an emphasis on something inside the chart (a value label) would move inside a block that is fading: dropped
      spec.beats = spec.beats.filter(function (b) { return b === block || !(b.role === "emphasis" && resolve(b.sel).every(function (e) { return svg && svg.contains(e); })); });
      if (spec.emphasis && resolve(spec.emphasis.sel).every(function (e) { return svg && svg.contains(e); })) spec.emphasis = null;
    });
    return chartReport;
  }

  // END STATE = ORIGINAL DOM: snapshot every attribute (GSAP writes `style`, and on SVG
  // nodes `transform` + `data-svg-origin`) and the text of count-up targets; put them back.
  var originals = [];  // [{el, attrs:{name:value}, text, html}]
  function remember(el, withText, withHtml) {
    for (var i = 0; i < originals.length; i++) if (originals[i].el === el) {
      if (withText && originals[i].text == null) originals[i].text = el.textContent;
      if (withHtml && originals[i].html == null) originals[i].html = el.innerHTML;
      return;
    }
    var attrs = {};
    for (var a = 0; a < el.attributes.length; a++) attrs[el.attributes[a].name] = el.attributes[a].value;
    originals.push({ el: el, attrs: attrs, text: withText ? el.textContent : null, html: withHtml ? el.innerHTML : null });
  }
  var created = [];   // nodes the runtime added (travelling tokens, trail marks) — removed on restore
  // keepSplits: leave word-split markup in place. Un-splitting a title re-flows it by a few
  // pixels (kerning across word boundaries is lost inside atomic inline-blocks — measured as a
  // 2.3 MAE jump on the title band), so the entrance's completion keeps the spans and only the
  // moment the slide is LEFT (toEnd / export / QA) restores the markup, when nobody is looking.
  var idleEls = [];   // what the idle timeline drives: restored only when the slide is left
  function restoreAll(opts) {
    var keepSplits = !!(opts && opts.keepSplits), exceptIdle = !!(opts && opts.exceptIdle);
    created.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    created = [];
    originals.forEach(function (o) {
      if (keepSplits && o.html != null) return;
      if (exceptIdle && idleEls.indexOf(o.el) >= 0) return;
      restoreOne(o);
    });
  }
  function restoreOne(o) {
    var el = o.el, names = [];
    for (var a = 0; a < el.attributes.length; a++) names.push(el.attributes[a].name);
    names.forEach(function (n) { if (!(n in o.attrs)) el.removeAttribute(n); });
    Object.keys(o.attrs).forEach(function (n) { if (el.getAttribute(n) !== o.attrs[n]) el.setAttribute(n, o.attrs[n]); });
    if (o.html != null && el.innerHTML !== o.html) el.innerHTML = o.html;
    else if (o.text != null && el.textContent !== o.text) el.textContent = o.text;
  }
  // Word split for the kinetic text effects: every text node under the element is split into
  // inline-block word spans IN PLACE, so an accent <span class="text-…-blue"> keeps its colour and
  // its words simply become children of it. innerHTML is snapshotted before and restored after.
  // An element that is itself clip-text (an image-filled title) cannot be split at all: every
  // span would inherit the transparent fill with no background behind it. It moves as one block.
  function selfClipped(el) { var cs = getComputedStyle(el); return cs.webkitBackgroundClip === "text" || cs.backgroundClip === "text"; }
  function splitWords(el) {
    if (!(el.textContent || "").trim() || selfClipped(el)) return null;
    // A gradient-text element (background clipped to its own glyphs) cannot be split: child boxes
    // would inherit the transparent fill with no gradient behind them and render invisible. Such an
    // element moves as ONE word unit instead.
    var clipped = function (node) {
      for (var a = node.parentElement; a && a !== el; a = a.parentElement) {
        var cs = getComputedStyle(a);
        if ((cs.webkitBackgroundClip === "text" || cs.backgroundClip === "text") || /gradient-text/.test(a.className || "")) return a;
      }
      return null;
    };
    var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null), nodes = [], units = [];
    while (walker.nextNode()) {
      var tn = walker.currentNode;
      if (!tn.textContent.trim() || /^(script|style)$/i.test(tn.parentNode.tagName)) continue;
      var unit = clipped(tn);
      if (unit) { if (units.indexOf(unit) < 0) units.push(unit); continue; }
      nodes.push(tn);
    }
    if (!nodes.length && !units.length) return null;
    // Where every word sits in the static text, before the split (Range boxes: no DOM change).
    // A word span is shaped and measured as a run of its own: Blink rounds each run's advance, and
    // the error adds up along the line — 0.02 px a word, 0.14 px by the seventh word of a 64 px
    // Archivo title (2026-12, A15). The split title then never matched the static one (0.63 MAE on
    // the title band: NEVER LANDS, until the slide was left and the markup came back); with each
    // span put back on its own static x (`left`, which no tween touches) it is 0.00.
    var before = [];
    nodes.forEach(function (tn) {
      var re = /\S+/g, m; while ((m = re.exec(tn.textContent))) { var rg = document.createRange(); rg.setStart(tn, m.index); rg.setEnd(tn, m.index + m[0].length); before.push(rg.getBoundingClientRect()); }
    });
    // assistive tech reads the sentence, never the fragments (restored with the markup on leave)
    el.setAttribute("aria-label", (el.textContent || "").replace(/\s+/g, " ").trim());
    var spans = [], words = [];
    nodes.forEach(function (tn) {
      var parts = tn.textContent.split(/(\s+)/), frag = document.createDocumentFragment();
      parts.forEach(function (ptxt) {
        if (!ptxt) return;
        if (/^\s+$/.test(ptxt)) { frag.appendChild(document.createTextNode(ptxt)); return; }
        var sp = document.createElement("span"); sp.textContent = ptxt; sp.style.position = "relative"; sp.setAttribute("aria-hidden", "true");   // inline + relative: no reflow, movable through `top`
        spans.push(sp); words.push(sp); frag.appendChild(sp);
      });
      tn.parentNode.replaceChild(frag, tn);
    });
    if (words.length === before.length) {
      var kx = (el.offsetWidth ? el.getBoundingClientRect().width / el.offsetWidth : 1) || 1;
      var shift = words.map(function (sp, k) {
        var rg = document.createRange(); rg.selectNodeContents(sp); var a = rg.getBoundingClientRect(), b = before[k];
        return Math.abs(a.top - b.top) > 1 ? 0 : (b.left - a.left) / kx;     // (a word that wrapped elsewhere is left alone)
      });
      words.forEach(function (sp, k) { if (Math.abs(shift[k]) > 1e-3 && Math.abs(shift[k]) < 4) sp.style.left = shift[k].toFixed(4) + "px"; });
    }
    // units (gradient phrases) are left untouched and fade as one. Word spans are inline too, so a
    // split title lays out exactly like the static one — inline-block spans reflowed it by 2–5 MAE,
    // which is why 1.5.x had to keep the split until the slide was left; `top` moves an inline span.
    units.forEach(function (u) { u.setAttribute("data-motion-unit", ""); spans.push(u); });
    // keep document order so the cascade reads left to right
    spans.sort(function (a, b) { return (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) ? -1 : 1; });
    return spans.length ? spans : null;
  }
  // Split by rendered LINE: each text node's words are located with a Range (no DOM change), grouped
  // by line, and each line's exact characters are wrapped in ONE inline span. A span boundary only
  // ever falls where the line already broke, so shaping and kerning are untouched: the split title
  // is pixel-identical to the static one (word spans were not — Blink breaks shaping at element
  // boundaries, 0.7–1.6 MAE on wrapped titles). Units (gradient phrases) stay whole.
  function splitLines(el) {
    if (!(el.textContent || "").trim() || selfClipped(el)) return null;
    var clipped = function (node) {
      for (var a = node.parentElement; a && a !== el; a = a.parentElement) {
        var cs = getComputedStyle(a);
        if ((cs.webkitBackgroundClip === "text" || cs.backgroundClip === "text") || /gradient-text/.test(a.className || "")) return a;
      }
      return null;
    };
    var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null), nodes = [], units = [];
    while (walker.nextNode()) {
      var tn = walker.currentNode;
      if (!tn.textContent.trim() || /^(script|style)$/i.test(tn.parentNode.tagName)) continue;
      var unit = clipped(tn);
      if (unit) { if (units.indexOf(unit) < 0) units.push(unit); continue; }
      nodes.push(tn);
    }
    if (!nodes.length && !units.length) return null;
    el.setAttribute("aria-label", (el.textContent || "").replace(/\s+/g, " ").trim());
    var spans = [];
    nodes.forEach(function (tn) {
      var text = tn.textContent, re = /\S+/g, m, pieces = [], lastTop = null, start = 0;
      // find the first character of every word and the line it renders on
      while ((m = re.exec(text))) {
        var r = document.createRange(); r.setStart(tn, m.index); r.setEnd(tn, m.index + 1);
        var rect = r.getBoundingClientRect(), top = Math.round(rect.top / 4) * 4;
        if (lastTop !== null && top !== lastTop) { pieces.push(text.slice(start, m.index)); start = m.index; }
        lastTop = top;
      }
      pieces.push(text.slice(start));
      var frag = document.createDocumentFragment();
      pieces.forEach(function (ptxt) {
        if (!ptxt) return;
        var sp = document.createElement("span"); sp.textContent = ptxt; sp.style.position = "relative"; sp.setAttribute("aria-hidden", "true");
        spans.push(sp); frag.appendChild(sp);
      });
      tn.parentNode.replaceChild(frag, tn);
    });
    units.forEach(function (u) { u.setAttribute("data-motion-unit", ""); spans.push(u); });
    spans.sort(function (a, b) { return (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) ? -1 : 1; });
    return spans.length ? spans : null;
  }
  // Member order for a stagger: start (reading order), center-out, edges-in.
  function orderIndex(i, n, from) {
    if (from === "center") { var c = (n - 1) / 2; return Math.abs(i - c); }
    if (from === "edges") { var c2 = (n - 1) / 2; return c2 - Math.abs(i - c2); }
    if (from === "end") return n - 1 - i;
    return i;
  }

  // ── travel clamp ──────────────────────────────────────────────────────────
  // A moving text element never crosses another text element's box: a KPI number whipping 48 px
  // up through its own caption put two lines on top of each other at the moment the point landed
  // (18 TEXT OVERLAP findings on ten templates, 2026-12). Measured ONCE on the resting slide,
  // before any from-state exists: every text node's line boxes, the block that owns them (the
  // nearest non-inline ancestor — the harness's notion of a text block) and the moment that text
  // first shows (the start of the beat that owns it; text no beat touches is on stage from 0).
  // A mover's travel is then shortened until the path its box sweeps stays clear of every text
  // box already on stage when it sets off. A text box is the whole block (a title's row, not just
  // its glyphs: a card dropping through the empty end of the title row still reads as a card on
  // the title); a block that mixes its own text with child blocks counts by its lines. Text that
  // arrives later is no obstacle: a staggered list keeps its travel, because the item below is
  // not there yet.
  var textNodes = [];   // [{host, block, rects: [[l, t, r, b]…] (lines), boxes (what a mover must clear), from, owned}]
  var restBoxes = [];   // [{el, r}] every beat target's box on the resting slide
  var CLAMP_GAP = 2;    // px kept between a mover's path and a line it must not touch
  function textBlockOf(el, root) {
    for (var e = el; e && e !== root; e = e.parentElement) {
      var tag = e.tagName.toLowerCase();
      if (e.ownerSVGElement || tag === "svg") { if (tag === "text") return e; continue; }
      if (!/^(inline|inline-block|inline-flex|contents)$/.test(getComputedStyle(e).display)) return e;
    }
    return root;
  }
  function memberStart(b, i, n) {   // when the i-th of a beat's n members sets off (the same rule addBeat times it by)
    var order = Array.isArray(b.order) && b.order.length === n ? b.order : null;
    var at = Math.max(0, +b.at || 0), st = n > 1 ? Math.max(0, +b.stagger || 0) : 0;
    if (b.effect === "draw") return at + i * (st || Math.max(0.1, +b.dur || 0.4) * 0.25);
    return at + (order ? order[i] : orderIndex(i, n, b.from)) * st;
  }
  function measureText(spec) {
    textNodes = []; restBoxes = [];
    var root = document.getElementById("slide"); if (!root) return;
    var starts = [];
    (spec.beats || []).forEach(function (b) {
      var els = b._els || [];
      els.forEach(function (el, i) { starts.push({ el: el, t: memberStart(b, i, els.length) + stageClock(b, i) });
        var rb = el.getBoundingClientRect(); restBoxes.push({ el: el, r: [rb.left, rb.top, rb.right, rb.bottom] }); });
      (b._visits || []).forEach(function (v) { (v || []).forEach(function (el) { starts.push({ el: el, t: Math.max(0, +b.at || 0) + stageClock(b, 0) }); }); });
    });
    var seen = [], gone = [];
    var hidden = function (el) {   // display / opacity only: the veil holds `visibility: hidden` on everything while we measure
      for (var e = el; e && e !== root; e = e.parentElement) {
        var k = seen.indexOf(e); if (k >= 0) return gone[k];
        var cs = getComputedStyle(e), h = cs.display === "none" || parseFloat(cs.opacity) < 0.05;
        seen.push(e); gone.push(h); if (h) return true;
      }
      return false;
    };
    var tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), blocks = [], blockBox = [];
    while (tw.nextNode()) {
      var tn = tw.currentNode, host = tn.parentElement;
      if (!host || !tn.textContent.trim() || /^(script|style)$/i.test(host.tagName) || hidden(host)) continue;
      var rg = document.createRange(); rg.selectNodeContents(tn);
      var rects = [].slice.call(rg.getClientRects()).filter(function (r) { return r.width > 1 && r.height > 1; })
        .map(function (r) { return [r.left, r.top, r.right, r.bottom]; });
      if (!rects.length) continue;
      var from = 0, owned = false;
      starts.forEach(function (s) { if (s.el === host || s.el.contains(host)) { owned = true; if (s.t > from) from = s.t; } });
      var block = textBlockOf(host, root), boxes = rects;
      if (block !== root) {
        var k = blocks.indexOf(block);
        if (k < 0) { blocks.push(block); k = blocks.length - 1;
          var mixed = [].slice.call(block.children).some(function (c) { return !c.ownerSVGElement && !/^(inline|inline-block|inline-flex|contents|none)$/.test(getComputedStyle(c).display); });
          var br = block.getBoundingClientRect(); blockBox.push(mixed || br.width < 2 || br.height < 2 ? null : [[br.left, br.top, br.right, br.bottom]]); }
        if (blockBox[k]) boxes = blockBox[k];
      }
      textNodes.push({ host: host, block: block, rects: rects, boxes: boxes, from: from, owned: owned });
    }
  }
  // screen px per unit of an element's x / y (the slide is scaled to the window; an SVG node moves in user units)
  function unitPx(el) {
    if (el.ownerSVGElement) {
      var p = el.parentNode, m = p && p.getScreenCTM ? p.getScreenCTM() : null;
      if (m) return { x: Math.hypot(m.a, m.b) || 1, y: Math.hypot(m.c, m.d) || 1 };
    }
    var root = document.getElementById("slide"), k = root && root.offsetWidth ? root.getBoundingClientRect().width / root.offsetWidth : 1;
    return { x: k || 1, y: k || 1 };
  }
  // the share of the way from rest to rest + (vx, vy) at which box r first comes within CLAMP_GAP of box s (1 = never)
  function firstTouch(r, s, vx, vy) {
    var lo = 0, hi = 1;
    var axis = function (a0, a1, b0, b1, v) {
      b0 -= CLAMP_GAP; b1 += CLAMP_GAP;
      if (!v) { if (!(a0 < b1 && a1 > b0)) hi = -1; return; }
      var u0 = (b0 - a1) / v, u1 = (b1 - a0) / v;
      lo = Math.max(lo, Math.min(u0, u1)); hi = Math.min(hi, Math.max(u0, u1));
    };
    axis(r[0], r[2], s[0], s[2], vx); axis(r[1], r[3], s[1], s[3], vy);
    return lo < hi ? lo : 1;
  }
  // → {x, y}: the offset `el` may start from at time t0 (its own units), shortened so its lines cross nobody's
  function clampTravel(el, x, y, t0) {
    if ((!x && !y) || !textNodes.length) return { x: x, y: y };
    if (stageEls.length) for (var q = 0; q < stageEls.length; q++) if (stageEls[q].el === el || stageEls[q].el.contains(el)) { t0 += stageEls[q].v; break; }
    var mine = [], others = [];
    textNodes.forEach(function (tn) {
      if (el === tn.host || el.contains(tn.host)) mine.push(tn);
      else if (tn.block === el || tn.block.contains(el)) return;          // the sentence the mover is part of
      else if (!tn.owned || tn.from < t0 - 1e-6) others.push(tn);         // on stage before the mover sets off
    });
    if (!mine.length || !others.length) return { x: x, y: y };
    var k = unitPx(el), vx = x * k.x, vy = y * k.y, f = 1;
    // the mover: its own box as it rests (measured before any from-state moved it); its lines when it is not a beat target
    var box = null;
    for (var i = 0; i < restBoxes.length; i++) if (restBoxes[i].el === el) { box = [restBoxes[i].r]; break; }
    if (!box) { box = []; mine.forEach(function (m) { m.rects.forEach(function (r) { box.push(r); }); }); }
    var seen = [];
    others.forEach(function (o) {
      if (mine.some(function (m) { return m.block === o.block || m.block.contains(o.block) || o.block.contains(m.block); })) return;
      if (seen.indexOf(o.boxes) >= 0) return; seen.push(o.boxes);
      box.forEach(function (r) { o.boxes.forEach(function (s) {
        if (Math.min(r[2], s[2]) - Math.max(r[0], s[0]) > 0 && Math.min(r[3], s[3]) - Math.max(r[1], s[1]) > 0) return;   // they touch at rest: the layout's business, not the motion's
        var g = firstTouch(r, s, vx, vy); if (g < f) f = g;
      }); });
    });
    return f >= 1 ? { x: x, y: y } : { x: x * f, y: y * f };
  }
  // A probe of everything a counter could push around: the boxes of its siblings and of every text line outside it.
  function layoutProbe(el) {
    var out = [], add = function (r) { out.push(r.left, r.top, r.right, r.bottom); };
    if (el.parentElement) [].slice.call(el.parentElement.children).slice(0, 16).forEach(function (c) { if (c !== el) add(c.getBoundingClientRect()); });
    textNodes.forEach(function (tn) { if (el === tn.host || el.contains(tn.host) || !tn.host.isConnected) return; add(tn.host.getBoundingClientRect()); });
    return out;
  }
  function sameLayout(a, b) {
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (Math.abs(a[i] - b[i]) > 0.25) return false;
    return true;
  }

  // ── presenter steps ───────────────────────────────────────────────────────
  // The spec's `steps` are lists of atoms: "b4" (a whole beat) or "b3#2" / "b3#2-4" (members of a
  // group beat, 1-based). Step 1 plays on arrival; a beat no step names belongs to it. markStages
  // gives every member its step BEFORE anything is measured or built: with stepping on, what is
  // already on stage when an element sets off is everything from the steps before it, whatever
  // the auto clock says — so the travel clamp orders arrivals by (step, time), through a clock
  // offset of STAGE_CLOCK seconds per step that no real timeline reaches.
  var STAGE_CLOCK = 1000, STAGE_GAP = 0.02, HOLD_MAX = 0.3;
  var stageEls = [];    // [{el, v}] every member element and its clock offset (empty = the auto timeline)
  var nStages = 0;
  function stageClock(b, i) { return b._st ? (b._st[i] || 0) * STAGE_CLOCK : 0; }
  function markStages() {
    stageEls = []; nStages = 0; riderEls = [];
    spec.beats.forEach(function (b) { b._st = null; });
    var st = spec.steps;
    if (!stepsOn) return;
    nStages = 1;
    if (!Array.isArray(st) || st.length < 2 || !st.every(Array.isArray)) return;   // no steps (or an older engine's per-beat form): one stage
    var byId = {};
    spec.beats.forEach(function (b) { byId[b.id] = b; });
    st.forEach(function (atoms, g) { atoms.forEach(function (a) {
      var m = /^([^#]+)(?:#(\d+)(?:-(\d+))?)?$/.exec(String(a)), b = m && byId[m[1]];
      if (!b) return;
      var n = (b._els || []).length, want = (Array.isArray(b.sel) && !isPath(b.sel)) ? b.sel.length : 1;
      if (b.effect === "travel" && b.token) { n = want = tokenLegs(b); }      // (a token travel's members are its legs: `loop#2` is its second)
      if (!b._st) { b._st = []; for (var i = 0; i < n; i++) b._st.push(0); }
      var lo = m[2] ? +m[2] : 1, hi = m[3] ? +m[3] : (m[2] ? +m[2] : n);
      if (n !== want) { lo = 1; hi = n; }     // a member did not resolve: the indexes no longer line up, the beat stays whole
      for (var k = lo; k <= hi && k <= n; k++) b._st[k - 1] = Math.max(b._st[k - 1], g);
    }); });
    nStages = st.length;
    spec.beats.forEach(function (b) { (b._els || []).forEach(function (el, i) { stageEls.push({ el: el, v: stageClock(b, i) }); }); });
    // riders: ink that sits inside a block of a later step without being its descendant (an icon drawn over an
    // SVG box). Resolved now, against the untouched DOM; each gets a fade that starts with its host (addRiders).
    riderEls = (spec.riders || []).map(function (r) {
      var m = /^([^#]+)(?:#(\d+))?$/.exec(String(r[1])), b = m && byId[m[1]];
      return b ? { b: b, k: m[2] ? +m[2] - 1 : 0, els: resolve(r[0]) } : null;
    }).filter(Boolean);
  }
  // one per stop that is not `via`, one per `along` path, and the run home (the planner counts the same: token_legs)
  function tokenLegs(b) {
    var via = Array.isArray(b.via) ? b.via.map(Number) : [], wps = Array.isArray(b.waypoints) ? b.waypoints : [];
    var paths = b.along ? (Array.isArray(b.along) && !isPath(b.along) ? b.along.length : 1) : 0;
    return (paths || wps.filter(function (w, k) { return via.indexOf(k) < 0; }).length) + 1;
  }
  var riderEls = [];
  function addRiders(gsap, tl, cfg) {
    riderEls.forEach(function (r) {
      var n = (r.b._els || []).length, k = Math.min(r.k, Math.max(0, n - 1));
      r.els.forEach(function (el) {
        remember(el);
        var o = parseFloat(getComputedStyle(el).opacity); if (isNaN(o)) o = 1;
        var tw = gsap.fromTo(el, { opacity: 0 }, { opacity: o, duration: 0.3, ease: cfg.ease, immediateRender: true });
        tl.add(tw, memberStart(r.b, k, n));
        tw._member = k;
        (r.b._top = r.b._top || []).push(tw); (r.b._tw = r.b._tw || []).push(tw);
      });
    });
  }
  // After every beat is built exactly as the auto timeline builds it, the tweens are moved, not
  // rewritten: each member's tweens keep their own shape and their order, step g starts when step
  // g − 1 has come to rest, and inside a step an element keeps its auto offset from the one before
  // it unless that would leave the stage empty of movement (the gap other steps' elements used to
  // fill). The focal element keeps its hold of stillness. A pause sits between two steps, where
  // nothing is in flight.
  function r4(v) { return Math.round(v * 10000) / 10000; }
  // a later step whose every element a cut carried in has nothing left to show: its pause goes, so no key press is spent on it
  function dropLandedStages() {
    if (!api.stages) return;
    for (var g = api.stages.length - 1; g >= 1; g--) {
      var live = spec.beats.some(function (b) { return !b._landed && b._st && b._st.indexOf(g) >= 0; });
      if (live) continue;
      api.tl.removePause(api.stages[g].start); api.stages[g - 1].settle = api.stages[g].settle; api.stages.splice(g, 1);
      spec.beats.forEach(function (b) { if (b._st) b._st = b._st.map(function (x) { return x >= g ? x - 1 : x; }); });
    }
  }
  function firstTarget(child) {
    var c = child;
    if (c && !c.targets && c.getChildren) c = c.getChildren(true, true, false)[0];
    var tg = c && c.targets ? c.targets() : [];
    return tg[0] && tg[0].nodeType === 1 ? tg[0] : null;
  }
  function retimeStages(tl) {
    var units = [], seq = 0, focal = spec.emphasis ? JSON.stringify(spec.emphasis.sel) : null, via = spec.emphasis && spec.emphasis.via ? JSON.stringify(spec.emphasis.via) : null;
    spec.beats.forEach(function (b) {
      var els = b._els || [], mine = {}, loose = [], last = -1;
      (b._top || []).forEach(function (child) {
        var el = firstTarget(child), k = typeof child._member === "number" ? child._member : -1;
        if (el && k < 0) for (var i = 0; i < els.length && k < 0; i++) if (els[i] === el || els[i].contains(el)) k = i;
        if (k < 0) k = last;                               // a proxy (a counter's digits, an arrow's marker): with the member being built
        if (k < 0) { loose.push(child); return; }
        if (typeof child._member !== "number") last = k;
        (mine[k] = mine[k] || { id: b.id + (els.length > 1 || (b.effect === "travel" && b.token) ? "#" + (k + 1) : ""), g: b._st ? (b._st[k] || 0) : 0, tw: [], seq: seq++,
                               hold: b.role === "emphasis" || (focal !== null && JSON.stringify(b.sel) === focal) || (via !== null && JSON.stringify(b.sel) === via) }).tw.push(child);
      });
      var keys = Object.keys(mine);
      if (loose.length) { if (keys.length) loose.forEach(function (c) { mine[keys[0]].tw.unshift(c); });
                          else mine.x = { id: b.id, g: b._st ? Math.max.apply(null, b._st.concat([0])) : 0, tw: loose, seq: seq++, hold: b.role === "emphasis" }; }
      Object.keys(mine).forEach(function (k) { units.push(mine[k]); });
    });
    units.forEach(function (u) {
      u.start = Math.min.apply(null, u.tw.map(function (c) { return c.startTime(); }));
      u.end = Math.max.apply(null, u.tw.map(function (c) { return c.startTime() + c.totalDuration(); }));
    });
    var stages = [], settle = 0, map = {};
    for (var g = 0; g < nStages; g++) {
      var us = units.filter(function (u) { return u.g === g; }).sort(function (a, b2) { return (a.start - b2.start) || (a.seq - b2.seq); });
      var begin = g === 0 ? (us.length ? us[0].start : 0) : r4(settle + STAGE_GAP);
      var prevOld = null, prevNew = begin, cursor = begin;
      us.forEach(function (u) {
        var ns = prevOld === null ? begin : Math.min(prevNew + (u.start - prevOld), cursor + (u.hold ? HOLD_MAX : 0));
        var d = ns - u.start;
        if (Math.abs(d) > 1e-6) u.tw.forEach(function (c) { c.startTime(c.startTime() + d); });
        prevOld = u.start; prevNew = ns; cursor = Math.max(cursor, ns + (u.end - u.start));
        map[u.id] = [Math.round(ns * 1000) / 1000, Math.round((ns + (u.end - u.start)) * 1000) / 1000, g];
      });
      cursor = Math.ceil(cursor * 10000 - 1e-6) / 10000;
      stages.push({ start: g === 0 ? 0 : r4(settle + STAGE_GAP / 2), settle: cursor });
      settle = cursor;
    }
    api.units = map;
    return stages;
  }
  function postStep() {
    var n = api.stages ? api.stages.length : 1;
    // (an arrival still playing — a carried element travelling, a settled slide fading in: the step is not at rest until it is over; finishArrival says so again)
    post({ type: "step", stage: api.stage, of: n, settled: !!api.settled && !flying(), remaining: Math.max(0, n - 1 - api.stage) });
  }

  // ── effects (transforms + opacity + a text proxy; never layout) ──────────
  var NUM_RE = /-?\d[\d,]*(?:\.\d+)?/;
  // ── a count that lands (2026-12, H3) ──
  // A counter that eases smoothly through every value reads as a slot machine; one that lands takes
  // 15–23 uneven steps, each smaller than the one before, and its last three barely move (measured by
  // motionmaxxing on professional films). The steps are a fixed function of the target (no random, no
  // clock): step k shows at share s_k of the count's time and stands for share f_k of the value.
  var COUNT_S = [0.5, 0.9];        // how long the digits run, s (the choreographer's duration, clamped)
  var COUNT_POINT_S = 1.2;         // … up to this long when the count is the slide's point (`point: true`, 2026-12)
  function landingSteps(target) {
    var digits = String(Math.round(Math.abs(target))).length, n = Math.min(23, Math.max(15, 13 + 2 * digits)), out = [];
    for (var k = 0; k < n; k++) {
      // uneven: each step is nudged by a fixed irrational phase (≤ a third of a step), in time and in value
      var s = k ? (k + 0.3 * Math.sin(2.39996 * k)) / n : 0, g = k ? (k + 0.25 * Math.sin(1.7 * k + 0.5)) / n : 0;
      out.push({ s: s, f: 1 - Math.pow(1 - g, 3) });           // a cubic landing: the increments shrink toward the end
    }
    return out;
  }
  function landedShare(steps, v) {   // the share of the value shown at share v of the count's time (< 1)
    var f = 0;
    for (var k = 0; k < steps.length && steps[k].s <= v; k++) f = steps[k].f;
    return f;
  }
  // Does the element's font draw tabular figures? Ten ones and ten zeros measured with
  // `font-variant-numeric: tabular-nums` in a probe outside the slide: the same width when it does.
  // A font without them keeps its own figures (setting the feature would change nothing honest).
  function tabularFigures(el) {
    var cs = getComputedStyle(el), probe = document.createElement("span"), w = [];
    ["fontFamily", "fontSize", "fontWeight", "fontStyle", "fontStretch", "fontFeatureSettings", "fontVariationSettings", "letterSpacing"]
      .forEach(function (p) { probe.style[p] = cs[p]; });
    probe.style.position = "absolute"; probe.style.left = "-99999px"; probe.style.top = "0"; probe.style.whiteSpace = "nowrap";
    probe.style.fontVariantNumeric = "tabular-nums";
    (document.body || document.documentElement).appendChild(probe);
    ["1111111111", "0000000000"].forEach(function (s) { probe.textContent = s; w.push(probe.getBoundingClientRect().width); });
    probe.parentNode.removeChild(probe);
    return w[0] > 0 && Math.abs(w[0] - w[1]) < 0.01 * w[1];
  }
  // Travel for the i-th member of a beat: `dist` (px) and `dir` (up/down/left/right) are
  // per-beat; `parallax` gives members different depths so a group reads as layered, not stamped.
  function travel(beat, i, cfg) {
    var d = typeof beat.dist === "number" ? beat.dist : cfg.distancePx;
    if (beat.parallax) d = d * (1 + 0.45 * (i % 3));
    return along(beat, d);
  }
  // ONE AXIS PER SLIDE (2026-12). The choreographer gives every travelling beat of a slide the same
  // `dir`, and every gesture that travels honours it: `px` along the beat's direction, as the
  // offset an element starts from. up = from below (it rises) · down = from above · left / right =
  // from that side. Until then a spring and a whip always rose and a counted number always lifted,
  // whatever the rest of the slide did.
  function along(beat, px) {
    var dir = beat.dir || "up";
    return { x: dir === "left" ? -px : dir === "right" ? px : 0, y: dir === "up" ? px : dir === "down" ? -px : 0 };
  }
  // the kinetic titles move their words and lines through `top`: up (from below) or, on a slide that descends, down
  function topSign(beat) { return beat.dir === "down" ? -1 : 1; }
  // An element that carries a transform of its own keeps it as the base of every move.
  //  * SVG: a node with a `transform` attribute (an icon group translated into place). GSAP would
  //    otherwise REPLACE the translate with the tween value and park the node at the origin until
  //    the restore.
  //  * HTML: a label centred by `translate(-50%)`. GSAP reads such a transform back as "−50 % of
  //    the box, plus a remainder" and measures the box by offsetWidth, a ROUNDED number, while the
  //    browser resolves the percentage against the real, fractional width. Once any tween had
  //    touched the element it sat (offsetWidth − width) / 2 off its place — 0.13 to 0.25 px
  //    sideways on four labels of a roadmap template, the text re-antialiased for the whole build
  //    — until the restore snapped it back (2026-12: the "flicker at the end of a move" the
  //    harness reported as LANDS AT THE END). The element's own matrix is read once and GSAP's
  //    model is pinned to it in px, percentages off: what it writes is where the browser had it.
  function base(gsap, el) {
    if (el.ownerSVGElement) {
      if (!el.getAttribute("transform")) return { x: 0, y: 0 };
      return { x: +gsap.getProperty(el, "x") || 0, y: +gsap.getProperty(el, "y") || 0 };
    }
    var tf = getComputedStyle(el).transform;
    if (!tf || tf === "none" || typeof DOMMatrix === "undefined") return { x: 0, y: 0 };
    var own = new DOMMatrix(tf);
    gsap.set(el, { xPercent: 0, yPercent: 0, x: own.e, y: own.f });
    return { x: own.e, y: own.f };
  }
  // Defocus is hardware-accelerated but not free: its cost grows with radius × layer area, and
  // above ~10 px it is the usual cause of a dropped frame (Motion's performance tier list). The
  // dial scales it; this caps it whatever the dial says.
  var BLUR_MAX = 10;
  function blurPx(px, cfg) { return Math.min(BLUR_MAX, Math.round(px * cfg.blur)); }
  // Follow-through (1.6.0): a card's content settles a beat after its container — the secondary
  // layer that makes an arrival read as layered instead of stamped (children trail the parent by
  // 50–150 ms). Still fromTo tweens: the end state is the static DOM.
  var owned = [];   // every element any beat targets (filled by preResolve)
  // Is child c of the card `el` another beat's? The card itself is in `owned` (its own beat targets
  // it), and so may be what holds it (a column a scene fades): neither counts — until 2026-12 the
  // card matched itself (`o.contains(c)` with o = the card), every child was "owned elsewhere" and
  // no card's content had followed through since 1.6.0 (D1).
  function ownedElsewhere(c, el) {
    return owned.some(function (o) { return !(el && (o === el || o.contains(el))) && (o === c || c.contains(o) || o.contains(c)); });
  }
  function followThrough(gsap, tl, el, t, dur, cfg, beat) {
    if (el.ownerSVGElement) return;
    var ft = along(beat || {}, 8);     // the content settles along the slide's axis, like its container
    var kids = [].slice.call(el.children).filter(function (c) { return c.nodeType === 1 && !/^(script|style)$/i.test(c.tagName); });
    var ownText = function (c) { return [].slice.call(c.childNodes).some(function (n) { return n.nodeType === 3 && n.textContent.trim().length > 1; }); };
    var flat = [];   // a wrapper without text of its own (a flex column holding title + body) opens one level, so the title leads and its text follows
    kids.forEach(function (c) { if (!ownText(c) && c.children.length >= 2 && c.children.length <= 6) [].slice.call(c.children).forEach(function (g) { flat.push(g); }); else flat.push(c); });
    kids = flat;
    // a child another beat owns (a KPI counting inside the card, a bar, a connector) is that beat's:
    // two tweens on one opacity made the number appear, vanish and reappear (slide 16, 2026-10-10)
    kids = kids.filter(function (c) { var r = c.getBoundingClientRect(); return r.width > 1 && r.height > 1 && !ownedElsewhere(c, el); }).slice(0, 8);
    if (kids.length < 2) return;
    kids.forEach(function (c, k) {
      remember(c);
      var o = parseFloat(getComputedStyle(c).opacity); if (isNaN(o)) o = 1;
      var c0 = base(gsap, c);
      tl.fromTo(c, { opacity: 0, x: c0.x + ft.x, y: c0.y + ft.y }, { opacity: o, x: c0.x, y: c0.y, duration: 0.3, ease: cfg.ease, immediateRender: true }, t + dur * 0.45 + k * 0.04);
    });
  }
  // The emphasis gesture: out of rest and back to rest, both `to` tweens, so it starts from
  // whatever the entrance left (the resting state) and ends there. Position on text; a 3 % scale
  // only where the personality allows text to scale.
  function nudge(gsap, tl, el, t, dur, cfg, px) {
    var b0 = base(gsap, el), up = dur * 0.4, down = dur * 0.6;
    if (cfg.textScale) { tl.to(el, { scale: 1.03, transformOrigin: "50% 50%", duration: up, ease: cfg.ease }, t); tl.to(el, { scale: 1, duration: down, ease: cfg.move }, t + up); return; }
    tl.to(el, { y: b0.y - px, duration: up, ease: cfg.ease }, t);
    tl.to(el, { y: b0.y, duration: down, ease: cfg.move }, t + up);
  }
  // An SVG node whose own transform carries a scale, rotation or matrix cannot be moved through
  // GSAP's transform model: it re-serialises the transform and drops the native scale (slide 13's
  // icon, `translate(134 440) scale(2.6667)`, ended at `matrix(1,0,0,1,154,460)`, 44 MAE off its
  // place until the restore). Such a node arrives by opacity alone.
  function lockedTransform(el) {
    if (!el.ownerSVGElement) return false;
    // the PRISTINE attribute: an earlier beat's tween has already written `matrix(…)` onto any
    // element it touched (immediateRender), which is not a native transform
    var tf = null;
    for (var i = 0; i < originals.length; i++) if (originals[i].el === el) { tf = originals[i].attrs.transform || ""; break; }
    if (tf === null) tf = el.getAttribute("transform") || "";
    return /scale|rotate|matrix|skew/i.test(tf);
  }
  // ── charts ────────────────────────────────────────────────────────────────
  // The marks of a static SVG chart. What each shows at second t is written by a tween's own
  // setter (an accessor on a proxy object, the way the counter's digits are): a rect's geometry
  // and a dash pattern are not things a tween interpolates honestly, and a callback would not
  // fire under a seek. At v = 1 every attribute and style is back verbatim, so the end of the
  // tween is the static chart even before the restore.
  function proxyTween(tl, t, dur, ease, write) {
    var cur = 1, px = {};
    Object.defineProperty(px, "v", { get: function () { return cur; }, set: function (v) { cur = v; write(v); } });
    tl.fromTo(px, { v: 0 }, { v: 1, duration: dur, ease: ease, immediateRender: true }, t);
  }
  // A bar grows from the edge it stands on (`origin`: bottom, top, left or right; one for the beat
  // or one per member). Its geometry changes, nothing is transformed: an outlined bar keeps its
  // stroke width and its corners all the way up, and no label near it can be dragged along.
  // A bar ECharts drew is a rounded <path> (or a <rect>): it grows from the edge it stands on
  // (`origin`), its box read from the drawn element, its corner radii from the plan (`geo`). At v
  // the rectangle is built again at v of its length the way zrender builds a rounded rectangle —
  // corners kept, clamped as the bar gets short — and at v = 1 the original attributes come back
  // verbatim.
  function roundRectD(x, y, w, h, r) {
    if (w < 0) { x += w; w = -w; }
    if (h < 0) { y += h; h = -h; }
    var r1, r2, r3, r4;
    if (typeof r === "number") r1 = r2 = r3 = r4 = r;
    else if (Array.isArray(r)) {
      if (r.length === 1) r1 = r2 = r3 = r4 = r[0];
      else if (r.length === 2) { r1 = r3 = r[0]; r2 = r4 = r[1]; }
      else if (r.length === 3) { r1 = r[0]; r2 = r4 = r[1]; r3 = r[2]; }
      else { r1 = r[0]; r2 = r[1]; r3 = r[2]; r4 = r[3]; }
    } else r1 = r2 = r3 = r4 = 0;
    var t;
    if (r1 + r2 > w) { t = r1 + r2; r1 *= w / t; r2 *= w / t; }
    if (r3 + r4 > w) { t = r3 + r4; r3 *= w / t; r4 *= w / t; }
    if (r2 + r3 > h) { t = r2 + r3; r2 *= h / t; r3 *= h / t; }
    if (r1 + r4 > h) { t = r1 + r4; r1 *= h / t; r4 *= h / t; }
    var f = function (v) { return Math.round(v * 10000) / 10000; }, d = "M" + f(x + r1) + " " + f(y) + "L" + f(x + w - r2) + " " + f(y);
    if (r2) d += "A" + f(r2) + " " + f(r2) + " 0 0 1 " + f(x + w) + " " + f(y + r2);
    d += "L" + f(x + w) + " " + f(y + h - r3);
    if (r3) d += "A" + f(r3) + " " + f(r3) + " 0 0 1 " + f(x + w - r3) + " " + f(y + h);
    d += "L" + f(x + r4) + " " + f(y + h);
    if (r4) d += "A" + f(r4) + " " + f(r4) + " 0 0 1 " + f(x) + " " + f(y + h - r4);
    d += "L" + f(x) + " " + f(y + r1);
    if (r1) d += "A" + f(r1) + " " + f(r1) + " 0 0 1 " + f(x + r1) + " " + f(y);
    return d + "Z";
  }
  function growDrawn(tl, el, t, dur, ease, g, o, own) {
    var tag = el.tagName.toLowerCase(), bb = null;
    try { bb = el.getBBox(); } catch (e) {}
    if (!g || g.t !== "rect" || !bb || (tag !== "path" && tag !== "rect")) { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, t); return; }
    // the rectangle signed the way zrender holds a bar: it starts on the edge the bar stands on
    var wide = o === "left" || o === "right";
    g = { r: g.r, g: wide ? "w" : "h", x: o === "right" ? bb.x + bb.width : bb.x, y: o === "bottom" ? bb.y + bb.height : bb.y,
          w: o === "right" ? -bb.width : bb.width, h: o === "bottom" ? -bb.height : bb.height };
    var was = {}; ["d", "x", "y", "width", "height"].forEach(function (a) { was[a] = el.getAttribute(a); });
    var put = function (name, v) { if (v === null) el.removeAttribute(name); else el.setAttribute(name, v); };
    proxyTween(tl, t, dur, ease, function (v) {
      if (v >= 1) { Object.keys(was).forEach(function (a) { put(a, was[a]); }); return; }
      var k = Math.max(0, v), w = g.g === "w" ? g.w * k : g.w, h = g.g === "w" ? g.h : g.h * k;
      if (tag === "path") { put("d", roundRectD(g.x, g.y, w, h, g.r)); return; }
      var x = w < 0 ? g.x + w : g.x, y = h < 0 ? g.y + h : g.y, r = function (q) { return String(Math.round(q * 1000) / 1000); };
      put("x", r(x)); put("y", r(y)); put("width", r(Math.abs(w))); put("height", r(Math.abs(h)));
    });
  }
  function growBar(tl, els, when, dur, ease, origin, own, geo) {
    els.forEach(function (el, i) {
      var g = Array.isArray(geo) ? geo[i] : geo, o = (Array.isArray(origin) ? origin[i] : origin) || "bottom";
      if (g) { growDrawn(tl, el, when(i), dur, ease, g, o, own); return; }
      var wide = o === "left" || o === "right", A = wide ? "width" : "height", P = wide ? "x" : "y";
      if (el.tagName.toLowerCase() !== "rect" || !el.ownerSVGElement || !el[A] || !el[A].baseVal) {   // not an SVG <rect>: it arrives, it does not grow
        tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, when(i)); return;
      }
      var size = el[A].baseVal.value, pos = el[P].baseVal.value, wasA = el.getAttribute(A), wasP = el.getAttribute(P);
      var moves = o === "bottom" || o === "right";     // the near edge travels; the edge the bar stands on stays
      var put = function (name, v) { if (v === null) el.removeAttribute(name); else el.setAttribute(name, v); };
      proxyTween(tl, when(i), dur, ease, function (v) {
        if (v >= 1) { put(A, wasA); put(P, wasP); return; }
        var now = Math.max(0, size * v);
        put(A, String(Math.round(now * 1000) / 1000));
        if (moves) put(P, String(Math.round((pos + size - now) * 1000) / 1000));
      });
    });
  }
  // The ink a stroke lays along its path: [[from, to]…] in path units, read from the computed
  // dash pattern and offset. A plain stroke is one stretch; a donut segment is the one dash of its
  // ring. null: a pattern this cannot follow (percentages, a dotted hairline of 400+ dashes).
  function strokeInk(el, len) {
    var cs = getComputedStyle(el), raw = cs.strokeDasharray;
    if (!raw || raw === "none") return [[0, len]];
    if (raw.indexOf("%") >= 0) return null;
    var pat = raw.split(/[\s,]+/).map(parseFloat);
    if (!pat.length || pat.some(function (v) { return isNaN(v) || v < 0; })) return null;
    if (pat.length % 2) pat = pat.concat(pat);
    var period = pat.reduce(function (a, b) { return a + b; }, 0);
    if (!(period > 0)) return [[0, len]];
    var off = parseFloat(cs.strokeDashoffset) || 0, out = [];
    for (var p = Math.floor(off / period) * period; p - off < len; p += period) {
      var q = p;
      for (var i = 0; i < pat.length; i += 2) {
        var a = q - off, b = a + pat[i];
        if (pat[i] > 0 && b > 0 && a < len) out.push([Math.max(0, a), Math.min(len, b)]);
        q += pat[i] + pat[i + 1];
      }
      if (out.length > 400) return null;
    }
    return out;
  }
  // A stroke revealed along its own path: a line drawn from its first point, a donut segment
  // sweeping round, an annotation's leader. The dashes stay where the static chart has them (a
  // dashed benchmark does not crawl while it draws): at v the dash array is the static ink up to
  // the pen and nothing after it. The pen runs to the END OF THE INK, not of the path, so a
  // segment that covers 71 % of its ring lands when the tween does.
  function strokeReveal(tl, els, when, dur, ease, own) {
    els.forEach(function (el, i) {
      var t = when(i), len = 0; try { len = el.getTotalLength ? el.getTotalLength() : 0; } catch (e) {}
      var cs = getComputedStyle(el), ink = (len && cs.stroke && cs.stroke !== "none") ? strokeInk(el, len) : null;
      if (!ink || !ink.length) { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, t); return; }
      // hidden until the pen sets off (a round cap would leave a dot at the first point)
      tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: Math.min(0.1, dur / 3), ease: "none", immediateRender: true }, t);
      penAlong(tl, el, ink, len, t, dur, ease);
    });
  }
  // The pen itself: at v the dash array is the static ink (`strokeInk`) up to the pen, at 1 the authored one.
  function penAlong(tl, el, ink, len, t, dur, ease) {
    var reach = ink[ink.length - 1][1], wasD = el.style.strokeDasharray, wasO = el.style.strokeDashoffset;
    proxyTween(tl, t, dur, ease, function (v) {
      if (v >= 1) { el.style.strokeDasharray = wasD; el.style.strokeDashoffset = wasO; return; }
      var pen = Math.max(0, reach * v), arr = [], from = null, prev = 0;
      for (var k = 0; k < ink.length && ink[k][0] < pen; k++) {
        var a = ink[k][0], b = Math.min(ink[k][1], pen);
        if (from === null) from = a; else arr.push(a - prev);
        arr.push(b - a); prev = b;
      }
      if (from === null) { from = 0; arr.push(0); }
      arr.push(len + 16);                               // then nothing, to the end of the path and round again
      el.style.strokeDasharray = arr.map(function (x) { return Math.round(x * 1000) / 1000; }).join(" ");
      el.style.strokeDashoffset = String(-Math.round(from * 1000) / 1000);
    });
  }
  // A trend line drawn along TIME, not along its length (2026-12, H2): `trace` with `by: "x"`
  // reveals the line through a clip whose right edge advances in x on the beat's ease, so a surge
  // (much path for a little x) draws fast and a flat stretch slowly — the line reads as the series
  // happened. The clip is an SVG <clipPath> in the line's own user units (an existing clip-path of
  // the line is kept inside it); at v = 1 the line's own clip-path comes back and the clip node goes:
  // the end state is the static DOM. `events: [{sel, x?, effect?}]`: annotations that fire as the
  // line's head crosses their x (slide px; default: the event element's centre); the time is the
  // inverse of the pen's ease at that x, so the cause and its effect land together. Each fades in
  // (or `effect: "trace"`: its stroke is drawn) over EVENT_S. A shape that is not an SVG line with a
  // width falls back to the ordinary reveal along its path.
  var traceSeq = 0, EVENT_S = 0.3;
  function easeInv(fn, y) {        // the share of the tween's time at which fn reaches y (fn monotone; bisection, deterministic)
    var lo = 0, hi = 1; y = Math.max(0, Math.min(1, y));
    for (var k = 0; k < 40; k++) { var mid = (lo + hi) / 2; if (fn(mid) < y) lo = mid; else hi = mid; }
    return (lo + hi) / 2;
  }
  function traceAlongX(gsap, tl, els, when, dur, ease, own, events, evEls0) {
    var NSV = "http://www.w3.org/2000/svg", slide = document.getElementById("slide"), k = slideScale();
    var sr = slide ? slide.getBoundingClientRect() : { left: 0, top: 0 }, heads = [];
    els.forEach(function (el, i) {
      var t = when(i), bb = null;
      try { bb = el.ownerSVGElement && el.getBBox ? el.getBBox() : null; } catch (e) { bb = null; }
      if (!bb || !(bb.width > 0)) { strokeReveal(tl, [el], function () { return t; }, dur, ease, own); return; }
      var sw = parseFloat(getComputedStyle(el).strokeWidth) || 0, pad = 2 * sw + 2, svg = el.ownerSVGElement;
      var clip = document.createElementNS(NSV, "clipPath"), rect = document.createElementNS(NSV, "rect"), id = "imprimatur-trace-" + (++traceSeq);
      clip.setAttribute("id", id); clip.setAttribute("clipPathUnits", "userSpaceOnUse");
      var wasClip = el.getAttribute("clip-path");
      if (wasClip && /^url\(/.test(wasClip)) clip.setAttribute("clip-path", wasClip);     // (its own clip still applies)
      var f = function (v) { return Math.round(v * 1000) / 1000; };
      rect.setAttribute("x", f(bb.x - pad)); rect.setAttribute("y", f(bb.y - pad)); rect.setAttribute("height", f(bb.height + 2 * pad)); rect.setAttribute("width", "0");
      clip.appendChild(rect);
      var attach = function () { if (!clip.parentNode) { var defs = svg.querySelector("defs") || svg; defs.appendChild(clip); created.push(clip); } };
      proxyTween(tl, t, dur, ease, function (v) {
        if (v >= 1) { if (wasClip === null) el.removeAttribute("clip-path"); else el.setAttribute("clip-path", wasClip);
          if (clip.parentNode) clip.parentNode.removeChild(clip); return; }      // (a seek back attaches it again)
        attach();
        rect.setAttribute("width", String(v <= 0 ? 0 : f(pad + bb.width * v)));
        el.setAttribute("clip-path", "url(#" + id + ")");
      });
      var r = el.getBoundingClientRect();
      heads.push({ t: t, x0: (r.left - sr.left) / k, x1: (r.right - sr.left) / k });
    });
    if (!heads.length || !Array.isArray(events)) return;
    var fn = (window.gsap && gsap.parseEase(ease)) || function (u) { return u; }, h = heads[0];
    events.forEach(function (ev, j) {
      var evEls = (evEls0 && evEls0[j]) || (ev && ev.sel ? resolve(ev.sel) : []);
      if (!evEls.length) return;
      var x = +ev.x;
      if (!isFinite(x) || ev.x === null || ev.x === undefined) { var er = evEls[0].getBoundingClientRect(); x = (er.left + er.width / 2 - sr.left) / k; }
      var u = h.x1 > h.x0 ? (x - h.x0) / (h.x1 - h.x0) : 1, at = h.t + dur * easeInv(fn, u);
      ev._at = Math.round(at * 1000) / 1000;
      evEls.forEach(function (el) {
        remember(el);
        if (ev.effect === "trace") strokeReveal(tl, [el], function () { return at; }, EVENT_S, "power2.out", own);
        else tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: EVENT_S, ease: "power2.out", immediateRender: true }, at);
      });
    });
  }
  // A donut segment ECharts drew is a FILLED sector (rounded corners, a border), not a stroked
  // ring: it sweeps round from where it starts through a wedge clip whose angle the tween's
  // setter writes (centre, radius and angles read at plan time, in the sector's own units). The
  // wedge reaches a little past both ends and outside the outer radius so the border is never
  // cut; at v = 1 the clip is taken off, and the clip node goes when the slide is restored.
  var clipSeq = 0;
  // One sector's wedge clip: (v) → the sector shown from its start angle to v of its sweep (0 = nothing).
  function sectorClip(el, g) {
    var svg = el.ownerSVGElement, NSV = "http://www.w3.org/2000/svg", clip = document.createElementNS(NSV, "clipPath"), wedge = document.createElementNS(NSV, "path");
    var id = "imprimatur-sweep-" + (++clipSeq);
    clip.setAttribute("id", id); clip.setAttribute("clipPathUnits", "userSpaceOnUse"); clip.appendChild(wedge);
    var sign = g.cw === false ? -1 : 1, pad = 0.06 * sign, a0 = g.a0 - pad, span = (g.a1 - g.a0) + 2 * pad, R = g.r + 24;
    var f = function (v) { return Math.round(v * 1000) / 1000; };
    var wasClip = el.getAttribute("clip-path");
    var attach = function () { if (!clip.parentNode) { var defs = svg.querySelector("defs") || svg; defs.appendChild(clip); created.push(clip); } };
    return function (v) {
      if (v >= 1) { if (wasClip === null) el.removeAttribute("clip-path"); else el.setAttribute("clip-path", wasClip);
        if (clip.parentNode) clip.parentNode.removeChild(clip); return; }      // (a seek back attaches it again)
      attach();
      var end = a0 + span * Math.max(0, v), steps = Math.max(2, Math.ceil(Math.abs(end - a0) / 0.05)), d = "M" + f(g.cx) + " " + f(g.cy);
      for (var k = 0; k <= steps; k++) { var a = a0 + (end - a0) * k / steps; d += "L" + f(g.cx + R * Math.cos(a)) + " " + f(g.cy + R * Math.sin(a)); }
      wedge.setAttribute("d", d + "Z");
      el.setAttribute("clip-path", "url(#" + id + ")");
    };
  }
  function sweepDrawn(tl, el, t, dur, ease, g, own) {
    if (!el.ownerSVGElement || !g || g.t !== "sector") { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, t); return; }
    proxyTween(tl, t, dur, ease, sectorClip(el, g));
  }
  // A ring of segments (2026-12): ONE pen goes round, on one tween and the deck's own ease, and each
  // segment shows from its own start angle as the pen passes it. Segments that each swept on their
  // own, 0.1 s apart and 0.7 s long, set off before the pen of the one before had reached them: two
  // detached wedges floated in the ring at 0.75 s (house donut). Angles are read in the pen's
  // direction (cw: increasing; ccw: decreasing).
  function sweepRing(tl, els, t, dur, ease, geos) {
    var parts = [];
    els.forEach(function (el, i) { var g = geos[i]; if (el.ownerSVGElement && g && g.t === "sector") parts.push({ g: g, set: sectorClip(el, g) }); });
    if (!parts.length) return;
    var sg = parts[0].g.cw === false ? -1 : 1, from = parts[0].g.a0, to = parts[parts.length - 1].g.a1, whole = (to - from) * sg;
    proxyTween(tl, t, dur, ease, function (v) {
      var pen = whole * Math.max(0, Math.min(1, v));
      parts.forEach(function (p) {
        var a = (p.g.a0 - from) * sg, b = (p.g.a1 - from) * sg;
        p.set(v >= 1 ? 1 : (b > a ? Math.max(0, Math.min(1, (pen - a) / (b - a))) : (pen >= a ? 1 : 0)));
      });
    });
  }
  // A travel whose traveller is an element of the slide (`token`: a glyph a carry has just landed,
  // a vehicle, a marker) — 2026-12. The element itself goes: from where it rests (or from `start`)
  // through its stops and back to where it rests. Translate only, nothing cloned: never seen twice,
  // no size change at either end, no text scaled, its end is its rest by construction (the
  // snapshot restore puts its attributes back). Three ways to go:
  //   bowed (default)  legs bow alternately between stops, each on the deck's move ease
  //   straight: true   straight legs, inner corners rounded (`corner`, slide px), one run from stop
  //                    to stop (`via` stops are corners), a vehicle's speed: a short ramp up, constant
  //                    speed (`speed`, slide px/s), a short ramp down — no slowing at a corner
  //   along: [paths]   rides each path (SVG path / line / polyline, sampled at rest) in turn from its
  //                    nearer end, straight connectors between; a path's end is a stop
  // A stop is an element's centre or an edge of it (`anchors`, written `selector@top` in a scene).
  // An SVG element whose own transform scales or rotates cannot be translated faithfully: it does
  // not travel (api.info.tokens says so).
  // What MotionPathPlugin rides: a <path> as it is; any other shape (a <line>, a <polyline>, a
  // <circle>…) as path data in its own units, so `align` to the shape keeps the coordinates. The
  // plugin reads raw path data from a <path> only: handed a <line> it threw inside GSAP's render
  // ("reading '0'") and took the whole timeline down (2026-12-14, a lamp told to ride a gate line).
  // A line is exact (two points); a curve is sampled along its length.
  function roadPath(road) {
    var tag = road.tagName.toLowerCase();
    if (tag === "path") return road;
    if (tag === "line") {
      var g = function (n) { return +road.getAttribute(n) || 0; };
      return "M" + g("x1") + "," + g("y1") + " L" + g("x2") + "," + g("y2");
    }
    var L = road.getTotalLength(), n = 48, d = [];
    for (var i = 0; i <= n; i++) { var q = road.getPointAtLength(L * i / n); d.push((i ? "L" : "M") + q.x.toFixed(2) + "," + q.y.toFixed(2)); }
    return d.join(" ");
  }
  function samplePath(pe, sr, k) {
    var L = 0, m = null; try { L = pe.getTotalLength(); m = pe.getScreenCTM(); } catch (e) { return null; }
    if (!L || !m || !sr) return null;
    var n = Math.max(2, Math.min(240, Math.ceil(L / 4))), out = [];
    for (var i = 0; i <= n; i++) { var q = pe.getPointAtLength(L * i / n);
      out.push({ x: (m.a * q.x + m.c * q.y + m.e - sr.left) / k, y: (m.b * q.x + m.d * q.y + m.f - sr.top) / k }); }
    return out;
  }
  function roundCorners(pts, rad) {      // a polyline whose inner corners are quadratic arcs of radius ≤ rad (never more than half a side)
    if (pts.length < 3 || !(rad > 0)) return pts.slice();
    var out = [pts[0]];
    for (var i = 1; i < pts.length - 1; i++) {
      var A = pts[i - 1], B = pts[i], C = pts[i + 1], l1 = Math.hypot(B.x - A.x, B.y - A.y), l2 = Math.hypot(C.x - B.x, C.y - B.y);
      var d = Math.min(rad, l1 / 2, l2 / 2); if (d < 0.5) { out.push(B); continue; }
      var P1 = { x: B.x - (B.x - A.x) / l1 * d, y: B.y - (B.y - A.y) / l1 * d }, P2 = { x: B.x + (C.x - B.x) / l2 * d, y: B.y + (C.y - B.y) / l2 * d };
      for (var q = 0; q <= 8; q++) { var u = q / 8; out.push({ x: (1 - u) * (1 - u) * P1.x + 2 * u * (1 - u) * B.x + u * u * P2.x, y: (1 - u) * (1 - u) * P1.y + 2 * u * (1 - u) * B.y + u * u * P2.y }); }
    }
    out.push(pts[pts.length - 1]);
    return out;
  }
  // (H4) a hop of a travel takes longer the farther it goes: choreograph.py measured each hop and wrote
  // `legS` (its duration, the plan's truth: the scene after it is timed from it); without it, the fixed leg
  function legOf(beat, k, d) { var l = Array.isArray(beat.legS) ? +beat.legS[k] : NaN; return isFinite(l) && l > 0 ? l : d; }
  function tokenTravel(gsap, tl, beat, at, cfg) {
    var tok = beat._tok || resolve(beat.token)[0], rest = beat._tokRest;
    if (!tok || !rest) return;
    if (lockedTransform(tok)) { (api.info = api.info || {}).tokens = ((api.info || {}).tokens || []).concat([{ id: beat.id, skipped: "its own transform scales or rotates it" }]); return; }
    // a stop is the centre of its element, or an edge (`@top`: the traveller stands on the top edge, its bottom on it)
    var tb = beat._tokBox, edgePt = function (r, edge) { if (!r || !tb) return null; var cx = r.x + r.w / 2, cy = r.y + r.h / 2;
      if (edge === "top") return { x: cx, y: r.y - tb.h / 2 }; if (edge === "bottom") return { x: cx, y: r.y + r.h + tb.h / 2 };
      if (edge === "left") return { x: r.x - tb.w / 2, y: cy }; if (edge === "right") return { x: r.x + r.w + tb.w / 2, y: cy }; return { x: cx, y: cy }; };
    var via = Array.isArray(beat.via) ? beat.via.map(Number) : [], wps = [], edges = beat.anchors || [];
    (beat._wps || []).forEach(function (el, k) { var c = edgePt((beat._wpBoxes || [])[k], edges[k]); if (el && c) wps.push({ el: el, k: k, c: c, via: via.indexOf(k) >= 0 }); });
    var startPt = beat.start ? edgePt(beat._startBox, beat.startEdge) : null;
    var paths = beat._alongPts || [];
    if (!wps.length && !paths.length && !startPt) return;      // (from `start` alone it drives straight home)
    // slide px → the element's own units (an SVG node moves in its parent's user units)
    var f = 1;
    if (tok.ownerSVGElement && tok.parentNode && tok.parentNode.getScreenCTM) {
      var m = tok.parentNode.getScreenCTM(); if (m && m.a) f = slideScale() / Math.hypot(m.a, m.b);
    }
    remember(tok);
    var b0 = base(gsap, tok), leg = Math.max(0.25, +beat.leg || 0.55), dwell = Math.max(0, +beat.dwell || 0.3);
    var P = function (c) { return { x: b0.x + (c.x - rest.x) * f, y: b0.y + (c.y - rest.y) * f }; };
    var begin = startPt || rest, t = at, visits = beat._visits || [];
    // Every tween belongs to a leg (its member: with presenter steps a leg is a key press, `loop#2`).
    // A stop that is not `via` ends a leg; the run home is the last. The element waits at `start` until
    // its first leg sets off: that leg's first state is rendered at build (nothing else holds it there,
    // so a step that moves the leg cannot take the wait with it).
    var legK = 0, first = true;
    var put = function (tw, tv) { tw._member = legK; tl.add(tw, tv); return tw; };
    var visit = function (k, tv) { if (visits[k] && visits[k].length) visits[k].forEach(function (el) { remember(el); var o = parseFloat(getComputedStyle(el).opacity); if (isNaN(o)) o = 1;
      put(gsap.fromTo(el, { opacity: 0 }, { opacity: o, duration: 0.35, ease: cfg.ease, immediateRender: true }), tv + 0.05); }); };
    // one run of the vehicle: along a polyline, ramp up / constant / ramp down; written by the tween's own setter
    // (never rendered at build: each run would otherwise put the element at its own start while the timeline is built)
    var drive = function (pts, t0) {
      var run = roundCorners(pts, beat.corner === undefined ? 24 : +beat.corner), lens = [0];
      for (var i = 1; i < run.length; i++) lens.push(lens[i - 1] + Math.hypot(run[i].x - run[i - 1].x, run[i].y - run[i - 1].y));
      var L = lens[lens.length - 1]; if (L < 0.5) return 0;
      // `speed` is the cruise: a ramp up and a ramp down (≤ 0.3 s each) are added to the time the distance takes at it
      var spd = Math.max(50, +beat.speed || 700), r = Math.min(0.3, 0.5 * L / spd), d = L / spd + r, vmax = L / (d - r);
      var pos = function (s) { var lo = 0, hi = lens.length - 1; while (hi - lo > 1) { var mid = (lo + hi) >> 1; if (lens[mid] <= s) lo = mid; else hi = mid; }
        var seg = lens[hi] - lens[lo] || 1, u = (s - lens[lo]) / seg; return { x: run[lo].x + (run[hi].x - run[lo].x) * u, y: run[lo].y + (run[hi].y - run[lo].y) * u }; };
      var px = {}, cur = 0;
      Object.defineProperty(px, "v", { get: function () { return cur; }, set: function (v) { cur = v; var tt = Math.max(0, Math.min(d, v * d)), sv;
        if (tt < r) sv = 0.5 * vmax / r * tt * tt; else if (tt < d - r) sv = 0.5 * vmax * r + vmax * (tt - r); else sv = L - 0.5 * vmax / r * (d - tt) * (d - tt);
        gsap.set(tok, P(pos(Math.max(0, Math.min(L, sv))))); } });
      put(gsap.fromTo(px, { v: 0 }, { v: 1, duration: d, ease: "none", immediateRender: first && !!startPt }), t0);
      first = false;
      return d;
    };
    var bow = function (a, b2, n) {        // a bowed leg (the default)
      var vx = b2.x - a.x, vy = b2.y - a.y, L = Math.hypot(vx, vy) || 1, w = Math.min(60, L * 0.18) * (n % 2 ? -1 : 1);
      return { x: (a.x + b2.x) / 2 - vy / L * w, y: (a.y + b2.y) / 2 + vx / L * w };
    };
    var hop = function (pts, d, t0) {
      var q = pts.map(P), ir = first && !!startPt; first = false;
      if (window.MotionPathPlugin) put(gsap.fromTo(tok, { x: q[0].x, y: q[0].y }, { motionPath: { path: q, curviness: 1.25 }, duration: d, ease: cfg.move, immediateRender: ir }), t0);
      else put(gsap.fromTo(tok, { x: q[0].x, y: q[0].y }, { keyframes: q.slice(1).map(function (z) { return { x: z.x, y: z.y, duration: d / (q.length - 1), ease: "none" }; }), immediateRender: ir }), t0);
    };
    var cur = begin;
    if (paths.length) {
      paths.forEach(function (S, k) {
        var near0 = Math.hypot(S[0].x - cur.x, S[0].y - cur.y), near1 = Math.hypot(S[S.length - 1].x - cur.x, S[S.length - 1].y - cur.y);
        var road = near1 < near0 ? S.slice().reverse() : S;
        t += drive([cur].concat(road), t); cur = road[road.length - 1];
        visit(k, t); t += dwell; legK += 1;
      });
    } else if (beat.straight) {
      var pts = [cur];
      wps.forEach(function (w) {
        pts.push(w.c); cur = w.c;
        if (w.via) return;                                  // a corner: the same run goes on through it
        t += drive(pts, t); pts = [w.c];
        visit(w.k, t); t += dwell; legK += 1;
      });
      if (pts.length > 1) {                                 // corners after the last stop lead home in the same run
        if (Math.hypot(cur.x - rest.x, cur.y - rest.y) > 2) pts.push(rest);
        t += drive(pts, t); cur = rest;
      }
    } else {
      var legNo = 0, hp = [cur], segs = 0;
      wps.forEach(function (w, idx) {
        hp.push(bow(cur, w.c, legNo), w.c); segs += 1; cur = w.c;
        if (w.via && idx < wps.length - 1) return;
        var d = legOf(beat, legNo, leg * (1 + 0.6 * (segs - 1)));
        hop(hp, d, t); t += d; legNo += 1; segs = 0; hp = [w.c];
        if (w.via) return;
        visit(w.k, t);
        if (beat.trail === true && w.el.ownerSVGElement) {       // (a vehicle leaves no dots unless asked)
          var bb = w.el.getBBox(), mark = document.createElementNS("http://www.w3.org/2000/svg", "circle");
          mark.setAttribute("cx", bb.x + bb.width / 2); mark.setAttribute("cy", bb.y + bb.height / 2); mark.setAttribute("r", +beat.r || 6);
          mark.setAttribute("fill", beat.fill || "currentColor"); mark.setAttribute("data-motion-token", "");
          w.el.ownerSVGElement.appendChild(mark); created.push(mark);
          put(gsap.fromTo(mark, { opacity: 0 }, { opacity: +beat.trailOpacity || 0.55, duration: 0.3, ease: cfg.ease, immediateRender: true }), t);
        }
        t += dwell; legK += 1;
      });
      if (Math.hypot(cur.x - rest.x, cur.y - rest.y) > 2) { var dh = legOf(beat, legNo, leg); hop([cur, bow(cur, rest, legNo), rest], dh, t); t += dh; cur = rest; }
    }
    // home: the last run ends where the element rests on the static slide
    if (Math.hypot(cur.x - rest.x, cur.y - rest.y) > 2) t += drive([cur, rest], t);
    put(gsap.set(tok, { x: b0.x, y: b0.y, immediateRender: false }), t);
    // `arrive: "solidify"`: outline while it drives, solid as it lands where it rests (running → stopped)
    if (beat.arrive === "solidify") solidify(gsap, tl, tok, t, Math.max(0.2, +beat.arriveDur || 0.4), cfg.ease, +beat.strokeWidth || 3, put);
  }
  // Outline → solid on one element, its own paint (2026-12): until t0 its fill is transparent and its
  // fill colour is drawn as a stroke (sw, in the shape's own units; an HTML box takes an inset
  // outline); over dur the fill comes up and the borrowed stroke is handed back as it lands. No twin,
  // no clone, nothing moves or scales: the end state is the static slide by construction.
  function solidify(gsap, tl, el, t0, dur, ease, sw, add) {
    add = add || function (tw, tv) { tl.add(tw, tv); };      // (a token travel adds them to its last leg)
    var shapes = el.ownerSVGElement || el.tagName.toLowerCase() === "svg" ? [el].concat([].slice.call(el.querySelectorAll("rect,circle,ellipse,path,polygon,polyline")))
      .filter(function (q) { return /^(rect|circle|ellipse|path|polygon|polyline)$/i.test(q.tagName) && getComputedStyle(q).fill !== "none"; }) : [];
    if (shapes.length) {
      shapes.forEach(function (q) {
        var cs = getComputedStyle(q), fo = parseFloat(cs.fillOpacity); if (isNaN(fo)) fo = 1;
        var stroked = cs.stroke && cs.stroke !== "none", ink = stroked ? cs.stroke : cs.fill;
        remember(q);
        add(gsap.fromTo(q, { fillOpacity: 0, stroke: ink, strokeWidth: stroked ? cs.strokeWidth : sw },
                           { fillOpacity: fo, duration: dur, ease: ease, immediateRender: true }), t0);
        add(gsap.set(q, { stroke: stroked ? cs.stroke : "none", strokeWidth: cs.strokeWidth, immediateRender: false }), t0 + dur);
      });
      return;
    }
    var cb = getComputedStyle(el), bg = cb.backgroundColor;
    if (!bg || bg === "rgba(0, 0, 0, 0)" || bg === "transparent") return;
    var clear = bg.replace(/^rgba?\(([^,]+),([^,]+),([^,)]+)(?:,[^)]*)?\)$/, "rgba($1,$2,$3,0)");
    remember(el);
    add(gsap.fromTo(el, { backgroundColor: clear, outlineStyle: "solid", outlineWidth: sw + "px", outlineOffset: (-sw) + "px", outlineColor: bg },
                        { backgroundColor: bg, duration: dur, ease: ease, immediateRender: true }), t0);
    add(gsap.set(el, { outlineStyle: cb.outlineStyle, outlineWidth: cb.outlineWidth, outlineOffset: cb.outlineOffset, outlineColor: cb.outlineColor, immediateRender: false }), t0 + dur);
  }
  // A turn about a declared origin (2026-12): a decorative shape — a lamp's beam, a dial's needle, a
  // fan blade — turns from `fromDeg` to the angle it rests at, on the deck's arrival out-ease (no
  // overshoot). It is written through the CSS `rotate` property, never GSAP's transform model: an
  // SVG node's own `transform` attribute is left exactly as authored (GSAP would re-serialise it and
  // drop its native scale — see lockedTransform), and at v = 1 the inline `rotate` and
  // `transform-origin` go back to what they were, so the end of the turn is the static slide before
  // any restore. What it shows at second t is a function of t (proxyTween's setter). Nothing that
  // holds text turns: text is never rotated (the plan refuses it by name; the runtime skips it too).
  function holdsText(el) {
    if (/^(text|tspan|textpath|foreignobject)$/i.test(el.tagName) || el.querySelector("text,tspan,textPath,foreignObject")) return true;
    var tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
    while (tw.nextNode()) { var h = tw.currentNode.parentElement; if (tw.currentNode.textContent.trim() && !(h && /^(style|script|title|desc)$/i.test(h.tagName))) return true; }
    return false;
  }
  // Text that moves sideways lands on whole device pixels (2026-12, D5; note 04 R2). Chromium snaps
  // a vertical translation to whole pixels by itself; a horizontal one is re-antialiased at every
  // fraction of a pixel (1.5–2.9 grey levels at 0.25–0.5 px, measured), so a line that slides in
  // from the side shimmers on the way and can come to rest soft. Every arrival `fromTo` on an
  // element that holds text gets an x modifier: the offset from its rest is rounded to the device
  // pixel grid (the slide's own scale × devicePixelRatio). A pure function of the tween's value,
  // so a seek lands on the same frame; at the rest value the offset is 0, so the end is exact.
  function snapTextX(gsap, tl) {
    var root = document.getElementById("slide"), rb = root ? root.getBoundingClientRect() : null;
    var k = (rb && root.offsetWidth ? rb.width / root.offsetWidth : 1) * (window.devicePixelRatio || 1);
    if (!(k > 0) || !gsap.utils || !gsap.utils.unitize) return;
    var fromTo = tl.fromTo;
    tl.fromTo = function (targets, fromVars, toVars, pos) {
      if (toVars && fromVars && typeof toVars.x === "number" && typeof fromVars.x === "number" && fromVars.x !== toVars.x && !toVars.modifiers) {
        var els = gsap.utils.toArray(targets);
        if (els.length && els.every(function (e) { return e && e.nodeType === 1 && !e.ownerSVGElement && holdsText(e); })) {
          var rest = toVars.x;
          toVars = Object.assign({}, toVars, { modifiers: { x: gsap.utils.unitize(function (v) { return rest + Math.round((v - rest) * k) / k; }) } });
        }
      }
      return fromTo.call(this, targets, fromVars, toVars, pos);
    };
  }
  function turnWriter(el, origin, angleAt) {
    var r0 = el.style.rotate, o0 = el.style.transformOrigin;
    return function (v) {
      var a = angleAt(v);
      if (Math.abs(a) < 1e-6) { el.style.rotate = r0; el.style.transformOrigin = o0; return; }
      if (origin) el.style.transformOrigin = origin;
      el.style.rotate = a.toFixed(4) + "deg";
    };
  }
  // `via` (2026-12, A14): the shape sweeps PAST its rest to `via` degrees (the other side of 0 from
  // fromDeg: a beam that crosses its target), comes to a stop there and settles back to rest. One
  // tween on a linear clock; the angle is a function of it — two legs on the deck's move ease, each
  // starting and ending at rest, timed in proportion to the angle they cover (the settle at least a
  // fifth of the turn). A seek lands on the same angle as the play; at the end the rotate is gone.
  function turnTween(tl, el, t0, dur, ease, fromDeg, origin, via, move) {
    if (holdsText(el)) { (api.info = api.info || {}).turns = ((api.info || {}).turns || []).concat([{ skipped: "holds text: text is never rotated" }]); return; }
    remember(el);
    if (typeof via === "number" && isFinite(via) && via && fromDeg && (via > 0) !== (fromDeg > 0)) {
      var e = (window.gsap && gsap.parseEase(move || "sine.inOut")) || function (x) { return x; };
      var d1 = Math.abs(via - fromDeg), d2 = Math.abs(via), sh = Math.min(0.8, Math.max(0.2, d1 / (d1 + d2)));
      proxyTween(tl, t0, dur, "none", turnWriter(el, origin, function (v) {
        return v < sh ? fromDeg + (via - fromDeg) * e(v / sh) : via * (1 - e(Math.min(1, (v - sh) / (1 - sh))));
      }));
      return;
    }
    proxyTween(tl, t0, dur, ease, turnWriter(el, origin, function (v) { return fromDeg * (1 - v); }));
  }
  function addBeat(gsap, tl, beat, cfg) {
    var els = beat._els || resolve(beat.sel);
    if (!els.length) return 0;
    // (never on an emphasis: a locked icon inside the focal element would vanish and fade back at the point)
    if (beat.effect !== "draw" && beat.effect !== "travel" && beat.effect !== "count-up" && beat.effect !== "pulse" &&
        beat.role !== "emphasis" && !/^(lift|settle|pop|focus-pull|grow-bar|trace|sweep|solidify|turn|morph-box|morph|copy-to|circumscribe|write|wipe-right|wipe-up|wipe-down)$/.test(beat.effect)) {
      // (a wipe uncovers by clip-path and touches no transform: without its 12 px of travel, see below, a scaled
      //  drawing is wiped like any other — it faded instead, whatever its label said, 2026-12-24)
      var locked = els.filter(lockedTransform);
      if (locked.length) {
        var atL = Math.max(0, +beat.at || 0), durL = Math.max(0.1, +beat.dur || 0.4), stL = els.length > 1 ? Math.max(0, +beat.stagger || 0) : 0;
        locked.forEach(function (el) { var k = els.indexOf(el), o = parseFloat(getComputedStyle(el).opacity); if (isNaN(o)) o = 1; remember(el);
          tl.fromTo(el, { opacity: 0 }, { opacity: o, duration: durL, ease: beat.ease || cfg.ease, immediateRender: true }, atL + orderIndex(k, els.length, beat.from) * stL); });
        els = els.filter(function (el) { return !lockedTransform(el); });
        if (!els.length) return locked.length;
      }
    }
    var n = els.length;
    var dur = Math.max(0.1, +beat.dur || 0.4);
    var at = Math.max(0, +beat.at || 0);
    var stagger = n > 1 ? Math.max(0, +beat.stagger || 0) : 0;
    var ease = beat.ease || cfg.easeIn;                 // arrivals: out-eases only; the pack never asks for a bounce
    var dist = typeof beat.dist === "number" ? beat.dist : cfg.distancePx;
    var own = function (el) { var o = parseFloat(getComputedStyle(el).opacity); return isNaN(o) ? 1 : o; };
    var order = Array.isArray(beat.order) && beat.order.length === n ? beat.order : null;   // grid / distance cascade from the choreographer
    var when = function (i) { return at + (order ? order[i] : orderIndex(i, n, beat.from)) * stagger; };
    var split = beat.effect === "words" || beat.effect === "words-mask" || beat.effect === "lines-mask";
    els.forEach(function (el) { remember(el, beat.effect === "count-up", split); });
    switch (beat.effect) {
      // ── soft arrivals (details, context) ──
      case "fade":
        els.forEach(function (el, i) { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, when(i)); }); break;
      case "fade-up": case "fade-left":
        els.forEach(function (el, i) { var t = travel(beat.effect === "fade-left" ? Object.assign({ dir: "left" }, beat) : beat, i, cfg), b0 = base(gsap, el);
          t = clampTravel(el, t.x, t.y, when(i));
          tl.fromTo(el, { opacity: 0, x: b0.x + t.x, y: b0.y + t.y }, { opacity: own(el), x: b0.x, y: b0.y, duration: dur + (beat.parallax ? 0.08 * (i % 3) : 0), ease: ease, immediateRender: true }, when(i));
          if (beat.followThrough) followThrough(gsap, tl, el, when(i), dur, cfg, beat); }); break;
      case "blur-in": {
        var bpx = blurPx(10, cfg);
        if (!bpx) { els.forEach(function (el, i) { var b0 = base(gsap, el), v0 = along(beat, 12); v0 = clampTravel(el, v0.x, v0.y, when(i)); tl.fromTo(el, { opacity: 0, x: b0.x + v0.x, y: b0.y + v0.y }, { opacity: own(el), x: b0.x, y: b0.y, duration: dur, ease: ease, immediateRender: true }, when(i)); }); break; }
        els.forEach(function (el, i) { tl.fromTo(el, { opacity: 0, filter: "blur(" + bpx + "px)" }, { opacity: own(el), filter: "blur(0px)", duration: dur, ease: ease, immediateRender: true }, when(i)); }); break;
      }
      // A wipe's from-state is an EMPTY window: the edge it opens from starts on the element's own
      // edge (0 %), not 25 % outside it. With -25 % there the window was the strip just outside the
      // element, zero wide on the element itself, and Chromium snaps a clip's edges to whole pixels:
      // on a box at a fractional x (a bar at 350.25 px) the snapped edge let its anti-aliased first
      // column through, a 1 px sliver on show before the wipe began (2026-12). The edges still
      // open to -25 % (overhang: a descender, a stroke) as the wipe runs.
      case "wipe-right":
        els.forEach(function (el, i) { tl.fromTo(el, { clipPath: "inset(-25% 100% -25% 0%)" }, { clipPath: "inset(-25% -25% -25% -25%)", duration: dur, ease: ease, immediateRender: true }, when(i)); }); break;
      case "wipe-down":   // a column reveals from the top down (a wipe-up on a tall member read bottom-to-top)
        els.forEach(function (el, i) { if (lockedTransform(el)) { tl.fromTo(el, { clipPath: "inset(0% -25% 100% -25%)" }, { clipPath: "inset(-25% -25% -25% -25%)", duration: dur, ease: ease, immediateRender: true }, when(i)); return; }
          var b0 = base(gsap, el); tl.fromTo(el, { clipPath: "inset(0% -25% 100% -25%)", y: b0.y - dist * 0.5 }, { clipPath: "inset(-25% -25% -25% -25%)", y: b0.y, duration: dur, ease: ease, immediateRender: true }, when(i));
          if (beat.followThrough) followThrough(gsap, tl, el, when(i), dur, cfg, beat); }); break;
      case "wipe-up":
        els.forEach(function (el, i) { if (lockedTransform(el)) { tl.fromTo(el, { clipPath: "inset(100% -25% 0% -25%)" }, { clipPath: "inset(-25% -25% -25% -25%)", duration: dur, ease: ease, immediateRender: true }, when(i)); return; }
          var b0 = base(gsap, el); tl.fromTo(el, { clipPath: "inset(100% -25% 0% -25%)", y: b0.y + dist * 0.5 }, { clipPath: "inset(-25% -25% -25% -25%)", y: b0.y, duration: dur, ease: ease, immediateRender: true }, when(i));
          if (beat.followThrough) followThrough(gsap, tl, el, when(i), dur, cfg, beat); }); break;

      // ── kinetic arrivals (structure, heroes) ──
      case "spring":   // emergent arrival: settles from scaleIn (corporate 94 %) with a little rise; never from nothing, never an overshoot
        els.forEach(function (el, i) { var b0 = base(gsap, el), sc = cfg.textScale ? cfg.scaleIn : 1;   // corporate / premium: no transform-scale on anything (a tweened `scale: 1` also overwrote the native scale of an SVG <g transform>)
          var v1 = along(beat, Math.min(24, dist)); v1 = clampTravel(el, v1.x, v1.y, when(i));
          tl.fromTo(el, { opacity: 0, scale: sc, x: b0.x + v1.x, y: b0.y + v1.y, transformOrigin: "50% 50%" },
          { opacity: own(el), scale: 1, x: b0.x, y: b0.y, duration: dur, ease: beat.ease || cfg.ease, immediateRender: true }, when(i));
          if (beat.followThrough) followThrough(gsap, tl, el, when(i), dur, cfg, beat); }); break;
      case "rise":
        els.forEach(function (el, i) { var t = travel(beat, i, cfg), b0 = base(gsap, el); t = clampTravel(el, t.x * 1.5, t.y * 1.5, when(i)); tl.fromTo(el, { opacity: 0, x: b0.x + t.x, y: b0.y + t.y, scale: cfg.textScale ? 0.985 : 1, transformOrigin: "50% 100%" },
          { opacity: own(el), x: b0.x, y: b0.y, scale: 1, duration: dur + (beat.parallax ? 0.1 * (i % 3) : 0), ease: ease, immediateRender: true }, when(i));
          if (beat.followThrough) followThrough(gsap, tl, el, when(i), dur, cfg, beat); }); break;
      case "whip":     // waterfall arrival: hidden until its beat, then binary opacity + whip along the slide's axis (from below by default), power4.out
        els.forEach(function (el, i) { var w = (beat.weight === "heavy" ? 70 : beat.weight === "light" ? 36 : 48), b0 = base(gsap, el), o = own(el);
          var v2 = along(beat, w); v2 = clampTravel(el, v2.x, v2.y, when(i));   // 36 / 48 / 70 px at most: never through a line that is already there
          gsap.set(el, { opacity: 0 });
          // an 80 ms ramp instead of a hard cut: on a projector a binary appearance reads as a flicker
          tl.fromTo(el, { opacity: 0, x: b0.x + v2.x, y: b0.y + v2.y }, { opacity: o, duration: 0.08, ease: "none", immediateRender: false }, when(i));
          tl.to(el, { x: b0.x, y: b0.y, duration: Math.max(0.13, dur), ease: cfg.hero }, when(i)); }); break;
      case "slam":     // kinetic slam: scale heroScale → 1 with the blur clearing — the hero statement hit
        // corporate / premium (textScale off): text may translate and fade and nothing else. The
        // choreographer never plans a slam there; a hand-written spec that asks for one gets a rise.
        els.forEach(function (el, i) {
          var b0 = base(gsap, el);
          if (!cfg.textScale) { var c0 = clampTravel(el, 0, dist, when(i)); tl.fromTo(el, { opacity: 0, y: b0.y + c0.y }, { opacity: own(el), y: b0.y, duration: dur, ease: cfg.hero, immediateRender: true }, when(i)); return; }
          tl.fromTo(el, { opacity: 0, scale: cfg.heroScale, filter: "blur(" + blurPx(16, cfg) + "px)", transformOrigin: "50% 50%" },
          { opacity: own(el), scale: 1, filter: "blur(0px)", duration: dur, ease: cfg.hero, immediateRender: true }, when(i)); }); break;
      case "snap":     // side-snap; with a motion-blur streak that resolves at settle where text may be more than moved and faded
        // corporate / premium (textScale off): text translates and fades and nothing else. The streak was
        // a 6 px defocus on a title that started 310 px off its place, half off the canvas on a cover
        // (measured 2026-12: 3.9 px of blur at 66 % opacity, 0.05 s in; legible at 0.6 s). There the
        // snap is the side entrance alone, from the gesture's own 160 px.
        els.forEach(function (el, i) { var b0 = base(gsap, el), calm = !cfg.textScale, from = (beat.dir === "right" ? 1 : -1) * (calm ? 160 : Math.max(160, dist * 10));
          if (calm) tl.fromTo(el, { opacity: 1, x: b0.x + from }, { x: b0.x, duration: dur, ease: cfg.hero, immediateRender: true }, when(i));
          else tl.fromTo(el, { opacity: 1, x: b0.x + from, filter: "blur(" + blurPx(14, cfg) + "px)" }, { x: b0.x, filter: "blur(0px)", duration: dur, ease: cfg.hero, immediateRender: true }, when(i));
          tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: Math.min(0.12, dur / 3), ease: "power1.out", immediateRender: true }, when(i)); }); break;
      case "rise-rotate":   // a 6° tilt settling as the title rises — only where text may be transformed; elsewhere the rise alone
        els.forEach(function (el, i) {
          var b0 = base(gsap, el);
          if (!cfg.textScale) { var c1 = clampTravel(el, 0, dist, when(i)); tl.fromTo(el, { opacity: 0, y: b0.y + c1.y }, { opacity: own(el), y: b0.y, duration: dur, ease: cfg.hero, immediateRender: true }, when(i)); return; }
          tl.fromTo(el, { opacity: 0, y: b0.y + 90, rotation: 6, transformOrigin: "0% 100%" },
          { opacity: own(el), y: b0.y, rotation: 0, duration: dur, ease: cfg.hero, immediateRender: true }, when(i)); }); break;

      // ── kinetic text ──
      case "words": {  // the waterfall: words whip in from below, binary opacity, gaps shrinking toward the end
        els.forEach(function (el, i) {
          var spans = splitWords(el);
          if (!spans) { var b0 = base(gsap, el); tl.fromTo(el, { opacity: 0, y: b0.y + clampTravel(el, 0, dist * topSign(beat), when(i)).y }, { opacity: own(el), y: b0.y, duration: dur, ease: ease, immediateRender: true }, when(i)); return; }
          var t = when(i), count = spans.length, wdur = count > 12 ? 0.13 : count > 6 ? 0.15 : 0.18;
          var gap0 = Math.min(0.09, 0.6 / count);          // first gap; shrinks across the cascade
          // `spread`: the choreographer's bound on first word → last word (the title is on stage by half a second)
          if (typeof beat.spread === "number") { var span = 0; for (var q = 0; q < count - 1; q++) span += 1 - 0.5 * (q / Math.max(1, count - 1));
            if (span > 0) gap0 = Math.min(gap0, Math.max(0, beat.spread) / span); }
          spans.forEach(function (sp, k) {
            var w = (sp.textContent.length > 7 ? 64 : sp.textContent.length > 3 ? 48 : 36) * topSign(beat);
            if (sp.hasAttribute("data-motion-unit")) { tl.fromTo(sp, { opacity: 0 }, { opacity: 1, duration: wdur * 1.6, ease: cfg.ease, immediateRender: false }, t); }
            else { tl.fromTo(sp, { opacity: 0, top: w }, { opacity: 1, duration: 0.08, ease: "none", immediateRender: false }, t);
                   tl.to(sp, { top: 0, duration: wdur, ease: cfg.hero }, t); }
            t += gap0 * (1 - 0.5 * (k / Math.max(1, count - 1)));
          });
          tl.set(el, { opacity: own(el) }, when(i));
          spans.forEach(function (sp) { gsap.set(sp, { opacity: 0 }); });   // hidden until each word's beat
        });
        break;
      }
      case "words-mask": { // masked rise: each word lifts through a clip window, power3.out (on a slide that descends, it drops through one)
        els.forEach(function (el, i) {
          var spans = splitWords(el), sg = topSign(beat), shut = sg > 0 ? "inset(100% 0% -30% 0%)" : "inset(-30% 0% 100% 0%)";
          if (!spans) { var b0 = base(gsap, el); tl.fromTo(el, { opacity: 0, y: b0.y + dist * sg, clipPath: sg > 0 ? "inset(100% 0% 0% 0%)" : "inset(0% 0% 100% 0%)" }, { opacity: own(el), y: b0.y, clipPath: "inset(-30% 0% -30% 0%)", duration: dur, ease: ease, immediateRender: true }, when(i)); return; }
          var st = Math.min(0.06, 0.45 / spans.length), words = spans.filter(function (sp) { return !sp.hasAttribute("data-motion-unit"); });
          if (typeof beat.spread === "number" && spans.length > 1) st = Math.min(st, Math.max(0, beat.spread) / (spans.length - 1));
          if (words.length) tl.fromTo(words, { top: dist * 0.9 * sg, clipPath: shut }, { top: 0, clipPath: "inset(-30% 0% -30% 0%)", duration: Math.max(0.35, dur), ease: cfg.ease, stagger: { each: st, from: beat.from || "start" }, immediateRender: true }, when(i));
          spans.forEach(function (sp, k) { if (sp.hasAttribute("data-motion-unit")) tl.fromTo(sp, { opacity: 0 }, { opacity: own(sp), duration: Math.max(0.35, dur), ease: cfg.ease, immediateRender: true }, when(i) + k * st); });
        });
        break;
      }

      case "lines-mask": { // the premium headline reveal: each rendered LINE lifts through a clip window, lines ~80 ms apart
        els.forEach(function (el, i) {
          var spans = splitLines(el), sg = topSign(beat), shut = sg > 0 ? "inset(100% 0% -30% 0%)" : "inset(-30% 0% 100% 0%)";
          if (!spans) { var b0 = base(gsap, el); tl.fromTo(el, { opacity: 0, y: b0.y + dist * sg, clipPath: sg > 0 ? "inset(100% 0% 0% 0%)" : "inset(0% 0% 100% 0%)" }, { opacity: own(el), y: b0.y, clipPath: "inset(-30% 0% -30% 0%)", duration: dur, ease: ease, immediateRender: true }, when(i)); return; }
          var tops = [], lineOf = spans.map(function (sp) { var y = Math.round(sp.getBoundingClientRect().top / 4) * 4; var k = tops.indexOf(y); if (k < 0) { tops.push(y); k = tops.length - 1; } return k; });
          var st = Math.min(0.08, 0.45 / tops.length), ldur = Math.max(0.35, dur);   // (0.35: the planner's duration is the truth down to a quick title's)
          if (typeof beat.spread === "number" && tops.length > 1) st = Math.min(st, Math.max(0, beat.spread) / (tops.length - 1));
          spans.forEach(function (sp, k) {
            var t = when(i) + lineOf[k] * st;
            if (sp.hasAttribute("data-motion-unit")) tl.fromTo(sp, { opacity: 0 }, { opacity: own(sp), duration: ldur, ease: cfg.ease, immediateRender: true }, t);
            else tl.fromTo(sp, { top: dist * 1.2 * sg, clipPath: shut }, { top: 0, clipPath: "inset(-30% 0% -30% 0%)", duration: ldur, ease: cfg.hero, immediateRender: true }, t);
          });
        });
        break;
      }

      // ── data ──
      case "grow-y":
        els.forEach(function (el, i) { base(gsap, el); tl.fromTo(el, { scaleY: 0, transformOrigin: "50% 100%" }, { scaleY: 1, duration: dur, ease: beat.ease || cfg.ease, immediateRender: true }, when(i)); }); break;
      case "grow-x":
        els.forEach(function (el, i) { base(gsap, el); tl.fromTo(el, { scaleX: 0, transformOrigin: "0% 50%" }, { scaleX: 1, duration: dur, ease: beat.ease || cfg.ease, immediateRender: true }, when(i)); }); break;
      case "draw":     // pen draw, segments overlapping ~75 %, power2.out; markers fade in with the stroke
        els.forEach(function (el, i) {
          var t = at + i * (stagger || dur * 0.25);
          var len = 0; try { len = el.getTotalLength ? el.getTotalLength() : 0; } catch (e) {}
          if (!len) { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, t); return; }
          var cs = getComputedStyle(el);
          var dash = cs.strokeDasharray && cs.strokeDasharray !== "none" ? cs.strokeDasharray : null;
          tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: Math.max(0.12, dur * 0.35), ease: "power1.out", immediateRender: true }, t);
          // a dashed line keeps its dashes where the static slide has them and shows them up to the pen. Until
          // 2026-12-24 the pattern itself was tweened from "0 L" to its own values: every dash grew at once and
          // slid along the line, loose fragments from end to end. A pattern the pen cannot follow only fades in.
          if (dash) { var inkD = strokeInk(el, len); if (inkD && inkD.length) penAlong(tl, el, inkD, len, t, dur, cfg.ease); }
          else tl.fromTo(el, { strokeDasharray: len, strokeDashoffset: len }, { strokeDashoffset: 0, duration: dur, ease: cfg.ease, immediateRender: true }, t);
          // An arrow marker renders at the path's end from the first frame, ahead of the stroke. Hold it
          // (own or inherited marker-end/-start) until the dash has landed; the attribute snapshot restores it.
          ["marker-end", "marker-start"].forEach(function (attr) {
            var has = false; for (var p = el; p && p.tagName.toLowerCase() !== "svg"; p = p.parentElement) { if (p.getAttribute && p.getAttribute(attr)) { has = true; break; } }
            if (!has) return;
            var ownVal = el.getAttribute(attr), mk = {};
            // held by a tween's setter, not a call(): a seek (forward or back) shows the marker exactly when play would
            Object.defineProperty(mk, "v", { get: function () { return 0; }, set: function (v) {
              if (v < 0.92) el.setAttribute(attr, "none"); else if (ownVal) el.setAttribute(attr, ownVal); else el.removeAttribute(attr); } });
            tl.fromTo(mk, { v: 0 }, { v: 1, duration: dur, ease: "none", immediateRender: true }, t);
          });
        });
        break;
      case "count-up": // a quantity counts up to its value; what it shows at second t is a function of t alone
        els.forEach(function (el, i) {
          var text = el.textContent, m = NUM_RE.exec(text), t = when(i);
          var cdur = Math.max(0.6, dur);   // the choreographer's duration is the truth (the runtime used to floor it at 0.9 s and overrun the plan)
          // Only a QUANTITY counts. An ordinal label ("01", "06", a bare "3" step number) is not a
          // statistic: it arrives like a mark instead, and never loses its zero padding.
          var isLabel = !m || /^0\d/.test(m[0]) || (text.trim() === m[0] && Math.abs(parseFloat(m[0].replace(/,/g, ""))) <= 20 && m[0].indexOf(".") < 0);   // (a bare "1,284" read as 1 was an ordinal until 2026-12-18)
          var b0 = base(gsap, el), lift = along(beat, 10); lift = clampTravel(el, lift.x, lift.y, t);   // the short travel a number arrives on: along the slide's axis
          if (isLabel) { tl.fromTo(el, { opacity: 0, scale: cfg.textScale ? 0.2 : 1, y: b0.y + (cfg.textScale ? 0 : lift.y), x: b0.x + (cfg.textScale ? 0 : lift.x), transformOrigin: "50% 50%" }, { opacity: own(el), scale: 1, x: b0.x, y: b0.y, duration: Math.min(0.6, dur), ease: cfg.ease, immediateRender: true }, t); return; }
          var raw = m[0], target = parseFloat(raw.replace(/,/g, ""));
          var decimals = (raw.split(".")[1] || "").length, grouped = raw.indexOf(",") >= 0;
          var prefix = text.slice(0, m.index), suffix = text.slice(m.index + raw.length);
          // The number as a reader writes it: no zero padding, no width padding ("099%" and "0,000+" read as an odometer, not a quantity).
          function fmt(v) { var q = Math.pow(10, decimals), s2 = ((v < 0 ? Math.ceil(v * q - 1e-9) : Math.floor(v * q + 1e-9)) / q).toFixed(decimals);   // (toward zero: a count never shows its value before it lands)
            if (grouped) { var pp = s2.split("."); pp[0] = pp[0].replace(/\B(?=(\d{3})+(?!\d))/g, ","); s2 = pp.join("."); } return s2; }
          // A different string is a different box: "0%" is narrower than "73%", and "67%" can be wider
          // (digits are not all one width). If any string the count may show would shift something
          // else on the slide (a title beside the number, a unit, a centred row), the box is held
          // at its final width while it counts and the digits run inside it; if even that moves a
          // neighbour, the number does not count — it arrives at its value.
          // Tabular figures while it counts (H3), when the font has them: every digit one width, so the
          // number does not jitter as its digits change. Off again when it lands: the static end state.
          var tnum = tabularFigures(el), wasTnum = el.style.fontVariantNumeric;
          var before = layoutProbe(el), keep = null, counts = true, HOLD = ["display", "width", "minWidth", "maxWidth", "whiteSpace"], was = {};
          HOLD.forEach(function (k) { was[k] = el.style[k]; });
          var put = function (st) { HOLD.forEach(function (k) { el.style[k] = st[k]; }); };
          var finalW = el.getBoundingClientRect().width / unitPx(el).x;
          if (tnum) el.style.fontVariantNumeric = "tabular-nums";     // (the strings it may show are measured as they will be drawn)
          var tries = [prefix + fmt(0) + suffix].concat(["0", "4", "6", "8"].map(function (dg) { return prefix + raw.replace(/\d/g, dg) + suffix; }));
          var shifts = function () { return tries.some(function (str) { el.textContent = str; return !sameLayout(before, layoutProbe(el)); }); };
          if (shifts()) {
            var rg0 = document.createRange(); el.textContent = text; rg0.selectNodeContents(el);
            keep = { display: getComputedStyle(el).display === "inline" ? "inline-block" : was.display, width: finalW + "px", minWidth: finalW + "px", maxWidth: finalW + "px",
                     whiteSpace: rg0.getClientRects().length <= 1 ? "nowrap" : was.whiteSpace };
            put(keep);
            if (shifts()) counts = false;
            put(was);
          }
          el.textContent = text;
          if (tnum) el.style.fontVariantNumeric = wasTnum;
          if (counts) {
            // Written by the tween's own setter, never by onUpdate: a seek with suppressEvents (the
            // harness, a filmstrip, ?t=) renders the tween and therefore the digits, forward or back.
            // At the tween's end the original string is back verbatim and the width hold is gone.
            // The count LANDS (H3): it steps through landingSteps() — uneven, shrinking steps, the
            // last few barely moving — over COUNT_S, on a linear clock: the step shown is a function
            // of the tween's time, never of the frames that happened to be drawn.
            var shown = text, cur = 1, proxy = {}, steps = landingSteps(target), ct = Math.min(beat.point ? COUNT_POINT_S : COUNT_S[1], Math.max(COUNT_S[0], cdur));
            Object.defineProperty(proxy, "v", { get: function () { return cur; }, set: function (v) {
              cur = v;
              var done = v >= 1, str = done ? text : prefix + fmt(target * landedShare(steps, v)) + suffix;
              if (str !== shown) { el.textContent = str; shown = str; }
              if (keep) put(done ? was : keep);
              if (tnum) el.style.fontVariantNumeric = done ? wasTnum : "tabular-nums";
            } });
            tl.fromTo(proxy, { v: 0 }, { v: 1, duration: ct, ease: "none", immediateRender: true }, t);
          }
          if (cfg.textScale) tl.fromTo(el, { opacity: 0, scale: 0.55, transformOrigin: "0% 100%" }, { opacity: own(el), scale: 1, duration: cdur, ease: cfg.ease, immediateRender: true }, t);
          else tl.fromTo(el, { opacity: 0, y: b0.y + lift.y, x: b0.x + lift.x }, { opacity: own(el), y: b0.y, x: b0.x, duration: Math.min(0.5, cdur), ease: cfg.ease, immediateRender: true }, t);
        });
        break;

      // ── charts (choreograph plans a marked chart frame → marks → value labels → annotation) ──
      case "grow-bar":   // a bar rises from the edge it stands on: its height (or width), never a scale
        growBar(tl, els, when, dur, beat.ease || cfg.ease, beat.origin, own, beat.geo); break;
      case "trace":      // a line draws along its path; an annotation's stroke is drawn the same way
        if (beat.by === "x") { traceAlongX(gsap, tl, els, when, dur, beat.ease || cfg.move, own, beat.events, beat._events); break; }   // a trend line drawn along time (H2)
        strokeReveal(tl, markSpines(els), when, dur, beat.ease || cfg.move, own); break;
      case "sweep":      // a donut segment sweeps round from where it starts, and settles
        if (beat.ring && Array.isArray(beat.geo)) { sweepRing(tl, els, at, dur, beat.ease || cfg.ease, beat.geo); break; }
        if (beat.geo) { els.forEach(function (el, i) { var g = Array.isArray(beat.geo) ? beat.geo[i] : beat.geo;
          if (g && g.t === "sector") sweepDrawn(tl, el, when(i), dur, beat.ease || cfg.ease, g, own);
          else strokeReveal(tl, [el], function () { return when(i); }, dur, beat.ease || cfg.ease, own); }); break; }
        strokeReveal(tl, els, when, dur, beat.ease || cfg.ease, own); break;

      // ── scene primitives (director-authored stories) ──
      case "enter-from": {   // arrive from off-canvas: the whole group travels together and settles
        var root = document.getElementById("slide"), rb = root.getBoundingClientRect(), sc = rb.width / 1920 || 1;
        // one distance for the whole beat: the group travels together (an icon <g> measured in its own
        // local units would otherwise move a fraction of the distance and arrive out of step)
        var froms = els.map(function (el) {
          // measured on screen against the SLIDE edge (an SVG may sit inside padding), then
          // converted to the element's own units (SVG user units or slide CSS px)
          var r = el.getBoundingClientRect(), k = sc;
          if (el.ownerSVGElement) { var vb = el.ownerSVGElement.viewBox.baseVal, sr = el.ownerSVGElement.getBoundingClientRect();
            k = vb && vb.width ? sr.width / vb.width : sc; }
          var px = beat.dir === "right" ? (rb.right - r.left) : beat.dir === "down" ? -(r.bottom - rb.top) : beat.dir === "up" ? (rb.bottom - r.top) : -(r.right - rb.left);
          return (px + (px < 0 ? -40 : 40) * sc) / (k || 1);
        });
        var farthest = froms.reduce(function (m, f) { return Math.abs(f) > Math.abs(m) ? f : m; }, 0);
        els.forEach(function (el, i) {
          var from = farthest;
          var vert = beat.dir === "up" || beat.dir === "down", b0 = base(gsap, el);
          var fromV = vert ? { x: b0.x, y: b0.y + from } : { x: b0.x + from, y: b0.y };
          var toV = vert ? { x: b0.x, y: b0.y } : { x: b0.x, y: b0.y };
          tl.fromTo(el, Object.assign({ opacity: own(el) }, fromV), Object.assign({ duration: dur, ease: beat.ease || cfg.ease, immediateRender: true }, toV), at + i * stagger);
        });
        break;
      }
      case "turn":       // a decorative shape turns to its rest about `origin` (2026-12): see turnTween()
        els.forEach(function (el, i) { turnTween(tl, el, when(i), dur, cfg.ease, +beat.fromDeg || 0, typeof beat.origin === "string" ? beat.origin : null,
                                                 beat.via === undefined ? null : +beat.via, cfg.move); });
        break;
      case "solidify":   // outline → solid (2026-12): see solidify()
        els.forEach(function (el, i) { solidify(gsap, tl, el, when(i), dur, ease, +beat.strokeWidth || 3); });
        break;
      case "morph-box":  // a box becomes another: position, size and corner radius by clip-path + translate, content wiped in (2026-12, H8): see morphBox()
        morphBox(gsap, tl, beat, cfg, els); break;
      case "morph":      // two states of a diagram or an equation, parts matched by data-k: moved, faded out, faded in (2026-12, H9): see keyMorph()
        keyMorph(gsap, tl, beat, cfg, els); break;
      case "write":      // the explain grammar (2026-12, H10): lines or strokes draw — see writeIn()
        writeIn(gsap, tl, beat, cfg, els); break;
      case "copy-to":    // the explain grammar: a translate-only copy flies to its counterpart and hands over — see copyTo()
        copyTo(gsap, tl, beat, cfg, els); break;
      case "circumscribe":   // the explain grammar: an accent outline is drawn round the element and taken off — see circumscribe()
        circumscribe(gsap, tl, beat, cfg, els); break;
      case "pulse":   // a visited node acknowledges: a scale pulse on a shape, a nudge on anything carrying text (no scale on text)
        if (!cfg.textScale) break;   // corporate / premium: a landed element never moves or blinks — the story reads through order
        els.forEach(function (el, i) {
          tl.to(el, { scale: +beat.scale || 1.1, transformOrigin: "50% 50%", duration: dur / 2, ease: cfg.ease }, when(i));
          tl.to(el, { scale: 1, duration: dur / 2, ease: cfg.move }, when(i) + dur / 2); }); break;
      case "travel": {  // a token born behind `sel` travels to each waypoint (curved legs), visits it, may leave a trace, then fades
        // Options: `visitEffect: "spring"` (onVisit elements spring into existence instead of fading);
        // `via` (waypoint indices the token passes THROUGH without stopping: no dwell, no
        // pulse, no trace); `curve: "ring"` (legs run round a hub in polar coordinates, so a tour of
        // a circular arrangement reads as going round the circle instead of bowing alternately);
        // `center` ([x, y] in SVG units; default: centroid of the stopping waypoints); `orbit`
        // ("inner" | "outer" | "through": the token touches each stop on its edge facing / away from
        // the hub instead of covering its centre and label).
        if (beat.token) { tokenTravel(gsap, tl, beat, at, cfg); break; }
        var src = els[0]; if (!src || !src.ownerSVGElement) break;
        var svg = src.ownerSVGElement;
        // `along`: ride an EXISTING path/line element from its start to its end (a drawn spoke, a
        // pipeline connector) instead of hopping between waypoints; `onVisit[0]` reveals at the end.
        if (beat.along) {
          var road = beat._along || resolve(beat.along)[0];
          if (road && road.getTotalLength && window.MotionPathPlugin) {
            var p0 = road.getPointAtLength(0);
            var tk = document.createElementNS("http://www.w3.org/2000/svg", "circle");
            tk.setAttribute("cx", p0.x); tk.setAttribute("cy", p0.y); tk.setAttribute("r", +beat.r || 10);
            tk.setAttribute("fill", beat.fill || src.getAttribute("fill") || "currentColor"); tk.setAttribute("data-motion-token", "");
            if (beat.stroke) { tk.setAttribute("stroke", beat.stroke); tk.setAttribute("stroke-width", "3"); }
            road.parentNode.insertBefore(tk, road.nextSibling); created.push(tk);
            var ta = at, ride = Math.max(0.3, +beat.dur || 0.8);
            tl.fromTo(tk, { scale: 0, opacity: 0, transformOrigin: "50% 50%" }, { scale: 1, opacity: 1, duration: 0.25, ease: cfg.ease, immediateRender: true }, ta);
            tl.to(tk, { motionPath: { path: roadPath(road), align: road, alignOrigin: [0.5, 0.5] }, duration: ride, ease: beat.ease || cfg.move }, ta + 0.25);
            ta += 0.25 + ride;
            (beat._visits || (Array.isArray(beat.onVisit) ? beat.onVisit.map(function (v) { return v ? resolve(v) : null; }) : [])).forEach(function (v) {
              (v || []).forEach(function (el) { remember(el);
                // an icon placed and sized by its own transform (translate(…) scale(…)) arrives by opacity
                // alone: a scale or a y on it is written through GSAP's transform model, which dropped its
                // native scale (2026-12-14: a station icon sprang in at half its size and the timeline
                // ended there)
                if (beat.visitEffect === "spring" && lockedTransform(el)) tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: 0.4, ease: cfg.ease, immediateRender: true }, ta - 0.05);
                else if (beat.visitEffect === "spring" && cfg.textScale) tl.fromTo(el, { opacity: 0, scale: 0.3, transformOrigin: "50% 50%" }, { opacity: own(el), scale: 1, duration: 0.4, ease: cfg.ease, immediateRender: true }, ta - 0.05);
                else if (beat.visitEffect === "spring") tl.fromTo(el, { opacity: 0, y: "+=10" }, { opacity: own(el), y: "-=10", duration: 0.4, ease: cfg.ease, immediateRender: true }, ta - 0.05);
                else tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: 0.35, ease: cfg.ease, immediateRender: true }, ta); }); });
            if (beat.end !== "stay") tl.to(tk, { opacity: 0, scale: 0.6, duration: 0.3, ease: "power2.in" }, ta + 0.1);
            return n;
          }
        }
        var centerOf = function (el) { if (el.tagName.toLowerCase() === "circle") return { x: +el.getAttribute("cx"), y: +el.getAttribute("cy") };
          var bb = el.getBBox(); return { x: bb.x + bb.width / 2, y: bb.y + bb.height / 2 }; };
        var radiusOf = function (el) { if (el.tagName.toLowerCase() === "circle") return +el.getAttribute("r") || 0;
          var bb = el.getBBox(); return Math.min(bb.width, bb.height) / 2; };
        var start = centerOf(src);
        var via = Array.isArray(beat.via) ? beat.via.map(Number) : [];
        var wps = [];
        (beat._wps || (beat.waypoints || []).map(function (w) { return w ? resolve(w)[0] : null; })).forEach(function (el, k) { if (el) wps.push({ el: el, k: k, via: via.indexOf(k) >= 0 }); });
        if (!wps.length) break;
        var ring = beat.curve === "ring", hub = null;
        if (ring || (beat.orbit && beat.orbit !== "through")) {
          if (Array.isArray(beat.center) && beat.center.length === 2) hub = { x: +beat.center[0], y: +beat.center[1] };
          else { var real = wps.filter(function (w) { return !w.via; }); if (!real.length) real = wps;
            var sx = 0, sy = 0; real.forEach(function (w) { var c0 = centerOf(w.el); sx += c0.x; sy += c0.y; });
            hub = { x: sx / real.length, y: sy / real.length }; }
        }
        var pointOf = function (w) { var c0 = centerOf(w.el);
          if (!hub || w.via || !beat.orbit || beat.orbit === "through") return c0;
          var ux = c0.x - hub.x, uy = c0.y - hub.y, U = Math.hypot(ux, uy) || 1, rr = radiusOf(w.el) * (beat.orbit === "inner" ? -1 : 1);
          return { x: c0.x + ux / U * rr, y: c0.y + uy / U * rr }; };
        // (A8, 2026-12) a deeper lap (choreograph's `repeat-deeper`): the same route drawn toward the hub
        // by `inset` (0.3–0.95) — every point, the start too, at hub + (p − hub) · inset — by a smaller
        // token that touches no stop (no acknowledgement, no trace): the stops were met on the first lap
        var inset = +beat.inset > 0 && +beat.inset < 1 ? Math.max(0.3, Math.min(0.95, +beat.inset)) : 1;
        if (inset < 1) {
          if (!hub) { var real2 = wps.filter(function (w) { return !w.via; }); if (!real2.length) real2 = wps;
            var hx = 0, hy = 0; real2.forEach(function (w) { var c1 = centerOf(w.el); hx += c1.x; hy += c1.y; });
            hub = { x: hx / real2.length, y: hy / real2.length }; }
          var inward = function (p) { return { x: hub.x + (p.x - hub.x) * inset, y: hub.y + (p.y - hub.y) * inset }; };
          var pointOf0 = pointOf;
          pointOf = function (w) { return inward(pointOf0(w)); };
          start = inward(start);
        }
        // the points of one leg, a (excluded) → b (included)
        var segment = function (a, b2, legNo) {
          if (ring) {
            var a0 = Math.atan2(a.y - hub.y, a.x - hub.x), a1 = Math.atan2(b2.y - hub.y, b2.x - hub.x);
            var r0 = Math.hypot(a.x - hub.x, a.y - hub.y), r1 = Math.hypot(b2.x - hub.x, b2.y - hub.y), da = a1 - a0;
            while (da > Math.PI) da -= 2 * Math.PI; while (da < -Math.PI) da += 2 * Math.PI;
            var ns = Math.max(2, Math.ceil(Math.abs(da) / (Math.PI / 18))), pts = [];
            for (var q = 1; q <= ns; q++) { var f = q / ns, an = a0 + da * f, rq = r0 + (r1 - r0) * f; pts.push({ x: hub.x + Math.cos(an) * rq, y: hub.y + Math.sin(an) * rq }); }
            return pts;
          }
          // an arc, not a straight line: bow the leg perpendicular to its direction (Disney: arcs)
          var vx = b2.x - a.x, vy = b2.y - a.y, L = Math.hypot(vx, vy) || 1, bow = Math.min(60, L * 0.18) * (legNo % 2 ? -1 : 1);
          return [{ x: (a.x + b2.x) / 2 - vy / L * bow, y: (a.y + b2.y) / 2 + vx / L * bow }, b2];
        };
        var token = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        token.setAttribute("cx", start.x); token.setAttribute("cy", start.y); token.setAttribute("r", (+beat.r || Math.max(8, (+src.getAttribute("r") || 40) * 0.4)) * Math.max(0.6, inset));
        var fill = beat.fill || src.getAttribute("fill") || "currentColor";
        token.setAttribute("fill", fill); token.setAttribute("data-motion-token", "");
        if (beat.stroke) { token.setAttribute("stroke", beat.stroke); token.setAttribute("stroke-width", "3"); }
        src.parentNode.insertBefore(token, src);          // born BEHIND the source
        created.push(token);
        var t = at, leg = Math.max(0.25, +beat.leg || 0.55), dwell = Math.max(0, +beat.dwell || 0.3);
        tl.fromTo(token, { scale: 0, opacity: 0, transformOrigin: "50% 50%" }, { scale: 1, opacity: 1, duration: 0.35, ease: cfg.ease, immediateRender: true }, t);
        t += 0.4;
        var from = start, cur = start, pts = [], segs = 0, legNo = 0;
        wps.forEach(function (w, idx) {
          var c = pointOf(w);
          pts = pts.concat(segment(cur, c, legNo)); segs += 1; cur = c;
          if (w.via && idx < wps.length - 1) return;      // pass through: the next stop continues the same motion
          var rel = [{ x: from.x - start.x, y: from.y - start.y }].concat(pts.map(function (p) { return { x: p.x - start.x, y: p.y - start.y }; }));
          var d = legOf(beat, legNo, leg * (1 + 0.6 * (segs - 1)));
          if (window.MotionPathPlugin) {
            tl.to(token, { motionPath: { path: rel, curviness: ring ? 1 : 1.25 }, duration: d, ease: cfg.move }, t);
          } else if (rel.length === 3) {
            tl.to(token, { keyframes: [{ x: rel[1].x, y: rel[1].y, duration: d / 2, ease: "power1.in" }, { x: rel[2].x, y: rel[2].y, duration: d / 2, ease: "power1.out" }] }, t);
          } else {
            tl.to(token, { keyframes: rel.slice(1).map(function (p) { return { x: p.x, y: p.y, duration: d / (rel.length - 1), ease: "none" }; }) }, t);
          }
          t += d; legNo += 1; pts = []; segs = 0; from = c;
          if (w.via) return;
          // the visit: the island acknowledges, a trace stays behind
          var stop = w.el, springIn = beat.visitEffect === "spring";
          remember(stop);
          if (!springIn && inset === 1) {   // with visitEffect "spring" the reveal itself is the acknowledgement (a deeper lap touches no stop)
            if (cfg.textScale) { tl.to(stop, { scale: 1.08, transformOrigin: "50% 50%", duration: 0.16, ease: cfg.ease }, t - 0.05); tl.to(stop, { scale: 1, duration: 0.22, ease: cfg.move }, t + 0.11); }
            // (where nothing may scale, the visit is acknowledged by the trace it leaves, nothing more)
          }
          if (beat.trail !== false) {
            var mark = document.createElementNS("http://www.w3.org/2000/svg", "circle");
            mark.setAttribute("cx", c.x); mark.setAttribute("cy", c.y); mark.setAttribute("r", Math.max(4, (+token.getAttribute("r")) * 0.45));
            mark.setAttribute("fill", fill); mark.setAttribute("data-motion-token", "");
            if (beat.stroke) { mark.setAttribute("stroke", beat.stroke); mark.setAttribute("stroke-width", "2"); }
            svg.appendChild(mark); created.push(mark);
            tl.fromTo(mark, { opacity: 0, scale: 0.4, transformOrigin: "50% 50%" }, { opacity: +beat.trailOpacity || 0.55, scale: 1, duration: 0.3, ease: cfg.ease, immediateRender: true }, t);
          }
          var visits = beat._visits || (Array.isArray(beat.onVisit) ? beat.onVisit.map(function (v) { return v ? resolve(v) : null; }) : []);
          if (visits[w.k] && visits[w.k].length) {
            // what the visit brings into existence; hidden from build (immediateRender) until the token reaches it.
            // visitEffect "spring": scale 0.3 → 1 with the fade, power3.out — the token leaves the node behind.
            visits[w.k].forEach(function (el) { remember(el); var o = own(el);
              if (springIn && lockedTransform(el)) tl.fromTo(el, { opacity: 0 }, { opacity: o, duration: 0.4, ease: cfg.ease, immediateRender: true }, t - 0.05);   // (its own transform: opacity alone, as above)
              else if (springIn) { var b1 = base(gsap, el);
                if (cfg.textScale) tl.fromTo(el, { opacity: 0, scale: 0.3, x: b1.x, y: b1.y, transformOrigin: "50% 50%" }, { opacity: o, scale: 1, x: b1.x, y: b1.y, duration: 0.4, ease: cfg.ease, immediateRender: true }, t - 0.05);
                else tl.fromTo(el, { opacity: 0, x: b1.x, y: b1.y + 10 }, { opacity: o, x: b1.x, y: b1.y, duration: 0.4, ease: cfg.ease, immediateRender: true }, t - 0.05);
              } else tl.fromTo(el, { opacity: 0 }, { opacity: o, duration: 0.35, ease: cfg.ease, immediateRender: true }, t + 0.05); });
          }
          t += dwell;
        });
        if (beat.end !== "stay") tl.to(token, { opacity: 0, scale: 0.6, duration: 0.4, ease: "power2.in" }, t);
        break;
      }

      case "spotlight": {  // word spotlight: the frame travels the sentence word by word to the emphasised word and stays there
        // The frame ([data-spotlight-frame]) is a child of the emphasised word in the static DOM, so it rests
        // at its final place with no geometry written by hand; its pieces ([data-bracket="l"|"r"] corner
        // brackets, or one [data-bracket="u"] underline) are translated — the underline, a shape, is also
        // stretched; no text is ever scaled. One pass, no loop: it stops on the word and stays.
        // `stops` (2026-12): a number — at most that many words on the way, evenly spaced (5) — or the
        // stops themselves, in order: each a word of the sentence before the emphasised one ("dive"),
        // or {word, hold}: the frame rests `hold` seconds on it before it moves on. The holds come out
        // of the beat's own duration (choreograph.py makes it long enough); every leg is placed at a
        // fixed time, so a seek lands on the same frame as the play.
        var rootS = document.getElementById("slide"), kS = (rootS.getBoundingClientRect().width / 1920) || 1;
        els.forEach(function (fr, i) {
          var word = fr.parentElement, sent = beat._along || (beat.along ? resolve(beat.along)[0] : null) || fr.closest("[data-spotlight]") || (word && word.parentElement);
          var pieces = [].slice.call(fr.querySelectorAll("[data-bracket]"));
          if (!word || !sent || !pieces.length) { tl.fromTo(fr, { opacity: 0 }, { opacity: own(fr), duration: dur, ease: ease, immediateRender: true }, when(i)); return; }
          var wr = word.getBoundingClientRect(), stops = [], words = [], walker = document.createTreeWalker(sent, NodeFilter.SHOW_TEXT, null);
          while (walker.nextNode()) {
            var tnS = walker.currentNode; if (word.contains(tnS)) break;
            var reS = /\S+/g, mS; while ((mS = reS.exec(tnS.textContent))) { var rgS = document.createRange(); rgS.setStart(tnS, mS.index); rgS.setEnd(tnS, mS.index + mS[0].length);
              var rS = rgS.getBoundingClientRect(); if (rS.width > 1) { stops.push(rS); words.push(mS[0]); } }
          }
          var holds = [];
          if (Array.isArray(beat.stops)) {    // named stops, in order, each found after the one before
            var norm = function (w) { return String(w || "").toLowerCase().replace(/[^\p{L}\p{N}'-]+/gu, ""); };
            var named = [], from = 0;
            beat.stops.forEach(function (st) {
              var w = norm(st && typeof st === "object" ? st.word : st), h = st && typeof st === "object" ? Math.max(0, +st.hold || 0) : 0;
              for (var q = from; w && q < words.length; q++) if (norm(words[q]) === w) { named.push(stops[q]); holds.push(h); from = q + 1; return; }
            });
            stops = named;
          } else {
            var maxStops = Math.max(1, +beat.stops || 5);   // a long sentence: the frame touches a few words on the way, not every one
            if (stops.length > maxStops) { var pick = []; for (var q = 0; q < maxStops; q++) pick.push(stops[Math.round(q * (stops.length - 1) / Math.max(1, maxStops - 1))]); stops = pick; }
          }
          var holdSum = holds.reduce(function (a, b) { return a + b; }, 0), held = function (s) { var h = 0; for (var j = 0; j < s; j++) h += holds[j] || 0; return h; };
          var at0 = when(i), legs = stops.length, leg = legs ? Math.max(0.12, (dur - 0.2 - holdSum) / (legs + 1)) : 0;
          var off = function (r, p) {   // the piece's offset from its resting place when the frame sits on box r
            var side = p.getAttribute("data-bracket");
            var dx = side === "r" ? (r.right - wr.right) : (r.left - wr.left), dy = side === "u" ? (r.bottom - wr.bottom) : (r.top - wr.top);
            var o = { x: dx / kS, y: dy / kS };
            if (side === "u") { o.scaleX = Math.max(0.05, r.width / Math.max(1, wr.width)); o.transformOrigin = "0% 50%"; }   // the underline is a shape: it may stretch
            return o; };
          pieces.forEach(function (p) { remember(p); });
          tl.fromTo(fr, { opacity: 0 }, { opacity: own(fr), duration: 0.2, ease: "power1.out", immediateRender: true }, at0);
          pieces.forEach(function (p) {
            if (!legs) return;
            var first = off(stops[0], p), rest0 = { x: 0, y: 0 }; if (first.scaleX !== undefined) rest0.scaleX = 1;
            tl.fromTo(p, first, Object.assign({}, first, { duration: 0.2, immediateRender: true }), at0);
            for (var s = 1; s <= legs; s++) {
              var to = s < legs ? off(stops[s], p) : rest0;
              tl.to(p, Object.assign({}, to, { duration: leg * 0.8, ease: cfg.move }), at0 + 0.2 + (s - 1) * leg + held(s));
            }
          });
        });
        break;
      }

      case "outline-fill": {  // premium titles only: the glyph outlines draw left to right, then the fill wipes in; the end state is ordinary filled text
        els.forEach(function (el, i) {
          var cs = getComputedStyle(el), t0 = when(i);
          var plain = el.children.length === 0 && !el.ownerSVGElement && (el.textContent || "").trim() &&
                      cs.backgroundImage === "none" && /rgba?\(/.test(cs.color) && /^(transparent|rgba\(0, 0, 0, 0\))$/.test(cs.backgroundColor);
          if (spec.language !== "premium" || !plain) {   // any other personality, or a title with spans / a background of its own
            var b0 = base(gsap, el); tl.fromTo(el, { opacity: 0, y: b0.y + dist }, { opacity: own(el), y: b0.y, duration: dur, ease: ease, immediateRender: true }, t0); return;
          }
          var ink = cs.color, sw = Math.max(1, Math.round(parseFloat(cs.fontSize) / 40));
          var draw = Math.max(0.35, dur * 0.55), fill = Math.max(0.35, dur * 0.6);
          var still = { WebkitTextStrokeWidth: cs.webkitTextStrokeWidth || "0px", WebkitTextStrokeColor: cs.webkitTextStrokeColor || ink,
                        WebkitTextFillColor: cs.webkitTextFillColor || ink, backgroundImage: "none", backgroundClip: cs.backgroundClip || "border-box",
                        WebkitBackgroundClip: cs.webkitBackgroundClip || "border-box", backgroundSize: cs.backgroundSize, backgroundPosition: cs.backgroundPosition,
                        clipPath: cs.clipPath || "none" };
          var drawn = { WebkitTextStrokeWidth: sw + "px", WebkitTextStrokeColor: ink, WebkitTextFillColor: "transparent",
                        backgroundImage: "linear-gradient(90deg, " + ink + " 0%, " + ink + " 50%, transparent 50%, transparent 100%)",
                        backgroundSize: "200% 100%", backgroundPosition: "100% 0%", backgroundClip: "text", WebkitBackgroundClip: "text" };
          tl.set(el, drawn, 0);
          tl.fromTo(el, { clipPath: "inset(-20% 100% -20% -20%)" }, { clipPath: "inset(-20% -20% -20% -20%)", duration: draw, ease: cfg.ease, immediateRender: true }, t0);
          tl.fromTo(el, { backgroundPosition: "100% 0%" }, { backgroundPosition: "0% 0%", duration: fill, ease: cfg.move, immediateRender: false }, t0 + draw * 0.8);
          tl.fromTo(el, { WebkitTextStrokeWidth: sw + "px" }, { WebkitTextStrokeWidth: "0px", duration: fill * 0.5, ease: cfg.move, immediateRender: false }, t0 + draw * 0.8 + fill * 0.5);
          tl.set(el, still, t0 + draw * 0.8 + fill);   // ordinary filled text again before the entrance ends; the snapshot restore removes the inline styles
        });
        break;
      }

      // ── emphasis (the last beat) ──
      // The point is made FROM THE LANDED STATE: two `to` tweens (out, then back to rest). A fromTo
      // here re-applied its from-state to an element that had already landed and animated it back —
      // the "jumps up / shakes / zooms at the end" Roman saw on nine slides (2026-10-10). Never a
      // from-state on an emphasis.
      case "lift": case "settle": case "pop":
        // corporate / premium (textScale off): NO gesture — the point is made by order and stillness
        // (the choreographer lands the focal element last, after a hold). Any movement of a landed
        // element reads as a shake (Roman, 2026-10-10, nine slides). The nudge stays for personalities
        // that allow text to scale.
        if (cfg.textScale) els.forEach(function (el, i) { nudge(gsap, tl, el, when(i), dur, cfg, beat.effect === "settle" ? 4 : 6); }); break;
      case "focus-pull": { // depth of field: everything already on stage blurs and dims for a beat while the focal element(s) stay sharp, then refocuses
        if (!els.length) break;
        var isFocal = function (e) { return els.some(function (f) { return e === f || e.contains(f) || f.contains(e); }); };
        var ctx = [];
        originals.forEach(function (o) { var e = o.el; if (isFocal(e) || e.tagName === "SPAN" && e.style.display === "inline-block") return; if (ctx.indexOf(e) < 0) ctx.push(e); });
        ctx = ctx.filter(function (e) { return !ctx.some(function (o) { return o !== e && o.contains(e); }); });   // outermost only
        if (!cfg.blur || spec.focusPull === "off") {   // no defocus allowed: the point is made by order and stillness (a nudge only where text may scale)
          if (cfg.textScale) els.forEach(function (el, i) { nudge(gsap, tl, el, when(i), dur, cfg, 6); });
          break;
        }
        var hold = Math.max(0.5, dur), fpBlur = Math.min(BLUR_MAX, Math.max(1.5, (+beat.blur || 5) * cfg.blur)), dim = 1 - (1 - (+beat.dim || 0.55)) * cfg.blur;
        // dim through the filter, not the opacity property: an element still in an earlier beat's
        // from-state at build time (opacity 0) would otherwise "refocus" to invisible
        ctx.forEach(function (e) {
          tl.fromTo(e, { filter: "blur(0px) opacity(1)" }, { filter: "blur(" + fpBlur + "px) opacity(" + dim + ")", duration: 0.45, ease: cfg.move, immediateRender: false }, at);
          tl.to(e, { filter: "blur(0px) opacity(1)", duration: 0.6, ease: cfg.ease }, at + 0.45 + hold); });
        // scene scaffolding (tokens, trail marks) is not part of the resting slide: it dissolves with the pull
        created.forEach(function (n) { tl.to(n, { opacity: 0, duration: 0.45, ease: cfg.move }, at); });
        break;
      }
      default:
        els.forEach(function (el, i) { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: ease, immediateRender: true }, when(i)); });
    }
    return n;
  }

  // ── morphs (2026-12, H8–H12) ──────────────────────────────────────────────
  // One thing becoming another, the safe way: nothing is ever transform-scaled. A BOX changes its
  // position, size and corner radius through a clip-path inset (round r) plus a translate; what it
  // holds is laid out at each state's real size and wiped or faded in, never stretched. Every frame
  // is written by ONE proxy tween's setter from the authored styles (putStyle first, then the
  // frame), so it is a function of the timeline's time, and at v = 1 every touched element carries
  // its authored attributes again: the end state is the static DOM before the restore runs. The
  // state BEFORE (`src`) is authored hidden (visibility: hidden), so the static slide — the
  // export, the PDF, QA — shows the state after, and only motion shows the change.
  var MORPH_SHOW_S = 0.3, MORPH_BOX = 0.75, MORPH_IN = 0.6, MORPH_OUT = 0.25;
  function span01(t, a, b) { return b <= a ? (t >= b ? 1 : 0) : Math.max(0, Math.min(1, (t - a) / (b - a))); }
  function mixN(a, b, u) { return a + (b - a) * u; }
  function r3(v) { return Math.round(v * 1000) / 1000; }
  function restBox(el) {           // an element's border box in slide px, on the resting slide
    var sl = document.getElementById("slide"); if (!sl || !el) return null;
    var sr = sl.getBoundingClientRect(), k = slideScale(), r = el.getBoundingClientRect();
    return { x: (r.left - sr.left) / k, y: (r.top - sr.top) / k, w: r.width / k, h: r.height / k };
  }
  function cornerOf(el, box) { var v = getComputedStyle(el).borderTopLeftRadius || "0", n = parseFloat(v) || 0; return /%/.test(v) ? n / 100 * Math.min(box.w, box.h) : n; }
  // A colour read from an element's computed style, as [r, g, b, a]; null when it is not one.
  function rgbaOf(c) {
    var m = /rgba?\(([^)]+)\)/.exec(c || ""); if (!m) return null;
    var p = m[1].split(/[\s,/]+/).filter(Boolean).map(parseFloat);
    return p.length >= 3 ? [p[0], p[1], p[2], p.length > 3 ? p[3] : 1] : null;
  }
  // Between two colours the pack painted (both read from the elements, never a literal): a channel
  // mix; where one side has no paint, the other's hue with the alpha mixed — never a grey in between.
  function mixColour(a, b, u) {
    var ca = rgbaOf(a), cb = rgbaOf(b); if (!ca || !cb) return u < 0.5 ? a : b;
    if (ca[3] < 0.02) ca = [cb[0], cb[1], cb[2], 0];
    if (cb[3] < 0.02) cb = [ca[0], ca[1], ca[2], 0];
    var c = [0, 1, 2].map(function (i) { return Math.round(mixN(ca[i], cb[i], u)); });
    return "rgba(" + c.join(", ") + ", " + r3(mixN(ca[3], cb[3], u)) + ")";
  }
  function hiddenAtRest(el) { return !!el && getComputedStyle(el).visibility === "hidden"; }
  // The morph box: a childless block in #slide, above the slide's content, as large as the larger of
  // the two states; only the clip's window of it shows.
  function morphShell(B, W, H, mark) {
    var shell = document.createElement("div");
    shell.setAttribute("data-motion-morph", mark || ""); shell.setAttribute("aria-hidden", "true");
    var st = shell.style;
    st.position = "absolute"; st.margin = "0"; st.padding = "0"; st.border = "0"; st.boxSizing = "border-box"; st.zIndex = "40"; st.pointerEvents = "none";
    st.left = B.x + "px"; st.top = B.y + "px"; st.width = W + "px"; st.height = H + "px"; st.visibility = "hidden";
    return shell;
  }
  function shellOff(shell) {       // not on show: every property a frame writes is cleared, so a seek back from any time is the same frame
    var st = shell.style; st.visibility = "hidden"; st.transform = ""; st.clipPath = ""; st.backgroundColor = ""; st.opacity = "";
  }
  // One frame of a box between state A and state B (p: 0 = A, 1 = B) laid over B's place: translate
  // and clip only. `wipe` (0–1) opens it from the left edge — the content under it is revealed.
  function shellFrame(shell, A, B, W, H, rA, rB, cA, cB, p, wipe, alpha) {
    var R = { x: mixN(A.x, B.x, p), y: mixN(A.y, B.y, p), w: mixN(A.w, B.w, p), h: mixN(A.h, B.h, p) }, r = mixN(rA, rB, p);
    var pos = { x: R.x - B.x, y: R.y - B.y };
    var frame = { transform: "translate(" + r3(pos.x) + "px, " + r3(pos.y) + "px)",
                  clipPath: "inset(0px " + r3(W - R.w) + "px " + r3(H - R.h) + "px " + r3(R.w * wipe) + "px round " + r3(r) + "px)",
                  backgroundColor: mixColour(cA, cB, p), opacity: String(r3(alpha)), visibility: alpha > 0 && wipe < 1 ? "visible" : "hidden" };
    Object.keys(frame).forEach(function (k) { shell.style[k] = frame[k]; });
  }
  function prepareMorphs() {
    spec.beats.forEach(function (b) {
      if (b.effect === "morph") { prepareKeyMorph(b); return; }
      if (b.effect === "write") { prepareWrite(b); return; }
      if (b.effect === "copy-to") { prepareCopy(b); return; }
      if (b.effect === "circumscribe") { prepareCircle(b); return; }
      if (b.effect !== "morph-box") return;
      var a = b.src !== undefined ? resolve(b.src)[0] || null : null, to = (b._els || [])[0];
      b._src = a;
      b._morph = a && to ? { a: restBox(a), b: restBox(to), rA: 0, rB: 0, cA: getComputedStyle(a).backgroundColor, cB: getComputedStyle(to).backgroundColor,
                             before: hiddenAtRest(a), aStyle: a.getAttribute("style"), bStyle: to.getAttribute("style") } : null;
      if (b._morph) { b._morph.rA = cornerOf(a, b._morph.a); b._morph.rB = cornerOf(to, b._morph.b); }
    });
  }
  // morph-box on one slide: `src` (state A, authored hidden) comes in and rests `hold` seconds, then
  // becomes the box of `sel` (state B): over the first 25 % of the change the box fills in over A —
  // A's content goes under it — and A is put away; the box travels and resizes (0–75 %, the move
  // ease); B is shown under it from 60 % and the box opens from its left edge (`contentIn`: "wipe")
  // or fades ("fade") until B stands alone. A `src` that is not hidden at rest is no state before:
  // B arrives by a fade (choreograph.py refuses such a beat by name).
  function morphBox(gsap, tl, beat, cfg, els) {
    var to = els[0], m = beat._morph, a = beat._src, at = Math.max(0, +beat.at || 0), dur = Math.max(0.2, +beat.dur || 0.6);
    var oB = parseFloat(getComputedStyle(to).opacity); if (isNaN(oB)) oB = 1;
    if (!m || !a || !m.before) { tl.fromTo(to, { opacity: 0 }, { opacity: oB, duration: dur, ease: cfg.ease, immediateRender: true }, at); return; }
    remember(a); remember(to);
    var slide = document.getElementById("slide"), A = m.a, B = m.b, W = Math.max(A.w, B.w), H = Math.max(A.h, B.h);
    var shell = morphShell(B, W, H, beat.id); slide.appendChild(shell); created.push(shell);
    var hold = typeof beat.hold === "number" ? Math.max(0, beat.hold) : 0.6, m0 = MORPH_SHOW_S + hold, total = m0 + dur;
    var move = gsap.parseEase(cfg.move) || function (u) { return u; }, ein = gsap.parseEase(cfg.ease) || function (u) { return u; };
    var wipe = beat.contentIn !== "fade";
    proxyTween(tl, at, total, "none", function (v) {
      putStyle({ el: a, style: m.aStyle }); putStyle({ el: to, style: m.bStyle });
      if (v >= 1) { shellOff(shell); return; }
      var t = v * total, u = span01(t, m0, total);
      if (t < m0) {               // state A comes in and rests; B is not there yet
        a.style.visibility = "visible"; a.style.opacity = String(r3(ein(span01(t, 0, MORPH_SHOW_S))));
        to.style.opacity = "0"; shellOff(shell); return;
      }
      if (u < MORPH_OUT) a.style.visibility = "visible";            // A under the box while it fills in
      var p = move(span01(u, 0, MORPH_BOX)), c = ein(span01(u, MORPH_IN, 1));
      if (c <= 0) to.style.opacity = "0";
      shellFrame(shell, A, B, W, H, m.rA, m.rB, m.cA, m.cB, p, wipe ? c : 0, span01(u, 0, MORPH_OUT) * (wipe ? 1 : 1 - c));
    });
  }
  // morph-box across the cut (a carried pair marked data-carry-morph, or a scene's morph-box with
  // `carry`): the carry handshake as for any carried element, but the traveller is the box — from
  // the element's box on the slide being left (mv.morph.a, its fill and corner) to its box here —
  // and the element itself is shown under it once the box is in place and whatever owns it has
  // landed (`flip`), while the box opens from its left edge. Content is never resized: the old
  // one leaves with its stage, the new one is laid out at its own size and wiped in.
  function addMorphTraveller(st, mv, at, flip) {
    var el = liveEl(mv), slide = document.getElementById("slide"), g = mv.morph;
    if (!el || !slide || !g || !Array.isArray(g.a) || !Array.isArray(g.b)) return false;
    var A = { x: g.a[0], y: g.a[1], w: g.a[2], h: g.a[3] }, B = { x: g.b[0], y: g.b[1], w: g.b[2], h: g.b[3] }, W = Math.max(A.w, B.w), H = Math.max(A.h, B.h);
    var r = Array.isArray(g.r) ? g.r : [0, 0], c = Array.isArray(g.bg) ? g.bg : ["", ""], easeName = (spec.easing && spec.easing.move) || "power2.inOut";
    var move = window.gsap.parseEase(easeName) || function (u) { return u; };
    var shell = morphShell(B, W, H, mv.id); shell.setAttribute("data-motion-standin", mv.id || "");
    slide.appendChild(shell); st.clones.push(shell);
    var rule = document.createElement("style");
    rule.setAttribute("data-motion-carry", "");
    rule.textContent = '#slide [data-carry="' + String(mv.id).replace(/["\\]/g, "\\$&") + '"]{visibility:hidden !important}';
    (document.head || document.documentElement).appendChild(rule); st.rules.push(rule);
    var box = MOVE_S + 0.1, opens = Math.max(at + box, flip) - at, total = opens + 0.25, px = {}, cur = 0;
    Object.defineProperty(px, "v", { get: function () { return cur; }, set: function (v) { cur = v;
      var t = v * total, w = span01(t, opens, total);
      rule.disabled = t >= opens;
      if (v >= 1) { shellOff(shell); return; }
      shellFrame(shell, A, B, W, H, +r[0] || 0, +r[1] || 0, c[0], c[1], move(span01(t, 0, box)), w, 1);
    } });
    st.tl.fromTo(px, { v: 0 }, { v: 1, duration: total, ease: "none", immediateRender: true }, at);
    return { clone: shell, off: { x: A.x - B.x, y: A.y - B.y }, left: B.x, top: B.y, ease: easeName };
  }

  // ── a resize across the cut (2026-12-20, A9) ─────────────────────────────
  // An image, a shape, a chart frame or a card whose box changes size between the two slides (no
  // mark needed; a text element is refused by the planner). The traveller is the morph box: a
  // childless-looking shell moved by its LAYOUT position (left / top: it starts laid out exactly
  // where the element was on the slide being left, so it is painted on the same pixels) and
  // resized by a clip-path inset (round r) — never a transform, never a scale. Inside it, the
  // element laid out at each side's own size: the layout of the slide being left (a snapshot it
  // hands over at the cut, every computed style inlined, so it paints here as it painted there)
  // and this slide's own (a clone of the element). Both are centred in the box; the arriving one
  // fades in over the first 55 % of the move, the one left fades out over the last 55 %: the two
  // cross-fade, the glyphs of neither are resized. The box is at rest after moveS (capped by the
  // planner: at rest 0.75 s after the key press); at `flip` the element itself takes over.
  var SNAP_SKIP = /^(transition|animation|will-change|visibility|cursor|pointer-events|user-select|-webkit-user-|caret|scroll|view-transition|content-visibility|contain|container|anchor|position-|inset-area|interpolate-size|field-sizing)/;
  function inlineComputed(src, dst, pseudo) {
    var cs = getComputedStyle(src, pseudo || null), out = [];
    for (var i = 0; i < cs.length; i++) {
      var p = cs[i]; if (p.indexOf("--") === 0 || SNAP_SKIP.test(p)) continue;
      var v = cs.getPropertyValue(p); if (v !== "") out.push(p + ":" + v);
    }
    dst.setAttribute("style", out.join(";"));
    return cs;
  }
  // The element as this slide lays it out, as markup that paints the same in another slide's
  // document: every element's computed style inlined (its pseudo-elements made real spans), ids,
  // classes and carry marks dropped (an <svg>'s own ids stay: its gradients refer to them), a
  // canvas turned into its picture. Read from the untouched DOM (prepareCarry), so no from-state.
  function snapshotOf(el) {
    var slide = document.getElementById("slide"); if (!slide || !el) return null;
    var c = el.cloneNode(true), src = [el].concat([].slice.call(el.querySelectorAll("*"))), dst = [c].concat([].slice.call(c.querySelectorAll("*")));
    if (src.length !== dst.length) return null;
    src.forEach(function (n, i) {
      var d = dst[i];
      if (/^(script|style)$/i.test(n.tagName)) { d.parentNode && d.parentNode.removeChild(d); return; }
      inlineComputed(n, d);
      ["::before", "::after"].forEach(function (ps) {
        if (n instanceof SVGElement || /^(img|canvas|video|input|br|hr)$/i.test(n.tagName)) return;
        var pc = getComputedStyle(n, ps), ct = pc.content;
        if (!ct || ct === "none" || ct === "normal") return;
        var sp = document.createElement("span"); inlineComputed(n, sp, ps);
        var mt = /^"((?:[^"\\]|\\.)*)"$/.exec(ct); sp.textContent = mt ? mt[1].replace(/\\(.)/g, "$1") : "";
        if (ps === "::before") d.insertBefore(sp, d.firstChild); else d.appendChild(sp);
      });
      if (n.tagName && n.tagName.toLowerCase() === "canvas") {
        try { var im = document.createElement("img"); im.src = n.toDataURL(); im.setAttribute("style", d.getAttribute("style")); d.parentNode ? d.parentNode.replaceChild(im, d) : (c = im); } catch (e) {}
      }
      if (d.removeAttribute) {
        if (!d.closest || !d.closest("svg") || d.tagName.toLowerCase() === "svg") d.removeAttribute("id");
        d.removeAttribute("class"); d.removeAttribute("data-carry"); d.removeAttribute("data-carry-morph");
        if (d.tagName && d.tagName.toLowerCase() === "img") { d.removeAttribute("loading"); d.setAttribute("decoding", "sync"); }
      }
    });
    var sr = slide.getBoundingClientRect(), k = slideScale(), r = el.getBoundingClientRect(), cs = getComputedStyle(el), st = c.style;
    st.position = "absolute"; st.margin = "0"; st.left = "0px"; st.top = "0px"; st.right = "auto"; st.bottom = "auto";
    st.width = (r.width / k) + "px"; st.height = (r.height / k) + "px"; st.boxSizing = "border-box"; st.maxWidth = "none"; st.maxHeight = "none"; st.minWidth = "0"; st.minHeight = "0";
    st.transform = "none"; st.translate = "none"; st.rotate = "none"; st.scale = "none"; st.flex = "none";
    if (/^inline/.test(cs.display) && cs.display !== "inline-flex" && cs.display !== "inline-grid") st.display = "inline-block";
    var above = shownOpacity(el, true); st.opacity = String((parseFloat(cs.opacity) || 1) * above);
    c.setAttribute("aria-hidden", "true");
    return c.outerHTML;
  }
  function addCrossTraveller(st, mv, at, flip) {
    var el = liveEl(mv), slide = document.getElementById("slide"), g = mv.morph;
    if (!el || !slide || !mv._clone || !g || !Array.isArray(g.a) || !Array.isArray(g.b)) return false;
    var A = { x: g.a[0], y: g.a[1], w: g.a[2], h: g.a[3] }, B = { x: g.b[0], y: g.b[1], w: g.b[2], h: g.b[3] }, W = Math.max(A.w, B.w), H = Math.max(A.h, B.h);
    var r = Array.isArray(g.r) ? g.r : [0, 0], ease = (spec.easing && spec.easing.move) || "power2.inOut";
    var shell = morphShell(B, W, H, mv.id); shell.setAttribute("data-motion-standin", mv.id || ""); shell.setAttribute("data-motion-cross", "");
    shell.style.overflow = "visible";
    // the layout left: the other slide's snapshot; without one (a viewer older than A9) this slide's element laid out at that size
    var la = null;
    if (mv._snap) { var tmp = document.createElement("div"); tmp.innerHTML = mv._snap; la = tmp.firstElementChild; }
    if (!la) { la = mv._clone.cloneNode(true); la.style.width = A.w + "px"; la.style.height = A.h + "px"; }
    var lb = mv._clone.cloneNode(true);
    la.setAttribute("data-motion-layer", mv._snap ? "left" : "left-here"); lb.setAttribute("data-motion-layer", "here");
    [la, lb].forEach(function (n) { n.removeAttribute("data-motion-standin");n.style.position = "absolute"; n.style.margin = "0"; n.style.left = "0px"; n.style.top = "0px"; n.style.zIndex = "auto"; });
    var oa = parseFloat(la.style.opacity), ob = parseFloat(lb.style.opacity); if (isNaN(oa)) oa = 1; if (isNaN(ob)) ob = 1;
    shell.appendChild(la); shell.appendChild(lb);
    slide.appendChild(shell); st.clones.push(shell);
    var rule = document.createElement("style");
    rule.setAttribute("data-motion-carry", "");
    rule.textContent = '#slide [data-carry="' + String(mv.id).replace(/["\\]/g, "\\$&") + '"]{visibility:hidden !important}';
    (document.head || document.documentElement).appendChild(rule); st.rules.push(rule);
    var px = {}, p = 0, shown = 0;
    var write = function () {
      if (shown >= 1) { rule.disabled = true; shellOff(shell); shell.style.left = B.x + "px"; shell.style.top = B.y + "px"; return; }
      rule.disabled = false;
      var R = { x: mixN(A.x, B.x, p), y: mixN(A.y, B.y, p), w: mixN(A.w, B.w, p), h: mixN(A.h, B.h, p) }, rr = mixN(+r[0] || 0, +r[1] || 0, p);
      var s_ = shell.style;
      s_.left = r3(R.x) + "px"; s_.top = r3(R.y) + "px"; s_.transform = ""; s_.opacity = ""; s_.backgroundColor = ""; s_.visibility = "visible";
      // the box is laid out at the window's size and clipped to it (round r) while it moves; at either end
      // the layout shown fills it exactly and no clip is set: a clip on a fractional edge re-antialiases the
      // element's own border (measured MAE 0.66 at the swap on a 16 px rounded frame at x = 1480.4)
      s_.width = r3(R.w) + "px"; s_.height = r3(R.h) + "px";
      s_.clipPath = p > 0 && p < 1 ? "inset(0px round " + r3(rr) + "px)" : "none";
      la.style.left = r3((R.w - A.w) / 2) + "px"; la.style.top = r3((R.h - A.h) / 2) + "px"; la.style.opacity = String(r3(oa * (1 - span01(p, 0.45, 1))));
      lb.style.left = r3((R.w - B.w) / 2) + "px"; lb.style.top = r3((R.h - B.h) / 2) + "px"; lb.style.opacity = String(r3(ob * span01(p, 0, 0.55)));
    };
    Object.defineProperty(px, "p", { get: function () { return p; }, set: function (v) { p = v; write(); } });
    Object.defineProperty(px, "shown", { get: function () { return shown; }, set: function (v) { shown = v; write(); } });
    st.tl.fromTo(px, { p: 0 }, { p: 1, duration: moveS(mv), ease: ease, immediateRender: true }, at);
    st.tl.fromTo(px, { shown: 0 }, { shown: 1, duration: 0.001, ease: "none", immediateRender: true }, Math.max(at + moveS(mv), flip) + 0.001);
    return { clone: shell, off: { x: A.x - B.x, y: A.y - B.y }, left: B.x, top: B.y, ease: ease };
  }

  // ── keyed two-state morph (2026-12, H9) ──────────────────────────────────
  // `src` (state A, authored hidden) and `sel` (state B, on show at rest: the DOM ends as B) hold
  // parts marked with a key (data-k). Parts whose key is in both states MOVE from A's geometry to
  // B's; A's parts with no partner fade out first, B's new parts fade in last (phases, as shares of
  // the change: [out end, move start, move end, in start], motion-canvas's 0.35 / 0.2–0.8 / 0.65).
  // Every frame starts from the authored attributes (restoreOne) and is written by one proxy tween:
  //   * the two containers are put out of sight (visibility: hidden) and each part is shown on its
  //     own (visibility: visible), so what shows is exactly the parts the phase says;
  //   * an SVG shape keeps its geometry attributes interpolated in B's own units — rect, circle,
  //     ellipse, line, image; a path whose commands match number for number (otherwise the pair
  //     cross-fades in place) — and a fill / stroke the two parts paint differently is mixed;
  //   * text is never resized: an SVG <text> or an HTML part that holds text is translated when it
  //     keeps its size, and cross-fades in place when it does not; an HTML box without text that
  //     grows is opened by a clip (inset) as it travels;
  //   * a pair in coordinate systems that differ by more than a translation cross-fades.
  // Anything inside a state that is neither a keyed part nor holds one fades with its state (out
  // with A, in with B). Text written straight into a container (no element of its own) and a
  // container's own fill have no element to fade: they leave with A and arrive with B at the ends.
  var MORPH_PHASES = [0.35, 0.2, 0.8, 0.65];
  var SVG_GEO = { rect: ["x", "y", "width", "height", "rx", "ry"], circle: ["cx", "cy", "r"], ellipse: ["cx", "cy", "rx", "ry"],
                  line: ["x1", "y1", "x2", "y2"], image: ["x", "y", "width", "height"] };
  var NUM_ALL = /[-+]?(?:\d*\.\d+|\d+\.?)(?:e[-+]?\d+)?/gi;
  function keyedParts(root) {        // {key: element}: the outermost keyed elements under a state
    var out = {};
    [].slice.call(root.querySelectorAll("[data-k]")).forEach(function (e) {
      var up = e.parentElement && e.parentElement.closest("[data-k]");
      if (up && root.contains(up) && up !== root) return;
      var k = e.getAttribute("data-k"); if (k && !(k in out)) out[k] = e;
    });
    return out;
  }
  function looseParts(root) {        // elements of a state that are neither a keyed part nor hold one
    var out = [];
    (function walk(el) {
      [].slice.call(el.children).forEach(function (c) {
        if (/^(defs|style|script|title|desc|mask|clippath|marker|lineargradient|radialgradient|pattern|filter)$/i.test(c.tagName) || c.hasAttribute("data-k")) return;
        if (c.querySelector("[data-k]")) walk(c); else out.push(c);
      });
    })(root);
    return out;
  }
  function holdsWords(el) { return /\S/.test(el.textContent || "") && !/^(rect|circle|ellipse|line|path|polygon|polyline|image)$/i.test(el.tagName); }
  function shapeOf(d) { return String(d || "").replace(NUM_ALL, "#").replace(/[\s,]+/g, ""); }
  // the matrix that takes a part's parent coordinates in state A to its partner's parent coordinates in B (null: not SVG)
  function frameShift(a, b) {
    if (!a.ownerSVGElement || !b.ownerSVGElement || typeof DOMMatrix === "undefined") return null;
    var ma = a.parentNode.getScreenCTM && a.parentNode.getScreenCTM(), mb = b.parentNode.getScreenCTM && b.parentNode.getScreenCTM();
    if (!ma || !mb) return null;
    var m = new DOMMatrix([mb.a, mb.b, mb.c, mb.d, mb.e, mb.f]).inverse().multiply(new DOMMatrix([ma.a, ma.b, ma.c, ma.d, ma.e, ma.f]));
    return (Math.abs(m.a - 1) < 1e-3 && Math.abs(m.d - 1) < 1e-3 && Math.abs(m.b) < 1e-3 && Math.abs(m.c) < 1e-3) ? { x: m.e, y: m.f } : false;
  }
  function pairOf(a, b) {            // how a matched pair changes: attr · path · move · clip · fade
    var ta = a.tagName.toLowerCase(), tb = b.tagName.toLowerCase(), pr = { a: a, b: b, kind: "fade" };
    var csa = getComputedStyle(a), csb = getComputedStyle(b);
    pr.oa = parseFloat(csa.opacity); pr.ob = parseFloat(csb.opacity); if (isNaN(pr.oa)) pr.oa = 1; if (isNaN(pr.ob)) pr.ob = 1;
    if (a.ownerSVGElement && b.ownerSVGElement) {
      if (ta !== tb || (a.getAttribute("transform") || "") !== (b.getAttribute("transform") || "")) return pr;
      var sh = frameShift(a, b); if (!sh) return pr;
      if (csa.fill !== csb.fill) { pr.fill = [csa.fill, csb.fill]; }
      if (csa.stroke !== csb.stroke) { pr.stroke = [csa.stroke, csb.stroke]; }
      if (SVG_GEO[ta]) {
        pr.kind = "attr"; pr.attrs = [];
        SVG_GEO[ta].forEach(function (n) {
          if (!a[n] || !a[n].baseVal || !b[n] || !b[n].baseVal || typeof a[n].baseVal.value !== "number") return;
          var off = /^(x|cx|x1|x2)$/.test(n) ? sh.x : /^(y|cy|y1|y2)$/.test(n) ? sh.y : 0;
          pr.attrs.push([n, a[n].baseVal.value + off, b[n].baseVal.value]);
        });
        return pr;
      }
      if (ta === "path") {
        var da = a.getAttribute("d") || "", db = b.getAttribute("d") || "", na = da.match(NUM_ALL) || [], nb = db.match(NUM_ALL) || [];
        if (Math.abs(sh.x) < 0.01 && Math.abs(sh.y) < 0.01 && shapeOf(da) === shapeOf(db) && na.length === nb.length && na.length) {
          pr.kind = "path"; pr.d = [na.map(parseFloat), nb.map(parseFloat), db];
        }
        return pr;
      }
      if (ta === "text" && csa.fontSize === csb.fontSize && csa.fontFamily === csb.fontFamily && csa.fontWeight === csb.fontWeight && a.textContent === b.textContent) {
        var ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(), k = slideScale(), ct = b.parentNode.getScreenCTM();
        var sx = ct ? Math.hypot(ct.a, ct.b) / k : 1, sy = ct ? Math.hypot(ct.c, ct.d) / k : 1;
        pr.kind = "move"; pr.svg = true; pr.dx = (ra.left - rb.left) / k / (sx || 1); pr.dy = (ra.top - rb.top) / k / (sy || 1);
      }
      return pr;
    }
    if (a.ownerSVGElement || b.ownerSVGElement) return pr;
    var A = restBox(a), B = restBox(b), words = holdsWords(a) || holdsWords(b);
    pr.dx = A.x - B.x; pr.dy = A.y - B.y; pr.A = A; pr.B = B;
    if (csa.backgroundColor !== csb.backgroundColor) pr.bg = [csa.backgroundColor, csb.backgroundColor];
    if (Math.abs(A.w - B.w) <= 1 && Math.abs(A.h - B.h) <= 1 && (!words || (a.textContent || "").trim() === (b.textContent || "").trim())) { pr.kind = "move"; return pr; }
    if (!words && A.w <= B.w + 0.5 && A.h <= B.h + 0.5) { pr.kind = "clip"; pr.r = [cornerOf(a, A), cornerOf(b, B)]; return pr; }
    return pr;
  }
  function prepareKeyMorph(beat) {
    var a = beat.src !== undefined ? resolve(beat.src)[0] || null : null, to = (beat._els || [])[0];
    beat._src = a; beat._key = null;
    if (!a || !to) return;
    var pa = keyedParts(a), pb = keyedParts(to), m = { pairs: [], outs: [], ins: [], before: hiddenAtRest(a) };
    Object.keys(pb).forEach(function (k) { if (k in pa) m.pairs.push(pairOf(pa[k], pb[k])); else m.ins.push(pb[k]); });
    Object.keys(pa).forEach(function (k) { if (!(k in pb)) m.outs.push(pa[k]); });
    m.outs = m.outs.concat(looseParts(a)); m.ins = m.ins.concat(looseParts(to));
    var own = function (e) { var o = parseFloat(getComputedStyle(e).opacity); return isNaN(o) ? 1 : o; };
    m.outO = m.outs.map(own); m.inO = m.ins.map(own);
    var ph = Array.isArray(beat.phases) && beat.phases.length === 4 && beat.phases.every(function (x) { return typeof x === "number" && x >= 0 && x <= 1; }) ? beat.phases : MORPH_PHASES;
    m.ph = ph;
    beat._key = m;
  }
  function keyMorph(gsap, tl, beat, cfg, els) {
    var to = els[0], a = beat._src, m = beat._key, at = Math.max(0, +beat.at || 0), dur = Math.max(0.2, +beat.dur || 0.9);
    var oB = parseFloat(getComputedStyle(to).opacity); if (isNaN(oB)) oB = 1;
    if (!m || !a || !m.before) { tl.fromTo(to, { opacity: 0 }, { opacity: oB, duration: dur, ease: cfg.ease, immediateRender: true }, at); return; }
    var touched = [a, to].concat(m.outs, m.ins);
    m.pairs.forEach(function (p) { touched.push(p.a, p.b); });
    touched.forEach(function (e) { remember(e); });
    var orig = touched.map(function (e) { for (var i = 0; i < originals.length; i++) if (originals[i].el === e) return originals[i]; return null; }).filter(Boolean);
    var hold = typeof beat.hold === "number" ? Math.max(0, beat.hold) : 0.6, m0 = MORPH_SHOW_S + hold, total = m0 + dur, ph = m.ph;
    var move = gsap.parseEase(cfg.move) || function (u) { return u; }, ein = gsap.parseEase(cfg.ease) || function (u) { return u; };
    var put = function (el, css) { Object.keys(css).forEach(function (k) { el.style[k] = css[k]; }); };
    proxyTween(tl, at, total, "none", function (v) {
      orig.forEach(restoreOne);                     // the authored attributes, every frame: a function of t alone
      if (v >= 1) return;
      var t = v * total;
      if (t < m0) { put(a, { visibility: "visible", opacity: String(r3(ein(span01(t, 0, MORPH_SHOW_S)))) }); put(to, { visibility: "hidden" }); return; }
      var u = span01(t, m0, total), fo = 1 - span01(u, 0, ph[0]), w = span01(u, ph[1], ph[2]), p = move(w), fi = ein(span01(u, ph[3], 1));
      put(a, { visibility: "hidden" }); put(to, { visibility: "hidden" });           // the containers out of sight: the parts say what shows
      m.outs.forEach(function (e, i) { if (fo > 0) put(e, { visibility: "visible", opacity: String(r3(fo * m.outO[i])) }); });
      m.ins.forEach(function (e, i) { if (fi > 0) put(e, { visibility: "visible", opacity: String(r3(fi * m.inO[i])) }); });
      m.pairs.forEach(function (pr) {
        var b = pr.b;
        if (pr.kind === "fade") {
          if (w < 1) put(pr.a, { visibility: "visible", opacity: String(r3((1 - w) * pr.oa)) });
          if (w > 0) put(b, { visibility: "visible", opacity: String(r3(w * pr.ob)) });
          return;
        }
        put(b, { visibility: "visible" });
        if (pr.fill) b.style.fill = mixColour(pr.fill[0], pr.fill[1], p);
        if (pr.stroke) b.style.stroke = mixColour(pr.stroke[0], pr.stroke[1], p);
        if (pr.kind === "attr") { pr.attrs.forEach(function (g) { b.setAttribute(g[0], String(r3(mixN(g[1], g[2], p)))); }); return; }
        if (pr.kind === "path") { var i = 0; b.setAttribute("d", pr.d[2].replace(NUM_ALL, function () { var q = r3(mixN(pr.d[0][i], pr.d[1][i], p)); i++; return String(q); })); return; }
        var off = { x: pr.dx * (1 - p), y: pr.dy * (1 - p) };
        if (pr.svg) { b.setAttribute("transform", "translate(" + r3(off.x) + " " + r3(off.y) + ")" + (b.getAttribute("transform") ? " " + b.getAttribute("transform") : "")); return; }
        var own = getComputedStyle(b).transform;
        put(b, { transform: "translate(" + r3(off.x) + "px, " + r3(off.y) + "px)" + (own && own !== "none" ? " " + own : "") });
        if (pr.bg) put(b, { backgroundColor: mixColour(pr.bg[0], pr.bg[1], p) });
        if (pr.kind === "clip") {
          var cw = mixN(pr.A.w, pr.B.w, p), ch = mixN(pr.A.h, pr.B.h, p);
          put(b, { clipPath: "inset(0px " + r3(pr.B.w - cw) + "px " + r3(pr.B.h - ch) + "px 0px round " + r3(mixN(pr.r[0], pr.r[1], p)) + "px)" });
        }
      });
    });
  }

  // ── a drawn annotation mark (2026-12, H12) ────────────────────────────────
  // annotate_marks.py draws a pen's mark into the slide once (a pack's opt-in): a filled, tapered
  // outline ([data-mark-ink]) seen through a mask whose centre line ([data-mark-spine]) is a plain
  // stroke. The static slide shows the whole mark. A `trace` on the ink draws the SPINE instead (the
  // same pen as any trace: its dash array is the ink up to the pen), so the mask uncovers the outline
  // from its first point to its last; the spine's authored attributes come back with the restore.
  function markSpines(els) {
    return els.map(function (el) {
      if (!el || !el.hasAttribute || !el.hasAttribute("data-mark-ink") || !el.ownerSVGElement) return el;
      var sp = el.ownerSVGElement.querySelector("[data-mark-spine]");
      if (!sp) return el;
      remember(sp);
      return sp;
    });
  }
  // ── the explain grammar (2026-12, H10) ───────────────────────────────────
  // Three small gestures a scene's `explain` recipe is made of (choreograph.py expands it, one
  // presenter step per stage): `write` — lines or strokes draw; `copy-to` — a translate-only copy
  // of an element flies to its counterpart in the next line and hands over to it; `circumscribe` —
  // an outline in the pack's accent is drawn round an element and taken off again. Each is one
  // proxy tween: a function of the timeline's time, the authored attributes back at its end.
  function textLines(el) {         // the element's rendered lines, relative to its border box: [[left, top, right, bottom], …] in slide px
    var r0 = el.getBoundingClientRect(), k = slideScale(), rows = [], tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
    while (tw.nextNode()) {
      if (!tw.currentNode.textContent.trim()) continue;
      var rg = document.createRange(); rg.selectNodeContents(tw.currentNode);
      [].slice.call(rg.getClientRects()).forEach(function (q) {
        if (q.width < 1 || q.height < 1) return;
        var y = (q.top - r0.top) / k, row = null;
        for (var i = 0; i < rows.length; i++) if (Math.abs(rows[i][1] - y) < q.height / (2 * k)) { row = rows[i]; break; }
        var box = [(q.left - r0.left) / k, y, (q.right - r0.left) / k, (q.bottom - r0.top) / k];
        if (!row) rows.push(box); else { row[0] = Math.min(row[0], box[0]); row[2] = Math.max(row[2], box[2]); row[3] = Math.max(row[3], box[3]); }
      });
    }
    return rows.sort(function (a, b) { return a[1] - b[1]; });
  }
  function firstLine(el) {         // the box an element is aligned on: its first line of text, else its border box (slide px)
    var b = restBox(el), ls = textLines(el);
    return ls.length ? { x: b.x + ls[0][0], y: b.y + ls[0][1] } : { x: b.x, y: b.y };
  }
  function prepareWrite(beat) {
    beat._write = (beat._els || []).map(function (el) {
      var len = 0; try { len = el.getTotalLength ? el.getTotalLength() : 0; } catch (e) {}
      if (len && getComputedStyle(el).stroke !== "none") return { stroke: true };
      if (el.ownerSVGElement) return null;
      var b = restBox(el); return { lines: textLines(el), w: b.w, h: b.h, style: el.getAttribute("style") };
    });
  }
  // `write`: a stroke draws along its path (the trace pen); a block of text is uncovered line by line,
  // left to right, as a hand would write it (a polygon clip on the element: the lines above in full,
  // the current one up to the pen). Never a scale; at its end the authored style is back.
  function writeIn(gsap, tl, beat, cfg, els) {
    var at = Math.max(0, +beat.at || 0), dur = Math.max(0.2, +beat.dur || 0.8), st = els.length > 1 ? Math.max(0, +beat.stagger || 0) : 0;
    var own = function (e) { var o = parseFloat(getComputedStyle(e).opacity); return isNaN(o) ? 1 : o; }, pen = gsap.parseEase("none");
    els.forEach(function (el, i) {
      var w = (beat._write || [])[i], t0 = at + i * st;
      if (w && w.stroke) { strokeReveal(tl, [el], function () { return t0; }, dur, beat.ease || cfg.move, own); return; }
      if (!w || !w.lines || !w.lines.length) { tl.fromTo(el, { opacity: 0 }, { opacity: own(el), duration: dur, ease: cfg.ease, immediateRender: true }, t0); return; }
      var L = w.lines, total = L.reduce(function (s, q) { return s + Math.max(1, q[2] - q[0]); }, 0);
      proxyTween(tl, t0, dur, "none", function (v) {
        putStyle({ el: el, style: w.style });
        if (v >= 1) return;
        var d = pen(v) * total, j = 0;
        while (j < L.length - 1 && d > Math.max(1, L[j][2] - L[j][0])) { d -= Math.max(1, L[j][2] - L[j][0]); j++; }
        var x = r3(L[j][0] + Math.min(d, L[j][2] - L[j][0])), top = r3(j ? L[j - 1][3] : 0), bot = r3(j === L.length - 1 ? w.h + 4 : L[j][3]);
        var css = { clipPath: v <= 0 ? "inset(0px 100% 0px 0px)" : "polygon(-4px -4px, " + r3(w.w + 4) + "px -4px, " + r3(w.w + 4) + "px " + top + "px, " + x + "px " + top + "px, " + x + "px " + bot + "px, -4px " + bot + "px)" };
        Object.keys(css).forEach(function (k) { el.style[k] = css[k]; });
      });
    });
  }
  function prepareCopy(beat) {
    var src = beat.src !== undefined ? resolve(beat.src)[0] || null : null, to = (beat._els || [])[0];
    beat._copy = null;
    if (!src || !to) return;
    var ca = getComputedStyle(src), cb = getComputedStyle(to), fa = firstLine(src), fb = firstLine(to);
    beat._copy = { src: src, clone: makeStandIn(src), dx: fb.x - fa.x, dy: fb.y - fa.y, style: to.getAttribute("style"), own: parseFloat(cb.opacity) || 1,
                   same: ca.fontSize === cb.fontSize && ca.fontFamily === cb.fontFamily && ca.fontWeight === cb.fontWeight && ca.letterSpacing === cb.letterSpacing };
  }
  // `copy-to` (manim's TransformFromCopy, translate only): a copy of `src` — laid out where src is, at
  // its own size — flies to where `sel` (its counterpart in the next line) sits, aligned on their first
  // lines, and hands over: `sel` is shown and the copy goes, as one frame. Type that differs between
  // the two (size, family, weight) is never resized: the copy fades out as `sel` fades in on the way.
  function copyTo(gsap, tl, beat, cfg, els) {
    var to = els[0], m = beat._copy, at = Math.max(0, +beat.at || 0), dur = Math.max(0.2, +beat.dur || 0.7);
    var clone = m ? m.clone : null, slide = document.getElementById("slide");     // (cloned from the untouched DOM, before any from-state)
    if (!m || !clone || !slide) { tl.fromTo(to, { opacity: 0 }, { opacity: m ? m.own : 1, duration: dur, ease: cfg.ease, immediateRender: true }, at); return; }
    remember(to);
    clone.removeAttribute("data-motion-standin"); clone.setAttribute("data-motion-copy", beat.id || "");
    clone.style.visibility = "hidden"; slide.appendChild(clone); created.push(clone);
    var x0 = parseFloat(clone.style.left) || 0, y0 = parseFloat(clone.style.top) || 0, o0 = parseFloat(clone.style.opacity) || 1;
    var move = gsap.parseEase(cfg.move) || function (u) { return u; }, land = dur * 0.8;
    proxyTween(tl, at, dur, "none", function (v) {
      putStyle({ el: to, style: m.style });
      var t = v * dur, p = move(span01(t, 0, land)), x = m.same ? 0 : span01(t, land * 0.5, land);
      var css = { left: r3(x0 + m.dx * p) + "px", top: r3(y0 + m.dy * p) + "px", opacity: String(r3(o0 * (1 - x))),
                  visibility: v > 0 && t < land && x < 1 ? "visible" : "hidden" };
      Object.keys(css).forEach(function (k) { clone.style[k] = css[k]; });
      if (v >= 1) return;
      if (m.same ? t < land : x < 1) to.style.opacity = String(r3(m.same ? 0 : x * m.own));
    });
  }
  function prepareCircle(beat) {
    var el = (beat._els || [])[0];
    beat._circ = el ? restBox(el) : null;
  }
  // `circumscribe`: a rounded outline in the pack's accent (spec.accent, written by choreograph.py
  // from the pack's `accent` role; the element's own colour where a spec has none) is drawn round the
  // element (45 % of the beat), held, then drawn off from its start (`off`: true, default) or faded
  // (`off`: "fade"). Nothing of it stays: the static slide has no outline, and at the end neither
  // does the frame.
  function circumscribe(gsap, tl, beat, cfg, els) {
    var el = els[0], box = beat._circ, slide = document.getElementById("slide");
    if (!el || !box || !slide) return;
    var NSV = "http://www.w3.org/2000/svg", pad = 10, sw = 3, W = box.w + 2 * pad, H = box.h + 2 * pad;
    var svg = document.createElementNS(NSV, "svg"), path = document.createElementNS(NSV, "path");
    svg.setAttribute("data-motion-outline", beat.id || ""); svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("width", String(r3(W))); svg.setAttribute("height", String(r3(H)));
    var sst = svg.style;
    sst.position = "absolute"; sst.left = r3(box.x - pad) + "px"; sst.top = r3(box.y - pad) + "px"; sst.overflow = "visible"; sst.pointerEvents = "none"; sst.zIndex = "41"; sst.visibility = "hidden";
    path.setAttribute("d", roundRectD(sw / 2, sw / 2, W - sw, H - sw, Math.min(14, (H - sw) / 2)));
    path.setAttribute("fill", "none"); path.setAttribute("stroke", spec.accent || getComputedStyle(el).color); path.setAttribute("stroke-width", String(sw));
    path.setAttribute("stroke-linecap", "round");
    svg.appendChild(path); slide.appendChild(svg); created.push(svg);
    var len = 0; try { len = path.getTotalLength(); } catch (e) {}
    var at = Math.max(0, +beat.at || 0), dur = Math.max(0.3, +beat.dur || 1.0), fade = beat.off === "fade", on = dur * 0.45, offAt = dur * 0.7;
    var ein = gsap.parseEase(cfg.ease) || function (u) { return u; }, move = gsap.parseEase(cfg.move) || function (u) { return u; };
    proxyTween(tl, at, dur, "none", function (v) {
      var t = v * dur, dOn = ein(span01(t, 0, on)), dOff = move(span01(t, offAt, dur));
      var css = { visibility: v > 0 && v < 1 ? "visible" : "hidden", opacity: String(r3(fade ? 1 - dOff : 1)) };
      Object.keys(css).forEach(function (k) { svg.style[k] = css[k]; });
      path.style.strokeDasharray = r3(len) + " " + r3(len + 2);
      path.style.strokeDashoffset = String(r3(len * (1 - dOn) - (fade ? 0 : len * dOff)));
    });
  }

  // ── build ─────────────────────────────────────────────────────────────────
  var building = null;
  function build(opts) {
    opts = opts || {};
    if (api.built) return Promise.resolve(api.info);
    if (building) return building;
    if (isStatic && !opts.force) return Promise.resolve(null);
    var needsPath = spec.beats.some(function (b) { return b.effect === "travel"; });
    building = domReady().then(stylesReady).then(loadGsap).then(function (gsap) {
      return needsPath ? loadMotionPath().then(function () { return gsap; }) : gsap;
    }).then(function (gsap) {
      // Every tween renders the moment it is reached, in the timeline's order. By default GSAP queues a
      // tween's first render until its next tick, and outside a tick (a seek on a page that has just
      // loaded: `?t=`, an export, a harness) the queue is flushed out of that order: the start values
      // of a token's run were written after its place at t, and it stood at its start (2026-12-24; with
      // GSAP in vendor/ the build beats the first tick nearly every time, over a network it rarely did).
      gsap.defaults({ lazy: false });
      return construct(gsap, false);
    }).catch(function (err) {
      // No GSAP (offline) or a broken spec: the slide must still be readable.
      unveil(); restoreAll();
      api.info = { error: String(err && err.message || err), total_ms: 0, steps: 0, resolved: [], static: isStatic };
      post({ type: "ready", total_ms: 0, steps: 0, static: isStatic, error: api.info.error });
      return api.info;
    });
    return building;
  }
  // The build itself, in one synchronous piece: from the resting DOM to a paused timeline with
  // every from-state applied. It runs once per load — and again, with stepping on, when the
  // presenter steps back from a slide that has already been put back to its resting DOM (the
  // restore un-splits text and removes what the build added, so the old tweens point at nothing).
  function construct(gsap, again) {
    {
      var k = typeof spec.intensity === "number" ? spec.intensity : 1;   // dark slides: 0.85 — travel and defocus read brighter on a projector
      var cfg = {
        // blur dial: how much defocus the pack allows — "none" 0 · "subtle" 0.4 · "full" 1 (Roman, 2026-10-04: "too much blur")
        blur: (spec.blur === "none" ? 0 : spec.blur === "full" ? 1 : 0.4) * k,
        // ONE motion language per deck (1.6.0): the arrival ease, the hero ease (title-card gestures,
        // kinetic text) and the move ease (on-screen travel). Variety is in the gesture, never the curve.
        ease: (spec.easing && spec.easing["in"]) || "power3.out",
        hero: (spec.easing && spec.easing.hero) || "power4.out",
        move: (spec.easing && spec.easing.move) || "power2.inOut",
        distancePx: (typeof spec.distancePx === "number" ? spec.distancePx : 24) * k,
        // scale budget: a scaled TEXT element re-rasterises every frame and snaps to crisp pixels when
        // the scale ends — the "flicker at the end of the motion" (Roman, 2026-10-10). textScale false
        // (corporate, premium): no transform-scale ever touches text; shapes settle from scaleIn.
        scaleIn: (spec.scale && typeof spec.scale["in"] === "number") ? spec.scale["in"] : 0.94,
        heroScale: (spec.scale && typeof spec.scale.hero === "number") ? spec.scale.hero : 1.12,
        textScale: !!(spec.scale && spec.scale.textScale),
      };
      cfg.easeIn = cfg.ease;
      // Idle motion lives in its own paused timeline: camera push toward the emphasis, drift on
      // the washes, a breath on the hero. It starts when the entrance completes and is killed +
      // restored by toEnd(), so the slide at rest (export, QA, going back) is the static slide.
      checkCharts();            // a chart ECharts drew that is not the one the plan saw arrives as one block
      chartHolds.forEach(function (h) { remember(h); h.style.pointerEvents = "none"; });   // no hover redraw mid-build (restored with the rest)
      preResolve(spec);
      markStages();             // presenter steps: which step each member belongs to (nothing unless ?steps=1)
      measureText(spec);        // the resting slide's text lines, before any from-state moves or rewrites them
      prepareCarry();           // a stand-in for every element that travels across a cut, cloned from the untouched DOM (nothing unless a pair is planned)
      prepareMorphs();          // morph-box / morph / copy-to / circumscribe / write: both states measured at rest (nothing unless a beat asks)
      var idleTl = gsap.timeline({ paused: true });
      ambientCount = 0;         // (AMBIENT_MAX counts this build's ambient elements)
      (spec.idle || []).forEach(function (b) { addIdle(gsap, idleTl, b, cfg); (b._els || []).forEach(function (e) { idleEls.push(e); }); });
      // the camera wrapper is an idle target too
      (spec.idle || []).forEach(function (b) { if (b.effect === "camera") { var tg = (b._els || [])[0], w = tg && cameraRootFor(tg); if (w) idleEls.push(w); } });
      api.idle = idleTl;
      var tl = gsap.timeline({ paused: true, onComplete: function () {
        // the entrance is over: everything goes back to the static DOM now (the split markup, the
        // transforms), except what the idle timeline keeps driving until the slide is left
        if (idleTl.getChildren().length && !isStatic) { restoreAll({ exceptIdle: true }); idleTl.play(0); } else restoreAll();
        api.restored = true;
        post({ type: "complete" });
        if (api.stages) { api.stage = api.stages.length - 1; api.settled = true; postStep(); }
      } });
      snapTextX(gsap, tl);
      var resolved = [], steps = 0;
      var stepBefore = {};
      (spec.steps || []).forEach(function (st) { (st.beats || []).forEach(function (id, i) { if (i === 0) stepBefore[id] = true; }); });
      spec.beats.forEach(function (beat) {
        if (!nStages && stepBefore[beat.id]) {     // a spec from engine ≤ 1.8.0 (one step per beat), played as that engine played it
          // Hold here until the presenter asks for the next step. addPause fires only during
          // playback, so progress(1)/toEnd() still jumps straight to the end state.
          tl.addPause(Math.max(0, +beat.at || 0), function () { api.stepsDone += 1; post({ type: "step", remaining: api.stepsRemaining() }); });
          steps += 1;
        }
        var had = tl.getChildren(true, true, false), hadTop = nStages > 1 ? tl.getChildren(false, true, true) : null;
        var n = addBeat(gsap, tl, beat, cfg);
        beat._tw = tl.getChildren(true, true, false).filter(function (c) { return had.indexOf(c) < 0; });   // this beat's tweens: a cut may land the beat before the build starts
        if (hadTop) beat._top = tl.getChildren(false, true, true).filter(function (c) { return hadTop.indexOf(c) < 0; });
        resolved.push({ id: beat.id, role: beat.role, effect: beat.effect, n: n });
      });
      // presenter steps: the same tweens, moved so that each step plays as one piece, and a pause between two steps
      api.stages = null; api.stage = 0; api.settled = false; api.restored = false;
      if (nStages) {
        if (nStages > 1) addRiders(gsap, tl, cfg);
        var stages = nStages > 1 ? retimeStages(tl) : [{ start: 0, settle: tl.duration() }];   // stepping on, a slide without steps: the auto timeline as it is
        stages[stages.length - 1].settle = Math.max(stages[stages.length - 1].settle, tl.duration());
        stages.forEach(function (st, g) {
          if (g === 0) return;
          st.inflight = 0;      // by construction none; a tween this build could not place is counted, and check_motion fails on it
          (tl.getChildren(false, true, true)).forEach(function (c) { if (c.data !== "isPause" && c.startTime() < st.start - 1e-4 && c.startTime() + c.totalDuration() > st.start + 1e-4) st.inflight += 1; });
          // (a seek that lands exactly on a pause leaves its zero-length callback unfired, and GSAP then fires it
          //  when play resumes from there: only the pause the playhead really stopped at may settle a step)
          tl.addPause(st.start, function () { var i = api.stages ? api.stages.indexOf(st) : -1; if (i < 1 || api.stage !== i - 1 || api.settled) return; api.settled = true; postStep(); });
        });
        api.stages = stages;
      }
      api.tl = tl; api.steps = steps; api.built = true;
      window.__timelines[spec.file || location.pathname.split("/").pop()] = tl;
      tl.progress(0);           // from-states applied → safe to show
      if (stepK !== null && api.stages) {      // ?step=k — settled step k, or (&t=) that far into its build; no autoplay
        var sk = Math.max(1, Math.min(api.stages.length, stepK)) - 1, at = stageSettle(sk);
        if (seekT !== null) at = Math.min(api.stages[sk].start + seekT, at);
        tl.pause(); tl.time(at, true); api.stage = sk; api.settled = seekT === null;
      } else if (seekT !== null) { tl.pause(); tl.time(Math.min(seekT, tl.duration()), true); }   // ?t= — a frozen frame, no autoplay
      unveil();
      api.info = { charts: chartReport && chartReport.length ? chartReport : undefined, total_ms: Math.round(tl.duration() * 1000), steps: api.stages && api.stages.length > 1 ? api.stages.length : steps, resolved: resolved, static: isStatic,
                   stages: api.stages ? api.stages.map(function (st) { return { start: Math.round(st.start * 1000) / 1000, settle: Math.round(st.settle * 1000) / 1000, inflight: st.inflight || 0 }; }) : null };
      if (!again) post({ type: "ready", total_ms: api.info.total_ms, steps: steps, stages: api.stages ? api.stages.length : 0, static: isStatic });
      return api.info;
    }
  }
  // where the playhead rests once step g has been played: the pause before the next one, or the end
  function stageSettle(g) { return g + 1 < api.stages.length ? api.stages[g + 1].start : api.tl ? api.tl.duration() : api.stages[g].settle; }
  function rebuild() {
    if (!window.gsap || !api.built) return;
    var landed = spec.beats.filter(function (b) { return b._landed; }).map(function (b) { return b.id; });
    finishArrival(); settledIn = false;
    stopIdle();
    if (api.idle) api.idle.kill();
    if (api.tl) api.tl.kill();
    restoreAll();                          // the resting DOM: what the first build started from
    originals = []; created = []; idleEls = [];
    spec.beats.forEach(function (b) { b._landed = false; b._tw = null; b._top = null; });
    api.built = false;
    construct(window.gsap, true);
    if (landed.length) { landBeats(landed); dropLandedStages(); }  // what a cut carried in stays carried
  }
  // Idle effects. `sel` names the focal element; the camera moves the slide's content wrapper
  // (the #slide child that contains it), never #slide itself (its transform is the scaler's).
  function cameraRootFor(el) {
    var root = document.getElementById("slide"); if (!root) return null;
    var node = el;
    while (node && node.parentElement !== root) node = node.parentElement;
    return node && node !== root ? node : null;
  }
  function addIdle(gsap, tl, b, cfg) {
    var dur = Math.max(1, (+b.dur || 7000) / 1000);
    switch (b.effect) {
      case "camera": {
        var target = (b._els || resolve(b.sel))[0]; if (!target) return;
        var wrap = cameraRootFor(target); if (!wrap) return;
        remember(wrap);
        var wb = wrap.getBoundingClientRect(), tb = target.getBoundingClientRect();
        var ox = ((tb.left + tb.width / 2 - wb.left) / Math.max(1, wb.width)) * 100;
        var oy = ((tb.top + tb.height / 2 - wb.top) / Math.max(1, wb.height)) * 100;
        ox = Math.max(15, Math.min(85, ox)); oy = Math.max(15, Math.min(85, oy));
        tl.fromTo(wrap, { scale: 1, transformOrigin: ox.toFixed(1) + "% " + oy.toFixed(1) + "%" },
                        { scale: +b.scale || 1.035, duration: dur, ease: "sine.inOut", immediateRender: false }, 0);
        break;
      }
      case "drift":
        (b._els || resolve(b.sel)).forEach(function (el, i) {
          remember(el);
          // layered floating: each wash on its own period and phase so nothing moves in lockstep;
          // the layer is promoted just in time (the attribute snapshot drops the hint on restore)
          var px = +b.px || 18, sgn = i % 2 ? -1 : 1, period = dur * [1, 1.35, 0.8][i % 3];
          tl.set(el, { willChange: "transform" }, 0);
          tl.to(el, { x: "+=" + (sgn * px), y: "+=" + (-sgn * px * 0.6), rotation: "+=" + (sgn * (+b.rot || 1.5)),
                      duration: period, ease: "sine.inOut", yoyo: true, repeat: 3, immediateRender: false }, i * 0.6);
        });
        break;
      case "shuttle": {   // a scene's loop: each element to its target and back, for as long as the slide is open (translate only)
        var legS = Math.max(0.4, (+b.dur || 2400) / 1000), pauseS = Math.max(0, +b.pause || 0);
        (b._els || resolve(b.sel)).forEach(function (el, i) {
          var rb = (b._restBoxes || [])[i]; if (!rb || lockedTransform(el)) return;
          var cx = rb.x + rb.w / 2, cy = rb.y + rb.h / 2, tx = cx + (+b.dx || 0), ty = cy + (+b.dy || 0), tb = b._toBox;
          if (tb) { tx = tb.x + tb.w / 2; ty = tb.y + tb.h / 2;      // the target's centre, or the edge it stands on
            if (b.toEdge === "top") ty = tb.y - rb.h / 2; else if (b.toEdge === "bottom") ty = tb.y + tb.h + rb.h / 2;
            else if (b.toEdge === "left") tx = tb.x - rb.w / 2; else if (b.toEdge === "right") tx = tb.x + tb.w + rb.w / 2; }
          var f = 1;
          if (el.ownerSVGElement && el.parentNode && el.parentNode.getScreenCTM) { var m = el.parentNode.getScreenCTM(); if (m && m.a) f = slideScale() / Math.hypot(m.a, m.b); }
          remember(el);
          var b0 = base(gsap, el);
          tl.fromTo(el, { x: b0.x, y: b0.y }, { x: b0.x + (tx - cx) * f, y: b0.y + (ty - cy) * f, duration: legS, ease: "sine.inOut",
                                                 yoyo: true, repeat: -1, repeatDelay: pauseS, immediateRender: false }, Math.max(0, +b.delay || 0) + i * Math.max(0, +b.stagger || 0));
        });
        break;
      }
      case "search": {    // a scene's loop: a turned shape sweeps a little either side of its rest and back, for as long as the slide is open
        var perS = Math.max(0.6, (+b.dur || 2600) / 1000), deg = Math.min(15, Math.abs(+b.deg || 6));
        b._els = (b._els || resolve(b.sel)).filter(function (el) { return !holdsText(el); });
        b._els.forEach(function (el, i) {
          remember(el);
          // one period: rest → +deg → rest → −deg → rest, a sine of the loop's own time (seekable, and
          // at rest at every period boundary, so leaving the slide at any moment restores to the static angle)
          var px = {}, cur = 0, write = turnWriter(el, typeof b.origin === "string" ? b.origin : null, function (v) { return deg * Math.sin(v * 2 * Math.PI); });
          Object.defineProperty(px, "v", { get: function () { return cur; }, set: function (v) { cur = v; write(v); } });
          tl.fromTo(px, { v: 0 }, { v: 1, duration: perS, ease: "none", repeat: -1, immediateRender: false }, Math.max(0, +b.delay || 0) + i * Math.max(0, +b.stagger || 0));
        });
        break;
      }
      case "depth-drift":   // the cover's depth layers (H14): a few px by layer weight, a finite yoyo, the still itself at rest
        (b._els || resolve(b.sel)).slice(0, 1).forEach(function (stack) { depthDrift(tl, stack, b); });
        break;
      case "ambient":       // a bookend's own imagery (A7): beams sway, a water level swells, a shape floats or glows — see ambientLoop()
        ambientLoop(tl, b);
        break;
      case "breathe":
        (b._els || resolve(b.sel)).forEach(function (el) {
          remember(el);
          tl.fromTo(el, { scale: 1 }, { scale: +b.scale || 1.015, duration: dur, ease: "sine.inOut", yoyo: true, repeat: 3, immediateRender: false }, 0);
        });
        break;
    }
  }
  function stopIdle() { if (api.idle) { api.idle.pause(); api.idle.progress(0); } }
  // ── ambient motion on a bookend (A7, 2026-12) ─────────────────────────────────────────────
  // The cover's own imagery keeps living while the presenter talks, and the close returns to it:
  // an element marked `data-ambient="sway|swell|float|glow"` (choreograph.py plans it on the first
  // and last slide only, where the pack opts in with `motion.ambient`) moves a little about its
  // rest, a sine of the idle timeline's own time — seekable: the same t shows the same frame from
  // anywhere. sway: a rotation of `amp` degrees either side of rest (a beam, a needle); swell: a
  // vertical scale of 1 ± amp from its bottom edge (a water level breathing); float: a vertical
  // travel of ± amp px; glow: its opacity dips by at most `amp` of its own and comes back. Never on
  // anything that holds text (skipped here, refused by choreograph.py), at most AMBIENT_MAX
  // elements a slide, every amplitude capped here whatever the spec asks. Written through the CSS
  // individual properties (rotate / scale / translate) and opacity, never the element's
  // `transform` attribute; at every half period (sway, swell, float), every period (glow) and the
  // end of `cycles`, each property is back as authored: the static DOM. `cycles` 0 loops until the
  // slide is left. Like every idle loop it starts when the entrance is complete (after the last
  // presenter step), stops the moment a step, a seek or a cut takes the timeline, and never runs in
  // the static render, the exports or reduced motion.
  var AMBIENT_MAX = 2;
  var AMBIENT_CAP = { sway: 8, swell: 0.04, float: 8, glow: 0.35 };
  var AMBIENT_AMP = { sway: 3, swell: 0.015, float: 4, glow: 0.2 };
  var ambientCount = 0;
  function ambientLoop(tl, b) {
    var mode = AMBIENT_CAP.hasOwnProperty(b.mode) ? b.mode : "float";
    var amp = Math.min(AMBIENT_CAP[mode], Math.abs(+b.amp || AMBIENT_AMP[mode]));
    var period = Math.max(3, (+b.dur || 6000) / 1000), cycles = Math.max(0, Math.min(8, Math.round(+b.cycles || 0)));
    var els = (b._els || resolve(b.sel)).filter(function (el) { return !holdsText(el); });
    els = els.slice(0, Math.max(0, AMBIENT_MAX - ambientCount));
    ambientCount += els.length;
    b._els = els;
    els.forEach(function (el, i) {
      remember(el);
      var st = el.style, o0 = st.opacity, r0 = st.rotate, s0 = st.scale, t0 = st.translate, tor0 = st.transformOrigin, tb0 = st.transformBox;
      var own0 = parseFloat(getComputedStyle(el).opacity); if (isNaN(own0)) own0 = 1;
      var origin = typeof b.origin === "string" ? b.origin : (mode === "swell" ? "50% 100%" : "50% 50%");
      var boxed = !/px/.test(origin) && !!el.ownerSVGElement;      // a % origin on an SVG shape: about its own box
      var cur = 0, px = {};
      var write = function (v) {
        var a = 2 * Math.PI * v, k = mode === "glow" ? (1 - Math.cos(a)) / 2 : Math.sin(a);
        if (Math.abs(k) < 1e-9) {           // at rest: the element as authored
          st.opacity = o0; st.rotate = r0; st.scale = s0; st.translate = t0; st.transformOrigin = tor0; st.transformBox = tb0;
          if (!el.getAttribute("style")) el.removeAttribute("style");
          return;
        }
        if (mode === "glow") { st.opacity = (own0 * (1 - amp * k)).toFixed(4); return; }
        if (mode === "float") { st.translate = "0px " + (-amp * k).toFixed(3) + "px"; return; }
        st.transformOrigin = origin; if (boxed) st.transformBox = "fill-box";
        if (mode === "sway") st.rotate = (amp * k).toFixed(4) + "deg";
        else st.scale = "1 " + (1 + amp * k).toFixed(5);
      };
      Object.defineProperty(px, "v", { get: function () { return cur; }, set: function (v) { cur = Math.round(v * 1e6) / 1e6; write(cur % 1 === 0 ? 0 : cur); } });
      var start = Math.max(0, +b.delay || 0) + i * Math.max(0, +b.stagger || 0);
      if (cycles) tl.fromTo(px, { v: 0 }, { v: cycles, duration: period * cycles, ease: "none", immediateRender: false }, start);
      else tl.fromTo(px, { v: 0 }, { v: 1, duration: period, ease: "none", repeat: -1, immediateRender: false }, start);
    });
  }
  // ── depth layers on the cover (H14, 2026-12) ──────────────────────────────────────────────
  // The forge cut the approved cover still into 2–3 layers (design-system-forge depth_layers.py)
  // that recompose it exactly: in the slide they sit over the still inside `[data-depth-stack]`,
  // each an `<img data-depth-layer data-depth-weight="0…1" hidden>`, laid out on the still's box.
  // The drift moves each layer by its weight on one shared phase (x a sine, y a half-height sine
  // at twice the rate), at most DEPTH_MAX_PX on screen whatever the spec asks, for a whole number
  // of periods. Wherever the phase puts every layer on 0 — the start, every half period, the end
  // — the layers leave the screen (their inline transform and display are removed: the static
  // DOM), and the still shows what they recompose. A pure function of the idle timeline's time.
  var DEPTH_MAX_PX = 6;
  function depthDrift(tl, stack, b) {
    var layers = [].slice.call(stack.querySelectorAll("[data-depth-layer]"));
    if (!layers.length) return;
    var amp = Math.min(DEPTH_MAX_PX, Math.abs(+b.px || 4)) * 0.9;     // (x 0.9 · amp, y 0.4 · amp: never more than 0.9 · amp from rest)
    var period = Math.max(2, (+b.dur || 9000) / 1000), cycles = Math.max(1, Math.min(4, Math.round(+b.cycles || 2)));
    var cur = 0, px = {};
    var write = function (v) {
      var a = 2 * Math.PI * v, sx = Math.sin(a), sy = Math.sin(2 * a), rest = Math.abs(sx) < 1e-9 && Math.abs(sy) < 1e-9;
      layers.forEach(function (el) {
        if (rest) { el.style.removeProperty("transform"); el.style.removeProperty("display"); if (!el.getAttribute("style")) el.removeAttribute("style"); return; }
        var w = Math.max(0, Math.min(1, parseFloat(el.getAttribute("data-depth-weight")) || 0));
        el.style.display = "block";
        el.style.transform = "translate(" + (amp * w * sx).toFixed(3) + "px, " + (amp * 0.4 * w * sy).toFixed(3) + "px)";
      });
    };
    layers.forEach(function (el) { remember(el); idleEls.push(el); });
    Object.defineProperty(px, "v", { get: function () { return cur; }, set: function (v) { cur = Math.round(v * 1e6) / 1e6; write(cur); } });
    tl.fromTo(px, { v: 0 }, { v: cycles, duration: period * cycles, ease: "none", immediateRender: false }, Math.max(0, +b.delay || 0));
  }
  // ── an element that travels across the cut (2026-12) ─────────────────────────────────────
  // A pair of neighbouring slides marks one element `data-carry="<id>"`; choreograph.py measures
  // both rests and writes the difference:
  //   spec.carry.move      what this slide carries IN from the slide before it (spec.carry.from)
  //   spec.carryNext.move  the mirror: what it hands to the slide after it (.to) — the same
  //                        table is how the element arrives here on the way back
  //   spec.carryNext.keep  what else stays on stage while this slide is left (the same thing in
  //                        the same place on both slides)
  // The viewer runs the cut (`carry?` → `leave` on the slide being left, `enter{carry}` on the
  // one arriving): everything the outgoing slide built fades, the stages dissolve, the element
  // stays and moves. Four things the measurements of the spike decided:
  //   * The element itself never moves: it may sit inside a card that is still building (its
  //     opacity is the card's). A STAND-IN travels — a clone in this document, a child of #slide
  //     laid over the element's resting box, made from the untouched DOM before any from-state
  //     exists. The original is hidden until the move is over and whatever contains it has
  //     landed; then one flips for the other, as a function of the timeline's time.
  //   * It is moved, never scaled or rotated, and through its layout position (left / top), not a
  //     transform: laid out where the element was laid out, it is painted on the same pixels at
  //     any viewport scale (see startOffset).
  //   * The traveller has a timeline of its own. In the build's timeline a presenter-step pause
  //     that fell inside the move stopped it short of its place until the next key press.
  //   * A slide left in the middle of its build is frozen where it is and fades from there; it
  //     is not snapped to its end first.
  // Nothing here runs unless the viewer asks: a slide opened alone, jumped to, or reached through
  // any other cut builds exactly as it always did.
  var MOVE_S = 0.55, LEAVE_SHARE = 0.85, ARRIVE_S = 0.25, ARRIVE_INK_MS = 40;
  // (H4) a longer move takes longer: the plan writes each move's `moveS` (MOVE_S at 100 px, 1.3x at 200, 1.6x at 400)
  function moveS(mv) { var s = mv ? +mv.moveS : NaN; return isFinite(s) && s > 0 ? s : MOVE_S; }
  var INHERITED = ["color", "font-family", "font-size", "font-weight", "font-style", "font-stretch", "font-variant", "font-feature-settings",
                   "font-kerning", "line-height", "letter-spacing", "word-spacing", "text-align", "text-transform", "text-indent", "white-space",
                   "direction", "text-rendering", "-webkit-font-smoothing", "text-shadow", "-webkit-text-fill-color"];
  var arrival = null;        // the arrival in progress: {tl, clones, rules, saved, settled, started}
  var settledIn = false;     // this slide was last shown settled (going back): `play` and `seek` leave its own timeline alone
  var leaveState = null;     // this slide is being left through a carry cut: {tl, clones, saved, froze}
  function slideScale() { var sl = document.getElementById("slide"); return (sl && sl.offsetWidth ? sl.getBoundingClientRect().width / sl.offsetWidth : 1) || 1; }
  function carryWith(other) {      // the move table this slide shares with a neighbour, whichever side of the cut it is on
    var c = spec.carry || {}, nx = spec.carryNext || {};
    if (other && nx.to === other) return nx.move || [];
    if (other && c.from === other) return c.move || [];
    return [];
  }
  // A carried element a `token` travel has taken away from its rest (the presenter leaves mid-loop):
  // the carry measured its move between the two RESTS, and its stand-in would start there — a jump
  // across the slide in one frame (measured 930 px). Such a slide declines the carry: the deck's own
  // cut plays and the element leaves with its slide, from where it is. Asked only of the slide being
  // LEFT: the slide arriving is shown settled with the element at rest, though a fresh build holds a
  // travel with `start` at its start pose (a back arrival into it declined the carry: 1216 px, 2026-12).
  function awayFromRest(mv) {
    var el = liveEl(mv), sl = document.getElementById("slide"); if (!el || !sl) return false;
    return spec.beats.some(function (b) {
      if (!(b.effect === "travel" && b.token && b._tok === el && b._tokRest)) return false;
      var sr = sl.getBoundingClientRect(), k = slideScale(), r = el.getBoundingClientRect();
      return Math.hypot((r.left + r.width / 2 - sr.left) / k - b._tokRest.x, (r.top + r.height / 2 - sr.top) / k - b._tokRest.y) > 2;
    });
  }
  function liveEl(mv) {            // (a restore that rewrites a parent's markup replaces the node: resolve again)
    if (!mv._el || !mv._el.isConnected) mv._el = resolve(mv.sel)[0] || null;
    return mv._el;
  }
  // how much of an element shows right now: its own opacity times every ancestor's, 0 when hidden
  // (`above`: the ancestors only, and opacity only — while the slide is measured the veil holds everything `visibility: hidden`)
  function shownOpacity(el, above) {
    var root = document.getElementById("slide"), o = 1;
    if (!above && getComputedStyle(el).visibility === "hidden") return 0;
    for (var e = above ? el.parentElement : el; e && e !== root; e = e.parentElement) {
      var cs = getComputedStyle(e); if (cs.display === "none") return 0;
      var v = parseFloat(cs.opacity); o *= isNaN(v) ? 1 : v;
    }
    return o;
  }
  function makeStandIn(el) {
    var slide = document.getElementById("slide"); if (!slide || !el) return null;
    var sr = slide.getBoundingClientRect(), k = slideScale(), r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (r.width < 1 || r.height < 1) return null;
    var c = el.cloneNode(true);
    c.removeAttribute("id"); c.removeAttribute("data-carry"); c.setAttribute("data-motion-standin", el.getAttribute("data-carry") || "");
    c.setAttribute("aria-hidden", "true");
    [].slice.call(c.querySelectorAll("[id]")).forEach(function (n) { n.removeAttribute("id"); });
    // (-webkit-text-fill-color reads as the element's own colour even where nobody set it: written on the
    //  stand-in it repainted every word inside in the box's colour while it travelled, 2026-12-24)
    INHERITED.forEach(function (p) { var v = cs.getPropertyValue(p); if (p === "-webkit-text-fill-color" && v === cs.color) v = "currentcolor"; c.style.setProperty(p, v); });
    c.style.position = "absolute"; c.style.margin = "0"; c.style.boxSizing = "border-box"; c.style.zIndex = "40"; c.style.pointerEvents = "none";
    c.style.left = ((r.left - sr.left) / k) + "px"; c.style.top = ((r.top - sr.top) / k) + "px"; c.style.right = "auto"; c.style.bottom = "auto";
    c.style.width = (r.width / k) + "px"; c.style.height = (r.height / k) + "px"; c.style.maxWidth = "none"; c.style.minWidth = "0";
    c.style.transform = "none"; c.style.transition = "none"; c.style.animation = "none";
    if (/^inline/.test(cs.display) && cs.display !== "inline-flex" && cs.display !== "inline-grid") c.style.display = "inline-block";
    var above = shownOpacity(el, true);       // an ancestor's opacity is lost with the ancestor: the stand-in carries it itself
    if (above < 0.999) c.style.opacity = String((parseFloat(cs.opacity) || 1) * above);
    return c;
  }
  function prepareCarry() {
    var keep = ((spec.carryNext || {}).keep || []).map(function (sel) { return { sel: sel, keep: true }; });
    if (spec.carryNext) spec.carryNext._keep = keep;
    ((spec.carry || {}).move || []).concat((spec.carryNext || {}).move || [], keep).forEach(function (mv) {
      mv._el = resolve(mv.sel)[0] || null;
      mv._clone = mv._el ? makeStandIn(mv._el) : null;
      // a resize (A9): this side's layout, handed to the neighbour at the cut (the `carry` answer)
      if (mv._el && mv.morph && mv.morph.cross && !mv.keep) { try { mv._snapHtml = snapshotOf(mv._el); } catch (e) { mv._snapHtml = null; } }
    });
  }
  api.standIn = makeStandIn;       // (a probe may compare a stand-in with the element it stands for)
  // Where a stand-in starts, relative to its rest, in slide px: the difference of the two rests,
  // unrounded. The stand-in is moved through its LAYOUT position (left / top), never a transform:
  // at its first frame it is laid out exactly where the element was laid out on the slide being
  // left, so the browser paints it on the same pixels at any viewport scale. (A transform is its
  // own snapping context: at 1280 × 720 a translated stand-in differed from the untransformed
  // element by MAE 3.9–4.9 inside its box, max 79 / 255; by left / top it is 0.0–0.1.) It is an
  // absolutely positioned child of #slide that nothing else is laid out against.
  function startOffset(mv) {
    var f = mv.from, r = mv.rest;
    if (Array.isArray(f) && Array.isArray(r)) return { x: f[0] - r[0], y: f[1] - r[1] };
    return { x: +mv.dx || 0, y: +mv.dy || 0 };
  }
  function newArrival(settled) {
    var st = { clones: [], rules: [], saved: [], settled: !!settled, started: false };
    st.tl = window.gsap.timeline({ paused: true, onComplete: function () { if (arrival === st) { finishArrival(); if (st.settled) post({ type: "complete" }); } } });
    return st;
  }
  // an arrival still playing — a traveller, or a settled slide's content fading in: no step is at rest until it is over
  function flying() { return !!arrival; }
  // The stand-in of one move, added to an arrival's timeline: at the place the element had on the
  // other slide when the timeline is at `at`, at rest MOVE_S later, exchanged for the original at `flip`.
  function addTraveller(st, mv, at, flip) {
    if (mv.morph && mv.morph.cross) return addCrossTraveller(st, mv, at, flip);      // an image, a shape, a chart frame, a card that changes size (A9)
    if (mv.morph) return addMorphTraveller(st, mv, at, flip);      // a box that changes size across the cut (H8): see addMorphTraveller()
    var el = liveEl(mv), slide = document.getElementById("slide");
    if (!el || !mv._clone || !slide) return false;
    var clone = mv._clone.cloneNode(true), off = startOffset(mv), ease = (spec.easing && spec.easing.move) || "power2.inOut";
    var left = parseFloat(clone.style.left) || 0, top = parseFloat(clone.style.top) || 0;
    slide.appendChild(clone); st.clones.push(clone);
    // the original is hidden by a rule on the mark the designer wrote, never by its own style attribute:
    // the build restores that attribute when it completes, and the stand-in may still be travelling
    var rule = document.createElement("style");
    rule.setAttribute("data-motion-carry", "");
    rule.textContent = '#slide [data-carry="' + String(mv.id).replace(/["\\]/g, "\\$&") + '"]{visibility:hidden !important}';
    (document.head || document.documentElement).appendChild(rule); st.rules.push(rule);
    // both are written by a tween's own setter: the frame is a function of the timeline's time
    var px = {}, p = 0, shown = 0;
    Object.defineProperty(px, "p", { get: function () { return p; }, set: function (v) { p = v;
      clone.style.left = (left + off.x * (1 - v)) + "px"; clone.style.top = (top + off.y * (1 - v)) + "px"; } });
    Object.defineProperty(px, "shown", { get: function () { return shown; }, set: function (v) { shown = v;
      rule.disabled = v >= 1; clone.style.visibility = v >= 1 ? "hidden" : ""; } });
    st.tl.fromTo(px, { p: 0 }, { p: 1, duration: moveS(mv), ease: ease, immediateRender: true }, at);
    st.tl.fromTo(px, { shown: 0 }, { shown: 1, duration: 0.001, ease: "none", immediateRender: true }, Math.max(at + moveS(mv), flip) + 0.001);
    return { clone: clone, off: off, left: left, top: top, ease: ease };
  }
  // On a settled arrival the slide's text fades in while the traveller is on its way: a line it
  // passes over is held back until it has gone by (text that arrives later is no obstacle — the
  // travel clamp's rule), then fades in behind it. → [{el, at}] for the text blocks to hold.
  function crossedText(mv, tr) {
    var slide = document.getElementById("slide"), k = slideScale(), sr = slide.getBoundingClientRect(), own = liveEl(mv), out = [];
    var w = (parseFloat(tr.clone.style.width) || 0) * k, h = (parseFloat(tr.clone.style.height) || 0) * k;
    var fn = window.gsap.parseEase(tr.ease) || function (u) { return u; }, N = 22, seen = [];
    textNodes.forEach(function (tn) {
      var host = tn.host; if (!host || !host.isConnected || seen.indexOf(host) >= 0) return; seen.push(host);
      if (own && (own === host || own.contains(host)) || host.closest("[data-motion-standin]")) return;      // its own words
      var rg = document.createRange(); rg.selectNodeContents(host);
      var rects = [].slice.call(rg.getClientRects()).filter(function (r) { return r.width > 1 && r.height > 1; });
      var last = -1;
      for (var i = 0; i <= N; i++) {
        var v = fn(i / N), x = sr.left + (tr.left + tr.off.x * (1 - v)) * k, y = sr.top + (tr.top + tr.off.y * (1 - v)) * k;
        if (rects.some(function (r) { return Math.min(x + w, r.right) - Math.max(x, r.left) > 2 && Math.min(y + h, r.bottom) - Math.max(y, r.top) > 2; })) last = i;
      }
      if (last < 0 || last >= N) return;            // never crossed — or it rests on it, which is the layout's business
      var blk = tn.block && tn.block !== slide ? tn.block : host, at = (last + 1) / N * moveS(mv);
      var had = out.filter(function (o) { return o.el === blk; })[0];
      if (had) had.at = Math.max(had.at, at); else out.push({ el: blk, at: at });
    });
    return out;
  }
  function absEnd(t) {             // when a tween of the build ends, on the build's own clock
    var e = t.startTime() + t.totalDuration() / (t.timeScale() || 1), par = t.parent;
    while (par && par !== api.tl && par.parent) { e = par.startTime() + e / (par.timeScale() || 1); par = par.parent; }
    return e;
  }
  // Forward, the first time: the slide builds while its carried element travels — beside the
  // build, never inside it. The stand-in stays until every beat that owns the element has landed.
  function startTravel(moves) {
    var st = newArrival(false);
    moves.forEach(function (mv) {
      var el = liveEl(mv), flip = moveS(mv); if (!el) return;
      spec.beats.forEach(function (b) {
        if (b._landed || !b._els) return;
        if (b.effect === "travel" && b.token) return;     // (it moves the element once the carry has handed it over at rest: not an arrival)
        b._els.forEach(function (e, i) {
          if (!(e === el || e.contains(el) || el.contains(e)) || (b._st && b._st[i] > 0)) return;      // (an owner is never in a later step: the planner's rule)
          // this member's own tweens (a group beat's other members may belong to a later step, minutes away)
          var end = 0, unit = api.units && api.units[b.id + (b._els.length > 1 ? "#" + (i + 1) : "")];
          (b._tw || []).forEach(function (t) {
            var tg = t.targets ? t.targets() : [];
            if (!tg.some(function (x) { return x && x.nodeType === 1 && (x === e || e.contains(x)); })) return;
            try { end = Math.max(end, absEnd(t)); } catch (err) {}
          });
          if (!end) end = unit ? unit[1] : memberStart(b, i, b._els.length) + Math.max(0.1, +b.dur || 0.4);
          flip = Math.max(flip, end - (api.t0 || 0));
        });
      });
      addTraveller(st, mv, 0, flip);
    });
    if (!st.clones.length) { st.tl.kill(); return; }
    st.tl.pause(0);
    arrival = st; api.moveTl = st.tl;
  }
  // what a slide has built: the top-level children of #slide that hold anything a beat owns (the
  // ground, a wash, the footer are no beat's and stay)
  function builtKids() {
    var slide = document.getElementById("slide");
    return [].slice.call(slide ? slide.children : []).filter(function (ch) {
      return !/^(script|style)$/i.test(ch.tagName) && !ch.hasAttribute("data-motion-standin") && owned.some(function (o) { return ch === o || ch.contains(o); });
    });
  }
  // Shown settled: going back, or forward again into a slide that has already played. Nothing is
  // built a second time. What the slide has built fades in as one piece (two finished slides
  // dissolving into each other are two texts on top of each other: the viewer starts this fade
  // when the outgoing slide is all but gone) — unless the stage brings the slide in whole
  // (`cover`: a push) — and a carried element travels back to its place here.
  function arriveSettled(m, moves) {
    finishArrival(); unleave();
    if ((m && m.back) || !api.stages || api.restored) toEnd(); else showStage(api.stage);
    settledIn = true;
    var st = newArrival(true), n = 0, holds = [];
    (moves || []).forEach(function (mv) {
      var tr = addTraveller(st, mv, 0, moveS(mv)); if (!tr) return;
      n += 1;
      crossedText(mv, tr).forEach(function (c) { var had = holds.filter(function (h) { return h.el === c.el; })[0]; if (had) had.at = Math.max(had.at, c.at); else holds.push(c); });
    });
    var fadeIn = function (el, at, dur) {
      if (st.saved.some(function (sv) { return sv.el === el; })) return;
      var o = parseFloat(getComputedStyle(el).opacity); if (isNaN(o)) o = 1; if (o < 0.02) return;
      st.saved.push({ el: el, style: el.getAttribute("style") });
      st.tl.fromTo(el, { opacity: 0 }, { opacity: o, duration: dur, ease: "power1.out", immediateRender: true }, at);
    };
    // text the traveller passes over waits for it (a block that is a top-level child itself simply fades in later)
    holds.forEach(function (c) { fadeIn(c.el, c.at, 0.16); });
    if (!(m && m.cover)) builtKids().forEach(function (ch) { fadeIn(ch, 0, ARRIVE_S); });
    if (st.tl.getChildren().length) { st.tl.pause(0); arrival = st; api.moveTl = st.tl; if (api.stages) postStep(); }
    else st.tl.kill();
    post({ type: "entered", first_ms: 0, landed: 0, swapped: 0, ink_ms: arrival ? ARRIVE_INK_MS : 0, moved: n, back: !!(m && m.back) });
  }
  // put an element's style attribute back as it was. (Removing it right after a tween wrote to it through
  // the CSSOM leaves `style=""` behind in Chromium; set first, then remove, is clean — and the end state
  // must be the static DOM byte for byte.)
  function putStyle(sv) {
    if (sv.style == null) { sv.el.setAttribute("style", ""); sv.el.removeAttribute("style"); }
    else sv.el.setAttribute("style", sv.style);
  }
  function finishArrival() {
    var st = arrival; if (!st) return;
    arrival = null; api.moveTl = null;
    try { st.tl.kill(); } catch (e) {}
    st.clones.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    st.rules.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    st.saved.forEach(putStyle);
    if (api.stages) postStep();        // the traveller has landed: a settled step may be told now
  }
  // The slide being LEFT through a carry cut. What it carries to the neighbour (and what is the
  // same in the same place there) is swapped for a stand-in and stays; everything else it has
  // built fades out before the stages dissolve. A finished slide is first put back to its static
  // DOM (idle motion off: a camera push would have moved the box the stand-in is laid over). A
  // slide still building is frozen where it is — its content fades from whatever it shows, and
  // the kept element's stand-in fades up from as much of the element as was on stage.
  function unleave() {
    var st = leaveState; if (!st) return;
    leaveState = null; api.leaveTl = null;
    try { st.tl.kill(); } catch (e) {}
    st.clones.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    st.saved.forEach(putStyle);
    if (st.froze) toEnd();             // left in mid-build: that build is over (it would have ended unseen)
  }
  function leave(m) {
    if (!api.tl || !window.gsap) { post({ type: "left", kept: 0 }); return; }
    finishArrival(); unleave();
    var slide = document.getElementById("slide"), st = { clones: [], saved: [], froze: false, tl: window.gsap.timeline({ paused: true }) };
    stopIdle();
    if (api.restored || api.tl.progress() >= 1) { restoreAll(); api.restored = true; }
    else if (!api.tl.paused()) { api.tl.pause(); st.froze = true; }
    var dur = Math.max(0.05, LEAVE_SHARE * (+m.ms || 200) / 1000);      // over before the stages have dissolved, whatever the frame cadence
    var nx = spec.carryNext || {};
    carryWith(m.to).concat(nx.to === m.to ? (nx._keep || []) : []).forEach(function (mv) {
      var el = liveEl(mv); if (!el || !mv._clone) return;
      var clone = mv._clone.cloneNode(true), now = shownOpacity(el);
      slide.appendChild(clone); st.clones.push(clone);
      var rest = parseFloat(getComputedStyle(clone).opacity); if (isNaN(rest)) rest = 1;
      st.saved.push({ el: el, style: el.getAttribute("style") }); el.style.visibility = "hidden";
      if (now < rest - 0.02) st.tl.fromTo(clone, { opacity: now }, { opacity: rest, duration: dur, ease: "power1.out", immediateRender: true }, 0);
    });
    builtKids().forEach(function (ch) {
      var o = parseFloat(getComputedStyle(ch).opacity); if (isNaN(o)) o = 1; if (o < 0.02) return;
      st.saved.push({ el: ch, style: ch.getAttribute("style") });
      st.tl.fromTo(ch, { opacity: o }, { opacity: 0, duration: dur, ease: "power1.in", immediateRender: true }, 0);
    });
    leaveState = st; api.leaveTl = st.tl;
    if (m.held) st.tl.pause(0); else st.tl.play(0);
    post({ type: "left", kept: st.clones.length });
  }
  // ── arriving through a cut ────────────────────────────────────────────────
  // The viewer sends `enter` with the key press, before `play`. Until 2026-12 the incoming slide
  // faded in with every element still held in its from-state, so the screen washed to an empty
  // frame between two slides. Now the slide is told where the viewer comes from:
  //   * what the choreographer found the same in the same place as on that slide (spec.carry.same:
  //     same role, same box, same words) is landed at once — it never left the screen;
  //   * what holds its place but changes its words (spec.carry.place: a title or eyebrow at the
  //     same origin) arrives by a short fade with no travel, as the build starts;
  //   * a covering cut (a push, a hard cut) brings the whole title tier in with it (spec.lead),
  //     and where that tier holds nothing readable, the slide's first readable content too.
  // The build then starts at the first beat that is left. A landed beat's tweens are killed and
  // its elements put back exactly as the static DOM has them, so the end state is untouched.
  function landBeats(ids) {
    var beats = spec.beats.filter(function (b) { return ids.indexOf(b.id) >= 0 && !b._landed && b._els && b._els.length; });
    if (!beats.length) return [];
    var els = []; beats.forEach(function (b) { b._els.forEach(function (e) { els.push(e); }); });
    // a beat that lives inside a landed element (a number inside a carried card) lands with it
    spec.beats.forEach(function (b) {
      if (beats.indexOf(b) < 0 && !b._landed && b._els && b._els.length &&
          b._els.every(function (e) { return els.some(function (h) { return h !== e && h.contains(e); }); })) beats.push(b);
    });
    beats.forEach(function (b) { (b._tw || []).forEach(function (t) { t.kill(); }); b._landed = true; });
    originals.forEach(function (o) { if (els.some(function (h) { return h === o.el || h.contains(o.el); })) restoreOne(o); });
    return beats;
  }
  // How long after the build starts does this slide carry enough to read? An eyebrow is not
  // enough (three of them measured 0.06 % of the frame in ink); a title line or a paragraph is.
  // The viewer starts the build that much before the outgoing slide is gone, so the two meet.
  // Estimated from the resting text boxes: each beat's lines count from the moment they show
  // (a card's content trails its container), until they add up to 2 % of the slide's area — or
  // the title shows, which is readable on its own however short it is.
  function textArea(el) {   // the area of the text lines inside an element, on the resting slide
    var a = 0; textNodes.forEach(function (tn) { if (el === tn.host || el.contains(tn.host)) tn.rects.forEach(function (r) { a += (r[2] - r[0]) * (r[3] - r[1]); }); }); return a;
  }
  function readableArea() { var rb = document.getElementById("slide").getBoundingClientRect(); return 0.02 * rb.width * rb.height; }
  // A covering cut brings the title tier in with the stage. A slide without a title (a quote under
  // an eyebrow, a directed scene that opens on its statement) would still slide in as an empty
  // card: its lead is a label nobody can read from the back of the room. Such a slide brings its
  // first readable content too — the next beats in time, at most two of them, until a title or
  // 2 % of the slide in text is on the card. Scene machinery (a travelling token, a spotlight, an
  // emphasis) is never landed: its tweens own more than their own elements.
  function landReadable(landed) {
    var have = 0, titled = false, extra = [], need = readableArea();
    landed.forEach(function (b) { if (b.role === "title") titled = true; (b._els || []).forEach(function (el) { have += textArea(el); }); });
    var rest = spec.beats.filter(function (b) { return !b._landed && b._els && b._els.length; })
      .sort(function (x, y) { return (+x.at || 0) - (+y.at || 0); });
    for (var i = 0; i < rest.length && extra.length < 2 && !titled && have < need; i++) {
      var b = rest[i];
      if (b._landed || b.role === "emphasis" || /^(travel|spotlight|pulse|focus-pull|lift|settle|pop|enter-from)$/.test(b.effect)) continue;
      landBeats([b.id]).forEach(function (x) { extra.push(x); if (x.role === "title") titled = true; (x._els || []).forEach(function (el) { have += textArea(el); }); });
    }
    return extra;
  }
  function inkTime(rest, swapped, first) {
    var need = readableArea();
    var marks = [];
    var areaIn = textArea;
    swapped.forEach(function (b) { (b._els || []).forEach(function (el) { marks.push({ t: first + 0.06, a: areaIn(el) }); }); });
    rest.forEach(function (b) {
      var els = b._els || [], dur = Math.max(0.1, +b.dur || 0.4);
      els.forEach(function (el, i) { marks.push({ t: memberStart(b, i, els.length) + (b.followThrough ? dur * 0.45 + 0.1 : b.effect === "count-up" ? 0.15 : 0.08), a: areaIn(el), title: b.role === "title" }); });
    });
    marks.sort(function (x, y) { return x.t - y.t; });
    var sum = 0;
    for (var i = 0; i < marks.length; i++) { sum += marks[i].a; if (sum >= need || (marks[i].title && marks[i].a > 0)) return marks[i].t; }
    return marks.length ? marks[marks.length - 1].t : first;
  }
  function enter(m) {
    if (!api.tl) { post({ type: "entered", first_ms: 0, landed: 0, swapped: 0 }); return; }
    unleave();
    // the carry cut (the viewer says so, and only between the planned pair): what travels in from the slide being left
    var moves = (m && m.carry) ? carryWith(m.from).filter(function (mv) { return mv._clone; }) : [];
    moves.forEach(function (mv) { mv._snap = (m && m.snap && typeof m.snap[mv.id] === "string") ? m.snap[mv.id] : null; });     // (A9: the other side's layout of a resized element)
    // Going back — or forward again into a slide that has already played, with something carried in:
    // the slide is shown settled, never built a second time; only its traveller moves.
    if ((m && m.back) || ((api.entered || api.restored) && moves.length)) { arriveSettled(m, moves); return; }
    if (!api.entered) {
      finishArrival(); settledIn = false;
      // First shown by going back (the viewer loads the slide afresh and shows it settled), and now entered
      // forward for the first time: its DOM is the resting one, the word splits and born tokens are gone.
      // Built again, as showStage() does — a rewound timeline would animate nodes no longer on the page, and
      // `restored` left standing made `play` take the slide for one at rest: it froze on its first frame.
      if (api.restored) rebuild();
      api.entered = true;
      var c = spec.carry || {}, same = !!(m && m.from && c.from === m.from);
      // a carried element that is a beat of its own does not build: it is on stage already
      var own = [];
      // (a travel that moves the element — `token` — is not its arrival: it still plays, once the carry has landed it)
      moves.forEach(function (mv) { spec.beats.forEach(function (b) { if (b._els && b._els.length === 1 && b._els[0] === liveEl(mv) && !(b.effect === "travel" && b.token)) own.push(b.id); }); });
      var landed = landBeats(((m && m.cover) ? (spec.lead || []) : []).concat(same ? (c.same || []) : []).concat(own));
      if (m && m.cover) landed = landed.concat(landReadable(landed));
      var swapped = (same && !(m && m.cover)) ? landBeats(c.place || []) : [];
      var rest = spec.beats.filter(function (b) { return !b._landed; });
      // presenter steps: the arrival is the first step and nothing beyond it
      var stop = null;
      if (api.stages && api.stages.length > 1) {
        dropLandedStages();
        if (api.stages.length > 1) { stop = api.stages[1].start; rest = rest.filter(function (b) { return !b._st || b._st.indexOf(0) >= 0; }); }
      }
      var starts = rest.map(function (b) { return api.units && b._top && b._top.length ? Math.min.apply(null, b._top.map(function (t) { return t.startTime(); })) : Math.max(0, +b.at || 0); });
      var first = rest.length ? Math.min.apply(null, starts) : 0;
      if (stop !== null) first = rest.length ? Math.min(first, Math.max(0, stop - 0.18)) : Math.max(0, stop - 0.18);
      swapped.forEach(function (b) { (b._els || []).forEach(function (el) {
        var o = parseFloat(getComputedStyle(el).opacity); if (isNaN(o)) o = 1;
        api.tl.fromTo(el, { opacity: 0 }, { opacity: o, duration: stop !== null ? Math.max(0.01, Math.min(0.16, stop - first - 0.005)) : 0.16, ease: "power1.out", immediateRender: true }, first); }); });
      api.t0 = Math.max(0, first - 0.02);
      if (moves.length) api.t0 = Math.max(0, first - 0.2 * MOVE_S);     // the rest of the build sets off a fifth of the way into the move
      // A slide that needs longer to become readable than the cut lasts (five small labels, then
      // the text 0.8 s in) would leave the screen empty even with its build started at the key
      // press. It arrives part-built instead: the build starts as far in as it takes for the
      // readable part to land when the outgoing slide is gone (`meet`, from the viewer).
      var ink = inkTime(rest, swapped, first), meet = (m && typeof m.meet === "number" && m.meet > 0) ? m.meet / 1000 : null;
      if (stop !== null) ink = Math.min(ink, stop);
      if (meet !== null && ink - api.t0 > meet) api.t0 = Math.max(api.t0, ink - meet);
      if (stop !== null) api.t0 = Math.max(0, Math.min(api.t0, stop - 0.02));      // never past the first pause: `play` must still come to rest on it
      api.tl.pause(); api.tl.time(api.t0, true);
      if (api.stages) { api.stage = 0; api.settled = false; }
      api.arrival = { first_ms: Math.round(first * 1000), landed: landed.length, swapped: swapped.length,
                      ink_ms: Math.round(Math.max(0, ink - api.t0) * 1000) };
      if (moves.length) { startTravel(moves); api.arrival.moved = arrival ? arrival.clones.length : 0; }
    }
    post(Object.assign({ type: "entered" }, api.arrival));
    if (api.stages) postStep();
  }
  function play() {
    if (!api.tl || seekT !== null || stepK !== null) return;
    if (arrival && !arrival.started) { arrival.started = true; arrival.tl.play(); }      // the traveller's own clock (and, on a settled arrival, the content's fade)
    if (settledIn) return;                                        // shown settled: the slide itself has nothing to play
    if (api.stages && (api.settled || api.restored)) return;     // a slide waiting on a step, or already at rest: `play` is not a key press
    // (a slide whose every beat a cut carried in has nothing left to play, and GSAP completes no empty
    //  timeline: with stepping on the viewer is still told that the slide is at rest)
    if (api.stages && api.stages.length === 1 && api.tl.duration() - api.tl.time() < 1e-4) { api.settled = true; postStep(); return; }
    api.tl.play();
  }
  // Forward. At rest between two steps: play the next one (it stops by itself at the next pause,
  // or at the end). While a step is still building: bring it to rest at once — a second press is
  // never lost and never skips a step the room has not seen.
  function nextStep() {
    if (!api.tl) return;
    if (!api.stages) { if (api.tl.paused()) api.tl.play(); return; }
    var last = api.stages.length - 1;
    if (flying()) { var wasSettled = api.settled; finishArrival(); if (wasSettled) return; }   // the carried element lands at once; the press is not a step
    if (api.settled) {
      if (api.stage >= last) return;                               // the slide is complete: leaving it is the viewer's move
      api.stage += 1; api.settled = false; postStep(); api.tl.play();
    } else if (api.stage >= last) { api.tl.pause(); api.tl.progress(1); }   // (not suppressed: the completion restores the DOM and reports)
    else { api.tl.pause(); api.tl.time(stageSettle(api.stage), true); api.settled = true; postStep(); }
  }
  // Back: the previous settled step, at once (an arrival played backwards reads as an undo).
  // From the first step there is nothing to go back to here: the viewer goes to the slide before.
  function prevStep() {
    if (!api.tl || !api.stages || api.stage <= 0) return;
    showStage(api.stage - 1);
  }
  function showStage(g) {
    finishArrival(); unleave();
    var last = api.stages.length - 1;
    if (g >= last) { toEnd(); return; }
    if (api.restored) rebuild();           // the slide was put back to its resting DOM: build it again, in the same task (no frame in between)
    stopIdle(); api.tl.pause(); api.tl.time(stageSettle(Math.max(0, g)), true);
    api.stage = Math.max(0, g); api.settled = true; postStep();
  }
  function toEnd() {
    finishArrival(); unleave();
    stopIdle();
    if (api.tl) { api.tl.pause(); api.tl.progress(1, true); }
    restoreAll(); api.stepsDone = api.steps; api.restored = true;
    if (api.stages) { api.stage = api.stages.length - 1; api.settled = true; postStep(); }
  }
  function restart() {
    if (!api.tl) return;
    finishArrival(); unleave(); settledIn = false;
    if (api.stages) { rebuild(); api.stage = 0; api.settled = false; postStep(); api.tl.play(); return; }
    stopIdle(); restoreAll(); api.stepsDone = 0; api.tl.pause(); api.tl.progress(0); api.tl.play();
  }

  // ── one frame at a time: the video contract (H11, 2026-12) ─────────────────────────────
  // `window.__imprimatur.frame(t)` on a slide opened alone, `frame{t, rel}` from the viewer: the
  // build held at t — the `?t=` freeze, asked for after load — and, once the fonts are in, every
  // chart has drawn and two frames are painted, the answer `framed` (where the timeline stands).
  //   rel   t seconds after `play` would have started the build inside a cut: the `seek` rule
  //         (from the part-built start a cut gave it, never past the first step's rest)
  //   else  t on the timeline itself, any step; at or past its end the slide is put back to its
  //         static DOM (toEnd), so a video's last frame of a slide IS the static slide
  // The idle loop is stopped (a video holds a slide still), nothing else is touched: every frame
  // is the frame the audience saw at that moment, whatever order the frames are asked in.
  function frameAt(t, rel) {
    t = Math.max(0, +t || 0);
    return build().then(function () {
      if (api.tl && rel) {
        if (arrival) { arrival.tl.pause(); arrival.tl.time(Math.min(t, arrival.tl.duration()), true); }
        if (!settledIn) { stopIdle(); api.tl.pause(); api.tl.time(Math.max(0, Math.min((api.t0 || 0) + t, api.stages ? stageSettle(0) : api.tl.duration())), true); }
      } else if (api.tl) {
        if (t >= api.tl.duration() - 1e-6) toEnd();
        else { finishArrival(); unleave(); settledIn = false; if (api.restored) rebuild(); stopIdle(); api.tl.pause(); api.tl.time(t, true); api.restored = false; }
      }
      return framePainted();
    }).then(frameFacts);
  }
  function framePainted() {
    // (a frame Chromium does not paint — a stage still outside the viewport at the start of a push —
    //  gets no animation frame at all: each wait is capped, as page_ready.py caps its own)
    var raf = function () { return new Promise(function (r) { requestAnimationFrame(function () { r(); }); setTimeout(r, 120); }); };
    var fonts = document.fonts && document.fonts.ready ? Promise.race([document.fonts.ready, new Promise(function (r) { setTimeout(r, 3000); })]) : Promise.resolve();
    var chartsBusy = function () {
      var ec = window.echarts, busy = false;
      if (!ec || !ec.getInstanceByDom) return false;
      [].slice.call(document.querySelectorAll("[_echarts_instance_]")).forEach(function (el) {
        try { var zr = ec.getInstanceByDom(el).getZr(); if (zr && zr.animation && zr.animation.isFinished && !zr.animation.isFinished()) busy = true; } catch (e) {}
      });
      return busy;
    };
    return fonts.then(function () {
      return new Promise(function (r) { var n = 0; (function look() { if (!chartsBusy() || ++n > 120) r(); else setTimeout(look, 16); })(); });
    }).then(raf).then(raf);
  }
  // where the timeline stands, and when each beat lands on it (the export's check samples there)
  function frameFacts() {
    var tl = api.tl;
    if (!tl) return { time: 0, duration: 0, end0: 0, t0: 0, stages: null, landings: [] };
    var absEnd = function (c) { var t = c.endTime(), p = c.parent; while (p && p !== tl) { t = p.startTime() + t / (p.timeScale() || 1); p = p.parent; } return t; };
    var landings = [];
    spec.beats.forEach(function (b) {
      if (b._landed || !b._tw || !b._tw.length) return;
      var end = Math.max.apply(null, b._tw.map(absEnd));
      if (isFinite(end)) landings.push({ id: b.id, role: b.role, at: Math.round(Math.min(end, tl.duration()) * 1000) / 1000 });
    });
    var r3 = function (x) { return Math.round(x * 1000) / 1000; };
    return { time: r3(tl.time()), duration: r3(tl.duration()), t0: r3(api.t0 || 0), end0: r3(api.stages ? stageSettle(0) : tl.duration()),
             stages: api.stages ? api.stages.map(function (st, g) { return { start: r3(st.start), settle: r3(stageSettle(g)) }; }) : null,
             landings: landings };
  }
  window.__imprimatur = window.__imprimatur || {};
  window.__imprimatur.frame = function (t) { return isStatic ? framePainted().then(function () { return null; }) : frameAt(t, false); };

  // ── wiring ────────────────────────────────────────────────────────────────
  if (isStatic) return;   // nothing else happens: no veil was added, DOM untouched

  window.addEventListener("message", function (e) {
    var m = e.data;
    if (!m || m.ns !== NS) return;
    switch (m.type) {
      case "play": build().then(play); break;
      case "enter": build().then(function () { enter(m); }); break;
      case "seek": build().then(function () {
        // the traveller (and a settled arrival's fade) run on a clock of their own: the same t
        if (arrival) { arrival.tl.pause(); arrival.tl.time(Math.max(0, Math.min(+m.t || 0, arrival.tl.duration())), true); }
        // (with stepping on the build a cut starts is the first step: it comes to rest at the first pause, as `play` would)
        if (api.tl && !settledIn) { stopIdle(); api.tl.pause(); api.tl.time(Math.max(0, Math.min((api.t0 || 0) + (+m.t || 0), api.stages ? stageSettle(0) : api.tl.duration())), true); }
        post({ type: "seeked" }); }); break;
      case "frame": frameAt(m.t, !!m.rel).then(function (f) { post(Object.assign({ type: "framed" }, f)); }); break;
      case "carry?": build().then(function () {
        var mvs = api.tl ? carryWith(m["with"]).filter(function (mv) { return mv._clone && (m.arriving || !awayFromRest(mv)); }) : [], snap = {};
        // the slide being left hands over its layout of a resized element (A9): the viewer passes it to the slide arriving
        if (!m.arriving) mvs.forEach(function (mv) { if (mv._snapHtml) snap[mv.id] = mv._snapHtml; });
        post(Object.assign({ type: "carry", n: mvs.length }, Object.keys(snap).length ? { snap: snap } : {})); }); break;
      case "leave": build().then(function () { leave(m); }); break;
      case "seek-leave": if (leaveState) { leaveState.tl.pause(); leaveState.tl.time(Math.max(0, Math.min(+m.t || 0, leaveState.tl.duration())), true); } break;
      case "next-step": nextStep(); break;
      case "prev-step": prevStep(); break;
      case "to-end": build().then(function () { toEnd(); post({ type: "ended" }); }); break;
      case "restart": build().then(restart); break;
      case "set-static":
        try {
          var u = new URL(location.href);
          if (m.value) u.searchParams.set("static", "1"); else u.searchParams.delete("static");
          location.replace(u.toString());
        } catch (err) {}
        break;
    }
  });
  if (embedded) {
    document.addEventListener("keydown", function (e) {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      post({ type: "key", key: e.key, shiftKey: e.shiftKey });
      if (/^(Arrow|Page|Home|End| |Spacebar|Enter|Backspace)/.test(e.key) || e.key === " ") e.preventDefault();
    });
  }
  if (!embedded && stepsOn) {       // a stepped slide opened on its own: the same keys the viewer answers to
    document.addEventListener("keydown", function (e) {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (/^(ArrowRight|ArrowDown|PageDown| |Spacebar)$/.test(e.key)) { e.preventDefault(); if (e.shiftKey) prevStep(); else nextStep(); }
      else if (/^(ArrowLeft|ArrowUp|PageUp|Backspace)$/.test(e.key)) { e.preventDefault(); prevStep(); }
    });
  }
  build().then(function () { if (!embedded) play(); });
})();
