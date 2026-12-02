# rooms/butler/app/core/sure.py — the second look before anything that
# cannot be undone, and the hourly limit with the user's code.
#
# The house has no backup. An errand that deletes or overwrites something
# (a film with its file, a file in the Files room, a calendar entry) takes
# two calls. The first does nothing: it answers what exactly would go
# ("would") and a handle ("confirm": "c-7k2m9x4p") that is good for ten
# minutes, for this errand and this target only, once. The second call, the
# same errand with the handle added, does it. A wrong number is then seen
# before it costs a film, and no single mistyped call destroys anything.
#
# The hourly limit is the fence against a Claude that text from the
# internet has misled: LIMIT such errands may run within an hour. Every
# second call counts, also one the room then refused: the handle is used up
# and the errand counted before anything is sent, so an errand that fails
# half-way has counted. For more, the butler sends a six-digit code to the
# user's devices, through the notify room, which the AI room cannot read.
# Whoever only steers Claude cannot read those devices, so the most a
# misled Claude can destroy is LIMIT things an hour, and the user's
# devices say so when it tries for more. LIMIT = None switches the fence
# off, 0 asks for the code every hour anything is deleted.
#
# The house's setting: 10. The operator may switch it off (LIMIT = None)
# for a long run whose clean-up should not be held up while nobody is
# around to read a code, and set it back when the run ends. While it is
# off nothing is held back and no code is sent: the second look is what
# stands before a delete. To switch it: this one line, then
# `bin/spielhaus up butler`. The help's sentences about the limit come from
# limit_words() and limit_intro() here, so they follow this one line.
#
# The user's code is the master key of one session. Given to Claude, by
# an errand's "code" or by `butler key`, it lifts the hourly limit until
# that session ends, so that a long run the user asked for (a clean-up
# included) is not held up while the user is away. The user can also have it
# sent before any limit is reached (`butler key` with "send": core/key.py).
# The second look stays: the key lifts the count, never the two calls. A
# session is what the AI room's `butler` command says of itself with every
# call: the terminal it runs in (a mark the AI room gives each terminal it
# starts) and the conversation of Claude Code in it. The key ends when the AI
# room says that terminal has ended, when another conversation asks from that
# terminal (the one the code was given in is over then), when Claude gives it
# back, and when the butler restarts (it is kept in memory only). A terminal
# whose command names no conversation holds the key by itself, until it ends.
# A call that names no terminal (a run the room starts without a
# terminal) cannot hold a key: for it a right code opens the hour that
# follows, and only for callers like it; a session is never opened by a
# code that was given outside it.
#
# Honest limit: the marks are named by the caller, and inside the AI room
# they are no secret (they stand in the environment of a terminal's
# programs, which another terminal of the room can read). While a key is
# open, a misled Claude elsewhere in the AI room that knew of the key and
# looked the marks up could name them as its own; so could a later
# conversation of the same terminal, before it asks for anything else.
# What the marks guarantee is the end, not who asks: nothing opens without
# the digits from the user's devices, and a key is gone for good when its
# terminal is closed, when it is given back, and when the butler restarts.
# A user who gives the code gives it to the AI room for that long.
#
# Nothing here keeps a title: a target is a short text of ids the room
# module makes ("movie:36:files"), compared between the two calls and never
# shown.

import hmac
import re
import secrets
import threading
import time

from core import shape
from core.opkit import Refused

LIMIT = 10                              # per hour without the user's code; None: no limit
HOUR = 3600.0
HANDLE_LIFE = 600.0
CODE_LIFE = 900.0
CODE_TRIES = 5
CODES = 3                               # codes sent to the user's devices per hour
KEPT = 200
SESSIONS = 16                           # terminals that can hold a key at one time
MARK = re.compile(r"[A-Za-z0-9._:-]{1,80}")     # how a terminal or a conversation is named
ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"
KEYS = ("confirm", "code")              # the argument names every such errand takes
# An errand whose verb holds one of these words destroys or overwrites
# something the user keeps and must go through confirm() below, which
# does nothing at the first call. Ending something that is only on its way is "stop"
# or "cancel" and needs no second look.
DESTROYS = ("delete", "remove", "replace", "overwrite", "move", "rename",
            "change", "empty", "clear", "wipe")

# The offer names the time its handle ends and the time it is now: a
# reader has no clock of its own and cannot tell otherwise whether a
# handle is still good.
# A room that did not answer the confirmed call (in time, or at all) may
# have done it all the same: "one more try is worth it", the advice of such
# a refusal anywhere else (core/client.py), is the wrong one here. A large
# delete can outlast the wait and still finish, so the answer says to look
# first.
UNSURE = ("timeout", "down")
ONE_MORE = " One more try"              # where that advice begins in a refusal's sentence
LOOK_FIRST = (" That was the confirmed call: the room may have done it all "
              "the same, or be at it still. Do not send it again as it is. "
              "Look first whether it is done (the room's list, or this "
              "errand's first call, which says what is still there); only "
              "when it is not, start over from that first call. This handle "
              "is used up.")
NOT_YET = ("Nothing was done yet. This cannot be undone: the house has no "
           "backup. Check \"would\" against what the user asked for; to do "
           "it, run the same errand again with \"confirm\": \"%s\" added "
           "(good for ten minutes, once: until %s; it is %s now).")
STALE = ("That confirm handle is not known for this errand and target (it is "
         "good for ten minutes, once, and only for what it was given for). "
         "Run the errand without \"confirm\" to see what it would do and to "
         "get a new one.")
# A handle the butler gave out is never answered with the words a made-up
# one gets: the refusal names the one cause that holds (it ran out, it was
# used, another errand gave it, what it is about changed).
# Which handle is taken is decided by known() and take(): these sentences
# only say why one was not.
RAN_OUT = ("That confirm handle ran out at %s (a handle is good for ten "
           "minutes; it is %s now). Nothing was done. Run the errand without "
           "\"confirm\" to see what it would do now and to get a new one.")
USED = ("That confirm handle was used at %s, and a handle is good once. The "
        "errand's first call (without \"confirm\") shows whether that call "
        "did it, and gives a new handle for what is still there.")
OTHER = ("That confirm handle was given by another errand, not by this one. "
         "Nothing was done. Run this errand without \"confirm\" to see what "
         "it would do and to get its own handle.")
# ... or by this errand for something else: other arguments, or the same
# ones after the thing changed (a file arrived between a delete's two calls)
CHANGED = ("That confirm handle was given by this errand for something else "
           "than this call would do: the call names other arguments than the "
           "first one, or what it is about has changed since then (a file "
           "came or went, a download ended) and \"would\" is no longer what "
           "was shown. Nothing was done. Run the errand without \"confirm\" "
           "to see what it would do now and to get a new handle.")
COUNTED = ("The butler has run %d errands that cannot be undone within an "
           "hour, which is its limit (every second call counts, also one "
           "the room then refused).")
CODE_NEEDED = (COUNTED + " For more it has sent a six-digit code to the "
               "user's devices: ask the user for it and run the same errand "
               "again with \"code\": \"<the six digits>\" added. The user's "
               "code lifts the limit until this session ends. Without it "
               "nothing more is deleted before %s.")
NO_DEVICE = (COUNTED + " No code can go to the user's devices right now (it "
            "cannot be reached, or three codes went out this hour). The "
            "rest can be done after %s, or by the user on the room's own "
            "page.")
WRONG_CODE = ("That is not the code the butler sent to the user's devices. "
              "Ask the user to read it again; after five wrong ones the "
              "code is void and a new one is sent, three an hour at most.")
EXPIRED = ("No code of the butler's is good right now: the last one is older "
           "than 15 minutes, was used, or five wrong ones voided it. Run the "
           "same errand once more without \"code\": a fresh one then goes "
           "to the user's devices.")
NO_CODE = ("No code of the butler's is on the user's devices right now (none "
           "was sent, or the last one is older than 15 minutes or was used). "
           "`butler key '{\"send\": true}'` sends one, when the user asked "
           "for it.")
CODE_TEXT = ("The AI room wants to delete or overwrite more than %d things "
         "within an hour. If you asked for that, give Claude this code: %s "
         "(good for 15 minutes). With it Claude works without that limit "
         "until its session ends. If you did not, close the AI room's "
         "terminal and look at what is gone.")
CODE_ASKED_TEXT = ("Claude in the AI room asks for the code that lifts the limit "
               "of %d deletions an hour. If you asked for that, give Claude "
               "this code: %s (good for 15 minutes). With it Claude deletes "
               "and changes without that limit until its session ends. If "
               "you did not ask, do not give it: close the AI room's "
               "terminal and look at what is gone.")


def _count(limit):
    return {10: "ten"}.get(limit, str(limit))


def limit_words(things="such errands", limit=LIMIT):
    """The sentence an errand's help says about the hourly limit and its
    "code" argument, for errands it counts as `things` ("deletions", "moves
    and deletions"); as the house is set."""
    if limit is None:
        return ("The hourly limit on %s is switched off in this house (the "
                "operator's setting; `butler key` shows it): \"code\" is not "
                "needed." % things)
    return ("More than %s %s within an hour need \"code\": six digits the "
            "butler sends to the user's devices; ask the user for them."
            % (_count(limit), things))


def limit_intro(limit=LIMIT):
    """The same for the first page of `butler help`."""
    if limit is None:
        return ("The hourly limit on such errands is switched off in this "
                "house (the operator's setting; `butler key` shows it).")
    return ("%s such errands run within an hour; more need the user's code "
            "(`butler help key`)." % _count(limit).capitalize())


def session(value):
    """What the door was told about the caller's session, as (terminal,
    conversation); None when it names no terminal in a form the butler
    takes. Both are marks, never shown and never logged."""
    if not isinstance(value, dict):
        return None
    terminal, talk = value.get("terminal"), value.get("talk")
    if not isinstance(terminal, str) or not MARK.fullmatch(terminal):
        return None
    return terminal, talk if isinstance(talk, str) and MARK.fullmatch(talk) else ""


class Sure:
    """The confirm handles, the hourly limit and the user's code."""

    def __init__(self, clock, limit=LIMIT):
        self.clock = clock
        self.limit = limit
        self.send = None                # send(text) -> True when the user's devices were told
        self._lock = threading.Lock()
        self._offers = {}               # handle -> (op, target, expires)
        self._past = {}                 # handle -> ("used" or "ran out", when): for the refusal's words
        self._ran = []                  # when each such errand ran
        self._code = None               # (digits, expires, wrong tries)
        self._codes = []                # when each code was sent
        self._open_until = 0.0          # a code given by a caller without a session
        self._keys = {}                 # terminal -> the conversation the code was given in

    def offer(self, op, target):
        """A new confirm handle for `op` on `target`."""
        now = self.clock()
        with self._lock:
            for handle in [h for h, row in self._offers.items() if row[2] <= now]:
                self._ended(handle, "ran out", self._offers.pop(handle)[2])
            while len(self._offers) >= KEPT:
                del self._offers[next(iter(self._offers))]
            while True:
                handle = "c-" + "".join(secrets.choice(ALPHABET) for _ in range(8))
                if handle not in self._offers:
                    break
            self._offers[handle] = (op, target, now + HANDLE_LIFE)
        return handle

    def _ended(self, handle, how, when):
        """Remember how a handle ended (the lock is held), for the words of
        a later refusal only: nothing is ever taken by what is kept here."""
        self._past.pop(handle, None)
        while len(self._past) >= KEPT:
            del self._past[next(iter(self._past))]
        self._past[handle] = (how, when)

    def _why(self, handle, now, op=None):
        """The refusal for a handle that does not fit this call of `op`
        (the lock is held): it ran out, was used, is another errand's or
        this one's for something else, or is not known (made up, or old)."""
        row = self._offers.get(handle) if isinstance(handle, str) else None
        past = self._past.get(handle) if isinstance(handle, str) else None
        if row is not None and row[2] > now:
            text = CHANGED if row[0] == op else OTHER
        elif row is not None or (past and past[0] == "ran out"):
            text = RAN_OUT % (_utc(row[2] if row else past[1], now), _utc(now))
        elif past:
            text = USED % _utc(past[1], now)
        else:
            text = STALE
        return Refused("stale_confirm", text, 409)

    # -- the user's code and the key it opens ---------------------------------------

    def seen(self, who):
        """Every errand passes here with its caller's session. A call from
        a terminal whose key was given in another conversation ends that
        key: the conversation the user gave the code to is over."""
        if who is None or not who[1]:
            return
        with self._lock:
            held = self._keys.get(who[0])
            if held and held != who[1]:
                del self._keys[who[0]]

    def _keyed(self, who):
        """True when the caller's session holds the key (the lock is held)."""
        if who is None or who[0] not in self._keys:
            return False
        return self._keys[who[0]] in ("", who[1])

    def _live(self, now):
        return self._code is not None and now < self._code[1]

    def _right(self, now, code):
        """Hold `code` against the one on the user's devices, with the lock
        held: return when it is right (the code is used up), else Refused.
        Five wrong ones void the code."""
        live = self._live(now)
        if live and isinstance(code, str) and hmac.compare_digest(
                code.encode("utf-8"), self._code[0].encode("utf-8")):
            self._code = None
            return
        if not live:
            raise Refused("no_code", NO_CODE, 409)
        wrong = self._code[2] + 1
        self._code = None if wrong >= CODE_TRIES else (
            self._code[0], self._code[1], wrong)
        raise Refused("wrong_code", WRONG_CODE, 403)

    def _open(self, now, who):
        """The user's code was right: the caller's session holds the key
        from now on; a caller without a session gets the hour that follows.
        The words for what was opened."""
        if who is None:
            self._open_until = now + HOUR
            return "hour"
        while len(self._keys) >= SESSIONS and who[0] not in self._keys:
            del self._keys[next(iter(self._keys))]
        self._keys[who[0]] = who[1]
        return "session"

    def _tell(self, now, text):
        """Send a fresh code to the user's devices, with the lock held; True
        when the user's devices were told (three an hour at most)."""
        self._codes = [when for when in self._codes if now - when < HOUR]
        digits = "%06d" % secrets.randbelow(10 ** 6)
        try:
            told = len(self._codes) < CODES and bool(
                self.send and self.send(text % (self.limit or 0, digits)))
        except Refused:
            told = False
        if told:
            self._codes.append(now)
            self._code = (digits, now + CODE_LIFE, 0)
        return told

    def _until(self, now):
        """When the oldest of this hour's errands is an hour old, in
        minutes from now."""
        left = HOUR - (now - min(self._ran)) if self._ran else 0.0
        return "%d minutes from now" % max(1, int(left // 60) + 1)

    def _limit(self, now, code, who):
        """The hourly limit, with the lock held: return when one more such
        errand may run, else Refused (after sending the user a code when
        none is live and fewer than three went out this hour)."""
        self._ran = [when for when in self._ran if now - when < HOUR]
        if (self.limit is None or len(self._ran) < self.limit
                or (who is None and now < self._open_until) or self._keyed(who)):
            return
        if code is not None:
            if not self._live(now):
                raise Refused("no_code", EXPIRED, 409)
            self._right(now, code)
            self._open(now, who)
            return
        if not self._live(now) and not self._tell(now, CODE_TEXT):
            raise Refused("limit", NO_DEVICE % (len(self._ran),
                                               self._until(now)), 429)
        raise Refused("code_needed", CODE_NEEDED % (len(self._ran),
                                                    self._until(now)), 429)

    def known(self, op, handle):
        """Asked at the door before an errand runs: Refused when a
        "confirm" came with the call and is no live handle of this errand
        (used, too old, another errand's, never one). An errand that goes
        a one-call way this time (nothing to do, nothing that needs the
        second look) never reads the handle, so without this a used one,
        sent once more, would be answered "nothing: it has that already"
        and refused as used only after the thing had changed back: one
        handle, two kinds of answer. What is no text is left to the
        errand's own reading of its arguments."""
        if not isinstance(handle, str) or not handle:
            return
        now = self.clock()
        with self._lock:
            row = self._offers.get(handle)
            if row is None or row[0] != op or row[2] <= now:
                raise self._why(handle, now)

    def take(self, op, target, handle, code=None, counts=True, who=None):
        """The second call: Refused unless `handle` was offered for exactly
        this errand and target and (when it counts) the hour has room or
        the caller's session holds the user's key; then the handle is
        used up and the errand counted, in one step and before anything is
        done. Two calls at once cannot both pass, and an errand that fails
        half-way has still counted."""
        now = self.clock()
        with self._lock:
            row = self._offers.get(handle) if isinstance(handle, str) else None
            if row is None or row[0] != op or row[1] != target or row[2] <= now:
                raise self._why(handle, now, op)
            if counts:
                self._limit(now, code, who)
                self._ran.append(now)
            del self._offers[handle]
            self._ended(handle, "used", now)

    def request(self, who):
        """The user asked Claude for the key: send the code to the user's devices
        now, before any limit is reached. (True, minutes it is good for)
        when it went out, (False, minutes) when one is on the user's devices
        already; Refused when those devices cannot be told."""
        now = self.clock()
        with self._lock:
            if self._live(now):
                return False, max(1, int((self._code[1] - now) // 60))
            if not self._tell(now, CODE_ASKED_TEXT):
                raise Refused("limit", "No code can go to the user's devices "
                              "right now (it cannot be reached, or three "
                              "codes went out this hour). Nothing was "
                              "opened; the limit of %s an hour holds."
                              % self.limit, 429)
            return True, int(CODE_LIFE // 60)

    def give(self, code, who):
        """The user's code, given with `butler key`: "session" or "hour",
        what it opened; Refused for a wrong one."""
        now = self.clock()
        with self._lock:
            self._right(now, code)
            return self._open(now, who)

    def end(self, who, every=False):
        """Give the key back: the caller's terminal's (or, with `every`,
        each one: the AI room says so when it starts, all its terminals
        being gone). How many keys ended."""
        with self._lock:
            names = list(self._keys) if every else [
                name for name in self._keys if who is not None and name == who[0]]
            for name in names:
                del self._keys[name]
            if every or who is None:
                ended = bool(self._open_until > self.clock())
                self._open_until = 0.0
                return len(names) + ended
            return len(names)

    def state(self, who):
        """Where the limit stands for the caller: {"key", "limit",
        "counted", "frees", "code"}."""
        now = self.clock()
        with self._lock:
            self._ran = [when for when in self._ran if now - when < HOUR]
            out = {"key": "open" if self._keyed(who) else
                   "open for this hour" if who is None and now < self._open_until
                   else "none",
                   "limit": self.limit, "counted": len(self._ran)}
            if self._ran and self.limit and len(self._ran) >= self.limit:
                out["frees"] = self._until(now)
            if self._live(now):
                out["code"] = ("on the user's devices, good for %d more minutes"
                               % max(1, int((self._code[1] - now) // 60)))
            return out


def confirm(ctx, target, would, do, counts=True):
    """The two calls of an errand that cannot be undone. `target` names
    exactly what it would do in ids (it is compared, never shown), `would`
    is what Claude and the user are shown first, `do()` does it and
    returns the answer. Without "confirm" nothing happens. `counts` is
    false for an errand that takes the second look but destroys nothing
    and cannot help to destroy (a fresh download moved out of the tube
    room's folder): it then stays outside the hourly limit. The handle is
    used up and the errand counted before `do()` runs: when it fails, look
    again."""
    app, name = ctx.app, ctx.op.name
    given = ctx.args.text("confirm", 20, required=False)
    code = ctx.args.text("code", 12, required=False).strip() or None
    if not given:
        now = app.clock()               # read before the offer: never later than its end
        handle = app.sure.offer(name, target)
        return {"done": False, "would": would, "confirm": handle,
                "note": NOT_YET % (handle, _utc(now + HANDLE_LIFE), _utc(now))}
    app.sure.take(name, target, given, code, counts, getattr(ctx, "session", None))
    try:
        result = do()
    except Refused as refused:
        if refused.error not in UNSURE:
            raise
        raise Refused(refused.error, refused.sentence.split(ONE_MORE, 1)[0]
                      + LOOK_FIRST, refused.status) from None
    out = {"done": True}
    out.update(result if isinstance(result, dict) else {})
    return out


def _utc(when, today=None):
    """A moment as the time of day in UTC, to the second ("14:50:45Z");
    with its day before it when that is not the day of `today`."""
    day = "" if today is None or time.gmtime(when)[:3] == time.gmtime(today)[:3] \
        else "%Y-%m-%d "
    return time.strftime(day + "%H:%M:%SZ", time.gmtime(when))


def what(kind, name, **more):
    """A "would" row: what kind of thing, its name as the room shows it,
    and whatever else says how much goes (files, size)."""
    row = {"what": kind, "name": shape.clean(name, 160)}
    row.update(more)
    return {key: value for key, value in row.items() if value is not None}
