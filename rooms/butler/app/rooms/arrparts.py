# rooms/butler/app/rooms/arrparts.py — what the three stores share beside
# rooms/arr.py (which passes these on): the stores' own sentences for a
# check of the tally, what a row of a store's history says about its
# download, the refusals of a grab the room cannot carry out, and which
# rows of a live search are no release of the title at all.
#
# A store names every download with an id of the download client. The
# butler shows a short word made from it ("download": the same word on the
# grab, the failure and the import of one download, another word for
# another post, also one with the same name) and, for a release whose grab
# is known, the day it was posted. Two posts with one name can then be told
# apart, and the tally (core/tally.py) counts a failed download once.

import posixpath
import re

from core import client as clientmod
from core import shape, tally, ways
from core.opkit import Refused

from rooms import clientparts, torrents

DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
IMPORTED = ("downloadfolderimported", "moviefolderimported",
            "seriesfolderimported", "trackfileimported", "downloadimported")
ON_PURPOSE = "manually marked as failed"    # the room's words for a drop
HELD = ("The torrent client holds this very torrent already (it is %s "
        "there), so the room cannot hand it over a second time. `butler "
        "torrents.list` with \"show\": \"all\" shows it: `butler "
        "torrents.cancel` with its handle ends the client's copy (what a "
        "store imported of it stays in the library), and this release can "
        "be taken after that. Or take another row of `butler %s.releases`.")
NOT_TAKEN = ("The %s room could not hand that release to a download client "
             "(it answered HTTP %d%s), so nothing is on its way. `butler "
             "%s.health` says whether the room reaches its download clients "
             "and indexers; `butler torrents.list` with \"show\": \"all\" "
             "and `butler usenet.queue` show what the clients hold. Another "
             "row of `butler %s.releases` is the next thing to try.")
SAME_DOWNLOAD = ("That release is the very torrent the files that are there "
                 "came from. A room knows a download by the torrent's own id "
                 "and has imported this one already: grabbed again, the "
                 "client would fetch it and the room would neither list nor "
                 "import it. Take another row of `butler %s.releases` (with "
                 "\"replace\": true).")


# A room's own words (lower case) for a row of a live search that it would
# not take because of what the row is, not for a preference. Two kinds, and
# they are told apart (a row that carries the title's name and year may
# still be one the room could not read):
#   ELSEWHERE  the room read the name and matched it to another title or to
#              none. An indexer that cannot match a search answers with
#              whatever is popular there.
#   UNREAD     the room could not read the name at all, or not far enough
#              to say which episodes or albums it brings. Such a row may
#              well be a release of the title.
# Neither can be taken. The room knows no title for such a row and answers
# a grab of it with "not found", which reads like a forgotten search; and a
# name it matched to another title of the library it would fetch for that
# one. takeable() refuses both before anything is sent.
ELSEWHERE = ("unknown artist", "unknown album", "unknown series",
             "unknown movie", "wrong artist", "wrong album", "wrong series",
             "wrong movie", "matches an alias for series")
UNREAD = ("unable to parse", "unable to identify")
CUT = ("Only the first %d of the %d rows are listed: the room's own choice "
       "first, then the rows it refuses for a reason of its own (a quality, "
       "a size, a blocklisted post), then the rows whose names it could not "
       "read, last the rows of other titles.")
LAST = ("The rows whose names the room could not read and the rows of other "
        "titles stand last.")
UNREADS = (" %d of the %d rows %s a name the room could not read "
           "(\"unreadable\"; \"why_not\" says so). Such a row may be a "
           "release of this title all the same, but the room cannot take "
           "what it cannot read: a grab of it is refused.")
STRAYS = (" %d of the %d rows %s of another title (\"other_titles\"): the "
          "room read the name and matched it to another title or to none. "
          "An indexer that cannot match a search answers with whatever is "
          "popular there. Such a row is no release of this title, however "
          "many seeders it has, and a grab of it is refused.")
ALL_STRAY = (" None of the rows the indexers gave is a release of this "
             "title: nothing here is worth a grab.")
NONE_LEFT = (" That is every row: nothing here can be grabbed. When a title "
             "is offered only under names the room cannot read, tell the "
             "user so.")
UNREADABLE = ("The %s room could not read that release's name (its "
              "\"why_not\" says so), so it cannot take it: it does not "
              "know what the release brings. Take another row of `butler "
              "%s.releases`; when the title is offered only under names the "
              "room cannot read, tell the user so.")
NOT_THIS = ("That row is no release of this title: the %s room read its name "
            "and matched it to another title or to none (its \"why_not\" "
            "says so). Take another row of `butler %s.releases`.")


def _says(row, words):
    """True when one of the reasons a room gives for refusing a row holds
    one of `words`."""
    lines = row.get("rejections") if row.get("rejected") else None
    return any(word in str(line.get("reason") if isinstance(line, dict)
                           else line).lower()
               for line in (lines if isinstance(lines, list) else ())
               for word in words)


def other_title(row):
    """True for a row of a live search that the room matched to another
    title or to none (ELSEWHERE): it is refused, and the reason is not a
    preference but that it is something else."""
    return _says(row, ELSEWHERE)


def unread(row):
    """True for a row of a live search whose name the room could not read
    (UNREAD) and that it therefore matched to nothing."""
    return _says(row, UNREAD) and not other_title(row)


def apart(row):
    """Where a row of a live search stands: 0 among the rows the room
    judged for what they offer, 1 for a name it could not read, 2 for
    another title. A list is sorted by it, and a row's handle keeps it."""
    return 2 if other_title(row) else 1 if unread(row) else 0


def takeable(store, payload):
    """Refused for the release behind a handle (`payload`) when the room
    could not read its name or matched it to another title (apart()).
    Asked before a grab or a replacement sends anything."""
    kind = payload.get("apart")
    if kind == 2:
        raise Refused("other_title", NOT_THIS % (store.room, store.room), 409)
    if kind == 1:
        raise Refused("unreadable", UNREADABLE % (store.room, store.room), 409)


def cut_note(out, rows, shown):
    """Say in a release answer (`out`, which lists the first `shown` of
    `rows`) what its list leaves out and what stands last in it: how many
    rows are listed, how many have a name the room could not read
    ("unreadable") and how many are of other titles ("other_titles"). An
    answer that lists every row and holds no row of either kind is left as
    it is."""
    strays = sum(1 for row in rows if other_title(row))
    unreads = sum(1 for row in rows if unread(row))
    if strays:
        out["other_titles"] = strays
    if unreads:
        out["unreadable"] = unreads
    if len(rows) > shown:
        out["shown"] = shown
        note = CUT % (shown, len(rows))
    elif strays or unreads:
        note = LAST
    else:
        return out
    if strays == len(rows):
        note += ALL_STRAY
    else:
        if unreads:
            note += UNREADS % (unreads, len(rows), "has" if unreads == 1 else "have")
        if strays:
            note += STRAYS % (strays, len(rows), "is" if strays == 1 else "are")
        if strays + unreads == len(rows):
            note += NONE_LEFT
    out["note"] = " ".join(part for part in (out.get("note"), note) if part)
    return out


def _ident(row):
    ident = row.get("downloadId")
    return ident.upper() if isinstance(ident, str) and ident.strip() else None


def _kind(row):
    return str(row.get("eventType") or "").lower()


def _data(row):
    return row.get("data") if isinstance(row.get("data"), dict) else {}


def released(row):
    """What a history row is about, as an errand names it: the release's
    name. For a deleted file the room writes the file's whole path there;
    only the file's own name is passed on, never a folder of the server."""
    title = row.get("sourceTitle")
    if isinstance(title, str) and ("/" in title or "\\" in title):
        title = posixpath.basename(title.replace("\\", "/").rstrip("/"))
    return shape.name(title, 160)


def dropped(row):
    """True for a "failed" event the room wrote because a download was
    taken out on purpose (a retry with "force", or in the room's own
    page). No download failed then: it is shown as "dropped" and does not
    count against a fetch's failed downloads (core/tally.py)."""
    return (_kind(row) == "downloadfailed"
            and ON_PURPOSE in str(_data(row).get("message") or "").lower())


def imported(history_rows):
    """The ids (upper case) of the downloads a title's history says were
    put into the library. A store keeps such a download in its list for a
    moment after the import: it is not "another download" of the title."""
    return {_ident(row) for row in clientmod.as_list(history_rows)
            if _kind(row) in IMPORTED} - {None}


def unfinished(queue_rows, history_rows):
    """(the queue rows of a title that are not downloads its history says
    were imported, a truth value for each row of `queue_rows` in its
    order): what is still on its way beside files that are there."""
    done = imported(history_rows)
    kept = [str(row.get("downloadId") or "").upper() not in done
            for row in queue_rows]
    return [row for row, keep in zip(queue_rows, kept) if keep], kept


def holds(app, payload):
    """The state the torrent client has the torrent of a release in (the
    payload behind its handle), None when the client does not hold it, the
    release is no torrent, its hash is not known or the client cannot be
    asked."""
    ident = payload.get("hash")
    if payload.get("via") != "torrent" or not isinstance(ident, str):
        return None
    try:
        seen = torrents.lookup(app, ident)
    except Refused:
        return None
    return (seen.get("state") or "listed") if seen else None


def not_taken(store, app, payload, answer):
    """The refusal of a grab the room answered with a server error: it
    could not hand the release to a download client. The cause is named
    when the butler can see it (the torrent client holds that torrent
    already), else the room's own words, without any address."""
    held = holds(app, payload)
    if held:
        return Refused("held", HELD % (held, store.room), 409)
    said = clientparts.plain(clientmod.detail(answer), 160)
    return Refused("not_grabbed", NOT_TAKEN % (
        store.room, answer.status, ": " + said if said else " and gave no reason",
        store.room, store.room), 502)


def same_download(store, payload, history_rows):
    """Refused when the release behind a handle is the very torrent a
    title's files came from (`history_rows`: the title's history as the
    room gave it): a grab of that hash, or of that post, whose download
    the room has imported."""
    if payload.get("via") != "torrent":
        return
    rows = clientmod.as_list(history_rows)
    done = imported(rows)
    ident = payload.get("hash")
    ident = ident.upper() if isinstance(ident, str) and ident else None
    for row in rows:
        if _kind(row) != "grabbed" or _ident(row) not in done:
            continue
        data = _data(row)
        if (ident and ident in (_ident(row), str(data.get("torrentInfoHash")
                                                 or "").upper())) or (
                payload.get("guid") and data.get("guid") == payload["guid"]):
            raise Refused("same_download", SAME_DOWNLOAD % store.room, 409)


def posted_days(rows):
    """{a download's id: the day its release was posted}, read from the
    grabs among `rows` (a store writes that day down only with the grab)."""
    found = {}
    for row in rows:
        day = DAY.match(str(_data(row).get("publishedDate") or ""))
        if _ident(row) and day:
            found.setdefault(_ident(row), day.group(0))
    return found


def download_words(row, posted):
    """What a history row says of its download: {"download": its short
    word, "posted": the day} or less."""
    ident = _ident(row)
    if not ident:
        return {}
    out = {"download": "d-" + tally.fingerprint(ident)[:6]}
    if posted.get(ident):
        out["posted"] = posted[ident]
    if str(row.get("title") or "").strip().upper() == ident:
        out["release"] = None           # a torrent without its description is named by its
    return out                          # hash, which is its id: that stays here


# The stores go on by themselves after the butler has stopped: whatever
# ends a fetch here says so (the sentence is the tally's, core/tallytext.py).
ON_ITS_OWN, STORES = tally.ON_ITS_OWN, tally.STORES
SAYS = {    # the stores' own sentences for a check (core/tally.py), per verdict:state
    "exhausted": tally.SAYS["exhausted"] + " " + ON_ITS_OWN,
    "done": "It is in the library. Run the command in \"hint\" so the room "
            "that plays it shows it; only then tell the user it is there.",
    "trouble:stuck": "A download of it is stuck: its row under \"downloads\" "
                     "says why in \"problems\". Take the step \"hint\" names "
                     "(an import by hand when only the room's import failed, "
                     "else a retry), then run `%(again)s`.",
    "stalled:searching": "The room's search has not ended. `butler "
                         "indexers.status` shows whether the indexers answer; "
                         "`butler %(room)s.releases` asks them directly and "
                         "`%(room)s.grab` takes a row with \"ok\": true.",
    "stalled:grabbed": "A release was taken, but no download of it has shown "
                       "in the room's list or in a download client. `butler "
                       "%(room)s.retry` searches again.",
    "stalled:getting_info": "The torrent client has not been given this "
                            "torrent's description by anyone: nobody it can "
                            "reach has it, whatever number of seeders the "
                            "indexer listed (\"seeds\" in its row is how "
                            "many the client is connected to now). `butler "
                            "%(room)s.retry` with "
                            "\"force\": true drops it, blocklists that "
                            "release and searches again; `butler "
                            "%(room)s.releases` shows what else is offered "
                            "(a Usenet row needs nobody to have it).",
    "stalled:queued": "It waits in the download client without starting. "
                      "`butler usenet.queue` and `butler torrents.list` show "
                      "what the client is busy with: while it works on other "
                      "downloads, wait with `%(again)s`; when it stands "
                      "still, `butler %(room)s.health` says what the room "
                      "knows.",
    "stalled:downloading": "The download does not move. `butler "
                           "%(room)s.retry` with \"force\": true drops it, "
                           "blocklists that release and searches again.",
    "stalled:importing": "It is downloaded, but the room has not put it into "
                         "the library. `butler %(room)s.import` lists the "
                         "downloaded files and imports the right one by "
                         "hand; when that shows nothing usable, `butler "
                         "%(room)s.retry` with \"force\": true drops it and "
                         "searches again.",
    "stalled:paused": "It stays paused. When the disk is the reason "
                      "(\"hint\" says how full it is), tell the user that "
                      "space has to be freed and ask which titles may go; "
                      "`butler usenet.queue` shows a pause made by hand "
                      "(`usenet.resume`, `torrents.start` end one).",
    "stalled:waiting": "The room still holds the release back. `butler "
                       "%(room)s.hurry` starts it now.",
}


# -- a fetch that is over -----------------------------------------------------------

# The states whose hint names a try (a retry, a grab, an import, an add, a
# hurry), and what is said of each when no try is made any more.
OVER_LEAD = {
    "wanted": "Nothing is on its way.",
    "partly": "Nothing is on its way, and a part of it is missing.",
    "stuck": "A download of it is stuck (its row under \"downloads\" says "
             "why); `butler %(room)s.stop` takes that download out and "
             "blocklists nothing.",
    "waiting": "A torrent of it is held back for up to an hour and starts by "
               "itself after that.",
    "not_wanted": "The room does not look for this: it was unwanted, or its "
                  "file was deleted.",
    "empty": "The room has no track list for this album.",
}
OVER = ("The butler tries nothing more for it here right now: %s. A further "
        "add, retry, grab or import of it is refused for the next %s (two "
        "hours after it was last touched); after that the user can ask "
        "again.%s %s")


def over_words(app, room, keys, kind="", wanted=True):
    """What is said of a fetch the tally tries nothing more for
    (core/tally.py: over; `keys` are the names the fetch and its purses
    have there): why, for how long, and the next way. None while a try may
    still be made. `wanted` is false for a title its store does not look
    for: that store does not go on by itself, and is not said to."""
    found = next((one for one in (app.tally.over(room, key) for key in (
        [keys] if isinstance(keys, str) else keys)) if one), None)
    if not found:
        return None
    own = " " + ON_ITS_OWN % {"room": room} if room in STORES and wanted else ""
    return OVER % (found[0], tally.span(found[1]), own, ways.after(kind, room))


# A stop that blocklists: a dead download could be dropped and
# blocklisted only by a retry, and a retry starts the room's own search.
BLOCK_HELP = ("block: true also puts the release of every download it ends "
              "on the room's blocklist, so the room does not take that one "
              "again; nothing is searched all the same. A download the room "
              "no longer lists (one only a download client still held) "
              "cannot be blocklisted, and \"did\" says so. For a download "
              "that is dead when the user named the way: `%(room)s."
              "releases` with \"via\" and `%(room)s.grab` then take another "
              "row, while a retry would start the room's own search.")


# An empty release list is the end of what the room's own search can do:
# it says so, and what comes then, or its reader waits once more for
# nothing. It is not the end of what the
# indexers have: a store asks them under the names its database has for a
# title, so an album whose releases bear another name of its artist is
# "not offered" while a search by the album's title lists it. So the note
# says whose search found nothing, and names the search by one's own words
# before the next way.
NOTHING_OFFERED = (
    "The room's own search found nothing for this right now. It asks the "
    "indexers under the names its database has for the title, so a release "
    "that is posted under another name (an artist's earlier name, another "
    "spelling, the title alone) is not found by it. `butler indexers.search` "
    "with words of your own and \"kind\": \"%(room)s\" shows whether the "
    "indexers have it under those: a row of it is taken with `butler "
    "indexers.grab` and \"inbox\": true, and its wait says how it gets "
    "from the inbox into the library. Apart from that the store takes a new "
    "release by itself when one is posted, and there is nothing more to do "
    "in this room. When nothing of it is on its way either, do not wait "
    "again: a wait finds the same and only ends the fetch. %(way)s")


def over_hint(app, room, keys, view, kind="", ways=None):
    """A status (`view`) whose hint names a try, for a fetch the tally
    tries nothing more for: the hint then says that, for how long, and the
    next way, instead of a step the butler would refuse. Any other status
    is passed on as it is. `ways` are the keys its way is asked by
    (core/tallyway.py) when that is not the first of `keys`."""
    lead = OVER_LEAD.get(view.get("state"))
    words = over_words(app, room, keys, kind,
                       view.get("state") != "not_wanted") if lead else None
    if words:
        view["hint"] = "%s %s" % (lead % {"room": room}, words)
    elif isinstance(view.get("hint"), str):
        # wanted with "search": false: a hint that names a retry says how
        # the way that was named goes on (core/tallytext.py: OWN_WAY)
        own = app.tally.way(room, ways or (keys if isinstance(keys, str) else keys[:1]))
        view["hint"] = tally.keeps_way(room, own, view["hint"])
    return view


def over_note(app, room, keys, out, lead=None, kind=""):
    """An answer (`out`) that lists what a try could take (the files of an
    import by hand, the releases for a grab), for a fetch the tally tries
    nothing more for: its note then says that, after `lead` (what the list
    shows) or after the note that is there, and never names a step the
    butler would refuse. Any other answer is passed on as it is."""
    words = over_words(app, room, keys, kind)
    if words:
        out["note"] = " ".join(part for part in (
            out.get("note") if lead is None else lead, words) if part)
    return out


# -- the house's defaults -----------------------------------------------------------

def profiles(store, app, path="/qualityprofile"):
    return [(row.get("id"), shape.clean(row.get("name"), 60))
            for row in clientmod.as_list(store.get(app, path))
            if type(row.get("id")) is int]


def profile_id(store, app, wanted=None, path="/qualityprofile", default=None):
    """The id of the quality profile named `wanted`, or of the house's own
    (the store's `profile`, else the first)."""
    rows = profiles(store, app, path)
    if not rows:
        raise Refused("not_wired", "The %s room has no quality profile yet; "
                      "`bin/spielhaus wire %s` on the server sets it up."
                      % (store.room, store.room), 503)
    if wanted:
        for ident, name in rows:
            if name and name.lower() == wanted.strip().lower():
                return ident
        raise Refused("unknown_profile", "The %s room has no profile of that "
                      "name; it has: %s." % (store.room, ", ".join(
                          name for _, name in rows if name)))
    for ident, name in rows:
        if name == (default or store.profile):
            return ident
    return rows[0][0]


def root_folder(store, app):
    """The store's library folder (its first root folder)."""
    for row in clientmod.as_list(store.get(app, "/rootfolder")):
        if isinstance(row.get("path"), str) and row["path"]:
            return row
    raise Refused("not_wired", "The %s room has no library folder yet; "
                  "`bin/spielhaus wire %s` on the server sets it up."
                  % (store.room, store.room), 503)
