# rooms/hub2/app/files/multipart.py — a small streaming reader of a
# multipart/form-data body, for the upload form that works without
# a script (one file and a few short fields).
#
# The body arrives as the request's 64 KB chunks; parts() yields one Part
# per form part in order: its field name, its file name (None for a plain
# field) and `data`, an iterator over its bytes that must be read (or
# skipped with drain()) before the next part. A plain field is capped at
# 4 KB, a part's headers at 8 KB, the parts at 20; anything malformed
# raises Malformed. The boundary comes from the Content-Type header and is
# checked against the boundary characters of the multipart form format.
# Nothing here touches a path: the caller hands a file part's bytes to
# documents.receive.

import re

FIELD_MAX = 4096
HEADERS_MAX = 8192
PARTS_MAX = 20

_BOUNDARY = re.compile(r"[0-9A-Za-z'()+_,./:=? -]{1,70}")
_PARAM = re.compile(r';\s*([A-Za-z*]+)="((?:[^"\\]|\\.)*)"')


class Malformed(ValueError):
    """The body is not the multipart form it claims to be."""


def boundary_of(content_type):
    """The boundary of a `multipart/form-data; boundary=...` header, or
    Malformed."""
    found = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type or "")
    if found is None:
        raise Malformed("boundary")
    value = found.group(1) or found.group(2)
    if not _BOUNDARY.fullmatch(value) or value.endswith(" "):
        raise Malformed("boundary")
    return value.encode("ascii")


class Part:
    def __init__(self, reader, name, filename):
        self._reader = reader
        self.name = name
        self.filename = filename
        self.data = reader._data()

    def drain(self):
        for _chunk in self.data:
            pass

    def text(self):
        """A plain field's value as text (at most FIELD_MAX bytes)."""
        value = b""
        for chunk in self.data:
            value += chunk
            if len(value) > FIELD_MAX:
                raise Malformed("field")
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            raise Malformed("field") from None


class _Reader:
    def __init__(self, chunks, boundary):
        self._it = iter(chunks)
        self._buf = b"\r\n"          # so the first boundary reads as a delimiter
        self._delim = b"\r\n--" + boundary
        self.finished = False

    def _more(self):
        try:
            self._buf += next(self._it)
            return True
        except StopIteration:
            return False

    def _need(self, size):
        while len(self._buf) < size:
            if not self._more():
                raise Malformed("short")

    def skip_preamble(self):
        while True:
            at = self._buf.find(self._delim)
            if at >= 0:
                self._buf = self._buf[at + len(self._delim):]
                return self._after_delimiter()
            self._buf = self._buf[-len(self._delim):]
            if len(self._buf) > HEADERS_MAX or not self._more():
                raise Malformed("preamble")

    def _after_delimiter(self):
        """True when another part follows, False at the closing one."""
        self._need(2)
        mark, self._buf = self._buf[:2], self._buf[2:]
        if mark == b"--":
            self.finished = True
            return False
        if mark != b"\r\n":
            raise Malformed("delimiter")
        return True

    def headers(self):
        while True:
            at = self._buf.find(b"\r\n\r\n")
            if at >= 0:
                head, self._buf = self._buf[:at], self._buf[at + 4:]
                break
            if len(self._buf) > HEADERS_MAX or not self._more():
                raise Malformed("headers")
        try:
            text = head.decode("utf-8")
        except UnicodeDecodeError:
            raise Malformed("headers") from None
        found = {}
        for line in text.split("\r\n"):
            key, colon, value = line.partition(":")
            if colon:
                found[key.strip().lower()] = value.strip()
        return found

    def _data(self):
        size = len(self._delim)
        while True:
            at = self._buf.find(self._delim)
            if at >= 0:
                chunk, self._buf = self._buf[:at], self._buf[at + size:]
                if chunk:
                    yield chunk
                self._next = self._after_delimiter()
                return
            if len(self._buf) > size:
                chunk = self._buf[:-size]
                self._buf = self._buf[-size:]
                yield chunk
            if not self._more():
                raise Malformed("unterminated")


def _disposition(value):
    if not value.lower().startswith("form-data"):
        raise Malformed("disposition")
    params = {key.lower(): raw.replace('\\"', '"')
              for key, raw in _PARAM.findall(value)}
    if "name" not in params:
        raise Malformed("disposition")
    return params["name"], params.get("filename")


def parts(chunks, boundary):
    """The parts of the body, in order (see the module comment)."""
    reader = _Reader(chunks, boundary)
    more = reader.skip_preamble()
    count = 0
    while more:
        count += 1
        if count > PARTS_MAX:
            raise Malformed("parts")
        headers = reader.headers()
        name, filename = _disposition(headers.get("content-disposition", ""))
        reader._next = None
        part = Part(reader, name, filename)
        yield part
        if reader._next is None:          # the caller left it unread
            part.drain()
        more = reader._next
