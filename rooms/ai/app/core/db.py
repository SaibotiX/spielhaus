# rooms/ai/app/core/db.py — the AI room's database data/ai/ai.db: the login
# sessions, the room's settings and the scratchpad's notes.
#
# The hub's db.py shape: one sqlite3 connection shared by every thread
# behind one lock; writes run in BEGIN IMMEDIATE transactions (tx());
# every statement is a literal with ? placeholders, never built from
# strings. A busy fold of the WAL is retried every minute.

import contextlib
import datetime
import re
import sqlite3
import threading

SCHEMA_VERSION = 1

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
    " value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS sessions (token_sha256 TEXT PRIMARY KEY,"
    " created TEXT NOT NULL, last_seen TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,"
    " value TEXT NOT NULL)",
    # AUTOINCREMENT: the number of a removed note is never given again, so
    # a Done pressed on an old page can never remove another note.
    "CREATE TABLE IF NOT EXISTS scratchpad (id INTEGER PRIMARY KEY"
    " AUTOINCREMENT, created TEXT NOT NULL, workspace TEXT NOT NULL,"
    " kind TEXT NOT NULL, summary TEXT NOT NULL, details TEXT NOT NULL)",
)

PROMPT_MAX = 400000
# A model as `claude -p --model` takes it: empty (Claude Code's own
# default), one of its short names, or a full id of the form claude-...
MODEL_RE = re.compile(r"|sonnet|opus|haiku|claude-[a-z0-9][a-z0-9.-]{0,98}")
EFFORTS = ("low", "medium", "high", "xhigh", "max")

# The settings and their choices: a tuple of allowed values or "model".
SETTINGS = {
    "default_model": "model",
    "default_effort": EFFORTS,
    "jobs_at_a_time": ("1", "2"),
}
DEFAULTS = {"default_model": "", "default_effort": "high", "jobs_at_a_time": "2"}


def utc_now_text(now=None):
    """The current time (or `now`, an aware datetime) as UTC ISO text."""
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    return now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_text(text):
    """The inverse of utc_now_text: an aware UTC datetime."""
    value = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return value.replace(tzinfo=datetime.timezone.utc)


def check_setting(name, value):
    """Raise ValueError(name) when `value` is outside the setting's choices."""
    rule = SETTINGS.get(name)
    if rule is None or not isinstance(value, str):
        raise ValueError(name)
    if isinstance(rule, tuple):
        if value not in rule:
            raise ValueError(name)
    elif not MODEL_RE.fullmatch(value):
        raise ValueError(name)


class Database:
    """The one connection, its lock and every statement of the room."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.checkpoint_pending = False
        # isolation_level=None: no implicit transactions; tx() opens
        # BEGIN IMMEDIATE itself.
        self._conn = sqlite3.connect(path, check_same_thread=False,
                                     isolation_level=None, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        with self.lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA secure_delete=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
        with self.tx() as tx:
            for statement in SCHEMA:
                tx.execute(statement)
            tx.execute("INSERT INTO meta (key, value) VALUES ('schema', ?)"
                       " ON CONFLICT (key) DO NOTHING", (str(SCHEMA_VERSION),))

    def close(self):
        with self.lock:
            self._conn.close()

    # --- the lock and the transactions -------------------------------------

    @contextlib.contextmanager
    def tx(self):
        """A write transaction: `with db.tx() as tx: tx.execute(...)`; a
        failing body or COMMIT rolls back and re-raises (the hub's write())."""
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

    def rows(self, sql, params=()):
        with self.lock:
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql, params=()):
        with self.lock:
            return self._conn.execute(sql, params).fetchone()

    def checkpoint(self):
        """Fold the WAL into ai.db and truncate it (after deletions). A
        reader holding the database makes it busy;
        checkpoint_pending then makes the minute tick retry it
        (retry_checkpoint), the hub's db.py form. Returns (busy, log,
        checkpointed)."""
        with self.lock:
            row = self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        busy, pages_log, done = int(row[0]), int(row[1]), int(row[2])
        self.checkpoint_pending = bool(busy)
        if busy:
            print("ai: checkpoint busy (log %d, checkpointed %d)"
                  % (pages_log, done), flush=True)
        return busy, pages_log, done

    def retry_checkpoint(self):
        """A tick's step: retry a checkpoint that was busy."""
        if self.checkpoint_pending:
            self.checkpoint()

    def schema_version(self):
        row = self.one("SELECT value FROM meta WHERE key = 'schema'")
        return int(row["value"]) if row else 0

    # --- meta ----------------------------------------------------------------

    def meta(self, key):
        row = self.one("SELECT value FROM meta WHERE key = ?", (key,))
        return row["value"] if row else None

    def set_meta(self, key, value):
        with self.tx() as tx:
            tx.execute("INSERT INTO meta (key, value) VALUES (?, ?)"
                       " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                       (key, value))

    # --- settings ------------------------------------------------------------

    def setting(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        if row is not None:
            return row["value"]
        return DEFAULTS.get(key) if default is None else default

    def set_settings(self, mapping):
        """Store the values of `mapping` (name -> text) after checking every
        one of them (ValueError(name) for the first outside its choices,
        nothing written then); returns the names whose value changed."""
        for name, value in mapping.items():
            check_setting(name, value)
        changed = []
        with self.tx() as tx:
            for name, value in mapping.items():
                row = tx.execute("SELECT value FROM settings WHERE key = ?",
                                 (name,)).fetchone()
                if row is not None and row["value"] == value:
                    continue
                tx.execute("INSERT INTO settings (key, value) VALUES (?, ?)"
                           " ON CONFLICT (key) DO UPDATE SET"
                           " value = excluded.value", (name, value))
                changed.append(name)
        return changed

    # --- sessions (auth.py) --------------------------------------------------

    def session_insert(self, token_sha256, now):
        with self.tx() as tx:
            tx.execute("INSERT INTO sessions (token_sha256, created, last_seen)"
                       " VALUES (?, ?, ?)", (token_sha256, now, now))

    def session_get(self, token_sha256):
        row = self.one("SELECT token_sha256, created, last_seen FROM sessions"
                       " WHERE token_sha256 = ?", (token_sha256,))
        return dict(row) if row else None

    def session_touch(self, token_sha256, now, reissued=False):
        """Slide last_seen; `reissued` also moves `created`, which holds the
        time the cookie was last sent (the daily re-issue)."""
        with self.tx() as tx:
            if reissued:
                tx.execute("UPDATE sessions SET last_seen = ?, created = ?"
                           " WHERE token_sha256 = ?", (now, now, token_sha256))
            else:
                tx.execute("UPDATE sessions SET last_seen = ?"
                           " WHERE token_sha256 = ?", (now, token_sha256))

    def session_delete(self, token_sha256):
        with self.tx() as tx:
            tx.execute("DELETE FROM sessions WHERE token_sha256 = ?",
                       (token_sha256,))

    def sessions_clear(self):
        with self.tx() as tx:
            return tx.execute("DELETE FROM sessions").rowcount

    def sessions_prune(self, cutoff_text):
        """Delete the sessions last seen before `cutoff_text`; the count."""
        with self.tx() as tx:
            return tx.execute("DELETE FROM sessions WHERE last_seen < ?",
                              (cutoff_text,)).rowcount

    def session_count(self):
        return self.one("SELECT count(*) AS n FROM sessions")["n"]

    # --- the scratchpad (scratchpad/notes.py) ----------------------------------

    def notes(self):
        """Every note as a dict, the newest first."""
        return [dict(row) for row in self.rows(
            "SELECT id, created, workspace, kind, summary, details"
            " FROM scratchpad ORDER BY id DESC")]

    def note_add(self, created, workspace, kind, summary, details, limit):
        """Store a note: (its id, True). A note of that kind with the same
        two texts is stored once: (its id, False). None when `limit` notes
        are stored already."""
        with self.tx() as tx:
            same = tx.execute("SELECT id FROM scratchpad WHERE kind = ?"
                              " AND summary = ? AND details = ?",
                              (kind, summary, details)).fetchone()
            if same is not None:
                return same["id"], False
            count = tx.execute("SELECT count(*) AS n FROM scratchpad").fetchone()["n"]
            if count >= limit:
                return None
            cursor = tx.execute(
                "INSERT INTO scratchpad (created, workspace, kind, summary,"
                " details) VALUES (?, ?, ?, ?, ?)",
                (created, workspace, kind, summary, details))
            return cursor.lastrowid, True

    def note_remove(self, number):
        """Delete the note `number`; False when there is none."""
        with self.tx() as tx:
            return tx.execute("DELETE FROM scratchpad WHERE id = ?",
                              (number,)).rowcount > 0
