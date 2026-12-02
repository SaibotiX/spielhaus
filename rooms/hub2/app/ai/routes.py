# rooms/hub2/app/ai/routes.py — the AI feature's routing table and its
# small browser answers (cookie login, JSON; writes need the same origin):
#   GET  /hub/ai                      page.page: the terminal (menu "AI")
#   GET  /hub/ai/workflows            page.flows: the Workflows page
#   GET  /hub/ai/scratchpad           page.pad: the Scratchpad page
#   GET  /hub/ai/frame?doc=<id>       page.frame: the bare terminal of a
#        PDF's session, framed by the PDF viewer
#   GET  /hub/ai/term/ws?name=        the terminal's WebSocket (wsproxy)
#   GET  /hub/api/ai/status           sessions.status
#   POST /hub/api/ai/sessions         {"kind": "hub"} | {"kind": "pdf",
#        "doc": <id>} -> {"ok", "name", "created"}
#   POST /hub/api/ai/sessions/end     {"name"} -> {"ok"}
#   ... /hub/api/ai/workflows, /workflows/jobs, /runs, /runs/stop
#        (workflows.py)
#   POST /hub/ai/scratchpad/<id>/done scratchpad.done: a note off the
#        AI room's list
# and the three agent routes of the link's socket (agent.py), which
# exist only there (login kind "link"). JSON refusals are {"error",
# "sentence"}.

from core import routing, web

from ai import agent, page, scratchpad, sessions, workflows, wsproxy


def _refusal(refusal):
    return web.as_json({"error": refusal.error,
                        "sentence": refusal.sentence}, refusal.status)


def status_json(req):
    return web.as_json(sessions.status(req.app))


def start_post(req):
    body = req.json()
    if not isinstance(body, dict):
        raise web.HttpError(400)
    try:
        found = sessions.start(req.app, body.get("kind"), body.get("doc"))
    except sessions.Refusal as refusal:
        return _refusal(refusal)
    return web.as_json(dict(found, ok=True))


def end_post(req):
    body = req.json()
    if not isinstance(body, dict):
        raise web.HttpError(400)
    try:
        sessions.end(req.app, body.get("name"))
    except sessions.Refusal as refusal:
        return _refusal(refusal)
    return web.as_json({"ok": True})


def table():
    Route = routing.Route
    json_in = dict(fmt="json", types=(web.JSON_TYPE,))
    api = r"/hub/api/ai"
    return [
        Route("GET", r"/hub/ai", page.page, "cookie"),
        Route("GET", r"/hub/ai/workflows", page.flows, "cookie"),
        Route("GET", r"/hub/ai/scratchpad", page.pad, "cookie"),
        Route("GET", r"/hub/ai/frame", page.frame, "cookie"),
        Route("GET", r"/hub/ai/term/ws", wsproxy.websocket, "none",
              fmt="json"),
        Route("GET", api + "/status", status_json, "cookie", fmt="json"),
        Route("POST", api + "/sessions", start_post, "cookie", **json_in),
        Route("POST", api + "/sessions/end", end_post, "cookie", **json_in),
        Route("GET", api + "/workflows", workflows.listing, "cookie",
              fmt="json"),
        Route("POST", api + "/workflows", workflows.create, "cookie",
              **json_in),
        Route("POST", api + "/workflows/jobs", workflows.new_job, "cookie",
              **json_in),
        Route("POST", api + "/runs", workflows.run, "cookie", **json_in),
        Route("POST", api + "/runs/stop", workflows.stop, "cookie",
              **json_in),
        Route("POST", r"/hub/ai/scratchpad/(?P<id>[0-9]{1,12})/done",
              scratchpad.done, "cookie"),
        Route("POST", r"/agent/call", agent.call, "link", cap=4 * web.MB,
              **json_in),
        Route("POST", r"/agent/upload", agent.upload, "link", fmt="json",
              cap=web.CAP_DOCUMENT, types=web.UPLOAD_TYPES, stream=True,
              refusal="Send the file as the raw body."),
        Route("GET", r"/agent/file", agent.file, "link", fmt="json"),
    ]
