# rooms/butler/app/rooms/readcare.py — the one care errand of the read room
# (Kavita): take a title off the room's list whose files are gone from the
# disk (read.delete).
#
# The room cannot delete a file, and neither can this errand: it removes a
# row of the room's own list and nothing else. It is needed because the
# room does not scan a library whose folder has become empty, so the last
# title of a library stays listed for good after its file went (a deleted
# manga volume, a book that was the only one). Such an entry is taken out
# only when the Files room says that none of its files is there any more
# (rooms/read.py: gone); a title whose files are there, or of which that
# cannot be known, is refused, because the room would list it again at its
# next scan and the user would think it deleted. Removing a row cannot be
# undone here (a scan brings a title back only while its files exist), so
# the errand takes the second look of core/sure.py. Only two requests are
# sent: GET /api/Series/<id> and DELETE /api/Series/<id>, the id a whole
# number the room itself listed.
#
# The registry takes one module beside a room's own (core/registry.py:
# CARE), so this one also hands on the errand of rooms/readabout.py
# (read.about, which only reads).

from core import shape, sure
from core.opkit import Op, Refused

from rooms import read, readabout

ROOM = read.ROOM
THERE = ("The Read room cannot delete files, and this title's files are on "
         "the disk%s: taken off the list now, it would be listed again at "
         "the room's next scan. Delete the files where they belong (`butler "
         "books.delete`, `butler manga.delete`, or `butler files.delete` for "
         "a single file); the entry then leaves at the next scan, or, when "
         "its library's folder is empty by then, with this errand.")


def _series(client, ident):
    """The room's own row of one title; a refusal when it has none."""
    found = read._asked(client, "/api/Series/%d" % ident)
    if shape.whole(found.get("id")) != ident:
        raise Refused("unknown", "The Read room has no title with that id; "
                      "`butler read.find` gives the ids.", 404)
    return found


def _delete(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, read.MAX_ID)
    client = read._client(app)
    series = _series(client, ident)
    state = read.gone(app, client, ident)
    if state is not True:
        raise Refused("has_files", THERE % (
            "" if state is False else " as far as the butler can tell (the "
            "Files room could not say that they are gone)"), 409)
    name = shape.clean(series.get("name"), 160) or "a title"
    would = [sure.what(
        "entry of the Read room", name,
        library=shape.clean(series.get("libraryName"), 80),
        format=read._named(read.FORMATS, series.get("format")), file="gone",
        then="only the entry leaves the Read room's list. None of its files "
             "is on the disk any more, and no file is touched")]

    def do():
        answer = client.request("DELETE", "/api/Series/%d" % ident,
                                also=(400, 404))
        left = read._asked(client, "/api/Series/%d" % ident)
        if shape.whole(left.get("id")) == ident:
            raise Refused("room_refused", "The Read room still lists that "
                          "title: it did not take it off (HTTP %d). Tell the "
                          "user." % answer.status, 502)
        return {"deleted": True,
                "note": "The entry is off the Read room's list. No file was "
                        "touched."}

    return sure.confirm(ctx, "read:%d:gone" % ident, would, do)


OPS = [
    Op("read.delete", _delete, '\'{"id": 12}\'',
       "Take a title off the Read room's list whose files are gone from the "
       "disk. No file is touched. Two calls: the first only says what "
       "would go.",
       details=("id: the title's id from read.find, where a row whose "
                "files are gone says \"file\": \"gone\" (read.recent "
                "gives the ids too and does not look at the files).",
                "Only for such a title: the room does not scan a library "
                "whose folder became empty, so every title of it that is "
                "still listed stays after its files went (one, or several: "
                "look for each). A title whose files are "
                "on the disk is refused: the room cannot delete files, and "
                "books.delete, manga.delete or files.delete are the errands "
                "for that.",
                "The first call answers \"would\" and a \"confirm\" handle "
                "and does nothing; the same errand with \"confirm\" added "
                "takes the entry off. " + sure.limit_words()),
       example='butler read.delete \'{"id": 12, "confirm": "c-7k2m9x4p"}\'',
       keys=("id",) + sure.KEYS),
] + readabout.OPS
