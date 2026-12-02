# rooms/world/app/vocabulary/cards.py — turns a word into a card of a duel: a
# question about it with four choices, one of them right, and what to show
# once it is answered.
#
# Which kinds of question a duel asks depends on its level of difficulty
# (LEVELS below; the same names as the page's own table of levels in
# www/games/vocabulary/levels.js, which says how the shape moves). A card
# tries the kinds its level allows in a random order and takes the first
# that fits the word.
#
# A card: {"id", "kind", "key", "source", "ask", "show", "context",
# "choices", "answer", "reveal": {"word", "reading", "gloss", "form"}}.
# `answer` is the right choice's place. The page gets it with the card: the
# game is the player's own, and an answer must be judged the moment it is
# given, without a question to the server.

from vocabulary import kinds
from vocabulary.kinds import form as formkind

LEVELS = {
    "easy": ("meaning", "meaning", "reading", "form"),   # a name twice: asked more often
}


def make(item, others, level, chance, card_id, source):
    """The card for `item`, or None when no kind of question fits it."""
    order = list(LEVELS[level])
    chance.shuffle(order)
    for name in dict.fromkeys(order):
        kind = kinds.ALL[name]
        parts = kind.make(item, others, chance)
        if parts is not None:
            return dict(parts, id=card_id, kind=name, key=item["key"], source=source,
                        ask=kind.ASK,
                        reveal={"word": item["word"], "reading": item["reading"],
                                "gloss": item["gloss"],
                                "form": formkind.chain(item["steps"])})
    return None
