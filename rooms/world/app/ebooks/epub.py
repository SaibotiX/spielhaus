# rooms/world/app/ebooks/epub.py — reads an EPUB as what the vocabulary
# needs: who wrote it and in which language, and the text of its chapters in
# reading order, paragraph by paragraph, with the furigana the book prints.
#
# A book came from the internet, so every part of it is treated as hostile.
# Nothing is unpacked to disk: members are read into memory, each against a
# size cap, so a file that unpacks to gigabytes ends in BadEbook. The two
# XML files (container and package) are refused when they declare entities
# (the only way they could blow up or reach outside), and the chapters are
# read with the forgiving HTML parser, which knows no entities but the
# built-in ones. A link out of the archive is never followed: a chapter is a
# name the archive itself lists. An error never repeats the book's content.

import html.parser
import posixpath
import re
import urllib.parse
import xml.etree.ElementTree as ElementTree
import zipfile

MAX_PACKAGE = 4 * 1024 * 1024       # the package file and the container
MAX_CHAPTER = 16 * 1024 * 1024      # one chapter, unpacked
MAX_CHAPTERS = 2000
CONTAINER = "META-INF/container.xml"
CHAPTER_TYPES = ("application/xhtml+xml", "text/html")
_OPF = "{http://www.idpf.org/2007/opf}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_OCF = "{urn:oasis:names:tc:opendocument:xmlns:container}"

# A new paragraph begins at each of these.
BLOCKS = frozenset(("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "br",
                    "section", "article", "aside", "header", "footer", "tr", "td", "th",
                    "dt", "dd", "hr", "body", "table", "ul", "ol", "dl", "figure", "figcaption"))
# Nothing inside these is the book's text.
SILENT = frozenset(("head", "script", "style", "rp", "svg", "math", "nav"))
SPACES = " \t\r\n\f\v\u3000"
# A line break in the source, with the indentation around it, is how the file
# was typed, not a space of the Japanese text.
_SOURCE_BREAK = re.compile(r"[ \t]*[\r\n]+[ \t\r\n]*")


class BadEbook(Exception):
    """The file is no EPUB this room can read; the message says what kind of
    thing is wrong, never anything of the book."""


class Paragraph:
    """One paragraph: its text and the furigana printed over it, as a list of
    (start, length, reading) counted in characters of the text."""

    __slots__ = ("text", "ruby")

    def __init__(self, text, ruby):
        self.text = text
        self.ruby = ruby


class _Chapter(html.parser.HTMLParser):
    """Collects a chapter's paragraphs."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs = []
        self._text = []           # the pieces of the paragraph being read
        self._length = 0
        self._ruby = []
        self._silent = 0          # depth inside SILENT tags
        self._in_rt = False
        self._base_start = None   # where the current ruby's base text began
        self._reading = []

    def _end_paragraph(self):
        text = "".join(self._text)
        lead = len(text) - len(text.lstrip(SPACES))
        text = text.strip(SPACES)
        if text:
            ruby = [(start - lead, length, reading) for start, length, reading in self._ruby
                    if start >= lead and start - lead + length <= len(text)]
            self.paragraphs.append(Paragraph(text, ruby))
        self._text, self._length, self._ruby = [], 0, []
        self._base_start, self._in_rt, self._reading = None, False, []

    def handle_starttag(self, tag, attrs):
        if tag in SILENT:
            self._silent += 1
        elif tag in BLOCKS:
            self._end_paragraph()
        elif tag == "ruby":
            self._base_start = self._length
        elif tag == "rt":
            self._in_rt = True
            self._reading = []

    def handle_endtag(self, tag):
        if tag in SILENT:
            self._silent = max(0, self._silent - 1)
        elif tag in BLOCKS:
            self._end_paragraph()
        elif tag == "rt" and self._in_rt:
            self._in_rt = False
            reading = "".join(self._reading).strip(SPACES)
            if self._base_start is not None and reading and self._length > self._base_start:
                self._ruby.append((self._base_start, self._length - self._base_start, reading))
            self._base_start = self._length       # a further base of the same ruby starts here
        elif tag == "ruby":
            self._base_start = None

    def handle_data(self, data):
        if self._silent:
            return
        if self._in_rt:
            self._reading.append(data)
            return
        data = _SOURCE_BREAK.sub("", data)
        self._text.append(data)
        self._length += len(data)

    def close(self):
        super().close()
        self._end_paragraph()


def _xml(data):
    if b"<!ENTITY" in data:
        raise BadEbook("its package declares entities")
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError:
        raise BadEbook("its package is not XML")


class Epub:
    """An EPUB opened for reading. `title`, `author`, `language` (as the
    book states them; "" when it does not) and `chapters`, the number of
    text documents in reading order."""

    def __init__(self, path):
        try:
            self._zip = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile):
            raise BadEbook("it is no EPUB archive")
        try:
            self._names = {info.filename: info for info in self._zip.infolist()}
            container = _xml(self._read(CONTAINER, MAX_PACKAGE))
            rootfile = container.find("%srootfiles/%srootfile" % (_OCF, _OCF))
            if rootfile is None or not rootfile.get("full-path"):
                raise BadEbook("its container names no package")
            package_path = rootfile.get("full-path")
            package = _xml(self._read(package_path, MAX_PACKAGE))
            self.title = self._meta(package, "title")
            self.author = self._meta(package, "creator")
            self.language = self._meta(package, "language").lower()
            self._chapters = self._spine(package, posixpath.dirname(package_path))
        except BadEbook:
            self._zip.close()
            raise
        self.chapters = len(self._chapters)

    def close(self):
        self._zip.close()

    def _read(self, name, limit):
        info = self._names.get(name)
        if info is None:
            raise BadEbook("a part its package names is missing")
        if info.file_size > limit:
            raise BadEbook("a part of it is too large")
        try:
            with self._zip.open(info) as member:
                data = member.read(limit + 1)     # the header's size may lie
        except (OSError, RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError,
                ValueError):
            raise BadEbook("a part of it cannot be unpacked")
        if len(data) > limit:
            raise BadEbook("a part of it is too large")
        return data

    @staticmethod
    def _meta(package, name):
        found = package.find("%smetadata/%s%s" % (_OPF, _DC, name))
        return " ".join((found.text or "").split()) if found is not None else ""

    def _spine(self, package, folder):
        items = {}
        for item in package.iterfind("%smanifest/%sitem" % (_OPF, _OPF)):
            if (item.get("media-type") in CHAPTER_TYPES and item.get("href")
                    and "nav" not in (item.get("properties") or "").split()):
                href = urllib.parse.unquote(item.get("href").split("#")[0])
                items[item.get("id")] = posixpath.normpath(posixpath.join(folder, href))
        chapters = []
        for ref in package.iterfind("%sspine/%sitemref" % (_OPF, _OPF)):
            name = items.get(ref.get("idref"))
            if name is not None and name in self._names:
                chapters.append(name)
        if len(chapters) > MAX_CHAPTERS:
            raise BadEbook("it has too many chapters")
        return chapters

    def paragraphs(self, chapter):
        """The paragraphs of chapter number `chapter` (from 0)."""
        data = self._read(self._chapters[chapter], MAX_CHAPTER)
        for encoding in ("utf-8", "utf-16", "shift_jis"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise BadEbook("a chapter's text is in no encoding this room knows")
        reader = _Chapter()
        reader.feed(text)
        reader.close()
        return reader.paragraphs
