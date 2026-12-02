# rooms/butler/app/rooms/bookstake.py — the butler's own search-and-pick
# for a book of the books room (Bindery): books.add and books.retry
# (rooms/books.py, rooms/booksfetch.py) call fetch() and after(). What is
# asked of the room is in rooms/booksroom.py, the rule of the pick in
# rooms/bookspick.py, what is remembered between calls in rooms/bookskept.py.
#
# One way only. For a user who names the way (Usenet only, torrents only),
# an errand that picks takes "via": the pick then looks at that way's rows
# alone, and the book keeps to it (rooms/bookskept.py: way) at every later
# retry until another "via" is said ("any": both ways again). A book wanted
# with "search": false and no way named is picked for only once an add or a
# retry is told the way: asked() refuses before anything is touched. A way
# is written down by keep() alone, once the room has answered for the book,
# and an add that names none leaves the way a book the room has already
# keeps to.
#
# One at a time. Two calls that pick for one book at the same moment would
# both find the room's list empty and both grab: hand() gives the room a
# release under the book's own lock, after one more look at that list.

import threading

from core import shape
from core.opkit import Refused

from rooms import booksparts as parts
from rooms import bookspick as pick
from rooms import booksroom as room
from rooms import bookskept as kept
from rooms import bookswords as say

VIA, ANY = kept.VIA, kept.ANY
PICKS = 3                               # releases offered to the room per search
_LOCK = threading.Lock()


def named(ctx):
    """The "via" of an errand: "usenet", "torrent", "any", or None when it
    was left out."""
    return ctx.args.choice("via", VIA + (ANY,), None)


def asked(app, ident, named):
    """The way books.retry picks by: the "via" it names (`named`), else the
    way the book keeps to. None for both ways. Refused, before anything is
    touched, for a book that was wanted with "search": false and never told
    a way. Nothing is written down here: that is keep()'s, once the room
    has answered for the book."""
    if named is not None:
        return named if named in VIA else None
    via = kept.way(app, ident)
    if via is True:
        raise Refused("bad_args", say.NAME_WAY)
    return via or None


def keep(app, ident, named, search=True, new=False):
    """Write down what an errand says of a book's way, and give the way its
    pick goes by: "usenet" or "torrent", None for both, True for none at
    all until one is named. Called once the room has answered for the book,
    so a refused errand has changed nothing (no row for a book the room
    does not know, no way lifted while the room is down).
    A "via" is the book's way from now on ("any": both again). Without one,
    a book the room has already keeps the way it has: an add that names
    none does not lift it, so the next retry never takes a release of the
    way the user ruled out. "search": false
    alone holds the pick back for a new book and for one that kept to no
    way; a way that was named stays."""
    if named is not None:
        way = named if named in VIA else False
    elif new:
        way = not search
    else:
        way = kept.way(app, ident)
        if search or way:
            return way or None
        way = True
    app.tally.own_way(room.ROOM, room.key(ident), way)
    return way or None


def alone(app, ident):
    """The lock a release for one book is handed to the room under."""
    with _LOCK:
        return app.client("books-alone", dict).setdefault(ident, threading.Lock())


def hand(app, payload, had=(), force=False, gone=()):
    """room.send for a pick and for a grab by hand: one at a time for a
    book, and only while no download of it is on its way. None when one is
    by now: another call was faster (two books.add of one new book at the
    same moment both search and both find the list empty). The room writes
    a download into its list before it answers a grab, so this look sees
    the other call's. `gone` are the ids of the list's rows this very call
    has taken out: a room that still lists one for a moment would show the
    call its own row, and a retry with "force" would grab nothing, with
    "another call was faster". Only a whole number is looked up among
    them: the room's value is never hashed, so a row whose id is a list or
    an object ends no errand."""
    ident = payload.get("bookId")

    def own(row):
        return type(row.get("id")) is int and row["id"] in gone

    with alone(app, ident):
        if any(parts.active(row) for row in room.of(room.queue(app)[0], ident)
               if not own(row)):
            return None
        return room.send(app, payload, had, force)


def of(rows, via):
    """(the rows of one way, how many rows the other way has); every row
    and 0 when `via` names none."""
    mine = [row for row in rows
            if via is None or str(row.get("protocol") or "").lower() == via]
    return mine, len(rows) - len(mine)


def fetch(app, ident, book, skip=(), passed=(), via=None, gone=()):
    """Search and grab by the house's rule (bookspick.pick), leaving out
    the releases whose names are in `skip`, the blocklisted ones and those
    whose ids are in `passed`, and with `via` the rows of the other way;
    (the lines for "did", the note). A release the room will not take
    because it has had it before is passed over for the next, at most
    PICKS times. The indexers are asked for seeders at most once, and only
    when the pick has to choose among torrents. What the search left to
    do by hand, or found nothing at all, is remembered for the hints
    (rooms/bookskept.py). `gone`: the ids of the rows the caller has just
    taken out of the room's list (hand)."""
    refused = {(shape.clean(row.get("title"), 300) or "").lower()
               for row in room.blocked(app, ident)} | set(skip)
    every = room.search(app, ident, book)
    rows, others = of(every, via)
    did, seen = [say.ONE_WAY_DID % via] if via else [], []
    names = pick.known(book, kept.also(app, ident))

    def ask():
        if not seen:
            seen.append(pick.seeds(app, book, rows))
        return seen[0]

    def none(note):
        """Nothing was grabbed: remember why, and say it for this way. Rows
        of the other way alone are nothing to take by hand: the hints must
        not send the reader to the very way that was ruled out."""
        unsure = kept.unsure(app, ident)       # the second search was not answered
        kept.nothing(app, ident, not every and not unsure)
        kept.by_hand(app, ident, bool(rows))
        kept.other(app, ident, via if every and not rows else None)
        if unsure:
            note = say.NOTHING_UNSURE
        elif via and not rows and others:
            note = say.ONE_WAY_NOTHING % {
                "via": via, "count": others,
                "other": [way for way in VIA if way != via][0]}
        elif via and every:
            note += say.ONE_WAY % {"via": via}
        return did + ["nothing grabbed (see \"note\")"], note
    took = False
    for _ in range(PICKS):
        chosen, more = pick.pick(rows, refused, names, passed, ask)
        if chosen is None:                 # `more` is the note that says why
            return none(parts.HAD_BEFORE if took else more)
        title = shape.clean(chosen.get("title"), 300) or ""
        sent = hand(app, pick.payload(chosen, ident), had=(409,), force=True, gone=gone)
        if sent is None:                   # another call was faster: its download is listed
            return did + [say.OTHER_CALL], None
        if sent:
            return did + ["grabbed: %s" % (parts.said(title, 160)
                                           or "a release")], say.worded(more)
        refused.add(title.lower())
        took = True
        did.append("not taken, the room has had this release before: %s"
                   % (parts.said(title, 160) or "a release"))
    return none(parts.HAD_BEFORE)


def after(app, ident, did, note):
    """The status after a grab was tried: "grabbed" until the room lists
    the download. (When releases were offered and none was taken, the
    status's hint already names the list and the grab by hand.)"""
    view = room.status(app, room.get(app, ident))
    if did[-1].startswith("grabbed") and view["state"] == "wanted":
        view["state"] = "grabbed"
        view.pop("hint", None)
    view["did"] = did
    if note:
        view["note"] = note
    return view
