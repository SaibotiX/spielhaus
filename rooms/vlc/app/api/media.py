# rooms/vlc/app/api/media.py — one film or song.
#
#   GET /vlc/api/media/<id>            what it is and holds: its name, what
#                                      VLC says about it (length, picture,
#                                      sound tracks), its subtitles, its
#                                      chapters, where it was left
#   GET /vlc/api/files/<id>            the file as it lies in the library,
#                                      whole or the part a Range header
#                                      names: for what a browser plays by
#                                      itself
#   GET /vlc/api/art/<id>              its picture (a poster, a cover)
#   GET /vlc/api/subtitles/<id>/<n>    the words of its n-th subtitle, for
#                                      the page to show over the picture
#                                      (?at=<second the film stands at>
#                                      &since=<cues the page has already>)
#   GET /vlc/api/pictures/<id>         how many pictures the film itself
#                                      holds between two of its seconds
#                                      (?from=&to=): what a run through VLC
#                                      is measured against (tools/
#                                      playcheck.py). Matroska films only.

from core import ranges
from core.web import HttpError, Response, Route, json_response
from matroska import blocks, ebml
from matroska.ebml import Bad

ID = r"(?P<id>[0-9a-f]{16})"
AT_A_TIME = 6                # a film that plays holds a place or two, a jump in it one more
ART_MOST = 8 * 1024 * 1024
GONE = "This is no longer in the house's library."
BUSY = "Too many films are being fetched at once. Close a player and try again."
BEYOND = "The file is shorter than that."
NO_ART = "There is no picture for this."
NO_WORDS = "This subtitle cannot be shown as text; VLC can draw it into the picture."
NO_COUNT = "The room cannot count this film's pictures: it reads only Matroska films itself."
STRETCH_MOST = 900.0         # seconds of a film whose pictures are counted in one call
# a picture is told by how it begins, never by its name
_PICTURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def _picture_type(data):
    for front, kind in _PICTURES:
        if data.startswith(front):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _number(text, least, most, default):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return default
    return value if least <= value <= most else default


def routes(app):
    sender = ranges.Sender(AT_A_TIME, BUSY, ("no_file", GONE), BEYOND)

    def about(req):
        ident = req.params["id"]
        found = app.library.find(ident)
        if found is None:
            raise HttpError(404, "no_file", GONE)
        shelf, entry = found
        opened = app.library.open(ident)
        if opened is None:
            raise HttpError(404, "no_file", GONE)
        opened[0].close()
        facts = app.facts.of(ident)
        index = app.facts.index(ident) if facts and facts.get("matroska") else None
        return json_response({
            "id": entry.id, "title": entry.title, "kind": entry.kind, "shelf": shelf.id,
            "type": opened[3] if opened[3] != "application/octet-stream" else "",
            "size": opened[1], "picture": entry.picture is not None, "facts": facts,
            "subtitles": app.subtitles.offered(ident, facts),
            "chapters": [[round(second, 3), name] for second, name in index.chapters] if index else [],
            "place": app.places.of(ident)})

    def file(req):
        def open_file():
            opened = app.library.open(req.params["id"])
            return None if opened is None else (opened[0], opened[1], opened[3])
        return sender.answer(open_file, req.headers.get("Range"))

    def art(req):
        found = app.library.find(req.params["id"])
        opened = app.library.open_beside(req.params["id"], found[1].picture) if found else None
        if opened is None:
            raise HttpError(404, "no_art", NO_ART)
        handle, size = opened[0], opened[1]
        try:
            data = handle.read(ART_MOST + 1) if size <= ART_MOST else b""
        finally:
            handle.close()
        kind = _picture_type(data)
        if kind is None or len(data) > ART_MOST:
            raise HttpError(404, "no_art", NO_ART)
        return Response(200, data, [("Content-Type", kind), ("X-Content-Type-Options", "nosniff"),
                                    ("Cache-Control", "private, max-age=3600")])

    def words(req):
        ident = req.params["id"]
        at = _number((req.query.get("at") or [""])[0], 0, 1e7, 0.0)
        since = int(_number((req.query.get("since") or [""])[0], 0, 1e6, 0))
        found = app.subtitles.words(ident, int(req.params["n"]), app.facts.of(ident), at, since)
        if found is None:
            raise HttpError(404, "no_words", NO_WORDS)
        return json_response(found)

    def pictures(req):
        ident = req.params["id"]
        first = _number((req.query.get("from") or [""])[0], 0, 1e7, 0.0)
        last = min(_number((req.query.get("to") or [""])[0], 0, 1e7, first), first + STRETCH_MOST)
        facts = app.facts.of(ident)
        index = app.facts.index(ident) if facts and facts.get("matroska") else None
        track = index.picture() if index is not None else None
        opened = app.library.open(ident) if track is not None else None
        if opened is None:
            raise HttpError(404, "no_count", NO_COUNT)
        try:
            entry = index.entry_before(first)
            file = ebml.File(opened[0], opened[1])
            count = sum(1 for second in blocks.moments(file, index, track, entry[1] if entry else None, last)
                        if first <= second < last)
        except (Bad, OSError):
            raise HttpError(404, "no_count", NO_COUNT)
        finally:
            opened[0].close()
        return json_response({"count": count, "from": first, "to": last})

    return [
        Route("GET", r"/vlc/api/pictures/" + ID, pictures, "any"),
        Route("GET", r"/vlc/api/media/" + ID, about, "any"),
        Route("GET", r"/vlc/api/files/" + ID, file, "any"),
        Route("GET", r"/vlc/api/art/" + ID, art, "any"),
        Route("GET", r"/vlc/api/subtitles/" + ID + r"/(?P<n>[0-9]{1,3})", words, "any"),
    ]
