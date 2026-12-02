# rooms/butler/app/rooms/listen.py — the listen room (Navidrome, spoken to
# through its Subsonic interface): is an artist, album or song there (and,
# asked to, wait until a new one shows), what came in lately, and a library
# scan. Every time the room writes (with an offset or "Z") goes through
# shape.moment, so the butler prints it in UTC. Every call is a POST with
# a form body: the user, a random salt and the password's hash with that
# salt, so the password itself never travels and nothing secret is in a
# URL.
#
# The room answers a wrong password inside a normal answer (status
# "failed", code 40), so this module asks the guard (core/creds.py) itself:
# a password the room refused once is not sent again until it changes.
# Nothing here plays, deletes or changes anything; the scan is the one the
# room runs hourly by itself (listen.scan sends it, and listen.find with
# "wait" sends it once by itself). The room cannot delete at all: it reads
# the music folder only. An album or an artist is deleted, with the files,
# in the music room (music.delete), a single file in the Files room
# (files.delete); the Listen room drops what is gone at its next scan.
#
# listen.find with "wait" looks at the cause as well as the effect
# (rooms/players.py): given the Music room's album id, it asks that room
# whether the album's files are in the library and says at once when they
# are not; and it counts its misses, so no wait is asked for without end.
# The room names an album by the tags inside its files, never by the Music
# room's title, so with that id the butler also asks the Music room what
# the files call the album and looks under those names (rooms/musictags.py;
# without that a wait misses an album that is there).
# Only the calls named in this file are ever sent (search3, getAlbumList2,
# startScan, getScanStatus): the room's user is an administrator there.

import hashlib
import secrets

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused
from rooms import musicparts, musictags, players

ROOM = 'listen'
DOES = 'the music player: is an album there, start a scan'
SECRETS = ('LISTEN_USER', 'LISTEN_PASSWORD')
PING = '/app/'

VERSION = "1.16.1"
CALLER = "spielhaus-butler"
WRONG_LOGIN = (40, 41)


def call(app, method, fields=None):
    """One Subsonic call; the "subsonic-response" object of a success."""
    client = app.client(ROOM, lambda: clientmod.Client(app, ROOM))
    user = client.secret("LISTEN_USER")
    password = client.secret("LISTEN_PASSWORD")
    if app.guard.blocked(ROOM, user, password):
        raise clientmod.refusal("refused_key", ROOM)
    salt = secrets.token_hex(8)
    token = hashlib.md5((password + salt).encode("utf-8"),
                        usedforsecurity=False).hexdigest()
    form = {"u": user, "t": token, "s": salt, "v": VERSION, "c": CALLER,
            "f": "json"}
    form.update(fields or {})
    answer = client.request("POST", "/rest/%s.view" % method, form=form,
                            also=(401,))
    if answer.status == 401:
        app.guard.refused(ROOM, user, password)
        raise clientmod.refusal("refused_key", ROOM)
    found = clientmod.as_dict(clientmod.as_dict(
        client.value(answer)).get("subsonic-response"))
    status = found.get("status")
    if status == "failed":
        code = shape.whole(shape.field(found, "error", "code"))
        if code in WRONG_LOGIN:
            app.guard.refused(ROOM, user, password)
            raise clientmod.refusal("refused_key", ROOM)
        said = shape.clean(shape.field(found, "error", "message"), 200)
        raise Refused("room_refused", "The listen room refused that"
                      + (": " + said if said else "."), 502)
    if status != "ok":
        raise clientmod.refusal("bad_answer", ROOM)
    app.guard.accepted(ROOM)
    return found


def _compact(item):
    return {key: value for key, value in item.items() if value is not None}


def _runs(item):
    """How long an album or a song runs, in plain words ("1 h 45 min"), as
    the room read it from the files; None when it names none."""
    length = shape.whole(item.get("duration"), 0)       # in seconds
    return tally.span(length) if length > 0 else None


def _album(item):
    return _compact({"album": shape.clean(item.get("id"), 64),
                     "title": shape.clean(item.get("name"), 120),
                     "by": shape.clean(item.get("artist"), 120),
                     "year": shape.whole(item.get("year")),
                     "songs": shape.whole(item.get("songCount")),
                     "duration": _runs(item)})


MAX_ID = 10 ** 9
AGAIN = ("butler listen.find '{\"q\": \"<words of the title>\", \"album\": "
         "<the Music room's album id>, \"wait\": true}'")
# the wait a scan's note names: one that needs no Music room id (as for
# read.scan)
SCAN_WAIT = "butler listen.find '{\"q\": \"<words of the title>\", \"wait\": true}'"
UNASKED = ("No store was asked whether the files are there: with \"album\" "
           "(the Music room's album id, as music.status shows it) the butler "
           "asks the Music room first. Files that were moved into the music "
           "folder are named here by the tags inside them, not by their "
           "folder: without tags they stand under their file names with an "
           "unknown artist and album. `butler listen.recent` shows what "
           "came in last.")
LISTED = ("The Listen room shows nothing for the words asked, and it has "
          "this album all the same: it names an album by the tags inside "
          "its files, not by the Music room's title, and the files of the "
          "Music room's album %d say what \"albums\" shows here (%s). Use "
          "that name for it in the Listen room; no wait is needed.")
TAGGED = ("shows nothing for these words, and nothing under what the "
          "album's own files call it in their tags (%s)")
RECENT = ("The Listen room names an album by the tags inside its files, "
          "which can be other words than the Music room's title: `butler "
          "listen.recent` shows what came in last. An album that stands "
          "there under another name is there, and no further wait is "
          "needed for it.")
ALSO = ("`butler listen.recent` (what came in last, under the names the "
        "files' tags give)")
NO_DELETE = ("The Listen room cannot delete anything (it only reads the "
             "music folder): music.delete deletes an album or an artist with "
             "the files, files.delete a single file or folder; the Listen "
             "room drops what is gone at its next scan.")


def _store(app, ident, seen=None):
    """The Music room's word about the album with its id `ident`
    (players.witness): the files are there when it has at least one
    track of it. Into `seen` goes what a look in the Listen room can use
    then: the artist's name, and what the files call the album in their
    own tags (asked once, and only when there are files)."""
    def read():
        try:
            found = musicparts.album(app, ident)
        except Refused as refused:
            if refused.error != "unknown":
                raise
            return players.witness(
                "music", "album", known=False, then="`butler music.find` "
                "gives an album's id and `butler music.add` wants it.")
        have = shape.whole(shape.field(found, "statistics", "trackFileCount"), 0)
        total = shape.whole(shape.field(found, "statistics", "trackCount"), 0)
        if seen is not None and have > 0 and "tags" not in seen:
            seen["by"] = shape.clean(shape.field(found, "artist", "artistName"),
                                     120) or ""
            seen["tags"] = musictags.names(app, ident)
        return players.witness(
            "music", "album", has=have > 0,
            why="the album has %d of its %d tracks" % (have, total),
            wait=musicparts.again(ident),
            status=players.command("music.status", {"album": ident}),
            mark=players.stamp(ident, have),
            folder=shape.field(found, "artist", "path"))

    return players.asked("music", "album", read)


def _search(app, query):
    found = clientmod.as_dict(call(app, "search3", {
        "query": query, "artistCount": 8,
        "albumCount": 12, "songCount": 12}).get("searchResult3"))
    artists = [_compact({"name": shape.clean(item.get("name"), 120),
                         "albums": shape.whole(item.get("albumCount"))})
               for item in clientmod.as_list(found.get("artist"))]
    albums = [_album(item) for item in clientmod.as_list(found.get("album"))]
    songs = [_compact({"title": shape.clean(item.get("title"), 120),
                       "by": shape.clean(item.get("artist"), 120),
                       "album": shape.clean(item.get("album"), 120),
                       "duration": _runs(item)})
             for item in clientmod.as_list(found.get("song"))]
    return {"artists": artists[:8], "albums": albums[:12], "songs": songs[:12]}


def _letters(text):
    """A name as it is compared: its letters and digits, whatever the
    case; the name itself when it has none."""
    text = text or ""
    return "".join(ch for ch in text.casefold() if ch.isalnum()) or text


def _one_of(listed, wanted):
    """Whether the artist the room lists an album under is one of
    `wanted`. A room that names none, or nobody to compare with, does not
    speak against it; one name inside the other counts (a tag that names
    two artists is listed with both)."""
    listed, wanted = _letters(listed), [_letters(name) for name in wanted if name]
    if not listed or not wanted:
        return True
    return any(listed == name or (min(len(listed), len(name)) >= 3
                                  and (listed in name or name in listed))
               for name in wanted)


def _tagged(app, seen):
    """The albums the room lists under the names the album's own files
    carry in their tags (seen["tags"], rooms/musictags.py), by the artist
    of the tags or the Music room's; each once. The room puts the version
    the files carry behind such a name, in brackets: that name counts too.
    The room is asked with the words of the name only: a quote or a star
    in it would be read as the search's own signs. A name the room cannot
    be asked for is left out; this look is an extra one and never fails
    the errand."""
    rows = []
    for name, artist, version in seen.get("tags") or ():
        words = " ".join("".join(ch if ch.isalnum() else " " for ch in name).split())
        try:
            found = _search(app, words)["albums"] if len(words) > 1 else []
        except Refused:
            continue
        for row in found:
            if (_letters(row.get("title")) in (_letters(name), _letters(name + version))
                    and row not in rows
                    and _one_of(row.get("by"), (artist, seen.get("by")))):
                rows.append(row)
    return rows


def _find(ctx):
    """The matches. With "wait", nothing found is waited for as long as
    waiting can succeed (rooms/players.py): the Music room is asked first
    when "album" names its album, then one scan and a look every few
    seconds, and the misses are counted. An album that shows under what
    its files call it, and not under the words asked, shows."""
    query = ctx.args.text("q", 120)
    wait = ctx.args.flag("wait")
    album = ctx.args.whole("album", 1, MAX_ID, required=False)
    app = ctx.app
    asked = {"q": query}
    if album is not None:
        asked["album"] = album
    asked["wait"] = True
    seen = {}

    def named():
        return ", ".join(dict.fromkeys('"%s"' % one[0] for one in seen.get("tags") or ()))

    def look():
        out = _search(app, query)
        if out["artists"] or out["albums"] or out["songs"]:
            return True, out
        rows = _tagged(app, seen)
        if rows:
            out["albums"] = rows[:12]
            out["listed_as"] = LISTED % (album, named())
        return bool(rows), out

    return players.follow(
        ctx, "album:%d" % album if album is not None else players.words_key(query),
        players.command("listen.find", asked), "Listen", look,
        lambda: call(app, "startScan"), wait,
        ask=None if album is None else lambda: _store(app, album, seen),
        relook=True, top="music", unasked=UNASKED, aside=RECENT, also=ALSO,
        lacks=lambda out: TAGGED % named() if seen.get("tags")
        else "shows nothing for these words")


def _recent(ctx):
    limit = ctx.args.whole("limit", 1, 40, required=False, default=15)
    found = clientmod.as_dict(call(ctx.app, "getAlbumList2", {
        "type": "newest", "size": limit}).get("albumList2"))
    rows = []
    for item in clientmod.as_list(found.get("album"))[:limit]:
        row = _album(item)
        added = shape.moment(item.get("created"))
        if added:
            row["added"] = added
        rows.append(row)
    return {"albums": rows}


def _scan(ctx):
    found = clientmod.as_dict(call(ctx.app, "startScan").get("scanStatus"))
    return {"scanning": bool(found.get("scanning")),
            "count": shape.whole(found.get("count"), 0),
            "note": "The room scans the music library now (it also does so "
                    "every hour); `butler listen.status` shows when it is "
                    "done. To wait for new music, use `" + SCAN_WAIT + "` "
                    "instead: it starts this scan itself and looks for up "
                    "to two minutes. For an album the Music room fetched, "
                    "add \"album\": <the Music room's album id> (as "
                    "music.status shows it): the butler then asks that room "
                    "first whether the files are there. A song that came "
                    "another way (from the Tube room, moved in by hand) has "
                    "no such id."}


def _status(ctx):
    found = clientmod.as_dict(call(ctx.app, "getScanStatus").get("scanStatus"))
    return _compact({"scanning": bool(found.get("scanning")),
                     "count": shape.whole(found.get("count"), 0),
                     "folders": shape.whole(found.get("folderCount")),
                     "last_scan": shape.moment(found.get("lastScan"))})


OPS = [
    Op("listen.find", _find, '\'{"q": "words"}\'',
       "Is an artist, album or song in the Listen room? Up to 8 artists, "
       "12 albums and 12 songs matching the words.",
       details=("q: words of a name or title.",
                "wait: true when the album is new: if nothing matches, the "
                "room is asked to scan (once) and looked at every 5 seconds "
                "for up to 2 minutes. It waits only while nothing matches, "
                "so give words of the new album's title, not the artist's "
                "name. No scan or loop of your own is needed.",
                "album: the Music room's album id (music.status and a have "
                "hint give it). With it the butler first asks the Music "
                "room whether the files are in the library; when they are "
                "not, the answer comes at once and names music.wait, "
                "because waiting here cannot succeed. And it looks under "
                "what the album's own files call it in their tags too: the "
                "Listen room names an album by those, not by the Music "
                "room's title (two discs can stand there as two albums). "
                "listed_as says so when the album shows only that way.",
                "check (with wait): verdict done; fine (miss 1 of 2: run it "
                "once more); exhausted (the second miss: stop, look at what "
                "check.what_now names and tell the user); trouble (the "
                "Music room has no file: run the wait check.what_now "
                "names). waited_seconds: how long it took.",
                "artists: name, albums (how many). albums: album (the room's "
                "id), title, by, year, songs, duration (how long it runs, "
                "read from the files: \"1 h 45 min\"). songs: title, by, "
                "album (its title), duration. Nothing found without wait: a "
                "note says what to do next.",
                NO_DELETE),
       example='butler listen.find \'{"q": "an album", "album": 31, '
               '"wait": true}\'',
       keys=("q", "wait", "album")),
    Op("listen.recent", _recent, '\'{"limit": 15}\'',
       "The albums that came into the Listen room last, newest first.",
       details=("limit: 1 to 40 (15 when left out).",
                "Rows: album, title, by, year, songs, duration (how long "
                "it runs), added (when it came in, UTC)."),
       keys=("limit",)),
    Op("listen.scan", _scan, "",
       "Ask the Listen room to scan the music library now (it scans hourly "
       "by itself). To wait for a new album, use listen.find with "
       "\"wait\": true instead (it scans by itself and counts its misses).",
       details=("scanning: whether a scan runs; count: files seen so far.",)),
    Op("listen.status", _status, "",
       "Whether the Listen room is scanning, how many files it knows and "
       "when it last scanned.",
       details=("Fields: scanning, count, folders, last_scan (UTC).",)),
]
