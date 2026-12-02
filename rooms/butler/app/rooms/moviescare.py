# rooms/butler/app/rooms/moviescare.py — the care errands of the movies
# room (Radarr): what the user can do with a film in the room's own page.
# Delete a film with its file, replace its file by another release, change
# its quality profile, look at the blocklist and take a release off it,
# put a finished download into the library by hand, start a held-back
# release now, and read the room's own health list.
#
# Deleting and replacing cannot be undone (the house has no backup), so
# both take the second look of core/sure.py: the first call answers what
# would go, the second one, with the handle it gave, does it. No errand
# here hands out a key or a download address or touches the room's
# settings (see rooms/arrcare.py for what stays out of reach and why).

from core import shape, sure, tally
from core.opkit import Op, Refused

from rooms import arr, arrcare, keepers, movies, watchparts

ROOM = movies.ROOM
STORE = movies.STORE
# how the files errands learn whether a folder under movies/ is a title here
keepers.LISTED["movies"] = keepers.lister(STORE, "/movie", "title")
keepers.HELD["movies"] = keepers.holder(STORE, "/moviefile", "movieId")
MAX_ID = movies.MAX_ID


def _file(movie):
    """A film's file as "would" shows it, None when it has none."""
    if not movie.get("hasFile"):
        return None
    return {key: value for key, value in {
        "name": shape.clean(shape.field(movie, "movieFile", "relativePath"), 200),
        "size": shape.size(shape.field(movie, "movieFile", "size")),
        "quality": shape.clean(shape.field(movie, "movieFile", "quality",
                                           "quality", "name"), 40),
    }.items() if value is not None}


def _named(movie):
    return shape.titled(shape.clean(movie.get("title"), 120) or "a film",
                        movie.get("year"))


def _around(app, movie):
    """(what lies beside the film's file under its name, what else lies in
    its folder and may go with it), as arrcare.around tells it for a file
    that another one takes the place of. A replacement and an import over
    a file name more than the video file: the room takes the pictures and
    data files of the folder with it (the Series room does the same)."""
    return arrcare.around(app, [shape.field(movie, "movieFile", "path")])[:2]


def _delete(ctx):
    app = ctx.app
    movie = movies._movie(ctx)
    keep = ctx.args.flag("keep")
    ident = movie["id"]
    rows = movies._queue_rows(app, ident)
    file_id = shape.field(movie, "movieFile", "id")
    if keep and not movie.get("hasFile") and not rows:
        raise Refused("nothing", "This film has no file and no download to "
                      "delete; without \"keep\" the film itself leaves the "
                      "room.", 409)
    inside = None if keep else arrcare.folder(app, movie.get("path"))
    if not keep and inside is None:
        raise Refused("unseen", "A delete takes the film's whole folder, and "
                      "the Files room cannot say right now what that folder "
                      "holds (`butler files.list` shows whether it answers). "
                      "Nothing was deleted. With \"keep\": true only the "
                      "film's own file goes.", 503)
    would = [sure.what(
        "film", _named(movie), file=_file(movie), folder=inside,
        downloads=len(rows) or None,
        then=("its file is deleted; the film stays in the room, not wanted"
              if keep else "the film leaves the room, and its folder is "
              "deleted with everything in it" + watchparts.THEN_UNLISTED))]

    def do():
        history = movies._history(app, ident)
        did = arr.stop(STORE, app, rows, history)
        if keep:
            if type(file_id) is int:
                STORE.delete(app, "/moviefile/%d" % file_id, also=(404,))
                did.append("deleted the file")
            fresh = STORE.one(app, "/movie/%d" % ident, "film")
            if fresh.get("monitored"):
                fresh["monitored"] = False
                STORE.put(app, "/movie/%d" % ident, fresh)
            did.append("the film stays in the room, not wanted")
        else:
            STORE.delete(app, "/movie/%d" % ident,
                         {"deleteFiles": "true", "addImportExclusion": "false"},
                         also=(404,))
            did.append("deleted: the film and its file" if movie.get("hasFile")
                       else "deleted: the film (it had no file)"
                       + (" and its folder with what lay in it"
                          if inside["files"] or inside["folders"] else ""))
        app.tally.close(ROOM, movies.key(ident))
        did += arr.seeding(app, history)    # a torrent that still seeds keeps its own copy
        # the Watch room's entry goes with the film
        unlisted = None if keep else watchparts.unlist(app, "Movie", movie.get("path"))
        if unlisted:
            return {"did": did + [unlisted]}
        return {"did": did,
                "note": "The Watch room notices at its next look at the "
                        "folders (`butler watch.scan`), with one exception: "
                        "the last film of a library folder that became empty "
                        "it goes on listing, whatever scan runs. `butler "
                        "watch.find` with words of the title shows what it "
                        "still lists; `butler watch.delete` takes such an "
                        "entry out."}

    target = "movie:%d:%s:%s:%d:%s" % (ident, "keep" if keep else "all",
                                       file_id, len(rows), inside)
    return sure.confirm(ctx, target, would, do)


def _replace(ctx):
    app = ctx.app
    movie = movies._movie(ctx)
    ident = movie["id"]
    handle = ctx.args.text("release", 20)
    payload = app.handles.get(ROOM, handle)
    if not movie.get("hasFile"):
        raise Refused("no_file", "This film has no file to replace; `butler "
                      "movies.grab` takes a release for it.", 409)
    arr.takeable(STORE, payload)        # before the second look, not after it
    arr.same_download(STORE, payload, movies._history(app, ident))

    def free(mark):
        rows = movies._queue_rows(app, ident)
        if rows or arr.elsewhere(app, STORE, movies._history(app, ident), rows)[0]:
            raise arr.on_its_way("film", ROOM)

    also, maybe = _around(app, movie)
    would = [sure.what(
        "film file", _named(movie), file=_file(movie),
        by=shape.name(payload.get("title"), 160),
        new_size=shape.size(payload.get("size")),
        also=arrcare.beside_view(also), may_also=arrcare.beside_view(maybe),
        then="the release is downloaded; when the room puts it into the "
             "library, the file that is there now is deleted"
             + arrcare.old_then(also, maybe))]

    def do():
        out = arr.grab(STORE, app, handle, check=free, ident=ident,
                       key="movieId", swap=movies.key(ident))
        # the grab is done: a history that cannot be read now changes nothing of it
        rows = arr.after(lambda: movies._history(app, ident))
        arr.learn_replacement(app, ROOM, movies.key(ident), rows)
        out.update(arr.old_copies(app, rows))
        out["note"] = arrcare.REPLACING % {"room": ROOM, "follow": arrcare.WAITS % {
            "status": "butler movies.status '{\"id\": %d}'" % ident,
            "wait": movies.again(ident)}}
        return out

    return sure.confirm(ctx, "movie:%d:replace:%s:%s" % (
        ident, handle, tally.fingerprint(also)), would, do)


def _set(ctx):
    app = ctx.app
    movie = movies._movie(ctx)
    wanted = ctx.args.text("profile", 60)
    ident = movie["id"]
    rows = dict(arr.profiles(STORE, app))
    new = arr.profile_id(STORE, app, wanted)
    old = movie.get("qualityProfileId")
    change = "%s -> %s" % (rows.get(old) or "?", rows.get(new) or "?")

    def do():
        did = ["nothing: the film has that profile already"]
        if new != old:
            changed = dict(movie)
            changed["qualityProfileId"] = new
            STORE.put(app, "/movie/%d" % ident, changed, {"moveFiles": "false"})
            did = ["profile: " + change]
        view = movies.status(app, STORE.one(app, "/movie/%d" % ident, "film"))
        view["did"] = did
        return view

    if new == old or not movie.get("hasFile"):
        return do()
    # with a file there, another profile lets the room replace that file
    would = [sure.what(
        "film file", _named(movie), file=_file(movie), profile=change,
        then=arrcare.SET_THEN % {
            "room": ROOM, "files": "the file that is there now is",
            "new": "one", "place": "its"})]
    return sure.confirm(ctx, "movie:%d:profile:%d:%s" % (
        ident, new, shape.field(movie, "movieFile", "id")), would, do)


def _profiles(ctx):
    return {"profiles": [name for _, name in arr.profiles(STORE, ctx.app) if name],
            "default": STORE.profile}


def _blocklist(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID, required=False)
    if ident is None:
        return arrcare.blocklist(STORE, app)
    movies._movie(ctx)
    return arrcare.blocklist(STORE, app, rows=STORE.get(
        app, "/blocklist/movie", {"movieId": ident}))


def _unblock(ctx):
    return arrcare.unblock(STORE, ctx.app, ctx.args.whole("entry", 1, MAX_ID))


FILES = ("These are the video files of this film's finished downloads; "
         "\"problems\" is why the room did not take one by itself.")
NO_FILE = ("No finished download of this film holds a video file the room "
           "can see.")


def _import(ctx):
    app = ctx.app
    movie = movies._movie(ctx)
    ident = movie["id"]
    handle = ctx.args.text("file", 20, required=False)
    replace = ctx.args.flag("replace")
    if movie.get("hasFile") and not replace:
        raise arrcare.has_file("film", ROOM)
    if not handle:
        rows = movies._queue_rows(app, ident)
        found = arrcare.candidates(STORE, app, arrcare.finished(rows),
                                   {"movieId": ident}, {"movieId": ident})
        if not found and arr.soon(app, rows):   # through, and the room is a minute behind
            return {"files": [], "count": 0, "note": arr.SOON}
        out = {"files": found, "count": len(found)}
        out["note"] = (
            "`butler movies.import` with \"id\" and one of these as \"file\" "
            "puts it into the library as this film. Take the film itself, "
            "not a sample or an extra; \"problems\" is why the room did not "
            "take it by itself." if found else NO_FILE + " `butler "
            "movies.status` shows what is on its way; `butler movies.retry` "
            "with \"force\": true drops a download that cannot be used and "
            "searches again.")
        # an import and a retry are tries: not named once none is made
        return arr.over_note(app, ROOM, movies.key(ident), out,
                             FILES if found else NO_FILE, movies.KIND)

    app.tally.may(ROOM, movies.key(ident))

    def do():
        out = arrcare.import_file(STORE, app, handle, {"movieId": ident},
                                  "movieId", ident)
        app.tally.act(ROOM, movies.key(ident), "import", movies.again(ident),
                      movies.KIND)
        out["note"] = "Follow it with `%s`." % movies.again(ident)
        if movie.get("hasFile"):
            out.update(arr.old_copies(app, arr.after(lambda: movies._history(app, ident)),
                                      payload["import"].get("downloadId")))
        return out

    if not movie.get("hasFile"):
        return do()
    payload = arrcare.listed(STORE, app, handle, "movieId", ident)
    also, maybe = _around(app, movie)
    would = [sure.what("film file", _named(movie), file=_file(movie),
                       by=arrcare.incoming(payload),
                       also=arrcare.beside_view(also), may_also=arrcare.beside_view(maybe),
                       then="the downloaded file takes its place; the file "
                            "that is there now is deleted"
                            + arrcare.old_then(also, maybe))]
    return sure.confirm(ctx, "movie:%d:import:%s:%s" % (
        ident, handle, tally.fingerprint(also)), would, do)


def _hurry(ctx):
    app = ctx.app
    movie = movies._movie(ctx)
    ident = movie["id"]
    did = arrcare.hurry(STORE, app, movies._queue_rows(app, ident))
    if did:
        app.tally.act(ROOM, movies.key(ident), "hurry", movies.again(ident),
                      movies.KIND)
    view = movies.status(app, STORE.one(app, "/movie/%d" % ident, "film"))
    view["did"] = did or ["nothing: the room holds no release of this film back"]
    return view


def _health(ctx):
    return arrcare.health(STORE, ctx.app, ctx.args.flag("recheck"))


OPS = [
    Op("movies.delete", _delete, '\'{"id": 12}\'',
       "Delete a film: it leaves the room with its file, and its downloads "
       "end. Two calls: the first only says what would go.",
       details=("keep: true deletes only the file (and ends the downloads); "
                "the film stays in the room, not wanted, as after a delete "
                "in the Watch room. movies.add wants it again.",
                "The first call answers \"would\" and a \"confirm\" handle "
                "and does nothing. Check \"would\" against what the user "
                "asked for, then run the same errand with \"confirm\" "
                "added. It cannot be undone: the house has no backup.",
                sure.limit_words("deletions")),
       example='butler movies.delete \'{"id": 12, "confirm": "c-7k2m9x4p"}\'',
       keys=("id", "keep") + sure.KEYS),
    Op("movies.replace", _replace, '\'{"id": 12, "release": "r-k3v9x2ab"}\'',
       "Replace a film's file by another release: it is downloaded, and "
       "the file that is there goes when the new one is in. Two calls.",
       details=("release: a handle from movies.releases with \"replace\": "
                "true (which lists releases also for a film that has its "
                "file).",
                "The first call answers what would be replaced by what and "
                "a \"confirm\" handle; the second, with it, grabs. Use it "
                "when the user wants another copy (smaller, another "
                "language, a better picture), never by yourself.",
                arrcare.REPLACE_HELP % "movies", arr.OLD_COPY_HELP,
                "Refused for the very torrent the file came from: the room "
                "has imported that download once and would not take it in "
                "again."),
       keys=("id", "release") + sure.KEYS),
    Op("movies.profiles", _profiles, "",
       "The room's quality profiles by name and the one the house uses."),
    Op("movies.set", _set, '\'{"id": 12, "profile": "HD-720p"}\'',
       "Change a film's quality profile (names: movies.profiles).",
       details=(arrcare.SET_HELP % {"room": ROOM},
                "For a film that has its file this takes two calls, as "
                "movies.delete does (\"would\", then \"confirm\"): the "
                "room may then replace that file by itself once it takes "
                "a release of the new profile."),
       keys=("id", "profile") + sure.KEYS),
    Op("movies.blocklist", _blocklist, '\'{"id": 12}\'',
       "The room's blocklist (releases that failed, or that a retry "
       "dropped): one film's, or the newest of all without \"id\".",
       details=("Rows: entry (for movies.unblock), release, when, via, "
                "from, why.",
                "A row is one post. The room does not take that post again; "
                "another post with the same name (a repost, an older post) "
                "is another release to it, and it may take that one."),
       keys=("id",)),
    Op("movies.unblock", _unblock, '\'{"entry": 5}\'',
       "Take one release off the blocklist, so the room may take it again.",
       details=("Sensible when a release was dropped for a reason that is "
                "gone (the disk was full, the download client was down), "
                "not when its download was broken.",),
       keys=("entry",)),
    Op("movies.import", _import, '\'{"id": 12}\'',
       "Put a finished download into the library by hand, when the room "
       "did not do it itself (stuck, or importing without end).",
       details=("Without \"file\": the video files of the film's finished "
                "downloads, each with a handle, its size, its quality and "
                "the room's \"problems\" with it.",
                "file: one of those handles: the room imports that file as "
                "this film. Then follow with movies.wait.",
                "replace: true for a film that has its file already: the "
                "downloaded file takes its place (two calls, as with "
                "movies.delete).", arr.OLD_COPY_HELP),
       keys=("id", "file", "replace") + sure.KEYS),
    Op("movies.hurry", _hurry, '\'{"id": 12}\'',
       "Start a release now that the room holds back (state waiting: a "
       "torrent is held for up to an hour in case Usenet has the film).",
       details=("Use it when the user is waiting for the film.",),
       keys=("id",)),
    Op("movies.health", _health, "",
       "What the room itself reports as wrong (an indexer that fails, a "
       "download client it cannot reach, a folder it cannot write) and how "
       "much room the disk has.",
       details=("Look here when a film is stalled or stuck and its own "
                "status does not say why.", arrcare.HEALTH_HELP),
       keys=("recheck",)),
]
