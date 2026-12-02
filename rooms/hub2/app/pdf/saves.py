# rooms/hub2/app/pdf/saves.py — a new version of a PDF sent by the viewer:
# its Save (origin=viewer) and its inserted blank pages (origin=pages).
#
# The files feature owns POST /hub/documents/<id>/versions (a raw body,
# streamed, with its metadata in the query) and hands every request whose
# `origin` is viewer or pages to version_post(). Query: origin, name, base
# (the version the viewer was opened on; required for pages) and for
# pages `after` (0 to 99999: the page the new ones follow), `inserted` (1
# to BLANK_MAX) and `what` (blank: the viewer inserts nothing else), each
# exactly once; every field is checked before a body byte is stored, so a
# refusal stores nothing. Both are a PDF over a PDF: anything else is 415
# with a sentence and the received file is dropped (files.documents.
# add_version refuses it too). The answer is JSON:
# 201 {ok, id, version, stale, current_before, unchanged, sentence} and,
# when another device saved first (a stale base, stored as the newest
# version all the same), make_current: the version that was current
# before. The same file as the current version adds nothing (unchanged).
# Nothing here logs: a title reaches only the user's page.

import re

from core import web
from pdf import store

ORIGINS = ("viewer", "pages")
BLANK_MAX = 20
NOT_UNDERSTOOD = "The request was not understood."
VIEWER_REFUSED = ("The viewer saves only a PDF over a PDF; nothing was "
                  "stored.")
_VERSION = re.compile(r"[0-9]{1,6}")
_AFTER = re.compile(r"[0-9]{1,5}")
_INSERTED = re.compile(r"[1-9][0-9]?")


def refusal(status, sentence):
    """A JSON refusal with the sentence for the user."""
    return web.as_json({"error": web.error_class(status),
                        "sentence": sentence}, status)


def blank_pages(query):
    """(after, inserted) of origin=pages, or ValueError: after, inserted,
    what and base each exactly once, what=blank, 1 to BLANK_MAX pages."""
    if any(len(query.get(name, ())) != 1
           for name in ("after", "inserted", "what", "base")):
        raise ValueError("pages")
    after, inserted, what = (query[name][0].strip()
                             for name in ("after", "inserted", "what"))
    if not (_AFTER.fullmatch(after) and _INSERTED.fullmatch(inserted)) or \
            what != "blank" or not 1 <= int(inserted) <= BLANK_MAX:
        raise ValueError("pages")
    return int(after), int(inserted)


def description(after, inserted):
    """The history line of inserted blank pages: "2 blank pages inserted
    after page 3", "1 blank page inserted before page 1"."""
    where = "before page 1" if after == 0 else "after page %d" % after
    return "%d blank page%s inserted %s" % (
        inserted, "" if inserted == 1 else "s", where)


def answer(document_id, result):
    """The JSON the viewer reads (pemacs-store.js postVersion)."""
    out = {"ok": True, "id": document_id, "version": result["version"],
           "stale": bool(result["stale"]),
           "current_before": result["current_before"],
           "unchanged": bool(result["unchanged"]),
           "sentence": result["sentence"]}
    if out["stale"]:
        out["make_current"] = result["current_before"]
    return web.as_json(out, 201)


def version_post(req):
    """POST /hub/documents/<id>/versions?origin=viewer|pages (handed over
    by the files feature)."""
    documents = store.documents()
    app = req.app
    document_id = int(req.params["id"])
    origin = req.arg("origin")
    base = req.arg("base").strip()
    if origin not in ORIGINS or len(req.query.get("origin", ())) != 1 or \
            (base and not _VERSION.fullmatch(base)) or \
            (origin == "pages" and not base):
        return refusal(400, NOT_UNDERSTOOD)
    after = inserted = None
    if origin == "pages":
        try:
            after, inserted = blank_pages(req.query)
        except ValueError:
            return refusal(400, NOT_UNDERSTOOD)
    doc = documents.get(app.db, document_id)
    if doc is None:
        raise web.HttpError(404)
    if doc.get("ext") != "pdf":
        return refusal(415, VIEWER_REFUSED)
    try:
        received = documents.receive(app, req.chunks, req.arg("name"))
    except documents.UploadRefused as refused:
        return refusal(415, refused.sentence)
    try:
        result = documents.add_version(
            app, document_id, received, origin=origin,
            base=int(base) if base else None,
            description=description(after, inserted) if inserted else "",
            after_page=after, inserted=inserted)
    except documents.NotFound:
        raise web.HttpError(404) from None
    except documents.UploadRefused as refused:
        return refusal(415, refused.sentence)
    except ValueError:
        return refusal(400, NOT_UNDERSTOOD)
    return answer(document_id, result)
