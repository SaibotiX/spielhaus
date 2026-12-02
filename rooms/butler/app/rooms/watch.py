# rooms/butler/app/rooms/watch.py — the watch room (Jellyfin): is a film
# or a series there (and, asked to, wait until a new one shows), which
# episodes of a series it holds, what it counts as newest, and a library
# scan. No time is printed: the date the room gives a file is often the
# file's own date, not the day it came in. The butler signs in as the
# house's one user, like any other device of the house, and keeps the
# token it gets; it never makes an API key (the watch room's wire.sh
# forbids one). A wrong password is never sent twice (core/creds.py): the
# room disables a user after a few wrong ones.
#
# watch.has looks at the cause as well as the effect (rooms/players.py):
# when the title does not show, it asks the store that fetches it (the
# movies room by the tmdb number, the series room by the tvdb number)
# whether the file is in the library, and says at once when it is not. A
# title the room lists although its file is gone from the disk is not
# "there", and a file the room holds under another number than the store's
# is named as what it is.
#
# Nothing in this file plays, deletes or changes anything: its only request
# that is not a question is the library scan the room's own page offers,
# which watch.scan sends and watch.has with "wait" sends once by itself.
# Deleting, marking as played and reading one title's data again are the
# care errands (rooms/watchcare.py). The butler's user is the room's
# administrator, so the fixed list of requests in these two files is the
# only fence: nothing here or there touches users, rights, keys, plugins
# or the library's folders.

import json
import re

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused
from rooms import movies, players
from rooms import watchparts as parts

ROOM = 'watch'
DOES = ('the film and series player: is a title there, start a scan, delete '
        'a title or mark it as played')
SECRETS = ('WATCH_USER', 'WATCH_PASSWORD')
PING = '/System/Info/Public'

HEADER = ('MediaBrowser Client="Spielhaus", Device="butler", '
          'DeviceId="spielhaus-butler", Version="1.0"')
KINDS = {"any": "Movie,Series", "movie": "Movie", "series": "Series"}
FOUND = 20
ITEM_ID = re.compile(r"[0-9a-fA-F]{32}")


class WatchLogin(clientmod.Login):
    """Jellyfin's own login: the token is (AccessToken, User.Id)."""

    secrets = ("WATCH_USER", "WATCH_PASSWORD")

    def sign_in(self, client, user, password):
        body = json.dumps({"Username": user, "Pw": password})
        answer = client.raw("POST", "/Users/AuthenticateByName",
                            headers={"Authorization": HEADER,
                                     "Content-Type": "application/json"},
                            body=body.encode("utf-8"))
        if answer.status == 401:
            raise clientmod.WrongLogin()
        if answer.status not in clientmod.OK:
            raise Refused("room_refused", "The watch room answered HTTP %d to "
                          "the butler's login." % answer.status, 502)
        found = clientmod.as_dict(client.value(answer))
        token = found.get("AccessToken")
        user_id = shape.field(found, "User", "Id")
        if not isinstance(token, str) or not token or not isinstance(user_id, str):
            raise clientmod.refusal("bad_answer", ROOM)
        return (token, user_id)

    def put(self, headers, token):
        headers["Authorization"] = HEADER + ', Token="%s"' % token[0]


def _client(app):
    return app.client(ROOM, lambda: clientmod.Client(app, ROOM, WatchLogin()))


def _kind(value):
    word = shape.clean(value, 40) or ""
    return {"Movie": "movie", "Series": "series", "Episode": "episode",
            "Season": "season"}.get(word, word.lower() or None)


def _compact(item):
    return {key: value for key, value in item.items() if value is not None}


ranges = parts.ranges                   # [1, 2, 3, 5] -> "1-3, 5"


def _find(ctx):
    query = ctx.args.text("q", 120)
    kind = ctx.args.choice("kind", tuple(KINDS), "any")
    client = _client(ctx.app)
    found = clientmod.as_dict(client.get("/Items", {
        "Recursive": "true", "IncludeItemTypes": KINDS[kind],
        "SearchTerm": query, "Limit": FOUND, "Fields": "RecursiveItemCount",
        "userId": client.auth.token(client)[1], "EnableUserData": "true"}))
    rows = []
    for item in clientmod.as_list(found.get("Items")):
        kind_word = _kind(item.get("Type"))
        rows.append(_compact(dict({
            "id": shape.clean(item.get("Id"), 64), "kind": kind_word,
            "title": shape.clean(item.get("Name"), 120),
            "year": shape.whole(item.get("ProductionYear")),
            "episodes": (shape.whole(item.get("RecursiveItemCount"))
                         if kind_word == "series" else None)},
            **parts.played(item))))
    total = shape.whole(found.get("TotalRecordCount"), len(rows))
    return {"titles": rows[:FOUND], "count": total}


WHAT = {"Tmdb": ("film", "tmdb", "movies"), "Tvdb": ("series", "tvdb", "series")}
GHOST = ("The Watch room lists this title, but the Files room has no such "
         "file any more: it cannot be played. The room keeps the last title "
         "of a library folder that became empty, whatever scan runs. `%s` "
         "takes the entry out (two calls).")
IDENTIFY = ("the user corrects the match in the room's own page (Identify)")
UNNUMBERED = ("An entry the Watch room lists without this number (one it "
              "never matched) is not found this way, also not one whose files "
              "are gone: `butler watch.find` with words of the title shows it.")
REFRESHED = ("`butler watch.refresh` was asked for it %s ago: the room has read "
             "the file again and made no match. No errand and no wait makes "
             "one: %s.")
REFRESHING = ("`butler watch.refresh` was asked for it %s ago, and the room "
              "takes about a minute for that: look once more then, with this "
              "errand as it is. When the number still stays away, %s.")
PLAYS = ("It is in the Watch room and plays, listed as \"%s\": tell the user "
         "that name. Only its match is missing, and no waiting brings that: "
         "the note says what does.")
# ... within the minute a refresh takes one more look is worth it, while
# the two sentences above say beside it that nothing brings the match
PLAYS_READING = ("It is in the Watch room and plays, listed as \"%s\": tell "
                 "the user that name. Its match is missing so far: the note "
                 "says where the room's reading of it stands.")
THERE_READING = ("The Watch room shows it already and it plays; how it is "
                 "listed is not as asked yet.")


def _store(app, key, number, episodes, seen=None):
    """The word of the store that fetches this title (players.witness):
    the movies room for a film, the series room for a series. A series
    has "the file" when it holds the episodes asked for (one, when no
    count was given). `seen` is what the caller knows of the Watch room's
    own entry ({"item": its id}); the episodes the store has and the
    Watch room lacks are written into it ("lacking") and the store's
    status command names them."""
    what, _, room = WHAT[key]
    seen = {} if seen is None else seen

    def film():
        movie = movies._in_library(app, number)
        if not movie or type(movie.get("id")) is not int:
            return players.witness(room, what, known=False, then="`%s` wants it."
                                   % players.command("movies.add", {"tmdb": number}))
        ident, has = movie["id"], bool(movie.get("hasFile"))
        idle = not has and not movie.get("monitored")   # nothing fetches it: no wait is named
        why = "the film has no file yet" + (
            ", and the room does not look for it" if idle else "")
        return players.witness(
            room, what, has=has, why=why, wait=movies.again(ident),
            then="`%s` wants it again; nothing fetches it until then, so there is "
                 "nothing to wait for." % players.command(
                     "movies.add", {"tmdb": number}) if idle else "",
            status=players.command("movies.status", {"id": ident}),
            mark=players.stamp(shape.field(movie, "movieFile", "id"),
                               shape.field(movie, "movieFile", "size")),
            folder=movie.get("path"), file=shape.field(movie, "movieFile", "path"))

    def show():
        return parts.series_word(app, room, what, number, episodes, seen,
                                 lambda: _client(app))

    return players.asked(room, what, film if key == "Tmdb" else show)


def _number(item, key):
    ids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), dict) else {}
    return shape.whole(ids.get(key))


def _inside(item, folder):
    """True when the room's entry is the store's folder or a file in it."""
    path = item.get("Path")
    if not isinstance(path, str) or not isinstance(folder, str):
        return False
    folder = folder.rstrip("/")
    return bool(folder) and (path == folder or path.startswith(folder + "/"))


def _look(app, client, kind, key, wanted, episodes, folder, disk, current=None):
    """(shown, answer) for one look. Shown: the title is there under its
    number, its file is on the disk and, with `episodes`, it holds at
    least that many. Not found by number, the entry that holds the store's
    `folder` is taken: shown when it carries another number (a wrong
    match, which no waiting changes), not yet when it carries none (the
    room may still be reading the file). `disk` remembers what the Files
    room said about a path. `current()` gives the file the movies room
    has of a film now: an entry of a file that was replaced is not shown
    (rooms/watchparts.py: replaced)."""
    found = clientmod.as_dict(client.get("/Items", {
        "Recursive": "true", "IncludeItemTypes": kind,
        "Fields": "ProviderIds,RecursiveItemCount,Path",
        "userId": client.auth.token(client)[1], "EnableUserData": "true"},
        timeout=60.0))
    items = clientmod.as_list(found.get("Items"))
    item = next((one for one in items if _number(one, key) == wanted), None)
    matched = item is not None
    if item is None and folder:
        item = next((one for one in items if _inside(one, folder)), None)
    if item is None:
        return False, {"there": False}
    count = shape.whole(item.get("RecursiveItemCount"))
    answer = _compact(dict({
        "there": True, "id": shape.clean(item.get("Id"), 64),
        "kind": _kind(item.get("Type")),
        "title": shape.clean(item.get("Name"), 120),
        "year": shape.whole(item.get("ProductionYear")),
        "episodes": count if kind == "Series" else None}, **parts.played(item)))
    path = item.get("Path") if isinstance(item.get("Path"), str) else None
    if path not in disk:
        disk[path] = players.on_disk(app, players.place(path), kind == "Series")
    if disk[path] is not True and current and parts.replaced(app, path, current, disk):
        answer.pop("id", None)          # it ends with the file it was of
        answer.update({"there": False, "file": "replaced"})
        return False, answer
    if disk[path] is False:
        answer.update({"there": False, "file": "gone"})
        return False, answer
    enough = episodes is None or (count or 0) >= episodes
    if not enough:                      # fewer than asked for: it is not shown
        answer.update({"there": False, "asked": episodes})
    if matched:
        return enough, answer
    answer["matched"] = False
    other = _number(item, key)
    if other is None:
        return False, answer
    answer[key.lower()] = other
    return enough, answer


def _lack(answer, key, wanted, episodes, by_folder, lacking=()):
    """What the room shows instead of the title asked for, as the end of
    "the Watch room ..."."""
    what, name, room = WHAT[key]
    if answer.get("file") == "replaced":
        return "lists the file this film had before, not the one that replaced it"
    if answer.get("file") == "gone":
        return "lists it although its file is gone from the disk"
    if answer.get("matched") is False:
        return ("has the file but lists it without the %s number %d"
                % (name, wanted))
    if "asked" in answer:
        return ("shows %d episodes of it, not the %d asked for%s"
                % (answer.get("episodes") or 0, episodes or 0,
                   " (it lacks %s, which the series room has)"
                   % parts.labels(lacking) if lacking else ""))
    return "shows no %s with the %s number %d%s" % (
        what, name, wanted, " and nothing from the folder the %s room keeps "
        "it in" % room if by_folder else "")


def _note(answer, key, wanted, episodes, lacking=(), since=None):
    """What only this room can say about its answer: a title without its
    file, a file under another number, a series short of episodes. `since`:
    how many seconds ago watch.refresh was asked for the entry, if ever."""
    what, name, room = WHAT[key]
    ident = answer.get("id")
    if answer.get("file") == "replaced":
        return parts.REPLACED
    if answer.get("file") == "gone":
        return GHOST % players.command("watch.delete", {"id": ident})
    if answer.get("matched") is False:
        said = ("Looked for a %s with the %s number %d. The Watch room has "
                "what lies in the folder the %s room keeps for it, but lists "
                "it as \"%s\" " % (what, name, wanted, room,
                                   answer.get("title") or "?"))
        again = players.command("watch.refresh", {"id": ident})
        if answer.get(name) is None and since is not None:
            return said + ("without a %s number. " % name + (
                REFRESHED if since >= parts.REFRESH_TAKES else REFRESHING)
                % (tally.span(since), IDENTIFY))
        if answer.get(name) is None:
            return said + ("without a %s number: it has not matched the file "
                           "(yet). `%s` makes it read the file's data again; "
                           "when the number stays away, %s."
                           % (name, again, IDENTIFY))
        return said + ("with the %s number %d: a wrong match. No waiting "
                       "changes that: %s." % (name, answer[name], IDENTIFY))
    if "asked" in answer:
        return ("The Watch room holds %d episodes of this series, fewer than "
                "the %d asked for, so it is not shown as asked.%s"
                % (answer.get("episodes") or 0, episodes,
                   " It lacks %s, which the series room has a file of."
                   % parts.labels(lacking) if lacking else ""))
    return ""


def _has(ctx):
    """Is the film (tmdb) or the series (tvdb) with this number in the
    room? A title is spelled differently from room to room; the number of
    the film or series database is the same in both. With "wait", a title
    that is not there yet is waited for, as long as waiting can succeed
    (rooms/players.py)."""
    app = ctx.app
    tmdb = ctx.args.whole("tmdb", 1, 10 ** 9, required=False)
    tvdb = ctx.args.whole("tvdb", 1, 10 ** 9, required=False)
    episodes = ctx.args.whole("episodes", 1, 100000, required=False)
    wait = ctx.args.flag("wait")
    if (tmdb is None) == (tvdb is None):
        raise Refused("bad_args", "watch.has needs exactly one of “tmdb” (a "
                      "film) or “tvdb” (a series); see `butler help watch.has`.")
    if episodes is not None and tvdb is None:
        raise Refused("bad_args", "“episodes” of watch.has goes only with "
                      "“tvdb” (a series); see `butler help watch.has`.")
    kind, key, wanted = (("Movie", "Tmdb", tmdb) if tvdb is None
                         else ("Series", "Tvdb", tvdb))
    asked = {key.lower(): wanted, "wait": True}
    if episodes is not None:
        asked["episodes"] = episodes
    client = _client(app)
    seen, disk = {"folder": None}, {}

    def look():
        shown, found = _look(app, client, kind, key, wanted, episodes,
                             seen["folder"], disk, current if kind == "Movie" else None)
        seen["item"] = found.get("id") if "asked" in found else None
        return shown, found

    def ask():                          # once in a call: a look may ask before follow() does
        if "store" not in seen:
            store = seen["store"] = _store(app, key, wanted, episodes, seen)
            # only a folder of its own inside the library can name an entry:
            # also one of a store that has no file, for what was put there by hand
            seen["folder"] = store["folder"] if players.place(store["folder"]) else None
            seen["known"] = store["known"]
        return seen["store"]

    def current():
        """The file the movies room has of the film now, as it writes the path."""
        store = ask()
        return store["file"] if store["has"] else None

    def reading(found):
        """True while a refresh of the entry is younger than the room needs."""
        since = parts.refreshed(app, found["id"]) if found.get("id") else None
        return since is not None and since < parts.REFRESH_TAKES

    answer = players.follow(
        ctx, "%s:%d" % (key.lower(), wanted), players.command("watch.has", asked),
        "Watch", look, lambda: _refresh(client), wait, ask=ask, relook=True,
        lacks=lambda found: _lack(found, key, wanted, episodes, seen["folder"],
                                  seen.get("lacking") or ()),
        top="movies" if kind == "Movie" else "tv",
        settled=lambda found: (PLAYS_READING if reading(found) else PLAYS) % (
            found.get("title") or "?")
        if found.get("there") is True and found.get("matched") is False else "",
        there=lambda found: THERE_READING if reading(found) else "")
    more = _note(answer, key, wanted, episodes, seen.get("lacking") or (),
                 parts.refreshed(app, answer["id"], matched=answer.get("matched")
                                 is not False) if answer.get("id") else None)
    if more:
        answer["note"] = (more + " " + answer.get("note", "")).strip()
    elif "id" not in answer and seen.get("known") is False:     # no store's folder to look by
        answer["note"] = (answer.get("note", "") + " " + UNNUMBERED).strip()
    return answer


def _episodes(ctx):
    given = ctx.args.text("id", 40).strip().replace("-", "")
    if not ITEM_ID.fullmatch(given):
        raise Refused("bad_args", "“id” of watch.episodes must be the 32 "
                      "characters watch.find gives; see `butler help "
                      "watch.episodes`.")
    client = _client(ctx.app)
    answer = client.request("GET", "/Shows/%s/Episodes" % given.lower(), {
        "userId": client.auth.token(client)[1], "EnableUserData": "true"},
        also=(400, 404))
    if answer.status in (400, 404):
        raise Refused("unknown", "The watch room has no series with that id; "
                      "`butler watch.find` gives the ids.", 404)
    return parts.seasons(clientmod.as_list(clientmod.as_dict(
        client.value(answer)).get("Items")))


def _recent(ctx):
    limit = ctx.args.whole("limit", 1, 30, required=False, default=12)
    client = _client(ctx.app)
    user_id = client.auth.token(client)[1]
    rows = []
    for item in clientmod.as_list(client.get("/Items/Latest", {
            "userId": user_id, "Limit": limit})):
        rows.append(_compact({
            "kind": _kind(item.get("Type")),
            "title": shape.clean(item.get("Name"), 120),
            "year": shape.whole(item.get("ProductionYear")),
            "series": shape.clean(item.get("SeriesName"), 120)}))
    return {"titles": rows[:limit]}


def _counts(ctx):
    found = clientmod.as_dict(_client(ctx.app).get("/Items/Counts"))
    return {"movies": shape.whole(found.get("MovieCount"), 0),
            "series": shape.whole(found.get("SeriesCount"), 0),
            "episodes": shape.whole(found.get("EpisodeCount"), 0)}


def _refresh(client):
    client.request("POST", "/Library/Refresh")


def _scan(ctx):
    client = _client(ctx.app)
    _refresh(client)
    return {"scanning": True, "note": parts.SCAN + parts.stale(ctx.app, client)}


OPS = [
    Op("watch.has", _has, '\'{"tmdb": 12345}\'',
       "Is this film or series in the Watch room? The sure check after a "
       "download: by the film's tmdb or the series' tvdb number, not by "
       "title.",
       details=("tmdb: a film's number (movies.find and movies.status give "
                "it); tvdb: a series' number (series.find, series.status). "
                "Exactly one of the two.",
                "wait: true when the title is new. The butler first asks the "
                "movies or series room whether the file is in the library: "
                "when it is not, the answer comes at once and names that "
                "room's wait, because waiting here cannot succeed. Else the "
                "room is asked to look at its folders (once) and looked at "
                "every 5 seconds for up to 2 minutes. No scan or loop of "
                "your own is needed.",
                "check (with wait): verdict done; fine (miss 1 of 2: run it "
                "once more); exhausted (the second miss: stop, look at what "
                "check.what_now names and tell the user); trouble (the "
                "store has no file: run the wait check.what_now names). "
                "waited_seconds: how long it took.",
                "episodes: with tvdb only, 1 to 100000: how many episodes "
                "the series should hold; fewer counts as not shown: "
                "\"there\": false, with \"episodes\" (how many it holds), "
                "\"asked\" and a note that names the episodes the series "
                "room has and the Watch room lacks.",
                "there: true with the room's title, year, id and, for a "
                "series, how many episodes it holds; or there: false with a "
                "note (or check) that says what to do next. played: whether "
                "the house's user has seen it (for a series: every episode), "
                "position: how far into a film that was begun, unplayed: "
                "how many episodes of a series are not played yet.",
                "file: gone means the room lists the title although its "
                "file is not on the disk (watch.delete takes such an entry "
                "out). matched: false means the room has the store's file "
                "but lists it under another number, or none: it plays, under "
                "the title the answer names. A wait gives the room two "
                "minutes to match it and is then done all the same; the note "
                "says what was looked for and what mends the match.",
                parts.REPLACED_HELP),
       example='butler watch.has \'{"tvdb": 54321, "wait": true}\'',
       keys=("tmdb", "tvdb", "wait", "episodes")),
    Op("watch.find", _find, '\'{"q": "title", "kind": "movie"}\'',
       "Is a film or series in the Watch room? Up to 20 titles matching "
       "the words.",
       details=("q: words of the title.",
                "kind: any (the default), movie or series.",
                "Rows: id (for watch.episodes, watch.delete, watch.played "
                "and watch.refresh), kind, title, year, episodes (series "
                "only: how many it holds), played (the house's user has "
                "seen it; a series: all of it), position (how far into a "
                "film that was begun), unplayed (a series: episodes not "
                "played yet); count is how many matched in all.",
                "After a download, watch.has is the sure check."),
       example='butler watch.find \'{"q": "a film"}\'', keys=("q", "kind")),
    Op("watch.episodes", _episodes, '\'{"id": "<32 characters>"}\'',
       "Which episodes of a series the Watch room holds, season by season.",
       details=("id: the series' id from watch.find.",
                "Each season: its number, how many episodes, their "
                "numbers as ranges (\"1-8, 10\") and \"played\": the "
                "numbers the house's user has seen (\"none\" for none); "
                "count is the total. watch.delete takes these numbers as "
                "\"season\" and \"episodes\"."),
       keys=("id",)),
    Op("watch.recent", _recent, '\'{"limit": 12}\'',
       "What the Watch room counts as newest, newest first.",
       details=("limit: 1 to 30 (12 when left out).",
                "Rows: kind, title, year, series (for an episode).",
                "The room orders by the date it gives each file, which is "
                "often the file's own date, so a film that just came in may "
                "not be on top: watch.has is the sure check."),
       keys=("limit",)),
    Op("watch.counts", _counts, "",
       "How many films, series and episodes the Watch room holds."),
    Op("watch.scan", _scan, "",
       "Ask the Watch room to scan its library now. To wait for a new "
       "title, use watch.has with \"wait\": true instead (it asks the store "
       "first and scans by itself)."),
]
