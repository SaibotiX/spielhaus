# rooms/vlc/app/library/names.py — the names the room shows for the folders
# and files of the library, and the id a file is known by.
#
# A name in the library was chosen by whoever made the file somewhere on the
# internet: it is shown as one line of plain text, cut, with everything that
# cannot be seen or that turns the direction of writing made a blank.
#
# A file is known to a page by an id made from its path inside its shelf;
# the path itself never leaves the server. The id is made exactly as the
# World room makes its ids for the same folders (its app/media/files.py:
# films with the shelf's name as salt, songs without), so a film or a song
# has the same id in both rooms.

import hashlib
import re

NAME_MAX = 200               # characters of a name that are shown

_DIGITS = re.compile(r"(\d+)")
_BRACKETS = re.compile(r"\s*[(\[][^()\[\]]*[)\]]\s*$")       # "Album (1999)" -> "Album"


def shown(name):
    """A folder's or a file's name as one line that can be shown."""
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
    inside its shelf (`parts`). `salt` keeps the files of two shelves apart."""
    path = "/".join(parts)
    if salt:
        path = salt + "\0" + path
    return hashlib.sha256(path.encode("utf-8", "surrogateescape")).hexdigest()[:16]
