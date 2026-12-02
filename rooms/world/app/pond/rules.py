# rooms/world/app/pond/rules.py — what becomes of the cards the player
# answered. The page tells them in the order they were answered, with the
# day each belongs to and the day it is now; this module counts them and
# lets the pond live by them:
#
#   - A card is counted once, however often it is told: it is known by the
#     number of its answer.
#   - Every `each` cards a koi comes, of a kind drawn by chance from the
#     pond's stock (a kind's share is how likely it is). A card counts
#     whatever its interval, and cards of two days add up.
#   - A pond holds `holds` koi. When one more comes, the oldest leaves the
#     pond for the tree, as a brooch, and stays there for good.
#   - A tree holds so many brooches. When one more comes, the full tree
#     becomes an old tree (it is in the book from then on) and a young one
#     takes the brooch.
#   - A day that ended with fewer than `daily` cards costs the pond its
#     rarest koi (of two alike, the younger). A day is closed only once:
#     cards of it that are told later still count towards the next koi,
#     and bring nothing back.
#
# Things happen in the order of the days: the cards of a day, then that
# day's end. A koi that came on the third day is not lost for the first.
# Nothing here reads a clock: the days are the page's word, which has them
# from the room that holds the cards.

from pond import days

FAR = 3660                   # days a pond may lie untold of; beyond that the day is refused


class TooFar(Exception):
    """The day told lies further ahead than any pond is left alone."""


def pick(stock, chance):
    """A kind of the stock ({kind: share}), drawn with chance() in [0, 1)."""
    mark = chance() * sum(stock.values())
    for kind, share in stock.items():
        mark -= share
        if mark < 0:
            return kind
    return kind                  # chance() answered 1, or the shares rounded away


class _Hand:
    """The pond while cards are counted, inside one transaction."""

    def __init__(self, tx, site, chance, events):
        self.tx, self.site, self.chance, self.events = tx, site, chance, events
        pond = self.pond = site.address
        one = lambda sql: tx.execute(sql, (pond,)).fetchone()[0]
        self.pending = one("SELECT count(*) FROM pond_reviews WHERE pond = ? AND koi IS NULL")
        self.last = one("SELECT coalesce(max(id), 0) FROM pond_koi WHERE pond = ?")
        self.swimming = [(row["id"], row["kind"]) for row in tx.execute(
            "SELECT id, kind FROM pond_koi WHERE pond = ? AND state = 'pond' ORDER BY id", (pond,))]
        self.trees = one("SELECT coalesce(max(id), 0) FROM pond_trees WHERE pond = ?")
        self.tree = one("SELECT coalesce(max(id), 0) FROM pond_trees WHERE pond = ?"
                        " AND full IS NULL")
        self.hung = tx.execute("SELECT count(*) FROM pond_koi WHERE pond = ? AND tree = ?",
                               (pond, self.tree)).fetchone()[0]

    def count(self, review):
        """Count one card; a koi comes with every `each`-th."""
        told = self.tx.execute(
            "INSERT OR IGNORE INTO pond_reviews (pond, id, day, card, ease) VALUES (?, ?, ?, ?, ?)",
            (self.pond, review["id"], review["day"], review["card"], review["ease"]))
        if told.rowcount == 0:
            return                           # counted before
        self.pending += 1
        if self.pending < self.site.each:
            return
        self.pending = 0
        self.last += 1
        fish = (self.last, pick(self.site.stock, self.chance))
        self.tx.execute("UPDATE pond_reviews SET koi = ? WHERE pond = ? AND koi IS NULL",
                        (fish[0], self.pond))
        self.tx.execute("INSERT INTO pond_koi (pond, id, kind, born, state)"
                        " VALUES (?, ?, ?, ?, 'pond')", (self.pond, fish[0], fish[1], review["id"]))
        self.swimming.append(fish)
        self.events.append({"what": "came", "koi": fish[0], "kind": fish[1]})
        if len(self.swimming) > self.site.holds:
            self.hang(self.swimming.pop(0), review["id"])

    def hang(self, fish, moment):
        """The pond's oldest koi becomes a brooch on the tree."""
        if self.tree == 0 or self.hung >= self.site.tree_holds:
            if self.tree:
                self.tx.execute("UPDATE pond_trees SET full = ? WHERE pond = ? AND id = ?",
                                (moment, self.pond, self.tree))
                self.events.append({"what": "archived", "tree": self.tree})
            self.trees += 1
            self.tree, self.hung = self.trees, 0
            self.tx.execute("INSERT INTO pond_trees (pond, id) VALUES (?, ?)", (self.pond, self.tree))
        self.tx.execute("UPDATE pond_koi SET state = 'tree', tree = ?, hung = ? WHERE pond = ?"
                        " AND id = ?", (self.tree, moment, self.pond, fish[0]))
        self.hung += 1
        self.events.append({"what": "hung", "koi": fish[0], "kind": fish[1], "tree": self.tree})

    def close(self, day):
        """A day ended: with too few cards, the rarest koi leaves the pond."""
        if self.site.daily <= 0 or not self.swimming:
            return
        done = self.tx.execute("SELECT count(*) FROM pond_reviews WHERE pond = ? AND day = ?",
                               (self.pond, day)).fetchone()[0]
        if done >= self.site.daily:
            return
        # a kind the pond no longer stocks can never come again: none is rarer
        fish = min(self.swimming, key=lambda one: (self.site.stock.get(one[1], 0), -one[0]))
        self.swimming.remove(fish)
        self.tx.execute("UPDATE pond_koi SET state = 'lost', lost = ? WHERE pond = ? AND id = ?",
                        (day, self.pond, fish[0]))
        self.events.append({"what": "lost", "koi": fish[0], "kind": fish[1], "day": day})


def take(store, site, today, reviews, more, chance):
    """Count `reviews` ([{"id", "day", "card", "ease"}], checked by the
    caller; no day after `today`) and close the days that ended. `more`:
    further cards follow in another call, so no day after the last card's
    is closed yet. Answers what happened, in order: [{"what": "came", "koi",
    "kind"}, {"what": "hung", "koi", "kind", "tree"}, {"what": "archived",
    "tree"}, {"what": "lost", "koi", "kind", "day"}]. Raises TooFar."""
    events = []
    with store.tx() as tx:
        row = tx.execute("SELECT since, settled, today FROM ponds WHERE pond = ?",
                         (site.address,)).fetchone()
        if row is None:                      # the pond's first day: nothing before it counts
            since, settled, heard = today, days.shifted(today, -1), today
            tx.execute("INSERT INTO ponds (pond, since, settled, today) VALUES (?, ?, ?, ?)",
                       (site.address, since, settled, heard))
        else:
            since, settled, heard = row["since"], row["settled"], row["today"]
        if days.apart(settled, today) > FAR:
            raise TooFar()
        hand = _Hand(tx, site, chance, events)

        def close_before(day):
            nonlocal settled
            while days.shifted(settled, 1) < day:
                settled = days.shifted(settled, 1)
                hand.close(settled)

        for review in sorted(reviews, key=lambda one: one["id"]):
            if review["day"] < since:
                continue
            close_before(review["day"])      # the days that ended before this card
            hand.count(review)
        if not more:
            close_before(today)
        tx.execute("UPDATE ponds SET settled = ?, today = ? WHERE pond = ?",
                   (settled, max(today, heard), site.address))
    return events
