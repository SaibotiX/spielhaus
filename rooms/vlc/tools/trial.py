#!/usr/bin/env python3
# rooms/vlc/tools/trial.py — run on your workstation: the VLC room on this machine,
# for trying it before anything goes to the server.
#
#   python3 rooms/vlc/tools/trial.py --app <folder> [--series <folder>]
#           [--movies <folder>] [--tube <folder>] [--music <folder>]
#           [--data <folder>] [--port 8097]
#
#   --app        the folder that holds VLC as init.sh unpacks it on the
#                server: `tree/` (with usr/bin/vlc in it) and the one-line
#                file `PIN`. Make it from the archive of tools/bundle.sh:
#                unpack the archive into `tree/` with
#                `tar --strip-components=1`, and write
#                "<version> <sha256>" (room.json's "app") into `PIN`.
#   --series, --movies, --tube, --music
#                folders of films and music to play: the shelves. A shelf
#                that is not named is empty. They are only read.
#   --data       keep the room's state (the login, where films were left) in
#                this folder instead of a temporary one
#   --port       the port on 127.0.0.1
#
# VLC's packages are Debian's, so VLC runs where the room runs on the
# server: in a container of the room's own pinned image. This tool starts
# that container with the room's code (rooms/vlc/app and www, unchanged,
# read-only), as the house's compose file starts it: the same user, no
# capability, read-only shelves, the same limits. The container sits on a
# network of its own without any way out, as the room does in the house; a
# small relay on 127.0.0.1 of this machine leads to it (a browser keeps the
# login's cookie only for a page it reached safely, and it counts
# "localhost" as that). The password is made for this one run and printed.
# Ctrl+C ends the trial and takes the container and the network away.
#
# The room reads its page's files once, when it starts: after a change to
# rooms/vlc/www or rooms/vlc/app, end the trial and start it again. To see
# how the room does on a small server, hold the running container to fewer
# cores, for example: docker update --cpuset-cpus 0,1 spielhaus-vlc-trial
#
# Needs Docker on this machine. Standard library only; never mounted into a
# container. Nothing of the house's own state is touched: this tool has no
# part in the server.

import argparse
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = os.path.dirname(HERE)
NAME = "spielhaus-vlc-trial"
SHELVES = (("series", "tv"), ("movies", "movies"), ("tube", "tube"), ("music", "music"))
ROOM_PORT = 8097


def docker(*words, env=None, quiet=False):
    """Run docker; (exit code, what it printed)."""
    done = subprocess.run(["docker", *words], capture_output=True, text=True, env=env)
    if done.returncode != 0 and not quiet:
        print("trial: docker %s failed: %s" % (words[0], done.stderr.strip()[-300:]))
    return done.returncode, done.stdout.strip()


def image():
    with open(os.path.join(ROOM, "compose.yaml"), encoding="utf-8") as handle:
        found = re.search(r"^\s*image:\s*(\S+)", handle.read(), re.M)
    return found.group(1) if found else ""


def relay(port, target):
    """Pass every connection to 127.0.0.1:port on to `target`."""
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(32)

    def pump(source, sink):
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                sink.sendall(data)
        except OSError:
            pass
        finally:
            for one in (source, sink):
                try:
                    one.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                one.close()

    def serve():
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            try:
                room = socket.create_connection(target, 5)
                room.settimeout(None)            # a film that is fetched slowly is no dead connection
            except OSError:
                client.close()
                continue
            threading.Thread(target=pump, args=(client, room), daemon=True).start()
            threading.Thread(target=pump, args=(room, client), daemon=True).start()
    threading.Thread(target=serve, daemon=True).start()
    return listener


def ended(number, frame):
    """Asked to end (by a signal): the same road as Ctrl+C, so the container goes too."""
    raise KeyboardInterrupt()


def run():
    parser = argparse.ArgumentParser(description="The VLC room on this machine, for a trial.")
    parser.add_argument("--app", required=True)
    for shelf, _ in SHELVES:
        parser.add_argument("--" + shelf)
    parser.add_argument("--data")
    parser.add_argument("--port", type=int, default=ROOM_PORT)
    args = parser.parse_args()
    for name in ("app", "data") + tuple(shelf for shelf, _ in SHELVES):
        value = getattr(args, name)
        if value and not os.path.isdir(value):
            parser.error("--%s: %s is no folder" % (name, value))
    if not os.access(os.path.join(args.app, "tree", "usr", "bin", "vlc"), os.X_OK):
        sys.exit("trial: --app: %s holds no unpacked VLC (tree/usr/bin/vlc)" % args.app)
    if shutil.which("docker") is None:
        sys.exit("trial: docker is not on this machine")
    pinned = image()
    if ":" not in pinned:
        sys.exit("trial: no pinned image found in rooms/vlc/compose.yaml")

    root = tempfile.mkdtemp(prefix="vlc-trial-")
    listener = None
    signal.signal(signal.SIGTERM, ended)
    try:
        docker("rm", "-f", NAME, quiet=True)
        docker("network", "rm", NAME, quiet=True)
        if docker("network", "create", "--internal", NAME)[0] != 0:
            sys.exit(1)
        data = os.path.abspath(args.data) if args.data else os.path.join(root, "data")
        os.makedirs(data, exist_ok=True)
        mounts = ["-v", "%s:/app:ro" % os.path.join(ROOM, "app"), "-v", "%s:/www:ro" % os.path.join(ROOM, "www"),
                  "-v", "%s:/opt/vlc:ro" % os.path.abspath(args.app), "-v", "%s:/data" % data]
        for shelf, folder in SHELVES:
            source = getattr(args, shelf)
            if not source:
                source = os.path.join(root, "empty-" + shelf)
                os.makedirs(source)
            mounts += ["-v", "%s:/library/%s:ro" % (os.path.abspath(source), folder)]
        password = secrets.token_urlsafe(9)
        # the two values travel in this process's environment: docker is told their names only
        env = dict(os.environ, VLC_PASSWORD=password, VLC_API_KEY=secrets.token_hex(16))
        code, _ = docker(
            "run", "-d", "--name", NAME, "--network", NAME, "--user", "%d:%d" % (os.getuid(), os.getgid()),
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--memory", "1024m", "--pids-limit", "512",
            "--tmpfs", "/tmp:size=64m,mode=1777,nosuid,nodev,noexec", *mounts,
            "-e", "VLC_PASSWORD", "-e", "VLC_API_KEY", "-e", "VLC_DATA=/data", "-e", "VLC_APP=/opt/vlc",
            "-e", "VLC_SCRATCH=/tmp/vlc", "-w", "/app", pinned, "python3", "-B", "-E", "-s", "/app/main.py", env=env)
        if code != 0:
            sys.exit(1)
        address = ""
        for _ in range(40):
            _, address = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", NAME, quiet=True)
            _, state = docker("inspect", "-f", "{{.State.Running}}", NAME, quiet=True)
            if address and state == "true":
                break
            time.sleep(0.25)
        _, log = docker("logs", NAME, quiet=True)
        if not address or state != "true":
            sys.exit("trial: the room did not start: %s" % log[-300:])
        listener = relay(args.port, (address, ROOM_PORT))
        print("trial: open  http://localhost:%d/vlc/  on this machine" % args.port)
        print("trial: the password for this run:  %s" % password)
        print("trial: Ctrl+C ends it", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    finally:
        if listener is not None:
            listener.close()
        docker("rm", "-f", NAME, quiet=True)
        docker("network", "rm", NAME, quiet=True)
        shutil.rmtree(root, ignore_errors=True)
    print("trial: ended", flush=True)


if __name__ == "__main__":
    run()
