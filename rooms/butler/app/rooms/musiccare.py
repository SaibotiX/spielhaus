# rooms/butler/app/rooms/musiccare.py — the care errands of the music room
# (Lidarr): what the user can do with an album or an artist in the room's
# own page. Delete an album or an artist with the files
# (rooms/musicdelete.py), replace an album's files by another release,
# change an artist's quality profile, look at the blocklist and take a
# release off it, put a finished download into the library by hand
# (rooms/musicimport.py), start a held-back release now, and read the
# room's own health list.
#
# Deleting and replacing cannot be undone (the house has no backup), so
# they take the second look of core/sure.py: the first call answers what
# would go, the second one, with the handle it gave, does it. So does a
# change of profile for an artist that has files, because the room then
# replaces those files by itself. No errand here hands out a key, a
# download address or a path, or touches the room's settings (see
# rooms/arrcare.py for what stays out of reach and why).

from core import shape, sure, tally
from core.opkit import Op, Refused

from rooms import arr, arrcare
from rooms import musicadd as adding
from rooms import musicdelete, musicimport
from rooms import musicparts as parts

ROOM = parts.ROOM
STORE = parts.STORE
KIND = parts.KIND
MAX_ID = adding.MAX_ID


def _one_of(ctx, first, second):
    """The name of the one argument of the two that was given."""
    if ctx.args.has(first) == ctx.args.has(second):
        raise Refused("bad_args", "%s takes exactly one of “%s” and “%s”; see "
                      "`butler help %s`." % (ctx.op.name, first, second,
                                             ctx.op.name))
    return first if ctx.args.has(first) else second


def _delete(ctx):
    if _one_of(ctx, "album", "artist") == "album":
        if ctx.args.has("keep_folder"):
            raise Refused("bad_args", "“keep_folder” of music.delete goes "
                          "only with “artist” (an album's delete takes only "
                          "that album's own files); see `butler help "
                          "music.delete`.")
        return musicdelete.one_album(ctx)
    return musicdelete.one_artist(ctx)


def _replace(ctx):
    app = ctx.app
    album = parts.album(app, ctx.args.whole("album", 1, MAX_ID))
    ident = album["id"]
    handle = ctx.args.text("release", 20)
    payload = app.handles.get(ROOM, handle)
    if not parts.tracks(album)[0]:
        raise Refused("no_file", "This album has no file to replace; `butler "
                      "music.grab` takes a release for it.", 409)
    arr.takeable(STORE, payload)        # before the second look, not after it
    arr.same_download(STORE, payload, parts.history(app, album))

    def free(mark):
        if parts.on_its_way(app, album):
            raise arr.on_its_way("album", ROOM)

    ids, size = musicdelete.files(app, {"albumId": ident}, album)
    would = [sure.what(
        "album files", parts.named(album), tracks="%d/%d" % parts.tracks(album),
        files=len(ids), size=shape.size(size) if ids else None,
        by=shape.name(payload.get("title"), 160),
        new_size=shape.size(payload.get("size")),
        then="the release is downloaded; when the room puts it into the "
             "library, its tracks take the place of the files that are there "
             "now")]

    def do():
        out = arr.grab(STORE, app, handle, check=free, ident=ident,
                       key="albumId", swap=True)
        if not parts.complete(album):   # tracks are still missing: that is followed
            app.tally.act(ROOM, parts.key(ident), "replace", parts.again(ident), KIND)
        # the old files' torrents keep copies of their own (rooms/leftovers.py);
        # the grab is done: a history that cannot be read now changes nothing of it
        out.update(arr.old_copies(app, arr.after(lambda: parts.history(app, album))))
        out["note"] = arrcare.REPLACING % {"room": ROOM, "follow": arrcare.NO_WAIT % {
            "status": "butler music.status '{\"album\": %d}'" % ident,
            "wait": "butler music.wait"}}
        return out

    return sure.confirm(ctx, "album:%d:replace:%s" % (ident, handle), would, do)


def _set(ctx):
    app = ctx.app
    wanted = ctx.args.text("profile", 60)
    if _one_of(ctx, "album", "artist") == "album":
        ident = shape.whole(parts.album(
            app, ctx.args.whole("album", 1, MAX_ID)).get("artistId"), 0)
    else:
        ident = ctx.args.whole("artist", 1, MAX_ID)
    artist = parts.artist(app, ident)
    names = dict(arr.profiles(STORE, app))
    new = arr.profile_id(STORE, app, wanted)
    old = artist.get("qualityProfileId")
    name = shape.clean(artist.get("artistName"), 120) or "an artist"
    change = "%s -> %s" % (names.get(old) or "?", names.get(new) or "?")

    def do():
        did = ["nothing: the artist has that profile already"]
        if new != old:
            STORE.put(app, "/artist/editor", {"artistIds": [ident],
                                              "qualityProfileId": new})
            did = ["profile: " + change]
        return {"artist": ident, "name": name, "profile": names.get(new),
                "did": did,
                "note": "In the music room the quality profile belongs to "
                        "the artist: it holds for every album of this "
                        "artist. A wanted album whose files are below it is "
                        "fetched again by the room in the better quality."}

    ids, size = ([], 0) if new == old else musicdelete.files(app, {"artistId": ident})
    if not ids:
        return do()
    # with files there, another profile lets the room replace them by itself
    try:
        held = sum(1 for row in adding.albums_of(app, ident, look=True)
                   if parts.tracks(row)[0])       # a count for "would": nothing is set back
    except Refused as refused:
        if refused.error != "too_big":
            raise
        held = None                     # too many albums to count; its files are counted
    would = [sure.what(
        "artist files", name, albums=held, files=len(ids),
        size=shape.size(size), profile=change,
        then=arrcare.SET_THEN % {
            "room": ROOM, "files": "that album's files that are there now "
            "are", "new": "ones", "place": "their"})]
    return sure.confirm(ctx, "artist:%d:profile:%d:%s" % (
        ident, new, tally.fingerprint([ids, size])), would, do)


def _blocklist(ctx):
    app = ctx.app
    album = ctx.args.whole("album", 1, MAX_ID, required=False)
    artist = ctx.args.whole("artist", 1, MAX_ID, required=False)
    if album is not None and artist is not None:
        _one_of(ctx, "album", "artist")
    keep = None
    if album is not None:
        parts.album(app, album)

        def keep(row):
            asked = row.get("albumIds")
            return isinstance(asked, list) and album in asked
    elif artist is not None:
        parts.artist(app, artist)

        def keep(row):
            return row.get("artistId") == artist
    return arrcare.blocklist(STORE, app, keep=keep)


def _unblock(ctx):
    return arrcare.unblock(STORE, ctx.app, ctx.args.whole("entry", 1, MAX_ID))


def _hurry(ctx):
    app = ctx.app
    album = parts.album(app, ctx.args.whole("album", 1, MAX_ID))
    ident = album["id"]
    did = arrcare.hurry(STORE, app, parts.queue_rows(app, album))
    if did:
        app.tally.act(ROOM, parts.key(ident), "hurry", parts.again(ident), KIND)
    view = parts.status(app, parts.album(app, ident))
    view["did"] = did or ["nothing: the room holds no release of this album back"]
    return view


def _health(ctx):
    return arrcare.health(STORE, ctx.app, ctx.args.flag("recheck"))


TWO_CALLS = ("The first call answers \"would\" and a \"confirm\" handle and "
             "does nothing. Check \"would\" against what the user asked "
             "for, then run the same errand with \"confirm\" added. It "
             "cannot be undone: the house has no backup.")
CODE = sure.limit_words()

OPS = [
    Op("music.delete", _delete, '\'{"album": 31}\'',
       "Delete an album, or an artist with every album of it: it leaves "
       "the room with its files, and its downloads end. Two calls: the "
       "first only says what would go.",
       details=("album: the room's id of the album; or artist: the room's "
                "id of the artist (music.list). Exactly one of the two.",
                "keep: true (only with album) deletes the album's files and "
                "ends its downloads; the album stays in the room, not "
                "wanted. music.add wants it again.",
                "With an artist its whole folder goes, also files the room "
                "does not list: \"would\" shows the files the room lists "
                "(\"files\") and what the folder holds (\"folder\"), "
                "with a \"warning\" when the folder holds more (for "
                "instance a song that was moved in from the tube room) or "
                "could not be counted. \"bytes\" in \"folder\" is exact: "
                "the handle is good only while the folder holds the same.",
                "A song moved into an artist's folder is taken up by the "
                "room as that artist's own within minutes when it can match "
                "it to a track: it then counts among \"files\", no warning "
                "names it, and it goes with the artist or its album like "
                "any other file. keep_folder is what keeps it.",
                "An artist the room lists no file of, whose folder is "
                "empty or not there (what an add that came to nothing "
                "leaves behind, with or without albums listed), takes the "
                "second look too; \"would\" then says that nothing of the "
                "library goes, and no file is deleted.",
                "keep_folder: true (only with artist) takes the artist and "
                "its albums out of the room and deletes no file: the folder "
                "stays with everything in it. Use it for an artist an add "
                "left behind once a file was moved into its folder. The "
                "confirm handle is good for one of the two choices only: "
                "one given without keep_folder is refused with it, and the "
                "other way round.",
                "\"albums\" in \"would\" says two numbers: how many albums "
                "the room lists for the artist (music.albums shows them) and "
                "how many of them it wants.",
                TWO_CALLS, CODE),
       example='butler music.delete \'{"artist": 4, "confirm": "c-7k2m9x4p"}\'',
       keys=("album", "artist", "keep", "keep_folder") + sure.KEYS),
    Op("music.replace", _replace, '\'{"album": 31, "release": "r-k3v9x2ab"}\'',
       "Replace an album's files by another release: it is downloaded, and "
       "the files that are there go when the new ones are in. Two calls.",
       details=("release: a handle from music.releases with \"replace\": "
                "true (which lists releases also for a complete album).",
                "The first call answers what would be replaced by what and "
                "a \"confirm\" handle; the second, with it, grabs. Use it "
                "when the user wants another copy (another quality, "
                "another edition), never by yourself.",
                arrcare.REPLACE_HELP % "music", arr.OLD_COPY_HELP,
                "Refused for the very torrent the files came from: the room "
                "has imported that download once and would not take it in "
                "again.",
                CODE),
       keys=("album", "release") + sure.KEYS),
    Op("music.set", _set, '\'{"artist": 4, "profile": "Lossless"}\'',
       "Change an artist's quality profile (names: music.profiles). Two "
       "calls when the artist has files.",
       details=("artist: the room's id of the artist; or album: an album's "
                "id, for its artist. The profile belongs to the artist and "
                "holds for all of its albums. " + arrcare.SET_HELP % {"room": ROOM},
                "With files there, the room replaces them by itself once it "
                "finds releases of the new profile. So the first call then "
                "answers \"would\" (how many albums and files) and a "
                "\"confirm\" handle, and the second, with it, changes the "
                "profile. Only when the user asked for it.", CODE),
       keys=("artist", "album", "profile") + sure.KEYS),
    Op("music.blocklist", _blocklist, '\'{"album": 31}\'',
       "The room's blocklist (releases that failed, or that a retry "
       "dropped): one album's, one artist's, or all without an id.",
       details=("Rows: entry (for music.unblock), release, when, via, from, "
                "why. The newest 200 entries of the room are looked at.",
                "A blocked release is that one post: the room does not take "
                "it again, but another post with the same name (a repost, "
                "an older post) is another release to the room, and it may "
                "take that one."),
       keys=("album", "artist")),
    Op("music.unblock", _unblock, '\'{"entry": 5}\'',
       "Take one release off the blocklist, so the room may take that "
       "post again.",
       details=("Sensible when a release was dropped for a reason that is "
                "gone (the disk was full, the download client was down), "
                "not when its download was broken.",),
       keys=("entry",)),
    Op("music.import", musicimport.run, '\'{"album": 31}\'',
       "Put a finished download into the library by hand, when the room "
       "did not do it itself (stuck, or importing without end).",
       details=("Without \"file\" and \"all\": the audio files of the "
                "album's finished downloads, each with a handle, its size, "
                "its quality, the track the room matched it to and the "
                "room's \"problems\" with it.",
                "all: true imports every file the room has matched to a "
                "track of this album; file: one of the handles imports that "
                "one. Then follow with music.wait.",
                "replace: true lets the downloaded files take the place of "
                "everything of the album that is there (needed for a "
                "complete album).",
                "Whenever a track the import touches has a file already "
                "(\"replaces\" in the list), and always with replace, files "
                "of the library are deleted: it then takes two calls, the "
                "first answers \"would\" and a \"confirm\" handle. An "
                "import counts against the fetch's budget of five and is "
                "refused when that is spent.", musicimport.words.HELP_PATH, CODE),
       keys=("album", "file", "all", "replace", "path") + sure.KEYS),
    Op("music.hurry", _hurry, '\'{"album": 31}\'',
       "Start a release now that the room holds back (state waiting: a "
       "torrent is held for up to an hour in case Usenet has the album).",
       details=("Use it when the user is waiting for the album.",),
       keys=("album",)),
    Op("music.health", _health, "",
       "What the room itself reports as wrong (an indexer that fails, a "
       "download client it cannot reach, a folder it cannot write, its "
       "music database) and how much room the disk has.",
       details=("Look here when an album is stalled or stuck and its own "
                "status does not say why.", arrcare.HEALTH_HELP),
       keys=("recheck",)),
]
