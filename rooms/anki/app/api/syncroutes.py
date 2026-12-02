# rooms/anki/app/api/syncroutes.py — the API's rows for the exchange with
# AnkiWeb: sign in and out, the usual sync, the exchange of the whole
# collection, the media, and the switch of the automatic sync.
#
# The AnkiWeb password passes through here once, in the body of the sign-in,
# straight to Anki's own sign-in code; it is written nowhere and logged
# nowhere (the room has no request log). What AnkiWeb answers with stays
# inside the engine (app/bridge/ops_sync.py): no row answers with it.
#
# The exchange of the whole collection replaces one side with the other, so
# it takes the second look (core/tickets.py): the look says in a sentence
# what would be gone, the exchange needs its ticket.

from api.asks import ask, begin, pick
from core.web import CAP_JSON, HttpError, Route, json_response

UPLOAD = ("This puts the room's collection (%d note(s), %d card(s)) in the place of the one "
          "AnkiWeb holds. Whatever only AnkiWeb has, such as reviews made on a phone that "
          "synced, is gone, and every other device is asked to take everything from AnkiWeb "
          "again.")
DOWNLOAD = ("This puts AnkiWeb's collection in the place of the room's: the %d note(s) and "
            "%d card(s) here are replaced, and whatever only the room has is gone. Anki's own "
            "backup of them is made first.")


def routes(app):
    def state(req):
        seen = ask(app, "sync.state", quiet=True, quick=True)
        running = app.engine.running()
        seen.update(auto=app.keeper.auto(),
                    job=running and {"id": running.id, "what": running.what})
        return json_response(seen)

    def login(req):
        return json_response(ask(app, "sync.login", pick(req.json(), "user", "password")))

    def full_look(req):
        upload = req.json().get("upload")
        allowed = ask(app, "sync.state", quiet=True, quick=True).get("full")
        if type(upload) is not bool or not allowed or \
                not allowed["upload" if upload else "download"]:
            raise HttpError(409, "not_that_way", "AnkiWeb does not ask for that exchange now; "
                            "sync first.")
        info = ask(app, "engine.info", quiet=True)
        sentence = (UPLOAD if upload else DOWNLOAD) % (info["notes"], info["cards"])
        return json_response({"sentence": sentence, "notes": info["notes"],
                              "cards": info["cards"],
                              "ticket": app.tickets.issue("full:%s" % upload)})

    def full(req):
        body = req.json()
        upload = body.get("upload")
        if type(upload) is not bool:
            raise HttpError(400)
        app.tickets.redeem(body.get("ticket"), "full:%s" % upload)
        return begin(app, "sync.full", {"upload": upload}, "exchange")

    def auto(req):
        on = req.json().get("on")
        if type(on) is not bool:
            raise HttpError(400)
        app.keeper.set_auto(on)
        return json_response({"auto": on})

    return [
        Route("GET", r"/anki/api/sync", state, "any"),
        Route("POST", r"/anki/api/sync/login", login, "any", cap=4096),
        Route("POST", r"/anki/api/sync/logout",
              lambda req: json_response(ask(app, "sync.logout")), "any"),
        Route("POST", r"/anki/api/sync/run", lambda req: begin(app, "sync.run", {}, "sync"),
              "any"),
        Route("POST", r"/anki/api/sync/full/look", full_look, "any", cap=CAP_JSON),
        Route("POST", r"/anki/api/sync/full", full, "any", cap=CAP_JSON),
        Route("POST", r"/anki/api/sync/media",
              lambda req: json_response(ask(app, "sync.media", quiet=True)), "any"),
        Route("PUT", r"/anki/api/sync/auto", auto, "any", cap=CAP_JSON),
    ]
