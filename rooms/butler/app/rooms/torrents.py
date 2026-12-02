# rooms/butler/app/rooms/torrents.py — the torrents room (qBittorrent), the
# download client the stores fall back to after Usenet. These errands look
# (which torrents are on their way, stalled or done, how fast, whether the
# client is connected at all) and do to one torrent what its page can:
# stop and start it, cancel one that is on its way, delete a finished one
# with its files, check its files again, ask its trackers again. The
# login, a torrent's row and the one function that changes anything are in
# rooms/torrentsparts.py.
#
# The butler's login is the client's only one and may do everything, its
# settings included. So the butler asks for exactly the paths named in
# these two files and for no other, and a torrent's hash, its folder, its
# trackers (their addresses hold passkeys) and its magnet link are never
# passed on: a torrent goes out under a handle.
#
# What may go in one call and what takes the second look (core/sure.py):
# a torrent that is still downloading has only its own working files, and
# a finished one of a store's category (movies, tv, music, books) has its
# copy in the library, because the stores take a download in as a second
# name for the same file (for as long as the store has that file: no
# sentence here promises it). Both are ended by torrents.cancel. A finished
# torrent of no store's category was added by hand or grabbed for the
# library's inbox (indexers.grab): the client's files are the only copy,
# so only torrents.delete takes it, in two calls. (A torrent of the inbox
# that lies there complete is taken out by indexers.wait and by
# torrents.list, which leave its files: rooms/torrentsparts.py, release.)
# A cancel deletes files only in the client's own download folder: of a
# torrent that went on in the inbox itself, they stay.
#
# A torrent client that is started goes on from what it had last saved, so
# every unfinished torrent falls back to that. torrents.transfer therefore
# says since when the client program runs and how much it threw away since
# then: two numbers of the client's own, read from one field each.
#
# The torrents room's disk guard (its tick.sh, run with every heal) stops
# the downloading torrents while less than SPIELHAUS_DISK_LOW_GB are free
# and starts those again above SPIELHAUS_DISK_OK_GB (12 and 20 GB unless
# set; core/shape.py reads the same settings). It never starts a torrent
# that was stopped by hand or by torrents.stop: that one stays stopped
# until torrents.start.
#
# lookup() and remove() are for the stores (rooms/downloads.py): a store's
# own list loses a download for a moment whenever one of its looks at this
# client fails, and the store then seems to have nothing on its way. The
# client itself knows; lookup() asks it for the one torrent the store
# grabbed.

from core import client as clientmod
from core import handles, shape, sure, tally
from core.opkit import Op, Refused

from rooms import clientparts
from rooms import torrentsasked as asked
from rooms import torrentsnames as names
from rooms import torrentsparts as parts
from rooms import torrentsshare as share
from rooms.torrentswords import (A_TRY, AFTER_START, ARRIVED, COPY, FINISHED,
                                 GONE, LEFT, OF_THE_INBOX, SECOND_NAME,
                                 STALLED, STARTED, STORE_S)
from rooms.torrentsparts import API, HASH, lookup, rate, remove  # the stores use them

ROOM = 'torrents'
DOES = ('the torrent client: what it is doing; a torrent stopped, started, '
        'cancelled, deleted, checked or announced again')
SECRETS = ('TORRENTS_USER', 'TORRENTS_PASSWORD')
PING = '/api/v2/app/version'
LISTED = 50
GIB = 1024 ** 3
STOP_BELOW_GB, START_ABOVE_GB = shape.DISK_LOW_GB, shape.DISK_OK_GB    # the disk guard's two lines
AT_A_TIME = 3                           # rooms/torrents/wire.sh: max_active_downloads
ASKED_MOST = 3                          # reannounces of one torrent ...
ASKED_WITHIN = 3600.0                   # ... within this many seconds
ASKED_KEPT = 500
FILTERS = {"active": "downloading", "all": "all", "done": "completed",
           "stalled": "stalled", "errored": "errored"}
ANNOUNCING = ("downloading", "stalled", "getting info")
COMPLETE = ("seeding", "done")          # every file is there: it only gives
SETTLES = 4                             # looks after a stop or a start ...
SETTLE_EVERY = 0.5                      # ... this many seconds apart
JUST_STARTED = 3600.0                   # a start of the client program this young is said


def _list(ctx):
    app = ctx.app
    show = ctx.args.choice("show", tuple(FILTERS), "active")
    query = ctx.args.text("q", 120, required=False).strip().lower()
    # the default view asks for every torrent and leaves the finished ones
    # out itself, so that it can say how many those are: an empty list
    # would read as "the client holds nothing" while torrents still seed
    items = clientmod.as_list(parts.client(app).get(API + "/torrents/info", {
        "filter": "all" if show == "active" else FILTERS[show],
        "sort": "added_on", "reverse": "true", "limit": 500}))
    landed = parts.sweep(app, items)    # what lies in the inbox by now leaves the client
    rows, done = [], 0
    for item in items:
        if str(item.get("hash") or "").lower() in landed:
            continue
        row = names.row(app, item)
        if show == "active" and row.get("percent") == 100:
            done += 1
            continue
        if query and query not in (row.get("name") or "").lower():
            continue
        if show == "stalled" and row.get("state") != "stalled":
            continue                    # the client's own group holds seeding ones too
        ident = item.get("hash")
        row.update(share.given(item, row))      # what a finished one has uploaded
        if len(rows) < LISTED and isinstance(ident, str) and HASH.fullmatch(ident):
            row["torrent"] = clientparts.handle(app, ROOM, "hash", ident.lower())
        rows.append(row)
    out = shape.listing("torrents", rows, LISTED)
    out["count"] = len(rows)
    notes = [FINISHED % done] if done else []     # what this view leaves out
    if done:
        out["finished"] = done
    if done or any(parts.second_name(row) for row in rows):
        notes.append(SECOND_NAME)
    if landed:
        out["arrived"] = [
            {key: value for key, value in dict(
                row, kind=None, torrent=clientparts.handle(app, ROOM, "hash", ident)
            ).items() if value} for ident, row in landed.items()]
        notes.append(ARRIVED)
    if notes:
        out["note"] = " ".join(notes)
    return out


def _transfer(ctx):
    app = ctx.app
    info = clientmod.as_dict(parts.client(app).get(API + "/transfer/info"))
    started = parts.started(app)
    ago = None if started is None else max(0.0, app.clock() - started)
    wasted = parts.count(parts.server(app).get("total_wasted_session"))
    out = {"connection": shape.clean(info.get("connection_status"), 30),
           "down": rate(info.get("dl_info_speed")),
           "up": rate(info.get("up_info_speed")),
           "dht_nodes": parts.count(info.get("dht_nodes")),
           "running_since": parts.minute(started),
           "wasted": shape.size(wasted) if wasted and wasted > 0 else None}
    out.update(share.view(app, info))   # the house's rule for uploading
    if ago is not None and ago < JUST_STARTED:
        out["note"] = STARTED % tally.span(ago)
    return {key: value for key, value in out.items() if value is not None}


def _held(ctx):
    """The torrent an errand names, looked up now: (its hash, its row, the
    client's own entry). Refused when the handle is none of this room's or the client no longer
    holds the torrent."""
    payload = ctx.app.handles.get(ROOM, ctx.args.text("torrent", 20))
    ident = payload.get("hash") if isinstance(payload, dict) else None
    if not isinstance(ident, str) or not HASH.fullmatch(ident):
        raise Refused("stale_handle", handles.STALE, 404)
    item = parts.one(ctx.app, ident)
    if item is None:
        raise Refused("unknown", GONE, 404)
    return ident, names.row(ctx.app, item), item


def _after(app, ident, out, was=None):
    """Add what the client says about the torrent now. The thing is done
    by then: when the client cannot be asked at that moment, the answer
    says what was done and no more, never a refusal. `was` is the state
    before a stop or a start: the client takes a moment to show the new
    one, so it is looked at a few times, and a state that still reads as
    before is left out rather than told as the outcome."""
    row = {}
    for look in range(SETTLES if was else 1):
        if look:
            app.sleep(SETTLE_EVERY)
        try:
            item = parts.one(app, ident)
        except Refused:
            item = None
        row = names.row(app, item) if item is not None else {}
        if row.get("state") != was:
            break
    if was and row.get("state") == was:
        row.pop("state")
    for key in ("name", "state", "percent", "seeds"):
        if key in row:
            out[key] = row[key]
    return out


def _store_line(row):
    store = clientparts.store_of(row.get("category"))
    return (" It is the %s room's download: `butler %s.status` shows how "
            "that room sees it." % (store, store)) if store else ""


def _stop(ctx):
    ident, row, _item = _held(ctx)
    parts.do(ctx.app, "stop", ident)
    out = _after(ctx.app, ident, {"stopped": True},
                 None if row.get("state") in ("stopped", "done") else row.get("state"))
    out["note"] = ("It stays stopped until `butler torrents.start`: the "
                   "house's disk guard starts only the torrents it stopped "
                   "itself. A store that waits for it sees paused: with more "
                   "than %d GB free on the disk it says \"paused_by\": "
                   "\"hand\" and its wait is stalled at once, else it waits "
                   "up to %s for the guard."
                   % (START_ABOVE_GB, tally.span(tally.QUIET["paused"]))
                   + _store_line(row))
    return out


def _start(ctx):
    app = ctx.app
    ident, row, _item = _held(ctx)
    if row.get("percent", 0) < 100:
        free = parts.free(app)
        if free is not None and free < STOP_BELOW_GB * GIB:
            raise Refused("no_space", "The disk has %s free. Below %d GB the "
                          "house's disk guard stops every downloading "
                          "torrent within minutes, and it starts them by "
                          "itself above %d GB, so a start now would not "
                          "last. Tell the user that space has to be freed."
                          % (shape.disk(free), STOP_BELOW_GB, START_ABOVE_GB),
                          409)
    parts.do(app, "start", ident)
    out = _after(app, ident, {"started": True},
                 row.get("state") if row.get("state") in ("stopped", "done") else None)
    if out.get("state") == "queued":
        out["note"] = ("It is queued: the client runs %d downloads at a "
                       "time and takes this one when a place is free."
                       % AT_A_TIME)
    elif out.get("state") == "stalled":
        out["note"] = AFTER_START
    return out


_on_its_way = parts.on_its_way          # plainly still downloading


def _cancel(ctx):
    ident, row, item = _held(ctx)
    store = clientparts.store_of(row.get("category"))
    if not store and not _on_its_way(row, item):
        raise Refused("not_on_its_way", "That torrent is %s and of no "
                      "store's category, so no store holds a copy of its "
                      "files: cancelling it would delete the only one. "
                      "`butler torrents.delete` with the same handle shows "
                      "what would go and takes it in two calls.%s"
                      % (_stands(row), OF_THE_INBOX
                         if row.get("category") == parts.INBOX else ""), 409)
    files = bool(store) or parts.working(item)  # only what lies in the client's own folder goes
    bare = row.get("state") == "getting info"   # no description yet: it has no files at all
    parts.do(ctx.app, "delete", ident, deleteFiles="true" if files else "false")
    parts.ended(ctx.app, ident)         # a grab of the indexers room ends here
    if store:                           # its store goes on listing it for a while
        clientparts.cancel_noted(ctx.app, store, ident)
    out = {"cancelled": True, "name": row.get("name"), "was": row.get("state")}
    if store and not _on_its_way(row, item):
        out["note"] = ("It is out of the client with its files. It was the "
                       "%(room)s room's download and complete: a copy that "
                       "room imported stays in the library, and only the "
                       "client's went. When its title was deleted from the "
                       "room before, this was the last copy. When the room "
                       "had not imported it yet, `butler %(room)s.status` "
                       "shows it as lost and `butler %(room)s.retry` "
                       "fetches it once more." % {"room": store})
    elif store:
        out["note"] = clientparts.behind_its_back(store)
    else:
        out["note"] = ("It is out of the client, and what it had downloaded "
                       "so far is deleted. Nothing in a library was touched."
                       if files or bare else LEFT)
    return {key: value for key, value in out.items() if value is not None}


def _stands(row):
    percent = row.get("percent")
    return "%s%s" % (row.get("state") or "in an unknown state",
                     "" if percent is None else " at %d percent" % percent)


def _delete(ctx):
    app = ctx.app
    ident, row, item = _held(ctx)
    store = clientparts.store_of(row.get("category"))
    if store or _on_its_way(row, item):
        raise Refused("wrong_errand", "`butler torrents.cancel` ends this "
                      "torrent in one call: %s. torrents.delete is for a "
                      "finished torrent of no store's category."
                      % (STORE_S % {"room": store} if store else
                         "it is still downloading (%s)" % _stands(row)), 409)
    would = [sure.what(
        "torrent", row.get("name"), size=row.get("size"), state=_stands(row),
        category=row.get("category") or "none",
        then=("the torrent leaves the client and its downloaded files are "
              "deleted. No store holds a copy: it is of no store's "
              "category, so these files are the only ones"))]

    def do():
        parts.do(app, "delete", ident, deleteFiles="true")
        parts.ended(app, ident)
        return {"deleted": True, "name": row.get("name"),
                "note": "The torrent is out of the client and its files are "
                        "deleted."}

    target = "torrent:%s:%s:%s" % (ident, row.get("size"), row.get("percent"))
    return sure.confirm(ctx, target, would, do)


def _recheck(ctx):
    ident, _row_before, _item = _held(ctx)
    parts.do(ctx.app, "recheck", ident)
    out = _after(ctx.app, ident, {"rechecking": True})
    out["note"] = ("The client reads every file of the torrent and counts "
                   "what is really there; a large one takes minutes and says "
                   "checking meanwhile. A stopped torrent stays stopped "
                   "afterwards. One `butler torrents.list` after that shows "
                   "the percent it found.")
    return out


def _asked(app, ident):
    """When this torrent's trackers were asked again within the hour."""
    kept = app.client("torrents-asked", dict)
    now = app.clock()
    times = [at for at in kept.get(ident, ()) if 0 <= now - at < ASKED_WITHIN]
    while len(kept) >= ASKED_KEPT and ident not in kept:
        del kept[next(iter(kept))]
    kept[ident] = times
    return times


def _reannounce(ctx):
    app = ctx.app
    ident, row, _item = _held(ctx)
    state = row.get("state")
    if state in COMPLETE or row.get("percent") == 100:
        raise Refused("complete", "That torrent is complete (%s): it has "
                      "every file and needs no peers, so there is nothing to "
                      "ask its trackers for. Nothing was sent, and nothing "
                      "is wrong with it.%s" % (state or "done", _store_line(row)),
                      409)
    if state not in ANNOUNCING:
        raise Refused("not_running", "That torrent is %s, and only a running "
                      "one asks its trackers: %s" % (state or "not running", (
                          "`butler torrents.start` starts it."
                          if state == "stopped" else
                          "`butler torrents.list` shows when it runs.")), 409)
    times = _asked(app, ident)
    if len(times) >= ASKED_MOST:
        raise Refused("exhausted", "This torrent's trackers were asked again "
                      "%d times within the hour and it still finds no "
                      "peers: asking once more will not help. Another "
                      "release is the way: its store's .retry with "
                      "\"force\": true drops it and searches again; "
                      "torrents.cancel ends one no store owns." % len(times),
                      409)
    parts.do(app, "reannounce", ident)
    times.append(app.clock())
    counted = asked.tried(app, ident, row)  # a step of the fetch a wait follows
    out = _after(app, ident, {"reannounced": True})
    out["asked"] = "%d of %d within the hour" % (len(times), ASKED_MOST)
    out["note"] = ("Its trackers and the peer network were asked again. "
                   "Seeds show within a minute or two: one `butler "
                   "torrents.list` then tells. The butler counts these: "
                   "after %d within an hour it refuses, and another release "
                   "is the way." % ASKED_MOST) + (A_TRY if counted else "")
    return out


TORRENT = ("torrent: a handle from torrents.list (valid for half an hour); "
           "the torrent is looked up again before anything is done.")

OPS = [
    Op("torrents.list", _list, '\'{"show": "active", "q": "word"}\'',
       "The torrents of the client, newest first, with state and percent, "
       "and for one that is downloading its speed and the time left.",
       details=("show: active (default: the ones downloading; \"finished\" "
                "then counts the complete ones it leaves out), all, done, "
                "stalled (unfinished ones that find no peers; a complete "
                "torrent that seeds to nobody is not among them) or errored.",
                "q: only names containing this.", share.ROW_HELP,
                "Each row carries \"torrent\": the handle the other torrents "
                "errands take. A torrent that has no name yet (getting info) "
                "goes by the title of the search row indexers.grab took it "
                "from, with \"named_by\": \"its grab\", and \"q\" finds "
                "it by that; one the butler did not grab, or grabbed before "
                "its last restart, shows \"(a hash)\".",
                "States: downloading, stalled, getting info, queued, "
                "stopped, checking, seeding, done, error, missing files, "
                "moving. getting info: the client has no description of "
                "the torrent yet and waits for someone who has it (a "
                "store's wait says getting_info for that). " + STALLED,
                "A torrent whose percent is lower than it was before: "
                "torrents.transfer says since when the client program runs "
                "and how much it threw away. A client that was started "
                "since goes on from what it had last saved.",
                "A torrent of the category inbox that lies complete in the "
                "library's inbox is taken out of the client by this list, "
                "as by indexers.wait: its files stay, and \"arrived\" shows "
                "it with its \"path\"."),
       keys=("show", "q")),
    Op("torrents.transfer", _transfer, "",
       "Whether the torrent client is connected, how fast it downloads "
       "and uploads in all, how long a finished torrent goes on uploading "
       "(the house's rule), and since when the client program runs.",
       details=("connection: connected, firewalled or disconnected.", share.HELP,
                "running_since: when the client program was started (left "
                "out when the client does not say). A client that starts "
                "goes on from what it had last saved, so every unfinished "
                "torrent falls back to that; for an hour after a start "
                "\"note\" says so.",
                "wasted: how much the client fetched and threw away since "
                "it started (pieces that were damaged or came twice); left "
                "out when it is nothing. A little is normal.",
                "When a download's percent falls back, look here: a "
                "running_since later than the moment the download still "
                "showed more explains it. When it keeps falling back the "
                "client keeps being started: tell the user.")),
    Op("torrents.stop", _stop, '\'{"torrent": "r-k3v9x2ab"}\'',
       "Stop one torrent: it keeps its place and its files and neither "
       "downloads nor seeds until torrents.start.",
       details=(TORRENT,
                "\"state\" in the answer is the state after the stop (stopped, "
                "or done for a finished one); it is left out when the client "
                "had not shown the change yet. torrents.start does the same.",
                "Nothing starts it by itself: the house's disk guard starts "
                "only the torrents it stopped. A store that waits for it "
                "sees paused."),
       keys=("torrent",)),
    Op("torrents.start", _start, '\'{"torrent": "r-k3v9x2ab"}\'',
       "Start a stopped torrent again.",
       details=(TORRENT,
                "Refused for an unfinished torrent while the disk has less "
                "than %d GB free: the disk guard stops downloads then and "
                "starts them by itself above %d GB."
                % (STOP_BELOW_GB, START_ABOVE_GB),
                "The client runs %d downloads at a time; a started one can "
                "say queued first." % AT_A_TIME),
       keys=("torrent",)),
    Op("torrents.cancel", _cancel, '\'{"torrent": "r-k3v9x2ab"}\'',
       "End one torrent that is on its way, or a store's finished one: it "
       "leaves the client and the client's files of it are deleted. Nothing "
       "in a library is touched.",
       details=(TORRENT, COPY,
                "A torrent of no store's category is cancelled only while "
                "it is plainly downloading. Once it is complete, or the "
                "client is checking or missing its files, they may be the "
                "only copy: torrents.delete takes it, in two calls.",
                "Files are deleted only in the client's own download "
                "folder. A torrent that went on in the library's inbox "
                "itself (it took up files that lay there) leaves the client "
                "and its files stay: \"note\" says so."),
       keys=("torrent",)),
    Op("torrents.delete", _delete, '\'{"torrent": "r-k3v9x2ab"}\'',
       "Delete a torrent that no store owns, with its files. It cannot be "
       "undone and takes two calls.",
       details=(TORRENT,
                "The first call does nothing: it answers what would go (the "
                "name, the size) and a \"confirm\" handle. The same call "
                "with \"confirm\" added does it; \"code\" carries the "
                "user's code when the butler asks for one.",
                "Only for a torrent of no store's category that is complete "
                "(or whose files the client is checking or missing): no "
                "store holds a copy of it. Every other torrent is ended by "
                "torrents.cancel."),
       keys=("torrent",) + sure.KEYS),
    Op("torrents.recheck", _recheck, '\'{"torrent": "r-k3v9x2ab"}\'',
       "Let the client read a torrent's files again and count what is "
       "really there (for error or missing files).",
       details=(TORRENT,
                "It takes minutes for a large torrent, which says checking "
                "meanwhile; a store that waits for it only sees it later."),
       keys=("torrent",)),
    Op("torrents.reannounce", _reannounce, '\'{"torrent": "r-k3v9x2ab"}\'',
       "Ask a torrent's trackers and the peer network again, for one that "
       "is stalled or finds no seeds.",
       details=(TORRENT,
                "Only an unfinished torrent that runs asks: a complete one "
                "(seeding, done) needs no peers and is refused without "
                "being counted. The butler counts: after %d "
                "times within an hour it refuses and names the next step "
                "(another release through the store's .retry)." % ASKED_MOST,
                "No tracker's address or answer is shown; the row's seeds "
                "in torrents.list tell whether it helped.",
                "For a torrent that indexers.grab brought it is a try of "
                "that fetch: indexers.wait lists it under \"tried\", and "
                "when the torrent stays stalled it names the next step."),
       keys=("torrent",)),
]
