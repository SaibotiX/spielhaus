# rooms/butler/app/rooms/mangaparts.py — the parts of the manga room
# (rooms/manga.py, rooms/mangacare.py) that say where a fetch stands: a
# manga's name in the tally, the exact command of an errand, status(),
# which judges the chapters asked for from what the room's queue and its
# database said, the sentences of a check, and follow() and end(), which
# keep the fetch in the tally and take it out; rest(), which tells a slip in
# a wait's chapters from chapters the room dropped under a fetch; and the
# room's own words of an error, without what it puts around them
# (own_words). Only helpers: no errand lives here, nothing registers this
# module, and nothing here speaks to the room.
#
# The room tries a chapter three times and then leaves it in its queue as
# an error for good. So a chapter in that state is "failed", never
# "downloading"; a fetch whose chapters have all ended one way or the
# other is judged at once; and putting failed chapters in line once more
# is counted against the fetch's budget (core/tally.py), so that fetching
# and waiting always end.

import json
import re

from core import shape
from core.opkit import Refused

ROOM = "manga"
KIND = "manga"                          # what this room fetches (core/ways.py)
SHOWN = 50
TROUBLED = ("trouble", "stalled", "exhausted")  # verdicts after which a fetch counts

# More chapters of a manga the Read room shows already: the manga matches
# at once, before the room sees the new files.
HAVE = ("`butler read.find` with words of the title as \"q\" and \"wait\": "
        "true asks the Read room to look for new files and waits until it "
        "shows the manga. When the room showed this manga before, that is "
        "done at once and proves nothing of the new chapters: `butler "
        "read.about` with the row's id lists the files the room has of it.")
FAILED = ("%d chapters failed three times: the room has given up on them and "
          "keeps them in its queue. `%s` puts them in line once more (right "
          "when the source was only down for a moment); every such fetch is "
          "counted, and after five the check says exhausted. When they fail "
          "again, `%s` takes them out of the queue; another source may have "
          "the manga (`butler manga.sources`, `butler manga.find`).")
# the room's queue gives no reason for a failed chapter: the look that asks
# the chapter's source says what there is
WHY = (" The room's queue gives no reason for a failed chapter: `%s` asks "
       "its source for that chapter's pages once and says what the source "
       "answers (a refusal, a locked chapter, or a list of pages, which "
       "leaves the pictures themselves).")
# a wait that names a part of what is on its way
PART = ("The chapters named are downloaded. %d other chapters of this manga "
        "are still on their way in the room's queue: its fetch goes on, and this look at "
        "a part of it is no check of that fetch (it is not counted, and the "
        "fetch's own checks go on where they were). `%s` follows the rest.")
STOPPED = ("The room's downloader is stopped while chapters wait in its "
           "queue (it was stopped in the room's own page). `%s` starts it; "
           "that is counted as a try.")
NOT_QUEUED = ("%d chapters are neither downloaded nor in the room's queue "
              "(never fetched, or cancelled: then leave them). `%s` queues "
              "them.")
SOME = (" When only some chapters were wanted, name them in \"chapters\" of "
        "manga.wait and they are judged alone.")
LATER = ("%d chapters failed three times already; the check names the step "
         "for them when the others are through.")
FAILED_NOTE = ("%d chapters failed three times and stay in the queue: "
               "`butler manga.cancel` takes a manga's chapters out, `butler "
               "manga.fetch` puts them in line once more (counted).")
# chapters the room dropped under a fetch: its source took one out, or put
# one with a new "chapter" value in its place (rest)
DROPPED = ("The room no longer lists %d of the chapters this fetch was for "
           "(its source took them out, or put chapters with a new \"chapter\" "
           "value in their place): they are left out from here on, and the "
           "fetch goes on with the others. `%s` lists what the manga has now; "
           "`butler manga.fetch` fetches a chapter that came instead.")
ALL_DROPPED = ("The room no longer lists any of the chapters this fetch was "
               "for (its source took them out, or put chapters with a new "
               "\"chapter\" value in their place), so the butler has stopped "
               "following it. `%s` lists what the manga has now; `butler "
               "manga.fetch` fetches the chapters that came instead.")


# what the room puts around its own words: the field it was fetching in
# front, and a stack trace behind
_PREFIX = re.compile(r"^\s*Exception while fetching data \([^)]*\)\s*:\s*")
# a class of a trace on the same line ("... at org.example.x.Source.get(...)"):
# its packages, then a name that begins with a capital. A site's name has
# none, so one of three parts ("cdn.pictures.example") is no class and the
# words behind it stay
_TRACE = re.compile(r"\s(?:at\s+)?(?:[a-z_][\w$]*\.){2,}[A-Z][\w$]*")
_FRAME = re.compile(r"\s*(?:at\s+[\w$.<>]+\(|Caused by:|\.\.\. \d+ more)")
# the class of an error in front of its own words ("org.example.IOException: "):
# the words behind it are the source's answer and stay (the cut at a
# trace's class names would take them along)
_CLASS = re.compile(r"^(?:(?:[a-z_][\w$]*\.)+[A-Z][\w$]*:\s*)+")


def first(errors):
    """The first message of a GraphQL `errors` answer, as text."""
    row = errors[0] if isinstance(errors, list) and errors else {}
    said = shape.field(row, "message", default="")
    return said if isinstance(said, str) else ""


def own_words(said):
    """The room's own words of an error message: the lines before its
    stack trace begins, without the field it was fetching in front and
    without the class names a trace starts with on the same line."""
    kept = []
    for line in said.strip().splitlines():
        if _FRAME.match(line):
            break
        kept.append(line.strip())
    said = _CLASS.sub("", _PREFIX.sub("", " ".join(part for part in kept if part)))
    return _TRACE.split(" " + said, maxsplit=1)[0].strip()


def fetching(said):
    """True when the room's message says it failed while it fetched what
    was asked (the words behind may be its source's); False for its own no
    to the question (a document it does not know)."""
    return bool(_PREFIX.match(said))


def key(ident):
    """A manga's name in the tally (one fetch per manga)."""
    return "manga:%d" % ident


def command(verb, ident, chapters=None):
    """The exact command of an errand for one manga, with the chapters
    named when it is not about all of them."""
    args = {"id": ident}
    if chapters is not None:
        args["chapters"] = sorted(chapters)
    return "butler manga.%s '%s'" % (verb, json.dumps(args))


def strangers(wanted, known):
    """Refused when a chapter named is not one of the manga's (`known`)."""
    count = sum(1 for item in wanted if item not in known)
    if count:
        raise Refused("unknown", "%d of those chapters do not belong to "
                      "that manga; `butler manga.chapters` lists its "
                      "chapters." % count, 404)


def status(manga, downloader, rows, wanted=None):
    """Where the chapters of one manga stand: all of them, or the ones
    named in `wanted`. `manga` is the room's database row (manga.known),
    `downloader` and `rows` its queue (manga.queue), read before `manga`
    so that a chapter that finishes between the two looks counts as there
    and never as lost. States: have (every one is downloaded), downloading,
    queued, stopped (they wait and the downloader does not run), failed
    (nothing moves and the room has given up on some), not_queued (nothing
    moves and nothing failed: the rest was never fetched)."""
    ident = manga["id"]
    chapters = {row["chapter"]: row for row in manga["chapters"]}
    if wanted is None:
        follow = set(chapters)
    else:
        strangers(wanted, chapters)
        follow = set(wanted)
    if not follow:
        raise Refused("no_chapters", "The room knows no chapter of this manga "
                      "yet; `butler manga.chapters` fetches the list from its "
                      "source.", 409)
    have = {one for one in follow if chapters[one]["downloaded"]}
    left = follow - have
    mine = [row for row in rows if row.get("id") == ident
            and row.get("chapter") in left]
    failed = sorted(row["chapter"] for row in mine if row.get("state") == "failed")
    running = [row for row in mine if row.get("state") == "downloading"]
    waiting = [row for row in mine
               if row.get("state") not in ("failed", "downloading")]
    absent = sorted(left - {row["chapter"] for row in mine})
    if not left:
        state = "have"
    elif running:
        state = "downloading"
    elif waiting:
        state = "stopped" if downloader == "stopped" else "queued"
    else:
        state = "failed" if failed else "not_queued"
    view = {"id": ident, "title": manga["title"], "state": state,
            "chapters": len(follow), "have": len(have)}
    for name, count in (("downloading", len(running)), ("queued", len(waiting)),
                        ("failed", len(failed)), ("not_queued", len(absent))):
        if count:
            view[name] = count
    if state == "queued":
        view["ahead"] = sum(1 for row in rows[:rows.index(waiting[0])]
                            if row.get("state") != "failed")
    if mine:
        shown = [{name: row[name] for name in ("chapter", "name", "state",
                                               "percent", "tries") if name in row}
                 for row in mine]
        view["downloads"] = shown[:SHOWN]
        if len(shown) > SHOWN:
            view["more"] = len(shown) - SHOWN
    view["downloader"] = downloader
    some = None if wanted is None else (failed or absent)
    if state == "have":
        view["hint"] = HAVE
    elif state == "failed":
        view["hint"] = FAILED % (len(failed), command("fetch", ident, some),
                                 command("cancel", ident)) + WHY % (
            "butler manga.why '%s'" % json.dumps({"id": ident, "chapter": failed[0]}))
    elif state == "stopped":
        view["hint"] = STOPPED % command("fetch", ident, wanted)
    elif state == "not_queued":
        view["hint"] = NOT_QUEUED % (len(absent), command("fetch", ident, some)) \
            + (SOME if wanted is None else "")
    elif failed:
        view["note"] = LATER % len(failed)
    return view


def says(ident):
    """This room's sentences for a check (core/tally.py), per verdict or
    verdict:state; what is left out here the tally says in its own."""
    cancel = command("cancel", ident)
    return {
        "done": "Every chapter asked for is downloaded. Run the command in "
                "\"hint\" so the Read room shows the manga; only then tell "
                "the user it is there.",
        "slow": "It is alive, but nothing has come closer for 45 minutes. "
                "`butler manga.queue` shows what the downloader is busy "
                "with. Keep on with `%(again)s` (the check ends it by itself "
                "after twelve hours) or end it with `" + cancel + "`.",
        "trouble": "It needs a decision: take the step \"hint\" names, then "
                   "run `%(again)s`. The same trouble three times in a row, "
                   "or five counted fetches, end in exhausted.",
        "stalled:downloading": "The chapter that is downloading does not "
                               "move: its source may not answer. `" + cancel
                               + "` takes this manga's chapters out of the "
                               "queue; `butler manga.fetch` then queues them "
                               "afresh, which is counted as a try.",
        "stalled:queued": "They wait in the room's queue and nothing ahead "
                          "of them has moved. `butler manga.queue` shows "
                          "what the downloader is busy with; `" + cancel
                          + "` takes them out, and `butler manga.fetch` "
                          "queues them afresh (counted as a try).",
        "exhausted": "Stop following this here: %(why)s. Fetching the same "
                     "chapters from the same source once more will not "
                     "help. `" + cancel + "` takes what is left of them out "
                     "of the room's queue; another source of the room may "
                     "have the manga (`butler manga.sources`, `butler "
                     "manga.find`). %(way)s",
    }


def _followed(app, ident):
    """(True when the tally follows this manga's fetch, its last verdict)."""
    name = key(ident)
    row = next((row for row in app.tally.rows()
                if row["room"] == ROOM and row["what"] == name), None)
    return row is not None, (row or {}).get("verdict")


def follow(app, ident, wait, remedy):
    """Keep a manga's fetch in the tally. A new one begins with a full
    budget; one that is followed already goes on, and counts a try when
    this fetch is a remedy (failed chapters queued again, the downloader
    started again, or any fetch after a check that named trouble).
    `wait` is the command that looks at it once more."""
    known, verdict = _followed(app, ident)
    if not known or verdict == "done":
        app.tally.begin(ROOM, key(ident), wait, KIND)
    elif remedy or verdict in TROUBLED:
        app.tally.act(ROOM, key(ident), "fetch again", wait, KIND)
    else:
        app.tally.fetch(ROOM, key(ident), wait, KIND)
        app.tally.save()


def end(app, ident):
    """Nothing of a manga is in the queue any more: stop following its
    fetch, so that it leaves `butler pending` (also one whose last check
    named trouble: a wait as its next could only say the same). What such
    a fetch has spent stays in the tally all the same, out of sight
    (core/tally.py: close): fetching the same chapters afresh within two hours goes on
    from there and counts as a try, so cancelling and fetching cannot go
    round without end."""
    app.tally.close(ROOM, key(ident))


def rest(app, ident, wanted, listed):
    """(the chapters a wait goes on with, how many of those named the room
    has dropped). A chapter named that is not one of the manga's (`listed`)
    is a slip in the call: refused (strangers), and the fetch stays as it
    is. In the fetch's own next it is no slip: `butler pending` names that
    command, and its chapters were the manga's when they were fetched, so
    the room has dropped them since. Refused like a slip, that wait would
    be named by the row until the tally forgot the fetch; so it goes on
    with the chapters that are left, and the row names those from then on.
    With none left the fetch ends, and the refusal says so."""
    past = app.tally.peek(ROOM, key(ident))
    left = [one for one in wanted if one in listed]
    if (len(left) == len(wanted) or past is None or not past.followed
            or past.again != command("wait", ident, wanted)):
        strangers(wanted, listed)
        return wanted, 0
    if not left:
        end(app, ident)
        raise Refused("unknown", ALL_DROPPED % command("chapters", ident), 404)
    app.tally.fetch(ROOM, key(ident), command("wait", ident, left), KIND)
    app.tally.save()
    return left, len(wanted) - len(left)


def told(out, ident, dropped):
    """A wait's answer, which says so when the room dropped chapters (rest)."""
    if dropped:
        out["dropped"] = dropped
        out["note"] = " ".join(part for part in (
            out.get("note"), DROPPED % (dropped, command("chapters", ident))) if part)
    return out


def beside(app, ident, view, rows, wanted):
    """The answer of a wait that names chapters which are all there while
    others of the manga are still in the room's queue (`rows`), or None
    when the wait is the fetch's own. A manga has one fetch: a "done" for
    a part of it would end that fetch in the tally, and the next wait for
    the whole would begin at nothing, with its checks and its clock. So
    such a look is answered as it stands and never judged. A chapter the
    room has given up on is not on its way: it stays in the queue for
    good, so it is not counted here (counted, it would keep the fetch from
    ever being judged)."""
    if wanted is None or view.get("state") != "have":
        return None
    rest = sorted({row["chapter"] for row in rows if row.get("id") == ident
                   and type(row.get("chapter")) is int and row["chapter"] not in wanted
                   and row.get("state") != "failed"})
    past = app.tally.peek(ROOM, key(ident))
    if not rest or past is None or not past.followed or past.verdict == "done":
        return None
    return dict(view, also_queued=len(rest), waited_seconds=0, check={
        "verdict": "done", "counted": False,
        "what_now": PART % (len(rest), command("wait", ident, rest))})
