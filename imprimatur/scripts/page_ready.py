#!/usr/bin/env python3
"""
A page is read once it IS the page: `load`, then a readiness poll. No `networkidle`, no fixed sleep.

Until 2026-12 every render tool waited for `networkidle` (the network quiet for 500 ms, so at least
half a second per page however fast the page was) and then slept 250–600 ms more "for the Tailwind
CDN" or "for ECharts". On an 11-slide deck that was most of qa's 31 s and of the exports' 85 s, and
neither wait proves anything: a page whose stylesheet failed goes quiet too (choreograph.py, READY_JS).
This module waits for the facts themselves, and for nothing else:

  * the document has fired `load` (scripts, stylesheets and images of the document are in);
  * no request the page started is still in flight (a font a stylesheet asked for, a background
    image, a script or a stylesheet added at run time) — counted from Playwright's own request events;
  * where the slide loads the Tailwind runtime (the CDN script): the runtime has written its
    stylesheet, and the styles have stopped changing (two looks in a row the same);
  * a layout has been forced (so every font the page uses has been asked for) and the fonts are in;
  * every <img> is complete and decoded;
  * every ECharts instance on the page has finished its own animation (zrender's `isFinished()`);
  * then two frames are drawn.

A page that is not ready within `limit_s` is read as it is, as the old waits did (they never failed
a page either); `wait_ready` returns the reason so a caller can say so.

Usage:
    from page_ready import goto_ready, wait_ready
    goto_ready(page, "file://" + path)            # instead of goto(..., wait_until="networkidle") + sleep
"""
import hashlib
import os
import time

READY_S = 15.0      # the longest a page is waited for before it is read as it is
POLL_MS = 20        # between two looks (a poll interval, not a settle: nothing waits it out once ready)

# One look at the page, synchronous: why it is not ready yet (null: ready) and a signature of its styles.
PROBE_JS = r"""
() => {
  if (document.readyState !== 'complete') return {why: 'the document has not finished loading', sig: ''};
  const runtimes = [...document.querySelectorAll('script[src]')].filter(s => /tailwindcss/.test(s.src) && !/^text\/plain/i.test(s.type || ''));
  const written = [...document.querySelectorAll('style')].filter(s => (s.textContent || '').includes('--tw-')).map(s => s.textContent.length).join(',');
  const sig = written + '|' + document.styleSheets.length + '|' + document.getElementsByTagName('*').length;
  if (runtimes.length) {
    if (typeof window.tailwind === 'undefined') return {why: 'the Tailwind runtime has not run', sig};
    if (!written) return {why: 'the Tailwind runtime has not written its stylesheet', sig};
  }
  void (document.body && document.body.offsetHeight);          // a layout: every font in use is asked for now
  if (document.fonts && document.fonts.status === 'loading') return {why: 'fonts are loading', sig};
  const imgs = [...document.images].filter(i => !i.complete);
  if (imgs.length) return {why: 'an image is loading: ' + (imgs[0].currentSrc || imgs[0].src).slice(-80), sig};
  if (typeof window.echarts !== 'undefined' && window.echarts && window.echarts.getInstanceByDom) {
    for (const el of document.querySelectorAll('[_echarts_instance_]')) {
      let busy = false;
      try { const inst = window.echarts.getInstanceByDom(el), zr = inst && inst.getZr && inst.getZr();
            busy = !!(zr && zr.animation && typeof zr.animation.isFinished === 'function' && !zr.animation.isFinished()); } catch (e) {}
      if (busy) return {why: 'a chart is still drawing', sig};
    }
  }
  return {why: null, sig};
}
"""

# The last step once the page is ready: decoded images, the fonts promise, two frames drawn.
SETTLE_JS = r"""
async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const frame = () => Promise.race([new Promise(r => requestAnimationFrame(() => r())), sleep(250)]);
  await Promise.all([...document.images].map(i => (i.decode ? i.decode().catch(() => {}) : null)));
  if (document.fonts && document.fonts.ready) await Promise.race([document.fonts.ready, sleep(3000)]);
  await frame(); await frame();
  return true;
}
"""


class _Requests:
    """Requests in flight on one page, from Playwright's own events (they are delivered while any
    call on the page runs, so each look at the page also brings the counter up to date)."""

    def __init__(self, page):
        self.live, self.done = set(), []
        page.on("request", lambda r: self.live.add(id(r)))
        page.on("requestfinished", self._finished)
        page.on("requestfailed", lambda r: self.live.discard(id(r)))

    def _finished(self, r):
        self.live.discard(id(r))
        self.done.append(r.url)

    def clear(self):
        self.live.clear()
        del self.done[:]


def track(page):
    """The page's request counter, attached once (before its first navigation, ideally)."""
    t = getattr(page, "_imprimatur_requests", None)
    if t is None:
        t = _Requests(page)
        try:
            setattr(page, "_imprimatur_requests", t)
        except Exception:       # a wrapper that takes no attributes: count for this call only
            pass
    return t


def wait_ready(page, limit_s=READY_S):
    """Poll until the page is ready (see the module doc). → None when ready, else the reason it
    was read anyway after `limit_s`."""
    req = track(page)
    t0, last, same, why = time.time(), None, 0, "not looked at"
    while True:
        try:
            look = page.evaluate(PROBE_JS)
        except Exception as e:      # a navigation under way: look again
            look = {"why": f"the page could not be read ({str(e).splitlines()[0][:80]})", "sig": None}
        why = look.get("why") or (f"{len(req.live)} request(s) in flight" if req.live else None)
        if why is None:
            same = same + 1 if look.get("sig") == last else 0
            last = look.get("sig")
            if same >= 1:           # two looks in a row ready, with the same styles
                break
        else:
            same, last = 0, None
        if time.time() - t0 > limit_s:
            break
        page.wait_for_timeout(POLL_MS)
    try:
        page.evaluate(SETTLE_JS)
    except Exception:
        pass
    return None if why is None else why


def goto_ready(page, url, limit_s=READY_S, timeout=None):
    """page.goto(url) to `load`, then wait_ready(). Returns what goto returned (the response)."""
    req = track(page)
    req.clear()
    kw = {"wait_until": "load"}
    if timeout is not None:
        kw["timeout"] = timeout
    resp = page.goto(url, **kw)
    wait_ready(page, limit_s)
    return resp


def loaded_files(page, base_url=None):
    """The local files the page loaded since its last goto_ready: file:// URLs, and URLs under
    `base_url` (a server that serves the filesystem root, as the PDF export's does) → sorted paths."""
    from urllib.parse import unquote, urlparse
    out = set()
    for u in track(page).done:
        if u.startswith("file://"):
            p = unquote(urlparse(u).path)
        elif base_url and u.startswith(base_url):
            p = unquote(urlparse(u).path)
        else:
            continue
        if os.path.isfile(p):
            out.add(os.path.abspath(p))
    return sorted(out)


def fingerprint(paths):
    """{path: sha256} of files (a render's inputs), to tell later whether the render still stands."""
    out = {}
    for p in paths:
        h = hashlib.sha256()
        try:
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 16), b""):
                    h.update(chunk)
            out[p] = h.hexdigest()
        except OSError:
            out[p] = None
    return out


def fingerprint_holds(fp):
    """True when every file of a fingerprint() is still there with the same content."""
    return bool(fp) and fingerprint(list(fp)) == fp
