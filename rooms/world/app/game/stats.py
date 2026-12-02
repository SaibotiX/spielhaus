# rooms/world/app/game/stats.py — what the player did, counted: the numbers
# the phone's Stats app lists (www/apps/stats). The page says what happened
# (www/tally.js: so many steps walked, so many sunfruit harvested), the room
# adds it up and keeps the totals, so that they are the same on every
# device and outlive a browser that forgets.
#
# Which numbers there are is written here and nowhere else: COUNTED, in the
# order the app lists them, each with the name the page counts it by and
# the words it is shown with. Only these are listed; a
# new number is one line here and one call in the page where the thing
# happens. A count for anything else is refused, and so is one that is no
# whole number or larger than any honest stretch of play.

COUNTED = (
    ("steps", "Total Steps"),
    ("harvested.sunfruit", "Total Sunfruits Harvested"),
)
MOST = 1000000               # the largest count one call may bring

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS stats (name TEXT PRIMARY KEY, value INTEGER NOT NULL)",
)


class BadCount(Exception):
    """A count the room does not take: `status`, a `code` and a `sentence`
    for the player."""

    def __init__(self, status, code, sentence):
        super().__init__(code)
        self.status = status
        self.code = code
        self.sentence = sentence


class Stats:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store

    def add(self, counts):
        """Add what the page counted: {name: whole number}. All of it is
        checked before any of it is stored; raises BadCount."""
        names = [name for name, _ in COUNTED]
        if not isinstance(counts, dict) or not counts or set(counts) - set(names):
            raise BadCount(400, "bad_request", "Only %s can be counted." % ", ".join(names))
        for name, amount in counts.items():
            # bool is an int for Python, and true is no count
            if isinstance(amount, bool) or not isinstance(amount, int) or not 0 < amount <= MOST:
                raise BadCount(400, "bad_request",
                               "%s must be a whole number from 1 to %d." % (name, MOST))
        with self._store.tx() as tx:
            for name, amount in counts.items():
                tx.execute("INSERT INTO stats (name, value) VALUES (?, ?)"
                           " ON CONFLICT (name) DO UPDATE SET value = value + excluded.value",
                           (name, amount))

    def all(self):
        """Every stat as the page sees it, in the order of COUNTED."""
        totals = {row["name"]: row["value"] for row in self._store.all("SELECT name, value FROM stats")}
        return [{"id": name, "label": label, "value": totals.get(name, 0)} for name, label in COUNTED]
