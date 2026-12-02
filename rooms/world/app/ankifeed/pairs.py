# rooms/world/app/ankifeed/pairs.py — the pairs of cards: which are there, and
# making the ones that are missing.
#
# The page tells the cards the feed is about to show, each with its text as
# the cards' room has it now. For every card whose pairs are kept, made of
# exactly this text by the recipe in force, the pairs are answered at once.
# Of the others, the first few go to the AI in one question (ai/tasks/
# feed_pairs.py: five as a rule, fewer where the cards are long); what comes
# back is kept, and the page finds it at its next look. One question is on
# its way at a time: the feed is fed a few cards ahead of what it shows, and
# once every card of a deck has its pairs the AI is asked nothing more.
#
# The recipe is the instructions the pairs were made by: the task's version
# and the notes on the deck (guides.py). When either changes, the pairs kept
# from before no longer count, and are made anew as the feed comes by them.
#
# The cards' text is held in memory while a question is on its way, and is
# never written to disk or to the log. A question that brought nothing (the
# AI room is down, the answer was no usable one) is not repeated at once:
# the feed shows those cards as they are meanwhile.

import hashlib
import threading
import time

from ai.tasks import feed_pairs

BATCH_MAX = 12000            # characters of cards' text one question holds at most (and one card at least)
RETRY_SECONDS = 60           # after a question that brought nothing, the next one waits this long
BUSY_SECONDS = 10            # and this long when the room's way to the AI was only taken
# what the page is told of a question that brought nothing; anything else is "failed"
TOLD = ("no_login", "busy")


def digest(card):
    """What stands for a card's text as it is now."""
    text = "%s\x1f%s" % (card["question"], card["answer"])
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:24]


def recipe(guide):
    """What stands for the instructions pairs are made by: the task's
    version and the notes on the deck ("" for none)."""
    text = "%d\x1f%s" % (feed_pairs.VERSION, guide)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:24]


class Pairs:
    def __init__(self, keep, runner, allowed, clock=time.monotonic):
        # allowed(): may the AI make pairs (the player's two switches);
        # clock(): seconds that only go forward (a caller may hand one in)
        self._keep, self._runner, self._allowed, self._clock = keep, runner, allowed, clock
        self._lock = threading.Lock()
        self._job = None             # the question on its way: (asking, [(card, digest)], recipe)
        self._failed = None          # the last one brought nothing: (why, when the next may be put)

    def look(self, deck, cards):
        """The pairs of `cards` ([{"card", "question", "answer"}], in the
        feed's order), made by the notes on `deck` (0: by none). Answers
        {"cards": [{"card", "pairs", "skip"}] for those that are there
        (skip: the AI found nothing to ask on it), "asking": whether the AI
        is at work on what is missing, "trouble": why it is not ("" when it
        is, or when nothing is missing)}."""
        guide = self._keep.guide(deck) if deck else ""
        made_by = recipe(guide)
        self._settle()
        ready, missing = [], []
        for card in cards:
            kept = self._keep.pairs(card["card"], digest(card), made_by)
            if kept is None:
                missing.append(card)
            else:
                ready.append(kept)
        trouble = ""
        with self._lock:
            if missing and self._job is None:
                trouble = self._why_not()
                if not trouble:
                    batch = self._batch(missing)
                    asking = self._runner.ask(feed_pairs, guide, batch)
                    self._job = (asking, [(card["card"], digest(card)) for card in batch], made_by)
            asking = bool(missing) and self._job is not None
        return {"cards": ready, "asking": asking, "trouble": trouble}

    @staticmethod
    def _batch(missing):
        """The cards of the next question: the first few that are missing,
        fewer where they are long."""
        batch, room = [], BATCH_MAX
        for card in missing[:feed_pairs.CARDS_MAX]:
            size = len(card["question"]) + len(card["answer"])
            if batch and size > room:
                break
            batch.append(card)
            room -= size
        return batch

    def _why_not(self):
        """Why no question can be put right now, or ""."""
        if not self._allowed():
            return "ai_off"
        if not self._runner.available():
            return "no_ai"
        if self._failed is not None:
            why, until = self._failed
            if self._clock() < until:
                return why
            self._failed = None
        return ""

    def _settle(self):
        """Keep what a question that has ended brought."""
        with self._lock:
            if self._job is None or self._job[0].pending():
                return
            asking, cards, made_by = self._job
            self._job = None
            if asking.answer is None:
                wait = BUSY_SECONDS if asking.failed == "busy" else RETRY_SECONDS
                self._failed = (asking.failed if asking.failed in TOLD else "failed",
                                self._clock() + wait)
                return
            self._failed = None
        # a card the answer does not name is shown as it is; one it gave no
        # pair is passed over
        for number, (card, text) in enumerate(cards, 1):
            self._keep.set_pairs(card, text, made_by, asking.answer["cards"].get(number, []),
                                 skip=number in asking.answer["none"])

    def sweep(self):
        """Keep the pairs that came in while nobody looked."""
        self._settle()
