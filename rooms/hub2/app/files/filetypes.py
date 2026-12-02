# rooms/hub2/app/files/filetypes.py — recognising an uploaded file's type
# by its content.
#
# recognise() takes a finished temporary file and the client's file name
# and returns the Kind it is stored as (its ending, its content type and
# whether it may be shown inline), or raises Refused with the sentence the
# user reads. PDF, JPEG and PNG are told by their first bytes; the office
# zips by the names in the archive's directory (only the directory is
# read: nothing is unpacked here, so a zip bomb cannot hurt); OpenDocument
# by its first stored member `mimetype`; the old binary office files by
# their header and the client's ending; text by "no zero byte, valid UTF-8
# or cp1252, at most 5 MB" and the client's ending. SVG and XML are never
# stored; HTML is stored as a web page (.html, .htm, .xhtml, text as
# above starting with markup, checked, never parsed) and served only
# under HTML_POLICY (served_policy). The client's file
# name gives only the ending among what the content allows and the default
# title; it never reaches a path. group() sorts the stored endings into
# the six kinds the list shows.

import codecs
import collections
import os
import re
import zipfile

KB = 1024
MB = 1024 * KB
TEXT_MAX = 5 * MB
ZIP_MEMBERS_MAX = 5000
ZIP_DIRECTORY_MAX = 4 * MB      # 5,000 entries with long names fit easily
TITLE_MAX = 200

REFUSED = ("This kind of file is not stored. Put it into a zip to keep it "
           "anyway.")
MACROS = ("A file with macros is not stored. Save it without macros (for "
          "example as .docx, .xlsx or .pptx) and upload that, or put it "
          "into a zip.")
ENCRYPTED = ("A zip with a password is not stored. Unpack it on your "
             "computer and upload the files.")
TOO_MANY = "A zip with more than 5,000 files is not stored."
TEXT_TOO_LARGE = ("A text file may be at most 5 MB. Put it into a zip to "
                  "keep it anyway.")

PDF = "application/pdf"
TEXT_UTF8 = "text/plain; charset=utf-8"
TEXT_CP1252 = "text/plain; charset=windows-1252"
HTML_UTF8 = "text/html; charset=utf-8"
HTML_CP1252 = "text/html; charset=windows-1252"
# A web page's policy: an opaque origin (no allow- token), its own styles, data: pictures.
HTML_POLICY = ("sandbox; default-src 'none'; style-src 'unsafe-inline'; "
               "img-src data:; font-src data:")

# ending -> content type for the types that are never shown inline.
OFFICE = {
    "docx": "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument."
            "presentationml.presentation",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "doc": "application/msword",
    "xls": "application/vnd.ms-excel",
    "ppt": "application/vnd.ms-powerpoint",
    "zip": "application/zip",
}
IMAGES = {"jpg": "image/jpeg", "png": "image/png"}
TEXT_ENDINGS = ("txt", "md", "csv", "tex", "r", "rmd", "py", "json")
OLE_ENDINGS = ("doc", "xls", "ppt")
HTML_ENDINGS = ("html", "htm", "xhtml")
# The main part that makes a zip an office file of each kind.
OOXML_PARTS = (("word/document.xml", "docx"), ("xl/workbook.xml", "xlsx"),
               ("ppt/presentation.xml", "pptx"))
ODF_TYPES = {OFFICE["odt"]: "odt", OFFICE["ods"]: "ods", OFFICE["odp"]: "odp"}

MAGIC_PDF = b"%PDF-"
MAGIC_JPEG = b"\xff\xd8\xff"
MAGIC_PNG = b"\x89PNG\r\n\x1a\n"
MAGIC_ZIP = b"PK\x03\x04"
MAGIC_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

# Markup that is never stored as text: a leading tag, a declaration or a
# processing instruction, or one of these words near the start.
_LEADING_MARKUP = re.compile(r"<[!?/A-Za-z]")
_MARKUP_WORDS = ("<!doctype", "<html", "<svg", "<?xml", "<script")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# A page's prolog and its root's name: SVG or XML named .html is refused.
_PROLOG = re.compile(r"(?:<\?[^>]*\?>|<!--.*?-->|<![^>]*>|\s+)*", re.S)
_ROOT = re.compile(r"<(?:[A-Za-z][\w.-]*:)?([A-Za-z][\w.-]*)")
PROLOG_MAX = 4096

Kind = collections.namedtuple("Kind", "ext ctype inline")


class Refused(Exception):
    """The file is not stored; `sentence` says why, for the user."""

    def __init__(self, sentence=REFUSED):
        super().__init__(sentence)
        self.sentence = sentence


def name_parts(client_name):
    """(stem, ending) of the client's file name: its last path part, the
    ending lower-case without the dot ('' when there is none)."""
    last = re.split(r"[/\\]", client_name or "")[-1]
    stem, dot, ending = last.rpartition(".")
    if not dot or not stem:
        return last, ""
    return stem, ending.lower()


def default_title(client_name):
    """The title a file gets when none is typed: its name without the
    ending, control characters removed, at most 200 characters."""
    stem, _ending = name_parts(client_name)
    return _CONTROL.sub("", stem).strip()[:TITLE_MAX].strip()


def is_inline(ext, ctype):
    """A PDF, an image, UTF-8 text and a web page (under HTML_POLICY)
    are shown in the browser; everything else is a download."""
    return ext == "pdf" or ext in IMAGES or ext == "html" or \
        ctype == TEXT_UTF8


def content_type(ext, ctype=""):
    """The content type a stored file is served with."""
    if ext == "pdf":
        return PDF
    if ext in IMAGES:
        return IMAGES[ext]
    if ext in TEXT_ENDINGS:
        return TEXT_UTF8 if ctype == TEXT_UTF8 else TEXT_CP1252
    if ext == "html":
        return HTML_CP1252 if ctype == HTML_CP1252 else HTML_UTF8
    return OFFICE.get(ext, "application/octet-stream")


def served_policy(ext):
    """A stored file's policy: None for a PDF or an image (the
    caller uses web.CSP), HTML_POLICY for a web page, else "sandbox"."""
    if ext == "html":
        return HTML_POLICY
    return None if ext == "pdf" or ext in IMAGES else "sandbox"


def _head(path, size=8):
    with open(path, "rb") as handle:
        return handle.read(size)


def _end_record(handle, size):
    """(entries, directory size) from the zip's end record (and its
    zip64 form when the plain one says so), or None when there is none."""
    tail_size = min(size, 22 + 65535)
    handle.seek(size - tail_size)
    tail = handle.read(tail_size)
    at = tail.rfind(b"PK\x05\x06")
    if at < 0 or len(tail) - at < 22:
        return None
    entries = int.from_bytes(tail[at + 10:at + 12], "little")
    length = int.from_bytes(tail[at + 12:at + 16], "little")
    if entries == 0xFFFF or length == 0xFFFFFFFF:
        locator = tail[at - 20:at] if at >= 20 else b""
        if not locator.startswith(b"PK\x06\x07"):
            return None
        offset = int.from_bytes(locator[8:16], "little")
        if offset + 56 > size:
            return None
        handle.seek(offset)
        record = handle.read(56)
        if not record.startswith(b"PK\x06\x06"):
            return None
        entries = int.from_bytes(record[32:40], "little")
        length = int.from_bytes(record[40:48], "little")
    return entries, length


def check_directory(path):
    """Refuse a zip whose end record names more than 5,000 entries or a
    directory larger than 4 MB, before zipfile builds one object per
    entry (a directory-only zip within 64 MB would otherwise fill the
    room's memory). zipfile walks the directory by its size, so both are
    checked."""
    with open(path, "rb") as handle:
        found = _end_record(handle, os.fstat(handle.fileno()).st_size)
    if found is None:
        raise Refused()
    entries, length = found
    if entries > ZIP_MEMBERS_MAX or length > ZIP_DIRECTORY_MAX:
        raise Refused(TOO_MANY)


def _zip_kind(path):
    """The Kind of a zip: an office file by its directory, else a plain
    zip. Only the directory and, for OpenDocument, the tiny stored member
    `mimetype` are read, and the directory only after its size passed."""
    check_directory(path)
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > ZIP_MEMBERS_MAX:
                raise Refused(TOO_MANY)
            if not members:
                raise Refused()
            names = set()
            for info in members:
                if info.flag_bits & 0x1:
                    raise Refused(ENCRYPTED)
                base = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
                if base.lower() == "vbaproject.bin":
                    raise Refused(MACROS)
                names.add(info.filename)
            if "[Content_Types].xml" in names:
                for part, ext in OOXML_PARTS:
                    if part in names:
                        return Kind(ext, OFFICE[ext], False)
            odf = _odf_kind(archive, members)
            if odf is not None:
                if any(n.startswith(("Basic/", "Scripts/")) for n in names):
                    raise Refused(MACROS)
                return odf
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError,
            NotImplementedError, EOFError):
        raise Refused() from None
    return Kind("zip", OFFICE["zip"], False)


def _odf_kind(archive, members):
    first = members[0]
    if first.filename != "mimetype" or \
            first.compress_type != zipfile.ZIP_STORED or \
            first.file_size > 100:
        return None
    with archive.open(first) as handle:
        text = handle.read(101)
    try:
        ext = ODF_TYPES.get(text.decode("ascii"))
    except UnicodeDecodeError:
        return None
    return Kind(ext, OFFICE[ext], False) if ext else None


def _read_text(path):
    """(text, True when UTF-8): no zero byte, at most 5 MB, valid UTF-8
    (a BOM allowed, and dropped) or cp1252; else Refused."""
    with open(path, "rb") as handle:
        data = handle.read(TEXT_MAX + 1)
    if len(data) > TEXT_MAX:
        raise Refused(TEXT_TOO_LARGE)
    if b"\x00" in data:
        raise Refused()
    try:
        return codecs.decode(data, "utf-8-sig"), True
    except UnicodeDecodeError:
        try:
            return codecs.decode(data, "cp1252"), False
        except UnicodeDecodeError:
            raise Refused() from None


def _text_kind(path, ending):
    """Text: no zero byte, valid UTF-8 (a BOM allowed) or cp1252, no
    markup near the start."""
    text, utf8 = _read_text(path)
    ctype = TEXT_UTF8 if utf8 else TEXT_CP1252
    start = text.lstrip()
    if _LEADING_MARKUP.match(start):
        raise Refused()
    near = start[:1024].lower()
    if any(word in near for word in _MARKUP_WORDS):
        raise Refused()
    return Kind(ending, ctype, ctype == TEXT_UTF8)


def _html_kind(path):
    """A web page: text that starts with markup after a BOM and white space; a
    root element found within PROLOG_MAX, not svg, and html under an XML
    declaration."""
    text, utf8 = _read_text(path)
    start = text.lstrip()
    if not start.startswith("<"):
        raise Refused()
    head = start[:PROLOG_MAX]
    root = _ROOT.match(head, _PROLOG.match(head).end())
    if root is None:            # no root inside the prolog's window: refused
        raise Refused()
    name = root.group(1).lower()
    if name == "svg" or (head.startswith("<?xml") and name != "html"):
        raise Refused()
    return Kind("html", HTML_UTF8 if utf8 else HTML_CP1252, True)


def recognise(path, client_name=""):
    """The Kind of the file at `path`, or Refused. `client_name`
    only picks the ending where the content allows several."""
    head = _head(path)
    _stem, ending = name_parts(client_name)
    if head.startswith(MAGIC_PDF):
        return Kind("pdf", PDF, True)
    if head.startswith(MAGIC_JPEG):
        return Kind("jpg", IMAGES["jpg"], True)
    if head.startswith(MAGIC_PNG):
        return Kind("png", IMAGES["png"], True)
    if head.startswith(MAGIC_ZIP):
        return _zip_kind(path)
    if head.startswith(MAGIC_OLE):
        if ending in OLE_ENDINGS:
            return Kind(ending, OFFICE[ending], False)
        raise Refused()
    if ending in HTML_ENDINGS:
        return _html_kind(path)
    if ending in TEXT_ENDINGS:
        return _text_kind(path, ending)
    raise Refused()


# The six kinds of the list's type chip and the Files type
# choice, in this order (the chip's class is type-<key>).
GROUP_WORDS = {"pdf": "PDF", "text": "Text", "web": "Web page",
               "image": "Image", "office": "Office", "zip": "Zip"}


def group(ext):
    """"pdf", "text", "web", "image", "office" or "zip" (a zip is
    checked before the office endings, which hold it too)."""
    if ext in ("pdf", "zip"):
        return ext
    if ext == "html":
        return "web"
    if ext in TEXT_ENDINGS:
        return "text"
    if ext in IMAGES:
        return "image"
    return "office"


def label(ext):
    """The type as the pages name it ("PDF", "Word", ...)."""
    return LABELS.get(ext, ext.upper())


LABELS = {"pdf": "PDF", "jpg": "JPEG image", "png": "PNG image",
          "docx": "Word", "doc": "Word (old)", "odt": "Text document",
          "xlsx": "Excel", "xls": "Excel (old)", "ods": "Spreadsheet",
          "pptx": "PowerPoint", "ppt": "PowerPoint (old)",
          "odp": "Presentation", "zip": "Zip", "txt": "Text",
          "md": "Markdown", "csv": "CSV", "tex": "LaTeX", "r": "R",
          "rmd": "R Markdown", "py": "Python", "json": "JSON",
          "html": "Web page"}
