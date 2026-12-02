# rooms/butler/app/rooms/seriesimport.py — series.import: a file put into
# the library by hand, as the series room's own page does it (Manual
# Import). One of the room's care errands: rooms/seriescare.py lists it
# among its own, and nothing registers this module.
#
# Two kinds of file. A file of a finished download that the room did not
# import by itself (stuck, a sample beside it, no match): listed by the
# series, imported in one call, and a try of its season's fetch.
#
# And a file that lies in the library already, named by "path". A release the
# indexers list under another name of the series is found by no search of the
# room; it comes in through the inbox (indexers.grab) and is moved into a
# folder under tv/ by hand, where the Watch room plays it while the series
# room knows nothing of it and goes on wanting the episode. This import
# hands it to the room. Such a file is the user's until the room has it, so its
# import takes the second look, as a move in the Files room does: the room
# moves the file into the series' folder under the room's own name for it. It
# is no try of a fetch and counts against no budget.
#
# The fence of "path": the library's inbox, or a folder under tv/ that is
# this series' own or no series' at all. A file in another title's folder
# is that title's, and no other place is ever named to the room. The room
# is asked by the place alone, lists only what lies there, and a handle
# keeps the place it was listed for.

from core import shape, sure, tally
from core.opkit import Refused

from rooms import arr, arrcare, filescare, keepers
from rooms import seriesfiles as files
from rooms import seriesparts as parts
from rooms import seriesscope as scopes
from rooms import seriestally as tallies

ROOM, STORE = parts.ROOM, parts.STORE
MAX_ID = scopes.MAX_ID
FILES = ("These are the video files of its finished downloads; \"match\" "
         "is the episode the room takes a file for, \"problems\" why it did "
         "not take one by itself.")
NO_FILE = "No finished download of this holds a video file the room can see."
LISTED = ("`butler series.import` with \"id\" and one of these as \"file\" "
          "puts it into the library as the episode under \"match\"; a file "
          "without \"match\" needs \"season\" and \"episode\" too. Take the "
          "episode itself, not a sample; \"problems\" is why the room did "
          "not take it by itself.")
AT_PLACE = ("These are the video files at that place which the series does "
            "not have as its own. `butler series.import` with \"id\" and one "
            "of them as \"file\" shows what would happen and gives a "
            "\"confirm\" handle; the same call with it makes the room take "
            "the file. A file without \"match\" needs \"season\" and "
            "\"episode\" too (the room could not read them out of its name: "
            "\"Unknown Series\" under \"problems\" says only that the name "
            "is not this series' own).")
NOTHING_THERE = ("The series room sees no video file there that the series "
                 "does not have already. `butler files.list` shows what lies "
                 "at a place; \"path\" is written as that errand shows it.")
ONLY_THERE = ("“path” of series.import is a place in the library's inbox, or "
              "under tv/ in this series' own folder or in a folder no series "
              "of the room keeps: only a file there can become an episode of "
              "this series. `butler files.move` brings a file into the inbox "
              "(two calls).")
ANOTHERS = ("That place under tv/ lies in the folder of another series of "
            "the room, or that folder lies in it (its id there: %s): a file "
            "there is that series', and this errand takes none of them.")
ITSELF = ("“path” of series.import names a file or a folder inside the "
          "library's inbox or under tv/, never one of the library's folders "
          "itself: `butler files.list` with that folder as \"path\" shows "
          "what lies in it, and one of those is named here.")
UNSEEN = ("The series room could not say right now whose folder that is, so "
          "nothing in it is listed. One more try in a minute is worth it.")
THEN = ("the series room moves this file into the series' folder under its "
        "own name for it and lists it as %s; it leaves the place it lies in "
        "now. A file that lies in the series' folder already stays where it "
        "is and is only listed")
OWN_BY_NOW = ("The series room lists that file as the series' own by now "
              "(it took the file in, or this handle was used before): there "
              "is nothing to do for it. `butler series.status` shows which "
              "episode it is; `butler series.import` with \"path\" lists "
              "what is left at that place.")
TAKEN = ("The room takes the file in now: `butler series.status` with this "
         "season shows the episode with its file within a minute, and "
         "`butler watch.has` with the series' tvdb number and \"wait\": true "
         "says when the Watch room shows it. The room stops looking for an "
         "episode that has its file.")


def _others(app, ident):
    """The folders of every other series of the room, as (id, folder).
    Refused when the room's list cannot be read whole: an answer that is
    no list, that does not hold this series, or a row without its folder
    says nothing about whose a place is."""
    try:
        rows = STORE.get(app, "/series", timeout=keepers.PATIENCE)
    except Refused:
        raise Refused("unseen", UNSEEN, 503) from None
    if not isinstance(rows, list) or not all(
            isinstance(row, dict) and type(row.get("id")) is int
            and isinstance(row.get("path"), str) and row["path"].strip("/")
            for row in rows) or ident not in [row["id"] for row in rows]:
        raise Refused("unseen", UNSEEN, 503)
    return [(row["id"], row["path"].rstrip("/")) for row in rows if row["id"] != ident]


def fenced(app, ident, where):
    """`where` (the checked parts of a place, as the Files room names
    them) when a file there can become an episode of the series `ident`:
    in the inbox, or under tv/ outside every other series' folder: not in
    one, and not above one (the room lists a folder with all that lies
    below it). The whole place is held against each series' whole folder.
    Asked when a place is listed and again at every call with one of its
    files: in the half hour a handle lasts a folder can become a series'."""
    if where[0] == "inbox":
        return where
    if where[0] != "tv":
        raise Refused("fence", ONLY_THERE, 403)
    here = files.LIBRARY + "/".join(where)
    for other, folder in _others(app, ident):
        if (here == folder or here.startswith(folder + "/")
                or folder.startswith(here + "/")):
            raise Refused("other_title", ANOTHERS % other, 409)
    return where


def _place(ctx, ident):
    """The checked parts of "path", as the Files room names a place."""
    raw = ctx.args.raw("path")
    if isinstance(raw, str) and raw.strip("/") in filescare.LIBRARY:
        # the Files room's own sentence here is about making and deleting
        raise Refused("fence", ITSELF if raw.strip("/") in ("inbox", "tv")
                      else ONLY_THERE, 403)
    return fenced(ctx.app, ident, filescare._inside(ctx, "path"))


def run(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    season = ctx.args.whole("season", 0, parts.MAX_SEASON, required=False)
    number = ctx.args.whole("episode", 1, scopes.MAX_EPISODE, required=False)
    handle = ctx.args.text("file", 20, required=False)
    replace = ctx.args.flag("replace")
    series = parts.one(app, ident)
    place = _place(ctx, ident) if ctx.args.raw("path") is not None else None
    every = parts.episodes(app, ident, series)
    if place and handle:
        raise Refused("bad_args", "“path” of series.import lists the files of "
                      "a place; with “file” (one of the handles it gave) leave "
                      "it out. See `butler help series.import`.")
    if place:
        found = files.candidates(app, ident, (), every, place)
        return {"files": found, "count": len(found), "path": "/".join(place),
                "note": AT_PLACE if found else NOTHING_THERE}
    if not handle:
        rows = parts.in_season(parts.queue_rows(app, ident), season)
        found = files.candidates(app, ident, arrcare.finished(rows), every)
        if not found and arr.soon(app, rows):   # through, and the room is a minute behind
            return {"files": [], "count": 0, "note": arr.SOON}
        out = {"files": found, "count": len(found), "note": (
            LISTED if found else NO_FILE + " `butler "
            "series.status` shows what is on its way; `butler series.retry` "
            "with \"force\": true drops a download that cannot be used and "
            "searches again. A file that lies in the library's inbox or in "
            "the series' folder is listed with \"path\".")}
        # an import and a retry are tries: not named once none is made
        return tallies.over_note(app, scopes.Scope(ident, season), out,
                                 FILES if found else NO_FILE, parts.present(series))
    payload = arrcare.listed(STORE, app, handle, "seriesId", ident, "series")
    mark, lying = payload.get("mark") or {}, payload.get("place")
    if number is not None and season is None:
        raise Refused("bad_args", "“episode” of series.import needs “season”; "
                      "see `butler help series.import`.")
    if number is not None:
        parts.choose(series, [season])
        named = scopes.Scope(ident, season, [number])
        named.check(every)
        ids = sorted(named.ids(every))
    else:
        ids = [one for one in mark.get("episodeIds") or [] if type(one) is int]
    targets = [row for row in every if row.get("id") in ids
               and parts.label(row.get("seasonNumber"), row.get("episodeNumber"))]
    if not targets:
        raise Refused("no_match", "The room cannot tell which episode that "
                      "file is. Say it with \"season\" and \"episode\" in the "
                      "same errand.", 409)
    scope = scopes.Scope(ident, shape.whole(targets[0].get("seasonNumber")), [
        shape.whole(row.get("episodeNumber")) for row in targets
        if row.get("seasonNumber") == targets[0].get("seasonNumber")])
    # the files of the episodes themselves, whatever seasons they are in
    held = files.of_episodes(app, ident, targets, every)
    if lying:       # half an hour later: the place is still one to take from, the file not yet the series' own
        fenced(app, ident, lying.split("/"))
        if payload["import"].get("path") in files.own(app, ident):
            raise Refused("have", OWN_BY_NOW, 409)
    else:                               # a download's file is a try of its fetch
        tallies.may(app, scope)

    def do():
        out = arrcare.import_file(STORE, app, handle, {
            "seriesId": ident, "episodeIds": [row["id"] for row in targets]},
            "seriesId", ident)
        out["as"] = files.labels(targets)
        if lying:                       # one file, one episode: the handle is used up
            app.handles.drop(handle)
        out["note"] = TAKEN if lying else \
            "Follow it with `%s`." % tallies.acted(app, "import", scope)
        if held:                        # the old files' torrents keep copies of their own
            out.update(arr.old_copies(
                app, arr.after(lambda: scope.history(parts.history(app, ident), every)),
                payload["import"].get("downloadId")))
        return out

    if not held and not lying:
        return do()
    if held and not replace:
        raise arrcare.has_file("episode", ROOM)
    key = "series:%d:import:%s:%s" % (
        ident, handle, "-".join(str(row["id"]) for row in targets))
    if not held:                        # a file of the library: the second look of a move
        shown = arrcare.incoming(payload) or {}
        return sure.confirm(ctx, key, [sure.what(
            "file", shown.get("name"), size=shown.get("size"),
            quality=shown.get("quality"), problems=shown.get("problems"),
            at=lying, becomes="%s, %s" % (files.named(series),
                                          ", ".join(files.labels(targets))),
            then=THEN % ", ".join(files.labels(targets)))], do)
    also, maybe, _seen = arrcare.around(app, [row.get("path") for row in held])
    would = [files.what(
        "episode files", "%s, %s" % (files.named(series),
                                     ", ".join(files.labels(targets))), held,
        also=arrcare.beside_view(also), may_also=arrcare.beside_view(maybe),
        by=arrcare.incoming(payload), at=lying,
        then="the %s file takes their place; the files that are "
             "there now are deleted" % ("named" if lying else "downloaded")
             + arrcare.old_then(also, maybe))]
    return sure.confirm(ctx, "%s:%s:%s" % (
        key, files.mark(held), tally.fingerprint(also)), would, do)
