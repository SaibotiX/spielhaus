# rooms/world/app/games/reading — the server's side of the reading game
# (www/games/reading): a keeper asks the player to read at least so many
# sentences of a book and then asks about them. sittings (one task from its
# start to its end), marks (the place in each book across visits),
# sentences (what counts as reading) and routes (its API). The questions
# and their marking are two tasks of ai/tasks/.
#
# The book is read in the house's reader, the KOReader room, which the page
# shows in a window of its own: this room has no reader of its own. What
# the two rooms share is the books folder; the
# reader knows it under a name of its own (Settings.reader_books), and a
# book's path there is what the page hands the reader to open.
#
# Its one option is "reading_ebook": the e-book that is read.

from game import options as optionsmod
from games.reading import marks as marksmod
from games.reading import routes as routesmod
from games.reading import sittings as sittingsmod

NAME = "reading"
LEVELS = frozenset(sittingsmod.LEVELS)


class Game:
    def __init__(self, app):
        self._app = app
        self.marks = marksmod.Marks(app.store)
        self.sittings = sittingsmod.Sittings(app, self.marks, self._reader_path)
        app.options.choice("reading_ebook", self._on_the_shelf)

    def _on_the_shelf(self, ebook):
        if self._app.shelf.get(ebook) is None:
            raise optionsmod.BadOption(409, "no_book", "That book is not in the library.")

    def _reader_path(self, ebook):
        return "%s/%s" % (self._app.settings.reader_books, self._app.shelf.path(ebook))

    def routes(self):
        return routesmod.routes(self._app, self.sittings, self.marks)

    def sweep(self):
        self.sittings.sweep()

    def record(self):
        sittings, total = self.marks.totals()
        if sittings == 0:
            return []
        return ["Read for a keeper so far: %d sentence(s) in %d sitting(s)." % (total, sittings)]
