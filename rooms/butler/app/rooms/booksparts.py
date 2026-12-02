# rooms/butler/app/rooms/booksparts.py — helpers of rooms/books.py (the
# books room, Bindery): what a file's or a release's format is and whether
# the Read room can show it, what a download row and a history row of the
# room mean in the stores' words, the sentences a status carries and a
# search candidate behind its handle (which release to pick, and the rows
# of a release list: rooms/bookspick.py). No errand lives here and nothing
# here talks to a room (rooms/booksroom.py does); every text of the room is
# passed on without any address, key, hash or folder in it (said).
#
# Formats: the Read room shows epub and pdf (and comic archives). A book
# file of another kind (the e-book formats of e-readers, ...) sits in the
# library folder and never shows there. Bindery names no format in a search row:
# the format is a word of the release title, the same tokens the room
# itself looks for.

import json
import math
import posixpath
import re

from core import client as clientmod
from core import shape
from core.opkit import Refused

from rooms import arr, arrcare
from rooms import bookswords as say
from rooms.bookswords import (HAD_BEFORE, NONE_APPROVED, NOTHING,
                              ONLY_UNSHOWN)

FORMATS = ("epub", "azw3", "azw", "mobi", "pdf", "djvu", "cbr", "cbz", "fb2",
           "lit", "rtf", "txt", "zip", "rar", "7z")     # an archive: what is in it is not said
SHOWN = ("epub", "pdf", "cbz", "cbr")   # what the Read room shows, the best first
BESIDE = ("epub", "pdf")                 # what may be fetched beside a file it cannot show
_TOKEN = re.compile(r"(?<![a-z0-9])(%s)(?![a-z0-9])" % "|".join(FORMATS), re.I)

# A download row's status in the stores' state words (rooms/arr.py). An
# `imported` row is history (the room keeps it for a week) and is never
# looked at as a download; `failed` is final too.
STATES = {"failed": "stuck", "importblocked": "stuck",
          "importfailed": "importing", "importpending": "importing",
          "importing": "importing", "completed": "importing",
          "importexternal": "importing", "importheld": "importing",
          "grabbed": "queued", "downloading": "downloading"}
BLOCKED = ("Downloaded, but the room cannot import it by itself (a format it "
           "does not take, or files it cannot match to the book). `butler "
           "books.import` has the room import it as this book; `butler "
           "books.retry` with \"force\": true takes it out with its files, "
           "blocklists its release and grabs the next.")
RETRYING = ("The import failed; the room tries it again by itself a few times "
            "and then marks it as one it cannot import (stuck).")
UNREAD = ("The room could not read this download's client (%s) just now: the "
          "state is the last one it saw, without a percent. Nothing says the "
          "download failed.")
UNREAD_HINT = ("`butler books.health` says whether the room reads its download "
               "clients again; until it does, no download of this book is "
               "taken out or grabbed a second time.")
EVERY = "*"     # the room said its list is partial without naming the client

GRAB_FRESH = 300.0      # a grab this young is "grabbed" while the room lists no download of it
# Why a release is on the room's blocklist. The room writes down the kind
# of the history event it was blocklisted by: a grab's event when somebody
# took the release out on purpose, a failure's when it failed.
BLOCKED_WHY = {
    "grabbed": "taken out on purpose (books.retry with \"force\", books.stop "
               "with \"block\", or in the room's own page)",
    "downloadfailed": "its download failed",
    "importfailed": "the room could not import its download",
    "downloadstalled": "its download stalled"}
EVENTS = {"grabbed": "grabbed", "downloadfailed": "failed",
          "importfailed": "import failed", "bookimported": "imported",
          "downloadfolderimported": "imported", "bookrenamed": "renamed",
          "bookfiledeleted": "file deleted", "downloadstalled": "stalled",
          "downloadrequeued": "queued again", "bookrebound": "matched again",
          "bookfilemoved": "moved"}
UNSAID = ("booklanguagecorrected",)
WHY = ("failed", "import failed", "stalled")

READ_NOTE = ("The Read room shows epub and pdf (and comic archives); "
             "a file of another format goes into the library but never "
             "shows there, so pick an epub or pdf unless the user wants "
             "another.")
WANTED = ("Nothing is on its way. The room does not search again by itself "
          "for this book: `butler books.retry` searches now and grabs a "
          "release the Read room can show; `books.releases` shows everything "
          "on offer.")
STUCK = ("The download failed. `butler books.retry` takes it out, blocklists "
         "its release and grabs another one the Read room can show whose "
         "name is plainly this book; with \"skip\": [handles from "
         "`books.releases`] it passes the releases named over.")
STUCK_BLOCKED = ("The download is finished but the room cannot import it by "
                 "itself (see its \"note\"). `butler books.import` has the "
                 "room import it as this book; when that does not help, "
                 "`butler books.retry` with \"force\": true takes it out of "
                 "the room and the download client with its files, blocklists "
                 "its release and grabs the next one the Read room can show.")
LEFTOVER = ("Another download of this book is in the list; its file is put "
            "beside the one that is there. `butler books.stop` ends it.")
BESIDE_NOTE = ("This book has a %s file, which the Read room cannot show: "
               "only an epub or pdf release can be grabbed, and its file is "
               "put beside the one that is there (which stays).")
FAILED_BESIDE = ("An earlier try that failed. The book's state is that of "
                 "the download beside it; `butler books.stop` takes out both.")
HAVE = ("That book is in the library already, as a file the Read room shows. "
        "The books room fetches what is missing and never replaces a file, "
        "and it has no errand that puts one release in another's place. "
        "When the user wants another copy: `butler books.delete` with "
        "\"keep\": true deletes only the file (two calls; it cannot be "
        "undone), and `butler books.retry`, or `books.releases` with "
        "`books.grab`, then fetch the book anew.")


def have_it():
    """The refusal of a search, a grab or an import for a book that has a
    file the Read room shows. The stores' own sentence (rooms/arr.py)
    names a replace errand, and this room has none."""
    return Refused("have", HAVE, 409)


def first(row, *names):
    for name in names:
        value = row.get(name)
        if value is not None and value != "":
            return value
    return None


def items(value):
    """The rows of an answer that is a list or {items|records: [...]}."""
    if isinstance(value, dict):
        value = value.get("items") if "items" in value else value.get("records")
    return clientmod.as_list(value)


def said(text, cap=240):
    """Any text of the room (a title, a release's name, a message) as one
    line that names no address, no magnet link, no key, no hash, no job
    id and no folder (a file keeps its name); None for nothing. The room
    writes a download client's own failure into its messages, and a
    torrent without its data is named by its hash. Everything of the room
    that reaches an answer goes through here."""
    text = arrcare.no_address(text, 2000)
    if not text:
        return None
    return shape.clean(text.replace("\"(an address)", "(an address)"), cap)


# -- formats ------------------------------------------------------------------------

def release_format(title):
    """The format a release title names ("epub", "pdf", ...; the first
    one when it names several), None when it names none."""
    found = _TOKEN.search(title) if isinstance(title, str) else None
    return found.group(1).lower() if found else None


def file_format(name):
    """A file's ending in lower case ("epub"), None when it has none."""
    ending = posixpath.splitext(name or "")[1].lstrip(".").lower()
    return ending if ending.isalnum() and len(ending) <= 8 else None


def file_name(path, cap=200):
    """A file's name (no folder) as an answer shows it: whole when it
    fits, else cut in the middle, so that its ending stays: a long name
    cut at its end would read as a file of no kind, and a pdf as one the
    Read room cannot show."""
    name = shape.clean(posixpath.basename(path.replace("\\", "/").rstrip("/")), 4000)
    if not name or len(name) <= cap:
        return name
    stem, ending = posixpath.splitext(name)
    ending = ending if len(ending) <= 9 else ""
    return stem[:cap - len(ending) - 1].rstrip() + "…" + ending


def _names(book):
    """The names (no folders) of a book's files, the main one first."""
    values = [book.get("ebookFilePath"), book.get("filePath")]
    files = book.get("bookFiles")
    for item in files if isinstance(files, list) else []:
        if isinstance(item, dict):
            item = first(item, "path", "filePath", "relativePath")
        values.append(item)
    names = []
    for value in values:
        name = file_name(value) if isinstance(value, str) and value.strip() else None
        if name and name not in names:
            names.append(name)
    return names


def shelf(book):
    """What a book has: {"has": a file at all, "readable": one the Read
    room shows, "name", "format"} (the name of a file it shows when there
    is one). A book the room calls imported without naming its file counts
    as readable: the butler never fetches a second copy on a guess."""
    names = _names(book)
    has = str(book.get("status") or "").lower() == "imported" or bool(names)
    shown = [name for name in names if file_format(name) in SHOWN]
    name = (shown or names or [None])[0]
    return {"has": has, "readable": has and (bool(shown) or not names),
            "name": name, "format": file_format(name) if name else None}


def check(title, ident=None):
    """The read.find call that waits for the book. "book" is this room's
    id of it, so the Read room can ask here whether the file is really
    there. A quote in the title is written as JSON's \\u0027, so the
    shell's quotes hold."""
    asked = {"q": title or "TITLE"}
    if type(ident) is int:
        asked["book"] = ident
    asked["wait"] = True
    return "butler read.find '%s'" % json.dumps(asked).replace("'", "\\u0027")


def have_view(view, have, busy, failed=False):
    """What the status of a book with a file adds: its format, and the
    check in the Read room, or why the Read room never shows it; with
    `failed`, that a failed download of it is still in the room's list
    (the status shows none for a book that is there) and what clears it."""
    view["format"] = have["format"]
    if have["readable"]:
        view["hint"] = ("`%s` waits until the Read room shows the book (it "
                        "finds new files by itself)."
                        % check(view.get("title"), view.get("id")))
        if busy:                         # a download on its way, not a failed one
            view["note"] = LEFTOVER
    else:
        view["note"] = ("The file is %s, which the Read room cannot show (it "
                        "shows epub and pdf): the book never appears there. "
                        "`butler books.releases` lists what the indexers "
                        "offer and `books.grab` fetches an epub or pdf beside "
                        "it; the file that is there stays."
                        % (have["format"] or "of a kind"))
    if failed:
        view["note"] = " ".join(part for part in (view.get("note"),
                                                  say.STILL_LISTED) if part)


# -- finding ------------------------------------------------------------------------

def _ident(value):
    """A foreign id (text or number) as text, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def find_item(app, room, row):
    """One candidate of the room's book search, its foreign ids behind a
    handle for books.add; None for a row without them. The handle also
    keeps the room's id of a book that is in the library already
    ("known"), so adding it again wants that book and makes no second."""
    book_id = _ident(row.get("foreignBookId"))
    author_id = _ident(shape.field(row, "author", "foreignAuthorId"))
    if not book_id or not author_id:
        return None
    name = shape.field(row, "author", "authorName")
    kept = {"foreignBookId": book_id, "foreignAuthorId": author_id,
            "authorName": name if isinstance(name, str) else ""}
    date = row.get("releaseDate")
    year = date[:4] if isinstance(date, str) and date[:4].isdigit() else None
    item = {"title": said(row.get("title"), 160),
            "by": said(name, 120), "year": shape.whole(year),
            "language": said(row.get("language"), 20)}
    library = shape.whole(row.get("libraryBookId"))
    own = shape.whole(row.get("id"))
    if library and library > 0:
        item["id"] = library
    elif own and own > 0 and row.get("status"):
        item["id"] = own
    if "id" in item:
        kept["known"] = item["id"]
    item["book"] = app.handles.put(room, kept)
    if "id" in item:
        item["in_library"] = ("have" if str(row.get("status") or "").lower()
                              == "imported" else "wanted")
    return {key: value for key, value in item.items() if value is not None}


# -- downloads ----------------------------------------------------------------------

def _status(row):
    return str(row.get("status") or "").lower()


def finished(row):
    """An imported row: history, not a download."""
    return _status(row) == "imported"


LOST = "lost"   # the butler's own word for a row whose download it ended in the client


def active(row):
    """A download that is on its way or waits for a person (not imported,
    not failed, not ended in the download client itself)."""
    return _status(row) not in ("imported", "failed", LOST)


def blocked(row):
    return _status(row) == "importblocked"


def importable(row):
    """A finished download the room could not put into the library (its
    import failed, or it gave up on it): what a person can match to a
    book by hand."""
    return _status(row) in ("importfailed", "importblocked")


def reached(row):
    """True when the download client took this download (the room keeps
    the client's own name for it then). A failed row that never reached
    the client says nothing against its release."""
    return any(isinstance(row.get(name), str) and row[name]
               for name in ("sabnzbdNzoId", "torrentId"))


def download_state(row):
    return LOST if _status(row) == LOST else STATES.get(_status(row), "downloading")


def standing(rows):
    """One state for a book's download rows: that of the downloads that
    are on their way (or wait for a person) when there are any, for a
    failed row beside them is an earlier try; None for no row."""
    going = [download_state(row) for row in rows if active(row)]
    return arr.overall(going or [download_state(row) for row in rows])


def unread(value):
    """The download clients the room could not read when it made this
    answer of its download list: {the client's id: its name}, with EVERY
    as a key when the room only says the list is partial. Empty when it
    read them all. The room's own message about a client is left out: it
    can hold the client's address and key."""
    found = {}
    if not isinstance(value, dict):
        return found
    for row in clientmod.as_list(value.get("staleClients")):
        if type(row.get("clientId")) is int:
            found[row["clientId"]] = (said(row.get("name"), 40)
                                      or "a download client")
    if value.get("partial") and not found:
        found[EVERY] = "a download client"
    return found


def blind(row, unread):
    """The name of this download's client when the room could not read it
    just now (`unread`, as unread() gives it), else None."""
    ident = row.get("downloadClientId")
    if not unread or type(ident) is not int:
        return None
    return unread.get(ident) or unread.get(EVERY)


def percent(row):
    """How far a download is, 0 to 100, as the room read it in the client
    (a text like "45.5" or "45%"); None when it did not."""
    value = row.get("percentage")
    if isinstance(value, str):
        try:
            value = float(value.strip().rstrip("%").strip())
        except ValueError:
            return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        return None                        # no number, or one too big to be a percent
    return max(0, min(100, int(value)))


def time_left(text):
    """The room's time left for a download as one short text; None for
    none, and for the hundred days a torrent client says when it does not
    know ("2400h 00m"): that is no time anybody waits for."""
    found = re.match(r"\s*(\d+)\s*h", text) if isinstance(text, str) else None
    if found and int(found.group(1)) >= 2400:
        return None
    return said(text, 20)


def download_view(row, extra=None, unread=None, beside=False):
    """One download row as an errand shows it. `unread` (unread()) marks a
    download whose client the room could not read just now. With `beside`
    (another download of the book is on its way) a failed row says
    "failed": it is an earlier try, not where the book stands. The room's
    time left is passed on only for a download that is under way: for a
    torrent that is through it is the client's countdown until it stops
    seeding."""
    state = download_state(row)
    view = {"state": state, "release": said(row.get("title"), 160),
            "via": said(row.get("protocol"), 20),
            "format": said(row.get("quality"), 20),
            "size": shape.size(row.get("size")),
            "grabbed": shape.moment(row.get("grabbedAt"))}
    if state == "downloading":
        view["percent"] = percent(row)
        if view["percent"] is not None and view["percent"] < 100:
            view["time_left"] = time_left(row.get("timeLeft"))
    problem = arr.meaning(said(row.get("errorMessage")))
    if state == "stuck":
        view["problem"] = problem or "The download failed."
    elif problem:
        view["problem"] = problem
    if beside and not active(row):
        view["state"], view["note"] = "failed", FAILED_BESIDE
    elif blocked(row):
        view["note"] = BLOCKED
    elif _status(row) == "importfailed":
        view["note"] = RETRYING
        view["import_tries"] = shape.whole(row.get("importRetryCount")) or None
    elif state in ("queued", "downloading") and blind(row, unread):
        view["note"] = UNREAD % blind(row, unread)
    if extra:
        view.update(extra)
    return {key: value for key, value in view.items() if value is not None}


# -- history ------------------------------------------------------------------------

def _data(row):
    """An event's own facts. The room writes them as JSON inside a text
    ({"guid", "message"} for a failure); a dict is taken as it is."""
    data = row.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except (ValueError, RecursionError):
            data = None
    return data if isinstance(data, dict) else {}


def event_post(row):
    """The id of the post a history event is about (the "guid" among its
    facts, the same text a download row carries), or None."""
    guid = _data(row).get("guid")
    return guid if isinstance(guid, str) and guid else None


def history_view(app, rows, ident, cap=6):
    """(the book's newest `cap` events in plain words, True when the newest
    is a grab younger than five minutes)."""
    kept = [row for row in items(rows) if row.get("bookId") == ident
            and str(row.get("eventType") or "").lower() not in UNSAID]
    kept.sort(key=lambda row: str(first(row, "createdAt", "date")), reverse=True)
    events = []
    for row in kept[:cap]:
        kind = str(row.get("eventType") or "").lower()
        what = EVENTS.get(kind, said(kind, 40))
        event = {"when": shape.moment(first(row, "createdAt", "date")),
                 "what": what, "release": said(row.get("sourceTitle"), 160)}
        if what in WHY:
            event["why"] = arr.meaning(said(first(_data(row), "message") or first(
                row, "message", "errorMessage")))
        events.append({k: v for k, v in event.items() if v is not None})
    fresh = False
    if kept and str(kept[0].get("eventType") or "").lower() == "grabbed":
        age = arr.seconds_since(app, first(kept[0], "createdAt", "date"))
        fresh = age is not None and age < GRAB_FRESH
    return events, fresh


def blocked_why(row):
    """Why a blocklist row is there, in plain words (BLOCKED_WHY); the
    room's own word when it is none of the known ones."""
    reason = row.get("reason")
    word = reason.strip().lower() if isinstance(reason, str) else ""
    return BLOCKED_WHY.get(word) or said(reason, 200)


def failures(answer):
    """The tries a status names as failed in its "history" (a failed
    download, a failed import, a stall), as texts for the tally to
    fingerprint (core/tally.py)."""
    return ["%s|%s" % (row.get("when"), row.get("release"))
            for row in answer.get("history") or ()
            if isinstance(row, dict) and row.get("what") in WHY]
