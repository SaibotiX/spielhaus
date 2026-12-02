# rooms/swarm/app/core/store.py — the Swarm room's small database
# data/swarm/room.db: one sqlite3 connection shared by every thread behind
# one lock. Each part of the room owns its tables: it hands its CREATE
# statements to ensure() once and keeps its own statements beside its code,
# so a change to a table touches one module.
#
# Writes run in BEGIN IMMEDIATE transactions (tx); every statement is a
# literal with ? placeholders, never built from strings.

import contextlib
import datetime
import sqlite3
import threading


def utc_text(moment=None):
    """`moment` (an aware datetime; default now) as UTC ISO text."""
    if moment is None:
        moment = datetime.datetime.now(datetime.timezone.utc)
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_text(text):
    """The inverse of utc_text: an aware UTC datetime."""
    value = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return value.replace(tzinfo=datetime.timezone.utc)


class Store:
    """The one connection and its lock."""

    def __init__(self, path):
        self.lock = threading.RLock()
        # isolation_level=None: no implicit transactions; tx() opens its own.
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None,
                                     timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        with self.lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")

    def close(self):
        with self.lock:
            self._conn.close()

    def ensure(self, statements):
        """Run a part's CREATE ... IF NOT EXISTS statements."""
        with self.tx() as tx:
            for statement in statements:
                tx.execute(statement)

    @contextlib.contextmanager
    def tx(self):
        """A write transaction: `with store.tx() as tx: tx.execute(...)`; a
        failing body or COMMIT rolls back and re-raises."""
        with self.lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise

    def one(self, sql, params=()):
        with self.lock:
            return self._conn.execute(sql, params).fetchone()

    def all(self, sql, params=()):
        with self.lock:
            return self._conn.execute(sql, params).fetchall()
