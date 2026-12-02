# rooms/swarm/app/main.py — the Swarm room's start: the first of its two
# programs, the one with the page, the keeper and the notebook.
#
# The room keeps the house's own torrent index. bitmagnet (its own
# container) finds torrents in the DHT and writes them into a database (its
# own container). This program watches over both: it decides whether the
# crawler may run (keeper/), keeps the index under its storage cap by
# generations, has every torrent checked for life by the prober (quality/,
# the room's second program, probe.py), writes down what all of it takes
# (measure/), and shows the result on a page, with a search and trials for
# trying the index (api/, rooms/swarm/www).
#
# It listens on port 8098 of the tunnel's namespace; Caddy reaches it as
# spielhaus-browser-tunnel:8098. It talks to no stranger: the database through a
# socket file, bitmagnet's numbers on the loopback, the prober through the
# door (a socket file).
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once (Settings) and the three secrets are taken out
# of the process's environment afterwards. Required: SWARM_DATA,
# SWARM_PASSWORD, SWARM_API_KEY, SWARM_DB_PASSWORD (the room refuses to
# start when one is empty). The rest has defaults: the paths (SWARM_DB_SOCKET,
# SWARM_DB_USER, SWARM_CTL, SWARM_DOOR, SWARM_ARCHIVE, SWARM_HOST) fit the
# mounts compose.yaml makes, SWARM_BREAKER_HOLD_SECONDS is 600, and
# compose.yaml sets every other number with what it means; the defaults here
# are the same values. There is no request log: the log holds
# states, counts and error classes only, never a torrent's name, a hash or
# an address.

import json
import os
import signal
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOM_DIR = os.path.dirname(APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from api import control as controlroutes
from api import search as searchroutes
from api import state as stateroutes
from api import trials as trialroutes
from core import auth as authmod
from core import codehash, coreroutes, static, web
from core import store as storemod
from db import pg
from keeper import archive
from keeper import breaker as breakermod
from keeper import cap
from keeper import events as eventsmod
from keeper import keeper as keepermod
from measure import recorder as recordermod
from quality import door as doormod
from quality import schedule
from quality import trials as trialsmod

PORT = 8098
GIB = 1024 ** 3
SECRETS = ("SWARM_PASSWORD", "SWARM_API_KEY", "SWARM_DB_PASSWORD")


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


def amount(env, name, default, low, high):
    """A number of the environment within its range (a decimal point is allowed)."""
    text = env.get(name, "")
    if not text:
        return default
    try:
        value = float(text)
    except ValueError:
        raise ConfigError("%s is not a number" % name)
    if not low <= value <= high:
        raise ConfigError("%s is outside %s to %s" % (name, low, high))
    return value


class Settings:
    """The environment, read once."""

    REQUIRED = ("SWARM_DATA", "SWARM_PASSWORD", "SWARM_API_KEY", "SWARM_DB_PASSWORD")

    def __init__(self, env):
        for name in self.REQUIRED:
            if not env.get(name, ""):
                raise ConfigError("%s is empty" % name)
        self.data_dir = env["SWARM_DATA"]
        self.password = env["SWARM_PASSWORD"]
        self.api_key = env["SWARM_API_KEY"]
        self.db_password = env["SWARM_DB_PASSWORD"]
        self.db_socket = env.get("SWARM_DB_SOCKET", "/sock")
        self.db_user = env.get("SWARM_DB_USER", "swarm")
        self.ctl_dir = env.get("SWARM_CTL", "/ctl")
        self.door_path = env.get("SWARM_DOOR", "/door/door.sock")
        self.archive_dir = env.get("SWARM_ARCHIVE", "/archive")
        self.host_dir = env.get("SWARM_HOST", "/host")
        self.cap_bytes = int(amount(env, "SWARM_CAP_GB", 10, 0.01, 100000) * GIB)
        self.archive_budget = int(amount(env, "SWARM_ARCHIVE_GB", 5, 0, 100000) * GIB)
        self.disk_floor = int(amount(env, "SWARM_DISK_FLOOR_GB", 30, 0, 100000) * GIB)
        self.baseline_hours = amount(env, "SWARM_BASELINE_HOURS", 24 * 365, 0, 24 * 365)
        self.sample_seconds = amount(env, "SWARM_SAMPLE_SECONDS", 15, 2, 600)
        self.pressure_open = amount(env, "SWARM_BREAKER_PRESSURE", 10, 0.1, 100)
        self.headroom_open = amount(env, "SWARM_BREAKER_HEADROOM", 12, 0, 90) / 100.0
        self.breaker_hold = amount(env, "SWARM_BREAKER_HOLD_SECONDS", 600, 1, 86400)
        self.audit_per_hour = amount(env, "SWARM_AUDIT_PER_HOUR", 300, 0, 100000)


def log(text):
    print("swarm: %s" % text, flush=True)


class App:
    """Everything a request and the room's own threads need."""

    def __init__(self, settings, www_dir=os.path.join(ROOM_DIR, "www"), now=time.time, sleep=time.sleep):
        self.settings = settings
        self.now = now
        os.makedirs(settings.data_dir, mode=0o700, exist_ok=True)
        self.store = storemod.Store(os.path.join(settings.data_dir, "room.db"))
        self.auth = authmod.Auth(self.store, settings.password, settings.api_key)
        self.auth.forget_sessions_if_rotated()
        self.auth.prune()
        self.files = static.Files(www_dir)
        self.pool = pg.Pool(settings.db_socket, settings.db_user, settings.db_password, cap.INDEX_DB, size=6)
        self.events = eventsmod.Events(os.path.join(settings.data_dir, "events.jsonl"))
        self.state = cap.State(os.path.join(settings.data_dir, "state.json"))
        first = not self.state.load()
        if first:
            self.keep_before(now())
            self.state.generation_started = int(now())
            self.state.baseline_until = int(now() + settings.baseline_hours * 3600)
            self.state.phase = "baseline" if settings.baseline_hours > 0 else "crawl"
            self.state.save()
        self.breaker = breakermod.Breaker(breakermod.Limits(
            disk_floor=settings.disk_floor, pressure_open=settings.pressure_open,
            pressure_close=settings.pressure_open / 5.0, headroom_open=settings.headroom_open,
            headroom_close=min(0.95, settings.headroom_open + 0.08), hold_seconds=settings.breaker_hold))
        self.breaker.restore(self.state.breaker)
        self.scheduler = schedule.Scheduler(self.pool, now, settings.audit_per_hour)
        self.door = doormod.Door(settings.door_path, self.scheduler)
        self.recorder = recordermod.Recorder(
            os.path.join(settings.data_dir, "measure"), settings.data_dir, self.pool, self.door,
            self.scheduler, self.words, settings.sample_seconds, now)
        rotation = cap.Rotation(
            self.state, self.events, self.pool,
            lambda: pg.Conn(settings.db_socket, settings.db_user, settings.db_password, cap.MAINTENANCE_DB,
                            timeout=600).connect(),
            settings.archive_dir, settings.archive_budget, settings.disk_floor, now, sleep)
        self.keeper = keepermod.Keeper(self.state, self.events, self.breaker, rotation, self.scheduler,
                                       self.recorder, self.pool, settings.ctl_dir, settings.cap_bytes, now,
                                       sleep, log)
        self.trials = trialsmod.Trials(self.store, self.pool, self.scheduler, lambda: self.state.generation, now)
        self.merge_lock = threading.Lock()
        self.merge_state = {}
        self.routes = []
        for module in (coreroutes, static, stateroutes, searchroutes, trialroutes, controlroutes):
            self.routes.extend(module.routes(self))
        self.code = codehash.code_hash(APP_DIR, www_dir)
        self.events.add("start", now(), generation=self.state.generation, first=first,
                        cap=settings.cap_bytes, baseline_hours=settings.baseline_hours)

    def before_path(self):
        return os.path.join(self.settings.data_dir, "before.json")

    def keep_before(self, moment):
        """At the room's very first start: write down what the server was like
        before the room (data/swarm/before.json). The kernel counts since the
        server's last boot how long everything stood still and how busy the
        processors were; with the time it has been up, that is the "before"
        the findings compare the crawl with. It is written once and kept."""
        if os.path.lexists(self.before_path()):
            return
        from measure import host
        part = self.before_path() + ".new"
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w",
                  encoding="ascii") as handle:
            json.dump({"t": int(moment), "sample": host.sample(self.settings.data_dir)}, handle,
                      ensure_ascii=True, sort_keys=True)
        os.replace(part, self.before_path())

    def before(self):
        """What keep_before() wrote, or None."""
        try:
            with open(self.before_path(), encoding="ascii") as handle:
                kept = json.loads(handle.read(65536))
        except (OSError, ValueError):
            return None
        return kept if isinstance(kept, dict) and isinstance(kept.get("sample"), dict) else None

    def words(self):
        """The room's state in words, written into every sample."""
        return {"phase": self.state.phase, "valve": self.keeper.decision[0], "why": self.keeper.decision[1],
                "breaker": self.breaker.state, "gen": self.state.generation}

    def close(self):
        self.door.close()
        self.pool.close()
        self.store.close()


def _every(seconds, step):
    while True:
        time.sleep(seconds)
        try:
            step()
        except Exception as error:  # the round must go on; logged by class
            web.log_error_class(error)


def start_threads(app):
    archive.tidy(app.settings.archive_dir)
    app.door.listen()
    for target, args, name in (
            (app.door.serve_forever, (app.now,), "swarm-door-accept"),
            (app.recorder.run_forever, (time.sleep, log), "swarm-recorder"),
            (app.keeper.run_forever, (), "swarm-keeper"),
            (_every, (5, app.trials.settle), "swarm-trials"),
            (_every, (3600, app.auth.prune), "swarm-sweep")):
        threading.Thread(target=target, args=args, name=name, daemon=True).start()


def main():
    web.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings(os.environ)
        for name in SECRETS:
            os.environ.pop(name, None)
        app = App(settings)
    except (ConfigError, static.BadName) as error:
        print("swarm: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    log("started code=%s generation=%d phase=%s cap=%.2fGB" % (
        app.code[:12], app.state.generation, app.state.phase, settings.cap_bytes / GIB))
    start_threads(app)
    server = web.make_server(app, "0.0.0.0", PORT)
    signal.signal(signal.SIGTERM, lambda number, frame: sys.exit(0))
    log("listening on port %d" % server.server_address[1])
    try:
        server.serve_forever()
    finally:
        app.close()


if __name__ == "__main__":
    main()
