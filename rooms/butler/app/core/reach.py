# rooms/butler/app/core/reach.py — how the butler reaches a room: one HTTP
# request per connection, to one of three places.
#
#   plain    a room on the butler's own network (spielhaus-plain, no route
#            out): TCP to <service name>:<port>
#   tunnel   a room in the main VPN tunnel's namespace: the socket file
#            <tunnel dir>/<room>.sock, which the relay in that namespace
#            (rooms/ai/app/relay/relay.py) pipes to the room's port
#   manga    the manga room in its own tunnel: <manga dir>/manga.sock, the
#            same relay in that namespace (rooms/manga/relay/relay.py)
#
# The table ROOMS is the whole list of what the butler can reach: a name,
# a zone, the port and the URL prefix the room answers under when it is
# called directly (it must agree with every room.json and with the
# relays' targets). The calendar room has none here: it takes the
# house's prefix /calendar off a path only for a request that came through
# the proxy, and refuses a direct one that carries it. Nothing here knows
# a key: call() sends what it is handed. An answer above the cap is
# refused, never cut. Unreachable says why in one word: no_link (the
# relay's socket is missing or refuses), asleep (the same, for the
# on-demand manga room), down (the room closed the connection without an
# answer, or its name does not resolve) or timeout.

import http.client
import json
import os
import re
import socket
import threading
import urllib.parse

# The butler lives in a small container (rooms/butler/room.json: ram_mb),
# and an answer is taken apart whole: as bytes, as text, and as the values
# in it. A long list (a music room's thousands of albums of one artist)
# can cost the container more than it is allowed, and then the kernel ends
# the program, with every errand in flight and every handle it has given
# out. So:
# - The cap is what the container can bear: taking a list of 4 MB apart
#   costs about 19 MB beside the list itself, and what is kept of it about
#   15 MB, on top of the butler's own 24 MB or so; three such answers at
#   once stay below the 96 MB of ram_mb. Who raises ram_mb may raise CAP
#   with it: a twenty-fourth of the container, and no more.
# - An answer above the cap is a refusal of its own kind (TooBig): nothing
#   of it is kept, and the errand can then do without that list.
# - Long answers are taken apart one at a time (_LONG), and as text of one
#   byte a character (_plain): Python keeps a whole text at two bytes a
#   character for one that is outside Latin-1, and at four for one emoji,
#   which makes a long answer cost far more than its bytes.
# What an errand keeps of a list after that is the errand's; no lock holds it.
CAP = 4 * 1024 * 1024
LONG = 1024 * 1024                      # an answer above this waits for its turn
_LONG = threading.Lock()
_HIGH = re.compile(rb"[\x80-\xff]+")     # a run of characters outside ASCII, as UTF-8
CONNECT_TIMEOUT = 5.0
AGENT = "spielhaus-butler"

# name, zone, port, URL prefix (as in the room's own compose and Caddyfile)
ROOMS = (
    ("movies", "tunnel", 7878, "/movies"),
    ("series", "tunnel", 8989, "/series"),
    ("music", "tunnel", 8686, "/music"),
    ("books", "tunnel", 8787, "/books"),
    ("indexers", "tunnel", 9696, "/indexers"),
    ("usenet", "tunnel", 8085, "/usenet"),
    ("torrents", "tunnel", 8080, ""),
    ("tube", "tunnel", 8081, "/tube"),
    ("watch", "tunnel", 8096, "/watch"),
    ("listen", "plain", 4533, "/listen"),
    ("read", "plain", 5000, "/read"),
    ("files", "plain", 3923, "/files"),
    ("notify", "plain", 80, ""),
    ("calendar", "plain", 5232, ""),          # the prefix is the proxy's: see below
    ("manga", "manga", 4567, "/manga"),
)
ZONES = ("plain", "tunnel", "manga")


class Unreachable(Exception):
    """The room gave no answer; `kind` is no_link, asleep, down or timeout."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class BadAnswer(Exception):
    """The room answered something that is not what was asked for."""


class TooBig(BadAnswer):
    """The room's answer is longer than the butler takes in (CAP)."""


class Room:
    """Where one room is: over TCP (`host`) or through a relay's socket
    file (`socket_path`)."""

    def __init__(self, name, zone, port, base="", host=None, socket_path=None):
        if zone not in ZONES:
            raise ValueError(zone)
        self.name = name
        self.zone = zone
        self.port = port
        self.base = base
        self.host = host or name
        self.socket_path = socket_path


def house(tunnel_dir, manga_dir, plain=None):
    """{name: Room} for the table; `plain` overrides a plain room's place
    as {name: (host, port)} (a local run can point it at 127.0.0.1)."""
    rooms = {}
    for name, zone, port, base in ROOMS:
        path, host = None, None
        if zone == "tunnel":
            path = os.path.join(tunnel_dir, name + ".sock")
        elif zone == "manga":
            path = os.path.join(manga_dir, name + ".sock")
        elif plain and name in plain:
            host, port = plain[name]
        rooms[name] = Room(name, zone, port, base, host=host, socket_path=path)
    return rooms


class Answer:
    """A room's answer: status, headers (names lower-cased) and body."""

    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self.body = body

    def json(self):
        """The body as a JSON value; BadAnswer when it is none."""
        try:
            if len(self.body) <= LONG:
                return json.loads(self.body.decode("utf-8"))
            with _LONG:                 # one long answer at a time
                return json.loads(_plain(self.body).decode("ascii"))
        except (UnicodeDecodeError, ValueError, RecursionError, MemoryError):
            raise BadAnswer() from None

    def text(self):
        return self.body.decode("utf-8", "replace")

    def cookies(self):
        """{name: value} of the Set-Cookie headers (the first of a name)."""
        found = {}
        for line in self.headers.get("set-cookie", "").split("\n"):
            pair = line.split(";", 1)[0]
            name, sep, value = pair.partition("=")
            if sep and name.strip() and name.strip() not in found:
                found[name.strip()] = value.strip()
        return found


def _plain(body):
    """`body` (JSON in UTF-8) with every character outside ASCII written
    the way JSON itself escapes it (\\u2019): the same values, in a text of
    one byte a character whatever it holds (the top of this file). Such a
    character stands only inside a JSON string, and a run of them between
    two ASCII bytes is whole characters; bytes that are no UTF-8 raise
    UnicodeDecodeError, as decoding the body would."""
    return _HIGH.sub(lambda run: json.dumps(
        run.group().decode("utf-8")).encode("ascii")[1:-1], body)


class _SocketConnection(http.client.HTTPConnection):
    """http.client over a unix socket; the Host header still names the
    room's own loopback address, as the room expects."""

    def __init__(self, path, host, port, timeout):
        super().__init__(host, port, timeout=timeout)
        self._path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(self._path)
        except BaseException:
            sock.close()
            raise
        self.sock = sock


def with_query(path, params):
    """`path` plus the query for `params` (a dict or pairs; a list value
    repeats the name). Never give it a secret: a URL ends up in logs."""
    if not params:
        return path
    return path + "?" + urllib.parse.urlencode(params, doseq=True)


def _open(room, timeout):
    if room.socket_path:
        conn = _SocketConnection(room.socket_path, "127.0.0.1", room.port,
                                 CONNECT_TIMEOUT)
        missing = "asleep" if room.zone == "manga" else "no_link"
    else:
        conn = http.client.HTTPConnection(room.host, room.port,
                                          timeout=CONNECT_TIMEOUT)
        missing = "down"
    try:
        conn.connect()
    except TimeoutError:
        conn.close()
        raise Unreachable("timeout") from None
    except OSError:
        conn.close()
        raise Unreachable(missing) from None
    conn.sock.settimeout(timeout)
    return conn


def call(room, method, path, headers=None, body=None, timeout=30.0, cap=None):
    """One request to `room`: `path` is added to the room's URL prefix,
    `body` is bytes or None. The Answer, or Unreachable / BadAnswer
    (TooBig for an answer above `cap`, CAP when none is given: nothing of
    such an answer is kept)."""
    cap = CAP if cap is None else cap
    sent = {"Accept": "application/json", "Connection": "close",
            "User-Agent": AGENT}
    sent.update(headers or {})
    conn = _open(room, timeout)
    try:
        conn.request(method, room.base + path, body=body, headers=sent)
        resp = conn.getresponse()
        data = resp.read(cap + 1)
        if len(data) > cap:
            raise TooBig()
        found = {}
        for name, value in resp.getheaders():
            key = name.lower()
            found[key] = found[key] + "\n" + value if key in found else value
        return Answer(resp.status, found, data)
    except TimeoutError:
        raise Unreachable("timeout") from None
    except (http.client.HTTPException, OSError):
        raise Unreachable("down") from None
    finally:
        conn.close()


def answers(room, path="/", timeout=4.0):
    """True when the room gives any HTTP answer at all (the `rooms`
    errand); the reason word otherwise."""
    try:
        call(room, "GET", path, timeout=timeout, cap=4 * 1024 * 1024)
    except Unreachable as error:
        return error.kind
    except BadAnswer:
        return True
    return True
