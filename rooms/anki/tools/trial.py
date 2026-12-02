#!/usr/bin/env python3
# rooms/anki/tools/trial.py — run on a local machine: the Anki room on this
# machine, for trying it before anything goes to the server.
#
#   python3 rooms/anki/tools/trial.py --app <folder> [--data <folder>]
#           [--sync-server | --sync-endpoint <address>] [--port 8095]
#
#   --app          the folder that holds the unpacked official build as
#                  init.sh makes it on the server: `tree/` (with python/ and
#                  app_packages/ in it) and the one-line file `PIN`. The
#                  README ("Trying the room on a local machine") says how it
#                  is made from the archive.
#   --data         keep the room's state (the collection, its media, the
#                  backups, the login) in this folder instead of a temporary
#                  one. A collection that is already there is used.
#   --sync-server  start the sync server that ships inside the build on this
#                  machine and point the room's sync at it instead of at
#                  AnkiWeb. It gets one account, made up for this run and
#                  printed below: sign in with it on the room's Sync screen.
#                  Nothing leaves this machine. Without this flag the room's
#                  sync talks to AnkiWeb for real, from this machine and not
#                  through the house's VPN: sign in only when that is meant.
#   --sync-endpoint <address>
#                  point the room's sync at a sync server that runs already:
#                  the one a first trial started with --sync-server
#                  (http://127.0.0.1:<its port + 1>/), for a second trial beside
#                  it that plays another device of the user
#   --port         the port on 127.0.0.1 (the sync server takes the next one)
#
# It starts the room's own program (rooms/anki/app, unchanged) on 127.0.0.1
# only, with a password made for this one run, and prints the address and
# the password: open it in a browser on this machine. Ctrl+C ends the
# trial. Standard library only; never mounted into the container. Nothing
# of the house's own state is touched: this tool has no part in the server.

import argparse
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOM, "app"))

import main
from core import web
from engine import process

SYNC_SERVER = ("import sys; sys.path.insert(0, sys.argv[1]); "
               "from anki.syncserver import run_sync_server; run_sync_server()")


def start_sync_server(build, folder, port):
    """The build's own sync server on 127.0.0.1:port with one made-up
    account; (the process, the account's name, its password)."""
    user, password = "trial@example.org", secrets.token_urlsafe(9)
    env = {"PATH": "/usr/bin:/bin", "HOME": folder, "SYNC_BASE": folder,
           "SYNC_HOST": "127.0.0.1", "SYNC_PORT": str(port),
           "SYNC_USER1": "%s:%s" % (user, password), "RUST_LOG": "anki=warn"}
    child = subprocess.Popen([build.python, "-I", "-S", "-B", "-c", SYNC_SERVER, build.packages],
                             env=env, cwd=folder, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return child, user, password


def run():
    parser = argparse.ArgumentParser(description="The Anki room on this machine, for a trial.")
    parser.add_argument("--app", required=True)
    parser.add_argument("--data")
    parser.add_argument("--sync-server", action="store_true")
    parser.add_argument("--sync-endpoint", default="")
    parser.add_argument("--port", type=int, default=8095)
    args = parser.parse_args()
    for name in ("app", "data"):
        value = getattr(args, name)
        if value and not os.path.isdir(value):
            parser.error("--%s: %s is no folder" % (name, value))

    root = tempfile.mkdtemp(prefix="anki-trial-")
    server_child = None
    signal.signal(signal.SIGTERM, lambda number, frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        build = process.Build(os.path.abspath(args.app))
        if not build.installed():
            sys.exit("trial: --app: %s holds no unpacked build (tree/python/bin/python3)"
                     % args.app)
        endpoint = args.sync_endpoint
        if args.sync_server:
            folder = os.path.join(root, "syncserver")
            os.mkdir(folder)
            server_child, user, secret = start_sync_server(build, folder, args.port + 1)
            endpoint = "http://127.0.0.1:%d/" % (args.port + 1)
            print("trial: a sync server of this run answers instead of AnkiWeb; sign in with")
            print("trial:   %s   and the password   %s" % (user, secret))
        password = secrets.token_urlsafe(9)
        settings = main.Settings(
            os.path.abspath(args.data) if args.data else os.path.join(root, "data"),
            password, secrets.token_hex(16), app_dir=os.path.abspath(args.app),
            endpoint=endpoint, tz=os.environ.get("TZ", ""))
        web.install_hooks()
        os.umask(0o077)
        app = main.App(settings)
        main.start_threads(app)
        server = web.make_server(app, "127.0.0.1", args.port)
        print("trial: open  http://localhost:%d/anki/  on this machine" % args.port)
        print("trial: the password for this run:  %s" % password)
        print("trial: Ctrl+C ends it", flush=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        app.close()
    finally:
        if server_child is not None:
            server_child.kill()
        shutil.rmtree(root, ignore_errors=True)
    print("trial: ended", flush=True)


if __name__ == "__main__":
    run()
