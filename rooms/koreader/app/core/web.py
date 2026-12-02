# rooms/koreader/app/core/web.py — the KOReader room's HTTP pipeline (the
# AI room's web.py is the shape, copied, never imported): the request and
# response objects, the refusal class, the routing table's rows, the login
# check and the server itself (a ThreadingHTTPServer, one request per
# connection).
#
# A route names its method, its path pattern, its handler (called with the
# Request), its login kind (none, cookie, key, key-or-cookie), its format
# (json, page, static: how a refusal is answered) and its body cap. The
# handler matches the table in order, refuses a body above the cap with 413
# before reading a byte, checks the login and then calls the route. Every
# page answers with the content policy, nosniff, Referrer-Policy and
# no-store; every JSON answer carries nosniff and no-store too. A refusal is
# an HttpError: JSON {"error": code, "sentence": ...} on a JSON route, a
# one-sentence page elsewhere. There is no request log; an error is logged
# by its class name only, never its message (a message can name a book).

import json
import re
import socketserver
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from core import auth as authmod

CHUNK = 64 * 1024
CAP_JSON = 64 * 1024
CAP_FORM = 16 * 1024
FIELDS_MAX = 20
AUTH_KINDS = ("none", "cookie", "key", "key-or-cookie")
FORMATS = ("json", "page", "static")
WRITE_METHODS = ("POST", "PUT", "DELETE")

LOGIN_SENTENCE = "Log in to the KOReader room first."
CROSS_ORIGIN_SENTENCE = ("This came from another page; open the KOReader "
                         "room and try again.")

_SENTENCES = {
    400: ("bad_request", "The request was not understood."),
    401: ("login", LOGIN_SENTENCE),
    403: ("cross_origin", CROSS_ORIGIN_SENTENCE),
    404: ("not_found", "There is nothing here."),
    408: ("timeout", "The request took too long and was stopped."),
    409: ("conflict", "That cannot be done right now."),
    411: ("length_required", "The request needs a known length."),
    413: ("too_large", "The request is too large."),
    500: ("internal", "Something went wrong; the error was logged."),
    501: ("method", "This address does not take that kind of request."),
}
_HOST_RE = re.compile(r"[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?")


def log_error_class(error):
    """One line with the error's class only, never its message."""
    print("koreader: error %s" % type(error).__name__, flush=True)


def csp(ws_host=None, lent=False):
    """The page policy. The reader's page names its own WebSocket address
    (some browsers do not count wss: as 'self'); the screen is drawn from image
    data the page was sent (blob:). No page may be shown in a frame, but
    for the one that is lent (`lent`): the reader's page, which a page of
    the same door may frame, and no other."""
    connect = "'self'"
    if ws_host and _HOST_RE.fullmatch(ws_host):
        connect += " wss://%s" % ws_host
    return ("default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data: blob:; connect-src %s; "
            "frame-ancestors %s; form-action 'self'; base-uri 'none'"
            % (connect, "'self'" if lent else "'none'"))


class HttpError(Exception):
    """A refusal: status, code, one sentence and extra headers."""

    def __init__(self, status, code=None, sentence=None, headers=()):
        super().__init__(status)
        default = _SENTENCES.get(status, ("error", "The request failed."))
        self.status = status
        self.code = code or default[0]
        self.sentence = sentence or default[1]
        self.headers = list(headers)


class Response:
    """What a handler answers: status, body bytes, headers."""

    def __init__(self, status=200, body=b"", headers=()):
        self.status = status
        self.body = body
        self.headers = list(headers)

    def add(self, name, value):
        self.headers.append((name, value))
        return self

    def header(self, name):
        for key, value in self.headers:
            if key.lower() == name.lower():
                return value
        return None


# The answer of a handler that took the connection over (the WebSocket).
TAKEN = Response(0)


def json_response(obj, status=200):
    body = json.dumps(obj, ensure_ascii=True, sort_keys=True).encode("ascii")
    return Response(status, body, [("Content-Type", "application/json"),
                                   ("X-Content-Type-Options", "nosniff"),
                                   ("Cache-Control", "no-store")])


def text_response(text, status=200):
    return Response(status, text.encode("utf-8"), [
        ("Content-Type", "text/plain; charset=utf-8"),
        ("X-Content-Type-Options", "nosniff"),
        ("Cache-Control", "no-store")])


def page_response(html, status=200, policy=None):
    return Response(status, html.encode("utf-8"), [
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Security-Policy", policy or csp()),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "same-origin"),
        ("Cache-Control", "no-store")])


def redirect(location):
    return Response(303, b"", [("Location", location),
                               ("X-Content-Type-Options", "nosniff"),
                               ("Cache-Control", "no-store")])


def error_json(error):
    return json_response({"error": error.code, "sentence": error.sentence},
                         error.status)


def parse_query(text, fields=FIELDS_MAX):
    try:
        return urllib.parse.parse_qs(text, keep_blank_values=True,
                                     encoding="utf-8", errors="strict",
                                     max_num_fields=fields)
    except (UnicodeDecodeError, ValueError):
        raise HttpError(400)


class Request:
    """One request as a handler sees it."""

    def __init__(self, app, method, path, query, headers, params=None,
                 handler=None):
        self.app = app
        self.method = method
        self.path = path
        self.query = query            # dict: name -> list of str
        self.headers = headers
        self.params = params or {}    # the pattern's named groups
        self.handler = handler        # the BaseHTTPRequestHandler (sockets)
        self.body = b""
        self.length = 0
        self.session = None           # auth.Session for a valid cookie
        self.via_key = False          # authenticated by the bearer key

    def arg(self, name, default=""):
        values = self.query.get(name)
        return values[0] if values else default

    def form(self):
        try:
            text = (self.body or b"").decode("ascii")
        except UnicodeDecodeError:
            raise HttpError(400)
        return parse_query(text)

    def field(self, name, default=""):
        values = self.form().get(name)
        return values[0] if values else default

    def json(self, code="bad_json"):
        try:
            value = json.loads((self.body or b"").decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise HttpError(400, code, "The body must be a JSON object.")
        if not isinstance(value, dict):
            raise HttpError(400, code, "The body must be a JSON object.")
        return value


class Route:
    """One row of the routing table."""

    def __init__(self, method, pattern, handler, auth, fmt, cap=CAP_FORM):
        if auth not in AUTH_KINDS:
            raise ValueError(auth)
        if fmt not in FORMATS:
            raise ValueError(fmt)
        self.method = method
        self.pattern = re.compile(pattern)
        self.handler = handler
        self.auth = auth
        self.fmt = fmt
        self.cap = cap


def fmt_for_path(path):
    """The refusal's format for a path no route matched."""
    if path.startswith("/koreader/api/"):
        return "json"
    return "page"


def authorize(app, route, req):
    """The bearer first (key kinds), then the cookie; a missing session is
    the JSON 401 on a JSON route and 303 /koreader/login on a page; a cookie
    write without Sec-Fetch-Site: same-origin is 403, checked after the
    session."""
    kind = route.auth
    if kind == "none":
        return
    if kind in ("key", "key-or-cookie"):
        if app.auth.check_bearer(req.headers.get("Authorization", "")):
            req.via_key = True
            return
        if kind == "key":
            raise HttpError(401, "login", LOGIN_SENTENCE,
                            [("WWW-Authenticate", "Bearer")])
    req.session = app.auth.session_from_headers(req.headers)
    if req.session is None:
        if route.fmt == "json" or req.path.startswith("/koreader/api/"):
            raise HttpError(401, "login", LOGIN_SENTENCE)
        raise HttpError(303, "login", "", [("Location", "/koreader/login")])
    if req.method in WRITE_METHODS and not authmod.same_origin(req.headers):
        raise HttpError(403, "cross_origin", CROSS_ORIGIN_SENTENCE)


def match(routes, method, path):
    """(route, params) for the first row whose method and pattern match."""
    for route in routes:
        if route.method != method:
            continue
        found = route.pattern.fullmatch(path)
        if found is not None:
            return route, found.groupdict()
    raise HttpError(404)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"     # one request per connection
    timeout = 30                      # per socket operation
    app = None                        # set by make_server()
    upload_grace = 15.0               # the body's deadline: 15 s plus
    upload_rate = 64 * 1024           # the time at 64 KB/s

    def version_string(self):
        return "koreader"

    def log_message(self, format, *args):
        return                        # no request log

    def log_error(self, format, *args):
        print("koreader: error request", flush=True)

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        path = (getattr(self, "path", "") or "").partition("?")[0]
        self._refuse(HttpError(code), fmt_for_path(path))

    def do_GET(self):
        self._handle()

    do_POST = do_PUT = do_DELETE = do_GET

    def _body(self, length):
        """Exactly `length` bytes against one deadline for the whole body;
        408 when a client trickles."""
        deadline = time.monotonic() + self.upload_grace + length / self.upload_rate
        parts, remaining = [], length
        try:
            while remaining:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise HttpError(408)
                self.connection.settimeout(min(self.timeout, left))
                try:
                    chunk = self.rfile.read1(min(CHUNK, remaining))
                except TimeoutError:
                    raise HttpError(408)
                if not chunk:
                    raise HttpError(400)
                remaining -= len(chunk)
                parts.append(chunk)
        finally:
            self.connection.settimeout(self.timeout)
        return b"".join(parts)

    def _length(self, route):
        if self.headers.get("Transfer-Encoding") is not None:
            raise HttpError(411)
        values = self.headers.get_all("Content-Length") or []
        if not values:
            return 0
        text = values[0].strip()
        if len(values) != 1 or not text.isdigit() or len(text) > 15:
            raise HttpError(400)
        length = int(text)
        if length > route.cap:
            raise HttpError(413)
        return length

    def _handle(self):
        path, _, query = self.path.partition("?")
        fmt = fmt_for_path(path)
        req = None
        try:
            if not self.path.startswith("/"):
                raise HttpError(400)
            route, params = match(self.app.routes, self.command, path)
            fmt = route.fmt
            length = self._length(route) if self.command in WRITE_METHODS else 0
            req = Request(self.app, self.command, path, parse_query(query),
                          self.headers, params, handler=self)
            authorize(self.app, route, req)
            req.length = length
            if length:
                req.body = self._body(length)
            resp = route.handler(req)
        except HttpError as error:
            self._refuse(error, fmt)
            return
        except Exception as error:
            log_error_class(error)
            self._refuse(HttpError(500), fmt)
            return
        if resp is TAKEN:
            self.close_connection = True
            return
        session = req.session
        if session is not None and session.reissue and resp.header("Set-Cookie") is None:
            resp.add("Set-Cookie", authmod.cookie_header(session.token))
        self._send(resp)

    def _refuse(self, error, fmt):
        from core import pages
        self.close_connection = True
        if error.status == 303:
            resp = redirect("/koreader/login")
        elif fmt == "json":
            resp = error_json(error)
        else:
            resp = page_response(pages.error_page(error.sentence), error.status)
        for name, value in error.headers:
            if name != "Location":
                resp.add(name, value)
        self._send(resp)

    def _send(self, resp):
        self.send_response(resp.status)
        for name, value in resp.headers:
            self.send_header(name, value)
        if resp.header("X-Content-Type-Options") is None:
            self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(resp.body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(resp.body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = True

    def server_bind(self):
        # Skip HTTPServer's reverse lookup of the bind address.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "koreader"
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        log_error_class(sys.exc_info()[1])


def make_server(app, host="0.0.0.0", port=8093):
    """The server bound to (host, port); port 0 picks a free one."""
    # TCP_NODELAY: a touch's small frames and a screen part leave at once
    # instead of waiting for the acknowledgement of the one before.
    handler = type("BoundHandler", (Handler,), {"app": app,
                                                "disable_nagle_algorithm": True})
    return Server((host, port), handler)


def install_hooks():
    """Uncaught errors anywhere print one line with the class only."""
    threading.excepthook = lambda args: log_error_class(args.exc_value)
    sys.excepthook = lambda kind, value, traceback: log_error_class(value)
    sys.unraisablehook = lambda unraisable: log_error_class(unraisable.exc_value)
