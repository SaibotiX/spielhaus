# rooms/koreader/app/reader/screen.py — the room's copy of KOReader's
# screen, and the pictures made of it for the pages.
#
# The bridge patch inside KOReader sends every refreshed part of the screen
# as RGB rows (reader/bridge.py reads them); part() lays them into one
# buffer the size of the whole screen and counts them (`serial`). A page
# says which count it holds, and cut() answers with the smallest rectangle
# that covers everything newer, copied out under the lock; picture() turns
# such rows into a PNG outside it (deflate level 1: a small server spends
# little processor on it, and the page sits on the same private network). A
# page that holds nothing, or something older than the last change of the
# screen's size, or older than the 64 parts that are remembered, gets the
# whole screen.
#
# KOReader is not trusted with the room's memory: a part that does not fit
# the screen it names, a screen larger than MAX_SIDE or MAX_PIXELS, or rows
# of the wrong length are refused (BadPart), and the caller ends the
# connection. Everything a page must hear of besides the picture (KOReader
# started, ended, takes text) is counted in `note`; one condition wakes
# every waiting page.

import collections
import struct
import threading
import zlib

MAX_SIDE = 4096
MAX_PIXELS = 3_600_000            # about 1550 x 2320: a large tablet or a tall phone screen
KEEP = 64
_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class BadPart(Exception):
    """A part of the screen that cannot be what it says."""


def fit_size(width, height):
    """A size KOReader may be asked for: each side 300 to MAX_SIDE, and no
    more than MAX_PIXELS in all (a larger one is scaled down in proportion)."""
    width = max(300, min(MAX_SIDE, int(width)))
    height = max(300, min(MAX_SIDE, int(height)))
    if width * height > MAX_PIXELS:
        scale = (MAX_PIXELS / (width * height)) ** 0.5
        width, height = max(300, int(width * scale)), max(300, int(height * scale))
    return width, height


def _chunk(kind, body):
    return (struct.pack("!I", len(body)) + kind + body
            + struct.pack("!I", zlib.crc32(kind + body) & 0xFFFFFFFF))


def picture(width, height, rgb):
    """A PNG of `rgb` (width * height * 3 bytes, row by row): 8 bit gray
    when every pixel is gray (a page of text), else 8 bit RGB."""
    red, green, blue = rgb[0::3], rgb[1::3], rgb[2::3]
    if red == green and green == blue:
        kind, data, step = 0, red, width
    else:
        kind, data, step = 2, rgb, width * 3
    # every row of a PNG starts with its filter's number: 0, none
    lines = b"\x00" + b"\x00".join(data[at:at + step]
                                   for at in range(0, len(data), step))
    return (_SIGNATURE
            + _chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, kind, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(lines, 1))
            + _chunk(b"IEND", b""))


class Cut:
    """A rectangle of the screen as it was at `serial`."""

    def __init__(self, serial, x, y, w, h, width, height, rotation, rgb):
        self.serial = serial
        self.x, self.y, self.w, self.h = x, y, w, h
        self.width, self.height = width, height
        self.rotation = rotation
        self.rgb = rgb

    def png(self):
        return picture(self.w, self.h, self.rgb)


class Screen:
    """The copy, its counters and the condition the pages wait on."""

    def __init__(self):
        self.cond = threading.Condition()
        self.width = 0
        self.height = 0
        self.rotation = 0
        self.rgb = bytearray()
        self.serial = 0               # counts the parts taken
        self.whole_from = 1           # a page holding less needs the whole screen
        self.parts = collections.deque(maxlen=KEEP)   # (serial, x, y, w, h)
        self.typing = False           # a text field takes typed text
        self.note = 0                 # counts the news that are no picture

    # --- from KOReader -------------------------------------------------------

    def part(self, x, y, w, h, width, height, rotation, rgb):
        """Lay one refreshed part into the copy; BadPart when it cannot fit."""
        if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE
                and width * height <= MAX_PIXELS and 0 <= rotation <= 3):
            raise BadPart("screen")
        if not (w >= 1 and h >= 1 and x >= 0 and y >= 0
                and x + w <= width and y + h <= height
                and len(rgb) == w * h * 3):
            raise BadPart("part")
        with self.cond:
            if (width, height, rotation) != (self.width, self.height, self.rotation):
                self.width, self.height, self.rotation = width, height, rotation
                self.rgb = bytearray(b"\xff") * (width * height * 3)
                self.parts.clear()
                self.whole_from = self.serial + 1
            row = w * 3
            if w == width:
                self.rgb[y * row:(y + h) * row] = rgb
            else:
                view = memoryview(rgb)
                line = width * 3
                for index in range(h):
                    at = (y + index) * line + x * 3
                    self.rgb[at:at + row] = view[index * row:(index + 1) * row]
            self.serial += 1
            self.parts.append((self.serial, x, y, w, h))
            self.cond.notify_all()

    def clear(self):
        """KOReader is gone: there is no screen."""
        with self.cond:
            self.width = self.height = self.rotation = 0
            self.rgb = bytearray()
            self.parts.clear()
            self.serial += 1
            self.whole_from = self.serial + 1
            self.typing = False
            self.note += 1
            self.cond.notify_all()

    def set_typing(self, on):
        with self.cond:
            if self.typing != bool(on):
                self.typing = bool(on)
                self.note += 1
                self.cond.notify_all()

    def tell(self):
        """Something besides the picture changed: wake the pages."""
        with self.cond:
            self.note += 1
            self.cond.notify_all()

    # --- for a page ----------------------------------------------------------

    def size(self):
        with self.cond:
            return self.width, self.height

    def newer_than(self, have):
        """Call with the condition held: is there a picture a page holding
        `have` has not seen?"""
        return self.width > 0 and have < self.serial

    def cut(self, have):
        """What a page that holds `have` lacks, or None when it lacks
        nothing or there is no screen."""
        with self.cond:
            if self.width == 0 or have >= self.serial:
                return None
            x0, y0, x1, y1 = 0, 0, self.width, self.height
            known = self.parts and self.parts[0][0] <= have + 1
            if have >= self.whole_from and known:
                boxes = [p for p in self.parts if p[0] > have]
                x0 = min(p[1] for p in boxes)
                y0 = min(p[2] for p in boxes)
                x1 = max(p[1] + p[3] for p in boxes)
                y1 = max(p[2] + p[4] for p in boxes)
            w, h = x1 - x0, y1 - y0
            line = self.width * 3
            if w == self.width:
                rgb = bytes(self.rgb[y0 * line:y1 * line])
            else:
                view = memoryview(self.rgb)
                rgb = b"".join(view[y * line + x0 * 3:y * line + x1 * 3]
                               for y in range(y0, y1))
            return Cut(self.serial, x0, y0, w, h, self.width, self.height,
                       self.rotation, rgb)
