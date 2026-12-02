# rooms/vlc/app/core/web.py — the VLC room's HTTP pipeline: the request
# and response objects, the refusal class, the routing table's rows, the
# login check and the server (one thread per request, one request per
# connection: Caddy opens a new one each time, and the browser's own
# connection to Caddy stays open).
#
# A route names its method, its path pattern, its handler (called with the
# Request), who may call it (none, cookie, key, any = key or cookie) and its
# body cap. The pipeline matches the table in order, refuses a body above the
# cap with 413 before reading a byte, checks the login and then calls the
# route. A refusal is an HttpError: JSON {"error": code, "sentence": ...}
# under /vlc/api/, a one-sentence page elsewhere. An answer is held in
# memory, but for one that names a stream (Response), which is sent chunk by
# chunk. There is no request log, and an error is logged by its class name
# only: a message could name a film or repeat what was typed.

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
AUTH_KINDS = ("none", "cookie", "key", "any")
WRITE_METHODS = ("POST", "PUT", "DELETE")
API_PREFIX = "/vlc/api/"
LOGIN_PATH = "/vlc/login"

LOGIN_SENTENCE = "Log in to the VLC room first."
CROSS_ORIGIN_SENTENCE = "This came from another page; open the VLC room and try again."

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
    503: ("unavailable", "That is not available right now."),
}

# Scripts and styles come from the room's own files only; nothing is loaded
# from anywhere else, and no markup is ever built from data. A film that VLC
# converts is handed to the browser's player piece by piece, which a browser
# counts as media from a "blob:" address; a subtitle's size and a picture's
# turn are set by the script on the elements themselves, which no style
# sheet can do (style-src-attr).
POLICY = ("default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; "
          "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
          "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
SAFE_HEADERS = [("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")]


def log_error_class(error):
    """One line with the error's class only, never its message."""
    print("vlc: error %s" % type(error).__name__, flush=True)


class HttpError(Exception):
    """A refusal: status, code, one sentence for a person, extra headers."""

    def __init__(self, status, code=None, sentence=None, headers=()):
        super().__init__(status)
        default = _SENTENCES.get(status, ("error", "The request failed."))
        self.status = status
        self.code = code or default[0]
        self.sentence = sentence or default[1]
        self.headers = list(headers)


class Response:
    """What a handler answers: status, body bytes, headers. An answer too
    long to hold in memory (a film) names a `stream` instead of a body:
    something to iterate for chunks of bytes that add up to `length`, with a
    close() that the pipeline calls whatever became of the sending."""

    def __init__(self, status=200, body=b"", headers=(), stream=None, length=0):
        self.status = status
        self.body = body
        self.headers = list(headers)
        self.stream = stream
        self.length = length if stream is not None else len(body)

    def add(self, name, value):
        self.headers.append((name, value))
        return self

    def header(self, name):
        for key, value in self.headers:
            if key.lower() == name.lower():
                return value
        return None


def json_response(obj, status=200):
    body = json.dumps(obj, ensure_ascii=True, sort_keys=True).encode("ascii")
    return Response(status, body, [("Content-Type", "application/json")] + SAFE_HEADERS)


def page_response(html, status=200):
    return Response(status, html.encode("utf-8"), [
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Security-Policy", POLICY),
        ("Referrer-Policy", "same-origin")] + SAFE_HEADERS)


def redirect(location):
    return Response(303, b"", [("Location", location)] + SAFE_HEADERS)


def parse_query(text):
    try:
        return urllib.parse.parse_qs(text, keep_blank_values=True, encoding="utf-8",
                                     errors="strict", max_num_fields=FIELDS_MAX)
    except (UnicodeDecodeError, ValueError):
        raise HttpError(400)


class Request:
    """One request as a handler sees it."""

    def __init__(self, method, path, query, headers, params):
        self.method = method
        self.path = path
        self.query = query            # dict: name -> list of str
        self.headers = headers
        self.params = params          # the pattern's named groups
        self.body = b""
        self.session = None           # auth.Session for a valid cookie

    def field(self, name):
        """One field of a posted form, or the empty string."""
        try:
            text = self.body.decode("ascii")
        except UnicodeDecodeError:
            raise HttpError(400)
        values = parse_query(text).get(name)
        return values[0] if values else ""

    def json(self):
        """The body as a JSON object; 400 bad_json otherwise."""
        try:
            value = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            value = None
        if not isinstance(value, dict):
            raise HttpError(400, "bad_json", "The body must be a JSON object.")
        return value


class Route:
    """One row of the routing table."""

    def __init__(self, method, pattern, handler, auth, cap=CAP_FORM):
        if auth not in AUTH_KINDS:
            raise ValueError(auth)
        self.method = method
        self.pattern = re.compile(pattern)
        self.handler = handler
        self.auth = auth
        self.cap = cap


def is_api(path):
    return path.startswith(API_PREFIX)


def authorize(auth, route, req):
    """The bearer key first (key kinds), then the cookie. A missing session is
    the JSON 401 under /vlc/api/ and a redirect to the login elsewhere; a
    write by cookie that the browser does not call same-origin is 403."""
    if route.auth == "none":
        return
    if route.auth in ("key", "any") and auth.check_bearer(req.headers.get("Authorization", "")):
        return
    if route.auth == "key":
        raise HttpError(401, headers=[("WWW-Authenticate", "Bearer")])
    req.session = auth.session_from_headers(req.headers)
    if req.session is None:
        if is_api(req.path):
            raise HttpError(401)
        raise HttpError(303)
    if req.method in WRITE_METHODS and not authmod.same_origin(req.headers):
        raise HttpError(403)


def match(routes, method, path):
    """(route, params) for the first row whose method and pattern match."""
    for route in routes:
        if route.method == method:
            found = route.pattern.fullmatch(path)
            if found is not None:
                return route, found.groupdict()
    raise HttpError(404)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"     # one request per connection
    timeout = 30                      # per socket operation
    app = None                        # set by make_server()
    body_grace = 15.0                 # the body's deadline: 15 s plus
    body_rate = 64 * 1024             # the time at 64 KB/s

    def version_string(self):
        return "vlc"

    def log_message(self, format, *args):
        return                        # no request log

    def log_error(self, format, *args):
        print("vlc: error request", flush=True)

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self._refuse(HttpError(code), (getattr(self, "path", "") or "").partition("?")[0])

    def do_GET(self):
        self._handle()

    do_POST = do_PUT = do_DELETE = do_GET

    def _length(self, route):
        if self.headers.get("Transfer-Encoding") is not None:
            raise HttpError(411)
        values = self.headers.get_all("Content-Length") or []
        if not values:
            return 0
        text = values[0].strip()
        # isascii: a raised 2 passes for a digit, and int() refuses it
        if len(values) != 1 or not (text.isascii() and text.isdigit()) or len(text) > 15:
            raise HttpError(400)
        if int(text) > route.cap:
            raise HttpError(413)
        return int(text)

    def _body(self, length):
        """Exactly `length` bytes against one deadline for the whole body."""
        deadline = time.monotonic() + self.body_grace + length / self.body_rate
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

    def _handle(self):
        path, _, query = self.path.partition("?")
        try:
            if not self.path.startswith("/"):
                raise HttpError(400)
            route, params = match(self.app.routes, self.command, path)
            length = self._length(route) if self.command in WRITE_METHODS else 0
            req = Request(self.command, path, parse_query(query), self.headers, params)
            authorize(self.app.auth, route, req)
            if length:
                req.body = self._body(length)
            resp = route.handler(req)
        except HttpError as error:
            self._refuse(error, path)
            return
        except Exception as error:  # answered as 500, logged by class
            log_error_class(error)
            self._refuse(HttpError(500), path)
            return
        session = req.session
        if session is not None and session.reissue and resp.header("Set-Cookie") is None:
            resp.add("Set-Cookie", authmod.cookie_header(session.token))
        self._send(resp)

    def _refuse(self, error, path):
        from core import pages
        self.close_connection = True
        if error.status == 303:
            resp = redirect(LOGIN_PATH)
        elif is_api(path):
            resp = json_response({"error": error.code, "sentence": error.sentence}, error.status)
        else:
            resp = page_response(pages.error_page(error.sentence), error.status)
        for name, value in error.headers:
            resp.add(name, value)
        self._send(resp)

    def _send(self, resp):
        try:
            self.send_response(resp.status)
            for name, value in resp.headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(resp.length))
            self.send_header("Connection", "close")
            self.end_headers()
            if resp.stream is None:
                self.wfile.write(resp.body)
                return
            try:
                for chunk in resp.stream:
                    self.wfile.write(chunk)
            except OSError:
                # whoever listened went away, or took nothing for `timeout`
                # seconds: a player that has heard enough for now stops
                # reading and asks again for the rest later
                self.close_connection = True
        finally:
            if resp.stream is not None:
                resp.stream.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = True

    def server_bind(self):
        # Skip HTTPServer's reverse lookup of the bind address.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "vlc"
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        log_error_class(sys.exc_info()[1])


def make_server(app, host, port):
    """The server bound to (host, port); port 0 picks a free one."""
    return Server((host, port), type("BoundHandler", (Handler,), {"app": app}))


def install_hooks():
    """Uncaught errors anywhere print one line with the class only."""
    threading.excepthook = lambda args: log_error_class(args.exc_value)
    sys.excepthook = lambda kind, value, traceback: log_error_class(value)
    sys.unraisablehook = lambda unraisable: log_error_class(unraisable.exc_value)
