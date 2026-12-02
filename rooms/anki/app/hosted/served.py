# rooms/anki/app/hosted/served.py — Anki's own pages, served from the
# official build as they are: a deck's options, the statistics and a card's
# history are web pages inside the build (one small start page and its
# script files), the same ones the desktop program opens in its windows.
#
# The desktop program serves them at the root of an address of its own
# (/_app/... for the files, /_anki/<method> for their calls). The room has
# one address for everything and lives under /anki, so the pages are served
# under /anki/pages, and exactly two places of the build are rewritten for
# that, each found by an exact piece of text:
#   - in the start page: the base path, and the /_app/ addresses of its
#     scripts and its style sheet;
#   - in the one script that posts the pages' calls: the address it posts to.
# The start page's own check line for its one inline script is replaced by
# the room's policy with the script's new hash. When a newer build no longer
# has these pieces of text, nothing is guessed: the pages are switched off
# (`fit` is False, `why` says what was missing) and the rest of the room
# works without them.
#
# The files are read into memory once at start: a request can only name a
# file that was found then, so no request touches the disk.

import base64
import hashlib
import os
import re
import stat

from core.web import HttpError, Response, Route, page_response

BASE = "/anki/pages"
ROUTES = r"graphs|deck-options/[0-9]{1,16}|card-info/[0-9]{1,16}"
TYPES = {".mjs": "text/javascript; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json"}
FILE = re.compile(r"_app/(?:version\.json|immutable/[a-z]+/[A-Za-z0-9_.-]+\.(?:mjs|js|css))")
TOTAL_MAX = 64 * 1024 * 1024
_META = re.compile(rb"<meta http-equiv=\"content-security-policy\" content=\"script-src 'self' "
                   rb"'sha256-[A-Za-z0-9+/=]+'\">\s*")
_ICON = re.compile(rb"<link rel=\"icon\" href=\"/favicon.ico\" />\s*")
_SCRIPT = re.compile(rb"<script>(.*?)</script>", re.S)
_BASE_LINE = b'base: ""'
_POSTS = b"`/_anki/${"

# Scripts: the build's own files and the start page's one inline script (by
# its hash). Styles also inline: the pages set styles from their scripts.
_POLICY = ("default-src 'self'; script-src 'self' 'sha256-%s'; style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
           "frame-src 'none'; frame-ancestors 'self'; form-action 'none'; base-uri 'none'")


class Unfit(Exception):
    """The build's pages are not shaped as this file expects."""


def _one(text, piece, what):
    if text.count(piece) != 1:
        raise Unfit("the start page has %d of %s" % (text.count(piece), what))


def rewrite_index(index):
    """(the start page for /anki/pages, its policy)."""
    index, metas = _META.subn(b"", index)
    if metas != 1:
        raise Unfit("the start page has no check line for its script")
    index = _ICON.sub(b"", index)
    _one(index, _BASE_LINE, "the base path")
    if len(_SCRIPT.findall(index)) != 1:
        raise Unfit("the start page has not exactly one inline script")
    index = index.replace(_BASE_LINE, b'base: "%s"' % BASE.encode("ascii"))
    index = index.replace(b'"/_app/', b'"%s/_app/' % BASE.encode("ascii"))
    if b'"/_app/' in index or b"'/_app/" in index:
        raise Unfit("the start page names a file in a way that was not rewritten")
    script = _SCRIPT.search(index).group(1)
    digest = base64.b64encode(hashlib.sha256(script).digest()).decode("ascii")
    return index, _POLICY % digest


class Hosted:
    def __init__(self, build):
        self.fit = False
        self.why = "Anki itself was not handed in to the room yet."
        self._index = b""
        self._policy = ""
        self._files = {}
        if not build.installed():
            return
        try:
            self._load(os.path.join(build.web, "sveltekit"))
            self.fit = True
            self.why = ""
        except (OSError, Unfit) as error:
            self._files = {}
            self.why = ("This build of Anki has its own pages in another shape than the room "
                        "knows (%s)." % (error if isinstance(error, Unfit) else "a file is missing"))

    def _load(self, root):
        with open(os.path.join(root, "index.html"), "rb") as handle:
            self._index, self._policy = rewrite_index(handle.read())
        total, posts = 0, 0
        for current, dirs, names in os.walk(os.path.join(root, "_app")):
            dirs.sort()
            for name in sorted(names):
                full = os.path.join(current, name)
                path = os.path.relpath(full, root).replace(os.sep, "/")
                kind = TYPES.get(os.path.splitext(name)[1])
                if kind is None or not FILE.fullmatch(path) \
                        or not stat.S_ISREG(os.lstat(full).st_mode):
                    continue
                with open(full, "rb") as handle:
                    body = handle.read()
                total += len(body)
                if total > TOTAL_MAX:
                    raise Unfit("the pages' files are larger than the room takes")
                if _POSTS in body:
                    posts += body.count(_POSTS)
                    body = body.replace(_POSTS, b"`%s/_anki/${" % BASE.encode("ascii"))
                self._files[path] = (body, kind, '"%s"' % hashlib.sha256(body).hexdigest()[:32])
        if posts != 1:
            raise Unfit("%d places post the pages' calls" % posts)

    def page(self, req):
        if not self.fit:
            raise HttpError(503, "no_pages", self.why)
        return page_response(self._index.decode("utf-8"), policy=self._policy)

    def file(self, req):
        found = self._files.get(req.params["path"])
        if found is None:
            raise HttpError(404)
        body, kind, etag = found
        cache = "no-cache" if req.params["path"].endswith(".json") else \
            "private, max-age=31536000, immutable"
        headers = [("ETag", etag), ("Cache-Control", cache), ("X-Content-Type-Options", "nosniff")]
        if req.headers.get("If-None-Match", "") == etag:
            return Response(304, b"", headers)
        return Response(200, body, [("Content-Type", kind)] + headers)


def routes(app):
    hosted = app.hosted
    return [
        # the files are the public build's own and hold nothing of the user's
        Route("GET", BASE + r"/(?P<path>_app/[A-Za-z0-9_./-]{1,200})", hosted.file, "none"),
        Route("GET", BASE + r"/(?:%s)" % ROUTES, hosted.page, "cookie"),
    ]
