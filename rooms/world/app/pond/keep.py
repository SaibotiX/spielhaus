# rooms/world/app/pond/keep.py — what the room keeps for a pond, and what is
# read of it for the page.
#
#   ponds         one row per pond: the day it was first told of cards
#                 (`since`), the last day that is closed (`settled`: whether
#                 it cost a koi is decided), the last day it heard of
#   pond_reviews  every card that was counted, by the number the cards'
#                 room gives the answer (the moment it was given), with its
#                 day, the card and how it was answered (1 again to 4 easy),
#                 and the koi it was counted for (none yet: it waits for
#                 the next one). The number is what keeps a card from being
#                 counted twice, whoever tells it how often.
#   pond_koi      every koi that ever came, numbered in the order they
#                 came: its kind, when it came (`born`), where it is now
#                 (in the pond, on a tree, lost), the tree it hangs on and
#                 since when, the day it was lost for, and the AI's line
#                 about its cards
#   pond_trees    every tree, numbered: the one without `full` is the tree
#                 that stands and takes brooches; one with `full` is an old
#                 tree, in the book, or planted out at (dx, dy) tiles from
#                 the standing tree
#
# No text of a card is kept, only the cards' numbers. Moments are
# milliseconds since 1970, as the cards' room counts them.

from pond import days

LOOK_BACK = 3                # days before the open ones that are asked for again
PAGE = 50                    # rows of the book that one call lists

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS ponds (pond TEXT PRIMARY KEY, since TEXT NOT NULL,"
    " settled TEXT NOT NULL, today TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS pond_reviews (pond TEXT NOT NULL, id INTEGER NOT NULL,"
    " day TEXT NOT NULL, card INTEGER NOT NULL, ease INTEGER NOT NULL, koi INTEGER,"
    " PRIMARY KEY (pond, id))",
    "CREATE INDEX IF NOT EXISTS pond_reviews_day ON pond_reviews (pond, day)",
    "CREATE INDEX IF NOT EXISTS pond_reviews_koi ON pond_reviews (pond, koi)",
    "CREATE TABLE IF NOT EXISTS pond_koi (pond TEXT NOT NULL, id INTEGER NOT NULL,"
    " kind TEXT NOT NULL, born INTEGER NOT NULL, state TEXT NOT NULL, tree INTEGER,"
    " hung INTEGER, lost TEXT, summary TEXT NOT NULL DEFAULT '', PRIMARY KEY (pond, id))",
    "CREATE INDEX IF NOT EXISTS pond_koi_state ON pond_koi (pond, state)",
    "CREATE TABLE IF NOT EXISTS pond_trees (pond TEXT NOT NULL, id INTEGER NOT NULL,"
    " full INTEGER, dx INTEGER, dy INTEGER, PRIMARY KEY (pond, id))",
)


def _koi(row):
    """A koi as the page gets it in a list."""
    fish = {"id": row["id"], "kind": row["kind"], "born": row["born"]}
    if row["hung"] is not None:
        fish["hung"] = row["hung"]
    if row["lost"] is not None:
        fish["lost"] = row["lost"]
    return fish


class Keep:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store

    def _count(self, sql, params):
        return self._store.one(sql, params)[0]

    def _brooches(self, pond, tree):
        return [_koi(row) for row in self._store.all(
            "SELECT id, kind, born, hung, lost FROM pond_koi WHERE pond = ? AND tree = ?"
            " ORDER BY hung, id", (pond, tree))]

    def state(self, site):
        """How the pond stands, for the page: {"today": the last day it
        heard of ("" before the first), "done": cards counted for that
        day, "pending": cards counted towards the next koi, "after": the
        newest answer it knows (0: none), "ask": what to ask the cards'
        room for to bring it level ({"from": day}; {} the first time:
        today's cards), "koi": those in the pond, oldest first, "tree":
        {"id", "brooches"} (id 0 before the first brooch), "planted": the
        old trees that stand planted out, each with its brooches, "old"
        and "lost": how many trees and koi the book holds}."""
        pond = site.address
        with self._store.lock:               # one look, not seven
            row = self._store.one("SELECT since, settled, today FROM ponds WHERE pond = ?", (pond,))
            today = row["today"] if row else ""
            ask = {}
            if row:
                first = min(days.shifted(row["settled"], 1), days.shifted(today, -LOOK_BACK))
                ask = {"from": max(row["since"], first)}
            live = self._store.one("SELECT id FROM pond_trees WHERE pond = ? AND full IS NULL",
                                   (pond,))
            tree = live["id"] if live else 0
            planted = self._store.all(
                "SELECT id, full, dx, dy FROM pond_trees WHERE pond = ? AND dx IS NOT NULL"
                " ORDER BY id", (pond,))
            return {
                "today": today, "ask": ask,
                "done": self._count("SELECT count(*) FROM pond_reviews WHERE pond = ? AND day = ?",
                                    (pond, today)),
                "pending": self._count("SELECT count(*) FROM pond_reviews WHERE pond = ?"
                                       " AND koi IS NULL", (pond,)),
                "after": self._count("SELECT coalesce(max(id), 0) FROM pond_reviews"
                                     " WHERE pond = ?", (pond,)),
                "koi": [_koi(fish) for fish in self._store.all(
                    "SELECT id, kind, born, hung, lost FROM pond_koi WHERE pond = ?"
                    " AND state = 'pond' ORDER BY id", (pond,))],
                "tree": {"id": tree, "brooches": self._brooches(pond, tree)},
                "planted": [{"id": old["id"], "full": old["full"], "dx": old["dx"], "dy": old["dy"],
                             "brooches": self._brooches(pond, old["id"])} for old in planted],
                "old": self._count("SELECT count(*) FROM pond_trees WHERE pond = ?"
                                   " AND full IS NOT NULL", (pond,)),
                "lost": self._count("SELECT count(*) FROM pond_koi WHERE pond = ?"
                                    " AND state = 'lost'", (pond,)),
            }

    def trees(self, site, before):
        """The old trees, the newest first, from the one before number
        `before` on (0: from the newest): {"trees": [{"id", "full",
        "planted", "kinds": {kind: brooches of it}}], "more"}."""
        pond = site.address
        with self._store.lock:
            rows = self._store.all(
                "SELECT id, full, dx FROM pond_trees WHERE pond = ? AND full IS NOT NULL"
                " AND (? = 0 OR id < ?) ORDER BY id DESC LIMIT ?", (pond, before, before, PAGE + 1))
            found = []
            for row in rows[:PAGE]:
                kinds = self._store.all(
                    "SELECT kind, count(*) AS brooches FROM pond_koi WHERE pond = ? AND tree = ?"
                    " GROUP BY kind ORDER BY kind", (pond, row["id"]))
                found.append({"id": row["id"], "full": row["full"], "planted": row["dx"] is not None,
                              "kinds": {kind["kind"]: kind["brooches"] for kind in kinds}})
        return {"trees": found, "more": len(rows) > PAGE}

    def lost(self, site, before):
        """The koi that were lost, the last one first, from the one before
        number `before` on (0: from the last): {"koi": [...], "more"}."""
        rows = self._store.all(
            "SELECT id, kind, born, hung, lost FROM pond_koi WHERE pond = ? AND state = 'lost'"
            " AND (? = 0 OR id < ?) ORDER BY lost DESC, id DESC LIMIT ?",
            (site.address, before, before, PAGE + 1))
        return {"koi": [_koi(row) for row in rows[:PAGE]], "more": len(rows) > PAGE}

    def koi(self, site, number):
        """One koi with everything that is known of it, or None: {"id",
        "kind", "born", "state": pond | tree | lost, "tree" and "hung"
        (once it is a brooch), "lost" (the day it was lost for), "cards":
        [{"card", "ease"}] in the order they were answered, "summary"}."""
        pond = site.address
        with self._store.lock:
            row = self._store.one(
                "SELECT id, kind, born, state, tree, hung, lost, summary FROM pond_koi"
                " WHERE pond = ? AND id = ?", (pond, number))
            if row is None:
                return None
            fish = _koi(row)
            fish.update(state=row["state"], summary=row["summary"])
            if row["tree"] is not None:
                fish["tree"] = row["tree"]
            fish["cards"] = [{"card": card["card"], "ease": card["ease"]} for card in self._store.all(
                "SELECT card, ease FROM pond_reviews WHERE pond = ? AND koi = ? ORDER BY id",
                (pond, number))]
        return fish

    def summarize(self, pond, number, line):
        """Keep the AI's line about the cards of koi `number` of the pond
        with the address `pond`."""
        with self._store.tx() as tx:
            tx.execute("UPDATE pond_koi SET summary = ? WHERE pond = ? AND id = ?",
                       (line, pond, number))
