#!/usr/bin/env python3
"""
Line breaks and the type ramp, read from the render (run by render_checks.py, so qa.py, the
stop gate and brand-audit).

Nothing in the engine looked at how text wraps: a paragraph could end on one word under a
1600 px measure, a title could break as "Three things changed this / quarter", and a slide
could set its title two pixels above its body — every other check passes all three. This
script reads each text block's rendered lines (one Range rectangle per word, grouped into
lines by their vertical band, the way the PPTX exporter reads them) and the computed sizes.

  linebreak.straggler           a paragraph of 2+ lines whose last line is ONE word filling
                                ≤ 30 % of the widest line, in a column wide enough
                                (≥ 30 characters) that the wrap could have done better.
  linebreak.unbalanced-heading  a heading (h1–h6) of 2–3 lines whose last line is one word,
                                under half the width of the line above (column ≥ 20 chars).
  type-ramp.flat                one size per role — the body (text outside headings, at the
                                size most of its characters use) and each heading level h1–h6
                                — and the largest step between adjacent sizes from the body
                                up is under `textLayout.minRampStep` (1.25); a slide whose
                                headings all sit at or below the body is flat at 1.00.
                                Needs ≥ 20 characters of body text and a heading.

Skipped, as the reference detector does: blocks of fewer than 3 words, text set
`text-wrap: pretty` (stragglers) or `balance` (headings), blocks holding an authored <br>,
white-space: nowrap/pre, SVG text, screen-reader-only text, and invisible elements.

Severity per rule from the pack's optional `textLayout` block — "off", "warn" (default) or
"fail" — so a pack can gate on them once its own templates are clean:
    "textLayout": {"straggler": "warn", "unbalancedHeading": "warn", "flatTypeRamp": "warn",
                   "minRampStep": 1.25}
Findings carry a check id and are waivable (waivers.py).

Usage: check_text_layout.py [FILE...]   (no files: the active pack's templates) [--json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from charts_still import still_charts  # noqa: E402
from ds_config import load  # noqa: E402

DEFAULTS = {"straggler": "warn", "unbalancedHeading": "warn", "flatTypeRamp": "warn",
            "minRampStep": 1.25}
IDS = {"straggler": "linebreak.straggler", "unbalancedHeading": "linebreak.unbalanced-heading",
       "flatTypeRamp": "type-ramp.flat"}

LAYOUT_JS = r"""
(cfg) => {
  const root = document.getElementById('slide') || document.body;
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'svg', 'SVG']);
  const isBlockish = (el) => {
    const d = getComputedStyle(el).display;
    return !(d === 'inline' || d === 'contents');
  };
  const hiddenEl = (el) => {
    for (let n = el; n && n !== document.documentElement; n = n.parentElement) {
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return true;
      if (n.classList && (n.classList.contains('sr-only') || n.classList.contains('visually-hidden'))) return true;
      const r = n.getBoundingClientRect();
      if ((cs.overflow === 'hidden' || cs.clip !== 'auto') && r.width <= 2 && r.height <= 2) return true;
    }
    return false;
  };
  // every visible text node's nearest block container
  const blocks = new Map();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (t) => {
      if (!t.textContent.trim()) return NodeFilter.FILTER_REJECT;
      for (let p = t.parentElement; p && p !== root.parentElement; p = p.parentElement) {
        if (SKIP.has(p.tagName) || p.closest('svg')) return NodeFilter.FILTER_REJECT;
      }
      return NodeFilter.FILTER_ACCEPT;
    }
  });
  let t;
  while ((t = walker.nextNode())) {
    let b = t.parentElement;
    while (b && b !== root && !isBlockish(b)) b = b.parentElement;
    if (!b) continue;
    if (!blocks.has(b)) blocks.set(b, []);
    blocks.get(b).push(t);
  }
  const out = { blocks: [] };
  for (const [el, texts] of blocks) {
    if (hiddenEl(el)) continue;
    const cs = getComputedStyle(el);
    const words = [];
    for (const tn of texts) {
      const s = tn.textContent; const re = /\S+/g; let m;
      while ((m = re.exec(s)) !== null) {
        const r = document.createRange();
        r.setStart(tn, m.index); r.setEnd(tn, m.index + m[0].length);
        const rects = [...r.getClientRects()].filter(x => x.width > 0 && x.height > 0);
        if (!rects.length) continue;
        const fs = parseFloat(getComputedStyle(tn.parentElement).fontSize) || 0;
        // a word broken across two lines by a hyphen: its rects span both lines; keep the first
        const x = rects[0];
        words.push({ w: m[0], l: x.left, r: x.right, t: x.top, b: x.bottom, fs });
      }
    }
    if (!words.length) continue;
    // group into lines by vertical band overlap (half the word height)
    const lines = [];
    for (const w of words) {
      const h = w.b - w.t;
      const line = lines.find(L => Math.min(L.b, w.b) - Math.max(L.t, w.t) > h / 2);
      if (line) { line.l = Math.min(line.l, w.l); line.r = Math.max(line.r, w.r);
                  line.t = Math.min(line.t, w.t); line.b = Math.max(line.b, w.b); line.n++; }
      else lines.push({ l: w.l, r: w.r, t: w.t, b: w.b, n: 1, first: words.indexOf(w) });
    }
    lines.sort((a, b) => a.t - b.t);
    const hEl = el.closest('h1,h2,h3,h4,h5,h6');
    const heading = !!hEl;
    const tw = (cs.textWrap || '') + ' ' + (cs.textWrapStyle || '');
    const text = texts.map(x => x.textContent).join(' ').replace(/\s+/g, ' ').trim();
    const sizes = {};
    for (const w of words) { const k = Math.round(w.fs); sizes[k] = (sizes[k] || 0) + w.w.length; }
    out.blocks.push({
      tag: el.tagName.toLowerCase(), heading, role: hEl ? hEl.tagName.toLowerCase() : 'body',
      text: text.slice(0, 120),
      chars: text.replace(/\s/g, '').length, words: words.length,
      lastWord: words[words.length - 1].w,
      lines: lines.map(L => ({ w: Math.round((L.r - L.l) * 10) / 10, n: L.n })),
      pretty: /pretty/.test(tw), balance: /balance/.test(tw),
      nowrap: /^(nowrap|pre)$/.test(cs.whiteSpace),
      br: !!el.querySelector('br'), sizes,
      fontSize: parseFloat(cs.fontSize) || 0,
    });
  }
  return out;
}
"""


def settings(ds):
    cfg = dict(DEFAULTS)
    block = ds.get("textLayout", {}) if ds is not None else {}
    for k, v in (block or {}).items():
        if k in cfg:
            cfg[k] = v
    for k in ("straggler", "unbalancedHeading", "flatTypeRamp"):
        v = str(cfg[k]).lower()
        cfg[k] = v if v in ("off", "warn", "fail") else "warn"
    cfg["minRampStep"] = float(cfg["minRampStep"])
    return cfg


def _clip(s, n=70):
    return s if len(s) <= n else s[: n - 1] + "…"


def judge(data, cfg):
    """Findings from the page's block measurements. Pure, so it is unit-testable."""
    out = []
    blocks = data.get("blocks", [])
    for b in blocks:
        lines = b["lines"]
        if len(lines) < 2 or b["words"] < 3 or b["nowrap"] or b["br"]:
            continue
        widest = max(L["w"] for L in lines) or 1
        last = lines[-1]
        total_w = sum(L["w"] for L in lines) or 1
        col_chars = b["chars"] / total_w * widest
        lone = last["n"] == 1
        if b["heading"]:
            if cfg["unbalancedHeading"] == "off" or b["balance"] or len(lines) > 3 or not lone:
                continue
            above = lines[-2]["w"] or 1
            if last["w"] >= 0.5 * above or col_chars < 20:
                continue
            out.append({"check": IDS["unbalancedHeading"], "severity": cfg["unbalancedHeading"].upper(),
                        "text": f'<{b["tag"]}> "{_clip(b["text"])}" breaks with "{b["lastWord"]}" alone on '
                                f'the last of {len(lines)} lines ({round(last["w"] / above * 100)}% of the line '
                                f'above) — text-wrap: balance, or rewrite to fit'})
        else:
            if cfg["straggler"] == "off" or b["pretty"] or not lone:
                continue
            if last["w"] > 0.3 * widest or col_chars < 30:
                continue
            out.append({"check": IDS["straggler"], "severity": cfg["straggler"].upper(),
                        "text": f'<{b["tag"]}> "{_clip(b["text"])}" ends with "{b["lastWord"]}" alone on '
                                f'the last of {len(lines)} lines ({round(last["w"] / widest * 100)}% of the '
                                f'measure) — text-wrap: pretty, or edit the last sentence'})

    if cfg["flatTypeRamp"] != "off":
        # one size per role, the way the reference detector reads a page: the body (all text
        # outside headings) and each heading level, each at the size most of its characters
        # are set in. Comparing every size on the slide instead read a rich ramp
        # (28/34/40/44/48 px) as flat because its neighbours sit close together.
        role_chars = {}
        for b in blocks:
            for k, n in b["sizes"].items():
                d = role_chars.setdefault(b.get("role", "h" if b["heading"] else "body"), {})
                d[int(k)] = d.get(int(k), 0) + n
        body_sizes = role_chars.pop("body", {})
        if sum(body_sizes.values()) >= 20 and role_chars:
            body = max(body_sizes, key=lambda k: (body_sizes[k], -k))
            heads = {r: max(d, key=lambda k: (d[k], k)) for r, d in role_chars.items() if sum(d.values()) >= 3}
            ramp = sorted({body} | {v for v in heads.values() if v >= body})
            steps = [ramp[i + 1] / ramp[i] for i in range(len(ramp) - 1)]
            step = max(steps) if steps else 1.0
            if heads and step < cfg["minRampStep"]:
                named = ", ".join(f"{r} {v}px" for r, v in sorted(heads.items(), key=lambda x: -x[1]))
                out.append({"check": IDS["flatTypeRamp"], "severity": cfg["flatTypeRamp"].upper(),
                            "text": f"flat type ramp: body {body}px, {named} — largest step "
                                    f"{step:.2f}:1 < {cfg['minRampStep']:g}:1; give the title a clear "
                                    f"step above the body",
                            "step": round(step, 3), "ramp": ramp})
    return out


def analyze_page(page, ds):
    """(findings, measurements) for the loaded page; findings carry check/severity/text."""
    cfg = settings(ds)
    data = page.evaluate(LAYOUT_JS, cfg)
    return judge(data, cfg), data


def format_report(name, findings):
    lines = []
    for f in findings:
        lines.append(f"  {f['severity'].lower() if f['severity'] == 'WARN' else 'FAIL'}  "
                     f"{f['check']}: {f['text']}")
    return lines


def main():
    import _targets
    from playwright.sync_api import sync_playwright
    ds = load()
    args, targets = _targets.parse(__doc__.strip().split("\n")[0], ds.templates_dir,
                                   extra=lambda ap: ap.add_argument("--json", action="store_true"))
    cw, ch = ds.canvas
    results, n_fail, n_warn = {}, 0, 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": cw, "height": ch})
        still_charts(page)          # a chart drawn at run time is drawn whole, at once (charts_still.py)
        for path in targets:
            name = os.path.basename(path)
            page.goto("file://" + os.path.abspath(path), wait_until="networkidle")
            page.evaluate("document.fonts.ready || Promise.resolve()")
            page.wait_for_timeout(400)
            found, _ = analyze_page(page, ds)
            results[name] = found
            n_fail += sum(1 for f in found if f["severity"] == "FAIL")
            n_warn += sum(1 for f in found if f["severity"] == "WARN")
            if found and not getattr(args, "json", False):
                print(name)
                for line in format_report(name, found):
                    print(line)
        browser.close()
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        print(f"\n{n_fail} text-layout FAIL(s), {n_warn} warn(s) across {len(targets)} file(s). [{ds.name}]")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
