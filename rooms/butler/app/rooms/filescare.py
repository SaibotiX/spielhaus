# rooms/butler/app/rooms/filescare.py — the care errands of the files room
# (copyparty): make a folder, move or rename a file or a folder, delete a
# file or a folder with everything in it. What the user can do in the
# room's own page, inside the library folders only.
#
# The house's account in this room may write, move and delete in every
# library folder, and the house has no backup: a file moved wrongly makes
# a store lose its title, a deleted one is gone. So everything here goes
# through one fence. fence() is the rule: a path lies inside one of the
# seven library folders (LIBRARY, a fixed list), is never such a folder
# itself, climbs nowhere ("..", hidden names, backslashes and control
# characters are refused part by part) and is no address. _send() is the
# only place a request other than GET leaves from; it sends three shapes
# and nothing else (delete, move, make a folder), and each of its callers
# passes its paths through fence() again right before. Every part is
# quoted whole, so nothing a caller types can become a second path or a
# query.
#
# Deleting and moving take the second look of core/sure.py: the first
# call counts what would go (files, folders, bytes) and sends nothing but
# GET; the second, with the handle, counts again, and the handle only
# fits when the count is still the same. A delete also tells the room the
# number of files it may take ("lim"), so nothing more than was shown
# goes. A move never overwrites and never merges: the butler looks first
# and refuses a target that is there. What the room answers in words is
# not passed on (its refusals can name the account).

import re
import secrets
import urllib.parse

from core import shape, sure, tally
from core.opkit import Op, Refused

from rooms import files, keepers, readwords
from rooms.fileswords import (BY_TAGS, EMPTIED, HELP_ONLY, HELP_REST,
                              NOT_READ, NOT_READ_THEN, STILL_THERE, TAKE_UP)

ROOM = files.ROOM
LIBRARY = ("books", "inbox", "manga", "movies", "music", "tube", "tv")
MAX_DEPTH = 12                  # parts of a path a changing errand takes
NAME_BYTES = 255                # what a file system takes for one name
MAX_FOLDERS = 100               # the most one delete or move may hold
MAX_FILES = 5000
SLOW = 540.0                    # a big folder moved takes its time
DELETED = re.compile(r"deleted (\d+) files")
REST = ("stay", "delete")              # files.move: what becomes of the rest of a download's folder

KEEPERS = keepers.KEEPERS       # who keeps a list of a library folder
# The player room that shows a library folder, and its errand that looks
# at the folders now.
PLAYERS = {"movies": ("Watch", "watch.scan"), "tv": ("Watch", "watch.scan"),
           "music": ("Listen", "listen.scan"), "books": ("Read", "read.scan"),
           "manga": ("Read", "read.scan")}

# Of manga/ the Read room reads one folder only (rooms/read/wire.sh: its
# Manga library is manga/mangas; the Manga room keeps its thumbnails
# beside it). A comic moved to manga/<Series>/ never shows, so the note of
# the move does not say that a scan would show it.
READ_IN = {"manga": "mangas"}

NOT_INSIDE = ("The butler makes, moves and deletes only inside the library "
              "folders (%s); that path is not inside one of them. They are "
              "all of the server's disk the Files room is given: nothing is "
              "made beside them and nothing leaves them for another place "
              "on the server. That is the operator's, on the server itself."
              % ", ".join(LIBRARY))
ITSELF = ("A library folder itself (%s) is never made, moved, renamed or "
          "deleted; name something inside it." % ", ".join(LIBRARY))
ADDRESS = ("That is an address, not a path of the library. A path is folder "
           "names joined by \"/\", for example \"music/An Artist\".")
TOO_DEEP = "A path here has at most %d parts." % MAX_DEPTH
WORKING = ("The files room did not answer in time; it may still be working "
           "on it. Look with `butler files.list` at the folders named "
           "before anything else, and do not send the same errand a second "
           "time.")


def fence(parts):
    """The rule of every changing errand; `parts` when they pass. Called
    for an argument and again right before a request goes out."""
    if not isinstance(parts, list) or not parts or parts[0] not in LIBRARY:
        raise Refused("fence", NOT_INSIDE, 403)
    if len(parts) < 2:
        raise Refused("fence", ITSELF, 403)
    if len(parts) > MAX_DEPTH:
        raise Refused("fence", TOO_DEEP, 403)
    for part in parts:
        if (not isinstance(part, str) or not part.strip() or part in (".", "..")
                or part.startswith(".") or "/" in part or "\\" in part
                or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in part)
                or len(part.encode("utf-8")) > NAME_BYTES):
            raise Refused("fence", NOT_INSIDE, 403)
    return parts


def _inside(ctx, name, new=False):
    """The argument `name` as the checked parts of a path inside a library
    folder. A path that is to be made (`new`) takes no name that starts
    or ends with a space: the room and the stores do not agree on those."""
    raw = ctx.args.raw(name)
    op = ctx.op.name
    if raw is None:
        raise Refused("bad_args", "%s needs “%s”; see `butler help %s`."
                      % (op, name, op))
    if not isinstance(raw, str) or len(raw) > files.PATH_CAP:
        raise files._bad_path(name, op)
    if "://" in raw or raw.startswith("//"):
        raise Refused("fence", ADDRESS, 403)
    parts = files.segments(raw, lambda: files._bad_path(name, op))
    if any(len(part.encode("utf-8")) > NAME_BYTES for part in parts):
        raise files._bad_path(name, op)
    if new and any(part != part.strip() for part in parts):
        raise Refused("bad_args", "A name in “%s” of %s must not start or "
                      "end with a space." % (name, op))
    return fence(parts)


def _send(app, path, kind=None, body=b"", timeout=SLOW):
    """The one place a request that changes something leaves from: a POST
    to `path` (built by one of the three functions below, never by a
    caller) with the login. The room's answer, whatever its status."""
    client = files._client(app)
    sent = {"Content-Type": kind} if kind else {}
    client.auth.apply(client, sent)
    try:
        return client.raw("POST", path, headers=sent, body=body, timeout=timeout)
    except Refused as refused:
        if refused.error != "timeout":
            raise
        raise Refused("timeout", WORKING, 504) from None


def _settle(answer, doing):
    """Refuse unless the room said yes. Its own words stay here."""
    if answer.status in (200, 201, 204):
        return
    if answer.status in (401, 403):
        raise Refused("not_allowed", "The files room does not let the "
                      "house's account %s there (HTTP %d). Nothing was "
                      "changed." % (doing, answer.status), 502)
    raise Refused("room_refused", "The files room answered HTTP %d and did "
                  "not %s. `butler files.list` shows how the folders stand "
                  "now." % (answer.status, doing), 502)


def _send_delete(app, parts, most):
    """Delete what is at `parts`, at most `most` files of it."""
    return _send(app, "%s?delete&lim=%d" % (files.quoted(fence(parts)),
                                            max(1, most)))


def _send_move(app, source, target):
    """Move what is at `source` to the full new path `target`."""
    fence(source)
    new = urllib.parse.quote("/" + "/".join(fence(target)), safe="/")
    return _send(app, "%s?move=%s" % (files.quoted(source), new))


def _send_mkdir(app, parts):
    """Make the folder `parts` in its parent, which is there."""
    fence(parts)
    boundary = secrets.token_hex(16)
    while boundary in parts[-1]:
        boundary = secrets.token_hex(16)
    lines = []
    for name, value in (("act", "mkdir"), ("name", parts[-1])):
        lines += ["--" + boundary,
                  'Content-Disposition: form-data; name="%s"' % name, "", value]
    lines += ["--" + boundary + "--", ""]
    return _send(app, files.quoted(parts[:-1]) + "/",
                 "multipart/form-data; boundary=" + boundary,
                 "\r\n".join(lines).encode("utf-8"), timeout=30.0)


def _find(app, parts):
    """What is at a path right now: ("folder", None), ("file", bytes) or
    None. Asked of the folder above it, by exact name."""
    found = files.look(app, parts[:-1])
    if found is None:
        return None
    folders, held = found
    if parts[-1] in folders:
        return "folder", None
    if parts[-1] in held:
        return "file", held[parts[-1]]
    return None


def _measure(app, parts):
    """(files, folders, bytes) of everything under a folder; all zero when
    no such folder is there. A folder that the one above it lists and that
    is then not shown is refused: it holds something that cannot be
    counted, and that must never read as "nothing"."""
    count = size = folders = 0
    todo = [list(parts)]
    while todo:
        here = todo.pop()
        found = files.look(app, here)
        if found is None:
            if here == list(parts) and _find(app, here) is None:
                break                   # no such folder: nothing to count
            raise Refused("bad_answer", "The files room lists a folder and "
                          "does not show what it holds, so what is in it "
                          "cannot be counted.", 502)
        below, held = found
        count += len(held)
        size += sum(held.values())
        folders += len(below)
        if (folders > MAX_FOLDERS or count > MAX_FILES
                or len(here) > 2 * MAX_DEPTH):
            raise Refused("too_big", "That folder holds more than %d folders "
                          "or %d files: too much for one errand. Take its "
                          "parts one by one, or the user does it in the "
                          "Files room's own page." % (MAX_FOLDERS, MAX_FILES),
                          409)
        todo += [here + [name] for name in below]
    return count, folders, size


def _thing(app, parts, name):
    """What an errand would move or delete: {"kind", "files", "folders",
    "bytes"}; a refusal when nothing is there."""
    found = _find(app, parts)
    if found is None:
        raise Refused("unknown", "There is nothing at “%s”; `butler "
                      "files.list` shows what a folder holds (names are "
                      "taken exactly, capitals included)." % name, 404)
    if found[0] == "file":
        return {"kind": "file", "files": 1, "folders": 0, "bytes": found[1]}
    count, folders, size = _measure(app, parts)
    return {"kind": "folder", "files": count, "folders": folders, "bytes": size}


def _row(thing, parts, **more):
    """A "would" row for a file or a folder."""
    folder = thing["kind"] == "folder"
    return sure.what(thing["kind"], "/".join(parts),
                     files=thing["files"] if folder else None,
                     folders=thing["folders"] if folder else None,
                     size=shape.size(thing["bytes"]), bytes=thing["bytes"], **more)


def _delete(ctx):
    app = ctx.app
    parts = _inside(ctx, "path")
    thing = _thing(app, parts, "path")
    instead, store = keepers.word(app, parts, "deleted")
    would = [_row(thing, parts, instead=instead, store=store,
                  then="it is deleted from the disk at once, with "
                       "everything in it; nothing brings it back")]

    def do():
        answer = _send_delete(app, parts, thing["files"])
        _settle(answer, "delete")
        said = DELETED.search(answer.text()[:200])
        out = {"deleted": _find(app, parts) is None}
        if said:
            out["files_deleted"] = int(said.group(1))
        if not out["deleted"] and thing["kind"] == "file":
            out["note"] = ("The room said yes, but the file is still "
                           "listed. `butler files.list` shows the folder; "
                           "tell the user.")
        elif not out["deleted"]:
            out["note"] = STILL_THERE % thing["files"]
        elif parts[0] in PLAYERS:
            out["note"] = ("The %s room notices at its next look at the "
                           "folders (`butler %s`). Disk space comes back "
                           "only when no torrent still holds the same file."
                           % PLAYERS[parts[0]])
            if parts[0] in ("movies", "tv") and files.emptied(app, parts[0]):
                out["note"] += EMPTIED % parts[0]
        return out

    target = "files:delete:" + tally.fingerprint([parts, thing])
    return sure.confirm(ctx, target, would, do)


def _way(app, target):
    """The folders a move to `target` would make, top first; a refusal
    when the target or something on the way is there already."""
    for depth in range(1, len(target)):
        found = files.look(app, target[:depth])
        name = target[depth]
        last = depth == len(target) - 1
        if found is None:
            if depth == 1:
                raise Refused("unknown", "The library folder “%s” does not "
                              "answer; `butler files.list` shows the top."
                              % target[0], 404)
            return ["/".join(target[:size]) for size in range(depth, len(target))]
        folders, held = found
        if name in held:
            raise Refused("exists", "There is a file at %s already. A move "
                          "never overwrites one: choose another name, or "
                          "delete that file first with `butler files.delete` "
                          "if the user wants it gone." % (
                              "“to”" if last else "a folder name of “to” "
                              "(part %d of the path)" % (depth + 1)), 409)
        if name in folders and last:
            raise Refused("exists", "“to” is a folder that is there already. "
                          "A move never overwrites or merges into one: give "
                          "the full new path, name included.", 409)
        if name not in folders:
            return ["/".join(target[:size])
                    for size in range(depth + 1, len(target))]
    return []


def _shown(source, target, unread):
    """What a move that arrived says of the room that shows its target (or
    does not), and of the store that keeps that folder; "" for a target no
    room shows."""
    if unread:
        return NOT_READ
    if target[0] not in PLAYERS:
        return ""
    player, scan = PLAYERS[target[0]]
    note = ("`butler %s` makes the %s room look at the folders now and show "
            "it." % (scan, player))
    if target[0] == "music":
        note += BY_TAGS
    if player == "Read":                # one more file of a title that is there
        note += readwords.FILE_WAIT
    if source[0] != target[0]:          # what its store does with a file it did not fetch
        note += keepers.BY_HAND_MUSIC if target[0] == "music" \
            else keepers.BY_HAND % (KEEPERS[target[0]][0], player)
        if target[0] == "tv":           # an episode can be made the room's own at once
            note += TAKE_UP
    return note


def _move(ctx):
    app = ctx.app
    if ctx.args.has("only") or ctx.args.choice("rest", REST, REST[0]) != REST[0]:
        from rooms import filespick     # built on this module
        return filespick.move(ctx)
    source = _inside(ctx, "from")
    target = _inside(ctx, "to", new=True)
    if source == target:
        raise Refused("bad_args", "“from” and “to” of files.move are the "
                      "same path.")
    if target[:len(source)] == source:
        raise Refused("bad_args", "“to” of files.move lies inside “from”: a "
                      "folder cannot be moved into itself.")
    thing = _thing(app, source, "from")
    makes = _way(app, target)
    instead, store = keepers.word(app, source, "moved or renamed")
    unread = target[0] in READ_IN and target[1:2] != [READ_IN[target[0]]]
    would = [_row(thing, source, to="/".join(target), makes=makes or None,
                  instead=instead, store=store,
                  then="it is moved; nothing is overwritten"
                       + (NOT_READ_THEN if unread else ""))]

    def do():
        _settle(_send_move(app, source, target), "move")
        arrived = _find(app, target) is not None
        left = _find(app, source) is not None
        out = {"moved": arrived and not left, "to": "/".join(target)}
        if not arrived:
            out["note"] = ("The room said yes, but “to” does not show the "
                           "file. `butler files.list` shows both folders; "
                           "tell the user what they hold.")
        elif left:
            out["note"] = ("A part arrived and a part is still at “from” "
                           "(files the room would not move). `butler "
                           "files.list` shows both; tell the user.")
        elif _shown(source, target, unread):
            out["note"] = _shown(source, target, unread)
        if out["moved"] and source[0] == "tube":
            from rooms import tubelook  # the Tube room's modules are built on this one
            out["note"] = (out.get("note", "") + tubelook.moved(app, source)).strip()
        return out

    key = "files:move:" + tally.fingerprint([source, target, thing, makes])
    # A move destroys nothing by itself (an existing target is refused),
    # but moves can gather many titles into one folder that a single
    # delete then takes: so a move counts against the hour like a delete.
    # The one exception is a fresh download taken out of the tube room's
    # folder, which is the house's second way for music.
    return sure.confirm(ctx, key, would, do, counts=source[0] != "tube")


def _mkdir(ctx):
    app = ctx.app
    parts = _inside(ctx, "path", new=True)
    made, missing = [], False
    for depth in range(1, len(parts)):
        here = parts[:depth + 1]
        if not missing:
            found = files.look(app, parts[:depth])
            if found is None:
                raise Refused("unknown", "The library folder “%s” does not "
                              "answer; `butler files.list` shows the top."
                              % parts[0], 404)
            if parts[depth] in found[1]:
                raise Refused("exists", "Part %d of “path” is a file, not a "
                              "folder: nothing can be made inside it."
                              % (depth + 1), 409)
            if parts[depth] in found[0]:
                continue
            missing = True
        answer = _send_mkdir(app, here)
        if answer.status != 405:        # 405: someone made it meanwhile
            _settle(answer, "make the folder")
        made.append("/".join(here))
    out = {"path": "/".join(parts), "made": made,
           "there": files.look(app, parts) is not None}
    if not made:
        out["note"] = "The folder was there already; nothing was made."
    return out


TWO_CALLS = ("The first call answers \"would\" (what it is, how many files "
             "and folders, how much) and a \"confirm\" handle and changes "
             "nothing. Check \"would\" against what the user asked for, "
             "then run the same errand with \"confirm\" added. It cannot be "
             "undone: the house has no backup.")
CODE = sure.limit_words("moves and deletions")
INSIDE = ("Paths are taken exactly as files.list shows them, inside books, "
          "inbox, manga, movies, music, tube or tv. A library folder "
          "itself, \"..\", a hidden name or an address is refused. Those "
          "folders are all the Files room is given: no folder beside them, "
          "and nothing out of the library to elsewhere on the server.")

OPS = [
    Op("files.mkdir", _mkdir, '\'{"path": "music/An Artist"}\'',
       "Make a folder inside a library folder, with the folders above it "
       "that are missing.",
       details=("path: for example \"music/An Artist/An Album\"; at most "
                "12 parts. A folder that is there already is left as it is.",
                INSIDE,
                "files.move makes the folders of its target by itself; "
                "this errand is for an empty folder."),
       keys=("path",)),
    Op("files.move", _move,
       '\'{"from": "tube/A Song.opus", "to": "music/An Artist/A Song.opus"}\'',
       "Move or rename a file or a folder inside the library. It never "
       "overwrites: a target that is there is refused. Two calls: the "
       "first only says what would move.",
       details=("from: what is there now; to: the full new path, name "
                "included (a rename is a move within one folder). Missing "
                "folders of the target are made.",
                "A song the Tube room fetched goes into the music library "
                "with one move from \"tube/...\" to \"music/<Artist>/"
                "<name>\"; `butler listen.scan` then shows it in the "
                "Listen room.",
                HELP_ONLY, HELP_REST, TWO_CALLS, CODE, INSIDE,
                "A store (movies, series, music, books, manga) loses track "
                "of a title whose folder is moved or renamed behind its "
                "back: never rename a title's folder; to take a title out "
                "use the store's own delete (movies.delete, series.delete, "
                "music.delete, books.delete, manga.delete)."),
       example='butler files.move \'{"from": "tube/A Song.opus", "to": '
               '"music/An Artist/A Song.opus", "confirm": "c-7k2m9x4p"}\'',
       keys=("from", "to", "only", "rest") + sure.KEYS),
    Op("files.delete", _delete, '\'{"path": "inbox/old.zip"}\'',
       "Delete a file, or a folder with everything in it, from the "
       "library's disk. Two calls: the first only says what would go.",
       details=("path: the file or folder; a folder of more than 100 "
                "folders or 5000 files is refused as too much for one "
                "errand.",
                TWO_CALLS, CODE, INSIDE,
                "A film, a series, an album, a book or a manga is deleted "
                "in its store (movies.delete, series.delete, music.delete, "
                "books.delete, manga.delete; a Tube download with "
                "tube.delete), which then knows it is gone. Delete here "
                "only what no store keeps, or exactly the file the user "
                "named.",
                "No more files go than the first call counted; hidden "
                "files (names starting with a dot) are not counted and "
                "stay, and the answer says so."),
       example='butler files.delete \'{"path": "inbox/old.zip", "confirm": '
               '"c-7k2m9x4p"}\'',
       keys=("path",) + sure.KEYS),
]
