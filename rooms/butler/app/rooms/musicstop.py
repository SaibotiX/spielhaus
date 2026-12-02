# rooms/butler/app/rooms/musicstop.py — music.stop: end the downloads of an
# album, and with "unwant" tell the room to stop looking for it. Its help
# is in rooms/music.py. Nothing here deletes a file of the library, and
# only "block": true blocklists a release.
#
# What it holds to: an unwant must stay. The room keeps the options of an
# add until it has read a new artist for the first time, and then it wants
# the albums those options name, whatever was unwanted meanwhile: an album
# that is stopped and unwanted while its artist is still being read stands
# wanted again once the reading ends, and nothing says so. Changing
# those options while the room reads does not help (it writes the artist
# back as it was when the reading began). So a stop with "unwant" waits for
# the reading to end, two minutes at most, and takes the want back once
# more; when the room still reads after that, "did" says what will happen
# and what to do then.

from core import shape, tally
from core.opkit import Refused

from rooms import arr, arrcare
from rooms import musicparts as parts

ROOM, STORE = parts.ROOM, parts.STORE
MAX_ID = 10 ** 9
NAMED_WAIT = 120.0                      # how long a stop waits for the reading of a new artist
NAMED_EVERY = 5.0
WANTED_AGAIN = ("the room wanted it again when it had read the artist for "
                "the first time (its add named this album): unwanted once "
                "more, and now that stays")
STILL_NAMED = ("the room is still reading the artist after %s, and when it "
               "has, it will want this album again (its add named it): run "
               "this stop with \"unwant\" once more when `butler music.status` "
               "no longer says loading; if the artist came only for this "
               "album, `butler music.delete '{\"artist\": %d}'` takes both out")


def _named(app, artist_id, foreign):
    """True while the room still keeps an add's options for the artist and
    they name this album: it wants what they name once it has read the
    artist. A room that cannot be asked keeps nobody waiting."""
    try:
        options = parts.artist(app, artist_id).get("addOptions")
    except Refused:
        return False
    named = options.get("albumsToMonitor") if isinstance(options, dict) else None
    return isinstance(named, list) and foreign in named


def _outlast(app, artist_id, foreign):
    """Wait until the room no longer keeps add options that name the album,
    NAMED_WAIT seconds at most: "none" when it kept none (the usual case:
    nothing is waited for), "ended" when they went meanwhile (the room has
    wanted what they named), "still" when they are still there."""
    if (type(artist_id) is not int or not isinstance(foreign, str)
            or not _named(app, artist_id, foreign)):
        return "none"
    started = app.clock()
    while app.clock() - started < NAMED_WAIT:
        app.sleep(NAMED_EVERY)
        if not _named(app, artist_id, foreign):
            return "ended"
    return "still"


def stop(ctx):
    app = ctx.app
    album = parts.album(app, ctx.args.whole("album", 1, MAX_ID))
    unwant = ctx.args.flag("unwant")
    ident, artist_id = album["id"], shape.whole(album.get("artistId"))
    did = arr.stop(STORE, app, parts.queue_rows(app, album),
                   None if parts.complete(album) else parts.history(app, album),
                   ctx.args.flag("block"))
    if unwant and album.get("monitored"):
        parts.monitor(app, [ident], wanted=False)
        did.append("no longer wanted: the room stops looking for it")
    if unwant:
        # only a search for this album alone is cancelled: one that covers
        # other albums too is theirs as well
        def alone(name, body):
            return name == "AlbumSearch" and body.get("albumIds") == [ident]

        cancelled, running = arrcare.cancel(STORE, app, alone)
        did += ["a queued search was cancelled"] * bool(cancelled)
        match = parts.is_search(ident, artist_id)
        if running or any(match(name, body) and not alone(name, body)
                          for name, body in parts.busy(app)):
            did.append(arrcare.RUNNING)
        named = _outlast(app, artist_id, album.get("foreignAlbumId"))
        if named == "ended" and parts.album(app, ident).get("monitored"):
            parts.monitor(app, [ident], wanted=False)
            did.append(WANTED_AGAIN)
        elif named == "still":
            did.append(STILL_NAMED % (tally.span(NAMED_WAIT), artist_id))
    app.tally.close(ROOM, parts.key(ident))
    if not did:
        did = ["nothing: no download of this album is in the room's list"
               + (" and it was not wanted" if unwant else "")]
    view = parts.status(app, parts.album(app, ident))
    view["did"] = did
    return view
