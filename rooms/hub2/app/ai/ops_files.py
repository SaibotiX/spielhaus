# rooms/hub2/app/ai/ops_files.py — the file ops of the AI link (hub
# sessions only): the tree, the search, a file's facts and bytes, a new
# file, a new version, a folder made, renames, moves and notes. A folder
# is named by its id or by its path text "A / B" (made when missing where
# that makes sense); null or "" is the top of Files. Nothing here deletes
# a file, a folder or a version. Stored files keep their versions (at
# most ten, the original never pruned). file_answer() is shared with the
# PDF ops: the stored file as the answer of an --out call.

import urllib.parse

from core import web
from files import documents, filetypes, folders, storedfiles

from ai.opkit import Op, Refused

FOUND_MAX = 200
SEARCH_MAX = 200
ID_MAX = 10 ** 12
VERSION_NOTE = "Saved by the AI terminal."
FOLDER_HELP = ("A folder is its id, or its path text like \"Projects / Reports\" "
               "(made when missing); null or \"\" is the top of Files.")


def gone():
    return Refused("unknown_file", "There is no file with that id.", 404)


def folder_gone():
    return Refused("unknown_folder", "There is no folder with that id.", 404)


def doc_row(ctx, doc_id):
    row = documents.get(ctx.app.db, doc_id)
    if row is None:
        raise gone()
    return row


def place(ctx, name, required=True, make=True):
    """The folder id (None: the top) an argument names: an id, or path
    text made when missing (when `make`)."""
    if required and not ctx.args.has(name):
        ctx.args.get(name, True)
    value = ctx.args.raw(name)
    if value is None or value == "":
        return None
    if type(value) is int:
        if folders.get(ctx.app.db, value) is None:
            raise folder_gone()
        return value
    if not isinstance(value, str) or len(value) > 1000:
        raise Refused("bad_args", "Give “%s” as a folder id or a path like "
                      "\"A / B\"." % name)
    names = [part.strip() for part in value.split("/") if part.strip()]
    if not names:
        return None
    try:
        if make:
            return folders.ensure(ctx.app, names)
    except folders.Invalid as invalid:
        raise Refused("invalid", invalid.sentence) from None
    found = folders.find(ctx.app.db, names)
    if found is None:
        raise folder_gone()
    return found


def _paths(ctx):
    return dict(folders.all_paths(ctx.app.db))


def _doc(row, paths):
    return {"id": row["id"], "title": row["title"], "ext": row["ext"],
            "folder": row["folder"], "path": paths.get(row["folder"], ""),
            "size": row["size"], "version": row["version"],
            "updated": row["updated"]}


def file_answer(ctx, doc_id, number):
    row = doc_row(ctx, doc_id)
    found = documents.file_for(ctx.app, doc_id, number)
    if found is None:
        raise Refused("unknown_version", "That version does not exist.",
                      404)
    path, version = found
    name = "%s.%s" % (row["title"], version["ext"])
    resp = web.Response(200, ctype=version["ctype"], file=path, csp=None)
    resp.add("X-Hub-Name", urllib.parse.quote(name, safe=""))
    resp.add("X-Hub-Version", str(version["number"]))
    return resp.add("Cache-Control", "no-store")


def receive(ctx, name):
    """The uploaded body as a Received; Refused when the hub does not
    store that kind of file."""
    try:
        return documents.receive(ctx.app, ctx.chunks or (), name,
                                 limit=web.CAP_DOCUMENT)
    except documents.UploadRefused as refused:
        raise Refused("refused_file", refused.sentence, 415) from None


def discard(received):
    documents.discard(received)


def store(ctx, received, folder, title, collision):
    try:
        stored = documents.store(ctx.app, received, folder=folder,
                                 title=title or None, origin="upload",
                                 collision=collision)
    except documents.Collision as collision_error:
        raise Refused("exists", collision_error.sentence + " Use collision "
                      "\"both\" or \"version\".", 409) from None
    except (documents.Invalid, ValueError) as invalid:
        raise Refused("invalid", getattr(invalid, "sentence", None) or
                      "The file was not stored.") from None
    return {"id": stored.id, "version": stored.version,
            "created": stored.created}


# --- the ops ---------------------------------------------------------------------

def tree(ctx):
    db = ctx.app.db
    paths = _paths(ctx)
    found = [{"id": f["id"], "parent": f["parent"], "name": f["name"],
              "path": paths.get(f["id"], "")}
             for f in db.dicts("SELECT id, parent, name FROM folders "
                               "ORDER BY id")]
    return {"folders": found,
            "files": [_doc(d, paths) for d in documents.every(db)]}


def search(ctx):
    query = " ".join(ctx.args.text("q", SEARCH_MAX).split())
    kind = ctx.args.choice("type", tuple(filetypes.GROUP_WORDS), None)
    words = storedfiles.fold(query).split()
    db = ctx.app.db
    paths = _paths(ctx)
    found_folders = []
    if not kind:
        found_folders = [{"id": f["id"], "name": f["name"],
                          "path": paths.get(f["id"], "")}
                         for f in db.dicts("SELECT id, name FROM folders "
                                           "ORDER BY id")
                         if all(w in storedfiles.fold(f["name"])
                                for w in words)]
    docs = []
    for doc in documents.every(db):
        if kind and filetypes.group(doc["ext"]) != kind:
            continue
        haystack = storedfiles.fold(doc["title"] + "." + doc["ext"])
        if all(w in haystack for w in words):
            docs.append(_doc(doc, paths))
    return {"folders": found_folders[:FOUND_MAX], "files": docs[:FOUND_MAX],
            "more": len(docs) > FOUND_MAX or len(found_folders) > FOUND_MAX}


def info(ctx):
    return info_of(ctx, doc_row(ctx, ctx.args.whole("id", 1, ID_MAX)))


def info_of(ctx, row):
    """A file's facts, note and versions (files.info, pdf.info)."""
    doc_id = row["id"]
    out = _doc(row, _paths(ctx))
    out["note"] = row["note"]
    out["kind"] = filetypes.label(row["ext"])
    out["versions"] = [{"number": v["number"], "ext": v["ext"],
                        "size": v["size"], "origin": v["origin"],
                        "created": v["created"],
                        "description": v["description"]}
                       for v in documents.versions(ctx.app.db, doc_id)]
    return out


def get(ctx):
    return file_answer(ctx, ctx.args.whole("id", 1, ID_MAX),
                       ctx.args.whole("version", 1, ID_MAX, required=False))


def put(ctx):
    name = ctx.args.text("name", 255)
    title = ctx.args.text("title", documents.MAX_TITLE, required=False)
    collision = ctx.args.choice("collision", documents.COLLISIONS, "both")
    received = receive(ctx, name)
    try:
        folder = place(ctx, "folder", required=False)
    except Refused:
        documents.discard(received)
        raise
    return store(ctx, received, folder, title, collision)


def new_version(ctx, doc_id, received):
    try:
        result = documents.add_version(ctx.app, doc_id, received,
                                       origin="upload",
                                       description=VERSION_NOTE)
    except documents.NotFound:
        raise gone() from None
    except documents.UploadRefused as refused:
        raise Refused("refused_file", refused.sentence, 415) from None
    return {"id": doc_id, "version": result["version"],
            "unchanged": result["unchanged"], "sentence": result["sentence"]}


def version(ctx):
    doc_id = ctx.args.whole("id", 1, ID_MAX)
    row = doc_row(ctx, doc_id)
    return new_version(ctx, doc_id, receive(ctx, "upload." + row["ext"]))


def mkdir(ctx):
    ctx.args.text("path", 1000)
    folder = place(ctx, "path")
    return {"id": folder, "path": folders.path_text(ctx.app.db, folder)}


def _update(ctx, **changes):
    doc_id = ctx.args.whole("id", 1, ID_MAX)
    try:
        documents.update(ctx.app, doc_id, **changes)
    except documents.NotFound:
        raise gone() from None
    except documents.Invalid as invalid:
        raise Refused("invalid", invalid.sentence) from None
    return _doc(doc_row(ctx, doc_id), _paths(ctx))


def rename(ctx):
    return _update(ctx, title=ctx.args.text("title", documents.MAX_TITLE))


def move(ctx):
    return _update(ctx, folder=place(ctx, "folder"))


def note(ctx):
    return _update(ctx, note=ctx.args.text("note", documents.MAX_NOTE,
                                           required=False))


def folder_rename(ctx):
    folder = ctx.args.whole("id", 1, ID_MAX)
    try:
        folders.rename(ctx.app, folder, ctx.args.text("name", 80))
    except folders.Invalid as invalid:
        if invalid.key == "gone":
            raise folder_gone() from None
        raise Refused("invalid", invalid.sentence) from None
    return {"id": folder, "path": folders.path_text(ctx.app.db, folder)}


def folder_move(ctx):
    folder = ctx.args.whole("id", 1, ID_MAX)
    parent = place(ctx, "parent")
    try:
        folders.move(ctx.app, folder, parent)
    except folders.Invalid as invalid:
        if invalid.key == "gone":
            raise folder_gone() from None
        raise Refused("invalid", invalid.sentence) from None
    return {"id": folder, "path": folders.path_text(ctx.app.db, folder)}


OPS = [
    Op("files.tree", tree, "", "Every folder (id, parent, name, path) and "
       "every file (id, title, ext, folder, path, size, version)."),
    Op("files.search", search, '\'{"q": "invoice 2030", "type": "pdf"}\'',
       "Files whose title holds every word (and folders whose name does); "
       "\"type\" is pdf, text, web, image, office or zip.",
       keys=("q", "type")),
    Op("files.info", info, '\'{"id": 12}\'', "One file's facts, its note "
       "and its versions.", keys=("id",)),
    Op("files.get", get, '\'{"id": 12, "version": 2}\'',
       "Save a file (the current version, or \"version\") to PATH.",
       mode="file", keys=("id", "version"),
       example="hub files.get '{\"id\": 12}' --out notes.pdf"),
    Op("files.put", put, '\'{"name": "summary.pdf", "folder": "Projects / '
       'Reports", "title": "Summary"}\'',
       "Store PATH as a new file; \"name\" is its file name (the ending "
       "counts), the title defaults to the name without its ending.",
       mode="upload", keys=("name", "folder", "title", "collision"),
       details=[FOLDER_HELP, "\"collision\": \"both\" (default: a second "
                "file of the same title), \"version\" (a new version of "
                "it) or \"ask\" (refused when the title is taken)."],
       example="hub files.put '{\"name\": \"plan.md\", \"folder\": "
               "\"Notes\"}' --file plan.md"),
    Op("files.version", version, '\'{"id": 12}\'',
       "PATH becomes the newest version of file 12 (the old ones stay in "
       "its history).", mode="upload", keys=("id",)),
    Op("files.mkdir", mkdir, '\'{"path": "Projects / Reports / Drafts"}\'',
       "Make a folder and every missing folder above it.", keys=("path",)),
    Op("files.rename", rename, '\'{"id": 12, "title": "Report 2029"}\'',
       "A file's new title.", keys=("id", "title")),
    Op("files.move", move, '\'{"id": 12, "folder": "Archive / 2029"}\'',
       "Move a file into a folder.", keys=("id", "folder"),
       details=[FOLDER_HELP]),
    Op("files.note", note, '\'{"id": 12, "note": "Chapter 4 missing"}\'',
       "A file's note (at most 1,000 characters; \"\" clears it).",
       keys=("id", "note")),
    Op("folders.rename", folder_rename, '\'{"id": 3, "name": "Reports"}\'',
       "A folder's new name.", keys=("id", "name")),
    Op("folders.move", folder_move, '\'{"id": 3, "parent": "Work"}\'',
       "Move a folder (with everything in it) into another one.",
       keys=("id", "parent"), details=[FOLDER_HELP]),
]
