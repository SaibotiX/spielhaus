# rooms/anki/app/bridge/frames.py — one message of the talk between the
# room's program and the engine: four bytes with the length, then that many
# bytes of JSON. Both sides use this file (the room's program imports it as
# bridge.frames, the engine as frames), so the two can never disagree about
# the shape. Standard library only.
#
# The talk runs over a socket pair that the room's program makes before it
# starts the engine; nothing else can open it. Bytes that are no text (a
# call of one of Anki's own pages) travel as base64 inside the JSON.

import json
import struct

MAX_FRAME = 128 * 1024 * 1024        # the largest message either side takes


class Closed(Exception):
    """The other side is gone."""


def _exactly(sock, count):
    parts = []
    while count:
        chunk = sock.recv(min(count, 1 << 20))
        if not chunk:
            raise Closed()
        parts.append(chunk)
        count -= len(chunk)
    return b"".join(parts)


def receive(sock):
    """The next message as a dict; Closed when the other side went away or
    sent what is no message."""
    try:
        (length,) = struct.unpack(">I", _exactly(sock, 4))
        if length > MAX_FRAME:
            raise Closed()
        value = json.loads(_exactly(sock, length).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        raise Closed()
    if not isinstance(value, dict):
        raise Closed()
    return value


def send(sock, lock, message):
    """Send one message; `lock` keeps two threads' messages apart."""
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_FRAME:
        raise ValueError("message too large")
    try:
        with lock:
            sock.sendall(struct.pack(">I", len(data)) + data)
    except OSError:
        raise Closed()
