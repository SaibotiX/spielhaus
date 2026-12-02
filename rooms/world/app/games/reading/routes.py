# rooms/world/app/games/reading/routes.py — the reading game's API.
#
#   GET  /world/api/reading/ebooks    the e-books that can be read, each
#                             with how far the player is in it
#   POST /world/api/reading/sittings  {"encounter": "<grid>/<name>"}: begin a
#                             sitting; answers its id, the book and the task
#   POST /world/api/reading/sittings/<id>/pages   what the reader shows now
#                             (see below); answers the sentences read so far
#   POST /world/api/reading/sittings/<id>/close   the same body: the book is
#                             closed; answers how the sitting goes on
#   GET  /world/api/reading/sittings/<id>         the sitting as it stands:
#                             waiting for questions, the questions, waiting
#                             for the marks, or its end
#   POST /world/api/reading/sittings/<id>/answers {"answers": ["...", ...]}
#
# What the reader shows is told by the page, which asks the reader for it:
# {"book": the open book's path as the reader knows it, "mark": where the
# stretch that is being read begins, "end": where it ends (the end of the
# furthest page reached), "text": the text between the two, "page", "pages":
# the reader's page number and page count}. A stretch of two hundred
# sentences is a long text, so these two routes take a larger body.

from core.web import CAP_JSON, HttpError, Route, json_response
from games.reading import sittings as sittingsmod

SITTING = r"/world/api/reading/sittings/(?P<sitting>[0-9a-f]{16})"
CAP_TEXT = 768 * 1024
NO_EBOOKS = "There are no Japanese e-books in the library yet."


def _bad(sentence):
    return HttpError(400, "bad_request", sentence)


def _told(body):
    """The reader's news as the page sent it, checked for its shape."""
    told = {name: body.get(name) for name in ("book", "mark", "end", "text", "page", "pages")}
    if not all(isinstance(told[name], str) for name in ("book", "mark", "end", "text")):
        raise _bad("The reader's news names a book, a mark, an end and a text.")
    for name in ("page", "pages"):
        if type(told[name]) is not int or not 0 <= told[name] < 10 ** 7:
            raise _bad("The reader's page and page count are numbers.")
    return told


def routes(app, sittings, marks):
    def guarded(act):
        def handler(req):
            try:
                return act(req)
            except sittingsmod.Refused as error:
                raise HttpError(error.status, error.code, error.sentence)
        return handler

    def progress(row):
        mark = marks.get(row["id"])
        if mark["sittings"] == 0 and not mark["mark"]:
            return "Not begun yet."
        where = ("page %d of %d" % (mark["page"], mark["pages"]) if mark["pages"]
                 else "its first pages")
        return "At %s; %d sentence(s) read in %d sitting(s), %d more since." % (
            where, mark["total"], mark["sittings"], mark["sentences"])

    def ebooks(req):
        app.shelf.look()
        found = [{"id": row["id"], "title": row["title"], "author": row["author"],
                  "progress": progress(row)} for row in app.shelf.japanese()]
        return json_response({"ebooks": found, "sentence": "" if found else NO_EBOOKS})

    def start(req):
        encounter = req.json().get("encounter")
        if not isinstance(encounter, str):
            raise _bad("A sitting needs an encounter.")
        return json_response(sittings.start(encounter), 201)

    def pages(req):
        return json_response(sittings.pages(req.params["sitting"], _told(req.json())))

    def close(req):
        return json_response(sittings.close(req.params["sitting"], _told(req.json())))

    def get(req):
        return json_response(sittings.get(req.params["sitting"]))

    def answers(req):
        given = req.json().get("answers")
        if (not isinstance(given, list) or len(given) > 20
                or not all(isinstance(answer, str) for answer in given)):
            raise _bad("Answers are a list of texts.")
        return json_response(sittings.answers(req.params["sitting"], given))

    return [
        Route("GET", r"/world/api/reading/ebooks", ebooks, "any"),
        Route("POST", r"/world/api/reading/sittings", guarded(start), "any", CAP_JSON),
        Route("POST", SITTING + r"/pages", guarded(pages), "any", CAP_TEXT),
        Route("POST", SITTING + r"/close", guarded(close), "any", CAP_TEXT),
        Route("GET", SITTING, guarded(get), "any"),
        Route("POST", SITTING + r"/answers", guarded(answers), "any", CAP_JSON),
    ]
