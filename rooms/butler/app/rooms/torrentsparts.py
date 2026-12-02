# rooms/butler/app/rooms/torrentsparts.py — the parts of the torrents room
# (rooms/torrents.py) under its errands: the login and its session cookie,
# one torrent as an errand shows it, the one function that does something
# to a torrent, and the two functions the stores use (lookup, remove).
# Only helpers: no errand lives here and nothing registers this module.
#
# Inside the tunnel the client asks for a login. The butler signs in once
# with the user and password from its environment and keeps the session
# cookie (QBT_SID_<port>); when the client forgets the
# session it signs in once more. Five wrong passwords make the client
# refuse every login for an hour, so a password it refused is never sent
# again (core/creds.py), and a login the client refuses because of that
# lock does not mark the password as wrong.
#
# That login is the client's only one and may do everything, its settings
# included (the interface the VPN binds it to, its password). do() is
# therefore the only way anything is changed: five verbs of the client,
# one checked hash, nothing else.
#
# held(), place(), complete(), arrived(), release(), sweep(), landed(),
# forget(), fetch_key() and ended() are for the indexers room's grabs
# (rooms/indexersgrab.py): a torrent of the category inbox is no store's,
# it is saved into the library's inbox, and that one folder is the only one
# of the client's that is ever passed on, as the Files room names it.
# release() takes such a torrent out of the client once it lies there and
# leaves its files: they are the user's from then on. Nothing else here
# takes a torrent out without its files, and release() does it for none
# that has not arrived (arrived()). working() is the other side of that:
# a cancel deletes files only in the client's own download folder.

import datetime
import re
import threading
import urllib.parse

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import clientparts

START_ABOVE_GB = shape.DISK_OK_GB        # the disk guard starts its torrents again above this
STOPPED_BY_HAND = (
    "This torrent is stopped in the torrent client, and the disk has %s "
    "free: the house's disk guard holds torrents only below "
    + str(shape.DISK_LOW_GB) + " GB, so a "
    "hand stopped this one (torrents.stop, or the client's own page). It "
    "stays stopped until `butler torrents.start '{\"torrent\": \"%s\"}'`.")

ROOM = 'torrents'
API = "/api/v2"
UNKNOWN_ETA = 8640000
MOST = 2 ** 63                          # no count of the client's is as large as this
VERBS = ("stop", "start", "delete", "recheck", "reannounce")
HASH = re.compile(r"[0-9a-fA-F]{40}")
COOKIE_NAME = re.compile(r"[A-Za-z0-9_]{1,40}")
COOKIE_VALUE = re.compile(r"[A-Za-z0-9+/=_.-]{1,200}")
STATES = {
    "downloading": "downloading", "forceddl": "downloading",
    "stalleddl": "stalled", "metadl": "getting info",
    "forcedmetadl": "getting info", "queueddl": "queued", "queuedup": "queued",
    "stoppeddl": "stopped",
    "checkingdl": "checking", "checkingup": "checking",
    "checkingresumedata": "checking", "allocating": "checking",
    "uploading": "seeding", "stalledup": "seeding", "forcedup": "seeding",
    "stoppedup": "done",
    "error": "error", "missingfiles": "missing files", "moving": "moving",
}
INBOX = "inbox"                         # rooms/torrents/wire.sh: the category for what no store fetches
SAVED = "/library/inbox/"               # ... and where it saves: the library's inbox
DOWNLOADS = "/library/downloads/"       # the client's own folder: nothing in it is a library's
ALL_THERE = ("seeding", "done", "queued")   # what a torrent says once every file is there
GRABS = "indexers"                      # the room whose grabs the tally follows (indexers.wait)
LANDED = 500                            # torrents the butler took out, remembered with their place
LONGEST_RUN = 5 * 365 * 86400.0         # no client program runs for longer: an older start is no fact
LOCKED = ("The torrent client has locked its logins for about an hour after "
          "wrong passwords; it takes logins again by itself after that (or "
          "after a restart of the room).")


class SessionLogin(clientmod.Login):
    """qBittorrent's login: a form with user and password, answered with
    the session cookie QBT_SID_<port>."""

    secrets = ("TORRENTS_USER", "TORRENTS_PASSWORD")

    def sign_in(self, client, user, password):
        body = urllib.parse.urlencode({"username": user,
                                       "password": password}).encode("utf-8")
        answer = client.raw("POST", API + "/auth/login", headers={
            "Content-Type": "application/x-www-form-urlencoded"},
            body=body, timeout=20.0)
        if answer.status == 403:
            raise Refused("locked", LOCKED, 503)
        if answer.status == 401 or answer.body.strip() == b"Fails.":
            raise clientmod.WrongLogin()
        if answer.status not in (200, 204):
            raise Refused("room_refused", "The torrents room answered HTTP %d "
                          "to the butler's login." % answer.status, 502)
        for name, value in answer.cookies().items():
            if value and name.startswith("QBT_SID") \
                    and COOKIE_NAME.fullmatch(name) and COOKIE_VALUE.fullmatch(value):
                return "%s=%s" % (name, value)
        raise clientmod.refusal("bad_answer", ROOM)

    def put(self, headers, token):
        headers["Cookie"] = token


def client(app):
    return app.client(ROOM, lambda: clientparts.Client(
        app, ROOM, SessionLogin(), denied=(403,)))


def count(value):
    """A count the client gives (bytes, seconds, peers) as an int; None
    when it is no number, or one too large to be a count: such a number
    cannot be reckoned with, and one odd row must not break a whole
    answer."""
    number = shape.whole(value)
    return number if number is not None and -MOST < number < MOST else None


def rate(value):
    """Bytes per second as text ("1.2 MB/s"), None when no number."""
    text = shape.size(count(value))
    return text + "/s" if text else None


def eta(seconds):
    """Seconds as a short text ("12 min", "3 h", "2 d"); None when unknown."""
    number = count(seconds)
    if number is None or number < 0 or number >= UNKNOWN_ETA:
        return None
    if number < 3600:
        return "%d min" % max(1, int(round(number / 60.0)))
    if number < 2 * 86400:
        return "%d h" % int(round(number / 3600.0))
    return "%d d" % int(round(number / 86400.0))


def minute(epoch):
    """Unix seconds as a time cut to the minute, in UTC; None for none."""
    number = count(epoch)
    if not number or number <= 0:
        return None
    try:
        stamp = datetime.datetime.fromtimestamp(number, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return stamp.strftime("%Y-%m-%dT%H:%MZ")


def _state(raw):
    word = str(raw or "").lower()
    return STATES.get(word, shape.clean(word, 30) or None)


def _percent(progress):
    """The client's progress (0 to 1) as a percent; None when it is no
    number, not a finite one, or outside 0 to 1. The range is looked at
    before anything is reckoned: a number too large for that is one of
    these. 100 is said only of a torrent that has all of it: one that
    lacks its last pieces would round to 100 and read as complete, so it
    says 99 at most."""
    if isinstance(progress, bool) or not isinstance(progress, (int, float)):
        return None
    if not 0 <= progress <= 1:          # false for what is not a number too (NaN)
        return None
    return 100 if progress == 1 else min(99, int(round(float(progress) * 100)))


DOWNLOADING = ("downloading", "stalled", "getting info", "queued", "stopped")


def on_its_way(row, item):
    """True for a torrent that is plainly still downloading. One that is
    complete, or whose files the client is checking, moving or missing, is
    not, and neither is one that lacks less than half a percent: what it
    holds may be all there is, so torrents.cancel leaves it to the two
    calls of torrents.delete. (This rule rounds the client's fraction to
    a whole percent; the percent an errand shows does not round up.)"""
    progress = item.get("progress")
    return (_percent(progress) is not None
            and int(round(float(progress) * 100)) < 100
            and row.get("state") in DOWNLOADING)


def row_of(item):
    state = _state(item.get("state"))
    percent = _percent(item.get("progress"))
    size = count(item.get("size"))
    # a torrent that has no data yet is named by its hash: named() hides it
    view = {"name": clientparts.named(item.get("name")), "state": state,
            "percent": percent, "size": shape.size(size),
            "category": shape.clean(item.get("category"), 40),
            "seeds": count(item.get("num_seeds")),
            "added": minute(item.get("added_on"))}
    # Without its description (getting info, or queued or stopped before it
    # had one) the client says 0 for a torrent's size and for what it lacks,
    # which would read as nothing left to fetch. Such a row says neither.
    if percent != 100 and size is not None and size <= 0:
        del view["size"]
    elif percent != 100:
        view["left"] = shape.size(count(item.get("amount_left")))
        if state == "downloading":      # one that receives nothing has no time left to tell
            view["eta"] = eta(item.get("eta"))
    # "speed" is what comes in. A torrent that has just ended still shows
    # the last of it while nothing moves any more, so a finished one shows
    # no speed
    speed = count(item.get("dlspeed"))
    if speed and not finished(view):
        view["speed"] = rate(speed)
    return {key: value for key, value in view.items() if value is not None}


def finished(row):
    """True for the row of a torrent that has all of its data."""
    return row.get("percent") == 100 or row.get("state") in ("seeding", "done")


def asking(item, now):
    """For a torrent the client has no description of ("getting info"):
    for how many seconds it has asked for one. That is the time the client
    has been at work on it ("time_active": it did not ask while the torrent
    waited its turn or was stopped, and the client calls it queued or
    stopped then), and never more than its age. None for every other
    torrent, and for a client that does not say that time. The tally's
    patience with "getting_info" counts from there, not from the first
    look at it (core/tallymark.py: held)."""
    if _state(item.get("state")) != "getting info":
        return None
    active, added = count(item.get("time_active")), count(item.get("added_on"))
    if active is None or active < 0 or not added or added <= 0:
        return None
    return max(0, min(active, int(now) - added))


def second_name(row):
    """True for the row of a finished torrent of a store's category: what
    it holds is in the library under a second name (torrentswords.py:
    SECOND_NAME)."""
    return (row.get("percent") == 100
            and clientparts.store_of(row.get("category")) is not None)


def one(app, download_id):
    """The client's own entry of one torrent, by its hash; None when the
    client does not hold it."""
    items = clientmod.as_list(client(app).get(API + "/torrents/info", {
        "hashes": download_id.lower()}))
    for item in items:
        if str(item.get("hash") or "").lower() in ("", download_id.lower()):
            return item
    return None


def server(app):
    """What the client says about itself as a whole (not about a torrent),
    or {} when it does not answer. Its callers read one number each: the
    free space, and what was thrown away since the client started."""
    try:
        state = clientmod.as_dict(client(app).get(API + "/sync/maindata",
                                                  {"rid": 0}))
    except Refused:
        return {}
    return clientmod.as_dict(state.get("server_state"))


def free(app):
    """How many bytes the client's disk has free, or None when it does not
    say."""
    room = count(server(app).get("free_space_on_disk"))
    return room if room is not None and room >= 0 else None


def hand_stop(app, word, handle):
    """What a wait is told about a torrent the client calls stopped while
    the disk has room: {"paused_by": "hand", "hint"}, the hint with the
    errand that starts it; {} for every other torrent, and when the client
    does not say how much room the disk has. The disk guard stops torrents
    only below its low line and starts its own again above its high line
    (core/shape.py: DISK_LOW_GB, DISK_OK_GB), so with that much room a
    hand stopped this one, and no waiting ends that: the
    tally then says stalled at once and counts no trouble (core/tally.py)."""
    room = free(app) if word == "stopped" else None
    if room is None or room < START_ABOVE_GB * 1024 ** 3:
        return {}
    return {"paused_by": "hand", "hint": STOPPED_BY_HAND % (shape.disk(room), handle)}


def started(app):
    """When the client program was started, in Unix seconds, or None when
    the client does not say or says a time that cannot be right: one that
    is still to come by the butler's clock, or one longer ago than any
    client runs. Only that one number is read."""
    try:
        info = clientmod.as_dict(client(app).get(API + "/app/processInfo"))
    except Refused:
        return None
    at = count(info.get("launch_time"))
    return at if at is not None and 0 <= app.clock() - at <= LONGEST_RUN else None


def held(app, category=INBOX):
    """{hash, lower case: the client's own entry} of every torrent of one
    category. A grab of the indexers room asks before and after, to tell
    which torrent it became."""
    items = clientmod.as_list(client(app).get(API + "/torrents/info", {
        "category": category}))
    return {item["hash"].lower(): item for item in items
            if isinstance(item.get("hash"), str) and HASH.fullmatch(item["hash"])}


def place(item):
    """Where a complete torrent of the inbox category lies, as the Files
    room names the place ("inbox/A Release"); None for any other torrent
    and for a path that is no plain one there."""
    return clientparts.place(item.get("content_path"), (SAVED,))


def working(item):
    """True when what the client has of a torrent lies in its own download
    folder, where nothing is a library's: only such files may go with a
    torrent that is cancelled. A torrent of the inbox that found files of
    an earlier copy at its place goes on in the inbox itself, and those
    files may be the only ones."""
    path = item.get("content_path")
    return (isinstance(path, str) and path.startswith(DOWNLOADS)
            and ".." not in path.split("/"))


def complete(item):
    """True when the client has every file of a torrent and is through
    with checking and moving it. The client's own count is asked, not a
    rounded percent: 99.6 percent is not all of it."""
    progress = item.get("progress")
    return (type(progress) in (int, float) and progress == 1
            and _state(item.get("state")) in ALL_THERE
            and count(item.get("amount_left")) == 0)


def arrived(item):
    """Where a torrent of the category inbox lies once it has arrived, as
    the Files room names the place; None for every other torrent. Arrived
    means all of: the torrent is complete (complete()), it is of the
    category inbox, and its place is a plain path inside the inbox."""
    if item.get("category") != INBOX or not complete(item):
        return None
    return place(item)


_LOCK = threading.Lock()


def _landed(app):
    """{hash: {"name", "size", "path", "kind"}} of the torrents the butler
    took out of the client after they had arrived; kept until the butler
    restarts."""
    return app.client("torrents-landed", dict)


def landed(app, download_id):
    """What the butler remembers of a torrent it took out of the client
    after it had arrived; None for every other."""
    return _landed(app).get(download_id.lower())


def forget(app, download_id):
    """The client holds this torrent again, or it was ended there: what
    the butler remembered of an earlier arrival of it no longer holds."""
    with _LOCK:
        _landed(app).pop(download_id.lower(), None)


def release(app, download_id, item):
    """Take one torrent that has arrived out of the client and leave its
    files where they lie: they are the user's from then on, and nothing
    seeds from the inbox. True when it is out; False when the client
    refused and still holds it. Never for a torrent that has not arrived
    (arrived()); a store's torrent is ended by remove(), with its files."""
    path = arrived(item)
    if path is None:
        raise ValueError("not a torrent that lies complete in the inbox")
    try:
        do(app, "delete", download_id, deleteFiles="false")
    except Refused:
        try:                            # refused, and done all the same? (an answer that came too late)
            if one(app, download_id) is not None:
                return False
        except Refused:
            return False
    row = row_of(item)
    past = app.tally.peek(GRABS, fetch_key(download_id))
    kept = _landed(app)
    with _LOCK:
        while len(kept) >= LANDED:
            del kept[next(iter(kept))]
        kept[download_id.lower()] = {
            "name": row.get("name"), "size": row.get("size"), "path": path,
            "kind": past.kind if past is not None else ""}
    return True


def sweep(app, items):
    """Take every torrent among `items` (the client's own entries) that
    has arrived out of the client, as indexers.wait does for the one it
    follows: one that landed while nobody waited for it would go on
    seeding from the inbox. {hash: what landed() says} of those taken out
    now. The fetch the tally followed for one is over, so it leaves
    `butler pending`."""
    out = {}
    for item in items:
        ident = item.get("hash")
        if (not isinstance(ident, str) or not HASH.fullmatch(ident)
                or arrived(item) is None):
            continue
        if release(app, ident, item):   # its row stays: a search says it arrived
            app.tally.close(GRABS, fetch_key(ident), keep=True, arrived=True)
            out[ident.lower()] = landed(app, ident)
    return out


def fetch_key(download_id):
    """The tally's name for one torrent's fetch: a fingerprint of its
    hash, never the hash itself. A torrent keeps its hash, so a second
    grab of it is the same fetch, also after the butler has restarted."""
    return "torrent:" + tally.fingerprint(download_id.lower())[:12]


def ended(app, download_id):
    """A torrent was cancelled or deleted in the client: a grab of the
    indexers room that became it ends here, and what the butler remembered
    of an earlier arrival of it no longer holds. The fetch's row stays in
    the tally: a search that lists this torrent again, from whichever
    indexer, says that it was grabbed before (rooms/indexersgrab.py)."""
    app.tally.close(GRABS, fetch_key(download_id), keep=True)
    forget(app, download_id)


def lookup(app, download_id):
    """The one torrent a store grabbed, by the id the store keeps for it
    (the torrent's hash): {"state", "percent", "size", "left", "eta",
    "speed", "seeds"} as torrents.list shows a row, and "held" for one
    without its description (asking); None when the client does not hold
    it. The hash is not passed on. A client that cannot be asked is a
    refusal, as everywhere."""
    if not isinstance(download_id, str) or not HASH.fullmatch(download_id):
        return None
    item = one(app, download_id)
    if item is None:
        return None
    row = dict(row_of(item), held=asking(item, app.clock()))
    return {key: row[key] for key in ("state", "percent", "size", "left", "eta",
                                      "speed", "seeds", "held") if row.get(key) is not None}


def do(app, verb, download_id, **more):
    """One of the five things done to one torrent. The path is one of the
    client's own five and the hash a checked one; nothing else is sent."""
    if verb not in VERBS or not isinstance(download_id, str) \
            or not HASH.fullmatch(download_id):
        raise ValueError("not something the butler asks of the torrents room")
    form = {"hashes": download_id.lower()}
    form.update(more)
    client(app).request("POST", API + "/torrents/" + verb, form=form)


def remove(app, download_id):
    """Take the one torrent a store grabbed out of the client, with its
    files. True when the client held it. A client that cannot be asked is a
    refusal, as everywhere."""
    if lookup(app, download_id) is None:
        return False
    do(app, "delete", download_id, deleteFiles="true")
    return True
