# rooms/butler/app/rooms/tubecare.py — the care errands of the tube room
# (MeTube): what the user can do with a row of the room's own page. Delete
# an entry that has ended together with its file, cancel a download that
# is on its way, and stop following a channel or playlist.
#
# Deleting cannot be undone (the house has no backup), so it takes the
# second look of core/sure.py: the first call answers what would go, the
# second one, with the handle it gave, does it. Cancelling ends something
# that is only on its way, and a channel can be followed again: neither
# needs a second look.
#
# The room does not always end a download it was told to cancel: one it
# was only preparing, or one that was nearly through, can finish all the
# same, and the room then keeps its file without an entry (tube.delete
# cannot reach it). So tube.cancel waits until the room's line no longer
# shows what it cancelled, says when one ended as a finished entry after
# all, and looks into the Tube folder for a fresh file under the name of
# what it cancelled. It deletes nothing itself: it names the file and the
# errand that takes it.
#
# MeTube has no login at all, so the short list of calls here is the only
# fence: /delete with the address of an entry the room itself lists (never
# one it does not list), and /subscriptions/delete with the id of a
# subscription the room itself lists, checked letter by letter. Nothing
# here changes a subscription or a setting of the room, and its cookie
# routes are never called by any errand.

import posixpath
import re

from core import client as clientmod
from core import shape, sure, tally
from core.opkit import Op, Refused
from rooms import files
from rooms import tubenames as names
from rooms import tubeparts as parts
from rooms import tubesend as send
from rooms import tubesets as sets
from rooms import tubewait as wait

ROOM = parts.ROOM
# A subscription's id as MeTube makes it (a random UUID).
SUB_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
GRACE = ("The room ends a running download within about fifteen seconds; "
         "`butler tube.list` no longer shows it then.")
SETTLE_WAIT, SETTLE_EVERY = 20.0, 4.0   # how long a cancel waits for the room's line
FRESH = 120.0                           # a file changed this long before the add is not its own
FINISHED = ("It had finished before the cancel took hold: the room lists it "
            "under \"done\" with its file. `butler tube.delete` with its url "
            "takes the entry and the file out (two calls).")
LEFT = ("The room had fetched this before the cancel took hold and kept the "
        "file without an entry, so tube.delete cannot reach it: `butler "
        "files.delete` with its \"path\" takes it (two calls), when the "
        "user does not want it.")
ENDED = ("These had ended before the cancel came, so there was nothing to "
         "cancel. A finished one is saved: its \"path\" is the file's place "
         "in the Files room, and `butler tube.delete` with its url takes the "
         "entry and the file out (two calls). A file an earlier cancel "
         "called \"left_behind\" is the file of that entry now when the "
         "paths are the same: take it out with tube.delete then, not with "
         "files.delete. A failed one has its cause in `butler tube.list`.")
MAY_FINISH = (" A download the room had already begun can still finish in "
              "the background within a minute or two. Its file then lies "
              "under tube/ without an entry: `butler files.list '{\"path\": "
              "\"tube\"}'` shows it (changed after the add), and `butler "
              "files.delete` takes it.")


def _tell(app, path, body):
    """One POST the room answers at once (it reads no page for it): its
    refusal raised in the house's words."""
    value = clientmod.as_dict(parts.client(app).post(path, body))
    if str(value.get("status") or "").lower() == "error":
        raise parts.refusal(value.get("msg"))


def _after(app):
    """The room's lists after a change, {} when it cannot be asked just
    then (the change itself was taken)."""
    try:
        return parts.history(app)
    except Refused:
        return {}


def _on_disk(app, path):
    """Whether the Files room still has a finished entry's file at its
    place ("tube/..."): (True or False, how many other files lie in the
    same folder of its own), or (None, 0) when that cannot be known (the
    room names no plain path, or the Files room cannot be asked). A file
    that files.move took into the music library is no longer there."""
    if not isinstance(path, str):
        return None, 0
    where = path.split("/")
    try:
        found = files.look(app, where[:-1])
    except Refused:
        return None, 0
    if found is None:
        return False, 0
    there = where[-1] in found[1]
    others = len(found[1]) - there if len(where) > 2 else 0
    return there, others


def _delete(ctx):
    app = ctx.app
    url = send.url_arg(ctx, listed=True)
    lists = parts.history(app)
    entry = parts.by_url(parts.newest_first(lists["done"])).get(url)
    if entry is None:
        if url in parts.by_url(lists["queue"] + lists["pending"]):
            raise Refused("on_its_way", "That one has not ended: `butler "
                          "tube.cancel` ends a download that is on its way. "
                          "tube.delete is for an entry under \"done\".", 409)
        raise Refused("unknown", "The room has no ended entry with that "
                      "address; `butler tube.list` shows them under "
                      "\"done\" with their url (a row that has a \"handle\" "
                      "is named by that: its url is not shown whole).", 404)
    row = parts.row(entry)
    has_file = bool(row.get("file"))
    there, others = _on_disk(app, row.get("path")) if has_file else (None, 0)
    if has_file and there is False:
        then = ("only the entry leaves the room's list: the Files room has "
                "no file at that place any more (it was moved elsewhere, or "
                "deleted), and a file that was moved is not touched")
    elif has_file:
        then = ("the entry leaves the room's list and its file is deleted "
                "from the library, with its chapter and subtitle files"
                + ("" if there else " (whether it is still at that place "
                   "could not be seen: the Files room does not answer)")
                + ("; the %d other files in its folder are not the entry's "
                   "and stay (`butler files.delete` takes the folder)"
                   % others if others else ""))
    else:
        then = "only the entry leaves the room's list: it has no file"
    would = [sure.what(
        "sound" if row.get("kind") == "audio" else "video",
        row.get("title") or "an entry", state=row.get("state"),
        file=row.get("file"), path=row.get("path"),
        size=shape.size(entry.get("size")) if there is not False else None,
        on_disk=there if has_file else None, then=then)]

    def do():
        _tell(app, "/delete", {"ids": [url], "where": "done"})
        after = _after(app)
        left = parts.by_url(after.get("done") or []).get(url)
        if left is not None and left.get("timestamp") == entry.get("timestamp"):
            raise Refused("room_refused", "The tube room still lists that "
                          "entry: it did not delete it. Tell the user.", 502)
        app.tally.close(ROOM, wait.key([url]))
        if after:
            sets.gone(app, after)       # a set this was the last entry of
        return {"deleted": True,
                "note": "The entry is gone from the room's list%s. A "
                        "followed channel does not fetch it again."
                        % (", and the room deleted its file"
                           if has_file and there is not False else "")}

    target = "done:" + tally.fingerprint([url, entry.get("timestamp"),
                                          entry.get("status"),
                                          entry.get("filename"), there])
    return sure.confirm(ctx, target, would, do)


def _plain(text):
    """A name as it is compared: its letters and digits, lower case."""
    return "".join(char for char in str(text or "").casefold() if char.isalnum())


def _names(entry):
    """(the file an entry names, the names it goes by as _plain() gives
    them: its file's name without ending and format mark, and its title)."""
    name = posixpath.basename(str(entry.get("filename") or "").replace("\\", "/"))
    stem = re.sub(r"\.f\d+$", "", posixpath.splitext(name)[0])
    return name, [key for key in (_plain(stem), _plain(entry.get("title")))
                  if len(key) >= 4]


def _left_behind(app, entry, others):
    """The files in the Tube folder that carry the name of a cancelled
    entry and changed since it was added: [{"path", "size"}]. Only looked
    for, never touched. A file that one of `others` (the entries the room
    still lists) names, or whose name fits one of them better, is theirs,
    and so is one that is still being written. [] when the room gave the
    entry no name yet, or the Files room cannot be asked."""
    _name, keys = _names(entry)
    added = parts.seconds(entry.get("timestamp"))
    folder = [part for part in str(entry.get("folder") or "").split("/") if part]
    if not keys or added is None or not all(parts._piece(part) for part in folder):
        return []
    try:
        held = files.changed(app, [parts.LIBRARY] + folder) or {}
    except Refused:
        return []
    theirs = [_names(one) for one in others]
    found = []
    for one, (size, when) in sorted(held.items()):
        stem = _plain(posixpath.splitext(one)[0])
        mine = max((len(key) for key in keys if stem.startswith(key)), default=0)
        if (not mine or when is None or when < added - FRESH
                or one.endswith((".part", ".ytdl"))
                or any(one == name or any(len(key) > mine and stem.startswith(key)
                                          for key in rivals)
                       for name, rivals in theirs)):
            continue
        found.append({"path": "/".join([parts.LIBRARY] + folder
                                       + [shape.clean(one, 200)]),
                      "size": shape.size(size)})
    return found


def _settled(app, found):
    """The room's lists once its line no longer shows the cancelled
    addresses, or after SETTLE_WAIT seconds; {} when it cannot be asked."""
    started = app.clock()
    while True:
        lists = _after(app)
        left = parts.by_url(lists.get("queue") or [])
        if not any(url in left for url in found) \
                or app.clock() - started >= SETTLE_WAIT:
            return lists
        app.sleep(SETTLE_EVERY)


def _cancel(ctx):
    app = ctx.app
    named = send.one_or_more(ctx, listed=True)
    lists = parts.history(app)
    on_way = parts.by_url(lists["queue"] + lists["pending"])
    running = parts.by_url(lists["queue"])
    found, missing = [], []
    for given in named:
        listed = [given] if given in on_way else [
            url for url in parts.listed_as(app, given) if url in on_way]
        found += [url for url in listed if url not in found]
        if not listed:
            missing.append(given)
    out = {"cancelled": [], "count": len(found)}
    if not found:                       # said as every errand says it that changed nothing
        out["did"] = ["nothing: none of these was on its way"]
    if found:
        _tell(app, "/delete", {"ids": found, "where": "queue"})
        for urls in (named, found):
            app.tally.close(ROOM, wait.key(urls))
        for url in found:
            parts.cancelled(app, url, True)
        after = _settled(app, found)
        if after:
            sets.gone(app, after)       # a set of which nothing is left to follow
        ended = parts.by_url(parts.newest_first(after.get("done") or []))
        listed = [one for name in parts.PARTS for one in after.get(name) or []
                  if one.get("url") not in found]
        for url in found:
            entry, row = on_way[url], parts.row(on_way[url], on_way=True)
            told = {name: row[name] for name in ("title", "url") if name in row}
            done = ended.get(url)
            if (done is not None and done.get("status") == "finished"
                    and done.get("timestamp") == entry.get("timestamp")):
                told["finished"], told["note"] = True, FINISHED
                if "url_note" in row:   # tube.delete takes its handle
                    told["url_note"] = row["url_note"]
                    names.handled(app, told, url)
            elif url in running:
                left = _left_behind(app, entry, listed)
                if left:
                    told["left_behind"], told["note"] = left, LEFT
            out["cancelled"].append(told)
        if any(url in parts.by_url(after.get("queue") or []) for url in found):
            out["note"] = GRACE
        if any(url in running for url in found):
            out["note"] = (out.get("note", "") + MAY_FINISH).strip()
    ended = parts.by_url(parts.newest_first(lists["done"]))
    over = []                           # what was named and had ended already
    for given in list(missing):
        there = [url for url in [given] + parts.listed_as(app, given) if url in ended]
        for url in there:
            row = parts.row(ended[url])
            told = {name: row[name] for name in ("title", "url", "url_note", "path",
                                                 "cause") if name in row}
            told["finished" if row.get("state") == "finished" else "failed"] = True
            over.append(names.handled(app, told, url))
        if there:
            missing.remove(given)
    if over:
        out["already_ended"], out["ended_note"] = over, ENDED
    if missing:
        out["not_on_its_way"] = [names.shown(url) for url in missing]   # never a login
        out["missing_note"] = (
            "Nothing with these addresses is downloading or waiting, so "
            "nothing was cancelled for them (`butler tube.list` shows the "
            "room's line; an entry that has ended is taken out with `butler "
            "tube.delete`).")
    return out


def _unfollow(ctx):
    app = ctx.app
    url = send.url_arg(ctx, listed=True)

    def rows():
        return [row for row in clientmod.as_list(
            parts.client(app).get("/subscriptions")) if row.get("url") == url]

    found = rows()
    ids = [row["id"] for row in found if isinstance(row.get("id"), str)
           and SUB_ID.fullmatch(row["id"])]
    if not ids:
        raise Refused("unknown", "The room follows nothing with that "
                      "address; `butler tube.following` shows what it "
                      "follows, each with its url.", 404)
    _tell(app, "/subscriptions/delete", {"ids": ids})
    if rows():
        raise Refused("room_refused", "The tube room still follows that "
                      "address: it did not take it out. Tell the user.", 502)
    return {key: value for key, value in {
        "unfollowed": True, "name": names.title(found[0].get("name"), url),
        "note": "Its new uploads are no longer fetched. What was fetched so "
                "far stays in the library, and a download of it that is on "
                "its way goes on (`butler tube.cancel` ends that one). "
                "`butler tube.follow` follows it again.",
    }.items() if value is not None}


OPS = [
    Op("tube.delete", _delete, '\'{"url": "https://..."}\'',
       "Delete an entry that has ended (finished or failed) from the room's "
       "list, together with its file in the library. Two calls: the first "
       "only says what would go.",
       details=("url: the url of the entry, as tube.list shows it under "
                "\"done\" (its \"handle\" where the row has one).",
                "The first call answers \"would\" and a \"confirm\" handle "
                "and does nothing. Check \"would\" against what the user "
                "asked for, then run the same errand with \"confirm\" "
                "added. It cannot be undone: the house has no backup.",
                "A file that files.move took elsewhere (into the music "
                "library) is not touched: then only the entry goes, and "
                "\"would\" says so (\"on_disk\": false; the Files room is "
                "asked whether the file is still at its place). A failed "
                "entry has no file. Of an address that brought several "
                "files, the room deletes the one its row names; the others "
                "stay in their folder.",
                sure.limit_words("deletions")),
       example='butler tube.delete \'{"url": "https://...", '
               '"confirm": "c-7k2m9x4p"}\'',
       keys=("url",) + sure.KEYS),
    Op("tube.cancel", _cancel, '\'{"url": "https://..."}\'',
       "End a download that is on its way: one that runs, one that waits "
       "in the room's line or for a start, or an upcoming live stream.",
       details=("url: its url, as tube.list shows it (its \"handle\" where "
                "the row has one); or urls: a list of 1 to %d." % send.URLS_CAP,
                "It leaves the room's line and what was fetched of it so "
                "far is thrown away; nothing that is in the library is "
                "touched. tube.add fetches it anew, which counts as one "
                "of the %d tries an address has in two hours." % parts.RETRIES,
                "The room cannot always stop what it had begun: a download "
                "that was nearly through, or one it was only preparing, "
                "can finish all the same. The answer says so when it sees "
                "it: \"finished\": true (the entry is under done; "
                "tube.delete takes it; an address that had ended before the "
                "cancel came is under \"already_ended\", a finished one "
                "with its \"path\") or \"left_behind\" (a file under "
                "tube/ that belongs to no entry, with the path for "
                "files.delete). One that finishes later is found with "
                "files.list of tube.",
                "A wait that followed exactly these addresses ends with "
                "them."),
       keys=("url", "urls")),
    Op("tube.unfollow", _unfollow, '\'{"url": "https://..."}\'',
       "Stop following a channel or playlist: its new uploads are no "
       "longer fetched.",
       details=("url: its url, as tube.following shows it (its \"handle\" "
                "where the row has one).",
                "What was fetched stays in the library; tube.follow "
                "follows it again."),
       keys=("url",)),
]
