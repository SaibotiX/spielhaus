# rooms/world/app/vocabulary/gatherer.py — gathers the chosen e-book's words
# ahead of the duels, from the first page on to the last, and hands them out.
#
# A duel must never wait for a word, and cutting a sentence into words takes
# a moment. So a thread of its own reads on in the book whenever fewer than
# KEEP_READY words wait in the queue, and stops when ENOUGH do. The queue and
# the place in the book are in the database: after a restart the words are
# there at once, and the reading goes on where it stopped.
#
# A word goes into the queue each time the book uses it, unless the player
# has learned it (vocabulary/knowledge.py) or it is waiting there already.
# So a word that is not learned yet comes back when the book says it again,
# and a learned one never does.
#
# The log gets counts and states only: never a title, a word or a sentence.

import json
import threading

from ebooks import epub
from vocabulary import items as itemsmod
from vocabulary import tongue as tonguemod

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS ready (id INTEGER PRIMARY KEY AUTOINCREMENT,"
    " ebook TEXT NOT NULL, key TEXT NOT NULL, item TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ready_ebook ON ready (ebook, id)",
    "CREATE TABLE IF NOT EXISTS places (ebook TEXT PRIMARY KEY, chapter INTEGER NOT NULL,"
    " sentence INTEGER NOT NULL, finished INTEGER NOT NULL)",
)
KEEP_READY = 30              # read on when fewer words than this wait
ENOUGH = 80                  # and stop when this many do
SENTENCES_AT_ONCE = 12       # sentences read between two looks at the queue


class Gatherer:
    def __init__(self, store, shelf, tongue, knowledge):
        store.ensure(SCHEMA)
        self._store = store
        self._shelf = shelf
        self._tongue = tongue
        self._knowledge = knowledge
        self._wake = threading.Condition()
        self._wanted = None           # the e-book to read on in
        self._trouble = {}            # ebook -> a sentence about why its reading stopped
        self._thread = None
        self._reading = threading.Lock()    # one reader at a time: two would both move the place

    # --- for the game -----------------------------------------------------------

    def waiting(self, ebook):
        return self._store.one("SELECT count(*) AS n FROM ready WHERE ebook = ?", (ebook,))["n"]

    def place(self, ebook):
        """(chapter, sentence, finished) of the reading in `ebook`."""
        row = self._store.one("SELECT chapter, sentence, finished FROM places WHERE ebook = ?",
                              (ebook,))
        if row is None:
            return (0, 0, False)
        return (row["chapter"], row["sentence"], bool(row["finished"]))

    def trouble(self, ebook):
        """A sentence about why no words of `ebook` can be gathered, or None."""
        return self._tongue.missing() or self._trouble.get(ebook)

    def read_on(self, ebook):
        """Have the thread read on in `ebook` (it stops by itself)."""
        if not ebook:
            return
        with self._wake:
            self._wanted = ebook
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="world-gatherer",
                                                daemon=True)
                self._thread.start()
            self._wake.notify()

    def take(self, ebook, count, skip=()):
        """Up to `count` items of `ebook` from the front of the queue, not
        those whose key is in `skip`; they leave the queue."""
        taken = []
        with self._store.tx() as tx:
            rows = tx.execute("SELECT id, key, item FROM ready WHERE ebook = ? ORDER BY id"
                              " LIMIT ?", (ebook, count + len(skip))).fetchall()
            for row in rows:
                if len(taken) == count:
                    break
                tx.execute("DELETE FROM ready WHERE id = ?", (row["id"],))
                if row["key"] not in skip:
                    taken.append(json.loads(row["item"]))
        if self.waiting(ebook) < KEEP_READY:
            self.read_on(ebook)
        return taken

    # --- the thread -------------------------------------------------------------

    def _work(self):
        while True:
            with self._wake:
                while self._wanted is None:
                    self._wake.wait()
                ebook, self._wanted = self._wanted, None
            try:
                self._trouble.pop(ebook, None)
                self.gather(ebook)
            except tonguemod.NoTongue as error:
                self._trouble[ebook] = error.sentence
            except epub.BadEbook:
                self._trouble[ebook] = "This book cannot be read as an EPUB any more."
            except Exception as error:  # the thread must live on; logged by class
                self._trouble[ebook] = "Gathering this book's words failed; the error was logged."
                print("world: gatherer error %s" % type(error).__name__, flush=True)

    def gather(self, ebook):
        """Read on in `ebook` until ENOUGH words wait or the book ends.
        Answers how many words it added."""
        with self._reading:
            return self._gather(ebook)

    def _gather(self, ebook):
        added = 0
        book = self._shelf.open(ebook)
        if book is None:
            return 0
        try:
            chapter, sentence, finished = self.place(ebook)
            while not finished and self.waiting(ebook) < ENOUGH:
                if chapter >= book.chapters:
                    finished = True
                    self._save(ebook, chapter, 0, True, [])
                    break
                lines = [pair for paragraph in book.paragraphs(chapter)
                         for pair in itemsmod.sentences(paragraph)]
                batch = lines[sentence:sentence + SENTENCES_AT_ONCE]
                found = []
                for text, ruby in batch:
                    found.extend(itemsmod.of_sentence(self._tongue, text, ruby))
                sentence += len(batch)
                if sentence >= len(lines):
                    chapter, sentence = chapter + 1, 0
                added += self._save(ebook, chapter, sentence, False, found)
        finally:
            book.close()
        if added:
            print("world: gathered %d word(s), %d waiting" % (added, self.waiting(ebook)),
                  flush=True)
        return added

    def _save(self, ebook, chapter, sentence, finished, found):
        """Put the new words into the queue and note the place, in one step,
        so a restart neither loses words nor reads a sentence twice."""
        self._knowledge.meet(found)
        learned = self._knowledge.learned({item["key"] for item in found})
        with self._store.tx() as tx:
            waiting = {row["key"] for row in
                       tx.execute("SELECT key FROM ready WHERE ebook = ?", (ebook,))}
            added = 0
            for item in found:
                if item["key"] in learned or item["key"] in waiting:
                    continue
                waiting.add(item["key"])
                tx.execute("INSERT INTO ready (ebook, key, item) VALUES (?, ?, ?)",
                           (ebook, item["key"], json.dumps(item, ensure_ascii=False)))
                added += 1
            tx.execute("INSERT INTO places (ebook, chapter, sentence, finished) VALUES (?, ?, ?, ?)"
                       " ON CONFLICT (ebook) DO UPDATE SET chapter = excluded.chapter,"
                       " sentence = excluded.sentence, finished = excluded.finished",
                       (ebook, chapter, sentence, int(finished)))
        return added
