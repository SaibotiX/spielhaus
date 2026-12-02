# rooms/butler/app/rooms/arrdatabase.py — a store asks its database of
# titles on the internet (the film database, the series database). Part of
# what the stores share: rooms/arr.py passes ask_database() on. Only a
# helper: no errand lives here, nothing registers this module, and it only
# reads.
#
# A search by words, and the look at a title's entry before it is added,
# are answered by the store only after it has asked a database on the
# internet. While that one is away the store answers a server error, or
# nothing in time, while every other errand of the room works. The
# refusal then says whose trouble it is and when another try is worth it,
# and it says so only when the store itself answers a small question at
# once: a store that is in trouble as a whole is told as that.

from core import client as clientmod
from core.opkit import Refused

DATABASE_WAIT = 60.0                    # seconds a store gets to ask its database
AWAY = (500, 502, 503, 504)             # a store's answer while its database is away
NO_DATABASE = (
    "The %s room is there and its other errands work, but the database on "
    "the internet that it looks titles up in %s. Nothing was added or "
    "changed. The same call again in two or three minutes is worth it; "
    "when it still fails ten minutes from now, tell the user that the %s "
    "room cannot reach its database of titles (what is in the library and "
    "what is on its way do not need it).")


def ask_database(store, app, path, params, missing=None):
    """GET a route for which the store asks its database of titles on the
    internet (a search by words, a title's entry before it is added): the
    JSON value. A server error, or no answer in time, is the store's way
    of saying that the database did not answer it: refused as
    "no_database", in words that say whose trouble it is and when another
    try is worth it, but only when the store
    itself answers a small question at once; else it is the store's own
    trouble, told as such. With `missing` (a lookup by a title's
    number), that is the answer for a number no title has: a 404, or a
    server error whose words say "not found". (The music room counts such
    calls as well: rooms/musicparts.py.)"""
    client, late = store.client(app), None
    try:
        answer = client.request("GET", store.api + path, params, timeout=DATABASE_WAIT,
                                also=AWAY if missing is None else AWAY + (404,))
    except Refused as refused:
        if refused.error != "timeout":
            raise
        answer, late = None, refused
    if late is None and answer.status not in AWAY:
        return missing if answer.status == 404 else client.value(answer)
    words = "" if late else (clientmod.detail(answer) or "").lower()
    if missing is not None and ("not found" in words or "notfound" in words):
        return missing
    if not _answers(store, app):        # the store itself is in trouble
        raise late or Refused("room_refused", "The %s room answered HTTP %d to "
                              "that." % (store.room, answer.status), 502)
    raise Refused("no_database", NO_DATABASE % (
        store.room, "did not answer it in time" if late else
        "did not answer it (the room said HTTP %d)" % answer.status, store.room),
        504 if late else 503)


def _answers(store, app):
    """True when the store answers a small question at once."""
    try:
        store.get(app, "/system/status", timeout=5.0)
    except Refused:
        return False
    return True
