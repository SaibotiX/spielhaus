# rooms/butler/app/rooms/movies.py — the movies room (Radarr): find a
# film, want it, follow its download until the file is in the library,
# and help it along when a download fails. The room itself searches the
# indexers, hands a release to the Usenet client first and the torrent
# client second, and imports the finished file into /library/movies, where
# the Watch room finds it.
# A film is added with the house's own settings (the library folder, the
# profile HD-1080p unless another is named, wanted once it is released).
# A release is grabbed here only for a film that has no file yet and no
# download on its way; `stop` ends a download (and, when asked, the
# wanting) and never touches the library. Deleting, replacing, the profiles
# and the rest of what the room's own page can do are the care errands
# (rooms/moviescare.py). Every fetch is in the butler's tally: `add` begins
# one, `wait` checks it, `retry` and `grab` count and are refused when its
# budget is spent (core/tally.py). What several of the errands use (the
# store, a film's name in the tally, its status) is rooms/moviesparts.py;
# its names are passed on here for the care errands and the Watch room.

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused

from rooms import arr, arrbefore, arrcare, arrfile, arrswap
from rooms.moviesparts import (KIND, MAX_ID, ROOM, STORE,
                               _history, _in_library, _is_search, _movie,
                               _queue_rows, again, key, status)

DOES = ("films: find one, want it, follow the download until it is in the "
        "library (the Watch room shows it)")
SECRETS = ("MOVIES_API_KEY",)
PING = "/ping"
FOUND = 8
LISTED = 60


def _want(app, movie, search=True):
    """Make a film of the library wanted again: monitored, and searched
    for when nothing is on its way (not with `search` false: the caller
    picks a release by hand)."""
    ident = movie["id"]
    if not movie.get("monitored"):
        changed = dict(movie)
        changed["monitored"] = True
        STORE.put(app, "/movie/%d" % ident, changed)
        movie = STORE.one(app, "/movie/%d" % ident, "film")
    view = status(app, movie)
    if view["state"] == "wanted" and search:
        arr.command(STORE, app, {"name": "MoviesSearch", "movieIds": [ident]})
        view["state"] = "searching"
        view.pop("hint", None)
    return view if search else arr.unsearched(view, ROOM)


def _find(ctx):
    app = ctx.app
    rows = clientmod.as_list(arr.ask_database(
        STORE, app, "/movie/lookup", {"term": ctx.args.text("q", 120)}))
    found = []
    for row in rows:
        tmdb = shape.whole(row.get("tmdbId"))
        if not tmdb or tmdb < 1:
            continue
        item = {"tmdb": tmdb, "title": shape.clean(row.get("title"), 120),
                "year": shape.whole(row.get("year")) or None,
                "about": shape.clean(row.get("overview"), 160)}
        have = _in_library(app, tmdb)
        if have:
            item["id"] = have.get("id")
            item["in_library"] = ("have" if have.get("hasFile") else "wanted"
                                  if have.get("monitored") else "not_wanted")
        found.append({key: value for key, value in item.items() if value is not None})
        if len(found) >= FOUND:
            break
    return {"movies": found}


def _add(ctx):
    app = ctx.app
    tmdb = ctx.args.whole("tmdb", 1, MAX_ID)
    profile = ctx.args.text("profile", 60, required=False) or None
    search = ctx.args.flag("search", True)
    have = _in_library(app, tmdb)
    if have:
        if not have.get("hasFile"):     # wanting it again is one more try
            app.tally.may(ROOM, key(have["id"]))
        view = _want(app, have, search)
        view["added"] = False
        if view["state"] == "have":
            return view
        app.tally.begin(ROOM, key(have["id"]), again(have["id"]), KIND, view)
        app.tally.own_way(ROOM, key(have["id"]), not search)
        return arr.disk_note(STORE, app, view)
    movie = clientmod.as_dict(arr.ask_database(
        STORE, app, "/movie/lookup/tmdb", {"tmdbId": tmdb}, missing={}))
    if shape.whole(movie.get("tmdbId")) != tmdb:
        raise Refused("unknown", "No film has that tmdb number; `butler "
                      "movies.find` gives the numbers.", 404)
    body = dict(movie)
    body.update({"qualityProfileId": arr.profile_id(STORE, app, profile),
                 "rootFolderPath": arr.root_folder(STORE, app)["path"],
                 "monitored": True, "minimumAvailability": "released",
                 "addOptions": {"searchForMovie": search}})
    made = clientmod.as_dict(STORE.post(app, "/movie", body, timeout=60.0))
    if type(made.get("id")) is not int:
        raise clientmod.refusal("bad_answer", ROOM)
    view = status(app, made)
    if view["state"] == "wanted" and search:
        view["state"] = "searching"       # the room searches right after an add
        view.pop("hint", None)
    elif not search:
        arr.unsearched(view, ROOM)
    view["added"] = True
    app.tally.begin(ROOM, key(made["id"]), again(made["id"]), KIND, view)
    app.tally.own_way(ROOM, key(made["id"]), not search)
    return arr.disk_note(STORE, app, view)


def _list(ctx):
    app = ctx.app
    query = ctx.args.text("q", 120, required=False).strip().lower()
    missing = ctx.args.flag("missing")
    rows, _total = arr.queue_page(STORE, app, {"includeMovie": "false"}, 200)
    busy = {}
    for row, view in zip(rows, arr.queue_views(rows, app)):  # the words of the status
        busy.setdefault(row.get("movieId"), []).append(view["state"])
    found = []
    for movie in clientmod.as_list(STORE.get(app, "/movie", timeout=90.0)):
        title = shape.clean(movie.get("title"), 120) or ""
        if query and query not in title.lower():
            continue
        if movie.get("hasFile"):
            state = "have"
        else:
            state = arr.overall(busy.get(movie.get("id"), [])) or (
                "not_wanted" if not movie.get("monitored") else
                "not_released" if movie.get("isAvailable") is False else "wanted")
        if missing and state == "have":
            continue
        found.append({key: value for key, value in {
            "id": movie.get("id"), "title": title,
            "year": shape.whole(movie.get("year")) or None,
            "state": state}.items() if value is not None})
    found.sort(key=lambda item: item["title"].lower())
    out = shape.listing("movies", found, LISTED)
    out["count"] = len(found)
    return out


def _status(ctx):
    return status(ctx.app, _movie(ctx))


def _wait(ctx):
    ident = ctx.args.whole("id", 1, MAX_ID)
    minutes = ctx.args.whole("minutes", 1, arr.WAIT_MAX, required=False)

    def read():
        return status(ctx.app, STORE.one(ctx.app, "/movie/%d" % ident, "film"))
    # a replacement the butler grabbed is followed first (rooms/arrswap.py)
    return arr.waited(ctx, ROOM, key(ident), read, lambda: _history(ctx.app, ident),
                      again(ident), minutes) or arr.follow(
        ctx, key(ident), read, again(ident), KIND, minutes)


def _queue(ctx):
    rows, total = arr.queue_page(STORE, ctx.app, {"includeMovie": "true"})
    views = arr.queue_views(rows, ctx.app, lambda row: {
        "id": row.get("movieId"),
        "title": shape.clean(shape.field(row, "movie", "title"), 120)})
    return {"downloads": views, "count": total}


def _releases(ctx):
    movie = _movie(ctx)
    if movie.get("hasFile") and not ctx.args.flag("replace"):
        raise arr.have_it()
    mine = {"movieId": movie["id"]}     # what is searched, and every handle's mark
    return arr.releases(STORE, ctx.app, mine, mine, kind=KIND, fetch=None if
                        movie.get("hasFile") else key(movie["id"]),  # a grab is a try
                        via=ctx.args.choice("via", arr.VIA, None),
                        history=_history(ctx.app, movie["id"]))


def _grab(ctx):
    app = ctx.app
    given = ctx.args.whole("id", 1, MAX_ID, required=False)

    def missing(mark):
        ident = mark.get("movieId")
        if type(ident) is not int or STORE.one(
                app, "/movie/%d" % ident, "film").get("hasFile"):
            raise arr.have_it()
        app.tally.may(ROOM, key(ident))
        rows = _queue_rows(app, ident)
        if rows or arr.elsewhere(app, STORE, _history(app, ident), rows)[0]:
            raise arr.on_its_way("film", ROOM)
        arr.no_search(STORE, app, _is_search(ident))    # it may take one itself

    handle = ctx.args.text("release", 20)
    out = arr.grab(STORE, app, handle, check=missing, ident=given, key="movieId")
    ident = (app.handles.get(ROOM, handle).get("mark") or {}).get("movieId")
    app.tally.act(ROOM, key(ident), "grab", again(ident), KIND)
    out["note"] = "Follow it with `%s`." % again(ident)
    return out


def _retry(ctx):
    app = ctx.app
    movie = _movie(ctx)
    force = ctx.args.flag("force")
    ident, have, did = movie["id"], bool(movie.get("hasFile")), []
    app.tally.may(ROOM, key(ident))
    arr.settle(STORE, app, {"movieIds": [ident]}, True)   # before anything is dropped

    def nothing(why):
        view = status(app, movie)
        view["did"] = ["nothing: " + why]
        return view

    rows = _queue_rows(app, ident)
    stuck = rows if force else [row for row in rows if arr.queue_state(row) == "stuck"]
    if have and not stuck:
        return nothing("the film is in the library already")
    if rows and not stuck:
        return nothing("a download is on its way and not stuck (\"force\": "
                       "true drops it anyway)")
    if not rows and not movie.get("monitored"):
        return nothing("the room does not look for this film; `butler "
                       "movies.add` wants it again")
    if not rows and arr.elsewhere(app, STORE, _history(app, ident), rows)[0]:
        # the download client holds it (or cannot be asked): a new search
        # now would fetch the film a second time
        return nothing("the download client still holds this film's "
                       "download; the room's own list takes it up again "
                       "within a minute or two")
    for row in stuck:
        if type(row.get("id")) is int:
            did += arr.drop(STORE, app, row, again=False)
    wanted = bool(movie.get("monitored")) and not have
    if wanted:
        arr.command(STORE, app, {"name": "MoviesSearch", "movieIds": [ident]})
        did.append("search started")
    else:       # a retry never fetches a second copy and never wants anything again
        did.append("no search: the film is in the library (`movies.replace` "
                   "takes another copy on purpose)" if have else
                   "no search: the room does not look for this film")
    app.tally.act(ROOM, key(ident), "retry", again(ident), KIND)
    view = status(app, STORE.one(app, "/movie/%d" % ident, "film"))
    if wanted and view["state"] == "wanted":
        view["state"] = "searching"
        view.pop("hint", None)
    view["did"] = did
    return view


def _stop(ctx):
    app = ctx.app
    movie = _movie(ctx)
    unwant = ctx.args.flag("unwant")
    ident = movie["id"]
    try:
        history = _history(app, ident)
    except Refused:
        if not movie.get("hasFile"):
            raise                       # it says which downloads only a client still holds
        history = None                  # of a film that is there it only names a download
    did = arr.stop(STORE, app, _queue_rows(app, ident),
                   None if movie.get("hasFile") else history,
                   ctx.args.flag("block"), known=history)
    if unwant and movie.get("monitored"):
        changed = dict(movie)
        changed["monitored"] = False
        STORE.put(app, "/movie/%d" % ident, changed)
        did.append("no longer wanted: the room stops looking for it")
    if unwant:
        cancelled, running = arrcare.cancel(STORE, app, _is_search(ident))
        did += ["a queued search was cancelled"] * bool(cancelled)
        did += [arrcare.RUNNING] * bool(running)
    app.tally.close(ROOM, key(ident))
    if not did:
        did = ["nothing: no download of this film is in the room's list"
               + (" and it was not wanted" if unwant else "")]
    view = status(app, STORE.one(app, "/movie/%d" % ident, "film"))
    view["did"] = did
    return view


OPS = [
    Op("movies.find", _find, '\'{"q": "title and year"}\'',
       "Look a film up by title (the room asks its film database): up to "
       "eight candidates with their tmdb number.",
       details=("q: the title, best with the year; \"tmdb:12345\" or "
                "\"imdb:tt0012345\" finds one film exactly.",
                "A candidate that is in the room already carries its id and "
                "in_library: have, wanted, or not_wanted (it was there once "
                "and its file was deleted: movies.add wants it again)."),
       example='butler movies.find \'{"q": "example film 2030"}\'', keys=("q",)),
    Op("movies.add", _add, '\'{"tmdb": 12345}\'',
       "Want a film: it is added to the room, which searches and downloads "
       "it by itself. Safe to repeat.",
       details=("tmdb: the number from movies.find.",
                "profile: another quality profile than the house's (names: "
                "movies.profiles); leave it out normally.",
                arr.NO_SEARCH_HELP % {"room": ROOM},
                "A film that is in the room already is not added twice: it "
                "is set to wanted again and searched for when it has no "
                "file. The answer is the film's status with its id, and "
                "disk_free: the room the disk has (disk_note when it is "
                "little)."),
       example='butler movies.add \'{"tmdb": 12345}\'',
       keys=("tmdb", "profile", "search")),
    Op("movies.list", _list, '\'{"q": "word", "missing": true}\'',
       "The films of the room, by title, with their state.",
       details=("q: only titles containing this.",
                "missing: true leaves out the films that have their file."),
       keys=("q", "missing")),
    Op("movies.status", _status, '\'{"id": 12}\'',
       "Where one film stands: have, downloading (percent, time left), "
       "stuck (with the reasons), wanted and so on.",
       details=("id: the room's id of the film (from movies.add, "
                "movies.find or movies.list).",
                "States: have, importing, downloading, getting_info (a torrent "
                "nobody described to the client yet), queued, paused, waiting, "
                "grabbed, searching, stuck, wanted, not_released, not_wanted "
                "(file deleted or unwanted; movies.add wants it again).",
                "\"downloads\" lists what is on its way (a row with "
                "\"seen\" was found in the download client itself while "
                "the room's own list had lost it; \"job\" or \"torrent\" "
                "is the row's handle for the errands of its download "
                "client, such as usenet.job or torrents.stop; a torrent's "
                "\"seeds\" is how many the torrent client is connected to "
                "right now), \"history\" the last "
                "events (grabbed, imported, failed with the reason), "
                "\"lost\" a grab that came to nothing without a failure. "
                "\"profile\" is the film's quality profile (movies.set "
                "changes it). Times are UTC.",
                arrbefore.ENDED_HELP, arrfile.HELP),
       keys=("id",)),
    Op("movies.wait", _wait, '\'{"id": 12}\'',
       "One check of a film's fetch: it comes back when the film is there "
       "or needs a decision, when nothing has moved for too long, or when "
       "this check's time is over, and says in \"check\" what to do next.",
       details=(tally.TEN,
                "check.verdict: done (run the hint's command), fine (run "
                "the same wait again), slow, stalled or trouble (take the "
                "step check.what_now and the hint name), hold (not out "
                "yet), exhausted (stop; check.what_now names the next way "
                "or says to report).",
                "minutes: 1 to 9, only when a check of another length is "
                "wanted. No shell loop and no sleep is needed. Waits that "
                "run at the same moment are one check.",
                arrswap.WAIT_HELP % {"room": ROOM}),
       keys=("id", "minutes")),
    Op("movies.queue", _queue, "",
       "Every download the room has on its way, with state and problems."),
    Op("movies.releases", _releases, '\'{"id": 12}\'',
       "What the indexers offer for a film right now (a live search; it "
       "can take a minute or two): the room's own choice first.",
       details=("Each row has a handle in \"release\" for movies.grab, the "
                "size, where it is from, Usenet or torrent, seeders, and "
                "\"ok\": false with \"why_not\" for those the room would "
                "not take by itself.",
                "A row that is not ok can be grabbed when the reason is a "
                "preference (a size a little over the limit), never a "
                "blocklisted one or one without seeders. movies.grab refuses "
                "a row whose name the room could not read (\"unreadable\" "
                "counts them; it may be this film all the same) and a row "
                "of another title (\"other_titles\"); they stand last.",
                "disk_free is the room left on the disk: the house pauses "
                "downloads " + shape.PAUSES + ", and a Usenet download needs "
                "about twice its size while it is unpacked. \"found\" counts "
                "every row, \"shown\" the ones listed when that is fewer.",
                "replace: true lists them also for a film that has its "
                "file; movies.replace then takes one in its place.",
                arr.VIA_HELP % {"room": ROOM}, arr.BEFORE_HELP),
       keys=("id", "replace", "via")),
    Op("movies.grab", _grab, '\'{"release": "r-k3v9x2ab", "id": 12}\'',
       "Download exactly this release (a handle from movies.releases, "
       "valid for half an hour).",
       details=("id: the film's id may be given too; the release must then "
                "be one listed for that film.",
                "Refused while the film has its file, while a download of it "
                "is listed (movies.stop ends that one) or the room's own "
                "search for it runs, and for a release the disk cannot hold."),
       keys=("release", "id")),
    Op("movies.retry", _retry, '\'{"id": 12}\'',
       "Help a film along: a stuck download is dropped and its release "
       "blocklisted, then the room searches again.",
       details=("With nothing on its way it only starts a search. It never "
                "searches for a film that has its file or that the room "
                "does not look for, and it is refused once five tries or "
                "five failed downloads (counted apart) are spent, and for "
                "two hours after a check said exhausted.",
                "force: true also drops a download that is not marked "
                "stuck (use it when a wait's check calls it stalled)."),
       keys=("id", "force")),
    Op("movies.stop", _stop, '\'{"id": 12}\'',
       "End the downloads of a film: they are taken out of the room's list "
       "and out of the download client with their data. Nothing is "
       "searched again and, without \"block\": true, nothing is blocklisted.",
       details=("unwant: true also tells the room to stop looking for the "
                "film (what is in the library stays; movies.add wants it "
                "again).", arr.BLOCK_HELP % {"room": ROOM},
                "Without unwant the film stays wanted and the room takes a "
                "newly posted release by itself. No file of the library is "
                "touched.",
                "\"did\" names each download that was ended and what became "
                "of its data: what it had downloaded goes with it. Only a "
                "Usenet job the client finished in the very minute of the "
                "stop leaves its files in the house's download folder, and "
                "its line says so."),
       keys=("id", "unwant", "block")),
]
