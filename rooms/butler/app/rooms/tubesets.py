# rooms/butler/app/rooms/tubesets.py — the tube room's fetches are sets of
# addresses, and the sets overlap: this is what keeps them honest with one
# another. Helpers only: no errand lives here, and nothing is asked of the
# room (every look reads the lists a wait has already read).
#
# To the butler's tally (core/tally.py) a fetch is a key, and the key of a
# set of addresses is a fingerprint of the set. tube.add begins a fetch for
# the addresses it took; a wait may follow them in another combination (the
# addresses of two adds in one wait, one address less after a cancel, a
# wait without addresses): that is another key, so by itself the tally
# would know nothing of the one when it judges the other. Two things would
# go wrong. An add that was followed all along would stay "not looked at
# yet" in `butler pending`. And a download that hangs could be waited for
# without end, because every new combination with it would start with a
# full patience.
#
# So the butler remembers, in its own head only (rooms/tubeparts.py), which
# addresses each fetch is about, and a wait does two things with that.
#   seed    A wait over a set nobody looked at yet goes on with what the
#           remembered fetches it covers already know: the oldest start
#           (the twelve hours run from there), the oldest moment anything
#           last changed (the patience runs from there) and how often the
#           same standstill was already counted. Only a fetch with a
#           download that is still on its way (downloading, or waiting in
#           the room's line) has a clock to hand on. One whose downloads
#           are all saved has nothing to tell, and neither has one that
#           failed, waits for a start or has left the room: a wait without
#           urls covers every add `butler pending` lists, and the clock of
#           an add that failed long ago would call a new, moving download
#           stalled or given up. An upcoming stream that has begun since
#           counts from its beginning.
#   settle  Once a wait is judged, every other remembered fetch is looked
#           at with the same lists. One whose own downloads are all saved
#           (or cancelled) is closed. One this wait followed (everything of
#           it that is not saved or cancelled was among the waited
#           addresses) is seen and judged by the tally exactly as its own
#           wait would have done it, so its row in `butler pending` is
#           true; one that was given up and has not changed since is left
#           as it was told.
#           When the wait itself ended as exhausted, a fetch that is
#           exhausted for itself as well leaves the list with it. It is
#           only out of sight: an add anew still goes on with what it
#           spent, and a wait over a new set still learns from it.
#   gone    A fetch can also end without a wait: its entries are deleted
#           (tube.delete) or cancelled, one address after the other, and
#           the fetch is named by all of them together. So after such an
#           errand, and after a wait that found none of its addresses in
#           the room, every remembered fetch with nothing left to follow
#           is closed. Else its row would stand in `butler pending` for
#           days, and every wait it sends somebody to would count one more
#           troubled check.
# A wait whose last look at the room failed settles nothing: nothing new is
# known then. And when an address is fetched anew (added again after it
# was cancelled or had ended, or tried again), what the other fetches had
# counted against it starts over (anew): the new download is not given up
# for the old one. How often an address may be fetched anew is bounded
# elsewhere (three times in two hours, rooms/tubeparts.py).
#
# The head is empty after a restart. A set that was begun before it can
# then be looked at only by a wait over the very same addresses, so until
# such a wait comes it is out of `butler pending` (restarted): a row that
# nothing can make true any more would stand there for days.

from core import tally
from rooms import tubelook as looks
from rooms import tubeparts as parts

ROOM = parts.ROOM
QUIET = {"downloading": 900.0, "queued": 1800.0}    # this room's own patience
PATIENCE = dict(tally.QUIET, **QUIET)               # ... over the tally's, as a wait has it
STALLED = ":stalled"                    # how the tally ends the name of a standstill
SET = "urls:"                           # how the name of a set of addresses begins
EVERYTHING = "all"                      # the name of a wait without addresses
NEXT = "butler tube.wait"               # the wait that needs no address
NEXT_NOTE = ("The addresses of this fetch are kept in the butler's head only "
             "and written down nowhere. `butler tube.wait` without urls "
             "follows whatever is on its way in the Tube room and what the "
             "butler's own adds brought, this included (also when it has "
             "ended or failed by now); `butler tube.list` shows each "
             "download with its url, and `butler tube.wait` with those urls "
             "follows them alone.")


def key(urls):
    """The name of a set of addresses in the tally (no address in it)."""
    return SET + tally.fingerprint(sorted(set(urls)))


def restarted(app):
    """The butler has just started (core/registry.py: wire). Which
    addresses a set is about was in its head only, so every set the tally
    still lists is put out of sight: the Tube room's own list (tube.list)
    shows each download all the same. What a set spent is kept, and a wait
    over the same addresses follows it again and goes on with that. The
    fetch of a wait without addresses stays: its command needs none."""
    for row in app.tally.rows():
        name = row.get("what")
        if row.get("room") == ROOM and isinstance(name, str) and name.startswith(SET):
            app.tally.close(ROOM, name)


def shown(app, row):
    """A set of addresses as `butler pending` shows it (core/registry.py
    asks the room for its own rows). The tally knows a set by a
    fingerprint and writes no address down, and a wait over "the same
    addresses" is nothing a later reader can run. So the row says how
    many addresses it is about and what they bring, and its "next" is the
    wait that needs none; no address is shown here either."""
    name = row.get("what")
    if name == EVERYTHING:
        return dict(row, what="whatever was on its way (a wait without urls)")
    if not isinstance(name, str) or not name.startswith(SET):
        return row
    urls = parts.begun(app).get(name)
    fetch = app.tally.peek(ROOM, name)
    sound = fetch is not None and fetch.kind == looks.SOUND
    count = ("%d address%s" % (len(urls), "" if len(urls) == 1 else "es")) if urls \
        else "addresses"
    out = dict(row, what="%s (%s)" % (count, "sound" if sound else "video"))
    if "next" in out:
        out["next"], out["next_note"] = NEXT, NEXT_NOTE
    return out


def followed(app):
    """The addresses of every remembered fetch that `butler pending` still
    lists. The wait without urls follows them beside what is on its way:
    their rows name that wait as their next (shown), so it must look at
    them too: a download that failed before anybody waited, or an add made
    after the wait's own set began, is not only what was downloading or
    waiting when that set began. What nobody asked the butler for (a
    followed channel's new uploads, the user's own adds on the page) does
    not join."""
    urls = []
    for _name, theirs, fetch in _others(app, EVERYTHING):
        if fetch.followed:
            urls += [url for url in theirs if url not in urls]
    return urls


def budget(urls):
    """How many tries the fetch of these addresses has."""
    return parts.RETRIES * max(1, len(urls))


def _others(app, name):
    """(key, addresses, fetch) of every remembered fetch but `name` that
    the tally still knows, also one that is out of sight (given up, or
    stopped with something spent): what it knows still counts. One the
    tally has forgotten is forgotten here too, and never made anew."""
    for other, urls in parts.begun(app).items():
        if other == name:
            continue
        fetch = app.tally.peek(ROOM, other)
        if fetch is None or not urls:
            parts.began(app, other)
            continue
        yield other, urls, fetch


def anew(app, name, urls):
    """The addresses `urls` are fetched anew under the fetch `name` (an
    add, or a retry): for every other remembered fetch that is about one
    of them, the clocks and the count of its standstill start over, and
    it is no longer given up at what it said before. What it spent stays."""
    now = app.clock()
    def listed(given):
        return set(given).union(*(parts.listed_as(app, url) for url in given))

    fresh = listed(urls)
    for _other, theirs, fetch in _others(app, name):
        if fresh & listed(theirs):
            fetch.started = fetch.moved = fetch.still = now
            fetch.same = fetch.idle = 0
            fetch.trouble = fetch.over = fetch.over_why = ""


class _Sight:
    """The room's lists as one wait read them, and what it followed."""

    def __init__(self, app, lists, tracked):
        self.app, self.lists = app, lists
        self.at = looks.places(lists)
        self.waited = set(tracked)
        for given in tracked:
            self.waited.update(looks.where(app, given, *self.at))

    def covers(self, urls):
        """True when the wait followed these addresses: every one of them
        that is not over and done with (saved, or cancelled) was among the
        waited ones, as given or as the room lists it. (When all of them
        are saved the answer does not matter: such a fetch is closed.)"""
        queue, held, ended = self.at
        own = [url for given in urls
               for url in looks.where(self.app, given, *self.at)]
        open_ = [url for url in own if url in queue or url in held or (
            ended[url].get("status") == "error" if url in ended
            else not parts.cancelled(self.app, url))]
        return bool(open_) and all(url in self.waited for url in open_)

    def of(self, urls):
        """(the answer, the kind) of a look at these addresses alone."""
        return looks.look(self.app, self.lists, urls, self.at)[:2]


def seed(app, fetch, name, tracked, lists, answer):
    """`fetch` is the wait's own and nobody has looked at it yet; `answer`
    is its first look. It goes on with what the remembered fetches it
    covers already know (see the head of this file). The first look is
    written into it as already seen, so that the tally does not take it
    for a change."""
    now, sight = app.clock(), _Sight(app, lists, tracked)
    started, moved, still, same, begun = [fetch.started], [], [], 0, [fetch.begun]
    for _other, urls, known in _others(app, name):
        if not sight.covers(urls):
            continue
        own = sight.of(urls)[0]
        if own["state"] not in looks.MOVING:
            continue                    # nothing of it is on its way: no clock to hand on
        unchanged = bool(known.mark) and known.mark == tally.mark_of(own)[0]
        rested = {"hold": tally.HOLD, "done": tally.DONE}.get(known.verdict)
        # an upcoming stream that has begun counts from now, as the tally has it
        started.append(now if rested and own["state"] not in rested
                       else known.started)
        begun.append(known.begun)
        moved.append(known.moved if unchanged else now)
        still.append(known.still if unchanged else now)
        if unchanged and known.trouble.endswith(STALLED):
            same = max(same, known.same)
    fetch.started, fetch.begun = min(started), min(begun)
    if moved:
        fetch.mark, fetch.moved = tally.mark_of(answer)[0], min(moved)
        fetch.still = min(still)
        if same:
            fetch.same, fetch.trouble = same, fetch.mark + STALLED


def settle(app, name, tracked, lists, over):
    """The wait `name` over the addresses `tracked` was judged, `lists` is
    what it last read, `over` says that it ended as exhausted. Every other
    remembered fetch is closed when its own downloads are all saved, and
    seen and judged for itself when this wait followed it (see the head of
    this file)."""
    now, sight = app.clock(), _Sight(app, lists, tracked)
    for other, urls, fetch in _others(app, name):
        own, kind = sight.of(urls)
        state = own["state"]
        saved, covered = state in tally.DONE, sight.covers(urls)
        if covered and not saved:
            # a wait still learns from it: neither the butler's head nor
            # the tally lets go of what was used last
            parts.began(app, other, urls)
            fetch.looked = now
        if not fetch.followed:          # out of sight: it only goes when all is saved
            if saved:
                parts.began(app, other)
            continue
        if not saved and (not covered or (
                fetch.over and fetch.over == tally.mark_of(own)[0])):
            continue                    # not followed by this wait; or given up, and
            #                             nothing has changed: it stays as it was told
        fetch.kind = kind or fetch.kind
        fetch.see(own, now, lambda _answer: [], False)  # as the wait reads it
        verdict, _why = fetch.judge(now, budget(urls), PATIENCE)
        why = looks.FINAL.get(state)
        if why and verdict != "exhausted":
            # neither waiting nor trying again helps, as for the wait itself
            fetch.over, fetch.over_why, fetch.verdict = fetch.mark, why, "exhausted"
            verdict = "exhausted"
        if saved or (over and verdict == "exhausted"):
            app.tally.close(ROOM, other)
        if saved:
            parts.began(app, other)     # nothing of it is left to learn from
    app.tally.save()


def gone(app, lists):
    """Entries left the room's lists (tube.delete, tube.cancel), or a wait
    found none of its addresses there; `lists` is what the room lists now.
    A remembered fetch with nothing left to follow (every address of it is
    saved, cancelled or no longer listed) is closed and forgotten here: no
    wait could make its row in `butler pending` true again, and nothing
    else would take it out. The tally keeps what it spent (close), so an
    add anew still goes on with that."""
    at = looks.places(lists)
    for other, urls, _fetch in list(_others(app, "")):
        if looks.look(app, lists, urls, at)[0]["state"] in tally.DONE + ("unknown",):
            app.tally.close(ROOM, other)
            parts.began(app, other)
