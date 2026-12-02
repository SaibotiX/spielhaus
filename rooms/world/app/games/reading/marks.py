# rooms/world/app/games/reading/marks.py — where the player is in each book,
# as the reading game needs it across visits.
#
# The reader (the KOReader room) keeps the page a book is open at; that is
# its own business. This table keeps the game's side of it, per e-book:
#   mark       the position in the book where the stretch that is being read
#              for the task under way begins ("" before the first page)
#   far        the furthest end of a page reached since then ("" for none)
#   sentences  how many sentences lie between the two, as last counted
#   page, pages   the reader's page number and page count, as last told
#   sittings, total   the tasks done in this book and the sentences they held
# A position is the reader's own text for a place in the book (the house's
# KOReader says an XPointer); this room never looks inside one, it only
# hands it back to the reader.

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS reading_marks (ebook TEXT PRIMARY KEY, mark TEXT NOT NULL,"
    " far TEXT NOT NULL, sentences INTEGER NOT NULL, page INTEGER NOT NULL,"
    " pages INTEGER NOT NULL, sittings INTEGER NOT NULL, total INTEGER NOT NULL)",
)
EMPTY = {"mark": "", "far": "", "sentences": 0, "page": 0, "pages": 0, "sittings": 0, "total": 0}


class Marks:
    def __init__(self, store):
        store.ensure(SCHEMA)
        self._store = store

    def get(self, ebook):
        """The row of `ebook` as a dict (EMPTY's values for a book not begun)."""
        row = self._store.one("SELECT mark, far, sentences, page, pages, sittings, total"
                              " FROM reading_marks WHERE ebook = ?", (ebook,))
        return dict(row) if row is not None else dict(EMPTY)

    def note(self, ebook, mark, far, sentences, page, pages):
        """The reading as it stands now."""
        with self._store.tx() as tx:
            tx.execute("INSERT INTO reading_marks (ebook, mark, far, sentences, page, pages,"
                       " sittings, total) VALUES (?, ?, ?, ?, ?, ?, 0, 0)"
                       " ON CONFLICT (ebook) DO UPDATE SET mark = excluded.mark,"
                       " far = excluded.far, sentences = excluded.sentences,"
                       " page = excluded.page, pages = excluded.pages",
                       (ebook, mark, far, sentences, page, pages))

    def credit(self, ebook):
        """A task is done: what was read counts, and the next stretch begins
        where this one ended."""
        with self._store.tx() as tx:
            tx.execute("UPDATE reading_marks SET total = total + sentences,"
                       " sittings = sittings + 1, mark = far, far = '', sentences = 0"
                       " WHERE ebook = ? AND far != ''", (ebook,))

    def totals(self):
        """(sittings, sentences) over all books."""
        row = self._store.one("SELECT coalesce(sum(sittings), 0) AS sittings,"
                              " coalesce(sum(total), 0) AS total FROM reading_marks")
        return row["sittings"], row["total"]
