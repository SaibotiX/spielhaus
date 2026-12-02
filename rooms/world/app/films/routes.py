# rooms/world/app/films/routes.py — the API a screen of the world talks to
# (www/plans/screen). Every route takes the page's login (or the key, for
# scripts such as wire.sh); a refusal is {"error": code, "sentence":
# ...} with a sentence written for whoever watches.
#
#   GET /world/api/films               the kinds of film the house has
#                                      (series, movies, tube), each with how
#                                      many films it holds
#   GET /world/api/films/kinds/<kind>  one kind's films: its groups (a
#                                      series, a film's folder), their parts
#                                      (a season) and the films in them
#   GET /world/api/films/<id>          one film's video, whole or the part a
#                                      Range header names
#
# A film is known by its id; no path or file name is ever part of an
# address.

from core.web import HttpError, Route, json_response
from media import stream

FILM = r"/world/api/films/(?P<film>[0-9a-f]{16})"
KIND = r"/world/api/films/kinds/(?P<kind>[a-z]{1,16})"
AT_A_TIME = 6                # a film that plays holds a place or two, a jump in it one more

NO_FILMS = "There are no films in the house yet. What the Movies, Series and Tube rooms bring in shows up here."
NO_KIND = "The house has no films of that kind."
BUSY = "Films are being shown in too many places at once. Close one and try again."
GONE = "This film is no longer in the house's library."
BEYOND = "The film is shorter than that."


def routes(app):
    sender = stream.Sender(AT_A_TIME, BUSY, ("no_film", GONE), BEYOND)

    def kinds(req):
        found = app.films.kinds()
        return json_response({"kinds": found,
                              "sentence": "" if any(kind["films"] for kind in found) else NO_FILMS})

    def kind(req):
        shelf = app.films.shelf(req.params["kind"])
        if shelf is None:
            raise HttpError(404, "no_kind", NO_KIND)
        shelf.look()
        return json_response(shelf.catalogue())

    def film(req):
        return sender.answer(lambda: app.films.open(req.params["film"]), req.headers.get("Range"))

    return [
        Route("GET", r"/world/api/films", kinds, "any"),
        Route("GET", KIND, kind, "any"),
        Route("GET", FILM, film, "any"),
    ]
