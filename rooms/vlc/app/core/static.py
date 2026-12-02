# rooms/vlc/app/core/static.py — the page's files (rooms/vlc/www: the
# player's modules and its style sheets), read into memory once
# at start and answered at /vlc/www/<path>.
#
# Reading once is the fence: a request can only name a file that was found
# at start, by its exact path, so no request ever touches the disk and no
# path can climb out of www. The folder is mounted read-only and the room is
# restarted when the code changes (init.sh), so memory never goes stale.
# Every answer carries an ETag; the browser asks again each time
# (no-cache) and gets a short 304 while the file is the same.

import hashlib
import os
import re
import stat

from core.web import HttpError, Response, Route

TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json"}
# Lower-case names only: a path means the same on every file system.
_NAME = r"[a-z0-9][a-z0-9_-]*"
SERVED = re.compile(r"(?:%s/)*%s\.(?:js|css|json)" % (_NAME, _NAME))
ROUTE = r"/vlc/www/(?P<path>[a-z0-9/_.-]{1,200})"
LICENCE = "LICENSE-"                 # a licence text (player/LICENSE-presets.txt): kept in www, never served


class BadName(Exception):
    """A file under www whose name the room would never serve."""


class Files:
    """Every served file of one folder: path -> (body, content type, ETag)."""

    def __init__(self, root):
        self._files = {}
        for current, dirs, names in os.walk(root):
            dirs.sort()
            for name in sorted(names):
                full = os.path.join(current, name)
                if not stat.S_ISREG(os.lstat(full).st_mode):
                    continue
                if name.startswith(LICENCE):
                    continue                 # the licence text of third-party data beside it, not served
                path = os.path.relpath(full, root).replace(os.sep, "/")
                kind = TYPES.get(os.path.splitext(name)[1])
                if kind is None or not SERVED.fullmatch(path):
                    # a page asking for it would get a 404 that explains nothing
                    raise BadName("www/%s: only lower-case .js, .css and .json files" % path)
                with open(full, "rb") as handle:
                    body = handle.read()
                etag = '"%s"' % hashlib.sha256(body).hexdigest()[:32]
                self._files[path] = (body, kind, etag)

    def paths(self):
        return sorted(self._files)

    def body(self, path):
        """The bytes of one file, or None."""
        found = self._files.get(path)
        return found[0] if found else None

    def answer(self, req):
        found = self._files.get(req.params["path"])
        if found is None:
            raise HttpError(404)
        body, kind, etag = found
        headers = [("ETag", etag), ("Cache-Control", "no-cache"),
                   ("X-Content-Type-Options", "nosniff")]
        if req.headers.get("If-None-Match", "") == etag:
            return Response(304, b"", headers)
        return Response(200, body, [("Content-Type", kind)] + headers)


def routes(app):
    return [Route("GET", ROUTE, app.files.answer, "none")]
