# rooms/world/app/games/vocabulary — the server's side of the vocabulary duel
# (www/games/vocabulary): duels (which words a duel is fought with and what
# follows from its end) and routes (its API). The words themselves, how they
# are gathered from a book and what the player knows of each, are the
# room's vocabulary/ package, which this game uses.
#
# Its one option is "ebook": the e-book the words come from.

from game import options as optionsmod
from games.vocabulary import duels as duelsmod
from games.vocabulary import routes as routesmod
from vocabulary import cards as cardsmod

NAME = "vocabulary"
LEVELS = frozenset(cardsmod.LEVELS)


class Game:
    def __init__(self, app):
        self._app = app
        self.duels = duelsmod.Duels(app)
        app.options.choice("ebook", self._on_the_shelf, changed=app.gatherer.read_on)

    def _on_the_shelf(self, ebook):
        if self._app.shelf.get(ebook) is None:
            raise optionsmod.BadOption(409, "no_book", "That book is not in the library.")

    def routes(self):
        return routesmod.routes(self._app, self.duels)

    def sweep(self):
        self.duels.sweep()

    def record(self):
        counts = self._app.knowledge.counts()
        return ["Words gathered for you so far: %d. Learned (right three times in a row): %d."
                % (counts["met"], counts["learned"])]
