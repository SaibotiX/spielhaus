# rooms/hub2/app/files/api.py — the files' JSON twins for the API key
# (the user's scripts): the tree, the delete and the sweep.
# The upload is uploads.raw_upload under /hub/api/files/upload.
#
# GET /hub/api/files/tree: {"folders": [{id, parent, name, path}],
# "documents": [{id, title, folder, ext, size, version, sha256, updated}]}.
# POST /hub/api/files/delete with JSON {"kind": "doc"|"folder", "id": n,
# "recursive": true|false}: the key stands for the user, so a folder with
# contents goes with recursive true (no password: the key is the
# credential). POST /hub/api/files/sweep runs the documents sweep now and
# answers its counts.

from core import routing, web
from files import documents, folders, storedfiles


def tree(req):
    db = req.app.db
    paths = dict(folders.all_paths(db))
    found = [{"id": f["id"], "parent": f["parent"], "name": f["name"],
              "path": paths.get(f["id"], "")}
             for f in db.dicts("SELECT id, parent, name FROM folders "
                               "ORDER BY id")]
    docs = [{"id": d["id"], "title": d["title"], "folder": d["folder"],
             "ext": d["ext"], "size": d["size"], "version": d["version"],
             "sha256": d["sha256"], "updated": d["updated"]}
            for d in documents.every(db)]
    return web.as_json({"folders": found, "documents": docs})


def delete(req):
    value = req.json()
    if not isinstance(value, dict) or value.get("kind") not in ("doc",
                                                                "folder"):
        raise web.HttpError(400)
    item_id = value.get("id")
    if not isinstance(item_id, int) or isinstance(item_id, bool) or \
            item_id < 1:
        raise web.HttpError(400)
    try:
        if value["kind"] == "doc":
            documents.delete(req.app, item_id)
        else:
            folders.delete(req.app, item_id,
                           recursive=value.get("recursive") is True)
    except documents.NotFound:
        raise web.HttpError(404) from None
    except folders.Invalid as invalid:
        status = 404 if invalid.key == "gone" else 409
        return web.as_json({"error": web.error_class(status),
                            "sentence": invalid.sentence}, status)
    return web.as_json({"ok": True})


def sweep(req):
    counts = storedfiles.sweep(req.app.db, req.app.data_dir)
    return web.as_json(dict(counts, ok=True))


def routes():
    Route = routing.Route
    return [
        Route("GET", r"/hub/api/files/tree", tree, "key", fmt="json"),
        Route("POST", r"/hub/api/files/delete", delete, "key", fmt="json",
              types=(web.JSON_TYPE,)),
        Route("POST", r"/hub/api/files/sweep", sweep, "key", fmt="json",
              types=(web.JSON_TYPE, web.FORM_TYPE)),
    ]
