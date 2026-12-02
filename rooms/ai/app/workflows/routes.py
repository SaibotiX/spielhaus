# rooms/ai/app/workflows/routes.py — the Workflows tab's pages and API.
# The page's forms answer with 303 (a refusal names its sentence through
# ?said=<code>); uploads go through PUT /ai/api/workflows/upload with the
# file as the raw body (at most 64 MB, streamed to disk). Downloads are
# sent as attachments with a sandbox policy, never shown as a page.
# POST /ai/api/workflows {"name"} makes tasks/<name> from the framework's
# _template (the hub's Workflows section asks for it through the link).

import os
import urllib.parse

from core import pages
from core.web import (CAP_FORM, HttpError, Response, Route, json_response,
                      page_response, redirect)
from workflows import catalog, runs, views

CAP_UPLOAD = 64 * 1024 * 1024
SAID = {
    "created": "The job was created: upload its inputs.",
    "bad_job": "That job name is not allowed: use Group/Name with letters, digits, . _ - "
               "(the group must not be a job itself).",
    "unknown": "That workflow or job does not exist (any more).",
    "busy": "A run is going already: wait for it or stop it first.",
    "started": "The run started.",
    "stopped": "The run is being stopped.",
    "no_run": "No run is going.",
}


def said(req):
    return SAID.get(req.arg("said"), "")


def bad_path():
    return HttpError(404, "unknown", SAID["unknown"])


def resolve_job(app, workflow, job):
    try:
        return app.catalog.workflow_dir(workflow), app.catalog.job_dir(workflow, job)
    except catalog.BadPath:
        raise bad_path()


def start_run(app, workflow, job, command):
    """The run's status; HttpError for an unknown job or a busy runner."""
    if command not in runs.COMMANDS:
        raise HttpError(400, "bad_command", "The command must be all, status or build.")
    workflow_dir, job_dir = resolve_job(app, workflow, job)
    try:
        return app.runs.start(workflow, workflow_dir, job, job_dir, command)
    except runs.Busy:
        raise HttpError(409, "busy", SAID["busy"])


# -- pages -----------------------------------------------------------------------------

def list_page(app, req):
    return page_response(views.list_page(app.catalog.workflows(), app.runs.status(),
                                         said(req)))


def job_page(app, req):
    workflow, job = req.arg("wf"), req.arg("job")
    try:
        _, job_dir = resolve_job(app, workflow, job)
    except HttpError:
        return redirect(pages.url("/ai/workflows", said="unknown"))
    html = views.job_page(workflow, job, app.catalog.files(job_dir, "input"),
                          app.catalog.files(job_dir, "output"), app.runs.status(),
                          app.runs.tail(), said(req))
    return page_response(html)


def jobs_post(app, req):
    workflow, job = req.field("wf"), req.field("job")
    try:
        app.catalog.create_job(workflow, job)
    except catalog.BadPath:
        return redirect(pages.url("/ai/workflows", said="bad_job"))
    return redirect(pages.url("/ai/workflows/job", wf=workflow, job=job, said="created"))


def run_post(app, req):
    workflow, job = req.field("wf"), req.field("job")
    try:
        start_run(app, workflow, job, req.field("command"))
        code = "started"
    except HttpError as error:
        code = error.code if error.code in SAID else "unknown"
    return redirect(pages.url("/ai/workflows/job", wf=workflow, job=job, said=code))


def stop_post(app, req):
    code = "stopped" if app.runs.stop() else "no_run"
    run = app.runs.status()
    if run.get("workflow"):
        return redirect(pages.url("/ai/workflows/job", wf=run["workflow"],
                                  job=run["job"], said=code))
    return redirect(pages.url("/ai/workflows", said=code))


def download(app, req):
    _, job_dir = resolve_job(app, req.arg("wf"), req.arg("job"))
    try:
        path = app.catalog.file_path(job_dir, req.arg("path"))
        handle = open(path, "rb")
    except (catalog.BadPath, OSError):
        raise bad_path()
    size = os.fstat(handle.fileno()).st_size
    name = urllib.parse.quote(os.path.basename(path), safe="")
    return Response(200, b"", [
        ("Content-Type", "application/octet-stream"),
        ("Content-Disposition", "attachment; filename*=UTF-8''%s" % name),
        ("Content-Security-Policy", "sandbox; default-src 'none'"),
        ("X-Content-Type-Options", "nosniff"),
        ("Cache-Control", "no-store")], stream=handle, length=size)


# -- API -------------------------------------------------------------------------------

def api_list(app, req):
    return json_response({"workflows": app.catalog.workflows()})


def api_create_workflow(app, req):
    name = req.json("bad_name").get("name")
    try:
        name = app.catalog.create_workflow(name, os.path.join(app.framework_dir,
                                                              "_template"))
    except catalog.BadPath:
        raise HttpError(400, "bad_name", "That workflow name is not allowed: use "
                        "letters, digits, . _ - (a / for a collection).")
    except catalog.Exists:
        raise HttpError(409, "exists", "A workflow or folder of that name exists "
                        "already.")
    return json_response({"ok": True, "id": name}, 201)


def api_create_job(app, req):
    body = req.json("bad_job")
    try:
        app.catalog.create_job(body.get("workflow"), body.get("job"))
    except catalog.BadPath:
        raise HttpError(400, "bad_job", SAID["bad_job"])
    return json_response({"ok": True, "workflow": body.get("workflow"),
                          "job": body.get("job")}, 201)


def api_upload(app, req):
    _, job_dir = resolve_job(app, req.arg("workflow"), req.arg("job"))
    try:
        size = app.catalog.store(job_dir, req.arg("name"), req.body_stream)
    except catalog.BadPath:
        raise HttpError(400, "bad_name", "That file name is not allowed.")
    return json_response({"ok": True, "name": req.arg("name"), "bytes": size}, 201)


def api_files(app, req):
    _, job_dir = resolve_job(app, req.arg("workflow"), req.arg("job"))
    return json_response({"input": app.catalog.files(job_dir, "input"),
                          "output": app.catalog.files(job_dir, "output")})


def api_run(app, req):
    body = req.json("bad_run")
    status = start_run(app, body.get("workflow"), body.get("job"), body.get("command"))
    return json_response(status, 202)


def api_runs(app, req):
    status = app.runs.status()
    status["tail"] = app.runs.tail()
    return json_response(status)


def api_stop(app, req):
    if not app.runs.stop():
        raise HttpError(409, "no_run", SAID["no_run"])
    return json_response({"ok": True})


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    return [
        Route("GET", r"/ai/workflows", bind(list_page), "cookie", "page"),
        Route("GET", r"/ai/workflows/job", bind(job_page), "cookie", "page"),
        Route("POST", r"/ai/workflows/jobs", bind(jobs_post), "cookie", "page"),
        Route("POST", r"/ai/workflows/run", bind(run_post), "cookie", "page"),
        Route("POST", r"/ai/workflows/stop", bind(stop_post), "cookie", "page"),
        Route("GET", r"/ai/workflows/download", bind(download), "key-or-cookie",
              "page"),
        Route("GET", r"/ai/api/workflows", bind(api_list), "key-or-cookie", "json"),
        Route("POST", r"/ai/api/workflows", bind(api_create_workflow),
              "key-or-cookie", "json"),
        Route("POST", r"/ai/api/workflows/jobs", bind(api_create_job),
              "key-or-cookie", "json"),
        Route("PUT", r"/ai/api/workflows/upload", bind(api_upload),
              "key-or-cookie", "json", CAP_UPLOAD, stream=True),
        Route("GET", r"/ai/api/workflows/files", bind(api_files), "key-or-cookie",
              "json"),
        Route("POST", r"/ai/api/runs", bind(api_run), "key-or-cookie", "json",
              CAP_FORM),
        Route("GET", r"/ai/api/runs", bind(api_runs), "key-or-cookie", "json"),
        Route("POST", r"/ai/api/runs/stop", bind(api_stop), "key-or-cookie", "json"),
    ]
