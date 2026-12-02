# rooms/butler/app/rooms/series.py — the series room (Sonarr): find a
# series, want all of it, some seasons or single episodes, follow the
# downloads until the files are in the library, and help a download along
# when it fails. The room itself searches the indexers, hands releases to
# the Usenet client first and the torrent client second, imports the
# episodes into /library/tv (where the Watch room finds them) and searches
# again when a download fails. These errands add what a person would do in
# the room's page: look, choose seasons or episodes, pick another release,
# start a search, stop a download.
#
# This file holds the errands that only look (find, list, status, queue,
# releases), grab, and the help of all of them. The errands that fetch
# (add, wait, retry) are in rooms/seriesfetch.py, stop in seriesstop.py,
# the scope an errand works on and the status it answers in seriesscope.py
# (its lists in seriesviews.py), the releases and what each one brings in
# seriesreleases.py, the fetches' budget in seriestally.py, the pieces in
# seriesparts.py, and what the room's own page can do beyond that (delete,
# replace, a profile, the blocklist, an import by hand) in seriescare.py.
#
# A series is added with the house's own settings (the library folder, the
# profile HD-1080p unless another is named) and with nothing wanted; the
# errand then wants exactly the seasons or episodes asked for and searches
# them. Unwanting (`stop` with "unwant", `add` with "only") clears the
# room's wanted flags and nothing else: every file stays. Releases are
# listed and grabbed here only for an episode without a file or a season
# still lacking an aired one, and never while a download of the same
# episode or season is on its way: these errands fetch what is missing and
# never start a second download of the same thing. A release is judged by
# what it brings, not by what was searched: a grab that would also bring an
# episode the library has is refused. Every fetch is in the butler's tally
# (core/tally.py), so no wait and no trying goes on for ever.

from core import client as clientmod
from core import shape, tally
from core.opkit import Op, Refused

from rooms import arr, arrbefore, downloads
from rooms import seriesfetch as fetch
from rooms import seriesparts as parts
from rooms import seriesreleases as offers
from rooms import seriesscope as scopes
from rooms import seriesstop as stops
from rooms import seriestally as tallies
from rooms import seriesviews as views
from rooms import serieswords as words

ROOM = parts.ROOM
DOES = ("series: find one, want seasons or single episodes of it, follow the "
        "downloads until they are in the library (the Watch room shows them)")
SECRETS = ("SERIES_API_KEY",)
PING = "/ping"
STORE = parts.STORE
KIND = scopes.KIND                      # what this room fetches (core/ways.py)
FOUND, LISTED = 8, 60
LATE_LOOKS = 20                         # ended series whose episodes one list reads
MAX_ID = scopes.MAX_ID
MAX_SEASON, MAX_EPISODE = parts.MAX_SEASON, scopes.MAX_EPISODE
SEASON, EPISODES = words.SEASON, words.EPISODES
QUEUE_ROWS = 200                        # the room's own rows read for series.queue
RECENT = 250                            # history events read for series.queue
SERIES_ASKED = 8                        # series looked up in the clients per queue
_in_library = fetch.in_library


def key(ident, season=None, episodes=None):
    """A fetch's name in the tally: a series, a season, or episodes."""
    return scopes.Scope(ident, season, episodes).key()


def again(ident, season=None, episodes=None):
    """The command that looks at a fetch once more."""
    return scopes.Scope(ident, season, episodes).again()


def status(app, series, episodes=None, season=None):
    """Where one series stands, or one season of it (rooms/seriesscope.py)."""
    return scopes.status(app, series, scopes.Scope(series.get("id"), season),
                         episodes)


def _numbered(seasons, kept=False):
    """The numbers of a series' seasons without the specials, sorted; with
    `kept` only of those the room keeps an episode of."""
    return sorted({shape.whole(s.get("seasonNumber"), 0)
                   for s in clientmod.as_list(seasons)
                   if shape.whole(s.get("seasonNumber"), 0) > 0 and (
                       not kept or shape.whole(shape.field(
                           s, "statistics", "totalEpisodeCount"), 1) > 0)})


def _find(ctx):
    app = ctx.app
    rows = clientmod.as_list(arr.ask_database(
        STORE, app, "/series/lookup", {"term": ctx.args.text("q", 120)}))
    found = []
    for row in rows:
        tvdb = shape.whole(row.get("tvdbId"))
        if not tvdb or tvdb < 1:
            continue
        numbers = _numbered(row.get("seasons"))
        item = {"tvdb": tvdb, "title": shape.clean(row.get("title"), 120),
                "year": shape.whole(row.get("year")),
                "status": shape.clean(row.get("status"), 20),
                "network": shape.clean(row.get("network"), 60),
                "about": shape.clean(row.get("overview"), 160)}
        have = _in_library(app, tvdb)
        if have:                        # the room's own count: the seasons it keeps episodes of
            item["id"] = have["id"]
            item["in_library"] = True
            numbers = _numbered(have.get("seasons"), kept=True)
        item["seasons"] = len(numbers)
        if numbers != list(range(1, len(numbers) + 1)):     # not 1, 2, 3 ...: by the year, mostly
            item["season_numbers"] = numbers[:parts.SEASONS_PICKED]
        found.append({key: value for key, value in item.items() if value is not None})
        if len(found) >= FOUND:
            break
    return {"series": found}


def _late(app, series):
    """How many wanted episodes without an air date an ended series lacks
    (parts.late: the room's own counts leave them out); 0 when its
    episodes cannot be read right now."""
    try:
        return parts.late(parts.episodes(app, series["id"], series))
    except Refused:
        return 0


def _list(ctx):
    app = ctx.app
    query = ctx.args.text("q", 120, required=False).strip().lower()
    rows, _total = arr.queue_page(STORE, app, {"includeSeries": "false",
                                               "includeEpisode": "false"}, 200)
    busy = {}                           # one word per download, the status' own
    for view in views.downloads_view(
            rows, lambda row: {"id": parts.number(row, "seriesId")}, app=app):
        busy.setdefault(view.get("id"), []).append(view["state"])
    found, looks = [], 0
    for series in clientmod.as_list(STORE.get(app, "/series", timeout=90.0)):
        title = shape.clean(series.get("title"), 120) or ""
        if query and query not in title.lower():
            continue
        have, wanted = parts.counts(series)
        if (looks < LATE_LOOKS and series.get("monitored") and parts.ended(series)
                and type(series.get("id")) is int and wanted < shape.whole(
                    clientmod.as_dict(series.get("statistics")).get("totalEpisodeCount"), 0)):
            looks += 1                  # it may want an episode without a date: series.status counts those
            wanted += _late(app, series)
        # the list has no episodes: a series none of whose seasons is
        # wanted and that lacks nothing it wants is one the room does not
        # look for (single wanted episodes show as wanted > have)
        looked = series.get("monitored") and (wanted > have or any(
            season.get("monitored") for season in
            clientmod.as_list(series.get("seasons"))))
        state = "have" if 0 < wanted <= have else (arr.overall(busy.get(
            series.get("id"), [])) or ("not_wanted" if not looked
                                       else "not_released" if wanted == 0
                                       else "partly" if have else "wanted"))
        item = {"id": series.get("id"), "title": title,
                "year": shape.whole(series.get("year")),
                "episodes": "%d/%d" % (have, wanted), "state": state}
        found.append({key: value for key, value in item.items() if value is not None})
    found.sort(key=lambda item: item["title"].lower())
    out = shape.listing("series", found, LISTED)
    out["count"] = len(found)
    return out


def _status(ctx):
    series, scope, every = scopes.scoped(ctx)
    return scopes.status(ctx.app, series, scope, every)


def _recent(app):
    """The room's newest history events, [] when it does not say."""
    try:
        value = clientmod.as_dict(STORE.get(app, "/history", {
            "page": 1, "pageSize": RECENT, "sortKey": "date",
            "sortDirection": "descending", "includeSeries": "true",
            "includeEpisode": "true"}))
    except Refused:
        return []
    return clientmod.as_list(value.get("records"))


def _queue(ctx):
    """Every download: the room's own list, one row per download, and
    what the download clients hold of the newest grabs that the room's
    list has lost. Each series is looked up by itself, as series.status
    does it, so both show the same."""
    app = ctx.app
    rows, total = arr.queue_page(STORE, app, {"includeSeries": "true",
                                              "includeEpisode": "true"}, QUEUE_ROWS)
    recent = _recent(app)
    posted = views.queue_posted(app, rows, recent)  # the words of series.status
    shown = views.downloads_view(rows, lambda row: dict(
        arr.download_words(row, posted), id=parts.number(row, "seriesId"),
        title=shape.clean(shape.field(row, "series", "title"), 120)), app=app)
    listed = {str(row.get("downloadId") or "").upper() for row in rows}
    by_series = {}
    for row in recent:
        by_series.setdefault(parts.number(row, "seriesId"), []).append(row)
    seen, capped, asked = [], False, 0
    for ident, events in by_series.items():
        if type(ident) is not int or not any(
                grab["id"].upper() not in listed
                for grab in downloads.open_grabs(app, events)):
            continue
        if asked >= SERIES_ASKED:
            capped = True
            break
        asked += 1
        found, lost = arr.elsewhere(app, STORE, events, rows)
        capped = capped or len(found) + len(lost) >= downloads.LOOKUPS
        about = {}
        for row in events:
            about.setdefault((shape.name(row.get("sourceTitle"), 160),
                              shape.moment(row.get("date"))), set()).add(parts.label(
                shape.field(row, "episode", "seasonNumber"),
                shape.field(row, "episode", "episodeNumber")))
        title = shape.clean(shape.field(events[0], "series", "title"), 120)
        for view in found:
            labels = sorted(about.get((view.get("release"), view.get("grabbed")),
                                      set()) - {None})
            view.update({key: value for key, value in (
                ("id", ident), ("title", title),
                ("episodes", labels[:views.LABELS])) if value})
        seen += views.worded(app, found, events, posted)
    out = {"downloads": shown + seen, "count": len(shown) + len(seen)}
    if total > len(rows):
        out["rows_not_read"] = total - len(rows)
    out["note"] = (
        "One row per download; a season pack names its episodes. A row with "
        "\"seen\" was found in a download client while the room's own list "
        "had lost it; one with \"not_wanted\" is of something the room no "
        "longer looks for. `butler usenet.queue` and `butler torrents.list` "
        "show everything the clients hold, finished downloads included.")
    if capped:
        out["note"] += " " + scopes.MORE_GRABS
    return out


def _releases(ctx):
    app = ctx.app
    ident = ctx.args.whole("id", 1, MAX_ID)
    season = ctx.args.whole("season", 0, MAX_SEASON)
    number = ctx.args.whole("episode", 1, MAX_EPISODE, required=False)
    replace, via = ctx.args.flag("replace"), ctx.args.choice("via", arr.VIA, None)
    series = parts.one(app, ident)
    episodes = parts.episodes(app, ident, series)
    if number is None:
        parts.choose(series, [season])
        if not replace and offers.complete(app, episodes, season):
            raise arr.have_it()
        return offers.season_releases(app, series, season, episodes, replace, via)
    for row in episodes:
        if (type(row.get("id")) is int
                and shape.whole(row.get("seasonNumber")) == season
                and shape.whole(row.get("episodeNumber")) == number):
            if bool(row.get("hasFile")) != replace:
                raise arr.have_it() if row.get("hasFile") else Refused(
                    "no_file", "That episode has no file to replace; list its "
                    "releases without \"replace\" and take one with `butler "
                    "series.grab`.", 409)
            return offers.episode_releases(app, series, season, number,
                                           episodes, replace, via)
    raise Refused("unknown", "That season of the series has no such episode; "
                  "`butler series.status` with \"season\" lists its episodes.", 404)


def _grab(ctx):
    app = ctx.app
    given = ctx.args.whole("id", 1, MAX_ID, required=False)
    handle = ctx.args.text("release", 20)

    def check(mark):
        offers.check_grab(app, mark)
        tallies.may(app, scopes.of_mark(app, mark))

    out = arr.grab(STORE, app, handle, check=check, ident=given, key="seriesId")
    mark = app.handles.get(ROOM, handle).get("mark") or {}
    out["note"] = "Follow it with `%s`." % tallies.acted(
        app, "grab", scopes.of_mark(app, mark))
    return out


def _profiles(ctx):
    return {"profiles": [name for _, name in arr.profiles(STORE, ctx.app) if name],
            "default": STORE.profile}


OPS = [
    Op("series.find", _find, '\'{"q": "title"}\'',
       "Look a series up by title (the room asks its series database): up "
       "to eight candidates with their tvdb number.",
       details=("q: the title, best with the year.",
                "seasons counts the numbered seasons the series database "
                "lists, without the specials; when they are not numbered 1, "
                "2, 3 and so on (a series its database numbers by the year), "
                "\"season_numbers\" lists the numbers series.add takes (the "
                "first sixty). The room keeps only seasons "
                "it has an episode of, so the database's newest one may "
                "be missing after the add (series.add then says which "
                "seasons the series has; series.status shows them). A "
                "candidate in the library already carries its id and "
                "in_library: true, and its seasons are the room's own.",
                "For the newest season use series.add with \"seasons\": "
                "\"latest\" rather than a number read here."),
       example='butler series.find \'{"q": "some series"}\'', keys=("q",)),
    Op("series.add", fetch.add, '\'{"tvdb": 12345, "seasons": "all"}\'',
       "Want a series, some of its seasons or single episodes: it is added "
       "to the room when needed, what was asked for is wanted and searched. "
       "Safe to repeat.",
       details=("tvdb: the number from series.find.",
                "seasons: \"all\" (every season but the specials, the default), "
                "\"first\", \"latest\" or a list of numbers like [1, 2] (0 is "
                "the specials).",
                "season with episodes: only these episodes of that one "
                "season, like \"season\": 1, \"episodes\": [2, 3]: nothing "
                "else of the series is wanted or searched. (season alone is "
                "that one season.)",
                "only: true makes the seasons asked for the only wanted "
                "ones: every other numbered season is unwanted (the room "
                "stops looking for its episodes); nothing is deleted, every "
                "file stays in the library. Without it nothing is unwanted.",
                "profile: another quality profile than the house's (names: "
                "series.profiles); leave it out normally.", arr.NO_SEARCH_HELP % {"room": ROOM},
                "For a series in the room already it wants them again and "
                "searches them. The answer is the status (of the season or "
                "the episodes when one season was asked for) with the id, "
                "added, seasons_wanted or episodes_wanted, with only "
                "seasons_unwanted, and disk_free: the room the disk has "
                "(disk_note when it is little).",
                "\"state\": \"loading\" means the room has not loaded the "
                "episode list of a new series yet and nothing is wanted: "
                "\"check\" says whether to run the same add once more or to "
                "stop (it counts the calls)."),
       example='butler series.add \'{"tvdb": 12345, "season": 1, "episodes": [2, 3]}\'',
       keys=("tvdb", "seasons", "season", "episodes", "only", "profile", "search")),
    Op("series.list", _list, '\'{"q": "word"}\'',
       "The series of the room, by title, with episodes \"have/wanted\" and "
       "their state.",
       details=("q: only titles containing this.",
                "A series none of whose seasons is wanted is not_wanted."),
       keys=("q",)),
    Op("series.status", _status, '\'{"id": 7, "season": 1}\'',
       "Where one series (or one season, or some episodes) stands: have, "
       "partly, downloading (percent, time left), stuck (with the reasons), "
       "wanted and so on.",
       details=("id: the room's id of the series (from series.add, "
                "series.find or series.list).",
                SEASON, EPISODES, words.STATES,
                words.COUNTS, words.DOWNLOADS, words.HISTORY, arrbefore.ENDED_HELP,
                words.BLOCKED, views.FILE_HELP),
       keys=("id", "season", "episodes")),
    Op("series.wait", fetch.wait, '\'{"id": 7, "season": 1}\'',
       "One check of a fetch (a series, a season, or some episodes): it "
       "comes back when that is there or needs a decision, when nothing "
       "has moved for too long, or when this check's time is over, and "
       "says in \"check\" what to do next.",
       details=(tally.TEN + " No shell loop and no sleep is needed.", views.SWAP_HELP,
                "check.verdict: done (run the hint's command), fine (run "
                "the same wait again), slow, stalled or trouble (take the "
                "step check.what_now and the hint name), hold (nothing has "
                "aired yet), exhausted (stop; check.what_now says to "
                "report).",
                "Use the season and episodes that were asked for in "
                "series.add: the fetch is followed under them, and five "
                "tries or five failed downloads (counted apart), or the same "
                "trouble three times, end it as exhausted. A try is a retry, "
                "a grab, an import, a hurry, and wanting it again within two "
                "hours of a fetch that had spent a try or was in trouble (a "
                "stop buys no new count; check.carried says so). Another name for "
                "the same work buys nothing: what was tried for a season "
                "counts for the series, the season and each of its episodes "
                "alike. Waits that run at the same moment are one check.",
                SEASON, EPISODES,
                "minutes: 1 to 9, only when a check of another length is "
                "wanted."),
       keys=("id", "season", "episodes", "minutes")),
    Op("series.queue", _queue, "",
       "Every download the room has on its way, one row per download, with "
       "the series, the episodes (S01E02), state and problems; also what a "
       "download client holds that the room's own list has lost.",
       details=("It shows the same downloads as series.status does for one "
                "series, with the same \"download\" and \"posted\". The room "
                "lists a season pack as one row per episode; here it is one "
                "row with \"episodes\".",
                "\"posted\" comes from the room's recent history and, for an "
                "older grab, from the series' own history; that is read for "
                "four series per answer, so a row of a further one may lack "
                "it (series.status of that series has it).")),
    Op("series.releases", _releases, '\'{"id": 7, "season": 1, "episode": 3}\'',
       "What the indexers offer for a season or one episode right now (a live "
       "search; it can take a minute or two): the room's own choice first.",
       details=words.RELEASES + (arr.VIA_HELP % {"room": ROOM}, arr.BEFORE_HELP),
       keys=("id", "season", "episode", "replace", "via")),
    Op("series.grab", _grab, '\'{"release": "r-k3v9x2ab", "id": 7}\'',
       "Download exactly this release (a handle from series.releases, "
       "valid for half an hour).",
       details=("id: the series' id may be given too; the release must then "
                "be one listed for that series.",
                "Refused while anything the release brings has its file (a "
                "pack brings the whole season; series.replace takes such a "
                "release behind a second look), while nothing of it is wanted "
                "(series.add first), while a download of the same episode or "
                "season is on its way (series.stop ends it) or the room's "
                "search for it runs, and for one the disk cannot hold.",
                "A grab counts against the budget of five its season has; "
                "once that is spent it is refused. The note names the wait "
                "that follows it."),
       keys=("release", "id")),
    Op("series.retry", fetch.retry, '\'{"id": 7, "season": 1}\'',
       "Help a series (or a season, or some episodes) along: stuck "
       "downloads are dropped and their releases blocklisted, then the "
       "room searches what is still wanted and missing, season packs "
       "included.",
       details=(SEASON.replace("everything in the answer is about",
                               "it drops and searches only for"),
                EPISODES,
                "A stuck download is dropped whatever else holds: also when "
                "everything wanted is there, or nothing is wanted any more. "
                "It then starts no search and says so in \"did\"; it never "
                "wants anything again by itself (series.add does). A failed "
                "download that only the download client still holds (a row "
                "with \"seen\") is ended there.",
                "With nothing on its way it only starts a search; it starts "
                "none while the download client still holds a healthy "
                "download.",
                "force: true also drops healthy downloads and ends a healthy "
                "one only the download client holds, but never a download "
                "that also brings episodes outside what was named (a season "
                "pack, seen from one episode): \"did\" names it.",
                "Each retry counts against the budget of five its season "
                "has; once that is spent a retry is refused and says what "
                "is left to do."),
       keys=("id", "season", "episodes", "force")),
    Op("series.stop", stops.stop, '\'{"id": 7, "season": 1, "unwant": true}\'',
       "End the downloads of a series (or of a season, or of some "
       "episodes): they are taken out of the room's list and out of the "
       "download client with their data. Nothing is searched again and, "
       "without \"block\": true, nothing is blocklisted.",
       details=(SEASON.replace("everything in the answer is about",
                               "only the downloads of"),
                EPISODES,
                "A download that also brings other episodes (a season pack, "
                "seen from one episode) is left alone and named in \"did\": "
                "stop the season or the series to end it.",
                "unwant: true also tells the room to stop looking: for "
                "anything of the series, for that season, or for those "
                "episodes. A search for it that is still queued is "
                "cancelled. One that runs already cannot be and still takes "
                "its releases: the stop waits up to two minutes for it to "
                "end and ends what it took. Only when it still runs then "
                "does \"check\" say to run the same stop once more (it "
                "counts the calls). Nothing is deleted, every file stays; "
                "series.add wants it again.",
                "What stays wanted is taken again by the room only when a "
                "release is newly posted or a search is started; a search "
                "that is still queued stays without unwant, and \"did\" "
                "says so. The answer is the status of what was named, with "
                "\"did\".", arr.BLOCK_HELP % {"room": ROOM}),
       keys=("id", "season", "episodes", "unwant", "block")),
    Op("series.profiles", _profiles, "",
       "The room's quality profiles by name and the one the house uses."),
]
