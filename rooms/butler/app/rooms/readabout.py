# rooms/butler/app/rooms/readabout.py — what a book's file says of itself
# (read.about), as the read room (Kavita) read it out of the file at its
# scan: the title, who wrote, translated, edited and published it, its
# language, the day it was published, its book number and its real length.
#
# Whether a book is the full text, a summary or a modern translation is
# something a release's name rarely says (it seldom names the translator
# or the edition), and books.status shows a file's name and format only.
# The room has all of it: every file's own data.
#
# Three requests, all GET, the id a whole number the room itself listed:
# /api/Series/<id> (the title's row), /api/Series/metadata (what the room
# gathered from all files of the title) and /api/Series/volumes (each file
# with its own data). None is one of the room's Reader calls (for those it
# copies or unpacks the file), and the butler opens no file itself: a file
# that lies in no library of the Read room (the library's inbox) is shown
# by no errand, and the help says so.
#
# The same for a comic that shows without a proper cover or under a strange
# name: how the room names the issues inside a title (each file's "number",
# "special" for one the room keeps apart) and whether its cover is the
# room's own pick or was set by hand. No errand sets a cover or a name: the
# room's own page does that, and the note says so.
#
# A second issue of a comic that goes into the folder of a series the
# room lists already would make read.find's wait "done" at once, because
# the series matches. So read.find takes a file's name (named) and counts
# a title as there only when the room lists that file in it (held), with
# the row that says how it is listed.
#
# What comes out is the file's own word, which anybody can write into a
# file: every text is one line and cut, a name is said once, the file's
# blurb is not passed on at all, and of a file only its name goes out,
# never its folder.

import posixpath
import re

from core import client as clientmod
from core import shape
from core.opkit import Op, Refused

from rooms import read

ROOM = read.ROOM
FILES = 12                              # files of one title that are shown
NAMES = 8                               # names shown for one part somebody had in it
PARTS = ("writers", "translators", "editors", "publishers")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
NOTE = ("This is what the file says of itself, as the Read room read it at "
        "its scan. A field that is missing is one the file does not carry "
        "(many a file names no translator, no publisher and no book "
        "number): that "
        "says nothing either way. For an epub \"sections\" are the parts "
        "its file is made of and no measure of its length; \"words\" is (a "
        "novel has tens of thousands, a summary or a retelling for learners "
        "a few thousand), and the room counts them some minutes after it "
        "first saw the file.")
SEVERAL = (" This title holds %d files: the fields at the top are gathered "
           "from all of them, each row of \"files\" is one file's own.")
CUT = " Only the first %d of them are listed."
OWN_PAGE = (" The room names a title by its folder and its file names and "
            "picks the cover itself, from the pages of the file; no errand "
            "changes either. Both are changed by hand in the Read room's own "
            "page (the title's edit window there), which is the user's to "
            "do.")
COVERS = {(True, False): "the room's own pick", (True, True): "set by hand",
          (False, False): "none", (False, True): "none"}
UNNUMBERED = 100000                     # the room's number for "no number", plus or minus
NO_FILES = (" The room did not say which files this title has, so only what "
            "it gathered of the whole title is shown.")
HOLDS = ("title", "number", "special", "file", "size", "format", "pages",
         "sections", "words")           # of a file's row, what read.find passes on


def _names(item, part):
    """The names a row of the room gives for one part (its "writers"), each
    once, at most NAMES; None for none."""
    found = []
    for person in clientmod.as_list(item.get(part)):
        name = _text(person.get("name"), 120)
        if name and name not in found:
            found.append(name)
    return found[:NAMES] or None


def _people(item):
    return {part: _names(item, part) for part in PARTS}


def _text(value, cap):
    """A text of the room as one line of at most `cap` characters; None
    for none and for an empty one."""
    return shape.clean(value, cap) or None


def _day(value):
    """A day as the room writes it ("1998-05-01T00:00:00"), or None: the
    room's "no day" is the year 1."""
    text = value[:10] if isinstance(value, str) else ""
    return text if _DAY.fullmatch(text) and not text.startswith("0001-") else None


def _number(chapter):
    """The number the room lists a file under inside its title ("71", "1-3");
    None for a file it gives none (its own number for that is 100000, with
    either sign)."""
    low = chapter.get("minNumber")
    if type(low) not in (int, float) or not -UNNUMBERED < low < UNNUMBERED:
        return None
    return _text(chapter.get("range"), 40)


def _cover(item):
    """How a title's cover came about, in the words of COVERS; None when
    the room's row does not say."""
    if "coverImage" not in item:
        return None
    return COVERS[bool(item.get("coverImage")), item.get("coverImageLocked") is True]


def _base(path):
    """A file's own name: the last part of a path, however it is written."""
    return posixpath.basename(str(path or "").replace("\\", "/"))


def named(ctx):
    """The file read.find was asked about ("file"): the last part of what
    was given, None when the key is left out."""
    if not ctx.args.has("file"):
        return None
    name = _base(ctx.args.text("file", 255)).strip()
    if not name:
        raise Refused("bad_args", "“file” of read.find must be a file's name "
                      "(the last part of its path); see `butler help "
                      "read.find`.")
    return name


def held(client, ident, name):
    """How the room lists the file `name` in the title `ident`: its row of
    "files" without the people, or None when the title has no file by
    exactly this name (or the room does not answer for it)."""
    if type(ident) is not int:
        return None
    for chapter in read._chapters(client, ident) or ():
        if any(_base(one.get("filePath")) == name
               for one in clientmod.as_list(chapter.get("files"))):
            row = dict(_file(chapter), file=name)
            return {key: row[key] for key in HOLDS if key in row}
    return None


def _file(chapter):
    """One file of a title: how the room lists it, what it says of itself
    and how long it is."""
    files = clientmod.as_list(chapter.get("files"))
    first = files[0] if files else {}
    name = _base(first.get("filePath"))
    sizes = [shape.whole(one.get("bytes")) for one in files]
    special = chapter.get("isSpecial") is True
    row = {"title": _text(chapter.get("titleName"), 160)
           or (_text(chapter.get("title"), 160) if special or _number(chapter) is None
               else None),
           "number": None if special else _number(chapter),
           "special": True if special else None,
           "file": _text(name, 200),
           "size": shape.size(sum(size for size in sizes if size and size > 0)) if any(
               size and size > 0 for size in sizes) else None}
    row.update(read._size({"format": first.get("format"), "pages": chapter.get("pages"),
                           "wordCount": chapter.get("wordCount")}))
    row.update(_people(chapter), language=_text(chapter.get("language"), 20),
               published=_day(chapter.get("releaseDate")),
               isbn=_text(chapter.get("isbn"), 20))
    return read._compact(row)


def _about(ctx):
    ident = ctx.args.whole("id", 1, read.MAX_ID)
    client = read._client(ctx.app)
    series = read._asked(client, "/api/Series/%d" % ident)
    if shape.whole(series.get("id")) != ident:
        raise Refused("unknown", "The Read room has no title with that id; "
                      "`butler read.find` gives the ids.", 404)
    whole = read._asked(client, "/api/Series/metadata", {"seriesId": ident})
    chapters = read._chapters(client, ident)
    year = shape.whole(whole.get("releaseYear"))
    out = {"id": ident, "title": _text(series.get("name"), 160),
           "library": _text(series.get("libraryName"), 80)}
    out.update(read._size(series))
    out.update(_people(whole), language=_text(whole.get("language"), 20),
               year=year if year and 0 < year < 3000 else None, cover=_cover(series))
    out = read._compact(out)
    files = [_file(chapter) for chapter in chapters or ()]
    out["files"], more = shape.capped(files, FILES)
    out["note"] = NOTE + (NO_FILES if chapters is None else "") + (
        SEVERAL % len(files) if len(files) > 1 else "") + (
        CUT % FILES if more else "") + OWN_PAGE
    return out


OPS = [
    Op("read.about", _about, '\'{"id": 12}\'',
       "What a book's file says of itself: its own title, who wrote, "
       "translated, edited and published it, its language, when it was "
       "published, its book number and how long it really is. The way to tell a "
       "full text from a summary, a retelling or another translation.",
       details=("id: the title's id from read.find or read.recent. For a "
                "book of the books room: books.status names the read.find "
                "call that finds it here.",
                "At the top what the room gathered of the whole title: "
                "title, library, format, pages (an epub: \"sections\" and "
                "\"words\", see read.recent), writers, translators, "
                "editors, publishers, language, year, and cover (the "
                "room's own pick, set by hand, or none). \"files\": each "
                "file of the title as the room lists it: its own title, "
                "number (the issue, volume or chapter the room files it "
                "as; \"special\": true for one it keeps apart), file (its "
                "name), size, format, length, those names, language, "
                "published (a day) and isbn (the book number).",
                "No errand sets a cover or a name in the Read room: the "
                "note says where that is done.",
                "It is the file's own word, read by the room at its scan; "
                "nobody checked it. A field that is missing is one the "
                "file does not carry.",
                "Only a file the Read room lists is shown. A file that "
                "lies in the library's inbox, or anywhere the Read room "
                "does not read, says nothing of itself to any errand: it "
                "has to lie where the room reads (`butler ways`) and be "
                "seen by a scan (read.scan) first."),
       example='butler read.about \'{"id": 12}\'', keys=("id",)),
]
