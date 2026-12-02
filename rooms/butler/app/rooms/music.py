# rooms/butler/app/rooms/music.py — the music room (Lidarr): find an
# artist or an album, want an album (or an artist's albums), follow the
# download until the tracks are in the library (where the Listen room
# finds them), and help it along when a download fails. The room itself
# searches the indexers, downloads, imports and searches again on failure.
# Where an album stands is said in rooms/musicparts.py (status), with the
# other parts more than one errand uses; music.add is rooms/musicadd.py,
# music.stop rooms/musicstop.py.
#
# A release is grabbed here only for an album that is not complete and has
# no download on its way: these errands fetch what is missing and never
# start a second download of the same album. `stop` ends a download (and,
# when asked, the wanting): it touches the room's list and the download
# client, never the library. Deleting an album or an artist, replacing an
# album's files and the rest of what the room's own page can do are the
# care errands (rooms/musiccare.py). Compilations by various artists cannot
# be added.
# Every fetch is in the butler's tally (core/tally.py): `add` begins one,
# `wait` checks it on the tally's schedule, `retry` and `grab` count
# against its budget, `stop` ends it. When the budget is spent the check
# names the next way to fetch music, the tube room (core/ways.py).

from core import client as clientmod
from core import shape, tally
from core.opkit import Op

from rooms import arr, arrcare, musicstop
from rooms import musicadd as adding
from rooms import musicparts as parts

ROOM = parts.ROOM
DOES = ("music: find an artist or an album, want it, follow the download "
        "until it is in the library (the Listen room plays it)")
SECRETS = ("MUSIC_API_KEY",)
PING = "/ping"
STORE = parts.STORE
KIND = parts.KIND                       # what this room fetches (core/ways.py)
key, again = parts.key, parts.again     # an album in the tally, and its wait
FOUND = 10
LISTED = 60
ALBUMS_LISTED = 80
MAX_ID = adding.MAX_ID
MBID = adding.MBID

NOTHING_FOUND = ("The room's music database found nothing for these words. "
                 "Other words may find it (the artist's name with the "
                 "album's title, or only one of the two). What that "
                 "database does not know the music room cannot fetch: the "
                 "next way for music is then the tube room (`butler ways "
                 "'{\"kind\": \"music\"}'`).")
HELD = ("nothing: the download client still holds this album's download, "
        "and a new search would fetch it a second time (`butler music.wait` "
        "follows it, `butler music.stop` ends it)")


def _find(ctx):
    app = ctx.app
    term = ctx.args.text("q", 120)
    kind = ctx.args.choice("kind", ("any", "artist", "album"), "any")
    rows, status = parts.ask(app, "/search", {"term": term})
    if rows is None:
        out = parts.no_database(ctx, status)
        out["found"] = []
        return out
    parts.answered(app)
    if not rows:
        return {"found": [], "note": NOTHING_FOUND}
    found = []
    for row in rows:
        artist, album = (clientmod.as_dict(row.get("artist")),
                         clientmod.as_dict(row.get("album")))
        if artist and kind != "album" and MBID.fullmatch(
                str(artist.get("foreignArtistId") or "")):
            item = {"kind": "artist", "artist": artist["foreignArtistId"],
                    "name": shape.clean(artist.get("artistName"), 120),
                    "about": shape.clean(artist.get("disambiguation")
                                         or artist.get("artistType"), 120)}
        elif album and kind != "artist" and MBID.fullmatch(
                str(album.get("foreignAlbumId") or "")):
            item = {"kind": "album", "album": album["foreignAlbumId"],
                    "title": shape.clean(album.get("title"), 120),
                    "by": shape.clean(shape.field(album, "artist", "artistName"), 120),
                    "year": parts.year(album.get("releaseDate")),
                    "type": shape.clean(album.get("albumType"), 30)}
        else:
            continue
        found.append({key: value for key, value in item.items() if value})
        if len(found) >= FOUND:
            break
    if any(item["kind"] == "artist" for item in found):
        known = {row.get("foreignArtistId"): row.get("id") for row in
                 clientmod.as_list(STORE.get(app, "/artist", timeout=90.0))}
        for item in found:
            if item["kind"] == "artist" and type(known.get(item["artist"])) is int:
                item.update({"id": known[item["artist"]], "in_library": True})
    for item in (item for item in found if item["kind"] == "album"):
        have = adding.in_library(app, "/album", {"foreignAlbumId": item["album"]})
        if have:
            item.update({"id": have["id"], "in_library": parts.word(have)})
    return {"found": found}


def _albums(ctx):
    app = ctx.app
    ident = ctx.args.whole("artist", 1, MAX_ID)
    artist = parts.artist(app, ident)
    rows = []
    for album in adding.albums_of(app, ident):
        have, total = parts.tracks(album)
        item = {"album": album["id"], "title": shape.clean(album.get("title"), 120),
                "year": parts.year(album.get("releaseDate")),
                "type": shape.clean(album.get("albumType"), 30),
                "monitored": bool(album.get("monitored")),
                "tracks": "%d/%d" % (have, total), "duration": parts.runs(album),
                "state": parts.word(album)}
        rows.append({key: value for key, value in item.items() if value is not None})
    rows.sort(key=lambda row: (row.get("year") or 9999, (row.get("title") or "").lower()))
    out = {"artist": ident, "name": shape.clean(artist.get("artistName"), 120)}
    out.update(shape.listing("albums", rows, ALBUMS_LISTED))
    out["count"] = len(rows)
    if adding.is_alone(app, artist):    # it lists what was added one by one, no more
        out["note"] = adding.ALONE_NOTE
    return {key: value for key, value in out.items() if value is not None}


def _list(ctx):
    app = ctx.app
    query = ctx.args.text("q", 120, required=False).strip().lower()
    found = []
    for artist in clientmod.as_list(STORE.get(app, "/artist", timeout=90.0)):
        name = shape.clean(artist.get("artistName"), 120) or ""
        if query and query not in name.lower():
            continue
        have, total = parts.tracks(artist)
        item = {"id": artist.get("id"), "name": name,
                "albums": shape.whole(shape.field(artist, "statistics", "albumCount")),
                "tracks": "%d/%d" % (have, total)}
        found.append({key: value for key, value in item.items() if value is not None})
    found.sort(key=lambda item: item["name"].lower())
    out = shape.listing("artists", found, LISTED)
    out["count"] = len(found)
    return out


def _album(ctx):
    return parts.album(ctx.app, ctx.args.whole("album", 1, MAX_ID))


def _status(ctx):
    return parts.status(ctx.app, _album(ctx))


def _wait(ctx):
    ident = ctx.args.whole("album", 1, MAX_ID)
    minutes = ctx.args.whole("minutes", 1, arr.WAIT_MAX, required=False)
    seen = {}

    def read():
        seen["album"] = parts.album(ctx.app, ident)
        return parts.status(ctx.app, seen["album"])

    view = tally.wait(ctx, key(ident), read, again(ident), minutes=minutes,
                      kind=KIND, says=parts.SAYS)
    # what was added only for this try, by what the room really holds: an
    # artist the room has a file or another wanted album of is never named
    # for a delete
    parts.ended(view.get("check"),
                lambda: adding.leftover(ctx.app, seen.get("album") or {"id": ident}))
    return view


def _queue(ctx):
    rows, total = arr.queue_page(STORE, ctx.app, {"includeArtist": "true",
                                                  "includeAlbum": "true"})
    views = arr.queue_views(rows, ctx.app, lambda row: {
        "album": row.get("albumId"),
        "title": shape.clean(shape.field(row, "album", "title"), 120),
        "by": shape.clean(shape.field(row, "artist", "artistName"), 120)})
    return {"downloads": views, "count": total}


def _releases(ctx):
    album = _album(ctx)
    if parts.complete(album) and not ctx.args.flag("replace"):
        raise arr.have_it()
    mine = {"albumId": album["id"]}     # what is searched, and every handle's mark
    return arr.releases(STORE, ctx.app, mine, mine, kind=KIND, fetch=None if
                        ctx.args.flag("replace") else key(album["id"]),  # a grab is a try
                        via=ctx.args.choice("via", arr.VIA, None),
                        history=parts.history(ctx.app, album))


def _grab(ctx):
    app = ctx.app
    given = ctx.args.whole("album", 1, MAX_ID, required=False)

    def missing(mark):
        ident = mark.get("albumId")
        found = parts.album(app, ident) if type(ident) is int else None
        if found is None or parts.complete(found):
            raise arr.have_it()
        app.tally.may(ROOM, key(ident))
        if parts.on_its_way(app, found):
            raise arr.on_its_way("album", ROOM)
        arr.no_search(STORE, app, parts.is_search(      # it may take one itself
            ident, shape.whole(found.get("artistId"))))

    handle = ctx.args.text("release", 20)
    out = arr.grab(STORE, app, handle, check=missing, ident=given, key="albumId")
    ident = (app.handles.get(ROOM, handle).get("mark") or {}).get("albumId")
    app.tally.act(ROOM, key(ident), "grab", again(ident), KIND)
    out["note"] = "Follow it with `%s`." % again(ident)
    return out


def _retry(ctx):
    app = ctx.app
    album = _album(ctx)
    force = ctx.args.flag("force")
    ident = album["id"]
    done, wanted = parts.complete(album), bool(album.get("monitored"))
    adding.may_try(app, album)          # nothing is sent once the budget is spent
    arr.settle(STORE, app, {"albumIds": [ident]}, True)   # ... or dropped
    # the downloads are looked at first, whatever the counts say: a stuck
    # one is dropped also when the album is complete or no longer wanted
    rows = parts.queue_rows(app, album)
    stuck = rows if force else [row for row in rows
                                if arr.queue_state(row) == "stuck"]
    nothing = None
    if not stuck:
        if done:
            nothing = "nothing: the album is in the library already"
        elif rows:
            nothing = ("nothing: a download is on its way and not stuck "
                       "(\"force\": true drops it anyway)")
        elif not wanted:
            nothing = ("nothing: the room does not look for this album; "
                       "`butler music.add` wants it again")
        elif arr.elsewhere(app, STORE, parts.history(app, album), rows)[0]:
            nothing = HELD
    if nothing:
        view = parts.status(app, album)
        view["did"] = [nothing]
        return view
    did = []
    for row in stuck:
        if type(row.get("id")) is int:
            # the search below is the only one: the room starts none itself
            did += arr.drop(STORE, app, row, again=False)
    if done or not wanted:      # a retry never wants anything again
        view = parts.status(app, parts.album(app, ident))
        view["did"] = did + ["no search: the album is complete" if done else
                             "no search: the room does not look for this album"]
        return view
    app.tally.act(ROOM, key(ident), "retry", again(ident), KIND)
    if parts.unloaded(album):
        artist_id = shape.whole(album.get("artistId"))
        if artist_id is None:
            raise clientmod.refusal("bad_answer", ROOM)
        arr.command(STORE, app, {"name": "RefreshArtist", "artistId": artist_id,
                                 "artistIds": [artist_id]})
        did.append("asked the room's music database for the album's tracks "
                   "once more")
        view = adding.settle(app, ident, fresh=True)
        view["did"] = did + ["search started"] * (view["state"] == "searching")
        return view
    adding.search(app, [ident])
    did.append("search started")
    view = arr.searched(parts.status(app, parts.album(app, ident)))
    view["did"] = did
    return view


def _profiles(ctx):
    return {"profiles": [name for _, name in arr.profiles(STORE, ctx.app) if name],
            "default": STORE.profile}


STATES = ("States: have, partly (some tracks are there, nothing is on its way), "
          "importing, downloading, getting_info (a torrent whose description "
          "nobody has given the torrent client yet, so it has no size and no "
          "percent: after four minutes of that a check of music.wait calls "
          "it stalled), queued, paused, waiting, grabbed, searching, "
          "stuck, wanted, not_released, not_wanted (the room does not look for "
          "it: it was unwanted or its files were deleted; music.add wants it "
          "again), loading (the room is reading the album's tracks from its "
          "music database), empty (it read none: music.retry asks once more).")

OPS = [
    Op("music.find", _find, '\'{"q": "artist or album", "kind": "album"}\'',
       "Look an artist or an album up (the room asks its music database): "
       "up to ten rows with their ids for music.add.",
       details=("kind: any (the default), artist or album.",
                "A row in the library already carries the room's \"id\" and "
                "in_library (true for an artist; for an album have, partly, "
                "wanted or not_wanted: music.add wants it again).",
                "\"state\": \"no_database\" with a \"check\" block: the "
                "room's music database does not answer; the check says "
                "whether one more call is worth it or to go the next way."),
       example='butler music.find \'{"q": "an album", "kind": "album"}\'',
       keys=("q", "kind")),
    Op("music.add", adding.add, '\'{"album": "<id from music.find>"}\'',
       "Want an album (it is added by itself, with its artist when needed, "
       "then searched), or add an artist. Safe to repeat.",
       details=("album: an id from music.find or the room's album id from "
                "music.albums; or artist: an id from music.find.",
                "albums (only with artist): none (the default), all or latest.",
                "profile: another quality profile (names: music.profiles); "
                "leave it out normally.", arr.NO_SEARCH_HELP % {"room": ROOM},
                "An album is added whatever its kind (a single or an EP "
                "too). A new artist comes along with only this album: the "
                "room lists no other album of it until music.add is run "
                "with the artist. An album "
                "that is in the room already is set to wanted again and "
                "searched for when nothing of it is there. The answer is "
                "the album's status with its id in \"album\".",
                "\"state\": \"loading\" (the room is still reading from its "
                "music database) and \"no_database\" (that database does "
                "not answer) come with a \"check\" block: it says to run "
                "the add once more, or, at the third such call, to stop, "
                "with the next way and the command that takes out what the "
                "add left behind.",
                "\"empty\" (an album) and \"no_albums\" (an artist): the "
                "room is not reading any more and got nothing from its "
                "database; the hint says what is left to do."),
       example='butler music.add \'{"artist": "<id>", "albums": "latest"}\'',
       keys=("album", "artist", "albums", "profile", "search")),
    Op("music.albums", _albums, '\'{"artist": 4}\'',
       "The albums of an artist in the room, by year, with tracks "
       "\"have/total\" and their state (have, partly, wanted, not_wanted).",
       details=("artist: the room's id of the artist (from music.list or "
                "music.add).",
                "The state here does not look at downloads; music.status "
                "does. \"duration\" is how long the album runs, by the "
                "room's music database (\"1 h 45 min\"; left out when it "
                "names none). For files that are there the Listen room "
                "knows it from the files themselves (listen.find)."),
       keys=("artist",)),
    Op("music.list", _list, '\'{"q": "word"}\'',
       "The artists of the room, by name, with their album count and "
       "tracks \"have/total\".",
       details=("q: only names containing this.",
                "\"albums\" counts the albums of the artist whose track "
                "list the room has read, wanted or not (music.albums shows "
                "each with its state). It says nothing about what is wanted.",
                "\"tracks\" is have/total: have counts the tracks that have "
                "a file, total those and the tracks of wanted albums that "
                "are out already. An artist with tracks 0/0 has no file, "
                "and no track the room has read of it is wanted (an album "
                "whose tracks it has not read, or that is not out yet, can "
                "still be wanted: music.albums shows that).",
                "An album comes in editions of different lengths (16 "
                "tracks, or 31 with a second disc). Until its files are in, "
                "the room counts the edition it has picked for now; it goes "
                "over to the edition the downloaded files match, so a total "
                "can change at the import. music.status says so for such "
                "an album in \"tracks_note\"."),
       keys=("q",)),
    Op("music.status", _status, '\'{"album": 31}\'',
       "Where one album stands: have, partly, downloading (percent, time "
       "left), stuck (with the reasons), wanted and so on.",
       details=("album: the room's id of the album (from music.add or "
                "music.albums).", STATES,
                "\"downloads\" lists what is on its way (a row with \"seen\" "
                "was found in the download client itself while the room's own "
                "list had lost it; \"job\" or \"torrent\" is the row's handle "
                "for the errands of its download client), \"history\" the "
                "last events, \"lost\" a grab that came to nothing without a "
                "failure. \"profile\" is the artist's quality profile, "
                "\"duration\" how long the album runs by the room's music "
                "database. Times are UTC."),
       keys=("album",)),
    Op("music.wait", _wait, '\'{"album": 31}\'',
       "One check of an album's fetch: it comes back when the album is "
       "there or needs a decision, when nothing has moved for too long, or "
       "when this check's time is over, and says in \"check\" what to do "
       "next.",
       details=(tally.TEN,
                "check.verdict: done (run the hint's command), fine (run "
                "the same wait again), slow, stalled or trouble (take the "
                "step check.what_now and the hint name), hold (not out "
                "yet), exhausted (stop; check.what_now names the next way, "
                "the tube room, or says to report).",
                "minutes: 1 to 9, only when a check of another length is "
                "wanted. No shell loop and no sleep is needed. Waits that "
                "run at the same moment are one check: a troubled check "
                "asked again within half a minute, with nothing tried in "
                "between, is not counted a second time."),
       keys=("album", "minutes")),
    Op("music.queue", _queue, "",
       "Every download the room has on its way, with the album, the "
       "artist, state and problems."),
    Op("music.releases", _releases, '\'{"album": 31}\'',
       "What the indexers offer for an album right now (a live search; it "
       "can take a minute or two): the room's own choice first.",
       details=("Each row has a handle in \"release\" for music.grab; "
                "\"ok\": false with \"why_not\" marks those the room would "
                "not take by itself.",
                "disk_free is the room left on the disk: the house pauses "
                "downloads " + shape.PAUSES + ", and a Usenet download needs "
                "about twice its size while it is unpacked.",
                "\"found\" counts every row the indexers gave, \"shown\" the "
                "ones listed when that is fewer, \"unreadable\" the rows "
                "whose names the room could not read (one may be this album "
                "all the same) and \"other_titles\" the rows it matched to "
                "another title or to none (an indexer that cannot match a "
                "search answers with whatever is popular). Both stand last, "
                "and music.grab refuses them.",
                "replace: true lists them also for an album that is "
                "complete; music.replace then takes one in its place.",
                arr.VIA_HELP % {"room": ROOM}, arr.BEFORE_HELP),
       keys=("album", "replace", "via")),
    Op("music.grab", _grab, '\'{"release": "r-k3v9x2ab", "album": 31}\'',
       "Download exactly this release (a handle from music.releases, valid "
       "for half an hour).",
       details=("album: the album's id may be given too; the release must "
                "then be one listed for that album.",
                "Refused while the album is complete, while a download of it "
                "is in the list already (music.stop ends that one first), "
                "while the room's own search for it runs (it may take a "
                "release itself), "
                "for a release the disk cannot hold, and when the fetch's "
                "budget of five tries is spent (a stop does not buy a new "
                "one)."),
       keys=("release", "album")),
    Op("music.retry", _retry, '\'{"album": 31}\'',
       "Help an album along: a stuck download is dropped and its release "
       "blocklisted, then the room searches again.",
       details=("With nothing on its way it only starts a search (not while "
                "the download client still holds a download of it). A stuck "
                "download of an album that is complete, or that the room "
                "does not look for, is dropped without a search: a retry "
                "never wants anything again (music.add does).",
                "force: true also drops a download that is not marked stuck "
                "(when a check of music.wait says stalled).",
                "For an album in the state empty it asks the room's music "
                "database for the tracks once more and searches when they "
                "are there; that is done twice for an album.",
                "Every retry counts against the fetch's budget of five. "
                "When it is spent, and for two hours after a check said "
                "exhausted, the retry is refused before anything is sent, "
                "and the refusal names the next way."),
       keys=("album", "force")),
    Op("music.stop", musicstop.stop, '\'{"album": 31}\'',
       "End the downloads of an album: they are taken out of the room's "
       "list and out of the download client with their data. Nothing is "
       "searched again and, without \"block\": true, nothing is blocklisted.",
       details=("unwant: true also tells the room to stop looking for the "
                "album (what is in the library stays; music.add wants it "
                "again) and cancels a search for it that is still queued. "
                "While the room still reads a new artist for the first "
                "time, it would want the album again when it has (its add "
                "named it): the stop waits for that, two minutes at most, "
                "and takes the want back once more; \"did\" says so, or "
                "that the room is still reading and what to do then.",
                arr.BLOCK_HELP % {"room": ROOM},
                "Without unwant the album stays wanted and the room takes a "
                "newly posted release by itself. No file of the library is "
                "touched. The answer is the album's status with \"did\", "
                "which says for each download what became of its data (it "
                "goes with the download; a Usenet job the client finished "
                "in the very minute of the stop leaves its files)."),
       keys=("album", "unwant", "block")),
    Op("music.profiles", _profiles, "",
       "The room's quality profiles by name and the one the house uses."),
]
