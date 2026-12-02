# rooms/butler/app/rooms/moviesparts.py — the parts of the movies room
# (rooms/movies.py, rooms/moviescare.py) that more than one errand uses:
# the store, a film's name in the butler's tally, its downloads and its
# history, and status(), which says where one film stands. Only helpers: no
# errand lives here and nothing registers this module, and nothing here
# changes anything in the room. rooms/movies.py passes every name on.

from core import client as clientmod
from core import shape

from rooms import arr, arrbefore, arrfile

ROOM = "movies"
STORE = arr.Store(ROOM, "/api/v3", "MOVIES_API_KEY", "HD-1080p")
MAX_ID = 10 ** 9
KIND = "film"                           # what this room fetches (core/ways.py)


def key(ident):
    """A film's name in the tally."""
    return "movie:%d" % ident


def again(ident):
    """The command that looks at a film's fetch once more."""
    return "butler movies.wait '{\"id\": %d}'" % ident


def _in_library(app, tmdb):
    rows = clientmod.as_list(STORE.get(app, "/movie", {"tmdbId": tmdb}))
    return rows[0] if rows else None


def _is_search(ident):
    return lambda name, body: (name == "MoviesSearch"
                               and ident in (body.get("movieIds") or []))


def _dates(movie):
    found = {"in_cinemas": shape.moment(movie.get("inCinemas")),
             "digital": shape.moment(movie.get("digitalRelease")),
             "physical": shape.moment(movie.get("physicalRelease"))}
    return {key: value for key, value in found.items() if value}


WANTED = ("Nothing is on its way. `butler movies.retry` makes the room "
          "search again and take what it accepts; `movies.releases` shows "
          "what the indexers offer (pick one with `movies.grab`). By itself "
          "the room only takes a release that is newly posted.")


def _queue_rows(app, ident):
    return arr.queue_details(STORE, app, {"movieId": ident, "includeMovie": "false"})


def _history(app, ident):
    return STORE.get(app, "/history/movie", {"movieId": ident})


def _numbered(movie):
    """`movie` (the room's answer for one film) when it carries the film's
    number, else the refusal for an answer that cannot be read: a film
    whose "id" is missing, null or a text cannot have a tally key, so its
    status and its wait stop here."""
    if type(movie.get("id")) is not int:
        raise clientmod.refusal("bad_answer", ROOM)
    return movie


def status(app, movie):
    """Where one film stands (see rooms/arr.py for the states). A hint
    never names a try the tally would refuse (rooms/arrparts.py), and a
    "grabbed" line of the history says what became of a download that is
    no longer on its way (rooms/arrbefore.py: closed)."""
    return arrbefore.closed(app, ROOM, _status(app, _numbered(movie)))


def _status(app, movie):
    ident = movie.get("id")
    tmdb = shape.whole(movie.get("tmdbId"))
    view = {"id": ident, "title": shape.clean(movie.get("title"), 120),
            "year": shape.whole(movie.get("year")) or None, "tmdb": tmdb,
            "monitored": bool(movie.get("monitored"))}
    profile = arr.profile_name(STORE, app, movie.get("qualityProfileId"))
    if profile:
        view["profile"] = profile
    rows = _queue_rows(app, ident)
    downloads = arr.queue_views(rows, app)
    history = _history(app, ident)
    events = arr.history_view(history)
    if events:                  # also for a film that is there: how it came, and what
        view["history"] = events        # a replace put in its place
    if movie.get("hasFile"):
        view["state"] = "have"
        view["file"] = {key: value for key, value in {
            "name": shape.clean(shape.field(movie, "movieFile", "relativePath"), 200),
            "size": shape.size(shape.field(movie, "movieFile", "size")),
            "quality": shape.clean(shape.field(movie, "movieFile", "quality",
                                               "quality", "name"), 40),
        }.items() if value is not None}
        view["file"].update(arrfile.inside(movie.get("movieFile")))   # its languages
        if downloads:           # the one the file came from is listed a moment longer
            kept = arr.unfinished(rows, history)[1]
            downloads = [one for one, keep in zip(downloads, kept) if keep]
        if downloads:
            view["downloads"] = downloads
            view["note"] = arr.leftover(app, ROOM, downloads, rows)
        view["hint"] = ("`butler watch.has '{\"tmdb\": %s, \"wait\": true}'` "
                        "asks the Watch room to look for new files and waits "
                        "until it shows the film." % (tmdb or "NUMBER"))
        return view
    found, lost = arr.elsewhere(app, STORE, history, rows)
    downloads += found
    state = arr.overall([row["state"] for row in downloads])
    if state:
        view["state"] = state
        view["downloads"] = downloads
        if state == "stuck":
            view["hint"] = ("`butler movies.retry` drops the stuck download, "
                            "blocklists that release and searches again. When "
                            "\"problems\" says the file is downloaded and "
                            "only the import failed, `butler movies.import` "
                            "puts it into the library by hand instead.")
        elif state == "waiting":
            view["hint"] = ("A torrent is held back for up to an hour in case "
                            "a Usenet release appears; it starts by itself "
                            "after that. `butler movies.hurry` starts it now "
                            "when the user is waiting.")
        elif state == "paused":
            view["hint"] = arr.paused_hint(STORE, app, rows, view)
        return arr.over_hint(app, ROOM, key(ident), view, KIND)
    if arr.searching(STORE, app, _is_search(ident)):
        view["state"] = "searching"
    elif not movie.get("monitored"):
        view["state"] = "not_wanted"
        view["hint"] = arr.NOT_WANTED % (ROOM, "Watch", ROOM)
    elif movie.get("isAvailable") is False:
        view["state"] = "not_released"
        view["release_dates"] = _dates(movie)
        view["hint"] = ("The film is not out for home viewing yet; the room "
                        "takes it by itself once it is.")
    else:
        view["state"] = "wanted"
        view["hint"] = WANTED
        if lost:
            view["lost"] = lost
            view["hint"] = arr.lost_hint(app, ROOM, [key(ident)], lost, history,
                                         WANTED)
    return arr.over_hint(app, ROOM, key(ident), view, KIND)


def _movie(ctx):
    ident = ctx.args.whole("id", 1, MAX_ID)
    return _numbered(STORE.one(ctx.app, "/movie/%d" % ident, "film"))
