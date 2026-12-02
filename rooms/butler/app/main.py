# rooms/butler/app/main.py — the butler's start: the environment, the App
# every errand sees, and the door.
#
# The butler runs errands in the other rooms for the AI room. Claude Code
# there can reach the internet and reads what strangers wrote, so it is
# given no room's key; it is given the `butler` command, which asks here,
# and here are the keys and a fixed list of errands (core/registry.py).
# The butler sits on the plain network (no route out). It reaches the plain
# rooms by name and the rooms inside the VPN tunnels through relay socket
# files (core/reach.py).
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once: BUTLER_DOOR (the directory of the door's
# socket, required), BUTLER_TUNNEL and BUTLER_MANGA (the relays' socket
# directories), BUTLER_STATE (the guard's file), BUTLER_RADIO (the
# directory of the second door, the World room's radio's: three errands of
# the Music room and nothing else, core/radiodoor.py; without it the
# butler has no such door) and the rooms' own values by their .env names
# (core/registry.py lists them; an empty one only closes that room's
# errands). The values are then removed from the process environment.
# There is no request log.

import os
import signal
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from core import (again, codehash, creds, door, handles, radiodoor,
                  reach, registry, sure, tally)

DEFAULTS = {"BUTLER_TUNNEL": "/tunnel", "BUTLER_MANGA": "/manga",
            "BUTLER_STATE": "/state"}


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


class Settings:
    """The environment, read once."""

    def __init__(self, door_dir, tunnel_dir, manga_dir, state_dir, secrets,
                 radio_dir=""):
        self.door_dir = door_dir
        self.tunnel_dir = tunnel_dir
        self.manga_dir = manga_dir
        self.state_dir = state_dir
        self.secrets = dict(secrets)
        self.radio_dir = radio_dir

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        if not env.get("BUTLER_DOOR", ""):
            raise ConfigError("BUTLER_DOOR is empty")
        folders = {name: env.get(name, "") or default
                   for name, default in DEFAULTS.items()}
        return cls(env["BUTLER_DOOR"], folders["BUTLER_TUNNEL"],
                   folders["BUTLER_MANGA"], folders["BUTLER_STATE"],
                   {name: env.get(name, "") for name in registry.secret_names()},
                   radio_dir=env.get("BUTLER_RADIO", ""))


class App:
    """Everything an errand needs."""

    def __init__(self, settings, app_dir=APP_DIR, plain=None, clock=time.time,
                 sleep=time.sleep):
        self.settings = settings
        self.secrets = dict(settings.secrets)
        self.rooms = reach.house(settings.tunnel_dir, settings.manga_dir, plain)
        self.guard = creds.Guard(settings.state_dir)
        self.handles = handles.Handles()
        self.clock = clock
        self.sleep = sleep
        self.tally = tally.Tally(settings.state_dir, clock)
        self.net = again.Net(clock)
        self.sure = sure.Sure(clock)
        self.ops = registry.build()
        registry.wire(self)
        self.code = codehash.code_hash(app_dir)
        self._clients = {}
        self._lock = threading.Lock()

    def client(self, name, make):
        """The one client of a room (it keeps the room's login), made by
        `make()` at the first call."""
        with self._lock:
            if name not in self._clients:
                self._clients[name] = make()
            return self._clients[name]

    def start_line(self):
        ready = sum(1 for module in registry.MODULES
                    if all(self.secrets.get(name) for name in module.SECRETS))
        return "butler: started code=%s rooms=%d of %d errands=%d" % (
            self.code[:12], ready, len(registry.MODULES), len(self.ops))


def forget_secrets(environ=None):
    """Remove the rooms' values from the process environment."""
    environ = os.environ if environ is None else environ
    for name in registry.secret_names():
        environ.pop(name, None)


def _stop(*_signal):
    raise SystemExit(0)


def main(env=None):
    door.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings.from_env(env)
    except ConfigError as error:
        print("butler: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    forget_secrets()
    app = App(settings)
    try:
        server = door.make_server(app, settings.door_dir)
    except (OSError, door.DoorRefused) as error:
        reason = str(error) if isinstance(error, door.DoorRefused) \
            else "error %s" % type(error).__name__
        print("butler: refusing to start: %s" % reason, flush=True)
        sys.exit(1)
    print(app.start_line(), flush=True)
    print("butler: the door is open", flush=True)
    radiodoor.start(app, settings.radio_dir)
    # The first process of a container gets no signal it has no handler
    # for: without this, every stop would wait for Docker's ten seconds.
    signal.signal(signal.SIGTERM, _stop)
    server.serve_forever()


if __name__ == "__main__":
    main()
