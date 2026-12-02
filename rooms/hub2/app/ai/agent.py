# rooms/hub2/app/ai/agent.py — what Claude's `hub` command reaches: the
# three routes of the AI link's socket (core/linkserve.py; they exist
# nowhere else) and the registry of ops behind them (help and whoami
# here, the ops_*.py modules).
#   POST /agent/call                 JSON {"op", "args"}
#   POST /agent/upload?op=&args=     the file as the raw body (64 MB)
#   GET  /agent/file?op=&args=       the answer is the file itself
# The login is the session's bearer token (req.agent is its row). An op
# is called through the route of its mode: "call", "upload" (--file) or
# "file" (--out); another route gets one sentence saying how. Scope: a
# session of kind "hub" may call every op; one of kind "pdf" only the ops
# marked pdf, and an op naming a document acts on the session's PDF only
# (a missing "id" is filled in, another id is refused). Arguments are
# checked by name and type; an unknown one is refused, never ignored.
# Answers: {"ok": true, "result": ...}, a file for the "file" mode, or
# {"ok": false, "error", "sentence"} with one plain sentence. No op
# deletes a file, a folder, a version or a calendar (there is no backup).
# Nothing here logs an argument, a title or a token.

import json

from core import web

from ai import ops_cal, ops_files, ops_pdf
from ai.opkit import Args, Op, Refused

UPLOAD_DRAIN = 64 * 1000 * 1000


def _whoami(ctx):
    app = ctx.app
    now = app.wall_clock().astimezone(app.tz)
    out = {"kind": ctx.agent["kind"], "session": ctx.agent["name"],
           "today": now.date().isoformat(), "weekday": now.strftime("%A"),
           "zone": app.tz_name, "now": now.strftime("%Y-%m-%dT%H:%M")}
    if ctx.agent["document"] is not None:
        doc = ops_pdf.document(ctx, ctx.agent["document"])
        out["document"] = {"id": doc["id"], "title": doc["title"]}
    return out


def _usage(op):
    flag = {"call": "", "upload": " --file PATH", "file": " --out PATH"}
    return " ".join(part for part in ("hub", op.name, op.usage)
                    if part) + flag[op.mode]


def _help(ctx):
    name = ctx.args.text("op", 60, required=False)
    allowed = [op for op in OPS.values() if visible(op, ctx.agent)]
    if name:
        op = OPS.get(name)
        if op is None or op not in allowed:
            raise Refused("unknown_op", "There is no op “%s” for this "
                          "session; `hub help` lists them." % name[:60])
        lines = [_usage(op), "", op.summary]
        if op.details:
            lines += [""] + list(op.details)
        if op.example:
            lines += ["", "Example:", "  " + op.example]
        return {"text": "\n".join(lines) + "\n"}
    lines = ["The hub's ops for this session (%s). Arguments are one JSON "
             "object; `hub help OP` explains one." % ctx.agent["kind"], ""]
    lines += ["  %s\n      %s" % (_usage(op), op.summary) for op in allowed]
    return {"text": "\n".join(lines) + "\n"}


CORE_OPS = [
    Op("help", _help, '\'{"op": "boxes.add"}\'',
       "This list, or the help of one op.", pdf=True, keys=("op",)),
    Op("whoami", _whoami, "", "Your session, today's date, the weekday, "
       "the hub's zone and the local time now.", pdf=True),
]

OPS = {op.name: op for op in CORE_OPS + ops_cal.OPS + ops_files.OPS
       + ops_pdf.OPS}


def visible(op, agent):
    return agent["kind"] == "hub" or op.pdf


class Ctx:
    """What an op sees: the app, the session row, its arguments and, for
    an upload, the body's chunks."""

    def __init__(self, app, agent, op, args, chunks=None):
        self.app = app
        self.agent = agent
        self.op = op
        self.args = Args(op, args)
        self.chunks = chunks

    def doc_id(self):
        """The document an op acts on: the session's own PDF for a pdf
        session (another id refused), else the "id" argument."""
        own = self.agent["document"]
        if self.agent["kind"] == "pdf":
            given = self.args.whole("id", 1, 10 ** 12, required=False)
            if given is not None and given != own:
                raise Refused("out_of_scope", "This session may work only "
                              "on its own PDF (id %d)." % own, 403)
            return own
        return self.args.whole("id", 1, 10 ** 12)


def _refusal(refused):
    return web.as_json({"ok": False, "error": refused.error,
                        "sentence": refused.sentence}, refused.status)


def _drain(chunks):
    if chunks is None:
        return
    seen = 0
    for chunk in chunks:
        seen += len(chunk)
        if seen > UPLOAD_DRAIN:
            break


def _mode_sentence(op, mode):
    if op.mode == "upload":
        return "%s needs a file: add --file PATH." % op.name
    if op.mode == "file":
        return "%s answers with a file: add --out PATH." % op.name
    return "%s takes no file; call it without --file or --out." % op.name


def run(req, name, args, mode, chunks=None):
    """One op for the session req.agent; the route's answer."""
    try:
        op = OPS.get(name) if isinstance(name, str) else None
        if op is None:
            raise Refused("unknown_op", "There is no such op; `hub help` "
                          "lists them.", 404)
        if not visible(op, req.agent):
            raise Refused("out_of_scope", "This session may work only on "
                          "its PDF; %s is not open to it." % op.name, 403)
        if op.mode != mode:
            raise Refused("wrong_mode", _mode_sentence(op, mode))
        if not isinstance(args, dict):
            raise Refused("bad_args", "Give the arguments as one JSON "
                          "object.")
        ctx = Ctx(req.app, req.agent, op, args, chunks)
        ctx.args.only(op.keys)
        result = op.run(ctx)
    except Refused as refused:
        _drain(chunks)
        return _refusal(refused)
    if isinstance(result, web.Response):
        return result
    return web.as_json({"ok": True, "result": result})


def _query_args(req):
    text = req.arg("args", "{}") or "{}"
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def call(req):
    body = req.json()
    if not isinstance(body, dict) or not isinstance(body.get("op"), str):
        return _refusal(Refused("bad_request", "Send {\"op\": ..., "
                                "\"args\": {...}}."))
    return run(req, body["op"], body.get("args", {}), "call")


def upload(req):
    return run(req, req.arg("op"), _query_args(req), "upload", req.chunks)


def file(req):
    return run(req, req.arg("op"), _query_args(req), "file")

