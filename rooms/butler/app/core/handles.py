# rooms/butler/app/core/handles.py — short names for things Claude may pick
# but must not see whole. A release a room offers carries a download
# address, and such an address often holds an indexer's key; so a release
# list goes out with a handle per row ("r-k3v9x2ab"), and the errand that
# grabs one turns the handle back into the row the butler kept. A handle
# belongs to one room, is valid for half an hour (as long as the rooms keep
# their own search results) and is forgotten at a restart. At most 4000
# are kept; the oldest go first.

import secrets
import threading
import time

from core.opkit import Refused

TTL = 1800.0
CAP = 4000
ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"
# One sentence for a handle that never was one and for one that is too old:
# the butler cannot tell them apart, so it does not say "no longer". Which
# errand lists fresh ones, the door adds (core/registry.py: it knows the
# errand that was asked).
STALE = ("That handle is not known: it never was one of this room's, or it "
         "is older than half an hour (a handle lasts that long and belongs "
         "to one room). Take a fresh one from the errand that lists them.")


# A handle that is alive and another room's is told as that (a release's
# handle of a store given to an errand of the torrent client): the words
# above would send the one who asked looking for a slip in a handle that
# is right, only not this room's.
OTHER = ("That handle is one the %(giver)s room gave out, and this errand "
         "takes one of the %(room)s room's: a handle names one thing in the "
         "room that listed it, and no other room's errand can read it. A "
         "download that a store started shows its handle for the download "
         "client in the store's status and queue: the row's \"job\" or "
         "\"torrent\".")


class Handles:
    def __init__(self, clock=time.monotonic, ttl=TTL, cap=CAP):
        self._clock = clock
        self._ttl = ttl
        self._cap = cap
        self._lock = threading.Lock()
        self._kept = {}                  # handle -> (room, expires, payload)

    def put(self, room, payload):
        """A new handle for `payload` in `room`."""
        now = self._clock()
        with self._lock:
            if len(self._kept) >= self._cap:
                for key in [k for k, row in self._kept.items() if row[1] <= now]:
                    del self._kept[key]
                while len(self._kept) >= self._cap:
                    del self._kept[next(iter(self._kept))]
            while True:
                handle = "r-" + "".join(secrets.choice(ALPHABET) for _ in range(8))
                if handle not in self._kept:
                    break
            self._kept[handle] = (room, now + self._ttl, payload)
        return handle

    def get(self, room, handle):
        """The payload behind `handle`; Refused when it is unknown, too
        old or another room's (a live one of another room in words of
        its own: OTHER)."""
        with self._lock:
            row = self._kept.get(handle) if isinstance(handle, str) else None
        if row is None or row[1] <= self._clock():
            raise Refused("stale_handle", STALE, 404)
        if row[0] != room:
            raise Refused("other_room", OTHER % {"giver": row[0], "room": room}, 404)
        return row[2]

    def drop(self, handle):
        """Forget `handle`: what it named was used and is good once."""
        with self._lock:
            self._kept.pop(handle if isinstance(handle, str) else None, None)
