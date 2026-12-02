# rooms/butler/app/rooms/seriestally.py — how the series errands keep their
# fetches in the butler's tally (core/tally.py). No errand lives here.
#
# A fetch is followed under the key of its scope ("series:7", "series:7:s1",
# "series:7:s1:e2-3"), but the budget of five belongs to the work, not to
# the key somebody chose: one stuck episode can be named by the series, by
# its season and by any list of episodes that holds it, and each of those
# keys must not start with a full purse. So:
#   - the season is the purse. Whatever is tried for a season or for
#     episodes of it (a retry, a grab, an import, and wanting it again
#     after its fetch had spent a try or was in trouble: began) is also
#     counted under the
#     season's own key, followed or not, and under the series' key when
#     that one exists; a retry of the whole series counts under every
#     season it touched;
#   - before a wait, and before anything is tried, a scope's own fetch
#     takes over what its season has spent in the last two hours (for a
#     series: the most any of its seasons has); may() then refuses a
#     further try on a spent purse, also when nobody waits in between;
#   - only what the purse counted is taken over, never what was history
#     to it: a purse read its failures from the status of its own scope,
#     and another scope's status shows other lines (a series every
#     season's, an episode its own, further back). What failed before a
#     fetch began is told by that fetch's own first look.
# The price: two episodes of one season, asked for one after the other
# within two hours, share one budget.
#
# `butler pending` lists what somebody follows. A try is counted under the
# key of what it was for (a grab by hand: the episodes its release brings),
# but that key is listed only when no followed fetch is about the same
# episodes already: the grab then counts for the fetch the user asked
# for, whose wait the answer names. A replacement is counted and never
# listed (the old files are there all along, nothing "has not arrived"):
# a fetch that had arrived before it stays arrived.
# And when a wait says done, every listed fetch that is about a part of
# what it waited for has arrived with it and leaves the list (arrived).

import re

from core import tally
from core.opkit import Refused

from rooms import arr
from rooms import seriesparts as parts
from rooms.seriesscope import KIND, MAX_ID, Scope, numbers_of

ROOM = parts.ROOM
# A try is written down under every key it counts for. Under a key that is
# about more than the try was for (the season's purse for a retry of one
# episode, the series for a season) it is marked as a part's: the count is
# shared, but "this was retried" is true only of what the try covered: a
# retry of one episode says nothing of the search for another one.
PART = " (a part)"
_KEY = re.compile(r"series:(\d+)(?::s(\d+))?(?::e([0-9-]+|x[0-9a-f]+))?")


def touches(key, scope):
    """True when the fetch `key` is about something of `scope`."""
    found = _KEY.fullmatch(key or "")
    if not found or int(found.group(1)) != scope.ident:
        return False
    if found.group(2) is None or scope.season is None:
        return True
    if int(found.group(2)) != scope.season:
        return False
    listed = found.group(3)
    if listed is None or scope.numbers is None or listed.startswith("x"):
        return True
    return bool({int(n) for n in listed.split("-") if n} & set(scope.numbers))


def _inside(key, scope):
    """True when the fetch `key` is about nothing but `scope`: the same
    series, its season, and of its episodes none the scope does not name
    (a key that only holds a fingerprint of its episodes is inside only
    when it is the scope's own)."""
    found = _KEY.fullmatch(key or "")
    if not found or int(found.group(1)) != scope.ident:
        return False
    if scope.season is None:
        return True
    if found.group(2) is None or int(found.group(2)) != scope.season:
        return False
    listed = found.group(3)
    if scope.numbers is None or key == scope.key():
        return True
    if listed is None or listed.startswith("x"):
        return False
    return {int(n) for n in listed.split("-") if n} <= set(scope.numbers)


def _followed(app):
    return [(row.get("what") or "", row.get("next")) for row in app.tally.rows()
            if row.get("room") == ROOM]


def _purses(scope, seasons=()):
    """The scopes whose keys are the purses of `scope`: its season, or for
    a whole series the seasons named."""
    numbers = [scope.season] if scope.season is not None else sorted(set(seasons))
    return [Scope(scope.ident, number) for number in numbers]


def _lively(app, fetch):
    """True when something was tried for, or looked at, within the time a
    fetch keeps what it spent."""
    return app.clock() - max(fetch.looked, fetch.moved) < tally.RECENT


def way(app, scope, chosen, whole, own):
    """series.add says by which way it wanted something (`own`: with
    "search": false; core/tallyway.py): for episodes each one of them, for
    one season that season, for several each of them, and for the whole
    series (`whole`: no season was named) the series, which covers every
    season it has or gets, but not what was said of its specials: such an
    add neither wants nor searches them. So the specials stand apart,
    whatever is added: their word is their own, also where it says what
    the series says, and stays when the series' word changes."""
    if scope.numbers is not None:
        keys = scope.ways()
    elif whole:
        keys = [Scope(scope.ident).key()]
    else:
        keys = [Scope(scope.ident, number).key() for number in chosen]
    app.tally.own_way(ROOM, keys, own, [Scope(scope.ident, 0).key()])


def carried(app, scope, seasons=()):
    """Let the scope's own fetch go on with what its purses have spent:
    the largest count of tries, the oldest start and, for a fetch that was
    never looked at, the failures counted so far (the most any purse has).
    What was history before stays unsaid: the fetch's first look takes it
    from its own status. `seasons` are the series' seasons when the scope
    is the whole series."""
    own = app.tally.peek(ROOM, scope.key())
    for purse in _purses(scope, seasons):
        past = app.tally.peek(ROOM, purse.key())
        if past is None or past is own or not _lively(app, past):
            continue
        if own is not None and own.tries >= past.tries and (
                own.old is not None or len(past.fails) <= len(own.fails)):
            continue
        own = app.tally.fetch(ROOM, scope.key(), scope.again(), KIND)
        own.tries = max(own.tries, past.tries)
        own.started = min(own.started, past.started)
        own.looked = max(own.looked, past.looked, past.moved)
        if own.old is None and len(past.fails) > len(own.fails):
            own.fails = list(past.fails)
    if own is not None and own.old is None and not own.log and not own.first:
        # never looked at, and nothing was tried under its own name: what
        # was tried for the parts of it (two episodes grabbed by hand and
        # then waited for together) is what its first look counts from
        # (core/tallyfetch.py: see). Only its
        # time is taken, and only from a fetch that is as fresh as a purse
        # must be: a list of tries of its own would make a first add
        # "wanted again", and a grab of two days ago is no debt of today's
        firsts = [one.log[0][0] for key, _ in _followed(app)
                  if key != scope.key() and _inside(key, scope)
                  for one in [app.tally.peek(ROOM, key)]
                  if one is not None and one.log and _lively(app, one)]
        own.first = min(firsts, default=0.0)


def may(app, scope, seasons=()):
    """Refused when the budget of the scope's work is spent (core/tally.py:
    may). An errand that tries once more asks here before it sends
    anything."""
    carried(app, scope, seasons)
    for one in [scope] + _purses(scope, seasons):
        app.tally.may(ROOM, one.key())


def over_note(app, scope, out, lead=None, seasons=()):
    """The note of an answer that lists what a try for `scope` could take
    (rooms/arrparts.py: over_note), by the scope's own fetch and its
    purses, as may() would refuse the try."""
    return arr.over_note(app, ROOM, [one.key() for one in [scope] + _purses(
        scope, seasons)], out, lead, KIND)


def acted(app, what, scope, seasons=(), follow=True):
    """Something was tried (a retry, a grab, an import) for `scope`: it
    counts against its own fetch, against its purses, against the series'
    fetch when there is one and against every followed fetch that is
    about it. Its own fetch is followed from now on (listed in `butler
    pending`), unless a followed fetch is about it already or `follow` is
    false (a replacement). `seasons` are the seasons a try for a whole
    series touched. The command that waits for it."""
    own, now = scope.key(), app.clock()
    hit = [(key, command) for key, command in _followed(app) if touches(key, scope)]
    covered = any(key != own for key, _ in hit)
    keys = {key: None for key, _ in hit}
    keys[own] = scope
    for purse in _purses(scope, seasons):
        past = app.tally.peek(ROOM, purse.key())
        if past is not None and not _lively(app, past) and purse.key() not in keys:
            # an old purse starts new, as a fetch wanted again does
            app.tally.begin(ROOM, purse.key(), purse.again(), KIND).followed = False
        keys.setdefault(purse.key(), purse)
    whole = Scope(scope.ident)
    if app.tally.peek(ROOM, whole.key()) is not None:
        keys.setdefault(whole.key(), whole)
    for key, named in keys.items():
        seen = app.tally.peek(ROOM, key)
        shown = (seen is not None and seen.followed) or (
            key == own and follow and not covered)
        # a replacement fetches nothing that is missing: what had arrived
        # stays arrived, and `butler pending` does not list it again
        fetch = app.tally.act(
            ROOM, key, what if key == own or _inside(key, scope) else what + PART,
            named.again() if named else "", KIND if named else "", anew=follow)
        fetch.followed = shown          # a purse nobody waits on stays out of sight
        fetch.looked = now              # so that may() counts from this try
    app.tally.save()
    if len(hit) == 0 or own in [key for key, _ in hit]:
        return scope.again()
    return hit[0][1] or scope.again()


def began(app, scope, view, seasons=()):
    """A scope was wanted (series.add): its fetch begins (core/tally.py:
    begin), with `view`, its status right now. Wanting something again
    within two hours of a fetch that had spent a try or was in trouble goes
    on with what that fetch had spent and counts as one more try. Like every try, that
    one is the season's too (`seasons`: the seasons of a whole series), or
    two episodes of one season would show two counts."""
    past = app.tally.peek(ROOM, scope.key())
    before = past.tries if past is not None else 0
    # wanted before, or only a count taken over from its season (carried)
    # and tries that were for a part of it?
    again = past is not None and any(not what.endswith(PART) for _when, what in past.log)
    fetch = app.tally.begin(ROOM, scope.key(), scope.again(), KIND, view)
    if fetch.tries <= before:
        return fetch
    if not again:
        fetch.tries = before            # a first add is no try, whatever its season spent
        fetch.carried = 0               # ... and it goes on from no fetch of its own
        app.tally.save()
        return fetch
    for purse in _purses(scope, seasons):
        seen = app.tally.peek(ROOM, purse.key())
        if purse.key() == scope.key():
            continue
        if seen is not None and not _lively(app, seen):
            # an old purse starts new, as a fetch wanted again does
            app.tally.begin(ROOM, purse.key(), purse.again(), KIND).followed = False
            seen = None
        one = app.tally.act(ROOM, purse.key(), "wanted again" + (
            "" if _inside(purse.key(), scope) else PART), purse.again(), KIND, anew=False)
        one.followed = seen is not None and seen.followed
        one.looked = app.clock()        # so that may() counts from this try
    app.tally.save()
    return fetch


def closed(app, scope):
    """Stop following the scope's fetch and every fetch inside it: how
    many the butler followed until now (those leave `butler pending`).
    What a fetch in trouble has spent stays (core/tally.py: close)."""
    ended = 0
    for key, _ in _followed(app):
        if _inside(key, scope):
            app.tally.close(ROOM, key)
            ended += 1
    app.tally.close(ROOM, scope.key())  # also one that had arrived: no row of `butler pending`
    return ended


def gone(ctx):
    """The room has no such series, season or episode (any more), as the
    refusal of a wait just said: what the butler followed of it leaves
    `butler pending`, so that no later conversation is sent to a wait that
    can only be refused. The arguments were checked before the room was
    asked."""
    app, ident = ctx.app, ctx.args.whole("id", 1, MAX_ID)
    scope = Scope(ident, ctx.args.whole("season", 0, parts.MAX_SEASON,
                                        required=False), numbers_of(ctx))
    try:
        parts.one(app, ident)
    except Refused as refused:
        if refused.error == "unknown":
            scope = Scope(ident)        # the series itself: every fetch of it
    closed(app, scope)


def arrived(app, scope, seasons=()):
    """A wait over `scope` said done: every other followed fetch that is
    about a part of it has arrived with it and leaves `butler pending`.
    And a purse it was counted under owes nothing more once nothing of its
    season is still awaited: what it took to get an episode there is no
    debt of the next fetch (else an episode that came in at its last try
    could not be wanted again for two hours).
    `seasons`: the seasons of a whole series."""
    for key, _ in _followed(app):
        if key != scope.key() and _inside(key, scope):
            app.tally.close(ROOM, key)
    awaited = [key for key, _ in _followed(app)]    # followed, and not there yet
    for purse in _purses(scope, seasons):
        seen = app.tally.peek(ROOM, purse.key())
        if seen is None or purse.key() == scope.key() or any(
                touches(key, purse) for key in awaited):
            continue
        seen.verdict = "done"           # it has arrived with what it paid for
        app.tally.close(ROOM, purse.key())
