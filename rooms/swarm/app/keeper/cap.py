# rooms/swarm/app/keeper/cap.py — the storage cap: the index may take
# SWARM_CAP_GB on disk; when it takes more, its generation ends, is written
# into an archive, and a new, empty one begins.
#
# A generation is one database from empty to the cap. Ending one goes in
# three steps, each written down before it is taken (State.rotation), so a
# room that is restarted in the middle goes on where it was:
#   stop     the valve holds the crawler, the prober gets no more work, and
#            the room waits until bitmagnet has let go of the database
#   export   the archive is written and read back (archive.py). No archive
#            is written when archives are switched off (a budget of 0) or
#            the disk has not the room for one; a failed archive is tried
#            a second time
#   drop     the database is dropped and made again, empty; the history
#            gets its line; the oldest archives go when the archive folder
#            is over its own budget
# The room's rule: if the archive does not work, the generation is deleted.
# The cap holds either way, and the history says which way it went.
#
# The one statement in the room that destroys something is in recreate():
# it names the index's database by a fixed word, and it runs only for a
# rotation that reached its last step, with either a verified archive or a
# written reason why there is none (may_drop).

import json
import os

from db import pg
from keeper import archive

INDEX_DB = "bitmagnet"
MAINTENANCE_DB = "postgres"
NO_ARCHIVE_REASONS = ("archives_off", "no_disk", "failed_twice")
HISTORY_MAX = 60
STOP_SECONDS = 120


class State:
    """What the room remembers across restarts: data/swarm/state.json."""

    FIELDS = {"generation": 1, "generation_started": 0, "phase": "baseline", "baseline_until": 0,
              "operator_hold": False, "rotation": None, "history": [], "breaker": None}

    def __init__(self, path):
        self._path = path
        for name, value in self.FIELDS.items():
            setattr(self, name, value if not isinstance(value, list) else [])

    def load(self):
        """Take up the saved state; False when there was none (a first start)."""
        try:
            with open(self._path, encoding="ascii") as handle:
                saved = json.loads(handle.read(4 * 1024 * 1024))
        except (OSError, ValueError):
            return False
        if not isinstance(saved, dict):
            return False
        for name, default in self.FIELDS.items():
            value = saved.get(name, default)
            if default is None or isinstance(value, type(default)) and not (
                    isinstance(default, int) and isinstance(value, bool) and not isinstance(default, bool)):
                setattr(self, name, value)
        if self.phase not in ("baseline", "crawl"):
            self.phase = "baseline"
        if not isinstance(self.rotation, dict) or self.rotation.get("step") not in ("stop", "export", "drop"):
            self.rotation = None
        self.history = [entry for entry in self.history if isinstance(entry, dict)][-HISTORY_MAX:]
        return True

    def save(self):
        part = self._path + ".new"
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w",
                  encoding="ascii") as handle:
            json.dump({name: getattr(self, name) for name in self.FIELDS}, handle, ensure_ascii=True,
                      sort_keys=True)
        os.replace(part, self._path)


def may_drop(rotation):
    """True for a rotation whose database may be given up now."""
    if not isinstance(rotation, dict) or rotation.get("step") != "drop":
        return False
    if rotation.get("reason") not in ("cap", "operator"):
        return False
    meta = rotation.get("archive")
    if isinstance(meta, dict) and meta.get("generation") == rotation.get("generation") \
            and isinstance(meta.get("torrents_sha256"), str):
        return True
    return rotation.get("no_archive") in NO_ARCHIVE_REASONS


def recreate(maintenance):
    """Drop the index's database and make it again, empty. `maintenance` is a
    connection to the server's own database, never to the index's."""
    if maintenance.database != MAINTENANCE_DB:
        raise ValueError("not the maintenance database")
    maintenance.script("DROP DATABASE IF EXISTS bitmagnet WITH (FORCE)")
    try:
        maintenance.script("CREATE DATABASE bitmagnet")
    except pg.PgError as error:
        if error.code != "42P04":                      # it is there already (a step taken twice)
            raise


class Rotation:
    """Ends a generation, step by step. Every step is one call of step();
    the keeper calls it until it answers True."""

    def __init__(self, state, events, pool, maintenance_factory, archive_dir, archive_budget, disk_floor, now,
                 sleep):
        self.state = state
        self.events = events
        self.pool = pool
        self.maintenance_factory = maintenance_factory
        self.archive_dir = archive_dir
        self.archive_budget = archive_budget
        self.disk_floor = disk_floor
        self.now = now
        self.sleep = sleep

    def begin(self, reason, sizes):
        """Write down that this generation ends (`sizes`: the recorder's last numbers)."""
        self.state.rotation = {"step": "stop", "generation": self.state.generation, "reason": reason,
                               "began": int(self.now()), "db_bytes": int(sizes.get("db_bytes", 0)),
                               "wal_bytes": int(sizes.get("wal_bytes", 0)),
                               "torrents": int(sizes.get("n_torrents", 0)), "tries": 0}
        self.state.save()
        self.events.add("rotation_begin", self.now(), generation=self.state.generation, reason=reason,
                        db_bytes=self.state.rotation["db_bytes"])

    def step(self, disk_free):
        """Take the next step; True when the new generation has begun."""
        rotation = self.state.rotation
        if rotation["step"] == "stop":
            self._wait_for_the_crawler()
            rotation["step"] = "export"
            self.state.save()
        elif rotation["step"] == "export":
            self._export(rotation, disk_free)
            if "archive" in rotation or "no_archive" in rotation:
                rotation["step"] = "drop"
            self.state.save()
        elif rotation["step"] == "drop":
            if not may_drop(rotation):                  # never reached by the steps above; a damaged state file
                rotation["step"] = "export"
                rotation.pop("archive", None)
                rotation.pop("no_archive", None)
                self.state.save()
                return False
            self.pool.close()
            maintenance = self.maintenance_factory()
            try:
                recreate(maintenance)
            finally:
                maintenance.close()
            self._finish(rotation)
            return True
        return False

    def _wait_for_the_crawler(self):
        deadline = self.now() + STOP_SECONDS
        while self.now() < deadline:
            try:
                with self.pool.conn() as conn:
                    others = conn.query(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                        " AND pid <> pg_backend_pid() AND application_name <> 'swarm'").value(0)
            except (pg.PgError, pg.PgGone):
                return
            if not others:
                return
            self.sleep(2.0)

    def _export(self, rotation, disk_free):
        if self.archive_budget <= 0:
            rotation["no_archive"] = "archives_off"
            self.events.add("archive_skipped", self.now(), generation=rotation["generation"], why="archives_off")
            return
        need = self.disk_floor + rotation["db_bytes"] // 5
        if disk_free is not None and disk_free < need:
            rotation["no_archive"] = "no_disk"
            self.events.add("archive_skipped", self.now(), generation=rotation["generation"], why="no_disk")
            return
        rotation["tries"] += 1
        try:
            archive.tidy(self.archive_dir)
            with self.pool.conn() as conn:
                conn.set_timeout(3600)
                try:
                    meta = archive.export(conn, self.archive_dir, rotation["generation"], {
                        "started": self.state.generation_started, "ended": int(self.now()),
                        "why": rotation["reason"], "db_bytes": rotation["db_bytes"],
                        "wal_bytes": rotation["wal_bytes"]})
                finally:
                    conn.set_timeout(60)
            rotation["archive"] = meta
            self.events.add("archive_written", self.now(), generation=rotation["generation"],
                            torrents=meta["torrents"], checks=meta["checks"],
                            bytes=archive.size_of(meta), db_bytes=rotation["db_bytes"])
        except (archive.ArchiveError, pg.PgError, pg.PgGone, OSError) as error:
            archive.remove(self.archive_dir, rotation["generation"])
            self.events.add("archive_failed", self.now(), generation=rotation["generation"],
                            tries=rotation["tries"], error=type(error).__name__)
            if rotation["tries"] >= 2:
                rotation["no_archive"] = "failed_twice"

    def _finish(self, rotation):
        meta = rotation.get("archive")
        entry = {"generation": rotation["generation"], "started": self.state.generation_started,
                 "ended": int(self.now()), "why": rotation["reason"], "db_bytes": rotation["db_bytes"],
                 "wal_bytes": rotation["wal_bytes"], "torrents": meta["torrents"] if meta else rotation["torrents"],
                 "outcome": "archived" if meta else "deleted",
                 "archive_bytes": archive.size_of(meta) if meta else 0,
                 "note": "" if meta else rotation.get("no_archive", "")}
        self.state.history = (self.state.history + [entry])[-HISTORY_MAX:]
        if not meta:
            self.events.add("generation_deleted", self.now(), generation=rotation["generation"],
                            why=rotation.get("no_archive", ""), db_bytes=rotation["db_bytes"])
        self.state.generation = rotation["generation"] + 1
        self.state.generation_started = int(self.now())
        self.state.rotation = None
        self.state.save()
        for gone in archive.prune(self.archive_dir, self.archive_budget):
            self.events.add("archive_pruned", self.now(), generation=gone)
        self.events.add("generation_started", self.now(), generation=self.state.generation)
