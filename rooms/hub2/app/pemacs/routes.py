# rooms/hub2/app/pemacs/routes.py — the routes of Pemacs (the viewer's
# store, www/pemacs/pemacs-store.js). Every row: auth "cookie", fmt
# "json"; a write needs the same-origin header and a JSON body (main.py
# checks both), except the two layout posts, which take a form field.
#   GET  /hub/documents/<id>/pemacs.json  {ok, rev, state}; 404 for an
#        unknown file; a file nothing was saved for is rev 0, empty
#   POST /hub/documents/<id>/pemacs  {rev, state}, at most CAP bytes ->
#        {ok, rev} | 409 {ok: false, code: "conflict", rev, state} |
#        400 {ok: false, sentence}
#   GET  /hub/documents/<id>/pemacs/rev  {ok, rev, version}: the state's
#        revision and the document's current version number, cheap enough
#        for the viewer to ask every few seconds (pemacs-boxsync.js); 404
#        for an unknown file
#   GET  /hub/pemacs/settings.json  {ok, settings}
#   POST /hub/pemacs/settings  the settings object -> {ok, settings}
#   GET  /hub/documents/<id>/layout.json, POST .../layout   (layout.py)
#   GET  /hub/shortcuts.json, POST /hub/settings/viewer, the Shortcuts
#        page and its two posts                            (shortcutpage.py)
# A refusal names nothing that was sent; no log line.

from core import db as dbmod
from core import routing, web
from pemacs import layout, shortcutpage, state, store, viewersettings

CAP = 2100000
UNREADABLE = "Not saved: the request could not be read."
DOC = r"/hub/documents/(?P<id>[0-9]{1,12})"


def _refused(sentence):
    return web.as_json({"ok": False, "sentence": sentence}, 400)


def _body(req):
    """The parsed JSON body, or None for one that is not JSON."""
    try:
        return web.parse_json(req.body or b"")
    except (web.HttpError, RecursionError):
        return None


def _document(req):
    found = store.documents().get(req.app.db, int(req.params["id"]))
    if found is None:
        raise web.HttpError(404)
    return found


def _document_id(req):
    return _document(req)["id"]


def state_json(req):
    """GET /hub/documents/<id>/pemacs.json."""
    rev, value = state.get_state(req.app.db, _document_id(req))
    return web.as_json({"ok": True, "rev": rev, "state": value})


def rev_json(req):
    """GET /hub/documents/<id>/pemacs/rev."""
    found = _document(req)
    return web.as_json({"ok": True,
                        "rev": state.get_rev(req.app.db, found["id"]),
                        "version": found["version"]})


def state_post(req):
    """POST /hub/documents/<id>/pemacs: {rev, state}."""
    document_id = _document_id(req)
    body = _body(req)
    if not isinstance(body, dict) or set(body) != {"rev", "state"}:
        return _refused(UNREADABLE)
    try:
        rev = state.save_state(req.app.db, document_id, body["rev"],
                               body["state"], dbmod.utc_now_text())
    except state.Conflict as stale:
        return web.as_json({"ok": False, "code": "conflict",
                            "rev": stale.rev, "state": stale.state}, 409)
    except ValueError as refusal:
        return _refused(str(refusal))
    except state.NotFound:
        raise web.HttpError(404) from None
    return web.as_json({"ok": True, "rev": rev})


def settings_json(req):
    """GET /hub/pemacs/settings.json."""
    return web.as_json({"ok": True,
                        "settings": viewersettings.settings_get(req.app.db)})


def settings_post(req):
    """POST /hub/pemacs/settings: the whole settings object."""
    body = _body(req)
    if body is None:
        return _refused(UNREADABLE)
    try:
        saved = viewersettings.settings_save(req.app.db, body)
    except ValueError as refusal:
        return _refused(str(refusal))
    return web.as_json({"ok": True, "settings": saved})


def table():
    """Every route of the feature."""
    Route, json_body = routing.Route, (web.JSON_TYPE,)
    return [
        Route("GET", DOC + r"/pemacs\.json", state_json, "cookie",
              fmt="json"),
        Route("GET", DOC + "/pemacs/rev", rev_json, "cookie", fmt="json"),
        Route("POST", DOC + "/pemacs", state_post, "cookie", fmt="json",
              cap=CAP, types=json_body),
        Route("GET", r"/hub/pemacs/settings\.json", settings_json, "cookie",
              fmt="json"),
        Route("POST", r"/hub/pemacs/settings", settings_post, "cookie",
              fmt="json", types=json_body),
        Route("GET", DOC + r"/layout\.json", layout.layout_json, "cookie",
              fmt="json"),
        Route("POST", DOC + "/layout", layout.layout_post, "cookie",
              fmt="json"),
    ] + shortcutpage.table()
