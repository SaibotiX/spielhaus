# rooms/anki/app/api/lend.py — the rows of the API that the room lends to a
# page of the same door (the World room: its place for cards shows this
# room's screens in a frame and asks what was studied; its feed of cards
# reads a deck through; the README's "Lending the screens"):
#
#   GET /anki/api/studied?after=<number>&from=<day>
#       the answers given, oldest first: {"today": the day of studying it
#       is now, "reviews": [{"id", "card", "ease", "day"}], "more"}. `after`
#       takes the answers after that one (an answer's number), `from` those
#       of that day (2030-05-20) and later; with neither, today's.
#   GET /anki/api/studied/cards?cards=<number>,<number>,...
#       those cards, each with its question and its answer as one line of
#       text: {"cards": [{"card", "question", "answer"}]}
#   GET /anki/api/lent/decks
#       the decks cards can be read from, as Anki lists them: {"decks":
#       [{"id", "name", "cards": with those of the decks inside it,
#       "children": the decks inside it}]}
#   GET /anki/api/lent/cards?deck=<number>&from=<number>
#       the cards of that deck and of the decks inside it, in the order a
#       deck is read through, from the `from`-th on (the first, 0, when it is
#       not given), twenty at most: {"deck", "total", "from", "cards":
#       [{"card", "deck", "question", "answer"}]}
#
# All four only read, and all need the login or the key like every other
# row. They are asked while somebody studies or looks at a feed, every few
# seconds or minutes; so they count as nobody doing anything (`quiet`), or
# the automatic sync would wait for ever. What the engine does with them:
# app/bridge/ops_lend.py.

from api.asks import ask
from core.web import HttpError, Route, json_response

PAGE = 500                       # answers in one reply
CARDS_MOST = 20
NUMBER_DIGITS = 16


def _number(text):
    if not (text.isascii() and text.isdigit()) or len(text) > NUMBER_DIGITS:
        raise HttpError(400)
    return int(text)


def routes(app):
    def studied(req):
        args = {"limit": PAGE}
        if req.arg("after"):
            args["after"] = _number(req.arg("after"))
        if req.arg("from"):
            args["since"] = req.arg("from")
        return json_response(ask(app, "studied.reviews", args, quiet=True))

    def cards(req):
        named = [_number(part) for part in req.arg("cards").split(",")]
        if not 0 < len(named) <= CARDS_MOST or 0 in named:
            raise HttpError(400)
        return json_response(ask(app, "studied.cards", {"cards": named}, quiet=True))

    def decks(req):
        return json_response(ask(app, "lent.decks", quiet=True))

    def lent(req):
        deck = _number(req.arg("deck"))
        if deck == 0:
            raise HttpError(400)
        args = {"deck": deck, "start": _number(req.arg("from", "0")), "limit": CARDS_MOST}
        return json_response(ask(app, "lent.cards", args, quiet=True))

    return [
        Route("GET", r"/anki/api/studied", studied, "any"),
        Route("GET", r"/anki/api/studied/cards", cards, "any"),
        Route("GET", r"/anki/api/lent/decks", decks, "any"),
        Route("GET", r"/anki/api/lent/cards", lent, "any"),
    ]
