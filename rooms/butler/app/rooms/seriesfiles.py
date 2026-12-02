# rooms/butler/app/rooms/seriesfiles.py — the files of the series room as
# its care errands (rooms/seriescare.py) need them: which files a scope
# holds and how a "would" names them, deleting them, and the files an
# import by hand can choose from: those of a finished download, or those
# that lie at one place of the library (rooms/seriesimport.py). No errand
# lives here.
#
# A file is named by the room's own id and shown by its name inside the
# series' folder, its size and its quality; a path outside the library and
# a download's id stay inside the butler (a file to import goes out as a
# handle, core/handles.py).

from core import client as clientmod
from core import shape, sure, tally

from rooms import arrcare
from rooms import seriesparts as parts

STORE, ROOM = parts.STORE, parts.ROOM
FILES_NAMED = 8
LIBRARY = "/library/"                   # where every room sees the library


def named(series):
    return shape.titled(shape.clean(series.get("title"), 120) or "a series",
                        series.get("year"))


def labels(rows):
    return [parts.label(row.get("seasonNumber"), row.get("episodeNumber"))
            for row in sorted(rows, key=lambda r: (
                shape.whole(r.get("seasonNumber"), 0),
                shape.whole(r.get("episodeNumber"), 0)))]


def of_scope(app, scope, every):
    """The files the scope's episodes have: the room's file rows, each
    with "holds": the labels of every episode in that file (a file can
    hold two episodes, also one outside the scope)."""
    wanted = None
    if scope.season is not None:
        wanted = {shape.whole(row.get("episodeFileId")) for row in scope.mine(every)
                  if row.get("hasFile")} - {None, 0}
    held = {}
    for row in every:
        held.setdefault(shape.whole(row.get("episodeFileId")), []).append(row)
    found = []
    for row in clientmod.as_list(STORE.get(app, "/episodefile",
                                           {"seriesId": scope.ident}, timeout=60.0)):
        ident = row.get("id")
        if type(ident) is int and (wanted is None or ident in wanted):
            found.append(dict(row, holds=labels(held.get(ident, []))))
    return found


def of_episodes(app, ident, rows, every):
    """The files the episodes `rows` have, whatever seasons they are in
    (the same shape as of_scope gives)."""
    wanted = {shape.whole(row.get("episodeFileId")) for row in rows
              if row.get("hasFile")} - {None, 0}
    return [row for row in of_scope(app, _Whole(ident), every)
            if row["id"] in wanted] if wanted else []


class _Whole:
    """What of_scope needs to know of a scope that is a whole series."""

    season = None

    def __init__(self, ident):
        self.ident = ident


def mark(files):
    """A short text that changes when the set of files does."""
    return tally.fingerprint(sorted(row["id"] for row in files))[:12]


def what(kind, name, files, **more):
    """The "would" row for files that go: how many, how much, and the
    first of them by name."""
    shown, rest = shape.capped(files, FILES_NAMED)
    return sure.what(
        kind, name, files=len(files) or None,
        size=shape.size(sum(shape.whole(row.get("size"), 0) for row in files))
        if files else None,
        holds=[{key: value for key, value in {
            "name": shape.clean(row.get("relativePath"), 200),
            "size": shape.size(row.get("size")),
            "quality": shape.clean(shape.field(row, "quality", "quality", "name"), 40),
            "episodes": row.get("holds") or None}.items() if value is not None}
            for row in shown] or None,
        files_more=rest or None, **more)


def delete(app, files):
    """Delete files from the disk (the room has no recycle bin); how many
    were there to delete."""
    gone = 0
    for row in files:
        answer = STORE.delete(app, "/episodefile/%d" % row["id"], also=(404,))
        gone += answer.status != 404
    return gone


def own(app, ident):
    """The paths of the files the series has as its own, as the room
    writes them."""
    return {row["path"] for row in clientmod.as_list(STORE.get(
        app, "/episodefile", {"seriesId": ident}, timeout=60.0))
        if isinstance(row.get("path"), str)}


def candidates(app, ident, download_ids, every, place=None):
    """The video files of finished downloads as the room's import by hand
    sees them, each behind a handle: [{"file", "name", "size", "quality",
    "match", "problems"}]. "match" names the episodes the room itself
    takes the file for, when it takes it for this series; the handle keeps
    them. The room is asked by the download alone: asked with a series it
    would list the series' own folder instead.
    With `place` (the checked parts of a path in the library, as the Files
    room names it) the files that lie there instead, less those the series
    has as its own already: the room is asked by that folder alone, a row
    of another place is passed over, and the handle keeps the place."""
    known = {row["id"]: row for row in every if type(row.get("id")) is int}
    asks = [({"downloadId": download}, download) for download in download_ids]
    have, root = set(), None
    if place:
        root = LIBRARY + "/".join(place)
        asks = [({"folder": root}, None)]
        have = own(app, ident)
    found = []
    for query, download in asks:
        for row in clientmod.as_list(STORE.get(app, "/manualimport", dict(
                query, filterExistingFiles="false"), timeout=120.0)):
            path = row.get("path")
            if (not isinstance(path, str)
                    or not path.lower().endswith(arrcare.VIDEO)):
                continue
            if place and (path in have or ".." in path.split("/")
                          or not (path == root or path.startswith(root + "/"))):
                continue
            matched = [known[one["id"]]
                       for one in clientmod.as_list(row.get("episodes"))
                       if type(one.get("id")) is int and one["id"] in known] \
                if shape.field(row, "series", "id") == ident else []
            wanted = {"path": path,
                      "indexerFlags": shape.whole(row.get("indexerFlags"), 0)}
            if download:
                wanted["downloadId"] = download
            for name in ("quality", "languages", "releaseGroup", "releaseType"):
                if row.get(name) is not None:
                    wanted[name] = row[name]
            problems = [arrcare.no_address(item.get("reason"), 200)
                        for item in clientmod.as_list(row.get("rejections"))]
            shown = {key: value for key, value in {
                "name": shape.clean(row.get("relativePath") or row.get("name"), 200)
                or "a file",
                "size": shape.size(row.get("size")),
                "quality": shape.clean(shape.field(row, "quality", "quality",
                                                   "name"), 40),
                "match": labels(matched) or None,
                "problems": [line for line in problems if line] or None,
            }.items() if value is not None}
            # "shown": what an import in another file's place says comes in
            kept = {"import": wanted, "shown": shown, "mark": {
                "seriesId": ident, "episodeIds": [one["id"] for one in matched]}}
            if place:
                kept["place"] = "/".join(place)
            found.append(dict({"file": app.handles.put(ROOM, kept)}, **shown))
    return found
