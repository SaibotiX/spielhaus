# rooms/hub2/app/dump/staging.py — the staging area of the dump import:
# data/dump/<id>/ (mode 700), one file per item named by a random hex
# name, never by the uploaded name.
#
# write() streams a body into a private .part file while hashing it and
# renames it when complete; classify() decides what it is: the files
# feature's own rules (filetypes.recognise, by content) say whether it
# can be stored and with which ending, and the calendar's sniff says
# whether it is a calendar file (an .ics, which the files feature does not
# store, or a calendar CSV) and how many entries it holds. Anything else
# is refused with the files feature's sentence.
# unpack() turns a staged zip into items the way files.unpack reads a zip:
# only plain members, stored or deflated, not encrypted; the bytes
# actually read are counted (at most 500 members, 64 MB a member, 256 MB
# in all), so a zip bomb stops at the limit; a member's path only ever
# becomes cleaned folder names in the plan, never a path on the server.
# sweep() removes the staging of dumps that are done or discarded, of
# dumps untouched for 30 days (they become discarded) and of directories
# no dump owns.

import collections
import datetime
import hashlib
import os
import re
import secrets
import shutil
import stat
import zipfile
import zlib

from cal import importer
from core import db as dbmod
from core import web
from dump import checks
from files import filetypes

ITEM_MAX = web.CAP_DOCUMENT
CAL_MAX = 8 * 1000 * 1000
ZIP_MEMBERS_MAX = 500
ZIP_TOTAL_MAX = 256 * 1024 * 1024
CHUNK = 64 * 1024
IDLE_DAYS = 30

TOO_LARGE = "The file is larger than 64 MB."
NOT_PLAIN = "Not a plain file of the zip; left out."
UNREADABLE = "This member of the zip cannot be read; left out."
ZIP_LIMIT = "The zip holds more than 256 MB; the rest was left out."

_STAGED = re.compile(r"[0-9a-f]{32}")

Staged = collections.namedtuple(
    "Staged", "staged sha256 size kind storable cal_kind cal_entries name "
              "relpath")


class Refused(Exception):
    """The file is not taken; `sentence` says why."""

    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


class _TooLarge(Exception):
    pass


# --- the directory ---------------------------------------------------------------

def root_dir(app):
    return os.path.join(app.data_dir, "dump")


def dump_dir(app, dump_id):
    return os.path.join(root_dir(app), str(int(dump_id)))


def ensure_dir(app, dump_id):
    path = dump_dir(app, dump_id)
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def staged_path(app, dump_id, staged):
    """The path of a staged file; ValueError for a name the hub did not make
    (it never comes from a client, but the check costs nothing)."""
    if not isinstance(staged, str) or not _STAGED.fullmatch(staged):
        raise ValueError("bad staged name")
    return os.path.join(dump_dir(app, dump_id), staged)


def remove_dir(app, dump_id):
    shutil.rmtree(dump_dir(app, dump_id), ignore_errors=True)


def unlink_quietly(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# --- writing and recognising -----------------------------------------------------

def write(app, dump_id, chunks, limit=ITEM_MAX):
    """Stream `chunks` into a new staged file; (staged, sha256, size).
    Refused past `limit` bytes; nothing stays behind on any failure."""
    folder = ensure_dir(app, dump_id)
    staged = secrets.token_hex(16)
    final = os.path.join(folder, staged)
    part = final + ".part"
    digest = hashlib.sha256()
    size = 0
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            for chunk in chunks:
                size += len(chunk)
                if size > limit:
                    raise Refused(TOO_LARGE)
                digest.update(chunk)
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(part, final)
    except BaseException:
        unlink_quietly(part)
        raise
    return staged, digest.hexdigest(), size


def read_head(path, limit):
    with open(path, "rb") as handle:
        return handle.read(limit)


def classify(path, name, size):
    """(kind, storable, cal_kind, cal_entries) of a staged file; Refused
    with the files feature's sentence when it is neither a file the hub
    stores nor a calendar file."""
    try:
        kind = filetypes.recognise(path, name)
        ext, refused = kind.ext, None
    except filetypes.Refused as error:
        ext, refused = None, error.sentence
    cal_kind, entries = "", 0
    if (ext is None or ext in ("txt", "csv")) and size <= CAL_MAX:
        data = read_head(path, CAL_MAX)
        sniffed = importer.sniff(data, name)
        if sniffed:
            parsed = importer.parse_ics(data) if sniffed == "ics" \
                else importer.parse_csv(data)
            cal_kind, entries = sniffed, len(parsed.entries)
    if ext is None:
        if cal_kind:
            return cal_kind, False, cal_kind, entries
        raise Refused(refused)
    return ext, True, cal_kind, entries


def receive(app, dump_id, chunks, name, relnames):
    """One uploaded file into staging: a Staged; Refused (nothing kept)."""
    staged, sha256, size = write(app, dump_id, chunks)
    path = staged_path(app, dump_id, staged)
    try:
        kind, storable, cal_kind, entries = classify(path, name, size)
    except BaseException:
        unlink_quietly(path)
        raise
    return Staged(staged, sha256, size, kind, storable, cal_kind, entries,
                  name, "/".join(relnames))


# --- zips ------------------------------------------------------------------------

def _regular(info):
    """A plain member (not a directory, a link or a device), stored or
    deflated: zipfile bounds a read's output only for deflate."""
    if info.is_dir() or info.flag_bits & 0x1:
        return False
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        return False
    return stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)


def _skippable(name):
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return name.startswith("__MACOSX/") or base.startswith("._") or not base


def _member_chunks(archive, info, budget):
    """The member's bytes, counted as they are read; _TooLarge past 64 MB
    for the member or past what is left of the total."""
    limit = min(ITEM_MAX, budget["left"])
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


def unpack(app, dump_id, path, relnames, zip_name):
    """The members of the staged zip at `path` as Staged items below
    `relnames`; returns (staged list, refused [(name, sentence)]). Raises
    Refused when the zip as a whole cannot be read."""
    try:
        filetypes.check_directory(path)
        archive = zipfile.ZipFile(path)
    except filetypes.Refused:
        raise Refused("A zip with more than 5,000 files is not "
                      "unpacked.") from None
    except (zipfile.BadZipFile, OSError):
        raise Refused("The zip cannot be read.") from None
    found, refused = [], []
    budget = {"left": ZIP_TOTAL_MAX}
    try:
        with archive:
            members = archive.infolist()
            if len(members) > ZIP_MEMBERS_MAX:
                raise Refused("A zip with more than 500 files is not "
                              "unpacked.")
            for info in members:
                if info.is_dir() or _skippable(info.filename):
                    continue
                shown = zip_name + ": " + checks.file_name(info.filename)
                if not _regular(info):
                    refused.append((shown, NOT_PLAIN))
                    continue
                if budget["left"] <= 0:
                    refused.append((shown, ZIP_LIMIT))
                    continue
                one = _member(app, dump_id, archive, info, budget, relnames)
                if isinstance(one, Staged):
                    found.append(one)
                else:
                    refused.append((shown, one))
    except MemoryError:
        for one in found:
            unlink_quietly(staged_path(app, dump_id, one.staged))
        raise Refused("The zip needs more memory to unpack than the hub "
                      "has. Unpack it on your computer and send the "
                      "files.") from None
    return found, refused


def _member(app, dump_id, archive, info, budget, relnames):
    """One member: a Staged, or the sentence why it was left out."""
    name = checks.file_name(info.filename)
    inner = checks.pile_names(
        "/".join(info.filename.replace("\\", "/").split("/")[:-1]))
    names = (list(relnames) + inner)[:checks.DEPTH_MAX]
    try:
        staged, sha256, size = write(
            app, dump_id, _member_chunks(archive, info, budget))
    except _TooLarge:
        return TOO_LARGE if budget["left"] > 0 else ZIP_LIMIT
    except Refused as refusal:
        return refusal.sentence
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError,
            RuntimeError, ValueError, OSError):
        return UNREADABLE
    path = staged_path(app, dump_id, staged)
    try:
        kind, storable, cal_kind, entries = classify(path, name, size)
    except Refused as refusal:
        unlink_quietly(path)
        return refusal.sentence
    return Staged(staged, sha256, size, kind, storable, cal_kind, entries,
                  name, "/".join(names))


# --- the sweep -------------------------------------------------------------------

def sweep(app):
    """Remove the staging of dumps done or discarded, of dumps untouched
    for 30 days (marked discarded) and of directories no dump owns.
    Returns how many directories went."""
    removed = 0
    cutoff = dbmod.utc_now_text(app.wall_clock() -
                                datetime.timedelta(days=IDLE_DAYS))
    stale = [row["id"] for row in app.db.rows(
        "SELECT id FROM dumps WHERE state IN ('open', 'planned', "
        "'applying') AND updated < ?", (cutoff,))]
    if stale:
        with app.db.write() as tx:
            for dump_id in stale:
                tx.execute("UPDATE dumps SET state = 'discarded', updated = ? "
                           "WHERE id = ?", (dbmod.utc_now_text(
                               app.wall_clock()), dump_id))
    live = {row["id"] for row in app.db.rows(
        "SELECT id FROM dumps WHERE state IN ('open', 'planned', "
        "'applying')", ())}
    root = root_dir(app)
    try:
        names = os.listdir(root)
    except OSError:
        return 0
    for name in names:
        if not name.isdigit() or int(name) not in live:
            target = os.path.join(root, name)
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target, ignore_errors=True)
            else:
                unlink_quietly(target)
            removed += 1
    return removed
