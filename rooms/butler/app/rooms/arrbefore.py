# rooms/butler/app/rooms/arrbefore.py — a release that a title had before.
# Part of what the stores share (rooms/arr.py, and the release lists of the
# three stores). Only helpers: no errand lives here, nothing registers this
# module, and it only reads.
#
# A store's blocklist keeps a release that failed out of the next list. A
# download that was stopped, or dropped without the blocklist, leaves no
# such trace: the same torrent is offered again, by the same indexer or by
# another one in a row of its own, and a grab takes it as if it were new,
# spending a try on a download that came to nothing before. So a release
# row that is the very download its title had before says so
# ("grabbed_before": when, the short word the history names that download
# by, and how it ended), and a grab that takes it all the same says it
# once more.
#
# A grab says one more thing about the row it took (unshared): a torrent
# for which its indexer counted no seeder. The butler's help says never to
# take such a row: such a torrent can wait for its description for a long
# time, so a grab of one says so instead of a bare "grabbed": true.
#
# "The very download" is told only by what cannot be mistaken: a torrent
# by its hash, whichever indexer lists it, and a post by the id its indexer
# gives it. Neither is passed on. Two rows with the same name and size are
# not called the same: another torrent of the same files is shared by
# other people.

# And what became of a download is said where its grab stands (ended,
# unarrived): a bare "grabbed" line for a download that a stop ended reads
# as a grab still on its way, even after the title came by another one.

from core import client as clientmod
from core import shape, tally

from rooms import arrparts, downloads

NOTE = ("A row with \"grabbed_before\" is the very download this title had "
        "before (the same torrent, whichever indexer lists it now, or the "
        "same post): \"ended\" says how that went and \"download\" is the "
        "word its history names it by. A grab takes it again and counts as "
        "one more try. The seeders in such a row are what that indexer "
        "counted last, for the same torrent.")
HELP = ("A row with \"grabbed_before\" is the very download the title had "
        "before (the same torrent, whichever indexer lists it, or the same "
        "post): when it was grabbed, the word its history names it by, and "
        "how it ended (imported, failed, ignored, or not arrived: it was "
        "stopped or dropped, or is on its way). A grab takes it again.")
TAKEN_AGAIN = ("This is the very download the title had before (grabbed %s, "
               "\"%s\" in its history: it %s). It was taken again, as asked, "
               "and counts as one more try.")
WENT = {"imported": "was imported", "failed": "failed",
        "ignored": "was ignored", "not arrived": "did not arrive"}
ENDED_HELP = ("A \"grabbed\" line of the history says in \"ended\" what "
              "became of a download that is no longer on its way: imported, "
              "failed, ignored, dropped (taken out of the room's list on "
              "purpose), stopped (an errand of the butler ended it) or not "
              "arrived (grabbed more than two minutes ago, nothing after it "
              "in the history, and not under \"downloads\"). A grabbed line "
              "without \"ended\" is on its way, or too new to tell.")
UNSHARED = ("Its indexer counted no seeder for this torrent (\"seeders\": 0): "
            "as far as that goes nobody has it, and a torrent nobody has "
            "never starts (its wait says getting_info or stalled, then "
            "exhausted). It was taken, as asked. A row with seeders or a "
            "Usenet row is the better pick when the list has one: `butler "
            "%s.stop` ends this download first.")


def _end(row):
    """How a download ended, from one event of the history; None for an
    event that says nothing about that. The store writes a "failed" event
    too when a download is taken out on purpose (a retry with "force"):
    no download failed then, the history calls it "dropped" and no failed
    download is counted, so it is no end here either and the download
    stays "not arrived"."""
    kind = str(row.get("eventType") or "").lower()
    if "imported" in kind:
        return "imported"
    if arrparts.dropped(row):
        return None
    return {"downloadfailed": "failed", "downloadignored": "ignored"}.get(kind)


def grabs(history_rows):
    """What a title's history says of the downloads it had: {a torrent's
    hash in upper case, or ("guid", a post's id at its indexer): {"when":
    its newest grab, "download": the history's short word for it, "ended":
    imported, failed, ignored or not arrived}}. "not arrived" is a grab
    with nothing after it: it was stopped or dropped, or is on its way."""
    rows = sorted((row for row in clientmod.as_list(history_rows)
                   if isinstance(row.get("downloadId"), str)
                   and row["downloadId"].strip()),
                  key=lambda row: str(row.get("date")))
    names, when, ended = {}, {}, {}
    for row in rows:                    # oldest first: the newest word stays
        ident = row["downloadId"].upper()
        kind = str(row.get("eventType") or "").lower()
        if kind == "grabbed":
            data = row.get("data") if isinstance(row.get("data"), dict) else {}
            when[ident] = shape.moment(row.get("date"))
            ended.pop(ident, None)      # grabbed once more: what was before is over
            names[ident] = ident
            if isinstance(data.get("torrentInfoHash"), str) and data["torrentInfoHash"]:
                names[data["torrentInfoHash"].upper()] = ident
            if isinstance(data.get("guid"), str) and data["guid"]:
                names[("guid", data["guid"])] = ident
        elif _end(row):
            ended[ident] = _end(row)
    return {name: {"when": when[ident],
                   "download": "d-" + tally.fingerprint(ident)[:6],
                   "ended": ended.get(ident, "not arrived")}
            for name, ident in names.items()}


def of(row, before):
    """What `before` (grabs()) knows of a release row as the store gave
    it; None for a row the title did not have before."""
    if not before:
        return None
    ident = row.get("infoHash")
    if isinstance(ident, str) and ident.strip().upper() in before:
        return before[ident.strip().upper()]
    return before.get(("guid", row.get("guid"))) if isinstance(
        row.get("guid"), str) else None


def noted(out, views):
    """`out` (a release answer), with NOTE when one of the rows it shows
    carries "grabbed_before"."""
    if any("grabbed_before" in view for view in views):
        out["note"] = " ".join(part for part in (out.get("note"), NOTE) if part)
    return out


def taken(payload):
    """The sentence of a grab that took a download its title had before
    (the payload behind the release's handle), or ""."""
    was = payload.get("before")
    if not isinstance(was, dict):
        return ""
    return TAKEN_AGAIN % (was.get("when") or "earlier", was.get("download"),
                          WENT.get(was.get("ended"), "did not arrive"))


def unshared(room, payload):
    """The sentence of a grab that took a torrent no seeder was counted
    for (the payload behind the release's handle keeps the row's count),
    or "". A row that says no count at all is not called unshared."""
    count = payload.get("seeders")
    if str(payload.get("via") or "").lower() != "torrent" or type(count) is not int or count:
        return ""
    return UNSHARED % room


def _part(row):
    """What a "grabbed" row was grabbed for, as its store numbers it: an
    episode, an album, a film. None when the row does not say."""
    return next((row[key] for key in ("episodeId", "albumId", "movieId")
                 if type(row.get(key)) is int), None)


def ended(rows):
    """{(a download's id in upper case, the date of one grab row of it):
    what the history itself says became of that grab}: imported, failed,
    ignored, or dropped (taken out on purpose, a retry with "force").
    Nothing for a grab that is the last thing the history says of its
    download: a download grabbed once more after it failed is open again,
    and only its first grab says failed.
    One grab can have several rows: a season pack has one for each of its
    episodes, and the store writes them one after the other, so their
    dates need not be the same. Rows for different parts are one grab, and
    all of them take its end; a row for a part the grab has a row of
    already (or for no part) is a new grab, and the one before it came to
    nothing. Every row of a grab takes its end, not only the last one:
    else an episode of a pack that was imported reads "not arrived"."""
    found, last = {}, {}
    for row in sorted(clientmod.as_list(rows), key=lambda row: str(row.get("date"))):
        ident = row.get("downloadId")
        if not isinstance(ident, str) or not ident.strip():
            continue
        ident = ident.upper()
        if str(row.get("eventType") or "").lower() == "grabbed":
            part, (dates, parts) = _part(row), last.get(ident) or ([], set())
            if part is None or part in parts:
                dates, parts = [], set()
            last[ident] = (dates + [str(row.get("date"))], parts | {part})
        elif ident in last and (_end(row) or arrparts.dropped(row)):
            for date in last.pop(ident)[0]:
                found[(ident, date)] = _end(row) or "dropped"
    return found


def stopped_words(app, room):
    """The downloads of `room` the butler stopped itself: {the short word
    a history line names a download by: how many seconds ago}. The stops
    are read in one go: another errand may note one at this moment."""
    now = app.clock()
    return {"d-" + tally.fingerprint(ident)[:6]: now - at
            for (name, ident), at in list(downloads._stopped(app).items())
            if name == room}


def closed(app, room, view):
    """`view` (a status of `room`) with the open "grabbed" lines of its
    history closed (unarrived), by what the butler stopped itself and by
    the butler's clock, and with every download named (released)."""
    return released(unarrived(view, stopped_words(app, room),
                              lambda when: downloads.seconds_since(app, when)))


def released(view):
    """A status whose downloads all name their release. A torrent that has
    not got its description yet is named by its hash in the store's list,
    and that stays inside (rooms/arrparts.py: download_words): its row has
    no name at all, while the grab's line in the history names the release
    and carries the same word. Such a row takes the name of its grab."""
    names = {event.get("download"): event.get("release")
             for event in reversed(view.get("history") or [])
             if event.get("what") == "grabbed" and event.get("download")}
    for row in view.get("downloads") or []:
        if isinstance(row, dict) and not row.get("release") and names.get(row.get("download")):
            row["release"] = names[row["download"]]
    return view


ARRIVES = 180.0                         # see unarrived


def unarrived(view, stopped, age):
    """A status (`view`) whose "grabbed" lines of the history say what
    became of a download that came to nothing and that the history is
    silent about: "stopped" for one the butler ended itself after that
    grab (`stopped`: stopped_words; a download that was stopped and then
    grabbed once more is not stopped), "not arrived" for any other that
    is no longer on its way and was grabbed more than two minutes ago
    (`age(when)`: seconds since; the room lists a grab within a minute).
    A line's time is cut to the minute, so its age reads up to a minute
    too long: ARRIVES is two minutes and that one. One that the status
    still shows under "downloads" is on its way and says nothing."""
    live = {row.get("download") for row in view.get("downloads") or []
            if isinstance(row, dict)}
    for event in view.get("history") or []:
        word = event.get("download")
        if event.get("what") != "grabbed" or "ended" in event or not word or word in live:
            continue
        old = age(event.get("when"))
        if word in stopped and (old is None or stopped[word] <= old):
            event["ended"] = "stopped"
        elif (old or 0) > ARRIVES:
            event["ended"] = "not arrived"
    return view
