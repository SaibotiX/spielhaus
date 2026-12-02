# rooms/hub2/app/files/storedfiles.py — the stored files of the documents
# and their hygiene: names, removal once no version names them, the
# directory sync after a rename, the daily sweep, and normalised text.
#
# A stored file is documents/<sha256>.<ext> under app.data_dir, named by
# its content, so two versions may name one file. It is unlinked only when
# no version names it any more, checked and unlinked inside the deleting
# transaction, under the same database lock documents.py holds while it
# moves an upload into place. After a rename into documents/ the directory
# itself is fsynced, so a crash after the answer cannot lose the new name.
# The sweep (a scheduler job, once a day) removes, under one write lock,
# every `<sha256>.<ending>` file that no version names and counts the
# versions whose file is missing; it never lists tmp/ and leaves a file of
# any other name alone. Everything stored or compared (titles, folder
# names, unpacked paths, search words) is normalised first; comparisons
# also without case (fold).

import os
import re
import unicodedata

from files import filetypes

_SHA = re.compile(r"[0-9a-f]{64}")
_STORED = re.compile(r"([0-9a-f]{64})\.([a-z0-9]{1,8})")
ENDINGS = frozenset(filetypes.OFFICE) | frozenset(filetypes.IMAGES) | \
    frozenset(filetypes.TEXT_ENDINGS) | {"pdf", "html"}

# How often sync_dir could not sync (a platform may refuse a directory's
# fsync); a counter only, never printed with a name.
SYNC_REFUSED = [0]


def nfc(text):
    """`text` normalised ("" for None)."""
    return unicodedata.normalize("NFC", text or "")


def fold(text):
    """`text` normalised and without case, for comparing."""
    return nfc(text).casefold()


def documents_dir(data_dir):
    return os.path.join(data_dir, "documents")


def stored_path(data_dir, sha256, ext="pdf"):
    """documents/<sha256>.<ext>; refuses anything that is not a hash and a
    known ending, so a row can never name another path."""
    if not _SHA.fullmatch(sha256 or "") or ext not in ENDINGS:
        raise ValueError("not a stored file name")
    return os.path.join(documents_dir(data_dir), sha256 + "." + ext)


def unlink_quietly(path):
    if not path:
        return
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def sync_dir(path):
    """fsync the directory `path` (after a rename into it); an OSError is
    swallowed and counted in SYNC_REFUSED."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        SYNC_REFUSED[0] += 1
        return
    try:
        os.fsync(fd)
    except OSError:
        SYNC_REFUSED[0] += 1
    finally:
        os.close(fd)


def referenced_tx(tx, sha256, ext):
    """True when a version names the file."""
    return tx.execute("SELECT 1 FROM document_versions WHERE sha256 = ? AND "
                      "ext = ? LIMIT 1", (sha256, ext)).fetchone() is not None


def drop_unreferenced_tx(tx, data_dir, pairs):
    """Unlink every stored file of `pairs` ((sha256, ext)) that no version
    names any more; inside the deleting transaction. Returns how many
    went."""
    gone = 0
    for sha256, ext in set(pairs):
        if not referenced_tx(tx, sha256, ext):
            unlink_quietly(stored_path(data_dir, sha256, ext))
            gone += 1
    return gone


def _missing_tx(tx, data_dir):
    """How many versions name a file that is not there."""
    missing = 0
    for row in tx.execute("SELECT sha256, ext, count(*) AS n FROM "
                          "document_versions GROUP BY sha256, ext"
                          ).fetchall():
        try:
            path = stored_path(data_dir, row["sha256"], row["ext"])
        except ValueError:
            missing += row["n"]
            continue
        if not os.path.isfile(path):
            missing += row["n"]
    return missing


def sweep(db, data_dir):
    """The documents directory's sweep under one write lock. Returns
    {"unnamed", "removed", "missing"}."""
    counts = {"unnamed": 0, "removed": 0, "missing": 0}
    directory = documents_dir(data_dir)
    with db.write() as tx:
        try:
            names = sorted(os.listdir(directory))
        except FileNotFoundError:
            names = []
        for name in names:
            found = _STORED.fullmatch(name)
            if found is None or found.group(2) not in ENDINGS:
                continue
            path = os.path.join(directory, name)
            if not os.path.isfile(path) or referenced_tx(
                    tx, found.group(1), found.group(2)):
                continue
            counts["unnamed"] += 1
            try:
                unlink_quietly(path)
            except OSError:
                continue
            counts["removed"] += 1
        counts["missing"] = _missing_tx(tx, data_dir)
    if counts["removed"]:
        db.checkpoint()
    return counts
