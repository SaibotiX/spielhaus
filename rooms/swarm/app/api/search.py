# rooms/swarm/app/api/search.py — trying the index by hand: search it, and
# have the answers checked while you wait.
#
#   GET  /swarm/api/search?q=&order=&limit=   the search (index/search.py);
#                                             the answers carry the names
#                                             of torrents, so they are for
#                                             a logged-in page alone
#   POST /swarm/api/checks {"hashes": [...]}  check these torrents now;
#                                             answers a ticket's number
#   GET  /swarm/api/checks/<ticket>           how far the ticket is, what
#                                             each check found, and what the
#                                             prober last said of itself (so
#                                             the page can say why nothing
#                                             comes back)
# At most MAX_HASHES torrents a call. A hash is 40 hex characters; anything
# else is refused before it reaches the queue.

import re

from core.web import CAP_JSON, HttpError, Route, json_response
from db import pg
from index import search as searchmod

MAX_HASHES = 100
HASH = re.compile(r"[0-9a-f]{40}")
NO_INDEX = (503, "no_index", "The index is not there right now (starting, or between two generations).")


def routes(app):
    def search(req):
        text = (req.query.get("q") or [""])[0]
        order = (req.query.get("order") or ["quality"])[0]
        limit = (req.query.get("limit") or ["25"])[0]
        if len(text) > searchmod.MAX_QUERY or order not in searchmod.ORDERS or not (
                limit.isascii() and limit.isdigit() and 1 <= int(limit) <= 100):
            raise HttpError(400)
        if not app.keeper.schema_ok:
            raise HttpError(*NO_INDEX)
        try:
            with app.pool.conn() as conn:
                how, results = searchmod.search(conn, text, order, int(limit))
        except pg.PgGone:
            raise HttpError(*NO_INDEX)
        except pg.PgError:
            raise HttpError(503, "search_failed", "The search took too long or failed; try fewer or rarer words.")
        return json_response({"how": how, "order": order, "results": results, "now": int(app.now())})

    def ask(req):
        hashes = req.json().get("hashes")
        if (not isinstance(hashes, list) or not 1 <= len(hashes) <= MAX_HASHES
                or not all(isinstance(item, str) and HASH.fullmatch(item) for item in hashes)):
            raise HttpError(400, "bad_hashes", "Name 1 to %d torrents by their hashes." % MAX_HASHES)
        if app.scheduler.paused:
            raise HttpError(409, "paused", "No check runs right now: the room is held or between two generations.")
        ticket = app.scheduler.ask(sorted(set(hashes)))
        return json_response({"ticket": ticket.number, "asked": len(ticket.waiting)})

    def ticket(req):
        found = app.scheduler.ticket(int(req.params["ticket"]))
        if found is None:
            raise HttpError(404)
        heard = int(app.now() - app.door.stats_at) if app.door.stats_at else None
        return json_response({"waiting": len(found.waiting), "finished": found.finished(),
                              "results": found.results, "now": int(app.now()),
                              "prober": {"heard": heard, "nodes": app.door.stats.get("nodes"),
                                         "paused": app.scheduler.paused}})

    return [
        Route("GET", r"/swarm/api/search", search, "any"),
        Route("POST", r"/swarm/api/checks", ask, "any", CAP_JSON),
        Route("GET", r"/swarm/api/checks/(?P<ticket>[0-9]{1,9})", ticket, "any"),
    ]
