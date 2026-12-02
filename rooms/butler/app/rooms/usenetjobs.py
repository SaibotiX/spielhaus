# rooms/butler/app/rooms/usenetjobs.py — the errands of the usenet room
# (rooms/usenet.py) that do something to the client or to one of its jobs:
# pause and resume (the whole client, or one job), a job's priority,
# cancel (a job that is on its way), forget (a job in the history) and
# retry (a failed one). rooms/usenet.py puts OPS into the room's list.
#
# Nothing here touches a library: a job that is on its way has only its
# own working files, a failed one only leftovers, and what a completed one
# unpacked stays where it is. So none of these takes the second look
# (core/sure.py); what they must not do is surprise a store. A job of the
# categories movies, tv, music and books is a store's download: pausing,
# cancelling and a priority are allowed and the answer says what the store
# makes of it; forgetting and retrying it are refused, because the store
# imports, blocklists and searches again by what the client's history says.
# Every job is looked up again right before anything is done to it, so an
# errand never acts on what a list said a while ago.

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused

from rooms import clientparts
from rooms import usenetparts as parts
from rooms.usenetparts import call

ROOM = parts.ROOM
PAUSE_BELOW_GB, LOW = parts.PAUSE_BELOW_GB, parts.LOW
GRABS = parts.GRABS                     # the room whose grabs the tally follows (indexers.wait)
KIND = "manga"                          # what a grab under the category manga fetches (core/ways.py)
PRIORITIES = {"low": "-1", "normal": "0", "high": "1"}
FOLLOW = "butler indexers.wait '{\"job\": \"%s\"}'"

DISK = ("The client paused itself: the disk has %s free and the house pauses "
        "downloads below %d GB. It goes on by itself only when there is room: "
        "a download that is being unpacked frees its packed copy, anything "
        "else the user has to free. \"check\" says whether another look is "
        "worth it.")
HAND = ("The client is paused although the disk has %s free (the house "
        "pauses it only below %d GB): %s. Nothing downloads from Usenet, for "
        "any store, until `butler usenet.resume`; ask the user first unless "
        "you paused it yourself.")
UNKNOWN = ("The client is paused and does not say how much room the disk "
           "has. The house pauses it by itself only below %d GB free. `butler "
           "usenet.resume` starts it when it was paused by hand, and says so "
           "when it pauses itself at once.")
GONE = ("The Usenet client no longer has that job: it was cancelled or "
        "forgotten, or its store took it out after dealing with it. `butler "
        "usenet.queue` and `butler usenet.history` show what is there now.")
THROUGH = ("That job is no longer on its way: the client lists it as %s in "
           "its history. Only a job in the queue can be paused, resumed or "
           "given a priority; `butler usenet.history` shows what can be done "
           "with a failed one (usenet.retry, usenet.forget).")
CLIENT_PAUSED = ("The whole client is paused: nothing downloads from Usenet, "
                 "for any store, until `butler usenet.resume`. Nothing starts "
                 "it by itself: resume it before you finish, or tell the "
                 "user that you left it paused. The stores' waits say "
                 "paused meanwhile, and stalled at once.")
# A pause by hand is not waited for (core/tally.py: BY_HAND): no patience
# of the house's disk guard applies to it.
JOB_PAUSED = ("It stays paused until `butler usenet.resume` with this job; "
              "nothing starts it by itself. A store that waits for it sees "
              "paused and says \"paused_by\": \"hand\", and its wait calls "
              "that stalled at once: no waiting ends such a pause.")
LOW_DISK = ("The disk has %s free: below %d GB the client pauses itself as "
            "soon as it writes. Only free space helps: tell the user that "
            "space has to be freed.")
NOT_SHOWN = ("The client was told to pause this job and still lists it as "
             "%s. While it holds a new post back for a few minutes before "
             "starting it (propagating), it shows that word whatever else "
             "holds; the pause shows once that time is over. `butler "
             "usenet.job` with this job says where it stands then, and a "
             "store that waits for it says queued meanwhile, not paused.")
STORES_OWN = ("This job is the %(room)s room's download. While that room "
              "lists it (`butler %(room)s.queue`), the room deals with it by "
              "itself and takes it out of this list afterwards (%(what)s); "
              "`butler %(room)s.status` says where the title stands and "
              "`butler %(room)s.retry` fetches another release. When the "
              "room no longer lists it (its title was deleted, or the "
              "download was dropped), nothing imports it: the row leaves "
              "this list after %(days)d days by itself, and what a "
              "completed job downloaded stays in the house's download "
              "folder, where no room shows it. Tell the user: the operator "
              "deletes it on the server.")
# The books room (Bindery) ends a download in the client's queue only: a
# job that failed lies in the client's history, and the room leaves it
# there, with what it left on the disk. The room's errands take such a job
# out with the room's row (rooms/booksroom.py: drop), and one the room no
# longer lists is forgotten here like a job of no store.
BOOKS_OWN = ("This job is the books room's download, and that room still "
             "lists it (`butler books.queue` shows it with its book's id). "
             "`butler books.stop` with that id takes it out of the room's "
             "list and out of this one, whatever the book's state; for a "
             "book that has no file yet, `butler books.retry` takes it out, "
             "blocklists its release and grabs another.")


def _notes(app):
    """What the butler did to the client itself: {"paused_at": when}."""
    return app.client("usenet-notes", dict)


def pause_note(app, free):
    """Why the client is paused, as far as the free space and the butler's
    own doing tell."""
    if free is not None and free < LOW:
        return DISK % (shape.disk(free), PAUSE_BELOW_GB)
    if free is None:
        return UNKNOWN % PAUSE_BELOW_GB
    at = _notes(app).get("paused_at")
    how = ("it was paused with usenet.pause %s ago" % tally.span(app.clock() - at)
           if at is not None else "it was paused by hand in its page")
    return HAND % (shape.disk(free), PAUSE_BELOW_GB, how)


def hand_pause(app):
    """For whoever waits for a Usenet download that says paused (the
    stores): the sentence to show when the whole client was paused by
    hand, which no waiting ends, else None (not paused, paused for room
    on the disk, or the client does not say). One request; a client that
    cannot be asked is a refusal, as everywhere."""
    queue = _client_queue(app)
    if parts.paused_by(queue) != "hand":
        return None
    return pause_note(app, parts.free(queue))


def unpaused(app):
    """The client was seen running: the butler's own pause is over."""
    _notes(app).pop("paused_at", None)


def _held(ctx):
    """The job an errand names, looked up now: (its id, "queue" or
    "history", its slot, the queue). Refused when the client no longer has
    it."""
    ident = parts.job_id(ctx.app, ctx.args.text("job", 20))
    where, slot, queue = parts.find(ctx.app, ident)
    if where is None:
        raise Refused("unknown", GONE, 404)
    return ident, where, slot, queue


def _queued(ctx):
    """The same for an errand that needs the job in the queue."""
    ident, where, slot, queue = _held(ctx)
    if where != "queue":
        raise Refused("not_in_queue", THROUGH
                      % (parts.word(slot.get("status")) or "through"), 409)
    return ident, slot, queue


def _store_line(category):
    store = clientparts.store_of(category)
    return (" It is the %s room's download: `butler %s.status` shows how "
            "that room sees it." % (store, store)) if store else ""


def _client_queue(app):
    """The queue without its jobs: whether it is paused, the free space."""
    return clientmod.as_dict(call(app, "queue", limit="1").get("queue"))


def _pause(ctx):
    app = ctx.app
    if ctx.args.has("job"):
        ident, slot, _queue = _queued(ctx)
        call(app, "queue", name="pause", value=ident)
        out = {"paused": True, "name": clientparts.named(slot.get("filename")),
               "note": JOB_PAUSED + _store_line(slot.get("cat"))}
        try:                            # the pause is sent: a look that fails adds nothing
            seen = parts.view(app, ident)
        except Refused:
            seen = None
        if seen and seen.get("where") == "queue" and seen.get("state") != "paused":
            out["state"] = seen.get("state") or "queued"
            out["note"] = NOT_SHOWN % out["state"] + _store_line(slot.get("cat"))
        return out
    queue = _client_queue(app)
    if queue.get("paused"):
        return {"paused": True,
                "did": ["nothing: the client was paused already"],
                "why_paused": pause_note(app, parts.free(queue))}
    call(app, "pause")
    _notes(app)["paused_at"] = app.clock()
    return {"paused": True, "note": CLIENT_PAUSED}


def _resume(ctx):
    app = ctx.app
    if ctx.args.has("job"):
        ident, slot, queue = _queued(ctx)
        call(app, "queue", name="resume", value=ident)
        # the same two things a resume of the whole client says (the help
        # promises both)
        free = parts.free(queue)
        out = {"resumed": True, "name": clientparts.named(slot.get("filename")),
               "client_paused": bool(queue.get("paused")),
               "disk_free": shape.disk(free)}
        if queue.get("paused"):
            out["note"] = ("The job is no longer held back, but the whole "
                           "client is paused, so it still does not move. "
                           + pause_note(app, free))
        elif free is not None and free < LOW:
            out["note"] = LOW_DISK % (shape.disk(free), PAUSE_BELOW_GB)
        return {key: value for key, value in out.items() if value is not None}
    queue = _client_queue(app)
    free = parts.free(queue)
    if not queue.get("paused"):
        unpaused(app)
        return {"resumed": False, "paused": False,
                "did": ["nothing: the client was not paused"]}
    call(app, "resume")
    unpaused(app)
    out = {"resumed": True, "paused": bool(_client_queue(app).get("paused")),
           "disk_free": shape.disk(free)}
    if free is not None and free < LOW:
        out["note"] = LOW_DISK % (shape.disk(free), PAUSE_BELOW_GB)
    elif out["paused"]:
        out["note"] = ("The client still says paused right after the resume: "
                       "it paused itself. Tell the user; `butler "
                       "usenet.queue` shows the free space.")
    return {key: value for key, value in out.items() if value is not None}


def _priority(ctx):
    ctx.args.get("priority", True)
    wanted = ctx.args.choice("priority", tuple(PRIORITIES), "normal")
    ident, slot, _queue = _queued(ctx)
    held = parts.word(slot.get("status")) == "paused"
    answer = call(ctx.app, "queue", name="priority", value=ident,
                  value2=PRIORITIES[wanted])
    place = shape.whole(answer.get("position"))
    out = {"priority": wanted, "name": clientparts.named(slot.get("filename"))}
    if place is not None and place >= 0:
        out["position"] = place + 1
    if held:
        # the client starts a paused job when its priority changes: the
        # pause was somebody's, so it is put back at once
        call(ctx.app, "queue", name="pause", value=ident)
        out["paused"] = True
        # in between it runs, so its percent can move a little; the note
        # says so, lest it is taken for one that does not stay paused
        out["note"] = ("This job was paused and stays paused: only its place "
                       "in the queue changed. The client starts a paused job "
                       "when its place changes, and the butler pauses it again "
                       "at once: a few MB come in between, so its percent can "
                       "move a little, once. `butler usenet.resume` with this "
                       "job starts it.")
    return out


def _cancel(ctx):
    app = ctx.app
    ident, where, slot, _queue = _held(ctx)
    state = parts.word(slot.get("status"))
    if where == "history" and state == "failed":
        raise Refused("not_on_its_way", "That job has failed already, so "
                      "there is nothing to cancel: `butler usenet.retry` "
                      "tries it once more, `butler usenet.forget` takes it "
                      "and its leftovers out of the list.", 409)
    if where == "history" and state == "completed":
        raise Refused("not_on_its_way", "That job is through already (the "
                      "client lists it as completed), so there is nothing to "
                      "cancel. What it downloaded is its store's to import; "
                      "a manga is in the manga library already, and what "
                      "indexers.grab sent into the inbox lies there.", 409)
    parts.delete(app, where, ident)
    app.tally.close(GRABS, parts.fetch_key(app, ident), keep=True)  # a search says so
    store = clientparts.store_of(slot.get("cat") if where == "queue"
                                 else slot.get("category"))
    if store:                           # its store goes on listing it for a while
        clientparts.cancel_noted(app, store, ident)
    return {"cancelled": True,
            "name": clientparts.named(slot.get("filename") or slot.get("name")),
            "was": state or "queued",
            "note": clientparts.behind_its_back(store) if store else (
                "It is out of the client, and what it had downloaded so far "
                "is deleted. Nothing in a library was touched.")}


def _forget(ctx):
    app = ctx.app
    ident, where, slot, _queue = _held(ctx)
    state = parts.word(slot.get("status"))
    store = clientparts.store_of(slot.get("cat") if where == "queue"
                                 else slot.get("category"))
    if where == "queue" or state not in parts.THROUGH:
        # a store's download is ended in its store, which is then told
        raise Refused("on_its_way", "That job is still on its way (%s): %s"
                      % (state or "queued", (
                          "it is the %(room)s room's download, and `butler "
                          "%(room)s.stop` is the errand that ends it (`butler "
                          "%(room)s.queue` shows it with its title's id)."
                          % {"room": store} if store else
                          "`butler usenet.cancel` ends it.")), 409)
    if store == "books" and state == "failed":
        from rooms import booksroom         # that module reaches this one (rooms/downloads.py)
        if booksroom.lists(app, ident):
            raise Refused("wrong_room", BOOKS_OWN, 409)
    elif store:
        raise Refused("wrong_room", STORES_OWN % {
            "room": store, "days": parts.HISTORY_DAYS, "what": (
                "a failed one after it has blocklisted the release"
                if state == "failed" else "a completed one after the import")},
            409)
    failed = state == "failed"
    parts.delete(app, "history", ident, files=failed)
    app.tally.close(GRABS, parts.fetch_key(app, ident), keep=True, arrived=not failed)
    return {"forgotten": True, "name": clientparts.named(slot.get("name")),
            "was": state,
            "note": ("It is out of the list and its leftover files are "
                     "deleted; it cannot be tried again here." if failed else
                     "Only the list's row is gone. What it downloaded stays "
                     "where it is (a manga in the manga library, what "
                     "indexers.grab sent into the inbox there; `butler "
                     "files.list` shows it).")}


def _retry(ctx):
    app = ctx.app
    ident, where, slot, _queue = _held(ctx)
    state = parts.word(slot.get("status"))
    if where != "history" or state != "failed":
        raise Refused("not_failed", "Only a failed job can be tried again, "
                      "and the client lists this one as %s."
                      % (state or "queued"), 409)
    store = clientparts.store_of(slot.get("category"))
    if store:
        raise Refused("wrong_room", "This job is the %(room)s room's "
                      "download: that room blocklists a failed release and "
                      "fetches another one, which a retry here would work "
                      "against. `butler %(room)s.retry` is the errand."
                      % {"room": store}, 409)
    key = parts.fetch_key(app, ident)
    app.tally.may(GRABS, key)           # refused once this download's budget is spent
    new = call(app, "retry", value=ident).get("nzo_id")
    if not parts.readable(new):
        new = ident
    if new != ident:
        key = parts.moved(app, ident, new)
    made = parts.handle(app, new)
    # a manga by its category; any other fetch keeps the kind its grab gave it
    kind = KIND if parts.word(slot.get("category")) == KIND else ""
    fetch = app.tally.act(GRABS, key, "retry", FOLLOW % made, kind)
    return {"retried": True, "name": clientparts.named(slot.get("name")),
            "job": made, "tries": "%d of %d" % (fetch.tries, tally.BUDGET),
            "note": ("It is in the queue again. `%s` follows it. The butler "
                     "counts the tries; a job that fails the same way once "
                     "more will not get there, and another row of "
                     "indexers.search is the way then." % (FOLLOW % made))}


STORE_SAYS = ("A job of the categories movies, tv, music or books is a "
              "store's download (the row's \"category\").")

OPS = [
    Op("usenet.pause", _pause, '\'{"job": "r-k3v9x2ab"}\'',
       "Pause one job of the Usenet client, or, without a job, the whole "
       "client. It stays paused until usenet.resume.",
       details=("job: a handle from usenet.queue. Left out, the whole client "
                "stops: nothing downloads from Usenet for any store. Resume "
                "it before you finish, or tell the user you left it paused.",
                "A store that waits for a download paused here sees paused "
                "and says \"paused_by\": \"hand\"; its wait calls that "
                "stalled at once, because nothing but usenet.resume ends it "
                "(only a pause the house made for room on the disk is waited "
                "for, %s). Nothing is lost by a pause."
                % tally.span(tally.QUIET["paused"]),
                "A job the client still holds back before starting it "
                "(propagating) goes on saying that word: the answer then "
                "carries \"state\" and says so, and the pause shows when "
                "that time is over.",
                "The house pauses the client by itself while the disk has "
                "less than 12 GB free; that pause ends only with free "
                "space, not with an errand."),
       keys=("job",)),
    Op("usenet.resume", _resume, '\'{"job": "r-k3v9x2ab"}\'',
       "Start a paused job again, or, without a job, the whole client.",
       details=("job: a handle from usenet.queue; left out, the client "
                "itself is resumed.",
                "The answer says whether the client is still paused "
                "afterwards (\"paused\"; beside a job \"client_paused\": a "
                "job of a paused client does not move) and how much room "
                "the disk has (\"disk_free\"): below 12 GB free the client "
                "pauses itself at once, and only free space helps."),
       keys=("job",)),
    Op("usenet.priority", _priority,
       '\'{"job": "r-k3v9x2ab", "priority": "high"}\'',
       "Move a job of the queue up or down: low, normal or high.",
       details=("job: a handle from usenet.queue.",
                "priority: low, normal or high. The answer's position is "
                "its new place in the queue (1 is next).",
                "It only changes the order in the client; a store that "
                "waits for the job is not affected. A job that was paused "
                "stays paused (the answer then says \"paused\": true): "
                "usenet.resume starts it. Its percent can move a little at "
                "that moment: the client starts it when its place changes, "
                "and the butler pauses it again at once."),
       keys=("job", "priority")),
    Op("usenet.cancel", _cancel, '\'{"job": "r-k3v9x2ab"}\'',
       "End a job that is on its way: it leaves the client and what it had "
       "downloaded so far is deleted. Nothing in a library is touched.",
       details=("job: a handle from usenet.queue (or from usenet.history "
                "for one that is still being repaired or unpacked).",
                STORE_SAYS + " That store is not told when its job is "
                "cancelled here: its status then shows the download as "
                "lost, and its .retry searches for another release. To end "
                "a store's download use the store's own .stop.",
                "A job that failed or completed already is refused: "
                "usenet.retry and usenet.forget are for those."),
       keys=("job",)),
    Op("usenet.forget", _forget, '\'{"job": "r-k3v9x2ab"}\'',
       "Take a failed or completed job out of the client's history. A "
       "failed one's leftover files go with it; what a completed one "
       "downloaded stays.",
       details=("job: a handle from usenet.history.",
                "For what no store looks after: what indexers.grab "
                "brought stays listed for %d days otherwise."
                % parts.HISTORY_DAYS,
                STORE_SAYS + " Such a job is refused here: its store "
                "imports it or blocklists it by what this list says, and "
                "takes it out itself. One kind is taken all the same: a "
                "failed job of the books room that the room no longer "
                "lists (that room leaves a failed job in this list; "
                "books.retry and books.stop take it out with the room's "
                "row)."),
       keys=("job",)),
    Op("usenet.retry", _retry, '\'{"job": "r-k3v9x2ab"}\'',
       "Try a failed job once more: the client downloads again what was "
       "missing and repairs and unpacks it.",
       details=("job: a handle from usenet.history (a row that says "
                "failed). The answer carries the job's new handle and the "
                "command that follows it.",
                "Worth one try after the disk was full or the client was "
                "interrupted; a release with missing articles fails again. "
                "The butler counts the tries of one download and refuses "
                "after %d." % tally.BUDGET,
                STORE_SAYS + " Such a job is refused here: its store's "
                ".retry blocklists the release and fetches another."),
       keys=("job",)),
]
