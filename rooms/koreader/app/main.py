# rooms/koreader/app/main.py — the KOReader room's start: the environment,
# the App that every request sees, the background threads and the server on
# 0.0.0.0:8093 (port 8093 of the main tunnel's namespace; Caddy passes
# /koreader/... through as spielhaus-tunnel:8093). Every sibling in that namespace
# shares the loopback and reaches this port too: there, as through the
# doors, a page asks for the login and the API for the key.
#
# The room shows KOReader, the e-book reader, in a page: KOReader itself
# runs here as a process without a window (reader/process.py), a patch
# inside it sends its screen and takes touches and keys (app/bridge), and
# the page draws the one and sends the other over a WebSocket
# (reader/viewer.py, www/screen.js). The room also lends this reader to a
# page of the same door that shows it in a frame (reader/reading.py).
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once: KOREADER_DATA (required: the room's own folder),
# KOREADER_PASSWORD and KOREADER_API_KEY (required: the room refuses to
# start when one is empty), KOREADER_APP (the unpacked KOReader, read-only),
# KOREADER_HAND (what the operator handed in, read-only), KOREADER_LIBRARY
# (KOReader's home folder), KOREADER_IDLE_MINUTES (KOReader is closed when no
# page was open for that long; 0: never), KOREADER_OFFLINE (0: KOReader may
# use the room's way out, the VPN tunnel; anything else, or unset: KOReader
# is told that there is no way out) and TZ. The two secrets are then
# removed from the process environment, and KOReader gets an environment of
# its own, so neither reaches it. That alone would not keep them from it:
# KOReader runs as the same user in the same container, and the kernel keeps
# showing a process's first environment in /proc/<pid>/environ to that user.
# So the room also closes its own process to the others (seal_process), and
# the file cannot be read by them. There is no request log: the log holds
# states and error classes only, never a book's name.

import ctypes
import os
import signal
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOM_DIR = os.path.dirname(APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from core import auth as authmod
from core import codehash, coreroutes, web
from core import store as storemod
from reader import process
from reader import routes as readerroutes
from reader import screen as screenmod

PORT = 8093
SWEEP_SECONDS = 3600
SECRETS = ("KOREADER_PASSWORD", "KOREADER_API_KEY")


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


class Settings:
    """The environment, read once."""

    REQUIRED = ("KOREADER_DATA", "KOREADER_PASSWORD", "KOREADER_API_KEY")

    def __init__(self, data_dir, password, api_key, app_dir="/opt/koreader",
                 hand_dir="/hand", library_dir="/library", idle=900,
                 offline=True, tz=""):
        self.data_dir = data_dir
        self.password = password
        self.api_key = api_key
        self.app_dir = app_dir
        self.hand_dir = hand_dir
        self.library_dir = library_dir
        self.idle = idle                  # seconds without a page; 0: never
        self.offline = offline
        self.tz = tz

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        for name in cls.REQUIRED:
            if not env.get(name, ""):
                raise ConfigError("%s is empty" % name)
        minutes = env.get("KOREADER_IDLE_MINUTES", "15").strip()
        if not minutes.isdigit() or int(minutes) > 24 * 60:
            raise ConfigError("KOREADER_IDLE_MINUTES is not a number of minutes")
        return cls(env["KOREADER_DATA"], env["KOREADER_PASSWORD"],
                   env["KOREADER_API_KEY"],
                   app_dir=env.get("KOREADER_APP", "/opt/koreader"),
                   hand_dir=env.get("KOREADER_HAND", "/hand"),
                   library_dir=env.get("KOREADER_LIBRARY", "/library"),
                   idle=int(minutes) * 60,
                   offline=env.get("KOREADER_OFFLINE", "1").strip() != "0",
                   tz=env.get("TZ", ""))


class App:
    """Everything a request needs."""

    def __init__(self, settings, app_dir=APP_DIR,
                 www_dir=os.path.join(ROOM_DIR, "www")):
        self.settings = settings
        self.app_dir = app_dir
        self.www_dir = www_dir
        os.makedirs(settings.data_dir, mode=0o700, exist_ok=True)
        self.store = storemod.Store(os.path.join(settings.data_dir, "room.db"))
        self.auth = authmod.Auth(self.store, settings.password, settings.api_key)
        self.screen = screenmod.Screen()
        self.reader = process.Reader(settings, self.screen, os.path.join(app_dir, "bridge"))
        self.code = codehash.code_hash(app_dir, www_dir)
        self.routes = []
        for module in (coreroutes, readerroutes):
            self.routes.extend(module.routes(self))
        self.threads = []

    def start_up(self):
        self.auth.forget_sessions_if_rotated()
        self.auth.prune()

    def start_line(self):
        pin = self.reader.pin()
        return "koreader: started code=%s reader=%s way-out=%s" % (
            self.code[:12],
            pin["version"] if self.reader.installed() and pin["version"] else "missing",
            "no" if self.settings.offline else "yes")

    def sweep_once(self):
        try:
            self.auth.prune()
        except Exception as error:  # the sweep must go on
            web.log_error_class(error)

    def close(self):
        self.reader.close()
        self.store.close()


def forget_secrets(environ=None):
    """Remove the room's two secrets from the process environment."""
    environ = os.environ if environ is None else environ
    for name in SECRETS:
        environ.pop(name, None)


PR_SET_DUMPABLE = 4


def seal_process():
    """Close this process to the other processes of its user: after
    prctl(PR_SET_DUMPABLE, 0) its /proc entries that show memory (environ,
    mem, maps) belong to root, and it cannot be traced. Without it KOReader,
    and whatever runs in it, could read the room's password and key from
    /proc/1/environ. True when the kernel took it."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def _loop(period, step, sleep=time.sleep):
    while True:
        sleep(period)
        step()


def start_threads(app):
    for target, args, name in ((_loop, (SWEEP_SECONDS, app.sweep_once), "koreader-sweep"),
                               (app.reader.watch, (), "koreader-watch")):
        thread = threading.Thread(target=target, args=args, name=name, daemon=True)
        thread.start()
        app.threads.append(thread)


def main(env=None):
    web.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings.from_env(env)
    except ConfigError as error:
        print("koreader: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    forget_secrets()
    if not seal_process():
        print("koreader: refusing to start: this process could not be closed to "
              "the others of its user", flush=True)
        sys.exit(1)
    app = App(settings)
    app.start_up()
    print(app.start_line(), flush=True)
    start_threads(app)
    server = web.make_server(app, "0.0.0.0", PORT)

    def going_down(signum, frame):
        # `docker stop`: KOReader first (it saves the place in the book), in
        # a thread of its own, because shutdown() waits for serve_forever
        def close():
            app.close()
            server.shutdown()
        threading.Thread(target=close, name="koreader-close", daemon=True).start()

    signal.signal(signal.SIGTERM, going_down)
    print("koreader: listening on port %d" % server.server_address[1], flush=True)
    server.serve_forever()
    print("koreader: stopped", flush=True)


if __name__ == "__main__":
    main()
