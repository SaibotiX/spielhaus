# rooms/world/app/media/files.py — the files of one folder of the library, as
# a room that only plays them may see them: which files there are (by the
# ending of their names), under which names they are shown, and how one of
# them is opened.
#
# Whatever lies in the library was put there by other rooms and came from
# the internet. So nothing here opens a file to learn about it: a look lists
# names, and a look that only lists names cannot be led astray by what a
# file holds. A file is known to the page by an id made from its path
# inside the folder; the path itself never leaves the server. Links are not
# followed: not on a look, and not when a file is opened (open_plain goes
# down the path folder by folder and refuses a link at every step), so
# nothing outside the folder can ever be handed out.

import hashlib
import os
import re
import stat

MAX_DEPTH = 8                # folders below the root that are looked into
NAME_MAX = 200               # characters of a name that are shown

_DIGITS = re.compile(r"(\d+)")
_BRACKETS = re.compile(r"\s*[(\[][^()\[\]]*[)\]]\s*$")       # "Album (1999)" -> "Album"


def shown(name):
    """A folder's or a file's name as one line that can be shown: what is no
    text, what cannot be seen and what changes the direction of writing
    becomes a blank."""
    text = name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    text = "".join(char if char.isprintable() else " " for char in text)
    return " ".join(text.split())[:NAME_MAX]


def fold(text):
    """A name for comparing: without case, with single blanks."""
    return " ".join(text.casefold().split())


def unbracketed(name):
    """A name without the bracket at its end: "Album (1999)" is "Album"."""
    return _BRACKETS.sub("", name)


def without_front(stem, names):
    """`stem` (a file's name without its ending) without the names of the
    folders it lies in at its front: of "Artist - Album - 03 - Title" the
    `names` Artist and Album leave "03 - Title"."""
    known = {fold(name) for name in names} - {""}
    parts = [part.strip() for part in stem.split(" - ")]
    while len(parts) > 1 and fold(parts[0]) in known:
        parts.pop(0)
    return " - ".join(parts)


def natural(name):
    """A key that sorts "2 - x" before "10 - x". Only what int() reads counts
    as a number (isdecimal): a raised 2 or a 1 in a circle is text."""
    return [(0, int(piece)) if piece.isdecimal() and len(piece) < 10 else (1, piece.casefold())
            for piece in _DIGITS.split(name) if piece]


def file_id(parts, salt=""):
    """The id a file is known by: 16 hex characters made from its path
    inside the folder (`parts`). `salt` keeps the files of two folders
    apart that are served under one address."""
    path = "/".join(parts)
    if salt:
        path = salt + "\0" + path
    return hashlib.sha256(path.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def walk(root, wanted, limit, noted=()):
    """The files of `root` whose names end in one of `wanted` (endings in
    lower case, with their dot): (their paths as tuples of parts, whether
    the list was cut at `limit`, how many files ended in one of `noted`).
    A name that begins with a dot is some program's own and is passed over,
    and so is everything that is no plain file."""
    found, passed = [], 0
    for current, dirs, names in os.walk(root, followlinks=False):
        inside = os.path.relpath(current, root)
        above = () if inside == "." else tuple(inside.split(os.sep))
        dirs[:] = sorted(name for name in dirs if not name.startswith(".")) \
            if len(above) < MAX_DEPTH else []
        for name in sorted(names):
            ending = os.path.splitext(name)[1].lower()
            if name.startswith(".") or (ending not in wanted and ending not in noted):
                continue
            try:
                info = os.lstat(os.path.join(current, name))
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            if ending in noted:
                passed += 1
                continue
            if len(found) >= limit:
                return found, True, passed
            found.append(above + (name,))
    return found, False, passed


def open_plain(root, parts):
    """(the file at `parts` inside `root` opened for reading, its size), or
    None: it is gone, or it or a folder on the way to it is no longer what
    it was (a link, a pipe). The parts are names a look found; one that
    could lead elsewhere (a "..", a name with a slash) is refused all the
    same."""
    if not parts or any(part in ("", ".", "..") or "/" in part or "\0" in part for part in parts):
        return None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        for part in parts[:-1]:
            deeper = os.open(part, flags | os.O_DIRECTORY, dir_fd=folder)
            os.close(folder)
            folder = deeper
        # O_NONBLOCK: a pipe put in the file's place must not hold the request
        opened = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=folder)
    except OSError:
        return None
    finally:
        os.close(folder)
    try:
        info = os.fstat(opened)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("no plain file")
        handle = os.fdopen(opened, "rb", buffering=0)
    except OSError:
        os.close(opened)
        return None
    return handle, info.st_size
