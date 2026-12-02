# rooms/butler/app/rooms/books.py — the books room (Bindery): find an
# e-book, want it, fetch it in a format the Read room can show, follow its
# download until the file is in the library, and help it along when a
# download fails. The room hands a release to the Usenet client first and
# the torrent client second and imports the finished file into
# /library/books, where the Read room shows epub and pdf (and comic
# archives); a file of another kind sits there and never shows.
#
# Bindery is not one of the three stores of rooms/arr.py, but its errands
# use the same state words. The room does not search by itself for a book
# the butler adds (a new author is unmonitored, and the room's own search
# skips those), and its own pick puts an e-reader format above epub; so `add` adds
# without a search and then searches and picks itself (rooms/booksparts.py:
# the formats and the rows' meanings; rooms/bookspick.py: the pick, which
# also keeps the butler from taking another work that merely names the
# book; rooms/booksroom.py: what is asked of the room and told to it). A
# release's download address stays in the butler behind a handle. A
# release is listed and grabbed only for a book without a file, or for one
# whose only file the Read room cannot show (then only an epub or pdf, put
# beside that file, which stays), and never while a download of the book is
# on its way. `stop` takes a book's downloads out of the room's list and
# out of the download client with their data; `retry` does the same for a
# failed one, blocklists its release and grabs the next (those four
# errands: rooms/booksfetch.py). No errand here touches a file of the
# library or a setting; deleting a book or its file and the rest of what
# the room's own page can do are the care errands (rooms/bookscare.py).
# Every fetch is in the butler's tally (core/tally.py): `add` begins one,
# `wait` checks it on the tally's schedule, `retry` and `grab` count
# against its budget, `stop` ends it.

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused

from rooms import arr, booksauthors
from rooms import booksfetch as fetch
from rooms import bookskept as kept
from rooms import booksparts as parts
from rooms import booksroom as room
from rooms import bookstake as take
from rooms import bookswords as say

ROOM = room.ROOM
DOES = 'e-books: find a book, want it, follow the download'
SECRETS = ('BOOKS_API_KEY',)
PING = '/api/v1/auth/status'
STORE = room.STORE
KIND = room.KIND
MAX_ID = room.MAX_ID
key, again, status = room.key, room.again, room.status
FOUND = 8
LISTED = 60
PAGES = 4
PAGE = 500
QUEUED = 50
SEARCH_TIMEOUT = 90.0


def _book(ctx):
    return room.get(ctx.app, ctx.args.whole("id", 1, MAX_ID))


def _find(ctx):
    app = ctx.app
    rows = clientmod.as_list(STORE.get(
        app, "/search/book", {"term": ctx.args.text("q", 120)},
        timeout=SEARCH_TIMEOUT))
    found = []
    for row in rows:
        item = parts.find_item(app, ROOM, row)
        if item:
            found.append(item)
        if len(found) >= FOUND:
            break
    return {"books": found}


def _handed(app, body):
    """Hand a new book to the room: (the room's id of it, True). For a book
    the room has already, (that book's id, False): a handle from a find
    made before the book was added does not know it, and the room's own
    refusal of the second add (HTTP 409, with words about a page of the
    room) says nothing useful, so it is answered with the book the room
    has."""
    client = STORE.client(app)
    answer = client.request("POST", STORE.api + "/author/book", data=body,
                            timeout=60.0, also=(409,))
    made = clientmod.as_dict(client.value(answer)) if answer.body.strip() else {}
    if answer.status == 409:
        if type(made.get("existingBookId")) is not int:
            raise Refused("room_refused", "The books room answered HTTP 409 to "
                          "that: %s" % (clientmod.detail(answer)
                                        or "it gave no reason"), 502)
        return made["existingBookId"], False
    if type(made.get("id")) is not int:
        raise clientmod.refusal("bad_answer", ROOM)
    return made["id"], True


def _add(ctx):
    app = ctx.app
    payload = app.handles.get(ROOM, ctx.args.text("book", 20))
    named, search = take.named(ctx), ctx.args.flag("search", True)
    ident, added, authors = payload.get("known"), False, None
    if type(ident) is not int:
        authors = booksauthors.ids(app)     # was the author there before this book?
        body = {name: payload.get(name) for name in (
            "foreignBookId", "foreignAuthorId", "authorName")}
        # the room's own pick prefers an e-reader format, which the Read room cannot show
        body.update({"searchOnAdd": False, "mediaType": "ebook"})
        ident, added = _handed(app, body)
    if not added:
        app.tally.may(ROOM, key(ident))    # fetching it again is one more try
    rows = room.of(room.queue(app)[0], ident)
    book = room.get(app, ident)
    # the name the find showed counts as the author's too (rooms/bookskept.py)
    also = kept.also(app, ident, book, payload.get("authorName"))
    # the way this add names holds from now on; one that names none leaves
    # the way a book the room had already keeps to (rooms/bookstake.py)
    via = take.keep(app, ident, named, search, added)
    if parts.shelf(book)["has"]:
        did, note = ["nothing: the book has its file already"], None
    elif rows:
        did, note = ["nothing: a download of this book is in the room's list "
                     "already (`butler books.retry` helps a failed one along)"], None
    elif not search or via is True:
        did, note = [say.NO_WAY_DID if search else say.NOT_SEARCHED_DID], None
    else:
        did, note = take.fetch(app, ident, book, via=via)
    if also:
        did = [say.ALSO_DID % {"found": also[0], "filed": parts.said(
            shape.field(book, "author", "authorName"), 120)}] + did
    view = take.after(app, ident, did, note)
    view["added"] = added
    if added and authors is not None and type(book.get("authorId")) is int:
        view["author_added"] = book["authorId"] not in authors
    if view["state"] != "have":
        room.begin(app, ident, view)
    return arr.disk_note(STORE, app, view)


def _list(ctx):
    app = ctx.app
    query = ctx.args.text("q", 120, required=False).strip().lower()
    missing = ctx.args.flag("missing")
    busy = {}
    for row in room.queue(app)[0]:
        if type(row.get("bookId")) is int:
            busy.setdefault(row["bookId"], []).append(row)
    books, offset = [], 0
    for _ in range(PAGES):
        page = clientmod.as_dict(STORE.get(app, "/book", {"limit": PAGE,
                                                          "offset": offset}))
        rows = clientmod.as_list(page.get("items"))
        books += rows
        offset += PAGE
        total = shape.whole(page.get("total"), 0)
        if not rows or offset >= total:
            break
    found = []
    for book in books:
        title = parts.said(book.get("title"), 160) or ""
        if type(book.get("id")) is not int or (query and query not in title.lower()):
            continue                       # no book an errand could be asked about
        state = ("have" if parts.shelf(book)["has"] else
                 parts.standing(busy.get(book["id"], [])) or "wanted")
        if missing and state == "have":
            continue
        item = {"id": book["id"], "title": title,
                "by": parts.said(shape.field(book, "author", "authorName"), 120),
                "state": state}
        found.append({key: value for key, value in item.items()
                      if value is not None})
    found.sort(key=lambda item: item["title"].lower())
    out = shape.listing("books", found, LISTED)
    out["count"] = len(found)
    return out


def _status(ctx):
    return status(ctx.app, _book(ctx))


def _wait(ctx):
    ident = ctx.args.whole("id", 1, MAX_ID)
    minutes = ctx.args.whole("minutes", 1, arr.WAIT_MAX, required=False)
    return room.follow(ctx, ident, minutes)


def _queue_errand(ctx):
    rows, unread = room.queue(ctx.app)
    views = []
    for row in rows:
        extra = {"id": row.get("bookId") if type(row.get("bookId")) is int else None,
                 "title": parts.said(shape.field(row, "book", "title"), 160)}
        views.append(parts.download_view(
            row, {k: v for k, v in extra.items() if v is not None}, unread))
        if len(views) <= arr.LOOKUPS:   # a torrent: the client's own word, as in the status
            room.client_word(ctx.app, row, views[-1], unread)
    out = shape.listing("downloads", views, QUEUED)
    out["count"] = len(views)
    if unread:
        out["unread"] = sorted(set(unread.values()))
        out["note"] = ("The room could not read these download clients just "
                       "now; their downloads show the last state it saw.")
    return out


OPS = [
    Op("books.find", _find, '\'{"q": "title and author"}\'',
       "Look a book up by title or author (the room asks its metadata "
       "sources; it can take a minute): up to eight candidates.",
       details=("q: the title, best with the author's name.",
                "Each candidate has a handle in \"book\" for books.add (valid "
                "for half an hour). One that is in the library already "
                "carries its id and in_library (have or wanted)."),
       example='butler books.find \'{"q": "a book some author"}\'', keys=("q",)),
    Op("books.add", _add, '\'{"book": "r-k3v9x2ab"}\'',
       "Want a book: it is added to the room as an e-book, then the butler "
       "searches and grabs a release the Read room can show (epub before "
       "pdf) whose name is plainly this book. Safe to repeat.",
       details=("book: the handle from books.find.",
                "The pick: the room approves any release that names the "
                "title and the author, a parody, a summary or another volume "
                "too. So the butler takes only a release whose name is "
                "plainly this book: it holds the book's title and the "
                "author's surname, no word that marks another kind of thing "
                "(a summary, a study, a collection, a retelling, a comic), "
                "no number that is no year and no word for another language "
                "(another volume, a translation; any named language, when "
                "the room names none for the book), no other word standing with the "
                "title itself (a sequel or a parody is named \"Title and "
                "More\") and at most two other words apart from it (a "
                "publisher in brackets). Among those: the fewest other "
                "words, then a torrent nobody is known to seed behind every "
                "other row (a Usenet row needs no seeder), then epub before "
                "pdf. A torrent the indexers list with 0 seeders is never "
                "taken.",
                "The room may file the author under another spelling than "
                "books.find showed (another language's): \"did\" says so "
                "then, and a release may give the author's name either way.",
                "via: usenet or torrent, for a user who names the way: "
                "the pick takes a release of that way only, now and at "
                "every later books.retry or books.add of this book (its "
                "status says \"only_via\"), until one of them names another "
                "(\"any\": both ways again). Leaving \"via\" out lifts "
                "nothing.",
                "search: false wants the book and picks nothing: "
                "books.releases (with \"via\" for one way) and books.grab "
                "then pick by hand, and a later books.retry or books.add "
                "picks only once it is told a \"via\".",
                "The butler searches a second time itself: under the short "
                "title and the author's surname for a title with a subtitle "
                "(the room asks with the whole title and misses releases "
                "named without it), and under the title alone when nothing "
                "at all was found (the room asks with the author's name in "
                "front). Of those rows it takes one by itself only when its "
                "name is plainly the book and says epub or pdf.",
                "When no approved epub or pdf is plainly the book, nothing "
                "is grabbed and \"note\" and \"hint\" say so: books.releases "
                "and books.grab then pick by hand, and another books.retry "
                "would only spend a try. That also happens to a true release "
                "whose name adds a subtitle or a series the room's title "
                "lacks: counting words cannot tell it from another work. "
                "(One form is taken all the same: a series name with the "
                "book's number right in front of the title, \"Series 01 - "
                "Title\" or \"[Series 01] Title\"; books.releases says how "
                "the words are counted.)",
                "When the indexers offer the book only in formats the Read "
                "room cannot show, or nothing at all, nothing is grabbed "
                "either and \"note\" says what to do; the room does not "
                "search by itself for this book later.",
                "The answer is the book's status with its id, \"added\", "
                "\"author_added\" (true when the author came into the room "
                "with this book, so whoever takes the book out again may "
                "take the author out too; false when the room kept the "
                "author already) and "
                "\"did\" (what was grabbed). After a grab its \"note\" says "
                "what to do when the release is another work after all "
                "(books.retry with \"force\" or \"skip\", books.stop with "
                "\"block\"). A book the room has already is not added "
                "twice, whatever handle names it: one without a file and "
                "without a download is searched for again.",
                "Follow it with books.wait."),
       keys=("book", "via", "search")),
    Op("books.list", _list, '\'{"q": "word", "missing": true}\'',
       "The books of the room, by title, with their state.",
       details=("q: only titles containing this.",
                "missing: true leaves out the books that have their file."),
       keys=("q", "missing")),
    Op("books.status", _status, '\'{"id": 12}\'',
       "Where one book stands: have, downloading, importing, stuck (with "
       "the problem), wanted and so on.",
       details=("id: the room's id of the book (from books.add, books.find "
                "or books.list).",
                "States: have, importing, downloading, getting_info (a "
                "torrent whose description nobody has given the torrent "
                "client yet: after four minutes of that a check of "
                "books.wait calls it stalled), queued (the client has it, "
                "not started), paused, grabbed, stuck, wanted (nothing on "
                "its way; the room does not search again by itself: "
                "books.retry does). For a torrent the butler asks the "
                "torrent client itself: a \"note\" says when it finds no "
                "peers.",
                "With have: \"file\" (its name), \"format\" (its ending) and "
                "the read.find call that waits until the Read room shows it; "
                "a \"note\" when the Read room cannot show that format. "
                "When more than one file belongs to the book (a release "
                "can bring several formats), \"files\" names them all with "
                "their sizes: \"beside\": true for one the room does not "
                "list itself, \"shows_in_read\": false for one the Read "
                "room cannot show.",
                "\"only_via\": the one way this book is fetched by, when "
                "an add or a retry named one (\"via\").",
                "\"downloads\" lists what is on its way (each with its "
                "format, a running one with its percent when the room could "
                "read it in the client, and time_left only while it is "
                "under way; a stuck one with its problem), \"blocked\" how "
                "many releases the room refuses and why, \"history\" the "
                "last events (grabbed, imported, failed, import failed, file "
                "deleted, ...). Times are UTC.",
                "The room keeps a failed download in its list until it is "
                "taken out. Beside a download that is on its way it says "
                "\"failed\" and does not decide the book's state; for a book "
                "that has its file it is left out of \"downloads\" and "
                "\"note\" says that it is still listed. books.stop takes it "
                "out, for any book; books.grab and books.retry take it out "
                "when they fetch another release (they do nothing for a "
                "book that has its file).",
                "A download whose \"note\" says the room could not read its "
                "client shows the last state the room saw; books.health "
                "looks at the clients again."),
       keys=("id",)),
    Op("books.wait", _wait, '\'{"id": 12}\'',
       "One check of a book's fetch: it comes back when the book is there "
       "or needs a decision, when nothing has moved for too long, or when "
       "this check's time is over, and says in \"check\" what to do next.",
       details=(tally.TEN,
                "check.verdict: done (run the hint's command), fine (run "
                "the same wait once more), stalled or trouble (take the "
                "step check.what_now and the hint name), exhausted (stop: "
                "five tries or five failed downloads, counted apart, the same "
                "trouble three times, or twelve hours; check.what_now says to report).",
                "The book is judged by the download that is on its way: an "
                "earlier one that failed and is still in the room's list "
                "does not make it stuck.",
                "minutes: 1 to 9, only when a check of another length is "
                "wanted; no shell loop and no sleep is needed."),
       keys=("id", "minutes")),
    Op("books.queue", _queue_errand, "",
       "Every download the room has on its way (finished ones are left "
       "out), with state, format and problem.",
       details=("For the first torrents of the list the torrent client itself "
                "is asked, as in books.status: getting_info, paused, or a "
                "note that it finds no peers.",
                "\"unread\" names the download clients the room could not "
                "read just now; their downloads show the last state it saw.",
                "A failed download stays in this list (as stuck) until "
                "books.stop of its book takes it out (books.grab and "
                "books.retry do too when they fetch another release; for a "
                "book that has its file only books.stop does).")),
    Op("books.releases", fetch.releases, '\'{"id": 12}\'',
       "What the indexers offer for a book right now (a live search; it can "
       "take a minute or two): approved releases whose name is plainly this "
       "book first, those the Read room can show before the others.",
       details=("Listed for a book without a file, and for one whose file "
                "the Read room cannot show.",
                "via: usenet or torrent lists the rows of that way only.",
                "Each row has a handle in \"release\" for books.grab, the "
                "format its title names (none when it names none), the size, "
                "where it is from, Usenet or torrent, \"ok\": false with "
                "\"why_not\" for those the room would not take, and "
                "\"shows_in_read\": false for a format the Read room cannot "
                "show (it shows epub and pdf).",
                "other_words: how many words of the release's name are "
                "neither words of the book's title nor of its author's name "
                "(formats, years, edition words and small words are not "
                "counted; a number, a volume, another language are). A row "
                "without the key has none. Two things are left out of the "
                "count: the group at the very end of a name (\"-GRP\"), "
                "and a series name with the book's number that stands "
                "right in front of the title and is set off from it by a "
                "dash, a colon or a bracket (\"Series 01 - Title\", "
                "\"[Series 01] Title\"): such a row is the numbered volume "
                "of that title. A series named anywhere else in the name "
                "is counted.",
                "not_plain: why the butler would not take this row by "
                "itself: its name lacks the book's title or the author's "
                "surname, has a word that marks another kind of thing (a "
                "summary, a study, a collection, a retelling, a comic, an "
                "audio book in several languages), a number that is no year, "
                "a word for another language, another word standing with the "
                "title itself, more than two other words, any other word "
                "when the title is only a number or a word of one or two "
                "letters, or more than 300 characters; on a "
                "row with \"wide\" also that its name does not say epub "
                "or pdf, or that it is marked as another language (such a "
                "row is not ok). The room approves any release "
                "that names the title and the author, so such a row is "
                "often another work (a parody, a summary, another volume, a "
                "collection); it can also be the book under a name with a "
                "subtitle or a series the room's title lacks, which word "
                "counting cannot tell apart. Read its title, then "
                "books.grab takes it.",
                "seeders, on torrent rows: the room's own count when it "
                "gives one, else what the indexers room lists for a release "
                "of the same name. A torrent row without \"seeders\" could "
                "not be matched there: nothing is known about it, which is "
                "not the same as 0.",
                "\"wide\": true marks a row of the butler's second search "
                "(see books.add); the room has not judged it, and its "
                "\"ok\" is the butler's own word that the name is plainly "
                "this book. \"shown\" says how many rows are listed when "
                "that is fewer than \"found\".",
                "disk_free is the room left on the disk when the room says "
                "it."),
       keys=("id", "via")),
    Op("books.grab", fetch.grab, '\'{"release": "r-k3v9x2ab", "id": 12}\'',
       "Download exactly this release (a handle from books.releases, valid "
       "for half an hour).",
       details=("id: the book's id may be given too; the release must then "
                "be one listed for that book.",
                "Refused for a book that has a file the Read room can show; "
                "for a book whose only file it cannot show, only an epub or "
                "pdf release is taken (put beside that file, which stays). "
                "Refused while a download of the book is on its way "
                "(books.retry with \"force\": true takes that one out and "
                "grabs the next), for a release the disk cannot hold, and "
                "in the room's own words for a release it has had before.",
                "A failed download of the book that is still in the room's "
                "list is taken out first; \"did\" names it. When the room "
                "then refuses the release, the refusal says what was taken "
                "out before.",
                "A grab counts against the fetch's budget of five tries and "
                "is refused (\"spent\") once they are used up, also after a "
                "books.stop; follow it with books.wait."),
       keys=("release", "id")),
    Op("books.retry", fetch.retry, '\'{"id": 12}\'',
       "Help a book without its file along: a failed download is taken "
       "out and its release blocklisted, then a live search, and the next "
       "release is grabbed by the same rule as books.add.",
       details=("Does nothing for a book that is in the library or has a "
                "download on its way (or one the room cannot import: "
                "books.import deals with that). \"did\" says what was "
                "taken out and grabbed; \"note\" why nothing was.",
                "Every retry is one of the fetch's five tries; when they are "
                "used up it is refused (\"spent\") and nothing is asked of "
                "the room. A books.stop in between does not give new ones.",
                "force: true also takes out a download that is not marked "
                "failed and blocklists its release (use it when a check of "
                "books.wait says stalled, or when the release on its way is "
                "another work than the book). books.unblock takes a release "
                "off the blocklist again.",
                "skip: a list of handles from books.releases of this book "
                "(\"skip\": [\"r-k3v9x2ab\"]): those releases are not picked "
                "in this call, and nothing is blocklisted for it. A handle "
                "that was listed for another book is refused.",
                "A download that never reached the download client is taken "
                "out without blocklisting: its release is not to blame.",
                "via: usenet, torrent or any. The pick takes a release of "
                "that way only, from now on (any: of both again). Left out, "
                "it keeps to the way the book was wanted by; a book wanted "
                "with \"search\": false must be told one here.",
                "Nothing is changed while the room cannot read the download "
                "client that holds the book's download; the answer's "
                "\"check\" then says whether to try once more or to stop."),
       keys=("id", "force", "skip", "via")),
    Op("books.stop", fetch.stop, '\'{"id": 12}\'',
       "End the downloads of a book: they are taken out of the room's list "
       "and out of the download client with their data, a failed one that "
       "is still in the list too. Nothing is blocklisted unless \"block\" "
       "says so.",
       details=("block: true also puts each release this call takes out on "
                "the room's blocklist (the way books.retry does it), so "
                "that neither the room nor the butler's pick takes it "
                "again: for a release that is another work than the book. "
                "\"did\" says for each whether it was blocklisted (or that "
                "only the newest release of that name could be); "
                "books.unblock takes one off again. When the room fails in "
                "the middle, the refusal says what was already taken out "
                "and blocklisted.",
                "There is no unwant: the room does not search for the book "
                "by itself anyway, so after a stop nothing more happens "
                "until books.retry or books.grab. No file of the library is "
                "touched. What the fetch has spent of its five tries stays "
                "spent.",
                "Nothing is stopped while the room cannot read the download "
                "client that holds the download (it would go on there "
                "unseen); the answer's \"check\" then says whether to try "
                "once more or to stop."),
       keys=("id", "block")),
]
