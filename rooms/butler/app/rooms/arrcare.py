# rooms/butler/app/rooms/arrcare.py — what the care errands of the three
# stores share (rooms/moviescare.py, seriescare.py, musiccare.py; the same
# family of program as in rooms/arr.py): the room's own health list, its
# blocklist, a held-back release started now, a queued search cancelled,
# and a finished download put into the library by hand.
#
# Care errands do what the user can do in a room's own page. What stays
# out of reach, here and in every care module: a key, a password or a
# download address in any answer, and the settings of a room's login, its
# address, its indexers, its download clients and its notifications (they
# hold keys and are part of the house's protection). An errand that
# deletes or replaces something goes through the second look
# (core/sure.py); these helpers destroy nothing by themselves.

import math

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import arr, clientparts, filescare
from rooms.arrbeside import (BESIDE_THEN,
                             KEPT, LIBRARY, MAYBE_OLD, MAYBE_THEN, NOT_SEEN,
                             NOT_SWEPT, SWEPT, VIDEO, around, beside,
                             beside_view, old_then, sweep_beside)
from rooms.arrqueue import finished  # the stores ask for it here

BLOCKED_SHOWN = 40
BLOCKED_PAGES, BLOCKED_PAGE = 5, 500    # how much of a blocklist is read to find one entry
BLOCKED_NOTE = ("A blocked release failed before, or was dropped by a retry: "
                "the room does not take that same post again. Another post "
                "with the same name (a repost, or an older post: it was "
                "posted at another time) is a different release to the room, "
                "and it may take that one. `butler %s.unblock` with its "
                "\"entry\" lets the room take a blocked one once more.")
# What a store does with a release that was taken in place of a file that
# is there (a copy of the same quality goes in by itself; only one the
# room rates lower is held back).
# how a replacement is followed: by the title's own wait where the room has
# one for it (rooms/arrswap.py: waited), else by its status alone
WAITS = ("`%(wait)s` follows the replacement: it comes back when the new "
         "file is in, when the download is stuck or gone, or after four "
         "minutes with how far it is (\"replacement\" says which, and "
         "not moving for a download that has stopped changing: after the "
         "third such check the wait comes back at once). It counts no "
         "check and no try of a fetch, and `butler pending` does not list "
         "it: the old file is there until the new one is in. `%(status)s` "
         "shows the same at one look.")
NO_WAIT = ("No wait follows a replacement: the old file is there until "
           "the new one is in, so `%(wait)s` says have all along, and "
           "`butler pending` does not list it. `%(status)s` shows the "
           "download under \"downloads\" and, once it is in, the import "
           "in \"history\".")
REPLACING = ("%(follow)s The room puts the new file in the old one's "
             "place by itself when it rates it at least as high (the same "
             "quality counts). Only when it rates it lower does the download "
             "end as stuck: `butler %(room)s.import` with \"replace\": true "
             "then puts it in by hand.")
REPLACE_HELP = ("The room puts the new file in place of the old one by "
                "itself when it rates it at least as high; a release of the "
                "same quality goes in like that. Only one it rates lower "
                "ends as stuck, and %s.import with \"replace\": true puts "
                "that one in by hand.")
# A changed profile starts no search, and the help says so: "the room
# then looks for releases of that profile" would read as if one began.
SET_HELP = ("The change itself starts no search: the room judges by the new "
            "profile from then on, in what is newly posted and in its next "
            "search. `butler %(room)s.retry` searches now; `butler "
            "%(room)s.releases` shows how the indexers' rows stand under "
            "the new profile.")
# ... and so must the first call of a set that asks before it changes (its
# "would"): "the room looks for releases of the new profile for every
# wanted episode" reads as a search over a whole season. No retry is
# named: this is said of a title that has its files, and a retry of such
# a title answers "nothing: it is in the library already".
SET_THEN = ("only the profile changes: no search starts. The room judges by "
            "the new profile from then on: when a release that is newly "
            "posted fits it better than what is there, the room takes it by "
            "itself, and %(files)s deleted and the new %(new)s put in "
            "%(place)s place. `butler %(room)s.releases` with \"replace\": "
            "true shows what the indexers have right now")
HAS_FILE = ("This %(what)s has its file%(s)s already, so there is nothing "
            "missing to import. `butler %(room)s.import` with \"replace\": "
            "true lists the finished downloads that could take %(their)s "
            "place and, with one of them, puts it in (two calls).")


def has_file(what, room, several=False):
    """The refusal of an import by hand for something that is there, when
    "replace" was not given: it names the same errand with it."""
    return Refused("have", HAS_FILE % {
        "what": what, "room": room, "s": "s" if several else "",
        "their": "their" if several else "its"}, 409)


def no_address(text, cap=300):
    """A room's message as one line without an address, a magnet link, a
    key, a hash, a job id or a folder in it (rooms/clientparts.py)."""
    return clientparts.said(text, cap)


def folder(app, path):
    """What a title's folder holds on the disk, as the Files room counts
    it: {"files", "folders", "size", "bytes"}. A store that deletes a
    title deletes its whole folder, so this, and not only the file the
    store knows, is what goes; it belongs into "would" and into the target
    of the second look (a file moved into the folder after the look, or
    one swapped for another, then makes the handle stale: "bytes" is
    exact). All zero when no such folder is there. None when what it
    holds is not known: `path` (as the store writes it:
    "/library/movies/A Film (1999)") is not a folder inside the library,
    the Files room cannot be asked, or it lists the folder and does not
    show what is in it. None must never be told as "empty"."""
    if not isinstance(path, str) or not path.startswith(LIBRARY):
        return None
    try:
        count, folders, size = filescare._measure(app, filescare.fence(
            path[len(LIBRARY):].strip("/").split("/")))
    except Refused:
        return None
    return {"files": count, "folders": folders, "size": shape.size(size),
            "bytes": size}


# A store counts the failures of its own requests to each indexer and
# leaves one that failed alone for a while (longer each time, up to a
# day). Its health list goes on saying so for hours after the indexer
# works again, and its searches skip it; the store's own test of its
# indexers ends that for every one that answers. So a store can skip the
# one indexer that has what is wanted while the indexers room calls all of
# them working: LEFT_ALONE says why and what to do.
INDEXER_CHECKS = ("indexerstatuscheck", "indexerlongtermstatuscheck")
LEFT_ALONE = ("An indexer this list calls unavailable is one this room has "
              "stopped asking: its own requests to it failed, and it leaves "
              "such an indexer alone for a while (longer after each failure, "
              "a day at most) before it tries it again by itself. Its "
              "searches skip that indexer until then, also while the "
              "indexers room says it works (`butler indexers.test`): both "
              "can be true. `butler %(room)s.health '{\"recheck\": true}'` "
              "makes this room test its indexers now and take up at once "
              "every one that answers.")
RECHECKED = ("The room tested its own indexers: every one that answered is "
             "asked again from now on. Its health list follows a minute or "
             "two later, so the list in this answer may still name one.")
# A recheck that is left alone says from when one is taken again, as a
# confirm handle says until when it is good: an age and a rate alone leave
# the sum to the one who asked.
RECHECK_SOON = ("The room was asked to test its indexers %(ago)s ago; the "
                "butler asks for that at most once in %(every)s (it is one "
                "request to every indexer), whatever came of it. The next "
                "one is taken from %(next)s on (UTC, as `date -u` says it).")
RECHECK_EVERY, RECHECK_TIMEOUT = 600.0, 240.0


def recheck(store, app):
    """Make the store test its own indexers (its page calls that "test
    all": one request to each), at most once in ten minutes: the store
    takes up at once every one that answers. Only a verdict and the
    reasons are read from its answer, the reasons without addresses; an
    indexer of the store is never read (it holds a key)."""
    kept, now = app.client("arr-rechecked", dict), app.clock()
    at = kept.get(store.room)
    if at is not None and 0 <= now - at < RECHECK_EVERY:
        # the next full second: at the time that is said the recheck is taken
        after = shape.time_of_day(math.ceil(at + RECHECK_EVERY))
        return {"tested": "%s ago" % tally.span(now - at), "next_from": after,
                "note": RECHECK_SOON % {
                    "ago": tally.span(now - at), "every": tally.span(RECHECK_EVERY),
                    "next": after}}
    kept[store.room] = now              # counted when it is asked: a test that fails or
    client = store.client(app)          # is cut off went to every indexer all the same
    value = client.value(client.request(
        "POST", store.api + "/indexer/testall", also=(400,), timeout=RECHECK_TIMEOUT))
    if not isinstance(value, list):
        raise clientmod.refusal("bad_answer", store.room)
    rows, failing = clientmod.as_list(value), []
    for row in rows:
        # plain(): a failed test names where it could not connect to, also
        # as a bare host or number address without "http://" before it
        lines = [clientparts.plain(item.get("errorMessage"), 200)
                 for item in clientmod.as_list(row.get("validationFailures"))
                 if not item.get("isWarning")]
        lines = [line for line in lines if line]
        if lines or row.get("isValid") is False:
            failing.append(lines[0] if lines else "the test failed and the room gave no reason")
    out = {"tested": "just now", "indexers": len(rows), "failing": len(failing),
           "note": RECHECKED}
    if failing:
        out["why"] = failing[:4]
    return out


def health(store, app, again=False):
    """What the room itself reports as wrong: its indexers, its download
    clients, its folders, the disk. With `again` the room tests its
    indexers first (recheck)."""
    out = {"recheck": recheck(store, app)} if again else {}
    rows, alone = [], False
    for row in clientmod.as_list(store.get(app, "/health")):
        alone = alone or str(row.get("source") or "").lower() in INDEXER_CHECKS
        rows.append({key: value for key, value in {
            "level": shape.clean(row.get("type"), 20),
            "about": shape.clean(row.get("source"), 60),
            "says": clientparts.plain(row.get("message"), 300)}.items() if value})
    out.update(health=rows, count=len(rows))
    free = arr.free_space(store, app)
    if free is not None:
        out["disk_free"] = shape.disk(free)
    if not rows:
        out["note"] = "The %s room reports no problem of its own." % store.room
    elif alone and not again:
        out["note"] = LEFT_ALONE % {"room": store.room}
    return out


HEALTH_HELP = ("recheck: true makes the room test its own indexers first "
               "(one request to each; at most once in %s: one asked for "
               "sooner is left alone and says in \"next_from\" from when "
               "the next is taken). A room stops "
               "asking an indexer for hours after its own requests to it "
               "failed, and its searches skip that one meanwhile; the test "
               "takes up at once every indexer that answers. Use it when "
               "this list calls an indexer unavailable that indexers.test "
               "says works." % tally.span(RECHECK_EVERY))


def block_view(row):
    """One blocklist row as an errand shows it."""
    return {key: value for key, value in {
        "entry": row.get("id") if type(row.get("id")) is int else None,
        "release": shape.name(row.get("sourceTitle"), 160),
        "when": shape.moment(row.get("date")),
        "via": shape.clean(row.get("protocol"), 20),
        "from": shape.clean(row.get("indexer"), 60),
        "why": clientparts.meaning(no_address(row.get("message"), 200))}.items()
        if value is not None}


def blocklist(store, app, rows=None, keep=None):
    """The answer of a blocklist errand. `rows` are the room's rows when
    the caller read them itself (one title's), else the newest of the
    whole list are read; `keep(row)` picks among them."""
    if rows is None:
        value = clientmod.as_dict(store.get(app, "/blocklist", {
            "page": 1, "pageSize": 200, "sortKey": "date",
            "sortDirection": "descending"}))
        rows = clientmod.as_list(value.get("records"))
    found = [block_view(row) for row in clientmod.as_list(rows)
             if keep is None or keep(row)]
    found = [row for row in found if "entry" in row]
    out = shape.listing("blocked", found, BLOCKED_SHOWN)
    out["count"] = len(found)
    out["note"] = BLOCKED_NOTE % store.room
    return out


def unblock(store, app, entry):
    """Take one entry off a store's blocklist. The room answers "done" for
    a number it does not have, so the entry is looked up first: a typo
    must not read as a release that was unblocked."""
    unknown = Refused("unknown", "The %s room's blocklist has no such entry; "
                      "`butler %s.blocklist` shows them."
                      % (store.room, store.room), 404)
    found, read, total = None, 0, 0
    for page in range(1, BLOCKED_PAGES + 1):
        value = clientmod.as_dict(store.get(app, "/blocklist", {
            "page": page, "pageSize": BLOCKED_PAGE, "sortKey": "date",
            "sortDirection": "descending"}))
        rows = clientmod.as_list(value.get("records"))
        found = next((row for row in rows if row.get("id") == entry), None)
        read += len(rows)
        total = shape.whole(value.get("totalRecords"), read)
        if found is not None or not rows or read >= total:
            break
    if found is None and read >= total:
        raise unknown
    answer = store.delete(app, "/blocklist/%d" % entry, also=(404,))
    if answer.status == 404:
        raise unknown
    out = {"unblocked": True}
    if found is not None:
        out["release"] = shape.name(found.get("sourceTitle"), 160)
    else:                               # a list longer than the butler reads
        out["note"] = ("The room's blocklist is longer than the %d entries "
                       "the butler looks through, and this one was not among "
                       "them: the room was asked to take it off. `butler "
                       "%s.blocklist` shows whether it is gone."
                       % (read, store.room))
    return {key: value for key, value in out.items() if value is not None}


def hurry(store, app, rows):
    """Start the releases the room holds back (the house's delay rule)
    now; the lines for "did". `rows` are a title's queue rows."""
    did = []
    for row in rows:
        if (str(row.get("status") or "").lower() != "delay"
                or type(row.get("id")) is not int):
            continue
        store.post(app, "/queue/grab/%d" % row["id"], timeout=120.0)
        did.append("started now: %s" % (clientparts.named(row.get("title"), 120)
                                        or "a release"))
    return did


def cancel(store, app, match):
    """Cancel the searches for which match(name, body) holds while they
    are still queued; (how many were cancelled, how many run already and
    cannot be). A search that runs ends by itself within a minute or two
    and may still take a release."""
    cancelled = running = 0
    for row in clientmod.as_list(store.get(app, "/command")):
        body = row.get("body") if isinstance(row.get("body"), dict) else {}
        if not match(str(row.get("name") or ""), body):
            continue
        status = str(row.get("status") or "").lower()
        if status == "started":
            running += 1
        elif status == "queued" and type(row.get("id")) is int:
            answer = store.delete(app, "/command/%d" % row["id"], also=(404, 409))
            if answer.status in clientmod.OK:
                cancelled += 1
            elif answer.status == 409:
                running += 1
    return cancelled, running


RUNNING = ("a search for it runs already and cannot be cancelled: it may "
           "still take a release within a minute or two (stop again then)")


def candidates(store, app, download_ids, params, mark, video=True):
    """The files of finished downloads as a store's manual import sees
    them, each behind a handle: [{"file", "name", "size", "quality",
    "problems"}]. `params` names the title for the room (movieId ...),
    `mark` is kept with the handle so the import can check it."""
    found = []
    for ident in download_ids:
        query = {"downloadId": ident, "filterExistingFiles": "false"}
        query.update(params)
        for row in clientmod.as_list(store.get(app, "/manualimport", query,
                                               timeout=120.0)):
            path = row.get("path")
            if not isinstance(path, str) or not path:
                continue
            name = shape.clean(row.get("relativePath") or row.get("name"), 200) \
                or "a file"
            if video and not path.lower().endswith(VIDEO):
                continue
            payload = {"import": {
                "path": path, "quality": row.get("quality"),
                "languages": row.get("languages"),
                "releaseGroup": row.get("releaseGroup"),
                "downloadId": ident,
                "indexerFlags": shape.whole(row.get("indexerFlags"), 0)},
                "mark": dict(mark)}
            problems = [shape.clean(item.get("reason"), 200)
                        for item in clientmod.as_list(row.get("rejections"))]
            payload["shown"] = shown = {key: value for key, value in {
                "name": name, "size": shape.size(row.get("size")),
                "quality": shape.clean(shape.field(row, "quality", "quality",
                                                   "name"), 40),
                "problems": [line for line in problems if line] or None,
            }.items() if value is not None}
            found.append(dict({"file": app.handles.put(store.room, payload)}, **shown))
    return found


def listed(store, app, handle, key, ident, what="title"):
    """What is kept behind the handle of a file to import, or the refusal
    when it is not one that was listed for this title (`key` of its mark
    is `ident`)."""
    payload = app.handles.get(store.room, handle)
    if (not isinstance(payload, dict) or not isinstance(payload.get("import"), dict)
            or (payload.get("mark") or {}).get(key) != ident):
        raise Refused("other_title", "That handle is not a file listed for "
                      "this %s; list the files again with `butler "
                      "%s.import`." % (what, store.room), 409)
    return payload


def incoming(payload):
    """What the list said of the file behind an import handle: its name,
    size, quality and the room's problems with it, for the "would" of an
    import that puts it in another file's place. A second look that names
    only the file that goes would let a small sample of the same download
    take a film's place unseen. None when the handle keeps no such row."""
    shown = payload.get("shown") if isinstance(payload, dict) else None
    return dict(shown) if isinstance(shown, dict) and shown else None


def import_file(store, app, handle, ids, key, ident):
    """Put the file behind `handle` into the library as the title named by
    `ids` (the room's own names: {"movieId": 12}). The handle must be one
    listed for the same title (`key` of its mark is `ident`)."""
    one = dict(listed(store, app, handle, key, ident)["import"])
    one.update(ids)
    arr.command(store, app, {"name": "ManualImport", "importMode": "auto",
                             "files": [one]})
    return {"importing": True}
