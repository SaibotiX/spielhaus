# rooms/butler/app/rooms/booksbeside.py — a book's files on the disk: the
# files the books room (Bindery) lists for it and what lies beside them, as
# the Files room shows it. books.delete tells from this what would go
# (rooms/bookscare.py), and a book's status names every file with it
# (rooms/booksroom.py). Helpers only: no errand lives here.
#
# A release often brings a book in several formats. The room lists the one
# it took for the book, and deletes with it every file of the same name
# with another ending. A format the Read room does not show would take its
# room on the disk unseen until a delete listed it. So the status of a
# book with more than one file names them all, each with its size on the
# disk.

import posixpath

from core import shape, tally
from core.opkit import Refused

from rooms import arrcare, files, filescare
from rooms import booksparts as parts

LIBRARY = arrcare.LIBRARY               # where every room sees the library
FILES_SHOWN = 12                        # files of one book a status names
MORE = ("%d files belong to this book (\"files\"): a release can bring a "
        "book in several formats, and the room keeps what lies beside the "
        "book's own file under the same name. One marked "
        "\"shows_in_read\": false only takes room there. `butler "
        "books.delete` with \"keep\": true would delete all of them; one "
        "marked \"beside\": true is not in the room's own list and can be "
        "taken out alone with `butler files.delete` (`butler files.list` "
        "shows where it lies).")
TWICE = (" The Read room lists a book once for every file it can show: %d of "
         "these, so the book stands there %d times.")


def files_of(book, sizes):
    """(a book's files as "would" shows them, names without folders; the
    room's ids of them, which tell one set of files from another). A size
    is the one the Files room has for the file (`sizes`: {path: bytes},
    from beside()), else the room's own when it knows one: the room often
    keeps 0 for a file it imported."""
    found, ids = [], []
    rows = book.get("bookFiles")
    for row in rows if isinstance(rows, list) else []:
        path = row.get("path") if isinstance(row, dict) else None
        if not isinstance(path, str) or not path.strip():
            continue
        name = parts.file_name(path)
        size = sizes.get(path)
        if size is None:
            size = shape.whole(row.get("sizeBytes")) or None
        found.append({key: value for key, value in {
            "name": name, "size": shape.size(size)}.items()
            if value is not None})
        ids.append(row.get("id") if type(row.get("id")) is int else 0)
    if not found:                          # the room keeps no file rows for this book
        found = [{"name": name} for name in parts._names(book)]
    return found, sorted(ids)


def paths(book):
    """The paths of a book's files as the room keeps them."""
    rows = book.get("bookFiles") if isinstance(book.get("bookFiles"), list) else []
    found = [row.get("path") for row in rows if isinstance(row, dict)]
    found = found or [book.get("ebookFilePath"), book.get("filePath")]
    return sorted({path for path in found if isinstance(path, str) and path.strip()})


def beside(app, book):
    """What the room takes from the disk with a book beyond the files it
    lists, as the Files room shows it: (the rows for "would", a text that
    pins all of it for the second look, {a book file's path: its bytes on
    the disk}). The room deletes each of the book's files and, in the same
    folder, every file of the same name with
    another ending (another format of the book that it does not list); a
    path that is a folder goes with what is in it. A file put there after
    the first call changes the pin, so the handle is stale then. (None,
    "?", {}) when the Files room cannot be asked or a path is not in the
    library."""
    also, pin, told, sizes = [], [], set(), {}
    listed = paths(book)
    try:
        for path in listed:
            where = place(path)
            if where is None:
                return None, "?", {}
            name = where.pop()
            found = files.look(app, where)
            below, held = found if found else ([], {})
            if name in below:              # the room keeps a folder for this book
                inside = arrcare.folder(app, path)
                if inside is None:
                    return None, "?", {}
                also.append(dict(inside, folder=parts.said(name, 200)))
                pin.append([name, inside])
                continue
            if name in held:
                sizes[path] = held[name]
            stem = posixpath.splitext(name)[0].lower()
            same = sorted(one for one in held
                          if posixpath.splitext(one)[0].lower() == stem)
            pin.append([[one, held[one]] for one in same])
            for one in same:
                full = LIBRARY + "/".join(where + [one])
                if full not in listed and full not in told:
                    told.add(full)
                    also.append({"name": parts.file_name(one),
                                 "size": shape.size(held[one])})
    except Refused:
        return None, "?", {}
    return also, tally.fingerprint(pin), sizes


def place(path):
    """A book file's path as the room keeps it, as the parts the Files room
    takes ("/library/books/An Author/A Book/a.epub" -> ["books", "An
    Author", "A Book", "a.epub"]); None for a path that is not a plain one
    inside a library folder."""
    if not isinstance(path, str) or not path.startswith(LIBRARY):
        return None
    where = path[len(LIBRARY):].strip("/").split("/")
    if (len(where) < 2 or where[0] not in filescare.LIBRARY
            or any(part in ("", ".", "..") or "\\" in part for part in where)):
        return None
    return where


def have_view(app, book, view, have, busy, failed=False):
    """What the status of a book with a file adds (booksparts.have_view),
    and for a book with more than one file all of them under "files": the
    room's own, then what lies beside them under the same name, which the
    room does not list ("beside": true); "shows_in_read": false marks one
    the Read room cannot show. When the Files room cannot be asked only
    the room's own are named, without their sizes on the disk."""
    parts.have_view(view, have, busy, failed)
    also, _pin, sizes = beside(app, book)
    listed, _ids = files_of(book, sizes)
    listed += [dict(row, beside=True) for row in also or () if "name" in row]
    if len(listed) < 2:
        return
    for row in listed:
        if parts.file_format(row["name"]) not in parts.SHOWN:
            row["shows_in_read"] = False
    view["files"] = listed[:FILES_SHOWN]
    shown = sum(1 for row in listed if "shows_in_read" not in row)
    view["note"] = " ".join(part for part in (view.get("note"), MORE % len(listed)) if part) + (
        TWICE % (shown, shown) if shown > 1 else "")
