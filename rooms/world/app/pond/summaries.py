# rooms/world/app/pond/summaries.py — the one line the AI says about the
# cards a koi came for: what they were about. It is asked for when the
# player looks at a koi (or at its brooch) for the first time, never for a
# koi nobody looks at, and kept with the koi from then on.
#
# The page brings the cards' text (it has it from the cards' room, with the
# player's login there); this room hands it to the AI and keeps nothing of
# it, in the database or in the log. Only the line is kept. While a line
# is on its way the question is held in memory; a line that never comes
# (the AI room is down, the answer was no usable line) leaves the koi
# without one, and the next look may ask again.

import threading

from ai.tasks import koi_cards
from pond.refusals import Refused

AI_OFF = "The AI is switched off in the phone's settings."
NO_AI = "The AI room cannot be reached right now."


class Summaries:
    def __init__(self, keep, runner, allowed):
        # allowed(): may the AI be used at all (the player's switch)
        self._keep, self._runner, self._allowed = keep, runner, allowed
        self._lock = threading.Lock()
        self._asked = {}             # (pond, koi) -> the Asking on its way

    def ask(self, site, fish, cards):
        """Ask for the line about the koi `fish` (as keep.koi answers it),
        whose cards' text is `cards` ([{"question", "answer"}]). Answers
        "done" when it has one already, else "asking"."""
        if fish["summary"]:
            return "done"
        if not self._allowed():
            raise Refused(409, "ai_off", AI_OFF)
        key = (site.address, fish["id"])
        with self._lock:
            if key in self._asked:
                return "asking"
            if not self._runner.available():
                raise Refused(503, "no_ai", NO_AI)
            self._asked[key] = self._runner.ask(koi_cards, cards)
        return "asking"

    def look(self, site, number):
        """How the question about koi `number` stands: "" (none is on its
        way), "asking", or "failed" (said once). A line that came in is
        kept before this answers."""
        key = (site.address, number)
        with self._lock:
            asking = self._asked.get(key)
            if asking is None:
                return ""
            if asking.pending():
                return "asking"
            del self._asked[key]
        if asking.answer is None:
            return "failed"
        self._keep.summarize(site.address, number, asking.answer["line"])
        return ""

    def sweep(self):
        """Keep the lines that came in while nobody looked."""
        with self._lock:
            ended = [key for key, asking in self._asked.items() if not asking.pending()]
            found = [(key, self._asked.pop(key)) for key in ended]
        for (pond, number), asking in found:
            if asking.answer is not None:
                self._keep.summarize(pond, number, asking.answer["line"])
