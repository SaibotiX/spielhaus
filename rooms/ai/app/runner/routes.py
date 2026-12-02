# rooms/ai/app/runner/routes.py — the job API: POST /ai/api/jobs (202 with
# the job's id, state and queue position), GET /ai/api/jobs/<id> (its
# state, and when done its text and, for a job with a schema, its `data`),
# DELETE /ai/api/jobs/<id> (cancel or end it).
#
# Scripts use the bearer key. The hub does not use this API: it reaches the
# room through the link (/link/ai.sock) for its terminal and workflows. The
# World room asks through the jobs door (/jobs/jobs.sock; main.py), where
# these three rows are the whole table and need no key. The body's fields:
# prompt (required), system, kind, images [{media_type, data}], documents
# [{media_type: application/pdf, data}], schema (a JSON schema object),
# model, effort; any other field is refused. A full queue is 429 whose
# `error` is the sentence; every other refusal is {"error": code,
# "sentence": ...}.

import base64
import binascii
import json
import re

from core import db as dbmod
from core.web import CAP_JSON, HttpError, Route, json_response
from runner import jobs

KIND_RE = re.compile(r"[a-z_]{1,32}")
MEDIA = {"image/png": "PNG", "image/jpeg": "JPEG", "image/gif": "GIF",
         "image/webp": "WebP"}
FIELDS = ("kind", "prompt", "system", "images", "documents", "schema",
          "model", "effort")
PROMPT_MAX = dbmod.PROMPT_MAX
SYSTEM_MAX = 32000
IMAGES_MAX = 20
DOCUMENTS_MAX = 5
SCHEMA_MAX = 32000
JOB_ID = r"(?P<job_id>[0-9a-f]{16})"

BUSY = "The AI room is busy; try again in a minute."
UNKNOWN_JOB = ("The job is not known: it finished over an hour ago or the AI "
               "room restarted.")
CHAT = ("You answer questions in a private reading tool. Answer in the "
        "language of the question, concisely and plainly, in plain text "
        "only: no Markdown asterisks or headings, no greeting, no follow-up "
        "question. If you are not sure, say so in one short sentence instead "
        "of guessing.")


def bad(sentence):
    return HttpError(400, "bad_job", sentence)


def magic_ok(media, raw):
    if media == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if media == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if media == "image/gif":
        return raw.startswith(b"GIF8")
    if media == "application/pdf":
        return raw.startswith(b"%PDF-")
    return raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"


def _attachment(field, index, item, allowed):
    """(media_type, base64 text) after the header checks."""
    name = "%s[%d]" % (field, index)
    if not isinstance(item, dict) or set(item) - {"media_type", "data"}:
        raise bad("The field %s must be an object with media_type and data." % name)
    media = item.get("media_type")
    if media not in allowed:
        raise bad("The field %s.media_type must be %s." % (name, " or ".join(allowed)))
    data = item.get("data")
    if not isinstance(data, str) or not data:
        raise bad("The field %s.data must be base64 text." % name)
    try:
        head = base64.b64decode(data[:64], validate=True)
        base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise bad("The field %s.data must be base64 text." % name)
    if not magic_ok(media, head):
        raise bad("The field %s.data does not start like a %s file."
                  % (name, MEDIA.get(media, "PDF")))
    return (media, data)


def _list(body, field, most, allowed):
    raw = body.get(field)
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > most:
        raise bad("The field %s must be a list of at most %d files." % (field, most))
    return [_attachment(field, i, item, allowed) for i, item in enumerate(raw)]


def parse_job(body, settings):
    """The checks in order; a jobs.JobSpec. `settings` gives the defaults
    default_model and default_effort."""
    if not isinstance(body, dict):
        raise bad("The job must be a JSON object.")
    for name in body:
        if name not in FIELDS:
            raise bad("The field %s is not known." % str(name)[:40])
    kind = body.get("kind", "none")
    if not isinstance(kind, str) or not KIND_RE.fullmatch(kind):
        raise bad("The field kind must be 1 to 32 letters a to z or _.")
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= PROMPT_MAX:
        raise bad("The field prompt must be text of 1 to %s characters."
                  % "{:,}".format(PROMPT_MAX))
    system = body.get("system")
    system = "" if system is None else system
    if not isinstance(system, str) or len(system) > SYSTEM_MAX:
        raise bad("The field system must be text of at most 32,000 characters.")
    images = _list(body, "images", IMAGES_MAX, tuple(MEDIA))
    documents = _list(body, "documents", DOCUMENTS_MAX, ("application/pdf",))
    schema = body.get("schema")
    if schema is not None:
        if not isinstance(schema, dict) or not schema:
            raise bad("The field schema must be a JSON schema object.")
        if len(json.dumps(schema)) > SCHEMA_MAX:
            raise bad("The field schema is longer than 32,000 characters.")
    model = body.get("model")
    if model is not None and (not isinstance(model, str) or not model
                              or not dbmod.MODEL_RE.fullmatch(model)):
        raise bad("The field model must be sonnet, opus, haiku or a Claude "
                  "model id (claude-...).")
    effort = body.get("effort")
    if effort is not None and effort not in dbmod.EFFORTS:
        raise bad("The field effort must be low, medium, high, xhigh or max.")
    if not system.strip() and kind == "none":
        system = CHAT
    return jobs.JobSpec(kind=kind, system=system, prompt=prompt, images=images,
                        documents=documents,
                        model=model or settings.get("default_model") or "",
                        effort=effort or settings.get("default_effort") or "",
                        schema=schema)


def room_settings(app):
    return {name: app.db.setting(name) for name in dbmod.SETTINGS}


def busy_response():
    return json_response({"error": BUSY, "code": "busy", "sentence": BUSY}, 429)


def post_spec(app, spec):
    """Queue a parsed job; the Job, or None when the queue is full."""
    try:
        return app.queue.post(spec, job_id=jobs.new_id())
    except jobs.QueueFull:
        return None


def post_job(app, req):
    spec = parse_job(req.json("bad_job"), room_settings(app))
    job = post_spec(app, spec)
    if job is None:
        return busy_response()
    return json_response({"id": job.id, "state": "queued",
                          "position": job.position or 0}, 202)


def get_job(app, req):
    job = app.queue.get(req.params["job_id"])
    if job is None:
        raise HttpError(404, "unknown_job", UNKNOWN_JOB)
    return json_response(job.to_dict())


def delete_job(app, req):
    answer = app.queue.cancel(req.params["job_id"])
    if answer == "missing":
        raise HttpError(404, "unknown_job", UNKNOWN_JOB)
    return json_response({"ok": True, "state": answer})


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    return [
        Route("POST", r"/ai/api/jobs", bind(post_job), "key-or-cookie", "json",
              CAP_JSON),
        Route("GET", r"/ai/api/jobs/" + JOB_ID, bind(get_job), "key-or-cookie",
              "json"),
        Route("DELETE", r"/ai/api/jobs/" + JOB_ID, bind(delete_job),
              "key-or-cookie", "json"),
    ]
