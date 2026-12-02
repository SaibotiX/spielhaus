# rooms/butler/app/core/again.py — the net under every errand: the same
# call giving the same answer again and again is told so.
#
# The tally (core/tally.py) bounds the waits of a fetch. This is for
# everything else and for whatever a room module forgets: when one errand
# is called with the same arguments and gives the same answer, or the same
# refusal, three times in a row within twenty minutes, the answer gets an
# "again" line (a refusal one more sentence) that says asking once more
# will not change it. It never refuses and never changes what an errand
# does; it only makes sure nobody is told the same thing without end
# without also being told to stop asking.
#
# Left alone: an answer with a "check" block (the tally says more there),
# one that says the thing is there, the offer of a second look
# (core/sure.py) and the butler's own lists. And an errand that did
# something: a pause, a resume, a scan, a message that went out. Its
# answer reads the same each time because it did the same thing each time,
# so "doing it again will not change it" would be untrue. The net speaks
# for an errand that only looks (LOOKS, by its verb), and for one that
# acts only when its answer says it did nothing (every line of "did"
# begins with "nothing"). Anything an errand really did starts every count
# of the one who asked anew: a look after a step is a look at a house that
# was changed, and the same answer as before (a list that is empty again)
# is news then, not a repeat.
# Every verb is in LOOKS or in ACTS, so a new errand has to be put into
# one of them. Kept in memory only, as fingerprints: no argument and no
# answer is stored.
#
# The count belongs to the one who asks: the session a caller names (its
# terminal and its conversation, core/sure.py: session). What another
# terminal or an earlier conversation asked a moment ago is not this
# conversation's repeat, so its first look never says "again". Callers
# that name no session (the room's wire.sh, a shell outside the AI room's
# terminals) share one count.

import threading

from core import tally

AT = 3
WINDOW = 1200.0
KEPT = 400
AGAIN = ("This errand has given the same answer %d times in %s. Asking again "
         "will not change it: take the next step its hint names, or tell the "
         "user where it stands.")
AGAIN_BARE = ("This errand has given the same answer %d times in %s. Doing it "
              "again will not change what comes of it: %s, or tell the user "
              "where it stands.")
ANOTHER = "take another step"
AGAIN_REFUSED = (" (The same refusal %d times in %s: asking again will not "
                 "change it. Tell the user.)")
PASSING = ("waited_seconds", "disk_free", "again")
# In a row under "downloads": how many seeds the torrent client is connected
# to at this moment. It goes up and down by itself while nothing comes
# closer, and with it in the count a status asked again and again for a
# torrent nobody has was never told to stop asking.
FLICKERS = ("seeds",)
# An errand's verb says whether it only looks or does something.
LOOKS = ("about", "albums", "authors", "blocklist", "chapters", "counts", "episodes",
         "events", "find", "following", "has", "health", "history", "job",
         "libraries", "library", "list", "profiles", "queue", "recent",
         "releases", "reminders", "search", "sources", "status", "test",
         "transfer", "wait", "why")
ACTS = ("add", "cancel", "change", "check", "delete", "done", "fetch", "follow",
        "forget", "grab", "hurry", "import", "mkdir", "move", "pause",
        "played", "priority", "reannounce", "recheck", "refresh", "remind",
        "replace", "resume", "retry", "scan", "send", "set", "start", "stop",
        "unblock", "unfollow", "unplayed", "unwant", "want")
LOOKS_BY_NAME = ("notify.check",)       # it sends nothing; tube.check starts a check


def looks(op):
    """True for an errand that only looks."""
    return op.name in LOOKS_BY_NAME or op.name.partition(".")[2] in LOOKS


def did_nothing(result):
    """True when an errand's answer says it changed nothing."""
    did = result.get("did")
    return isinstance(did, list) and bool(did) and all(
        isinstance(line, str) and line.startswith("nothing") for line in did)


class Net:
    """How often each call has given its last answer in a row."""

    def __init__(self, clock):
        self.clock = clock
        self._lock = threading.Lock()
        self._kept = {}                 # call -> [answer, times, first, last, asker]

    def count(self, who, name, args, said):
        """(times, seconds) the call `name` with `args` has now said
        `said` to the asker `who` in a row within the window."""
        call, said = _call(who, name, args), tally.fingerprint(said)
        with self._lock:
            now = self.clock()
            row = self._kept.get(call)
            if row is None or row[0] != said or now - row[3] > WINDOW:
                row = [said, 0, now, now, _asker(who)]
            row[1], row[3] = row[1] + 1, now
            if len(self._kept) >= KEPT and call not in self._kept:
                del self._kept[min(self._kept, key=lambda k: self._kept[k][3])]
            self._kept[call] = row
            return row[1], now - row[2]

    def anew(self, who, name, args):
        """The call `name` with `args` did something for `who`: every count
        of that asker starts anew, this call's and those of its looks."""
        mine = _asker(who)
        with self._lock:
            self._kept.pop(_call(who, name, args), None)
            for call in [call for call, row in self._kept.items() if row[4] == mine]:
                del self._kept[call]


def _asker(who):
    """The fingerprint of the one who asks: the session the caller named,
    (terminal, conversation), or None."""
    return tally.fingerprint(list(who) if who else None)


def _call(who, name, args):
    """The fingerprint of one asker's call."""
    return tally.fingerprint([list(who) if who else None, name, args])


def _step(app, op, args):
    """The step to name when an answer has none of its own. The room's wait
    only for a call that named what a wait follows (an argument the wait
    takes too, such as a title's id): a list of profiles or a room's own
    status has no fetch to wait for."""
    wait = app.ops.get("%s.wait" % op.room)     # not every room has one
    if wait is None or not any(key in wait.keys for key in args):
        return ANOTHER
    return "run `butler %s` for it once and do what its check says" % wait.name


def refused(app, op, args, refusal, who=None):
    """The sentence to add to a refusal the same call of the same asker has
    now got three times in a row, else ""."""
    times, seconds = app.net.count(who, op.name, args, ["refused", refusal.error])
    return AGAIN_REFUSED % (times, tally.span(seconds)) if times >= AT else ""


def answered(app, op, args, result, who=None):
    """The answer, with "again" added when the same call has now given it
    to the same asker three times in a row."""
    if not isinstance(result, dict) or not op.room or "check" in result:
        return result
    if not looks(op) and not did_nothing(result):
        app.net.anew(who, op.name, args)    # it did something: no repeat of the last answer
        return result
    said = {key: value for key, value in result.items() if key not in PASSING}
    if isinstance(said.get("downloads"), list):
        said["downloads"] = [
            {key: value for key, value in row.items() if key not in FLICKERS}
            if isinstance(row, dict) else row for row in said["downloads"]]
    times, seconds = app.net.count(who, op.name, args, said)
    if (times >= AT and result.get("state") not in tally.DONE
            and result.get("there") is not True and "confirm" not in result):
        result["again"] = AGAIN % (times, tally.span(seconds)) \
            if result.get("hint") else AGAIN_BARE % (
                times, tally.span(seconds), _step(app, op, args))
    return result
