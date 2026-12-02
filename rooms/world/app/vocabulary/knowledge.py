# rooms/world/app/vocabulary/knowledge.py — the words the player has met in
# duels and how the answers went. A word answered right three times in a row
# counts as learned and is not asked again; one wrong answer starts the
# count over. The same list feeds the cards' wrong choices: a question about
# one word offers the meanings and readings of others the player has met.

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS words (key TEXT PRIMARY KEY, word TEXT NOT NULL,"
    " reading TEXT NOT NULL, short TEXT NOT NULL, cls TEXT NOT NULL,"
    " right INTEGER NOT NULL DEFAULT 0, wrong INTEGER NOT NULL DEFAULT 0,"
    " streak INTEGER NOT NULL DEFAULT 0)",
)
LEARNED_STREAK = 3


class Knowledge:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store

    def meet(self, items):
        """Remember the words of `items` (those not known yet)."""
        with self._store.tx() as tx:
            tx.executemany("INSERT OR IGNORE INTO words (key, word, reading, short, cls)"
                           " VALUES (?, ?, ?, ?, ?)",
                           [(item["key"], item["word"], item["reading"], item["short"],
                             item["cls"]) for item in items])

    def answered(self, key, right):
        """Note one answer about the word `key` (unknown keys are ignored)."""
        with self._store.tx() as tx:
            if right:
                tx.execute("UPDATE words SET right = right + 1, streak = streak + 1"
                           " WHERE key = ?", (key,))
            else:
                tx.execute("UPDATE words SET wrong = wrong + 1, streak = 0 WHERE key = ?", (key,))

    def learned(self, keys):
        """Those of `keys` that count as learned."""
        found = set()
        for key in keys:
            row = self._store.one("SELECT streak FROM words WHERE key = ?", (key,))
            if row is not None and row["streak"] >= LEARNED_STREAK:
                found.add(key)
        return found

    def others(self, limit):
        """Up to `limit` words met, picked at random: rows with key, word,
        reading, short, cls. The stuff wrong choices are made of."""
        return [dict(row) for row in self._store.all(
            "SELECT key, word, reading, short, cls FROM words ORDER BY random() LIMIT ?", (limit,))]

    def counts(self):
        """{"met": n, "learned": n}."""
        row = self._store.one("SELECT count(*) AS met, coalesce(sum(streak >= ?), 0) AS learned"
                              " FROM words", (LEARNED_STREAK,))
        return {"met": row["met"], "learned": row["learned"]}
