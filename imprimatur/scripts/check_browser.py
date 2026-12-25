#!/usr/bin/env python3
"""
One place where the checks get a browser: a limit on how many work at once, and one browser for
several checks in a row.

WHY (measured 2026-12-23, ten slides built at once on 8 cores). A slide's motion check takes about
11 s on its own and took 75–105 s with ten builders at work; they spent 73 % of their time waiting
for checks. Every check started its own Python, Playwright driver and browser, and nothing limited
how many ran together, so the machine worked on all of them at once and finished none.

  * THE LIMIT. A check holds one of N machine-wide slots while it has a page to measure (N: 0.6 of
    the CPUs, at least two; IMPRIMATUR_CHECK_SLOTS sets it, 0 turns the limit off). The slots are
    locked files in the user's temp folder: a check that dies gives its slot back, and there is no
    server to start, to go stale or to be left running. The limit is about time, never about a
    verdict: a check that has waited WAIT_S goes ahead without a slot, and where the files cannot be
    locked (a sandbox, no fcntl) there is no limit.
  * BULK WORK STEPS ASIDE. The worker processes of a whole-deck run take a slot per slide or per cut,
    not for their whole life, and never the last one: somebody waiting on one slide gets through.
  * ONE BROWSER. Inside shared(), every open_browser() of this process uses one driver and one browser
    per set of launch flags, and only the pages are new (each opened on a context of its own, closed
    when its check is done). measure.py runs a slide's checks this way. The flags stay each check's
    own: a check never sees a browser launched differently from the one it gets alone.

    with open_browser() as browser: …                 # a slot, a driver, a browser
    with open_browser(FLAGS, bulk=True) as browser: …
    with shared(): …                                  # one slot, and each browser started once
    with slot(bulk=True): …                           # a worker that keeps its own browser
"""
import contextlib
import os
import random
import tempfile
import time

WAIT_S = 60.0        # the longest a check waits for a slot before it goes ahead without one (well inside the hooks' own limits)
POLL_S = 0.05

_state = {"depth": 0, "session": None}


def n_slots():
    try:
        return max(0, int(os.environ["IMPRIMATUR_CHECK_SLOTS"]))
    except (KeyError, ValueError):
        return max(2, round((os.cpu_count() or 4) * 0.6))      # 8 cores: 5. Ten slides at once took 27–34 s each with 4, 5 or 6 (one noise band); a whole deck alone is slower with 4


def slot_dir():
    uid = os.getuid() if hasattr(os, "getuid") else "user"
    return os.path.join(tempfile.gettempdir(), f"imprimatur-check-slots-{uid}")


def _open_slots(n):
    """The slot files, opened; [] when this machine cannot lock them (then there is no limit)."""
    try:
        import fcntl  # noqa: F401
        d = slot_dir()
        os.makedirs(d, mode=0o700, exist_ok=True)
        if hasattr(os, "getuid") and os.stat(d).st_uid != os.getuid():
            return []                                 # someone else's folder in a shared temp: not ours to lock in
        return [open(os.path.join(d, str(i)), "a") for i in range(n)]
    except (ImportError, OSError):
        return []


@contextlib.contextmanager
def slot(bulk=False):
    """Hold one of the machine's check slots; yields the seconds waited for it. Nested in a process
    that already holds one, it is free."""
    n = n_slots()
    if _state["depth"] or not n:
        _state["depth"] += 1
        try:
            yield 0.0
        finally:
            _state["depth"] -= 1
        return
    files = _open_slots(n)
    mine = files[1:] if bulk and len(files) > 1 else files[1:] + files[:1]      # slot 0 is never bulk's, and the others' last choice
    held, t0 = None, time.monotonic()
    try:
        if files:
            import fcntl
            while held is None and time.monotonic() - t0 < WAIT_S:
                for f in mine:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        held = f
                        break
                    except BlockingIOError:
                        continue
                    except OSError:                    # a file system without locks: no limit
                        held = f
                        break
                if held is None:
                    time.sleep(POLL_S * (0.5 + random.random()))
        _state["depth"] += 1
        try:
            yield time.monotonic() - t0
        finally:
            _state["depth"] -= 1
    finally:
        for f in files:
            f.close()                                  # closing gives the lock back


class _Session:
    """One Playwright driver and its browsers, by engine and launch flags."""

    def __init__(self):
        self.manager, self.pw, self.browsers = None, None, {}

    def get(self, args, engine):
        if self.pw is None:
            from playwright.sync_api import sync_playwright
            self.manager = sync_playwright()
            self.pw = self.manager.start()
        k = (engine, tuple(args))
        b = self.browsers.get(k)
        if b is None or not b.is_connected():
            b = self.browsers[k] = getattr(self.pw, engine).launch(args=list(args))
        return b

    def close(self):
        for b in self.browsers.values():
            with contextlib.suppress(Exception):
                b.close()
        if self.pw is not None:
            with contextlib.suppress(Exception):
                self.pw.stop()


@contextlib.contextmanager
def shared():
    """One slot, one driver and one browser per set of flags for everything this block checks."""
    if _state["session"] is not None:
        yield
        return
    with slot():
        s = _state["session"] = _Session()
        try:
            yield
        finally:
            _state["session"] = None
            s.close()


@contextlib.contextmanager
def open_browser(args=(), bulk=False, engine="chromium"):
    """A browser for one check. Inside shared(): the session's own, and the pages this block opened
    are closed at its end. Alone: a slot, a driver and a browser, all given back at the end."""
    s = _state["session"]
    if s is not None:
        b = s.get(args, engine)
        before = set(b.contexts)
        try:
            yield b
        finally:
            for c in b.contexts:
                if c not in before:
                    with contextlib.suppress(Exception):
                        c.close()
        return
    from playwright.sync_api import sync_playwright
    with slot(bulk):
        with sync_playwright() as pw:
            b = getattr(pw, engine).launch(args=list(args))
            try:
                yield b
            finally:
                with contextlib.suppress(Exception):
                    b.close()
