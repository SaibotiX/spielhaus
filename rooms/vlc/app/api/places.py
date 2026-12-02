# rooms/vlc/app/api/places.py — where films and songs were left.
#
#   GET    /vlc/api/places          every place: {"places": {id: [second,
#                                   length, seen]}}
#   PUT    /vlc/api/places/<id>     {"second", "length"}: it stands there now
#   DELETE /vlc/api/places/<id>     forget it

from core.web import CAP_JSON, HttpError, Route, json_response

ID = r"/vlc/api/places/(?P<id>[0-9a-f]{16})"
GONE = "This is no longer in the house's library."


def routes(app):
    def everything(req):
        return json_response({"places": app.places.all()})

    def put(req):
        body = req.json()
        second, length = body.get("second"), body.get("length")
        for value in (second, length):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 1e7:
                raise HttpError(400, "bad_place", "A place is a number of seconds.")
        if app.library.find(req.params["id"]) is None:
            raise HttpError(404, "no_file", GONE)
        app.places.put(req.params["id"], float(second), float(length))
        return json_response({"kept": True})

    def forget(req):
        app.places.forget(req.params["id"])
        return json_response({"forgotten": True})

    return [
        Route("GET", r"/vlc/api/places", everything, "any"),
        Route("PUT", ID, put, "any", cap=CAP_JSON),
        Route("DELETE", ID, forget, "any"),
    ]
