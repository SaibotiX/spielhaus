# rooms/anki/app/api/media.py — the collection's media (the pictures and
# sounds of the cards) for the page, and a file the page attaches to a note.
#
# The files came with decks, and a deck can come from anybody. So a file is
# only ever found by its exact name inside the one media folder (no path, no
# link is followed), and it is answered as something a browser will not run:
# with its kind named by its ending from the table below (a script or a web
# page is sent as plain text), told not to guess another kind, and shut off
# should it be opened as a page of its own. The page fetches a file with the
# login and hands it into the card frame; the frame itself can fetch nothing.

import os
import secrets
import stat
import unicodedata
import urllib.parse

from api.asks import ask
from core import stream
from core.web import HttpError, Response, Route, json_response

NAME_MAX = 255
ATTACH_MAX = 64 * 1024 * 1024
ROOM_FREE = 256 * 1024 * 1024    # bytes that must stay free on the disk
SHUT = "sandbox; default-src 'none'"
TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".bmp": "image/bmp", ".ico": "image/x-icon",
    ".svg": "image/svg+xml", ".tif": "image/tiff", ".tiff": "image/tiff",
    ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg",
    ".wav": "audio/wav", ".flac": "audio/flac", ".m4a": "audio/mp4", ".aac": "audio/aac",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".ogv": "video/ogg",
    ".mkv": "video/x-matroska", ".mov": "video/quicktime",
    ".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2",
    ".pdf": "application/pdf", ".json": "application/json",
    # sent as text: the page gives a script or a style its kind again only
    # inside the card frame
    ".js": "text/plain; charset=utf-8", ".css": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".html": "text/plain; charset=utf-8",
    ".htm": "text/plain; charset=utf-8",
}


def kind_of(name):
    return TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream")


def decoded(text):
    """A percent-encoded name from an address or a header, as text; None
    when it is none."""
    try:
        name = urllib.parse.unquote(text, encoding="utf-8", errors="strict")
    except (UnicodeDecodeError, ValueError):
        return None
    if (not name or len(name.encode("utf-8")) > NAME_MAX or name in (".", "..")
            or any(char in name for char in "/\\\0") or not name.isprintable()):
        return None
    return name


def open_plain(folder, name):
    """(the plain file `name` directly in `folder` opened for reading, its
    size, when it was changed), or None. No link is followed."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        base = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        # O_NONBLOCK: a pipe put in the file's place must not hold the request
        opened = os.open(name, flags | os.O_NONBLOCK, dir_fd=base)
    except OSError:
        return None
    finally:
        os.close(base)
    try:
        info = os.fstat(opened)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("no plain file")
        return os.fdopen(opened, "rb", buffering=0), info.st_size, info.st_mtime_ns
    except OSError:
        os.close(opened)
        return None


def receive(app, req, folder, name, most):
    """Write a request's body into the room's folder `folder` as `name`;
    the path. The folder's free room is looked at first, and a body that
    ends early leaves nothing behind."""
    target = os.path.join(app.settings.data_dir, folder)
    os.makedirs(target, mode=0o700, exist_ok=True)
    if req.length <= 0 or req.length > most:
        raise HttpError(413 if req.length else 400)
    room = os.statvfs(target)
    if room.f_bavail * room.f_frsize < req.length + ROOM_FREE:
        raise HttpError(507)
    path = os.path.join(target, name)
    part = path + ".part"
    try:
        with open(part, "xb") as out:
            for chunk in req.chunks:
                out.write(chunk)
        os.replace(part, path)
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise
    return path


def routes(app):
    sender = stream.Sender(8, "The room is sending as many files as it can; try again.",
                           ("no_file", "The collection has no such file."),
                           "That part lies behind the file's end.")
    folder = os.path.join(app.settings.data_dir, "collection", "collection.media")

    def get(req):
        name = decoded(req.params["name"])
        if name is None:
            raise HttpError(404, "no_file", "The collection has no such file.")
        seen = {}

        def opened():
            for candidate in dict.fromkeys((name, unicodedata.normalize("NFC", name))):
                found = open_plain(folder, candidate)
                if found is not None:
                    seen["tag"] = '"%x-%x"' % (found[1], found[2])
                    return found[0], found[1], kind_of(candidate)
            return None

        answer = sender.answer(opened, req.headers.get("Range", ""))
        answer.add("ETag", seen["tag"]).add("Cache-Control", "private, no-cache")
        answer.add("Content-Security-Policy", SHUT)
        if answer.status == 200 and req.headers.get("If-None-Match", "") == seen["tag"]:
            answer.stream.close()
            return Response(304, b"", [(key, value) for key, value in answer.headers
                                       if key != "Content-Type"])
        return answer

    def attach(req):
        wanted = decoded(req.headers.get("X-Name", ""))
        if wanted is None:
            raise HttpError(400, "bad_name", "The file needs a name.")
        path = receive(app, req, "uploads", secrets.token_hex(16), ATTACH_MAX)
        return json_response(ask(app, "notes.attach", {"path": path, "name": wanted},
                                 changes=True))

    return [
        Route("GET", r"/anki/api/media/(?P<name>[^/]{1,800})", get, "any"),
        Route("POST", r"/anki/api/media", attach, "any", cap=ATTACH_MAX, raw=True),
    ]
