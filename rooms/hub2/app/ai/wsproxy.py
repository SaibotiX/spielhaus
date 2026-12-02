# rooms/hub2/app/ai/wsproxy.py — GET /hub/ai/term/ws?name=<session>: the
# browser's terminal WebSocket, relayed to the AI room over the link.
#
# The route has login kind "none" and checks for itself, in this order:
# a hub session cookie (403), an Origin whose host is the request's Host
# (403: a page of another site cannot open the user's terminal), the
# upgrade headers (400 not_websocket), a session name ("hub" or
# "pdf-<id>") the hub started (404 unknown_session). Then it connects to
# <HUB_LINK>/ai.sock (503 no_link), repeats the upgrade there with the
# browser's key, and only on the room's 101 (its accept value checked)
# answers the browser's 101 and relays bytes both ways until either side
# closes; both sockets are shut down at the end. The frames pass
# untouched (the browser's stay masked, the room's pings reach the
# browser and its pongs come back), so the protocol is exactly the AI
# room's: text {"t":"in","d"} and {"t":"size","cols","rows"} up, binary
# output and text {"t":"exit"} / {"t":"taken"} down. A side silent for
# IDLE seconds ends the relay (the room pings every 25 s). The handler
# answers web.TAKEN: main.py sends nothing after it.

import base64
import hashlib
import socket
import threading
import urllib.parse

from core import web

from ai import link, sessions

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
HANDSHAKE_TIMEOUT = 10.0
IDLE = 120.0
CHUNK = 64 * 1024

_LOGIN = "Log in to the hub first."
_ORIGIN = "The terminal opens only from the hub's own page."
_NOT_WS = "This address takes a WebSocket only."
_UNKNOWN = "There is no such AI session; start it again."


def accept_key(key):
    digest = hashlib.sha1((key + GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def valid_key(key):
    try:
        return len(base64.b64decode(key.encode("ascii"), validate=True)) == 16
    except (ValueError, UnicodeEncodeError):
        return False


def origin_ok(headers):
    """Origin is http(s)://<the request's Host>."""
    origin = headers.get("Origin") or ""
    host = (headers.get("Host") or "").lower()
    parsed = urllib.parse.urlsplit(origin)
    return bool(host) and parsed.scheme in ("http", "https") and \
        parsed.netloc.lower() == host


def is_upgrade(headers):
    words = [w.strip().lower() for w in
             (headers.get("Connection") or "").split(",")]
    return (headers.get("Upgrade") or "").lower() == "websocket" and \
        "upgrade" in words and \
        (headers.get("Sec-WebSocket-Version") or "").strip() == "13" and \
        valid_key((headers.get("Sec-WebSocket-Key") or "").strip())


def _known(app, name):
    return sessions.NAME_RE.fullmatch(name) is not None and app.db.one(
        "SELECT 1 FROM ai_sessions WHERE name = ?", (name,)) is not None


def _read_head(sock):
    """(head bytes, the bytes after it) of the room's answer."""
    data = b""
    while b"\r\n\r\n" not in data:
        if len(data) > link.HEAD_MAX:
            raise link.NoLink()
        block = sock.recv(4096)
        if not block:
            raise link.NoLink()
        data += block
    head, _, rest = data.partition(b"\r\n\r\n")
    return head + b"\r\n\r\n", rest


def _handshake(app, name, key):
    """The connected room socket after its 101, and any bytes already
    read past the head; HttpError otherwise."""
    try:
        upstream = link.open_socket(app)
    except link.NoLink:
        raise web.HttpError(503, "no_link",
                            sentence=sessions.SENTENCES["no_link"]) from None
    try:
        upstream.settimeout(HANDSHAKE_TIMEOUT)
        upstream.sendall((
            "GET /ai/term/ws?name=%s HTTP/1.1\r\nHost: link\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: %s\r\n\r\n"
            % (name, key)).encode("ascii"))
        head, rest = _read_head(upstream)
        status, headers, _body = link.split_answer(head)
    except (OSError, link.NoLink):
        upstream.close()
        raise web.HttpError(503, "no_link",
                            sentence=sessions.SENTENCES["no_link"]) from None
    if status == 101 and headers.get("sec-websocket-accept") == \
            accept_key(key):
        return upstream, rest
    upstream.close()
    if status == 404:
        raise web.HttpError(404, "unknown_session", sentence=_UNKNOWN)
    raise web.HttpError(502, "bad_answer",
                        sentence=sessions.SENTENCES["bad_answer"])


def _shut(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def pump(rfile, browser, upstream):
    """Bytes both ways until either side closes or stays silent for IDLE
    seconds; both sockets shut down at the end, the room's closed."""
    def inbound():
        try:
            while True:
                data = rfile.read1(CHUNK)
                if not data:
                    break
                upstream.sendall(data)
        except (OSError, ValueError):
            pass
        finally:
            _shut(upstream)
            _shut(browser)

    thread = threading.Thread(target=inbound, name="ai-ws-in", daemon=True)
    thread.start()
    try:
        while True:
            data = upstream.recv(CHUNK)
            if not data:
                break
            browser.sendall(data)
    except OSError:
        pass
    finally:
        _shut(browser)
        _shut(upstream)
        thread.join(5)
        upstream.close()


def websocket(req):
    app, headers = req.app, req.headers
    if app.auth.session_from_headers(headers) is None:
        raise web.HttpError(403, sentence=_LOGIN)
    if not origin_ok(headers):
        raise web.HttpError(403, sentence=_ORIGIN)
    if not is_upgrade(headers):
        raise web.HttpError(400, "not_websocket", sentence=_NOT_WS)
    name = req.arg("name")
    if not _known(app, name):
        raise web.HttpError(404, "unknown_session", sentence=_UNKNOWN)
    key = headers.get("Sec-WebSocket-Key").strip()
    upstream, rest = _handshake(app, name, key)
    browser = req.handler.connection
    try:
        browser.settimeout(IDLE)
        upstream.settimeout(IDLE)
        browser.sendall((
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n"
            % accept_key(key)).encode("ascii"))
        if rest:
            browser.sendall(rest)
    except OSError:
        _shut(browser)
        upstream.close()
        return web.TAKEN
    pump(req.handler.rfile, browser, upstream)
    return web.TAKEN
