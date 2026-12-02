# rooms/world/app/ankifeed/feeds.py — the feed's package as the App holds it:
# what the page may ask and do, and the options the feed brings. The routes
# call nothing else of the package but this.
#
# Its options (game/options.py keeps them): "ankifeed_deck", the deck the
# feed runs on, by the number the cards' room gives it (which decks there
# are only the cards' room can say, so any number is taken); "ankifeed_ai",
# whether the AI may rewrite the cards (off until the player switches it
# on: it is asked for every few cards shown); "ankifeed_pace", how long a
# side stays, one of PACES.

import time

from ankifeed import guides as guidesmod
from ankifeed import keep as keepmod
from ankifeed import pairs as pairsmod
from game import options as optionsmod

PACES = ("calm", "steady", "quick")
DECK_DIGITS = 16


def _a_deck(value):
    if not (value.isascii() and value.isdigit()) or len(value) > DECK_DIGITS or int(value) == 0:
        raise optionsmod.BadOption(400, "bad_request", "A deck is named by its number.")


def _a_pace(value):
    if value not in PACES:
        raise optionsmod.BadOption(400, "bad_request", "The pace is one of %s." % ", ".join(PACES))


class Feeds:
    def __init__(self, store, runner, options, clock=time.monotonic):
        # clock(): seconds that only go forward; a caller may hand one in
        options.choice("ankifeed_deck", _a_deck)
        options.flag("ankifeed_ai", False)
        options.choice("ankifeed_pace", _a_pace)
        self._options = options
        self.keep = keepmod.Keep(store)
        self.pairs = pairsmod.Pairs(self.keep, runner, self._allowed, clock)
        self.guides = guidesmod.Guides(self.keep, runner, self._allowed)

    def _allowed(self):
        """May the AI be used for the feed: the world's switch and the feed's own."""
        return self._options.ai() and self._options.get("ankifeed_ai")

    def state(self):
        """What the page needs at the feed's start: how far it has come in
        each deck, and the notes there are."""
        return {"places": self.keep.places(), "guides": self.keep.guides()}

    def place(self, deck, position):
        self.keep.place(deck, position)
        return {"deck": deck, "position": position}

    def look(self, deck, cards):
        return self.pairs.look(deck, cards)

    def guide(self, deck):
        """The notes on `deck` ("" for none), and whether new ones are on
        their way ("asking": "", "asking" or "failed")."""
        asking = self.guides.look(deck)              # notes that came in are kept first
        return {"deck": deck, "guide": self.keep.guide(deck), "asking": asking}

    def ask_guide(self, deck, cards):
        return {"asking": self.guides.ask(deck, cards)}

    def drop_guide(self, deck):
        self.guides.drop(deck)
        return {"deck": deck, "guide": "", "asking": ""}

    def sweep(self):
        self.pairs.sweep()
        self.guides.sweep()
