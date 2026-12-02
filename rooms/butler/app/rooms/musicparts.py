# rooms/butler/app/rooms/musicparts.py — the parts of the music room
# (rooms/music.py, musicadd.py, musiccare.py) that more than one errand
# uses: the store, an album's name in the butler's tally, how many tracks an
# album has, its year, its downloads and history, what the room is busy
# with, and status(), which says where one album stands. Only helpers: no
# errand lives here and nothing registers this module. It only reads, but
# for monitor(), which sets albums wanted or not wanted, and send(), which
# hands the room something to add.
#
# The room looks every artist and album up in a music database on the
# internet and reads an album's tracks from there in the background, after
# the album was added. Two states say where that stands: "loading" (the
# room is reading right now: a command for it is in the room's own list)
# and "empty" (it is not reading and knows no track: the database gave
# none). While the database does not answer at all, the room answers a
# server error to every lookup; ask() and send() see that, and
# no_database() makes the answer that counts such calls instead of asking
# for them without end.

import json
import re

from core import client as clientmod
from core import shape, tally

from rooms import arr

ROOM = "music"
STORE = arr.Store(ROOM, "/api/v1", "MUSIC_API_KEY", "Standard")
KIND = "music"                          # what this room fetches (core/ways.py)
MONITOR_CHUNK = 500
DOWN = (500, 502, 503, 504)             # the room's answer while its database is away
DATABASE = "database"                   # the tally's name for "the database is away"
ASK_MOST = 3                            # calls an errand may be told to make once more
ASK_PATIENCE = 150.0                    # and the seconds since the first of them
RELOADS = 2                             # times the database is asked again for an album's tracks

WANTED = ("`butler music.retry` makes the room search again and take what it "
          "accepts; `music.releases` shows what the indexers offer (pick one "
          "with `music.grab`). By itself the room only takes a release that is "
          "newly posted.")
HINTS = {
    "stuck": "`butler music.retry` drops the stuck download, blocklists "
             "that release and searches again.",
    "waiting": "A torrent is held back for up to an hour in case a Usenet "
               "release appears; it starts by itself after that. When the "
               "user is waiting, `butler music.hurry` starts it now.",
    "wanted": "Nothing is on its way. " + WANTED,
    "partly": "Nothing is on its way. Some tracks are missing. " + WANTED,
    "not_released": "The album is not out yet; the room takes it once it is.",
    "not_wanted": arr.NOT_WANTED % (ROOM, "Listen", ROOM),
    "empty": "The room has this album but no track list for it: its music "
             "database gave none, so nothing found for it could be put into "
             "the library. `butler music.retry` asks the database once more "
             "and searches when the tracks are there. It does that twice "
             "for an album; a third retry is refused and names the next "
             "way.",
}
IMPORT_FIRST = ("The download is finished and only the room's import of it "
                "failed (\"problems\" says why): `butler music.import` lists "
                "its files and puts them into the library by hand, without a "
                "new download. Only when that shows nothing usable, `butler "
                "music.retry` drops the download, blocklists that release "
                "and searches again.")
STUCK_UNWANTED = ("A download of this album is stuck, and the room does not "
                  "look for the album any more: `butler music.stop` takes "
                  "the download out (`butler music.retry` also blocklists "
                  "its release). Neither searches: `butler music.add` wants "
                  "the album again.")
LOADING = ("The room is reading this album's tracks from its music database "
           "and nothing can be searched before it has them. Follow it with "
           "`%s`.")
# ... and one that is not wanted (stopped with "unwant" while it was read):
# there is nothing to follow
LOADING_UNWANTED = ("The room is still reading this album's tracks from its "
                    "music database, and the album is not wanted: nothing is "
                    "fetched when the tracks are there, and there is nothing "
                    "to wait for. `butler music.add` with the album's number "
                    "wants it again; `butler music.delete` takes it out of "
                    "the room.")
# An artist's delete takes its folder along. The tube way ends with a file
# moved into exactly that folder, so every sentence that names the delete
# of an artist an add left behind carries this one too. Which sentence an
# album's fetch ends with is decided by what the room holds of its artist
# (rooms/musicadd.py: leftover): an artist the room has files of is the
# user's and is never named for a delete.
KEEP_FOLDER = ("An artist's folder goes with the artist. Once a file was "
               "moved into that folder (a song the tube room fetched), take "
               "the artist out only with \"keep_folder\": true: it then "
               "leaves the room and the folder stays with everything in it.")
SAYS = dict(arr.SAYS)                   # the sentences of a check (core/tally.py)
SAYS.update({
    "stalled:loading": "The room's music database has not given this album's "
                       "tracks. `butler music.health` shows what the room "
                       "itself reports; `butler music.retry` asks the "
                       "database once more, and starts the room's own search "
                       "when the tracks are there. For an album that was "
                       "wanted with \"search\": false, run `butler "
                       "music.add` with the album's number and \"search\": "
                       "false instead: it waits for the tracks and searches "
                       "nothing.",
})
NO_DATABASE = ("The music room answered a server error to this, which is "
               "what it does while the database it looks music up in does "
               "not answer. That is often over within a minute: run the "
               "same errand once more. The butler counts these calls: the "
               "third in a row, or one made two and a half minutes after "
               "the first, is told to stop.")


def key(ident):
    """An album's name in the tally."""
    return "album:%d" % ident


def again(ident):
    """The command that looks at an album's fetch once more."""
    return "butler music.wait '{\"album\": %d}'" % ident


def tracks(obj):
    """(tracks with a file, tracks wanted) of an album or an artist."""
    stats = clientmod.as_dict(obj.get("statistics"))
    return (shape.whole(stats.get("trackFileCount"), 0),
            shape.whole(stats.get("trackCount"), 0))


def runs(found):
    """How long an album runs, in plain words ("1 h 45 min"), as the room's
    music database gives it for the edition the room has picked; None when
    it gives none."""
    length = shape.whole(found.get("duration"), 0)     # in milliseconds
    return tally.span(length / 1000.0) if length > 0 else None


def complete(obj):
    have, total = tracks(obj)
    return 0 < total <= have


EDITIONS = ("The total is the track count of the edition the room has picked "
            "for now. This album has %d editions with %d to %d tracks, and "
            "the room goes over to the edition the downloaded files match: "
            "the total can change when they are imported.")


def editions_note(found):
    """What is said of the total of an album that has no file yet and
    comes in editions of different lengths: the room counts the edition it
    has picked for now and takes the one the files match at the import
    (0/31, then 16/16). None for any other album."""
    rows = clientmod.as_list(found.get("releases"))
    counts = sorted({shape.whole(row.get("trackCount"), 0) for row in rows} - {0})
    if tracks(found)[0] or len(counts) < 2:
        return None
    return EDITIONS % (len(rows), counts[0], counts[-1])


def unloaded(found):
    """True when the room knows no track of an album: it has the album's
    name, but has not read its track list (or was given none)."""
    stats = clientmod.as_dict(found.get("statistics"))
    counted = any(shape.whole(stats.get(name), 0) > 0 for name in
                  ("totalTrackCount", "trackCount", "trackFileCount"))
    return not counted and not clientmod.as_list(found.get("releases"))


def year(text):
    """The year of a release date; None for none, and for the years 0 and
    1 (the room's way of saying it does not know the date)."""
    found = re.match(r"\d{4}", text) if isinstance(text, str) else None
    value = int(found.group(0)) if found else 0
    return value if value > 1 else None


def word(album):
    """The state of an album as a list shows it, without its downloads."""
    have, total = tracks(album)
    if 0 < total <= have:
        return "have"
    if not album.get("monitored"):
        return "not_wanted"
    return "partly" if have else "wanted"


def named(found):
    """An album as a person names it: "An Album by An Artist (2019)"."""
    title = shape.clean(found.get("title"), 120) or "an album"
    by = shape.clean(shape.field(found, "artist", "artistName"), 120)
    when = year(found.get("releaseDate"))
    return "%s%s%s" % (title, " by %s" % by if by else "",
                       " (%d)" % when if when else "")


def album(app, ident):
    """The room's album with that id (a refusal when it has none)."""
    found = STORE.one(app, "/album/%d" % ident, "album")
    if found.get("id") != ident:
        raise clientmod.refusal("bad_answer", ROOM)
    return found


def artist(app, ident):
    """The room's artist with that id (a refusal when it has none, or when
    it answers anything but that artist)."""
    found = STORE.one(app, "/artist/%d" % ident, "artist")
    if found.get("id") != ident:
        raise clientmod.refusal("bad_answer", ROOM)
    return found


def listed(value):
    """A list as the room answered it, every row with its whole-number id.
    Anything else is an answer the butler does not understand: before a
    delete, and before a delete is named, it is never counted as "nothing
    there"."""
    if not isinstance(value, list) or not all(
            isinstance(row, dict) and type(row.get("id")) is int for row in value):
        raise clientmod.refusal("bad_answer", ROOM)
    return value


def monitor(app, ids, wanted=True):
    """Set albums wanted (the room searches for them) or not wanted."""
    for start in range(0, len(ids), MONITOR_CHUNK):
        STORE.put(app, "/album/monitor",
                  {"albumIds": ids[start:start + MONITOR_CHUNK], "monitored": wanted})


def wake(app, artist, ident=None):
    """Make an artist wanted whom the room lists as not wanted (`artist`:
    the room's row of them, their id in it or in `ident`), when something
    of theirs is wanted. An artist the room added by itself, for a file it
    found in its folder, is not (rooms/music/wire.sh), and the room takes
    nothing of such an artist by itself, whatever album is wanted. That one
    switch is set and nothing else of theirs."""
    ident = artist.get("id") if ident is None else ident
    if artist.get("monitored") is False and type(ident) is int:
        STORE.put(app, "/artist/editor", {"artistIds": [ident], "monitored": True})


def queue_rows(app, found):
    """The queue rows of one album, as the room gave them. Asked for an
    artist and an album together the room answers with everything of the
    artist, so the album's own rows are picked here: another album's
    download is never shown, stopped or dropped as this one's."""
    ident = found.get("id")
    rows = arr.queue_details(STORE, app, {"artistId": shape.whole(found.get("artistId")),
                                          "albumIds": ident})
    return [row for row in rows if row.get("albumId") == ident]


def history(app, found):
    return STORE.get(app, "/history/artist", {
        "artistId": shape.whole(found.get("artistId")), "albumId": found.get("id")})


def on_its_way(app, found):
    """True when a download of the album is in the room's list, or a
    download client still holds one the list lost."""
    rows = queue_rows(app, found)
    return bool(rows or arr.elsewhere(app, STORE, history(app, found), rows)[0])


# -- what the room is busy with, and its music database -----------------------------

def busy(app):
    """(name, body) of every command in the room's own list that is queued
    or running."""
    found = []
    for row in clientmod.as_list(STORE.get(app, "/command")):
        if str(row.get("status") or "").lower() in ("queued", "started"):
            body = row.get("body") if isinstance(row.get("body"), dict) else {}
            found.append((str(row.get("name") or ""), body))
    return found


def is_search(ident, artist_id):
    """Matches a search for the album, or for everything of its artist."""
    def match(name, body):
        if name == "AlbumSearch":
            asked = body.get("albumIds")
            return isinstance(asked, list) and ident in asked
        return name == "ArtistSearch" and body.get("artistId") == artist_id
    return match


def is_load(ident, artist_id):
    """Matches the commands with which the room reads an artist's albums
    and their tracks from its music database and then looks at the folders
    (`ident` None: any album of the artist)."""
    def match(name, body):
        if name == "RefreshAlbum":
            return ident is not None and body.get("albumId") == ident
        if name not in ("RefreshArtist", "RescanFolders"):
            return False
        asked, one = body.get("artistIds"), body.get("artistId")
        if isinstance(asked, list) and asked:
            return artist_id in asked
        if type(one) is int and one > 0:
            return one == artist_id
        return name == "RefreshArtist"      # it names nobody: it reads every artist
    return match


def loads(app, ident, artist_id):
    """True while the room reads the album (or the artist) from its
    database."""
    match = is_load(ident, artist_id)
    return any(match(name, body) for name, body in busy(app))


def ask(app, path, params):
    """GET a route for which the room asks its music database (a lookup, a
    search): (the rows, the status), or (None, the status) when the room
    answers a server error, its way of saying the database is away."""
    client = STORE.client(app)
    answer = client.request("GET", STORE.api + path, params, timeout=60.0, also=DOWN)
    if answer.status in DOWN:
        return None, answer.status
    return clientmod.as_list(client.value(answer)), answer.status


def send(app, path, body):
    """POST something the room completes from its music database (an
    artist, an album): (what it made, the status), or (None, the status)
    for a server error."""
    client = STORE.client(app)
    answer = client.request("POST", STORE.api + path, data=body, timeout=90.0,
                            also=DOWN)
    if answer.status in DOWN:
        return None, answer.status
    made = clientmod.as_dict(client.value(answer))
    if type(made.get("id")) is not int:
        raise clientmod.refusal("bad_answer", ROOM)
    return made, answer.status


def answered(app):
    """The room's music database did what an errand needed: the count of
    the calls it failed starts new."""
    app.tally.close(ROOM, DATABASE)


def given_up(app, name):
    """True when the counted calls for `name` are over and the room said
    "loading" to the last of them: one more look is enough then."""
    fetch = app.tally.peek(ROOM, name)
    return (fetch is not None and fetch.word == "loading"
            and fetch.state == "loading" and fetch.verdict == "exhausted")


def import_failed(rows):
    """True when a stuck download among an album's queue rows is finished
    and only the room's import of it failed: importing it by hand comes
    before a new download."""
    for row in rows:
        stage = str(row.get("trackedDownloadState") or "").lower()
        done = (stage.startswith("import")
                or str(row.get("status") or "").lower() == "completed")
        if done and arr.queue_state(row) == "stuck":
            return True
    return False


def told(fine):
    """The sentences of a counted call (tally.repeat): `fine` while one
    more call is worth it; at the end the tally's own, which names the next
    way. A percent sign in `fine` is text."""
    return {"fine": fine.replace("%", "%%")}


def ended(check, more):
    """A "check" block, with `more` added to its sentence when it is the
    end ("exhausted"): what the try may have left in the room. `more` is a
    sentence, or a function that makes it; the room is asked what it holds
    only then, at the end of a fetch."""
    if (isinstance(check, dict) and check.get("verdict") == "exhausted"
            and check.get("what_now")):
        check["what_now"] += more() if callable(more) else more
    return check


def no_database(ctx, status, more=""):
    """The answer of an errand the room could not do because its music
    database did not answer. The calls are counted for the room as a whole
    (an errand the database served starts the count new): after ASK_MOST
    of them, or ASK_PATIENCE seconds, the check says to stop and names the
    next way; `more` is added to that (what an add may have left behind;
    see ended())."""
    check = tally.repeat(ctx, DATABASE, "no_database", "butler music.health",
                         patience=ASK_PATIENCE, most=ASK_MOST, kind=KIND,
                         says=told(NO_DATABASE))
    return {"state": "no_database", "http": status, "check": ended(check, more)}


# -- where one album stands ---------------------------------------------------------

def _listen_hint(title, ident):
    """The exact check in the Listen room, with the album's id here so the
    Listen room can ask this room whether the files are really there. The
    JSON is built, not pasted together, so a title with quotes stays one
    valid argument; a single quote is written as JSON's \\u0027, which the
    shell's own single quotes leave alone."""
    args = {"q": title or "ALBUM TITLE", "wait": True}
    if type(ident) is int:
        args["album"] = ident
    return ("`butler listen.find '%s'` asks the Listen room to scan and waits "
            "until it shows the album."
            % json.dumps(args).replace("'", "\\u0027"))


def status(app, found):
    """Where one album stands (the states: rooms/arr.py, and "partly",
    "loading" and "empty")."""
    ident = found.get("id")
    have, total = tracks(found)
    view = {"album": ident, "title": shape.clean(found.get("title"), 120),
            "by": shape.clean(shape.field(found, "artist", "artistName"), 120),
            "year": year(found.get("releaseDate")),
            "monitored": bool(found.get("monitored")),
            "profile": arr.profile_name(STORE, app, shape.field(
                found, "artist", "qualityProfileId")),      # the artist's, for all albums
            "tracks": "%d/%d" % (have, total),
            "duration": runs(found), "tracks_note": editions_note(found)}
    view = {key: value for key, value in view.items() if value is not None}
    rows = queue_rows(app, found)
    downloads = arr.queue_views(rows, app)
    rows_of_history = history(app, found)
    events = arr.history_view(rows_of_history)
    lost = []
    if 0 < total <= have:
        state = "have"      # the download the files came from is listed a moment longer
        kept = arr.unfinished(rows, rows_of_history)[1]
        downloads = [one for one, keep in zip(downloads, kept) if keep]
    else:
        # the room's own list can lose a download for a minute: ask the
        # download client before saying nothing is on its way
        extra, lost = arr.elsewhere(app, STORE, rows_of_history, rows)
        downloads += extra
        state = arr.overall([row["state"] for row in downloads]) \
            or _quiet_state(app, found, have)
    for name, value in (("downloads", downloads), ("history", events)):
        if value:
            view[name] = value
    view["state"] = state
    if state == "have":
        if downloads:
            view["note"] = arr.leftover(app, ROOM, downloads, rows)
        view["hint"] = _listen_hint(view.get("title"), ident)
    elif state == "paused":
        view["hint"] = arr.paused_hint(STORE, app, rows, view)
    elif state == "loading" and type(ident) is int:
        view["hint"] = (LOADING % again(ident) if found.get("monitored")
                        else LOADING_UNWANTED)
    elif state == "stuck" and not found.get("monitored"):
        view["hint"] = STUCK_UNWANTED
    elif state == "stuck" and import_failed(rows):
        view["hint"] = IMPORT_FIRST
    elif state in HINTS:
        view["hint"] = HINTS[state]
    if lost and state in ("wanted", "partly"):
        view["lost"] = lost
        view["hint"] = arr.lost_hint(app, ROOM, [key(ident)], lost,
                                     rows_of_history, view["hint"])
    if type(ident) is int:              # no hint names a try the tally would refuse
        arr.over_hint(app, ROOM, key(ident), view, KIND)
    return view


def _quiet_state(app, found, have):
    """The state of an album that has nothing on its way."""
    ident, artist_id = found.get("id"), shape.whole(found.get("artistId"))
    doing, bare = busy(app), unloaded(found)
    age = arr.seconds_since(app, found.get("releaseDate"))
    if bare and any(is_load(ident, artist_id)(*one) for one in doing):
        return "loading"
    if any(is_search(ident, artist_id)(*one) for one in doing):
        return "searching"
    if not found.get("monitored"):
        return "not_wanted"
    if age is not None and age < 0 and not have:
        return "not_released"
    if bare:
        return "empty"
    return "partly" if have else "wanted"
