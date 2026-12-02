# rooms/koreader/app/reader/bridge.py — the room's end of the connection to
# the bridge patch inside KOReader (app/bridge/2-spielhaus-bridge.lua, whose
# first comment holds the whole protocol).
#
# The connection is one end of a socket pair made for one start of
# KOReader. pump() reads what the patch sends until the connection ends:
# its hello, the refreshed parts of the screen (laid into reader/screen.py's
# copy), whether a text field takes text, and what the second patch
# (2-spielhaus-lend.lua) says of the book that is being read (handed on to
# reader/reading.py). A message that breaks the protocol (an unknown kind,
# a size above the cap, a part that cannot fit) ends the connection:
# KOReader is not trusted with the room's memory.
#
# The other way go lines, one per event. They are built here and nowhere
# else, from numbers that were checked, so nothing a page sends can become
# a line of its own: a key is one KOReader's key table knows, a contact has
# one of five slots, text travels as hex digits. A line that cannot be
# written within a second (KOReader hangs and its buffer is full) is
# dropped; a line is never written in halves.

import select
import socket
import struct
import threading

from reader import reading as readingmod
from reader import screen as screenmod

HEAD = struct.Struct("<B3xI")          # the kind, three zero bytes, the size
PART = struct.Struct("<6H2B2x")        # x, y, w, h, screen w, h; rotation, format
MAX_BODY = PART.size + screenmod.MAX_PIXELS * 3
CHUNK = 1 << 20
SLOTS = 5
TEXT_MAX = 2000
WRITE_WAIT = 1.0

# SDL's key codes as KOReader's own key table for SDL knows them: the
# printable ASCII keys by their code, and these.
SPECIAL_KEYS = frozenset((
    8, 9, 13, 27, 127,
    *range(1073741882, 1073741894),                    # F1 to F12
    1073742049, 1073742053, 1073742050, 1073742054,    # Shift, Alt
    0x400000E0, 0x400000E4, 1073741925,                # Ctrl, the menu key
    1073741906, 1073741905, 1073741904, 1073741903,    # the arrows
    1073741899, 1073741902, 1073741898, 1073741901, 1073741897,
))


def key_known(code):
    return isinstance(code, int) and (32 <= code <= 126 or code in SPECIAL_KEYS)


def touch_line(what, slot, x, y, ms):
    """A contact goes down ("d"), moves ("m") or up ("u")."""
    if what not in ("d", "m", "u") or not 0 <= slot < SLOTS:
        raise ValueError(what)
    return "%s %d %d %d %d" % (what, slot, int(x), int(y), int(ms) % 2 ** 40)


def key_line(down, code):
    if not key_known(code):
        raise ValueError("key")
    return "k %d %d" % (1 if down else 0, code)


def text_line(text):
    """Typed text; control characters are left out."""
    clean = "".join(ch for ch in text[:TEXT_MAX] if ch >= " " and ch != "\x7f")
    if not clean:
        raise ValueError("text")
    return "t " + clean.encode("utf-8").hex()


def wheel_line(dx, dy):
    return "w %d %d" % (max(-5, min(5, int(dx))), max(-5, min(5, int(dy))))


def size_line(width, height):
    return "s %d %d" % screenmod.fit_size(width, height)


def input_line(touched):
    """The page in use is touched and has no keyboard (True), or has one."""
    return "i %d" % (1 if touched else 0)


def shown_line(ident, start, far, with_text):
    """What does KOReader show? `start` and `far` are positions (checked
    here once more: nothing but a position becomes part of a line)."""
    for position in (start, far):
        if position and not readingmod.position_ok(position):
            raise ValueError("position")
    return "p %d %s %s %d" % (ident, start.encode("ascii").hex(), far.encode("ascii").hex(),
                              1 if with_text else 0)


def open_line(path):
    """Open this file (reading.Reading.absolute() found it in the library)."""
    return "o " + path.encode("utf-8", "surrogateescape").hex()


WHOLE_LINE = "f"
QUIT_LINE = "q"


class Bridge:
    """One connection: pump() in a thread of its own, send() from any."""

    def __init__(self, sock, screen, on_hello=None, on_shown=None):
        self.sock = sock
        self.screen = screen
        self.on_hello = on_hello      # called with the patch's hello text
        self.on_shown = on_shown      # called with what the second patch says is shown
        self.hello = ""
        self.closed = False
        self._write = threading.Lock()

    def _read(self, count):
        data = bytearray()
        while len(data) < count:
            chunk = self.sock.recv(min(CHUNK, count - len(data)))
            if not chunk:
                raise EOFError
            data += chunk
        return data

    def pump(self):
        """Read messages until the connection ends; returns why it ended:
        "closed" (KOReader went) or "broken" (the protocol was not kept)."""
        why = "closed"
        try:
            while True:
                kind, size = HEAD.unpack(self._read(HEAD.size))
                # refused by its announced size, before a byte of it is read
                if size > (readingmod.MAX_REPORT if kind == ord("P") else MAX_BODY):
                    raise screenmod.BadPart("size")
                body = self._read(size)
                if kind == ord("F"):
                    if size < PART.size:
                        raise screenmod.BadPart("short")
                    x, y, w, h, width, height, rotation, fmt = PART.unpack_from(body)
                    if fmt != 3:
                        raise screenmod.BadPart("format")
                    self.screen.part(x, y, w, h, width, height, rotation,
                                     memoryview(body)[PART.size:])
                elif kind == ord("H"):
                    self.hello = bytes(body[:200]).decode("ascii", "replace")
                    if self.on_hello is not None:
                        self.on_hello(self.hello)
                elif kind == ord("T"):
                    self.screen.set_typing(size == 1 and body[0] == 1)
                elif kind == ord("P"):
                    if self.on_shown is not None:
                        self.on_shown(body)
                else:
                    raise screenmod.BadPart("kind")
        except (EOFError, OSError):
            pass
        except (screenmod.BadPart, struct.error):
            why = "broken"
        self.close()
        return why

    def send(self, line):
        """Write one line; False when the connection is gone or KOReader
        did not take it within a second."""
        data = line.encode("ascii") + b"\n"
        with self._write:
            if self.closed:
                return False
            try:
                _, ready, _ = select.select([], [self.sock], [], WRITE_WAIT)
                if not ready:
                    return False
                self.sock.sendall(data)
                return True
            except (OSError, ValueError):
                return False

    def close(self):
        with self._write:
            if self.closed:
                return
            self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
