# rooms/butler/app/rooms/downloads.py — what the stores (rooms/arr.py and
# the modules on it) need to know about a download beyond their own list:
# where it is when the list lost it, how much room the disk has, and how
# one is stopped.
#
# A store's list of downloads is rebuilt from the download clients about
# once a minute. When one look at a client fails (the client restarts, or
# is slow for a moment), that client's downloads are gone from the list
# until the next look succeeds; the title then seems to have nothing on
# its way. The store's history still says a release was grabbed, with the
# id the download client knows it by (a torrent's hash, a Usenet job's
# id). open_grabs() reads the grabs that have no outcome yet, elsewhere()
# asks the client itself for each one the list does not show
# (rooms/torrents.py and rooms/usenet.py: lookup) and gives back what the
# client says in the stores' state words, or names the grab as lost when
# no client knows it. An id never leaves the butler.
#
# A grab is "grabbed" for one minute: that long a store may take to list
# what it has just handed to a client. Within it the grab counts as on its
# way (a second grab of the same thing is refused, and nothing calls it
# lost); after it the client's own word decides. The minute is over at once
# for a download the butler ended itself: after a stop nothing is on its
# way, and the status must not say that something is.
#
# What the Usenet client itself says about a row its room calls queued or
# downloading is rooms/clientword.py; usenet_state is passed on from here.
#
# The disk: the house pauses downloads while little is free (the Usenet
# client's own limit, and the disk guard for torrents, which start again
# above the guard's second line; core/shape.py names both). free_space() asks the store for the room its library
# folder has, paused_hint() says what a pause means, and space() refuses a
# release the disk cannot hold.
#
# A download that an errand of a download client ended there (torrents.cancel,
# usenet.cancel) is not told to its store, which goes on listing it for some
# minutes, often as stuck. gone() knows such a row (rooms/clientparts.py keeps
# the note) and rooms/arr.py leaves it out of every list it reads, so the
# status says "lost" at once and names no retry that would blocklist a
# release nothing is wrong with.
#
# stop() takes downloads out of a store's list and out of the download
# client: no new search starts, and nothing is blocklisted unless asked.
# What the butler stopped itself is remembered until it restarts, so the
# status does not go looking for it. A download the store's list has lost
# cannot be stopped (or blocklisted) through the store; given the title's
# history, stop() ends it in the download client itself (end_seen), or it
# would block every new grab of that title while the client holds it.

import datetime

from core import client as clientmod
from core import shape
from core.opkit import Refused
from core.tallymark import HELD, fingerprint    # HELD: how long a state has held (the tally's)

from rooms import clientparts, torrents, usenet
from rooms.clientword import through, usenet_state

GRAB_FRESH = 60.0                       # a grab this young is "grabbed": the store lists it within a minute
GIB = 1024 ** 3
PAUSE_BELOW = shape.PAUSE_LOW_GB * GIB  # below this much free space some download pauses
LITTLE_ROOM = 30 * GIB                  # below this an `add` says the disk is getting full
OPEN_GRAB_DAYS = 7                      # an older grab without an outcome is history
LOOKUPS = 4                             # downloads asked for in the clients per status
ENDED = 8                               # downloads ended in the clients per stop
STOPPED_KEPT = 2000
CANCELLED_KEPT = 1800.0                 # a download ended in a client counts as gone this long
START_ABOVE = shape.DISK_OK_GB * GIB    # the disk guard starts its torrents again above this

NO_PEERS = "The torrent finds no peers right now."
SEEN = ("Seen in the download client itself: the room's own list lost this "
        "download for a moment and takes it up again by itself.")
JUST_GRABBED = ("Taken a moment ago: the room lists the download within a "
                "minute.")
UNSEEN = ("The %s room does not answer right now, so the butler cannot see "
          "this download. It was grabbed and nothing says it failed: wait.")
VIA = {"1": "usenet", "2": "torrent", "usenet": "usenet", "torrent": "torrent"}
FROM_TORRENT = {"queued": "queued", "stopped": "paused", "seeding": "importing",
                "done": "importing", "error": "stuck", "missing files": "stuck",
                "getting info": "getting_info"}


def seconds_since(app, text):
    """How long ago the moment `text` (a date and time as the rooms write it) was, in
    seconds; negative for one to come, None for no moment."""
    try:
        stamp = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return app.clock() - stamp.timestamp()


def free_space(store, app, path="/rootfolder"):
    """How many bytes the disk of the store's library has free; None when
    the store does not say."""
    try:
        rows = clientmod.as_list(store.get(app, path))
    except Refused:
        return None
    for row in rows:
        free = shape.whole(row.get("freeSpace"))
        if isinstance(row.get("path"), str) and free is not None and free >= 0:
            return free
    return None


JOB_BY_HAND = ("This download itself is paused in the Usenet client, and not "
               "for room on the disk (%s; the client pauses downloads only "
               "below " + str(shape.USENET_LOW_GB) + " GB free): it was "
               "paused by hand, with usenet.pause or in the client's own "
               "page. Nothing starts it by itself: "
               "`butler usenet.resume '{\"job\": \"%s\"}'` does.")
TORRENT_STOPPED = ("This torrent is stopped in the torrent client. The "
                   "house's disk guard stops downloading torrents below %d GB "
                   "free and starts those again above %d GB, at its next look "
                   "(every few minutes); %%s. A torrent that was stopped by "
                   "hand (torrents.stop, or in the client's own page) stays "
                   "stopped until `butler torrents.start '{\"torrent\": "
                   "\"%%s\"}'`." % (shape.DISK_LOW_GB, shape.DISK_OK_GB))


def _by_hand(app, rows, free):
    """(the sentence, sure) for a paused download that was itself paused or
    stopped by hand; (None, False) when none of `rows` (a title's queue
    rows as the store gave them) is that or the client cannot be asked.
    The client is asked about the first paused row only; its answer names
    the errand that ends the pause, with the download's handle. `sure`:
    nothing but a hand can have stopped it (a torrent is stopped by the
    disk guard too, which starts it again above START_ABOVE free). A row the
    store still calls queued or downloading is such a row too: the
    store's list is a minute behind the client, and the title says paused
    by the client's own word then (rooms/clientword.py, and for a torrent
    rooms/arrqueue.py), so a wait in that minute does not say "fine" for a
    job that only usenet.resume starts."""
    room = "the disk has %s free" % shape.disk(free) if free is not None \
        else "the room does not say how much the disk has free"
    for row in rows:
        ident, status = row.get("downloadId"), str(row.get("status") or "").lower()
        behind = status in ("queued", "downloading")
        if not (status == "paused" or behind) or not isinstance(ident, str):
            continue
        try:
            if torrents.HASH.fullmatch(ident):
                seen = torrents.lookup(app, ident)
                if seen and seen.get("state") == "stopped":
                    sure = free is not None and free >= START_ABOVE
                    return TORRENT_STOPPED % (room + (
                        ", so the guard is not what holds this one" if sure else ""),
                        clientparts.handle(app, torrents.ROOM, "hash", ident.lower())), sure
            else:
                seen = usenet.lookup(app, ident)
                if seen and seen.get("paused_by") == "hand":
                    return JOB_BY_HAND % (room, usenet.parts.handle(app, ident)), True
        except Refused:
            pass
        break
    return None, False


def client_handle(app, ident, via=""):
    """{"job": handle} for a Usenet download, {"torrent": handle} for a
    torrent: the handle its download client's own list gives it, so that
    usenet.job, usenet.pause, torrents.stop and the like take a store's
    download without a search by its name (several jobs of one title can
    have the same name). `ident` is the id a store keeps for the download;
    {} for one the butler cannot read."""
    if not isinstance(ident, str) or not ident:
        return {}
    if torrents.HASH.fullmatch(ident):
        return {"torrent": clientparts.handle(app, torrents.ROOM, "hash", ident.lower())}
    if str(via or "").lower() == "usenet" and usenet.parts.readable(ident):
        return {"job": usenet.parts.handle(app, ident)}
    return {}


def paused_hint(store, app, rows=(), view=None):
    """What a paused download means in this house, with the disk's free
    space when the store says it. `rows` are the title's queue rows: a
    download that was itself paused by hand says so and names the errand
    that starts it (_by_hand). How long to go on waiting is the tally's
    business (core/tally.py): a pause that only a hand ends is marked in
    `view` (the status this hint goes into) as "paused_by": "hand", and
    the tally then waits for nothing."""
    free = free_space(store, app)
    if free is not None and free < PAUSE_BELOW:
        return ("Paused because the disk is nearly full: %s free, and the "
                "house pauses downloads %s. It goes on by itself when "
                "there is room again (a Usenet download being unpacked frees "
                "its packed copy within minutes; torrents start again above "
                "%d GB). When the wait's check calls it stalled, tell the "
                "user that space has to be freed: nothing else helps."
                % (shape.disk(free), shape.PAUSES, shape.DISK_OK_GB))
    try:
        by_hand, sure = usenet.hand_pause(app), True    # a pause that no waiting ends
    except Refused:
        by_hand = None
    if not by_hand:
        by_hand, sure = _by_hand(app, rows, free)
    if by_hand:
        if sure and view is not None:
            view["paused_by"] = "hand"
        return by_hand
    return ("Paused in the download client%s. The house pauses downloads "
            "%s and starts them again by itself; a pause made by hand ends "
            "only with `butler usenet.resume` or `butler torrents.start` "
            "(`butler usenet.queue` and `butler torrents.list` show the "
            "download with its handle)."
            % (" (the disk has %s free now)" % shape.disk(free)
               if free is not None else "", shape.PAUSES))


def disk_note(store, app, view):
    """Add to an answer how much room the disk has ("disk_free") and, when
    that is little, a "disk_note" that says what it means for a download.
    The answer of an `add` carries it, so the room on the disk is known
    before a download starts and not only when one pauses."""
    free = free_space(store, app)
    if free is None:
        return view
    view["disk_free"] = shape.disk(free)
    if free < LITTLE_ROOM:
        view["disk_note"] = (
            "Little room on the disk. The house pauses downloads %s, "
            "and a Usenet download needs about twice its size while it "
            "is unpacked: a large one may pause until the user frees space. "
            "Say so when you report." % shape.PAUSES)
    return view


def space(store, app, size, via):
    """A release the disk cannot hold is refused; one that will be tight
    gets a warning (returned); None otherwise or when sizes are unknown."""
    size = shape.whole(size)
    if not size or size <= 0:
        return None
    free = free_space(store, app)
    if free is None:
        return None
    low = {"usenet": shape.USENET_LOW_GB, "torrent": shape.DISK_LOW_GB}.get(
        str(via or "").lower(), shape.PAUSE_LOW_GB)
    if size + low * GIB > free:
        raise Refused("no_space", "That release is %s and the disk has %s "
                      "free. The house pauses such downloads below %d GB "
                      "free, so it could not finish. Pick a smaller release, "
                      "or tell the user that space has to be freed first."
                      % (shape.size(size), shape.disk(free), low), 409)
    if str(via or "").lower() == "usenet" and 2 * size + PAUSE_BELOW > free:
        return ("The disk has %s free and a Usenet download needs about "
                "twice its size (%s) while it is unpacked: it may pause near "
                "the end and go on by itself once its packed copy is gone."
                % (shape.disk(free), shape.size(size)))
    return None


def _via(row):
    """"usenet" or "torrent" for a history row, None when it does not say."""
    data = row.get("data") if isinstance(row.get("data"), dict) else {}
    word = VIA.get(str(data.get("protocol") or "").lower())
    if word is None:
        ident = str(row.get("downloadId") or "")
        if torrents.HASH.fullmatch(ident):
            word = "torrent"
        elif usenet.JOB.fullmatch(ident):
            word = "usenet"
    return word


def open_grabs(app, rows):
    """The grabs in a title's history that have no outcome yet, newest
    first: [{"id", "via", "age", "when", "release", "newest"}]. A download whose
    newest event is its grab is open; one that was imported, failed or
    ignored since is closed. A grab older than a week is left out."""
    seen, found = set(), []
    ordered = sorted(clientmod.as_list(rows), key=lambda r: str(r.get("date")),
                     reverse=True)
    for row in ordered:
        ident = row.get("downloadId")
        if not isinstance(ident, str) or not ident or ident.upper() in seen:
            continue
        seen.add(ident.upper())
        if str(row.get("eventType") or "").lower() != "grabbed":
            continue
        age = seconds_since(app, row.get("date"))
        if age is None or age > OPEN_GRAB_DAYS * 86400:
            continue
        found.append({"id": ident, "via": _via(row), "age": age,
                      "when": shape.moment(row.get("date")),
                      "release": shape.name(row.get("sourceTitle"), 160),
                      "newest": row is ordered[0]})
    return found


def _stopped(app):
    """The downloads the butler stopped itself: {(room, id): when}."""
    return app.client("arr-stopped", dict)


def _ours(app, room, grab):
    """True when the butler stopped the download of `grab` (open_grabs)
    after that grab: one that was stopped and then grabbed once more is on
    its way again (it stayed out of sight)."""
    at = _stopped(app).get((room, grab["id"].upper()))
    return at is not None and app.clock() - at <= grab["age"]


def _from_client(via, seen):
    """A download client's own answer in the stores' state words."""
    word = str(seen.get("state") or "").lower()
    if via == "torrent":
        view = {"state": FROM_TORRENT.get(word, "downloading"), HELD: seen.get("held"),
                "percent": seen.get("percent"), "time_left": seen.get("eta")}
        if word == "stalled":
            view["note"] = NO_PEERS
        elif view["state"] == "stuck":
            view["problems"] = ["The torrent client reports: %s." % word]
        return view
    if seen.get("where") == "history":
        if "fail" in word:
            return {"state": "stuck", "problems": [
                seen.get("why") or "The Usenet client says the download failed."]}
        return {"state": "importing"}
    state = word if word in ("paused", "queued") else "downloading"
    return {"state": state, "percent": seen.get("percent"),
            "time_left": seen.get("time_left")}


def gone(app, store, row):
    """True for a row of a store's own list whose download the butler
    itself ended in the download client (torrents.cancel, usenet.cancel)
    and that the client does not hold again. When the client has it once
    more (the room took the very same release again), or the note is half
    an hour old, the note is dropped and the row is shown as any other."""
    ident = row.get("downloadId")
    kept, key = clientparts.cancelled(app), (store.room, str(ident or "").upper())
    at = kept.get(key)
    if at is None or not isinstance(ident, str):
        return False
    client = torrents if torrents.HASH.fullmatch(ident) else usenet
    try:
        back = (app.clock() - at > CANCELLED_KEPT
                or client.lookup(app, ident) is not None)
    except Refused:
        back = False                    # it cannot be asked: what was ended stays ended
    if back:
        kept.pop(key, None)
    return not back


def _lost(lost, row, grab):
    """Name a grab as lost, while it is the newest thing its title's
    history tells. One that something came after (another grab, a failed
    download) is old news: the status speaks of what came last, not of
    "a release grabbed at ... never arrived"."""
    if grab["newest"]:
        lost.append({key: value for key, value in row.items() if value is not None})


def elsewhere(app, store, history_rows, queue_rows):
    """(downloads, lost) for the grabs of a title that have no outcome and
    are not in the store's own list (`queue_rows`, as the store gave
    them): `downloads` are rows like queue_view's for what a download
    client still holds (or cannot be asked about: state "grabbed"), `lost`
    names the grabs no client knows any more. A grab younger than a minute
    is a row of its own, "grabbed", and no client is asked about it yet
    (unless a cancel in the client ended it: that one is asked about at
    once and is lost); one the butler stopped itself is left out, however
    young."""
    listed = {str(row.get("downloadId") or "").upper() for row in queue_rows}
    ended = clientparts.cancelled(app)
    downloads, lost = [], []
    for grab in open_grabs(app, history_rows):
        ident = grab["id"].upper()
        if ident in listed or _ours(app, store.room, grab):
            continue
        client = {"torrent": torrents, "usenet": usenet}.get(grab["via"])
        if client is None and grab["age"] >= GRAB_FRESH:
            continue
        if len(downloads) + len(lost) >= LOOKUPS:
            break
        row = {"release": grab["release"], "via": grab["via"], "grabbed": grab["when"],
               "download": "d-" + fingerprint(ident)[:6]}  # as its history lines say it
        if grab["age"] < GRAB_FRESH and (store.room, ident) not in ended:
            row.update(state="grabbed", note=JUST_GRABBED)
            downloads.append({key: value for key, value in row.items()
                              if value is not None})
            continue
        if client is None:              # ended in a client the history does not name
            _lost(lost, row, grab)
            continue
        try:
            seen = client.lookup(app, grab["id"])
        except Refused as refused:
            # an id the butler cannot read is its own fault, and waiting does not mend it
            row.update(state="grabbed", seen=refused.sentence
                       if refused.error == "unread_id" else UNSEEN % client.ROOM)
        else:
            if seen is None:
                _lost(lost, row, grab)
                continue
            row.update(_from_client(grab["via"], seen))
            row.update(client_handle(app, grab["id"], grab["via"]))
            row["seen"] = SEEN
        downloads.append({key: value for key, value in row.items()
                          if value is not None})
    return downloads, lost


def lost_hint(lost, room):
    """One sentence for grabs that came to nothing without a failure."""
    return ("A release grabbed at %s is no longer in the download client and "
            "never arrived (it was removed there, or lost). `butler %s.retry` "
            "searches again." % (lost[0].get("grabbed") or "some time", room))


def end_seen(app, store, history_rows, queue_rows, block=False):
    """End the downloads of a title that only a download client still
    holds: the grabs in its history without an outcome that are not in the
    store's own list (`queue_rows`). Each is taken out of its client with
    its files; none can be blocklisted (`block`: said). The lines for "did"."""
    listed = {str(row.get("downloadId") or "").upper() for row in queue_rows}
    stopped, did, asked = _stopped(app), [], 0
    for grab in open_grabs(app, history_rows):
        ident = grab["id"].upper()
        client = {"torrent": torrents, "usenet": usenet}.get(grab["via"])
        if ident in listed or _ours(app, store.room, grab) or client is None:
            continue
        if asked >= ENDED:
            break
        asked += 1
        try:
            had = client.remove(app, grab["id"])
        except Refused:
            did.append("could not ask the %s room about a download the %s "
                       "room's list has lost" % (client.ROOM, store.room))
            continue
        if had:
            if len(stopped) >= STOPPED_KEPT:
                stopped.clear()
            stopped[(store.room, ident)] = app.clock()
            did.append("stopped in the %s room itself: %s"
                       % (client.ROOM, grab["release"] or "a download"))
            did += [usenet.parts.FILES_STAY] * (had == "completed")
            did += [NOT_BLOCKED % store.room] * bool(block)
    return did


WITH_DATA = " (out of the download client, with what it had downloaded)"
NOT_BLOCKED = ("not blocklisted: the %s room no longer listed that download, so "
               "its release is not on the room's blocklist and can be taken again")


def _name(row, history):
    """A stopped download's name for "did". A torrent without its
    description is named by its hash, which stays here, so such a one
    takes the release its grab names in `history`, else the word of its
    lines, never "stopped: (a hash)"."""
    name = clientparts.named(row.get("title"), 120)
    ident = str(row.get("downloadId") or "").upper()
    if not ident or (name and "(a hash)" not in name):
        return name or "a download"
    grab = [one for one in clientmod.as_list(history)   # its newest grab, as a status says it
            if str(one.get("downloadId") or "").upper() == ident
            and str(one.get("eventType") or "").lower() == "grabbed"]
    grab = max(grab, key=lambda one: str(one.get("date")), default={})
    return clientparts.named(grab.get("sourceTitle"), 120) or (
        "a torrent without its description (\"d-%s\" in the history)" % fingerprint(ident)[:6])


def stop(store, app, rows, history=None, block=False, known=None):
    """Take downloads (queue rows as the store gave them) out of the
    store's list and out of the download client, which deletes what it had
    downloaded of them (the answer says so, and says when that is not
    so). No new search starts; with `block` their
    releases go on the store's blocklist. With `history` (the
    title's rows), downloads only a client still holds end there too;
    `known` are those rows when they are only to name a download (_name)."""
    stopped, did = _stopped(app), []
    for row in rows:
        if type(row.get("id")) is not int:
            continue
        kept = through(app, row)
        lost = store.delete(app, "/queue/%d" % row["id"], {
            "removeFromClient": "true", "blocklist": str(bool(block)).lower(),
            "skipRedownload": "true", "changeCategory": "false"}, also=(404,)).status == 404
        blocked = bool(block) and not lost  # a row that is gone was not blocklisted
        ident = str(row.get("downloadId") or "").upper()
        if ident:
            if len(stopped) >= STOPPED_KEPT:
                stopped.clear()
            stopped[(store.room, ident)] = app.clock()
        did.append("stopped%s: %s%s" % (" and blocklisted" * blocked, _name(
            row, known if history is None else history), "" if kept else WITH_DATA))
        did += [usenet.parts.FILES_STAY] * kept + [NOT_BLOCKED % store.room] * (lost and bool(block))
    if history is not None:
        did += end_seen(app, store, history, rows, block)
    return did
