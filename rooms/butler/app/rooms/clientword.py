# rooms/butler/app/rooms/clientword.py — the Usenet client's own word for a
# download that its room (a store of rooms/arr.py, or the books room) calls
# queued or downloading, and whether the client is through with a job the
# room still calls on its way (through). No errand lives here and nothing
# registers this module; rooms/downloads.py passes usenet_state on.
#
# A room's list of downloads is a copy, rebuilt from the download clients
# about once a minute, and it has fewer words than the client. A store has
# no word for a Usenet download the client holds back before starting it
# (the client's own word: propagating): its list says queued at 0 percent,
# for minutes. It says queued for a minute more once the download has
# started, and still when the client is through with it or has ended it as
# failed. The books room calls a job downloading from the moment it handed
# it over, also while the whole client is paused. So for such a row the
# client itself is asked (rooms/usenetparts.py: lookup), and the row says
# what the client says: held back and why, paused, waiting its turn,
# downloading with the client's own percent, or through with it.
#
# A row that carries the client's percent is marked ("seen"). That makes it
# another row to core/tallymark.py than the room's own, so the two percents
# are never held against each other: else a download that finished reads
# as one that fell back to nothing when the next look shows the room's old
# "queued, 0 percent" again.

from core.opkit import Refused

from rooms import usenet

HELD_BACK = ("The Usenet client holds this download back before it starts "
             "(its own word: propagating; `butler usenet.queue` says so too). "
             "It lets a post get %d minutes old first, and when the release "
             "names no date it counts from the moment the download was "
             "handed to it, so an old post can wait as well. Nothing is "
             "wrong and nothing needs doing: it starts by itself, and the "
             "percent moves then." % usenet.parts.HELD_MINUTES)


AHEAD = ("This is the Usenet client's own word: the room's list of downloads "
         "is about a minute behind it.")
ENDED_THERE = ("The Usenet client has ended this download and says it failed"
               "%s. The room's list is about a minute behind: it notices by "
               "itself, and then takes another release or says what is "
               "wrong.")


def usenet_state(app, row, wide=False):
    """What the Usenet client itself says about a row that its room calls
    queued or downloading, as fields for that row's view (None: take the
    field out). {"note"}: held back before it starts. "paused": the client
    or the job is paused. "queued" (`wide` only, for the books room, which
    calls a job downloading from the moment it handed it over): it waits
    its turn or is held back. "downloading" with the client's percent and
    "seen". "importing" with "seen": the client is through with it.
    {"percent": None, "note"}: the client ended it as failed. {}: no
    Usenet download, or the client does not know it or cannot be asked.
    "seen" (AHEAD) says whose word it is and makes the row another one to
    core/tallymark.py than the room's own, so the client's percent is never
    held against the room's old "queued, 0 percent" (a finished download
    read as fallen back to nothing)."""
    if str(row.get("protocol") or "").lower() != "usenet":
        return {}
    try:
        seen = usenet.lookup(app, row.get("downloadId"))
    except Refused:
        return {}
    if not seen:
        return {}
    word = str(seen.get("state") or "")
    if seen.get("where") == "history":
        if "fail" in word:
            why = seen.get("why")
            return {"percent": None, "_left": None,
                    "note": ENDED_THERE % (" (%s)" % why.rstrip(".") if why else "")}
        return {"state": "importing", "seen": AHEAD}
    if seen.get("where") != "queue":
        return {}
    still = {"percent": None, "_left": None, "time_left": None}
    if word == "paused":
        return dict(still, state="paused")
    if word in ("propagating", "queued"):
        own = dict(still, state="queued") if wide else {}
        return dict(own, note=HELD_BACK) if word == "propagating" else own
    if word != "downloading":
        return {}
    return {"state": "downloading", "percent": seen.get("percent"),
            "time_left": seen.get("time_left"), "seen": AHEAD}


def through(app, row):
    """True for a Usenet job its client has finished while the store's
    list, a minute behind, still calls it on its way: the store, which
    deletes a finished job's files itself, then takes only the job out,
    and the client deletes nothing a finished job downloaded
    (rooms/usenetparts.py: FILES_STAY). Asked before the row goes."""
    if (str(row.get("protocol") or "").lower() != "usenet"
            or str(row.get("status") or "").lower() == "completed"):
        return False
    try:
        seen = usenet.lookup(app, row.get("downloadId")) or {}
    except Refused:
        return False
    return (seen.get("where"), seen.get("state")) == ("history", "completed")
