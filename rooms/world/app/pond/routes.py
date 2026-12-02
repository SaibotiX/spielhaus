# rooms/world/app/pond/routes.py — the API of the world's ponds. A pond is
# named by its place and its name there, <grid>/<name>, as the page's
# feature knows itself. Every route takes the page's login (or the key) and
# answers JSON; a refusal is {"error": code, "sentence": ...}.
#
#   GET  /world/api/ponds/<grid>/<name>          how the pond stands (pond/keep.py)
#   POST /world/api/ponds/<grid>/<name>/reviews  {"today": day, "reviews":
#        [{"id", "day", "card", "ease"}], "more": true | false}: the cards
#        that were answered, as the cards' room tells them, oldest first;
#        answers {"events": what happened (pond/rules.py), "state"}
#   GET  .../koi/<number>           one koi: its cards, its line
#   POST .../koi/<number>/summary   {"cards": [{"question", "answer"}]}: ask
#        the AI for the line about these cards; answers {"asking"}
#   GET  .../trees?before=<number>  the old trees, the newest first
#   GET  .../lost?before=<number>   the koi that were lost, the last first
#   POST .../trees/<number>/place   {"dx", "dy"}: plant that old tree out,
#        so many tiles from the standing tree; answers the state
#   DELETE .../trees/<number>/place take it back into the book
#
# The cards are told by the page, which has them from the room that holds
# the cards, with the player's login there: this server asks no other room.

from core.web import CAP_JSON, HttpError, Route, json_response
from pond import days
from pond.refusals import Refused

POND = r"/world/api/ponds/(?P<grid>[a-z][a-z0-9-]{0,40})/(?P<name>[a-z][a-z0-9-]{0,40})"
NUMBER = r"(?P<number>[1-9][0-9]{0,8})"
MOST_REVIEWS = 500           # cards one call may tell of
MOST_CARDS = 20              # cards one koi's line is asked about
SIDE_MAX = 300               # characters of one side of a card
LARGEST = 2 ** 53            # the largest whole number the page counts with
REACH = 64                   # tiles from its tree, at most, a place for a tree is given in


def _bad(sentence):
    return HttpError(400, "bad_request", sentence)


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def _told(body):
    """The cards as the page sent them, checked for their shape."""
    today, reviews, more = body.get("today"), body.get("reviews"), body.get("more", False)
    if not days.is_day(today) or type(more) is not bool:
        raise _bad("The cards come with the day it is, written as 2030-05-20.")
    if not isinstance(reviews, list) or len(reviews) > MOST_REVIEWS:
        raise _bad("At most %d cards are told at once." % MOST_REVIEWS)
    for review in reviews:
        if (not isinstance(review, dict) or not _whole(review.get("id"), 1, LARGEST)
                or not _whole(review.get("card"), 1, LARGEST) or not _whole(review.get("ease"), 1, 4)
                or not days.is_day(review.get("day")) or review["day"] > today):
            raise _bad("A card is told with its answer's number, its own, how it was answered "
                       "(1 to 4) and its day, which is not after today.")
    return today, reviews, more


def _before(req):
    value = (req.query.get("before") or ["0"])[0]
    if not (value.isascii() and value.isdigit()) or len(value) > 9:
        raise _bad("before is a number.")
    return int(value)


def routes(app):
    ponds = app.ponds

    def at(act):
        """A route of one pond: act(site, req) answers what is sent."""
        def handler(req):
            site = ponds.site("%s/%s" % (req.params["grid"], req.params["name"]))
            if site is None:
                raise HttpError(404, "no_pond", "There is no such pond in the world.")
            try:
                return json_response(act(site, req))
            except Refused as error:
                raise HttpError(error.status, error.code, error.sentence)
        return handler

    def number(req):
        return int(req.params["number"])

    def summarize(site, req):
        cards = req.json().get("cards")
        if (not isinstance(cards, list) or not 0 < len(cards) <= MOST_CARDS
                or not all(isinstance(card, dict) and all(
                    isinstance(card.get(side), str) and len(card[side]) <= SIDE_MAX
                    for side in ("question", "answer")) for card in cards)):
            raise _bad("A koi's cards are told with their question and their answer, as text.")
        return ponds.summarize(site, number(req), cards)

    def plant(site, req):
        body = req.json()
        dx, dy = body.get("dx"), body.get("dy")
        if not _whole(dx, -REACH, REACH) or not _whole(dy, -REACH, REACH):
            raise _bad("A place for a tree is so many tiles from the standing tree: dx and dy.")
        return ponds.plant(site, number(req), dx, dy)

    return [
        Route("GET", POND, at(lambda site, req: ponds.state(site)), "any"),
        Route("POST", POND + r"/reviews",
              at(lambda site, req: ponds.take(site, *_told(req.json()))), "any", CAP_JSON),
        Route("GET", POND + r"/koi/" + NUMBER, at(lambda site, req: ponds.koi(site, number(req))),
              "any"),
        Route("POST", POND + r"/koi/" + NUMBER + r"/summary", at(summarize), "any", CAP_JSON),
        Route("GET", POND + r"/trees", at(lambda site, req: ponds.trees(site, _before(req))),
              "any"),
        Route("GET", POND + r"/lost", at(lambda site, req: ponds.lost(site, _before(req))),
              "any"),
        Route("POST", POND + r"/trees/" + NUMBER + r"/place", at(plant), "any", CAP_JSON),
        Route("DELETE", POND + r"/trees/" + NUMBER + r"/place",
              at(lambda site, req: ponds.take_back(site, number(req))), "any", CAP_JSON),
    ]
