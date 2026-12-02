# rooms/butler/app/rooms/manga.py — the manga room (Suwayomi, spoken to in
# GraphQL): its sources, a search in one source, adding a series to the
# library, its chapters, downloading chapters and following the downloads
# until they are in the library. The room sleeps most of the time; when it
# does, every errand says so in one sentence and names the command that
# wakes it. The butler signs in as the house's one user and keeps the token
# it gets; a password the room refused once is never sent again
# (core/creds.py). The room's token runs out after a while, and the room
# then says so inside a normal answer ("Unauthorized" among its errors,
# HTTP 200), not with a status: gql() sees that, signs in once more and
# asks again, so no errand meets a token that has run out.
#
# The queries are named constants at the top, written for the room's
# pinned version (v2.3). A query the room does not know is refused by the
# room as a whole, which reaches Claude as one sentence. The schema marks
# fetchChapters as deprecated; the pinned version answers it.
#
# The room tries a chapter three times and then leaves it in its queue as
# an error for good, so its queue never empties by itself. Every fetch is
# therefore in the butler's tally (core/tally.py), one per manga: `fetch`
# begins it (and counts a try when it queues failed chapters again),
# `wait` checks it on the tally's schedule and ends in a verdict, the care
# errands end it. Where a fetch stands is judged in rooms/mangaparts.py.
# Deleting chapters, taking a manga off the list and cancelling downloads
# are in rooms/mangacare.py. No errand installs an extension or changes a
# setting, although the room's login could (the user installs sources in
# the room's own page).

import json

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused

from rooms import clientparts, files
from rooms import mangaparts as parts
from rooms import mangawords as words
from rooms.mangawords import NO_SUCH, NOT_STARTED, NOT_THERE, REFUSES

ROOM = 'manga'
DOES = 'manga chapters from the web (the room is woken on demand)'
SECRETS = ('MANGA_USER', 'MANGA_PASSWORD')
PING = '/'
KIND = parts.KIND

LOGIN = ("mutation ($u: String!, $p: String!) { login(input: {username: $u, "
         "password: $p}) { accessToken } }")
SOURCES = "{ sources { nodes { id name lang } } }"
FIND = ("mutation ($s: LongString!, $q: String!) { fetchSourceManga(input: "
        "{source: $s, type: SEARCH, query: $q, page: 1}) { mangas { id title "
        "inLibrary } } }")
WANT = ("mutation ($id: Int!) { updateManga(input: {id: $id, patch: "
        "{inLibrary: true}}) { manga { id title inLibrary } } }")
CHAPTERS = ("mutation ($id: Int!) { fetchChapters(input: {mangaId: $id}) { "
            "chapters { id name chapterNumber isDownloaded } } }")
ENQUEUE = ("mutation ($ids: [Int!]!) { enqueueChapterDownloads(input: "
           "{ids: $ids}) { downloadStatus { state } } }")
START = "mutation { startDownloader(input: {}) { downloadStatus { state } } }"
QUEUE = ("{ downloadStatus { state queue { progress state tries chapter { "
         "id name } manga { id title } } } }")
LIBRARY = ("{ mangas(condition: {inLibrary: true}) { nodes { id title "
           "downloadCount chapters { totalCount } } } }")
KNOWN = ("query ($id: Int!) { mangas(condition: {id: $id}) { nodes { id "
         "title inLibrary chapters { nodes { id name chapterNumber "
         "isDownloaded } } } } }")

API = "/api/graphql"
MAX_ID = 2 ** 31 - 1
FOUND = 20
CHAPTERS_SHOWN = 200
QUEUE_SHOWN = 50
LIBRARY_SHOWN = 80
FETCH_MAX = 500
GIVES_UP = 3                            # the room's tries per chapter

class MangaLogin(clientmod.Login):
    """The room's ui_login: a token for `Authorization: Bearer`."""

    secrets = ("MANGA_USER", "MANGA_PASSWORD")

    def sign_in(self, client, user, password):
        body = json.dumps({"query": LOGIN,
                           "variables": {"u": user, "p": password}})
        answer = client.raw("POST", API,
                            headers={"Content-Type": "application/json"},
                            body=body.encode("utf-8"))
        if answer.status == 401:
            raise clientmod.WrongLogin()
        if answer.status not in clientmod.OK:
            raise Refused("room_refused", "The manga room answered HTTP %d to "
                          "the butler's login." % answer.status, 502)
        found = clientmod.as_dict(client.value(answer))
        if found.get("errors"):
            raise clientmod.WrongLogin()
        token = shape.field(found, "data", "login", "accessToken")
        if not isinstance(token, str) or not token:
            raise clientmod.refusal("bad_answer", ROOM)
        return token

    def put(self, headers, token):
        headers["Authorization"] = "Bearer " + token


def _client(app):
    # the client whose refusals carry no site's name and no number address
    # either (rooms/clientparts.py): this room passes on what its sources say
    return app.client(ROOM, lambda: clientparts.Client(app, ROOM, MangaLogin()))


def gql(app, query, variables=None):
    """One GraphQL call; its `data`. An `errors` answer is a refusal with
    the room's own first words, without the field it was fetching and
    without its stack trace. When the room says "unauthorized" (its token
    ran out), the butler signs in once more and asks again. The refusal's
    `fetching` says whether the room failed while it fetched what was asked
    (then the words may be its source's) or did not take the question at
    all (a document it does not know: its own word, nothing of a source)."""
    client = _client(app)
    for attempt in (1, 2):
        found = clientmod.as_dict(client.post(
            API, {"query": query, "variables": variables or {}}, timeout=120.0))
        errors = found.get("errors")
        said = parts.first(errors) if errors else ""
        if "unauthorized" not in said.lower():
            break
        if attempt == 2 or not client.auth.renew(client):
            raise Refused("refused_key", REFUSES, 502)
    if errors:
        if "NoSuchElementException" in said or "Collection is empty" in said:
            raise Refused("unknown", NO_SUCH, 404)
        fetching = parts.fetching(said)
        # a source's address stays inside, with or without "https://" in
        # front: a site's name, a number address, the house's own side of a
        # connection (plain names too)
        said = clientparts.plain(parts.own_words(said), 160)
        refused = Refused("room_refused", "The manga room refused that"
                          + (": " + said if said else "."), 502)
        refused.fetching = fetching
        raise refused
    data = found.get("data")
    if not isinstance(data, dict):
        raise clientmod.refusal("bad_answer", ROOM)
    return data


def _compact(item):
    return {key: value for key, value in item.items() if value is not None}


def _number(value):
    """A chapter's number, or None for what is none: no number at all, not
    a number (NaN), one without end, or one no chapter has (a whole number
    of hundreds of digits cannot even be read as a float)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or abs(value) >= 1e12:
        return None
    return int(value) if float(value).is_integer() else round(float(value), 2)


def _manga_id(ctx):
    return ctx.args.whole("id", 1, MAX_ID)


def asked(ctx, word):
    """The "chapters" argument: None for `word` (the errand's own "all of
    them", also when left out), else the chapter numbers named, sorted."""
    wanted = ctx.args.raw("chapters", word)
    if isinstance(wanted, str) and wanted == word:
        return None
    if (not isinstance(wanted, list) or not 1 <= len(wanted) <= FETCH_MAX
            or any(type(item) is not int or not 1 <= item <= MAX_ID
                   for item in wanted)):
        raise Refused("bad_args", "“chapters” of %s must be \"%s\" or a list "
                      "of 1 to %d chapter numbers from manga.chapters; see "
                      "`butler help %s`." % (ctx.op.name, word, FETCH_MAX,
                                             ctx.op.name))
    return sorted(set(wanted))


def _chapter(item):
    return _compact({"chapter": shape.whole(item.get("id")),
                     "name": shape.clean(item.get("name"), 160),
                     "number": _number(item.get("chapterNumber")),
                     "downloaded": bool(item.get("isDownloaded"))})


def _by_number(rows):
    return sorted(rows, key=lambda row: (row.get("number") is None,
                                         row.get("number") or 0))


def _chapters_of(app, ident):
    data = gql(app, CHAPTERS, {"id": ident})
    return clientmod.as_list(shape.field(data, "fetchChapters", "chapters"))


def known(app, ident):
    """A manga as the room's own database has it (its source is not
    asked): {"id", "title", "in_library", "chapters": rows as manga.chapters
    gives them, by number}."""
    nodes = shape.field(gql(app, KNOWN, {"id": ident}), "mangas", "nodes")
    if not isinstance(nodes, list):
        raise clientmod.refusal("bad_answer", ROOM)
    found = [node for node in clientmod.as_list(nodes) if node.get("id") == ident]
    if not found:
        raise Refused("unknown", NO_SUCH, 404)
    chapters = shape.field(found[0], "chapters", "nodes")
    if not isinstance(chapters, list):
        raise clientmod.refusal("bad_answer", ROOM)
    rows = [_chapter(item) for item in clientmod.as_list(chapters)]
    return {"id": ident,
            "title": shape.clean(found[0].get("title"), 160) or "a manga",
            "in_library": bool(found[0].get("inLibrary")),
            "chapters": _by_number(row for row in rows if "chapter" in row)}


def queue(app):
    """(the downloader's word: started or stopped; the queue's rows in its
    order). A row: id (the manga's), title, chapter (the number manga.fetch
    takes), name, state, percent, tries. A chapter the room has given up
    on says "failed" where the room says error."""
    said = clientmod.as_dict(gql(app, QUEUE).get("downloadStatus"))
    rows = []
    for item in clientmod.as_list(said.get("queue")):
        progress = _number(item.get("progress"))
        state = (shape.clean(item.get("state"), 40) or "").lower() or None
        tries = shape.whole(item.get("tries"))
        if state == "error":
            state = "queued" if tries is not None and tries < GIVES_UP else "failed"
        rows.append(_compact({
            "id": shape.whole(shape.field(item, "manga", "id")),
            "title": shape.clean(shape.field(item, "manga", "title"), 160),
            "chapter": shape.whole(shape.field(item, "chapter", "id")),
            "name": shape.clean(shape.field(item, "chapter", "name"), 160),
            "state": state,
            "percent": None if progress is None else max(0, min(100, int(
                round(progress * 100)))),
            "tries": tries or None}))
    return (shape.clean(said.get("state"), 40) or "unknown").lower(), rows


def status(app, ident, wanted=None):
    """Where the chapters of one manga stand (rooms/mangaparts.py): all of
    them, or the ones named. The queue is read before the chapters, so one
    that finishes between the two looks counts as there."""
    downloader, rows = queue(app)
    return parts.status(known(app, ident), downloader, rows, wanted)


def _sources(ctx):
    data = gql(ctx.app, SOURCES)
    rows = []
    for item in clientmod.as_list(shape.field(data, "sources", "nodes")):
        ident = item.get("id")
        ident = str(ident) if isinstance(ident, int) and not isinstance(ident, bool) else ident
        if not isinstance(ident, str) or not ident.isdigit():
            continue
        rows.append(_compact({"source": ident,
                              "name": shape.clean(item.get("name"), 80),
                              "lang": shape.clean(item.get("lang"), 20)}))
    out = {"sources": rows}
    if not rows:
        out["note"] = ("No extension is installed, so there are no sources. "
                       "The user adds them in the Manga room's own page.")
    return out


def _find(ctx):
    source = ctx.args.text("source", 24).strip()
    if not source.isdigit():
        raise Refused("bad_args", "“source” of manga.find must be a source "
                      "number from manga.sources; see `butler help "
                      "manga.find`.")
    query = ctx.args.text("q", 120)
    data = gql(ctx.app, FIND, {"s": source, "q": query})
    rows = [_compact({"id": shape.whole(item.get("id")),
                      "title": shape.clean(item.get("title"), 160),
                      "in_library": bool(item.get("inLibrary"))})
            for item in clientmod.as_list(shape.field(
                data, "fetchSourceManga", "mangas"))]
    return {"mangas": rows[:FOUND]}


def _want(ctx):
    data = gql(ctx.app, WANT, {"id": _manga_id(ctx)})
    manga = clientmod.as_dict(shape.field(data, "updateManga", "manga"))
    if not manga:
        raise clientmod.refusal("bad_answer", ROOM)
    return _compact({"id": shape.whole(manga.get("id")),
                     "title": shape.clean(manga.get("title"), 160),
                     "in_library": bool(manga.get("inLibrary"))})


def _chapters(ctx):
    """A manga's chapters by number: the first 200, or with "from" the
    ones from that number on, or with "last" the newest ones, so every
    chapter of a long manga can be listed and fetched one by one."""
    start = ctx.args.raw("from")
    last = ctx.args.whole("last", 1, CHAPTERS_SHOWN, required=False)
    if start is not None and (_number(start) is None or last is not None):
        raise Refused("bad_args", words.FROM)
    rows = _by_number(_chapter(item)
                      for item in _chapters_of(ctx.app, _manga_id(ctx)))
    out = {"count": len(rows),
           "downloaded": sum(1 for row in rows if row["downloaded"])}
    if start is not None:
        rows = [row for row in rows if row.get("number") is not None
                and row["number"] >= start]
    elif last is not None:
        rows = rows[-last:]
    out.update(shape.listing("chapters", rows, CHAPTERS_SHOWN))
    if out.get("more"):
        at = out["chapters"][-1].get("number")
        out["note"] = words.MORE_UNNUMBERED if at is None else words.MORE % at
    return out


def _fetch(ctx):
    app = ctx.app
    ident = _manga_id(ctx)
    wanted = asked(ctx, "missing")
    there = {shape.whole(item.get("id")): bool(item.get("isDownloaded"))
             for item in _chapters_of(app, ident)}
    there.pop(None, None)
    if not there:
        return {"queued": 0, "note": "Its source lists no chapter of this "
                                     "manga, so there is nothing to fetch."}
    if wanted is None:
        ids = sorted(one for one, done in there.items() if not done)
    else:
        parts.strangers(wanted, there)
        ids = [one for one in wanted if not there[one]]
    if not ids:
        return {"queued": 0, "note": "Every chapter is downloaded already."
                if wanted is None else
                "Every chapter named is downloaded already. A chapter that "
                "is there is never fetched over itself: `butler "
                "manga.delete` deletes it first."}
    downloader, rows = queue(app)
    mine = {row.get("chapter"): row.get("state") for row in rows
            if row.get("id") == ident}
    retried = [one for one in ids if mine.get(one) == "failed"]
    send = [one for one in ids if one not in mine or mine[one] == "failed"]
    wait = parts.command("wait", ident, wanted)
    if send:
        gql(app, ENQUEUE, {"ids": send})
    start = bool(send) or downloader == "stopped"
    parts.follow(app, ident, wait, bool(retried) or (start and not send))
    out = _compact({
        "queued": len(send), "retried": len(retried) or None,
        "already_queued": (len(ids) - len(send)) or None,
        "already_there": None if wanted is None else (len(wanted) - len(ids)) or None})
    if start:
        try:
            gql(app, START)
        except Refused as refused:
            if refused.error != "room_refused":
                raise
            out["warning"] = NOT_STARTED
    out["note"] = ("Follow them with `%s`: it comes back when they are "
                   "downloaded or need a decision." % wait)
    return out


def _wait(ctx):
    app = ctx.app
    ident = _manga_id(ctx)
    wanted = asked(ctx, "missing")
    minutes = ctx.args.whole("minutes", 1, tally.MINUTES_MAX, required=False)
    dropped = 0
    try:                                # the first look, also for parts.beside
        downloader, rows = queue(app)
        found = known(app, ident)
    except Refused:
        looks, rows = [], []            # the wait itself meets it, with its own care
    else:
        if wanted is not None:
            # a chapter named that is not this manga's is a slip in the
            # call, refused here: inside the wait the tally takes "unknown"
            # for "the manga is gone" and stops following its fetch. The
            # fetch's own next goes on without what the room dropped
            wanted, dropped = parts.rest(
                app, ident, wanted, {row["chapter"] for row in found["chapters"]})
        try:
            looks = [parts.status(found, downloader, rows, wanted)]
        except Refused:
            looks = []
    part = parts.beside(app, ident, looks[0], rows, wanted) if looks else None
    if part is None:                    # a part that is there is no check of the fetch
        part = tally.wait(ctx, parts.key(ident),
                          lambda: looks.pop() if looks else status(app, ident, wanted),
                          parts.command("wait", ident, wanted), minutes=minutes,
                          kind=KIND, says=parts.says(ident),
                          failed=lambda answer: ())
    return parts.told(part, ident, dropped)


def _queue(ctx):
    downloader, rows = queue(ctx.app)
    out = {"state": downloader}
    out.update(shape.listing("downloads", rows, QUEUE_SHOWN))
    failed = sum(1 for row in rows if row.get("state") == "failed")
    if failed:
        out["failed"] = failed
        out["note"] = parts.FAILED_NOTE % failed
    return out


def _library(ctx):
    query = ctx.args.text("q", 120, required=False).strip().lower()
    data = gql(ctx.app, LIBRARY)
    rows = []
    for item in clientmod.as_list(shape.field(data, "mangas", "nodes")):
        title = shape.clean(item.get("title"), 160) or ""
        if query and query not in title.lower():
            continue
        done = shape.whole(item.get("downloadCount"), 0)
        total = shape.whole(shape.field(item, "chapters", "totalCount"), 0)
        rows.append({"id": shape.whole(item.get("id")), "title": title,
                     "chapters": "%d/%d" % (done, total)})
    rows.sort(key=lambda row: row["title"].lower())
    out = shape.listing("mangas", rows, LIBRARY_SHOWN)
    out["count"] = len(rows)
    if any(not row["chapters"].startswith("0/") for row in rows) and \
            files.emptied(ctx.app, "manga", "mangas", missing=True):
        out["note"] = NOT_THERE
    return out


OPS = [
    Op("manga.sources", _sources, "",
       "The sources the Manga room can search (one per installed "
       "extension).",
       details=words.SOURCES_HELP),
    Op("manga.find", _find, '\'{"source": "1234567890", "q": "title"}\'',
       "Search one source for a manga: up to 20 matches.",
       details=words.FIND_HELP,
       keys=("source", "q")),
    Op("manga.want", _want, '\'{"id": 12}\'',
       "Add a manga to the room's library (safe to repeat).",
       details=words.WANT_HELP, keys=("id",)),
    Op("manga.chapters", _chapters, '\'{"id": 12}\'',
       "A manga's chapters, fetched fresh from its source, by number.",
       details=words.CHAPTERS_HELP,
       keys=("id", "from", "last")),
    Op("manga.fetch", _fetch, '\'{"id": 12, "chapters": "missing"}\'',
       "Download chapters of a manga into the library, where the Read room "
       "shows them. The answer names the manga.wait that follows them.",
       details=words.FETCH_HELP,
       keys=("id", "chapters")),
    Op("manga.wait", _wait, '\'{"id": 12}\'',
       "One check of a manga's fetch: it comes back when the chapters are "
       "downloaded or need a decision, when nothing has moved for too long, "
       "or when this check's time is over, and says in \"check\" what to do "
       "next.",
       details=words.WAIT_HELP,
       keys=("id", "chapters", "minutes")),
    Op("manga.queue", _queue, "",
       "The room's download queue: whether the downloader runs, and each "
       "chapter with its state, percent and tries (up to 50).",
       details=words.QUEUE_HELP),
    Op("manga.library", _library, '\'{"q": "word"}\'',
       "The manga in the room's library with downloaded/total chapters.",
       details=words.LIBRARY_HELP,
       keys=("q",)),
]
