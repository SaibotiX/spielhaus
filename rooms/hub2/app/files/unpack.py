# rooms/hub2/app/files/unpack.py — unpacking a stored zip in place: its
# members become files and folders beside it, in the zip's own folder.
#
# Every member is read through zipfile as a stream into tmp/ with the same
# hashing and the same check by content as an upload (documents.receive):
# a member whose content is a type the hub stores becomes a document in
# the folder its path names below the zip's folder (each part cleaned as
# a folder name: control characters and slashes gone, cut to 80
# characters, empty, "." and ".." parts dropped; the folders stop at the
# eighth level, a deeper member lands in the deepest allowed one). A
# second unpack adds a version to the file of the same folder, title and
# type only when the content differs. Everything else is counted as
# skipped: directories, links and other special members, encrypted ones,
# compression methods other than stored and deflate, nested zips, types
# the hub does not store, a member larger than 64 MB. The bytes actually
# read are counted, never the sizes the archive claims: at most 500
# members and 256 MB in all, so a zip bomb stops at the limit. A member's
# path never becomes a path on the server.

import re
import stat
import zipfile
import zlib

from core import web
from files import documents, filetypes, folders, storedfiles

MEMBERS_MAX = 500
MEMBER_MAX = web.CAP_DOCUMENT
TOTAL_MAX = 256 * 1024 * 1024
CHUNK = 64 * 1024

MEMORY = ("The zip needs more memory to unpack than the hub has. Unpack it "
          "on your computer and upload the files.")

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class Refused(Exception):
    """The zip as a whole is not unpacked; `sentence` says why."""

    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


class _TooLarge(Exception):
    pass


def folder_names(member_name, room):
    """The folder names a member's path names, at most `room` of them:
    its directories cleaned as folder names, empty, "." and ".." parts
    dropped; [] for a member at the top."""
    parts = storedfiles.nfc(member_name).replace("\\", "/").split("/")[:-1]
    kept = []
    for part in parts:
        part = " ".join(_CONTROL.sub("", part).split())
        part = part[:folders.NAME_MAX].strip()
        if part and part not in (".", ".."):
            kept.append(part)
    return kept[:max(room, 0)]


def _regular(info):
    """A plain file member (not a directory, a link or a device), stored
    or deflated: zipfile bounds a read's output only for deflate, so a
    member of any other compression method could expand without limit in
    one read."""
    if info.is_dir() or info.flag_bits & 0x1:
        return False
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        return False
    return stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)


def _chunks(archive, info, budget):
    """The member's bytes, counted as they are read; _TooLarge past 64 MB
    for the member or past what is left of the total."""
    limit = min(MEMBER_MAX, budget["left"])
    read = 0
    with archive.open(info) as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                return
            read += len(block)
            budget["left"] -= len(block)
            if read > limit:
                raise _TooLarge()
            yield block


def _skippable(name):
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return name.startswith("__MACOSX/") or base.startswith("._") or not base


def unpack(app, doc_id):
    """Unpack document `doc_id` (a stored zip) into its own folder.
    Returns {"added", "updated", "unchanged", "skipped"}; raises
    documents.NotFound or Refused."""
    doc = documents.get(app.db, doc_id)
    if doc is None:
        raise documents.NotFound()
    if doc["ext"] != "zip":
        raise Refused("Only a zip can be unpacked.")
    found = documents.file_for(app, doc_id)
    if found is None:
        raise documents.NotFound()
    try:
        return _unpack(app, doc, found[0])
    except MemoryError:
        raise Refused(MEMORY) from None


def _unpack(app, doc, path):
    counts = {"added": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    budget = {"left": TOTAL_MAX}
    touched = set()                 # documents this run made or changed
    room = folders.DEPTH_MAX - len(folders.path(app.db, doc["folder"]))
    try:
        filetypes.check_directory(path)
        archive = zipfile.ZipFile(path)
    except filetypes.Refused:
        raise Refused("A zip with more than 5,000 files is not "
                      "unpacked.") from None
    except (zipfile.BadZipFile, OSError):
        raise Refused("The zip cannot be read.") from None
    with archive:
        members = archive.infolist()
        if len(members) > MEMBERS_MAX:
            raise Refused("A zip with more than 500 files is not unpacked.")
        for info in members:
            if budget["left"] <= 0 or not _regular(info) or \
                    _skippable(info.filename):
                counts["skipped"] += 0 if info.is_dir() else 1
                continue
            outcome = _one(app, doc, archive, info, budget, touched, room)
            counts[outcome] += 1
    return counts


def _one(app, doc, archive, info, budget, touched, room):
    """One member: its outcome ("added", "updated", "unchanged",
    "skipped"). `touched` holds the documents this run made or changed:
    they are never matched again, so two members never become versions
    of each other."""
    base = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
    title = documents.clean_title(filetypes.default_title(base))
    if not title:
        return "skipped"
    try:
        received = documents.receive(app, _chunks(archive, info, budget), base)
    except (documents.UploadRefused, _TooLarge, zipfile.BadZipFile,
            zlib.error, EOFError, NotImplementedError, RuntimeError,
            ValueError):
        return "skipped"
    try:
        return _keep(app, doc, info, title, received, touched, room)
    except BaseException:
        documents.discard(received)          # a no-op once it was stored
        raise


def _keep(app, doc, info, title, received, touched, room):
    """Store a received member as a new document or a new version."""
    if received.kind.ext == "zip":
        documents.discard(received)
        return "skipped"
    names = folder_names(info.filename, room)
    try:
        folder = folders.ensure(app, names, parent=doc["folder"])
    except folders.Invalid:
        documents.discard(received)
        return "skipped"
    existing = documents.find(app.db, folder, title, received.kind.ext,
                              exclude=touched)
    if existing is None:
        stored = documents.store(app, received, folder=folder, title=title,
                                 origin="unpack", collision="both")
        touched.add(stored.id)
        return "added"
    touched.add(existing["id"])
    if existing["sha256"] == received.sha256:
        documents.discard(received)
        return "unchanged"
    documents.add_version(app, existing["id"], received, origin="unpack")
    return "updated"
