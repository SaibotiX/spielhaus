# rooms/vlc/app/matroska/ebml.py — the elements a Matroska file is made of.
#
# Such a file is a tree of elements: a number that says what it is (1 to 4
# bytes), a size (1 to 8 bytes; all ones means "not known yet", which a
# stream written on the fly uses for its outermost parts), then that many
# bytes, which are a value or further elements. This module reads numbers,
# sizes and values, walks the elements of a piece of memory, and reads the
# heads of elements straight from a file without reading what lies between
# them.
#
# Everything it reads may be hostile: a film of the library came from the
# internet. So every length is checked against what is really there, a value
# is never longer than its cap, and whatever does not fit is Bad, never a
# guess. Nothing here follows a path: a file is read through a descriptor
# the caller opened.

import os
import struct

# the elements the room looks at (Matroska's own numbers)
EBML = 0x1A45DFA3
DOCTYPE = 0x4282
SEGMENT = 0x18538067
SEEKHEAD, SEEK, SEEK_ID, SEEK_POSITION = 0x114D9B74, 0x4DBB, 0x53AB, 0x53AC
INFO, TIMESTAMP_SCALE, DURATION = 0x1549A966, 0x2AD7B1, 0x4489
TRACKS, TRACK_ENTRY = 0x1654AE6B, 0xAE
TRACK_NUMBER, TRACK_TYPE, TRACK_NAME, TRACK_LANGUAGE, TRACK_LANGUAGE_BCP47 = 0xD7, 0x83, 0x536E, 0x22B59C, 0x22B59D
FLAG_DEFAULT, FLAG_FORCED, CODEC_ID, CODEC_PRIVATE, DEFAULT_DURATION = 0x88, 0x55AA, 0x86, 0x63A2, 0x23E383
VIDEO, PIXEL_WIDTH, PIXEL_HEIGHT = 0xE0, 0xB0, 0xBA
DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_UNIT = 0x54B0, 0x54BA, 0x54B2
AUDIO, SAMPLING_FREQUENCY, CHANNELS = 0xE1, 0xB5, 0x9F
CONTENT_ENCODINGS, CONTENT_ENCODING, CONTENT_COMPRESSION = 0x6D80, 0x6240, 0x5034
CONTENT_COMP_ALGO, CONTENT_COMP_SETTINGS, CONTENT_ENCRYPTION = 0x4254, 0x4255, 0x5035
CUES, CUE_POINT, CUE_TIME, CUE_TRACK_POSITIONS, CUE_TRACK, CUE_CLUSTER_POSITION = 0x1C53BB6B, 0xBB, 0xB3, 0xB7, 0xF7, 0xF1
CLUSTER, CLUSTER_TIMESTAMP, SIMPLE_BLOCK = 0x1F43B675, 0xE7, 0xA3
BLOCK_GROUP, BLOCK, BLOCK_DURATION, REFERENCE_BLOCK = 0xA0, 0xA1, 0x9B, 0xFB
CHAPTERS, EDITION_ENTRY, CHAPTER_ATOM, CHAPTER_TIME_START = 0x1043A770, 0x45B9, 0xB6, 0x91
CHAPTER_FLAG_HIDDEN, CHAPTER_DISPLAY, CHAP_STRING = 0x98, 0x80, 0x85
ATTACHMENTS, TAGS, VOID = 0x1941A469, 0x1254C367, 0xEC
# what can follow a part whose size is not known: only these end it
TOP_LEVEL = frozenset((SEEKHEAD, INFO, TRACKS, CUES, CLUSTER, CHAPTERS, ATTACHMENTS, TAGS))

HEAD_MAX = 12                # the longest head: 4 bytes of number, 8 of size
TEXT_MAX = 400               # characters of a name that are kept


class Bad(Exception):
    """This is no Matroska, or it says something that cannot be true."""


def number(buf, pos):
    """(an element's number, how many bytes it took) at `pos` of `buf`."""
    if pos >= len(buf):
        raise Bad("cut off")
    first = buf[pos]
    length = 9 - first.bit_length()
    if first == 0 or length > 4:
        raise Bad("element number")
    if pos + length > len(buf):
        raise Bad("cut off")
    return int.from_bytes(buf[pos:pos + length], "big"), length


def size(buf, pos):
    """(an element's size, or None when it is not known; how many bytes the
    size took) at `pos` of `buf`."""
    if pos >= len(buf):
        raise Bad("cut off")
    first = buf[pos]
    length = 9 - first.bit_length()
    if first == 0:
        raise Bad("element size")
    if pos + length > len(buf):
        raise Bad("cut off")
    value = int.from_bytes(buf[pos:pos + length], "big") & ((1 << (7 * length)) - 1)
    return (None if value == (1 << (7 * length)) - 1 else value), length


def head(buf, pos):
    """(number, size or None, bytes the head took) of the element at `pos`."""
    ident, taken = number(buf, pos)
    length, more = size(buf, pos + taken)
    return ident, length, taken + more


def children(buf, start=0, end=None):
    """Every element between `start` and `end` of `buf`, one after the
    other: (number, where its content begins, where it ends). One that
    reaches beyond `end`, or whose size is not known, is Bad: inside a part
    that is held in memory every size is known."""
    end = len(buf) if end is None else end
    pos = start
    while pos < end:
        ident, length, taken = head(buf, pos)
        begin = pos + taken
        if length is None or begin + length > end:
            raise Bad("element beyond its parent")
        yield ident, begin, begin + length
        pos = begin + length


def uint(buf, start, end):
    if end - start > 8:
        raise Bad("number too long")
    return int.from_bytes(buf[start:end], "big")


def real(buf, start, end):
    if end - start == 4:
        return struct.unpack(">f", buf[start:end])[0]
    if end - start == 8:
        return struct.unpack(">d", buf[start:end])[0]
    if end == start:
        return 0.0
    raise Bad("float size")


def text(buf, start, end):
    """A name as one line that can be shown (a track's, a chapter's)."""
    raw = bytes(buf[start:min(end, start + 4 * TEXT_MAX)]).split(b"\0", 1)[0]
    value = raw.decode("utf-8", "replace")
    value = "".join(char if char.isprintable() else " " for char in value)
    return " ".join(value.split())[:TEXT_MAX]


class File:
    """A file of the library, read in pieces through a descriptor that is
    already open. It never reads ahead: a walk over the heads of a film's
    elements touches a few bytes of every megabyte."""

    def __init__(self, handle, length):
        self._fd = handle.fileno()
        self.length = length
        try:
            os.posix_fadvise(self._fd, 0, 0, os.POSIX_FADV_RANDOM)
        except (OSError, AttributeError):
            pass

    def read(self, pos, count):
        """Up to `count` bytes from `pos` (fewer at the file's end)."""
        if pos < 0 or count < 0:
            raise Bad("place outside the file")
        return os.pread(self._fd, count, pos)

    def exactly(self, pos, count, most):
        """`count` bytes from `pos`; Bad when that is more than `most` or
        the file ends before."""
        if count > most:
            raise Bad("element larger than the room reads")
        data = self.read(pos, count)
        if len(data) != count:
            raise Bad("cut off")
        return data

    def head(self, pos):
        """(number, size or None, where the content begins) of the element
        at `pos`, or None at the file's end."""
        data = self.read(pos, HEAD_MAX)
        if not data:
            return None
        ident, length, taken = head(data, 0)
        return ident, length, pos + taken
