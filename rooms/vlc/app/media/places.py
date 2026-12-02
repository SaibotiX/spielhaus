# rooms/vlc/app/media/places.py — where films and songs were left, so that
# one goes on where it stopped: on one device what was begun on another.
#
# The page tells the place every few seconds while something plays. A film
# that was watched nearly to its end counts as seen and begins anew the
# next time. Only ids, seconds and moments are kept, never a name; the rows
# of films that are long gone are dropped once there are more than KEPT.

from core import store as storemod

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS places (file TEXT PRIMARY KEY, second REAL NOT NULL,"
    " length REAL NOT NULL, seen INTEGER NOT NULL, moment TEXT NOT NULL)",
)
KEPT = 5000
SEEN_FROM = 0.93             # the part of a film after which it counts as seen
WORTH = 20.0                 # seconds into a film before a place is worth keeping
RECENT = 24


class Places:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store

    def put(self, ident, second, length):
        """Note that `ident` stands at `second` of `length` seconds."""
        seen = length > 0 and second >= SEEN_FROM * length
        if second < WORTH and not seen:
            second = 0.0
        with self._store.tx() as tx:
            tx.execute("INSERT INTO places (file, second, length, seen, moment) VALUES (?, ?, ?, ?, ?)"
                       " ON CONFLICT (file) DO UPDATE SET second = excluded.second,"
                       " length = excluded.length, seen = MAX(seen, excluded.seen),"
                       " moment = excluded.moment",
                       (ident, 0.0 if seen else second, length, int(seen), storemod.utc_text()))

    def forget(self, ident):
        with self._store.tx() as tx:
            tx.execute("DELETE FROM places WHERE file = ?", (ident,))

    def of(self, ident):
        """{"second", "length", "seen"} for one file, or None."""
        row = self._store.one("SELECT second, length, seen FROM places WHERE file = ?", (ident,))
        return None if row is None else {"second": row["second"], "length": row["length"],
                                         "seen": bool(row["seen"])}

    def all(self):
        """Every place: id -> [second, length, seen (0 or 1)]."""
        rows = self._store.all("SELECT file, second, length, seen FROM places"
                               " ORDER BY moment DESC LIMIT ?", (KEPT,))
        return {row["file"]: [round(row["second"], 1), round(row["length"], 1), row["seen"]]
                for row in rows}

    def recent(self):
        """The ids of what was begun and not finished, the latest first."""
        rows = self._store.all("SELECT file FROM places WHERE second > 0 AND seen = 0"
                               " ORDER BY moment DESC LIMIT ?", (RECENT,))
        return [row["file"] for row in rows]

    def sweep(self):
        with self._store.tx() as tx:
            tx.execute("DELETE FROM places WHERE file IN (SELECT file FROM places"
                       " ORDER BY moment DESC LIMIT -1 OFFSET ?)", (KEPT,))
