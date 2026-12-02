# rooms/world/app/ankifeed/routes.py — the API of Card Feed. Every route takes
# the page's login (or the key) and answers JSON; a refusal is {"error":
# code, "sentence": ...}. A deck and a card are named by the numbers the
# cards' room gives them.
#
#   GET    /world/api/ankifeed    {"places": [{"deck", "position"}]: how far
#          the feed has come in each deck, "guides": [{"deck", "guide",
#          "made"}]: the notes there are}
#   PUT    /world/api/ankifeed/decks/<deck>/place   {"position": number}:
#          the place in the deck's order of the card the feed shows next
#   POST   /world/api/ankifeed/pairs   {"deck": the deck whose notes hold for
#          these cards (0: none), "cards": [{"card", "question", "answer"}]}:
#          the cards the feed is about to show, as the cards' room has them.
#          Answers {"cards": [{"card", "pairs": [{"question", "answer"}],
#          "skip"}] for those whose pairs are there (no pair: show the card
#          as it is, or with "skip" pass it over: the AI found nothing to
#          ask on it), "asking": the AI is at work on the others, "trouble":
#          why it is not ("ai_off", "no_ai", "no_login", "busy", "failed",
#          or "")}
#   GET    /world/api/ankifeed/decks/<deck>/guide   {"deck", "guide" ("" for
#          none), "asking": "" | "asking" | "failed"}
#   POST   /world/api/ankifeed/decks/<deck>/guide   {"cards": [{"question",
#          "answer"}]}: a sample of the deck; the AI writes notes from it.
#          Answers {"asking"}
#   DELETE /world/api/ankifeed/decks/<deck>/guide   the deck has no notes again
#
# The cards are told by the page, which has them from the room that holds
# the cards, with the player's login there: this server asks no other room.

from ai.tasks import feed_guide, feed_pairs
from ankifeed.refusals import Refused
from core.web import CAP_JSON, HttpError, Route, json_response

DECK = r"/world/api/ankifeed/decks/(?P<deck>[1-9][0-9]{0,15})"
MOST_CARDS = 20              # cards one look names
SIDE_MAX = feed_pairs.SIDE_MAX     # characters of one side of a card, as the cards' room hands them out
CAP_CARDS = 512 * 1024       # bytes of a request that brings cards' text
LARGEST = 2 ** 53            # the largest whole number the page counts with


def _bad(sentence):
    return HttpError(400, "bad_request", sentence)


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def _sides(card):
    """Is `card` an object with a question and an answer, each a text with
    something in it?"""
    return isinstance(card, dict) and all(
        isinstance(card.get(side), str) and 0 < len(card[side]) <= SIDE_MAX
        for side in ("question", "answer"))


def routes(app):
    feeds = app.feeds

    def of(act):
        """A route of the feed: act(req) answers what is sent."""
        def handler(req):
            try:
                return json_response(act(req))
            except Refused as error:
                raise HttpError(error.status, error.code, error.sentence)
        return handler

    def deck(req):
        return int(req.params["deck"])

    def place(req):
        position = req.json().get("position")
        if not _whole(position, 0, LARGEST):
            raise _bad("A place in a deck is a number, counted from 0.")
        return feeds.place(deck(req), position)

    def pairs(req):
        body = req.json()
        notes, cards = body.get("deck"), body.get("cards")
        if not _whole(notes, 0, LARGEST):
            raise _bad("The deck whose notes hold is named by its number, or is 0.")
        if (not isinstance(cards, list) or not 0 < len(cards) <= MOST_CARDS
                or not all(_sides(card) and _whole(card.get("card"), 1, LARGEST) for card in cards)
                or len({card["card"] for card in cards}) != len(cards)):
            raise _bad("At most %d cards are told at once, each once, with its number, its "
                       "question and its answer." % MOST_CARDS)
        return feeds.look(notes, cards)

    def ask_guide(req):
        cards = req.json().get("cards")
        if (not isinstance(cards, list) or not 0 < len(cards) <= feed_guide.CARDS_MAX
                or not all(_sides(card) for card in cards)):
            raise _bad("A sample is at most %d cards, each with its question and its answer."
                       % feed_guide.CARDS_MAX)
        return feeds.ask_guide(deck(req), cards)

    return [
        Route("GET", r"/world/api/ankifeed", of(lambda req: feeds.state()), "any"),
        Route("PUT", DECK + r"/place", of(place), "any", CAP_JSON),
        Route("POST", r"/world/api/ankifeed/pairs", of(pairs), "any", CAP_CARDS),
        Route("GET", DECK + r"/guide", of(lambda req: feeds.guide(deck(req))), "any"),
        Route("POST", DECK + r"/guide", of(ask_guide), "any", CAP_CARDS),
        Route("DELETE", DECK + r"/guide", of(lambda req: feeds.drop_guide(deck(req))), "any", CAP_JSON),
    ]
