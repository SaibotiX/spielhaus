# rooms/anki/app/main.py — the Anki room's start: the environment, the App
# that every request sees, the background threads and the server on port
# 8095 of the main tunnel's namespace (Caddy passes /anki/... through as
# spielhaus-tunnel:8095). Every sibling in that namespace shares the loopback and
# reaches this port too: there, as through the doors, a page asks for the
# login and the API for the login or the key.
#
# The room is Anki, the flashcard program, in a page. Anki's own engine does
# everything that matters (when a card comes back, the sync with AnkiWeb,
# importing a deck): the official build's own Python runs here as a second
# process with Anki's own library (app/engine starts it, app/bridge runs
# inside it). This program serves the pages, keeps the login, and passes
# what a page asks on to the engine.
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once: ANKI_DATA (required: the room's own folder),
# ANKI_PASSWORD and ANKI_API_KEY (required: the room refuses to start when
# one is empty), ANKI_APP (the unpacked official build, read-only),
# ANKI_LANG (the language of Anki's own words and pages; en unless set),
# ANKI_UPLOAD_MAX_MB (the largest package the page may send; 2048 unless
# set), ANKI_SYNC_ENDPOINT (empty: the sync goes to AnkiWeb; an address:
# the sync goes to that sync server instead; compose.yaml leaves it unset,
# and tools/trial.py hands its own address in directly) and TZ. The two secrets are then removed from
# the process environment, and the engine gets an environment of its own
# (engine/process.py), so neither reaches it. That alone would not keep them
# from it: the engine runs as the same user in the same container, and the
# kernel keeps showing a process's first environment in /proc/<pid>/environ
# to that user. So the room also closes its own process to the others
# (seal_process), so that the file cannot be read. There is
# no request log: the log holds states and error classes only, never a
# card, a deck's name or an address.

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

from api import collection as collectionroutes
from api import files as fileroutes
from api import lend as lendroutes
from api import media as mediaroutes
from api import syncroutes
from core import auth as authmod
from core import cardframe, codehash, coreroutes, static, tickets, web
from core import store as storemod
from engine import client as clientmod
from engine import keeper as keepermod
from engine import process as processmod
from hosted import calls as callsmod
from hosted import served as servedmod

PORT = 8095
SWEEP_SECONDS = 3600
SECRETS = ("ANKI_PASSWORD", "ANKI_API_KEY")
PR_SET_DUMPABLE = 4


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


class Settings:
    """The environment, read once."""

    REQUIRED = ("ANKI_DATA", "ANKI_PASSWORD", "ANKI_API_KEY")

    def __init__(self, data_dir, password, api_key, app_dir="/opt/anki", lang="en",
                 upload_max=2048 * 1024 * 1024, endpoint="", tz=""):
        self.data_dir = data_dir
        self.password = password
        self.api_key = api_key
        self.app_dir = app_dir
        self.lang = lang
        self.upload_max = upload_max
        self.endpoint = endpoint
        self.tz = tz

    @classmethod
    def from_env(cls, env):
        for name in cls.REQUIRED:
            if not env.get(name, ""):
                raise ConfigError("%s is empty" % name)
        megabytes = env.get("ANKI_UPLOAD_MAX_MB", "2048").strip()
        if not (megabytes.isascii() and megabytes.isdigit()) or not 1 <= int(megabytes) <= 16384:
            raise ConfigError("ANKI_UPLOAD_MAX_MB is not a number of megabytes")
        lang = env.get("ANKI_LANG", "").strip() or "en"
        if not lang.replace("-", "").replace("_", "").isalnum() or len(lang) > 12:
            raise ConfigError("ANKI_LANG is not a language code")
        return cls(env["ANKI_DATA"], env["ANKI_PASSWORD"], env["ANKI_API_KEY"],
                   app_dir=env.get("ANKI_APP", "/opt/anki"), lang=lang,
                   upload_max=int(megabytes) * 1024 * 1024,
                   endpoint=env.get("ANKI_SYNC_ENDPOINT", "").strip(), tz=env.get("TZ", ""))


class App:
    """Everything a request needs."""

    def __init__(self, settings, www_dir=os.path.join(ROOM_DIR, "www"), app_dir=APP_DIR):
        self.settings = settings
        os.makedirs(settings.data_dir, mode=0o700, exist_ok=True)
        self.store = storemod.Store(os.path.join(settings.data_dir, "room.db"))
        self.auth = authmod.Auth(self.store, settings.password, settings.api_key)
        self.auth.forget_sessions_if_rotated()
        self.auth.prune()
        self.files = static.Files(www_dir)
        self.tickets = tickets.Tickets()
        self.build = processmod.Build(settings.app_dir)
        self.engine = clientmod.Engine(self.build, app_dir, settings.data_dir,
                                       endpoint=settings.endpoint, lang=settings.lang,
                                       tz=settings.tz)
        self.keeper = keepermod.Keeper(self.engine, self.store, settings.data_dir)
        self.engine.on_done = self.keeper.job_done
        self.cardframe = cardframe.CardFrame(self.files, self.build, self.store)
        self.hosted = servedmod.Hosted(self.build)
        self.calls = callsmod.Calls(self)
        self.code = codehash.code_hash(app_dir, www_dir)
        self.routes = []
        for module in (coreroutes, static, cardframe, collectionroutes, mediaroutes, fileroutes,
                       syncroutes, lendroutes, servedmod, callsmod):
            self.routes.extend(module.routes(self))

    def start_line(self):
        return "anki: started code=%s anki=%s own-pages=%s" % (
            self.code[:12], self.build.version() if self.build.installed() else "missing",
            "yes" if self.hosted.fit else "no")

    def sweep(self):
        self.auth.prune()
        self.keeper.sweep()

    def close(self):
        self.engine.close()
        self.store.close()


def seal_process():
    """Close this process to the other processes of its user: after
    prctl(PR_SET_DUMPABLE, 0) its /proc entries that show memory (environ,
    mem, maps) belong to root, and it cannot be traced. Without it the
    engine, and whatever a deck could make it do, could read the room's
    password and key from /proc/1/environ. True when the kernel took it."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def _every(seconds, step):
    while True:
        time.sleep(seconds)
        try:
            step()
        except Exception as error:  # the round must go on; logged by class
            web.log_error_class(error)


def start_threads(app):
    app.engine.start()
    for seconds, step, name in ((keepermod.TICK, app.keeper.tick, "anki-keeper"),
                                (SWEEP_SECONDS, app.sweep, "anki-sweep")):
        threading.Thread(target=_every, args=(seconds, step), name=name, daemon=True).start()


def main():
    web.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings.from_env(os.environ)
        for name in SECRETS:
            os.environ.pop(name, None)
        if not seal_process():
            raise ConfigError("this process could not be closed to the others of its user")
        app = App(settings)
    except (ConfigError, static.BadName, cardframe.BadFrame) as error:
        print("anki: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    print(app.start_line(), flush=True)
    start_threads(app)
    server = web.make_server(app, "0.0.0.0", PORT)

    def going_down(signum, frame):
        # `docker stop`: the engine first (Anki closes the collection as its
        # window would be closed), in a thread of its own, because
        # shutdown() waits for serve_forever
        def close():
            app.close()
            server.shutdown()
        threading.Thread(target=close, name="anki-close", daemon=True).start()

    signal.signal(signal.SIGTERM, going_down)
    print("anki: listening on port %d" % server.server_address[1], flush=True)
    server.serve_forever()
    print("anki: stopped", flush=True)


if __name__ == "__main__":
    main()
