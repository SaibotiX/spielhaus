# rooms/butler/app/rooms/booksroom.py — what the books errands
# (rooms/books.py, rooms/bookscare.py) ask the books room (Bindery) and
# tell it: its download list with what it says about the download clients
# it could not read, a book's status, the live search and the grab (the
# pick itself is rooms/bookspick.py), a download taken out, a release put
# on the room's blocklist; and the book's fetch in the butler's tally
# (core/tally.py), with this room's own sentences for a check.
#
# Bindery keeps its download list in its own database and only asks the
# download clients for the percent. When a client does not answer, the
# list says so ("partial", "staleClients") and that client's downloads
# keep the last state the room saw. Taking such a download out of the list
# then would leave it running in the client where nobody sees it, and a
# new grab would fetch the book a second time; so while a book's download
# sits in a client the room cannot read, nothing of that book is taken out
# or grabbed (held() is the answer for that, counted by the tally so it is
# never asked for without end).
#
# The room passes on a client's percent and nothing else. A torrent nobody
# has (the client waits for its description, or finds no peer) then reads
# "downloading, 0 percent" for as long as it is listed. So the status asks
# the torrent client itself about a book's torrents that the room calls
# queued or downloading (client_word), as the three stores' status does:
# "getting_info" is then a state of its own, with the tally's patience of
# four minutes, and a torrent without peers says so. A Usenet download is
# asked about in the Usenet client in the same way (rooms/clientword.py).
#
# What the butler remembers about a book between two calls (the last
# search, the way it was wanted by) is rooms/bookskept.py; the butler's
# own search-and-pick is rooms/bookstake.py.

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import arr, booksbeside, bookswide, downloads, leftovers, torrents
from rooms import bookskept as kept
from rooms import booksparts as parts
from rooms import bookswords as say

ROOM = kept.ROOM
STORE = arr.Store(ROOM, "/api/v1", "BOOKS_API_KEY", None)
MAX_ID = 10 ** 9
KIND = "book"                           # what this room fetches (core/ways.py)
key, by_hand, ended = kept.key, kept.by_hand, kept.ended

SAYS = {    # this room's sentences for a check (core/tally.py), per verdict:state
    "done": "The file is in the library. With a \"hint\" in this answer, run "
            "its command so the Read room shows the book, and only then tell "
            "the user it is there. With a \"note\" instead, the file is of a "
            "kind the Read room cannot show: do what the note says.",
    "trouble:wanted": "Nothing is on its way, and the room does not search for "
                      "this book by itself. `butler books.retry` searches now "
                      "and grabs a release the Read room can show; when its "
                      "\"note\" says nothing usable is offered, `butler "
                      "books.releases` lists everything. Then run `%(again)s`.",
    "trouble:stuck": "A download of the book failed or cannot be imported; "
                     "\"hint\" says which. Take that step (`butler "
                     "books.retry` for a failed one, `butler books.import` "
                     "for one the room cannot import), then run `%(again)s`.",
    "stalled:grabbed": "A release was handed to the room, but it lists no "
                       "download of it. `butler books.queue` shows what it "
                       "has; `butler books.retry` searches and grabs once "
                       "more.",
    "stalled:getting_info": "The torrent client has not been given this "
                            "torrent's description by anyone: nobody it can "
                            "reach has it, whatever number of seeders the "
                            "indexer listed. `butler books.retry` with "
                            "\"force\": true takes it out, blocklists its "
                            "release and grabs another; `butler "
                            "books.releases` shows what else is offered"
                            + say.ANY_ROW,
    "stalled:queued": "The download client has it and has not started. "
                      "`butler usenet.queue` and `butler torrents.list` show "
                      "what the client is busy with: while it works on other "
                      "downloads, run `%(again)s`; when it stands still, "
                      "`butler books.health` says whether the room can read "
                      "its download clients.",
    "stalled:downloading": "The download does not move. `butler books.health` "
                           "says whether the room can read its download "
                           "clients. When it can, `butler books.retry` with "
                           "\"force\": true takes this download out, "
                           "blocklists its release and grabs another.",
    "stalled:importing": "It is downloaded, but the room has not put it into "
                         "the library. `butler books.import` has the room "
                         "import it as this book; when that does not help, "
                         "`butler books.retry` with \"force\": true takes it "
                         "out, blocklists its release and grabs another.",
}
HELD_SAYS = {
    "fine": "Nothing was changed: the room cannot read its download client "
            "right now. Run `%(again)s` once more in a minute; at the third "
            "such answer the butler says to stop.",
    "exhausted": "Stop: %(why)s. Nothing was changed for this book. Tell the "
                 "user that the books room cannot read its download client "
                 "(`butler books.health` names it); the room's own page shows "
                 "the client's state.",
}
CLIENT_DOWN = ("The books room could not hand the release to its download "
               "client (the client refused it or does not answer), so nothing "
               "is on its way. That says nothing against the release: do not "
               "pick another one. `butler books.health`, `butler usenet.queue` "
               "and `butler torrents.list` show whether the clients answer.")


def again(ident):
    """The command that looks at a book's fetch once more."""
    return "butler books.wait '{\"id\": %d}'" % ident


def get(app, ident):
    """One book as the room gives it; a refusal when it has none, and for
    an answer whose "id" is no number (what is remembered about a book is
    kept by it)."""
    book = STORE.one(app, "/book/%d" % ident, "book")
    if type(book.get("id")) is not int:
        raise clientmod.refusal("bad_answer", ROOM)
    return book


# -- reading ------------------------------------------------------------------------

def queue(app):
    """(the room's download rows that are not finished, the download
    clients it could not read just now as booksparts.unread gives them).
    The room keeps an imported row for a week: that is history."""
    value = STORE.get(app, "/queue")
    rows = [row for row in parts.items(value) if not parts.finished(row)]
    for row in rows:
        # what torrents.cancel or usenet.cancel ended in the client itself:
        # the room is not told and lists it as on its way for a while more
        # (rooms/downloads.py: gone). It is "lost", as in the stores.
        ident = row.get("torrentId") or row.get("sabnzbdNzoId")
        if isinstance(ident, str) and downloads.gone(app, STORE, {"downloadId": ident}):
            row["status"] = parts.LOST
    return rows, parts.unread(value)


def of(rows, ident):
    return [row for row in rows if row.get("bookId") == ident]


def lists(app, job):
    """True when the room's download list holds the Usenet job `job` (its
    id in the client): rooms/usenetjobs.py asks before it forgets one."""
    return any(row.get("sabnzbdNzoId") == job for row in queue(app)[0])


def blocked(app, ident=None):
    """The room's blocklist rows, the newest first; one book's with
    `ident`."""
    rows = [row for row in parts.items(STORE.get(app, "/blocklist"))
            if ident is None or row.get("bookId") == ident]
    rows.sort(key=lambda row: str(row.get("createdAt") or ""), reverse=True)
    return rows


def history(app, ident):
    """A book's history rows as the room gives them."""
    return parts.items(STORE.get(app, "/history", {"bookId": ident, "limit": 100}))


def status(app, book):
    """Where one book stands (see rooms/arr.py for the state words). The
    room keeps a failed download in its list until somebody takes it out,
    so the book is judged by the downloads that are on their way when
    there are any (a failed one beside them is shown as "failed"), and a
    book that has its file shows no failed one at all."""
    ident = book.get("id")
    have = parts.shelf(book)
    view = {"id": ident, "title": parts.said(book.get("title"), 160),
            "by": parts.said(shape.field(book, "author", "authorName"), 120),
            "file": have["name"], "only_via": kept.only(app, ident)}
    rows, unread = queue(app)
    rows = of(rows, ident)
    going = [row for row in rows if parts.active(row)]
    listed = going if have["has"] else rows
    shown = [parts.download_view(row, unread=unread, beside=bool(going))
             for row in listed]
    for row, one in list(zip(listed, shown))[:arr.LOOKUPS]:
        client_word(app, row, one, unread)
    if shown:
        view["downloads"] = shown
    refused = blocked(app, ident)
    if refused:
        view["blocked"] = {key: value for key, value in {
            "count": len(refused),
            "reason": parts.blocked_why(refused[0])}.items()
            if value is not None}
    events, fresh = parts.history_view(app, history(app, ident), ident)
    if events:
        view["history"] = events
    if have["has"]:
        view["state"] = "have"
        booksbeside.have_view(app, book, view, have, bool(going), len(going) < len(rows))
    else:
        state = parts.standing(rows)
        moving = [one["state"] for row, one in zip(listed, shown) if parts.active(row)]
        if state in ("queued", "downloading") and moving:
            state = arr.overall(moving) or state    # with the torrent client's own word
        # a grab the butler took out again itself is not on its way, nor
        # is one that was ended in its download client
        lost = any(parts.download_state(row) == parts.LOST for row in rows)
        view["state"] = state or ("grabbed" if fresh and not lost
                                  and not ended(app, ident) else "wanted")
        if state == "stuck":
            view["hint"] = (parts.STUCK_BLOCKED if any(parts.blocked(row) for row in rows)
                            else parts.STUCK)
        elif view["state"] == "wanted" and lost:
            view["hint"] = say.LOST
        elif view["state"] == "wanted":
            view["hint"] = kept.wanted_hint(app, ident)
        elif view["state"] == "paused":     # by the disk guard, or by hand (which errand ends it)
            view["hint"] = downloads.paused_hint(STORE, app, [
                {"status": "paused", "downloadId": row.get("torrentId")
                 or row.get("sabnzbdNzoId")} for row, one in zip(listed, shown)
                if one.get("state") == "paused"], view)
        elif any(parts.blind(row, unread) for row in rows):
            view["hint"] = parts.UNREAD_HINT
    if type(ident) is int:              # no hint names a try the tally would refuse
        if view.get("hint"):
            view["hint"] = kept.hinted(app, ident, view["hint"])
        arr.over_hint(app, ROOM, key(ident), view, KIND)
    return {key: value for key, value in view.items() if value is not None}


def client_word(app, row, view, unread):
    """Put the download client's own word into the view of a book's
    download that the room calls queued or downloading (see the top): a
    torrent without its description is "getting_info", a stopped one
    "paused", one that waits its turn "queued", and one without peers says
    so in a note; a Usenet job says what rooms/clientword.py finds. Nothing
    changes when the room could not read the client itself, or the client
    does not hold the download or cannot be asked."""
    job = row.get("sabnzbdNzoId")
    if (view.get("state") in ("queued", "downloading") and isinstance(job, str)
            and not parts.blind(row, unread)):
        own = downloads.usenet_state(
            app, {"protocol": "usenet", "downloadId": job}, wide=True)
        if view["state"] == "queued" or own.get("state") != "downloading":  # else: the room's own percent
            view.update(own)
        for name in [name for name, value in view.items() if value is None]:
            del view[name]
        return
    ident = row.get("torrentId")
    if (view.get("state") not in ("queued", "downloading")
            or not isinstance(ident, str) or parts.blind(row, unread)):
        return
    try:
        seen = torrents.lookup(app, ident)
    except Refused:
        return
    word = downloads.FROM_TORRENT.get((seen or {}).get("state"), "downloading")
    if not seen or word in ("stuck", "importing"):
        return                          # a failed or a finished one is the room's to tell
    if word != "downloading":
        view["state"] = word
        view.pop("percent", None)
        view.pop("time_left", None)
    elif seen.get("state") == "stalled":
        view["note"] = "The torrent finds no peers right now."
    if word == "getting_info":
        view["note"] = ("The torrent client has no description of this "
                        "torrent yet and waits for someone who has it.")
        if seen.get("held") is not None:    # the tally's patience counts from there
            view[downloads.HELD] = seen["held"]


# -- the fetch in the tally ---------------------------------------------------------

def begin(app, ident, view):
    """A book was wanted (again): its fetch starts new, with a full budget.
    `view` (its status right now) tells which failed tries are old
    history, in this room's own words for a failure."""
    app.tally.begin(ROOM, key(ident), again(ident), KIND, view, parts.failures)


def follow(ctx, ident, minutes=None):
    """One check of a book's fetch: the schedule, the patience per state
    and the budget are the tally's, the sentences this room's."""
    return tally.wait(ctx, key(ident), lambda: status(ctx.app, get(ctx.app, ident)),
                      again(ident), minutes=minutes, kind=KIND,
                      says=kept.says(ctx.app, ident, SAYS), failed=parts.failures)


def held(ctx, ident, rows, unread, book):
    """None when no download in `rows` (a book's) sits in a client the room
    could not read just now. Else the errand's whole answer: the book's
    status, "did" saying that nothing was changed and why, and a "check"
    block that counts how often this was the answer (three times, or two
    and a half minutes, then it says to stop)."""
    app = ctx.app
    names = sorted({name for name in (parts.blind(row, unread) for row in rows)
                    if name})
    if not names:
        app.tally.close(ROOM, key(ident) + ":client")
        return None
    view = status(app, book)
    view["did"] = [
        "nothing: the room cannot read the download client (%s) right now. A "
        "download of this book is in it: taken out of the room's list now it "
        "would go on there unseen, and a new grab would fetch the book twice"
        % ", ".join(names)]
    view["check"] = tally.repeat(
        ctx, key(ident) + ":client", "unread",
        "butler %s '{\"id\": %d}'" % (ctx.op.name, ident), most=3, kind=KIND,
        says=HELD_SAYS)
    return view


# -- changing -----------------------------------------------------------------------

def search(app, ident, book=None):
    """The interactive search's rows that can be grabbed, in the room's
    order. With `book`, and when its title carries a subtitle, what a
    second search under its short title finds beyond them comes behind
    them, marked "wide" (rooms/bookswide.py)."""
    value = clientmod.as_dict(STORE.post(app, "/book/%d/search" % ident,
                                         timeout=arr.RELEASE_TIMEOUT))
    rows = [row for row in clientmod.as_list(value.get("results"))
            if isinstance(row.get("guid"), str) and row["guid"]]
    if not book:
        return rows
    wide, missed = bookswide.rows(app, STORE, book, rows)
    # nothing found while the second search went unanswered is not "nothing on offer"
    kept.unsure(app, ident, missed and not rows and not wide)
    return rows + wide


def send(app, payload, had=(), force=False):
    """Hand a release to the room for its download client. False when the
    room answers 409, which it does for a release it has had before, and
    409 is in `had`; a download client that did not take it is one plain
    refusal. With `force` (the caller knows the book has no file now) a
    release the room imported once is taken again where the room's own
    answer says it may be: that file was deleted, and fetching it again
    is what was asked."""
    body = {name: payload.get(name) for name in (
        "guid", "title", "nzbUrl", "size", "indexerId", "protocol", "bookId")}
    body["mediaType"], client = "ebook", STORE.client(app)
    for again in (False, True):
        answer = client.request("POST", STORE.api + "/queue/grab", data=dict(
            body, force=True) if again else body, timeout=120.0, also=(409, 502))
        if again or not force or answer.status != 409 or clientmod.as_dict(
                client.value(answer)).get("forceAvailable") is not True:
            break
    if answer.status == 502:
        raise Refused("client_down", CLIENT_DOWN, 502)
    if answer.status == 409 and 409 not in had:
        words = clientmod.detail(answer).split(";")[0].strip()
        raise Refused("had_before", say.HAD % (words or "it has had it before"), 409)
    if answer.status in clientmod.OK:               # something is on its way again
        for forget in (by_hand, ended, kept.nothing):
            forget(app, payload.get("bookId"), False)
        kept.other(app, payload.get("bookId"), None)
    return answer.status in clientmod.OK


def drop(app, row):
    """Take one download out of the room's list and out of the client with
    its data; nothing is blocklisted, the book stays wanted. The room ends
    a Usenet job in the client's queue only: one that has failed lies in
    the client's history and stays there with what it left on the disk.
    So what the client still holds of the download is ended there too
    (rooms/leftovers.py); the lines for "did" about that. Not when another
    row of the room's list is the very same download (two books in one
    torrent): the room leaves the client alone then, on purpose, and so
    does the butler; nor when the list cannot be read to see that (the
    other book's download would go with this one)."""
    ident = row.get("sabnzbdNzoId") or row.get("torrentId")
    STORE.delete(app, "/queue/%d" % row["id"],
                 {"removeFromClient": "true", "deleteFiles": "true"}, also=(404,))
    ended(app, row.get("bookId"), True)
    try:
        others = [one for one in parts.items(STORE.get(app, "/queue"))
                  if one.get("id") != row.get("id")]
    except Refused:
        return []
    if ident and any(ident in (one.get("sabnzbdNzoId"), one.get("torrentId"))
                     for one in others):
        return [say.SHARED]
    return leftovers.swept(app, {"downloadId": ident})


def end(app, row, events=None, words=("stopped", "took out the failed download"),
        tell=True):
    """Take one download out: one that is on its way is stopped, a failed
    one only leaves the room's list (`words` for the two). With `events`
    (the book's history) its release is put on the room's blocklist first.
    The lines for "did": they claim a blocklisting only of the very post
    this download was, say so when the room's history could only tell the
    release by its name, and (with `tell`) when nothing was blocklisted.
    A refusal of the room after the blocklisting carries that in `done`
    (told() passes it on)."""
    title = parts.said(row.get("title"), 120) or "a download"
    listed = block(app, events, row) if events is not None else None
    try:
        swept = drop(app, row)
    except Refused as refused:
        if listed:
            refused.done = ["blocklisted a release, but its download could "
                            "then not be taken out: %s" % title]
        raise
    lines = ["%s%s: %s" % (
        words[0] if parts.active(row) else say.TOOK_LOST
        if parts.download_state(row) == parts.LOST else words[1],
        "" if not listed else " and blocklisted its release" if listed is True
        else " and blocklisted the newest release of that name (the room's "
             "history does not say which post this download was)", title)]
    if tell and events is not None and not listed:
        lines.append("not blocklisted: the room found no event of this "
                     "release in its history to block it by")
    return lines + swept


def told(refused, did):
    """The refusal of an errand that the room failed in the middle of:
    the same refusal, and what was done before it (`did`, and what the
    failing step itself had done), so that nobody takes it for "nothing
    happened"."""
    done = list(did) + list(getattr(refused, "done", ()))
    if not done:
        return refused
    return Refused(refused.error, "%s That was in the middle of the errand. "
                   "Done before it, and not undone: %s. The rest was not done."
                   % (refused.sentence, "; ".join(done)), refused.status)


def block(app, events, row):
    """Put a download's release on the room's blocklist through an event
    the book's history (`events`) keeps of it: the room blocks by the
    post's own id, which only its history holds. True when the event of
    this very post was blocklisted (its facts name the same id as the
    download row); "name" when the history tells no post by its id and
    the newest event of a release with this name was blocklisted instead;
    False when there is no such event or the room did not take it. Two
    posts with one name are two releases to the room, so only True may be
    told as "its release"."""
    title, ident, post = row.get("title"), row.get("bookId"), row.get("guid")
    mine = [event for event in sorted(events, key=lambda event: str(parts.first(
        event, "createdAt", "date")), reverse=True)
        if event.get("bookId") == ident and type(event.get("id")) is int
        and str(event.get("eventType") or "").lower()
        in ("grabbed", "downloadfailed", "importfailed")]
    # the post's own id tells it, however the event writes its name; the
    # name is what is left when the history names no post
    exact = [event for event in mine
             if isinstance(post, str) and post and parts.event_post(event) == post]
    named = [event for event in mine if title and event.get("sourceTitle") == title]
    for how, found in ((True, exact), ("name", named)):
        if found:
            answer = STORE.client(app).request(
                "POST", STORE.api + "/history/%d/blocklist" % found[0]["id"],
                also=(404, 422))
            return how if answer.status in clientmod.OK else False
    return False
