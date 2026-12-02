# rooms/butler/app/rooms/seriescare.py — the care errands of the series
# room (Sonarr): what the user can do with a series in the room's own
# page. Delete a series with its files, or only the files of a season or
# of single episodes; replace files by another release; change the quality
# profile; look at the blocklist and take a release off it; put a finished
# download into the library by hand; start a held-back release now; and
# read the room's own health list.
#
# Deleting and replacing cannot be undone (the house has no backup, the
# room no recycle bin), so they take the second look of core/sure.py: the
# first call answers what would go, the second one, with the handle it
# gave, does it. A new profile for a series that has files takes it too:
# the room then replaces those files by itself. A whole series goes with
# its folder and everything in it, so the first call shows what the Files
# room counts there. No errand here hands out a key or a download address or
# touches the room's settings (see rooms/arrcare.py for what stays out of
# reach and why). The files themselves are in rooms/seriesfiles.py, the
# import by hand in rooms/seriesimport.py.

from core import client as clientmod
from core import shape, sure, tally
from core.opkit import Op, Refused

from rooms import arr, arrcare, downloads, keepers, watchparts
from rooms import seriesfiles as files
from rooms import seriesimport as imports
from rooms import seriesparts as parts
from rooms import seriesscope as scopes
from rooms import seriestally as tallies

ROOM, STORE, KIND = parts.ROOM, parts.STORE, scopes.KIND
keepers.LISTED["tv"] = keepers.lister(STORE, "/series", "title")    # for files errands
keepers.HELD["tv"] = keepers.holder(STORE, "/episodefile", "seriesId")
MAX_ID = scopes.MAX_ID
WATCH = ("The Watch room notices at its next look at the folders (`butler "
         "watch.scan`), with one exception: the last title of a library "
         "folder that became empty it goes on listing, whatever scan runs. "
         "`butler watch.find` with words of the title shows what it still "
         "lists; `butler watch.delete` takes such an entry out.")


def _upper(row):
    return str(row.get("downloadId") or "").upper()


def _stop_looking(app, scope, every):
    """After a scope's files were deleted: the room no longer looks for
    it (the series, the season with its own flag, or the episodes)."""
    series = parts.one(app, scope.ident)
    if scope.season is None:
        if series.get("monitored"):
            series["monitored"] = False
            STORE.put(app, "/series/%d" % scope.ident, series)
        return
    parts.monitor(app, sorted(scope.ids(every)), False)
    if scope.numbers is None:
        series["seasons"] = [
            dict(season, monitored=False)
            if shape.whole(season.get("seasonNumber")) == scope.season else season
            for season in clientmod.as_list(series.get("seasons"))]
        STORE.put(app, "/series/%d" % scope.ident, series)


def _delete(ctx):
    app = ctx.app
    series, scope, every = scopes.scoped(ctx)
    keep = ctx.args.flag("keep")
    ident = series["id"]
    whole = scope.season is None and not keep
    queue = parts.queue_rows(app, ident)
    history = parts.history(app, ident)
    foreign = scope.foreign(queue, history, every)
    rows = [row for row in scope.rows(queue, every) if _upper(row) not in foreign]
    held = files.of_scope(app, scope, every)
    if not whole and not held and not rows:
        raise Refused("nothing", "There is no file and no download of %s to "
                      "delete%s." % (scope.named(), "; without \"keep\" the "
                                     "series itself leaves the room"
                                     if scope.season is None else ""), 409)
    inside = arrcare.folder(app, series.get("path")) if whole else None
    if whole and inside is None:
        raise Refused("unseen", "A delete takes the series' whole folder, and "
                      "the Files room cannot say right now what that folder "
                      "holds (`butler files.list` shows whether it answers). "
                      "Nothing was deleted. With \"keep\": true only the "
                      "files the room knows go.", 503)
    # what lies beside the episode files under their names goes with them,
    # and what else lies in their folder the room may take too
    also, maybe, before = (None, [], None) if whole else arrcare.around(
        app, [row.get("path") for row in held])
    name = files.named(series)
    if scope.numbers is not None:
        kind, name = "episode files", "%s, %s" % (
            name, parts.labels(scope.season, scope.numbers))
    elif scope.season is not None:
        kind, name = "season files", "%s, season %d" % (name, scope.season)
    else:
        kind = "series" if whole else "series files"
    ending = {_upper(row) or "row %s" % row.get("id")
              for row in (queue if whole else rows)}
    would = [files.what(
        kind, name, held, folder=inside, downloads=len(ending) or None,
        also=None if whole or not held else arrcare.beside_view(also),
        may_also=arrcare.beside_view(maybe) if held else None,
        then=("the series leaves the room, and its folder is deleted with "
              "everything in it" + watchparts.THEN_UNLISTED if whole else
              "these files are deleted%s; the series stays in the room, and "
              "the room no longer looks for %s%s"
              % (arrcare.BESIDE_THEN if also else "", scope.named(),
                 arrcare.MAYBE_THEN if maybe and held else "")))]

    def do():
        if whole:
            did = arr.stop(STORE, app, queue, history)
            STORE.delete(app, "/series/%d" % ident,
                         {"deleteFiles": "true", "addImportListExclusion": "false"},
                         also=(404,))
            # what "would" named: the folder and all it held, not the episode
            # files alone
            did.append("deleted: the series and its folder with everything in "
                       "it (%s files, %d of them episode files)"
                       % (inside.get("files", "its"), len(held)))
            did += arr.seeding(app, history)    # a torrent that still seeds keeps its own copy
        else:
            did = arr.stop(STORE, app, rows)
            did += downloads.end_seen(app, STORE, [
                row for row in scope.history(history, every)
                if _upper(row) not in foreign], queue)
            did.append("deleted %d files" % files.delete(app, held))
            # the room takes with a file only the side files it has noticed,
            # and now and then a file nothing named: that one is said
            did += arrcare.sweep_beside(app, [row.get("path") for row in held],
                                        also, before=before)
            _stop_looking(app, scope, every)
            did.append("the series stays in the room; the room no longer "
                       "looks for %s" % scope.named())
        tallies.closed(app, scope)
        # the Watch room's entry goes with a whole series
        unlisted = watchparts.unlist(app, "Series", series.get("path")) if whole else None
        return {"did": did + [unlisted]} if unlisted else {"did": did, "note": WATCH}

    # which files, which downloads and what the folder holds: when one of
    # them has changed since the first look, the handle is stale
    target = "%s:%s:%s:%s:%s:%s" % (scope.key(), "all" if whole else "files",
                                    files.mark(held),
                                    tally.fingerprint(sorted(ending)), inside,
                                    tally.fingerprint(also))
    return sure.confirm(ctx, target, would, do)


def _replace(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    handle = ctx.args.text("release", 20)
    series = parts.one(app, ident)
    payload = app.handles.get(ROOM, handle)
    mark = payload.get("mark") or {}
    if mark.get("seriesId") != ident or type(mark.get("season")) is not int \
            or "guid" not in payload:
        raise Refused("other_title", "That is not a release listed for this "
                      "series; list its releases again with `butler "
                      "series.releases`.", 409)
    every = parts.episodes(app, ident, series)
    # what the release brings (its mark), not what was searched for
    scope = scopes.of_mark(app, mark, every)
    held = files.of_scope(app, scope, every)
    if not held:
        raise Refused("no_file", "Nothing of what this release brings has a "
                      "file to replace; `butler series.grab` takes a release "
                      "for what is missing.", 409)
    arr.takeable(STORE, payload)        # before the second look, not after it
    arr.same_download(STORE, payload, scope.history(
        parts.history(app, ident), every))

    def free(_mark):
        tallies.may(app, scope)
        rows = parts.queue_rows(app, ident)
        if scope.rows(rows, every) or arr.elsewhere(app, STORE, scope.history(
                parts.history(app, ident), every), rows)[0]:
            raise arr.on_its_way("episode" if scope.numbers else "season", ROOM)

    also, maybe, _seen = arrcare.around(app, [row.get("path") for row in held])
    would = [files.what(
        "episode files", "%s, %s" % (
            files.named(series), parts.labels(scope.season, scope.numbers)
            if scope.numbers else "season %d" % scope.season), held,
        by=shape.name(payload.get("title"), 160),
        new_size=shape.size(payload.get("size")),
        also=arrcare.beside_view(also), may_also=arrcare.beside_view(maybe),
        then="the release is downloaded; when the room puts an episode of it "
             "into the library, the file that is there now for that episode "
             "is deleted" + arrcare.old_then(also, maybe))]

    def do():
        out = arr.grab(STORE, app, handle, check=free, ident=ident,
                       key="seriesId", swap=scope.key())
        tallies.acted(app, "replace", scope, follow=False)
        # the old files' torrents keep copies of their own (rooms/leftovers.py);
        # the grab is done: a history that cannot be read now changes nothing of it
        rows = arr.after(lambda: scope.history(parts.history(app, ident), every))
        arr.learn_replacement(app, ROOM, scope.key(), rows)
        out.update(arr.old_copies(app, rows))
        out["note"] = arrcare.REPLACING % {"room": ROOM, "follow": arrcare.WAITS % {
            "status": "butler series.status '%s'" % scope.args(),
            "wait": scope.again()}}
        return out

    return sure.confirm(ctx, "%s:replace:%s:%s:%s" % (
        scope.key(), handle, files.mark(held), tally.fingerprint(also)), would, do)


def _set(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    wanted = ctx.args.text("profile", 60)
    series = parts.one(app, ident)
    rows = dict(arr.profiles(STORE, app))
    new = arr.profile_id(STORE, app, wanted)
    old = series.get("qualityProfileId")
    change = "%s -> %s" % (rows.get(old) or "?", rows.get(new) or "?")
    count = shape.whole(shape.field(series, "statistics", "episodeFileCount"), 0)

    def do():
        did = ["nothing: the series has that profile already"]
        if new != old:
            changed = dict(parts.one(app, ident))
            changed["qualityProfileId"] = new
            STORE.put(app, "/series/%d" % ident, changed, {"moveFiles": "false"})
            did = ["profile: " + change]
        view = scopes.status(app, parts.one(app, ident))
        view["did"] = did
        return view

    if new == old or not count:
        return do()
    # with files there, another profile lets the room replace them
    would = [sure.what(
        "series files", files.named(series), files=count,
        size=shape.size(shape.field(series, "statistics", "sizeOnDisk")),
        profile=change,
        then=arrcare.SET_THEN % {
            "room": ROOM, "files": "the file that is there now for that "
            "episode is", "new": "one", "place": "its"})]
    return sure.confirm(ctx, "series:%d:profile:%d:%d" % (ident, new, count),
                        would, do)


def _blocklist(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID, required=False)
    if ident is None:
        return arrcare.blocklist(STORE, app)
    parts.one(app, ident)
    value = clientmod.as_dict(STORE.get(app, "/blocklist", {
        "page": 1, "pageSize": 200, "sortKey": "date",
        "sortDirection": "descending", "seriesIds": ident}))
    return arrcare.blocklist(STORE, app, rows=clientmod.as_list(value.get("records")),
                             keep=lambda row: row.get("seriesId") == ident)


def _unblock(ctx):
    return arrcare.unblock(STORE, ctx.app, ctx.args.whole("entry", 1, MAX_ID))


def _hurry(ctx):
    app = ctx.app
    series, scope, every = scopes.scoped(ctx)
    held, seen = [], set()
    for row in scope.rows(parts.queue_rows(app, series["id"]), every):
        if row.get("title") not in seen:    # a held pack has a row per episode
            seen.add(row.get("title"))
            held.append(row)
    did = arrcare.hurry(STORE, app, held)
    if did:
        tallies.acted(app, "hurry", scope, {
            parts.row_season(row) for row in held} - {None})
    view = scopes.status(app, parts.one(app, series["id"]), scope)
    view["did"] = did or ["nothing: the room holds no release of %s back"
                          % scope.named()]
    return view


def _health(ctx):
    return arrcare.health(STORE, ctx.app, ctx.args.flag("recheck"))


TWO_CALLS = ("The first call answers \"would\" (the files by name, how many, "
             "how much) and a \"confirm\" handle and does nothing. Check "
             "\"would\" against what the user asked for, then run the same "
             "errand with \"confirm\" added. It cannot be undone: the house "
             "has no backup. " + sure.limit_words())

OPS = [
    Op("series.delete", _delete, '\'{"id": 7}\'',
       "Delete a series: it leaves the room with every file, and its "
       "downloads end. With a season, or a season and episodes, only those "
       "files go. Two calls: the first only says what would go.",
       details=("season: only the files of that season; with episodes "
                "(like [2, 3]) only the files of those episodes. The series "
                "stays in the room, and the room no longer looks for what "
                "was deleted (series.add wants it again).",
                "keep: true without a season deletes every file but keeps "
                "the series in the room, not wanted.",
                TWO_CALLS,
                "A whole series goes with its folder and everything in it: "
                "\"would\" has \"folder\", what the Files room counts there "
                "(it must answer, or nothing is deleted).",
                "The downloads of what is deleted are ended too. A file "
                "that holds two episodes goes whole; \"would\" names both. "
                "\"also\" names what lies beside the episode files under "
                "the same name (a picture, a data file, subtitles): it goes "
                "with them. \"may_also\" names what else lies in their "
                "folder and may go: the room deletes with a file what it "
                "has tied to it by itself; \"did\" says what went."),
       example='butler series.delete \'{"id": 7, "season": 2, "confirm": "c-7k2m9x4p"}\'',
       keys=("id", "season", "episodes", "keep") + sure.KEYS),
    Op("series.replace", _replace, '\'{"id": 7, "release": "r-k3v9x2ab"}\'',
       "Replace the file of an episode, or the files of a season, by "
       "another release: it is downloaded, and a file that is there goes "
       "when the new one is in. Two calls.",
       details=("release: a handle from series.releases (\"replace\": true "
                "lists them for what is there). What goes is what the "
                "release brings: a release of one episode replaces that "
                "episode's file, a pack every file of its season, whatever "
                "it was listed for; \"would\" names each file.",
                "The first call answers what would be replaced by what and "
                "a \"confirm\" handle; the second, with it, grabs. Use it "
                "when the user wants another copy (smaller, another "
                "language, a better picture), never by yourself.",
                arrcare.REPLACE_HELP % "series", arr.OLD_COPY_HELP,
                "Refused for the very torrent the files came from: the room "
                "has imported that download once and would not take it in "
                "again."),
       keys=("id", "release") + sure.KEYS),
    Op("series.set", _set, '\'{"id": 7, "profile": "HD-720p"}\'',
       "Change a series' quality profile (names: series.profiles). Two "
       "calls when the series has files.",
       details=(arrcare.SET_HELP % {"room": ROOM} + " A file below the "
                "new profile is replaced by the room once a better one "
                "arrives.",
                "That is why a series with files takes the second look: the "
                "first call answers \"would\" (how many files, how much) and "
                "a \"confirm\" handle, the second, with it, changes the "
                "profile. A series without files is changed at once."),
       keys=("id", "profile") + sure.KEYS),
    Op("series.blocklist", _blocklist, '\'{"id": 7}\'',
       "The room's blocklist (releases that failed, or that a retry "
       "dropped): one series', or the newest of all without \"id\".",
       details=("Rows: entry (for series.unblock), release, when, via, "
                "from, why.",
                "A row is one post. The room does not take that post again; "
                "another post with the same name (a repost, an older post) "
                "is another release to it and may be on its way while this "
                "list names it: series.status says so under \"blocked\"."),
       keys=("id",)),
    Op("series.unblock", _unblock, '\'{"entry": 5}\'',
       "Take one release off the blocklist, so the room may take it again.",
       details=("Sensible when a release was dropped for a reason that is "
                "gone (the disk was full, the download client was down), "
                "not when its download was broken.",),
       keys=("entry",)),
    Op("series.import", imports.run, '\'{"id": 7}\'',
       "Put a file into the library by hand: a finished download's, when "
       "the room did not do it itself (stuck, or importing without end), or "
       "one that lies in the inbox or in the series' folder (\"path\").",
       details=("Without \"file\": the video files of the series' finished "
                "downloads (of one season with \"season\"), each with a "
                "handle, its size, its quality, \"match\" (the episode the "
                "room takes it for) and the room's \"problems\" with it.",
                "file: one of those handles: the room imports it as the "
                "episode under \"match\". Without a match, or to correct "
                "it, name the episode with \"season\" and \"episode\" (one "
                "number). Then follow with series.wait. An import counts "
                "against the budget of five its season has.",
                "path: a folder or a file as files.list shows it, in the "
                "inbox or under tv/ in the series' own folder or in one no "
                "series keeps: the video files there that the series does "
                "not have, listed as above. This is the way for an episode "
                "the room's own search cannot find (a release under another "
                "name of the series, fetched with indexers.grab and "
                "\"inbox\": true, once its indexers.wait said done): add "
                "the series first (series.add, with "
                "\"search\": false when nothing else is to be fetched). An "
                "import of such a file takes two calls and a \"confirm\" "
                "handle: the room moves the file into the series' folder "
                "under its own name and lists it, and then no longer looks "
                "for that episode. A file's handle is good for one import. "
                "It is no try of the season's five, but like a move in the "
                "Files room it counts against the hour: "
                + sure.limit_words(),
                "replace: true for an episode that has its file already: "
                "the downloaded file takes its place. That takes two calls "
                "and a \"confirm\" handle, as series.delete does.",
                arr.OLD_COPY_HELP),
       keys=("id", "season", "episode", "file", "path", "replace") + sure.KEYS),
    Op("series.hurry", _hurry, '\'{"id": 7, "season": 1}\'',
       "Start a release now that the room holds back (state waiting: a "
       "torrent is held for up to an hour in case Usenet has it).",
       details=("season, episodes: only what the room holds back for that "
                "season or those episodes. Use it when the user is "
                "waiting.",),
       keys=("id", "season", "episodes")),
    Op("series.health", _health, "",
       "What the room itself reports as wrong (an indexer that fails, a "
       "download client it cannot reach, a folder it cannot write) and how "
       "much room the disk has.",
       details=("Look here when a series is stalled or stuck and its own "
                "status does not say why.", arrcare.HEALTH_HELP),
       keys=("recheck",)),
]
