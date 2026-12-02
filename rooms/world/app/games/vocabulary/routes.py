# rooms/world/app/games/vocabulary/routes.py — the vocabulary duel's API.
#
#   GET  /world/api/ebooks    the Japanese e-books the words can come from,
#                             each with how far its words have been gathered
#   POST /world/api/duels     {"encounter": "<grid>/<name>", "talk": "..."}:
#                             begin a duel; answers its id and first cards
#   POST /world/api/duels/<id>/answers   {"answers": [{"key", "right"}],
#                             "want": n}: note answers, deal n more cards
#   POST /world/api/duels/<id>/result    {"won": bool, "seconds": n}: end it

from core.web import CAP_JSON, HttpError, Route, json_response
from games.vocabulary import duels as duelsmod

DUEL = r"/world/api/duels/(?P<duel>[0-9a-f]{16})"
NO_EBOOKS = "There are no Japanese e-books in the library yet."


def _bad(sentence):
    return HttpError(400, "bad_request", sentence)


def routes(app, duels):
    def refusal(error):
        return HttpError(error.status, error.code, error.sentence)

    def progress(row):
        trouble = app.gatherer.trouble(row["id"])
        if trouble:
            return trouble
        chapter, sentence, finished = app.gatherer.place(row["id"])
        waiting = app.gatherer.waiting(row["id"])
        if finished:
            return "Read to the end; %d word(s) still wait." % waiting
        if chapter == 0 and sentence == 0:
            return "Not begun yet."
        return "Read into part %d of %d; %d word(s) wait." % (chapter + 1, row["chapters"], waiting)

    def ebooks(req):
        app.shelf.look()
        found = [{"id": row["id"], "title": row["title"], "author": row["author"],
                  "progress": progress(row)} for row in app.shelf.japanese()]
        return json_response({"ebooks": found, "sentence": "" if found else NO_EBOOKS})

    def start(req):
        body = req.json()
        encounter, talk = body.get("encounter"), body.get("talk", "")
        if not isinstance(encounter, str) or not isinstance(talk, str):
            raise _bad("A duel needs an encounter and, at most, what you told.")
        try:
            return json_response(duels.start(encounter, talk), 201)
        except duelsmod.Refused as error:
            raise refusal(error)

    def answers(req):
        body = req.json()
        given, want = body.get("answers"), body.get("want")
        if (not isinstance(given, list) or len(given) > 200 or isinstance(want, bool)
                or not isinstance(want, int) or want < 0):
            raise _bad("Answers are a list, and want is a number.")
        for answer in given:
            if (not isinstance(answer, dict) or not isinstance(answer.get("key"), str)
                    or not isinstance(answer.get("right"), bool)):
                raise _bad("An answer names a word's key and whether it was right.")
        try:
            return json_response(duels.answers(req.params["duel"], given, want))
        except duelsmod.Refused as error:
            raise refusal(error)

    def result(req):
        body = req.json()
        won, seconds = body.get("won"), body.get("seconds")
        if (not isinstance(won, bool) or isinstance(seconds, bool)
                or not isinstance(seconds, (int, float)) or not 0 <= seconds < 86400):
            raise _bad("A result says whether it was won and how many seconds it took.")
        try:
            return json_response(duels.result(req.params["duel"], won, float(seconds)))
        except duelsmod.Refused as error:
            raise refusal(error)

    return [
        Route("GET", r"/world/api/ebooks", ebooks, "any"),
        Route("POST", r"/world/api/duels", start, "any", CAP_JSON),
        Route("POST", DUEL + r"/answers", answers, "any", CAP_JSON),
        Route("POST", DUEL + r"/result", result, "any", CAP_JSON),
    ]
