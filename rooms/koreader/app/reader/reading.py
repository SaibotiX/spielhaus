# rooms/koreader/app/reader/reading.py — what KOReader shows, as text and
# positions instead of pictures: which book is open, where the page shown
# begins and ends, and the book's text between two positions. And the other
# way: which file of the library a page may have opened.
#
# The room lends its reader. A page of the same door (the World room's
# reading game) shows the room's page in a frame, and what it has to know
# of the reading it asks here, through two routes that need the page's
# login (reader/routes.py). The answers come from the second patch inside
# KOReader (app/bridge/2-spielhaus-lend.lua, whose first comment holds the
# lines and the message). A question gets a number, goes out as a line, and
# is waited for a moment: a KOReader that is busy opening a book answers
# late or not at all, and the asker is told "busy" instead of waiting.
#
# KOReader is not trusted with the room's memory, and a page is not trusted
# with KOReader: an answer that is not in the shape the patch gives it is
# dropped, a position is a short run of plain characters before it becomes
# a line, and a book to open must be a real file under the library, found
# folder by folder without following a link (the library is written by
# other rooms). Nothing of an answer is logged: it holds a book's name and
# its text.

import os
import re
import stat
import threading

WAIT = 3.0                       # seconds KOReader has for an answer
MAX_REPORT = 512 * 1024          # bytes of one answer (the patch sends at most 360,000 of text)
POSITION = re.compile(r"[\x21-\x7e]{1,600}")     # an XPointer: plain, without a blank
BOOK_MAX = 1000
KINDS = {"n": "none", "o": "other", "b": "book", "w": "busy"}


def position_ok(text):
    """May `text` go to KOReader as a position?"""
    return isinstance(text, str) and POSITION.fullmatch(text) is not None


def _unhex(word):
    return bytes.fromhex(word).decode("utf-8", "surrogateescape")


def parse(body):
    """One answer of the patch as (number, what it says), or None when it
    is not in the patch's shape."""
    head, feed, text = bytes(body).partition(b"\n")
    try:
        words = head.decode("ascii").split(" ")
        if len(words) != 9 or not feed or words[1] not in KINDS:
            return None
        ident, page, pages = int(words[0]), int(words[2]), int(words[3])
        said = {"kind": KINDS[words[1]], "page": page, "pages": pages,
                "lost": words[4] == "1", "cut": words[5] == "1",
                "file": _unhex(words[6]), "start": _unhex(words[7]), "end": _unhex(words[8]),
                "text": text.decode("utf-8", "replace")}
    except ValueError:
        return None
    if not 0 <= page <= 10 ** 7 or not 0 <= pages <= 10 ** 7:
        return None
    return ident, said


class Reading:
    """The questions under way, and the library's paths."""

    def __init__(self, library_dir):
        self._library = os.path.abspath(library_dir)
        self._lock = threading.Lock()
        self._next = 0
        self._waiting = {}            # number -> [the Event, the answer]

    # --- what KOReader shows ----------------------------------------------------

    def question(self):
        """A number for a new question; wait for its answer with answer()."""
        with self._lock:
            self._next = self._next % 10 ** 9 + 1
            self._waiting[self._next] = [threading.Event(), None]
            return self._next

    def deliver(self, body):
        """An answer came from the patch (called by the bridge's pump)."""
        found = parse(body)
        if found is None:
            return
        with self._lock:
            waiter = self._waiting.get(found[0])
        if waiter is not None:
            waiter[1] = found[1]
            waiter[0].set()

    def answer(self, ident, wait=WAIT):
        """What KOReader said to question `ident`, as the page is told it;
        None when it said nothing in time (wait=0: it was never asked)."""
        with self._lock:
            waiter = self._waiting.get(ident)
        if waiter is not None and wait:
            waiter[0].wait(wait)
        with self._lock:
            self._waiting.pop(ident, None)
        said = waiter[1] if waiter is not None else None
        if said is None or said["kind"] == "busy":
            return None
        shown = {"book": self.relative(said["file"])}
        if said["kind"] == "book" and shown["book"]:
            shown.update(page=said["page"], pages=said["pages"], start=said["start"],
                         end=said["end"], text=said["text"])
            if said["lost"]:
                shown["lost"] = True
            if said["cut"]:
                shown["cut"] = True
        return shown

    # --- the library --------------------------------------------------------------

    def relative(self, file):
        """A file KOReader has open as its path under the library ("" for a
        file that lies elsewhere, such as KOReader's own guide)."""
        head = self._library + os.sep
        return file[len(head):].replace(os.sep, "/") if file.startswith(head) else ""

    def absolute(self, book):
        """The file of the library that `book` names ("books/a/b.epub"), or
        None: a path that climbs, a link on the way, a folder, nothing."""
        if (not isinstance(book, str) or not 0 < len(book) <= BOOK_MAX
                or any(ord(char) < 32 or char == "\x7f" for char in book)):
            return None
        parts = book.split("/")
        if any(part in ("", ".", "..") for part in parts):
            return None
        path = self._library
        for index, part in enumerate(parts):
            path = os.path.join(path, part)
            try:
                mode = os.lstat(path).st_mode
            except (OSError, ValueError):
                return None
            last = index == len(parts) - 1
            if not (stat.S_ISREG(mode) if last else stat.S_ISDIR(mode)):
                return None
        return path
