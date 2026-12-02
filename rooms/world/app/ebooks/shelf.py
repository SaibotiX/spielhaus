# rooms/world/app/ebooks/shelf.py — which e-books the player can choose: the
# Japanese EPUBs of the library's books folder, which the room sees read-only.
#
# A look at the folder costs one open per new or changed file (its title,
# author and language are remembered with its size and date), so looking
# often is cheap. A book is known by an id made from its path inside the
# folder. The path itself leaves this module for one purpose only: the
# reading game hands it to the house's reader, which opens the same file by
# it (path). Neither path nor title ever reaches the log. Whatever lies in
# the folder was put there by other rooms: links are not followed, and a
# file that cannot be read as an EPUB is simply no book.

import hashlib
import os
import stat
import threading

from ebooks import epub

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS ebooks (id TEXT PRIMARY KEY, path TEXT NOT NULL,"
    " size INTEGER NOT NULL, mtime INTEGER NOT NULL, title TEXT NOT NULL,"
    " author TEXT NOT NULL, japanese INTEGER NOT NULL, chapters INTEGER NOT NULL)",
)
MAX_EBOOKS = 5000
SAMPLE_CHAPTERS = 8         # looked at in a book that does not say its language
SAMPLE_LETTERS = 400        # the first letters of each of them
KANA_SHARE = 0.2            # of those letters: enough kana and it is Japanese


def _is_kana(char):
    return "\u3040" <= char <= "\u30ff"


def _looks_japanese(book):
    """For a book that does not say its language: are its letters kana? The
    chapters looked at are spread over the whole book, because a first page
    is often something else: a note in another language, a contents page in
    kanji."""
    chapters = sorted({book.chapters * step // SAMPLE_CHAPTERS for step in range(SAMPLE_CHAPTERS)})
    letters = kana = 0
    for chapter in chapters[:book.chapters]:
        seen = 0
        for paragraph in book.paragraphs(chapter):
            found = [char for char in paragraph.text if char.isalpha()][:SAMPLE_LETTERS - seen]
            seen += len(found)
            kana += sum(map(_is_kana, found))
            if seen >= SAMPLE_LETTERS:
                break
        letters += seen
    return letters > 0 and kana / letters >= KANA_SHARE


class Shelf:
    def __init__(self, store, root):
        store.ensure(SCHEMA)
        self._store = store
        self._root = root
        self._looking = threading.Lock()

    def _files(self):
        """(relative path, size, mtime) of every EPUB file in the folder."""
        found = []
        for current, dirs, names in os.walk(self._root, followlinks=False):
            dirs.sort()
            for name in sorted(names):
                if not name.lower().endswith(".epub"):
                    continue
                full = os.path.join(current, name)
                try:
                    info = os.lstat(full)
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    found.append((os.path.relpath(full, self._root), info.st_size,
                                  int(info.st_mtime)))
                if len(found) >= MAX_EBOOKS:
                    return found
        return found

    def look(self):
        """Bring the list up to date with the folder. Answers how many books
        there are now."""
        with self._looking:
            known = {row["path"]: row for row in
                     self._store.all("SELECT id, path, size, mtime FROM ebooks")}
            present = set()
            for path, size, mtime in self._files():
                present.add(path)
                row = known.get(path)
                if row is not None and (row["size"], row["mtime"]) == (size, mtime):
                    continue
                try:
                    book = epub.Epub(os.path.join(self._root, path))
                except epub.BadEbook:
                    continue
                try:
                    japanese = (book.language.startswith("ja") if book.language
                                else _looks_japanese(book))
                    values = (hashlib.sha256(path.encode("utf-8", "surrogateescape")).hexdigest()[:16],
                              path, size, mtime, book.title or os.path.splitext(os.path.basename(path))[0],
                              book.author, int(japanese), book.chapters)
                except epub.BadEbook:
                    continue
                finally:
                    book.close()
                with self._store.tx() as tx:
                    tx.execute("INSERT OR REPLACE INTO ebooks (id, path, size, mtime, title,"
                               " author, japanese, chapters) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", values)
            gone = [(row["id"],) for path, row in known.items() if path not in present]
            if gone:
                with self._store.tx() as tx:
                    tx.executemany("DELETE FROM ebooks WHERE id = ?", gone)
            return self._store.one("SELECT count(*) AS n FROM ebooks WHERE japanese = 1")["n"]

    def japanese(self):
        """The Japanese books, by title: rows with id, title, author, chapters."""
        return self._store.all("SELECT id, title, author, chapters FROM ebooks"
                               " WHERE japanese = 1 ORDER BY title COLLATE NOCASE, id")

    def get(self, ebook_id):
        """One Japanese book's row (id, title, author, chapters), or None."""
        return self._store.one("SELECT id, title, author, chapters FROM ebooks"
                               " WHERE id = ? AND japanese = 1", (ebook_id,))

    def path(self, ebook_id):
        """The book's path inside the books folder, with / between its
        parts; None when the shelf does not have it."""
        row = self._store.one("SELECT path FROM ebooks WHERE id = ? AND japanese = 1", (ebook_id,))
        return row["path"].replace(os.sep, "/") if row is not None else None

    def open(self, ebook_id):
        """The book opened for reading (close it afterwards); None when the
        shelf does not have it; epub.BadEbook when the file went bad."""
        row = self._store.one("SELECT path FROM ebooks WHERE id = ?", (ebook_id,))
        return epub.Epub(os.path.join(self._root, row["path"])) if row is not None else None
