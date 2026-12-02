# rooms/hub2/app/files/docroutes.py — the routes of one stored file: its
# page, its bytes, rename and note, move, delete, the versions' restore
# and delete, and the unpack of a zip.
#
# The file is served as the hub always served a stored document: a PDF
# and an image inline, UTF-8 text inline as text/plain, a web page inline
# under its sandbox policy, everything else as a download named after its
# title with `Content-Security-Policy: sandbox`; `?download=1` makes any of
# them a download. A kept version (`?v=<n>`) is cached a day (its bytes
# never change), the unpinned address never; `Accept-Ranges: none` on
# every answer; `X-Hub-Version` names the version served (the viewer sends
# it back as the base of a Save). main.py streams the file after the
# handler returns, without the database lock, with its Content-Length.
# "Make current" answers a form with 303 and a script that asks for JSON
# with {ok, version}. The deletes run behind the hub password (route kind
# cookie+password). Writes answer a redirect with a done or refused key.

import re

from core import pages, routing, web
from files import common, docpage, documents, filetypes, folders, unpack

_VERSION = re.compile(r"[0-9]{1,6}")
DOC = r"/hub/documents/(?P<id>[0-9]{1,12})"


def _document(req):
    doc = documents.get(req.app.db, int(req.params["id"]))
    if doc is None:
        raise web.HttpError(404)
    return doc


def _message(req):
    if req.arg("done") == "unpacked":
        counts = [(req.arg(key), word) for key, word in (
            ("added", "added"), ("updated", "updated with a new version"),
            ("unchanged", "unchanged"), ("skipped", "skipped"))]
        said = ["%s %s" % (n, word) for n, word in counts
                if _VERSION.fullmatch(n)]
        return pages.notice("Unpacked: " + ", ".join(said) + "." if said
                            else "Unpacked.")
    return common.messages(req)


def document_page(req):
    doc = _document(req)
    return web.html(docpage.page(req.app, doc, message=_message(req)))


def document_file(req):
    """The current version, or version ?v=<n>; ?download=1 saves it."""
    app = req.app
    number = req.arg("v")
    if number and not _VERSION.fullmatch(number):
        raise web.HttpError(404)
    doc_id = int(req.params["id"])
    found = documents.file_for(app, doc_id, int(number) if number else None)
    doc = documents.get(app.db, doc_id)
    if found is None or doc is None:
        raise web.HttpError(404)
    path, version = found
    ext, ctype = version["ext"], version["ctype"]
    served = filetypes.content_type(ext, ctype)
    if filetypes.is_inline(ext, ctype) and req.arg("download") != "1":
        policy = filetypes.served_policy(ext) or web.CSP
        resp = web.Response(200, ctype=served, file=path, csp=policy)
        resp.add("Content-Disposition", "inline")
    else:
        resp = web.Response(200, ctype=served, file=path, csp="sandbox")
        resp.add("Content-Disposition", "attachment; filename*=" +
                 common.download_name(doc["title"], ext))
    resp.add("Accept-Ranges", "none")
    resp.add("X-Hub-Version", str(version["number"]))
    caching = "private, max-age=86400" if number else "private, no-store"
    return resp.add("Cache-Control", caching)


def document_edit(req):
    """The page's "Rename or add a note": title and note."""
    app = req.app
    doc = _document(req)
    form = req.form()
    typed = {key: common.first(form, key) for key in ("title", "note")}
    try:
        documents.update(app, doc["id"], title=typed["title"],
                         note=typed["note"])
    except documents.NotFound:
        raise web.HttpError(404) from None
    except documents.Invalid as invalid:
        return web.html(docpage.page(app, doc, error=invalid.sentence,
                                     typed=typed), 400)
    return web.redirect(common.document_url(doc["id"], {"done": "saved"}))


def document_rename(req):
    """A row menu's Rename: the title only; back to the list."""
    doc = _document(req)
    form = req.form()
    default = common.folder_url(doc["folder"])
    try:
        documents.update(req.app, doc["id"], title=common.first(form,
                                                                "title"))
    except documents.NotFound:
        raise web.HttpError(404) from None
    except documents.Invalid:
        return common.return_to(form, default, refused="title")
    return common.return_to(form, default, done="renamed")


def document_move(req):
    """The page's "Move to": `to` is a folder id or empty (the root)."""
    doc = _document(req)
    form = req.form()
    try:
        target = common.parse_id(common.first(form, "to"))
    except ValueError:
        return web.redirect(common.document_url(doc["id"],
                                                {"refused": "place"}))
    try:
        documents.update(req.app, doc["id"], folder=target)
    except documents.Invalid as invalid:
        return web.redirect(common.document_url(
            doc["id"], {"refused": common.refusal_key(invalid.sentence)}))
    return web.redirect(common.document_url(doc["id"], {"done": "moved"}))


def document_delete(req):
    """Every version and its unused files (the password was checked); back
    to the list the form came from, else to the file's folder."""
    doc = _document(req)
    try:
        documents.delete(req.app, doc["id"])
    except documents.NotFound:
        raise web.HttpError(404) from None
    form = req.form()
    default = common.folder_url(doc["folder"])
    if common.first(form, "back").startswith(common.document_url(doc["id"])):
        form = {}
    return common.return_to(form, default, done="deleted")


def _number(req):
    return int(req.params["n"])


def version_restore(req):
    """"Make current"; JSON {ok, version} for a script."""
    doc = _document(req)
    try:
        number = documents.restore(req.app, doc["id"], _number(req))
    except documents.NotFound:
        raise web.HttpError(404) from None
    if req.wants_json():
        return web.as_json({"ok": True, "id": doc["id"], "version": number})
    return web.redirect(common.document_url(doc["id"], {"done": "restored"}))


def version_delete(req):
    """One version; its file when unused (the password was checked)."""
    doc = _document(req)
    try:
        documents.delete_version(req.app, doc["id"], _number(req))
    except documents.NotFound:
        raise web.HttpError(404) from None
    except documents.Invalid:
        return web.redirect(common.document_url(doc["id"],
                                                {"refused": "only"}))
    return web.redirect(common.document_url(doc["id"],
                                            {"done": "version-deleted"}))


def document_unpack(req):
    """A zip's files beside it; the counts on the page."""
    app = req.app
    doc = _document(req)
    try:
        counts = unpack.unpack(app, doc["id"])
    except documents.NotFound:
        raise web.HttpError(404) from None
    except (unpack.Refused, folders.Invalid) as refused:
        return web.html(docpage.page(app, doc, error=refused.sentence), 400)
    query = {"done": "unpacked"}
    query.update({k: str(v) for k, v in counts.items()})
    return web.redirect(common.document_url(doc["id"], query))


def routes():
    Route = routing.Route
    version = DOC + r"/versions/(?P<n>[0-9]{1,6})"
    return [
        Route("GET", DOC, document_page, "cookie"),
        Route("GET", DOC + "/file", document_file, "cookie"),
        Route("POST", DOC + "/edit", document_edit, "cookie"),
        Route("POST", DOC + "/rename", document_rename, "cookie"),
        Route("POST", DOC + "/move", document_move, "cookie"),
        Route("POST", DOC + "/delete", document_delete, "cookie+password"),
        Route("POST", DOC + "/unpack", document_unpack, "cookie"),
        Route("POST", version + "/restore", version_restore, "cookie"),
        Route("POST", version + "/delete", version_delete,
              "cookie+password"),
    ]
