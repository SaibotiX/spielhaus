# rooms/anki/app/api/collection.py — the API's rows for the collection
# itself: decks, studying, notes and the browser. Each row names the one
# engine call it stands for and the fields it passes on; the engine does the
# work (app/bridge/ops_*.py).
#
# Deleting a deck or notes takes two calls: a look that says what would go
# and gives a ticket for exactly that, then the delete with the ticket
# (core/tickets.py).

import hashlib

from api.asks import ask, number, pick
from core.web import CAP_JSON, HttpError, Route, json_response

NOTE_CAP = 4 * 1024 * 1024       # a note's fields as JSON
ID = r"(?P<id>[0-9]{1,16})"


def _chosen(body):
    """The notes or cards a request names, as (the engine's argument, a
    text that stands for exactly this choice)."""
    kind = "notes" if "notes" in body else "cards"
    ids = body.get(kind)
    if not isinstance(ids, list) or not ids or any(type(one) is not int for one in ids):
        raise HttpError(400)
    digest = hashlib.sha256(("%s:%s" % (kind, ",".join(map(str, sorted(ids))))).encode("ascii"))
    return {kind: ids}, "notes:" + digest.hexdigest()


def routes(app):
    def reply(op, changes=False, *names):
        """A row that posts the named fields to one engine call."""
        return lambda req: json_response(ask(app, op, pick(req.json(), *names), changes=changes))

    # --- decks ------------------------------------------------------------
    def deck_put(req):
        body, deck = req.json(), number(req, "id")
        if "name" in body:
            ask(app, "decks.rename", {"deck": deck, "name": body["name"]}, changes=True)
        if "collapsed" in body:
            ask(app, "decks.collapse", {"deck": deck, "collapsed": body["collapsed"]}, changes=True)
        return json_response({})

    def deck_look(req):
        seen = ask(app, "decks.look", {"deck": number(req, "id")})
        seen["ticket"] = app.tickets.issue("deck:%d" % seen["deck"])
        return json_response(seen)

    def deck_delete(req):
        deck = number(req, "id")
        app.tickets.redeem(req.json().get("ticket"), "deck:%d" % deck)
        return json_response(ask(app, "decks.remove", {"deck": deck}, changes=True))

    # --- notes ------------------------------------------------------------
    def note_put(req):
        args = dict(pick(req.json(), "fields", "tags"), note=number(req, "id"))
        return json_response(ask(app, "notes.update", args, changes=True))

    def notes_look(req):
        chosen, what = _chosen(req.json())
        seen = ask(app, "cards.count", chosen)
        seen["ticket"] = app.tickets.issue(what)
        return json_response(seen)

    def notes_remove(req):
        body = req.json()
        chosen, what = _chosen(body)
        app.tickets.redeem(body.get("ticket"), what)
        if "notes" in chosen:
            return json_response(ask(app, "notes.remove", chosen, changes=True))
        return json_response(ask(app, "cards.act", dict(chosen, action="delete"), changes=True))

    # --- the browser ------------------------------------------------------
    def browse(req):
        args = {"query": req.arg("q"), "notes": {"1": True, "0": False}.get(req.arg("notes"))}
        for name, default in (("offset", "0"), ("limit", "50")):
            value = req.arg(name, default)
            if not (value.isascii() and value.isdigit()) or len(value) > 9:
                raise HttpError(400)
            args[name] = int(value)
        return json_response(ask(app, "browse.search", args))

    def cards_act(req):
        body = req.json()
        if body.get("action") == "delete":
            raise HttpError(400, "second_look", "Deleting takes the look first.")
        return json_response(ask(app, "cards.act", pick(body, "cards", "notes", "action", "value"),
                                 changes=True))

    return [
        Route("GET", r"/anki/api/decks", lambda req: json_response(ask(app, "decks.tree")), "any"),
        Route("POST", r"/anki/api/decks", reply("decks.create", True, "name"), "any"),
        Route("PUT", r"/anki/api/decks/" + ID, deck_put, "any"),
        Route("POST", r"/anki/api/decks/" + ID + "/look", deck_look, "any"),
        Route("DELETE", r"/anki/api/decks/" + ID, deck_delete, "any"),

        Route("POST", r"/anki/api/study/open", reply("study.open", True, "deck"), "any"),
        Route("GET", r"/anki/api/study/card", lambda req: json_response(ask(app, "study.card")),
              "any"),
        Route("POST", r"/anki/api/study/answer", reply("study.answer", False, "card", "typed"),
              "any"),
        Route("POST", r"/anki/api/study/rate", reply("study.rate", True, "card", "ease", "taken"),
              "any"),
        Route("POST", r"/anki/api/study/act", reply("study.act", True, "card", "action", "value"),
              "any"),
        Route("POST", r"/anki/api/study/unbury", reply("study.unbury", True, "mode"), "any"),
        Route("POST", r"/anki/api/undo", reply("undo", True), "any"),

        Route("GET", r"/anki/api/notes/types", lambda req: json_response(ask(app, "notes.types")),
              "any"),
        Route("GET", r"/anki/api/notes/" + ID,
              lambda req: json_response(ask(app, "notes.get", {"note": number(req, "id")})), "any"),
        Route("POST", r"/anki/api/notes",
              reply("notes.add", True, "type", "deck", "fields", "tags", "again"), "any",
              cap=NOTE_CAP),
        Route("PUT", r"/anki/api/notes/" + ID, note_put, "any", cap=NOTE_CAP),
        Route("POST", r"/anki/api/notes/preview",
              reply("notes.preview", False, "note", "type", "fields", "tags", "ord"), "any",
              cap=NOTE_CAP),
        Route("POST", r"/anki/api/notes/look", notes_look, "any", cap=CAP_JSON),
        Route("POST", r"/anki/api/notes/remove", notes_remove, "any", cap=CAP_JSON),

        Route("GET", r"/anki/api/browse", browse, "any"),
        Route("GET", r"/anki/api/cards/" + ID,
              lambda req: json_response(ask(app, "cards.render", {"card": number(req, "id")})),
              "any"),
        Route("POST", r"/anki/api/cards/act", cards_act, "any", cap=CAP_JSON),
    ]
