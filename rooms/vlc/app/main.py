# rooms/vlc/app/main.py — the VLC room's start: the environment, the App that
# every request sees, and the server on port 8097 of the plain network
# (Caddy passes /vlc/... through as vlc:8097).
#
# The room plays the house's films and music in a page (rooms/vlc/www). What
# a browser plays by itself it gets as the file lies in the library; for
# everything else the room runs VLC (the unpacked packages under VLC_APP)
# and hands the page what VLC makes of the film (app/engine). This program
# serves the page, lists the shelves, keeps what VLC says about each file
# and where each was left, and holds the runs of VLC.
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once: VLC_DATA (required: the room's own folder),
# VLC_PASSWORD and VLC_API_KEY (required: the room refuses to start when
# one is empty), VLC_APP (the folder init.sh unpacked VLC into, read-only),
# VLC_SERIES, VLC_MOVIES, VLC_TUBE and VLC_MUSIC (the library's shelves,
# read-only), VLC_SCRATCH (a folder the runs of VLC may write: emptied at
# every start) and TZ. The two secrets are then removed from the process
# environment, and the process is closed to the other processes of its
# user (seal_process): VLC runs as the same user in the same container and
# reads files that came from the internet, and it must not be able to read
# the room's password out of this process. There is no request log: the
# log holds states, counts and error classes only, never a film's name.

import ctypes
import os
import shutil
import signal
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOM_DIR = os.path.dirname(APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from api import library as libraryroutes
from api import media as mediaroutes
from api import places as placeroutes
from api import play as playroutes
from core import auth as authmod
from core import codehash, coreroutes, static, web
from core import store as storemod
from engine import build as buildmod
from engine import sessions as sessionsmod
from library import shelves as shelvesmod
from media import facts as factsmod
from media import places as placesmod
from subtitles import tracks as tracksmod

PORT = 8097
SWEEP_SECONDS = 3600
RUNS_SECONDS = 15            # how often runs nobody asks for are looked for
SECRETS = ("VLC_PASSWORD", "VLC_API_KEY")
PR_SET_DUMPABLE = 4
OWN_DATA = os.path.join(APP_DIR, "engine", "vlcdata")


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


class Settings:
    """The environment, read once."""

    REQUIRED = ("VLC_DATA", "VLC_PASSWORD", "VLC_API_KEY")

    def __init__(self, data_dir, password, api_key, app_dir="/opt/vlc", scratch="/tmp/vlc",
                 shelves=None, tz=""):
        self.data_dir = data_dir
        self.password = password
        self.api_key = api_key
        self.app_dir = app_dir
        self.scratch = scratch
        # shelf -> the folder of the library it lies in
        self.shelves = dict(shelves or {})
        self.tz = tz

    @classmethod
    def from_env(cls, env):
        for name in cls.REQUIRED:
            if not env.get(name, ""):
                raise ConfigError("%s is empty" % name)
        return cls(env["VLC_DATA"], env["VLC_PASSWORD"], env["VLC_API_KEY"],
                   app_dir=env.get("VLC_APP", "/opt/vlc"),
                   scratch=env.get("VLC_SCRATCH", "/tmp/vlc"),
                   shelves={"series": env.get("VLC_SERIES", "/library/tv"),
                            "movies": env.get("VLC_MOVIES", "/library/movies"),
                            "tube": env.get("VLC_TUBE", "/library/tube"),
                            "music": env.get("VLC_MUSIC", "/library/music")},
                   tz=env.get("TZ", ""))


class App:
    """Everything a request needs."""

    def __init__(self, settings, www_dir=os.path.join(ROOM_DIR, "www")):
        self.settings = settings
        os.makedirs(settings.data_dir, mode=0o700, exist_ok=True)
        self.store = storemod.Store(os.path.join(settings.data_dir, "room.db"))
        self.auth = authmod.Auth(self.store, settings.password, settings.api_key)
        self.auth.forget_sessions_if_rotated()
        self.auth.prune()
        self.files = static.Files(www_dir)
        self.build = buildmod.Build(settings.app_dir)
        # what a run of VLC left behind when the room last ended is of no use
        shutil.rmtree(settings.scratch, ignore_errors=True)
        self.env = buildmod.environment(self.build, settings.scratch, OWN_DATA, settings.tz)
        self.library = shelvesmod.Library(settings.shelves)
        self.facts = factsmod.Facts(self.store, self.library, self.build, self.env)
        self.subtitles = tracksmod.Subtitles(self.library, self.facts.index)
        self.places = placesmod.Places(self.store)
        self.sessions = sessionsmod.Sessions(self.build, self.env)
        self.routes = []
        for module in (coreroutes, static, libraryroutes, mediaroutes, playroutes, placeroutes):
            self.routes.extend(module.routes(self))
        self.code = codehash.code_hash(APP_DIR, www_dir)

    def sweep(self):
        self.auth.prune()
        self.places.sweep()
        self.facts.sweep()

    def close(self):
        self.sessions.close()
        self.store.close()


def seal_process():
    """Close this process to the other processes of its user: after
    prctl(PR_SET_DUMPABLE, 0) its /proc entries that show memory (environ,
    mem, maps) belong to root, and it cannot be traced. Without it VLC, and
    whatever a film could make it do, could read the room's password and
    key from /proc/1/environ. True when the kernel took it."""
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
    for seconds, step, name in ((RUNS_SECONDS, app.sessions.sweep, "vlc-runs"),
                                (SWEEP_SECONDS, app.sweep, "vlc-sweep")):
        threading.Thread(target=_every, args=(seconds, step), name=name, daemon=True).start()


def main():
    web.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings.from_env(os.environ)
        for name in SECRETS:
            os.environ.pop(name, None)
        sealed = seal_process()
        app = App(settings)
    except (ConfigError, static.BadName) as error:
        print("vlc: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    installed = app.build.installed()
    print("vlc: started code=%s sealed=%s vlc=%s" % (
        app.code[:12], "yes" if sealed else "no",
        (app.build.version() or "unpacked") if installed else "missing"), flush=True)
    start_threads(app)
    server = web.make_server(app, "0.0.0.0", PORT)
    signal.signal(signal.SIGTERM, lambda number, frame: sys.exit(0))
    print("vlc: listening on port %d" % server.server_address[1], flush=True)
    try:
        server.serve_forever()
    finally:
        app.close()                  # the runs of VLC end with the room


if __name__ == "__main__":
    main()
