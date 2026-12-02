# rooms/koreader/app/reader/ws.py — the WebSocket protocol (RFC 6455), as
# much as the reader's page needs (the AI room's ws.py, copied): the
# handshake's accept key, frames in both directions, fragmented messages,
# ping and pong, and the closing handshake. A frame from the browser must be
# masked; a message from it (all its fragments together) is at most 64 KB,
# else the connection is closed with 1009; a protocol error closes it with
# 1002, text that is not UTF-8 with 1007. Frames the server sends are not
# masked and may be large (a part of the screen as a picture); encode_frame
# can mask too, for a client that plays the browser.

import base64
import hashlib
import os
import struct
import threading

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 64 * 1024
OP_CONT, OP_TEXT, OP_BINARY = 0x0, 0x1, 0x2
OP_CLOSE, OP_PING, OP_PONG = 0x8, 0x9, 0xA
DATA_OPS = (OP_TEXT, OP_BINARY)
CONTROL_OPS = (OP_CLOSE, OP_PING, OP_PONG)


class ProtocolError(Exception):
    """The peer broke the protocol; `code` is the close code to send."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Closed(Exception):
    """The connection ended (EOF or a close frame already handled)."""


def accept_key(key):
    """Sec-WebSocket-Accept for a Sec-WebSocket-Key."""
    digest = hashlib.sha1((key.strip() + GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def valid_key(key):
    """A Sec-WebSocket-Key is base64 of 16 bytes."""
    try:
        return len(base64.b64decode(key or "", validate=True)) == 16
    except (ValueError, TypeError):
        return False


def apply_mask(payload, mask):
    if not payload:
        return b""
    whole = (mask * (len(payload) // 4 + 1))[:len(payload)]
    return (int.from_bytes(payload, "big") ^ int.from_bytes(whole, "big")).to_bytes(
        len(payload), "big")


def encode_frame(opcode, payload=b"", fin=True, mask=None):
    """One frame; `mask` (4 bytes, or True for a random one) masks it."""
    if mask is True:
        mask = os.urandom(4)
    head = bytes([(0x80 if fin else 0) | opcode])
    flag = 0x80 if mask else 0
    size = len(payload)
    if size < 126:
        head += bytes([flag | size])
    elif size < 65536:
        head += bytes([flag | 126]) + struct.pack("!H", size)
    else:
        head += bytes([flag | 127]) + struct.pack("!Q", size)
    if mask:
        return head + mask + apply_mask(payload, mask)
    return head + payload


def read_exact(rfile, count):
    data = b""
    while len(data) < count:
        chunk = rfile.read(count - len(data))
        if not chunk:
            raise Closed()
        data += chunk
    return data


def read_frame(rfile, limit=MAX_MESSAGE, require_mask=True):
    """(fin, opcode, payload) of the next frame."""
    first, second = read_exact(rfile, 2)
    fin, opcode = bool(first & 0x80), first & 0x0F
    if first & 0x70:
        raise ProtocolError(1002)                 # no extension was agreed
    masked, size = bool(second & 0x80), second & 0x7F
    if require_mask and not masked:
        raise ProtocolError(1002)
    if opcode in CONTROL_OPS and (size > 125 or not fin):
        raise ProtocolError(1002)
    if opcode not in DATA_OPS + CONTROL_OPS + (OP_CONT,):
        raise ProtocolError(1002)
    if size == 126:
        size = struct.unpack("!H", read_exact(rfile, 2))[0]
    elif size == 127:
        size = struct.unpack("!Q", read_exact(rfile, 8))[0]
    if size > limit:
        raise ProtocolError(1009)
    mask = read_exact(rfile, 4) if masked else None
    payload = read_exact(rfile, size)
    return fin, opcode, apply_mask(payload, mask) if mask else payload


class Connection:
    """One WebSocket over a request's socket. receive() is called by one
    thread; the send methods may be called by any thread (one lock)."""

    def __init__(self, rfile, sendall, limit=MAX_MESSAGE, require_mask=True,
                 mask_outgoing=False):
        self.rfile = rfile
        self._sendall = sendall
        self.limit = limit
        self.require_mask = require_mask
        self.mask_outgoing = mask_outgoing
        self._lock = threading.Lock()
        self.closed = False
        self.on_frame = None          # called on every frame (liveness)

    def _send(self, opcode, payload):
        frame = encode_frame(opcode, payload, mask=True if self.mask_outgoing else None)
        with self._lock:
            if self.closed and opcode != OP_CLOSE:
                raise Closed()
            self._sendall(frame)

    def send_text(self, text):
        self._send(OP_TEXT, text.encode("utf-8"))

    def send_binary(self, data):
        self._send(OP_BINARY, bytes(data))

    def ping(self, payload=b""):
        self._send(OP_PING, payload)

    def close(self, code=1000):
        """Send a close frame once; never raises."""
        with self._lock:
            if self.closed:
                return
            self.closed = True
            try:
                frame = encode_frame(OP_CLOSE, struct.pack("!H", code),
                                     mask=True if self.mask_outgoing else None)
                self._sendall(frame)
            except OSError:
                pass

    def receive(self):
        """The next message: ("text", str) or ("binary", bytes); pings are
        answered and pongs skipped on the way. Raises Closed when the peer
        closes (the close is answered) and ProtocolError on a violation."""
        parts, kind, size = [], None, 0
        while True:
            fin, opcode, payload = read_frame(self.rfile, self.limit,
                                              self.require_mask)
            if self.on_frame is not None:
                self.on_frame()
            if opcode == OP_PING:
                self._send(OP_PONG, payload)
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1000
                self.close(code if code in (1000, 1001) else 1000)
                raise Closed()
            if opcode == OP_CONT:
                if kind is None:
                    raise ProtocolError(1002)
            else:
                if kind is not None:
                    raise ProtocolError(1002)
                kind = opcode
            size += len(payload)
            if size > self.limit:
                raise ProtocolError(1009)
            parts.append(payload)
            if fin:
                data = b"".join(parts)
                if kind == OP_TEXT:
                    try:
                        return "text", data.decode("utf-8")
                    except UnicodeDecodeError:
                        raise ProtocolError(1007)
                return "binary", data
