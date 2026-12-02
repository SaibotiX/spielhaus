# rooms/world/app/game/badges.py — the player's badges, which the phone's
# Chronicles show: one badge per encounter won, with the day of the first
# win, how often it was won since and the fastest win.

from core import store as storemod

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS badges (encounter TEXT PRIMARY KEY, first_won TEXT NOT NULL,"
    " wins INTEGER NOT NULL, best_seconds REAL NOT NULL)",
)


class Badges:
    def __init__(self, store, atlas):
        store.ensure(SCHEMA)
        self._store = store
        self._atlas = atlas

    def award(self, encounter, seconds, moment=None):
        """Note a win; True when it is the first against this encounter."""
        with self._store.tx() as tx:
            row = tx.execute("SELECT wins FROM badges WHERE encounter = ?", (encounter,)).fetchone()
            if row is None:
                tx.execute("INSERT INTO badges (encounter, first_won, wins, best_seconds)"
                           " VALUES (?, ?, 1, ?)", (encounter, storemod.utc_text(moment), seconds))
                return True
            tx.execute("UPDATE badges SET wins = wins + 1, best_seconds = min(best_seconds, ?)"
                       " WHERE encounter = ?", (seconds, encounter))
            return False

    def all(self):
        """Every badge won, oldest first, with what the world says about its
        encounter. A badge whose encounter has left the world is kept in the
        database and left out here."""
        badges = []
        for row in self._store.all("SELECT encounter, first_won, wins, best_seconds FROM badges"
                                   " ORDER BY first_won, encounter"):
            about = self._atlas.encounters.get(row["encounter"])
            if about is not None:
                badges.append({"encounter": row["encounter"], "badge": about["badge"],
                               "title": about["title"], "opponent": about["opponent"],
                               "first_won": row["first_won"], "wins": row["wins"],
                               "best_seconds": round(row["best_seconds"], 1)})
        return badges
