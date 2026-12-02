# rooms/butler/app/rooms/seriesfetch.py — the series errands that fetch:
# add (want seasons, or single episodes of one season), wait and retry
# (stop is rooms/seriesstop.py). Their help is in rooms/series.py, the scope
# they work on and the status they answer in rooms/seriesscope.py.
#
# Every fetch is in the butler's tally (core/tally.py), under the key of
# its scope: `add` begins one, `wait` checks it on the tally's schedule,
# `retry` counts against its budget, `stop` ends it. So no wait goes on for
# ever: a download that stays stuck through its retries ends "exhausted".
#
# What these errands hold to:
#   - add wants exactly what it names: for a series that was unwanted as a
#     whole it first clears the flags left from before, or putting the
#     series' own flag back would want every earlier season again; and for
#     a new series it waits until the room is through with loading it,
#     because the room unwants everything once more at the end of that;
#   - retry drops what is stuck first, whatever the counts say (also a
#     failed download that only the download client still holds), and then
#     searches only what is wanted and missing. It never wants anything
#     again by itself, and a drop never makes the room search by itself
#     (the room's own search after a failure does not ask what is wanted).
#     It asks the tally first whether the budget is spent;
#   - a download that also brings episodes outside the scope (a season
#     pack seen from one episode) is not ended by a forced retry while it
#     is healthy;
#   - wanting something again within two hours of a fetch that ended in
#     trouble counts as a try, and that try is the season's too
#     (rooms/seriestally.py: began).

import json

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import arr, downloads
from rooms import seriesparts as parts
from rooms import seriesscope as scopes
from rooms import seriestally as tallies
from rooms import seriesviews as views

ROOM, STORE, KIND = parts.ROOM, parts.STORE, scopes.KIND
MAX_ID = scopes.MAX_ID
SEASON_SEARCHES = 6                     # more seasons: one SeriesSearch
SEARCHED_AT_ONCE = 200                  # episodes named in one search
LOAD_EVERY = 2.0                        # a new series' episode list
LOAD_MAX = 40.0
LOADING = {
    "fine": "The room is still loading this series' episode list, so "
            "nothing is wanted yet. Run the same series.add once more: it "
            "wants what was asked for as soon as the list is there.",
    "exhausted": "Stop: %(why)s, so nothing of it could be wanted. The "
                 "series is in the room with nothing wanted; `butler "
                 "series.health` says whether the room reaches its series "
                 "database, and `butler series.delete` takes the series out "
                 "again. %(way)s",
}

def in_library(app, tvdb):
    rows = clientmod.as_list(STORE.get(app, "/series", {"tvdbId": tvdb}))
    return rows[0] if rows and type(rows[0].get("id")) is int else None


def _want_series(app, ident):
    series = parts.one(app, ident)
    if not series.get("monitored"):
        series["monitored"] = True
        STORE.put(app, "/series/%d" % ident, series)


def _select(app, ident, chosen, every, dropped=(), search=True):
    """Want the chosen seasons, unwant the `dropped` ones, and search the
    chosen (not with `search` false: the caller picks a release by hand);
    the seasons that were unwanted."""
    unwanted = parts.set_wanted(app, ident, every, want=chosen, unwant=dropped)
    if not search:
        return unwanted
    if len(chosen) <= SEASON_SEARCHES:
        for number in chosen:
            arr.command(STORE, app, {"name": "SeasonSearch", "seriesId": ident,
                                     "seasonNumber": number})
    else:
        arr.command(STORE, app, {"name": "SeriesSearch", "seriesId": ident})
    return unwanted


def _due(app, rows):
    """The ids of the wanted episodes that have aired and have no file."""
    return [row["id"] for row in parts.lacking(app, rows)
            if type(row.get("id")) is int]


def _want_episodes(app, series, scope, every, stale, search=True):
    """Want the scope's episodes and search those that have aired and
    have no file (not with `search` false); True when a search was
    started. The season's own flag is left as it is: wanting two episodes
    wants no others. `stale`: the series was not wanted as a whole, so it
    first loses the flags left from before."""
    mine = scope.mine(every)
    if stale:
        parts.set_wanted(app, scope.ident, every, unwant=parts.present(series))
    parts.monitor(app, sorted(scope.ids(every)), True)
    _want_series(app, scope.ident)
    due = [row["id"] for row in mine if type(row.get("id")) is int
           and not row.get("hasFile") and parts.aired(app, row)]
    if due and search:
        arr.command(STORE, app, {"name": "EpisodeSearch", "episodeIds": due})
    return bool(due) and search


def _refreshing(app, ident):
    """True while the room loads this series' data (its own command list
    has a refresh of it queued or running)."""
    def match(name, body):
        listed = body.get("seriesIds")
        return name == "RefreshSeries" and (body.get("seriesId") == ident or (
            isinstance(listed, list) and ident in listed))
    return arr.searching(STORE, app, match)


def _loading(ctx, series, added, asked):
    """The answer of an add whose series has no episode list yet. The
    cause is looked at first: when the room is not loading the list any
    more, a refresh is started. The calls are counted (tally.repeat), so
    this answer comes a few times and then says to stop."""
    app, ident = ctx.app, series["id"]
    view = scopes.status(app, series, scopes.Scope(ident), [])
    view.update(added=added, state="loading")
    view.pop("hint", None)
    if not _refreshing(app, ident):
        arr.command(STORE, app, {"name": "RefreshSeries", "seriesId": ident})
        view["did"] = ["the room was not loading the list any more: a refresh "
                       "of the series was started"]
    view["check"] = tally.repeat(
        ctx, "series:%d:add" % ident, "loading",
        "butler series.add '%s'" % json.dumps(asked), kind=KIND, says=LOADING)
    return view


def add(ctx):
    app = ctx.app
    tvdb = ctx.args.whole("tvdb", 1, MAX_ID)
    season = ctx.args.whole("season", 0, parts.MAX_SEASON, required=False)
    numbers = scopes.numbers_of(ctx)
    only = ctx.args.flag("only")
    profile = ctx.args.text("profile", 60, required=False) or None
    search = ctx.args.flag("search", True)      # false: a release is picked by hand
    if numbers is not None and (season is None or only or ctx.args.has("seasons")):
        raise Refused("bad_args", "“episodes” of series.add goes with “season” "
                      "(the one season they are in) and without “seasons” or "
                      "“only”; see `butler help series.add`.")
    if season is not None and ctx.args.has("seasons"):
        raise Refused("bad_args", "series.add takes “season” (one) or “seasons” "
                      "(several), not both; see `butler help series.add`.")
    wish = [season] if season is not None else parts.wish(ctx)
    series = in_library(app, tvdb)
    added = series is None
    if added:
        rows = clientmod.as_list(arr.ask_database(
            STORE, app, "/series/lookup", {"term": "tvdb:%d" % tvdb}))
        if not rows or shape.whole(rows[0].get("tvdbId")) != tvdb:
            raise Refused("unknown", "No series has that tvdb number; `butler "
                          "series.find` gives the numbers.", 404)
        chosen = parts.choose(rows[0], wish)
        body = dict(rows[0])
        body.update({"qualityProfileId": arr.profile_id(STORE, app, profile),
                     "rootFolderPath": arr.root_folder(STORE, app)["path"],
                     "monitored": True, "seasonFolder": True,
                     "addOptions": {"monitor": "none",
                                    "searchForMissingEpisodes": False,
                                    "searchForCutoffUnmetEpisodes": False}})
        series = clientmod.as_dict(STORE.post(app, "/series", body, timeout=60.0))
        if type(series.get("id")) is not int:
            raise clientmod.refusal("bad_answer", ROOM)
    else:
        chosen = parts.choose(series, wish)
    ident = series["id"]

    def loaded():
        """The episode list, for a new series only once the room is through
        with loading it: the room applies the add's own option (want
        nothing) at the end of that, and would unwant a moment later what
        this errand wants."""
        rows = parts.episodes(app, ident, series)
        return rows if rows and not (added and _refreshing(app, ident)) else []

    every = arr.poll(app, loaded, LOAD_EVERY, LOAD_MAX)
    if not every:
        asked = {key: value for key, value in (
            ("tvdb", tvdb), ("seasons", None if season is not None else wish),
            ("season", season), ("episodes", numbers), ("only", only or None),
            ("search", None if search else False))
            if value is not None}
        return _loading(ctx, series, added, asked)
    app.tally.close(ROOM, "series:%d:add" % ident)
    unwanted, stale = [], not added and not series.get("monitored")
    scope = scopes.Scope(ident, season, numbers)
    try:
        # what the room itself has, now that it has loaded the series: its
        # series database can list a season the room keeps no episode of
        chosen = parts.choose(series, wish, every)
        scope.check(every)
    except Refused as refused:
        raise Refused(refused.error, refused.sentence + (
            " The series was added to the room with nothing wanted (id "
            "%d)." % ident if added else ""), refused.status) from None
    if numbers is None:             # one season asked for: the answer is about it
        scope = scopes.Scope(ident, chosen[0] if len(chosen) == 1 else None)
    if not added and not scopes.stand(app, series, scope, scope.mine(every))[2]:
        # wanting it again is one more try: a fetch that has spent its
        # budget is not started anew by an add (nothing is sent)
        tallies.may(app, scope, chosen)
    if numbers is not None:
        searched = _want_episodes(app, series, scope, every, stale, search)
    else:
        # "only", and a series that was not wanted as a whole: what was not
        # asked for is unwanted, or the series' flag would want it again
        dropped = [n for n in parts.present(series) if n not in chosen
                   and (n > 0 or stale)] if only or stale else []
        unwanted = _select(app, ident, chosen, every, dropped, search)
        for number in unwanted:
            tallies.closed(app, scopes.Scope(ident, number))
        searched = search
    view = scopes.status(app, parts.one(app, ident), scope)
    if searched:
        arr.searched(view)
    elif not search:
        arr.unsearched(view, ROOM)
    view["added"] = added
    if numbers is not None:
        view["episodes_wanted"] = [parts.label(season, n) for n in numbers]
    else:
        view["seasons_wanted"] = chosen
    if only:
        view["seasons_unwanted"] = unwanted
    if view["state"] != "have":
        tallies.began(app, scope, view, chosen)
    # the way is said also of what is complete: an episode that airs later
    # is fetched by it, and an add with the search takes an older word back
    tallies.way(app, scope, chosen, wish == "all", not search)
    return arr.disk_note(STORE, app, view)


def wait(ctx):
    app = ctx.app
    minutes = ctx.args.whole("minutes", 1, arr.WAIT_MAX, required=False)
    try:
        series, scope, every = scopes.scoped(ctx)
    except Refused as refused:
        if refused.error == "unknown":
            tallies.gone(ctx)           # nothing of it is followed any more
        raise
    def read():
        return scopes.status(app, parts.one(app, series["id"]), scope)
    # a replacement the butler grabbed for this very scope is followed first
    swapped = arr.waited(ctx, ROOM, scope.key(), read, lambda: scope.history(
        parts.history(app, series["id"]), every), scope.again(), minutes)
    if swapped is not None:
        return swapped
    # a key that is waited on for the first time goes on with what the
    # work has spent under another one
    tallies.carried(app, scope, parts.present(series))
    view = arr.follow(ctx, scope.key(), read, scope.again(), KIND, minutes,
                      ways=scope.ways())
    if view["check"]["verdict"] == "done":
        # what was followed inside it is there too, and its season owes nothing
        tallies.arrived(app, scope, parts.present(series))
    return view


def _upper(row):
    return str(row.get("downloadId") or "").upper()


def _carried(scope, download, queue, history, every):
    """The labels of the episodes outside the scope that one download
    (its id, upper case) also brings."""
    if scope.season is None or not download:
        return []
    ids = scope.ids(every)
    outside = {parts.number(row, "episodeId") for row in list(queue) + list(history)
               if _upper(row) == download} - ids - {None}
    return sorted(parts.label(row.get("seasonNumber"), row.get("episodeNumber"))
                  for row in every if parts.number(row, "id") in outside)


def _drop(app, rows):
    """Drop downloads (queue rows) and blocklist their releases, each
    download once; the lines for "did". The room is told not to search
    again by itself: its own search after a failed download does not ask
    whether the episodes are still wanted."""
    seen, did = set(), []
    for row in rows:
        if type(row.get("id")) is not int or (_upper(row) or row["id"]) in seen:
            continue                    # a pack: one download, a row per episode
        seen.add(_upper(row) or row["id"])
        did += arr.drop(STORE, app, row, again=False)
    return did


def _held(app, mine, queue):
    """What only a download client still holds of the scope: [(the row
    arr.elsewhere gives for it, its download id in upper case)]. `mine`
    are the scope's history rows. The id is the one of the grab that has
    no outcome (views.open_ids), never the one of a failed download with
    the same name; "" when the grab cannot be told."""
    seen, _lost = arr.elsewhere(app, STORE, mine, queue)
    named = views.open_ids(app, mine)
    return [(view, named.get((view.get("release"), view.get("grabbed")), "").upper())
            for view in seen]


def _search(app, series, scope, every, also=()):
    """Search what the scope still wants and lacks (and, for episodes,
    the wanted episodes `also` that a dropped pack carried); the line for
    "did", or None when there is nothing to search."""
    mine = scope.mine(every)
    due = _due(app, mine)
    ident = scope.ident
    if scope.numbers is not None:
        due += [one for one in _due(app, [row for row in every
                                          if parts.number(row, "id") in also])
                if one not in due]
    if not due:
        return None
    if scope.numbers is not None:
        arr.command(STORE, app, {"name": "EpisodeSearch",
                                 "episodeIds": due[:SEARCHED_AT_ONCE]})
    elif scope.season is not None:
        arr.command(STORE, app, {"name": "SeasonSearch", "seriesId": ident,
                                 "seasonNumber": scope.season})
    else:
        arr.command(STORE, app, {"name": "SeriesSearch", "seriesId": ident})
        # the room's search of a series leaves out a season whose own flag
        # is off, also when single episodes of it are wanted
        seasons = clientmod.as_list(series.get("seasons"))
        off = {shape.whole(s.get("seasonNumber")) for s in seasons
               if not s.get("monitored")}
        single = [row["id"] for row in parts.lacking(app, mine)
                  if row["seasonNumber"] in off and type(row.get("id")) is int]
        if single and len(off) < len(seasons):
            arr.command(STORE, app, {"name": "EpisodeSearch",
                                     "episodeIds": single[:SEARCHED_AT_ONCE]})
    return "search started"


def retry(ctx):
    app = ctx.app
    series, scope, every = scopes.scoped(ctx)
    force = ctx.args.flag("force")
    ident = series["id"]
    tallies.may(app, scope, parts.present(series))      # before anything is sent
    # ... or dropped. Only a cancelled download of these very episodes
    # holds their search up (rooms/arrqueue.py: settle)
    arr.settle(STORE, app, {"seriesId": ident} if scope.season is None else {
        "episodeIds": sorted(scope.ids(every))}, True)
    _have, _wanted, done, rest = scopes.stand(app, series, scope, scope.mine(every))
    queue = parts.queue_rows(app, ident)
    history = parts.history(app, ident)
    mine = scope.history(history, every)
    held = _held(app, mine, queue)
    rows = scope.rows(queue, every)

    def shared(download):
        return _carried(scope, download, queue, history, every)

    # what is stuck goes first, whatever the counts say: in the room's list
    # and in a download client the list has lost. With "force" what is
    # healthy goes too, but not a download that also brings other episodes.
    stuck = [row for row in rows if arr.queue_state(row) == "stuck"]
    well = [row for row in rows if row not in stuck]
    going = stuck + [row for row in well if force and not shared(_upper(row))]
    ending = [download for view, download in held
              if view.get("state") == "stuck" or (force and not shared(download))]
    did = _drop(app, going)
    if ending:
        did += downloads.end_seen(app, STORE, [
            row for row in mine if _upper(row) in ending], queue)
    others = sorted({label for download in {_upper(row) for row in going}
                     | set(ending) for label in shared(download)})
    if others:
        did.append("that download also carried %s" % ", ".join(others[:8]))
    left = [row for row in well if row not in going]
    waits = [view for view, download in held if download not in ending]
    alone = sorted({arr.named(row.get("title"), 120) or "a download"
                    for row in left if force} | {
                        view.get("release") or "a download" for view in waits
                        if force})
    quiet = ["left alone: %s is one healthy download that also brings episodes "
             "outside %s; a forced retry of the whole season drops it"
             % (name, scope.named()) for name in alone]
    why = searched = None
    if done:
        why = "every wanted episode is in the library already"
    elif not series.get("monitored") or rest == "not_wanted":
        why = ("the room does not look for %s (it was unwanted); `butler "
               "series.add` wants it again" % scope.named())
    elif rest == "not_released":
        why = "no wanted episode of %s has aired yet" % scope.named()
    elif waits and not force:
        # the download client holds it (or cannot be asked): a new search
        # now would fetch the same episodes a second time
        why = ("the download client still holds a download of this "
               "(\"downloads\" shows it): `%s` follows it, and \"force\": "
               "true ends it there and searches again" % scope.again())
    elif left and not did and not force:
        why = ("downloads are on their way and none is stuck (\"force\": true "
               "drops them anyway)")
    elif not (force and (left or waits)):
        carried = {parts.number(row, "episodeId") for row in list(queue) + list(history)
                   if _upper(row) in {_upper(one) for one in going} | set(ending)}
        searched = _search(app, series, scope, every, carried)
        if searched:
            did.append(searched)
        else:
            why = "no wanted episode of %s is missing" % scope.named()
    if did:
        seasons = {parts.row_season(row) for row in going} | {
            shape.whole(row.get("seasonNumber")) for row in parts.lacking(
                app, scope.mine(every))} if scope.season is None else ()
        tallies.acted(app, "retry", scope, set(seasons) - {None})
    did += quiet
    if why:
        did.append(("no search: " if did else "nothing: ") + why)
    view = scopes.status(app, parts.one(app, ident), scope)
    if searched:
        arr.searched(view)
    view["did"] = did
    return view
