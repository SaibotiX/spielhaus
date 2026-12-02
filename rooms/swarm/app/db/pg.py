# rooms/swarm/app/db/pg.py — a small client for Postgres, standard library
# only: the room's own program talks to the index's database through it.
#
# It speaks the server's own protocol (version 3) over the socket file that
# the database keeps in the room's socket folder; the database listens on no
# network port at all. The login is SCRAM-SHA-256 with SWARM_DB_PASSWORD.
#
# What it can do, and nothing more:
#   query(sql, params)    one statement; every value travels beside the
#                         statement as a parameter ($1, $2, ...), never
#                         inside its text
#   script(sql)           several statements without values (the room's own
#                         tables are made with it)
#   stream(sql, params)   one statement whose answer is too long to hold:
#                         rows come in batches from a cursor
# Values come back as Python values by the column's type: numbers, booleans,
# bytes, text, and JSON already read. A statement the server refuses raises
# PgError with the server's five-letter code (never its message, which can
# repeat a value); a lost or unreachable server raises PgGone. One Conn
# serves one thread at a time; Pool lends connections to threads.

import base64
import contextlib
import hashlib
import hmac
import json
import os
import queue
import secrets
import socket
import struct

_TEXT_OIDS = (25, 1043, 19, 18, 1042)
_INT_OIDS = (20, 21, 23, 26)
_FLOAT_OIDS = (700, 701, 1700)
_JSON_OIDS = (114, 3802)
MAX_MESSAGE = 256 * 1024 * 1024      # no answer of this room is larger


class PgError(Exception):
    """The server refused a statement. `code` is its SQLSTATE."""

    def __init__(self, fields):
        self.code = fields.get("C", "")
        self.severity = fields.get("S", "")
        super().__init__(self.code)


class PgGone(Exception):
    """No connection: the socket is missing, closed or silent."""


class Result:
    """What a statement answered."""

    def __init__(self, columns, rows, tag):
        self.columns = columns        # names
        self.rows = rows              # tuples
        self.tag = tag                # e.g. "INSERT 0 3"

    def one(self):
        """The first row, or None."""
        return self.rows[0] if self.rows else None

    def value(self, default=None):
        """The first column of the first row."""
        return self.rows[0][0] if self.rows else default

    def count(self):
        """How many rows the command touched (0 when it does not say)."""
        last = self.tag.rsplit(" ", 1)[-1] if self.tag else ""
        return int(last) if last.isdigit() else 0


def _text_param(value):
    """A Python value as the text Postgres reads for a parameter."""
    if value is None:
        return None
    if value is True:
        return b"true"
    if value is False:
        return b"false"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return b"\\x" + bytes(value).hex().encode("ascii")
    if isinstance(value, (int, float)):
        return repr(value).encode("ascii")
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("a zero byte in a text value")
        return value.encode("utf-8")
    raise TypeError("no such parameter type: %s" % type(value).__name__)


def _decoder(oid):
    if oid in _INT_OIDS:
        return int
    if oid in _FLOAT_OIDS:
        return float
    if oid == 16:
        return lambda text: text == "t"
    if oid == 17:
        return lambda text: bytes.fromhex(text[2:]) if text.startswith("\\x") else text.encode("latin-1")
    if oid in _JSON_OIDS:
        return json.loads
    return None                       # text and everything else: as text


def _fields(payload):
    """The fields of an error or notice message: {letter: text}."""
    found = {}
    for part in payload.split(b"\x00"):
        if part:
            found[chr(part[0])] = part[1:].decode("utf-8", "replace")
    return found


def _cstring(data, at):
    end = data.index(b"\x00", at)
    return data[at:end], end + 1


class Conn:
    """One connection to one database."""

    def __init__(self, socket_dir, user, password, database, port=5432, timeout=60.0):
        self._where = (socket_dir, user, password, database, port)
        self._timeout = timeout
        self._sock = None
        self._buffer = b""
        self.database = database

    # --- the wire ---------------------------------------------------------------
    def _send(self, kind, payload=b""):
        try:
            self._sock.sendall(kind + struct.pack("!I", len(payload) + 4) + payload)
        except (OSError, AttributeError):
            self.close()
            raise PgGone()

    def _read(self, count):
        while len(self._buffer) < count:
            try:
                chunk = self._sock.recv(max(65536, count - len(self._buffer)))
            except (OSError, AttributeError):
                self.close()
                raise PgGone()
            if not chunk:
                self.close()
                raise PgGone()
            self._buffer += chunk
        data, self._buffer = self._buffer[:count], self._buffer[count:]
        return data

    def _recv(self):
        head = self._read(5)
        length = struct.unpack("!I", head[1:])[0]
        if length < 4 or length > MAX_MESSAGE:
            self.close()
            raise PgGone()
        return head[:1], self._read(length - 4)

    # --- connecting ---------------------------------------------------------------
    def connect(self):
        socket_dir, user, password, database, port = self._where
        self.close()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self._timeout)
        try:
            sock.connect(os.path.join(socket_dir, ".s.PGSQL.%d" % port))
        except OSError:
            sock.close()
            raise PgGone()
        self._sock, self._buffer = sock, b""
        body = struct.pack("!I", 196608)
        for name, value in (("user", user), ("database", database), ("client_encoding", "UTF8"),
                            ("application_name", "swarm")):
            body += name.encode() + b"\x00" + value.encode() + b"\x00"
        body += b"\x00"
        try:
            sock.sendall(struct.pack("!I", len(body) + 4) + body)
        except OSError:
            self.close()
            raise PgGone()
        self._login(user, password)
        while True:
            kind, payload = self._recv()
            if kind == b"Z":
                return self
            if kind == b"E":
                self.close()
                raise PgError(_fields(payload))

    def _login(self, user, password):
        scram = None
        while True:
            kind, payload = self._recv()
            if kind == b"E":
                self.close()
                raise PgError(_fields(payload))
            if kind != b"R":
                self.close()
                raise PgGone()
            code = struct.unpack("!I", payload[:4])[0]
            if code == 0:
                return
            if code == 3:                                     # the password as it is (a socket file only)
                self._send(b"p", password.encode("utf-8") + b"\x00")
            elif code == 10:
                if b"SCRAM-SHA-256" not in payload[4:].split(b"\x00"):
                    self.close()
                    raise PgGone()
                scram = _Scram(password)
                first = scram.first()
                self._send(b"p", b"SCRAM-SHA-256\x00" + struct.pack("!I", len(first)) + first)
            elif code == 11 and scram is not None:
                self._send(b"p", scram.final(payload[4:]))
            elif code == 12 and scram is not None:
                if not scram.verify(payload[4:]):
                    self.close()
                    raise PgGone()
            else:
                self.close()
                raise PgGone()

    def close(self):
        sock, self._sock, self._buffer = self._sock, None, b""
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.sendall(b"X" + struct.pack("!I", 4))
            with contextlib.suppress(OSError):
                sock.close()

    def is_open(self):
        return self._sock is not None

    def set_timeout(self, seconds):
        self._timeout = seconds
        if self._sock is not None:
            self._sock.settimeout(seconds)

    # --- statements ---------------------------------------------------------------
    def _ensure(self):
        if self._sock is None:
            self.connect()

    @staticmethod
    def _columns(payload):
        count = struct.unpack("!H", payload[:2])[0]
        names, decoders, at = [], [], 2
        for _ in range(count):
            name, at = _cstring(payload, at)
            oid = struct.unpack("!I", payload[at + 6:at + 10])[0]
            at += 18
            names.append(name.decode("utf-8", "replace"))
            decoders.append(_decoder(oid))
        return names, decoders

    @staticmethod
    def _row(payload, decoders):
        count = struct.unpack("!H", payload[:2])[0]
        values, at = [], 2
        for index in range(count):
            length = struct.unpack("!i", payload[at:at + 4])[0]
            at += 4
            if length < 0:
                values.append(None)
                continue
            text = payload[at:at + length].decode("utf-8", "replace")
            at += length
            decode = decoders[index] if index < len(decoders) else None
            values.append(decode(text) if decode else text)
        return tuple(values)

    def _bind(self, sql, params):
        """Parse, Bind and Describe one statement with its values."""
        values = [_text_param(value) for value in params]
        parse = b"\x00" + sql.encode("utf-8") + b"\x00" + struct.pack("!H", 0)
        bind = b"\x00\x00" + struct.pack("!H", 0) + struct.pack("!H", len(values))
        for value in values:
            bind += struct.pack("!i", -1) if value is None else struct.pack("!i", len(value)) + value
        bind += struct.pack("!H", 0)
        self._send(b"P", parse)
        self._send(b"B", bind)
        self._send(b"D", b"P\x00")

    def _until_ready(self):
        """Read to the end of the round; the first refusal is raised after it."""
        columns, decoders, rows, tag, error = [], [], [], "", None
        while True:
            kind, payload = self._recv()
            if kind == b"T":
                columns, decoders = self._columns(payload)
            elif kind == b"D":
                rows.append(self._row(payload, decoders))
            elif kind == b"C":
                tag = payload.rstrip(b"\x00").decode("ascii", "replace")
            elif kind == b"E" and error is None:
                error = PgError(_fields(payload))
            elif kind == b"Z":
                if error is not None:
                    raise error
                return Result(columns, rows, tag)

    def query(self, sql, params=()):
        """One statement with its values."""
        self._ensure()
        self._bind(sql, params)
        self._send(b"E", b"\x00" + struct.pack("!I", 0))
        self._send(b"S")
        return self._until_ready()

    def script(self, sql):
        """Several statements, no values (the simple protocol)."""
        self._ensure()
        self._send(b"Q", sql.encode("utf-8") + b"\x00")
        return self._until_ready()

    def stream(self, sql, params=(), batch=2000):
        """The rows of one long answer, fetched `batch` at a time inside a
        transaction of its own. Use it up or close it before the connection
        is used for anything else."""
        self._ensure()
        self.script("BEGIN")
        finished = False
        try:
            self._bind(sql, params)
            decoders = []
            while not finished:
                self._send(b"E", b"\x00" + struct.pack("!I", batch))
                self._send(b"H")
                while True:
                    kind, payload = self._recv()
                    if kind == b"T":
                        decoders = self._columns(payload)[1]
                    elif kind == b"D":
                        yield self._row(payload, decoders)
                    elif kind == b"s":                       # more rows wait in the cursor
                        break
                    elif kind == b"C":
                        finished = True
                        break
                    elif kind == b"E":
                        finished = True
                        raise PgError(_fields(payload))
        finally:
            if self._sock is not None:
                self._send(b"S")
                with contextlib.suppress(PgError):
                    self._until_ready()
                with contextlib.suppress(PgError):
                    self.script("ROLLBACK")


class _Scram:
    """The client side of SCRAM-SHA-256 (RFC 5802), for an ASCII password."""

    def __init__(self, password):
        self._password = password.encode("utf-8")
        self._nonce = base64.b64encode(secrets.token_bytes(18)).decode("ascii")
        self._first_bare = "n=,r=" + self._nonce
        self._server_signature = b""

    def first(self):
        return ("n,," + self._first_bare).encode("ascii")

    def final(self, server_first):
        text = server_first.decode("ascii", "replace")
        parts = dict(item.split("=", 1) for item in text.split(",") if "=" in item)
        nonce, salt, rounds = parts.get("r", ""), parts.get("s", ""), parts.get("i", "")
        if not nonce.startswith(self._nonce) or not rounds.isdigit() or not 1 <= int(rounds) <= 10_000_000:
            raise PgGone()
        salted = hashlib.pbkdf2_hmac("sha256", self._password, base64.b64decode(salt), int(rounds))
        client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
        without_proof = "c=biws,r=" + nonce
        message = (self._first_bare + "," + text + "," + without_proof).encode("ascii")
        signature = hmac.new(hashlib.sha256(client_key).digest(), message, hashlib.sha256).digest()
        proof = bytes(a ^ b for a, b in zip(client_key, signature))
        server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
        self._server_signature = hmac.new(server_key, message, hashlib.sha256).digest()
        return (without_proof + ",p=" + base64.b64encode(proof).decode("ascii")).encode("ascii")

    def verify(self, server_final):
        text = server_final.decode("ascii", "replace")
        if not text.startswith("v="):
            return False
        try:
            given = base64.b64decode(text[2:].split(",")[0])
        except ValueError:
            return False
        return hmac.compare_digest(given, self._server_signature)


class Pool:
    """A few connections to one database, lent to one thread at a time."""

    def __init__(self, socket_dir, user, password, database, size=4, timeout=60.0):
        self._make = lambda: Conn(socket_dir, user, password, database, timeout=timeout)
        self._idle = queue.LifoQueue()
        self._slots = queue.Queue()
        for _ in range(size):
            self._slots.put(None)

    @contextlib.contextmanager
    def conn(self, wait=20.0):
        """Borrow a connection; a broken one is thrown away, not returned."""
        try:
            self._slots.get(timeout=wait)
        except queue.Empty:
            raise PgGone()
        conn = None
        try:
            try:
                conn = self._idle.get_nowait()
            except queue.Empty:
                conn = self._make()
            yield conn
        except PgGone:
            if conn is not None:
                conn.close()
            conn = None
            raise
        finally:
            if conn is not None and conn.is_open():
                self._idle.put(conn)
            elif conn is not None:
                conn.close()
            self._slots.put(None)

    def close(self):
        while True:
            try:
                self._idle.get_nowait().close()
            except queue.Empty:
                return
