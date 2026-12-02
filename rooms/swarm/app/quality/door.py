# rooms/swarm/app/quality/door.py — the door between the room's two
# programs: the prober fetches work here and hands back what it saw.
#
# The prober talks to strangers all day and holds no secret: not the page's
# password, not the database's. The room's own program holds both and talks
# to no stranger. This socket file is the only thing they share: a folder
# of mode 700 that only these two containers mount, the socket in it of
# mode 600, the prober's mount of it read-only.
#
# One line of JSON in, one line out, three calls and nothing else:
#   {"op": "take", "n": 20}          -> {"jobs": [{"id", "h", "size", "kind"}, ...]}
#   {"op": "done", "results": [...]} -> {"written": 3}
#   {"op": "hello", "stats": {...}}  -> {"paused": false}
# A line longer than MAX_LINE, a line that is no JSON object, an unknown
# call: {"error": ...} and the connection is closed. What `done` hands in
# is checked field by field in schedule.py. The prober's statistics are
# kept as numbers only.

import json
import os
import socket
import stat
import threading

MAX_LINE = 2 * 1024 * 1024
MAX_STATS = 24


def clean_stats(given):
    """The prober's own numbers: short names, plain numbers, nothing else."""
    clean = {}
    for name, value in list(given.items())[:MAX_STATS] if isinstance(given, dict) else ():
        if (isinstance(name, str) and name.isidentifier() and len(name) <= 24
                and isinstance(value, (int, float)) and not isinstance(value, bool)
                and abs(value) < 1e15):
            clean[name] = value
    return clean


class Door:
    """The listening socket and the three calls."""

    def __init__(self, path, scheduler):
        self._path = path
        self._scheduler = scheduler
        self._sock = None
        self.stats = {}                    # what the prober last said about itself
        self.stats_at = 0.0

    def handle(self, message, now):
        """The answer to one call (a dict), or None for a call the door does not know."""
        if not isinstance(message, dict):
            return None
        op = message.get("op")
        if op == "take":
            count = message.get("n")
            if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= 200:
                return None
            return {"jobs": self._scheduler.take(count)}
        if op == "done":
            results = message.get("results")
            if not isinstance(results, list) or len(results) > 500:
                return None
            return {"written": self._scheduler.done(results)}
        if op == "hello":
            self.stats, self.stats_at = clean_stats(message.get("stats")), now
            return {"paused": bool(self._scheduler.paused)}
        return None

    def listen(self):
        """Make the socket file (mode 600); a file left by an earlier run goes first."""
        try:
            if stat.S_ISSOCK(os.lstat(self._path).st_mode):
                os.unlink(self._path)
        except FileNotFoundError:
            pass
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            sock.bind(self._path)
        finally:
            os.umask(old)
        sock.listen(8)
        self._sock = sock

    def serve_forever(self, clock):
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn, clock), name="swarm-door", daemon=True).start()

    def _serve(self, conn, clock):
        conn.settimeout(600)
        try:
            with conn, conn.makefile("rwb") as stream:
                while True:
                    line = stream.readline(MAX_LINE + 1)
                    if not line:
                        return
                    answer = None
                    if len(line) <= MAX_LINE and line.endswith(b"\n"):
                        try:
                            answer = self.handle(json.loads(line), clock())
                        except ValueError:
                            answer = None
                    if answer is None:
                        stream.write(b'{"error": "refused"}\n')
                        stream.flush()
                        return
                    stream.write(json.dumps(answer, ensure_ascii=True).encode("ascii") + b"\n")
                    stream.flush()
        except OSError:
            return

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
