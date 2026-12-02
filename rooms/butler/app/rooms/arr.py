# rooms/butler/app/rooms/arr.py — what the three stores share (movies:
# Radarr, series: Sonarr, music: Lidarr; the same family of program, so the
# same queue, history, release and command shapes): a Store names the room,
# its API prefix and its key, and the functions below read a download's
# state, list and grab releases, drop a stuck download and wait. (A store's
# list of downloads, and the state of one row, are rooms/arrqueue.py; its
# names are passed on from here.)
#
# The states an errand reports, the same words in every store:
#   have         the file is in the library
#   importing    downloaded, the store is moving it into the library
#   downloading  on its way (percent, time left)
#   queued       accepted by the download client, not started (a "note"
#                says when the Usenet client is holding it back)
#   getting_info a torrent whose description (what it holds, how big it is)
#                the client has not been given by anyone yet; without it
#                nothing can be downloaded
#   paused       the client paused it (the house pauses downloads when the
#                disk is low)
#   waiting      a torrent the store holds back for an hour in case a
#                Usenet release appears (the house's delay rule)
#   grabbed      a release was picked less than a minute ago; the store
#                lists its download within that minute. After the minute
#                the download client's own word decides, and never after
#                the butler's own stop: then nothing is on its way
#   searching    the store is searching the indexers right now
#   stuck        the download failed, stalled or cannot be imported: the
#                reasons are in "problems"; `retry` drops it and searches
#                again
#   wanted       nothing found yet, nothing on its way; the store keeps
#                looking by itself
#   partly       (series, music, books) some of it is there, the rest is
#                wanted and nothing is on its way
#   not_released (movies) not out yet; the store waits for the release
#   not_wanted   the store has the title but does not look for it: it was
#                unwanted, or its file was deleted (the Watch room's delete
#                and the store's own page both unwant a title); `add` wants
#                it again
# A release's download address never leaves the butler (it can hold an
# indexer's key): a release list carries handles (core/handles.py).
#
# A store's own list of downloads is not a sure witness. It is rebuilt from
# the download clients about once a minute, and when one look at a client
# fails (the client restarts, or is slow for a moment) that client's
# downloads are gone from the list until the next look succeeds. A title
# then seems to have nothing on its way, and grabbing another release makes
# a second download of the same thing. So when the history shows a grab
# without an outcome and the list does not have it, elsewhere() asks the
# download client itself and the status says what the client says
# (rooms/downloads.py, which also knows the disk's room and how a download
# is stopped; its functions are used here under this module's name). For
# the same reason grab() refuses while a download of that title is in the
# list.

from core import client as clientmod
from core import shape, tally, ways
from core.opkit import Refused

from rooms import arrbefore, arrparts, downloads
from rooms.arrdatabase import ask_database  # the stores ask through here
from rooms.arrparts import (BLOCK_HELP, NOTHING_OFFERED, SAYS,
                            download_words, dropped, holds, not_taken, over_hint, over_note,
                            posted_days, profile_id, profiles, released,
                            root_folder, same_download, takeable, unfinished)
from rooms.arrqueue import (asker, overall, problems, queue_details,
                            queue_page, queue_state, queue_view, queue_views, settle)
from rooms.clientparts import (VIA, meaning, named,
                               other_way, said)   # a store's own words, without addresses
from rooms.downloads import (LOOKUPS, disk_note, elsewhere,
                             free_space, gone, paused_hint, seconds_since,
                             space, stop, usenet_state)
from rooms.arrswap import (SOON, is_replacement, learn_replacement,
                           leftover, note_replacement, soon, waited)
from rooms.leftovers import OLD_COPY_HELP, after, old_copies, seeding, swept

SETTLE = ("wanted", "partly")           # "searching" right after a search was started
WAIT_MAX = tally.MINUTES_MAX            # the longest check a caller may ask for
RELEASE_TIMEOUT = 200.0
RELEASES_SHOWN = 25
NOT_WANTED = ("The %s room has this but does not look for it: it was "
              "unwanted, or its file was deleted (in the %s room or in the "
              "room's own page), which unwants it. `butler %s.add` wants it "
              "again.")
EVENTS = {
    "grabbed": "grabbed",
    "downloadfolderimported": "imported", "moviefolderimported": "imported",
    "seriesfolderimported": "imported", "trackfileimported": "imported",
    "downloadimported": "imported", "albumimportincomplete": "import incomplete",
    "downloadfailed": "failed", "downloadignored": "ignored",
    "moviefiledeleted": "file deleted", "episodefiledeleted": "file deleted",
    "trackfiledeleted": "file deleted", "downloadstalled": "stalled",
    "downloadrequeued": "queued again",
}


class Store:
    """One store: the room's name, its API prefix, the name of its key in
    the environment and the quality profile the house uses."""

    def __init__(self, room, api, key, profile):
        self.room = room
        self.api = api
        self.key = key
        self.profile = profile

    def client(self, app):
        return app.client(self.room, lambda: clientmod.Client(
            app, self.room, clientmod.KeyHeader("X-Api-Key", self.key)))

    def get(self, app, path, params=None, timeout=30.0):
        return self.client(app).get(self.api + path, params, timeout=timeout)

    def post(self, app, path, data=None, timeout=30.0):
        return self.client(app).post(self.api + path, data, timeout=timeout)

    def put(self, app, path, data=None, params=None, timeout=30.0):
        return self.client(app).put(self.api + path, data, params,
                                    timeout=timeout)

    def delete(self, app, path, params=None, also=()):
        return self.client(app).delete(self.api + path, params, also=also)

    def one(self, app, path, what):
        """GET one object; a 404 is the refusal "no such <what>"."""
        answer = self.client(app).request("GET", self.api + path, also=(404,))
        if answer.status == 404:
            raise Refused("unknown", "The %s room has no such %s; `butler "
                          "%s.list` shows what it has." % (self.room, what,
                                                           self.room), 404)
        found = clientmod.as_dict(self.client(app).value(answer))
        if type(found.get("id")) is not int:    # no object of the room's: every errand reads its id
            raise clientmod.refusal("bad_answer", self.room)
        return found


# -- history and commands -----------------------------------------------------------

def history_view(rows, cap=6, known=None):
    """The newest `cap` events as an errand shows them. An event names its
    download by a short word and, when its grab is among `rows` (or
    `known`: more rows of the same title), the day the release was
    posted (rooms/arrparts.py). A download that was taken out on purpose
    is "dropped", not "failed"; a deleted file is named by its own name,
    never by the folders the room keeps it in."""
    rows = sorted(clientmod.as_list(rows), key=lambda r: str(r.get("date")),
                  reverse=True)
    posted = posted_days(rows if known is None else clientmod.as_list(known))
    ended = arrbefore.ended(rows if known is None else known)
    events = []
    for row in rows[:cap]:
        kind = str(row.get("eventType") or "").lower()
        event = {"when": shape.moment(row.get("date")),
                 "what": "dropped" if dropped(row)
                 else EVENTS.get(kind, shape.clean(kind, 40)),
                 "release": released(row)}
        event.update(download_words(row, posted))
        if kind == "grabbed":           # what became of it, where the history says
            event["ended"] = ended.get((str(row.get("downloadId") or "").upper(),
                                        str(row.get("date"))))
        data = row.get("data") if isinstance(row.get("data"), dict) else {}
        if EVENTS.get(kind) == "failed":
            event["why"] = meaning(said(data.get("message"), 240))
        events.append({k: v for k, v in event.items() if v is not None})
    return events


PROFILES_FOR = 300.0                    # a store's profile names are read this often at most
PROFILES_MISS = 15.0                    # ... and sooner for a profile they do not name yet


def profile_name(store, app, ident):
    """The name of the quality profile a title has (`ident`, as its store
    numbers them), for a status: the second look after a `set`, or after
    an `add` with a profile, is then a plain look. None when the store does
    not say. The names are read at most once in five minutes: a wait asks for
    a status every 15 seconds. A profile they do not name was made since: for
    that one they are read again, or a set to a new profile would show no
    profile at all."""
    kept = app.client("arr-profiles", dict)
    at, names = kept.get(store.room, (None, {}))
    good_for = PROFILES_FOR if ident in names else PROFILES_MISS
    if at is None or not 0 <= app.clock() - at < good_for:
        try:
            names = dict(arrparts.profiles(store, app))
        except Refused:
            return None
        kept[store.room] = (app.clock(), names)
    return names.get(ident)


def searching(store, app, match):
    """True when a command for which match(name, body) holds is queued or
    running in the store."""
    for row in clientmod.as_list(store.get(app, "/command")):
        if str(row.get("status") or "").lower() not in ("queued", "started"):
            continue
        body = row.get("body") if isinstance(row.get("body"), dict) else {}
        if match(str(row.get("name") or ""), body):
            return True
    return False


def command(store, app, body):
    """Start a command; its id. A search waits until the store has dropped
    what the butler ended of that title in a download client, and starts
    then whatever the store lists (rooms/arrqueue.py: settle)."""
    if str(body.get("name") or "").endswith("Search"):
        settle(store, app, body)
    return clientmod.as_dict(store.post(app, "/command", body)).get("id")


# -- releases -----------------------------------------------------------------------

def release_view(app, room, row, mark=None, before=None):
    """One release row as an errand shows it. `before` (rooms/arrbefore.py:
    grabs) marks the row that is the very download its title had before."""
    was = arrbefore.of(row, before)
    payload = {"guid": row.get("guid"), "indexerId": row.get("indexerId"),
               "size": shape.whole(row.get("size")),
               "via": shape.clean(row.get("protocol"), 20),
               "title": shape.name(row.get("title"), 160),
               "hash": row.get("infoHash"),    # a torrent's own id: it stays here
               "seeders": shape.whole(row.get("seeders"))}
    if mark:
        payload["mark"] = dict(mark)
    if was:
        payload["before"] = dict(was)
    if arrparts.apart(row):             # no offer of this title: never grabbed
        payload["apart"] = arrparts.apart(row)
    handle = app.handles.put(room, payload)
    rejected = bool(row.get("rejected"))
    view = {"release": handle, "title": shape.name(row.get("title"), 160),
            "size": shape.size(row.get("size")),
            "from": shape.clean(row.get("indexer"), 60),
            "via": shape.clean(row.get("protocol"), 20),
            "age_days": shape.whole(row.get("age")),
            "quality": shape.clean(shape.field(row, "quality", "quality", "name"), 40),
            "score": shape.whole(row.get("customFormatScore")),
            "ok": not rejected, "grabbed_before": was}
    if str(row.get("protocol") or "").lower() == "torrent":
        view["seeders"] = shape.whole(row.get("seeders"))
    if rejected:
        view["why_not"] = [shape.clean(line, 200) for line in
                           (row.get("rejections") or []) if isinstance(line, str)][:3]
    return {key: value for key, value in view.items() if value is not None}


# One way only. An add starts the store's own search, which takes Usenet
# first, and a release list mixes both ways. So for a user who wants a
# title "by torrent only" (or by Usenet only), an add with "search": false
# wants the title and searches nothing, and a release list with "via"
# shows one way's rows for a grab.
BEFORE_HELP = arrbefore.HELP
VIA_HELP = ("via: usenet or torrent, to list only the rows of that way (for "
            "a user who wants one way only: `%(room)s.add` with "
            "\"search\": false, this list, then `%(room)s.grab`).")
NO_SEARCH_HELP = ("search: false wants it without the room's own search, "
                  "which would take a Usenet release first: for a user "
                  "who names the way. `%(room)s.releases` with \"via\" then "
                  "lists that way's rows and `%(room)s.grab` takes one. The "
                  "room still takes a newly posted release by itself.")
NOT_SEARCHED = ("Nothing was searched, as asked. `butler %(room)s.releases` "
                "(with \"via\": \"torrent\" or \"usenet\" for one way) shows "
                "what the indexers offer and `%(room)s.grab` takes a row; "
                "`butler %(room)s.retry` starts the room's own search after "
                "all. By itself the room only takes a release that is newly "
                "posted.")


class Rows(list):
    """The rows of one search; `others` counts those `via` left out."""
    others = 0


def release_rows(store, app, params, via=None):
    """The rows of a live search as the store gave them, the store's own
    choice first, the ones it would refuse behind them, then the ones
    whose names it could not read, and last the ones it matched to another
    title (rooms/arrparts.py: apart). `via` ("usenet", "torrent") keeps
    the rows of that way only, and the list says how many it left out."""
    every = [row for row in clientmod.as_list(
        store.get(app, "/release", params, timeout=RELEASE_TIMEOUT))
        if isinstance(row.get("guid"), str) and type(row.get("indexerId")) is int]
    rows = Rows(row for row in every
                if via in (None, str(row.get("protocol") or "").lower()))
    rows.others = len(every) - len(rows)
    rows.sort(key=lambda row: (bool(row.get("rejected")), arrparts.apart(row),
                               shape.whole(row.get("releaseWeight"), 10 ** 6)))
    return rows


def offered(store, app, out, rows, via=None):
    """Add to a release answer what every one carries: how many rows the
    search found (`rows`: release_rows(), or a count), the disk's room, and
    the note for none: with `via`, one that tells no row of that way from
    no row at all."""
    found = len(rows) if isinstance(rows, list) else rows
    out["found"] = found
    free = free_space(store, app)
    if free is not None:
        out["disk_free"] = shape.disk(free)
    others = getattr(rows, "others", 0)
    if not found and via and others:    # no row of that way is not no row at all
        out["note"] = other_way(via, others)
    elif not found:
        out["note"] = NOTHING_OFFERED % {"room": store.room,
                                         "way": ways.after("", store.room)}
    return out


def releases(store, app, params, mark=None, fetch=None, kind="", via=None,
             history=None):
    """What the indexers offer for one title, the store's own choice
    first, the ones it would refuse last. `mark` (which title the search
    was for) is kept with every handle, so the grab can look at that title
    again before it downloads. `fetch` is the title's name in the tally
    when a grab of a row would be one more try for it: the answer then
    says so when no try is made any more (rooms/arrparts.py: over_note).
    `via`: one way's rows only (release_rows). `history`: the title's
    history rows, to mark a row it had before (rooms/arrbefore.py)."""
    rows = release_rows(store, app, params, via)
    before = arrbefore.grabs(history)
    shown = [release_view(app, store.room, row, mark, before)
             for row in rows[:RELEASES_SHOWN]]
    out = arrbefore.noted(arrparts.cut_note(offered(
        store, app, {"releases": shown}, rows, via), rows, len(shown)), shown)
    return over_note(app, store.room, fetch, out, kind=kind) if fetch else out


HAVE_IT = ("That is in the library already. A grab fetches what is missing "
           "and never replaces a file; the room's `replace` errand does that "
           "on purpose, behind a second look (`butler help`).")


def have_it():
    """The refusal of a grab for something the library has."""
    return Refused("have", HAVE_IT, 409)


SEARCH_RUNS = ("The %s room is searching for this right now and may take a "
               "release by itself within a minute or two: a grab now could "
               "fetch the same thing a second time. `butler %s.wait` follows "
               "the search (it comes back when something is on its way, or "
               "when the search has found nothing): grab then, if it took "
               "nothing.")


def no_search(store, app, match):
    """Refused while a search for which match(name, body) holds is queued
    or running in the store. The room lists a release its search takes
    about a minute late, so a grab by hand in that minute would make a
    second download of the same thing."""
    if searching(store, app, match):
        raise Refused("busy", SEARCH_RUNS % (store.room, store.room), 409)


def on_its_way(what, room):
    """The refusal of a grab for a title that has a download in the list."""
    return Refused("busy", "A download of this %s is in the list already (on "
                   "its way, or stuck there). Follow it with `butler %s.wait`; "
                   "`butler %s.stop` ends it first when another release is "
                   "wanted." % (what, room, room), 409)


def grab(store, app, handle, check=None, ident=None, key=None, swap=False):
    """Hand the release behind `handle` to the download client. `check`
    is called with the handle's mark first and refuses (have_it) when the
    title has its file already: a release picked by hand would otherwise
    replace a file of the library whenever the store rates it higher; it
    also refuses (on_its_way) a second download of the same thing. With
    `ident` (the "id" the caller gave) the mark's `key` must name the same
    title. A release the disk cannot hold is refused; one that will be
    tight carries a "warning". A release the room could not read or
    matched to another title, and a torrent the torrent client holds
    already, are refused before anything is sent, and a release the room
    could not hand to a client is a refusal that says so
    (rooms/arrparts.py). `swap` says the grab replaces a file that is
    there (the key the title's wait follows it by, or True): the status
    then knows its download for the replacement it is."""
    payload = app.handles.get(store.room, handle)
    mark = payload.get("mark") or {}
    if ident is not None and key and mark.get(key) != ident:
        raise Refused("other_title", "That release was listed for another "
                      "title of the %s room, not for this id; list the "
                      "releases of this one again." % store.room, 409)
    takeable(store, payload)            # a name the room could not read, another title
    if check is not None:
        check(mark)
    warning = space(store, app, payload.get("size"), payload.get("via"))
    held = holds(app, payload)
    if held:
        raise Refused("held", arrparts.HELD % (held, store.room), 409)
    answer = store.client(app).request(
        "POST", store.api + "/release",
        data={"guid": payload.get("guid"), "indexerId": payload.get("indexerId")},
        timeout=120.0, also=(404, 500, 502, 503))
    if answer.status == 404:
        raise Refused("stale_handle", "The %s room has forgotten that "
                      "release (it keeps a search for half an hour); list "
                      "the releases again." % store.room, 404)
    if answer.status >= 500:
        raise not_taken(store, app, payload, answer)
    if swap:
        note_replacement(app, store.room, payload, swap)
    out = {"grabbed": True}
    warning = " ".join(part for part in (warning, arrbefore.unshared(
        store.room, payload), arrbefore.taken(payload)) if part)
    if warning:
        out["warning"] = warning
    return out


def drop(store, app, row, again=True):
    """Take a download (its queue row) out of the queue and the client and
    blocklist its release; the store then searches again by itself, unless
    `again` is false (for something that is no longer wanted). The lines
    for "did": the drop, and what the download client still held of it
    afterwards (rooms/leftovers.py: swept)."""
    store.delete(app, "/queue/%d" % row["id"],
                 {"removeFromClient": "true", "blocklist": "true",
                  "skipRedownload": "false" if again else "true",
                  "changeCategory": "false"}, also=(404,))
    return ["dropped and blocklisted: %s" % (
        named(row.get("title"), 120) or "a download")] + swept(app, row)


# -- a grab that is lost --------------------------------------------------------------

TOOK_NOTHING = (
    "A release grabbed at %(when)s is no longer in the download client and "
    "never arrived (it was removed there, or lost), and the search a retry "
    "started %(ago)s ago took nothing in its place. `butler %(room)s."
    "releases` for this id shows what the indexers offer and why the room "
    "takes none of it; a row with \"ok\": true can be taken with `butler "
    "%(room)s.grab`. A further retry only repeats that search.")


def lost_hint(app, room, keys, lost, history_rows, then):
    """The hint of a wanted title whose newest grab is lost (`lost`), in
    front of `then`, the room's own hint for what is wanted. `keys` are
    the tally's names of its fetch. When a retry was made since that grab
    and its search is over, the retry is no longer what the hint names: it
    took nothing, the wait says not to do the same again, and what the
    indexers offer is the way on."""
    grabs = [seconds_since(app, row.get("date"))
             for row in clientmod.as_list(history_rows)
             if str(row.get("eventType") or "").lower() == "grabbed"]
    age = min((one for one in grabs if one is not None), default=None)
    tried = [app.clock() - when for key in keys
             for fetch in [app.tally.peek(room, key)] if fetch is not None
             for when, what in fetch.log if what == "retry"]
    if age is not None and tried and min(tried) < age:
        return TOOK_NOTHING % {"when": lost[0].get("grabbed") or "some time",
                               "ago": tally.span(min(tried)), "room": room}
    return "%s %s" % (downloads.lost_hint(lost, room), then)


# -- after a search was started ------------------------------------------------------

def searched(view):
    """A status read right after a search was started: "wanted" and
    "partly" are "searching" then."""
    if view.get("state") in SETTLE:
        view["state"] = "searching"
        view.pop("hint", None)
    return view


def unsearched(view, room):
    """A status read right after an add that searched nothing on purpose
    ("search": false): "wanted" and "partly" say how a release is picked."""
    if view.get("state") in SETTLE:
        view["hint"] = NOT_SEARCHED % {"room": room}
    return view


def poll(app, read, every, at_most):
    """read() every `every` seconds until it gives something or `at_most`
    seconds are over; what it gave last. A room loads a new title's
    episodes or albums in the background, a moment after the add."""
    started = app.clock()
    while True:
        found = read()
        if found or app.clock() - started >= at_most:
            return found
        app.sleep(every)


# -- following a fetch (the stores' sentences for a check: rooms/arrparts.py) --------

def follow(ctx, key, read, again, kind, minutes=None, budget=tally.BUDGET,
           ways=None):
    """One check of a title's fetch: the schedule, the patience per state
    and the budget are the tally's (core/tally.py), the sentences above
    the stores' own. `key` names the fetch ("movie:12"), `again` is the
    command that waits once more, `kind` what is fetched (core/ways.py),
    `ways` the keys its way is asked by (core/tallyway.py)."""
    return tally.wait(ctx, key, read, again, minutes=minutes, kind=kind,
                      budget=budget, says=SAYS, ways=ways)
