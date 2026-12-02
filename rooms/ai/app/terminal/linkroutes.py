# rooms/ai/app/terminal/linkroutes.py — the hub's terminal sessions, started
# through the link (the unix socket /link/ai.sock; core/web.py serves it).
#
# POST /ai/api/link/sessions is found on the socket only (404 on TCP). Its
# JSON body is {"name", "kind", "token", "guide"} (other keys are not
# read): name "hub" or
# "pdf-<digits>", kind "hub" or "pdf" to match, token 43 URL-safe characters
# (the hub's key for this session), guide the Markdown the hub wrote for it
# (at most 60000 characters). A new session runs Claude Code directly (the
# verified binary, claude_flags(kind): every session may run `hub`,
# `hub-pdf` and `scratchpad` unasked, the hub's general session `butler`
# too, and the butler command itself refuses in a PDF session) in
# work/hub/<name>/, where the guide is written as CLAUDE.md first (replaced
# at every start, mode 600, never through a link); its environment is the
# usual child environment plus HUB_TOKEN, HUB_SOCKET (the hub's socket
# beside the room's own) and HUB_SESSION, so the `hub` command (link/hubcli.py)
# reaches the hub. 201 with the session's info; a live session of that name
# is 200 created:false and nothing changes (the token is ignored); 409
# too_many, 409 name_taken (a session of another kind holds the name), 503
# no_claude. Not being logged in to claude.ai is no refusal: Claude Code
# asks for the login in the terminal. The token is never logged, echoed or
# put on an argv. The browser attaches through the hub, which relays GET
# /ai/term/ws on the socket (terminal/routes.py).

import os
import re
import secrets

from core.web import HttpError, Route, json_response
from terminal import sessions as sessmod
from workflows import catalog

HUB_TOOLS = ("--allowedTools", "Bash(hub:*)", "Bash(hub-pdf:*)",
             "Bash(scratchpad:*)")
LINK_NAME_RE = re.compile(r"hub|pdf-[0-9]{1,12}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
GUIDE_MAX = 60000
HUB_FOLDER = "hub"
GUIDE_NAME = "CLAUDE.md"
DEFAULT_LINK = "/link"


def kind_of(name):
    return "hub" if name == "hub" else "pdf"


def claude_flags(kind):
    """Claude Code's flags for a session of this kind: the butler for the
    hub's general session only."""
    return HUB_TOOLS + ("Bash(butler:*)",) if kind == "hub" else HUB_TOOLS


def checked(body):
    """(name, kind, token, guide) from the request's JSON; 400 otherwise.
    No sentence repeats a value of the body."""
    name, kind = body.get("name"), body.get("kind")
    token, guide = body.get("token"), body.get("guide")
    if not isinstance(name, str) or not LINK_NAME_RE.fullmatch(name):
        raise HttpError(400, "bad_name", "A link session is named hub or "
                        "pdf-<digits>.")
    if kind != kind_of(name):
        raise HttpError(400, "bad_kind", "The kind is hub for the session hub "
                        "and pdf for a session pdf-<digits>.")
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
        raise HttpError(400, "bad_token", "The token is 43 URL-safe characters.")
    if not isinstance(guide, str) or len(guide) > GUIDE_MAX:
        raise HttpError(400, "bad_guide", "The guide is text of at most "
                        "60000 characters.")
    return name, kind, token, guide


def write_guide(folder, text):
    """folder/CLAUDE.md replaced in one step: a fresh file beside it (mode
    600, never through a link) renamed over it."""
    target = os.path.join(folder, GUIDE_NAME)
    tmp = os.path.join(folder, ".%s.%s.new" % (GUIDE_NAME, secrets.token_hex(6)))
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(tmp, target)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def hub_socket(app):
    return os.path.join(getattr(app, "link_dir", None) or DEFAULT_LINK, "hub.sock")


def start(app, req):
    name, kind, token, guide = checked(req.json("bad_request"))
    live = app.terminals.get(name)
    if live is not None:
        if live.kind != kind:
            raise HttpError(409, "name_taken", "A terminal session of another "
                            "kind has that name; end it first.")
        return json_response({"ok": True, "created": False, "session": live.info()})
    if not app.claude.verified():
        raise HttpError(503, "no_claude", "Claude Code is not installed in the "
                        "AI room yet.")
    try:
        folder = catalog.make_dirs(app.layout.work, [HUB_FOLDER, name])
    except catalog.BadPath:
        raise HttpError(409, "bad_folder", "The session's folder in the AI "
                        "room is not a plain folder.")
    env = {"HUB_TOKEN": token, "HUB_SOCKET": hub_socket(app), "HUB_SESSION": name}
    try:
        session, created = app.terminals.start(
            name, argv=[app.layout.claude] + list(claude_flags(kind)), extra_env=env,
            cwd=folder, kind=kind, prepare=lambda: write_guide(folder, guide))
    except sessmod.TooMany:
        raise HttpError(409, "too_many", "Four terminal sessions run already; "
                        "end one first.")
    if not created and session.kind != kind:
        raise HttpError(409, "name_taken", "A terminal session of another kind "
                        "has that name; end it first.")
    return json_response({"ok": True, "created": created, "session": session.info()},
                         201 if created else 200)


def routes(app):
    return [
        Route("POST", r"/ai/api/link/sessions", lambda req: start(app, req),
              "key", "json", socket_only=True),
    ]
