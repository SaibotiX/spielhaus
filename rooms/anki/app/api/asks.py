# rooms/anki/app/api/asks.py — what the API's rows share: asking the engine
# and turning its refusals into HTTP answers, starting a long call as a job,
# and picking a request's fields.
#
# A row passes on only the fields it names (pick), so nothing the page sends
# reaches the engine unasked; the engine checks each field's kind and size
# itself (app/bridge/kit.py). A refusal keeps the engine's code and its
# sentence; the table below only chooses the HTTP status.

from core.web import HttpError, json_response
from engine.client import EngineError

STATUS = {
    "bad_request": 400, "bad_name": 400, "bad_tags": 400, "bad_days": 400, "empty": 400,
    "no_cloze": 400, "SearchError": 400, "InvalidInput": 400, "too_large": 413,
    "no_deck": 404, "no_type": 404, "NotFoundError": 404, "DeletedError": 404,
    "missing": 503, "engine_down": 503, "closed": 503, "slow": 504,
    "unknown_op": 500, "engine": 500,
}


def refusal(app, error):
    """An EngineError as the HttpError the page is told."""
    extra = {}
    if error.code == "busy":
        running = app.engine.running()
        if running is not None:
            extra = {"job": running.id, "what": running.what}
    return HttpError(STATUS.get(error.code, 409), error.code, error.sentence, extra=extra)


def ask(app, op, args=None, changes=False, quiet=False, **how):
    """One call of the engine. `changes` says that it changed the collection
    and `quiet` that nobody did anything (a screen asking how things stand):
    the automatic sync waits until the room was left alone for a while and
    runs only when something changed (engine/keeper.py)."""
    try:
        result = app.engine.call(op, args or {}, **how)
    except EngineError as error:
        raise refusal(app, error)
    if not quiet:
        app.keeper.used(changed=changes)
    return result


def begin(app, op, args, what, **more):
    """Start a long call as a job; the answer names the job to ask after."""
    try:
        job = app.engine.begin(op, args, what)
    except EngineError as error:
        raise refusal(app, error)
    app.keeper.used(changed=True)
    return json_response(dict(more, job=job.id, what=what), 202)


def pick(body, *names):
    """The named fields of a JSON body that are there."""
    return {name: body[name] for name in names if name in body}


def number(req, name):
    """A whole number from the address (the pattern allowed digits only)."""
    return int(req.params[name])
