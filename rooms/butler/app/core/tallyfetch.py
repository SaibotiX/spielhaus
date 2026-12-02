# rooms/butler/app/core/tallyfetch.py — one fetch as the tally (core/tally.py)
# remembers it: what a look at its status changes (see), the verdict of a
# check (judge), what it has spent and why nothing more is tried for it
# (spent, ended). Kept beside the tally so that neither file grows past
# what one reads in one go; core/tally.py passes these names on.
#
# One call of a wait is one check, with two exceptions. A fetch in trouble
# answers a wait at once, so waits that are asked together (two terminals,
# a wait run again while the first still runs, a dozen at the same moment)
# would each count, and "the same trouble three times" would end a fetch
# within a second, with no step taken and none possible in between. So a
# troubled check that comes sooner than SOON after the last one, with the
# same trouble and nothing tried since, is that same check: it gets the
# same verdict and is not counted. At most one check in SOON seconds counts
# that way, so asking without end still ends.
# And waits that run at the same moment while all is well are one check
# too: a wait that began before the last counted verdict was given, and
# comes to the same verdict, has seen nothing the other did not. It gets
# that verdict's number, and the schedule moves on once, not once for
# each.

from core import tallymark
from core.tallymark import failures, fall, fingerprint, mark_of, shares
from core.tallytext import SAME, SCHEDULE, span

SLOW = 2700.0                           # "downloading" that came no closer for this long
LONGEST = 12 * 3600.0                   # a fetch followed longer than this is given up
SOON = SCHEDULE[0]                      # a troubled check asked again sooner is the same check
DONE = ("have", "done")
HOLD = ("not_released",)
IDLE = ("searching", "loading")         # alive, and nothing is on its way: no step forward
TROUBLED = ("trouble", "stalled", "exhausted")


class Fetch:
    """One thing being fetched, as the tally remembers it."""

    def __init__(self, room, key, now):
        self.room, self.key = room, key
        self.again = self.kind = ""
        self.started = self.looked = self.moved = self.grew = self.since = now
        # `started`: where the twelve hours run from (set anew at a release and
        # after a pause by hand). `begun`: when this fetch began, which is what
        # "following" says; a stop and a start by hand do not set it back.
        # Only a fetch that had arrived and is fetched anew begins again, and
        # its checks are then counted from one too.
        self.begun = now
        self.step = self.checks = self.tries = self.same = self.asked = 0
        self.state = self.verdict = self.mark = self.trouble = self.word = ""
        self.over = self.over_why = ""  # the mark it was given up at, and why
        self.sore = ""                  # the fingerprint of its trouble alone
        self.blind = 0                  # checks in a row during which the room did not answer
        self.idle = 0                   # troubled checks in a row with nothing tried between
        self.told = 0.0                 # when a troubled check was last counted
        self.judged = 0.0               # when a check was last counted at all
        self.carried = 0                # tries taken over from the fetch before it (begin)
        self.followed = False           # begun, waited for or acted on (not only counted)
        self.best = -1.0
        self.parts = {}                 # how far each download had come at the last look
        self.fell = []                  # [from, to] percent of one that fell back, until judged
        self.falls = 0                  # how often one fell back
        self.cause = ""                 # "fell", "asked": what the last verdict was about
        self.seen = 0.0                 # when its status was last looked at (see)
        self.old = None                 # failures that were history before the fetch began
        self.fails = []                 # fingerprints of what failed since
        self.log = []                   # [[when, what]]: what was tried
        self.first = 0.0                # when a part of it was first tried under another name
        self.still = now                # when a look last found it changed (judge: stalled)
        self.tie = ""                   # a fingerprint of the download it follows (Tally.tie)
        self.releases = []              # ... and of the search rows a grab of which became it

    def see(self, answer, now, failed=failures, falls=True):
        """Take one look at the fetch's status into account. `falls` is
        false for a room whose percent is that of the file being fetched
        right now (the Tube room): there a lower percent is the next file,
        not a download that lost what it had."""
        mark, far, self.sore = mark_of(answer)
        state = str(answer.get("state") or "")
        parts = shares(answer)
        fell = fall(self.parts, parts) if falls else []
        if fell:
            self.fell, self.best = fell, far    # it goes on from where it fell to
        self.parts = dict(list({**self.parts, **parts}.items())[-tallymark.PARTS:])
        if mark != self.mark:
            self.moved = self.still = self.changed(answer, now)
        if state != self.state or far > self.best:
            self.grew, self.best = now, far
        self.mark, self.state, self.looked, self.seen = mark, state, now, now
        seen = [fingerprint(text) for text in failed(answer)][:40]
        if self.old is None and (self.log or self.first):
            # the first look at a fetch something was tried for already (a
            # grab by hand, a retry): only what failed up to that first try
            # is history. A download that failed between the grab and the
            # first check was never counted.
            # The fetch's own first try is the mark, or the first one for a
            # part of it (`first`: two episodes grabbed one by one and then
            # waited for together). Nothing wider: its season's start is
            # older, and what the room failed at by itself before anybody
            # tried anything is no debt of this fetch.
            mark = min(when for when in (self.first, self.log[0][0] if self.log else 0)
                       if when)
            self.old = [fingerprint(text) for text in failed(
                tallymark.before(answer, mark))][:40]
        elif self.old is None:
            self.old = seen
        for one in seen:
            if one not in self.old and one not in self.fails:
                self.fails.append(one)

    def changed(self, answer, now):
        """When the change this look found came about: now, as far as the
        tally can tell. A room that knows how long the state it shows has
        held (tallymark.held) says more: the change is that old, but no
        older than the last look or try, which found something else. So a
        torrent that has waited for its description since its grab is
        judged by that whole wait, not from the first look."""
        held = tallymark.held(answer)
        if held is None:
            return now
        known = bool(self.seen or self.log)     # looked at, or tried, before
        return max(self.looked, now - held) if known else now - held

    def spent(self):
        return max(self.tries, len(self.fails))

    def fresh(self):
        """Forget what was spent: what failed so far is history, what was
        tried is forgotten. For a fetch nobody touched for two hours
        (core/tally.py: may), and for one that had arrived and is fetched
        again: what it took to get there is no debt of the next fetch (a
        film that came in at the fifth try and was deleted on purpose is no
        failed fetch when it is wanted again)."""
        self.old = None if self.old is None else self.old + self.fails
        self.fails, self.falls, self.log, self.first = [], 0, [], 0.0
        self.tries = self.same = self.idle = self.carried = 0
        self.trouble = self.over = self.over_why = ""

    def ended(self, budget, given_up=True):
        """Why nothing more is tried for this fetch ("5 things were tried",
        "the same trouble came back 3 times in a row"); "" while a further
        try may be made, and for a fetch that arrived. With `given_up`
        false only the budget is asked about, not a fetch that was given up
        for another reason."""
        if self.verdict == "done":
            return ""
        if self.spent() >= budget:
            return self.spent_why()
        if given_up and self.over and self.verdict == "exhausted":
            return self.over_why or "it was given up"
        return ""

    def count(self, mark, now):
        """One more troubled check, with `mark` as what it found. A state
        whose patience is below nothing is not counted: nothing but a hand
        ends a download somebody paused by hand, so its check says stalled
        at once, as often as it is asked, and that is no trouble of the
        fetch: counted, three such checks would give the fetch up and
        refuse its next try for two hours."""
        self.same = self.same + 1 if mark == self.trouble else 1
        self.trouble, self.told = mark, now
        self.idle += 1

    def last_try(self, budget, alive):
        """True while the budget is spent, not overrun, no check has given
        the fetch up, and its last try may still be on its way: the last
        look found it in a state of `alive`, or a try was made since that
        look. A wait still follows that one to its end (judge)."""
        if self.spent() != budget or (self.over and self.verdict == "exhausted"):
            return False
        return self.state in alive or bool(self.log) and self.log[-1][0] > self.seen

    def owes(self):
        """True for a fetch whose trouble or spent budget must outlive a
        stop. A count kept only by repeat() owes nothing: the room that
        counts forgets it when what it counted has changed."""
        return bool(self.spent() or (self.verdict in TROUBLED and not self.word))

    def stale(self, now, quiet):
        """True when the state is a moving one and nothing changed for
        longer than its patience."""
        patience = quiet.get(self.state)
        return patience is not None and now - self.moved > patience

    def judge(self, now, budget, quiet, unseen=False, since=None):
        """(verdict, why) for the look just taken; moves the schedule.
        `since` is when the wait that asks began: when another wait's
        verdict was counted after that and this one comes to the same
        (fine, slow, hold or done), it is that same check."""
        state, why, self.cause, held = self.state, "", "", False
        self.blind = self.blind + 1 if unseen else 0
        # a wait's check took the fetch over: a count of calls that an errand
        # kept for it (core/tallyrepeat.py) is over, and the next such call
        # is a first one (an add that a stalled check itself named must not
        # be told "exhausted" by the count its first call began); the checks
        # bound the fetch from here on.
        self.word = ""
        rested = {"hold": HOLD, "done": DONE}.get(self.verdict)
        if rested and state not in rested and not unseen:
            self.started, self.falls = now, 0   # released, or fetched anew, since then
            if self.verdict == "done":
                self.fresh()
                self.begun, self.checks = now, 0
        if unseen:
            verdict = "unseen"
            if self.blind >= SAME:
                verdict, why = "exhausted", ("the room did not answer during "
                                             "%d checks in a row" % self.blind)
        elif self.over and self.over == self.mark:
            verdict, why = "exhausted", self.over_why   # nothing changed since
        elif state in DONE:
            verdict = "done"
        elif state in HOLD:
            verdict = "hold"
            self.started = now          # the twelve hours run from its release
        elif state in quiet and not self.stale(now, quiet):
            verdict = "fine"
            self.falls += 1 if self.fell else 0
            if self.falls >= SAME:
                verdict, why = "exhausted", (
                    "its download fell back %d times: the download client "
                    "keeps losing what it fetched" % self.falls)
            elif self.fell:
                verdict, self.cause = "trouble", "fell"
                why = "its download fell back from %d to %d percent" % tuple(self.fell)
            elif self.spent() > budget:
                verdict, why = "exhausted", (
                    "%s (the room may still be trying a further release by "
                    "itself; its status shows later whether one arrived)"
                    % self.spent_why())
            elif now - self.started > LONGEST:
                verdict, why = "exhausted", ("it has been followed for %s"
                                             % span(now - self.started))
            elif state == "downloading" and now - self.grew > SLOW:
                verdict, why = "slow", ("it has come no closer for %s"
                                        % span(now - self.grew))
                self.grew = now
            elif self.spent() == budget:
                why = "%s: %s is the last try the butler follows" % (
                    self.spent_why(), "what the room takes next"
                    if state in IDLE else "what is on its way now")
            elif self.trouble == self.mark + ":stalled":
                # told as stalled, and nothing has changed since: this check
                # is the patience the last one gave it, and says so
                self.cause = "standing"
                why = ("it still says %s, and nothing about it has changed "
                       "for %s: the last troubled check called that stalled "
                       "(%d of %d)" % (state, span(now - min(self.still, self.moved)),
                                       self.same, SAME))
        else:
            stalled = state in quiet
            mark = self.mark + ":stalled" if stalled else self.sore
            if (not stalled and mark == self.trouble and self.idle
                    and self.verdict == "trouble" and 0 <= now - self.told < SOON):
                self.fell = []          # the same check as a moment ago (see the top)
                self.cause = "asked"    # its sentence: core/tallytext.py
                return "trouble", (
                    "asked again %s after the last check, with nothing tried "
                    "in between: this is that same check and is not counted "
                    "again" % span(now - self.told))
            verdict = "stalled" if stalled else "trouble"
            if stalled:
                # how long it has really stood still, not the time since the
                # last such verdict
                why = ("nothing about it has changed for %s while it said "
                       "%s" % (span(now - min(self.still, self.moved)), state))
                self.moved = now        # the next look gets a full patience again
            held = stalled and quiet.get(state, 0.0) < 0    # by a hand: see count()
            if not held:
                self.count(mark, now)
            if held:
                pass                    # told as stalled, and never counted
            elif self.spent() >= budget:
                verdict, why = "exhausted", self.spent_why()
            elif self.same >= SAME:
                verdict, why = "exhausted", (
                    "the same trouble came back %d times in a row" % self.same)
            elif self.idle >= budget:
                verdict, why = "exhausted", (
                    "%d checks in a row found it in trouble and nothing was "
                    "tried between them" % self.idle)
            elif now - self.started > LONGEST:
                verdict, why = "exhausted", ("it has been followed for %s"
                                             % span(now - self.started))
        if unseen:
            pass                        # what was known before the room went quiet stands
        elif verdict == "exhausted":
            self.over, self.over_why = self.mark, why
        else:
            self.over = self.over_why = ""
        if verdict in ("done", "hold") or (
                verdict == "fine" and state not in IDLE
                and self.mark != self.trouble.partition(":")[0]):
            self.same, self.idle, self.trouble = 0, 0, ""   # it really moved on
        if not unseen:
            self.fell = []
        if (since is not None and 0 < since <= self.judged and verdict == self.verdict
                and verdict in ("fine", "slow", "hold", "done")):
            return verdict, why         # it ran beside the check that was counted
        if verdict == "done" and self.verdict == "done" and self.judged:
            # there at the last check already: a look, no new check, so two
            # waits of a fetch that is there, sent at the same moment, are
            # one check, as two waits of a download on its way are. One that
            # came in while nobody waited (core/tally.py: close) was told by
            # no check yet: the first that tells it is counted.
            return verdict, why
        if verdict == "fine":
            self.step += 1
        elif verdict not in ("slow", "unseen"):
            self.step = 0
        self.checks += 1
        # a pause by hand is told as stalled and kept as "hold", which owes
        # nothing: a stop and a new start after it are no try (owes)
        self.verdict, self.judged = "hold" if held else verdict, now
        return verdict, why

    def spent_why(self):
        return " and ".join(text % count for text, count in (
            ("%d downloads failed", len(self.fails)),
            ("%d things were tried", self.tries)) if count)

    def tried(self, now):
        return ["%s, %s ago" % (what, span(now - when))
                for when, what in self.log[-6:]]
