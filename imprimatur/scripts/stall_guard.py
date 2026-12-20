#!/usr/bin/env python3
"""stall_guard.py — a browser test that would wait forever fails instead, naming the line it is stuck on.

WHY THIS EXISTS

Playwright's `page.evaluate` has no timeout, and it awaits whatever the page hands back. A GSAP
timeline has a `then` method that resolves only when the timeline completes, so

    page.evaluate("window.__imprimaturMotion.tl.play()")      # the value is the timeline

returns only once the build has played to its end. On a timeline that stops by design (a stepped
slide waiting on its pause, a slide frozen with `?t=`) that is never: the run sits there with no CPU
and no output. One such line held a test run for eight hours. The rule for a test is: never let an
evaluate's value be the timeline (`void …tl.play()`, or a block body that returns a number). This
guard is for the next line that forgets the rule, and for any other wait without a bound.

WHAT IT DOES

`arm()` starts a watcher thread. The test calls `tick(name)` after every check; if no tick arrives
within the limit, the watcher prints one FAIL line with the last check that finished and the line of
the test file the run is stuck on, kills the browsers the run started, and exits with code 3. A
subprocess that brings its own timeout is covered with `tick(limit=…)` before it starts.

    guard = stall_guard.arm(__file__)             # once, in main()
    guard.tick("the check that just finished")    # after every check
    guard.tick(limit=330)                         # before a subprocess with timeout=300

The limit is 180 s between two checks unless IMPRIMATUR_TEST_STALL_S says otherwise.
"""
import linecache
import os
import signal
import subprocess
import sys
import threading
import time

EXIT_CODE = 3
DEFAULT_S = 180.0


def _limit():
    try:
        v = float(os.environ.get("IMPRIMATUR_TEST_STALL_S", ""))
        return v if v > 0 else DEFAULT_S
    except ValueError:
        return DEFAULT_S


def _descendants(pid):
    """Every process below `pid` (the Playwright driver, the browser, its helpers), deepest first."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    kids = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            kids.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = [], [pid]
    while todo:
        for k in kids.get(todo.pop(), []):
            found.append(k)
            todo.append(k)
    return found[::-1]


class Guard:
    def __init__(self, test_file, limit=None):
        self.file = os.path.abspath(test_file)
        self.limit = float(limit) if limit else _limit()
        self.last = None            # the last check that finished
        self.ticks = 0
        self.longest = 0.0          # the longest wait between two ticks so far, seconds
        self._since = time.monotonic()
        self._deadline = self._since + self.limit
        self._window = self.limit
        self._main = threading.main_thread().ident
        # Playwright's sync API parks the test's own stack in a suspended greenlet while its event
        # loop runs: the thread's current frame is the loop, not the test. Keep the greenlet.
        try:
            import greenlet
            self._fiber = greenlet.getcurrent()
        except Exception:
            self._fiber = None
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._watch, name="stall-guard", daemon=True)
        self._thread.start()

    def tick(self, name=None, limit=None):
        """A check finished (`name`), or a bounded wait is about to start (`limit` seconds)."""
        now = time.monotonic()
        with self._lock:
            self.longest = max(self.longest, now - self._since)
            self._since = now
            if name is not None:
                self.last = name
                self.ticks += 1
            self._window = float(limit) if limit else self.limit
            self._deadline = now + self._window

    def disarm(self):
        with self._lock:
            self._deadline = None

    # ── the watcher ──────────────────────────────────────────────────────────
    def _frames(self):
        out = []
        f = getattr(self._fiber, "gr_frame", None) if self._fiber is not None else None
        if f is None:
            f = sys._current_frames().get(self._main)
        while f is not None:
            out.append((os.path.abspath(f.f_code.co_filename), f.f_lineno, f.f_code.co_name))
            f = f.f_back
        return out

    def where(self):
        """The innermost line of the test file the main thread is in, as `file:line  source`."""
        frames = self._frames()
        for path, line, _ in frames:
            if path == self.file:
                src = (linecache.getline(path, line) or "").strip()
                return f"{os.path.basename(path)}:{line}  {src[:160]}"
        if frames:
            return f"{os.path.basename(frames[0][0])}:{frames[0][1]} in {frames[0][2]} (no frame of the test file on the stack)"
        return "unknown (no stack)"

    def _watch(self):
        while True:
            time.sleep(0.5)
            with self._lock:
                d, window = self._deadline, self._window
            if d is not None and time.monotonic() > d:
                self._fail(window)

    def _fail(self, window):
        after = f"after the check “{self.last}”" if self.last else "before the first check"
        try:
            where = self.where()
        except Exception as ex:                      # the report must not be what hangs
            where = f"unknown ({ex})"
        sys.stdout.write(f"FAIL  STALLED: nothing finished for {window:.0f} s {after} — stuck at {where}\n")
        sys.stdout.write(f"\n{self.ticks} check(s) finished, then the run stalled (stall_guard, exit {EXIT_CODE})\n")
        sys.stdout.flush()
        for pid in _descendants(os.getpid()):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        os._exit(EXIT_CODE)


def arm(test_file, limit=None):
    return Guard(test_file, limit)


if __name__ == "__main__":
    # Self-check, used by test_motion.py: `stall_guard.py --selftest sleep` stalls in plain Python,
    # `--selftest thenable` stalls the way the eight-hour run did (an evaluate handed a thenable that
    # never resolves). Both must exit 3 within the limit and name this file's line.
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        g = arm(__file__, limit=float(sys.argv[3]) if len(sys.argv) > 3 else 2.0)
        if sys.argv[2] == "sleep":
            g.tick("the one before")
            time.sleep(600)
        elif sys.argv[2] == "thenable":
            from playwright.sync_api import sync_playwright
            g.tick(limit=120)                 # the launch is a bounded wait of its own, not the stall under test
            with sync_playwright() as pw:
                page = pw.chromium.launch().new_page()
                g.tick("the one before")      # after the launch: a slow launch under load is not the stall (2026-12-19)
                page.evaluate("({then: function () {}})")      # a thenable that never resolves
        print("not stalled")
        sys.exit(0)
    print(__doc__)
