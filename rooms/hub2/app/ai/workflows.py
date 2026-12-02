# rooms/hub2/app/ai/workflows.py — the Workflows section of /hub/ai: the
# AI room's workflow routes, passed through the link (cookie login; the
# writes need the same origin like every hub write).
#   GET  /hub/api/ai/workflows        {"workflows": [{id, description,
#        jobs}], "run": {state, workflow, job, command, ..., "tail"}}
#   POST /hub/api/ai/workflows        {"name"}            a new workflow
#   POST /hub/api/ai/workflows/jobs   {"workflow", "job"} a new job
#   POST /hub/api/ai/runs             {"workflow", "job", "command"}
#   POST /hub/api/ai/runs/stop        {}
# A write passes on only the named text fields of the body (the AI room
# trusts what arrives on its socket, so the hub never forwards a body it
# did not build); the room's status code and JSON come back as they are.
# Without the link: 503 no_link.

from core import web

from ai import link, sessions

FIELD_MAX = 300


def _no_link():
    return web.as_json({"error": "no_link",
                        "sentence": sessions.SENTENCES["no_link"]}, 503)


def _fields(req, names):
    body = req.json() if req.body else {}
    if not isinstance(body, dict):
        raise web.HttpError(400)
    out = {}
    for name in names:
        value = body.get(name)
        if not isinstance(value, str) or not 0 < len(value) <= FIELD_MAX:
            return None
        out[name] = value
    return out


def _pass(req, path, names):
    value = _fields(req, names)
    if value is None:
        return web.as_json({"error": "bad_request", "sentence":
                            "Give %s as text." % " and ".join(names)}, 400)
    try:
        status, answer = link.call(req.app, "POST", path, value)
    except link.NoLink:
        return _no_link()
    if not isinstance(answer, dict):
        return web.as_json({"error": "bad_answer", "sentence":
                            sessions.SENTENCES["bad_answer"]}, 502)
    return web.as_json(answer, status)


def listing(req):
    try:
        code, found = link.call(req.app, "GET", "/ai/api/workflows")
        run_code, run = link.call(req.app, "GET", "/ai/api/runs")
    except link.NoLink:
        return _no_link()
    if code != 200 or not isinstance(found, dict):
        return web.as_json({"error": "bad_answer", "sentence":
                            sessions.SENTENCES["bad_answer"]}, 502)
    workflows = found.get("workflows")
    return web.as_json({
        "workflows": workflows if isinstance(workflows, list) else [],
        "run": run if run_code == 200 and isinstance(run, dict) else {}})


def create(req):
    return _pass(req, "/ai/api/workflows", ("name",))


def new_job(req):
    return _pass(req, "/ai/api/workflows/jobs", ("workflow", "job"))


def run(req):
    return _pass(req, "/ai/api/runs", ("workflow", "job", "command"))


def stop(req):
    try:
        status, answer = link.call(req.app, "POST", "/ai/api/runs/stop", {})
    except link.NoLink:
        return _no_link()
    if not isinstance(answer, dict):
        answer = {"error": "bad_answer",
                  "sentence": sessions.SENTENCES["bad_answer"]}
        status = 502
    return web.as_json(answer, status)
