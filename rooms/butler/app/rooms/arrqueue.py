# rooms/butler/app/rooms/arrqueue.py — a store's list of downloads as the
# errands show it: the state of one row in the stores' words (the list of
# them is at the top of rooms/arr.py), its problems, the row itself, and
# the list read without the rows the butler ended in a download client.
# Part of rooms/arr.py, which passes every name on; no errand lives here
# and nothing registers this module.
#
# A row's state is the room's own word, with four places where the room
# says less than is true and the download client is asked or its word is
# read anew: a torrent without a size (getting_info, or it waits its turn:
# rooms/downloads.py), a Usenet download the room calls queued or
# downloading (held back, paused, further along, through with it: the
# room's list is a minute behind, rooms/clientword.py), a download the
# room still calls paused when it was started again (_going_again), and a
# torrent the room marks with a warning only because the client says it is
# stalled with no connections. Every torrent is that in its first minutes, and
# whenever nobody who has it is online: such a row is "downloading" with a
# note, and the tally's patience decides when that has lasted too long: a
# wait that comes back at once with "stuck" and a retry that blocklists
# would give a release no time at all.
#
# Three fields of a row are the tally's alone (core/tallymark.py: OWN): the
# store's own number of the row ("_row"), by which a download is told from
# the next, the bytes still to come ("_left"), which move while a slow
# download's percent stands, and for how long a torrent has asked for its
# description ("_held": the patience with it counts from there, not from
# the first look). No errand takes any, so core/registry.py
# takes them out before an answer leaves the butler (a raw number of the
# room beside the download's own word, and a byte count beside its size,
# say nothing to the reader).

from core import client as clientmod
from core import shape
from core.opkit import Refused

from rooms import torrents
from rooms.arrparts import download_words
from rooms.clientparts import cancelled, said    # a store's own words, without addresses
from rooms.downloads import (FROM_TORRENT, HELD, LOOKUPS, NO_PEERS, client_handle,
                             gone, usenet_state)


def _waits_for_peers(row, status, tracked, stage):
    """True for a torrent that is on its way and carries a warning for one
    reason only: the client calls it stalled, with no connections. The
    room marks that in its row's own status, in the status of its
    following the download, or in both: seconds after a grab only the
    first carries it, while the torrent downloads."""
    lines = problems(row)
    return (str(row.get("protocol") or "").lower() == "torrent"
            and tracked in ("ok", "warning") and "warning" in (status, tracked)
            and stage in ("", "downloading")
            and bool(lines) and all("stalled" in line.lower() for line in lines))


def torrent_word(app, row):
    """(the state of a store's queue row for a torrent as the torrent
    client itself tells it, in the stores' words; for one without its
    description, for how many seconds the client has asked for it; how
    many seeds the client is connected to): (None, None, None) when the
    client does not hold the torrent or cannot be asked. A store calls a
    torrent without a size "queued" whether it waits its turn in the
    client or nobody has given the client its description yet; only the
    client knows which, and for how long. The seeds: a store's row gives
    none, so without this a torrent nobody shares shows its 0 only in
    torrents.list."""
    try:
        seen = torrents.lookup(app, str(row.get("downloadId") or ""))
    except Refused:
        return None, None, None
    word = seen.get("state") if seen else None
    return (FROM_TORRENT.get(word, "downloading") if word else None,
            (seen or {}).get("held"), (seen or {}).get("seeds"))


GOING = ("The torrent client says it runs again: the room's list of "
         "downloads is about a minute behind it.")


def _going_again(app, row):
    """(the state, fields for the view) of a row the store calls paused,
    by its download client's own word. The store's list is a minute
    behind here too: for that minute after torrents.start it still says
    paused, with the hint for a pause that only a hand ends, while the
    torrent downloads.
    A download its client calls queued or downloading is that; one the
    client calls paused or stopped, does not hold or cannot tell stays
    paused, as the store says."""
    if _torrent(row):
        word, _held, seeds = torrent_word(app, row)
        # the store's time is from before the pause
        return (word, {"note": GOING, "time_left": None, "seeds": seeds}) \
            if word in ("queued", "downloading") else ("paused", {"seeds": seeds})
    own = usenet_state(app, row, wide=True)
    word = own.get("state")
    if word == "queued":                # the room's own percent stays: it lost none
        return word, {key: own[key] for key in ("note",) if key in own}
    return (word, own) if word in ("downloading", "importing") else ("paused", {})


def queue_state(row):
    status = str(row.get("status") or "").lower()
    tracked = str(row.get("trackedDownloadStatus") or "ok").lower()
    stage = str(row.get("trackedDownloadState") or "").lower()
    if stage in ("failedpending", "failed") or status == "failed":
        return "stuck"
    if status == "downloadclientunavailable":
        return "grabbed"                    # the client is away, the download is not bad
    if _waits_for_peers(row, status, tracked, stage):
        return "downloading"                # see the top: no peers is not stuck yet
    if tracked in ("warning", "error") or status == "warning":
        return "stuck"
    if stage in ("importpending", "importing", "imported") or status == "completed":
        return "importing"
    if status == "delay":
        return "waiting"
    if (status == "queued" and not shape.whole(row.get("size"))
            and str(row.get("protocol") or "").lower() == "torrent"):
        return "getting_info"               # or it waits its turn: queue_view asks the client
    if status in ("paused", "queued"):
        return status
    return "downloading"


def problems(row):
    """The reasons a queue row gives for being stuck, at most four lines."""
    found = []
    text = said(row.get("errorMessage"), 240)
    if text:
        found.append(text)
    for group in clientmod.as_list(row.get("statusMessages")):
        lines = [said(line, 240) for line in (group.get("messages") or [])
                 if isinstance(line, str)]
        for line in lines or [said(group.get("title"), 240)]:
            if line and line not in found:
                found.append(line)
    return found[:4]


def queue_view(row, extra=None, app=None, house=None):
    """One queue row as an errand shows it. With `app`, a torrent the
    store lists without a size is asked about in the torrent client: one
    that waits its turn, is paused or already downloads there is "queued",
    "paused" or "downloading", not "getting_info"; a Usenet download the
    store calls queued or downloading gets its client's own word
    (usenet_state), and a torrent the store still calls downloading is
    "paused" when its client says it is stopped: the store's list is a
    minute behind, and for that minute it says downloading right after
    torrents.stop has stopped it. The other way round as well: a
    download the store still calls paused is what its client says once that
    was started again (_going_again). With `house` (the app again: no client
    is asked for this) the row names the handle its download client's errands
    take, under "job" or "torrent" (rooms/downloads.py: client_handle)."""
    state, own = queue_state(row), {}
    if state == "getting_info" and app is not None:
        # what is stuck is the store's to tell: retry asks it
        word, held, seeds = torrent_word(app, row)
        state = word if word in ("queued", "paused", "downloading") else state
        own = {HELD: held} if word == "getting_info" else {}    # the patience counts from there
        own["seeds"] = seeds
    elif state in ("queued", "downloading") and app is not None:
        own = usenet_state(app, row)    # held back there, downloading, or through already
        state = own.get("state", state)
        if state == "downloading" and _torrent(row):
            word, _held, seeds = torrent_word(app, row)
            own = dict(own, seeds=seeds)
            if word == "paused":        # stopped a moment ago: the store has not noticed yet
                state = "paused"
    elif state == "paused" and app is not None:
        state, own = _going_again(app, row)     # started again a moment ago
    view = {"_row": row.get("id"), "state": state,
            "release": shape.name(row.get("title"), 160),
            "via": shape.clean(row.get("protocol"), 20),
            "client": shape.clean(row.get("downloadClient"), 40),
            "from": shape.clean(row.get("indexer"), 60),
            "size": shape.size(row.get("size"))}
    total, left = shape.whole(row.get("size")), shape.whole(row.get("sizeleft"))
    if total and left is not None and state in ("downloading", "paused", "queued"):
        view["percent"] = shape.percent(total - left, total)
        view["_left"] = left            # it moves while a slow download's percent stands
    if state == "downloading":
        view["time_left"] = shape.clean(row.get("timeleft"), 20)
    if state == "waiting":
        view["held_until"] = shape.moment(row.get("estimatedCompletionTime"))
    if state == "stuck":
        view["problems"] = problems(row)
    elif state == "downloading" and "warning" in (
            str(row.get(name) or "").lower() for name in ("status", "trackedDownloadStatus")):
        view["note"] = NO_PEERS
    if str(row.get("status") or "").lower() == "downloadclientunavailable":
        view["note"] = ("The download client does not answer the room right "
                        "now; the download is not lost. Wait.")
    view.update(download_words(row, {}))    # the word its history lines carry too
    if house is not None:
        view.update(client_handle(house, row.get("downloadId"), row.get("protocol")))
    if "percent" in own:                # the client's count; the store's is a minute behind
        view.pop("_left", None)
    view.update(own)
    if extra:
        view.update(extra)
    return {key: value for key, value in view.items() if value is not None}


def _torrent(row):
    return str(row.get("protocol") or "").lower() == "torrent"


def asker(app):
    """ask(row) for the rows of one answer: `app` for queue_view while the
    row is a torrent without a size, a Usenet download the store calls
    queued or downloading, a torrent it calls downloading or a download
    it calls paused, and fewer than LOOKUPS were asked about, else None.
    A slow client must not hold up a list of many downloads; a row past
    that count keeps the store's word."""
    left = [LOOKUPS]

    def ask(row):
        state = queue_state(row)
        if app is None or left[0] <= 0 or not (
                state in ("getting_info", "paused")
                or state == "downloading" and _torrent(row)
                or state in ("queued", "downloading")
                and str(row.get("protocol") or "").lower() == "usenet"):
            return None
        left[0] -= 1
        return app
    return ask


def queue_views(rows, app, extra=None):
    """queue_view for each row of one answer; `extra(row)` adds fields."""
    ask = asker(app)
    return [queue_view(row, extra(row) if extra else None, ask(row), app)
            for row in rows]


def queue_details(store, app, params):
    """The queue rows of one title (GET /queue/details), without those the
    butler itself ended in a download client (rooms/downloads.py: gone)."""
    return [row for row in clientmod.as_list(store.get(
        app, "/queue/details", params)) if not gone(app, store, row)]


def queue_page(store, app, params=None, size=100):
    """Every queue row of the room (the first `size`); (rows, total)."""
    query = {"page": 1, "pageSize": size}
    query.update(params or {})
    value = clientmod.as_dict(store.get(app, "/queue", query))
    rows = [row for row in clientmod.as_list(value.get("records"))
            if not gone(app, store, row)]
    return rows, shape.whole(value.get("totalRecords"), len(rows))


# -- before a search ----------------------------------------------------------------
#
# A download the butler ended in its download client (usenet.cancel,
# torrents.cancel) stays in the store's own list until the store looks at
# its clients again, once a minute. The butler hides that row (gone), but
# the store still counts it: a search started in that minute takes nothing
# in its place, and nothing says why. So before a search the
# store is asked to look at its clients now, and its list is read until that
# row is out of it. Only a download of the title that is searched for matters,
# and only a retry refuses when the row stays: it asks before it has changed
# anything. An add has wanted the title by then; its search starts all the
# same.

LOOK_NOW = "RefreshMonitoredDownloads"  # the store's own look at its download clients
SETTLE_FOR, SETTLE_EVERY = 24.0, 3.0
YOUNG = 300.0                           # an older cancel the store has long noticed
STILL_LISTED = ("The %(room)s room still lists a download of this that was "
                "ended in its download client a moment ago, and until it has "
                "dropped that from its list (it looks every minute, and was "
                "asked to look now) a search takes nothing in its place. "
                "Nothing was searched or changed and no try is counted: run "
                "the same call again in a minute.")


def _about(title):
    """match(row) for the rows of a store's list that are of one title.
    `title` names it as a search command does: "seriesId" (with
    "seasonNumber": that season of it only), "artistId", or the lists
    "episodeIds", "movieIds", "albumIds". A cancelled download of another
    season or episode holds no search up: the store takes nothing in the
    place of the very episodes that row still names, and of no others."""
    one = [(name, title.get(name)) for name in ("seriesId", "artistId")]
    many = [(name[:-1], set(values)) for name in ("episodeIds", "movieIds", "albumIds")
            for values in [title.get(name)] if isinstance(values, list)
            and all(type(value) is int for value in values)]
    season = title.get("seasonNumber") if type(title.get("seasonNumber")) is int else None

    def match(row):
        return (any(value is not None and row.get(name) == value
                    for name, value in one)
                and (season is None or row.get("seasonNumber") == season)
                or any(type(row.get(name)) is int and row.get(name) in values
                       for name, values in many))
    return match


def settle(store, app, title, refuse=False):
    """Wait until the store lists no download of `title` (_about) any more
    that the butler ended in a download client; True when its list is
    clean. When it still lists one after SETTLE_FOR seconds: False, or
    with `refuse` the refusal, for an errand that has changed nothing
    yet. No request is made unless a cancel of the last minutes is
    remembered for the store, which is nearly never."""
    now = app.clock()
    if not any(room == store.room and now - at < YOUNG
               for (room, _ident), at in list(cancelled(app).items())):
        return True
    match = _about(title)

    def listed():
        found = clientmod.as_dict(store.get(app, "/queue", {"page": 1,
                                                            "pageSize": 1000}))
        return any(match(row) and gone(app, store, row)
                   for row in clientmod.as_list(found.get("records")))

    if not listed():
        return True
    try:
        store.post(app, "/command", {"name": LOOK_NOW})
    except Refused:
        pass                            # it looks by itself within the minute
    while app.clock() - now < SETTLE_FOR:
        app.sleep(SETTLE_EVERY)
        if not listed():
            return True
    if refuse:
        raise Refused("busy", STILL_LISTED % {"room": store.room}, 409)
    return False


def finished(rows):
    """The download ids of a title's queue rows that are downloaded but
    not in the library (importing, or stuck there)."""
    ids = []
    for row in rows:
        ident = row.get("downloadId")
        stage = str(row.get("trackedDownloadState") or "").lower()
        done = stage.startswith("import") or str(row.get("status") or "").lower() == "completed"
        if isinstance(ident, str) and ident and done and ident not in ids:
            ids.append(ident)
    return ids


def overall(states):
    """One state for several queue rows: the one that needs attention
    first."""
    for state in ("stuck", "importing", "downloading", "getting_info",
                  "queued", "paused", "waiting", "grabbed"):
        if state in states:
            return state
    return None
