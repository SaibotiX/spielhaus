# rooms/hub2/app/files/storetx.py — the transaction helpers under
# files.documents: the version rows, the cap of ten versions, the
# collision check, and placed(): the one write transaction that records a
# file and moves it from tmp/ into documents/ (the sweep never sees half a
# write). Only documents.py calls them.

import os

from files import storedfiles

MAX_VERSIONS = 10
DESCRIPTION_MAX = 120


def versions_tx(tx, doc_id):
    return tx.execute("SELECT * FROM document_versions WHERE document = ? "
                      "ORDER BY number", (doc_id,)).fetchall()


def current_tx(tx, doc_id):
    return tx.execute("SELECT number, sha256, ext FROM document_versions "
                      "WHERE document = ? ORDER BY number DESC LIMIT 1",
                      (doc_id,)).fetchone()


def add_version_tx(tx, doc_id, received, origin, now_text,
                    restored_from=None, description="", after_page=None,
                    inserted=None):
    doc = tx.execute("SELECT last_number FROM documents WHERE id = ?",
                     (doc_id,)).fetchone()
    number = doc["last_number"] + 1
    tx.execute("INSERT INTO document_versions (document, number, sha256, "
               "ext, ctype, size, origin, restored_from, created, "
               "description, after_page, inserted) VALUES (?, ?, ?, ?, ?, ?, "
               "?, ?, ?, ?, ?, ?)",
               (doc_id, number, received.sha256, received.kind.ext,
                received.kind.ctype, received.size, origin, restored_from,
                now_text, (description or "")[:DESCRIPTION_MAX], after_page,
                inserted))
    tx.execute("UPDATE documents SET last_number = ?, updated = ? WHERE "
               "id = ?", (number, now_text, doc_id))
    return number


def cap_tx(tx, data_dir, doc_id):
    """At most MAX_VERSIONS; the oldest after the original goes. Returns
    how many were removed."""
    rows = versions_tx(tx, doc_id)
    removed = 0
    while len(rows) - removed > MAX_VERSIONS:
        victim = rows[1 + removed]
        tx.execute("DELETE FROM document_versions WHERE id = ?",
                   (victim["id"],))
        storedfiles.drop_unreferenced_tx(
            tx, data_dir, [(victim["sha256"], victim["ext"])])
        removed += 1
    return removed


def placed(app, received, body):
    """Run body(tx) and move the received file into place (or drop it when
    the same file is stored already) in one write transaction; the
    directory is synced after. When the transaction fails, the placed file
    goes again unless a version names it."""
    sha256, ext = received.sha256, received.kind.ext
    final = storedfiles.stored_path(app.data_dir, sha256, ext)
    moved = False
    try:
        with app.db.write() as tx:
            result = body(tx)
            if os.path.exists(final):
                storedfiles.unlink_quietly(received.tmp_path)
            else:
                os.replace(received.tmp_path, final)
                moved = True
    except BaseException:
        storedfiles.unlink_quietly(received.tmp_path)
        if moved:
            with app.db.write() as tx:
                if not storedfiles.referenced_tx(tx, sha256, ext):
                    storedfiles.unlink_quietly(final)
        raise
    if moved:
        storedfiles.sync_dir(storedfiles.documents_dir(app.data_dir))
    return result


def collision_tx(tx, folder, title, ext):
    """The (id, number) of the file of that folder whose title (normalised,
    without case) and current type match, or None."""
    wanted = storedfiles.fold(title)
    for row in tx.execute(
            "SELECT d.id, d.title, v.number, v.ext FROM documents d JOIN "
            "document_versions v ON v.document = d.id AND v.number = (SELECT "
            "max(number) FROM document_versions WHERE document = d.id) WHERE "
            "ifnull(d.folder, 0) = ifnull(?, 0) ORDER BY d.id",
            (folder,)).fetchall():
        if row["ext"] == ext and storedfiles.fold(row["title"]) == wanted:
            return row["id"], row["number"]
    return None
