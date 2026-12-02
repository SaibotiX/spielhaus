# rooms/butler/app/rooms/seriesstop.py — series.stop: end the downloads of a
# series, of a season or of some episodes, and with "unwant" tell the room
# to stop looking for them. Its help is in rooms/series.py, the scope it
# works on and the status it answers in rooms/seriesscope.py. Nothing here
# deletes a file, and only "block": true blocklists a release: that of a
# download the stop itself ends, never one a search took while the stop
# waited for that search (nobody judged it).
#
# What it holds to:
#   - a download that also brings episodes outside the scope (a season pack
#     seen from one episode) is left alone and named;
#   - stop with "unwant" also cancels a search that is still queued. One
#     that runs already cannot be cancelled, and it takes its releases
#     whatever was unwanted meanwhile: the room decided what to take when
#     the search began, and a stop that returned at once would leave those
#     downloads to come in afterwards. So it waits for the
#     running search to end (two minutes at most) and then ends what that
#     search took; only when the search still runs after that does it say
#     "once more", and how often it says so is counted (tally.repeat).
#   - a stop ends the butler's follow of the fetch, whatever else it does:
#     its answer says so when a fetch was followed and the room still wants
#     what was stopped.

from core import tally

from rooms import arr, arrcare, downloads
from rooms import seriesparts as parts
from rooms import seriesscope as scopes
from rooms import seriestally as tallies

ROOM, STORE, KIND = parts.ROOM, parts.STORE, scopes.KIND
SEARCH_WAIT = 120.0                     # how long a stop waits for a running search to end
SEARCH_EVERY = 5.0
STILL_SEARCHING = ("a search that covers this was not cancelled (it runs "
                   "already, or it is for more than this) and had not ended "
                   "after %s: it may still take a release")
STAYS_WANTED = ("a search for this is still queued or runs, and it stays "
                "wanted: the search may take a release, which `%s` follows; "
                "`butler series.stop '%s'` cancels a queued search and "
                "unwants it")
# A stop of a wanted episode with nothing on its way still ends its row in
# `butler pending` while the room goes on wanting it, so the answer says so.
UNFOLLOWED = ("the butler no longer follows it: its row has left `butler "
              "pending`")
STILL_WANTED = (". The room still wants it and takes a release that is newly "
                "posted: `%s` follows it again, and `butler series.stop '%s'` "
                "makes the room stop looking")
SEARCH_ENDS = {
    "fine": "A search that covers this could not be cancelled and still "
            "runs; it may take a release. Run `%(again)s` once more: it "
            "waits for that search again and ends what it took.",
    "exhausted": "Stop asking: %(why)s. `butler series.status` shows whether "
                 "a download of it came after all (its hint then names the "
                 "stop), and `butler series.health` what the room says about "
                 "itself. Tell the user that the room's search does not end.",
}


def _upper(row):
    return str(row.get("downloadId") or "").upper()


def _unwant(app, series, scope, every):
    """Tell the room to stop looking for the scope; the lines for "did".
    Nothing is deleted: an episode that has its file keeps it and its
    flag."""
    ident = scope.ident
    if scope.season is None:
        if not series.get("monitored"):
            return []
        changed = dict(series)
        changed["monitored"] = False
        STORE.put(app, "/series/%d" % ident, changed)
        return ["no longer wanted: the room stops looking for anything of it"]
    if scope.numbers is None:
        if not parts.set_wanted(app, ident, every, unwant=[scope.season]):
            return []
        return ["season %d no longer wanted: the room stops looking for its "
                "episodes without a file" % scope.season]
    off = [row for row in scope.mine(every) if type(row.get("id")) is int
           and row.get("monitored") and not row.get("hasFile")]
    if not off:
        return []
    parts.monitor(app, [row["id"] for row in off], False)
    return ["%s no longer wanted: the room stops looking for %s" % (
        ", ".join(parts.label(row.get("seasonNumber"), row.get("episodeNumber"))
                  for row in off), "them" if len(off) > 1 else "it")]


def _end(app, scope, every, block=False):
    """Take the scope's downloads out of the room's list and out of the
    download client, also those only a client still holds; a download that
    also brings episodes outside the scope is left alone. With `block`
    their releases go on the room's blocklist. The lines for "did", each
    said once (a pack has a row per episode)."""
    queue = parts.queue_rows(app, scope.ident)
    history = parts.history(app, scope.ident)
    foreign = scope.foreign(queue, history, every)
    rows = scope.rows(queue, every)
    ours = [row for row in rows if _upper(row) not in foreign]
    did = list(dict.fromkeys(arr.stop(STORE, app, ours, block=block, known=history)))
    did += downloads.end_seen(app, STORE, [
        row for row in scope.history(history, every)
        if _upper(row) not in foreign], queue, block)
    kept = sorted({arr.named(row.get("title"), 120) or "a download"
                   for row in rows if row not in ours})
    return did + [
        "left alone: %s is one download that also brings episodes outside "
        "%s; a stop of the whole season or series ends it" % (name, scope.named())
        for name in kept]


def _outlast(app, scope, every):
    """Wait for a search that covers the scope to end, SEARCH_WAIT seconds
    at most: (True when none runs any more, the seconds waited: 0 when
    none was running at all)."""
    started, slept = app.clock(), False
    while arr.searching(STORE, app, scope.is_search(every)):
        if app.clock() - started >= SEARCH_WAIT:
            return False, app.clock() - started
        app.sleep(SEARCH_EVERY)
        slept = True
    return True, app.clock() - started if slept else 0.0


def stop(ctx):
    app = ctx.app
    series, scope, every = scopes.scoped(ctx)
    unwant, block = ctx.args.flag("unwant"), ctx.args.flag("block")
    ident = series["id"]
    did = _end(app, scope, every, block)
    check, counted, more = None, scope.key() + ":stop", []
    if unwant:
        did += _unwant(app, series, scope, every)
        cancelled, _running = arrcare.cancel(STORE, app, scope.within(every))
        did += ["a queued search was cancelled"] * bool(cancelled)
        ended, waited = _outlast(app, scope, every)
        if waited:
            # what the running search took while it was waited for
            did += ["waited %s for a search of the room that was running"
                    % tally.span(waited)] + [
                line for line in _end(app, scope, every) if line not in did]
        if not ended:
            # the calls are counted, so "once more" comes three times at most
            did.append(STILL_SEARCHING % tally.span(waited))
            check = tally.repeat(
                ctx, counted, "searching", "butler series.stop '%s'"
                % scope.args(unwant=True), patience=300.0, kind=KIND,
                says=SEARCH_ENDS)
    elif arr.searching(STORE, app, scope.is_search(every)):
        more = [STAYS_WANTED % (scope.again(), scope.args(unwant=True))]
    followed = tallies.closed(app, scope)
    if check is None:
        app.tally.close(ROOM, counted)
    if not did:
        did = ["nothing: no download of %s is in the room's list"
               % scope.named() + (" and it was not wanted" if unwant else "")]
    view = scopes.status(app, parts.one(app, ident), scope)
    if followed and not unwant:         # the stop ended the follow, and said nothing of it
        more.append(UNFOLLOWED + (STILL_WANTED % (
            scope.again(), scope.args(unwant=True))
            if view.get("state") not in ("have", "not_wanted") else ""))
    view["did"] = did + more
    if check:
        view["check"] = check
    return view
