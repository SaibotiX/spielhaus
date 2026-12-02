# rooms/vlc/app/core/ranges.py — a file's bytes for the page's player, as the
# film or the song lies in the library (a film VLC converts goes another
# way: engine/session.py).
#
# A browser plays a song or a film while it is still arriving and jumps
# about in it, so it asks for parts ("Range: bytes=1000-"): the whole file
# is 200, a part is 206 with the place it has in the file, and a part that
# lies beyond the file's end is 416. A file can be gigabytes long, so it is
# never read into memory: it is sent in chunks straight from the file. Only
# a few files are sent at a time, so that a browser gone wrong cannot hold
# every thread of the room.

import re
import threading

from core.web import HttpError, Response

CHUNK = 64 * 1024
_RANGE = re.compile(r"bytes=(\d{0,18})-(\d{0,18})")


class Beyond(Exception):
    """The part asked for lies beyond the file's end."""


def span(header, size):
    """(first byte, how many) of the part a Range header asks for, or None
    for the whole file: no header, or one this room does not take (several
    parts at once), which a server may answer with everything."""
    found = _RANGE.fullmatch((header or "").strip())
    if found is None:
        return None
    first, last = found.groups()
    if not first and not last:
        return None
    if not first:                            # "-500": the last 500 bytes
        count = min(int(last), size)
        if count == 0:
            raise Beyond()
        return size - count, count
    start = int(first)
    if start >= size:
        raise Beyond()
    end = min(int(last), size - 1) if last else size - 1
    if end < start:
        return None
    return start, end - start + 1


class _Stream:
    """`count` bytes of an open file from `start`, chunk by chunk; close()
    shuts the file and gives the place back, once."""

    def __init__(self, handle, start, count, release):
        self._handle = handle
        self._start = start
        self._count = count
        self._release = release

    def __iter__(self):
        self._handle.seek(self._start)
        left = self._count
        while left > 0:
            data = self._handle.read(min(CHUNK, left))
            if not data:
                return                       # the file got shorter meanwhile
            left -= len(data)
            yield data

    def close(self):
        if self._handle is not None:
            self._handle.close()
            self._handle = None
            self._release()


class Sender:
    """Sends files to players, at most `at_a_time` of them at once. The
    three refusals are told in the words of whoever sends: `busy` (every
    place is taken), `gone` ((code, sentence): there is no such file any
    more) and `beyond` (the part asked for lies behind the file's end)."""

    def __init__(self, at_a_time, busy, gone, beyond):
        self._places = threading.BoundedSemaphore(at_a_time)
        self._busy = busy
        self._gone = gone
        self._beyond = beyond

    def answer(self, open_file, range_header):
        """The Response for one file, whole or in part. open_file() answers
        (the file opened for reading, its size, what kind of file the
        browser is told it is) or None; it is called only once a place is
        free, so a refused request opens nothing."""
        if not self._places.acquire(blocking=False):
            raise HttpError(503, "busy", self._busy)
        try:
            found = open_file()
            if found is None:
                raise HttpError(404, self._gone[0], self._gone[1])
            handle, size, kind = found
            headers = [("Content-Type", kind), ("Accept-Ranges", "bytes"),
                       ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")]
            try:
                part = span(range_header, size)
            except Beyond:
                handle.close()
                raise HttpError(416, "beyond", self._beyond,
                                headers=[("Content-Range", "bytes */%d" % size)])
        except BaseException:
            self._places.release()
            raise
        status, (start, count) = (200, (0, size)) if part is None else (206, part)
        if part is not None:
            headers.append(("Content-Range", "bytes %d-%d/%d" % (start, start + count - 1, size)))
        return Response(status, headers=headers, length=count,
                        stream=_Stream(handle, start, count, self._places.release))
