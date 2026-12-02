# rooms/butler/app/rooms/bookscare.py — the care errands of the books room
# (Bindery): what the user can do with a book in the room's own page.
# Delete a book with its file (or only the file), look at the blocklist and
# take a release off it, have the room import a finished download it could
# not import by itself as a book the user names, and read what the room
# knows to be wrong.
#
# Deleting cannot be undone (the house has no backup), so it takes the
# second look of core/sure.py: the first call answers what would go, the
# second one, with the handle it gave, does it. A file's size in that
# answer is the Files room's (what is on the disk): the room itself does
# not always know it. An author that is left without a book is taken out
# by rooms/booksauthors.py. No errand here hands out a key, a download
# address or a folder, or touches the room's settings, its
# indexers or its download clients. Bindery has no quality profile per book
# and no list of its own problems as the three stores have, so there is no
# books.set and no books.replace, and books.health says what the butler
# can see in the room's download list (rooms/booksfetch.py: health).
#
# The room keeps a book's blocklist entries when the book leaves it: they
# then stand among the user's without a book, for good. So a delete takes
# the entries that were blocked for this book alone off the list too, and
# its first call counts them. And a delete with "keep" removes the
# author's folder when the file's going left it empty, as the delete of
# the book itself does.

from core import client as clientmod
from core import shape, sure
from core.opkit import Op, Refused

from rooms import (arr, books, booksauthors, booksfetch, files,
                   filescare)
from rooms import booksbeside as beside
from rooms import booksparts as parts
from rooms import booksroom as room

ROOM = room.ROOM
STORE = room.STORE
MAX_ID = room.MAX_ID
BLOCKED_SHOWN = 40
NOT_KNOWN = ("not known: the Files room could not be asked. The room also "
             "deletes files of the same name with another ending that lie "
             "beside the book's file")


def _named(book):
    title = parts.said(book.get("title"), 120) or "a book"
    by = parts.said(shape.field(book, "author", "authorName"), 80)
    return "%s, by %s" % (title, by) if by else title


def _empty_folders(app, paths):
    """After a book left the room: remove the folder of its author when the
    Files room shows nothing in it any more (the room takes a book's own
    folder when it is empty, never the author's above it). Only a folder
    two levels above a book's file, inside the books folder, and only an
    empty one: nothing that holds anything is touched. The lines for
    "did"; a Files room that cannot be asked only leaves the folder."""
    did, seen = [], set()
    for path in paths:
        where = beside.place(path)
        if where is None or len(where) != 4 or where[0] != "books":
            continue
        folder = where[:2]
        if tuple(folder) in seen:
            continue
        seen.add(tuple(folder))
        try:
            if files.look(app, folder) != ([], {}):
                continue
            filescare._settle(filescare._send_delete(app, folder, 1), "delete")
        except Refused:
            continue
        did.append("removed the author's folder, which was empty")
    return did


def _brought(app, ident):
    """The torrents that brought this book's files in, as rows for
    arr.seeding: the room keeps an imported download in its list for a
    week, with the torrent's own name in the client. Read before the book
    goes; [] when the room cannot be asked."""
    try:
        rows = parts.items(STORE.get(app, "/queue"))
    except Refused:
        return []
    return [{"downloadId": row.get("torrentId")} for row in rows
            if row.get("bookId") == ident and parts.finished(row)]


def _unblocked(app, entries):
    """Take a deleted book's own entries off the room's blocklist; the
    line for "did" (none for none). The book is gone by then: an entry the
    room does not let go is only counted."""
    gone = 0
    for entry in entries:
        try:
            STORE.delete(app, "/blocklist/%d" % entry, also=(404,))
            gone += 1
        except Refused:
            pass
    if not entries:
        return []
    return ["took %d of its releases off the room's blocklist" % gone + (
        "" if gone == len(entries) else "; %d could not be taken off (`butler "
        "books.blocklist` shows them, `butler books.unblock` takes one)"
        % (len(entries) - gone))]


def _delete(ctx):
    app = ctx.app
    if ctx.args.has("author"):
        return booksauthors.delete(ctx)
    book = books._book(ctx)
    keep = ctx.args.flag("keep")
    ident = book["id"]
    have = parts.shelf(book)
    also, pin, sizes = beside.beside(app, book)
    listed, ids = beside.files_of(book, sizes)
    rows = room.of(room.queue(app)[0], ident)
    # the entries blocked for this book alone: they go with the book
    blocked = [] if keep else [
        row["id"] for row in room.blocked(app, ident) if type(row.get("id")) is int
        and str(row.get("scope") or "").lower() != "release"]
    if keep and not have["has"] and not rows:
        raise Refused("nothing", "This book has no file and no download to "
                      "delete; without \"keep\" the book itself leaves the "
                      "room.", 409)
    would = [sure.what(
        "book", _named(book), files=listed or None,
        also=(NOT_KNOWN if also is None and have["has"] else also or None),
        downloads=len(rows) or None, blocklist=len(blocked) or None,
        then=("its files are deleted, with those under \"also\" (the room "
              "takes every file of the same name beside them, its "
              "metadata.opf, and the folder when it is empty then; the "
              "author's folder goes too when nothing is left in it), and "
              "its downloads end; the book stays in the room's list, and the "
              "room no longer looks for it by itself" if keep else
              ("the book leaves the room; its files are deleted, with those "
               "under \"also\" (the room takes every file of the same name "
               "beside them, its metadata.opf, and the folder when it is "
               "empty then; the author's folder goes too when nothing is "
               "left in it); its downloads end" if have["has"] else
               "the book leaves the room; it has no file, so no file is "
               "deleted; its downloads end") + (
                   "; its releases on the room's blocklist (\"blocklist\" "
                   "counts them) are taken off it" if blocked else "")))]

    def do():
        fresh, unread = room.queue(app)
        fresh = room.of(fresh, ident)
        names = sorted({name for name in (parts.blind(row, unread)
                                          for row in fresh) if name})
        if names:
            raise Refused("client_unread", "Nothing was deleted: a download of "
                          "this book is in a download client the room cannot "
                          "read right now (%s), and ended now it would go on "
                          "there unseen. `butler books.health` shows the "
                          "client's state; tell the user."
                          % ", ".join(names), 409)
        did, brought = [], _brought(app, ident)
        for row in fresh:
            if type(row.get("id")) is int:
                swept = room.drop(app, row)
                did.append("ended the download: %s"
                           % (parts.said(row.get("title"), 120) or "a download"))
                did += swept
        if keep:
            if book.get("monitored"):
                STORE.put(app, "/book/%d" % ident, {"monitored": False})
            answer = STORE.delete(app, "/book/%d/file" % ident, also=(400, 404))
            did.append("deleted the file" if answer.status in clientmod.OK
                       else "the room had no file of this book to delete")
            did += _empty_folders(app, beside.paths(book))
            did.append("the book stays in the room's list; the room no "
                       "longer looks for it by itself")
        else:
            STORE.delete(app, "/book/%d" % ident, {"deleteFiles": "true"},
                         also=(404,))
            did.append("deleted: the book and its file" if have["has"]
                       else "deleted: the book (it had no file)")
            did += _empty_folders(app, beside.paths(book))
            did += _unblocked(app, blocked)
        # a torrent that still seeds keeps a copy of its own, and after this
        # delete the only one: the answer names it, or it seeds on until
        # somebody looks into the client
        did += arr.seeding(app, brought)
        app.tally.close(ROOM, room.key(ident))
        if not keep:                       # the book is gone: so is the way it kept to
            app.tally.own_way(ROOM, room.key(ident), False)
        out = {"did": did,
               "note": "The Read room notices at its next look at the "
                       "folders (`butler read.scan`). The book's author "
                       "stays in the room's list."
                       + (" `butler books.retry` fetches the book again."
                          if keep else "")}
        if not keep:                       # the delete is done: a look that fails
            hint = booksauthors.left(app, book)     # only leaves the hint out
            if hint:
                out["hint"] = hint
        return out

    target = "book:%d:%s:%s:%d:%s:%d" % (
        ident, "keep" if keep else "all",
        ".".join(str(one) for one in ids) or ("file" if have["has"] else "none"),
        len(rows), pin, len(blocked))
    return sure.confirm(ctx, target, would, do)


def _block_view(row):
    return {key: value for key, value in {
        "entry": row.get("id") if type(row.get("id")) is int else None,
        "id": row.get("bookId") if type(row.get("bookId")) is int else None,
        "release": parts.said(row.get("title"), 160),
        "when": shape.moment(row.get("createdAt")),
        "why": parts.blocked_why(row)}.items() if value is not None}


def _blocklist(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID, required=False)
    if ident is not None:
        books._book(ctx)
    found = [view for view in (_block_view(row) for row in room.blocked(app, ident))
             if "entry" in view]
    out = shape.listing("blocked", found, BLOCKED_SHOWN)
    out["count"] = len(found)
    out["note"] = ("A blocked release failed before, or books.retry, "
                   "books.stop with \"block\" or the user blocklisted it "
                   "(\"why\" says which). "
                   "The room marks it in a search as one it would not take; "
                   "the butler's own pick (books.add, books.retry) goes "
                   "further and passes over every release of the same name, "
                   "another post of it too. `butler books.unblock` with its "
                   "\"entry\" lets it be taken once more.")
    return out


def _unblock(ctx):
    app = ctx.app
    entry = ctx.args.whole("entry", 1, MAX_ID)
    rows = [row for row in room.blocked(app) if row.get("id") == entry]
    if not rows:
        raise Refused("unknown", "The books room's blocklist has no such "
                      "entry; `butler books.blocklist` shows them.", 404)
    STORE.delete(app, "/blocklist/%d" % entry, also=(404,))
    if type(rows[0].get("bookId")) is int:     # a search can do better again
        room.by_hand(app, rows[0]["bookId"], False)
    return {key: value for key, value in {
        "unblocked": True,
        "release": parts.said(rows[0].get("title"), 160)}.items()
        if value is not None}


def _import(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    chosen = ctx.args.whole("download", 1, MAX_ID, required=False)
    if chosen is not None:
        app.tally.may(ROOM, room.key(ident))   # an import is one more try
    book = room.get(app, ident)
    rows, unread = room.queue(app)
    if chosen is None:
        found = [parts.download_view(
            row, {"download": row["id"], "matched": row.get("bookId") == ident},
            unread) for row in rows
            if parts.importable(row) and type(row.get("id")) is int
            and row.get("bookId") in (ident, None)]
        out = {"downloads": found, "count": len(found)}
        out["note"] = (
            "`butler books.import` with \"id\" and one of these as "
            "\"download\" has the room import that download's files as this "
            "book. \"matched\": false is a download the room could not match "
            "to any book: take it only when its release name is this book."
            if found else
            "The room lists no finished download that it could not import, "
            "neither for this book nor without a book. `butler books.status` "
            "shows what is on its way.")
        # an import is one more try: not named once none is made any more
        return arr.over_note(
            app, ROOM, room.key(ident), out, "These are the finished "
            "downloads the room could not import; \"matched\": false is "
            "one it could not match to any book.", room.KIND) if found else out
    have = parts.shelf(book)
    if have["readable"]:
        raise parts.have_it()
    row = next((row for row in rows if row.get("id") == chosen), None)
    if row is None:
        raise Refused("unknown", "The books room lists no such download; "
                      "`butler books.import` with only \"id\" lists the ones "
                      "that can be imported.", 404)
    if row.get("bookId") not in (ident, None):
        raise Refused("other_title", "That download belongs to another book "
                      "of the books room, not to this id; `butler "
                      "books.import` with only \"id\" lists this book's.", 409)
    if not parts.importable(row):
        raise Refused("not_importable", "That download is %s. Only a finished "
                      "download the room could not import is imported by "
                      "hand; `butler books.status` shows where this one "
                      "stands." % parts.download_state(row), 409)
    fmt = (shape.clean(row.get("quality"), 20) or "").lower()
    if have["has"] and fmt not in parts.BESIDE:
        raise Refused("have", "This book has a file the Read room cannot "
                      "show; only an epub or pdf is put beside it, and this "
                      "download is not marked as one.", 409)
    answer = clientmod.as_dict(STORE.post(
        app, "/queue/manual-import/match",
        {"downloadId": chosen, "bookId": ident}, timeout=120.0))
    app.tally.act(ROOM, room.key(ident), "import", room.again(ident), room.KIND)
    if answer.get("imported") is True or answer.get("retryQueued") is True:
        return {"importing": True,
                "note": "The room imports the download as this book%s. Follow "
                        "it with `%s`." % (
                            "" if answer.get("imported") is True else
                            " at its next look at the download clients",
                            room.again(ident))}
    return {"importing": False,
            "note": "The room has matched the download to this book but knows "
                    "no files of it to import (no download client holds it "
                    "and it kept no folder). `butler books.retry` with "
                    "\"force\": true takes it out and grabs another release."}


OPS = [
    Op("books.delete", _delete, '\'{"id": 12}\'',
       "Delete a book: it leaves the room with its file, and its downloads "
       "end. Or take an author that has no book left out of the room. Two "
       "calls: the first only says what would go.",
       details=("id: the room's id of the book; or author: the room's id of "
                "an author (books.authors lists them). Exactly one of the "
                "two.",
                "keep: true (only with id) deletes only the file (and ends "
                "the downloads); the book stays in the room's list and the "
                "room no longer looks for it by itself. books.retry fetches "
                "it again.",
                "The first call answers \"would\" (the files with their "
                "sizes as they are on the disk; \"also\": what lies beside "
                "them under the same name and goes too; the downloads; "
                "\"blocklist\": how many releases were blocked for this "
                "book alone, which leave the blocklist with it) and "
                "a \"confirm\" handle and does nothing. Check \"would\" "
                "against what the user asked for, then run the same errand "
                "with \"confirm\" added. It cannot be undone: the house has "
                "no backup.",
                "A torrent that brought the book's file in and still seeds "
                "keeps a copy of its own: \"did\" names it with the "
                "torrents.cancel call that removes it.",
                "The room keeps a book's author when the book goes. When "
                "the author has no other book, the answer's \"hint\" names "
                "the call that takes the author out too, and the author's "
                "folder is removed with the book (or, with keep, with its "
                "file) when nothing is left in it.",
                "author: only an author that has no book in the room is "
                "taken out (delete its books first); the row leaves the "
                "room's list and no file or folder is touched. Use it for "
                "an author that was added only for a book that is gone "
                "again, never for one the user follows unless the user "
                "says so (\"would\" says \"followed\").",
                sure.limit_words("deletions"),
                "Refused, with nothing deleted, while a download of the book "
                "is in a download client the room cannot read. The Read room "
                "cannot delete a file; this errand is the one that can."),
       example='butler books.delete \'{"id": 12, "confirm": "c-7k2m9x4p"}\'',
       keys=("id", "author", "keep") + sure.KEYS),
    Op("books.authors", booksauthors.listed, '\'{"q": "word"}\'',
       "The authors the room keeps, by name, with how many books each has "
       "there.",
       details=("q: only names containing this.",
                "Rows: author (the id books.delete takes as \"author\"), "
                "name, books (how many the room lists for the author), have "
                "(how many of them have a file), followed (the room looks "
                "for the author's new books by itself). The two counts are "
                "left out when the room does not give them.",
                "An author with no book stayed behind when its last book "
                "was deleted; books.delete with \"author\" takes it out."),
       keys=("q",)),
    Op("books.blocklist", _blocklist, '\'{"id": 12}\'',
       "The room's blocklist (releases that failed, or that a retry or a "
       "stop with \"block\" put there): one book's, or the newest of all "
       "without \"id\".",
       details=("Rows: entry (for books.unblock), id (the book), release, "
                "when, why.",
                "The room marks a blocked release in a search as one it "
                "would not take. The butler's own pick passes over every "
                "release that has the name of a blocked one, another post "
                "of it too; books.grab takes such a post by hand when the "
                "room lets it."),
       keys=("id",)),
    Op("books.unblock", _unblock, '\'{"entry": 5}\'',
       "Take one release off the blocklist, so the room and the butler's "
       "pick may take it (and other releases of its name) again.",
       details=("Sensible when a release was blocklisted for a reason that "
                "is gone (the disk was full, the download client was down), "
                "not when its download was broken.",),
       keys=("entry",)),
    Op("books.import", _import, '\'{"id": 12}\'',
       "Have the room import a finished download that it could not import "
       "by itself (stuck with that note, or import failed) as this book.",
       details=("Without \"download\": the finished downloads that can be "
                "imported by hand, this book's and those the room matched "
                "to no book, each with a number in \"download\", its release "
                "name, format and the room's problem with it.",
                "download: one of those numbers: the room matches that "
                "download to this book and imports its files. Then follow "
                "with books.wait.",
                "Refused for a book that has a file the Read room can show, "
                "and for a download of another book. The butler names no "
                "folder to the room: a file that no download brought in "
                "cannot be imported here."),
       keys=("id", "download")),
    Op("books.health", booksfetch.health, "",
       "What the butler can see is wrong in the books room: download "
       "clients the room could not read just now, failed downloads, "
       "finished ones it cannot import, and how much room the disk has.",
       details=("Look here when a book is stalled or stuck and its own "
                "status does not say why. The room keeps no list of its own "
                "problems; indexers.status shows whether the indexers "
                "answer.",)),
]
