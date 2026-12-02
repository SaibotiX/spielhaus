# rooms/butler/app/rooms/booksfetch.py — the errands of the books room
# (Bindery) that deal with a book's releases and downloads: the list of
# what the indexers offer, the grab of one release by hand, the retry after
# a failed download and the stop. rooms/books.py registers them and holds
# their help; what is asked of the room is in rooms/booksroom.py, the pick
# and the rows of a list in rooms/bookspick.py.
#
# The room keeps a failed download in its list until somebody takes it out
# (days later it is still there). So no errand here leaves one behind:
# `stop` takes out the failed ones with those that are on their way, `grab`
# takes them out before it sends its release, and `retry` takes them out
# and blocklists their releases.
#
# A release that is another work than the book (the room approves any
# release that names the book's title and its author) can be turned down
# in two ways: `stop` with "block" puts what it takes out on the room's
# blocklist, and `retry` with "skip" passes the releases named over for
# that one call. Neither touches a file of the library or a setting.
# books.health is here too: what the room's download list shows as wrong.

from core import shape
from core.opkit import Refused

from rooms import arr, clientparts
from rooms import bookskept as kept
from rooms import booksparts as parts
from rooms import bookspick as pick
from rooms import booksroom as room
from rooms import bookstake as take
from rooms import bookswords as say

ROOM = room.ROOM
STORE = room.STORE
MAX_ID = room.MAX_ID
SKIPPED = 25                            # the releases one retry may be told to pass over


def releases(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    book = room.get(app, ident)
    have = parts.shelf(book)
    if have["readable"]:
        raise parts.have_it()
    via = take.named(ctx)
    every = room.search(app, ident, book)
    only = kept.only(app, ident)
    unsure = kept.unsure(app, ident)        # nothing found, the second search unanswered
    kept.nothing(app, ident, not every and not unsure)  # the hints follow this search
    kept.other(app, ident, only if every and not take.of(every, only)[0] else None)
    rows, others = take.of(every, via if via in take.VIA else None)
    out, more = pick.listed(app, ROOM, book, ident, rows, arr.RELEASES_SHOWN,
                            kept.also(app, ident))
    free = arr.free_space(STORE, app)
    if free is not None:
        out["disk_free"] = shape.disk(free)
    if only and every:                      # the butler's own pick keeps to one way
        more += say.ONE_WAY_LISTED % only
    if not every:
        out["note"] = say.NOTHING_UNSURE if unsure else say.NOTHING_LISTED
    elif not rows:                          # no row of that way is not no row at all
        # ... and the way the book keeps to is said here too: this note names the
        # other way's list, so it needs that word
        out["note"] = clientparts.other_way(via, others) + (
            say.ONE_WAY_LISTED % only if only else "")
    elif have["has"]:
        out["note"] = parts.BESIDE_NOTE % (have["format"] or "file") + more
    else:
        out["note"] = parts.READ_NOTE + more
    # a grab and a retry are tries: the note says so when none is made any
    # more, and then names no retry
    return arr.over_note(app, ROOM, room.key(ident), out, None if every else
                         "The indexers offer nothing for this book right now.",
                         room.KIND)


def grab(ctx):
    app = ctx.app
    handle = ctx.args.text("release", 20)
    given = ctx.args.whole("id", 1, MAX_ID, required=False)
    payload = app.handles.get(ROOM, handle)
    ident = payload.get("bookId")
    if given is not None and ident != given:
        raise Refused("other_title", "That release was listed for another "
                      "book of the books room, not for this id; list the "
                      "releases of this one again.", 409)
    if type(ident) is not int:
        raise parts.have_it()
    app.tally.may(ROOM, room.key(ident))
    have = parts.shelf(room.get(app, ident))
    fmt = parts.release_format(payload.get("title"))
    if have["readable"]:
        raise parts.have_it()              # never a second copy over a book that is there
    if have["has"] and fmt not in parts.BESIDE:
        raise Refused("have", "This book has a file the Read room cannot "
                      "show; only an epub or pdf release is fetched beside "
                      "it, and this release is not one. `butler "
                      "books.releases` marks each row's format.", 409)
    rows, unread = room.queue(app)
    rows = room.of(rows, ident)
    again = room.again(ident)
    busy = Refused("busy", "A download of this book is in the list already "
                   "(on its way, or stuck there). Follow it with `%s`. When "
                   "another release is wanted, `butler books.retry` with "
                   "\"force\": true takes this one out, blocklists it and "
                   "grabs the next; `butler books.stop` only ends it "
                   "(with \"block\": true it blocklists it too), and gives "
                   "the fetch no new budget." % again, 409)
    if any(parts.active(row) for row in rows):
        raise busy
    warning = arr.space(STORE, app, payload.get("size"), payload.get("protocol"))
    did = []
    try:
        for row in rows:                   # failed ones: they do not outlive this grab
            if type(row.get("id")) is int and not parts.blind(row, unread):
                did += room.end(app, row)
        # one at a time for a book: another call's grab may have come in since
        if take.hand(app, payload, force=not have["has"]) is None:
            raise busy
    except Refused as refused:             # say what was taken out before it failed
        raise room.told(refused, did) from None
    app.tally.act(ROOM, room.key(ident), "grab", again, room.KIND)
    out = {"grabbed": True, "note": "Follow it with `%s`." % again}
    if did:
        out["did"] = did
    if have["has"]:
        out["note"] += " Its file is put beside the one that is there, which stays."
    elif fmt and fmt not in parts.SHOWN:
        out["note"] += (" A %s file goes into the library but never shows in "
                        "the Read room." % fmt)
    if warning:
        out["warning"] = warning
    return out


def _nothing(app, book, line):
    view = room.status(app, book)
    view["did"] = [line]
    return view


def _passed(ctx, ident):
    """The ids of the releases books.retry is told to pass over ("skip":
    handles from books.releases). A handle that is no release of this book
    is refused: passing over another book's release would be a mistake
    nobody sees."""
    handles = ctx.args.items("skip", SKIPPED, required=False)
    if any(not isinstance(handle, str) or not 0 < len(handle) <= 20
           for handle in handles):
        raise Refused("bad_args", "\"skip\" of books.retry must be a list of "
                      "release handles from books.releases; see `butler help "
                      "books.retry`.")
    found = set()
    for handle in handles:
        payload = ctx.app.handles.get(ROOM, handle)
        if payload.get("bookId") != ident or not isinstance(payload.get("guid"), str):
            raise Refused("other_title", "A handle in \"skip\" is not a "
                          "release that was listed for this book; `butler "
                          "books.releases` with this id lists its releases.",
                          409)
        found.add(payload["guid"])
    return found


def retry(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    force = ctx.args.flag("force")
    passed = _passed(ctx, ident)           # no room is asked for this
    app.tally.may(ROOM, room.key(ident))   # before anything is asked of the room
    named = take.named(ctx)
    via = take.asked(app, ident, named)    # one way only: refused before anything is touched
    book = room.get(app, ident)
    if named is not None:                  # the room knows the book: its way from now on
        take.keep(app, ident, named)
    if parts.shelf(book)["has"]:
        return _nothing(app, book, "nothing: the book is in the library already")
    rows, unread = room.queue(app)
    rows = room.of(rows, ident)
    held = room.held(ctx, ident, rows, unread, book)
    if held:
        return held
    if not force and any(parts.blocked(row) for row in rows):
        return _nothing(app, book, (
            "nothing: a download is finished but the room cannot import it by "
            "itself; `butler books.import` has the room import it as this "
            "book, \"force\": true takes it out and grabs another release"))
    if not force and any(parts.active(row) for row in rows):
        return _nothing(app, book, (
            "nothing: a download is on its way and not stuck (\"force\": true "
            "takes it out and grabs another release)"))
    app.tally.act(ROOM, room.key(ident), "retry", room.again(ident), room.KIND)
    events, did, skip = room.history(app, ident), [], set()
    gone = {row["id"] for row in rows if type(row.get("id")) is int}    # taken out below
    try:
        for row in rows:                   # failed ones, and with force the others
            if type(row.get("id")) is not int:
                continue
            lost = parts.download_state(row) == parts.LOST
            if lost or (not parts.reached(row) and not parts.active(row)):
                swept = room.drop(app, row)     # nothing is blocklisted for either
                did.append("%s: %s" % (
                    say.TOOK_LOST if lost else "took out a download that never "
                    "reached the download client",
                    parts.said(row.get("title"), 120) or "a download"))
                did += swept
                if lost:                # another release is what was asked for
                    skip.add((shape.clean(row.get("title"), 300) or "").lower())
                continue
            did += room.end(app, row, events, tell=False, words=(
                "took out the unfinished download", "took out the failed download"))
            skip.add((shape.clean(row.get("title"), 300) or "").lower())
        found, note = take.fetch(app, ident, book, skip, passed, via, gone)
    except Refused as refused:             # say what was taken out before it failed
        raise room.told(refused, did) from None
    return take.after(app, ident, did + found, note)


def stop(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    block = ctx.args.flag("block")
    book = room.get(app, ident)
    rows, unread = room.queue(app)
    rows = [row for row in room.of(rows, ident) if type(row.get("id")) is int]
    held = room.held(ctx, ident, rows, unread, book)
    if held:
        return held
    events = room.history(app, ident) if block and rows else None
    did = []
    try:
        for row in rows:                   # those on their way, and the failed ones
            did += room.end(app, row, events)
    except Refused as refused:             # say what is gone and what is blocklisted
        raise room.told(refused, did) from None
    app.tally.close(ROOM, room.key(ident))
    if not did:
        did = ["nothing: no download of this book is in the room's list"
               + ("; nothing was blocklisted (\"block\" blocklists what this "
                  "call takes out)" if block else "")]
    view = room.status(app, room.get(app, ident))
    view["did"] = did
    return view


def health(ctx):
    """books.health: what the butler can see is wrong in the room's
    download list (the room keeps no list of its own problems)."""
    app = ctx.app
    rows, unread = room.queue(app)
    found = []
    for name in sorted(set(unread.values())):
        found.append({
            "level": "warning", "about": "download client",
            "says": "The room could not read %s just now. Its downloads show "
                    "the last state the room saw, and the butler takes none "
                    "of them out until the room reads it. `butler "
                    "usenet.queue` and `butler torrents.list` ask the "
                    "clients themselves." % name})
    failed = sum(1 for row in rows if not parts.active(row))
    waiting = sum(1 for row in rows if parts.blocked(row))
    if failed:
        found.append({
            "level": "error", "about": "downloads",
            "says": "%d failed in the room's list. `butler books.queue` "
                    "shows them; `butler books.retry` with the book's id "
                    "takes one out and grabs another release, `butler "
                    "books.stop` only takes it out (the way for a book that "
                    "has its file by now)." % failed})
    if waiting:
        found.append({
            "level": "warning", "about": "imports",
            "says": "%d finished but not imported by the room. `butler "
                    "books.import` with the book's id has the room import "
                    "one as that book." % waiting})
    out = {"health": found, "count": len(found)}
    free = arr.free_space(STORE, app)
    if free is not None:
        out["disk_free"] = shape.disk(free)
    if not found:
        out["note"] = ("The books room shows no problem in its download list "
                       "(%d downloads). It asks a download client only while "
                       "that client holds one of them, so an empty list says "
                       "nothing about the clients." % len(rows))
    return out
