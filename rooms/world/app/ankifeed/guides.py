# rooms/world/app/ankifeed/guides.py — the notes on a deck: what the AI wrote,
# from a sample of the deck's cards, about how cards of this deck are best
# turned into the feed's pairs (ai/tasks/feed_guide.py). The player asks for
# them with a button, deck by deck; a deck without notes is rewritten by the
# task's own instructions alone. Asking again writes them anew, and they can
# be dropped. Either way the pairs made by the old notes no longer count
# (pairs.py): the feed makes them anew as it comes by.
#
# The page brings the sample (it has the cards from the cards' room, with
# the player's login there); this room hands it to the AI and keeps nothing
# of it. Only the notes are kept. While a question is on its way it is held
# in memory; one that brings nothing leaves the deck as it was.

import threading

from ai.tasks import feed_guide
from ankifeed.refusals import Refused

AI_OFF = "The AI is switched off for the feed, or in the phone's settings."
NO_AI = "The AI room cannot be reached right now."


class Guides:
    def __init__(self, keep, runner, allowed):
        # allowed(): may the AI be used for the feed (the player's two switches)
        self._keep, self._runner, self._allowed = keep, runner, allowed
        self._lock = threading.Lock()
        self._asked = {}             # deck -> the Asking on its way

    def ask(self, deck, cards):
        """Ask for notes on `deck` from the sample `cards` ([{"question",
        "answer"}]). Answers "asking"."""
        if not self._allowed():
            raise Refused(409, "ai_off", AI_OFF)
        with self._lock:
            if deck in self._asked and self._asked[deck].pending():
                return "asking"
            if not self._runner.available():
                raise Refused(503, "no_ai", NO_AI)
            self._asked[deck] = self._runner.ask(feed_guide, cards)
        return "asking"

    def look(self, deck):
        """How the question about `deck` stands: "" (none is on its way),
        "asking", or "failed" (said once). Notes that came in are kept
        before this answers."""
        with self._lock:
            asking = self._asked.get(deck)
            if asking is None:
                return ""
            if asking.pending():
                return "asking"
            del self._asked[deck]
        if asking.answer is None:
            return "failed"
        self._keep.set_guide(deck, asking.answer["guide"])
        return ""

    def drop(self, deck):
        """The deck goes back to the task's own instructions; a question on
        its way is forgotten with them."""
        with self._lock:
            self._asked.pop(deck, None)
        self._keep.drop_guide(deck)

    def sweep(self):
        """Keep the notes that came in while nobody looked."""
        with self._lock:
            ended = [deck for deck, asking in self._asked.items() if not asking.pending()]
            found = [(deck, self._asked.pop(deck)) for deck in ended]
        for deck, asking in found:
            if asking.answer is not None:
                self._keep.set_guide(deck, asking.answer["guide"])
