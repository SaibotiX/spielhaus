# rooms/butler/app/rooms/arrswap.py — a download beside a file that is
# there: the replacement that was asked for (movies.replace, series.replace,
# music.replace), or one nobody asked for. Part of what the stores share
# (rooms/arr.py passes these names on). Only helpers: no errand lives here
# and nothing registers this module.
#
# A status of a title that has its file and a download in the list says
# which of the two it is (leftover). A replacement that the store rates
# lower than the file that is there is downloaded and then left lying: its
# row says "stuck", and the note must then name the import by hand instead
# of "leave it alone". One of the same quality goes in by itself, so the
# notes here, the replace errand's answer and its help all say "lower":
# there is one rule, said alike.
#
# The store's own list is about a minute behind its download clients. In
# that minute a download that is through in its client is not "finished"
# for the store yet, so the list of files for an import by hand is empty:
# it then says so and when to ask again, instead of pointing at a forced
# retry, which would throw away the very download that was asked for
# (soon()).

# A title's wait follows a replacement too (waited). The old file is there
# until the new one is in, so a plain wait would say "have" at once and a
# replacement could only be followed by asking for the status again and
# again. It counts
# no check and no try, and `butler pending` does not list it: nothing is
# missing while it runs.
#
# The six history lines a status shows can lose the replacement's grab (a
# pack that replaces several files pushes it out), and a download's name
# alone does not tell it (a torrent's own name, or a name with a slash, is
# another one). So: the replacement is known by its download (the word a
# status row and a history line carry), read from the title's whole
# history; "gone" takes an end the history tells or two looks in a row,
# never one look; a download that does not change for its state's
# patience is counted, three times at most; a look the room does not
# answer ends no wait; and a replacement is followed only for a title that
# still has its file, so one that was never waited for is not told as
# "in" to the title's next fetch.

import threading

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import arrbefore, downloads, torrents
from rooms.arrqueue import finished, queue_state, queue_view

REPLACED_KEPT = 12 * 3600.0             # a replacement is known as one for this long
LEFTOVER = ("Another download of this is still in the list (not the one the "
            "files came from): a replacement that was asked for with `butler "
            "%(room)s.replace`, or a second copy. When it finishes the room "
            "may put its file in place of the one that is there; `butler "
            "%(room)s.stop` ends a download nobody asked for.")
SWAPPING = ("The download in the list is the replacement that was asked for "
            "(`butler %(room)s.replace`): leave it alone. When it is in, the "
            "room puts its file in the old one's place by itself and deletes "
            "the old file; \"history\" then shows the import. Should its "
            "row say stuck instead (the room rates it lower than the file "
            "that is there; one it rates as high goes in by itself), `butler "
            "%(room)s.import` with \"replace\": true puts it in by hand. "
            "`butler %(room)s.stop` would end the replacement and keep the "
            "file that is there.")
SWAP_STUCK = ("The download in the list is the replacement that was asked for "
              "(`butler %(room)s.replace`). It is downloaded, and the room "
              "does not put it in by itself: its row under \"downloads\" says "
              "why (the room rates it lower than the file that is "
              "there). `butler %(room)s.import` with \"replace\": true lists "
              "its file and puts it in by hand (two calls); `butler "
              "%(room)s.stop` ends the replacement and keeps the file that is "
              "there.")
SWAP_FAILED = ("The download in the list is the replacement that was asked "
               "for (`butler %(room)s.replace`), and it did not get there: its "
               "row under \"downloads\" says why. The file that is there is "
               "untouched. `butler %(room)s.stop` takes the download out; "
               "`butler %(room)s.releases` with \"replace\": true lists what "
               "else there is.")
SOON = ("A download of this is through in its download client, and the room "
        "has not taken it up yet: its own list is about a minute behind. Run "
        "the same call again in a minute. Nothing is wrong with the download "
        "so far, and nothing was changed.")


SWAP_POLL, SWAP_CHECK, SWAP_FRESH = 15.0, 240.0, 90.0
SWAP_SLACK = 180.0      # a grab's line may be this much older than the butler's own note of
                        # it: the room writes the line while the grab's request still runs
SWAP_ANEW = 5.0         # a fetch of the title begun later than this after the grab is a new one
SWAP_QUIET = 600.0      # the patience with a state the tally names none for (core/tally.py: QUIET)
_LOCK = threading.Lock()
SWAP_ENDS = {       # what the title's history says became of the replacement's download
    "failed": "failed", "ignored": "was ignored by the room",
    "dropped": "was taken out of the room's list on purpose",
    "stopped": "was stopped by an errand of the butler",
    None: "is no longer in the room's list, and the history tells no end of "
          "it (two looks in a row found nothing: it was removed in its "
          "download client, or lost)"}
SWAP_SAYS = {       # "replacement", or what a check found: (its verdict, its sentence)
    "in": ("done", "The replacement is in: \"history\" shows its import, and "
           "the file that was there before is deleted. The room that plays "
           "it takes the new file up at its next look at its folders; an "
           "id it gave for the old file is void then."),
    "on its way": ("fine", "The replacement is on its way: its row under "
                   "\"downloads\" says how far. The file that is there stays "
                   "until the new one is in. `%(again)s` waits once more."),
    "not listed yet": ("fine", "The replacement was grabbed %(ago)s ago and "
                       "the room does not list its download yet (its list "
                       "is about a minute behind its download clients). "
                       "`%(again)s` waits once more."),
    "not moving": ("stalled", "Nothing about the replacement's download has "
                   "changed for %(still)s: its row under \"downloads\" says "
                   "where it stands. The file that is there stays. "
                   "`%(again)s` waits once more; the third check in a row "
                   "that finds it like this is the last one worth making "
                   "(\"same\" counts them)."),
    "given up": ("stalled", "Nothing about the replacement's download has "
                 "changed during three checks in a row (%(still)s), so "
                 "waiting longer is not worth it: this wait comes back at "
                 "once until its row changes. The file that is there stays. "
                 "`butler %(room)s.stop` ends the replacement and keeps that "
                 "file; `butler %(room)s.releases` with \"replace\": true "
                 "lists another one. Tell the user where it stands."),
    "stuck": ("trouble", "The replacement did not get in by itself: the "
              "answer's \"note\" says why and names the step. The file that "
              "is there is untouched."),
    "gone": ("trouble", "The replacement %(end)s, and was not put in. The "
             "file that was there is untouched. `butler %(room)s.releases` "
             "with \"replace\": true lists what else there is."),
    "unseen": ("unseen", "The %(room)s room stopped answering during this "
               "wait: \"replacement\" says where the last look that got "
               "through found it, and nothing says it failed. `%(again)s` "
               "waits once more."),
}


WAIT_HELP = ("After %(room)s.replace the same wait follows the replacement: "
             "\"replacement\" says in, on its way, not listed yet, not "
             "moving, stuck or gone, and its check counts nothing for a "
             "fetch (\"counted\": false). A check that finds its download "
             "unchanged for as long as the wait of a fetch would give it "
             "says not moving and counts that (\"same\": 1 of 3); from the "
             "third on the wait comes back at once and names the stop and "
             "the list of other releases. It is followed only while the "
             "title has the file it replaces.")


def _replaced(app):
    """What the butler grabbed as a replacement, kept until it restarts:
    {(room, a release's name in lower case): when} and {(room, "word", a
    download's short word): when} for a status, which knows a download by
    either, and {(room, "of", a title's key): what its wait follows}."""
    return app.client("arr-replacing", dict)


def _name(text):
    """A release's name as both sides are compared: whole and in lower
    case. (A history line shows only what stands behind the last slash of
    a name: rooms/arrparts.py, released. The rows themselves are read.)"""
    return (shape.name(text, 160) or "").lower()


def _word(ident):
    """The short word a status row and a history line name a download by
    (rooms/arrparts.py: download_words)."""
    return "d-" + tally.fingerprint(ident.upper())[:6]


def note_replacement(app, room, payload, title=None):
    """Remember that the release behind a handle was grabbed in place of a
    file that is there, so that a status knows its download for what it
    is (is_replacement) and the wait of `title` (the key its wait follows
    it by) follows it (waited). A torrent is known by its hash from the
    start; any other download once its grab's line is read (learn)."""
    kept, name, now = _replaced(app), _name(payload.get("title")), app.clock()
    while len(kept) >= 500:
        kept.pop(next(iter(kept)), None)
    if not name:
        return
    ident = payload.get("hash")
    ident = ident.upper() if isinstance(ident, str) and ident.strip() else None
    words = {_word(ident)} if ident else set()
    kept[(room, name)] = now
    for word in words:
        kept[(room, "word", word)] = now
    if isinstance(title, str):
        kept[(room, "of", title)] = {
            "name": name, "at": now, "hash": ident, "words": words, "learned": False,
            "guid": payload.get("guid") if isinstance(payload.get("guid"), str) else None,
            "mark": None, "moved": now, "since": now, "same": 0}


def learn_replacement(app, room, title, history_rows):
    """The "grabbed" rows of the replacement the wait of `title` follows,
    newest first, among the title's history (`history_rows`, as the room
    gave them; None when it could not be read): told by the release's id
    at its indexer, by a torrent's hash or by the release's whole name,
    and written no earlier than the butler grabbed it. Their download is
    remembered: a queue row that carries another name (a torrent's own, a
    Usenet job's) is known by it from then on."""
    kept = _replaced(app)
    entry = kept.get((room, "of", title))
    if not isinstance(entry, dict) or history_rows is None:
        return []
    found, old = [], app.clock() - entry["at"] + SWAP_SLACK
    for row in clientmod.as_list(history_rows):
        ident, age = row.get("downloadId"), downloads.seconds_since(app, row.get("date"))
        if (str(row.get("eventType") or "").lower() != "grabbed" or age is None
                or age > old or not isinstance(ident, str) or not ident.strip()):
            continue                    # no grab, or one from before the replacement
        data = row.get("data") if isinstance(row.get("data"), dict) else {}
        if (entry["guid"] and data.get("guid") == entry["guid"]) or (
                entry["hash"] and entry["hash"] in (
                    ident.upper(), str(data.get("torrentInfoHash") or "").upper())) or (
                _name(row.get("sourceTitle")) == entry["name"]):
            found.append(row)
            entry["words"].add(_word(ident))
            kept[(room, "word", _word(ident))] = entry["at"]
    entry["learned"] = entry["learned"] or bool(found)
    return sorted(found, key=lambda row: str(row.get("date")), reverse=True)


def _mine(entry, view):
    """The rows under a status' "downloads" that are the replacement."""
    return [row for row in view.get("downloads") or [] if isinstance(row, dict) and (
        row.get("download") in entry["words"]
        or (row.get("release") or "").lower() == entry["name"])]


def _stands(app, room, title, entry, view, read, rows):
    """(where the replacement stands, what its history says it ended as,
    its rows under "downloads", the status) for one look. "stuck" or "on
    its way" by its rows in the status (`view`); without one, by what the
    title's whole history (`rows()`) says became of its grab: "in" for
    imported, "gone" for any other end; with neither, "not listed yet"
    while the grab is fresh and "missing" after that, which one look
    alone does not make "gone" (waited). The status is read once more
    (`read()`) when the history has just told which download it is: its
    note then knows the replacement too."""
    mine, end, grabs = _mine(entry, view), None, None
    if not mine or not entry["learned"]:
        known, history = set(entry["words"]), rows()
        grabs = learn_replacement(app, room, title, history)
        if not mine and entry["words"] - known:
            view = read()
            mine = _mine(entry, view)
    if mine:
        stuck = any(row.get("state") == "stuck" for row in mine)
        return "stuck" if stuck else "on its way", None, mine, view
    if grabs:
        ident, date = grabs[0]["downloadId"].upper(), grabs[0].get("date")
        end = arrbefore.ended(history).get((ident, str(date)))
        stops, age = arrbefore.stopped_words(app, room), downloads.seconds_since(app, date)
        since = stops.get(_word(ident)) if isinstance(stops, dict) else None
        if end is None and since is not None and age is not None and since <= age:
            end = "stopped"             # by an errand of the butler, after that grab
    if end:
        return "in" if end == "imported" else "gone", end, mine, view
    fresh = app.clock() - entry["at"] < SWAP_FRESH
    return "not listed yet" if fresh else "missing", None, mine, view


def _moved(entry, mine, now):
    """Note whether the replacement's rows have changed since the last
    look: what only drifts is no change (core/tallymark.py)."""
    mark = tally.mark_of({"downloads": mine})[0]
    if mark != entry["mark"]:
        entry.update(mark=mark, moved=now, since=now, same=0)


def _standing(entry, mine, now):
    """What a check that ends with the replacement on its way found:
    "given up" when three checks in a row found its rows unchanged, "not
    moving" when this one did (for as long as the tally's patience with
    its state, counted from the last change or the last such check), else
    "on its way"."""
    with _LOCK:
        if entry["same"] >= tally.SAME:
            return "given up"
        quiet = max(tally.QUIET.get(row.get("state"), SWAP_QUIET) for row in mine)
        if now - entry["moved"] < quiet:
            return "on its way"
        entry["same"], entry["moved"] = entry["same"] + 1, now
        return "given up" if entry["same"] >= tally.SAME else "not moving"


def _has_file(view):
    """True while the title of a status still has a file the replacement
    can take the place of: a film by its state, a part of a series by how
    many of its episodes have theirs."""
    have = view.get("have")
    return have > 0 if type(have) is int else view.get("state") == "have"


def waited(ctx, room, title, read, rows, again, minutes=None):
    """The answer of a title's wait while a replacement the butler grabbed
    is on its way for it; None when there is none (the fetch's own wait
    then runs): none was grabbed in the last hours, the title no longer
    has the file it was to replace, or its fetch was begun anew since.
    The status (`read()`) is looked at every SWAP_POLL seconds until the
    replacement is in, stuck or gone, or the check's time is over
    (SWAP_CHECK, or `minutes`); `rows()` gives the title's whole history.
    "replacement" says where it stands, and the "check" block counts
    nothing for a fetch ("counted": false): none is made for it. A look
    the room does not answer is passed over once one has got through.
    Once it is told as in or gone, the title's wait is its fetch's again."""
    app, kept = ctx.app, _replaced(ctx.app)
    entry, started = kept.get((room, "of", title)), app.clock()
    if not isinstance(entry, dict) or not 0 <= started - entry["at"] < REPLACED_KEPT:
        return None
    fetch = app.tally.peek(room, title)
    if fetch is not None and fetch.begun > entry["at"] + SWAP_ANEW:
        kept.pop((room, "of", title), None)
        return None
    gone = getattr(ctx, "gone", None) or (lambda: False)
    limit = SWAP_CHECK if minutes is None else 60.0 * minutes
    view, state, end, mine, missing, seen = None, "", None, [], 0, True
    while True:
        try:
            fresh = read()
            if not _has_file(fresh):    # nothing is there to replace any more
                kept.pop((room, "of", title), None)
                return None
            state, end, mine, view = _stands(app, room, title, entry, fresh, read, rows)
            seen = True
        except Refused as refused:
            if view is None or refused.error not in tally.TRANSIENT:
                raise
            seen = False                # the room did not answer this once
        now = app.clock()
        if seen and state == "on its way":
            _moved(entry, mine, now)
        if seen:
            missing = missing + 1 if state == "missing" else 0
        if missing >= 2:                # two looks in a row, a poll apart
            state = "gone"
        left = started + limit - now
        if state in ("in", "stuck", "gone") or (
                state == "on its way" and entry["same"] >= tally.SAME):
            break
        if left <= 0 and (state != "missing" or not seen):
            break
        app.sleep(SWAP_POLL if state == "missing" else min(SWAP_POLL, left))
        if gone():
            raise Refused("gone", tally.GONE, 499)
    if state in ("in", "gone"):
        kept.pop((room, "of", title), None)
    said = _standing(entry, mine, now) if seen and state == "on its way" else state
    state = {"missing": "not listed yet"}.get(state, state)
    verdict, text = SWAP_SAYS[said if seen else "unseen"]
    check = {"verdict": verdict, "waited": tally.span(now - started), "counted": False,
             "what_now": text % {
                 "again": again, "room": room, "ago": tally.span(now - entry["at"]),
                 "still": tally.span(now - entry["since"]),
                 "end": SWAP_ENDS.get(end, SWAP_ENDS[None])}}
    if seen and said in ("not moving", "given up"):
        state, check["same"] = "not moving", "%d of %d" % (entry["same"], tally.SAME)
    if state == "gone" and end:
        check["ended"] = end
    view.update(replacement=state, waited_seconds=int(now - started), check=check)
    return view


def is_replacement(app, room, views):
    """True when one of a status' download rows is a release the butler
    itself grabbed as a replacement within the last hours: told by its
    download's word where the butler knows that (note_replacement,
    learn_replacement), or by its name, as the row shows it."""
    kept, now = _replaced(app), app.clock()

    def known(key):
        at = kept.get(key)
        return type(at) in (int, float) and 0 <= now - at < REPLACED_KEPT
    return any(known((room, "word", view.get("download")))
               or known((room, (view.get("release") or "").lower()))
               for view in views if isinstance(view, dict))


def leftover(app, room, views, rows=()):
    """The note for a title that has its files while a download of it is
    still in the room's list: the replacement that was asked for, or (when
    the butler knows of none) what else it can be. `rows` are the store's
    own rows behind `views`: a stuck replacement is "downloaded and not
    put in" only when one of them is through (finished), else it failed."""
    if not is_replacement(app, room, views):
        return LEFTOVER % {"room": room}
    stuck = [row for row in rows if queue_state(row) == "stuck"]
    if finished(stuck):
        return SWAP_STUCK % {"room": room}
    if stuck or any(view.get("state") == "stuck" for view in views):
        return SWAP_FAILED % {"room": room}
    return SWAPPING % {"room": room}


def _torrent_through(app, row):
    """True when the torrent client holds the row's torrent with every
    file there: it seeds, has stopped after that, or waits for its turn
    to upload (the client calls that "queued", as it calls one that waits
    to download). A client that cannot be asked says nothing."""
    try:
        seen = torrents.lookup(app, str(row.get("downloadId") or ""))
    except Refused:
        return False
    if not seen:
        return False
    return seen.get("state") in ("seeding", "done") or (
        seen.get("state") == "queued" and seen.get("percent") == 100)


def soon(app, rows):
    """True when one of a title's queue rows is a download the store does
    not call finished yet while its download client says it is through
    (the store's list is a minute behind): the files of an import by hand
    cannot be listed yet, and will be in a minute."""
    def through(row):
        if queue_state(row) not in ("queued", "downloading"):
            return False
        if str(row.get("protocol") or "").lower() == "torrent":
            return _torrent_through(app, row)
        return queue_view(row, app=app).get("state") == "importing"
    return any(through(row) for row in rows)
