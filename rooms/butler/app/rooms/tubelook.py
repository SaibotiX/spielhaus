# rooms/butler/app/rooms/tubelook.py — one look at the tube room for a set
# of addresses: what tube.wait answers, without its check. Helpers only: no
# errand lives here, and nothing is asked of the room (the look reads the
# lists it is given).
#
# One look turns the set into one state:
#   downloading   one of them is being fetched right now
#   queued        they wait in the room's line (it fetches one at a time)
#   done          all of them have ended and are saved
#   failed        nothing moves any more and some failed
#   unavailable   the site says what failed is gone: fetching again is no use
#   blocked       that site lets no VPN or data-center address in
#   reader        the house's downloader cannot read that site's pages
#   wall          the site refuses the house's exit
#   held          it waits for a start nobody but the user gives
#   not_released  an upcoming live stream, recorded when it begins
#   unknown       the room has no entry for these addresses
# The wall is the state only while it is fresh (a download from that site
# failed on it within the last hour); a failure on it from before is a
# failed one that can be fetched again.
#
# The butler's tally (core/tally.py) calls a fetch stalled when nothing in
# such an answer has changed for too long. So the answer holds only what
# is about the set itself; how many other downloads the room has is told
# apart (look() gives it beside the answer, told() adds it once the tally
# has judged). Else every new download in the room would look like
# movement of a download that hangs. The one thing about the others that
# counts is how far the download ahead in the line has come, while the set
# only waits its turn.
#
# The room's percent is that of the file it fetches right now. An address
# that brings several files (the tracks of an album page, or a video whose
# picture and sound come one after the other) starts again at 0 for each
# of them: that is the next file, not a download that lost what it had, so
# tube.wait does not let the tally read a lower percent as a fall
# (rooms/tubewait.py).

from core import shape
from core.opkit import Refused
from rooms import files
from rooms import tubenames as names
from rooms import tubeparts as parts
from rooms import tubesend as send

KIND = "video"                          # what this room fetches (core/ways.py)
SOUND = "music"                         # ... and what a download of sound is for
LISTED = 30
MOVING = ("downloading", "queued")
SHOWN = {"running": ("title", "url", "url_note", "state", "percent"),
         "waiting": ("title", "url", "url_note", "state", "starts"),
         "failed": ("title", "url", "url_note", "problem", "cause", "what_now",
                    "tried_at"),
         "finished": ("title", "url", "url_note", "file", "path", "size", "bytes",
                      "kind", "state")}
# States that end a fetch at once, and why.
FINAL = {"wall": "the site refuses the house's exit",
         "unavailable": "the site says it is not available",
         "blocked": "that site lets no VPN or data-center address in",
         "reader": "the house's downloader cannot read that site"}

SOUND_HINT = ("A song is in the Files room at its \"path\". `butler "
              "files.move '{\"from\": \"tube/<file>\", \"to\": "
              "\"music/<Artist>/<file>\"}'` puts it into the music "
              "library; `butler listen.scan` then shows it in the Listen "
              "room, under the tags inside the file (`butler listen.recent` "
              "shows what came in). A row with \"where\" brought several "
              "files: move that place as a whole (\"to\": "
              "\"music/<Artist>/<Album>\").")
# A film fetched here stays in tube/, where the Watch room never looks:
# the hint of a finished video says so.
FILM_HINT = ("A video stays on the Tube room's page (`tube/`), which the "
             "Watch room does not read. When it is a film the user wants "
             "to watch there: `butler files.move '{\"from\": \"tube/<file>\", "
             "\"to\": \"movies/<Title (Year)>/<file>\"}'` (two calls), then "
             "`butler watch.scan`.")
SEVERAL = ("This address brought more than one file, and the room lists one "
           "row for all of them: its title and its file can name different "
           "ones. \"where\" is the place they all lie in (\"files\" counts "
           "them, \"others\" names the rest); `butler files.list` shows it, "
           "and `butler files.move` takes it as a whole.")
# After the Files room moved something out of its place under tube/: an
# address that brings several files has one entry, which names one of
# them, so a move tells the entry that lost its file from one that names
# another file still there (which tube.delete with that entry deletes).
MOVED_OWN = (" The Tube room's list still has the entry of this download, "
             "and it now names a place where no file is. `butler tube.delete` "
             "with its url takes only the entry out; what was moved is not "
             "touched.")
MOVED_OTHER = (" The Tube room's list has no entry that names this file (an "
               "address that brings several files gets one entry, which "
               "names one of them). %d of its entries name other files in "
               "the folder this one came from: those files are still there, "
               "and `butler tube.delete` with such an entry's url deletes "
               "the file that entry names.")
MOVED_NONE = " The Tube room's list has no entry that names this file."
# several files taken out of one folder at once (files.move with "only")
MOVED_SOME = (" %d of the Tube room's entries name files that were moved: each "
              "now names a place where no file is. `butler tube.delete` with "
              "such an entry's url takes only the entry out; what was moved "
              "is not touched.")
MOVED_NONE_OF = " The Tube room's list has no entry that names one of these files."
MOVED_UNSEEN = (" Whether the Tube room's list still names this download "
                "could not be asked just now; `butler tube.list` shows it (a "
                "row whose \"path\" is the old place has lost its file).")
GONE = ("The file is no longer at \"path\": it was moved or deleted after "
        "the download. This row is only what the Tube room remembers of it: "
        "`butler tube.delete` with its url takes the row out and touches no "
        "file.")
FOLDERS_ASKED = 8                       # folders of finished rows that are looked into per answer
OTHERS_NAMED = 10
OTHERS = ("%d more downloads are on their way in the room that this wait "
          "does not follow (a followed channel's new uploads, or the "
          "user's own).")
NOTHING = "Nothing is downloading or waiting in the tube room."
UNKNOWN = ("The room has no entry for the addresses in \"unknown\": a "
           "playlist or a channel is listed by its videos' own addresses "
           "(see `butler tube.list`).")
DOOMED = ("Another download failed on the site's wall within the last "
          "hour: these will likely fail the same way. Add nothing more "
          "until they have ended.")
OLD_WALL = ("The site refused the VPN tunnel's exit when this was fetched, "
            "more than an hour ago. `butler tube.retry` with its url fetches "
            "it again (one address at most %d times); when the site still "
            "refuses, that answer says so." % parts.RETRIES)


def places(lists):
    """The room's lists by address: (what is in its line, what waits for a
    start, what has ended, the newest entry of an address first)."""
    return (parts.by_url(lists["queue"]), parts.by_url(lists["pending"]),
            parts.by_url(parts.newest_first(lists["done"])))


def where(app, given, queue, held, ended):
    """The addresses the room lists for `given`: itself, or what an add
    turned it into."""
    if given in queue or given in held or given in ended:
        return [given]
    listed = [url for url in parts.listed_as(app, given)
              if url in queue or url in held or url in ended]
    return listed or [given]


def look(app, lists, tracked, at=None):
    """One look at the room for the addresses `tracked`: (the answer of a
    wait without its check, what kind of thing they are, what to tell
    about the room's other downloads once the tally has judged). `at` is
    places(lists) when the caller has it already. An address the room does
    not list (any more) is named as an errand shows one, without a login:
    a wait without urls names what the room itself listed, which can be an
    entry the user has just taken out."""
    queue, held, ended = at or places(lists)
    rows = {name: [] for name in ("finished", "failed", "running", "waiting",
                                  "cancelled", "unknown")}
    count, seen, far, sound, odd = {}, [], 0.0, [], []
    fresh, doomed = parts.walls(app), False   # the sites whose wall is fresh
    for given in tracked:
        for url in where(app, given, queue, held, ended):
            if url in seen:
                continue
            seen.append(url)
            if url in queue or url in held:
                row = parts.row(queue.get(url) or held[url], on_way=True)
                word = ("held" if url not in queue else
                        {"scheduled": "not_released", "queued": "queued"}.get(
                            row.get("state"), "downloading"))
                part = "running" if word in MOVING else "waiting"
                doomed = doomed or (word in MOVING and parts.holds(fresh, url))
                far += row.get("percent", 0) if word == "downloading" else 0
            elif url in ended:
                row = parts.row(ended[url])
                if row.get("state") == "error":
                    word = row["cause"] if row.get("cause") in FINAL else "failed"
                    part = "failed"
                    if word == "wall" and not parts.holds(fresh, url):
                        word, row["what_now"] = "failed", OLD_WALL
                    send.steps(row, url)    # a step that works for this address
                else:
                    word, part, far = "done", "finished", far + 100.0
                    if row.get("state") == "finished":
                        row.pop("state")    # said only when it ended some other way
            else:
                word = "cancelled" if parts.cancelled(app, url) else "unknown"
                rows[word].append(names.shown(url))
                count[word] = count.get(word, 0) + 1
                continue
            sound.append(row.get("kind") == "audio")
            rows[part].append({name: row[name] for name in SHOWN[part]
                               if name in row})
            if "url_note" in row and len(rows[part]) <= LISTED:
                odd.append((part, len(rows[part]) - 1, url))
            count[word] = count.get(word, 0) + 1
    state = next((word for word in ("wall", "downloading", "queued", "failed",
                                    "unavailable", "blocked", "reader", "held",
                                    "not_released", "unknown")
                  if count.get(word)), "done")
    if not seen and fresh:
        state = "wall"
    out = {"state": state}
    if seen:
        out["percent"] = round(far / len(seen), 1)
    for name in ("finished", "failed", "running", "waiting", "cancelled",
                 "unknown"):
        if not rows[name] and name not in ("finished", "failed", "running"):
            continue
        part = shape.listing(name, rows[name], LISTED)
        out[name] = part[name]
        if "more" in part:
            out["more_" + name] = part["more"]
    others = [entry for url, entry in list(queue.items()) + list(held.items())
              if url not in seen]
    later = {"odd": odd}                # their handles are no part of what the tally reads
    if others and state in MOVING + ("done",):
        # said while it explains the wait (the line moves) or what is left;
        # left out of a state that needs a decision. How many they are is
        # no movement of this set and is told after the tally has judged;
        # how far the one ahead in the line has come is, for a set that
        # only waits its turn
        later.update({"others": {"count": len(others)},
                      "others_note": OTHERS % len(others)})
        moving = [parts.row(entry).get("percent") for entry in others]
        if state == "queued" and any(percent is not None for percent in moving):
            out["others"] = {"percent": max(p for p in moving if p is not None)}
    if state == "wall":
        out["wall"] = True
    elif doomed and state in MOVING:
        out["warning"] = DOOMED
    if not seen:
        out["note"] = NOTHING
    elif rows["unknown"] and state != "unknown":
        out["note"] = UNKNOWN
    if state == "done" and any(sound):
        out["hint"] = SOUND_HINT
    elif state == "done" and rows["finished"]:
        out["hint"] = FILM_HINT
    return out, (SOUND if sound and all(sound) else KIND if sound else ""), later


def several(app, rows):
    """For finished rows (as look() and tube.list give them): what the
    Files room really has at their "path". The room's list is its memory
    of a download and nothing tells it what became of the file.
    A row whose file is no longer at its place says so ("on_disk": false
    and GONE): it was moved or deleted since, for example by files.move
    into the music library, and its hint must not name a move from there.
    A row whose file lies in a folder of its
    own that holds more says what that folder holds: an address can bring
    several files (the tracks of an album page), and the room keeps one row
    for it. One look per folder, FOLDERS_ASKED folders per answer; a folder
    that cannot be looked into leaves its rows as they are."""
    looked = {}
    for row in rows:
        path = row.get("path") if isinstance(row, dict) else None
        if not isinstance(path, str) or "/" not in path:
            continue
        where = path.split("/")
        folder = "/".join(where[:-1])
        if folder not in looked:
            if len(looked) >= FOLDERS_ASKED:
                continue
            try:
                looked[folder] = files.look(app, where[:-1]) or ([], {})
            except Refused:
                looked[folder] = None
        found = looked[folder]
        if found is None:
            continue
        if where[-1] not in found[1]:
            row.update({"on_disk": False, "note": GONE})
            continue
        if len(where) < 3 or (len(found[1]) < 2 and not found[0]):
            continue
        names = sorted(name for name in found[1] if name != where[-1])
        shown, more = shape.capped([shape.clean(name, 200) for name in names],
                                   OTHERS_NAMED)
        row.update({"where": folder, "files": len(found[1]),
                    "others": shown, "note": SEVERAL})
        if more:
            row["others_more"] = more
    return rows


def moved(app, source, names=None):
    """What a move says of the Tube room's list, after the Files room took
    `source` (the parts of a path under tube/) away from its place. The
    room's finished entries are asked, never guessed: one that names the
    moved file (or a file in the moved folder) has lost its file; one that
    names another file of the same folder still has it. With `names`, the
    files that were taken out of the folder `source` while the rest of it
    stayed (files.move with "only"): how many entries name one of them."""
    try:
        ended = parts.history(app)["done"]
    except Refused:
        return MOVED_UNSEEN
    if names is not None:
        gone = {"/".join(source + [name]) for name in names}
        own = sum(1 for entry in ended if entry.get("status") == "finished"
                  and parts.place(entry) in gone)
        return MOVED_SOME % own if own else MOVED_NONE_OF
    path, folder = "/".join(source), "/".join(source[:-1])
    own = beside = 0
    for entry in ended:
        place = parts.place(entry) if entry.get("status") == "finished" else None
        if place is None:
            continue
        if place == path or place.startswith(path + "/"):
            own += 1
        elif len(source) > 2 and place.rsplit("/", 1)[0] == folder:
            beside += 1
    if own:
        return MOVED_OWN
    return MOVED_OTHER % beside if beside else MOVED_NONE


def told(app, answer, later):
    """Add to a judged answer what its look left out of the tally's sight:
    how many other downloads the room has, and the handle of each row
    whose address cannot be given back as it is shown (a handle is a new
    one every twenty minutes, which the tally would read as movement)."""
    if "others" in later:
        answer["others"] = dict(later["others"], **answer.get("others", {}))
        answer["others_note"] = later["others_note"]
    for part, index, url in later["odd"]:
        rows = answer.get(part) or ()
        if index < len(rows) and "url_note" in rows[index]:
            names.handled(app, rows[index], url)
    return answer
