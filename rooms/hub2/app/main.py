# rooms/hub2/app/main.py — the hub's HTTP server: start-up (the App, the
# features, the scheduler), the request pipeline (routing, framing checks,
# body caps, login kinds, content types, streamed bodies), the responses
# with their headers, and the watchdog.
#
# Started in the container as `python3 -B -E -s /app/main.py` with working
# directory /app; listens on 0.0.0.0:8090 and receives the full path
# /hub/... (Caddy passes the prefix through). Environment, read once:
# HUB2_PASSWORD and HUB2_API_KEY (kept in memory only, never logged; the
# hub refuses to start when either is empty), HUB_DATA (the state
# directory; required, compose sets /data), TZ (the hub's zone, set by the operator),
# HUB_LINK (the AI link's directory, optional: core/linkserve.py serves
# hub.sock there with the same pipeline, where only the "link" rows
# exist). Logging holds counts and error classes only; there is no request
# log. Identity headers such as Remote-User are never read.

import datetime
import os
import re
import shutil
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_DIR = os.path.dirname(os.path.abspath(__file__))
WWW_DIR = os.path.join(os.path.dirname(APP_DIR), "www")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from core import auth, codehash, feature, linkserve, migrate
from core import pages
from core import routing, scheduler, settings, timeutil, web
from core import db as dbmod

PORT = 8090
WATCHDOG_SECONDS = 60
WRITE_METHODS = ("POST", "PUT", "DELETE")
DATA_SUBDIRS = ("documents", "tmp", "dump")


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


def prepare_data(data_dir):
    """HUB_DATA and its documents/, tmp/ and dump/ with mode 700; tmp/ is
    emptied (half-received uploads of a previous run)."""
    for path in (data_dir,) + tuple(os.path.join(data_dir, sub)
                                    for sub in DATA_SUBDIRS):
        os.makedirs(path, mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)
    with os.scandir(os.path.join(data_dir, "tmp")) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path)
            else:
                os.unlink(entry.path)


def zone_name(name):
    """The TZ name when zoneinfo knows it, else UTC (the start-up line
    says which)."""
    try:
        timeutil.zone(name)
        return name
    except ValueError:
        return "UTC"


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


class App:
    """Everything a request needs. Start-up order: environment, data
    directories, database and every feature's migrations, the password
    hash, the code hash, the zone, the settings, the scheduler, every
    feature's start(app), the routing table; the caller then starts the
    scheduler and serves. The features are all of app/features.py."""

    def __init__(self, env, app_dir=APP_DIR, www_dir=WWW_DIR,
                 login_delay=1.0, clock=time.monotonic):
        password = env.get("HUB2_PASSWORD", "")
        api_key = env.get("HUB2_API_KEY", "")
        if not password:
            raise ConfigError("HUB2_PASSWORD is empty")
        if not api_key:
            raise ConfigError("HUB2_API_KEY is empty")
        self.data_dir = env.get("HUB_DATA", "")
        if not self.data_dir:
            raise ConfigError("HUB_DATA is unset")
        self.app_dir = app_dir
        self.www_dir = www_dir
        self.link_dir = env.get("HUB_LINK", "")   # the AI link, optional
        self.link_verify = None                   # set by the ai feature
        self.login_delay = login_delay
        # The upload deadline: thirty seconds plus the time at 256 KB/s.
        self.upload_grace = 30.0
        self.upload_rate = 256 * 1024
        self.features = feature.load()
        prepare_data(self.data_dir)
        self.db = dbmod.open_database(os.path.join(self.data_dir,
                                                   dbmod.DB_NAME))
        try:
            self.schema = migrate.migrate(self.db, self.features)
        except Exception:
            self.db.close()
            raise
        self.auth = auth.Auth(self.db, password, api_key)
        self.sessions_dropped = self.auth.sync_password_hash()
        self.code = codehash.code_hash(app_dir, www_dir)
        pages.set_asset_version(self.code)   # new code, new addresses
        self.tz_name = zone_name(env.get("TZ", ""))
        self.tz = timeutil.zone(self.tz_name)
        self.wall_clock = utc_now            # the hub's clock
        self.settings = settings.Registry(self.db, self.features)
        self.shell = pages.Shell.from_features(self.features)
        pages.set_default_shell(self.shell)
        self.scheduler = scheduler.Scheduler(clock)
        self.scheduler.register("checkpoint", self.db.retry_checkpoint)
        for item in self.features:
            if item.start is not None:
                item.start(self)
        self.routes = routing.build_routes(self.features)

    def feature(self, name):
        """The loaded Feature called `name`, or None."""
        return next((f for f in self.features if f.name == name), None)

    def close(self):
        self.scheduler.stop()
        self.db.close()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"     # one request per connection
    timeout = 30                      # per socket operation
    app = None                        # set by serve()
    link = False                      # True on the AI link's socket

    def version_string(self):
        return "hub"

    def log_message(self, format, *args):
        return                         # no request log

    def log_error(self, format, *args):
        cls = "request"
        if args and isinstance(args[-1], BaseException):
            cls = type(args[-1]).__name__
        print("hub2: request error: %s" % cls, flush=True)

    def send_error(self, code, message=None, explain=None):
        """Errors found by http.server itself (bad request line, unknown
        method): the hub's own page or JSON, with the hub's headers."""
        self.close_connection = True
        if self.link:
            self._send(linkserve.refusal(web.HttpError(code)))
            return
        self._send(web.error_response(code, web.error_class(code),
                                      self._fmt_for_path(), menu=False))

    def do_GET(self):
        self._handle()

    do_POST = do_PUT = do_DELETE = do_GET

    # --- the request pipeline ---------------------------------------------

    def _fmt_for_path(self):
        path = getattr(self, "path", "") or ""
        return "json" if path.startswith("/hub/api/") else "html"

    def _match(self, path):
        allowed = []
        for route in self.app.routes:
            if (route.auth == "link") != self.link:
                continue                # link rows live on the socket only
            match = route.pattern.fullmatch(path)
            if match is None:
                continue
            if route.method == self.command:
                params = {k: v for k, v in match.groupdict().items()
                          if v is not None}
                return route, params
            allowed.append(route.method)
        if allowed:
            raise web.HttpError(405, headers=[("Allow", ", ".join(allowed))])
        raise web.HttpError(404)

    def _prepare(self):
        """Match, framing limits, login, content type: everything that is
        decided before a body byte is read. Returns (route, request)."""
        if not self.path.startswith("/"):
            raise web.HttpError(400)
        path, _, query = self.path.partition("?")
        route, params = self._match(path)
        self._route_fmt = route.fmt
        headers = self.headers
        if headers.get("Transfer-Encoding") is not None:
            raise web.HttpError(411)
        length = None
        if self.command in WRITE_METHODS:
            values = headers.get_all("Content-Length") or []
            # a DELETE without a body arrives without a length: the proxy
            # drops "Content-Length: 0" on it, and browsers send none
            if not values and self.command == "DELETE":
                values = ["0"]
            if len(values) != 1:
                raise web.HttpError(411 if not values else 400)
            if not re.fullmatch(r"[0-9]{1,15}", values[0].strip()):
                raise web.HttpError(400)
            length = int(values[0].strip())
            if length > route.cap:
                raise web.HttpError(413)
        req = web.Request(self.app, self.command, path,
                          web.parse_query(query, route.fields), headers,
                          params, handler=self)
        req.fields = route.fields
        self._authorize(route, req)
        if length is not None:
            ctype = web.media_type(headers.get("Content-Type"))
            if ctype not in route.types and not (length == 0 and not ctype):
                raise web.HttpError(415, sentence=route.refusal)
        req.length = length
        return route, req

    def _authorize(self, route, req):
        kind = route.auth
        if kind == "none":
            return
        app = self.app
        if kind == "link":
            linkserve.check(app, req)
            return
        if kind in ("key", "key-or-cookie"):
            if app.auth.check_bearer(req.headers.get("Authorization", "")):
                req.via_key = True
                return
            if kind == "key":
                raise web.HttpError(401, headers=[("WWW-Authenticate",
                                                   "Bearer")])
        req.session = app.auth.session_from_headers(req.headers)
        self._session = req.session
        # A script that asks for JSON (Accept: application/json) gets a
        # JSON 401 or 403, never the login page through a followed 303.
        wants = req.wants_json()
        if req.session is None:
            if wants or route.fmt == "json" or req.path.startswith("/hub/api/"):
                self._route_fmt = "json" if wants else self._route_fmt
                raise web.HttpError(401)
            raise web.HttpError(303, headers=[("Location", "/hub/login")])
        if req.method in WRITE_METHODS and not auth.same_origin(req.headers):
            self._route_fmt = "json" if wants else self._route_fmt
            raise web.HttpError(403, web.CROSS_ORIGIN)

    def _chunks(self, length):
        """Exactly `length` bytes in chunks of at most 64 KB against one
        deadline for the whole body (thirty seconds plus the time at
        256 KB/s). Before each read the socket timeout is set to the time
        left, so a client that trickles bytes cannot stretch it; 408 when
        it runs out."""
        app = self.app
        deadline = time.monotonic() + app.upload_grace + length / app.upload_rate
        remaining = length
        try:
            while remaining:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise web.HttpError(408)
                self.connection.settimeout(min(self.timeout, left))
                try:            # read1: at most one receive per read
                    chunk = self.rfile.read1(min(web.CHUNK, remaining))
                except TimeoutError:
                    raise web.HttpError(408)
                if not chunk:
                    raise web.HttpError(400)
                remaining -= len(chunk)
                yield chunk
        finally:
            self.connection.settimeout(self.timeout)

    def _handle(self):
        self._session = None
        self._route_fmt = self._fmt_for_path()
        pages.set_request(self.app, None)
        try:
            route, req = self._prepare()
            if req.length is not None:
                if route.stream:
                    req.chunks = self._chunks(req.length)
                else:
                    req.body = b"".join(self._chunks(req.length))
            if route.auth == "cookie+password":
                if not self.app.auth.check_form_password(req.form()):
                    auth.failure_pause(self.app.login_delay)
                    raise web.HttpError(403, "password")
            pages.set_request_path(self.path if self.command == "GET"
                                   else None)   # a page's return address
            resp = route.handler(req)
        except web.HttpError as error:
            pages.set_request_path(None)
            self._refuse(error, self._route_fmt)
            return
        except Exception as error:
            pages.set_request_path(None)
            scheduler.log_error_class("request", error)
            self._refuse(web.HttpError(500), self._route_fmt)
            return
        finally:
            pages.set_request(None, None)
        if resp is web.TAKEN:           # the WebSocket proxy had it
            self.close_connection = True
            return
        if req.session is not None and req.session.reissue:
            resp.add("Set-Cookie", auth.cookie_header(req.session.token))
        self._send(resp)

    def _refuse(self, error, fmt):
        self.close_connection = True
        if self.link:
            resp = linkserve.refusal(error)
        elif error.status == 303:
            resp = web.Response(303)
        else:
            menu = getattr(self, "_session", None) is not None
            pages.set_request(self.app, None)
            try:
                resp = web.error_response(error.status, error.cls, fmt,
                                          menu=menu, sentence=error.sentence)
            finally:
                pages.set_request(None, None)
        for name, value in error.headers:
            resp.add(name, value)
        self._send(resp)

    def _send(self, resp):
        handle = None
        if resp.file is not None:
            try:
                handle = open(resp.file, "rb")
            except OSError:
                if resp.temporary:     # never left under tmp/
                    try:
                        os.unlink(resp.file)
                    except OSError:
                        pass
                resp = web.error_response(404, "not-found", "html",
                                          menu=False)
            if handle is not None and resp.temporary:
                try:                   # gone once opened for sending
                    os.unlink(resp.file)
                except OSError:
                    pass
        try:
            length = (os.fstat(handle.fileno()).st_size if handle
                      else len(resp.body))
            self.send_response(resp.status)
            if resp.ctype:
                self.send_header("Content-Type", resp.ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            if resp.csp:
                self.send_header("Content-Security-Policy", resp.csp)
            for name, value in resp.headers:
                self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            if handle is None:
                self.wfile.write(resp.body)
                return
            remaining = length
            while remaining > 0:
                block = handle.read(min(web.CHUNK, remaining))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)
        finally:
            if handle is not None:
                handle.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = True

    def server_bind(self):
        # Skip HTTPServer's reverse lookup of the bind address.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "hub"
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        scheduler.log_error_class("connection", sys.exc_info()[1])


def serve(app, host="0.0.0.0", port=PORT):
    """Start the server in a thread; returns (server, thread). Port 0
    picks a free port (server.server_address has it)."""
    # TCP_NODELAY: the AI terminal's small frames leave at once instead of
    # waiting for the acknowledgement of the one before.
    handler = type("BoundHandler", (Handler,), {"app": app,
                                                "disable_nagle_algorithm": True})
    server = Server((host, port), handler)
    thread = threading.Thread(target=server.serve_forever, name="http",
                              daemon=True)
    thread.start()
    return server, thread


def install_hooks():
    """Uncaught errors anywhere print one line with the class only."""
    def thread_hook(args):
        scheduler.log_error_class("thread", args.exc_value)

    def main_hook(kind, value, traceback):
        scheduler.log_error_class("main", value)

    def unraisable_hook(unraisable):
        scheduler.log_error_class("unraisable", unraisable.exc_value)

    threading.excepthook = thread_hook
    sys.excepthook = main_hook
    sys.unraisablehook = unraisable_hook


def watchdog_step(app, http_thread, exit=os._exit, others=()):
    """One check of the main thread's watchdog. Ends the process through
    `exit(1)` when the scheduler thread is dead, its last tick is older
    than five minutes, or the server thread (or one of `others`, the
    link's) stopped; True when all is well."""
    if scheduler.watchdog_ok(app.scheduler) and http_thread.is_alive() \
            and all(thread.is_alive() for thread in others):
        return True
    print("hub2: watchdog: the scheduler or the server stopped; exiting",
          flush=True)
    exit(1)
    return False


def main():
    install_hooks()
    os.umask(0o077)
    try:
        app = App(os.environ)
    except ConfigError as error:
        print("hub2: refusing to start: %s" % error, flush=True)
        sys.exit(2)
    print("hub2: %d features, %d routes, %d sessions dropped, zone %s"
          % (len(app.features), len(app.routes), app.sessions_dropped,
             "set" if app.tz_name == os.environ.get("TZ", "")
             else "UTC (TZ unusable)"), flush=True)
    app.scheduler.start()
    server, http_thread = serve(app)
    print("hub2: listening on port %d" % server.server_address[1], flush=True)
    link = linkserve.start(app, Handler)
    others = (link[1],) if link else ()
    while True:
        time.sleep(WATCHDOG_SECONDS)
        watchdog_step(app, http_thread, others=others)


if __name__ == "__main__":
    main()
