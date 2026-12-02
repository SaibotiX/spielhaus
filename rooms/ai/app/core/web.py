# rooms/ai/app/core/web.py — the AI room's HTTP pipeline: the request and
# response objects, the refusal class, the routing table's rows, the login
# check and the server itself (a ThreadingHTTPServer, one request per
# connection).
#
# A route names its method, its path pattern, its handler (called with the
# Request), its login kind (none, cookie, key, key-or-cookie), its format
# (json, page, static: how a refusal is answered), its body cap and whether
# its body is streamed to the handler instead of read into memory. The
# handler matches the table in order, refuses a body above the cap with 413
# before reading a byte, checks the login and then calls the route. Every
# page answers with the content policy, nosniff, Referrer-Policy and
# no-store; every JSON answer carries nosniff and no-store too. A refusal is
# an HttpError: JSON {"error": code, "sentence": ...} on a JSON route, a
# one-sentence page elsewhere. There is no request log; an error is logged by
# its class name only, never its message.
#
# The link: make_unix_server() serves the same table on a unix socket (the
# hub's door, /link/ai.sock, mode 0600). Every request there is trusted: it
# counts as one with the bearer key (no cookie, Origin or Fetch-Metadata
# check), and only there are the socket-only routes found (404 on TCP).
# A narrow door is the same listener handed a table of its own (`routes`):
# only those rows are found there, everything else is 404 (the jobs door,
# main.start_jobs_door).

import json
import os
import re
import socketserver
import stat
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from core import auth as authmod

CHUNK = 64 * 1024
CAP_JSON = 8 * 1024 * 1024
CAP_FORM = 1024 * 1024
FIELDS_MAX = 50
AUTH_KINDS = ("none", "cookie", "key", "key-or-cookie")
FORMATS = ("json", "page", "static")
WRITE_METHODS = ("POST", "PUT", "DELETE")

LOGIN_SENTENCE = "Log in to the AI room first."
CROSS_ORIGIN_SENTENCE = ("This form came from another page; open the AI room "
                         "and try again.")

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
    print("ai: error %s" % type(error).__name__, flush=True)


def csp(inline_styles=False, ws_host=None):
    """The page policy. The terminal page alone allows inline styles (the
    terminal widget positions its rows with them) and names its own
    WebSocket address (some browsers do not count wss: as 'self')."""
    style = "'self' 'unsafe-inline'" if inline_styles else "'self'"
    connect = "'self'"
    if ws_host and _HOST_RE.fullmatch(ws_host):
        connect += " wss://%s" % ws_host
    return ("default-src 'self'; script-src 'self'; style-src %s; "
            "img-src 'self' data:; connect-src %s; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'" % (style, connect))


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
    """What a handler answers: status, body bytes, headers; `stream` an
    open binary file sent in chunks (its length in `length`)."""

    def __init__(self, status=200, body=b"", headers=(), stream=None,
                 length=0):
        self.status = status
        self.body = body
        self.headers = list(headers)
        self.stream = stream
        self.length = length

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
        self.body_stream = None       # a generator of chunks (stream routes)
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

    def __init__(self, method, pattern, handler, auth, fmt, cap=CAP_FORM,
                 stream=False, socket_only=False):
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
        self.stream = stream
        self.socket_only = socket_only    # found on the link's socket only


def fmt_for_path(path):
    """The refusal's format for a path no route matched."""
    if path.startswith("/ai/api/"):
        return "json"
    return "page"


def authorize(app, route, req):
    """The bearer first (key kinds), then the cookie; a missing session is
    the JSON 401 on a JSON route and 303 /ai/login on a page; a cookie write
    without Sec-Fetch-Site: same-origin is 403, checked after the session.
    A request on the link's socket counts as one with the bearer key."""
    kind = route.auth
    if kind == "none":
        return
    if kind in ("key", "key-or-cookie"):
        if is_trusted(req) or app.auth.check_bearer(req.headers.get("Authorization", "")):
            req.via_key = True
            return
        if kind == "key":
            raise HttpError(401, "login", LOGIN_SENTENCE,
                            [("WWW-Authenticate", "Bearer")])
    req.session = app.auth.session_from_headers(req.headers)
    if req.session is None:
        if route.fmt == "json" or req.path.startswith("/ai/api/"):
            raise HttpError(401, "login", LOGIN_SENTENCE)
        raise HttpError(303, "login", "", [("Location", "/ai/login")])
    if req.method in WRITE_METHODS and not authmod.same_origin(req.headers):
        raise HttpError(403, "cross_origin", CROSS_ORIGIN_SENTENCE)


def is_trusted(req):
    """True for a request that came through the link's unix socket."""
    return bool(getattr(req.handler, "trusted", False))


def match(routes, method, path, trusted=False):
    """(route, params) for the first row whose method and pattern match;
    the socket-only rows count only for a trusted request."""
    for route in routes:
        if route.method != method or (route.socket_only and not trusted):
            continue
        found = route.pattern.fullmatch(path)
        if found is not None:
            return route, found.groupdict()
    raise HttpError(404)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"     # one request per connection
    timeout = 30                      # per socket operation
    app = None                        # set by make_server()
    trusted = False                   # True on the link's unix socket
    routes = None                     # a narrow door's own table; None: the app's
    upload_grace = 30.0               # the body's deadline: 30 s plus
    upload_rate = 256 * 1024          # the time at 256 KB/s

    def version_string(self):
        return "ai"

    def log_message(self, format, *args):
        return                        # no request log

    def log_error(self, format, *args):
        print("ai: error request", flush=True)

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        path = (getattr(self, "path", "") or "").partition("?")[0]
        self._refuse(HttpError(code), fmt_for_path(path))

    def do_GET(self):
        self._handle()

    do_POST = do_PUT = do_DELETE = do_GET

    def _chunks(self, length):
        """Exactly `length` bytes in chunks of at most 64 KB against one
        deadline for the whole body; 408 when a client trickles."""
        deadline = time.monotonic() + self.upload_grace + length / self.upload_rate
        remaining = length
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
                yield chunk
        finally:
            self.connection.settimeout(self.timeout)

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
            table = self.app.routes if self.routes is None else self.routes
            route, params = match(table, self.command, path, self.trusted)
            fmt = route.fmt
            length = self._length(route) if self.command in WRITE_METHODS else 0
            req = Request(self.app, self.command, path, parse_query(query),
                          self.headers, params, handler=self)
            authorize(self.app, route, req)
            req.length = length
            if route.stream:
                req.body_stream = self._chunks(length)
            elif length:
                req.body = b"".join(self._chunks(length))
            resp = route.handler(req)
        except HttpError as error:
            self._refuse(error, fmt, logged_in=req is not None and req.session is not None)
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

    def _refuse(self, error, fmt, logged_in=False):
        from core import pages
        self.close_connection = True
        if error.status == 303:
            resp = redirect("/ai/login")
        elif fmt == "json":
            resp = error_json(error)
        else:
            resp = page_response(pages.error_page(error.sentence, logged_in),
                                 error.status)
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
        length = resp.length if resp.stream is not None else len(resp.body)
        self.send_header("Content-Length", str(length))
        self.send_header("Connection", "close")
        self.end_headers()
        if resp.stream is not None:
            with resp.stream:
                if self.command != "HEAD":
                    while True:
                        block = resp.stream.read(CHUNK)
                        if not block:
                            break
                        self.wfile.write(block)
        elif self.command != "HEAD":
            self.wfile.write(resp.body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = True

    def server_bind(self):
        # Skip HTTPServer's reverse lookup of the bind address.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "ai"
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        log_error_class(sys.exc_info()[1])


def make_server(app, host="0.0.0.0", port=8087):
    """The server bound to (host, port); port 0 picks a free one."""
    # TCP_NODELAY: the terminal's small frames (one per key's echo) leave
    # at once instead of waiting for the acknowledgement of the one before.
    handler = type("BoundHandler", (Handler,), {"app": app,
                                                "disable_nagle_algorithm": True})
    return Server((host, port), handler)


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The listener of the link and of the jobs door: the same handler on a
    unix socket."""
    daemon_threads = True
    request_queue_size = 16

    def handle_error(self, request, client_address):
        log_error_class(sys.exc_info()[1])


class LinkRefused(Exception):
    """The link's directory or socket path is not what it must be."""


def make_unix_server(app, path, routes=None):
    """The trusted server bound to the unix socket `path`, mode 0600. The
    directory must be a real directory and `path` no link: a stale socket
    or file there is removed first, anything else is LinkRefused. With
    `routes` it is a narrow door: only those rows are found there."""
    directory = os.path.dirname(path) or "."
    try:
        info = os.lstat(directory)
    except OSError:
        raise LinkRefused("directory")
    if not stat.S_ISDIR(info.st_mode):
        raise LinkRefused("directory")
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    if info is not None:
        if not (stat.S_ISSOCK(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise LinkRefused("socket")
        os.unlink(path)
    handler = type("TrustedHandler", (Handler,), {"app": app, "trusted": True,
                                                  "routes": routes})
    server = UnixServer(path, handler)
    try:
        if not stat.S_ISSOCK(os.lstat(path).st_mode):
            raise LinkRefused("socket")
        os.chmod(path, 0o600)
    except BaseException:
        server.server_close()
        raise
    return server


def install_hooks():
    """Uncaught errors anywhere print one line with the class only."""
    threading.excepthook = lambda args: log_error_class(args.exc_value)
    sys.excepthook = lambda kind, value, traceback: log_error_class(value)
    sys.unraisablehook = lambda unraisable: log_error_class(unraisable.exc_value)
