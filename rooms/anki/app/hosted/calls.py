# rooms/anki/app/hosted/calls.py — the calls of Anki's own pages. A page
# posts a small binary message to /anki/pages/_anki/<method>; this is the
# table of the methods the room passes on to Anki's core, and nothing that
# is not in it is found.
#
# The table is the fence. It holds what the three hosted screens need (a
# deck's options, the statistics, a card's history) and nothing that takes a
# path, reads a file, fetches an address or imports anything; the engine
# keeps the same list and checks again (app/bridge/ops_hosted.py). Two
# methods only tell the desktop program about its own window and are
# answered here with nothing. A call that changes the collection is counted
# (`saved`), which is how the screen around the page learns that the options
# were saved and can go back to the decks.

import base64

from api.asks import ask
from core.web import HttpError, Response, Route, json_response

BODY_MAX = 16 * 1024 * 1024
LONG = 2 * 3600                  # seconds a computing call may take
# method -> does it change the collection
WORK = {
    "i18nResources": False, "graphs": False, "getGraphPreferences": False,
    "setGraphPreferences": True, "cardStats": False, "getReviewLogs": False,
    "getDeckConfigsForUpdate": False, "updateDeckConfigs": True,
    "getIgnoredBeforeCount": False, "getRetentionWorkload": False, "computeFsrsParams": False,
    "computeOptimalRetention": False, "evaluateParamsLegacy": False,
    "getOptimalRetentionParameters": False, "simulateFsrsReview": False,
    "simulateFsrsWorkload": False, "getConfigJson": False, "setConfigJson": True,
    "getConfigBool": False, "getDeckNames": False, "congratsInfo": False,
}
QUICK = ("latestProgress", "setWantsAbort")
WINDOW = ("deckOptionsReady", "deckOptionsRequireClose")     # the desktop's window only


class Calls:
    def __init__(self, app):
        self._app = app
        self.saved = 0           # how often a deck's options were saved
        self.closed = 0          # how often a page asked to be closed

    def post(self, req):
        method = req.params["method"]
        if req.headers.get("Content-Type", "") != "application/binary":
            raise HttpError(400, "bad_request", "A page's call is a binary message.")
        if method in WINDOW:
            if method == "deckOptionsRequireClose":
                self.closed += 1
            return Response(204, b"", [("Cache-Control", "no-store")])
        if method in QUICK:
            op, how = "hosted.quick", {"quick": True, "quiet": True}
        elif method in WORK:
            op, how = "hosted.call", {"changes": WORK[method], "seconds": LONG,
                                      "quiet": not WORK[method]}
        else:
            raise HttpError(404, "not_listed", "That call is not one the room passes on.")
        answer = ask(self._app, op, {"method": method,
                                     "body": base64.b64encode(req.body).decode("ascii")}, **how)
        if method == "updateDeckConfigs":
            self.saved += 1
        body = base64.b64decode(answer.get("body", ""))
        if not body:
            return Response(204, b"", [("Cache-Control", "no-store")])
        return Response(200, body, [("Content-Type", "application/binary"),
                                    ("X-Content-Type-Options", "nosniff"),
                                    ("Cache-Control", "no-store")])

    def events(self, req):
        return json_response({"saved": self.saved, "closed": self.closed})


def routes(app):
    return [
        Route("POST", r"/anki/pages/_anki/(?P<method>[A-Za-z0-9]{1,60})", app.calls.post, "any",
              cap=BODY_MAX),
        Route("GET", r"/anki/api/pages/events", app.calls.events, "any"),
    ]
