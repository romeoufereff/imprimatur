#!/usr/bin/env python3
"""
A chart a library draws at run time is drawn whole, at once, in every browser the engine drives.

ECharts (the chart library a pack may name; the house pack's chart templates do) plays its own
entrance when a chart is set up: about one second of bars growing and sectors sweeping, on a clock
of its own, still moving some 480 ms after the page's network has gone quiet. Every static tool
waited `networkidle` plus a fixed settle and photographed whatever was there, so a chart slide
could be read, compared or exported mid-entrance: the run-to-run variation the motion checks
recorded on the data-chart templates (2026-12).

`STILL_JS` is an init script: before any script of the page runs it puts a trap on the global the
ECharts bundle creates, and wraps the `init` it then defines, so that every option the slide sets
carries `animation: false`. ECharts then draws its final picture in the same task — measured on
the four house chart files (2026-12-10): no attribute changes after DOMContentLoaded, and the SVG
byte-identical (screenshot MAE 0.0) to the end state of the animated entrance. Nothing else about
the chart changes: data, layout, colours and the slide file are the designer's.

The deck runtime (motion/motion.js) does the same for the slides it plays (choreograph.py plans a
chart's motion from this final picture); a page without ECharts is untouched.

Usage (Python):
    from charts_still import still_charts
    still_charts(page_or_context)          # before the first goto
"""

STILL_JS = r"""
(() => {
  if (window.__imprimaturChartsStill) return;
  window.__imprimaturChartsStill = true;
  const still = init => function () {
    const c = init.apply(this, arguments);
    if (c && typeof c.setOption === 'function' && !c.__imprimaturStill) {
      const set = c.setOption;
      c.setOption = function (opt) {
        const a = Array.prototype.slice.call(arguments);
        if (opt && typeof opt === 'object') a[0] = Object.assign({}, opt, {animation: false});
        return set.apply(this, a);
      };
      try { Object.defineProperty(c, '__imprimaturStill', {value: true}); } catch (e) {}
    }
    return c;
  };
  const hook = ns => {
    if (!ns || typeof ns !== 'object' || ns.__imprimaturHooked) return;
    try { Object.defineProperty(ns, '__imprimaturHooked', {value: true}); } catch (e) { return; }
    let init = ns.init, wrapped = typeof init === 'function' ? still(init) : init;
    try {
      Object.defineProperty(ns, 'init', {configurable: true, enumerable: true,
        get() { return wrapped; },
        set(f) { init = f; wrapped = typeof f === 'function' ? still(f) : f; }});
    } catch (e) {}
  };
  // the UMD bundle assigns `echarts = {}` first and fills it in afterwards: trap the global,
  // then the namespace's `init` as the bundle assigns it
  let ns = window.echarts;
  if (ns) { hook(ns); return; }
  try {
    Object.defineProperty(window, 'echarts', {configurable: true, enumerable: true,
      get() { return ns; }, set(v) { ns = v; hook(v); }});
  } catch (e) {}
})();
"""


def still_charts(target):
    """Install STILL_JS on a Playwright Page or BrowserContext (before its first navigation)."""
    target.add_init_script(STILL_JS)
    return target
