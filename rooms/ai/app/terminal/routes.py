# rooms/ai/app/terminal/routes.py — the Terminal tab (the room's first page,
# /ai/: the terminal alone), its WebSocket and its small API. The tab shows
# one shell, the session `main`; the sessions the hub started are listed in
# Settings, where each can be ended (POST /ai/terminal/end).
#
# GET /ai/term/ws?name=<session> upgrades to a WebSocket only with a valid
# ai_session cookie and an Origin whose host equals the request's Host
# (else 403): a page of another site can never drive the shell. The
# handler takes over the request's socket in its own thread: it reads the
# browser's frames (text JSON {"t":"in","d":...} for keys, {"t":"size",
# "cols":n,"rows":n} for the size), while the session's reader thread sends
# the shell's output as binary frames; {"t":"exit"} and {"t":"taken"} tell
# the page that the shell ended or another tab took the session. A ping
# every 25 s keeps Caddy's connection open; 75 s without any frame from the
# browser ends the connection (the session lives on).
#
# On the link's unix socket (the hub relays its own page's WebSocket) the
# request is trusted: no cookie and no Origin are asked for, but it attaches
# only to a session that is alive already (404 unknown_session otherwise; it
# never starts a shell). The hub starts its sessions through
# terminal/linkroutes.py.

import json
import threading
import time
import urllib.parse

from core import pages
from core.pages import render
from core.web import (TAKEN, HttpError, Route, csp, is_trusted, json_response,
                      page_response, redirect)
from terminal import sessions as sessmod
from terminal import ws

PING_EVERY = 25
IDLE_LIMIT = 75
DEFAULT = "main"


def origin_ok(headers):
    """The Origin's host and port equal the Host header."""
    origin = headers.get("Origin", "")
    host = headers.get("Host", "")
    if not origin or not host:
        return False
    parts = urllib.parse.urlsplit(origin)
    return parts.scheme in ("http", "https") and parts.netloc.lower() == host.lower()


def refuse(sentence):
    return HttpError(403, "forbidden", sentence)


class Client:
    """The attached browser as the session sees it."""

    def __init__(self, conn):
        self.conn = conn

    def output(self, data):
        self.conn.send_binary(data)

    def ended(self):
        self.conn.send_text(json.dumps({"t": "exit"}))
        self.conn.close(1000)

    def taken(self):
        self.conn.send_text(json.dumps({"t": "taken"}))
        self.conn.close(1000)


def handle_message(session, kind, data):
    """One message from the browser."""
    if kind != "text":
        return
    try:
        message = json.loads(data)
    except ValueError:
        return
    if not isinstance(message, dict):
        return
    if message.get("t") == "in" and isinstance(message.get("d"), str):
        session.write(message["d"].encode("utf-8"))
    elif message.get("t") == "size":
        cols, rows = message.get("cols"), message.get("rows")
        if isinstance(cols, int) and isinstance(rows, int):
            session.resize(cols, rows)


def websocket(app, req):
    headers = req.headers
    trusted = is_trusted(req)
    if not trusted and app.auth.session_from_headers(headers) is None:
        raise refuse("Log in to the AI room first.")
    if not trusted and not origin_ok(headers):
        raise refuse("The terminal opens only from the AI room's own page.")
    key = headers.get("Sec-WebSocket-Key", "")
    if (headers.get("Upgrade", "").lower() != "websocket"
            or "upgrade" not in headers.get("Connection", "").lower()
            or headers.get("Sec-WebSocket-Version", "") != "13"
            or not ws.valid_key(key)):
        raise HttpError(400, "not_websocket", "This address takes WebSocket "
                        "connections only.")
    name = req.arg("name", DEFAULT)
    if not sessmod.NAME_RE.fullmatch(name):
        raise HttpError(400, "bad_name", "A session name is 1 to 16 letters "
                        "a to z, digits or -.")
    if trusted:
        session = app.terminals.get(name)
        if session is None:
            raise HttpError(404, "unknown_session", "There is no such session.")
        return attach(session, req, key)
    try:
        session = app.terminals.open(name)
    except ValueError:
        raise HttpError(400, "bad_name", "A session name is 1 to 16 letters "
                        "a to z, digits or -.")
    except sessmod.TooMany:
        raise HttpError(409, "too_many", "Four terminal sessions run "
                        "already; end one first.")
    return attach(session, req, key)


def attach(session, req, key):
    """The handshake's answer, then the connection's loop; TAKEN."""
    sock = req.handler.connection
    sock.settimeout(None)
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                  "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n"
                  % ws.accept_key(key)).encode("ascii"))
    conn = ws.Connection(req.handler.rfile, sock.sendall)
    serve_connection(session, conn, sock)
    return TAKEN


def serve_connection(session, conn, sock):
    """The loop of one attached browser, until it or the shell goes."""
    seen = [time.monotonic()]
    done = threading.Event()
    conn.on_frame = lambda: seen.__setitem__(0, time.monotonic())

    def keepalive():
        while not done.wait(PING_EVERY):
            if time.monotonic() - seen[0] > IDLE_LIMIT:
                break
            try:
                conn.ping()
            except Exception:
                break
        if not done.is_set():
            try:
                sock.shutdown(2)             # unblocks the reading thread
            except OSError:
                pass

    client = Client(conn)
    threading.Thread(target=keepalive, daemon=True, name="ai-term-ping").start()
    try:
        replay = session.attach(client)
        for start in range(0, len(replay), 32768):
            conn.send_binary(replay[start:start + 32768])
        if not session.alive:
            client.ended()
            return
        while True:
            kind, data = conn.receive()
            handle_message(session, kind, data)
    except ws.ProtocolError as error:
        conn.close(error.code)
    except (ws.Closed, OSError):
        pass
    finally:
        done.set()
        session.detach(client)
        conn.close(1000)


_PAGE = """<p id="aiTermState" class="ai-term-state" role="status">Connecting…</p>
<div id="aiTerm" class="ai-term" data-name="{name}"></div>
<noscript><p class="ai-error">The terminal needs JavaScript.</p></noscript>
"""


def terminal_page(app, req):
    """The Terminal tab: the terminal alone. It is the shell `main`, which
    starts in the work folder; `exit` ends it and the next key starts a
    new one."""
    host = req.headers.get("Host", "")
    html = pages.layout("Terminal · The AI room", render(_PAGE, name=DEFAULT),
                        current="terminal", styles=("xterm/xterm.css", "terminal/terminal.css"),
                        scripts=("xterm/xterm.js", "xterm/addon-fit.js",
                                 "terminal/terminal.js"), wide=True)
    return page_response(html, policy=csp(inline_styles=True, ws_host=host))


def end_post(app, req):
    app.terminals.end(req.field("name"))
    return redirect("/ai/settings?said=ended")


def api_list(app, req):
    return json_response({"sessions": app.terminals.list(),
                          "max": sessmod.MAX_SESSIONS})


def api_end(app, req):
    name = req.json("bad_name").get("name")
    if not isinstance(name, str) or not app.terminals.end(name):
        raise HttpError(404, "unknown_session", "There is no such session.")
    return json_response({"ok": True})


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    return [
        Route("GET", r"/ai/term/ws", bind(websocket), "none", "json"),
        Route("GET", r"/ai/", bind(terminal_page), "cookie", "page"),
        Route("GET", r"/ai/terminal", lambda req: redirect("/ai/"), "cookie",
              "page"),
        Route("POST", r"/ai/terminal/end", bind(end_post), "cookie", "page"),
        Route("GET", r"/ai/api/terminal", bind(api_list), "key-or-cookie", "json"),
        Route("POST", r"/ai/api/terminal/end", bind(api_end), "key-or-cookie",
              "json"),
    ]

