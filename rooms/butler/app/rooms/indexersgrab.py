# rooms/butler/app/rooms/indexersgrab.py — indexers.grab (rooms/indexers.py
# puts OPS into the room's list): a release picked from indexers.search is
# handed to a download client and found there. From then on it is followed
# like any other fetch (core/tally.py) until it lies in the library or has
# failed: that is indexers.wait, rooms/indexerswait.py, whose errand goes
# out with this one.
#
# Two roads. Manga from Usenet goes one: the client "SABnzbd", the
# Usenet client under the category manga, which unpacks into the manga
# library that the Read room shows. Everything else that may be grabbed
# goes into the library's inbox, the folder the Files room shows: a Usenet
# post through the client "SABnzbd inbox", a torrent through "qBittorrent".
# The user connects all three in the indexers room's own page, under these
# names and categories. Every grab names its client, by the id the room
# gave it: left to itself the room takes its first one, and another one
# while it holds that one for failing, so a release could land where its
# note does not say. Of a
# download client's entry in the room only its id, name, protocol, switch
# and category are read: the entry holds the client's key or password.
#
# Refused before anything is sent: a release its indexer lists as a
# program or a game (the house fetches things to watch, hear and read); a
# film, a series, music or a book without "inbox": true (their own rooms
# fetch those and keep track of them; the inbox is for what such a room
# cannot bring); a torrent nobody has; a release the disk cannot hold.
#
# A torrent's hash and its magnet link never leave: a torrent goes out
# under the handle torrents.list gives it, a Usenet job under the one of
# usenet.queue. A torrent's fetch is named by a fingerprint of its hash,
# which the tally's file keeps: a restart of the butler forgets neither
# what kind of thing it is nor what was tried for it.
#
# The room can fail at a grab without a word of use (it answers HTTP 500):
# as a rule its indexer did not give the file just then, behind a guard
# page or a time limit, and a minute later the same grab works. The bare
# answer says neither whether anything reached the download client nor
# whether one more call is worth it. So after such an
# answer the client is looked at like after any grab: a download that came all
# the same is followed as grabbed, and when none came the refusal says so (of
# this grab: what the client held before, it holds still), and says that the
# same grab is worth one more call.

import threading

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused

from rooms import clientparts, indexerswait
from rooms import indexerswords as words
from rooms import torrentsasked, torrentsnames
from rooms import torrentsparts as torrents
from rooms import usenetparts as jobs
from rooms.indexerswait import (FOLLOW, FOLLOW_TORRENT, INBOX, KIND, MANGA,
                                ROOM)

API = "/api/v1"
# the house's own download clients in the room, by protocol and category:
# the names and categories the user gives them when connecting them in the
# indexers room's own page
CLIENTS = {("usenet", MANGA): "SABnzbd", ("usenet", INBOX): "SABnzbd inbox",
           ("torrent", INBOX): "qBittorrent"}
# what a release is (rooms/indexers.py: kind_of) -> the room that fetches such a thing
STORES = {"film": "movies", "series": "series", "music": "music", "book": "books"}
# The house pauses downloads below this much free space, in GB, by protocol
# (core/shape.py: the Usenet client's line and the torrents room's disk
# guard, SPIELHAUS_DISK_LOW_GB).
LOW_GB = {"usenet": shape.USENET_LOW_GB, "torrent": shape.DISK_LOW_GB}
BECAME = 500                            # releases whose torrent is remembered
ROWS = 8                                # search rows the tally's file keeps for one torrent
_LOCK = threading.Lock()


def client(app):
    """The indexers room's client; rooms/indexers.py uses the same one."""
    return app.client(ROOM, lambda: clientparts.Client(
        app, ROOM, clientmod.KeyHeader("X-Api-Key", "INDEXERS_API_KEY")))


def release_of(guid, indexer):
    """The name one row of a search goes by here: a fingerprint of the id
    its indexer gives it, never that id."""
    return tally.fingerprint([guid, indexer])[:12]


def torrent_of(app, guid, indexer, named):
    """The hash of the torrent a search row is, lower case: the one its
    indexer names (`named`), else the one an earlier grab of this row
    became; None when neither is known. It stays in the butler."""
    if isinstance(named, str) and torrents.HASH.fullmatch(named):
        return named.lower()
    return _became(app).get(release_of(guid, indexer))


def fetch_of(app, release):
    """The tally's name for the torrent's fetch that a grab of the search
    row `release` (release_of) became, as the tally's file remembers it;
    None when no grab of that row is remembered. The tally's file keeps it
    across a restart of the butler, so a row whose indexer names no hash
    still has its mark and a torrent that has not arrived is not grabbed
    again blind."""
    for key in app.tally.keys(ROOM, "torrent:"):
        fetch = app.tally.peek(ROOM, key)
        if fetch is not None and release in fetch.releases:
            return key
    return None


def _tie(app, key, release):
    """Write down with the torrent's fetch `key` that a grab of the search
    row `release` became it (the newest ROWS rows of it are kept)."""
    with app.tally.lock:
        fetch = app.tally.peek(ROOM, key)
        if fetch is None or release in fetch.releases:
            return
        fetch.releases = (fetch.releases + [release])[-ROWS:]
    app.tally.save()


def key_of(app, guid, indexer, via, known):
    """The tally's name for the fetch a row's grab is: a torrent's by its
    hash (`known`), else by what an earlier grab of the row became (None
    while neither is known), a post's by the row."""
    if via == "torrent":
        return torrents.fetch_key(known) if known else fetch_of(
            app, release_of(guid, indexer))
    return "grab:" + release_of(guid, indexer)


def before(app, key):
    """What the tally knows of an earlier fetch under `key` (key_of), as
    a search row shows it: {"grabbed_before": how long ago it was last
    tried, "ended": how that went}; {} for one that was never tried. How it
    went is what a check or the butler itself saw of its end (it arrived,
    stalled, ...). Without that, a fetch the butler ended (a cancel) did
    not arrive, and one it still follows is only that: nobody has seen it
    arrive or fail, so it is not called "not arrived"."""
    past = app.tally.peek(ROOM, key) if key else None
    # a reannounce is a try of the fetch and no grab: it does not make a row
    # say it was grabbed a minute ago
    grabs = [when for when, what in past.log
             if not torrentsasked.a_step(what)] if past is not None else []
    if not grabs:
        return {}
    return {"grabbed_before": tally.span(app.clock() - grabs[-1]) + " ago",
            "ended": words.ENDED.get(past.verdict) or (
                words.FOLLOWED if past.followed else words.NOT_ARRIVED)}


def _named(app, via, category):
    """The id the indexers room gave the house's own client of one
    protocol and category. Refused when the room has no such client, when
    it is switched off, or when it saves under another category: the
    release would land where no room shows it. Only the five fields named
    at the top are read."""
    wanted = CLIENTS[(via, category)]
    for row in clientmod.as_list(client(app).get(API + "/downloadclient")):
        if row.get("name") != wanted or type(row.get("id")) is not int:
            continue
        saves = [field.get("value") for field in clientmod.as_list(row.get("fields"))
                 if field.get("name") == "category"]
        if (row.get("enable") is True and saves == [category]
                and str(row.get("protocol") or "").lower() == via):
            return row["id"]
        break
    raise Refused("not_set_up", words.NO_CLIENT % (wanted, category), 503)


def _fits(app, size, via):
    """Refuse a release the disk cannot hold, as the stores do
    (rooms/downloads.py: space); the sentence for "warning" when it will
    be tight, else None. A download needs about twice its size at its end
    (a Usenet post while it is unpacked, a torrent while the client copies
    it into the inbox). Nothing is said when the release's size or the
    free space is not known."""
    size = shape.whole(size)
    if not size or size <= 0:
        return None
    try:
        free = torrents.free(app) if via == "torrent" else jobs.free(
            clientmod.as_dict(jobs.call(app, "queue", limit="1").get("queue")))
    except Refused:
        return None
    if free is None:
        return None
    low_gb = LOW_GB.get(via, shape.PAUSE_LOW_GB)
    low = low_gb * 1024 ** 3
    if size + low > free:
        raise Refused("no_space", words.NO_SPACE
                      % (shape.size(size), shape.disk(free), low_gb), 409)
    if 2 * size + low > free:
        return words.TIGHT % (shape.disk(free), shape.size(size), words.TWICE[via])
    return None


def _begun(app, key, again, kind, ident):
    """Put a grab that was sent into the tally. The same release grabbed
    once more within two hours is a try of the same fetch (True); anything
    else begins one, and what fails from now on counts."""
    past = app.tally.peek(ROOM, key)
    if past is not None and app.clock() - past.looked < tally.RECENT:
        app.tally.act(ROOM, key, "grabbed again", again, kind)
        return True
    app.tally.begin(ROOM, key, again, kind, {"state": "queued"}, jobs.failed(ident))
    return False


def _send(app, payload, named, via):
    """Hand one release of a search to the download client `named` by its
    id in the room. Nothing else of the release is sent back to the room:
    its address stays there. None when the room took it; when the room
    failed at it (HTTP 500), its own word for that, "" for none: the
    caller looks at the download client all the same."""
    data = {"guid": payload["guid"], "indexerId": payload["indexerId"],
            "downloadClientId": named}
    answer = client(app).request("POST", API + "/search", data=data,
                                 timeout=120.0, also=(404, 409, 500))
    if answer.status == 404:
        raise Refused("stale_handle", words.STALE_RESULT, 404)
    said = clientparts.plain(clientmod.detail(answer), 200) if answer.status in (
        409, 500) else None
    if answer.status == 409:
        name = "Usenet" if via == "usenet" else "torrent"
        raise Refused("not_grabbed", words.NOT_GRABBED % {
            "client": name, "look": words.LOOKS[name],
            "said": " (it says: %s)" % said if said else ""}, 409)
    return None if answer.status != 500 else said or ""


def _failed(said, via, clean):
    """The refusal for a grab the room failed at (the top of this file):
    `said` is the room's own word for it ("" for none), `clean` whether the
    download client was looked at afterwards and holds nothing new."""
    name = "Usenet" if via == "usenet" else "torrent"
    return Refused("not_grabbed", (words.ROOM_FAILED + (
        words.NONE_CAME if clean else words.NOT_SEEN)) % {
            "client": name, "look": words.LOOKS[name], "shows": words.SHOWN[name],
            "said": ", and says: %s" % said if said else ""}, 502)


def _none_new(held, before):
    """True when the download client can be asked and holds nothing that
    was not there `before`; `held()` reads what it holds now. False also
    when it cannot be asked: what is not known is never "nothing came"."""
    try:
        return all(ident in before for ident in held())
    except Refused:
        return False


def _no_new_job(app, before):
    """_none_new for the Usenet client, by one look of its own: no job that
    was not there `before` (jobs.jobs() then) and is no store's, and none
    whose id the butler cannot read. An earlier look says nothing here: one
    that failed in between knows of no such job."""
    try:
        after, _paused, unread = jobs.jobs(app)
    except Refused:
        return False
    return not (unread - before[2]) and all(
        ident in before[0] or clientparts.store_of(saved) for ident, saved in after.items())


def _new_job(app, before, category):
    """(the job a grab just became in the Usenet client: the one that was
    not there `before` (jobs.jobs() then) and is no store's download, or
    None when that cannot be told because none is new or more than one;
    whether a job came whose id the butler cannot read). Among several new
    ones, the one of the category the grab was sent under is it."""
    try:
        after, _paused, unread = jobs.jobs(app)
    except Refused:
        return None, False
    new = [ident for ident in after if ident not in before[0]
           and not clientparts.store_of(after[ident])]
    ours = [ident for ident in new if after[ident] == category]
    return (ours[0] if len(ours) == 1 else new[0] if len(new) == 1 else None,
            bool(unread - before[2]))


def _grab_job(app, payload, key, kind, category):
    """A Usenet release: into the manga library or into the inbox,
    through the client of that category."""
    tight = _fits(app, payload.get("size"), "usenet")
    named = _named(app, "usenet", category)
    try:                                # the client that must take it: is it there?
        before = jobs.jobs(app, jobs.SEEN_BEFORE)   # more of the history than the looks after
    except Refused as refused:
        raise Refused(refused.error, words.NOT_ASKED % "Usenet"
                      + refused.sentence, refused.status) from None
    said = _send(app, payload, named, "usenet")
    ident, unread = _new_job(app, before, category)
    if ident is None:
        app.sleep(2.0)                  # one more look, no more: the client lists a job at once
        ident, unread = _new_job(app, before, category)
    if said is not None and ident is None:
        raise _failed(said, "usenet", _no_new_job(app, before))
    out = {"grabbed": True}
    if ident is None:
        out["note"] = words.SENT[category] + (
            words.UNREAD % words.SHOWS[category] + jobs.OWN_FAULT
            if unread else words.UNTOLD)
        return out
    out["job"] = jobs.handle(app, ident)
    again = FOLLOW % out["job"]
    _begun(app, key, again, kind, ident)
    jobs.follow(app, ident, key)        # after the fetch has its row: the tie is written there
    out["note"] = words.SENT[category] + " Follow the download with `%s`." % again
    warning = " ".join(part for part in (
        words.CLIENT_PAUSED if before[1] else None, tight) if part)
    if warning:
        out["warning"] = warning
    return out


def _new_torrent(app, before, known):
    """The torrent a grab just became in the torrent client: the one of the
    hash its indexer named, else the one of the category inbox that was
    not there `before` (torrents.held() then); None when that cannot be
    told (none is new, or more than one) or the client cannot be asked."""
    try:
        if known and torrents.one(app, known) is not None:
            return known
        after = torrents.held(app)
    except Refused:
        return None
    new = [ident for ident in after if ident not in before]
    return new[0] if len(new) == 1 else None


def _became(app):
    """{a release's fingerprint: the hash of the torrent a grab of it
    became}; kept until the butler restarts. An indexer does not always
    name a torrent's hash: this tells a second grab of the same release
    which torrent it is, before anything is sent."""
    return app.client("indexers-became", dict)


def _held_already(app, ident, item, kind):
    """The torrent client holds this very torrent already. One of the
    category inbox is an earlier grab and is followed; a store's, or one
    added by hand, is refused: the client holds a torrent only once."""
    category = str(item.get("category") or "")
    store = clientparts.store_of(category)
    if store:
        raise Refused("wrong_room", words.HELD_STORE % {"room": store}, 409)
    if category != torrents.INBOX:
        raise Refused("held", words.HELD_BY_HAND, 409)
    handle = clientparts.handle(app, torrents.ROOM, "hash", ident)
    again = FOLLOW_TORRENT % handle
    app.tally.fetch(ROOM, torrents.fetch_key(ident), again, kind)   # a wait knows its kind
    return {"grabbed": False, "torrent": handle,
            "note": words.HELD_INBOX % again}


def _grab_torrent(app, payload, release, kind):
    """A torrent: into the inbox, through the torrent client named for it."""
    # its hash, when its indexer names it or an earlier grab learnt it
    known = payload.get("hash") or _became(app).get(release)
    past = torrents.fetch_key(known) if known else fetch_of(app, release)
    try:                                # the client that must take it: is it there?
        held = torrents.held(app)
        if not known:                   # the row's torrent from before a restart, if it is held still
            known = next((ident for ident in held
                          if torrents.fetch_key(ident) == past), None)
        there = torrents.one(app, known) if known else None
    except Refused as refused:
        raise Refused(refused.error, words.NOT_ASKED % "torrent"
                      + refused.sentence, refused.status) from None
    if there is not None:
        return _held_already(app, known, there, kind)
    if past:
        app.tally.may(ROOM, past)       # it failed often enough already
    tight = _fits(app, payload.get("size"), "torrent")
    said = _send(app, payload, _named(app, "torrent", INBOX), "torrent")
    ident = _new_torrent(app, held, known)
    if ident is None:
        app.sleep(2.0)                  # one more look, no more: the client lists a torrent at once
        ident = _new_torrent(app, held, known)
    if said is not None and ident is None:
        raise _failed(said, "torrent", _none_new(lambda: torrents.held(app), held))
    out, again, same = {"grabbed": True}, {}, False
    if ident is None:
        out["note"] = words.SENT["torrent"] + words.UNTOLD_TORRENT
    else:
        again = before(app, torrents.fetch_key(ident))  # the very one, from another row?
        kept = _became(app)
        with _LOCK:
            while len(kept) >= BECAME:
                del kept[next(iter(kept))]
            kept[release] = ident
        torrents.forget(app, ident)     # an earlier arrival of this torrent is history
        torrentsnames.call(app, ident, payload.get("title"))    # until the client names it
        out["torrent"] = clientparts.handle(app, torrents.ROOM, "hash", ident)
        follow = FOLLOW_TORRENT % out["torrent"]
        same = _begun(app, torrents.fetch_key(ident), follow, kind, ident)
        _tie(app, torrents.fetch_key(ident), release)
        out["note"] = words.SENT["torrent"] + " Follow the download with `%s`." % follow
    warning = " ".join(part for part in (
        words.SAME_AGAIN % (again["grabbed_before"][:-len(" ago")], words.WENT[again["ended"]],
                            words.ONE_MORE_TRY if same else words.NEW_FETCH)
        if again else None, tight) if part)
    if warning:
        out["warning"] = warning
    return out


def _grab(ctx):
    app = ctx.app
    payload = app.handles.get(ROOM, ctx.args.text("release", 20))
    inbox = ctx.args.flag("inbox")
    via, kind = payload.get("protocol"), payload.get("kind") or ""
    if kind == "program":
        raise Refused("no_way", words.PROGRAM, 409)
    if via not in ("usenet", "torrent"):
        raise Refused("not_grabbed", words.NO_PROTOCOL, 409)
    if kind in STORES and not inbox:
        raise Refused("wrong_room", words.STORE_FIRST % {
            "what": words.WHAT[kind], "room": STORES[kind]}, 409)
    if via == "torrent" and payload.get("seeders") == 0:
        raise Refused("no_seeders", words.NO_SEEDERS, 409)
    release = release_of(payload["guid"], payload["indexerId"])
    if via == "torrent":
        return _grab_torrent(app, payload, release, kind)
    key = "grab:" + release
    app.tally.may(ROOM, key)            # this release failed often enough already
    return _grab_job(app, payload, key, kind,
                     MANGA if kind == KIND and not inbox else INBOX)


OPS = [
    Op("indexers.grab", _grab, '\'{"release": "r-k3v9x2ab"}\'',
       "Fetch a row of indexers.search: manga from Usenet into the manga "
       "library, and what no room of the house fetches (an audio book, a "
       "magazine, a comic by torrent, a release a store does not know) into "
       "the library's inbox.",
       details=("release: a handle from indexers.search (valid for half an "
                "hour).",
                "Where it lands: a Usenet row whose \"kind\" is manga in the "
                "manga library, which the Read room shows; every other row "
                "in the library's inbox, which the Files room shows and no "
                "player room reads. A torrent always lands in the inbox.",
                "inbox: true is needed for a row whose \"kind\" is film, "
                "series, music or book: their own rooms fetch those "
                "(movies.add and so on) and keep track of them, so the "
                "inbox is only for what such a room cannot bring. It also "
                "sends manga from Usenet into the inbox.",
                "Refused before anything is sent: a row whose \"kind\" is "
                "program (programs and games), a torrent with 0 seeders, "
                "and a release the disk cannot hold.",
                "The answer's \"job\" (a Usenet download) or \"torrent\" is "
                "the download's handle: indexers.wait follows it, and the "
                "usenet or the torrents errands take it too. When the "
                "butler could not tell which download the grab became "
                "there is no handle, and \"note\" says where to look.",
                "Nothing is grabbed while the download client cannot be "
                "asked. No store waits for such a download: it is this "
                "room's fetch alone.",
                "Grabbing the same release once more counts as a try of "
                "the same fetch; after %d the butler refuses it and names "
                "the next way." % tally.BUDGET),
       keys=("release", "inbox")),
] + indexerswait.OPS
