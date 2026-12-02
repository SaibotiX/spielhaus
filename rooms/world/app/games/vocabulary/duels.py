# rooms/world/app/games/vocabulary/duels.py — the server's side of a duel:
# which words it is fought with, and what follows from how it ended.
#
# The page runs the duel itself (the cards' answers come with the cards, the
# shape and the opponent are the page's). The server deals the cards: the
# first ones at the start, more whenever the page asks, always at once. They
# come from the chosen e-book's queue. When the player told the opponent
# something and the AI may be used, the question goes to Claude beside the
# duel; once its sentences are in, their words are dealt first, and until
# then, or if they never come, the book's are. The answers the page reports
# feed what the room knows about each word; a win puts a badge into the chronicles.
#
# A duel lives in memory only and ends with its result or after an hour.
# What the player told is handed to the AI and kept nowhere.

import random
import secrets
import threading
import time

from ai.tasks import day_story
from vocabulary import cards as cardsmod
from vocabulary import items as itemsmod
from vocabulary import tongue as tonguemod

FIRST_CARDS = 6
MOST_CARDS = 12              # in one answer
OTHERS = 60                  # words met that a card's wrong choices are drawn from
LIVE_DUELS = 8
DUEL_SECONDS = 3600
TOLD_MAX = 500

NO_BOOK = "Choose a book in the phone's settings first: a duel takes its words from it."
BOOK_GONE = "The chosen book is no longer in the library. Choose another one in the phone's settings."
BOOK_READ = ("You have been through all the words of this book. Choose another one in the phone's"
             " settings.")
GATHERING = "The words of your book are still being gathered. Try again in a moment."
AI_FAILED = {
    "slow": "(The AI took too long; the words stay those of your book.)",
    "no_login": "(The AI room is not logged in to Claude; the words stay those of your book.)",
    "no_claude": "(The AI room has no Claude Code yet; the words stay those of your book.)",
}
AI_FAILED_OTHER = "(The AI could not be asked; the words stay those of your book.)"


class Refused(Exception):
    """The duel cannot go on as asked: `status`, a `code` and a `sentence`
    for the player."""

    def __init__(self, status, code, sentence):
        super().__init__(code)
        self.status = status
        self.code = code
        self.sentence = sentence


class _Duel:
    def __init__(self, encounter, level, ebook, started):
        self.encounter = encounter
        self.level = level
        self.ebook = ebook
        self.started = started
        self.asking = None        # the question to the AI, when one was put
        self.told = None          # the words of the AI's sentences, once read
        self.remarked = False
        self.dealt = set()        # keys of the words already on a card
        self.cards = 0


class Duels:
    """`clock` and `chance` (a random.Random) can be replaced, so that a
    duel can be repeated exactly."""

    def __init__(self, app, clock=time.monotonic, chance=None):
        self._app = app
        self._clock = clock
        self._chance = chance or random.Random()
        self._lock = threading.Lock()
        self._duels = {}

    def sweep(self):
        with self._lock:
            now = self._clock()
            for duel_id in [key for key, duel in self._duels.items()
                            if now - duel.started > DUEL_SECONDS]:
                del self._duels[duel_id]

    def _deal(self, duel, count, told=None):
        """Up to `count` cards. `told` is the AI's answer once it is in: its
        words are read then, and dealt before the book's."""
        app = self._app
        found = []
        if told is not None and duel.told is None:
            duel.told = []
            try:
                for text, ruby in itemsmod.plain_sentences(told["sentences"]):
                    duel.told.extend(itemsmod.of_sentence(app.tongue, text, ruby))
            except tonguemod.NoTongue:
                pass                      # no dictionaries: the book's queue is all there is
            app.knowledge.meet(duel.told)
        while duel.told and len(found) < count:
            item = duel.told.pop(0)
            if item["key"] not in duel.dealt:
                found.append(("talk", item))
                duel.dealt.add(item["key"])
        for item in app.gatherer.take(duel.ebook, count - len(found), skip=duel.dealt):
            found.append(("ebook", item))
            duel.dealt.add(item["key"])
        others = app.knowledge.others(OTHERS) + [item for _, item in found]
        cards = []
        for source, item in found:
            duel.cards += 1
            card = cardsmod.make(item, others, duel.level, self._chance, "c%d" % duel.cards, source)
            if card is not None:
                cards.append(card)
        return cards

    def start(self, encounter_id, told):
        """Begin a duel against an encounter: {"duel": id, "cards": [...]}."""
        app = self._app
        about = app.atlas.encounters.get(encounter_id)
        if about is None:
            raise Refused(404, "no_encounter", "Nobody waits there.")
        ebook = app.options.get("ebook")
        if not ebook:
            raise Refused(409, "no_book", NO_BOOK)
        if app.shelf.get(ebook) is None:
            raise Refused(409, "no_book", BOOK_GONE)
        self.sweep()
        duel = _Duel(encounter_id, about["difficulty"], ebook, self._clock())
        with self._lock:
            if len(self._duels) >= LIVE_DUELS:
                raise Refused(409, "busy", "Too many duels are open. Finish one first.")
            cards = self._deal(duel, FIRST_CARDS)
            if not cards:
                app.gatherer.read_on(ebook)
                trouble = app.gatherer.trouble(ebook)
                if trouble:
                    raise Refused(409, "no_words", trouble)
                raise Refused(409, "no_words", BOOK_READ if app.gatherer.place(ebook)[2]
                              else GATHERING)
            duel_id = secrets.token_hex(8)
            self._duels[duel_id] = duel
        told = told.strip()[:TOLD_MAX]
        if told and app.options.ai() and app.runner.available():
            duel.asking = app.runner.ask(day_story, told)
        return {"duel": duel_id, "cards": cards}

    def _get(self, duel_id):
        duel = self._duels.get(duel_id)
        if duel is None:
            raise Refused(404, "no_duel", "This duel is over: the room was restarted or it "
                          "took too long.")
        return duel

    def answers(self, duel_id, answers, want):
        """Note the answers given, and deal `want` more cards:
        {"cards": [...], "remark": a line for the opponent, or None}."""
        with self._lock:
            duel = self._get(duel_id)
            for answer in answers:
                self._app.knowledge.answered(answer["key"], answer["right"])
            # looked at once, so that the AI's first cards and the opponent's
            # remark about them arrive in the same answer
            asking = duel.asking
            told = asking.answer if asking is not None else None
            failed = asking.failed if asking is not None else None
            cards = self._deal(duel, min(want, MOST_CARDS), told) if want > 0 else []
            remark = None
            if (told is not None or failed is not None) and not duel.remarked and want > 0:
                duel.remarked = True
                remark = told["reply"] if told is not None else AI_FAILED.get(failed, AI_FAILED_OTHER)
        return {"cards": cards, "remark": remark}

    def result(self, duel_id, won, seconds):
        """End the duel: {"badge": the badge's name when it is new, "badges":
        the whole book, "record": what the games say for the book now}."""
        with self._lock:
            duel = self._get(duel_id)
            del self._duels[duel_id]
        badge = None
        if won and self._app.badges.award(duel.encounter, seconds):
            badge = self._app.atlas.encounters[duel.encounter]["badge"]
        return {"badge": badge, "badges": self._app.badges.all(), "record": self._app.record()}
