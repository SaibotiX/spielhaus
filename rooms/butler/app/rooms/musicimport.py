# rooms/butler/app/rooms/musicimport.py — music.import: put a finished
# download into the library by hand, when the music room (Lidarr) did not
# do it itself. One of the care errands of rooms/musiccare.py, which lists
# it; nothing registers this module.
#
# The room's own import by hand names, for every audio file of a finished
# download, the tracks it matched the file to. Only such a file is
# imported here: the butler does not guess which track a file is. The
# room's import deletes the file a track has when it puts another in, so
# whenever a track that would be touched has a file (or the room does not
# say), and always with "replace", the errand takes the second look of
# core/sure.py. A path or a download's id stays behind the handle.
#
# And an album that lies in the library's inbox, named by "path" (as for the
# Series room). An album whose releases bear another name of its artist is
# found by no search of the room; it comes in through the inbox
# (indexers.grab), and moved into music/ by hand it plays in the Listen room
# while the music room knows nothing of it. The room is asked for the audio
# files at that place, with the album's artist: what it matches by itself to
# tracks of this album can be taken in, and nothing else. Such files are the
# user's until the room has them, and the room moves them into the artist's
# folder under its own names: so this import always takes the second look
# and counts against the hour like a move in the Files room. It is no try of
# a fetch. The fence of "path": a folder inside the inbox, never the inbox
# itself and no other library folder (what lies under music/ the room reads
# by itself); only a row for a file inside that folder is read, and the
# place stays behind the handle. A single file is not named (the room would
# then not be asked by the artist): its folder is, and its handle takes it.
# The second look names every file with the track it becomes and what the
# room holds against it: "all" can be the first call for a place, and a file
# the room would not take by itself is taken here all the same. One file's
# handle is asked of the room again when it is used: what the room says of
# the file then decides.

from core import client as clientmod
from core import shape, sure, tally
from core.opkit import Refused

from rooms import arr, arrcare, filescare, keepers
from rooms import musicadd as adding
from rooms import musicimportwords as words
from rooms import musicparts as parts

ROOM = parts.ROOM
STORE = parts.STORE
KIND = parts.KIND
MAX_ID = adding.MAX_ID
AUDIO = (".flac", ".mp3", ".m4a", ".m4b", ".ogg", ".oga", ".opus", ".wav",
         ".wma", ".aac", ".ape", ".wv", ".aiff", ".aif", ".mka", ".alac")
INBOX = "inbox"                         # the one library folder "path" may name
SHOWN = 40                              # files one second look names; the rest are counted


def _held(tracks):
    """How many of these tracks (as the room's import by hand gives them)
    have a file in the library already; None when the room does not say
    it for one of them."""
    count = 0
    for one in tracks:
        if isinstance(one.get("hasFile"), bool):
            count += one["hasFile"]
        elif type(one.get("trackFileId")) is int:
            count += one["trackFileId"] > 0
        else:
            return None
    return count


def candidates(app, album, replace, place=None):
    """The audio files of an album's finished downloads as the room's
    import by hand sees them: [(the row an errand shows, what the handle
    keeps)]. A file is "matched" when the room itself has matched it to
    tracks of this album; only such a file can be imported here.
    With `place` (the checked parts of a path in the inbox, as the Files
    room names it) the audio files that lie there instead: the room is
    asked by that folder and the album's artist, a row of another place is
    passed over, and what the handle keeps names the place."""
    ident, artist_id = album["id"], shape.whole(album.get("artistId"), 0)
    root = keepers.LIBRARY + "/".join(place) if place else None
    asks = [({"folder": root}, None)] if place else [
        ({"downloadId": download}, download)
        for download in arrcare.finished(parts.queue_rows(app, album))]
    found = []
    for query, download in asks:
        rows = STORE.get(app, "/manualimport", dict(
            query, artistId=artist_id, filterExistingFiles="false",
            replaceExistingFiles="true" if replace else "false"), timeout=120.0)
        for row in clientmod.as_list(rows):
            path = row.get("path")
            if (not isinstance(path, str) or row.get("additionalFile")
                    or not path.lower().endswith(AUDIO)):
                continue
            if place and (".." in path.split("/") or not path.startswith(root + "/")):
                continue                # the album's own files, another place, a place that is a file
            tracks = [one for one in clientmod.as_list(row.get("tracks"))
                      if type(one.get("id")) is int]
            matched = bool(tracks) and shape.field(row, "album", "id") == ident
            over = _held(tracks) if matched else 0
            kept = {"mark": {"albumId": ident}, "matched": matched, "over": over,
                    "import": {
                "path": path, "artistId": artist_id, "albumId": ident,
                "albumReleaseId": shape.whole(row.get("albumReleaseId"), 0),
                "trackIds": [one["id"] for one in tracks],
                "quality": row.get("quality"),
                "releaseGroup": row.get("releaseGroup"),
                "indexerFlags": shape.whole(row.get("indexerFlags"), 0),
                "disableReleaseSwitching": bool(row.get("disableReleaseSwitching"))}}
            if download:
                kept["import"]["downloadId"] = download
            if place:
                kept["place"] = "/".join(place)
            titles = [shape.clean(one.get("title"), 80) for one in tracks]
            problems = [arrcare.no_address(item.get("reason"), 200)
                        for item in clientmod.as_list(row.get("rejections"))]
            kept["problems"] = [line for line in problems if line]
            shown = {"name": shape.clean(row.get("name"), 200) or "a file",
                     "size": shape.size(row.get("size")),
                     "quality": shape.clean(shape.field(row, "quality", "quality",
                                                        "name"), 40),
                     "track": shape.clean(", ".join(t for t in titles if t), 160)
                     if matched else None}
            kept["shown"] = shown       # for the second look of an import from a place
            view = dict(shown, file=app.handles.put(ROOM, kept), matched=matched,
                        replaces=True if over else None,
                        problems=kept["problems"] or None)
            found.append(({key: value for key, value in view.items()
                           if value is not None}, kept))
    return found


def _place(ctx):
    """The checked parts of "path": a folder inside the library's inbox,
    as the Files room names it."""
    raw = ctx.args.raw("path")
    if isinstance(raw, str) and raw.strip("/") in filescare.LIBRARY:
        # the Files room's own sentence here is about making and deleting
        raise Refused("fence", words.ITSELF if raw.strip("/") == INBOX
                      else words.ONLY_INBOX, 403)
    where = filescare._inside(ctx, "path")
    if where[0] != INBOX:
        raise Refused("fence", words.ONLY_INBOX, 403)
    return where


def _again(app, album, replace, kept):
    """What the room says now of one file that was listed at a place
    (`kept`: what its handle holds): the row to import. Refused when the
    file no longer lies there. The listing may be half an hour old: the
    track may have got a file since, or the file may have been taken in."""
    place = filescare.fence(kept["place"].split("/"))   # as when it was listed (_place)
    if place[0] != INBOX:
        raise Refused("fence", words.ONLY_INBOX, 403)
    for _view, now in candidates(app, album, replace, place):
        if now["import"]["path"] == kept["import"].get("path"):
            return now
    raise Refused("stale_handle", words.FILE_GONE, 404)


def _would(album, chosen, lying, missed, replaced, at_stake, replace):
    """The second look of an import from a place: the album's row, and one
    row for each file that would be taken (the first SHOWN of them)."""
    held = sum(1 for kept in chosen if kept.get("problems"))
    then = words.THEN + (words.THEN_PROBLEMS if held else "") + (
        words.THEN_REPLACE if at_stake and replace else
        words.THEN_OVER if at_stake else "")
    rows = [sure.what(
        "album files", parts.named(album), tracks="%d/%d" % parts.tracks(album),
        files=len(chosen), at=lying, not_matched=missed or None,
        with_problems=held or None, replaced=replaced,
        shown="the first %d of the %d files" % (SHOWN, len(chosen))
        if len(chosen) > SHOWN else None, then=then)]
    for kept in chosen[:SHOWN]:
        shown = kept.get("shown") or {}
        rows.append(sure.what(
            "file", shown.get("name"), size=shown.get("size"),
            quality=shown.get("quality"), becomes=shown.get("track"),
            replaces=True if kept.get("over") else None,
            problems=kept.get("problems") or None))
    return rows


def run(ctx):
    app = ctx.app
    album = parts.album(app, ctx.args.whole("album", 1, MAX_ID))
    ident = album["id"]
    handle = ctx.args.text("file", 20, required=False)
    everything = ctx.args.flag("all")
    replace = ctx.args.flag("replace")
    place = _place(ctx) if ctx.args.raw("path") is not None else None
    if handle and (everything or place):
        raise Refused("bad_args", words.ONE_OF)
    if parts.complete(album) and not replace:
        raise arrcare.has_file("album", ROOM, several=True)
    found = []
    if handle:
        kept = app.handles.get(ROOM, handle)
        if not isinstance(shape.field(kept, "import"), dict) or shape.field(
                kept, "mark", "albumId") != ident:
            raise Refused("other_title", words.OTHER, 409)  # no file's handle, or another album's
        lying = kept.get("place")       # listed at a place in the inbox, or of a download
        lying = lying if isinstance(lying, str) else None
        chosen = [_again(app, album, replace, kept) if lying else kept]
    else:
        lying = "/".join(place) if place else None
    if (handle or everything) and not lying:
        app.tally.may(ROOM, parts.key(ident))   # before a refusal names a retry
    if not handle:
        found = candidates(app, album, replace, place)
        chosen = [kept for _, kept in found if kept["matched"]]
    if not handle and not everything:
        out = {"files": [view for view, _ in found], "count": len(found),
               "matched": len(chosen)}
        if lying:                       # a look at a place: no fetch, no try
            return dict(out, path=lying, note=words.NOTHING_THERE if not found
                        else words.AT_PLACE if chosen else words.NONE_MATCHED)
        if not found and arr.soon(app, parts.queue_rows(app, album)):
            return {"files": [], "count": 0, "matched": 0, "note": arr.SOON}
        out["note"] = words.LISTED if chosen else words.NO_FILE + words.NO_FILE_THEN
        # an import and a retry are tries: not named once none is made
        return arr.over_note(app, ROOM, parts.key(ident), out,
                             words.FILES if chosen else words.NO_FILE, KIND)
    if not chosen or not all(kept["matched"] for kept in chosen):
        raise Refused("no_match", words.NO_MATCH if not lying else
                      words.NOT_THIS if handle else
                      words.NONE_MATCHED if found else words.NOTHING_THERE, 409)

    def do():
        arr.command(STORE, app, {
            "name": "ManualImport", "importMode": "auto",
            "replaceExistingFiles": replace,
            "files": [kept["import"] for kept in chosen]})
        if lying:                       # no try of a fetch; a file's handle is good once
            if handle:
                app.handles.drop(handle)
            return {"importing": True, "files": len(chosen), "note": words.TAKEN}
        app.tally.act(ROOM, parts.key(ident), "import", parts.again(ident), KIND)
        return {"importing": True, "files": len(chosen),
                "note": "Follow it with `%s`." % parts.again(ident)}

    # the room's import deletes the file a track has when it puts another
    # in: whenever a track it would touch has one (or the room does not
    # say), and always with "replace", the user's files are at stake. And
    # files that lie in the inbox are the user's until the room has them:
    # their import always takes the second look.
    have = parts.tracks(album)[0]
    over = [kept.get("over") for kept in chosen]
    unsure = any(count is None for count in over)
    touched = sum(count or 0 for count in over)
    at_stake = bool(have) and bool(replace or touched or unsure)
    if not lying and not at_stake:
        return do()
    replaced = None if not at_stake else (
        "every file of the album" if replace else
        "the files of up to %d tracks" % len(chosen) if unsure else
        "the files of %d tracks" % touched)
    target = "album:%d:import:%s:%d:%s:%s" % (
        ident, handle or "all", len(chosen), replace, touched)
    if not lying:
        return sure.confirm(ctx, target, [sure.what(
            "album files", parts.named(album), tracks="%d/%d" % parts.tracks(album),
            by="%d downloaded files" % len(chosen), replaced=replaced,
            then="the downloaded files take the place of files that are there "
                 "now; those files are deleted")], do)
    would = _would(album, chosen, lying, 0 if handle else len(found) - len(chosen),
                   replaced, at_stake, replace)
    # the handle fits these files and these tracks alone (a path names its place)
    return sure.confirm(ctx, "%s:%s" % (target, tally.fingerprint(
        [[kept["import"]["path"], kept["import"]["trackIds"]] for kept in chosen])),
        would, do)
