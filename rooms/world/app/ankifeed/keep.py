# rooms/world/app/ankifeed/keep.py — what the room keeps for the feed, and
# what is read of it.
#
#   ankifeed_places  for each deck the feed was run on, how far it has come:
#                    the place in the deck's order of the card it shows next
#   ankifeed_guides  the notes the AI wrote on a deck, and when
#   ankifeed_cards   every card the AI was asked about, by its number in the
#                    cards' room, with what it was asked about: a digest of
#                    the card's text as it was then, and the recipe the
#                    pairs were made by (pairs.py). A card whose text or
#                    recipe has changed since is asked about anew. `skip`:
#                    the AI found nothing to ask on it (a picture's name):
#                    the feed passes it over
#   ankifeed_pairs   the pairs the AI made of a card, in their order. A card
#                    of ankifeed_cards without a pair and without `skip` is
#                    one whose pairs could not be used: the feed shows it as
#                    it is
#
# A deck and a card are known by the numbers the cards' room gives them. No
# text of a card is kept, and no name of a deck.

from core import store as storemod

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS ankifeed_places (deck INTEGER PRIMARY KEY, position INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ankifeed_guides (deck INTEGER PRIMARY KEY, guide TEXT NOT NULL,"
    " made TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ankifeed_cards (card INTEGER PRIMARY KEY, digest TEXT NOT NULL,"
    " recipe TEXT NOT NULL, skip INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS ankifeed_pairs (card INTEGER NOT NULL, place INTEGER NOT NULL,"
    " question TEXT NOT NULL, answer TEXT NOT NULL, PRIMARY KEY (card, place))",
)


class Keep:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store

    def places(self):
        """How far the feed has come, deck by deck: [{"deck", "position"}]."""
        return [{"deck": row["deck"], "position": row["position"]} for row in self._store.all(
            "SELECT deck, position FROM ankifeed_places ORDER BY deck")]

    def place(self, deck, position):
        with self._store.tx() as tx:
            tx.execute("INSERT INTO ankifeed_places (deck, position) VALUES (?, ?)"
                       " ON CONFLICT (deck) DO UPDATE SET position = excluded.position",
                       (deck, position))

    def guides(self):
        """The notes there are: [{"deck", "guide", "made"}]."""
        return [{"deck": row["deck"], "guide": row["guide"], "made": row["made"]}
                for row in self._store.all("SELECT deck, guide, made FROM ankifeed_guides ORDER BY deck")]

    def guide(self, deck):
        """The notes on `deck` as text, or "" when it has none."""
        row = self._store.one("SELECT guide FROM ankifeed_guides WHERE deck = ?", (deck,))
        return row["guide"] if row is not None else ""

    def set_guide(self, deck, guide):
        with self._store.tx() as tx:
            tx.execute("INSERT INTO ankifeed_guides (deck, guide, made) VALUES (?, ?, ?)"
                       " ON CONFLICT (deck) DO UPDATE SET guide = excluded.guide, made = excluded.made",
                       (deck, guide, storemod.utc_text()))

    def drop_guide(self, deck):
        with self._store.tx() as tx:
            tx.execute("DELETE FROM ankifeed_guides WHERE deck = ?", (deck,))

    def pairs(self, card, digest, recipe):
        """What is kept for `card`, made of exactly this text by exactly this
        recipe: {"card", "pairs": [{"question", "answer"}], "skip": the AI
        found nothing to ask on it}, or None when the card must be asked
        about."""
        with self._store.lock:
            row = self._store.one("SELECT digest, recipe, skip FROM ankifeed_cards WHERE card = ?",
                                  (card,))
            if row is None or row["digest"] != digest or row["recipe"] != recipe:
                return None
            pairs = [{"question": pair["question"], "answer": pair["answer"]} for pair in self._store.all(
                "SELECT question, answer FROM ankifeed_pairs WHERE card = ? ORDER BY place", (card,))]
            return {"card": card, "pairs": pairs, "skip": bool(row["skip"])}

    def set_pairs(self, card, digest, recipe, pairs, skip=False):
        """Keep what the AI made of `card`, in place of what was kept before."""
        with self._store.tx() as tx:
            tx.execute("DELETE FROM ankifeed_pairs WHERE card = ?", (card,))
            tx.execute("INSERT INTO ankifeed_cards (card, digest, recipe, skip) VALUES (?, ?, ?, ?)"
                       " ON CONFLICT (card) DO UPDATE SET digest = excluded.digest,"
                       " recipe = excluded.recipe, skip = excluded.skip",
                       (card, digest, recipe, int(skip)))
            for place, pair in enumerate(pairs):
                tx.execute("INSERT INTO ankifeed_pairs (card, place, question, answer)"
                           " VALUES (?, ?, ?, ?)", (card, place, pair["question"], pair["answer"]))
