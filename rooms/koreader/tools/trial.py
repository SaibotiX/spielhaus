#!/usr/bin/env python3
# rooms/koreader/tools/trial.py — run on your workstation: the KOReader room
# on this machine, for trying a KOReader build, the bridge patch or a plugin
# before anything goes to the server.
#
#   python3 rooms/koreader/tools/trial.py --app <KOReader> [--plugins <folder>]
#           [--dict <folder>] [--fonts <folder>] [--books <folder>] [--port 8093]
#
#   --app      KOReader's Linux build: the unpacked archive (the folder that
#              holds lib/koreader), or the .tar.xz itself (unpacked into the
#              trial's own temporary folder)
#   --plugins  a folder that holds <name>.koplugin folders (for the Yomu
#              plugin: the folder yomu.koplugin lies in)
#   --dict     a folder of StarDict dictionary folders
#   --fonts    a folder of font files
#   --books    the folder KOReader's file browser starts in (default: empty)
#
# It starts the room's own program (rooms/koreader/app, unchanged) on
# 127.0.0.1 only, with a password made for this one run, and prints the
# address and the password: open it in a browser on this machine. Everything
# the trial writes (KOReader's settings, reading positions) lies in a
# temporary folder that is removed at the end; the folders named above are
# only read. KOReader is told that it is offline: on the server its way out
# is the VPN tunnel, and this machine has no tunnel around it (so a plugin's
# translation stays away in a trial). Ctrl+C ends the trial and closes
# KOReader. Standard library only; never mounted into the container. Nothing
# of the house's own state is touched: this tool has no part in the server.

import argparse
import os
import secrets
import shutil
import signal
import sys
import tarfile
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOM, "app"))

import main
from core import web


def find_tree(folder):
    """The folder that holds lib/koreader/reader.lua, or None."""
    for candidate in (folder, os.path.join(folder, "tree")):
        if os.path.isfile(os.path.join(candidate, "lib", "koreader", "reader.lua")):
            return candidate
    if os.path.isfile(os.path.join(folder, "reader.lua")):    # lib/koreader itself
        return os.path.dirname(os.path.dirname(os.path.abspath(folder)))
    return None


def link_into(folder, name, target):
    if target:
        os.symlink(os.path.abspath(target), os.path.join(folder, name))


def run():
    parser = argparse.ArgumentParser(description="The KOReader room on this machine, for a trial.")
    parser.add_argument("--app", required=True)
    parser.add_argument("--plugins")
    parser.add_argument("--dict")
    parser.add_argument("--fonts")
    parser.add_argument("--books")
    parser.add_argument("--port", type=int, default=8093)
    args = parser.parse_args()
    for name in ("plugins", "dict", "fonts", "books"):
        value = getattr(args, name)
        if value and not os.path.isdir(value):
            parser.error("--%s: %s is no folder" % (name, value))

    root = tempfile.mkdtemp(prefix="koreader-trial-")
    try:
        app_dir = os.path.join(root, "app")
        hand = os.path.join(root, "hand")
        books = os.path.join(root, "books")
        for folder in (app_dir, hand, books, os.path.join(root, "data")):
            os.mkdir(folder)
        if os.path.isfile(args.app):
            print("trial: unpacking the archive ...", flush=True)
            os.mkdir(os.path.join(app_dir, "tree"))
            with tarfile.open(args.app, "r:xz") as archive:
                archive.extractall(os.path.join(app_dir, "tree"), filter="data")
        else:
            tree = find_tree(args.app)
            if tree is None:
                parser.error("--app: no lib/koreader/reader.lua in %s" % args.app)
            os.symlink(os.path.abspath(tree), os.path.join(app_dir, "tree"))
        link_into(hand, "plugins", args.plugins)
        link_into(hand, "dict", args.dict)
        link_into(hand, "fonts", args.fonts)
        password = secrets.token_urlsafe(9)
        settings = main.Settings(os.path.join(root, "data"), password,
                                 secrets.token_hex(16), app_dir=app_dir, hand_dir=hand,
                                 library_dir=os.path.abspath(args.books) if args.books else books,
                                 idle=0, offline=True, tz=os.environ.get("TZ", ""))
        web.install_hooks()
        os.umask(0o077)
        app = main.App(settings)
        app.start_up()
        if not app.reader.installed():
            parser.error("--app: this is no KOReader build for Linux (lib/koreader/luajit is missing)")
        server = web.make_server(app, "127.0.0.1", args.port)

        def going_down(signum, frame):
            def close():
                app.close()
                server.shutdown()
            threading.Thread(target=close, daemon=True).start()

        signal.signal(signal.SIGINT, going_down)
        signal.signal(signal.SIGTERM, going_down)
        print("trial: open  http://127.0.0.1:%d/koreader/  on this machine" % args.port)
        print("trial: the password for this run:  %s" % password)
        print("trial: Ctrl+C ends it; what KOReader wrote is removed then", flush=True)
        server.serve_forever()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("trial: ended", flush=True)


if __name__ == "__main__":
    run()
