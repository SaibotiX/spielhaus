# rooms/butler/app/rooms/seriesparts.py — what the series errands
# (rooms/series.py and its siblings) are made of: the room's Store, the
# labels (S01E02), the counts and seasons a status shows, which episodes,
# downloads and history events belong to one season, the words of the
# hints, series.add's "seasons" argument, and wanting and unwanting
# seasons. No errand lives here and nothing here is in the registry.
#
# Unwanting only clears the room's "monitored" flags of a season and of its
# episodes that have no file: nothing here deletes a file, an episode or a
# series, and an episode that has its file keeps its flag.

from core import client as clientmod
from core import shape
from core.opkit import Refused

from rooms import arr

ROOM = "series"
STORE = arr.Store(ROOM, "/api/v3", "SERIES_API_KEY", "HD-1080p")
MAX_SEASON = 9999                       # a series numbered by the year has seasons like 1987
MONITOR_CHUNK = 500
UNDATED = "undatedAired"                # the butler's mark on a row: no air date, series ended
SEASONS_PICKED = 60
CHOICES = ("all", "first", "latest")

HINTS = {       # a "%s" takes the arguments that name the scope
    "stuck": "`butler series.retry '%s'` drops the stuck downloads, "
             "blocklists those releases and searches again for what is "
             "still wanted.",
    "waiting": "A torrent is held back for up to an hour in case a Usenet "
               "release appears; it starts by itself after that. Only when "
               "the user is waiting: `butler series.hurry '%s'` starts it "
               "now.",
    "not_released": "No wanted episode has aired yet; the room takes them "
                    "once they air. `butler series.add` wants more seasons.",
    # ... and when the series database names no date for any of them
    "no_date": " The series database gives no air date for what is wanted "
               "here, so nobody can say when that is: there is no date to "
               "tell the user.",
    "not_wanted": arr.NOT_WANTED % (ROOM, "Watch", ROOM),
}
IMPORT_FIRST = (
    "The file is downloaded and only the room's import of it failed "
    "(\"problems\" says why): `butler series.import '%s'` lists it and puts "
    "it into the library by hand. Only when that shows nothing usable: "
    "`butler series.retry '%s'` drops the download, blocklists its release "
    "and searches again.")
SEARCH_AGAIN = (
    "Nothing is on its way.%s `butler series.retry '%s'` makes the room "
    "search %s again and take what it accepts, season packs included; "
    "`series.releases` with the same id and a season shows what the "
    "indexers offer, sorted by the episode each row is for (pick one with "
    "`series.grab`). By itself the room only takes a release that is newly "
    "posted.")
HAVE = ("`butler watch.has '{\"tvdb\": %s, \"wait\": true, \"episodes\": "
        "%d}'` asks the Watch room to look for new files and waits until it "
        "shows that many episodes.")
TWICE = (" A Usenet download needs about twice its size free on the disk "
         "while it is unpacked (disk_free).")


def label(season, episode=None):
    season, episode = shape.whole(season), shape.whole(episode)
    if season is None:
        return None
    return "S%02d" % season + ("" if episode is None else "E%02d" % episode)


def labels(season, numbers, cap=8):
    """The episodes `numbers` of a season as a row names them, all of them:
    a run of numbers by its two ends ("S01E04 to S01E17"), and what goes
    past `cap` pieces counted ("and 3 more episodes"). A row that says
    what would be deleted or replaced must never name fewer episodes than
    it means."""
    runs = []
    for n in sorted(set(numbers)):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    words = [label(season, first) if first == last else "%s%s%s" % (
        label(season, first), " to " if last - first > 1 else ", ",
        label(season, last)) for first, last in runs]
    more = sum(last - first + 1 for first, last in runs[cap:])
    return ", ".join(words[:cap]) + (
        " and %d more episode%s" % (more, "" if more == 1 else "s") if more else "")


def number(row, key):
    """row[key] when it is a whole number, else None. An id of another
    kind (a list, an object) is left out: it is never looked up, and
    never a key."""
    value = row.get(key)
    return value if type(value) is int else None


def row_season(row):
    """The season a queue row is for, None when it does not say."""
    episode = clientmod.as_dict(row.get("episode"))
    return shape.whole(shape.field(episode, "seasonNumber",
                                   default=row.get("seasonNumber")))


def row_label(row):
    """"S01E02" for a queue row (or "S01" for a season pack)."""
    episode = clientmod.as_dict(row.get("episode"))
    return label(row_season(row), episode.get("episodeNumber"))


def counts(obj):
    """(episodes with a file, wanted episodes that have aired) of a series
    or of one of its seasons."""
    stats = clientmod.as_dict(obj.get("statistics"))
    return (shape.whole(stats.get("episodeFileCount"), 0),
            shape.whole(stats.get("episodeCount"), 0))


def season_obj(series, number):
    """The season `number` of a series as the room gave it ({} for none)."""
    for season in clientmod.as_list(series.get("seasons")):
        if shape.whole(season.get("seasonNumber")) == number:
            return season
    return {}


def scope_counts(series, season):
    """(have, wanted) of the whole series, or of one season."""
    return counts(series if season is None else season_obj(series, season))


def one(app, ident):
    return STORE.one(app, "/series/%d" % ident, "series")


def ended(series):
    """True for a series its database calls ended."""
    return series.get("ended") is True \
        or str(series.get("status") or "").lower() == "ended"


def episodes(app, ident, series=None):
    """The episode rows of a series. With `series` (the room's own row of
    it, for an errand that reads what has aired): an episode its database
    gives no air date has aired when the series has ended. The room never
    counts such an episode as aired and never searches for it by itself,
    so its status would say "not released" and its wait "hold: tell the
    user the dates" for ever. Its row is marked here: aired() reads the
    mark, and late() counts what the room's own counts leave out."""
    rows = clientmod.as_list(STORE.get(app, "/episode", {"seriesId": ident},
                                       timeout=60.0))
    if series is not None and ended(series):
        for row in rows:
            if isinstance(row, dict) and not row.get("airDateUtc"):
                row[UNDATED] = True
    return rows


def late(rows, season=None):
    """How many wanted episodes without a file the room's own counts leave
    out (it counts only what has a date behind it or a file): the rows
    episodes() marked, of one season with `season`."""
    return sum(1 for row in rows if isinstance(row, dict) and row.get(UNDATED)
               and row.get("monitored") and not row.get("hasFile")
               and season in (None, shape.whole(row.get("seasonNumber"))))


def queue_rows(app, ident):
    return arr.queue_details(STORE, app, {"seriesId": ident,
                                          "includeEpisode": "true"})


def history(app, ident):
    return clientmod.as_list(STORE.get(app, "/history/series",
                                       {"seriesId": ident}))


def in_season(rows, season):
    """The episodes (or queue rows) of one season; all of them for None."""
    if season is None:
        return list(rows)
    return [row for row in rows if row_season(row) == season]


def history_of(rows, every, season=None, ids=None):
    """The history events of one season, or of the episodes `ids`; an
    event counts only when its episode says so. All events for neither."""
    if season is None and ids is None:
        return list(rows)
    if ids is None:
        ids = {row.get("id") for row in every if type(row.get("id")) is int
               and shape.whole(row.get("seasonNumber")) == season}
    return [row for row in rows if type(row.get("episodeId")) is int
            and row["episodeId"] in ids]


def aired(app, row):
    """True for an episode that has aired: its date lies behind, or it has
    none and its series has ended (episodes() marks such a row)."""
    return bool(row.get(UNDATED)) or (
        arr.seconds_since(app, row.get("airDateUtc")) or 0) > 0


def lacking(app, rows):
    """The wanted episodes that have aired and have no file, by season
    and number."""
    return sorted((row for row in rows
                   if type(row.get("seasonNumber")) is int
                   and type(row.get("episodeNumber")) is int
                   and row.get("monitored") and not row.get("hasFile")
                   and aired(app, row)),
                  key=lambda row: (row["seasonNumber"], row["episodeNumber"]))


def missing(app, rows):
    """"S01E03" for every wanted episode that has aired and has no file."""
    return [label(row["seasonNumber"], row["episodeNumber"])
            for row in lacking(app, rows)]


def looked_for(series, rows):
    """False when the room looks for nothing of these episodes: the
    series is not wanted, or none of them is (an empty list, a new series
    still loading, counts as looked for)."""
    return bool(series.get("monitored")) and (
        not rows or any(row.get("monitored") for row in rows))


def unsought(app, series, rows):
    """The aired episodes of a season that have no file and that the room
    does not look for (all of the lacking ones, when none of them is
    wanted; [] when the room looks for one of them). The room counts such
    a season as complete (it counts only what is wanted or there)."""
    lack = [row for row in rows if aired(app, row) and not row.get("hasFile")]
    if series.get("monitored") and any(row.get("monitored") for row in lack):
        return []
    return lack


def given_up(app, series, rows):
    """True for a season the room looks for nothing of although aired
    episodes of it have no file: the room counts it as complete, for the
    user it is not there. A season of which single episodes are wanted
    and all of those are there is not given up: the room has what it
    looks for (seriesscope.py says which episodes it does not look for)."""
    return bool(unsought(app, series, rows)) and not looked_for(series, [
        row for row in rows if row.get("hasFile")] or [{}])


def is_search(ident, every, season=None):
    """match(name, body) for arr.searching: a search of the series, of
    the season, or of one of its episodes."""
    ids = {row.get("id") for row in in_season(every, season)
           if type(row.get("id")) is int}

    def match(name, body):
        if name == "SeriesSearch":
            return body.get("seriesId") == ident
        if name == "SeasonSearch":
            return body.get("seriesId") == ident and (
                season is None or body.get("seasonNumber") == season)
        if name == "EpisodeSearch":
            asked = body.get("episodeIds")
            return isinstance(asked, list) and any(
                type(one) is int and one in ids for one in asked)
        return False
    return match


def seasons_view(series, only=None, every=()):
    """The seasons of a series as a status shows them (one season with
    `only`). A series that is not wanted as a whole wants nothing: its
    seasons then say so and count only what is there, whatever flags the
    room still keeps for them. `every`: the series' episode rows, for the
    wanted episodes the room's own counts leave out (late())."""
    shown, live = [], bool(series.get("monitored"))
    for season in sorted(clientmod.as_list(series.get("seasons")),
                         key=lambda s: shape.whole(s.get("seasonNumber"), -1)):
        number = shape.whole(season.get("seasonNumber"))
        if number is None or number < 0 or (only is not None and number != only):
            continue
        if number == 0 and not season.get("monitored") and only is None:
            continue
        have, wanted = counts(season)
        wanted += late(every, number)
        shown.append({"season": number,
                      "monitored": live and bool(season.get("monitored")),
                      "have": have, "wanted": wanted if live else have,
                      "total": shape.whole(shape.field(
                          season, "statistics", "totalEpisodeCount"), 0)})
    return shown


# -- choosing and wanting seasons --------------------------------------------------

def wish(ctx):
    """series.add's "seasons" argument: one of CHOICES or sorted season
    numbers."""
    value = ctx.args.raw("seasons", "all")
    if value in CHOICES:
        return value
    # a wrong word gets the same sentence as a wrong list: "one of all,
    # first, latest" left the numbers out
    numbers = value if isinstance(value, list) and len(value) <= SEASONS_PICKED else []
    if not numbers or any(type(n) is not int or not 0 <= n <= MAX_SEASON
                          for n in numbers):
        raise Refused("bad_args", "“seasons” of series.add must be \"all\", "
                      "\"first\", \"latest\" or a list of season numbers from "
                      "0 to %d; see `butler help series.add`." % MAX_SEASON)
    return sorted(set(numbers))


def present(series, every=None):
    """The seasons a series has, sorted. With `every` (its episode rows as
    the room has loaded them) only the seasons the room keeps an episode
    of: the series database can list one that is still empty."""
    held = None if every is None else {
        shape.whole(row.get("seasonNumber")) for row in every}
    return sorted({n for n in (shape.whole(s.get("seasonNumber")) for s in
                               clientmod.as_list(series.get("seasons")))
                   if n is not None and 0 <= n <= MAX_SEASON
                   and (held is None or n in held)})


def named(numbers):
    return "season%s %s" % ("s" if len(numbers) > 1 else "", ", ".join(
        "0 (specials)" if n == 0 else str(n) for n in numbers)) \
        if numbers else "no season listed yet"


def choose(series, wish, every=None):
    """The season numbers `wish` ("all", "first", "latest" or a list)
    means; a season the series lacks is refused. With `every` (the
    episode rows the room has loaded) a season counts only when the room
    keeps an episode of it."""
    there = present(series, every)
    numbered = [n for n in there if n > 0]
    if isinstance(wish, str):
        chosen = {"all": numbered, "first": numbered[:1], "latest": numbered[-1:]}[wish]
    else:
        absent = [n for n in wish if n not in there]
        if absent:
            raise Refused("unknown", "The series has no such season%s; it "
                          "has %s." % (" (%d of the %d asked for)" % (
                              len(absent), len(wish)) if len(wish) > 1 else "",
                              named(there)), 404)   # the number is not repeated
        chosen = wish
    if not chosen:
        raise Refused("unknown", "The series has no numbered season yet (it "
                      "has %s), so there is nothing to want. Tell the user; "
                      "the room learns a new season by itself when its series "
                      "database lists one." % named(there), 404)
    return chosen


def monitor(app, ids, value):
    """Set the wanted flag of episodes (by their ids)."""
    for start in range(0, len(ids), MONITOR_CHUNK):
        STORE.put(app, "/episode/monitor",
                  {"episodeIds": ids[start:start + MONITOR_CHUNK], "monitored": value})


def set_wanted(app, ident, every, want=(), unwant=()):
    """Want the seasons in `want` (all their episodes) and unwant those in
    `unwant` (their episodes without a file, and the season's own flag) in
    one change of the series. Nothing is deleted. The seasons of `unwant`
    that were wanted before, sorted."""
    def season_of(row):
        return shape.whole(row.get("seasonNumber"))

    on = [row["id"] for row in every if type(row.get("id")) is int
          and season_of(row) in want]
    off = [row for row in every if type(row.get("id")) is int
           and season_of(row) in unwant and row.get("monitored")
           and not row.get("hasFile")]
    monitor(app, on, True)
    monitor(app, [row["id"] for row in off], False)
    series = one(app, ident)
    seasons = clientmod.as_list(series.get("seasons"))
    dropped = {season_of(row) for row in off} | {
        season_of(s) for s in seasons
        if season_of(s) in unwant and s.get("monitored")}
    if not want and not dropped:
        return []
    changed = dict(series)
    changed["seasons"] = [
        dict(s, monitored=True) if season_of(s) in want
        else dict(s, monitored=False) if season_of(s) in unwant else s
        for s in seasons]
    if want:
        changed["monitored"] = True
    STORE.put(app, "/series/%d" % ident, changed)
    return sorted(dropped)
