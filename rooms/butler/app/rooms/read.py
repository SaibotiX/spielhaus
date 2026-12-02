# rooms/butler/app/rooms/read.py — the read room (Kavita): is a book or a
# manga series there (and, asked to, wait until a new one shows), what came
# in lately, the libraries and when they were last scanned, and a scan of
# every library. The room lists a book under the series its file's own data
# names, with the book's title as a chapter of that series: a search by the
# book's title then finds no series but a chapter, and read.find asks the
# room for the volume of that chapter and the series of that volume, and
# answers that series. The room's search finds a name only when the name
# holds everything asked in one piece, so a book's full title finds neither
# when the room lists the book under a shorter one (no subtitle): it then
# finds only a file, whose name on the disk carries the words. read.find
# asks the room which series that file belongs to
# (/api/Search/series-for-mangafile) and answers that one, with the title
# the file's chapter has in it. The room writes its plain times in the
# house's own zone without saying so; the butler takes the room's UTC field where there
# is one and converts the others (shape.moment, local=True), so every time
# it prints is UTC (or, when the house's zone is not known, says "local").
# The butler signs in as the house's one user and keeps the token it gets.
# The room locks the account after repeated wrong passwords, so a password
# it refused once is never sent again (core/creds.py).
#
# Nothing here reads a book's pages, deletes or changes anything; the scan
# is the one the room's own page offers (read.scan sends it, and read.find
# with "wait" sends it once by itself). The room cannot delete a file: it
# reads the book and manga folders only. A book is deleted with its file in
# the books room (books.delete), downloaded manga chapters in the manga
# room (manga.delete), a single file in the Files room (files.delete).
#
# The room does not scan a library whose folder has become empty (its own
# guard against a disk that is not there), so every title of it that is
# still listed then stays listed after its files are gone (read.scan says
# when it sees such a folder). read.find therefore asks the Files room
# about the files of the titles it finds (gone()): one whose files are all
# gone says "file": "gone" and does not count as there, and read.delete
# (rooms/readcare.py) takes such an entry off the room's list.
#
# read.find with "wait" looks at the cause as well as the effect
# (rooms/players.py): given the Books room's id of the book, it asks that
# room whether the file is in the library and of a kind this room shows,
# and says at once when it is not; and it counts its misses, so no wait is
# asked for without end. Only the requests named in this file are ever
# sent: the room's user is an administrator there. None of them is one of
# the room's Reader calls: for those the room copies or unpacks the file
# into its cache folder, and a find must only read.

import json
import posixpath

from core import client as clientmod
from core import shape
from core.opkit import Op, Refused
from rooms import books, booksparts, files, players
from rooms import readwords
from rooms.readwords import (BY_FILE, FILES, GHOST, INSIDE,
                             NO_DELETE, OTHER_NAME, READS, RECENT, SHORTER,
                             SHOWS, UNASKED)

ROOM = 'read'
DOES = ('the reader for books and manga: is a title there, start a scan, take '
        'a title off the list whose file is gone')
SECRETS = ('READ_USER', 'READ_PASSWORD')
PING = '/api/health'

FOUND = 20
CHAPTERS = 3            # chapters of one search whose series the room is asked for
CHECKED = 5             # titles of one answer whose files the Files room is asked about
FILES_CHECKED = 3       # files of one title that are looked for
KINDS = {0: "manga", 1: "comic", 2: "book"}
FORMATS = {0: "images", 1: "archive", 2: "unknown", 3: "epub", 4: "pdf"}
MAX_ID = 10 ** 9


class ReadLogin(clientmod.Login):
    """Kavita's login: a token for `Authorization: Bearer`."""

    secrets = ("READ_USER", "READ_PASSWORD")

    def sign_in(self, client, user, password):
        body = json.dumps({"username": user, "password": password})
        answer = client.raw("POST", "/api/Account/login",
                            headers={"Content-Type": "application/json"},
                            body=body.encode("utf-8"))
        if answer.status == 401:
            raise clientmod.WrongLogin()
        if answer.status not in clientmod.OK:
            raise Refused("room_refused", "The read room answered HTTP %d to "
                          "the butler's login." % answer.status, 502)
        token = clientmod.as_dict(client.value(answer)).get("token")
        if not isinstance(token, str) or not token:
            raise clientmod.refusal("bad_answer", ROOM)
        return token

    def put(self, headers, token):
        headers["Authorization"] = "Bearer " + token


def _client(app):
    return app.client(ROOM, lambda: clientmod.Client(app, ROOM, ReadLogin()))


def _compact(item):
    return {key: value for key, value in item.items() if value is not None}


def _named(table, value):
    number = shape.whole(value)
    if number in table:
        return table[number]
    return number if number is not None else shape.clean(value, 40)


def when(item, name):
    """The time `name` of a room's row in UTC: its "<name>Utc" field when
    the room gives one, else the plain field, which is the house's own
    time. The room's "no time" (year 1) is None."""
    utc = item.get(name + "Utc")
    if isinstance(utc, str) and utc.strip():
        value = shape.moment(utc)
        # the UTC field may come without its "Z"; it is UTC all the same
        if value and len(value) == 16:
            value += "Z"
    else:
        value = shape.moment(item.get(name), local=True)
    if not value or value.startswith("0001-"):
        return None
    return value


def _asked(client, path, params=None):
    """What the room answers to one GET, as a dict; {} when it does not
    answer for that (an empty answer, a refusal by its status, something
    that is no JSON). A room that cannot be reached is the refusal."""
    try:
        answer = client.request("GET", path, params)
        return clientmod.as_dict(client.value(answer)) \
            if answer.body.strip() else {}
    except Refused as refused:
        if refused.error not in ("room_refused", "bad_answer"):
            raise
        return {}


def _inside(client, chapters):
    """The series that hold the chapters a search found, one row for each
    chapter (the first CHAPTERS of them). The room's search gives a chapter
    with its volume and without its series, so the room is asked for the
    volume (which names its series) and then for that series, each of
    them once however many chapters share it. A chapter whose volume or
    series the room does not answer for is left out.

    Both calls only read. The room's Reader call that names a chapter's
    series in one step is never used: for it the room copies the chapter's
    file into its cache folder (a manga volume would be unpacked there).
    Of a series only its number, name, format and library's name are
    taken; its folder is never read out or passed on."""
    volumes, held, rows = {}, {}, []
    for item in chapters[:CHAPTERS]:
        volume = shape.whole(item.get("volumeId"))
        if volume is None or not 0 < volume <= MAX_ID:
            continue
        if volume not in volumes:
            volumes[volume] = shape.whole(_asked(
                client, "/api/Series/volume", {"volumeId": volume}).get("seriesId"))
        ident = volumes[volume]
        if ident is None or not 0 < ident <= MAX_ID:
            continue
        if ident not in held:
            held[ident] = _asked(client, "/api/Series/%d" % ident)
        series = held[ident]
        if shape.whole(series.get("id")) != ident:
            continue                    # the room did not answer for this series
        rows.append(_compact({
            "id": ident, "title": shape.clean(series.get("name"), 160),
            "library": shape.clean(series.get("libraryName"), 80),
            "format": _named(FORMATS, series.get("format")),
            "book": shape.clean(item.get("titleName"), 160)
            or shape.clean(item.get("title"), 160) or None}))
    return rows


def _chapters(client, ident):
    """The chapters of a series as the room lists them, each with its
    files; None when the room does not answer for it."""
    try:
        rows = client.value(client.request("GET", "/api/Series/volumes",
                                           {"seriesId": ident}))
    except Refused:
        return None
    return [chapter for volume in clientmod.as_list(rows)
            for chapter in clientmod.as_list(volume.get("chapters"))]


def _stem(path):
    """A file's own name, without its folder and its ending."""
    name = posixpath.basename(str(path or "").replace("\\", "/"))
    return shape.clean(posixpath.splitext(name)[0], 160) or None


def _by_file(client, found):
    """The series that hold the files a search found (the first CHAPTERS
    of them), one row for each series. The room is asked which series a
    file belongs to; of the series only its number, name, format and
    library's name are taken, and a file it does not answer for is left
    out. "book" is the title of the chapter that holds the file (the book
    inside the series), or the file's own name when the room gives the
    chapter none. The calls only read (none is a Reader call)."""
    rows, seen = [], set()
    for item in found[:CHAPTERS]:
        ident = shape.whole(item.get("id"))
        if ident is None or not 0 < ident <= MAX_ID:
            continue
        series = _asked(client, "/api/Search/series-for-mangafile",
                        {"mangaFileId": ident})
        number = shape.whole(series.get("id"))
        if number is None or not 0 < number <= MAX_ID or number in seen:
            continue
        seen.add(number)
        inside = next((chapter for chapter in _chapters(client, number) or ()
                       if any(shape.whole(one.get("id")) == ident for one in
                              clientmod.as_list(chapter.get("files")))), {})
        rows.append(_compact({
            "id": number, "title": shape.clean(series.get("name"), 160),
            "library": shape.clean(series.get("libraryName"), 80),
            "format": _named(FORMATS, series.get("format")),
            "book": shape.clean(inside.get("titleName"), 160)
            or shape.clean(inside.get("title"), 160)
            or _stem(item.get("filePath"))}))
    return rows


def _within(name, words):
    """True when `name` stands in `words` in one piece, by its letters and
    digits alone."""
    def flat(text):
        return "".join(sign for sign in str(text or "").lower() if sign.isalnum())
    return bool(flat(name)) and flat(name) in flat(words)


def gone(app, client, ident):
    """Whether a title's files are gone from the disk: True when the Files
    room has none of the first files the room lists for it, False when it
    has one, None when that cannot be known (the room names no file inside
    the library, or a room does not answer). The files' paths are asked of
    the room and of the Files room and passed on to nobody."""
    chapters = _chapters(client, ident)
    if chapters is None:
        return None
    paths = [item.get("filePath") for chapter in chapters
             for item in clientmod.as_list(chapter.get("files"))]
    places = [where for where in (players.place(path) for path in paths) if where]
    if not places:
        return None
    for where in places[:FILES_CHECKED]:
        there = players.on_disk(app, where)
        if there is not False:
            return False if there else None
    return True


def _marked(app, client, out):
    """Mark the first rows of a search whose files are gone from the disk
    ("file": "gone"), with the note that says what that means."""
    for row in out.get("series", ())[:CHECKED]:
        if type(row.get("id")) is int and gone(app, client, row["id"]) is True:
            row["file"] = "gone"
            out["ghost_note"] = GHOST
    return out


def _search(client, query):
    """The series the room's search finds for the words. When it finds
    none, the series that hold the chapters it finds, or else the files it
    finds (a book the room lists under another name, with a note that says
    so), and how many of its files it finds by them ("files_found")."""
    found = clientmod.as_dict(client.get("/api/Search/search",
                                         {"queryString": query}))
    rows = [_compact({"id": shape.whole(item.get("seriesId")),
                      "title": shape.clean(item.get("name"), 160),
                      "library": shape.clean(item.get("libraryName"), 80),
                      "format": _named(FORMATS, item.get("format"))})
            for item in clientmod.as_list(found.get("series"))]
    out = shape.listing("series", rows, FOUND)
    if rows:
        return out
    chapters = clientmod.as_list(found.get("chapters"))
    held = clientmod.as_list(found.get("files"))
    rows = _inside(client, chapters)
    if rows:
        out = {"series": rows, "note": INSIDE}
        if len(chapters) > CHAPTERS:
            out["more"] = len(chapters) - CHAPTERS
    elif held:
        rows = _by_file(client, held)
        if rows:
            out = {"series": rows, "note": BY_FILE % (
                SHORTER if all(_within(row.get("title"), query) for row in rows)
                else OTHER_NAME)}
    if held:
        out["files_found"] = len(held)
    return out


def _scan_all(client):
    client.request("POST", "/api/Library/scan-all")


def _store(app, ident):
    """The Books room's word about the book with its id `ident`
    (players.witness): the file is there when the book has one of a kind
    the Read room shows."""
    def read():
        try:
            book = books.STORE.one(app, "/book/%d" % ident, "book")
        except Refused as refused:
            if refused.error != "unknown":
                raise
            return players.witness(
                "books", "book", known=False, then="`butler books.find` "
                "finds a book and `butler books.add` wants it.")
        have = booksparts.shelf(book)
        wait = books.again(ident)
        status = players.command("books.status", {"id": ident})
        if have["has"] and not have["readable"]:
            return players.witness(
                "books", "book", has=False, status=status,
                why="the book's file is %s, which the Read room cannot show"
                    % (have["format"] or "of a kind"),
                then="`%s` lists what the indexers offer and `butler "
                     "books.grab` fetches an epub or a pdf beside it."
                     % players.command("books.releases", {"id": ident}))
        return players.witness(
            "books", "book", has=bool(have["has"]), wait=wait, status=status,
            why="the book has no file yet",
            mark=players.stamp(ident, have["name"]))

    return players.asked("books", "book", read)


def _find(ctx):
    """The matches. With "wait", nothing found is waited for as long as
    waiting can succeed (rooms/players.py): the Books room is asked first
    when "book" names its book, then one scan and a look every few
    seconds, and the misses are counted. With "file" a title counts as
    there only when the room lists a file by that name in it: the way to
    wait for one more file of a title that is there."""
    from rooms import readabout             # that module is built on this one
    query = ctx.args.text("q", 120)
    wait = ctx.args.flag("wait")
    book = ctx.args.whole("book", 1, MAX_ID, required=False)
    name = readabout.named(ctx)
    app = ctx.app
    client = _client(app)
    asked = _compact({"q": query, "book": book, "file": name, "wait": True})

    def look():
        out = _marked(app, client, _search(client, query))
        there = [row for row in out["series"] if row.get("file") != "gone"]
        if name is None:
            return bool(there), out
        for row in there[:CHECKED]:
            row["holds"] = readabout.held(client, row.get("id"), name)
        out["series"] = [_compact(row) for row in out["series"]]
        out["file_listed"] = any(row.get("holds") for row in out["series"])
        return out["file_listed"], out

    key = "book:%d" % book if book is not None else players.words_key(
        query if name is None else query + " / " + name)
    out = players.follow(
        ctx, key, players.command("read.find", asked), "Read", look,
        lambda: _scan_all(client), wait,
        ask=None if book is None else lambda: _store(app, book),
        lacks=lambda found: readwords.NO_FILE if name and found["series"]
        else readwords.NOTHING, top="books",
        unasked="" if name else UNASKED, also=RECENT,
        aside="" if book is not None else READS)
    if not out["series"]:
        out["note"] = " ".join(part for part in (
            out.get("note"), SHOWS, "" if book is not None else READS,
            FILES % out["files_found"] if out.get("files_found") else "") if part)
    if out.get("ghost_note"):
        out["note"] = " ".join(part for part in (
            out.get("note"), out.pop("ghost_note")) if part)
    return out


def _size(item):
    """How long a title is, as the room counts it: {"pages"} for all but an
    epub. An epub has no pages: what the room calls so are the parts its
    file is made of, a few dozen for a whole novel, which would make the
    book read like a summary. Those go out as "sections", with the room's
    count of the book's words once it has one."""
    fmt, count = _named(FORMATS, item.get("format")), shape.whole(item.get("pages"))
    if fmt != "epub":
        return {"format": fmt, "pages": count}
    return {"format": fmt, "sections": count,
            "words": shape.whole(item.get("wordCount")) or None}


def _recent(ctx):
    limit = ctx.args.whole("limit", 1, 40, required=False, default=15)
    found = _client(ctx.app).post("/api/Series/recently-added-v2", {},
                                  params={"PageNumber": 1, "PageSize": limit})
    rows = [_compact(dict({"id": shape.whole(item.get("id")),
                           "title": shape.clean(item.get("name"), 160),
                           "library": shape.clean(item.get("libraryName"), 80)},
                          **_size(item), added=when(item, "created")))
            for item in clientmod.as_list(found)]
    return {"series": rows[:limit]}


def _libraries(ctx):
    rows = [_compact({"name": shape.clean(item.get("name"), 80),
                      "kind": _named(KINDS, item.get("type")),
                      "last_scan": when(item, "lastScanned")})
            for item in clientmod.as_list(_client(ctx.app).get(
                "/api/Library/libraries"))]
    return {"libraries": rows}


def _scan(ctx):
    _scan_all(_client(ctx.app))
    out = {"scanning": True, "note": readwords.SCAN}
    skipped = [name for name, place in readwords.FOLDERS
               if files.emptied(ctx.app, *place, missing=True)]
    if skipped:                         # the room leaves an empty library out
        out["skipped"] = skipped
        out["note"] += "".join(readwords.SKIPPED % name for name in skipped)
    return out


OPS = [
    Op("read.find", _find, '\'{"q": "title"}\'',
       "Is a book or a manga series in the Read room? Up to 20 matches.",
       details=readwords.FIND + (SHOWS, NO_DELETE),
       example='butler read.find \'{"q": "some series", "wait": true}\'',
       keys=("q", "wait", "book", "file")),
    Op("read.recent", _recent, '\'{"limit": 15}\'',
       "The series and books that came into the Read room last, newest "
       "first.",
       details=("limit: 1 to 40 (15 when left out).",
                "Rows: id, title, library, format, pages, added (when it "
                "came in, UTC). An epub has no pages: its row says "
                "\"sections\" (the parts its file is made of, a few dozen "
                "for a whole novel: no measure of its length) and, once "
                "the room has counted them, \"words\".",
                "A book whose file names a series of its own is listed "
                "here under that series, not under the book's title: the "
                "place to look when read.find does not show a new book. "
                "read.about with a row's id shows what its file says of "
                "itself (translator, publisher, real length)."),
       keys=("limit",)),
    Op("read.libraries", _libraries, "",
       "The Read room's libraries with their kind and when each was last "
       "scanned (last_scan, UTC).", details=(readwords.LAST_SCAN,)),
    Op("read.scan", _scan, "",
       "Ask the Read room to scan every library now. To wait for a new "
       "title, use read.find with \"wait\": true instead (it scans by "
       "itself and counts its misses); with \"file\" too for one more "
       "file of a title that is there.",
       details=("The room leaves out a library whose folder is empty (its "
                "last_scan in read.libraries then stays as it was): every "
                "title of such a library that is still listed stays, and "
                "read.find shows each with \"file\": \"gone\". The answer "
                "names such a library in \"skipped\".",)),
]
