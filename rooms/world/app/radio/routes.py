# rooms/world/app/radio/routes.py — the API the radio's part of the page
# talks to. Every route takes the page's login (or the key, for scripts such
# as wire.sh); a refusal is {"error": code, "sentence": ...} with a
# sentence written for the listener.
#
#   GET    /world/api/radio               the music of the house: every
#                                         artist with its albums and their
#                                         songs; and whether a wish can be
#                                         made right now
#   GET    /world/api/radio/songs/<id>    one song's audio, whole or the
#                                         part a Range header names
#   POST   /world/api/radio/wishes        {"text": "..."}: a wish; answers
#                                         it as it stands (201)
#   GET    /world/api/radio/wishes/<id>   the wish as it stands now
#   DELETE /world/api/radio/wishes/<id>   stop following it

from core.web import CAP_JSON, HttpError, Route, json_response
from radio import wishes as wishesmod

SONG = r"/world/api/radio/songs/(?P<song>[0-9a-f]{16})"
WISH = r"/world/api/radio/wishes/(?P<wish>[0-9a-f]{16})"
NO_MUSIC = "There is no music in the house yet. What the Music room brings in shows up here."


def routes(app):
    def refusal(error):
        return HttpError(error.status, error.code, error.sentence)

    def radio(req):
        count = app.library.look()
        return json_response({"library": app.library.catalogue(),
                              "sentence": "" if count else NO_MUSIC,
                              "wishes": app.wishes.about()})

    def song(req):
        return app.audio.answer(req.params["song"], req.headers.get("Range"))

    def wish_start(req):
        text = req.json().get("text")
        if not isinstance(text, str):
            raise HttpError(400, "bad_request", wishesmod.EMPTY)
        try:
            return json_response({"wish": app.wishes.start(text)}, 201)
        except wishesmod.Refused as error:
            raise refusal(error)

    def wish_get(req):
        try:
            return json_response({"wish": app.wishes.get(req.params["wish"])})
        except wishesmod.Refused as error:
            raise refusal(error)

    def wish_drop(req):
        try:
            app.wishes.drop(req.params["wish"])
        except wishesmod.Refused as error:
            raise refusal(error)
        return json_response({"ok": True})

    return [
        Route("GET", r"/world/api/radio", radio, "any"),
        Route("GET", SONG, song, "any"),
        Route("POST", r"/world/api/radio/wishes", wish_start, "any", CAP_JSON),
        Route("GET", WISH, wish_get, "any"),
        Route("DELETE", WISH, wish_drop, "any"),
    ]
