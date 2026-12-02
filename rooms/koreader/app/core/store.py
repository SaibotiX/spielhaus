# rooms/koreader/app/core/store.py — the KOReader room's small database
# data/koreader/room.db: the login sessions and two remembered values (the
# password's hash, to notice a rotation; nothing of KOReader's lives here,
# its own settings are in data/koreader/koreader).
#
# The AI room's db.py shape: one sqlite3 connection shared by every thread
# behind one lock; writes run in BEGIN IMMEDIATE transactions; every
# statement is a literal with ? placeholders, never built from strings.

import contextlib
import datetime
import sqlite3
import threading

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
    " value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS sessions (token_sha256 TEXT PRIMARY KEY,"
    " created TEXT NOT NULL, last_seen TEXT NOT NULL)",
)


def utc_now_text(now=None):
    """The current time (or `now`, an aware datetime) as UTC ISO text."""
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    return now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_text(text):
    """The inverse of utc_now_text: an aware UTC datetime."""
    value = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return value.replace(tzinfo=datetime.timezone.utc)


class Store:
    """The one connection, its lock and every statement of the room."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        # isolation_level=None: no implicit transactions; tx() opens
        # BEGIN IMMEDIATE itself.
        self._conn = sqlite3.connect(path, check_same_thread=False,
                                     isolation_level=None, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        with self.lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA secure_delete=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
        with self.tx() as tx:
            for statement in SCHEMA:
                tx.execute(statement)

    def close(self):
        with self.lock:
            self._conn.close()

    @contextlib.contextmanager
    def tx(self):
        """A write transaction: `with store.tx() as tx: tx.execute(...)`; a
        failing body or COMMIT rolls back and re-raises."""
        with self.lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
            try:
                self._conn.execute("COMMIT")
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise

    def _one(self, sql, params=()):
        with self.lock:
            return self._conn.execute(sql, params).fetchone()

    # --- meta --------------------------------------------------------------

    def meta(self, key):
        row = self._one("SELECT value FROM meta WHERE key = ?", (key,))
        return row["value"] if row is not None else None

    def set_meta(self, key, value):
        with self.tx() as tx:
            tx.execute("INSERT INTO meta (key, value) VALUES (?, ?)"
                       " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                       (key, value))

    # --- sessions ----------------------------------------------------------

    def session_insert(self, token_sha256, stamp):
        with self.tx() as tx:
            tx.execute("INSERT INTO sessions (token_sha256, created, last_seen)"
                       " VALUES (?, ?, ?)", (token_sha256, stamp, stamp))

    def session_get(self, token_sha256):
        return self._one("SELECT created, last_seen FROM sessions"
                         " WHERE token_sha256 = ?", (token_sha256,))

    def session_touch(self, token_sha256, stamp, reissued=False):
        with self.tx() as tx:
            if reissued:
                tx.execute("UPDATE sessions SET last_seen = ?, created = ?"
                           " WHERE token_sha256 = ?", (stamp, stamp, token_sha256))
            else:
                tx.execute("UPDATE sessions SET last_seen = ?"
                           " WHERE token_sha256 = ?", (stamp, token_sha256))

    def session_delete(self, token_sha256):
        with self.tx() as tx:
            tx.execute("DELETE FROM sessions WHERE token_sha256 = ?",
                       (token_sha256,))

    def sessions_clear(self):
        with self.tx() as tx:
            return tx.execute("DELETE FROM sessions").rowcount

    def sessions_prune(self, cutoff):
        with self.tx() as tx:
            return tx.execute("DELETE FROM sessions WHERE last_seen < ?",
                              (cutoff,)).rowcount

    def session_count(self):
        return self._one("SELECT count(*) AS n FROM sessions")["n"]
