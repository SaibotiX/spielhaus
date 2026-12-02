# rooms/anki/app/core/tickets.py — the second look before something is
# taken away for good. The house has no backup, so nothing that deletes or
# replaces a whole thing (a deck, chosen notes, the collection here, the
# collection in AnkiWeb) happens in one call.
#
# The first call looks: it answers what would be taken (counts, a sentence)
# and a ticket for exactly that. The second call does it, and only with the
# ticket. A ticket is good for three minutes, once, and only for the thing
# it was made for; they live in memory, so a restart forgets them all.

import secrets
import threading
import time

from core.web import HttpError

LIFE = 180                       # seconds
OPEN_MAX = 200


class Tickets:
    def __init__(self, now=time.monotonic):
        self._now = now
        self._lock = threading.Lock()
        self._open = {}          # ticket -> (what it is for, when it ends)

    def issue(self, what):
        """A ticket for `what` (a short text that names the thing)."""
        ticket = secrets.token_urlsafe(18)
        with self._lock:
            ends = self._now()
            for old in [key for key, (_, until) in self._open.items() if until < ends]:
                del self._open[old]
            while len(self._open) >= OPEN_MAX:
                del self._open[next(iter(self._open))]
            self._open[ticket] = (what, ends + LIFE)
        return ticket

    def redeem(self, ticket, what):
        """Use a ticket up; 409 when it is none, is over, or is for another
        thing than `what`."""
        with self._lock:
            found = self._open.pop(ticket, None) if isinstance(ticket, str) else None
            good = found is not None and found[0] == what and found[1] >= self._now()
        if not good:
            raise HttpError(409, "second_look", "Look at what this takes away first, then "
                            "confirm it (the look is good for three minutes).")
