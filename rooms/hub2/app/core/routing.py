# rooms/hub2/app/core/routing.py — the rows of the routing table, the
# content-type table of the static files and the static file handler.
#
# main.py matches each request against the App's table in order (every
# feature's routes in feature order, the static files last) and applies
# the row's login kind, body cap and content types before the handler
# runs. A row's pattern is matched with fullmatch against the path (the
# query is not part of it); its named groups become req.params.
#
# Static files live under www/<feature>/<file> and are served at
# /hub/<feature>/<file>. The safety rules: a percent sign, a NUL, a
# backslash or a part starting with a dot is 404 (so no encoded traversal
# and no hidden file); only the extensions of CONTENT_TYPES are served;
# the target is resolved with realpath and must lie inside www/ (a
# symbolic link out is 404); no Range; an hour of caching (the addresses
# carry the code hash's version). An .html file needs a hub cookie. A
# feature's `static` hook (Feature.static) is asked first for every path
# that passed the first rules, so the PDF feature serves its versioned
# viewer tree itself with its own policy and caching through
# serve_file().

import os
import re

from core import web

# The only extensions served from www/; anything else is 404.
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".bcmap": "application/octet-stream",
    ".pfb": "application/octet-stream",
    ".ftl": "text/plain; charset=utf-8",
    ".wasm": "application/wasm",
    ".ttf": "font/ttf",
    ".png": "image/png",
    ".gif": "image/gif",
    ".cur": "image/x-icon",
    ".icc": "application/vnd.iccprofile",
}

CACHE_HOUR = "max-age=3600"
CACHE_YEAR = "max-age=31536000, immutable"

# The static route's pattern: anything under /hub/ but the API.
STATIC_PATTERN = r"/hub/(?P<path>(?!api/)[^?]+)"


class Route:
    """One row of the routing table. `auth` is one of none, cookie,
    cookie+password, key, key-or-cookie, link (a row that exists only on
    the AI link's unix socket, where no other row exists; the AI
    session's bearer token is checked there); `fmt` is html or json (how
    refusals are answered); `cap` and `types` limit the body of a write;
    `refusal` is the route's own sentence for a body of another type (the
    415 before any body byte is read); `stream` hands the handler the
    body as 64 KB chunks (req.chunks) instead of req.body; `fields` is
    the form's field cap (web.FIELDS_MAX unless a route needs more)."""

    KINDS = ("none", "cookie", "cookie+password", "key", "key-or-cookie",
             "link")

    def __init__(self, method, pattern, handler, auth, fmt="html",
                 cap=web.CAP_FORM, types=(web.FORM_TYPE,), stream=False,
                 refusal=None, fields=web.FIELDS_MAX):
        if auth not in self.KINDS:
            raise ValueError(auth)
        if fmt not in ("html", "json"):
            raise ValueError(fmt)
        if method not in ("GET", "POST", "PUT", "DELETE"):
            raise ValueError(method)
        self.method = method
        self.pattern = re.compile(pattern)
        self.handler = handler
        self.auth = auth
        self.fmt = fmt
        self.cap = cap
        self.types = tuple(types)
        self.stream = stream
        self.refusal = refusal
        self.fields = fields


def rel_ok(rel):
    """The first safety rules of a static path (relative to /hub/)."""
    if not rel or "%" in rel or "\x00" in rel or "\\" in rel:
        return False
    return not any(part.startswith(".") or part == ""
                   for part in rel.split("/"))


def serve_file(req, rel, csp=web.CSP, cache=CACHE_HOUR, login=True):
    """The answer for the www file `rel` ("core/style.css"): 404 unless
    its extension is in CONTENT_TYPES and its real path is a regular file
    inside www/; an .html file without a valid cookie is a 303 to the login
    (when `login`). `csp` and `cache` go on the answer."""
    if not rel_ok(rel):
        raise web.HttpError(404)
    ext = os.path.splitext(rel)[1].lower()
    if ext not in CONTENT_TYPES:
        raise web.HttpError(404)
    root = os.path.realpath(req.app.www_dir)
    target = os.path.realpath(os.path.join(root, rel))
    if os.path.commonpath([root, target]) != root or target == root:
        raise web.HttpError(404)
    if not os.path.isfile(target):
        raise web.HttpError(404)
    if login and ext == ".html" and \
            req.app.auth.session_from_headers(req.headers) is None:
        return web.redirect("/hub/login")
    resp = web.Response(200, ctype=CONTENT_TYPES[ext], file=target,
                        csp=csp)
    return resp.add("Cache-Control", cache)


def static_file(req):
    """The static route: the safety rules, then each feature's static
    hook in feature order, then the plain file with the hub's policy."""
    rel = req.params["path"]
    if not rel_ok(rel):
        raise web.HttpError(404)
    for feature in req.app.features:
        if feature.static is not None:
            answer = feature.static(req, rel)
            if answer is not None:
                return answer
    return serve_file(req, rel)


def static_route():
    return Route("GET", STATIC_PATTERN, static_file, "none")


def build_routes(features):
    """The routing table, in match order: every feature's routes in
    feature order, the static files last."""
    table = []
    for feature in features:
        table.extend(feature.routes())
    table.append(static_route())
    return table
