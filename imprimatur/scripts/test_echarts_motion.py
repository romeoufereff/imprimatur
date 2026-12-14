#!/usr/bin/env python3
"""Charts ECharts draws at run time: drawn whole in the static tools, every pack chart draws, and
their motion — the plan-time reader, the run-time fingerprint and its fallback, the gestures.

Pack-independent fixtures run on the ECharts build vendored under scripts/testdata/ (no network,
no npm cache). One part reads the ACTIVE pack: every template, chart and snippet file that calls
`echarts.init` must draw an <svg> with no page error (two house chart files once threw on a
doubled quote and drew nothing, and every browser stage stayed green: an empty chart has nothing
to fail).

The motion half builds a small deck of fixture charts (bar with a negative value and a named
focus, horizontal bar, stacked bar, line with an area, dots and a markLine, donut with a centre
figure and a brief focus, twelve-by-two bars, and two the reader must leave as one block: a
scatter series and a canvas chart), plans it with choreograph.py under the active pack and plays
it: the order of the plan, the geometry of a half-grown bar and a half-swept segment, the end
state against the static slide (check_motion), a seek against play, a tampered fingerprint that
must fall back to one block (and the harness saying so), and the harness's chart order.

Usage:  python3 scripts/test_echarts_motion.py        (browser; GSAP from its CDN, as the other motion tests)
"""
import glob
import hashlib
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from charts_still import STILL_JS, still_charts  # noqa: E402

ECHARTS_DIR = os.path.join(HERE, "testdata", "echarts@5.6.0")
ECHARTS = os.path.join(ECHARTS_DIR, "echarts.min.js")
ECHARTS_SHA256 = "bf4a223524e40b77c304bec67e1222cf551f14880cf42c69dc046558e11c07b1"
CDN_ECHARTS = re.compile(r"https://cdn\.jsdelivr\.net/npm/echarts@[^/]+/dist/echarts(\.min)?\.js")

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>c</title>
<script src="echarts.min.js"></script>
<style>body{{margin:0}} #slide{{position:relative;width:1920px;height:1080px;overflow:hidden;background:white;font-family:sans-serif}}</style>
</head><body><div id="slide" data-template="fixture">
<h1 style="position:absolute;left:80px;top:40px;margin:0;font-size:48px">{title}</h1>
<div id="chart" style="position:absolute;left:80px;top:160px;width:1200px;height:760px"{attrs}></div>
</div>
<script>
  const chart = echarts.init(document.getElementById('chart'), null, {{renderer: 'svg'}});
  chart.setOption({option});
</script></body></html>"""

# Options with no colours of their own (ECharts' default palette): the engine lint reads this file.
BAR = """{xAxis: {type: 'category', data: ['North', 'South', 'East', 'West']}, yAxis: {type: 'value'},
  series: [{type: 'bar', data: [120, 200, 150, 80], itemStyle: {borderRadius: [6, 6, 0, 0]}, label: {show: true, position: 'top'}}]}"""
DONUT = """{series: [{type: 'pie', radius: ['50%', '78%'], padAngle: 3, itemStyle: {borderRadius: 6, borderWidth: 2},
  label: {show: true, position: 'center', formatter: () => 'Total'},
  data: [{value: 38, name: 'Alpha'}, {value: 24, name: 'Beta'}, {value: 20, name: 'Gamma'}, {value: 18, name: 'Delta'}]}]}"""

SAMPLE_JS = r"""async (ms) => {
  const sig = () => { const s = document.querySelector('#chart svg'); return s ? s.outerHTML : ''; };
  const t0 = performance.now(); let last = sig(), changes = 0;
  while (performance.now() - t0 < ms) { await new Promise(r => requestAnimationFrame(r)); const s = sig(); if (s !== last) { changes++; last = s; } }
  return changes;
}"""


def fixture(root, name, option, title="Fixture chart", attrs=""):
    os.makedirs(root, exist_ok=True)
    if not os.path.isfile(os.path.join(root, "echarts.min.js")):
        shutil.copyfile(ECHARTS, os.path.join(root, "echarts.min.js"))
    p = os.path.join(root, name)
    open(p, "w", encoding="utf-8").write(PAGE.format(title=title, option=option, attrs=attrs))
    return p


def route_echarts(target):
    """Serve the pack's CDN ECharts from the vendored file (the test needs no npm network)."""
    body = open(ECHARTS, "rb").read()
    target.route(CDN_ECHARTS, lambda r: r.fulfill(status=200, body=body, headers={"content-type": "application/javascript"}))


HBAR = """{yAxis: {type: 'category', data: ['North', 'South', 'East']}, xAxis: {type: 'value'},
  series: [{type: 'bar', data: [120, 200, 150], label: {show: true, position: 'right'}}]}"""
NEG = """{xAxis: {type: 'category', data: ['North', 'South', 'East', 'West']}, yAxis: {type: 'value'},
  series: [{type: 'bar', data: [120, -60, 150, 80], itemStyle: {borderRadius: [6, 6, 0, 0]}, label: {show: true, position: 'top'}}]}"""
STACK = """{legend: {}, xAxis: {type: 'category', data: ['Q1', 'Q2', 'Q3', 'Q4']}, yAxis: {type: 'value'},
  series: [{name: 'Run', type: 'bar', stack: 'a', data: [40, 50, 60, 70]}, {name: 'Change', type: 'bar', stack: 'a', data: [20, 25, 30, 35]}]}"""
LINE = """{xAxis: {type: 'category', data: ['Jan', 'Feb', 'Mar', 'Apr', 'May']}, yAxis: {type: 'value'},
  series: [{name: 'Uptake', type: 'line', data: [10, 30, 25, 50, 70], areaStyle: {}, symbolSize: 10,
    markLine: {symbol: 'none', data: [{yAxis: 40, name: 'Target'}], label: {formatter: 'Target'}}}]}"""
SCATTER = """{xAxis: {}, yAxis: {}, series: [{type: 'scatter', data: [[1, 2], [3, 4], [5, 1]]}]}"""
BIG = """{xAxis: {type: 'category', data: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']}, yAxis: {type: 'value'},
  series: [{name: 'Plan', type: 'bar', data: [5, 6, 7, 8, 9, 8, 7, 6, 5, 6, 7, 8], label: {show: true, position: 'top'}},
           {name: 'Actual', type: 'bar', data: [4, 6, 8, 7, 9, 9, 6, 6, 4, 7, 8, 9], label: {show: true, position: 'top'}}]}"""

FIXTURES = [  # file, option, container attributes, the brief's Emphasis line
    ("01-neg.html", NEG, ' data-chart-focus="East"', "the north region"),
    ("02-hbar.html", HBAR, "", None),
    ("03-stack.html", STACK, "", None),
    ("04-line.html", LINE, "", None),
    ("05-donut.html", DONUT, "", "Gamma is the one to watch"),
    ("06-big.html", BIG, "", None),
    ("07-scatter.html", SCATTER, "", None),
    ("08-canvas.html", BAR, "", None),
]


def make_deck(root):
    """The fixture deck: deck-state (motion on), a brief with the Emphasis lines, the slides."""
    import json
    deck = os.path.join(root, "deck")
    for f, opt, attrs, _ in FIXTURES:
        p = fixture(deck, f, opt, title="Fixture " + f[3:-5], attrs=attrs)
        if f == "08-canvas.html":
            src = open(p, encoding="utf-8").read().replace("{renderer: 'svg'}", "{renderer: 'canvas'}")
            open(p, "w", encoding="utf-8").write(src)
    from ds_config import load
    state = {"deck": "Chart motion fixture", "design_system": load().root, "motion": {"enabled": True},
             "slides": [{"n": int(f[:2]), "file": f, "title": f, "status": "written", "template": "fixture", "visual": "chart"} for f, _, _, _ in FIXTURES]}
    json.dump(state, open(os.path.join(deck, "deck-state.json"), "w"), indent=1)
    open(os.path.join(deck, "narrative-outline.md"), "w", encoding="utf-8").write("# Narrative\n\n" + "".join(
        f"## SLIDE {int(f[:2])}: {f}\nMessage: {f}\n" + (f"Emphasis: {e}\n" if e else "") + "\n" for f, _, _, e in FIXTURES))
    return deck


def run(args, **kw):
    import subprocess
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, **kw)


def pack_chart_files():
    from ds_config import load
    ds = load()
    out = []
    for sub in ("templates", "charts", "snippets"):
        for p in sorted(glob.glob(os.path.join(ds.root, sub, "*.html"))):
            if "echarts.init" in open(p, encoding="utf-8").read():
                out.append(p)
    return ds, out


# per segment of a ring beat, in the beat's (the pen's) order: none (its wedge has no area), part, whole (no clip)
RING_JS = r"""(sels) => sels.map(s => { const el = window.__imprimaturMotion.resolve(s)[0]; if (!el) return 'missing';
  const c = el.getAttribute('clip-path'); if (!c) return 'whole';
  const id = (c.match(/#([^)"']+)/) || [])[1], w = id && document.getElementById(id), d = w && w.firstChild ? w.firstChild.getAttribute('d') || '' : '';
  const pts = new Set((d.match(/L[^LZ]+/g) || []).map(x => x.trim())); return pts.size > 1 ? 'part' : 'none'; })"""

MID_JS = r"""(sel) => {
  const m = window.__imprimaturMotion, el = m.resolve(sel)[0];
  const bb = el.getBBox ? el.getBBox() : null;
  return {d: el.getAttribute('d'), clip: el.getAttribute('clip-path'), h: bb ? bb.height : null, w: bb ? bb.width : null, info: m.info && m.info.charts};
}"""


def spec_of(deck, f):
    import choreograph
    return choreograph.read_spec(open(os.path.join(deck, f), encoding="utf-8").read())


def motion_checks(tmp, check):
    import io
    import json
    import choreograph
    from PIL import Image, ImageChops
    deck = make_deck(tmp)
    env = dict(os.environ)
    r = run([os.path.join(HERE, "choreograph.py"), "--deck-dir", deck], env=env)
    check("choreograph.py plans the fixture deck", r.returncode == 0, (r.stdout + r.stderr)[-300:])
    if r.returncode:
        return
    man = {s_["file"]: s_ for s_ in json.load(open(os.path.join(deck, "motion", "motion.json"), encoding="utf-8"))["slides"]}
    beats = lambda f, role=None: [b_ for b_ in man[f]["beats"] if (role is None and b_["role"].startswith("chart-")) or b_["role"] == role]
    first = lambda b_: float(b_["at"])
    # ── the reader and the plan ──
    for f, kinds in (("01-neg.html", ["bar"]), ("02-hbar.html", ["bar"]), ("03-stack.html", ["bar"]),
                     ("04-line.html", ["area", "line", "point"]), ("05-donut.html", ["segment"]), ("06-big.html", ["bar"])):
        read = [c for c in man[f].get("charts_read") or [] if not c.get("skipped")]
        check(f"reader: {f} read as {'/'.join(kinds)}", len(read) == 1 and read[0].get("kinds") == kinds, json.dumps(man[f].get("charts_read"))[:200])
        check(f"plan: {f} — frame first, marks, labels, annotation last (chart_findings)", not choreograph.chart_findings(man[f]), "; ".join(choreograph.chart_findings(man[f]))[:200])
        check(f"plan: {f} carries the chart's fingerprint and its one-block fallback",
              len(man[f].get("charts") or []) == 1 and all(k in man[f]["charts"][0]["print"] for k in ("v", "n", "tags", "geo")) and man[f]["charts"][0]["print"]["v"] == "5.6.0")
    for f, why in (("07-scatter.html", "scatter"), ("08-canvas.html", "canvas")):
        sk = [c for c in man[f].get("charts_read") or [] if c.get("skipped")]
        check(f"reader: {f} is left as one block, and says why ({why})", sk and why in sk[0]["skipped"] and not beats(f) and beats(f, "chartBlock"))
    neg = beats("01-neg.html", "chart-mark")
    check("bars: a negative bar grows from the axis it hangs from (origin top), the others from the bottom",
          any(isinstance(b_.get("origin"), list) and b_["origin"].count("top") == 1 for b_ in neg))
    check("bars: the spec carries the corner radii, never the box (the runtime reads the box)", all(b_.get("geo") == {"t": "rect", "r": [6, 6, 0, 0]} for b_ in neg))
    lastbar = max(neg, key=first)
    check("focus: data-chart-focus=\"East\" on the container lands East's bar last, after a breath",
          man["01-neg.html"]["charts_read"][0].get("focus") == "data-chart-focus" and "East" in (man["01-neg.html"]["charts_read"][0].get("focused") or [""])[0]
          and not isinstance(lastbar["sel"], list) and first(lastbar) - max(first(b_) for b_ in neg if b_ is not lastbar) > 0.3)
    check("focus: the brief's Emphasis line names a donut segment (Gamma): it sweeps last",
          man["05-donut.html"]["charts_read"][0].get("focus") == "brief" and "Gamma" in man["05-donut.html"]["charts_read"][0]["focused"][0])
    check("focus: the container's data-chart-focus wins over a brief Emphasis line naming another bar (\"the north region\")",
          "North" not in " ".join(man["01-neg.html"]["charts_read"][0].get("focused") or []))
    hb = beats("02-hbar.html", "chart-mark")
    check("bars: horizontal bars grow from the left", all(b_.get("origin") == "left" for b_ in hb))
    sw = beats("05-donut.html", "chart-mark")
    check("donut: every segment sweeps from its own centre, radius and angles", all(b_["effect"] == "sweep" for b_ in sw) and all(
        (g_ or {}).get("t") == "sector" for b_ in sw for g_ in (b_["geo"] if isinstance(b_["geo"], list) else [b_["geo"]])))
    lab = beats("05-donut.html", "chart-label")
    check("donut: the figure in the hole arrives with the last segment, never before", lab and min(first(x) for x in lab) >= max(first(b_) for b_ in sw))
    ln = man["04-line.html"]["beats"]
    eff = {b_["effect"] for b_ in ln if b_["role"] == "chart-mark"}
    notes = [b_ for b_ in ln if b_["role"] == "chart-note"]
    marks_end = max(float(b_["at"]) + float(b_["dur"]) + float(b_.get("stagger") or 0) * max(0, int(b_.get("n") or 1) - 1) for b_ in ln if b_["role"] in ("chart-mark", "chart-label"))
    check("line: the stroke is traced, its area and dots come with it", {"trace", "fade"} <= eff)
    check("line: the markLine is the annotation — its line drawn, then its words, after every mark has landed",
          [b_["effect"] for b_ in notes] == ["trace", "fade"] and min(first(b_) for b_ in notes) >= marks_end - 1e-6 and "Target" in (notes[-1].get("text") or ""))
    inline = {f: len(re.search(r'id="imprimatur-motion-spec"[^>]*>(.*?)</script>', open(os.path.join(deck, f), encoding="utf-8").read(), re.S).group(1).encode()) for f, *_ in FIXTURES}
    check("twelve categories × two series with labels stay under the 4 KB inline cap", inline["06-big.html"] < 4096, f"{inline['06-big.html']} B")

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        pg = still_charts(b.new_page(viewport={"width": 1920, "height": 1080}))    # (?static=1 in a browser that is not automated: ECharts would play its own entrance)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        url = lambda f, q="": "file://" + os.path.join(deck, f) + q

        def at(f, t):
            pg.goto(url(f, f"?t={t}"), wait_until="networkidle")
            pg.wait_for_function("window.__imprimaturMotion && window.__imprimaturMotion.info", timeout=15000)

        # stacked: the segment on the axis grows first
        st = beats("03-stack.html", "chart-mark")[0]
        at("03-stack.html", 0)
        ys = pg.evaluate("(sels) => sels.map(s => { const r = window.__imprimaturMotion.resolve(s)[0].getBoundingClientRect(); return [Math.round(r.left), r.bottom]; })", st["sel"])
        cols = {}
        for i, (x, bottom) in enumerate(ys):
            cols.setdefault(x, []).append((i, bottom))
        check("stacked bars: in each column the segment standing on the axis grows first, nothing grows in mid-air",
              all(min(c, key=lambda z: -z[1])[0] == min(z[0] for z in c) for c in cols.values()), str(cols)[:160])
        # a bar half-grown: rebuilt at part of its height, corners kept; the end is the original path
        bar = neg[0]["sel"][0] if isinstance(neg[0]["sel"], list) else neg[0]["sel"]
        pg.goto(url("01-neg.html", "?static=1"), wait_until="networkidle")
        rest = pg.evaluate(MID_JS, bar)
        at("01-neg.html", round(first(neg[0]) + 0.12, 3))
        mid = pg.evaluate(MID_JS, bar)
        check("grow-bar: mid-build the bar's path is rebuilt shorter (same width, corners kept), from the fingerprint-checked chart",
              mid["d"] != rest["d"] and 0 < mid["h"] < rest["h"] - 1 and abs(mid["w"] - rest["w"]) < 0.01 and " 0 0 1 " in mid["d"]
              and all(c.get("ok") for c in mid["info"] or [{}]), f"rest h {rest['h']}, mid h {mid['h']}")
        at("01-neg.html", 9)
        check("grow-bar: at the end the bar's path is the original, byte for byte", pg.evaluate(MID_JS, bar)["d"] == rest["d"])
        seg = sw[0]["sel"][0] if isinstance(sw[0]["sel"], list) else sw[0]["sel"]
        at("05-donut.html", round(first(sw[0]) + (0.03 if sw[0].get("ring") else 0.2), 3))     # (a ring's first segment is whole within ~0.08 s on the out-ease)
        m2 = pg.evaluate(MID_JS, seg)
        check("sweep: mid-build a filled segment is cut by a wedge clip", bool(m2["clip"]) and "imprimatur-sweep" in m2["clip"])
        at("05-donut.html", 9)
        check("sweep: at the end the clip is gone and so is its node",
              pg.evaluate(MID_JS, seg)["clip"] is None and not pg.evaluate("!!document.querySelector('[id^=imprimatur-sweep]')"))
        # one pen round the ring (2026-12): segments that each swept on their own clock overlapped and two
        # showed as detached wedges at 0.75 s on the house donut. In the pen's order, a segment shows only
        # once every segment before it is whole.
        rb = [b_ for b_ in sw if b_.get("ring")]
        states = []
        if rb:
            for q in range(1, 10):
                at("05-donut.html", round(first(rb[0]) + float(rb[0]["dur"]) * q / 10.0, 3))
                states.append(pg.evaluate(RING_JS, rb[0]["sel"]))
        prefix = lambda st: all(st[i] == "whole" for i, s_ in enumerate(st) for j in range(i + 1, len(st)) if st[j] != "none")
        check("donut: one pen goes round the ring (one sweep beat, ring), and a segment shows only once every segment before it is whole",
              len(rb) == 1 and len(rb[0]["sel"]) >= 2 and states and all(prefix(st) for st in states)
              and any("part" in st for st in states) and len({tuple(st) for st in states}) >= 3, str(states))
        # a seek shows what play shows: forward to t, and back to t from the end
        shots = {}
        for f in ("01-neg.html", "05-donut.html", "04-line.html"):
            t = round(first(beats(f, "chart-mark")[0]) + 0.2, 3)
            at(f, t)
            a = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
            pg.evaluate("t => { const m = window.__imprimaturMotion; m.seek(m.tl.duration()); m.seek(0); m.seek(t); }", t)
            pg.wait_for_timeout(60)
            c = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
            d = ImageChops.difference(a, c).convert("L").histogram()
            shots[f] = sum(i * n for i, n in enumerate(d)) / (a.size[0] * a.size[1])
        check("seek: t reached from the end and from the start is the same frame (bars, donut, line)", all(v < 1e-4 for v in shots.values()), str(shots))
        check("no page error while playing the charts", not errs, "; ".join(errs[:2]))

        # a chart that is not the one the plan saw: one block, and said
        src = open(os.path.join(deck, "01-neg.html"), encoding="utf-8").read()
        sp = choreograph.read_spec(src)
        sp["charts"][0]["print"]["geo"] = "tampered"
        bad = src.replace(re.search(r'(<script id="imprimatur-motion-spec"[^>]*>)(.*?)(</script>)', src, re.S).group(2),
                          json.dumps(sp, separators=(",", ":")).replace("</", "<\\/"))
        open(os.path.join(deck, "09-tampered.html"), "w", encoding="utf-8").write(bad)
        at("09-tampered.html", 0.1)
        info = pg.evaluate("({charts: window.__imprimaturMotion.info.charts, roles: window.__imprimaturMotion.spec.beats.map(b => b.role)})")
        check("fingerprint: a mismatch replaces the chart's beats by one block beat on its container, and info says why",
              info["charts"] and info["charts"][0]["ok"] is False and "geometry" in (info["charts"][0]["why"] or "")
              and "chartBlock" in info["roles"] and not any(r_.startswith("chart-") for r_ in info["roles"]), json.dumps(info)[:200])
        b.close()

    files = [f for f, *_ in FIXTURES] + ["09-tampered.html"]
    r = run([os.path.join(HERE, "check_motion.py"), "--json"] + [os.path.join(deck, f) for f in files], env=env)
    try:
        cm = json.loads(r.stdout)["files"]
    except Exception:
        cm = {}
    check("check_motion: end state = static slide (MAE 0) on every chart, the fallback too, and no finding",
          cm and all(v.get("mae") == 0.0 and not v.get("findings") for v in cm.values()),
          "; ".join(f"{k}: mae {v.get('mae')} {(v.get('findings') or [''])[0][:80]}" for k, v in cm.items() if v.get("mae") != 0.0 or v.get("findings"))[:300])
    r = run([os.path.join(HERE, "motion_harness.py"), deck, "01-neg.html", "04-line.html", "05-donut.html", "09-tampered.html", "--json"], env=env)
    try:
        hr = {x["file"]: x for x in json.loads(r.stdout[r.stdout.index("["):])}
    except Exception:
        hr = {}
    kinds = lambda f: [x["kind"] for x in (hr.get(f) or {}).get("findings") or []]
    check("harness: bars, line and donut — frame landed before any mark showed, the annotation after the marks, no finding",
          hr and all(not kinds(f) for f in ("01-neg.html", "04-line.html", "05-donut.html"))
          and all(c["frame_landed_at"] is not None and c["marks_shown_at"] is not None and c["frame_landed_at"] <= c["marks_shown_at"] + 0.051
                  for f in ("01-neg.html", "04-line.html", "05-donut.html") for c in hr[f]["charts"]),
          str({f: kinds(f) for f in hr})[:300])
    check("harness: no text scaled on any chart slide", hr and all(not x.get("text_scaled") for x in hr.values()))
    check("harness: the fallback is reported (CHART AS ONE BLOCK)", kinds("09-tampered.html") == ["CHART AS ONE BLOCK"], str(kinds("09-tampered.html")))


def main():
    from playwright.sync_api import sync_playwright
    fails, n = [], 0

    def check(name, ok, detail=""):
        nonlocal n
        n += 1
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
        if not ok:
            fails.append(name)

    check("the vendored ECharts is 5.6.0's dist/echarts.min.js, byte for byte",
          hashlib.sha256(open(ECHARTS, "rb").read()).hexdigest() == ECHARTS_SHA256)
    tmp = tempfile.mkdtemp(prefix="echarts-motion-")
    try:
        bar = fixture(tmp, "bar.html", BAR)
        donut = fixture(tmp, "donut.html", DONUT)
        with sync_playwright() as pw:
            b = pw.chromium.launch()

            # ── stage 0 · a chart drawn at run time is drawn whole, at once ───────────────
            for label, path in (("bar", bar), ("donut", donut)):
                pg = b.new_page(viewport={"width": 1920, "height": 1080})
                pg.goto("file://" + path, wait_until="domcontentloaded")
                moving = pg.evaluate(SAMPLE_JS, 1500)
                settled = pg.evaluate("document.querySelector('#chart svg').outerHTML")
                pg.close()
                pg = still_charts(b.new_page(viewport={"width": 1920, "height": 1080}))
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto("file://" + path, wait_until="domcontentloaded")
                still = pg.evaluate(SAMPLE_JS, 1500)
                drawn = pg.evaluate("document.querySelector('#chart svg').outerHTML")
                off = pg.evaluate("echarts.getInstanceByDom(document.getElementById('chart')).getOption().animation")
                pg.close()
                check(f"{label}: without the init script ECharts plays its own entrance (the drift the static tools photographed)", moving > 5, f"{moving} changes")
                check(f"{label}: with it the chart is drawn once, before DOMContentLoaded returns, and never changes", still == 0 and off is False and not errs,
                      f"{still} changes, animation={off}, errors={errs[:1]}")
                check(f"{label}: … and that picture is the animated entrance's own end state, byte for byte", drawn == settled)

            # the trap also takes a namespace that already exists when the init script runs (a second evaluation)
            pg = b.new_page()
            pg.goto("file://" + bar, wait_until="networkidle")
            pg.evaluate(STILL_JS.replace("window.__imprimaturChartsStill", "window.__again"))
            pg.evaluate("window.__c = echarts.init(document.createElement('div'), null, {renderer: 'svg', width: 100, height: 100}); __c.setOption({series: []});")
            check("an ECharts namespace that is already there is wrapped in place",
                  pg.evaluate("__c.getOption().animation") is False)
            pg.close()

            # ── every chart the active pack ships draws ────────────────────────────────────
            ds, files = pack_chart_files()
            ctx = b.new_context(viewport={"width": ds.canvas[0], "height": ds.canvas[1]})
            route_echarts(ctx)
            still_charts(ctx)
            for p in files:
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto("file://" + p, wait_until="networkidle")
                info = pg.evaluate("""() => [...document.querySelectorAll('[_echarts_instance_]')].map(el => {
                    const s = el.querySelector('svg, canvas'); return s ? s.querySelectorAll('path, text, rect, circle').length || (s.tagName === 'CANVAS' ? 1 : 0) : 0; })""")
                pg.close()
                rel = os.path.relpath(p, ds.root)
                check(f"pack chart {rel} draws ({len(info)} chart(s)) with no page error", bool(info) and all(x > 0 for x in info) and not errs,
                      f"drawn={info} errors={errs[:1]}")
            if not files:
                print(f"  (the active pack {ds.name} calls echarts.init nowhere)")
            ctx.close()
            b.close()

        # ── the motion: plan (reader), run time (fingerprint, gestures), harness ──────────
        motion_checks(tmp, check)
    finally:
        if os.environ.get("KEEP_TMP"):
            print(f"  (kept {tmp})")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"{n - len(fails)}/{n} pass" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
