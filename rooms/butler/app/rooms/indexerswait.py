# rooms/butler/app/rooms/indexerswait.py — indexers.wait: one check of a
# download that indexers.grab began (rooms/indexersgrab.py, which puts OPS
# into the room's list), until it lies in the manga library or in the
# library's inbox, or has failed. Nothing registers this module.
#
# A torrent of the category inbox has arrived when the client has every
# file of it and has copied it into the inbox. The wait then takes it out
# of the client and leaves its files (rooms/torrentsparts.py: release;
# torrents.list does the same for one nobody waited for): they are the
# user's from then on, nothing seeds from the inbox, and a move breaks
# nothing. Until both are true the torrent stays in the client, whatever
# its state, so nothing is lost. A torrent's hash, its magnet link and its
# folders never leave: a torrent goes out under the handle torrents.list
# gives it, a Usenet job under the one of usenet.queue, and of all folders
# only a place inside the manga library or the inbox is named, as the
# Files room names it.

from core import handles, tally
from core.opkit import Op, Refused

from rooms import clientparts
from rooms import indexerswords as words
from rooms import torrentsasked
from rooms import torrentsnames
from rooms import torrentsparts as torrents
from rooms import usenetparts as jobs

ROOM = 'indexers'
KIND = "manga"                          # what the old road fetches (core/ways.py)
MANGA, INBOX = "manga", "inbox"         # the Usenet client's two categories for a grab here
FOLLOW = "butler indexers.wait '{\"job\": \"%s\"}'"
FOLLOW_TORRENT = "butler indexers.wait '{\"torrent\": \"%s\"}'"
QUIET = {"unpacking": 900.0}            # a patience for the one state the tally does not know
T_QUIET = {"moving": 900.0, "checking": 900.0, "landed": 300.0}  # ... and for a torrent's three
STATES = {"paused": "paused", "queued": "queued", "propagating": "waiting"}
T_STATES = {"getting info": "getting_info", "queued": "queued",
            "stopped": "paused", "checking": "checking", "moving": "moving",
            "error": "failed", "missing files": "failed"}


def _look(app, ident):
    """Where one grabbed job stands, in the tally's state words; a
    finished one with "path", its place in the manga library or in the
    inbox."""
    where, slot, queue = jobs.find(app, ident)
    if where is None:
        return {"state": "gone"}
    row = jobs.shown(where, slot, queue)
    state = row.pop("state", "")
    if row["where"] == "history":
        row["state"] = ("done" if state == "completed" else "failed"
                        if state == "failed" else "unpacking")
        if row["state"] == "done" and jobs.place(slot):
            row["path"] = jobs.place(slot)
    else:
        row["state"] = STATES.get(state, "downloading")
        row.update(jobs.hand_pause(queue, slot, jobs.handle(app, ident)))
    row.pop("priority", None)
    return row


def _look_torrent(app, ident):
    """Where one grabbed torrent stands, in the tally's state words. One
    that has arrived (rooms/torrentsparts.py: arrived) is taken out of the
    client, its files stay, and it says "done" with "path", its place in
    the inbox; "landed" while the client refuses to let it go. One the
    butler took out before says "done" from memory."""
    item = torrents.one(app, ident)
    if item is None:
        kept = torrents.landed(app, ident)
        return {"state": "gone"} if kept is None else dict(
            {name: kept[name] for name in ("name", "size", "path")
             if kept.get(name)}, state="done")
    row = torrentsnames.row(app, item)
    word = row.get("state")
    view = {name: row[name] for name in ("name", "named_by", "percent", "size", "left",
                                         "eta", "speed", "category") if name in row}
    if not torrents.complete(item):
        torrents.forget(app, ident)     # the client's again: an earlier arrival is history
        view["state"] = T_STATES.get(word, "downloading")
        held = torrents.asking(item, app.clock())
        if held is not None:            # without its description: the patience counts from there
            view[tally.HELD] = held
        view.update(torrents.hand_stop(app, word, clientparts.handle(
            app, torrents.ROOM, "hash", ident)))
        if word == "stalled":
            view["note"] = words.NO_PEERS
        return view
    path = torrents.arrived(item)
    if path is None:
        view["state"] = "moving"        # complete, and not seen in the inbox (yet)
    else:                               # out of the client; its files stay
        view.update(path=path, state="done" if torrents.release(
            app, ident, item) else "landed")
    return view


def _ended(app, key):
    """True when the butler follows no fetch under `key`: none was begun,
    or it was ended (a cancel, a forget, an arrival, a check that found
    the download gone)."""
    past = app.tally.peek(ROOM, key)
    return past is None or not past.followed


def _fetched(app, key, category=""):
    """What a followed download fetches, as core/ways.py names the kinds:
    what its grab said; for one that no grab of this butler's began, a
    manga when it is of that category."""
    past = app.tally.peek(ROOM, key)
    return (past.kind if past is not None else "") or (
        KIND if category == MANGA else "")


def _wait_job(ctx, minutes):
    app = ctx.app
    ident = jobs.job_id(app, ctx.args.text("job", 20))
    first = _look(app, ident)           # is it there at all, and is it this room's to follow?
    category = str(first.get("category") or "").lower()
    store = clientparts.store_of(category)
    if store:
        raise Refused("wrong_room", words.STORES_OWN
                      % {"thing": "job", "room": store}, 409)
    handle, key = jobs.handle(app, ident), jobs.fetch_key(app, ident)
    if first["state"] == "gone" and _ended(app, key):
        raise Refused("unknown", words.JOB_GONE, 404)   # nothing to follow
    kind = _fetched(app, key, category)
    done = words.DONE_MANGA if category != INBOX else (
        words.DONE_INBOX + words.THEN.get(kind, words.THEN[""]))
    out = tally.wait(ctx, key, lambda: _look(app, ident), FOLLOW % handle,
                     minutes=minutes, kind=kind, says=dict(words.JOB, done=done),
                     quiet=QUIET, failed=jobs.failed(ident))
    if out.get("state") == "gone":      # told once; it leaves `butler pending`
        app.tally.close(ROOM, key, keep=True)
    out["job"] = handle
    return out


def _wait_torrent(ctx, minutes):
    app = ctx.app
    payload = app.handles.get(torrents.ROOM, ctx.args.text("torrent", 20))
    ident = payload.get("hash") if isinstance(payload, dict) else None
    if not isinstance(ident, str) or not torrents.HASH.fullmatch(ident):
        raise Refused("stale_handle", handles.STALE, 404)
    ident = ident.lower()
    key, kept = torrents.fetch_key(ident), torrents.landed(app, ident)
    item = torrents.one(app, ident)     # is it there at all, and is it this room's to follow?
    if item is None:
        # cancelled or deleted, and its fetch ended with that: a wait must not
        # take it up again as "gone, trouble" and put it back into `butler
        # pending` with a next that can only say gone
        if kept is None and _ended(app, key):
            past = app.tally.peek(ROOM, key)
            raise Refused("unknown", words.ARRIVED_BEFORE if past is not None
                          and past.verdict == "done" else words.GONE, 404)
    else:
        category = str(item.get("category") or "")
        store = clientparts.store_of(category)
        if store:
            raise Refused("wrong_room", words.STORES_OWN
                          % {"thing": "torrent", "room": store}, 409)
        if category != torrents.INBOX:
            raise Refused("wrong_room", words.NOT_A_GRAB, 409)
    handle = clientparts.handle(app, torrents.ROOM, "hash", ident)
    again = FOLLOW_TORRENT % handle
    kind = _fetched(app, key) or (kept or {}).get("kind", "")
    says = dict(words.TORRENT, done=words.DONE_TORRENT
                + words.THEN.get(kind, words.THEN[""]))
    # its trackers were asked again and it is no further than it was then:
    # a stalled check names the next step, not that one once more.
    # Asked before the wait: a check says stalled only of a torrent nothing
    # changed about for a whole patience, so it is no further at its end
    if item is not None and torrentsasked.in_vain(
            app, key, torrents.row_of(item).get("percent")):
        says.update(words.ASKED_IN_VAIN)
    out = tally.wait(ctx, key, lambda: _look_torrent(app, ident), again,
                     minutes=minutes, kind=kind, says=says, quiet=T_QUIET,
                     failed=jobs.failed(ident))
    if out.get("state") == "gone":      # told once; it leaves `butler pending`
        torrents.ended(app, ident)
    out["torrent"] = handle
    return out


def _wait(ctx):
    minutes = ctx.args.whole("minutes", 1, tally.MINUTES_MAX, required=False)
    if ctx.args.has("job") == ctx.args.has("torrent"):
        raise Refused("bad_args", words.ONE_OF)
    if ctx.args.has("torrent"):
        return _wait_torrent(ctx, minutes)
    return _wait_job(ctx, minutes)


OPS = [
    Op("indexers.wait", _wait, '\'{"job": "r-k3v9x2ab"}\'',
       "One check of a grabbed download: it comes back when the download is "
       "there, has failed or needs a decision, when nothing has moved for "
       "too long, or when this check's time is over, and says in \"check\" "
       "what to do next.",
       details=("job: the handle of a Usenet download (from indexers.grab, "
                "usenet.queue, usenet.history or usenet.retry). torrent: "
                "the handle of a torrent of the category inbox (from "
                "indexers.grab or torrents.list). One of the two; each "
                "answer carries the handle to use next, and "
                "check.what_now the command.",
                tally.TEN,
                "States of a Usenet download: queued, downloading, paused, "
                "waiting, unpacking, done, failed, gone. Of a torrent: "
                "getting_info, queued, downloading, paused (stopped in the "
                "client), checking, moving (complete, being copied into the "
                "inbox), landed (it lies in the inbox, and the client has "
                "not let it go yet), done, failed, gone.",
                "done carries \"path\": where it lies in the manga library "
                "or in the inbox, as the Files room names it. A torrent "
                "that lies in the inbox is taken out of the torrent client "
                "by this errand (and by torrents.list, for one nobody "
                "waited for) and its files are left there: nothing seeds "
                "from the inbox. check.what_now says what to do with a "
                "thing of its kind there.",
                "A download that failed counts once against the fetch's "
                "five (check.spent), also one that usenet.retry tried "
                "again. check.verdict: done, fine (run the same wait), "
                "slow, stalled or trouble (take the step check.what_now "
                "names), exhausted (stop; check.what_now names the next "
                "way or says to report; a torrent the client still holds "
                "goes on there by itself, and what_now says so).",
                "minutes: 1 to 9, only when a check of another length is "
                "wanted. No shell loop and no sleep is needed. A store's "
                "download is refused: the store's own wait follows it."),
       keys=("job", "torrent", "minutes")),
]
