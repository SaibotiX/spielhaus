# rooms/anki/app/engine/keeper.py — what the room does by itself, once a
# minute, while nobody is in the middle of something:
#   - Anki's own backup. The room only asks; Anki makes one when the
#     collection changed and its last backup is old enough (Anki's own
#     setting, 30 minutes unless changed), and thins the old ones out by its
#     own rule (daily, weekly, monthly). The house has no other backup.
#   - the automatic sync. When something was changed here, the room is
#     signed in to AnkiWeb, and it was left alone for a few minutes, the
#     usual sync runs (the one that merges). It never chooses for a
#     whole-collection exchange: when that is needed it stops and waits for
#     the user on the Sync screen. The user can switch it off there.
#   - the sweep. Packages that were sent to the room and never imported, and
#     packages it wrote out, are removed after a few hours.

import os
import stat
import threading
import time

from engine.client import EngineError

TICK = 60
IDLE = 180                       # seconds without anybody doing anything
RETRY = 600                      # at least this long between two automatic syncs
BACKUP_EVERY = 1800              # how often Anki is asked whether a backup is due
KEEP = 6 * 3600                  # seconds a sent or written package is kept
SWEPT = ("uploads", "exports", "tmp")


class Keeper:
    def __init__(self, engine, store, data_dir, now=time.time):
        self._engine = engine
        self._store = store
        self._data_dir = data_dir
        self._now = now
        self._lock = threading.Lock()
        self._changed = True     # not known after a start: one sync finds out
        self._used = now()
        self._tried = 0.0
        self._asked = now()      # the first backup question comes after a while

    # --- what the routes tell it ------------------------------------------

    def used(self, changed=False):
        """Somebody did something; `changed`: it changed the collection."""
        with self._lock:
            self._used = self._now()
            self._changed = self._changed or changed

    def job_done(self, job):
        """A sync that ended well leaves nothing to send."""
        if job.what in ("sync", "exchange") and job.state == "done" and \
                (job.result or {}).get("done"):
            with self._lock:
                self._changed = False

    def auto(self):
        row = self._store.one("SELECT value FROM meta WHERE key = 'auto_sync'")
        return row is None or row["value"] == "1"

    def set_auto(self, on):
        with self._store.tx() as tx:
            tx.execute("INSERT INTO meta (key, value) VALUES ('auto_sync', ?)"
                       " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                       ("1" if on else "0",))

    # --- what it does by itself ---------------------------------------------

    def tick(self):
        engine = self._engine
        if engine.state != "ready" or engine.running() is not None or engine.failure:
            return
        now = self._now()
        try:
            if now - self._asked >= BACKUP_EVERY:
                self._asked = now
                engine.call("backups.make", {"force": False})
            with self._lock:
                due = (self._changed and now - self._used >= IDLE
                       and now - self._tried >= RETRY)
            if due and self.auto():
                state = engine.call("sync.state", quick=True)
                if state.get("signed_in") and not state.get("full"):
                    self._tried = now
                    engine.begin("sync.run", {}, "sync")
        except EngineError:
            pass                 # busy, or starting again: the next minute tries

    def sweep(self):
        """Remove what was sent or written out and then forgotten."""
        cutoff = self._now() - KEEP
        for folder in SWEPT:
            base = os.path.join(self._data_dir, folder)
            try:
                names = os.listdir(base)
            except OSError:
                continue
            for name in names:
                path = os.path.join(base, name)
                try:
                    info = os.lstat(path)
                    if stat.S_ISREG(info.st_mode) and info.st_mtime < cutoff:
                        os.remove(path)
                except OSError:
                    pass
