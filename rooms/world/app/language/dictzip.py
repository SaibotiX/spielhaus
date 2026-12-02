# rooms/world/app/language/dictzip.py — the zlib side of the StarDict reader:
# reads a .dict.dz file (dictzip: a gzip file whose header lists its chunks,
# so that any part can be unpacked without the rest) chunk by chunk. Carries
# over the dictzip part of yomu/stardict.lua of the Yomu plugin
# (reader-for-japanese): parseChunkTable, rawInflate and the chunk loop of
# StarDict:readRaw.
#
# A .dz file comes from outside. Every number read from its header is checked
# against the file's size before it is used, one chunk never unpacks to more
# than the chunk length the header names (at most 65535 bytes), and at most
# CACHED_CHUNKS + 1 unpacked chunks are kept. Where the Lua returns what it
# could unpack of a damaged file, this raises InflateError. The file is read
# piece by piece at the offsets asked for; it is never in memory as a whole.

import struct
import zlib

# How many unpacked chunks stay in memory before all of them are dropped.
CACHED_CHUNKS = 64

# The longest file name or comment a gzip header is read for.
_MAX_NAME = 4096


class InflateError(Exception):
    """Packed data that cannot be unpacked: damaged, cut off or not what its header says."""


def _u16(data, at):
    return data[at] + data[at + 1] * 256


class Dictzip:
    """The chunk table of a dictzip file. `read(offset, size)` gives bytes of
    the file (fewer when it ends before), `size` is the file's length."""

    __slots__ = ("_read", "_chunk_length", "_sizes", "_starts", "_cache")

    def __init__(self, read, size):
        head = read(0, 12)
        if size < 18 or len(head) < 12 or head[:3] != b"\x1f\x8b\x08":
            raise InflateError("not a gzip file")
        flags = head[3]
        if not flags & 4:
            raise InflateError("a gzip file without dictzip's chunk table")
        extra = read(12, _u16(head, 10))
        if len(extra) != _u16(head, 10):
            raise InflateError("the gzip header is cut off")
        chunk_length, sizes = None, None
        at = 0
        while at + 4 <= len(extra):
            if extra[at:at + 2] == b"RA":
                # version (2 bytes), chunk length, chunk count, then one size per chunk
                if at + 10 > len(extra):
                    raise InflateError("the chunk table is cut off")
                chunk_length = _u16(extra, at + 6)
                count = _u16(extra, at + 8)
                if at + 10 + 2 * count > len(extra):
                    raise InflateError("the chunk table is cut off")
                sizes = struct.unpack("<%dH" % count, extra[at + 10:at + 10 + 2 * count])
            at += 4 + _u16(extra, at + 2)
        if sizes is None:
            raise InflateError("a gzip file without dictzip's chunk table")
        if chunk_length == 0:
            raise InflateError("the chunk table names chunks of no length")
        at = 12 + len(extra)
        for flag in (8, 16):  # the file's name, a comment: each ends at a NUL
            if flags & flag:
                end = read(at, _MAX_NAME).find(b"\0")
                if end < 0:
                    raise InflateError("the gzip header is cut off")
                at += end + 1
        if flags & 2:  # the header's checksum
            at += 2
        starts = []
        for packed in sizes:
            starts.append(at)
            at += packed
        if at > size:
            raise InflateError("the file ends before its last chunk does")
        self._read = read
        self._chunk_length = chunk_length
        self._sizes = sizes
        self._starts = starts
        self._cache = {}

    def _chunk(self, number):
        data = self._cache.get(number)
        if data is None:
            packed = self._read(self._starts[number], self._sizes[number])
            try:
                # A chunk is a piece of raw deflate data that starts at a full
                # flush, so it unpacks on its own; the length limit keeps a
                # chunk that claims more than its share from filling memory.
                data = zlib.decompressobj(-15).decompress(packed, self._chunk_length)
            except zlib.error:
                raise InflateError("a chunk cannot be unpacked") from None
            if len(self._cache) > CACHED_CHUNKS:
                self._cache = {}
            self._cache[number] = data
        return data

    def read(self, offset, size):
        """`size` unpacked bytes from `offset`; InflateError when the file does not hold them."""
        if offset < 0 or size < 0:
            raise ValueError("a negative offset or size")
        if size == 0:
            return b""
        first = offset // self._chunk_length
        last = (offset + size - 1) // self._chunk_length
        if last >= len(self._sizes):
            raise InflateError("past the end of the packed data")
        start = offset - first * self._chunk_length
        data = b"".join(self._chunk(number) for number in range(first, last + 1))
        data = data[start:start + size]
        if len(data) != size:
            raise InflateError("a chunk unpacks to less than the header says")
        return data
