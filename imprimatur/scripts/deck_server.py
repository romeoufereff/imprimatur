#!/usr/bin/env python3
"""
The deck preview over localhost, and the one rule both deck servers share: a server that was
started for a review ends when the owner's acceptance is on record.

    imprimatur preview --deck-dir D [--port 8934]      (deck_server.py --deck-dir D)

Why a rule: both servers run in the background of the session that drives the deck. On the clean
run of 2026-12-20 the deck was exported and handed over at minute 57 of the session; the review
server kept it open for another 88 minutes, and the notice that it had ended woke the session with
its whole context to be cached again ($1.08 for one line). Nobody stops a server they no longer
see, so the server watches the deck instead: deck-state.json → review.accepted turning true
(`imprimatur next --record accepted`) stops it. A server started on a deck that is already
accepted keeps running until the acceptance is withdrawn and given again, or Ctrl+C.
The deck itself needs no server afterwards: index.html plays from the folder.
"""
import argparse
import functools
import http.server
import json
import os
import sys
import threading
import time

EVERY = 2.0             # seconds between two looks at deck-state.json


def accepted(deck):
    """review.accepted in deck-state.json; None while the file cannot be read (mid-write)."""
    try:
        with open(os.path.join(deck, "deck-state.json"), encoding="utf-8") as f:
            return bool(((json.load(f) or {}).get("review") or {}).get("accepted"))
    except (OSError, ValueError, AttributeError):
        return None


def stop_when_accepted(httpd, deck, every=EVERY, say=print):
    """Shut `httpd` down once the acceptance goes on record after now. Returns the watching thread
    (a daemon: it never keeps the process alive)."""
    deck = str(deck)
    before = accepted(deck)

    def watch():
        was = bool(before)
        while True:
            time.sleep(every)
            now = accepted(deck)
            if now is None:
                continue
            if now and not was:
                say("The acceptance is on record: this server has stopped. The deck plays from its "
                    "index.html; `imprimatur review` serves the review page again.", flush=True)
                httpd.shutdown()
                return
            was = now

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    return t


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def open_server(deck, port):
    """A server on `port`, or on the first free one of the next twenty."""
    handler = functools.partial(_Quiet, directory=deck)
    for p in range(port, port + 20):
        try:
            return http.server.ThreadingHTTPServer(("127.0.0.1", p), handler)
        except OSError:
            continue
    raise SystemExit(f"imprimatur preview: no free port in {port}-{port + 19}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imprimatur preview", description=__doc__.split("\n\n")[0].strip())
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--port", type=int, default=8934)
    a = ap.parse_args(argv)
    deck = os.path.abspath(os.path.expanduser(a.deck_dir))
    if not os.path.isfile(os.path.join(deck, "index.html")):
        print(f"imprimatur preview: no index.html in {deck}: run imprimatur run 7 first", file=sys.stderr)
        return 2
    httpd = open_server(deck, a.port)
    print(f"Preview at http://localhost:{httpd.server_address[1]}/index.html "
          "(it stops by itself once the acceptance is on record)", flush=True)
    stop_when_accepted(httpd, deck)
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
