# rooms/butler/app/core/door.py — the butler's only door: a socket file
# (<door dir>/butler.sock, mode 0600 in a directory of mode 700) that the
# AI room mounts read-only. There is no network port. Whoever can open the
# socket is the AI room, so there is no login here: the door's protection
# is that it offers errands and nothing else.
#
#   GET  /ping   {"ok": true, "code": <the code hash>, "errands": n}
#   POST /call   JSON {"op", "args"} -> {"ok": true, "result": ...} or
#                {"ok": false, "error", "sentence"} with one plain sentence.
#                The AI room's command adds "session": {"terminal", "talk"},
#                two marks that say which terminal and which conversation
#                asks; only the user's key is tied to them (core/sure.py),
#                and they are never logged.
# One request per connection, a body of at most 1 MB, at most twelve
# errands at a time (a thirteenth is told to try again). An errand may
# take minutes (a wait, a live search). There is no request log: the log
# holds error classes only, never an argument, a title or a key.

import json
import os
import select
import socketserver
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler

from core import registry, sure
from core.opkit import Refused

SOCKET_NAME = "butler.sock"
BODY_MAX = 1024 * 1024
AT_A_TIME = 12
BUSY = "The butler is busy with twelve errands; try again in a moment."
INTERNAL = "The butler tripped over that errand; the error's kind was logged."


def log_error_class(error):
    print("butler: error %s" % type(error).__name__, flush=True)


def left(sock):
    """True when the caller has closed its connection: nobody reads the
    answer any more (its terminal cut the command off). A wait asks, so
    that a check nobody saw is not counted (core/tally.py: wait). The socket's
    own hang-up mark is asked for, not whether there is something to read: a
    caller that only says it has finished sending still reads the answer, and
    a byte it sent and nobody read must not hide that it is gone."""
    gone = select.POLLHUP | select.POLLERR | select.POLLNVAL
    try:
        poller = select.poll()
        poller.register(sock, 0)            # a hang-up is told whatever is asked for
        return any(event & gone for _fd, event in poller.poll(0))
    except (OSError, ValueError):
        return True


class DoorRefused(Exception):
    """The door's directory or socket path is not what it must be."""


class Handler(BaseHTTPRequestHandler):
    """One request at the door. A door with a table of its own
    (core/radiodoor.py) is this handler with another ping(), errand() and
    `busy`."""
    protocol_version = "HTTP/1.0"
    timeout = 30
    app = None
    slots = None
    busy = BUSY

    def ping(self):
        """What GET /ping answers."""
        return {"ok": True, "code": self.app.code, "errands": len(self.app.ops)}

    def errand(self, call):
        """Run the errand a call names; its result, or Refused."""
        return registry.run(self.app, call["op"], call.get("args", {}),
                            sure.session(call.get("session")),
                            lambda: left(self.connection))

    def version_string(self):
        return "butler"

    def log_message(self, format, *args):
        return

    def log_error(self, format, *args):
        print("butler: error request", flush=True)

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self._answer(code, {"ok": False, "error": "bad_request",
                            "sentence": "The request was not understood."})

    def _answer(self, status, value):
        body = json.dumps(value, ensure_ascii=True).encode("ascii")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass                           # the caller went away

    def _refuse(self, refused):
        self._answer(refused.status, {"ok": False, "error": refused.error,
                                      "sentence": refused.sentence})

    def do_GET(self):
        self.close_connection = True
        if self.path != "/ping":
            self._refuse(Refused("not_found", "There is nothing here.", 404))
            return
        self._answer(200, self.ping())

    def _body(self):
        if self.headers.get("Transfer-Encoding") is not None:
            raise Refused("bad_request", "The request needs a known length.", 411)
        text = (self.headers.get("Content-Length") or "").strip()
        if not text.isdigit() or len(text) > 9:
            raise Refused("bad_request", "The request needs a known length.", 411)
        length = int(text)
        if length > BODY_MAX:
            raise Refused("too_large", "The arguments are larger than 1 MB.", 413)
        data = self.rfile.read(length)
        if len(data) != length:
            raise Refused("bad_request", "The request broke off.", 400)
        try:
            value = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            value = None
        if not isinstance(value, dict) or not isinstance(value.get("op"), str):
            raise Refused("bad_request", "Send {\"op\": ..., \"args\": {...}}.")
        return value

    def do_POST(self):
        self.close_connection = True
        if self.path != "/call":
            self._refuse(Refused("not_found", "There is nothing here.", 404))
            return
        try:
            call = self._body()
        except Refused as refused:
            self._refuse(refused)
            return
        except OSError:
            return
        if not self.slots.acquire(blocking=False):
            self._refuse(Refused("busy", self.busy, 503))
            return
        try:
            result = self.errand(call)
        except Refused as refused:
            self._refuse(refused)
            return
        except Exception as error:          # one line, then 500
            log_error_class(error)
            self._refuse(Refused("internal", INTERNAL, 500))
            return
        finally:
            self.slots.release()
        self._answer(200, {"ok": True, "result": result})


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 32

    def handle_error(self, request, client_address):
        log_error_class(sys.exc_info()[1])


def make_server(app, directory, name=SOCKET_NAME, handler=Handler, at_a_time=AT_A_TIME,
                **more):
    """The server bound to <directory>/<name> (butler.sock). The directory
    must be a real directory (a link is refused); a stale socket there is
    removed first, anything else at that name is refused. `handler`,
    `at_a_time` and `more` (what that handler needs besides) are another
    door's."""
    try:
        info = os.lstat(directory)
    except OSError:
        raise DoorRefused("the door's directory is missing") from None
    if not stat.S_ISDIR(info.st_mode):
        raise DoorRefused("the door's directory is not a directory")
    path = os.path.join(directory, name)
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    if info is not None:
        if not stat.S_ISSOCK(info.st_mode):
            raise DoorRefused("%s is not a socket" % name)
        os.unlink(path)
    handler = type("DoorHandler", (handler,), dict(
        more, app=app, slots=threading.BoundedSemaphore(at_a_time)))
    server = Server(path, handler)
    try:
        os.chmod(path, 0o600)
    except OSError:
        server.server_close()
        raise
    return server


def install_hooks():
    """Uncaught errors anywhere print one line with the class only."""
    threading.excepthook = lambda args: log_error_class(args.exc_value)
    sys.excepthook = lambda kind, value, traceback: log_error_class(value)
    sys.unraisablehook = lambda unraisable: log_error_class(unraisable.exc_value)
