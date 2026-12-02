# rooms/ai/app/relay/relay.py — the butler's way into this namespace: a pipe
# with no key and no judgement. The butler (rooms/butler, on the plain
# network, where every room's key lives) cannot open a network connection
# into a tunnel's namespace, and nothing in the frozen hardening is changed
# to let it. Instead this program, running inside the namespace, listens on
# one socket file per room in a directory that only it and the butler mount
# and passes every byte of a connection on to that room's port on the
# loopback, and the answer back. It reads no request, holds no secret and
# offers nothing but the rooms named in RELAY_TARGETS.
#
#   RELAY_DIR      the directory of the socket files (/relay)
#   RELAY_TARGETS  name=port pairs, comma-separated ("movies=7878,series=8989")
#
# Started as `python3 -I -S -B /relay-app/relay.py`; `--check <host:port>`
# is the container's healthcheck (the tunnel probe first, then every socket
# file must be there). A socket is 0600 in a directory of mode 700. At most
# 32 connections run at a time; one that moves no byte for ten minutes is
# closed. The log holds a start line and error classes, never a byte of what
# passes. rooms/manga/relay/relay.py is the same file, byte for byte (keep them
# so: `cmp` the two after a change): a room may mount only its own
# folder of the checkout.

import os
import select
import signal
import socket
import stat
import sys
import threading

DEFAULT_DIR = "/relay"
UPSTREAM = "127.0.0.1"
MAX_CONNECTIONS = 32
MAX_TARGETS = 16
CONNECT_TIMEOUT = 5.0
IDLE_SECONDS = 600.0
CHUNK = 64 * 1024
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-"


class ConfigError(Exception):
    """RELAY_DIR or RELAY_TARGETS is unusable; the message names no value."""


def parse_targets(text):
    """{"name": port} from "name=port,name=port"; ConfigError otherwise."""
    targets = {}
    for part in (text or "").replace(" ", ",").split(","):
        if not part:
            continue
        name, sep, port = part.partition("=")
        if (not sep or not name or len(name) > 32 or name[0] not in NAME_CHARS[:26]
                or any(char not in NAME_CHARS for char in name)):
            raise ConfigError("RELAY_TARGETS: a name is not lowercase letters, "
                              "digits and dashes")
        if not (port.isascii() and port.isdigit() and len(port) <= 5
                and 1 <= int(port) <= 65535):
            raise ConfigError("RELAY_TARGETS: a port is not 1 to 65535")
        if name in targets:
            raise ConfigError("RELAY_TARGETS: a name is given twice")
        targets[name] = int(port)
    if not targets:
        raise ConfigError("RELAY_TARGETS is empty")
    if len(targets) > MAX_TARGETS:
        raise ConfigError("RELAY_TARGETS: more than %d rooms" % MAX_TARGETS)
    return targets


def socket_path(directory, name):
    return os.path.join(directory, name + ".sock")


def check_directory(directory):
    """The directory must be a real directory (a link is refused)."""
    try:
        info = os.lstat(directory)
    except OSError:
        raise ConfigError("RELAY_DIR is missing")
    if not stat.S_ISDIR(info.st_mode):
        raise ConfigError("RELAY_DIR is not a directory")


def listen(directory, name):
    """The listening socket for one room: a stale socket file is removed
    first, anything else at that name is refused."""
    path = socket_path(directory, name)
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    if info is not None:
        if not stat.S_ISSOCK(info.st_mode):
            raise ConfigError("a socket's name is taken by something else")
        os.unlink(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(path)
        os.chmod(path, 0o600)
        server.listen(16)
    except BaseException:
        server.close()
        raise
    return server


def pump(client, upstream, idle=IDLE_SECONDS):
    """Bytes both ways until both ends are done or nothing moved for `idle`
    seconds. An end that stops sending is passed on as a half-close, so a
    request's end reaches the room and the answer still comes back."""
    peers = {client: upstream, upstream: client}
    open_ends = {client, upstream}
    while open_ends:
        ready, _, _ = select.select(list(open_ends), [], [], idle)
        if not ready:
            return
        for source in ready:
            try:
                data = source.recv(CHUNK)
            except OSError:
                return
            target = peers[source]
            if data:
                try:
                    target.sendall(data)
                except OSError:
                    return
            else:
                open_ends.discard(source)
                try:
                    target.shutdown(socket.SHUT_WR)
                except OSError:
                    pass


class Relay:
    """The listeners of one namespace."""

    def __init__(self, directory, targets, upstream=UPSTREAM, log=None):
        self.directory = directory
        self.targets = dict(targets)
        self.upstream = upstream
        self.log = log or (lambda line: print(line, flush=True))
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.servers = {}
        self.threads = []
        self.closing = False

    def open(self):
        check_directory(self.directory)
        for name in sorted(self.targets):
            self.servers[name] = listen(self.directory, name)
        for name, server in self.servers.items():
            thread = threading.Thread(target=self._accept, args=(name, server),
                                      name="relay-" + name, daemon=True)
            thread.start()
            self.threads.append(thread)
        self.log("relay: open, %d room(s)" % len(self.servers))

    def _accept(self, name, server):
        port = self.targets[name]
        while not self.closing:
            try:
                client, _ = server.accept()
            except OSError:
                return
            if not self.slots.acquire(blocking=False):
                client.close()            # full: the butler sees no answer
                continue
            thread = threading.Thread(target=self._serve, args=(client, port),
                                      daemon=True)
            try:
                thread.start()
            except RuntimeError as error:
                self.slots.release()
                client.close()
                self.log("relay: error %s" % type(error).__name__)

    def _serve(self, client, port):
        upstream = None
        try:
            upstream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            upstream.settimeout(CONNECT_TIMEOUT)
            upstream.connect((self.upstream, port))
            upstream.settimeout(None)
            upstream.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            pump(client, upstream)
        except OSError:
            pass                          # the room is down: no answer
        except Exception as error:  # never end the relay
            self.log("relay: error %s" % type(error).__name__)
        finally:
            for end in (client, upstream):
                if end is not None:
                    try:
                        end.close()
                    except OSError:
                        pass
            self.slots.release()

    def close(self):
        self.closing = True
        for name, server in self.servers.items():
            for end in (lambda: server.shutdown(socket.SHUT_RDWR), server.close):
                try:
                    end()                 # shutdown wakes the thread in accept()
                except OSError:
                    pass
            try:
                path = socket_path(self.directory, name)
                if stat.S_ISSOCK(os.lstat(path).st_mode):
                    os.unlink(path)
            except OSError:
                pass
        self.servers = {}


def probe(address, timeout=4.0):
    """True when anything answers HTTP at host:port (the tunnel probe)."""
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as sock:
            sock.sendall(b"GET / HTTP/1.0\r\nHost: probe\r\n\r\n")
            return sock.recv(16).startswith(b"HTTP/")
    except (OSError, ValueError):
        return False


def check(env, probe_address=None):
    """The healthcheck: 0 when the tunnel probe answers (when asked for) and
    every room's socket file is there, else 1."""
    if probe_address and not probe(probe_address):
        return 1
    try:
        targets = parse_targets(env.get("RELAY_TARGETS", ""))
    except ConfigError:
        return 1
    directory = env.get("RELAY_DIR", "") or DEFAULT_DIR
    for name in targets:
        try:
            if not stat.S_ISSOCK(os.lstat(socket_path(directory, name)).st_mode):
                return 1
        except OSError:
            return 1
    return 0


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    if argv and argv[0] == "--check":
        return check(env, argv[1] if len(argv) > 1 else None)
    os.umask(0o077)
    try:
        relay = Relay(env.get("RELAY_DIR", "") or DEFAULT_DIR,
                      parse_targets(env.get("RELAY_TARGETS", "")))
        relay.open()
    except ConfigError as error:
        print("relay: refusing to start: %s" % error, flush=True)
        return 1
    except OSError as error:
        print("relay: refusing to start: error %s" % type(error).__name__,
              flush=True)
        return 1
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    stop.wait()
    relay.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
