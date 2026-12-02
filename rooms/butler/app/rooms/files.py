# rooms/butler/app/rooms/files.py — the files room (copyparty): look into
# a folder of the library and see its folders and files with their sizes
# and times. The house's account in this room may upload, move and delete,
# so this module only ever sends GET: there is no other method anywhere in
# it. The errands that make a folder, move and delete live in
# rooms/filescare.py, behind one fence and the second look.
#
# A path is checked part by part before it goes out (no "..", no hidden
# names, no control characters or backslashes) and every part is quoted.
# The login travels with every request (Basic); the room answers a wrong
# one with an anonymous listing, which counts as refused, so the password
# is not sent again (core/creds.py): nine wrong ones ban the butler for a
# day. Nothing here reads a file's content. The room's server banner (its
# "srvinf") is not passed on: in this house it is a meaningless id, and the
# disk's free space is usenet.queue's disk_free. A time the room gives as
# 0 (the top folders) is no time and is left out.

import datetime
import urllib.parse

from core import client as clientmod
from core import shape
from core.opkit import Op, Refused

ROOM = 'files'
DOES = ('the library as folders: look into one, make one, move, rename and '
        'delete inside the library folders')
SECRETS = ('FILES_USER', 'FILES_PASSWORD')
PING = '/'

PATH_CAP = 1200                         # a few names of NAME_CAP below each other
NAME_CAP = 255                          # no file system of the house takes a longer name
LISTED = 200
# "sizes": what each listed folder holds, counted by looks into it and
# into what lies below. A delete's "would" names a folder's files and size;
# a plain listing gives a folder a name and a time only, so "sizes" is
# what the two can be held against each other with.
SIZED = 40                              # folders of one listing that are counted
SIZED_LOOKS = 400                       # looks one such listing may cost in all
NOT_COUNTED = ("\"files\" and \"size\" of a folder are everything under it. "
               "%d of the folders listed carry none: counting them would "
               "have taken too many looks (the first %d folders are counted, "
               "with %d looks in all), or the room did not show what one "
               "holds. Look into such a folder itself.")


def _client(app):
    # denied=(): this module decides itself what a 401 or 403 means. The
    # room answers 403 for a folder the login may not see as well as for a
    # wrong password, and only a wrong password may be remembered as one.
    return app.client(ROOM, lambda: clientmod.Client(
        app, ROOM, clientmod.Basic("FILES_USER", "FILES_PASSWORD"), denied=()))


def _unknown():
    return Refused("unknown", "There is no such folder; `butler files.list` "
                   "shows the top.", 404)


def _logged_in(client, found):
    return found.get("acct") == client.secret("FILES_USER")


def _look(client, quoted):
    """The listing of one folder, or the refusal: no such folder, or (only
    when the room really did not take the login) a refused password."""
    answer = client.request("GET", quoted + "/?ls", also=(401, 403, 404))
    if answer.status == 404:
        raise _unknown()
    if answer.status == 200:
        found = clientmod.as_dict(client.value(answer))
        if not _logged_in(client, found):
            raise client.auth.wrong(client)
        return found
    # 401 or 403 below the top: ask at the top whom the room takes the butler for
    if quoted:
        top = client.request("GET", "/?ls", also=(401, 403, 404))
        if top.status == 200 and _logged_in(
                client, clientmod.as_dict(client.value(top))):
            raise _unknown()
    raise client.auth.wrong(client)


def _bad_path(name="path", op="files.list"):
    return Refused("bad_args", "“%s” of %s must be folder names joined by "
                   "\"/\" (no \"..\", no names starting with \".\", no "
                   "backslash and no control character, at most %d "
                   "characters; a quote in a name is fine); see `butler help "
                   "%s`." % (name, op, PATH_CAP, op))


def segments(path, bad=_bad_path):
    """The parts of a folder path, each checked; [] for the top. `bad()`
    makes the refusal of the errand that asks."""
    path = path.strip("/")
    if not path:
        return []
    parts = path.split("/")
    for part in parts:
        if (not part or part in (".", "..") or part.startswith(".")
                or "\\" in part
                or any(ord(char) < 32 or 127 <= ord(char) < 160
                       for char in part)):
            raise bad()
    return parts


def quoted(parts):
    """The parts of a path as the room's address takes them, each quoted
    whole (a "?", a "#" or a "%" in a name stays part of the name)."""
    return "".join("/" + urllib.parse.quote(part, safe="") for part in parts)


def exact(href):
    """An entry's name exactly as the room has it, for comparing with a
    path a caller gave (never shown: _name() below is what is shown)."""
    if not isinstance(href, str):
        return None
    return urllib.parse.unquote(href.split("?", 1)[0]).rstrip("/") or None


def look(app, parts):
    """What one folder holds, by exact name: ([folder names], {file name:
    bytes}); None when there is no such folder. An answer that is no
    listing (a list is missing, a row has no name) is refused: what cannot
    be read must never count as an empty folder, because the errands that
    delete and move tell from this what would go."""
    try:
        found = _look(_client(app), quoted(parts))
    except Refused as refused:
        if refused.error != "unknown":
            raise
        return None
    lists = [found.get("dirs"), found.get("files")]
    names = [[exact(item.get("href")) if isinstance(item, dict) else None
              for item in rows] if isinstance(rows, list) else [None]
             for rows in lists]
    if None in names[0] or None in names[1]:
        raise Refused("bad_answer", "The files room answered something that "
                      "is no listing of a folder, so the butler cannot tell "
                      "what the folder holds.", 502)
    return names[0], {name: max(0, shape.whole(item.get("sz"), 0))
                      for name, item in zip(names[1], lists[1])}


def _weigh(app, parts, looks):
    """(files, bytes) of everything under a folder; None when that takes
    more looks than are left (`looks`: a list with that one number, shared
    by the folders of one listing) or a folder cannot be read. None is
    "not counted", never "empty"."""
    count = size = 0
    todo = [list(parts)]
    while todo:
        if looks[0] <= 0:
            return None
        looks[0] -= 1
        here = todo.pop()
        try:
            found = look(app, here)
        except Refused:
            return None
        if found is None:
            return None
        count, size = count + len(found[1]), size + sum(found[1].values())
        todo += [here + [name] for name in found[0]]
    return count, size


def emptied(app, *parts, missing=False):
    """True when the folder at `parts` shows nothing any more; False when
    it holds something, or cannot be asked right now (a look that fails
    must not turn a finished errand into a failed one). A folder that is
    not there at all counts as `missing` says."""
    try:
        left = look(app, list(parts))
    except Refused:
        return False
    return missing if left is None else not left[0] and not left[1]


def changed(app, parts):
    """{a file's exact name: (its bytes, when it last changed in seconds
    since 1970, or None)} for one folder; None when there is no such
    folder. For an errand that has to tell a fresh file from an old one."""
    try:
        found = _look(_client(app), quoted(parts))
    except Refused as refused:
        if refused.error != "unknown":
            raise
        return None
    return {exact(item.get("href")): (max(0, shape.whole(item.get("sz"), 0)),
                                      shape.whole(item.get("ts")))
            for item in clientmod.as_list(found.get("files"))
            if exact(item.get("href"))}


def _when(stamp):
    number = shape.whole(stamp)
    if number is None or number <= 0:
        return None
    try:
        moment = datetime.datetime.fromtimestamp(number, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return moment.strftime("%Y-%m-%dT%H:%MZ")


def _name(href):
    """An entry's name as an answer shows it: exactly as the room has it,
    so that it can be given back in a path: a long name cut with an
    ellipsis, or two blanks in a row shown as one, would be "no such
    folder" when given back. Only a name no path can carry anyway (a
    control character in it, or longer than any file system takes) is
    cleaned."""
    text = exact(href)
    if text is None or (len(text) <= NAME_CAP and not any(
            ord(char) < 32 or 127 <= ord(char) < 160 for char in text)):
        return text
    return shape.clean(text, NAME_CAP)


def _bytes(count):
    """A size as the exact number of bytes beside its rounded text: two
    files of "3.7 MB" need not be the same file, and a folder's total can
    look 0.1 MB off from the rounded sizes of what it holds. None when the
    room gives no number."""
    return count if type(count) is int and count >= 0 else None


def _compact(item):
    return {key: value for key, value in item.items() if value is not None}


def _list(ctx):
    raw = ctx.args.raw("path", "")
    if not isinstance(raw, str) or len(raw) > PATH_CAP:
        raise _bad_path()
    parts = segments(raw)
    sizes = ctx.args.flag("sizes")
    found = _look(_client(ctx.app), quoted(parts))
    folders, looks, bare = [], [SIZED_LOOKS], 0
    for item in clientmod.as_list(found.get("dirs")):
        name = _name(item.get("href"))
        if not name:
            continue
        row = {"name": name, "changed": _when(item.get("ts"))}
        if sizes and len(folders) < LISTED:
            held = _weigh(ctx.app, parts + [exact(item.get("href")) or ""], looks) \
                if len(folders) < SIZED else None
            if held is None:
                bare += 1
            else:
                row.update(files=held[0], size=shape.size(held[1]), bytes=held[1])
        folders.append(_compact(row))
    files = []
    for item in clientmod.as_list(found.get("files")):
        name = _name(item.get("href"))
        if name:
            files.append(_compact({"name": name,
                                   "size": shape.size(item.get("sz")),
                                   "bytes": _bytes(item.get("sz")),
                                   "changed": _when(item.get("ts"))}))
    out = {"path": "/".join(parts), "folders": folders[:LISTED],
           "files": files[:LISTED]}
    if len(folders) > LISTED:
        out["more_folders"] = len(folders) - LISTED
    if len(files) > LISTED:
        out["more_files"] = len(files) - LISTED
    if bare:
        out["note"] = NOT_COUNTED % (bare, SIZED, SIZED_LOOKS)
    return out


OPS = [
    Op("files.list", _list, '\'{"path": "movies"}\'',
       "Look into a folder of the library: its folders and files with size "
       "and last change. Only looks; it never changes a file.",
       details=("path: folder names joined by \"/\", for example "
                "\"music/An Album\"; left out or \"\" is the top, which "
                "holds books, inbox, manga, movies, music, tube and tv.",
                "folders: name, changed; files: name, size, bytes, changed "
                "(UTC; left out when the room gives no time, as for the top "
                "folders). Up to 200 of each; more_folders and more_files "
                "count the rest. size is rounded (units of 1024); bytes is "
                "the exact count, which tells whether two files are the "
                "same size and whether a file arrived whole.",
                "sizes: true also counts what each folder holds, everything "
                "under it: \"files\", \"size\" and \"bytes\", the same "
                "count a delete's \"would\" names. It takes a look into every "
                "folder below, so it is for a folder of titles, not for the "
                "top; a folder that would take too many looks carries none "
                "and the note says so.",
                "How full the disk is: `butler usenet.queue` shows "
                "disk_free. files.mkdir, files.move and files.delete change "
                "things, inside the library folders only."),
       example='butler files.list \'{"path": "movies"}\'', keys=("path", "sizes")),
]
