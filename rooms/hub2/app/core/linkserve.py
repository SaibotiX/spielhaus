# rooms/hub2/app/core/linkserve.py — the hub's end of the AI link: a second
# listener on the unix socket <HUB_LINK>/hub.sock, where Claude's `hub`
# command (in the AI room) reaches the hub.
#
# HUB_LINK names the link directory (compose sets /link, the host's
# data/link, mode 700, shared with the AI room only). Unset, missing, or a
# symbolic link: the hub runs without the link and says so in one line. A
# stale socket file left by an earlier run is unlinked before the bind;
# anything else at that name (a symbolic link, a plain file) is refused
# and the link stays off. The socket is 0600. The listener runs the same
# request pipeline as the TCP server with `link = True` on its handler:
# there only the rows of auth kind "link" exist (everything else is 404),
# and those rows exist nowhere else (main._match). A link row needs the
# bearer token of an AI session the hub started; the check itself belongs
# to the AI feature, which sets app.link_verify(header) -> row or None.
# Every refusal on the link is JSON {"ok": false, "error", "sentence"}.
# Nothing here logs a token, a path or a name; errors are logged by class.

import os
import socketserver
import stat
import sys
import threading

from core import scheduler, web

SOCKET_NAME = "hub.sock"
NO_SESSION = "This session is over. Open the AI terminal in the hub again."


class LinkServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 16

    def handle_error(self, request, client_address):
        scheduler.log_error_class("link", sys.exc_info()[1])


def link_dir(app):
    """The link directory when HUB_LINK names a real directory (lstat: a
    symbolic link is refused), else None."""
    path = getattr(app, "link_dir", "") or ""
    if not path:
        return None
    try:
        info = os.lstat(path)
    except OSError:
        return None
    return path if stat.S_ISDIR(info.st_mode) else None


def clear_stale(path):
    """True when `path` is free for the bind: nothing there, or an old
    socket (unlinked now). False for anything else."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return True
    if not stat.S_ISSOCK(info.st_mode):
        return False
    os.unlink(path)
    return True


def start(app, handler_class):
    """Bind <link dir>/hub.sock and serve it in a daemon thread named
    "link"; (server, thread), or None when the link is off."""
    directory = link_dir(app)
    if directory is None:
        print("hub2: link: off (no link directory)", flush=True)
        return None
    path = os.path.join(directory, SOCKET_NAME)
    if not clear_stale(path):
        print("hub2: link: off (hub.sock is not a socket)", flush=True)
        return None
    handler = type("LinkHandler", (handler_class,), {"app": app,
                                                     "link": True})
    server = LinkServer(path, handler)
    try:
        os.chmod(path, 0o600)
    except OSError:
        server.server_close()
        raise
    thread = threading.Thread(target=server.serve_forever, name="link",
                              daemon=True)
    thread.start()
    return server, thread


def check(app, req):
    """The login of kind "link": the AI session row behind the bearer
    token becomes req.agent; 401 no_session otherwise."""
    verify = getattr(app, "link_verify", None)
    agent = verify(req.headers.get("Authorization", "")) if verify else None
    if agent is None:
        raise web.HttpError(401, "no_session", sentence=NO_SESSION)
    req.agent = agent


def refusal(error):
    """The answer of a refusal on the link."""
    sentence = error.sentence or web.error_sentence(error.status, error.cls)
    return web.as_json({"ok": False, "error": error.cls,
                        "sentence": sentence}, error.status)
