# rooms/koreader/app/reader/routes.py — the reader's page (the room's first
# page, /koreader/), its WebSocket, KOReader's last lines, and the small API
# for scripts.
#
# GET /koreader/ws upgrades to a WebSocket only with a valid koreader_session
# cookie and an Origin whose host equals the request's Host (else 403): a
# page of another site can never look at KOReader's screen or touch it, and
# neither can a program that only reaches the room's port. The bearer key
# does not open the socket: it is for the scripts' API below, which shows
# states and counts, never the screen.
#   GET  /koreader/api/status   KOReader's state, the build's pin, what was handed in
#   POST /koreader/api/reader   {"do": "start" | "stop" | "restart"}
# GET /koreader/log shows the operator what KOReader itself wrote (it can name
# books, so it needs the cookie and is never part of the API).
#
# The room lends its reader to pages of the same door. Such a page (the
# World room's reading game) shows the reader's page in a frame, which the
# reader's page alone allows, and asks what is being read there:
#   GET  /koreader/api/reading?from=<position>&far=<position>&text=no
#        KOReader's state and, while it runs, what it shows
#        (reader/reading.py): {"state", "book": the open book's path under
#        the library or "", "page", "pages", "start", "end", "text",
#        "lost"?, "cut"?}; "state" is "busy" when KOReader runs but did not
#        say in time (it is opening a book).
#   POST /koreader/api/open   {"book": "<path under the library>"}
# Both name books and one carries a book's text, so both need the cookie,
# as the screen does: the key opens neither. A page of another site
# reaches neither: the cookie is SameSite=Strict, a write needs
# Sec-Fetch-Site: same-origin, and the house's door refuses cross-site
# requests that are no navigation.

import urllib.parse

from core import pages
from core.web import (TAKEN, HttpError, Route, csp, json_response,
                      page_response)
from reader import reading as readingmod
from reader import viewer, ws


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


def websocket(app, req):
    headers = req.headers
    if app.auth.session_from_headers(headers) is None:
        raise refuse("Log in to the KOReader room first.")
    if not origin_ok(headers):
        raise refuse("KOReader's screen opens only from the room's own page.")
    key = headers.get("Sec-WebSocket-Key", "")
    if (headers.get("Upgrade", "").lower() != "websocket"
            or "upgrade" not in headers.get("Connection", "").lower()
            or headers.get("Sec-WebSocket-Version", "") != "13"
            or not ws.valid_key(key)):
        raise HttpError(400, "not_websocket", "This address takes WebSocket "
                        "connections only.")
    sock = req.handler.connection
    sock.settimeout(None)
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                  "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n"
                  % ws.accept_key(key)).encode("ascii"))
    conn = ws.Connection(req.handler.rfile, sock.sendall)
    viewer.Viewer(app, conn, sock).run()
    return TAKEN


def reader_page(app, req):
    host = req.headers.get("Host", "")
    return page_response(pages.reader_page(), policy=csp(ws_host=host, lent=True))


def log_page(app, req):
    return page_response(pages.log_page(app.reader.output()))


def api_status(app, req):
    reader = app.reader
    out = reader.status()
    out["pin"] = reader.pin()
    out["handed"] = reader.handed()
    width, height = app.screen.size()
    out["screen"] = {"width": width, "height": height}
    out["offline"] = bool(app.settings.offline)
    out["idle"] = app.settings.idle
    return json_response(out)


def api_reader(app, req):
    what = req.json().get("do")
    reader = app.reader
    if what == "start":
        done = reader.start()
    elif what == "stop":
        done = reader.stop("page")
    elif what == "restart":
        done = reader.restart()
    else:
        raise HttpError(400, "bad_do", 'Send {"do": "start"}, "stop" or "restart".')
    return json_response({"ok": True, "done": bool(done), "state": reader.status()["state"]})


def api_reading(app, req):
    out = {"state": app.reader.status()["state"], "book": ""}
    if out["state"] != "running":
        return json_response(out)
    start, far = req.arg("from"), req.arg("far")
    for position in (start, far):
        if position and not readingmod.position_ok(position):
            raise HttpError(400, "bad_position", "A position is a short text without blanks.")
    shown = app.reader.shown(start, far, req.arg("text") != "no")
    if shown is None:
        out["state"] = "busy"
    else:
        out.update(shown)
    return json_response(out)


def api_open(app, req):
    path = app.reader.reading.absolute(req.json().get("book"))
    if path is None:
        raise HttpError(409, "no_book", "There is no such book in the library.")
    if not app.reader.open_book(path):
        raise HttpError(409, "not_running", "KOReader is not running.")
    return json_response({"ok": True})


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    return [
        Route("GET", r"/koreader/ws", bind(websocket), "none", "json"),
        Route("GET", r"/koreader/", bind(reader_page), "cookie", "page"),
        Route("GET", r"/koreader/log", bind(log_page), "cookie", "page"),
        Route("GET", r"/koreader/api/status", bind(api_status), "key-or-cookie", "json"),
        Route("GET", r"/koreader/api/reading", bind(api_reading), "cookie", "json"),
        Route("POST", r"/koreader/api/open", bind(api_open), "cookie", "json", cap=4096),
        Route("POST", r"/koreader/api/reader", bind(api_reader), "key-or-cookie", "json",
              cap=1024),
    ]
