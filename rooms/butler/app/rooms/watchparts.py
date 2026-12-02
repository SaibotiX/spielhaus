# rooms/butler/app/rooms/watchparts.py — parts the watch errands share
# (rooms/watch.py, rooms/watchcare.py): what the house's one user has seen
# of a title, which episodes of a series the store has and the Watch room
# does not hold, and telling the store that fetched a title to look at its
# folder now. Only helpers: no errand lives here and nothing registers
# this module.
#
# The Watch room (Jellyfin) keeps the played mark per user. Asked with the
# user's id, an entry carries it: whether it was played, how far into it
# the user is, and for a series or a season how many episodes are still
# unplayed. Only those three are read.
#
# A store (the movies or the series room) learns that a file was deleted in
# the Watch room only when it looks at the title's folder again. The house
# makes both stores do that every hour; after watch.delete the butler asks
# for the one title at once (told()), so the store's next answer is true.
#
# The Watch room's program skips a library folder that holds nothing at
# all, its guard against a disk that is gone. So when the last title of
# movies/ or tv/ is deleted, no scan takes it off the room's list; only
# watch.delete does. watch.scan says so when that is the case (stale()),
# which the room's own count and the Files room's look tell exactly. And a
# store that deletes a title with its folder takes the room's entry out itself
# (unlist()), so that nobody has to delete the same title a second time here.
# That is the one request of this module that changes anything in the room:
# DELETE /Items/<id>, for an entry whose files the Files room says are gone.
#
# A film whose file a store replaced by another keeps, until the room's
# next look at its folders, the entry of the file it had before, and the
# room gives the film a new id when it takes the new file up. Right after
# the import that old entry looks like "there" (another file of the same
# kind lies in the folder), and its id is gone a few minutes later.
# replaced() tells such an entry by what the store and the Files room say,
# without opening a file.
#
# And a film or a series deleted here can leave finished torrents of its
# store behind, each with a copy of its own on the disk. The store's own
# delete names them in "did", each with the torrents.cancel that removes
# it, so that the disk gets its room back; leftover() names them for
# watch.delete as the store does.

import threading

from core import client as clientmod
from core import shape
from core.opkit import Refused

from rooms import arr, files, movies, players, series
from rooms.watchwords import (FEWER, FEWER_OUT, NO_MORE, NONE_WANTED,
                              NOT_OUT, UNREAD)

LACKING_NAMED = 8                       # episodes named as missing in the Watch room
RESCAN = {"Movie": ("movies", "RescanMovie", "movieId"),
          "Series": ("series", "RescanSeries", "seriesId")}


SCAN = ("The room looks at its folders now. To know when a title shows, "
        "use `butler watch.has '{\"tmdb\": NUMBER, \"wait\": true}'` "
        "(\"tvdb\" for a series): it asks the store first whether the file "
        "is there, starts this scan itself and looks for up to two minutes.")
STALE = (" `%s/` holds nothing, and the room skips a library folder that is "
         "empty: the %d %s it still lists from there %s listed, whatever "
         "scan runs. `butler watch.find` shows such an entry with its id, "
         "and `butler watch.delete` takes it out (its folder is gone, so "
         "only the entry goes).")
REPLACED = ("The Watch room's entry of this film is still that of the file "
            "the film had before: the movies room has put another file in its "
            "place, and the Watch room takes that one up at its next look at "
            "the folders. The film gets a new id there then, so the old one "
            "is not given here.")
REPLACED_HELP = ("file: replaced (a film only) means the room still lists "
                 "the file the film had before the movies room put another "
                 "in its place: \"there\" is false and no id is given, "
                 "because the room gives the film a new one when it takes "
                 "the new file up. With wait that is waited for.")


REFRESH_TAKES, REFRESHED_KEPT = 60.0, 200       # seconds the room needs; entries remembered
REFRESH_OLD = 3600.0                    # a refresh older than this says nothing of the entry now
_REFRESHED = threading.Lock()


def refreshed(app, ident, now=False, matched=False):
    """How many seconds ago watch.refresh was asked for the entry `ident`;
    None when it was not, since the butler started. With `now` it is asked
    for at this moment. watch.has goes on from there: an entry that is
    still without its number a minute after a refresh is not sent to one
    more refresh or wait, only to the room's own page. A refresh is forgotten
    when a look finds the entry with its number (`matched`) and when it is an
    hour old: a refresh long ago says nothing of an entry that loses its
    match later."""
    kept = app.client("watch-refreshed", dict)
    ident = str(ident).replace("-", "").lower()
    with _REFRESHED:
        if now:
            kept.pop(ident, None)
            while len(kept) >= REFRESHED_KEPT:
                del kept[next(iter(kept))]
            kept[ident] = app.clock()
        at = kept.get(ident)
        if at is not None and (matched or app.clock() - at >= REFRESH_OLD):
            del kept[ident]
            return None
    return None if at is None else max(0.0, app.clock() - at)


def replaced(app, path, current, disk):
    """True when the room's entry of a film is of a file the film no longer
    has. `path` is the file the entry names, which the Files room does not
    show under that name; `current()` gives the file the movies room has
    now, as the store writes its path (None when it has none or cannot be
    asked). The entry is the earlier file's when the store's file is
    another one and the Files room shows it. `disk` remembers what the
    Files room said about a path. Nothing is opened and no path goes out."""
    mine = players.place(path)
    theirs = current() if mine else None
    if players.place(theirs) in (None, mine):
        return False
    if theirs not in disk:
        disk[theirs] = players.on_disk(app, players.place(theirs))
    return disk[theirs] is True


def stale(app, client):
    """What a scan cannot mend, for watch.scan's note: the films or series
    the room still lists although their library folder holds nothing. ""
    when there is nothing of the kind, or when the room or the Files room
    cannot be asked right now."""
    try:
        found = clientmod.as_dict(client.get("/Items/Counts"))
    except Refused:
        return ""
    said = ""
    for top, key, one, many in (("movies", "MovieCount", "film", "films"),
                                ("tv", "SeriesCount", "series", "series")):
        count = shape.whole(found.get(key), 0)
        if count and files.emptied(app, top):
            said += STALE % (top, count, one if count == 1 else many,
                             "stays" if count == 1 else "stay")
    return said


UNLISTED = ("the Watch room's entry of it went too (its files were gone "
            "from the disk, so the room had only its entry to take out)")
THEN_UNLISTED = "; the Watch room's entry of it goes too"


UNLIST_LOOKS, UNLIST_EVERY = 6, 2.0     # looks at a folder that is to go, seconds apart


def _gone(app, where, folder):
    """True when the Files room says that `where` is gone. A store answers
    its delete at once and empties the folder a moment later, so one look
    right behind the delete can still find the files and leave the entry
    (the last of its library folder is one no scan takes out). So a folder
    that is still there is looked at again, UNLIST_LOOKS times in all; one
    nobody can ask about is not."""
    for look in range(UNLIST_LOOKS):
        if look:
            app.sleep(UNLIST_EVERY)
        there = players.on_disk(app, where, folder)
        if there is not True:
            return there is False
    return False


def unlist(app, kind, folder):
    """After a store deleted a title with its folder (`folder`: the store's
    own path of it; `kind`: Movie or Series): take the Watch room's entry
    that lies in that folder out as well. The room's scan would do it for
    every title but the last of a library folder, which it goes on listing
    whatever scan runs. Only an entry whose files the Files room says are
    gone is taken: the room then finds nothing on the disk to delete, and
    only its entry goes. The line for "did"; None when the room has no
    such entry, its files are still there, or the room or the Files room
    cannot be asked (the store's own note about the next scan stands)."""
    from rooms import watch             # rooms/watch.py imports this module
    if players.place(folder) is None:
        return None
    try:
        client = watch._client(app)
        found = clientmod.as_dict(client.get("/Items", {
            "Recursive": "true", "IncludeItemTypes": kind, "Fields": "Path"},
            timeout=60.0))
        taken = 0
        for item in clientmod.as_list(found.get("Items")):
            ident = str(item.get("Id") or "").replace("-", "").lower()
            if not watch._inside(item, folder) or not watch.ITEM_ID.fullmatch(ident):
                continue
            if not _gone(app, players.place(item.get("Path")), kind == "Series"):
                continue                # something of it is still on the disk
            answer = client.request("DELETE", "/Items/%s" % ident,
                                    also=(401, 403, 404))
            taken += answer.status not in (401, 403)
    except Refused:
        return None
    return UNLISTED if taken else None


# -- the series room's word for watch.has -------------------------------------------


def following(app, ident):
    """(command, open): the series room's own wait for what the caller
    follows of this series (a season, some episodes, all of it), and
    whether that fetch is still open. The command of the fetch a wait
    looked at last, so that the caller goes on under the key, and with the
    budget, it began with; else of one that was begun and not waited for
    yet (a grab by hand beside a season that is waited for does not take
    the season's place); else of one that was given up (its wait says so,
    and no other wait may buy it a new budget). Those are open. Not open:
    the command of one that has arrived (its wait says "done" at once),
    and the whole series' wait when the butler follows nothing of it."""
    whole = series.key(ident)

    def mine(key):
        return key == whole or key.startswith(whole + ":")

    rows = [row for row in app.tally.rows()     # the one looked at last first
            if row.get("room") == series.ROOM and row.get("next")
            and mine(row.get("what") or "")]
    waited = [row for row in rows if row.get("checks")]
    if waited or rows:
        return (waited or rows)[0]["next"], True
    fetch = app.tally.last(series.ROOM, mine)
    if fetch is None:
        return series.again(ident), False
    return fetch.again, fetch.verdict != "done"


def _episodes(app, found):
    """The series room's episode rows of a series; None when they cannot
    be read."""
    try:
        return series.parts.episodes(app, found["id"], found)
    except Refused:
        return None


def _to_come(app, found, rows=None):
    """True when the series room looks for an episode that has not aired
    yet (its counts are of aired episodes only), False when it does not,
    None when its episodes (`rows`, when they were read already) cannot be
    read."""
    if not found.get("monitored"):
        return False
    rows = _episodes(app, found) if rows is None else rows
    if rows is None:
        return None
    return any(row.get("monitored") and not row.get("hasFile")
               and not series.parts.aired(app, row) for row in rows)


def series_word(app, room, what, number, episodes, seen, client):
    """The series room's word about the series with the tvdb `number`
    (players.witness), for watch.has. It "has the file" when it holds the
    episodes asked for (one, when no count was given). `seen` is what the
    caller knows of the Watch room's own entry ({"item": its id}); the
    episodes the store has and the Watch room lacks are written into it
    ("lacking") and the store's status command names them. client() is
    the Watch room's client.

    A wait is named only for what a wait can bring. When the butler
    follows no open fetch of the series, the wait of one that has arrived
    says "done" at once and leads back here, and a count one above what
    the room has and looks for would go round in that circle. So without
    an open fetch: a room that looks for nothing it lacks is told as that, with no
    wait at all, and one that still looks for something that is out is
    followed by the whole series' wait. A series that runs is the third case:
    every aired episode is there and the next has not aired. Its wait says
    "done" at once too, so none is named, and the answer says that the rest is
    not out yet. Only a series of which nothing has aired gets its wait: that
    one holds, and says the dates."""
    found = series._in_library(app, number)
    if not found or type(found.get("id")) is not int:
        return players.witness(room, what, known=False, then="`butler "
                               "series.find` gives its number and `butler "
                               "series.add` wants seasons of it.")
    ident = found["id"]
    files, wanted = series.parts.counts(found)
    need, rows = episodes or 1, None
    if files < need and found.get("monitored") and series.parts.ended(found):
        # a wanted episode without an air date has aired when the series
        # has ended; the room's own counts leave it out, so it is counted
        # here (else "looks for no episode of it" contradicts series.status,
        # which calls it missing)
        rows = _episodes(app, found)
        wanted += series.parts.late(rows or ())
    most = max(files, wanted) if found.get("monitored") else files
    why = "the series has %d episode files" % files + (
        ", fewer than the %d asked for" % episodes if episodes else "")
    wait, open_ = following(app, ident)
    status = wait.replace("butler series.wait ", "butler series.status ", 1)
    has, then, short = files >= need, "", ""
    # wanted and not out yet (None: its episodes could not be read)
    coming = False if has or open_ else _to_come(app, found, rows)
    if has and seen.get("item"):        # which ones does the Watch room lack?
        seen["lacking"] = lacking(app, client(), seen["item"], ident)
        if seen["lacking"]:
            season = seen["lacking"][0][0]
            status = players.command("series.status", {
                "id": ident, "season": season, "episodes": [
                    number for one, number in seen["lacking"]
                    if one == season][:20]})
    elif not has and not open_ and most <= files and (files or not coming):
        # nothing that is out and that it lacks: no wait can bring more now
        short = "the series room has and looks for fewer episodes than asked for"
        asks = players.command("watch.has", {"tvdb": number, "episodes": files})
        if coming:
            short = "what the series room still looks for has not aired yet"
            why = ("the series has %d episode files, fewer than the %d asked "
                   "for, and what it still looks for has not aired yet"
                   % (files, need))
            then = NOT_OUT % asks
        elif coming is None:
            short = "the series room has fewer episodes than asked for"
            then = UNREAD % status
        else:
            why = ("the series has %s and looks for no %s"
                   % ("%d episode files" % files if files else "no episode file",
                      "more of it, fewer than the %d asked for" % need if files
                      else "episode of it"))
            then = NO_MORE % asks if files else NONE_WANTED
    elif not has and not open_:         # it still looks for some: all of it is followed
        wait = series.again(ident)
        status = wait.replace("butler series.wait ", "butler series.status ", 1)
        if files < most < need and coming is not None:
            then = players.witness(room, what, wait=wait)["then"] + (
                FEWER_OUT if coming else FEWER) % (most, need, most)
    return players.witness(
        room, what, has=has, why=why, wait=wait, status=status, then=then,
        mark=players.stamp(files, episodes), folder=found.get("path"), short=short)


def ranges(numbers):
    """Episode numbers as compact ranges: [1, 2, 3, 5] -> "1-3, 5"."""
    found, numbers = [], sorted(set(numbers))
    index = 0
    while index < len(numbers):
        end = index
        while end + 1 < len(numbers) and numbers[end + 1] == numbers[end] + 1:
            end += 1
        if end == index:
            found.append(str(numbers[index]))
        else:
            found.append("%d-%d" % (numbers[index], numbers[end]))
        index = end + 1
    return ", ".join(found)


def seasons(items):
    """The answer of watch.episodes for the room's episode rows: season by
    season how many episodes it holds, their numbers as ranges and, when
    the room says it, which of them the house's user has played."""
    by_season = {}
    for item in items:
        by_season.setdefault(shape.whole(item.get("ParentIndexNumber")),
                             []).append(item)
    rows = []
    for season in sorted(by_season, key=lambda s: (s is None, s or 0)):
        mine = by_season[season]
        row = {"season": season, "episodes": len(mine),
               "numbers": ranges([number for number in (
                   shape.whole(item.get("IndexNumber")) for item in mine)
                   if number is not None]) or None}
        marks = [played(item).get("played") for item in mine]
        if all(mark is not None for mark in marks):
            row["played"] = ranges([shape.whole(item.get("IndexNumber"))
                                    for item, mark in zip(mine, marks)
                                    if mark and shape.whole(item.get(
                                        "IndexNumber")) is not None]) or "none"
        rows.append({key: value for key, value in row.items()
                     if value is not None})
    return {"seasons": rows, "count": len(items)}


def played(item):
    """What the house's user has seen of an entry: {"played": true or
    false, "position": "37 %" when it was begun and not finished,
    "unplayed": episodes not yet played (a series or a season)}; {} when
    the room did not say (it was asked without the user)."""
    data = item.get("UserData")
    if not isinstance(data, dict) or not isinstance(data.get("Played"), bool):
        return {}
    out = {"played": data["Played"]}
    percent = data.get("PlayedPercentage")
    if (isinstance(percent, (int, float)) and not isinstance(percent, bool)
            and 0 < percent < 100 and item.get("Type") in ("Movie", "Episode")):
        out["position"] = "%d %%" % int(percent)
    left = shape.whole(data.get("UnplayedItemCount"))
    if left is not None and item.get("Type") in ("Series", "Season"):
        out["unplayed"] = left
    return out


def held(client, ident):
    """The episodes of a series the Watch room holds a file of inside the
    library, as the room's own rows (one that it only lists as missing
    has no file and is left out)."""
    found = clientmod.as_dict(client.get("/Shows/%s/Episodes" % ident,
                                         {"Fields": "Path"}, timeout=60.0))
    return [item for item in clientmod.as_list(found.get("Items"))
            if players.place(item.get("Path"))]


def numbers(item):
    """(season, [episode numbers]) one entry of the room holds: a file can
    hold two episodes. (None, []) when it does not say."""
    season = shape.whole(item.get("ParentIndexNumber"))
    first = shape.whole(item.get("IndexNumber"))
    last = shape.whole(item.get("IndexNumberEnd"))
    if season is None or first is None:
        return None, []
    return season, list(range(first, max(first, last or first) + 1))[:50]


def lacking(app, client, item_id, store_id):
    """[(season, episode)] of the episodes the series room has a file of
    and the Watch room does not hold, sorted; [] when the two cannot be
    compared (a room does not answer) or nothing is lacking."""
    try:
        there = set()
        for item in held(client, item_id):
            season, found = numbers(item)
            there.update((season, number) for number in found)
        rows = series.parts.episodes(app, store_id)
    except Refused:
        return []
    return sorted({(row["seasonNumber"], row["episodeNumber"]) for row in rows
                   if row.get("hasFile") and type(row.get("seasonNumber")) is int
                   and type(row.get("episodeNumber")) is int
                   and (row["seasonNumber"], row["episodeNumber"]) not in there})


def labels(pairs):
    """"S01E03, S01E04" for (season, episode) pairs, the first few."""
    shown, more = shape.capped(["S%02dE%02d" % pair for pair in pairs],
                               LACKING_NAMED)
    return ", ".join(shown) + (" and %d more" % more if more else "")


def told(app, item):
    """After the Watch room deleted files of a title: ask the store that
    fetched it (by the film's tmdb or the series' tvdb number) to look at
    that title's folder now. The store then knows the files are gone and,
    as the house has set it, no longer looks for them. (the store's name,
    "") when it took the request; else why it was not told: "no_number"
    (the entry carries no number, so nobody can say which title of a store
    it is; the store's name is None then), "unknown" (the store does not
    know the title: nothing looks for it) or "unasked" (the store did not
    answer: the house's hourly look at the folders finds it)."""
    room, command, key = RESCAN.get(item.get("Type"), (None, None, None))
    ids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), dict) else {}
    number = shape.whole(ids.get("Tmdb" if room == "movies" else "Tvdb"))
    if room is None or not number:
        return None, "no_number"
    try:
        found = (movies._in_library(app, number) if room == "movies"
                 else series._in_library(app, number))
        if not found or type(found.get("id")) is not int:
            return room, "unknown"
        arr.command(movies.STORE if room == "movies" else series.STORE, app,
                    {"name": command, key: found["id"]})
    except Refused:
        return room, "unasked"
    return room, ""


def leftover(app, item):
    """The lines for "did" about the finished torrents that the store of a
    film or a series the Watch room just deleted fetched it with and the
    torrent client still holds (rooms/leftovers.py: seeding, as the store's
    own delete names them): each keeps a copy of its own on the disk and
    carries the torrents.cancel that removes it. [] when the entry names no
    store's title (it carries no number), the store does not know the
    title, or a room does not answer: the answer's note says in general
    what such a torrent keeps."""
    room = RESCAN.get(item.get("Type"), (None,))[0]
    ids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), dict) else {}
    number = shape.whole(ids.get("Tmdb" if room == "movies" else "Tvdb"))
    if room is None or not number:
        return []
    try:
        found = (movies._in_library(app, number) if room == "movies"
                 else series._in_library(app, number))
        if not found or type(found.get("id")) is not int:
            return []
        return arr.seeding(app, movies._history(app, found["id"]) if room == "movies"
                           else series.parts.history(app, found["id"]))
    except Refused:
        return []
