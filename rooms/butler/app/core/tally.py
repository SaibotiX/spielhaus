# rooms/butler/app/core/tally.py — the butler's memory of what it is
# fetching, so that no wait can go on for ever.
#
# A fetch is one thing a room was asked to bring in (a film, a season, an
# album, a book, a batch of videos). It is named by its room and a short
# key the room module makes ("movie:36"; never a title or an address). For
# each one the tally remembers how many checks went well in a row, when
# anything about it last changed, when it last came closer, which releases
# failed and what was tried.
#
# The checks follow a fixed schedule: a wait comes back after 30
# seconds, then 30 seconds, 1, 1, 2, 2, 4, 4 and from then on 8 minutes,
# and in between the butler itself looks every 15 seconds and comes back
# early when the fetch is there or in trouble. A check that went well
# moves the schedule on; trouble, and every remedy, starts it over.
#
# Every wait's answer carries a "check" block with a verdict:
#   done       it is there
#   fine       on its way and moving: wait again
#   slow       alive, but no closer for 45 minutes
#   stalled    nothing about it changed for longer than its state's patience
#   trouble    it needs a decision now (stuck, nothing found, lost, or a
#              download that fell back to where it had been before)
#   hold       nothing to do until it is released
#   unseen     the room stopped answering during the wait
#   exhausted  stop: the budget is spent (five failed downloads or five
#              tries, counted apart), the same trouble came back three times, a download
#              fell back three times, or it was followed for twelve hours;
#              the block names the next way to fetch that kind of thing
#              (core/ways.py) or says to report
# So a fetch always ends: every wait is bounded, every state has a
# patience, every remedy counts against a budget, and after "exhausted"
# every further wait says "exhausted" at once. What only drifts (a time
# left, a time until which something is held) is not "something changed",
# and a room that is only searching has not come closer: the count of a
# trouble that comes back goes on across its searches. A download that
# fails while the room takes the next release by itself ends the check
# early, so that it is told when it happens; while something is still on
# its way the budget ends the fetch only once it is overrun.
# One thing is not counted towards that end: a download somebody paused by
# hand. Its check says so at once, as often as it is asked, and is neither
# a trouble nor a try: only the hand that paused it ends the pause, and
# the fetch waits for that as long as it takes.
# A state's patience counts from the look that found it. Where the room
# knows since when the state has held, it counts from there, though never
# from before the last look or try: a torrent without its description says
# for how long its client has asked for one, so one that is first waited
# for half an hour late is stalled at that check.
# A fetch that arrived has ended well: what it took is forgotten when the
# same thing is fetched again (Fetch.fresh), and no try is refused for it.
# Stopping a fetch that is in trouble and starting it again goes on with
# what it had spent (begin, close), and may() refuses a further try once
# the budget is spent or the fetch was given up for another reason (the
# same trouble three times, twelve hours), also when nobody waits in
# between; over() says the same without refusing, for a status that must
# not name a step the butler would refuse.
#
# One fetch (its looks, its verdict, the waits that arrive together and
# count once) is core/tallyfetch.py. repeat() (core/tallyrepeat.py) is the
# same bound for an errand that cannot finish because a room is still busy
# ("loading"); core/again.py is the net under all of it.
#
# The tally is kept in <state>/tally.json so a restart does not forget what
# was tried. It holds rooms, keys, counts and times: no title, no address,
# no key (a failed release is kept as a fingerprint).

import json
import os
import secrets
import threading

from core import ways
from core.opkit import Refused
from core.tallyfetch import (DONE, HOLD, SAME,
                             SLOW, SOON, TROUBLED, Fetch)
from core.tallymark import (HELD, failures,
                            fall, fingerprint, mark_of, shares)
from core.tallyrepeat import repeat  # the rooms call tally.repeat
from core.tallytext import (BUDGET, GONE, LAST_TRY, ON_ITS_OWN,
                            PAUSED_BY_HAND, PAUSED_WHY, SAYS, SCHEDULE, STORES,
                            TEN, block, fits, keeps_way, row_of, span, window)
from core.tallyway import Ways

POLL = 15.0
MINUTES_MAX = 9
BY_HAND = -1.0                          # the patience with a pause somebody made by hand: none
QUIET = {                               # seconds without any change, per moving state
    "searching": 360.0, "grabbed": 480.0, "loading": 180.0,
    "getting_info": 240.0,              # a torrent nobody has given a description of yet
    "queued": 1800.0, "downloading": 600.0, "importing": 900.0,
    "paused": 2400.0, "waiting": 4500.0,
}
SETTLE = ("wanted", "partly")           # believed only when two looks in a row say so
TRANSIENT = ("down", "timeout", "no_link")
RECENT = 2 * 3600.0                     # how long a fetch that was stopped keeps what it spent
FILE_NAME = "tally.json"
FORMAT = 2                              # the file's format; a file of another is not read
KEPT = 300
FORGET = 3 * 86400.0


class Tally:
    """Every fetch the butler follows."""

    def __init__(self, state_dir, clock):
        self.path = os.path.join(state_dir, FILE_NAME) if state_dir else None
        self.clock = clock
        self._lock = self.lock = threading.RLock()  # also held by wait() around a look
        self._kept = {}                 # (room, key) -> Fetch
        self._ways = Ways()             # what the adds said about the way (core/tallyway.py)
        self._load()

    def _load(self):
        if not self.path:
            return
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                kept = json.load(handle)
                rows = kept.get("fetches") if kept.get("format") == FORMAT else None
        except (OSError, ValueError, AttributeError):
            return
        if rows is None:
            return
        now = self.clock()
        self._ways.load(kept.get("ways"))
        for row in rows if isinstance(rows, list) else ():
            try:
                fetch = Fetch(str(row["room"]), str(row["key"]), now)
                known = vars(fetch)
                for name, value in row.items():
                    if name in known and fits(known[name], name, value):
                        setattr(fetch, name, value)
            except (KeyError, TypeError, AttributeError):
                continue
            if now - fetch.looked < FORGET:
                self._kept[(fetch.room, fetch.key)] = fetch

    def save(self):
        """Write the tally down; a folder that cannot be written only means
        a restart forgets it."""
        if not self.path:
            return
        with self._lock:
            now = self.clock()
            for name in [name for name, fetch in self._kept.items()
                         if now - fetch.looked >= FORGET]:
                del self._kept[name]
            while len(self._kept) > KEPT:
                del self._kept[min(self._kept, key=lambda n: self._kept[n].looked)]
            rows = [dict(vars(fetch)) for fetch in self._kept.values()]
            ways = self._ways.rows()
        tmp = "%s.%s.new" % (self.path, secrets.token_hex(6))
        try:
            handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | os.O_NOFOLLOW, 0o600)
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump({"format": FORMAT, "fetches": rows, "ways": ways}, out,
                          sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def fetch(self, room, key, again="", kind=""):
        """The fetch `key` of `room`, made when it is new."""
        with self._lock:
            fetch = self._kept.get((room, key))
            if fetch is None:
                fetch = self._kept[(room, key)] = Fetch(room, key, self.clock())
            fetch.again, fetch.kind = again or fetch.again, kind or fetch.kind
            return fetch

    def peek(self, room, key):
        """The fetch `key` of `room` as it is remembered, or None."""
        with self._lock:
            return self._kept.get((room, key))

    def begin(self, room, key, again="", kind="", answer=None, failed=failures):
        """A title was wanted (again): its fetch starts new. `answer` (its
        status right now) tells which failures are old history; `failed`
        reads them from it, as in wait(). A fetch that had spent a try
        or was in trouble, and was looked at less than two hours ago, goes
        on with what it had spent, and the new start counts as a try,
        whatever its last check said: stopping a fetch and starting it
        again does not buy a new budget, and is no retry for nothing. Its
        checks are counted from one again; the check block says how many
        of the tries are from before (`carried`)."""
        with self._lock:
            past = self._kept.pop((room, key), None)
            fetch = self.fetch(room, key, again, kind)
            fetch.followed = True
            fetch.releases = list(past.releases) if past is not None else []
            now = self.clock()
            if (past is not None and now - past.looked < RECENT and past.owes()
                    and past.verdict != "done"):    # one that arrived left no debt
                fetch.tries, fetch.fails = past.tries + 1, past.fails
                fetch.old, fetch.log, fetch.first = past.old, past.log[-10:], past.first
                fetch.carried = past.tries
            if isinstance(answer, dict):
                fetch.see(answer, now, failed)
            fetch.log.append([now, "wanted"])
        self.save()
        return fetch

    def own_way(self, room, keys, way, but=()):
        """Remember what an add said about the way of what it wanted (`keys`:
        one key or several): `way` is true for a title wanted with "search":
        false, a way's word ("usenet") where the room's own pick keeps to
        one, false for the room's own search. The checks and hints of its
        fetch then keep to that (core/tallytext.py: OWN_WAY), also after a
        stop took the fetch's row away (core/tallyway.py). Only an add says
        either; `but` names the parts no add of something wider covers."""
        with self._lock:
            for key in [keys] if isinstance(keys, str) else keys:
                self._ways.say(room, key, way, self.clock(), but)
        self.save()

    def way(self, room, keys):
        """The way a title keeps to (core/tallyway.py: Ways.way), asked by
        one key or by several (the first that names one decides); False for
        the room's own search."""
        with self._lock:
            for key in [keys] if isinstance(keys, str) else keys:
                found = self._ways.way(room, key)
                if found:
                    return found
        return False

    def may(self, room, key, budget=BUDGET, given_up=True):
        """Refused when nothing more is tried for the fetch: it has spent
        its budget, or a check gave it up for another reason (the same
        trouble three times, a download that kept falling back, twelve
        hours; not for a room that asks about its budget alone, `given_up`
        false). An errand that would try once more (a retry, another grab,
        an import, wanting it again) asks here before it does anything, so
        that trying cannot go on while no wait is asked. While the last
        try may still be on its way (Fetch.last_try) the refusal names the
        wait that follows it, not the next way or the user: the wait's
        check says where it stands and what to do then."""
        with self._lock:
            fetch = self._kept.get((room, key))
            why = fetch.ended(budget, given_up) if fetch is not None else ""
            if not why:
                return
            left = RECENT - (self.clock() - fetch.looked)
            if left <= 0:
                # two hours after it was last touched it starts new, once:
                # what failed before is history, what was tried is forgotten
                fetch.fresh()
                return
            way = ways.after(fetch.kind, room)
            if fetch.last_try(budget, QUIET):
                way = LAST_TRY % ("`%s`" % fetch.again if fetch.again
                                  else "its room's wait")
        raise Refused("spent", "Nothing more is tried for this here: %s, and "
                      "that is as far as the butler goes for the next %s (two "
                      "hours after it was last touched). %s"
                      % (why, span(left), way), 409)

    def over(self, room, key, budget=BUDGET):
        """(why, for how many more seconds) nothing more is tried for a
        fetch, as may() would refuse it; None while a further try may be
        made. It only looks and changes nothing: for a status whose hint
        must not name a step the butler would then refuse."""
        with self._lock:
            fetch = self._kept.get((room, key))
            why = fetch.ended(budget) if fetch is not None else ""
            left = RECENT - (self.clock() - fetch.looked) if why else 0.0
            return (why, left) if left > 0 else None

    def act(self, room, key, what, again="", kind="", anew=True, same=False):
        """Something was tried for a fetch (a retry, a grab of another
        release): it counts against the budget and the checks start over
        at 30 seconds. `anew` is false for a try that fetches nothing the
        library lacks (a replacement): a fetch that had arrived stays
        arrived, and `butler pending` does not list it again. `same` is
        true for a step taken for the very download that is on its way (a
        torrent's trackers asked again): how far it had come and how often
        it fell back stay known, so that one which loses what it had after
        the step is still told as fallen back."""
        with self._lock:
            fetch = self.fetch(room, key, again, kind)
            now = self.clock()
            fetch.followed = True
            if fetch.verdict == "done" and anew:    # it had arrived: this is fetched anew
                fetch.fresh()
                fetch.verdict, fetch.state, fetch.started = "", "", now
                fetch.begun, fetch.checks = now, 0  # a fetch of its own
            fetch.tries += 1
            fetch.step = fetch.idle = 0
            if not same:
                fetch.falls = 0
                fetch.parts = {}        # what comes now starts at nothing by right
            fetch.moved = fetch.grew = fetch.looked = now
            fetch.log = (fetch.log + [[now, str(what)[:40]]])[-12:]
        self.save()
        return fetch

    def close(self, room, key, keep=False, arrived=False):
        """Stop following a fetch (it was stopped, removed or handed on),
        or forget a count of repeat(). A fetch that was in trouble or has
        spent something is only put out of sight: begin(), act() and may()
        still find what it spent. One that had arrived is forgotten like
        one that owes nothing: what it took to get it there is no debt of
        a later fetch, also when its title is stopped or its file deleted
        in between.
        With `keep` such a row stays too, out of sight, until it is three
        days old: for a room whose search says what was fetched before and
        how that went (rooms/indexersgrab.py: before). With `arrived` the
        download came in while nobody waited for it: the fetch ends as
        done, whatever its last check had said."""
        with self._lock:
            fetch = self._kept.get((room, key))
            if fetch is None:
                return
            if arrived:                 # no check has told it: the next one counts
                fetch.verdict, fetch.judged = "done", 0.0
            if keep and not (fetch.owes() and fetch.verdict != "done"):
                fetch.followed = False
                fetch.state, fetch.seen = "", self.clock()
                if fetch.verdict != "done":
                    fetch.verdict = ""
            elif fetch.owes() and fetch.verdict != "done":
                fetch.followed = False
                # what the last check saw of its download ended with the stop:
                # a later try must not bring "paused, fine" back into
                # `butler pending`, and a refused try must not send its
                # reader to a wait for what the stop ended (Fetch.last_try)
                fetch.state, fetch.seen = "", self.clock()
                if fetch.verdict not in TROUBLED:
                    fetch.verdict = ""
            else:
                del self._kept[(room, key)]
        self.save()

    def tie(self, room, key, mark):
        """The fetch `key` of `room` follows the download whose fingerprint
        is `mark`: for a room whose fetch is named by something else than
        its download (a grab of the indexers room: by the release), so that
        the download still leads to its fetch after the butler restarted
        (else a cancelled post stays "still followed" in `butler pending`
        until the tally forgets it)."""
        with self._lock:
            fetch = self._kept.get((room, key))
            if fetch is not None:
                fetch.tie = mark
        self.save()

    def tied(self, room, mark):
        """The key of the fetch of `room` that follows the download `mark`
        (tie), or None."""
        with self._lock:
            return next((key for (place, key), fetch in self._kept.items()
                         if place == room and mark and fetch.tie == mark), None)

    def keys(self, room, start=""):
        """The keys of the fetches of `room` that begin with `start`, as
        they are remembered now. For an errand that takes a title out with
        everything under it and cannot ask the room for the list of that
        (rooms/musicdelete.py: an artist with more albums than one answer
        holds)."""
        with self._lock:
            return [key for (place, key) in self._kept
                    if place == room and key.startswith(start)]

    def last(self, room, mine):
        """The fetch of `room` a wait looked at last among those whose key
        mine(key) holds for, also one that has arrived since: the command
        its caller follows it with is in its `again`. None for none."""
        with self._lock:
            found = [fetch for (place, key), fetch in self._kept.items()
                     if place == room and fetch.again and fetch.checks and mine(key)]
            return max(found, key=lambda fetch: fetch.looked, default=None)

    def rows(self):
        """What the butler follows and has not seen arrive, the one looked
        at last first. A count kept only by repeat() (a room that was
        busy) is no fetch and is left out, and so is a fetch nobody has
        looked at for three days (save() forgets it)."""
        with self._lock:
            now = self.clock()
            found = sorted(self._kept.values(), key=lambda f: f.looked,
                           reverse=True)
            return [row_of(fetch, now, RECENT - (now - fetch.looked))
                    for fetch in found if fetch.followed
                    and fetch.verdict != "done" and now - fetch.looked < FORGET]


def wait(ctx, key, read, again, minutes=None, kind="", budget=BUDGET,
         says=None, quiet=None, failed=failures, falls=True, ways=None):
    """Follow one fetch for one check: read() every 15 seconds until its
    "state" needs a decision, nothing has changed for longer than the
    state's patience, or this check's time is over (the schedule's, or
    `minutes` when given). The last answer, with "waited_seconds" and the
    "check" block. `again` is the command that waits once more, `kind` what
    is being fetched (core/ways.py), `says` the room's own sentences per
    verdict or "verdict:state", `failed` and `falls` how the room's answer
    is read (core/tallyfetch.py: see). `failed` None is for a room that has
    no failed downloads to count beside its tries (the Tube room: one
    download per address): none is counted, and the check names no such
    count. `ways` are the keys the fetch's way is asked by when its own key
    is not one (core/tallyway.py). Waits for one fetch that run at the
    same moment take their looks and their verdict one after the other. A
    wait whose caller went
    away (ctx.gone: core/door.py) stops looking and counts no check: what
    nobody read must not bring a fetch nearer to its end."""
    app, room = ctx.app, ctx.op.room
    gone = getattr(ctx, "gone", None) or (lambda: False)
    patience = dict(QUIET)
    patience.update(quiet or {})
    known = app.tally.peek(room, key) is not None
    fetch = app.tally.fetch(room, key, again, kind)
    started = app.clock()
    limit = window(fetch.step) if minutes is None else 60.0 * minutes
    answer, settled, unseen, failed_before = None, None, False, len(fetch.fails)
    late = False
    while True:
        try:
            answer, unseen = read(), False
        except Refused as refused:
            lost = refused.error == "unknown" and fetch.followed
            if lost or (answer is None and not known):
                # the room has no such title (any more), or nothing was ever
                # seen of it: nothing is followed, and `butler pending` no
                # longer sends anybody to this wait. A count of a busy room
                # (repeat()) is no fetch and stays: a refused wait must not
                # buy it new calls.
                app.tally.close(room, key)
            if answer is None or refused.error not in TRANSIENT:
                raise
            unseen = True
        now = app.clock()
        if not unseen:
            fetch.followed = True
            with app.tally.lock:
                fetch.see(answer, now, failed or (lambda _answer: []), falls)
            state = fetch.state
            if state == "paused" and answer.get("paused_by") == "hand":
                patience["paused"] = BY_HAND    # nothing but a hand ends it: no wait is worth it
            if fetch.over and fetch.over == fetch.mark:
                break                   # given up before, and nothing has changed
            if state not in patience and (state not in SETTLE or settled == state):
                break
            settled = state if state in SETTLE else None
            if fetch.stale(now, patience) or fetch.fell or (
                    len(fetch.fails) > failed_before and state in patience):
                break                   # it stands still, fell back, or a download failed
        left = started + limit - now
        if left <= 0 and (unseen or settled is None or late):
            break
        late = left <= 0                # a first "wanted" as the time ends gets its second look
        app.sleep(POLL if late else min(POLL, left))
        if gone():
            break
    if gone():
        app.tally.save()
        raise Refused("gone", GONE, 499)
    now = app.clock()
    with app.tally.lock:
        verdict, why = fetch.judge(now, budget, patience, unseen, started)
        if verdict == "stalled" and patience.get("paused") == BY_HAND:
            why, says = PAUSED_WHY, dict(says or {}, **{"stalled:paused": PAUSED_BY_HAND})
        if verdict == "exhausted":
            answer.pop("hint", None)    # it would name the step that did not help
        more = len(fetch.fails) - failed_before
        if more > 0 and verdict in ("fine", "slow"):
            why = "; ".join(part for part in (
                "%d more of its downloads failed since the last look; the "
                "room goes on by itself (it searches again, or has taken "
                "another release)" % more, why) if part)
        answer["waited_seconds"] = int(now - started)
        answer["check"] = block(fetch, verdict, why, now, now - started, budget,
                                says, key=fetch.cause or None,
                                fails=failed is not None,
                                own=app.tally.way(room, ways or key))
    app.tally.save()
    return answer
