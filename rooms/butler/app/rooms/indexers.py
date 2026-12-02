# rooms/butler/app/rooms/indexers.py — the indexers room (Prowlarr): the
# search behind the stores. These errands say which indexers work right
# now (status, a live test, the room's own health list) and search them
# directly. A row of that search can be fetched: `grab` hands it to a
# download client and `wait` follows it until it is there or has failed,
# like any other fetch (core/tally.py). They live in rooms/indexersgrab.py
# and rooms/indexerswait.py,
# with the two roads a grab can go: manga from Usenet into the manga
# library that the Read room shows, and what no store fetches (an audio
# book, a magazine, a release a store does not know) into the library's
# inbox, which the Files room shows.
#
# Films, series, music and books have their own rooms, which fetch them,
# take them into the library and keep track of them. So every row says
# what kind of thing its indexer lists it as (kind_of), and a grab of such
# a row is refused with a sentence saying where to go instead, unless it
# is sent into the inbox on purpose. A program or a game is never grabbed.
#
# The butler's key is the room's full one, and an indexer object holds
# keys and addresses. So only an indexer's id, name, protocol and switch
# are ever read; a search row's download address, its magnet link and its
# hash stay in the butler behind a handle; every message of the room goes
# out without addresses and host names (rooms/clientparts.py); and no
# errand adds, removes, changes or switches an indexer, a download client
# of the room or its login.

import datetime
import re

from core import client as clientmod
from core import shape, tally, ways
from core.opkit import Op, Refused

from rooms import clientparts, indexersgrab
from rooms import indexerswords as words

ROOM = 'indexers'
DOES = ('the search behind the stores: which indexers work, and a release '
        'of that search fetched into the manga library or the inbox')
SECRETS = ('INDEXERS_API_KEY',)
PING = '/ping'
API = "/api/v1"
KIND = "manga"                          # what a search looks for when it is not told (core/ways.py)
SEARCH_TIMEOUT = 200.0
SEEDERS_TIMEOUT = 60.0                  # the look for a release list of the books room
TEST_TIMEOUT = 240.0
TEST_EVERY = 600.0                      # the indexers are tested at most this often
SHOWN = 30
LISTED = 60
# A search that lists fewer rows than it found says so and how to see the
# others.
CUT = ("The first %d of %d rows are listed: the Usenet rows, the youngest "
       "first, then the torrents, the one most people have first. For the "
       "others narrow the search: more words in \"q\", \"via\" (usenet or "
       "torrent), or \"indexer\" with an id of indexers.status, which asks "
       "that one alone.")
NO_INDEXER = ("The indexers room has no indexer of that id; `butler "
              "indexers.status` lists them.")
MAX_ID = 10 ** 9
# what a search can ask for -> the numbers the room gives those categories
# for every indexer. A number that ends in 000 means all below it too:
# "books" brings comics and magazines as well, "music" audio books.
KINDS = {"manga": [7030], "books": [7000, 7020], "movies": [2000],
         "series": [5000], "music": [3000], "audiobooks": [3030],
         "magazines": [7010], "any": []}
# ... -> what its rows are, in the kinds of core/ways.py, for a row whose
# own categories do not tell
ASKED = {"manga": "manga", "books": "book", "movies": "film",
         "series": "series", "music": "music", "audiobooks": "audio book",
         "magazines": "magazine"}
PROGRAMS = ((1000, 2000), (4000, 5000))  # consoles and computers: programs and games
EXACT = ((3030, "audio book"), (7030, "manga"), (7010, "magazine"))
WITHIN = ((7000, "book"), (2000, "film"), (5000, "series"), (3000, "music"))
# An indexer may give its rows no kind at all, and its comics would then go
# into the inbox as "nobody knows what", with no room named for them. Such
# a row is a comic when its name names a comic archive format.
COMIC = re.compile(r"(?<![^\W_])cb[zr](?![^\W_])", re.IGNORECASE)


def kind_of(categories, asked="", name=None):
    """What a release is, as core/ways.py names the kinds ("film",
    "series", "music", "audio book", "book", "manga" for comics of every
    sort, "magazine"); "program" for a program or a game; "" when nothing
    tells. Read from the numbers of the categories its indexer gave it:
    only the categories themselves are read, never the list of what lies
    below each, and a number that ends in 000 tells nothing beside a
    narrower one of its thousand (a comic is listed as Books and as
    Books/Comics). When the numbers tell several kinds, it is the one its
    search asked for (`asked`, the "kind" of indexers.search) if that is
    among them, else the narrowest; a row that has none telling is what
    its search asked for, and when that asked for no kind either, a comic
    ("manga") when its `name` names a comic archive format (COMIC)."""
    numbers = {row["id"] for row in clientmod.as_list(categories)
               if type(row.get("id")) is int}
    if any(low <= number < high for number in numbers for low, high in PROGRAMS):
        return "program"
    found = [kind for number, kind in EXACT if number in numbers]
    narrow = {number for number, _ in EXACT}
    for low, kind in WITHIN:
        inside = [number for number in numbers if low <= number < low + 1000]
        if any(number != low and number not in narrow for number in inside) \
                or inside == [low]:
            found.append(kind)
    want = ASKED.get(asked, "")
    if not found and not want and isinstance(name, str) and COMIC.search(name):
        return "manga"
    return want if want in found or not found else found[0]


_client = indexersgrab.client


def _stamp(text):
    try:
        stamp = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return stamp.timestamp()


def _known(client):
    """{id: {"id", "name", "via", "enabled"}} of the room's indexers. An
    indexer object holds its key and its address: only these four fields
    are read."""
    found = {}
    for row in clientmod.as_list(client.get(API + "/indexer")):
        if type(row.get("id")) is not int:
            continue
        found[row["id"]] = {"id": row["id"],
                            "name": clientparts.named(row.get("name"), 80),
                            "via": shape.clean(row.get("protocol"), 20),
                            "enabled": bool(row.get("enable"))}
    return found


def _paused(app, client, since=None):
    """{an indexer's id: until when the room has paused it after a failure,
    as indexers.status says the moment}. With `since` (when a search
    began) also an indexer that failed from then on and is not paused, or
    no longer: under None."""
    now, found = app.clock(), {}
    for row in clientmod.as_list(client.get(API + "/indexerstatus")):
        if type(row.get("indexerId")) is not int:
            continue
        until = _stamp(row.get("disabledTill")) if row.get("disabledTill") else None
        failed = _stamp(row.get("mostRecentFailure")) \
            if row.get("mostRecentFailure") else None
        if until is not None and until > now:
            found[row["indexerId"]] = shape.moment(row.get("disabledTill"))
        elif since is not None and failed is not None and failed >= since:
            found[row["indexerId"]] = None
    return found


def _silent(app, client, only, via, since):
    """Which of the indexers a search asks gave it no answer, as (how many
    it asks, [{"id", "name", "via", "failing_until"}]): those the room
    has paused after a failure, and those that failed since the search
    began. (0, []) when the room cannot say right now."""
    try:
        paused = _paused(app, client, since)
        known = _known(client)
    except Refused:
        return 0, []
    asked = [view for view in known.values() if view["enabled"]
             and only in (None, view["id"]) and via in (None, str(view["via"]).lower())]
    return len(asked), [
        {key: value for key, value in dict(
            view, failing_until=paused[view["id"]]).items()
         if value is not None and key != "enabled"}
        for view in asked if view["id"] in paused]


def _status(ctx):
    app = ctx.app
    client = _client(app)
    failing = _paused(app, client)
    rows, working = [], 0
    for ident, view in _known(client).items():
        until = failing.get(ident)
        if view["enabled"] and until is None:
            working += 1
        view["failing_until"] = until
        rows.append({key: value for key, value in view.items()
                     if value is not None})
    out = shape.listing("indexers", rows, LISTED)
    out["working"] = working
    return out


def _failures(row):
    """Why one indexer's test failed, as lines without any address."""
    lines = [clientparts.plain(item.get("errorMessage"), 200)
             for item in clientmod.as_list(row.get("validationFailures"))
             if not item.get("isWarning")]
    lines = [line for line in lines if line]
    if not lines and row.get("isValid") is False:
        lines = ["the test failed and the room gave no reason"]
    return lines


def _test(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID, required=False)
    client = _client(app)
    known = _known(client)
    if ident is not None and ident not in known:
        raise Refused("unknown", NO_INDEXER, 404)
    kept = app.client("indexers-tested", dict)
    now = app.clock()
    fresh = "at" not in kept or not 0 <= now - kept["at"] < TEST_EVERY
    if fresh:
        answer = client.request("POST", API + "/indexer/testall", also=(400,),
                                timeout=TEST_TIMEOUT)
        value = client.value(answer)
        if not isinstance(value, list):
            raise clientmod.refusal("bad_answer", ROOM)
        kept["results"] = {row["id"]: _failures(row)
                           for row in clientmod.as_list(value)
                           if type(row.get("id")) is int}
        kept["at"] = now
    results = kept["results"]
    try:                                # what the room has paused since its test
        paused = _paused(app, client)
    except Refused:
        paused = {}
    rows, working, failing = [], 0, 0
    for view in known.values():
        why = results.get(view["id"])
        view["failing_until"] = paused.get(view["id"]) if view["enabled"] else None
        if not view.pop("enabled"):
            view["enabled"] = False     # switched off: the room does not test it
        elif why is None:
            view["note"] = "not part of this test (added or switched on since)"
        else:
            view["ok"] = not why
            working += not why
            failing += bool(why)
            if why:
                view["why"] = why
        if ident is None or view["id"] == ident:
            rows.append({key: value for key, value in view.items()
                         if value is not None})
    out = shape.listing("indexers", rows, LISTED)
    out.update(working=working, failing=failing,
               tested="just now" if fresh else "%s ago" % tally.span(now - kept["at"]))
    out["note"] = ("The room tests every indexer that is switched on, one "
                   "request to each; the butler asks for that at most once "
                   "in %s and shows the last result until then."
                   % tally.span(TEST_EVERY) + words.OK_MEANS)
    if failing and working:
        out["note"] += (" One failing indexer is normal: the stores and the "
                        "search go on with the others.")
    elif failing:
        out["note"] += (" With none working, nothing can be searched: tell "
                        "the user (it is usually the VPN exit the indexers "
                        "refuse).")
    return out


def _health(ctx):
    rows = []
    for row in clientmod.as_list(_client(ctx.app).get(API + "/health")):
        rows.append({key: value for key, value in {
            "level": shape.clean(row.get("type"), 20),
            "about": shape.clean(row.get("source"), 60),
            "says": clientparts.plain(row.get("message"), 300)}.items() if value})
    out = {"health": rows, "count": len(rows)}
    if not rows:
        out["note"] = "The indexers room reports no problem of its own."
    return out


def _order(row):
    """Where a row of a search stands: the Usenet rows first, the youngest
    first (a post needs nobody who shares it), then the torrents, the one
    that most people have first."""
    torrent = str(row.get("protocol") or "").lower() != "usenet"
    return (torrent, -(shape.whole(row.get("seeders")) or 0) if torrent else 0,
            shape.whole(row.get("age"), 10 ** 6))


def _search(ctx):
    app = ctx.app
    query = ctx.args.text("q", 120)
    kind = ctx.args.choice("kind", tuple(KINDS), KIND)
    via = ctx.args.choice("via", ("usenet", "torrent"), None)
    only = ctx.args.whole("indexer", 1, MAX_ID, required=False)
    client = _client(app)
    params = {"query": query, "type": "search"}
    if KINDS[kind]:
        params["categories"] = KINDS[kind]
    if only is not None:
        if only not in _known(client):
            raise Refused("unknown", NO_INDEXER, 404)
        params["indexerIds"] = [only]
    params["limit"] = 100
    began = app.clock()
    try:
        found = client.get(API + "/search", params, timeout=SEARCH_TIMEOUT)
    except Refused as refused:          # the room refuses a search all of whose indexers it has paused
        asked, silent = _silent(app, client, only, via, began) \
            if refused.error == "room_refused" else (0, [])
        if not asked or len(silent) < asked:
            raise
        until = silent[0].get("failing_until")
        raise Refused("paused", words.PAUSED_ALL if only is None else words.PAUSED_ONE % (
            only, ", until %s" % until if until else ""), 503) from None
    asked, silent = _silent(app, client, only, via, began)
    every = [row for row in clientmod.as_list(found)
        if isinstance(row.get("guid"), str) and row["guid"]
        and type(row.get("indexerId")) is int
        and only in (None, row["indexerId"])]
    rows = [row for row in every
            if via in (None, str(row.get("protocol") or "").lower())]
    rows.sort(key=_order)
    shown, torrents = [], []
    for row in rows[:SHOWN]:
        protocol = str(row.get("protocol") or "").lower()
        what = kind_of(row.get("categories"), kind, row.get("title"))
        seeds = shape.whole(row.get("seeders")) if protocol == "torrent" else None
        # a torrent's own name in its client: kept, never shown
        known = indexersgrab.torrent_of(app, row["guid"], row["indexerId"], row.get(
            "infoHash")) if protocol == "torrent" else None
        handle = app.handles.put(ROOM, {
            "guid": row["guid"], "indexerId": row["indexerId"],
            "protocol": protocol, "kind": what, "seeders": seeds,
            "size": shape.whole(row.get("size")), "hash": known,
            "title": row.get("title")})     # what its torrent goes by until it has a name
        view = {"release": handle, "title": clientparts.named(row.get("title"), 160),
                "kind": what or None, "size": shape.size(row.get("size")),
                "from": clientparts.named(row.get("indexer"), 60),
                "via": shape.clean(row.get("protocol"), 20),
                "age_days": shape.whole(row.get("age")), "seeders": seeds}
        key = indexersgrab.key_of(app, row["guid"], row["indexerId"], protocol, known)
        view.update(indexersgrab.before(app, key))
        torrents.append(key if protocol == "torrent" else None)
        shown.append({key: value for key, value in view.items()
                      if value is not None})
    out = {"releases": shown, "found": len(rows)}
    if len(rows) > len(shown):
        out["shown"], out["note"] = len(shown), CUT % (len(shown), len(rows))
    # one torrent in several rows: they share a number (rooms/indexerswords.py)
    twice = [one for one in dict.fromkeys(torrents) if one and torrents.count(one) > 1]
    for view, known in zip(shown, torrents):
        if known in twice:
            view["one_torrent"] = twice.index(known) + 1
    for said in ([words.ONE_TORRENT] if twice else []) + (
            [words.BEFORE] if any("grabbed_before" in view for view in shown) else []):
        out["note"] = " ".join(part for part in (out.get("note"), said) if part)
    if not rows and via and every:      # no row of that way is not no row at all
        out["note"] = clientparts.other_way(via, len(every))
    elif not rows:
        out["note"] = ((words.NOTHING_OF_SOME if silent else words.NOTHING)
                       + words.OWN_SEARCH + " `butler indexers.status` "
                       "says whether the indexers work at all.")
        if kind == KIND:
            out["note"] += " " + ways.after(KIND, ROOM)
    if silent:                          # no row of an indexer that was not asked says nothing of it
        how = words.NO_ANSWER_HOW[len(silent) == 1]
        out["no_answer"] = silent
        out["note"] = " ".join(part for part in (words.NO_ANSWER % (
            how[0] % len(silent) if "%" in how[0] else how[0], *how[1:]),
            out.get("note")) if part)
    return out


def seeders(app, query):
    """{a torrent release's name, lower case: the seeders an indexer lists
    for it} among what the indexers offer for `query` as books; {} when the
    indexers do not answer. The books room's own search does not pass the
    seeders on, so its release list asks here for them (rooms/bookspick.py)."""
    try:
        rows = clientmod.as_list(_client(app).get(API + "/search", {
            "query": query, "type": "search", "categories": KINDS["books"],
            "limit": 100}, timeout=SEEDERS_TIMEOUT))
    except Refused:
        return {}
    found = {}
    for row in rows:
        name, count = row.get("title"), shape.whole(row.get("seeders"))
        if (isinstance(name, str) and count is not None
                and str(row.get("protocol") or "").lower() == "torrent"):
            name = " ".join(name.lower().split())
            found[name] = max(count, found.get(name, 0))
    return found


OPS = [
    Op("indexers.status", _status, "",
       "Which indexers the house has, and which of them work right now.",
       details=("Each row: id, name, via (usenet or torrent), enabled, and "
                "failing_until when the room has paused a failing indexer. "
                "\"working\" counts the enabled ones that are not failing.",
                "No errand switches an indexer on or off: the user does that "
                "in the indexers room's own page.")),
    Op("indexers.test", _test, '\'{"id": 3}\'',
       "Test the indexers now: the room asks each one that is switched on "
       "and says which answer, and why one does not.",
       details=("id: show only this indexer (ids: indexers.status); every "
                "one when left out. The room tests them all in one go "
                "either way.",
                "Each row: id, name, via, ok, and \"why\" for a failing one "
                "(the room's reason, without addresses). \"tested\" says "
                "how old the result is: the butler asks for a test at most "
                "once in %s." % tally.span(TEST_EVERY),
                "One failing indexer is normal. All failing is usually the "
                "VPN exit: tell the user."),
       keys=("id",)),
    Op("indexers.health", _health, "",
       "What the indexers room itself reports as wrong: indexers that keep "
       "failing, its download client, updates.",
       details=("Each row: level (warning, error), about, says. An empty "
                "list means the room sees no problem.",)),
    Op("indexers.search", _search, '\'{"q": "title", "kind": "manga"}\'',
       "Search every indexer directly (it can take a minute or two): Usenet "
       "rows first, the youngest first, then the torrents, the one with the "
       "most seeders first.",
       details=("q: what to look for: words of the title. " + words.OWN_SEARCH,
                "kind: manga (default; comics of every sort), books, movies, "
                "series, music, audiobooks, magazines or any. An indexer "
                "that gives its rows no kind lists nothing under one: "
                "\"any\" asks those too, when the rows of a kind are few or "
                "old.",
                "Rows that are one and the same torrent, listed by more "
                "than one indexer, carry the same number in \"one_torrent\"; "
                "a row that was fetched here before carries "
                "\"grabbed_before\" (how long ago) and \"ended\".",
                "Each row has a handle in \"release\" (for indexers.grab), "
                "\"kind\" (what its indexer lists it as: film, series, "
                "music, audio book, book, manga, magazine or program; left "
                "out when it does not say, but a row without one whose name "
                "names a comic archive format is a comic: manga), the size, where it is from, "
                "via, age_days and, for torrents, seeders.",
                "indexers.grab takes a row: manga from Usenet into the manga "
                "library; a film, a series, music or a book only with "
                "\"inbox\": true, because their own rooms fetch those; "
                "everything else into the library's inbox; a program never.",
                "via: usenet or torrent, to list only the rows of that way. "
                "indexer: an id of indexers.status, to ask that indexer "
                "alone. At most %d rows are listed; \"shown\" says so when "
                "more were found, and these two keys or more words in q "
                "bring the others." % SHOWN),
       example='butler indexers.search \'{"q": "some manga 01"}\'',
       keys=("q", "kind", "via", "indexer")),
] + indexersgrab.OPS
