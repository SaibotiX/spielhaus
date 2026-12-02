# rooms/hub2/app/pdf/routes.py — the pdf feature's own route: the list
# the viewer's "Insert pages" chooser reads.
#
#   GET /hub/documents/<id>/siblings[?all=1]  (cookie, JSON)
#       {documents: [{id, title, ext, size, folder}]}: the PDFs and JPEG
#       or PNG pictures beside the document (with all=1 those of the whole
#       hub), the document itself left out. `folder` is the path text of
#       the document's folder; the chooser shows it as a label.
#
# The viewer page and its files are the static hook's (pdf/viewer.py);
# the viewer's saves come through the files feature's versions route
# (pdf/saves.py). No log line.

from core import routing, web
from pdf import store

DOC = r"/hub/documents/(?P<id>[0-9]{1,12})"


def siblings(req):
    documents = store.documents()
    document_id = int(req.params["id"])
    if documents.get(req.app.db, document_id) is None:
        raise web.HttpError(404)
    try:
        found = documents.siblings(req.app.db, document_id,
                                   all=req.arg("all") == "1")
    except documents.NotFound:
        raise web.HttpError(404) from None
    return web.as_json({"documents": [
        {"id": item["id"], "title": item["title"], "ext": item["ext"],
         "size": item["size"], "folder": item.get("place") or ""}
        for item in found]})


def table():
    return [routing.Route("GET", DOC + "/siblings", siblings, "cookie",
                          fmt="json")]
