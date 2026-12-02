# rooms/butler/app/core/tallytext.py — the words of the tally
# (core/tally.py): the schedule of the checks, a length of time in plain
# words, the sentence for each verdict and the "check" block an answer
# carries, a row of `butler pending`, and the check of a value read back
# from the tally's file. Kept beside the tally so that neither file grows
# past what one reads in one go; core/tally.py passes these names on.

import re

from core import ways
from core.tallymark import number

SCHEDULE = (30.0, 30.0, 60.0, 60.0, 120.0, 120.0, 240.0, 240.0, 480.0)
BUDGET = 5                              # tries, or failed downloads, per fetch
# The first lines of every wait's help. They name the tool's timeout
# plainly, so that "a timeout of ten minutes" is not read as an argument
# of the errand, which has none.
TEN = ("Give the command ten minutes: set the timeout of the tool that runs "
       "it (600000 ms). That is the terminal's limit for one command and no "
       "argument of the errand, which takes none called \"timeout\". The "
       "checks come after 30 s, 30 s, 1, 1, 2, 2, 4, 4 and then 8 minutes "
       "while all is well, and start over at 30 s after trouble.")


# A further try that is refused while the last one is still coming: the
# refusal sends its reader to the wait, which says fine, and not to the
# user to report and stop.
LAST_TRY = ("But the last try is still followed to its end: run %s and do "
            "what its check says. Do not end what is on its way for another "
            "try: none would be made here after it.")


# a wait whose caller went away (a terminal that cut the command off): its
# check is not counted, since nobody sees it
GONE = ("The caller went away before this wait ended: its check is not "
        "counted.")


def window(step):
    """How long the check after `step` good ones may take, in seconds."""
    return SCHEDULE[min(max(step, 0), len(SCHEDULE) - 1)]


def span(seconds):
    """A length of time in plain words: "30 s", "4 min", "2 h 5 min"."""
    seconds = max(0, int(round(seconds)))
    if seconds < 90:
        return "%d s" % seconds
    minutes = int(round(seconds / 60.0))
    if minutes < 90:
        return "%d min" % minutes
    return "%d h %d min" % (minutes // 60, minutes % 60)


SAYS = {
    "fine": "On its way. Run `%(again)s` again; it comes back within "
            "%(next)s, or sooner when something needs a decision.",
    "fine:searching": "The room is searching; nothing is on its way yet. Run "
                      "`%(again)s` again; it comes back within %(next)s, or "
                      "sooner when the search has ended.",
    "slow": "It is alive but slow. Keep waiting with `%(again)s`, or look "
            "whether another release would be faster.",
    "unseen": "The %(room)s room stopped answering during this wait; nothing "
              "says the fetch failed. Run `%(again)s` again.",
    "hold": "Nothing to do until it is released; the room takes it by itself "
            "then. Tell the user when that is, as far as this answer says "
            "(its dates, or its hint when no date is known), and stop "
            "waiting.",
    "stalled": "Look why it does not move (the answer's own hint, the "
               "download clients) and take that step; `%(again)s` then "
               "starts over with a look after 30 s.",
    "trouble": "It needs a decision: read \"hint\" in this answer and take "
               "the step it names, then run `%(again)s`.",
    "fell": "The download lost what it had and is on its way again from "
            "there. A download client does that when the client itself "
            "started anew or threw away what it had fetched: `butler "
            "torrents.transfer` says since when the torrent client runs, "
            "`butler usenet.queue` what the Usenet client is doing. Once is "
            "survivable: run `%(again)s`. The third time ends the fetch "
            "here; another release would fare no better, so tell the user "
            "then that the download client keeps losing its work.",
    "exhausted": "Stop following this here: %(why)s. Asking or trying the "
                 "same again will not help. %(way)s",
    # the checks between two "stalled" ones: a standstill that was told gets
    # one more patience. Those checks are still "fine" (the step that was
    # taken needs its time), but say what they found rather than "on its
    # way" (core/tallyfetch.py: judge).
    "standing": "It has not moved: this check gave it the time a step needs "
                "to work and found it as the last troubled check left it. "
                "When no step was taken yet, take the one that check named "
                "(the answer's own hint) before you wait again. `%(again)s` "
                "looks once more; the next check that finds it unchanged for "
                "a whole patience counts as the same standstill again, and "
                "the third such check ends the fetch here.",
    # a troubled check asked again within half a minute with nothing tried
    # (core/tallyfetch.py: judge). A look, as the hint says (a release
    # list, which may be empty), is no try, and the sentence says what to
    # do when no step is left.
    "asked": "This is the last check once more, and it is not counted: "
             "nothing was tried since. A look (a status, a list of releases) "
             "is no try. Take a step the hint names, then run `%(again)s`. "
             "When none is left (the release list is empty, a retry was made "
             "and changed nothing), do not wait again: the fetch has ended "
             "here. %(way)s",
}
SAME = 3                                # the same trouble this often ends the fetch
# added to the sentence of a trouble that is the same as at the last check
SAME_TRIED = (" This is the same trouble as at the last check: what was tried "
              "in between (\"tried\" lists it) did not help, so do not do "
              "that again; take another step the hint names. One more check "
              "with this same trouble ends the fetch here.")
SAME_IDLE = (" This is the same trouble as at the last check, and nothing was "
             "tried in between. One more check like this ends the fetch here.")


CARRIED = ("This fetch goes on from one that was stopped less than two hours "
           "ago: %d of its tries were made before the stop, and wanting it "
           "again was one more. Only the checks are counted from one again.")


def block(fetch, verdict, why, now, waited, budget, says=None, again="",
          key=None, fails=True, own=False):
    """The "check" block of an answer. The sentence is the room's own for
    "verdict:state" or the verdict, else the tally's; `key` names one
    directly ("fell"). `fails` is false for a room whose failed downloads
    are not counted beside its tries: "spent" then names the tries alone,
    not a count that stays at nothing whatever fails. `own` is the way the
    fetch keeps to (core/tallyway.py; keeps_way)."""
    words = {"again": again or fetch.again or "the same wait", "room": fetch.room,
             "next": span(window(fetch.step)), "why": why or "it did not get there",
             "way": ways.after(fetch.kind, fetch.room)}
    says = says or {}
    names = [key] if key else ["%s:%s" % (verdict, fetch.state), verdict]
    text = next((book[name] for book in (says, SAYS) for name in names
                 if book.get(name)), "")
    out = {"n": fetch.checks, "verdict": verdict, "waited": span(waited),
           "following": span(now - fetch.begun)}
    if why:
        out["why"] = why
    if fetch.tries or (fails and fetch.fails):
        # two counts, each against the budget, never added: the fetch ends
        # when either is full
        counts = (("tries", fetch.tries), ("failed downloads", len(fetch.fails)))
        out["spent"] = "; ".join("%s %s" % (name, (
            "%d of %d" if count <= budget else "%d, over the budget of %d")
            % (count, budget)) for name, count in counts[:2 if fails else 1])
    if fetch.carried and "spent" in out:
        out["carried"] = CARRIED % fetch.carried
    if fetch.log and verdict in ("trouble", "stalled", "exhausted"):
        out["tried"] = fetch.tried(now)
    # A pause by hand is told as stalled, kept as "hold" and never counted
    # (core/tallyfetch.py: judge): its check carries no count, so it never
    # says "2 of 3" or "one more check like this ends the fetch here"
    # behind a sentence that says such a check costs the fetch nothing.
    counted = verdict in ("trouble", "stalled") and not key and fetch.verdict != "hold"
    if counted and fetch.same:
        # how often in a row this same trouble was found, so that a reader
        # need not guess whether a fine check in between began the count
        # anew (it does not)
        out["same"] = "%d of %d" % (fetch.same, SAME)
    if text:
        out["what_now"] = text % words
        if counted and fetch.same == 2:
            more = SAME_TRIED if fetch.idle <= 1 else SAME_IDLE
            out["what_now"] += more if verdict == "trouble" else more.replace(
                "same trouble", "same standstill")
        out["what_now"] = keeps_way(fetch.room, own, out["what_now"])
    return out


# A title wanted with "search": false: the user named the way (torrents
# only, or Usenet only), and the room's own search, which takes a Usenet
# release first, was ruled out. A check or a hint that names a retry would
# send its reader into exactly that search, so it also says how the named way
# goes on.
OWN_WAY = (" This was wanted without the room's own search (\"search\": "
           "false), and `%(room)s.retry` would start that search and take "
           "what the room picks. To keep to the way that was named: `butler "
           "%(room)s.stop` with \"block\": true ends a download that is on "
           "its way and keeps the room from taking that release again, then "
           "`butler %(room)s.releases` with \"via\" lists that way's rows "
           "and `%(room)s.grab` takes another one.")


def keeps_way(room, own, text):
    """`text` (a check's sentence, a status's hint) with OWN_WAY added when
    it names a retry of a store (`room`) for something that was wanted
    without the room's own search (`own`: core/tally.py, way), and does
    not say so itself."""
    if not own or room not in STORES or ".retry" not in text or "own search" in text:
        return text
    return text + OWN_WAY % {"room": room}


GIVEN_UP = ("Stop here: %s. A wait would only say \"exhausted\" again%s. The "
            "%s room's status or list errand shows whether anything has "
            "changed since. %s")
REFUSED_FOR = ", and a further try in this room is refused for the next %s"
# The three stores are set to fetch again by themselves when a download
# fails (their wire.sh), and they do so after the butler has stopped too:
# whatever ends a fetch of theirs says so (a check, a status, a row of
# `butler pending`), or "nothing more is tried" would be read as "the
# house is quiet now".
STORES = ("movies", "series", "music")
ON_ITS_OWN = ("The %(room)s room itself goes on while this is wanted: when a "
              "download of it fails it takes the next release it finds, and "
              "a new one when it is posted. So further downloads of it can "
              "come, and fail, without anybody asking; `butler "
              "%(room)s.status` shows them. That needs no step. `butler "
              "%(room)s.stop` with \"unwant\": true ends it, when the user "
              "wants nothing more tried.")
# What the indexers room grabbed lies with a download client, which goes
# on with it after the butler has stopped following (rooms/indexersgrab.py):
# the row of such a fetch says where to look, as ON_ITS_OWN does for a store
WITH_A_CLIENT = {"indexers": (
    "If a download client still holds what was grabbed, it goes on with it "
    "by itself: `butler usenet.queue` shows a Usenet job, `butler "
    "torrents.list` a torrent, and that list takes a torrent out of the "
    "client once it lies in the library's inbox.")}
# a download somebody paused by hand (a room's status says "paused_by":
# "hand")
PAUSED_WHY = "it was paused by hand, and nothing starts it by itself"
PAUSED_BY_HAND = ("Waiting changes nothing here: the download was paused by "
                  "hand. \"hint\" names the errand that starts it and the "
                  "download's handle. Run that when the user wants it to go "
                  "on, or when you paused it yourself, then `%(again)s`; "
                  "else tell the user that it stays paused. A check like "
                  "this one costs the fetch nothing: a pause somebody made "
                  "is no trouble, however often it is asked about.")
# the row of a count that has ended (core/tallyrepeat.py; a player room's
# misses are the only one that is listed)
NOT_SHOWN = ("Stop here: the %s room did not show it within its waits, and a "
             "further wait would only say so again. The same errand without "
             "\"wait\" looks once, and this row leaves the list when the "
             "title shows by then. The status errand of the room that "
             "fetched it says whether its file is in the library: tell the "
             "user what both say.")


# The tally's own names for a download the indexers room brought: a word
# and a fingerprint the butler made of the download's id. It is no part of
# a torrent's hash, but twelve hex digits behind "torrent:" look like the
# start of one, and no reader can tell. `butler pending` shows the word
# alone: such a download's name is the handle in its "next".
_MARKED = re.compile(r"(torrent|job|grab):[0-9a-f]+")
SHOWN_AS = {"torrent": "a torrent", "job": "a Usenet job", "grab": "a Usenet job"}


def shown(row):
    """A row of row_of() as `butler pending` shows it: a download that the
    tally knows by a fingerprint is named by what it is."""
    found = _MARKED.fullmatch(row.get("what") or "")
    return dict(row, what=SHOWN_AS[found.group(1)]) if found else row


def row_of(fetch, now, left=0.0):
    """One fetch as `butler pending` lists it. A fetch that was given up
    names no command that looks again (a wait would only repeat the
    verdict): its row says why it ended, for how
    long a further try is refused (`left` seconds) and the next way. The
    same holds for a title a player room did not show within its waits."""
    row = {key: value for key, value in {
        "room": fetch.room, "what": fetch.key,
        "state": fetch.state or "not looked at yet",
        "verdict": fetch.verdict or None, "checks": fetch.checks,
        "following": span(now - fetch.begun),
        "looked": "%s ago" % span(now - fetch.looked),
        "tries": fetch.tries or None,
        "failed": len(fetch.fails) or None,
        "next": fetch.again or None}.items() if value is not None}
    if fetch.verdict == "exhausted" and fetch.over:
        row.pop("next", None)
        row["what_now"] = GIVEN_UP % (
            fetch.over_why or "it did not get there",
            REFUSED_FOR % span(left) if left > 0 else "", fetch.room,
            ways.after(fetch.kind, fetch.room))
        if fetch.room in STORES:
            row["what_now"] += " " + ON_ITS_OWN % {"room": fetch.room}
        elif fetch.room in WITH_A_CLIENT:
            row["what_now"] += " " + WITH_A_CLIENT[fetch.room]
    elif fetch.verdict == "exhausted" and fetch.word:
        row.pop("next", None)           # a count that ended: no wait is named either
        row["what_now"] = NOT_SHOWN % fetch.room.capitalize()
    return row


def _texts(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _numbers(values):
    return all(number(item) for item in values)


def fits(have, name, value):
    """True when a value read from the tally's file may go into a Fetch."""
    if name == "old":
        return value is None or _texts(value)
    if name in ("fails", "releases"):
        return _texts(value)
    if name == "log":
        return isinstance(value, list) and all(
            isinstance(item, list) and len(item) == 2
            and number(item[0]) and isinstance(item[1], str)
            for item in value)
    if name == "parts":
        return isinstance(value, dict) and _numbers(value.values()) and all(
            isinstance(key, str) for key in value)
    if name == "fell":
        return isinstance(value, list) and len(value) in (0, 2) and _numbers(value)
    if isinstance(have, float):
        return number(value)
    return type(value) is type(have) and (type(value) is not int or number(value))
