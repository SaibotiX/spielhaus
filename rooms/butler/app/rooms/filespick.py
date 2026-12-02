# rooms/butler/app/rooms/filespick.py — files.move with "only" and "rest":
# the files of one kind taken out of a folder, and what is left of a
# download's folder dropped, in one errand. rooms/filescare.py lists
# files.move and hands a call with one of the two arguments on to here;
# nothing registers this module.
#
# A download can hold every track in two formats, beside pictures and
# lists: a move of the folder puts every track into the music library
# twice, and moving the files of one kind one by one takes two calls each.
# One song of an album is a move of the one track and a delete of the
# rest: two errands, each with its second look. Both are one errand here.
#
# "only": of the folder "from", the files of one kind (by the ending of
# their names) that lie directly in it go into the folder "to", which may
# be there already; everything else stays where it is. "rest": "delete":
# what is left of the folder the moved things lay in is deleted after the
# move. That folder is a download's in the library's inbox and nothing
# else: beside a file in another library folder lie a title's other files,
# beside one in the inbox itself other downloads, and no errand takes
# those by the way.
#
# What holds as for every move and delete of rooms/filescare.py: one
# second look for the whole errand, whose "would" names what moves and
# what goes; a handle that fits only while every name and count is the
# same; no file overwritten (a name that is taken at the target stops the
# errand before anything moves); every path through fence() again right
# before its request; no more files deleted than were counted; and the
# rest goes only after everything has arrived at its new place.
#
# What the answer says of a move is what a look at both folders found after
# it, never what the room's answers added up to: a request the room answered
# too late may have been done all the same, and one it said yes to may have
# moved nothing. A delete the room did not answer is looked at too before
# anything is said of it. With "only" and "rest" together the errand is
# refused while files of the asked kind lie in folders below "from": "only"
# does not take those, and the rest would take them away. And "only" alone
# counts nothing below "from": it touches nothing there.

import re

from core import shape, sure, tally
from core.opkit import Refused

from rooms import files, keepers
from rooms import filescare as care
from rooms import fileswords as words

ONLY_MOST = 500                         # files one such move takes: each is a request of its own
KIND = re.compile(r"\.?[A-Za-z0-9]{1,10}")
DROPS = "inbox"                         # the one library folder in which "rest" deletes


def _kind(ctx):
    """“only” as the ending it names, in small letters with its dot
    (".mp3"); None when it is left out."""
    raw = ctx.args.raw("only")
    if raw is None:
        return None
    if not isinstance(raw, str) or not KIND.fullmatch(raw):
        raise Refused("bad_args", words.BAD_KIND)
    return "." + raw.lstrip(".").lower()


def _into(app, target, names):
    """The folders a move of the files `names` into the folder `target`
    would make, top first; [] when it is there. Refused when a part of the
    way is a file, or when one of the names is taken in it already."""
    for depth in range(1, len(target)):
        found = files.look(app, target[:depth])
        if found is None and depth == 1:
            raise Refused("unknown", "The library folder “%s” does not "
                          "answer; `butler files.list` shows the top."
                          % target[0], 404)
        folders, held = found or ([], {})
        if target[depth] in held:
            raise Refused("exists", words.A_FILE_THERE % (depth + 1), 409)
        if target[depth] not in folders:
            return ["/".join(target[:size])
                    for size in range(depth + 1, len(target) + 1)]
    folders, held = files.look(app, target) or ([], {})
    taken = [name for name in names if name in held or name in folders]
    if taken:
        raise Refused("exists", words.TAKEN % (len(taken), len(names)), 409)
    return []


def _chosen(app, source, kind):
    """[(name, bytes)] of the files directly in the folder `source` whose
    names end in `kind`, by name."""
    held = (files.look(app, source) or ([], {}))[1]
    found = sorted((name, size) for name, size in held.items()
                   if name.lower().endswith(kind))
    if not found:
        raise Refused("unknown", words.NONE_SUCH % kind, 404)
    if len(found) > ONLY_MOST:
        raise Refused("too_big", words.TOO_MANY % (len(found), ONLY_MOST), 409)
    odd = [name for name, _size in found if not _plain(name)]
    if odd:                             # refused whole, before anything moves
        raise Refused("fence", words.ODD_NAMES % (len(odd), len(found)), 403)
    return found


def _count(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def _plain(name):
    """True for a file's name the fence lets through as a part of a path,
    and that a new path may bear: no blank at its start or end, as "to" of
    every move (rooms/filescare.py: _inside)."""
    try:
        care.fence([DROPS, name])
    except Refused:
        return False
    return name == name.strip()


def _top(app, source):
    """What lies directly in `source`, in the shape of care._thing; None
    when it is no folder. For "only" without "rest", which touches nothing
    below: a folder of a hundred albums must not make a move of one
    picture beside them "too much for one errand"."""
    found = care._find(app, source)
    if found is None or found[0] != "folder":
        return None
    folders, held = files.look(app, source) or ([], {})
    return {"kind": "folder", "files": len(held), "folders": len(folders),
            "bytes": sum(held.values())}


def _below(app, source, kind, most):
    """How many files whose names end in `kind` lie in the folders below
    `source`, of which `most` were counted: "only" does not take those."""
    count, todo = 0, [source]
    for number in range(most + 1):      # the folder itself, then the ones below it
        if not todo:
            break
        here = todo.pop()
        folders, held = files.look(app, here) or ([], {})
        if number:
            count += len([name for name in held if name.lower().endswith(kind)])
        todo += [here + [name] for name in folders]
    return count


def _send_each(app, source, target, names):
    """Move the files `names` of the folder `source` into the folder
    `target`, one request each; ("" or how the room stopped it, whether
    that one request may have been done all the same). The first one the
    room refuses or does not answer ends it: nothing is sent past that.
    How many arrived is not told from here: a look at the folders is."""
    for name in names:
        try:
            answer = care._send_move(app, source + [name], target + [name])
        except Refused as refused:
            if refused.error == "fence":
                raise
            return "did not answer one of the moves", refused.error in sure.UNSURE
        if answer.status not in (200, 201, 204):
            return "refused one of the moves (HTTP %d)" % answer.status, False
    return "", False


def _drop(app, rest, left):
    """Delete what is left of the folder `rest`, at most the files that
    were counted for it; the words the answer adds, and what it adds to
    the answer itself. Whether the folder is gone is a look's word, also
    after a request the room refused or did not answer in time."""
    answer = refused = None
    try:
        answer = care._send_delete(app, rest, left["files"])
        care._settle(answer, "delete")
    except Refused as error:
        if error.error == "fence":
            raise
        refused = error
    out = {"rest_deleted": care._find(app, rest) is None}
    said = care.DELETED.search(answer.text()[:200]) if answer is not None \
        and refused is None else None
    if said:
        out["files_deleted"] = int(said.group(1))
    if out["rest_deleted"]:
        return words.REST_GONE, out
    if refused is None:
        return words.REST_STAYS % left["files"], out
    return (words.REST_UNSURE if refused.error in sure.UNSURE
            else words.REST_REFUSED), out


def move(ctx):
    """files.move with "only", with "rest": "delete", or with both."""
    app = ctx.app
    kind = _kind(ctx)
    drop = ctx.args.choice("rest", care.REST, care.REST[0]) == "delete"
    source = care._inside(ctx, "from")
    target = care._inside(ctx, "to", new=True)
    if source == target:
        raise Refused("bad_args", "“from” and “to” of files.move are the "
                      "same path.")
    # "only" alone touches nothing below “from”, so nothing below is counted
    thing = _top(app, source) if kind and not drop else None
    if thing is None:
        thing = care._thing(app, source, "from")
    rest = source if kind else source[:-1]
    if kind and thing["kind"] != "folder":
        raise Refused("bad_args", words.NEEDS_FOLDER)
    if target[:len(source)] == source:
        raise Refused("bad_args", words.INSIDE_FROM if kind else
                      "“to” of files.move lies inside “from”: a folder "
                      "cannot be moved into itself.")
    if drop and (rest[0] != DROPS or len(rest) < 2):
        raise Refused("fence", words.REST_WHERE, 403)
    if drop and target[:len(rest)] == rest:
        raise Refused("bad_args", words.INSIDE_REST)
    picked = _chosen(app, source, kind) if kind else None
    names = [name for name, _size in picked] if kind else None
    more = _below(app, source, kind, thing["folders"]) if kind and drop else 0
    if more:                            # "only" leaves them, and the rest would take them
        raise Refused("more_below", words.BELOW % (_count(more, "more file"), kind), 409)
    for name in names or ():            # every path it would send, also for its depth
        care.fence(source + [name])
        care.fence(target + [name])
    makes = _into(app, target, names) if kind else care._way(app, target)
    going = {"files": len(picked), "folders": 0,
             "bytes": sum(size for _name, size in picked)} if kind else thing
    instead, store = keepers.word(app, source, "moved or renamed")
    unread = target[0] in care.READ_IN and target[1:2] != [care.READ_IN[target[0]]]
    late = words.NOT_READ_THEN if unread else ""
    if kind:
        stays = None if drop else words.STAYS % (
            _count(thing["files"] - going["files"], "file"),
            _count(thing["folders"], "folder"))
        would = [sure.what(
            "files", "/".join(source), only="*" + kind, files=going["files"],
            size=shape.size(going["bytes"]), bytes=going["bytes"],
            to="/".join(target), makes=makes or None, stays=stays,
            instead=instead, store=store,
            then=(words.THEN_ONLY_REST if drop else words.THEN_ONLY) + late)]
    else:
        would = [care._row(thing, source, to="/".join(target), makes=makes or None,
                           instead=instead, store=store,
                           then="it is moved; nothing is overwritten" + late)]
    left = None
    if drop:
        whole = thing if kind else care._thing(app, rest, "from")
        left = {"kind": "folder", "files": whole["files"] - going["files"],
                "bytes": whole["bytes"] - going["bytes"],
                "folders": whole["folders"] - (0 if kind or thing["kind"] == "file"
                                               else thing["folders"] + 1)}
        would.append(care._row(left, rest, then=words.THEN_REST if left["files"]
                               else words.THEN_REST_EMPTY))

    def do():
        out = {"to": "/".join(target)}
        if kind:
            stopped, unsure = _send_each(app, source, target, names)
            there = (files.look(app, target) or ([], {}))[1]
            still = (files.look(app, source) or ([], {}))[1]
            out["files_moved"] = len([name for name in names if name in there
                                      and name not in still])
            out["moved"] = out["files_moved"] == len(names)
            if stopped and not out["moved"]:    # the count is the look's, not the answers'
                out["note"] = (words.PARTLY_UNSURE if unsure else words.PARTLY) % (
                    out["files_moved"], len(names), stopped)
        else:
            care._settle(care._send_move(app, source, target), "move")
            out["moved"] = (care._find(app, target) is not None
                            and care._find(app, source) is None)
        if not out["moved"]:
            out["note"] = out.get("note", words.NOT_ARRIVED) + (
                words.REST_KEPT if drop else "")
            return out
        out["note"] = care._shown(source, target, unread)
        if drop:
            said, more = _drop(app, rest, left)
            out.update(more)
            out["note"] = (out["note"] + said).strip()
        if source[0] == "tube":
            from rooms import tubelook  # the Tube room's modules are built on the Files room
            out["note"] = (out["note"] + tubelook.moved(app, source, names)).strip()
        if not out["note"]:
            del out["note"]
        return out

    key = "files:move:" + tally.fingerprint([source, target, kind, picked, thing,
                                             makes, drop, left])
    # a move out of the tube room's folder alone stays outside the hourly
    # limit (rooms/filescare.py: _move); one that deletes never does
    return sure.confirm(ctx, key, would, do, counts=drop or source[0] != "tube")
