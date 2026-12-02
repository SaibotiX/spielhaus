# rooms/hub2/app/core/web.py — the request and response objects every
# route handler shares, the error classes, the body caps and the page
# policy.
#
# A handler receives a Request and returns a Response; it raises HttpError
# for a refusal. main.py turns an HttpError into the JSON form
# {"error": "<class>"} on JSON routes and into an error page with one
# sentence on page routes. A Response carries the Content-Security-Policy
# it is sent with (`csp`): CSP by default; a feature that serves a page
# with another policy (the PDF viewer and its worker) passes its own, and
# None sends no policy header at all. terminal_csp(host) is the policy of
# the AI terminal's pages (xterm writes inline styles; some browsers
# want the WebSocket address named). A handler that takes the connection over (the
# WebSocket proxy, through req.handler) answers TAKEN, and main.py then
# sends nothing more.

import json
import re
import urllib.parse

from core import pages

# The policy every hub page answers with.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; "
       "img-src 'self' blob: data:; worker-src 'self' blob:; "
       "connect-src 'self'; frame-ancestors 'self'; form-action 'self'; "
       "base-uri 'none'")

# A Host value that may be named in a policy: a name or address and an
# optional port, nothing else.
_HOST_RE = re.compile(r"[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?")


def terminal_csp(host):
    """The policy of the AI terminal's pages: inline styles allowed and
    connect-src naming wss://<host> when `host` (the request's Host) is a
    plain name[:port]; otherwise only 'self'. Framed by hub pages only."""
    connect = "'self'"
    if isinstance(host, str) and _HOST_RE.fullmatch(host):
        connect += " wss://" + host
    return ("default-src 'self'; script-src 'self'; style-src 'self' "
            "'unsafe-inline'; img-src 'self' data:; connect-src %s; "
            "frame-ancestors 'self'; form-action 'self'; base-uri 'none'"
            % connect)


KB = 1024
MB = 1024 * KB
# 64 MB as the room's Caddyfile reads `max_size 64MB` (64,000,000 bytes),
# so the hub's own check is the limit the user meets.
CAP_DOCUMENT = 64 * 1000 * 1000
CAP_FORM = 1 * MB          # forms, JSON and CSV
FIELDS_MAX = 100           # fields of a query or a form (a route may raise it)
CHUNK = 64 * KB

FORM_TYPE = "application/x-www-form-urlencoded"
JSON_TYPE = "application/json"
PDF_TYPE = "application/pdf"
OCTET_TYPE = "application/octet-stream"
# The labels an upload of a file may carry: the type is decided by the
# content, so the client's label is only one of these two.
UPLOAD_TYPES = (PDF_TYPE, OCTET_TYPE)

# The error class names (JSON) and sentences (pages) by status.
_ERRORS = {
    400: ("bad-request", "The request was not understood."),
    401: ("unauthorized", "Please log in first."),
    403: ("forbidden", "This request was refused."),
    404: ("not-found", "There is no page here."),
    405: ("method", "This address does not take that kind of request."),
    408: ("timeout", "The upload took too long and was stopped."),
    409: ("conflict", "This changed in the meantime; reload and try again."),
    411: ("length-required", "The upload needs a known length."),
    413: ("too-large", "The upload is too large."),
    414: ("bad-request", "The address is too long."),
    415: ("unsupported-type", "This kind of file is not accepted."),
    431: ("bad-request", "The request headers are too large."),
    500: ("internal", "Something went wrong; the error was logged."),
    501: ("method", "This address does not take that kind of request."),
    503: ("unavailable", "The hub is not ready; try again in a minute."),
    505: ("bad-request", "The request was not understood."),
}

CROSS_ORIGIN = "cross-origin"
_SPECIAL = {
    CROSS_ORIGIN: "This form came from another page; open the hub and try "
                  "again.",
    "password": "The password was not right; nothing was deleted.",
}


def error_class(status):
    return _ERRORS.get(status, ("error", "The request failed."))[0]


def error_sentence(status, cls=None):
    if cls in _SPECIAL:
        return _SPECIAL[cls]
    return _ERRORS.get(status, ("error", "The request failed."))[1]


class HttpError(Exception):
    """A refusal with its status and, optionally, a specific class and a
    route's own sentence (a JSON answer carries it as `sentence`)."""

    def __init__(self, status, cls=None, headers=(), sentence=None):
        super().__init__(status)
        self.status = status
        self.cls = cls or error_class(status)
        self.headers = list(headers)
        self.sentence = sentence


class Response:
    """What a handler answers. `body` is bytes, or `file` names a file to
    stream (its size is taken when it is sent; `temporary` marks one that
    main.py unlinks as soon as it has opened it). `csp` is the policy
    header to send: CSP by default, a feature's own text, or None for
    none."""

    def __init__(self, status=200, body=b"", ctype=None, headers=(),
                 file=None, csp=CSP, temporary=False):
        self.status = status
        self.body = body
        self.ctype = ctype
        self.headers = list(headers)
        self.file = file
        self.csp = csp
        self.temporary = temporary

    def add(self, name, value):
        self.headers.append((name, value))
        return self


# The answer of a handler that took the connection over (the WebSocket
# proxy): main.py sends nothing and closes.
TAKEN = Response(0)


def html(page, status=200):
    resp = Response(status, page.encode("utf-8"), "text/html; charset=utf-8")
    return resp.add("Cache-Control", "no-store")


def as_json(value, status=200):
    body = json.dumps(value, ensure_ascii=True, sort_keys=True).encode("ascii")
    resp = Response(status, body, "application/json")
    return resp.add("Cache-Control", "no-store")


def text(body, ctype="text/plain; charset=utf-8", status=200):
    """A text answer (CSV, ICS, plain text) that is never cached."""
    data = body.encode("utf-8") if isinstance(body, str) else body
    return Response(status, data, ctype).add("Cache-Control", "no-store")


def redirect(location):
    resp = Response(303, b"", None)
    resp.add("Location", location)
    return resp.add("Cache-Control", "no-store")


def attachment(resp, filename):
    """`resp` with a Content-Disposition that saves it as `filename`
    (ASCII letters, digits, dot, dash and underscore only)."""
    safe = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "._-")
                   else "_" for ch in filename)[:120] or "download"
    return resp.add("Content-Disposition", 'attachment; filename="%s"' % safe)


def error_response(status, cls, fmt, menu=False, sentence=None):
    """The answer for a refusal on a JSON or a page route; the page has
    the menu only when the caller knows a login stands behind the request
    (`menu=True`). `sentence`, a route's own, replaces the status's
    sentence (and a JSON answer carries it)."""
    if fmt == "json":
        return as_json({"error": cls, "sentence": sentence} if sentence
                       else {"error": cls}, status)
    sentence = sentence or error_sentence(status, cls)
    return html(pages.error_page(status, sentence, menu=menu), status)


class Request:
    """One request as the handlers see it."""

    def __init__(self, app, method, path, query, headers, params,
                 handler=None):
        self.app = app
        self.method = method
        self.path = path
        self.query = query            # dict: name -> list of str
        self.headers = headers
        self.params = params          # the route pattern's named groups
        self.body = None              # bytes, for routes that read it whole
        self.chunks = None            # an iterator, for streamed routes
        self.length = None            # the declared body length of a write
        self.session = None           # auth.Session when a cookie was valid
        self.via_key = False          # authenticated by the bearer key
        self.fields = FIELDS_MAX      # the form's field cap (Route.fields)
        self.handler = handler        # the connection's handler (WebSocket)
        self.agent = None             # the AI session row (link routes)

    def arg(self, name, default=""):
        values = self.query.get(name)
        return values[0] if values else default

    def form(self):
        return parse_form(self.body or b"", self.fields)

    def json(self):
        return parse_json(self.body or b"")

    def wants_json(self):
        """True when the caller's script asked for JSON."""
        return "application/json" in (self.headers.get("Accept") or "")


def parse_query(text, fields=FIELDS_MAX):
    """A query string as name -> list of values; 400 on bad UTF-8 or more
    than `fields` fields."""
    try:
        return urllib.parse.parse_qs(text, keep_blank_values=True,
                                     encoding="utf-8", errors="strict",
                                     max_num_fields=fields)
    except (UnicodeDecodeError, ValueError):
        raise HttpError(400)


def parse_form(body, fields=FIELDS_MAX):
    try:
        decoded = body.decode("ascii")
    except UnicodeDecodeError:
        raise HttpError(400)
    return parse_query(decoded, fields)


def form_value(form, name, default=""):
    """The first value of a parsed form's field, stripped."""
    values = form.get(name)
    return values[0].strip() if values else default


def parse_json(body):
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise HttpError(400)


def media_type(header_value):
    """`text/html; charset=x` -> `text/html`."""
    return (header_value or "").split(";", 1)[0].strip().lower()
