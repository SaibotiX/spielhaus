# rooms/swarm/app/keeper/events.py — the list of what happened to the room:
# one line of JSON for every event, appended to data/swarm/events.jsonl and
# never changed.
#
# An event has a time, a kind out of KINDS, and a few numbers or short
# words: the breaker opened and why, a generation was archived or deleted
# and how large it was, the crawl began. No event holds a torrent's name,
# a hash or an address. The page shows the newest ones, the findings count
# them, and the house's two-minute tick (rooms/swarm/tick.sh) tells the
# operator about the ones in NOTIFY, building its sentence from the kind and
# the numbers alone.

import json
import os
import threading

KINDS = frozenset((
    "start", "phase", "operator_hold", "operator_run", "operator_start", "operator_release",
    "operator_rotate",
    "breaker_open", "breaker_close", "breaker_latch",
    "cap_reached", "rotation_begin", "archive_written", "archive_failed", "archive_skipped", "archive_pruned",
    "generation_deleted", "generation_started", "merge_done", "schema_made", "schema_differs",
    "trial_done", "limits",
))
NOTIFY = frozenset(("breaker_open", "breaker_latch", "breaker_close", "archive_written", "archive_failed",
                    "generation_deleted", "generation_started", "schema_differs"))
MAX_LINE = 4096


class Events:
    def __init__(self, path):
        self._path = path
        self._lock = threading.Lock()

    def add(self, kind, now, **fields):
        """Append one event; fields are numbers, booleans or short plain words."""
        if kind not in KINDS:
            raise ValueError(kind)
        clean = {"t": int(now), "kind": kind}
        for name, value in fields.items():
            if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
                clean[name] = value
            elif isinstance(value, str) and len(value) <= 40 and value.replace("_", "").replace("-", "").isalnum():
                clean[name] = value
        line = json.dumps(clean, ensure_ascii=True, sort_keys=True)
        with self._lock:
            descriptor = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o644)
            with os.fdopen(descriptor, "a", encoding="ascii") as handle:
                handle.write(line + "\n")
        return clean

    def last(self, count=50, kinds=None):
        """The newest events, newest first."""
        try:
            with open(self._path, "rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - 400 * max(count, 50)))
                lines = handle.read().decode("ascii", "replace").splitlines()
        except OSError:
            return []
        found = []
        for line in reversed(lines):
            if len(line) > MAX_LINE:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("kind") in KINDS and (kinds is None or event["kind"] in kinds):
                found.append(event)
                if len(found) >= count:
                    break
        return found

    def since(self, moment, kinds=None):
        """Every event from `moment` on, oldest first (the file is read whole)."""
        found = []
        try:
            with open(self._path, encoding="ascii", errors="replace") as handle:
                for line in handle:
                    if len(line) > MAX_LINE:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if (isinstance(event, dict) and event.get("kind") in KINDS
                            and isinstance(event.get("t"), int) and event["t"] >= moment
                            and (kinds is None or event["kind"] in kinds)):
                        found.append(event)
        except OSError:
            pass
        return found
