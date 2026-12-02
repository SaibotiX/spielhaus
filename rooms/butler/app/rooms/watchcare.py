# rooms/butler/app/rooms/watchcare.py — the care errands of the watch room
# (Jellyfin): what the user can do with a title in the room's own page.
# Delete a film, a series, a season or single episodes (the room deletes
# the files from the disk), mark a title as played or not played for the
# house's one user, and make the room read one title's data again.
#
# Deleting cannot be undone (the house has no backup), so it takes the
# second look of core/sure.py: the first call answers what would go, the
# second one, with the handle it gave, does it. It is also the way to take
# out a title the room lists although its file is gone from the disk
# (watch.has says "file": "gone").
#
# The butler's user is the room's administrator, so these errands are the
# fence. Every request is one of a fixed list: GET /Items for one id, GET
# /Shows/<id>/Episodes, DELETE /Items/<id>, POST or DELETE
# /UserPlayedItems/<id> and POST /Items/<id>/Refresh. Every id in a
# path is 32 hex characters, checked, and is one the room itself just
# named as a film, a series, a season or an episode. A film or a series is
# deleted only when it has a folder of its own inside a library folder; a
# season goes episode by episode, never as a folder, and it is marked as
# played the same way: the episodes the room holds of it, one by one, by
# the ids the room gives for them. Nothing here touches users, rights,
# keys, plugins or the library's folders.
#
# The room deletes a title's whole folder, not only the file it lists. So
# the second look shows, and its handle is bound to, what the Files room
# counts in that folder (rooms/arrcare.py folder()), and for episodes each
# file as the Files room has it (name, size, time of change). A handle
# given before something was moved into the folder, or before a file was
# replaced, is stale afterwards; and when the Files room cannot be asked,
# nothing is deleted, because the butler could not say what would go.

import posixpath

from core import client as clientmod
from core import shape, sure, tally
from core.opkit import Op, Refused

from rooms import arrcare, players, watch
from rooms import watchparts as parts

ROOM = watch.ROOM
TITLES = {"Movie": "film", "Series": "series", "Season": "season",
          "Episode": "episode"}
MAX_SEASON = 9999                       # as the series room's: a season can be a year
MAX_EPISODE = 5000
NAMED = 100                             # episode numbers in one call
DID = 12                                # lines of "did" shown
NOT_ALLOWED = ("The Watch room does not let the house's user delete (its "
               "right to delete media is off). That right is the operator's to "
               "give in the room's own page; the butler never changes a "
               "user's rights.")
UNSEEN = ("The butler cannot see what the Watch room would delete with this "
          "(the Files room does not answer, or the folder holds too much "
          "for one look), so it deletes nothing. `butler rooms` shows "
          "whether the Files room answers; the user can delete the title "
          "in the Watch room's own page.")
OUTSIDE = ("The Watch room keeps this title outside the library's folders, "
           "or loose in a library folder without a folder of its own, or it "
           "is a library folder itself: the butler deletes only a title "
           "that has its own folder inside them. `butler files.delete` "
           "takes a single file.")
AFTER = ("What was deleted is gone from the disk and cannot be brought "
         "back. %s `butler movies.add` or `butler series.add` wants it "
         "again; one that came from the web through the Tube room and was "
         "moved in by hand is fetched again with `butler tube.add`. A "
         "torrent's own copy of a download stays in the torrents "
         "room until that torrent is removed there with its files, so the "
         "disk may not get the room back at once.")
# added when "did" names such torrents (rooms/watchparts.py: leftover)
KEPT = (" \"did\" names each torrent this title's store fetched it with that "
        "is still in the torrent client, with the errand that removes it.")
# what "would" says of an entry whose file is gone already (no step that
# the answer then calls not needed)
GONE_THEN = ("its file is gone from the disk already: the Watch room takes "
             "the %s off its list and deletes what is left of its folder from "
             "the disk, with everything in it (\"folder\" counts it). The %s "
             "room is told only when it still knows the title; one that "
             "deleted it itself needs no telling")
TOLD = ("The %s room was asked to look at this title's folder now: within a "
        "minute it knows the files are gone and no longer looks for them "
        "(`butler %s.status` shows it).")
UNTOLD = {      # why no store was told (rooms/watchparts.py: told)
    "unasked": "The %(room)s room could not be told right now (it did not "
               "answer). It notices at the house's next hourly look at the "
               "folders and then no longer looks for the title; until then "
               "its status still says have.",
    "unknown": "No store had to be told: the %(room)s room does not know this "
               "title (any more), so nothing looks for it.",
    "no_number": "The Watch room's entry carried no number of the film or "
                 "series database (it was never matched), so the butler "
                 "cannot say which title of a store it was. A store that "
                 "still has the title notices at the house's next hourly "
                 "look at the folders and no longer looks for it then; "
                 "`butler movies.list` and `butler series.list` show whether "
                 "one has it."}


def _hex(value):
    """An id as the room writes it (32 hex characters), or None."""
    text = value.strip().replace("-", "").lower() if isinstance(value, str) else ""
    return text if watch.ITEM_ID.fullmatch(text) else None


def _given(ctx):
    """The "id" argument, checked: 32 hex characters."""
    name = ctx.op.name
    given = _hex(ctx.args.text("id", 40))
    if given is None:
        raise Refused("bad_args", "“id” of %s must be the 32 characters "
                      "watch.find and watch.has give; see `butler help %s`."
                      % (name, name))
    return given


def _item(ctx, client, kinds, fields="Path,ProviderIds,RecursiveItemCount"):
    """(the checked id, the room's entry) for the "id" argument; refused
    when the room has no such entry or it is not one of `kinds`."""
    name, given = ctx.op.name, _given(ctx)
    found = clientmod.as_dict(client.get("/Items", {
        "Ids": given, "Recursive": "true", "Fields": fields}))
    items = [item for item in clientmod.as_list(found.get("Items"))
             if _hex(item.get("Id")) == given]
    if not items:
        raise Refused("unknown", "The watch room has no title with that id; "
                      "`butler watch.find` gives the ids.", 404)
    if items[0].get("Type") not in kinds:
        raise Refused("not_a_title", "%s takes the id of a film or a series "
                      "(from watch.find or watch.has); this id is something "
                      "else in the Watch room." % name, 409)
    return given, items[0]


def _named(item):
    return shape.titled(shape.clean(item.get("Name"), 120) or "a title",
                        item.get("ProductionYear"))


def _bytes(item):
    return sum(shape.whole(source.get("Size"), 0)
               for source in clientmod.as_list(item.get("MediaSources")))


def _episodes(client, ident, season=None):
    """The episodes of a series that have a file inside the library (one
    the room only lists as missing has none), of one season when given."""
    params = {"Fields": "Path,MediaSources"}
    if season is not None:
        params["season"] = season
    found = clientmod.as_dict(client.get("/Shows/%s/Episodes" % ident, params,
                                         timeout=60.0))
    return [item for item in clientmod.as_list(found.get("Items"))
            if item.get("Type") == "Episode" and _hex(item.get("Id"))
            and players.place(item.get("Path"))
            and (season is None
                 or shape.whole(item.get("ParentIndexNumber")) == season)]


def _span(item):
    """(first, last) episode number one entry holds; (None, None) for none."""
    first = shape.whole(item.get("IndexNumber"))
    last = shape.whole(item.get("IndexNumberEnd"))
    return first, last if first is not None and last and last > first else first


def _label(item):
    season = shape.whole(item.get("ParentIndexNumber"))
    first, last = _span(item)
    if season is None or first is None:
        return shape.clean(item.get("Name"), 80) or "an episode"
    return "S%02dE%02d" % (season, first) + ("" if last == first else "-E%02d" % last)


def _numbers(ctx):
    numbers = ctx.args.items("episodes", NAMED, required=False)
    if any(type(number) is not int or not 0 <= number <= MAX_EPISODE
           for number in numbers):
        raise Refused("bad_args", "“episodes” of %s must be a list of "
                      "episode numbers (whole numbers from 0 to %d); see "
                      "`butler help %s`." % (ctx.op.name, MAX_EPISODE, ctx.op.name))
    return sorted(set(numbers))


def _season_files(client, ident, season, numbers):
    """The entries of a season (or of the episodes named) that would go."""
    rows = _episodes(client, ident, season)
    if numbers:
        def holds(row, number):
            first, last = _span(row)
            return first is not None and first <= number <= last
        lost = [number for number in numbers
                if not any(holds(row, number) for row in rows)]
        if lost:
            raise Refused("unknown", "The Watch room holds no file for %s "
                          "asked for in that season of this series; `butler "
                          "watch.episodes` shows what it holds." % (
                              "the episode" if len(numbers) == 1 else
                              "%d of the %d episodes" % (len(lost), len(numbers))), 404)
        rows = [row for row in rows if any(holds(row, number) for number in numbers)]
    if not rows:
        raise Refused("nothing", "The Watch room holds no file of that season "
                      "of this series; `butler watch.episodes` shows what it "
                      "holds.", 409)
    return rows


def _pins(app, rows):
    """Each entry's own file as the Files room has it: [[id, name, size,
    changed]], size and time None for a file that is gone. The handle of
    the second look is bound to this, so a file replaced or moved since
    the look makes it stale. Refused when the Files room cannot say."""
    held, cut, pins = {}, {}, []
    for row in rows:
        folder, _, name = players.place(row.get("Path")).rpartition("/")
        if folder not in held:
            try:
                found = players.listing(app, folder)
            except Refused as refused:
                if refused.error != "unknown":
                    raise Refused("unseen", UNSEEN, 503) from None
                found = {}
            cut[folder] = bool(found.get("more_files"))
            held[folder] = {one.get("name"): one for one in found.get("files") or ()
                            if isinstance(one, dict)}
        seen = held[folder].get(shape.clean(name, 200))
        if seen is None and cut[folder]:
            raise Refused("unseen", UNSEEN, 503)
        pins.append([_hex(row.get("Id")), name, (seen or {}).get("size"),
                     (seen or {}).get("changed")])
    return pins


def _delete(ctx):
    app = ctx.app
    _given(ctx)
    season = ctx.args.whole("season", 0, MAX_SEASON, required=False)
    numbers = _numbers(ctx)
    if numbers and season is None:
        raise Refused("bad_args", "“episodes” of watch.delete needs “season”; "
                      "see `butler help watch.delete`.")
    client = watch._client(app)
    ident, item = _item(ctx, client, ("Movie", "Series"))
    whole = item.get("Type") == "Series"
    if not whole and (season is not None or numbers):
        raise Refused("bad_args", "“season” and “episodes” of watch.delete go "
                      "only with a series' id; see `butler help watch.delete`.")
    name = _named(item)
    if season is not None:
        rows = _season_files(client, ident, season, numbers)
        targets = [(_hex(row.get("Id")), _label(row)) for row in rows]
        pins = _pins(app, rows)
        # the room deletes what lies beside an episode under its name too
        also = arrcare.beside(app, [row.get("Path") for row in rows])
        would = [sure.what(
            "episodes of a series", name, season=season, files=len(rows),
            episodes=", ".join(label for _, label in targets[:DID])
            + (" and %d more" % (len(rows) - DID) if len(rows) > DID else ""),
            size=shape.size(sum(_bytes(row) for row in rows)),
            gone=sum(1 for pin in pins if pin[2] is None) or None,
            also=arrcare.beside_view(also),
            then="the Watch room deletes these episode files from the disk%s; "
                 "the series room is then asked to look at the folder and no "
                 "longer looks for them" % (arrcare.BESIDE_THEN if also else ""))]
        target = "item:%s:s%d:%s:%s" % (
            ident, season, ",".join(str(number) for number in numbers) or "all",
            tally.fingerprint([pins, also]))
    else:
        path = item.get("Path") if isinstance(item.get("Path"), str) else ""
        where = players.place(path)
        folder = path if whole else posixpath.dirname(path)
        if where is None or players.place(folder) is None:
            raise Refused("outside", OUTSIDE, 409)
        inside = arrcare.folder(app, folder)
        if inside is None:
            raise Refused("unseen", UNSEEN, 503)
        gone = players.on_disk(app, where, folder=whole) is False
        targets = [(ident, name)]
        would = [sure.what(
            TITLES[item["Type"]], name, file="gone" if gone else None,
            episodes=shape.whole(item.get("RecursiveItemCount")) if whole else None,
            folder=inside,
            then=(GONE_THEN % (("series", "series") if whole else ("film", "movies"))
                  if gone else
                  "the Watch room deletes the series' whole folder from the "
                  "disk, every season and whatever else is in it (\"folder\" "
                  "counts it), and takes the series off its list; the series "
                  "room is then asked to look at the folder and no longer "
                  "looks for those episodes" if whole else
                  "the Watch room deletes the film's folder from the disk "
                  "with everything in it (\"folder\" counts it) and takes "
                  "the film off its list; the movies room is then asked to "
                  "look at the folder and no longer looks for it"))]
        target = "item:%s:all:%s:%s" % (ident, gone, inside)

    def do():
        did = []
        for one, label in targets:
            answer = client.request("DELETE", "/Items/%s" % one,
                                    also=(401, 403, 404))
            if answer.status in (401, 403):
                raise Refused("not_allowed", NOT_ALLOWED + (
                    " %d of %d were deleted before the room said so."
                    % (len(did), len(targets)) if did else ""), 403)
            did.append(("was gone already: %s" if answer.status == 404
                        else "deleted: %s") % label)
        for key in watch.WHAT:
            number = watch._number(item, key)
            if number:
                app.tally.close(ROOM, "%s:%d" % (key.lower(), number))
        # the whole title: what its store's finished torrents keep (leftover)
        kept = parts.leftover(app, item) if season is None else []
        out = shape.listing("did", did + kept, DID)
        room, why = parts.told(app, item)   # the store looks at the folder now
        out["note"] = AFTER % (UNTOLD[why] % {"room": room} if why
                               else TOLD % (room, room)) + (KEPT if kept else "")
        return out

    return sure.confirm(ctx, target, would, do)


def _mark_one(client, user, ident, played):
    """Set or take away the played mark of one entry; the room's answer."""
    method = "POST" if played else "DELETE"
    answer = client.request(method, "/UserPlayedItems/%s" % ident,
                            {"userId": user})
    return clientmod.as_dict(client.value(answer)) if answer.body.strip() else {}


def _mark(ctx, played):
    client = watch._client(ctx.app)
    name = ctx.op.name
    season = ctx.args.whole("season", 0, MAX_SEASON, required=False)
    numbers = _numbers(ctx)
    if numbers and season is None:
        raise Refused("bad_args", "“episodes” of %s needs “season”; see "
                      "`butler help %s`." % (name, name))
    ident, item = _item(ctx, client, tuple(TITLES))
    user = client.auth.token(client)[1]
    kind, word = TITLES[item["Type"]], "played" if played else "not played"
    if season is not None:
        if kind != "series":
            raise Refused("bad_args", "“season” and “episodes” of %s go only "
                          "with a series' id; see `butler help %s`." % (name, name))
        # a season, or episodes of it: the entries the room holds, one by one
        rows = _season_files(client, ident, season, numbers)
        for row in rows:
            _mark_one(client, user, _hex(row.get("Id")), played)
        labels = [_label(row) for row in rows]
        return {"played": played, "kind": "episodes" if numbers else "season",
                "title": shape.clean(item.get("Name"), 120), "season": season,
                "count": len(rows),
                "episodes": ", ".join(labels[:DID]) + (
                    " and %d more" % (len(labels) - DID) if len(labels) > DID else ""),
                "note": "These episodes are now marked as %s (the ones the "
                        "Watch room holds a file of)." % word}
    found = _mark_one(client, user, ident, played)
    out = {"played": found["Played"] if isinstance(found.get("Played"), bool)
           else played, "kind": kind,
           "title": shape.clean(item.get("Name"), 120)}
    if kind in ("series", "season"):
        out["note"] = "Every episode of this %s is now marked as %s." % (kind, word)
    return {key: value for key, value in out.items() if value is not None}


def _played(ctx):
    return _mark(ctx, True)


def _unplayed(ctx):
    return _mark(ctx, False)


def _refresh(ctx):
    client = watch._client(ctx.app)
    ident, item = _item(ctx, client, tuple(TITLES))
    client.request("POST", "/Items/%s/Refresh" % ident, {
        "metadataRefreshMode": "FullRefresh", "imageRefreshMode": "FullRefresh",
        "replaceAllMetadata": "false", "replaceAllImages": "false"})
    parts.refreshed(ctx.app, ident, now=True)   # watch.has goes on from here
    return {key: value for key, value in {
        "refreshing": True, "kind": TITLES[item["Type"]],
        "title": shape.clean(item.get("Name"), 120),
        "note": "The room reads this title's files again and fetches the "
                "data and pictures it lacks (through the VPN tunnel); that "
                "takes about a minute. Nothing it already has is replaced, "
                "so a wrong match stays: that one %s." % watch.IDENTIFY,
    }.items() if value is not None}


ID = "id: the title's id from watch.find or watch.has."
OPS = [
    Op("watch.delete", _delete, '\'{"id": "<32 characters>"}\'',
       "Delete a film, a series, a season or episodes in the Watch room: "
       "the room deletes the files from the disk. Two calls: the first "
       "only says what would go.",
       details=(ID + " A film's id deletes the film; a series' id alone "
                "deletes the whole series with every season.",
                "season: with a series' id, only this season (0 is the "
                "specials); episodes: with season, only these episode "
                "numbers, a list of up to 100.",
                "The first call answers \"would\" and a \"confirm\" handle "
                "and does nothing. A film or a series goes with its whole "
                "folder: \"folder\" counts the files, folders and size the "
                "Files room sees in it, which is what is deleted. Check "
                "\"would\" against what the user asked for, then run the "
                "same errand with \"confirm\" added. It cannot be undone: "
                "the house has no backup.",
                "For a season or episodes, \"also\" names what lies beside "
                "the episode files under the same name (a picture, a data "
                "file, subtitles): the room deletes those with them.",
                "The handle is good only while the folder (or, for "
                "episodes, each file) is as it was at the first call. A "
                "film that lies loose in a library folder is not deleted "
                "here, and nothing is while the Files room does not answer.",
                "The store that fetched the title is asked to look at its "
                "folder right after the delete: it then knows the files are "
                "gone and no longer looks for them (the note says whether "
                "it could be told; a delete made in the Watch room's own "
                "page is found by the house's hourly look at the folders). "
                "To delete a film or a series the house fetched, "
                "movies.delete and series.delete are the better errands: "
                "they also end its downloads and take it out of the store.",
                "After a film or a whole series went, \"did\" names each "
                "finished torrent its store fetched it with that the torrent "
                "client still holds: such a torrent keeps a copy of its own "
                "on the disk, and the line gives the torrents.cancel that "
                "removes it. A store that no longer knows the title names "
                "none: `butler torrents.list` with \"show\": \"done\" "
                "lists what is there.",
                "A title watch.has reports with \"file\": \"gone\" is taken "
                "off the room's list this way; \"would\" says so, and "
                "\"folder\" what its folder still holds.",
                sure.limit_words("deletions")),
       example='butler watch.delete \'{"id": "<32 characters>", "season": 1, '
               '"episodes": [3, 4]}\'',
       keys=("id", "season", "episodes") + sure.KEYS),
    Op("watch.played", _played, '\'{"id": "<32 characters>", "season": 1}\'',
       "Mark a film, a whole series, one season of it or single episodes "
       "as played, for the house's one user.",
       details=(ID + " A film's id marks the film; a series' id alone marks "
                "every episode of the series.",
                "season: with a series' id, only this season (0 is the "
                "specials); episodes: with season, only these episode "
                "numbers, a list of up to 100, like [2, 3]. What is marked "
                "are the episodes the Watch room holds a file of "
                "(watch.episodes shows them, with what is played).",
                "watch.unplayed takes the mark away again, with the same "
                "arguments."),
       example='butler watch.played \'{"id": "<32 characters>", "season": 1, '
               '"episodes": [2]}\'',
       keys=("id", "season", "episodes")),
    Op("watch.unplayed", _unplayed, '\'{"id": "<32 characters>", "season": 1}\'',
       "Mark a film, a whole series, one season of it or single episodes "
       "as not played.",
       details=(ID, "season, episodes: as in watch.played."),
       keys=("id", "season", "episodes")),
    Op("watch.refresh", _refresh, '\'{"id": "<32 characters>"}\'',
       "Make the Watch room read one title's files and data again (a film, "
       "a series with its episodes).",
       details=(ID, "It fills in missing data and pictures and replaces "
                    "nothing that is there. Use it for a title watch.has "
                    "reports with \"matched\": false and no number, or one "
                    "that shows without its picture.",
                "It does not wait for the room, which takes about a minute; "
                "watch.has (one look) shows what the room then has."),
       keys=("id",)),
]
