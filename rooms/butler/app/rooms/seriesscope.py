# rooms/butler/app/rooms/seriesscope.py — what a series errand is about (its
# scope) and where that stands (its status). No errand lives here.
#
# A scope is a whole series, one season of it, or some episodes of one
# season ("season": 1, "episodes": [2, 3]). It knows which episodes, queue
# rows, history events and searches belong to it, the command arguments
# that name it, and its name in the butler's tally (core/tally.py):
# "series:7", "series:7:s1", "series:7:s1:e2-3". A key holds numbers only.
#
# status() is the one answer every series errand gives. What it takes care
# of (the lists inside it are made in rooms/seriesviews.py):
#   - one row per download: the room lists a season pack as one row per
#     episode with one download behind them; here it is one row that names
#     its episodes, in `status` and in `queue` alike;
#   - a scope whose files are all there is "have" even while a download of
#     it is still listed (a "note" says so, and names the replacement when
#     the butler itself grabbed one), and one the room no longer looks for
#     is "not_wanted" even while a search for it still runs; a download of
#     something not wanted says so, names series.stop and is not taken for
#     progress of what is wanted;
#   - a series that is not wanted as a whole wants nothing, whatever flags
#     the room still keeps for its seasons and episodes (series.add sets
#     those anew): its "wanted" counts only what is there and nothing is
#     "missing", so the answer does not say not_wanted beside a list of
#     wanted episodes;
#   - a hint never names a try the tally would refuse: for a fetch that is
#     spent or was given up it says that, and for how long;
#   - a season of which single episodes were wanted and all of those are
#     there is "have" too (the room has what it looks for), and says which
#     aired episodes of it are not wanted, so that nobody takes it for the
#     whole season; only a season the room looks for nothing of at all is
#     "not_wanted" while it has such gaps;
#   - a stuck download whose file is downloaded names series.import before
#     series.retry: only the room's import failed;
#   - every failed download of the scope is in "history", one event per
#     download, also when newer events would push it out of the newest six.
#     Each event and each download carries its download's own word and the
#     day its release was posted, because one name is posted more than
#     once: two failures with one name were two downloads, and "blocked"
#     (the releases on the room's blocklist, each one post) says so when a
#     blocked name is on its way again as another post.

import json

from core import shape, tally
from core.opkit import Refused

from rooms import arr, arrbefore, arrcare, downloads
from rooms import seriesparts as parts
from rooms import seriesviews as views

ROOM, STORE = parts.ROOM, parts.STORE
KIND = "series"                         # what this room fetches (core/ways.py)
MAX_ID = 10 ** 9
MAX_EPISODE = 2000
EPISODES_PICKED = 60
MISSING = 30

LEFTOVER = ("Everything asked for is in the library, and a download of it is "
            "still in the list: a replacement that was asked for with `butler "
            "series.replace` (leave that one alone: its file takes the old "
            "one's place when it is in), a second copy, or an episode nobody "
            "wants. `butler series.stop '%s'` ends a download nobody asked "
            "for; `series.retry` drops a stuck one and blocklists its "
            "release.")
STRAY = ("The room does not look for this any more, yet a download of it is "
         "in the list: a search that ran while it was unwanted took a "
         "release, or the room fetched again by itself after a failed "
         "download. `butler series.stop '%s'` ends it.")
SEARCH_RUNS = ("A search that covers it was started before and still runs: "
               "it may take a release within a minute or two. `butler "
               "series.stop '%s'` then ends that download.")
NOT_ALL = ("Not the whole season: the room has the %d of its episodes that it "
           "looks for, and %d more that have aired have no file and are not "
           "wanted (\"not_wanted_episodes\"). `butler series.add` with this "
           "season wants all of it; `butler series.status` with \"episodes\" "
           "says where single ones stand.")
MORE_GRABS = ("%d grabs without an outcome were looked up in the download "
              "clients, as many as one answer asks about: there may be more. "
              "`butler usenet.queue` and `butler torrents.list` show "
              "everything the clients hold." % downloads.LOOKUPS)


def _spans(numbers):
    """Episode numbers in few words: "the episodes 1 to 8"."""
    if not numbers:
        return "no episode listed yet"
    if numbers == list(range(numbers[0], numbers[-1] + 1)) and len(numbers) > 2:
        return "the episodes %d to %d" % (numbers[0], numbers[-1])
    shown, more = shape.capped(numbers, 40)
    return "the episodes %s%s" % (", ".join(str(n) for n in shown),
                                  " and %d more" % more if more else "")


class Scope:
    """A whole series (`season` None), one season, or the episodes
    `numbers` of one season."""

    def __init__(self, ident, season=None, numbers=None):
        self.ident = ident
        self.season = season
        self.numbers = sorted(set(numbers)) if numbers else None

    def key(self):
        """The scope's name in the tally."""
        text = "series:%d" % self.ident
        if self.season is not None:
            text += ":s%d" % self.season
        if self.numbers is not None:
            listed = "-".join(str(n) for n in self.numbers)
            text += ":e" + (listed if len(listed) <= 40
                            else "x" + tally.fingerprint(self.numbers)[:10])
        return text

    def ways(self):
        """The keys the scope's way is kept under ("search": false;
        core/tallyway.py): its own, or for a list of episodes one key for
        each, so that an episode is the same key in whatever list it is
        named."""
        if self.numbers is None:
            return [self.key()]
        return ["series:%d:s%d:e%d" % (self.ident, self.season, number)
                for number in self.numbers]

    def args(self, **more):
        """The arguments that name the scope, as a command takes them
        (with `more` added)."""
        found = {"id": self.ident}
        if self.season is not None:
            found["season"] = self.season
        if self.numbers is not None:
            found["episodes"] = self.numbers
        found.update(more)
        return json.dumps(found)

    def again(self):
        """The command that looks at the scope's fetch once more."""
        return "butler series.wait '%s'" % self.args()

    def named(self):
        if self.season is None:
            return "this series"
        if self.numbers is None:
            return "this season"
        return "these episodes" if len(self.numbers) > 1 else "this episode"

    def mine(self, every):
        """The scope's episodes among `every` (the series' episode rows)."""
        rows = parts.in_season(every, self.season)
        if self.numbers is None:
            return rows
        return [row for row in rows
                if shape.whole(row.get("episodeNumber")) in self.numbers]

    def ids(self, every):
        return {row["id"] for row in self.mine(every) if type(row.get("id")) is int}

    def check(self, every):
        """Refuse episodes the season does not have."""
        if self.numbers is None:
            return
        there = sorted({shape.whole(row.get("episodeNumber"))
                        for row in parts.in_season(every, self.season)} - {None})
        absent = [n for n in self.numbers if n not in there]
        if absent:
            raise Refused("unknown", "Season %d of the series has no such "
                          "episode%s; it has %s." % (
                              self.season, " (%d of the %d asked for)" % (
                                  len(absent), len(self.numbers))
                              if len(self.numbers) > 1 else "", _spans(there)), 404)

    def rows(self, queue_rows, every):
        """The scope's rows among a series' queue rows."""
        if self.numbers is None:
            return parts.in_season(queue_rows, self.season)
        ids = self.ids(every)
        return [row for row in queue_rows if parts.number(row, "episodeId") in ids]

    def history(self, rows, every):
        """The scope's events among a series' history rows."""
        return parts.history_of(rows, every, self.season,
                                None if self.numbers is None else self.ids(every))

    def is_search(self, every):
        """match(name, body): a search that covers something of the scope."""
        return parts.is_search(self.ident, self.mine(every), self.season)

    def within(self, every):
        """match(name, body): a search for nothing but the scope (the only
        kind a stop may cancel)."""
        ids = self.ids(every)

        def match(name, body):
            if name in ("SeriesSearch", "SeasonSearch"):
                if body.get("seriesId") != self.ident:
                    return False
                return self.season is None or (
                    name == "SeasonSearch" and self.numbers is None
                    and body.get("seasonNumber") == self.season)
            asked = body.get("episodeIds") if name == "EpisodeSearch" else None
            return isinstance(asked, list) and bool(asked) and all(
                type(one) is int and one in ids for one in asked)
        return match

    def foreign(self, queue_rows, history_rows, every):
        """The downloads (their ids, upper case) that also bring episodes
        outside the scope: a season pack seen from one of its episodes.
        Ending such a download ends it for the others too."""
        if self.season is None:
            return set()
        ids = self.ids(every)
        return {str(row.get("downloadId") or "").upper()
                for row in list(queue_rows) + list(history_rows)
                if type(row.get("episodeId")) is int
                and row["episodeId"] not in ids} - {""}


def numbers_of(ctx):
    """The "episodes" argument: sorted episode numbers, None when left out."""
    value = ctx.args.raw("episodes")
    if value is None:
        return None
    if (not isinstance(value, list) or not 1 <= len(value) <= EPISODES_PICKED
            or any(type(n) is not int or not 1 <= n <= MAX_EPISODE for n in value)):
        raise Refused("bad_args", "“episodes” of %s must be a list of 1 to %d "
                      "episode numbers of one season, like [2, 3]; see `butler "
                      "help %s`." % (ctx.op.name, EPISODES_PICKED, ctx.op.name))
    return sorted(set(value))


def scoped(ctx):
    """(the series named by "id", the Scope "season" and "episodes" name,
    the series' episode rows); a season or an episode the series does not
    have is refused."""
    ident = ctx.args.whole("id", 1, MAX_ID)
    season = ctx.args.whole("season", 0, parts.MAX_SEASON, required=False)
    numbers = numbers_of(ctx)
    if numbers is not None and season is None:
        raise Refused("bad_args", "“episodes” of %s needs “season”: the one "
                      "season the episodes are in; see `butler help %s`."
                      % (ctx.op.name, ctx.op.name))
    series = parts.one(ctx.app, ident)
    if season is not None:
        parts.choose(series, [season])
    scope = Scope(ident, season, numbers)
    every = parts.episodes(ctx.app, ident, series)
    scope.check(every)
    return series, scope, every


def of_mark(app, mark, every=None):
    """The Scope a release was listed for (the mark kept with its
    handle): its season, or the episodes it covers."""
    ident, season = mark.get("seriesId"), mark.get("season")
    single, several = mark.get("episodeId"), mark.get("episodeIds")
    ids = ([single] if type(single) is int else
           [one for one in several if type(one) is int]
           if isinstance(several, list) else [])
    if ids and every is None:
        every = parts.episodes(app, ident)
    numbers = [shape.whole(row.get("episodeNumber"))
               for row in (every if ids else ()) if row.get("id") in ids]
    return Scope(ident, season, [n for n in numbers if n is not None] or None)


# -- the status ---------------------------------------------------------------------

def stand(app, series, scope, mine):
    """(have, wanted, done, rest) of a scope: episodes with a file, wanted
    episodes that have aired (those with a file count), whether everything
    asked for is there, and the state it has while nothing is on its way.
    A series and a season count as the room does; a season the room has
    given up with gaps is not done. Episodes are counted one by one."""
    if scope.numbers is None:
        have, wanted = parts.scope_counts(series, scope.season)
        wanted += parts.late(mine)      # what the room's own count leaves out
        gone = scope.season is not None and parts.given_up(app, series, mine)
        rest = ("not_wanted" if gone or not parts.looked_for(series, mine)
                else "not_released" if wanted == 0
                else "partly" if have else "wanted")
        return have, wanted, 0 < wanted <= have and not gone, rest
    lack = [row for row in mine if not row.get("hasFile")]
    live = [row for row in lack if row.get("monitored")] \
        if series.get("monitored") else []
    due = [row for row in live if parts.aired(app, row)]
    have = len(mine) - len(lack)
    rest = ("not_wanted" if not live else "not_released" if not due
            else "partly" if have else "wanted")
    return have, have + len(due), bool(mine) and not lack, rest


def _hint(state, series, scope):
    """The hint for a state, None for a state that needs none (the check
    of a wait says what to do while something is on its way)."""
    if state == "have":
        return parts.HAVE % (shape.whole(series.get("tvdbId")) or "NUMBER",
                             parts.counts(series)[0])
    if state in ("wanted", "partly"):
        return parts.SEARCH_AGAIN % (
            " Some wanted episodes have no file yet (\"missing\")."
            if state == "partly" else "", scope.args(),
            scope.named() if scope.season is not None
            else "every wanted episode (add \"season\": N for one season)")
    text = parts.HINTS.get(state)
    return text % scope.args() if text and "%s" in text else text


def _import_first(scope, rows):
    """The hint for a stuck download whose file is downloaded (only the
    room's import failed), None when none of the stuck rows is that."""
    stuck = [row for row in rows if arr.queue_state(row) == "stuck"]
    if not arrcare.finished(stuck):
        return None
    return parts.IMPORT_FIRST % (
        json.dumps({"id": scope.ident} if scope.season is None
                   else {"id": scope.ident, "season": scope.season}),
        scope.args())


def status(app, series, scope=None, every=None):
    """Where a scope stands (see rooms/arr.py for the states; "partly"
    means some wanted episodes have their file). `every` are the series'
    episode rows when the caller has them. A "grabbed" line of the history
    says what became of a download that is no longer on its way."""
    return arrbefore.closed(app, ROOM, _status(app, series, scope, every))


def _status(app, series, scope=None, every=None):
    ident = series.get("id")
    scope = scope or Scope(ident)
    if every is None:
        every = parts.episodes(app, ident, series)
    mine = scope.mine(every)
    have, wanted, done, rest = stand(app, series, scope, mine)
    view = {"id": ident, "title": shape.clean(series.get("title"), 120),
            "year": shape.whole(series.get("year")),
            "tvdb": shape.whole(series.get("tvdbId")),
            "monitored": bool(series.get("monitored")),
            "seasons": parts.seasons_view(series, scope.season, every)}
    profile = arr.profile_name(STORE, app, series.get("qualityProfileId"))
    if profile:
        view["profile"] = profile
    if scope.season is not None:
        view["season"] = scope.season
    if scope.numbers is not None:
        held = views.held_files(app, ident, mine)       # what lies behind a "have"
        view["episodes"] = [views.episode_view(app, series, row, held) for row in mine]
    live = bool(series.get("monitored"))    # not wanted as a whole: nothing is wanted
    view["have"], view["wanted"] = have, wanted if live else have
    rows = parts.queue_rows(app, ident)
    own = scope.rows(rows, every)
    flags = {row["id"]: bool(row.get("monitored") and series.get("monitored"))
             for row in every if type(row.get("id")) is int}
    full = parts.history(app, ident)
    posted = arr.posted_days(full)
    shown = views.downloads_view(
        own, extra=lambda row: arr.download_words(row, posted),
        wanted=lambda row: flags.get(parts.number(row, "episodeId")), app=app)
    history = scope.history(full, every)
    lost = []
    if not done:
        found, lost = arr.elsewhere(app, STORE, history, rows)
        shown += views.worded(app, found, history, posted)
        if len(found) + len(lost) >= downloads.LOOKUPS:
            view["note"] = MORE_GRABS
    gaps, more = shape.capped(parts.missing(app, mine) if live else [], MISSING)
    events, told = views.history_view(history, full)
    for key, value in (("downloads", shown), ("missing", gaps),
                       ("missing_more", more), ("history", events),
                       ("history_note", told),
                       ("blocked", None if done else views.blocked(
                           app, scope, every, shown, full))):
        if value:
            view[key] = value
    # a download of something the room no longer looks for is shown and
    # named, but it is no progress of what is wanted
    state = arr.overall([row["state"] for row in shown
                         if rest == "not_wanted" or not row.get("not_wanted")])
    if done:
        state = "have"
        if shown:
            view["note"] = (arr.leftover(app, ROOM, shown, own)
                            if arr.is_replacement(app, ROOM, shown)
                            else LEFTOVER % scope.args())
        gaps = parts.unsought(app, series, mine) \
            if scope.season is not None and scope.numbers is None else []
        if gaps:
            names, rest_of = shape.capped([parts.label(
                row.get("seasonNumber"), row.get("episodeNumber"))
                for row in gaps], MISSING)
            view["not_wanted_episodes"] = [name for name in names if name]
            if rest_of:
                view["not_wanted_more"] = rest_of
            view["note"] = " ".join(part for part in (
                view.get("note"), NOT_ALL % (have, len(gaps))) if part)
    elif state:
        if rest == "not_wanted":
            view["hint"] = STRAY % scope.args()
        elif state == "paused":
            view["hint"] = arr.paused_hint(STORE, app, own, view)
        elif state == "stuck":
            view["hint"] = _import_first(scope, own)
    else:
        searching = arr.searching(STORE, app, scope.is_search(every))
        if rest == "not_wanted":
            state = rest
            if searching:
                view["hint"] = "%s %s" % (parts.HINTS[rest],
                                          SEARCH_RUNS % scope.args())
        else:
            state = "searching" if searching else rest
    view["state"] = state
    if state == "not_released":
        dates = sorted(str(row.get("airDateUtc")) for row in mine
                       if row.get("monitored") and row.get("airDateUtc")
                       and not row.get("hasFile") and not parts.aired(app, row))
        if dates and shape.moment(dates[0]):
            view["next_airs"] = shape.moment(dates[0])
        elif not view.get("hint"):      # no date to tell
            view["hint"] = parts.HINTS[state] + parts.HINTS["no_date"]
    text = view.get("hint") or _hint(state, series, scope)
    if text:
        view["hint"] = text
    # the scope's own fetch, and the purses it shares (rooms/seriestally.py)
    purses = [scope.season] if scope.season is not None else parts.present(series)
    keys = [scope.key()] + [Scope(ident, number).key() for number in purses]
    if state in ("wanted", "partly") and lost:
        view["lost"] = lost
        # a retry that covered this scope: its own, its season's, the whole
        # series'. One of a part is marked as that (rooms/seriestally.py:
        # PART), and another season's is none of this one's
        over = [Scope(ident, scope.season)] if scope.numbers is not None else []
        over += [Scope(ident)] if scope.season is not None else []
        view["hint"] = arr.lost_hint(app, ROOM, [scope.key()] + [
            one.key() for one in over], lost, history, view["hint"])
    return arr.over_hint(app, ROOM, keys, view, KIND, scope.ways())
