# rooms/butler/app/rooms/players.py — what the three player rooms (watch,
# listen, read) share: waiting for a new file to show, without ever
# waiting for something that cannot come.
#
# A store says `have` as soon as the file is in the library, but a player
# room shows it only after its next look at the folders. So an errand with
# "wait": true asks the room once to look now (the scan its own page
# offers) and then looks every few seconds, on the app's clock, until the
# title shows or two minutes are over. Claude never needs a shell loop or a
# sleep for that.
#
# Two things keep such a wait from going on for ever (follow() below).
# The cause is asked first: the store that fetches the title must say the
# file is in the library (the room module asks it and hands its word over
# as a witness()). When the store says no, the answer comes at once,
# without a scan and without a wait, and names the store's own wait. And
# the misses are counted per title in the butler's tally (core/tally.py):
# the first miss says "once more, this was 1 of 2", the second ends the
# waiting (the verdict "exhausted") with what to look at, and from then on
# a wait for that title looks once and says the same at once. The count
# starts over when the title shows, when the store has no file or another
# file than the one the misses were about, and when the last miss is six
# hours old. The answer "the store has no file" is counted too: from the
# third in a row it says that asking here once more changes nothing.
#
# A title can be in a room and play there without showing as it was asked
# for: the Watch room holds the store's file but has not matched it to the
# film or series (it lists it under a name of its own, without the number).
# No wait brings a match, so after one wait such a title is "done", says
# how it is listed, and no miss is counted (follow: settled).
#
# No errands live here (no OPS; the registry does not know this module).
# It starts nothing but that one scan and changes nothing; the only other
# room it goes to itself is the Files room, through its own errand
# files.list, to see whether a file is on the disk.

import json
import posixpath

from core import again as net
from core import shape, tally
from core.opkit import Args, Refused

EVERY = 5.0
AT_MOST = 120.0
MISSES = 2                              # the second miss ends the waiting
SETTLE = 40.0                           # for a title that plays to show as asked
WORD = "not_shown"                      # what a miss is called in the tally
OLD = 6 * 3600.0                        # a count whose last miss is older starts over
LIBRARY = "/library/"
FOLDERS = ("movies", "tv", "music", "books", "manga")
QUOTE = "\\" + "u0027"                  # a single quote, as JSON may write it
SHOWS_NOT = "does not show it"
THERE = ("The %s room shows it already and it plays: nothing is to be waited "
         "for. Only how it is listed is not as asked, and no wait brings that.")
SAID = ("This errand has said so %d times in %s. Asking here once more will "
        "not change it: run what check.what_now names, or tell the user "
        "where it stands.")


def command(op, args):
    """`butler <op> '<args>'` as Claude can paste it. The JSON is built, not
    pasted together, so a title with quotes stays one valid argument; a
    single quote is written as JSON's own escape, which the shell's single
    quotes leave alone."""
    return "butler %s '%s'" % (op, json.dumps(args).replace("'", QUOTE))


def words_key(text):
    """The words of a search as a key of the tally: a fingerprint, never
    the words themselves."""
    return "find:" + tally.fingerprint(" ".join(text.lower().split()))


def stamp(*parts):
    """A short mark of the file a store has (ids, counts, a name): the
    misses of a title are counted against it."""
    return tally.fingerprint(list(parts))[:12]


def wait_for(app, look, scan, first=None, started=None, plays=None):
    """look() -> (shown, answer) once; when not shown, scan() once and then
    look() every EVERY seconds until shown or AT_MOST seconds are over.
    The last (shown, answer), with "waited_seconds" in the answer. `first`
    is a look already taken at `started`. While plays(answer) says that
    the title is in the room and plays, and only how it is listed is not
    as asked, SETTLE seconds are all it is given: its files are there, and
    no further wait brings a match the room has not made by then."""
    started = app.clock() if started is None else started
    shown, answer = look() if first is None else first
    if not shown:
        scan()
        while True:
            most = SETTLE if plays and plays(answer) else AT_MOST
            left = most - (app.clock() - started)
            if left <= 0:
                break
            app.sleep(min(EVERY, left))
            shown, answer = look()
            if shown:
                break
    answer["waited_seconds"] = int(app.clock() - started)
    return shown, answer


# -- the store's word ---------------------------------------------------------------

def witness(room, what, known=True, has=None, why="", wait="", status="",
            then="", mark="", folder=None, file=None, short=""):
    """What a store says about a title, as follow() uses it. `has`: True
    the file is in the library, False it is not, None the store could not
    be asked. `known`: False when the store has no such title at all.
    `why`: the store's word as a clause ("the film has no file yet").
    `wait` and `status`: the store's own commands for this title. `then`:
    what to do when the file is not there (the store's wait when left out).
    `mark`: see stamp(). `folder` and `file`: where the store keeps it, as
    the store writes the path (never passed on as it is). `short`: the
    few words a wait's check gives as its "why" when the store's "no" is
    not "it does not have the file"."""
    if not then and wait:
        then = ("Run `%s`: it follows the fetch and says in \"check\" when "
                "the file is in the library or what is wrong; ask here when "
                "it says done." % wait)
    if not known:
        has = False                     # a title the store does not know has no file
    return {"room": room, "what": what, "known": known, "has": has, "why": why,
            "wait": wait, "status": status, "then": then, "mark": mark,
            "folder": folder, "file": file, "short": short}


def asked(room, what, read):
    """read() -> a witness; when the store's room refuses or does not
    answer, the witness that says it could not be asked."""
    try:
        return read()
    except Refused:
        return witness(room, what)


def place(path):
    """A room's own path of something in the library as the Files room
    names it ("/library/movies/A Film/a.mkv" -> "movies/A Film/a.mkv");
    None for anything that is not inside a library folder."""
    if not isinstance(path, str) or not path.startswith(LIBRARY):
        return None
    parts = path[len(LIBRARY):].strip("/").split("/")
    if len(parts) < 2 or parts[0] not in FOLDERS or any(
            part in ("", ".", "..") for part in parts):
        return None
    return "/".join(parts)


class _Errand:
    """What another room's errand needs to run from inside this module."""

    def __init__(self, app, op, args):
        self.app, self.op, self.args = app, op, Args(op, args)


def listing(app, path):
    """The answer of the errand files.list for one folder of the library."""
    op = app.ops.get("files.list")
    if op is None:
        raise Refused("unknown_op", "The butler has no errand files.list.", 404)
    return op.run(_Errand(app, op, {"path": path}))


def on_disk(app, where, folder=False):
    """Whether the Files room has `where` (a place(): a file, or with
    `folder` a folder): True, False, or None when that cannot be known
    (the room does not answer, the listing is cut, or a file of the same
    kind is there under another name)."""
    if not where:
        return None
    parent, _, name = where.rpartition("/")
    try:
        found = listing(app, where if folder else parent)
    except Refused as refused:
        return False if refused.error == "unknown" else None
    if folder:
        return True
    rows = list(found.get("files") or ()) + list(found.get("folders") or ())
    names = [row.get("name") for row in rows
             if isinstance(row, dict) and isinstance(row.get("name"), str)]
    name = shape.clean(name, 200)
    if name in names:
        return True
    ending = posixpath.splitext(name)[1].lower()
    if found.get("more_files") or found.get("more_folders") or (
            ending and any(other.lower().endswith(ending) for other in names)):
        return None
    return False


# -- the count of misses ------------------------------------------------------------

def forget(ctx, key):
    """The title showed, or its file is on its way again: its misses no
    longer count."""
    ctx.app.tally.close(ctx.op.room, key)


def misses(ctx, key, store=None):
    """How many misses count for this title right now. A count that is
    about another file of the store's, or whose last miss is six hours
    old, is forgotten first."""
    app, room = ctx.app, ctx.op.room
    mark = store["mark"] if store else ""
    fetch = app.tally.fetch(room, key)
    if fetch.asked and (app.clock() - fetch.looked > OLD
                        or (mark and fetch.mark and mark != fetch.mark)):
        app.tally.close(room, key)
        fetch = app.tally.fetch(room, key)
    if mark:
        fetch.mark = mark
    return fetch.asked if fetch.word == WORD else 0


# -- the sentences ------------------------------------------------------------------

def _word(store, unasked=""):
    """One sentence on what the store said about a title that does not
    show; `unasked` when there was no store to ask."""
    if store is None:
        return unasked
    if store["has"]:
        return "The %s room says the file is in the library." % store["room"]
    if store["has"] is False:           # and the player holds what lies in its folder
        return ("The %s room does not have that itself (it says %s): what "
                "lies in the folder it keeps for this title was not, or not "
                "all, brought in by that room, which may take it up at its "
                "next look there." % (store["room"], store["why"] or "so"))
    return ("The %s room could not be asked whether the file is there (it "
            "did not answer the butler)." % store["room"])


def absent(player, store):
    """Why waiting cannot succeed when the store has no file, and what to
    do instead."""
    if not store["known"]:
        text = ("The %s room does not know this %s, so nothing is fetching "
                "it: the %s room cannot show it and waiting here cannot "
                "succeed." % (store["room"], store["what"], player))
    else:
        text = ("The %s room says %s. So the %s room cannot show it and "
                "waiting here cannot succeed."
                % (store["room"], store["why"] or "the file is not in the "
                   "library yet", player))
    return (text + " " + store["then"]).strip()


def not_yet(player, again, store=None, lack=SHOWS_NOT, unasked=""):
    """The note when a title does not show and nobody waited."""
    return " ".join(part for part in (
        _word(store, unasked),
        "The %s room %s (yet): a new file shows only after the room's next "
        "look at its folders." % (player, lack),
        "`%s` asks it to look now and waits up to two minutes; the butler "
        "counts the misses and ends the waiting at the second." % again)
        if part)


def miss(ctx, key, again, player, store, lack, counted, top="", unasked="",
         also="", aside=""):
    """The "check" block of a wait that did not show the title: counted in
    the tally, "fine" for the first miss and "exhausted" from the second.
    `also` is one more place the second miss says to look at, `aside` a
    sentence both misses say (where else the title may stand)."""
    said = [_word(store, unasked)]
    if store is not None and store["has"] and store["file"]:
        there = on_disk(ctx.app, place(store["file"]))
        if there is True:
            said.append("The Files room has the file too.")
        elif there is False:
            said.append("But the Files room has no such file: the %s room's "
                        "list is out of date." % store["room"])
    said = " ".join(part for part in said + [aside] if part)
    fine = ("Miss %d of %d: the %s room looked at its folders and after two "
            "minutes it still %s. %s Run `%s` once more: the butler counts, "
            "and miss %d ends the waiting with what to look at."
            % (counted + 1, MISSES, player, lack, said, again, MISSES))
    folder = place(store["folder"]) if store is not None else None
    places = ["`%s` (is the file on the disk?)" % command(
        "files.list", {"path": folder or top})]
    if store is not None and store["status"]:
        places.append("`%s` (what the %s room knows)" % (store["status"],
                                                         store["room"]))
    if also:
        places.append(also)
    look_at = " and ".join(part for part in (", ".join(places[:-1]),
                                             places[-1]) if part)
    over = ("Stop waiting for it here: after %d waits of two minutes, each "
            "with a look at its folders, the %s room still %s. %s Running "
            "this again will not change it. Look at %s, then tell the user "
            "exactly what each room says."
            % (MISSES, player, lack, said, look_at))
    says = {"fine": " ".join(fine.split()).replace("%", "%%"),
            "exhausted": " ".join(over.split()).replace("%", "%%")}
    # a count by a database number is listed in `butler pending`; one whose
    # command holds the title's words is not, and is not written down
    return tally.repeat(ctx, key, WORD, again, patience=OLD, most=MISSES,
                        says=says, listed=key.startswith(("tmdb:", "tvdb:")))


def _checked(answer, app, started, block):
    answer["waited_seconds"] = int(app.clock() - started)
    answer["check"] = dict(block, waited=tally.span(app.clock() - started))
    return answer


# -- one look, or the bounded wait --------------------------------------------------

def follow(ctx, key, again, player, look, scan, wait, ask=None, relook=False,
           lacks=None, top="", unasked="", also="", settled=None, aside="",
           there=None):
    """A player errand's answer. look() -> (shown, answer) is taken once;
    when the title does not show, ask() -> the store's witness is asked
    (and with `relook` the look taken again, for a room whose look can use
    what the store said). Without `wait` a note says where it stands. With
    `wait`: at once when the store has no file; else scan() and a look
    every EVERY seconds for AT_MOST seconds, and a miss counted under `key`
    when it still does not show. `player` is "Watch", "Listen" or "Read",
    `again` the command that waits once more, lacks(answer) what the room
    shows instead ("does not show it"), `top` the library folder of such
    titles, `unasked` the sentence for an errand that had no store to ask,
    `also` one more place to look at that the second miss names, `aside`
    a sentence every miss says (the first one too).
    settled(answer) gives the sentence for a title that is in the room and
    plays although it does not show as asked ("" otherwise): once the wait
    is over such a title is "done" with that sentence as what_now, and no
    miss is counted, because no further wait could bring what is missing.
    there(answer) may give the one look's sentence for such a title in place
    of THERE ("" for THERE)."""
    app = ctx.app
    started = app.clock()
    shown, answer = look()
    store = None
    if not shown and ask is not None:
        store = ask()
        if relook and (store["has"] or store["folder"]):
            shown, answer = look()
    if shown:
        forget(ctx, key)
        return _checked(answer, app, started, {"verdict": "done"}) if wait \
            else answer
    # a store without the file ends the matter, unless the player holds
    # what was asked for in the store's folder all the same: a file somebody
    # put there by hand plays, whatever the store says (else the answer would
    # be "the Watch room cannot show it" for a title the room lists)
    held = answer.get("matched") is False and answer.get("there") is True
    if store is not None and store["has"] is False and not held:
        forget(ctx, key)
        text = absent(player, store)
        if not wait:
            answer["note"] = text
            return answer
        # the door's net leaves an answer with a check alone: count here
        times, seconds = app.net.count(ctx.session, ctx.op.name, key,
                                       ["absent", store["room"]])
        if times >= net.AT:
            answer["again"] = SAID % (times, tally.span(seconds))
        return _checked(answer, app, started, {
            "verdict": "trouble", "what_now": text,
            "why": store.get("short") or "the %s room does not have the file"
            % store["room"]})
    lack = lacks(answer) if lacks else SHOWS_NOT
    if not wait:
        # a title that is there and plays is not waited for: the note does
        # not offer a wait, since none brings the match
        answer["note"] = " ".join(part for part in (
            _word(store, unasked),
            (there(answer) if there else "") or THERE % player) if part) \
            if settled and settled(answer) \
            else not_yet(player, again, store, lack, unasked)
        return answer
    counted = misses(ctx, key, store)
    if counted < MISSES:
        try:
            shown, answer = wait_for(app, look, scan, (shown, answer), started,
                                     settled)
        except Refused:
            if not counted:
                forget(ctx, key)        # nothing was counted: leave no trace
            raise
        if shown:
            forget(ctx, key)
            return _checked(answer, app, started, {"verdict": "done"})
        lack = lacks(answer) if lacks else SHOWS_NOT
    here = settled(answer) if settled else ""
    if here:                            # it is there; only how it is listed is not as asked
        forget(ctx, key)
        return _checked(answer, app, started, {"verdict": "done",
                                               "what_now": here})
    answer["waited_seconds"] = int(app.clock() - started)
    answer["check"] = miss(ctx, key, again, player, store, lack, counted, top,
                           unasked, also, aside)
    return answer
