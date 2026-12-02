# rooms/hub2/app/files/documents.py — the stored documents and their
# versions: receiving an upload, storing it, versions with restore, the
# deletes and the reads. Other features call this module (the PDF viewer
# for versions and files, the dump import for store).
#
# receive() streams the body in 64 KB chunks into a private file under
# tmp/ while hashing it; filetypes.recognise() decides by content what it
# is (or refuses it, nothing staying behind). store() and add_version()
# move the file to documents/<sha256>.<ext> with os.replace and record it
# in one write transaction (storetx.placed), so the sweep never sees half a
# write; the directory is synced after the rename. A stored file is
# unlinked only when no version names it, under the same lock, and the
# WAL is checkpointed after a delete. At most ten versions: an eleventh
# removes the oldest after the original, never the original; numbers are
# never reused (documents.last_number). "Make current" (restore) adds a
# version naming the old file, no copy. A new document, or one moved to
# another folder, takes `position` max + 10 among the files of its folder.

import collections
import hashlib
import os
import re
import secrets

from core import db as dbmod
from files import filetypes, folders, storedfiles, storetx

MAX_VERSIONS = storetx.MAX_VERSIONS
MAX_TITLE = 200
MAX_NOTE = 1000
DESCRIPTION_MAX = storetx.DESCRIPTION_MAX
ORIGINS = ("upload", "viewer", "restore", "pages", "text", "unpack", "dump")
STORE_ORIGINS = ("upload", "text", "unpack", "dump")
COLLISIONS = ("ask", "both", "version")
SIBLINGS_MAX = 100
SIBLINGS_ALL = 300
SIBLING_ENDINGS = ("pdf", "jpg", "png")
KEEP = object()            # update(): leave the folder as it is

Invalid = folders.Invalid
Received = collections.namedtuple("Received", "tmp_path sha256 size kind name")
Stored = collections.namedtuple("Stored", "id version created")

VIEWER_REFUSED = ("The viewer saves only a PDF over a PDF; nothing was "
                  "stored.")
COLLISION = "There is already a file called “%s” in this folder."

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_NOTE_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")


class UploadRefused(Exception):
    """The body is not a file the hub stores; `sentence` says why."""

    def __init__(self, sentence=filetypes.REFUSED):
        super().__init__(sentence)
        self.sentence = sentence


class NotFound(Exception):
    """No such document or version."""


class Collision(Exception):
    """A file of that title and type is in the folder already; nothing was
    stored. `id` is that document, `version` its current number."""

    def __init__(self, id, version, sentence):
        super().__init__(sentence)
        self.id = id
        self.version = version
        self.sentence = sentence


def _now(app):
    return dbmod.utc_now_text(app.wall_clock())


# --- values --------------------------------------------------------------------

def clean_title(value):
    """A title: normalised, control characters removed, trimmed, 1 to 200
    characters; None when unacceptable."""
    value = _CONTROL.sub("", storedfiles.nfc(value)).strip()
    if not value or len(value) > MAX_TITLE:
        return None
    return value


def clean_note(value):
    """A short note: line breaks kept, other control characters removed,
    at most 1,000 characters; None when longer."""
    value = _NOTE_CONTROL.sub("", storedfiles.nfc(value).replace("\r\n",
                                                                 "\n"))
    value = value.strip()
    return value if len(value) <= MAX_NOTE else None


# --- receiving -----------------------------------------------------------------

def receive(app, chunks, name, limit=None):
    """Stream `chunks` into a private file under tmp/ while hashing it,
    then recognise it by content (the client's file `name` picks only the
    ending where the content allows several). Returns a Received; raises
    UploadRefused with the sentence for the user (also past `limit` bytes).
    Any failure removes the temporary file."""
    tmp_path = os.path.join(app.data_dir, "tmp",
                            secrets.token_hex(16) + ".part")
    digest = hashlib.sha256()
    size = 0
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            for chunk in chunks:
                size += len(chunk)
                if limit is not None and size > limit:
                    raise UploadRefused("The file is larger than %d MB."
                                        % (limit // 1000000))
                digest.update(chunk)
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            kind = filetypes.recognise(tmp_path, name)
        except filetypes.Refused as refused:
            raise UploadRefused(refused.sentence) from None
        return Received(tmp_path, digest.hexdigest(), size, kind, name or "")
    except BaseException:
        storedfiles.unlink_quietly(tmp_path)
        raise


def discard(received):
    """Drop a received file that will not be stored (a no-op once it was
    stored: the temporary file is gone then)."""
    storedfiles.unlink_quietly(received.tmp_path)


def _new_version_body(app, doc_id, received, origin, base, description,
                      after_page, inserted, result):
    """The transaction body of add_version (also used by store's
    collision="version"); fills `result`."""
    now_text = _now(app)

    def body(tx):
        if tx.execute("SELECT 1 FROM documents WHERE id = ?",
                      (doc_id,)).fetchone() is None:
            raise NotFound()
        current = storetx.current_tx(tx, doc_id)
        if origin in ("viewer", "pages") and (current is None or
                                              current["ext"] != "pdf"):
            raise UploadRefused(VIEWER_REFUSED)
        before = current["number"] if current is not None else 0
        result.update(ok=True, id=doc_id, version=before, stale=False,
                      current_before=before, unchanged=False, removed=0)
        if current is not None and current["sha256"] == received.sha256 \
                and current["ext"] == received.kind.ext:
            result["unchanged"] = True
            result["sentence"] = ("Nothing changed: this file is version %d "
                                  "already." % before)
            return
        number = storetx.add_version_tx(
            tx, doc_id, received, origin, now_text, description=description,
            after_page=after_page, inserted=inserted)
        stale = base is not None and base != before
        result["removed"] = storetx.cap_tx(tx, app.data_dir, doc_id)
        result.update(version=number, stale=stale)
        if stale:
            result["make_current"] = before
            result["sentence"] = (
                "Version %d was saved by another device or tab before yours; "
                "both are in the history." % before)
        else:
            result["sentence"] = "Saved as version %d." % number
    return body


# --- writing -------------------------------------------------------------------

def store(app, received, *, folder=None, title=None, origin="upload",
          collision="ask", description=""):
    """A new document in `folder` (an id, None: the root) with `received`
    as version 1, titled `title` (default: the received file's name
    without its ending). `collision` decides what happens when a file of
    that title and type is in the folder: "ask" raises Collision (nothing
    stored), "both" stores a second one, "version" adds the file as a new
    version of the existing one. Returns Stored(id, version, created);
    created is False when it became a version. Raises Collision, Invalid
    or ValueError; the received file is dropped on any refusal."""
    try:
        if origin not in STORE_ORIGINS or collision not in COLLISIONS:
            raise ValueError(origin if origin not in STORE_ORIGINS
                             else collision)
        title = clean_title(title if title else
                            filetypes.default_title(received.name))
        if title is None:
            raise Invalid("Give the file a title of 1 to 200 characters.")
    except (ValueError, Invalid):
        discard(received)
        raise
    now_text = _now(app)
    outcome = {}

    def body(tx):
        if folder is not None and tx.execute(
                "SELECT 1 FROM folders WHERE id = ?",
                (folder,)).fetchone() is None:
            raise Invalid(folders.SENTENCES["gone"])
        found = None if collision == "both" else \
            storetx.collision_tx(tx, folder, title, received.kind.ext)
        if found is not None and collision == "ask":
            raise Collision(found[0], found[1], COLLISION % title)
        if found is not None:
            result = {}
            _new_version_body(app, found[0], received, origin, None,
                              description, None, None, result)(tx)
            outcome.update(id=found[0], version=result["version"],
                           created=False, removed=result["removed"])
            return
        doc_id = tx.execute(
            "INSERT INTO documents (title, folder, note, last_number, "
            "position, created, updated) VALUES (?, ?, '', 0, (SELECT "
            "ifnull(max(position), 0) + 10 FROM documents WHERE "
            "ifnull(folder, 0) = ifnull(?, 0)), ?, ?)",
            (title, folder, folder, now_text, now_text)).lastrowid
        number = storetx.add_version_tx(tx, doc_id, received, origin,
                                        now_text, description=description)
        outcome.update(id=doc_id, version=number, created=True, removed=0)

    storetx.placed(app, received, body)
    if outcome.get("removed"):
        app.db.checkpoint()
    return Stored(outcome["id"], outcome["version"], outcome["created"])


def add_version(app, doc_id, received, *, origin, base=None, description="",
                after_page=None, inserted=None):
    """`received` becomes the document's newest version. The viewer's
    origins (viewer, pages) take only a PDF over a PDF (UploadRefused).
    `base` is the version the page was opened on: when another version
    came in between, the file is still stored as the newest and the answer
    says so (stale, make_current). The same file as the current version
    adds nothing (unchanged). Returns {ok, id, version, stale,
    current_before, unchanged, sentence[, make_current]}. Raises NotFound,
    UploadRefused or ValueError; the received file is dropped then."""
    try:
        if origin not in ORIGINS or origin == "restore":
            raise ValueError(origin)
        if origin in ("viewer", "pages") and received.kind.ext != "pdf":
            raise UploadRefused(VIEWER_REFUSED)
    except (ValueError, UploadRefused):
        discard(received)
        raise
    result = {}
    storetx.placed(app, received, _new_version_body(
        app, doc_id, received, origin, base, description, after_page,
        inserted, result))
    if result.pop("removed", 0):
        app.db.checkpoint()
    return result


def restore(app, doc_id, number):
    """"Make current": a new version naming version `number`'s file (no
    copy). Returns the new number; NotFound when either is gone."""
    with app.db.write() as tx:
        old = tx.execute("SELECT * FROM document_versions WHERE document = ? "
                         "AND number = ?", (doc_id, number)).fetchone()
        if old is None:
            raise NotFound()
        kind = filetypes.Kind(old["ext"], old["ctype"], False)
        again = Received(None, old["sha256"], old["size"], kind, "")
        new = storetx.add_version_tx(tx, doc_id, again, "restore",
                                     _now(app), restored_from=number)
        removed = storetx.cap_tx(tx, app.data_dir, doc_id)
    if removed:
        app.db.checkpoint()
    return new


def delete_version(app, doc_id, number):
    """One version goes; its file when no other version names it. The
    only version cannot go (Invalid); NotFound when it is gone."""
    with app.db.write() as tx:
        rows = storetx.versions_tx(tx, doc_id)
        victim = next((r for r in rows if r["number"] == number), None)
        if victim is None:
            raise NotFound()
        if len(rows) == 1:
            raise Invalid("This is the only version; delete the file "
                          "instead.")
        tx.execute("DELETE FROM document_versions WHERE id = ?",
                   (victim["id"],))
        storedfiles.drop_unreferenced_tx(
            tx, app.data_dir, [(victim["sha256"], victim["ext"])])
    app.db.checkpoint()


def delete_tx(tx, data_dir, doc_id):
    """Inside a write transaction: the document, every version and each
    file no other version names."""
    rows = storetx.versions_tx(tx, doc_id)
    if tx.execute("DELETE FROM documents WHERE id = ?",
                  (doc_id,)).rowcount != 1:
        raise NotFound()
    storedfiles.drop_unreferenced_tx(
        tx, data_dir, {(r["sha256"], r["ext"]) for r in rows})


def delete(app, doc_id):
    """The document and every version; NotFound when it is gone."""
    with app.db.write() as tx:
        delete_tx(tx, app.data_dir, doc_id)
    app.db.checkpoint()


def move_tx(tx, doc_id, folder, now_text):
    """Inside a write transaction: the document into `folder` (None: the
    root), last among its files; nothing when it is there already."""
    row = tx.execute("SELECT folder FROM documents WHERE id = ?",
                     (doc_id,)).fetchone()
    if row is None:
        raise NotFound()
    if folder is not None and tx.execute(
            "SELECT 1 FROM folders WHERE id = ?",
            (folder,)).fetchone() is None:
        raise Invalid(folders.SENTENCES["gone"])
    if row["folder"] == folder:
        return
    tx.execute("UPDATE documents SET folder = ?, updated = ?, position = "
               "(SELECT ifnull(max(position), 0) + 10 FROM documents WHERE "
               "ifnull(folder, 0) = ifnull(?, 0)) WHERE id = ?",
               (folder, now_text, folder, doc_id))


def update(app, doc_id, title=None, note=None, folder=KEEP):
    """Change the title, the note and/or the folder (None: the root; leave
    it out to keep it). Raises NotFound or Invalid."""
    if title is not None:
        title = clean_title(title)
        if title is None:
            raise Invalid("The title must be 1 to 200 characters.")
    if note is not None:
        note = clean_note(note)
        if note is None:
            raise Invalid("The note may be at most 1,000 characters.")
    now_text = _now(app)
    with app.db.write() as tx:
        if tx.execute("SELECT 1 FROM documents WHERE id = ?",
                      (doc_id,)).fetchone() is None:
            raise NotFound()
        if title is not None:
            tx.execute("UPDATE documents SET title = ?, updated = ? WHERE "
                       "id = ?", (title, now_text, doc_id))
        if note is not None:
            tx.execute("UPDATE documents SET note = ?, updated = ? WHERE "
                       "id = ?", (note, now_text, doc_id))
        if folder is not KEEP:
            move_tx(tx, doc_id, folder, now_text)


# --- reading -------------------------------------------------------------------

CURRENT = ("SELECT d.id, d.title, d.folder, d.note, d.position, d.created, "
           "d.updated, v.number AS version, v.sha256, v.ext, v.ctype, "
           "v.size, v.created AS saved, (SELECT count(*) FROM "
           "document_versions WHERE document = d.id) AS versions FROM "
           "documents d JOIN document_versions v ON v.document = d.id AND "
           "v.number = (SELECT max(number) FROM document_versions WHERE "
           "document = d.id) ")


def get(db, doc_id):
    """A document with its current version's fields (id, title, folder,
    note, ext, ctype, size, version, sha256, updated, created, saved,
    position, versions), or None."""
    row = db.one(CURRENT + "WHERE d.id = ?", (doc_id,))
    return None if row is None else dict(row)


def versions(db, doc_id):
    """Every version of a document (all columns), newest first."""
    return db.dicts("SELECT * FROM document_versions WHERE document = ? "
                    "ORDER BY number DESC", (doc_id,))


def file_for(app, doc_id, number=None):
    """(path, version dict) of a document's current version or version
    `number`; None when there is none or its stored file is missing."""
    if number is None:
        row = app.db.one("SELECT * FROM document_versions WHERE document = ? "
                         "ORDER BY number DESC LIMIT 1", (doc_id,))
    else:
        row = app.db.one("SELECT * FROM document_versions WHERE document = ? "
                         "AND number = ?", (doc_id, number))
    if row is None:
        return None
    path = storedfiles.stored_path(app.data_dir, row["sha256"], row["ext"])
    return (path, dict(row)) if os.path.isfile(path) else None


def in_folder(db, folder_id):
    """The documents of a folder (None: the root) with their current
    version, in the user's order (position, then id)."""
    return db.dicts(CURRENT + "WHERE ifnull(d.folder, 0) = ifnull(?, 0) "
                    "ORDER BY d.position, d.id", (folder_id,))


def every(db):
    """Every document with its current version (the search)."""
    return db.dicts(CURRENT + "ORDER BY d.id")


def find(db, folder_id, title, ext, exclude=()):
    """The document of that folder whose title (normalised, without case) and
    current type match, leaving out the ids in `exclude`; None."""
    wanted = storedfiles.fold(title)
    for row in in_folder(db, folder_id):
        if row["ext"] == ext and storedfiles.fold(row["title"]) == wanted \
                and row["id"] not in exclude:
            return row
    return None


def siblings(db, doc_id, all=False):
    """The PDFs (and JPEG/PNG pictures, which the viewer inserts as pages)
    of the same folder, the document itself left out, newest first, at
    most 100; with `all` those of every folder, at most 300. Each is
    {id, title, ext, size, folder, place} with `place` the folder's path
    text ("" at the root). NotFound for an unknown document."""
    doc = db.one("SELECT folder FROM documents WHERE id = ?", (doc_id,))
    if doc is None:
        raise NotFound()
    rows = [r for r in db.dicts(CURRENT + "WHERE d.id != ? ORDER BY "
                                "v.created DESC, d.id DESC", (doc_id,))
            if r["ext"] in SIBLING_ENDINGS]
    if not all:
        rows = [r for r in rows if r["folder"] == doc["folder"]]
    rows = rows[:SIBLINGS_ALL if all else SIBLINGS_MAX]
    places = dict(folders.all_paths(db))
    return [{"id": r["id"], "title": r["title"], "ext": r["ext"],
             "size": r["size"], "folder": r["folder"],
             "place": places.get(r["folder"], "")} for r in rows]


def count(db):
    return db.one("SELECT count(*) AS n FROM documents")["n"]
