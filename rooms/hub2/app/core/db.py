# rooms/hub2/app/core/db.py — the hub's SQLite layer.
#
# One connection shared by every thread behind one lock; writes run in
# BEGIN IMMEDIATE transactions. Every statement is a literal with ?
# placeholders: no SQL is ever built from strings. The schema grows only
# through each feature's forward-only migration list (core/migrate.py).
# The export (GET /hub/api/export.json) is assembled here: core's own
# tables through allow-lists (only the schema versions of `meta`, only the
# defined keys of `settings`, never `sessions`), then every feature's
# `export(db)` dict, so a secret can never reach it by being forgotten.
#
# The lock depth is counted per thread: assert_unlocked() raises when the
# calling thread holds the lock, for code that must never wait on
# something slow while every other request waits on it.

import contextlib
import datetime
import sqlite3
import threading

DB_NAME = "hub.db"
SCHEMA_PREFIX = "schema:"          # meta key of a feature's schema version


def utc_now_text(now=None):
    """The current time (or `now`, an aware datetime) as UTC ISO text."""
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    return now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_text(text):
    """The inverse of utc_now_text: an aware UTC datetime."""
    value = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return value.replace(tzinfo=datetime.timezone.utc)


class LockHeld(RuntimeError):
    """Something slow was about to start while this thread holds the lock."""


class Tx:
    """The handle a write transaction yields: statements only, no commit
    or rollback of its own (write() owns those)."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        return self._conn.execute(sql, params)

    def executemany(self, sql, seq):
        return self._conn.executemany(sql, seq)


class Database:
    """The one connection, its lock and the helpers every feature uses."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        self._local = threading.local()
        self.checkpoint_pending = False
        # isolation_level=None: the module never opens a transaction on its
        # own; write() opens BEGIN IMMEDIATE explicitly.
        self._conn = sqlite3.connect(path, check_same_thread=False,
                                     isolation_level=None, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        with self._locked():
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA secure_delete=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")

    # --- the lock ------------------------------------------------------------

    @contextlib.contextmanager
    def _locked(self):
        with self._lock:
            self._local.depth = getattr(self._local, "depth", 0) + 1
            try:
                yield
            finally:
                self._local.depth -= 1

    def lock_depth(self):
        """How often the calling thread holds the lock (0: not at all)."""
        return getattr(self._local, "depth", 0)

    def assert_unlocked(self):
        """Raise LockHeld when the calling thread holds the database lock."""
        if self.lock_depth():
            raise LockHeld("database lock held during a slow call")

    def close(self):
        with self._locked():
            self._conn.close()

    def in_transaction(self):
        with self._locked():
            return self._conn.in_transaction

    # --- reading -----------------------------------------------------------

    def rows(self, sql, params=()):
        """All rows of a query as a list of sqlite3.Row."""
        with self._locked():
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql, params=()):
        """The first row of a query, or None."""
        with self._locked():
            return self._conn.execute(sql, params).fetchone()

    def dicts(self, sql, params=()):
        """All rows of a query as a list of plain dicts (for JSON)."""
        return [dict(row) for row in self.rows(sql, params)]

    def table_names(self):
        rows = self.rows("SELECT name FROM sqlite_master WHERE type = 'table' "
                         "AND name NOT LIKE 'sqlite_%' ORDER BY name")
        return [row["name"] for row in rows]

    # --- writing -----------------------------------------------------------

    def _rollback_if_open(self):
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")

    @contextlib.contextmanager
    def write(self, foreign_keys_off=False):
        """A write transaction: `with db.write() as tx: tx.execute(...)`.

        Holds the lock for the whole transaction. A failing body or a
        failing COMMIT (a deferred constraint, a full disk) rolls back and
        re-raises. `foreign_keys_off` (for a migration that rebuilds a
        table) switches the checks off before BEGIN (the pragma is a no-op
        inside a transaction), requires PRAGMA foreign_key_check to be
        empty before COMMIT and switches them on again afterwards.
        """
        with self._locked():
            if foreign_keys_off:
                self._conn.execute("PRAGMA foreign_keys=OFF")
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    yield Tx(self._conn)
                    if foreign_keys_off:
                        broken = self._conn.execute(
                            "PRAGMA foreign_key_check").fetchall()
                        if broken:
                            raise RuntimeError("%d foreign key problems"
                                               % len(broken))
                except BaseException:
                    self._rollback_if_open()
                    raise
                try:
                    self._conn.execute("COMMIT")
                except BaseException:
                    self._rollback_if_open()
                    raise
            finally:
                if foreign_keys_off:
                    self._conn.execute("PRAGMA foreign_keys=ON")

    def checkpoint(self):
        """Fold the WAL into the database and truncate it (after deletes:
        deleted text otherwise stays in the -wal file). Returns (busy, log,
        checkpointed); when a reader kept it busy, checkpoint_pending makes
        the next tick retry (retry_checkpoint)."""
        with self._locked():
            row = self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        busy, log, done = int(row[0]), int(row[1]), int(row[2])
        self.checkpoint_pending = bool(busy)
        if busy:
            print("hub2: checkpoint busy (log %d, checkpointed %d)"
                  % (log, done), flush=True)
        return busy, log, done

    def retry_checkpoint(self, budget=None):
        """A tick job: retry a checkpoint that was busy."""
        if self.checkpoint_pending:
            self.checkpoint()

    # --- meta and settings rows ---------------------------------------------

    def meta_get(self, key, default=None):
        row = self.one("SELECT value FROM meta WHERE key = ?", (key,))
        return default if row is None else row["value"]

    def meta_set(self, key, value):
        with self.write() as tx:
            meta_set_tx(tx, key, value)

    def setting_get(self, key, default=None):
        """The stored text of a settings row (`<feature>.<key>`), or
        `default`. Features read their values through core.settings."""
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return default if row is None else row["value"]

    # --- the export ----------------------------------------------------------

    def export(self, features, setting_keys):
        """Every exported table as lists of dicts: core's `meta` (schema
        versions only) and `settings` (only the keys in `setting_keys`,
        the stored names of the features' definitions), then each
        feature's export(db) dict. Two features naming the same table is
        a programming error (ValueError)."""
        allowed = frozenset(setting_keys)
        tables = {
            "meta": [row for row in self.dicts(
                "SELECT key, value FROM meta ORDER BY key")
                if row["key"].startswith(SCHEMA_PREFIX)],
            "settings": [row for row in self.dicts(
                "SELECT key, value FROM settings ORDER BY key")
                if row["key"] in allowed],
        }
        schema = {}
        for feature in features:
            schema[feature.name] = int(self.meta_get(
                SCHEMA_PREFIX + feature.name, "0"))
            if feature.export is None:
                continue
            for name, rows in feature.export(self).items():
                if name in tables or name in NOT_EXPORTED:
                    raise ValueError("export table %s named twice" % name)
                tables[name] = list(rows)
        return {"schema": schema, "tables": tables}


def meta_set_tx(tx, key, value):
    """Inside a write transaction: store a meta row."""
    tx.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
               "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
               (key, value))


# The table the export leaves out entirely: a session token hash is a
# credential.
NOT_EXPORTED = frozenset({"sessions"})


def open_database(path):
    """Open the database at `path` (no migrations: core.migrate does
    those)."""
    return Database(path)
