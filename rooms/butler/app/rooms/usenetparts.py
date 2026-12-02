# rooms/butler/app/rooms/usenetparts.py — the parts of the usenet room
# (rooms/usenet.py) that its errands, the stores and the indexers room
# share: one API call, where the client has one job right now, a job as an
# errand shows it, the handle a job goes out under, and the two functions
# the stores use (lookup, remove). Only helpers: no errand lives here and
# nothing registers this module.
#
# Every call is a POST to /api with a form body that carries the key, so
# the key never travels in a URL. The butler's key is the client's full
# one: it could read and change every setting (the provider's host and
# password, the login, the folders). ASKS is therefore the whole list of
# what call() will send, and anything else is refused here before any
# request: the queue and the history (look, pause, resume, priority,
# delete), the client's own pause and resume, and the retry of a failed
# job. No settings call, no status call (it names the provider's host and
# the VPN exit address), no warnings, no adding by address.
#
# A job is named by the client's id only inside the butler. An errand
# shows a handle instead (core/handles.py, valid for half an hour), and
# the tally (core/tally.py) knows a job by a fingerprint. Of the folders
# the client names, one kind is passed on, and only as the Files room
# names it: where a finished job lies inside the manga library or the
# library's inbox (place), so that what indexers.grab brought can be
# found, moved or deleted.

import collections
import datetime
import re
import threading

from core import client as clientmod
from core import handles, shape, tally
from core.opkit import Refused

from rooms import clientparts

ROOM = 'usenet'
MIB = 1024 * 1024
GIB = 1024 * MIB
PAUSE_BELOW_GB = shape.USENET_LOW_GB    # rooms/usenet/wire.sh: download_free, complete_free
LOW = PAUSE_BELOW_GB * GIB
HELD_MINUTES = 5                        # rooms/usenet/seed/sabnzbd.ini: propagation_delay
# A job's id as the client writes it: thirty-six characters, lower-case hex
# digits with dashes after the 8th, 12th, 16th and 20th digit. Every use is
# a fullmatch, so nothing else is ever taken for an id or sent as one.
JOB = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ASKS = {"queue": (None, "delete", "pause", "resume", "priority"),
        "history": (None, "delete"), "pause": (None,), "resume": (None,),
        "retry": (None,)}
THROUGH = ("completed", "failed")       # a job in the history that is no longer worked on
FOLLOWED = 500                          # jobs whose fetch's key is remembered
GRABS = "indexers"                      # the room whose grabs the tally follows (indexers.wait)
HISTORY_DAYS = 7                        # rooms/usenet/wire.sh: history_retention_number
TAKE_A_JOB = ("usenet.job, usenet.priority, usenet.cancel, usenet.retry, "
              "usenet.forget, indexers.wait, and usenet.pause or "
              "usenet.resume for one job")
OWN_FAULT = ("That is a fault of the butler, not of the client and not of a "
             "download: the downloads themselves go on. Tell the user, and "
             "offer to write it into the scratchpad.")
UNREAD_ID = ("The butler cannot read the id this download has in the Usenet "
             "client, so it did not ask the client about it and cannot say "
             "where the download stands. " + OWN_FAULT)
MANGA = "/library/manga/"                # where the manga category saves (rooms/usenet/wire.sh)
INBOX = "/library/inbox/"                # ... and the inbox category
SEEN = 50                               # history rows read to tell which job is new ...
SEEN_BEFORE = 100                       # ... and before a grab: more, so that an old row which
                                        # slides into view when another leaves is a known one


def _client(app):
    return app.client(ROOM, lambda: clientparts.Client(app, ROOM,
                                                       denied=(401, 403)))


def call(app, mode, **extra):
    """One API call; its answer as a dict, or the refusal. Only what ASKS
    lists is ever sent."""
    if extra.get("name") not in ASKS.get(mode, ()):
        raise ValueError("not something the butler asks of the usenet room")
    client = _client(app)
    form = {"apikey": client.secret("USENET_API_KEY"), "output": "json",
            "mode": mode}
    form.update(extra)
    value = client.value(client.request("POST", "/api", form=form))
    if not isinstance(value, dict):
        raise clientmod.refusal("bad_answer", ROOM)
    if value.get("status") is False:
        error = value.get("error")
        if isinstance(error, str) and "api key" in error.lower():
            raise clientmod.refusal("refused_key", ROOM)
        said = clientparts.plain(error, 200)
        raise Refused("room_refused", "The usenet room refused that"
                      + (": " + said if said else "."), 502)
    return value


def readable(ident):
    """True for an id of a job as the butler knows the client to write it."""
    return isinstance(ident, str) and JOB.fullmatch(ident) is not None


def unread_note(unread, shown):
    """The note of a list in which `unread` of the `shown` rows got no
    handle, because the butler could not read the id the client gave."""
    if unread >= shown:
        said = ("The butler cannot read the ids this client gives its jobs, so "
                "no row carries a \"job\" handle and the errands that take one "
                "(%s) cannot be used." % TAKE_A_JOB)
    elif unread == 1:
        said = ("The butler cannot read the id of 1 of these jobs: that row "
                "carries no \"job\" handle, so the errands that take one (%s) "
                "cannot be used for it." % TAKE_A_JOB)
    else:
        said = ("The butler cannot read the id of %d of these jobs: those rows "
                "carry no \"job\" handle, so the errands that take one (%s) "
                "cannot be used for them." % (unread, TAKE_A_JOB))
    return said + " " + OWN_FAULT


def megabytes(value):
    """SABnzbd's MB (text or number) as bytes, or None."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number < 0 or number == float("inf"):
        return None
    return int(number * MIB)


def percent(value):
    number = shape.whole(value)
    if number is None:
        try:
            number = int(round(float(value)))
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0, min(100, number))


def time_left(value, state=""):
    """How long a job still needs, as the client says it, or None when
    that is no time. For a job that stands (paused by hand or with the
    whole client, held back before it starts) the client says "0:00:00",
    which would read as "there in a moment" while much is still to come."""
    text = shape.clean(value, 20)
    if not text or state == "paused" or not text.strip("0:"):
        return None
    return text


def left(queue):
    """The bytes all jobs of the queue still have to bring, or None. The
    client's own sum leaves out every job that is paused by hand (it says
    0 B above a paused job with much still to come). So
    the jobs' own numbers are added up, when the client listed every job
    and each one says its number; else the client's sum stands."""
    slots = clientmod.as_list(queue.get("slots"))
    own = [megabytes(slot.get("mbleft")) for slot in slots]
    held = max(shape.whole(queue.get(name), 0)
               for name in ("noofslots", "noofslots_total"))
    if slots and None not in own and len(slots) >= held:
        return sum(own)
    return megabytes(queue.get("mbleft"))


def free(queue):
    """The free space of the download folder in bytes (the client says it
    in GB as text), or None."""
    try:
        number = float(queue.get("diskspace1"))
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number < 0 or number == float("inf"):
        return None
    return int(number * GIB)


def paused_by(queue, own=""):
    """Who paused a job of this queue: "room" when the client paused
    itself for room on the disk (that ends by itself once there is room),
    "hand" when a person or an errand did (the whole client although the
    disk has room, or the one job: neither ends by itself), None when the
    client does not say how much room there is."""
    if queue.get("paused"):
        room = free(queue)
        return None if room is None else "room" if room < LOW else "hand"
    return "hand" if own == "paused" else None


CLIENT_BY_HAND = ("The whole Usenet client is paused, and not for room on "
                  "the disk (%s; the house pauses it only below 12 GB free): "
                  "a hand did that, with usenet.pause or in the client's own "
                  "page. Nothing downloads from Usenet until `butler "
                  "usenet.resume`; ask the user first unless you paused it "
                  "yourself.")
JOB_BY_HAND = ("This job itself is paused in the Usenet client, and not for "
               "room on the disk (%s): a hand did that, with usenet.pause or "
               "in the client's own page. Nothing starts it by itself: "
               "`butler usenet.resume '{\"job\": \"%s\"}'` does.")


def hand_pause(queue, slot, handle):
    """For a room that follows one job itself (the indexers room):
    {"paused_by": "hand", "hint"} when the job, or the whole client, was
    paused by hand, the hint with the errand that ends it; {} for every
    other job. No waiting ends such a pause, so the tally says stalled at
    once and counts no trouble (core/tally.py), rather than waiting for it
    like for a job the disk guard holds and then counting it against its
    fetch."""
    if paused_by(queue, word(slot.get("status"))) != "hand":
        return {}
    room = free(queue)
    has = ("the disk has %s free" % shape.disk(room) if room is not None
           else "the client does not say how much room the disk has")
    hint = CLIENT_BY_HAND % has if queue.get("paused") else JOB_BY_HAND % (has, handle)
    return {"paused_by": "hand", "hint": hint}


def word(value):
    """A state word of the client, lower-cased ("downloading"), or ""."""
    return (shape.clean(value, 30) or "").lower()


def when(epoch):
    number = shape.whole(epoch)
    if not number or number <= 0:
        return None
    try:
        stamp = datetime.datetime.fromtimestamp(number, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return stamp.strftime("%Y-%m-%dT%H:%MZ")


def queue_row(slot):
    """A job of the queue as an errand shows it: named fields only."""
    priority = word(slot.get("priority"))
    row = {"name": clientparts.named(slot.get("filename")),
           "state": word(slot.get("status")) or None,
           "percent": percent(slot.get("percentage")),
           "size": shape.size(megabytes(slot.get("mb"))),
           "left": shape.size(megabytes(slot.get("mbleft"))),
           "time_left": time_left(slot.get("timeleft"), word(slot.get("status"))),
           "category": shape.clean(slot.get("cat"), 40),
           "priority": priority if priority in ("low", "high", "force") else None}
    return {key: value for key, value in row.items() if value is not None}


def history_row(slot):
    """A job of the history as an errand shows it: named fields only (its
    folders, its log and the address it came from stay here)."""
    row = {"name": clientparts.named(slot.get("name")),
           "state": word(slot.get("status")) or None,
           "category": shape.clean(slot.get("category"), 40),
           "when": when(slot.get("completed")),
           "size": shape.size(slot.get("bytes")),
           "why": clientparts.meaning(
               clientparts.plain(slot.get("fail_message"), 240)) or None}
    return {key: value for key, value in row.items() if value is not None}


def place(slot):
    """Where a finished job's files lie, as the Files room names the place
    ("manga/mangas/A Volume", "inbox/A Release"), for a job that was saved
    into the manga library or into the library's inbox; None for every
    other job and for a folder that is no plain path there. No other
    folder of the client is ever passed on."""
    return clientparts.place(slot.get("storage"), (MANGA, INBOX))


def failed(download_id):
    """How the tally reads a failed download from a look at one job that
    no store owns (core/tally.py: wait, begin): the job itself, when the
    look says "failed". It is kept as a fingerprint, and a job that was
    tried again has another id, so each failure counts once."""
    return lambda answer: [download_id] if answer.get("state") == "failed" else []


def find(app, download_id):
    """Where the client has one job right now: ("queue", its slot, the
    queue) while it is on its way, ("history", its slot, the queue) once
    it is through, (None, None, the queue) when the client knows no such
    job. A client that cannot be asked is a refusal, as everywhere."""
    queue = clientmod.as_dict(call(app, "queue", nzo_ids=download_id).get("queue"))
    for slot in clientmod.as_list(queue.get("slots")):
        if slot.get("nzo_id") == download_id:
            return "queue", slot, queue
    history = clientmod.as_dict(call(app, "history", nzo_ids=download_id).get("history"))
    for slot in clientmod.as_list(history.get("slots")):
        if slot.get("nzo_id") == download_id:
            return "history", slot, queue
    return None, None, queue


def shown(where, slot, queue):
    """One job found by find() as an errand shows it, with "where" (queue
    or history). A job of a paused client says paused, whatever its own
    state."""
    if where == "queue":
        row = queue_row(slot)
        if queue.get("paused"):
            row["state"] = "paused"
            row.pop("time_left", None)  # nothing moves: the client's time is none
    else:
        row = history_row(slot)
    row["where"] = where
    return row


def view(app, download_id):
    """One job as an errand shows it, or None when the client no longer
    has it."""
    where, slot, queue = find(app, download_id)
    return None if where is None else shown(where, slot, queue)


def _asked(download_id):
    """Whether the id a store keeps for a download is one to ask the
    client about. False for no id at all: nothing is on its way under it.
    A text the butler cannot read as a job's id is a refusal and never
    "the client knows no such job": the client may well hold it, and a
    store that took the silence for an answer would call a download lost
    that is on its way (a client whose ids take a form the butler does not
    know answers just that)."""
    if not isinstance(download_id, str) or not download_id:
        return False
    if not readable(download_id):
        raise Refused("unread_id", UNREAD_ID, 500)
    return True


def lookup(app, download_id):
    """The one job a store grabbed, by the id the store keeps for it:
    {"where": "queue", "state", "percent", "time_left"} while the client
    has it on its way, {"where": "history", "state", "why"} once it is
    through (completed, failed, or still being repaired and unpacked), or
    None when the client knows no such job. A paused one carries
    "paused_by" when that can be told: "room" (the disk; it ends by
    itself) or "hand" (it ends only with usenet.resume). A client that
    cannot be asked is a refusal, as everywhere, and so is an id the
    butler cannot read (_asked)."""
    if not _asked(download_id):
        return None
    where, slot, queue = find(app, download_id)
    if where == "queue":
        state = word(slot.get("status"))
        by = paused_by(queue, state)
        if queue.get("paused") and state not in ("paused",):
            state = "paused"
        seen = {"where": "queue", "state": state or "downloading",
                "percent": percent(slot.get("percentage")),
                "time_left": time_left(slot.get("timeleft"), state),
                "paused_by": by if state == "paused" else None}
    elif where == "history":
        seen = {"where": "history",
                "state": word(slot.get("status")) or "completed",
                "why": clientparts.meaning(
                    clientparts.plain(slot.get("fail_message"), 240)) or None}
    else:
        return None
    return {key: value for key, value in seen.items() if value is not None}


def delete(app, where, download_id, files=True):
    """Take one job out of the queue or the history. With `files`, what it
    has downloaded so far goes too (of a job in the history: the leftovers
    of a failed one; what a completed one unpacked always stays)."""
    call(app, where, name="delete", value=download_id,
         del_files="1" if files else "0",
         **({"archive": "0"} if where == "history" else {}))


FILES_STAY = ("the Usenet client had finished it: what it downloaded stays in "
              "the house's download folder, where no room shows it and no "
              "errand reaches it. Tell the user: the operator deletes it on the server")


def remove(app, download_id):
    """Take the one job a store grabbed out of the client: out of the queue
    while it is on its way (what it has fetched goes too), out of the
    history once it is through. False when the client did not have it,
    else what it was: "queue", "failed" (its leftovers go too) or
    "completed". The
    client never deletes what a completed job downloaded, by no call it
    has: those files stay in the download folder, and whoever removes such
    a job says so (FILES_STAY). A client that
    cannot be asked is a refusal, as everywhere, and so is an id the butler
    cannot read."""
    if not _asked(download_id):
        return False
    where, slot, _queue = find(app, download_id)
    if where is None:
        return False
    delete(app, where, download_id)
    return where if where == "queue" else (
        "failed" if "fail" in word(slot.get("status")) else "completed")


def jobs(app, rows=SEEN):
    """({id: category} of every job the client holds right now, in its
    queue and among the newest `rows` of its history; whether the client is
    paused; the ids it lists that the butler cannot read, each with how
    often: a Counter that stays in the butler, to tell whether one more
    came)."""
    queue = clientmod.as_dict(call(app, "queue").get("queue"))
    slots = [(slot.get("nzo_id"), word(slot.get("cat")))
             for slot in clientmod.as_list(queue.get("slots"))]
    history = clientmod.as_dict(call(app, "history", limit=str(rows)).get("history"))
    slots += [(slot.get("nzo_id"), word(slot.get("category")))
              for slot in clientmod.as_list(history.get("slots"))]
    found = {}
    for ident, category in slots:
        if readable(ident):
            found.setdefault(ident, category)
    return (found, bool(queue.get("paused")), collections.Counter(
        repr(ident) for ident, _category in slots if not readable(ident)))


def handle(app, download_id):
    """The handle one job goes out under; the id itself never does."""
    return clientparts.handle(app, ROOM, "job", download_id)


def job_id(app, given):
    """The job behind a handle of usenet.queue, usenet.history or
    indexers.grab; Refused when it is unknown, too old or no job's."""
    payload = app.handles.get(ROOM, given)
    ident = payload.get("job") if isinstance(payload, dict) else None
    if not readable(ident):
        raise Refused("stale_handle", handles.STALE, 404)
    return ident


_LOCK = threading.Lock()


def _followed(app):
    """{job id: the tally's key of its fetch}, for the jobs a grab of the
    indexers room became and for retried ones; kept until the butler
    restarts."""
    return app.client("usenet-followed", dict)


def follow(app, download_id, key):
    """Remember under which key the tally follows this job: here, and in
    the tally's own row of that fetch (as a fingerprint of the job's id),
    which a restart of the butler keeps."""
    kept = _followed(app)
    with _LOCK:
        while len(kept) >= FOLLOWED:
            del kept[next(iter(kept))]
        kept[download_id] = key
    app.tally.tie(GRABS, key, tally.fingerprint(download_id)[:12])


def fetch_key(app, download_id):
    """The tally's name for one job's fetch: the one its grab began (named
    by the release, so a second grab of the same release is the same
    fetch), else a fingerprint of the id; never the id itself."""
    mark = tally.fingerprint(download_id)[:12]
    return _followed(app).get(download_id) or app.tally.tied(GRABS, mark) \
        or "job:" + mark


def moved(app, old, new):
    """A retry gave the job a new id: its fetch stays the same one, so
    what was tried before still counts. The fetch's key."""
    key = fetch_key(app, old)
    with _LOCK:
        _followed(app).pop(old, None)
    follow(app, new, key)
    return key
