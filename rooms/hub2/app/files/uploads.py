# rooms/hub2/app/files/uploads.py — the uploads: a new file (the page's
# script and the key API: the raw file as the body), a new version of a
# file, and the plain form that works without a script.
#
# A raw upload carries its metadata percent-encoded in the query string:
# `name` (the file's own name: the default title and the ending where the
# content allows several), `title`, `folder` (an id; empty: the root),
# `path` (folders to make below `folder`, "A/B", as a folder picker sends
# a file's relative place) and `collision` (ask, both or version; empty:
# the default in Settings). Everything that can be refused without the
# body is refused before it is read: the size against the largest upload
# in Settings, the folder, the path's names. The answer is JSON: 201
# {ok, id, version, created}, 409 {error: "conflict", id, version,
# sentence, choices} when a file of that title and type is in the folder
# and the choice is "ask", else the refusal with its sentence.
# A new version (POST /hub/documents/<id>/versions) with origin=upload
# (the file page's form) is answered here; origin=viewer or pages belongs
# to the PDF viewer, whose handler (pdf.saves.version_post) takes the
# request as it is, imported inside the handler.
# The plain form (POST /hub/files/upload, multipart/form-data) stores every
# file it carries into the folder of its `folder` field (sent before the
# files) and answers with a redirect back to the list.

import re

from core import routing, web
from files import common, documents, filetypes, folders, multipart

_VERSION = re.compile(r"[0-9]{1,6}")
NOT_UNDERSTOOD = "The request was not understood."
VIEWER_GONE = "The viewer's saves are not available."
DOC = r"/hub/documents/(?P<id>[0-9]{1,12})"


def _too_large(req):
    limit = common.upload_limit(req.app)
    if req.length is not None and req.length > limit:
        return common.json_refusal(413, common.REFUSED["large"])
    return None


def _path_names(text):
    """The cleaned folder names of a relative path ("A/B/"); Invalid for a
    refused name."""
    return [folders.clean_name(part) for part in
            text.replace("\\", "/").split("/") if part.strip()]


def _collision(app, text):
    if text in documents.COLLISIONS:
        return text
    if text:
        raise ValueError(text)
    return common.collision_default(app)


def _conflict(found):
    return web.as_json({"error": "conflict", "id": found.id,
                        "version": found.version, "sentence": found.sentence,
                        "choices": ["version", "both", "skip"]}, 409)


def raw_upload(req):
    """A new file from a raw body (the page's script and the key API)."""
    app = req.app
    refusal = _too_large(req)
    if refusal is not None:
        return refusal
    try:
        collision = _collision(app, req.arg("collision"))
        folder = common.parse_id(req.arg("folder"))
    except ValueError:
        return common.json_refusal(400, NOT_UNDERSTOOD)
    if folder is not None and folders.get(app.db, folder) is None:
        return common.json_refusal(400, folders.SENTENCES["gone"])
    title = req.arg("title").strip()
    if title and documents.clean_title(title) is None:
        return common.json_refusal(400, common.REFUSED["title"])
    try:
        names = _path_names(req.arg("path"))
    except folders.Invalid as invalid:
        return common.json_refusal(400, invalid.sentence)
    try:
        received = documents.receive(app, req.chunks, req.arg("name"),
                                     limit=common.upload_limit(app))
    except documents.UploadRefused as refused:
        return common.json_refusal(415, refused.sentence)
    try:
        if names:
            folder = folders.ensure(app, names, parent=folder)
        stored = documents.store(app, received, folder=folder,
                                 title=title or None, collision=collision)
    except documents.Collision as found:
        return _conflict(found)
    except folders.Invalid as invalid:
        documents.discard(received)
        return common.json_refusal(400, invalid.sentence)
    return web.as_json({"ok": True, "id": stored.id,
                        "version": stored.version, "created": stored.created,
                        "folder": folder}, 201)


def version_upload(req):
    """A new version: origin=upload here, viewer and pages handed to the
    PDF viewer's handler."""
    origin = req.arg("origin") or "upload"
    if origin in ("viewer", "pages"):
        try:
            from pdf import saves
            handler = saves.version_post
        except (ImportError, AttributeError):
            return common.json_refusal(400, VIEWER_GONE)
        return handler(req)
    app = req.app
    base = req.arg("base").strip()
    if origin != "upload" or (base and not _VERSION.fullmatch(base)):
        return common.json_refusal(400, NOT_UNDERSTOOD)
    doc_id = int(req.params["id"])
    if documents.get(app.db, doc_id) is None:
        raise web.HttpError(404)
    refusal = _too_large(req)
    if refusal is not None:
        return refusal
    try:
        received = documents.receive(app, req.chunks, req.arg("name"),
                                     limit=common.upload_limit(app))
    except documents.UploadRefused as refused:
        return common.json_refusal(415, refused.sentence)
    try:
        answer = documents.add_version(app, doc_id, received, origin="upload",
                                       base=int(base) if base else None)
    except documents.NotFound:
        raise web.HttpError(404) from None
    return web.as_json(answer, 201)


def form_upload(req):
    """The plain upload form (multipart/form-data): every file into the
    folder of its `folder` field; a redirect back to the list."""
    app = req.app
    default = "/hub/files"
    fields = {}
    stored = 0
    refused = ""
    if req.length is not None and req.length > common.upload_limit(app):
        return common.back_to(None, refused="large")
    try:
        boundary = multipart.boundary_of(req.headers.get("Content-Type"))
        for part in multipart.parts(req.chunks, boundary):
            if part.filename is None:
                if part.name in ("folder", "back") and part.name not in fields:
                    fields[part.name] = part.text()
                continue
            if not part.filename:
                continue
            outcome = _store_part(app, part, fields)
            if outcome == "stored":
                stored += 1
            else:
                refused = outcome
    except multipart.Malformed:
        refused = refused or "form"
    form = {"back": [fields.get("back", "")]}
    try:
        default = common.folder_url(common.parse_id(fields.get("folder")))
    except ValueError:
        pass
    if refused:
        return common.return_to(form, default, refused=refused)
    if not stored:
        return common.return_to(form, default, refused="nofile")
    return common.return_to(form, default, done="uploaded")


def _store_part(app, part, fields):
    """One file of the plain form: "stored" or a refused key."""
    try:
        folder = common.parse_id(fields.get("folder"))
    except ValueError:
        part.drain()
        return "place"
    if folder is not None and folders.get(app.db, folder) is None:
        part.drain()
        return "gone"
    try:
        received = documents.receive(app, part.data, part.filename,
                                     limit=common.upload_limit(app))
    except documents.UploadRefused as refused:
        part.drain()
        return "large" if refused.sentence.startswith("The file is larger") \
            else "file"
    collision = common.collision_default(app)
    try:
        documents.store(app, received, folder=folder, collision=collision)
    except documents.Collision:
        return "collision"
    except (folders.Invalid, ValueError):
        return "title"
    return "stored"


def routes():
    Route = routing.Route
    upload = dict(cap=web.CAP_DOCUMENT, types=web.UPLOAD_TYPES, stream=True,
                  fmt="json", refusal=filetypes.REFUSED)
    return [
        Route("POST", r"/hub/documents", raw_upload, "cookie", **upload),
        Route("POST", DOC + "/versions", version_upload, "cookie", **upload),
        Route("POST", r"/hub/api/files/upload", raw_upload, "key", **upload),
        Route("POST", r"/hub/files/upload", form_upload, "cookie",
              cap=web.CAP_DOCUMENT, types=("multipart/form-data",),
              stream=True),
    ]
