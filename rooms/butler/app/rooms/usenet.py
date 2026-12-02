# rooms/butler/app/rooms/usenet.py — the usenet room (SABnzbd), the Usenet
# download client the stores hand their releases to first, and the road for
# manga from Usenet and for what no store fetches (indexers.grab: into the
# manga library, or into the library's inbox). These errands look: what is
# downloading right now, how fast, how much is left, what finished or
# failed lately with the reason the client gives, and where one job
# stands. The errands that pause, resume, cancel, forget and retry are in
# rooms/usenetjobs.py; what all of them share, and the list of what the
# butler may ask of the client at all, is in rooms/usenetparts.py.
#
# Every call is a POST to /api with a form body that carries the key, so
# the key never travels in a URL. The client's own answers name folders,
# logs and the address a job came from (storage, path, stage_log, url);
# none of that is passed on, and a job goes out under a handle, never
# under the client's id. One kind of place is named, and only as the Files
# room names it: where a finished job lies inside the manga library or the
# library's inbox (rooms/usenetparts.py: place), because no store keeps
# what indexers.grab brought and nothing else says where it went.
#
# The client pauses by itself while the disk has less than 12 GB free (the
# house's setting, rooms/usenet/wire.sh) and goes on when there is room
# again; the queue says how much is free, so a pause explains itself, and
# the tally counts the looks at such a pause (core/tally.py: repeat), so
# nobody is told to look without end. The stores take their own finished
# or failed jobs out of the client's history once they have dealt with
# them; what indexers.grab brought is no store's, and stays listed for
# seven days.
#
# lookup() and remove() are for the stores (rooms/downloads.py): a store's
# own list loses a download for a moment whenever one of its looks at this
# client fails; the client itself knows, and lookup() asks it for the one
# job the store grabbed.

from core import client as clientmod
from core import shape, tally
from core.opkit import Op

from rooms import clientparts, usenetjobs
from rooms import usenetparts as parts
from rooms.usenetjobs import hand_pause  # for whoever waits for a paused download
from rooms.readwords import ONE_MORE
from rooms.usenetparts import JOB, call, lookup, remove  # the stores use them

ROOM = 'usenet'
DOES = ('the Usenet download client: what it is doing and what failed; a '
        'job paused, cancelled or tried again')
SECRETS = ('USENET_API_KEY',)
PING = '/api?mode=version&output=json'
QUEUED = 40
PAUSED_KEY = "paused"                   # the tally's name for "the client is paused for room"
INBOX = "inbox"                         # rooms/usenet/wire.sh: the category for what no store fetches
PAUSE_PATIENCE = 600.0                  # an unpacking download frees its packed copy within this
PAUSE_LOOKS = 3
PAUSE_SAYS = {
    "fine": "One more look with `%(again)s` is worth it while a download "
            "is being unpacked (that frees its packed copy within minutes). "
            "The butler counts these looks and says when to stop.",
    "exhausted": "Stop looking: %(why)s. It will not start by itself. Tell "
                 "the user that space has to be freed and ask which titles "
                 "may go.",
}
EMPTY_HISTORY = ("Nothing is listed. The stores take their own downloads out "
                 "of this list once they have dealt with them: a store's own "
                 "status (movies.status and so on) says what happened to "
                 "one. What indexers.grab brought is no store's and stays "
                 "listed for %d days." % parts.HISTORY_DAYS)
STORE_JOB = ("This is the %(room)s room's download: `butler %(room)s.queue` "
             "shows how that room sees it, and its own errands (status, "
             "wait, retry, stop) are the way to deal with it. A completed "
             "one that room no longer lists (its title was deleted, or the "
             "download was dropped) is nobody's any more: what it downloaded "
             "stays in the house's download folder, where no room shows it, "
             "until the operator deletes it on the server.")


def _rows(app, slots, view, cap):
    """(the slots as rows, the note for the rows that got no handle or
    None). The first `cap` (the ones shown) get a handle each; one whose id
    the butler cannot read gets none, and the note says whose fault that
    is."""
    rows, unread = [], 0
    for slot in slots:
        row = view(slot)
        ident = slot.get("nzo_id")
        if len(rows) < cap and parts.readable(ident):
            row["job"] = parts.handle(app, ident)
        elif len(rows) < cap:
            unread += 1
        rows.append(row)
    return rows, (parts.unread_note(unread, min(len(rows), cap))
                  if unread else None)


def _queue(ctx):
    app = ctx.app
    queue = clientmod.as_dict(call(app, "queue").get("queue"))
    rows, unread = _rows(app, clientmod.as_list(queue.get("slots")),
                         parts.queue_row, QUEUED)
    out = {"paused": bool(queue.get("paused")),
           "speed": shape.clean(queue.get("speed"), 20),
           "left": shape.size(parts.left(queue)),
           "time_left": parts.time_left(queue.get("timeleft"),
                                        "paused" if queue.get("paused") else ""),
           "count": shape.whole(queue.get("noofslots"), len(rows))}
    free = parts.free(queue)
    out["disk_free"] = shape.disk(free)
    out = {key: value for key, value in out.items() if value is not None}
    for_room = free is not None and free < usenetjobs.LOW
    if out["paused"]:
        out["why_paused"] = usenetjobs.pause_note(app, free)
    else:
        usenetjobs.unpaused(app)
    if out["paused"] and for_room:
        out["check"] = tally.repeat(ctx, PAUSED_KEY, "paused",
                                    "butler usenet.queue", PAUSE_PATIENCE,
                                    PAUSE_LOOKS, says=PAUSE_SAYS)
    else:
        app.tally.close(ROOM, PAUSED_KEY)
    out.update(shape.listing("downloads", rows, QUEUED))
    if unread:
        out["note"] = unread
    return out


def _history(ctx):
    app = ctx.app
    failed = ctx.args.flag("failed")
    limit = ctx.args.whole("limit", 1, 50, required=False, default=20)
    extra = {"limit": str(limit)}
    if failed:
        extra["failed_only"] = "1"
    history = clientmod.as_dict(call(app, "history", **extra).get("history"))
    rows, unread = _rows(app, clientmod.as_list(history.get("slots"))[:limit],
                         parts.history_row, limit)
    out = {"downloads": rows,
           "count": shape.whole(history.get("noofslots"), len(rows))}
    if not rows or unread:
        out["note"] = unread or EMPTY_HISTORY
    return out


def _job(ctx):
    app = ctx.app
    given = ctx.args.text("job", 20)
    ident = parts.job_id(app, given)
    where, slot, queue = parts.find(app, ident)
    if where is None:
        return {"state": "gone", "note": usenetjobs.GONE}
    row = parts.shown(where, slot, queue)
    store = clientparts.store_of(row.get("category"))
    state = row.get("state")
    if store:
        row["hint"] = STORE_JOB % {"room": store}
    elif state == "failed":
        row["hint"] = ("`butler usenet.retry` with this job tries it once "
                       "more; `butler usenet.forget` takes it and its "
                       "leftovers out of the list.")
    elif state != "completed":
        row["hint"] = ("`%s` follows it until it is there or has failed."
                       % (usenetjobs.FOLLOW % given))
    elif row.get("category") == usenetjobs.KIND:
        if parts.place(slot):           # its place as the Files room names it
            row["path"] = parts.place(slot)
        row["hint"] = ("It is unpacked into the manga library (\"path\" is "
                       "its place there): `butler read.find` with words of "
                       "the title and \"wait\": true says when the Read room "
                       "shows it." + ONE_MORE)
    elif row.get("category") == INBOX:
        if parts.place(slot):
            row["path"] = parts.place(slot)
        row["hint"] = ("It is unpacked into the library's inbox (\"path\" "
                       "is its place there), which the Files room shows and "
                       "no player room reads: `%s` says what to do with it "
                       "there." % (usenetjobs.FOLLOW % given))
    if where == "queue" and queue.get("paused"):
        row["note"] = usenetjobs.pause_note(app, parts.free(queue))
    return row


OPS = [
    Op("usenet.queue", _queue, "",
       "What the Usenet client is downloading right now: speed, what is "
       "left, and each download with its state and percent.",
       details=("left: what all listed downloads together still have to "
                "bring, the paused ones too. time_left: the client's guess "
                "for what is running; a download that stands (paused, held "
                "back) has none, and neither has the list while nothing "
                "runs.",
                "Each row: name, state (downloading, queued, paused, "
                "fetching, propagating), percent, size, left, time_left, "
                "category, priority when it is not normal, and \"job\": the "
                "handle the other usenet errands take (valid for half an "
                "hour). A row whose id the butler could not read has no "
                "\"job\"; \"note\" then says so, and that it is the "
                "butler's fault.",
                "paused: true when the whole client is paused; why_paused "
                "then says why. The house pauses it while the disk has less "
                "than 12 GB free, and \"check\" then says whether another "
                "look is worth it; a pause by hand ends with usenet.resume.",
                "disk_free: how much room the disk has. A Usenet download "
                "needs about twice its size while it is unpacked.")),
    Op("usenet.history", _history, '\'{"failed": true, "limit": 20}\'',
       "What the Usenet client finished lately, newest first, with the "
       "reason for each failure.",
       details=("failed: true shows only the failed ones.",
                "limit: 1 to 50 rows (20 when left out).",
                "Each row: name, state (completed, failed, or repairing, "
                "extracting and so on while the client still works on it), "
                "category, when, size, why (the failure's reason in the "
                "client's words, with what they mean in brackets when the "
                "house knows them) and \"job\": the handle for usenet.job, "
                "usenet.retry and usenet.forget (missing only when the "
                "butler could not read the job's id; \"note\" then says so).",
                "A store's failed download is retried by the store "
                "(movies.retry and so on): the stores take their jobs out "
                "of this list once they have dealt with them (the books "
                "room leaves a failed one here until books.retry or "
                "books.stop takes its row out; usenet.forget takes one "
                "that room no longer lists). What "
                "indexers.grab brought is no store's and stays listed for "
                "%d days." % parts.HISTORY_DAYS),
       keys=("failed", "limit")),
    Op("usenet.job", _job, '\'{"job": "r-k3v9x2ab"}\'',
       "Where one job of the Usenet client stands right now: in the queue "
       "(state, percent, time left), in the history (completed, or failed "
       "with the reason), or gone.",
       details=("job: a handle from usenet.queue, usenet.history, "
                "usenet.retry or indexers.grab.",
                "\"hint\" names the errand that goes on from here: the "
                "store's own for a store's download, indexers.wait for "
                "what indexers.grab brought, usenet.retry or usenet.forget "
                "for a failed one."),
       keys=("job",)),
] + usenetjobs.OPS
