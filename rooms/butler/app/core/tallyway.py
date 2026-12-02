# rooms/butler/app/core/tallyway.py — which way a title was wanted by: the
# tally's memory of what an add said about that, kept beside its fetches
# (core/tally.py holds one Ways and writes it into the same file).
#
# A user who names the way (torrents only, or Usenet only) wants a title
# with "search": false, or for a book with "via"; the checks and hints of
# its fetch then keep to that way (core/tallytext.py: OWN_WAY). The word
# outlives a fetch's own row (a stop takes the row away, three days
# without a look forget it, and an add that begins no fetch, such as an
# artist's albums wanted without a search, never has one), and it holds
# for the parts of what was wanted (one episode of a season wanted that
# way). So the word has a table of its own:
#   - a key is the tally's key of what was wanted ("movie:36", "album:31",
#     "series:7", "series:7:s1", "series:7:s1:e2"). A key with more than
#     two parts is a part of the key before its last ":" (an episode of
#     its season, a season of its series);
#   - what an add says holds for the key and for every part of it: what
#     was said of the parts before is dropped (the add covers them);
#   - read is the nearest word: the key's own, else its season's, else its
#     series'. And a key keeps to a named way too when an add named one
#     for a part of it since: a retry of the whole season would search
#     for that episode as well.
# A word is a row only where it differs from what the wider key says, so
# the table holds little. It holds rooms, keys and times: no title.
#
# An add of a whole series leaves the word of a special, which such an add
# does not want or search (say() leaves the parts it is told the add does
# not cover). A part that stands apart has a row of its own whatever it
# says: a special wanted with "search": false must not change with the
# series' word when the whole series is wanted by the room's search.

KEPT = 1000                             # words kept; the oldest go first


def _wider(key):
    """The keys `key` is a part of, the nearest first."""
    parts = key.split(":")
    return [":".join(parts[:count]) for count in range(len(parts) - 1, 1, -1)]


def _within(key, parts):
    """True when `key` is one of `parts` or inside one."""
    return any(key == part or key.startswith(part + ":") for part in parts)


class Ways:
    """What the adds said: (room, key) -> [the way, when]. The way is True
    (named, a release is picked by hand), a word ("usenet", "torrent": the
    room's own pick keeps to it) or False (the room's own search)."""

    def __init__(self):
        self._said = {}

    def _above(self, room, key):
        for name in _wider(key):
            said = self._said.get((room, name))
            if said is not None:
                return said[0]
        return False

    def _below(self, room, key):
        return [name for name in self._said
                if name[0] == room and name[1].startswith(key + ":")]

    def say(self, room, key, way, now, but=()):
        """An add spoke of `key`: it was wanted by `way` (see the class).
        `but` are the parts that stand apart: no add of something wider
        covers them (the specials of a series that was wanted as a whole).
        What was said of them stays when `key` is wider, and when `key` is
        one of them, or inside one, its word is a row of its own also where
        it says what the wider key says: that one may change without it."""
        way = way if isinstance(way, str) and way else bool(way)
        spared = [part for part in but if part.startswith(key + ":")]
        for name in self._below(room, key) + [(room, key)]:
            if not _within(name[1], spared):
                self._said.pop(name, None)
        if _within(key, but) or way != self._above(room, key):
            self._said[(room, key)] = [way, now]
            while len(self._said) > KEPT:
                del self._said[min(self._said, key=lambda name: self._said[name][1])]

    def way(self, room, key):
        """The way `key` keeps to: the nearest word an add said of it or of
        what it is a part of; when that names none, True when an add named
        one for a part of `key` since. False for the room's own search."""
        said = self._said.get((room, key))
        own = said[0] if said is not None else self._above(room, key)
        return own or any(self._said[name][0] for name in self._below(room, key))

    def rows(self):
        """The table as it is written down."""
        return [[room, key, way, when]
                for (room, key), (way, when) in sorted(self._said.items())]

    def load(self, rows):
        """Take the table from what was written down; a row that is none
        is left out."""
        for row in rows if isinstance(rows, list) else ():
            if not isinstance(row, list) or len(row) != 4:
                continue
            room, key, way, when = row
            if not (isinstance(room, str) and room and isinstance(key, str) and key
                    and (type(way) is bool or isinstance(way, str) and way)
                    and type(when) in (int, float)):
                continue
            self._said[(room, key)] = [way, when]
