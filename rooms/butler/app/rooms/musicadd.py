# rooms/butler/app/rooms/musicadd.py — music.add: want an album, or add an
# artist, in the music room (Lidarr). Part of rooms/music.py, which lists
# the errand; nothing registers this module.
#
# An album is added the way the room's own page adds one: the album itself
# is handed to the room, with its artist when the room does not have that
# one yet. It does not depend on the artist's album list, so a single, an
# EP or a live record (which the house's metadata profile leaves out of an
# artist's list) is added like any album. The room then reads the album's
# tracks from its music database in the background; settle() waits for
# that, for at most a minute, and only then starts the search. The search
# is always started here and never left to the room, so no search is
# pending in the room for an album that is unwanted later.
#
# An artist that only comes along with an album arrives with that album
# and nothing else: it gets the room's own metadata profile "None" (ALONE),
# under which the room lists what was added one by one and does not read
# the artist's catalogue. Under the house's profile the room reads every
# album of the artist one by one before the one that is wanted has its
# tracks: for an artist with thousands of albums (a composer, a label)
# that is "loading" for a long time, and a list of albums longer than the
# butler can take in. An artist that is added as an artist
# gets the house's profile, and one that had come along with an album is
# moved to it then (_open), so that its albums can be listed and wanted.
#
# An add ends in a real state (searching, downloading, have ...), or in one
# of two that say the room could not finish, each with a "check" block that
# counts the calls (core/tally.py, repeat): "no_database" (the room's music
# database does not answer) and "loading" (the room has the album, or the
# artist, and is still reading). The third such call, or one two and a half
# minutes after the first, is told to stop: the check then names the next
# way to fetch music and the command that takes out what the add left in
# the room. "empty" and "no_albums" say the room is not reading any more
# and got nothing: waiting cannot change that, so they carry a hint and no
# check.

import json
import re

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import arr
from rooms import musicparts as parts
from rooms.musicaddwords import (
    ADDED_BARE, ALONE_NOTE, COUNTED, LEFT_ALBUM, LEFT_ARTIST, LEFT_ONE,
    LEFT_SOMEWHERE, NONE_WANTED, NOTHING_MORE, NOTHING_YET, NO_ALBUMS, OPENED,
    SHUT_AGAIN, STAYS, STAYS_OPEN, STILL_LISTING, STILL_READING, TAKE_OUT, THEN,
    TOO_MANY, UNCHANGED)

ROOM = parts.ROOM
STORE = parts.STORE
KIND = parts.KIND
MAX_ID = 10 ** 9
SEARCH_CHUNK = 100                      # album ids per AlbumSearch
LOAD_EVERY = 3.0                        # looks at an album the room is reading
LOAD_MAX = 60.0                         # for at most this long in one call
LOAD_GRACE = 9.0                        # the room may take this long to begin reading
ALONE, HOUSE = "None", "Standard"       # metadata profiles: the room's own, the house's
MBID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
VARIOUS = "89ad4ac3-39f7-470e-963a-56509c546377"   # the "Various Artists" id
OPEN = "opened:%d"                      # the tally's name for an artist the butler opened


def _opened(app, artist_id):
    """True for three days after the butler opened the artist (_open), until
    it is set back. That the list could be read ends no opening: the room
    ends a reading that failed as "completed" like one that brought every
    album, and an artist's row does not say when it was last read, so "no
    reading is queued or running" is no proof."""
    mark = app.tally.peek(ROOM, OPEN % artist_id)
    return mark is not None and app.clock() - mark.started < tally.FORGET


def albums_of(app, artist_id, left=UNCHANGED, look=False):
    """The room's list of an artist's albums. The room gives it only whole,
    and for an artist with thousands of albums it is longer than the butler
    can take in (core/reach.py: CAP): that is refused with the way that
    works without the list, and `left` says what the errand has changed by
    then. An artist the butler itself opened (_opened: by this call or by
    one before it) is set back first, and the refusal says that instead. Not
    with `look`: that is for a first call which says "nothing was done yet"
    and keeps no sentence of the refusal (music.set counts with this list,
    and its first call must not set the artist back without a word). Such
    a call changes nothing in the room."""
    try:
        rows = STORE.get(app, "/album", {"artistId": artist_id}, timeout=60.0)
    except Refused as refused:
        if refused.error != "too_big":
            raise
        if not look and _opened(app, artist_id):
            left = _shut(app, artist_id)
        counts = clientmod.as_dict((_artist(app, artist_id) or {}).get("statistics"))
        bare = type(counts.get("trackFileCount")) is int and counts["trackFileCount"] == 0
        raise Refused("too_big", TOO_MANY % {"left": left} + (
            TAKE_OUT % artist_id if bare else ""), refused.status) from None
    return [row for row in clientmod.as_list(rows) if type(row.get("id")) is int]


def search(app, ids):
    for start in range(0, len(ids), SEARCH_CHUNK):
        arr.command(STORE, app, {"name": "AlbumSearch",
                                 "albumIds": ids[start:start + SEARCH_CHUNK]})


def in_library(app, path, query):
    rows = clientmod.as_list(STORE.get(app, path, query))
    return rows[0] if rows and type(rows[0].get("id")) is int else None


def settle(app, ident, fresh=False, at_most=LOAD_MAX, seek=True):
    """An album that is in the room, made ready: wait while the room reads
    its tracks (at most `at_most` seconds), then make sure it is wanted,
    and searched for when nothing of it is there (not with `seek` false:
    the caller picks a release by hand). Its status: "loading"
    when the room is still reading, "empty" when it read no track (neither
    is searched). `fresh` says the album was handed to the room a moment
    ago: the room may not have begun to read, so that it knows no track is
    believed only after LOAD_GRACE seconds."""
    started = app.clock()
    while True:
        found = parts.album(app, ident)
        view = parts.status(app, found)
        waited = app.clock() - started
        loading = view["state"] == "loading"
        early = fresh and parts.unloaded(found) and waited < LOAD_GRACE
        if not early and not (loading and waited < at_most):
            break
        app.sleep(LOAD_EVERY)
    if loading:
        return view
    parts.wake(app, clientmod.as_dict(found.get("artist")), found.get("artistId"))
    if not found.get("monitored"):
        parts.monitor(app, [ident])
        view = parts.status(app, parts.album(app, ident))
    if view["state"] == "wanted" and seek:
        search(app, [ident])
        arr.searched(view)
    return view if seek else arr.unsearched(view, ROOM)


def _artist(app, artist_id):
    """The room's artist with that id, None when it has none, does not
    say, or answers another one."""
    try:
        client = STORE.client(app)
        answer = client.request("GET", STORE.api + "/artist/%d" % artist_id,
                                also=(404,))
        found = clientmod.as_dict(client.value(answer)) if answer.status != 404 else {}
    except Refused:
        return None
    return found if found.get("id") == artist_id else None


def half(app, artist, album_id=None):
    """True for an artist an add may have left behind. `artist` is the
    room's artist as it gave it. Two things must hold: the room's own
    count says it has no file of the artist (trackFileCount, the whole
    number 0), and the artist's album list has no album that is wanted but
    the one named, and none that has a file. (The artist's "albumCount" is
    no help: it counts the albums whose tracks the room has read, wanted
    or not.) An artist with a file, or with another wanted album, is the
    user's. Whatever is not known makes it not half, and such an artist is
    never named for a delete: no artist, no count, a list the room refuses
    or the butler does not understand, a "monitored" that is neither true
    nor false. The room is asked for that one list here: call this only at
    the end of a fetch."""
    stats = artist.get("statistics") if isinstance(artist, dict) else None
    ident = artist.get("id") if isinstance(artist, dict) else None
    if (type(ident) is not int or not isinstance(stats, dict)
            or type(stats.get("trackFileCount")) is not int
            or stats["trackFileCount"] != 0):
        return False
    try:
        rows = parts.listed(STORE.get(app, "/album", {"artistId": ident},
                                      timeout=60.0))
    except Refused:
        return False
    for row in rows:
        wanted, counts = row.get("monitored"), row.get("statistics")
        if not isinstance(wanted, bool) or (wanted and row["id"] != album_id):
            return False
        # an album the room has read no track of may come without counts
        if counts is not None and (
                not isinstance(counts, dict)
                or type(counts.get("trackFileCount")) is not int
                or counts["trackFileCount"] != 0):
            return False
    return True


def half_added(app, artist_id, album_id=None):
    """half() for the artist with that id, asked from the room."""
    return bool(artist_id) and half(app, _artist(app, artist_id), album_id)


def left_behind(app, artist, album_id=None):
    """One sentence for the end of an add that came to nothing: the command
    that takes what it left in the room out again. `artist` is the room's
    artist as it gave it (None: not known), `album_id` the album the add
    put in. Only an artist that half() holds for is named. A file the
    room does not list may still lie in that artist's folder: the sentence
    says how the folder is kept, and the delete's own first call counts
    what the folder holds."""
    if half(app, artist, album_id):
        return LEFT_ARTIST % (artist["id"], artist["id"])
    if album_id:
        return LEFT_ALBUM % album_id
    known = isinstance(artist, dict) and type(artist.get("id")) is int
    return "" if known else LEFT_SOMEWHERE


def leftover(app, found):
    """What the end of an album's fetch adds to its sentence (an exhausted
    check of music.wait, a retry that is refused): the command that takes
    out what was added only for this try, by what the room really holds.
    The artist is named only when half() holds for it, else the album
    alone."""
    ident, artist_id = found.get("id"), shape.whole(found.get("artistId"))
    if half_added(app, artist_id, ident):
        return LEFT_ARTIST % (artist_id, artist_id) + STAYS
    return LEFT_ONE % (ident, ident) + STAYS


def may_try(app, found):
    """Refused when nothing more is tried for an album: its fetch has
    spent its budget (core/tally.py), or, for an album the room knows no
    track of, the database was asked again parts.RELOADS times already. An
    errand that tries once more calls this before it sends anything."""
    ident = found.get("id")
    if not (parts.unloaded(found) and found.get("monitored")):
        return app.tally.may(ROOM, parts.key(ident))
    try:
        app.tally.may(ROOM, parts.key(ident), budget=parts.RELOADS)
    except Refused as refused:
        raise Refused(refused.error, refused.sentence + leftover(app, found),
                      refused.status) from None


def followed(ctx, ident, added, fresh=False):
    """The answer of an add for an album the room has: its status once it
    is settled, and its fetch in the tally."""
    app = ctx.app
    if not added and not parts.complete(parts.album(app, ident)):
        # wanting it again is one more try: a fetch that has spent its
        # budget is not searched anew by an add
        app.tally.may(ROOM, parts.key(ident))
    over = parts.given_up(app, parts.key(ident))
    seek = ctx.args.flag("search", True)
    view = settle(app, ident, fresh, 0.0 if over else LOAD_MAX, seek)
    view["added"] = added
    if view["state"] == "loading":
        def more():
            artist_id = shape.whole(parts.album(app, ident).get("artistId"))
            return left_behind(app, _artist(app, artist_id) if artist_id
                               else None, ident)

        view["check"] = parts.ended(tally.repeat(
            ctx, parts.key(ident), "loading", parts.again(ident),
            patience=parts.ASK_PATIENCE, most=parts.ASK_MOST, kind=KIND,
            says=parts.told(STILL_READING % (ident, json.dumps(
                {"album": ident} if seek else {"album": ident, "search": False}),
                THEN[seek]))), more)
        app.tally.own_way(ROOM, parts.key(ident), not seek)
        return view
    if view["state"] == "have":
        return view
    app.tally.begin(ROOM, parts.key(ident), parts.again(ident), KIND, view)
    app.tally.own_way(ROOM, parts.key(ident), not seek)
    return arr.disk_note(STORE, app, view)


def _no_various(artist):
    name = (shape.clean(artist.get("artistName"), 120) or "").lower()
    if name == "various artists" or artist.get("foreignArtistId") == VARIOUS:
        raise Refused("various_artists", "Compilations by various artists "
                      "cannot be added to the music room.")


def listing(app, alone=False):
    """The id of the metadata profile a new artist gets: the house's, or
    with `alone` the room's own that lists no album by itself (the top of
    this file), when the room has one of that name."""
    for ident, name in arr.profiles(STORE, app, "/metadataprofile") if alone else ():
        if name == ALONE:
            return ident
    return arr.profile_id(STORE, app, None, path="/metadataprofile", default=HOUSE)


def is_alone(app, artist):
    """True for an artist of the room that lists only the albums added one
    by one (it came along with an album)."""
    held = artist.get("metadataProfileId")
    return type(held) is int and held == listing(app, True) != listing(app)


def _open(app, artist):
    """An artist that came along with an album, now asked for as an artist:
    it gets the house's profile and the room reads its albums anew. True
    when that was done. The butler writes down that it did (OPEN, in the
    tally's file, out of `butler pending`'s sight), for three days from
    this opening or until the artist is set back (_opened): the call that
    opens need not be the one that finds the list too long (an artist
    opened by an add that reads no list, or whose reading takes longer
    than the add, would else stay open for good)."""
    if not is_alone(app, artist):
        return False
    STORE.put(app, "/artist/editor", {"artistIds": [artist["id"]],
                                      "metadataProfileId": listing(app)})
    arr.command(STORE, app, {"name": "RefreshArtist", "artistId": artist["id"],
                             "artistIds": [artist["id"]]})
    app.tally.close(ROOM, OPEN % artist["id"])  # a previous opening's days are not this one's
    app.tally.fetch(ROOM, OPEN % artist["id"])
    app.tally.save()
    return True


def _shut(app, artist_id):
    """An artist the butler opened (_open) lists more albums than it can
    read: it gets the room's own profile back, which lists only the albums
    added one by one, and the room reads it anew (it then drops what the
    opening brought, and keeps an album that was added by hand or has a
    file). The sentence for the refusal. A room that does not take it
    leaves the artist written down as opened: the next call that meets the
    list tries again."""
    try:
        STORE.put(app, "/artist/editor", {"artistIds": [artist_id],
                                          "metadataProfileId": listing(app, True)})
        arr.command(STORE, app, {"name": "RefreshArtist", "artistId": artist_id,
                                 "artistIds": [artist_id]})
    except Refused:
        return STAYS_OPEN
    app.tally.close(ROOM, OPEN % artist_id)
    return SHUT_AGAIN


def _artist_body(app, artist, profile, wanted=(), known=None):
    """A lookup's artist with the house's settings and nothing wanted but
    the albums named in `wanted` (their ids in the music database): with
    them the artist only comes along, and lists nothing else (listing). An
    artist the room has (`known`) keeps its own profiles."""
    known = known or {}
    quality, metadata = known.get("qualityProfileId"), known.get("metadataProfileId")
    options = {"monitor": "none", "searchForMissingAlbums": False}
    if wanted:
        options["albumsToMonitor"] = list(wanted)
    body = dict(artist)
    body.pop("path", None)                  # the room makes the folder's name itself
    body.update({
        "qualityProfileId": quality if type(quality) is int
        else arr.profile_id(STORE, app, profile),
        "metadataProfileId": metadata if type(metadata) is int
        else listing(app, bool(wanted)),
        "rootFolderPath": arr.root_folder(STORE, app)["path"],
        "monitored": True, "monitorNewItems": "none", "addOptions": options})
    return body


def _pick(rows, name, mbid):
    for row in rows:
        if row.get(name) == mbid:
            return row
    raise Refused("unknown", "The room's music database knows nothing with "
                  "that id; `butler music.find` gives the ids.", 404)


def _mbid(ctx, name):
    value = ctx.args.text(name, 36).lower()
    if not MBID.fullmatch(value):
        raise Refused("bad_args", "“%s” of music.add must be an id from "
                      "music.find (8-4-4-4-12 hex digits); see `butler help "
                      "music.add`." % name)
    return value


def _add_album(ctx, mbid, profile):
    app = ctx.app
    have = in_library(app, "/album", {"foreignAlbumId": mbid})
    if have:
        return followed(ctx, have["id"], False)
    rows, status = parts.ask(app, "/album/lookup", {"term": "lidarr:" + mbid})
    if rows is None:
        return parts.no_database(ctx, status, LEFT_SOMEWHERE)
    found = _pick(rows, "foreignAlbumId", mbid)
    artist = clientmod.as_dict(found.get("artist"))
    _no_various(artist)
    artist_mbid = str(artist.get("foreignArtistId") or "").lower()
    if not MBID.fullmatch(artist_mbid):
        raise clientmod.refusal("bad_answer", ROOM)
    known = in_library(app, "/artist", {"mbId": artist_mbid})
    body = dict(found)
    body.update({"monitored": True, "addOptions": {"searchForNewAlbum": False},
                 "artist": _artist_body(app, artist, profile, [mbid], known)})
    made, status = parts.send(app, "/album", body)
    if made is None:
        now = in_library(app, "/artist", {"mbId": artist_mbid})
        return parts.no_database(ctx, status, lambda: left_behind(app, now))
    parts.answered(app)
    return followed(ctx, made["id"], True, fresh=True)


def _albums_when_read(app, artist_id, fresh, at_most, opened=None):
    """(the artist's albums, True when the room is still reading them),
    after waiting for the reading for at most `at_most` seconds. `fresh`:
    the artist was added a moment ago, so that it lists no album is
    believed only after LOAD_GRACE seconds; `opened` (the artist _open
    opened): it was told a moment ago to read all its albums, so the few
    it lists are not believed to be all before that either (a list that
    is too long sets it back: albums_of)."""
    started = app.clock()
    while True:
        rows = albums_of(app, artist_id, ADDED_BARE % artist_id if fresh else NONE_WANTED)
        loading = parts.loads(app, None, artist_id)
        waited = app.clock() - started
        early = (opened or fresh and not rows) and not loading and waited < LOAD_GRACE
        if not early and not (loading and waited < at_most):
            return rows, loading
        app.sleep(LOAD_EVERY)


def _add_artist(ctx, mbid, albums, profile):
    app = ctx.app
    artist = in_library(app, "/artist", {"mbId": mbid})
    added = artist is None
    if added:
        rows, status = parts.ask(app, "/artist/lookup", {"term": "lidarr:" + mbid})
        if rows is None:
            return parts.no_database(ctx, status, LEFT_SOMEWHERE)
        found = _pick(rows, "foreignArtistId", mbid)
        _no_various(found)
        artist, status = parts.send(app, "/artist", _artist_body(app, found, profile))
        if artist is None:
            return parts.no_database(ctx, status, LEFT_SOMEWHERE)
        parts.answered(app)
    ident = artist["id"]
    opened = not added and _open(app, artist)
    out = {"id": ident, "added": added,
           "name": shape.clean(artist.get("artistName"), 120) or ""}
    if opened:
        out["did"] = [OPENED]
    if albums == "none":                # an artist the room had may have wanted albums
        out["note"] = NOTHING_YET if added else NOTHING_MORE
        return out
    name = "artist:%d" % ident
    rows, loading = _albums_when_read(
        app, ident, added, 0.0 if parts.given_up(app, name) else LOAD_MAX,
        artist if opened else None)
    if loading:
        out["state"] = "loading"
        out["check"] = parts.ended(tally.repeat(
            ctx, name, "loading", "butler music.albums '{\"artist\": %d}'" % ident,
            patience=parts.ASK_PATIENCE, most=parts.ASK_MOST, kind=KIND,
            says=parts.told(STILL_LISTING % ident)),
            lambda: left_behind(app, _artist(app, ident)))
        return out
    app.tally.close(ROOM, name)
    if not rows:
        out.update({"state": "no_albums", "hint": NO_ALBUMS % ident})
        return out
    if albums == "latest":
        rows = [max(rows, key=lambda row: str(row.get("releaseDate") or ""))]
    ids = [row["id"] for row in rows]
    parts.monitor(app, ids)
    parts.wake(app, artist)
    seek = ctx.args.flag("search", True)
    # the way is said for every album that was wanted, with or without a
    # fetch of its own: a later grab or status of one keeps to it
    app.tally.own_way(ROOM, [parts.key(ident) for ident in ids], not seek)
    if seek:
        search(app, ids)
    out.update({"albums_wanted": len(ids), "state": "searching" if seek else "wanted"})
    if not seek:
        out["hint"] = arr.NOT_SEARCHED % {"room": ROOM}
    elif len(ids) == 1:
        out["album"] = ids[0]
        app.tally.begin(ROOM, parts.key(ids[0]), parts.again(ids[0]), KIND)
        out["hint"] = "Follow it with `%s`." % parts.again(ids[0])
    else:
        out["hint"] = ("`butler music.albums '{\"artist\": %d}'` lists them "
                       "with their state; `butler music.wait` with one "
                       "album's id follows that album." % ident)
    return arr.disk_note(STORE, app, out)


def add(ctx):
    if ctx.args.has("album") == ctx.args.has("artist"):
        raise Refused("bad_args", "music.add takes exactly one of “album” and "
                      "“artist”; see `butler help music.add`.")
    albums = ctx.args.choice("albums", ("none", "all", "latest"), None)
    profile = ctx.args.text("profile", 60, required=False) or None
    if ctx.args.has("artist"):
        return _add_artist(ctx, _mbid(ctx, "artist"), albums or "none", profile)
    if albums is not None:
        raise Refused("bad_args", "“albums” of music.add goes only with "
                      "“artist”; see `butler help music.add`.")
    if type(ctx.args.raw("album")) is int:          # the room's own album id
        return followed(ctx, ctx.args.whole("album", 1, MAX_ID), False)
    return _add_album(ctx, _mbid(ctx, "album"), profile)
