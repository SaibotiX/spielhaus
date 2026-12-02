# rooms/butler/app/rooms/musicdelete.py — music.delete: an album, or an
# artist with every album of it, leaves the music room (Lidarr). One of
# the care errands of rooms/musiccare.py, which lists it; nothing registers
# this module.
#
# Nothing that is deleted comes back (the house has no backup), so both
# deletes take the second look of core/sure.py, and three rules hold for
# every sentence of the first call:
# - What "would" says does not go is never sent. The room is told to
#   delete files only where "would" named files, or a folder with
#   everything in it, that go.
# - What is not known is never told as "nothing". A list the room answers
#   in a shape the butler does not understand is refused, and a folder that
#   could not be counted is warned of, never called empty.
# - With an artist the room deletes its whole folder, so what the folder
#   holds is shown, to the byte, and is part of what the handle is good
#   for (a file moved in or swapped afterwards makes it stale). A folder
#   that holds files the room does not list (a song the tube room fetched
#   and the Files room moved in) is warned of, and "keep_folder" takes the
#   artist out of the room and leaves the folder: a handle is good for one
#   of the two choices only.
# Once the room took a delete, nothing turns the answer into a refusal.

from core import client as clientmod
from core import shape, sure, tally
from core.opkit import Refused

from rooms import arr, arrcare, keepers
from rooms import musicadd as adding
from rooms import musicparts as parts

ROOM = parts.ROOM
STORE = parts.STORE
# how the files errands learn whether a folder under music/ is an artist here
keepers.LISTED["music"] = keepers.lister(STORE, "/artist", "artistName")
MAX_ID = adding.MAX_ID
SLOW = 120.0                            # an artist's delete: the room takes its albums out one by one
LEFT_WAIT, LEFT_EVERY = 60.0, 5.0       # after that: is the artist gone all the same?
LISTEN = ("The Listen room notices at its next scan (`butler listen.scan` "
          "starts one). It cannot delete files itself.")
KEPT = ("The artist's folder was not touched: what lies in it stays there "
        "and the Listen room goes on playing it. The music room no longer "
        "lists it.")
ALBUMS = "%d listed (music.albums shows them), %d of them wanted"
KEEPS = ("With \"keep_folder\": true the artist leaves the room and the "
         "folder stays with everything in it.")
NOT_LISTED = ("The room lists no file of this artist, but its folder holds "
              "%s that the room does not list (for instance a song moved in "
              "from the tube room). Deleted like this, the folder goes with "
              "all of it. " + KEEPS)
MORE = ("The artist's folder holds %s, %d more than the room lists (for "
        "instance a song moved in from the tube room). Deleted like this, "
        "the folder goes with all of them. " + KEEPS)
GOES = (" A file the room does not list, for instance a song moved in "
        "from the tube room, would go with the folder. " + KEEPS)
UNSEEN = ("What the artist's folder holds could not be counted: the Files "
          "room could not be asked or does not show what is in it, or the "
          "folder is one the butler cannot count (too big, hidden, or not a "
          "plain folder inside a library folder)." + GOES)
NO_PATH = ("What would go with the artist's folder could not be counted: "
           "the room names no folder inside the library for this artist."
           + GOES)
# An artist with thousands of albums (a composer, a label): the room gives
# its albums only as one list, whole, and that list is longer than the
# butler can take in (core/reach.py: CAP). The delete does not need it: the
# room's own count stands for the list, and the files, the folder and the
# downloads are asked for as always. Asking for that list is not even
# tried: an answer that large can take the butler down, and every errand
# in flight with it.
MANY = "more than the butler can list%s, how many of them wanted is not known"
COUNTED = " (the room counts %d)"
HALF = ("The room wants no album of this artist now and has no file of "
        "it. If the artist was added only for this try, `butler music.delete "
        "'{\"artist\": %d}'` takes it out too (two calls). ")


def _count(number, word):
    """"1 file", "3 files"."""
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def files(app, params, item=None):
    """(the ids, the bytes together) of the track files of an album
    ({"albumId": 31}) or an artist ({"artistId": 4}). `item` is that
    album or artist as the room gave it: when its own count says it has
    files and the list names none, the room's answer is refused."""
    rows = parts.listed(STORE.get(app, "/trackfile", params, timeout=60.0))
    if not rows and item is not None and parts.tracks(item)[0]:
        raise clientmod.refusal("bad_answer", ROOM)
    ids = [row["id"] for row in rows]
    return ids, sum(max(0, shape.whole(row.get("size"), 0)) for row in rows)


def one_album(ctx):
    app = ctx.app
    album = parts.album(app, ctx.args.whole("album", 1, MAX_ID))
    keep = ctx.args.flag("keep")
    ident, artist_id = album["id"], shape.whole(album.get("artistId"))
    rows = parts.queue_rows(app, album)
    ids, size = files(app, {"albumId": ident}, album)
    if keep and not ids and not rows:
        raise Refused("nothing", "This album has no file and no download to "
                      "delete; without \"keep\" the album itself leaves the "
                      "room.", 409)
    would = [sure.what(
        "album", parts.named(album), tracks="%d/%d" % parts.tracks(album),
        files=len(ids), size=shape.size(size) if ids else None,
        downloads=len(rows) or None,
        then=("its files are deleted; the album stays in the room, not wanted"
              if keep else
              ("the album leaves the room, and these files of it are deleted "
               "(what else lies in the artist's folder stays)" if ids else
               "the album leaves the room; it has no file, so no file is "
               "deleted (what lies in the artist's folder stays)")
              + "; the room may list it again, not wanted, when it next "
              "reads the artist's albums"))]

    def do():
        history = parts.history(app, album)
        did = arr.stop(STORE, app, rows, history) + arr.seeding(app, history)
        out = {"did": did, "note": LISTEN}
        if keep:
            # first not wanted: were the delete to fail, nothing is fetched anew
            if album.get("monitored"):
                parts.monitor(app, [ident], wanted=False)
            if ids:
                STORE.client(app).request(
                    "DELETE", STORE.api + "/trackfile/bulk",
                    data={"trackFileIds": ids}, timeout=120.0)
                did.append("deleted %d files" % len(ids))
            did.append("the album stays in the room, not wanted")
            app.tally.close(ROOM, parts.key(ident))
            return out
        # the room is told to delete files only when it listed some: what
        # "would" said does not go is never sent
        STORE.delete(app, "/album/%d" % ident, {
            "deleteFiles": "true" if ids else "false",
            "addImportListExclusion": "false"}, also=(404,))
        did.append("deleted: the album and its %s" % _count(len(ids), "file")
                   if ids else "deleted: the album (it had no file)")
        app.tally.close(ROOM, parts.key(ident))
        # the room took the delete: a look that fails now only leaves the
        # hint out. The artist is half-added when the room wants no album
        # of it any more and has no file of it (rooms/musicadd.py: half).
        try:
            if adding.half_added(app, artist_id):
                out["hint"] = HALF % artist_id + parts.KEEP_FOLDER
        except Refused:
            pass
        return out

    target = "album:%d:%s:%s:%d" % (ident, "keep" if keep else "all",
                                    tally.fingerprint([ids, size]), len(rows))
    return sure.confirm(ctx, target, would, do)


def _albums(app, ident):
    """The room's list of an artist's albums; None when that list is longer
    than the butler can take in (the top of this file: MANY)."""
    try:
        return parts.listed(STORE.get(app, "/album", {"artistId": ident},
                                      timeout=60.0))
    except Refused as refused:
        if refused.error != "too_big":
            raise
        return None


def _many(artist):
    """What "would" says of the albums of an artist whose list could not
    be read: the room's own count of them, when it gives one."""
    count = clientmod.as_dict(artist.get("statistics")).get("albumCount")
    return MANY % (COUNTED % count if type(count) is int and count > 0 else "")


def _followed(app, ident):
    """The ids of the albums of the artist `ident` whose fetch the butler
    follows, found without the artist's album list: each followed album is
    asked for by itself. One the room no longer has, or does not show, is
    left out: its fetch ends with its own next look."""
    found = []
    for key in app.tally.keys(ROOM, "album:"):
        number = key[len("album:"):]
        if not number.isdigit():
            continue
        try:
            album = parts.album(app, int(number))
        except Refused:
            continue
        if album.get("artistId") == ident:
            found.append(int(number))
    return found


def _left(app, ident):
    """After a delete the room did not answer in time: True when the
    artist has left the room, looked at every few seconds for a minute.
    The room takes an artist's albums out one by one before it answers,
    and with thousands of them that outlasts the butler's patience: "did
    not answer in time, one more try" would be the answer for an artist
    that is gone."""
    started = app.clock()
    while True:
        try:
            parts.artist(app, ident)
        except Refused as refused:
            if refused.error == "unknown":
                return True
        if app.clock() - started >= LEFT_WAIT:
            return False
        app.sleep(LEFT_EVERY)


def one_artist(ctx):
    app = ctx.app
    ident = ctx.args.whole("artist", 1, MAX_ID)
    if ctx.args.flag("keep"):
        raise Refused("bad_args", "“keep” of music.delete goes only with "
                      "“album”; see `butler help music.delete`.")
    keep = ctx.args.flag("keep_folder")
    artist = parts.artist(app, ident)
    albums = _albums(app, ident)        # None: more than one answer holds (MANY)
    rows = arr.queue_details(STORE, app, {"artistId": ident})
    ids, size = files(app, {"artistId": ident}, artist)
    # the room deletes the artist's whole folder, also what it does not
    # list; None: what it holds is not known, which is never "empty"
    path = artist.get("path")
    inside = arrcare.folder(app, path)
    held = inside["files"] if inside else 0
    # nothing of the library is there: the room lists no file of the artist
    # and the Files room shows nothing in its folder (or no such folder),
    # whether the room lists albums for it or not
    bare = (not ids and inside is not None
            and not held and not inside["folders"])
    # how many of the listed albums the room wants, by each album's own
    # word (the artist's "albumCount" counts the albums whose tracks the
    # room has read, wanted or not); a word that is no yes or no is refused
    if not all(isinstance(row.get("monitored"), bool) for row in albums or ()):
        raise clientmod.refusal("bad_answer", ROOM)
    wanted = sum(1 for row in albums or () if row["monitored"])
    its = ("its albums" if albums is None
           else "its %s" % _count(len(albums), "album") if albums else "")
    warning = None
    if keep:
        then = ("the artist leaves the room, with every album of it; its "
                "folder stays with everything in it and no file is deleted"
                + ("; the room no longer lists the %s it has of the artist"
                   % _count(len(ids), "file") if ids else ""))
    elif bare:
        then = ("the artist leaves the room%s; the room lists no file of it "
                "and the Files room shows nothing in its folder, so nothing "
                "of the library goes: the room is told to delete no file"
                % (", with every album the room lists for it" if albums is None
                   else ", with the %s the room lists for it"
                   % _count(len(albums), "album") if albums else ""))
    else:
        then = ("the artist leaves the room, with every album of it, and its "
                "folder is deleted with everything in it")
        if inside is None:
            warning = UNSEEN if isinstance(path, str) and path.startswith(
                arrcare.LIBRARY) else NO_PATH
        elif held > len(ids):
            warning = (MORE % (_count(held, "file"), held - len(ids)) if ids
                       else NOT_LISTED % _count(held, "file"))
    would = [sure.what(
        "artist", shape.clean(artist.get("artistName"), 120) or "an artist",
        albums=_many(artist) if albums is None
        else ALBUMS % (len(albums), wanted) if albums else "none",
        files=len(ids), size=shape.size(size) if ids else None, folder=inside,
        downloads=len(rows) or None, warning=warning, then=then)]

    def do():
        history = STORE.get(app, "/history/artist", {"artistId": ident})
        followed = [row["id"] for row in albums] if albums is not None else (
            _followed(app, ident))      # asked before the albums are gone
        did = arr.stop(STORE, app, rows, history) + arr.seeding(app, history)
        # files go only in the one branch whose "then" says the folder is
        # deleted: a folder that is empty as far as the Files room shows
        # (it lists no name that starts with a dot) is left as it is
        try:
            STORE.client(app).request(
                "DELETE", STORE.api + "/artist/%d" % ident,
                {"deleteFiles": "false" if keep or bare else "true",
                 "addImportListExclusion": "false"}, timeout=SLOW, also=(404,))
        except Refused as refused:
            if refused.error != "timeout" or not _left(app, ident):
                raise                   # not known to be done: core/sure.py says to look
        if keep:
            did.append("the artist%s left the room; its folder and everything "
                       "in it stays" % (" and " + its if its else ""))
        elif bare:
            did.append("deleted: the artist%s; it had no file, and nothing of "
                       "the library went" % (" and " + its if its else ""))
        else:
            did.append("deleted: the artist, its albums and its folder")
        for album in followed:
            app.tally.close(ROOM, parts.key(album))
        app.tally.close(ROOM, "artist:%d" % ident)
        return {"did": did, "note": KEPT if keep else LISTEN}

    # the choice is part of what the handle is good for: one given for the
    # delete with the folder never carries out the one that keeps it, nor
    # the other way round. What the folder holds is pinned only when it goes.
    target = "artist:%d:%s:%s:%s:%d:%s" % (
        ident, "keep_folder" if keep else "all",
        "many" if albums is None else len(albums),
        tally.fingerprint([ids, size]), len(rows), "" if keep else inside)
    return sure.confirm(ctx, target, would, do)
