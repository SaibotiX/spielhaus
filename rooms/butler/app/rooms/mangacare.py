# rooms/butler/app/rooms/mangacare.py — the care errands of the manga room
# (Suwayomi): what the user can do with a manga in the room's own page.
# Delete downloaded chapters, take a manga off the library list, and take
# chapters out of the download queue.
#
# Deleting chapters cannot be undone (the house has no backup, and a source
# can drop a chapter any day), so it takes the second look of core/sure.py:
# the first call answers what would go, the second one, with the handle it
# gave, does it. Cancelling ends something that is only on its way, and
# manga.want puts a manga back on the list: neither needs one.
#
# The mutations below are written for the room's pinned version (v2.3).
# Every errand is built the same careful way: it first reads (the queue and
# the manga, with queries of rooms/manga.py), then sends one mutation that
# names only ids it has just seen in the room, then reads again and reports
# what the room shows, not what was asked. A mutation the room does not know
# is refused by the room as a whole before anything changes, and reaches
# Claude as one sentence.
#
# The room's one login could also change its settings (the list of
# extension stores) and install extensions, which is other people's code
# running in the house. No errand here or in rooms/manga.py does: the
# documents sent are the named constants, and none of them names a
# setting or an extension.
#
# Three looks help. manga.why asks a chapter's source, through the room,
# for the list of its pages (PAGES): the room's queue says that a chapter
# failed and never why. The first call of manga.delete says what lies on
# the disk for the chapters it would delete (on_disk: the Files room is
# asked, the room only for the group it puts in front of a file's name,
# NAMES), so the "would" names files that can be held against files.list,
# not a bare count. And the butler asks which source a manga is from
# (SOURCE_OF): the room keeps a manga's files in a folder named after its
# source, and the same title can be there from two sources (which is what
# the hints advise when a source fails), so the first folder of that title
# may hold another copy's files. When the room refuses one of these looks,
# the answer says so and nothing else changes.

from core import client as clientmod
from core import shape, sure, tally
from core.opkit import Op, Refused

from rooms import files, manga
from rooms import mangaparts as parts
from rooms import mangawords as words

ROOM = manga.ROOM
FILES_SHOWN = 12                        # chapter files one "would" names
TOP_TRIED = 40                          # folders of manga/mangas looked into for the manga's

DELETE = ("mutation ($ids: [Int!]!) { deleteDownloadedChapters(input: "
          "{ids: $ids}) { chapters { id } } }")
DEQUEUE = ("mutation ($ids: [Int!]!) { dequeueChapterDownloads(input: "
           "{ids: $ids}) { downloadStatus { state } } }")
UNWANT = ("mutation ($id: Int!) { updateManga(input: {id: $id, patch: "
          "{inLibrary: false}}) { manga { id title inLibrary } } }")

PAGES = ("mutation ($id: Int!) { fetchChapterPages(input: {chapterId: $id}) "
         "{ pages } }")
NAMES = ("query ($id: Int!) { mangas(condition: {id: $id}) { nodes { id "
         "chapters { nodes { id scanlator } } } } }")
SOURCE_OF = ("query ($id: Int!) { mangas(condition: {id: $id}) { nodes { id "
             "source { displayName } } } }")
UNSURE = ("%d folders under manga/mangas hold a manga of this name (one for "
          "each source it was fetched from), and the room did not say which "
          "source this one is from: no file is named here")

READ_SCAN = ("The Read room drops them at its next look at the folders "
             "(`butler read.scan`).")


def _flat(text):
    """A name by its letters and digits alone: what stays the same however
    the room writes a title or a chapter's name as a file's name."""
    return "".join(sign for sign in str(text or "").lower() if sign.isalnum())


def _groups(app, ident):
    """{chapter: the group its source names for it}: the room puts that in
    front of the chapter's file name. {} when the room does not say."""
    try:
        nodes = shape.field(manga.gql(app, NAMES, {"id": ident}), "mangas", "nodes")
    except Refused:
        return {}
    rows = [row for node in clientmod.as_list(nodes) if node.get("id") == ident
            for row in clientmod.as_list(shape.field(node, "chapters", "nodes"))]
    named = {shape.whole(row.get("id")): row["scanlator"] for row in rows
             if isinstance(row.get("scanlator"), str)}
    named.pop(None, None)               # a row whose id is no number is nobody's
    return named


def _source(app, ident):
    """The name of the manga's source as the room writes it: the folder of
    its files under manga/mangas is named after it. None when the room does
    not say."""
    try:
        nodes = shape.field(manga.gql(app, SOURCE_OF, {"id": ident}), "mangas", "nodes")
    except Refused:
        return None
    for node in clientmod.as_list(nodes):
        name = shape.field(node, "source", "displayName")
        if node.get("id") == ident and isinstance(name, str) and _flat(name):
            return name
    return None


def _folder(app, ident, title):
    """(the manga's folder as the Files room names it, or None; how many
    folders of its title there are when the butler cannot tell which is
    this manga's, else 0). Every source's folder may hold one of the
    title: the room is asked which source this manga is from, and only a
    folder under that source's name is this manga's. When the room does not
    say, a single folder of the title is taken."""
    top = files.look(app, ["manga", "mangas"])
    found = []
    for source in (top[0] if top else [])[:TOP_TRIED]:
        inside = files.look(app, ["manga", "mangas", source])
        found += [["manga", "mangas", source, one] for one in (inside[0] if inside else ())
                  if _flat(one) == _flat(title)]
    if not found:
        return None, 0
    source = _source(app, ident)
    if source is not None:
        found = [where for where in found if _flat(where[2]) == _flat(source)]
    if len(found) == 1:
        return found[0], 0
    return None, len(found) if source is None else 0


def on_disk(app, ident, title, rows):
    """What lies on the disk for the chapters `rows` of one manga, as
    fields of a "would" row: "folder" (the manga's, as the Files room
    names it), "files" (the first FILES_SHOWN chapters with their file and
    its size) and "size" (of all of them) when every chapter's file was
    found; else "files_found" and "folder_holds". {} when the manga's
    folder is not found or the Files room cannot be asked: the "would"
    then names the chapters alone; "folder_unsure" when several folders
    could be it and the room did not say which. The room names its folders
    and files itself; they are matched by letters and digits alone, and a
    chapter that two files could be is matched to none."""
    try:
        where, several = _folder(app, ident, title)
        held = files.look(app, where) if where else None
    except Refused:
        return {}
    if several:
        return {"folder_unsure": UNSURE % several}
    if held is None:
        return {}
    groups, found = _groups(app, ident), []
    for row in rows:
        stems = {_flat(row.get("name")), _flat(groups.get(row["chapter"])) + _flat(
            row.get("name"))}
        mine = [name for name in held[1] if _flat(name.rpartition(".")[0]) in stems]
        if len(mine) == 1 and _flat(row.get("name")):
            found.append({"chapter": row.get("name"), "file": mine[0],
                          "size": shape.size(held[1][mine[0]]), "_bytes": held[1][mine[0]]})
    out = {"folder": "/".join(where)}
    if len(found) == len(rows):
        out["size"] = shape.size(sum(one.pop("_bytes") for one in found))
        out["files"] = found[:FILES_SHOWN]
    else:
        out["files_found"] = "%d of %d" % (len(found), len(rows))
        out["folder_holds"] = "%d files, %s" % (
            len(held[1]), shape.size(sum(held[1].values())) or "0 B")
    return out


def _delete(ctx):
    app = ctx.app
    ident = manga._manga_id(ctx)
    wanted = manga.asked(ctx, "downloaded")
    found = manga.known(app, ident)
    chapters = {row["chapter"]: row for row in found["chapters"]}
    if wanted is None:
        rows = [row for row in found["chapters"] if row["downloaded"]]
    else:
        parts.strangers(wanted, chapters)
        rows = [row for row in found["chapters"]
                if row["chapter"] in wanted and row["downloaded"]]
    if not rows:
        raise Refused("nothing", "No chapter of this manga%s is downloaded, "
                      "so there is nothing to delete; `butler manga.chapters` "
                      "shows which are." % (" named here" if wanted else ""),
                      409)
    ids = sorted(row["chapter"] for row in rows)
    would = [sure.what(
        "manga chapters", found["title"], chapters=len(ids),
        first=rows[0].get("name"),
        last=rows[-1].get("name") if len(rows) > 1 else None,
        not_downloaded=(len(wanted) - len(ids)) or None if wanted else None,
        then="their files are deleted from the library; the manga stays on "
             "the room's list, and a chapter can be fetched again only "
             "while its source still has it", **on_disk(app, ident, found["title"], rows))]

    def do():
        manga.gql(app, DELETE, {"ids": ids})
        app.tally.close(ROOM, parts.key(ident))
        try:
            after = {row["chapter"]: row["downloaded"]
                     for row in manga.known(app, ident)["chapters"]}
        except Refused:
            return {"asked": len(ids),
                    "warning": "The room took the deletion but did not answer "
                               "the look afterwards; `butler manga.chapters` "
                               "shows what is still downloaded."}
        still = sum(1 for one in ids if after.get(one))
        out = {"deleted": len(ids) - still, "note": READ_SCAN}
        if still:
            out["warning"] = ("%d of them still count as downloaded in the "
                              "room; `butler manga.chapters` shows which."
                              % still)
        return out

    target = "manga:%d:delete:%s" % (ident, tally.fingerprint(ids))
    return sure.confirm(ctx, target, would, do)


def _unwant(ctx):
    app = ctx.app
    ident = manga._manga_id(ctx)
    _downloader, rows = manga.queue(app)
    queued = sum(1 for row in rows if row.get("id") == ident)
    try:                                # how many chapters stay in the library
        have = sum(1 for row in manga.known(app, ident)["chapters"] if row["downloaded"])
    except Refused:
        have = None                     # the room does not say: the note stays general
    data = manga.gql(app, UNWANT, {"id": ident})
    row = clientmod.as_dict(shape.field(data, "updateManga", "manga"))
    if not row:
        raise clientmod.refusal("bad_answer", ROOM)
    view = {key: value for key, value in {
        "id": shape.whole(row.get("id")),
        "title": shape.clean(row.get("title"), 160),
        "in_library": bool(row.get("inLibrary")), "downloaded": have,
        "in_queue": queued or None}.items() if value is not None}
    if view["in_library"]:
        view["warning"] = ("The room still lists it: it did not take the "
                           "change.")
        return view
    if not queued:
        parts.end(app, ident)
    view["note"] = (
        words.OFF + (words.MAY_STAY if have is None else words.STAY % have if have
                     else words.NONE_STAY)
        + (" %d chapters of it are still in the queue and go on: `%s` ends "
           "them." % (queued, parts.command("cancel", ident)) if queued else "")
        + " `butler manga.want` puts it back.")
    return view


def _cancel(ctx):
    app = ctx.app
    ident = manga._manga_id(ctx)
    wanted = manga.asked(ctx, "queued")
    _downloader, rows = manga.queue(app)
    mine = [row for row in rows if row.get("id") == ident
            and type(row.get("chapter")) is int]
    picked = [row for row in mine if wanted is None or row["chapter"] in wanted]
    ids = sorted({row["chapter"] for row in picked})
    out = {"cancelled": 0}
    if wanted is not None and len(wanted) > len(ids):
        out["not_in_queue"] = len(wanted) - len(ids)
    if not ids:
        if not mine:
            parts.end(app, ident)
        out["left"] = len(mine)
        out["note"] = ("No chapter of this manga%s is in the room's queue; "
                       "`butler manga.queue` shows what is."
                       % (" named here" if wanted else ""))
        return out
    manga.gql(app, DEQUEUE, {"ids": ids})
    _downloader, rows = manga.queue(app)
    left = [row for row in rows if row.get("id") == ident]
    still = sum(1 for row in left if row.get("chapter") in ids)
    out.update({"cancelled": len(ids) - still, "left": len(left)})
    if not left:
        parts.end(app, ident)
    if still:
        out["warning"] = ("%d of them are still in the room's queue; `butler "
                          "manga.queue` shows them." % still)
    out["note"] = ("Taken out of the room's queue. A chapter that was "
                   "half-way is not in the library; the chapters that are "
                   "downloaded stay. `butler manga.fetch` queues a chapter "
                   "afresh.")
    return out


def _why(ctx):
    """Ask a chapter's source for the list of its pages, once, and say
    what it answers: the only reason for a failed chapter there is to
    have."""
    app = ctx.app
    ident = manga._manga_id(ctx)
    chapter = ctx.args.whole("chapter", 1, manga.MAX_ID)
    known = {row["chapter"]: row for row in manga.known(app, ident)["chapters"]}
    parts.strangers([chapter], known)
    queued = next((row for row in manga.queue(app)[1] if row.get("id") == ident
                   and row.get("chapter") == chapter), None)
    out = {"id": ident, "chapter": chapter, "name": known[chapter].get("name"),
           "downloaded": known[chapter]["downloaded"]}
    if queued is not None:
        out["in_queue"] = {name: queued[name] for name in ("state", "percent", "tries")
                           if name in queued}
    try:
        pages = shape.field(manga.gql(app, PAGES, {"id": chapter}),
                            "fetchChapterPages", "pages")
    except Refused as refused:
        if refused.error != "room_refused":
            raise
        if getattr(refused, "fetching", False):     # it failed while it asked the source
            out.update(source="refused", said=refused.sentence, note=words.SOURCE_REFUSED)
        else:                           # the room's own no: the source was never asked
            out.update(source="not_asked", said=refused.sentence, note=words.ROOM_REFUSED)
        return out
    if not isinstance(pages, list):     # no list of pages is no answer of a source
        raise clientmod.refusal("bad_answer", ROOM)
    count = len(pages)
    out.update(source="answers", pages=count, note=(
        words.SOURCE_LISTS % count if count else words.SOURCE_EMPTY) + (
        words.THERE if out["downloaded"] else ""))
    return out


OPS = [
    Op("manga.delete", _delete, '\'{"id": 12, "chapters": [101, 102]}\'',
       "Delete downloaded chapters of a manga: their files leave the "
       "library. Two calls: the first only says what would go.",
       details=words.DELETE_HELP + (sure.limit_words("deletions"),),
       example='butler manga.delete \'{"id": 12, "confirm": "c-7k2m9x4p"}\'',
       keys=("id", "chapters") + sure.KEYS),
    Op("manga.unwant", _unwant, '\'{"id": 12}\'',
       "Take a manga off the room's library list (manga.want puts it "
       "back). No file is touched.",
       details=("Its downloaded chapters stay in the library: manga.delete "
                "deletes them, best before the manga is off the list. The "
                "answer says how many there are (\"downloaded\").",
                "Chapters of it that are in the queue go on downloading; "
                "in_queue says how many, manga.cancel ends them."),
       keys=("id",)),
    Op("manga.cancel", _cancel, '\'{"id": 12}\'',
       "Take chapters of a manga out of the room's download queue: the "
       "ones waiting, the one downloading and the ones that failed.",
       details=("chapters: a list of up to 500 chapter values (manga.queue "
                "shows them as \"chapter\"), or \"queued\" (every chapter "
                "of the manga that is in the queue; the default).",
                "Nothing in the library is touched: downloaded chapters "
                "stay. cancelled: how many left the queue; left: how many "
                "of the manga are still in it; not_in_queue: named ones "
                "that were not there.",
                "With nothing of the manga left in the queue, the butler "
                "stops following its fetch. After a check that named "
                "trouble it keeps the count, so a manga.fetch of the same "
                "chapters is one more try, not a new start; the fetch "
                "leaves `butler pending` either way."),
       keys=("id", "chapters")),
    Op("manga.why", _why, '\'{"id": 12, "chapter": 101}\'',
       "Why does a chapter fail? Ask its source for the chapter's pages "
       "once and say what the source answers.",
       details=words.WHY_HELP, keys=("id", "chapter")),
]
