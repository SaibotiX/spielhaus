# rooms/swarm/app/api/trials.py — the trials (quality/trials.py) from the
# page: start one, list them, look into one.
#
#   GET  /swarm/api/trials         the newest trials with their summaries
#   POST /swarm/api/trials         {"kind": "sample", "n": 100} or
#                                  {"kind": "search", "queries": [...], "top": 10}
#   GET  /swarm/api/trials/<n>     every torrent of one trial with what its
#                                  check found (names: a logged-in page alone)
# One trial runs at a time: a second one would only make both slower.

from core.web import CAP_JSON, HttpError, Route, json_response
from db import pg
from quality import trials as trialsmod


def routes(app):
    def listing(req):
        app.trials.settle()
        return json_response({"trials": app.trials.listing()})

    def start(req):
        if not app.keeper.schema_ok or app.scheduler.paused:
            raise HttpError(409, "paused", "No trial can run right now: the room is held, starting, or between "
                                           "two generations.")
        if any(trial["state"] == "running" for trial in app.trials.listing(5)):
            raise HttpError(409, "busy", "A trial is running; wait for it to finish.")
        try:
            number = app.trials.start(req.json())
        except trialsmod.BadTrial:
            raise HttpError(400, "bad_trial", "A trial is a sample of 1 to 500 torrents, or 1 to 20 searches "
                                              "with their first 1 to 50 answers.")
        except (pg.PgError, pg.PgGone):
            raise HttpError(503, "no_index", "The index is not there right now.")
        return json_response({"id": number})

    def one(req):
        found = app.trials.rows(int(req.params["trial"]))
        if found is None:
            raise HttpError(404)
        rows, plan = found
        return json_response({"plan": plan, "rows": [
            {"h": row[0], "name": row[1], "size": row[2], "state": row[3], "seeds": row[4], "connected": row[5],
             "tried": row[6], "peers_found": row[7], "claim_seeders": row[8], "claim_leechers": row[9],
             "best_have": row[10], "took_ms": row[11]} for row in rows]})

    return [
        Route("GET", r"/swarm/api/trials", listing, "any"),
        Route("POST", r"/swarm/api/trials", start, "any", CAP_JSON),
        Route("GET", r"/swarm/api/trials/(?P<trial>[0-9]{1,9})", one, "any"),
    ]
